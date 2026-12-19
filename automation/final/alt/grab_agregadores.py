#!/usr/bin/env python3
"""Recolha residual BR a partir de agregadores com grelha datada.

Fontes, por ordem de preferência (mais dias primeiro):
  1. epgplanet.com  - 8 dias por canal (/br/canal/<slug>/<data>), inclui afiliadas regionais
  2. guiadetv.com   - 7 dias por canal (secções dia-AAAA-MM-DD com <time datetime>)
  3. programacao.tv - 7 dias por canal (div.day data-day)
  4. tvmap.com.br   - Hoje + Amanha (JSON-LD BroadcastEvent)

Só entra canal com programas datados de 2026-12-17 (hora de Brasília, -0300)
com título verificado. Saída XMLTV em guides/guide-br-alt-agregadores.xml
e relatório JSON em alt/agregadores-resultado.json.
"""
import json, re, sys, time, unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path
from xml.sax.saxutils import escape

import os
import requests

BASE = Path(os.environ.get("EPG_ALT_WORK", os.path.dirname(os.path.abspath(__file__))))
MISSING = json.load(open(BASE / "em-falta-br.json"))
OUT_XML = Path(os.environ["EPG_IPTV_GUIDES"]) / "guide-br-alt-agregadores.xml"
OUT_JSON = BASE / "agregadores-resultado.json"
BRT = timezone(timedelta(hours=-3))
TODAY = os.environ.get("EPG_WINDOW_START") or datetime.now().strftime("%Y-%m-%d")
_D0 = datetime.strptime(TODAY, "%Y-%m-%d")
DAYS8 = [(_D0 + timedelta(days=i)).strftime("%Y-%m-%d") for i in range(8)]

HDR = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/137.0 Safari/537.36",
       "Accept-Language": "pt-BR"}
S = requests.Session()
FAILURES = []

def fetch(url, timeout=25):
    last = None
    for attempt in range(3):
        try:
            r = S.get(url, headers=HDR, timeout=timeout)
            if r.status_code == 200:
                return r.text
            last = f"HTTP {r.status_code}"
            if r.status_code == 404:
                break
        except Exception as e:
            last = repr(e)
        time.sleep(1.5 * (attempt + 1))
    FAILURES.append({"url": url, "erro": last})
    return None

def norm(s):
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    s = re.sub(r"\b(hd|sd|programacao|tv globo|globo)\b", " ", s)
    return re.sub(r"[^a-z0-9]", "", s)

MNORM = {}
for m in MISSING:
    MNORM.setdefault(norm(m["display_name"]), m)

def xmltv_time(dt):
    return dt.astimezone(BRT).strftime("%Y%m%d%H%M%S -0300")

def parse_iso(s):
    return datetime.fromisoformat(s)

# ---------------- EPG Planet ----------------
EPGPLANET_ALIASES = {
    "eptv-central-sao-carlos-hd": "EPTV.Central.br",
    "eptv-campinas-e-regiao": "EPTV.Campinas.br",
    "inter-tv-alto-litoral-globo-hd": "Inter.TV.Alto.Litoral.br",
    "inter-tv-planicie-tv-globo": "Inter.TV.Planicie.br",
    "nsc-tv-centro-oeste-tv-globo": "NSC.TV.Centro.Oeste.br",
    "rbs-tv-bage-globo": "RBS.TV.Bage.br",
    "rbs-tv-erechim-tv-globo": "RBS.TV.Erechim.br",
    "rbs-tv-pelotas-tv-globo": "RBS.TV.Pelotas.br",
    "rbs-tv-santa-rosa-tv-globo": "RBS.TV.Santa.Rosa.br",
    "record-ric-tv-oeste": "Record.RIC.Oeste.br",
    "record-tv-minas-bh": "Record.Minas.br",
    "record-tv-rio-preto-hd": "Record.Rio.Preto.br",
    "sbt-rede-massa-tv-naipi": "Rede.Massa.Naipi.br",
    "tv-anhanguera-goiania-hd": "TV.Anhanguera.br",
    "tv-pampa-sul-hd-rede-tv": "TV.Pampa.Sul.br",
    "tv-paranaiba-hd-record-tv": "TV.Paranaiba.br",
    "tv-vitoriosa-hd-sbt": "TV.Vitoriosa.br",
    "tv-tem-sjrp-hd": "TV.TEM.Sao.Jose.do.Rio.Preto.br",
    "rbs-tv-hd": "RBS.TV.br",
    "rpc-hd": "RPC.br",
    "globo-rio": "Globo.Rio.br",
}

def epgplanet_channels():
    html = fetch("https://epgplanet.com/br/canais")
    if not html:
        return {}
    pairs = re.findall(r'href="/br/canal/([a-z0-9\-]+)"[^>]*>([^<]{1,80})<', html)
    out = {}
    for slug, name in pairs:
        if slug in EPGPLANET_ALIASES:
            fid = EPGPLANET_ALIASES[slug]
            if fid not in out:
                out[fid] = slug
            continue
        n = norm(name.replace("Programação", ""))
        m = MNORM.get(n) or MNORM.get(norm(slug.replace("-", " ")))
        if m and m["final_id"] not in out:
            out[m["final_id"]] = slug
    return out

