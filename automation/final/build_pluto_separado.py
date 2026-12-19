#!/usr/bin/env python3
"""EPG separado só Pluto TV: canais Pluto do EPG único, detalhes completos,
logótipos brancos Vodafone sem marca Pluto, nomes sem Pluto TV nem HD."""
import gzip, re, json, os, sys
from collections import defaultdict

import argparse
_ap = argparse.ArgumentParser()
_ap.add_argument('--src', default='/home/hatch/workspace/proactivity/epg-final/epg-final-reconstruido.xml.gz')
_ap.add_argument('--out', default='/home/hatch/workspace/proactivity/epg-final/epg-pluto.xml.gz')
_ap.add_argument('--guides', default='/home/hatch/workspace/epg/iptv-org-epg/guides')
_ap.add_argument('--stats', default='/home/hatch/workspace/proactivity/epg-final/pluto-separado-estatisticas.json')
_args = _ap.parse_args()
SRC = _args.src
OUT = _args.out
GUIDES = _args.guides
PLUTO_COUNTRIES = [("au","au"),("br","br"),("ca","ca"),("de","de"),("dk","dk"),("es","es"),
                   ("fi","fi"),("fr","fr"),("it","it"),("latam","mx"),("no","no"),("se","se"),("uk","uk")]

def norm(s):
    s = re.sub(r"[^a-z0-9 ]", " ", (s or "").lower())
    s = re.sub(r"\b(hd|sd|uhd|4k|fhd)\b", " ", s)
    return re.sub(r"\s+", " ", s).strip()

# 1) canais do ficheiro completo
channels = {} # id -> bloco xml
order = []
with gzip.open(SRC, 'rt', encoding='utf-8', errors='ignore') as f:
    bloco = None
    for line in f:
        if bloco is None:
            if '<channel ' not in line:
                continue
            bloco = line
            if '</channel>' not in line:
                continue
        else:
            bloco += line
            if '</channel>' not in line:
                continue
        bloco = bloco.rstrip('\n')
        m = re.search(r'<channel id="([^"]+)"', bloco)
        if m:
            channels[m.group(1)] = bloco
            order.append(m.group(1))
        bloco = None

def display_of(line):
    m = re.search(r'<display-name[^>]*>([^<]*)</display-name>', line)
    return (m.group(1) if m else '').strip()

# 2) conjunto Pluto: réplica da lógica de add_pluto_layers (só canais próprios)
pluto_ids = {} # id -> país
nomes_guia = {} # id -> nome de exibição da guia Pluto
merged = []
for cc, sfx in PLUTO_COUNTRIES:
    path = os.path.join(GUIDES, f'guide-pluto-{cc}.xml')
    if not os.path.exists(path):
        continue
    src_ch = {}
    with open(path, encoding='utf-8', errors='ignore') as f:
        for line in f:
            m = re.search(r'<channel id="([^"]+)">', line)
            if m:
                src_ch[m.group(1)] = display_of(line)
            if '<programme' in line:
                break
    existing = {}
    for cid in order:
        if cid.endswith('.' + sfx):
            existing[norm(display_of(channels[cid]))] = cid
    for cid, display in src_ch.items():
        core = cid.split('@')[0]
        if not core.endswith('.' + sfx):
            core = re.sub(r'\.[a-z]{2}$', '', core) + '.' + sfx
        if display:
            nomes_guia.setdefault(core, display)
        key = norm(display)
        if key and key in existing and existing[key] != core and core not in channels:
            merged.append((existing[key], cc))
        elif core in channels:
            pluto_ids[core] = cc
# canais com pluto no identificador (EUA e variantes)
for cid in order:
    if 'pluto' in cid.lower() and cid not in pluto_ids:
        sfx = cid.rsplit('.', 1)[-1]
        pluto_ids[cid] = 'us' if sfx == 'us' else sfx
# canais da guia Pluto TV dos EUA presentes no ficheiro final
us_guide = os.path.join(GUIDES, 'guide-us-pluto-tv.xml')
if os.path.exists(us_guide):
    with open(us_guide, encoding='utf-8', errors='ignore') as f:
        for line in f:
            m = re.search(r'<channel id="([^"]+)">', line)
            if m:
                core = m.group(1).split('@')[0]
                if core in channels and core not in pluto_ids:
                    pluto_ids[core] = 'us'
            if '<programme' in line:
                break

print(f'canais Pluto próprios: {len(pluto_ids)}; fundidos em lineares (fora): {len(set(m[0] for m in merged))}')

def nome_de_cid(cid):
    base = cid.split('@', 1)[0]
    partes = [p for p in base.split('.') if p]
    while partes and partes[-1].lower() in (
            'pt', 'br', 'uk', 'us', 'us2', 'ca', 'ca2', 'es', 'fr',
            'it', 'de', 'dk', 'fi', 'no', 'se', 'au', 'mx', 'ie',
            'in', 'plex'):
        partes.pop()
    partes = [p for p in partes
              if p.lower() not in ('hd', 'sd', 'uhd', '4k', 'fhd')]
    texto = ' '.join(partes)
    texto = re.sub(r'(?i)^pluto\s*tv\s*', '', texto)
    texto = re.sub(r'(?i)^plutotv', '', texto)
    texto = re.sub(r'(?<=[a-z])(?=[A-Z])', ' ', texto)
    return re.sub(r'\s+', ' ', texto).strip()


