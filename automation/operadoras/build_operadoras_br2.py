#!/usr/bin/env python3
"""EPG brasileiros por operadora: Vivo, Claro, Oi e Sky Brasil.

Programas das recolhas verificadas (guide-br.xml da recolha
iptv-org com Vivo, Claro, Claro TV+ e Meu Guia; guide-br-mi3.xml da mi.tv),
das fontes epgshare BR1 e BR2 e do combinado brasileiro v4, com tentativas
directas adicionais à Vivo e ao gatekeeper da Claro para canais em falta.
Janela: 17 a 24 de Dezembro de 2026.
"""
import gzip
import html
import os
import json
import re
import sys
import urllib.parse
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from build_operadoras import ( # noqa: E402
    BASE, START, END, DAYS, canon, limpa_programas, conta_sobreposicoes,
    http_get, escreve, exemplos)
from build_operadoras_br import ( # noqa: E402
    canais_xml, id_br, exemplos_br, VIVO_GRELHA, GK_HEADERS, SP)

GUIDES = os.environ.get('EPG_IPTV_GUIDES', '')
V4 = os.environ.get('EPG_BASE_POOL', '')

# Nomes finais publicados por operadora, com código de país.
# O slug (chave) mantém-se como identificador interno, por
# exemplo nas chaves de estatísticas; os ficheiros intermédios
# sem logótipos mantêm o nome histórico.
SAIDA_FINAL = {
    'vivo': 'epg-vivo.br.xml.gz',
    'claro': 'epg-claro.br.xml.gz',
    'oi': 'epg-oi.br.xml.gz',
    'sky': 'epg-sky.br.xml.gz',
}
SEM_LOGOS = {slug: f'epg-{slug}-sem-logos.xml.gz' for slug in SAIDA_FINAL}


def parse_dt(s):
    m = re.match(r'(\d{14})\s*([+-]\d{4})?', s or '')
    if not m:
        return None
    dt = datetime.strptime(m.group(1), '%Y%m%d%H%M%S')
    off = m.group(2)
    if off:
        sinal = 1 if off[0] == '+' else -1
        delta = timedelta(hours=int(off[1:3]), minutes=int(off[3:5])) * sinal
        dt = dt.replace(tzinfo=timezone(delta)).astimezone(timezone.utc)
    else:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def ler_guia(caminho):
    """Devolve {xmltv_id: [programas]} e {xmltv_id: nome}."""
    canais = {}
    progs = {}
    abrir = gzip.open if caminho.endswith('.gz') else open
    with abrir(caminho, 'rb') as f:
        for _ev, el in ET.iterparse(f, events=('end',)):
            if el.tag == 'channel':
                nomes = [(dn.text or '') for dn in el.findall('display-name')]
                canais[el.get('id')] = nomes[0] if nomes else el.get('id')
                el.clear()
            elif el.tag == 'programme':
                start = parse_dt(el.get('start'))
                stop = parse_dt(el.get('stop'))
                titulo = (el.findtext('title') or '').strip()
                if start and stop and titulo:
                    ep = None
                    en = el.find('episode-num')
                    if en is not None and en.text:
                        ep = en.text.strip()
                    ano = el.findtext('date')
                    icone = el.find('icon')
                    progs.setdefault(el.get('channel'), []).append({
                        'start': start, 'stop': stop, 'title': titulo,
                        'sub': (el.findtext('sub-title') or '').strip(),
                        'desc': (el.findtext('desc') or '').strip(),
                        'cats': [c.text for c in el.findall('category')
                                 if c.text],
                        'ep': ep, 'ano': (ano or '').strip()[:4] or None,
                        'img': icone.get('src') if icone is not None else None})
                el.clear()
    return canais, progs


def pool_por_canon(fontes):
    """fontes: [(rotulo, canais, progs)] -> {canon: (rotulo, [progs])}."""
    pool = {}
    for rotulo, canais, progs in fontes:
        for cid, nome in canais.items():
            lista = limpa_programas(progs.get(cid, []))
            if not lista:
                continue
            for chave in {canon(nome), canon(cid.split('@')[0]
                                            .replace('.', ' '))}:
                if chave and chave not in pool:
                    pool[chave] = (rotulo, lista)
    return pool


def pool_desc(fontes):
    """(canon título, start) -> campos de enriquecimento."""
    pool = {}
    for _rotulo, _canais, progs in fontes:
        for lista in progs.values():
            for p in lista:
                chave = (canon(p['title']), p['start'])
                if chave not in pool and (p.get('desc') or p.get('cats')):
                    pool[chave] = p
    return pool