def epgplanet_grab(slug):
    progs = []
    for day in DAYS8:
        html = fetch(f"https://epgplanet.com/br/canal/{slug}/{day}")
        if not html:
            continue
        items = re.findall(
            r'<time datetime="([^"]+)">[^<]*</time>\s*<a href="/br/programa/[^"]*"><b>([^<]+)</b></a>(?:\s*—\s*([^<]*))?',
            html)
        for start_s, title, desc in items:
            try:
                start = parse_iso(start_s)
            except ValueError:
                continue
            progs.append({"start": start, "title": title.strip(), "desc": (desc or "").strip()})
        time.sleep(0.12)
    return finish(progs)

# ---------------- Guia de TV (guiadetv.com) ----------------
GUIA_ALIASES = {
    "investigacao-discovery": "ID.br",
    "paramount-network": "Paramount.br",
    "prime-box-brazil": "Prime.Box.Brasil.br",
    "globo-rio-de-janeiro": "Globo.Rio.br",
    "nick-jr-": "Nick.Jr.br",
}

def guia_channels():
    cats = ["variedades", "tv-aberta", "noticias", "infantil", "filmes-e-series", "esportes", "documentarios"]
    slugs = set()
    for c in cats:
        html = fetch(f"https://www.guiadetv.com/categorias/{c}.html")
        if html:
            slugs.update(re.findall(r"/canal/([a-z0-9\-]+)", html))
    out = {}
    for slug in sorted(slugs):
        if slug in GUIA_ALIASES:
            out[GUIA_ALIASES[slug]] = slug
            continue
        m = MNORM.get(norm(slug.replace("-", " ")))
        if m:
            out[m["final_id"]] = slug
    return out

def parse_duration(s):
    s = s.strip()
    m = re.match(r"(?:(\d+)h)?(?:(\d+)min)?$", s)
    if not m:
        return timedelta(minutes=30)
    return timedelta(hours=int(m.group(1) or 0), minutes=int(m.group(2) or 0))

def guia_grab(slug):
    html = fetch(f"https://www.guiadetv.com/canal/{slug}")
    if not html:
        return []
    progs = []
    for start_s, dur, title, desc in re.findall(
            r'<time datetime="([^"]+)"[^>]*>[^<]*</time>\s*<span[^>]*>([^<]+)</span>.*?<a href="/programa/[^"]*"[^>]*>([^<]+)</a>(?:.*?<p[^>]*>([^<]*)</p>)?',
            html, re.S):
        try:
            start = parse_iso(start_s)
        except ValueError:
            continue
        progs.append({"start": start, "stop": start + parse_duration(dur),
                      "title": title.strip(), "desc": (desc or "").strip()})
    return finish(progs)

# ---------------- programacao.tv ----------------
PROG_SLUGS = {
    "FX.br": "fx",
    "COM.Brasil.br": "com-brasil-tv-ao-vivo",
    "Nat.Geo.Wild.br": "nat-geo-wild-ao-vivo",
    "Novo.Tempo.br": "tv-novo-tempo-ao-vivo",
    "Canal.Educacao.br": "canal-educacao-ao-vivo",
    "RedeTV.ES.br": "redetv-sul-ao-vivo",
}

def prog_grab(slug):
    html = fetch(f"https://programacao.tv/{slug}")
    if not html:
        return []
    progs = []
    for day, block in re.findall(r'<div class="day" data-day="([^"]+)">(.*?)(?=<div class="day"|</body|$)', html, re.S):
        for hhmm, title in re.findall(r'<span class="btn time">\s*(\d{2}:\d{2})\s*</span>\s*<p>\s*([^<]+?)\s*</p>', block):
            try:
                start = datetime.fromisoformat(f"{day}T{hhmm}:00").replace(tzinfo=BRT)
            except ValueError:
                continue
            progs.append({"start": start, "title": title.strip(), "desc": ""})
    return finish(progs)

# ---------------- TV Map ----------------
TVMAP_ALIASES = {
    "Investigacao-Discovery-ID": "ID.br",
    "NatGeo-Wild-HD": "Nat.Geo.Wild.br",
    "Prime-Box-Brazil": "Prime.Box.Brasil.br",
    "RAI": "RAI.Italia.br",
    "Sex-Prive-Brasileirinhas": "Sex.Prive.br",
    "The-Golf-Channel": "Golf.Channel.br",
    "TV-Coreia": "TV.Korea.br",
    "TV-Novo-Tempo": "Novo.Tempo.br",
}

def tvmap_channels():
    html = fetch("https://tvmap.com.br/sitemap-channels.xml")
    if not html:
        return {}
    slugs = sorted(set(u.rsplit("/", 1)[-1] for u in re.findall(r"<loc>([^<]+)</loc>", html)
                       if not u.endswith(("/Ontem", "/Amanha"))))
    out = {}
    for slug in slugs:
        if slug in TVMAP_ALIASES:
            out[TVMAP_ALIASES[slug]] = slug
            continue
        m = MNORM.get(norm(slug.replace("-", " ")))
        if m:
            out[m["final_id"]] = slug
    return out

