#!/usr/bin/env python3
"""Logótipos do EPG único, lidos das pastas públicas.

Os logótipos vivem nas pastas públicas logos: canais .pt em
logos/vodafone e os restantes países em logos/white-logos.
Regra das entradas base brancas: no EPG único, a entrada
base de todos os países usa logótipo branco, logos/vodafone
em Portugal e logos/white-logos nos países sem Vodafone,
sem alteração dos desenhos guardados. As entradas de
operadora a cores são adicionais, com identificadores
técnicos próprios e logótipos próprios, tratadas em
entradas_operadoras.py.
Este passo lê os logótipos directamente dessas pastas e só
cria logótipo para canal novo sem logótipo na pasta ou
perante ficheiro em falta. Logótipo guardado fica como está,
sem reconstrução diária nem substituição por mudança de
fonte. A criação segue as regras de conversão: letras
brancas, marcas em preto e sombra única uniforme, margem
mínima de 12 píxeis, vazios internos abertos, sem repetidos
referenciados, com partilhas por endereço entre variantes
com o mesmo conteúdo quando um dos ficheiros foi criado.

Uso:
  final_logos.py --epg <resolvido.xml.gz> --out <final.xml.gz>
                 --manifest <logos-manifest.json> --pack <logos/vodafone>
                 --logos-dir <logos> --op-metodos <correccao-metodos.json>
                 --op-epg <epg-vodafone-resolvido.xml.gz>
                 --fontes-cache <pasta> --relatorio <json>
"""
import argparse
import gzip
import hashlib
import io
import json
import os
import re
import shutil
import sys
import unicodedata
import urllib.request
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict

sys.path.insert(0, os.environ.get(
    "EPG_OP_SCRIPTS",
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "..",
                 "operadoras")))
import numpy as np # noqa: E402
from PIL import Image, ImageDraw, ImageFont # noqa: E402
from scipy import ndimage # noqa: E402
from conversao_branco import (SOMBRA_DESFOQUE, SOMBRA_DX, SOMBRA_DY, # noqa: E402
                              SOMBRA_OPACIDADE, aplicar_estilo,
                              converter, legivel)

RAW_VODAFONE = "https://raw.githubusercontent.com/riverpso/epg/main/logos/vodafone/"
RAW_WHITE = "https://raw.githubusercontent.com/riverpso/epg/main/logos/white-logos/"


def raw_for(ficheiro):
    # Regra: em logos/vodafone
    # ficam só os logótipos da Vodafone Portugal (canais .pt); os
    # brancos dos outros países vivem em logos/white-logos.
    base = RAW_VODAFONE if ficheiro.endswith(".pt.png") else RAW_WHITE
    return base + ficheiro
FONTE_BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"

# Canais com logótipo verificado a manter quando a fonte resolvida não
# tem letras recuperáveis (Nick Jr: fonte de 37 píxeis).
MANTER = {"Nick.Jr.uk", "Nick.Jr..Too.uk"}
NUMERADOS = ("High.Street.TV.1.uk", "High.Street.TV1.uk",
             "High.Street.TV.2.uk", "High.Street.TV.3.uk",
             "beIN.SPORTS.MAX.4.fr", "beIN.SPORTS.MAX.5.fr",
             "beIN.SPORTS.MAX.6.fr", "beIN.SPORTS.MAX.10.fr")
DAYSTAR = ("Daystar.Espanol.us", "Daystar.Español.us2")


def norm(s):
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9]", "", s.lower())


def fname_for(cid, used):
    n = unicodedata.normalize("NFKD", cid).encode("ascii", "ignore") \
        .decode()
    n = re.sub(r"[^A-Za-z0-9._-]", "-", n)
    name = n + ".png"
    if name in used and used[name] != cid:
        name = n + "-" + hashlib.sha1(cid.encode()).hexdigest()[:8] \
            + ".png"
    used[name] = cid
    return name


def ler_canais(path):
    canais = {}
    with gzip.open(path, "rb") as f:
        for _ev, el in ET.iterparse(f, events=("end",)):
            if el.tag == "channel":
                ic = el.find("icon")
                canais[el.get("id")] = {
                    "nome": el.findtext("display-name") or el.get("id"),
                    "url": ic.get("src") if ic is not None else None,
                }
                el.clear()
            elif el.tag == "programme":
                break
    return canais


def margem_ok(img):
    a = np.asarray(img.convert("RGBA"))[..., 3]
    ys, xs = (a > 20).nonzero()
    if len(ys) == 0:
        return False
    return min(xs.min(), img.width - 1 - xs.max(),
               ys.min(), img.height - 1 - ys.max()) >= 12


