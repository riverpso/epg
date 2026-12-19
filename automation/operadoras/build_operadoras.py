#!/usr/bin/env python3
"""Constrói EPG separados por operadora portuguesa: Vodafone, NOS e DIGI.

Fontes directas: servidor público da Vodafone e interface pública da NOS.
DIGI: grelha oficial digi.pt/tv/canais com programas das recolhas Vodafone e
NOS, da fonte romena epgshare RO1 e, em último recurso, do EPG v3 publicado.
Janela: 17 a 24 de Dezembro de 2026 (oito dias), horas UTC (Lisboa = WET).
"""
import gzip
import html
import os
import json
import re
import sys
import unicodedata
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

BASE = os.environ.get('EPG_OP_WORK', os.path.dirname(os.path.abspath(__file__)))
SITES = os.environ.get('EPG_IPTV_SITES', os.path.join(os.environ.get('EPG_IPTV_DIR', ''), 'sites'))
V3 = os.environ.get('EPG_BASE_POOL', '')
from zoneinfo import ZoneInfo
_win = os.environ.get('EPG_WINDOW_START', '')
_HOJE = datetime.strptime(_win, '%Y-%m-%d').date() if _win else \
    datetime.now(ZoneInfo('Europe/Lisbon')).date()
START = datetime(_HOJE.year, _HOJE.month, _HOJE.day,
                 tzinfo=ZoneInfo('Europe/Lisbon')).astimezone(timezone.utc)
END = START + timedelta(days=8)
DAYS = [datetime(_HOJE.year, _HOJE.month, _HOJE.day,
                 tzinfo=timezone.utc) + timedelta(days=i)
        for i in range(8)]

UA = {'User-Agent': 'Mozilla/5.0 (compatible; tv_grab_pt_operadoras)'}

# Nomes finais publicados por operadora, com código de país.
# O slug mantém-se como identificador interno; os ficheiros
# intermédios sem logótipos mantêm o nome histórico.
SAIDA_FINAL = {
    'vodafone': 'epg-vodafone.pt.xml.gz',
    'nos': 'epg-nos.pt.xml.gz',
    'digi': 'epg-digi.pt.xml.gz',
}
SEM_LOGOS = {slug: f'epg-{slug}-sem-logos.xml.gz' for slug in SAIDA_FINAL}


def canon(nome):
    s = unicodedata.normalize('NFKD', nome or '')
    s = ''.join(c for c in s if not unicodedata.combining(c)).lower()
    s = re.sub(r'\b(hd|uhd|sd|4k)\b', ' ', s)
    s = re.sub(r'[^a-z0-9]+', ' ', s)
    return ' '.join(s.split())


def sem_hd(nome):
    """Regra: nomes de exibição NOS sem HD final.

    Os identificadores dos canais não mudam; só o nome mostrado.
    """
    return re.sub(r'\s+HD\s*$', '', nome or '').strip()


def slug_id(nome):
    s = unicodedata.normalize('NFKD', nome or '')
    s = ''.join(c for c in s if not unicodedata.combining(c))
    partes = re.findall(r'[A-Za-z0-9]+', s)
    return '.'.join(p[:1].upper() + p[1:] for p in partes) + '.pt'


