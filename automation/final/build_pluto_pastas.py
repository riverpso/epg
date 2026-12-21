#!/usr/bin/env python3
"""Pastas Pluto TV branco/cores e EPG Pluto TV a cores.

Desenho final (19 de Dezembro de 2026): leitura apenas. Nenhum
logótipo é copiado, descarregado ou enquadrado nesta etapa. Os
ícones apontam para ficheiros guardados em logos/pluto-branco e
logos/pluto-cores perante existência; perante ficheiro em falta o
canal sai sem ícone e a falta regista-se nas estatísticas para o
campo logos_em_falta. epg-plutotv-cores.xml.gz: o EPG Pluto
separado com ícones a apontar para logos/pluto-cores.

Nomes dos ficheiros: cada logótipo
Pluto TV chama-se pelo nome do canal e pelo código do país, no
padrão dos outros logótipos do repositório, em vez do identificador
interno da Pluto TV. A função de nomes vive em pluto_nomes.py. O
epg-pluto.xml.gz reescrito aponta para logos/pluto-branco com os
nomes novos e ganha ícone nos canais que o traziam em falta.
"""
import argparse, gzip, json, os, re, shutil, sys, urllib.request
import xml.etree.ElementTree as ET
from PIL import Image
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pluto_nomes import mapa_nomes, nome_de_cid # noqa: E402

HEX24 = re.compile(r'[0-9a-f]{24}')

def limpar_nome_exibicao(nome, cid=''):
    """Nome de exibição com o nome do canal: marca Pluto TV fora
    em qualquer posição, com ou sem by, on ou x, e qualidade
    final fora. Perante nome vazio ou igual ao identificador
    técnico, deriva do identificador."""
    n = (nome or '').strip()
    if not n or n == cid:
        n = nome_de_cid(cid) or n
    n = re.sub(r'(?i)\bby\s+pluto\s*tv\b', ' ', n)
    n = re.sub(r'(?i)\bby\s+pluto\b', ' ', n)
    n = re.sub(r'(?i)\bon\s+pluto\s*tv\b', ' ', n)
    n = re.sub(r'(?i)\bx\s+pluto\s*tv\b', ' ', n)
    n = re.sub(r'(?i)\bpluto\s*tv\b', ' ', n)
    n = re.sub(r'(?i)\bplutotv\b', ' ', n)
    n = re.sub(r'(?i)\bpluto\b', ' ', n)
    n = re.sub(r'(?i)plutotv(?=[A-Z])', '', n)
    n = re.sub(r'\s+(HD|SD|UHD|4K|FHD)\s*$', '', n, flags=re.I)
    n = re.sub(r'\s+', ' ', n).strip(' -|·')
    return n or nome_de_cid(cid)

_nomes_api = {}

def buscar_nome_api(cid):
    """Nome do canal na API Pluto para canais com identificador
    interno hexadecimal e sem nome derivável."""
    m = HEX24.match(cid or '')
    if not m:
        return ''
    hexid = m.group(0)
    if hexid not in _nomes_api:
        try:
            req = urllib.request.Request(
                f'https://api.pluto.tv/v2/channels/{hexid}',
                headers={'User-Agent': 'Mozilla/5.0'})
            d = json.load(urllib.request.urlopen(req, timeout=60))
            _nomes_api[hexid] = (d.get('name') or '').strip()
        except Exception:
            _nomes_api[hexid] = ''
    return _nomes_api[hexid]

ap = argparse.ArgumentParser()
ap.add_argument('--pluto-epg', required=True)
ap.add_argument('--logos-dir', required=True)
ap.add_argument('--seed', required=True)
ap.add_argument('--out-epg', required=True)
ap.add_argument('--out-pluto-epg', default='')
ap.add_argument('--stats', default='')
a = ap.parse_args()