def enriquece(progs, pool):
    n_desc = n_cat = 0
    for p in progs:
        fonte = pool.get((canon(p['title']), p['start']))
        if fonte:
            if not p.get('desc') and fonte.get('desc'):
                p['desc'] = fonte['desc']
                n_desc += 1
            if not p.get('cats') and fonte.get('cats'):
                p['cats'] = fonte['cats']
                n_cat += 1
            for campo in ('sub', 'ep', 'ano', 'img'):
                if not p.get(campo) and fonte.get(campo):
                    p[campo] = fonte[campo]
    return n_desc, n_cat


# ------------------------------------------------------------- Vivo directa
def vivo_directo(falta):
    """Tenta a interface da Vivo por dia, só para canais em falta."""
    tarefas = [(c, d) for c in falta for d in DAYS]

    def buscar(t):
        c, d = t
        ini = int(d.timestamp())
        fim = int((d + timedelta(days=1)).timestamp())
        url = VIVO_GRELHA.format(ini=ini, fim=fim, pid=c['site_id'])
        try:
            dados = json.loads(http_get(url, timeout=30))
            return c['site_id'], dados.get('Content') or [], None
        except Exception as e: # noqa: BLE001
            return c['site_id'], [], type(e).__name__

    bruto = {c['site_id']: [] for c in falta}
    erros = {c['site_id']: 0 for c in falta}
    feitos = 0
    with ThreadPoolExecutor(max_workers=8) as ex:
        for sid, items, erro in ex.map(buscar, tarefas):
            feitos += 1
            if feitos % 400 == 0:
                print(f'Vivo directa {feitos}/{len(tarefas)}', flush=True)
            if erro:
                erros[sid] += 1
            bruto[sid].extend(items)
    saida = {}
    for c in falta:
        progs = []
        for it in bruto[c['site_id']]:
            titulo = (it.get('Title') or '').strip()
            if not titulo or not it.get('Start') or not it.get('End'):
                continue
            cats = []
            rel = it.get('Relations') or {}
            for g in (rel.get('Genre') or []):
                if g.get('Name'):
                    cats.append(g['Name'])
            ep = None
            if it.get('SeasonNumber') and it.get('EpisodeNumber'):
                try:
                    ep = (f"{int(it['SeasonNumber']) - 1}."
                          f"{int(it['EpisodeNumber']) - 1}.")
                except Exception: # noqa: BLE001
                    ep = None
            imgs = []
            try:
                imgs = [v['Url'] for v in it['Images']['VideoFrame']
                        if v.get('Url')]
            except Exception: # noqa: BLE001
                pass
            progs.append({
                'start': datetime.fromtimestamp(it['Start'], timezone.utc),
                'stop': datetime.fromtimestamp(it['End'], timezone.utc),
                'title': titulo,
                'desc': (it.get('Description') or '').strip(),
                'cats': cats, 'ep': ep,
                'img': imgs[0] if imgs else None})
        saida[c['site_id']] = (limpa_programas(progs),
                               'erro' if erros[c['site_id']] else None)
    return saida


# ---------------------------------------------------------- Claro gatekeeper
def gatekeeper_directo(falta):
    tarefas = [(c, d) for c in falta for d in DAYS]

    def buscar(t):
        c, d = t
        ini = d.strftime('%Y-%m-%dT%H:%M:%SZ')
        fim = (d + timedelta(days=1) - timedelta(minutes=1)).strftime(
            '%Y-%m-%dT%H:%M:%SZ')
        q = urllib.parse.quote(f"id_revel:({c['site_id']}) AND id_cidade:1",
                               safe='():')
        fq = urllib.parse.quote(f'dh_inicio:[{ini} TO {fim}]', safe=':[]')
        url = ('https://programacao.claro.com.br/gatekeeper/exibicao/select'
               f'?q={q}&wt=json&rows=100000&start=0'
               '&sort=id_canal+asc,dh_inicio+asc'
               '&fl=dh_fim+dh_inicio+st_titulo+titulo+id_programa+id_canal'
               f'+id_cidade&fq={fq}')
        ultimo = None
        for t2 in range(3):
            try:
                dados = json.loads(http_get(url, GK_HEADERS, timeout=30))
                return c['site_id'], dados['response']['docs'], None
            except Exception as e: # noqa: BLE001
                ultimo = type(e).__name__
                import time as _t
                _t.sleep(2 * (t2 + 1))
        return c['site_id'], [], ultimo

    bruto = {c['site_id']: [] for c in falta}
    erros = {c['site_id']: 0 for c in falta}
    with ThreadPoolExecutor(max_workers=6) as ex:
        for sid, docs, erro in ex.map(buscar, tarefas):
            if erro:
                erros[sid] += 1
            bruto[sid].extend(docs)
    saida = {}
    for c in falta:
        progs = []
        for it in bruto[c['site_id']]:
            titulo = (it.get('titulo') or '').strip()
            if not titulo:
                continue
            try:
                start = datetime.strptime(
                    it['dh_inicio'], '%Y-%m-%dT%H:%MZ'
                ).replace(tzinfo=SP).astimezone(timezone.utc)
                stop = datetime.strptime(
                    it['dh_fim'], '%Y-%m-%dT%H:%MZ'
                ).replace(tzinfo=SP).astimezone(timezone.utc)
            except Exception: # noqa: BLE001
                continue
            progs.append({'start': start, 'stop': stop, 'title': titulo,
                          'desc': '', 'cats': []})
        saida[c['site_id']] = (limpa_programas(progs), erros[c['site_id']])
    return saida


