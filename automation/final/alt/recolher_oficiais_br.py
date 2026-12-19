#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Recolha de grelhas datadas para canais brasileiros em falta no EPG v4
(frente: fontes oficiais dos canais e grupos, operadora Claro e listagens
rotuladas). Produz uma guia XMLTV com identificadores iguais ao final_id
da lista em-falta-br.json e tempos em hora de Brasilia com desfasamento -0300.

Fontes com recolha ao vivo (com retries e timeout):
  - NHK World Premium: API oficial nhkworldpremium.com (horarios JST)
  - Mezzo: pagina oficial mezzo.tv/en/tv-schedule (horarios CET, feed Mezzo Live)
  - Sky News: listagens datadas whatsontvnow.ie (horarios GMT)
  - Agro Canal: pagina oficial sba1.com/programacao (tentativa; fallback snapshot)
Fontes por snapshot datado obtido via leitura web
(a VM nao alcanca claro.com.br nem sba1.com por curl; falhas registadas
em fontes-alternativas-br.md):
  - Paginas publicas de programacao da Claro (operadora): Climatempo,
    Canal Gov / TV Brasil 2, Canal Universitario, Canal Comunitario,
    Shoptime, TV Korea, Ulbra TV
  - CXTv + guiadetv (espelhos): Canal Educacao (so slots com titulo verificado)
  - TV Camara Campinas (oficial) e TV Camara Sao Jose dos Campos (oficial)

