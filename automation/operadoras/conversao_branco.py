#!/usr/bin/env python3
"""Conversão corrigida de logótipos para branco estilo Vodafone.

Técnica lida nos logótipos reais da Vodafone Portugal (plataforma Kaltura,
parceiro 3038): branco plano 255 com arestas suavizadas por alfa, sem
contorno escuro e sem sombra. Marcas de caixa ficam caixas brancas com as
letras vazadas em transparência, ou moldura branca com letras brancas,
conforme a estrutura da marca oficial. Contornos e vazios internos das
letras ficam preservados.

Métodos devolvidos:
- 'silhueta': letras ou símbolo em branco, contornos preservados.
- 'caixa-vazada': caixa branca com as marcas das letras em preto.
- 'texto-criado': texto branco, usado quando a silhueta não preserva
  as letras.

Estilo final dos convertidos, igual em todos por regra: letras e símbolos brancos com marcas e contornos
das letras em preto e sombra única uniforme. Valores exactos:
contorno preto de 4 píxeis, sombra deslocada 6 píxeis em x e 8 em y,
desfoque de raio 5 e opacidade de 0,35, na tela de 512 por 512.
Os logótipos originais Vodafone sem cor não passam por esta conversão.
"""
import numpy as np
from PIL import Image
from scipy import ndimage


def _smoothstep(x, t0, t1):
    x = np.clip((x - t0) / max(1e-6, (t1 - t0)), 0.0, 1.0)
    return x * x * (3.0 - 2.0 * x)


def _centro_dominante(cores):
    q = (cores * 15.999).astype(np.int32)
    chaves = q[:, 0] * 256 + q[:, 1] * 16 + q[:, 2]
    valores, contagens = np.unique(chaves, return_counts=True)
    chave = valores[int(np.argmax(contagens))]
    return np.median(cores[chaves == chave], axis=0)