# ------------------------------------------------------------------ grelhas
def grelha_oi():
    nomes = {}
    teleco = json.load(open(f'{BASE}/grelhas-teleco.json', encoding='utf-8'))
    for n in teleco['oi']:
        nomes[canon(n)] = n
    t = open(f'{BASE}/oi-tekimobile.html', encoding='utf-8',
             errors='ignore').read()
    for r in re.findall(r'<tr[^>]*>(.*?)</tr>', t, re.S | re.I):
        cells = [html.unescape(re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', c))
                               ).strip()
                 for c in re.findall(r'<t[dh][^>]*>(.*?)</t[dh]>', r,
                                     re.S | re.I)]
        if len(cells) >= 2 and ';' in cells[1]:
            for n in cells[1].split(';'):
                n = re.sub(r'\s+', ' ', n).strip(' .')
                if n and len(n) > 1:
                    nomes.setdefault(canon(n), n)
    return sorted(nomes.values())


def grelha_sky():
    mestra = json.load(open(
        os.path.join(os.environ.get('EPG_OVERLAY_DIR', ''), 'lista-mestra-br.json'),
        encoding='utf-8'))
    return [c['display_name'] for c in mestra['canais']
            if 'Sky' in c['fontes']]


ALIAS_BR = {
    'arte1': ['arte 1'], 'canal sony': ['sony channel', 'sony'],
    'canal viva': ['viva'], 'espn brasil': ['espn'],
    'fox sports2': ['fox sports 2'], 'fox sports 2 h': ['fox sports 2'],
    'home health': ['discovery home health', 'home health'],
    'id investigacao discovery': ['investigacao discovery', 'id'],
    'hbo plus hbo': ['hbo plus'], 'clima tempo': ['climatempo'],
    'discovery kids': ['discovery kids'], 'cartoon': ['cartoon network'],
    'nickelodeon': ['nickelodeon', 'nick'], 'band sports': ['bandsports'],
    'discovery': ['discovery channel'], 'tnt': ['tnt'],
    'space': ['space'], 'tlc': ['tlc'], 'id': ['investigacao discovery'],
    'animal planet': ['animal planet'], 'paramount network': ['paramount'],
    'nick jr': ['nick jr', 'nick junior'], 'aparecida': ['tv aparecida'],
    'agro mais': ['agro mais'], 'canal gov': ['canal gov', 'tv brasil'],
    'mix tv': ['mix tv'], 'cinecanal': ['cinecanal'],
    'amc series': ['amc series', 'amc'], 'sbt news': ['sbt news'],
    'cnn espanol': ['cnn espanol'], 'com brasil': ['com brasil'],
}


def achado_pool(pool, nome):
    chave = canon(nome)
    if chave in pool:
        return pool[chave]
    for alt in ALIAS_BR.get(chave, []):
        if alt in pool:
            return pool[alt]
    # sem prefixo canal
    if chave.startswith('canal '):
        resto = chave[6:]
        if resto in pool:
            return pool[resto]
    return None


