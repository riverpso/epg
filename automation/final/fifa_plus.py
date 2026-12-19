#!/usr/bin/env python3
"""FIFA+ no EPG único: português em Portugal, inglês nos outros.

Regra de conteúdo: o canal FIFA+ de Portugal traz títulos e
resumos em português da fonte Rakuten Portugal (canal
fifa-plus-pt-new do guia Rakuten Portugal), com os
identificadores FIFAPlus.uk, da lista M3UPT, e fifa-plus-pt-new,
da lista Rakuten, para casar com as duas listas. O stream do
FIFAPlus.uk na lista M3UPT é o FIFA+ português da Rakuten.

Os canais FIFA+ dos outros países, da rotação global Pluto TV,
trazem títulos em inglês com o jogo no título e resumo
específico do jogo, por enxerto da fonte Samsung TV Plus GB
(canal GBBD1100008YW) por episódio e hora, com a fonte Samsung
US (USBD12000255B) como reserva por episódio. O subtítulo com
o episódio, o número de episódio e a categoria vêm da fonte
Pluto TV GB (i.mjh.nz) perante correspondência por hora.
Perante programa sem correspondência Samsung, o título ganha o
jogo do subtítulo Pluto, na forma «jogo | série», e o resumo
fica o da fonte Pluto perante resumo específico.

Programas de fronteira com título genérico FIFA+ e resumo
«no info available» ficam com enxerto do dador Pluto perante
sobreposição qualquer. Nos programas FIFA+ ficam só os
elementos com uso no TiviMate: title, sub-title, desc,
category, episode-num, date e rating. O icon do canal fica.

Uso: fifa_plus.py --epg <epg.xml.gz> --out <saida.xml.gz>
--stats <stats.json>. Perante falha de descarga de uma fonte
dadora, a parte correspondente fica como está e a falha
regista-se nas estatísticas, sem falhar a etapa.
"""
import argparse
import copy
import gzip
import json
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

RAKUTEN_PT_URL = ("https://raw.githubusercontent.com/riverpso/"
                  "listas-portugal/main/rakuten-pt-epg.xml.gz")
RAKUTEN_PT_CANAL = "fifa-plus-pt-new"
SAMSUNG_FONTES = [
    ("https://i.mjh.nz/SamsungTVPlus/gb.xml.gz", "GBBD1100008YW"),
    ("https://i.mjh.nz/SamsungTVPlus/us.xml.gz", "USBD12000255B"),
]
PLUTO_GB_URL = "https://i.mjh.nz/PlutoTV/gb.xml.gz"
PLUTO_GB_CANAL = "63d91d2560bc8f0008a225e4"
PT_IDS = ("FIFAPlus.uk", "fifa-plus-pt-new")
DESC_GENERICA = {
    "no info available",
    "a look at the qualified teams, intercontinental play-off "
    "details, dates, venues and more.",
}
RE_JOGO = re.compile(r"\b(vs\.?|v)\b", re.I)
# Elementos de programa com uso no TiviMate; os restantes
# (icon de programa, credits, live, series-id e outros) saem
# nos canais FIFA+. O icon do canal fica.
ELEMENTOS_TIVIMATE = {"title", "sub-title", "desc", "category",
                      "episode-num", "date", "rating"}


def filtrar_elementos(pr):
    for filho in list(pr):
        if filho.tag not in ELEMENTOS_TIVIMATE:
            pr.remove(filho)
    return pr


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


def descarregar(url):
    ultimo = None
    for tentativa in range(3):
        try:
            req = urllib.request.Request(
                url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=120) as r:
                return r.read()
        except Exception as exc:
            ultimo = exc
            import time
            time.sleep(5 * (tentativa + 1))
    raise ultimo


def programas_de(dados_gz, cid):
    raiz = ET.fromstring(gzip.decompress(dados_gz))
    return [p for p in raiz.iter("programme")
            if p.get("channel") == cid]


def texto(el, tag):
    t = el.find(tag)
    return (t.text or "").strip() if t is not None else ""


def norm(s):
    s = re.sub(r"[^a-z0-9 ]", " ", (s or "").lower())
    s = re.sub(r"\b(vs|v)\b", " v ", s)
    return re.sub(r"\s+", " ", s).strip()


def equipas(titulo):
    """Par de equipas normalizado de um título de jogo, ou ''."""
    seg = (titulo or "").split("|")[0]
    t = norm(seg)
    m = re.match(r"^(.+?) v (.+)$", t)
    if not m:
        return ""
    a = re.sub(r"^(round of \d+|group \w+|final|semifinal|"
               r"quarter final|quarterfinal)\s+", "",
               m.group(1)).strip(" :")
    b = re.sub(r"\s+(group \w+|round of \d+|final|semifinal|"
               r"quarter final|quarterfinal)\b.*$", "",
               m.group(2)).strip()
    return f"{a} v {b}" if a and b else ""


def sobrepoe(a_ini, a_fim, b_ini, b_fim):
    if None in (a_ini, a_fim, b_ini, b_fim):
        return False
    ini = max(a_ini, b_ini)
    fim = min(a_fim, b_fim)
    if fim <= ini:
        return False
    menor = min(a_fim - a_ini, b_fim - b_ini)
    return menor.total_seconds() > 0 and \
        (fim - ini).total_seconds() >= 0.5 * menor.total_seconds()


