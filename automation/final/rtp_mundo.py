#!/usr/bin/env python3
"""RTP Mundo no EPG único com a fonte M3UPT.

Decisão de 2026-12-20: a grelha do canal RTP.Internacional.pt
vem da fonte M3UPT (canal RTPMundo.pt do guia
epg-m3upt.xml.gz). Mudam só os programas: identificador, nome
de exibição e logótipo branco guardado em
logos/vodafone/RTP.Internacional.pt.png ficam intactos, com o
elemento do canal escrito tal como está no ficheiro de
entrada. Nos programas ficam só os elementos com uso no
TiviMate: title, sub-title, desc, category, episode-num,
date e rating; a imagem de programa da fonte sai na
integração e o espaço não separável limpa-se dos textos.

Prevalência da grelha oficial: a grelha oficial RTP recolhida
da página mundo.rtp.pt/programacao-tv para 20 e 21 de
Dezembro de 2026 está registada neste módulo (OFICIAL) e
prevalece sobre a M3UPT nas janelas de emissão desses dias
(06:00 a 06:00, Europe/Lisbon), em especial na noite do
dia 21, onde a M3UPT traz uma revisão anterior. Fora dessas
janelas manda a M3UPT. Perante falha da fonte M3UPT, o canal
fica como está e a falha regista-se nas estatísticas, sem
falhar a etapa.

Uso: rtp_mundo.py --epg <epg.xml.gz> --out <saida.xml.gz>
--stats <stats.json>.
"""
import argparse
import gzip
import html
import io
import json
import re
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

CID = "RTP.Internacional.pt"
NOME = "RTP Mundo"
ICONE = ("https://raw.githubusercontent.com/riverpso/epg/main/"
         "logos/vodafone/RTP.Internacional.pt.png")
FONTE_CID = "RTPMundo.pt"
M3UPT_URL = ("https://raw.githubusercontent.com/LITUATUI/"
             "M3UPT/main/EPG/epg-m3upt.xml.gz")
ELEMENTOS_TIVIMATE = {"title", "sub-title", "desc", "category",
                      "episode-num", "date", "rating"}
LISBOA = ZoneInfo("Europe/Lisbon")

