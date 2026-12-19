#!/usr/bin/env python3
"""Pastas Pluto TV branco/cores e EPG Pluto TV a cores.

logos/pluto-branco: cópia dos brancos corrigidos actuais do pacote
vodafone para os canais Pluto. logos/pluto-cores: logótipos oficiais
a cores sem marca Pluto TV (semente em data/pluto-cores; canais novos
buscam colorLogoPNG à API Pluto e são enquadrados em 512x512 com
caixa de 488 e margem mínima de 12 píxeis). epg-plutotv-cores.xml.gz:
o EPG Pluto separado com ícones a apontar para logos/pluto-cores.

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

def enquadrar(im):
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
stats = {'canais': len(file_of), 'ficheiros': len(files), 'branco_copiados': 0,
         'cores_semente': 0, 'cores_api': 0, 'cores_em_falta': [], 'branco_em_falta': [],
         'renomeados': sum(1 for k, v in mapa.items() if k != v)}
chan_by_file = {}
for cid, fn in file_of.items():
    chan_by_file.setdefault(fn, cid)
for fn in files:
    novo = mapa[fn]
    # logótipo guardado na pasta pública fica como está; a
    # cópia do branco Vodafone só cria perante ficheiro em falta
    if os.path.exists(os.path.join(branco, novo)):
        stats['branco_copiados'] += 1
    else:
        src = None
        for _cand in (os.path.join(branco, fn),
                      os.path.join(a.logos_dir, 'white-logos', fn),
                      os.path.join(vod, fn),
                      os.path.join(a.logos_dir, 'white-logos', novo)):
            if os.path.exists(_cand):
                src = _cand
                break
        if src:
            shutil.copyfile(src, os.path.join(branco, novo))
            stats['branco_copiados'] += 1
        else:
            stats['branco_em_falta'].append(fn)
    seed = os.path.join(a.seed, novo)
    if not os.path.exists(seed):
        seed = os.path.join(a.seed, fn)
    if not os.path.exists(seed):
        seed = os.path.join(cores, fn)
    if not os.path.exists(seed):
        # semente por nome normalizado: o nome novo pode diferir
        # do nome guardado por limpeza do nome de exibição
        def _norm_stem(_s):
            return re.sub(r'[^a-z0-9]', '', _s.lower())
        _alvos = {_norm_stem(novo[:-4]), _norm_stem(fn[:-4])}
        for _f in os.listdir(a.seed):
            if _f.endswith('.png') and _norm_stem(_f[:-4]) in _alvos:
                seed = os.path.join(a.seed, _f)
                break
    if os.path.exists(seed):
        if os.path.abspath(seed) != os.path.abspath(os.path.join(cores, novo)):
            shutil.copyfile(seed, os.path.join(cores, novo))
        stats['cores_semente'] += 1
        continue
    im = buscar_cor(chan_by_file.get(fn, ''))
    if im is not None:
        enquadrar(im).save(os.path.join(cores, novo))
        stats['cores_api'] += 1
        continue
    # recurso: logótipo oficial a cores do pacote original
    _orig = None
    for _cand in (os.path.join(a.logos_dir, 'original', fn),
                  os.path.join(a.logos_dir, 'original', novo)):
        if os.path.exists(_cand):
            _orig = _cand
            break
    if _orig:
        enquadrar(Image.open(_orig)).save(os.path.join(cores, novo))
        stats['cores_api'] += 1
        continue
    # último recurso registado: o branco corrigido, para o
    # ícone ter ficheiro; a falta de fonte a cores fica no registo
    _branco = os.path.join(branco, novo)
    if os.path.exists(_branco):
        shutil.copyfile(_branco, os.path.join(cores, novo))
        stats.setdefault('cores_branco_recurso', []).append(fn)
        continue
    stats['cores_em_falta'].append(fn)

def reescrever_icones(destino, pasta):
    # repetidos exactos pelo mesmo hash partilham o endereço do
    # ficheiro canónico; os ficheiros guardados ficam como estão
    import hashlib as _hashlib
    _por_hash = {}
    for _fn in set(novo_de.values()):
        _p = os.path.join(a.logos_dir, pasta, _fn)
        if os.path.exists(_p):
            _h = _hashlib.sha256(open(_p, 'rb').read()).hexdigest()
            _por_hash.setdefault(_h, []).append(_fn)
    _canonico = {}
    for _grupo in _por_hash.values():
        if len(_grupo) < 2:
            continue
        _can = sorted(set(_grupo), key=lambda c: (len(c), c))[0]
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
                    url = f'{RAW}/{pasta}/{_canonico.get(novo_de[cid], novo_de[cid])}'
                    ic = el.find('icon')
                    if ic is None:
                        ic = ET.SubElement(el, 'icon')
                    ic.set('src', url)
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
                h.update(ET.tostring(el, encoding='utf-8'))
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


stats['epg_cores_canais'] = reescrever_icones(a.out_epg, 'pluto-cores')
if a.out_pluto_epg:
    stats['epg_branco_canais'] = reescrever_icones(a.out_pluto_epg, 'pluto-branco')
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
sys.exit(0 if not stats['cores_em_falta'] and not stats['branco_em_falta'] else 1)
