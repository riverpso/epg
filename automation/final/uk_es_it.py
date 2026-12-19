#!/usr/bin/env python3
"""Alternativas UK, ES e IT no EPG único.

Substitui os programas dos canais pobres .uk, .es e .it por
programas de fontes provadas com títulos e resumos reais
(relatório alternativas-uk-es-it.md de 19 de Dezembro de
2026): ficheiros de operadora do repositório (sky-uk,
virgin-media, movistar, orange-es, sky-it), API Sky Hawk
para os canais pop-up Sky Cinema, API Freeview para
Great! Player, That's TV Manchester e GIGS, epgshare01 IT1
para Sky Uno+ e Milan TV, e guias Samsung TV Plus para
Viajes y Sabores e Italian Fishing TV.

A substituição só acontece perante dador com programas e
com cobertura de resumos melhor do que a actual. Nos
programas substituídos ficam só os elementos com uso no
TiviMate: title, sub-title, desc, category, episode-num,
date e rating. O icon do canal fica; icon de programa sai.
Perante falha de uma fonte dadora, o canal fica como está
e a falha regista-se nas estatísticas, sem falhar a etapa.

Uso: uk_es_it.py --epg <epg.xml.gz> --out <saida.xml.gz>
--stats <stats.json>.
"""
import argparse
import copy
import gzip
import json
import re
import sys
import time
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

ELEMENTOS_TIVIMATE = {"title", "sub-title", "desc", "category",
                      "episode-num", "date", "rating"}
REPO_RAW = "https://raw.githubusercontent.com/riverpso/epg/main/"
FICHEIROS = {
    "sky-uk": REPO_RAW + "epg-sky.uk.xml.gz",
    "virgin": REPO_RAW + "epg-virgin-media.uk.xml.gz",
    "movistar": REPO_RAW + "epg-movistar.es.xml.gz",
    "orange-es": REPO_RAW + "epg-orange.es.xml.gz",
    "sky-it": REPO_RAW + "epg-sky.it.xml.gz",
    "epgshare-it1":
        "https://epgshare01.online/epgshare01/epg_ripper_IT1.xml.gz",
    "epgshare-uk1":
        "https://epgshare01.online/epgshare01/epg_ripper_UK1.xml.gz",
    "samsung-es": "https://i.mjh.nz/SamsungTVPlus/es.xml.gz",
    "samsung-it": "https://i.mjh.nz/SamsungTVPlus/it.xml.gz",
}
# alvo -> lista de dadores (ficheiro, id) por ordem de
# preferência; o primeiro com programas e melhor cobertura
# de resumos substitui.
MAPA = {
    "CNBCUK.uk": [("sky-uk", "CNBCEurope.uk@SD")],
    "BBC.Red.Button.HD.uk": [("sky-uk", "BBCRedButton1.uk@HD")],
    "Great.Player.uk": [("sky-uk", "GREATtv.uk@SD")],
    "NOWXMAS.uk": [("virgin", "2348")],
    "Heart.Dance.uk": [("sky-uk", "GB#2920")],
    "Heart.Sussex.uk": [("epgshare-uk1", "Heart.Sussex.uk")],
    "TennisChannel.uk": [("orange-es", "TennisChannel.us@SD")],
    "Boing.es": [("orange-es", "Boing.es@SD"),
                 ("movistar", "Boing.es@SD")],
    "Cazavisión.es": [("orange-es", "1033")],
    "Neox.es": [("orange-es", "Neox.es@SD"),
                ("movistar", "Neox.es@SD")],
    "TEN.es": [("movistar", "TEN.es@SD")],
    "FDF.Telecinco.es": [("orange-es", "FactoriadeFiccion.es@SD")],
    "Movistar.Liga.de.Campeones.es": [
        ("orange-es", "LigadeCampeonesporMovistarPlusPlus.es@SD"),
        ("movistar", "LigadeCampeonesporMovistarPlusPlus.es@SD")],
    "Primera.Federación.es": [("orange-es", "11230")],
    "BOM.Cine.es": [("orange-es", "11174")],
    "Viajes.y.Sabores.es": [("samsung-es", "ES300033TI")],
    "60d356a534f63f000850cdd7.es": [("orange-es", "11277")],
    "LaLiga.TV.Hypermotion.es": [
        ("orange-es", "LaLigaHypermotion.es@SD")],
    "Sky.Uno.+..it": [("epgshare-it1", "Sky.Uno.+.it"),
                      ("sky-it", "SkyUno.it@SD")],
    "Milan.TV.it": [("epgshare-it1", "Milan.TV.it"),
                    ("sky-it", "MilanTV.it@SD")],
    "ItalianFishingTV.it": [("samsung-it", "IT600001L6")],
}
# Sky Cinema pop-up: sids Sky Hawk candidatos; a atribuição
# faz-se por maior coincidência de horário e título.
POPUP_ALVOS = ["Sky.Cinema80s.uk", "Sky.Cinema.Favourites.uk",
               "Sky.Cinema.Epics.uk"]