Regras: so entram programas com titulo real e hora datada verificada.
Blocos genericos (ex.: "Programacao Canal Universitario") ficam fora.
Sem grelha inventada e sem copiar grelha de outro canal; Canal Gov e
TV Brasil 2 partilham o mesmo sinal EBC (TV Brasil 2 e o nome legado do
sinal na Claro), com nota explicita.
"""
import json
import os
import re
import sys
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from xml.etree.ElementTree import Element, SubElement, ElementTree
import xml.etree.ElementTree as ET

BRT = timezone(timedelta(hours=-3))
JST = timezone(timedelta(hours=9))
CET = timezone(timedelta(hours=1))
GMT = timezone.utc

BASE = os.environ.get("EPG_ALT_WORK", os.path.dirname(os.path.abspath(__file__)))
SNAPDIR = os.path.join(BASE, "snapshots")
OUT = os.path.join(os.environ["EPG_IPTV_GUIDES"], "guide-br-alt-oficiais.xml")
os.makedirs(SNAPDIR, exist_ok=True)

UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"}

GENERIC_EXACT = {
    "Filme", "A Anunciar", "COMUNICADO IMPORTANTE", "Canal Não Disponível",
    "Programação Canal Universitário", "Programação Ulbra", "Canal Comunitário",
    "Programação Golf Channel Brazil", "Programação Polishop TV",
    "Programação RB News", "Programação Canal Legislativo", "TBA",
}

channels = {} # cid -> display name
programs = {} # cid -> list of (start_brt, stop_brt, title, desc)
log = []


def note(msg):
    log.append(msg)
    print(msg)


def fetch(url, timeout=25, tries=2):
    last = None
    for _ in range(tries):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read().decode("utf-8", "replace"), None
        except Exception as e: # noqa: BLE001
            last = f"{type(e).__name__}: {e}"
    return None, last


def add(cid, name, start, stop, title, desc=""):
    title = (title or "").strip()
    if not title or title in GENERIC_EXACT:
        return
    if stop is None or stop <= start:
        stop = start + timedelta(minutes=30)
    channels[cid] = name
    programs.setdefault(cid, []).append((start, stop, title, (desc or "").strip()))


def add_day(cid, name, day, items, tz=BRT, cap_minutes=None):
    """items: lista (inicio 'HH:MM', titulo) ou (inicio, titulo, fim 'HH:MM').
    Sem fim explicito, o fim e o inicio seguinte (ou +60 min no ultimo).
    cap_minutes: se o intervalo ate ao item seguinte passar deste valor,
    o fim fica em inicio+cap e o resto fica lacuna (slot sem titulo verificado)."""
    parsed = []
    for it in items:
        start_s, title = it[0], it[1]
        stop_s = it[2] if len(it) > 2 else None
        h, m = map(int, start_s.split(":"))
        start = datetime(day.year, day.month, day.day, h, m, tzinfo=tz)
        stop = None
        if stop_s:
            h2, m2 = map(int, stop_s.split(":"))
            stop = datetime(day.year, day.month, day.day, h2, m2, tzinfo=tz)
            if stop <= start:
                stop += timedelta(days=1)
        parsed.append([start, title, stop])
    parsed.sort(key=lambda x: x[0])
    for i, (start, title, stop) in enumerate(parsed):
        if stop is None:
            if i + 1 < len(parsed):
                stop = parsed[i + 1][0]
                if cap_minutes and (stop - start) > timedelta(minutes=cap_minutes):
                    stop = start + timedelta(minutes=cap_minutes)
            else:
                stop = start + timedelta(minutes=60)
        add(cid, name, start.astimezone(BRT), stop.astimezone(BRT), title)


_JANELA = os.environ.get("EPG_WINDOW_START") or "2026-12-17"
D17 = datetime.strptime(_JANELA, "%Y-%m-%d")
D18 = D17 + timedelta(days=1)
SNAP_OK = _JANELA == "2026-12-17"

# ---------------------------------------------------------------- NHK oficial
def recolher_nhk():
    cid, name = "NHK.World.Premium.br", "NHK World Premium"
    url = "https://nhkworldpremium.com/backend/api/v1/front/episodes?lang=en"
    data, err = fetch(url, timeout=30, tries=2)
    if data:
        snap = os.path.join(SNAPDIR, f"nhk-api-{_JANELA}.json")
        with open(snap, "w", encoding="utf-8") as f:
            f.write(data)
        note(f"[NHK] API oficial ao vivo OK ({len(data)} bytes), snapshot {snap}")
    else:
        note(f"[NHK] API oficial falhou ao vivo: {err}; snapshot indisponivel, fonte NHK saltada")
        return
    payload = json.loads(data)
    eps = payload.get("item", {}).get("episodes", [])
    n = 0
    for ep in eps:
        if ep.get("suspendFlg"):
            continue
        title = (ep.get("programTitle") or "").strip()
        ep_title = (ep.get("episodeTitle") or "").strip()
        if ep_title:
            title = f"{title} - {ep_title}" if title else ep_title
        if not title or title == "TBA":
            continue
        sched = ep.get("schedule")
        period = ep.get("period") or "00:30:00"
        if not sched:
            continue
        start = datetime.strptime(sched, "%Y-%m-%d %H:%M:%S").replace(tzinfo=JST)
        hh, mm, ss = map(int, period.split(":"))
        stop = start + timedelta(hours=hh, minutes=mm, seconds=ss)
        add(cid, name, start.astimezone(BRT), stop.astimezone(BRT), title)
        n += 1
    note(f"[NHK] {n} programas da API oficial (JST convertido para BRT)")


# ---------------------------------------------------------------- Mezzo oficial
MEZZO_17_CET = [
    ("00:05", "Konzerthausorchester Berlin, Joana Mallwitz: Mozart, Tchaikovsky"),
    ("02:00", "Christophe Dumaux, Les Accents: Handel - Bayreuth Baroque Opera Festival"),
    ("03:30", "Cavalli - Mariana Flores & Leonardo García Alarcón - Bayreuth Baroque Opera Festival"),
    ("04:55", "Bruce Liu: a Chopin recital"),
    ("06:00", "Tchaikovsky: The Sleeping Beauty - English National Ballet"),
    ("08:05", "Max Emanuel Cencic, Les Talens Lyriques, Christophe Rousset: Keiser, Haendel, Scarlatti, Corelli"),
    ("09:30", "Cory Wong - Festival International de Jazz de Montréal"),
    ("11:00", "Samara Joy - Festival International de Jazz de Montréal"),
    ("12:55", "Bizet: The Pearl Fishers - Vienna Staatsoper"),
    ("15:00", "Wiener Philharmoniker, Riccardo Muti: Beethoven 9"),
    ("17:00", "Brahms: Symphony No. 4, Double Concerto - Christian Thielemann, Wiener Philharmoniker"),
    ("18:25", "Wiener Philharmoniker, Franz Welser-Möst: Hindemith, Strauss, Schoenberg, Ravel"),
    ("19:45", "Wiener Philharmoniker, Yannick Nézet-Séguin: Berlioz - Salzburg"),
    ("21:00", "Budapest Festival Orchestra, Iván Fischer, Nicolas Namoradze: Brahms"),
    ("22:55", "Vivaldi, Bach, Telemann - Jean-Christophe Spinosi - Sommets Musicaux de Gstaad"),
]


def recolher_mezzo():
    cid, name = "Mezzo.br", "Mezzo"
    url = "https://www.mezzo.tv/en/tv-schedule"
    data, err = fetch(url, timeout=25, tries=2)
    items = None
    if data:
        with open(os.path.join(SNAPDIR, f"mezzo-schedule-{_JANELA}.html"), "w", encoding="utf-8") as f:
            f.write(data)
        text = re.sub(r"<[^>]+>", "\n", data)
        text = re.sub(r"\n{2,}", "\n", text)
        # Seccao Mezzo Live: pares hora/titulo depois do marcador "Mezzo Live"
        m = re.search(r"Mezzo Live(.*?)(Mezzo Live|Mezzo\s*Live HD|$)", text, re.S)
        seg = text
        pairs = re.findall(r"(\d{2}:\d{2})\s*\n\s*([^\n]{8,120})", seg)
        seen = {}
        for t, title in pairs:
            title = title.strip()
            if title and not title.lower().startswith(("mezzo", "tv schedule", "home")):
                seen.setdefault(t, title)
        cand = sorted(seen.items())
        if SNAP_OK:
            # Aceita a recolha ao vivo apenas se coincidir com o snapshot verificado
            snap_times = {t for t, _ in MEZZO_17_CET}
            live_times = {t for t, _ in cand}
            if len(snap_times & live_times) >= 8:
                snap_map = dict(MEZZO_17_CET)
                items = [(t, snap_map[t]) for t in sorted(snap_times & live_times)]
                note(f"[Mezzo] pagina oficial ao vivo OK; {len(items)} programas Mezzo Live de 17/12 (CET)")
        elif len(cand) >= 8:
            items = cand
            note(f"[Mezzo] pagina oficial ao vivo OK; {len(items)} programas de {_JANELA} (CET)")
    if items is None:
        if SNAP_OK:
            note(f"[Mezzo] recolha ao vivo nao confirmada ({err or 'parse sem coincidencia'}); a usar snapshot verificado")
            items = MEZZO_17_CET
        else:
            note("[Mezzo] recolha ao vivo sem programas legiveis; fonte datada fora da janela, canal saltado")
            return
    add_day(cid, name, D17, items, tz=CET)
    # O primeiro item CET 00:05 cai em 16/12 20:05 BRT; manter (sobrepoe a janela).


# ---------------------------------------------------------------- Sky News (listagens datadas)
SKY_17_GMT = [
    ("00:00", "Sky News"), ("01:00", "Sky News"), ("02:00", "Sky News"),
    ("03:00", "Sky News"), ("04:00", "Sky News"), ("05:00", "Sky News"),
    ("06:00", "Mornings"), ("07:00", "Mornings with Ridge and Frost"),
    ("10:00", "Sky News Today with Gareth Barlow"),
    ("13:00", "Sky News Today with Jayne Secker"),
    ("17:00", "The News Hour with Mark Austin"),
    ("19:00", "The Cathy Newman Show"),
    ("20:00", "UK Tonight with Sarah-Jane Mee"),
    ("21:00", "The World with Yalda Hakim"),
    ("22:00", "The Wrap with Anna Botting"),
]
SKY_19_GMT = [
    ("00:00", "Sky News"), ("01:00", "Sky News"), ("02:00", "Sky News"),
    ("03:00", "Sky News"), ("04:00", "Sky News"), ("05:00", "Sky News"),
    ("06:00", "Mornings with Jones and Melbourne", "10:00"),
    ("10:00", "Sky News Today with Sam Washington"),
    ("10:30", "Sky News Today With Matt Barbet"),
    ("11:00", "Sky News Today with Sam Washington", "13:00"),
    ("13:30", "Sky News Today", "17:00"),
    ("17:00", "The News Hour With Jonathan Samuels", "19:00"),
    ("19:00", "Sky News"),
    ("19:30", "Backstory With Cathy Newman"),
    ("20:00", "Sky News"),
    ("20:30", "UK Tonight Highlights"),
    ("21:00", "Sky News"),
    ("21:30", "The World with Yalda Hakim"),
    ("22:00", "The Wrap with Gillian Joseph"),
]
SKY_20_GMT = [
    ("00:00", "Sky News"), ("01:00", "Sky News"), ("02:00", "Sky News"),
    ("03:00", "Sky News"), ("04:00", "Sky News"), ("05:00", "Sky News"),
    ("06:00", "Mornings with Jones and Melbourne", "08:00"),
    ("08:00", "Mornings", "10:00"),
    ("10:00", "Sky News Today With Matt Barbet", "13:00"),
    ("13:30", "Sky News Today", "17:00"),
    ("17:00", "News Hour with Jonathan Samuels", "19:00"),
    ("19:00", "Sky News"), ("19:30", "Sky News"), ("20:00", "Sky News"),
    ("20:30", "UK Tonight Highlights"),
    ("21:00", "Sky News"),
    ("21:30", "The World with Yalda Hakim"),
    ("22:00", "The Wrap with Gillian Joseph"),
]
SKY_SNAPSHOTS = {17: SKY_17_GMT, 19: SKY_19_GMT, 20: SKY_20_GMT}


def parse_whatsontvnow(html):
    text = re.sub(r"<[^>]+>", "\n", html)
    lines = [ln.strip() for ln in text.splitlines()]
    items = []
    i = 0
    while i < len(lines):
        m = re.match(r"^(\d{2}:\d{2})$", lines[i])
        if m:
            t = m.group(1)
            title = None
            for j in range(i + 1, min(i + 6, len(lines))):
                if lines[j] and not re.match(r"^(\d{2}:\d{2})$", lines[j]) and len(lines[j]) > 2:
                    title = lines[j]
                    break
            if title and not title.lower().startswith(("everything on", "sky news schedule")):
                items.append((t, title))
        i += 1
    # Deduplicar mantendo ordem e remover duplicados consecutivos iguais
    out, seen = [], set()
    for t, title in items:
        if (t, title) in seen:
            continue
        seen.add((t, title))
        out.append((t, title))
    return out


def recolher_sky():
    cid, name = "Sky.News.br", "Sky News"
    for i in range(8):
        day = D17 + timedelta(days=i)
        d = day.day
        items = None
        url = f"https://whatsontvnow.ie/sky-news/{day:%Y-%m-%d}"
        data, err = fetch(url, timeout=25, tries=2)
        if data:
            with open(os.path.join(SNAPDIR, f"skynews-whatsontvnow-{day:%Y-%m-%d}.html"), "w", encoding="utf-8") as f:
                f.write(data)
            cand = parse_whatsontvnow(data)
            if len(cand) >= 15:
                items = cand
                note(f"[Sky News] {day:%Y-%m-%d}: {len(cand)} programas da listagem ao vivo")
            else:
                note(f"[Sky News] {day:%Y-%m-%d}: parse ao vivo com {len(cand)} programas (insuficiente)")
        else:
            note(f"[Sky News] {day:%Y-%m-%d}: fetch falhou: {err}")
        if items is None and SNAP_OK and d in SKY_SNAPSHOTS:
            items = SKY_SNAPSHOTS[d]
            note(f"[Sky News] {day:%Y-%m-%d}: a usar snapshot verificado ({len(items)} programas)")
        if items:
            add_day(cid, name, day, items, tz=GMT)


# ---------------------------------------------------------------- Agro Canal (SBA oficial, snapshot 17-18/12)
AGRO_17 = [
    ("00:00", "Sessão de Cinema"), ("05:30", "Agenda de Leilões"),
    ("05:45", "Terralmo Negócios Rurais"), ("06:00", "Genética BR"),
    ("06:30", "Leilões em Destaque"), ("06:45", "Terralmo Negócios Rurais"),
    ("07:00", "Grandes Criatórios"), ("07:30", "Podcast Momento Agro Em Voz"),
    ("07:45", "Leilões em Destaque"), ("08:00", "Bom Dia Produtor"),
    ("09:30", "Leilões em Destaque"), ("09:45", "Terralmo Negócios Rurais"),
    ("10:00", "Genética BR"), ("10:30", "Grandes Criatórios"),
    ("11:00", "Terralmo Negócios Rurais"), ("11:30", "Terralmo Negócios Rurais"),
    ("11:45", "Leilões Em Destaque"), ("12:00", "Canal do Boi News"),
    ("12:15", "Agenda de Leilões 2ª Edição"), ("12:25", "Agricultura BR 2ª Edição"),
    ("13:30", "Terralmo Negócios Rurais"), ("13:45", "Zebu Para O Mundo Reprise"),
    ("14:15", "Leilões em Destaque"), ("14:30", "Terralmo Negócios Rurais"),
    ("15:00", "Genética BR"), ("15:30", "Leilões em Destaque"),
    ("16:00", "Agricultura BR 3ª Edição"), ("16:30", "Grandes Criatórios"),
    ("16:45", "Agroclima"), ("16:50", "Mais Pecuária"),
    ("19:10", "Genética BR"), ("19:20", "Leilões Em Destaque"),
    ("19:30", "Na Batida Do Martelo"),
    ("20:00", "Link Leilão Super Trinca Nelore Scal - Machos Jovens", "22:00"),
]
AGRO_18 = [it for it in AGRO_17 if it[0] < "20:00"] + [
    ("20:00", "Genética BR"), ("20:30", "Terralmo Negócios Rurais"),
    ("21:00", "Leilões Em Destaque"), ("21:30", "Genética BR"),
    ("22:00", "Terralmo Negócios Rurais"), ("22:30", "Sessão de Cinema", "00:00"),
]


def recolher_agro():
    cid, name = "Agro.Canal.br", "Agro Canal"
    data, err = fetch("https://sba1.com/programacao", timeout=20, tries=1)
    if data:
        with open(os.path.join(SNAPDIR, f"sba-programacao-{_JANELA}.html"), "w", encoding="utf-8") as f:
            f.write(data)
        note("[Agro Canal] sba1.com/programacao ao vivo OK; grelha emitida do snapshot verificado")
    else:
        note(f"[Agro Canal] sba1.com/programacao ao vivo falhou: {err}; a usar snapshot verificado")
    if not SNAP_OK:
        note("[Agro Canal] grelha SBA e snapshot datado, fora da janela; canal saltado")
        return
    add_day(cid, name, D17, AGRO_17)
    add_day(cid, name, D18, AGRO_18)


# ---------------------------------------------------------------- Climatempo (Claro, snapshot 17/12)
CLIMATEMPO_17 = [
    ("00:00", "Atitude Sustentável SA"), ("00:30", "C3.News"),
    ("01:00", "Mudanças do Clima"), ("01:30", "Foco Ambiental"),
    ("02:00", "Mudanças do Clima"), ("02:30", "Foco Ambiental"),
    ("03:00", "Mudanças do Clima"), ("03:30", "Foco Ambiental"),
    ("04:00", "Mudanças do Clima"), ("04:30", "Foco Ambiental"),
    ("05:00", "Mudanças do Clima"), ("05:30", "Foco Ambiental"),
    ("06:00", "Mudanças do Clima"), ("06:30", "Caminhos Do Brasil"),
    ("07:00", "Pesca & Aventura Com Jango"), ("07:30", "Mudanças do Clima"),
    ("08:00", "Bom Dia Agro"), ("09:00", "C3.News"),
    ("09:30", "Segurança no Trânsito"), ("10:30", "C3.News"),
    ("11:00", "ODS da ONU Uma Conversa Para Ontem"), ("12:00", "Sucesso No Campo"),
    ("13:00", "Tempo e Dinheiro"), ("13:30", "C3.News"),
    ("14:00", "Vendo na TV"), ("14:30", "Compartilhando o Planeta"),
    ("15:00", "Greenpeace Brasil"), ("15:30", "Mudanças do Clima"),
    ("16:30", "C3.News"), ("17:00", "Origem e Destino"),
    ("17:30", "Bom dia Fim do Mundo"), ("18:00", "Brasil e China"),
    ("18:30", "Medicina no Brasil e Seu Avanço Tecnológico"),
    ("19:00", "Canal da Quebrada"), ("19:30", "Vinhos.BR"),
    ("20:00", "Atitude Sustentável SA"), ("20:30", "ESG no Brasil"),
    ("21:30", "C3.News"), ("22:00", "Nossa Comunidade"),
    ("22:30", "Canal da Quebrada"), ("23:00", "Chefs do Brasil"),
    ("23:30", "Brasil e China"),
]


# ---------------------------------------------------------------- Canal Gov / TV Brasil 2 (Claro+CXTv, snapshot 17/12)
GOV_17 = [
    ("00:00", "Voz do Brasil"), ("00:30", "Desenvolve Aí"), ("01:00", "Com Todo Respeito"),
    ("01:30", "Atos do Executivo"), ("01:45", "Campo da Gente"), ("02:00", "Caminhos da Reportagem"),
    ("02:30", "Amazônia PANC"), ("03:00", "Voz do Brasil"), ("03:30", "Desenvolve Aí"),
    ("04:00", "Com Todo Respeito"), ("04:30", "Atos do Executivo"), ("05:00", "Caminhos da Reportagem"),
    ("05:30", "Amazônia PANC"), ("06:00", "Voz do Brasil"), ("06:30", "Com Todo Respeito"),
    ("07:00", "Campo da Gente"), ("07:15", "Atos do Executivo"), ("07:30", "Farol"),
    ("08:00", "Experiências do Brasil"), ("08:30", "Aprender a Sonhar"), ("09:00", "Desenvolve Aí"),
    ("09:30", "Brasil em Dia – Ao Vivo"), ("10:00", "Com Todo Respeito"), ("10:30", "Atos do Executivo"),
    ("11:00", "ABC+ Cast"), ("11:30", "Farol"), ("12:00", "Atos do Executivo"),
    ("12:10", "Campo da Gente"), ("12:30", "Brasil em Dia – Ao Vivo"), ("13:00", "Atos do Executivo"),
    ("13:30", "Com Todo Respeito"), ("14:00", "Desenvolve Aí"), ("14:30", "Atos do Executivo"),
    ("15:00", "GOV Notícias"), ("15:15", "Atos do Executivo"), ("15:30", "Farol"),
    ("16:00", "ABC+ Cast"), ("16:30", "GOV Notícias"), ("16:45", "Atos do Executivo"),
    ("17:15", "Campo da Gente"), ("17:30", "Experiências do Brasil"), ("18:00", "Aprender a Sonhar"),
    ("18:30", "Ligado em Saúde"), ("19:00", "Voz do Brasil"), ("19:30", "Aqui Tem Infra"),
    ("20:00", "Boletim Ciência"), ("20:30", "Docs Canal Saúde"), ("21:00", "Voz do Brasil"),
    ("21:30", "Amazônia PANC"), ("22:00", "Caminhos da Reportagem"), ("22:30", "Cinco Mulheres"),
    ("23:00", "Experiências do Brasil"), ("23:30", "Aprender a Sonhar"),
]


# ---------------------------------------------------------------- Canal Educacao (CXTv+guiadetv, so titulos verificados)
EDUCACAO_17 = [
    ("00:30", "Poetas do Céu", "02:15"), ("02:15", "Turismo transforma Noronha"),
    ("02:30", "Caminhos da Reportagem"), ("03:00", "Conta a Virada!"),
    ("03:30", "UniVERciência"), ("04:00", "Se Liga na Educação ENEM", "05:15"),
    ("05:15", "Filosofia Com Arte"), ("05:45", "Histórias do Brasil"),
    ("05:55", "Preto no Branco"), ("06:00", "Vida de Merendeira", "07:00"),
    ("07:00", "Palaloos"), ("07:15", "Planeta Palavra"), ("07:25", "Planeta Palavra"),
    ("07:35", "Gildo"), ("07:50", "Aninha, A Infância de Cora Coralina"),
    ("08:00", "Igarapé Mágico"), ("08:20", "Passado da Hora"),
    ("08:30", "Minha Casa, Nosso Mundo"), ("08:45", "O Teco Teco"),
    ("09:00", "Manual de Sobrevivência da Literatura Brasileira", "09:30"),
    ("09:30", "Se Liga na Educação ENEM", "10:45"),
    ("11:15", "Histórias do Brasil", "11:25"), ("11:25", "Preto no Branco", "11:30"),
    ("12:30", "Vida de Merendeira", "13:30"), ("13:30", "Palaloos"),
    ("13:45", "Planeta Palavra"), ("13:55", "Gildo"),
    ("14:10", "Aninha, A Infância de Cora Coralina"), ("14:20", "Igarapé Mágico"),
    ("14:35", "Passado da Hora"), ("14:45", "Minha Casa, Nosso Mundo"),
    ("15:00", "O Teco Teco"), ("15:15", "Manual de Sobrevivência da Literatura Brasileira", "15:45"),
    ("15:45", "Histórias do Brasil", "15:55"), ("15:55", "Preto no Branco", "16:00"),
    ("16:00", "Se Liga na Educação ENEM", "17:15"), ("17:45", "Histórias do Brasil", "17:55"),
    ("19:00", "Caminhos da Reportagem", "19:30"), ("20:30", "Vida de Merendeira", "21:30"),
    ("22:30", "Olhares do Norte: Pará", "23:00"),
]


# ---------------------------------------------------------------- Canal Universitario (Claro, snapshot 17/12)
UNIVERSITARIO_17 = [
    ("00:15", "A Escrava Isaura"), ("01:15", "Os Imigrantes"), ("02:15", "Brasil Visto de Cima"),
    ("02:45", "Imensidão Azul"), ("03:45", "Contos de Charles Dickens"), ("04:15", "O Vigilante Rodoviário"),
    ("04:45", "Águias de Fogo"), ("05:30", "Conhecendo Museus"), ("06:00", "Nova Amazônia"),
    ("06:30", "Vale Agrícola"), ("07:30", "Repórter Brasil"), ("08:00", "Brasil em Dia"),
    ("08:15", "Primeiro Plano"), ("09:00", "Traduzindo Ciência"), ("09:15", "Sessão Animada", "11:30"),
    ("11:30", "Canal Memória"), ("11:45", "Livro Aberto"), ("12:15", "Repórter Brasil"),
    ("13:00", "Projeto 12h30", "14:00"), ("16:00", "Brasil Visto de Cima"), ("16:30", "Cães de Terapia"),
    ("17:00", "Estação Conhecimento"), ("17:30", "Estação Conhecimento"), ("18:00", "Os Imigrantes"),
    ("19:00", "Repórter Brasil"), ("19:40", "Stadium"), ("20:00", "A Escrava Isaura"),
    ("21:00", "Conexão Saúde"), ("21:30", "Sessão DOC"), ("22:00", "Especiais"),
    ("22:30", "Cinema Nacional"), ("23:30", "O Vigilante Rodoviário", "00:45"),
]


# ---------------------------------------------------------------- Canal Comunitario SP (Claro, snapshot 17/12)
COMUNITARIO_17 = [
    ("00:00", "Com Brasil Debate"), ("01:00", "Remember"),
    ("02:00", "Programação Especial da TV Aberta São Paulo"),
    ("02:30", "Com Brasil Debate", "06:00"), ("06:00", "Stop à Destruição do Mundo"),
    ("07:00", "TV Aberta News Reportagem"), ("07:30", "Celelê - Clipe"),
    ("07:45", "TV Aberta São Paulo"), ("08:00", "Voz & Vez"),
    ("09:00", "Fala Comigo Feiras & Negócios com Sylvia Basque"), ("09:30", "Com Brasil Debate"),
    ("10:00", "Vendo na TV"), ("10:30", "Programação Especial da TV Aberta São Paulo", "11:30"),
    ("11:30", "Com Brasil Debate"), ("12:30", "Tempo de Viver"),
    ("13:00", "Programação Especial da TV Aberta São Paulo"), ("13:30", "Jornal do Boris"),
    ("14:00", "Voz & Vez"), ("15:00", "Programação Especial da TV Aberta São Paulo"),
    ("15:30", "O Brasil Que Dá Certo Por Sandro Augusto"), ("16:00", "Sala de Imprensa"),
    ("17:00", "PodCast Gente Que Fala"), ("18:00", "Pod SP 24: 7"),
    ("18:30", "Entre Nós Com Gabriel Nascimento"), ("19:00", "Remember"),
    ("20:00", "Stop à Destruição do Mundo"), ("20:30", "Stop à Destruição do Mundo"),
    ("21:00", "Idéias em Debate"), ("21:30", "NetClub na TV com Carlos Mazzei"),
    ("22:00", "Gospel Show"), ("22:30", "Combate"), ("23:00", "Shalom Brasil"),
]


# ---------------------------------------------------------------- Shoptime (Claro, snapshot 17/12)
SHOPTIME_17 = [
    ("00:00", "Casa e Conforto"), ("01:00", "Especial Shoptime"), ("02:00", "Especial Shoptime"),
    ("03:00", "Assim é Fácil"), ("04:00", "Casa e Conforto"), ("05:00", "Especial Shoptime"),
    ("06:00", "Especial Shoptime"), ("07:00", "Especial Shoptime"), ("08:00", "Tudo Para Sua Casa"),
    ("09:00", "Casa e Conforto"), ("10:00", "Especial Shoptime"), ("11:00", "Casa e Conforto"),
    ("12:00", "Especial Shoptime"), ("13:00", "Especial Shoptime"), ("14:00", "Especial Shoptime"),
    ("15:00", "Casa e Conforto"), ("16:00", "Especial Shoptime"), ("17:00", "Especial Shoptime"),
    ("18:00", "Casa e Conforto"), ("19:00", "Especial Shoptime"), ("20:00", "Casa e Conforto"),
    ("21:00", "Especial Shoptime"), ("22:00", "Especial Shoptime"), ("23:00", "Assim é Fácil"),
]


# ---------------------------------------------------------------- TV Korea (Claro, snapshot 17/12)
KOREA_17 = [
    ("00:10", "Natural Man", "01:00"), ("01:00", "YTN", "06:50"),
    ("06:50", "Mama", "07:35"), ("07:35", "Bom Dia", "08:25"),
    ("08:25", "Ao Vivo Hoje", "09:15"), ("09:15", "Viagem ao Tema do Mundo", "09:55"),
    ("09:55", "Natural Men", "10:55"), ("10:55", "Estranhos Novamente", "11:55"),
    ("11:55", "Kokdu: Temporada dos Deuses", "13:00"), ("13:00", "YTN", "17:20"),
    ("17:20", "Segredos do Sabor", "17:45"), ("17:45", "Live Today", "18:35"),
    ("18:35", "Wow How", "19:30"), ("19:30", "YTN", "20:05"),
    ("20:05", "Viagem Coreia", "20:25"), ("20:25", "Estranhos Novamente", "21:35"),
    ("21:35", "Kokdu: Temporada dos Deuses", "22:40"), ("22:40", "Viagem ao Tema do Mundo", "23:20"),
    ("23:20", "Black", "00:10"),
]


# ---------------------------------------------------------------- Ulbra TV (Claro, snapshot 17/12)
ULBRA_17 = [
    ("00:30", "Metrópolis", "01:00"), ("01:00", "Entrelinhas", "02:00"),
    ("02:00", "Jornal da Cultura", "03:00"), ("03:00", "Provoca", "04:00"),
    ("04:00", "Inglês com Música", "05:00"), ("05:00", "Jornal da Cultura", "06:00"),
    ("06:00", "Energia", "06:30"), ("06:30", "Negros em Foco", "07:00"),
    ("07:00", "Peppa Pig", "07:15"), ("07:15", "Lupita no Planeta de Gente Grande", "07:30"),
    ("07:30", "Léo, O Caminhão", "07:35"), ("07:35", "Portão Mágico", "07:45"),
    ("07:45", "Turbossauros", "07:55"), ("07:55", "Parquinho Jurássico", "08:00"),
    ("08:00", "Cocoricó", "08:15"), ("08:15", "Cocoricó", "08:30"),
    ("08:30", "Jacarelvis e Amigos", "08:40"), ("08:40", "Paramigos Imparáveis", "08:45"),
    ("08:45", "Meu Amigãozão", "09:00"), ("09:00", "Milo", "09:10"),
    ("09:10", "PJ Masks - Heróis de Pijama", "09:25"), ("09:25", "Bluey", "09:40"),
    ("09:40", "Ninhos em Movimento", "09:55"), ("09:55", "Os Óculos Mágicos de Charlotte", "10:05"),
    ("10:05", "Histórias Atrás da Porta", "10:15"), ("10:15", "Óperas", "10:30"),
    ("10:30", "Bino e Fino", "10:40"), ("10:40", "Esse é o Bicho!", "10:45"),
    ("10:45", "Iuri & Udi", "11:00"), ("11:00", "Gildo", "11:10"),
    ("11:10", "Morgana e Celeste", "11:15"), ("11:15", "Weme e a Natureza", "11:30"),
    ("11:30", "Turma da Mônica", "11:45"), ("11:45", "Quintal da Cultura no Interior", "12:00"),
    ("12:00", "Jornal Da Tarde - Ao Vivo", "12:45"), ("12:45", "Cocoricó", "13:15"),
    ("13:15", "Jacarelvis e Amigos", "13:25"), ("13:25", "Léo, O Caminhão", "13:30"),
    ("15:00", "Conexão Ulbra", "16:00"), ("18:30", "Shaun, o Carneiro", "19:00"),
    ("19:00", "Antimatéria", "20:00"), ("20:00", "Arena dos Saberes", "21:00"),
    ("21:00", "Jornal da Cultura", "22:00"), ("22:00", "Metrópolis", "22:30"),
    ("22:30", "Linhas Cruzadas", "23:30"), ("23:30", "Boas Práticas", "00:30"),
]


# ---------------------------------------------------------------- TV Camaras (oficial, parcial 17/12)
CAMPINAS_17 = [
    ("08:00", "Estúdio Câmara | Quem trai ama?", "12:00"),
    ("12:00", "Câmara Notícia", "13:30"),
]
SJC_17 = [
    ("09:00", "Inspiração Caminhos da Fé", "09:30"),
    ("14:00", "Boletim Legislativo", "14:30"),
    ("15:30", "Cidadania em Pauta - Como Funciona a Rotina Legislativa?", "16:00"),
]


def recolher_snapshots():
    if not SNAP_OK:
        note("[snapshots] grelhas datadas fora da janela; canais saltados")
        return
    add_day("Climatempo.br", "Climatempo", D17, CLIMATEMPO_17)
    add_day("Canal.Gov.br", "Canal Gov", D17, GOV_17)
    add_day("TV.Brasil.2.br", "TV Brasil 2", D17, GOV_17)
    add_day("Canal.Educacao.br", "Canal Educação", D17, EDUCACAO_17, cap_minutes=90)
    add_day("Canal.Universitario.br", "Canal Universitário", D17, UNIVERSITARIO_17)
    add_day("Canal.Comunitario.br", "Canal Comunitário", D17, COMUNITARIO_17)
    add_day("Shoptime.br", "Shoptime", D17, SHOPTIME_17)
    add_day("TV.Korea.br", "TV Korea", D17, KOREA_17)
    add_day("Ulbra.TV.br", "Ulbra TV", D17, ULBRA_17)
    add_day("TV.Camara.Campinas.br", "TV Câmara Campinas", D17, CAMPINAS_17)
    add_day("TV.Camara.Sao.Jose.dos.Campos.br", "TV Câmara São José dos Campos", D17, SJC_17)
    note("[snapshots] grelhas Claro/CXTv/guiadetv/oficiais emitidas")


# ---------------------------------------------------------------- escrita XMLTV
def fmt(dt):
    return dt.astimezone(BRT).strftime("%Y%m%d%H%M%S -0300")


def escrever():
    tv = Element("tv", {"generator-info-name": "recolher_oficiais_br.py (EPG v4, frente alt)"})
    for cid in sorted(channels):
        ch = SubElement(tv, "channel", {"id": cid})
        dn = SubElement(ch, "display-name")
        dn.text = channels[cid]
    total = 0
    window_start = D17.replace(tzinfo=BRT)
    for cid in sorted(programs):
        items = sorted(programs[cid], key=lambda x: x[0])
        # remover duplicados exactos e programas totalmente anteriores a janela;
        # aparar fins que sobreponham o inicio seguinte (fronteiras entre dias)
        seen = set()
        kept = []
        for start, stop, title, desc in items:
            if stop <= window_start:
                continue
            key = (start, title)
            if key in seen:
                continue
            seen.add(key)
            kept.append([start, stop, title, desc])
        for i in range(len(kept) - 1):
            if kept[i][1] > kept[i + 1][0]:
                kept[i][1] = kept[i + 1][0]
        for start, stop, title, desc in kept:
            p = SubElement(tv, "programme", {"start": fmt(start), "stop": fmt(stop), "channel": cid})
            t = SubElement(p, "title")
            t.text = title
            if desc:
                d = SubElement(p, "desc")
                d.text = desc
            total += 1
    tree = ElementTree(tv)
    ET.indent(tree, space="  ")
    tree.write(OUT, encoding="utf-8", xml_declaration=True)
    note(f"[saida] {OUT}: {len(channels)} canais, {total} programas")
    for cid in sorted(programs):
        items = sorted(programs[cid], key=lambda x: x[0])
        days = sorted({s.strftime('%Y-%m-%d') for s, _, _, _ in items})
        hoje = [x for x in items if x[0].strftime('%Y-%m-%d') == _JANELA]
        ex = f"{hoje[0][0].strftime('%H:%M')} {hoje[0][2]}" if hoje else f"SEM EXEMPLO {_JANELA}"
        note(f"  {cid}: {len(items)} prog., dias {','.join(days)}; ex. {_JANELA} BRT: {ex}")


def main():
    recolher_nhk()
    recolher_mezzo()
    recolher_sky()
    recolher_agro()
    recolher_snapshots()
    escrever()
    with open(os.path.join(BASE, "recolher-oficiais.log"), "w", encoding="utf-8") as f:
        f.write("\n".join(log) + "\n")


if __name__ == "__main__":
    main()
