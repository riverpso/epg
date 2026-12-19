#!/usr/bin/env python3
"""Deduplicação dos pacotes de logótipos das operadoras.

Regras: um logótipo por identidade
de canal; canais distintos com logótipos distintos e correctos;
variantes do mesmo canal partilham o mesmo ficheiro por endereço,
sem ficheiros duplicados com conteúdo igual.

- Variantes (HD, SD, UHD, 4K, sufixo .3 da Claro, grafias do mesmo
  nome): um ficheiro canónico; os ícones do EPG das variantes
  apontam para ele; os ficheiros duplicados são apagados.
- Canais distintos com o mesmo ficheiro por engano: logótipo
  correcto de cada um, identificado por leitura do nome e do
  logótipo. Premiere 2 a 9 recebem logótipos numerados criados a
  partir do logótipo oficial Premiere; canais de teste recebem
  logótipos de texto com o nome; Daystar Español na NOS recebe o
  logótipo oficial Daystar Español da plataforma Vodafone.
- TV Justiça e TV Senado no pacote Vivo: conversão com marcas
  pretas e sombra uniforme, por regra.

Saídas: pacotes e EPGs corrigidos no lugar, dedup-relatorio.json
com grupos, canónicos, partilhas e ficheiros a apagar no
repositório.

Regra: os ficheiros
repetidos na DIGI e na NOS ficam. Cada operadora guarda o seu
logótipo original próprio na sua pasta, mesmo repetido face a
outra operadora. A deduplicação nunca atravessa pastas de
operadoras diferentes e, nos pacotes NOS e DIGI, não apaga
ficheiros repetidos nem reescreve ícones para um canónico: cada
variante mantém o seu ficheiro na pasta da sua operadora.

Operadoras a cores dos outros países: sky-uk, virgin-media, movistar, orange-es,
canal-plus, orange-fr, sky-it, timvision, bell, rogers, directv
e xfinity entram em PACOTES com deduplicação só dentro de cada
pacote. Repetidos entre operadoras ficam, cada operadora guarda
o seu ficheiro mesmo repetido. Canais distintos com o mesmo
ficheiro por engano ficam registados sem desenho inventado.
"""
import gzip
import hashlib
import io
import json
import os
import re
import sys
import xml.etree.ElementTree as ET
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PIL import Image, ImageDraw, ImageFont

from conversao_branco import converter

BASE = os.environ.get('EPG_OP_WORK', os.path.dirname(os.path.abspath(__file__)))
PACOTES = {'nos': 'epg-nos.pt.xml.gz', 'digi': 'epg-digi.pt.xml.gz',
           'vivo': 'epg-vivo.br.xml.gz', 'claro': 'epg-claro.br.xml.gz',
           'oi': 'epg-oi.br.xml.gz', 'sky': 'epg-sky.br.xml.gz',
           'sky-uk': 'epg-sky.uk.xml.gz',
           'virgin-media': 'epg-virgin-media.uk.xml.gz',
           'movistar': 'epg-movistar.es.xml.gz',
           'orange-es': 'epg-orange.es.xml.gz',
           'canal-plus': 'epg-canal-plus.fr.xml.gz',
           'orange-fr': 'epg-orange.fr.xml.gz',
           'sky-it': 'epg-sky.it.xml.gz',
           'timvision': 'epg-timvision.it.xml.gz',
           'bell': 'epg-bell.ca.xml.gz',
           'rogers': 'epg-rogers.ca.xml.gz',
           'directv': 'epg-directv.us.xml.gz',
           'xfinity': 'epg-xfinity.us.xml.gz'}
PAISES = ('sky-uk', 'virgin-media', 'movistar', 'orange-es',
          'canal-plus', 'orange-fr', 'sky-it', 'timvision', 'bell',
          'rogers', 'directv', 'xfinity')
FONTE = '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf'


def base_identidade(cid):
    s = cid.lower()
    s = re.sub(r'\.(pt|br|qa|kr)$', '', s)
    partes = [p for p in re.split(r'[.\s_-]+', s) if p]
    partes = [p for p in partes if p not in ('hd', 'sd', 'uhd', '4k', '3')]
    return ''.join(partes)


