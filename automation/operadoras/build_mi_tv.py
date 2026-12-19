#!/usr/bin/env python3
"""Construção diária do EPG mi.tv Brasil (epg-mi-tv.br.xml.gz).

Fonte: guia mi.tv Brasil (mi.tv/br), endereço assíncrono público
por canal e data. Âmbito: canais brasileiros que as operadoras
Vivo, Claro, Oi e Sky não têm; variantes regionais só do Rio de
Janeiro cidade e de São Paulo; canais nacionais únicos mantidos.
Nomes de exibição sem HD, SD, UHD nem 4K finais e sem marcas
fora do nome do canal. Logótipos oficiais a cores em
logos/mi-tv, PNG transparente 512x512 com transparência
incluída; só se busca logótipo para canal novo sem logótipo na
pasta. Saída: epg-mi-tv-sem-logos.xml.gz na pasta de trabalho
das operadoras, para resolução e enriquecimento seguintes.
"""
import gzip
import io
import json
import os
import re
import sys
import unicodedata
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta

OPW = os.environ.get('EPG_OP_WORK', '.')
LOGOS = os.environ.get('EPG_LOGOS_DIR', '')
SCRIPTS = os.environ.get('EPG_OP_SCRIPTS', os.path.dirname(os.path.abspath(__file__)))
START = date.fromisoformat(os.environ.get('EPG_WINDOW_START') or date.today().isoformat())
DATES = [START + timedelta(days=i) for i in range(8)]
RAW = 'https://raw.githubusercontent.com/riverpso/epg/main'
UA = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
      'AppleWebKit/537.36 (KHTML, like Gecko) Chrome/137.0.0.0 Safari/537.36',
      'accept-language': 'pt-BR,pt;q=0.9'}


def fetch(url, binary=False, timeout=30):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = r.read()
    return data if binary else data.decode('utf-8', 'ignore')


def tokens(s):
    s = unicodedata.normalize('NFKD', s or '')
    s = ''.join(c for c in s if not unicodedata.combining(c)).lower()
    toks = [t for t in re.split(r'[^a-z0-9]+', s) if t]
    drop = {'hd', 'sd', 'uhd', '4k', 'br', 'brasil', 'brazil'}
    return tuple(sorted(t for t in toks if t not in drop))


def clean_display(name):
    n = (name or '').strip()
    n = re.sub(r'\s+(HD|SD|UHD|4K)\s*$', '', n, flags=re.I)
    n = re.sub(r'\s+by\s+.+$', '', n, flags=re.I)
    if n == n.upper() and len(n) > 3:
        n = ' '.join(w if w in ('TV', 'SBT', 'NBR', 'CGTN', 'VH1', 'H2')
                     else w.capitalize() for w in n.split())
        n = n.replace('Sao Paulo', 'São Paulo').replace('Rio De Janeiro', 'Rio de Janeiro')
    return n.strip()


def esc(s):
    return (s or '').replace('&', '&amp;').replace('<', '&lt;') \
        .replace('>', '&gt;').replace('"', '&quot;')


# canais do mapa mi.tv Brasil
sitemap = fetch('https://mi.tv/br/sitemap')
mi = []
for slug, name in re.findall(r'href="[^"]*/br/canais/([a-z0-9\-]+)"[^>]*>([^<]+)<', sitemap):
    mi.append({'slug': slug, 'name': name.strip()})
by_norm = {}
for c in mi:
    k = tokens(c['name'])
    if not k:
        continue
    cur = by_norm.get(k)
    if cur is None or (cur['slug'].endswith('-hd') and not c['slug'].endswith('-hd')):
        by_norm[k] = c
mi_unique = list(by_norm.values())
print(f'mi.tv: {len(mi)} entradas, {len(mi_unique)} únicas', flush=True)

