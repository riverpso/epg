#!/usr/bin/env python3
"""Rádios portuguesas do M3UPT no EPG único.

Etapa do run_daily.py, no padrão das etapas fifa-plus e
tvi-ficcao: recebe o candidato final (--epg), escreve um novo
candidato (--out) com as rádios portuguesas da lista M3UPT e
regista estatísticas (--stats) e o estado por rádio (--estado,
publicado em automation/radios-estado.json).

Regras:
- Etiquetas e nomes de exibição lidos da lista M3UPT publicada
  (grupo «Rádios»). As rádios da lista não trazem tvg-id; o
  identificador XMLTV nasce do nome e o display-name é o nome
  exacto da lista, para o TiviMate casar por nome.
- Grelha real das fontes oficiais: JSON EPG da RTP para as
  rádios RTP, grelha AJAX dos sítios do grupo Renascença
  (RFM, Renascença, Mega Hits), páginas de programas Bauer
  (Comercial, M80, Cidade FM, Smooth FM, Amália) e páginas de
  programação dos sítios das restantes estações. Antena 1, 2 e
  3 já existem no EPG único com grelha real das operadoras;
  perante falha do JSON da RTP ficam os programas existentes.
- Rádio sem grelha real recebe blocos hora a hora com o título
  «A ouvir a rádio», com cobertura de 7 dias à frente.
- Logótipos: rádios com grelha real levam o logótipo oficial
  colorido da estação, guardado em logos/original e registado
  no manifesto; rádios só com blocos genéricos ficam sem
  logótipo. Nenhum ícone de programa.
- Nos programas ficam só title, desc e category, elementos
  com uso no TiviMate.
- Rádios não portuguesas da lista (Nostalgia FM ES e Venice
  Classic Radio) ficam fora, registadas no estado.
"""
import argparse
import gzip
import hashlib
import html as htmlmod
import io
import json
import os
import re
import sys
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from xml.sax.saxutils import escape

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
      "AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/128.0.0.0 Safari/537.36")
RAW = "https://raw.githubusercontent.com/riverpso/epg/main/"
M3UPT_URL = ("https://raw.githubusercontent.com/LITUATUI/M3UPT/"
             "main/M3U/M3UPT.m3u")
TITULO_GENERICO = "A ouvir a rádio"
NAO_PT = {"Rádio Nostalgia FM 🇪🇸", "Venice Classic Radio - Auditorium",
          "Venice Classic Radio - Live"}
IDS_EXISTENTES = {"Rádio RTP Antena 1": "Antena.1.pt",
                  "Rádio RTP Antena 2": "Antena.2.pt",
                  "Rádio RTP Antena 3": "Antena.3.pt"}


def fuso_lisboa(dt_utc):
    ano = dt_utc.year

    def ultimo_domingo(mes):
        d = datetime(ano, mes, 28, tzinfo=timezone.utc)
        while d.weekday() != 6:
            d += timedelta(days=1)
        return d.replace(hour=1)
    return "+0100" if ultimo_domingo(3) <= dt_utc < ultimo_domingo(10) \
        else "+0000"


def fmt(dt_utc):
    off = fuso_lisboa(dt_utc)
    local = dt_utc + timedelta(hours=1 if off == "+0100" else 0)
    return local.strftime("%Y%m%d%H%M%S ") + off


def lisboa_para_utc(ano, mes, dia, hora, minuto):
    """Instante UTC de uma hora local de Lisboa."""
    base = datetime(ano, mes, dia, tzinfo=timezone.utc) + \
        timedelta(hours=hora, minutes=minuto)
    off = fuso_lisboa(base)
    return base - timedelta(hours=1 if off == "+0100" else 0)


def hoje_lisboa():
    agora = datetime.now(timezone.utc)
    off = fuso_lisboa(agora)
    local = agora + timedelta(hours=1 if off == "+0100" else 0)
    return local.date()


def parse_data_xmltv(s):
    """Instante UTC de uma data XMLTV (AAAAMMDDHHMMSS +0000)."""
    s = (s or "").strip()
    for formato in ("%Y%m%d%H%M%S %z", "%Y%m%d%H%M%S"):
        try:
            dt = datetime.strptime(s, formato)
        except ValueError:
            continue
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    return None


def programas_existentes_de(caminho, ids):
    """Programas (ini, fim, título, resumo) dos ids num EPG gz.

    Serve de recurso de grelha real para as Antena 1, 2 e 3
    quando a fonte oficial não responde: no EPG único os
    programas vêm das operadoras no próprio ficheiro; no
    ficheiro M3UPT vêm do EPG único publicado.
    """
    achados = {}
    if not caminho or not os.path.exists(caminho):
        return achados
    with gzip.open(caminho, "rb") as f:
        for _ev, el in ET.iterparse(f, events=("end",)):
            if el.tag == "programme":
                cid = el.get("channel")
                if cid in ids:
                    ini = parse_data_xmltv(el.get("start"))
                    fim = parse_data_xmltv(el.get("stop"))
                    tit = el.find("title")
                    titulo = (tit.text or "").strip() \
                        if tit is not None else ""
                    desc_el = el.find("desc")
                    desc = (desc_el.text or "").strip() \
                        if desc_el is not None else ""
                    if ini and fim and fim > ini and titulo:
                        achados.setdefault(cid, []).append(
                            (ini, fim, titulo, desc))
                el.clear()
    for cid in achados:
        achados[cid].sort(key=lambda p: (p[0], p[1]))
    return achados