RAW = 'https://raw.githubusercontent.com/riverpso/epg/main/logos'
file_of = {}
nome_of = {}
# leitura por elementos XML: cobre display-name vazio ou
# auto-fechado e blocos de canal em várias linhas
_lidos = []
with gzip.open(a.pluto_epg, 'rb') as f:
    for _ev, el in ET.iterparse(f, events=('end',)):
        if el.tag == 'channel':
            cid = el.get('id') or ''
            ic = el.find('icon')
            src = ic.get('src') if ic is not None else ''
            dn = el.find('display-name')
            _lidos.append((cid, src, dn.text if dn is not None else ''))
            el.clear()
        elif el.tag == 'programme':
            el.clear()
_sem_nome = []
for cid, src, texto in _lidos:
    file_of[cid] = src.rsplit('/', 1)[-1] if src.endswith('.png') else cid + '.png'
    nome_of[cid] = limpar_nome_exibicao(texto, cid)
    if not nome_of[cid]:
        _sem_nome.append(cid)
# canais com identificador interno hexadecimal e sem nome
# derivável: nomes da API Pluto em paralelo
if _sem_nome:
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=8) as _ex:
        list(_ex.map(buscar_nome_api, _sem_nome))
    for cid in _sem_nome:
        nome_of[cid] = limpar_nome_exibicao(buscar_nome_api(cid), cid)
files = sorted(set(file_of.values()))
grupos = {}
for cid, fn in file_of.items():
    grupos.setdefault(fn, []).append((cid, nome_of[cid]))
mapa = mapa_nomes(grupos)
novo_de = {cid: mapa[fn] for cid, fn in file_of.items()}

def _exigir_ferramenta():
    if os.environ.get('EPG_FERRAMENTA_LOGOS') != '1':
        raise RuntimeError('criação de logótipos fora do caminho diário')

