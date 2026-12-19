#!/usr/bin/env python3
"""Pacotes de logótipos por operadora, PNG transparente 512x512.

Pacotes: vodafone (branco), nos (cores oficiais NOS), digi (cores oficiais
DIGI), original (cores oficiais), vivo, claro, oi e sky (cores oficiais de
cada operadora) e as doze operadoras a cores dos outros países: sky-uk,
virgin-media, movistar, orange-es, canal-plus, orange-fr, sky-it,
timvision, bell, rogers, directv e xfinity. Origem de cada logótipo
registada em logos-origens.json.

Regras dos logótipos: oficiais a
cores do próprio canal, nunca de outra operadora, nunca brancos
Vodafone nas operadoras a cores; cada operadora guarda o seu
ficheiro mesmo repetido, sem partilha forçada entre operadoras;
PNG transparente 512x512 com transparência incluída (tamanhos
dizem-se sempre com a transparência incluída), margem mínima de
12px em todos os lados, proporções intactas sem esticar nem
esmagar, sem logótipo cortado; sem letras HD no desenho quando
existe variante sem HD; marca oficial genuinamente monocromática
fica registada como tal com fonte; logótipo sem cor encontrado
mantém-se com razão registada, sem desenho inventado.
"""
import base64
import gzip
import io
import json
import os
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor

from PIL import Image, ImageDraw, ImageFont, ImageOps

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from build_operadoras import BASE, canon, http_get # noqa: E402

LOGOS = os.environ.get('EPG_LOGOS_DIR', f'{BASE}/logos')
RAW = 'https://raw.githubusercontent.com/riverpso/epg/main/logos'
FONTE = '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf'
MARGEM = 48
CAIXA = 512 - 2 * MARGEM

# Desenho final (19 de Dezembro de 2026): a construção diária não
# cria logótipos. Este módulo, no caminho diário, apenas lê os
# ficheiros existentes nas pastas e mapeia canais para ficheiros
# guardados; perante ficheiro em falta o canal sai sem ícone e a
# falta regista-se. As funções de criação e conversão (texto,
# branco, cor, baixar e fontes das plataformas) ficam como
# ferramenta externa ao caminho diário e recusam execução sem
# EPG_FERRAMENTA_LOGOS=1.
sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
try:
    import logos_mecanico as _lm
except Exception:  # noqa: BLE001
    _lm = None

FALTAS = []
PARTILHAS_SINALIZADAS = []


def _exigir_ferramenta():
    if os.environ.get('EPG_FERRAMENTA_LOGOS') != '1':
        raise RuntimeError(
            'criação de logótipos fora do caminho diário: definir '
            'EPG_FERRAMENTA_LOGOS=1 apenas em trabalho externo à '
            'construção diária')


def _pais(cid):
    if _lm is not None:
        return _lm.pais_do_id(cid)
    tok = cid.rsplit('.', 1)[-1].lower() if '.' in cid else ''
    return {'pt': 'PT', 'br': 'BR', 'us': 'US', 'uk': 'GB',
            'es': 'ES', 'fr': 'FR', 'it': 'IT', 'ca': 'CA'}.get(tok, '??')


def _registar_falta(cid, nome, pacote, ficheiro, guia):
    if _lm is not None:
        FALTAS.append(_lm.entrada_falta(cid, nome, pacote, ficheiro,
                                        guia))
    else:
        FALTAS.append({'canal_id': cid, 'nome_exibicao': nome or cid,
                       'pacote': pacote, 'pais': _pais(cid),
                       'ficheiro_esperado': ficheiro, 'guia': guia,
                       'razao': 'ficheiro em falta na pasta'})

CACHE_IMG = {}
CACHE_DIR = os.environ.get('EPG_LOGOS_CACHE', f'{BASE}/logos-cache')
os.makedirs(CACHE_DIR, exist_ok=True)


def baixar(url):
    _exigir_ferramenta()
    if url in CACHE_IMG:
        return CACHE_IMG[url]
    import hashlib
    chave = hashlib.sha1(url.encode('utf-8')).hexdigest()
    caminho = f'{CACHE_DIR}/{chave}.bin'
    if os.path.exists(caminho):
        dados = open(caminho, 'rb').read() or None
        CACHE_IMG[url] = dados
        return dados
    dados = None
    try:
        dados = http_get(url, timeout=30)
    except Exception: # noqa: BLE001
        dados = None
    if dados:
        open(caminho, 'wb').write(dados)
    CACHE_IMG[url] = dados
    return dados


