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

CACHE_IMG = {}
CACHE_DIR = os.environ.get('EPG_LOGOS_CACHE', f'{BASE}/logos-cache')
os.makedirs(CACHE_DIR, exist_ok=True)


def baixar(url):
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
    return tela(mascara(img))


def cor(img):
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
    saida = Image.new('RGBA', (512, 512), (0, 0, 0, 0))
    desenho = ImageDraw.Draw(saida)
    palavras = nome.split()
    for tamanho in (92, 76, 62, 50, 42, 36):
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
                if not os.path.exists(f'{LOGOS}/{pacote}/{_fn}'):
                    _dn = el.find('display-name')
                    texto((_dn.text if _dn is not None else cid)
                          or cid).save(f'{LOGOS}/{pacote}/{_fn}')
                novo = ET.Element(
                    "icon",
                    {"src": f"{RAW}/{pacote}/{_fn}"})
                pos = 0
                for i, filho in enumerate(el):
                    if filho.tag == "display-name":
                        pos = i + 1
                el.insert(pos, novo)
                fout.write(ET.tostring(el, encoding="utf-8") + b"\n")
                el.clear()
            elif ev == "end" and el.tag == "programme":
                fout.write(ET.tostring(el, encoding="utf-8") + b"\n")
                el.clear()
        fout.write(b"</tv>\n")