# canais das operadoras brasileiras publicadas
# Nomes finais publicados por operadora, com código de país.
# O slug mantém-se como identificador interno; o ficheiro
# intermédio sem logótipos mantém o nome histórico.
SAIDA_FINAL = {
    'vivo': 'epg-vivo.br.xml.gz',
    'claro': 'epg-claro.br.xml.gz',
    'oi': 'epg-oi.br.xml.gz',
    'sky': 'epg-sky.br.xml.gz',
    'mi-tv': 'epg-mi-tv.br.xml.gz',
}
SEM_LOGOS = {slug: f'epg-{slug}-sem-logos.xml.gz' for slug in SAIDA_FINAL}
op_sets = set()
for slug in ('vivo', 'claro', 'oi', 'sky'):
    f = SAIDA_FINAL[slug]
    try:
        raw = gzip.decompress(fetch(f'{RAW}/{f}', binary=True, timeout=60)).decode('utf-8', 'ignore')
    except Exception as e:
        print(f'sem leitura de {f}: {e}', flush=True)
        continue
    for cid, name in re.findall(r'<channel id="([^"]+)"><display-name[^>]*>([^<]*)</display-name>', raw):
        op_sets.add(tokens(name))
        op_sets.add(tokens(cid))
    for cid in re.findall(r'<channel id="([^"]+)">', raw):
        op_sets.add(tokens(cid))

MANUAL_MATCHED = {'disney', 'espn-1', 'bbc-news', 'investigacao-discovery',
                  'ra-tim-bum', 'discovery-sciene-hd', 'tv5', 'universal',
                  'venus-tv-sd', 'trace-brazuca', 'globo-sp', 'sbt-s-o-paulo',
                  'redetv-s-o-paulo-hd', 'cultura', 'gazeta-hd', 'rede-gazeta',
                  'tv-educativa', 'multicultura-educac-o'}
# variantes regionais Rio/Sao Paulo em HD; SBT e Record em SD;
# TV Brasil Sao Paulo HD sem grelha na fonte, fica a SD
FORCE_KEEP = {'tv-alesp', 'band-rj-hd', 'globo-rio-hd', 'record-rio',
              'sbt-rio', 'tv-brasil-rio-de-janeiro-hd',
              'tv-brasil-s-o-paulo'}
DROP_TOKENS = ['amazonas', 'bahia', 'belem', 'brasilia', 'curitiba', 'maceio',
               'mato-grosso', 'minas', 'natal', 'porto-alegre', 'rio-grande',
               'goiania', 'ceara', 'ufsc', 'unifor', 'nordeste', 'chapeco',
               'criciuma', 'florianopolis', 'joinville', 'goias', 'anhanguera',
               'belo-horizonte', 'rbs', 'recife', 'campo-grande', 'cuiaba',
               'itapoan', 'tocantins', 'manaus', 'rio-branco', 'difusora',
               'massa', 'mercosul', 'aracaju', 'teresina', 'pampa', 'cascavel',
               'bh-news', 'meio-norte', 'nordestv', 'fortaleza', 'porto-velho',
               'rondonia', 'ric-tv', 'rpc-', 'sbt-para', 'piaui',
               'santa-catarina', 'sergipe', 'ponta-verde', 'vitoria',
               'a-critica', 'allamanda', 'alterosa', 'amapa', 'antena-10',
               'aperipe', 'arapuan', 'aratu', 'atalaia', 'cabo-branco',
               'capixaba', 'catarina', 'centro-america', 'cidade-verde',
               'clube', 'correio', 'diario', 'em-tempo', 'equinocio', 'guara',
               'iguacu', 'imperial', 'jangadeiro', 'jornal', 'liberal',
               'manaira', 'mar-alagoas', 'meridional', 'mirante', 'morena',
               'pajucara', 'pantanal', 'ponta-negra', 'roraima',
               'serra-dourada', 'tambau', 'tribuna', 'tropical', 'tucuju',
               'verdes-mares', 'tve-bahia', 'gazeta-sul',
               'universidade-de-porto-alegre', 'assembleia', 'puc-tv', 'cabugi',
               'cnt-bahia', 'rede-familia', 'rede-super', 'tv-uni-o', 'tvci',
               's-o-luis', 'sao-luis', 'tv-ms', 'o-povo', 'recordtv-paulista',
               'tv-cidade', 'sbt-rs', 'record-tv-rs', 'band-bh',
               'horizonte-tv', 'rede-tv-sul', 'tv-amazonia', 'rba-tv',
               'comunicac']
DROP_SLUGS = {'sic', 'sic-tv', 'rtpi-brasil', 'rtpi-radiotv-portuguesa-int-l',
              'telefe', 'tv-al'}
