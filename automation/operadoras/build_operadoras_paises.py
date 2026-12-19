#!/usr/bin/env python3
"""Construtor das operadoras a cores dos outros países.

Operadoras: sky-uk (Sky UK), virgin-media (Virgin Media), movistar
(Movistar Plus+), orange-es (Orange TV ES), canal-plus (Canal+),
orange-fr (Orange FR), sky-it (Sky Italia), timvision (TIMvision),
bell (Bell), rogers (Rogers), directv (DirecTV) e xfinity (Xfinity).

Regras registadas na automação e no README:

- Cada operadora tem grelha própria datada, logótipos a cores em
  logos/<slug> e ficheiro publicado com o código do país no nome
  (mapa SAIDA abaixo: epg-sky.uk.xml.gz, epg-orange.es.xml.gz,
  epg-sky.it.xml.gz e restantes) completo
  (resumos completos sem corte, categorias e créditos onde a fonte
  os traz). Operadora sem fonte datada fica registada com razão,
  sem ficheiro inventado. Canal sem programas datados fica fora,
  com razão registada em <slug>-fontes.json.
- Nomes de exibição só com o nome do canal: sem nome de operadora
  e sem HD, SD ou UHD final. Identificadores mantidos da grelha.
  Canais regionais com a região no nome. Canais +1/+24 com o sufixo
  no nome. Nomes duplicados resolvidos pela grelha (Sky Sport
  251-259).
- Programas: zero canais sem programas no ficheiro final, zero
  sobreposições, zero duração zero (stop inválido reparado com
  stop = início + 30min só em erro isolado; programas de
  substituição com mais de 48h cortados no fim da janela). Janela
  de 8 dias a partir do dia da execução. Dia sem fonte datada
  registado com a mensagem exacta da fonte.
- Fontes e recusas registadas por operadora com mensagens exactas
  (canalplus.com 401/timeout/403 Akamai, chaines-tv.orange.fr
  socket hang up/451, guidatv.sky.it túnel 403), máximo 3
  tentativas por lote, guia anterior reposta em falha (a reposição
  faz-se em final/recolher_fresco.sh e, em falha total da etapa,
  o ficheiro publicado anterior fica, pela regra do run_daily.py).

Fontes de programas por operadora:
- Recolha fresca do sítio da operadora onde acessível: sky.com
  (sky-uk), virgintvgo.virginmedia.com (virgin-media),
  movistarplus.es (movistar), orangetv.orange.es (orange-es),
  canalplus.com com até 3 tentativas por lote (canal-plus) e
  directv.com (directv). As recolhas correm em
  final/recolher_fresco.sh e deixam guias guide-op-<slug>.xml.
- Onde o sítio recusa (chaines-tv.orange.fr 451/socket hang up,
  guidatv.sky.it túnel 403, canalplus.com 401/403 Akamai
  intermitente), programas datados dos mesmos canais a partir da
  versão completa reconstruída dessa execução (pool, variável
  EPG_BASE_POOL), com a fonte registada por canal.
- Bell, Rogers e Xfinity cortados do pool reconstruído com
  mapeamento por nome, como a DIGI e o Brasil.
- TIMvision pela lista de canais registada (Wikipédia
  italiana/TIM, em grelhas-paises/mapa-paises.json) com programas
  do pool.
- Locale das fontes (correcção de 19 de Dezembro de 2026): a
  fonte de programas de cada canal é a do país da operadora com
  resumo. Perante fonte de país errado (sufixo de país diferente
  do país do ficheiro com grelha localizada de outro país, como
  CNN.International.br, TGCOM24.fr e Discovery.br na TIMvision),
  o mapeamento passa para a fonte do país com resumo e
  identificador no espaço do país (LOCALE_REMAP). Perante canal
  localizado sem fonte do país com resumo no pool, a fonte de
  país errado sai e o canal fica registado como ausência de
  fonte do país no relatório (LOCALE_SEM_FONTE, campo
  ausencias_fonte_pais), sem texto inventado. Canais
  genuinamente estrangeiros e feeds internacionais idênticos
  mantêm a fonte do canal (avisos_locale regista os sufixos
  estrangeiros restantes para revisão). Nas operadoras de
  grelha com recolha fresca do sítio da operadora, programas do
  pool com sufixo de país estrangeiro não entram perante
  recolha fresca presente.

Saída intermédia interna: EPG_OP_WORK/epg-<slug>-sem-logos.xml.gz
(nome intermédio mantido) e EPG_OP_WORK/<slug>-fontes.json. Os
logótipos entram depois, no resolvedor e em pacotes_logos.py; o
ficheiro publicado de cada operadora é SAIDA[<slug>], com o slug
interno mantido como identificador em grelhas, pastas de logótipos
e ficheiros intermédios.

Uso: build_operadoras_paises.py <slug> | --todos
"""
import copy
import glob
import gzip
import json
import os
import re
import sys
import unicodedata
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
OPW = os.environ.get("EPG_OP_WORK", SCRIPT_DIR)
GUIDES = os.environ.get("EPG_IPTV_GUIDES", os.path.join(OPW, "guides"))
POOL_PATH = os.environ.get("EPG_BASE_POOL", "")
GRELHAS = os.environ.get("EPG_GRELHAS_PAISES",
                         os.path.join(SCRIPT_DIR, "grelhas-paises"))