# Grelha oficial RTP recolhida a 2026-12-20 da página
# mundo.rtp.pt/programacao-tv: por dia de emissão, lista de
# [hora de início, título, resumo]. Horas anteriores às 06:00
# pertencem ao dia de calendário seguinte.
OFICIAL = {
 "2026-12-20": [
  [
   "06:00",
   "Conta um Conto",
   "Um presente de Natal recheado de contos cheios de magia, bondade e gentileza"
  ],
  [
   "06:09",
   "ExperimentArte",
   "A Beatriz Frazão dá-te dicas para experimentares... com arte!"
  ],
  [
   "06:20",
   "Radar XS",
   "Toda a informação do mundo graúdo trocada por miúdos!"
  ],
  [
   "06:29",
   "Faça Chuva Faça Sol",
   "10 temporada do programa que nos abre horizontes para uma nova visão do mundo rural e da economia de futuro"
  ],
  [
   "07:00",
   "Bom Dia Portugal Fim de Semana",
   "E porque é de manhã que começa o dia, então inicie-o na nossa companhia!"
  ],
  [
   "10:30",
   "Eucaristia Dominical",
   "Lisboa: IV Domingo do Advento"
  ],
  [
   "11:31",
   "Tradição Z",
   "Lara Lopes percorre o país à procura de jovens que mantêm vivas ou reinventam as nossas tradições"
  ],
  [
   "12:03",
   "Fotobox",
   "Um magazine sobre fotografia, da autoria de Luiz Carvalho"
  ],
  [
   "12:15",
   "Janela Indiscreta",
   "O seu programa de cinema com Mário Augusto!"
  ],
  [
   "12:58",
   "Jornal da Tarde",
   "Assim que a tarde começa, já temos para si as notícias do dia"
  ],
  [
   "14:05",
   "Portugueses pelo Mundo - Comunidades",
   "Buenos Aires"
  ],
  [
   "14:41",
   "Taskmaster",
   "Carolina Carvalho"
  ],
  [
   "16:29",
   "Domingo Há Desgarrada",
   "Vamos celebrar os tradicionais cantares ao desafio, um símbolo da cultura popular portuguesa"
  ],
  [
   "19:58",
   "Telejornal",
   "A mais rigorosa seleção de notícias, todos os dias às 20h00"
  ],
  [
   "21:02",
   "The Voice Portugal",
   "The Voice Portugal, o programa onde só a voz importa"
  ],
  [
   "23:17",
   "Fotobox",
   "Um magazine sobre fotografia, da autoria de Luiz Carvalho"
  ],
  [
   "23:30",
   "A Essência",
   "O vinho português e o seu mercado"
  ],
  [
   "23:42",
   "Hora de Agir",
   "COP31 - Cimeira do Clima em Antalya, na Turquia"
  ],
  [
   "23:57",
   "24 Horas",
   "O essencial da informação à meia-noite e as primeiras páginas dos jornais com análise em antena."
  ],
  [
   "01:00",
   "Notícias do Atlântico",
   "A aproximação da diáspora com origem nas regiões autónomas dos Açores e da Madeira, com os assuntos que marcam a atualidade destas ilhas."
  ],
  [
   "02:02",
   "Ruído",
   "Segunda temporada da série de Bruno Nogueira"
  ],
  [
   "02:34",
   "Enter - Tecnologia Para Todos",
   "Sérgio Magno apresenta-nos reportagens com o melhor da tecnologia em Portugal e no Mundo"
  ],
  [
   "02:45",
   "Cidade de Heróis",
   "Da Independência ao Sismo"
  ],
  [
   "03:16",
   "Rumos",
   "Fábio Monteiro"
  ],
  [
   "03:49",
   "Eurodeputados",
   "Os grandes temas que preocupam os cidadãos europeus em debate, semanalmente."
  ],
  [
   "04:20",
   "Sociedade Civil",
   "Campeões"
  ],
  [
   "05:25",
   "Hora dos Portugueses",
   "A portugalidade sob diferentes olhares."
  ]
 ],
 "2026-12-21": [
  [
   "06:00",
   "Bom Dia Portugal",
   "E porque é de manhã que começa o dia, então inicie-o na nossa companhia!"
  ],
  [
   "10:00",
   "Praça da Alegria",
   "Otimismo, entusiasmo e muita energia nas manhãs de Portugal!"
  ],
  [
   "12:58",
   "Jornal da Tarde",
   "Assim que a tarde começa, já temos para si as notícias do dia"
  ],
  [
   "14:25",
   "Bem-vindos a Beirais",
   "Quando não podes voltar a falhar, o sucesso é o único caminho possível"
  ],
  [
   "15:01",
   "Bem-vindos a Beirais",
   "Quando não podes voltar a falhar, o sucesso é o único caminho possível"
  ],
  [
   "15:51",
   "Negócio Fechado",
   "Especial Natal"
  ],
  [
   "16:45",
   "Agarra-me Se Puderes",
   "O novo concurso da RTP com apresentação de José Pedro Vasconcelos"
  ],
  [
   "17:33",
   "Portugal em Rede",
   "Programa de informação centrado no país e nas regiões, com Sandra Fernandes Pereira"
  ],
  [
   "19:07",
   "O Preço Certo",
   "No \"Preço Certo\", as emoções são garantidas!"
  ],
  [
   "19:58",
   "Telejornal",
   "A mais rigorosa seleção de notícias, todos os dias às 20h00"
  ],
  [
   "21:01",
   "Joker",
   "Especial"
  ],
  [
   "22:00",
   "Programa Cautelar",
   "Pedro Fernandes, Carolina Deslandes, Bárbara Tinoco, Isabél Zuua"
  ],
  [
   "22:47",
   "15 Segundos de Fama",
   "Tendências e aos fenómenos da cultura pop, com a moderação de Tiago Ribeiro"
  ],
  [
   "23:33",
   "Esta Língua Que Nos Une - Compacto",
   "Compacto da semana de Esta Língua Que Nos Une, com Marco Neves"
  ],
  [
   "23:57",
   "24 Horas",
   "O essencial da informação à meia-noite e as primeiras páginas dos jornais com análise em antena."
  ],
  [
   "01:00",
   "Notícias do Atlântico",
   "A aproximação da diáspora com origem nas regiões autónomas dos Açores e da Madeira, com os assuntos que marcam a atualidade destas ilhas."
  ],
  [
   "02:02",
   "Bem-vindos a Beirais",
   "Quando não podes voltar a falhar, o sucesso é o único caminho possível"
  ],
  [
   "02:38",
   "Bem-vindos a Beirais",
   "Quando não podes voltar a falhar, o sucesso é o único caminho possível"
  ],
  [
   "03:29",
   "Joker",
   "Especial"
  ],
  [
   "04:27",
   "Sociedade Civil",
   "Teatro"
  ],
  [
   "05:30",
   "Faça Chuva Faça Sol",
   "10 temporada do programa que nos abre horizontes para uma nova visão do mundo rural e da economia de futuro"
  ]
 ]
}


