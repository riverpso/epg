#!/usr/bin/env python3
"""EPG separado só Pluto TV: canais Pluto do EPG único, detalhes completos,
logótipos brancos Vodafone sem marca Pluto, nomes sem Pluto TV nem HD."""
import copy, gzip, re, json, os, sys, urllib.request
import xml.etree.ElementTree as ET
from collections import defaultdict
from datetime import datetime, timedelta, timezone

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

# --- preenchimento, enriquecimento e API (frente F) ---
DESC_PREENCHIMENTO = {"no info available", "no information available"}
TITULOS_PREENCHIMENTO = {
    "Channel No Longer Available", "Canal no disponible", "Pck Preview",
    "COMUNICADO IMPORTANTE", "Canal Não Disponível",
    "Informação Não Disponibilizada Pelo Canal",
}
PLUTO_API_URL_TEMPLATE = os.environ.get(
    "PLUTO_API_URL_TEMPLATE", "https://api.pluto.tv/v2/channels/{id}")
HEX24 = re.compile(r"([0-9a-f]{24})")


def _norm_simples(s):
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", " ", (s or "").lower())).strip()


def parse_dt(s):
    s = (s or "").strip()
    try:
        return datetime.strptime(s, "%Y%m%d%H%M%S %z").astimezone(timezone.utc)
    except Exception:
        pass
    try:
        return datetime.strptime(s[:14], "%Y%m%d%H%M%S").replace(tzinfo=timezone.utc)
    except Exception:
        return None


def _eh_preenchimento_el(pr, display=""):
    titulo = (pr.findtext("title") or "").strip()
    if titulo in TITULOS_PREENCHIMENTO:
        return True
    desc = pr.find("desc")
    if _norm_simples(desc.text if desc is not None else "") not in DESC_PREENCHIMENTO:
        return False
    if display and _norm_simples(titulo) == _norm_simples(display):
        return True
    st, sp = parse_dt(pr.get("start")), parse_dt(pr.get("stop"))
    if st is not None and sp is not None and sp - st >= timedelta(hours=24):
        return True
    return False


def _substituir_desc_prefixo(kept, donor):
    """Substituição de desc perante prefixo estrito mais longo,
    por língua; desc mantido vazio recebe o dador."""
    changed = False
    for new_desc in donor.findall("desc"):
        nt = new_desc.text or ""
        if not nt.strip() or _norm_simples(nt) in DESC_PREENCHIMENTO:
            continue
        lang = new_desc.get("lang")
        alvo = None
        for cand in kept.findall("desc"):
            if cand.get("lang") == lang:
                alvo = cand
                break
        if alvo is None:
            kept.append(copy.deepcopy(new_desc))
            changed = True
            continue
        kt = alvo.text or ""
        if not kt.strip() or _norm_simples(kt) in DESC_PREENCHIMENTO:
            idx = list(kept).index(alvo)
            kept.remove(alvo)
            kept.insert(idx, copy.deepcopy(new_desc))
            changed = True
        elif len(nt) > len(kt) and nt.startswith(kt):
            idx = list(kept).index(alvo)
            kept.remove(alvo)
            kept.insert(idx, copy.deepcopy(new_desc))
            changed = True
    for tag in ("category", "sub-title", "episode-num", "credits"):
        if kept.find(tag) is None and donor.find(tag) is not None:
            kept.append(copy.deepcopy(donor.find(tag)))
            changed = True
    return changed


def _candidatos_api_pluto(dados):
    linhas = []
    if not isinstance(dados, dict):
        return linhas
    timelines = dados.get("timelines") or dados.get("timeline") or []
    if isinstance(timelines, dict):
        timelines = [timelines]
    for tl in timelines:
        if not isinstance(tl, dict):
            continue
        ep = tl.get("episode") or {}
        if not isinstance(ep, dict):
            ep = {}
        desc = (ep.get("description") or tl.get("description")
                or ep.get("summary") or tl.get("summary") or "")
        titulo = (ep.get("name") or tl.get("title") or ep.get("title") or "")
        inicio = (tl.get("start") or tl.get("startTime") or ep.get("start") or "")
        if desc:
            linhas.append((str(inicio), str(titulo), str(desc)))
    return linhas


def _consultar_api_pluto(hexid):
    url = PLUTO_API_URL_TEMPLATE.format(id=hexid)
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=60) as r:
            dados = json.load(r)
    except Exception:
        return []
    return _candidatos_api_pluto(dados)


def _desc_api_mais_longo(desc_actual, candidatos, titulo=""):
    actual = desc_actual or ""
    if not actual.strip():
        return None
    titulo_norm = _norm_simples(titulo)
    melhor = None
    for _inicio, cand_titulo, cand_desc in candidatos:
        if len(cand_desc) <= len(actual) or not cand_desc.startswith(actual):
            continue
        if titulo_norm and _norm_simples(cand_titulo) == titulo_norm:
            return cand_desc
        if melhor is None:
            melhor = cand_desc
    return melhor