def get(url, data=None, timeout=30, headers=None):
    h = {"User-Agent": UA, "Accept-Encoding": "identity"}
    if headers:
        h.update(headers)
    ultimo = None
    parcial_maior = b""
    for _tentativa in range(4):
        req = urllib.request.Request(url, data=data, headers=h)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except Exception as e:  # noqa: BLE001
            parcial = getattr(e, "partial", None)
            if parcial and len(parcial) > len(parcial_maior):
                parcial_maior = parcial
            ultimo = e
    if parcial_maior:
        return parcial_maior
    raise ultimo


def get_texto(url, data=None, timeout=30):
    return get(url, data=data, timeout=timeout).decode(
        "utf-8", "ignore")


def sem_acentos(s):
    n = unicodedata.normalize("NFKD", s or "")
    return "".join(c for c in n if not unicodedata.combining(c))


def id_radio(nome):
    if nome in IDS_EXISTENTES:
        return IDS_EXISTENTES[nome]
    limpo = sem_acentos(nome).replace("'", "")
    palavras = re.split(r"[^A-Za-z0-9]+", limpo)
    partes = []
    for p in palavras:
        if not p:
            continue
        if p.isupper() and len(p) <= 4:
            partes.append(p)
        elif p.lower() == "fm":
            partes.append("FM")
        elif p.isdigit():
            partes.append(p)
        else:
            partes.append(p[:1].upper() + p[1:].lower()
                          if not p.isupper() else p.capitalize())
    return ".".join(partes) + ".pt"


# ---------- lista M3UPT ----------

def ler_radios_m3upt():
    txt = get_texto(M3UPT_URL, timeout=60)
    radios = []
    linhas = txt.splitlines()
    for i, linha in enumerate(linhas):
        if not linha.startswith("#EXTINF"):
            continue
        grp = re.search(r'group-title="([^"]*)"', linha)
        if not grp or grp.group(1) != "Rádios":
            continue
        logo = re.search(r'tvg-logo="([^"]*)"', linha)
        nome = linha.rsplit(",", 1)[-1].strip()
        stream = ""
        for j in range(i + 1, min(i + 4, len(linhas))):
            if linhas[j].strip().startswith("http"):
                stream = linhas[j].strip()
                break
        radios.append({"nome": nome,
                       "logo_m3upt": logo.group(1) if logo else "",
                       "stream": stream})
    return radios


# ---------- fontes de grelha ----------

RTP_SLUGS = {
    "Rádio RTP Antena 1": ["antena1"],
    "Rádio RTP Antena 2": ["antena2"],
    "Rádio RTP Antena 3": ["antena3"],
    "RTP Antena 1 Açores": ["antena1acores", "antena1-acores"],
    "RTP Antena 1 Madeira": ["antena1madeira", "antena1-madeira"],
    "RTP Antena 3 Madeira": ["antena3madeira", "antena3-madeira"],
    "Rádio RTP Mundo": ["rdpinternacional", "rtpmundo", "mundo"],
    "Rádio RTP África": ["rdpafrica", "rtpafrica", "africa"],
    "Rádio RTP Vida": ["antena1vida", "vida"],
    "Rádio RTP Lusitânia": ["lusitania", "antena1lusitania"],
    "Rádio RTP Fado": ["fado", "antena1fado"],
    "Rádio RTP Jazzin'": ["jazzin", "antena2jazzin"],
    "Rádio RTP Ópera": ["opera", "antena2opera"],
    "Rádio RTP Zig Zag": ["zigzag"],
}
GRELHA_BASES = {
    "Rádio RFM": ["https://rfm.pt"],
    "Rádio Renascença": ["https://rr.pt", "https://www.rr.pt"],
    "Rádio Mega Hits": ["https://megahits.pt",
                        "https://www.megahits.pt"],
}
BAUER_PAGINAS = {
    "Rádio Comercial": "https://radiocomercial.pt/programas",
    "Rádio M80": "https://m80.pt/programas",
    "Rádio Cidade FM": "https://cidade.fm/programas",
    "Rádio Smooth FM": "https://smoothfm.pt/programas",
    "Rádio Amália": "https://www.radioamalia.pt/programas",
    "batida.fm": "https://batida.fm/programas",
}
SITIOS = {
    "Rádio TSF": ["https://www.tsf.pt"],
    "Rádio Observador": ["https://observador.pt/radio",
                         "https://observador.pt"],
    "Rádio Nova Era": ["https://www.radionovaera.pt"],
    "Rádio SBSR": ["https://sbsr.pt"],
    "Rádio Radar": ["https://radarlisboa.fm", "https://radar.fm"],
    "Rádio Oxigénio": ["https://oxigenio.fm"],
    "Rádio Super FM": ["https://www.superfm.pt"],
    "Rádio Orbital": ["https://orbital.fm"],
    "Rádio Miúdos": ["https://www.radiomiudos.pt"],
    "Rádio Cascais": ["https://radiocascais.pt"],
    "Rádio Castelo Branco": ["https://radiocastelobranco.pt"],
    "Rádio Clube Penafiel": ["https://radioclubepenafiel.pt"],
    "Rádio Clube de Lamego": ["https://radioclubelamego.pt"],
    "JM Madeira": ["https://jm-madeira.pt"],
    "Hiper FM": ["https://hiperfm.pt"],
    "Rádio Linear": ["https://radiolinear.pt"],
    "Marcoense FM": ["https://marcoensefm.pt"],
    "Rádio Montemuro": ["https://radiomontemuro.pt"],
    "Rádio Portalegre": ["https://radioportalegre.pt"],
    "Rádio Regional": ["https://radioregional.pt"],
    "Rádio Sines": ["https://radiosines.pt"],
    "Rádio Terra Nova": ["https://radioterranova.pt"],
    "Rádio Universitária de Coimbra": ["https://ruc.pt"],
    "Rádio Universitária do Minho": ["https://rum.pt"],
    "Rádio Quântica": ["https://radioquantica.com"],
    "Rádio Quinta do Conde": ["https://radioquintadoconde.pt"],
    "Fama Rádio": ["https://famaradio.pt"],
    "Rádio NoAr": ["https://radionoar.pt"],
    "Nove3Cinco": ["https://nove3cinco.pt"],
    "Rádio Hertz": ["https://radiohertz.pt"],
    "Rádio Monsanto": ["https://radiomonsanto.pt"],
    "Rádio Portuense": ["https://radioportuense.pt"],
    "Rádio Vale do Minho": ["https://radiovaledominho.pt"],
    "AVFM": ["https://avfm.pt"],
    "Rádio Nova 98.9 FM - Porto": ["https://radionova.pt"],
}
CAMINHOS = ["/programacao", "/programas", "/grelha", "/horarios",
            "/emissao", ""]