POPUP_SIDS = [4033, 4015, 4020]
HAWK_URL = "https://awk.epgsky.com/hawk/linear/schedule/{}/{}"
# Freeview: alvo -> service id; perante falha ou resposta
# vazia, o canal fica como está.
FREEVIEW = {
    "Great.Player.uk": "28352",
    "That.STVMCR.uk": "27936",
    "GIGS.uk": "16170",
}
FREEVIEW_GUIA = ("https://www.freeview.co.uk/api/tv-guide"
                 "?nid=64257&start={}")
FREEVIEW_PROGRAMA = "https://www.freeview.co.uk/api/program?pid={}"


def descarregar(url, headers=None, tentativas=3):
    ultimo = None
    for t in range(tentativas):
        try:
            h = {"User-Agent": "Mozilla/5.0"}
            h.update(headers or {})
            req = urllib.request.Request(url, headers=h)
            with urllib.request.urlopen(req, timeout=180) as r:
                return r.read()
        except Exception as exc:
            ultimo = exc
            time.sleep(5 * (t + 1))
    # recurso: curl trata melhor respostas truncadas
    import subprocess
    cmd = ["curl", "-sL", "-A", "Mozilla/5.0"]
    for k, v in (headers or {}).items():
        cmd += ["-H", f"{k}: {v}"]
    cmd.append(url)
    res = subprocess.run(cmd, capture_output=True, timeout=300)
    if res.returncode == 0 and res.stdout:
        return res.stdout
    raise ultimo


def parse_dt(s):
    m = re.match(r"(\d{14})\s*([+-]\d{4})?", s or "")
    if not m:
        return None
    dt = datetime.strptime(m.group(1), "%Y%m%d%H%M%S")
    off = m.group(2)
    if off:
        sinal = 1 if off[0] == "+" else -1
        dt = dt - timedelta(hours=int(off[1:3]),
                            minutes=int(off[3:5])) * sinal
    return dt.replace(tzinfo=timezone.utc)


def fmt_dt(dt):
    return dt.astimezone(timezone.utc).strftime(
        "%Y%m%d%H%M%S +0000")


def texto(el, tag):
    t = el.find(tag)
    return (t.text or "").strip() if t is not None else ""


def norm(s):
    return re.sub(r"\s+", " ",
                  re.sub(r"[^a-z0-9 ]", " ",
                         (s or "").lower())).strip()


def filtrar(pr):
    for filho in list(pr):
        if filho.tag not in ELEMENTOS_TIVIMATE:
            pr.remove(filho)
    return pr


def cobertura(progs):
    if not progs:
        return 0.0
    com = sum(1 for p in progs
              if texto(p, "desc").lower()
              not in ("", "no info available"))
    return com / len(progs)


def genericos(progs, nome_canal):
    alvo = norm(nome_canal)
    n = 0
    for p in progs:
        t = norm(texto(p, "title"))
        st = texto(p, "sub-title")
        if (not t or t == alvo) and not st:
            n += 1
    return n


def programas_ficheiro(cache, chave, cid, stats):
    if chave not in cache:
        try:
            dados = descarregar(FICHEIROS[chave])
            cache[chave] = ET.fromstring(gzip.decompress(dados))
        except Exception as exc:
            cache[chave] = None
            stats.setdefault("falhas_fontes", {})[chave] = str(exc)
    raiz = cache[chave]
    if raiz is None:
        return []
    return [p for p in raiz.iter("programme")
            if p.get("channel") == cid]


def hawk_eventos(sid, datas, stats):
    eventos = []
    for data in datas:
        try:
            bruto = descarregar(
                HAWK_URL.format(data, sid),
                headers={"X-SkyOTT-Territory": "GB"})
            dados = json.loads(bruto.decode("utf-8", "replace"))
            for bloco in dados.get("schedule", []):
                eventos.extend(bloco.get("events", []))
        except Exception as exc:
            stats.setdefault("falhas_fontes", {})[
                f"hawk-{sid}-{data}"] = str(exc)
    return eventos


def hawk_programas(eventos, cid):
    progs = []
    for ev in eventos:
        st = ev.get("st")
        if not st:
            continue
        ini = datetime.fromtimestamp(st, timezone.utc)
        fim = ini + timedelta(seconds=int(ev.get("d") or 1800))
        pr = ET.Element("programme", {
            "start": fmt_dt(ini), "stop": fmt_dt(fim),
            "channel": cid})
        t = ET.SubElement(pr, "title", {"lang": "en"})
        t.text = ev.get("t") or ""
        if ev.get("sy"):
            d = ET.SubElement(pr, "desc", {"lang": "en"})
            d.text = ev["sy"]
        if ev.get("episodenumber"):
            en = ET.SubElement(pr, "episode-num",
                               {"system": "onscreen"})
            en.text = f"Ep{ev['episodenumber']}"
        progs.append(pr)
    return progs