REC_DIR = os.environ.get("EPG_REC_DIR", "")

SLUGS_GRELHA = ("sky-uk", "virgin-media", "movistar", "orange-es",
                "directv")
SLUGS_MAPA = ("canal-plus", "orange-fr", "sky-it", "timvision")
SLUGS_CAUS = ("bell", "rogers", "xfinity")
SLUGS = SLUGS_GRELHA + SLUGS_MAPA + SLUGS_CAUS

# Nome do ficheiro publicado por slug interno. O slug fica como
# identificador interno (grelhas, logos/<slug>, intermédios
# epg-<slug>-sem-logos.xml.gz e <slug>-fontes.json); só o nome de
# saída publicado leva o código do país.
SAIDA = {
    "sky-uk": "epg-sky.uk.xml.gz",
    "virgin-media": "epg-virgin-media.uk.xml.gz",
    "movistar": "epg-movistar.es.xml.gz",
    "orange-es": "epg-orange.es.xml.gz",
    "canal-plus": "epg-canal-plus.fr.xml.gz",
    "orange-fr": "epg-orange.fr.xml.gz",
    "sky-it": "epg-sky.it.xml.gz",
    "timvision": "epg-timvision.it.xml.gz",
    "bell": "epg-bell.ca.xml.gz",
    "rogers": "epg-rogers.ca.xml.gz",
    "directv": "epg-directv.us.xml.gz",
    "xfinity": "epg-xfinity.us.xml.gz",
}

LANG = {"sky-uk": "en", "virgin-media": "en", "movistar": "es",
        "orange-es": "es", "canal-plus": "fr", "orange-fr": "fr",
        "sky-it": "it", "timvision": "it", "bell": "en",
        "rogers": "en", "directv": "en", "xfinity": "en"}

# País do ficheiro publicado por slug (espaço de identificadores
# da fonte de programas).
PAIS = {"sky-uk": "uk", "virgin-media": "uk", "movistar": "es",
        "orange-es": "es", "canal-plus": "fr", "orange-fr": "fr",
        "sky-it": "it", "timvision": "it", "bell": "ca",
        "rogers": "ca", "directv": "us", "xfinity": "us"}