DIAS = {"segunda": 0, "terca": 1, "quarta": 2, "quinta": 3,
        "sexta": 4, "sabado": 5, "domingo": 6}
HORA_RE = re.compile(r"(\d{1,2})[:h](\d{2})?")


def _hora(txt):
    m = HORA_RE.search(txt or "")
    if not m:
        return None
    h = int(m.group(1))
    mi = int(m.group(2) or 0)
    if h > 24 or mi > 59:
        return None
    return h % 24, mi


def dias_de(spec):
    """Conjunto de dias da semana (0=segunda) de uma especificação."""
    s = sem_acentos(spec).lower()
    if "dias uteis" in s:
        return {0, 1, 2, 3, 4}
    if "fim de semana" in s or "fins de semana" in s:
        return {5, 6}
    if "todos os dias" in s or "diariamente" in s:
        return set(range(7))
    encontrados = [(m.start(), DIAS[m.group(1)]) for m in
                   re.finditer(r"(segunda|terca|quarta|quinta|"
                               r"sexta|sabado|domingo)", s)]
    if not encontrados:
        if "sextas" in s:
            return {4}
        return set()
    if len(encontrados) >= 2 and re.search(
            r"(segunda|terca|quarta|quinta|sexta|sabado|domingo)"
            r"\s*(a|ao|ate|-)\s*"
            r"(segunda|terca|quarta|quinta|sexta|sabado|domingo)", s):
        a, b = encontrados[0][1], encontrados[1][1]
        dias = set()
        d = a
        while True:
            dias.add(d)
            if d == b:
                break
            d = (d + 1) % 7
        return dias
    return {d for _, d in encontrados}


def texto_linhas(html_txt):
    t = re.sub(r"<script.*?</script>", " ", html_txt, flags=re.S)
    t = re.sub(r"<style.*?</style>", " ", t, flags=re.S)
    t = re.sub(r"<[^>]+>", "\n", t)
    t = htmlmod.unescape(t)
    return [l.strip() for l in t.splitlines() if l.strip()]


