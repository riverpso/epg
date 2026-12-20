#!/usr/bin/env python3
"""RTP Mundo no EPG único com a grelha oficial da RTP.

Regra de conteúdo: o canal RTP Mundo mantém o identificador e
o nome de exibição actuais do EPG único, RTP.Internacional.pt
e «RTP Mundo», e o logótipo branco guardado em
logos/vodafone/RTP.Internacional.pt.png. Mudam só os
programas: a grelha vem do JSON oficial da RTP
(www.rtp.pt/EPG/json/rtp-channels-page/list-grid/tv/5), região
de Lisboa, convertida para XMLTV. Nos programas ficam só os
elementos com uso no TiviMate: title, sub-title, desc,
category, episode-num, date e rating; a fonte oficial traz
título, série, resumo, número de episódio no endereço do
programa e classificação etária nos símbolos. Sem imagem de
programa. Perante falha da fonte oficial, o canal fica como
está e a falha regista-se nas estatísticas, sem falhar a
etapa.

Uso: rtp_mundo.py --epg <epg.xml.gz> --out <saida.xml.gz>
--stats <stats.json>.
"""
import argparse
import gzip
import html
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
RTP_URL = ("https://www.rtp.pt/EPG/json/rtp-channels-page/"
           "list-grid/tv/5/{data}/lis")
DIAS_ATRAS = 1
DIAS_FRENTE = 7
ELEMENTOS_TIVIMATE = {"title", "sub-title", "desc", "category",
                      "episode-num", "date", "rating"}
LISBOA = ZoneInfo("Europe/Lisbon")


def descarregar(url):
    ultimo = None
    for tentativa in range(3):
        try:
            req = urllib.request.Request(
                url, headers={"User-Agent": "Mozilla/5.0",
                              "Referer": "https://www.rtp.pt/"})
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.read()
        except Exception as exc:  # noqa: BLE001
            ultimo = exc
            import time
            time.sleep(5 * (tentativa + 1))
    raise ultimo


def fmt(dt_utc):
    return dt_utc.strftime("%Y%m%d%H%M%S +0000")


def limpa(s):
    return re.sub(r"\s+", " ", html.unescape(s or "")).strip()


def classificacao(simbolos):
    for s in simbolos or []:
        desc = limpa(s.get("symbol_description"))
        m = re.search(r"\bM/(\d{1,2})\b", desc) or re.search(
            r"Maiores de (\d{1,2})", desc)
        if m:
            return f"M/{m.group(1)}"
        if desc == "Todos":
            return "Todos"
    return ""


def programas_rtp(stats):
    """Grelha do JSON oficial da RTP, canal 5, região lis."""
    hoje = datetime.now(LISBOA).date()
    programas = []
    dias_ok = 0
    for delta in range(-DIAS_ATRAS, DIAS_FRENTE):
        data = hoje + timedelta(days=delta)
        rotulo = f"{data.day}-{data.month}-{data.year}"
        try:
            bruto = descarregar(RTP_URL.format(data=rotulo))
            dados = json.loads(bruto.decode("utf-8", "replace"))
            itens = []
            for grupo in (dados.get("result") or {}).values():
                if isinstance(grupo, list):
                    itens.extend(grupo)
        except Exception as exc:  # noqa: BLE001
            stats["falhas"].append(f"{rotulo}: {exc}")
            continue
        dia = []
        for item in itens:
            titulo = limpa(item.get("name"))
            if not titulo:
                continue
            try:
                inicio = datetime.strptime(
                    limpa(item.get("date")),
                    "%Y-%m-%d %H:%M:%S").replace(tzinfo=LISBOA)
            except Exception:  # noqa: BLE001
                continue
            serie = limpa(item.get("series"))
            mep = re.search(r"/e(\d+)\b", item.get("url") or "")
            dia.append({
                "titulo": titulo,
                "subtitulo": serie if serie and
                serie != titulo else "",
                "desc": limpa(item.get("description")),
                "episodio": int(mep.group(1)) if mep else None,
                "classificacao": classificacao(
                    item.get("symbols")),
                "inicio": inicio,
            })
        if dia:
            dias_ok += 1
        dia.sort(key=lambda p: p["inicio"])
        for i, p in enumerate(dia):
            fim = dia[i + 1]["inicio"] if i + 1 < len(dia) \
                else p["inicio"] + timedelta(minutes=30)
            if fim <= p["inicio"]:
                fim = p["inicio"] + timedelta(minutes=30)
            programas.append({**p, "fim": fim})
    if not programas:
        raise ValueError("JSON oficial da RTP sem programas lidos")
    stats["fonte"] = "rtp.pt/EPG canal 5 lis"
    stats["dias_com_programas"] = dias_ok
    return programas


def elemento_programa(p):
    pr = ET.Element("programme", {
        "start": fmt(p["inicio"].astimezone(timezone.utc)),
        "stop": fmt(p["fim"].astimezone(timezone.utc)),
        "channel": CID})
    t = ET.SubElement(pr, "title", {"lang": "pt"})
    t.text = p["titulo"]
    if p.get("subtitulo"):
        st = ET.SubElement(pr, "sub-title", {"lang": "pt"})
        st.text = p["subtitulo"]
    if p.get("desc"):
        d = ET.SubElement(pr, "desc", {"lang": "pt"})
        d.text = p["desc"]
    if p.get("episodio"):
        en = ET.SubElement(pr, "episode-num",
                           {"system": "xmltv_ns"})
        en.text = f".{p['episodio'] - 1}.0/1"
    if p.get("classificacao"):
        ra = ET.SubElement(pr, "rating", {"system": "PT"})
        va = ET.SubElement(ra, "value")
        va.text = p["classificacao"]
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
             "com_resumo": 0, "com_subtitulo": 0,
             "com_episodio": 0, "com_classificacao": 0,
             "dias_com_programas": 0, "falhas": []}
    programas = []
    try:
        programas = programas_rtp(stats)
    except Exception as exc:  # noqa: BLE001
        stats["falhas"].append(f"programas_rtp: {exc}")
    programas.sort(key=lambda p: p["inicio"])
    limpos = []
    ultimo_fim = None
    for p in programas:
        if ultimo_fim is not None and p["inicio"] < ultimo_fim:
            continue
        limpos.append(p)
        ultimo_fim = p["fim"]
    programas = limpos
    stats["programas"] = len(programas)
    stats["com_resumo"] = sum(1 for p in programas if p.get("desc"))
    stats["com_subtitulo"] = sum(
        1 for p in programas if p.get("subtitulo"))
    stats["com_episodio"] = sum(
        1 for p in programas if p.get("episodio"))
    stats["com_classificacao"] = sum(
        1 for p in programas if p.get("classificacao"))
    if programas:
        stats["janela"] = [
            fmt(programas[0]["inicio"].astimezone(timezone.utc)),
            fmt(programas[-1]["fim"].astimezone(timezone.utc))]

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
                # identificador, nome e icon não mudam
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