# Correcção de locale de 19 de Dezembro de 2026, com prova por
# canal no pool publicado dessa data (programas/resumos e língua
# dos títulos e resumos). LOCALE_REMAP: (slug, pool_id antigo) ->
# pool_id do país da operadora com resumo (em Bell/Rogers o
# identificador de saída acompanha o pool_id, como em
# ca-us.json; na TIMvision o xmltv_id acompanha quando igual ao
# pool_id antigo). LOCALE_SEM_FONTE: (slug, pool_id antigo) ->
# fonte removida; canal localizado sem fonte do país com resumo
# no pool fica registado como ausência de fonte do país.
# LOCALE_SEM_FONTE_NOMES: (slug, nome da grelha) -> fonte
# removida, para Bell/Rogers, onde a ausência se regista por
# nome em ca-us.json (chave fora do mapa).
LOCALE_REMAP = {
    ("timvision", "Discovery.br"): "Discovery.Channel.it",
    ("timvision", "TGCOM24.fr"): "TGCom.it",
    ("timvision", "CNN.International.br"): "CNN.Intl..it",
    ("sky-it", "TGCOM24.fr"): "TGCom.it",
    ("canal-plus", "CNBC.pt"): "CNBC.Europe.fr",
    ("canal-plus", "Bloomberg.uk"): "Bloomberg.PAN-European.fr",
    ("orange-fr", "CNBC.pt"): "CNBC.Europe.fr",
    ("orange-fr", "Bloomberg.TV.us"): "Bloomberg.PAN-European.fr",
    ("orange-fr", "DW.br"): "DW-TV.fr",
    ("orange-fr", "E.br"): "E!.Entertainment.fr",
    ("orange-fr", "Mediaset.Italia.us"):
        "Mediaset.Italia.-.Europa.e.Africa.it",
    ("orange-fr", "TV.Correio.br"): "CMTV.HD.pt",
    ("bell", "Disney.Channel.us"): "Disney.Channel.Canada.ca2",
    ("bell", "KCPQ131.us"): "KCPQ-DT.ca2",
    ("rogers", "Disney.Channel.us"): "Disney.Channel.Canada.ca2",
    ("rogers", "HBO.2.br"): "HBO.Canada.West.ca2",
    ("rogers", "TGCOM24.fr"): "TGCom.it",
    ("rogers", "Rai.News.24.us"): "Rai.News.24..508.it",
    ("rogers", "Rai.Premium.us"): "Rai.Premium..5025.it",
    ("rogers", "FailArmy.us"): "62bdb5500c21270007218ce1.ca",
    ("rogers", "KCPQ131.us"): "KCPQ-DT.ca2",
    ("rogers", "ATN.Cricket.Plus.us"): "Willow.us",
}
LOCALE_SEM_FONTE = {
    ("timvision", "Discovery.Turbo.br"): "Discovery.Turbo.br",
    ("sky-it", "Discovery.Turbo.br"): "Discovery.Turbo.br",
    ("sky-it", "DAZN.3.es"): "DAZN.3.es",
    ("sky-it", "DAZN.4.es"): "DAZN.4.es",
    ("canal-plus", "Eurosport.1.es"): "Eurosport.1.es",
    ("canal-plus", "Eurosport.2.es"): "Eurosport.2.es",
    ("canal-plus", "BET.us"): "BET.us",
    ("canal-plus", "Paramount.Network.us"): "Paramount.Network.us",
    ("orange-fr", "Disney.Channel.br"): "Disney.Channel.br",
    ("orange-fr", "EuroChannel.pt"): "EuroChannel.pt",
    ("orange-fr", "Food.Network.us"): "Food.Network.us",
    ("orange-fr", "Nat.Geo.uk"): "Nat.Geo.uk",
    ("orange-fr", "Paramount.Network.us"): "Paramount.Network.us",
    ("orange-fr", "Stingray.Classica.es"): "Stingray.Classica.es",
    ("orange-fr", "Travel.Channel.us"): "Travel.Channel.us",
    ("orange-fr", "TVT.br"): "TVT.br",
    ("orange-fr", "BET.us"): "BET.us",
}
LOCALE_SEM_FONTE_NOMES = {
    ("bell", "Discovery Science"): "Discovery.Science.uk",
    ("bell", "Animal Planet"): "Animal.Planet.us",
    ("bell", "OWN Canada"): "OWN.us",
    ("bell", "Nickelodeon"): "Nickelodeon.us",
    ("bell", "MTV"): "MTV.us",
    ("bell", "BET"): "BET.us",
    ("bell", "Cooking Channel Canada"): "Cooking.Channel.us",
    ("bell", "The Paramount Network"): "Paramount.Network.us",
    ("bell", "CCTV-9 Documentary"): "CGTN.pt",
    ("bell", "Discovery Velocity"): "MotorTrend.us",
    ("bell", "Disney Junior English"): "Disney.Junior.us",
    ("bell", "Disney XD"): "Disney.XD.us",
    ("bell", "IFC"): "IFC.us",
    ("bell", "Sundance"): "Sundance.TV.us",
    ("bell", "Fashion Television Channel"): "Fashion.TV.fr",
    ("bell", "CCTV-Français"): "CGTN-Français.fr",
    ("rogers", "AXS TV Canada"): "AXS.TV.us",
    ("rogers", "Nickelodeon"): "Nickelodeon.us",
    ("rogers", "OWN"): "OWN.us",
    ("rogers", "FilmRise Classic TV Canada"): "FilmRise.us",
    ("rogers", "Zee Cinema Canada"): "Zee.Cinema.uk",
    ("rogers", "Action"): "Action.fr",
    ("rogers", "Al Arabiya"): "AL.ARABIYA.fr",
    ("rogers", "Beijing TV"): "Beijing.TV.fr",
    ("rogers", "CCTV Entertainment"): "CCTV.YuLe.fr",
    ("rogers", "CMC TV"): "CMC.fr",
    ("rogers", "DMC"): "DMC.fr",
    ("rogers", "DMC Drama"): "DMC.Drama.fr",
    ("rogers", "Dragon TV"): "Dragon.TV.fr",
    ("rogers", "Hunan TV"): "Hunan.TV.fr",
    ("rogers", "LBC International"): "LBC.Sat.fr",
    ("rogers", "Rotana Cinema"): "Rotana.Cinema.fr",
    ("rogers", "Rotana Classic"): "Rotana.Classic.fr",
    ("rogers", "Rotana Kids"): "Rotana.Kids.fr",
    ("rogers", "ON TV"): "ON.TV.fr",
    ("rogers", "ART Aflam 2"): "ART.AFLAM.2.fr",
    ("rogers", "i24 News"): "i24.news.fr",
}


# Fonte removida por nome, para entradas de mapa-paises.json já
# marcadas via sem-fonte-pais (recon_id null no ficheiro).
FONTE_REMOVIDA_POR_NOME = {
    ("timvision", "Discovery Turbo"): "Discovery.Turbo.br",
    ("sky-it", "Discovery Turbo"): "Discovery.Turbo.br",
    ("sky-it", "DAZN3"): "DAZN.3.es",
    ("sky-it", "DAZN4"): "DAZN.4.es",
    ("canal-plus", "EUROSPORT 1"): "Eurosport.1.es",
    ("canal-plus", "EUROSPORT 2"): "Eurosport.2.es",
    ("canal-plus", "BET"): "BET.us",
    ("canal-plus", "PARAMOUNT NETWORK"): "Paramount.Network.us",
    ("orange-fr", "DISNEY CHANNEL"): "Disney.Channel.br",
    ("orange-fr", "EUROCHANNEL"): "EuroChannel.pt",
    ("orange-fr", "FOOD NETWORK"): "Food.Network.us",
    ("orange-fr", "NATIONAL GEOGRAPHIC"): "Nat.Geo.uk",
    ("orange-fr", "PARAMOUNT NETWORK"): "Paramount.Network.us",
    ("orange-fr", "STINGRAY CLASSICA"): "Stingray.Classica.es",
    ("orange-fr", "TRAVEL CHANNEL"): "Travel.Channel.us",
    ("orange-fr", "TVT"): "TVT.br",
    ("orange-fr", "BET"): "BET.us",
}