# nome oficial do canal público brasileiro da Câmara dos Deputados:
# a fonte mi.tv lista TV Cidadania; o nome de exibição é Canal da
# Cidadania, com o identificador técnico TvCidadania.br mantido
DISPLAY_OVERRIDES = {'tv-cidadania': 'Canal da Cidadania'}
DEDUP = {'band-rj-hd': 'band-rio', 'globo-rio-hd': 'globo-rj',
         'recordtv-s-o-paulo-hd': 'record', 'rede-gazeta': 'gazeta-hd',
         'multicultura-educac-o': 'cultura', 'tv-educativa': 'cultura',
         'rede-ngt-nova-geracao-de-televisao-hd': 'rede-ngt-nova-geracao-de-televisao'}


def selected(c):
    s = c['slug']
    if s in DEDUP or s in DROP_SLUGS:
        return False
    if s not in FORCE_KEEP:
        if s in MANUAL_MATCHED or tokens(c['name']) in op_sets or tokens(s) in op_sets:
            return False
        if any(t in s for t in DROP_TOKENS):
            return False
    return True


candidates = [c for c in mi_unique if selected(c)]
print(f'candidatos: {len(candidates)}', flush=True)

# identificadores estáveis
map_path = os.path.join(SCRIPTS, 'mi-tv-canais.json')
try:
    mapping = json.load(open(map_path, encoding='utf-8'))
except Exception:
    mapping = {}


def gen_id(c):
    if c['slug'] in mapping:
        return mapping[c['slug']]
    parts = [p for p in re.split(r'[^a-zA-Z0-9]+', c['slug'])
             if p and p.lower() not in ('hd', 'sd')]
    cid = ''.join(p[:1].upper() + p[1:] for p in parts) + '.br'
    mapping[c['slug']] = cid
    return cid


def parse_day(html, d):
    progs = []
    idx = html.find('id="listings"')
    body = html[idx:] if idx >= 0 else html
    for item in re.split(r'<li[\s>]', body)[1:]:
        tm = re.search(r'class="time"[^>]*>\s*(\d{1,2}:\d{2})', item)
        ti = re.search(r'<h2[^>]*>(.*?)</h2>', item, re.S)
        if not tm or not ti:
            continue
        title = re.sub(r'<[^>]+>', '', ti.group(1)).strip()
        if not title:
            continue
        sub = re.search(r'class="sub-title"[^>]*>(.*?)</span>', item, re.S)
        syn = re.search(r'class="synopsis"[^>]*>(.*?)</p>', item, re.S)
        img = re.search(r'background-image:\s*url\([\'"]?(.*?)[\'"]?\)', item)
        hh, mm = map(int, tm.group(1).split(':'))
        progs.append({'start': datetime(d.year, d.month, d.day, hh, mm),
                      'title': title,
                      'sub': re.sub(r'<[^>]+>', '', sub.group(1)).strip() if sub else '',
                      'desc': re.sub(r'<[^>]+>', '', syn.group(1)).strip() if syn else '',
                      'img': img.group(1) if img else ''})
    return progs


# programas-tampao da fonte com o nome antigo do canal
TITLE_OVERRIDES = {('tv-cidadania', 'TV Cidadania'): 'Canal da Cidadania'}


def fetch_channel(c):
    allp = []
    for d in DATES:
        try:
            allp.extend(parse_day(fetch(
                f"https://mi.tv/br/async/channel/{c['slug']}/{d.isoformat()}/0"), d))
        except Exception:
            pass
    for p in allp:
        p['title'] = TITLE_OVERRIDES.get((c['slug'], p['title']), p['title'])
    allp.sort(key=lambda p: p['start'])
    seen = set()
    out = []
    for p in allp:
        k = (p['start'], p['title'])
        if k in seen:
            continue
        seen.add(k)
        out.append(p)
    for i, p in enumerate(out):
        p['stop'] = out[i + 1]['start'] if i + 1 < len(out) else p['start'] + timedelta(hours=1)
    out = [p for p in out if p['stop'] > p['start']]
    wend = datetime(START.year, START.month, START.day) + timedelta(days=8)
    for p in out:
        if p['stop'] - p['start'] > timedelta(hours=48):
            p['stop'] = min(wend, p['start'] + timedelta(hours=48))
    c['progs'] = out
    c['id'] = gen_id(c)
    return c


