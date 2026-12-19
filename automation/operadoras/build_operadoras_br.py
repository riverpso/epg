#!/usr/bin/env python3
"""EPG de operadoras brasileiras: Vivo completa e Claro completa.

Vivo: interface pública vivoplay (contentapi-br.cdn.telefonica.com).
Claro: clarotvmais.com.br como fonte principal e gatekeeper claro.com.br
para canais só dessa grelha. Janela: 17 a 24 de Dezembro de 2026 (oito
dias). Horas em UTC; exemplos convertidos para America/Sao_Paulo.
"""
import gzip
import json
import os
import re
import sys
import urllib.parse
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from build_operadoras import (  # noqa: E402
    BASE, START, END, DAYS, canon, limpa_programas, conta_sobreposicoes,
    http_get, escreve, exemplos)

SITES = os.environ.get('EPG_IPTV_SITES', os.path.join(os.environ.get('EPG_IPTV_DIR', ''), 'sites'))
SP = timezone(timedelta(hours=-3))

# Nomes finais publicados por operadora, com código de país.
# O slug mantém-se como identificador interno; os ficheiros
# intermédios sem logótipos mantêm o nome histórico.
SAIDA_FINAL = {
    'vivo': 'epg-vivo.br.xml.gz',
    'claro': 'epg-claro.br.xml.gz',
}
SEM_LOGOS = {slug: f'epg-{slug}-sem-logos.xml.gz' for slug in SAIDA_FINAL}


def slug_br(nome):
    import unicodedata
    s = unicodedata.normalize('NFKD', nome or '')
    s = ''.join(c for c in s if not unicodedata.combining(c))
    partes = re.findall(r'[A-Za-z0-9]+', s)
    return '.'.join(p[:1].upper() + p[1:] for p in partes) + '.br'


USADOS = {}


def id_br(nome, xmltv_id=None):
    if xmltv_id:
        base = xmltv_id.split('@')[0]
        cand = base if base.endswith('.br') else re.sub(
            r'\.[a-z]{2,3}$', '.br', base)
    else:
        cand = slug_br(nome)
    chave = canon(nome)
    if cand in USADOS and USADOS[cand] != chave:
        cand = slug_br(nome)
    USADOS[cand] = chave
    return cand


def canais_xml(site):
    raiz = ET.parse(f'{SITES}/{site}/{site}.channels.xml').getroot()
    return [{'site_id': c.get('site_id'), 'xmltv_id': c.get('xmltv_id'),
             'nome': (c.text or '').strip()} for c in raiz.findall('channel')]


# ---------------------------------------------------------------------- Vivo
VIVO_CANAIS_URL = (
    'https://contentapi-br.cdn.telefonica.com/25/default/pt-BR/contents/all'
    '?ca_deviceTypes=401&contentTypes=LCH&ca_active=true&ca_requiresPin=false'
    '&includeAttributes=ca_channelmapnumber,ca_devicetypes_qualities,'
    'ca_deviceTypes_isPlayback,ca_deviceTypes_isStartOverEnabled,'
    'ca_deviceTypes_isPvrPlayback,ca_deviceTypes_isPvrManageable,'
    'ca_deviceTypes_isCatchup,ca_channelmaps'
    '&includeRelations=ProductDependencies,Media'
    '&fields=Pid,Name,ChannelNumber,Dvr,EpgLiveChannelReferenceId,'
    'CallLetter,ProviderChannel,LXDChannel,AdvancedCDNServices,CdnBuffer,'
    'DefaultLanguageOrders,DistributorId,IsLatencyKey,images.logo,'
    'images.icon,UxReference,HasPlaylistExperience,IsHomeBlocked,'
    'IsStoverFfwdDisabled,IsStoverRwdDisabled,IsCpvrFfwdDisabled,'
    'IsCpvrRwdDisabled,IsCatchupFfwdDisabled,IsCatchupRwdDisabled,'
    'IsCowatchEnabled,IsFastChannel,MaxLiveNowGap'
    '&orderBy=contentOrder&offset=0&limit=1000')

VIVO_GRELHA = (
    'https://contentapi-br.cdn.telefonica.com/25/default/pt-BR/schedules'
    '?ca_deviceTypes=null%7C401&ca_channelmaps=779%7Cnull'
    '&fields=Pid,Title,Description,ChannelName,ChannelNumber,CallLetter,'
    'Start,End,LiveChannelPid,LiveProgramPid,EpgSerieId,SeriesPid,SeriesId,'
    'SeasonPid,SeasonNumber,EpisodeNumber,images.videoFrame,images.banner,'
    'LiveToVod,AgeRatingPid,forbiddenTechnology,IsSoDisabled'
    '&includeRelations=Genre&orderBy=START_TIME%3Aa&filteravailability=false'
    '&includeAttributes=ca_cpvrDisable,ca_descriptors,ca_blackout_target,'
    'ca_blackout_areas&starttime={ini}&endtime={fim}'
    '&livechannelpids={pid}&offset=0&limit=1000')