# --- países novos: variantes, regionais e línguas partilham ---
# Variantes do mesmo canal (+1/+24, HD/SD), regionais do mesmo
# canal (BBC One, ITV1, France 3, CBC, CTV), versões de língua do
# mesmo canal (France 24 English/Français) e canais de eventos
# numerados do mesmo serviço (Sky Sport 252-259, Big Ten
# Overflow) partilham o logótipo oficial do canal por endereço,
# sem ficheiros duplicados. Canais distintos com o mesmo ficheiro
# por engano (Sky Sports Cricket e Sky Sports Golf com logótipo
# genérico) ficam registados como distintos e a guarda de
# duplicados da publicação mantém o ficheiro anterior até o
# logótipo correcto entrar.
TOKENS_REMOVER = set(
    """bay hd sd uhd 4k plus1 plus24 ireland ie uk gb fr it es ca
    us ca2 us2 mena europe english french francais east west
    atlantic pacific international canada north south alpes alsace
    aquitaine auvergne basse normandie bourgogne bretagne centre
    val de loire champagne ardenne corse via stella cote d azur
    franche comte haute languedoc roussillon limousin lorraine
    midi pyrenees nord pas calais nouvelle paris ile pays
    picardie poitou charentes provence rhone noa caen rouen
    halifax edmonton ottawa toronto vancouver victoria montreal
    anglia border scotland granada london meridian wales ci emid
    lon ne nw ni scot se sw wal wst wm yks sth yl johns st sault
    ste marie overflow ultra""".split())


def _tokens_pais(nome):
    import unicodedata
    n = unicodedata.normalize("NFKD", nome or "") \
        .encode("ascii", "ignore").decode().lower()
    saida = []
    for tok in re.split(r"[^a-z0-9]+", n):
        tok = re.sub(r"^\d+", "", tok)
        if tok and tok not in TOKENS_REMOVER and not tok.isdigit():
            saida.append(tok)
    return saida


def _sem_vogais(tok):
    return re.sub(r"[aeiou]", "", tok) if len(tok) > 3 else tok


def _tok_ok(x, y):
    return (x == y or x.startswith(y) or y.startswith(x)
            or x.endswith(y) or y.endswith(x)
            or _sem_vogais(x) == _sem_vogais(y))


def _bases_compativeis(a, b):
    if a == b:
        return True
    curto, longo = (a, b) if len(a) <= len(b) else (b, a)
    return all(_tok_ok(curto[i], longo[i])
               for i in range(len(curto)))


def _grupo_partilha_pais(bases):
    return all(_bases_compativeis(bases[0], b) for b in bases[1:])


def canonico(ficheiros):
    def chave(f):
        cid = f[:-4]
        penalidade = 0
        if re.search(r'\.(HD|SD|3)\.', cid):
            penalidade += 2
        if cid.endswith(('.HD', '.SD')):
            penalidade += 2
        return (penalidade, len(cid), cid)
    return sorted(ficheiros, key=chave)[0]