with ThreadPoolExecutor(max_workers=10) as ex:
    candidates = list(ex.map(fetch_channel, candidates))
active = [c for c in candidates if c['progs']]
print(f'activos: {len(active)}', flush=True)

# logótipos: pasta pública primeiro; busca só para canal novo
from PIL import Image  # noqa: E402

logo_dir = os.path.join(LOGOS, 'mi-tv') if LOGOS else ''
if logo_dir:
    os.makedirs(logo_dir, exist_ok=True)


def save_logo(data, cid):
    im = Image.open(io.BytesIO(data)).convert('RGBA')
    canvas = Image.new('RGBA', (512, 512), (0, 0, 0, 0))
    im.thumbnail((488, 488), Image.LANCZOS)
    canvas.paste(im, ((512 - im.width) // 2, (512 - im.height) // 2), im)
    canvas.save(os.path.join(logo_dir, f'{cid}.png'))
    return True


def ensure_logo(c):
    if not logo_dir:
        return True
    if os.path.exists(os.path.join(logo_dir, f"{c['id']}.png")):
        return True
    for u in (f"https://cdn.mitvstatic.com/channels/br_{c['slug']}_m.png",
              f"https://cdn.mitvstatic.com/channels/br_{c['slug'].replace('-hd', '')}_m.png"):
        try:
            if save_logo(fetch(u, binary=True, timeout=20), c['id']):
                return True
        except Exception:
            continue
    try:
        html = fetch(f"https://mi.tv/br/async/channel/{c['slug']}/{START.isoformat()}/0")
        m = re.search(r'channel-info.*?<img src="([^"]+)"', html, re.S)
        if m and save_logo(fetch(m.group(1), binary=True, timeout=20), c['id']):
            return True
    except Exception:
        pass
    return False


with ThreadPoolExecutor(max_workers=10) as ex:
    logo_ok = list(ex.map(ensure_logo, active))
final = [c for c, ok in zip(active, logo_ok) if ok]
print(f'com logótipo: {len(final)}', flush=True)
if not final:
    print('sem canais finais: ficheiro anterior fica', flush=True)
    sys.exit(1)

lines = ['<?xml version="1.0" encoding="UTF-8"?>',
         '<tv generator-info-name="EPG mi.tv Brasil" '
         'generator-info-url="https://github.com/riverpso/epg">']
for c in sorted(final, key=lambda x: x['id']):
    lines.append(
        f'<channel id="{esc(c["id"])}"><display-name lang="pt">'
        f'{esc(DISPLAY_OVERRIDES.get(c["slug"], clean_display(c["name"])))}'
        '</display-name>'
        f'<icon src="{RAW}/logos/mi-tv/{urllib.parse.quote(c["id"])}.png" /></channel>')
nprog = 0
for c in sorted(final, key=lambda x: x['id']):
    for p in c['progs']:
        s = p['start'].strftime('%Y%m%d%H%M%S') + ' +0000'
        e = p['stop'].strftime('%Y%m%d%H%M%S') + ' +0000'
        parts = [f'<programme start="{s}" stop="{e}" channel="{esc(c["id"])}">',
                 f'<title lang="pt">{esc(p["title"])}</title>']
        if p['sub']:
            parts.append(f'<sub-title lang="pt">{esc(p["sub"])}</sub-title>')
        if p['desc']:
            parts.append(f'<desc lang="pt">{esc(p["desc"])}</desc>')
        if p['sub']:
            parts.append(f'<category lang="pt">{esc(p["sub"])}</category>')
        if p['img']:
            parts.append(f'<icon src="{esc(p["img"])}" />')
        parts.append('</programme>')
        lines.append(''.join(parts))
        nprog += 1
lines.append('</tv>')
out = os.path.join(OPW, SEM_LOGOS['mi-tv'])
with gzip.open(out, 'wt', encoding='utf-8') as fh:
    fh.write('\n'.join(lines))
print(f'escrito {out}: {len(final)} canais, {nprog} programas', flush=True)