def _exigir_ferramenta():
    if os.environ.get("EPG_FERRAMENTA_LOGOS") != "1":
        raise RuntimeError(
            "criação de logótipos fora do caminho diário: definir "
            "EPG_FERRAMENTA_LOGOS=1 apenas em trabalho externo à "
            "construção diária")


def texto_logo(nome):
    _exigir_ferramenta()
    masc = Image.new("L", (512, 512), 0)
    d = ImageDraw.Draw(masc)
    palavras = " ".join((nome or "").split())
    tamanho = 92
    fonte = None
    while tamanho > 24:
        fonte = ImageFont.truetype(FONTE_BOLD, tamanho)
        caixa = d.multiline_textbbox((0, 0), palavras, font=fonte,
                                     align="center")
        if caixa[2] - caixa[0] <= 400 and caixa[3] - caixa[1] <= 280:
            break
        tamanho -= 6
    caixa = d.multiline_textbbox((0, 0), palavras, font=fonte,
                                 align="center")
    d.multiline_text(((512 - (caixa[2] - caixa[0])) // 2 - caixa[0],
                      (512 - (caixa[3] - caixa[1])) // 2 - caixa[1]),
                     palavras, fill=255, font=fonte, align="center")
    return aplicar_estilo(masc, "silhueta", None)


class Fontes:
    def __init__(self, cache_dir):
        self.cache = cache_dir
        os.makedirs(cache_dir, exist_ok=True)

    def img(self, url):
        _exigir_ferramenta()
        chave = hashlib.sha1(url.encode()).hexdigest()
        caminho = os.path.join(self.cache, chave + ".img")
        if os.path.exists(caminho):
            try:
                return Image.open(caminho).convert("RGBA")
            except Exception:
                os.remove(caminho)
        req = urllib.request.Request(url,
                                     headers={"User-Agent": "Mozilla/5.0"})
        data = urllib.request.urlopen(req, timeout=25).read()
        with open(caminho, "wb") as f:
            f.write(data)
        return Image.open(io.BytesIO(data)).convert("RGBA")


# ---------- correcções dirigidas ----------
def corrigir_viva(src):
    _exigir_ferramenta()
    arr = np.asarray(src, dtype=np.float32) / 255.0
    a = arr[..., 3]
    lum = arr[..., :3].mean(axis=2)
    disco = ndimage.binary_fill_holes(a > 0.5)
    letras = disco & (lum > 0.55) & (a > 0.5)
    letras = ndimage.binary_opening(letras, iterations=1)
    masc = Image.fromarray((disco * 255).astype(np.uint8))
    letras_img = Image.fromarray((letras * 255).astype(np.uint8))
    return aplicar_estilo(masc, "caixa-vazada", letras_img)


def corrigir_sky_atlantic(src):
    _exigir_ferramenta()
    arr = np.asarray(src, dtype=np.float32) / 255.0
    lum = arr[..., :3].mean(axis=2)
    letras = (lum > 0.42) & (arr[..., 3] > 0.5)
    masc = Image.fromarray((letras * 255).astype(np.uint8))
    return aplicar_estilo(masc, "silhueta", None)


def corrigir_wnba(src):
    _exigir_ferramenta()
    arr = np.asarray(src, dtype=np.float32) / 255.0
    a = arr[..., 3]
    lum = arr[..., :3].mean(axis=2)
    disco = ndimage.binary_fill_holes(a > 0.5)
    letras = disco & (lum > 0.72) & (a > 0.5)
    letras = ndimage.binary_opening(letras, iterations=1)
    masc = Image.fromarray((disco * 255).astype(np.uint8))
    letras_img = Image.fromarray((letras * 255).astype(np.uint8))
    return aplicar_estilo(masc, "caixa-vazada", letras_img)


def corrigir_tlc(logos_dir):
    _exigir_ferramenta()
    src = Image.open(os.path.join(
        logos_dir, "original", "TLC.pt.png")).convert("RGBA")
    img, _metodo, _diag = converter(src)
    return img


def corrigir_tlc_mais1(logos_dir):
    _exigir_ferramenta()
    img = corrigir_tlc(logos_dir)
    base = Image.new("RGBA", (512, 512), (0, 0, 0, 0))
    reduzido = img.resize((380, 380), Image.LANCZOS)
    base.paste(reduzido, (6, 66), reduzido)
    d = ImageDraw.Draw(base)
    fonte_t = ImageFont.truetype(FONTE_BOLD, 56)
    d.text((392, 222), "+1", fill=(255, 255, 255, 255), font=fonte_t)
    return base


def numerado(img, numero):
    _exigir_ferramenta()
    img = img.copy()
    d = ImageDraw.Draw(img)
    fonte = ImageFont.truetype(FONTE_BOLD, 150)
    caixa = d.textbbox((0, 0), numero, font=fonte)
    x = 512 - (caixa[2] - caixa[0]) - 26 - caixa[0]
    y = 512 - (caixa[3] - caixa[1]) - 26 - caixa[1]
    d.text((x, y), numero, fill=(255, 255, 255, 255), font=fonte,
           stroke_width=4, stroke_fill=(0, 0, 0, 255))
    return img


# ---------- SIC Replay e SIC Alta Definição ----------
def simbolo_sic(pack):
    sic = Image.open(os.path.join(pack, "SIC.pt.png")).convert("RGBA")
    a = np.asarray(sic)[..., 3]
    opaco = a > 20
    rot, n = ndimage.label(opaco)
    xs_comp = []
    for i in range(n):
        _ys, xs = np.nonzero(rot == (i + 1))
        xs_comp.append((xs.min(), i))
    xs_comp.sort()
    limite = None
    for k in range(len(xs_comp) - 1):
        if xs_comp[k + 1][0] - xs_comp[k][0] > 120:
            limite = xs_comp[k + 1][0]
            break
    simbolo = np.zeros_like(opaco)
    for x_min, i in xs_comp:
        if limite is None or x_min < limite:
            simbolo |= rot == (i + 1)
    ys, xs = np.nonzero(simbolo)
    return sic.crop((xs.min(), ys.min(), xs.max() + 1, ys.max() + 1))


def banda_texto(orig):
    a = np.asarray(orig)[..., 3] > 20
    ys, xs = np.nonzero(a)
    y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
    linhas = a.any(axis=1)
    vazios = []
    ini = None
    for y in range(y0, y1):
        if not linhas[y] and ini is None:
            ini = y
        if linhas[y] and ini is not None:
            vazios.append((y - ini, ini, y))
            ini = None
    vazios.sort(reverse=True)
    corte = vazios[0][1] if vazios else y0 + int(0.6 * (y1 - y0))
    banda = a.copy()
    banda[:corte] = False
    ys_b, xs_b = np.nonzero(banda)
    by0, by1, bx0, bx1 = ys_b.min(), ys_b.max() + 1, xs_b.min(), \
        xs_b.max() + 1
    recorte = orig.crop((bx0, by0, bx1, by1))
    mascara = Image.fromarray(np.asarray(recorte)[..., 3], "L")
    return mascara, (by1 - by0) / max(1, corte - y0), \
        (bx1 - bx0) / max(1, x1 - x0)


def aplicar_sombra(tela):
    from PIL import ImageFilter
    alfa = np.asarray(tela)[..., 3].astype(np.float32) / 255.0
    sombra_img = Image.fromarray((alfa * 255).astype(np.uint8)) \
        .filter(ImageFilter.GaussianBlur(SOMBRA_DESFOQUE))
    sombra = np.zeros_like(alfa)
    sombra[SOMBRA_DY:, SOMBRA_DX:] = np.asarray(
        sombra_img, dtype=np.float32)[:-SOMBRA_DY, :-SOMBRA_DX] / 255.0
    sombra = sombra * SOMBRA_OPACIDADE
    base = np.asarray(tela).astype(np.float32) / 255.0
    a_novo = base[..., 3] + sombra * (1 - base[..., 3])
    seg = np.maximum(a_novo, 1e-6)
    saida = np.zeros_like(base)
    for c in range(3):
        saida[..., c] = base[..., c] * base[..., 3] / seg
    saida[..., 3] = a_novo
    return Image.fromarray((np.clip(saida, 0, 1) * 255).astype(np.uint8),
                           "RGBA")


def compor_sic(pack, orig_path, largura_simbolo=360):
    _exigir_ferramenta()
    simbolo_img = simbolo_sic(pack)
    orig = Image.open(orig_path).convert("RGBA")
    mascara, ratio_altura, ratio_largura = banda_texto(orig)
    tela = Image.new("RGBA", (512, 512), (0, 0, 0, 0))
    escala = largura_simbolo / simbolo_img.width
    simbolo_r = simbolo_img.resize(
        (largura_simbolo, round(simbolo_img.height * escala)),
        Image.LANCZOS)
    largura_texto = round(largura_simbolo * ratio_largura)
    esc = largura_texto / mascara.width
    texto_r = mascara.resize(
        (largura_texto, max(1, round(mascara.height * esc))),
        Image.LANCZOS)
    texto_img = Image.new("RGBA", texto_r.size, (255, 255, 255, 0))
    texto_img.putalpha(texto_r)
    gap = 18
    total_h = simbolo_r.height + gap + texto_r.height
    oy = (512 - total_h) // 2
    tela.paste(simbolo_r, ((512 - largura_simbolo) // 2, oy), simbolo_r)
    tela.paste(texto_img, ((512 - texto_r.width) // 2,
                           oy + simbolo_r.height + gap), texto_img)
    return aplicar_sombra(tela)


# ---------- principal ----------
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--epg", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--pack", required=True)
    ap.add_argument("--logos-dir", required=True)
    ap.add_argument("--op-metodos", required=True)
    ap.add_argument("--op-epg", required=True)
    ap.add_argument("--fontes-cache", required=True)
    ap.add_argument("--relatorio", required=True)
    args = ap.parse_args()

    os.makedirs(args.pack, exist_ok=True)
    canais = ler_canais(args.epg)
    manifest = {}
    if os.path.exists(args.manifest):
        manifest = json.load(open(args.manifest, encoding="utf-8"))
    metodos_op = json.load(open(args.op_metodos, encoding="utf-8"))
    try:
        nomes_op = {cid: v["nome"]
                    for cid, v in ler_canais(args.op_epg).items()}
    except Exception as e: # noqa: BLE001
        print(f"resolvido Vodafone inacessível ({e}); mapeamento PT "
              f"apenas por metodos", flush=True)
        nomes_op = {}
    fontes = Fontes(args.fontes_cache)

    op_por_norm = {}
    for cid in metodos_op:
        op_por_norm.setdefault(norm(cid), cid)
        op_por_norm.setdefault(norm(re.sub(r"\.pt$", "", cid)), cid)
    for cid, nome_op in nomes_op.items():
        op_por_norm.setdefault(norm(nome_op), cid)
    mapa_pt = {}
    for cid in canais:
        if not cid.endswith(".pt"):
            continue
        for cand in (norm(cid), norm(re.sub(r"\.pt$", "", cid)),
                     norm(re.sub(r"\.(HD|SD|UHD|4K)\.pt$", "", cid)),
                     norm(canais[cid]["nome"])):
            if cand in op_por_norm:
                mapa_pt[cid] = op_por_norm[cand]
                break
    for k, v in {"MTV.Portugal.HD.pt": "MTVPortugal.pt",
                 "Fight.Network.HD.pt": "FightNetwork.pt",
                 "Fight.Network.pt": "FightNetwork.pt",
                 "Kombat.Sport.pt": "FightNetwork.pt",
                 "Daystar.pt": "DayStarTV.pt",
                 "Record.pt": "RecordTV.pt"}.items():
        if k in canais and v in metodos_op:
            mapa_pt[k] = v
    print("PT mapeados:", len(mapa_pt), flush=True)

    used = {v["ficheiro"]: cid for cid, v in manifest.items()
            if v.get("ficheiro")}
    relatorio = {}
    falhas = []
    novo = {}
    criados = set()

    # Os logótipos vivem nas pastas públicas: canais .pt em
    # logos/vodafone e os restantes países em logos/white-logos.
    # Este passo lê os logótipos directamente dessas pastas e só
    # cria logótipo para canal novo sem logótipo na pasta ou
    # perante ficheiro em falta. Logótipo guardado fica como
    # está, sem reconstrução diária.
    branco_dir = os.path.join(args.logos_dir, "white-logos")
    os.makedirs(branco_dir, exist_ok=True)

    def destino_de(ficheiro):
        if ficheiro.endswith(".pt.png"):
            return os.path.join(args.pack, ficheiro)
        return os.path.join(branco_dir, ficheiro)

    # Desenho final (19 de Dezembro de 2026): leitura apenas.
    # Nenhum logótipo é criado, convertido, redesenhado, renomeado
    # ou apagado nesta etapa. Canal com ficheiro guardado recebe o
    # endereço desse ficheiro; canal sem ficheiro sai sem ícone e
    # a falta regista-se. Substituições por qualidade (oficial
    # Vodafone perante texto, texto com nome desactualizado)
    # registam-se como candidatos para a auditoria mensal, sem
    # troca. As funções de criação acima ficam como ferramenta
    # externa ao caminho diário.
    faltas = []
    candidatos = []
    for cid, info in canais.items():
        nome = info["nome"]
        url = info["url"]
        anterior = manifest.get(cid, {})
        ficheiro = anterior.get("ficheiro") or fname_for(cid, used)
        if cid in mapa_pt and metodos_op.get(
                mapa_pt[cid], {}).get("metodo") == "partilha-variante":
            ficheiro = metodos_op[mapa_pt[cid]]["ficheiro"]
        destino = destino_de(ficheiro)
        entrada = dict(anterior)
        entrada.update({"ficheiro": ficheiro,
                        "origem": anterior.get("origem", ""),
                        "fonte": anterior.get("fonte") or url or "",
                        "metodo": anterior.get("metodo", ""),
                        "canonico": anterior.get("canonico", ""),
                        "nome_texto": anterior.get("nome_texto", ""),
                        "nota": anterior.get("nota", "")})
        if os.path.exists(destino):
            if cid in mapa_pt and anterior.get("origem") in (
                    "criado", "criado-numerado", ""):
                _op_file = os.path.join(args.pack,
                                        mapa_pt[cid] + ".png")
                if os.path.exists(_op_file) and os.path.abspath(
                        _op_file) != os.path.abspath(destino):
                    candidatos.append({
                        "canal_id": cid, "nome_exibicao": nome,
                        "defeito": "texto_perante_oficial_vodafone",
                        "detalhe": f"ficheiro oficial guardado: "
                                   f"{mapa_pt[cid]}.png"})
            if anterior.get("origem") in ("criado", "criado-numerado") \
                    and anterior.get("nome_texto") != re.sub(
                        r"\s*\((?:[^()]*\s[A-Z]{2}|Sky Italia)\)\s*$",
                        "", nome):
                candidatos.append({
                    "canal_id": cid, "nome_exibicao": nome,
                    "defeito": "texto_com_nome_desactualizado",
                    "detalhe": f"texto registado: "
                               f"{anterior.get('nome_texto')!r}"})
            entrada.update(
                origem=anterior.get("origem") or "guardado",
                fonte=anterior.get("fonte") or raw_for(ficheiro),
                nota="logótipo guardado na pasta pública, "
                     "mantido como está")
        elif cid in mapa_pt and os.path.exists(
                os.path.join(args.pack, mapa_pt[cid] + ".png")):
            # ficheiro próprio em falta: o ícone aponta para o
            # ficheiro guardado do mesmo canal no pacote Vodafone,
            # sem cópia nem criação
            met = metodos_op.get(mapa_pt[cid], {"metodo": "convertido"})
            entrada.update(
                ficheiro=mapa_pt[cid] + ".png",
                origem=met.get("metodo") or "original-vodafone",
                metodo=met.get("metodo", ""),
                fonte="pacote Vodafone operadoras",
                nome_texto="",
                nota="ficheiro guardado do mesmo canal no pacote "
                     "Vodafone")
        else:
            entrada.update(origem="em-falta", fonte="",
                           nota="ficheiro em falta na pasta")
            pacote_falta = "vodafone" if ficheiro.endswith(".pt.png") \
                else "white-logos"
            faltas.append({
                "canal_id": cid, "nome_exibicao": nome,
                "pacote": pacote_falta,
                "pais": cid.rsplit(".", 1)[-1].upper()
                if "." in cid else "??",
                "ficheiro_esperado": ficheiro,
                "guia": "epg.xml.gz",
                "razao": "ficheiro em falta na pasta"})
        novo[cid] = entrada
        relatorio[cid] = {"origem": entrada["origem"],
                          "metodo": entrada["metodo"]}

    # Partilha de endereço entre ficheiros guardados com o mesmo
    # hash: nenhum ficheiro é apagado nem renomeado; o ícone das
    # variantes aponta para o ficheiro canónico guardado. Partilha
    # entre famílias distintas assinala-se para a auditoria mensal.
    hashes = defaultdict(list)
    for cid, v in novo.items():
        if v["origem"] == "em-falta":
            continue
        p = destino_de(v["ficheiro"])
        if os.path.exists(p):
            h = hashlib.sha256(open(p, "rb").read()).hexdigest()
            hashes[h].append(cid)
    partilhas = {}
    for grupo in hashes.values():
        if len(grupo) < 2:
            continue
        grupo_ord = sorted(grupo, key=lambda c: (
            0 if novo[c].get("origem") == "original-vodafone" else 1,
            0 if novo[c]["ficheiro"][:-4] == c else 1,
            len(novo[c]["ficheiro"]), novo[c]["ficheiro"]))
        canonico = grupo_ord[0]
        familias = {re.sub(r"\s+\d+$", "", norm(canais[c]["nome"]))
                    for c in grupo}
        for cid in grupo_ord[1:]:
            partilhas[cid] = canonico
            novo[cid]["canonico"] = canonico
            novo[cid]["ficheiro"] = novo[canonico]["ficheiro"]
            if len(familias) > 1 and novo[cid].get("origem") in (
                    "criado", "criado-numerado"):
                candidatos.append({
                    "canal_id": cid,
                    "nome_exibicao": canais[cid]["nome"],
                    "defeito": "generico_partilhado",
                    "detalhe": f"ficheiro partilhado com {canonico}"})

    # Regra das entradas base brancas: canal base fora de Portugal
    # referencia logos/white-logos. Perante ficheiro .pt.png sem
    # gémeo de mesmo hash em white-logos, o canal fica sem ícone e
    # a falta regista-se; nenhuma cópia é criada.
    _brancos_hash = {}
    for _f in sorted(os.listdir(branco_dir)):
        if _f.endswith(".png"):
            _brancos_hash.setdefault(
                hashlib.sha256(open(os.path.join(
                    branco_dir, _f), "rb").read()).hexdigest(), _f)
    for cid, v in novo.items():
        if cid.endswith(".pt") or not v["ficheiro"].endswith(".pt.png"):
            continue
        if v["origem"] == "em-falta":
            continue
        _origem = os.path.join(args.pack, v["ficheiro"])
        if not os.path.exists(_origem):
            continue
        _h = hashlib.sha256(open(_origem, "rb").read()).hexdigest()
        if _h in _brancos_hash:
            v["ficheiro"] = _brancos_hash[_h]
            v["canonico"] = ""
            v["nota"] = (v.get("nota", "") +
                         "; referência base branca em "
                         "white-logos").strip("; ")
        else:
            faltas.append({
                "canal_id": cid, "nome_exibicao": canais[cid]["nome"],
                "pacote": "white-logos",
                "pais": cid.rsplit(".", 1)[-1].upper()
                if "." in cid else "??",
                "ficheiro_esperado": fname_for(cid, {}),
                "guia": "epg.xml.gz",
                "razao": "sem gémeo branco guardado em white-logos"})
            v["origem"] = "em-falta"
            v["nota"] = "sem gémeo branco guardado em white-logos"

    # reescrita dos ícones em fluxo
    with gzip.open(args.epg, "rb") as fin, \
            gzip.open(args.out, "wb") as fout:
        fout.write(b'<?xml version="1.0" encoding="UTF-8"?>\n')
        ctx = ET.iterparse(fin, events=("start", "end"))
        aberto = False
        for ev, el in ctx:
            if ev == "start" and el.tag == "tv" and not aberto:
                attrs = "".join(f' {k}="{ET._escape_attrib(v)}"'
                                for k, v in el.attrib.items())
                fout.write(f"<tv{attrs}>\n".encode("utf-8"))
                aberto = True
            elif ev == "end" and el.tag == "channel":
                cid = el.get("id")
                for ic in el.findall("icon"):
                    el.remove(ic)
                if novo[cid]["origem"] != "em-falta":
                    ic = ET.SubElement(el, "icon")
                    ic.set("src", raw_for(novo[cid]["ficheiro"]))
                fout.write(ET.tostring(el, encoding="utf-8") + b"\n")
                el.clear()
            elif ev == "end" and el.tag == "programme":
                fout.write(ET.tostring(el, encoding="utf-8") + b"\n")
                el.clear()
        fout.write(b"</tv>\n")

    with open(args.manifest, "w", encoding="utf-8") as f:
        json.dump(novo, f, ensure_ascii=False, indent=1)
    rel = {
        "canais": len(novo),
        "faltas": faltas,
        "candidatos_auditoria_mensal": candidatos,
        "origens": dict(Counter(v["origem"] for v in novo.values())),
        "falhas_fonte": falhas,
        "partilhas": len(partilhas),
        "ficheiros_pack": len([f for f in os.listdir(args.pack)
                               if f.endswith(".png")]),
    }
    with open(args.relatorio, "w", encoding="utf-8") as f:
        json.dump(rel, f, ensure_ascii=False, indent=1)
    print(json.dumps(rel, ensure_ascii=False)[:500], flush=True)


if __name__ == "__main__":
    main()