def enquadrar(im):
    _exigir_ferramenta()
    im = im.convert('RGBA')
    arr = np.array(im)
    ys, xs = np.where(arr[:, :, 3] > 10)
    if len(xs):
        im = im.crop((xs.min(), ys.min(), xs.max() + 1, ys.max() + 1))
    w, h = im.size
    esc = min(488 / w, 488 / h)
    im = im.resize((max(1, round(w * esc)), max(1, round(h * esc))), Image.LANCZOS)
    tela = Image.new('RGBA', (512, 512), (0, 0, 0, 0))
    tela.paste(im, ((512 - im.width) // 2, (512 - im.height) // 2), im)
    return tela

def buscar_cor(cid):
    _exigir_ferramenta()
    hexid = re.match(r'([0-9a-f]{24})', cid)
    if not hexid:
        return None
    try:
        req = urllib.request.Request(f'https://api.pluto.tv/v2/channels/{hexid.group(1)}', headers={'User-Agent': 'Mozilla/5.0'})
        d = json.load(urllib.request.urlopen(req, timeout=60))
        p = (d.get('colorLogoPNG') or {}).get('path')
        if not p or 'missing' in p.lower():
            return None
        req = urllib.request.Request(p, headers={'User-Agent': 'Mozilla/5.0'})
        dados = urllib.request.urlopen(req, timeout=60).read()
        import io
        return Image.open(io.BytesIO(dados))
    except Exception:
        return None

branco = os.path.join(a.logos_dir, 'pluto-branco')
cores = os.path.join(a.logos_dir, 'pluto-cores')
vod = os.path.join(a.logos_dir, 'vodafone')
os.makedirs(branco, exist_ok=True)
os.makedirs(cores, exist_ok=True)
stats = {'canais': len(file_of), 'ficheiros': len(files),
         'branco_guardados': 0, 'cores_guardados': 0,
         'cores_em_falta': [], 'branco_em_falta': [], 'faltas': [],
         'renomeados': sum(1 for k, v in mapa.items() if k != v)}
chan_by_file = {}
for cid, fn in file_of.items():
    chan_by_file.setdefault(fn, cid)

def _pais(cid):
    tok = cid.rsplit('.', 1)[-1].lower() if '.' in cid else ''
    return {'pt': 'PT', 'br': 'BR', 'us': 'US', 'uk': 'GB', 'es': 'ES',
            'fr': 'FR', 'it': 'IT', 'ca': 'CA'}.get(tok, '??')

def _falta(cid, pacote, ficheiro, guia):
    stats['faltas'].append({
        'canal_id': cid, 'nome_exibicao': nome_of.get(cid, cid),
        'pacote': pacote, 'pais': _pais(cid),
        'ficheiro_esperado': ficheiro, 'guia': guia,
        'razao': 'ficheiro em falta na pasta'})

_HEXFN = re.compile(r'(?i)[0-9a-f]{24}([.][a-z]{2})?[.]png$')

branco_de = {}
cores_de = {}
for cid, fn in file_of.items():
    novo = mapa[fn]
    # nome novo com identificador interno hexadecimal não serve
    # de ícone: o canal sai sem ícone e a falta regista-se, em
    # vez de apontar para ficheiro com nome hexadecimal
    if _HEXFN.match(novo):
        stats['branco_em_falta'].append(fn)
        _falta(cid, 'pluto-branco', novo, 'epg-pluto.xml.gz')
        stats['cores_em_falta'].append(fn)
        _falta(cid, 'pluto-cores', novo, 'epg-plutotv-cores.xml.gz')
        continue
    if os.path.exists(os.path.join(branco, novo)):
        branco_de[cid] = novo
        stats['branco_guardados'] += 1
    elif os.path.exists(os.path.join(branco, fn)) \
            and not _HEXFN.match(fn):
        branco_de[cid] = fn
        stats['branco_guardados'] += 1
    else:
        stats['branco_em_falta'].append(fn)
        _falta(cid, 'pluto-branco', novo, 'epg-pluto.xml.gz')
    if os.path.exists(os.path.join(cores, novo)):
        cores_de[cid] = novo
        stats['cores_guardados'] += 1
    elif os.path.exists(os.path.join(cores, fn)) \
            and not _HEXFN.match(fn):
        cores_de[cid] = fn
        stats['cores_guardados'] += 1
    else:
        stats['cores_em_falta'].append(fn)
        _falta(cid, 'pluto-cores', novo, 'epg-plutotv-cores.xml.gz')

def reescrever_icones(destino, pasta, mapa_icones):
    # repetidos exactos pelo mesmo hash partilham o endereço do
    # ficheiro canónico; os ficheiros guardados ficam como estão
    import hashlib as _hashlib
    _por_hash = {}
    for _fn in set(mapa_icones.values()):
        _p = os.path.join(a.logos_dir, pasta, _fn)
        if os.path.exists(_p):
            _h = _hashlib.sha256(open(_p, 'rb').read()).hexdigest()
            _por_hash.setdefault(_h, []).append(_fn)
    _canonico = {}
    for _grupo in _por_hash.values():
        if len(_grupo) < 2:
            continue
        # o canónico nunca é o ficheiro com nome hexadecimal
        # perante alias com nome de canal: o ícone aponta para
        # o nome do canal, sem identificador interno
        _can = sorted(
            set(_grupo),
            key=lambda c: (1 if _HEXFN.match(c) else 0,
                           len(c), c))[0]
        for _fn in _grupo:
            _canonico[_fn] = _can
    tmp = destino + '.tmp'
    n = 0
    restaurados = 0
    # reescrita por elementos XML: títulos, resumos, categorias
    # e créditos dos programas passam intactos; o clear fica só
    # nos elementos channel e programme depois da escrita
    with gzip.open(a.pluto_epg, 'rb') as f, \
         gzip.open(tmp, 'wt', encoding='utf-8', compresslevel=9) as o:
        o.write('<?xml version="1.0" encoding="UTF-8"?>\n')
        o.write('<tv generator-info-name="EPG Pluto TV" generator-info-url="https://github.com/riverpso/epg">\n')
        for _ev, el in ET.iterparse(f, events=('end',)):
            if el.tag == 'channel':
                cid = el.get('id') or ''
                if cid in novo_de:
                    ic = el.find('icon')
                    if cid in mapa_icones:
                        url = f'{RAW}/{pasta}/{_canonico.get(mapa_icones[cid], mapa_icones[cid])}'
                        if ic is None:
                            ic = ET.SubElement(el, 'icon')
                        ic.set('src', url)
                    elif ic is not None:
                        el.remove(ic)
                    dn = el.find('display-name')
                    _actual = (dn.text or '').strip() if dn is not None else ''
                    _novo = nome_of.get(cid) or limpar_nome_exibicao(_actual, cid) \
                        or limpar_nome_exibicao(buscar_nome_api(cid), cid)
                    if _novo and _novo != _actual:
                        restaurados += 1
                    if dn is None:
                        dn = ET.Element('display-name')
                        el.insert(0, dn)
                    dn.text = _novo
                    n += 1
                o.write(ET.tostring(el, encoding='unicode') + '\n')
                el.clear()
            elif el.tag == 'programme':
                o.write(ET.tostring(el, encoding='unicode') + '\n')
                el.clear()
        o.write('</tv>\n')
    os.replace(tmp, destino)
    stats.setdefault('nomes_restaurados', 0)
    stats['nomes_restaurados'] += restaurados
    return n

def hash_programas(caminho):
    """Hash canónico dos programas: canal, início, fim e
    elementos completos de cada programa, sem ícones de canal.
    Branco e cores diferem só nos ícones de canal, pelo que os
    hashes dos programas têm de ser iguais."""
    import hashlib as _hashlib
    h = _hashlib.sha256()
    n = 0
    desc_255 = 0
    with gzip.open(caminho, 'rb') as f:
        for _ev, el in ET.iterparse(f, events=('end',)):
            if el.tag == 'programme':
                # hash semântico: canal, início, fim e elementos
                # do programa sem icon, com atributos ordenados;
                # diferenças de serialização não contam
                _filhos = tuple(
                    (ch.tag, tuple(sorted(ch.attrib.items())),
                     (ch.text or '').strip(),
                     tuple((n.tag, tuple(sorted(n.attrib.items())),
                            (n.text or '').strip())
                           for n in ch))
                    for ch in el if ch.tag != 'icon')
                h.update(repr((el.get('channel'), el.get('start'),
                               el.get('stop'), _filhos)).encode())
                h.update(b'\n')
                n += 1
                if any(len(d.text or '') == 255
                       for d in el.findall('desc')):
                    desc_255 += 1
                el.clear()
            elif el.tag == 'channel':
                el.clear()
    return h.hexdigest(), n, desc_255


def guardar_igualdade(caminho_branco, caminho_cores):
    """Guarda de igualdade de programas entre branco e cores.
    Devolve (hash_branco, hash_cores, programas, desc_255) e
    levanta ValueError perante divergência."""
    hb, nb, d255b = hash_programas(caminho_branco)
    hc, nc, d255c = hash_programas(caminho_cores)
    if hb != hc or nb != nc:
        raise ValueError(
            f'programas divergem entre branco e cores: '
            f'branco {nb} programas hash {hb[:16]}, '
            f'cores {nc} programas hash {hc[:16]}')
    return hb, hc, nb, d255b


stats['epg_cores_canais'] = reescrever_icones(a.out_epg, 'pluto-cores', cores_de)
if a.out_pluto_epg:
    stats['epg_branco_canais'] = reescrever_icones(a.out_pluto_epg, 'pluto-branco', branco_de)
_branco_final = a.out_pluto_epg or a.pluto_epg
try:
    _hb, _hc, _nprog, _d255 = guardar_igualdade(_branco_final, a.out_epg)
    stats['hash_programas_branco'] = _hb
    stats['hash_programas_cores'] = _hc
    stats['hashes_iguais'] = _hb == _hc
    stats['programas'] = _nprog
    stats['desc_255_restantes'] = _d255
    stats['igualdade_programas'] = True
except ValueError as _e:
    stats['igualdade_programas'] = False
    stats['falha_igualdade'] = str(_e)
    if a.stats:
        json.dump(stats, open(a.stats, 'w'), indent=1)
    print(json.dumps(stats)[:500])
    print(f'ERRO igualdade branco/cores: {_e}', file=sys.stderr)
    sys.exit(1)
if a.stats:
    json.dump(stats, open(a.stats, 'w'), indent=1)
print(json.dumps(stats)[:500])
sys.exit(0)  # faltas registadas não travam a publicação; a guarda de igualdade acima sai com erro perante divergência