def indice_por_hora(programas):
    return [(parse_dt(p.get("start")), parse_dt(p.get("stop")), p)
            for p in programas]


def por_hora(indice, ini, fim):
    for b_ini, b_fim, p in indice:
        if sobrepoe(ini, fim, b_ini, b_fim):
            return p
    return None


def por_equipas(programas, eq):
    if not eq:
        return None
    for p in programas:
        if equipas(texto(p, "title")) == eq:
            return p
    return None


def por_filho(el, tag, valor, lang=None, depois_de="title"):
    filho = el.find(tag)
    if filho is None:
        filho = ET.Element(tag)
        pos = 0
        for i, c in enumerate(el):
            if c.tag == depois_de:
                pos = i + 1
        el.insert(pos, filho)
    filho.text = valor
    if lang:
        filho.set("lang", lang)
    return filho


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--epg", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--stats", default="")
    args = ap.parse_args()

    stats = {"pt_programas": 0, "pt_fonte": "falha",
             "enxertos_samsung": 0, "enxertos_equipas": 0,
             "titulos_jogo": 0, "fronteiras_enxertadas": 0,
             "canais_en": 0, "programas_en": 0, "falhas": []}

    # --- fontes dadoras ---
    rakuten = []
    try:
        rakuten = programas_de(descarregar(RAKUTEN_PT_URL),
                               RAKUTEN_PT_CANAL)
        stats["pt_fonte"] = "ok" if rakuten else "vazia"
        stats["pt_programas"] = len(rakuten)
    except Exception as exc:
        stats["falhas"].append(f"rakuten-pt: {exc}")
    samsung = []
    for url, cid in SAMSUNG_FONTES:
        try:
            samsung.extend(programas_de(descarregar(url), cid))
        except Exception as exc:
            stats["falhas"].append(f"samsung {cid}: {exc}")
    pluto = []
    try:
        pluto = programas_de(descarregar(PLUTO_GB_URL),
                             PLUTO_GB_CANAL)
    except Exception as exc:
        stats["falhas"].append(f"pluto-gb: {exc}")
    samsung_idx = indice_por_hora(samsung)
    pluto_idx = indice_por_hora(pluto)

    def transformar_en(pr):
        """Enxerto inglês num programa FIFA+ não português.
        Devolve None perante fronteira genérica sem dador."""
        ini = parse_dt(pr.get("start"))
        fim = parse_dt(pr.get("stop"))
        doador_pluto = por_hora(pluto_idx, ini, fim)
        episodio = texto(doador_pluto, "sub-title") \
            if doador_pluto is not None else ""
        if not episodio:
            episodio = texto(pr, "sub-title")
        eq = equipas(episodio) or equipas(texto(pr, "title"))
        doador_sam = por_hora(samsung_idx, ini, fim)
        via = "hora"
        if doador_sam is not None and eq and \
                equipas(texto(doador_sam, "title")) not in ("", eq):
            doador_sam = None
        if doador_sam is None:
            doador_sam = por_equipas(samsung, eq)
            via = "equipas"
        titulo = texto(pr, "title")
        desc = texto(pr, "desc")
        if doador_sam is not None:
            por_filho(pr, "title", texto(doador_sam, "title"))
            desc_sam = texto(doador_sam, "desc")
            if desc_sam:
                por_filho(pr, "desc", desc_sam)
            if via == "hora":
                stats["enxertos_samsung"] += 1
            else:
                stats["enxertos_equipas"] += 1
        elif episodio and RE_JOGO.search(episodio) and \
                norm(episodio) not in norm(titulo):
            por_filho(pr, "title", f"{episodio} | {titulo}")
            stats["titulos_jogo"] += 1
            desc_pluto = texto(doador_pluto, "desc") \
                if doador_pluto is not None else ""
            if desc_pluto and desc.lower() in DESC_GENERICA:
                por_filho(pr, "desc", desc_pluto)
        elif titulo.strip().lower() in ("fifa+", "fifa") and \
                desc.lower() in DESC_GENERICA:
            # programa de fronteira: fica, com enxerto do
            # dador Pluto perante sobreposição qualquer
            doador_fronteira = None
            for b_ini, b_fim, p in pluto_idx:
                if ini is not None and fim is not None and \
                        b_ini is not None and b_fim is not None and \
                        max(ini, b_ini) < min(fim, b_fim):
                    doador_fronteira = p
                    break
            if doador_fronteira is not None:
                ep = texto(doador_fronteira, "sub-title")
                tit = texto(doador_fronteira, "title")
                por_filho(pr, "title",
                          f"{ep} | {tit}" if ep else tit)
                desc_f = texto(doador_fronteira, "desc")
                if desc_f:
                    por_filho(pr, "desc", desc_f)
                if ep and not episodio:
                    episodio = ep
                stats["fronteiras_enxertadas"] = \
                    stats.get("fronteiras_enxertadas", 0) + 1
        if episodio:
            por_filho(pr, "sub-title", episodio)
        # elementos com uso no TiviMate em falta vêm dos
        # dadores: Pluto primeiro, Samsung depois
        for doador in (doador_pluto, doador_sam):
            if doador is None:
                continue
            for fonte in doador:
                if fonte.tag not in ELEMENTOS_TIVIMATE:
                    continue
                if fonte.tag in ("title", "sub-title", "desc"):
                    continue
                if pr.find(fonte.tag) is None:
                    if len(fonte) == 0 and \
                            (fonte.text or "").strip() in \
                            ("", "19700101", "1970"):
                        continue
                    pr.append(copy.deepcopy(fonte))
        return filtrar_elementos(pr)

    def programas_pt(cid):
        saida = []
        for fonte in rakuten:
            pr = ET.Element("programme", {
                "start": fonte.get("start"),
                "stop": fonte.get("stop"),
                "channel": cid})
            por_filho(pr, "title", texto(fonte, "title"),
                      lang="pt")
            sub = texto(fonte, "sub-title")
            if sub:
                por_filho(pr, "sub-title", sub, lang="pt")
            por_filho(pr, "desc", texto(fonte, "desc"), lang="pt",
                      depois_de="sub-title" if sub else "title")
            for fonte_el in fonte:
                if fonte_el.tag in ELEMENTOS_TIVIMATE and \
                        fonte_el.tag not in ("title", "sub-title",
                                             "desc") and \
                        pr.find(fonte_el.tag) is None:
                    pr.append(copy.deepcopy(fonte_el))
            if pr.find("category") is None:
                cat = ET.SubElement(pr, "category",
                                    {"lang": "en"})
                cat.text = "Sports"
            filtrar_elementos(pr)
            saida.append(pr)
        return saida

    # --- leitura do EPG único: canais FIFA+ e ícone português ---
    canais = {}
    ordem_canais = []
    with gzip.open(args.epg, "rb") as f:
        for _ev, el in ET.iterparse(f, events=("end",)):
            if el.tag == "channel":
                cid = el.get("id") or ""
                canais[cid] = copy.deepcopy(el)
                ordem_canais.append(cid)
                el.clear()
            elif el.tag == "programme":
                el.clear()
    en_ids = []
    for cid, ch in canais.items():
        nome = texto(ch, "display-name")
        if norm(nome) == "fifa" and cid not in PT_IDS:
            en_ids.append(cid)
    stats["canais_en"] = len(en_ids)
    icone_pt = ""
    ch_pt = canais.get("FIFAPlus.uk")
    if ch_pt is not None:
        ic = ch_pt.find("icon")
        icone_pt = ic.get("src") if ic is not None else ""
    if not icone_pt:
        icone_pt = ("https://raw.githubusercontent.com/riverpso/"
                    "epg/main/logos/pluto-branco/FIFAPlus.uk.png")

    def canal_pt(cid):
        ch = ET.Element("channel", {"id": cid})
        dn = ET.SubElement(ch, "display-name")
        dn.text = "FIFA+"
        ET.SubElement(ch, "icon", {"src": icone_pt})
        return ch

    novos_canais = []
    if rakuten:
        for cid in PT_IDS:
            if cid not in canais:
                novos_canais.append(canal_pt(cid))

    # --- escrita: canais primeiro, programas a seguir ---
    pt_programas = []
    if rakuten:
        for cid in PT_IDS:
            pt_programas.extend(programas_pt(cid))
    with gzip.open(args.epg, "rb") as fin, \
            gzip.open(args.out, "wb", compresslevel=9) as fout:
        fout.write(b'<?xml version="1.0" encoding="UTF-8"?>\n')
        fout.write(b'<tv generator-info-name="EPG">\n')
        canais_escritos = False
        for _ev, el in ET.iterparse(fin, events=("end",)):
            if el.tag == "channel":
                fout.write(ET.tostring(el, encoding="utf-8"))
                fout.write(b"\n")
                el.clear()
            elif el.tag == "programme":
                if not canais_escritos:
                    for ch in novos_canais:
                        fout.write(ET.tostring(
                            ch, encoding="utf-8"))
                        fout.write(b"\n")
                    canais_escritos = True
                cid = el.get("channel") or ""
                if rakuten and cid in PT_IDS:
                    el.clear()
                    continue
                if cid in en_ids:
                    stats["programas_en"] += 1
                    novo = transformar_en(el)
                    if novo is None:
                        el.clear()
                        continue
                    el = novo
                fout.write(ET.tostring(el, encoding="utf-8"))
                fout.write(b"\n")
                el.clear()
        if not canais_escritos:
            for ch in novos_canais:
                fout.write(ET.tostring(ch, encoding="utf-8"))
                fout.write(b"\n")
        for pr in pt_programas:
            fout.write(ET.tostring(pr, encoding="utf-8"))
            fout.write(b"\n")
        fout.write(b"</tv>\n")

    if args.stats:
        with open(args.stats, "w", encoding="utf-8") as f:
            json.dump(stats, f, ensure_ascii=False, indent=1)
    print(json.dumps(stats, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