def suf_pais(cid):
    """Sufixo de país de um identificador do pool ou da grelha:
    último token de país da base (ca2/us2 contam como ca/us;
    sub-sufixos de operadora como .digi.pt contam como pt)."""
    base = (cid or "").split("@")[0]
    m = re.search(r"\.(ca2|us2)$", base)
    if m:
        return m.group(1)[:2]
    m = re.search(r"\.([a-z]{2})$", base)
    return m.group(1) if m else ""


def aplicar_locale(slug, entradas):
    """Aplica LOCALE_REMAP e LOCALE_SEM_FONTE às entradas e
    devolve (ausencias, avisos). Ausência: canal localizado sem
    fonte do país com resumo; pool_id sai e a razão fica
    registada. Aviso: pool_id com sufixo estrangeiro fora das
    tabelas (canal genuinamente estrangeiro ou feed
    internacional idêntico, mantido para revisão)."""
    ausencias = []
    avisos = []
    pais = PAIS.get(slug, "")
    for e in entradas:
        pid = e.get("pool_id")
        chave_nome = (slug, e.get("nome"))
        if chave_nome in LOCALE_SEM_FONTE_NOMES and \
                (not pid or pid == LOCALE_SEM_FONTE_NOMES[chave_nome]):
            e["pool_id"] = None
            e["via"] = "sem-fonte-pais"
            e["fonte_removida"] = LOCALE_SEM_FONTE_NOMES[chave_nome]
            ausencias.append({"canal": e["nome"], "id": e.get("id", ""),
                              "fonte_removida": e["fonte_removida"]})
            continue
        if pid and (slug, pid) in LOCALE_SEM_FONTE:
            e["pool_id"] = None
            e["via"] = "sem-fonte-pais"
            e["fonte_removida"] = LOCALE_SEM_FONTE[(slug, pid)]
            ausencias.append({"canal": e["nome"], "id": e.get("id", ""),
                              "fonte_removida": e["fonte_removida"]})
            continue
        if e.get("via") == "sem-fonte-pais":
            if not e.get("fonte_removida"):
                e["fonte_removida"] = FONTE_REMOVIDA_POR_NOME.get(
                    chave_nome, "")
            ausencias.append({"canal": e["nome"], "id": e.get("id", ""),
                              "fonte_removida": e["fonte_removida"]})
            continue
        if pid and (slug, pid) in LOCALE_REMAP:
            novo = LOCALE_REMAP[(slug, pid)]
            if slug in SLUGS_CAUS or \
                    (slug == "timvision" and e.get("id") == pid):
                e["id"] = novo
            e["pool_id"] = novo
            pid = novo
        if pid and pais and suf_pais(pid) not in ("", pais):
            avisos.append({"canal": e["nome"], "id": e.get("id", ""),
                           "pool_id": pid})
    return ausencias, avisos

# Guias frescas por operadora (nomes em EPG_IPTV_GUIDES). A recolha
# da DirecTV já corre como guide-us-directv-com.xml.
GUIAS_EXTRA = {"directv": ["guide-us-directv-com.xml"],
               "sky-uk": ["guide-uk-sky.xml"]}

RECUSAS = {
    "canal-plus": (
        "canalplus.com: autenticação intermitente nesta rede; "
        "mensagens lidas: \"Request failed with status code 401\", "
        "\"timeout of 45000ms exceeded\" e HTTP 403 com corpo "
        "\"Unexpected Request\" (Akamai). Máximo 3 tentativas por "
        "lote; canais e dias sem recolha levam programas do pool."),
    "orange-fr": (
        "chaines-tv.orange.fr: recolha recusada; mensagens lidas: "
        "\"ERR: socket hang up\", \"timeout of 30000ms exceeded\" e "
        "HTTP 451 (resposta vazia) do rp-ott-mediation-tv.woopic.com. "
        "Programas datados dos mesmos canais a partir do pool."),
    "sky-it": (
        "guidatv.sky.it: recolha recusada; mensagem lida: \"ERR: "
        "Failed to establish tunnel to apid.sky.it:443 via "
        "http://hatch-egress-proxy:3128/: HTTP/1.1 403 Forbidden\"; "
        "por curl directo, \"curl: (56) CONNECT tunnel failed, "
        "response 403\". Programas datados dos mesmos canais a "
        "partir do pool. Canais +1 sem programas próprios no pool "
        "recebem os programas do canal base deslocados +1h, "
        "registado por canal."),
}


