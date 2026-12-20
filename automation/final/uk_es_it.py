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

Leitura e escrita em fluxo (iterparse), sem árvore completa
em memória: o candidato tem cerca de dois milhões de
programas e a árvore inteira rebenta a memória do runner.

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
from xml.sax.saxutils import quoteattr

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
ALVOS = set(MAPA) | set(FREEVIEW) | set(POPUP_ALVOS)


def descarregar(url, headers=None, tentativas=3, timeout=180):
    ultimo = None
    for t in range(tentativas):
        try:
            h = {"User-Agent": "Mozilla/5.0"}
            h.update(headers or {})
            req = urllib.request.Request(url, headers=h)
            with urllib.request.urlopen(req, timeout=timeout) as r:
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


def desc_real(pr):
    return texto(pr, "desc").lower() not in ("", "no info available")


def nome_base(nome):
    """Nome sem o sufixo de operadora e país entre parênteses."""
    return norm(re.sub(r"\(.*?\)", " ", nome or ""))


def generico_elem(pr, base):
    t = norm(texto(pr, "title"))
    return (not t or t == base) and not texto(pr, "sub-title")


def cobertura_elems(progs, nome_canal=""):
    """Cobertura de resumos reais fora dos blocos genéricos.

    Um bloco só com o nome do canal e um resumo de chapa
    («Fishing Tv») não conta como resumo real.
    """
    if not progs:
        return 0.0
    base = nome_base(nome_canal)
    return sum(1 for p in progs
               if desc_real(p) and not generico_elem(p, base)) \
        / len(progs)


def genericos_elems(progs, nome_canal):
    base = nome_base(nome_canal)
    return sum(1 for p in progs if generico_elem(p, base))


def resumos_elems(progs, nome_canal=""):
    base = nome_base(nome_canal)
    return sum(1 for p in progs
               if desc_real(p) and not generico_elem(p, base))


def ler_candidato(caminho):
    """Passagem 1: nomes, datas e registos leves dos alvos.

    Devolve (nomes, datas, actuais) com actuais[cid] a lista
    de registos (inicio, fim, titulo_norm, tem_desc,
    generico) dos programas actuais de cada canal alvo.
    """
    nomes = {}
    datas = set()
    actuais = {cid: [] for cid in ALVOS}
    with gzip.open(caminho, "rb") as f:
        contexto = ET.iterparse(f, events=("start", "end"))
        _, raiz = next(contexto)
        for evento, el in contexto:
            if evento != "end":
                continue
            if el.tag == "channel":
                nomes[el.get("id")] = texto(el, "display-name")
                el.clear()
                raiz.clear()
            elif el.tag == "programme":
                ini = parse_dt(el.get("start"))
                if ini:
                    datas.add(ini.strftime("%Y%m%d"))
                cid = el.get("channel")
                if cid in actuais:
                    fim = parse_dt(el.get("stop")) or ini
                    titulo = norm(texto(el, "title"))
                    generico = (not titulo or
                                titulo == nome_base(
                                    nomes.get(cid, ""))) \
                        and not texto(el, "sub-title")
                    actuais[cid].append(
                        (ini, fim, titulo,
                         desc_real(el) and not generico, generico))
                el.clear()
                raiz.clear()
    return nomes, sorted(datas)[:10], actuais


def cobertura_reg(regs):
    if not regs:
        return 0.0
    return sum(1 for r in regs if r[3]) / len(regs)


def genericos_reg(regs):
    return sum(1 for r in regs if r[4])


IDS_POR_FICHEIRO = {}
for _alvo, _dadores in MAPA.items():
    for _chave, _did in _dadores:
        IDS_POR_FICHEIRO.setdefault(_chave, set()).add(_did)


def programas_ficheiro(cache, chave, cid, stats):
    """Programas do dador (ficheiro, id) por iterparse.

    Guarda só os programas dos ids dadores pedidos nesse
    ficheiro; o resto passa em fluxo sem ficar em memória.
    """
    if chave not in cache:
        por_id = {}
        pedidos = IDS_POR_FICHEIRO.get(chave, set())
        try:
            dados = descarregar(FICHEIROS[chave])
            import io
            fonte = gzip.GzipFile(fileobj=io.BytesIO(dados)) \
                if dados[:2] == b"\x1f\x8b" else io.BytesIO(dados)
            contexto = ET.iterparse(fonte, events=("start", "end"))
            _, raiz = next(contexto)
            for evento, el in contexto:
                if evento != "end":
                    continue
                if el.tag == "programme":
                    dono = el.get("channel")
                    if dono in pedidos:
                        por_id.setdefault(dono, []).append(
                            copy.deepcopy(el))
                    el.clear()
                    raiz.clear()
                elif el.tag == "channel":
                    el.clear()
                    raiz.clear()
            cache[chave] = por_id
        except Exception as exc:
            cache[chave] = None
            stats.setdefault("falhas_fontes", {})[chave] = str(exc)
    por_id = cache[chave]
    if por_id is None:
        return []
    return por_id.get(cid, [])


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