def monta(grelha, pool, desc_pool, rotulo_falta):
    resultado = {}
    for nome in grelha:
        achado = achado_pool(pool, nome)
        if achado:
            fonte, progs = achado
            progs = [dict(p) for p in progs]
            enriquece(progs, desc_pool)
        else:
            fonte, progs = None, []
        cid = id_br(nome)
        resultado[cid] = {'nome': nome, 'progs': progs, 'erros': 0,
                          'fonte': fonte}
    return resultado


def stats_de(resultado, grelha_n):
    canais = {c: v for c, v in resultado.items() if v['progs']}
    total_p = sum(len(v['progs']) for v in canais.values())
    com_desc = sum(1 for v in canais.values() for p in v['progs']
                   if p.get('desc'))
    com_cat = sum(1 for v in canais.values() for p in v['progs']
                  if p.get('cats'))
    return {'grelha': grelha_n, 'canais': len(canais), 'programas': total_p,
            'sobreposicoes': sum(conta_sobreposicoes(v['progs'])
                                 for v in canais.values()),
            'programas_com_resumo': com_desc,
            'programas_com_categoria': com_cat,
            'em_falta': [{'nome': v['nome'], 'fonte': v['fonte']}
                         for v in resultado.values() if not v['progs']],
            'fontes': {v['nome']: v['fonte'] for v in resultado.values()
                       if v['progs']},
            'exemplos': exemplos_br(canais)}


