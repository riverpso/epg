#!/usr/bin/env python3
"""TVI Ficção no EPG único.

Regra de conteúdo: o canal TVI Ficção entra no EPG único com o
identificador TVIFiccao.pt, para casar com a lista M3UPT, nome
de exibição «TVI Ficção» e logótipo branco convertido no estilo
Vodafone, guardado em logos/vodafone/TVIFiccao.pt.png.

A grelha vem das páginas de guia do sítio da TVI
(tvi.iol.pt/emissao/dia/tvificcao), convertidas para XMLTV com
título, resumo e categoria onde a fonte os traz. Perante falha
da fonte oficial, a grelha vem da página de programação
televisao.tv, com eventos BroadcastEvent em JSON-LD (título,
início, fim, descrição e género). Nos programas ficam só os
elementos com uso no TiviMate: title, sub-title, desc,
category, episode-num, date e rating. O icon do canal fica.

Uso: tvi_ficcao.py --epg <epg.xml.gz> --out <saida.xml.gz>
--stats <stats.json>. Perante falha das duas fontes, o EPG fica
como está e a falha regista-se nas estatísticas, sem falhar a
etapa.
"""
import argparse
import gzip
import json
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

CID = "TVIFiccao.pt"
NOME = "TVI Ficção"
ICONE = ("https://raw.githubusercontent.com/riverpso/epg/main/"
         "logos/vodafone/TVIFiccao.pt.png")
TVI_URL = "https://tvi.iol.pt/emissao/dia/tvificcao?data={data}"
TELEVISAO_URL = "https://televisao.tv/programacao-tvi-ficcao"
DIAS = 8
ELEMENTOS_TIVIMATE = {"title", "sub-title", "desc", "category",
                      "episode-num", "date", "rating"}
LISBOA = ZoneInfo("Europe/Lisbon")


def descarregar(url):
    ultimo = None
    for tentativa in range(3):
        try:
            req = urllib.request.Request(
                url, headers={"User-Agent": "Mozilla/5.0"})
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
    return re.sub(r"\s+", " ", (s or "")).strip()


def programas_tvi(stats):
    """Grelha das páginas de guia do sítio da TVI."""
    hoje = datetime.now(LISBOA).date()
    programas = []
    for delta in range(DIAS):
        data = hoje + timedelta(days=delta)
        html = descarregar(
            TVI_URL.format(data=data.isoformat())).decode(
                "utf-8", "replace")
        itens = re.findall(
            r'class="guiatv-l[^"]*"[^>]*>(.*?)'
            r'(?=class="guiatv-l|</body>)', html, re.S)
        if not itens:
            itens = re.findall(
                r'<div[^>]*class="[^"]*guiatv[^"]*"[^>]*>(.*?)</div>\s*</div>',
                html, re.S)
        dia = []
        for item in itens:
            mh = re.search(r'class="hora"[^>]*>\s*(\d{1,2}):(\d{2})',
                           item)
            mt = re.search(
                r'class="guiatv-programa"[^>]*>\s*<h2[^>]*>(.*?)</h2>',
                item, re.S)
            if not mh or not mt:
                continue
            titulo = limpa(re.sub(r"<[^>]+>", " ", mt.group(1)))
            if not titulo:
                continue
            md = re.search(
                r'class="(?:texto|texto2)"[^>]*>(.*?)</div>',
                item, re.S)
            desc = limpa(re.sub(r"<[^>]+>", " ", md.group(1))) \
                if md else ""
            mg = re.search(
                r'class="(?:genero|categoria)"[^>]*>(.*?)</',
                item, re.S)
            genero = limpa(re.sub(r"<[^>]+>", " ", mg.group(1))) \
                if mg else ""
            inicio = datetime(
                data.year, data.month, data.day,
                int(mh.group(1)), int(mh.group(2)),
                tzinfo=LISBOA)
            dia.append({"titulo": titulo, "desc": desc,
                        "genero": genero, "inicio": inicio})
        dia.sort(key=lambda p: p["inicio"])
        for i, p in enumerate(dia):
            if i and p["inicio"] < dia[i - 1]["inicio"]:
                p["inicio"] += timedelta(days=1)
        for i, p in enumerate(dia):
            fim = dia[i + 1]["inicio"] if i + 1 < len(dia) \
                else p["inicio"] + timedelta(minutes=30)
            if fim <= p["inicio"]:
                fim = p["inicio"] + timedelta(minutes=30)
            programas.append({**p, "fim": fim})
    if not programas:
        raise ValueError("guia TVI sem programas lidos")
    stats["fonte"] = "tvi.iol.pt"
    return programas