def janela():
    ini = os.environ.get("EPG_WINDOW_START") or \
        datetime.now(timezone.utc).date().isoformat()
    start = datetime.fromisoformat(ini).replace(tzinfo=timezone.utc)
    return start, start + timedelta(days=8)


START, END = janela()


def parse_dt(s):
    m = re.match(r"(\d{14})\s*([+-]\d{4})?", s or "")
    if not m:
        return None
    dt = datetime.strptime(m.group(1), "%Y%m%d%H%M%S").replace(
        tzinfo=timezone.utc)
    if m.group(2):
        sinal = 1 if m.group(2)[0] == "+" else -1
        off = timedelta(hours=int(m.group(2)[1:3]),
                        minutes=int(m.group(2)[3:5])) * sinal
        dt = dt - off
    return dt


def fmt_dt(dt):
    return dt.astimezone(timezone.utc).strftime("%Y%m%d%H%M%S +0000")


def sem_sufixo_qualidade(nome):
    """Nome de exibição sem HD, SD ou UHD final e sem
    atribuição de empresa com by no fim do nome."""
    n = re.sub(r"(?i)\s+by\s+[A-ZÀ-Þ][^|]*$", "", nome or "")
    for _marca in ("France Télévisions", "National Geographic",
                   "Warner Bros", "NBCUniversal", "NBC Universal",
                   "ViacomCBS", "Viacom", "Paramount", "Disney",
                   "Warner", "Sony", "Fox", "BBC", "Sky", "Canal+",
                   "Discovery", "Euronews", "Mediaset",
                   "Atresmedia", "Televisa", "Univision",
                   "Telemundo", "Azteca", "Caracol", "RCN",
                   "Globo", "Record", "SBT", "Band", "Movistar",
                   "Orange", "Vodafone", "Bell", "Rogers",
                   "Xfinity", "DirecTV", "Virgin", "TIMvision",
                   "TIM", "Claro", "Vivo", "Oi", "M6", "TF1",
                   "RTL", "RAI", "AMC", "A&E"):
        _m = re.search(r"(?i)\s+" + re.escape(_marca) + r"\s*$", n)
        if _m and n[:_m.start()].strip():
            n = n[:_m.start()].strip()
            break
    n = re.sub(r"\s+(HD|SD|UHD|4K|FHD)\s*$", "", n,
               flags=re.I).strip()
    _toks = n.split()
    if len(_toks) >= 2 and _toks[-1].lower() == _toks[0].lower():
        n = " ".join(_toks[:-1])
    return n or (nome or "").strip()


def riqueza(el):
    d = el.findtext("desc") or ""
    return (len(d) + 500 * (1 if el.find("credits") is not None
                            and len(el.find("credits")) else 0)
            + 100 * len(el.findall("category"))
            + 200 * (1 if el.find("episode-num") is not None else 0)
            + 50 * (1 if el.findtext("sub-title") else 0))


def limpar(progs):
    """Aplica as regras de programas. Devolve (lista, registo).

    Lista: [(inicio, fim, elemento)] ordenada, sem sobreposições,
    sem duração zero, dentro da janela de 8 dias. Stop inválido
    reparado com stop = início + 30min só em erro isolado (sem
    outro programa do canal a começar dentro dos 30min seguintes).
    Programa com mais de 48h cortado no fim da janela.
    """
    reg = {"reparacoes_stop": 0, "removidos_sobreposicao": 0,
           "removidos_duplicados": 0, "removidos_invalidos": 0,
           "cortados_48h": 0}
    itens = []
    for p in progs:
        st, sp = parse_dt(p.get("start")), parse_dt(p.get("stop"))
        titulo = (p.findtext("title") or "").strip()
        if st is None or not titulo:
            reg["removidos_invalidos"] += 1
            continue
        if sp is None or sp <= st:
            itens.append((st, None, p))
        else:
            itens.append((st, sp, p))
    inicios = sorted(st for st, _sp, _p in itens)
    validos = []
    for st, sp, p in itens:
        if sp is None:
            seguinte = min((s for s in inicios if s > st), default=None)
            reparado = st + timedelta(minutes=30)
            if seguinte is None or reparado <= seguinte:
                sp = reparado
                reg["reparacoes_stop"] += 1
            else:
                reg["removidos_invalidos"] += 1
                continue
        if sp <= START or st >= END:
            continue
        if sp - st > timedelta(hours=48):
            sp = END
            reg["cortados_48h"] += 1
        validos.append((st, sp, p))
    vistos = {}
    for st, sp, p in validos:
        chave = (st, sp, (p.findtext("title") or "").strip())
        if chave in vistos:
            reg["removidos_duplicados"] += 1
            if riqueza(p) > riqueza(vistos[chave][2]):
                vistos[chave] = (st, sp, p)
        else:
            vistos[chave] = (st, sp, p)
    ordenados = sorted(vistos.values(), key=lambda x: (x[0], x[1]))
    saida = []
    for st, sp, p in ordenados:
        if saida and st < saida[-1][1]:
            reg["removidos_sobreposicao"] += 1
            if riqueza(p) > riqueza(saida[-1][2]):
                saida[-1] = (st, sp, p)
            continue
        saida.append((st, sp, p))
    return saida, reg