def expandir_template(template, datas):
    """template: {dia_semana: [(inicio_min, fim_min|None, titulo, desc)]}
    Devolve programas datados (inicio_utc, fim_utc, titulo, desc)."""
    programas = []
    for data in datas:
        entradas = sorted(template.get(data.weekday(), []))
        if not entradas:
            continue
        for i, (ini, fim, titulo, desc) in enumerate(entradas):
            ini_utc = lisboa_para_utc(data.year, data.month,
                                      data.day, ini // 60, ini % 60)
            if fim is not None:
                fim_utc = lisboa_para_utc(data.year, data.month,
                                          data.day, fim // 60,
                                          fim % 60)
                if fim_utc <= ini_utc:
                    fim_utc += timedelta(days=1)
            elif i + 1 < len(entradas):
                prox = entradas[i + 1][0]
                fim_utc = lisboa_para_utc(data.year, data.month,
                                          data.day, prox // 60,
                                          prox % 60)
                if fim_utc <= ini_utc:
                    fim_utc += timedelta(days=1)
            else:
                fim_utc = ini_utc + timedelta(hours=2)
            if fim_utc - ini_utc > timedelta(hours=12):
                fim_utc = ini_utc + timedelta(hours=12)
            programas.append((ini_utc, fim_utc, titulo, desc))
    programas.sort()
    # sem sobreposições: mantém o primeiro
    limpos = []
    fim_anterior = None
    for p in programas:
        if fim_anterior is not None and p[0] < fim_anterior:
            continue
        limpos.append(p)
        fim_anterior = p[1]
    return limpos


def aceitavel(programas):
    if len(programas) < 10:
        return False
    titulos = {p[2] for p in programas}
    if len(titulos) < 3:
        return False
    horas = sum((p[1] - p[0]).total_seconds()
                for p in programas) / 3600
    return horas >= 20


def fonte_rtp(nome, datas, tentativas):
    slugs = RTP_SLUGS.get(nome)
    if not slugs:
        return None
    for slug in slugs:
        programas = []
        url_usado = ""
        for data in datas:
            url = ("https://www.rtp.pt/EPG/json/rtp-channels-page/"
                   f"list-grid/radio/{slug}/"
                   f"{data.day}-{data.month}-{data.year}/lis")
            try:
                dados = json.loads(get_texto(url, timeout=30))
            except Exception as e:  # noqa: BLE001
                tentativas.append({"fonte": url,
                                   "resultado": f"erro {e}"[:160]})
                programas = []
                break
            url_usado = url
            itens = []
            resultado = dados.get("result") if isinstance(
                dados, dict) else None
            if isinstance(resultado, dict):
                for v in resultado.values():
                    if isinstance(v, list):
                        itens.extend(v)
            elif isinstance(resultado, list):
                itens = resultado
            for item in itens:
                if not isinstance(item, dict):
                    continue
                titulo = (item.get("name") or "").strip()
                data_txt = (item.get("date") or "").strip()
                if not titulo or not data_txt:
                    continue
                try:
                    local = datetime.strptime(
                        data_txt, "%Y-%m-%d %H:%M:%S")
                except ValueError:
                    continue
                ini = lisboa_para_utc(local.year, local.month,
                                      local.day, local.hour,
                                      local.minute)
                desc = re.sub(r"\s+", " ",
                              item.get("description") or "").strip()
                programas.append((ini, None, titulo, desc))
        if not programas:
            tentativas.append({"fonte": url_usado or slug,
                               "resultado": "sem programas"})
            continue
        programas.sort()
        fechados = []
        for i, (ini, _f, titulo, desc) in enumerate(programas):
            fim = programas[i + 1][0] if i + 1 < len(programas) \
                else ini + timedelta(hours=1)
            if fim - ini > timedelta(hours=6):
                fim = ini + timedelta(hours=6)
            fechados.append((ini, fim, titulo, desc))
        if aceitavel(fechados):
            return {"fonte": url_usado, "programas": fechados}
        tentativas.append({"fonte": url_usado,
                           "resultado": "grelha insuficiente"})
    return None


def fonte_grelha(nome, datas, tentativas):
    bases = GRELHA_BASES.get(nome)
    if not bases:
        return None
    for base in bases:
        achado = _grelha_base(base, datas, tentativas)
        if achado:
            return achado
    return None


def _grelha_base(base, datas, tentativas):
    template = {}
    url = base + "/ajax/programacao/getgrelha.aspx"
    for dia_js in range(7):
        dia = (dia_js + 6) % 7  # JS: 0=domingo; aqui 0=segunda
        try:
            corpo = get_texto(
                url, data=urllib.parse.urlencode(
                    {"dia": dia_js, "randval": "1"}).encode(),
                timeout=30)
        except Exception as e:  # noqa: BLE001
            tentativas.append({"fonte": f"{url} dia={dia_js}",
                               "resultado": f"erro {e}"[:160]})
            continue
        entradas = []
        for m in re.finditer(
                r"g-t-time'>(\d{1,2}:\d{2})<br\s*/?>(\d{1,2}:\d{2})"
                r"</div>(.*?)prg-title[^>]*>.*?"
                r"<a[^>]*>([^<]+)</a>(.*?)(?=g-t-time|</body|$)",
                corpo, re.S):
            ini = _hora(m.group(1))
            fim = _hora(m.group(2))
            titulo = htmlmod.unescape(m.group(4)).strip()
            resto = re.sub(r"<[^>]+>", " ", m.group(5) or "")
            resto = re.sub(r"\s+", " ", htmlmod.unescape(resto))
            desc = ""
            dm = re.search(r"^(?!No ar)([A-ZÀ-Ú][^0-9]{2,60}?)(?:\s|$)",
                           resto.strip())
            if dm and dm.group(1).strip().lower() != titulo.lower():
                desc = dm.group(1).strip()
            if ini and titulo:
                entradas.append((ini[0] * 60 + ini[1],
                                 (fim[0] * 60 + fim[1]) if fim else None,
                                 titulo, desc))
        if entradas:
            template[dia] = entradas
    if not template:
        tentativas.append({"fonte": url, "resultado": "sem grelha"})
        return None
    programas = expandir_template(template, datas)
    if aceitavel(programas):
        return {"fonte": url, "programas": programas}
    tentativas.append({"fonte": url,
                       "resultado": "grelha insuficiente"})
    return None


SPEC_RE = re.compile(
    r"(segunda|terca|quarta|quinta|sexta|sabado|domingo|dias uteis|"
    r"fim de semana|fins de semana|todos os dias|diariamente|"
    r"as sextas|sextas)", re.I)


def parse_pagina_programas(html_txt):
    """Parser de páginas de programas: especificações de dia e hora
    seguidas de título e descrição (padrão Bauer e genérico)."""
    linhas = texto_linhas(html_txt)
    template = {}
    i = 0
    while i < len(linhas):
        linha = linhas[i]
        baixa = sem_acentos(linha).lower()
        if not SPEC_RE.search(baixa) or not HORA_RE.search(linha):
            i += 1
            continue
        segmentos = [s.strip() for s in linha.split("|")]
        parsed = []
        ok = True
        for seg in segmentos:
            if "quinzenal" in sem_acentos(seg).lower():
                continue
            dias = dias_de(seg)
            horas = HORA_RE.findall(seg)
            if not dias or not horas:
                if parsed:
                    continue
                ok = False
                break
            ini = _hora(horas[0][0] + ":" + (horas[0][1] or "00"))
            fim = None
            if len(horas) >= 2:
                fim = _hora(horas[1][0] + ":" + (horas[1][1] or "00"))
            if ini:
                parsed.append((dias, ini, fim))
        if not ok or not parsed:
            i += 1
            continue
        if i + 1 >= len(linhas):
            break
        titulo = linhas[i + 1]
        if SPEC_RE.search(sem_acentos(titulo).lower()) and \
                HORA_RE.search(titulo):
            i += 1
            continue
        desc_partes = []
        j = i + 2
        while j < len(linhas) and len(desc_partes) < 3:
            prox = linhas[j]
            if SPEC_RE.search(sem_acentos(prox).lower()) and \
                    HORA_RE.search(prox):
                break
            if len(prox) > 12:
                desc_partes.append(prox)
            j += 1
        desc = " ".join(desc_partes)[:400]
        for dias, ini, fim in parsed:
            for d in dias:
                template.setdefault(d, []).append(
                    (ini[0] * 60 + ini[1],
                     (fim[0] * 60 + fim[1]) if fim else None,
                     titulo, desc))
        i = j
    return template


def parse_generico(html_txt):
    """Parser genérico: linhas com intervalo de horas e título,
    com dias da semana por secção quando existirem."""
    linhas = texto_linhas(html_txt)
    template = {}
    dias_actuais = set(range(7))
    for idx, linha in enumerate(linhas):
        baixa = sem_acentos(linha).lower()
        if len(linha) < 40 and SPEC_RE.search(baixa) and \
                not HORA_RE.search(linha):
            d = dias_de(linha)
            if d:
                dias_actuais = d
            continue
        m = re.search(r"(\d{1,2})[:h](\d{2})?\s*(?:-|–|—|a|às|as)\s*"
                      r"(\d{1,2})[:h](\d{2})?\s*[-–—:]?\s*(.*)$",
                      linha)
        if not m:
            continue
        ini = (int(m.group(1)) % 24, int(m.group(2) or 0))
        fim = (int(m.group(3)) % 24, int(m.group(4) or 0))
        titulo = m.group(5).strip(" -–—:")
        if not titulo and idx + 1 < len(linhas):
            titulo = linhas[idx + 1]
        if not titulo or len(titulo) < 3 or HORA_RE.fullmatch(
                titulo.strip()):
            continue
        dias = dias_de(linha) or dias_actuais
        for d in dias:
            template.setdefault(d, []).append(
                (ini[0] * 60 + ini[1], fim[0] * 60 + fim[1],
                 titulo, ""))
    return template


BAUER_DIAS = {
    "Rádio Cidade FM": "https://cidade.fm",
    "Rádio Comercial": "https://radiocomercial.pt",
    "Rádio M80": "https://m80.pt",
    "Rádio Smooth FM": "https://smoothfm.pt",
    "Rádio Amália": "https://www.radioamalia.pt",
    "batida.fm": "https://batida.fm",
}
DIAS_SLUGS = ["segunda-feira", "terca-feira", "quarta-feira",
              "quinta-feira", "sexta-feira", "sabado", "domingo"]


def fonte_bauer_dias(nome, datas, tentativas):
    base = BAUER_DIAS.get(nome)
    if not base:
        return None
    template = {}
    url_usado = ""
    for dia, slug in enumerate(DIAS_SLUGS):
        url = f"{base}/programas/{slug}"
        try:
            corpo = get_texto(url, timeout=25)
        except Exception as e:  # noqa: BLE001
            tentativas.append({"fonte": url,
                               "resultado": f"erro {e}"[:160]})
            continue
        entradas = []
        for m in re.finditer(
                r"grelha-hora[^>]*>\s*(\d{1,2})h(\d{2})?\s*(?:às|as|-)"
                r"\s*(\d{1,2})h(\d{2})?\s*</div>\s*"
                r"<div class=\"grelha-programa[^>]*>([^<]+)</div>\s*"
                r"<div class=\"grelha-animadores[^>]*>([^<]*)</div>",
                corpo):
            titulo = htmlmod.unescape(m.group(5)).strip()
            anim = htmlmod.unescape(m.group(6) or "").strip()
            if not titulo:
                continue
            entradas.append(
                (int(m.group(1)) % 24 * 60 + int(m.group(2) or 0),
                 int(m.group(3)) % 24 * 60 + int(m.group(4) or 0),
                 titulo, anim))
        if entradas:
            template[dia] = entradas
            url_usado = url
    if not template:
        tentativas.append({"fonte": base + "/programas",
                           "resultado": "sem grelha por dia"})
        return None
    programas = expandir_template(template, datas)
    horas = sum((p[1] - p[0]).total_seconds()
                for p in programas) / 3600
    if len(programas) >= 20 and horas >= 60:
        return {"fonte": url_usado, "programas": programas}
    tentativas.append({"fonte": url_usado,
                       "resultado": "grelha insuficiente"})
    return None


def fonte_novaera(nome, datas, tentativas):
    if nome != "Rádio Nova Era":
        return None
    url = "https://www.radionovaera.pt/programacao"
    try:
        corpo = get_texto(url, timeout=25)
    except Exception as e:  # noqa: BLE001
        tentativas.append({"fonte": url,
                           "resultado": f"erro {e}"[:160]})
        return None
    m = re.search(r'data-page="([^"]+)"', corpo)
    if not m:
        tentativas.append({"fonte": url,
                           "resultado": "sem JSON da grelha"})
        return None
    try:
        dados = json.loads(htmlmod.unescape(m.group(1)))
        grelha = dados["props"]["radio"]["schedule"]
    except Exception as e:  # noqa: BLE001
        tentativas.append({"fonte": url,
                           "resultado": f"JSON ilegível {e}"[:160]})
        return None
    template = {}
    for dia in range(7):  # d0 = segunda-feira
        entradas = []
        actual = None
        inicio = 0
        for hora in range(25):
            titulo = ""
            if hora < 24:
                titulo = (grelha.get(f"d{dia}h{hora}") or {}).get(
                    "title", "").strip()
            if titulo != actual:
                if actual:
                    entradas.append((inicio * 60, hora * 60,
                                     actual, ""))
                actual = titulo
                inicio = hora
        if entradas:
            template[dia] = entradas
    programas = expandir_template(template, datas)
    if aceitavel(programas):
        return {"fonte": url, "programas": programas}
    tentativas.append({"fonte": url,
                       "resultado": "grelha insuficiente"})
    return None


def fonte_paginas(nome, datas, tentativas):
    urls = []
    if nome in BAUER_PAGINAS:
        urls.append(BAUER_PAGINAS[nome])
    for base in SITIOS.get(nome, []):
        for caminho in CAMINHOS:
            urls.append(base.rstrip("/") + caminho)
    for url in urls:
        try:
            corpo = get_texto(url, timeout=25)
        except Exception as e:  # noqa: BLE001
            tentativas.append({"fonte": url,
                               "resultado": f"erro {e}"[:160]})
            continue
        for parser in (parse_pagina_programas, parse_generico):
            template = parser(corpo)
            if not template:
                continue
            programas = expandir_template(template, datas)
            if aceitavel(programas):
                return {"fonte": url, "programas": programas}
        tentativas.append({"fonte": url,
                           "resultado": "sem grelha legível"})
    return None


def programas_genericos():
    hoje = hoje_lisboa()
    inicio = lisboa_para_utc(hoje.year, hoje.month, hoje.day,
                             0, 0) - timedelta(days=1)
    programas = []
    for k in range(8 * 24):
        ini = inicio + timedelta(hours=k)
        programas.append((ini, ini + timedelta(hours=1),
                          TITULO_GENERICO, ""))
    return programas


# ---------- logótipos ----------

def _logo_valido(dados):
    try:
        from PIL import Image
        im = Image.open(io.BytesIO(dados)).convert("RGBA")
    except Exception:  # noqa: BLE001
        return None
    if im.width < 32 or im.height < 32:
        return None
    px = im.getdata()
    opacos = 0
    coloridos = 0
    for r, g, b, a in px:
        if a < 40:
            continue
        opacos += 1
        if max(r, g, b) - min(r, g, b) > 30:
            coloridos += 1
    if opacos == 0:
        return None
    return im, coloridos / opacos


def _guardar_logo(im, destino):
    from PIL import Image
    caixa = im.getbbox()
    if caixa:
        im = im.crop(caixa)
    if im.width > 512:
        im = im.resize((512, round(im.height * 512 / im.width)),
                       Image.LANCZOS)
    os.makedirs(os.path.dirname(destino), exist_ok=True)
    im.save(destino, "PNG")


def obter_logo(radio, logos_dir, tentativas):
    cid = id_radio(radio["nome"])
    destino = os.path.join(logos_dir, "original", cid + ".png")
    # Construção diária nunca cria nem substitui logótipos
    # guardados: logótipo existente fica como está; em falta,
    # o canal sai sem ícone e a falta regista-se para criação
    # pelo Muse fora da construção diária.
    if os.path.exists(destino):
        return {"ficheiro": cid + ".png", "fonte": "guardado",
                "pasta": "original"}
    tentativas.append({"fonte": destino,
                       "resultado": "logótipo em falta: criação "
                                    "fora da construção diária"})
    return None
    candidatos = []
    for base in SITIOS.get(radio["nome"], []) + \
            ([BAUER_PAGINAS[radio["nome"]].rsplit("/", 1)[0]]
             if radio["nome"] in BAUER_PAGINAS else []) + \
            (GRELHA_BASES[radio["nome"]][:1]
             if radio["nome"] in GRELHA_BASES else []) + \
            (["https://www.rtp.pt"] if radio["nome"] in RTP_SLUGS
             else []):
        try:
            corpo = get_texto(base, timeout=25)
        except Exception:  # noqa: BLE001
            continue
        for padrao in (r'rel="apple-touch-icon[^>]*href="([^"]+)"',
                       r'property="og:image"[^>]*content="([^"]+)"',
                       r'<img[^>]*(?:logo|Logo)[^>]*src="([^"]+)"'):
            for m in re.finditer(padrao, corpo):
                candidatos.append(urllib.parse.urljoin(base,
                                                       m.group(1)))
        break
    if radio.get("logo_m3upt"):
        candidatos.append(radio["logo_m3upt"])
        if radio["logo_m3upt"].endswith(".avif"):
            candidatos.append(radio["logo_m3upt"][:-5] + ".png")
    vistos = set()
    monocromatico = None
    for url in candidatos:
        if url in vistos:
            continue
        vistos.add(url)
        try:
            dados = get(url, timeout=30)
        except Exception as e:  # noqa: BLE001
            tentativas.append({"fonte": url,
                               "resultado": f"logo erro {e}"[:160]})
            continue
        valido = _logo_valido(dados)
        if not valido:
            continue
        im, ratio = valido
        if ratio < 0.02:
            tentativas.append({"fonte": url,
                               "resultado": "logo sem cor"})
            if monocromatico is None:
                monocromatico = (im, url)
            continue
        _guardar_logo(im, destino)
        return {"ficheiro": cid + ".png", "fonte": url,
                "pasta": "original"}
    if monocromatico is not None:
        _guardar_logo(monocromatico[0], destino)
        return {"ficheiro": cid + ".png",
                "fonte": monocromatico[1], "pasta": "original",
                "monocromatico": True}
    if os.path.exists(destino):
        return {"ficheiro": cid + ".png", "fonte": "guardado",
                "pasta": "original"}
    return None


# ---------- construção ----------

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--epg", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--stats", required=True)
    ap.add_argument("--estado", required=True)
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--logos-dir", required=True)
    ap.add_argument("--existentes-epg", default=None,
                    help="EPG publicado com programas das "
                         "Antena 1, 2 e 3 para recurso de "
                         "grelha real (ficheiro M3UPT)")
    args = ap.parse_args()

    hoje = hoje_lisboa()
    datas = [hoje + timedelta(days=d) for d in range(-1, 4)]
    radios = ler_radios_m3upt()
    if len(radios) < 50:
        raise RuntimeError(f"lista M3UPT com {len(radios)} rádios")

    # programas existentes das Antena 1, 2 e 3 no candidato e,
    # no ficheiro M3UPT, no EPG único publicado
    canais_existentes = set()
    with gzip.open(args.epg, "rb") as f:
        for _ev, el in ET.iterparse(f, events=("end",)):
            if el.tag == "channel":
                canais_existentes.add(el.get("id"))
                el.clear()
            elif el.tag == "programme":
                el.clear()
    existentes = programas_existentes_de(
        args.epg, set(IDS_EXISTENTES.values()))
    for cid, progs in programas_existentes_de(
            args.existentes_epg,
            set(IDS_EXISTENTES.values())).items():
        if len(progs) > len(existentes.get(cid, [])):
            existentes[cid] = progs

    estado = []
    canais_novos = {}       # cid -> (nome, logo|None)
    programas_novos = {}    # cid -> [(ini, fim, titulo, desc)]
    substituicoes = {}      # cid existente -> programas novos
    manifest = {}
    if os.path.exists(args.manifest):
        manifest = json.load(open(args.manifest, encoding="utf-8"))

    def processar(radio):
        nome = radio["nome"]
        cid = id_radio(nome)
        tentativas = []
        if nome in NAO_PT:
            return {"nome": nome, "id": cid, "estado": "fora-nao-pt",
                    "fonte": "", "programas": 0, "logo": None,
                    "tentativas": [], "_programas": []}
        achado = None
        for fonte_fn in (fonte_rtp, fonte_grelha, fonte_bauer_dias,
                         fonte_novaera, fonte_paginas):
            try:
                achado = fonte_fn(nome, datas, tentativas)
            except Exception as e:  # noqa: BLE001
                tentativas.append(
                    {"fonte": fonte_fn.__name__,
                     "resultado": f"erro {e}"[:160]})
                achado = None
            if achado:
                break
        de_existentes = False
        if achado:
            programas = achado["programas"]
            fonte = achado["fonte"]
            tipo = "real"
        elif cid in existentes and len(existentes[cid]) >= 20:
            programas = existentes[cid]
            de_existentes = True
            fonte = "EPG único (operadoras)"
            tipo = "real"
        else:
            programas = programas_genericos()
            fonte = ""
            tipo = "generico"
        logo = None
        if tipo == "real":
            logo = obter_logo(radio, args.logos_dir, tentativas)
        return {
            "nome": nome, "id": cid, "estado": tipo,
            "fonte": fonte,
            "programas": len(programas),
            "titulos_distintos": len({p[2] for p in programas}),
            "logo": logo, "tentativas": tentativas[:12],
            "_programas": programas,
            "_de_existentes": de_existentes,
        }

    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=10) as ex:
        resultados = list(ex.map(processar, radios))
    for res in resultados:
        programas = res.pop("_programas")
        de_existentes = res.pop("_de_existentes", False)
        nome, cid, tipo, logo = (res["nome"], res["id"],
                                 res["estado"], res["logo"])
        if tipo == "real" and logo:
            manifest[cid] = {
                "ficheiro": logo["ficheiro"],
                "origem": "original-radio",
                "fonte": logo["fonte"],
                "metodo": "",
                "canonico": "",
                "nota": "logótipo oficial colorido da estação "
                        "em logos/original",
                "nome_texto": "",
            }
        if tipo == "fora-nao-pt":
            estado.append(res)
            continue
        if cid in canais_existentes:
            # programas vindos do próprio ficheiro ficam como
            # estão, com todos os elementos; os novos só
            # substituem perante grelha recolhida na fonte
            substituicoes[cid] = {
                "nome": nome, "logo": logo,
                "programas": None if de_existentes else programas,
                "tipo": tipo}
        else:
            if cid in canais_novos:
                cid = cid.replace(".pt", ".Radio.pt")
                res["id"] = cid
            canais_novos[cid] = (nome, logo)
            programas_novos[cid] = programas
        estado.append(res)

    def canal_xml(cid, nome, logo):
        partes = [f'<channel id="{escape(cid, {chr(34): "&quot;"})}">'
                  f"<display-name>{escape(nome)}</display-name>"]
        if logo:
            partes.append(
                f'<icon src="{RAW}logos/original/'
                f'{logo["ficheiro"]}" />')
        partes.append("</channel>")
        return "".join(partes).encode("utf-8") + b"\n"

    def programa_xml(cid, ini, fim, titulo, desc):
        partes = [f'<programme start="{fmt(ini)}" '
                  f'stop="{fmt(fim)}" channel="{cid}">',
                  f'<title lang="pt">{escape(titulo)}</title>']
        if desc:
            partes.append(f'<desc lang="pt">{escape(desc)}</desc>')
        partes.append("<category>Rádio</category></programme>")
        return "".join(partes).encode("utf-8") + b"\n"

    tmp = args.out + ".tmp"
    with gzip.open(args.epg, "rb") as fin, \
            gzip.open(tmp, "wb", compresslevel=9) as fout:
        fout.write(b"<?xml version='1.0' encoding='utf-8'?>\n")
        ctx = ET.iterparse(fin, events=("start", "end"))
        aberto = False
        canais_escritos = False
        for ev, el in ctx:
            if ev == "start" and el.tag == "tv" and not aberto:
                attrs = "".join(
                    f' {k}="{ET._escape_attrib(v)}"'
                    for k, v in el.attrib.items())
                fout.write(f"<tv{attrs}>\n".encode("utf-8"))
                aberto = True
            elif ev == "end" and el.tag == "channel":
                cid = el.get("id")
                if cid in substituicoes:
                    sub = substituicoes[cid]
                    # alias com o nome exacto da lista M3UPT
                    nomes = [d.text for d in
                             el.findall("display-name")]
                    if sub["nome"] not in nomes:
                        alias = ET.Element("display-name")
                        alias.text = sub["nome"]
                        el.append(alias)
                    if sub["logo"]:
                        for ic in el.findall("icon"):
                            el.remove(ic)
                        ic = ET.SubElement(el, "icon")
                        ic.set("src", RAW + "logos/original/" +
                               sub["logo"]["ficheiro"])
                fout.write(ET.tostring(el, encoding="utf-8") + b"\n")
                el.clear()
            elif ev == "end" and el.tag == "programme":
                if not canais_escritos:
                    for cid, (nome, logo) in canais_novos.items():
                        fout.write(canal_xml(cid, nome, logo))
                    canais_escritos = True
                cid = el.get("channel")
                sub = substituicoes.get(cid)
                if sub and sub["programas"] is not None:
                    el.clear()
                    continue  # substituído pelos programas novos
                fout.write(ET.tostring(el, encoding="utf-8") + b"\n")
                el.clear()
        if not canais_escritos:
            for cid, (nome, logo) in canais_novos.items():
                fout.write(canal_xml(cid, nome, logo))
        for cid, sub in substituicoes.items():
            if sub["programas"]:
                for p in sub["programas"]:
                    fout.write(programa_xml(cid, *p))
        for cid, programas in programas_novos.items():
            for p in programas:
                fout.write(programa_xml(cid, *p))
        fout.write(b"</tv>\n")
    os.replace(tmp, args.out)

    with open(args.manifest, "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=1)

    totais = {
        "radios_m3upt": len(radios),
        "com_grelha_real": sum(1 for e in estado
                               if e["estado"] == "real"),
        "com_blocos_genericos": sum(1 for e in estado
                                    if e["estado"] == "generico"),
        "fora_nao_pt": sum(1 for e in estado
                           if e["estado"] == "fora-nao-pt"),
        "com_logotipo": sum(1 for e in estado if e["logo"]),
        "programas_reais": sum(e["programas"] for e in estado
                               if e["estado"] == "real"),
        "programas_genericos": sum(e["programas"] for e in estado
                                   if e["estado"] == "generico"),
    }
    registo = {"gerado_em": datetime.now(timezone.utc).isoformat(),
               "totais": totais, "radios": estado}
    for caminho in (args.stats, args.estado):
        with open(caminho, "w", encoding="utf-8") as f:
            json.dump(registo, f, ensure_ascii=False, indent=1)
    print(json.dumps(totais, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