def _dois_grupos(cores):
    amostra = cores[:: max(1, len(cores) // 4000)]
    c1 = amostra[0].copy()
    d = ((amostra - c1) ** 2).sum(axis=1)
    c2 = amostra[int(np.argmax(d))].copy()
    for _ in range(15):
        d1 = ((amostra - c1) ** 2).sum(axis=1)
        d2 = ((amostra - c2) ** 2).sum(axis=1)
        g1 = d1 <= d2
        if g1.sum() == 0 or (~g1).sum() == 0:
            break
        c1 = amostra[g1].mean(axis=0)
        c2 = amostra[~g1].mean(axis=0)
    return c1, c2


def _lum_sat(cor):
    lum = float(0.2126 * cor[0] + 0.7152 * cor[1] + 0.0722 * cor[2])
    return lum, float(cor.max() - cor.min())


def _avaliar(comp, a, dist_bg):
    """Avalia letras vazadas dentro de um componente.

    Devolve (frac_letras_vazadas, letras_soft, cor_caixa, frac_letras).
    """
    letras_soft = _smoothstep(dist_bg, 0.04, 0.14) * a
    cand = (dist_bg > 0.30) & comp
    nao_letras = comp & ~cand
    if nao_letras.sum() == 0:
        return 0.0, letras_soft, None, float(cand.sum()) / max(1, int(comp.sum()))
    cheio = ndimage.binary_fill_holes(nao_letras)
    vazadas = cand & cheio & ~nao_letras
    frac_vaz = float(vazadas.sum()) / max(1, int(comp.sum()))
    # realces finos de gradiente dentro do traço não são letras vazadas:
    # letras verdadeiras sobrevivem a uma erosão de 2 píxeis e têm cor
    # bem afastada da cor da caixa
    if vazadas.sum() > 0:
        erodidas = ndimage.binary_erosion(vazadas, iterations=2)
        dist_mediana = float(np.median(dist_bg[vazadas]))
        if float(erodidas.sum()) < 0.35 * float(vazadas.sum()) \
                or dist_mediana < 0.55:
            frac_vaz = 0.0
    frac_letras = float(cand.sum()) / max(1, int(comp.sum()))
    return frac_vaz, letras_soft, nao_letras, frac_letras


def mascara_branca(img):
    """Devolve (máscara L, método, diagnóstico, máscara das letras).

    A máscara das letras só vem preenchida no método caixa-vazada:
    são as marcas das letras dentro da caixa, pintadas a preto no
    estilo final.
    """
    img = img.convert('RGBA')
    arr = np.asarray(img, dtype=np.float32) / 255.0
    a = arr[..., 3]
    rgb = arr[..., :3]
    opaco = a > 0.5
    if int(opaco.sum()) == 0:
        return None, 'sem-marca', {}, None
    cobertura = float(opaco.mean())
    rotulos, n_comp = ndimage.label(opaco)
    masc = np.zeros_like(a)
    letras = np.zeros_like(a)
    metodo = 'silhueta'
    diag = {'componentes': int(n_comp), 'cobertura': round(cobertura, 3)}
    tamanhos = ndimage.sum(opaco, rotulos, range(1, n_comp + 1)) \
        if n_comp else []
    limiar_comp = max(20.0, 0.0005 * float(opaco.sum()))
    ordem = sorted(range(1, n_comp + 1), key=lambda i: -tamanhos[i - 1])
    caixas_vistas = [] # (bbox, cor) de componentes grandes já tratados
    for i in ordem:
        comp = rotulos == i
        if tamanhos[i - 1] < limiar_comp:
            masc = np.maximum(masc, a * comp)
            continue
        ys_c, xs_c = np.nonzero(comp)
        bbox_c = (ys_c.min(), ys_c.max(), xs_c.min(), xs_c.max())
        # componente menor dentro da caixa de um maior: letras sobre a
        # caixa. Letras claras somam branco; letras de cor distinta
        # vazam na caixa.
        dentro = False
        cor_caixa_vista = None
        for (by0, by1, bx0, bx1), _cor in caixas_vistas:
            # caixa expandida: letras que passam um pouco da caixa
            # continuam a ser letras sobre a caixa
            ey = int(0.15 * (by1 - by0))
            ex = int(0.15 * (bx1 - bx0))
            dentro_px = ((ys_c >= by0 - ey) & (ys_c <= by1 + ey)
                         & (xs_c >= bx0 - ex) & (xs_c <= bx1 + ex)).mean()
            if dentro_px >= 0.40:
                dentro = True
                cor_caixa_vista = _cor
                dentro_frac = dentro_px
                break
        if dentro:
            cores_c = rgb[comp]
            centro_c = _centro_dominante(cores_c)
            lum_c, _sat_c = _lum_sat(centro_c)
            dist_caixa = float(np.sqrt(
                ((centro_c - cor_caixa_vista) ** 2).sum())) \
                if cor_caixa_vista is not None else 0.0
            if lum_c > 0.75:
                # letras brancas sobre caixa de cor ou escura ficam
                # a preto sobre o fundo branco; sobre caixa branca
                # ou clara somam branco
                lum_caixa, sat_caixa = _lum_sat(cor_caixa_vista) \
                    if cor_caixa_vista is not None else (1.0, 0.0)
                if sat_caixa > 0.25 or lum_caixa < 0.82:
                    masc = masc * (1.0 - _smoothstep(a * comp, 0.3, 0.7))
                    letras = np.maximum(letras, a * comp)
                    metodo = 'caixa-vazada'
                else:
                    masc = np.maximum(masc, a * comp)
                continue
            if dentro_frac >= 0.70 or dist_caixa > 0.5:
                # letras sobre a caixa: ficam a preto sobre o fundo
                # branco, nunca brancas sobre branco
                masc = masc * (1.0 - _smoothstep(a * comp, 0.3, 0.7))
                letras = np.maximum(letras, a * comp)
                metodo = 'caixa-vazada'
                continue
        cores = rgb[comp]
        centro = _centro_dominante(cores)
        dist = np.sqrt(((rgb - centro) ** 2).sum(axis=2))
        frac_dom = float((dist[comp] < 0.15).mean())
        frac_vaz, letras_soft, nao_letras, frac_letras = _avaliar(
            comp, a, dist)
        cor_caixa = np.median(cores[dist[comp] < 0.15], axis=0) \
            if (dist[comp] < 0.15).any() else centro
        # alternativa por dois grupos, para gradientes e fotografias;
        # a pertença ao grupo das letras reforça letras de cor
        # próxima da caixa, como MAX amarelo sobre onda amarela
        if True:
            c1, c2 = _dois_grupos(cores)
            d1 = np.sqrt(((rgb - c1) ** 2).sum(axis=2))
            d2 = np.sqrt(((rgb - c2) ** 2).sum(axis=2))
            perto1 = float(((d1 <= d2) & comp).sum()) / max(1, int(comp.sum()))
            # o fundo é o grupo sólido (a caixa ou a bola), não o
            # grupo das letras: solidez = píxeis do grupo sobre a
            # área cheia do grupo
            def _solidez(grupo):
                if grupo.sum() == 0:
                    return 0.0
                return float(grupo.sum()) / max(
                    1, int(ndimage.binary_fill_holes(grupo).sum()))
            g1 = comp & (d1 <= d2)
            g2 = comp & (d2 < d1)
            s1, s2 = _solidez(g1), _solidez(g2)
            # o fundo contém as letras: grupo cuja área cheia contém
            # o outro grupo
            cont1 = float((g2 & ndimage.binary_fill_holes(g1)).sum()) \
                / max(1, int(g2.sum()))
            cont2 = float((g1 & ndimage.binary_fill_holes(g2)).sum()) \
                / max(1, int(g1.sum()))
            if cont1 > cont2 + 0.05:
                fundo, dist_f = c1, d1
            elif cont2 > cont1 + 0.05:
                fundo, dist_f = c2, d2
            elif s1 > s2 + 0.05 or (abs(s1 - s2) <= 0.05
                                    and perto1 >= 0.5):
                fundo, dist_f = c1, d1
            else:
                fundo, dist_f = c2, d2
            fv2, ls2, nl2, fl2 = _avaliar(comp, a, dist_f)
            dist_l = d1 if fundo is c2 else d2
            membro = _smoothstep(dist_f - dist_l, -0.05, 0.15) * a
            if fv2 > frac_vaz:
                frac_vaz, letras_soft, nao_letras, frac_letras = \
                    fv2, np.maximum(ls2, membro), nl2, fl2
                cor_caixa = fundo
            else:
                pass
        lum, sat = _lum_sat(cor_caixa)
        ys, xs = np.nonzero(comp)
        toca_moldura = (ys.min() == 0 and xs.min() == 0
                        and ys.max() == comp.shape[0] - 1
                        and xs.max() == comp.shape[1] - 1)
        area_bbox = (ys.max() - ys.min() + 1) * (xs.max() - xs.min() + 1)
        preenchimento_comp = float(comp.sum()) / max(1, area_bbox)
        if cobertura > 0.98 and toca_moldura:
            masc = np.maximum(masc, letras_soft * comp)
        elif frac_vaz >= 0.02 and lum > 0.82 and sat < 0.15:
            masc = np.maximum(masc, letras_soft * comp)
        elif frac_vaz >= 0.02 and preenchimento_comp >= 0.70:
            # caixa de cor: caixa branca e marcas das letras a preto;
            # letras com realces de gradiente dentro do traço não
            # contam como caixa. Letras a cobrir a caixa quase toda
            # são a própria caixa: volta o limiar estrito
            if float(((letras_soft > 0.5) & comp).sum()) \
                    > 0.55 * float(comp.sum()):
                letras_soft = _smoothstep(dist, 0.25, 0.45) * a
            masc = np.maximum(masc, a * comp * (1.0 - letras_soft))
            letras = np.maximum(letras, letras_soft * comp)
            metodo = 'caixa-vazada'
        elif _cluster_letras(comp, a, rgb, cor_caixa) is not None:
            # letras de outra cor coladas à caixa no mesmo componente
            # (o TV vermelho sobre o M amarelo do MTV): as letras
            # ficam a preto sobre o fundo branco
            letras_cluster = _cluster_letras(comp, a, rgb, cor_caixa)
            masc = np.maximum(masc, a * comp * (1.0 - letras_cluster))
            letras = np.maximum(letras, letras_cluster * comp)
            metodo = 'caixa-vazada'
        elif lum > 0.82 and sat < 0.15 and frac_letras >= 0.30:
            # contorno ou corpo de cor sobre branco: ficam as letras
            # quando as letras se separam em componentes ou são finas;
            # corpo de letra único e grosso fica em silhueta do alfa
            letras_bin = (letras_soft > 0.5) & comp
            _rot, n_letras = ndimage.label(letras_bin)
            buracos = ndimage.binary_fill_holes(letras_bin) & ~letras_bin
            frac_buracos = float(buracos.sum()) / max(1, int(comp.sum()))
            if n_letras >= 2 or frac_letras < 0.50 or frac_buracos >= 0.03:
                masc = np.maximum(masc, letras_soft * comp)
            else:
                masc = np.maximum(masc, _smoothstep(a, 0.2, 0.6) * comp)
        else:
            masc = np.maximum(masc, _smoothstep(a, 0.2, 0.6) * comp)
        caixas_vistas.append((bbox_c, cor_caixa))
    # caixa sólida com letras vazadas no alfa (o TLC, por exemplo):
    # as letras vazadas ficam a preto sobre o fundo branco
    if metodo == 'silhueta':
        solida_tmp = masc > 0.5
        if solida_tmp.any():
            cheio_tmp = ndimage.binary_fill_holes(solida_tmp)
            ys_t, xs_t = np.nonzero(cheio_tmp)
            area_t = (ys_t.max() - ys_t.min() + 1) * \
                (xs_t.max() - xs_t.min() + 1)
            preench_tmp = float(cheio_tmp.sum()) / max(1, area_t)
            buracos_tmp = cheio_tmp & ~solida_tmp
            frac_b_tmp = float(buracos_tmp.sum()) / max(
                1, int(cheio_tmp.sum()))
            if (preench_tmp >= 0.75 and frac_b_tmp >= 0.02) or \
                    (preench_tmp >= 0.45 and frac_b_tmp >= 0.05):
                letras = np.maximum(letras, buracos_tmp.astype(np.float32))
                metodo = 'caixa-vazada'
    solida = masc > 0.5
    if solida.any():
        ys, xs = np.nonzero(solida)
        area = (ys.max() - ys.min() + 1) * (xs.max() - xs.min() + 1)
        diag['preenchimento_resultado'] = round(float(solida.sum()) / area, 3)
    else:
        diag['preenchimento_resultado'] = 0.0
    masc_img = Image.fromarray((np.clip(masc, 0, 1) * 255).astype(np.uint8))
    letras_img = None
    if metodo == 'caixa-vazada':
        letras_img = Image.fromarray(
            (np.clip(letras, 0, 1) * 255).astype(np.uint8))
    return masc_img, metodo, diag, letras_img


def _cluster_letras(comp, a, rgb, cor_caixa):
    """Letras de cor distinta coladas à caixa no mesmo componente.

    Devolve a máscara suave das letras quando existe um grupo de cor
    bem distinto da cor da caixa, com fracção entre 0,02 e 0,60 do
    componente e traços de letra; caso contrário devolve None.
    """
    dist = np.sqrt(((rgb - cor_caixa) ** 2).sum(axis=2))
    cluster = comp & (dist > 0.40) & (a > 0.5)
    frac = float(cluster.sum()) / max(1, int(comp.sum()))
    if frac < 0.02 or frac > 0.60:
        return None
    # traços de letra: a erosão de 2 píxeis não apaga o grupo inteiro
    erodido = ndimage.binary_erosion(cluster, iterations=2)
    if float(erodido.sum()) < 0.25 * float(cluster.sum()):
        return None
    return _smoothstep(dist, 0.25, 0.50) * a


def legivel(diag, metodo):
    """Verificação automática de legibilidade antes da inspecção visual."""
    pr = diag.get('preenchimento_resultado', 0.0)
    if pr <= 0.0:
        return False
    if metodo == 'caixa-vazada':
        return pr <= 0.97
    return pr <= 0.985


# Valores exactos do estilo final, iguais em todos os convertidos.
CONTORNO_PX = 4
SOMBRA_DX = 6
SOMBRA_DY = 8
SOMBRA_DESFOQUE = 5
SOMBRA_OPACIDADE = 0.35
TELA = 512
CAIXA_UTIL = 416


def _colocar_na_tela(masc_img, letras_img=None):
    """Coloca a máscara centrada na tela de 512, escala uniforme."""
    m = np.asarray(masc_img, dtype=np.float32) / 255.0
    junto = m.copy()
    l = None
    if letras_img is not None:
        l = np.asarray(letras_img, dtype=np.float32) / 255.0
        junto = np.maximum(junto, l)
    ys, xs = np.nonzero(junto > 0.08)
    if len(ys) == 0:
        return np.zeros((TELA, TELA), dtype=np.float32), None
    y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
    corte_m = Image.fromarray((m[y0:y1, x0:x1] * 255).astype(np.uint8))
    escala = min(CAIXA_UTIL / corte_m.width, CAIXA_UTIL / corte_m.height)
    nw = max(1, round(corte_m.width * escala))
    nh = max(1, round(corte_m.height * escala))
    corte_m = corte_m.resize((nw, nh), Image.LANCZOS)
    tela_m = np.zeros((TELA, TELA), dtype=np.float32)
    ox, oy = (TELA - nw) // 2, (TELA - nh) // 2
    tela_m[oy:oy + nh, ox:ox + nw] = np.asarray(corte_m, dtype=np.float32) / 255.0
    tela_l = None
    if l is not None:
        corte_l = Image.fromarray((l[y0:y1, x0:x1] * 255).astype(np.uint8))
        corte_l = corte_l.resize((nw, nh), Image.LANCZOS)
        tela_l = np.zeros((TELA, TELA), dtype=np.float32)
        tela_l[oy:oy + nh, ox:ox + nw] = \
            np.asarray(corte_l, dtype=np.float32) / 255.0
    return tela_m, tela_l


def aplicar_estilo(masc_img, metodo, letras_img=None):
    """Logótipo final convertido: branco, marcas pretas, sombra única.

    Letras e símbolos brancos com contorno preto de 4 píxeis; nas
    caixas, as marcas das letras ficam a preto. Sombra única e
    uniforme: deslocamento de 6 píxeis em x e 8 em y, desfoque de
    raio 5 e opacidade de 0,35.
    """
    from PIL import ImageFilter
    m, l = _colocar_na_tela(masc_img, letras_img)
    if l is not None:
        # letras fora da forma branca (abaixo da caixa, por exemplo)
        # ficam brancas; a preto só sobre o fundo branco da forma.
        # Uma letra conta como dentro quando toca a forma e o centro
        # dela cai dentro da caixa envolvente da forma.
        forma = m > 0.5
        forma_cheia = ndimage.binary_fill_holes(forma)
        dentro_forma = ndimage.binary_dilation(forma_cheia, iterations=2)
        if forma.any():
            fys, fxs = np.nonzero(forma)
            fy0, fy1, fx0, fx1 = fys.min(), fys.max(), fxs.min(), fxs.max()
            rot_l, n_l = ndimage.label(l > 0.5)
            for i in range(1, n_l + 1):
                comp_l = rot_l == i
                if comp_l.sum() < 8:
                    continue
                dentro_frac = float((comp_l & forma_cheia).sum()) / \
                    max(1, int(comp_l.sum()))
                toca = (ndimage.binary_dilation(comp_l, iterations=2)
                        & forma).any()
                cys, cxs = np.nonzero(comp_l)
                centro_dentro = (fy0 <= cys.mean() <= fy1
                                 and fx0 <= cxs.mean() <= fx1
                                 and cys.max() <= fy1 + 0.25
                                 * (fy1 - fy0 + 1))
                if dentro_frac >= 0.30 or (toca and centro_dentro):
                    dentro_forma = dentro_forma | comp_l
                else:
                    dentro_forma = dentro_forma & ~comp_l
        m = np.maximum(m, l * (~dentro_forma))
        l = l * dentro_forma
    fora = m < 0.5
    dist = ndimage.distance_transform_edt(fora)
    contorno = np.clip(CONTORNO_PX + 0.5 - dist, 0.0, 1.0) * fora
    # vazios internos das letras (o olho do a, do e, do o, do p...)
    # ficam abertos: o contorno nunca entra dentro de um vazio interno
    buracos = ndimage.binary_fill_holes(m > 0.5) & fora
    contorno = contorno * (~buracos)
    silhueta = np.maximum(m, contorno)
    sombra_img = Image.fromarray(
        (np.clip(silhueta, 0, 1) * 255).astype(np.uint8))
    sombra_img = sombra_img.filter(
        ImageFilter.GaussianBlur(SOMBRA_DESFOQUE))
    sombra = np.zeros_like(m)
    sombra[SOMBRA_DY:, SOMBRA_DX:] = \
        np.asarray(sombra_img, dtype=np.float32)[:-SOMBRA_DY, :-SOMBRA_DX] / 255.0
    sombra = sombra * SOMBRA_OPACIDADE
    # composição por alfa: sombra, contorno preto, branco, letras pretas
    saida = np.zeros((TELA, TELA, 4), dtype=np.float32)
    for alfa, cor in ((sombra, 0.0), (contorno, 0.0), (m, 1.0)):
        a_ant = saida[..., 3]
        a_novo = alfa + a_ant * (1.0 - alfa)
        seguro = np.maximum(a_novo, 1e-6)
        saida[..., 0] = (cor * alfa + saida[..., 0] * a_ant * (1.0 - alfa)) / seguro
        saida[..., 1] = saida[..., 0]
        saida[..., 2] = saida[..., 0]
        saida[..., 3] = a_novo
    if l is not None:
        alfa = np.clip(l, 0, 1)
        a_ant = saida[..., 3]
        a_novo = alfa + a_ant * (1.0 - alfa)
        seguro = np.maximum(a_novo, 1e-6)
        for c in range(3):
            saida[..., c] = (saida[..., c] * a_ant * (1.0 - alfa)) / seguro
        saida[..., 3] = a_novo
    return Image.fromarray(
        (np.clip(saida, 0, 1) * 255).astype(np.uint8), 'RGBA')


def converter(img):
    """Converte um logótipo oficial. Devolve (imagem, método, diag)."""
    masc, metodo, diag, letras = mascara_branca(img)
    if masc is None or not legivel(diag, metodo):
        return None, metodo, diag
    return aplicar_estilo(masc, metodo, letras), metodo, diag