def carregar_pool(cids_necessarios):
    """Programas e nomes do pool completo reconstruído da execução,
    só para os canais pedidos."""
    progs = defaultdict(list)
    nomes = {}
    if not POOL_PATH or not os.path.exists(POOL_PATH):
        return progs, nomes
    with gzip.open(POOL_PATH, "rb") as f:
        for _ev, el in ET.iterparse(f, events=("end",)):
            if el.tag == "channel":
                if el.get("id") in cids_necessarios:
                    nomes[el.get("id")] = el.findtext("display-name") \
                        or el.get("id")
                el.clear()
            elif el.tag == "programme":
                if el.get("channel") in cids_necessarios:
                    progs[el.get("channel")].append(copy.deepcopy(el))
                el.clear()
    return progs, nomes


def carregar_guias(slug):
    """Programas das guias frescas da operadora: cid -> [elementos]."""
    progs = defaultdict(list)
    ficheiros = sorted(glob.glob(os.path.join(
        GUIDES, f"guide-op-{slug}*.xml")))
    for extra in GUIAS_EXTRA.get(slug, []):
        p = os.path.join(GUIDES, extra)
        if os.path.exists(p):
            ficheiros.append(p)
    usados = []
    for path in ficheiros:
        if not os.path.getsize(path):
            continue
        try:
            raiz = ET.parse(path).getroot()
        except ET.ParseError:
            continue
        usados.append(os.path.basename(path))
        for p in raiz.findall("programme"):
            progs[p.get("channel")].append(p)
    return progs, usados