def clean_name(name, cid):
    # nome de exibição com o nome do canal, sem marca Pluto TV:
    # perante nome vazio ou igual ao identificador, restaura o
    # nome da guia Pluto ou deriva do identificador
    n = (name or '').strip()
    if not n or n == cid:
        n = nomes_guia.get(cid, '') or nome_de_cid(cid) or n
    # marca Pluto TV fora em todas as formas: início, meio e
    # fim do nome, com ou sem by, on ou x; fica o resto do nome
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
    return n or nome_de_cid(cid) or cid

# 3) programas dos canais Pluto, janela do ficheiro completo
progs = []
stats = defaultdict(lambda: dict(canais=set(), programas=0, resumo=0, categoria=0, creditos=0, subtitulo=0, episodio=0))
examples = {}
with gzip.open(SRC, 'rt', encoding='utf-8', errors='ignore') as f:
    bloco = None
    for line in f:
        if bloco is None:
            if '<programme ' not in line:
                continue
            bloco = line
            if '</programme>' not in line:
                continue
        else:
            bloco += line
            if '</programme>' not in line:
                continue
        line = bloco.rstrip('\n')
        bloco = None
        m = re.search(r'channel="([^"]+)"', line)
        if not m or m.group(1) not in pluto_ids:
            continue
        cid = m.group(1); cc = pluto_ids[cid]
        progs.append(line)
        st = stats[cc]; st['canais'].add(cid); st['programas'] += 1
        if '<desc' in line: st['resumo'] += 1
        if '<category' in line: st['categoria'] += 1
        if '<credits>' in line: st['creditos'] += 1
        if '<sub-title' in line: st['subtitulo'] += 1
        if '<episode-num' in line: st['episodio'] += 1
        if cc not in examples:
            t = re.search(r'<title[^>]*>([^<]*)</title>', line)
            s = re.search(r'start="(\d{8})(\d{4})', line)
            examples[cc] = f"{display_of(channels[cid])} | {t.group(1) if t else ''} | {s.group(1)} {s.group(2)[:2]}:{s.group(2)[2:]} UTC" if s else ''

# canais sem programas saem
with_progs = set()
for line in progs:
    with_progs.add(re.search(r'channel="([^"]+)"', line).group(1))
sem = [c for c in pluto_ids if c not in with_progs]
print(f'canais com programas: {len(with_progs)}; sem programas (fora): {len(sem)}')

# 4) verificação de sobreposições
from datetime import datetime
def ts(x):
    return datetime.strptime(x, '%Y%m%d%H%M%S')
by_ch = defaultdict(list)
for line in progs:
    mc = re.search(r'channel="([^"]+)"', line)
    ms = re.search(r'start="(\d{14})', line)
    me = re.search(r'stop="(\d{14})', line)
    if mc and ms and me:
        by_ch[mc.group(1)].append((ts(ms.group(1)), ts(me.group(1))))
overlaps = 0
for cid, lst in by_ch.items():
    lst.sort()
    for i in range(1, len(lst)):
        if lst[i][0] < lst[i-1][1]:
            overlaps += 1
print(f'sobreposições: {overlaps}')

# 5) escrita
renames = 0
with gzip.open(OUT, 'wt', encoding='utf-8', compresslevel=9) as out:
    out.write('<?xml version="1.0" encoding="UTF-8"?>\n')
    out.write('<tv generator-info-name="EPG Pluto TV" generator-info-url="https://github.com/riverpso/epg">\n')
    for cid in order:
        if cid not in with_progs:
            continue
        line = channels[cid]
        dn = display_of(line)
        new = clean_name(dn, cid)
        if new != dn:
            renames += 1
            esc = new.replace('&', '&amp;').replace('<', '&lt;')
            if '<display-name' in line:
                line = re.sub(r'(<display-name[^>]*>)[^<]*(</display-name>)', r'\g<1>' + esc + r'\g<2>', line, count=1)
            else:
                line = re.sub(r'(<channel[^>]*>)', r'\g<1><display-name>' + esc + '</display-name>', line, count=1)
        out.write(line + '\n')
    for line in progs:
        out.write(line + '\n')
    out.write('</tv>\n')

report = {
    'canais': len(with_progs), 'programas': len(progs), 'sobreposicoes': overlaps,
    'canais_sem_programas_fora': len(sem), 'nomes_corrigidos': renames,
    'fundidos_em_lineares_fora': len(set(m[0] for m in merged)),
    'por_pais': {cc: {k: (len(v) if isinstance(v, set) else v) for k, v in st.items()} for cc, st in sorted(stats.items())},
    'exemplos': examples,
}
json.dump(report, open(_args.stats, 'w'), indent=1, ensure_ascii=False)
print(json.dumps(report, indent=1, ensure_ascii=False)[:3000])
print('bytes:', os.path.getsize(OUT))