def http_get(url, headers=None, timeout=30):
    req = urllib.request.Request(url, headers={**UA, **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def limpa_programas(progs):
    """Ordena, remove duplicados e sobreposições; devolve lista limpa."""
    vistos = set()
    unicos = []
    for p in progs:
        if not p['title'] or p['stop'] <= p['start']:
            continue
        if p['stop'] <= START or p['start'] >= END:
            continue
        chave = (p['start'], p['stop'], p['title'])
        if chave in vistos:
            continue
        vistos.add(chave)
        unicos.append(p)
    unicos.sort(key=lambda p: (p['start'], p['stop']))
    saida = []
    for p in unicos:
        if saida and p['start'] < saida[-1]['stop']:
            continue # sobreposição: fica o programa que começou primeiro
        saida.append(p)
    return saida


def conta_sobreposicoes(progs):
    n = 0
    for a, b in zip(progs, progs[1:]):
        if b['start'] < a['stop']:
            n += 1
    return n


# ---------------------------------------------------------------- IDs da v3
def mapa_v3():
    """canon(nome) -> id .pt da v3, para reutilizar identificadores."""
    mapa = {}
    canais = {}
    with gzip.open(V3, 'rb') as f:
        for _ev, el in ET.iterparse(f, events=('end',)):
            if el.tag == 'channel':
                nomes = [(dn.text or '') for dn in el.findall('display-name')]
                canais[el.get('id')] = nomes
                el.clear()
            elif el.tag == 'programme':
                break
    for cid, nomes in canais.items():
        if not cid.endswith('.pt'):
            continue
        for n in nomes:
            mapa.setdefault(canon(n), cid)
        mapa.setdefault(canon(cid.replace('.pt', '').replace('.', ' ')), cid)
    return mapa


MAPA_V3 = mapa_v3()
IDS_USADOS = {}


def id_para(nome, preferido=None):
    if preferido:
        base = preferido.split('@')[0]
        if base.endswith('.pt'):
            cand = base
        else:
            cand = re.sub(r'\.[a-z]{2,3}$', '.pt', base)
    else:
        cand = MAPA_V3.get(canon(nome)) or slug_id(nome)
    chave = canon(nome)
    if cand in IDS_USADOS and IDS_USADOS[cand] != chave:
        cand = slug_id(nome)
    IDS_USADOS[cand] = chave
    return cand


# ------------------------------------------------------------------ Vodafone
def canais_vodafone():
    raiz = ET.parse(f'{SITES}/vodafone.pt/vodafone.pt.channels.xml').getroot()
    return [{'site_id': c.get('site_id'), 'xmltv_id': c.get('xmltv_id'),
             'nome': (c.text or '').strip()} for c in raiz.findall('channel')]


VDF_HEADERS = {'Origin': 'https://www.vodafone.pt',
               'Referer': 'https://www.vodafone.pt/',
               'Accept': 'application/json, text/javascript, */*; q=0.01',
               'Accept-Language': 'pt-PT,pt;q=0.9,en;q=0.8'}


def recolhe_vodafone():
    canais = canais_vodafone()
    tarefas = []
    for c in canais:
        tarefas.append((c, START - timedelta(days=1), '18-00'))
        for d in DAYS:
            for per in ('00-06', '06-12', '12-18', '18-00'):
                tarefas.append((c, d, per))

    def buscar(t):
        c, d, per = t
        url = (f"https://cdn.pt.vtv.vodafone.com/epg/{c['site_id']}/"
               f"{d:%Y/%m/%d}/{per}")
        ultimo = None
        for tentativa in range(3):
            try:
                dados = json.loads(http_get(url, VDF_HEADERS, timeout=25))
                objs = (dados.get('result') or {}).get('objects') or []
                return c['site_id'], objs, None
            except Exception as e: # noqa: BLE001
                ultimo = type(e).__name__
                import time as _t
                _t.sleep(2 * (tentativa + 1))
        return c['site_id'], [], ultimo

    bruto = {c['site_id']: [] for c in canais}
    erros = {c['site_id']: 0 for c in canais}
    feitos = 0
    with ThreadPoolExecutor(max_workers=8) as ex:
        for sid, objs, erro in ex.map(buscar, tarefas):
            feitos += 1
            if feitos % 500 == 0:
                print(f'Vodafone {feitos}/{len(tarefas)}', flush=True)
            if erro:
                erros[sid] += 1
            bruto[sid].extend(objs)

    resultado = {}
    for c in canais:
        progs = []
        for it in bruto[c['site_id']]:
            if not it.get('startDate') or not it.get('endDate'):
                continue
            start = datetime.fromtimestamp(it['startDate'], timezone.utc)
            stop = datetime.fromtimestamp(it['endDate'], timezone.utc)
            if stop < start:
                stop += timedelta(days=1)
            cats = []
            try:
                cats = [g['value'] for g in it['tags']['genre']['objects']]
            except Exception: # noqa: BLE001
                pass
            ano = None
            try:
                ano = str(it['metas']['year']['value'])[:4]
            except Exception: # noqa: BLE001
                pass
            img = None
            try:
                img = it['images'][0]['url']
            except Exception: # noqa: BLE001
                pass
            progs.append({'start': start, 'stop': stop,
                          'title': (it.get('name') or '').strip(),
                          'desc': (it.get('description') or '').strip(),
                          'cats': cats, 'ano': ano, 'img': img})
        cid = id_para(c['nome'], c['xmltv_id'])
        resultado[cid] = {'nome': c['nome'], 'progs': limpa_programas(progs),
                          'erros': erros[c['site_id']],
                          'fonte': 'Vodafone directa'}
    return resultado


# ----------------------------------------------------------------------- NOS
def nos_headers():
    cfg = open(f'{SITES}/nostv.pt/nostv.pt.config.js', encoding='utf-8').read()
    chave = re.search(r"'x-apikey':\s*'([^']+)'", cfg).group(1)
    headers = {'accept': 'application/json', 'origin': 'https://nostv.pt',
               'referer': 'https://nostv.pt/',
               'user-agent': 'Mozilla/5.0 (Linux; Android 6.0; Nexus 5 '
                             'Build/MRA58N) AppleWebKit/537.36 '
                             'Chrome/144.0.0.0 Mobile Safari/537.36',
               'x-apikey': chave, 'x-core-appversion': '2.20.2.2',
               'x-core-devicetype': 'web', 'x-core-timezoneoffset': '3600000',
               'x-core-contentratinglimit': '0', 'x-core-deviceid': ''}
    return chave, headers


def recolhe_nos():
    chave, headers = nos_headers()
    raiz = ET.parse(f'{SITES}/nostv.pt/nostv.pt.channels.xml').getroot()
    mapa_xml = {c.get('site_id'): c.get('xmltv_id')
                for c in raiz.findall('channel')}
    lista = None
    for tentativa in range(6):
        try:
            lista = json.loads(http_get(
                'https://api.clg.nos.pt/nostv/ott/channels/guest'
                f'?client_id={chave}', headers, timeout=45))
            break
        except Exception: # noqa: BLE001
            import time as _t
            _t.sleep(5 * (tentativa + 1))
    if lista is None:
        raise RuntimeError('Lista de canais NOS inacessível')
    canais = [{'site_id': str(c['ServiceId']), 'nome': c['Name']}
              for c in lista]
    min_d = (START - timedelta(days=1)).strftime('%Y-%m-%dT%H:%M:%SZ')
    max_d = (END - timedelta(seconds=1)).strftime('%Y-%m-%dT%H:%M:%SZ')

    def buscar(c):
        url = ('https://api.clg.nos.pt/nostv/ott/schedule/range/contents/'
               f"guest?channels={c['site_id']}&minDate={min_d}"
               f"&maxDate={max_d}&isDateInclusive=true&client_id={chave}")
        try:
            return c, json.loads(http_get(url, headers, timeout=45)), None
        except Exception as e: # noqa: BLE001
            return c, [], type(e).__name__

    resultado = {}
    with ThreadPoolExecutor(max_workers=8) as ex:
        for c, items, erro in ex.map(buscar, canais):
            progs = []
            for it in items:
                md = it.get('Metadata') or {}
                titulo = (md.get('Title') or '').strip()
                if not titulo:
                    continue
                try:
                    start = datetime.strptime(
                        it['UtcDateTimeStart'], '%Y-%m-%dT%H:%M:%SZ'
                    ).replace(tzinfo=timezone.utc)
                    stop = datetime.strptime(
                        it['UtcDateTimeEnd'], '%Y-%m-%dT%H:%M:%SZ'
                    ).replace(tzinfo=timezone.utc)
                except Exception: # noqa: BLE001
                    continue
                cats = [md['GenreDisplay']] if md.get('GenreDisplay') else []
                ep = None
                if md.get('Season') and md.get('Episode'):
                    try:
                        ep = (f"{int(md['Season']) - 1}."
                              f"{int(md['Episode']) - 1}.")
                    except Exception: # noqa: BLE001
                        ep = None
                progs.append({'start': start, 'stop': stop, 'title': titulo,
                              'sub': (md.get('SubTitle') or '').strip(),
                              'desc': (md.get('Description') or '').strip(),
                              'cats': cats, 'ep': ep})
            cid = id_para(c['nome'], mapa_xml.get(c['site_id']))
            nome_canal = 'Canal Macau' if cid == 'CanalMacau.pt' else sem_hd(c['nome'])
            resultado[cid] = {'nome': nome_canal,
                              'progs': limpa_programas(progs),
                              'erros': 1 if erro else 0,
                              'fonte': 'NOS directa'}
    return resultado, canais


# ---------------------------------------------------------------------- DIGI
def grelha_digi():
    texto = open(f'{BASE}/digi-canais.html', encoding='utf-8').read()
    alts = re.findall(r'alt="([^"]+)"', texto)
    excluir = {'menu', 'Ícone: logo DIGI', 'A rede de fibra mais rápida de '
               'Portugal', 'logo_digi_oficial', 'icono'}
    nomes = []
    for a in alts:
        a = html.unescape(a).strip()
        if a in excluir or a.startswith('Ícone'):
            continue
        if a not in nomes:
            nomes.append(a)
    return nomes


def pool_v3():
    """Programas da v3 por canon(nome do canal), só canais .pt."""
    canais = {}
    progs = {}
    with gzip.open(V3, 'rb') as f:
        for _ev, el in ET.iterparse(f, events=('end',)):
            if el.tag == 'channel':
                nomes = [(dn.text or '') for dn in el.findall('display-name')]
                canais[el.get('id')] = nomes[0] if nomes else el.get('id')
                el.clear()
            elif el.tag == 'programme':
                cid = el.get('channel')
                if cid in canais:
                    try:
                        start = datetime.strptime(
                            el.get('start')[:14], '%Y%m%d%H%M%S'
                        ).replace(tzinfo=timezone.utc)
                        stop = datetime.strptime(
                            el.get('stop')[:14], '%Y%m%d%H%M%S'
                        ).replace(tzinfo=timezone.utc)
                    except Exception: # noqa: BLE001
                        el.clear()
                        continue
                    titulo = el.findtext('title') or ''
                    desc = el.findtext('desc') or ''
                    cats = [c.text for c in el.findall('category') if c.text]
                    progs.setdefault(cid, []).append(
                        {'start': start, 'stop': stop, 'title': titulo,
                         'desc': desc, 'cats': cats})
                el.clear()
    return {canon(nomes): limpa_programas(progs.get(cid, []))
            for cid, nomes in canais.items() if cid.endswith('.pt')}


def pool_ro1():
    """Programas romenos do epgshare RO1 por canon(nome)."""
    dados = http_get('https://epgshare01.online/epgshare01/'
                     'epg_ripper_RO1.xml.gz', timeout=120)
    caminho = f'{BASE}/_ro1.xml.gz'
    open(caminho, 'wb').write(dados)
    canais = {}
    progs = {}
    with gzip.open(caminho, 'rb') as f:
        for _ev, el in ET.iterparse(f, events=('end',)):
            if el.tag == 'channel':
                nomes = [(dn.text or '') for dn in el.findall('display-name')]
                canais[el.get('id')] = nomes[0] if nomes else el.get('id')
                el.clear()
            elif el.tag == 'programme':
                cid = el.get('channel')
                try:
                    start = datetime.strptime(
                        el.get('start')[:14], '%Y%m%d%H%M%S'
                    ).replace(tzinfo=timezone.utc)
                    stop = datetime.strptime(
                        el.get('stop')[:14], '%Y%m%d%H%M%S'
                    ).replace(tzinfo=timezone.utc)
                except Exception: # noqa: BLE001
                    el.clear()
                    continue
                progs.setdefault(cid, []).append(
                    {'start': start, 'stop': stop,
                     'title': el.findtext('title') or '',
                     'desc': el.findtext('desc') or '',
                     'cats': [c.text for c in el.findall('category')
                              if c.text]})
                el.clear()
    pool = {}
    for cid, nome in canais.items():
        pool[canon(nome)] = limpa_programas(progs.get(cid, []))
        pool[canon(cid.replace('.', ' '))] = pool[canon(nome)]
    return pool


def pool_ficheiro(caminho):
    import os
    if not os.path.exists(caminho):
        return {}
    nomes = {}
    progs_f = {}
    with gzip.open(caminho, 'rb') as f:
        for _ev, el in ET.iterparse(f, events=('end',)):
            if el.tag == 'channel':
                nomes[el.get('id')] = (el.findtext('display-name') or '')
                el.clear()
            elif el.tag == 'programme':
                def _dt(x):
                    return datetime.strptime(
                        x[:14], '%Y%m%d%H%M%S').replace(tzinfo=timezone.utc)
                progs_f.setdefault(el.get('channel'), []).append({
                    'start': _dt(el.get('start')),
                    'stop': _dt(el.get('stop')),
                    'title': (el.findtext('title') or '').strip(),
                    'desc': (el.findtext('desc') or '').strip(),
                    'cats': [c.text for c in el.findall('category')
                             if c.text]})
                el.clear()
    return {canon(nomes[c]): limpa_programas(v)
            for c, v in progs_f.items() if nomes.get(c)}


def recolhe_digi(vodafone, nos):
    grelha = grelha_digi()
    pool_vdf = {canon(v['nome']): v['progs'] for v in vodafone.values()
                if v['progs']}
    pool_nos = {canon(v['nome']): v['progs'] for v in nos.values()
                if v['progs']}
    if not pool_vdf:
        pool_vdf = pool_ficheiro(f"{BASE}/{SEM_LOGOS['vodafone']}")
    if not pool_nos:
        pool_nos = pool_ficheiro(f"{BASE}/{SEM_LOGOS['nos']}")
    ro1 = pool_ro1()
    v3 = pool_v3()
    # correspondências de nome DIGI -> nome nas fontes
    alias = {
        'história': 'canal historia', 'panda': 'canal panda',
        'disney junior': 'disney jr', 'record tv': 'record',
        'v+': 'v tvi', 'globo': 'globo', 'historia': 'canal historia',
        'id - investigation discovery': 'id investigation discovery',
        'my zen tv': 'myzen tv', 'funbox hd': 'funbox',
        'fast&funbox hd': 'fast funbox', 'fightbox hd': 'fightbox',
        'docubox hd': 'docubox', 'fashionbox hd': 'fashion box',
        'filmbox+ festival': 'filmbox festival', 'euronews (inglês)':
        'euronews english', 'euronews (português)': 'euronews pt',
        'france 24 (inglês)': 'france 24 english',
        'france 24 (francês)': 'france 24 fr',
        'france 24 (espanhol)': 'france 24 espanol',
        'digi 24': 'digi 24', 'now news': 'news now', 'rtp notícias':
        'rtp noticias', 'baby tv': 'babytv', 'star channel': 'star channel',
    }
    resultado = {}
    for nome in grelha:
        chave = alias.get(nome.lower(), canon(nome))
        fontes = [('Vodafone directa', pool_vdf), ('NOS directa', pool_nos),
                  ('epgshare RO1', ro1), ('EPG v3', v3)]
        progs, fonte = [], None
        for rotulo, pool in fontes:
            cand = pool.get(chave) or pool.get(canon(nome))
            if cand:
                progs, fonte = cand, rotulo
                break
        cid = id_para(nome)
        resultado[cid] = {'nome': nome, 'progs': progs, 'erros': 0,
                          'fonte': fonte}
    return resultado, grelha


# ------------------------------------------------------------------- escrita
def fmt(dt):
    return dt.strftime('%Y%m%d%H%M%S +0000')


def escreve(caminho, resultado, gerador):
    canais = {cid: v for cid, v in resultado.items() if v['progs']}
    with gzip.open(caminho, 'wb') as f:
        f.write(b"<?xml version='1.0' encoding='utf-8'?>\n")
        f.write(f'<tv generator-info-name="{gerador}" '
                f'generator-info-url="https://github.com/riverpso/epg">\n'
                .encode('utf-8'))
        def _limpar_marca_final(_n):
            for _marca in ("France Télévisions",
                           "National Geographic", "Warner Bros",
                           "NBCUniversal", "NBC Universal",
                           "ViacomCBS", "Viacom", "Paramount",
                           "Disney", "Warner", "Sony", "Fox",
                           "BBC", "Sky", "Canal+", "Discovery",
                           "Euronews", "Mediaset", "Atresmedia",
                           "Televisa", "Univision", "Telemundo",
                           "Azteca", "Caracol", "RCN", "Globo",
                           "Record", "SBT", "Band", "Movistar",
                           "Orange", "Vodafone", "Bell", "Rogers",
                           "Xfinity", "DirecTV", "Virgin",
                           "TIMvision", "TIM", "Claro", "Vivo",
                           "Oi", "M6", "TF1", "RTL", "RAI",
                           "AMC", "A&E"):
                _m = re.search(r'(?i)\s+' + re.escape(_marca) +
                               r'\s*$', _n)
                if _m and _n[:_m.start()].strip():
                    return _n[:_m.start()].strip()
            return _n

        for cid in sorted(canais):
            ch = ET.Element('channel', {'id': cid})
            dn = ET.SubElement(ch, 'display-name', {'lang': 'pt'})
            # nome de exibição sem HD, SD ou UHD final e sem
            # atribuição de empresa com by no fim do nome;
            # limpeza repetida até estabilizar, para a remoção
            # de marca ou de atribuição não expor qualidade
            # final nem o contrário
            _n = canais[cid]['nome'] or ''
            for _passo in range(3):
                _antes = _n
                _n = re.sub(r'(?i)\s+by\s+[A-ZÀ-Þ][^|]*$',
                            '', _n)
                _n = _limpar_marca_final(_n)
                _n = re.sub(
                    r'(?i)[\s\-–—·.|]+(HD|SD|UHD|4K|FHD)'
                    r'[\s.]*$', '', _n).strip()
                if _n == _antes:
                    break
            dn.text = _n or canais[cid]['nome']
            f.write(ET.tostring(ch, encoding='utf-8') + b'\n')
        for cid in sorted(canais):
            for p in canais[cid]['progs']:
                pr = ET.Element('programme', {
                    'start': fmt(p['start']), 'stop': fmt(p['stop']),
                    'channel': cid})
                t = ET.SubElement(pr, 'title', {'lang': 'pt'})
                t.text = p['title']
                if p.get('sub'):
                    st = ET.SubElement(pr, 'sub-title', {'lang': 'pt'})
                    st.text = p['sub']
                if p.get('desc'):
                    d = ET.SubElement(pr, 'desc', {'lang': 'pt'})
                    d.text = p['desc']
                for cat in p.get('cats') or []:
                    c = ET.SubElement(pr, 'category', {'lang': 'pt'})
                    c.text = cat
                if p.get('ep'):
                    e = ET.SubElement(pr, 'episode-num',
                                      {'system': 'xmltv_ns'})
                    e.text = p['ep']
                if p.get('ano'):
                    d = ET.SubElement(pr, 'date')
                    d.text = str(p['ano'])
                if p.get('img'):
                    ET.SubElement(pr, 'icon', {'src': p['img']})
                f.write(ET.tostring(pr, encoding='utf-8') + b'\n')
        f.write(b'</tv>\n')
    return canais


def exemplos(canais, n=3):
    saida = []
    for cid in sorted(canais):
        hoje = [p for p in canais[cid]['progs']
                if START <= p['start'] < START + timedelta(days=1)]
        if hoje:
            p = hoje[len(hoje) // 2]
            saida.append({'canal': canais[cid]['nome'],
                          'hora': p['start'].strftime('%H:%M'),
                          'titulo': p['title']})
        if len(saida) >= n:
            break
    return saida


def main():
    import os
    etapa = os.environ.get('ETAPA', 'all')
    stats = {}
    if os.path.exists(f'{BASE}/estatisticas.json'):
        stats = json.load(open(f'{BASE}/estatisticas.json', encoding='utf-8'))

    def grava():
        json.dump(stats, open(f'{BASE}/estatisticas.json', 'w',
                              encoding='utf-8'), ensure_ascii=False, indent=1)

    vdf = {}
    if etapa in ('all', 'vodafone'):
        print('Vodafone...', flush=True)
        vdf = recolhe_vodafone()
        canais = escreve(f"{BASE}/{SEM_LOGOS['vodafone']}", vdf,
                         'EPG Vodafone Portugal')
        stats['vodafone'] = {
            'grelha': len(vdf), 'canais': len(canais),
            'programas': sum(len(v['progs']) for v in canais.values()),
            'sobreposicoes': sum(conta_sobreposicoes(v['progs'])
                                 for v in canais.values()),
            'em_falta': [{'nome': v['nome'], 'erros': v['erros']}
                         for v in vdf.values() if not v['progs']],
            'exemplos': exemplos(canais)}
        grava()
        print(json.dumps(stats['vodafone'], ensure_ascii=False)[:400],
              flush=True)
        if etapa == 'vodafone':
            print('OK')
            return

    nos = {}
    if etapa in ('all', 'nos', 'digi'):
        print('NOS...', flush=True)
        nos, lista_nos = recolhe_nos()
        canais = escreve(f"{BASE}/{SEM_LOGOS['nos']}", nos,
                         'EPG NOS Portugal')
        stats['nos'] = {
            'grelha': len(lista_nos), 'canais': len(canais),
            'programas': sum(len(v['progs']) for v in canais.values()),
            'sobreposicoes': sum(conta_sobreposicoes(v['progs'])
                                 for v in canais.values()),
            'em_falta': [{'nome': v['nome'], 'erros': v['erros']}
                         for v in nos.values() if not v['progs']],
            'exemplos': exemplos(canais)}
        grava()
        print(json.dumps(stats['nos'], ensure_ascii=False)[:400], flush=True)

    if etapa in ('all', 'digi', 'digi-solo'):
        print('DIGI...', flush=True)
        digi, grelha = recolhe_digi(vdf, nos)
        canais = escreve(f"{BASE}/{SEM_LOGOS['digi']}", digi,
                         'EPG DIGI Portugal')
        stats['digi'] = {
            'grelha': len(grelha), 'canais': len(canais),
            'programas': sum(len(v['progs']) for v in canais.values()),
            'sobreposicoes': sum(conta_sobreposicoes(v['progs'])
                                 for v in canais.values()),
            'em_falta': [{'nome': v['nome']} for v in digi.values()
                         if not v['progs']],
            'fontes': {v['nome']: v['fonte'] for v in digi.values()
                       if v['progs']},
            'exemplos': exemplos(canais)}
        grava()
        print(json.dumps(stats['digi'], ensure_ascii=False)[:400], flush=True)

    print('OK')


if __name__ == '__main__':
    main()