def recusas_da_execucao(slug):
    """Mensagens exactas das recolhas desta execução, de
    recolhas.json, para as guias da operadora."""
    if not REC_DIR:
        return []
    p = os.path.join(REC_DIR, "recolhas.json")
    if not os.path.exists(p):
        return []
    try:
        dados = json.load(open(p, encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return []
    saida = []
    for r in dados.get("recolhas", []):
        if slug in (r.get("guia") or "") and r.get("estado") != "ok":
            saida.append({"guia": r.get("guia"),
                          "estado": r.get("estado"),
                          "mensagem": r.get("mensagem", "")})
    return saida


def ler_grelha_xml(slug):
    path = os.path.join(GRELHAS, f"{slug}.channels.xml")
    raiz = ET.parse(path).getroot()
    canais = {}
    ordem = []
    for c in raiz.findall("channel"):
        cid = c.get("xmltv_id") or c.get("site_id") or ""
        if not cid:
            continue
        if cid not in canais:
            canais[cid] = {"id": cid,
                           "nome": (c.text or "").strip(),
                           "lang": c.get("lang") or LANG[slug],
                           "site_ids": []}
            ordem.append(cid)
        canais[cid]["site_ids"].append(c.get("site_id") or "")
    return canais, ordem


def resolver_nomes_duplicados(canais_finais):
    """Nomes de exibição duplicados resolvidos pela grelha: fica o
    nome da grelha; persistindo o duplicado, junta-se o token
    distintivo do identificador (número do canal, como Sky Sport
    251-259). Devolve o registo das resoluções."""
    registo = []
    por_nome = defaultdict(list)
    for c in canais_finais:
        por_nome[c["nome"].lower()].append(c)
    for _chave, grupo in por_nome.items():
        if len(grupo) < 2:
            continue
        for c in grupo:
            if c.get("nome_grelha") and \
                    c["nome_grelha"].lower() != c["nome"].lower():
                c["nome"] = sem_sufixo_qualidade(c["nome_grelha"])
        por_nome2 = defaultdict(list)
        for c in grupo:
            por_nome2[c["nome"].lower()].append(c)
        for _k, g2 in por_nome2.items():
            if len(g2) < 2:
                continue
            for c in g2:
                m = re.search(r"(\d{2,4})\s*$",
                              re.sub(r"\.[a-z]{2,3}$", "", c["id"]))
                token = m.group(1) if m else \
                    re.sub(r"[^A-Za-z0-9]+", " ", c["id"]).strip()
                # token distintivo sem palavras de qualidade:
                # nome de exibição sem HD, SD ou UHD final
                token = " ".join(
                    t for t in token.split()
                    if t.upper() not in ("HD", "SD", "UHD", "4K",
                                         "FHD"))
                novo = sem_sufixo_qualidade(
                    f"{c['nome']} {token}".strip())
                registo.append({"id": c["id"], "de": c["nome"],
                                "para": novo})
                c["nome"] = novo
    return registo


def nome_exibicao(nome_grelha, cid):
    nome = sem_sufixo_qualidade(nome_grelha)
    # canais +1/+24 com o sufixo no nome
    if re.search(r"(@Plus1|\+1)\b", cid) and "+1" not in nome:
        nome = f"{nome} +1"
    if "+24" in cid and "+24" not in nome:
        nome = f"{nome} +24"
    return nome


def construir(slug):
    if slug in SLUGS_GRELHA:
        canais, ordem = ler_grelha_xml(slug)
        entradas = [{"id": canais[c]["id"],
                     "nome": canais[c]["nome"],
                     "nome_grelha": canais[c]["nome"],
                     "lang": canais[c]["lang"],
                     "pool_id": canais[c]["id"]} for c in ordem]
    elif slug in SLUGS_MAPA:
        mapa = json.load(open(os.path.join(GRELHAS, "mapa-paises.json"),
                              encoding="utf-8"))
        entradas = []
        for e in mapa.get(slug, []):
            entradas.append({"id": e.get("xmltv_id") or "",
                             "nome": e.get("nome") or "",
                             "nome_grelha": e.get("nome") or "",
                             "lang": e.get("lang") or LANG[slug],
                             "pool_id": e.get("recon_id"),
                             "via": e.get("via") or ""})
    else:
        caus = json.load(open(os.path.join(GRELHAS, "ca-us.json"),
                              encoding="utf-8"))
        dados = caus[slug]
        entradas = []
        vistos = set()
        for nome in dados["grelha"]:
            cid = dados["mapa"].get(nome)
            if not cid:
                via = "sem-correspondencia"
                fonte_removida = ""
                if (slug, nome) in LOCALE_SEM_FONTE_NOMES:
                    via = "sem-fonte-pais"
                    fonte_removida = \
                        LOCALE_SEM_FONTE_NOMES[(slug, nome)]
                entradas.append({"id": "", "nome": nome,
                                 "nome_grelha": nome,
                                 "lang": LANG[slug], "pool_id": None,
                                 "via": via,
                                 "fonte_removida": fonte_removida})
                continue
            if cid in vistos:
                continue
            vistos.add(cid)
            entradas.append({"id": cid, "nome": nome,
                             "nome_grelha": nome, "lang": LANG[slug],
                             "pool_id": cid})

    ausencias_locale, avisos_locale = aplicar_locale(slug, entradas)

    cids_pool = {e["pool_id"] for e in entradas if e.get("pool_id")}
    pool_progs, pool_nomes = carregar_pool(cids_pool)
    guias_progs, guias_usadas = carregar_guias(slug)

    canais_finais = []
    progs_finais = {}
    fora = []
    fonte_por_canal = {}
    registo_limpeza = Counter()

    # base para canais +1 sem programas próprios (sky-it)
    base_pool = {}
    for e in entradas:
        if e.get("pool_id") and pool_progs.get(e["pool_id"]):
            base_pool[e["id"].split("@")[0]] = pool_progs[e["pool_id"]]

    for e in entradas:
        cid = e["id"]
        if not cid:
            if e.get("via") == "sem-fonte-pais":
                fora.append({"canal": e["nome"], "id": "",
                             "razao": "sem fonte do país da "
                                      "operadora com resumo no pool "
                                      "reconstruído; fonte de país "
                                      "errado removida "
                                      f"({e.get('fonte_removida', '')})"})
            else:
                fora.append({"canal": e["nome"], "id": "",
                             "razao": "sem xmltv_id nem correspondência "
                                      "na grelha registada"})
            continue
        if e.get("via") == "duplicado-xmltv-id":
            fora.append({"canal": e["nome"], "id": cid,
                         "razao": "xmltv_id duplicado na grelha "
                                  "(mesmo canal listado duas vezes)"})
            continue
        frescos = list(guias_progs.get(cid, []))
        do_pool = list(pool_progs.get(e["pool_id"], [])) \
            if e.get("pool_id") else []
        if slug in SLUGS_GRELHA and frescos and do_pool and \
                suf_pais(e.get("pool_id")) not in ("", PAIS[slug]):
            # recolha do sítio da operadora presente: programas do
            # pool com sufixo de país estrangeiro não entram
            do_pool = []
        if slug == "canal-plus" or slug in SLUGS_GRELHA:
            # pool traz resumos/categorias/créditos completos; a
            # recolha fresca preenche canais e dias sem pool
            intervalos = []
            for p in do_pool:
                st, sp = parse_dt(p.get("start")), parse_dt(p.get("stop"))
                if st and sp:
                    intervalos.append((st, sp))
            extra = []
            for p in frescos:
                st, sp = parse_dt(p.get("start")), parse_dt(p.get("stop"))
                if st is None or sp is None:
                    continue
                if any(st < f and sp > i for i, f in intervalos):
                    continue
                extra.append(p)
            progs = do_pool + extra
            fonte = ("pool+recolha-fresca" if do_pool and extra else
                     "recolha-fresca" if extra else
                     "pool" if do_pool else "")
        else:
            progs = do_pool if do_pool else frescos
            fonte = "pool" if do_pool else \
                ("recolha-fresca" if frescos else "")
        if not progs and cid.endswith("@Plus1"):
            base = cid.split("@")[0]
            if base in base_pool:
                for p in base_pool[base]:
                    q = copy.deepcopy(p)
                    q.set("start", fmt_dt(parse_dt(p.get("start"))
                                          + timedelta(hours=1)))
                    q.set("stop", fmt_dt(parse_dt(p.get("stop"))
                                         + timedelta(hours=1)))
                    progs.append(q)
                fonte = "pool-deslocado-+1h"
        limpos, reg = limpar(progs)
        registo_limpeza.update(reg)
        if not limpos:
            razao = ("sem programas datados na recolha fresca nem "
                     "no pool reconstruído na janela de 8 dias")
            if e.get("via") == "sem-fonte-pais":
                razao = ("sem fonte do país da operadora com resumo "
                         "no pool reconstruído; fonte de país errado "
                         f"removida ({e.get('fonte_removida', '')}) "
                         "e " + razao)
            elif not e.get("pool_id"):
                razao = ("sem correspondência no pool reconstruído "
                         "e " + razao)
            fora.append({"canal": e["nome"], "id": cid,
                         "razao": razao})
            continue
        nome_pool = pool_nomes.get(e.get("pool_id") or "") or e["nome"]
        if re.search(r"\d", e["nome"]) and \
                not re.search(r"\d", nome_pool):
            # nome do pool sem o número do canal (TGCom por
            # TGcom24): fica o nome da grelha
            nome_pool = e["nome"]
        nome = nome_exibicao(nome_pool, cid) \
            if slug != "timvision" else nome_exibicao(e["nome"], cid)
        canais_finais.append({"id": cid, "nome": nome,
                              "nome_grelha": e["nome_grelha"],
                              "lang": e["lang"]})
        progs_finais[cid] = limpos
        fonte_por_canal[cid] = fonte

    duplicados = resolver_nomes_duplicados(canais_finais)

    stats = Counter()
    for c in canais_finais:
        for _st, _sp, p in progs_finais[c["id"]]:
            stats["programas"] += 1
            if (p.findtext("desc") or "").strip():
                stats["com_resumo"] += 1
            if p.find("category") is not None:
                stats["com_categoria"] += 1
            cr = p.find("credits")
            if cr is not None and len(cr):
                stats["com_creditos"] += 1

    fontes = {
        "operadora": slug,
        "ficheiro_saida": SAIDA[slug],
        "janela": {"inicio": START.date().isoformat(), "dias": 8},
        "canais_grelha": len(entradas),
        "canais_com_programas": len(canais_finais),
        "programas": stats["programas"],
        "com_resumo": stats["com_resumo"],
        "com_categoria": stats["com_categoria"],
        "com_creditos": stats["com_creditos"],
        "guias_frescas_usadas": guias_usadas,
        "ausencias_fonte_pais": ausencias_locale,
        "avisos_locale": avisos_locale,
        "fonte_por_canal": fonte_por_canal,
        "fontes_contadas": dict(Counter(fonte_por_canal.values())),
        "canais_fora": fora,
        "limpeza": dict(registo_limpeza),
        "nomes_duplicados_resolvidos": duplicados,
        "recusa_registada": RECUSAS.get(slug, ""),
        "recusas_da_execucao": recusas_da_execucao(slug),
    }
    with open(os.path.join(OPW, f"{slug}-fontes.json"), "w",
              encoding="utf-8") as f:
        json.dump(fontes, f, ensure_ascii=False, indent=1)

    if not canais_finais:
        print(f"{slug}: sem canais com programas datados; etapa "
              f"falha e o ficheiro publicado anterior fica",
              flush=True)
        return False

    tv = ET.Element("tv", {"generator-info-name":
                           SAIDA[slug][:-len(".xml.gz")],
                           "generator-info-url":
                           "https://github.com/riverpso/epg"})
    for c in canais_finais:
        ch = ET.SubElement(tv, "channel", {"id": c["id"]})
        dn = ET.SubElement(ch, "display-name", {"lang": c["lang"]})
        dn.text = sem_sufixo_qualidade(c["nome"])
    for c in canais_finais:
        for st, sp, p in progs_finais[c["id"]]:
            q = copy.deepcopy(p)
            q.set("channel", c["id"])
            q.set("start", fmt_dt(st))
            q.set("stop", fmt_dt(sp))
            tv.append(q)
    # intermédio interno, nome mantido; o publicado é SAIDA[slug]
    destino = os.path.join(OPW, f"epg-{slug}-sem-logos.xml.gz")
    with gzip.open(destino, "wb") as f:
        f.write(ET.tostring(tv, encoding="utf-8",
                            xml_declaration=True))
    print(f"{slug}: {len(canais_finais)} canais, "
          f"{stats['programas']} programas, {len(fora)} canais fora "
          f"com razão registada", flush=True)
    return True


def main():
    args = sys.argv[1:]
    if not args:
        print("uso: build_operadoras_paises.py <slug>|--todos")
        return 2
    slugs = list(SLUGS) if args[0] == "--todos" else args
    os.makedirs(OPW, exist_ok=True)
    ok = True
    for slug in slugs:
        if slug not in SLUGS:
            print(f"operadora desconhecida: {slug}")
            ok = False
            continue
        if not construir(slug):
            ok = False
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