def url_png(url):
    """Converte URL SVG da Wikimedia para miniatura PNG."""
    if url and 'upload.wikimedia.org' in url and url.lower().endswith('.svg'):
        nome = url.rsplit('/', 1)[-1]
        return url.replace('/wikipedia/', '/wikipedia/thumb/', 1) + \
            f'/512px-{nome}.png'
    return url


def abrir_imagem(dados):
    if not dados:
        return None
    try:
        img = Image.open(io.BytesIO(dados))
        img.load()
        return img.convert('RGBA')
    except Exception: # noqa: BLE001
        return None


def mascara(img):
    """Máscara de silhueta. Alfa por defeito; distância à cor dominante
    quando ela reduz a cobertura face ao alfa (logótipos em caixas de cor
    e bolas com texto)."""
    alfa = img.split()[3]
    hist_a = alfa.histogram()
    cobertura_alfa = sum(hist_a[128:]) / max(1, img.width * img.height)
    pequeno = img.resize((64, 64)).convert('RGBA')
    contagem = {}
    for r, g, b, a in pequeno.getdata():
        if a > 200:
            chave = (r // 32, g // 32, b // 32)
            contagem[chave] = contagem.get(chave, 0) + 1
    if contagem:
        (dr, dg, db), n_dom = max(contagem.items(), key=lambda kv: kv[1])
        total_opaco = sum(contagem.values())
        if n_dom > total_opaco * 0.35:
            fundo = (dr * 32 + 16, dg * 32 + 16, db * 32 + 16)
            rgb = img.convert('RGB')
            dados = []
            for r, g, b in rgb.getdata():
                d = max(abs(r - fundo[0]), abs(g - fundo[1]),
                        abs(b - fundo[2]))
                dados.append(min(255, d * 3))
            dist = Image.new('L', img.size)
            dist.putdata(dados)
            from PIL import ImageChops
            masc = ImageChops.multiply(alfa, dist)
            hist = masc.histogram()
            cobertura = sum(hist[128:]) / max(1, img.width * img.height)
            if (cobertura_alfa > 0.55 and 0.02 < cobertura < 0.85):
                return masc
    if cobertura_alfa < 0.98:
        return alfa
    px = img.load()
    cantos = [px[0, 0][:3], px[img.width - 1, 0][:3],
              px[0, img.height - 1][:3], px[img.width - 1, img.height - 1][:3]]
    fundo = tuple(sum(c[i] for c in cantos) // 4 for i in range(3))
    rgb = img.convert('RGB')
    dados = []
    for r, g, b in rgb.getdata():
        d = max(abs(r - fundo[0]), abs(g - fundo[1]), abs(b - fundo[2]))
        dados.append(min(255, d * 3))
    diff = Image.new('L', img.size)
    diff.putdata(dados)
    return diff


def caixa_util(alfa):
    limiar = alfa.point(lambda v: 255 if v > 20 else 0)
    return limiar.getbbox()


def tela(masc, cor=(255, 255, 255)):
    caixa = caixa_util(masc)
    if not caixa:
        return None
    masc = masc.crop(caixa)
    escala = min(CAIXA / masc.width, CAIXA / masc.height)
    masc = masc.resize((max(1, round(masc.width * escala)),
                        max(1, round(masc.height * escala))), Image.LANCZOS)
    saida = Image.new('RGBA', (512, 512), (0, 0, 0, 0))
    branco = Image.new('RGBA', masc.size, cor + (255,))
    saida.paste(branco, ((512 - masc.width) // 2, (512 - masc.height) // 2),
                masc)
    return saida


def branco(img):
    _exigir_ferramenta()
    return tela(mascara(img))


def cor(img):
    _exigir_ferramenta()
    # fundo preto opaco (ícones NOS via mage) passa a transparência
    alfa = img.split()[3]
    if sum(alfa.histogram()[250:]) > img.width * img.height * 0.98:
        px = img.load()
        cantos = [px[0, 0][:3], px[img.width - 1, 0][:3],
                  px[0, img.height - 1][:3],
                  px[img.width - 1, img.height - 1][:3]]
        if all(max(c) < 30 for c in cantos):
            dados = []
            for r, g, b, _a in img.getdata():
                dados.append(max(0, min(255, (max(r, g, b) - 15) * 4)))
            novo_alfa = Image.new('L', img.size)
            novo_alfa.putdata(dados)
            img = img.copy()
            img.putalpha(novo_alfa)
    caixa = caixa_util(img.split()[3]) or (0, 0, img.width, img.height)
    img = img.crop(caixa)
    escala = min(CAIXA / img.width, CAIXA / img.height)
    img = img.resize((max(1, round(img.width * escala)),
                      max(1, round(img.height * escala))), Image.LANCZOS)
    saida = Image.new('RGBA', (512, 512), (0, 0, 0, 0))
    saida.paste(img, ((512 - img.width) // 2, (512 - img.height) // 2), img)
    return saida


def texto(nome):
    _exigir_ferramenta()
    saida = Image.new('RGBA', (512, 512), (0, 0, 0, 0))
    desenho = ImageDraw.Draw(saida)
    palavras = nome.split()
    for tamanho in (92, 76, 62, 50, 42, 36, 30, 24, 20, 16):
        fonte = ImageFont.truetype(FONTE, tamanho)
        linhas, atual = [], ''
        for p in palavras:
            teste = (atual + ' ' + p).strip()
            if desenho.textlength(teste, font=fonte) <= CAIXA:
                atual = teste
            else:
                if atual:
                    linhas.append(atual)
                atual = p
        if atual:
            linhas.append(atual)
        alt = tamanho + 10
        if len(linhas) * alt <= CAIXA and all(
                desenho.textlength(l, font=fonte) <= CAIXA for l in linhas):
            y = (512 - len(linhas) * alt) // 2
            for l in linhas:
                w = desenho.textlength(l, font=fonte)
                desenho.text(((512 - w) / 2, y), l, font=fonte,
                             fill=(255, 255, 255, 255))
                y += alt
            return saida
    # Nunca devolver imagem vazia: último recurso com o tamanho
    # mínimo e quebra por caracteres.
    fonte = ImageFont.truetype(FONTE, 16)
    linhas, atual = [], ''
    for ch in nome:
        teste = atual + ch
        if desenho.textlength(teste, font=fonte) <= CAIXA:
            atual = teste
        else:
            linhas.append(atual)
            atual = ch
    if atual:
        linhas.append(atual)
    alt = 26
    y = max(0, (512 - len(linhas) * alt) // 2)
    for l in linhas:
        w = desenho.textlength(l, font=fonte)
        desenho.text(((512 - w) / 2, y), l, font=fonte,
                     fill=(255, 255, 255, 255))
        y += alt
    return saida


PAISES = ("sky-uk", "virgin-media", "movistar", "orange-es",
          "canal-plus", "orange-fr", "sky-it", "timvision", "bell",
          "rogers", "directv", "xfinity")


def tem_cor(img):
    """Cor medida: fracção de píxeis opacos com croma relevante."""
    try:
        import numpy as np
        arr = np.asarray(img.convert("RGBA")).astype("int32")
        opaco = arr[..., 3] > 200
        if opaco.sum() < 20:
            return False
        rgb = arr[..., :3][opaco]
        croma = rgb.max(axis=1) - rgb.min(axis=1)
        frac = float((croma > 30).mean())
        return bool(frac >= 0.02 or (croma.max() > 80 and frac >= 0.003))
    except Exception:  # noqa: BLE001
        return False


def ficheiro_pais(cid, usados):
    """Nome de ficheiro do logótipo de um canal dos países novos:
    identificador saneado, único dentro do pacote."""
    import hashlib
    import unicodedata
    n = unicodedata.normalize("NFKD", cid).encode("ascii", "ignore") \
        .decode()
    n = re.sub(r"[^A-Za-z0-9._-]", "-", n)
    nome = n + ".png"
    if nome in usados and usados[nome] != cid:
        nome = n + "-" + hashlib.sha1(cid.encode()).hexdigest()[:8] \
            + ".png"
    usados[nome] = cid
    return nome


def reescreve_paises(entrada, saida, pacote, mapa_ficheiros):
    """Como reescreve, mas o ícone de cada canal aponta para o
    ficheiro saneado do pacote da operadora."""
    # repetidos exactos pelo mesmo hash partilham o endereço do
    # ficheiro canónico; os ficheiros guardados ficam como estão
    import hashlib as _hashlib
    _por_hash = {}
    for _cid, _fn in mapa_ficheiros.items():
        _p = f'{LOGOS}/{pacote}/{_fn}'
        if os.path.exists(_p):
            _h = _hashlib.sha256(open(_p, 'rb').read()).hexdigest()
            _por_hash.setdefault(_h, []).append(_fn)
    _canonico_fn = {}
    for _grupo in _por_hash.values():
        if len(_grupo) < 2:
            continue
        _can = sorted(set(_grupo), key=lambda c: (len(c), c))[0]
        for _fn in _grupo:
            _canonico_fn[_fn] = _can
    mapa_ficheiros = {c: _canonico_fn.get(f, f)
                      for c, f in mapa_ficheiros.items()}
    with gzip.open(entrada, "rb") as fin, gzip.open(saida, "wb") as fout:
        fout.write(b"<?xml version='1.0' encoding='utf-8'?>\n")
        contexto = ET.iterparse(fin, events=("start", "end"))
        aberto = False
        for ev, el in contexto:
            if ev == "start" and el.tag == "tv" and not aberto:
                attrs = "".join(f' {k}="{ET._escape_attrib(v)}"'
                                for k, v in el.attrib.items())
                fout.write(f"<tv{attrs}>\n".encode("utf-8"))
                aberto = True
            elif ev == "end" and el.tag == "channel":
                cid = el.get("id", "")
                for ic in el.findall("icon"):
                    el.remove(ic)
                _fn = mapa_ficheiros.get(cid, cid + '.png')
                if os.path.exists(f'{LOGOS}/{pacote}/{_fn}'):
                    novo = ET.Element(
                        "icon",
                        {"src": f"{RAW}/{pacote}/{_fn}"})
                    pos = 0
                    for i, filho in enumerate(el):
                        if filho.tag == "display-name":
                            pos = i + 1
                    el.insert(pos, novo)
                else:
                    _dn = el.find('display-name')
                    _registar_falta(
                        cid,
                        (_dn.text if _dn is not None else cid) or cid,
                        pacote, _fn, os.path.basename(saida))
                fout.write(ET.tostring(el, encoding="utf-8") + b"\n")
                el.clear()
            elif ev == "end" and el.tag == "programme":
                fout.write(ET.tostring(el, encoding="utf-8") + b"\n")
                el.clear()
        fout.write(b"</tv>\n")


# ------------------------------------------------------------- fontes logos
def logos_digi():
    _exigir_ferramenta()
    t = open(f'{BASE}/digi-canais.html', encoding='utf-8').read()
    saida = {}
    for m in re.finditer(r'<img src="data:image/png;base64,([^"]+)" '
                         r'alt="([^"]+)"', t):
        try:
            img = abrir_imagem(base64.b64decode(m.group(1)))
        except Exception: # noqa: BLE001
            img = None
        if img:
            saida[canon(m.group(2))] = img
    return saida


def logos_nos():
    _exigir_ferramenta()
    from build_operadoras import nos_headers
    chave, headers = nos_headers()
    lista = json.loads(http_get(
        f'https://api.clg.nos.pt/nostv/ott/channels/guest?client_id={chave}',
        headers, timeout=45))
    saida = {}

    def buscar(c):
        imgs = c.get('Images') or []
        for im in imgs:
            url = im.get('Url') or ''
            if url:
                mage = ('https://mage.stream.nos.pt/mage/v1/Images'
                        f'?sourceUri={urllib.parse.quote(url, safe="")}'
                        f'&profile=ott_1_452x340&client_id={chave}')
                try:
                    img = abrir_imagem(http_get(mage, headers, timeout=30))
                except Exception: # noqa: BLE001
                    img = None
                if img:
                    # ícone cortado pelo mage: conteúdo encostado às duas
                    # margens laterais fica fora e entra o oficial
                    cinz = img.convert('L')
                    col_esq = [cinz.getpixel((x, y)) for x in range(3)
                               for y in range(img.height)]
                    col_dir = [cinz.getpixel((img.width - 1 - x, y))
                               for x in range(3) for y in range(img.height)]
                    cortado = (sum(1 for v in col_esq if v > 40) > 5
                               and sum(1 for v in col_dir if v > 40) > 5)
                    if not cortado:
                        return canon(c.get('Name') or ''), img
        return canon(c.get('Name') or ''), None

    with ThreadPoolExecutor(max_workers=12) as ex:
        for chave_nome, img in ex.map(buscar, lista):
            if img:
                saida[chave_nome] = img
    return saida


def logos_vivo():
    _exigir_ferramenta()
    from build_operadoras_br import VIVO_CANAIS_URL
    saida = {}
    try:
        dados = json.loads(http_get(VIVO_CANAIS_URL, timeout=60))
    except Exception: # noqa: BLE001
        return saida
    for c in dados.get('Content', {}).get('List', []):
        imgs = (c.get('Images') or {})
        for tipo in ('Logo', 'Icon'):
            for im in imgs.get(tipo) or []:
                url = im.get('Url')
                if url:
                    img = abrir_imagem(baixar(url_png(url)))
                    if img:
                        saida[canon(c.get('Name') or '')] = img
                    break
            if canon(c.get('Name') or '') in saida:
                break
    return saida


def logos_claro():
    _exigir_ferramenta()
    from build_operadoras_br import GK_HEADERS
    saida = {}
    try:
        url = ('https://programacao.claro.com.br/gatekeeper/canal/select'
               '?q=id_cidade:1&rows=400&wt=json&sort=cn_canal+asc'
               '&fl=id_canal+st_canal+cn_canal+nome+url_imagem+id_cidade'
               '&fq=nome:*&fq=id_categoria:*')
        dados = json.loads(http_get(url, GK_HEADERS, timeout=30))
        for c in dados['response']['docs']:
            u = c.get('url_imagem')
            if u:
                img = abrir_imagem(baixar(url_png(u)))
                if img:
                    saida[canon(c.get('nome') or '')] = img
    except Exception: # noqa: BLE001
        pass
    return saida


def icones_resolvedor(caminho):
    """Ícones já resolvidos num ficheiro EPG: {canal_id: url}."""
    saida = {}
    with gzip.open(caminho, 'rb') as f:
        for _ev, el in ET.iterparse(f, events=('end',)):
            if el.tag == 'channel':
                ic = el.find('icon')
                if ic is not None and ic.get('src'):
                    saida[el.get('id')] = ic.get('src')
                el.clear()
            elif el.tag == 'programme':
                break
    return saida


def canais_de(caminho):
    saida = {}
    with gzip.open(caminho, 'rb') as f:
        for _ev, el in ET.iterparse(f, events=('end',)):
            if el.tag == 'channel':
                nomes = [(dn.text or '') for dn in el.findall('display-name')]
                saida[el.get('id')] = nomes[0] if nomes else el.get('id')
                el.clear()
            elif el.tag == 'programme':
                break
    return saida


def reescreve(entrada, saida, pacote):
    # repetidos exactos pelo mesmo hash partilham o endereço do
    # ficheiro canónico; os ficheiros guardados ficam como estão
    import hashlib as _hashlib
    _ids = []
    with gzip.open(entrada, 'rt', encoding='utf-8',
                   errors='ignore') as _f:
        for _linha in _f:
            _m = re.search(r'<channel id="([^"]+)"', _linha)
            if _m:
                _ids.append(_m.group(1))
            if '<programme' in _linha:
                break
    _por_hash = {}
    for _cid in _ids:
        _p = f'{LOGOS}/{pacote}/{_cid}.png'
        if os.path.exists(_p):
            _h = _hashlib.sha256(open(_p, 'rb').read()).hexdigest()
            _por_hash.setdefault(_h, []).append(_cid)
    _canonico = {}
    for _grupo in _por_hash.values():
        if len(_grupo) < 2:
            continue
        _can = sorted(_grupo, key=lambda c: (len(c), c))[0]
        for _cid in _grupo:
            _canonico[_cid] = _can
    with gzip.open(entrada, 'rb') as fin, gzip.open(saida, 'wb') as fout:
        fout.write(b"<?xml version='1.0' encoding='utf-8'?>\n")
        contexto = ET.iterparse(fin, events=('start', 'end'))
        aberto = False
        for ev, el in contexto:
            if ev == 'start' and el.tag == 'tv' and not aberto:
                attrs = ''.join(f' {k}="{ET._escape_attrib(v)}"'
                                for k, v in el.attrib.items())
                fout.write(f'<tv{attrs}>\n'.encode('utf-8'))
                aberto = True
            elif ev == 'end' and el.tag == 'channel':
                cid = el.get('id', '')
                for ic in el.findall('icon'):
                    el.remove(ic)
                _fn = _canonico.get(cid, cid) + '.png'
                if os.path.exists(f'{LOGOS}/{pacote}/{_fn}'):
                    novo = ET.Element(
                        'icon', {'src': f'{RAW}/{pacote}/{_fn}'})
                    pos = 0
                    for i, filho in enumerate(el):
                        if filho.tag == 'display-name':
                            pos = i + 1
                    el.insert(pos, novo)
                else:
                    _dn = el.find('display-name')
                    _registar_falta(
                        cid,
                        (_dn.text if _dn is not None else cid) or cid,
                        pacote, cid + '.png', os.path.basename(saida))
                fout.write(ET.tostring(el, encoding='utf-8') + b'\n')
                el.clear()
            elif ev == 'end' and el.tag == 'programme':
                fout.write(ET.tostring(el, encoding='utf-8') + b'\n')
                el.clear()
        fout.write(b'</tv>\n')


def folha_contacto(pacote, ids, nomes, destino, mapa_ficheiros=None):
    def _f(i):
        return (mapa_ficheiros or {}).get(i, f'{i}.png')
    sel = [i for i in ids if os.path.exists(f'{LOGOS}/{pacote}/{_f(i)}')][:24]
    if not sel:
        return
    cols = 6
    linhas = (len(sel) + cols - 1) // cols
    folha = Image.new('RGB', (cols * 180, linhas * 200), (24, 24, 28))
    desenho = ImageDraw.Draw(folha)
    fonte = ImageFont.truetype(FONTE, 15)
    for n, cid in enumerate(sel):
        img = Image.open(f'{LOGOS}/{pacote}/{_f(cid)}').resize((150, 150))
        x, y = (n % cols) * 180 + 15, (n // cols) * 200 + 8
        folha.paste(img, (x, y), img)
        desenho.text((x, y + 156), nomes.get(cid, cid)[:24], font=fonte,
                     fill=(220, 220, 220))
    folha.save(destino)


def main():
    operadoras = {
        'vodafone': ('epg-vodafone.pt', 'vodafone'),
        'nos': ('epg-nos.pt', 'nos'),
        'digi': ('epg-digi.pt', 'digi'),
        'vivo': ('epg-vivo.br', 'vivo'),
        'claro': ('epg-claro.br', 'claro'),
        'oi': ('epg-oi.br', 'oi'),
        'sky': ('epg-sky.br', 'sky'),
        'sky-uk': ('epg-sky.uk', 'sky-uk'),
        'virgin-media': ('epg-virgin-media.uk', 'virgin-media'),
        'movistar': ('epg-movistar.es', 'movistar'),
        'orange-es': ('epg-orange.es', 'orange-es'),
        'canal-plus': ('epg-canal-plus.fr', 'canal-plus'),
        'orange-fr': ('epg-orange.fr', 'orange-fr'),
        'sky-it': ('epg-sky.it', 'sky-it'),
        'timvision': ('epg-timvision.it', 'timvision'),
        'bell': ('epg-bell.ca', 'bell'),
        'rogers': ('epg-rogers.ca', 'rogers'),
        'directv': ('epg-directv.us', 'directv'),
        'xfinity': ('epg-xfinity.us', 'xfinity'),
    }
    # Desenho final: leitura apenas. Nenhum logótipo é criado,
    # convertido ou descarregado nesta etapa. Canal com ficheiro
    # guardado na pasta recebe o endereço desse ficheiro; canal
    # sem ficheiro sai sem ícone e a falta regista-se para o
    # campo logos_em_falta do relatório da execução.
    origens_ant = {}
    try:
        with open(f'{BASE}/logos-origens.json', encoding='utf-8') as fh:
            origens_ant = json.load(fh).get('origens', {})
    except Exception:  # noqa: BLE001
        origens_ant = {}

    def contagens_de(detalhe):
        cont = {'guardado': 0, 'oficial_convertido': 0, 'criado': 0,
                'sem': 0}
        for valor in detalhe.values():
            v = str(valor)
            if v == 'em-falta':
                cont['sem'] += 1
            elif 'criado' in v:
                cont['criado'] += 1
            elif v in ('guardado',):
                cont['guardado'] += 1
            else:
                cont['oficial_convertido'] += 1
        return cont

    origens = {}
    contagens = {}
    todos = {}

    for op, (base_ficheiro, pacote) in operadoras.items():
        resolvido = f'{BASE}/epg-{op}-resolvido.xml.gz'
        if not os.path.exists(resolvido):
            print(op, 'sem resolvido: pacote mantido', flush=True)
            continue
        try:
            canais = canais_de(resolvido)
        except Exception as e:  # noqa: BLE001
            print(op, f'resolvido ilegível ({e}): pacote mantido',
                  flush=True)
            continue
        todos.update(canais)
        if op == 'vodafone':
            continue
        origens[op] = {}
        if op in PAISES:
            usados_p = {}
            mapa_ficheiros = {}
            for cid, nome in canais.items():
                mapa_ficheiros[cid] = ficheiro_pais(cid, usados_p)
            for cid, nome in canais.items():
                destino = f'{LOGOS}/{pacote}/{mapa_ficheiros[cid]}'
                if os.path.exists(destino):
                    origens[op][cid] = origens_ant.get(
                        op, {}).get(cid, 'guardado')
                else:
                    origens[op][cid] = 'em-falta'
                    _registar_falta(cid, nome, pacote,
                                    mapa_ficheiros[cid],
                                    f'{base_ficheiro}.xml.gz')
            contagens[op] = contagens_de(origens[op])
            reescreve_paises(resolvido, f'{BASE}/{base_ficheiro}.xml.gz',
                             pacote, mapa_ficheiros)
            folha_contacto(pacote, sorted(canais), canais,
                           f'{BASE}/contacto-{pacote}.png',
                           mapa_ficheiros)
            print(op, contagens[op], flush=True)
            continue
        for cid, nome in canais.items():
            destino = f'{LOGOS}/{pacote}/{cid}.png'
            if os.path.exists(destino):
                origens[op][cid] = origens_ant.get(op, {}).get(
                    cid, 'guardado')
            else:
                origens[op][cid] = 'em-falta'
                _registar_falta(cid, nome, pacote, f'{cid}.png',
                                f'{base_ficheiro}.xml.gz')
        contagens[op] = contagens_de(origens[op])
        reescreve(resolvido, f'{BASE}/{base_ficheiro}.xml.gz', pacote)
        folha_contacto(pacote, sorted(canais), canais,
                       f'{BASE}/contacto-{pacote}.png')
        print(op, contagens[op], flush=True)

    origens['original'] = {}
    for cid, nome in todos.items():
        destino = f'{LOGOS}/original/{cid}.png'
        if os.path.exists(destino):
            origens['original'][cid] = origens_ant.get(
                'original', {}).get(cid, 'guardado')
        else:
            origens['original'][cid] = 'em-falta'
    contagens['original'] = contagens_de(origens['original'])
    folha_contacto('original', sorted(todos), todos,
                   f'{BASE}/contacto-original.png')
    print('original', contagens['original'], flush=True)

    json.dump({'contagens': contagens, 'origens': origens},
              open(f'{BASE}/logos-origens.json', 'w', encoding='utf-8'),
              ensure_ascii=False, indent=1)
    relatorio = {
        'faltas': FALTAS,
        'partilhas_sinalizadas': PARTILHAS_SINALIZADAS,
        'contagens': contagens,
    }
    json.dump(relatorio,
              open(f'{BASE}/pacotes-logos-relatorio.json', 'w',
                   encoding='utf-8'),
              ensure_ascii=False, indent=1)
    print('OK')

if __name__ == '__main__':
    main()