def tela512(img):
    img = img.convert('RGBA')
    caixa = img.getbbox()
    if caixa:
        img = img.crop(caixa)
    img.thumbnail((416, 416))
    tela = Image.new('RGBA', (512, 512), (0, 0, 0, 0))
    tela.paste(img, ((512 - img.width) // 2, (512 - img.height) // 2), img)
    return tela


def premiere_numerado(base_img, numero):
    tela = Image.new('RGBA', (512, 512), (0, 0, 0, 0))
    logo = base_img.convert('RGBA')
    caixa = logo.getbbox()
    if caixa:
        logo = logo.crop(caixa)
    logo.thumbnail((400, 220))
    tela.paste(logo, ((512 - logo.width) // 2, 110), logo)
    d = ImageDraw.Draw(tela)
    fonte = ImageFont.truetype(FONTE, 150)
    texto = str(numero)
    cx = d.textbbox((0, 0), texto, font=fonte)
    d.text(((512 - (cx[2] - cx[0])) // 2 - cx[0], 300), texto,
           fill=(0, 0, 0, 255), font=fonte)
    return tela


def texto_logo(nome):
    tela = Image.new('RGBA', (512, 512), (0, 0, 0, 0))
    d = ImageDraw.Draw(tela)
    tamanho = 90
    while tamanho > 20:
        fonte = ImageFont.truetype(FONTE, tamanho)
        cx = d.textbbox((0, 0), nome, font=fonte)
        if cx[2] - cx[0] <= 470:
            break
        tamanho -= 6
    cx = d.textbbox((0, 0), nome, font=fonte)
    d.text(((512 - (cx[2] - cx[0])) // 2 - cx[0],
            (512 - (cx[3] - cx[1])) // 2 - cx[1]),
           nome, fill=(255, 255, 255, 255), font=fonte)
    return tela


def main():
    relatorio = {}
    apagar_repo = []
    partilhas_epg = {}  # pacote -> {cid variante: cid canónico}
    def nomes_por_ficheiro(pacote, epg_ficheiro):
        mapa = {}
        caminho = os.path.join(BASE, epg_ficheiro)
        if not os.path.exists(caminho):
            return mapa
        try:
            tree = ET.parse(gzip.open(caminho, 'rb'))
        except Exception: # noqa: BLE001
            return mapa
        for c in tree.getroot().findall('channel'):
            ic = c.find('icon')
            if ic is not None and ic.get('src'):
                mapa[ic.get('src').rsplit('/', 1)[-1]] = \
                    c.findtext('display-name') or c.get('id') or ''
        return mapa

    def cid_por_ficheiro(pacote, epg_ficheiro):
        """Nos países novos o ficheiro é o identificador saneado;
        o mapa ficheiro -> canal lê-se dos ícones do EPG."""
        mapa = {}
        caminho = os.path.join(BASE, epg_ficheiro)
        if not os.path.exists(caminho):
            return mapa
        try:
            tree = ET.parse(gzip.open(caminho, 'rb'))
        except Exception:  # noqa: BLE001
            return mapa
        for c in tree.getroot().findall('channel'):
            ic = c.find('icon')
            if ic is not None and ic.get('src'):
                mapa[ic.get('src').rsplit('/', 1)[-1]] = c.get('id')
        return mapa

    for pacote, epg_ficheiro in PACOTES.items():
        pasta = os.path.join(os.environ.get('EPG_LOGOS_DIR', os.path.join(BASE, 'logos')), pacote)
        if not os.path.isdir(pasta):
            relatorio[pacote] = {'grupos': [], 'partilhas': {},
                                 'pasta_ausente': pasta}
            partilhas_epg[pacote] = {}
            continue
        fmap = cid_por_ficheiro(pacote, epg_ficheiro) \
            if pacote in PAISES else {}
        nmap = nomes_por_ficheiro(pacote, epg_ficheiro) \
            if pacote in PAISES else {}
        hashes = defaultdict(list)
        for f in sorted(os.listdir(pasta)):
            h = hashlib.sha256(open(os.path.join(pasta, f), 'rb').read())
            hashes[h.hexdigest()].append(f)
        grupos = []
        partilhas = {}
        for h, fs in hashes.items():
            if len(fs) < 2:
                continue
            if pacote in PAISES:
                bases_l = [_tokens_pais(nmap.get(f, f[:-4]))
                           for f in fs]
                bases = {' '.join(b) for b in bases_l}
                partilha = _grupo_partilha_pais(bases_l)
            else:
                bases = {base_identidade(fmap.get(f, f[:-4]))
                         for f in fs}
                partilha = len(bases) == 1
            grupos.append({'hash': h, 'ficheiros': fs,
                           'bases': sorted(bases)})
            if partilha:
                can = canonico(fs)
                for f in fs:
                    if f != can:
                        partilhas[fmap.get(f, f[:-4])] = \
                            fmap.get(can, can[:-4])
            else:
                # canais distintos: tratar caso a caso abaixo
                grupos[-1]['distintos'] = True
        relatorio[pacote] = {'grupos': grupos, 'partilhas': partilhas}
        partilhas_epg[pacote] = partilhas
    # --- casos distintos identificados ---
    # NOS: Daystar Español recebe o logótipo oficial com «Español»
    origem = os.path.join(BASE, 'vodafone-originais', '8976.png')
    destino = os.path.join(os.environ.get('EPG_LOGOS_DIR', os.path.join(BASE, 'logos')), 'nos', 'DaystarTVEspanol.pt.png')
    if os.path.exists(origem):
        im = Image.open(origem).convert('RGBA')
        tela512(im).save(destino)
    relatorio['nos']['distintos_resolvidos'] = [{
        'canal': 'DaystarTVEspanol.pt',
        'accao': 'logótipo oficial Daystar Español da plataforma '
                 'Vodafone, com a palavra Español lida no logótipo; '
                 'o ficheiro anterior era o Daystar genérico'}]
    # NOS: Arte Deutsch e Arte partilham a mesma marca arte
    partilhas_epg['nos']['ARTE.Deutsch.pt'] = 'arte.pt'
    relatorio['nos']['partilhas']['ARTE.Deutsch.pt'] = 'arte.pt'
    # Vivo: Premiere numerados criados a partir do oficial
    base_premiere = Image.open(
        os.path.join(os.environ.get('EPG_LOGOS_DIR', os.path.join(BASE, 'logos')), 'vivo', 'Premiere.br.png'))
    resolvidos_vivo = []
    for n in range(2, 10):
        premiere_numerado(base_premiere, n).save(
            os.path.join(os.environ.get('EPG_LOGOS_DIR', os.path.join(BASE, 'logos')), 'vivo', f'Premiere.{n}.br.png'))
        resolvidos_vivo.append({
            'canal': f'Premiere.{n}.br',
            'accao': f'logótipo numerado criado: oficial Premiere '
                     f'com o número {n} do canal'})
    # Vivo: canais de teste com texto do nome
    testes = {'Canal.De.Testes.br': 'Canal de Testes',
              'Canal.Teste.2.br': 'Canal Teste 2',
              'TESTE.10.br': 'TESTE 10', 'TESTE.9.br': 'TESTE 9'}
    for cid, nome in testes.items():
        p = os.path.join(os.environ.get('EPG_LOGOS_DIR', os.path.join(BASE, 'logos')), 'vivo', f'{cid}.png')
        if os.path.exists(p):
            texto_logo(nome).save(p)
            resolvidos_vivo.append({
                'canal': cid,
                'accao': f'logótipo de texto criado com o nome {nome}'})
    # Vivo: TV Justiça e TV Senado convertidos com o estilo final
    for cid in ('TV.JUSTICA.br', 'TV.SENADO.br'):
        p = os.path.join(os.environ.get('EPG_LOGOS_DIR', os.path.join(BASE, 'logos')), 'vivo', f'{cid}.png')
        fonte = Image.open(p).convert('RGBA')
        img, metodo, diag = converter(fonte)
        if img is None:
            img = texto_logo(cid.replace('.', ' ').replace(' br', ''))
            metodo = 'texto-criado'
        img.save(p)
        resolvidos_vivo.append({
            'canal': cid,
            'accao': f'conversão com marcas pretas e sombra uniforme '
                     f'({metodo}), por ordem das 11h06'})
    relatorio['vivo']['distintos_resolvidos'] = resolvidos_vivo
    # --- apagar duplicados variantes e reescrever ícones dos EPGs ---
    # NOS e DIGI ficam de fora do apagamento (regra): ficheiros repetidos ficam, cada
    # operadora com o seu logótipo original próprio na sua pasta.
    for pacote, epg_ficheiro in PACOTES.items():
        if pacote in ('nos', 'digi'):
            relatorio[pacote]['repetidos_mantidos'] = True
            continue
        partilhas = partilhas_epg[pacote]
        if not partilhas:
            continue
        pasta = os.path.join(os.environ.get('EPG_LOGOS_DIR', os.path.join(BASE, 'logos')), pacote)
        fmap = cid_por_ficheiro(pacote, epg_ficheiro) \
            if pacote in PAISES else {}
        inv_fmap = {v: k for k, v in fmap.items()}
        for variante in partilhas:
            ficheiro = inv_fmap.get(variante, f'{variante}.png')
            p = os.path.join(pasta, ficheiro)
            if os.path.exists(p):
                os.remove(p)
            apagar_repo.append(f'logos/{pacote}/{ficheiro}')
        caminho = os.path.join(BASE, epg_ficheiro)
        if not os.path.exists(caminho):
            relatorio[pacote]['epg_ausente'] = epg_ficheiro
            continue
        tree = ET.parse(gzip.open(caminho, 'rb'))
        raiz = tree.getroot()
        for c in raiz.findall('channel'):
            cid = c.get('id')
            if cid in partilhas:
                ic = c.find('icon')
                if ic is None:
                    ic = ET.SubElement(c, 'icon')
                ficheiro_can = inv_fmap.get(
                    partilhas[cid], f'{partilhas[cid]}.png')
                ic.set('src', 'https://raw.githubusercontent.com/'
                       f'riverpso/epg/main/logos/{pacote}/'
                       f'{ficheiro_can}')
        _tmp = caminho + '.tmp'
        with gzip.open(_tmp, 'wb') as f:
            tree.write(f, encoding='utf-8', xml_declaration=True)
        os.replace(_tmp, caminho)
        relatorio[pacote]['epg_reescrito'] = epg_ficheiro
    # Vodafone: SPORTTV1 partilha SPORTTV
    caminho = os.path.join(BASE, 'epg-vodafone.pt.xml.gz')
    if not os.path.exists(caminho):
        relatorio['vodafone'] = {'epg_ausente': 'epg-vodafone.pt.xml.gz'}
        caminho = None
    tree = ET.parse(gzip.open(caminho, 'rb')) if caminho else None
    if tree is not None:
        for c in tree.getroot().findall('channel'):
            if c.get('id') == 'SPORTTV1.pt':
                ic = c.find('icon')
                if ic is None:
                    ic = ET.SubElement(c, 'icon')
                ic.set('src', 'https://raw.githubusercontent.com/riverpso/'
                       'epg/main/logos/vodafone/SPORTTV.pt.png')
        _tmp = caminho + '.tmp'
        with gzip.open(_tmp, 'wb') as f:
            tree.write(f, encoding='utf-8', xml_declaration=True)
        os.replace(_tmp, caminho)
        apagar_repo.append('logos/vodafone/SPORTTV1.pt.png')
    # Original: mapa de canónicos para o repositório
    pasta = os.path.join(os.environ.get('EPG_LOGOS_DIR', os.path.join(BASE, 'logos')), 'original')
    hashes = defaultdict(list)
    for f in sorted(os.listdir(pasta)):
        _caminho = os.path.join(pasta, f)
        if not os.path.isfile(_caminho):
            continue
        h = hashlib.sha256(open(_caminho, 'rb').read())
        hashes[h.hexdigest()].append(f)
    mapa_original = {}
    for h, fs in hashes.items():
        if len(fs) < 2:
            continue
        can = canonico(fs)
        for f in fs:
            if f != can:
                mapa_original[f[:-4]] = can[:-4]
                apagar_repo.append(f'logos/original/{f}')
    relatorio['original'] = {'partilhas': mapa_original,
                             'grupos': sum(1 for v in hashes.values()
                                           if len(v) > 1)}
    relatorio['apagar_repo'] = sorted(set(apagar_repo))
    with open(os.path.join(BASE, 'dedup-relatorio.json'), 'w') as f:
        json.dump(relatorio, f, ensure_ascii=False, indent=1)
    for pacote in PACOTES:
        print(pacote, 'partilhas:', len(partilhas_epg[pacote]))
    print('original partilhas:', len(mapa_original))
    print('apagar no repo:', len(relatorio['apagar_repo']))


if __name__ == '__main__':
    main()