def recolhe_vivo():
    dados = json.loads(http_get(VIVO_CANAIS_URL, timeout=60))
    lista = dados['Content']['List']
    mapa_xml = {c['site_id'].lower(): c for c in canais_xml('vivoplay.com.br')}
    canais = []
    for c in lista:
        pid = (c.get('Pid') or '').lower()
        canais.append({'site_id': pid, 'nome': c.get('Name') or pid,
                       'xmltv_id': (mapa_xml.get(pid) or {}).get('xmltv_id')})
    ini = int((START - timedelta(days=1)).timestamp())
    fim = int(END.timestamp())

    def buscar(c):
        url = VIVO_GRELHA.format(ini=ini, fim=fim, pid=c['site_id'])
        try:
            d = json.loads(http_get(url, timeout=45))
            return c, d.get('Content') or [], None
        except Exception as e:  # noqa: BLE001
            return c, [], type(e).__name__

    resultado = {}
    with ThreadPoolExecutor(max_workers=16) as ex:
        for c, items, erro in ex.map(buscar, canais):
            progs = []
            for it in items:
                titulo = (it.get('Title') or '').strip()
                if not titulo or not it.get('Start') or not it.get('End'):
                    continue
                cats = []
                rel = it.get('Relations') or {}
                for g in (rel.get('Genre') or []):
                    nome_g = g.get('Name') or g.get('Title')
                    if nome_g:
                        cats.append(nome_g)
                ep = None
                if it.get('SeasonNumber') and it.get('EpisodeNumber'):
                    try:
                        ep = (f"{int(it['SeasonNumber']) - 1}."
                              f"{int(it['EpisodeNumber']) - 1}.")
                    except Exception:  # noqa: BLE001
                        ep = None
                progs.append({
                    'start': datetime.fromtimestamp(it['Start'], timezone.utc),
                    'stop': datetime.fromtimestamp(it['End'], timezone.utc),
                    'title': titulo,
                    'desc': (it.get('Description') or '').strip(),
                    'cats': cats, 'ep': ep})
            cid = id_br(c['nome'], c['xmltv_id'])
            resultado[cid] = {'nome': c['nome'],
                              'progs': limpa_programas(progs),
                              'erros': 1 if erro else 0,
                              'fonte': 'Vivo directa'}
    return resultado, canais


# --------------------------------------------------------------------- Claro
CLARO_HEADERS = {'accept-encoding': 'gzip, deflate, br, zstd',
                 'user-agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
                               'AppleWebKit/537.36 (KHTML, like Gecko) '
                               'Chrome/143.0.0.0 Safari/537.36'}


def recolhe_clarotvmais():
    canais = canais_xml('clarotvmais.com.br')
    tarefas = [(c, d) for c in canais for d in DAYS]

    def buscar(t):
        c, d = t
        dia_sp = d.astimezone(SP)
        ini = int(dia_sp.replace(hour=0, minute=0, second=0).timestamp())
        fim = ini + 86399
        url = ('https://www.clarotvmais.com.br/avsclient/1.2/epg/'
               f"livechannels?types=&channelIds={c['site_id']}"
               f'&startTime={ini}&endTime={fim}'
               '&location=SAO%20PAULO,AMAZONAS&channel=PCTV')
        try:
            dados = json.loads(http_get(url, CLARO_HEADERS, timeout=30))
            lcs = dados['response']['liveChannels']
            sched = lcs[0].get('schedules') or []
            if len(sched) <= 1:
                sched = []
            return c['site_id'], sched, None
        except Exception as e:  # noqa: BLE001
            return c['site_id'], [], type(e).__name__

    bruto = {c['site_id']: [] for c in canais}
    erros = {c['site_id']: 0 for c in canais}
    with ThreadPoolExecutor(max_workers=16) as ex:
        for sid, sched, erro in ex.map(buscar, tarefas):
            if erro:
                erros[sid] += 1
            bruto[sid].extend(sched)

    resultado = {}
    for c in canais:
        progs = []
        for it in bruto[c['site_id']]:
            titulo = (it.get('title') or '').strip()
            if not titulo or not it.get('startTime') or not it.get('endTime'):
                continue
            ep = None
            if it.get('seasonNumber') and it.get('episodeNumber'):
                try:
                    ep = (f"{int(it['seasonNumber']) - 1}."
                          f"{int(it['episodeNumber']) - 1}.")
                except Exception:  # noqa: BLE001
                    ep = None
            progs.append({
                'start': datetime.fromtimestamp(it['startTime'], timezone.utc),
                'stop': datetime.fromtimestamp(it['endTime'], timezone.utc),
                'title': titulo,
                'desc': (it.get('description') or '').strip(),
                'cats': [], 'ep': ep})
        cid = id_br(c['nome'], c['xmltv_id'])
        resultado[cid] = {'nome': c['nome'], 'progs': limpa_programas(progs),
                          'erros': erros[c['site_id']],
                          'fonte': 'Claro TV+ directa'}
    return resultado