def coincidencia(regs, eventos):
    """Coincidências de horário (5 min) e título normalizado."""
    indice = {}
    for ev in eventos:
        if ev.get("st"):
            indice.setdefault(ev["st"] // 300, []).append(ev)
    n = 0
    for ini, _fim, titulo, _desc, _gen in regs:
        if not ini:
            continue
        for ev in indice.get(int(ini.timestamp()) // 300, []):
            if norm(ev.get("t")) == titulo:
                n += 1
                break
    return n


def freeview_programas(service_id, datas, stats):
    """Programas Freeview com sinopse; [] perante falha."""
    progs = []
    vistos = set()
    falhas_sinopse = 0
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
                if pid and not sinopse and falhas_sinopse < 5:
                    try:
                        pb = descarregar(
                            FREEVIEW_PROGRAMA.format(pid),
                            tentativas=1, timeout=20)
                        pd = json.loads(pb.decode(
                            "utf-8", "replace"))
                        sinopse = (pd.get("synopsis")
                                   or pd.get("description") or "")
                        if isinstance(pd.get("programme"), dict):
                            sinopse = sinopse or pd["programme"] \
                                .get("synopsis", "")
                        if not sinopse:
                            falhas_sinopse += 1
                    except Exception:
                        falhas_sinopse += 1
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


def decidir(cid, novos, regs, nome_canal, stats, fonte):
    """Decide a substituição; devolve plano ou None.

    Plano: {"programas": [elementos filtrados],
    "intervalos": [(ini, fim)] ou None perante substituição
    completa}. Perante janela do dador mais curta do que
    metade da actual, funde: saem os actuais sobrepostos
    aos do dador e os restantes actuais ficam.
    """
    reg = {
        "fonte": fonte,
        "antes_programas": len(regs),
        "antes_resumos": sum(1 for r in regs if r[3]),
        "antes_genericos": genericos_reg(regs),
    }
    if not novos:
        reg["resultado"] = "sem dador"
        stats["canais"][cid] = reg
        return None
    cob_n = cobertura_elems(novos, nome_canal)
    cob_a = cobertura_reg(regs)
    gen_n = genericos_elems(novos, nome_canal)
    gen_a = genericos_reg(regs)
    res_n = resumos_elems(novos, nome_canal)
    res_a = sum(1 for r in regs if r[3])
    melhora = cob_n > cob_a or \
        (gen_n < gen_a and cob_n >= cob_a) or \
        (res_n > res_a and cob_n >= cob_a and
         len(novos) > len(regs))
    if not melhora:
        reg["resultado"] = "dador nao melhora"
        stats["canais"][cid] = reg
        return None
    filtrados = []
    intervalos = []
    inicios_n = []
    for p in novos:
        q = filtrar(copy.deepcopy(p))
        q.set("channel", cid)
        filtrados.append(q)
        i = parse_dt(q.get("start"))
        if i:
            inicios_n.append(i)
            intervalos.append((i, parse_dt(q.get("stop")) or i))
    inicios_a = [r[0] for r in regs if r[0]]
    fusao = False
    if inicios_n and inicios_a:
        dur_n = (max(inicios_n) - min(inicios_n)).total_seconds()
        dur_a = (max(inicios_a) - min(inicios_a)).total_seconds()
        fusao = dur_a > 0 and dur_n < 0.5 * dur_a
    mantidos = []
    if fusao:
        reg["fusao"] = True
        mantidos = [r for r in regs
                    if not (r[0] and any(r[0] < f2 and i2 < r[1]
                                         for i2, f2 in intervalos))]
    reg.update({
        "resultado": "substituido",
        "depois_programas": len(filtrados) + len(mantidos),
        "depois_resumos": resumos_elems(filtrados, nome_canal) +
        sum(1 for r in mantidos if r[3]),
        "depois_genericos": genericos_elems(filtrados, nome_canal) +
        sum(1 for r in mantidos if r[4]),
    })
    stats["canais"][cid] = reg
    return {"programas": filtrados,
            "intervalos": intervalos if fusao else None}


def escrever(caminho_in, caminho_out, planos):
    """Passagem 2: copia em fluxo com as substituições."""
    with gzip.open(caminho_in, "rb") as fin, \
            gzip.open(caminho_out, "wb") as fout:
        contexto = ET.iterparse(fin, events=("start", "end"))
        _, raiz = next(contexto)
        fout.write(b"<?xml version='1.0' encoding='utf-8'?>\n")
        atributos = "".join(
            f" {k}={quoteattr(v)}" for k, v in raiz.attrib.items())
        fout.write(f"<{raiz.tag}{atributos}>\n".encode("utf-8"))
        for evento, el in contexto:
            if evento != "end":
                continue
            if el.tag == "channel":
                fout.write(ET.tostring(el, encoding="utf-8"))
                fout.write(b"\n")
                el.clear()
                raiz.clear()
            elif el.tag == "programme":
                cid = el.get("channel")
                plano = planos.get(cid)
                if plano is None:
                    fout.write(ET.tostring(el, encoding="utf-8"))
                    fout.write(b"\n")
                elif plano["intervalos"] is not None:
                    ini = parse_dt(el.get("start"))
                    fim = parse_dt(el.get("stop")) or ini
                    sobreposto = ini and any(
                        ini < f2 and i2 < fim
                        for i2, f2 in plano["intervalos"])
                    if not sobreposto:
                        fout.write(ET.tostring(el, encoding="utf-8"))
                        fout.write(b"\n")
                el.clear()
                raiz.clear()
        for plano in planos.values():
            for pr in plano["programas"]:
                fout.write(ET.tostring(pr, encoding="utf-8"))
                fout.write(b"\n")
        fout.write(f"</{raiz.tag}>\n".encode("utf-8"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--epg", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--stats", required=True)
    args = ap.parse_args()
    nomes, datas, actuais = ler_candidato(args.epg)
    stats = {"canais": {}, "falhas_fontes": {}}
    cache = {}
    datas_iso = [f"{d[:4]}-{d[4:6]}-{d[6:]}" for d in datas]
    planos = {}

    # canais com dador de ficheiro; Freeview entra como
    # dador preferido perante programas com resumos.
    for cid, dadores in MAPA.items():
        if cid not in nomes:
            stats["canais"][cid] = {"resultado": "canal ausente"}
            continue
        regs = actuais.get(cid, [])
        melhor = None
        fonte_melhor = ""
        if cid in FREEVIEW:
            fv = freeview_programas(FREEVIEW[cid], datas_iso,
                                    stats)
            if fv and cobertura_elems(fv, nomes.get(cid, cid)) > \
                    cobertura_reg(regs):
                melhor, fonte_melhor = fv, \
                    f"freeview {FREEVIEW[cid]}"
        if melhor is None:
            for chave, donor_id in dadores:
                cand = programas_ficheiro(cache, chave, donor_id,
                                          stats)
                if cand and (melhor is None or
                             cobertura_elems(
                                 cand, nomes.get(cid, cid)) >
                             cobertura_elems(
                                 melhor, nomes.get(cid, cid))):
                    melhor, fonte_melhor = cand, \
                        f"{chave} {donor_id}"
        plano = decidir(cid, melhor or [], regs,
                        nomes.get(cid, cid), stats, fonte_melhor)
        if plano:
            planos[cid] = plano

    # canais só Freeview
    for cid, sid in FREEVIEW.items():
        if cid in MAPA or cid not in nomes:
            continue
        fv = freeview_programas(sid, datas_iso, stats)
        plano = decidir(cid, fv, actuais.get(cid, []),
                        nomes.get(cid, cid), stats,
                        f"freeview {sid}")
        if plano:
            planos[cid] = plano

    # Sky Cinema pop-up por Sky Hawk
    eventos_sid = {sid: hawk_eventos(sid, datas, stats)
                   for sid in POPUP_SIDS}
    usados = set()
    for cid in POPUP_ALVOS:
        if cid not in nomes:
            stats["canais"][cid] = {"resultado": "canal ausente"}
            continue
        regs = actuais.get(cid, [])
        pontuacoes = sorted(
            ((coincidencia(regs, eventos_sid[sid]), sid)
             for sid in POPUP_SIDS if sid not in usados),
            reverse=True)
        if not pontuacoes:
            continue
        sid = pontuacoes[0][1]
        usados.add(sid)
        novos = hawk_programas(eventos_sid[sid], cid)
        plano = decidir(cid, novos, regs, nomes.get(cid, cid),
                        stats,
                        f"sky-hawk {sid} coincidencia "
                        f"{pontuacoes[0][0]}")
        if plano:
            planos[cid] = plano

    escrever(args.epg, args.out, planos)
    with open(args.stats, "w", encoding="utf-8") as f:
        json.dump(stats, f, ensure_ascii=False, indent=1)
    print(f"uk-es-it: {len(planos)} canais substituidos")
    return 0


if __name__ == "__main__":
    sys.exit(main())