# 3) programas dos canais Pluto, janela do ficheiro completo
prog_els = []
with gzip.open(SRC, 'rb') as f:
    for _ev, el in ET.iterparse(f, events=('end',)):
        if el.tag == 'programme':
            if el.get('channel') in pluto_ids:
                prog_els.append(copy.deepcopy(el))
            el.clear()
        elif el.tag == 'channel':
            el.clear()

display_src = {cid: display_of(channels[cid]) for cid in pluto_ids if cid in channels}


def _intervalos(el):
    st, sp = parse_dt(el.get("start")), parse_dt(el.get("stop"))
    if st is None:
        return None
    if sp is None or sp <= st:
        sp = st + timedelta(minutes=30)
    return st, sp


# preenchimento da origem sobreposto a programa real sai
_reais_por_canal = defaultdict(list)
for _el in prog_els:
    if not _eh_preenchimento_el(_el, display_src.get(_el.get('channel'), '')):
        _iv = _intervalos(_el)
        if _iv:
            _reais_por_canal[_el.get('channel')].append(_iv)
_antes = len(prog_els)
prog_els = [
    _el for _el in prog_els
    if not (_eh_preenchimento_el(_el, display_src.get(_el.get('channel'), ''))
            and _intervalos(_el)
            and any(_intervalos(_el)[0] < e and _intervalos(_el)[1] > s
                    for s, e in _reais_por_canal.get(_el.get('channel'), [])))
]
preenchimentos_removidos = _antes - len(prog_els)

# 3b) enriquecimento a partir das guias da recolha
def _core_guia(cid, sfx):
    core = cid.split('@')[0]
    if not core.endswith('.' + sfx):
        core = re.sub(r'\.[a-z]{2}$', '', core) + '.' + sfx
    return core


dadores = []  # (core, elemento)
for cc, sfx in PLUTO_COUNTRIES:
    path = os.path.join(GUIDES, f'guide-pluto-{cc}.xml')
    if not os.path.exists(path):
        continue
    guia_display = {}
    with open(path, encoding='utf-8', errors='ignore') as f:
        for line in f:
            m = re.search(r'<channel id="([^"]+)">', line)
            if m:
                guia_display[m.group(1)] = display_of(line)
            if '<programme' in line:
                break
    for _ev, el in ET.iterparse(path, events=('end',)):
        if el.tag == 'programme':
            core = _core_guia(el.get('channel') or '', sfx)
            if core in pluto_ids and not _eh_preenchimento_el(
                    el, guia_display.get(el.get('channel'), '')):
                dadores.append((core, copy.deepcopy(el)))
            el.clear()
        elif el.tag == 'channel':
            el.clear()
_us_guia = os.path.join(GUIDES, 'guide-us-pluto-tv.xml')
if os.path.exists(_us_guia):
    guia_display = {}
    with open(_us_guia, encoding='utf-8', errors='ignore') as f:
        for line in f:
            m = re.search(r'<channel id="([^"]+)">', line)
            if m:
                guia_display[m.group(1)] = display_of(line)
            if '<programme' in line:
                break
    for _ev, el in ET.iterparse(_us_guia, events=('end',)):
        if el.tag == 'programme':
            core = (el.get('channel') or '').split('@')[0]
            if core in pluto_ids and not _eh_preenchimento_el(
                    el, guia_display.get(el.get('channel'), '')):
                dadores.append((core, copy.deepcopy(el)))
            el.clear()
        elif el.tag == 'channel':
            el.clear()

enriquecidos_guia = 0
inseridos_guia = 0
preenchimentos_substituidos = 0
_janela_canal = {}
for _el in prog_els:
    _iv = _intervalos(_el)
    if not _iv:
        continue
    _cid = _el.get('channel')
    if _cid in _janela_canal:
        _janela_canal[_cid] = (min(_janela_canal[_cid][0], _iv[0]),
                               max(_janela_canal[_cid][1], _iv[1]))
    else:
        _janela_canal[_cid] = _iv
# índice por canal com intervalos pré-calculados: a procura de
# sobrepostos deixa de percorrer a lista completa por cada dador
_por_canal = defaultdict(list)
for _el in prog_els:
    _por_canal[_el.get('channel')].append((_el, _intervalos(_el)))
_removidos = set()
for core, dador in dadores:
    div = _intervalos(dador)
    if not div:
        continue
    sobrepostos = [
        _el for _el, _iv in _por_canal.get(core, [])
        if _iv and div[0] < _iv[1] and div[1] > _iv[0]
    ]
    reais = [_el for _el in sobrepostos
             if not _eh_preenchimento_el(_el, display_src.get(core, ''))]
    if reais:
        alvo = None
        for _el in reais:
            if _el.get('start') == dador.get('start'):
                alvo = _el
                break
        if alvo is None:
            dt_norm = _norm_simples(dador.findtext('title') or '')
            for _el in reais:
                if _norm_simples(_el.findtext('title') or '') == dt_norm:
                    alvo = _el
                    break
        if alvo is not None and _substituir_desc_prefixo(alvo, dador):
            enriquecidos_guia += 1
        continue
    janela = _janela_canal.get(core)
    if not janela or div[0] < janela[0] or div[0] >= janela[1]:
        continue
    if sobrepostos:
        for _el in sobrepostos:
            _removidos.add(id(_el))
        _por_canal[core] = [
            (_el, _iv) for _el, _iv in _por_canal.get(core, [])
            if id(_el) not in _removidos
        ]
        preenchimentos_substituidos += 1
    novo = copy.deepcopy(dador)
    novo.set('channel', core)
    prog_els.append(novo)
    _por_canal[core].append((novo, _intervalos(novo)))
    inseridos_guia += 1