def main():
    print('A ler guias...', flush=True)
    fontes = []
    import os
    if os.path.exists(f'{GUIDES}/guide-vivo-full.xml'):
        canais_v, progs_v = ler_guia(f'{GUIDES}/guide-vivo-full.xml')
        fontes.append(('Vivo recolha completa', canais_v, progs_v))
        print('Vivo recolha completa', len(canais_v),
              sum(len(v) for v in progs_v.values()), flush=True)
    for rotulo, caminho in [('recolha iptv-org BR', f'{GUIDES}/guide-br.xml'),
                            ('mi.tv', f'{GUIDES}/guide-br-mi3.xml')]:
        try:
            canais, progs = ler_guia(caminho)
        except Exception as e: # noqa: BLE001
            print(f'FALHA GUIA {caminho}: {type(e).__name__}: {e}',
                  flush=True)
            continue
        fontes.append((rotulo, canais, progs))
        print(rotulo, len(canais), sum(len(v) for v in progs.values()),
              flush=True)
    for rotulo, url in [('epgshare BR2',
                         'https://epgshare01.online/epgshare01/'
                         'epg_ripper_BR2.xml.gz'),
                        ('epgshare BR1',
                         'https://epgshare01.online/epgshare01/'
                         'epg_ripper_BR1.xml.gz')]:
        caminho = f"{BASE}/_{rotulo.split()[-1].lower()}.xml.gz"
        try:
            open(caminho, 'wb').write(http_get(url, timeout=120))
            canais, progs = ler_guia(caminho)
        except Exception as e: # noqa: BLE001
            print(f'FALHA GUIA {rotulo}: {type(e).__name__}: {e}',
                  flush=True)
            continue
        fontes.append((rotulo, canais, progs))
        print(rotulo, len(canais), sum(len(v) for v in progs.values()),
              flush=True)
    try:
        canais_v4, progs_v4 = ler_guia(V4)
        fontes.append(('combinado BR v4', canais_v4, progs_v4))
    except Exception as e: # noqa: BLE001
        print(f'FALHA GUIA {V4}: {type(e).__name__}: {e}', flush=True)

    pool = pool_por_canon(fontes)
    desc_pool = pool_desc(fontes)
    stats = {}

    # Vivo
    print('Vivo...', flush=True)
    vivo_lista = canais_xml('vivoplay.com.br')
    vivo = {}
    falta = []
    fontes_vivo = [f for f in fontes
                   if f[0] in ('Vivo recolha completa',
                               'recolha iptv-org BR')]
    for c in vivo_lista:
        progs = []
        for _r, _c, pg in fontes_vivo:
            progs = limpa_programas(pg.get(c['xmltv_id'], []))
            if progs:
                break
        if not progs:
            achado = pool.get(canon(c['nome']))
            if achado and achado[0] in ('recolha iptv-org BR',
                                        'Vivo recolha completa'):
                progs = achado[1]
        cid = id_br(c['nome'], c['xmltv_id'])
        vivo[cid] = {'nome': c['nome'], 'progs': [dict(p) for p in progs],
                     'erros': 0, 'fonte': 'Vivo directa' if progs else None}
        if not progs:
            falta.append(c)
    if falta:
        print(f'Vivo directa para {len(falta)} em falta...', flush=True)
        directo = vivo_directo(falta)
        for c in falta:
            progs, erro = directo.get(c['site_id'], ([], 'sem resposta'))
            cid = id_br(c['nome'], c['xmltv_id'])
            if progs:
                vivo[cid]['progs'] = progs
                vivo[cid]['fonte'] = 'Vivo directa'
            vivo[cid]['erros'] = 1 if erro else 0
    for v in vivo.values():
        if v['progs']:
            enriquece(v['progs'], desc_pool)
    canais = escreve(f"{BASE}/{SEM_LOGOS['vivo']}", vivo,
                     'EPG Vivo Brasil')
    stats['vivo'] = stats_de(vivo, len(vivo_lista))
    stats['vivo']['em_falta'] = [
        {'nome': v['nome'], 'erros': v['erros']}
        for v in vivo.values() if not v['progs']]
    print(json.dumps(stats['vivo'], ensure_ascii=False)[:400], flush=True)

    # Claro
    print('Claro...', flush=True)
    ctv = canais_xml('clarotvmais.com.br')
    claro_lista = canais_xml('claro.com.br')
    claro = {}
    _fonte_br = [f for f in fontes if f[0] == 'recolha iptv-org BR']
    if _fonte_br:
        canais_guia, progs_guia = _fonte_br[0][1:]
    else:
        canais_guia, progs_guia = {}, {}
    for c in ctv:
        progs = limpa_programas(progs_guia.get(c['xmltv_id'], []))
        cid = id_br(c['nome'], c['xmltv_id'])
        claro[cid] = {'nome': c['nome'], 'progs': [dict(p) for p in progs],
                      'erros': 0,
                      'fonte': 'Claro TV+ directa' if progs else None}
    so_claro = [c for c in claro_lista
                if canon(c['nome']) not in {canon(v['nome'])
                                            for v in claro.values()}]
    falta_gk = []
    for c in so_claro:
        progs = limpa_programas(progs_guia.get(c['xmltv_id'], []))
        cid = id_br(c['nome'], c['xmltv_id'])
        claro[cid] = {'nome': c['nome'], 'progs': [dict(p) for p in progs],
                      'erros': 0,
                      'fonte': 'Claro gatekeeper' if progs else None}
        if not progs:
            falta_gk.append(c)
    if falta_gk:
        print(f'Gatekeeper para {len(falta_gk)} em falta...', flush=True)
        gk = gatekeeper_directo(falta_gk)
        for c in falta_gk:
            progs, erros = gk.get(c['site_id'], ([], 0))
            cid = id_br(c['nome'], c['xmltv_id'])
            if progs:
                claro[cid]['progs'] = progs
                claro[cid]['fonte'] = 'Claro gatekeeper'
            claro[cid]['erros'] = erros
    # canais da grelha Claro ainda sem programas: fontes datadas verificadas
    for v in claro.values():
        if not v['progs']:
            achado = achado_pool(pool, v['nome'])
            if achado:
                v['progs'] = [dict(p) for p in achado[1]]
                v['fonte'] = achado[0]
    for v in claro.values():
        if v['progs']:
            enriquece(v['progs'], desc_pool)
    canais = escreve(f"{BASE}/{SEM_LOGOS['claro']}", claro,
                     'EPG Claro Brasil')
    stats['claro'] = stats_de(claro, len(ctv) + len(so_claro))
    stats['claro']['em_falta'] = [
        {'nome': v['nome'], 'erros': v['erros'], 'fonte': v['fonte']}
        for v in claro.values() if not v['progs']]
    print(json.dumps(stats['claro'], ensure_ascii=False)[:400], flush=True)

    # Oi e Sky
    for chave, grelha, rotulo in [('oi', grelha_oi(), 'EPG Oi Brasil'),
                                  ('sky', grelha_sky(), 'EPG Sky Brasil')]:
        print(rotulo + '...', flush=True)
        resultado = monta(grelha, pool, desc_pool, chave)
        canais = escreve(f'{BASE}/{SEM_LOGOS[chave]}', resultado,
                         rotulo)
        stats[chave] = stats_de(resultado, len(grelha))
        print(json.dumps(stats[chave], ensure_ascii=False)[:400], flush=True)

    json.dump(stats, open(f'{BASE}/estatisticas-br.json', 'w',
                          encoding='utf-8'), ensure_ascii=False, indent=1)
    print('OK')


if __name__ == '__main__':
    main()