GK_HEADERS = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
                            'AppleWebKit/537.36 (KHTML, like Gecko) '
                            'Chrome/143.0.0.0 Safari/537.36',
              'Accept': 'application/json, text/javascript, */*; q=0.01',
              'Referer': 'https://programacao.claro.com.br/',
              'Origin': 'https://programacao.claro.com.br'}


def recolhe_gatekeeper(excluir_canon):
    """Canais do claro.com.br fora da grelha do Claro TV+."""
    canais = [c for c in canais_xml('claro.com.br')
              if canon(c['nome']) not in excluir_canon]
    tarefas = [(c, d) for c in canais for d in DAYS]

    def buscar(t):
        c, d = t
        ini = d.strftime('%Y-%m-%dT%H:%M:%SZ')
        fim = (d + timedelta(days=1) - timedelta(minutes=1)).strftime(
            '%Y-%m-%dT%H:%M:%SZ')
        q = urllib.parse.quote(
            f"id_revel:({c['site_id']}) AND id_cidade:1", safe='():')
        fq = urllib.parse.quote(f'dh_inicio:[{ini} TO {fim}]', safe=':[]')
        url = ('https://programacao.claro.com.br/gatekeeper/exibicao/select'
               f'?q={q}&wt=json&rows=100000&start=0'
               '&sort=id_canal+asc,dh_inicio+asc'
               '&fl=dh_fim+dh_inicio+st_titulo+titulo+id_programa+id_canal'
               f'+id_cidade&fq={fq}')
        try:
            dados = json.loads(http_get(url, GK_HEADERS, timeout=30))
            return c['site_id'], dados['response']['docs'], None
        except Exception as e:  # noqa: BLE001
            return c['site_id'], [], type(e).__name__

    bruto = {c['site_id']: [] for c in canais}
    erros = {c['site_id']: 0 for c in canais}
    with ThreadPoolExecutor(max_workers=12) as ex:
        for sid, docs, erro in ex.map(buscar, tarefas):
            if erro:
                erros[sid] += 1
            bruto[sid].extend(docs)

    resultado = {}
    for c in canais:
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
            except Exception:  # noqa: BLE001
                continue
            progs.append({'start': start, 'stop': stop, 'title': titulo,
                          'desc': '', 'cats': []})
        cid = id_br(c['nome'], c['xmltv_id'])
        resultado[cid] = {'nome': c['nome'], 'progs': limpa_programas(progs),
                          'erros': erros[c['site_id']],
                          'fonte': 'Claro gatekeeper'}
    return resultado


def exemplos_br(canais, n=3):
    saida = []
    for cid in sorted(canais):
        hoje = [p for p in canais[cid]['progs']
                if START <= p['start'] < START + timedelta(days=1)]
        if hoje:
            p = hoje[len(hoje) // 2]
            saida.append({'canal': canais[cid]['nome'],
                          'hora': p['start'].astimezone(SP).strftime('%H:%M'),
                          'titulo': p['title']})
        if len(saida) >= n:
            break
    return saida


def main():
    stats = {}
    print('Vivo...', flush=True)
    vivo, lista_vivo = recolhe_vivo()
    canais = escreve(f"{BASE}/{SEM_LOGOS['vivo']}", vivo,
                     'EPG Vivo Brasil')
    stats['vivo'] = {
        'grelha': len(lista_vivo), 'canais': len(canais),
        'programas': sum(len(v['progs']) for v in canais.values()),
        'sobreposicoes': sum(conta_sobreposicoes(v['progs'])
                             for v in canais.values()),
        'em_falta': [{'nome': v['nome'], 'erros': v['erros']}
                     for v in vivo.values() if not v['progs']],
        'exemplos': exemplos_br(canais)}
    print(json.dumps(stats['vivo'], ensure_ascii=False)[:400], flush=True)

    print('Claro TV+...', flush=True)
    claro = recolhe_clarotvmais()
    print('Claro gatekeeper...', flush=True)
    excluir = {canon(v['nome']) for v in claro.values() if v['progs']}
    gk = recolhe_gatekeeper(excluir)
    for cid, v in gk.items():
        if v['progs'] and cid not in claro:
            claro[cid] = v
    grelha_claro = len(canais_xml('clarotvmais.com.br')) + len(gk)
    canais = escreve(f"{BASE}/{SEM_LOGOS['claro']}", claro,
                     'EPG Claro Brasil')
    stats['claro'] = {
        'grelha': grelha_claro, 'canais': len(canais),
        'programas': sum(len(v['progs']) for v in canais.values()),
        'sobreposicoes': sum(conta_sobreposicoes(v['progs'])
                             for v in canais.values()),
        'em_falta': [{'nome': v['nome'], 'erros': v['erros'],
                      'fonte': v['fonte']}
                     for v in claro.values() if not v['progs']],
        'exemplos': exemplos_br(canais)}
    print(json.dumps(stats['claro'], ensure_ascii=False)[:400], flush=True)

    json.dump(stats, open(f'{BASE}/estatisticas-br.json', 'w',
                          encoding='utf-8'), ensure_ascii=False, indent=1)
    print('OK')


if __name__ == '__main__':
    main()