if _removidos:
    prog_els = [_el for _el in prog_els if id(_el) not in _removidos]

# 3c) consulta à API perante resumo a 255 caracteres
enriquecidos_api = 0
_hex_canais = {}
for _el in prog_els:
    m = HEX24.match(_el.get('channel') or '')
    if m and any(len(d.text or '') == 255 for d in _el.findall('desc')):
        _hex_canais.setdefault(m.group(1), []).append(_el)
for hexid, els in _hex_canais.items():
    candidatos = _consultar_api_pluto(hexid)
    if not candidatos:
        continue
    for _el in els:
        titulo = _el.findtext('title') or ''
        changed = False
        for desc_el in _el.findall('desc'):
            if len(desc_el.text or '') != 255:
                continue
            novo = _desc_api_mais_longo(desc_el.text or '', candidatos, titulo)
            if novo:
                desc_el.text = novo
                changed = True
        if changed:
            enriquecidos_api += 1
desc_255_restantes = sum(
    1 for _el in prog_els
    if any(len(d.text or '') == 255 for d in _el.findall('desc')))

# Limpeza final dos programas Pluto: só os elementos que o
# TiviMate mostra, com créditos mantidos perante dúvida
# registada. O icon do canal fica; icon de programa sai.
_PLUTO_MANTER_SEP = {"title", "sub-title", "desc", "credits",
                     "date", "category", "episode-num", "rating"}
for _el in prog_els:
    for _filho in list(_el):
        if (_filho.tag not in _PLUTO_MANTER_SEP
                or (_filho.tag == "episode-num"
                    and (_filho.get("system") or "")
                    not in ("onscreen", ""))):
            _el.remove(_filho)

prog_els.sort(key=lambda e: (e.get('channel') or '', e.get('start') or ''))
progs = [ET.tostring(_el, encoding='unicode') for _el in prog_els]
stats = defaultdict(lambda: dict(canais=set(), programas=0, resumo=0, categoria=0, creditos=0, subtitulo=0, episodio=0))
examples = {}
for _el in prog_els:
    cid = _el.get('channel'); cc = pluto_ids[cid]
    st = stats[cc]; st['canais'].add(cid); st['programas'] += 1
    if _el.find('desc') is not None: st['resumo'] += 1
    if _el.find('category') is not None: st['categoria'] += 1
    if _el.find('credits') is not None: st['creditos'] += 1
    if _el.find('sub-title') is not None: st['subtitulo'] += 1
    if _el.find('episode-num') is not None: st['episodio'] += 1
    if cc not in examples:
        s = re.search(r'start="(\d{8})(\d{4})', _el.get('start') or '')
        examples[cc] = f"{display_of(channels[cid])} | {_el.findtext('title') or ''} | {s.group(1)} {s.group(2)[:2]}:{s.group(2)[2:]} UTC" if s else ''

# canais sem programas saem
with_progs = set(_el.get('channel') for _el in prog_els)
sem = [c for c in pluto_ids if c not in with_progs]
print(f'canais com programas: {len(with_progs)}; sem programas (fora): {len(sem)}')
print(f'enriquecidos_guia={enriquecidos_guia} inseridos_guia={inseridos_guia} '
      f'enriquecidos_api={enriquecidos_api} desc_255_restantes={desc_255_restantes} '
      f'preenchimentos_removidos={preenchimentos_removidos} '
      f'preenchimentos_substituidos={preenchimentos_substituidos}')

# 4) verificação de sobreposições
by_ch = defaultdict(list)
for _el in prog_els:
    _iv = _intervalos(_el)
    if _iv:
        by_ch[_el.get('channel')].append(_iv)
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
    'desc_255_restantes': desc_255_restantes,
    'enriquecidos_guia': enriquecidos_guia, 'inseridos_guia': inseridos_guia,
    'enriquecidos_api': enriquecidos_api,
    'preenchimentos_removidos': preenchimentos_removidos,
    'preenchimentos_substituidos': preenchimentos_substituidos,
    'canais_sem_programas_fora': len(sem), 'nomes_corrigidos': renames,
    'fundidos_em_lineares_fora': len(set(m[0] for m in merged)),
    'por_pais': {cc: {k: (len(v) if isinstance(v, set) else v) for k, v in st.items()} for cc, st in sorted(stats.items())},
    'exemplos': examples,
}
json.dump(report, open(_args.stats, 'w'), indent=1, ensure_ascii=False)
print(json.dumps(report, indent=1, ensure_ascii=False)[:3000])
print('bytes:', os.path.getsize(OUT))
