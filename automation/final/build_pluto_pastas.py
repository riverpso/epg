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
from PIL import Image
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pluto_nomes import mapa_nomes, nome_de_cid # noqa: E402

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
with gzip.open(a.pluto_epg, 'rt', encoding='utf-8', errors='ignore') as f:
    for line in f:
        m = re.search(r'<channel id="([^"]+)">', line)
        if m:
            im = re.search(r'<icon src="([^"]+)"', line)
            dn = re.search(r'<display-name[^>]*>([^<]*)', line)
            file_of[m.group(1)] = im.group(1).rsplit('/', 1)[-1] if im and im.group(1).endswith('.png') else m.group(1) + '.png'
            _nome = dn.group(1).strip() if dn else ''
            # nome vazio ou técnico não serve de nome de
            # ficheiro: deriva do identificador do canal
            if not _nome or _nome == m.group(1):
                _nome = nome_de_cid(m.group(1)) or _nome
            nome_of[m.group(1)] = _nome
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
    with gzip.open(a.pluto_epg, 'rt', encoding='utf-8', errors='ignore') as f, \
         gzip.open(tmp, 'wt', encoding='utf-8', compresslevel=9) as o:
        for line in f:
            m = re.search(r'<channel id="([^"]+)">', line)
            if m and m.group(1) in novo_de:
                cid = m.group(1)
                url = f'{RAW}/{pasta}/{_canonico.get(novo_de[cid], novo_de[cid])}'
                if '<icon ' in line:
                    line = re.sub(r'<icon src="[^"]+"', f'<icon src="{url}"', line)
                else:
                    line = line.replace('</display-name>', f'</display-name><icon src="{url}"/>')
                # nome de exibição restaurado perante nome vazio
                # ou igual ao identificador técnico
                _dn = re.search(r'<display-name[^>]*>([^<]*)', line)
                _actual = _dn.group(1).strip() if _dn else ''
                if not _actual or _actual == cid:
                    _novo = nome_of.get(cid) or nome_de_cid(cid)
                    if _novo:
                        _esc = _novo.replace('&', '&amp;').replace('<', '&lt;')
                        if '<display-name' in line:
                            line = re.sub(r'(<display-name[^>]*>)[^<]*(</display-name>)', r'\g<1>' + _esc + r'\g<2>', line, count=1)
                        else:
                            line = re.sub(r'(<channel[^>]*>)', r'\g<1><display-name>' + _esc + '</display-name>', line, count=1)
                n += 1
            o.write(line)
    os.replace(tmp, destino)
    return n

stats['epg_cores_canais'] = reescrever_icones(a.out_epg, 'pluto-cores')
if a.out_pluto_epg:
    stats['epg_branco_canais'] = reescrever_icones(a.out_pluto_epg, 'pluto-branco')
if a.stats:
    json.dump(stats, open(a.stats, 'w'), indent=1)
print(json.dumps(stats)[:500])
sys.exit(0 if not stats['cores_em_falta'] and not stats['branco_em_falta'] else 1)