def tvmap_grab(slug):
    progs = []
    for suffix in ["", "/Amanha"]:
        html = fetch(f"https://tvmap.com.br/{slug}{suffix}")
        if not html:
            continue
        m = re.search(r'data-hid="ld-schedule">(.*?)</script>', html, re.S)
        if not m:
            FAILURES.append({"url": f"https://tvmap.com.br/{slug}{suffix}", "erro": "sem bloco ld-schedule"})
            continue
        try:
            data = json.loads(m.group(1))
        except json.JSONDecodeError as e:
            FAILURES.append({"url": f"https://tvmap.com.br/{slug}{suffix}", "erro": f"JSON inválido: {e}"})
            continue
        for el in data.get("itemListElement", []):
            it = el.get("item", {})
            try:
                progs.append({"start": parse_iso(it["startDate"]), "stop": parse_iso(it["endDate"]),
                              "title": (it.get("name") or "").strip(), "desc": (it.get("description") or "").strip()})
            except (KeyError, ValueError):
                continue
        time.sleep(0.12)
    return finish(progs)

# ---------------- comum ----------------
def finish(progs):
    progs = [p for p in progs if p["title"] and p["start"].astimezone(BRT).strftime("%Y-%m-%d") >= TODAY]
    progs.sort(key=lambda p: p["start"])
    seen, out = set(), []
    for p in progs:
        key = (p["start"].isoformat(), p["title"])
        if key in seen:
            continue
        seen.add(key)
        out.append(p)
    for i, p in enumerate(out):
        if "stop" not in p or p["stop"] <= p["start"]:
            p["stop"] = out[i + 1]["start"] if i + 1 < len(out) else p["start"] + timedelta(hours=1)
    return out

def today_example(progs):
    tod = [p for p in progs if p["start"].astimezone(BRT).strftime("%Y-%m-%d") == TODAY]
    if not tod:
        return None
    late = [p for p in tod if p["start"].astimezone(BRT).hour >= 11]
    p = late[0] if late else tod[0]
    return {"hora_brt": p["start"].astimezone(BRT).strftime("%H:%M"), "titulo": p["title"]}

def main():
    recovered = {}
    plan = [
        ("epgplanet.com", epgplanet_channels, epgplanet_grab),
        ("guiadetv.com", guia_channels, guia_grab),
        ("programacao.tv", lambda: dict(PROG_SLUGS), prog_grab),
        ("tvmap.com.br", tvmap_channels, tvmap_grab),
    ]
    for source, channels_fn, grab_fn in plan:
        chans = channels_fn()
        print(f"[{source}] {len(chans)} canais em falta com slug", flush=True)
        for fid, slug in sorted(chans.items()):
            if fid in recovered:
                continue
            progs = grab_fn(slug)
            ex = today_example(progs)
            if ex:
                recovered[fid] = {"fonte": source, "slug": slug, "programas": progs,
                                  "exemplo_hoje": ex,
                                  "dias": sorted(set(p["start"].astimezone(BRT).strftime("%Y-%m-%d") for p in progs))}
                print(f"  OK {fid} <- {source}:{slug} {len(progs)} prog. ex: {ex['hora_brt']} {ex['titulo']}", flush=True)
            else:
                print(f"  -- {fid} <- {source}:{slug} sem programas de {TODAY} ({len(progs)} no total)", flush=True)

    by_id = {m["final_id"]: m for m in MISSING}
    lines = ['<?xml version="1.0" encoding="UTF-8"?>',
             '<!DOCTYPE tv SYSTEM "xmltv.dtd">',
             '<tv generator-info-name="grab_agregadores.py">']
    for fid in sorted(recovered):
        lines.append(f'  <channel id="{escape(fid)}">')
        lines.append(f'    <display-name lang="pt">{escape(by_id[fid]["display_name"])}</display-name>')
        lines.append("  </channel>")
    for fid in sorted(recovered):
        for p in recovered[fid]["programas"]:
            lines.append(f'  <programme start="{xmltv_time(p["start"])}" stop="{xmltv_time(p["stop"])}" channel="{escape(fid)}">')
            lines.append(f'    <title lang="pt">{escape(p["title"])}</title>')
            if p.get("desc"):
                lines.append(f'    <desc lang="pt">{escape(p["desc"][:500])}</desc>')
            lines.append("  </programme>")
    lines.append("</tv>")
    OUT_XML.parent.mkdir(parents=True, exist_ok=True)
    OUT_XML.write_text("\n".join(lines), encoding="utf-8")

    report = {
        "data": TODAY,
        "recuperados": {fid: {"fonte": r["fonte"], "slug": r["slug"],
                              "n_programas": len(r["programas"]), "dias": r["dias"],
                              "exemplo_hoje": r["exemplo_hoje"]}
                        for fid, r in sorted(recovered.items())},
        "falhas": FAILURES,
    }
    OUT_JSON.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\nRecuperados: {len(recovered)} de {len(MISSING)}")
    print(f"Guia: {OUT_XML}")
    print(f"Relatório: {OUT_JSON}")

if __name__ == "__main__":
    main()