def programas_televisao(stats):
    """Grelha da página televisao.tv, eventos BroadcastEvent."""
    html = descarregar(TELEVISAO_URL).decode("utf-8", "replace")
    eventos = []

    def walk(o):
        if isinstance(o, dict):
            if o.get("@type") == "BroadcastEvent":
                eventos.append(o)
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)

    for m in re.finditer(
            r'<script[^>]*type="application/ld\+json"[^>]*>'
            r'(.*?)</script>', html, re.S):
        try:
            walk(json.loads(m.group(1)))
        except Exception:  # noqa: BLE001
            continue
    programas = []
    for e in eventos:
        titulo = limpa(e.get("name"))
        if not titulo or not e.get("startDate") \
                or not e.get("endDate"):
            continue
        inicio = datetime.fromisoformat(
            e["startDate"].replace("Z", "+00:00"))
        fim = datetime.fromisoformat(
            e["endDate"].replace("Z", "+00:00"))
        if fim <= inicio:
            continue
        genero = limpa(e.get("genre") or
                       (e.get("workPerformed") or {}).get("genre"))
        programas.append({
            "titulo": titulo,
            "desc": limpa(e.get("description")),
            "genero": genero,
            "inicio": inicio.astimezone(timezone.utc),
            "fim": fim.astimezone(timezone.utc),
        })
    if not programas:
        raise ValueError("televisao.tv sem eventos lidos")
    stats["fonte"] = "televisao.tv"
    return programas


def elemento_programa(p):
    pr = ET.Element("programme", {
        "start": fmt(p["inicio"].astimezone(timezone.utc)),
        "stop": fmt(p["fim"].astimezone(timezone.utc)),
        "channel": CID})
    t = ET.SubElement(pr, "title", {"lang": "pt"})
    t.text = p["titulo"]
    if p.get("desc"):
        d = ET.SubElement(pr, "desc", {"lang": "pt"})
        d.text = p["desc"]
    if p.get("genero"):
        c = ET.SubElement(pr, "category", {"lang": "pt"})
        c.text = p["genero"]
    mse = re.search(r"\bS(\d{1,2})\s*E(\d{1,3})\b",
                    p["titulo"] + " " + (p.get("desc") or ""))
    if mse:
        en = ET.SubElement(pr, "episode-num",
                           {"system": "xmltv_ns"})
        en.text = f"{int(mse.group(1)) - 1}.{int(mse.group(2)) - 1}."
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
             "com_resumo": 0, "com_categoria": 0,
             "falhas": []}
    programas = []
    for fn in (programas_tvi, programas_televisao):
        try:
            programas = fn(stats)
            break
        except Exception as exc:  # noqa: BLE001
            stats["falhas"].append(f"{fn.__name__}: {exc}")
    programas.sort(key=lambda p: p["inicio"])
    # sem sobreposições: mantém-se o primeiro de cada janela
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
    stats["com_categoria"] = sum(
        1 for p in programas if p.get("genero"))
    if programas:
        stats["janela"] = [
            fmt(programas[0]["inicio"].astimezone(timezone.utc)),
            fmt(programas[-1]["fim"].astimezone(timezone.utc))]

    canal = ET.Element("channel", {"id": CID})
    dn = ET.SubElement(canal, "display-name")
    dn.text = NOME
    ET.SubElement(canal, "icon", {"src": ICONE})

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
                    if programas:
                        fout.write(ET.tostring(
                            canal, encoding="utf-8"))
                        fout.write(b"\n")
                        el.clear()
                        continue
                fout.write(ET.tostring(el, encoding="utf-8"))
                fout.write(b"\n")
                el.clear()
            elif el.tag == "programme":
                if not canais_escritos:
                    if programas and not canal_existente:
                        fout.write(ET.tostring(
                            canal, encoding="utf-8"))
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
            fout.write(ET.tostring(canal, encoding="utf-8"))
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