def descarregar(url):
    ultimo = None
    for tentativa in range(3):
        try:
            req = urllib.request.Request(
                url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=120) as r:
                return r.read()
        except Exception as exc:  # noqa: BLE001
            ultimo = exc
            import time
            time.sleep(5 * (tentativa + 1))
    raise ultimo


def fmt(dt_utc):
    return dt_utc.strftime("%Y%m%d%H%M%S +0000")


def limpa(s):
    s = html.unescape(s or "").replace("\u00a0", " ")
    return re.sub(r"\s+", " ", s).strip()


def ler_instante(valor):
    m = re.match(r"(\d{14})\s*([+-]\d{4})?", valor or "")
    if not m:
        return None
    base = datetime.strptime(m.group(1), "%Y%m%d%H%M%S")
    sinal = m.group(2) or "+0000"
    delta = timedelta(hours=int(sinal[1:3]),
                      minutes=int(sinal[3:5]))
    if sinal[0] == "-":
        delta = -delta
    return (base - delta).replace(tzinfo=timezone.utc)


def programas_m3upt(stats):
    bruto = descarregar(M3UPT_URL)
    programas = []
    fluxo = gzip.GzipFile(fileobj=io.BytesIO(bruto))
    for _ev, el in ET.iterparse(fluxo, events=("end",)):
        if el.tag != "programme":
            continue
        if el.get("channel") == FONTE_CID:
            inicio = ler_instante(el.get("start"))
            fim = ler_instante(el.get("stop"))
            titulo = limpa(el.findtext("title"))
            if inicio and fim and fim > inicio and titulo:
                programas.append({
                    "inicio": inicio, "fim": fim,
                    "titulo": titulo,
                    "desc": limpa(el.findtext("desc")),
                    "origem": "m3upt"})
        el.clear()
    if not programas:
        raise ValueError("fonte M3UPT sem programas RTPMundo.pt")
    stats["fonte"] = "M3UPT epg-m3upt.xml.gz RTPMundo.pt"
    stats["programas_m3upt"] = len(programas)
    return programas


def janelas_oficiais():
    janelas = []
    for dia_txt, itens in OFICIAL.items():
        dia = datetime.strptime(dia_txt, "%Y-%m-%d").date()
        abertura = datetime(dia.year, dia.month, dia.day, 6, 0,
                            tzinfo=LISBOA)
        fecho = abertura + timedelta(days=1)
        programas = []
        for hora, titulo, resumo in itens:
            h, m = (int(x) for x in hora.split(":"))
            data = dia if h >= 6 else dia + timedelta(days=1)
            inicio = datetime(data.year, data.month, data.day,
                              h, m, tzinfo=LISBOA)
            programas.append({"inicio": inicio.astimezone(
                timezone.utc), "titulo": limpa(titulo),
                "desc": limpa(resumo), "origem": "oficial"})
        programas.sort(key=lambda p: p["inicio"])
        for i, p in enumerate(programas):
            p["fim"] = (programas[i + 1]["inicio"]
                        if i + 1 < len(programas)
                        else fecho.astimezone(timezone.utc))
        janelas.append((abertura.astimezone(timezone.utc),
                        fecho.astimezone(timezone.utc), programas))
    return janelas