# ------------------------------------------------------------- fontes logos
def logos_digi():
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
                if not os.path.exists(f'{LOGOS}/{pacote}/{_fn}'):
                    _dn = el.find('display-name')
                    texto((_dn.text if _dn is not None else cid)
                          or cid).save(f'{LOGOS}/{pacote}/{_fn}')
                novo = ET.Element('icon', {'src': f'{RAW}/{pacote}/{_fn}'})
                pos = 0
                for i, filho in enumerate(el):
                    if filho.tag == 'display-name':
                        pos = i + 1
                el.insert(pos, novo)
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
    # Pacotes corrigidos a cores por operadora dos países novos
    # (logos-<slug>-corrigidos, quando existirem): prioridade
    # máxima, guardados como estão. Nunca conversão branca
    # Vodafone e nunca logótipo de outra operadora.
    corrigidos_paises = {}
    for slug_p in PAISES:
        pasta_p = os.path.join(os.path.dirname(
            os.path.abspath(__file__)), f'logos-{slug_p}-corrigidos')
        if os.path.isdir(pasta_p):
            for nome_f in sorted(os.listdir(pasta_p)):
                if nome_f.endswith('.png'):
                    try:
                        corrigidos_paises[(slug_p, nome_f[:-4])] = \
                            Image.open(os.path.join(
                                pasta_p, nome_f)).convert('RGBA')
                    except Exception: # noqa: BLE001
                        pass
    print('Países corrigidos', len(corrigidos_paises), flush=True)
    # Os logótipos vivem nas pastas públicas logos e são lidos
    # directamente daí. Este passo não reconstrói pacotes: só
    # cria logótipo para canal novo sem logótipo na pasta ou
    # perante ficheiro em falta. As fontes das plataformas só
    # são consultadas quando falta algum logótipo.
    _fontes = {}

    def fonte(nome):
        if nome not in _fontes:
            try:
                _fontes[nome] = {'digi': logos_digi, 'nos': logos_nos,
                                 'vivo': logos_vivo,
                                 'claro': logos_claro}[nome]()
            except Exception as e:  # noqa: BLE001
                print(nome.upper(), 'fonte inacessível:', e,
                      flush=True)
                _fontes[nome] = {}
            print(nome.upper(), len(_fontes[nome]), flush=True)
        return _fontes[nome]

    origens_ant = {}
    try:
        with open(f'{BASE}/logos-origens.json', encoding='utf-8') as fh:
            origens_ant = json.load(fh).get('origens', {})
    except Exception:  # noqa: BLE001
        origens_ant = {}

    origens = {}
    contagens = {}
    todos = {}

    for op, (base_ficheiro, pacote) in operadoras.items():
        # Intermédio resolvido com o slug interno
        # (epg-<slug>-resolvido.xml.gz, escrito por run_daily);
        # só o ficheiro publicado leva o código do país
        # (base_ficheiro).
        resolvido = f'{BASE}/epg-{op}-resolvido.xml.gz'
        if not os.path.exists(resolvido):
            print(op, 'sem resolvido: pacote mantido', flush=True)
            continue
        try:
            canais = canais_de(resolvido)
            oficial = icones_resolvedor(resolvido)
        except Exception as e: # noqa: BLE001
            print(op, f'resolvido ilegível ({e}): pacote mantido',
                  flush=True)
            continue
        todos.update(canais)
        if op == 'vodafone':
            # O pacote branco Vodafone lê-se da pasta pública
            # logos/vodafone. Os ícones em falta são criados por
            # garantir_icones_vodafone.py e pelos logótipos do
            # EPG único; este passo só reescreve os ícones do
            # ficheiro Vodafone.
            continue
        os.makedirs(f'{LOGOS}/{pacote}', exist_ok=True)
        cont = {'guardado': 0, 'oficial_convertido': 0, 'criado': 0,
                'sem': 0}
        origens[op] = {}
        if op in PAISES:
            # Operadoras a cores dos outros países. Fontes por
            # ordem: pacote logos-<slug>-corrigidos com prioridade
            # máxima quando existir; depois o logótipo guardado na
            # pasta pública logos/<slug>, que fica como está;
            # para canal novo sem ficheiro, tv-logos/logos.json do
            # iptv-org pelo ícone resolvido, só com cor medida.
            # Sem
            # cor: marca oficial monocromática fica registada como
            # tal com fonte; logótipo sem cor encontrado mantém-se
            # com razão registada, sem desenho inventado. Nunca
            # conversão branca Vodafone, nunca logótipo de outra
            # operadora. Repetidos entre operadoras ficam: cada
            # operadora guarda o seu ficheiro mesmo repetido.
            usados_p = {}
            mapa_ficheiros = {}
            for cid, nome in canais.items():
                mapa_ficheiros[cid] = ficheiro_pais(cid, usados_p)
            for cid, nome in canais.items():
                destino = f'{LOGOS}/{pacote}/{mapa_ficheiros[cid]}'
                os.makedirs(os.path.dirname(destino), exist_ok=True)
                img = corrigidos_paises.get((op, cid))
                if img is not None:
                    img.save(destino)
                    cont['oficial_convertido'] += 1
                    origens[op][cid] = 'pacote corrigido a cores'
                    continue
                if os.path.exists(destino):
                    # logótipo guardado na pasta pública: fica
                    # como está, com a origem registada; só se
                    # cria logótipo para canal novo sem ficheiro
                    cont['guardado'] += 1
                    origens[op][cid] = origens_ant.get(
                        op, {}).get(cid, 'guardado')
                    continue
                cand = None
                origem_cand = None
                if oficial.get(cid):
                    cand = abrir_imagem(baixar(url_png(oficial[cid])))
                    origem_cand = 'tv-logos/logos.json com cor medida'
                if cand is not None and tem_cor(cand):
                    final = cor(cand)
                    if final is not None:
                        final.save(destino)
                        cont['oficial_convertido'] += 1
                        origens[op][cid] = origem_cand
                        continue
                if cand is not None:
                    final = cor(cand)
                    if final is not None:
                        final.save(destino)
                        cont['oficial_convertido'] += 1
                        origens[op][cid] = (
                            'marca oficial genuinamente '
                            'monocromática registada com fonte '
                            '(tv-logos/logos.json)')
                        continue
                texto(nome).save(destino)
                cont['criado'] += 1
                origens[op][cid] = 'criado sem fonte a cores'
            contagens[op] = cont
            reescreve_paises(resolvido, f'{BASE}/{base_ficheiro}.xml.gz',
                             pacote, mapa_ficheiros)
            folha_contacto(pacote, sorted(canais), canais,
                           f'{BASE}/contacto-{pacote}.png',
                           mapa_ficheiros)
            print(op, cont, flush=True)
            continue
        for cid, nome in canais.items():
            destino = f'{LOGOS}/{pacote}/{cid}.png'
            os.makedirs(os.path.dirname(destino), exist_ok=True)
            if os.path.exists(destino):
                # logótipo guardado na pasta pública: fica como está
                cont['guardado'] += 1
                origens[op][cid] = origens_ant.get(op, {}).get(
                    cid, 'guardado')
                continue
            chave = canon(nome)
            img = None
            origem = None
            if op == 'nos':
                ordem = [('NOS', lambda: fonte('nos').get(chave))]
            elif op == 'digi':
                ordem = [('DIGI', lambda: fonte('digi').get(chave)),
                         ('NOS convertido',
                          lambda: fonte('nos').get(chave))]
            elif op == 'vivo':
                ordem = [('Vivo', lambda: fonte('vivo').get(chave))]
            elif op == 'claro':
                ordem = [('Claro', lambda: fonte('claro').get(chave))]
            else:
                ordem = []
            for rotulo, obter in ordem:
                cand = obter()
                if cand is not None:
                    img, origem = cand, rotulo
                    break
            if img is None and oficial.get(cid):
                img = abrir_imagem(baixar(url_png(oficial[cid])))
                if img is not None:
                    origem = 'outra fonte oficial convertida'
            if img is not None:
                final = branco(img) if pacote == 'vodafone' else cor(img)
                if final is not None:
                    final.save(destino)
                    cont['oficial_convertido'] += 1
                    origens[op][cid] = origem
                    continue
            texto(nome).save(destino)
            cont['criado'] += 1
            origens[op][cid] = 'criado'
        contagens[op] = cont
        reescreve(resolvido, f'{BASE}/{base_ficheiro}.xml.gz', pacote)
        folha_contacto(pacote, sorted(canais), canais,
                       f'{BASE}/contacto-{pacote}.png')
        print(op, cont, flush=True)

    # pacote original: cores oficiais para todos os canais, com a
    # mesma regra: logótipo guardado fica como está e só se cria
    # o que falta
    os.makedirs(f'{LOGOS}/original', exist_ok=True)
    cont = {'guardado': 0, 'oficial_convertido': 0, 'criado': 0,
            'sem': 0}
    origens['original'] = {}
    oficial_todos = {}
    for op, (base_ficheiro, _pacote) in operadoras.items():
        _res = f'{BASE}/epg-{op}-resolvido.xml.gz'
        if os.path.exists(_res):
            oficial_todos.update(icones_resolvedor(_res))
    for cid, nome in todos.items():
        destino = f'{LOGOS}/original/{cid}.png'
        os.makedirs(os.path.dirname(destino), exist_ok=True)
        if os.path.exists(destino):
            cont['guardado'] += 1
            origens['original'][cid] = origens_ant.get(
                'original', {}).get(cid, 'guardado')
            continue
        chave = canon(nome)
        img = (fonte('nos').get(chave) or fonte('digi').get(chave)
               or fonte('vivo').get(chave)
               or fonte('claro').get(chave))
        origem = 'operadora'
        if img is None and oficial_todos.get(cid):
            img = abrir_imagem(baixar(url_png(oficial_todos[cid])))
            origem = 'outra fonte oficial'
        if img is not None:
            final = cor(img)
            if final is not None:
                final.save(destino)
                cont['oficial_convertido'] += 1
                origens['original'][cid] = origem
                continue
        texto(nome).save(destino)
        cont['criado'] += 1
        origens['original'][cid] = 'criado'
    contagens['original'] = cont
    folha_contacto('original', sorted(todos), todos,
                   f'{BASE}/contacto-original.png')
    print('original', cont, flush=True)

    json.dump({'contagens': contagens, 'origens': origens},
              open(f'{BASE}/logos-origens.json', 'w', encoding='utf-8'),
              ensure_ascii=False, indent=1)
    print('OK')


if __name__ == '__main__':
    main()