def coincidencia(actuais, eventos):
    """Coincidências de horário (5 min) e título normalizado."""
    indice = {}
    for ev in eventos:
        if ev.get("st"):
            indice.setdefault(ev["st"] // 300, []).append(ev)
    n = 0
    for p in actuais:
        ini = parse_dt(p.get("start"))
        if not ini:
            continue
        for ev in indice.get(int(ini.timestamp()) // 300, []):
            if norm(ev.get("t")) == norm(texto(p, "title")):
                n += 1
                break
    return n


def freeview_programas(service_id, datas, stats):
    """Programas Freeview com sinopse; [] perante falha."""
    progs = []
    vistos = set()
    for data in datas:
        try:
            bruto = descarregar(FREEVIEW_GUIA.format(
                data + "T00:00:00.000Z"))
            if not bruto.strip():
                continue
            dados = json.loads(bruto.decode("utf-8", "replace"))
        except Exception as exc:
            stats.setdefault("falhas_fontes", {})[
                f"freeview-{data}"] = str(exc)
            continue
        servicos = dados if isinstance(dados, list) else \
            dados.get("services", [])
        for serv in servicos:
            if str(serv.get("service_id") or serv.get("id")
                   or "") != str(service_id):
                continue
            for ev in serv.get("events", []) or \
                    serv.get("programmes", []):
                pid = str(ev.get("pid") or ev.get("id") or "")
                if pid and pid in vistos:
                    continue
                vistos.add(pid)
                ini = ev.get("start") or ev.get("start_time")
                fim = ev.get("end") or ev.get("end_time")
                titulo = ev.get("title") or ev.get("name") or ""
                if not ini or not titulo:
                    continue
                try:
                    ini_dt = datetime.fromisoformat(
                        str(ini).replace("Z", "+00:00"))
                    fim_dt = datetime.fromisoformat(
                        str(fim).replace("Z", "+00:00")) \
                        if fim else ini_dt + timedelta(minutes=30)
                except Exception:
                    continue
                sinopse = ev.get("synopsis") or ""
                if pid and not sinopse:
                    try:
                        pb = descarregar(
                            FREEVIEW_PROGRAMA.format(pid),
                            tentativas=2)
                        pd = json.loads(pb.decode(
                            "utf-8", "replace"))
                        sinopse = (pd.get("synopsis")
                                   or pd.get("description") or "")
                        if isinstance(pd.get("programme"), dict):
                            sinopse = sinopse or pd["programme"] \
                                .get("synopsis", "")
                    except Exception:
                        pass
                pr = ET.Element("programme", {
                    "start": fmt_dt(ini_dt), "stop": fmt_dt(fim_dt),
                    "channel": ""})
                t = ET.SubElement(pr, "title", {"lang": "en"})
                t.text = titulo
                if sinopse:
                    d = ET.SubElement(pr, "desc", {"lang": "en"})
                    d.text = sinopse
                progs.append(pr)
    return progs


def substituir(raiz, cid, novos, nome_canal, stats, fonte):
    actuais = [p for p in raiz.iter("programme")
               if p.get("channel") == cid]
    reg = {
        "fonte": fonte,
        "antes_programas": len(actuais),
        "antes_resumos": sum(
            1 for p in actuais
            if texto(p, "desc").lower()
            not in ("", "no info available")),
        "antes_genericos": genericos(actuais, nome_canal),
    }
    if not novos:
        reg["resultado"] = "sem dador"
        stats["canais"][cid] = reg
        return False
    if cobertura(novos) <= cobertura(actuais) and \
            genericos(novos, nome_canal) >= \
            genericos(actuais, nome_canal):
        reg["resultado"] = "dador nao melhora"
        stats["canais"][cid] = reg
        return False
    # perante janela do dador mais curta do que a actual,
    # funde: saem os actuais sobrepostos aos do dador e os
    # restantes actuais ficam.
    def span(progs):
        inicios = [parse_dt(p.get("start")) for p in progs]
        inicios = [i for i in inicios if i]
        return (min(inicios), max(inicios)) if inicios else (None, None)
    ini_n, fim_n = span(novos)
    ini_a, fim_a = span(actuais)
    # fusão só perante janela do dador muito mais curta
    # (menos de metade da duração actual); nos restantes
    # casos, substituição completa.
    fusao = False
    if ini_n and ini_a and fim_n and fim_a:
        dur_n = (fim_n - ini_n).total_seconds()
        dur_a = (fim_a - ini_a).total_seconds()
        fusao = dur_a > 0 and dur_n < 0.5 * dur_a
    if fusao:
        intervalos = []
        for p in novos:
            i = parse_dt(p.get("start"))
            f = parse_dt(p.get("stop")) or i
            if i:
                intervalos.append((i, f))
        for p in actuais:
            i = parse_dt(p.get("start"))
            f = parse_dt(p.get("stop")) or i
            if i and any(i < f2 and i2 < f
                         for i2, f2 in intervalos):
                raiz.remove(p)
        reg["fusao"] = True
    else:
        for p in actuais:
            raiz.remove(p)
    for p in novos:
        q = filtrar(copy.deepcopy(p))
        q.set("channel", cid)
        raiz.append(q)
    finais = [p for p in raiz.iter("programme")
              if p.get("channel") == cid]
    reg.update({
        "resultado": "substituido",
        "depois_programas": len(finais),
        "depois_resumos": sum(
            1 for p in finais
            if texto(p, "desc").lower()
            not in ("", "no info available")),
        "depois_genericos": genericos(finais, nome_canal),
    })
    stats["canais"][cid] = reg
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--epg", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--stats", required=True)
    args = ap.parse_args()
    with gzip.open(args.epg, "rb") as f:
        raiz = ET.fromstring(f.read())
    nomes = {}
    for ch in raiz.iter("channel"):
        nomes[ch.get("id")] = texto(ch, "display-name")
    stats = {"canais": {}, "falhas_fontes": {}}
    cache = {}
    # janela de datas a partir dos programas actuais
    datas = set()
    for p in raiz.iter("programme"):
        ini = parse_dt(p.get("start"))
        if ini:
            datas.add(ini.strftime("%Y%m%d"))
    datas = sorted(datas)[:10]
    datas_iso = [f"{d[:4]}-{d[4:6]}-{d[6:]}" for d in datas]

    # canais com dador de ficheiro; Freeview entra como
    # dador preferido perante programas com resumos.
    for cid, dadores in MAPA.items():
        if cid not in nomes:
            stats["canais"][cid] = {"resultado": "canal ausente"}
            continue
        actuais = [p for p in raiz.iter("programme")
                   if p.get("channel") == cid]
        melhor = None
        fonte_melhor = ""
        if cid in FREEVIEW:
            fv = freeview_programas(FREEVIEW[cid], datas_iso,
                                    stats)
            if fv and cobertura(fv) > cobertura(actuais):
                melhor, fonte_melhor = fv, \
                    f"freeview {FREEVIEW[cid]}"
        if melhor is None:
            for chave, donor_id in dadores:
                cand = programas_ficheiro(cache, chave, donor_id,
                                          stats)
                if cand and (melhor is None or
                             cobertura(cand) >
                             cobertura(melhor)):
                    melhor, fonte_melhor = cand, \
                        f"{chave} {donor_id}"
        substituir(raiz, cid, melhor or [], nomes.get(cid, cid),
                   stats, fonte_melhor)

    # canais só Freeview
    for cid, sid in FREEVIEW.items():
        if cid in MAPA or cid not in nomes:
            continue
        fv = freeview_programas(sid, datas_iso, stats)
        substituir(raiz, cid, fv, nomes.get(cid, cid), stats,
                   f"freeview {sid}")

    # Sky Cinema pop-up por Sky Hawk
    eventos_sid = {sid: hawk_eventos(sid, datas, stats)
                   for sid in POPUP_SIDS}
    usados = set()
    for cid in POPUP_ALVOS:
        if cid not in nomes:
            stats["canais"][cid] = {"resultado": "canal ausente"}
            continue
        actuais = [p for p in raiz.iter("programme")
                   if p.get("channel") == cid]
        pontuacoes = sorted(
            ((coincidencia(actuais, eventos_sid[sid]), sid)
             for sid in POPUP_SIDS if sid not in usados),
            reverse=True)
        if not pontuacoes:
            continue
        sid = pontuacoes[0][1]
        usados.add(sid)
        novos = hawk_programas(eventos_sid[sid], cid)
        substituir(raiz, cid, novos, nomes.get(cid, cid), stats,
                   f"sky-hawk {sid} coincidencia "
                   f"{pontuacoes[0][0]}")

    with gzip.open(args.out, "wb") as f:
        f.write(ET.tostring(raiz, encoding="utf-8",
                            xml_declaration=True))
    with open(args.stats, "w", encoding="utf-8") as f:
        json.dump(stats, f, ensure_ascii=False, indent=1)
    sub = sum(1 for v in stats["canais"].values()
              if v.get("resultado") == "substituido")
    print(f"uk-es-it: {sub} canais substituidos")
    return 0


if __name__ == "__main__":
    sys.exit(main())