def fundir(m3upt, stats):
    finais = list(m3upt)
    substituidos = 0
    for abertura, fecho, oficiais in janelas_oficiais():
        restantes = []
        for p in finais:
            if abertura <= p["inicio"] < fecho:
                substituidos += 1
            else:
                restantes.append(p)
        restantes.extend(oficiais)
        finais = restantes
    stats["oficial_dias"] = sorted(OFICIAL)
    stats["substituidos_pela_oficial"] = substituidos
    finais.sort(key=lambda p: p["inicio"])
    limpos = []
    ultimo_fim = None
    for p in finais:
        if ultimo_fim is not None and p["inicio"] < ultimo_fim:
            continue
        limpos.append(p)
        ultimo_fim = p["fim"]
    return limpos


def elemento_programa(p):
    pr = ET.Element("programme", {
        "start": fmt(p["inicio"]), "stop": fmt(p["fim"]),
        "channel": CID})
    t = ET.SubElement(pr, "title", {"lang": "pt"})
    t.text = p["titulo"]
    if p.get("desc"):
        d = ET.SubElement(pr, "desc", {"lang": "pt"})
        d.text = p["desc"]
    for filho in list(pr):
        if filho.tag not in ELEMENTOS_TIVIMATE:
            pr.remove(filho)
    return pr


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--epg", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--stats", default="")
    args = ap.parse_args()

    stats = {"canal": CID, "fonte": "", "programas": 0,
             "com_resumo": 0, "programas_m3upt": 0,
             "oficial_dias": [],
             "substituidos_pela_oficial": 0, "falhas": []}
    programas = []
    try:
        programas = fundir(programas_m3upt(stats), stats)
    except Exception as exc:  # noqa: BLE001
        stats["falhas"].append(f"programas_m3upt: {exc}")
    stats["programas"] = len(programas)
    stats["com_resumo"] = sum(1 for p in programas if p.get("desc"))
    if programas:
        stats["janela"] = [fmt(programas[0]["inicio"]),
                           fmt(programas[-1]["fim"])]

    # canal de recurso, só perante ausência no ficheiro de
    # entrada: identificador, nome e icon actuais
    canal_recurso = ET.Element("channel", {"id": CID})
    dn = ET.SubElement(canal_recurso, "display-name")
    dn.text = NOME
    ET.SubElement(canal_recurso, "icon", {"src": ICONE})

    with gzip.open(args.epg, "rb") as fin, \
            gzip.open(args.out, "wb", compresslevel=9) as fout:
        fout.write(b'<?xml version="1.0" encoding="UTF-8"?>\n')
        fout.write(b'<tv generator-info-name="EPG">\n')
        canais_escritos = False
        canal_existente = False
        for _ev, el in ET.iterparse(fin, events=("end",)):
            if el.tag == "channel":
                if el.get("id") == CID:
                    canal_existente = True
                # o elemento do canal escreve-se tal como está:
                # identificador, nome e logótipo não mudam
                fout.write(ET.tostring(el, encoding="utf-8"))
                fout.write(b"\n")
                el.clear()
            elif el.tag == "programme":
                if not canais_escritos:
                    if programas and not canal_existente:
                        fout.write(ET.tostring(
                            canal_recurso, encoding="utf-8"))
                        fout.write(b"\n")
                    canais_escritos = True
                if programas and el.get("channel") == CID:
                    el.clear()
                    continue
                fout.write(ET.tostring(el, encoding="utf-8"))
                fout.write(b"\n")
                el.clear()
        if not canais_escritos and programas \
                and not canal_existente:
            fout.write(ET.tostring(
                canal_recurso, encoding="utf-8"))
            fout.write(b"\n")
        for p in programas:
            fout.write(ET.tostring(
                elemento_programa(p), encoding="utf-8"))
            fout.write(b"\n")
        fout.write(b"</tv>\n")

    if args.stats:
        with open(args.stats, "w", encoding="utf-8") as f:
            json.dump(stats, f, ensure_ascii=False, indent=1)
    print(json.dumps(stats, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
