#!/usr/bin/env python3
"""EPG v5: v4 base + reinforced US coverage (US epgshare normalized + iptv-org US guide).

Sources:
- epgshare01 base files for PT/UK/US/ES/BR/FR/IT/CA.
- epgshare01 alias-only extracts (CZ/PL/RO/HU/RS/CH/LU/BR2).
- iptv-org/epg guide files for operator and targeted foreign sites.
- Kuriakos Cine official weekly schedule.
- MyRadioOnline schema schedules for Antena 1/2/3.

Prototype only: writes to proactivity folder, does not publish.
"""
import copy
import gc
import gzip
import html
import os
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

BASE_SOURCES = [
    ("PT", "https://epgshare01.online/epgshare01/epg_ripper_PT1.xml.gz"),
    ("UK", "https://epgshare01.online/epgshare01/epg_ripper_UK1.xml.gz"),
    ("ES", "https://epgshare01.online/epgshare01/epg_ripper_ES1.xml.gz"),
    ("FR", "https://epgshare01.online/epgshare01/epg_ripper_FR1.xml.gz"),
    ("IT", "https://epgshare01.online/epgshare01/epg_ripper_IT1.xml.gz"),
    ("CA", "https://epgshare01.online/epgshare01/epg_ripper_CA2.xml.gz"),
]

# alias-only epgshare extracts: source_id -> [(new_id, display), ...]
EXTRA = [
    ("CZ", "https://epgshare01.online/epgshare01/epg_ripper_CZ1.xml.gz", {
        "Eurochannel.cz": [("EuroChannel.pt", "EuroChannel")],
        "Filmbox+.festival.cz": [("FilmBox.Festival.pt", "FilmBox+ Festival")],
        "Jazz.Premium.cz": [("Jazz.Premium.pt", "Jazz Premium")],
        "Classical.Harmony.cz": [("Classical.Harmony.pt", "Classical Harmony")],
        "DJazz.cz": [("Djazz.TV.pt", "Djazz TV"), ("Stingray.Djazz.pt", "Stingray Djazz")],
    }),
    ("PL", "https://epgshare01.online/epgshare01/epg_ripper_PL1.xml.gz", {
        "360TuneBox.pl": [("360.TuneBox.pt", "360 TuneBox")],
        "FunBox.UHD.pl": [("FunBox.pt", "FunBox"), ("FunBox.4K.pt", "FunBox 4K")],
    }),
    ("RO", "https://epgshare01.online/epgshare01/epg_ripper_RO1.xml.gz", {
        "Jimjam.ro": [("JimJam.pt", "JimJam")],
        "Fast.&.FunBox.HD.ro": [("Fast.FunBox.pt", "Fast&FunBox")],
        "Digi.24.ro": [("DIGI.24.pt", "DIGI 24")],
        "Music.Channel.ro": [("Music.Channel.pt", "Music Channel")],
        "UTV.ro": [("UTV.pt", "UTV")],
        "MyZen.4K.ro": [("MyZen.TV.4K.pt", "MyZen TV 4K")],
        "Stingray.Classica.ro": [("Classica.TV.pt", "Classica TV"), ("Stingray.Classica.pt", "Stingray Classica")],
        "Stingray.Djazz.ro": [("Djazz.TV.pt", "Djazz TV"), ("Stingray.Djazz.pt", "Stingray Djazz")],
        "LUXE.TV.ro": [("Luxe.TV.pt", "Luxe TV")],
        "FunBox.UHD.ro": [("FunBox.pt", "FunBox"), ("FunBox.4K.pt", "FunBox 4K")],
    }),
    ("HU", "https://epgshare01.online/epgshare01/epg_ripper_HU1.xml.gz", {
        "Gametoon.hu": [("Gametoon.pt", "Gametoon")],
    }),
    ("RS", "https://epgshare01.online/epgshare01/epg_ripper_RS1.xml.gz", {
        "Fight.Box.rs": [("FightBox.pt", "FightBox")],
    }),
    ("CH", "https://epgshare01.online/epgshare01/epg_ripper_CH1.xml.gz", {
        "SIC.Internacional.ch": [("SIC.Internacional.pt", "SIC Internacional")],
        "Phoenix.Info.News.ch": [("Phoenix.Info.News.pt", "Phoenix Info News")],
        "myZenTV.4K.ch": [("MyZen.TV.4K.pt", "MyZen TV 4K")],
    }),
    ("LU", "https://epgshare01.online/epgshare01/epg_ripper_LU1.xml.gz", {
        "Fashion.TV.UHD.lu": [("Fashion.TV.4K.pt", "Fashion TV 4K")],
        "RMC.Sport.1.lu": [("MCS.TV.pt", "MCS TV"), ("Kombat.Sport.pt", "Kombat Sport")],
    }),
    ("BR2", "https://epgshare01.online/epgshare01/epg_ripper_BR2.xml.gz", {
        "SIC.International.br": [("SIC.Internacional.pt", "SIC Internacional")],
    }),
]

BASE_ALIASES = {
    "BBC.NEWS.HD.uk": [("BBC.News.pt", "BBC News")],
    "CNN.International.us2": [("CNN.International.pt", "CNN International")],
    "CNN.International.us": [("CNN.International.pt", "CNN International")],
    "BFM.TV.fr": [("BFM.TV.pt", "BFM TV")],
    "i24.News.English.us2": [("i24.News.pt", "i24 News")],
    "i24.News.us": [("i24.News.pt", "i24 News")],
    "Zee.TV.HD.uk": [("Zee.TV.pt", "Zee TV")],
    "DocuBox.HD.fr": [("DocuBox.pt", "DocuBox")],
    "SciFi.es": [("SciFi.pt", "SciFi")],
    "Real.Madrid.TV.es": [("Real.Madrid.TV.pt", "Real Madrid TV")],
    "TVI.Reality.HD.pt": [("tvi.reality.pt", "TVI Reality")],
    "TVI.Internacional.pt": [("tvi.internacional.pt", "TVI Internacional")],
    "RTP.1.HD.pt": [("RTP1.pt", "RTP1")],
    "RTP.2.HD.pt": [("RTP2.pt", "RTP2")],
    "TVI.HD.pt": [("TVI.pt", "TVI")],
    "Mezzo.fr": [("Mezzo.pt", "Mezzo")],
    "Mezzo.Live.HD.fr": [("Mezzo.Live.pt", "Mezzo Live"), ("Mezzo.Live.HD.pt", "Mezzo Live HD")],
    "Mezzo.Live.HD.pt": [("Mezzo.Live.pt", "Mezzo Live")],
    "Stingray.iConcerts.HD.pt": [("Stingray.iConcerts.pt", "Stingray iConcerts")],
    "Canal.NOS.HD.pt": [("Canal.NOS.pt", "Canal NOS")],
    "ZAP.Viva.HD.pt": [("ZAP.Viva.pt", "ZAP Viva")],
    "Phoenix.Info.News.us2": [("Phoenix.Info.News.pt", "Phoenix Info News")],
    "Phoenix.Info.News.us": [("Phoenix.Info.News.pt", "Phoenix Info News")],
    "RMC.Sport.1.fr": [("MCS.TV.pt", "MCS TV"), ("Kombat.Sport.pt", "Kombat Sport")],
    "VinTV.pt": [("Biggs.pt", "Biggs")],
    "Stingray.Classica.es": [("Classica.TV.pt", "Classica TV"), ("Stingray.Classica.pt", "Stingray Classica")],
    "Fashion.TV.pt": [("Fashion.TV.4K.pt", "Fashion TV 4K")],
    "MyZen.TV.pt": [("MyZen.TV.4K.pt", "MyZen TV 4K")],
}

# iptv-org guide mapping: guide filename -> {xmltv_id: [(new_id, display), ...]}
IPTV_MAP = {
    "meo.pt.xml": {
        "KanucaTV.ao@SD": [("Kanuca.TV.pt", "Kanuca TV")],
        "BomSomTV.pt@SD": [("Bom.Som.TV.pt", "Bom Som TV")],
        "TvBrasilInternacional.br@SD": [("TV.Brasil.Internacional.pt", "TV Brasil Internacional")],
        "KuriakosTV.pt@SD": [("Kuriakos.TV.pt", "Kuriakos TV")],
        "FashionTVUHD.fr@SD": [("Fashion.TV.4K.pt", "Fashion TV 4K")],
        "FashionTVEurope.fr@SD": [("Fashion.TV.pt", "Fashion TV")],
        "StingrayClassica.ca@SD": [("Classica.TV.pt", "Classica TV"), ("Stingray.Classica.pt", "Stingray Classica")],
        "StingrayDJAZZ.ca@SD": [("Djazz.TV.pt", "Djazz TV"), ("Stingray.Djazz.pt", "Stingray Djazz")],
        "HGTV.pt@SD": [("HGTV.pt", "HGTV")],
        "VinTV.pt@HD": [("VinTV.pt", "VinTV"), ("Biggs.pt", "Biggs")],
        "Gametoon.nl@SD": [("Gametoon.pt", "Gametoon")],
        "Mezzo.fr@SD": [("Mezzo.pt", "Mezzo")],
        "MezzoLive.fr@SD": [("Mezzo.Live.pt", "Mezzo Live")],
        "StingrayiConcerts.ca@SD": [("Stingray.iConcerts.pt", "Stingray iConcerts")],
        "AfroMusicChannel.ao@SD": [("Afro.Music.Channel.pt", "Afro Music Channel")],
        "CacaePesca.pt@SD": [("Caça.e.Pesca.pt", "Caça e Pesca")],
        "NewBrasil.br@SD": [("New.Brasil.pt", "New Brasil")],
        "OneToroTV.es@SD": [("OneToro.TV.pt", "OneToro TV")],
    },
    "nostv.pt.xml": {
        "BNTWorld.bg@SD": [("BNT.World.pt", "BNT World")],
        "CanalConvidado.pt@SD": [("Canal.Convidado.pt", "Canal Convidado")],
        "CanalGaleria.pt@SD": [("Canal.Galeria.pt", "Canal Galeria")],
        "HGTV.us@Portugal": [("HGTV.pt", "HGTV")],
        "HorseTV.us@SD": [("Horse.TV.pt", "Horse TV")],
        "KuriakosTV.pt@SD": [("Kuriakos.TV.pt", "Kuriakos TV")],
        "MyZenTV.fr@SD": [("MyZen.TV.pt", "MyZen TV")],
        "ZapViva.ao@SD": [("ZAP.Viva.pt", "ZAP Viva"), ("ZAP.Viva.HD.pt", "ZAP Viva HD")],
        "VinTV.pt@HD": [("VinTV.pt", "VinTV"), ("Biggs.pt", "Biggs")],
        "Mezzo.fr@SD": [("Mezzo.pt", "Mezzo")],
        "MezzoLive.fr@SD": [("Mezzo.Live.pt", "Mezzo Live")],
        "StingrayiConcerts.ca@SD": [("Stingray.iConcerts.pt", "Stingray iConcerts")],
        "AfroMusicChannel.ao@SD": [("Afro.Music.Channel.pt", "Afro Music Channel")],
        "CacaePesca.pt@SD": [("Caça.e.Pesca.pt", "Caça e Pesca")],
        "NewBrasil.br@SD": [("New.Brasil.pt", "New Brasil")],
        "OneToroTV.es@SD": [("OneToro.TV.pt", "OneToro TV")],
    },
    "vodafone.pt.xml": {
        "InsightTV.pt@HD": [("Insight.TV.pt", "Insight TV")],
        "KuriakosTV.pt@HD": [("Kuriakos.TV.pt", "Kuriakos TV")],
        "LuxeTV.pt@HD": [("Luxe.TV.pt", "Luxe TV")],
        "MyZenTV.pt@HD": [("MyZen.TV.pt", "MyZen TV")],
        "PhoenixInfoNews.hk@SD": [("Phoenix.Info.News.pt", "Phoenix Info News")],
        "DocuBox.pt@HD": [("DocuBox.pt", "DocuBox")],
        "EurochannelPT.pt@HD": [("EuroChannel.pt", "EuroChannel")],
        "FastFunBox.pt@HD": [("Fast.FunBox.pt", "Fast&FunBox")],
        "Fightbox.pt@HD": [("FightBox.pt", "FightBox")],
        "Gametoon.pt@HD": [("Gametoon.pt", "Gametoon")],
        "HGTV.pt@HD": [("HGTV.pt", "HGTV")],
        "OneToroTV.pt@HD": [("OneToro.TV.pt", "OneToro TV")],
        "VinTV.pt@HD": [("VinTV.pt", "VinTV"), ("Biggs.pt", "Biggs")],
        "MEZZO.pt@SD": [("Mezzo.pt", "Mezzo")],
        "MezzoLive.pt@HD": [("Mezzo.Live.pt", "Mezzo Live")],
        "AfroMusicChannel.pt@HD": [("Afro.Music.Channel.pt", "Afro Music Channel")],
        "CacaePesca.pt@SD": [("Caça.e.Pesca.pt", "Caça e Pesca")],
    },
    "tvi.iol.pt.xml": {
        "TVIFiccao.pt@SD": [("tvi.ficcao.pt", "TVI Ficção"), ("TVI.Ficcao.pt", "TVI Ficção")],
        # TVI África: emissões cessadas a 31/12/2025; sem programas novos.
        "TVIInternacional.pt@SD": [("TVI.Internacional.pt", "TVI Internacional"), ("tvi.internacional.pt", "TVI Internacional")],
        "TVIReality.pt@SD": [("TVI.Reality.HD.pt", "TVI Reality"), ("tvi.reality.pt", "TVI Reality")],
    },
    "zap.co.ao.xml": {
        "BomSomTV.pt@SD": [("Bom.Som.TV.pt", "Bom Som TV")],
        "MyMusicChannel.ao@SD": [("My.Music.Channel.pt", "My Music Channel")],
        "ZapViva.ao@SD": [("ZAP.Viva.pt", "ZAP Viva"), ("ZAP.Viva.HD.pt", "ZAP Viva HD")],
        "StingrayiConcerts.ca@SD": [("Stingray.iConcerts.pt", "Stingray iConcerts")],
    },
    "programetv.ro.xml": {
        "Digi24.ro@SD": [("DIGI.24.pt", "DIGI 24")],
        "MusicChannel.ro@SD": [("Music.Channel.pt", "Music Channel")],
        "UTV.ro@SD": [("UTV.pt", "UTV")],
        "JimJam.ro@SD": [("JimJam.pt", "JimJam")],
        "LuxeTV.lu@SD": [("Luxe.TV.pt", "Luxe TV")],
        "StingrayClassica.ca@SD": [("Classica.TV.pt", "Classica TV"), ("Stingray.Classica.pt", "Stingray Classica")],
        "StingrayDJAZZ.ca@SD": [("Djazz.TV.pt", "Djazz TV"), ("Stingray.Djazz.pt", "Stingray Djazz")],
        "MyZenTV.fr@SD": [("MyZen.TV.pt", "MyZen TV")],
        "FunBoxUHD.nl@SD": [("FunBox.pt", "FunBox"), ("FunBox.4K.pt", "FunBox 4K")],
        "Mezzo.fr@SD": [("Mezzo.pt", "Mezzo")],
        "MezzoLive.fr@SD": [("Mezzo.Live.pt", "Mezzo Live")],
        "StingrayiConcerts.ca@SD": [("Stingray.iConcerts.pt", "Stingray iConcerts")],
    },
    "chaines-tv.orange.fr.xml": {
        "SICInternacional.pt@SD": [("SIC.Internacional.pt", "SIC Internacional")],
        "PhoenixInfoNewsChannel.hk@SD": [("Phoenix.Info.News.pt", "Phoenix Info News")],
        "LuxeTV.lu@SD": [("Luxe.TV.pt", "Luxe TV")],
        "MyZenTV.fr@SD": [("MyZen.TV.pt", "MyZen TV")],
        "RealMadridTV.es@SD": [("Real.Madrid.TV.pt", "Real Madrid TV")],
        "StingrayClassica.ca@SD": [("Classica.TV.pt", "Classica TV"), ("Stingray.Classica.pt", "Stingray Classica")],
        "Mezzo.fr@SD": [("Mezzo.pt", "Mezzo")],
        "MezzoLive.fr@SD": [("Mezzo.Live.pt", "Mezzo Live")],
    },
    "tv.sfr.fr.xml": {
        "SICInternacional.pt@SD": [("SIC.Internacional.pt", "SIC Internacional")],
        "PhoenixInfoNewsChannel.hk@SD": [("Phoenix.Info.News.pt", "Phoenix Info News")],
        "LuxeTV.lu@SD": [("Luxe.TV.pt", "Luxe TV")],
        "MyZenTV.fr@SD": [("MyZen.TV.pt", "MyZen TV")],
        "RealMadridTV.es@SD": [("Real.Madrid.TV.pt", "Real Madrid TV")],
        "RMCSport1.fr@SD": [("MCS.TV.pt", "MCS TV"), ("Kombat.Sport.pt", "Kombat Sport")],
        "DocuBox.nl@SD": [("DocuBox.pt", "DocuBox")],
        "Mezzo.fr@SD": [("Mezzo.pt", "Mezzo")],
        "MezzoLive.fr@SD": [("Mezzo.Live.pt", "Mezzo Live")],
    },
    "tv.blue.ch.xml": {
        "SICInternacional.pt@SD": [("SIC.Internacional.pt", "SIC Internacional")],
        "PhoenixInfoNewsChannel.hk@SD": [("Phoenix.Info.News.pt", "Phoenix Info News")],
        "InsightTV.nl@SD": [("Insight.TV.pt", "Insight TV")],
        "Digi24.ro@SD": [("DIGI.24.pt", "DIGI 24")],
        "KuriakosTV.pt@SD": [("Kuriakos.TV.pt", "Kuriakos TV")],
        "MyZenTV4K.fr@SD": [("MyZen.TV.4K.pt", "MyZen TV 4K")],
        "StingrayClassica.ca@SD": [("Classica.TV.pt", "Classica TV"), ("Stingray.Classica.pt", "Stingray Classica")],
        "StingrayDJAZZ.ca@SD": [("Djazz.TV.pt", "Djazz TV"), ("Stingray.Djazz.pt", "Stingray Djazz")],
        "StingrayiConcerts.ca@SD": [("Stingray.iConcerts.pt", "Stingray iConcerts")],
        "FunBoxUHD.nl@SD": [("FunBox.pt", "FunBox"), ("FunBox.4K.pt", "FunBox 4K")],
        "Mezzo.fr@SD": [("Mezzo.pt", "Mezzo")],
        "MezzoLive.fr@SD": [("Mezzo.Live.pt", "Mezzo Live")],
    },
    "webtv.delta.nl.xml": {
        "InsightTV.nl@SD": [("Insight.TV.pt", "Insight TV")],
        "StingrayClassica.ca@SD": [("Classica.TV.pt", "Classica TV"), ("Stingray.Classica.pt", "Stingray Classica")],
        "StingrayDJAZZ.ca@SD": [("Djazz.TV.pt", "Djazz TV"), ("Stingray.Djazz.pt", "Stingray Djazz")],
        "StingrayiConcerts.ca@SD": [("Stingray.iConcerts.pt", "Stingray iConcerts")],
        "Mezzo.fr@SD": [("Mezzo.pt", "Mezzo")],
    },
    "meuguia.tv.xml": {
        "SICInternacional.pt@SD": [("SIC.Internacional.pt", "SIC Internacional")],
    },
}

GUIDE_DIRS = [
    os.environ.get("EPG_IPTV_GUIDES", ""),
    "/home/hatch/workspace/epg/iptv-org-guides",
    "/home/hatch/workspace/epg/iptv-org-epg/guides",
    "/tmp/iptv-org-epg/guides",
]

def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 EPG-builder"})
    with urllib.request.urlopen(req, timeout=120) as r:
        data = r.read()
    if url.endswith(".gz") or data[:2] == b"\x1f\x8b":
        data = gzip.decompress(data)
    return data

def fetch_text(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 EPG-builder"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return r.read().decode("utf-8", "ignore")

def parse_dt(s):
    s = (s or "").strip()
    try:
        return datetime.strptime(s, "%Y%m%d%H%M%S %z").astimezone(timezone.utc)
    except Exception:
        pass
    try:
        return datetime.strptime(s[:14], "%Y%m%d%H%M%S").replace(tzinfo=timezone.utc)
    except Exception:
        return None

def fmt_dt(dt):
    return dt.astimezone(timezone.utc).strftime("%Y%m%d%H%M%S +0000")

now = datetime.now(timezone.utc)
# Reconstrução: janela fresca de oito dias a partir de hoje.
_win_env = os.environ.get("EPG_WINDOW_START", "")
if _win_env:
    _d = datetime.strptime(_win_env, "%Y-%m-%d")
    _data = _d.date()
else:
    _data = now.astimezone(ZoneInfo("Europe/Lisbon")).date()
win_start = datetime(_data.year, _data.month, _data.day,
                     tzinfo=ZoneInfo("Europe/Lisbon")) \
    .astimezone(timezone.utc)
win_end = win_start + timedelta(days=8) - timedelta(seconds=1)
channels, programmes, seen = {}, [], set()
report = []

def make_channel(src_ch, new_id, display):
    ch = ET.Element("channel", {"id": new_id})
    dn = ET.SubElement(ch, "display-name")
    dn.text = display
    if src_ch is not None:
        icon = src_ch.find("icon")
        if icon is not None and icon.get("src"):
            ch.append(copy.deepcopy(icon))
    return ch

def ensure_channel(new_id, display, src_ch=None):
    if new_id not in channels:
        channels[new_id] = make_channel(src_ch, new_id, display)
    elif src_ch is not None and channels[new_id].find("icon") is None:
        icon = src_ch.find("icon")
        if icon is not None and icon.get("src"):
            channels[new_id].append(copy.deepcopy(icon))

intervals = {}
kept_by_interval = {}
# Programas de preenchimento têm registo separado: nunca bloqueiam
# um programa real sobreposto e nunca fornecem elementos a um
# programa real. Um preenchimento só fica no ficheiro perante
# ausência de programa real sobreposto (limpeza final).
filler_intervals = {}
filler_by_interval = {}
# Identificadores finais de canais Pluto (camadas Pluto e guia
# Pluto US), para contagem de desc_255_restantes.
PLUTO_FINAIS = set()
PLACEHOLDER_TITLES = {
    "Channel No Longer Available",
    "Canal no disponible",
    "Pck Preview",
    "COMUNICADO IMPORTANTE",
    "Canal Não Disponível",
    "Chaîne des communautés de langue portugaise",
    "Informação Não Disponibilizada Pelo Canal",
    "Des journaux, des reportages, des bulletins sur les affaires et la finance internationale",
}
# Texto de preenchimento provado nas guias Pluto da recolha:
# desc «no info available» com título igual ao nome do canal ou
# com duração longa (programa único a cobrir a janela).
DESC_PREENCHIMENTO = {"no info available", "no information available"}
DURACAO_PREENCHIMENTO_LONGO = timedelta(hours=24)


def _norm_simples(s):
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", " ", (s or "").lower())).strip()


def _display_canal(cid):
    ch = channels.get(cid)
    if ch is None:
        return ""
    dn = ch.find("display-name")
    return (dn.text or "").strip() if dn is not None else ""


def _eh_preenchimento_el(pr, display=""):
    title_el = pr.find("title")
    title_text = ((title_el.text if title_el is not None else "") or "").strip()
    if title_text in PLACEHOLDER_TITLES:
        return True
    desc_el = pr.find("desc")
    desc_text = _norm_simples(desc_el.text if desc_el is not None else "")
    if desc_text not in DESC_PREENCHIMENTO:
        return False
    if display and _norm_simples(title_text) == _norm_simples(display):
        return True
    start = parse_dt(pr.get("start", ""))
    stop = parse_dt(pr.get("stop", ""))
    if start is not None and stop is not None and stop - start >= DURACAO_PREENCHIMENTO_LONGO:
        return True
    return False


def _desc_texto(el):
    return (el.text or "") if el is not None else ""


def _substituir_desc_prefixo(kept, donor):
    """Substitui o desc mantido pelo desc dador perante prefixo
    estrito mais longo, por língua. Desc mantido vazio ou só com
    espaços recebe o desc dador. Devolve True perante alteração."""
    changed = False
    for new_desc in donor.findall("desc"):
        nt = _desc_texto(new_desc)
        if not nt.strip():
            continue
        lang = new_desc.get("lang")
        kept_desc = None
        for cand in kept.findall("desc"):
            if cand.get("lang") == lang:
                kept_desc = cand
                break
        if kept_desc is None:
            kept.append(copy.deepcopy(new_desc))
            changed = True
            continue
        kt = _desc_texto(kept_desc)
        if not kt.strip():
            idx = list(kept).index(kept_desc)
            kept.remove(kept_desc)
            kept.insert(idx, copy.deepcopy(new_desc))
            changed = True
        elif len(nt) > len(kt) and nt.startswith(kt):
            idx = list(kept).index(kept_desc)
            kept.remove(kept_desc)
            kept.insert(idx, copy.deepcopy(new_desc))
            changed = True
    return changed


def _intervalo_sobreposto(lst, start, stop):
    import bisect
    starts = [iv[0] for iv in lst]
    i = bisect.bisect_right(starts, start)
    if i > 0 and start < lst[i - 1][1]:
        return lst[i - 1], i
    if i < len(lst) and stop > lst[i][0]:
        return lst[i], i
    return None, i


def add_programme(pr, new_id, skip_placeholders=False):
    start = parse_dt(pr.get("start", ""))
    stop = parse_dt(pr.get("stop", ""))
    if start is None or not (win_start <= start <= win_end):
        return 0
    if stop is None or stop <= start:
        stop = start + timedelta(minutes=30)
    key = (new_id, pr.get("start"), pr.get("stop"))
    # A chave vista não bloqueia a fusão: um dador com o mesmo
    # início e fim ainda enriquece o programa mantido (prefixo
    # estrito mais longo). A chave só evita inserção duplicada.
    eh_fill = _eh_preenchimento_el(pr, _display_canal(new_id))
    if skip_placeholders:
        # semântica anterior preservada nas vias mapeadas:
        # títulos de preenchimento declarados saem por completo
        title_el = pr.find("title")
        title_text = ((title_el.text if title_el is not None else "") or "").strip()
        if title_text in PLACEHOLDER_TITLES:
            return 0
    lst = intervals.setdefault(new_id, [])
    overlap_iv, i = _intervalo_sobreposto(lst, start, stop)
    if eh_fill:
        # Preenchimento nunca bloqueia nem fornece elementos:
        # perante programa real sobreposto, sai sem doar nada.
        if overlap_iv is not None:
            return 0
        flst = filler_intervals.setdefault(new_id, [])
        f_overlap, fi = _intervalo_sobreposto(flst, start, stop)
        if f_overlap is not None:
            return 0
        flst.insert(fi, (start, stop))
        seen.add(key)
        p = copy.deepcopy(pr)
        p.set("channel", new_id)
        programmes.append((new_id, pr.get("start", ""), ET.tostring(p, encoding="utf-8")))
        filler_by_interval.setdefault(new_id, {})[(start, stop)] = len(programmes) - 1
        return 1
    if overlap_iv is not None:
        kept_idx = kept_by_interval.get(new_id, {}).get(overlap_iv)
        if kept_idx is not None:
            kept = ET.fromstring(programmes[kept_idx][2])
            changed = _substituir_desc_prefixo(kept, pr)
            for tag in ("category", "sub-title", "episode-num", "date", "icon"):
                if kept.find(tag) is None and pr.find(tag) is not None:
                    kept.append(copy.deepcopy(pr.find(tag)))
                    changed = True
            kept_title = kept.find("title")
            new_title = pr.find("title")
            if kept_title is not None and new_title is not None:
                kt = (kept_title.text or "").strip()
                nt = (new_title.text or "").strip()
                if kt in ("VT", "Programa", "") and len(nt) > len(kt):
                    kept_title.text = nt
                    changed = True
            if changed:
                programmes[kept_idx] = (programmes[kept_idx][0], programmes[kept_idx][1], ET.tostring(kept, encoding="utf-8"))
        return 0
    if key in seen:
        return 0
    lst.insert(i, (start, stop))
    seen.add(key)
    p = copy.deepcopy(pr)
    p.set("channel", new_id)
    # Programa real com desc de preenchimento: o desc sai para
    # um dador posterior poder preencher o resumo em falta.
    for desc_el in p.findall("desc"):
        if _norm_simples(desc_el.text) in DESC_PREENCHIMENTO:
            p.remove(desc_el)
    programmes.append((new_id, pr.get("start", ""), ET.tostring(p, encoding="utf-8")))
    kept_by_interval.setdefault(new_id, {})[(start, stop)] = len(programmes) - 1
    return 1


def _remover_preenchimento_sobreposto():
    """Retira preenchimentos sobrepostos a programas reais do
    mesmo canal. Preenchimento sem programa real sobreposto fica."""
    remover = set()
    for cid, fmap in filler_by_interval.items():
        reais = intervals.get(cid, [])
        if not reais:
            continue
        for (fs, fe), idx in fmap.items():
            if any(fs < re_ and fe > rs for rs, re_ in reais):
                remover.add(idx)
    if remover:
        programmes[:] = [p for j, p in enumerate(programmes) if j not in remover]
    return len(remover)


# Consulta à API Pluto perante resumo a 255 caracteres (tecto
# provado na fonte v2). Sem texto integral provado noutro
# endpoint, o resumo fica e entra em desc_255_restantes.
PLUTO_API_URL_TEMPLATE = os.environ.get(
    "PLUTO_API_URL_TEMPLATE", "https://api.pluto.tv/v2/channels/{id}")
_HEX24 = re.compile(r"([0-9a-f]{24})")


def _candidatos_api_pluto(dados):
    linhas = []
    if not isinstance(dados, dict):
        return linhas
    timelines = dados.get("timelines") or dados.get("timeline") or []
    if isinstance(timelines, dict):
        timelines = [timelines]
    for tl in timelines:
        if not isinstance(tl, dict):
            continue
        ep = tl.get("episode") or {}
        if not isinstance(ep, dict):
            ep = {}
        desc = (ep.get("description") or tl.get("description")
                or ep.get("summary") or tl.get("summary") or "")
        titulo = (ep.get("name") or tl.get("title") or ep.get("title") or "")
        inicio = (tl.get("start") or tl.get("startTime") or ep.get("start") or "")
        if desc:
            linhas.append((str(inicio), str(titulo), str(desc)))
    return linhas


def _consultar_api_pluto(hexid, fetcher=None):
    url = PLUTO_API_URL_TEMPLATE.format(id=hexid)
    try:
        bruto = fetcher(url) if fetcher is not None else fetch_text(url)
        dados = bruto if isinstance(bruto, dict) else __import__("json").loads(bruto)
    except Exception:
        return []
    return _candidatos_api_pluto(dados)


def _desc_api_mais_longo(desc_actual, candidatos, titulo=""):
    actual = desc_actual or ""
    if not actual.strip():
        return None
    titulo_norm = _norm_simples(titulo)
    melhor = None
    for _inicio, cand_titulo, cand_desc in candidatos:
        if len(cand_desc) <= len(actual):
            continue
        if not cand_desc.startswith(actual):
            continue
        if titulo_norm and _norm_simples(cand_titulo) == titulo_norm:
            return cand_desc
        if melhor is None:
            melhor = cand_desc
    return melhor


def _enriquecer_pluto_api(fetcher=None):
    """Enriquece resumos Pluto a 255 caracteres pela API e
    devolve (enriquecidos, desc_255_restantes)."""
    por_canal = {}
    for idx, (cid, _start_s, blob) in enumerate(programmes):
        m = _HEX24.match(cid or "")
        if not m:
            continue
        el = ET.fromstring(blob)
        for desc_el in el.findall("desc"):
            if len(desc_el.text or "") == 255:
                por_canal.setdefault(m.group(1), []).append(idx)
                break
    enriquecidos = 0
    for hexid, idxs in por_canal.items():
        candidatos = _consultar_api_pluto(hexid, fetcher=fetcher)
        if not candidatos:
            continue
        for idx in idxs:
            cid, start_s, blob = programmes[idx]
            el = ET.fromstring(blob)
            titulo_el = el.find("title")
            titulo = (titulo_el.text or "") if titulo_el is not None else ""
            changed = False
            for desc_el in el.findall("desc"):
                if len(desc_el.text or "") != 255:
                    continue
                novo = _desc_api_mais_longo(desc_el.text or "", candidatos, titulo)
                if novo:
                    desc_el.text = novo
                    changed = True
            if changed:
                programmes[idx] = (cid, start_s, ET.tostring(el, encoding="utf-8"))
                enriquecidos += 1
    restantes = 0
    for cid, _start_s, blob in programmes:
        if cid not in PLUTO_FINAIS and not _HEX24.match(cid or ""):
            continue
        el = ET.fromstring(blob)
        if any(len(d.text or "") == 255 for d in el.findall("desc")):
            restantes += 1
    return enriquecidos, restantes

# --- Enriquecimento Pluto: fonte original e elementos TiviMate ---
# Fonte original: API oficial Pluto TV por região, com títulos de
# episódio, resumos, género, classificação e data reais. Os guias
# i.mjh.nz derivam da mesma API, sem uso como fonte. Nos
# programas Pluto ficam só os elementos que o TiviMate mostra:
# title, sub-title, desc, category, episode-num, date e rating,
# mais credits perante dúvida registada. Elementos sem uso no
# TiviMate saem: icon de programa, previously-shown, premiere,
# new, subtitles, audio, video, length, url, country, language,
# orig-language, star-rating, review e restantes fora da lista.
_PLUTO_MANTER = {"title", "sub-title", "desc", "credits", "date",
                 "category", "episode-num", "rating"}
_PLUTO_REGIOES = {
    "au": "203.10.1.1", "br": "200.160.1.1", "ca": "142.115.1.1",
    "de": "85.214.1.1", "dk": "87.72.1.1", "es": "83.55.1.1",
    "fi": "91.155.10.1", "fr": "90.1.1.1", "gb": "86.1.1.1",
    "it": "93.45.1.1", "mx": "189.200.1.1", "no": "88.88.1.1",
    "se": "83.249.1.1", "us": "8.8.8.8",
}
_MJH_PLUTO_PAISES = ("br", "ca", "de", "dk", "es", "fr", "gb",
                     "it", "mx", "no", "se", "us")

def _fetch_retry(url, headers=None, tentativas=3):
    ultimo = None
    for _t in range(tentativas):
        try:
            req = urllib.request.Request(
                url, headers=headers or {"User-Agent": "Mozilla/5.0 EPG-builder"})
            with urllib.request.urlopen(req, timeout=90) as r:
                dados = r.read()
            if url.endswith(".gz") or dados[:2] == b"\x1f\x8b":
                dados = gzip.decompress(dados)
            return dados
        except Exception as e:
            ultimo = e
    raise ultimo

def _chave14(texto):
    return re.sub(r"\D", "", texto or "")[:14]

def _dador_pluto_vazio():
    return {"titulo": "", "epnome": "", "serie": "", "season": None,
            "number": None, "desc": "", "desc_alt": "", "categorias": [],
            "rating": "", "data": "", "ep_onscreen": ""}

def _boot_pluto(ip):
    """Sessão oficial Pluto TV com região confirmada no boot."""
    import json as _json
    url = ("https://boot.pluto.tv/v4/start?appName=web&appVersion=9.0.0"
           "&deviceVersion=120.0.0&deviceModel=web&deviceMake=chrome"
           "&deviceType=web&clientID=00000000-0000-4000-8000-000000000001"
           "&clientModelNumber=1.0.0")
    bruto = _fetch_retry(url, headers={
        "User-Agent": "Mozilla/5.0 EPG-builder", "X-Forwarded-For": ip})
    boot = _json.loads(bruto)
    sessao = boot.get("session") or {}
    pais = (boot.get("countryCode") or sessao.get("countryCode")
            or sessao.get("country") or "")
    return str(pais).upper(), boot.get("sessionToken") or ""

def _indice_pluto_api():
    """Índice de dadores da API oficial Pluto TV por região, com
    região confirmada no boot e janelas diárias sobre a janela
    da construção: hash -> lista ordenada de (inicio14, fim14,
    dador). Fonte única Pluto: sem guias de terceiros."""
    import json as _json
    indice = {}
    vistos = set()
    for cc, ip in _PLUTO_REGIOES.items():
        try:
            pais, token = _boot_pluto(ip)
        except Exception as e:
            print(f"PLUTO API boot ausente {cc}: {e}", file=sys.stderr)
            continue
        if pais and pais != cc.upper():
            print(f"PLUTO API regiao {cc}: boot devolveu {pais}", file=sys.stderr)
        cabecalhos = {"User-Agent": "Mozilla/5.0 EPG-builder",
                      "X-Forwarded-For": ip}
        if token:
            cabecalhos["Authorization"] = "Bearer " + token
        n = 0
        dia = win_start
        while dia < win_end:
            ini_s = dia.strftime("%Y-%m-%dT%H:%M:%SZ")
            fim_s = (dia + timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
            url = f"https://api.pluto.tv/v2/channels?start={ini_s}&stop={fim_s}"
            try:
                bruto = _fetch_retry(url, headers=cabecalhos)
                canais = _json.loads(bruto)
            except Exception as e:
                print(f"PLUTO API janela ausente {cc} {ini_s}: {e}", file=sys.stderr)
                dia += timedelta(days=1)
                continue
            if isinstance(canais, dict):
                canais = canais.get("channels") or []
            for canal in canais:
                if not isinstance(canal, dict):
                    continue
                hexid = canal.get("_id") or ""
                if not _HEX24.match(hexid):
                    continue
                for tl in canal.get("timelines") or []:
                    if not isinstance(tl, dict):
                        continue
                    inicio14 = _chave14(str(tl.get("start") or ""))
                    if not inicio14 or (hexid, inicio14) in vistos:
                        continue
                    vistos.add((hexid, inicio14))
                    ep = tl.get("episode") or {}
                    if not isinstance(ep, dict):
                        ep = {}
                    serie = ep.get("series") or {}
                    if not isinstance(serie, dict):
                        serie = {}
                    d = _dador_pluto_vazio()
                    d["titulo"] = str(tl.get("title") or "").strip()
                    d["epnome"] = str(ep.get("name") or "").strip()
                    d["serie"] = str(serie.get("name") or d["titulo"]).strip()
                    try:
                        d["season"] = int(ep.get("season"))
                    except Exception:
                        d["season"] = None
                    try:
                        d["number"] = int(ep.get("number"))
                    except Exception:
                        d["number"] = None
                    d["desc"] = str(ep.get("description") or "").strip()
                    d["desc_alt"] = str(serie.get("summary")
                                        or serie.get("description") or "").strip()
                    for campo in ("genre", "subGenre"):
                        valor = str(ep.get(campo) or "").strip()
                        if valor and valor not in d["categorias"]:
                            d["categorias"].append(valor)
                    d["rating"] = str(ep.get("rating") or "").strip()
                    d["data"] = _chave14(str(ep.get("firstAired") or ""))[:8]
                    indice.setdefault(hexid, []).append(
                        (inicio14, _chave14(str(tl.get("stop") or "")), d))
                    n += 1
            dia += timedelta(days=1)
        print(f"PLUTO API {cc} ({pais or '?'}): {n} timelines indexadas")
    for lst in indice.values():
        lst.sort(key=lambda t: t[0])
    return indice

def _dador_por_hora(lst, inicio14, fim14):
    """Dador por início exacto ou por sobreposição de horário."""
    if not lst or not inicio14:
        return None
    import bisect as _bisect
    inicios = [t[0] for t in lst]
    i = _bisect.bisect_right(inicios, inicio14)
    if i > 0:
        d_ini, d_fim, d = lst[i - 1]
        if d_ini == inicio14 or (d_ini <= inicio14 < d_fim):
            return d
        if fim14 and d_ini < fim14 and d_fim > inicio14:
            return d
    if i < len(lst):
        d_ini, d_fim, d = lst[i]
        if fim14 and d_ini < fim14 and d_fim > inicio14:
            return d
    return None

def _inserir_subtitulo(el, texto):
    if not texto or el.find("sub-title") is not None:
        return False
    st = ET.Element("sub-title")
    st.text = texto
    idx = 0
    for i, filho in enumerate(list(el)):
        if filho.tag == "title":
            idx = i + 1
    el.insert(idx, st)
    return True

def _aplicar_dador_pluto(el, d, display, limpar=True):
    """Aplica o dador ao programa mantido e retira elementos sem
    uso no TiviMate. Devolve dict de contagens aplicadas."""
    feitos = {"titulo": 0, "sub": 0, "desc": 0, "ep": 0, "cat": 0,
              "data": 0, "rating": 0, "removidos": 0}
    if d is None:
        if limpar:
            for filho in list(el):
                if filho.tag not in _PLUTO_MANTER or (
                        filho.tag == "episode-num"
                        and (filho.get("system") or "") not in ("onscreen", "")):
                    el.remove(filho)
                    feitos["removidos"] += 1
        return feitos
    titulo_el = el.find("title")
    actual = (titulo_el.text or "").strip() if titulo_el is not None else ""
    serie = d.get("serie") or ""
    epnome = d.get("epnome") or ""
    composto = ""
    if epnome and serie and _norm_simples(epnome) != _norm_simples(serie):
        composto = f"{serie}: {epnome}"
    elif d.get("titulo"):
        composto = d["titulo"]
    generico = (not actual or _norm_simples(actual) == _norm_simples(display)
                or _norm_simples(actual) == _norm_simples(serie))
    if titulo_el is not None and composto and composto != actual and (
            generico or _norm_simples(actual) in _norm_simples(composto)):
        titulo_el.text = composto
        feitos["titulo"] = 1
        actual = composto
    sub = epnome
    if sub and _norm_simples(sub) != _norm_simples(serie) and \
            _norm_simples(sub) != _norm_simples(actual):
        if _inserir_subtitulo(el, sub):
            feitos["sub"] = 1
    desc_el = el.find("desc")
    desc_actual = (desc_el.text or "").strip() if desc_el is not None else ""
    desc_dador = d.get("desc") or ""
    if (not desc_dador or _norm_simples(desc_dador) in DESC_PREENCHIMENTO
            or _norm_simples(desc_dador) == _norm_simples(display)):
        alt = d.get("desc_alt") or ""
        if alt and _norm_simples(alt) not in DESC_PREENCHIMENTO and \
                _norm_simples(alt) != _norm_simples(display):
            desc_dador = alt
    if desc_dador and _norm_simples(desc_dador) not in DESC_PREENCHIMENTO:
        trocar = (not desc_actual
                  or _norm_simples(desc_actual) in DESC_PREENCHIMENTO
                  or _norm_simples(desc_actual) == _norm_simples(display)
                  or (len(desc_dador) > len(desc_actual)
                      and desc_dador.startswith(desc_actual)))
        if trocar and desc_dador != desc_actual:
            if desc_el is None:
                desc_el = ET.Element("desc")
                idx = 0
                for i, filho in enumerate(list(el)):
                    if filho.tag in ("title", "sub-title"):
                        idx = i + 1
                el.insert(idx, desc_el)
            desc_el.text = desc_dador
            feitos["desc"] = 1
    if el.find("episode-num") is None:
        ep_txt = d.get("ep_onscreen") or ""
        if not ep_txt and d.get("season") is not None and d.get("number") is not None:
            ep_txt = f"S{d['season']:02d}E{d['number']:02d}"
        if ep_txt:
            en = ET.SubElement(el, "episode-num", {"system": "onscreen"})
            en.text = ep_txt
            feitos["ep"] = 1
    if el.find("category") is None and d.get("categorias"):
        for cat in d["categorias"]:
            ce = ET.SubElement(el, "category")
            ce.text = cat
        feitos["cat"] = 1
    if el.find("date") is None and d.get("data") and len(d["data"]) == 8:
        de = ET.SubElement(el, "date")
        de.text = d["data"]
        feitos["data"] = 1
    if el.find("rating") is None and d.get("rating"):
        re_el = ET.SubElement(el, "rating", {"system": "pluto"})
        ve = ET.SubElement(re_el, "value")
        ve.text = d["rating"]
        feitos["rating"] = 1
    if limpar:
        for filho in list(el):
            if filho.tag not in _PLUTO_MANTER:
                el.remove(filho)
                feitos["removidos"] += 1
            elif filho.tag == "episode-num" and (filho.get("system") or "") not in ("onscreen", ""):
                el.remove(filho)
                feitos["removidos"] += 1
    return feitos

def _enriquecer_pluto():
    indice_api = _indice_pluto_api()
    totais = {"titulo": 0, "sub": 0, "desc": 0, "ep": 0, "cat": 0,
              "data": 0, "rating": 0, "removidos": 0, "com_dador": 0}
    for idx, (cid, start_s, blob) in enumerate(programmes):
        if cid not in PLUTO_FINAIS and not _HEX24.match(cid or ""):
            continue
        m = _HEX24.match(cid or "")
        el = ET.fromstring(blob)
        d = None
        if m:
            inicio14 = _chave14(start_s or el.get("start") or "")
            fim14 = _chave14(el.get("stop") or "")
            d = _dador_por_hora(indice_api.get(m.group(1)), inicio14, fim14)
        feitos = _aplicar_dador_pluto(el, d, _display_canal(cid))
        if d is not None:
            totais["com_dador"] += 1
        for k in totais:
            if k in feitos:
                totais[k] += feitos[k]
        programmes[idx] = (cid, start_s, ET.tostring(el, encoding="utf-8"))
    return totais

_SAMSUNG_US_GENERICOS = {
    "US1800010NE": "Lassie.us",
    "US18000096O": "Saved.by.the.Bell.us",
    "US1800014CG": "Alfred.Hitchcock.Presents.us",
    "IN3000022R9": "Fifth.Gear.us",
}

def _enxertar_samsung_us():
    """Sub-títulos Samsung nos genéricos US provados, por
    correspondência de hora de início ou de sobreposição."""
    dadores = {}
    for cc in ("us", "in"):
        try:
            dados = _fetch_retry(f"https://i.mjh.nz/SamsungTVPlus/{cc}.xml.gz")
        except Exception as e:
            print(f"SAMSUNG MJH ausente {cc}: {e}", file=sys.stderr)
            continue
        for kind, el in stream_items(dados):
            if kind != "programme":
                continue
            cid = el.get("channel") or ""
            if cid not in _SAMSUNG_US_GENERICOS:
                continue
            d = _dador_pluto_vazio()
            d["titulo"] = (el.findtext("title") or "").strip()
            d["epnome"] = (el.findtext("sub-title") or "").strip()
            d["desc"] = (el.findtext("desc") or "").strip()
            d["categorias"] = [(c.text or "").strip()
                               for c in el.findall("category") if (c.text or "").strip()]
            d["data"] = _chave14(el.findtext("date") or "")[:8]
            for en in el.findall("episode-num"):
                if (en.get("system") or "") == "onscreen":
                    d["ep_onscreen"] = (en.text or "").strip()
            dadores.setdefault(_SAMSUNG_US_GENERICOS[cid], []).append(
                (_chave14(el.get("start") or ""), _chave14(el.get("stop") or ""), d))
    for lst in dadores.values():
        lst.sort(key=lambda t: t[0])
    enxertados = 0
    for idx, (cid, start_s, blob) in enumerate(programmes):
        if cid not in dadores:
            continue
        el = ET.fromstring(blob)
        if el.find("sub-title") is not None:
            continue
        d = _dador_por_hora(dadores[cid], _chave14(start_s or ""),
                            _chave14(el.get("stop") or ""))
        if d is None:
            continue
        feitos = _aplicar_dador_pluto(el, d, _display_canal(cid), limpar=False)
        if feitos["sub"] or feitos["titulo"] or feitos["desc"]:
            programmes[idx] = (cid, start_s, ET.tostring(el, encoding="utf-8"))
            enxertados += 1
    return enxertados

def stream_items(data):
    """Yield ('channel', el) then ('programme', el) streaming; data is bytes or path."""
    import io as _io
    src = _io.BytesIO(data) if isinstance(data, (bytes, bytearray)) else data
    context = ET.iterparse(src, events=("end",))
    for _event, elem in context:
        if elem.tag == "channel":
            yield ("channel", copy.deepcopy(elem))
            elem.clear()
        elif elem.tag == "programme":
            yield ("programme", elem)
            elem.clear()

def load_source_bytes(data):
    """Return (channels_dict, progs_dict channel->list of programme bytes)."""
    chs = {}
    progs = {}
    for kind, el in stream_items(data):
        if kind == "channel":
            chs[el.get("id")] = el
        else:
            progs.setdefault(el.get("channel"), []).append(ET.tostring(el, encoding="utf-8"))
    return chs, progs

def add_mapped(data, id_map, source_label):
    src_channels = {}
    counts = Counter()
    pending = []
    ensured = False
    for kind, el in stream_items(data):
        if kind == "channel":
            src_channels[el.get("id")] = el
            continue
        if not ensured:
            for src, targets in id_map.items():
                for new_id, display in targets:
                    ensure_channel(new_id, display, src_channels.get(src))
            ensured = True
        src = el.get("channel")
        if src not in id_map:
            continue
        for new_id, _display in id_map[src]:
            counts[new_id] += add_programme(el, new_id, skip_placeholders=True)
    if not ensured:
        for src, targets in id_map.items():
            for new_id, display in targets:
                ensure_channel(new_id, display, src_channels.get(src))
    for src, targets in id_map.items():
        for new_id, _display in targets:
            report.append((new_id, f"{source_label}:{src}", counts[new_id]))
    return sum(counts.values())

def add_mapped_old(root, id_map, source_label):
    src_channels = {c.get("id"): c for c in root.findall("channel")}
    counts = Counter()
    for src, targets in id_map.items():
        for new_id, display in targets:
            ensure_channel(new_id, display, src_channels.get(src))
    for pr in root.findall("programme"):
        src = pr.get("channel")
        if src not in id_map:
            continue
        for new_id, _display in id_map[src]:
            counts[new_id] += add_programme(pr, new_id, skip_placeholders=True)
    for src, targets in id_map.items():
        for new_id, _display in targets:
            report.append((new_id, f"{source_label}:{src}", counts[new_id]))
    return sum(counts.values())

# Base merge
for country, url in BASE_SOURCES:
    try:
        data = fetch(url)
    except Exception as e:
        print(f"FALHA {country} {url}: {e}", file=sys.stderr)
        continue
    n = 0
    for kind, el in stream_items(data):
        if kind == "channel":
            cid = el.get("id")
            if cid and cid not in channels:
                channels[cid] = el
        else:
            n += add_programme(el, el.get("channel"))
    print(country, "programas:", n)
    del data
    gc.collect()


# ---------------------------------------------------------------------------
# Camada brasileira v4: BR1 + BR2 normalizados + guia iptv-org brasileira.
# BR_MAP: final_id -> {"display": nome, "sources": [(fonte, id_origem), ...]
# ordenadas por preferência, "aliases": [ids antigos a manter como alias]}.
# Gerado a partir de mapa-br.json (análise BR1/BR2) e da lista mestra BR.
BR_MAP = {
    "A.and.E.br": {"display": "A&E", "sources": [["BR2", "A&E.br"]], "aliases": ["São.Paulo/SP..A.and.E.br", "São.Paulo/SP..A.and.E.HD.br"]},
    "AMC.br": {"display": "AMC", "sources": [["BR1", "São.Paulo/SP..AMC.HD.br"], ["BR2", "AMC.br"]], "aliases": ["São.Paulo/SP..AMC.br", "São.Paulo/SP..AMC.HD.br"]},
    "AXN.br": {"display": "AXN", "sources": [["BR2", "AXN.br"]], "aliases": ["São.Paulo/SP..AXN.br", "São.Paulo/SP..AXN.HD.³.br"]},
    "Adult.Swim.br": {"display": "Adult Swim", "sources": [["BR1", "Adult.Swim.HD.br"]], "aliases": ["Adult.Swim.HD.br"]},
    "Animal.Planet.br": {"display": "Animal Planet", "sources": [["BR1", "São.Paulo/SP..Animal.Planet.br"], ["BR2", "Animal.Planet.br"]], "aliases": ["São.Paulo/SP..Animal.Planet.br", "São.Paulo/SP..Animal.Planet.HD.br"]},
    "Arte.1.br": {"display": "Arte 1", "sources": [["BR2", "Arte.1.br"]], "aliases": ["São.Paulo/SP..Arte.1.br", "São.Paulo/SP..Arte.1.HD.br"]},
    "BBC.World.News.br": {"display": "BBC World News", "sources": [["BR2", "BBC.World.News.br"]], "aliases": ["São.Paulo/SP..BBC.World.News.br"]},
    "BIS.br": {"display": "Bis", "sources": [["BR2", "Bis.br"]], "aliases": ["São.Paulo/SP..BIS.br", "São.Paulo/SP..BIS.HD.³.br"]},
    "BMC.br": {"display": "BM&C", "sources": [["BR1", "BMC.News.br"]], "aliases": []},
    "Baby.TV.br": {"display": "Baby TV", "sources": [["BR2", "Baby.TV.br"]], "aliases": ["São.Paulo/SP..Baby.Tv.br"]},
    "Band.br": {"display": "Band", "sources": [["BR2", "Band.br"]], "aliases": ["São.Paulo/SP..Band.br", "São.Paulo/SP..Band.HD.br"]},
    "BandNews.br": {"display": "Band News", "sources": [["BR2", "Band.News.br"]], "aliases": ["São.Paulo/SP..Band.News.br", "São.Paulo/SP..Band.News.HD.br"]},
    "BandSports.br": {"display": "Band Sports", "sources": [["BR1", "São.Paulo/SP..Band.Sports.br"], ["BR2", "Band.Sports.br"]], "aliases": ["São.Paulo/SP..Band.Sports.br", "São.Paulo/SP..Band.Sports.HD.³.br"]},
    "Bloomberg.TV.br": {"display": "Bloomberg TV", "sources": [["BR1", "Bloomberg.TV.br"], ["BR2", "Bloomberg.TV.br"]], "aliases": []},
    "Bloomberg.br": {"display": "Bloomberg", "sources": [["BR2", "Bloomberg.br"]], "aliases": ["São.Paulo/SP..Bloomberg.TV.br", "Bloomberg.TV.br"]},
    "CNN.International.br": {"display": "CNN International", "sources": [["BR2", "CNN.International.br"]], "aliases": ["São.Paulo/SP..CNN.International.br"]},
    "Canal.21.br": {"display": "Canal 21", "sources": [["BR2", "Canal.21.br"]], "aliases": ["São.Paulo/SP..Rede.21.br"]},
    "Canal.Brasil.br": {"display": "Canal Brasil", "sources": [["BR2", "Canal.Brasil.br"]], "aliases": ["São.Paulo/SP..Canal.Brasil.HD.³.br", "São.Paulo/SP..Canal.Brasil.br"]},
    "Canal.Rural.br": {"display": "Canal Rural", "sources": [["BR2", "Canal.Rural.br"]], "aliases": ["São.Paulo/SP..Canal.Rural.br"]},
    "Canal.do.Boi.br": {"display": "Canal do Boi", "sources": [["BR2", "Canal.do.Boi.br"]], "aliases": ["Campinas/SP..Canal.do.Boi.br", "São.Paulo/SP..Canal.do.Boi.br"]},
    "Cartoon.Network.br": {"display": "Cartoon Network", "sources": [["BR2", "Cartoon.Network.br"]], "aliases": ["São.Paulo/SP..Cartoon.Network.HD.br", "São.Paulo/SP..Cartoon.Network.br"]},
    "Cinemax.br": {"display": "Cinemax", "sources": [["BR2", "Cinemax.br"]], "aliases": ["São.Paulo/SP..Cinemax.br", "São.Paulo/SP..Cinemax.HD.³.br"]},
    "Combate.br": {"display": "Combate", "sources": [["BR2", "Combate.br"]], "aliases": ["São.Paulo/SP..Combate.br", "São.Paulo/SP..Combate.HD.br"]},
    "DW.br": {"display": "Deutsche Welle", "sources": [["BR2", "Deutsche.Welle.br"], ["BR1", "DW-TV.br"], ["BR2", "DW-TV.br"]], "aliases": ["São.Paulo/SP..DW-TV.br", "DW-TV.br"]},
    "Discovery.Channel.br": {"display": "Discovery Channel", "sources": [["BR1", "São.Paulo/SP..Discovery.Channel.br"], ["BR2", "Discovery.Channel.br"]], "aliases": ["São.Paulo/SP..Discovery.HD.³.br", "São.Paulo/SP..Discovery.Channel.br"]},
    "Discovery.Home.and.Health.br": {"display": "Discovery Home & Health", "sources": [["BR1", "São.Paulo/SP..Discovery.Home.and.Health.br"], ["BR2", "Discovery.Home.&.Health.br"]], "aliases": ["São.Paulo/SP..Discovery.Home.and.Health.br", "São.Paulo/SP..Discovery.Home.and.Health.HD.br"]},
    "Discovery.Kids.br": {"display": "Discovery Kids", "sources": [["BR2", "Discovery.Kids.br"]], "aliases": ["São.Paulo/SP..Discovery.Kids.br", "São.Paulo/SP..Discovery.Kids.HD.³.br"]},
    "Discovery.Science.br": {"display": "Discovery Science", "sources": [["BR1", "São.Paulo/SP..Discovery.Science.HD.³.br"], ["BR2", "Discovery.Science.br"]], "aliases": ["São.Paulo/SP..Discovery.Science.HD.³.br", "São.Paulo/SP..Discovery.Science.br"]},
    "Discovery.Theater.br": {"display": "Discovery Theater", "sources": [["BR2", "Discovery.HD.Theater.br"], ["BR1", "Discovery.HD.Theater.br"]], "aliases": ["São.Paulo/SP..Discovery.Theater.HD.³.br", "Discovery.HD.Theater.br"]},
    "Discovery.Turbo.br": {"display": "Discovery Turbo", "sources": [["BR1", "São.Paulo/SP..Discovery.Turbo.br"], ["BR2", "Discovery.Turbo.br"]], "aliases": ["São.Paulo/SP..Discovery.Turbo.br", "São.Paulo/SP..Discovery.Turbo.HD.³.br"]},
    "Discovery.World.br": {"display": "Discovery World", "sources": [["BR2", "Discovery.World.br"]], "aliases": ["São.Paulo/SP..Discovery.world.HD.³.br"]},
    "E.br": {"display": "E!", "sources": [["BR2", "E!.Entertainment.Television.br"], ["BR1", "E!.Entertainment.Television.br"]], "aliases": ["São.Paulo/SP..E!.HD.br", "São.Paulo/SP..E!..br", "E!.Entertainment.Television.br"]},
    "ESPN.2.br": {"display": "ESPN 2", "sources": [["BR1", "ESPN.2.br"], ["BR2", "ESPN.2.br"]], "aliases": []},
    "ESPN.3.br": {"display": "ESPN 3", "sources": [["BR1", "São.Paulo/SP..ESPN.3.HD.br"], ["BR2", "ESPN.3.br"]], "aliases": ["São.Paulo/SP..ESPN.3.HD.br"]},
    "ESPN.4.br": {"display": "ESPN 4", "sources": [["BR2", "ESPN.4.br"]], "aliases": ["São.Paulo/SP..ESPN.4.HD.br", "São.Paulo/SP..Espn.4.br"]},
    "ESPN.5.br": {"display": "ESPN 5", "sources": [["BR1", "ESPN.5.br"], ["BR2", "ESPN.5.br"]], "aliases": []},
    "ESPN.6.br": {"display": "ESPN 6", "sources": [["BR1", "ESPN.6.br"]], "aliases": []},
    "ESPN.br": {"display": "ESPN", "sources": [["BR1", "ESPN.br"], ["BR2", "ESPN.br"]], "aliases": []},
    "Eurochannel.br": {"display": "Eurochannel", "sources": [["BR2", "Eurochannel.br"]], "aliases": ["São.Paulo/SP..Eurochannel.HD.br"]},
    "Film.and.Arts.br": {"display": "Film & Arts", "sources": [["BR2", "Film.&.Arts.br"]], "aliases": ["São.Paulo/SP..Film&Arts.HD.br", "Campinas/SP..Film&Arts.br"]},
    "France.24.br": {"display": "France 24", "sources": [["BR1", "FRANCE.24.HD.br"]], "aliases": ["FRANCE.24.HD.br"]},
    "Futura.br": {"display": "Futura", "sources": [["BR1", "São.Paulo/SP..Futura.br"], ["BR2", "Futura.br"]], "aliases": ["São.Paulo/SP..Futura.br", "São.Paulo/SP..Futura.HD.br"]},
    "GNT.br": {"display": "GNT", "sources": [["BR2", "GNT.br"]], "aliases": ["São.Paulo/SP..GNT.HD.³.br", "São.Paulo/SP..GNT.br"]},
    "Globo.br": {"display": "Globo", "sources": [["BR2", "Globo.br"]], "aliases": ["São.Paulo/SP..Globo.br", "São.Paulo/SP..Globo.HD.br"]},
    "GloboNews.br": {"display": "GloboNews", "sources": [["BR2", "Globo.News.br"], ["BR1", "Globo.News.br"]], "aliases": ["São.Paulo/SP..GloboNews.br", "São.Paulo/SP..GloboNews.HD.³.br", "Globo.News.br"]},
    "Gloob.br": {"display": "Gloob", "sources": [["BR2", "Gloob.br"]], "aliases": ["São.Paulo/SP..Gloob.br", "São.Paulo/SP..Gloob.HD.³.br"]},
    "HBO.2.br": {"display": "HBO 2", "sources": [["BR2", "HBO.2.br"]], "aliases": ["São.Paulo/SP..HBO.2.br", "São.Paulo/SP..HBO.HD.2.³.br"]},
    "HBO.Family.br": {"display": "HBO Family", "sources": [["BR1", "São.Paulo/SP..HBO.Family.br"], ["BR2", "HBO.Family.br"]], "aliases": ["São.Paulo/SP..HBO.Family.HD.³.br", "São.Paulo/SP..HBO.Family.br"]},
    "HBO.Plus.br": {"display": "HBO Plus", "sources": [["BR1", "HBO+.br"], ["BR2", "HBO.Plus.br"]], "aliases": ["HBO+.br"]},
    "HBO.Pop.br": {"display": "HBO Pop", "sources": [["BR1", "São.Paulo/SP..Hbo.Pop.br"]], "aliases": ["São.Paulo/SP..Hbo.Pop.br", "São.Paulo/SP..HBO.POP.HD.br"]},
    "HBO.Signature.br": {"display": "HBO Signature", "sources": [["BR2", "HBO.Signature.br"]], "aliases": ["São.Paulo/SP..HBO.Signature.br", "São.Paulo/SP..HBO.Signature.HD.³.br"]},
    "HBO.Xtreme.br": {"display": "HBO Xtreme", "sources": [["BR1", "São.Paulo/SP..HBO.Xtreme.br"]], "aliases": ["São.Paulo/SP..HBO.Xtreme.br", "São.Paulo/SP..HBO.Xtreme.HD.br"]},
    "HBO.br": {"display": "HBO", "sources": [["BR1", "HBO.br"], ["BR2", "HBO.br"]], "aliases": ["São.Paulo/SP..HBO.HD.³.br"]},
    "HGTV.br": {"display": "HGTV", "sources": [["BR1", "São.Paulo/SP..HGTV.br"]], "aliases": ["São.Paulo/SP..HGTV.br", "São.Paulo/SP..HGTV.HD.br"]},
    "History.2.br": {"display": "History 2", "sources": [["BR1", "São.Paulo/SP..History.2.HD.br"]], "aliases": ["São.Paulo/SP..History.2.HD.br"]},
    "History.Channel.br": {"display": "History Channel", "sources": [["BR2", "History.Channel.br"]], "aliases": ["São.Paulo/SP..The.History.Channel.br", "São.Paulo/SP..History.Hd.br"]},
    "Jovem.Pan.News.br": {"display": "Jovem Pan News", "sources": [["BR1", "Jovem.Pan.News.br"]], "aliases": []},
    "Lifetime.br": {"display": "Lifetime", "sources": [["BR2", "Lifetime.br"]], "aliases": ["São.Paulo/SP..Lifetime.br", "São.Paulo/SP..Lifetime.HD.br"]},
    "Megapix.br": {"display": "Megapix", "sources": [["BR2", "Megapix.br"]], "aliases": ["São.Paulo/SP..Megapix.br", "São.Paulo/SP..Megapix.HD.³.br"]},
    "Multishow.br": {"display": "Multishow", "sources": [["BR2", "Multishow.br"]], "aliases": ["São.Paulo/SP..Multishow.br", "São.Paulo/SP..Multishow.HD.³.br"]},
    "National.Geographic.br": {"display": "National Geographic", "sources": [["BR1", "São.Paulo/SP..National.Geographic.br"]], "aliases": ["São.Paulo/SP..National.Geographic.br", "São.Paulo/SP..National.Geographic.HD.³.br"]},
    "OFF.br": {"display": "OFF", "sources": [["BR2", "OFF.HD.br"], ["BR1", "OFF.HD.br"]], "aliases": ["São.Paulo/SP..Off.HD.³.br", "São.Paulo/SP..Off.br", "OFF.HD.br"]},
    "Playboy.TV.br": {"display": "Playboy TV", "sources": [["BR1", "São.Paulo/SP..Playboy.TV..br"], ["BR1", "Playboy.HD.br"]], "aliases": ["São.Paulo/SP..Playboy.HD.br", "São.Paulo/SP..Playboy.TV..br", "Playboy.HD.br"]},
    "Premiere.Clubes.br": {"display": "Premiere Clubes", "sources": [["BR2", "Premiere.Clubes.br"], ["BR1", "São.Paulo/SP..Premiere.Clubes.br"]], "aliases": ["São.Paulo/SP..Premiere.Clubes.HD.br", "São.Paulo/SP..Premiere.Clubes.br"]},
    "RAI.International.br": {"display": "RAI International", "sources": [["BR2", "RAI.International.br"]], "aliases": ["São.Paulo/SP..RAI.International.br"]},
    "Record.News.br": {"display": "Record News", "sources": [["BR1", "São.Paulo/SP.Record.News.br"], ["BR2", "Record.News.br"]], "aliases": ["São.Paulo/SP.Record.News.br", "São.Paulo/SP..Record.News..br"]},
    "Record.TV.br": {"display": "Record TV", "sources": [["BR2", "Record.TV.br"], ["BR1", "Record.br"]], "aliases": ["São.Paulo/SP..Record.br", "São.Paulo/SP..Record.HD.br", "Record.br"]},
    "Rede.Boa.Vontade.br": {"display": "Rede Boa Vontade", "sources": [["BR2", "Rede.Boa.Vontade.br"], ["BR1", "Boa.Vontade.TV.br"]], "aliases": ["São.Paulo/SP..Boa.Vontade.TV.br", "Boa.Vontade.TV.br"]},
    "Rede.Brasil.br": {"display": "Rede Brasil", "sources": [["BR1", "Rede.Brasil.HD.br"]], "aliases": ["Rede.Brasil.HD.br"]},
    "Rede.Vida.br": {"display": "Rede Vida", "sources": [["BR2", "Rede.Vida.br"]], "aliases": ["São.Paulo/SP..Rede.Vida.br", "São.Paulo/SP..Rede.Vida.HD.br"]},
    "RedeTV.br": {"display": "Rede TV", "sources": [["BR2", "Rede.TV.br"]], "aliases": ["São.Paulo/SP..Rede.TV.br", "São.Paulo/SP..Rede.TV.HD.br"]},
    "SBT.br": {"display": "SBT", "sources": [["BR1", "São.Paulo/SP..SBT.HD.br"], ["BR2", "SBT.br"]], "aliases": ["São.Paulo/SP..SBT.br", "São.Paulo/SP..SBT.HD.br"]},
    "SIC.Internacional.br": {"display": "SIC Internacional", "sources": [["BR2", "SIC.International.br"]], "aliases": ["São.Paulo/SP..SIC.International.br", "SIC.Internacional.pt"]},
    "Sabor.e.Arte.br": {"display": "Sabor & Arte", "sources": [["BR1", "Sabor.&.Arte.br"]], "aliases": ["Sabor.&.Arte.br"]},
    "Sextreme.br": {"display": "Sextreme", "sources": [["BR1", "São.Paulo/SP..Sextreme.br"]], "aliases": ["São.Paulo/SP..Sextreme.br"]},
    "Sexy.Hot.br": {"display": "Sexy Hot", "sources": [["BR1", "São.Paulo/SP..Sexy.Hot.br"]], "aliases": ["São.Paulo/SP..Sexy.Hot.br"]},
    "Sony.Movies.Brasil.br": {"display": "Sony Movies Brasil", "sources": [["BR1", "Sony.Movies.Brazil.br"]], "aliases": ["Sony.Movies.Brazil.br"]},
    "Sony.br": {"display": "Sony", "sources": [["BR2", "Sony.br"]], "aliases": ["São.Paulo/SP..Sony.br", "São.Paulo/SP..Sony.HD.³.br"]},
    "Space.br": {"display": "Space", "sources": [["BR2", "SPACE.br"]], "aliases": ["São.Paulo/SP..Space.br", "São.Paulo/SP..Space.HD.³.br", "SPACE.br"]},
    "SporTV.2.br": {"display": "SporTV 2", "sources": [["BR2", "SporTV.2.br"]], "aliases": ["São.Paulo/SP..SporTV.2.HD.³.br", "São.Paulo/SP..SporTV.2.br"]},
    "SporTV.3.br": {"display": "SporTV 3", "sources": [["BR2", "SporTV.3.br"]], "aliases": ["São.Paulo/SP..SporTV.3..br", "São.Paulo/SP..SporTV.3.HD.³.br"]},
    "SporTV.br": {"display": "SporTV", "sources": [["BR2", "SporTV.br"]], "aliases": ["São.Paulo/SP..SporTV.br", "São.Paulo/SP..SporTV.HD.³.br"]},
    "Studio.Universal.br": {"display": "Studio Universal", "sources": [["BR2", "Studio.Universal.br"]], "aliases": ["São.Paulo/SP..Studio.Universal.br", "São.Paulo/SP..Studio.Universal.HD.br"]},
    "Syfy.br": {"display": "Syfy", "sources": [["BR1", "São.Paulo/SP..Syfy.br"]], "aliases": ["São.Paulo/SP..Syfy.br", "São.Paulo/SP..Syfy.HD.br"]},
    "TBS.br": {"display": "TBS", "sources": [["BR2", "TBS.br"]], "aliases": []},
    "TCM.br": {"display": "TCM", "sources": [["BR2", "TCM.-.Turner.Classic.br"]], "aliases": ["São.Paulo/SP..TCM.br", "TCM.-.Turner.Classic.br"]},
    "TLC.br": {"display": "TLC", "sources": [["BR2", "TLC.br"]], "aliases": ["São.Paulo/SP..TLC.br", "São.Paulo/SP..TLC.HD.³.br"]},
    "TNT.Series.br": {"display": "TNT Séries", "sources": [["BR1", "São.Paulo/SP..TNT.SÉRIES.HD.br"], ["BR2", "TNT.Séries.br"]], "aliases": ["São.Paulo/SP..TNT.SÉRIES.HD.br", "TNT.Séries.br"]},
    "TNT.br": {"display": "TNT", "sources": [["BR2", "TNT.br"]], "aliases": ["São.Paulo/SP..TNT.br", "São.Paulo/SP..TNT.HD.³.br"]},
    "TV.Aparecida.br": {"display": "TV Aparecida", "sources": [["BR2", "TV.Aparecida.(aberta).br"]], "aliases": ["São.Paulo/SP...TV.Aparecida.(espelho).br", "Belo.Horizonte/MG...TV.Aparecida.(espelho).br", "TV.Aparecida.(aberta).br"]},
    "TV.Brasil.br": {"display": "TV Brasil", "sources": [["BR2", "TV.Brasil.br"]], "aliases": ["São.Paulo/SP..TV.Brasil.HD.br", "São.Paulo/SP..TV.Brasil.br"]},
    "TV.Cultura.br": {"display": "TV Cultura", "sources": [["BR2", "TV.Cultura.br"]], "aliases": ["São.Paulo/SP..Cultura.br", "São.Paulo/SP..Cultura.HD.br", "Cultura.br"]},
    "TV.Escola.br": {"display": "TV Escola", "sources": [["BR2", "TV.Escola.br"]], "aliases": ["São.Paulo/SP..TV.Escola.br"]},
    "TV.Espanha.br": {"display": "TV Espanha", "sources": [["BR2", "TV.Espanha.br"]], "aliases": ["São.Paulo/SP..TVE.International.br", "TVE.International.br"]},
    "TV.Gazeta.br": {"display": "TV Gazeta", "sources": [["BR1", "São.Paulo/SP..Gazeta.br"], ["BR2", "TV.Gazeta.br"]], "aliases": ["São.Paulo/SP..Gazeta.br", "São.Paulo/SP..Gazeta.HD.br", "Gazeta.br"]},
    "TV.Justica.br": {"display": "TV Justiça", "sources": [["BR2", "TV.Justiça.br"]], "aliases": ["São.Paulo/SP..TV.Justiça.br", "TV.Justiça.br"]},
    "TV.Senado.br": {"display": "TV Senado", "sources": [["BR2", "TV.Senado.br"]], "aliases": ["São.Paulo/SP..TV.Senado.br"]},
    "TV5Monde.br": {"display": "TV5 Monde", "sources": [["BR2", "TV5.Monde.br"]], "aliases": ["São.Paulo/SP..TV5.Monde.br"]},
    "Telecine.Action.br": {"display": "Telecine Action", "sources": [["BR1", "São.Paulo/SP..Telecine.Action.HD.³.br"], ["BR2", "Telecine.Action.br"]], "aliases": ["São.Paulo/SP..Telecine.Action.HD.³.br", "São.Paulo/SP..Telecine.Action.br"]},
    "Telecine.Cult.br": {"display": "Telecine Cult", "sources": [["BR2", "Telecine.Cult.br"]], "aliases": ["São.Paulo/SP..Telecine.Cult.HD.³.br", "São.Paulo/SP..Telecine.Cult.br"]},
    "Telecine.Fun.br": {"display": "Telecine Fun", "sources": [["BR2", "Telecine.Fun.br"]], "aliases": ["São.Paulo/SP..Telecine.Fun.br", "São.Paulo/SP..Telecine.Fun.HD.³.br"]},
    "Telecine.Pipoca.br": {"display": "Telecine Pipoca", "sources": [["BR2", "Telecine.Pipoca.br"]], "aliases": ["São.Paulo/SP..Telecine.Pipoca.br", "São.Paulo/SP..Telecine.Pipoca.HD.³.br"]},
    "Telecine.Premium.br": {"display": "Telecine Premium", "sources": [["BR2", "Telecine.Premium.br"]], "aliases": ["São.Paulo/SP..Telecine.Premium.HD.³.br", "São.Paulo/SP..Telecine.Premium.br"]},
    "Telecine.Touch.br": {"display": "Telecine Touch", "sources": [["BR2", "Telecine.Touch.br"]], "aliases": ["São.Paulo/SP..Telecine.Touch.HD.³.br", "São.Paulo/SP..Telecine.Touch.br"]},
    "Tooncast.br": {"display": "Tooncast", "sources": [["BR2", "Tooncast.br"]], "aliases": []},
    "Travel.Box.Brasil.br": {"display": "Travel Box Brasil", "sources": [["BR1", "São.Paulo/SP..Travel.Box.Brasil.HD..br"], ["BR2", "Travel.Box.Brazil.br"]], "aliases": ["São.Paulo/SP..Travel.Box.Brasil.HD..br", "Travel.Box.Brazil.br"]},
    "Universal.br": {"display": "Universal TV", "sources": [["BR2", "Universal.Channel.br"], ["BR1", "Universal.Channel.br"], ["BR1", "Universal.TV.br"], ["BR2", "Universal.TV.br"]], "aliases": ["São.Paulo/SP..Universal.TV.br", "São.Paulo/SP...Universal.TV.HD.br", "Universal.Channel.br"]},
    "Venus.br": {"display": "Venus", "sources": [["BR1", "São.Paulo/SP..Venus.br"]], "aliases": ["São.Paulo/SP..Venus.br"]},
    "Viva.br": {"display": "Viva", "sources": [["BR2", "Viva.br"]], "aliases": ["São.Paulo/SP..Viva.HD.br", "São.Paulo/SP..Viva.br"]},
    "Warner.br": {"display": "Warner Channel", "sources": [["BR2", "Warner.Channel.br"], ["BR1", "Warner.Channel.us.br"], ["BR1", "Warner.Channel.br"]], "aliases": ["São.Paulo/SP..Warner.Channel.HD.br", "São.Paulo/SP..Warner.Channel.br"]},
    "Woohoo.br": {"display": "Woohoo", "sources": [["BR2", "Woohoo.br"]], "aliases": ["São.Paulo/SP..Woohoo.HD.br", "São.Paulo/SP..Woohoo.br"]},
}

BR_SOURCES = {
    "BR1": "https://epgshare01.online/epgshare01/epg_ripper_BR1.xml.gz",
    "BR2": "https://epgshare01.online/epgshare01/epg_ripper_BR2.xml.gz",
}

def normalize_br_guide_id(xmltv_id):
    """DisneyChannel.br@SD -> Disney.Channel.br; TVBrasil.br@SD -> TV.Brasil.br."""
    core = xmltv_id.split("@")[0]
    if core.endswith(".br"):
        core = core[:-3]
    core = re.sub(r"(?<=[A-Z])(?=[A-Z][a-z])", ".", core)
    core = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", ".", core)
    core = re.sub(r"\.+", ".", core).strip(".")
    return core + ".br"

# Mapa explícito da guia brasileira: xmltv_id -> [(final_id, display), ...].
# Gerado a partir de guides/guide-br.xml alinhado com a lista mestra BR.
BR_GUIDE_MAP = {
    "AELatinAmerica.us@Brazil": [["A.and.E.br", "A&E"]],
    "AMCLatinAmerica.us@Brazil": [["AMC.br", "AMC"]],
    "AXN.br@SD": [["AXN.br", "AXN"]],
    "AdultSwim.br@SD": [["Adult.Swim.br", "Adult Swim"]],
    "AgroMais.br@SD": [["AgroMais.br", "AgroMais"]],
    "AnimalPlanet.br@SD": [["Animal.Planet.br", "Animal Planet"]],
    "Arte1.br@SD": [["Arte.1.br", "Arte 1"]],
    "BMCNews.br@SD": [["BMC.br", "BM&C"]],
    "BabyTV.br@SD": [["Baby.TV.br", "Baby TV"]],
    "Band.Brasilia.br@SD": [["Band.Brasilia.br", "Band Brasília"]],
    "Band.Campinas.br@SD": [["Band.Campinas.br", "Band Campinas"]],
    "Band.Maceio.br@SD": [["Band.Maceio.br", "Band Maceió"]],
    "Band.Minas.br@SD": [["Band.Minas.br", "Band Minas"]],
    "Band.Rio.br@SD": [["Band.Rio.br", "Band Rio"]],
    "Band.Vale.br@SD": [["Band.Vale.br", "Band Vale"]],
    "Band.br@SD": [["Band.br", "Band"]],
    "BandBahia.br@SD": [["Band.Bahia.br", "Band Bahia"]],
    "BandBrasilia.br@SD": [["Band.Brasilia.br", "Band Brasília"]],
    "BandCeara.br@SD": [["Band.Ceara.br", "Band Ceará"]],
    "BandCuiaba.br@SD": [["Band.Cuiaba.br", "Band Cuiabá"]],
    "BandCuritiba.br@SD": [["Band.Curitiba.br", "Band Curitiba"]],
    "BandMaceio.br@SD": [["Band.Maceio.br", "Band Maceió"]],
    "BandManaus.br@SD": [["Band.Manaus.br", "Band Manaus"]],
    "BandMinas.br@SD": [["Band.Minas.br", "Band Minas"]],
    "BandNatal.br@SD": [["Band.Natal.br", "Band Natal"]],
    "BandNews.br@SD": [["BandNews.br", "Band News"]],
    "BandRS.br@SD": [["Band.RS.br", "Band RS"]],
    "BandRio.br@SD": [["Band.Rio.br", "Band Rio"]],
    "BandSports.br@SD": [["BandSports.br", "Band Sports"]],
    "Bis.br@SD": [["BIS.br", "Bis"]],
    "BoaVontadeTV.br@SD": [["Rede.Boa.Vontade.br", "Rede Boa Vontade"]],
    "BoasNovas.br@SD": [["Boas.Novas.br", "Boas Novas"]],
    "BoxKids.br@SD": [["Box.Kids.br", "Box Kids"]],
    "C3TV.br@SD": [["C3.TV.br", "C3 TV"]],
    "CBI.br@SD": [["CBI.br", "CBI"]],
    "CGTN.cn@SD": [["CGTN.br", "CGTN"]],
    "CNNBrasil.br@SD": [["CNN.Brasil.br", "CNN Brasil"]],
    "CNNBrasilMoney.br@SD": [["CNN.Brasil.Money.br", "CNN Brasil Money"]],
    "CNT.br@SD": [["CNT.br", "CNT"]],
    "COMBrasil.br@SD": [["COM.Brasil.br", "COM Brasil"]],
    "CanalBrasil.br@SD": [["Canal.Brasil.br", "Canal Brasil"]],
    "CanalDoCriador.br@SD": [["Canal.do.Criador.br", "Canal do Criador"]],
    "CanalEducacao.br@SD": [["Canal.Educacao.br", "Canal Educação"]],
    "CanalFutura.br@SD": [["Futura.br", "Futura"]],
    "CanalGov.br@SD": [["Canal.Gov.br", "Canal Gov"]],
    "CanalOff.br@SD": [["OFF.br", "OFF"]],
    "CanalRural.br@SD": [["Canal.Rural.br", "Canal Rural"]],
    "CanalUOL.br@SD": [["Canal.UOL.br", "Canal UOL"]],
    "CanalViva.br@SD": [["Viva.br", "Viva"]],
    "CanaldoBoi.br@SD": [["Canal.do.Boi.br", "Canal do Boi"]],
    "CartoonNetworkLatinAmerica.us@Brazil": [["Cartoon.Network.br", "Cartoon Network"]],
    "Cartoonito.br@SD": [["Cartoonito.br", "Cartoonito"]],
    "ChefTV.br@SD": [["Chef.TV.br", "Chef TV"]],
    "Cinecanal.br@SD": [["Cinecanal.br", "Cinecanal"]],
    "Cinemax.br@SD": [["Cinemax.br", "Cinemax"]],
    "Climatempo.br@SD": [["Climatempo.br", "Climatempo"]],
    "Combate.br@SD": [["Combate.br", "Combate"]],
    "ComedyCentralLatinAmerica.us@Brazil": [["Comedy.Central.br", "Comedy Central"]],
    "Conmebol.TV.1.br@SD": [["Conmebol.TV.1.br", "Conmebol TV 1"]],
    "Conmebol.TV.2.br@SD": [["Conmebol.TV.2.br", "Conmebol TV 2"]],
    "Conmebol.TV.3.br@SD": [["Conmebol.TV.3.br", "Conmebol TV 3"]],
    "Conmebol.TV.4.br@SD": [["Conmebol.TV.4.br", "Conmebol TV 4"]],
    "Curta.br@SD": [["Curta.br", "Curta!"]],
    "DiscoveryChannelLatinAmerica.us@Brazil": [["Discovery.br", "Discovery"]],
    "DiscoveryHomeAndHealth.br@SD": [["Discovery.Home.and.Health.br", "Discovery Home & Health"]],
    "DiscoveryID.br@SD": [["Discovery.ID.br", "ID"]],
    "DiscoveryKids.br@SD": [["Discovery.Kids.br", "Discovery Kids"]],
    "DiscoveryScienceLatinAmerica.us@Brazil": [["Discovery.Science.br", "Discovery Science"]],
    "DiscoveryTheater.br@SD": [["Discovery.Theater.br", "Discovery Theater"]],
    "DiscoveryTurboLatinAmerica.us@Brazil": [["Discovery.Turbo.br", "Discovery Turbo"]],
    "DiscoveryWorld.us@Brazil": [["Discovery.World.br", "Discovery World"]],
    "DisneyChannel.br@SD": [["Disney.Channel.br", "Disney Channel"]],
    "DogTV.us@SD": [["DogTV.br", "DogTV"]],
    "DreamWorks.br@SD": [["DreamWorks.br", "DreamWorks"]],
    "DumDum.br@SD": [["DumDum.br", "DumDum"]],
    "ELatinAmerica.us@Brazil": [["E.br", "E!"]],
    "EPTV.Campinas.br@SD": [["EPTV.Campinas.br", "EPTV Campinas"]],
    "EPTV.Central.br@SD": [["EPTV.Central.br", "EPTV Central"]],
    "EPTVSuldeMinas.br@SD": [["EPTV.Sul.de.Minas.br", "EPTV Sul de Minas"]],
    "ESPN.br@SD": [["ESPN.br", "ESPN"]],
    "ESPN2.br@SD": [["ESPN.2.br", "ESPN 2"]],
    "ESPN3.br@SD": [["ESPN.3.br", "ESPN 3"]],
    "ESPN4.br@SD": [["ESPN.4.br", "ESPN 4"]],
    "ESPN5.br@SD": [["ESPN.5.br", "ESPN 5"]],
    "ESPN6.br@SD": [["ESPN.6.br", "ESPN 6"]],
    "ESPNExtra.br@SD": [["ESPN.Extra.br", "ESPN Extra"]],
    "Eurochannel.br@SD": [["Eurochannel.br", "Eurochannel"]],
    "FX.br@SD": [["FX.br", "FX"]],
    "FXLatinAmerica.us@Brazil": [["FX.br", "FX"]],
    "FashionTV.br@SD": [["Fashion.TV.Brasil.br", "Fashion TV Brasil"]],
    "FilmAndArts.br@SD": [["Film.and.Arts.br", "Film & Arts"]],
    "FishTV.br@SD": [["Fish.TV.br", "Fish TV"]],
    "FoodNetwork.br@SD": [["Food.Network.br", "Food Network"]],
    "FoxSports.br@SD": [["Fox.Sports.br", "Fox Sports"]],
    "FoxSports2.br@SD": [["Fox.Sports.2.br", "Fox Sports 2"]],
    "GETV.br@SD": [["Ge.TV.br", "Ge TV"]],
    "GNT.br@SD": [["GNT.br", "GNT"]],
    "Globo.Belo.Horizonte.br@SD": [["Globo.Belo.Horizonte.br", "Globo Belo Horizonte"]],
    "Globo.Recife.br@SD": [["Globo.Recife.br", "Globo Recife"]],
    "GloboNews.br@SD": [["GloboNews.br", "GloboNews"]],
    "GloboplayNovelas.br@SD": [["Globoplay.Novelas.br", "Globoplay Novelas"]],
    "Gloob.br@SD": [["Gloob.br", "Gloob"]],
    "Gloobinho.br@SD": [["Gloobinho.br", "Gloobinho"]],
    "HBO.br@SD": [["HBO.br", "HBO"]],
    "HBO2.br@SD": [["HBO.2.br", "HBO 2"]],
    "HBOFamily.br@SD": [["HBO.Family.br", "HBO Family"]],
    "HBOMundi.br@SD": [["HBO.Mundi.br", "HBO Mundi"]],
    "HBOPlus.br@SD": [["HBO.Plus.br", "HBO Plus"]],
    "HBOPop.br@SD": [["HBO.Pop.br", "HBO Pop"]],
    "HBOSignature.br@SD": [["HBO.Signature.br", "HBO Signature"]],
    "HBOXtreme.br@SD": [["HBO.Xtreme.br", "HBO Xtreme"]],
    "HGTV.br@SD": [["HGTV.br", "HGTV"]],
    "History.br@SD": [["History.br", "History"]],
    "History2.br@SD": [["History.2.br", "History 2"]],
    "IdealTV.br@SD": [["Ideal.TV.br", "Ideal TV"]],
    "Inter.TV.Alto.Litoral.br@SD": [["Inter.TV.Alto.Litoral.br", "Inter TV Alto Litoral"]],
    "InterTVAltoLitoral.br@SD": [["Inter.TV.Alto.Litoral.br", "Inter TV Alto Litoral"]],
    "InterTVGrandeMinas.br@SD": [["Inter.TV.Grande.Minas.br", "Inter TV Grande Minas"]],
    "JovemPanNews.br@SD": [["Jovem.Pan.News.br", "Jovem Pan News"]],
    "LMCPlus.br@SD": [["LMC.br", "LMC+"]],
    "LifetimeLatinAmerica.us@Brazil": [["Lifetime.br", "Lifetime"]],
    "Like.br@SD": [["Like.br", "Like"]],
    "MTV.br@SD": [["MTV.br", "MTV"]],
    "MTV00s.br@SD": [["MTV.00s.br", "MTV 00s"]],
    "MTVLive.br@SD": [["MTV.Live.br", "MTV Live"]],
    "MaisnaTela.br@SD": [["GloboSat.br", "GloboSat"]],
    "Markket.br@SD": [["Markket.br", "Markket"]],
    "Max.Up.br@SD": [["Max.Up.br", "Max Up"]],
    "Megapix.br@SD": [["Megapix.br", "Megapix"]],
    "Mix.TV.br@SD": [["Mix.TV.br", "Mix TV"]],
    "ModoViagem.br@SD": [["Modo.Viagem.br", "Modo Viagem"]],
    "Multishow.br@SD": [["Multishow.br", "Multishow"]],
    "MusicBoxBrazil.br@SD": [["Music.Box.Brasil.br", "Music Box Brasil"]],
    "NGT.br@SD": [["NGT.br", "NGT"]],
    "NSCTV.br@SD": [["NSCTV.br", "NSC TV Florianópolis (Globo SC)"]],
    "NSCTVBlumenau.br@SD": [["NSC.TV.Blumenau.br", "NSC TV Blumenau"]],
    "NSCTVChapeco.br@SD": [["NSC.TV.Chapeco.br", "NSC TV Chapecó"]],
    "NSCTVCriciuma.br@SD": [["NSC.TV.Criciuma.br", "NSC TV Criciúma"]],
    "NSCTVFlorianopolis.br@SD": [["NSC.TV.Florianopolis.br", "NSC TV Florianópolis"]],
    "NSCTVJoinville.br@SD": [["NSC.TV.Joinville.br", "NSC TV Joinville"]],
    "NSports.br@SD": [["NSports.br", "NSports"]],
    "NationalGeographic.br@SD": [["National.Geographic.br", "National Geographic"]],
    "NickJr.br@SD": [["Nick.Jr.br", "Nick Jr"]],
    "Nickelodeon.br@SD": [["Nickelodeon.br", "Nickelodeon"]],
    "ParamountNetworkLatinAmerica.us@Brazil": [["Paramount.Network.Latin.America.us.br", "Paramount Network"]],
    "ParamountPlus1.br@SD": [["Paramount.Plus.1.br", "Paramount+ 1"]],
    "ParamountPlus2.br@SD": [["Paramount.Plus.2.br", "Paramount+ 2"]],
    "ParamountPlus3.br@SD": [["Paramount.Plus.3.br", "Paramount+ 3"]],
    "ParamountPlus4.br@SD": [["Paramount.Plus.4.br", "Paramount+ 4"]],
    "PlayTV.br@SD": [["PlayTV.br", "PlayTV"]],
    "PlayboyTV.br@SD": [["Playboy.br", "Playboy"]],
    "Premiere.br@SD": [["Premiere.br", "Premiere"]],
    "Premiere2.br@SD": [["Premiere.2.br", "Premiere 2"]],
    "Premiere3.br@SD": [["Premiere.3.br", "Premiere 3"]],
    "Premiere4.br@SD": [["Premiere.4.br", "Premiere 4"]],
    "Premiere5.br@SD": [["Premiere.5.br", "Premiere 5"]],
    "Premiere6.br@SD": [["Premiere.6.br", "Premiere 6"]],
    "Premiere7.br@SD": [["Premiere.7.br", "Premiere 7"]],
    "Premiere8.br@SD": [["Premiere.8.br", "Premiere 8"]],
    "Premiere9.br@SD": [["Premiere.9.br", "Premiere 9"]],
    "PremiereClubes.br@SD": [["Premiere.Clubes.br", "Premiere Clubes"]],
    "PrimeBoxBrazil.br@SD": [["Prime.Box.Brazil.br", "Prime Box Brazil"]],
    "RBITV.br@SD": [["RBI.TV.br", "RBI TV"]],
    "RBSTV.br@SD": [["RBS.TV.br", "RBS TV"]],
    "RIT.br@SD": [["RIT.br", "RIT"]],
    "RPC.Cascavel.br@SD": [["RPC.Cascavel.br", "RPC Cascavel"]],
    "RPC.Maringa.br@SD": [["RPC.Maringa.br", "RPC Maringá"]],
    "RPC.br@SD": [["RPC.br", "RPC"]],
    "Record.br@SD": [["Record.TV.br", "Record TV"]],
    "RecordBelem.br@SD": [["Record.Belem.br", "Record Belém"]],
    "RecordBrasilia.br@SD": [["Record.Brasilia.br", "Record Brasília"]],
    "RecordItapoan.br@SD": [["Record.Itapoan.br", "Record Itapoan Salvador"]],
    "RecordManaus.br@SD": [["Record.Manaus.br", "Record Manaus"]],
    "RecordMinas.br@SD": [["Record.Minas.br", "Record Minas"]],
    "RecordNews.br@SD": [["Record.News.br", "Record News"]],
    "RecordRS.br@SD": [["Record.RS.br", "Record RS"]],
    "RecordRio.br@SD": [["Record.Rio.br", "Record Rio"]],
    "RecordTocantins.br@SD": [["Record.Tocantins.br", "Record Tocantins"]],
    "Rede21.br@SD": [["Rede.21.br", "Rede 21"]],
    "RedeAmazonica.br@SD": [["Rede.Amazonica.br", "Rede Amazônica"]],
    "RedeBrasil.br@SD": [["Rede.Brasil.br", "Rede Brasil"]],
    "RedeFamilia.br@SD": [["Rede.Familia.br", "Rede Família"]],
    "RedeGospel.br@SD": [["Rede.Gospel.br", "Rede Gospel"]],
    "RedeMassa.br@SD": [["Rede.Massa.br", "Rede Massa"]],
    "RedeSeculo21.br@SD": [["Rede.Seculo.21.br", "Rede Século 21"]],
    "RedeTV.br@SD": [["RedeTV.br", "Rede TV"]],
    "RedeTVES.br@SD": [["RedeTV.ES.br", "RedeTV! ES"]],
    "RedeVida.br@SD": [["Rede.Vida.br", "Rede Vida"]],
    "SBT.Cuiaba.br@SD": [["SBT.Cuiaba.br", "SBT Cuiabá"]],
    "SBT.RS.br@SD": [["SBT.RS.br", "SBT RS"]],
    "SBT.Tocantins.br@SD": [["SBT.Tocantins.br", "SBT Tocantins"]],
    "SBT.br@SD": [["SBT.br", "SBT"]],
    "SBTBelem.br@SD": [["SBT.Belem.br", "SBT Belém"]],
    "SBTBrasilia.br@SD": [["SBT.Brasilia.br", "SBT Brasília"]],
    "SBTCuiaba.br@SD": [["SBT.Cuiaba.br", "SBT Cuiabá"]],
    "SBTNews.br@SD": [["SBT.News.br", "SBT News"]],
    "SBTRS.br@SD": [["SBT.RS.br", "SBT RS"]],
    "SBTRio.br@SD": [["SBT.Rio.br", "SBT Rio"]],
    "SBTTocantins.br@SD": [["SBT.Tocantins.br", "SBT Tocantins"]],
    "SCCSBT.br@SD": [["SCC.SBT.br", "SCC SBT"]],
    "SESCTV.br@SD": [["Sesc.TV.br", "Sesc TV"]],
    "SaborEArte.br@SD": [["Sabor.e.Arte.br", "Sabor & Arte"]],
    "Sextreme.br@SD": [["Sextreme.br", "Sextreme"]],
    "SexyHot.br@SD": [["Sexy.Hot.br", "Sexy Hot"]],
    "Shoptime.br@SD": [["Shoptime.br", "Shoptime"]],
    "SonyChannel.br@SD": [["Sony.Channel.br", "Sony Channel"]],
    "SonyMovies.br@SD": [["Sony.Movies.br", "Sony Movies"]],
    "Space.ar@Brazil": [["Space.br", "Space"]],
    "SporTV.br@SD": [["SporTV.br", "SporTV"]],
    "SporTV2.br@SD": [["SporTV.2.br", "SporTV 2"]],
    "SporTV3.br@SD": [["SporTV.3.br", "SporTV 3"]],
    "SporTV4.br@SD": [["SporTV.4.br", "SporTV 4"]],
    "SportyNet.br@SD": [["SportyNet.br", "SportyNet"]],
    "SportyNetPlus1.br@SD": [["SportyNet.1.br", "SportyNet+ 1"]],
    "SportyNetPlus2.br@SD": [["SportyNet.2.br", "SportyNet+ 2"]],
    "SportyNetPlus3.br@SD": [["SportyNet.3.br", "SportyNet+ 3"]],
    "StarChannel.br@SD": [["Star.Channel.br", "Star Channel"]],
    "StudioUniversalLatinAmerica.us@Brazil": [["Studio.Universal.br", "Studio Universal"]],
    "SyfyLatinAmerica.us@Brazil": [["Syfy.br", "Syfy"]],
    "TCMLatinAmerica.us@Brazil": [["TCM.br", "TCM"]],
    "TLCLatinAmerica.us@Brazil": [["TLC.br", "TLC"]],
    "TNTLatinAmerica.us@Brazil": [["TNT.br", "TNT"]],
    "TNTNovelas.br@SD": [["TNT.Novelas.br", "TNT Novelas"]],
    "TNTSeriesLatinAmerica.us@Brazil": [["TNT.Series.br", "TNT Séries"]],
    "TV.Alterosa.br@SD": [["TV.Alterosa.br", "TV Alterosa"]],
    "TV.Borborema.br@SD": [["TV.Borborema.br", "TV Borborema"]],
    "TV.Catarina.br@SD": [["TV.Catarina.br", "TV Catarina"]],
    "TV.Centro.America.br@SD": [["TV.Centro.America.br", "TV Centro América"]],
    "TV.Cidade.br@SD": [["TV.Cidade.br", "TV Cidade"]],
    "TV.Gazeta.Noroeste.br@SD": [["TV.Gazeta.Noroeste.br", "TV Gazeta Noroeste"]],
    "TV.Gazeta.Norte.br@SD": [["TV.Gazeta.Norte.br", "TV Gazeta Norte"]],
    "TV.Gazeta.Sul.br@SD": [["TV.Gazeta.Sul.br", "TV Gazeta Sul"]],
    "TV.Integracao.br@SD": [["TV.Integracao.br", "TV Integração"]],
    "TV.Interativa.br@SD": [["TV.Interativa.br", "TV Interativa"]],
    "TV.Liberal.br@SD": [["TV.Liberal.br", "TV Liberal"]],
    "TV.Manaira.br@SD": [["TV.Manaira.br", "TV Manaíra"]],
    "TV.Morena.br@SD": [["TV.Morena.br", "TV Morena"]],
    "TV.Sorocaba.br@SD": [["TV.Sorocaba.br", "TV Sorocaba"]],
    "TV.TEM.Itapetininga.br@SD": [["TV.TEM.Itapetininga.br", "TV TEM Itapetininga"]],
    "TV.TEM.Sorocaba.br@SD": [["TV.TEM.Sorocaba.br", "TV TEM Sorocaba"]],
    "TV.Tambau.br@SD": [["TV.Tambau.br", "TV Tambaú"]],
    "TV.Vitoria.br@SD": [["TV.Vitoria.br", "TV Vitória"]],
    "TVAlterosa.br@SD": [["TV.Alterosa.br", "TV Alterosa"]],
    "TVAnhanguera.br@SD": [["TV.Anhanguera.br", "TV Anhanguera"]],
    "TVAntena10.br@SD": [["TV.Antena.10.br", "TV Antena 10"]],
    "TVAparecida.br@SD": [["TV.Aparecida.br", "TV Aparecida"]],
    "TVAratu.br@SD": [["TV.Aratu.br", "TV Aratu"]],
    "TVAtalaia.br@SD": [["TV.Atalaia.br", "TV Atalaia"]],
    "TVBahia.br@HD": [["TV.Bahia.br", "TV Bahia"]],
    "TVBahia.br@SD": [["TV.Bahia.br", "TV Bahia"]],
    "TVBrasil.br@SD": [["TV.Brasil.br", "TV Brasil"]],
    "TVCaboBranco.br@SD": [["TV.Cabo.Branco.br", "TV Cabo Branco"]],
    "TVCamara.br@SD": [["TV.Camara.br", "TV Câmara"]],
    "TVCancaoNova.br@SD": [["Cancao.Nova.br", "Canção Nova"]],
    "TVClube.br@SD": [["TV.Clube.br", "TV Clube"]],
    "TVCorreio.br@SD": [["TV.Correio.br", "TV Correio"]],
    "TVCultura.br@SD": [["TV.Cultura.br", "TV Cultura"]],
    "TVDiario.br@SD": [["TV.Diario.br", "TV Diário"]],
    "TVEmTempo.br@SD": [["TV.Em.Tempo.br", "TV Em Tempo"]],
    "TVEscola.br@SD": [["TV.Escola.br", "TV Escola"]],
    "TVEvangelizar.br@SD": [["TV.Evangelizar.br", "TV Evangelizar"]],
    "TVGazeta.br@SD": [["TV.Gazeta.br", "TV Gazeta"]],
    "TVGloboBrasilia.br@SD": [["Globo.Brasilia.br", "Globo Brasília"]],
    "TVGloboMinas.br@SD": [["TV.Globo.Minas.br", "Globo Minas Gerais"]],
    "TVGloboRecife.br@SD": [["TV.Globo.Recife.br", "Globo Recife (Globo PE)"]],
    "TVGloboRio.br@SD": [["TV.Globo.Rio.br", "Globo Rio de Janeiro"]],
    "TVGloboSaoPaulo.br@SD": [["Globo.br", "Globo"]],
    "TVGoiania.br@SD": [["TV.Goiania.br", "TV Goiânia"]],
    "TVJangadeiro.br@SD": [["TV.Jangadeiro.br", "TV Jangadeiro"]],
    "TVJornalCaruaru.br@SD": [["TV.Jornal.br", "TV Jornal"]],
    "TVJustica.br@SD": [["TV.Justica.br", "TV Justiça"]],
    "TVLiberal.br@SD": [["TV.Liberal.br", "TV Liberal"]],
    "TVMirante.br@SD": [["TV.Mirante.br", "TV Mirante"]],
    "TVMorena.br@SD": [["TV.Morena.br", "TV Morena"]],
    "TVNovoTempo.br@SD": [["TV.Novo.Tempo.br", "TV Novo Tempo"]],
    "TVPaiEterno.br@SD": [["TV.Pai.Eterno.br", "TV Pai Eterno"]],
    "TVPajucara.br@SD": [["TV.Pajucara.br", "TV Pajuçara"]],
    "TVPampa.br@SD": [["TV.Pampa.br", "TV Pampa"]],
    "TVParanaiba.br@SD": [["TV.Paranaiba.br", "TV Paranaíba"]],
    "TVPontaNegra.br@SD": [["TV.Ponta.Negra.br", "TV Ponta Negra"]],
    "TVRaTimBum.br@SD": [["TV.Ra.Tim.Bum.br", "TV Rá Tim Bum"]],
    "TVRioSul.br@SD": [["TV.Rio.Sul.br", "TV Rio Sul"]],
    "TVSenado.br@SD": [["TV.Senado.br", "TV Senado"]],
    "TVSergipe.br@SD": [["TV.Sergipe.br", "TV Sergipe"]],
    "TVSerraDourada.br@SD": [["TV.Serra.Dourada.br", "TV Serra Dourada"]],
    "TVT.br@SD": [["TVT.br", "TVT"]],
    "TVTribuna.br@SD": [["TV.Tribuna.br", "TV Tribuna"]],
    "TVTropical.br@SD": [["TV.Tropical.br", "TV Tropical"]],
    "TVVerdesMares.br@SD": [["TV.Verdes.Mares.br", "TV Verdes Mares"]],
    "TVVitoria.br@SD": [["TV.Vitoria.br", "TV Vitória"]],
    "TelecineAction.br@SD": [["Telecine.Action.br", "Telecine Action"]],
    "TelecineCult.br@SD": [["Telecine.Cult.br", "Telecine Cult"]],
    "TelecineFun.br@SD": [["Telecine.Fun.br", "Telecine Fun"]],
    "TelecinePipoca.br@SD": [["Telecine.Pipoca.br", "Telecine Pipoca"]],
    "TelecinePremium.br@SD": [["Telecine.Premium.br", "Telecine Premium"]],
    "TelecineTouch.br@SD": [["Telecine.Touch.br", "Telecine Touch"]],
    "TerraViva.br@SD": [["Terraviva.br", "Terraviva"]],
    "TimesCNBC.br@SD": [["Times.CNBC.br", "Times CNBC"]],
    "Tooncast.us@SD": [["Tooncast.br", "Tooncast"]],
    "TraceBrasil.br@SD": [["Trace.Brasil.br", "Trace Brasil"]],
    "TravelAndFood.br@SD": [["Travel.and.Food.br", "Travel & Food"]],
    "TravelBoxBrazil.br@SD": [["Travel.Box.Brazil.br", "Travel Box Brazil"]],
    "TripBrasil.br@SD": [["Trip.Brasil.Channel.br", "Trip Brasil Channel"]],
    "USANetworkLatinAmerica.us@Brazil": [["USA.br", "USA"]],
    "UniversalPremiere.br@SD": [["Universal.Premiere.br", "Universal Premiere"]],
    "UniversalReality.br@SD": [["Universal.Reality.br", "Universal Reality"]],
    "UniversalTVLatinAmerica.us@Brazil": [["Universal.br", "Universal TV"]],
    "UnivespTV.br@SD": [["Univesp.TV.br", "Univesp TV"]],
    "Venus.br@SD": [["Venus.br", "Venus"]],
    "WarnerChannel.us@Brazil": [["Warner.br", "Warner Channel"]],
    "WooHoo.br@SD": [["Woohoo.br", "Woohoo"]],
    "WoohooSurf.br@SD": [["Woohoo.Surf.br", "Woohoo Surf"]],
    "Xsports.br@SD": [["XSports.br", "XSports"]],
    "Yupi.br@SD": [["Yupi.br", "Yupi"]],
    "ZooMoo.br@SD": [["Zoo.Moo.br", "ZooMoo"]],
    "truTV.br@SD": [["TruTV.br", "TruTV"]],
}

BR_ALIAS_SPECS = []

def add_brazil_layer():
    src_channels = {}
    progs = {}
    for code, url in BR_SOURCES.items():
        try:
            chs, prs = load_source_bytes(fetch(url))
        except Exception as e:
            print(f"FALHA {code} {url}: {e}", file=sys.stderr)
            continue
        src_channels[code] = chs
        for chid, lst in prs.items():
            progs[(code, chid)] = lst
        gc.collect()
    mapped_keys = set()
    # Canais normalizados: fonte preferida primeiro, restantes preenchem falhas.
    for final_id, spec in BR_MAP.items():
        display = spec["display"]
        first_src_ch = None
        for code, src_id in spec["sources"]:
            if first_src_ch is None:
                first_src_ch = src_channels.get(code, {}).get(src_id)
            mapped_keys.add((code, src_id))
        ensure_channel(final_id, display, first_src_ch)
        total = 0
        for code, src_id in spec["sources"]:
            n = 0
            for prb in progs.get((code, src_id), []):
                n += add_programme(ET.fromstring(prb), final_id, skip_placeholders=True)
            total += n
            report.append((final_id, f"{code}:{src_id}", n))
        # Aliases antigos (São.Paulo/SP.. e variantes HD): cópia no fim da
        # camada brasileira, depois das guias, com a grelha final completa.
        for alias_id in spec.get("aliases", []):
            if alias_id != final_id:
                BR_ALIAS_SPECS.append((alias_id, final_id, display))
        print(f"BR {final_id}: {total} programas")
    # Canais BR1/BR2 fora do mapa: entram com o id original, BR1 primeiro.
    for code in ("BR1", "BR2"):
        if code not in src_channels:
            continue
        for cid, ch in src_channels[code].items():
            if cid and (code, cid) not in mapped_keys and cid not in channels:
                channels[cid] = ch
        n = 0
        for (cd, chid), lst in progs.items():
            if cd != code or (code, chid) in mapped_keys:
                continue
            for prb in lst:
                n += add_programme(ET.fromstring(prb), chid, skip_placeholders=True)
        print(code, "restantes programas:", n)

def add_brazil_guide():
    guide_paths = []
    for d in GUIDE_DIRS:
        if d:
            for name in ("guide-br.xml", "guide-br-mi.xml", "guide-br-mi2.xml", "guide-br-mi3.xml"):
                cand = os.path.join(d, name)
                if os.path.exists(cand):
                    guide_paths.append(cand)
            if guide_paths:
                break
    if not guide_paths:
        print("SEM GUIAS BRASILEIRAS guide-br*.xml", file=sys.stderr)
        return
    for guide_path in guide_paths:
        add_brazil_guide_file(guide_path)

def add_brazil_guide_file(guide_path):
    # Mapa explícito primeiro; canais não mapeados entram normalizados.
    id_map = dict(BR_GUIDE_MAP)
    src_channels = {}
    try:
        for kind, el in stream_items(guide_path):
            if kind == "channel":
                src_channels[el.get("id")] = el
            else:
                break
    except Exception as e:
        print(f"FALHA GUIA BR {guide_path}: {e}", file=sys.stderr)
        return
    for cid, ch in src_channels.items():
        if cid in id_map:
            continue
        dn = ch.find("display-name")
        display = (dn.text or "").strip() if dn is not None else ""
        final_id = normalize_br_guide_id(cid)
        if not display:
            display = final_id[:-3].replace(".", " ")
        id_map[cid] = [(final_id, display)]
    n = add_mapped(guide_path, id_map, os.path.basename(guide_path))
    print(os.path.basename(guide_path), "programas mapeados:", n)

add_brazil_layer()
add_brazil_guide()
for _alias_id, _final_id, _display in BR_ALIAS_SPECS:
    ensure_channel(_alias_id, _display, channels.get(_final_id))
    _n = 0
    for _pr in [p for p in programmes if p[0] == _final_id]:
        _n += add_programme(ET.fromstring(_pr[2]), _alias_id)
    report.append((_alias_id, f"alias:{_final_id}", _n))

# Aliases brasileiros servidos por canais de outra base com a mesma grelha.
BR_ALIAS_EXTRA = {
    "Fox.News.us2": [("Fox.News.br", "Fox News")],
    "FoxNews.us2": [("Fox.News.br", "Fox News")],
}
_by_ch = {}
for _p in programmes:
    _by_ch.setdefault(_p[0], []).append(_p)
for _src, _targets in BR_ALIAS_EXTRA.items():
    for _new_id, _display in _targets:
        ensure_channel(_new_id, _display, channels.get(_src))
        _n = 0
        for _pr in _by_ch.get(_src, []):
            _n += add_programme(ET.fromstring(_pr[2]), _new_id)
        report.append((_new_id, f"base:{_src}", _n))


# ---------------------------------------------------------------------------
# Camada norte-americana v5: fontes epgshare US normalizadas + guia iptv-org US.
US_MAP = {
    "365BLK.us": {"display": "365BLK", "sources": [["US2", "365BLK.us2"]], "aliases": ["365BLK.us2"]},
    "3ABN.Dare.to.Dream.Network.us": {"display": "3ABN Dare to Dream Network", "sources": [["US2", "3ABN.Dare.to.Dream.Network.us2"]], "aliases": ["3ABN.Dare.to.Dream.Network.us2"]},
    "3ABN.International.Network.us": {"display": "3ABN International Network", "sources": [["US2", "3ABN.International.Network.us2"]], "aliases": ["3ABN.International.Network.us2"]},
    "3ABN.Kids.Network.us": {"display": "3ABN Kids Network", "sources": [["US2", "3ABN.Kids.Network.us2"]], "aliases": ["3ABN.Kids.Network.us2"]},
    "3ABN.Latino.Network.us": {"display": "3ABN Latino Network", "sources": [["US2", "3ABN.Latino.Network.us2"]], "aliases": ["3ABN.Latino.Network.us2"]},
    "3ABN.Praise.Him.Music.us": {"display": "3ABN Praise Him Music", "sources": [["US2", "3ABN.Praise.Him.Music.us2"]], "aliases": ["3ABN.Praise.Him.Music.us2"]},
    "3ABN.Proclaim.Network.us": {"display": "3ABN Proclaim Network", "sources": [["US2", "3ABN.Proclaim.Network.us2"]], "aliases": ["3ABN.Proclaim.Network.us2"]},
    "3ABN.Radio.Network.us": {"display": "3ABN Radio Network", "sources": [["US2", "3ABN.Radio.Network.us2"]], "aliases": ["3ABN.Radio.Network.us2"]},
    "3ABN.us": {"display": "3ABN", "sources": [["US2", "3ABN.us2"]], "aliases": ["3ABN.us2"]},
    "80s.Sitcoms.us": {"display": "80s Sitcoms", "sources": [["US2", "80s.Sitcoms.us2"]], "aliases": ["80s.Sitcoms.us2"]},
    "88.Films.us": {"display": "88 Films", "sources": [["US2", "88.Films.us2"]], "aliases": ["88.Films.us2"]},
    "88.TV.us": {"display": "88 TV", "sources": [["US2", "88.TV.us2"]], "aliases": ["88.TV.us2"]},
    "90s.Sitcoms.us": {"display": "90s Sitcoms", "sources": [["US2", "90s.Sitcoms.us2"]], "aliases": ["90s.Sitcoms.us2"]},
    "A.and.E.us": {"display": "A&E", "sources": [["US2", "A.and.E.HD.East.us2"]], "aliases": ["A.and.E.HD.East.us2"]},
    "ABC.News.Live.us": {"display": "ABC News Live", "sources": [["US2", "ABC.News.Live.us2"]], "aliases": ["ABC.News.Live.us2"]},
    "ABC.West.us": {"display": "ABC (West)", "sources": [["US2", "ABC.National.Feed.Pacific.us2"]], "aliases": ["ABC.National.Feed.Pacific.us2"]},
    "ABC.us": {"display": "ABC", "sources": [["US2", "ABC.National.Feed.us2"]], "aliases": ["ABC.National.Feed.us2"]},
    "ABS.CBN.News.Channel.us": {"display": "ABS-CBN News Channel", "sources": [["US2", "ABS-CBN.News.Channel.us2"]], "aliases": ["ABS-CBN.News.Channel.us2"]},
    "ACC.Digital.Network.us": {"display": "ACC Digital Network", "sources": [["US2", "ACC.Digital.Network.us2"]], "aliases": ["ACC.Digital.Network.us2"]},
    "ACC.Network.us": {"display": "ACC Network", "sources": [["US2", "ACC.Network.us2"]], "aliases": ["ACC.Network.us2"]},
    "ACE.TV.us": {"display": "ACE TV", "sources": [["US2", "ACE.TV.us2"]], "aliases": ["ACE.TV.us2"]},
    "AMC.us": {"display": "AMC+", "sources": [["US2", "AMC+.us2"], ["US2", "AMC.HD.us2"]], "aliases": ["AMC+.us2", "AMC.HD.us2"]},
    "AMG.TV.us": {"display": "AMG TV", "sources": [["US2", "AMG.TV.us2"]], "aliases": ["AMG.TV.us2"]},
    "ATN.Cricket.Plus.us": {"display": "ATN Cricket Plus", "sources": [["US2", "ATN.Cricket.Plus.us2"]], "aliases": ["ATN.Cricket.Plus.us2"]},
    "ATN.Movies.us": {"display": "ATN Movies", "sources": [["US2", "ATN.Movies.us2"]], "aliases": ["ATN.Movies.us2"]},
    "AWE.A.Wealth.of.Entertainment.us": {"display": "AWE A Wealth of Entertainment", "sources": [["US2", "AWE.A.Wealth.of.Entertainment.HD.us2"]], "aliases": ["AWE.A.Wealth.of.Entertainment.HD.us2"]},
    "AWE.Plus.us": {"display": "AWE Plus", "sources": [["US2", "AWE.Plus.us2"]], "aliases": ["AWE.Plus.us2"]},
    "AXS.TV.us": {"display": "AXS TV", "sources": [["US2", "AXS.TV.us2"]], "aliases": ["AXS.TV.us2"]},
    "Aapka.Colors.us": {"display": "AAPKA Colors US", "sources": [["US2", "AAPKA.Colors.US.us2"]], "aliases": ["AAPKA.Colors.US.us2"]},
    "AccuWeather.us": {"display": "AccuWeather", "sources": [["US2", "AccuWeather.HD.us2"]], "aliases": ["AccuWeather.HD.us2"]},
    "Action.Channel.us": {"display": "Action Channel", "sources": [["US2", "Action.Channel.us2"]], "aliases": ["Action.Channel.us2"]},
    "Action.Plus.us": {"display": "Action Plus", "sources": [["US2", "Action.Plus.us2"]], "aliases": ["Action.Plus.us2"]},
    "Adult.On.Demand.us": {"display": "Adult On Demand", "sources": [["US2", "Adult.On.Demand.us2"]], "aliases": ["Adult.On.Demand.us2"]},
    "Adult.Swim.us": {"display": "Adult Swim", "sources": [["US2", "AdultSwim.com.Cartoon.Network.us2"]], "aliases": ["AdultSwim.com.Cartoon.Network.us2"]},
    "Air.and.Space.us": {"display": "Air and Space", "sources": [["US2", "Air.and.Space.us2"]], "aliases": ["Air.and.Space.us2"]},
    "Al.Jazeera.Arabic.us": {"display": "Al Jazeera Arabic", "sources": [["ALJAZEERA1", "AlJazeera.Arabic.net"]], "aliases": ["AlJazeera.Arabic.net"]},
    "Al.Jazeera.English.us": {"display": "Al Jazeera English", "sources": [["ALJAZEERA1", "AlJazeera.English.net"]], "aliases": ["AlJazeera.English.net"]},
    "Altitude.Sports.2.us": {"display": "Altitude Sports 2", "sources": [["US2", "Altitude.Sports.2.HD.us2"]], "aliases": ["Altitude.Sports.2.HD.us2"]},
    "Altitude.Sports.us": {"display": "Altitude Sports", "sources": [["US2", "Altitude.Sports.us2"]], "aliases": ["Altitude.Sports.us2"]},
    "Amazon.Movies.us": {"display": "Amazon Movies", "sources": [["US2", "Amazon.Movies.us2"]], "aliases": ["Amazon.Movies.us2"]},
    "American.Crimes.us": {"display": "American Crimes", "sources": [["US2", "American.Crimes.us2"], ["PLEX1", "plex.tv.American.Crimes.plex"]], "aliases": ["American.Crimes.us2", "plex.tv.American.Crimes.plex"]},
    "American.Heroes.Channel.us": {"display": "American Heroes Channel", "sources": [["US2", "American.Heroes.Channel.HD.us2"]], "aliases": ["American.Heroes.Channel.HD.us2"]},
    "Americas.Test.Kitchen.us": {"display": "America’s Test Kitchen", "sources": [["US2", "America’s.Test.Kitchen.us2"]], "aliases": ["America’s.Test.Kitchen.us2"]},
    "Anheuser.Busch.Private.Network.us": {"display": "Anheuser Busch Private Network", "sources": [["US2", "Anheuser.Busch.Private.Network.us2"]], "aliases": ["Anheuser.Busch.Private.Network.us2"]},
    "Animal.Planet.West.us": {"display": "Animal Planet (West)", "sources": [["US2", "Animal.Planet.HD.(Pacific).us2"]], "aliases": ["Animal.Planet.HD.(Pacific).us2"]},
    "Animal.Planet.us": {"display": "Animal Planet", "sources": [["US2", "Animal.Planet.HD.us2"]], "aliases": ["Animal.Planet.HD.us2"]},
    "Antena.3.Internacional.us": {"display": "Antena 3 Internacional", "sources": [["US2", "Antena.3.Internacional.us2"]], "aliases": ["Antena.3.Internacional.us2"]},
    "Antenna.TV.us": {"display": "Antenna TV", "sources": [["US2", "Antenna.TV.us2"]], "aliases": ["Antenna.TV.us2"]},
    "Arizona.Family.Sports.us": {"display": "Arizona Family Sports", "sources": [["US2", "Arizona.Family.Sports.us2"], ["US_LOCALS1", "KPHE-LD.us_locals1"], ["US_LOCALS1", "KAZS-DT.us_locals1"]], "aliases": ["Arizona.Family.Sports.us2", "KAZS-DT.us_locals1", "KPHE-LD.us_locals1"]},
    "Aspire.TV.us": {"display": "Aspire TV", "sources": [["US2", "ASPiRE.HD.us2"]], "aliases": ["ASPiRE.HD.us2"]},
    "Atrescine.us": {"display": "Atrescine", "sources": [["US2", "Atrescine.us2"]], "aliases": ["Atrescine.us2"]},
    "Atreseries.us": {"display": "Atreseries", "sources": [["US2", "Atreseries.us2"]], "aliases": ["Atreseries.us2"]},
    "Azteca.Internacional.us": {"display": "Azteca Internacional", "sources": [["PLEX1", "plex.tv.Azteca.Internacional.plex"]], "aliases": ["plex.tv.Azteca.Internacional.plex"]},
    "BBC.America.us": {"display": "BBC America", "sources": [["US2", "BBC.America.HD.us2"]], "aliases": ["BBC.America.HD.us2"]},
    "BBC.Dinos.247.us": {"display": "BBC Dinos 24/7", "sources": [["US2", "BBC.Dinos.24/7.us2"]], "aliases": ["BBC.Dinos.24/7.us2"]},
    "BBC.News.North.America.us": {"display": "BBC News (North America)", "sources": [["US2", "BBC.News.(North.America).HD.us2"], ["PLEX1", "plex.tv.BBC.News.(North.America).plex"]], "aliases": ["BBC.News.(North.America).HD.us2", "plex.tv.BBC.News.(North.America).plex"]},
    "BET.Gospel.us": {"display": "BET Gospel", "sources": [["US2", "BET.GOSPEL.us2"]], "aliases": ["BET.GOSPEL.us2"]},
    "BET.Her.us": {"display": "BET Her", "sources": [["US2", "BET.Her.us2"]], "aliases": ["BET.Her.us2"]},
    "BET.Jams.us": {"display": "BET Jams", "sources": [["US2", "BET.Jams.us2"]], "aliases": ["BET.Jams.us2"]},
    "BET.Soul.us": {"display": "BET Soul", "sources": [["US2", "BET.Soul.us2"]], "aliases": ["BET.Soul.us2"]},
    "BET.West.us": {"display": "BET (West)", "sources": [["US2", "BET.HD.(Pacific).us2"]], "aliases": ["BET.HD.(Pacific).us2"]},
    "BET.us": {"display": "BET", "sources": [["US2", "BET.HD.us2"]], "aliases": ["BET.HD.us2"]},
    "BINGE-TV.us": {"display": "BINGE-TV", "sources": [["US2", "BINGE-TV.us2"]], "aliases": ["BINGE-TV.us2"]},
    "BYUtv.us": {"display": "BYUtv", "sources": [["US2", "BYU-TV.us2"], ["US_LOCALS1", "K18HO-D.us_locals1"], ["US_LOCALS1", "K26EM-D.us_locals1"], ["US_LOCALS1", "K38AQ-D.us_locals1"], ["US_LOCALS1", "K36FM-D.us_locals1"], ["US_LOCALS1", "K14DE-D.us_locals1"], ["US_LOCALS1", "K46HO-D.us_locals1"], ["US_LOCALS1", "K38LA-D.us_locals1"], ["US_LOCALS1", "K47KS-D.us_locals1"], ["US_LOCALS1", "K27KD-D.us_locals1"], ["US_LOCALS1", "K36FT-D.us_locals1"], ["US_LOCALS1", "K33GE-D.us_locals1"], ["US_LOCALS1", "K48IJ-D.us_locals1"], ["US_LOCALS1", "K49LR-D.us_locals1"], ["US_LOCALS1", "K23FQ-D.us_locals1"], ["US_LOCALS1", "K17DG-D.us_locals1"], ["US_LOCALS1", "K36KV-D.us_locals1"], ["US_LOCALS1", "K35IK-D.us_locals1"], ["US_LOCALS1", "K45HD-D.us_locals1"], ["US_LOCALS1", "K25HG-D.us_locals1"], ["US_LOCALS1", "K18DN-D.us_locals1"], ["US_LOCALS1", "K38AJ-D.us_locals1"], ["US_LOCALS1", "K20JZ-D.us_locals1"], ["US_LOCALS1", "KBYU-DT.us_locals1"], ["US_LOCALS1", "K39HS-D.us_locals1"], ["US_LOCALS1", "K39JL-D.us_locals1"], ["US_LOCALS1", "K32JP-D.us_locals1"], ["US_LOCALS1", "K27ID-D.us_locals1"], ["US_LOCALS1", "K27GN-D.us_locals1"], ["US_LOCALS1", "K47KX-D.us_locals1"], ["US_LOCALS1", "K44IS-D.us_locals1"], ["US_LOCALS1", "K42AF-D.us_locals1"], ["US_LOCALS1", "K39JZ-D.us_locals1"], ["US_LOCALS1", "K43OP-D.us_locals1"]], "aliases": ["BYU-TV.us2", "K14DE-D.us_locals1", "K17DG-D.us_locals1", "K18DN-D.us_locals1", "K18HO-D.us_locals1", "K20JZ-D.us_locals1", "K23FQ-D.us_locals1", "K25HG-D.us_locals1", "K26EM-D.us_locals1", "K27GN-D.us_locals1", "K27ID-D.us_locals1", "K27KD-D.us_locals1", "K32JP-D.us_locals1", "K33GE-D.us_locals1", "K35IK-D.us_locals1", "K36FM-D.us_locals1", "K36FT-D.us_locals1", "K36KV-D.us_locals1", "K38AJ-D.us_locals1", "K38AQ-D.us_locals1", "K38LA-D.us_locals1", "K39HS-D.us_locals1", "K39JL-D.us_locals1", "K39JZ-D.us_locals1", "K42AF-D.us_locals1", "K43OP-D.us_locals1", "K44IS-D.us_locals1", "K45HD-D.us_locals1", "K46HO-D.us_locals1", "K47KS-D.us_locals1", "K47KX-D.us_locals1", "K48IJ-D.us_locals1", "K49LR-D.us_locals1", "KBYU-DT.us_locals1"]},
    "Baby.TV.US.us": {"display": "Baby TV US", "sources": [["US2", "Baby.TV.US.us2"]], "aliases": ["Baby.TV.US.us2"]},
    "BabyFirst.us": {"display": "BabyFirst", "sources": [["US2", "BabyFirst.TV.us2"]], "aliases": ["BabyFirst.TV.us2"]},
    "Bandamax.us": {"display": "Bandamax", "sources": [["US2", "Bandamax.us2"]], "aliases": ["Bandamax.us2"]},
    "Bang.U.us": {"display": "Bang U", "sources": [["US2", "Bang.U.us2"]], "aliases": ["Bang.U.us2"]},
    "Barvanna.Network.us": {"display": "Barvanna Network", "sources": [["US2", "Barvanna.Network.us2"]], "aliases": ["Barvanna.Network.us2"]},
    "Big.12.Studios.us": {"display": "Big 12 Studios", "sources": [["US2", "Big.12.Studios.us2"]], "aliases": ["Big.12.Studios.us2"]},
    "Big.Ten.Network.Overflow.us": {"display": "Big Ten Network Overflow", "sources": [["US2", "Big.Ten.Network.Overflow.HD.us2"], ["US2", "Big.Ten.Network.Overflow.us2"]], "aliases": ["Big.Ten.Network.Overflow.HD.us2", "Big.Ten.Network.Overflow.us2"]},
    "Big.Ten.Network.us": {"display": "Big Ten Network", "sources": [["US2", "Big.Ten.Network.HD.us2"]], "aliases": ["Big.Ten.Network.HD.us2"]},
    "Billiard.TV.us": {"display": "Billiard TV", "sources": [["US2", "Billiard.TV.us2"], ["PLEX1", "plex.tv.Billiard.TV.plex"]], "aliases": ["Billiard.TV.us2", "plex.tv.Billiard.TV.plex"]},
    "Biz.TV.us": {"display": "Biz TV", "sources": [["US2", "Biz.TV.us2"]], "aliases": ["Biz.TV.us2"]},
    "Black.Voices.us": {"display": "Black Voices", "sources": [["US2", "Black.Voices.us2"]], "aliases": ["Black.Voices.us2"]},
    "Blaze.TV.us": {"display": "Blaze TV", "sources": [["US2", "Blaze.TV.us2"]], "aliases": ["Blaze.TV.us2"]},
    "Bloomberg.TV.Plus.us": {"display": "Bloomberg TV", "sources": [["US2", "Bloomberg.Business.Television.us2"], ["US2", "Bloomberg.HD.us2"], ["PLEX1", "plex.tv.Bloomberg.TV.plex"], ["US_LOCALS1", "K20AC-D.us_locals1"]], "aliases": ["Bloomberg.Business.Television.us2", "Bloomberg.HD.us2", "K20AC-D.us_locals1", "plex.tv.Bloomberg.TV.plex"]},
    "Blossom.TV.us": {"display": "Blossom TV", "sources": [["US2", "Blossom.TV.us2"]], "aliases": ["Blossom.TV.us2"]},
    "Bon.Appetit.TV.us": {"display": "Bon Appétit TV", "sources": [["US2", "Bon.Appétit.TV.us2"]], "aliases": ["Bon.Appétit.TV.us2"]},
    "Boomerang.us": {"display": "Boomerang", "sources": [["US2", "Boomerang.us2"]], "aliases": ["Boomerang.us2"]},
    "Bounce.TV.us": {"display": "Bounce TV", "sources": [["US2", "Bounce.TV.us2"], ["US_LOCALS1", "K50AM-D.us_locals1"], ["US_LOCALS1", "WSFJ-DT.us_locals1"], ["US_LOCALS1", "WDLI-DT.us_locals1"], ["US_LOCALS1", "WFPX-DT.us_locals1"], ["US_LOCALS1", "WLWC-DT.us_locals1"], ["US_LOCALS1", "WCLJ-DT.us_locals1"], ["US_LOCALS1", "WHLZ-LD.us_locals1"], ["US_LOCALS1", "WRZH-LD.us_locals1"], ["US_LOCALS1", "WLZH-LD.us_locals1"], ["US_LOCALS1", "WNFT-LD.us_locals1"], ["US_LOCALS1", "KUMY-LD.us_locals1"], ["US_LOCALS1", "KILM-DT.us_locals1"]], "aliases": ["Bounce.TV.us2", "K50AM-D.us_locals1", "KILM-DT.us_locals1", "KUMY-LD.us_locals1", "WCLJ-DT.us_locals1", "WDLI-DT.us_locals1", "WFPX-DT.us_locals1", "WHLZ-LD.us_locals1", "WLWC-DT.us_locals1", "WLZH-LD.us_locals1", "WNFT-LD.us_locals1", "WRZH-LD.us_locals1", "WSFJ-DT.us_locals1"]},
    "Bowling.TV.us": {"display": "Bowling TV", "sources": [["US2", "Bowling.TV.us2"], ["PLEX1", "plex.tv.Bowling.TV.plex"]], "aliases": ["Bowling.TV.us2", "plex.tv.Bowling.TV.plex"]},
    "BraZZers.TV.Plus.us": {"display": "BraZZers TV Plus", "sources": [["US2", "BraZZers.TV.Plus.us2"]], "aliases": ["BraZZers.TV.Plus.us2"]},
    "Bravo.West.us": {"display": "Bravo (West)", "sources": [["US2", "Bravo.(Pacific).us2"]], "aliases": ["Bravo.(Pacific).us2"]},
    "Bravo.us": {"display": "Bravo", "sources": [["US2", "Bravo.HD.us2"]], "aliases": ["Bravo.HD.us2"]},
    "Busted.TV.us": {"display": "Busted TV", "sources": [["US2", "Busted.TV.us2"], ["US_LOCALS1", "W34EY-D.us_locals1"], ["US_LOCALS1", "W23BW-D.us_locals1"]], "aliases": ["Busted.TV.us2", "W23BW-D.us_locals1", "W34EY-D.us_locals1"]},
    "Buzzr.us": {"display": "BUZZR", "sources": [["US2", "BUZZR.Stream.us2"], ["PLEX1", "plex.tv.BUZZR.plex"]], "aliases": ["BUZZR.Stream.us2", "plex.tv.BUZZR.plex"]},
    "C.SPAN.us": {"display": "C-SPAN", "sources": [["US2", "CSPAN.us2"]], "aliases": ["CSPAN.us2"]},
    "C.SPAN2.us": {"display": "C-SPAN2", "sources": [["US2", "CSPAN2.us2"]], "aliases": ["CSPAN2.us2"]},
    "C.SPAN3.us": {"display": "C-SPAN3", "sources": [["US2", "CSPAN3.us2"]], "aliases": ["CSPAN3.us2"]},
    "CANAL.22.INTERNACIONAL.us": {"display": "CANAL 22 INTERNACIONAL", "sources": [["US2", "CANAL.22.INTERNACIONAL.us2"]], "aliases": ["CANAL.22.INTERNACIONAL.us2"]},
    "CARACOL.INTERNATIONAL.us": {"display": "CARACOL INTERNATIONAL", "sources": [["US2", "CARACOL.INTERNATIONAL.us2"]], "aliases": ["CARACOL.INTERNATIONAL.us2"]},
    "CASH.us": {"display": "CASH", "sources": [["US2", "CASH.us2"]], "aliases": ["CASH.us2"]},
    "CBET.ca": {"display": "CBET-DT", "sources": [["US_LOCALS1", "CBET-DT.us_locals1"]], "aliases": ["CBET-DT.us_locals1"]},
    "CBFT.ca": {"display": "CBFT-DT", "sources": [["US_LOCALS1", "CBFT-DT.us_locals1"]], "aliases": ["CBFT-DT.us_locals1"]},
    "CBLFT.ca": {"display": "CBLFT-DT", "sources": [["US_LOCALS1", "CBLFT-DT.us_locals1"]], "aliases": ["CBLFT-DT.us_locals1"]},
    "CBMT.ca": {"display": "CBMT-DT", "sources": [["US_LOCALS1", "CBMT-DT.us_locals1"]], "aliases": ["CBMT-DT.us_locals1"]},
    "CBO.us": {"display": "CBO", "sources": [["US2", "CBO.us2"]], "aliases": ["CBO.us2"]},
    "CBOFT.ca": {"display": "CBOFT-DT", "sources": [["US_LOCALS1", "CBOFT-DT.us_locals1"]], "aliases": ["CBOFT-DT.us_locals1"]},
    "CBS.News.us": {"display": "CBS News", "sources": [["US2", "CBS.News.National.Stream.us2"]], "aliases": ["CBS.News.National.Stream.us2"]},
    "CBS.Sports.Golazo.Network.us": {"display": "CBS Sports Golazo Network", "sources": [["US2", "CBS.Sports.Golazo.Network.us2"]], "aliases": ["CBS.Sports.Golazo.Network.us2"]},
    "CBS.Sports.HQ.us": {"display": "CBS Sports HQ", "sources": [["US2", "CBS.Sports.HQ.us2"]], "aliases": ["CBS.Sports.HQ.us2"]},
    "CBS.Sports.Network.us": {"display": "CBS Sports Network", "sources": [["US2", "CBS.Sports.Network.HD.us2"]], "aliases": ["CBS.Sports.Network.HD.us2"]},
    "CBS.West.us": {"display": "CBS (West)", "sources": [["US2", "CBS.West.us2"]], "aliases": ["CBS.West.us2"]},
    "CBS.us": {"display": "CBS", "sources": [["US2", "CBS.Streaming.SD.East.feed.us2"]], "aliases": ["CBS.Streaming.SD.East.feed.us2"]},
    "CBUFT.ca": {"display": "CBUFT-DT", "sources": [["US_LOCALS1", "CBUFT-DT.us_locals1"]], "aliases": ["CBUFT-DT.us_locals1"]},
    "CCTV4-China.Central.TV.us": {"display": "CCTV4-China Central TV", "sources": [["US2", "CCTV4-China.Central.TV.us2"]], "aliases": ["CCTV4-China.Central.TV.us2"]},
    "CFCF.ca": {"display": "CFCF-DT", "sources": [["US_LOCALS1", "CFCF-DT.us_locals1"]], "aliases": ["CFCF-DT.us_locals1"]},
    "CFCNL.ca": {"display": "CFCNL-DT", "sources": [["US_LOCALS1", "CFCNL-DT.us_locals1"]], "aliases": ["CFCNL-DT.us_locals1"]},
    "CFHD.ca": {"display": "CFHD-DT", "sources": [["US_LOCALS1", "CFHD-DT.us_locals1"]], "aliases": ["CFHD-DT.us_locals1"]},
    "CFJP.ca": {"display": "CFJP-DT", "sources": [["US_LOCALS1", "CFJP-DT.us_locals1"], ["US_LOCALS1", "CFKS-DT.us_locals1"], ["US_LOCALS1", "CFGS-DT.us_locals1"]], "aliases": ["CFGS-DT.us_locals1", "CFJP-DT.us_locals1", "CFKS-DT.us_locals1"]},
    "CFN.CATHOLIC.FAITH.NETWORK.us": {"display": "CFN CATHOLIC FAITH NETWORK", "sources": [["US2", "CFN.CATHOLIC.FAITH.NETWORK.us2"]], "aliases": ["CFN.CATHOLIC.FAITH.NETWORK.us2"]},
    "CFPL.ca": {"display": "CFPL-DT", "sources": [["US_LOCALS1", "CFPL-DT.us_locals1"]], "aliases": ["CFPL-DT.us_locals1"]},
    "CFTV.ca": {"display": "CFTV-DT", "sources": [["US_LOCALS1", "CFTV-DT.us_locals1"]], "aliases": ["CFTV-DT.us_locals1"]},
    "CHCH.ca": {"display": "CHCH-DT", "sources": [["US_LOCALS1", "CHCH-DT.us_locals1"]], "aliases": ["CHCH-DT.us_locals1"]},
    "CHEK.ca": {"display": "CHEK-DT", "sources": [["US_LOCALS1", "CHEK-DT.us_locals1"]], "aliases": ["CHEK-DT.us_locals1"]},
    "CHEX.ca": {"display": "CHEX-DT", "sources": [["US_LOCALS1", "CHEX-DT.us_locals1"]], "aliases": ["CHEX-DT.us_locals1"]},
    "CHLT.ca": {"display": "CHLT-DT", "sources": [["US_LOCALS1", "CHLT-DT.us_locals1"]], "aliases": ["CHLT-DT.us_locals1"]},
    "CHNB.ca": {"display": "CHNB-DT", "sources": [["US_LOCALS1", "CHNB-DT.us_locals1"]], "aliases": ["CHNB-DT.us_locals1"]},
    "CHNM.ca": {"display": "CHNM-DT1", "sources": [["US_LOCALS1", "CHNM-DT1.us_locals1"], ["US_LOCALS1", "CHNM-DT.us_locals1"]], "aliases": ["CHNM-DT.us_locals1", "CHNM-DT1.us_locals1"]},
    "CHNU.ca": {"display": "CHNU-DT1", "sources": [["US_LOCALS1", "CHNU-DT1.us_locals1"], ["US_LOCALS1", "CHNU-DT.us_locals1"]], "aliases": ["CHNU-DT.us_locals1", "CHNU-DT1.us_locals1"]},
    "CHOT.ca": {"display": "CHOT-DT", "sources": [["US_LOCALS1", "CHOT-DT.us_locals1"], ["US_LOCALS1", "CFTM-DT.us_locals1"]], "aliases": ["CFTM-DT.us_locals1", "CHOT-DT.us_locals1"]},
    "CHSN.Plus.us": {"display": "CHSN Plus", "sources": [["US2", "CHSN.Plus.us2"]], "aliases": ["CHSN.Plus.us2"]},
    "CHWI.ca": {"display": "CHWI-DT", "sources": [["US_LOCALS1", "CHWI-DT.us_locals1"], ["US_LOCALS1", "CHWIDT60.us_locals1"]], "aliases": ["CHWI-DT.us_locals1", "CHWIDT60.us_locals1"]},
    "CIMT.ca": {"display": "CIMT-DT", "sources": [["US_LOCALS1", "CIMT-DT.us_locals1"]], "aliases": ["CIMT-DT.us_locals1"]},
    "CINEVAULT.us": {"display": "CINEVAULT", "sources": [["PLEX1", "plex.tv.CINEVAULT.plex"], ["US2", "CINEVAULT.us2"]], "aliases": ["CINEVAULT.us2", "plex.tv.CINEVAULT.plex"]},
    "CIVO.ca": {"display": "CIVO-DT", "sources": [["US_LOCALS1", "CIVO-DT.us_locals1"], ["US_LOCALS1", "CIVM-DT.us_locals1"], ["US_LOCALS1", "CIVS-DT.us_locals1"], ["US_LOCALS1", "CIVC-DT.us_locals1"], ["US_LOCALS1", "CIVB-DT1.us_locals1"]], "aliases": ["CIVB-DT1.us_locals1", "CIVC-DT.us_locals1", "CIVM-DT.us_locals1", "CIVO-DT.us_locals1", "CIVS-DT.us_locals1"]},
    "CJOH.ca": {"display": "CJOH-DT", "sources": [["US_LOCALS1", "CJOH-DT.us_locals1"]], "aliases": ["CJOH-DT.us_locals1"]},
    "CKAL.ca": {"display": "CKAL-DT1", "sources": [["US_LOCALS1", "CKAL-DT1.us_locals1"]], "aliases": ["CKAL-DT1.us_locals1"]},
    "CKCO.ca": {"display": "CKCO-DT", "sources": [["US_LOCALS1", "CKCO-DT.us_locals1"]], "aliases": ["CKCO-DT.us_locals1"]},
    "CKSH.ca": {"display": "CKSH-DT", "sources": [["US_LOCALS1", "CKSH-DT.us_locals1"]], "aliases": ["CKSH-DT.us_locals1"]},
    "CKWS.ca": {"display": "CKWS-DT", "sources": [["US_LOCALS1", "CKWS-DT.us_locals1"]], "aliases": ["CKWS-DT.us_locals1"]},
    "CMT.us": {"display": "CMT", "sources": [["US2", "CMT.HD.us2"]], "aliases": ["CMT.HD.us2"]},
    "CNBC.World.us": {"display": "CNBC World", "sources": [["US2", "CNBC.World.us2"]], "aliases": ["CNBC.World.us2"]},
    "CNBC.us": {"display": "CNBC", "sources": [["US2", "CNBC.HD.us2"]], "aliases": ["CNBC.HD.us2"]},
    "CNN.International.us": {"display": "CNN International", "sources": [["US2", "CNN.International.us2"]], "aliases": ["CNN.International.us2"]},
    "CNN.en.Espanol.us": {"display": "CNN en Español", "sources": [["US2", "CNN.En.Español.us2"]], "aliases": ["CNN.En.Español.us2"]},
    "CNN.us": {"display": "CNN", "sources": [["US2", "CNN.HD.us2"]], "aliases": ["CNN.HD.us2"]},
    "CTI.Zhong.Tian.Channel.us": {"display": "CTI Zhong Tian Channel", "sources": [["US2", "CTI.Zhong.Tian.Channel.us2"]], "aliases": ["CTI.Zhong.Tian.Channel.us2"]},
    "CW.Plus.us": {"display": "The CW Plus", "sources": [["US2", "CW.Plus.East.us2"]], "aliases": ["CW.Plus.East.us2"]},
    "Cars.TV.us": {"display": "Cars TV", "sources": [["US2", "Cars.TV.HD.us2"]], "aliases": ["Cars.TV.HD.us2"]},
    "Cartoon.Network.West.us": {"display": "Cartoon Network (West)", "sources": [["US2", "Cartoon.Network.(Pacific).us2"]], "aliases": ["Cartoon.Network.(Pacific).us2"]},
    "Cartoon.Network.us": {"display": "Cartoon Network", "sources": [["US2", "Cartoon.Network.HD.us2"]], "aliases": ["Cartoon.Network.HD.us2"]},
    "Catchy.Comedy.us": {"display": "Catchy Comedy", "sources": [["US2", "Catchy.Comedy.us2"]], "aliases": ["Catchy.Comedy.us2"]},
    "Centroamerica.TV.us": {"display": "Centroamérica TV", "sources": [["US2", "CentroAméricaTV.us2"]], "aliases": ["CentroAméricaTV.us2"]},
    "Charge.us": {"display": "Charge!", "sources": [["US2", "CHARGE!.us2"]], "aliases": ["CHARGE!.us2"]},
    "Charming.China.us": {"display": "Charming China", "sources": [["US2", "Charming.China.us2"]], "aliases": ["Charming.China.us2"]},
    "Chasing.Criminals.us": {"display": "Chasing Criminals", "sources": [["US2", "Chasing.Criminals.us2"]], "aliases": ["Chasing.Criminals.us2"]},
    "Cheddar.us": {"display": "Cheddar", "sources": [["US2", "Cheddar.us2"], ["PLEX1", "plex.tv.Cheddar.plex"]], "aliases": ["Cheddar.us2", "plex.tv.Cheddar.plex"]},
    "Chicago.Sports.Network.us": {"display": "Chicago Sports Network (CHSN)", "sources": [["US2", "CHSN.Chicago.Sports.Network.us2"]], "aliases": ["CHSN.Chicago.Sports.Network.us2"]},
    "China.Global.Television.Network.us": {"display": "China Global Television Network", "sources": [["US2", "China.Global.Television.Network.us2"]], "aliases": ["China.Global.Television.Network.us2"]},
    "Christian.Television.Network.us": {"display": "Christian Television Network", "sources": [["US2", "Christian.Television.Network.us2"], ["US_LOCALS1", "WTNB-CD.us_locals1"], ["US_LOCALS1", "KHLM-LD.us_locals1"], ["US_LOCALS1", "KFDR-DT.us_locals1"], ["US_LOCALS1", "WYKE-CA.us_locals1"], ["US_LOCALS1", "WLCF-LD.us_locals1"]], "aliases": ["Christian.Television.Network.us2", "KFDR-DT.us_locals1", "KHLM-LD.us_locals1", "WLCF-LD.us_locals1", "WTNB-CD.us_locals1", "WYKE-CA.us_locals1"]},
    "Cine.Estelar.us": {"display": "Cine Estelar", "sources": [["US2", "Cine.Estelar.us2"]], "aliases": ["Cine.Estelar.us2"]},
    "Cine.Latino.us": {"display": "Cinelatino", "sources": [["US2", "Cine.Latino.US.us2"]], "aliases": ["Cine.Latino.US.us2"]},
    "Cine.Mexicano.us": {"display": "Cine Mexicano", "sources": [["US2", "Cine.Mexicano.US.Feed.us2"]], "aliases": ["Cine.Mexicano.US.Feed.us2"]},
    "Cine.Nostalgia.us": {"display": "Cine Nostalgia", "sources": [["US2", "Cine.Nostalgia.us2"]], "aliases": ["Cine.Nostalgia.us2"]},
    "Cinema.Dinamita.us": {"display": "Cinema Dinamita", "sources": [["US2", "Cinema.Dinamita.us2"], ["US2", "Cinema.Dinamita.(HD.Feed).us2"]], "aliases": ["Cinema.Dinamita.(HD.Feed).us2", "Cinema.Dinamita.us2"]},
    "Cinema.One.us": {"display": "Cinema One", "sources": [["US2", "Cinema.One.us2"]], "aliases": ["Cinema.One.us2"]},
    "Cinemax.Action.us": {"display": "Cinemax Action", "sources": [["US2", "Cinemax.Action.us2"], ["US2", "ActionMAX.HD.us2"]], "aliases": ["ActionMAX.HD.us2", "Cinemax.Action.us2"]},
    "Cinemax.Classics.us": {"display": "Cinemax Classics", "sources": [["US2", "Cinemax.Classics.us2"], ["US2", "5.StarMAX.HD.East.us2"]], "aliases": ["5.StarMAX.HD.East.us2", "Cinemax.Classics.us2"]},
    "Cinemax.Hits.us": {"display": "Cinemax Hits", "sources": [["US2", "Cinemax.Hits.us2"]], "aliases": ["Cinemax.Hits.us2"]},
    "Cinemax.West.us": {"display": "Cinemax (West)", "sources": [["US2", "Cinemax.(Pacific).us2"], ["US2", "Cinemax.HD.(Pacific).us2"]], "aliases": ["Cinemax.(Pacific).us2", "Cinemax.HD.(Pacific).us2"]},
    "Cinemax.us": {"display": "Cinemax", "sources": [["US2", "Cinemax.HD.us2"], ["US2", "Cinemax.Spanish.HD.us2"]], "aliases": ["Cinemax.HD.us2", "Cinemax.Spanish.HD.us2"]},
    "Cinevault.Classics.us": {"display": "Cinevault Classics", "sources": [["US2", "Cinevault.Classics.us2"], ["PLEX1", "plex.tv.CINEVAULT:.Classics.plex"]], "aliases": ["Cinevault.Classics.us2", "plex.tv.CINEVAULT:.Classics.plex"]},
    "Circle.Country.us": {"display": "Circle Country", "sources": [["US2", "Circle.Country.us2"], ["PLEX1", "plex.tv.Circle.Country.plex"]], "aliases": ["Circle.Country.us2", "plex.tv.Circle.Country.plex"]},
    "Cleo.TV.us": {"display": "Cleo TV", "sources": [["US2", "Cleo.TV.HD.us2"]], "aliases": ["Cleo.TV.HD.us2"]},
    "Comedy.Central.West.us": {"display": "Comedy Central (West)", "sources": [["US2", "Comedy.Central.HD.(Pacific).us2"]], "aliases": ["Comedy.Central.HD.(Pacific).us2"]},
    "Comedy.Central.us": {"display": "Comedy Central", "sources": [["US2", "Comedy.Central.HD.us2"]], "aliases": ["Comedy.Central.HD.us2"]},
    "Comedy.TV.us": {"display": "Comedy.TV", "sources": [["US2", "Comedy.TV.HD.us2"]], "aliases": ["Comedy.TV.HD.us2"]},
    "Comet.West.us": {"display": "Comet (West)", "sources": [["US2", "Comet.(Pacific).us2"]], "aliases": ["Comet.(Pacific).us2"]},
    "Comet.us": {"display": "Comet", "sources": [["US2", "Comet.us2"], ["US_LOCALS1", "WOCH-CD.us_locals1"]], "aliases": ["Comet.us2", "WOCH-CD.us_locals1"]},
    "Compre.AQUI.los.productos.mejores.del.TV.us": {"display": "Compre AQUI los productos mejores del TV", "sources": [["US2", "Compre.AQUI.los.productos.mejores.del.TV.us2"]], "aliases": ["Compre.AQUI.los.productos.mejores.del.TV.us2"]},
    "Cooking.Channel.us": {"display": "Cooking Channel", "sources": [["US2", "Cooking.Channel.HD.us2"]], "aliases": ["Cooking.Channel.HD.us2"]},
    "Court.TV.us": {"display": "Court TV", "sources": [["US2", "Court.TV.us2"], ["US_LOCALS1", "KMMD-CD.us_locals1"], ["US_LOCALS1", "WURO-LD.us_locals1"], ["PLEX1", "plex.tv.Court.TV.plex"]], "aliases": ["Court.TV.us2", "KMMD-CD.us_locals1", "WURO-LD.us_locals1", "plex.tv.Court.TV.plex"]},
    "Cowboy.Channel.us": {"display": "The Cowboy Channel", "sources": [["US2", "The.Cowboy.Channel.us2"]], "aliases": ["The.Cowboy.Channel.us2"]},
    "Cozi.TV.us": {"display": "Cozi TV", "sources": [["US2", "COZI.TV.us2"], ["US_LOCALS1", "WPCP-CD.us_locals1"], ["US_LOCALS1", "WKPT-DT.us_locals1"], ["US_LOCALS1", "KYMU-LD.us_locals1"], ["US_LOCALS1", "WEMW-CD.us_locals1"], ["US_LOCALS1", "WIYC-DT.us_locals1"], ["US_LOCALS1", "WVXF-DT.us_locals1"], ["US_LOCALS1", "WZTS-LD.us_locals1"], ["US_LOCALS1", "K44JV-D.us_locals1"], ["US_LOCALS1", "WSJP-LD.us_locals1"], ["US_LOCALS1", "KRTN-LD.us_locals1"], ["US_LOCALS1", "WJPW-CD.us_locals1"], ["US_LOCALS1", "KTEL-DT.us_locals1"], ["US_LOCALS1", "KAGW-CD.us_locals1"], ["US_LOCALS1", "K33KM-D.us_locals1"], ["US_LOCALS1", "WCBZ-CD.us_locals1"], ["US_LOCALS1", "KFFS-CD.us_locals1"], ["US_LOCALS1", "KDDC-LD.us_locals1"], ["US_LOCALS1", "KDGL-LD.us_locals1"], ["US_LOCALS1", "WTZP-LD.us_locals1"], ["US_LOCALS1", "KQRY-LD.us_locals1"], ["US_LOCALS1", "KFKZ-LD.us_locals1"], ["US_LOCALS1", "WUSV-LD.us_locals1"], ["US_LOCALS1", "K39KO-D.us_locals1"], ["US_LOCALS1", "WKPT-CD.us_locals1"], ["US_LOCALS1", "WOPI-CD.us_locals1"]], "aliases": ["COZI.TV.us2", "K33KM-D.us_locals1", "K39KO-D.us_locals1", "K44JV-D.us_locals1", "KAGW-CD.us_locals1", "KDDC-LD.us_locals1", "KDGL-LD.us_locals1", "KFFS-CD.us_locals1", "KFKZ-LD.us_locals1", "KQRY-LD.us_locals1", "KRTN-LD.us_locals1", "KTEL-DT.us_locals1", "KYMU-LD.us_locals1", "WCBZ-CD.us_locals1", "WEMW-CD.us_locals1", "WIYC-DT.us_locals1", "WJPW-CD.us_locals1", "WKPT-CD.us_locals1", "WKPT-DT.us_locals1", "WOPI-CD.us_locals1", "WPCP-CD.us_locals1", "WSJP-LD.us_locals1", "WTZP-LD.us_locals1", "WUSV-LD.us_locals1", "WVXF-DT.us_locals1", "WZTS-LD.us_locals1"]},
    "Create.us": {"display": "Create", "sources": [["US2", "Create.us2"]], "aliases": ["Create.us2"]},
    "Crime.and.Investigation.Network.us": {"display": "Crime and Investigation Network", "sources": [["US2", "Crime.and.Investigation.Network.HD.us2"]], "aliases": ["Crime.and.Investigation.Network.HD.us2"]},
    "Curiosity.Channel.us": {"display": "Curiosity Channel", "sources": [["US2", "Curiosity.Channel.HD.us2"]], "aliases": ["Curiosity.Channel.HD.us2"]},
    "Curiosity.Now.us": {"display": "Curiosity NOW", "sources": [["US2", "Curiosity.NOW.us2"], ["PLEX1", "plex.tv.Curiosity.NOW.plex"]], "aliases": ["Curiosity.NOW.us2", "plex.tv.Curiosity.NOW.plex"]},
    "CuriosityStream.us": {"display": "CuriosityStream", "sources": [["US2", "CuriosityStream.us2"]], "aliases": ["CuriosityStream.us2"]},
    "DIRECTV.Sports.MixHD.us": {"display": "DIRECTV Sports MixHD", "sources": [["US2", "DIRECTV.Sports.MixHD.us2"]], "aliases": ["DIRECTV.Sports.MixHD.us2"]},
    "DOG.TV.us": {"display": "DOG TV", "sources": [["US2", "DOG.TV.us2"]], "aliases": ["DOG.TV.us2"]},
    "DTV.ARANG.us": {"display": "DTV ARANG", "sources": [["US2", "DTV.ARANG.us2"]], "aliases": ["DTV.ARANG.us2"]},
    "DZMM.Radyo.Patrol.us": {"display": "DZMM Radyo Patrol", "sources": [["US2", "DZMM.Radyo.Patrol.us2"]], "aliases": ["DZMM.Radyo.Patrol.us2"]},
    "Dabl.West.us": {"display": "Dabl (West)", "sources": [["US2", "Dabl.Network.LLC.Pacific.us2"], ["US2", "Dabl.us2"]], "aliases": ["Dabl.Network.LLC.Pacific.us2", "Dabl.us2"]},
    "Dabl.us": {"display": "Dabl", "sources": [["US2", "Dabl.Network.LLC.us2"], ["US_LOCALS1", "KSBB-CD.us_locals1"], ["US_LOCALS1", "WWTD-LD.us_locals1"], ["US_LOCALS1", "WUDJ-LD.us_locals1"]], "aliases": ["Dabl.Network.LLC.us2", "KSBB-CD.us_locals1", "WUDJ-LD.us_locals1", "WWTD-LD.us_locals1"]},
    "Danbi.Christian.TV.us": {"display": "Danbi Christian TV", "sources": [["US2", "Danbi.Christian.TV.us2"]], "aliases": ["Danbi.Christian.TV.us2"]},
    "DangerTV.us": {"display": "DangerTV", "sources": [["US2", "DangerTV.us2"]], "aliases": ["DangerTV.us2"]},
    "Daystar.Espanol.us": {"display": "Daystar Español", "sources": [["US2", "Daystar.Español.us2"], ["US_LOCALS1", "WVEO-DT.us_locals1"], ["US_LOCALS1", "KIFR-DT.us_locals1"], ["US_LOCALS1", "WTCV-DT.us_locals1"], ["US_LOCALS1", "KRZG-CD.us_locals1"]], "aliases": ["Daystar.Español.us2", "KIFR-DT.us_locals1", "KRZG-CD.us_locals1", "WTCV-DT.us_locals1", "WVEO-DT.us_locals1"]},
    "Daystar.us": {"display": "Daystar", "sources": [["US2", "Daystar.Television.Network.HD.[CHARTER].us2"], ["US_LOCALS1", "KQUP-DT.us_locals1"], ["US_LOCALS1", "KADO-CD.us_locals1"], ["US_LOCALS1", "WDPM-DT.us_locals1"], ["US_LOCALS1", "KSUD-LD.us_locals1"], ["US_LOCALS1", "WVAD-LD.us_locals1"], ["US_LOCALS1", "KCDN-LD.us_locals1"], ["US_LOCALS1", "KZCZ-LD.us_locals1"], ["US_LOCALS1", "WCLL-CD.us_locals1"], ["US_LOCALS1", "WDTO-LD.us_locals1"], ["US_LOCALS1", "WDMW-LD.us_locals1"], ["US_LOCALS1", "WHNH-CD.us_locals1"], ["US_LOCALS1", "WGGD-LD.us_locals1"], ["US_LOCALS1", "WDNM-LD.us_locals1"], ["US_LOCALS1", "WYDN-DT.us_locals1"], ["US_LOCALS1", "KDHU-LD.us_locals1"], ["US_LOCALS1", "KPXG-LD.us_locals1"], ["US_LOCALS1", "WXNY-LD.us_locals1"], ["US_LOCALS1", "KPTD-LD.us_locals1"], ["US_LOCALS1", "WPDN-LD.us_locals1"], ["US_LOCALS1", "KLVD-LD.us_locals1"], ["US_LOCALS1", "WDWA-LD.us_locals1"], ["US_LOCALS1", "WDTA-LD.us_locals1"], ["US_LOCALS1", "KADT-LD.us_locals1"], ["US_LOCALS1", "WNYI-DT.us_locals1"], ["US_LOCALS1", "WDCI-LD.us_locals1"], ["US_LOCALS1", "WDYC-LD.us_locals1"], ["US_LOCALS1", "WSQY-LD.us_locals1"], ["US_LOCALS1", "KTZT-CD.us_locals1"], ["US_LOCALS1", "WLLB-LD.us_locals1"], ["US_LOCALS1", "WRTN-LD.us_locals1"], ["US_LOCALS1", "WELL-LD.us_locals1"], ["US_LOCALS1", "WBUN-LD.us_locals1"], ["US_LOCALS1", "KPXH-LD.us_locals1"], ["US_LOCALS1", "WKDC-LD.us_locals1"], ["US_LOCALS1", "WDTB-LD.us_locals1"], ["US_LOCALS1", "WUHQ-LD.us_locals1"], ["US_LOCALS1", "W48DW-D.us_locals1"], ["US_LOCALS1", "WUDT-LD.us_locals1"], ["US_LOCALS1", "KRMT-DT.us_locals1"], ["US_LOCALS1", "KNLD-LD.us_locals1"], ["US_LOCALS1", "WDTT-LD.us_locals1"], ["US_LOCALS1", "WTSF-DT.us_locals1"], ["US_LOCALS1", "KDNF-LD.us_locals1"], ["US_LOCALS1", "WBIF-DT.us_locals1"], ["US_LOCALS1", "WPXU-LD.us_locals1"], ["US_LOCALS1", "WBEH-CD.us_locals1"], ["US_LOCALS1", "WDTI-DT.us_locals1"], ["US_LOCALS1", "KWBM-DT.us_locals1"], ["US_LOCALS1", "WEID-LD.us_locals1"], ["US_LOCALS1", "WDRN-LD.us_locals1"], ["US_LOCALS1", "KUTF-DT.us_locals1"], ["US_LOCALS1", "KDTN-DT.us_locals1"], ["US_LOCALS1", "WLWD-LD.us_locals1"], ["US_LOCALS1", "WRID-LD.us_locals1"], ["US_LOCALS1", "WDYL-LD.us_locals1"], ["US_LOCALS1", "WDTJ-LD.us_locals1"], ["US_LOCALS1", "KOCM-DT.us_locals1"], ["US_LOCALS1", "KWBN-DT.us_locals1"], ["US_LOCALS1", "KACA-LD.us_locals1"], ["US_LOCALS1", "WPXS-DT.us_locals1"], ["US_LOCALS1", "WMWD-LD.us_locals1"], ["US_LOCALS1", "KKAP-DT.us_locals1"], ["US_LOCALS1", "WWIW-LD.us_locals1"], ["US_LOCALS1", "WDMI-LD.us_locals1"], ["US_LOCALS1", "WDMA-CD.us_locals1"], ["US_LOCALS1", "KNET-CD.us_locals1"], ["US_LOCALS1", "WSVT-LD.us_locals1"], ["US_LOCALS1", "KUMO-LD.us_locals1"], ["US_LOCALS1", "WDDN-LD.us_locals1"], ["US_LOCALS1", "WCDN-LD.us_locals1"], ["US_LOCALS1", "KQVE-LD.us_locals1"], ["US_LOCALS1", "KWKD-LD.us_locals1"], ["US_LOCALS1", "WUJF-LD.us_locals1"], ["US_LOCALS1", "WPXB-LD.us_locals1"], ["US_LOCALS1", "WHVD-LD.us_locals1"], ["US_LOCALS1", "WDMC-LD.us_locals1"], ["US_LOCALS1", "KWDK-DT.us_locals1"]], "aliases": ["Daystar.Television.Network.HD.[CHARTER].us2", "KACA-LD.us_locals1", "KADO-CD.us_locals1", "KADT-LD.us_locals1", "KCDN-LD.us_locals1", "KDHU-LD.us_locals1", "KDNF-LD.us_locals1", "KDTN-DT.us_locals1", "KKAP-DT.us_locals1", "KLVD-LD.us_locals1", "KNET-CD.us_locals1", "KNLD-LD.us_locals1", "KOCM-DT.us_locals1", "KPTD-LD.us_locals1", "KPXG-LD.us_locals1", "KPXH-LD.us_locals1", "KQUP-DT.us_locals1", "KQVE-LD.us_locals1", "KRMT-DT.us_locals1", "KSUD-LD.us_locals1", "KTZT-CD.us_locals1", "KUMO-LD.us_locals1", "KUTF-DT.us_locals1", "KWBM-DT.us_locals1", "KWBN-DT.us_locals1", "KWDK-DT.us_locals1", "KWKD-LD.us_locals1", "KZCZ-LD.us_locals1", "W48DW-D.us_locals1", "WBEH-CD.us_locals1", "WBIF-DT.us_locals1", "WBUN-LD.us_locals1", "WCDN-LD.us_locals1", "WCLL-CD.us_locals1", "WDCI-LD.us_locals1", "WDDN-LD.us_locals1", "WDMA-CD.us_locals1", "WDMC-LD.us_locals1", "WDMI-LD.us_locals1", "WDMW-LD.us_locals1", "WDNM-LD.us_locals1", "WDPM-DT.us_locals1", "WDRN-LD.us_locals1", "WDTA-LD.us_locals1", "WDTB-LD.us_locals1", "WDTI-DT.us_locals1", "WDTJ-LD.us_locals1", "WDTO-LD.us_locals1", "WDTT-LD.us_locals1", "WDWA-LD.us_locals1", "WDYC-LD.us_locals1", "WDYL-LD.us_locals1", "WEID-LD.us_locals1", "WELL-LD.us_locals1", "WGGD-LD.us_locals1", "WHNH-CD.us_locals1", "WHVD-LD.us_locals1", "WKDC-LD.us_locals1", "WLLB-LD.us_locals1", "WLWD-LD.us_locals1", "WMWD-LD.us_locals1", "WNYI-DT.us_locals1", "WPDN-LD.us_locals1", "WPXB-LD.us_locals1", "WPXS-DT.us_locals1", "WPXU-LD.us_locals1", "WRID-LD.us_locals1", "WRTN-LD.us_locals1", "WSQY-LD.us_locals1", "WSVT-LD.us_locals1", "WTSF-DT.us_locals1", "WUDT-LD.us_locals1", "WUHQ-LD.us_locals1", "WUJF-LD.us_locals1", "WVAD-LD.us_locals1", "WWIW-LD.us_locals1", "WXNY-LD.us_locals1", "WYDN-DT.us_locals1"]},
    "De.Pelicula.Clasico.us": {"display": "De Película Clásico", "sources": [["US2", "De.Pelicula.Clasico.us2"]], "aliases": ["De.Pelicula.Clasico.us2"]},
    "De.Pelicula.us": {"display": "De Película", "sources": [["US2", "De.Pelicula.us2"]], "aliases": ["De.Pelicula.us2"]},
    "Defy.TV.us": {"display": "Defy TV", "sources": [["US2", "Defy.TV.us2"]], "aliases": ["Defy.TV.us2"]},
    "Destination.America.us": {"display": "Destination America", "sources": [["US2", "Destination.America.HD.us2"]], "aliases": ["Destination.America.HD.us2"]},
    "DirecTV.Celebrity.Shopping.Network.us": {"display": "DirecTV Celebrity Shopping Network", "sources": [["US2", "DirecTV.Celebrity.Shopping.Network.us2"]], "aliases": ["DirecTV.Celebrity.Shopping.Network.us2"]},
    "DirecTV.GO4IT.us": {"display": "DirecTV GO4IT", "sources": [["US2", "DirecTV.GO4IT.us2"]], "aliases": ["DirecTV.GO4IT.us2"]},
    "DirecTV.Playboy.us": {"display": "DirecTV Playboy", "sources": [["US2", "DirecTV.Playboy.us2"]], "aliases": ["DirecTV.Playboy.us2"]},
    "DirecTV.Sports.Mix.us": {"display": "DirecTV Sports Mix", "sources": [["US2", "DirecTV.Sports.Mix.us2"]], "aliases": ["DirecTV.Sports.Mix.us2"]},
    "DirecTV.VALU.us": {"display": "DirecTV VALU", "sources": [["US2", "DirecTV.VALU.us2"]], "aliases": ["DirecTV.VALU.us2"]},
    "Discovery.Channel.us": {"display": "Discovery Channel", "sources": [["US2", "Discovery.Channel.HD.us2"]], "aliases": ["Discovery.Channel.HD.us2"]},
    "Discovery.Familia.us": {"display": "Discovery Familia", "sources": [["US2", "Discovery.Familia.En.Español.us2"]], "aliases": ["Discovery.Familia.En.Español.us2"]},
    "Discovery.Family.us": {"display": "Discovery Family", "sources": [["US2", "Discovery.Family.Channel.HD.us2"]], "aliases": ["Discovery.Family.Channel.HD.us2"]},
    "Discovery.Life.us": {"display": "Discovery Life", "sources": [["US2", "Discovery.Life.Channel.us2"]], "aliases": ["Discovery.Life.Channel.us2"]},
    "Discovery.Turbo.TV.us": {"display": "Discovery Turbo TV", "sources": [["PLEX1", "plex.tv.Discovery.Turbo.TV.plex"], ["US2", "Discovery.Turbo.TV.us2"]], "aliases": ["Discovery.Turbo.TV.us2", "plex.tv.Discovery.Turbo.TV.plex"]},
    "Discovery.West.us": {"display": "Discovery Channel (West)", "sources": [["US2", "The.Discovery.Channel.HD.(Pacific).us2"]], "aliases": ["The.Discovery.Channel.HD.(Pacific).us2"]},
    "Discovery.en.Espanol.us": {"display": "Discovery en Español", "sources": [["US2", "Discovery.en.Español.us2"]], "aliases": ["Discovery.en.Español.us2"]},
    "Disney.Channel.West.us": {"display": "Disney Channel (West)", "sources": [["US2", "Disney.Channel.(Pacific).us2"]], "aliases": ["Disney.Channel.(Pacific).us2"]},
    "Disney.Channel.us": {"display": "Disney Channel", "sources": [["US2", "Disney.Channel.HD.us2"]], "aliases": ["Disney.Channel.HD.us2"]},
    "Disney.Junior.West.us": {"display": "Disney Junior (West)", "sources": [["US2", "Disney.Junior.HD.(Pacific).us2"]], "aliases": ["Disney.Junior.HD.(Pacific).us2"]},
    "Disney.Junior.us": {"display": "Disney Junior", "sources": [["US2", "Disney.Junior.HD.us2"]], "aliases": ["Disney.Junior.HD.us2"]},
    "Disney.XD.West.us": {"display": "Disney XD (West)", "sources": [["US2", "Disney.XD.HD.(Pacific).us2"]], "aliases": ["Disney.XD.HD.(Pacific).us2"]},
    "Disney.XD.us": {"display": "Disney XD", "sources": [["US2", "Disney.XD.HD.us2"]], "aliases": ["Disney.XD.HD.us2"]},
    "DraftKings.Network.us": {"display": "DraftKings Network", "sources": [["US2", "DraftKings.Network.us2"]], "aliases": ["DraftKings.Network.us2"]},
    "Duck.TV.us": {"display": "DUCKTV", "sources": [["US2", "DUCKTV.us2"]], "aliases": ["DUCKTV.us2"]},
    "E.us": {"display": "E!", "sources": [["US2", "E!.Entertainment.Television.HD.us2"]], "aliases": ["E!.Entertainment.Television.HD.us2"]},
    "EBS.America.us": {"display": "EBS America", "sources": [["US2", "EBS.America.us2"]], "aliases": ["EBS.America.us2"]},
    "ESPN.Deportes.us": {"display": "ESPN Deportes", "sources": [["US2", "ESPN.Deportes.HD.us2"]], "aliases": ["ESPN.Deportes.HD.us2"]},
    "ESPN.us": {"display": "ESPN", "sources": [["US2", "ESPN.HD.us2"]], "aliases": ["ESPN.HD.us2"]},
    "ESPN2.Alternate.us": {"display": "ESPN2 Alternate", "sources": [["US2", "ESPN2.(Alternate).us2"]], "aliases": ["ESPN2.(Alternate).us2"]},
    "ESPN2.us": {"display": "ESPN2", "sources": [["US2", "ESPN2.HD.us2"]], "aliases": ["ESPN2.HD.us2"]},
    "ESPN8.The.Ocho.us": {"display": "ESPN8 The Ocho", "sources": [["US2", "ESPN8.The.Ocho.us2"]], "aliases": ["ESPN8.The.Ocho.us2"]},
    "ESPNU.us": {"display": "ESPNU", "sources": [["US2", "ESPNU.HD.us2"]], "aliases": ["ESPNU.HD.us2"]},
    "ESPNews.us": {"display": "ESPNEWS", "sources": [["US2", "ESPNEWS.HD.us2"]], "aliases": ["ESPNEWS.HD.us2"]},
    "ETBN.Enlace.USA.us": {"display": "ETBN Enlace USA", "sources": [["US2", "ETBN.Enlace.USA.us2"]], "aliases": ["ETBN.Enlace.USA.us2"]},
    "EWTN.Espanol.us": {"display": "EWTN Español", "sources": [["US2", "EWTN.Español.us2"]], "aliases": ["EWTN.Español.us2"]},
    "EWTN.us": {"display": "EWTN", "sources": [["US2", "Eternal.Word.Television.Network.us2"], ["US2", "EWTN.-.Eternal.Word.Television.Network.HD.us2"], ["US_LOCALS1", "K16HY-D.us_locals1"], ["US_LOCALS1", "KMLN-LD.us_locals1"], ["US_LOCALS1", "KDEO-LD.us_locals1"]], "aliases": ["EWTN.-.Eternal.Word.Television.Network.HD.us2", "Eternal.Word.Television.Network.us2", "K16HY-D.us_locals1", "KDEO-LD.us_locals1", "KMLN-LD.us_locals1"]},
    "EarthX.us": {"display": "EarthX", "sources": [["US2", "EarthX.us2"]], "aliases": ["EarthX.us2"]},
    "Ecuavisa.International.us": {"display": "Ecuavisa International", "sources": [["US2", "Ecuavisa.International.us2"]], "aliases": ["Ecuavisa.International.us2"]},
    "El.Rey.Network.us": {"display": "El Rey Network", "sources": [["US2", "El.Rey.Network.us2"]], "aliases": ["El.Rey.Network.us2"]},
    "El.Sembrador.us": {"display": "El Sembrador", "sources": [["US2", "El.Sembrador.us2"]], "aliases": ["El.Sembrador.us2"]},
    "Estrella.News.us": {"display": "Estrella News", "sources": [["US2", "ESTRELLA.NEWS.us2"], ["PLEX1", "plex.tv.Estrella.News.plex"], ["US_LOCALS1", "KSDX-LD.us_locals1"]], "aliases": ["ESTRELLA.NEWS.us2", "KSDX-LD.us_locals1", "plex.tv.Estrella.News.plex"]},
    "EstrellaTV.us": {"display": "Estrella TV", "sources": [["US2", "Estrella.TV.us2"], ["US_LOCALS1", "KTXD-DT.us_locals1"], ["US_LOCALS1", "WAZS-LD.us_locals1"], ["US_LOCALS1", "WGBP-DT.us_locals1"], ["US_LOCALS1", "KCBB-LD.us_locals1"], ["US_LOCALS1", "KYVV-DT.us_locals1"], ["US_LOCALS1", "WDYB-CD.us_locals1"], ["US_LOCALS1", "KOCY-LD.us_locals1"], ["US_LOCALS1", "KTAS-DT.us_locals1"], ["US_LOCALS1", "KPBI-CD.us_locals1"], ["US_LOCALS1", "KFDF-CD.us_locals1"], ["US_LOCALS1", "WESV-LD.us_locals1"], ["US_LOCALS1", "WTBS-LD.us_locals1"], ["PLEX1", "plex.tv.Estrella.TV.plex"]], "aliases": ["Estrella.TV.us2", "KCBB-LD.us_locals1", "KFDF-CD.us_locals1", "KOCY-LD.us_locals1", "KPBI-CD.us_locals1", "KTAS-DT.us_locals1", "KTXD-DT.us_locals1", "KYVV-DT.us_locals1", "WAZS-LD.us_locals1", "WDYB-CD.us_locals1", "WESV-LD.us_locals1", "WGBP-DT.us_locals1", "WTBS-LD.us_locals1", "plex.tv.Estrella.TV.plex"]},
    "FM.us": {"display": "FM", "sources": [["US2", "FM.HD.us2"]], "aliases": ["FM.HD.us2"]},
    "FNX.First.Nations.Experience.us": {"display": "FNX First Nations Experience", "sources": [["US2", "FNX.First.Nations.Experience.us2"], ["US_LOCALS1", "KGRQ-LD.us_locals1"], ["US_LOCALS1", "WMBQ-CD.us_locals1"], ["US_LOCALS1", "WNDT-CD.us_locals1"]], "aliases": ["FNX.First.Nations.Experience.us2", "KGRQ-LD.us_locals1", "WMBQ-CD.us_locals1", "WNDT-CD.us_locals1"]},
    "FOROtv.us": {"display": "Foro TV", "sources": [["US_LOCALS1", "Foro.TV.us_locals1"]], "aliases": ["Foro.TV.us_locals1"]},
    "FOX.SOUL.us": {"display": "FOX SOUL", "sources": [["US2", "FOX.SOUL.us2"]], "aliases": ["FOX.SOUL.us2"]},
    "FS1.us": {"display": "FS1", "sources": [["US2", "FS1.HD.us2"], ["US2", "FS1.Fox.Sports.1.HD.us2"]], "aliases": ["FS1.Fox.Sports.1.HD.us2", "FS1.HD.us2"]},
    "FS2.us": {"display": "FS2", "sources": [["US2", "FS2.HD.us2"], ["US2", "FS2.Fox.Sports.2.HD.us2"]], "aliases": ["FS2.Fox.Sports.2.HD.us2", "FS2.HD.us2"]},
    "FX.Movie.Channel.us": {"display": "FX Movie Channel", "sources": [["US2", "FX.Movie.Channel.HD.us2"]], "aliases": ["FX.Movie.Channel.HD.us2"]},
    "FX.West.us": {"display": "FX (West)", "sources": [["US2", "FX.HD.(Pacific).us2"]], "aliases": ["FX.HD.(Pacific).us2"]},
    "FX.us": {"display": "FX", "sources": [["US2", "FX.HD.us2"]], "aliases": ["FX.HD.us2"]},
    "FXX.West.us": {"display": "FXX (West)", "sources": [["US2", "FXX.HD.(Pacific).us2"]], "aliases": ["FXX.HD.(Pacific).us2"]},
    "FXX.us": {"display": "FXX", "sources": [["US2", "FXX.HD.us2"]], "aliases": ["FXX.HD.us2"]},
    "FYI.us": {"display": "FYI", "sources": [["US2", "FYI.Channel.HD.us2"]], "aliases": ["FYI.Channel.HD.us2"]},
    "Family.Entertainment.Television.us": {"display": "Family Entertainment Television", "sources": [["US2", "Family.Entertainment.Television.us2"]], "aliases": ["Family.Entertainment.Television.us2"]},
    "Family.Movie.Classics.us": {"display": "Family Movie Classics", "sources": [["US2", "Family.Movie.Classics.us2"]], "aliases": ["Family.Movie.Classics.us2"]},
    "FanDuel.Racing.us": {"display": "Fanduel Racing", "sources": [["FANDUEL1", "Fanduel.Racing.us"]], "aliases": ["Fanduel.Racing.us"]},
    "FanDuel.Sports.Indiana.us": {"display": "FanDuel Sports Indiana", "sources": [["FANDUEL1", "FanDuel.Sports.Indiana.us"]], "aliases": []},
    "FanDuel.Sports.Midwest.Kansas.City.us": {"display": "FanDuel Sports Midwest - Kansas City", "sources": [["FANDUEL1", "FanDuel.Sports.Midwest.-.Kansas.City.us"]], "aliases": ["FanDuel.Sports.Midwest.-.Kansas.City.us"]},
    "FanDuel.Sports.Midwest.Kansas.State.us": {"display": "FanDuel Sports Midwest - Kansas State", "sources": [["FANDUEL1", "FanDuel.Sports.Midwest.-.Kansas.State.us"]], "aliases": ["FanDuel.Sports.Midwest.-.Kansas.State.us"]},
    "FanDuel.Sports.Network.Detroit.Extra.us": {"display": "FanDuel Sports Network Detroit Extra", "sources": [["FANDUEL1", "FanDuel.Sports.Network.Detroit.Extra.us"]], "aliases": []},
    "FanDuel.Sports.Network.Detroit.us": {"display": "FanDuel Sports Network Detroit", "sources": [["FANDUEL1", "FanDuel.Sports.Network.Detroit.HD.us"]], "aliases": ["FanDuel.Sports.Network.Detroit.HD.us"]},
    "FanDuel.Sports.Network.Florida.2.us": {"display": "FanDuel Sports Network Florida 2", "sources": [["FANDUEL1", "FanDuel.Sports.Network.Florida.2.us"]], "aliases": []},
    "FanDuel.Sports.Network.Florida.North.Florida.us": {"display": "FanDuel Sports Network Florida - North Florida", "sources": [["FANDUEL1", "FanDuel.Sports.Network.Florida.-.North.Florida.HD.us"], ["FANDUEL1", "FanDuel.Sports.Network.Florida.-.North.Florida.us"]], "aliases": ["FanDuel.Sports.Network.Florida.-.North.Florida.HD.us", "FanDuel.Sports.Network.Florida.-.North.Florida.us"]},
    "FanDuel.Sports.Network.Florida.us": {"display": "FanDuel Sports Network Florida", "sources": [["FANDUEL1", "FanDuel.Sports.Network.Florida.us"]], "aliases": []},
    "FanDuel.Sports.Network.Midwest.St.Louis.us": {"display": "FanDuel Sports Network Midwest St. Louis", "sources": [["FANDUEL1", "FanDuel.Sports.Network.Midwest.St..Louis.us"]], "aliases": ["FanDuel.Sports.Network.Midwest.St..Louis.us"]},
    "FanDuel.Sports.Network.North.us": {"display": "FanDuel Sports Network North", "sources": [["FANDUEL1", "FanDuel.Sports.Network.North.us"]], "aliases": []},
    "FanDuel.Sports.Network.Ohio.Cincinnati.us": {"display": "FanDuel Sports Network Ohio - Cincinnati", "sources": [["FANDUEL1", "FanDuel.Sports.Network.Ohio.-.Cincinnati.us"], ["FANDUEL1", "FanDuel.Sports.Ohio.-.Cincinnati.HD.us"]], "aliases": ["FanDuel.Sports.Network.Ohio.-.Cincinnati.us", "FanDuel.Sports.Ohio.-.Cincinnati.HD.us"]},
    "FanDuel.Sports.Network.Ohio.Cleveland.us": {"display": "FanDuel Sports Network Ohio - Cleveland", "sources": [["FANDUEL1", "FanDuel.Sports.Network.Ohio.-.Cleveland.us"], ["FANDUEL1", "FanDuel.Sports.Ohio.-.Cleveland.HD.us"]], "aliases": ["FanDuel.Sports.Network.Ohio.-.Cleveland.us", "FanDuel.Sports.Ohio.-.Cleveland.HD.us"]},
    "FanDuel.Sports.Network.Oklahoma.us": {"display": "FanDuel Sports Network Oklahoma", "sources": [["FANDUEL1", "FanDuel.Sports.Network.Oklahoma.us"]], "aliases": []},
    "FanDuel.Sports.Network.San.Diego.us": {"display": "FanDuel Sports Network San Diego", "sources": [["FANDUEL1", "FanDuel.Sports.Network.San.Diego.us"]], "aliases": []},
    "FanDuel.Sports.Network.SoCal.us": {"display": "FanDuel Sports Network SoCal", "sources": [["FANDUEL1", "FanDuel.Sports.Network.SoCal.us"]], "aliases": []},
    "FanDuel.Sports.Network.South.Carolinas.us": {"display": "FanDuel Sports Network South- Carolinas", "sources": [["FANDUEL1", "FanDuel.Sports.Network.South-.Carolinas.us"]], "aliases": ["FanDuel.Sports.Network.South-.Carolinas.us"]},
    "FanDuel.Sports.Network.South.Tennessee.USA.us": {"display": "FanDuel Sports Network South- Tennessee (USA)", "sources": [["FANDUEL1", "FanDuel.Sports.Network.South-.Tennessee.(USA).us"]], "aliases": ["FanDuel.Sports.Network.South-.Tennessee.(USA).us"]},
    "FanDuel.Sports.Network.South.us": {"display": "FanDuel Sports Network South", "sources": [["FANDUEL1", "FanDuel.Sports.Network.South.us"]], "aliases": []},
    "FanDuel.Sports.Network.Southeast.Tennessee.us": {"display": "FanDuel Sports Network Southeast - Tennessee", "sources": [["FANDUEL1", "FanDuel.Sports.Network.Southeast.-.Tennessee.us"]], "aliases": ["FanDuel.Sports.Network.Southeast.-.Tennessee.us"]},
    "FanDuel.Sports.Network.Southeast.us": {"display": "FanDuel Sports Network Southeast", "sources": [["FANDUEL1", "FanDuel.Sports.Network.Southeast.us"]], "aliases": []},
    "FanDuel.Sports.Network.Southwest.OK2.us": {"display": "FanDuel Sports Network Southwest- OK2", "sources": [["FANDUEL1", "FanDuel.Sports.Network.Southwest-.OK2.us"], ["FANDUEL1", "FanDuel.Sports.Network.Southwest.HD.OK2.HD.us"]], "aliases": ["FanDuel.Sports.Network.Southwest-.OK2.us", "FanDuel.Sports.Network.Southwest.HD.OK2.HD.us"]},
    "FanDuel.Sports.Network.Southwest.San.Antonio.us": {"display": "FanDuel Sports Network Southwest - San Antonio", "sources": [["FANDUEL1", "FanDuel.Sports.Network.Southwest.-.San.Antonio.us"]], "aliases": ["FanDuel.Sports.Network.Southwest.-.San.Antonio.us"]},
    "FanDuel.Sports.Network.Southwest.us": {"display": "FanDuel Sports Network Southwest", "sources": [["FANDUEL1", "FanDuel.Sports.Network.Southwest.us"]], "aliases": []},
    "FanDuel.Sports.Network.West.us": {"display": "FanDuel Sports Network West", "sources": [["FANDUEL1", "FanDuel.Sports.Network.West.us"]], "aliases": []},
    "FanDuel.Sports.Network.Wisconsin.us": {"display": "FanDuel Sports Network Wisconsin", "sources": [["FANDUEL1", "FanDuel.Sports.Network.Wisconsin.us"]], "aliases": []},
    "FanDuel.Sports.Network.us": {"display": "FanDuel Sports Network", "sources": [["FANDUEL1", "FanDuel.Sports.Network.us"]], "aliases": []},
    "FanDuel.Sports.New.Orleans.us": {"display": "FanDuel Sports New Orleans", "sources": [["FANDUEL1", "FanDuel.Sports.New.Orleans.us"]], "aliases": []},
    "FanDuel.Sports.Southeast.Georgia.us": {"display": "FanDuel Sports Southeast - Georgia", "sources": [["FANDUEL1", "FanDuel.Sports.Southeast.-.Georgia.us"]], "aliases": ["FanDuel.Sports.Southeast.-.Georgia.us"]},
    "FanDuel.Sports.Southeast.North.Carolina.us": {"display": "FanDuel Sports Southeast - North Carolina", "sources": [["FANDUEL1", "FanDuel.Sports.Southeast.-.North.Carolina.us"]], "aliases": ["FanDuel.Sports.Southeast.-.North.Carolina.us"]},
    "FanDuel.Sports.Southeast.South.Carolina.us": {"display": "FanDuel Sports Southeast - South Carolina", "sources": [["FANDUEL1", "FanDuel.Sports.Southeast.-.South.Carolina.us"]], "aliases": ["FanDuel.Sports.Southeast.-.South.Carolina.us"]},
    "FanDuel.Sports.Southeast.Tennessee.Nashville.us": {"display": "FanDuel Sports Southeast - Tennessee Nashville", "sources": [["FANDUEL1", "FanDuel.Sports.Southeast.-.Tennessee.Nashville.us"]], "aliases": ["FanDuel.Sports.Southeast.-.Tennessee.Nashville.us"]},
    "FanDuel.Sports.Southwest.Houston.us": {"display": "FanDuel Sports Southwest - Houston", "sources": [["FANDUEL1", "FanDuel.Sports.Southwest.-.Houston.us"]], "aliases": ["FanDuel.Sports.Southwest.-.Houston.us"]},
    "FanDuel.Sports.Sun.Alt.3.us": {"display": "Fanduel Sports Sun Alt 3", "sources": [["FANDUEL1", "Fanduel.Sports.Sun.Alt.3.us"]], "aliases": ["Fanduel.Sports.Sun.Alt.3.us"]},
    "FanDuel.Sports.Sun.us": {"display": "Fanduel Sports Sun", "sources": [["FANDUEL1", "Fanduel.Sports.Sun.us"], ["FANDUEL1", "Fanduel.Sports.Sun.HD.us"]], "aliases": ["Fanduel.Sports.Sun.HD.us", "Fanduel.Sports.Sun.us"]},
    "FanDuel.Sports.Tennessee.East.us": {"display": "FanDuel Sports  - Tennessee East", "sources": [["FANDUEL1", "FanDuel.Sports..-.Tennessee.East.us"]], "aliases": ["FanDuel.Sports..-.Tennessee.East.us"]},
    "FanDuel.TV.us": {"display": "FanDuel TV", "sources": [["FANDUEL1", "FanDuel.TV.us"]], "aliases": []},
    "Fear.Zone.us": {"display": "Fear Zone", "sources": [["US2", "Fear.Zone.us2"]], "aliases": ["Fear.Zone.us2"]},
    "Fight.Network.us": {"display": "Fight Network", "sources": [["US2", "Fight.Network.us2"], ["PLEX1", "plex.tv.Fight.Network.plex"]], "aliases": ["Fight.Network.us2", "plex.tv.Fight.Network.plex"]},
    "Film.24h.us": {"display": "Film 24h", "sources": [["US2", "Film.24h.us2"]], "aliases": ["Film.24h.us2"]},
    "FilmRise.Mysteries.us": {"display": "Filmrise Mysteries", "sources": [["US2", "Filmrise.Mysteries.us2"], ["PLEX1", "plex.tv.FilmRise.Mysteries.plex"]], "aliases": ["Filmrise.Mysteries.us2", "plex.tv.FilmRise.Mysteries.plex"]},
    "Flix.us": {"display": "Flix", "sources": [["US2", "Flix.us2"]], "aliases": ["Flix.us2"]},
    "FlixFling.Now.us": {"display": "FlixFling Now", "sources": [["US2", "FlixFling.Now.us2"]], "aliases": ["FlixFling.Now.us2"]},
    "FloRacing.247.us": {"display": "FloRacing 24/7", "sources": [["US2", "FloRacing.24/7.us2"]], "aliases": ["FloRacing.24/7.us2"]},
    "Food.Network.us": {"display": "Food Network", "sources": [["US2", "Food.Network.HD.us2"]], "aliases": ["Food.Network.HD.us2"]},
    "Fox.Business.us": {"display": "Fox Business", "sources": [["US2", "Fox.Business.HD.us2"]], "aliases": ["Fox.Business.HD.us2"]},
    "Fox.Deportes.us": {"display": "Fox Deportes", "sources": [["US2", "Fox.Deportes.HD.us2"]], "aliases": ["Fox.Deportes.HD.us2"]},
    "Fox.News.us": {"display": "Fox News Channel", "sources": [["US2", "Fox.News.Channel.HD.us2"]], "aliases": ["Fox.News.Channel.HD.us2"]},
    "Fox.Soccer.Plus.us": {"display": "Fox Soccer Plus", "sources": [["US2", "Fox.Soccer.Plus.HD.us2"]], "aliases": ["Fox.Soccer.Plus.HD.us2"]},
    "Fox.Weather.us": {"display": "Fox Weather", "sources": [["AUDACY1", "Fox.Weather.us"], ["PLEX1", "plex.tv.FOX.Weather.plex"]], "aliases": ["plex.tv.FOX.Weather.plex"]},
    "France.24.us": {"display": "France 24", "sources": [["US_LOCALS1", "WMUB-LD.us_locals1"], ["PLEX1", "plex.tv.FRANCE.24.plex"]], "aliases": ["WMUB-LD.us_locals1", "plex.tv.FRANCE.24.plex"]},
    "Free.Movies.Plus.us": {"display": "Free Movies Plus", "sources": [["PLEX1", "plex.tv.Free.Movies.Plus.plex"], ["US2", "Free.Movies.Plus.us2"]], "aliases": ["Free.Movies.Plus.us2", "plex.tv.Free.Movies.Plus.plex"]},
    "Free.Speech.TV.us": {"display": "Free Speech TV", "sources": [["US2", "Free.Speech.TV.us2"], ["US_LOCALS1", "KBRO-LD.us_locals1"]], "aliases": ["Free.Speech.TV.us2", "KBRO-LD.us_locals1"]},
    "Freeform.West.us": {"display": "Freeform (West)", "sources": [["US2", "Freeform.Pacific.us2"]], "aliases": ["Freeform.Pacific.us2"]},
    "Freeform.us": {"display": "Freeform", "sources": [["US2", "Freeform.HD.us2"]], "aliases": ["Freeform.HD.us2"]},
    "Fun.Roads.us": {"display": "Fun Roads", "sources": [["US2", "Fun.Roads.us2"]], "aliases": ["Fun.Roads.us2"]},
    "Fuse.us": {"display": "Fuse", "sources": [["US2", "Fuse.HD.us2"]], "aliases": ["Fuse.HD.us2"]},
    "GEMS.us": {"display": "GEMS", "sources": [["US2", "GEMS.us2"]], "aliases": ["GEMS.us2"]},
    "GET.us": {"display": "GET (Great Entertainment Television)", "sources": [["US2", "Great.Entertainment.Television.us2"], ["US_LOCALS1", "KUSE-LD.us_locals1"], ["US_LOCALS1", "WIIH-CD.us_locals1"]], "aliases": ["Great.Entertainment.Television.us2", "KUSE-LD.us_locals1", "WIIH-CD.us_locals1"]},
    "GMA.Life.TV.us": {"display": "GMA Life TV", "sources": [["US2", "GMA.Life.TV.us2"]], "aliases": ["GMA.Life.TV.us2"]},
    "GMA.Pinoy.TV.us": {"display": "GMA Pinoy TV", "sources": [["US2", "GMA.Pinoy.TV.us2"]], "aliases": ["GMA.Pinoy.TV.us2"]},
    "GOL.TV.us": {"display": "GOL TV", "sources": [["US2", "GOL.TV.us2"]], "aliases": ["GOL.TV.us2"]},
    "GZTV.us": {"display": "GZTV", "sources": [["US2", "GZTV.us2"]], "aliases": ["GZTV.us2"]},
    "Galavision.West.us": {"display": "Galavisión (West)", "sources": [["US2", "Galavision.Cable.Network.HD.(Pacific).us2"]], "aliases": ["Galavision.Cable.Network.HD.(Pacific).us2"]},
    "Galavision.us": {"display": "Galavisión", "sources": [["US2", "Galavision.Cable.Network.HD.us2"]], "aliases": ["Galavision.Cable.Network.HD.us2"]},
    "Game.Show.Network.us": {"display": "Game Show Network", "sources": [["US2", "Game.Show.Network.HD.us2"]], "aliases": ["Game.Show.Network.HD.us2"]},
    "GamePlus.Game.Plus.us": {"display": "Game+ Game Plus", "sources": [["US2", "Game+.Game.Plus.HD.us2"]], "aliases": ["Game+.Game.Plus.HD.us2"]},
    "God.TV.us": {"display": "GOD TV", "sources": [["US2", "GOD.TV.us2"]], "aliases": ["GOD.TV.us2"]},
    "Golden.Eagle.Broadcasting.us": {"display": "Golden Eagle Broadcasting", "sources": [["US2", "Golden.Eagle.Broadcasting.us2"]], "aliases": ["Golden.Eagle.Broadcasting.us2"]},
    "Golf.Channel.us": {"display": "Golf Channel", "sources": [["US2", "Golf.Channel.HD.us2"]], "aliases": ["Golf.Channel.HD.us2"]},
    "Great.American.Adventures.us": {"display": "Great American Adventures", "sources": [["US2", "Great.American.Adventures.us2"]], "aliases": ["Great.American.Adventures.us2"]},
    "Great.American.Faith.and.Living.us": {"display": "Great American Faith and Living", "sources": [["US2", "Great.American.Faith.and.Living.us2"]], "aliases": ["Great.American.Faith.and.Living.us2"]},
    "Great.American.Family.us": {"display": "Great American Family", "sources": [["US2", "Great.American.Family.HD.us2"]], "aliases": ["Great.American.Family.HD.us2"]},
    "Great.American.Romcoms.us": {"display": "Great American Romcoms", "sources": [["US2", "Great.American.Romcoms.us2"]], "aliases": ["Great.American.Romcoms.us2"]},
    "Grit.us": {"display": "Grit", "sources": [["US2", "Grit.us2"], ["US_LOCALS1", "KBEO-DT.us_locals1"], ["US_LOCALS1", "K46FY-D.us_locals1"], ["US_LOCALS1", "WFKB-LD.us_locals1"], ["US_LOCALS1", "K24MV-D.us_locals1"], ["US_LOCALS1", "KPIF-DT.us_locals1"], ["US_LOCALS1", "K16AZ-D.us_locals1"], ["US_LOCALS1", "WDPX-DT.us_locals1"]], "aliases": ["Grit.us2", "K16AZ-D.us_locals1", "K24MV-D.us_locals1", "K46FY-D.us_locals1", "KBEO-DT.us_locals1", "KPIF-DT.us_locals1", "WDPX-DT.us_locals1", "WFKB-LD.us_locals1"]},
    "Grjngo.Western.Movies.us": {"display": "Grjngo - Western Movies", "sources": [["US2", "Grjngo.-.Western.Movies.us2"], ["PLEX1", "plex.tv.Grjngo.-.Western.Movies.plex"]], "aliases": ["Grjngo.-.Western.Movies.us2", "plex.tv.Grjngo.-.Western.Movies.plex"]},
    "Gulf.Coast.Sports.us": {"display": "Gulf Coast Sports and Entertainment Network", "sources": [["US2", "Gulf.Coast.Sports.and.Entertainment.Network.us2"], ["US_LOCALS1", "WVUE-DT3.us_locals1"]], "aliases": ["Gulf.Coast.Sports.and.Entertainment.Network.us2", "WVUE-DT3.us_locals1"]},
    "HBCUGO.SPORTS.us": {"display": "HBCUGO SPORTS", "sources": [["US2", "HBCUGO.SPORTS.us2"], ["PLEX1", "plex.tv.HBCUGO.SPORTS.plex"]], "aliases": ["HBCUGO.SPORTS.us2", "plex.tv.HBCUGO.SPORTS.plex"]},
    "HBO.Comedy.us": {"display": "HBO Comedy", "sources": [["US2", "HBO.Comedy.HD.us2"]], "aliases": ["HBO.Comedy.HD.us2"]},
    "HBO.Drama.us": {"display": "HBO Drama", "sources": [["US2", "HBO.Drama.us2"]], "aliases": ["HBO.Drama.us2"]},
    "HBO.Hits.West.us": {"display": "HBO Hits (West)", "sources": [["US2", "HBO2.(Pacific).us2"], ["US2", "HBO2.HD.(Pacific).us2"]], "aliases": ["HBO2.(Pacific).us2", "HBO2.HD.(Pacific).us2"]},
    "HBO.Hits.us": {"display": "HBO Hits", "sources": [["US2", "HBO.Hits.us2"], ["US2", "HBO2.HD.us2"]], "aliases": ["HBO.Hits.us2", "HBO2.HD.us2"]},
    "HBO.Latino.us": {"display": "HBO Latino", "sources": [["US2", "HBO.Latino.HD.us2"]], "aliases": ["HBO.Latino.HD.us2"]},
    "HBO.Movies.us": {"display": "HBO Movies", "sources": [["US2", "HBO.Zone.HD.us2"], ["US2", "HBO.Movies.us2"]], "aliases": ["HBO.Movies.us2", "HBO.Zone.HD.us2"]},
    "HBO.Signature.us": {"display": "HBO Signature", "sources": [["US2", "HBO.Signature.HD.us2"]], "aliases": ["HBO.Signature.HD.us2"]},
    "HBO.West.us": {"display": "HBO (West)", "sources": [["US2", "HBO.(Pacific).us2"], ["US2", "HBO.West.us2"]], "aliases": ["HBO.(Pacific).us2", "HBO.West.us2"]},
    "HBO.us": {"display": "HBO", "sources": [["US2", "HBO.East.us2"]], "aliases": ["HBO.East.us2"]},
    "HDNet.Movies.us": {"display": "HDNet Movies", "sources": [["US2", "HDNet.Movies.us2"]], "aliases": ["HDNet.Movies.us2"]},
    "HGTV.West.us": {"display": "HGTV (West)", "sources": [["US2", "Home.and.Garden.Television.HD.(Pacific).us2"]], "aliases": ["Home.and.Garden.Television.HD.(Pacific).us2"]},
    "HGTV.us": {"display": "HGTV", "sources": [["US2", "Home.and.Garden.Television.HD.us2"]], "aliases": ["Home.and.Garden.Television.HD.us2"]},
    "HITN.us": {"display": "HITN", "sources": [["US2", "HITN.us2"]], "aliases": ["HITN.us2"]},
    "HLN.us": {"display": "HLN", "sources": [["US2", "HLN.HD.us2"]], "aliases": ["HLN.HD.us2"]},
    "HSN.us": {"display": "HSN", "sources": [["US2", "HSN.Home.Shopping.Network.HD.us2"], ["US2", "Home.Shopping.Network.us2"], ["US_LOCALS1", "KORS-CD.us_locals1"], ["US_LOCALS1", "KGNG-LD.us_locals1"], ["US_LOCALS1", "K30QB-D.us_locals1"], ["US_LOCALS1", "K29NM-D.us_locals1"], ["US_LOCALS1", "KBSE-LD.us_locals1"], ["US_LOCALS1", "K30OK-D.us_locals1"], ["US_LOCALS1", "K35OU-D.us_locals1"], ["US_LOCALS1", "KEVU-CD.us_locals1"], ["US_LOCALS1", "W15CM-D.us_locals1"], ["US_LOCALS1", "W14DC-D.us_locals1"], ["US_LOCALS1", "W30EE-D.us_locals1"], ["US_LOCALS1", "W44DC-D.us_locals1"], ["US_LOCALS1", "K15DD-D.us_locals1"], ["US_LOCALS1", "W46EU-D.us_locals1"], ["US_LOCALS1", "K15KP-D.us_locals1"], ["US_LOCALS1", "W45DX-D.us_locals1"], ["US_LOCALS1", "K32NM-D.us_locals1"], ["US_LOCALS1", "W30DG-D.us_locals1"], ["US_LOCALS1", "K20MM-D.us_locals1"], ["US_LOCALS1", "W32EW-D.us_locals1"], ["US_LOCALS1", "W32FH-D.us_locals1"], ["US_LOCALS1", "W33AY-D.us_locals1"], ["US_LOCALS1", "W19CO-D.us_locals1"]], "aliases": ["HSN.Home.Shopping.Network.HD.us2", "Home.Shopping.Network.us2", "K15DD-D.us_locals1", "K15KP-D.us_locals1", "K20MM-D.us_locals1", "K29NM-D.us_locals1", "K30OK-D.us_locals1", "K30QB-D.us_locals1", "K32NM-D.us_locals1", "K35OU-D.us_locals1", "KBSE-LD.us_locals1", "KEVU-CD.us_locals1", "KGNG-LD.us_locals1", "KORS-CD.us_locals1", "W14DC-D.us_locals1", "W15CM-D.us_locals1", "W19CO-D.us_locals1", "W30DG-D.us_locals1", "W30EE-D.us_locals1", "W32EW-D.us_locals1", "W32FH-D.us_locals1", "W33AY-D.us_locals1", "W44DC-D.us_locals1", "W45DX-D.us_locals1", "W46EU-D.us_locals1"]},
    "HSN2.us": {"display": "HSN2", "sources": [["US2", "HSN2.us2"], ["US_LOCALS1", "W20DE-D.us_locals1"], ["US_LOCALS1", "K45IO-D.us_locals1"], ["US_LOCALS1", "KBTI-LD.us_locals1"], ["US_LOCALS1", "W30EG-D.us_locals1"]], "aliases": ["HSN2.us2", "K45IO-D.us_locals1", "KBTI-LD.us_locals1", "W20DE-D.us_locals1", "W30EG-D.us_locals1"]},
    "Hallmark.Channel.us": {"display": "Hallmark Channel", "sources": [["US2", "Hallmark.Channel.HD.us2"]], "aliases": ["Hallmark.Channel.HD.us2"]},
    "Hallmark.Family.us": {"display": "Hallmark Family", "sources": [["US2", "Hallmark.Family.us2"]], "aliases": ["Hallmark.Family.us2"]},
    "Hallmark.Mystery.us": {"display": "Hallmark Mystery", "sources": [["US2", "Hallmark.Mystery.HD.us2"]], "aliases": ["Hallmark.Mystery.HD.us2"]},
    "Haunt.TV.us": {"display": "Haunt TV", "sources": [["US2", "Haunt.TV.us2"]], "aliases": ["Haunt.TV.us2"]},
    "Heroes.and.Icons.us": {"display": "Heroes & Icons", "sources": [["US2", "Heroes.and.Icons.Network.SD.us2"], ["US_LOCALS1", "WFBN-LD.us_locals1"], ["US_LOCALS1", "KWMS-LD.us_locals1"], ["US_LOCALS1", "WZDS-LD.us_locals1"], ["US_LOCALS1", "WTLH-DT.us_locals1"], ["US_LOCALS1", "KBCA-DT.us_locals1"], ["US_LOCALS1", "KABI-LD.us_locals1"], ["US_LOCALS1", "WTOO-CD.us_locals1"], ["US_LOCALS1", "WGWW-DT.us_locals1"], ["US_LOCALS1", "WMYS-LD.us_locals1"], ["US_LOCALS1", "WSES-DT.us_locals1"]], "aliases": ["Heroes.and.Icons.Network.SD.us2", "KABI-LD.us_locals1", "KBCA-DT.us_locals1", "KWMS-LD.us_locals1", "WFBN-LD.us_locals1", "WGWW-DT.us_locals1", "WMYS-LD.us_locals1", "WSES-DT.us_locals1", "WTLH-DT.us_locals1", "WTOO-CD.us_locals1", "WZDS-LD.us_locals1"]},
    "History.en.Espanol.us": {"display": "History en Español", "sources": [["US2", "History.Channel.En.Español.us2"]], "aliases": ["History.Channel.En.Español.us2"]},
    "History.us": {"display": "History", "sources": [["US2", "History.HD.us2"]], "aliases": ["History.HD.us2"]},
    "Hogar.TV.us": {"display": "Hogar TV", "sources": [["US2", "Hogar.TV.us2"]], "aliases": ["Hogar.TV.us2"]},
    "Hogar.us": {"display": "Hogar", "sources": [["US2", "Hogar.HD.us2"]], "aliases": ["Hogar.HD.us2"]},
    "Hola.TV.us": {"display": "¡HOLA! TV", "sources": [["US2", "¡HOLA!.TV.us2"]], "aliases": ["¡HOLA!.TV.us2"]},
    "Honvietv.us": {"display": "Honvietv", "sources": [["US2", "Honvietv.us2"]], "aliases": ["Honvietv.us2"]},
    "Horror.Machine.us": {"display": "Horror Machine", "sources": [["US2", "Horror.Machine.us2"]], "aliases": ["Horror.Machine.us2"]},
    "Horror.Plus.us": {"display": "Horror Plus", "sources": [["US2", "Horror.Plus.us2"]], "aliases": ["Horror.Plus.us2"]},
    "Hustler.Mature.us": {"display": "Hustler Mature", "sources": [["US2", "Hustler.Mature.HD.us2"], ["US2", "Hustler.Mature.us2"]], "aliases": ["Hustler.Mature.HD.us2", "Hustler.Mature.us2"]},
    "Hustler.TV.us": {"display": "Hustler TV", "sources": [["US2", "Hustler.TV.us2"]], "aliases": ["Hustler.TV.us2"]},
    "IFC.us": {"display": "IFC", "sources": [["US2", "IFC.HD.us2"]], "aliases": ["IFC.HD.us2"]},
    "INFAST.US.us": {"display": "INFAST US", "sources": [["US2", "INFAST.US.us2"]], "aliases": ["INFAST.US.us2"]},
    "ION.us": {"display": "Ion Television", "sources": [["US2", "ION.Television.HD.us2"], ["US_LOCALS1", "WPXG-DT.us_locals1"], ["US_LOCALS1", "WBPX-DT.us_locals1"], ["US_LOCALS1", "WPXA-DT.us_locals1"], ["US_LOCALS1", "KPXB-DT.us_locals1"], ["US_LOCALS1", "WEPX-DT.us_locals1"], ["US_LOCALS1", "WPXP-DT.us_locals1"], ["US_LOCALS1", "WZRB-DT.us_locals1"], ["US_LOCALS1", "WYPX-DT.us_locals1"], ["US_LOCALS1", "WPXV-DT.us_locals1"], ["US_LOCALS1", "WRPX-DT.us_locals1"], ["US_LOCALS1", "KFPX-DT.us_locals1"], ["US_LOCALS1", "WIFS-DT.us_locals1"], ["US_LOCALS1", "WPXD-DT.us_locals1"], ["US_LOCALS1", "WHPX-DT.us_locals1"], ["US_LOCALS1", "WOPX-DT.us_locals1"], ["US_LOCALS1", "WINP-DT.us_locals1"], ["US_LOCALS1", "KPXL-DT.us_locals1"], ["US_LOCALS1", "WPXR-DT.us_locals1"], ["US_LOCALS1", "KTPX-DT.us_locals1"], ["US_LOCALS1", "WTPX-DT.us_locals1"], ["US_LOCALS1", "WIPL-DT.us_locals1"], ["US_LOCALS1", "WPXK-DT.us_locals1"], ["US_LOCALS1", "WSPX-DT.us_locals1"], ["US_LOCALS1", "K17FA-D.us_locals1"], ["US_LOCALS1", "WPXC-DT.us_locals1"], ["US_LOCALS1", "KPXM-DT.us_locals1"], ["US_LOCALS1", "WPXE-DT.us_locals1"], ["US_LOCALS1", "WPXL-DT.us_locals1"], ["US_LOCALS1", "KPXD-DT.us_locals1"], ["US_LOCALS1", "WPXJ-DT.us_locals1"], ["US_LOCALS1", "WPXU-DT.us_locals1"], ["US_LOCALS1", "KPXE-DT.us_locals1"], ["US_LOCALS1", "WPXW-DT.us_locals1"], ["US_LOCALS1", "WZVI-DT.us_locals1"], ["US_LOCALS1", "WPXH-DT.us_locals1"], ["US_LOCALS1", "WQPX-DT.us_locals1"], ["US_LOCALS1", "WPPX-DT.us_locals1"], ["US_LOCALS1", "KOPX-DT.us_locals1"], ["US_LOCALS1", "KPXR-DT.us_locals1"], ["US_LOCALS1", "K20LP-D.us_locals1"], ["US_LOCALS1", "WPXQ-DT.us_locals1"], ["US_LOCALS1", "WPXN-DT.us_locals1"], ["US_LOCALS1", "WVPX-DT.us_locals1"], ["US_LOCALS1", "WPXX-DT.us_locals1"], ["US_LOCALS1", "WWPX-DT.us_locals1"], ["US_LOCALS1", "WPXM-DT.us_locals1"], ["US_LOCALS1", "WCPX-DT.us_locals1"], ["US_LOCALS1", "WRBU-DT.us_locals1"], ["US_LOCALS1", "WUPX-DT.us_locals1"], ["US_LOCALS1", "WZPX-DT.us_locals1"], ["US_LOCALS1", "WLPX-DT.us_locals1"], ["US_LOCALS1", "K34AF-D.us_locals1"], ["US_LOCALS1", "WGPX-DT.us_locals1"], ["US_LOCALS1", "K30KQ-D.us_locals1"], ["US_LOCALS1", "WIPX-DT.us_locals1"], ["US_LOCALS1", "WKOI-DT.us_locals1"]], "aliases": ["ION.Television.HD.us2", "K17FA-D.us_locals1", "K20LP-D.us_locals1", "K30KQ-D.us_locals1", "K34AF-D.us_locals1", "KFPX-DT.us_locals1", "KOPX-DT.us_locals1", "KPXB-DT.us_locals1", "KPXD-DT.us_locals1", "KPXE-DT.us_locals1", "KPXL-DT.us_locals1", "KPXM-DT.us_locals1", "KPXR-DT.us_locals1", "KTPX-DT.us_locals1", "WBPX-DT.us_locals1", "WCPX-DT.us_locals1", "WEPX-DT.us_locals1", "WGPX-DT.us_locals1", "WHPX-DT.us_locals1", "WIFS-DT.us_locals1", "WINP-DT.us_locals1", "WIPL-DT.us_locals1", "WIPX-DT.us_locals1", "WKOI-DT.us_locals1", "WLPX-DT.us_locals1", "WOPX-DT.us_locals1", "WPPX-DT.us_locals1", "WPXA-DT.us_locals1", "WPXC-DT.us_locals1", "WPXD-DT.us_locals1", "WPXE-DT.us_locals1", "WPXG-DT.us_locals1", "WPXH-DT.us_locals1", "WPXJ-DT.us_locals1", "WPXK-DT.us_locals1", "WPXL-DT.us_locals1", "WPXM-DT.us_locals1", "WPXN-DT.us_locals1", "WPXP-DT.us_locals1", "WPXQ-DT.us_locals1", "WPXR-DT.us_locals1", "WPXU-DT.us_locals1", "WPXV-DT.us_locals1", "WPXW-DT.us_locals1", "WPXX-DT.us_locals1", "WQPX-DT.us_locals1", "WRBU-DT.us_locals1", "WRPX-DT.us_locals1", "WSPX-DT.us_locals1", "WTPX-DT.us_locals1", "WUPX-DT.us_locals1", "WVPX-DT.us_locals1", "WWPX-DT.us_locals1", "WYPX-DT.us_locals1", "WZPX-DT.us_locals1", "WZRB-DT.us_locals1", "WZVI-DT.us_locals1"]},
    "Impact.Network.us": {"display": "Impact Network", "sources": [["US2", "Impact.Network.us2"]], "aliases": ["Impact.Network.us2"]},
    "In.The.Garage.us": {"display": "In The Garage", "sources": [["US2", "In.The.Garage.us2"]], "aliases": ["In.The.Garage.us2"]},
    "IndiePlex.us": {"display": "IndiePlex", "sources": [["US2", "IndiePlex.HD.us2"]], "aliases": ["IndiePlex.HD.us2"]},
    "Insp.us": {"display": "INSP", "sources": [["US2", "INSP.HD.us2"]], "aliases": ["INSP.HD.us2"]},
    "Investigation.Discovery.West.us": {"display": "Investigation Discovery (West)", "sources": [["US2", "Investigation.Discovery.HD.(Pacific).us2"]], "aliases": ["Investigation.Discovery.HD.(Pacific).us2"]},
    "Investigation.Discovery.us": {"display": "Investigation Discovery", "sources": [["US2", "Investigation.Discovery.HD.us2"]], "aliases": ["Investigation.Discovery.HD.us2"]},
    "Ion.Mystery.us": {"display": "Ion Mystery", "sources": [["PLEX1", "plex.tv.Ion.Mystery.plex"], ["US2", "ION.Mystery.us2"]], "aliases": ["ION.Mystery.us2", "plex.tv.Ion.Mystery.plex"]},
    "JBS.us": {"display": "JBS", "sources": [["US2", "JBS.us2"]], "aliases": ["JBS.us2"]},
    "Jewelry.Television.us": {"display": "Jewelry Television", "sources": [["US2", "Jewelry.Television.us2"], ["US_LOCALS1", "KLSV-LD.us_locals1"], ["US_LOCALS1", "KVME-DT.us_locals1"], ["US_LOCALS1", "WMKE-CD.us_locals1"], ["US_LOCALS1", "K30OC-D.us_locals1"]], "aliases": ["Jewelry.Television.us2", "K30OC-D.us_locals1", "KLSV-LD.us_locals1", "KVME-DT.us_locals1", "WMKE-CD.us_locals1"]},
    "Jewish.Life.TV.us": {"display": "Jewish Life TV", "sources": [["US2", "Jewish.Life.TV.us2"]], "aliases": ["Jewish.Life.TV.us2"]},
    "Justice.Central.us": {"display": "Justice Central", "sources": [["US2", "Justice.Central.HD.us2"]], "aliases": ["Justice.Central.HD.us2"]},
    "K04BJ.us": {"display": "K04BJ-D", "sources": [["US_LOCALS1", "K04BJ-D.us_locals1"], ["US_LOCALS1", "KBNZ-LD.us_locals1"]], "aliases": ["K04BJ-D.us_locals1", "KBNZ-LD.us_locals1"]},
    "K05EY.us": {"display": "K05EY-D", "sources": [["US_LOCALS1", "K05EY-D.us_locals1"], ["US_LOCALS1", "K14MR-D.us_locals1"], ["US_LOCALS1", "KBOI-DT.us_locals1"]], "aliases": ["K05EY-D.us_locals1", "K14MR-D.us_locals1", "KBOI-DT.us_locals1"]},
    "K05GM.us": {"display": "K05GM-D", "sources": [["US_LOCALS1", "K05GM-D.us_locals1"], ["US_LOCALS1", "KPAX-DT.us_locals1"], ["US_LOCALS1", "K08OZ-D.us_locals1"], ["US_LOCALS1", "KAJJ-CD.us_locals1"], ["US_LOCALS1", "K11IL-D.us_locals1"], ["US_LOCALS1", "K22KS-D.us_locals1"], ["US_LOCALS1", "K11HO-D.us_locals1"]], "aliases": ["K05GM-D.us_locals1", "K08OZ-D.us_locals1", "K11HO-D.us_locals1", "K11IL-D.us_locals1", "K22KS-D.us_locals1", "KAJJ-CD.us_locals1", "KPAX-DT.us_locals1"]},
    "K06AE.us": {"display": "K06AE-D", "sources": [["US_LOCALS1", "K06AE-D.us_locals1"], ["US_LOCALS1", "KNAZ-DT.us_locals1"], ["US_LOCALS1", "K08PK-D.us_locals1"], ["US_LOCALS1", "K35MX-D.us_locals1"], ["US_LOCALS1", "KPSN-LD.us_locals1"], ["US_LOCALS1", "KPNX-DT.us_locals1"], ["US_LOCALS1", "K30BQ-D.us_locals1"], ["US_LOCALS1", "K28PO-D.us_locals1"]], "aliases": ["K06AE-D.us_locals1", "K08PK-D.us_locals1", "K28PO-D.us_locals1", "K30BQ-D.us_locals1", "K35MX-D.us_locals1", "KNAZ-DT.us_locals1", "KPNX-DT.us_locals1", "KPSN-LD.us_locals1"]},
    "K07JG.us": {"display": "K07JG-D", "sources": [["US_LOCALS1", "K07JG-D.us_locals1"], ["US_LOCALS1", "K49CF-D.us_locals1"], ["US_LOCALS1", "K51KO-D.us_locals1"], ["US_LOCALS1", "K23LX-D.us_locals1"], ["US_LOCALS1", "KFBB-DT.us_locals1"], ["US_LOCALS1", "K32JU-D.us_locals1"], ["US_LOCALS1", "KHBB-LD.us_locals1"], ["US_LOCALS1", "K07VA-D.us_locals1"], ["US_LOCALS1", "K26LG-D.us_locals1"], ["US_LOCALS1", "K10JK-D.us_locals1"]], "aliases": ["K07JG-D.us_locals1", "K07VA-D.us_locals1", "K10JK-D.us_locals1", "K23LX-D.us_locals1", "K26LG-D.us_locals1", "K32JU-D.us_locals1", "K49CF-D.us_locals1", "K51KO-D.us_locals1", "KFBB-DT.us_locals1", "KHBB-LD.us_locals1"]},
    "K07XL.us": {"display": "K07XL-D", "sources": [["US_LOCALS1", "K07XL-D.us_locals1"], ["US_LOCALS1", "K26GS-D.us_locals1"]], "aliases": ["K07XL-D.us_locals1", "K26GS-D.us_locals1"]},
    "K08KT.us": {"display": "K08KT-D", "sources": [["US_LOCALS1", "K08KT-D.us_locals1"], ["US_LOCALS1", "K07OC-D.us_locals1"], ["US_LOCALS1", "KXLF-DT.us_locals1"]], "aliases": ["K07OC-D.us_locals1", "K08KT-D.us_locals1", "KXLF-DT.us_locals1"]},
    "K09FL.us": {"display": "K09FL-D", "sources": [["US_LOCALS1", "K09FL-D.us_locals1"], ["US_LOCALS1", "K24BY-D.us_locals1"], ["US_LOCALS1", "K14ND-D.us_locals1"], ["US_LOCALS1", "KLAS-DT.us_locals1"], ["US_LOCALS1", "K31BI-D.us_locals1"]], "aliases": ["K09FL-D.us_locals1", "K14ND-D.us_locals1", "K24BY-D.us_locals1", "K31BI-D.us_locals1", "KLAS-DT.us_locals1"]},
    "K09OY.us": {"display": "K09OY-D", "sources": [["US_LOCALS1", "K09OY-D.us_locals1"], ["US_LOCALS1", "K41LS-D.us_locals1"], ["US_LOCALS1", "K50MY-D.us_locals1"], ["US_LOCALS1", "K13BE-D.us_locals1"], ["US_LOCALS1", "KULR-DT.us_locals1"], ["US_LOCALS1", "K20KQ-D.us_locals1"]], "aliases": ["K09OY-D.us_locals1", "K13BE-D.us_locals1", "K20KQ-D.us_locals1", "K41LS-D.us_locals1", "K50MY-D.us_locals1", "KULR-DT.us_locals1"]},
    "K10PV.us": {"display": "K10PV-D", "sources": [["US_LOCALS1", "K10PV-D.us_locals1"], ["US_LOCALS1", "KSBY-DT.us_locals1"]], "aliases": ["K10PV-D.us_locals1", "KSBY-DT.us_locals1"]},
    "K11AT.us": {"display": "K11AT-D", "sources": [["US_LOCALS1", "K11AT-D.us_locals1"], ["US_LOCALS1", "K16EJ-D.us_locals1"], ["US_LOCALS1", "K08EM-D.us_locals1"], ["US_LOCALS1", "KCNC-DT.us_locals1"], ["US_LOCALS1", "K04DH-D.us_locals1"], ["US_LOCALS1", "K46CY-D.us_locals1"], ["US_LOCALS1", "K49MF-D.us_locals1"], ["US_LOCALS1", "K47FT-D.us_locals1"]], "aliases": ["K04DH-D.us_locals1", "K08EM-D.us_locals1", "K11AT-D.us_locals1", "K16EJ-D.us_locals1", "K46CY-D.us_locals1", "K47FT-D.us_locals1", "K49MF-D.us_locals1", "KCNC-DT.us_locals1"]},
    "K11VP.us": {"display": "K11VP-D", "sources": [["US_LOCALS1", "K11VP-D.us_locals1"], ["US_LOCALS1", "KAUU-DT.us_locals1"], ["US_LOCALS1", "KYEX-LD.us_locals1"], ["US_LOCALS1", "K29KH-D.us_locals1"], ["US_LOCALS1", "K08LW-D.us_locals1"], ["US_LOCALS1", "KUBD-DT.us_locals1"], ["US_LOCALS1", "KXLJ-LD.us_locals1"], ["US_LOCALS1", "KYES-LD.us_locals1"]], "aliases": ["K08LW-D.us_locals1", "K11VP-D.us_locals1", "K29KH-D.us_locals1", "KAUU-DT.us_locals1", "KUBD-DT.us_locals1", "KXLJ-LD.us_locals1", "KYES-LD.us_locals1", "KYEX-LD.us_locals1"]},
    "K13UF.us": {"display": "K13UF-D", "sources": [["US_LOCALS1", "K13UF-D.us_locals1"], ["US_LOCALS1", "KPVI-DT.us_locals1"], ["US_LOCALS1", "K40MS-D.us_locals1"], ["US_LOCALS1", "K07ZQ-D.us_locals1"]], "aliases": ["K07ZQ-D.us_locals1", "K13UF-D.us_locals1", "K40MS-D.us_locals1", "KPVI-DT.us_locals1"]},
    "K14BF.us": {"display": "K14BF-D", "sources": [["US_LOCALS1", "K14BF-D.us_locals1"], ["US_LOCALS1", "KCPQ-LD.us_locals1"], ["US_LOCALS1", "K28KJ-D.us_locals1"], ["US_LOCALS1", "K07ZC-D.us_locals1"], ["US_LOCALS1", "KCPQ-DT.us_locals1"]], "aliases": ["K07ZC-D.us_locals1", "K14BF-D.us_locals1", "K28KJ-D.us_locals1", "KCPQ-DT.us_locals1", "KCPQ-LD.us_locals1"]},
    "K14GW.us": {"display": "K14GW-D", "sources": [["US_LOCALS1", "K14GW-D.us_locals1"], ["US_LOCALS1", "K32JL-D.us_locals1"], ["US_LOCALS1", "KLSR-DT.us_locals1"], ["US_LOCALS1", "K51JB-D.us_locals1"], ["US_LOCALS1", "K38LQ-D.us_locals1"], ["US_LOCALS1", "K30BN-D.us_locals1"], ["US_LOCALS1", "K40IS-D.us_locals1"]], "aliases": ["K14GW-D.us_locals1", "K30BN-D.us_locals1", "K32JL-D.us_locals1", "K38LQ-D.us_locals1", "K40IS-D.us_locals1", "K51JB-D.us_locals1", "KLSR-DT.us_locals1"]},
    "K14LZ.us": {"display": "K14LZ-D", "sources": [["US_LOCALS1", "K14LZ-D.us_locals1"], ["US_LOCALS1", "WUCW-DT.us_locals1"], ["US_LOCALS1", "K35KH-D.us_locals1"], ["US_LOCALS1", "K23FY-D.us_locals1"], ["US_LOCALS1", "K14LF-D.us_locals1"], ["US_LOCALS1", "K43MJ-D.us_locals1"]], "aliases": ["K14LF-D.us_locals1", "K14LZ-D.us_locals1", "K23FY-D.us_locals1", "K35KH-D.us_locals1", "K43MJ-D.us_locals1", "WUCW-DT.us_locals1"]},
    "K14MU.us": {"display": "K14MU-D", "sources": [["US_LOCALS1", "K14MU-D.us_locals1"], ["US_LOCALS1", "KWTV-DT.us_locals1"], ["US_LOCALS1", "K25JQ-D.us_locals1"], ["US_LOCALS1", "K35KE-D.us_locals1"], ["US_LOCALS1", "K47LR-D.us_locals1"]], "aliases": ["K14MU-D.us_locals1", "K25JQ-D.us_locals1", "K35KE-D.us_locals1", "K47LR-D.us_locals1", "KWTV-DT.us_locals1"]},
    "K14OV.us": {"display": "K14OV-D", "sources": [["US_LOCALS1", "K14OV-D.us_locals1"], ["US_LOCALS1", "K31DW-D.us_locals1"], ["US_LOCALS1", "K44JQ-D.us_locals1"], ["US_LOCALS1", "KFQX-DT.us_locals1"]], "aliases": ["K14OV-D.us_locals1", "K31DW-D.us_locals1", "K44JQ-D.us_locals1", "KFQX-DT.us_locals1"]},
    "K14RK.us": {"display": "K14RK-D", "sources": [["US_LOCALS1", "K14RK-D.us_locals1"]], "aliases": ["K14RK-D.us_locals1"]},
    "K15BP.us": {"display": "K15BP-D", "sources": [["US_LOCALS1", "K15BP-D.us_locals1"], ["US_LOCALS1", "KDKF-DT.us_locals1"], ["US_LOCALS1", "KDRV-DT.us_locals1"], ["US_LOCALS1", "K21BG-D.us_locals1"]], "aliases": ["K15BP-D.us_locals1", "K21BG-D.us_locals1", "KDKF-DT.us_locals1", "KDRV-DT.us_locals1"]},
    "K15CU.us": {"display": "K15CU-D", "sources": [["US_LOCALS1", "K15CU-D.us_locals1"]], "aliases": ["K15CU-D.us_locals1"]},
    "K15FF.us": {"display": "K15FF-D", "sources": [["US_LOCALS1", "K15FF-D.us_locals1"], ["US_LOCALS1", "K42IV-D.us_locals1"], ["US_LOCALS1", "K49KX-D.us_locals1"], ["US_LOCALS1", "K25KV-D.us_locals1"], ["US_LOCALS1", "K23KP-D.us_locals1"], ["US_LOCALS1", "K40LZ-D.us_locals1"], ["US_LOCALS1", "K12QH-D.us_locals1"], ["US_LOCALS1", "K23JW-D.us_locals1"], ["US_LOCALS1", "K31EI-D.us_locals1"], ["US_LOCALS1", "K42HV-D.us_locals1"], ["US_LOCALS1", "K49LQ-D.us_locals1"], ["US_LOCALS1", "K24II-D.us_locals1"], ["US_LOCALS1", "K23IW-D.us_locals1"], ["US_LOCALS1", "K35IJ-D.us_locals1"], ["US_LOCALS1", "K25DL-D.us_locals1"], ["US_LOCALS1", "K50GD-D.us_locals1"], ["US_LOCALS1", "K50KB-D.us_locals1"], ["US_LOCALS1", "K35JK-D.us_locals1"], ["US_LOCALS1", "K44IK-D.us_locals1"], ["US_LOCALS1", "K16HW-D.us_locals1"], ["US_LOCALS1", "K19HA-D.us_locals1"], ["US_LOCALS1", "K47HM-D.us_locals1"], ["US_LOCALS1", "K49JP-D.us_locals1"], ["US_LOCALS1", "KUED-DT.us_locals1"], ["US_LOCALS1", "K41KA-D.us_locals1"], ["US_LOCALS1", "K31LC-D.us_locals1"], ["US_LOCALS1", "K28JR-D.us_locals1"], ["US_LOCALS1", "K33JD-D.us_locals1"], ["US_LOCALS1", "K19GO-D.us_locals1"], ["US_LOCALS1", "K33IY-D.us_locals1"], ["US_LOCALS1", "K20GH-D.us_locals1"], ["US_LOCALS1", "K21IY-D.us_locals1"], ["US_LOCALS1", "K42IN-D.us_locals1"], ["US_LOCALS1", "K23IK-D.us_locals1"], ["US_LOCALS1", "K27KG-D.us_locals1"], ["US_LOCALS1", "K47HB-D.us_locals1"], ["US_LOCALS1", "K21IL-D.us_locals1"], ["US_LOCALS1", "K33FX-D.us_locals1"], ["US_LOCALS1", "K17IH-D.us_locals1"], ["US_LOCALS1", "K07GQ-D.us_locals1"], ["US_LOCALS1", "K34IY-D.us_locals1"], ["US_LOCALS1", "K35JJ-D.us_locals1"], ["US_LOCALS1", "KUES-DT.us_locals1"], ["US_LOCALS1", "K26IJ-D.us_locals1"], ["US_LOCALS1", "K14QC-D.us_locals1"], ["US_LOCALS1", "K49AO-D.us_locals1"], ["US_LOCALS1", "K22IX-D.us_locals1"], ["US_LOCALS1", "K34JD-D.us_locals1"], ["US_LOCALS1", "K19HR-D.us_locals1"], ["US_LOCALS1", "K15GZ-D.us_locals1"], ["US_LOCALS1", "KUEW-DT.us_locals1"], ["US_LOCALS1", "K19GK-D.us_locals1"], ["US_LOCALS1", "K35GJ-D.us_locals1"], ["US_LOCALS1", "K50IE-D.us_locals1"], ["US_LOCALS1", "K47HW-D.us_locals1"], ["US_LOCALS1", "K33JW-D.us_locals1"], ["US_LOCALS1", "K23JP-D.us_locals1"], ["US_LOCALS1", "K32IS-D.us_locals1"], ["US_LOCALS1", "K42HS-D.us_locals1"], ["US_LOCALS1", "K44JI-D.us_locals1"], ["US_LOCALS1", "K39KK-D.us_locals1"], ["US_LOCALS1", "K35IR-D.us_locals1"], ["US_LOCALS1", "K28LV-D.us_locals1"], ["US_LOCALS1", "K45JN-D.us_locals1"], ["US_LOCALS1", "K22FW-D.us_locals1"], ["US_LOCALS1", "K38MS-D.us_locals1"], ["US_LOCALS1", "K45GO-D.us_locals1"], ["US_LOCALS1", "K33LA-D.us_locals1"], ["US_LOCALS1", "K46GD-D.us_locals1"], ["US_LOCALS1", "K27AG-D.us_locals1"], ["US_LOCALS1", "K40AF-D.us_locals1"], ["US_LOCALS1", "K22IP-D.us_locals1"], ["US_LOCALS1", "K19HB-D.us_locals1"], ["US_LOCALS1", "K49JN-D.us_locals1"], ["US_LOCALS1", "K36KJ-D.us_locals1"], ["US_LOCALS1", "K33FT-D.us_locals1"], ["US_LOCALS1", "K23JY-D.us_locals1"], ["US_LOCALS1", "K19IG-D.us_locals1"], ["US_LOCALS1", "K27IY-D.us_locals1"], ["US_LOCALS1", "K47HU-D.us_locals1"], ["US_LOCALS1", "K51DB-D.us_locals1"], ["US_LOCALS1", "K21KC-D.us_locals1"], ["US_LOCALS1", "K27JT-D.us_locals1"], ["US_LOCALS1", "K42IU-D.us_locals1"], ["US_LOCALS1", "K18IT-D.us_locals1"], ["US_LOCALS1", "K16II-D.us_locals1"], ["US_LOCALS1", "K21IX-D.us_locals1"], ["US_LOCALS1", "K43NY-D.us_locals1"], ["US_LOCALS1", "K38CM-D.us_locals1"], ["US_LOCALS1", "K39IZ-D.us_locals1"], ["US_LOCALS1", "K36IS-D.us_locals1"], ["US_LOCALS1", "K25KT-D.us_locals1"], ["US_LOCALS1", "K22FT-D.us_locals1"], ["US_LOCALS1", "K49ME-D.us_locals1"], ["US_LOCALS1", "K27IZ-D.us_locals1"], ["US_LOCALS1", "K35GG-D.us_locals1"], ["US_LOCALS1", "K36FV-D.us_locals1"]], "aliases": ["K07GQ-D.us_locals1", "K12QH-D.us_locals1", "K14QC-D.us_locals1", "K15FF-D.us_locals1", "K15GZ-D.us_locals1", "K16HW-D.us_locals1", "K16II-D.us_locals1", "K17IH-D.us_locals1", "K18IT-D.us_locals1", "K19GK-D.us_locals1", "K19GO-D.us_locals1", "K19HA-D.us_locals1", "K19HB-D.us_locals1", "K19HR-D.us_locals1", "K19IG-D.us_locals1", "K20GH-D.us_locals1", "K21IL-D.us_locals1", "K21IX-D.us_locals1", "K21IY-D.us_locals1", "K21KC-D.us_locals1", "K22FT-D.us_locals1", "K22FW-D.us_locals1", "K22IP-D.us_locals1", "K22IX-D.us_locals1", "K23IK-D.us_locals1", "K23IW-D.us_locals1", "K23JP-D.us_locals1", "K23JW-D.us_locals1", "K23JY-D.us_locals1", "K23KP-D.us_locals1", "K24II-D.us_locals1", "K25DL-D.us_locals1", "K25KT-D.us_locals1", "K25KV-D.us_locals1", "K26IJ-D.us_locals1", "K27AG-D.us_locals1", "K27IY-D.us_locals1", "K27IZ-D.us_locals1", "K27JT-D.us_locals1", "K27KG-D.us_locals1", "K28JR-D.us_locals1", "K28LV-D.us_locals1", "K31EI-D.us_locals1", "K31LC-D.us_locals1", "K32IS-D.us_locals1", "K33FT-D.us_locals1", "K33FX-D.us_locals1", "K33IY-D.us_locals1", "K33JD-D.us_locals1", "K33JW-D.us_locals1", "K33LA-D.us_locals1", "K34IY-D.us_locals1", "K34JD-D.us_locals1", "K35GG-D.us_locals1", "K35GJ-D.us_locals1", "K35IJ-D.us_locals1", "K35IR-D.us_locals1", "K35JJ-D.us_locals1", "K35JK-D.us_locals1", "K36FV-D.us_locals1", "K36IS-D.us_locals1", "K36KJ-D.us_locals1", "K38CM-D.us_locals1", "K38MS-D.us_locals1", "K39IZ-D.us_locals1", "K39KK-D.us_locals1", "K40AF-D.us_locals1", "K40LZ-D.us_locals1", "K41KA-D.us_locals1", "K42HS-D.us_locals1", "K42HV-D.us_locals1", "K42IN-D.us_locals1", "K42IU-D.us_locals1", "K42IV-D.us_locals1", "K43NY-D.us_locals1", "K44IK-D.us_locals1", "K44JI-D.us_locals1", "K45GO-D.us_locals1", "K45JN-D.us_locals1", "K46GD-D.us_locals1", "K47HB-D.us_locals1", "K47HM-D.us_locals1", "K47HU-D.us_locals1", "K47HW-D.us_locals1", "K49AO-D.us_locals1", "K49JN-D.us_locals1", "K49JP-D.us_locals1", "K49KX-D.us_locals1", "K49LQ-D.us_locals1", "K49ME-D.us_locals1", "K50GD-D.us_locals1", "K50IE-D.us_locals1", "K50KB-D.us_locals1", "K51DB-D.us_locals1", "KUED-DT.us_locals1", "KUES-DT.us_locals1", "KUEW-DT.us_locals1"]},
    "K15HD.us": {"display": "K15HD-D", "sources": [["US_LOCALS1", "K15HD-D.us_locals1"], ["US_LOCALS1", "KNME-DT.us_locals1"], ["US_LOCALS1", "K43AI-D.us_locals1"], ["US_LOCALS1", "K28GF-D.us_locals1"], ["US_LOCALS1", "K10CG-D.us_locals1"]], "aliases": ["K10CG-D.us_locals1", "K15HD-D.us_locals1", "K28GF-D.us_locals1", "K43AI-D.us_locals1", "KNME-DT.us_locals1"]},
    "K15HJ.us": {"display": "K15HJ-D", "sources": [["US_LOCALS1", "K15HJ-D.us_locals1"], ["US_LOCALS1", "KFTR-DT.us_locals1"]], "aliases": ["K15HJ-D.us_locals1", "KFTR-DT.us_locals1"]},
    "K15MI.us": {"display": "K15MI-D", "sources": [["US_LOCALS1", "K15MI-D.us_locals1"], ["US_LOCALS1", "K29ED-D.us_locals1"], ["US_LOCALS1", "KZJO-DT.us_locals1"]], "aliases": ["K15MI-D.us_locals1", "K29ED-D.us_locals1", "KZJO-DT.us_locals1"]},
    "K16BQ.us": {"display": "K16BQ-D", "sources": [["US_LOCALS1", "K16BQ-D.us_locals1"], ["US_LOCALS1", "K17MY-D.us_locals1"], ["US_LOCALS1", "KRWF-DT.us_locals1"], ["US_LOCALS1", "KSTP-DT.us_locals1"], ["US_LOCALS1", "K30FN-D.us_locals1"], ["US_LOCALS1", "K50KF-D.us_locals1"], ["US_LOCALS1", "K14KD-D.us_locals1"], ["US_LOCALS1", "KSAX-DT.us_locals1"], ["US_LOCALS1", "K29IF-D.us_locals1"], ["US_LOCALS1", "K28DD-D.us_locals1"]], "aliases": ["K14KD-D.us_locals1", "K16BQ-D.us_locals1", "K17MY-D.us_locals1", "K28DD-D.us_locals1", "K29IF-D.us_locals1", "K30FN-D.us_locals1", "K50KF-D.us_locals1", "KRWF-DT.us_locals1", "KSAX-DT.us_locals1", "KSTP-DT.us_locals1"]},
    "K16EO.us": {"display": "K16EO-D", "sources": [["US_LOCALS1", "K16EO-D.us_locals1"], ["US_LOCALS1", "KGUN-DT.us_locals1"]], "aliases": ["K16EO-D.us_locals1", "KGUN-DT.us_locals1"]},
    "K16EV.us": {"display": "K16EV-D", "sources": [["US_LOCALS1", "K16EV-D.us_locals1"], ["US_LOCALS1", "K28OA-D.us_locals1"], ["US_LOCALS1", "K11LC-D.us_locals1"], ["US_LOCALS1", "K25MG-D.us_locals1"], ["US_LOCALS1", "K25DH-D.us_locals1"], ["US_LOCALS1", "K23FV-D.us_locals1"], ["US_LOCALS1", "K12OF-D.us_locals1"], ["US_LOCALS1", "K29FD-D.us_locals1"], ["US_LOCALS1", "K14NA-D.us_locals1"], ["US_LOCALS1", "KTVK-DT.us_locals1"]], "aliases": ["K11LC-D.us_locals1", "K12OF-D.us_locals1", "K14NA-D.us_locals1", "K16EV-D.us_locals1", "K23FV-D.us_locals1", "K25DH-D.us_locals1", "K25MG-D.us_locals1", "K28OA-D.us_locals1", "K29FD-D.us_locals1", "KTVK-DT.us_locals1"]},
    "K16GZ.us": {"display": "K16GZ-D", "sources": [["US_LOCALS1", "K16GZ-D.us_locals1"], ["US_LOCALS1", "K26KC-D.us_locals1"], ["US_LOCALS1", "K40IJ-D.us_locals1"], ["US_LOCALS1", "WCTU-LD.us_locals1"], ["US_LOCALS1", "K09YK-D.us_locals1"], ["US_LOCALS1", "K45KS-D.us_locals1"]], "aliases": ["K09YK-D.us_locals1", "K16GZ-D.us_locals1", "K26KC-D.us_locals1", "K40IJ-D.us_locals1", "K45KS-D.us_locals1", "WCTU-LD.us_locals1"]},
    "K16HB.us": {"display": "K16HB-D", "sources": [["US_LOCALS1", "K16HB-D.us_locals1"], ["US_LOCALS1", "W17CT-D.us_locals1"], ["US_LOCALS1", "WZXZ-CD.us_locals1"], ["US_LOCALS1", "KCLP-CD.us_locals1"], ["US_LOCALS1", "WXON-LD.us_locals1"], ["US_LOCALS1", "K24JV-D.us_locals1"], ["US_LOCALS1", "KTEW-LD.us_locals1"], ["US_LOCALS1", "KXOK-LD.us_locals1"], ["US_LOCALS1", "KQHD-LD.us_locals1"], ["US_LOCALS1", "KTLL-DT.us_locals1"], ["US_LOCALS1", "WAOH-CD.us_locals1"], ["US_LOCALS1", "W30BW-D.us_locals1"], ["US_LOCALS1", "WGBS-LD.us_locals1"]], "aliases": ["K16HB-D.us_locals1", "K24JV-D.us_locals1", "KCLP-CD.us_locals1", "KQHD-LD.us_locals1", "KTEW-LD.us_locals1", "KTLL-DT.us_locals1", "KXOK-LD.us_locals1", "W17CT-D.us_locals1", "W30BW-D.us_locals1", "WAOH-CD.us_locals1", "WGBS-LD.us_locals1", "WXON-LD.us_locals1", "WZXZ-CD.us_locals1"]},
    "K16KR.us": {"display": "K16KR-D", "sources": [["US_LOCALS1", "K16KR-D.us_locals1"], ["US_LOCALS1", "KQCW-DT.us_locals1"]], "aliases": ["K16KR-D.us_locals1", "KQCW-DT.us_locals1"]},
    "K17DL.us": {"display": "K17DL-D", "sources": [["US_LOCALS1", "K17DL-D.us_locals1"]], "aliases": ["K17DL-D.us_locals1"]},
    "K17HB.us": {"display": "K17HB-D", "sources": [["US_LOCALS1", "K17HB-D.us_locals1"], ["US_LOCALS1", "K47HP-D.us_locals1"], ["US_LOCALS1", "K23DT-D.us_locals1"], ["US_LOCALS1", "K40MV-D.us_locals1"], ["US_LOCALS1", "K32GW-LD.us_locals1"], ["US_LOCALS1", "K49MD-D.us_locals1"], ["US_LOCALS1", "KNSN-DT.us_locals1"]], "aliases": ["K17HB-D.us_locals1", "K23DT-D.us_locals1", "K32GW-LD.us_locals1", "K40MV-D.us_locals1", "K47HP-D.us_locals1", "K49MD-D.us_locals1", "KNSN-DT.us_locals1"]},
    "K17IG.us": {"display": "K17IG-D", "sources": [["US_LOCALS1", "K17IG-D.us_locals1"], ["US_LOCALS1", "K45KB-D.us_locals1"], ["US_LOCALS1", "KRDO-DT.us_locals1"]], "aliases": ["K17IG-D.us_locals1", "K45KB-D.us_locals1", "KRDO-DT.us_locals1"]},
    "K17IL.us": {"display": "K17IL-D", "sources": [["US_LOCALS1", "K17IL-D.us_locals1"], ["US_LOCALS1", "KYVE-DT.us_locals1"], ["US_LOCALS1", "KCTS-DT.us_locals1"]], "aliases": ["K17IL-D.us_locals1", "KCTS-DT.us_locals1", "KYVE-DT.us_locals1"]},
    "K17MJ.us": {"display": "K17MJ-D", "sources": [["US_LOCALS1", "K17MJ-D.us_locals1"]], "aliases": ["K17MJ-D.us_locals1"]},
    "K18CB.us": {"display": "K18CB-D", "sources": [["US_LOCALS1", "K18CB-D.us_locals1"], ["US_LOCALS1", "K15CR-D.us_locals1"], ["US_LOCALS1", "K14HC-D.us_locals1"], ["US_LOCALS1", "K16BP-D.us_locals1"], ["US_LOCALS1", "K28CW-D.us_locals1"], ["US_LOCALS1", "KUTP-DT.us_locals1"]], "aliases": ["K14HC-D.us_locals1", "K15CR-D.us_locals1", "K16BP-D.us_locals1", "K18CB-D.us_locals1", "K28CW-D.us_locals1", "KUTP-DT.us_locals1"]},
    "K18DD.us": {"display": "K18DD-D", "sources": [["US_LOCALS1", "K18DD-D.us_locals1"]], "aliases": ["K18DD-D.us_locals1"]},
    "K18KK.us": {"display": "K18KK-D", "sources": [["US_LOCALS1", "K18KK-D.us_locals1"], ["US_LOCALS1", "KQFX-LD.us_locals1"]], "aliases": ["K18KK-D.us_locals1", "KQFX-LD.us_locals1"]},
    "K18MB.us": {"display": "K18MB-D", "sources": [["US_LOCALS1", "K18MB-D.us_locals1"], ["US_LOCALS1", "KAWE-DT.us_locals1"], ["US_LOCALS1", "K42CU-D.us_locals1"], ["US_LOCALS1", "KAWB-DT.us_locals1"], ["US_LOCALS1", "K36KH-D.us_locals1"], ["US_LOCALS1", "W32EG-D.us_locals1"], ["US_LOCALS1", "K25MW-D.us_locals1"]], "aliases": ["K18MB-D.us_locals1", "K25MW-D.us_locals1", "K36KH-D.us_locals1", "K42CU-D.us_locals1", "KAWB-DT.us_locals1", "KAWE-DT.us_locals1", "W32EG-D.us_locals1"]},
    "K19FX.us": {"display": "K19FX-D", "sources": [["US_LOCALS1", "K19FX-D.us_locals1"], ["US_LOCALS1", "KSTF-DT.us_locals1"], ["US_LOCALS1", "KGWN-DT.us_locals1"]], "aliases": ["K19FX-D.us_locals1", "KGWN-DT.us_locals1", "KSTF-DT.us_locals1"]},
    "K19GA.us": {"display": "K19GA-D", "sources": [["US_LOCALS1", "K19GA-D.us_locals1"], ["US_LOCALS1", "K35JX-D.us_locals1"], ["US_LOCALS1", "KNVN-DT.us_locals1"]], "aliases": ["K19GA-D.us_locals1", "K35JX-D.us_locals1", "KNVN-DT.us_locals1"]},
    "K19GL.us": {"display": "K19GL-D", "sources": [["US_LOCALS1", "K19GL-D.us_locals1"], ["US_LOCALS1", "KIXE-DT.us_locals1"], ["US_LOCALS1", "K18IS-D.us_locals1"], ["US_LOCALS1", "K08OR-D.us_locals1"]], "aliases": ["K08OR-D.us_locals1", "K18IS-D.us_locals1", "K19GL-D.us_locals1", "KIXE-DT.us_locals1"]},
    "K19IS.us": {"display": "K19IS-D", "sources": [["US_LOCALS1", "K19IS-D.us_locals1"]], "aliases": ["K19IS-D.us_locals1"]},
    "K19JA.us": {"display": "K19JA-D", "sources": [["US_LOCALS1", "K19JA-D.us_locals1"]], "aliases": ["K19JA-D.us_locals1"]},
    "K19LI.us": {"display": "K19LI-D", "sources": [["US_LOCALS1", "K19LI-D.us_locals1"], ["US_LOCALS1", "W31DL-D.us_locals1"], ["US_LOCALS1", "WBPA-LD.us_locals1"]], "aliases": ["K19LI-D.us_locals1", "W31DL-D.us_locals1", "WBPA-LD.us_locals1"]},
    "K20HT.us": {"display": "K20HT-D", "sources": [["US_LOCALS1", "K20HT-D.us_locals1"], ["US_LOCALS1", "K50GG-D.us_locals1"], ["US_LOCALS1", "K51EH-D.us_locals1"], ["US_LOCALS1", "K35CR-D.us_locals1"], ["US_LOCALS1", "K33FS-D.us_locals1"], ["US_LOCALS1", "K15DS-D.us_locals1"], ["US_LOCALS1", "K35FO-D.us_locals1"], ["US_LOCALS1", "K21DE-D.us_locals1"], ["US_LOCALS1", "KPTV-DT.us_locals1"], ["US_LOCALS1", "K26NQ-D.us_locals1"], ["US_LOCALS1", "KUBN-LD.us_locals1"]], "aliases": ["K15DS-D.us_locals1", "K20HT-D.us_locals1", "K21DE-D.us_locals1", "K26NQ-D.us_locals1", "K33FS-D.us_locals1", "K35CR-D.us_locals1", "K35FO-D.us_locals1", "K50GG-D.us_locals1", "K51EH-D.us_locals1", "KPTV-DT.us_locals1", "KUBN-LD.us_locals1"]},
    "K20NR.us": {"display": "K20NR-D", "sources": [["US_LOCALS1", "K20NR-D.us_locals1"], ["US_LOCALS1", "KQDS-DT.us_locals1"], ["US_LOCALS1", "K15GT-D.us_locals1"]], "aliases": ["K15GT-D.us_locals1", "K20NR-D.us_locals1", "KQDS-DT.us_locals1"]},
    "K20NX.us": {"display": "K20NX-D", "sources": [["US_LOCALS1", "K20NX-D.us_locals1"], ["US_LOCALS1", "KGMB-DT.us_locals1"], ["US_LOCALS1", "K28NN-D.us_locals1"]], "aliases": ["K20NX-D.us_locals1", "K28NN-D.us_locals1", "KGMB-DT.us_locals1"]},
    "K21DG.us": {"display": "K21DG-D", "sources": [["US_LOCALS1", "K21DG-D.us_locals1"], ["US_LOCALS1", "CKVP-DT.us_locals1"], ["US_LOCALS1", "CHCJ-DT.us_locals1"]], "aliases": ["CHCJ-DT.us_locals1", "CKVP-DT.us_locals1", "K21DG-D.us_locals1"]},
    "K21EA.us": {"display": "K21EA-D", "sources": [["US_LOCALS1", "K21EA-D.us_locals1"], ["US_LOCALS1", "KASW-DT.us_locals1"], ["US_LOCALS1", "K34EE-D.us_locals1"], ["US_LOCALS1", "K34EF-D.us_locals1"]], "aliases": ["K21EA-D.us_locals1", "K34EE-D.us_locals1", "K34EF-D.us_locals1", "KASW-DT.us_locals1"]},
    "K21GN.us": {"display": "K21GN-D", "sources": [["US_LOCALS1", "K21GN-D.us_locals1"]], "aliases": ["K21GN-D.us_locals1"]},
    "K21IT.us": {"display": "K21IT-D", "sources": [["US_LOCALS1", "K21IT-D.us_locals1"], ["US_LOCALS1", "KOCO-DT.us_locals1"], ["US_LOCALS1", "K43KT-D.us_locals1"], ["US_LOCALS1", "K18HX-D.us_locals1"]], "aliases": ["K18HX-D.us_locals1", "K21IT-D.us_locals1", "K43KT-D.us_locals1", "KOCO-DT.us_locals1"]},
    "K21JK.us": {"display": "K21JK-D", "sources": [["US_LOCALS1", "K21JK-D.us_locals1"], ["US_LOCALS1", "KJCT-LD.us_locals1"], ["US_LOCALS1", "K39AF-D.us_locals1"], ["US_LOCALS1", "K35CH-D.us_locals1"], ["US_LOCALS1", "K28AD-D.us_locals1"]], "aliases": ["K21JK-D.us_locals1", "K28AD-D.us_locals1", "K35CH-D.us_locals1", "K39AF-D.us_locals1", "KJCT-LD.us_locals1"]},
    "K21JQ.us": {"display": "K21JQ-D", "sources": [["US_LOCALS1", "K21JQ-D.us_locals1"], ["US_LOCALS1", "K36EW-D.us_locals1"], ["US_LOCALS1", "K31KL-D.us_locals1"]], "aliases": ["K21JQ-D.us_locals1", "K31KL-D.us_locals1", "K36EW-D.us_locals1"]},
    "K21KF.us": {"display": "K21KF-D", "sources": [["US_LOCALS1", "K21KF-D.us_locals1"]], "aliases": ["K21KF-D.us_locals1"]},
    "K22EY.us": {"display": "K22EY-D", "sources": [["US_LOCALS1", "K22EY-D.us_locals1"], ["US_LOCALS1", "KFXF-LD.us_locals1"]], "aliases": ["K22EY-D.us_locals1", "KFXF-LD.us_locals1"]},
    "K22HO.us": {"display": "K22HO-D", "sources": [["US_LOCALS1", "K22HO-D.us_locals1"], ["US_LOCALS1", "K25EN-D.us_locals1"], ["US_LOCALS1", "K34KJ-D.us_locals1"], ["US_LOCALS1", "K50FW-D.us_locals1"], ["US_LOCALS1", "K36BX-D.us_locals1"], ["US_LOCALS1", "K49JE-D.us_locals1"], ["US_LOCALS1", "KOBI-DT.us_locals1"], ["US_LOCALS1", "KOTI-DT.us_locals1"], ["US_LOCALS1", "K32DY-D.us_locals1"], ["US_LOCALS1", "K07NR-D.us_locals1"], ["US_LOCALS1", "K08AK-D.us_locals1"], ["US_LOCALS1", "K39CL-D.us_locals1"]], "aliases": ["K07NR-D.us_locals1", "K08AK-D.us_locals1", "K22HO-D.us_locals1", "K25EN-D.us_locals1", "K32DY-D.us_locals1", "K34KJ-D.us_locals1", "K36BX-D.us_locals1", "K39CL-D.us_locals1", "K49JE-D.us_locals1", "K50FW-D.us_locals1", "KOBI-DT.us_locals1", "KOTI-DT.us_locals1"]},
    "K22IL.us": {"display": "K22IL-D", "sources": [["US_LOCALS1", "K22IL-D.us_locals1"], ["US_LOCALS1", "KTVZ-DT.us_locals1"], ["US_LOCALS1", "K27DO-D.us_locals1"], ["US_LOCALS1", "K30JT-D.us_locals1"]], "aliases": ["K22IL-D.us_locals1", "K27DO-D.us_locals1", "K30JT-D.us_locals1", "KTVZ-DT.us_locals1"]},
    "K22JA.us": {"display": "K22JA-D", "sources": [["US_LOCALS1", "K22JA-D.us_locals1"]], "aliases": ["K22JA-D.us_locals1"]},
    "K22JJ.us": {"display": "K22JJ-D", "sources": [["US_LOCALS1", "K22JJ-D.us_locals1"], ["US_LOCALS1", "K42AI-D.us_locals1"], ["US_LOCALS1", "K38CZ-D.us_locals1"], ["US_LOCALS1", "K29EL-D.us_locals1"], ["US_LOCALS1", "K07YV-D.us_locals1"], ["US_LOCALS1", "K34DC-D.us_locals1"], ["US_LOCALS1", "KOIN-DT.us_locals1"], ["US_LOCALS1", "K47LM-D.us_locals1"], ["US_LOCALS1", "K31CR-D.us_locals1"], ["US_LOCALS1", "K38KV-D.us_locals1"]], "aliases": ["K07YV-D.us_locals1", "K22JJ-D.us_locals1", "K29EL-D.us_locals1", "K31CR-D.us_locals1", "K34DC-D.us_locals1", "K38CZ-D.us_locals1", "K38KV-D.us_locals1", "K42AI-D.us_locals1", "K47LM-D.us_locals1", "KOIN-DT.us_locals1"]},
    "K22JN.us": {"display": "K22JN-D", "sources": [["US_LOCALS1", "K22JN-D.us_locals1"], ["US_LOCALS1", "K13AV-D.us_locals1"], ["US_LOCALS1", "WCSN-LD.us_locals1"], ["US_LOCALS1", "KUPT-LD.us_locals1"], ["US_LOCALS1", "WWYA-LD.us_locals1"]], "aliases": ["K13AV-D.us_locals1", "K22JN-D.us_locals1", "KUPT-LD.us_locals1", "WCSN-LD.us_locals1", "WWYA-LD.us_locals1"]},
    "K22KC.us": {"display": "K22KC-D", "sources": [["US_LOCALS1", "K22KC-D.us_locals1"], ["US_LOCALS1", "K18EL-D.us_locals1"], ["US_LOCALS1", "K13AAQ-D.us_locals1"], ["US_LOCALS1", "K38LZ-D.us_locals1"], ["US_LOCALS1", "K20DD-D.us_locals1"], ["US_LOCALS1", "K23DB-D.us_locals1"], ["US_LOCALS1", "KPDX-DT.us_locals1"]], "aliases": ["K13AAQ-D.us_locals1", "K18EL-D.us_locals1", "K20DD-D.us_locals1", "K22KC-D.us_locals1", "K23DB-D.us_locals1", "K38LZ-D.us_locals1", "KPDX-DT.us_locals1"]},
    "K22LZ.us": {"display": "K22LZ-D", "sources": [["US_LOCALS1", "K22LZ-D.us_locals1"], ["US_LOCALS1", "KAUT-DT.us_locals1"], ["US_LOCALS1", "K26NC-D.us_locals1"]], "aliases": ["K22LZ-D.us_locals1", "K26NC-D.us_locals1", "KAUT-DT.us_locals1"]},
    "K22NR.us": {"display": "K22NR-D", "sources": [["US_LOCALS1", "K22NR-D.us_locals1"]], "aliases": ["K22NR-D.us_locals1"]},
    "K24CH.us": {"display": "K24CH-D", "sources": [["US_LOCALS1", "K24CH-D.us_locals1"], ["US_LOCALS1", "K47NQ-D.us_locals1"], ["US_LOCALS1", "K45MB-D.us_locals1"], ["US_LOCALS1", "KUSA-DT.us_locals1"], ["US_LOCALS1", "K45HL-D.us_locals1"], ["US_LOCALS1", "K44FL-D.us_locals1"]], "aliases": ["K24CH-D.us_locals1", "K44FL-D.us_locals1", "K45HL-D.us_locals1", "K45MB-D.us_locals1", "K47NQ-D.us_locals1", "KUSA-DT.us_locals1"]},
    "K24HH.us": {"display": "K24HH-D", "sources": [["US_LOCALS1", "K24HH-D.us_locals1"], ["US_LOCALS1", "K20DN-D.us_locals1"]], "aliases": ["K20DN-D.us_locals1", "K24HH-D.us_locals1"]},
    "K25FR.us": {"display": "K25FR-D", "sources": [["US_LOCALS1", "K25FR-D.us_locals1"], ["US_LOCALS1", "K08IO-D.us_locals1"], ["US_LOCALS1", "K49BK-D.us_locals1"], ["US_LOCALS1", "K17HE-D.us_locals1"], ["US_LOCALS1", "K33ER-D.us_locals1"], ["US_LOCALS1", "KTVN-DT.us_locals1"], ["US_LOCALS1", "K36HA-D.us_locals1"], ["US_LOCALS1", "K32GK-D.us_locals1"], ["US_LOCALS1", "K06NY-D.us_locals1"]], "aliases": ["K06NY-D.us_locals1", "K08IO-D.us_locals1", "K17HE-D.us_locals1", "K25FR-D.us_locals1", "K32GK-D.us_locals1", "K33ER-D.us_locals1", "K36HA-D.us_locals1", "K49BK-D.us_locals1", "KTVN-DT.us_locals1"]},
    "K25JO.us": {"display": "K25JO-D", "sources": [["US_LOCALS1", "K25JO-D.us_locals1"], ["US_LOCALS1", "KJBO-LD.us_locals1"]], "aliases": ["K25JO-D.us_locals1", "KJBO-LD.us_locals1"]},
    "K25JS.us": {"display": "K25JS-D", "sources": [["US_LOCALS1", "K25JS-D.us_locals1"], ["US_LOCALS1", "K11CX-D.us_locals1"], ["US_LOCALS1", "K44AG-D.us_locals1"], ["US_LOCALS1", "K38KP-D.us_locals1"], ["US_LOCALS1", "K34AG-D.us_locals1"], ["US_LOCALS1", "K16HD-D.us_locals1"], ["US_LOCALS1", "K20JA-D.us_locals1"], ["US_LOCALS1", "K50CA-D.us_locals1"], ["US_LOCALS1", "K19GV-D.us_locals1"], ["US_LOCALS1", "K51BK-D.us_locals1"], ["US_LOCALS1", "K33JF-D.us_locals1"], ["US_LOCALS1", "K17IP-D.us_locals1"], ["US_LOCALS1", "K21HH-D.us_locals1"], ["US_LOCALS1", "K31JC-D.us_locals1"], ["US_LOCALS1", "K19EY-D.us_locals1"], ["US_LOCALS1", "K35GC-D.us_locals1"], ["US_LOCALS1", "K07DU-D.us_locals1"], ["US_LOCALS1", "K24MU-D.us_locals1"], ["US_LOCALS1", "K31FP-D.us_locals1"], ["US_LOCALS1", "K43GR-D.us_locals1"], ["US_LOCALS1", "K32DC-D.us_locals1"], ["US_LOCALS1", "K21JX-D.us_locals1"], ["US_LOCALS1", "K42HP-D.us_locals1"], ["US_LOCALS1", "K32FR-D.us_locals1"], ["US_LOCALS1", "K19HU-D.us_locals1"], ["US_LOCALS1", "K34CM-D.us_locals1"], ["US_LOCALS1", "K42GN-D.us_locals1"], ["US_LOCALS1", "K33DR-D.us_locals1"], ["US_LOCALS1", "K19GN-D.us_locals1"], ["US_LOCALS1", "K31IU-D.us_locals1"], ["US_LOCALS1", "K31FR-D.us_locals1"], ["US_LOCALS1", "K52KG-D.us_locals1"], ["US_LOCALS1", "K23KC-D.us_locals1"], ["US_LOCALS1", "K24HP-D.us_locals1"], ["US_LOCALS1", "K41KD-D.us_locals1"], ["US_LOCALS1", "KTVX-DT.us_locals1"], ["US_LOCALS1", "K30KM-D.us_locals1"], ["US_LOCALS1", "K21LC-D.us_locals1"], ["US_LOCALS1", "K30KF-D.us_locals1"], ["US_LOCALS1", "K43NO-D.us_locals1"], ["US_LOCALS1", "K28EA-D.us_locals1"], ["US_LOCALS1", "K40KE-D.us_locals1"], ["US_LOCALS1", "K51AH-D.us_locals1"], ["US_LOCALS1", "K10LM-D.us_locals1"], ["US_LOCALS1", "K20JE-D.us_locals1"], ["US_LOCALS1", "K47IS-D.us_locals1"], ["US_LOCALS1", "K31IS-D.us_locals1"], ["US_LOCALS1", "K11CQ-D.us_locals1"]], "aliases": ["K07DU-D.us_locals1", "K10LM-D.us_locals1", "K11CQ-D.us_locals1", "K11CX-D.us_locals1", "K16HD-D.us_locals1", "K17IP-D.us_locals1", "K19EY-D.us_locals1", "K19GN-D.us_locals1", "K19GV-D.us_locals1", "K19HU-D.us_locals1", "K20JA-D.us_locals1", "K20JE-D.us_locals1", "K21HH-D.us_locals1", "K21JX-D.us_locals1", "K21LC-D.us_locals1", "K23KC-D.us_locals1", "K24HP-D.us_locals1", "K24MU-D.us_locals1", "K25JS-D.us_locals1", "K28EA-D.us_locals1", "K30KF-D.us_locals1", "K30KM-D.us_locals1", "K31FP-D.us_locals1", "K31FR-D.us_locals1", "K31IS-D.us_locals1", "K31IU-D.us_locals1", "K31JC-D.us_locals1", "K32DC-D.us_locals1", "K32FR-D.us_locals1", "K33DR-D.us_locals1", "K33JF-D.us_locals1", "K34AG-D.us_locals1", "K34CM-D.us_locals1", "K35GC-D.us_locals1", "K38KP-D.us_locals1", "K40KE-D.us_locals1", "K41KD-D.us_locals1", "K42GN-D.us_locals1", "K42HP-D.us_locals1", "K43GR-D.us_locals1", "K43NO-D.us_locals1", "K44AG-D.us_locals1", "K47IS-D.us_locals1", "K50CA-D.us_locals1", "K51AH-D.us_locals1", "K51BK-D.us_locals1", "K52KG-D.us_locals1", "KTVX-DT.us_locals1"]},
    "K25LQ.us": {"display": "K25LQ-D", "sources": [["US_LOCALS1", "K25LQ-D.us_locals1"], ["US_LOCALS1", "K15HQ-D.us_locals1"], ["US_LOCALS1", "KSBI-DT.us_locals1"], ["US_LOCALS1", "K42IC-D.us_locals1"], ["US_LOCALS1", "K27JO-D.us_locals1"], ["US_LOCALS1", "K31JW-D.us_locals1"]], "aliases": ["K15HQ-D.us_locals1", "K25LQ-D.us_locals1", "K27JO-D.us_locals1", "K31JW-D.us_locals1", "K42IC-D.us_locals1", "KSBI-DT.us_locals1"]},
    "K25MZ.us": {"display": "K25MZ-D", "sources": [["US_LOCALS1", "K25MZ-D.us_locals1"], ["US_LOCALS1", "KTVH-DT.us_locals1"], ["US_LOCALS1", "K20BP-D.us_locals1"], ["US_LOCALS1", "K42DD-D.us_locals1"], ["US_LOCALS1", "KTGF-LD.us_locals1"]], "aliases": ["K20BP-D.us_locals1", "K25MZ-D.us_locals1", "K42DD-D.us_locals1", "KTGF-LD.us_locals1", "KTVH-DT.us_locals1"]},
    "K25PL.us": {"display": "K25PL-D", "sources": [["US_LOCALS1", "K25PL-D.us_locals1"], ["US_LOCALS1", "KNBC-DT.us_locals1"], ["US_LOCALS1", "K17HY-D.us_locals1"]], "aliases": ["K17HY-D.us_locals1", "K25PL-D.us_locals1", "KNBC-DT.us_locals1"]},
    "K26DB.us": {"display": "K26DB-D", "sources": [["US_LOCALS1", "K26DB-D.us_locals1"], ["US_LOCALS1", "K38GS-D.us_locals1"], ["US_LOCALS1", "K28CQ-D.us_locals1"], ["US_LOCALS1", "K45CV-D.us_locals1"], ["US_LOCALS1", "K18HH-D.us_locals1"], ["US_LOCALS1", "K28FT-D.us_locals1"], ["US_LOCALS1", "K32NK-D.us_locals1"], ["US_LOCALS1", "K44AJ-D.us_locals1"], ["US_LOCALS1", "KATU-DT.us_locals1"], ["US_LOCALS1", "K35LD-D.us_locals1"], ["US_LOCALS1", "K35GA-D.us_locals1"]], "aliases": ["K18HH-D.us_locals1", "K26DB-D.us_locals1", "K28CQ-D.us_locals1", "K28FT-D.us_locals1", "K32NK-D.us_locals1", "K35GA-D.us_locals1", "K35LD-D.us_locals1", "K38GS-D.us_locals1", "K44AJ-D.us_locals1", "K45CV-D.us_locals1", "KATU-DT.us_locals1"]},
    "K26GY.us": {"display": "K26GY-D", "sources": [["US_LOCALS1", "K26GY-D.us_locals1"]], "aliases": ["K26GY-D.us_locals1"]},
    "K26IT.us": {"display": "K26IT-D", "sources": [["US_LOCALS1", "K26IT-D.us_locals1"], ["US_LOCALS1", "K30JQ-D.us_locals1"], ["US_LOCALS1", "K26LH-D.us_locals1"], ["US_LOCALS1", "KZCO-LD.us_locals1"], ["US_LOCALS1", "KMGH-DT.us_locals1"], ["US_LOCALS1", "K50EE-D.us_locals1"]], "aliases": ["K26IT-D.us_locals1", "K26LH-D.us_locals1", "K30JQ-D.us_locals1", "K50EE-D.us_locals1", "KMGH-DT.us_locals1", "KZCO-LD.us_locals1"]},
    "K26NS.us": {"display": "K26NS-D", "sources": [["US_LOCALS1", "K26NS-D.us_locals1"], ["US_LOCALS1", "KUMV-DT.us_locals1"], ["US_LOCALS1", "K11IA-D.us_locals1"], ["US_LOCALS1", "KQCD-DT.us_locals1"], ["US_LOCALS1", "KMOT-DT.us_locals1"]], "aliases": ["K11IA-D.us_locals1", "K26NS-D.us_locals1", "KMOT-DT.us_locals1", "KQCD-DT.us_locals1", "KUMV-DT.us_locals1"]},
    "K27AI.us": {"display": "K27AI-D", "sources": [["US_LOCALS1", "K27AI-D.us_locals1"], ["US_LOCALS1", "KTUU-DT.us_locals1"], ["US_LOCALS1", "K08PN-D.us_locals1"], ["US_LOCALS1", "K10NC-D.us_locals1"], ["US_LOCALS1", "KATH-LD.us_locals1"]], "aliases": ["K08PN-D.us_locals1", "K10NC-D.us_locals1", "K27AI-D.us_locals1", "KATH-LD.us_locals1", "KTUU-DT.us_locals1"]},
    "K27GM.us": {"display": "K27GM-D", "sources": [["US_LOCALS1", "K27GM-D.us_locals1"], ["US_LOCALS1", "K15GO-D.us_locals1"], ["US_LOCALS1", "K11WT-D.us_locals1"], ["US_LOCALS1", "K35GW-D.us_locals1"], ["US_LOCALS1", "KIPT-DT.us_locals1"], ["US_LOCALS1", "K14IC-D.us_locals1"], ["US_LOCALS1", "KISU-DT.us_locals1"], ["US_LOCALS1", "K43JD-D.us_locals1"], ["US_LOCALS1", "KAID-DT.us_locals1"], ["US_LOCALS1", "K23BV-D.us_locals1"]], "aliases": ["K11WT-D.us_locals1", "K14IC-D.us_locals1", "K15GO-D.us_locals1", "K23BV-D.us_locals1", "K27GM-D.us_locals1", "K35GW-D.us_locals1", "K43JD-D.us_locals1", "KAID-DT.us_locals1", "KIPT-DT.us_locals1", "KISU-DT.us_locals1"]},
    "K27LZ.us": {"display": "K27LZ-D", "sources": [["US_LOCALS1", "K27LZ-D.us_locals1"], ["US_LOCALS1", "KWYF-LD.us_locals1"], ["US_LOCALS1", "KFNR-DT.us_locals1"], ["US_LOCALS1", "KFNB-DT.us_locals1"], ["US_LOCALS1", "KFNE-DT.us_locals1"], ["US_LOCALS1", "K09YH-D.us_locals1"], ["US_LOCALS1", "KLWY-DT.us_locals1"]], "aliases": ["K09YH-D.us_locals1", "K27LZ-D.us_locals1", "KFNB-DT.us_locals1", "KFNE-DT.us_locals1", "KFNR-DT.us_locals1", "KLWY-DT.us_locals1", "KWYF-LD.us_locals1"]},
    "K27NB.us": {"display": "K27NB-D", "sources": [["US_LOCALS1", "K27NB-D.us_locals1"]], "aliases": ["K27NB-D.us_locals1"]},
    "K27NX.us": {"display": "K27NX-D", "sources": [["US_LOCALS1", "K27NX-D.us_locals1"], ["US_LOCALS1", "KTLA-DT.us_locals1"]], "aliases": ["K27NX-D.us_locals1", "KTLA-DT.us_locals1"]},
    "K27OJ.us": {"display": "K27OJ-D", "sources": [["US_LOCALS1", "K27OJ-D.us_locals1"]], "aliases": ["K27OJ-D.us_locals1"]},
    "K28HI.us": {"display": "K28HI-D", "sources": [["US_LOCALS1", "K28HI-D.us_locals1"]], "aliases": ["K28HI-D.us_locals1"]},
    "K28IT.us": {"display": "K28IT-D", "sources": [["US_LOCALS1", "K28IT-D.us_locals1"]], "aliases": ["K28IT-D.us_locals1"]},
    "K28LG.us": {"display": "K28LG-D", "sources": [["US_LOCALS1", "K28LG-D.us_locals1"], ["US_LOCALS1", "K09XK-D.us_locals1"], ["US_LOCALS1", "K43MU-D.us_locals1"], ["US_LOCALS1", "KTVQ-DT.us_locals1"], ["US_LOCALS1", "K41MZ-D.us_locals1"], ["US_LOCALS1", "K12RA-D.us_locals1"], ["US_LOCALS1", "K43LY-D.us_locals1"]], "aliases": ["K09XK-D.us_locals1", "K12RA-D.us_locals1", "K28LG-D.us_locals1", "K41MZ-D.us_locals1", "K43LY-D.us_locals1", "K43MU-D.us_locals1", "KTVQ-DT.us_locals1"]},
    "K28MA.us": {"display": "K28MA-D", "sources": [["US_LOCALS1", "K28MA-D.us_locals1"], ["US_LOCALS1", "KXJB-LD.us_locals1"], ["US_LOCALS1", "K30LR-D.us_locals1"]], "aliases": ["K28MA-D.us_locals1", "K30LR-D.us_locals1", "KXJB-LD.us_locals1"]},
    "K28MK.us": {"display": "K28MK-D", "sources": [["US_LOCALS1", "K28MK-D.us_locals1"], ["US_LOCALS1", "K46LY-D.us_locals1"], ["US_LOCALS1", "KHMT-DT.us_locals1"]], "aliases": ["K28MK-D.us_locals1", "K46LY-D.us_locals1", "KHMT-DT.us_locals1"]},
    "K29CK.us": {"display": "K29CK-D", "sources": [["US_LOCALS1", "K29CK-D.us_locals1"], ["US_LOCALS1", "KFCT-DT.us_locals1"], ["US_LOCALS1", "K44GQ-D.us_locals1"], ["US_LOCALS1", "K25MR-D.us_locals1"], ["US_LOCALS1", "K12EK-D.us_locals1"], ["US_LOCALS1", "K10PR-D.us_locals1"], ["US_LOCALS1", "K21HF-D.us_locals1"], ["US_LOCALS1", "K33HY-D.us_locals1"], ["US_LOCALS1", "KDVR-DT.us_locals1"], ["US_LOCALS1", "K48DQ-D.us_locals1"], ["US_LOCALS1", "K18GD-D.us_locals1"]], "aliases": ["K10PR-D.us_locals1", "K12EK-D.us_locals1", "K18GD-D.us_locals1", "K21HF-D.us_locals1", "K25MR-D.us_locals1", "K29CK-D.us_locals1", "K33HY-D.us_locals1", "K44GQ-D.us_locals1", "K48DQ-D.us_locals1", "KDVR-DT.us_locals1", "KFCT-DT.us_locals1"]},
    "K29HG.us": {"display": "K29HG-D", "sources": [["US_LOCALS1", "K29HG-D.us_locals1"], ["US_LOCALS1", "K27KP-D.us_locals1"], ["US_LOCALS1", "K13RV-D.us_locals1"], ["US_LOCALS1", "K22IK-D.us_locals1"], ["US_LOCALS1", "K21JC-D.us_locals1"], ["US_LOCALS1", "KIFI-DT.us_locals1"], ["US_LOCALS1", "K16IX-D.us_locals1"], ["US_LOCALS1", "K24HU-D.us_locals1"], ["US_LOCALS1", "K20KU-D.us_locals1"]], "aliases": ["K13RV-D.us_locals1", "K16IX-D.us_locals1", "K20KU-D.us_locals1", "K21JC-D.us_locals1", "K22IK-D.us_locals1", "K24HU-D.us_locals1", "K27KP-D.us_locals1", "K29HG-D.us_locals1", "KIFI-DT.us_locals1"]},
    "K29HT.us": {"display": "K29HT-D", "sources": [["US_LOCALS1", "K29HT-D.us_locals1"], ["US_LOCALS1", "KCOP-DT.us_locals1"], ["US_LOCALS1", "K48AD-D.us_locals1"], ["US_LOCALS1", "K33ID-D.us_locals1"]], "aliases": ["K29HT-D.us_locals1", "K33ID-D.us_locals1", "K48AD-D.us_locals1", "KCOP-DT.us_locals1"]},
    "K29HW.us": {"display": "K29HW-D", "sources": [["US_LOCALS1", "K29HW-D.us_locals1"]], "aliases": ["K29HW-D.us_locals1"]},
    "K29JW.us": {"display": "K29JW-D", "sources": [["US_LOCALS1", "K29JW-D.us_locals1"], ["US_LOCALS1", "KZCS-LD.us_locals1"], ["US_LOCALS1", "KTTA-LD.us_locals1"], ["US_LOCALS1", "K17JV-D.us_locals1"]], "aliases": ["K17JV-D.us_locals1", "K29JW-D.us_locals1", "KTTA-LD.us_locals1", "KZCS-LD.us_locals1"]},
    "K29LR.us": {"display": "K29LR-D", "sources": [["US_LOCALS1", "K29LR-D.us_locals1"]], "aliases": ["K29LR-D.us_locals1"]},
    "K30AE.us": {"display": "K30AE-D", "sources": [["US_LOCALS1", "K30AE-D.us_locals1"], ["US_LOCALS1", "K28NU-D.us_locals1"], ["US_LOCALS1", "KWET-DT.us_locals1"], ["US_LOCALS1", "K36KE-D.us_locals1"], ["US_LOCALS1", "K22MT-D.us_locals1"], ["US_LOCALS1", "K28NV-D.us_locals1"], ["US_LOCALS1", "K34IN-D.us_locals1"], ["US_LOCALS1", "K36AB-D.us_locals1"], ["US_LOCALS1", "KOED-DT.us_locals1"], ["US_LOCALS1", "KOET-DT.us_locals1"], ["US_LOCALS1", "K27MV-D.us_locals1"], ["US_LOCALS1", "KETA-DT.us_locals1"], ["US_LOCALS1", "K18IZ-D.us_locals1"], ["US_LOCALS1", "K19AA-D.us_locals1"], ["US_LOCALS1", "K15AA-D.us_locals1"], ["US_LOCALS1", "K16AB-D.us_locals1"], ["US_LOCALS1", "K20MH-D.us_locals1"], ["US_LOCALS1", "K20IT-D.us_locals1"]], "aliases": ["K15AA-D.us_locals1", "K16AB-D.us_locals1", "K18IZ-D.us_locals1", "K19AA-D.us_locals1", "K20IT-D.us_locals1", "K20MH-D.us_locals1", "K22MT-D.us_locals1", "K27MV-D.us_locals1", "K28NU-D.us_locals1", "K28NV-D.us_locals1", "K30AE-D.us_locals1", "K34IN-D.us_locals1", "K36AB-D.us_locals1", "K36KE-D.us_locals1", "KETA-DT.us_locals1", "KOED-DT.us_locals1", "KOET-DT.us_locals1", "KWET-DT.us_locals1"]},
    "K30AL.us": {"display": "K30AL-D", "sources": [["US_LOCALS1", "K30AL-D.us_locals1"], ["US_LOCALS1", "KTWU-DT.us_locals1"]], "aliases": ["K30AL-D.us_locals1", "KTWU-DT.us_locals1"]},
    "K30BP.us": {"display": "K30BP-D", "sources": [["US_LOCALS1", "K30BP-D.us_locals1"], ["US_LOCALS1", "KMEG-DT.us_locals1"]], "aliases": ["K30BP-D.us_locals1", "KMEG-DT.us_locals1"]},
    "K30FZ.us": {"display": "K30FZ-D", "sources": [["US_LOCALS1", "K30FZ-D.us_locals1"], ["US_LOCALS1", "K43MY-D.us_locals1"], ["US_LOCALS1", "WFTC-DT.us_locals1"]], "aliases": ["K30FZ-D.us_locals1", "K43MY-D.us_locals1", "WFTC-DT.us_locals1"]},
    "K30LL.us": {"display": "K30LL-D", "sources": [["US_LOCALS1", "K30LL-D.us_locals1"], ["US_LOCALS1", "K19KV-D.us_locals1"], ["US_LOCALS1", "K31HY-D.us_locals1"], ["US_LOCALS1", "KNXV-DT.us_locals1"], ["US_LOCALS1", "K24KS-D.us_locals1"], ["US_LOCALS1", "K44DK-D.us_locals1"], ["US_LOCALS1", "K33NZ-D.us_locals1"], ["US_LOCALS1", "K39FV-D.us_locals1"], ["US_LOCALS1", "K27DA-D.us_locals1"]], "aliases": ["K19KV-D.us_locals1", "K24KS-D.us_locals1", "K27DA-D.us_locals1", "K30LL-D.us_locals1", "K31HY-D.us_locals1", "K33NZ-D.us_locals1", "K39FV-D.us_locals1", "K44DK-D.us_locals1", "KNXV-DT.us_locals1"]},
    "K30MG.us": {"display": "K30MG-D", "sources": [["US_LOCALS1", "K30MG-D.us_locals1"], ["US_LOCALS1", "KYOU-DT.us_locals1"]], "aliases": ["K30MG-D.us_locals1", "KYOU-DT.us_locals1"]},
    "K30QC.us": {"display": "K30QC-D", "sources": [["US_LOCALS1", "K30QC-D.us_locals1"], ["US_LOCALS1", "KABC-DT.us_locals1"]], "aliases": ["K30QC-D.us_locals1", "KABC-DT.us_locals1"]},
    "K31FV.us": {"display": "K31FV-D", "sources": [["US_LOCALS1", "K31FV-D.us_locals1"], ["US_LOCALS1", "K35HB-D.us_locals1"], ["US_LOCALS1", "KBIM-DT.us_locals1"], ["US_LOCALS1", "K29HR-D.us_locals1"], ["US_LOCALS1", "K49FX-D.us_locals1"], ["US_LOCALS1", "K16BZ-D.us_locals1"], ["US_LOCALS1", "K45GD-D.us_locals1"], ["US_LOCALS1", "K30KU-D.us_locals1"], ["US_LOCALS1", "KREZ-DT.us_locals1"], ["US_LOCALS1", "K21FD-D.us_locals1"], ["US_LOCALS1", "KRQE-DT.us_locals1"], ["US_LOCALS1", "K25HV-D.us_locals1"]], "aliases": ["K16BZ-D.us_locals1", "K21FD-D.us_locals1", "K25HV-D.us_locals1", "K29HR-D.us_locals1", "K30KU-D.us_locals1", "K31FV-D.us_locals1", "K35HB-D.us_locals1", "K45GD-D.us_locals1", "K49FX-D.us_locals1", "KBIM-DT.us_locals1", "KREZ-DT.us_locals1", "KRQE-DT.us_locals1"]},
    "K31GK.us": {"display": "K31GK-D", "sources": [["US_LOCALS1", "K31GK-D.us_locals1"], ["US_LOCALS1", "KQET-DT.us_locals1"], ["US_LOCALS1", "KQED-DT.us_locals1"]], "aliases": ["K31GK-D.us_locals1", "KQED-DT.us_locals1", "KQET-DT.us_locals1"]},
    "K31IV.us": {"display": "K31IV-D", "sources": [["US_LOCALS1", "K31IV-D.us_locals1"], ["US_LOCALS1", "KKTV-DT.us_locals1"]], "aliases": ["K31IV-D.us_locals1", "KKTV-DT.us_locals1"]},
    "K31KE.us": {"display": "K31KE-D", "sources": [["US_LOCALS1", "K31KE-D.us_locals1"], ["US_LOCALS1", "KEYT-DT.us_locals1"]], "aliases": ["K31KE-D.us_locals1", "KEYT-DT.us_locals1"]},
    "K31KV.us": {"display": "K31KV-D", "sources": [["US_LOCALS1", "K31KV-D.us_locals1"]], "aliases": ["K31KV-D.us_locals1"]},
    "K31MD.us": {"display": "K31MD-D", "sources": [["US_LOCALS1", "K31MD-D.us_locals1"], ["US_LOCALS1", "K09QH-D.us_locals1"], ["US_LOCALS1", "KTBY-DT.us_locals1"]], "aliases": ["K09QH-D.us_locals1", "K31MD-D.us_locals1", "KTBY-DT.us_locals1"]},
    "K31NT.us": {"display": "K31NT-D", "sources": [["US_LOCALS1", "K31NT-D.us_locals1"], ["US_LOCALS1", "K19CV-D.us_locals1"], ["US_LOCALS1", "K27FI-D.us_locals1"], ["US_LOCALS1", "K23FO-D.us_locals1"], ["US_LOCALS1", "K30DK-D.us_locals1"], ["US_LOCALS1", "K33KC-D.us_locals1"], ["US_LOCALS1", "K51KT-D.us_locals1"], ["US_LOCALS1", "K34JZ-D.us_locals1"], ["US_LOCALS1", "K34JX-D.us_locals1"], ["US_LOCALS1", "K48IF-D.us_locals1"], ["US_LOCALS1", "K21HX-D.us_locals1"], ["US_LOCALS1", "KMSP-DT.us_locals1"], ["US_LOCALS1", "K30AF-D.us_locals1"], ["US_LOCALS1", "K50HZ-D.us_locals1"], ["US_LOCALS1", "K16CG-D.us_locals1"], ["US_LOCALS1", "K49CU-D.us_locals1"], ["US_LOCALS1", "KFTC-DT.us_locals1"]], "aliases": ["K16CG-D.us_locals1", "K19CV-D.us_locals1", "K21HX-D.us_locals1", "K23FO-D.us_locals1", "K27FI-D.us_locals1", "K30AF-D.us_locals1", "K30DK-D.us_locals1", "K31NT-D.us_locals1", "K33KC-D.us_locals1", "K34JX-D.us_locals1", "K34JZ-D.us_locals1", "K48IF-D.us_locals1", "K49CU-D.us_locals1", "K50HZ-D.us_locals1", "K51KT-D.us_locals1", "KFTC-DT.us_locals1", "KMSP-DT.us_locals1"]},
    "K32EU.us": {"display": "K32EU-D", "sources": [["US_LOCALS1", "K32EU-D.us_locals1"], ["US_LOCALS1", "K49KV-D.us_locals1"], ["US_LOCALS1", "K29EG-D.us_locals1"], ["US_LOCALS1", "KSPS-DT.us_locals1"], ["US_LOCALS1", "K29AA-D.us_locals1"], ["US_LOCALS1", "K05GL-D.us_locals1"], ["US_LOCALS1", "K49LX-D.us_locals1"], ["US_LOCALS1", "K24JN-D.us_locals1"], ["US_LOCALS1", "K17KR-D.us_locals1"], ["US_LOCALS1", "K26LJ-D.us_locals1"], ["US_LOCALS1", "K30MJ-D.us_locals1"], ["US_LOCALS1", "K08PR-D.us_locals1"], ["US_LOCALS1", "K31DS-D.us_locals1"], ["US_LOCALS1", "K41IW-D.us_locals1"], ["US_LOCALS1", "K51LP-D.us_locals1"], ["US_LOCALS1", "K32HA-D.us_locals1"]], "aliases": ["K05GL-D.us_locals1", "K08PR-D.us_locals1", "K17KR-D.us_locals1", "K24JN-D.us_locals1", "K26LJ-D.us_locals1", "K29AA-D.us_locals1", "K29EG-D.us_locals1", "K30MJ-D.us_locals1", "K31DS-D.us_locals1", "K32EU-D.us_locals1", "K32HA-D.us_locals1", "K41IW-D.us_locals1", "K49KV-D.us_locals1", "K49LX-D.us_locals1", "K51LP-D.us_locals1", "KSPS-DT.us_locals1"]},
    "K32IC.us": {"display": "K32IC-D", "sources": [["US_LOCALS1", "K32IC-D.us_locals1"], ["US_LOCALS1", "K33HG-D.us_locals1"], ["US_LOCALS1", "KJTL-DT.us_locals1"]], "aliases": ["K32IC-D.us_locals1", "K33HG-D.us_locals1", "KJTL-DT.us_locals1"]},
    "K32IG.us": {"display": "K32IG-D", "sources": [["US_LOCALS1", "K32IG-D.us_locals1"], ["US_LOCALS1", "KNDU-DT.us_locals1"], ["US_LOCALS1", "KNDO-DT.us_locals1"]], "aliases": ["K32IG-D.us_locals1", "KNDO-DT.us_locals1", "KNDU-DT.us_locals1"]},
    "K32LT.us": {"display": "K32LT-D", "sources": [["US_LOCALS1", "K32LT-D.us_locals1"], ["US_LOCALS1", "KPMR-DT.us_locals1"]], "aliases": ["K32LT-D.us_locals1", "KPMR-DT.us_locals1"]},
    "K33HX.us": {"display": "K33HX-D", "sources": [["US_LOCALS1", "K33HX-D.us_locals1"], ["US_LOCALS1", "K31LB-D.us_locals1"], ["US_LOCALS1", "K22JG-D.us_locals1"], ["US_LOCALS1", "K19DU-D.us_locals1"], ["US_LOCALS1", "K45GM-D.us_locals1"], ["US_LOCALS1", "K44DU-D.us_locals1"], ["US_LOCALS1", "K21DY-D.us_locals1"], ["US_LOCALS1", "K05JU-D.us_locals1"], ["US_LOCALS1", "K18LD-D.us_locals1"], ["US_LOCALS1", "K23GR-D.us_locals1"], ["US_LOCALS1", "K17DM-D.us_locals1"], ["US_LOCALS1", "K45LI-D.us_locals1"], ["US_LOCALS1", "K51GG-D.us_locals1"], ["US_LOCALS1", "K24CY-D.us_locals1"], ["US_LOCALS1", "K16EW-D.us_locals1"], ["US_LOCALS1", "K44DR-D.us_locals1"], ["US_LOCALS1", "K19FZ-D.us_locals1"], ["US_LOCALS1", "K39IS-D.us_locals1"], ["US_LOCALS1", "K18ET-D.us_locals1"], ["US_LOCALS1", "K38MF-D.us_locals1"], ["US_LOCALS1", "K23FK-D.us_locals1"], ["US_LOCALS1", "K07UY-D.us_locals1"], ["US_LOCALS1", "K42IW-D.us_locals1"], ["US_LOCALS1", "K44JU-D.us_locals1"], ["US_LOCALS1", "KJZZ-DT.us_locals1"], ["US_LOCALS1", "K50HL-D.us_locals1"], ["US_LOCALS1", "K22GW-D.us_locals1"], ["US_LOCALS1", "K42EX-D.us_locals1"], ["US_LOCALS1", "K36JW-D.us_locals1"], ["US_LOCALS1", "K46KK-D.us_locals1"], ["US_LOCALS1", "K31KC-D.us_locals1"], ["US_LOCALS1", "K39FQ-D.us_locals1"], ["US_LOCALS1", "K29II-D.us_locals1"]], "aliases": ["K05JU-D.us_locals1", "K07UY-D.us_locals1", "K16EW-D.us_locals1", "K17DM-D.us_locals1", "K18ET-D.us_locals1", "K18LD-D.us_locals1", "K19DU-D.us_locals1", "K19FZ-D.us_locals1", "K21DY-D.us_locals1", "K22GW-D.us_locals1", "K22JG-D.us_locals1", "K23FK-D.us_locals1", "K23GR-D.us_locals1", "K24CY-D.us_locals1", "K29II-D.us_locals1", "K31KC-D.us_locals1", "K31LB-D.us_locals1", "K33HX-D.us_locals1", "K36JW-D.us_locals1", "K38MF-D.us_locals1", "K39FQ-D.us_locals1", "K39IS-D.us_locals1", "K42EX-D.us_locals1", "K42IW-D.us_locals1", "K44DR-D.us_locals1", "K44DU-D.us_locals1", "K44JU-D.us_locals1", "K45GM-D.us_locals1", "K45LI-D.us_locals1", "K46KK-D.us_locals1", "K50HL-D.us_locals1", "K51GG-D.us_locals1", "KJZZ-DT.us_locals1"]},
    "K33IB.us": {"display": "K33IB-D", "sources": [["US_LOCALS1", "K33IB-D.us_locals1"], ["US_LOCALS1", "K17CA-D.us_locals1"], ["US_LOCALS1", "KRXI-LD.us_locals1"], ["US_LOCALS1", "K46HL-D.us_locals1"], ["US_LOCALS1", "K23FR-D.us_locals1"], ["US_LOCALS1", "K17DT-D.us_locals1"], ["US_LOCALS1", "K33GB-D.us_locals1"], ["US_LOCALS1", "K18GT-D.us_locals1"], ["US_LOCALS1", "K29JM-D.us_locals1"], ["US_LOCALS1", "K48LA-D.us_locals1"], ["US_LOCALS1", "KRXI-DT.us_locals1"]], "aliases": ["K17CA-D.us_locals1", "K17DT-D.us_locals1", "K18GT-D.us_locals1", "K23FR-D.us_locals1", "K29JM-D.us_locals1", "K33GB-D.us_locals1", "K33IB-D.us_locals1", "K46HL-D.us_locals1", "K48LA-D.us_locals1", "KRXI-DT.us_locals1", "KRXI-LD.us_locals1"]},
    "K33MI.us": {"display": "K33MI-D", "sources": [["US_LOCALS1", "K33MI-D.us_locals1"], ["US_LOCALS1", "KDLT-DT.us_locals1"], ["US_LOCALS1", "K27NF-D.us_locals1"], ["US_LOCALS1", "K46MX-D.us_locals1"], ["US_LOCALS1", "K42FI-D.us_locals1"], ["US_LOCALS1", "K27HJ-D.us_locals1"], ["US_LOCALS1", "KDLV-DT.us_locals1"], ["US_LOCALS1", "K33GX-D.us_locals1"]], "aliases": ["K27HJ-D.us_locals1", "K27NF-D.us_locals1", "K33GX-D.us_locals1", "K33MI-D.us_locals1", "K42FI-D.us_locals1", "K46MX-D.us_locals1", "KDLT-DT.us_locals1", "KDLV-DT.us_locals1"]},
    "K33OT.us": {"display": "K33OT-D", "sources": [["US_LOCALS1", "K33OT-D.us_locals1"], ["US_LOCALS1", "K31PG-D.us_locals1"], ["US_LOCALS1", "K35IZ-D.us_locals1"], ["US_LOCALS1", "K33LB-D.us_locals1"], ["US_LOCALS1", "KCCW-DT.us_locals1"], ["US_LOCALS1", "K18IR-D.us_locals1"], ["US_LOCALS1", "WCCO-DT.us_locals1"], ["US_LOCALS1", "K33DB-D.us_locals1"]], "aliases": ["K18IR-D.us_locals1", "K31PG-D.us_locals1", "K33DB-D.us_locals1", "K33LB-D.us_locals1", "K33OT-D.us_locals1", "K35IZ-D.us_locals1", "KCCW-DT.us_locals1", "WCCO-DT.us_locals1"]},
    "K33QG.us": {"display": "K33QG-D", "sources": [["US_LOCALS1", "K33QG-D.us_locals1"]], "aliases": ["K33QG-D.us_locals1"]},
    "K34HO.us": {"display": "K34HO-D", "sources": [["US_LOCALS1", "K34HO-D.us_locals1"]], "aliases": ["K34HO-D.us_locals1"]},
    "K34ME.us": {"display": "K34ME-D", "sources": [["US_LOCALS1", "K34ME-D.us_locals1"], ["US_LOCALS1", "K02JO-D.us_locals1"], ["US_LOCALS1", "K50LG-D.us_locals1"], ["US_LOCALS1", "K19BU-D.us_locals1"], ["US_LOCALS1", "KVVU-DT.us_locals1"], ["US_LOCALS1", "K28EU-D.us_locals1"], ["US_LOCALS1", "K18IP-D.us_locals1"]], "aliases": ["K02JO-D.us_locals1", "K18IP-D.us_locals1", "K19BU-D.us_locals1", "K28EU-D.us_locals1", "K34ME-D.us_locals1", "K50LG-D.us_locals1", "KVVU-DT.us_locals1"]},
    "K34MF.us": {"display": "K34MF-D", "sources": [["US_LOCALS1", "K34MF-D.us_locals1"]], "aliases": ["K34MF-D.us_locals1"]},
    "K35DG.us": {"display": "K35DG-D", "sources": [["US_LOCALS1", "K35DG-D.us_locals1"]], "aliases": ["K35DG-D.us_locals1"]},
    "K35MW.us": {"display": "K35MW-D", "sources": [["US_LOCALS1", "K35MW-D.us_locals1"], ["US_LOCALS1", "KNBN-DT.us_locals1"]], "aliases": ["K35MW-D.us_locals1", "KNBN-DT.us_locals1"]},
    "K36AE.us": {"display": "K36AE-D", "sources": [["US_LOCALS1", "K36AE-D.us_locals1"], ["US_LOCALS1", "K39FC-D.us_locals1"], ["US_LOCALS1", "K25OM-D.us_locals1"], ["US_LOCALS1", "K17BN-D.us_locals1"], ["US_LOCALS1", "K48GI-D.us_locals1"], ["US_LOCALS1", "KSAZ-DT.us_locals1"], ["US_LOCALS1", "K26NG-D.us_locals1"], ["US_LOCALS1", "K31NE-D.us_locals1"], ["US_LOCALS1", "K31EA-D.us_locals1"], ["US_LOCALS1", "K22JD-D.us_locals1"], ["US_LOCALS1", "K22NK-D.us_locals1"], ["US_LOCALS1", "K29LO-D.us_locals1"], ["US_LOCALS1", "K07OJ-D.us_locals1"]], "aliases": ["K07OJ-D.us_locals1", "K17BN-D.us_locals1", "K22JD-D.us_locals1", "K22NK-D.us_locals1", "K25OM-D.us_locals1", "K26NG-D.us_locals1", "K29LO-D.us_locals1", "K31EA-D.us_locals1", "K31NE-D.us_locals1", "K36AE-D.us_locals1", "K39FC-D.us_locals1", "K48GI-D.us_locals1", "KSAZ-DT.us_locals1"]},
    "K36BQ.us": {"display": "K36BQ-D", "sources": [["US_LOCALS1", "K36BQ-D.us_locals1"], ["US_LOCALS1", "K30JC-D.us_locals1"], ["US_LOCALS1", "K44JR-D.us_locals1"], ["US_LOCALS1", "KTNV-DT.us_locals1"], ["US_LOCALS1", "K04HF-D.us_locals1"]], "aliases": ["K04HF-D.us_locals1", "K30JC-D.us_locals1", "K36BQ-D.us_locals1", "K44JR-D.us_locals1", "KTNV-DT.us_locals1"]},
    "K36DK.us": {"display": "K36DK-D", "sources": [["US_LOCALS1", "K36DK-D.us_locals1"]], "aliases": ["K36DK-D.us_locals1"]},
    "K36FG.us": {"display": "K36FG-D", "sources": [["US_LOCALS1", "K36FG-D.us_locals1"], ["US_LOCALS1", "K18FR-D.us_locals1"], ["US_LOCALS1", "K11VI-D.us_locals1"], ["US_LOCALS1", "K24FH-D.us_locals1"], ["US_LOCALS1", "K50FX-D.us_locals1"], ["US_LOCALS1", "KTVR-DT.us_locals1"], ["US_LOCALS1", "K19BK-D.us_locals1"], ["US_LOCALS1", "K31HZ-D.us_locals1"], ["US_LOCALS1", "K19EI-D.us_locals1"], ["US_LOCALS1", "KOAB-DT.us_locals1"], ["US_LOCALS1", "KOAC-DT.us_locals1"], ["US_LOCALS1", "K32HF-D.us_locals1"], ["US_LOCALS1", "KOPB-LD.us_locals1"], ["US_LOCALS1", "K23GK-D.us_locals1"], ["US_LOCALS1", "KOPB-DT.us_locals1"], ["US_LOCALS1", "K42IT-D.us_locals1"], ["US_LOCALS1", "K15DY-D.us_locals1"], ["US_LOCALS1", "K51GJ-D.us_locals1"], ["US_LOCALS1", "K20IV-D.us_locals1"], ["US_LOCALS1", "K08LG-D.us_locals1"], ["US_LOCALS1", "KEPB-DT.us_locals1"], ["US_LOCALS1", "K20IR-D.us_locals1"], ["US_LOCALS1", "K16IE-D.us_locals1"], ["US_LOCALS1", "K23KD-D.us_locals1"]], "aliases": ["K08LG-D.us_locals1", "K11VI-D.us_locals1", "K15DY-D.us_locals1", "K16IE-D.us_locals1", "K18FR-D.us_locals1", "K19BK-D.us_locals1", "K19EI-D.us_locals1", "K20IR-D.us_locals1", "K20IV-D.us_locals1", "K23GK-D.us_locals1", "K23KD-D.us_locals1", "K24FH-D.us_locals1", "K31HZ-D.us_locals1", "K32HF-D.us_locals1", "K36FG-D.us_locals1", "K42IT-D.us_locals1", "K50FX-D.us_locals1", "K51GJ-D.us_locals1", "KEPB-DT.us_locals1", "KOAB-DT.us_locals1", "KOAC-DT.us_locals1", "KOPB-DT.us_locals1", "KOPB-LD.us_locals1", "KTVR-DT.us_locals1"]},
    "K36II.us": {"display": "K36II-D", "sources": [["US_LOCALS1", "K36II-D.us_locals1"], ["US_LOCALS1", "K39IU-D.us_locals1"]], "aliases": ["K36II-D.us_locals1", "K39IU-D.us_locals1"]},
    "K36NW.us": {"display": "K36NW-D", "sources": [["US_LOCALS1", "K36NW-D.us_locals1"], ["US_LOCALS1", "KPRY-DT.us_locals1"], ["US_LOCALS1", "KSFY-DT.us_locals1"], ["US_LOCALS1", "KABY-DT.us_locals1"], ["US_LOCALS1", "K14IO-D.us_locals1"]], "aliases": ["K14IO-D.us_locals1", "K36NW-D.us_locals1", "KABY-DT.us_locals1", "KPRY-DT.us_locals1", "KSFY-DT.us_locals1"]},
    "K38GH.us": {"display": "K38GH-D", "sources": [["US_LOCALS1", "K38GH-D.us_locals1"], ["US_LOCALS1", "KLBY-DT.us_locals1"], ["US_LOCALS1", "KHDS-LD.us_locals1"], ["US_LOCALS1", "KUPK-DT.us_locals1"], ["US_LOCALS1", "KAKE-LD.us_locals1"], ["US_LOCALS1", "KGBD-LD.us_locals1"], ["US_LOCALS1", "KAKE-DT.us_locals1"], ["US_LOCALS1", "K25CV-D.us_locals1"]], "aliases": ["K25CV-D.us_locals1", "K38GH-D.us_locals1", "KAKE-DT.us_locals1", "KAKE-LD.us_locals1", "KGBD-LD.us_locals1", "KHDS-LD.us_locals1", "KLBY-DT.us_locals1", "KUPK-DT.us_locals1"]},
    "K38JP.us": {"display": "K38JP-D", "sources": [["US_LOCALS1", "K38JP-D.us_locals1"]], "aliases": ["K38JP-D.us_locals1"]},
    "K38KA.us": {"display": "K38KA-D", "sources": [["US_LOCALS1", "K38KA-D.us_locals1"], ["US_LOCALS1", "K34KP-D.us_locals1"], ["US_LOCALS1", "K18JU-D.us_locals1"], ["US_LOCALS1", "K19GM-D.us_locals1"], ["US_LOCALS1", "K21IH-D.us_locals1"], ["US_LOCALS1", "K17JT-D.us_locals1"], ["US_LOCALS1", "K26LF-D.us_locals1"], ["US_LOCALS1", "K48EK-D.us_locals1"], ["US_LOCALS1", "K45JM-D.us_locals1"], ["US_LOCALS1", "K15HG-D.us_locals1"], ["US_LOCALS1", "K31JB-D.us_locals1"], ["US_LOCALS1", "K20KB-D.us_locals1"], ["US_LOCALS1", "K39JA-D.us_locals1"], ["US_LOCALS1", "K08EZ-D.us_locals1"], ["US_LOCALS1", "K32AG-D.us_locals1"], ["US_LOCALS1", "K29EY-D.us_locals1"], ["US_LOCALS1", "K08MZ-D.us_locals1"], ["US_LOCALS1", "K43AE-D.us_locals1"], ["US_LOCALS1", "K21JM-D.us_locals1"], ["US_LOCALS1", "K34JO-D.us_locals1"], ["US_LOCALS1", "K47KU-D.us_locals1"], ["US_LOCALS1", "K30LF-D.us_locals1"], ["US_LOCALS1", "K02KN-D.us_locals1"], ["US_LOCALS1", "K17HT-D.us_locals1"], ["US_LOCALS1", "K30KK-D.us_locals1"], ["US_LOCALS1", "K23II-D.us_locals1"], ["US_LOCALS1", "K41GS-D.us_locals1"], ["US_LOCALS1", "K31JF-D.us_locals1"], ["US_LOCALS1", "K15HH-D.us_locals1"], ["US_LOCALS1", "K31JI-D.us_locals1"], ["US_LOCALS1", "K15HE-D.us_locals1"], ["US_LOCALS1", "K20LN-D.us_locals1"], ["US_LOCALS1", "K11VY-D.us_locals1"], ["US_LOCALS1", "K41GQ-D.us_locals1"], ["US_LOCALS1", "K45JR-D.us_locals1"], ["US_LOCALS1", "K30LY-D.us_locals1"], ["US_LOCALS1", "K25JA-D.us_locals1"], ["US_LOCALS1", "K36KX-D.us_locals1"], ["US_LOCALS1", "K39EY-D.us_locals1"], ["US_LOCALS1", "K20EC-D.us_locals1"], ["US_LOCALS1", "K30JB-D.us_locals1"], ["US_LOCALS1", "K25IX-D.us_locals1"], ["US_LOCALS1", "K50JX-D.us_locals1"], ["US_LOCALS1", "K39FT-D.us_locals1"], ["US_LOCALS1", "K41JS-D.us_locals1"], ["US_LOCALS1", "K09CJ-D.us_locals1"], ["US_LOCALS1", "K35EW-D.us_locals1"], ["US_LOCALS1", "K44IZ-D.us_locals1"], ["US_LOCALS1", "K27GB-D.us_locals1"], ["US_LOCALS1", "K22FS-D.us_locals1"], ["US_LOCALS1", "K19IF-D.us_locals1"], ["US_LOCALS1", "K16HC-D.us_locals1"], ["US_LOCALS1", "K36KI-D.us_locals1"], ["US_LOCALS1", "K31CI-D.us_locals1"], ["US_LOCALS1", "KUTV-DT.us_locals1"], ["US_LOCALS1", "K36IR-D.us_locals1"], ["US_LOCALS1", "K20KA-D.us_locals1"], ["US_LOCALS1", "K44HA-D.us_locals1"], ["US_LOCALS1", "K16HV-D.us_locals1"], ["US_LOCALS1", "K50KG-D.us_locals1"], ["US_LOCALS1", "K46AF-D.us_locals1"], ["US_LOCALS1", "K46IV-D.us_locals1"], ["US_LOCALS1", "K44IP-D.us_locals1"], ["US_LOCALS1", "K29LB-D.us_locals1"], ["US_LOCALS1", "K42HT-D.us_locals1"], ["US_LOCALS1", "K34JT-D.us_locals1"], ["US_LOCALS1", "K08PC-D.us_locals1"], ["US_LOCALS1", "K54JZ-D.us_locals1"], ["US_LOCALS1", "K15FL-D.us_locals1"], ["US_LOCALS1", "K09CS-D.us_locals1"], ["US_LOCALS1", "K17IA-D.us_locals1"], ["US_LOCALS1", "K28JN-D.us_locals1"], ["US_LOCALS1", "K49AS-D.us_locals1"], ["US_LOCALS1", "K36IF-D.us_locals1"], ["US_LOCALS1", "K29IL-D.us_locals1"], ["US_LOCALS1", "K36JA-D.us_locals1"], ["US_LOCALS1", "K25KM-D.us_locals1"]], "aliases": ["K02KN-D.us_locals1", "K08EZ-D.us_locals1", "K08MZ-D.us_locals1", "K08PC-D.us_locals1", "K09CJ-D.us_locals1", "K09CS-D.us_locals1", "K11VY-D.us_locals1", "K15FL-D.us_locals1", "K15HE-D.us_locals1", "K15HG-D.us_locals1", "K15HH-D.us_locals1", "K16HC-D.us_locals1", "K16HV-D.us_locals1", "K17HT-D.us_locals1", "K17IA-D.us_locals1", "K17JT-D.us_locals1", "K18JU-D.us_locals1", "K19GM-D.us_locals1", "K19IF-D.us_locals1", "K20EC-D.us_locals1", "K20KA-D.us_locals1", "K20KB-D.us_locals1", "K20LN-D.us_locals1", "K21IH-D.us_locals1", "K21JM-D.us_locals1", "K22FS-D.us_locals1", "K23II-D.us_locals1", "K25IX-D.us_locals1", "K25JA-D.us_locals1", "K25KM-D.us_locals1", "K26LF-D.us_locals1", "K27GB-D.us_locals1", "K28JN-D.us_locals1", "K29EY-D.us_locals1", "K29IL-D.us_locals1", "K29LB-D.us_locals1", "K30JB-D.us_locals1", "K30KK-D.us_locals1", "K30LF-D.us_locals1", "K30LY-D.us_locals1", "K31CI-D.us_locals1", "K31JB-D.us_locals1", "K31JF-D.us_locals1", "K31JI-D.us_locals1", "K32AG-D.us_locals1", "K34JO-D.us_locals1", "K34JT-D.us_locals1", "K34KP-D.us_locals1", "K35EW-D.us_locals1", "K36IF-D.us_locals1", "K36IR-D.us_locals1", "K36JA-D.us_locals1", "K36KI-D.us_locals1", "K36KX-D.us_locals1", "K38KA-D.us_locals1", "K39EY-D.us_locals1", "K39FT-D.us_locals1", "K39JA-D.us_locals1", "K41GQ-D.us_locals1", "K41GS-D.us_locals1", "K41JS-D.us_locals1", "K42HT-D.us_locals1", "K43AE-D.us_locals1", "K44HA-D.us_locals1", "K44IP-D.us_locals1", "K44IZ-D.us_locals1", "K45JM-D.us_locals1", "K45JR-D.us_locals1", "K46AF-D.us_locals1", "K46IV-D.us_locals1", "K47KU-D.us_locals1", "K48EK-D.us_locals1", "K49AS-D.us_locals1", "K50JX-D.us_locals1", "K50KG-D.us_locals1", "K54JZ-D.us_locals1", "KUTV-DT.us_locals1"]},
    "K38MH.us": {"display": "K38MH-D", "sources": [["US_LOCALS1", "K38MH-D.us_locals1"], ["US_LOCALS1", "K31KB-D.us_locals1"], ["US_LOCALS1", "KVIA-DT.us_locals1"]], "aliases": ["K31KB-D.us_locals1", "K38MH-D.us_locals1", "KVIA-DT.us_locals1"]},
    "K38NP.us": {"display": "K38NP-D", "sources": [["US_LOCALS1", "K38NP-D.us_locals1"], ["US_LOCALS1", "WDSE-DT.us_locals1"], ["US_LOCALS1", "WRPT-DT.us_locals1"]], "aliases": ["K38NP-D.us_locals1", "WDSE-DT.us_locals1", "WRPT-DT.us_locals1"]},
    "K39FD.us": {"display": "K39FD-D", "sources": [["US_LOCALS1", "K39FD-D.us_locals1"], ["US_LOCALS1", "K23KY-D.us_locals1"], ["US_LOCALS1", "K18KI-D.us_locals1"], ["US_LOCALS1", "KTFT-LD.us_locals1"], ["US_LOCALS1", "K15IO-D.us_locals1"], ["US_LOCALS1", "K35GD-D.us_locals1"], ["US_LOCALS1", "KTVB-DT.us_locals1"]], "aliases": ["K15IO-D.us_locals1", "K18KI-D.us_locals1", "K23KY-D.us_locals1", "K35GD-D.us_locals1", "K39FD-D.us_locals1", "KTFT-LD.us_locals1", "KTVB-DT.us_locals1"]},
    "K39FE.us": {"display": "K39FE-D", "sources": [["US_LOCALS1", "K39FE-D.us_locals1"], ["US_LOCALS1", "KARE-DT.us_locals1"], ["US_LOCALS1", "K32GX-D.us_locals1"], ["US_LOCALS1", "K19HZ-D.us_locals1"], ["US_LOCALS1", "K26CL-D.us_locals1"], ["US_LOCALS1", "K24KT-D.us_locals1"], ["US_LOCALS1", "K22KU-D.us_locals1"]], "aliases": ["K19HZ-D.us_locals1", "K22KU-D.us_locals1", "K24KT-D.us_locals1", "K26CL-D.us_locals1", "K32GX-D.us_locals1", "K39FE-D.us_locals1", "KARE-DT.us_locals1"]},
    "K39JX.us": {"display": "K39JX-D", "sources": [["US_LOCALS1", "K39JX-D.us_locals1"], ["US_LOCALS1", "KBZK-DT.us_locals1"], ["US_LOCALS1", "K26DE-D.us_locals1"]], "aliases": ["K26DE-D.us_locals1", "K39JX-D.us_locals1", "KBZK-DT.us_locals1"]},
    "K40CH.us": {"display": "K40CH-D", "sources": [["US_LOCALS1", "K40CH-D.us_locals1"], ["US_LOCALS1", "K21CE-D.us_locals1"], ["US_LOCALS1", "K26JN-D.us_locals1"], ["US_LOCALS1", "K43CC-D.us_locals1"], ["US_LOCALS1", "K21JV-D.us_locals1"], ["US_LOCALS1", "K36AK-D.us_locals1"], ["US_LOCALS1", "K10PN-D.us_locals1"], ["US_LOCALS1", "K36IM-D.us_locals1"], ["US_LOCALS1", "K43AA-D.us_locals1"], ["US_LOCALS1", "K48GV-D.us_locals1"], ["US_LOCALS1", "K18HZ-D.us_locals1"], ["US_LOCALS1", "K51GA-D.us_locals1"], ["US_LOCALS1", "K43GN-D.us_locals1"], ["US_LOCALS1", "K38MT-D.us_locals1"], ["US_LOCALS1", "K17HM-D.us_locals1"], ["US_LOCALS1", "K38GF-D.us_locals1"], ["US_LOCALS1", "K40JM-D.us_locals1"], ["US_LOCALS1", "K21FL-D.us_locals1"], ["US_LOCALS1", "K35OP-D.us_locals1"], ["US_LOCALS1", "K46IX-D.us_locals1"], ["US_LOCALS1", "K46HW-D.us_locals1"], ["US_LOCALS1", "K45JV-D.us_locals1"], ["US_LOCALS1", "K48KK-D.us_locals1"], ["US_LOCALS1", "KKRP-LD.us_locals1"], ["US_LOCALS1", "KSTU-DT.us_locals1"], ["US_LOCALS1", "K02NU-D.us_locals1"], ["US_LOCALS1", "K48IL-D.us_locals1"], ["US_LOCALS1", "K23LH-D.us_locals1"], ["US_LOCALS1", "K28JL-D.us_locals1"], ["US_LOCALS1", "K49JQ-D.us_locals1"], ["US_LOCALS1", "K29GJ-D.us_locals1"], ["US_LOCALS1", "K07XM-D.us_locals1"], ["US_LOCALS1", "K40AB-D.us_locals1"], ["US_LOCALS1", "K18IB-D.us_locals1"], ["US_LOCALS1", "K29EM-D.us_locals1"], ["US_LOCALS1", "K28KS-D.us_locals1"], ["US_LOCALS1", "K25HF-D.us_locals1"]], "aliases": ["K02NU-D.us_locals1", "K07XM-D.us_locals1", "K10PN-D.us_locals1", "K17HM-D.us_locals1", "K18HZ-D.us_locals1", "K18IB-D.us_locals1", "K21CE-D.us_locals1", "K21FL-D.us_locals1", "K21JV-D.us_locals1", "K23LH-D.us_locals1", "K25HF-D.us_locals1", "K26JN-D.us_locals1", "K28JL-D.us_locals1", "K28KS-D.us_locals1", "K29EM-D.us_locals1", "K29GJ-D.us_locals1", "K35OP-D.us_locals1", "K36AK-D.us_locals1", "K36IM-D.us_locals1", "K38GF-D.us_locals1", "K38MT-D.us_locals1", "K40AB-D.us_locals1", "K40CH-D.us_locals1", "K40JM-D.us_locals1", "K43AA-D.us_locals1", "K43CC-D.us_locals1", "K43GN-D.us_locals1", "K45JV-D.us_locals1", "K46HW-D.us_locals1", "K46IX-D.us_locals1", "K48GV-D.us_locals1", "K48IL-D.us_locals1", "K48KK-D.us_locals1", "K49JQ-D.us_locals1", "K51GA-D.us_locals1", "KKRP-LD.us_locals1", "KSTU-DT.us_locals1"]},
    "K40FM.us": {"display": "K40FM-D", "sources": [["US_LOCALS1", "K40FM-D.us_locals1"]], "aliases": ["K40FM-D.us_locals1"]},
    "K40GH.us": {"display": "K40GH-D", "sources": [["US_LOCALS1", "K40GH-D.us_locals1"], ["US_LOCALS1", "K45HJ-D.us_locals1"], ["US_LOCALS1", "K28LK-D.us_locals1"], ["US_LOCALS1", "KRWG-DT.us_locals1"], ["US_LOCALS1", "K46GU-D.us_locals1"], ["US_LOCALS1", "K24MX-D.us_locals1"], ["US_LOCALS1", "K49GV-D.us_locals1"], ["US_LOCALS1", "K42EY-D.us_locals1"]], "aliases": ["K24MX-D.us_locals1", "K28LK-D.us_locals1", "K40GH-D.us_locals1", "K42EY-D.us_locals1", "K45HJ-D.us_locals1", "K46GU-D.us_locals1", "K49GV-D.us_locals1", "KRWG-DT.us_locals1"]},
    "K41FT.us": {"display": "K41FT-D", "sources": [["US_LOCALS1", "K41FT-D.us_locals1"], ["US_LOCALS1", "K21FU-D.us_locals1"], ["US_LOCALS1", "K30JD-D.us_locals1"], ["US_LOCALS1", "K29LM-D.us_locals1"], ["US_LOCALS1", "K26OK-D.us_locals1"], ["US_LOCALS1", "K18LZ-D.us_locals1"], ["US_LOCALS1", "KPHO-DT.us_locals1"], ["US_LOCALS1", "K17MO-D.us_locals1"]], "aliases": ["K17MO-D.us_locals1", "K18LZ-D.us_locals1", "K21FU-D.us_locals1", "K26OK-D.us_locals1", "K29LM-D.us_locals1", "K30JD-D.us_locals1", "K41FT-D.us_locals1", "KPHO-DT.us_locals1"]},
    "K41ID.us": {"display": "K41ID-D", "sources": [["US_LOCALS1", "K41ID-D.us_locals1"], ["US_LOCALS1", "K41JB-D.us_locals1"], ["US_LOCALS1", "K44JB-D.us_locals1"], ["US_LOCALS1", "KMVU-DT.us_locals1"]], "aliases": ["K41ID-D.us_locals1", "K41JB-D.us_locals1", "K44JB-D.us_locals1", "KMVU-DT.us_locals1"]},
    "K41JQ.us": {"display": "K41JQ-D", "sources": [["US_LOCALS1", "K41JQ-D.us_locals1"], ["US_LOCALS1", "KAMK-LD.us_locals1"]], "aliases": ["K41JQ-D.us_locals1", "KAMK-LD.us_locals1"]},
    "K41KX.us": {"display": "K41KX-D", "sources": [["US_LOCALS1", "K41KX-D.us_locals1"]], "aliases": ["K41KX-D.us_locals1"]},
    "K42FY.us": {"display": "K42FY-D", "sources": [["US_LOCALS1", "K42FY-D.us_locals1"]], "aliases": ["K42FY-D.us_locals1"]},
    "K42HK.us": {"display": "K42HK-D", "sources": [["US_LOCALS1", "K42HK-D.us_locals1"], ["US_LOCALS1", "KEZI-DT.us_locals1"], ["US_LOCALS1", "K27CL-D.us_locals1"], ["US_LOCALS1", "K46KS-D.us_locals1"], ["US_LOCALS1", "K53CU-D.us_locals1"], ["US_LOCALS1", "K35HW-D.us_locals1"]], "aliases": ["K27CL-D.us_locals1", "K35HW-D.us_locals1", "K42HK-D.us_locals1", "K46KS-D.us_locals1", "K53CU-D.us_locals1", "KEZI-DT.us_locals1"]},
    "K42IQ.us": {"display": "K42IQ-D", "sources": [["US_LOCALS1", "K42IQ-D.us_locals1"], ["US_LOCALS1", "KUOT-CD.us_locals1"], ["US_LOCALS1", "WKBS-DT.us_locals1"], ["US_LOCALS1", "K14JS-D.us_locals1"], ["US_LOCALS1", "KHVM-LD.us_locals1"], ["US_LOCALS1", "W30EI-D.us_locals1"], ["US_LOCALS1", "W07DP-LP.us_locals1"], ["US_LOCALS1", "WPCB-DT.us_locals1"], ["US_LOCALS1", "W21CJ-D.us_locals1"]], "aliases": ["K14JS-D.us_locals1", "K42IQ-D.us_locals1", "KHVM-LD.us_locals1", "KUOT-CD.us_locals1", "W07DP-LP.us_locals1", "W21CJ-D.us_locals1", "W30EI-D.us_locals1", "WKBS-DT.us_locals1", "WPCB-DT.us_locals1"]},
    "K42KD.us": {"display": "K42KD-D", "sources": [["US_LOCALS1", "K42KD-D.us_locals1"], ["US_LOCALS1", "K50HI-D.us_locals1"], ["US_LOCALS1", "K29JP-D.us_locals1"], ["US_LOCALS1", "K32IY-D.us_locals1"], ["US_LOCALS1", "KUPX-DT.us_locals1"], ["US_LOCALS1", "K30KJ-D.us_locals1"], ["US_LOCALS1", "K39KX-D.us_locals1"], ["US_LOCALS1", "K43MW-D.us_locals1"], ["US_LOCALS1", "K23JV-D.us_locals1"]], "aliases": ["K23JV-D.us_locals1", "K29JP-D.us_locals1", "K30KJ-D.us_locals1", "K32IY-D.us_locals1", "K39KX-D.us_locals1", "K42KD-D.us_locals1", "K43MW-D.us_locals1", "K50HI-D.us_locals1", "KUPX-DT.us_locals1"]},
    "K43CI.us": {"display": "K43CI-D", "sources": [["US_LOCALS1", "K43CI-D.us_locals1"], ["US_LOCALS1", "KXLY-DT.us_locals1"], ["US_LOCALS1", "K24KJ-D.us_locals1"], ["US_LOCALS1", "K30PT-D.us_locals1"], ["US_LOCALS1", "K10KR-D.us_locals1"], ["US_LOCALS1", "K03DJ-D.us_locals1"], ["US_LOCALS1", "K10AF-D.us_locals1"], ["US_LOCALS1", "K10DM-D.us_locals1"], ["US_LOCALS1", "K26CK-D.us_locals1"], ["US_LOCALS1", "K23NQ-D.us_locals1"], ["US_LOCALS1", "K10AP-D.us_locals1"], ["US_LOCALS1", "K19JC-D.us_locals1"], ["US_LOCALS1", "K36BW-LD.us_locals1"], ["US_LOCALS1", "KMNZ-LD.us_locals1"], ["US_LOCALS1", "KXMN-LD.us_locals1"]], "aliases": ["K03DJ-D.us_locals1", "K10AF-D.us_locals1", "K10AP-D.us_locals1", "K10DM-D.us_locals1", "K10KR-D.us_locals1", "K19JC-D.us_locals1", "K23NQ-D.us_locals1", "K24KJ-D.us_locals1", "K26CK-D.us_locals1", "K30PT-D.us_locals1", "K36BW-LD.us_locals1", "K43CI-D.us_locals1", "KMNZ-LD.us_locals1", "KXLY-DT.us_locals1", "KXMN-LD.us_locals1"]},
    "K43DU.us": {"display": "K43DU-D", "sources": [["US_LOCALS1", "K43DU-D.us_locals1"], ["US_LOCALS1", "K26LM-D.us_locals1"], ["US_LOCALS1", "K49EH-D.us_locals1"], ["US_LOCALS1", "KUSM-DT.us_locals1"], ["US_LOCALS1", "K16KB-D.us_locals1"], ["US_LOCALS1", "K17KB-D.us_locals1"], ["US_LOCALS1", "K40DG-D.us_locals1"], ["US_LOCALS1", "KUFM-DT.us_locals1"], ["US_LOCALS1", "K46GS-D.us_locals1"], ["US_LOCALS1", "K27CD-D.us_locals1"], ["US_LOCALS1", "K14AR-D.us_locals1"], ["US_LOCALS1", "KYUS-DT.us_locals1"], ["US_LOCALS1", "KXGN-DT.us_locals1"], ["US_LOCALS1", "K14AG-D.us_locals1"], ["US_LOCALS1", "K45CH-D.us_locals1"], ["US_LOCALS1", "K13ZN-D.us_locals1"], ["US_LOCALS1", "KBGS-DT.us_locals1"], ["US_LOCALS1", "K23DJ-D.us_locals1"], ["US_LOCALS1", "KUKL-DT.us_locals1"], ["US_LOCALS1", "KUHM-DT.us_locals1"], ["US_LOCALS1", "KUGF-DT.us_locals1"], ["US_LOCALS1", "K48NS-D.us_locals1"], ["US_LOCALS1", "K48LG-D.us_locals1"]], "aliases": ["K13ZN-D.us_locals1", "K14AG-D.us_locals1", "K14AR-D.us_locals1", "K16KB-D.us_locals1", "K17KB-D.us_locals1", "K23DJ-D.us_locals1", "K26LM-D.us_locals1", "K27CD-D.us_locals1", "K40DG-D.us_locals1", "K43DU-D.us_locals1", "K45CH-D.us_locals1", "K46GS-D.us_locals1", "K48LG-D.us_locals1", "K48NS-D.us_locals1", "K49EH-D.us_locals1", "KBGS-DT.us_locals1", "KUFM-DT.us_locals1", "KUGF-DT.us_locals1", "KUHM-DT.us_locals1", "KUKL-DT.us_locals1", "KUSM-DT.us_locals1", "KXGN-DT.us_locals1", "KYUS-DT.us_locals1"]},
    "K43EE.us": {"display": "K43EE-D", "sources": [["US_LOCALS1", "K43EE-D.us_locals1"], ["US_LOCALS1", "K21IN-D.us_locals1"], ["US_LOCALS1", "K25JL-D.us_locals1"], ["US_LOCALS1", "KCAL-DT.us_locals1"]], "aliases": ["K21IN-D.us_locals1", "K25JL-D.us_locals1", "K43EE-D.us_locals1", "KCAL-DT.us_locals1"]},
    "K43FX.us": {"display": "K43FX-D", "sources": [["US_LOCALS1", "K43FX-D.us_locals1"], ["US_LOCALS1", "KOLN-DT.us_locals1"], ["US_LOCALS1", "KNPL-LD.us_locals1"], ["US_LOCALS1", "KGIN-DT.us_locals1"]], "aliases": ["K43FX-D.us_locals1", "KGIN-DT.us_locals1", "KNPL-LD.us_locals1", "KOLN-DT.us_locals1"]},
    "K43IB.us": {"display": "K43IB-D", "sources": [["US_LOCALS1", "K43IB-D.us_locals1"], ["US_LOCALS1", "K14KK-D.us_locals1"], ["US_LOCALS1", "K33OD-D.us_locals1"], ["US_LOCALS1", "K47GQ-D.us_locals1"], ["US_LOCALS1", "K43LW-D.us_locals1"], ["US_LOCALS1", "KAET-DT.us_locals1"], ["US_LOCALS1", "K42AC-D.us_locals1"], ["US_LOCALS1", "K42EU-D.us_locals1"], ["US_LOCALS1", "K03FB-D.us_locals1"], ["US_LOCALS1", "K31GZ-D.us_locals1"]], "aliases": ["K03FB-D.us_locals1", "K14KK-D.us_locals1", "K31GZ-D.us_locals1", "K33OD-D.us_locals1", "K42AC-D.us_locals1", "K42EU-D.us_locals1", "K43IB-D.us_locals1", "K43LW-D.us_locals1", "K47GQ-D.us_locals1", "KAET-DT.us_locals1"]},
    "K43KS.us": {"display": "K43KS-D", "sources": [["US_LOCALS1", "K43KS-D.us_locals1"]], "aliases": ["K43KS-D.us_locals1"]},
    "K43NR.us": {"display": "K43NR-D", "sources": [["US_LOCALS1", "K43NR-D.us_locals1"], ["US_LOCALS1", "K46FL-D.us_locals1"], ["US_LOCALS1", "K50FD-D.us_locals1"], ["US_LOCALS1", "K28MJ-D.us_locals1"], ["US_LOCALS1", "K48MP-D.us_locals1"], ["US_LOCALS1", "K34KE-D.us_locals1"], ["US_LOCALS1", "K26FV-D.us_locals1"], ["US_LOCALS1", "KGW-DT.us_locals1"], ["US_LOCALS1", "K29AZ-D.us_locals1"], ["US_LOCALS1", "K17HA-D.us_locals1"], ["US_LOCALS1", "K46AK-D.us_locals1"]], "aliases": ["K17HA-D.us_locals1", "K26FV-D.us_locals1", "K28MJ-D.us_locals1", "K29AZ-D.us_locals1", "K34KE-D.us_locals1", "K43NR-D.us_locals1", "K46AK-D.us_locals1", "K46FL-D.us_locals1", "K48MP-D.us_locals1", "K50FD-D.us_locals1", "KGW-DT.us_locals1"]},
    "K44AB.us": {"display": "K44AB-D", "sources": [["US_LOCALS1", "K44AB-D.us_locals1"], ["US_LOCALS1", "KDIN-DT.us_locals1"], ["US_LOCALS1", "KQIN-DT.us_locals1"], ["US_LOCALS1", "KIIN-DT.us_locals1"], ["US_LOCALS1", "KBIN-DT.us_locals1"], ["US_LOCALS1", "K41AD-D.us_locals1"], ["US_LOCALS1", "KYIN-DT.us_locals1"], ["US_LOCALS1", "K28KK-D.us_locals1"], ["US_LOCALS1", "KRIN-DT.us_locals1"], ["US_LOCALS1", "KHIN-DT.us_locals1"], ["US_LOCALS1", "KSIN-DT.us_locals1"], ["US_LOCALS1", "K26JI-D.us_locals1"], ["US_LOCALS1", "KTIN-DT.us_locals1"]], "aliases": ["K26JI-D.us_locals1", "K28KK-D.us_locals1", "K41AD-D.us_locals1", "K44AB-D.us_locals1", "KBIN-DT.us_locals1", "KDIN-DT.us_locals1", "KHIN-DT.us_locals1", "KIIN-DT.us_locals1", "KQIN-DT.us_locals1", "KRIN-DT.us_locals1", "KSIN-DT.us_locals1", "KTIN-DT.us_locals1", "KYIN-DT.us_locals1"]},
    "K44AE.us": {"display": "K44AE-D", "sources": [["US_LOCALS1", "K44AE-D.us_locals1"], ["US_LOCALS1", "K08QE-D.us_locals1"], ["US_LOCALS1", "KWCM-DT.us_locals1"], ["US_LOCALS1", "KSMN-DT.us_locals1"], ["US_LOCALS1", "K27KN-D.us_locals1"]], "aliases": ["K08QE-D.us_locals1", "K27KN-D.us_locals1", "K44AE-D.us_locals1", "KSMN-DT.us_locals1", "KWCM-DT.us_locals1"]},
    "K44DI.us": {"display": "K44DI-D", "sources": [["US_LOCALS1", "K44DI-D.us_locals1"], ["US_LOCALS1", "K07WJ-D.us_locals1"], ["US_LOCALS1", "K50MA-D.us_locals1"], ["US_LOCALS1", "K07ZR-D.us_locals1"], ["US_LOCALS1", "KSVI-DT.us_locals1"]], "aliases": ["K07WJ-D.us_locals1", "K07ZR-D.us_locals1", "K44DI-D.us_locals1", "K50MA-D.us_locals1", "KSVI-DT.us_locals1"]},
    "K44IW.us": {"display": "K44IW-D", "sources": [["US_LOCALS1", "K44IW-D.us_locals1"], ["US_LOCALS1", "K49KK-D.us_locals1"], ["US_LOCALS1", "KOKH-DT.us_locals1"]], "aliases": ["K44IW-D.us_locals1", "K49KK-D.us_locals1", "KOKH-DT.us_locals1"]},
    "K44JF.us": {"display": "K44JF-D", "sources": [["US_LOCALS1", "K44JF-D.us_locals1"], ["US_LOCALS1", "K12OV-D.us_locals1"], ["US_LOCALS1", "KEET-DT.us_locals1"]], "aliases": ["K12OV-D.us_locals1", "K44JF-D.us_locals1", "KEET-DT.us_locals1"]},
    "K44ME.us": {"display": "K44ME-D", "sources": [["US_LOCALS1", "K44ME-D.us_locals1"], ["US_LOCALS1", "KDLT-DT2.us_locals1"]], "aliases": ["K44ME-D.us_locals1", "KDLT-DT2.us_locals1"]},
    "K45BF.us": {"display": "K45BF-D", "sources": [["US_LOCALS1", "K45BF-D.us_locals1"], ["US_LOCALS1", "KAMR-DT.us_locals1"]], "aliases": ["K45BF-D.us_locals1", "KAMR-DT.us_locals1"]},
    "K45IE.us": {"display": "K45IE-D", "sources": [["US_LOCALS1", "K45IE-D.us_locals1"]], "aliases": ["K45IE-D.us_locals1"]},
    "K45IL.us": {"display": "K45IL-D", "sources": [["US_LOCALS1", "K45IL-D.us_locals1"], ["US_LOCALS1", "KJTV-CD.us_locals1"]], "aliases": ["K45IL-D.us_locals1", "KJTV-CD.us_locals1"]},
    "K45IM.us": {"display": "K45IM-D", "sources": [["US_LOCALS1", "K45IM-D.us_locals1"], ["US_LOCALS1", "K31HO-D.us_locals1"]], "aliases": ["K31HO-D.us_locals1", "K45IM-D.us_locals1"]},
    "K45MZ.us": {"display": "K45MZ-D", "sources": [["US_LOCALS1", "K45MZ-D.us_locals1"], ["US_LOCALS1", "K27JV-D.us_locals1"], ["US_LOCALS1", "K32HK-D.us_locals1"], ["US_LOCALS1", "K49AG-D.us_locals1"], ["US_LOCALS1", "K42JT-D.us_locals1"], ["US_LOCALS1", "K13CP-D.us_locals1"], ["US_LOCALS1", "K42KY-D.us_locals1"], ["US_LOCALS1", "K23IC-D.us_locals1"], ["US_LOCALS1", "K20JV-D.us_locals1"], ["US_LOCALS1", "K32IJ-D.us_locals1"], ["US_LOCALS1", "K20GJ-D.us_locals1"], ["US_LOCALS1", "K12MI-D.us_locals1"], ["US_LOCALS1", "K35FS-D.us_locals1"], ["US_LOCALS1", "K27GD-D.us_locals1"], ["US_LOCALS1", "K21IC-D.us_locals1"], ["US_LOCALS1", "K40GZ-D.us_locals1"], ["US_LOCALS1", "K11EE-D.us_locals1"], ["US_LOCALS1", "K26IH-D.us_locals1"], ["US_LOCALS1", "K05FJ-D.us_locals1"], ["US_LOCALS1", "K45GL-D.us_locals1"], ["US_LOCALS1", "K07CG-D.us_locals1"], ["US_LOCALS1", "K22JI-D.us_locals1"], ["US_LOCALS1", "K13CV-D.us_locals1"], ["US_LOCALS1", "K32HX-D.us_locals1"], ["US_LOCALS1", "K17HW-D.us_locals1"], ["US_LOCALS1", "K28LH-D.us_locals1"], ["US_LOCALS1", "K27JB-D.us_locals1"], ["US_LOCALS1", "K17NK-D.us_locals1"], ["US_LOCALS1", "K38KS-D.us_locals1"], ["US_LOCALS1", "K27GC-D.us_locals1"], ["US_LOCALS1", "K42AD-D.us_locals1"], ["US_LOCALS1", "K36AI-D.us_locals1"], ["US_LOCALS1", "K19DQ-D.us_locals1"], ["US_LOCALS1", "K47MF-D.us_locals1"], ["US_LOCALS1", "K31JA-D.us_locals1"], ["US_LOCALS1", "K40KD-D.us_locals1"], ["US_LOCALS1", "K40JH-D.us_locals1"], ["US_LOCALS1", "K39FR-D.us_locals1"], ["US_LOCALS1", "K21FT-D.us_locals1"], ["US_LOCALS1", "K23NV-D.us_locals1"], ["US_LOCALS1", "KSL-DT.us_locals1"], ["US_LOCALS1", "K20LF-D.us_locals1"], ["US_LOCALS1", "K32HU-D.us_locals1"]], "aliases": ["K05FJ-D.us_locals1", "K07CG-D.us_locals1", "K11EE-D.us_locals1", "K12MI-D.us_locals1", "K13CP-D.us_locals1", "K13CV-D.us_locals1", "K17HW-D.us_locals1", "K17NK-D.us_locals1", "K19DQ-D.us_locals1", "K20GJ-D.us_locals1", "K20JV-D.us_locals1", "K20LF-D.us_locals1", "K21FT-D.us_locals1", "K21IC-D.us_locals1", "K22JI-D.us_locals1", "K23IC-D.us_locals1", "K23NV-D.us_locals1", "K26IH-D.us_locals1", "K27GC-D.us_locals1", "K27GD-D.us_locals1", "K27JB-D.us_locals1", "K27JV-D.us_locals1", "K28LH-D.us_locals1", "K31JA-D.us_locals1", "K32HK-D.us_locals1", "K32HU-D.us_locals1", "K32HX-D.us_locals1", "K32IJ-D.us_locals1", "K35FS-D.us_locals1", "K36AI-D.us_locals1", "K38KS-D.us_locals1", "K39FR-D.us_locals1", "K40GZ-D.us_locals1", "K40JH-D.us_locals1", "K40KD-D.us_locals1", "K42AD-D.us_locals1", "K42JT-D.us_locals1", "K42KY-D.us_locals1", "K45GL-D.us_locals1", "K45MZ-D.us_locals1", "K47MF-D.us_locals1", "K49AG-D.us_locals1", "KSL-DT.us_locals1"]},
    "K46BX.us": {"display": "K46BX-D", "sources": [["US_LOCALS1", "K46BX-D.us_locals1"], ["US_LOCALS1", "KRTV-DT.us_locals1"], ["US_LOCALS1", "K27JW-D.us_locals1"], ["US_LOCALS1", "K09HY-D.us_locals1"], ["US_LOCALS1", "K30LC-D.us_locals1"], ["US_LOCALS1", "K19JR-D.us_locals1"], ["US_LOCALS1", "K13OU-D.us_locals1"]], "aliases": ["K09HY-D.us_locals1", "K13OU-D.us_locals1", "K19JR-D.us_locals1", "K27JW-D.us_locals1", "K30LC-D.us_locals1", "K46BX-D.us_locals1", "KRTV-DT.us_locals1"]},
    "K46KE.us": {"display": "K46KE-D", "sources": [["US_LOCALS1", "K46KE-D.us_locals1"], ["US_LOCALS1", "K18LH-D.us_locals1"], ["US_LOCALS1", "K33LW-D.us_locals1"], ["US_LOCALS1", "K11UN-D.us_locals1"], ["US_LOCALS1", "K51EF-D.us_locals1"], ["US_LOCALS1", "KAYU-DT.us_locals1"]], "aliases": ["K11UN-D.us_locals1", "K18LH-D.us_locals1", "K33LW-D.us_locals1", "K46KE-D.us_locals1", "K51EF-D.us_locals1", "KAYU-DT.us_locals1"]},
    "K47CC.us": {"display": "K47CC-D", "sources": [["US_LOCALS1", "K47CC-D.us_locals1"], ["US_LOCALS1", "K35LA-D.us_locals1"], ["US_LOCALS1", "KCET-DT.us_locals1"], ["US_LOCALS1", "K26FT-D.us_locals1"], ["US_LOCALS1", "K31JM-D.us_locals1"], ["US_LOCALS1", "K51DD-D.us_locals1"], ["US_LOCALS1", "K46II-D.us_locals1"], ["US_LOCALS1", "K16FC-D.us_locals1"], ["US_LOCALS1", "K09XW-D.us_locals1"], ["US_LOCALS1", "K28GY-D.us_locals1"]], "aliases": ["K09XW-D.us_locals1", "K16FC-D.us_locals1", "K26FT-D.us_locals1", "K28GY-D.us_locals1", "K31JM-D.us_locals1", "K35LA-D.us_locals1", "K46II-D.us_locals1", "K47CC-D.us_locals1", "K51DD-D.us_locals1", "KCET-DT.us_locals1"]},
    "K47CY.us": {"display": "K47CY-D", "sources": [["US_LOCALS1", "K47CY-D.us_locals1"], ["US_LOCALS1", "KUTO-LD.us_locals1"], ["US_LOCALS1", "KAXX-LD.us_locals1"], ["US_LOCALS1", "KUTB-LD.us_locals1"]], "aliases": ["K47CY-D.us_locals1", "KAXX-LD.us_locals1", "KUTB-LD.us_locals1", "KUTO-LD.us_locals1"]},
    "K47DH.us": {"display": "K47DH-D", "sources": [["US_LOCALS1", "K47DH-D.us_locals1"], ["US_LOCALS1", "KCIT-DT.us_locals1"]], "aliases": ["K47DH-D.us_locals1", "KCIT-DT.us_locals1"]},
    "K47DW.us": {"display": "K47DW-D", "sources": [["US_LOCALS1", "K47DW-D.us_locals1"], ["US_LOCALS1", "WNTZ-DT.us_locals1"]], "aliases": ["K47DW-D.us_locals1", "WNTZ-DT.us_locals1"]},
    "K47MU.us": {"display": "K47MU-D", "sources": [["US_LOCALS1", "K47MU-D.us_locals1"]], "aliases": ["K47MU-D.us_locals1"]},
    "K47MW.us": {"display": "K47MW-D", "sources": [["US_LOCALS1", "K47MW-D.us_locals1"], ["US_LOCALS1", "K15HK-D.us_locals1"], ["US_LOCALS1", "KWYP-DT.us_locals1"], ["US_LOCALS1", "K36JO-D.us_locals1"], ["US_LOCALS1", "K41KH-D.us_locals1"], ["US_LOCALS1", "K19LM-D.us_locals1"], ["US_LOCALS1", "K40JU-D.us_locals1"], ["US_LOCALS1", "KPTW-DT.us_locals1"], ["US_LOCALS1", "KCWC-DT.us_locals1"]], "aliases": ["K15HK-D.us_locals1", "K19LM-D.us_locals1", "K36JO-D.us_locals1", "K40JU-D.us_locals1", "K41KH-D.us_locals1", "K47MW-D.us_locals1", "KCWC-DT.us_locals1", "KPTW-DT.us_locals1", "KWYP-DT.us_locals1"]},
    "K48CH.us": {"display": "K48CH-D", "sources": [["US_LOCALS1", "K48CH-D.us_locals1"], ["US_LOCALS1", "KTIV-DT.us_locals1"], ["US_LOCALS1", "K24JG-D.us_locals1"]], "aliases": ["K24JG-D.us_locals1", "K48CH-D.us_locals1", "KTIV-DT.us_locals1"]},
    "K48CQ.us": {"display": "K48CQ-D", "sources": [["US_LOCALS1", "K48CQ-D.us_locals1"], ["US_LOCALS1", "WDAZ-DT.us_locals1"]], "aliases": ["K48CQ-D.us_locals1", "WDAZ-DT.us_locals1"]},
    "K48DX.us": {"display": "K48DX-D", "sources": [["US_LOCALS1", "K48DX-D.us_locals1"], ["US_LOCALS1", "K22JF-D.us_locals1"], ["US_LOCALS1", "K48DH-D.us_locals1"], ["US_LOCALS1", "K12LF-D.us_locals1"], ["US_LOCALS1", "K18DT-D.us_locals1"], ["US_LOCALS1", "K35BW-D.us_locals1"], ["US_LOCALS1", "K50GL-D.us_locals1"], ["US_LOCALS1", "KHQ-DT.us_locals1"]], "aliases": ["K12LF-D.us_locals1", "K18DT-D.us_locals1", "K22JF-D.us_locals1", "K35BW-D.us_locals1", "K48DH-D.us_locals1", "K48DX-D.us_locals1", "K50GL-D.us_locals1", "KHQ-DT.us_locals1"]},
    "K48LW.us": {"display": "K48LW-D", "sources": [["US_LOCALS1", "K48LW-D.us_locals1"], ["US_LOCALS1", "K27LK-D.us_locals1"], ["US_LOCALS1", "KWGN-DT.us_locals1"], ["US_LOCALS1", "K49MB-D.us_locals1"], ["US_LOCALS1", "K24KR-D.us_locals1"], ["US_LOCALS1", "K09TH-D.us_locals1"], ["US_LOCALS1", "K22CU-D.us_locals1"]], "aliases": ["K09TH-D.us_locals1", "K22CU-D.us_locals1", "K24KR-D.us_locals1", "K27LK-D.us_locals1", "K48LW-D.us_locals1", "K49MB-D.us_locals1", "KWGN-DT.us_locals1"]},
    "K48MH.us": {"display": "K48MH-D", "sources": [["US_LOCALS1", "K48MH-D.us_locals1"], ["US_LOCALS1", "K45DH-D.us_locals1"], ["US_LOCALS1", "K09DM-D.us_locals1"], ["US_LOCALS1", "K20GU-D.us_locals1"], ["US_LOCALS1", "K49CZ-D.us_locals1"], ["US_LOCALS1", "K36LF-D.us_locals1"], ["US_LOCALS1", "K12NH-D.us_locals1"], ["US_LOCALS1", "K19CM-D.us_locals1"], ["US_LOCALS1", "K34CR-D.us_locals1"], ["US_LOCALS1", "K13RK-D.us_locals1"], ["US_LOCALS1", "K51DS-D.us_locals1"], ["US_LOCALS1", "K10QY-D.us_locals1"], ["US_LOCALS1", "K16CH-D.us_locals1"], ["US_LOCALS1", "K22ME-D.us_locals1"], ["US_LOCALS1", "K31MW-D.us_locals1"], ["US_LOCALS1", "KOAT-DT.us_locals1"], ["US_LOCALS1", "K19JZ-D.us_locals1"]], "aliases": ["K09DM-D.us_locals1", "K10QY-D.us_locals1", "K12NH-D.us_locals1", "K13RK-D.us_locals1", "K16CH-D.us_locals1", "K19CM-D.us_locals1", "K19JZ-D.us_locals1", "K20GU-D.us_locals1", "K22ME-D.us_locals1", "K31MW-D.us_locals1", "K34CR-D.us_locals1", "K36LF-D.us_locals1", "K45DH-D.us_locals1", "K48MH-D.us_locals1", "K49CZ-D.us_locals1", "K51DS-D.us_locals1", "KOAT-DT.us_locals1"]},
    "K49JX.us": {"display": "K49JX-D", "sources": [["US_LOCALS1", "K49JX-D.us_locals1"], ["US_LOCALS1", "K43AB-D.us_locals1"], ["US_LOCALS1", "K23NW-D.us_locals1"], ["US_LOCALS1", "KKCO-DT.us_locals1"]], "aliases": ["K23NW-D.us_locals1", "K43AB-D.us_locals1", "K49JX-D.us_locals1", "KKCO-DT.us_locals1"]},
    "K49KA.us": {"display": "K49KA-D", "sources": [["US_LOCALS1", "K49KA-D.us_locals1"]], "aliases": ["K49KA-D.us_locals1"]},
    "K51DF.us": {"display": "K51DF-D", "sources": [["US_LOCALS1", "K51DF-D.us_locals1"], ["US_LOCALS1", "K10BD-D.us_locals1"], ["US_LOCALS1", "K40DJ-D.us_locals1"], ["US_LOCALS1", "KREM-DT.us_locals1"], ["US_LOCALS1", "K24ME-D.us_locals1"], ["US_LOCALS1", "K35IC-D.us_locals1"], ["US_LOCALS1", "K09XY-D.us_locals1"], ["US_LOCALS1", "K41FJ-D.us_locals1"], ["US_LOCALS1", "K02RJ-D.us_locals1"], ["US_LOCALS1", "K08JP-D.us_locals1"], ["US_LOCALS1", "K21CC-D.us_locals1"]], "aliases": ["K02RJ-D.us_locals1", "K08JP-D.us_locals1", "K09XY-D.us_locals1", "K10BD-D.us_locals1", "K21CC-D.us_locals1", "K24ME-D.us_locals1", "K35IC-D.us_locals1", "K40DJ-D.us_locals1", "K41FJ-D.us_locals1", "K51DF-D.us_locals1", "KREM-DT.us_locals1"]},
    "KAAH.us": {"display": "KAAH-DT", "sources": [["US_LOCALS1", "KAAH-DT.us_locals1"]], "aliases": ["KAAH-DT.us_locals1"]},
    "KAAL.us": {"display": "KAAL-DT", "sources": [["US_LOCALS1", "KAAL-DT.us_locals1"]], "aliases": ["KAAL-DT.us_locals1"]},
    "KAAS.us": {"display": "KAAS-LD", "sources": [["US_LOCALS1", "KAAS-LD.us_locals1"], ["US_LOCALS1", "KAAS-DT.us_locals1"], ["US_LOCALS1", "KOCW-DT.us_locals1"], ["US_LOCALS1", "KSAS-DT.us_locals1"]], "aliases": ["KAAS-DT.us_locals1", "KAAS-LD.us_locals1", "KOCW-DT.us_locals1", "KSAS-DT.us_locals1"]},
    "KABB.us": {"display": "KABB-DT", "sources": [["US_LOCALS1", "KABB-DT.us_locals1"]], "aliases": ["KABB-DT.us_locals1"]},
    "KABE.us": {"display": "KABE-LD", "sources": [["US_LOCALS1", "KABE-LD.us_locals1"]], "aliases": ["KABE-LD.us_locals1"]},
    "KACV.us": {"display": "KACV-DT", "sources": [["US_LOCALS1", "KACV-DT.us_locals1"], ["US_LOCALS1", "K21IR-D.us_locals1"]], "aliases": ["K21IR-D.us_locals1", "KACV-DT.us_locals1"]},
    "KADN.us": {"display": "KADN-DT", "sources": [["US_LOCALS1", "KADN-DT.us_locals1"]], "aliases": ["KADN-DT.us_locals1"]},
    "KAEF.2.us": {"display": "KAEF-DT2", "sources": [["US_LOCALS1", "KAEF-DT2.us_locals1"]], "aliases": ["KAEF-DT2.us_locals1"]},
    "KAEF.us": {"display": "KAEF-DT", "sources": [["US_LOCALS1", "KAEF-DT.us_locals1"]], "aliases": ["KAEF-DT.us_locals1"]},
    "KAII.us": {"display": "KAII-DT", "sources": [["US_LOCALS1", "KAII-DT.us_locals1"], ["US_LOCALS1", "KHON-DT.us_locals1"], ["US_LOCALS1", "KHAW-DT.us_locals1"]], "aliases": ["KAII-DT.us_locals1", "KHAW-DT.us_locals1", "KHON-DT.us_locals1"]},
    "KAIT.2.us": {"display": "KAIT-DT2", "sources": [["US_LOCALS1", "KAIT-DT2.us_locals1"]], "aliases": ["KAIT-DT2.us_locals1"]},
    "KAIT.us": {"display": "KAIT-DT", "sources": [["US_LOCALS1", "KAIT-DT.us_locals1"]], "aliases": ["KAIT-DT.us_locals1"]},
    "KAJN.us": {"display": "KAJN-CD", "sources": [["US_LOCALS1", "KAJN-CD.us_locals1"]], "aliases": ["KAJN-CD.us_locals1"]},
    "KAKZ.us": {"display": "KAKZ-LD", "sources": [["US_LOCALS1", "KAKZ-LD.us_locals1"]], "aliases": ["KAKZ-LD.us_locals1"]},
    "KALB.2.us": {"display": "KALB-DT2", "sources": [["US_LOCALS1", "KALB-DT2.us_locals1"]], "aliases": ["KALB-DT2.us_locals1"]},
    "KALB.us": {"display": "KALB-DT", "sources": [["US_LOCALS1", "KALB-DT.us_locals1"]], "aliases": ["KALB-DT.us_locals1"]},
    "KALO.us": {"display": "KALO-DT", "sources": [["US_LOCALS1", "KALO-DT.us_locals1"]], "aliases": ["KALO-DT.us_locals1"]},
    "KAMC.us": {"display": "KAMC-DT", "sources": [["US_LOCALS1", "KAMC-DT.us_locals1"]], "aliases": ["KAMC-DT.us_locals1"]},
    "KAMU.us": {"display": "KAMU-DT", "sources": [["US_LOCALS1", "KAMU-DT.us_locals1"]], "aliases": ["KAMU-DT.us_locals1"]},
    "KAQI.us": {"display": "KAQI-LD", "sources": [["US_LOCALS1", "KAQI-LD.us_locals1"]], "aliases": ["KAQI-LD.us_locals1"]},
    "KARD.us": {"display": "KARD-DT", "sources": [["US_LOCALS1", "KARD-DT.us_locals1"]], "aliases": ["KARD-DT.us_locals1"]},
    "KARK.us": {"display": "KARK-DT", "sources": [["US_LOCALS1", "KARK-DT.us_locals1"]], "aliases": ["KARK-DT.us_locals1"]},
    "KARZ.us": {"display": "KARZ-DT", "sources": [["US_LOCALS1", "KARZ-DT.us_locals1"]], "aliases": ["KARZ-DT.us_locals1"]},
    "KASA.us": {"display": "KASA-DT", "sources": [["US_LOCALS1", "KASA-DT.us_locals1"], ["US_LOCALS1", "K31DR-D.us_locals1"], ["US_LOCALS1", "K15FT-D.us_locals1"], ["US_LOCALS1", "K25DI-D.us_locals1"], ["US_LOCALS1", "K23KL-D.us_locals1"], ["US_LOCALS1", "K28PS-D.us_locals1"], ["US_LOCALS1", "K27GL-D.us_locals1"], ["US_LOCALS1", "K17JJ-D.us_locals1"], ["US_LOCALS1", "K27HP-D.us_locals1"], ["US_LOCALS1", "K47FX-D.us_locals1"], ["US_LOCALS1", "K15IG-D.us_locals1"], ["US_LOCALS1", "KXZQ-LD.us_locals1"], ["US_LOCALS1", "K12OG-D.us_locals1"], ["US_LOCALS1", "K40DI-D.us_locals1"]], "aliases": ["K12OG-D.us_locals1", "K15FT-D.us_locals1", "K15IG-D.us_locals1", "K17JJ-D.us_locals1", "K23KL-D.us_locals1", "K25DI-D.us_locals1", "K27GL-D.us_locals1", "K27HP-D.us_locals1", "K28PS-D.us_locals1", "K31DR-D.us_locals1", "K40DI-D.us_locals1", "K47FX-D.us_locals1", "KASA-DT.us_locals1", "KXZQ-LD.us_locals1"]},
    "KASN.us": {"display": "KASN-DT", "sources": [["US_LOCALS1", "KASN-DT.us_locals1"]], "aliases": ["KASN-DT.us_locals1"]},
    "KASY.us": {"display": "KASY-DT", "sources": [["US_LOCALS1", "KASY-DT.us_locals1"]], "aliases": ["KASY-DT.us_locals1"]},
    "KATC.us": {"display": "KATC-DT", "sources": [["US_LOCALS1", "KATC-DT.us_locals1"]], "aliases": ["KATC-DT.us_locals1"]},
    "KATV.us": {"display": "KATV-DT", "sources": [["US_LOCALS1", "KATV-DT.us_locals1"]], "aliases": ["KATV-DT.us_locals1"]},
    "KAUZ.us": {"display": "KAUZ-DT", "sources": [["US_LOCALS1", "KAUZ-DT.us_locals1"]], "aliases": ["KAUZ-DT.us_locals1"]},
    "KAVU.us": {"display": "KAVU-DT", "sources": [["US_LOCALS1", "KAVU-DT.us_locals1"]], "aliases": ["KAVU-DT.us_locals1"]},
    "KAZQ.us": {"display": "KAZQ-DT", "sources": [["US_LOCALS1", "KAZQ-DT.us_locals1"]], "aliases": ["KAZQ-DT.us_locals1"]},
    "KAZT.us": {"display": "KAZT-CD", "sources": [["US_LOCALS1", "KAZT-CD.us_locals1"], ["US_LOCALS1", "K20ID-D.us_locals1"], ["US_LOCALS1", "K30DT-D.us_locals1"], ["US_LOCALS1", "K24DK-D.us_locals1"], ["US_LOCALS1", "K17DA-D.us_locals1"], ["US_LOCALS1", "KAZT-DT.us_locals1"]], "aliases": ["K17DA-D.us_locals1", "K20ID-D.us_locals1", "K24DK-D.us_locals1", "K30DT-D.us_locals1", "KAZT-CD.us_locals1", "KAZT-DT.us_locals1"]},
    "KBAK.us": {"display": "KBAK-DT", "sources": [["US_LOCALS1", "KBAK-DT.us_locals1"]], "aliases": ["KBAK-DT.us_locals1"]},
    "KBBV.us": {"display": "KBBV-CD", "sources": [["US_LOCALS1", "KBBV-CD.us_locals1"], ["US_LOCALS1", "KSOY-LD.us_locals1"], ["US_LOCALS1", "KUPT-DT.us_locals1"]], "aliases": ["KBBV-CD.us_locals1", "KSOY-LD.us_locals1", "KUPT-DT.us_locals1"]},
    "KBDI.us": {"display": "KBDI-DT", "sources": [["US_LOCALS1", "KBDI-DT.us_locals1"], ["US_LOCALS1", "K10PM-D.us_locals1"], ["US_LOCALS1", "K31IQ-D.us_locals1"], ["US_LOCALS1", "K48MN-D.us_locals1"], ["US_LOCALS1", "K31KM-D.us_locals1"]], "aliases": ["K10PM-D.us_locals1", "K31IQ-D.us_locals1", "K31KM-D.us_locals1", "K48MN-D.us_locals1", "KBDI-DT.us_locals1"]},
    "KBEH.us": {"display": "KBEH-DT", "sources": [["US_LOCALS1", "KBEH-DT.us_locals1"], ["US_LOCALS1", "KBTV-CD.us_locals1"], ["US_LOCALS1", "K33LN-D.us_locals1"], ["US_LOCALS1", "K25NG-D.us_locals1"], ["US_LOCALS1", "K33LD-D.us_locals1"]], "aliases": ["K25NG-D.us_locals1", "K33LD-D.us_locals1", "K33LN-D.us_locals1", "KBEH-DT.us_locals1", "KBTV-CD.us_locals1"]},
    "KBFD.us": {"display": "KBFD-DT", "sources": [["US_LOCALS1", "KBFD-DT.us_locals1"]], "aliases": ["KBFD-DT.us_locals1"]},
    "KBFX.us": {"display": "KBFX-CD", "sources": [["US_LOCALS1", "KBFX-CD.us_locals1"]], "aliases": ["KBFX-CD.us_locals1"]},
    "KBID.us": {"display": "KBID-LD", "sources": [["US_LOCALS1", "KBID-LD.us_locals1"]], "aliases": ["KBID-LD.us_locals1"]},
    "KBJR.2.us": {"display": "KBJR-DT2", "sources": [["US_LOCALS1", "KBJR-DT2.us_locals1"]], "aliases": ["KBJR-DT2.us_locals1"]},
    "KBLR.us": {"display": "KBLR-DT", "sources": [["US_LOCALS1", "KBLR-DT.us_locals1"]], "aliases": ["KBLR-DT.us_locals1"]},
    "KBME.us": {"display": "KBME-DT", "sources": [["US_LOCALS1", "KBME-DT.us_locals1"]], "aliases": ["KBME-DT.us_locals1"]},
    "KBMT.2.us": {"display": "KBMT-DT2", "sources": [["US_LOCALS1", "KBMT-DT2.us_locals1"]], "aliases": ["KBMT-DT2.us_locals1"]},
    "KBMT.us": {"display": "KBMT-DT", "sources": [["US_LOCALS1", "KBMT-DT.us_locals1"]], "aliases": ["KBMT-DT.us_locals1"]},
    "KBMY.2.us": {"display": "KBMY-DT2", "sources": [["US_LOCALS1", "KBMY-DT2.us_locals1"]], "aliases": ["KBMY-DT2.us_locals1"]},
    "KBMY.us": {"display": "KBMY-DT", "sources": [["US_LOCALS1", "KBMY-DT.us_locals1"], ["US_LOCALS1", "KMCY-DT.us_locals1"]], "aliases": ["KBMY-DT.us_locals1", "KMCY-DT.us_locals1"]},
    "KBNS.us": {"display": "KBNS-CD", "sources": [["US_LOCALS1", "KBNS-CD.us_locals1"]], "aliases": ["KBNS-CD.us_locals1"]},
    "KBNT.us": {"display": "KBNT-CD", "sources": [["US_LOCALS1", "KBNT-CD.us_locals1"]], "aliases": ["KBNT-CD.us_locals1"]},
    "KBOP.us": {"display": "KBOP-LD", "sources": [["US_LOCALS1", "KBOP-LD.us_locals1"]], "aliases": ["KBOP-LD.us_locals1"]},
    "KBRR.us": {"display": "KBRR-DT", "sources": [["US_LOCALS1", "KBRR-DT.us_locals1"], ["US_LOCALS1", "KNRR-DT.us_locals1"], ["US_LOCALS1", "K46BV-D.us_locals1"], ["US_LOCALS1", "KJRR-DT.us_locals1"], ["US_LOCALS1", "KVRR-DT.us_locals1"]], "aliases": ["K46BV-D.us_locals1", "KBRR-DT.us_locals1", "KJRR-DT.us_locals1", "KNRR-DT.us_locals1", "KVRR-DT.us_locals1"]},
    "KBS.World.24.us": {"display": "KBS World 24", "sources": [["US2", "KBS.World.24.us2"]], "aliases": ["KBS.World.24.us2"]},
    "KBSI.us": {"display": "KBSI-DT", "sources": [["US_LOCALS1", "KBSI-DT.us_locals1"]], "aliases": ["KBSI-DT.us_locals1"]},
    "KBSV.us": {"display": "KBSV-DT", "sources": [["US_LOCALS1", "KBSV-DT.us_locals1"]], "aliases": ["KBSV-DT.us_locals1"]},
    "KBTC.us": {"display": "KBTC-DT", "sources": [["US_LOCALS1", "KBTC-DT.us_locals1"], ["US_LOCALS1", "KCKA-DT.us_locals1"], ["US_LOCALS1", "KBTC-LD.us_locals1"], ["US_LOCALS1", "K18NJ-D.us_locals1"]], "aliases": ["K18NJ-D.us_locals1", "KBTC-DT.us_locals1", "KBTC-LD.us_locals1", "KCKA-DT.us_locals1"]},
    "KBTF.us": {"display": "KBTF-CD", "sources": [["US_LOCALS1", "KBTF-CD.us_locals1"]], "aliases": ["KBTF-CD.us_locals1"]},
    "KBTR.us": {"display": "KBTR-CD", "sources": [["US_LOCALS1", "KBTR-CD.us_locals1"]], "aliases": ["KBTR-CD.us_locals1"]},
    "KBTX.us": {"display": "KBTX-DT", "sources": [["US_LOCALS1", "KBTX-DT.us_locals1"]], "aliases": ["KBTX-DT.us_locals1"]},
    "KBZO.us": {"display": "KBZO-LD", "sources": [["US_LOCALS1", "KBZO-LD.us_locals1"]], "aliases": ["KBZO-LD.us_locals1"]},
    "KCAU.us": {"display": "KCAU-DT", "sources": [["US_LOCALS1", "KCAU-DT.us_locals1"]], "aliases": ["KCAU-DT.us_locals1"]},
    "KCBA.us": {"display": "KCBA-DT", "sources": [["US_LOCALS1", "KCBA-DT.us_locals1"]], "aliases": ["KCBA-DT.us_locals1"]},
    "KCBD.us": {"display": "KCBD-DT", "sources": [["US_LOCALS1", "KCBD-DT.us_locals1"]], "aliases": ["KCBD-DT.us_locals1"]},
    "KCBS.us": {"display": "KCBS (CBS) Los Angeles", "sources": [["US_LOCALS1", "KCBS-DT.us_locals1"], ["US_LOCALS1", "K18LE-D.us_locals1"], ["US_LOCALS1", "K41CB-D.us_locals1"], ["US_LOCALS1", "K22NA-D.us_locals1"]], "aliases": ["K18LE-D.us_locals1", "K22NA-D.us_locals1", "K41CB-D.us_locals1", "KCBS-DT.us_locals1"]},
    "KCBY.us": {"display": "KCBY-DT", "sources": [["US_LOCALS1", "KCBY-DT.us_locals1"], ["US_LOCALS1", "KPIC-LD.us_locals1"], ["US_LOCALS1", "KVAL-DT.us_locals1"], ["US_LOCALS1", "K40IT-D.us_locals1"], ["US_LOCALS1", "K46IP-D.us_locals1"], ["US_LOCALS1", "KPIC-DT.us_locals1"]], "aliases": ["K40IT-D.us_locals1", "K46IP-D.us_locals1", "KCBY-DT.us_locals1", "KPIC-DT.us_locals1", "KPIC-LD.us_locals1", "KVAL-DT.us_locals1"]},
    "KCCI.us": {"display": "KCCI-DT", "sources": [["US_LOCALS1", "KCCI-DT.us_locals1"]], "aliases": ["KCCI-DT.us_locals1"]},
    "KCDO.us": {"display": "KCDO-DT", "sources": [["US_LOCALS1", "KCDO-DT.us_locals1"], ["US_LOCALS1", "KSBS-CD.us_locals1"]], "aliases": ["KCDO-DT.us_locals1", "KSBS-CD.us_locals1"]},
    "KCDT.us": {"display": "KCDT-DT", "sources": [["US_LOCALS1", "KCDT-DT.us_locals1"], ["US_LOCALS1", "K25NZ-D.us_locals1"], ["US_LOCALS1", "KUID-DT.us_locals1"], ["US_LOCALS1", "K42GT-D.us_locals1"]], "aliases": ["K25NZ-D.us_locals1", "K42GT-D.us_locals1", "KCDT-DT.us_locals1", "KUID-DT.us_locals1"]},
    "KCEC.us": {"display": "KCEC-DT", "sources": [["US_LOCALS1", "KCEC-DT.us_locals1"]], "aliases": ["KCEC-DT.us_locals1"]},
    "KCEN.us": {"display": "KCEN-DT", "sources": [["US_LOCALS1", "KCEN-DT.us_locals1"], ["US_LOCALS1", "KAGS-LD.us_locals1"]], "aliases": ["KAGS-LD.us_locals1", "KCEN-DT.us_locals1"]},
    "KCFT.us": {"display": "KCFT-CD", "sources": [["US_LOCALS1", "KCFT-CD.us_locals1"]], "aliases": ["KCFT-CD.us_locals1"]},
    "KCHF.us": {"display": "KCHF-DT", "sources": [["US_LOCALS1", "KCHF-DT.us_locals1"]], "aliases": ["KCHF-DT.us_locals1"]},
    "KCIB.us": {"display": "KCIB-LD", "sources": [["US_LOCALS1", "KCIB-LD.us_locals1"]], "aliases": ["KCIB-LD.us_locals1"]},
    "KCJO.us": {"display": "KCJO-LD", "sources": [["US_LOCALS1", "KCJO-LD.us_locals1"]], "aliases": ["KCJO-LD.us_locals1"]},
    "KCLO.us": {"display": "KCLO-DT", "sources": [["US_LOCALS1", "KCLO-DT.us_locals1"]], "aliases": ["KCLO-DT.us_locals1"]},
    "KCNL.us": {"display": "KCNL-LD", "sources": [["US_LOCALS1", "KCNL-LD.us_locals1"]], "aliases": ["KCNL-LD.us_locals1"]},
    "KCOR.us": {"display": "KCOR-CD", "sources": [["US_LOCALS1", "KCOR-CD.us_locals1"], ["US_LOCALS1", "KNIC-DT.us_locals1"]], "aliases": ["KCOR-CD.us_locals1", "KNIC-DT.us_locals1"]},
    "KCOS.us": {"display": "KCOS-DT", "sources": [["US_LOCALS1", "KCOS-DT.us_locals1"]], "aliases": ["KCOS-DT.us_locals1"]},
    "KCPM.us": {"display": "KCPM-DT", "sources": [["US_LOCALS1", "KCPM-DT.us_locals1"]], "aliases": ["KCPM-DT.us_locals1"]},
    "KCPT.us": {"display": "KCPT-DT", "sources": [["US_LOCALS1", "KCPT-DT.us_locals1"]], "aliases": ["KCPT-DT.us_locals1"]},
    "KCRA.us": {"display": "KCRA-DT", "sources": [["US_LOCALS1", "KCRA-DT.us_locals1"]], "aliases": ["KCRA-DT.us_locals1"]},
    "KCRG.us": {"display": "KCRG-DT", "sources": [["US_LOCALS1", "KCRG-DT.us_locals1"]], "aliases": ["KCRG-DT.us_locals1"]},
    "KCRP.us": {"display": "KCRP-CD", "sources": [["US_LOCALS1", "KCRP-CD.us_locals1"], ["US_LOCALS1", "WUTH-CD.us_locals1"]], "aliases": ["KCRP-CD.us_locals1", "WUTH-CD.us_locals1"]},
    "KCTU.us": {"display": "KCTU-LD", "sources": [["US_LOCALS1", "KCTU-LD.us_locals1"]], "aliases": ["KCTU-LD.us_locals1"]},
    "KCTV.us": {"display": "KCTV-DT", "sources": [["US_LOCALS1", "KCTV-DT.us_locals1"]], "aliases": ["KCTV-DT.us_locals1"]},
    "KCVB.us": {"display": "KCVB-CD", "sources": [["US_LOCALS1", "KCVB-CD.us_locals1"]], "aliases": ["KCVB-CD.us_locals1"]},
    "KCVH.us": {"display": "KCVH-LD", "sources": [["US_LOCALS1", "KCVH-LD.us_locals1"]], "aliases": ["KCVH-LD.us_locals1"]},
    "KCWE.us": {"display": "KCWE-DT", "sources": [["US_LOCALS1", "KCWE-DT.us_locals1"]], "aliases": ["KCWE-DT.us_locals1"]},
    "KCWH.us": {"display": "KCWH-LD", "sources": [["US_LOCALS1", "KCWH-LD.us_locals1"]], "aliases": ["KCWH-LD.us_locals1"]},
    "KCWI.us": {"display": "KCWI-DT", "sources": [["US_LOCALS1", "KCWI-DT.us_locals1"]], "aliases": ["KCWI-DT.us_locals1"]},
    "KCWL.us": {"display": "KCWL-LD", "sources": [["US_LOCALS1", "KCWL-LD.us_locals1"]], "aliases": ["KCWL-LD.us_locals1"]},
    "KCWO.us": {"display": "KCWO-DT", "sources": [["US_LOCALS1", "KCWO-DT.us_locals1"]], "aliases": ["KCWO-DT.us_locals1"]},
    "KCWQ.us": {"display": "KCWQ-LD", "sources": [["US_LOCALS1", "KCWQ-LD.us_locals1"], ["US_LOCALS1", "KDFX-CD.us_locals1"]], "aliases": ["KCWQ-LD.us_locals1", "KDFX-CD.us_locals1"]},
    "KCWT.us": {"display": "KCWT-CD", "sources": [["US_LOCALS1", "KCWT-CD.us_locals1"]], "aliases": ["KCWT-CD.us_locals1"]},
    "KCWX.us": {"display": "KCWX-DT", "sources": [["US_LOCALS1", "KCWX-DT.us_locals1"]], "aliases": ["KCWX-DT.us_locals1"]},
    "KCWY.us": {"display": "KCWY-DT", "sources": [["US_LOCALS1", "KCWY-DT.us_locals1"], ["US_LOCALS1", "K28HL-D.us_locals1"]], "aliases": ["K28HL-D.us_locals1", "KCWY-DT.us_locals1"]},
    "KCYH.us": {"display": "KCYH-LD", "sources": [["US_LOCALS1", "KCYH-LD.us_locals1"], ["US_LOCALS1", "K25PV-D.us_locals1"], ["US_LOCALS1", "K27JP-D.us_locals1"], ["US_LOCALS1", "K34GM-D.us_locals1"], ["US_LOCALS1", "K34IC-D.us_locals1"], ["US_LOCALS1", "K14QT-D.us_locals1"], ["US_LOCALS1", "K21MP-D.us_locals1"], ["US_LOCALS1", "W15BU-D.us_locals1"], ["US_LOCALS1", "K20KF-D.us_locals1"], ["US_LOCALS1", "K23CU-D.us_locals1"], ["US_LOCALS1", "K36NE-D.us_locals1"], ["US_LOCALS1", "K40KC-D.us_locals1"], ["US_LOCALS1", "KLFB-LD.us_locals1"], ["US_LOCALS1", "K25FP-D.us_locals1"], ["US_LOCALS1", "W23BV-CD.us_locals1"], ["US_LOCALS1", "W14CX-D.us_locals1"], ["US_LOCALS1", "K25NK-D.us_locals1"], ["US_LOCALS1", "K25LG-D.us_locals1"], ["US_LOCALS1", "K41MM-D.us_locals1"], ["US_LOCALS1", "W15EA-D.us_locals1"], ["US_LOCALS1", "K31KW-D.us_locals1"], ["US_LOCALS1", "K34KZ-D.us_locals1"], ["US_LOCALS1", "K19KP-D.us_locals1"], ["US_LOCALS1", "K44GH-D.us_locals1"], ["US_LOCALS1", "K08MM-D.us_locals1"]], "aliases": ["K08MM-D.us_locals1", "K14QT-D.us_locals1", "K19KP-D.us_locals1", "K20KF-D.us_locals1", "K21MP-D.us_locals1", "K23CU-D.us_locals1", "K25FP-D.us_locals1", "K25LG-D.us_locals1", "K25NK-D.us_locals1", "K25PV-D.us_locals1", "K27JP-D.us_locals1", "K31KW-D.us_locals1", "K34GM-D.us_locals1", "K34IC-D.us_locals1", "K34KZ-D.us_locals1", "K36NE-D.us_locals1", "K40KC-D.us_locals1", "K41MM-D.us_locals1", "K44GH-D.us_locals1", "KCYH-LD.us_locals1", "KLFB-LD.us_locals1", "W14CX-D.us_locals1", "W15BU-D.us_locals1", "W15EA-D.us_locals1", "W23BV-CD.us_locals1"]},
    "KCYU.us": {"display": "KCYU-DT", "sources": [["US_LOCALS1", "KCYU-DT.us_locals1"], ["US_LOCALS1", "KFFX-DT.us_locals1"], ["US_LOCALS1", "KBWU-LD.us_locals1"], ["US_LOCALS1", "K23FH-D.us_locals1"]], "aliases": ["K23FH-D.us_locals1", "KBWU-LD.us_locals1", "KCYU-DT.us_locals1", "KFFX-DT.us_locals1"]},
    "KDAF.us": {"display": "KDAF (CW) Dallas-Fort Worth", "sources": [["US_LOCALS1", "KDAF-DT.us_locals1"]], "aliases": ["KDAF-DT.us_locals1"]},
    "KDBC.us": {"display": "KDBC-DT", "sources": [["US_LOCALS1", "KDBC-DT.us_locals1"]], "aliases": ["KDBC-DT.us_locals1"]},
    "KDCG.us": {"display": "KDCG-CD", "sources": [["US_LOCALS1", "KDCG-CD.us_locals1"]], "aliases": ["KDCG-CD.us_locals1"]},
    "KDCK.us": {"display": "KDCK-DT", "sources": [["US_LOCALS1", "KDCK-DT.us_locals1"], ["US_LOCALS1", "KOOD-DT.us_locals1"], ["US_LOCALS1", "KWKS-DT.us_locals1"], ["US_LOCALS1", "KSWK-DT.us_locals1"]], "aliases": ["KDCK-DT.us_locals1", "KOOD-DT.us_locals1", "KSWK-DT.us_locals1", "KWKS-DT.us_locals1"]},
    "KDEN.us": {"display": "KDEN-DT", "sources": [["US_LOCALS1", "KDEN-DT.us_locals1"]], "aliases": ["KDEN-DT.us_locals1"]},
    "KDFI.us": {"display": "KDFI-DT", "sources": [["US_LOCALS1", "KDFI-DT.us_locals1"]], "aliases": ["KDFI-DT.us_locals1"]},
    "KDFW.us": {"display": "KDFW (FOX) Dallas-Fort Worth", "sources": [["US_LOCALS1", "KDFW-DT.us_locals1"]], "aliases": ["KDFW-DT.us_locals1"]},
    "KDJT.us": {"display": "KDJT-CD", "sources": [["US_LOCALS1", "KDJT-CD.us_locals1"]], "aliases": ["KDJT-CD.us_locals1"]},
    "KDKA.us": {"display": "KDKA-DT", "sources": [["US_LOCALS1", "KDKA-DT.us_locals1"]], "aliases": ["KDKA-DT.us_locals1"]},
    "KDKZ.us": {"display": "KDKZ-LD", "sources": [["US_LOCALS1", "KDKZ-LD.us_locals1"]], "aliases": ["KDKZ-LD.us_locals1"]},
    "KDLH.us": {"display": "KDLH-DT", "sources": [["US_LOCALS1", "KDLH-DT.us_locals1"]], "aliases": ["KDLH-DT.us_locals1"]},
    "KDNL.us": {"display": "KDNL-DT", "sources": [["US_LOCALS1", "KDNL-DT.us_locals1"]], "aliases": ["KDNL-DT.us_locals1"]},
    "KDNU.us": {"display": "KDNU-LD", "sources": [["US_LOCALS1", "KDNU-LD.us_locals1"]], "aliases": ["KDNU-LD.us_locals1"]},
    "KDOS.us": {"display": "KDOS-LD", "sources": [["US_LOCALS1", "KDOS-LD.us_locals1"], ["US_LOCALS1", "KTVW-CD.us_locals1"], ["US_LOCALS1", "KTVW-DT.us_locals1"]], "aliases": ["KDOS-LD.us_locals1", "KTVW-CD.us_locals1", "KTVW-DT.us_locals1"]},
    "KDPH.us": {"display": "KDPH-LD", "sources": [["US_LOCALS1", "KDPH-LD.us_locals1"]], "aliases": ["KDPH-LD.us_locals1"]},
    "KDSM.us": {"display": "KDSM-DT", "sources": [["US_LOCALS1", "KDSM-DT.us_locals1"]], "aliases": ["KDSM-DT.us_locals1"]},
    "KDTF.us": {"display": "KDTF-LD", "sources": [["US_LOCALS1", "KDTF-LD.us_locals1"]], "aliases": ["KDTF-LD.us_locals1"]},
    "KDTL.us": {"display": "KDTL-LD", "sources": [["US_LOCALS1", "KDTL-LD.us_locals1"]], "aliases": ["KDTL-LD.us_locals1"]},
    "KDTP.us": {"display": "KDTP-DT", "sources": [["US_LOCALS1", "KDTP-DT.us_locals1"]], "aliases": ["KDTP-DT.us_locals1"]},
    "KDTV.us": {"display": "KDTV-DT", "sources": [["US_LOCALS1", "KDTV-DT.us_locals1"], ["US_LOCALS1", "KDTV-CD.us_locals1"]], "aliases": ["KDTV-CD.us_locals1", "KDTV-DT.us_locals1"]},
    "KDYS.us": {"display": "KDYS-LD", "sources": [["US_LOCALS1", "KDYS-LD.us_locals1"]], "aliases": ["KDYS-LD.us_locals1"]},
    "KEBK.us": {"display": "KEBK-LD", "sources": [["US_LOCALS1", "KEBK-LD.us_locals1"]], "aliases": ["KEBK-LD.us_locals1"]},
    "KECI.us": {"display": "KECI-DT", "sources": [["US_LOCALS1", "KECI-DT.us_locals1"], ["US_LOCALS1", "K29ID-D.us_locals1"], ["US_LOCALS1", "K05AH-D.us_locals1"], ["US_LOCALS1", "K16GJ-D.us_locals1"], ["US_LOCALS1", "KCFW-DT.us_locals1"], ["US_LOCALS1", "K11JP-D.us_locals1"], ["US_LOCALS1", "KDBZ-CD.us_locals1"], ["US_LOCALS1", "KTVM-DT.us_locals1"], ["US_LOCALS1", "K13KP-D.us_locals1"], ["US_LOCALS1", "K12AA-D.us_locals1"], ["US_LOCALS1", "K34FI-DT.us_locals1"], ["US_LOCALS1", "K14IU-D.us_locals1"], ["US_LOCALS1", "K18KD-D.us_locals1"]], "aliases": ["K05AH-D.us_locals1", "K11JP-D.us_locals1", "K12AA-D.us_locals1", "K13KP-D.us_locals1", "K14IU-D.us_locals1", "K16GJ-D.us_locals1", "K18KD-D.us_locals1", "K29ID-D.us_locals1", "K34FI-DT.us_locals1", "KCFW-DT.us_locals1", "KDBZ-CD.us_locals1", "KECI-DT.us_locals1", "KTVM-DT.us_locals1"]},
    "KECY.2.us": {"display": "KECY-DT2", "sources": [["US_LOCALS1", "KECY-DT2.us_locals1"]], "aliases": ["KECY-DT2.us_locals1"]},
    "KECY.us": {"display": "KECY-DT", "sources": [["US_LOCALS1", "KECY-DT.us_locals1"]], "aliases": ["KECY-DT.us_locals1"]},
    "KEDT.us": {"display": "KEDT-DT", "sources": [["US_LOCALS1", "KEDT-DT.us_locals1"]], "aliases": ["KEDT-DT.us_locals1"]},
    "KEEN.us": {"display": "KEEN-CD", "sources": [["US_LOCALS1", "KEEN-CD.us_locals1"]], "aliases": ["KEEN-CD.us_locals1"]},
    "KEGS.us": {"display": "KEGS-LD", "sources": [["US_LOCALS1", "KEGS-LD.us_locals1"]], "aliases": ["KEGS-LD.us_locals1"]},
    "KEGW.us": {"display": "KEGW-CD", "sources": [["US_LOCALS1", "KEGW-CD.us_locals1"], ["US_LOCALS1", "KKYK-CD.us_locals1"]], "aliases": ["KEGW-CD.us_locals1", "KKYK-CD.us_locals1"]},
    "KELO.us": {"display": "KELO-DT", "sources": [["US_LOCALS1", "KELO-DT.us_locals1"], ["US_LOCALS1", "KPLO-DT.us_locals1"], ["US_LOCALS1", "KDLO-DT.us_locals1"]], "aliases": ["KDLO-DT.us_locals1", "KELO-DT.us_locals1", "KPLO-DT.us_locals1"]},
    "KEMO.us": {"display": "KEMO-DT", "sources": [["US_LOCALS1", "KEMO-DT.us_locals1"]], "aliases": ["KEMO-DT.us_locals1"]},
    "KENS.us": {"display": "KENS-DT", "sources": [["US_LOCALS1", "KENS-DT.us_locals1"]], "aliases": ["KENS-DT.us_locals1"]},
    "KENW.us": {"display": "KENW-DT", "sources": [["US_LOCALS1", "KENW-DT.us_locals1"], ["US_LOCALS1", "K35GU-D.us_locals1"], ["US_LOCALS1", "K23MV-D.us_locals1"], ["US_LOCALS1", "K31GS-D.us_locals1"], ["US_LOCALS1", "K34EZ-D.us_locals1"]], "aliases": ["K23MV-D.us_locals1", "K31GS-D.us_locals1", "K34EZ-D.us_locals1", "K35GU-D.us_locals1", "KENW-DT.us_locals1"]},
    "KEQI.us": {"display": "KEQI-LD", "sources": [["US_LOCALS1", "KEQI-LD.us_locals1"]], "aliases": ["KEQI-LD.us_locals1"]},
    "KERA.us": {"display": "KERA (PBS) Dallas-Fort Worth", "sources": [["US_LOCALS1", "KERA-DT.us_locals1"], ["US_LOCALS1", "K26NK-D.us_locals1"]], "aliases": ["K26NK-D.us_locals1", "KERA-DT.us_locals1"]},
    "KERO.us": {"display": "KERO-DT", "sources": [["US_LOCALS1", "KERO-DT.us_locals1"], ["US_LOCALS1", "KZKC-LD.us_locals1"]], "aliases": ["KERO-DT.us_locals1", "KZKC-LD.us_locals1"]},
    "KESD.us": {"display": "KESD-DT", "sources": [["US_LOCALS1", "KESD-DT.us_locals1"], ["US_LOCALS1", "KBHE-DT.us_locals1"], ["US_LOCALS1", "KDSD-DT.us_locals1"], ["US_LOCALS1", "KTSD-DT.us_locals1"], ["US_LOCALS1", "KPSD-DT.us_locals1"], ["US_LOCALS1", "KCSD-DT.us_locals1"], ["US_LOCALS1", "KUSD-DT.us_locals1"], ["US_LOCALS1", "KQSD-DT.us_locals1"]], "aliases": ["KBHE-DT.us_locals1", "KCSD-DT.us_locals1", "KDSD-DT.us_locals1", "KESD-DT.us_locals1", "KPSD-DT.us_locals1", "KQSD-DT.us_locals1", "KTSD-DT.us_locals1", "KUSD-DT.us_locals1"]},
    "KESE.us": {"display": "KESE-LD", "sources": [["US_LOCALS1", "KESE-LD.us_locals1"]], "aliases": ["KESE-LD.us_locals1"]},
    "KESQ.us": {"display": "KESQ-DT", "sources": [["US_LOCALS1", "KESQ-DT.us_locals1"], ["US_LOCALS1", "KESQ-DT3.us_locals1"]], "aliases": ["KESQ-DT.us_locals1", "KESQ-DT3.us_locals1"]},
    "KETA.3.us": {"display": "KETADT3", "sources": [["US_LOCALS1", "KETADT3.us_locals1"]], "aliases": ["KETADT3.us_locals1"]},
    "KETC.us": {"display": "KETC-DT", "sources": [["US_LOCALS1", "KETC-DT.us_locals1"]], "aliases": ["KETC-DT.us_locals1"]},
    "KETD.us": {"display": "KETD-DT", "sources": [["US_LOCALS1", "KETD-DT.us_locals1"]], "aliases": ["KETD-DT.us_locals1"]},
    "KETF.us": {"display": "KETF-CD", "sources": [["US_LOCALS1", "KETF-CD.us_locals1"]], "aliases": ["KETF-CD.us_locals1"]},
    "KETG.us": {"display": "KETG-DT", "sources": [["US_LOCALS1", "KETG-DT.us_locals1"], ["US_LOCALS1", "KTEJ-DT.us_locals1"], ["US_LOCALS1", "KAFT-DT.us_locals1"], ["US_LOCALS1", "KEMV-DT.us_locals1"], ["US_LOCALS1", "KETZ-DT.us_locals1"], ["US_LOCALS1", "KETS-DT.us_locals1"]], "aliases": ["KAFT-DT.us_locals1", "KEMV-DT.us_locals1", "KETG-DT.us_locals1", "KETS-DT.us_locals1", "KETZ-DT.us_locals1", "KTEJ-DT.us_locals1"]},
    "KETH.us": {"display": "KETH-DT", "sources": [["US_LOCALS1", "KETH-DT.us_locals1"]], "aliases": ["KETH-DT.us_locals1"]},
    "KETK.us": {"display": "KETK-DT", "sources": [["US_LOCALS1", "KETK-DT.us_locals1"]], "aliases": ["KETK-DT.us_locals1"]},
    "KETV.us": {"display": "KETV-DT", "sources": [["US_LOCALS1", "KETV-DT.us_locals1"]], "aliases": ["KETV-DT.us_locals1"]},
    "KEVC.us": {"display": "KEVC-CD", "sources": [["US_LOCALS1", "KEVC-CD.us_locals1"]], "aliases": ["KEVC-CD.us_locals1"]},
    "KEVN.us": {"display": "KEVN-LD", "sources": [["US_LOCALS1", "KEVN-LD.us_locals1"]], "aliases": ["KEVN-LD.us_locals1"]},
    "KEXT.us": {"display": "KEXT-CD", "sources": [["US_LOCALS1", "KEXT-CD.us_locals1"]], "aliases": ["KEXT-CD.us_locals1"]},
    "KEYC.us": {"display": "KEYC-DT", "sources": [["US_LOCALS1", "KEYC-DT.us_locals1"]], "aliases": ["KEYC-DT.us_locals1"]},
    "KEYE.us": {"display": "KEYE-DT", "sources": [["US_LOCALS1", "KEYE-DT.us_locals1"]], "aliases": ["KEYE-DT.us_locals1"]},
    "KEYT.2.us": {"display": "KEYT-DT2", "sources": [["US_LOCALS1", "KEYT-DT2.us_locals1"]], "aliases": ["KEYT-DT2.us_locals1"]},
    "KEYU.us": {"display": "KEYU-DT", "sources": [["US_LOCALS1", "KEYU-DT.us_locals1"]], "aliases": ["KEYU-DT.us_locals1"]},
    "KFAA.us": {"display": "KFAA-DT", "sources": [["US_LOCALS1", "KFAA-DT.us_locals1"]], "aliases": ["KFAA-DT.us_locals1"]},
    "KFAZ.us": {"display": "KFAZ-CD", "sources": [["US_LOCALS1", "KFAZ-CD.us_locals1"], ["US_LOCALS1", "KGOF-LD.us_locals1"]], "aliases": ["KFAZ-CD.us_locals1", "KGOF-LD.us_locals1"]},
    "KFBB.2.us": {"display": "KFBB-DT2", "sources": [["US_LOCALS1", "KFBB-DT2.us_locals1"]], "aliases": ["KFBB-DT2.us_locals1"]},
    "KFBI.us": {"display": "KFBI-LD", "sources": [["US_LOCALS1", "KFBI-LD.us_locals1"]], "aliases": ["KFBI-LD.us_locals1"]},
    "KFDA.us": {"display": "KFDA-DT", "sources": [["US_LOCALS1", "KFDA-DT.us_locals1"], ["US_LOCALS1", "KZBZ-CD.us_locals1"]], "aliases": ["KFDA-DT.us_locals1", "KZBZ-CD.us_locals1"]},
    "KFDM.us": {"display": "KFDM-DT", "sources": [["US_LOCALS1", "KFDM-DT.us_locals1"]], "aliases": ["KFDM-DT.us_locals1"]},
    "KFDX.us": {"display": "KFDX-DT", "sources": [["US_LOCALS1", "KFDX-DT.us_locals1"]], "aliases": ["KFDX-DT.us_locals1"]},
    "KFDY.us": {"display": "KFDY-LD", "sources": [["US_LOCALS1", "KFDY-LD.us_locals1"], ["US_LOCALS1", "KMJF-LD.us_locals1"], ["US_LOCALS1", "KOHA-LD.us_locals1"], ["US_LOCALS1", "KWBE-LD.us_locals1"]], "aliases": ["KFDY-LD.us_locals1", "KMJF-LD.us_locals1", "KOHA-LD.us_locals1", "KWBE-LD.us_locals1"]},
    "KFLL.us": {"display": "KFLL-LD", "sources": [["US_LOCALS1", "KFLL-LD.us_locals1"]], "aliases": ["KFLL-LD.us_locals1"]},
    "KFMB.us": {"display": "KFMB-DT", "sources": [["US_LOCALS1", "KFMB-DT.us_locals1"]], "aliases": ["KFMB-DT.us_locals1"]},
    "KFMS.us": {"display": "KFMS-LD", "sources": [["US_LOCALS1", "KFMS-LD.us_locals1"]], "aliases": ["KFMS-LD.us_locals1"]},
    "KFOL.us": {"display": "KFOL-CD", "sources": [["US_LOCALS1", "KFOL-CD.us_locals1"]], "aliases": ["KFOL-CD.us_locals1"]},
    "KFOR.us": {"display": "KFOR-DT", "sources": [["US_LOCALS1", "KFOR-DT.us_locals1"], ["US_LOCALS1", "K32OF-D.us_locals1"], ["US_LOCALS1", "K40JP-D.us_locals1"], ["US_LOCALS1", "K34JJ-D.us_locals1"], ["US_LOCALS1", "K23IZ-D.us_locals1"]], "aliases": ["K23IZ-D.us_locals1", "K32OF-D.us_locals1", "K34JJ-D.us_locals1", "K40JP-D.us_locals1", "KFOR-DT.us_locals1"]},
    "KFOX.us": {"display": "KFOX-DT", "sources": [["US_LOCALS1", "KFOX-DT.us_locals1"]], "aliases": ["KFOX-DT.us_locals1"]},
    "KFRE.us": {"display": "KFRE-DT", "sources": [["US_LOCALS1", "KFRE-DT.us_locals1"]], "aliases": ["KFRE-DT.us_locals1"]},
    "KFSF.us": {"display": "KFSF-DT", "sources": [["US_LOCALS1", "KFSF-DT.us_locals1"]], "aliases": ["KFSF-DT.us_locals1"]},
    "KFSM.us": {"display": "KFSM-DT", "sources": [["US_LOCALS1", "KFSM-DT.us_locals1"]], "aliases": ["KFSM-DT.us_locals1"]},
    "KFSN.us": {"display": "KFSN-DT", "sources": [["US_LOCALS1", "KFSN-DT.us_locals1"]], "aliases": ["KFSN-DT.us_locals1"]},
    "KFTA.us": {"display": "KFTA-DT", "sources": [["US_LOCALS1", "KFTA-DT.us_locals1"]], "aliases": ["KFTA-DT.us_locals1"]},
    "KFTH.us": {"display": "KFTH-DT", "sources": [["US_LOCALS1", "KFTH-DT.us_locals1"]], "aliases": ["KFTH-DT.us_locals1"]},
    "KFTS.us": {"display": "KFTS-DT", "sources": [["US_LOCALS1", "KFTS-DT.us_locals1"], ["US_LOCALS1", "K19HS-D.us_locals1"], ["US_LOCALS1", "KSYS-LD.us_locals1"], ["US_LOCALS1", "KSYS-DT.us_locals1"]], "aliases": ["K19HS-D.us_locals1", "KFTS-DT.us_locals1", "KSYS-DT.us_locals1", "KSYS-LD.us_locals1"]},
    "KFTU.us": {"display": "KFTU-CD", "sources": [["US_LOCALS1", "KFTU-CD.us_locals1"], ["US_LOCALS1", "KFPH-CD.us_locals1"], ["US_LOCALS1", "KFTU-DT.us_locals1"], ["US_LOCALS1", "KFPH-DT.us_locals1"]], "aliases": ["KFPH-CD.us_locals1", "KFPH-DT.us_locals1", "KFTU-CD.us_locals1", "KFTU-DT.us_locals1"]},
    "KFTV.us": {"display": "KFTV-DT", "sources": [["US_LOCALS1", "KFTV-DT.us_locals1"]], "aliases": ["KFTV-DT.us_locals1"]},
    "KFVE.us": {"display": "KFVE-DT", "sources": [["US_LOCALS1", "KFVE-DT.us_locals1"]], "aliases": ["KFVE-DT.us_locals1"]},
    "KFVS.us": {"display": "KFVS-DT", "sources": [["US_LOCALS1", "KFVS-DT.us_locals1"]], "aliases": ["KFVS-DT.us_locals1"]},
    "KFWD.us": {"display": "KFWD-DT", "sources": [["US_LOCALS1", "KFWD-DT.us_locals1"]], "aliases": ["KFWD-DT.us_locals1"]},
    "KFXB.us": {"display": "KFXB-DT", "sources": [["US_LOCALS1", "KFXB-DT.us_locals1"]], "aliases": ["KFXB-DT.us_locals1"]},
    "KFXK.us": {"display": "KFXK-DT", "sources": [["US_LOCALS1", "KFXK-DT.us_locals1"], ["US_LOCALS1", "KFXL-LD.us_locals1"]], "aliases": ["KFXK-DT.us_locals1", "KFXL-LD.us_locals1"]},
    "KFXL.us": {"display": "KFXL-DT", "sources": [["US_LOCALS1", "KFXL-DT.us_locals1"], ["US_LOCALS1", "KWNBDT-2.us_locals1"]], "aliases": ["KFXL-DT.us_locals1", "KWNBDT-2.us_locals1"]},
    "KFXO.us": {"display": "KFXO-CD", "sources": [["US_LOCALS1", "KFXO-CD.us_locals1"]], "aliases": ["KFXO-CD.us_locals1"]},
    "KFYR.us": {"display": "KFYR-DT", "sources": [["US_LOCALS1", "KFYR-DT.us_locals1"]], "aliases": ["KFYR-DT.us_locals1"]},
    "KGAN.2.us": {"display": "KGAN-DT2", "sources": [["US_LOCALS1", "KGAN-DT2.us_locals1"]], "aliases": ["KGAN-DT2.us_locals1"]},
    "KGAN.us": {"display": "KGAN-DT", "sources": [["US_LOCALS1", "KGAN-DT.us_locals1"]], "aliases": ["KGAN-DT.us_locals1"]},
    "KGBS.us": {"display": "KGBS-CD", "sources": [["US_LOCALS1", "KGBS-CD.us_locals1"], ["US_LOCALS1", "K18JL-D.us_locals1"], ["US_LOCALS1", "WQEK-LD.us_locals1"], ["US_LOCALS1", "KSKJ-CD.us_locals1"], ["US_LOCALS1", "WQEO-LD.us_locals1"], ["US_LOCALS1", "WUEK-LD.us_locals1"], ["US_LOCALS1", "WQAW-LD.us_locals1"], ["US_LOCALS1", "KHPK-LD.us_locals1"], ["US_LOCALS1", "KAUO-LD.us_locals1"], ["US_LOCALS1", "WEKA-LD.us_locals1"], ["US_LOCALS1", "WNCB-LD.us_locals1"], ["US_LOCALS1", "KRPG-LD.us_locals1"]], "aliases": ["K18JL-D.us_locals1", "KAUO-LD.us_locals1", "KGBS-CD.us_locals1", "KHPK-LD.us_locals1", "KRPG-LD.us_locals1", "KSKJ-CD.us_locals1", "WEKA-LD.us_locals1", "WNCB-LD.us_locals1", "WQAW-LD.us_locals1", "WQEK-LD.us_locals1", "WQEO-LD.us_locals1", "WUEK-LD.us_locals1"]},
    "KGBT.us": {"display": "KGBT-DT", "sources": [["US_LOCALS1", "KGBT-DT.us_locals1"]], "aliases": ["KGBT-DT.us_locals1"]},
    "KGCS.us": {"display": "KGCS-LD", "sources": [["US_LOCALS1", "KGCS-LD.us_locals1"]], "aliases": ["KGCS-LD.us_locals1"]},
    "KGCW.us": {"display": "KGCW-DT", "sources": [["US_LOCALS1", "KGCW-DT.us_locals1"]], "aliases": ["KGCW-DT.us_locals1"]},
    "KGEB.us": {"display": "KGEB-DT", "sources": [["US_LOCALS1", "KGEB-DT.us_locals1"]], "aliases": ["KGEB-DT.us_locals1"]},
    "KGET.us": {"display": "KGET-DT", "sources": [["US_LOCALS1", "KGET-DT.us_locals1"]], "aliases": ["KGET-DT.us_locals1"]},
    "KGEW.us": {"display": "KGEW-LD", "sources": [["US_LOCALS1", "KGEW-LD.us_locals1"]], "aliases": ["KGEW-LD.us_locals1"]},
    "KGHB.us": {"display": "KGHB-CD", "sources": [["US_LOCALS1", "KGHB-CD.us_locals1"]], "aliases": ["KGHB-CD.us_locals1"]},
    "KGJT.us": {"display": "KGJT-LD", "sources": [["US_LOCALS1", "KGJT-LD.us_locals1"]], "aliases": ["KGJT-LD.us_locals1"]},
    "KGKC.us": {"display": "KGKC-LD", "sources": [["US_LOCALS1", "KGKC-LD.us_locals1"]], "aliases": ["KGKC-LD.us_locals1"]},
    "KGMD.us": {"display": "KGMD-DT", "sources": [["US_LOCALS1", "KGMD-DT.us_locals1"], ["US_LOCALS1", "KGMV-DT.us_locals1"], ["US_LOCALS1", "KHII-DT.us_locals1"]], "aliases": ["KGMD-DT.us_locals1", "KGMV-DT.us_locals1", "KHII-DT.us_locals1"]},
    "KGNS.2.us": {"display": "KGNS-DT2", "sources": [["US_LOCALS1", "KGNS-DT2.us_locals1"]], "aliases": ["KGNS-DT2.us_locals1"]},
    "KGNS.us": {"display": "KGNS-DT", "sources": [["US_LOCALS1", "KGNS-DT.us_locals1"]], "aliases": ["KGNS-DT.us_locals1"]},
    "KGO.us": {"display": "KGO (ABC) San Francisco", "sources": [["US_LOCALS1", "KGO-DT.us_locals1"], ["US_LOCALS1", "KGO-LD.us_locals1"]], "aliases": ["KGO-DT.us_locals1", "KGO-LD.us_locals1"]},
    "KGPE.us": {"display": "KGPE-DT", "sources": [["US_LOCALS1", "KGPE-DT.us_locals1"]], "aliases": ["KGPE-DT.us_locals1"]},
    "KGRF.us": {"display": "KGRF-LD", "sources": [["US_LOCALS1", "KGRF-LD.us_locals1"]], "aliases": ["KGRF-LD.us_locals1"]},
    "KGTF.us": {"display": "KGTF-DT", "sources": [["US_LOCALS1", "KGTF-DT.us_locals1"]], "aliases": ["KGTF-DT.us_locals1"]},
    "KGWN.2.us": {"display": "KGWN-DT2", "sources": [["US_LOCALS1", "KGWN-DT2.us_locals1"]], "aliases": ["KGWN-DT2.us_locals1"]},
    "KGWR.us": {"display": "KGWR-DT", "sources": [["US_LOCALS1", "KGWR-DT.us_locals1"], ["US_LOCALS1", "K40AQ-D.us_locals1"], ["US_LOCALS1", "KGWC-DT.us_locals1"], ["US_LOCALS1", "KGWL-DT.us_locals1"]], "aliases": ["K40AQ-D.us_locals1", "KGWC-DT.us_locals1", "KGWL-DT.us_locals1", "KGWR-DT.us_locals1"]},
    "KHBS.us": {"display": "KHBS-DT", "sources": [["US_LOCALS1", "KHBS-DT.us_locals1"], ["US_LOCALS1", "KHOG-DT.us_locals1"]], "aliases": ["KHBS-DT.us_locals1", "KHOG-DT.us_locals1"]},
    "KHET.us": {"display": "KHET-DT", "sources": [["US_LOCALS1", "KHET-DT.us_locals1"], ["US_LOCALS1", "KMEB-DT.us_locals1"], ["US_LOCALS1", "K28JV-D.us_locals1"]], "aliases": ["K28JV-D.us_locals1", "KHET-DT.us_locals1", "KMEB-DT.us_locals1"]},
    "KHMP.us": {"display": "KHMP-LD", "sources": [["US_LOCALS1", "KHMP-LD.us_locals1"], ["US_LOCALS1", "KZTC-LD.us_locals1"], ["US_LOCALS1", "WANN-D1.us_locals1"], ["US_LOCALS1", "WFXZ-CD.us_locals1"]], "aliases": ["KHMP-LD.us_locals1", "KZTC-LD.us_locals1", "WANN-D1.us_locals1", "WFXZ-CD.us_locals1"]},
    "KHON.2.us": {"display": "KHON-DT2", "sources": [["US_LOCALS1", "KHON-DT2.us_locals1"]], "aliases": ["KHON-DT2.us_locals1"]},
    "KHOU.us": {"display": "KHOU (CBS) Houston", "sources": [["US_LOCALS1", "KHOU-DT.us_locals1"]], "aliases": ["KHOU-DT.us_locals1"]},
    "KHPM.us": {"display": "KHPM-CD", "sources": [["US_LOCALS1", "KHPM-CD.us_locals1"], ["US_LOCALS1", "KBVO-DT.us_locals1"], ["US_LOCALS1", "KHPX-CD.us_locals1"], ["US_LOCALS1", "KHPZ-CD.us_locals1"], ["US_LOCALS1", "KHPL-CD.us_locals1"], ["US_LOCALS1", "KBVO-CD.us_locals1"]], "aliases": ["KBVO-CD.us_locals1", "KBVO-DT.us_locals1", "KHPL-CD.us_locals1", "KHPM-CD.us_locals1", "KHPX-CD.us_locals1", "KHPZ-CD.us_locals1"]},
    "KHQA.2.us": {"display": "KHQA-DT2", "sources": [["US_LOCALS1", "KHQA-DT2.us_locals1"]], "aliases": ["KHQA-DT2.us_locals1"]},
    "KHQA.us": {"display": "KHQA-DT", "sources": [["US_LOCALS1", "KHQA-DT.us_locals1"]], "aliases": ["KHQA-DT.us_locals1"]},
    "KHRR.us": {"display": "KHRR-DT", "sources": [["US_LOCALS1", "KHRR-DT.us_locals1"]], "aliases": ["KHRR-DT.us_locals1"]},
    "KHSC.us": {"display": "KHSC-LD", "sources": [["US_LOCALS1", "KHSC-LD.us_locals1"]], "aliases": ["KHSC-LD.us_locals1"]},
    "KHSD.us": {"display": "KHSD-DT", "sources": [["US_LOCALS1", "KHSD-DT.us_locals1"], ["US_LOCALS1", "KNEP-DT.us_locals1"], ["US_LOCALS1", "KSGW-DT.us_locals1"], ["US_LOCALS1", "K09YI-D.us_locals1"], ["US_LOCALS1", "KOTA-DT.us_locals1"]], "aliases": ["K09YI-D.us_locals1", "KHSD-DT.us_locals1", "KNEP-DT.us_locals1", "KOTA-DT.us_locals1", "KSGW-DT.us_locals1"]},
    "KHSL.us": {"display": "KHSL-DT", "sources": [["US_LOCALS1", "KHSL-DT.us_locals1"], ["US_LOCALS1", "KHSL-LD.us_locals1"], ["US_LOCALS1", "K49CT-D.us_locals1"]], "aliases": ["K49CT-D.us_locals1", "KHSL-DT.us_locals1", "KHSL-LD.us_locals1"]},
    "KHTV.us": {"display": "KHTV-CD", "sources": [["US_LOCALS1", "KHTV-CD.us_locals1"]], "aliases": ["KHTV-CD.us_locals1"]},
    "KHVO.us": {"display": "KHVO-DT", "sources": [["US_LOCALS1", "KHVO-DT.us_locals1"], ["US_LOCALS1", "KITV-DT.us_locals1"], ["US_LOCALS1", "KMAU-DT.us_locals1"]], "aliases": ["KHVO-DT.us_locals1", "KITV-DT.us_locals1", "KMAU-DT.us_locals1"]},
    "KIAH.us": {"display": "KIAH (CW) Houston", "sources": [["US_LOCALS1", "KIAH-DT.us_locals1"]], "aliases": ["KIAH-DT.us_locals1"]},
    "KICU.us": {"display": "KICU-DT", "sources": [["US_LOCALS1", "KICU-DT.us_locals1"]], "aliases": ["KICU-DT.us_locals1"]},
    "KIDY.us": {"display": "KIDY-DT", "sources": [["US_LOCALS1", "KIDY-DT.us_locals1"], ["US_LOCALS1", "KXVA-DT.us_locals1"], ["US_LOCALS1", "KIDZ-LD.us_locals1"]], "aliases": ["KIDY-DT.us_locals1", "KIDZ-LD.us_locals1", "KXVA-DT.us_locals1"]},
    "KIEM.us": {"display": "KIEM-DT", "sources": [["US_LOCALS1", "KIEM-DT.us_locals1"]], "aliases": ["KIEM-DT.us_locals1"]},
    "KIFI.2.us": {"display": "KIFI-DT2", "sources": [["US_LOCALS1", "KIFI-DT2.us_locals1"]], "aliases": ["KIFI-DT2.us_locals1"]},
    "KIII.us": {"display": "KIII-DT", "sources": [["US_LOCALS1", "KIII-DT.us_locals1"]], "aliases": ["KIII-DT.us_locals1"]},
    "KIIO.us": {"display": "KIIO-LD", "sources": [["US_LOCALS1", "KIIO-LD.us_locals1"]], "aliases": ["KIIO-LD.us_locals1"]},
    "KIIT.us": {"display": "KIIT-CD", "sources": [["US_LOCALS1", "KIIT-CD.us_locals1"]], "aliases": ["KIIT-CD.us_locals1"]},
    "KIKU.us": {"display": "KIKU-DT", "sources": [["US_LOCALS1", "KIKU-DT.us_locals1"]], "aliases": ["KIKU-DT.us_locals1"]},
    "KIMA.3.us": {"display": "KIMA-DT3", "sources": [["US_LOCALS1", "KIMA-DT3.us_locals1"]], "aliases": ["KIMA-DT3.us_locals1"]},
    "KIMA.us": {"display": "KIMA-DT", "sources": [["US_LOCALS1", "KIMA-DT.us_locals1"], ["US_LOCALS1", "KEPR-DT.us_locals1"], ["US_LOCALS1", "K50KK-D.us_locals1"]], "aliases": ["K50KK-D.us_locals1", "KEPR-DT.us_locals1", "KIMA-DT.us_locals1"]},
    "KIMT.us": {"display": "KIMT-DT", "sources": [["US_LOCALS1", "KIMT-DT.us_locals1"]], "aliases": ["KIMT-DT.us_locals1"]},
    "KINC.us": {"display": "KINC-DT", "sources": [["US_LOCALS1", "KINC-DT.us_locals1"]], "aliases": ["KINC-DT.us_locals1"]},
    "KING.us": {"display": "KING-DT", "sources": [["US_LOCALS1", "KING-DT.us_locals1"]], "aliases": ["KING-DT.us_locals1"]},
    "KINT.us": {"display": "KINT-DT", "sources": [["US_LOCALS1", "KINT-DT.us_locals1"]], "aliases": ["KINT-DT.us_locals1"]},
    "KION.us": {"display": "KION-DT", "sources": [["US_LOCALS1", "KION-DT.us_locals1"]], "aliases": ["KION-DT.us_locals1"]},
    "KIRO.us": {"display": "KIRO-DT", "sources": [["US_LOCALS1", "KIRO-DT.us_locals1"], ["US_LOCALS1", "KIRO-LD.us_locals1"], ["US_LOCALS1", "K17IZ-D.us_locals1"], ["US_LOCALS1", "K26IC-D.us_locals1"]], "aliases": ["K17IZ-D.us_locals1", "K26IC-D.us_locals1", "KIRO-DT.us_locals1", "KIRO-LD.us_locals1"]},
    "KIVI.us": {"display": "KIVI-DT", "sources": [["US_LOCALS1", "KIVI-DT.us_locals1"]], "aliases": ["KIVI-DT.us_locals1"]},
    "KIVY.us": {"display": "KIVY-LD", "sources": [["US_LOCALS1", "KIVY-LD.us_locals1"]], "aliases": ["KIVY-LD.us_locals1"]},
    "KJHP.us": {"display": "KJHP-LD", "sources": [["US_LOCALS1", "KJHP-LD.us_locals1"], ["US_LOCALS1", "KVCR-DT.us_locals1"]], "aliases": ["KJHP-LD.us_locals1", "KVCR-DT.us_locals1"]},
    "KJJC.us": {"display": "KJJC-DT", "sources": [["US_LOCALS1", "KJJC-DT.us_locals1"], ["US_LOCALS1", "KJJC-LD.us_locals1"], ["US_LOCALS1", "KREG-DT.us_locals1"], ["US_LOCALS1", "KINV-LD.us_locals1"], ["US_LOCALS1", "KBAX-LD.us_locals1"], ["US_LOCALS1", "K16DS-D.us_locals1"], ["US_LOCALS1", "KHME-DT.us_locals1"], ["US_LOCALS1", "KCSG-DT.us_locals1"], ["US_LOCALS1", "KCSG-LD.us_locals1"], ["US_LOCALS1", "KQME-DT.us_locals1"], ["US_LOCALS1", "KHME-LD.us_locals1"], ["US_LOCALS1", "K24DD-D.us_locals1"], ["US_LOCALS1", "KMEE-DT.us_locals1"], ["US_LOCALS1", "KEJR-LD.us_locals1"]], "aliases": ["K16DS-D.us_locals1", "K24DD-D.us_locals1", "KBAX-LD.us_locals1", "KCSG-DT.us_locals1", "KCSG-LD.us_locals1", "KEJR-LD.us_locals1", "KHME-DT.us_locals1", "KHME-LD.us_locals1", "KINV-LD.us_locals1", "KJJC-DT.us_locals1", "KJJC-LD.us_locals1", "KMEE-DT.us_locals1", "KQME-DT.us_locals1", "KREG-DT.us_locals1"]},
    "KJLA.us": {"display": "KJLA-DT", "sources": [["US_LOCALS1", "KJLA-DT.us_locals1"]], "aliases": ["KJLA-DT.us_locals1"]},
    "KJLN.us": {"display": "KJLN-LD", "sources": [["US_LOCALS1", "KJLN-LD.us_locals1"]], "aliases": ["KJLN-LD.us_locals1"]},
    "KJNB.2.us": {"display": "KJNB-LD2", "sources": [["US_LOCALS1", "KJNB-LD2.us_locals1"]], "aliases": ["KJNB-LD2.us_locals1"]},
    "KJNE.us": {"display": "KJNE-LD", "sources": [["US_LOCALS1", "KJNE-LD.us_locals1"], ["US_LOCALS1", "KJNB-LD.us_locals1"]], "aliases": ["KJNB-LD.us_locals1", "KJNE-LD.us_locals1"]},
    "KJNP.us": {"display": "KJNP-DT", "sources": [["US_LOCALS1", "KJNP-DT.us_locals1"]], "aliases": ["KJNP-DT.us_locals1"]},
    "KJRH.us": {"display": "KJRH-DT", "sources": [["US_LOCALS1", "KJRH-DT.us_locals1"]], "aliases": ["KJRH-DT.us_locals1"]},
    "KJRW.us": {"display": "KJRW-DT", "sources": [["US_LOCALS1", "KJRW-DT.us_locals1"]], "aliases": ["KJRW-DT.us_locals1"]},
    "KJTV.us": {"display": "KJTV-DT", "sources": [["US_LOCALS1", "KJTV-DT.us_locals1"]], "aliases": ["KJTV-DT.us_locals1"]},
    "KJUD.us": {"display": "KJUD-DT", "sources": [["US_LOCALS1", "KJUD-DT.us_locals1"], ["US_LOCALS1", "KYUR-DT.us_locals1"], ["US_LOCALS1", "K03FW-D.us_locals1"], ["US_LOCALS1", "K13TR-D.us_locals1"], ["US_LOCALS1", "KATN-DT.us_locals1"]], "aliases": ["K03FW-D.us_locals1", "K13TR-D.us_locals1", "KATN-DT.us_locals1", "KJUD-DT.us_locals1", "KYUR-DT.us_locals1"]},
    "KJWY.us": {"display": "KJWY-LD", "sources": [["US_LOCALS1", "KJWY-LD.us_locals1"], ["US_LOCALS1", "KJYY-LD.us_locals1"]], "aliases": ["KJWY-LD.us_locals1", "KJYY-LD.us_locals1"]},
    "KKAI.us": {"display": "KKAI-DT", "sources": [["US_LOCALS1", "KKAI-DT.us_locals1"]], "aliases": ["KKAI-DT.us_locals1"]},
    "KKEY.us": {"display": "KKEY-LD", "sources": [["US_LOCALS1", "KKEY-LD.us_locals1"]], "aliases": ["KKEY-LD.us_locals1"]},
    "KKFX.us": {"display": "KKFX-CD", "sources": [["US_LOCALS1", "KKFX-CD.us_locals1"]], "aliases": ["KKFX-CD.us_locals1"]},
    "KKJB.us": {"display": "KKJB-DT", "sources": [["US_LOCALS1", "KKJB-DT.us_locals1"]], "aliases": ["KKJB-DT.us_locals1"]},
    "KKPM.us": {"display": "KKPM-CD", "sources": [["US_LOCALS1", "KKPM-CD.us_locals1"], ["US_LOCALS1", "KURK-LD.us_locals1"], ["US_LOCALS1", "KTVJ-LD.us_locals1"], ["US_LOCALS1", "K18GB-D.us_locals1"], ["US_LOCALS1", "KQSL-LD.us_locals1"], ["US_LOCALS1", "KKRM-LD.us_locals1"], ["US_LOCALS1", "KGEC-LD.us_locals1"], ["US_LOCALS1", "KRDT-CD.us_locals1"]], "aliases": ["K18GB-D.us_locals1", "KGEC-LD.us_locals1", "KKPM-CD.us_locals1", "KKRM-LD.us_locals1", "KQSL-LD.us_locals1", "KRDT-CD.us_locals1", "KTVJ-LD.us_locals1", "KURK-LD.us_locals1"]},
    "KKPX.us": {"display": "KKPX-DT", "sources": [["US_LOCALS1", "KKPX-DT.us_locals1"], ["US_LOCALS1", "KPXN-DT.us_locals1"], ["US_LOCALS1", "K14LP-D.us_locals1"], ["US_LOCALS1", "KGPX-DT.us_locals1"], ["US_LOCALS1", "KPXG-DT.us_locals1"], ["US_LOCALS1", "KVUI-DT.us_locals1"], ["US_LOCALS1", "K51KX-D.us_locals1"], ["US_LOCALS1", "KPPX-DT.us_locals1"], ["US_LOCALS1", "KPXC-DT.us_locals1"], ["US_LOCALS1", "KEMS-DT.us_locals1"], ["US_LOCALS1", "KVBC-LD.us_locals1"], ["US_LOCALS1", "KWPX-DT.us_locals1"], ["US_LOCALS1", "KSPX-DT.us_locals1"], ["US_LOCALS1", "KTRV-DT.us_locals1"], ["US_LOCALS1", "KLML-DT.us_locals1"]], "aliases": ["K14LP-D.us_locals1", "K51KX-D.us_locals1", "KEMS-DT.us_locals1", "KGPX-DT.us_locals1", "KKPX-DT.us_locals1", "KLML-DT.us_locals1", "KPPX-DT.us_locals1", "KPXC-DT.us_locals1", "KPXG-DT.us_locals1", "KPXN-DT.us_locals1", "KSPX-DT.us_locals1", "KTRV-DT.us_locals1", "KVBC-LD.us_locals1", "KVUI-DT.us_locals1", "KWPX-DT.us_locals1"]},
    "KLAF.us": {"display": "KLAF-LD", "sources": [["US_LOCALS1", "KLAF-LD.us_locals1"]], "aliases": ["KLAF-LD.us_locals1"]},
    "KLAX.us": {"display": "KLAX-DT", "sources": [["US_LOCALS1", "KLAX-DT.us_locals1"]], "aliases": ["KLAX-DT.us_locals1"]},
    "KLBK.us": {"display": "KLBK-DT", "sources": [["US_LOCALS1", "KLBK-DT.us_locals1"]], "aliases": ["KLBK-DT.us_locals1"]},
    "KLCS.us": {"display": "KLCS (PBS) Los Angeles", "sources": [["US_LOCALS1", "KLCS-DT.us_locals1"]], "aliases": ["KLCS-DT.us_locals1"]},
    "KLCW.us": {"display": "KLCW-DT", "sources": [["US_LOCALS1", "KLCW-DT.us_locals1"]], "aliases": ["KLCW-DT.us_locals1"]},
    "KLDO.us": {"display": "KLDO-DT", "sources": [["US_LOCALS1", "KLDO-DT.us_locals1"]], "aliases": ["KLDO-DT.us_locals1"]},
    "KLDY.us": {"display": "KLDY-LD", "sources": [["US_LOCALS1", "KLDY-LD.us_locals1"], ["US_LOCALS1", "KDMD-DT.us_locals1"]], "aliases": ["KDMD-DT.us_locals1", "KLDY-LD.us_locals1"]},
    "KLEW.us": {"display": "KLEW-DT", "sources": [["US_LOCALS1", "KLEW-DT.us_locals1"]], "aliases": ["KLEW-DT.us_locals1"]},
    "KLFI.us": {"display": "KLFI-LD", "sources": [["US_LOCALS1", "KLFI-LD.us_locals1"]], "aliases": ["KLFI-LD.us_locals1"]},
    "KLFY.us": {"display": "KLFY-DT", "sources": [["US_LOCALS1", "KLFY-DT.us_locals1"]], "aliases": ["KLFY-DT.us_locals1"]},
    "KLHO.us": {"display": "KLHO-LD", "sources": [["US_LOCALS1", "KLHO-LD.us_locals1"]], "aliases": ["KLHO-LD.us_locals1"]},
    "KLJB.us": {"display": "KLJB-DT", "sources": [["US_LOCALS1", "KLJB-DT.us_locals1"]], "aliases": ["KLJB-DT.us_locals1"]},
    "KLKN.us": {"display": "KLKN-DT", "sources": [["US_LOCALS1", "KLKN-DT.us_locals1"], ["US_LOCALS1", "KLKN-LD.us_locals1"]], "aliases": ["KLKN-DT.us_locals1", "KLKN-LD.us_locals1"]},
    "KLNM.us": {"display": "KLNM-LD", "sources": [["US_LOCALS1", "KLNM-LD.us_locals1"]], "aliases": ["KLNM-LD.us_locals1"]},
    "KLPD.us": {"display": "KLPD-LD", "sources": [["US_LOCALS1", "KLPD-LD.us_locals1"]], "aliases": ["KLPD-LD.us_locals1"]},
    "KLRA.us": {"display": "KLRA-CD", "sources": [["US_LOCALS1", "KLRA-CD.us_locals1"], ["US_LOCALS1", "KWNL-CD.us_locals1"]], "aliases": ["KLRA-CD.us_locals1", "KWNL-CD.us_locals1"]},
    "KLRN.us": {"display": "KLRN-DT", "sources": [["US_LOCALS1", "KLRN-DT.us_locals1"]], "aliases": ["KLRN-DT.us_locals1"]},
    "KLRT.us": {"display": "KLRT-DT", "sources": [["US_LOCALS1", "KLRT-DT.us_locals1"]], "aliases": ["KLRT-DT.us_locals1"]},
    "KLRU.us": {"display": "KLRU-DT", "sources": [["US_LOCALS1", "KLRU-DT.us_locals1"]], "aliases": ["KLRU-DT.us_locals1"]},
    "KLST.us": {"display": "KLST-DT", "sources": [["US_LOCALS1", "KLST-DT.us_locals1"]], "aliases": ["KLST-DT.us_locals1"]},
    "KLTJ.us": {"display": "KLTJ-DT", "sources": [["US_LOCALS1", "KLTJ-DT.us_locals1"], ["US_LOCALS1", "KWOG-DT.us_locals1"]], "aliases": ["KLTJ-DT.us_locals1", "KWOG-DT.us_locals1"]},
    "KLTM.us": {"display": "KLTM-DT", "sources": [["US_LOCALS1", "KLTM-DT.us_locals1"], ["US_LOCALS1", "KLTS-DT.us_locals1"], ["US_LOCALS1", "WLPB-DT.us_locals1"], ["US_LOCALS1", "KLPB-DT.us_locals1"], ["US_LOCALS1", "KLPA-DT.us_locals1"], ["US_LOCALS1", "KLTL-DT.us_locals1"]], "aliases": ["KLPA-DT.us_locals1", "KLPB-DT.us_locals1", "KLTL-DT.us_locals1", "KLTM-DT.us_locals1", "KLTS-DT.us_locals1", "WLPB-DT.us_locals1"]},
    "KLTV.us": {"display": "KLTV-DT", "sources": [["US_LOCALS1", "KLTV-DT.us_locals1"]], "aliases": ["KLTV-DT.us_locals1"]},
    "KLUZ.us": {"display": "KLUZ-DT", "sources": [["US_LOCALS1", "KLUZ-DT.us_locals1"]], "aliases": ["KLUZ-DT.us_locals1"]},
    "KLVX.us": {"display": "KLVX-DT", "sources": [["US_LOCALS1", "KLVX-DT.us_locals1"], ["US_LOCALS1", "K28CS-D.us_locals1"], ["US_LOCALS1", "K06PG-D.us_locals1"]], "aliases": ["K06PG-D.us_locals1", "K28CS-D.us_locals1", "KLVX-DT.us_locals1"]},
    "KMAX.us": {"display": "KMAX-DT", "sources": [["US_LOCALS1", "KMAX-DT.us_locals1"]], "aliases": ["KMAX-DT.us_locals1"]},
    "KMBC.us": {"display": "KMBC-DT", "sources": [["US_LOCALS1", "KMBC-DT.us_locals1"]], "aliases": ["KMBC-DT.us_locals1"]},
    "KMBH.us": {"display": "KMBH-LD", "sources": [["US_LOCALS1", "KMBH-LD.us_locals1"], ["US_LOCALS1", "KFXV-DT.us_locals1"]], "aliases": ["KFXV-DT.us_locals1", "KMBH-LD.us_locals1"]},
    "KMBY.us": {"display": "KMBY-LD", "sources": [["US_LOCALS1", "KMBY-LD.us_locals1"], ["US_LOCALS1", "KAZA-DT.us_locals1"], ["US_LOCALS1", "KFFV-DT.us_locals1"], ["US_LOCALS1", "KPWT-LD.us_locals1"], ["US_LOCALS1", "KTNL-DT.us_locals1"], ["US_LOCALS1", "KOXO-CD.us_locals1"]], "aliases": ["KAZA-DT.us_locals1", "KFFV-DT.us_locals1", "KMBY-LD.us_locals1", "KOXO-CD.us_locals1", "KPWT-LD.us_locals1", "KTNL-DT.us_locals1"]},
    "KMCB.us": {"display": "KMCB-DT", "sources": [["US_LOCALS1", "KMCB-DT.us_locals1"], ["US_LOCALS1", "K31AE-D.us_locals1"], ["US_LOCALS1", "K48KC-D.us_locals1"], ["US_LOCALS1", "K43JY-D.us_locals1"], ["US_LOCALS1", "KTCW-DT.us_locals1"], ["US_LOCALS1", "KMTR-DT.us_locals1"]], "aliases": ["K31AE-D.us_locals1", "K43JY-D.us_locals1", "K48KC-D.us_locals1", "KMCB-DT.us_locals1", "KMTR-DT.us_locals1", "KTCW-DT.us_locals1"]},
    "KMCC.us": {"display": "KMCC-DT", "sources": [["US_LOCALS1", "KMCC-DT.us_locals1"]], "aliases": ["KMCC-DT.us_locals1"]},
    "KMCE.us": {"display": "KMCE-LD", "sources": [["US_LOCALS1", "KMCE-LD.us_locals1"]], "aliases": ["KMCE-LD.us_locals1"]},
    "KMCF.us": {"display": "KMCF-LD", "sources": [["US_LOCALS1", "KMCF-LD.us_locals1"]], "aliases": ["KMCF-LD.us_locals1"]},
    "KMCI.us": {"display": "KMCI-DT", "sources": [["US_LOCALS1", "KMCI-DT.us_locals1"], ["US_LOCALS1", "WJDE-CD.us_locals1"]], "aliases": ["KMCI-DT.us_locals1", "WJDE-CD.us_locals1"]},
    "KMCT.us": {"display": "KMCT-DT", "sources": [["US_LOCALS1", "KMCT-DT.us_locals1"]], "aliases": ["KMCT-DT.us_locals1"]},
    "KMEX.us": {"display": "KMEX (Univision) Los Angeles", "sources": [["US_LOCALS1", "KMEX-DT.us_locals1"]], "aliases": ["KMEX-DT.us_locals1"]},
    "KMID.us": {"display": "KMID-DT", "sources": [["US_LOCALS1", "KMID-DT.us_locals1"]], "aliases": ["KMID-DT.us_locals1"]},
    "KMIR.us": {"display": "KMIR-DT", "sources": [["US_LOCALS1", "KMIR-DT.us_locals1"]], "aliases": ["KMIR-DT.us_locals1"]},
    "KMIZ.us": {"display": "KMIZ-DT", "sources": [["US_LOCALS1", "KMIZ-DT.us_locals1"]], "aliases": ["KMIZ-DT.us_locals1"]},
    "KMJC.us": {"display": "KMJC-LD", "sources": [["US_LOCALS1", "KMJC-LD.us_locals1"], ["US_LOCALS1", "W16CC-D.us_locals1"], ["US_LOCALS1", "K32EB-D.us_locals1"], ["US_LOCALS1", "WROB-LD.us_locals1"], ["US_LOCALS1", "WKBJ-LD.us_locals1"], ["US_LOCALS1", "KPKN-LD.us_locals1"], ["US_LOCALS1", "WEIN-LD.us_locals1"], ["US_LOCALS1", "WBNM-LD.us_locals1"], ["US_LOCALS1", "KCKS-LD.us_locals1"], ["US_LOCALS1", "WUDZ-LD.us_locals1"], ["US_LOCALS1", "WYBN-LD.us_locals1"], ["US_LOCALS1", "KAJS-LD.us_locals1"], ["US_LOCALS1", "WUDW-LD.us_locals1"], ["US_LOCALS1", "WCTZ-LD.us_locals1"], ["US_LOCALS1", "KBGU-LD.us_locals1"]], "aliases": ["K32EB-D.us_locals1", "KAJS-LD.us_locals1", "KBGU-LD.us_locals1", "KCKS-LD.us_locals1", "KMJC-LD.us_locals1", "KPKN-LD.us_locals1", "W16CC-D.us_locals1", "WBNM-LD.us_locals1", "WCTZ-LD.us_locals1", "WEIN-LD.us_locals1", "WKBJ-LD.us_locals1", "WROB-LD.us_locals1", "WUDW-LD.us_locals1", "WUDZ-LD.us_locals1", "WYBN-LD.us_locals1"]},
    "KMLF.us": {"display": "KMLF-LD", "sources": [["US_LOCALS1", "KMLF-LD.us_locals1"]], "aliases": ["KMLF-LD.us_locals1"]},
    "KMMC.us": {"display": "KMMC-LD", "sources": [["US_LOCALS1", "KMMC-LD.us_locals1"]], "aliases": ["KMMC-LD.us_locals1"]},
    "KMNF.us": {"display": "KMNF-CD", "sources": [["US_LOCALS1", "KMNF-CD.us_locals1"]], "aliases": ["KMNF-CD.us_locals1"]},
    "KMOL.us": {"display": "KMOL-LD", "sources": [["US_LOCALS1", "KMOL-LD.us_locals1"]], "aliases": ["KMOL-LD.us_locals1"]},
    "KMOS.us": {"display": "KMOS-DT", "sources": [["US_LOCALS1", "KMOS-DT.us_locals1"]], "aliases": ["KMOS-DT.us_locals1"]},
    "KMOV.2.us": {"display": "KMOV-DT2", "sources": [["US_LOCALS1", "KMOV-DT2.us_locals1"]], "aliases": ["KMOV-DT2.us_locals1"]},
    "KMOV.us": {"display": "KMOV-DT", "sources": [["US_LOCALS1", "KMOV-DT.us_locals1"]], "aliases": ["KMOV-DT.us_locals1"]},
    "KMPH.us": {"display": "KMPH-DT", "sources": [["US_LOCALS1", "KMPH-DT.us_locals1"], ["US_LOCALS1", "KMPH-CD.us_locals1"]], "aliases": ["KMPH-CD.us_locals1", "KMPH-DT.us_locals1"]},
    "KMSB.us": {"display": "KMSB-DT", "sources": [["US_LOCALS1", "KMSB-DT.us_locals1"]], "aliases": ["KMSB-DT.us_locals1"]},
    "KMSS.us": {"display": "KMSS-DT", "sources": [["US_LOCALS1", "KMSS-DT.us_locals1"]], "aliases": ["KMSS-DT.us_locals1"]},
    "KMTI.us": {"display": "KMTI-LD", "sources": [["US_LOCALS1", "KMTI-LD.us_locals1"]], "aliases": ["KMTI-LD.us_locals1"]},
    "KMTP.us": {"display": "KMTP-DT", "sources": [["US_LOCALS1", "KMTP-DT.us_locals1"]], "aliases": ["KMTP-DT.us_locals1"]},
    "KMTR.2.us": {"display": "KMTR-DT2", "sources": [["US_LOCALS1", "KMTR-DT2.us_locals1"], ["US_LOCALS1", "KECA-LD.us_locals1"]], "aliases": ["KECA-LD.us_locals1", "KMTR-DT2.us_locals1"]},
    "KMTV.us": {"display": "KMTV-DT", "sources": [["US_LOCALS1", "KMTV-DT.us_locals1"]], "aliases": ["KMTV-DT.us_locals1"]},
    "KMTW.us": {"display": "KMTW-DT", "sources": [["US_LOCALS1", "KMTW-DT.us_locals1"]], "aliases": ["KMTW-DT.us_locals1"]},
    "KMUM.us": {"display": "KMUM-CD", "sources": [["US_LOCALS1", "KMUM-CD.us_locals1"], ["US_LOCALS1", "KCSO-LD.us_locals1"], ["US_LOCALS1", "KMMW-LD.us_locals1"]], "aliases": ["KCSO-LD.us_locals1", "KMMW-LD.us_locals1", "KMUM-CD.us_locals1"]},
    "KMUV.us": {"display": "KMUV-LD", "sources": [["US_LOCALS1", "KMUV-LD.us_locals1"]], "aliases": ["KMUV-LD.us_locals1"]},
    "KMVT.us": {"display": "KMVT-DT", "sources": [["US_LOCALS1", "KMVT-DT.us_locals1"]], "aliases": ["KMVT-DT.us_locals1"]},
    "KMWE.us": {"display": "KMWE-LD", "sources": [["US_LOCALS1", "KMWE-LD.us_locals1"]], "aliases": ["KMWE-LD.us_locals1"]},
    "KMYL.us": {"display": "KMYL-LD", "sources": [["US_LOCALS1", "KMYL-LD.us_locals1"]], "aliases": ["KMYL-LD.us_locals1"]},
    "KMYS.us": {"display": "KMYS-DT", "sources": [["US_LOCALS1", "KMYS-DT.us_locals1"]], "aliases": ["KMYS-DT.us_locals1"]},
    "KMYT.us": {"display": "KMYT-DT", "sources": [["US_LOCALS1", "KMYT-DT.us_locals1"]], "aliases": ["KMYT-DT.us_locals1"]},
    "KMYU.us": {"display": "KMYU-DT", "sources": [["US_LOCALS1", "KMYU-DT.us_locals1"], ["US_LOCALS1", "K51HQ-D.us_locals1"]], "aliases": ["K51HQ-D.us_locals1", "KMYU-DT.us_locals1"]},
    "KNAV.us": {"display": "KNAV-LD", "sources": [["US_LOCALS1", "KNAV-LD.us_locals1"], ["US_LOCALS1", "KAHC-LD.us_locals1"], ["US_LOCALS1", "WWLF-LD.us_locals1"], ["US_LOCALS1", "KCNZ-CD.us_locals1"], ["US_LOCALS1", "KUVM-CD.us_locals1"], ["US_LOCALS1", "KVVG-LD.us_locals1"]], "aliases": ["KAHC-LD.us_locals1", "KCNZ-CD.us_locals1", "KNAV-LD.us_locals1", "KUVM-CD.us_locals1", "KVVG-LD.us_locals1", "WWLF-LD.us_locals1"]},
    "KNCT.us": {"display": "KNCT-DT", "sources": [["US_LOCALS1", "KNCT-DT.us_locals1"]], "aliases": ["KNCT-DT.us_locals1"]},
    "KNDB.us": {"display": "KNDB-DT", "sources": [["US_LOCALS1", "KNDB-DT.us_locals1"], ["US_LOCALS1", "KNDM-DT.us_locals1"]], "aliases": ["KNDB-DT.us_locals1", "KNDM-DT.us_locals1"]},
    "KNDB2.us": {"display": "BEK Sports 24/7 (KNDB2) Bismarck, ND", "sources": [["US_LOCALS1", "BEK.Sports.24/7.(KNDB2).Bismarck,.ND.us_locals1"]], "aliases": ["BEK.Sports.24/7.(KNDB2).Bismarck,.ND.us_locals1"]},
    "KNDM2.us": {"display": "BEK Sports 24/7 (KNDM2) Minot, ND", "sources": [["US_LOCALS1", "BEK.Sports.24/7.(KNDM2).Minot,.ND.us_locals1"]], "aliases": ["BEK.Sports.24/7.(KNDM2).Minot,.ND.us_locals1"]},
    "KNEN.us": {"display": "KNEN-LD", "sources": [["US_LOCALS1", "KNEN-LD.us_locals1"], ["US_LOCALS1", "KBWF-LD.us_locals1"]], "aliases": ["KBWF-LD.us_locals1", "KNEN-LD.us_locals1"]},
    "KNHL.us": {"display": "KNHL-DT", "sources": [["US_LOCALS1", "KNHL-DT.us_locals1"]], "aliases": ["KNHL-DT.us_locals1"]},
    "KNIN.us": {"display": "KNIN-DT", "sources": [["US_LOCALS1", "KNIN-DT.us_locals1"]], "aliases": ["KNIN-DT.us_locals1"]},
    "KNOE.2.us": {"display": "KNOE-DT2", "sources": [["US_LOCALS1", "KNOE-DT2.us_locals1"]], "aliases": ["KNOE-DT2.us_locals1"]},
    "KNOE.us": {"display": "KNOE-DT", "sources": [["US_LOCALS1", "KNOE-DT.us_locals1"]], "aliases": ["KNOE-DT.us_locals1"]},
    "KNOP.us": {"display": "KNOP-DT", "sources": [["US_LOCALS1", "KNOP-DT.us_locals1"]], "aliases": ["KNOP-DT.us_locals1"]},
    "KNOV.us": {"display": "KNOV-CD", "sources": [["US_LOCALS1", "KNOV-CD.us_locals1"]], "aliases": ["KNOV-CD.us_locals1"]},
    "KNPB.us": {"display": "KNPB-LD", "sources": [["US_LOCALS1", "KNPB-LD.us_locals1"], ["US_LOCALS1", "K15EE-D.us_locals1"], ["US_LOCALS1", "K36HH-D.us_locals1"], ["US_LOCALS1", "KNPB-DT.us_locals1"], ["US_LOCALS1", "K23FC-D.us_locals1"], ["US_LOCALS1", "K31BM-D.us_locals1"], ["US_LOCALS1", "K15AL-D.us_locals1"], ["US_LOCALS1", "K25IW-D.us_locals1"], ["US_LOCALS1", "K47KJ-D.us_locals1"], ["US_LOCALS1", "K20JQ-D.us_locals1"], ["US_LOCALS1", "K16FV-D.us_locals1"], ["US_LOCALS1", "K29ES-D.us_locals1"]], "aliases": ["K15AL-D.us_locals1", "K15EE-D.us_locals1", "K16FV-D.us_locals1", "K20JQ-D.us_locals1", "K23FC-D.us_locals1", "K25IW-D.us_locals1", "K29ES-D.us_locals1", "K31BM-D.us_locals1", "K36HH-D.us_locals1", "K47KJ-D.us_locals1", "KNPB-DT.us_locals1", "KNPB-LD.us_locals1"]},
    "KNPG.us": {"display": "KNPG-LD", "sources": [["US_LOCALS1", "KNPG-LD.us_locals1"]], "aliases": ["KNPG-LD.us_locals1"]},
    "KNPN.us": {"display": "KNPN-LD", "sources": [["US_LOCALS1", "KNPN-LD.us_locals1"]], "aliases": ["KNPN-LD.us_locals1"]},
    "KNRC.us": {"display": "KNRC-LD", "sources": [["US_LOCALS1", "KNRC-LD.us_locals1"], ["US_LOCALS1", "KTVC-DT.us_locals1"], ["US_LOCALS1", "KBLN-DT.us_locals1"], ["US_LOCALS1", "KEVE-LD.us_locals1"]], "aliases": ["KBLN-DT.us_locals1", "KEVE-LD.us_locals1", "KNRC-LD.us_locals1", "KTVC-DT.us_locals1"]},
    "KNSD.us": {"display": "KNSD-DT", "sources": [["US_LOCALS1", "KNSD-DT.us_locals1"]], "aliases": ["KNSD-DT.us_locals1"]},
    "KNSO.us": {"display": "KNSO-DT", "sources": [["US_LOCALS1", "KNSO-DT.us_locals1"]], "aliases": ["KNSO-DT.us_locals1"]},
    "KNTV.us": {"display": "KNTV (NBC) San Francisco", "sources": [["US_LOCALS1", "KNTV-DT.us_locals1"]], "aliases": ["KNTV-DT.us_locals1"]},
    "KNVA.us": {"display": "KNVA-DT", "sources": [["US_LOCALS1", "KNVA-DT.us_locals1"], ["US_LOCALS1", "KHPB-CD.us_locals1"]], "aliases": ["KHPB-CD.us_locals1", "KNVA-DT.us_locals1"]},
    "KNVO.us": {"display": "KNVO-DT", "sources": [["US_LOCALS1", "KNVO-DT.us_locals1"]], "aliases": ["KNVO-DT.us_locals1"]},
    "KNWA.us": {"display": "KNWA-DT", "sources": [["US_LOCALS1", "KNWA-DT.us_locals1"]], "aliases": ["KNWA-DT.us_locals1"]},
    "KNXT.us": {"display": "KNXT-LD", "sources": [["US_LOCALS1", "KNXT-LD.us_locals1"]], "aliases": ["KNXT-LD.us_locals1"]},
    "KOAA.us": {"display": "KOAA-LD", "sources": [["US_LOCALS1", "KOAA-LD.us_locals1"], ["US_LOCALS1", "K30JM-D.us_locals1"], ["US_LOCALS1", "K19HC-D.us_locals1"], ["US_LOCALS1", "KOAA-DT.us_locals1"]], "aliases": ["K19HC-D.us_locals1", "K30JM-D.us_locals1", "KOAA-DT.us_locals1", "KOAA-LD.us_locals1"]},
    "KOAM.2.us": {"display": "KOAM-DT2", "sources": [["US_LOCALS1", "KOAM-DT2.us_locals1"], ["US_LOCALS1", "KFJX-DT.us_locals1"]], "aliases": ["KFJX-DT.us_locals1", "KOAM-DT2.us_locals1"]},
    "KOAM.us": {"display": "KOAM-DT", "sources": [["US_LOCALS1", "KOAM-DT.us_locals1"]], "aliases": ["KOAM-DT.us_locals1"]},
    "KOAT.4.us": {"display": "KOAT-DT4", "sources": [["US_LOCALS1", "KOAT-DT4.us_locals1"]], "aliases": ["KOAT-DT4.us_locals1"]},
    "KOBF.us": {"display": "KOBF-DT", "sources": [["US_LOCALS1", "KOBF-DT.us_locals1"], ["US_LOCALS1", "K12QW-D.us_locals1"], ["US_LOCALS1", "K30GM-D.us_locals1"], ["US_LOCALS1", "KOB-DT.us_locals1"], ["US_LOCALS1", "K29LC-D.us_locals1"], ["US_LOCALS1", "K30KX-D.us_locals1"], ["US_LOCALS1", "K11LP-D.us_locals1"], ["US_LOCALS1", "KOBR-DT.us_locals1"], ["US_LOCALS1", "K25GE-D.us_locals1"], ["US_LOCALS1", "K20HA-D.us_locals1"], ["US_LOCALS1", "K31GJ-D.us_locals1"], ["US_LOCALS1", "K23NF-D.us_locals1"], ["US_LOCALS1", "K26DX-D.us_locals1"], ["US_LOCALS1", "K50IV-D.us_locals1"], ["US_LOCALS1", "K41FM-D.us_locals1"], ["US_LOCALS1", "K42DJ-D.us_locals1"]], "aliases": ["K11LP-D.us_locals1", "K12QW-D.us_locals1", "K20HA-D.us_locals1", "K23NF-D.us_locals1", "K25GE-D.us_locals1", "K26DX-D.us_locals1", "K29LC-D.us_locals1", "K30GM-D.us_locals1", "K30KX-D.us_locals1", "K31GJ-D.us_locals1", "K41FM-D.us_locals1", "K42DJ-D.us_locals1", "K50IV-D.us_locals1", "KOB-DT.us_locals1", "KOBF-DT.us_locals1", "KOBR-DT.us_locals1"]},
    "KOCB.us": {"display": "KOCB-DT", "sources": [["US_LOCALS1", "KOCB-DT.us_locals1"], ["US_LOCALS1", "K34JK-D.us_locals1"]], "aliases": ["K34JK-D.us_locals1", "KOCB-DT.us_locals1"]},
    "KODE.us": {"display": "KODE-DT", "sources": [["US_LOCALS1", "KODE-DT.us_locals1"]], "aliases": ["KODE-DT.us_locals1"]},
    "KODG.us": {"display": "KODG-LD", "sources": [["US_LOCALS1", "KODG-LD.us_locals1"], ["US_LOCALS1", "KBAB-LD.us_locals1"], ["US_LOCALS1", "KOCE-DT.us_locals1"]], "aliases": ["KBAB-LD.us_locals1", "KOCE-DT.us_locals1", "KODG-LD.us_locals1"]},
    "KOGG.us": {"display": "KOGG-DT", "sources": [["US_LOCALS1", "KOGG-DT.us_locals1"], ["US_LOCALS1", "KSIX-DT.us_locals1"], ["US_LOCALS1", "KHNL-DT.us_locals1"]], "aliases": ["KHNL-DT.us_locals1", "KOGG-DT.us_locals1", "KSIX-DT.us_locals1"]},
    "KOHD.us": {"display": "KOHD-DT", "sources": [["US_LOCALS1", "KOHD-DT.us_locals1"], ["US_LOCALS1", "K09YE-D.us_locals1"]], "aliases": ["K09YE-D.us_locals1", "KOHD-DT.us_locals1"]},
    "KOLD.us": {"display": "KOLD-DT", "sources": [["US_LOCALS1", "KOLD-DT.us_locals1"], ["US_LOCALS1", "KOLD-LD.us_locals1"]], "aliases": ["KOLD-DT.us_locals1", "KOLD-LD.us_locals1"]},
    "KOLO.3.us": {"display": "KOLO-DT3", "sources": [["US_LOCALS1", "KOLO-DT3.us_locals1"]], "aliases": ["KOLO-DT3.us_locals1"]},
    "KOLO.us": {"display": "KOLO-DT", "sources": [["US_LOCALS1", "KOLO-DT.us_locals1"], ["US_LOCALS1", "K26GG-D.us_locals1"], ["US_LOCALS1", "K08NQ-D.us_locals1"], ["US_LOCALS1", "K24IB-D.us_locals1"], ["US_LOCALS1", "K45BJ-D.us_locals1"], ["US_LOCALS1", "K55KF-D.us_locals1"], ["US_LOCALS1", "K08LS-D.us_locals1"], ["US_LOCALS1", "K25OT-D.us_locals1"]], "aliases": ["K08LS-D.us_locals1", "K08NQ-D.us_locals1", "K24IB-D.us_locals1", "K25OT-D.us_locals1", "K26GG-D.us_locals1", "K45BJ-D.us_locals1", "K55KF-D.us_locals1", "KOLO-DT.us_locals1"]},
    "KOLR.us": {"display": "KOLR-DT", "sources": [["US_LOCALS1", "KOLR-DT.us_locals1"]], "aliases": ["KOLR-DT.us_locals1"]},
    "KOMI.us": {"display": "KOMI-DT", "sources": [["US_LOCALS1", "KOMI-DT.us_locals1"]], "aliases": ["KOMI-DT.us_locals1"]},
    "KOMO.us": {"display": "KOMO-DT", "sources": [["US_LOCALS1", "KOMO-DT.us_locals1"]], "aliases": ["KOMO-DT.us_locals1"]},
    "KOMU.us": {"display": "KOMU-DT", "sources": [["US_LOCALS1", "KOMU-DT.us_locals1"]], "aliases": ["KOMU-DT.us_locals1"]},
    "KONG.us": {"display": "KONG-DT", "sources": [["US_LOCALS1", "KONG-DT.us_locals1"]], "aliases": ["KONG-DT.us_locals1"]},
    "KORK.us": {"display": "KORK-CD", "sources": [["US_LOCALS1", "KORK-CD.us_locals1"]], "aliases": ["KORK-CD.us_locals1"]},
    "KORO.us": {"display": "KORO-DT", "sources": [["US_LOCALS1", "KORO-DT.us_locals1"]], "aliases": ["KORO-DT.us_locals1"]},
    "KOSA.us": {"display": "KOSA-DT", "sources": [["US_LOCALS1", "KOSA-DT.us_locals1"]], "aliases": ["KOSA-DT.us_locals1"]},
    "KOTR.us": {"display": "KOTR-LD", "sources": [["US_LOCALS1", "KOTR-LD.us_locals1"]], "aliases": ["KOTR-LD.us_locals1"]},
    "KOTV.us": {"display": "KOTV-LD", "sources": [["US_LOCALS1", "KOTV-LD.us_locals1"], ["US_LOCALS1", "KOTV-DT.us_locals1"]], "aliases": ["KOTV-DT.us_locals1", "KOTV-LD.us_locals1"]},
    "KOVR.us": {"display": "KOVR-DT", "sources": [["US_LOCALS1", "KOVR-DT.us_locals1"]], "aliases": ["KOVR-DT.us_locals1"]},
    "KOXI.us": {"display": "KOXI-CD", "sources": [["US_LOCALS1", "KOXI-CD.us_locals1"], ["US_LOCALS1", "KNBX-CD.us_locals1"], ["US_LOCALS1", "KAJF-LD.us_locals1"]], "aliases": ["KAJF-LD.us_locals1", "KNBX-CD.us_locals1", "KOXI-CD.us_locals1"]},
    "KOZJ.us": {"display": "KOZJ-DT", "sources": [["US_LOCALS1", "KOZJ-DT.us_locals1"], ["US_LOCALS1", "KOZK-DT.us_locals1"]], "aliases": ["KOZJ-DT.us_locals1", "KOZK-DT.us_locals1"]},
    "KOZL.us": {"display": "KOZL-DT", "sources": [["US_LOCALS1", "KOZL-DT.us_locals1"]], "aliases": ["KOZL-DT.us_locals1"]},
    "KPAX.2.us": {"display": "KPAX-DT2", "sources": [["US_LOCALS1", "KPAX-DT2.us_locals1"]], "aliases": ["KPAX-DT2.us_locals1"]},
    "KPBN.us": {"display": "KPBN-LD", "sources": [["US_LOCALS1", "KPBN-LD.us_locals1"]], "aliases": ["KPBN-LD.us_locals1"]},
    "KPBS.us": {"display": "KPBS-DT", "sources": [["US_LOCALS1", "KPBS-DT.us_locals1"]], "aliases": ["KPBS-DT.us_locals1"]},
    "KPBT.us": {"display": "KPBT-DT", "sources": [["US_LOCALS1", "KPBT-DT.us_locals1"]], "aliases": ["KPBT-DT.us_locals1"]},
    "KPEJ.us": {"display": "KPEJ-DT", "sources": [["US_LOCALS1", "KPEJ-DT.us_locals1"]], "aliases": ["KPEJ-DT.us_locals1"]},
    "KPIX.us": {"display": "KPIX (CBS) San Francisco", "sources": [["US_LOCALS1", "KPIX-DT.us_locals1"]], "aliases": ["KPIX-DT.us_locals1"]},
    "KPJK.us": {"display": "KPJK-DT", "sources": [["US_LOCALS1", "KPJK-DT.us_locals1"]], "aliases": ["KPJK-DT.us_locals1"]},
    "KPLC.us": {"display": "KPLC-DT", "sources": [["US_LOCALS1", "KPLC-DT.us_locals1"]], "aliases": ["KPLC-DT.us_locals1"]},
    "KPLE.us": {"display": "KPLE-CD", "sources": [["US_LOCALS1", "KPLE-CD.us_locals1"]], "aliases": ["KPLE-CD.us_locals1"]},
    "KPLR.us": {"display": "KPLR-DT", "sources": [["US_LOCALS1", "KPLR-DT.us_locals1"]], "aliases": ["KPLR-DT.us_locals1"]},
    "KPRC.us": {"display": "KPRC (NBC) Houston", "sources": [["US_LOCALS1", "KPRC-DT.us_locals1"]], "aliases": ["KPRC-DT.us_locals1"]},
    "KPSE.us": {"display": "KPSE-LD", "sources": [["US_LOCALS1", "KPSE-LD.us_locals1"]], "aliases": ["KPSE-LD.us_locals1"]},
    "KPSP.2.us": {"display": "KPSP-CD2", "sources": [["US_LOCALS1", "KPSP-CD2.us_locals1"]], "aliases": ["KPSP-CD2.us_locals1"]},
    "KPSP.us": {"display": "KPSP-CD", "sources": [["US_LOCALS1", "KPSP-CD.us_locals1"], ["US_LOCALS1", "KYAV-LD.us_locals1"]], "aliases": ["KPSP-CD.us_locals1", "KYAV-LD.us_locals1"]},
    "KPTB.us": {"display": "KPTB-DT", "sources": [["US_LOCALS1", "KPTB-DT.us_locals1"], ["US_LOCALS1", "KPCB-DT.us_locals1"], ["US_LOCALS1", "KPTF-DT.us_locals1"], ["US_LOCALS1", "KRPV-DT.us_locals1"], ["US_LOCALS1", "KMLM-DT.us_locals1"]], "aliases": ["KMLM-DT.us_locals1", "KPCB-DT.us_locals1", "KPTB-DT.us_locals1", "KPTF-DT.us_locals1", "KRPV-DT.us_locals1"]},
    "KPTH.3.us": {"display": "KPTH-DT3", "sources": [["US_LOCALS1", "KPTH-DT3.us_locals1"]], "aliases": ["KPTH-DT3.us_locals1"]},
    "KPTH.us": {"display": "KPTH-DT", "sources": [["US_LOCALS1", "KPTH-DT.us_locals1"], ["US_LOCALS1", "KPTP-LD.us_locals1"]], "aliases": ["KPTH-DT.us_locals1", "KPTP-LD.us_locals1"]},
    "KPTM.us": {"display": "KPTM-DT", "sources": [["US_LOCALS1", "KPTM-DT.us_locals1"]], "aliases": ["KPTM-DT.us_locals1"]},
    "KPTS.us": {"display": "KPTS-DT", "sources": [["US_LOCALS1", "KPTS-DT.us_locals1"], ["US_LOCALS1", "KPTS-LD.us_locals1"]], "aliases": ["KPTS-DT.us_locals1", "KPTS-LD.us_locals1"]},
    "KPVM.us": {"display": "KPVM-LD", "sources": [["US_LOCALS1", "KPVM-LD.us_locals1"]], "aliases": ["KPVM-LD.us_locals1"]},
    "KPVT.us": {"display": "KPVT-LD", "sources": [["US_LOCALS1", "KPVT-LD.us_locals1"]], "aliases": ["KPVT-LD.us_locals1"]},
    "KPXJ.us": {"display": "KPXJ-DT", "sources": [["US_LOCALS1", "KPXJ-DT.us_locals1"]], "aliases": ["KPXJ-DT.us_locals1"]},
    "KPXO.us": {"display": "KPXO-DT", "sources": [["US_LOCALS1", "KPXO-DT.us_locals1"]], "aliases": ["KPXO-DT.us_locals1"]},
    "KPYX.us": {"display": "KPYX-DT", "sources": [["US_LOCALS1", "KPYX-DT.us_locals1"]], "aliases": ["KPYX-DT.us_locals1"]},
    "KQCA.us": {"display": "KQCA-DT", "sources": [["US_LOCALS1", "KQCA-DT.us_locals1"]], "aliases": ["KQCA-DT.us_locals1"]},
    "KQDF.us": {"display": "KQDF-LD", "sources": [["US_LOCALS1", "KQDF-LD.us_locals1"]], "aliases": ["KQDF-LD.us_locals1"]},
    "KQDK.us": {"display": "KQDK-CD", "sources": [["US_LOCALS1", "KQDK-CD.us_locals1"], ["US_LOCALS1", "KWHS-LD.us_locals1"], ["US_LOCALS1", "KQCK-DT.us_locals1"]], "aliases": ["KQCK-DT.us_locals1", "KQDK-CD.us_locals1", "KWHS-LD.us_locals1"]},
    "KQEG.us": {"display": "KQEG-CD", "sources": [["US_LOCALS1", "KQEG-CD.us_locals1"]], "aliases": ["KQEG-CD.us_locals1"]},
    "KQEH.us": {"display": "KQEH-DT", "sources": [["US_LOCALS1", "KQEH-DT.us_locals1"]], "aliases": ["KQEH-DT.us_locals1"]},
    "KQHO.us": {"display": "KQHO-LD", "sources": [["US_LOCALS1", "KQHO-LD.us_locals1"]], "aliases": ["KQHO-LD.us_locals1"]},
    "KQRM.us": {"display": "KQRM-LD", "sources": [["US_LOCALS1", "KQRM-LD.us_locals1"]], "aliases": ["KQRM-LD.us_locals1"]},
    "KQSL.us": {"display": "KQSL-DT", "sources": [["US_LOCALS1", "KQSL-DT.us_locals1"]], "aliases": ["KQSL-DT.us_locals1"]},
    "KQTV.us": {"display": "KQTV-DT", "sources": [["US_LOCALS1", "KQTV-DT.us_locals1"]], "aliases": ["KQTV-DT.us_locals1"]},
    "KRBC.us": {"display": "KRBC-DT", "sources": [["US_LOCALS1", "KRBC-DT.us_locals1"]], "aliases": ["KRBC-DT.us_locals1"]},
    "KRBK.us": {"display": "KRBK-DT", "sources": [["US_LOCALS1", "KRBK-DT.us_locals1"]], "aliases": ["KRBK-DT.us_locals1"]},
    "KRCA.us": {"display": "KRCA-DT", "sources": [["US_LOCALS1", "KRCA-DT.us_locals1"]], "aliases": ["KRCA-DT.us_locals1"]},
    "KRCB.us": {"display": "KRCB-DT", "sources": [["US_LOCALS1", "KRCB-DT.us_locals1"]], "aliases": ["KRCB-DT.us_locals1"]},
    "KRCG.us": {"display": "KRCG-DT", "sources": [["US_LOCALS1", "KRCG-DT.us_locals1"]], "aliases": ["KRCG-DT.us_locals1"]},
    "KRCR.2.us": {"display": "KRCR-DT2", "sources": [["US_LOCALS1", "KRCR-DT2.us_locals1"]], "aliases": ["KRCR-DT2.us_locals1"]},
    "KRCR.us": {"display": "KRCR-DT", "sources": [["US_LOCALS1", "KRCR-DT.us_locals1"], ["US_LOCALS1", "K15CX-D.us_locals1"], ["US_LOCALS1", "KRCR-LD.us_locals1"]], "aliases": ["K15CX-D.us_locals1", "KRCR-DT.us_locals1", "KRCR-LD.us_locals1"]},
    "KRCW.us": {"display": "KRCW-DT", "sources": [["US_LOCALS1", "KRCW-DT.us_locals1"], ["US_LOCALS1", "K31HK-D.us_locals1"], ["US_LOCALS1", "K31GN-D.us_locals1"], ["US_LOCALS1", "KRCW-LD.us_locals1"]], "aliases": ["K31GN-D.us_locals1", "K31HK-D.us_locals1", "KRCW-DT.us_locals1", "KRCW-LD.us_locals1"]},
    "KRDK.2.us": {"display": "BEK Sports (KRDK-TV2) Fargo, ND", "sources": [["US_LOCALS1", "BEK.Sports.(KRDK-TV2).Fargo,.ND.us_locals1"]], "aliases": ["BEK.Sports.(KRDK-TV2).Fargo,.ND.us_locals1"]},
    "KRDK.us": {"display": "KRDK-DT", "sources": [["US_LOCALS1", "KRDK-DT.us_locals1"]], "aliases": ["KRDK-DT.us_locals1"]},
    "KREN.us": {"display": "KREN-DT", "sources": [["US_LOCALS1", "KREN-DT.us_locals1"]], "aliases": ["KREN-DT.us_locals1"]},
    "KREX.us": {"display": "KREX-DT", "sources": [["US_LOCALS1", "KREX-DT.us_locals1"], ["US_LOCALS1", "KREY-DT.us_locals1"]], "aliases": ["KREX-DT.us_locals1", "KREY-DT.us_locals1"]},
    "KRGV.us": {"display": "KRGV-DT", "sources": [["US_LOCALS1", "KRGV-DT.us_locals1"]], "aliases": ["KRGV-DT.us_locals1"]},
    "KRHD.us": {"display": "KRHD-CD", "sources": [["US_LOCALS1", "KRHD-CD.us_locals1"]], "aliases": ["KRHD-CD.us_locals1"]},
    "KRID.us": {"display": "KRID-LD", "sources": [["US_LOCALS1", "KRID-LD.us_locals1"], ["US_LOCALS1", "KYTL-LD.us_locals1"]], "aliases": ["KRID-LD.us_locals1", "KYTL-LD.us_locals1"]},
    "KRII.us": {"display": "KRII-DT", "sources": [["US_LOCALS1", "KRII-DT.us_locals1"], ["US_LOCALS1", "KBJR-DT.us_locals1"], ["US_LOCALS1", "K42KV-D.us_locals1"], ["US_LOCALS1", "K53CQ-D.us_locals1"]], "aliases": ["K42KV-D.us_locals1", "K53CQ-D.us_locals1", "KBJR-DT.us_locals1", "KRII-DT.us_locals1"]},
    "KRIS.us": {"display": "KRIS-DT", "sources": [["US_LOCALS1", "KRIS-DT.us_locals1"]], "aliases": ["KRIS-DT.us_locals1"]},
    "KRIV.us": {"display": "KRIV (FOX) Houston", "sources": [["US_LOCALS1", "KRIV-DT.us_locals1"]], "aliases": ["KRIV-DT.us_locals1"]},
    "KRMF.us": {"display": "KRMF-LD", "sources": [["US_LOCALS1", "KRMF-LD.us_locals1"]], "aliases": ["KRMF-LD.us_locals1"]},
    "KRMZ.us": {"display": "KRMZ-DT", "sources": [["US_LOCALS1", "KRMZ-DT.us_locals1"], ["US_LOCALS1", "K47LY-D.us_locals1"], ["US_LOCALS1", "K41AE-D.us_locals1"], ["US_LOCALS1", "K15GL-D.us_locals1"], ["US_LOCALS1", "K39MK-D.us_locals1"], ["US_LOCALS1", "KRMA-DT.us_locals1"], ["US_LOCALS1", "K25LT-D.us_locals1"], ["US_LOCALS1", "KTSC-DT.us_locals1"], ["US_LOCALS1", "K41DU-D.us_locals1"], ["US_LOCALS1", "KRMJ-DT.us_locals1"], ["US_LOCALS1", "K24HQ-D.us_locals1"], ["US_LOCALS1", "K43NL-D.us_locals1"], ["US_LOCALS1", "K19HG-D.us_locals1"], ["US_LOCALS1", "KRMU-DT.us_locals1"], ["US_LOCALS1", "K06HN-D.us_locals1"], ["US_LOCALS1", "K32IK-D.us_locals1"]], "aliases": ["K06HN-D.us_locals1", "K15GL-D.us_locals1", "K19HG-D.us_locals1", "K24HQ-D.us_locals1", "K25LT-D.us_locals1", "K32IK-D.us_locals1", "K39MK-D.us_locals1", "K41AE-D.us_locals1", "K41DU-D.us_locals1", "K43NL-D.us_locals1", "K47LY-D.us_locals1", "KRMA-DT.us_locals1", "KRMJ-DT.us_locals1", "KRMU-DT.us_locals1", "KRMZ-DT.us_locals1", "KTSC-DT.us_locals1"]},
    "KRNV.us": {"display": "KRNV-DT", "sources": [["US_LOCALS1", "KRNV-DT.us_locals1"], ["US_LOCALS1", "KXVU-LD.us_locals1"], ["US_LOCALS1", "K24GE-D.us_locals1"], ["US_LOCALS1", "K51DJ-D.us_locals1"], ["US_LOCALS1", "K38FQ-D.us_locals1"], ["US_LOCALS1", "KBVU-DT.us_locals1"], ["US_LOCALS1", "K12MS-D.us_locals1"], ["US_LOCALS1", "KENV-DT.us_locals1"], ["US_LOCALS1", "K12PT-D.us_locals1"], ["US_LOCALS1", "KRTN-DT.us_locals1"], ["US_LOCALS1", "KCVU-DT.us_locals1"], ["US_LOCALS1", "K21FO-D.us_locals1"], ["US_LOCALS1", "K31IE-D.us_locals1"]], "aliases": ["K12MS-D.us_locals1", "K12PT-D.us_locals1", "K21FO-D.us_locals1", "K24GE-D.us_locals1", "K31IE-D.us_locals1", "K38FQ-D.us_locals1", "K51DJ-D.us_locals1", "KBVU-DT.us_locals1", "KCVU-DT.us_locals1", "KENV-DT.us_locals1", "KRNV-DT.us_locals1", "KRTN-DT.us_locals1", "KXVU-LD.us_locals1"]},
    "KRON.us": {"display": "KRON (CW) San Francisco", "sources": [["US_LOCALS1", "KRON-DT.us_locals1"]], "aliases": ["KRON-DT.us_locals1"]},
    "KRQE.2.us": {"display": "KRQE-DT2", "sources": [["US_LOCALS1", "KRQE-DT2.us_locals1"]], "aliases": ["KRQE-DT2.us_locals1"]},
    "KRSU.us": {"display": "KRSU-DT", "sources": [["US_LOCALS1", "KRSU-DT.us_locals1"]], "aliases": ["KRSU-DT.us_locals1"]},
    "KRWB.us": {"display": "KRWB-DT", "sources": [["US_LOCALS1", "KRWB-DT.us_locals1"], ["US_LOCALS1", "KWBQ-DT.us_locals1"]], "aliases": ["KRWB-DT.us_locals1", "KWBQ-DT.us_locals1"]},
    "KRXI.2.us": {"display": "KRXI-DT2", "sources": [["US_LOCALS1", "KRXI-DT2.us_locals1"]], "aliases": ["KRXI-DT2.us_locals1"]},
    "KSAN.us": {"display": "KSAN-DT", "sources": [["US_LOCALS1", "KSAN-DT.us_locals1"]], "aliases": ["KSAN-DT.us_locals1"]},
    "KSAT.us": {"display": "KSAT-DT", "sources": [["US_LOCALS1", "KSAT-DT.us_locals1"]], "aliases": ["KSAT-DT.us_locals1"]},
    "KSAW.us": {"display": "KSAW-LD", "sources": [["US_LOCALS1", "KSAW-LD.us_locals1"]], "aliases": ["KSAW-LD.us_locals1"]},
    "KSBT.us": {"display": "KSBT-LD", "sources": [["US_LOCALS1", "KSBT-LD.us_locals1"], ["US_LOCALS1", "KSCN-DT.us_locals1"]], "aliases": ["KSBT-LD.us_locals1", "KSCN-DT.us_locals1"]},
    "KSBW.2.us": {"display": "KSBW-DT2", "sources": [["US_LOCALS1", "KSBW-DT2.us_locals1"]], "aliases": ["KSBW-DT2.us_locals1"]},
    "KSBW.us": {"display": "KSBW-DT", "sources": [["US_LOCALS1", "KSBW-DT.us_locals1"]], "aliases": ["KSBW-DT.us_locals1"]},
    "KSCC.us": {"display": "KSCC-DT", "sources": [["US_LOCALS1", "KSCC-DT.us_locals1"]], "aliases": ["KSCC-DT.us_locals1"]},
    "KSCE.us": {"display": "KSCE-DT", "sources": [["US_LOCALS1", "KSCE-DT.us_locals1"]], "aliases": ["KSCE-DT.us_locals1"]},
    "KSCI.us": {"display": "KSCI-DT", "sources": [["US_LOCALS1", "KSCI-DT.us_locals1"]], "aliases": ["KSCI-DT.us_locals1"]},
    "KSCW.us": {"display": "KSCW-DT", "sources": [["US_LOCALS1", "KSCW-DT.us_locals1"]], "aliases": ["KSCW-DT.us_locals1"]},
    "KSDK.us": {"display": "KSDK-DT", "sources": [["US_LOCALS1", "KSDK-DT.us_locals1"]], "aliases": ["KSDK-DT.us_locals1"]},
    "KSEE.us": {"display": "KSEE-DT", "sources": [["US_LOCALS1", "KSEE-DT.us_locals1"]], "aliases": ["KSEE-DT.us_locals1"]},
    "KSFL.us": {"display": "KSFL-DT", "sources": [["US_LOCALS1", "KSFL-DT.us_locals1"]], "aliases": ["KSFL-DT.us_locals1"]},
    "KSFV.us": {"display": "KSFV-CD", "sources": [["US_LOCALS1", "KSFV-CD.us_locals1"]], "aliases": ["KSFV-CD.us_locals1"]},
    "KSHB.us": {"display": "KSHB-DT", "sources": [["US_LOCALS1", "KSHB-DT.us_locals1"]], "aliases": ["KSHB-DT.us_locals1"]},
    "KSHV.us": {"display": "KSHV-DT", "sources": [["US_LOCALS1", "KSHV-DT.us_locals1"]], "aliases": ["KSHV-DT.us_locals1"]},
    "KSKN.us": {"display": "KSKN-DT", "sources": [["US_LOCALS1", "KSKN-DT.us_locals1"]], "aliases": ["KSKN-DT.us_locals1"]},
    "KSLA.us": {"display": "KSLA-DT", "sources": [["US_LOCALS1", "KSLA-DT.us_locals1"]], "aliases": ["KSLA-DT.us_locals1"]},
    "KSLM.us": {"display": "KSLM-LD", "sources": [["US_LOCALS1", "KSLM-LD.us_locals1"], ["US_LOCALS1", "KVDO-LD.us_locals1"], ["US_LOCALS1", "KWVT-LD.us_locals1"], ["US_LOCALS1", "KPWC-LD.us_locals1"]], "aliases": ["KPWC-LD.us_locals1", "KSLM-LD.us_locals1", "KVDO-LD.us_locals1", "KWVT-LD.us_locals1"]},
    "KSMO.us": {"display": "KSMO-DT", "sources": [["US_LOCALS1", "KSMO-DT.us_locals1"]], "aliases": ["KSMO-DT.us_locals1"]},
    "KSMQ.us": {"display": "KSMQ-DT", "sources": [["US_LOCALS1", "KSMQ-DT.us_locals1"]], "aliases": ["KSMQ-DT.us_locals1"]},
    "KSMS.us": {"display": "KSMS-DT", "sources": [["US_LOCALS1", "KSMS-DT.us_locals1"]], "aliases": ["KSMS-DT.us_locals1"]},
    "KSMV.us": {"display": "KSMV-LD", "sources": [["US_LOCALS1", "KSMV-LD.us_locals1"], ["US_LOCALS1", "KVMD-DT.us_locals1"]], "aliases": ["KSMV-LD.us_locals1", "KVMD-DT.us_locals1"]},
    "KSNB.us": {"display": "KSNB-DT", "sources": [["US_LOCALS1", "KSNB-DT.us_locals1"]], "aliases": ["KSNB-DT.us_locals1"]},
    "KSNF.us": {"display": "KSNF-DT", "sources": [["US_LOCALS1", "KSNF-DT.us_locals1"]], "aliases": ["KSNF-DT.us_locals1"]},
    "KSNT.us": {"display": "KSNT-DT", "sources": [["US_LOCALS1", "KSNT-DT.us_locals1"]], "aliases": ["KSNT-DT.us_locals1"]},
    "KSNV.us": {"display": "KSNV-DT", "sources": [["US_LOCALS1", "KSNV-DT.us_locals1"]], "aliases": ["KSNV-DT.us_locals1"]},
    "KSNW.us": {"display": "KSNW-DT", "sources": [["US_LOCALS1", "KSNW-DT.us_locals1"], ["US_LOCALS1", "KSNG-DT.us_locals1"], ["US_LOCALS1", "KSNK-DT.us_locals1"], ["US_LOCALS1", "KSNL-LD.us_locals1"], ["US_LOCALS1", "KSNC-DT.us_locals1"]], "aliases": ["KSNC-DT.us_locals1", "KSNG-DT.us_locals1", "KSNK-DT.us_locals1", "KSNL-LD.us_locals1", "KSNW-DT.us_locals1"]},
    "KSPR.us": {"display": "KSPR-LD", "sources": [["US_LOCALS1", "KSPR-LD.us_locals1"]], "aliases": ["KSPR-LD.us_locals1"]},
    "KSTC.us": {"display": "KSTC-DT", "sources": [["US_LOCALS1", "KSTC-DT.us_locals1"], ["US_LOCALS1", "K49AJ-D.us_locals1"], ["US_LOCALS1", "K45EH-D.us_locals1"], ["US_LOCALS1", "K19IH-D.us_locals1"], ["US_LOCALS1", "K14KE-D.us_locals1"]], "aliases": ["K14KE-D.us_locals1", "K19IH-D.us_locals1", "K45EH-D.us_locals1", "K49AJ-D.us_locals1", "KSTC-DT.us_locals1"]},
    "KSTS.us": {"display": "KSTS-DT", "sources": [["US_LOCALS1", "KSTS-DT.us_locals1"]], "aliases": ["KSTS-DT.us_locals1"]},
    "KSTW.us": {"display": "KSTW-DT", "sources": [["US_LOCALS1", "KSTW-DT.us_locals1"]], "aliases": ["KSTW-DT.us_locals1"]},
    "KSVT.us": {"display": "KSVT-LD", "sources": [["US_LOCALS1", "KSVT-LD.us_locals1"]], "aliases": ["KSVT-LD.us_locals1"]},
    "KSWB.us": {"display": "KSWB-DT", "sources": [["US_LOCALS1", "KSWB-DT.us_locals1"]], "aliases": ["KSWB-DT.us_locals1"]},
    "KSWL.us": {"display": "KSWL-LD", "sources": [["US_LOCALS1", "KSWL-LD.us_locals1"]], "aliases": ["KSWL-LD.us_locals1"]},
    "KSWO.us": {"display": "KSWO-DT", "sources": [["US_LOCALS1", "KSWO-DT.us_locals1"]], "aliases": ["KSWO-DT.us_locals1"]},
    "KTAB.us": {"display": "KTAB-DT", "sources": [["US_LOCALS1", "KTAB-DT.us_locals1"]], "aliases": ["KTAB-DT.us_locals1"]},
    "KTAL.us": {"display": "KTAL-DT", "sources": [["US_LOCALS1", "KTAL-DT.us_locals1"]], "aliases": ["KTAL-DT.us_locals1"]},
    "KTAV.us": {"display": "KTAV-LD", "sources": [["US_LOCALS1", "KTAV-LD.us_locals1"]], "aliases": ["KTAV-LD.us_locals1"]},
    "KTAZ.us": {"display": "KTAZ-DT", "sources": [["US_LOCALS1", "KTAZ-DT.us_locals1"]], "aliases": ["KTAZ-DT.us_locals1"]},
    "KTBC.us": {"display": "KTBC-DT", "sources": [["US_LOCALS1", "KTBC-DT.us_locals1"]], "aliases": ["KTBC-DT.us_locals1"]},
    "KTBS.us": {"display": "KTBS-DT", "sources": [["US_LOCALS1", "KTBS-DT.us_locals1"]], "aliases": ["KTBS-DT.us_locals1"]},
    "KTCA.us": {"display": "KTCA-DT", "sources": [["US_LOCALS1", "KTCA-DT.us_locals1"], ["US_LOCALS1", "K36IV-D.us_locals1"], ["US_LOCALS1", "K26CS-D.us_locals1"]], "aliases": ["K26CS-D.us_locals1", "K36IV-D.us_locals1", "KTCA-DT.us_locals1"]},
    "KTCJ.us": {"display": "KTCJ-LD", "sources": [["US_LOCALS1", "KTCJ-LD.us_locals1"], ["US_LOCALS1", "KHFD-LD.us_locals1"], ["US_LOCALS1", "KRHP-LD.us_locals1"], ["US_LOCALS1", "K22HS-D.us_locals1"]], "aliases": ["K22HS-D.us_locals1", "KHFD-LD.us_locals1", "KRHP-LD.us_locals1", "KTCJ-LD.us_locals1"]},
    "KTDO.us": {"display": "KTDO-DT", "sources": [["US_LOCALS1", "KTDO-DT.us_locals1"]], "aliases": ["KTDO-DT.us_locals1"]},
    "KTEN.3.us": {"display": "KTEN-DT3", "sources": [["US_LOCALS1", "KTEN-DT3.us_locals1"]], "aliases": ["KTEN-DT3.us_locals1"]},
    "KTEN.us": {"display": "KTEN-DT", "sources": [["US_LOCALS1", "KTEN-DT.us_locals1"]], "aliases": ["KTEN-DT.us_locals1"]},
    "KTFD.us": {"display": "KTFD-DT", "sources": [["US_LOCALS1", "KTFD-DT.us_locals1"]], "aliases": ["KTFD-DT.us_locals1"]},
    "KTFK.us": {"display": "KTFK-DT", "sources": [["US_LOCALS1", "KTFK-DT.us_locals1"]], "aliases": ["KTFK-DT.us_locals1"]},
    "KTFN.us": {"display": "KTFN-DT", "sources": [["US_LOCALS1", "KTFN-DT.us_locals1"]], "aliases": ["KTFN-DT.us_locals1"]},
    "KTFO.us": {"display": "KTFO-CD", "sources": [["US_LOCALS1", "KTFO-CD.us_locals1"]], "aliases": ["KTFO-CD.us_locals1"]},
    "KTFQ.us": {"display": "KTFQ-DT", "sources": [["US_LOCALS1", "KTFQ-DT.us_locals1"]], "aliases": ["KTFQ-DT.us_locals1"]},
    "KTFV.us": {"display": "KTFV-CD", "sources": [["US_LOCALS1", "KTFV-CD.us_locals1"]], "aliases": ["KTFV-CD.us_locals1"]},
    "KTGM.us": {"display": "KTGM-DT", "sources": [["US_LOCALS1", "KTGM-DT.us_locals1"]], "aliases": ["KTGM-DT.us_locals1"]},
    "KTHV.us": {"display": "KTHV-DT", "sources": [["US_LOCALS1", "KTHV-DT.us_locals1"]], "aliases": ["KTHV-DT.us_locals1"]},
    "KTKA.us": {"display": "KTKA-DT", "sources": [["US_LOCALS1", "KTKA-DT.us_locals1"]], "aliases": ["KTKA-DT.us_locals1"]},
    "KTLE.us": {"display": "KTLE-LD", "sources": [["US_LOCALS1", "KTLE-LD.us_locals1"]], "aliases": ["KTLE-LD.us_locals1"]},
    "KTLM.us": {"display": "KTLM-LD", "sources": [["US_LOCALS1", "KTLM-LD.us_locals1"], ["US_LOCALS1", "KTLM-DT.us_locals1"]], "aliases": ["KTLM-DT.us_locals1", "KTLM-LD.us_locals1"]},
    "KTLN.us": {"display": "KTLN-DT", "sources": [["US_LOCALS1", "KTLN-DT.us_locals1"]], "aliases": ["KTLN-DT.us_locals1"]},
    "KTLO.us": {"display": "KTLO-LD", "sources": [["US_LOCALS1", "KTLO-LD.us_locals1"]], "aliases": ["KTLO-LD.us_locals1"]},
    "KTMD.us": {"display": "KTMD (Telemundo) Houston", "sources": [["US_LOCALS1", "KTMD-DT.us_locals1"]], "aliases": ["KTMD-DT.us_locals1"]},
    "KTMF.us": {"display": "KTMF-DT", "sources": [["US_LOCALS1", "KTMF-DT.us_locals1"], ["US_LOCALS1", "K07EN-D.us_locals1"], ["US_LOCALS1", "K07CH-D.us_locals1"], ["US_LOCALS1", "K15IY-D.us_locals1"], ["US_LOCALS1", "KWYB-DT.us_locals1"], ["US_LOCALS1", "KTMF-LD.us_locals1"], ["US_LOCALS1", "K19GD-D.us_locals1"], ["US_LOCALS1", "K45DQ-D.us_locals1"], ["US_LOCALS1", "KWYB-LD.us_locals1"], ["US_LOCALS1", "K38OE-D.us_locals1"]], "aliases": ["K07CH-D.us_locals1", "K07EN-D.us_locals1", "K15IY-D.us_locals1", "K19GD-D.us_locals1", "K38OE-D.us_locals1", "K45DQ-D.us_locals1", "KTMF-DT.us_locals1", "KTMF-LD.us_locals1", "KWYB-DT.us_locals1", "KWYB-LD.us_locals1"]},
    "KTMJ.us": {"display": "KTMJ-CD", "sources": [["US_LOCALS1", "KTMJ-CD.us_locals1"]], "aliases": ["KTMJ-CD.us_locals1"]},
    "KTNW.us": {"display": "KTNW-DT", "sources": [["US_LOCALS1", "KTNW-DT.us_locals1"]], "aliases": ["KTNW-DT.us_locals1"]},
    "KTOO.us": {"display": "KTOO-DT", "sources": [["US_LOCALS1", "KTOO-DT.us_locals1"], ["US_LOCALS1", "K12LA-D.us_locals1"], ["US_LOCALS1", "KAKM-DT.us_locals1"], ["US_LOCALS1", "K21AM-D.us_locals1"], ["US_LOCALS1", "K07PF-D.us_locals1"], ["US_LOCALS1", "KYUK-DT.us_locals1"], ["US_LOCALS1", "K48AC-D.us_locals1"]], "aliases": ["K07PF-D.us_locals1", "K12LA-D.us_locals1", "K21AM-D.us_locals1", "K48AC-D.us_locals1", "KAKM-DT.us_locals1", "KTOO-DT.us_locals1", "KYUK-DT.us_locals1"]},
    "KTPN.us": {"display": "KTPN-LD", "sources": [["US_LOCALS1", "KTPN-LD.us_locals1"]], "aliases": ["KTPN-LD.us_locals1"]},
    "KTRE.us": {"display": "KTRE-DT", "sources": [["US_LOCALS1", "KTRE-DT.us_locals1"]], "aliases": ["KTRE-DT.us_locals1"]},
    "KTRK.us": {"display": "KTRK (ABC) Houston", "sources": [["US_LOCALS1", "KTRK-DT.us_locals1"]], "aliases": ["KTRK-DT.us_locals1"]},
    "KTSF.us": {"display": "KTSF-DT", "sources": [["US_LOCALS1", "KTSF-DT.us_locals1"]], "aliases": ["KTSF-DT.us_locals1"]},
    "KTSH.us": {"display": "KTSH-CD", "sources": [["US_LOCALS1", "KTSH-CD.us_locals1"]], "aliases": ["KTSH-CD.us_locals1"]},
    "KTSM.us": {"display": "KTSM-DT", "sources": [["US_LOCALS1", "KTSM-DT.us_locals1"]], "aliases": ["KTSM-DT.us_locals1"]},
    "KTTC.2.us": {"display": "KTTC-DT2", "sources": [["US_LOCALS1", "KTTC-DT2.us_locals1"]], "aliases": ["KTTC-DT2.us_locals1"]},
    "KTTC.us": {"display": "KTTC-DT", "sources": [["US_LOCALS1", "KTTC-DT.us_locals1"]], "aliases": ["KTTC-DT.us_locals1"]},
    "KTTU.us": {"display": "KTTU-DT", "sources": [["US_LOCALS1", "KTTU-DT.us_locals1"]], "aliases": ["KTTU-DT.us_locals1"]},
    "KTTV.us": {"display": "KTTV (FOX) Los Angeles", "sources": [["US_LOCALS1", "KTTV-DT.us_locals1"], ["US_LOCALS1", "K32NA-D.us_locals1"], ["US_LOCALS1", "K27JD-D.us_locals1"]], "aliases": ["K27JD-D.us_locals1", "K32NA-D.us_locals1", "KTTV-DT.us_locals1"]},
    "KTTZ.us": {"display": "KTTZ-DT", "sources": [["US_LOCALS1", "KTTZ-DT.us_locals1"]], "aliases": ["KTTZ-DT.us_locals1"]},
    "KTUL.2.us": {"display": "KTUL-DT2", "sources": [["US_LOCALS1", "KTUL-DT2.us_locals1"]], "aliases": ["KTUL-DT2.us_locals1"]},
    "KTUL.us": {"display": "KTUL-DT", "sources": [["US_LOCALS1", "KTUL-DT.us_locals1"], ["US_LOCALS1", "KTUL-LD.us_locals1"]], "aliases": ["KTUL-DT.us_locals1", "KTUL-LD.us_locals1"]},
    "KTUZ.us": {"display": "KTUZ-DT", "sources": [["US_LOCALS1", "KTUZ-DT.us_locals1"]], "aliases": ["KTUZ-DT.us_locals1"]},
    "KTVA.us": {"display": "KTVA-DT", "sources": [["US_LOCALS1", "KTVA-DT.us_locals1"]], "aliases": ["KTVA-DT.us_locals1"]},
    "KTVD.us": {"display": "KTVD-DT", "sources": [["US_LOCALS1", "KTVD-DT.us_locals1"]], "aliases": ["KTVD-DT.us_locals1"]},
    "KTVE.us": {"display": "KTVE-DT", "sources": [["US_LOCALS1", "KTVE-DT.us_locals1"]], "aliases": ["KTVE-DT.us_locals1"]},
    "KTVF.us": {"display": "KTVF-DT", "sources": [["US_LOCALS1", "KTVF-DT.us_locals1"]], "aliases": ["KTVF-DT.us_locals1"]},
    "KTVI.us": {"display": "KTVI-DT", "sources": [["US_LOCALS1", "KTVI-DT.us_locals1"]], "aliases": ["KTVI-DT.us_locals1"]},
    "KTVL.us": {"display": "KTVL-DT", "sources": [["US_LOCALS1", "KTVL-DT.us_locals1"], ["US_LOCALS1", "K47LD-D.us_locals1"], ["US_LOCALS1", "K19HH-D.us_locals1"], ["US_LOCALS1", "K25JW-D.us_locals1"]], "aliases": ["K19HH-D.us_locals1", "K25JW-D.us_locals1", "K47LD-D.us_locals1", "KTVL-DT.us_locals1"]},
    "KTVO.us": {"display": "KTVO-DT", "sources": [["US_LOCALS1", "KTVO-DT.us_locals1"]], "aliases": ["KTVO-DT.us_locals1"]},
    "KTVP.us": {"display": "KTVP-LD", "sources": [["US_LOCALS1", "KTVP-LD.us_locals1"], ["US_LOCALS1", "K31FD-D.us_locals1"], ["US_LOCALS1", "K02EG-D.us_locals1"], ["US_LOCALS1", "KCNH-LD.us_locals1"], ["US_LOCALS1", "WJXE-LD.us_locals1"], ["US_LOCALS1", "KHSV-DT.us_locals1"], ["US_LOCALS1", "K31NF-D.us_locals1"], ["US_LOCALS1", "K19IP-D.us_locals1"], ["US_LOCALS1", "WZPA-LD.us_locals1"], ["US_LOCALS1", "K25OB-CD.us_locals1"], ["US_LOCALS1", "K17CL-D.us_locals1"], ["US_LOCALS1", "KLEG-CD.us_locals1"], ["US_LOCALS1", "K32LO-D.us_locals1"], ["US_LOCALS1", "KZLL-LD.us_locals1"]], "aliases": ["K02EG-D.us_locals1", "K17CL-D.us_locals1", "K19IP-D.us_locals1", "K25OB-CD.us_locals1", "K31FD-D.us_locals1", "K31NF-D.us_locals1", "K32LO-D.us_locals1", "KCNH-LD.us_locals1", "KHSV-DT.us_locals1", "KLEG-CD.us_locals1", "KTVP-LD.us_locals1", "KZLL-LD.us_locals1", "WJXE-LD.us_locals1", "WZPA-LD.us_locals1"]},
    "KTVS.us": {"display": "KTVS-LD", "sources": [["US_LOCALS1", "KTVS-LD.us_locals1"]], "aliases": ["KTVS-LD.us_locals1"]},
    "KTVT.us": {"display": "KTVT (CBS) Dallas-Fort Worth", "sources": [["US_LOCALS1", "KTVT-DT.us_locals1"]], "aliases": ["KTVT-DT.us_locals1"]},
    "KTVU.us": {"display": "KTVU (FOX) San Francisco", "sources": [["US_LOCALS1", "KTVU-LD.us_locals1"], ["US_LOCALS1", "KTVU-DT.us_locals1"]], "aliases": ["KTVU-DT.us_locals1", "KTVU-LD.us_locals1"]},
    "KTWO.us": {"display": "KTWO-DT", "sources": [["US_LOCALS1", "KTWO-DT.us_locals1"], ["US_LOCALS1", "KKTQ-LD.us_locals1"], ["US_LOCALS1", "K26LW-D.us_locals1"]], "aliases": ["K26LW-D.us_locals1", "KKTQ-LD.us_locals1", "KTWO-DT.us_locals1"]},
    "KTXA.us": {"display": "KTXA-DT", "sources": [["US_LOCALS1", "KTXA-DT.us_locals1"]], "aliases": ["KTXA-DT.us_locals1"]},
    "KTXE.us": {"display": "KTXE-LD", "sources": [["US_LOCALS1", "KTXE-LD.us_locals1"], ["US_LOCALS1", "KTXS-DT.us_locals1"]], "aliases": ["KTXE-LD.us_locals1", "KTXS-DT.us_locals1"]},
    "KTXH.us": {"display": "KTXH-DT", "sources": [["US_LOCALS1", "KTXH-DT.us_locals1"]], "aliases": ["KTXH-DT.us_locals1"]},
    "KTXL.us": {"display": "KTXL-DT", "sources": [["US_LOCALS1", "KTXL-DT.us_locals1"]], "aliases": ["KTXL-DT.us_locals1"]},
    "KUAC.us": {"display": "KUAC-DT", "sources": [["US_LOCALS1", "KUAC-DT.us_locals1"]], "aliases": ["KUAC-DT.us_locals1"]},
    "KUAM.us": {"display": "KUAM-DT", "sources": [["US_LOCALS1", "KUAM-DT.us_locals1"]], "aliases": ["KUAM-DT.us_locals1"]},
    "KUAN.us": {"display": "KUAN-LD", "sources": [["US_LOCALS1", "KUAN-LD.us_locals1"]], "aliases": ["KUAN-LD.us_locals1"]},
    "KUAT.us": {"display": "KUAT-DT", "sources": [["US_LOCALS1", "KUAT-DT.us_locals1"], ["US_LOCALS1", "KUAS-DT.us_locals1"]], "aliases": ["KUAS-DT.us_locals1", "KUAT-DT.us_locals1"]},
    "KUBE.us": {"display": "KUBE-DT", "sources": [["US_LOCALS1", "KUBE-DT.us_locals1"]], "aliases": ["KUBE-DT.us_locals1"]},
    "KUCW.us": {"display": "KUCW-DT", "sources": [["US_LOCALS1", "KUCW-DT.us_locals1"], ["US_LOCALS1", "K32IT-D.us_locals1"], ["US_LOCALS1", "K43MD-D.us_locals1"], ["US_LOCALS1", "K30KI-D.us_locals1"], ["US_LOCALS1", "K35GQ-D.us_locals1"], ["US_LOCALS1", "K18KO-D.us_locals1"], ["US_LOCALS1", "K29IZ-D.us_locals1"], ["US_LOCALS1", "K43JT-D.us_locals1"], ["US_LOCALS1", "K34GO-D.us_locals1"], ["US_LOCALS1", "K16MU-D.us_locals1"], ["US_LOCALS1", "K41KE-D.us_locals1"], ["US_LOCALS1", "K43JF-D.us_locals1"], ["US_LOCALS1", "K26JB-D.us_locals1"], ["US_LOCALS1", "K38IF-D.us_locals1"], ["US_LOCALS1", "K48JD-D.us_locals1"], ["US_LOCALS1", "K31FQ-D.us_locals1"], ["US_LOCALS1", "K33HO-D.us_locals1"], ["US_LOCALS1", "K50LI-D.us_locals1"], ["US_LOCALS1", "K11IY-D.us_locals1"], ["US_LOCALS1", "K34HE-D.us_locals1"], ["US_LOCALS1", "K48FJ-D.us_locals1"], ["US_LOCALS1", "K51BK-30.us_locals1"], ["US_LOCALS1", "K17GT-D.us_locals1"], ["US_LOCALS1", "K46IW-D.us_locals1"], ["US_LOCALS1", "K24IN-D.us_locals1"], ["US_LOCALS1", "K17JD-D.us_locals1"], ["US_LOCALS1", "K33FY-D.us_locals1"], ["US_LOCALS1", "K24GK-D.us_locals1"], ["US_LOCALS1", "KUWB-LD.us_locals1"], ["US_LOCALS1", "K30GC-D.us_locals1"]], "aliases": ["K11IY-D.us_locals1", "K16MU-D.us_locals1", "K17GT-D.us_locals1", "K17JD-D.us_locals1", "K18KO-D.us_locals1", "K24GK-D.us_locals1", "K24IN-D.us_locals1", "K26JB-D.us_locals1", "K29IZ-D.us_locals1", "K30GC-D.us_locals1", "K30KI-D.us_locals1", "K31FQ-D.us_locals1", "K32IT-D.us_locals1", "K33FY-D.us_locals1", "K33HO-D.us_locals1", "K34GO-D.us_locals1", "K34HE-D.us_locals1", "K35GQ-D.us_locals1", "K38IF-D.us_locals1", "K41KE-D.us_locals1", "K43JF-D.us_locals1", "K43JT-D.us_locals1", "K43MD-D.us_locals1", "K46IW-D.us_locals1", "K48FJ-D.us_locals1", "K48JD-D.us_locals1", "K50LI-D.us_locals1", "K51BK-30.us_locals1", "KUCW-DT.us_locals1", "KUWB-LD.us_locals1"]},
    "KUDF.us": {"display": "KUDF-LD", "sources": [["US_LOCALS1", "KUDF-LD.us_locals1"]], "aliases": ["KUDF-LD.us_locals1"]},
    "KUER.FM.us": {"display": "KUER-FM", "sources": [["US_LOCALS1", "K33DO-D91.us_locals1"], ["US_LOCALS1", "K22KP-D91.us_locals1"], ["US_LOCALS1", "K27HR-D91.us_locals1"], ["US_LOCALS1", "KUEN-D91.us_locals1"], ["US_LOCALS1", "K31ELD-91.us_locals1"], ["US_LOCALS1", "K34FV-D91.us_locals1"], ["US_LOCALS1", "K46DF-D91.us_locals1"], ["US_LOCALS1", "K19LV91.us_locals1"], ["US_LOCALS1", "K23DP-91.us_locals1"], ["US_LOCALS1", "K16IB-91.us_locals1"]], "aliases": ["K16IB-91.us_locals1", "K19LV91.us_locals1", "K22KP-D91.us_locals1", "K23DP-91.us_locals1", "K27HR-D91.us_locals1", "K31ELD-91.us_locals1", "K33DO-D91.us_locals1", "K34FV-D91.us_locals1", "K46DF-D91.us_locals1", "KUEN-D91.us_locals1"]},
    "KUGB.us": {"display": "KUGB-CD", "sources": [["US_LOCALS1", "KUGB-CD.us_locals1"]], "aliases": ["KUGB-CD.us_locals1"]},
    "KUHT.us": {"display": "KUHT (PBS) Houston", "sources": [["US_LOCALS1", "KUHT-DT.us_locals1"]], "aliases": ["KUHT-DT.us_locals1"]},
    "KUIL.us": {"display": "KUIL-LD", "sources": [["US_LOCALS1", "KUIL-LD.us_locals1"]], "aliases": ["KUIL-LD.us_locals1"]},
    "KULX.us": {"display": "KULX-CD", "sources": [["US_LOCALS1", "KULX-CD.us_locals1"], ["US_LOCALS1", "K16HS-D.us_locals1"], ["US_LOCALS1", "KEJT-CD.us_locals1"], ["US_LOCALS1", "KTMW-DT.us_locals1"]], "aliases": ["K16HS-D.us_locals1", "KEJT-CD.us_locals1", "KTMW-DT.us_locals1", "KULX-CD.us_locals1"]},
    "KUNA.us": {"display": "KUNA-LD", "sources": [["US_LOCALS1", "KUNA-LD.us_locals1"]], "aliases": ["KUNA-LD.us_locals1"]},
    "KUNP.us": {"display": "KUNP-DT", "sources": [["US_LOCALS1", "KUNP-DT.us_locals1"], ["US_LOCALS1", "KUNP-LD.us_locals1"], ["US_LOCALS1", "KATU-DT2.us_locals1"]], "aliases": ["KATU-DT2.us_locals1", "KUNP-DT.us_locals1", "KUNP-LD.us_locals1"]},
    "KUNS.us": {"display": "KUNS-DT", "sources": [["US_LOCALS1", "KUNS-DT.us_locals1"]], "aliases": ["KUNS-DT.us_locals1"]},
    "KUNW.us": {"display": "KUNW-CD", "sources": [["US_LOCALS1", "KUNW-CD.us_locals1"], ["US_LOCALS1", "KVVK-CD.us_locals1"]], "aliases": ["KUNW-CD.us_locals1", "KVVK-CD.us_locals1"]},
    "KUPB.us": {"display": "KUPB-DT", "sources": [["US_LOCALS1", "KUPB-DT.us_locals1"], ["US_LOCALS1", "KEUS-CD.us_locals1"]], "aliases": ["KEUS-CD.us_locals1", "KUPB-DT.us_locals1"]},
    "KUSI.us": {"display": "KUSI-DT", "sources": [["US_LOCALS1", "KUSI-DT.us_locals1"]], "aliases": ["KUSI-DT.us_locals1"]},
    "KUTH.us": {"display": "KUTH-DT", "sources": [["US_LOCALS1", "KUTH-DT.us_locals1"]], "aliases": ["KUTH-DT.us_locals1"]},
    "KUVE.us": {"display": "KUVE-CD", "sources": [["US_LOCALS1", "KUVE-CD.us_locals1"], ["US_LOCALS1", "KUVE-DT.us_locals1"]], "aliases": ["KUVE-CD.us_locals1", "KUVE-DT.us_locals1"]},
    "KUVI.us": {"display": "KUVI-DT", "sources": [["US_LOCALS1", "KUVI-DT.us_locals1"], ["US_LOCALS1", "K24KTD-2.us_locals1"], ["US_LOCALS1", "KGWZ-LD.us_locals1"], ["US_LOCALS1", "KTBU-DT.us_locals1"]], "aliases": ["K24KTD-2.us_locals1", "KGWZ-LD.us_locals1", "KTBU-DT.us_locals1", "KUVI-DT.us_locals1"]},
    "KUVM.us": {"display": "KUVM-LD", "sources": [["US_LOCALS1", "KUVM-LD.us_locals1"], ["US_LOCALS1", "WXOD-LD.us_locals1"], ["US_LOCALS1", "KAJR-LD.us_locals1"], ["US_LOCALS1", "WJMB-CD.us_locals1"], ["US_LOCALS1", "WQDT-LD.us_locals1"], ["US_LOCALS1", "WUDL-LD.us_locals1"], ["US_LOCALS1", "W23EW-D.us_locals1"], ["US_LOCALS1", "KWMO-LD.us_locals1"], ["US_LOCALS1", "WVTT-CD.us_locals1"], ["US_LOCALS1", "WDWO-CD.us_locals1"], ["US_LOCALS1", "WUVM-LD.us_locals1"], ["US_LOCALS1", "WXAX-CD.us_locals1"], ["US_LOCALS1", "KHIZ-LD.us_locals1"], ["US_LOCALS1", "W15EB-D.us_locals1"], ["US_LOCALS1", "WFWC-CD.us_locals1"]], "aliases": ["KAJR-LD.us_locals1", "KHIZ-LD.us_locals1", "KUVM-LD.us_locals1", "KWMO-LD.us_locals1", "W15EB-D.us_locals1", "W23EW-D.us_locals1", "WDWO-CD.us_locals1", "WFWC-CD.us_locals1", "WJMB-CD.us_locals1", "WQDT-LD.us_locals1", "WUDL-LD.us_locals1", "WUVM-LD.us_locals1", "WVTT-CD.us_locals1", "WXAX-CD.us_locals1", "WXOD-LD.us_locals1"]},
    "KUVN.us": {"display": "KUVN (Univision) Dallas-Fort Worth", "sources": [["US_LOCALS1", "KUVN-DT.us_locals1"], ["US_LOCALS1", "KUVN-CD.us_locals1"]], "aliases": ["KUVN-CD.us_locals1", "KUVN-DT.us_locals1"]},
    "KUVS.us": {"display": "KUVS-DT", "sources": [["US_LOCALS1", "KUVS-DT.us_locals1"], ["US_LOCALS1", "KEZT-CD.us_locals1"]], "aliases": ["KEZT-CD.us_locals1", "KUVS-DT.us_locals1"]},
    "KVAW.us": {"display": "KVAW-DT", "sources": [["US_LOCALS1", "KVAW-DT.us_locals1"]], "aliases": ["KVAW-DT.us_locals1"]},
    "KVBI.us": {"display": "KVBI-CD", "sources": [["US_LOCALS1", "KVBI-CD.us_locals1"]], "aliases": ["KVBI-CD.us_locals1"]},
    "KVCT.us": {"display": "KVCT-LD", "sources": [["US_LOCALS1", "KVCT-LD.us_locals1"], ["US_LOCALS1", "KVCT-DT.us_locals1"]], "aliases": ["KVCT-DT.us_locals1", "KVCT-LD.us_locals1"]},
    "KVCW.2.us": {"display": "KVCW-DT2", "sources": [["US_LOCALS1", "KVCW-DT2.us_locals1"]], "aliases": ["KVCW-DT2.us_locals1"]},
    "KVCW.us": {"display": "KVCW-DT", "sources": [["US_LOCALS1", "KVCW-DT.us_locals1"]], "aliases": ["KVCW-DT.us_locals1"]},
    "KVDA.us": {"display": "KVDA-DT", "sources": [["US_LOCALS1", "KVDA-DT.us_locals1"]], "aliases": ["KVDA-DT.us_locals1"]},
    "KVEA.us": {"display": "KVEA (Telemundo) Los Angeles", "sources": [["US_LOCALS1", "KVEA-DT.us_locals1"]], "aliases": ["KVEA-DT.us_locals1"]},
    "KVEO.2.us": {"display": "KVEO-DT2", "sources": [["US_LOCALS1", "KVEO-DT2.us_locals1"]], "aliases": ["KVEO-DT2.us_locals1"]},
    "KVEO.us": {"display": "KVEO-DT", "sources": [["US_LOCALS1", "KVEO-DT.us_locals1"]], "aliases": ["KVEO-DT.us_locals1"]},
    "KVER.us": {"display": "KVER-CD", "sources": [["US_LOCALS1", "KVER-CD.us_locals1"]], "aliases": ["KVER-CD.us_locals1"]},
    "KVEW.us": {"display": "KVEW-DT", "sources": [["US_LOCALS1", "KVEW-DT.us_locals1"], ["US_LOCALS1", "K20JL-D.us_locals1"], ["US_LOCALS1", "KAPP-DT.us_locals1"]], "aliases": ["K20JL-D.us_locals1", "KAPP-DT.us_locals1", "KVEW-DT.us_locals1"]},
    "KVHF.us": {"display": "KVHF-LD", "sources": [["US_LOCALS1", "KVHF-LD.us_locals1"]], "aliases": ["KVHF-LD.us_locals1"]},
    "KVHP.2.us": {"display": "KVHP-DT2", "sources": [["US_LOCALS1", "KVHP-DT2.us_locals1"]], "aliases": ["KVHP-DT2.us_locals1"]},
    "KVHP.us": {"display": "KVHP-DT", "sources": [["US_LOCALS1", "KVHP-DT.us_locals1"]], "aliases": ["KVHP-DT.us_locals1"]},
    "KVIE.us": {"display": "KVIE-DT", "sources": [["US_LOCALS1", "KVIE-DT.us_locals1"]], "aliases": ["KVIE-DT.us_locals1"]},
    "KVIH.us": {"display": "KVIH-DT", "sources": [["US_LOCALS1", "KVIH-DT.us_locals1"], ["US_LOCALS1", "KVII-DT.us_locals1"]], "aliases": ["KVIH-DT.us_locals1", "KVII-DT.us_locals1"]},
    "KVII.2.us": {"display": "KVII-DT2", "sources": [["US_LOCALS1", "KVII-DT2.us_locals1"]], "aliases": ["KVII-DT2.us_locals1"]},
    "KVIQ.us": {"display": "KVIQ-LD", "sources": [["US_LOCALS1", "KVIQ-LD.us_locals1"]], "aliases": ["KVIQ-LD.us_locals1"]},
    "KVLY.us": {"display": "KVLY-DT", "sources": [["US_LOCALS1", "KVLY-DT.us_locals1"], ["US_LOCALS1", "K38OC-D.us_locals1"], ["US_LOCALS1", "K16KE-D.us_locals1"]], "aliases": ["K16KE-D.us_locals1", "K38OC-D.us_locals1", "KVLY-DT.us_locals1"]},
    "KVOA.us": {"display": "KVOA-DT", "sources": [["US_LOCALS1", "KVOA-DT.us_locals1"], ["US_LOCALS1", "K04QP-D.us_locals1"]], "aliases": ["K04QP-D.us_locals1", "KVOA-DT.us_locals1"]},
    "KVOS.us": {"display": "KVOS-DT", "sources": [["US_LOCALS1", "KVOS-DT.us_locals1"]], "aliases": ["KVOS-DT.us_locals1"]},
    "KVPT.us": {"display": "KVPT-DT", "sources": [["US_LOCALS1", "KVPT-DT.us_locals1"], ["US_LOCALS1", "K18HD-D.us_locals1"]], "aliases": ["K18HD-D.us_locals1", "KVPT-DT.us_locals1"]},
    "KVQT.us": {"display": "KVQT-LD", "sources": [["US_LOCALS1", "KVQT-LD.us_locals1"]], "aliases": ["KVQT-LD.us_locals1"]},
    "KVSD.us": {"display": "KVSD-LD", "sources": [["US_LOCALS1", "KVSD-LD.us_locals1"]], "aliases": ["KVSD-LD.us_locals1"]},
    "KVSN.us": {"display": "KVSN-DT", "sources": [["US_LOCALS1", "KVSN-DT.us_locals1"]], "aliases": ["KVSN-DT.us_locals1"]},
    "KVTH.us": {"display": "KVTH-DT", "sources": [["US_LOCALS1", "KVTH-DT.us_locals1"], ["US_LOCALS1", "KVTN-DT.us_locals1"], ["US_LOCALS1", "KVTJ-DT.us_locals1"]], "aliases": ["KVTH-DT.us_locals1", "KVTJ-DT.us_locals1", "KVTN-DT.us_locals1"]},
    "KVUE.us": {"display": "KVUE-DT", "sources": [["US_LOCALS1", "KVUE-DT.us_locals1"]], "aliases": ["KVUE-DT.us_locals1"]},
    "KWBA.us": {"display": "KWBA-DT", "sources": [["US_LOCALS1", "KWBA-DT.us_locals1"]], "aliases": ["KWBA-DT.us_locals1"]},
    "KWBJ.us": {"display": "KWBJ-CD", "sources": [["US_LOCALS1", "KWBJ-CD.us_locals1"]], "aliases": ["KWBJ-CD.us_locals1"]},
    "KWCC.us": {"display": "KWCC-LD", "sources": [["US_LOCALS1", "KWCC-LD.us_locals1"]], "aliases": ["KWCC-LD.us_locals1"]},
    "KWCH.us": {"display": "KWCH-DT", "sources": [["US_LOCALS1", "KWCH-DT.us_locals1"], ["US_LOCALS1", "KBSL-DT.us_locals1"], ["US_LOCALS1", "KBSD-DT.us_locals1"], ["US_LOCALS1", "KBSH-DT.us_locals1"]], "aliases": ["KBSD-DT.us_locals1", "KBSH-DT.us_locals1", "KBSL-DT.us_locals1", "KWCH-DT.us_locals1"]},
    "KWES.us": {"display": "KWES-DT", "sources": [["US_LOCALS1", "KWES-DT.us_locals1"]], "aliases": ["KWES-DT.us_locals1"]},
    "KWEX.us": {"display": "KWEX-DT", "sources": [["US_LOCALS1", "KWEX-DT.us_locals1"]], "aliases": ["KWEX-DT.us_locals1"]},
    "KWHB.us": {"display": "KWHB-DT", "sources": [["US_LOCALS1", "KWHB-DT.us_locals1"]], "aliases": ["KWHB-DT.us_locals1"]},
    "KWHD.us": {"display": "KWHD-DT", "sources": [["US_LOCALS1", "KWHD-DT.us_locals1"]], "aliases": ["KWHD-DT.us_locals1"]},
    "KWHM.us": {"display": "KWHM-DT", "sources": [["US_LOCALS1", "KWHM-DT.us_locals1"], ["US_LOCALS1", "KWHE-DT.us_locals1"]], "aliases": ["KWHE-DT.us_locals1", "KWHM-DT.us_locals1"]},
    "KWKT.us": {"display": "KWKT-DT", "sources": [["US_LOCALS1", "KWKT-DT.us_locals1"]], "aliases": ["KWKT-DT.us_locals1"]},
    "KWNB.us": {"display": "KWNB-DT", "sources": [["US_LOCALS1", "KWNB-DT.us_locals1"], ["US_LOCALS1", "KHGI-CD.us_locals1"], ["US_LOCALS1", "KHGI-LD.us_locals1"], ["US_LOCALS1", "KHGI-DT.us_locals1"], ["US_LOCALS1", "KWNB-LD.us_locals1"]], "aliases": ["KHGI-CD.us_locals1", "KHGI-DT.us_locals1", "KHGI-LD.us_locals1", "KWNB-DT.us_locals1", "KWNB-LD.us_locals1"]},
    "KWQC.us": {"display": "KWQC-DT", "sources": [["US_LOCALS1", "KWQC-DT.us_locals1"]], "aliases": ["KWQC-DT.us_locals1"]},
    "KWSE.us": {"display": "KWSE-DT", "sources": [["US_LOCALS1", "KWSE-DT.us_locals1"], ["US_LOCALS1", "KMDE-DT.us_locals1"], ["US_LOCALS1", "KGFE-DT.us_locals1"], ["US_LOCALS1", "KSRE-DT.us_locals1"], ["US_LOCALS1", "KDSE-DT.us_locals1"], ["US_LOCALS1", "KCGE-DT.us_locals1"], ["US_LOCALS1", "KJRE-DT.us_locals1"], ["US_LOCALS1", "KFME-DT.us_locals1"]], "aliases": ["KCGE-DT.us_locals1", "KDSE-DT.us_locals1", "KFME-DT.us_locals1", "KGFE-DT.us_locals1", "KJRE-DT.us_locals1", "KMDE-DT.us_locals1", "KSRE-DT.us_locals1", "KWSE-DT.us_locals1"]},
    "KWTX.us": {"display": "KWTX-DT", "sources": [["US_LOCALS1", "KWTX-DT.us_locals1"]], "aliases": ["KWTX-DT.us_locals1"]},
    "KWWE.us": {"display": "KWWE-LD", "sources": [["US_LOCALS1", "KWWE-LD.us_locals1"]], "aliases": ["KWWE-LD.us_locals1"]},
    "KWWL.us": {"display": "KWWL-DT", "sources": [["US_LOCALS1", "KWWL-DT.us_locals1"]], "aliases": ["KWWL-DT.us_locals1"]},
    "KWWT.us": {"display": "KWWT-DT", "sources": [["US_LOCALS1", "KWWT-DT.us_locals1"]], "aliases": ["KWWT-DT.us_locals1"]},
    "KWYT.us": {"display": "KWYT-LD", "sources": [["US_LOCALS1", "KWYT-LD.us_locals1"], ["US_LOCALS1", "KOFY-DT.us_locals1"], ["US_LOCALS1", "KWCZ-LD.us_locals1"], ["US_LOCALS1", "K15KC-D.us_locals1"], ["US_LOCALS1", "KGMC-DT.us_locals1"], ["US_LOCALS1", "KWSM-LD.us_locals1"], ["US_LOCALS1", "KCBT-LD.us_locals1"]], "aliases": ["K15KC-D.us_locals1", "KCBT-LD.us_locals1", "KGMC-DT.us_locals1", "KOFY-DT.us_locals1", "KWCZ-LD.us_locals1", "KWSM-LD.us_locals1", "KWYT-LD.us_locals1"]},
    "KXAN.us": {"display": "KXAN-DT", "sources": [["US_LOCALS1", "KXAN-DT.us_locals1"]], "aliases": ["KXAN-DT.us_locals1"]},
    "KXAP.us": {"display": "KXAP-LD", "sources": [["US_LOCALS1", "KXAP-LD.us_locals1"]], "aliases": ["KXAP-LD.us_locals1"]},
    "KXAS.us": {"display": "KXAS (NBC) Dallas-Fort Worth", "sources": [["US_LOCALS1", "KXAS-DT.us_locals1"]], "aliases": ["KXAS-DT.us_locals1"]},
    "KXDF.us": {"display": "KXDF-CD", "sources": [["US_LOCALS1", "KXDF-CD.us_locals1"]], "aliases": ["KXDF-CD.us_locals1"]},
    "KXHG.us": {"display": "KXHG-LD", "sources": [["US_LOCALS1", "KXHG-LD.us_locals1"], ["US_LOCALS1", "KYPK-LD.us_locals1"]], "aliases": ["KXHG-LD.us_locals1", "KYPK-LD.us_locals1"]},
    "KXII.3.us": {"display": "KXII-DT3", "sources": [["US_LOCALS1", "KXII-DT3.us_locals1"]], "aliases": ["KXII-DT3.us_locals1"]},
    "KXIP.us": {"display": "KXIP-LD", "sources": [["US_LOCALS1", "KXIP-LD.us_locals1"], ["US_LOCALS1", "KXII-DT.us_locals1"]], "aliases": ["KXII-DT.us_locals1", "KXIP-LD.us_locals1"]},
    "KXKW.us": {"display": "KXKW-LD", "sources": [["US_LOCALS1", "KXKW-LD.us_locals1"]], "aliases": ["KXKW-LD.us_locals1"]},
    "KXLA.us": {"display": "KXLA-DT", "sources": [["US_LOCALS1", "KXLA-DT.us_locals1"]], "aliases": ["KXLA-DT.us_locals1"]},
    "KXLH.us": {"display": "KXLH-LD", "sources": [["US_LOCALS1", "KXLH-LD.us_locals1"]], "aliases": ["KXLH-LD.us_locals1"]},
    "KXLK.us": {"display": "KXLK-CD", "sources": [["US_LOCALS1", "KXLK-CD.us_locals1"], ["US_LOCALS1", "KAKW-DT.us_locals1"]], "aliases": ["KAKW-DT.us_locals1", "KXLK-CD.us_locals1"]},
    "KXLN.us": {"display": "KXLN (Univision) Houston", "sources": [["US_LOCALS1", "KXLN-DT.us_locals1"]], "aliases": ["KXLN-DT.us_locals1"]},
    "KXLT.us": {"display": "KXLT-DT", "sources": [["US_LOCALS1", "KXLT-DT.us_locals1"]], "aliases": ["KXLT-DT.us_locals1"]},
    "KXMA.us": {"display": "KXMA-DT", "sources": [["US_LOCALS1", "KXMA-DT.us_locals1"], ["US_LOCALS1", "KXMD-DT.us_locals1"], ["US_LOCALS1", "KXMC-DT.us_locals1"], ["US_LOCALS1", "KXMB-DT.us_locals1"]], "aliases": ["KXMA-DT.us_locals1", "KXMB-DT.us_locals1", "KXMC-DT.us_locals1", "KXMD-DT.us_locals1"]},
    "KXND.us": {"display": "KXND-LD", "sources": [["US_LOCALS1", "KXND-LD.us_locals1"], ["US_LOCALS1", "KNDX-LD.us_locals1"], ["US_LOCALS1", "KFYR-DT2.us_locals1"]], "aliases": ["KFYR-DT2.us_locals1", "KNDX-LD.us_locals1", "KXND-LD.us_locals1"]},
    "KXNE.us": {"display": "KXNE-DT", "sources": [["US_LOCALS1", "KXNE-DT.us_locals1"], ["US_LOCALS1", "KPNE-DT.us_locals1"], ["US_LOCALS1", "KLNE-DT.us_locals1"], ["US_LOCALS1", "KMNE-DT.us_locals1"], ["US_LOCALS1", "KYNE-DT.us_locals1"], ["US_LOCALS1", "KRNE-DT.us_locals1"], ["US_LOCALS1", "KTNE-DT.us_locals1"], ["US_LOCALS1", "K25OG-D.us_locals1"], ["US_LOCALS1", "KHNE-DT.us_locals1"], ["US_LOCALS1", "K33AC-D.us_locals1"], ["US_LOCALS1", "KUON-DT.us_locals1"]], "aliases": ["K25OG-D.us_locals1", "K33AC-D.us_locals1", "KHNE-DT.us_locals1", "KLNE-DT.us_locals1", "KMNE-DT.us_locals1", "KPNE-DT.us_locals1", "KRNE-DT.us_locals1", "KTNE-DT.us_locals1", "KUON-DT.us_locals1", "KXNE-DT.us_locals1", "KYNE-DT.us_locals1"]},
    "KXNV.us": {"display": "KXNV-LD", "sources": [["US_LOCALS1", "KXNV-LD.us_locals1"]], "aliases": ["KXNV-LD.us_locals1"]},
    "KXNW.us": {"display": "KXNW-DT", "sources": [["US_LOCALS1", "KXNW-DT.us_locals1"]], "aliases": ["KXNW-DT.us_locals1"]},
    "KXOF.us": {"display": "KXOF-CD", "sources": [["US_LOCALS1", "KXOF-CD.us_locals1"]], "aliases": ["KXOF-CD.us_locals1"]},
    "KXPI.2.us": {"display": "KXPI-LD2", "sources": [["US_LOCALS1", "KXPI-LD2.us_locals1"]], "aliases": ["KXPI-LD2.us_locals1"]},
    "KXRM.us": {"display": "KXRM-DT", "sources": [["US_LOCALS1", "KXRM-DT.us_locals1"], ["US_LOCALS1", "K18JX-D.us_locals1"]], "aliases": ["K18JX-D.us_locals1", "KXRM-DT.us_locals1"]},
    "KXTQ.us": {"display": "KXTQ-CD", "sources": [["US_LOCALS1", "KXTQ-CD.us_locals1"]], "aliases": ["KXTQ-CD.us_locals1"]},
    "KXTS.us": {"display": "KXTS-LD", "sources": [["US_LOCALS1", "KXTS-LD.us_locals1"]], "aliases": ["KXTS-LD.us_locals1"]},
    "KXTU.us": {"display": "KXTU-LD", "sources": [["US_LOCALS1", "KXTU-LD.us_locals1"]], "aliases": ["KXTU-LD.us_locals1"]},
    "KXTV.us": {"display": "KXTV-DT", "sources": [["US_LOCALS1", "KXTV-DT.us_locals1"]], "aliases": ["KXTV-DT.us_locals1"]},
    "KXTX.us": {"display": "KXTX (Telemundo) Dallas-Fort Worth", "sources": [["US_LOCALS1", "KXTX-DT.us_locals1"]], "aliases": ["KXTX-DT.us_locals1"]},
    "KXXV.us": {"display": "KXXV-DT", "sources": [["US_LOCALS1", "KXXV-DT.us_locals1"]], "aliases": ["KXXV-DT.us_locals1"]},
    "KYCW.us": {"display": "KYCW-LD", "sources": [["US_LOCALS1", "KYCW-LD.us_locals1"]], "aliases": ["KYCW-LD.us_locals1"]},
    "KYLE.us": {"display": "KYLE-DT", "sources": [["US_LOCALS1", "KYLE-DT.us_locals1"]], "aliases": ["KYLE-DT.us_locals1"]},
    "KYLX.us": {"display": "KYLX-LD", "sources": [["US_LOCALS1", "KYLX-LD.us_locals1"]], "aliases": ["KYLX-LD.us_locals1"]},
    "KYMA.us": {"display": "KYMA-DT", "sources": [["US_LOCALS1", "KYMA-DT.us_locals1"]], "aliases": ["KYMA-DT.us_locals1"]},
    "KYNM.us": {"display": "KYNM-CD", "sources": [["US_LOCALS1", "KYNM-CD.us_locals1"]], "aliases": ["KYNM-CD.us_locals1"]},
    "KYOU.2.us": {"display": "KYOU-DT2", "sources": [["US_LOCALS1", "KYOU-DT2.us_locals1"]], "aliases": ["KYOU-DT2.us_locals1"]},
    "KYOU.4.us": {"display": "KYOU-DT4", "sources": [["US_LOCALS1", "KYOU-DT4.us_locals1"]], "aliases": ["KYOU-DT4.us_locals1"]},
    "KYTV.us": {"display": "KYTV-DT", "sources": [["US_LOCALS1", "KYTV-DT.us_locals1"]], "aliases": ["KYTV-DT.us_locals1"]},
    "KYTX.us": {"display": "KYTX-DT", "sources": [["US_LOCALS1", "KYTX-DT.us_locals1"]], "aliases": ["KYTX-DT.us_locals1"]},
    "KYUU.us": {"display": "KYUU-LD", "sources": [["US_LOCALS1", "KYUU-LD.us_locals1"]], "aliases": ["KYUU-LD.us_locals1"]},
    "KYW.us": {"display": "KYW (CBS) Philadelphia", "sources": [["US_LOCALS1", "KYW-DT.us_locals1"]], "aliases": ["KYW-DT.us_locals1"]},
    "KZDN.us": {"display": "KZDN-LD", "sources": [["US_LOCALS1", "KZDN-LD.us_locals1"]], "aliases": ["KZDN-LD.us_locals1"]},
    "KZHD.us": {"display": "KZHD-LD", "sources": [["US_LOCALS1", "KZHD-LD.us_locals1"]], "aliases": ["KZHD-LD.us_locals1"]},
    "KZHO.us": {"display": "KZHO-LD", "sources": [["US_LOCALS1", "KZHO-LD.us_locals1"]], "aliases": ["KZHO-LD.us_locals1"]},
    "KZJL.us": {"display": "KZJL-DT", "sources": [["US_LOCALS1", "KZJL-DT.us_locals1"]], "aliases": ["KZJL-DT.us_locals1"]},
    "KZSD.us": {"display": "KZSD-LD", "sources": [["US_LOCALS1", "KZSD-LD.us_locals1"], ["US_LOCALS1", "KGTV-DT.us_locals1"]], "aliases": ["KGTV-DT.us_locals1", "KZSD-LD.us_locals1"]},
    "KZTV.us": {"display": "KZTV-DT", "sources": [["US_LOCALS1", "KZTV-DT.us_locals1"]], "aliases": ["KZTV-DT.us_locals1"]},
    "KZUP.us": {"display": "KZUP-CD", "sources": [["US_LOCALS1", "KZUP-CD.us_locals1"]], "aliases": ["KZUP-CD.us_locals1"]},
    "KZVU.us": {"display": "KZVU-LD", "sources": [["US_LOCALS1", "KZVU-LD.us_locals1"], ["US_LOCALS1", "KRVU-LD.us_locals1"]], "aliases": ["KRVU-LD.us_locals1", "KZVU-LD.us_locals1"]},
    "Kapatid.us": {"display": "Kapatid", "sources": [["US2", "Kapatid.us2"]], "aliases": ["Kapatid.us2"]},
    "Kartoon.Channel.us": {"display": "Kartoon Channel", "sources": [["US2", "Kartoon.Channel.us2"]], "aliases": ["Kartoon.Channel.us2"]},
    "LMN.us": {"display": "LMN (Lifetime Movies)", "sources": [["US2", "LMN.HD.us2"]], "aliases": ["LMN.HD.us2"]},
    "LOCALISH.EASTERN.us": {"display": "LOCALISH EASTERN", "sources": [["US2", "LOCALISH.EASTERN.us2"]], "aliases": ["LOCALISH.EASTERN.us2"]},
    "Laff.us": {"display": "Laff", "sources": [["US2", "Laff.us2"], ["US_LOCALS1", "K18NE-D.us_locals1"], ["US_LOCALS1", "WADA-LD.us_locals1"]], "aliases": ["K18NE-D.us_locals1", "Laff.us2", "WADA-LD.us_locals1"]},
    "Law.and.Crime.us": {"display": "Law & Crime", "sources": [["US2", "Law.and.Crime.us2"], ["US_LOCALS1", "KFLU-LD.us_locals1"]], "aliases": ["KFLU-LD.us_locals1", "Law.and.Crime.us2"]},
    "LifeS.us": {"display": "LifeS", "sources": [["US2", "LifeS.us2"]], "aliases": ["LifeS.us2"]},
    "Lifetime.Real.Women.us": {"display": "Lifetime Real Women", "sources": [["US2", "Lifetime.Real.Women.us2"]], "aliases": ["Lifetime.Real.Women.us2"]},
    "Lifetime.us": {"display": "Lifetime", "sources": [["US2", "DIRECTV.Lifetime.us2"], ["US2", "Lifetime.HD.us2"]], "aliases": ["DIRECTV.Lifetime.us2", "Lifetime.HD.us2"]},
    "Little.Saigon.Radio.Channel.us": {"display": "Little Saigon Radio Channel", "sources": [["US2", "Little.Saigon.Radio.Channel.us2"]], "aliases": ["Little.Saigon.Radio.Channel.us2"]},
    "Living.Faith.Network.us": {"display": "Living Faith Network", "sources": [["US2", "Living.Faith.Network.HD.us2"]], "aliases": ["Living.Faith.Network.HD.us2"]},
    "Local.Now.us": {"display": "Local Now", "sources": [["US2", "Local.Now.us2"]], "aliases": ["Local.Now.us2"]},
    "Logo.us": {"display": "Logo", "sources": [["US2", "Logo.us2"]], "aliases": ["Logo.us2"]},
    "LooLoo.Kids.TV.us": {"display": "LooLoo Kids TV", "sources": [["US2", "LooLoo.Kids.TV.us2"]], "aliases": ["LooLoo.Kids.TV.us2"]},
    "Love.Kills.us": {"display": "Love Kills", "sources": [["US2", "Love.Kills.us2"]], "aliases": ["Love.Kills.us2"]},
    "MASN.us": {"display": "MASN (Mid-Atlantic Sports Network)", "sources": [["US2", "MASN.-.Mid.Atlantic.Sports.Network.us2"]], "aliases": ["MASN.-.Mid.Atlantic.Sports.Network.us2"]},
    "MBC.America.us": {"display": "MBC America", "sources": [["US2", "MBC.America.us2"]], "aliases": ["MBC.America.us2"]},
    "MBN.Plus.us": {"display": "MBN Plus", "sources": [["US2", "MBN.Plus.us2"]], "aliases": ["MBN.Plus.us2"]},
    "MGM.Plus.Drive.In.us": {"display": "MGM+ Drive-In", "sources": [["US2", "MGM+.Drive-In.us2"]], "aliases": ["MGM+.Drive-In.us2"]},
    "MGM.Plus.Hits.us": {"display": "MGM+ Hits", "sources": [["US2", "MGM+.Hits.HD.us2"]], "aliases": ["MGM+.Hits.HD.us2"]},
    "MGM.Plus.Marquee.us": {"display": "MGM+ Marquee", "sources": [["US2", "MGM+.Marquee.HD.us2"]], "aliases": ["MGM+.Marquee.HD.us2"]},
    "MGM.Plus.us": {"display": "MGM+", "sources": [["US2", "MGM+.HD.us2"]], "aliases": ["MGM+.HD.us2"]},
    "MGM.Presents.Westerns.us": {"display": "MGM Presents: Westerns", "sources": [["US2", "MGM.Presents:.Westerns.us2"], ["PLEX1", "plex.tv.MGM.Presents:.Westerns.plex"]], "aliases": ["MGM.Presents:.Westerns.us2", "plex.tv.MGM.Presents:.Westerns.plex"]},
    "MLB.Arizona.Diamondbacks.us": {"display": "MLB - Arizona Diamondbacks", "sources": [["US_SPORTS1", "MLB-ArizonaDiamondbacks.us"]], "aliases": ["MLB-ArizonaDiamondbacks.us"]},
    "MLB.Athletics.us": {"display": "MLB - Athletics", "sources": [["US_SPORTS1", "MLB-Athletics.us"]], "aliases": ["MLB-Athletics.us"]},
    "MLB.Atlanta.Braves.us": {"display": "MLB - Atlanta Braves", "sources": [["US_SPORTS1", "MLB-AtlantaBraves.us"]], "aliases": ["MLB-AtlantaBraves.us"]},
    "MLB.Baltimore.Orioles.us": {"display": "MLB - Baltimore Orioles", "sources": [["US_SPORTS1", "MLB-BaltimoreOrioles.us"]], "aliases": ["MLB-BaltimoreOrioles.us"]},
    "MLB.Boston.Red.Sox.us": {"display": "MLB - Boston Red Sox", "sources": [["US_SPORTS1", "MLB-BostonRedSox.us"]], "aliases": ["MLB-BostonRedSox.us"]},
    "MLB.Chicago.Cubs.us": {"display": "MLB - Chicago Cubs", "sources": [["US_SPORTS1", "MLB-ChicagoCubs.us"]], "aliases": ["MLB-ChicagoCubs.us"]},
    "MLB.Chicago.White.Sox.us": {"display": "MLB - Chicago White Sox", "sources": [["US_SPORTS1", "MLB-ChicagoWhiteSox.us"]], "aliases": ["MLB-ChicagoWhiteSox.us"]},
    "MLB.Cincinnati.Reds.us": {"display": "MLB - Cincinnati Reds", "sources": [["US_SPORTS1", "MLB-CincinnatiReds.us"]], "aliases": ["MLB-CincinnatiReds.us"]},
    "MLB.Cleveland.Guardians.us": {"display": "MLB - Cleveland Guardians", "sources": [["US_SPORTS1", "MLB-ClevelandGuardians.us"]], "aliases": ["MLB-ClevelandGuardians.us"]},
    "MLB.Colorado.Rockies.us": {"display": "MLB - Colorado Rockies", "sources": [["US_SPORTS1", "MLB-ColoradoRockies.us"]], "aliases": ["MLB-ColoradoRockies.us"]},
    "MLB.Detroit.Tigers.us": {"display": "MLB - Detroit Tigers", "sources": [["US_SPORTS1", "MLB-DetroitTigers.us"]], "aliases": ["MLB-DetroitTigers.us"]},
    "MLB.Extra.Innings.us": {"display": "MLB Extra Innings", "sources": [["US2", "DirecTV.-.MLB.Extra.Innings.-.MLBEI.us2"]], "aliases": ["DirecTV.-.MLB.Extra.Innings.-.MLBEI.us2"]},
    "MLB.Houston.Astros.us": {"display": "MLB - Houston Astros", "sources": [["US_SPORTS1", "MLB-HoustonAstros.us"]], "aliases": ["MLB-HoustonAstros.us"]},
    "MLB.Kansas.City.Royals.us": {"display": "MLB - Kansas City Royals", "sources": [["US_SPORTS1", "MLB-KansasCityRoyals.us"]], "aliases": ["MLB-KansasCityRoyals.us"]},
    "MLB.Los.Angeles.Angels.us": {"display": "MLB - Los Angeles Angels", "sources": [["US_SPORTS1", "MLB-LosAngelesAngels.us"]], "aliases": ["MLB-LosAngelesAngels.us"]},
    "MLB.Los.Angeles.Dodgers.us": {"display": "MLB - Los Angeles Dodgers", "sources": [["US_SPORTS1", "MLB-LosAngelesDodgers.us"]], "aliases": ["MLB-LosAngelesDodgers.us"]},
    "MLB.Miami.Marlins.us": {"display": "MLB - Miami Marlins", "sources": [["US_SPORTS1", "MLB-MiamiMarlins.us"]], "aliases": ["MLB-MiamiMarlins.us"]},
    "MLB.Milwaukee.Brewers.us": {"display": "MLB - Milwaukee Brewers", "sources": [["US_SPORTS1", "MLB-MilwaukeeBrewers.us"]], "aliases": ["MLB-MilwaukeeBrewers.us"]},
    "MLB.Minnesota.Twins.us": {"display": "MLB - Minnesota Twins", "sources": [["US_SPORTS1", "MLB-MinnesotaTwins.us"]], "aliases": ["MLB-MinnesotaTwins.us"]},
    "MLB.Network.Alternate.us": {"display": "MLB Network Alternate", "sources": [["US2", "MLB.Network.HD.Alternate.us2"]], "aliases": ["MLB.Network.HD.Alternate.us2"]},
    "MLB.Network.Strike.Zone.us": {"display": "MLB Network Strike Zone", "sources": [["US2", "MLB.Network.Strike.Zone.HD.us2"]], "aliases": ["MLB.Network.Strike.Zone.HD.us2"]},
    "MLB.Network.us": {"display": "MLB Network", "sources": [["US2", "MLB.Network.HD.us2"]], "aliases": ["MLB.Network.HD.us2"]},
    "MLB.New.York.Mets.us": {"display": "MLB - New York Mets", "sources": [["US_SPORTS1", "MLB-NewYorkMets.us"]], "aliases": ["MLB-NewYorkMets.us"]},
    "MLB.New.York.Yankees.us": {"display": "MLB - New York Yankees", "sources": [["US_SPORTS1", "MLB-NewYorkYankees.us"]], "aliases": ["MLB-NewYorkYankees.us"]},
    "MLB.Philadelphia.Phillies.us": {"display": "MLB - Philadelphia Phillies", "sources": [["US_SPORTS1", "MLB-PhiladelphiaPhillies.us"]], "aliases": ["MLB-PhiladelphiaPhillies.us"]},
    "MLB.Pittsburgh.Pirates.us": {"display": "MLB - Pittsburgh Pirates", "sources": [["US_SPORTS1", "MLB-PittsburghPirates.us"]], "aliases": ["MLB-PittsburghPirates.us"]},
    "MLB.San.Diego.Padres.us": {"display": "MLB - San Diego Padres", "sources": [["US_SPORTS1", "MLB-SanDiegoPadres.us"]], "aliases": ["MLB-SanDiegoPadres.us"]},
    "MLB.San.Francisco.Giants.us": {"display": "MLB - San Francisco Giants", "sources": [["US_SPORTS1", "MLB-SanFranciscoGiants.us"]], "aliases": ["MLB-SanFranciscoGiants.us"]},
    "MLB.Seattle.Mariners.us": {"display": "MLB - Seattle Mariners", "sources": [["US_SPORTS1", "MLB-SeattleMariners.us"]], "aliases": ["MLB-SeattleMariners.us"]},
    "MLB.St.Louis.Cardinals.us": {"display": "MLB - St. Louis Cardinals", "sources": [["US_SPORTS1", "MLB-St.LouisCardinals.us"]], "aliases": ["MLB-St.LouisCardinals.us"]},
    "MLB.Tampa.Bay.Rays.us": {"display": "MLB - Tampa Bay Rays", "sources": [["US_SPORTS1", "MLB-TampaBayRays.us"]], "aliases": ["MLB-TampaBayRays.us"]},
    "MLB.Texas.Rangers.us": {"display": "MLB - Texas Rangers", "sources": [["US_SPORTS1", "MLB-TexasRangers.us"]], "aliases": ["MLB-TexasRangers.us"]},
    "MLB.Toronto.Blue.Jays.us": {"display": "MLB - Toronto Blue Jays", "sources": [["US_SPORTS1", "MLB-TorontoBlueJays.us"]], "aliases": ["MLB-TorontoBlueJays.us"]},
    "MLB.Washington.Nationals.us": {"display": "MLB - Washington Nationals", "sources": [["US_SPORTS1", "MLB-WashingtonNationals.us"]], "aliases": ["MLB-WashingtonNationals.us"]},
    "MLS.Atlanta.United.FC.us": {"display": "MLS - Atlanta United FC", "sources": [["US_SPORTS1", "MLS-AtlantaUnitedFC.us"]], "aliases": ["MLS-AtlantaUnitedFC.us"]},
    "MLS.Austin.FC.us": {"display": "MLS - Austin FC", "sources": [["US_SPORTS1", "MLS-AustinFC.us"]], "aliases": ["MLS-AustinFC.us"]},
    "MLS.CF.Montr.al.us": {"display": "MLS - CF Montréal", "sources": [["US_SPORTS1", "MLS-CFMontréal.us"]], "aliases": ["MLS-CFMontréal.us"]},
    "MLS.Charlotte.FC.us": {"display": "MLS - Charlotte FC", "sources": [["US_SPORTS1", "MLS-CharlotteFC.us"]], "aliases": ["MLS-CharlotteFC.us"]},
    "MLS.Chicago.Fire.FC.us": {"display": "MLS - Chicago Fire FC", "sources": [["US_SPORTS1", "MLS-ChicagoFireFC.us"]], "aliases": ["MLS-ChicagoFireFC.us"]},
    "MLS.Colorado.Rapids.us": {"display": "MLS - Colorado Rapids", "sources": [["US_SPORTS1", "MLS-ColoradoRapids.us"]], "aliases": ["MLS-ColoradoRapids.us"]},
    "MLS.Columbus.Crew.us": {"display": "MLS - Columbus Crew", "sources": [["US_SPORTS1", "MLS-ColumbusCrew.us"]], "aliases": ["MLS-ColumbusCrew.us"]},
    "MLS.D.C.United.us": {"display": "MLS - D.C. United", "sources": [["US_SPORTS1", "MLS-D.C.United.us"]], "aliases": ["MLS-D.C.United.us"]},
    "MLS.Direct.Kick.Direct.TV.MLSSO.us": {"display": "MLS Direct Kick - Direct TV - MLSSO", "sources": [["US2", "MLS.Direct.Kick.-.Direct.TV.-.MLSSO.us2"]], "aliases": ["MLS.Direct.Kick.-.Direct.TV.-.MLSSO.us2"]},
    "MLS.FC.Cincinnati.us": {"display": "MLS - FC Cincinnati", "sources": [["US_SPORTS1", "MLS-FCCincinnati.us"]], "aliases": ["MLS-FCCincinnati.us"]},
    "MLS.FC.Dallas.us": {"display": "MLS - FC Dallas", "sources": [["US_SPORTS1", "MLS-FCDallas.us"]], "aliases": ["MLS-FCDallas.us"]},
    "MLS.Houston.Dynamo.FC.us": {"display": "MLS - Houston Dynamo FC", "sources": [["US_SPORTS1", "MLS-HoustonDynamoFC.us"]], "aliases": ["MLS-HoustonDynamoFC.us"]},
    "MLS.Inter.Miami.CF.us": {"display": "MLS - Inter Miami CF", "sources": [["US_SPORTS1", "MLS-InterMiamiCF.us"]], "aliases": ["MLS-InterMiamiCF.us"]},
    "MLS.LA.Galaxy.us": {"display": "MLS - LA Galaxy", "sources": [["US_SPORTS1", "MLS-LAGalaxy.us"]], "aliases": ["MLS-LAGalaxy.us"]},
    "MLS.LAFC.us": {"display": "MLS - LAFC", "sources": [["US_SPORTS1", "MLS-LAFC.us"]], "aliases": ["MLS-LAFC.us"]},
    "MLS.Minnesota.United.FC.us": {"display": "MLS - Minnesota United FC", "sources": [["US_SPORTS1", "MLS-MinnesotaUnitedFC.us"]], "aliases": ["MLS-MinnesotaUnitedFC.us"]},
    "MLS.Nashville.SC.us": {"display": "MLS - Nashville SC", "sources": [["US_SPORTS1", "MLS-NashvilleSC.us"]], "aliases": ["MLS-NashvilleSC.us"]},
    "MLS.New.England.Revolution.us": {"display": "MLS - New England Revolution", "sources": [["US_SPORTS1", "MLS-NewEnglandRevolution.us"]], "aliases": ["MLS-NewEnglandRevolution.us"]},
    "MLS.New.York.City.FC.us": {"display": "MLS - New York City FC", "sources": [["US_SPORTS1", "MLS-NewYorkCityFC.us"]], "aliases": ["MLS-NewYorkCityFC.us"]},
    "MLS.Orlando.City.SC.us": {"display": "MLS - Orlando City SC", "sources": [["US_SPORTS1", "MLS-OrlandoCitySC.us"]], "aliases": ["MLS-OrlandoCitySC.us"]},
    "MLS.Philadelphia.Union.us": {"display": "MLS - Philadelphia Union", "sources": [["US_SPORTS1", "MLS-PhiladelphiaUnion.us"]], "aliases": ["MLS-PhiladelphiaUnion.us"]},
    "MLS.Portland.Timbers.us": {"display": "MLS - Portland Timbers", "sources": [["US_SPORTS1", "MLS-PortlandTimbers.us"]], "aliases": ["MLS-PortlandTimbers.us"]},
    "MLS.Real.Salt.Lake.us": {"display": "MLS - Real Salt Lake", "sources": [["US_SPORTS1", "MLS-RealSaltLake.us"]], "aliases": ["MLS-RealSaltLake.us"]},
    "MLS.Red.Bull.New.York.us": {"display": "MLS - Red Bull New York", "sources": [["US_SPORTS1", "MLS-RedBullNewYork.us"]], "aliases": ["MLS-RedBullNewYork.us"]},
    "MLS.San.Diego.FC.us": {"display": "MLS - San Diego FC", "sources": [["US_SPORTS1", "MLS-SanDiegoFC.us"]], "aliases": ["MLS-SanDiegoFC.us"]},
    "MLS.San.Jose.Earthquakes.us": {"display": "MLS - San Jose Earthquakes", "sources": [["US_SPORTS1", "MLS-SanJoseEarthquakes.us"]], "aliases": ["MLS-SanJoseEarthquakes.us"]},
    "MLS.Seattle.Sounders.FC.us": {"display": "MLS - Seattle Sounders FC", "sources": [["US_SPORTS1", "MLS-SeattleSoundersFC.us"]], "aliases": ["MLS-SeattleSoundersFC.us"]},
    "MLS.Sporting.Kansas.City.us": {"display": "MLS - Sporting Kansas City", "sources": [["US_SPORTS1", "MLS-SportingKansasCity.us"]], "aliases": ["MLS-SportingKansasCity.us"]},
    "MLS.St.Louis.CITYSC.us": {"display": "MLS - St. Louis CITY SC", "sources": [["US_SPORTS1", "MLS-St.LouisCITYSC.us"]], "aliases": ["MLS-St.LouisCITYSC.us"]},
    "MLS.Toronto.FC.us": {"display": "MLS - Toronto FC", "sources": [["US_SPORTS1", "MLS-TorontoFC.us"]], "aliases": ["MLS-TorontoFC.us"]},
    "MLS.Vancouver.Whitecaps.us": {"display": "MLS - Vancouver Whitecaps", "sources": [["US_SPORTS1", "MLS-VancouverWhitecaps.us"]], "aliases": ["MLS-VancouverWhitecaps.us"]},
    "MMA.UFC.us": {"display": "UFC - Ultimate Fighting Championship", "sources": [["US_SPORTS1", "MMA-UFC.us"]], "aliases": ["MMA-UFC.us"]},
    "MS.NOW.us": {"display": "MS NOW", "sources": [["US2", "MS.NOW.HD.us2"], ["US2", "MSNBC.HD.us2"], ["AUDACY1", "MS.NOW.us"]], "aliases": ["MS.NOW.HD.us2", "MSNBC.HD.us2"]},
    "MSG.National.us": {"display": "MSG National", "sources": [["US2", "MSG.National.us2"]], "aliases": ["MSG.National.us2"]},
    "MSG.Network.us": {"display": "MSG Network", "sources": [["US2", "MSG.Sportsnet.Zone.1.HD.us2"], ["US2", "MSG.Zone.1.us2"]], "aliases": ["MSG.Sportsnet.Zone.1.HD.us2", "MSG.Zone.1.us2"]},
    "MSG.Plus.us": {"display": "MSG Plus", "sources": [["US2", "MSG.Plus.-.Syracuse.us2"], ["US2", "MSG.Plus.(Zone.2).us2"], ["US2", "MSG.Plus.us2"]], "aliases": ["MSG.Plus.(Zone.2).us2", "MSG.Plus.-.Syracuse.us2", "MSG.Plus.us2"]},
    "MSG.SportsZone.us": {"display": "MSG SportsZone", "sources": [["US2", "MSG.SportsZone.us2"], ["PLEX1", "plex.tv.MSG.SportsZone.plex"]], "aliases": ["MSG.SportsZone.us2", "plex.tv.MSG.SportsZone.plex"]},
    "MSG.Western.New.York.us": {"display": "MSG Western New York", "sources": [["US2", "MSG.Sportsnet.Zone.3.(MSG.WNY).us2"], ["US2", "MSG.Zone.3.HD.us2"]], "aliases": ["MSG.Sportsnet.Zone.3.(MSG.WNY).us2", "MSG.Zone.3.HD.us2"]},
    "MSG2.us": {"display": "MSG2", "sources": [["US2", "MSG.Sportsnet.2.Zone.1.us2"], ["US2", "MSG.Sportsnet.2.HD.us2"], ["US2", "MSG.(Alt..feed).-.MSG2.OVERFLOW.us2"], ["US2", "MSG2.HD.us2"]], "aliases": ["MSG.(Alt..feed).-.MSG2.OVERFLOW.us2", "MSG.Sportsnet.2.HD.us2", "MSG.Sportsnet.2.Zone.1.us2", "MSG2.HD.us2"]},
    "MTV.Classic.us": {"display": "MTV Classic", "sources": [["US2", "MTV.Classic.us2"]], "aliases": ["MTV.Classic.us2"]},
    "MTV.Live.us": {"display": "MTV Live", "sources": [["US2", "MTVLIVE.us2"]], "aliases": ["MTVLIVE.us2"]},
    "MTV.West.us": {"display": "MTV (West)", "sources": [["US2", "MTV.-.Music.Television.HD.(Pacific).us2"]], "aliases": ["MTV.-.Music.Television.HD.(Pacific).us2"]},
    "MTV.us": {"display": "MTV", "sources": [["US2", "MTV.-.Music.Television.HD.us2"]], "aliases": ["MTV.-.Music.Television.HD.us2"]},
    "MTV2.us": {"display": "MTV2", "sources": [["US2", "MTV2:.Music.Television.HD.us2"]], "aliases": ["MTV2:.Music.Television.HD.us2"]},
    "MYX.Channel.us": {"display": "MYX Channel", "sources": [["US2", "MYX.Channel.us2"]], "aliases": ["MYX.Channel.us2"]},
    "MagellanTV.Now.us": {"display": "MagellanTV Now", "sources": [["US2", "MagellanTV.Now.us2"]], "aliases": ["MagellanTV.Now.us2"]},
    "Magnolia.Network.us": {"display": "Magnolia Network", "sources": [["US2", "Magnolia.Network.HD.us2"]], "aliases": ["Magnolia.Network.HD.us2"]},
    "Marquee.Sports.Network.Overflow.us": {"display": "Marquee Sports Network Overflow", "sources": [["US2", "Marquee.Sports.Network.Overflow.us2"]], "aliases": ["Marquee.Sports.Network.Overflow.us2"]},
    "Marquee.Sports.Network.us": {"display": "Marquee Sports Network", "sources": [["US2", "Marquee.Sports.Network.HD.us2"]], "aliases": ["Marquee.Sports.Network.HD.us2"]},
    "MeTV.Toons.us": {"display": "MeTV Toons", "sources": [["US2", "MeTV.Toons.us2"], ["US_LOCALS1", "WMJF-CD.us_locals1"], ["US_LOCALS1", "WOSC-CD.us_locals1"], ["US_LOCALS1", "WWBK-LD.us_locals1"], ["US_LOCALS1", "WSKC-CD.us_locals1"]], "aliases": ["MeTV.Toons.us2", "WMJF-CD.us_locals1", "WOSC-CD.us_locals1", "WSKC-CD.us_locals1", "WWBK-LD.us_locals1"]},
    "MeTV.us": {"display": "MeTV+", "sources": [["US2", "MeTV.Plus.us2"], ["US2", "Me.TV.Network.us2"], ["US_LOCALS1", "WGTA-DT.us_locals1"], ["US_LOCALS1", "WGWG-DT.us_locals1"], ["US_LOCALS1", "WTBL-LD.us_locals1"], ["US_LOCALS1", "KNLC-DT.us_locals1"], ["US_LOCALS1", "K07QC-D.us_locals1"], ["US_LOCALS1", "K27CS-D.us_locals1"], ["US_LOCALS1", "KMLU-DT.us_locals1"], ["US_LOCALS1", "K09PL-D.us_locals1"], ["US_LOCALS1", "WDME-CD.us_locals1"], ["US_LOCALS1", "WMEI-DT.us_locals1"], ["US_LOCALS1", "WHCT-LD.us_locals1"], ["US_LOCALS1", "KXPI-LD.us_locals1"], ["US_LOCALS1", "WMJQ-CD.us_locals1"], ["US_LOCALS1", "KMYA-DT.us_locals1"], ["US_LOCALS1", "K33GF-D.us_locals1"], ["US_LOCALS1", "KIDK-LD.us_locals1"], ["US_LOCALS1", "KLMV-LD.us_locals1"], ["US_LOCALS1", "WJFB-DT.us_locals1"], ["US_LOCALS1", "KIDK-DT.us_locals1"], ["US_LOCALS1", "WBME-CD.us_locals1"], ["US_LOCALS1", "WWME-CD.us_locals1"], ["US_LOCALS1", "KLWB-DT.us_locals1"], ["US_LOCALS1", "KQZY-LD.us_locals1"], ["US_LOCALS1", "KYAZ-DT.us_locals1"], ["US_LOCALS1", "KLBB-LD.us_locals1"], ["US_LOCALS1", "WAPK-CD.us_locals1"], ["US_LOCALS1", "WJLP-DT.us_locals1"], ["US_LOCALS1", "WDPN-DT.us_locals1"], ["US_LOCALS1", "KMYA-LD.us_locals1"]], "aliases": ["MeTV.Plus.us2", "K07QC-D.us_locals1", "K09PL-D.us_locals1", "K27CS-D.us_locals1", "K33GF-D.us_locals1", "KIDK-DT.us_locals1", "KIDK-LD.us_locals1", "KLBB-LD.us_locals1", "KLMV-LD.us_locals1", "KLWB-DT.us_locals1", "KMLU-DT.us_locals1", "KMYA-DT.us_locals1", "KMYA-LD.us_locals1", "KNLC-DT.us_locals1", "KQZY-LD.us_locals1", "KXPI-LD.us_locals1", "KYAZ-DT.us_locals1", "Me.TV.Network.us2", "WAPK-CD.us_locals1", "WBME-CD.us_locals1", "WDME-CD.us_locals1", "WDPN-DT.us_locals1", "WGTA-DT.us_locals1", "WGWG-DT.us_locals1", "WHCT-LD.us_locals1", "WJFB-DT.us_locals1", "WJLP-DT.us_locals1", "WMEI-DT.us_locals1", "WMJQ-CD.us_locals1", "WTBL-LD.us_locals1", "WWME-CD.us_locals1"]},
    "Mediaset.Italia.us": {"display": "Mediaset Italia", "sources": [["US2", "Mediaset.Italia.us2"]], "aliases": ["Mediaset.Italia.us2"]},
    "Mega.TV.us": {"display": "Mega TV", "sources": [["US2", "Mega.TV.HD.us2"]], "aliases": ["Mega.TV.HD.us2"]},
    "Meganoticias.MX.us": {"display": "Meganoticias MX", "sources": [["US2", "Meganoticias.MX.us2"]], "aliases": ["Meganoticias.MX.us2"]},
    "Merit.TV.us": {"display": "Merit TV", "sources": [["US2", "Merit.TV.us2"], ["US_LOCALS1", "KGMM-CD.us_locals1"]], "aliases": ["KGMM-CD.us_locals1", "Merit.TV.us2"]},
    "Mexicanal.us": {"display": "Mexicanal", "sources": [["US2", "Mexicanal.us2"]], "aliases": ["Mexicanal.us2"]},
    "MiLB.Akron.Rubber.Ducks.us": {"display": "MILB - Akron RubberDucks", "sources": [["US_SPORTS1", "MILB-AkronRubberDucks.us"]], "aliases": ["MILB-AkronRubberDucks.us"]},
    "MiLB.Albuquerque.Isotopes.us": {"display": "MILB - Albuquerque Isotopes", "sources": [["US_SPORTS1", "MILB-AlbuquerqueIsotopes.us"]], "aliases": ["MILB-AlbuquerqueIsotopes.us"]},
    "MiLB.Altoona.Curve.us": {"display": "MILB - Altoona Curve", "sources": [["US_SPORTS1", "MILB-AltoonaCurve.us"]], "aliases": ["MILB-AltoonaCurve.us"]},
    "MiLB.Amarillo.Sod.Poodles.us": {"display": "MILB - Amarillo Sod Poodles", "sources": [["US_SPORTS1", "MILB-AmarilloSodPoodles.us"]], "aliases": ["MILB-AmarilloSodPoodles.us"]},
    "MiLB.Arkansas.Travelers.us": {"display": "MILB - Arkansas Travelers", "sources": [["US_SPORTS1", "MILB-ArkansasTravelers.us"]], "aliases": ["MILB-ArkansasTravelers.us"]},
    "MiLB.Asheville.Tourists.us": {"display": "MILB - Asheville Tourists", "sources": [["US_SPORTS1", "MILB-AshevilleTourists.us"]], "aliases": ["MILB-AshevilleTourists.us"]},
    "MiLB.Augusta.Green.Jackets.us": {"display": "MILB - Augusta GreenJackets", "sources": [["US_SPORTS1", "MILB-AugustaGreenJackets.us"]], "aliases": ["MILB-AugustaGreenJackets.us"]},
    "MiLB.Beloit.Sky.Carp.us": {"display": "MILB - Beloit Sky Carp", "sources": [["US_SPORTS1", "MILB-BeloitSkyCarp.us"]], "aliases": ["MILB-BeloitSkyCarp.us"]},
    "MiLB.Biloxi.Shuckers.us": {"display": "MILB - Biloxi Shuckers", "sources": [["US_SPORTS1", "MILB-BiloxiShuckers.us"]], "aliases": ["MILB-BiloxiShuckers.us"]},
    "MiLB.Binghamton.Rumble.Ponies.us": {"display": "MILB - Binghamton Rumble Ponies", "sources": [["US_SPORTS1", "MILB-BinghamtonRumblePonies.us"]], "aliases": ["MILB-BinghamtonRumblePonies.us"]},
    "MiLB.Birmingham.Barons.us": {"display": "MILB - Birmingham Barons", "sources": [["US_SPORTS1", "MILB-BirminghamBarons.us"]], "aliases": ["MILB-BirminghamBarons.us"]},
    "MiLB.Bowling.Green.Hot.Rods.us": {"display": "MILB - Bowling Green Hot Rods", "sources": [["US_SPORTS1", "MILB-BowlingGreenHotRods.us"]], "aliases": ["MILB-BowlingGreenHotRods.us"]},
    "MiLB.Bradenton.Marauders.us": {"display": "MILB - Bradenton Marauders", "sources": [["US_SPORTS1", "MILB-BradentonMarauders.us"]], "aliases": ["MILB-BradentonMarauders.us"]},
    "MiLB.Brooklyn.Cyclones.us": {"display": "MILB - Brooklyn Cyclones", "sources": [["US_SPORTS1", "MILB-BrooklynCyclones.us"]], "aliases": ["MILB-BrooklynCyclones.us"]},
    "MiLB.Buffalo.Bisons.us": {"display": "MILB - Buffalo Bisons", "sources": [["US_SPORTS1", "MILB-BuffaloBisons.us"]], "aliases": ["MILB-BuffaloBisons.us"]},
    "MiLB.Cedar.Rapids.Kernels.us": {"display": "MILB - Cedar Rapids Kernels", "sources": [["US_SPORTS1", "MILB-CedarRapidsKernels.us"]], "aliases": ["MILB-CedarRapidsKernels.us"]},
    "MiLB.Charleston.River.Dogs.us": {"display": "MILB - Charleston RiverDogs", "sources": [["US_SPORTS1", "MILB-CharlestonRiverDogs.us"]], "aliases": ["MILB-CharlestonRiverDogs.us"]},
    "MiLB.Charlotte.Knights.us": {"display": "MILB - Charlotte Knights", "sources": [["US_SPORTS1", "MILB-CharlotteKnights.us"]], "aliases": ["MILB-CharlotteKnights.us"]},
    "MiLB.Chattanooga.Lookouts.us": {"display": "MILB - Chattanooga Lookouts", "sources": [["US_SPORTS1", "MILB-ChattanoogaLookouts.us"]], "aliases": ["MILB-ChattanoogaLookouts.us"]},
    "MiLB.Chesapeake.Baysox.us": {"display": "MILB - Chesapeake Baysox", "sources": [["US_SPORTS1", "MILB-ChesapeakeBaysox.us"]], "aliases": ["MILB-ChesapeakeBaysox.us"]},
    "MiLB.Clearwater.Threshers.us": {"display": "MILB - Clearwater Threshers", "sources": [["US_SPORTS1", "MILB-ClearwaterThreshers.us"]], "aliases": ["MILB-ClearwaterThreshers.us"]},
    "MiLB.Columbia.Fireflies.us": {"display": "MILB - Columbia Fireflies", "sources": [["US_SPORTS1", "MILB-ColumbiaFireflies.us"]], "aliases": ["MILB-ColumbiaFireflies.us"]},
    "MiLB.Columbus.Clingstones.us": {"display": "MILB - Columbus Clingstones", "sources": [["US_SPORTS1", "MILB-ColumbusClingstones.us"]], "aliases": ["MILB-ColumbusClingstones.us"]},
    "MiLB.Columbus.Clippers.us": {"display": "MILB - Columbus Clippers", "sources": [["US_SPORTS1", "MILB-ColumbusClippers.us"]], "aliases": ["MILB-ColumbusClippers.us"]},
    "MiLB.Corpus.Christi.Hooks.us": {"display": "MILB - Corpus Christi Hooks", "sources": [["US_SPORTS1", "MILB-CorpusChristiHooks.us"]], "aliases": ["MILB-CorpusChristiHooks.us"]},
    "MiLB.Dayton.Dragons.us": {"display": "MILB - Dayton Dragons", "sources": [["US_SPORTS1", "MILB-DaytonDragons.us"]], "aliases": ["MILB-DaytonDragons.us"]},
    "MiLB.Daytona.Tortugas.us": {"display": "MILB - Daytona Tortugas", "sources": [["US_SPORTS1", "MILB-DaytonaTortugas.us"]], "aliases": ["MILB-DaytonaTortugas.us"]},
    "MiLB.Delmarva.Shorebirds.us": {"display": "MILB - Delmarva Shorebirds", "sources": [["US_SPORTS1", "MILB-DelmarvaShorebirds.us"]], "aliases": ["MILB-DelmarvaShorebirds.us"]},
    "MiLB.Dunedin.Blue.Jays.us": {"display": "MILB - Dunedin Blue Jays", "sources": [["US_SPORTS1", "MILB-DunedinBlueJays.us"]], "aliases": ["MILB-DunedinBlueJays.us"]},
    "MiLB.Durham.Bulls.us": {"display": "MILB - Durham Bulls", "sources": [["US_SPORTS1", "MILB-DurhamBulls.us"]], "aliases": ["MILB-DurhamBulls.us"]},
    "MiLB.El.Paso.Chihuahuas.us": {"display": "MILB - El Paso Chihuahuas", "sources": [["US_SPORTS1", "MILB-ElPasoChihuahuas.us"]], "aliases": ["MILB-ElPasoChihuahuas.us"]},
    "MiLB.Erie.Sea.Wolves.us": {"display": "MILB - Erie SeaWolves", "sources": [["US_SPORTS1", "MILB-ErieSeaWolves.us"]], "aliases": ["MILB-ErieSeaWolves.us"]},
    "MiLB.Eugene.Emeralds.us": {"display": "MILB - Eugene Emeralds", "sources": [["US_SPORTS1", "MILB-EugeneEmeralds.us"]], "aliases": ["MILB-EugeneEmeralds.us"]},
    "MiLB.Everett.Aqua.Sox.us": {"display": "MILB - Everett AquaSox", "sources": [["US_SPORTS1", "MILB-EverettAquaSox.us"]], "aliases": ["MILB-EverettAquaSox.us"]},
    "MiLB.Fayetteville.Woodpeckers.us": {"display": "MILB - Fayetteville Woodpeckers", "sources": [["US_SPORTS1", "MILB-FayettevilleWoodpeckers.us"]], "aliases": ["MILB-FayettevilleWoodpeckers.us"]},
    "MiLB.Fort.Myers.Mighty.Mussels.us": {"display": "MILB - Fort Myers Mighty Mussels", "sources": [["US_SPORTS1", "MILB-FortMyersMightyMussels.us"]], "aliases": ["MILB-FortMyersMightyMussels.us"]},
    "MiLB.Fort.Wayne.Tin.Caps.us": {"display": "MILB - Fort Wayne TinCaps", "sources": [["US_SPORTS1", "MILB-FortWayneTinCaps.us"]], "aliases": ["MILB-FortWayneTinCaps.us"]},
    "MiLB.Frederick.Keys.us": {"display": "MILB - Frederick Keys", "sources": [["US_SPORTS1", "MILB-FrederickKeys.us"]], "aliases": ["MILB-FrederickKeys.us"]},
    "MiLB.Fredericksburg.Nationals.us": {"display": "MILB - Fredericksburg Nationals", "sources": [["US_SPORTS1", "MILB-FredericksburgNationals.us"]], "aliases": ["MILB-FredericksburgNationals.us"]},
    "MiLB.Fresno.Grizzlies.us": {"display": "MILB - Fresno Grizzlies", "sources": [["US_SPORTS1", "MILB-FresnoGrizzlies.us"]], "aliases": ["MILB-FresnoGrizzlies.us"]},
    "MiLB.Frisco.Rough.Riders.us": {"display": "MILB - Frisco RoughRiders", "sources": [["US_SPORTS1", "MILB-FriscoRoughRiders.us"]], "aliases": ["MILB-FriscoRoughRiders.us"]},
    "MiLB.Great.Lakes.Loons.us": {"display": "MILB - Great Lakes Loons", "sources": [["US_SPORTS1", "MILB-GreatLakesLoons.us"]], "aliases": ["MILB-GreatLakesLoons.us"]},
    "MiLB.Greensboro.Grasshoppers.us": {"display": "MILB - Greensboro Grasshoppers", "sources": [["US_SPORTS1", "MILB-GreensboroGrasshoppers.us"]], "aliases": ["MILB-GreensboroGrasshoppers.us"]},
    "MiLB.Greenville.Drive.us": {"display": "MILB - Greenville Drive", "sources": [["US_SPORTS1", "MILB-GreenvilleDrive.us"]], "aliases": ["MILB-GreenvilleDrive.us"]},
    "MiLB.Gwinnett.Stripers.us": {"display": "MILB - Gwinnett Stripers", "sources": [["US_SPORTS1", "MILB-GwinnettStripers.us"]], "aliases": ["MILB-GwinnettStripers.us"]},
    "MiLB.Harrisburg.Senators.us": {"display": "MILB - Harrisburg Senators", "sources": [["US_SPORTS1", "MILB-HarrisburgSenators.us"]], "aliases": ["MILB-HarrisburgSenators.us"]},
    "MiLB.Hartford.Yard.Goats.us": {"display": "MILB - Hartford Yard Goats", "sources": [["US_SPORTS1", "MILB-HartfordYardGoats.us"]], "aliases": ["MILB-HartfordYardGoats.us"]},
    "MiLB.Hickory.Crawdads.us": {"display": "MILB - Hickory Crawdads", "sources": [["US_SPORTS1", "MILB-HickoryCrawdads.us"]], "aliases": ["MILB-HickoryCrawdads.us"]},
    "MiLB.Hill.City.Howlers.us": {"display": "MILB - Hill City Howlers", "sources": [["US_SPORTS1", "MILB-HillCityHowlers.us"]], "aliases": ["MILB-HillCityHowlers.us"]},
    "MiLB.Hillsboro.Hops.us": {"display": "MILB - Hillsboro Hops", "sources": [["US_SPORTS1", "MILB-HillsboroHops.us"]], "aliases": ["MILB-HillsboroHops.us"]},
    "MiLB.Hub.City.Spartanburgers.us": {"display": "MILB - Hub City Spartanburgers", "sources": [["US_SPORTS1", "MILB-HubCitySpartanburgers.us"]], "aliases": ["MILB-HubCitySpartanburgers.us"]},
    "MiLB.Hudson.Valley.Renegades.us": {"display": "MILB - Hudson Valley Renegades", "sources": [["US_SPORTS1", "MILB-HudsonValleyRenegades.us"]], "aliases": ["MILB-HudsonValleyRenegades.us"]},
    "MiLB.Indianapolis.Indians.us": {"display": "MILB - Indianapolis Indians", "sources": [["US_SPORTS1", "MILB-IndianapolisIndians.us"]], "aliases": ["MILB-IndianapolisIndians.us"]},
    "MiLB.Inland.Empire.66.ers.us": {"display": "MILB - Inland Empire 66ers", "sources": [["US_SPORTS1", "MILB-InlandEmpire66ers.us"]], "aliases": ["MILB-InlandEmpire66ers.us"]},
    "MiLB.Iowa.Cubs.us": {"display": "MILB - Iowa Cubs", "sources": [["US_SPORTS1", "MILB-IowaCubs.us"]], "aliases": ["MILB-IowaCubs.us"]},
    "MiLB.Jacksonville.Jumbo.Shrimp.us": {"display": "MILB - Jacksonville Jumbo Shrimp", "sources": [["US_SPORTS1", "MILB-JacksonvilleJumboShrimp.us"]], "aliases": ["MILB-JacksonvilleJumboShrimp.us"]},
    "MiLB.Jersey.Shore.Blue.Claws.us": {"display": "MILB - Jersey Shore BlueClaws", "sources": [["US_SPORTS1", "MILB-JerseyShoreBlueClaws.us"]], "aliases": ["MILB-JerseyShoreBlueClaws.us"]},
    "MiLB.Jupiter.Hammerheads.us": {"display": "MILB - Jupiter Hammerheads", "sources": [["US_SPORTS1", "MILB-JupiterHammerheads.us"]], "aliases": ["MILB-JupiterHammerheads.us"]},
    "MiLB.Kannapolis.Cannon.Ballers.us": {"display": "MILB - Kannapolis Cannon Ballers", "sources": [["US_SPORTS1", "MILB-KannapolisCannonBallers.us"]], "aliases": ["MILB-KannapolisCannonBallers.us"]},
    "MiLB.Knoxville.Smokies.us": {"display": "MILB - Knoxville Smokies", "sources": [["US_SPORTS1", "MILB-KnoxvilleSmokies.us"]], "aliases": ["MILB-KnoxvilleSmokies.us"]},
    "MiLB.Lake.County.Captains.us": {"display": "MILB - Lake County Captains", "sources": [["US_SPORTS1", "MILB-LakeCountyCaptains.us"]], "aliases": ["MILB-LakeCountyCaptains.us"]},
    "MiLB.Lake.Elsinore.Storm.us": {"display": "MILB - Lake Elsinore Storm", "sources": [["US_SPORTS1", "MILB-LakeElsinoreStorm.us"]], "aliases": ["MILB-LakeElsinoreStorm.us"]},
    "MiLB.Lakeland.Flying.Tigers.us": {"display": "MILB - Lakeland Flying Tigers", "sources": [["US_SPORTS1", "MILB-LakelandFlyingTigers.us"]], "aliases": ["MILB-LakelandFlyingTigers.us"]},
    "MiLB.Lansing.Lugnuts.us": {"display": "MILB - Lansing Lugnuts", "sources": [["US_SPORTS1", "MILB-LansingLugnuts.us"]], "aliases": ["MILB-LansingLugnuts.us"]},
    "MiLB.Las.Vegas.Aviators.us": {"display": "MILB - Las Vegas Aviators", "sources": [["US_SPORTS1", "MILB-LasVegasAviators.us"]], "aliases": ["MILB-LasVegasAviators.us"]},
    "MiLB.Lehigh.Valley.Iron.Pigs.us": {"display": "MILB - Lehigh Valley IronPigs", "sources": [["US_SPORTS1", "MILB-LehighValleyIronPigs.us"]], "aliases": ["MILB-LehighValleyIronPigs.us"]},
    "MiLB.Louisville.Bats.us": {"display": "MILB - Louisville Bats", "sources": [["US_SPORTS1", "MILB-LouisvilleBats.us"]], "aliases": ["MILB-LouisvilleBats.us"]},
    "MiLB.Memphis.Redbirds.us": {"display": "MILB - Memphis Redbirds", "sources": [["US_SPORTS1", "MILB-MemphisRedbirds.us"]], "aliases": ["MILB-MemphisRedbirds.us"]},
    "MiLB.Midland.Rock.Hounds.us": {"display": "MILB - Midland RockHounds", "sources": [["US_SPORTS1", "MILB-MidlandRockHounds.us"]], "aliases": ["MILB-MidlandRockHounds.us"]},
    "MiLB.Montgomery.Biscuits.us": {"display": "MILB - Montgomery Biscuits", "sources": [["US_SPORTS1", "MILB-MontgomeryBiscuits.us"]], "aliases": ["MILB-MontgomeryBiscuits.us"]},
    "MiLB.Myrtle.Beach.Pelicans.us": {"display": "MILB - Myrtle Beach Pelicans", "sources": [["US_SPORTS1", "MILB-MyrtleBeachPelicans.us"]], "aliases": ["MILB-MyrtleBeachPelicans.us"]},
    "MiLB.Nashville.Sounds.us": {"display": "MILB - Nashville Sounds", "sources": [["US_SPORTS1", "MILB-NashvilleSounds.us"]], "aliases": ["MILB-NashvilleSounds.us"]},
    "MiLB.New.Hampshire.Fisher.Cats.us": {"display": "MILB - New Hampshire Fisher Cats", "sources": [["US_SPORTS1", "MILB-NewHampshireFisherCats.us"]], "aliases": ["MILB-NewHampshireFisherCats.us"]},
    "MiLB.Norfolk.Tides.us": {"display": "MILB - Norfolk Tides", "sources": [["US_SPORTS1", "MILB-NorfolkTides.us"]], "aliases": ["MILB-NorfolkTides.us"]},
    "MiLB.Northwest.Arkansas.Naturals.us": {"display": "MILB - Northwest Arkansas Naturals", "sources": [["US_SPORTS1", "MILB-NorthwestArkansasNaturals.us"]], "aliases": ["MILB-NorthwestArkansasNaturals.us"]},
    "MiLB.Oklahoma.City.Comets.us": {"display": "MILB - Oklahoma City Comets", "sources": [["US_SPORTS1", "MILB-OklahomaCityComets.us"]], "aliases": ["MILB-OklahomaCityComets.us"]},
    "MiLB.Omaha.Storm.Chasers.us": {"display": "MILB - Omaha Storm Chasers", "sources": [["US_SPORTS1", "MILB-OmahaStormChasers.us"]], "aliases": ["MILB-OmahaStormChasers.us"]},
    "MiLB.Ontario.Tower.Buzzers.us": {"display": "MILB - Ontario Tower Buzzers", "sources": [["US_SPORTS1", "MILB-OntarioTowerBuzzers.us"]], "aliases": ["MILB-OntarioTowerBuzzers.us"]},
    "MiLB.Ozarks.Springbirds.us": {"display": "MILB - Ozarks Springbirds", "sources": [["US_SPORTS1", "MILB-OzarksSpringbirds.us"]], "aliases": ["MILB-OzarksSpringbirds.us"]},
    "MiLB.Palm.Beach.Cardinals.us": {"display": "MILB - Palm Beach Cardinals", "sources": [["US_SPORTS1", "MILB-PalmBeachCardinals.us"]], "aliases": ["MILB-PalmBeachCardinals.us"]},
    "MiLB.Pensacola.Blue.Wahoos.us": {"display": "MILB - Pensacola Blue Wahoos", "sources": [["US_SPORTS1", "MILB-PensacolaBlueWahoos.us"]], "aliases": ["MILB-PensacolaBlueWahoos.us"]},
    "MiLB.Peoria.Chiefs.us": {"display": "MILB - Peoria Chiefs", "sources": [["US_SPORTS1", "MILB-PeoriaChiefs.us"]], "aliases": ["MILB-PeoriaChiefs.us"]},
    "MiLB.Portland.Sea.Dogs.us": {"display": "MILB - Portland Sea Dogs", "sources": [["US_SPORTS1", "MILB-PortlandSeaDogs.us"]], "aliases": ["MILB-PortlandSeaDogs.us"]},
    "MiLB.Quad.Cities.River.Bandits.us": {"display": "MILB - Quad Cities River Bandits", "sources": [["US_SPORTS1", "MILB-QuadCitiesRiverBandits.us"]], "aliases": ["MILB-QuadCitiesRiverBandits.us"]},
    "MiLB.Rancho.Cucamonga.Quakes.us": {"display": "MILB - Rancho Cucamonga Quakes", "sources": [["US_SPORTS1", "MILB-RanchoCucamongaQuakes.us"]], "aliases": ["MILB-RanchoCucamongaQuakes.us"]},
    "MiLB.Reading.Fightin.Phils.us": {"display": "MILB - Reading Fightin Phils", "sources": [["US_SPORTS1", "MILB-ReadingFightinPhils.us"]], "aliases": ["MILB-ReadingFightinPhils.us"]},
    "MiLB.Reno.Aces.us": {"display": "MILB - Reno Aces", "sources": [["US_SPORTS1", "MILB-RenoAces.us"]], "aliases": ["MILB-RenoAces.us"]},
    "MiLB.Richmond.Flying.Squirrels.us": {"display": "MILB - Richmond Flying Squirrels", "sources": [["US_SPORTS1", "MILB-RichmondFlyingSquirrels.us"]], "aliases": ["MILB-RichmondFlyingSquirrels.us"]},
    "MiLB.Rochester.Red.Wings.us": {"display": "MILB - Rochester Red Wings", "sources": [["US_SPORTS1", "MILB-RochesterRedWings.us"]], "aliases": ["MILB-RochesterRedWings.us"]},
    "MiLB.Rocket.City.Trash.Pandas.us": {"display": "MILB - Rocket City Trash Pandas", "sources": [["US_SPORTS1", "MILB-RocketCityTrashPandas.us"]], "aliases": ["MILB-RocketCityTrashPandas.us"]},
    "MiLB.Rome.Emperors.us": {"display": "MILB - Rome Emperors", "sources": [["US_SPORTS1", "MILB-RomeEmperors.us"]], "aliases": ["MILB-RomeEmperors.us"]},
    "MiLB.Round.Rock.Express.us": {"display": "MILB - Round Rock Express", "sources": [["US_SPORTS1", "MILB-RoundRockExpress.us"]], "aliases": ["MILB-RoundRockExpress.us"]},
    "MiLB.Sacramento.River.Cats.us": {"display": "MILB - Sacramento River Cats", "sources": [["US_SPORTS1", "MILB-SacramentoRiverCats.us"]], "aliases": ["MILB-SacramentoRiverCats.us"]},
    "MiLB.Salem.Ridge.Yaks.us": {"display": "MILB - Salem RidgeYaks", "sources": [["US_SPORTS1", "MILB-SalemRidgeYaks.us"]], "aliases": ["MILB-SalemRidgeYaks.us"]},
    "MiLB.Salt.Lake.Bees.us": {"display": "MILB - Salt Lake Bees", "sources": [["US_SPORTS1", "MILB-SaltLakeBees.us"]], "aliases": ["MILB-SaltLakeBees.us"]},
    "MiLB.San.Antonio.Missions.us": {"display": "MILB - San Antonio Missions", "sources": [["US_SPORTS1", "MILB-SanAntonioMissions.us"]], "aliases": ["MILB-SanAntonioMissions.us"]},
    "MiLB.San.Jose.Giants.us": {"display": "MILB - San Jose Giants", "sources": [["US_SPORTS1", "MILB-SanJoseGiants.us"]], "aliases": ["MILB-SanJoseGiants.us"]},
    "MiLB.Scranton.Wilkes.Barre.Highlanders.us": {"display": "MILB - Scranton/Wilkes-Barre Highlanders", "sources": [["US_SPORTS1", "MILB-Scranton/Wilkes-BarreHighlanders.us"]], "aliases": ["MILB-Scranton/Wilkes-BarreHighlanders.us"]},
    "MiLB.Somerset.Patriots.us": {"display": "MILB - Somerset Patriots", "sources": [["US_SPORTS1", "MILB-SomersetPatriots.us"]], "aliases": ["MILB-SomersetPatriots.us"]},
    "MiLB.South.Bend.Cubs.us": {"display": "MILB - South Bend Cubs", "sources": [["US_SPORTS1", "MILB-SouthBendCubs.us"]], "aliases": ["MILB-SouthBendCubs.us"]},
    "MiLB.Spokane.Indians.us": {"display": "MILB - Spokane Indians", "sources": [["US_SPORTS1", "MILB-SpokaneIndians.us"]], "aliases": ["MILB-SpokaneIndians.us"]},
    "MiLB.St.Lucie.Mets.us": {"display": "MILB - St. Lucie Mets", "sources": [["US_SPORTS1", "MILB-St.LucieMets.us"]], "aliases": ["MILB-St.LucieMets.us"]},
    "MiLB.St.Paul.Saints.us": {"display": "MILB - St. Paul Saints", "sources": [["US_SPORTS1", "MILB-St.PaulSaints.us"]], "aliases": ["MILB-St.PaulSaints.us"]},
    "MiLB.Stockton.Ports.us": {"display": "MILB - Stockton Ports", "sources": [["US_SPORTS1", "MILB-StocktonPorts.us"]], "aliases": ["MILB-StocktonPorts.us"]},
    "MiLB.Sugar.Land.Space.Cowboys.us": {"display": "MILB - Sugar Land Space Cowboys", "sources": [["US_SPORTS1", "MILB-SugarLandSpaceCowboys.us"]], "aliases": ["MILB-SugarLandSpaceCowboys.us"]},
    "MiLB.Syracuse.Mets.us": {"display": "MILB - Syracuse Mets", "sources": [["US_SPORTS1", "MILB-SyracuseMets.us"]], "aliases": ["MILB-SyracuseMets.us"]},
    "MiLB.Tacoma.Rainiers.us": {"display": "MILB - Tacoma Rainiers", "sources": [["US_SPORTS1", "MILB-TacomaRainiers.us"]], "aliases": ["MILB-TacomaRainiers.us"]},
    "MiLB.Tampa.Tarpons.us": {"display": "MILB - Tampa Tarpons", "sources": [["US_SPORTS1", "MILB-TampaTarpons.us"]], "aliases": ["MILB-TampaTarpons.us"]},
    "MiLB.Toledo.Mud.Hens.us": {"display": "MILB - Toledo Mud Hens", "sources": [["US_SPORTS1", "MILB-ToledoMudHens.us"]], "aliases": ["MILB-ToledoMudHens.us"]},
    "MiLB.Tri.City.Dust.Devils.us": {"display": "MILB - Tri-City Dust Devils", "sources": [["US_SPORTS1", "MILB-Tri-CityDustDevils.us"]], "aliases": ["MILB-Tri-CityDustDevils.us"]},
    "MiLB.Tulsa.Drillers.us": {"display": "MILB - Tulsa Drillers", "sources": [["US_SPORTS1", "MILB-TulsaDrillers.us"]], "aliases": ["MILB-TulsaDrillers.us"]},
    "MiLB.Vancouver.Canadians.us": {"display": "MILB - Vancouver Canadians", "sources": [["US_SPORTS1", "MILB-VancouverCanadians.us"]], "aliases": ["MILB-VancouverCanadians.us"]},
    "MiLB.Visalia.Rawhide.us": {"display": "MILB - Visalia Rawhide", "sources": [["US_SPORTS1", "MILB-VisaliaRawhide.us"]], "aliases": ["MILB-VisaliaRawhide.us"]},
    "MiLB.West.Michigan.Whitecaps.us": {"display": "MILB - West Michigan Whitecaps", "sources": [["US_SPORTS1", "MILB-WestMichiganWhitecaps.us"]], "aliases": ["MILB-WestMichiganWhitecaps.us"]},
    "MiLB.Wichita.Turbo.Tubs.us": {"display": "MILB - Wichita Turbo Tubs", "sources": [["US_SPORTS1", "MILB-WichitaTurboTubs.us"]], "aliases": ["MILB-WichitaTurboTubs.us"]},
    "MiLB.Wilmington.Blue.Rocks.us": {"display": "MILB - Wilmington Blue Rocks", "sources": [["US_SPORTS1", "MILB-WilmingtonBlueRocks.us"]], "aliases": ["MILB-WilmingtonBlueRocks.us"]},
    "MiLB.Wilson.Warbirds.us": {"display": "MILB - Wilson Warbirds", "sources": [["US_SPORTS1", "MILB-WilsonWarbirds.us"]], "aliases": ["MILB-WilsonWarbirds.us"]},
    "MiLB.Winston.Salem.Dash.us": {"display": "MILB - Winston-Salem Dash", "sources": [["US_SPORTS1", "MILB-Winston-SalemDash.us"]], "aliases": ["MILB-Winston-SalemDash.us"]},
    "MiLB.Wisconsin.Timber.Rattlers.us": {"display": "MILB - Wisconsin Timber Rattlers", "sources": [["US_SPORTS1", "MILB-WisconsinTimberRattlers.us"]], "aliases": ["MILB-WisconsinTimberRattlers.us"]},
    "MiLB.Worcester.Red.Sox.us": {"display": "MILB - Worcester Red Sox", "sources": [["US_SPORTS1", "MILB-WorcesterRedSox.us"]], "aliases": ["MILB-WorcesterRedSox.us"]},
    "Military.History.us": {"display": "Military History Channel", "sources": [["US2", "Military.History.Channel.us2"]], "aliases": ["Military.History.Channel.us2"]},
    "Monumental.Sports.Network.2.us": {"display": "Monumental Sports Network 2", "sources": [["US2", "Monumental.Sports.Network.2.HD.us2"]], "aliases": ["Monumental.Sports.Network.2.HD.us2"]},
    "Monumental.Sports.Network.Outer.Market.us": {"display": "Monumental Sports Network Outer Market", "sources": [["US2", "Monumental.Sports.Network.Outer.Market.us2"]], "aliases": ["Monumental.Sports.Network.Outer.Market.us2"]},
    "Monumental.Sports.Network.us": {"display": "Monumental Sports Network", "sources": [["US2", "Monumental.Sports.Network.HD.us2"]], "aliases": ["Monumental.Sports.Network.HD.us2"]},
    "MotorTrend.us": {"display": "MotorTrend", "sources": [["US2", "MOTORTREND.HD.us2"]], "aliases": ["MOTORTREND.HD.us2"]},
    "Movie.Hub.Action.West.us": {"display": "Movie Hub Action (West)", "sources": [["US2", "Movie.Hub.Action.West.us2"]], "aliases": ["Movie.Hub.Action.West.us2"]},
    "Movie.Hub.Action.us": {"display": "Movie Hub Action", "sources": [["US2", "Movie.Hub.Action.us2"]], "aliases": ["Movie.Hub.Action.us2"]},
    "Movie.Hub.Romance.us": {"display": "Movie Hub Romance", "sources": [["US2", "Movie.Hub.Romance.us2"]], "aliases": ["Movie.Hub.Romance.us2"]},
    "Movie.Hub.West.us": {"display": "Movie Hub (West)", "sources": [["US2", "Movie.Hub.West.us2"]], "aliases": ["Movie.Hub.West.us2"]},
    "Movie.Hub.us": {"display": "Movie Hub", "sources": [["US2", "Movie.Hub.us2"]], "aliases": ["Movie.Hub.us2"]},
    "MoviePlex.us": {"display": "MoviePlex", "sources": [["US2", "MoviePlex.HD.us2"]], "aliases": ["MoviePlex.HD.us2"]},
    "MovieSphere.Gold.us": {"display": "MovieSphere Gold", "sources": [["US2", "MovieSphere.Gold.us2"], ["US_LOCALS1", "KVMM-CD.us_locals1"], ["US_LOCALS1", "WSDI-LD.us_locals1"], ["US_LOCALS1", "KHDF-CD.us_locals1"], ["US_LOCALS1", "WPTG-CD.us_locals1"], ["US_LOCALS1", "WWAT-CD.us_locals1"], ["US_LOCALS1", "KSKT-CD.us_locals1"], ["US_LOCALS1", "KDFS-CD.us_locals1"], ["US_LOCALS1", "WBSE-LD.us_locals1"], ["US_LOCALS1", "W35DQ-D.us_locals1"], ["US_LOCALS1", "WQDE-LD.us_locals1"], ["US_LOCALS1", "WTXX-LD.us_locals1"], ["US_LOCALS1", "WRCZ-LD.us_locals1"], ["US_LOCALS1", "WOCW-LD.us_locals1"], ["US_LOCALS1", "KLKW-LD.us_locals1"], ["US_LOCALS1", "KKPD-LD.us_locals1"], ["US_LOCALS1", "KYDF-LD.us_locals1"], ["US_LOCALS1", "KNKC-LD.us_locals1"], ["US_LOCALS1", "KWJM-LD.us_locals1"], ["US_LOCALS1", "KPTN-LD.us_locals1"], ["US_LOCALS1", "KRLJ-LD.us_locals1"], ["US_LOCALS1", "WELW-LD.us_locals1"], ["US_LOCALS1", "WKUW-LD.us_locals1"], ["US_LOCALS1", "WDSF-LD.us_locals1"], ["US_LOCALS1", "KBJE-LD.us_locals1"], ["US_LOCALS1", "KCYM-LD.us_locals1"], ["US_LOCALS1", "KCMN-LD.us_locals1"], ["US_LOCALS1", "KQML-LD.us_locals1"], ["US_LOCALS1", "KMBD-LD.us_locals1"], ["US_LOCALS1", "WZCK-LD.us_locals1"], ["US_LOCALS1", "KQMK-LD.us_locals1"], ["US_LOCALS1", "K32OC-D.us_locals1"], ["US_LOCALS1", "WQAP-LD.us_locals1"]], "aliases": ["K32OC-D.us_locals1", "KBJE-LD.us_locals1", "KCMN-LD.us_locals1", "KCYM-LD.us_locals1", "KDFS-CD.us_locals1", "KHDF-CD.us_locals1", "KKPD-LD.us_locals1", "KLKW-LD.us_locals1", "KMBD-LD.us_locals1", "KNKC-LD.us_locals1", "KPTN-LD.us_locals1", "KQMK-LD.us_locals1", "KQML-LD.us_locals1", "KRLJ-LD.us_locals1", "KSKT-CD.us_locals1", "KVMM-CD.us_locals1", "KWJM-LD.us_locals1", "KYDF-LD.us_locals1", "MovieSphere.Gold.us2", "W35DQ-D.us_locals1", "WBSE-LD.us_locals1", "WDSF-LD.us_locals1", "WELW-LD.us_locals1", "WKUW-LD.us_locals1", "WOCW-LD.us_locals1", "WPTG-CD.us_locals1", "WQAP-LD.us_locals1", "WQDE-LD.us_locals1", "WRCZ-LD.us_locals1", "WSDI-LD.us_locals1", "WTXX-LD.us_locals1", "WWAT-CD.us_locals1", "WZCK-LD.us_locals1"]},
    "Movies.us": {"display": "Movies!", "sources": [["US2", "Movies!.us2"]], "aliases": ["Movies!.us2"]},
    "Multimedios.USA.us": {"display": "Multimedios USA", "sources": [["US2", "Multimedios.USA.us2"]], "aliases": ["Multimedios.USA.us2"]},
    "My.Network.us": {"display": "My Network", "sources": [["US2", "My.Network.us2"]], "aliases": ["My.Network.us2"]},
    "NASA.Plus.us": {"display": "NASA Plus", "sources": [["US2", "NASA.Plus.us2"]], "aliases": ["NASA.Plus.us2"]},
    "NASCAR.Channel.us": {"display": "NASCAR Channel", "sources": [["US2", "NASCAR.Channel.us2"]], "aliases": ["NASCAR.Channel.us2"]},
    "NBA.Atlanta.Hawks.us": {"display": "NBA - Atlanta Hawks", "sources": [["US_SPORTS1", "NBA-AtlantaHawks.us"]], "aliases": ["NBA-AtlantaHawks.us"]},
    "NBA.Boston.Celtics.us": {"display": "NBA - Boston Celtics", "sources": [["US_SPORTS1", "NBA-BostonCeltics.us"]], "aliases": ["NBA-BostonCeltics.us"]},
    "NBA.Brooklyn.Nets.us": {"display": "NBA - Brooklyn Nets", "sources": [["US_SPORTS1", "NBA-BrooklynNets.us"]], "aliases": ["NBA-BrooklynNets.us"]},
    "NBA.Charlotte.Hornets.us": {"display": "NBA - Charlotte Hornets", "sources": [["US_SPORTS1", "NBA-CharlotteHornets.us"]], "aliases": ["NBA-CharlotteHornets.us"]},
    "NBA.Chicago.Bulls.us": {"display": "NBA - Chicago Bulls", "sources": [["US_SPORTS1", "NBA-ChicagoBulls.us"]], "aliases": ["NBA-ChicagoBulls.us"]},
    "NBA.Cleveland.Cavaliers.us": {"display": "NBA - Cleveland Cavaliers", "sources": [["US_SPORTS1", "NBA-ClevelandCavaliers.us"]], "aliases": ["NBA-ClevelandCavaliers.us"]},
    "NBA.Dallas.Mavericks.us": {"display": "NBA - Dallas Mavericks", "sources": [["US_SPORTS1", "NBA-DallasMavericks.us"]], "aliases": ["NBA-DallasMavericks.us"]},
    "NBA.Denver.Nuggets.us": {"display": "NBA - Denver Nuggets", "sources": [["US_SPORTS1", "NBA-DenverNuggets.us"]], "aliases": ["NBA-DenverNuggets.us"]},
    "NBA.Detroit.Pistons.us": {"display": "NBA - Detroit Pistons", "sources": [["US_SPORTS1", "NBA-DetroitPistons.us"]], "aliases": ["NBA-DetroitPistons.us"]},
    "NBA.Golden.State.Warriors.us": {"display": "NBA - Golden State Warriors", "sources": [["US_SPORTS1", "NBA-GoldenStateWarriors.us"]], "aliases": ["NBA-GoldenStateWarriors.us"]},
    "NBA.Houston.Rockets.us": {"display": "NBA - Houston Rockets", "sources": [["US_SPORTS1", "NBA-HoustonRockets.us"]], "aliases": ["NBA-HoustonRockets.us"]},
    "NBA.Indiana.Pacers.us": {"display": "NBA - Indiana Pacers", "sources": [["US_SPORTS1", "NBA-IndianaPacers.us"]], "aliases": ["NBA-IndianaPacers.us"]},
    "NBA.LA.Clippers.us": {"display": "NBA - LA Clippers", "sources": [["US_SPORTS1", "NBA-LAClippers.us"]], "aliases": ["NBA-LAClippers.us"]},
    "NBA.League.Pass.1.us": {"display": "NBA League Pass 1", "sources": [["US2", "NBA.League.Pass/MLS.Direct.Kick.HDTV.us2"], ["US2", "NBA.League.Pass.1.us2"]], "aliases": ["NBA.League.Pass.1.us2", "NBA.League.Pass/MLS.Direct.Kick.HDTV.us2"]},
    "NBA.League.Pass.10.us": {"display": "NBA League Pass 10", "sources": [["US2", "NBA.League.Pass.10.us2"]], "aliases": ["NBA.League.Pass.10.us2"]},
    "NBA.League.Pass.2.us": {"display": "NBA League Pass 2", "sources": [["US2", "NBA.League.Pass.2.HD.us2"], ["US2", "NBA.League.Pass.2.us2"]], "aliases": ["NBA.League.Pass.2.HD.us2", "NBA.League.Pass.2.us2"]},
    "NBA.League.Pass.3.us": {"display": "NBA League Pass 3", "sources": [["US2", "NBA.League.Pass.3.us2"], ["US2", "NBA.League.Pass.3.HD.us2"]], "aliases": ["NBA.League.Pass.3.HD.us2", "NBA.League.Pass.3.us2"]},
    "NBA.League.Pass.4.us": {"display": "NBA League Pass 4", "sources": [["US2", "NBA.League.Pass.4.HD.us2"], ["US2", "NBA.League.Pass.4.us2"]], "aliases": ["NBA.League.Pass.4.HD.us2", "NBA.League.Pass.4.us2"]},
    "NBA.League.Pass.5.us": {"display": "NBA League Pass 5", "sources": [["US2", "NBA.League.Pass.5.us2"], ["US2", "NBA.League.Pass.5.HD.us2"]], "aliases": ["NBA.League.Pass.5.HD.us2", "NBA.League.Pass.5.us2"]},
    "NBA.League.Pass.6.us": {"display": "NBA League Pass 6", "sources": [["US2", "NBA.League.Pass.6.us2"], ["US2", "NBA.League.Pass.6.HD.us2"]], "aliases": ["NBA.League.Pass.6.HD.us2", "NBA.League.Pass.6.us2"]},
    "NBA.League.Pass.7.us": {"display": "NBA League Pass 7", "sources": [["US2", "NBA.League.Pass.7.HD.us2"], ["US2", "NBA.League.Pass.7.us2"]], "aliases": ["NBA.League.Pass.7.HD.us2", "NBA.League.Pass.7.us2"]},
    "NBA.League.Pass.8.us": {"display": "NBA League Pass 8", "sources": [["US2", "NBA.League.Pass.8.HD.us2"], ["US2", "NBA.League.Pass.8.us2"]], "aliases": ["NBA.League.Pass.8.HD.us2", "NBA.League.Pass.8.us2"]},
    "NBA.League.Pass.9.us": {"display": "NBA League Pass 9", "sources": [["US2", "NBA.League.Pass.9.us2"], ["US2", "NBA.League.Pass.9.HD.us2"]], "aliases": ["NBA.League.Pass.9.HD.us2", "NBA.League.Pass.9.us2"]},
    "NBA.Los.Angeles.Lakers.us": {"display": "NBA - Los Angeles Lakers", "sources": [["US_SPORTS1", "NBA-LosAngelesLakers.us"]], "aliases": ["NBA-LosAngelesLakers.us"]},
    "NBA.Memphis.Grizzlies.us": {"display": "NBA - Memphis Grizzlies", "sources": [["US_SPORTS1", "NBA-MemphisGrizzlies.us"]], "aliases": ["NBA-MemphisGrizzlies.us"]},
    "NBA.Miami.Heat.us": {"display": "NBA - Miami Heat", "sources": [["US_SPORTS1", "NBA-MiamiHeat.us"]], "aliases": ["NBA-MiamiHeat.us"]},
    "NBA.Milwaukee.Bucks.us": {"display": "NBA - Milwaukee Bucks", "sources": [["US_SPORTS1", "NBA-MilwaukeeBucks.us"]], "aliases": ["NBA-MilwaukeeBucks.us"]},
    "NBA.Minnesota.Timberwolves.us": {"display": "NBA - Minnesota Timberwolves", "sources": [["US_SPORTS1", "NBA-MinnesotaTimberwolves.us"]], "aliases": ["NBA-MinnesotaTimberwolves.us"]},
    "NBA.New.Orleans.Pelicans.us": {"display": "NBA - New Orleans Pelicans", "sources": [["US_SPORTS1", "NBA-NewOrleansPelicans.us"]], "aliases": ["NBA-NewOrleansPelicans.us"]},
    "NBA.New.York.Knicks.us": {"display": "NBA - New York Knicks", "sources": [["US_SPORTS1", "NBA-NewYorkKnicks.us"]], "aliases": ["NBA-NewYorkKnicks.us"]},
    "NBA.Oklahoma.City.Thunder.us": {"display": "NBA - Oklahoma City Thunder", "sources": [["US_SPORTS1", "NBA-OklahomaCityThunder.us"]], "aliases": ["NBA-OklahomaCityThunder.us"]},
    "NBA.Orlando.Magic.us": {"display": "NBA - Orlando Magic", "sources": [["US_SPORTS1", "NBA-OrlandoMagic.us"]], "aliases": ["NBA-OrlandoMagic.us"]},
    "NBA.Philadelphia.76.ers.us": {"display": "NBA - Philadelphia 76ers", "sources": [["US_SPORTS1", "NBA-Philadelphia76ers.us"]], "aliases": ["NBA-Philadelphia76ers.us"]},
    "NBA.Phoenix.Suns.us": {"display": "NBA - Phoenix Suns", "sources": [["US_SPORTS1", "NBA-PhoenixSuns.us"]], "aliases": ["NBA-PhoenixSuns.us"]},
    "NBA.Portland.Trail.Blazers.us": {"display": "NBA - Portland Trail Blazers", "sources": [["US_SPORTS1", "NBA-PortlandTrailBlazers.us"]], "aliases": ["NBA-PortlandTrailBlazers.us"]},
    "NBA.Sacramento.Kings.us": {"display": "NBA - Sacramento Kings", "sources": [["US_SPORTS1", "NBA-SacramentoKings.us"]], "aliases": ["NBA-SacramentoKings.us"]},
    "NBA.San.Antonio.Spurs.us": {"display": "NBA - San Antonio Spurs", "sources": [["US_SPORTS1", "NBA-SanAntonioSpurs.us"]], "aliases": ["NBA-SanAntonioSpurs.us"]},
    "NBA.TV.us": {"display": "NBA TV", "sources": [["US2", "NBA.TV.HD.us2"]], "aliases": ["NBA.TV.HD.us2"]},
    "NBA.Toronto.Raptors.us": {"display": "NBA - Toronto Raptors", "sources": [["US_SPORTS1", "NBA-TorontoRaptors.us"]], "aliases": ["NBA-TorontoRaptors.us"]},
    "NBA.Utah.Jazz.us": {"display": "NBA - Utah Jazz", "sources": [["US_SPORTS1", "NBA-UtahJazz.us"]], "aliases": ["NBA-UtahJazz.us"]},
    "NBA.Washington.Wizards.us": {"display": "NBA - Washington Wizards", "sources": [["US_SPORTS1", "NBA-WashingtonWizards.us"]], "aliases": ["NBA-WashingtonWizards.us"]},
    "NBC.Comedy.Vault.us": {"display": "NBC Comedy Vault", "sources": [["US2", "NBC.Comedy.Vault.us2"]], "aliases": ["NBC.Comedy.Vault.us2"]},
    "NBC.News.NOW.us": {"display": "NBC News NOW", "sources": [["PEACOCK1", "[NBCNN].NBC.News.NOW.PEACOCK"], ["PLEX1", "plex.tv.NBC.News.NOW.plex"]], "aliases": ["[NBCNN].NBC.News.NOW.PEACOCK", "plex.tv.NBC.News.NOW.plex"]},
    "NBC.Sports.1.us": {"display": "NBC Sports HD 1", "sources": [["US2", "NBC.Sports.HD.1.us2"]], "aliases": ["NBC.Sports.HD.1.us2"]},
    "NBC.Sports.2.us": {"display": "NBC Sports HD 2", "sources": [["US2", "NBC.Sports.HD.2.us2"]], "aliases": ["NBC.Sports.HD.2.us2"]},
    "NBC.Sports.3.us": {"display": "NBC Sports HD 3", "sources": [["US2", "NBC.Sports.HD.3.us2"]], "aliases": ["NBC.Sports.HD.3.us2"]},
    "NBC.Sports.Bay.Area.Outer.Market.us": {"display": "NBC Sports Bay Area Outer Market", "sources": [["US2", "NBC.Sports.Bay.Area.Outer.Market.us2"]], "aliases": ["NBC.Sports.Bay.Area.Outer.Market.us2"]},
    "NBC.Sports.Bay.Area.Plus.us": {"display": "NBC Sports Bay Area Plus", "sources": [["US2", "NBC.Sports.Bay.Area.Plus.us2"]], "aliases": ["NBC.Sports.Bay.Area.Plus.us2"]},
    "NBC.Sports.Bay.Area.us": {"display": "NBC Sports Bay Area", "sources": [["US2", "NBC.Sports.Bay.Area.HD.us2"]], "aliases": ["NBC.Sports.Bay.Area.HD.us2"]},
    "NBC.Sports.Boston.Outer.Market.us": {"display": "NBC Sports Boston Outer Market", "sources": [["US2", "NBC.Sports.Boston.Outer.Market.us2"]], "aliases": ["NBC.Sports.Boston.Outer.Market.us2"]},
    "NBC.Sports.Boston.us": {"display": "NBC Sports Boston", "sources": [["US2", "NBC.Sports.Boston.HD.us2"]], "aliases": ["NBC.Sports.Boston.HD.us2"]},
    "NBC.Sports.California.Outer.Market.us": {"display": "NBC Sports California Outer Market", "sources": [["US2", "NBC.Sports.California.Outer.Market.us2"]], "aliases": ["NBC.Sports.California.Outer.Market.us2"]},
    "NBC.Sports.California.Plus.3.us": {"display": "NBC Sports California Plus 3", "sources": [["US2", "NBC.Sports.California.Plus.3.us2"]], "aliases": ["NBC.Sports.California.Plus.3.us2"]},
    "NBC.Sports.California.Plus.us": {"display": "NBC Sports California Plus", "sources": [["US2", "NBC.Sports.California.Plus.us2"]], "aliases": ["NBC.Sports.California.Plus.us2"]},
    "NBC.Sports.California.us": {"display": "NBC Sports California", "sources": [["US2", "NBC.Sports.California.SAT.us2"]], "aliases": ["NBC.Sports.California.SAT.us2"]},
    "NBC.Sports.NOW.us": {"display": "NBC Sports Now", "sources": [["US2", "NBC.Sports.Now.us2"], ["PEACOCK1", "[PK22].NBC.Sports.NOW.PEACOCK"], ["PLEX1", "plex.tv.NBC.Sports.NOW.plex"]], "aliases": ["NBC.Sports.Now.us2", "[PK22].NBC.Sports.NOW.PEACOCK", "plex.tv.NBC.Sports.NOW.plex"]},
    "NBC.Sports.Northwest.us": {"display": "NBC Sports Northwest Streaming", "sources": [["US2", "NBC.Sports.Northwest.Streaming.us2"]], "aliases": ["NBC.Sports.Northwest.Streaming.us2"]},
    "NBC.Sports.Philadelphia.Plus.us": {"display": "NBC Sports Philadelphia Plus", "sources": [["US2", "NBC.Sports.Philadelphia.Plus.us2"]], "aliases": ["NBC.Sports.Philadelphia.Plus.us2"]},
    "NBC.Sports.Philadelphia.us": {"display": "NBC Sports Philadelphia", "sources": [["US2", "NBC.Sports.Philadelphia.HD.us2"]], "aliases": ["NBC.Sports.Philadelphia.HD.us2"]},
    "NBC.Sports.us": {"display": "NBC Sports", "sources": [["US2", "NBC.Sports.4K.us2"]], "aliases": ["NBC.Sports.4K.us2"]},
    "NBC.True.CRMZ.us": {"display": "NBC True CRMZ", "sources": [["US2", "NBC.True.CRMZ.us2"], ["US_LOCALS1", "KPMF-LD.us_locals1"], ["US_LOCALS1", "W28EU-D.us_locals1"], ["US_LOCALS1", "K07AAI-D.us_locals1"]], "aliases": ["K07AAI-D.us_locals1", "KPMF-LD.us_locals1", "NBC.True.CRMZ.us2", "W28EU-D.us_locals1"]},
    "NBC.West.us": {"display": "NBC (West)", "sources": [["US2", "NBC.West.Stream.us2"]], "aliases": ["NBC.West.Stream.us2"]},
    "NBC.us": {"display": "NBC", "sources": [["US2", "NBC.East.Stream.us2"]], "aliases": ["NBC.East.Stream.us2"]},
    "NECN.New.England.Cable.News.us": {"display": "NECN New England Cable News", "sources": [["US2", "NECN.New.England.Cable.News.us2"]], "aliases": ["NECN.New.England.Cable.News.us2"]},
    "NESN.Plus.us": {"display": "NESN+ (New England Sports Network Plus)", "sources": [["US2", "NESN+.New.England.Sports.Network.Plus.us2"]], "aliases": ["NESN+.New.England.Sports.Network.Plus.us2"]},
    "NFL.Arizona.Cardinals.us": {"display": "NFL - Arizona Cardinals", "sources": [["US_SPORTS1", "NFL-ArizonaCardinals.us"]], "aliases": ["NFL-ArizonaCardinals.us"]},
    "NFL.Atlanta.Falcons.us": {"display": "NFL - Atlanta Falcons", "sources": [["US_SPORTS1", "NFL-AtlantaFalcons.us"]], "aliases": ["NFL-AtlantaFalcons.us"]},
    "NFL.Baltimore.Ravens.us": {"display": "NFL - Baltimore Ravens", "sources": [["US_SPORTS1", "NFL-BaltimoreRavens.us"]], "aliases": ["NFL-BaltimoreRavens.us"]},
    "NFL.Buffalo.Bills.us": {"display": "NFL - Buffalo Bills", "sources": [["US_SPORTS1", "NFL-BuffaloBills.us"]], "aliases": ["NFL-BuffaloBills.us"]},
    "NFL.Carolina.Panthers.us": {"display": "NFL - Carolina Panthers", "sources": [["US_SPORTS1", "NFL-CarolinaPanthers.us"]], "aliases": ["NFL-CarolinaPanthers.us"]},
    "NFL.Chicago.Bears.us": {"display": "NFL - Chicago Bears", "sources": [["US_SPORTS1", "NFL-ChicagoBears.us"]], "aliases": ["NFL-ChicagoBears.us"]},
    "NFL.Cincinnati.Bengals.us": {"display": "NFL - Cincinnati Bengals", "sources": [["US_SPORTS1", "NFL-CincinnatiBengals.us"]], "aliases": ["NFL-CincinnatiBengals.us"]},
    "NFL.Cleveland.Browns.us": {"display": "NFL - Cleveland Browns", "sources": [["US_SPORTS1", "NFL-ClevelandBrowns.us"]], "aliases": ["NFL-ClevelandBrowns.us"]},
    "NFL.Dallas.Cowboys.us": {"display": "NFL - Dallas Cowboys", "sources": [["US_SPORTS1", "NFL-DallasCowboys.us"]], "aliases": ["NFL-DallasCowboys.us"]},
    "NFL.Denver.Broncos.us": {"display": "NFL - Denver Broncos", "sources": [["US_SPORTS1", "NFL-DenverBroncos.us"]], "aliases": ["NFL-DenverBroncos.us"]},
    "NFL.Detroit.Lions.us": {"display": "NFL - Detroit Lions", "sources": [["US_SPORTS1", "NFL-DetroitLions.us"]], "aliases": ["NFL-DetroitLions.us"]},
    "NFL.Green.Bay.Packers.us": {"display": "NFL - Green Bay Packers", "sources": [["US_SPORTS1", "NFL-GreenBayPackers.us"]], "aliases": ["NFL-GreenBayPackers.us"]},
    "NFL.Houston.Texans.us": {"display": "NFL - Houston Texans", "sources": [["US_SPORTS1", "NFL-HoustonTexans.us"]], "aliases": ["NFL-HoustonTexans.us"]},
    "NFL.Indianapolis.Colts.us": {"display": "NFL - Indianapolis Colts", "sources": [["US_SPORTS1", "NFL-IndianapolisColts.us"]], "aliases": ["NFL-IndianapolisColts.us"]},
    "NFL.Jacksonville.Jaguars.us": {"display": "NFL - Jacksonville Jaguars", "sources": [["US_SPORTS1", "NFL-JacksonvilleJaguars.us"]], "aliases": ["NFL-JacksonvilleJaguars.us"]},
    "NFL.Kansas.City.Chiefs.us": {"display": "NFL - Kansas City Chiefs", "sources": [["US_SPORTS1", "NFL-KansasCityChiefs.us"]], "aliases": ["NFL-KansasCityChiefs.us"]},
    "NFL.Las.Vegas.Raiders.us": {"display": "NFL - Las Vegas Raiders", "sources": [["US_SPORTS1", "NFL-LasVegasRaiders.us"]], "aliases": ["NFL-LasVegasRaiders.us"]},
    "NFL.Los.Angeles.Chargers.us": {"display": "NFL - Los Angeles Chargers", "sources": [["US_SPORTS1", "NFL-LosAngelesChargers.us"]], "aliases": ["NFL-LosAngelesChargers.us"]},
    "NFL.Los.Angeles.Rams.us": {"display": "NFL - Los Angeles Rams", "sources": [["US_SPORTS1", "NFL-LosAngelesRams.us"]], "aliases": ["NFL-LosAngelesRams.us"]},
    "NFL.Miami.Dolphins.us": {"display": "NFL - Miami Dolphins", "sources": [["US_SPORTS1", "NFL-MiamiDolphins.us"]], "aliases": ["NFL-MiamiDolphins.us"]},
    "NFL.Minnesota.Vikings.us": {"display": "NFL - Minnesota Vikings", "sources": [["US_SPORTS1", "NFL-MinnesotaVikings.us"]], "aliases": ["NFL-MinnesotaVikings.us"]},
    "NFL.Network.us": {"display": "NFL Network", "sources": [["US2", "NFL.Network.HD.us2"]], "aliases": ["NFL.Network.HD.us2"]},
    "NFL.New.England.Patriots.us": {"display": "NFL - New England Patriots", "sources": [["US_SPORTS1", "NFL-NewEnglandPatriots.us"]], "aliases": ["NFL-NewEnglandPatriots.us"]},
    "NFL.New.Orleans.Saints.us": {"display": "NFL - New Orleans Saints", "sources": [["US_SPORTS1", "NFL-NewOrleansSaints.us"]], "aliases": ["NFL-NewOrleansSaints.us"]},
    "NFL.New.York.Giants.us": {"display": "NFL - New York Giants", "sources": [["US_SPORTS1", "NFL-NewYorkGiants.us"]], "aliases": ["NFL-NewYorkGiants.us"]},
    "NFL.New.York.Jets.us": {"display": "NFL - New York Jets", "sources": [["US_SPORTS1", "NFL-NewYorkJets.us"]], "aliases": ["NFL-NewYorkJets.us"]},
    "NFL.Philadelphia.Eagles.us": {"display": "NFL - Philadelphia Eagles", "sources": [["US_SPORTS1", "NFL-PhiladelphiaEagles.us"]], "aliases": ["NFL-PhiladelphiaEagles.us"]},
    "NFL.Pittsburgh.Steelers.us": {"display": "NFL - Pittsburgh Steelers", "sources": [["US_SPORTS1", "NFL-PittsburghSteelers.us"]], "aliases": ["NFL-PittsburghSteelers.us"]},
    "NFL.RedZone.us": {"display": "NFL RedZone", "sources": [["US2", "NFL.RedZone.HD.us2"]], "aliases": ["NFL.RedZone.HD.us2"]},
    "NFL.San.Francisco.49.ers.us": {"display": "NFL - San Francisco 49ers", "sources": [["US_SPORTS1", "NFL-SanFrancisco49ers.us"]], "aliases": ["NFL-SanFrancisco49ers.us"]},
    "NFL.Seattle.Seahawks.us": {"display": "NFL - Seattle Seahawks", "sources": [["US_SPORTS1", "NFL-SeattleSeahawks.us"]], "aliases": ["NFL-SeattleSeahawks.us"]},
    "NFL.Tampa.Bay.Buccaneers.us": {"display": "NFL - Tampa Bay Buccaneers", "sources": [["US_SPORTS1", "NFL-TampaBayBuccaneers.us"]], "aliases": ["NFL-TampaBayBuccaneers.us"]},
    "NFL.Tennessee.Titans.us": {"display": "NFL - Tennessee Titans", "sources": [["US_SPORTS1", "NFL-TennesseeTitans.us"]], "aliases": ["NFL-TennesseeTitans.us"]},
    "NFL.Washington.Commanders.us": {"display": "NFL - Washington Commanders", "sources": [["US_SPORTS1", "NFL-WashingtonCommanders.us"]], "aliases": ["NFL-WashingtonCommanders.us"]},
    "NHK.1.us": {"display": "NHK 1", "sources": [["US2", "NHK.1.HD.us2"]], "aliases": ["NHK.1.HD.us2"]},
    "NHK.World.TV.us": {"display": "NHK World TV", "sources": [["US2", "NHK.World.TV.us2"]], "aliases": ["NHK.World.TV.us2"]},
    "NHL.Anaheim.Ducks.us": {"display": "NHL - Anaheim Ducks", "sources": [["US_SPORTS1", "NHL-AnaheimDucks.us"]], "aliases": ["NHL-AnaheimDucks.us"]},
    "NHL.Boston.Bruins.us": {"display": "NHL - Boston Bruins", "sources": [["US_SPORTS1", "NHL-BostonBruins.us"]], "aliases": ["NHL-BostonBruins.us"]},
    "NHL.Buffalo.Sabres.us": {"display": "NHL - Buffalo Sabres", "sources": [["US_SPORTS1", "NHL-BuffaloSabres.us"]], "aliases": ["NHL-BuffaloSabres.us"]},
    "NHL.Calgary.Flames.us": {"display": "NHL - Calgary Flames", "sources": [["US_SPORTS1", "NHL-CalgaryFlames.us"]], "aliases": ["NHL-CalgaryFlames.us"]},
    "NHL.Carolina.Hurricanes.us": {"display": "NHL - Carolina Hurricanes", "sources": [["US_SPORTS1", "NHL-CarolinaHurricanes.us"]], "aliases": ["NHL-CarolinaHurricanes.us"]},
    "NHL.Chicago.Blackhawks.us": {"display": "NHL - Chicago Blackhawks", "sources": [["US_SPORTS1", "NHL-ChicagoBlackhawks.us"]], "aliases": ["NHL-ChicagoBlackhawks.us"]},
    "NHL.Colorado.Avalanche.us": {"display": "NHL - Colorado Avalanche", "sources": [["US_SPORTS1", "NHL-ColoradoAvalanche.us"]], "aliases": ["NHL-ColoradoAvalanche.us"]},
    "NHL.Columbus.Blue.Jackets.us": {"display": "NHL - Columbus Blue Jackets", "sources": [["US_SPORTS1", "NHL-ColumbusBlueJackets.us"]], "aliases": ["NHL-ColumbusBlueJackets.us"]},
    "NHL.Dallas.Stars.us": {"display": "NHL - Dallas Stars", "sources": [["US_SPORTS1", "NHL-DallasStars.us"]], "aliases": ["NHL-DallasStars.us"]},
    "NHL.Detroit.Red.Wings.us": {"display": "NHL - Detroit Red Wings", "sources": [["US_SPORTS1", "NHL-DetroitRedWings.us"]], "aliases": ["NHL-DetroitRedWings.us"]},
    "NHL.Edmonton.Oilers.us": {"display": "NHL - Edmonton Oilers", "sources": [["US_SPORTS1", "NHL-EdmontonOilers.us"]], "aliases": ["NHL-EdmontonOilers.us"]},
    "NHL.Florida.Panthers.us": {"display": "NHL - Florida Panthers", "sources": [["US_SPORTS1", "NHL-FloridaPanthers.us"]], "aliases": ["NHL-FloridaPanthers.us"]},
    "NHL.Los.Angeles.Kings.us": {"display": "NHL - Los Angeles Kings", "sources": [["US_SPORTS1", "NHL-LosAngelesKings.us"]], "aliases": ["NHL-LosAngelesKings.us"]},
    "NHL.Minnesota.Wild.us": {"display": "NHL - Minnesota Wild", "sources": [["US_SPORTS1", "NHL-MinnesotaWild.us"]], "aliases": ["NHL-MinnesotaWild.us"]},
    "NHL.Montreal.Canadiens.us": {"display": "NHL - Montreal Canadiens", "sources": [["US_SPORTS1", "NHL-MontrealCanadiens.us"]], "aliases": ["NHL-MontrealCanadiens.us"]},
    "NHL.Nashville.Predators.us": {"display": "NHL - Nashville Predators", "sources": [["US_SPORTS1", "NHL-NashvillePredators.us"]], "aliases": ["NHL-NashvillePredators.us"]},
    "NHL.Network.us": {"display": "NHL Network", "sources": [["US2", "NHL.Network.HD.us2"]], "aliases": ["NHL.Network.HD.us2"]},
    "NHL.New.Jersey.Devils.us": {"display": "NHL - New Jersey Devils", "sources": [["US_SPORTS1", "NHL-NewJerseyDevils.us"]], "aliases": ["NHL-NewJerseyDevils.us"]},
    "NHL.New.York.Islanders.us": {"display": "NHL - New York Islanders", "sources": [["US_SPORTS1", "NHL-NewYorkIslanders.us"]], "aliases": ["NHL-NewYorkIslanders.us"]},
    "NHL.New.York.Rangers.us": {"display": "NHL - New York Rangers", "sources": [["US_SPORTS1", "NHL-NewYorkRangers.us"]], "aliases": ["NHL-NewYorkRangers.us"]},
    "NHL.Ottawa.Senators.us": {"display": "NHL - Ottawa Senators", "sources": [["US_SPORTS1", "NHL-OttawaSenators.us"]], "aliases": ["NHL-OttawaSenators.us"]},
    "NHL.Philadelphia.Flyers.us": {"display": "NHL - Philadelphia Flyers", "sources": [["US_SPORTS1", "NHL-PhiladelphiaFlyers.us"]], "aliases": ["NHL-PhiladelphiaFlyers.us"]},
    "NHL.Pittsburgh.Penguins.us": {"display": "NHL - Pittsburgh Penguins", "sources": [["US_SPORTS1", "NHL-PittsburghPenguins.us"]], "aliases": ["NHL-PittsburghPenguins.us"]},
    "NHL.San.Jose.Sharks.us": {"display": "NHL - San Jose Sharks", "sources": [["US_SPORTS1", "NHL-SanJoseSharks.us"]], "aliases": ["NHL-SanJoseSharks.us"]},
    "NHL.Seattle.Kraken.us": {"display": "NHL - Seattle Kraken", "sources": [["US_SPORTS1", "NHL-SeattleKraken.us"]], "aliases": ["NHL-SeattleKraken.us"]},
    "NHL.St.Louis.Blues.us": {"display": "NHL - St. Louis Blues", "sources": [["US_SPORTS1", "NHL-St.LouisBlues.us"]], "aliases": ["NHL-St.LouisBlues.us"]},
    "NHL.Tampa.Bay.Lightning.us": {"display": "NHL - Tampa Bay Lightning", "sources": [["US_SPORTS1", "NHL-TampaBayLightning.us"]], "aliases": ["NHL-TampaBayLightning.us"]},
    "NHL.Toronto.Maple.Leafs.us": {"display": "NHL - Toronto Maple Leafs", "sources": [["US_SPORTS1", "NHL-TorontoMapleLeafs.us"]], "aliases": ["NHL-TorontoMapleLeafs.us"]},
    "NHL.Utah.Mammoth.us": {"display": "NHL - Utah Mammoth", "sources": [["US_SPORTS1", "NHL-UtahMammoth.us"]], "aliases": ["NHL-UtahMammoth.us"]},
    "NHL.Vancouver.Canucks.us": {"display": "NHL - Vancouver Canucks", "sources": [["US_SPORTS1", "NHL-VancouverCanucks.us"]], "aliases": ["NHL-VancouverCanucks.us"]},
    "NHL.Vegas.Golden.Knights.us": {"display": "NHL - Vegas Golden Knights", "sources": [["US_SPORTS1", "NHL-VegasGoldenKnights.us"]], "aliases": ["NHL-VegasGoldenKnights.us"]},
    "NHL.Washington.Capitals.us": {"display": "NHL - Washington Capitals", "sources": [["US_SPORTS1", "NHL-WashingtonCapitals.us"]], "aliases": ["NHL-WashingtonCapitals.us"]},
    "NHL.Winnipeg.Jets.us": {"display": "NHL - Winnipeg Jets", "sources": [["US_SPORTS1", "NHL-WinnipegJets.us"]], "aliases": ["NHL-WinnipegJets.us"]},
    "NPlus.Foro.us": {"display": "N+ Foro", "sources": [["US2", "N+.Foro.us2"]], "aliases": ["N+.Foro.us2"]},
    "NRB.TV.us": {"display": "NRB TV", "sources": [["US2", "NRB.TV.us2"], ["US_LOCALS1", "KHWB-LD.us_locals1"]], "aliases": ["KHWB-LD.us_locals1", "NRB.TV.us2"]},
    "NTN24.us": {"display": "NTN24", "sources": [["US2", "NTN24.us2"]], "aliases": ["NTN24.us2"]},
    "Nat.Geo.Mundo.us": {"display": "Nat Geo Mundo", "sources": [["US2", "Nat.Geo.Mundo.us2"]], "aliases": ["Nat.Geo.Mundo.us2"]},
    "Nat.Geo.Wild.us": {"display": "Nat Geo Wild", "sources": [["US2", "National.Geographic.Wild.HD.us2"]], "aliases": ["National.Geographic.Wild.HD.us2"]},
    "National.Geographic.West.us": {"display": "National Geographic (West)", "sources": [["US2", "National.Geographic.HD.(Pacific).us2"]], "aliases": ["National.Geographic.HD.(Pacific).us2"]},
    "National.Geographic.us": {"display": "National Geographic", "sources": [["US2", "National.Geographic.HD.us2"]], "aliases": ["National.Geographic.HD.us2"]},
    "New.England.Sports.Network.us": {"display": "New England Sports Network", "sources": [["US2", "New.England.Sports.Network.HD.us2"]], "aliases": ["New.England.Sports.Network.HD.us2"]},
    "News.12.Bronx.us": {"display": "News 12 Bronx", "sources": [["US2", "News.12.Bronx.us2"]], "aliases": ["News.12.Bronx.us2"]},
    "News.12.Brooklyn.us": {"display": "News 12 Brooklyn", "sources": [["US2", "News.12.Brooklyn.us2"]], "aliases": ["News.12.Brooklyn.us2"]},
    "News.12.Connecticut.us": {"display": "News 12 Connecticut", "sources": [["US2", "News.12.Connecticut.us2"]], "aliases": ["News.12.Connecticut.us2"]},
    "News.12.Hudson.Valley.us": {"display": "News 12 Hudson Valley", "sources": [["US2", "News.12.Hudson.Valley.us2"]], "aliases": ["News.12.Hudson.Valley.us2"]},
    "News.12.Long.Island.us": {"display": "News 12 Long Island", "sources": [["US2", "News.12.Long.Island.us2"]], "aliases": ["News.12.Long.Island.us2"]},
    "News.12.New.Jersey.us": {"display": "News 12 New Jersey", "sources": [["US2", "News.12.New.Jersey.us2"]], "aliases": ["News.12.New.Jersey.us2"]},
    "News.12.Westchester.us": {"display": "News 12 Westchester", "sources": [["US2", "News.12.Westchester.us2"]], "aliases": ["News.12.Westchester.us2"]},
    "NewsNation.us": {"display": "NewsNation", "sources": [["US2", "NewsNation.us2"]], "aliases": ["NewsNation.us2"]},
    "Newsmax.us": {"display": "Newsmax TV", "sources": [["US2", "Newsmax.TV.HD.us2"], ["US_LOCALS1", "WEQT-LD.us_locals1"], ["AUDACY1", "Newsmax.us"]], "aliases": ["Newsmax.TV.HD.us2", "WEQT-LD.us_locals1"]},
    "Next.Level.Sports.us": {"display": "Next Level Sports", "sources": [["US2", "Next.Level.Sports.HD.us2"]], "aliases": ["Next.Level.Sports.HD.us2"]},
    "Nick.Jr.us": {"display": "Nick Jr", "sources": [["US2", "Nick.Jr.HD.us2"]], "aliases": ["Nick.Jr.HD.us2"]},
    "Nick.Music.us": {"display": "Nick Music", "sources": [["US2", "Nick.Music.us2"]], "aliases": ["Nick.Music.us2"]},
    "Nickelodeon.West.us": {"display": "Nickelodeon (West)", "sources": [["US2", "Nickelodeon.(Pacific).us2"]], "aliases": ["Nickelodeon.(Pacific).us2"]},
    "Nickelodeon.us": {"display": "Nickelodeon", "sources": [["US2", "Nickelodeon.HD.us2"]], "aliases": ["Nickelodeon.HD.us2"]},
    "Nicktoons.us": {"display": "Nicktoons", "sources": [["US2", "Nicktoons.us2"]], "aliases": ["Nicktoons.us2"]},
    "Nippon.TV.Channel.us": {"display": "Nippon TV Channel", "sources": [["US2", "Nippon.TV.Channel.us2"]], "aliases": ["Nippon.TV.Channel.us2"]},
    "Nosey.on.Peacock.us": {"display": "Nosey on Peacock", "sources": [["US2", "Nosey.on.Peacock.us2"]], "aliases": ["Nosey.on.Peacock.us2"]},
    "Nuestra.Tele.Internacional.us": {"display": "Nuestra Tele Internacional", "sources": [["US2", "Nuestra.Tele.Internacional.us2"]], "aliases": ["Nuestra.Tele.Internacional.us2"]},
    "Nuestra.Vision.us": {"display": "Nuestra Visión", "sources": [["US2", "Nuestra.Visión.us2"], ["US_LOCALS1", "KJEO-LD.us_locals1"], ["US_LOCALS1", "KSDY-LD.us_locals1"], ["US_LOCALS1", "KDVD-LD.us_locals1"], ["US_LOCALS1", "KBPX-LD.us_locals1"]], "aliases": ["KBPX-LD.us_locals1", "KDVD-LD.us_locals1", "KJEO-LD.us_locals1", "KSDY-LD.us_locals1", "Nuestra.Visión.us2"]},
    "Nueva.us": {"display": "Nueva Vida TV", "sources": [["US_LOCALS1", "Nueva.Vida.TV.us_locals1"], ["US_LOCALS1", "WUJA-DT.us_locals1"]], "aliases": ["Nueva.Vida.TV.us_locals1", "WUJA-DT.us_locals1"]},
    "OAN.us": {"display": "OAN (One America News Network)", "sources": [["US2", "One.America.News.Network.HD.us2"]], "aliases": ["One.America.News.Network.HD.us2"]},
    "OMNI1.ca": {"display": "OMNI1", "sources": [["US_LOCALS1", "OMNI1.HD.us_locals1"]], "aliases": ["OMNI1.HD.us_locals1"]},
    "OMNI2.ca": {"display": "OMNI2", "sources": [["US_LOCALS1", "OMNI2.HD.us_locals1"]], "aliases": ["OMNI2.HD.us_locals1"]},
    "OPM.TV.us": {"display": "OPM TV", "sources": [["US2", "OPM.TV.us2"]], "aliases": ["OPM.TV.us2"]},
    "OWN.us": {"display": "OWN (Oprah Winfrey Network)", "sources": [["US2", "Oprah.Winfrey.Network.HD.us2"]], "aliases": ["Oprah.Winfrey.Network.HD.us2"]},
    "Oferta.TV.us": {"display": "Oferta TV", "sources": [["US2", "Oferta.TV.us2"]], "aliases": ["Oferta.TV.us2"]},
    "Once.us": {"display": "Once", "sources": [["US2", "Once.us2"]], "aliases": ["Once.us2"]},
    "Oprah.Winfrey.Network.A.us": {"display": "Oprah Winfrey Network (Pacific A Feed)", "sources": [["US2", "Oprah.Winfrey.Network.(Pacific.A.Feed).us2"]], "aliases": ["Oprah.Winfrey.Network.(Pacific.A.Feed).us2"]},
    "Origin.Sports.us": {"display": "Origin Sports", "sources": [["US2", "Origin.Sports.us2"]], "aliases": ["Origin.Sports.us2"]},
    "Outdoor.America.Field.and.us": {"display": "Outdoor America Field and Stream", "sources": [["US2", "Outdoor.America.Field.and.Stream.us2"]], "aliases": ["Outdoor.America.Field.and.Stream.us2"]},
    "Outdoor.Channel.us": {"display": "Outdoor Channel", "sources": [["US2", "Outdoor.Channel.HD.us2"]], "aliases": ["Outdoor.Channel.HD.us2"]},
    "Outside.Television.us": {"display": "Outside Television", "sources": [["US2", "Outside.Television.HD.us2"]], "aliases": ["Outside.Television.HD.us2"]},
    "Ovation.us": {"display": "Ovation", "sources": [["US2", "Ovation.HD.us2"]], "aliases": ["Ovation.HD.us2"]},
    "Oxygen.us": {"display": "Oxygen True Crime", "sources": [["US2", "Oxygen.True.Crime.HD.us2"]], "aliases": ["Oxygen.True.Crime.HD.us2"]},
    "PBS.Kids.West.us": {"display": "PBS Kids (West)", "sources": [["US2", "PBS.Kids.West.Stream.us2"]], "aliases": ["PBS.Kids.West.Stream.us2"]},
    "PBS.Kids.us": {"display": "PBS Kids", "sources": [["US2", "PBS.Kids.Stream.us2"], ["US2", "PBS.KIDS.HD.us2"], ["US_LOCALS1", "WNVC-DT.us_locals1"], ["US_LOCALS1", "KUEN-DT.us_locals1"], ["US_LOCALS1", "K48LR-D.us_locals1"], ["US_LOCALS1", "K46JK-D.us_locals1"], ["US_LOCALS1", "K41LB-D.us_locals1"], ["US_LOCALS1", "K41LD-D.us_locals1"], ["US_LOCALS1", "K16BO-D.us_locals1"], ["US_LOCALS1", "K30JN-D.us_locals1"], ["US_LOCALS1", "K40KP-D.us_locals1"], ["US_LOCALS1", "K31KP-D.us_locals1"], ["US_LOCALS1", "K19LV-D.us_locals1"], ["US_LOCALS1", "K22DM-D.us_locals1"], ["US_LOCALS1", "K41GE-D.us_locals1"], ["US_LOCALS1", "K24FD-D.us_locals1"], ["US_LOCALS1", "K33KH-D.us_locals1"], ["US_LOCALS1", "K44EA-D.us_locals1"], ["US_LOCALS1", "K38MW-D.us_locals1"], ["US_LOCALS1", "K19ID-D.us_locals1"], ["US_LOCALS1", "K47MD-D.us_locals1"], ["US_LOCALS1", "K57KG-D.us_locals1"], ["US_LOCALS1", "K27HR-D.us_locals1"], ["US_LOCALS1", "K29IV-D.us_locals1"], ["US_LOCALS1", "K39KH-D.us_locals1"], ["US_LOCALS1", "K23DP-D.us_locals1"], ["US_LOCALS1", "K34FV-D.us_locals1"], ["US_LOCALS1", "K15IA-D.us_locals1"], ["US_LOCALS1", "K47MG-D.us_locals1"], ["US_LOCALS1", "K20DW-D.us_locals1"], ["US_LOCALS1", "K43KL-D.us_locals1"], ["US_LOCALS1", "WEDY-DT.us_locals1"], ["US_LOCALS1", "K19EW-D.us_locals1"], ["US_LOCALS1", "K46EO-D.us_locals1"], ["US_LOCALS1", "K23FT-D.us_locals1"], ["US_LOCALS1", "K15EM-D.us_locals1"], ["US_LOCALS1", "K33DO-D.us_locals1"], ["US_LOCALS1", "K21GW-D.us_locals1"], ["US_LOCALS1", "K48KS-D.us_locals1"], ["US_LOCALS1", "K49FS-D.us_locals1"], ["US_LOCALS1", "KETADT4.us_locals1"], ["US_LOCALS1", "K47JI-D.us_locals1"], ["US_LOCALS1", "K28KN-D.us_locals1"], ["US_LOCALS1", "K31EL-D.us_locals1"], ["US_LOCALS1", "K46DF-D.us_locals1"], ["US_LOCALS1", "K38LH-D.us_locals1"], ["US_LOCALS1", "K22KP-D.us_locals1"], ["US_LOCALS1", "K51KV-D.us_locals1"], ["US_LOCALS1", "K36CB-D.us_locals1"], ["US_LOCALS1", "K16IB-D.us_locals1"], ["US_LOCALS1", "K23JX-D.us_locals1"], ["US_LOCALS1", "K14OA-D.us_locals1"], ["US_LOCALS1", "K23KW-D.us_locals1"], ["US_LOCALS1", "K33KF-D.us_locals1"], ["US_LOCALS1", "K17FC-D.us_locals1"], ["US_LOCALS1", "K19IE-D.us_locals1"], ["US_LOCALS1", "K51JV-D.us_locals1"], ["US_LOCALS1", "K25LH-D.us_locals1"], ["US_LOCALS1", "K50KC-D.us_locals1"], ["US_LOCALS1", "K51JO-D.us_locals1"], ["US_LOCALS1", "K43DY-D.us_locals1"], ["US_LOCALS1", "K39HP-D.us_locals1"], ["US_LOCALS1", "K36JV-D.us_locals1"]], "aliases": ["K14OA-D.us_locals1", "K15EM-D.us_locals1", "K15IA-D.us_locals1", "K16BO-D.us_locals1", "K16IB-D.us_locals1", "K17FC-D.us_locals1", "K19EW-D.us_locals1", "K19ID-D.us_locals1", "K19IE-D.us_locals1", "K19LV-D.us_locals1", "K20DW-D.us_locals1", "K21GW-D.us_locals1", "K22DM-D.us_locals1", "K22KP-D.us_locals1", "K23DP-D.us_locals1", "K23FT-D.us_locals1", "K23JX-D.us_locals1", "K23KW-D.us_locals1", "K24FD-D.us_locals1", "K25LH-D.us_locals1", "K27HR-D.us_locals1", "K28KN-D.us_locals1", "K29IV-D.us_locals1", "K30JN-D.us_locals1", "K31EL-D.us_locals1", "K31KP-D.us_locals1", "K33DO-D.us_locals1", "K33KF-D.us_locals1", "K33KH-D.us_locals1", "K34FV-D.us_locals1", "K36CB-D.us_locals1", "K36JV-D.us_locals1", "K38LH-D.us_locals1", "K38MW-D.us_locals1", "K39HP-D.us_locals1", "K39KH-D.us_locals1", "K40KP-D.us_locals1", "K41GE-D.us_locals1", "K41LB-D.us_locals1", "K41LD-D.us_locals1", "K43DY-D.us_locals1", "K43KL-D.us_locals1", "K44EA-D.us_locals1", "K46DF-D.us_locals1", "K46EO-D.us_locals1", "K46JK-D.us_locals1", "K47JI-D.us_locals1", "K47MD-D.us_locals1", "K47MG-D.us_locals1", "K48KS-D.us_locals1", "K48LR-D.us_locals1", "K49FS-D.us_locals1", "K50KC-D.us_locals1", "K51JO-D.us_locals1", "K51JV-D.us_locals1", "K51KV-D.us_locals1", "K57KG-D.us_locals1", "KETADT4.us_locals1", "KUEN-DT.us_locals1", "PBS.KIDS.HD.us2", "PBS.Kids.Stream.us2", "WEDY-DT.us_locals1", "WNVC-DT.us_locals1"]},
    "PBS.us": {"display": "PBS", "sources": [["US2", "PBS.Stream.us2"], ["US_LOCALS1", "WPAN-DT.us_locals1"]], "aliases": ["PBS.Stream.us2", "WPAN-DT.us_locals1"]},
    "PI.KBS.World.us": {"display": "PI KBS World", "sources": [["US2", "PI.KBS.World.us2"]], "aliases": ["PI.KBS.World.us2"]},
    "Paramount.Network.us": {"display": "Paramount Network", "sources": [["US2", "Paramount.Network.HD.us2"]], "aliases": ["Paramount.Network.HD.us2"]},
    "Paramount.Plus.with.Showtime.West.us": {"display": "Paramount+ with Showtime (West)", "sources": [["US2", "Paramount+.with.Showtime.HD.(Pacific).us2"]], "aliases": ["Paramount+.with.Showtime.HD.(Pacific).us2"]},
    "Paramount.Plus.with.Showtime.us": {"display": "Paramount+ with Showtime", "sources": [["US2", "Paramount+.with.Showtime.HD.us2"]], "aliases": ["Paramount+.with.Showtime.HD.us2"]},
    "Pasiones.us": {"display": "Pasiones", "sources": [["US2", "Pasiones.TV.US.us2"]], "aliases": ["Pasiones.TV.US.us2"]},
    "Penthouse.TV.XX5.Premium.us": {"display": "Penthouse TV XX5 Premium", "sources": [["US2", "Penthouse.TV.XX5.Premium.us2"]], "aliases": ["Penthouse.TV.XX5.Premium.us2"]},
    "Peru.Magico.us": {"display": "Peru Magico", "sources": [["US2", "Peru.Magico.us2"]], "aliases": ["Peru.Magico.us2"]},
    "Pets.TV.us": {"display": "Pets TV", "sources": [["US2", "Pets.TV.HD.us2"]], "aliases": ["Pets.TV.HD.us2"]},
    "Phoenix.Info.News.us": {"display": "Phoenix Info News", "sources": [["US2", "Phoenix.Info.News.us2"]], "aliases": ["Phoenix.Info.News.us2"]},
    "Phoenix.TV.us": {"display": "Phoenix Satellite TV", "sources": [["US2", "Phoenix.Satellite.TV.us2"]], "aliases": ["Phoenix.Satellite.TV.us2"]},
    "Pinoy.Box.Office.us": {"display": "Pinoy Box Office", "sources": [["US2", "Pinoy.Box.Office.us2"]], "aliases": ["Pinoy.Box.Office.us2"]},
    "PixL.us": {"display": "PixL", "sources": [["US2", "PixL.us2"]], "aliases": ["PixL.us2"]},
    "Playboy.En.Espanol.us": {"display": "Playboy En Español", "sources": [["US2", "Playboy.En.Español.us2"]], "aliases": ["Playboy.En.Español.us2"]},
    "Playboy.us": {"display": "Playboy", "sources": [["US2", "Playboy.HD.us2"], ["US2", "Playboy.Premium.HD.us2"], ["US2", "Playboy.TV.us2"]], "aliases": ["Playboy.HD.us2", "Playboy.Premium.HD.us2", "Playboy.TV.us2"]},
    "Plus.Movies.us": {"display": "Plus Movies", "sources": [["US2", "Plus.Movies.us2"]], "aliases": ["Plus.Movies.us2"]},
    "Pop.TV.us": {"display": "Pop TV", "sources": [["US2", "POP.HD.us2"]], "aliases": ["POP.HD.us2"]},
    "Positiv.TV.us": {"display": "Positiv TV", "sources": [["US2", "Positiv.TV.us2"]], "aliases": ["Positiv.TV.us2"]},
    "Prime.Movies.us": {"display": "Prime Movies", "sources": [["US2", "Prime.Movies.us2"]], "aliases": ["Prime.Movies.us2"]},
    "Prime.Revenue.Frontier.us": {"display": "Prime Revenue Frontier", "sources": [["US2", "Prime.Revenue.Frontier.us2"]], "aliases": ["Prime.Revenue.Frontier.us2"]},
    "Pure.Flix.TV.us": {"display": "Pure Flix TV", "sources": [["US2", "Pure.Flix.TV.us2"]], "aliases": ["Pure.Flix.TV.us2"]},
    "Pursuit.Channel.us": {"display": "Pursuit Channel", "sources": [["US2", "Pursuit.Channel.us2"], ["US_LOCALS1", "K44JP-D.us_locals1"], ["US_LOCALS1", "K30HJ-D.us_locals1"]], "aliases": ["K30HJ-D.us_locals1", "K44JP-D.us_locals1", "Pursuit.Channel.us2"]},
    "QVC.us": {"display": "QVC", "sources": [["US2", "QVC.HD.us2"], ["US_LOCALS1", "KISA-LD.us_locals1"], ["US_LOCALS1", "KNMQ-LD.us_locals1"]], "aliases": ["KISA-LD.us_locals1", "KNMQ-LD.us_locals1", "QVC.HD.us2"]},
    "QVC2.us": {"display": "QVC2", "sources": [["US2", "QVC2.us2"]], "aliases": ["QVC2.us2"]},
    "QVC3.us": {"display": "QVC3", "sources": [["US2", "QVC3.us2"]], "aliases": ["QVC3.us2"]},
    "Quest.us": {"display": "Quest", "sources": [["US2", "Quest.us2"]], "aliases": ["Quest.us2"]},
    "RACER.Network.us": {"display": "RACER Network", "sources": [["US2", "RACER.Network.HD.us2"]], "aliases": ["RACER.Network.HD.us2"]},
    "RETRO.us": {"display": "RETRO", "sources": [["US2", "RetroPlex.HD.us2"], ["US2", "RETRO.us2"]], "aliases": ["RETRO.us2", "RetroPlex.HD.us2"]},
    "RFD.TV.us": {"display": "RFD-TV", "sources": [["US2", "RFD.TV.HD.us2"]], "aliases": ["RFD.TV.HD.us2"]},
    "ROAR.TV.us": {"display": "ROAR TV", "sources": [["US2", "ROAR.TV.us2"], ["US_LOCALS1", "WVAH-DT.us_locals1"], ["US_LOCALS1", "WWMB-DT.us_locals1"], ["US_LOCALS1", "WYDO-DT.us_locals1"], ["US_LOCALS1", "WEYI-DT.us_locals1"], ["US_LOCALS1", "WAZH-CD.us_locals1"], ["US_LOCALS1", "WDCO-CD.us_locals1"], ["US_LOCALS1", "WTVH-DT.us_locals1"], ["US_LOCALS1", "WUTB-DT.us_locals1"], ["US_LOCALS1", "WAZF-CD.us_locals1"], ["US_LOCALS1", "WNAB-DT.us_locals1"], ["US_LOCALS1", "WSJV-DT.us_locals1"], ["US_LOCALS1", "KFXA-DT.us_locals1"], ["US_LOCALS1", "WMYA-DT.us_locals1"], ["US_LOCALS1", "KTES-LD.us_locals1"], ["US_LOCALS1", "KXVO-DT.us_locals1"], ["US_LOCALS1", "WWHB-CD.us_locals1"], ["US_LOCALS1", "KOKI-DT.us_locals1"], ["US_LOCALS1", "WPMI-DT.us_locals1"], ["US_LOCALS1", "WNBW-DT.us_locals1"], ["US_LOCALS1", "KBTV-DT.us_locals1"], ["US_LOCALS1", "WPFO-DT.us_locals1"], ["US_LOCALS1", "WLNE-DT.us_locals1"]], "aliases": ["KBTV-DT.us_locals1", "KFXA-DT.us_locals1", "KOKI-DT.us_locals1", "KTES-LD.us_locals1", "KXVO-DT.us_locals1", "ROAR.TV.us2", "WAZF-CD.us_locals1", "WAZH-CD.us_locals1", "WDCO-CD.us_locals1", "WEYI-DT.us_locals1", "WLNE-DT.us_locals1", "WMYA-DT.us_locals1", "WNAB-DT.us_locals1", "WNBW-DT.us_locals1", "WPFO-DT.us_locals1", "WPMI-DT.us_locals1", "WSJV-DT.us_locals1", "WTVH-DT.us_locals1", "WUTB-DT.us_locals1", "WVAH-DT.us_locals1", "WWHB-CD.us_locals1", "WWMB-DT.us_locals1", "WYDO-DT.us_locals1"]},
    "RTV.International.us": {"display": "RTV International", "sources": [["US2", "RTV.International.us2"]], "aliases": ["RTV.International.us2"]},
    "Rai.Italia.us": {"display": "Rai Italia", "sources": [["US2", "Rai.Italia.us2"]], "aliases": ["Rai.Italia.us2"]},
    "Rai.News.24.us": {"display": "Rai News 24", "sources": [["US2", "Rai.News.24.us2"]], "aliases": ["Rai.News.24.us2"]},
    "Rai.Premium.us": {"display": "Rai Premium", "sources": [["US2", "Rai.Premium.us2"]], "aliases": ["Rai.Premium.us2"]},
    "Rai.Radio.1.us": {"display": "Rai Radio 1", "sources": [["US2", "Rai.Radio.1.us2"]], "aliases": ["Rai.Radio.1.us2"]},
    "Real.America.s.Voice.us": {"display": "Real Americas Voice", "sources": [["US2", "Real.Americas.Voice.us2"]], "aliases": ["Real.Americas.Voice.us2"]},
    "Real.Madrid.us": {"display": "Real Madrid", "sources": [["US2", "Real.Madrid.us2"]], "aliases": ["Real.Madrid.us2"]},
    "Reality.Kings.TV.us": {"display": "Reality Kings TV", "sources": [["US2", "Reality.Kings.TV.us2"]], "aliases": ["Reality.Kings.TV.us2"]},
    "Recipe.TV.us": {"display": "Recipe TV", "sources": [["US2", "Recipe.TV.HD.us2"]], "aliases": ["Recipe.TV.HD.us2"]},
    "Rede.Globo.TV.Internacional.us": {"display": "Rede Globo TV Internacional", "sources": [["US2", "Rede.Globo.TV.Internacional.us2"]], "aliases": ["Rede.Globo.TV.Internacional.us2"]},
    "ReelzChannel.us": {"display": "ReelzChannel", "sources": [["US2", "ReelzChannel.HD.us2"]], "aliases": ["ReelzChannel.HD.us2"]},
    "RevN.us": {"display": "RevN", "sources": [["US2", "RevN.us2"]], "aliases": ["RevN.us2"]},
    "Revolt.us": {"display": "Revolt", "sources": [["US2", "Revolt.HD.us2"]], "aliases": ["Revolt.HD.us2"]},
    "Rewind.TV.us": {"display": "Rewind TV", "sources": [["US2", "Rewind.TV.us2"]], "aliases": ["Rewind.TV.us2"]},
    "Rewind.us": {"display": "Rewind", "sources": [["US2", "Rewind.HD.us2"]], "aliases": ["Rewind.HD.us2"]},
    "Right.Now.TV.us": {"display": "Right Now TV", "sources": [["US2", "Right.Now.TV.us2"]], "aliases": ["Right.Now.TV.us2"]},
    "Ryz.Sports.Network.us": {"display": "Ryz Sports Network", "sources": [["US2", "Ryz.Sports.Network.us2"]], "aliases": ["Ryz.Sports.Network.us2"]},
    "S-channel.us": {"display": "S-channel", "sources": [["US2", "S-channel.us2"]], "aliases": ["S-channel.us2"]},
    "SBS.Plus.us": {"display": "SBS Plus", "sources": [["US2", "SBS.Plus.us2"]], "aliases": ["SBS.Plus.us2"]},
    "SBS.TV.Korea.us": {"display": "SBS TV Korea", "sources": [["US2", "SBS.TV.Korea.us2"], ["US2", "SBS.HD.us2"]], "aliases": ["SBS.HD.us2", "SBS.TV.Korea.us2"]},
    "SEC.Network.us": {"display": "SEC Network", "sources": [["US2", "SEC.Network.HD.us2"]], "aliases": ["SEC.Network.HD.us2"]},
    "SHOPnow.us": {"display": "SHOPnow", "sources": [["US2", "SHOPnow.us2"]], "aliases": ["SHOPnow.us2"]},
    "SHOxBET.us": {"display": "SHO×BET", "sources": [["US2", "SHO.x.BET.HD.us2"]], "aliases": ["SHO.x.BET.HD.us2"]},
    "SNY.us": {"display": "SNY (SportsNet New York)", "sources": [["US2", "SNY.SportsNet.New.York.HD.us2"]], "aliases": ["SNY.SportsNet.New.York.HD.us2"]},
    "STELLAR.TV.us": {"display": "STELLAR TV", "sources": [["US2", "STELLAR.TV.us2"]], "aliases": ["STELLAR.TV.us2"]},
    "SUMtv.Latino.us": {"display": "SUMtv Latino", "sources": [["US2", "SUMtv.Latino.us2"]], "aliases": ["SUMtv.Latino.us2"]},
    "SUMtv.us": {"display": "SUMtv", "sources": [["US2", "SUMtv.us2"]], "aliases": ["SUMtv.us2"]},
    "Saigon.Broadcasting.Network.us": {"display": "Saigon Broadcasting Network", "sources": [["US2", "Saigon.Broadcasting.Network.us2"]], "aliases": ["Saigon.Broadcasting.Network.us2"]},
    "Salem.News.Channel.us": {"display": "Salem News Channel", "sources": [["US2", "Salem.News.Channel.us2"]], "aliases": ["Salem.News.Channel.us2"]},
    "Sari.Sari.Channel.us": {"display": "Sari Sari Channel", "sources": [["US2", "Sari.Sari.Channel.us2"]], "aliases": ["Sari.Sari.Channel.us2"]},
    "Scares.by.Shudder.us": {"display": "Scares by Shudder", "sources": [["US2", "Scares.by.Shudder.us2"], ["PLEX1", "plex.tv.Scares.by.Shudder.plex"]], "aliases": ["Scares.by.Shudder.us2", "plex.tv.Scares.by.Shudder.plex"]},
    "Science.Channel.us": {"display": "Science Channel", "sources": [["US2", "Science.Channel.HD.us2"]], "aliases": ["Science.Channel.HD.us2"]},
    "Scientology.Media.Productions.us": {"display": "Scientology Media Productions", "sources": [["US2", "Scientology.Media.Productions.us2"]], "aliases": ["Scientology.Media.Productions.us2"]},
    "ScreenPix.Action.us": {"display": "ScreenPix Action", "sources": [["US2", "ScreenPix.Action.us2"]], "aliases": ["ScreenPix.Action.us2"]},
    "ScreenPix.Voices.us": {"display": "ScreenPix Voices", "sources": [["US2", "ScreenPix.Voices.us2"]], "aliases": ["ScreenPix.Voices.us2"]},
    "ScreenPix.Westerns.us": {"display": "ScreenPix Westerns", "sources": [["US2", "ScreenPix.Westerns.us2"]], "aliases": ["ScreenPix.Westerns.us2"]},
    "ScreenPix.us": {"display": "ScreenPix", "sources": [["US2", "ScreenPix.us2"]], "aliases": ["ScreenPix.us2"]},
    "Scripps.News.us": {"display": "Scripps News", "sources": [["US2", "Newsy.us2"], ["US2", "Scripps.News.us2"], ["PLEX1", "plex.tv.Scripps.News.plex"]], "aliases": ["Newsy.us2", "Scripps.News.us2", "plex.tv.Scripps.News.plex"]},
    "Shades.of.Black.us": {"display": "Shades of Black", "sources": [["PLEX1", "plex.tv.Shades.of.Black.plex"], ["US2", "Shades.of.Black.us2"]], "aliases": ["Shades.of.Black.us2", "plex.tv.Shades.of.Black.plex"]},
    "Shop.LC.us": {"display": "Shop LC", "sources": [["US2", "Shop.LC.us2"], ["US_LOCALS1", "KCEB-DT.us_locals1"], ["US_LOCALS1", "WQDH-LD.us_locals1"], ["US_LOCALS1", "WAWD-DT.us_locals1"], ["US_LOCALS1", "KENH-LD.us_locals1"], ["US_LOCALS1", "WOCK-CD.us_locals1"], ["US_LOCALS1", "KAJL-LD.us_locals1"], ["US_LOCALS1", "KCNS-DT.us_locals1"]], "aliases": ["KAJL-LD.us_locals1", "KCEB-DT.us_locals1", "KCNS-DT.us_locals1", "KENH-LD.us_locals1", "Shop.LC.us2", "WAWD-DT.us_locals1", "WOCK-CD.us_locals1", "WQDH-LD.us_locals1"]},
    "Shorts.TV.us": {"display": "Shorts TV", "sources": [["US2", "Shorts.TV.us2"]], "aliases": ["Shorts.TV.us2"]},
    "Showtime.2.us": {"display": "Showtime 2", "sources": [["US2", "Showtime.2.HD.us2"]], "aliases": ["Showtime.2.HD.us2"]},
    "Showtime.Extreme.us": {"display": "Showtime Extreme", "sources": [["US2", "Showtime.Extreme.HD.us2"]], "aliases": ["Showtime.Extreme.HD.us2"]},
    "Showtime.Family.Zone.us": {"display": "Showtime Family Zone", "sources": [["US2", "Showtime.Familyzone.HD.us2"]], "aliases": ["Showtime.Familyzone.HD.us2"]},
    "Showtime.Next.us": {"display": "Showtime Next", "sources": [["US2", "Showtime.Next.HD.us2"]], "aliases": ["Showtime.Next.HD.us2"]},
    "Showtime.Showcase.us": {"display": "Showtime Showcase", "sources": [["US2", "Showtime.Showcase.HD.us2"]], "aliases": ["Showtime.Showcase.HD.us2"]},
    "Showtime.Women.us": {"display": "Showtime Women", "sources": [["US2", "Showtime.Women.HD.us2"]], "aliases": ["Showtime.Women.HD.us2"]},
    "Sky.News.us": {"display": "Sky News", "sources": [["PEACOCK1", "[SKYNWS].Sky.News.PEACOCK"]], "aliases": ["[SKYNWS].Sky.News.PEACOCK"]},
    "Smithsonian.Channel.us": {"display": "Smithsonian Channel", "sources": [["US2", "Smithsonian.HD.Network.us2"]], "aliases": ["Smithsonian.HD.Network.us2"]},
    "So.Yummy.us": {"display": "So Yummy", "sources": [["US2", "So.Yummy.us2"], ["PLEX1", "plex.tv.So.Yummy.plex"]], "aliases": ["So.Yummy.us2", "plex.tv.So.Yummy.plex"]},
    "Somos.Novelas.us": {"display": "Somos Novelas", "sources": [["US2", "Somos.Novelas.us2"]], "aliases": ["Somos.Novelas.us2"]},
    "SonLife.us": {"display": "SonLife Broadcasting Network", "sources": [["US2", "SonLife.Broadcasting.Network.HD.us2"], ["US_LOCALS1", "KRDH-LD.us_locals1"], ["US_LOCALS1", "W43CE-D.us_locals1"], ["US_LOCALS1", "WLFT-CD.us_locals1"], ["US_LOCALS1", "KZDF-LD.us_locals1"], ["US_LOCALS1", "WLEP-LD.us_locals1"], ["US_LOCALS1", "KFVT-LD.us_locals1"], ["US_LOCALS1", "WWJS-DT.us_locals1"], ["US_LOCALS1", "KQMM-CD.us_locals1"], ["US_LOCALS1", "KXBF-LD.us_locals1"], ["US_LOCALS1", "KNLA-CD.us_locals1"], ["US_LOCALS1", "WBII-CD.us_locals1"], ["US_LOCALS1", "WIRS-DT.us_locals1"]], "aliases": ["KFVT-LD.us_locals1", "KNLA-CD.us_locals1", "KQMM-CD.us_locals1", "KRDH-LD.us_locals1", "KXBF-LD.us_locals1", "KZDF-LD.us_locals1", "SonLife.Broadcasting.Network.HD.us2", "W43CE-D.us_locals1", "WBII-CD.us_locals1", "WIRS-DT.us_locals1", "WLEP-LD.us_locals1", "WLFT-CD.us_locals1", "WWJS-DT.us_locals1"]},
    "Sony.Cine.us": {"display": "Sony Cine", "sources": [["US2", "Sony.Cine.us2"]], "aliases": ["Sony.Cine.us2"]},
    "Sony.KAL.us": {"display": "Sony KAL", "sources": [["US2", "Sony.KAL.us2"]], "aliases": ["Sony.KAL.us2"]},
    "Sony.MIX.us": {"display": "Sony MIX", "sources": [["US2", "Sony.MIX.us2"]], "aliases": ["Sony.MIX.us2"]},
    "Sony.Movie.Channel.us": {"display": "Sony Movie Channel", "sources": [["US2", "Sony.Movie.Channel.HD.us2"]], "aliases": ["Sony.Movie.Channel.HD.us2"]},
    "Space.City.Home.Network.us": {"display": "Space City Home Network", "sources": [["US2", "Space.City.Home.Network.HD.us2"]], "aliases": ["Space.City.Home.Network.HD.us2"]},
    "Spectrum.Bay.News.9.Tampa.us": {"display": "Spectrum Bay News 9 Tampa", "sources": [["US2", "Spectrum.Bay.News.9.Tampa.us2"]], "aliases": ["Spectrum.Bay.News.9.Tampa.us2"]},
    "Spectrum.News.1.Austin.us": {"display": "Spectrum News 1 - Austin", "sources": [["US2", "Spectrum.News.1.-.Austin.us2"]], "aliases": ["Spectrum.News.1.-.Austin.us2"]},
    "Spectrum.News.1.Carolinas.Charlotte.us": {"display": "Spectrum News 1 (Carolinas) - Charlotte STVA", "sources": [["US2", "Spectrum.News.1.(Carolinas).-.Charlotte.STVA.us2"]], "aliases": ["Spectrum.News.1.(Carolinas).-.Charlotte.STVA.us2"]},
    "Spectrum.News.1.Carolinas.Coastal.us": {"display": "Spectrum News 1 (Carolinas) - Coastal STVA", "sources": [["US2", "Spectrum.News.1.(Carolinas).-.Coastal.STVA.us2"]], "aliases": ["Spectrum.News.1.(Carolinas).-.Coastal.STVA.us2"]},
    "Spectrum.News.1.Carolinas.Greensboro.us": {"display": "Spectrum News 1 (Carolinas) - Greensboro STVA", "sources": [["US2", "Spectrum.News.1.(Carolinas).-.Greensboro.STVA.us2"]], "aliases": ["Spectrum.News.1.(Carolinas).-.Greensboro.STVA.us2"]},
    "Spectrum.News.1.Carolinas.Mountain.us": {"display": "Spectrum News 1 (Carolinas) - Mountain STVA", "sources": [["US2", "Spectrum.News.1.(Carolinas).-.Mountain.STVA.us2"]], "aliases": ["Spectrum.News.1.(Carolinas).-.Mountain.STVA.us2"]},
    "Spectrum.News.1.Carolinas.Raleigh.us": {"display": "Spectrum News 1 (Carolinas) - Raleigh STVA", "sources": [["US2", "Spectrum.News.1.(Carolinas).-.Raleigh.STVA.us2"]], "aliases": ["Spectrum.News.1.(Carolinas).-.Raleigh.STVA.us2"]},
    "Spectrum.News.1.Cincinnati.us": {"display": "Spectrum News 1 - Cincinnati - STVA", "sources": [["US2", "Spectrum.News.1.-.Cincinnati.-.STVA.us2"]], "aliases": ["Spectrum.News.1.-.Cincinnati.-.STVA.us2"]},
    "Spectrum.News.1.ClevelandAkron.us": {"display": "Spectrum News 1 - Cleveland/Akron - STVA", "sources": [["US2", "Spectrum.News.1.-.Cleveland/Akron.-.STVA.us2"]], "aliases": ["Spectrum.News.1.-.Cleveland/Akron.-.STVA.us2"]},
    "Spectrum.News.1.Columbus.us": {"display": "Spectrum News 1 - Columbus - STVA", "sources": [["US2", "Spectrum.News.1.-.Columbus.-.STVA.us2"]], "aliases": ["Spectrum.News.1.-.Columbus.-.STVA.us2"]},
    "Spectrum.News.1.Dallas.Ft.Worth.us": {"display": "Spectrum News 1 - Dallas - Ft Worth STVA", "sources": [["US2", "Spectrum.News.1.-.Dallas.-.Ft.Worth.STVA.us2"]], "aliases": ["Spectrum.News.1.-.Dallas.-.Ft.Worth.STVA.us2"]},
    "Spectrum.News.1.Dayton.us": {"display": "Spectrum News 1 - Dayton - STVA", "sources": [["US2", "Spectrum.News.1.-.Dayton.-.STVA.us2"]], "aliases": ["Spectrum.News.1.-.Dayton.-.STVA.us2"]},
    "Spectrum.News.1.El.Paso.Texas.us": {"display": "Spectrum News 1 - El Paso Texas STVA", "sources": [["US2", "Spectrum.News.1.-.El.Paso.Texas.STVA.us2"]], "aliases": ["Spectrum.News.1.-.El.Paso.Texas.STVA.us2"]},
    "Spectrum.News.1.Green.BayAppleton.us": {"display": "Spectrum News 1 - Green Bay/Appleton - STVA", "sources": [["US2", "Spectrum.News.1.-.Green.Bay/Appleton.-.STVA.us2"]], "aliases": ["Spectrum.News.1.-.Green.Bay/Appleton.-.STVA.us2"]},
    "Spectrum.News.1.Kentucky.us": {"display": "Spectrum News 1 Kentucky", "sources": [["US2", "Spectrum.News.1.-.(Kentucky).Louisville.us2"], ["US2", "Spectrum.News.1.(Kentucky).Covington.us2"], ["US2", "Spectrum.News.1.-.(Kentucky).-.Evansville.us2"], ["US2", "Spectrum.News.1.-.(Kentucky).Lexington.us2"]], "aliases": ["Spectrum.News.1.(Kentucky).Covington.us2", "Spectrum.News.1.-.(Kentucky).-.Evansville.us2", "Spectrum.News.1.-.(Kentucky).Lexington.us2", "Spectrum.News.1.-.(Kentucky).Louisville.us2"]},
    "Spectrum.News.1.Madison.us": {"display": "Spectrum News 1 - Madison - STVA", "sources": [["US2", "Spectrum.News.1.-.Madison.-.STVA.us2"]], "aliases": ["Spectrum.News.1.-.Madison.-.STVA.us2"]},
    "Spectrum.News.1.Massachusetts.us": {"display": "Spectrum News 1 Massachusetts", "sources": [["US2", "Spectrum.News.1.-.(MA).Springfield.-.STVA.us2"], ["US2", "Spectrum.News.1.-.(MA).Worcester.-.STVA.us2"], ["US2", "Spectrum.News.1.-.(MA).Pittsfield.-.STVA.us2"]], "aliases": ["Spectrum.News.1.-.(MA).Pittsfield.-.STVA.us2", "Spectrum.News.1.-.(MA).Springfield.-.STVA.us2", "Spectrum.News.1.-.(MA).Worcester.-.STVA.us2"]},
    "Spectrum.News.1.Milwaukee.us": {"display": "Spectrum News 1 - Milwaukee - STVA", "sources": [["US2", "Spectrum.News.1.-.Milwaukee.-.STVA.us2"]], "aliases": ["Spectrum.News.1.-.Milwaukee.-.STVA.us2"]},
    "Spectrum.News.1.SO.CAL.us": {"display": "Spectrum News 1 - SO CAL - STVA", "sources": [["US2", "Spectrum.News.1.-.SO.CAL.-.STVA.us2"]], "aliases": ["Spectrum.News.1.-.SO.CAL.-.STVA.us2"]},
    "Spectrum.News.1.San.Antonio.us": {"display": "Spectrum News 1 - San Antonio", "sources": [["US2", "Spectrum.News.1.-.San.Antonio.us2"]], "aliases": ["Spectrum.News.1.-.San.Antonio.us2"]},
    "Spectrum.News.1.ToledoLima.us": {"display": "Spectrum News 1 - Toledo/Lima - STVA", "sources": [["US2", "Spectrum.News.1.-.Toledo/Lima.-.STVA.us2"]], "aliases": ["Spectrum.News.1.-.Toledo/Lima.-.STVA.us2"]},
    "Spectrum.News.Alabama.us": {"display": "Spectrum News - Alabama STVA", "sources": [["US2", "Spectrum.News.-.Alabama.STVA.us2"]], "aliases": ["Spectrum.News.-.Alabama.STVA.us2"]},
    "Spectrum.News.Albany.Capital.Region.us": {"display": "Spectrum News - Albany Capital Region STVA", "sources": [["US2", "Spectrum.News.-.Albany.Capital.Region.STVA.us2"]], "aliases": ["Spectrum.News.-.Albany.Capital.Region.STVA.us2"]},
    "Spectrum.News.Buffalo.us": {"display": "Spectrum News - Buffalo - STVA", "sources": [["US2", "Spectrum.News.-.Buffalo.-.STVA.us2"]], "aliases": ["Spectrum.News.-.Buffalo.-.STVA.us2"]},
    "Spectrum.News.Central.NY.us": {"display": "Spectrum News - Central NY STVA", "sources": [["US2", "Spectrum.News.-.Central.NY.STVA.us2"]], "aliases": ["Spectrum.News.-.Central.NY.STVA.us2"]},
    "Spectrum.News.Hudson.Valley.us": {"display": "Spectrum News - Hudson Valley STVA", "sources": [["US2", "Spectrum.News.-.Hudson.Valley.STVA.us2"]], "aliases": ["Spectrum.News.-.Hudson.Valley.STVA.us2"]},
    "Spectrum.News.Michigan.us": {"display": "Spectrum News - Michigan STVA", "sources": [["US2", "Spectrum.News.-.Michigan.STVA.us2"]], "aliases": ["Spectrum.News.-.Michigan.STVA.us2"]},
    "Spectrum.News.NY1.us": {"display": "Spectrum News - NY1 - STVA", "sources": [["US2", "Spectrum.News.-.NY1.-.STVA.us2"]], "aliases": ["Spectrum.News.-.NY1.-.STVA.us2"]},
    "Spectrum.News.New.York.Rochester.us": {"display": "Spectrum News - (New York) Rochester STVA", "sources": [["US2", "Spectrum.News.-.(New.York).Rochester.STVA.us2"]], "aliases": ["Spectrum.News.-.(New.York).Rochester.STVA.us2"]},
    "Spectrum.News.Plus.us": {"display": "Spectrum News+", "sources": [["US2", "Spectrum.News+.us2"]], "aliases": ["Spectrum.News+.us2"]},
    "Spectrum.OC16.us": {"display": "Spectrum OC16", "sources": [["US_LOCALS1", "Spectrum.OC16.us_locals1"]], "aliases": ["Spectrum.OC16.us_locals1"]},
    "Spectrum.SportsNet.LA.Dodgers.us": {"display": "Spectrum SportsNet LA Dodgers", "sources": [["US2", "Spectrum.SportsNet.LA.Dodgers.HD.us2"]], "aliases": ["Spectrum.SportsNet.LA.Dodgers.HD.us2"]},
    "Spectrum.SportsNet.Lakers.us": {"display": "Spectrum SportsNet Lakers", "sources": [["US2", "Spectrum.SportsNet.Lakers.HD.us2"]], "aliases": ["Spectrum.SportsNet.Lakers.HD.us2"]},
    "SportsGrid.us": {"display": "SportsGrid", "sources": [["US2", "SportsGrid.us2"], ["PLEX1", "plex.tv.SportsGrid.plex"]], "aliases": ["SportsGrid.us2", "plex.tv.SportsGrid.plex"]},
    "SportsNet.Pittsburgh.Plus.us": {"display": "SportsNet Pittsburgh Plus", "sources": [["US2", "SportsNet.Pittsburgh.Plus.us2"]], "aliases": ["SportsNet.Pittsburgh.Plus.us2"]},
    "SportsNet.Pittsburgh.us": {"display": "SportsNet Pittsburgh", "sources": [["US2", "SportsNet.Pittsburgh.HD.us2"]], "aliases": ["SportsNet.Pittsburgh.HD.us2"]},
    "Sportsman.Channel.us": {"display": "Sportsman Channel", "sources": [["US2", "Sportsman.Channel.us2"]], "aliases": ["Sportsman.Channel.us2"]},
    "Start.TV.us": {"display": "Start TV", "sources": [["US2", "Start.TV.Network.us2"], ["US_LOCALS1", "KKAD-DT.us_locals1"]], "aliases": ["KKAD-DT.us_locals1", "Start.TV.Network.us2"]},
    "Starz.Cinema.us": {"display": "Starz Cinema", "sources": [["US2", "Starz.Cinema.HD.us2"]], "aliases": ["Starz.Cinema.HD.us2"]},
    "Starz.Comedy.us": {"display": "Starz Comedy", "sources": [["US2", "Starz.Comedy.HD.us2"]], "aliases": ["Starz.Comedy.HD.us2"]},
    "Starz.Edge.us": {"display": "Starz Edge", "sources": [["US2", "Starz.Edge.HD.us2"]], "aliases": ["Starz.Edge.HD.us2"]},
    "Starz.Encore.Action.us": {"display": "Starz Encore Action", "sources": [["US2", "Starz.Encore.Action.HD.us2"]], "aliases": ["Starz.Encore.Action.HD.us2"]},
    "Starz.Encore.Black.us": {"display": "Starz Encore Black", "sources": [["US2", "Starz.Encore.Black.us2"]], "aliases": ["Starz.Encore.Black.us2"]},
    "Starz.Encore.Classic.us": {"display": "Starz Encore Classic", "sources": [["US2", "Starz.Encore.Classic.us2"]], "aliases": ["Starz.Encore.Classic.us2"]},
    "Starz.Encore.Espanol.us": {"display": "Starz Encore Español", "sources": [["US2", "Starz.Encore.Español.SD.us2"]], "aliases": ["Starz.Encore.Español.SD.us2"]},
    "Starz.Encore.Family.us": {"display": "Starz Encore Family", "sources": [["US2", "Starz.Encore.Family.SD.us2"]], "aliases": ["Starz.Encore.Family.SD.us2"]},
    "Starz.Encore.Suspense.us": {"display": "Starz Encore Suspense", "sources": [["US2", "Starz.Encore.Suspense.us2"]], "aliases": ["Starz.Encore.Suspense.us2"]},
    "Starz.Encore.West.us": {"display": "Starz Encore (West)", "sources": [["US2", "Starz.Encore.(Pacific).us2"]], "aliases": ["Starz.Encore.(Pacific).us2"]},
    "Starz.Encore.Westerns.West.us": {"display": "Starz Encore Westerns (West)", "sources": [["US2", "Starz.Encore.Westerns.(Pacific).us2"]], "aliases": ["Starz.Encore.Westerns.(Pacific).us2"]},
    "Starz.Encore.Westerns.us": {"display": "Starz Encore Westerns", "sources": [["US2", "Starz.Encore.Westerns.SD.us2"]], "aliases": ["Starz.Encore.Westerns.SD.us2"]},
    "Starz.Encore.us": {"display": "Starz Encore", "sources": [["US2", "Starz.Encore.HD.us2"]], "aliases": ["Starz.Encore.HD.us2"]},
    "Starz.In.Black.us": {"display": "Starz in Black", "sources": [["US2", "Starz.in.Black.HD.us2"]], "aliases": ["Starz.in.Black.HD.us2"]},
    "Starz.Kids.us": {"display": "Starz Kids", "sources": [["US2", "Starz.Kids.HD.us2"]], "aliases": ["Starz.Kids.HD.us2"]},
    "Starz.West.us": {"display": "Starz (West)", "sources": [["US2", "Starz.(Pacific).us2"], ["US2", "Starz.HD.(Pacific).us2"]], "aliases": ["Starz.(Pacific).us2", "Starz.HD.(Pacific).us2"]},
    "Starz.us": {"display": "Starz", "sources": [["US2", "Starz.HD.us2"]], "aliases": ["Starz.HD.us2"]},
    "Stories.by.AMC.us": {"display": "Stories by AMC", "sources": [["US2", "Stories.by.AMC.us2"], ["PLEX1", "plex.tv.Stories.by.AMC.plex"]], "aliases": ["Stories.by.AMC.us2", "plex.tv.Stories.by.AMC.plex"]},
    "Story.Television.us": {"display": "Story Television", "sources": [["US2", "Story.us2"], ["US_LOCALS1", "WZME-DT.us_locals1"], ["US_LOCALS1", "WYSJ-CD.us_locals1"], ["US_LOCALS1", "WNWT-LD.us_locals1"]], "aliases": ["Story.us2", "WNWT-LD.us_locals1", "WYSJ-CD.us_locals1", "WZME-DT.us_locals1"]},
    "Sundance.TV.us": {"display": "Sundance TV", "sources": [["US2", "SundanceTV.HD.us2"]], "aliases": ["SundanceTV.HD.us2"]},
    "Sur.Peru.us": {"display": "Sur Peru", "sources": [["US2", "Sur.Peru.us2"]], "aliases": ["Sur.Peru.us2"]},
    "Syfy.West.us": {"display": "Syfy (West)", "sources": [["US2", "Syfy.HD.(Pacific).us2"]], "aliases": ["Syfy.HD.(Pacific).us2"]},
    "Syfy.us": {"display": "Syfy", "sources": [["US2", "Syfy.HD.us2"]], "aliases": ["Syfy.HD.us2"]},
    "TBN.Inspire.us": {"display": "TBN Inspire", "sources": [["US2", "TBN.Inspire.us2"]], "aliases": ["TBN.Inspire.us2"]},
    "TBN.us": {"display": "TBN", "sources": [["US2", "Trinity.Broadcasting.Network.HD.us2"], ["US_LOCALS1", "WHLV-DT.us_locals1"], ["US_LOCALS1", "K26DD-D.us_locals1"], ["US_LOCALS1", "KLGV-LD.us_locals1"], ["US_LOCALS1", "KDTX-DT.us_locals1"], ["US_LOCALS1", "K28IF-D.us_locals1"], ["US_LOCALS1", "WHSG-DT.us_locals1"], ["US_LOCALS1", "KTWC-LD.us_locals1"], ["US_LOCALS1", "KTAJ-DT.us_locals1"], ["US_LOCALS1", "KITU-DT.us_locals1"], ["US_LOCALS1", "WGTW-DT.us_locals1"], ["US_LOCALS1", "KIBN-LD.us_locals1"], ["US_LOCALS1", "KLUJ-DT.us_locals1"], ["US_LOCALS1", "KDHW-LD.us_locals1"], ["US_LOCALS1", "KNAT-DT.us_locals1"], ["US_LOCALS1", "WJNK-LD.us_locals1"], ["US_LOCALS1", "WPGD-DT.us_locals1"], ["US_LOCALS1", "KRLB-LD.us_locals1"], ["US_LOCALS1", "K22MQ-D.us_locals1"], ["US_LOCALS1", "WMWC-DT.us_locals1"], ["US_LOCALS1", "WBUY-DT.us_locals1"], ["US_LOCALS1", "KTBO-DT.us_locals1"], ["US_LOCALS1", "WMPV-DT.us_locals1"], ["US_LOCALS1", "KCTL-LD.us_locals1"], ["US_LOCALS1", "KHCE-DT.us_locals1"], ["US_LOCALS1", "WMCF-DT.us_locals1"], ["US_LOCALS1", "WJEB-DT.us_locals1"], ["US_LOCALS1", "WWRS-DT.us_locals1"], ["TBNPLUS1", "TBN.us"]], "aliases": ["K22MQ-D.us_locals1", "K26DD-D.us_locals1", "K28IF-D.us_locals1", "KCTL-LD.us_locals1", "KDHW-LD.us_locals1", "KDTX-DT.us_locals1", "KHCE-DT.us_locals1", "KIBN-LD.us_locals1", "KITU-DT.us_locals1", "KLGV-LD.us_locals1", "KLUJ-DT.us_locals1", "KNAT-DT.us_locals1", "KRLB-LD.us_locals1", "KTAJ-DT.us_locals1", "KTBO-DT.us_locals1", "KTWC-LD.us_locals1", "Trinity.Broadcasting.Network.HD.us2", "WBUY-DT.us_locals1", "WGTW-DT.us_locals1", "WHLV-DT.us_locals1", "WHSG-DT.us_locals1", "WJEB-DT.us_locals1", "WJNK-LD.us_locals1", "WMCF-DT.us_locals1", "WMPV-DT.us_locals1", "WMWC-DT.us_locals1", "WPGD-DT.us_locals1", "WWRS-DT.us_locals1"]},
    "TBS.West.us": {"display": "TBS (West)", "sources": [["US2", "TBS.HD.(Pacific).us2"]], "aliases": ["TBS.HD.(Pacific).us2"]},
    "TBS.us": {"display": "TBS", "sources": [["US2", "TBS.HD.us2"]], "aliases": ["TBS.HD.us2"]},
    "TC.Internacional.us": {"display": "TC Internacional", "sources": [["US2", "TC.Internacional.us2"]], "aliases": ["TC.Internacional.us2"]},
    "TCM.us": {"display": "TCM (Turner Classic Movies)", "sources": [["US2", "Turner.Classic.Movies.HD.us2"]], "aliases": ["Turner.Classic.Movies.HD.us2"]},
    "TCT.us": {"display": "TCT", "sources": [["US2", "TCT.us2"], ["US_LOCALS1", "K22HJ-D.us_locals1"], ["US_LOCALS1", "K23IS-D.us_locals1"], ["US_LOCALS1", "WFBD-DT.us_locals1"], ["US_LOCALS1", "KAIL-DT.us_locals1"], ["US_LOCALS1", "KTTW-DT.us_locals1"], ["US_LOCALS1", "WACP-DT.us_locals1"], ["US_LOCALS1", "KTNC-DT.us_locals1"], ["US_LOCALS1", "KDMI-DT.us_locals1"], ["US_LOCALS1", "W42CO-LD.us_locals1"], ["US_LOCALS1", "KPNZ-DT.us_locals1"], ["US_LOCALS1", "KXTF-DT.us_locals1"], ["US_LOCALS1", "K24NA-D.us_locals1"], ["US_LOCALS1", "KWKB-DT.us_locals1"], ["US_LOCALS1", "KBCB-DT.us_locals1"], ["US_LOCALS1", "WTCT-DT.us_locals1"], ["US_LOCALS1", "WSPF-CD.us_locals1"], ["US_LOCALS1", "KCWV-DT.us_locals1"], ["US_LOCALS1", "WBIH-DT.us_locals1"], ["US_LOCALS1", "WWJX-DT.us_locals1"], ["US_LOCALS1", "WSCG-LD.us_locals1"], ["US_LOCALS1", "KTTM-DT.us_locals1"], ["US_LOCALS1", "K50DG-D.us_locals1"], ["US_LOCALS1", "WIGL-LD.us_locals1"], ["US_LOCALS1", "WNYB-DT.us_locals1"], ["US_LOCALS1", "WBNF-CD.us_locals1"], ["US_LOCALS1", "WRLM-DT.us_locals1"], ["US_LOCALS1", "WFXW-DT.us_locals1"], ["US_LOCALS1", "KDOC-DT.us_locals1"], ["US_LOCALS1", "WSCG-DT.us_locals1"]], "aliases": ["K22HJ-D.us_locals1", "K23IS-D.us_locals1", "K24NA-D.us_locals1", "K50DG-D.us_locals1", "KAIL-DT.us_locals1", "KBCB-DT.us_locals1", "KCWV-DT.us_locals1", "KDMI-DT.us_locals1", "KDOC-DT.us_locals1", "KPNZ-DT.us_locals1", "KTNC-DT.us_locals1", "KTTM-DT.us_locals1", "KTTW-DT.us_locals1", "KWKB-DT.us_locals1", "KXTF-DT.us_locals1", "TCT.us2", "W42CO-LD.us_locals1", "WACP-DT.us_locals1", "WBIH-DT.us_locals1", "WBNF-CD.us_locals1", "WFBD-DT.us_locals1", "WFXW-DT.us_locals1", "WIGL-LD.us_locals1", "WNYB-DT.us_locals1", "WRLM-DT.us_locals1", "WSCG-DT.us_locals1", "WSCG-LD.us_locals1", "WSPF-CD.us_locals1", "WTCT-DT.us_locals1", "WWJX-DT.us_locals1"]},
    "TFC.us": {"display": "TFC (The Filipino Channel)", "sources": [["US2", "[TFC].The.Filipino.Channel.HD.us2"]], "aliases": ["[TFC].The.Filipino.Channel.HD.us2"]},
    "TLC.West.us": {"display": "TLC (West)", "sources": [["US2", "TLC.HD.(Pacific).us2"]], "aliases": ["TLC.HD.(Pacific).us2"]},
    "TLC.us": {"display": "TLC", "sources": [["US2", "TLC.HD.(US).us2"]], "aliases": ["TLC.HD.(US).us2"]},
    "TNT.West.us": {"display": "TNT (West)", "sources": [["US2", "TNT.HD.(Pacific).us2"]], "aliases": ["TNT.HD.(Pacific).us2"]},
    "TNT.us": {"display": "TNT", "sources": [["US2", "TNT.HD.us2"]], "aliases": ["TNT.HD.us2"]},
    "TODAY.All.Day.us": {"display": "TODAY All Day", "sources": [["PEACOCK1", "[PK20].TODAY.All.Day.PEACOCK"], ["PLEX1", "plex.tv.TODAY.All.Day.plex"]], "aliases": ["[PK20].TODAY.All.Day.PEACOCK", "plex.tv.TODAY.All.Day.plex"]},
    "TUDN.us": {"display": "TUDN", "sources": [["US2", "TUDN.us2"]], "aliases": ["TUDN.us2"]},
    "TV.Chile.us": {"display": "TV Chile", "sources": [["US2", "TV.Chile.us2"]], "aliases": ["TV.Chile.us2"]},
    "TV.Land.West.us": {"display": "TV Land (West)", "sources": [["US2", "TV.Land.HD.(Pacific).us2"]], "aliases": ["TV.Land.HD.(Pacific).us2"]},
    "TV.Land.us": {"display": "TV Land", "sources": [["US2", "TV.Land.HD.us2"]], "aliases": ["TV.Land.HD.us2"]},
    "TV.One.us": {"display": "TV ONE", "sources": [["US2", "TV.ONE.HD.us2"]], "aliases": ["TV.ONE.HD.us2"]},
    "TVE.us": {"display": "TVE", "sources": [["US2", "TVE.us2"]], "aliases": ["TVE.us2"]},
    "TVO.ca": {"display": "TVO", "sources": [["US_LOCALS1", "TVO.HD.us_locals1"]], "aliases": ["TVO.HD.us_locals1"]},
    "TViet.Network.us": {"display": "TViet Network", "sources": [["US2", "TViet.Network.us2"]], "aliases": ["TViet.Network.us2"]},
    "Tan.Tv.us": {"display": "Tan Tv", "sources": [["US2", "Tan.Tv.us2"]], "aliases": ["Tan.Tv.us2"]},
    "Tastemade.Home.us": {"display": "Tastemade Home", "sources": [["US2", "Tastemade.Home.us2"]], "aliases": ["Tastemade.Home.us2"]},
    "Tastemade.Travel.us": {"display": "Tastemade Travel", "sources": [["US2", "Tastemade.Travel.us2"]], "aliases": ["Tastemade.Travel.us2"]},
    "Tastemade.us": {"display": "Tastemade", "sources": [["US2", "Tastemade.us2"], ["PLEX1", "plex.tv.Tastemade.plex"]], "aliases": ["Tastemade.us2", "plex.tv.Tastemade.plex"]},
    "TeenNick.us": {"display": "TeenNick", "sources": [["US2", "Teen.Nick.us2"]], "aliases": ["Teen.Nick.us2"]},
    "Telecentro.TV.us": {"display": "Telecentro TV", "sources": [["US2", "Telecentro.TV.us2"]], "aliases": ["Telecentro.TV.us2"]},
    "Telefe.international.us": {"display": "Telefe international", "sources": [["US2", "Telefe.international.us2"], ["US2", "Telefe.Internacional.us2"]], "aliases": ["Telefe.Internacional.us2", "Telefe.international.us2"]},
    "Telemundo.West.us": {"display": "Telemundo (West)", "sources": [["US2", "Telemundo.Satellite.Feed.Pacific.us2"]], "aliases": ["Telemundo.Satellite.Feed.Pacific.us2"]},
    "Telemundo.us": {"display": "Telemundo", "sources": [["US2", "Telemundo.Satellite.Feed.us2"], ["US_LOCALS1", "K28OH-D.us_locals1"], ["US_LOCALS1", "KSJF-CD.us_locals1"], ["US_LOCALS1", "WODK-LD.us_locals1"], ["US_LOCALS1", "KVTX-LD.us_locals1"], ["US_LOCALS1", "KJNK-LD.us_locals1"], ["US_LOCALS1", "KGLA-DT.us_locals1"], ["US_LOCALS1", "WDNN-CD.us_locals1"], ["US_LOCALS1", "WBOC-LD.us_locals1"], ["US_LOCALS1", "WYYW-CD.us_locals1"], ["US_LOCALS1", "WYCN-LD.us_locals1"], ["US_LOCALS1", "WBQC-LD.us_locals1"], ["US_LOCALS1", "KCOY-DT.us_locals1"], ["US_LOCALS1", "KQRE-LD.us_locals1"], ["US_LOCALS1", "K42HL-D.us_locals1"]], "aliases": ["K28OH-D.us_locals1", "K42HL-D.us_locals1", "KCOY-DT.us_locals1", "KGLA-DT.us_locals1", "KJNK-LD.us_locals1", "KQRE-LD.us_locals1", "KSJF-CD.us_locals1", "KVTX-LD.us_locals1", "Telemundo.Satellite.Feed.us2", "WBOC-LD.us_locals1", "WBQC-LD.us_locals1", "WDNN-CD.us_locals1", "WODK-LD.us_locals1", "WYCN-LD.us_locals1", "WYYW-CD.us_locals1"]},
    "Tennis.Channel.us": {"display": "Tennis Channel", "sources": [["US2", "Tennis.Channel.HD.us2"]], "aliases": ["Tennis.Channel.HD.us2"]},
    "The.Africa.Channel.us": {"display": "The Africa Channel", "sources": [["US2", "The.Africa.Channel.us2"]], "aliases": ["The.Africa.Channel.us2"]},
    "The.Archive.us": {"display": "The Archive", "sources": [["US2", "The.Archive.us2"]], "aliases": ["The.Archive.us2"]},
    "The.CW.us": {"display": "The CW", "sources": [["US2", "CW.us2"]], "aliases": ["CW.us2"]},
    "The.Family.Channel.us": {"display": "The Family Channel", "sources": [["US2", "The.Family.Channel.us2"]], "aliases": ["The.Family.Channel.us2"]},
    "The.Film.Detective.us": {"display": "The Film Detective", "sources": [["US2", "The.Film.Detective.us2"]], "aliases": ["The.Film.Detective.us2"]},
    "The.First.us": {"display": "The First", "sources": [["US2", "The.First.us2"]], "aliases": ["The.First.us2"]},
    "The.Grio.us": {"display": "The Grio", "sources": [["US2", "The.Grio.HD.us2"], ["PLEX1", "plex.tv.The.Grio.plex"]], "aliases": ["The.Grio.HD.us2", "plex.tv.The.Grio.plex"]},
    "The.Hope.Channel.us": {"display": "The Hope Channel", "sources": [["US2", "The.Hope.Channel.us2"], ["US_LOCALS1", "KHBA-LD.us_locals1"], ["US_LOCALS1", "KUCL-LD.us_locals1"], ["US_LOCALS1", "KGSW-LD.us_locals1"]], "aliases": ["KGSW-LD.us_locals1", "KHBA-LD.us_locals1", "KUCL-LD.us_locals1", "The.Hope.Channel.us2"]},
    "The.Jack.Hanna.Channel.us": {"display": "The Jack Hanna Channel", "sources": [["US2", "The.Jack.Hanna.Channel.us2"]], "aliases": ["The.Jack.Hanna.Channel.us2"]},
    "The.Movie.Channel.Extra.us": {"display": "The Movie Channel Extra", "sources": [["US2", "The.Movie.Channel.Extra.HD.us2"]], "aliases": ["The.Movie.Channel.Extra.HD.us2"]},
    "The.Movie.Channel.West.us": {"display": "The Movie Channel (West)", "sources": [["US2", "The.Movie.Channel.(Pacific).us2"]], "aliases": ["The.Movie.Channel.(Pacific).us2"]},
    "The.Movie.Channel.us": {"display": "The Movie Channel", "sources": [["US2", "The.Movie.Channel.HD.us2"]], "aliases": ["The.Movie.Channel.HD.us2"]},
    "The.Nest.us": {"display": "The Nest", "sources": [["US2", "The.Nest.us2"]], "aliases": ["The.Nest.us2"]},
    "The.Repair.Shop.us": {"display": "The Repair Shop", "sources": [["US2", "The.Repair.Shop.us2"], ["PLEX1", "plex.tv.The.Repair.Shop.plex"]], "aliases": ["The.Repair.Shop.us2", "plex.tv.The.Repair.Shop.plex"]},
    "The.Word.Network.us": {"display": "The Word Network", "sources": [["US2", "The.Word.Network.us2"]], "aliases": ["The.Word.Network.us2"]},
    "Total.Crime.us": {"display": "Total Crime", "sources": [["US2", "Total.Crime.us2"]], "aliases": ["Total.Crime.us2"]},
    "Tr3s.us": {"display": "Tr3s: MTV, Música y Más", "sources": [["US2", "Tr3s:.MTV,.Musica.y.Mas.us2"], ["US_LOCALS1", "KHMM-CD.us_locals1"]], "aliases": ["KHMM-CD.us_locals1", "Tr3s:.MTV,.Musica.y.Mas.us2"]},
    "Travel.Channel.West.us": {"display": "Travel Channel (West)", "sources": [["US2", "The.Travel.Channel.HD.(Pacific).us2"]], "aliases": ["The.Travel.Channel.HD.(Pacific).us2"]},
    "Travel.Channel.us": {"display": "Travel Channel", "sources": [["US2", "The.Travel.Channel.HD.us2"]], "aliases": ["The.Travel.Channel.HD.us2"]},
    "Tribeca.Festival.Plus.us": {"display": "Tribeca Festival +", "sources": [["US2", "Tribeca.Festival.+.us2"]], "aliases": ["Tribeca.Festival.+.us2"]},
    "TyC.Sports.Internacional.USA.us": {"display": "TyC Sports Internacional USA", "sources": [["US2", "TyC.Sports.Internacional.USA.us2"]], "aliases": ["TyC.Sports.Internacional.USA.us2"]},
    "UFL.Birmingham.Stallions.us": {"display": "UFL - Birmingham Stallions", "sources": [["US_SPORTS1", "UFL-BirminghamStallions.us"]], "aliases": ["UFL-BirminghamStallions.us"]},
    "UFL.Columbus.Aviators.us": {"display": "UFL - Columbus Aviators", "sources": [["US_SPORTS1", "UFL-ColumbusAviators.us"]], "aliases": ["UFL-ColumbusAviators.us"]},
    "UFL.DCDEFENDERS.us": {"display": "UFL - DC DEFENDERS", "sources": [["US_SPORTS1", "UFL-DCDEFENDERS.us"]], "aliases": ["UFL-DCDEFENDERS.us"]},
    "UFL.Dallas.Renegades.us": {"display": "UFL - Dallas Renegades", "sources": [["US_SPORTS1", "UFL-DallasRenegades.us"]], "aliases": ["UFL-DallasRenegades.us"]},
    "UFL.Houston.Gamblers.us": {"display": "UFL - Houston Gamblers", "sources": [["US_SPORTS1", "UFL-HoustonGamblers.us"]], "aliases": ["UFL-HoustonGamblers.us"]},
    "UFL.Louisville.Kings.us": {"display": "UFL - Louisville Kings", "sources": [["US_SPORTS1", "UFL-LouisvilleKings.us"]], "aliases": ["UFL-LouisvilleKings.us"]},
    "UFL.Orlando.Storm.us": {"display": "UFL - Orlando Storm", "sources": [["US_SPORTS1", "UFL-OrlandoStorm.us"]], "aliases": ["UFL-OrlandoStorm.us"]},
    "UFL.St.Louis.Battlehawks.us": {"display": "UFL - St. Louis Battlehawks", "sources": [["US_SPORTS1", "UFL-St.LouisBattlehawks.us"]], "aliases": ["UFL-St.LouisBattlehawks.us"]},
    "UPtv.us": {"display": "UPtv", "sources": [["US2", "UPtv.us2"]], "aliases": ["UPtv.us2"]},
    "USA.Network.West.us": {"display": "USA Network (West)", "sources": [["US2", "USA.Network.HD.(Pacific).us2"]], "aliases": ["USA.Network.HD.(Pacific).us2"]},
    "USA.Network.us": {"display": "USA Network", "sources": [["US2", "USA.Network.HD.us2"]], "aliases": ["USA.Network.HD.us2"]},
    "UniMas.West.us": {"display": "UniMás (West)", "sources": [["US2", "UniMas.HD.(Pacific).us2"]], "aliases": ["UniMas.HD.(Pacific).us2"]},
    "UniMas.us": {"display": "UniMás", "sources": [["US2", "UniMas.us2"], ["US_LOCALS1", "KTSB-CD.us_locals1"], ["US_LOCALS1", "KELV-LD.us_locals1"], ["US_LOCALS1", "KAJB-DT.us_locals1"], ["US_LOCALS1", "KKTF-LD.us_locals1"], ["US_LOCALS1", "KRNS-CD.us_locals1"], ["US_LOCALS1", "KTFF-LD.us_locals1"], ["US_LOCALS1", "KTFF-DT.us_locals1"]], "aliases": ["KAJB-DT.us_locals1", "KELV-LD.us_locals1", "KKTF-LD.us_locals1", "KRNS-CD.us_locals1", "KTFF-DT.us_locals1", "KTFF-LD.us_locals1", "KTSB-CD.us_locals1", "UniMas.us2"]},
    "Universal.Action.us": {"display": "Universal Action", "sources": [["US2", "Universal.Action.us2"]], "aliases": ["Universal.Action.us2"]},
    "Universal.Crime.us": {"display": "Universal Crime", "sources": [["US2", "Universal.Crime.us2"]], "aliases": ["Universal.Crime.us2"]},
    "Universal.Monsters.us": {"display": "Universal Monsters", "sources": [["US2", "Universal.Monsters.us2"]], "aliases": ["Universal.Monsters.us2"]},
    "Universal.Movies.us": {"display": "Universal Movies", "sources": [["US2", "Universal.Movies.us2"]], "aliases": ["Universal.Movies.us2"]},
    "Universal.Westerns.us": {"display": "Universal Westerns", "sources": [["US2", "Universal.Westerns.us2"]], "aliases": ["Universal.Westerns.us2"]},
    "Universo.us": {"display": "Universo", "sources": [["US2", "UNIVERSO.HD.us2"]], "aliases": ["UNIVERSO.HD.us2"]},
    "Univision.West.us": {"display": "Univision (West)", "sources": [["US2", "Univision.Network.(Pacific).us2"]], "aliases": ["Univision.Network.(Pacific).us2"]},
    "Univision.us": {"display": "Univision", "sources": [["US2", "Univision.Network.HD.us2"], ["US_LOCALS1", "WHMB-DT.us_locals1"], ["US_LOCALS1", "KDCU-DT.us_locals1"], ["US_LOCALS1", "WUVF-LD.us_locals1"], ["US_LOCALS1", "KUKC-LD.us_locals1"], ["US_LOCALS1", "WLZE-LD.us_locals1"], ["US_LOCALS1", "KUOK-CD.us_locals1"], ["US_LOCALS1", "WHME-DT.us_locals1"], ["US_LOCALS1", "KUOK-DT.us_locals1"], ["US_LOCALS1", "KUTU-CD.us_locals1"], ["US_LOCALS1", "WXBU-DT.us_locals1"], ["US_LOCALS1", "WLLC-LD.us_locals1"], ["US_LOCALS1", "KUNU-LD.us_locals1"], ["US_LOCALS1", "KVYE-DT.us_locals1"], ["US_LOCALS1", "KEUV-LD.us_locals1"], ["US_LOCALS1", "KVES-LD.us_locals1"]], "aliases": ["KDCU-DT.us_locals1", "KEUV-LD.us_locals1", "KUKC-LD.us_locals1", "KUNU-LD.us_locals1", "KUOK-CD.us_locals1", "KUOK-DT.us_locals1", "KUTU-CD.us_locals1", "KVES-LD.us_locals1", "KVYE-DT.us_locals1", "Univision.Network.HD.us2", "WHMB-DT.us_locals1", "WHME-DT.us_locals1", "WLLC-LD.us_locals1", "WLZE-LD.us_locals1", "WUVF-LD.us_locals1", "WXBU-DT.us_locals1"]},
    "VGN.TV.us": {"display": "VGN TV", "sources": [["US2", "VGN.TV.us2"]], "aliases": ["VGN.TV.us2"]},
    "VH1.us": {"display": "VH1", "sources": [["US2", "VH1.HD.us2"]], "aliases": ["VH1.HD.us2"]},
    "VICE.us": {"display": "Vice TV", "sources": [["US2", "Vice.HD.us2"], ["US2", "Vice.us2"], ["PLEX1", "plex.tv.VICE.plex"]], "aliases": ["Vice.HD.us2", "Vice.us2", "plex.tv.VICE.plex"]},
    "VIETV.us": {"display": "VIETV", "sources": [["US2", "VIETV.us2"]], "aliases": ["VIETV.us2"]},
    "VME.us": {"display": "VME TV", "sources": [["US2", "VME.us2"]], "aliases": ["VME.us2"]},
    "VSIN.Vegas.Sports.and.Information.Network.us": {"display": "VSIN Vegas Sports and Information Network", "sources": [["US2", "VSIN.Vegas.Sports.and.Information.Network.us2"]], "aliases": ["VSIN.Vegas.Sports.and.Information.Network.us2"]},
    "Ve.Plus.us": {"display": "Ve Plus", "sources": [["US2", "Ve.Plus.us2"]], "aliases": ["Ve.Plus.us2"]},
    "Vevo.2K.us": {"display": "Vevo 2K", "sources": [["US2", "Vevo.2K.us2"]], "aliases": ["Vevo.2K.us2"]},
    "Vevo.70s.us": {"display": "Vevo 70s", "sources": [["US2", "Vevo.70s.us2"]], "aliases": ["Vevo.70s.us2"]},
    "Vevo.80s.us": {"display": "Vevo 80s", "sources": [["US2", "Vevo.80s.us2"]], "aliases": ["Vevo.80s.us2"]},
    "Vevo.90s.us": {"display": "Vevo 90s", "sources": [["US2", "Vevo.90s.us2"]], "aliases": ["Vevo.90s.us2"]},
    "Vevo.Country.us": {"display": "Vevo Country", "sources": [["US2", "Vevo.Country.us2"]], "aliases": ["Vevo.Country.us2"]},
    "Vevo.Hip-Hop.us": {"display": "Vevo Hip-Hop", "sources": [["US2", "Vevo.Hip-Hop.us2"]], "aliases": ["Vevo.Hip-Hop.us2"]},
    "Vevo.Iconos.Latinos.us": {"display": "Vevo Íconos Latinos", "sources": [["US2", "Vevo.Íconos.Latinos.us2"]], "aliases": ["Vevo.Íconos.Latinos.us2"]},
    "Vevo.Latino.us": {"display": "Vevo Latino", "sources": [["US2", "Vevo.Latino.us2"]], "aliases": ["Vevo.Latino.us2"]},
    "Vevo.Pop.us": {"display": "Vevo Pop", "sources": [["US2", "Vevo.Pop.us2"]], "aliases": ["Vevo.Pop.us2"]},
    "Vevo.R.and.B.us": {"display": "Vevo R and B", "sources": [["US2", "Vevo.R.andB.us2"]], "aliases": ["Vevo.R.andB.us2"]},
    "Vevo.Reggaeton.and.Trap.us": {"display": "Vevo Reggaeton and Trap", "sources": [["US2", "Vevo.Reggaeton.and.Trap.us2"]], "aliases": ["Vevo.Reggaeton.and.Trap.us2"]},
    "Vevo.Regional.Mexicano.us": {"display": "Vevo Regional Mexicano", "sources": [["US2", "Vevo.Regional.Mexicano.us2"]], "aliases": ["Vevo.Regional.Mexicano.us2"]},
    "Vevo.Rock.us": {"display": "Vevo Rock", "sources": [["US2", "Vevo.Rock.us2"]], "aliases": ["Vevo.Rock.us2"]},
    "Vevo.True.School.Hip.Hop.us": {"display": "Vevo True School Hip-Hop", "sources": [["US2", "Vevo.True.School.Hip-Hop.us2"]], "aliases": ["Vevo.True.School.Hip-Hop.us2"]},
    "Victory.Channel.us": {"display": "Victory Channel", "sources": [["US2", "Victory.Channel.us2"]], "aliases": ["Victory.Channel.us2"]},
    "Video.Rola.us": {"display": "Video Rola", "sources": [["US2", "Video.Rola.us2"]], "aliases": ["Video.Rola.us2"]},
    "Vien.Thao.TV.us": {"display": "Vien Thao TV", "sources": [["US2", "Vien.Thao.TV.us2"]], "aliases": ["Vien.Thao.TV.us2"]},
    "Vietface.TV.us": {"display": "Vietface TV", "sources": [["US2", "Vietface.TV.us2"]], "aliases": ["Vietface.TV.us2"]},
    "VividTV.us": {"display": "VividTV", "sources": [["US2", "VividTV.us2"]], "aliases": ["VividTV.us2"]},
    "W05AA.us": {"display": "W05AA-D", "sources": [["US_LOCALS1", "W05AA-D.us_locals1"], ["US_LOCALS1", "WSET-DT.us_locals1"]], "aliases": ["W05AA-D.us_locals1", "WSET-DT.us_locals1"]},
    "W08BP.us": {"display": "W08BP-D", "sources": [["US_LOCALS1", "W08BP-D.us_locals1"], ["US_LOCALS1", "W18EP-D.us_locals1"], ["US_LOCALS1", "WSPA-DT.us_locals1"], ["US_LOCALS1", "W08BF-D.us_locals1"]], "aliases": ["W08BF-D.us_locals1", "W08BP-D.us_locals1", "W18EP-D.us_locals1", "WSPA-DT.us_locals1"]},
    "W14DA.us": {"display": "W14DA-D", "sources": [["US_LOCALS1", "W14DA-D.us_locals1"]], "aliases": ["W14DA-D.us_locals1"]},
    "W15CO.us": {"display": "W15CO-D", "sources": [["US_LOCALS1", "W15CO-D.us_locals1"], ["US_LOCALS1", "WNEP-DT.us_locals1"]], "aliases": ["W15CO-D.us_locals1", "WNEP-DT.us_locals1"]},
    "W18DS.us": {"display": "W18DS-D", "sources": [["US_LOCALS1", "W18DS-D.us_locals1"], ["US_LOCALS1", "W24DL-D.us_locals1"], ["US_LOCALS1", "W32DJ-D.us_locals1"], ["US_LOCALS1", "WBKH-LD.us_locals1"], ["US_LOCALS1", "WARZ-LD.us_locals1"], ["US_LOCALS1", "W26DH-D.us_locals1"], ["US_LOCALS1", "W23EB-D.us_locals1"], ["US_LOCALS1", "W24CP-D.us_locals1"], ["US_LOCALS1", "W07CL-D.us_locals1"]], "aliases": ["W07CL-D.us_locals1", "W18DS-D.us_locals1", "W23EB-D.us_locals1", "W24CP-D.us_locals1", "W24DL-D.us_locals1", "W26DH-D.us_locals1", "W32DJ-D.us_locals1", "WARZ-LD.us_locals1", "WBKH-LD.us_locals1"]},
    "W20CS.us": {"display": "W20CS-D", "sources": [["US_LOCALS1", "W20CS-D.us_locals1"], ["US_LOCALS1", "WCAX-DT.us_locals1"]], "aliases": ["W20CS-D.us_locals1", "WCAX-DT.us_locals1"]},
    "W20EF.us": {"display": "W20EF-D", "sources": [["US_LOCALS1", "W20EF-D.us_locals1"], ["US_LOCALS1", "WRNT-LD.us_locals1"]], "aliases": ["W20EF-D.us_locals1", "WRNT-LD.us_locals1"]},
    "W21AU.us": {"display": "W21AU-D", "sources": [["US_LOCALS1", "W21AU-D.us_locals1"], ["US_LOCALS1", "WJAN-CD.us_locals1"], ["US_LOCALS1", "WFUN-LD.us_locals1"]], "aliases": ["W21AU-D.us_locals1", "WFUN-LD.us_locals1", "WJAN-CD.us_locals1"]},
    "W21CP.us": {"display": "W21CP-D", "sources": [["US_LOCALS1", "W21CP-D.us_locals1"], ["US_LOCALS1", "WNYT-DT.us_locals1"], ["US_LOCALS1", "WNYT-LD.us_locals1"], ["US_LOCALS1", "W28DA-D.us_locals1"], ["US_LOCALS1", "W38DL-D.us_locals1"]], "aliases": ["W21CP-D.us_locals1", "W28DA-D.us_locals1", "W38DL-D.us_locals1", "WNYT-DT.us_locals1", "WNYT-LD.us_locals1"]},
    "W21DS.us": {"display": "W21DS-D", "sources": [["US_LOCALS1", "W21DS-D.us_locals1"], ["US_LOCALS1", "WSAW-DT.us_locals1"]], "aliases": ["W21DS-D.us_locals1", "WSAW-DT.us_locals1"]},
    "W22DO.us": {"display": "W22DO-D", "sources": [["US_LOCALS1", "W22DO-D.us_locals1"], ["US_LOCALS1", "WCNY-DT.us_locals1"]], "aliases": ["W22DO-D.us_locals1", "WCNY-DT.us_locals1"]},
    "W22EN.us": {"display": "W22EN-D", "sources": [["US_LOCALS1", "W22EN-D.us_locals1"]], "aliases": ["W22EN-D.us_locals1"]},
    "W23ER.us": {"display": "W23ER-D", "sources": [["US_LOCALS1", "W23ER-D.us_locals1"], ["US_LOCALS1", "WMHT-DT.us_locals1"]], "aliases": ["W23ER-D.us_locals1", "WMHT-DT.us_locals1"]},
    "W24DB.us": {"display": "W24DB-D", "sources": [["US_LOCALS1", "W24DB-D.us_locals1"], ["US_LOCALS1", "WOLF-DT.us_locals1"]], "aliases": ["W24DB-D.us_locals1", "WOLF-DT.us_locals1"]},
    "W25FH.us": {"display": "W25FH-D", "sources": [["US_LOCALS1", "W25FH-D.us_locals1"], ["US_LOCALS1", "WUET-LD.us_locals1"], ["US_LOCALS1", "KDKJ-LD.us_locals1"], ["US_LOCALS1", "W29FD-D.us_locals1"]], "aliases": ["KDKJ-LD.us_locals1", "W25FH-D.us_locals1", "W29FD-D.us_locals1", "WUET-LD.us_locals1"]},
    "W27AU.us": {"display": "W27AU-D", "sources": [["US_LOCALS1", "W27AU-D.us_locals1"], ["US_LOCALS1", "WJFW-DT.us_locals1"]], "aliases": ["W27AU-D.us_locals1", "WJFW-DT.us_locals1"]},
    "W27DG.us": {"display": "W27DG-D", "sources": [["US_LOCALS1", "W27DG-D.us_locals1"], ["US_LOCALS1", "WIVN-LD.us_locals1"], ["US_LOCALS1", "WIVM-LD.us_locals1"]], "aliases": ["W27DG-D.us_locals1", "WIVM-LD.us_locals1", "WIVN-LD.us_locals1"]},
    "W29FR.us": {"display": "W29FR-D", "sources": [["US_LOCALS1", "W29FR-D.us_locals1"], ["US_LOCALS1", "WSMV-DT.us_locals1"]], "aliases": ["W29FR-D.us_locals1", "WSMV-DT.us_locals1"]},
    "W30CV.us": {"display": "W30CV-D", "sources": [["US_LOCALS1", "W30CV-D.us_locals1"], ["US_LOCALS1", "W48CX-CD.us_locals1"]], "aliases": ["W30CV-D.us_locals1", "W48CX-CD.us_locals1"]},
    "W31EZ.us": {"display": "W31EZ-D", "sources": [["US_LOCALS1", "W31EZ-D.us_locals1"]], "aliases": ["W31EZ-D.us_locals1"]},
    "W34FC.us": {"display": "W34FC-D", "sources": [["US_LOCALS1", "W34FC-D.us_locals1"], ["US_LOCALS1", "WECX-LD.us_locals1"]], "aliases": ["W34FC-D.us_locals1", "WECX-LD.us_locals1"]},
    "W35BB.us": {"display": "W35BB-D", "sources": [["US_LOCALS1", "W35BB-D.us_locals1"]], "aliases": ["W35BB-D.us_locals1"]},
    "W40AN.us": {"display": "W40AN-D", "sources": [["US_LOCALS1", "W40AN-D.us_locals1"], ["US_LOCALS1", "WLUK-DT.us_locals1"]], "aliases": ["W40AN-D.us_locals1", "WLUK-DT.us_locals1"]},
    "W40CN.us": {"display": "W40CN-CD", "sources": [["US_LOCALS1", "W40CN-CD.us_locals1"]], "aliases": ["W40CN-CD.us_locals1"]},
    "W40CV.us": {"display": "W40CV-D", "sources": [["US_LOCALS1", "W40CV-D.us_locals1"], ["US_LOCALS1", "W23EQ-D.us_locals1"], ["US_LOCALS1", "WAND-DT.us_locals1"]], "aliases": ["W23EQ-D.us_locals1", "W40CV-D.us_locals1", "WAND-DT.us_locals1"]},
    "W41DI.us": {"display": "W41DI-D", "sources": [["US_LOCALS1", "W41DI-D.us_locals1"], ["US_LOCALS1", "WUNM-DT.us_locals1"], ["US_LOCALS1", "WUNW-DT.us_locals1"], ["US_LOCALS1", "WUNE-DT.us_locals1"], ["US_LOCALS1", "WUNP-DT.us_locals1"]], "aliases": ["W41DI-D.us_locals1", "WUNE-DT.us_locals1", "WUNM-DT.us_locals1", "WUNP-DT.us_locals1", "WUNW-DT.us_locals1"]},
    "W42DJ.us": {"display": "W42DJ-D", "sources": [["US_LOCALS1", "W42DJ-D.us_locals1"], ["US_LOCALS1", "WKMG-DT.us_locals1"]], "aliases": ["W42DJ-D.us_locals1", "WKMG-DT.us_locals1"]},
    "W46DF.us": {"display": "W46DF-D", "sources": [["US_LOCALS1", "W46DF-D.us_locals1"]], "aliases": ["W46DF-D.us_locals1"]},
    "W47AO.us": {"display": "W47AO-D", "sources": [["US_LOCALS1", "W47AO-D.us_locals1"], ["US_LOCALS1", "WYLN-CD.us_locals1"]], "aliases": ["W47AO-D.us_locals1", "WYLN-CD.us_locals1"]},
    "W47DY.us": {"display": "W47DY-D", "sources": [["US_LOCALS1", "W47DY-D.us_locals1"], ["US_LOCALS1", "WHNS-DT.us_locals1"]], "aliases": ["W47DY-D.us_locals1", "WHNS-DT.us_locals1"]},
    "W47EI.us": {"display": "W47EI-D", "sources": [["US_LOCALS1", "W47EI-D.us_locals1"]], "aliases": ["W47EI-D.us_locals1"]},
    "W51EG.us": {"display": "W51EG-D", "sources": [["US_LOCALS1", "W51EG-D.us_locals1"], ["US_LOCALS1", "WSWP-DT.us_locals1"], ["US_LOCALS1", "W23DR-D.us_locals1"], ["US_LOCALS1", "WVPB-DT.us_locals1"], ["US_LOCALS1", "WNPB-DT.us_locals1"], ["US_LOCALS1", "W08EE-D.us_locals1"], ["US_LOCALS1", "W29DP-D.us_locals1"]], "aliases": ["W08EE-D.us_locals1", "W23DR-D.us_locals1", "W29DP-D.us_locals1", "W51EG-D.us_locals1", "WNPB-DT.us_locals1", "WSWP-DT.us_locals1", "WVPB-DT.us_locals1"]},
    "WAAY.us": {"display": "WAAY-DT", "sources": [["US_LOCALS1", "WAAY-DT.us_locals1"]], "aliases": ["WAAY-DT.us_locals1"]},
    "WABC.us": {"display": "WABC (ABC) New York", "sources": [["US_LOCALS1", "WABC-DT.us_locals1"]], "aliases": ["WABC-DT.us_locals1"]},
    "WABE.us": {"display": "WABE-DT", "sources": [["US_LOCALS1", "WABE-DT.us_locals1"]], "aliases": ["WABE-DT.us_locals1"]},
    "WABG.us": {"display": "WABG-DT", "sources": [["US_LOCALS1", "WABG-DT.us_locals1"]], "aliases": ["WABG-DT.us_locals1"]},
    "WABI.us": {"display": "WABI-DT", "sources": [["US_LOCALS1", "WABI-DT.us_locals1"]], "aliases": ["WABI-DT.us_locals1"]},
    "WABM.us": {"display": "WABM-DT", "sources": [["US_LOCALS1", "WABM-DT.us_locals1"]], "aliases": ["WABM-DT.us_locals1"]},
    "WACH.us": {"display": "WACH-DT", "sources": [["US_LOCALS1", "WACH-DT.us_locals1"]], "aliases": ["WACH-DT.us_locals1"]},
    "WACX.us": {"display": "WACX-LD", "sources": [["US_LOCALS1", "WACX-LD.us_locals1"], ["US_LOCALS1", "W40CQ-D.us_locals1"], ["US_LOCALS1", "WACX-DT.us_locals1"], ["US_LOCALS1", "WGCT-LD.us_locals1"]], "aliases": ["W40CQ-D.us_locals1", "WACX-DT.us_locals1", "WACX-LD.us_locals1", "WGCT-LD.us_locals1"]},
    "WACY.us": {"display": "WACY-DT", "sources": [["US_LOCALS1", "WACY-DT.us_locals1"]], "aliases": ["WACY-DT.us_locals1"]},
    "WADL.us": {"display": "WADL-DT", "sources": [["US_LOCALS1", "WADL-DT.us_locals1"]], "aliases": ["WADL-DT.us_locals1"]},
    "WAFB.us": {"display": "WAFB-DT", "sources": [["US_LOCALS1", "WAFB-DT.us_locals1"]], "aliases": ["WAFB-DT.us_locals1"]},
    "WAFF.us": {"display": "WAFF-DT", "sources": [["US_LOCALS1", "WAFF-DT.us_locals1"]], "aliases": ["WAFF-DT.us_locals1"]},
    "WAGA.us": {"display": "WAGA (FOX) Atlanta", "sources": [["US_LOCALS1", "WAGA-DT.us_locals1"]], "aliases": ["WAGA-DT.us_locals1"]},
    "WAGC.us": {"display": "WAGC-LD", "sources": [["US_LOCALS1", "WAGC-LD.us_locals1"]], "aliases": ["WAGC-LD.us_locals1"]},
    "WAGM.us": {"display": "WAGM-DT", "sources": [["US_LOCALS1", "WAGM-DT.us_locals1"]], "aliases": ["WAGM-DT.us_locals1"]},
    "WAGT.us": {"display": "WAGT-CD", "sources": [["US_LOCALS1", "WAGT-CD.us_locals1"]], "aliases": ["WAGT-CD.us_locals1"]},
    "WAGV.us": {"display": "WAGV-DT", "sources": [["US_LOCALS1", "WAGV-DT.us_locals1"], ["US_LOCALS1", "WLFG-DT.us_locals1"], ["US_LOCALS1", "WLFB-DT.us_locals1"], ["US_LOCALS1", "WEZK-LD.us_locals1"]], "aliases": ["WAGV-DT.us_locals1", "WEZK-LD.us_locals1", "WLFB-DT.us_locals1", "WLFG-DT.us_locals1"]},
    "WAKA.us": {"display": "WAKA-DT", "sources": [["US_LOCALS1", "WAKA-DT.us_locals1"]], "aliases": ["WAKA-DT.us_locals1"]},
    "WALA.us": {"display": "WALA-DT", "sources": [["US_LOCALS1", "WALA-DT.us_locals1"]], "aliases": ["WALA-DT.us_locals1"]},
    "WALB.2.us": {"display": "WALB-DT2", "sources": [["US_LOCALS1", "WALB-DT2.us_locals1"]], "aliases": ["WALB-DT2.us_locals1"]},
    "WALB.us": {"display": "WALB-DT", "sources": [["US_LOCALS1", "WALB-DT.us_locals1"]], "aliases": ["WALB-DT.us_locals1"]},
    "WALE.us": {"display": "WALE-LD", "sources": [["US_LOCALS1", "WALE-LD.us_locals1"]], "aliases": ["WALE-LD.us_locals1"]},
    "WALV.us": {"display": "WALV-CD", "sources": [["US_LOCALS1", "WALV-CD.us_locals1"]], "aliases": ["WALV-CD.us_locals1"]},
    "WAMI.us": {"display": "WAMI-DT", "sources": [["US_LOCALS1", "WAMI-DT.us_locals1"]], "aliases": ["WAMI-DT.us_locals1"]},
    "WANE.us": {"display": "WANE-DT", "sources": [["US_LOCALS1", "WANE-DT.us_locals1"]], "aliases": ["WANE-DT.us_locals1"]},
    "WANF.us": {"display": "WANF (Atlanta News First) Atlanta", "sources": [["US_LOCALS1", "WANF-DT.us_locals1"]], "aliases": ["WANF-DT.us_locals1"]},
    "WANN.30.us": {"display": "WANN-D30", "sources": [["US_LOCALS1", "WANN-D30.us_locals1"]], "aliases": ["WANN-D30.us_locals1"]},
    "WAPA.America.us": {"display": "WAPA America", "sources": [["US2", "WAPA.America.us2"]], "aliases": ["WAPA.America.us2"]},
    "WAPT.4.us": {"display": "WAPT-DT4", "sources": [["US_LOCALS1", "WAPT-DT4.us_locals1"]], "aliases": ["WAPT-DT4.us_locals1"]},
    "WAPT.us": {"display": "WAPT-DT", "sources": [["US_LOCALS1", "WAPT-DT.us_locals1"]], "aliases": ["WAPT-DT.us_locals1"]},
    "WAQP.us": {"display": "WAQP-DT", "sources": [["US_LOCALS1", "WAQP-DT.us_locals1"]], "aliases": ["WAQP-DT.us_locals1"]},
    "WARP.us": {"display": "WARP-CD", "sources": [["US_LOCALS1", "WARP-CD.us_locals1"]], "aliases": ["WARP-CD.us_locals1"]},
    "WASA.us": {"display": "WASA-LD", "sources": [["US_LOCALS1", "WASA-LD.us_locals1"], ["US_LOCALS1", "WYGA-CD.us_locals1"]], "aliases": ["WASA-LD.us_locals1", "WYGA-CD.us_locals1"]},
    "WATC.us": {"display": "WATC-DT", "sources": [["US_LOCALS1", "WATC-DT.us_locals1"], ["US_LOCALS1", "WHDS-LD.us_locals1"]], "aliases": ["WATC-DT.us_locals1", "WHDS-LD.us_locals1"]},
    "WATE.us": {"display": "WATE-DT", "sources": [["US_LOCALS1", "WATE-DT.us_locals1"]], "aliases": ["WATE-DT.us_locals1"]},
    "WATL.us": {"display": "WATL-DT", "sources": [["US_LOCALS1", "WATL-DT.us_locals1"]], "aliases": ["WATL-DT.us_locals1"]},
    "WATM.us": {"display": "WATM-DT", "sources": [["US_LOCALS1", "WATM-DT.us_locals1"]], "aliases": ["WATM-DT.us_locals1"]},
    "WATN.us": {"display": "WATN-DT", "sources": [["US_LOCALS1", "WATN-DT.us_locals1"]], "aliases": ["WATN-DT.us_locals1"]},
    "WAUG.us": {"display": "WAUG-LD", "sources": [["US_LOCALS1", "WAUG-LD.us_locals1"], ["US_LOCALS1", "KDBK-LD.us_locals1"], ["US_LOCALS1", "WQMK-DT.us_locals1"], ["US_LOCALS1", "WNYN-LD.us_locals1"], ["US_LOCALS1", "WBON-LD.us_locals1"], ["US_LOCALS1", "WEPT-CD.us_locals1"], ["US_LOCALS1", "WNYJ-LD.us_locals1"], ["US_LOCALS1", "K20JS-D.us_locals1"]], "aliases": ["K20JS-D.us_locals1", "KDBK-LD.us_locals1", "WAUG-LD.us_locals1", "WBON-LD.us_locals1", "WEPT-CD.us_locals1", "WNYJ-LD.us_locals1", "WNYN-LD.us_locals1", "WQMK-DT.us_locals1"]},
    "WAVE.us": {"display": "WAVE-DT", "sources": [["US_LOCALS1", "WAVE-DT.us_locals1"]], "aliases": ["WAVE-DT.us_locals1"]},
    "WAVY.us": {"display": "WAVY-DT", "sources": [["US_LOCALS1", "WAVY-DT.us_locals1"], ["US_LOCALS1", "W18EG-D.us_locals1"], ["US_LOCALS1", "WKTD-CD.us_locals1"], ["US_LOCALS1", "WITD-CD.us_locals1"]], "aliases": ["W18EG-D.us_locals1", "WAVY-DT.us_locals1", "WITD-CD.us_locals1", "WKTD-CD.us_locals1"]},
    "WAWV.us": {"display": "WAWV-DT", "sources": [["US_LOCALS1", "WAWV-DT.us_locals1"]], "aliases": ["WAWV-DT.us_locals1"]},
    "WAXN.us": {"display": "WAXN-DT", "sources": [["US_LOCALS1", "WAXN-DT.us_locals1"], ["US_LOCALS1", "WAXN-LD.us_locals1"]], "aliases": ["WAXN-DT.us_locals1", "WAXN-LD.us_locals1"]},
    "WBAL.us": {"display": "WBAL-DT", "sources": [["US_LOCALS1", "WBAL-DT.us_locals1"]], "aliases": ["WBAL-DT.us_locals1"]},
    "WBAY.us": {"display": "WBAY-DT", "sources": [["US_LOCALS1", "WBAY-DT.us_locals1"]], "aliases": ["WBAY-DT.us_locals1"]},
    "WBBH.us": {"display": "WBBH-DT", "sources": [["US_LOCALS1", "WBBH-DT.us_locals1"]], "aliases": ["WBBH-DT.us_locals1"]},
    "WBBJ.3.us": {"display": "WBBJ-DT3", "sources": [["US_LOCALS1", "WBBJ-DT3.us_locals1"]], "aliases": ["WBBJ-DT3.us_locals1"]},
    "WBBJ.us": {"display": "WBBJ-DT", "sources": [["US_LOCALS1", "WBBJ-DT.us_locals1"]], "aliases": ["WBBJ-DT.us_locals1"]},
    "WBBM.us": {"display": "WBBM (CBS) Chicago", "sources": [["US_LOCALS1", "WBBM-DT.us_locals1"]], "aliases": ["WBBM-DT.us_locals1"]},
    "WBBZ.us": {"display": "WBBZ-DT", "sources": [["US_LOCALS1", "WBBZ-DT.us_locals1"]], "aliases": ["WBBZ-DT.us_locals1"]},
    "WBDT.us": {"display": "WBDT-DT", "sources": [["US_LOCALS1", "WBDT-DT.us_locals1"]], "aliases": ["WBDT-DT.us_locals1"]},
    "WBEC.us": {"display": "WBEC-DT", "sources": [["US_LOCALS1", "WBEC-DT.us_locals1"]], "aliases": ["WBEC-DT.us_locals1"]},
    "WBFF.us": {"display": "WBFF-DT", "sources": [["US_LOCALS1", "WBFF-DT.us_locals1"]], "aliases": ["WBFF-DT.us_locals1"]},
    "WBFS.us": {"display": "WBFS-DT", "sources": [["US_LOCALS1", "WBFS-DT.us_locals1"]], "aliases": ["WBFS-DT.us_locals1"]},
    "WBGH.us": {"display": "WBGH-CD", "sources": [["US_LOCALS1", "WBGH-CD.us_locals1"]], "aliases": ["WBGH-CD.us_locals1"]},
    "WBGR.us": {"display": "WBGR-LD", "sources": [["US_LOCALS1", "WBGR-LD.us_locals1"]], "aliases": ["WBGR-LD.us_locals1"]},
    "WBGT.us": {"display": "WBGT-CD", "sources": [["US_LOCALS1", "WBGT-CD.us_locals1"]], "aliases": ["WBGT-CD.us_locals1"]},
    "WBGU.us": {"display": "WBGU-DT", "sources": [["US_LOCALS1", "WBGU-DT.us_locals1"], ["US_LOCALS1", "WGTE-DT.us_locals1"]], "aliases": ["WBGU-DT.us_locals1", "WGTE-DT.us_locals1"]},
    "WBIR.us": {"display": "WBIR-DT", "sources": [["US_LOCALS1", "WBIR-DT.us_locals1"]], "aliases": ["WBIR-DT.us_locals1"]},
    "WBKB.3.us": {"display": "WBKB-DT3", "sources": [["US_LOCALS1", "WBKB-DT3.us_locals1"]], "aliases": ["WBKB-DT3.us_locals1"]},
    "WBKB.us": {"display": "WBKB-DT", "sources": [["US_LOCALS1", "WBKB-DT.us_locals1"]], "aliases": ["WBKB-DT.us_locals1"]},
    "WBKI.us": {"display": "WBKI-DT", "sources": [["US_LOCALS1", "WBKI-DT.us_locals1"]], "aliases": ["WBKI-DT.us_locals1"]},
    "WBKO.us": {"display": "WBKO-DT", "sources": [["US_LOCALS1", "WBKO-DT.us_locals1"]], "aliases": ["WBKO-DT.us_locals1"]},
    "WBKP.us": {"display": "WBKP-DT", "sources": [["US_LOCALS1", "WBKP-DT.us_locals1"]], "aliases": ["WBKP-DT.us_locals1"]},
    "WBLZ.us": {"display": "WBLZ-LD", "sources": [["US_LOCALS1", "WBLZ-LD.us_locals1"]], "aliases": ["WBLZ-LD.us_locals1"]},
    "WBMA.us": {"display": "WBMA-LD", "sources": [["US_LOCALS1", "WBMA-LD.us_locals1"], ["US_LOCALS1", "WABM-DT2.us_locals1"]], "aliases": ["WABM-DT2.us_locals1", "WBMA-LD.us_locals1"]},
    "WBMM.us": {"display": "WBMM-DT", "sources": [["US_LOCALS1", "WBMM-DT.us_locals1"]], "aliases": ["WBMM-DT.us_locals1"]},
    "WBNA.us": {"display": "WBNA-DT", "sources": [["US_LOCALS1", "WBNA-DT.us_locals1"]], "aliases": ["WBNA-DT.us_locals1"]},
    "WBND.us": {"display": "WBND-LD", "sources": [["US_LOCALS1", "WBND-LD.us_locals1"]], "aliases": ["WBND-LD.us_locals1"]},
    "WBNG.us": {"display": "WBNG-DT", "sources": [["US_LOCALS1", "WBNG-DT.us_locals1"]], "aliases": ["WBNG-DT.us_locals1"]},
    "WBNS.us": {"display": "WBNS-DT", "sources": [["US_LOCALS1", "WBNS-DT.us_locals1"]], "aliases": ["WBNS-DT.us_locals1"]},
    "WBNX.us": {"display": "WBNX-DT", "sources": [["US_LOCALS1", "WBNX-DT.us_locals1"]], "aliases": ["WBNX-DT.us_locals1"]},
    "WBOC.us": {"display": "WBOC-DT", "sources": [["US_LOCALS1", "WBOC-DT.us_locals1"]], "aliases": ["WBOC-DT.us_locals1"]},
    "WBOY.us": {"display": "WBOY-DT", "sources": [["US_LOCALS1", "WBOY-DT.us_locals1"]], "aliases": ["WBOY-DT.us_locals1"]},
    "WBPI.us": {"display": "WBPI-CD", "sources": [["US_LOCALS1", "WBPI-CD.us_locals1"]], "aliases": ["WBPI-CD.us_locals1"]},
    "WBPN.us": {"display": "WBPN-LD", "sources": [["US_LOCALS1", "WBPN-LD.us_locals1"]], "aliases": ["WBPN-LD.us_locals1"]},
    "WBQP.us": {"display": "WBQP-CD", "sources": [["US_LOCALS1", "WBQP-CD.us_locals1"]], "aliases": ["WBQP-CD.us_locals1"]},
    "WBRA.us": {"display": "WBRA-DT", "sources": [["US_LOCALS1", "WBRA-DT.us_locals1"]], "aliases": ["WBRA-DT.us_locals1"]},
    "WBRC.us": {"display": "WBRC-DT", "sources": [["US_LOCALS1", "WBRC-DT.us_locals1"]], "aliases": ["WBRC-DT.us_locals1"]},
    "WBRE.us": {"display": "WBRE-DT", "sources": [["US_LOCALS1", "WBRE-DT.us_locals1"]], "aliases": ["WBRE-DT.us_locals1"]},
    "WBRL.us": {"display": "WBRL-CD", "sources": [["US_LOCALS1", "WBRL-CD.us_locals1"]], "aliases": ["WBRL-CD.us_locals1"]},
    "WBRZ.us": {"display": "WBRZ-DT", "sources": [["US_LOCALS1", "WBRZ-DT.us_locals1"]], "aliases": ["WBRZ-DT.us_locals1"]},
    "WBSF.us": {"display": "WBSF-DT", "sources": [["US_LOCALS1", "WBSF-DT.us_locals1"]], "aliases": ["WBSF-DT.us_locals1"]},
    "WBTS.us": {"display": "WBTS (NBC) Boston", "sources": [["US_LOCALS1", "WBTS-CD.us_locals1"]], "aliases": ["WBTS-CD.us_locals1"]},
    "WBTV.us": {"display": "WBTV-DT", "sources": [["US_LOCALS1", "WBTV-DT.us_locals1"]], "aliases": ["WBTV-DT.us_locals1"]},
    "WBTW.us": {"display": "WBTW-DT", "sources": [["US_LOCALS1", "WBTW-DT.us_locals1"]], "aliases": ["WBTW-DT.us_locals1"]},
    "WBUI.us": {"display": "WBUI-DT", "sources": [["US_LOCALS1", "WBUI-DT.us_locals1"]], "aliases": ["WBUI-DT.us_locals1"]},
    "WBUP.us": {"display": "WBUP-DT", "sources": [["US_LOCALS1", "WBUP-DT.us_locals1"], ["US_LOCALS1", "WJMN-DT.us_locals1"]], "aliases": ["WBUP-DT.us_locals1", "WJMN-DT.us_locals1"]},
    "WBVJ.us": {"display": "WBVJ-CD", "sources": [["US_LOCALS1", "WBVJ-CD.us_locals1"], ["US_LOCALS1", "WTWC-DT.us_locals1"]], "aliases": ["WBVJ-CD.us_locals1", "WTWC-DT.us_locals1"]},
    "WBWP.us": {"display": "WBWP-LD", "sources": [["US_LOCALS1", "WBWP-LD.us_locals1"]], "aliases": ["WBWP-LD.us_locals1"]},
    "WBXC.us": {"display": "WBXC-CD", "sources": [["US_LOCALS1", "WBXC-CD.us_locals1"], ["US_LOCALS1", "K18BN-D.us_locals1"], ["US_LOCALS1", "KRFT-LD.us_locals1"]], "aliases": ["K18BN-D.us_locals1", "KRFT-LD.us_locals1", "WBXC-CD.us_locals1"]},
    "WBXF.us": {"display": "WBXF-CD", "sources": [["US_LOCALS1", "WBXF-CD.us_locals1"], ["US_LOCALS1", "WUWT-CD.us_locals1"], ["US_LOCALS1", "K28NT-D.us_locals1"], ["US_LOCALS1", "KSMI-LD.us_locals1"], ["US_LOCALS1", "KRTX-LD.us_locals1"], ["US_LOCALS1", "KKTW-LD.us_locals1"], ["US_LOCALS1", "K35NR-D.us_locals1"], ["US_LOCALS1", "WSWH-LD.us_locals1"]], "aliases": ["K28NT-D.us_locals1", "K35NR-D.us_locals1", "KKTW-LD.us_locals1", "KRTX-LD.us_locals1", "KSMI-LD.us_locals1", "WBXF-CD.us_locals1", "WSWH-LD.us_locals1", "WUWT-CD.us_locals1"]},
    "WBXH.us": {"display": "WBXH-CD", "sources": [["US_LOCALS1", "WBXH-CD.us_locals1"]], "aliases": ["WBXH-CD.us_locals1"]},
    "WBXI.us": {"display": "WBXI-CD", "sources": [["US_LOCALS1", "WBXI-CD.us_locals1"]], "aliases": ["WBXI-CD.us_locals1"]},
    "WBXJ.us": {"display": "WBXJ-CD", "sources": [["US_LOCALS1", "WBXJ-CD.us_locals1"]], "aliases": ["WBXJ-CD.us_locals1"]},
    "WBXN.us": {"display": "WBXN-CD", "sources": [["US_LOCALS1", "WBXN-CD.us_locals1"], ["US_LOCALS1", "WUPL-DT.us_locals1"]], "aliases": ["WBXN-CD.us_locals1", "WUPL-DT.us_locals1"]},
    "WBXX.us": {"display": "WBXX-DT", "sources": [["US_LOCALS1", "WBXX-DT.us_locals1"]], "aliases": ["WBXX-DT.us_locals1"]},
    "WBXZ.us": {"display": "WBXZ-LD", "sources": [["US_LOCALS1", "WBXZ-LD.us_locals1"]], "aliases": ["WBXZ-LD.us_locals1"]},
    "WBZ.us": {"display": "WBZ (CBS) Boston", "sources": [["US_LOCALS1", "WBZ-DT.us_locals1"]], "aliases": ["WBZ-DT.us_locals1"]},
    "WBZY.us": {"display": "WBZY-FM", "sources": [["US_LOCALS1", "WBZY-FM.us_locals1"]], "aliases": ["WBZY-FM.us_locals1"]},
    "WCAU.us": {"display": "WCAU (NBC) Philadelphia", "sources": [["US_LOCALS1", "WCAU-DT.us_locals1"]], "aliases": ["WCAU-DT.us_locals1"]},
    "WCAV.us": {"display": "WCAV-DT", "sources": [["US_LOCALS1", "WCAV-DT.us_locals1"]], "aliases": ["WCAV-DT.us_locals1"]},
    "WCAY.us": {"display": "WCAY-CD", "sources": [["US_LOCALS1", "WCAY-CD.us_locals1"]], "aliases": ["WCAY-CD.us_locals1"]},
    "WCBD.us": {"display": "WCBD-DT", "sources": [["US_LOCALS1", "WCBD-DT.us_locals1"]], "aliases": ["WCBD-DT.us_locals1"]},
    "WCBI.us": {"display": "WCBI-DT", "sources": [["US_LOCALS1", "WCBI-DT.us_locals1"]], "aliases": ["WCBI-DT.us_locals1"]},
    "WCBS.us": {"display": "WCBS (CBS) New York", "sources": [["US_LOCALS1", "WCBS-DT_.us_locals1"], ["US_LOCALS1", "WCBS-LD.us_locals1"], ["US_LOCALS1", "WCBS-DT.us_locals1"]], "aliases": ["WCBS-DT.us_locals1", "WCBS-DT_.us_locals1", "WCBS-LD.us_locals1"]},
    "WCCB.us": {"display": "WCCB-DT", "sources": [["US_LOCALS1", "WCCB-DT.us_locals1"]], "aliases": ["WCCB-DT.us_locals1"]},
    "WCCT.us": {"display": "WCCT-DT", "sources": [["US_LOCALS1", "WCCT-DT.us_locals1"]], "aliases": ["WCCT-DT.us_locals1"]},
    "WCCU.us": {"display": "WCCU-DT", "sources": [["US_LOCALS1", "WCCU-DT.us_locals1"]], "aliases": ["WCCU-DT.us_locals1"]},
    "WCCV.us": {"display": "WCCV-DT", "sources": [["US_LOCALS1", "WCCV-DT.us_locals1"], ["US_LOCALS1", "WVSN-DT.us_locals1"]], "aliases": ["WCCV-DT.us_locals1", "WVSN-DT.us_locals1"]},
    "WCEA.us": {"display": "WCEA-LD", "sources": [["US_LOCALS1", "WCEA-LD.us_locals1"]], "aliases": ["WCEA-LD.us_locals1"]},
    "WCEE.us": {"display": "WCEE-LD", "sources": [["US_LOCALS1", "WCEE-LD.us_locals1"]], "aliases": ["WCEE-LD.us_locals1"]},
    "WCET.us": {"display": "WCET-DT", "sources": [["US_LOCALS1", "WCET-DT.us_locals1"]], "aliases": ["WCET-DT.us_locals1"]},
    "WCFE.us": {"display": "WCFE-DT", "sources": [["US_LOCALS1", "WCFE-DT.us_locals1"], ["US_LOCALS1", "W25BT-D.us_locals1"]], "aliases": ["W25BT-D.us_locals1", "WCFE-DT.us_locals1"]},
    "WCHS.2.us": {"display": "WCHS-DT2", "sources": [["US_LOCALS1", "WCHS-DT2.us_locals1"]], "aliases": ["WCHS-DT2.us_locals1"]},
    "WCHS.us": {"display": "WCHS-DT", "sources": [["US_LOCALS1", "WCHS-DT.us_locals1"]], "aliases": ["WCHS-DT.us_locals1"]},
    "WCIA.us": {"display": "WCIA-DT", "sources": [["US_LOCALS1", "WCIA-DT.us_locals1"]], "aliases": ["WCIA-DT.us_locals1"]},
    "WCIU.us": {"display": "WCIU-DT", "sources": [["US_LOCALS1", "WCIU-DT.us_locals1"]], "aliases": ["WCIU-DT.us_locals1"]},
    "WCIV.2.us": {"display": "WCIV-DT2", "sources": [["US_LOCALS1", "WCIV-DT2.us_locals1"]], "aliases": ["WCIV-DT2.us_locals1"]},
    "WCIV.us": {"display": "WCIV-DT", "sources": [["US_LOCALS1", "WCIV-DT.us_locals1"]], "aliases": ["WCIV-DT.us_locals1"]},
    "WCIX.us": {"display": "WCIX-DT", "sources": [["US_LOCALS1", "WCIX-DT.us_locals1"]], "aliases": ["WCIX-DT.us_locals1"]},
    "WCJB.us": {"display": "WCJB-DT", "sources": [["US_LOCALS1", "WCJB-DT.us_locals1"]], "aliases": ["WCJB-DT.us_locals1"]},
    "WCKV.us": {"display": "WCKV-LD", "sources": [["US_LOCALS1", "WCKV-LD.us_locals1"]], "aliases": ["WCKV-LD.us_locals1"]},
    "WCLF.us": {"display": "WCLF-DT", "sources": [["US_LOCALS1", "WCLF-DT.us_locals1"]], "aliases": ["WCLF-DT.us_locals1"]},
    "WCMH.us": {"display": "WCMH-DT", "sources": [["US_LOCALS1", "WCMH-DT.us_locals1"]], "aliases": ["WCMH-DT.us_locals1"]},
    "WCML.us": {"display": "WCML-DT", "sources": [["US_LOCALS1", "WCML-DT.us_locals1"], ["US_LOCALS1", "WCMU-DT.us_locals1"], ["US_LOCALS1", "WCMW-DT.us_locals1"], ["US_LOCALS1", "WCMV-DT.us_locals1"]], "aliases": ["WCML-DT.us_locals1", "WCMU-DT.us_locals1", "WCMV-DT.us_locals1", "WCMW-DT.us_locals1"]},
    "WCNC.us": {"display": "WCNC-DT", "sources": [["US_LOCALS1", "WCNC-DT.us_locals1"]], "aliases": ["WCNC-DT.us_locals1"]},
    "WCOV.us": {"display": "WCOV-DT", "sources": [["US_LOCALS1", "WCOV-DT.us_locals1"]], "aliases": ["WCOV-DT.us_locals1"]},
    "WCPO.us": {"display": "WCPO-DT", "sources": [["US_LOCALS1", "WCPO-DT.us_locals1"]], "aliases": ["WCPO-DT.us_locals1"]},
    "WCRN.us": {"display": "WCRN-LD", "sources": [["US_LOCALS1", "WCRN-LD.us_locals1"]], "aliases": ["WCRN-LD.us_locals1"]},
    "WCSC.us": {"display": "WCSC-DT", "sources": [["US_LOCALS1", "WCSC-DT.us_locals1"]], "aliases": ["WCSC-DT.us_locals1"]},
    "WCSH.us": {"display": "WCSH-DT", "sources": [["US_LOCALS1", "WCSH-DT.us_locals1"]], "aliases": ["WCSH-DT.us_locals1"]},
    "WCTE.us": {"display": "WCTE-DT", "sources": [["US_LOCALS1", "WCTE-DT.us_locals1"]], "aliases": ["WCTE-DT.us_locals1"]},
    "WCTI.2.us": {"display": "FOX (WCTI-TV2) New Bern, NC", "sources": [["US_LOCALS1", "FOX.(WCTI-TV2).New.Bern,.NC.us_locals1"]], "aliases": ["FOX.(WCTI-TV2).New.Bern,.NC.us_locals1"]},
    "WCTI.us": {"display": "WCTI-DT", "sources": [["US_LOCALS1", "WCTI-DT.us_locals1"]], "aliases": ["WCTI-DT.us_locals1"]},
    "WCTV.us": {"display": "WCTV-DT", "sources": [["US_LOCALS1", "WCTV-DT.us_locals1"]], "aliases": ["WCTV-DT.us_locals1"]},
    "WCTX.us": {"display": "WCTX-DT", "sources": [["US_LOCALS1", "WCTX-DT.us_locals1"]], "aliases": ["WCTX-DT.us_locals1"]},
    "WCVB.us": {"display": "WCVB (ABC) Boston", "sources": [["US_LOCALS1", "WCVB-DT.us_locals1"]], "aliases": ["WCVB-DT.us_locals1"]},
    "WCVE.us": {"display": "WCVE-DT", "sources": [["US_LOCALS1", "WCVE-DT.us_locals1"], ["US_LOCALS1", "WHTJ-DT.us_locals1"], ["US_LOCALS1", "WVPT-DT.us_locals1"]], "aliases": ["WCVE-DT.us_locals1", "WHTJ-DT.us_locals1", "WVPT-DT.us_locals1"]},
    "WCVI.us": {"display": "WCVI-DT", "sources": [["US_LOCALS1", "WCVI-DT.us_locals1"]], "aliases": ["WCVI-DT.us_locals1"]},
    "WCVW.us": {"display": "WCVW-DT", "sources": [["US_LOCALS1", "WCVW-DT.us_locals1"], ["US_LOCALS1", "WVPY-DT.us_locals1"]], "aliases": ["WCVW-DT.us_locals1", "WVPY-DT.us_locals1"]},
    "WCWF.us": {"display": "WCWF-DT", "sources": [["US_LOCALS1", "WCWF-DT.us_locals1"]], "aliases": ["WCWF-DT.us_locals1"]},
    "WCWG.us": {"display": "WCWG-DT", "sources": [["US_LOCALS1", "WCWG-DT.us_locals1"]], "aliases": ["WCWG-DT.us_locals1"]},
    "WCWJ.us": {"display": "WCWJ-DT", "sources": [["US_LOCALS1", "WCWJ-DT.us_locals1"]], "aliases": ["WCWJ-DT.us_locals1"]},
    "WCWN.us": {"display": "WCWN-DT", "sources": [["US_LOCALS1", "WCWN-DT.us_locals1"]], "aliases": ["WCWN-DT.us_locals1"]},
    "WCWW.us": {"display": "WCWW-LD", "sources": [["US_LOCALS1", "WCWW-LD.us_locals1"]], "aliases": ["WCWW-LD.us_locals1"]},
    "WCYB.3.us": {"display": "WCYB-DT3", "sources": [["US_LOCALS1", "WCYB-DT3.us_locals1"]], "aliases": ["WCYB-DT3.us_locals1"]},
    "WCYB.us": {"display": "WCYB-LD", "sources": [["US_LOCALS1", "WCYB-LD.us_locals1"], ["US_LOCALS1", "WCYB-DT.us_locals1"]], "aliases": ["WCYB-DT.us_locals1", "WCYB-LD.us_locals1"]},
    "WDAF.us": {"display": "WDAF-DT", "sources": [["US_LOCALS1", "WDAF-DT.us_locals1"]], "aliases": ["WDAF-DT.us_locals1"]},
    "WDAM.2.us": {"display": "WDAM-DT2", "sources": [["US_LOCALS1", "WDAM-DT2.us_locals1"]], "aliases": ["WDAM-DT2.us_locals1"]},
    "WDAM.us": {"display": "WDAM-DT", "sources": [["US_LOCALS1", "WDAM-DT.us_locals1"]], "aliases": ["WDAM-DT.us_locals1"]},
    "WDAY.us": {"display": "WDAY-DT", "sources": [["US_LOCALS1", "WDAY-DT.us_locals1"]], "aliases": ["WDAY-DT.us_locals1"]},
    "WDBB.us": {"display": "WDBB-DT", "sources": [["US_LOCALS1", "WDBB-DT.us_locals1"], ["US_LOCALS1", "WTTO-DT.us_locals1"]], "aliases": ["WDBB-DT.us_locals1", "WTTO-DT.us_locals1"]},
    "WDBD.us": {"display": "WDBD-DT", "sources": [["US_LOCALS1", "WDBD-DT.us_locals1"]], "aliases": ["WDBD-DT.us_locals1"]},
    "WDBJ.us": {"display": "WDBJ-DT", "sources": [["US_LOCALS1", "WDBJ-DT.us_locals1"]], "aliases": ["WDBJ-DT.us_locals1"]},
    "WDCA.us": {"display": "WDCA-DT", "sources": [["US_LOCALS1", "WDCA-DT.us_locals1"]], "aliases": ["WDCA-DT.us_locals1"]},
    "WDCQ.us": {"display": "WDCQ-DT", "sources": [["US_LOCALS1", "WDCQ-DT.us_locals1"]], "aliases": ["WDCQ-DT.us_locals1"]},
    "WDCW.us": {"display": "WDCW (CW) Washington", "sources": [["US_LOCALS1", "WDCW-DT.us_locals1"]], "aliases": ["WDCW-DT.us_locals1"]},
    "WDEF.us": {"display": "WDEF-DT", "sources": [["US_LOCALS1", "WDEF-DT.us_locals1"]], "aliases": ["WDEF-DT.us_locals1"]},
    "WDES.us": {"display": "Beach TV (WDES-CD) Destin, FL", "sources": [["US_LOCALS1", "Beach.TV.(WDES-CD).Destin,.FL.us_locals1"]], "aliases": ["Beach.TV.(WDES-CD).Destin,.FL.us_locals1"]},
    "WDFL.us": {"display": "WDFL-LD", "sources": [["US_LOCALS1", "WDFL-LD.us_locals1"], ["US_LOCALS1", "WSVN-DT2.us_locals1"]], "aliases": ["WDFL-LD.us_locals1", "WSVN-DT2.us_locals1"]},
    "WDFX.us": {"display": "WDFX-DT", "sources": [["US_LOCALS1", "WDFX-DT.us_locals1"]], "aliases": ["WDFX-DT.us_locals1"]},
    "WDGA.us": {"display": "WDGA-CD", "sources": [["US_LOCALS1", "WDGA-CD.us_locals1"]], "aliases": ["WDGA-CD.us_locals1"]},
    "WDGT.us": {"display": "WDGT-LD", "sources": [["US_LOCALS1", "WDGT-LD.us_locals1"]], "aliases": ["WDGT-LD.us_locals1"]},
    "WDHN.us": {"display": "WDHN-DT", "sources": [["US_LOCALS1", "WDHN-DT.us_locals1"]], "aliases": ["WDHN-DT.us_locals1"]},
    "WDIV.us": {"display": "WDIV-DT", "sources": [["US_LOCALS1", "WDIV-DT.us_locals1"]], "aliases": ["WDIV-DT.us_locals1"]},
    "WDJT.us": {"display": "WDJT-DT", "sources": [["US_LOCALS1", "WDJT-DT.us_locals1"]], "aliases": ["WDJT-DT.us_locals1"]},
    "WDKA.us": {"display": "WDKA-DT", "sources": [["US_LOCALS1", "WDKA-DT.us_locals1"]], "aliases": ["WDKA-DT.us_locals1"]},
    "WDKT.us": {"display": "WDKT-LD", "sources": [["US_LOCALS1", "WDKT-LD.us_locals1"]], "aliases": ["WDKT-LD.us_locals1"]},
    "WDKY.us": {"display": "WDKY-DT", "sources": [["US_LOCALS1", "WDKY-DT.us_locals1"]], "aliases": ["WDKY-DT.us_locals1"]},
    "WDMR.us": {"display": "WDMR-LD", "sources": [["US_LOCALS1", "WDMR-LD.us_locals1"], ["US_LOCALS1", "WRDM-CD.us_locals1"]], "aliases": ["WDMR-LD.us_locals1", "WRDM-CD.us_locals1"]},
    "WDNI.us": {"display": "WDNI-CD", "sources": [["US_LOCALS1", "WDNI-CD.us_locals1"]], "aliases": ["WDNI-CD.us_locals1"]},
    "WDNV.us": {"display": "WDNV-LD", "sources": [["US_LOCALS1", "WDNV-LD.us_locals1"]], "aliases": ["WDNV-LD.us_locals1"]},
    "WDNZ.us": {"display": "WDNZ-LD", "sources": [["US_LOCALS1", "WDNZ-LD.us_locals1"]], "aliases": ["WDNZ-LD.us_locals1"]},
    "WDPB.us": {"display": "WDPB-DT", "sources": [["US_LOCALS1", "WDPB-DT.us_locals1"], ["US_LOCALS1", "WHYY-DT.us_locals1"]], "aliases": ["WDPB-DT.us_locals1", "WHYY-DT.us_locals1"]},
    "WDRB.us": {"display": "WDRB-DT", "sources": [["US_LOCALS1", "WDRB-DT.us_locals1"]], "aliases": ["WDRB-DT.us_locals1"]},
    "WDSC.us": {"display": "WDSC-DT", "sources": [["US_LOCALS1", "WDSC-DT.us_locals1"]], "aliases": ["WDSC-DT.us_locals1"]},
    "WDSI.us": {"display": "WDSI-DT", "sources": [["US_LOCALS1", "WDSI-DT.us_locals1"]], "aliases": ["WDSI-DT.us_locals1"]},
    "WDSU.us": {"display": "WDSU-DT", "sources": [["US_LOCALS1", "WDSU-DT.us_locals1"]], "aliases": ["WDSU-DT.us_locals1"]},
    "WDTN.us": {"display": "WDTN-DT", "sources": [["US_LOCALS1", "WDTN-DT.us_locals1"]], "aliases": ["WDTN-DT.us_locals1"]},
    "WDTV.us": {"display": "WDTV-DT", "sources": [["US_LOCALS1", "WDTV-DT.us_locals1"]], "aliases": ["WDTV-DT.us_locals1"]},
    "WDVB.us": {"display": "WDVB-CD", "sources": [["US_LOCALS1", "WDVB-CD.us_locals1"]], "aliases": ["WDVB-CD.us_locals1"]},
    "WDVM.us": {"display": "WDVM-DT", "sources": [["US_LOCALS1", "WDVM-DT.us_locals1"]], "aliases": ["WDVM-DT.us_locals1"]},
    "WDWL.us": {"display": "WDWL-DT", "sources": [["US_LOCALS1", "WDWL-DT.us_locals1"]], "aliases": ["WDWL-DT.us_locals1"]},
    "WE.tv.us": {"display": "WE tv", "sources": [["US2", "WE.tv.HD.us2"]], "aliases": ["WE.tv.HD.us2"]},
    "WEAO.us": {"display": "WEAO-DT", "sources": [["US_LOCALS1", "WEAO-DT.us_locals1"], ["US_LOCALS1", "WNEO-DT.us_locals1"]], "aliases": ["WEAO-DT.us_locals1", "WNEO-DT.us_locals1"]},
    "WEAR.2.us": {"display": "WEAR-DT2", "sources": [["US_LOCALS1", "WEAR-DT2.us_locals1"]], "aliases": ["WEAR-DT2.us_locals1"]},
    "WEAR.us": {"display": "WEAR-DT", "sources": [["US_LOCALS1", "WEAR-DT.us_locals1"]], "aliases": ["WEAR-DT.us_locals1"]},
    "WEAU.us": {"display": "WEAU-DT", "sources": [["US_LOCALS1", "WEAU-DT.us_locals1"]], "aliases": ["WEAU-DT.us_locals1"]},
    "WEBA.us": {"display": "WEBA-DT", "sources": [["US_LOCALS1", "WEBA-DT.us_locals1"], ["US_LOCALS1", "WJWJ-DT.us_locals1"], ["US_LOCALS1", "WNEH-DT.us_locals1"], ["US_LOCALS1", "WRJA-DT.us_locals1"], ["US_LOCALS1", "WNTV-DT.us_locals1"], ["US_LOCALS1", "WJPM-DT.us_locals1"], ["US_LOCALS1", "WITV-DT.us_locals1"], ["US_LOCALS1", "WNSC-DT.us_locals1"], ["US_LOCALS1", "WRLK-DT.us_locals1"], ["US_LOCALS1", "WHMC-DT.us_locals1"], ["US_LOCALS1", "WRET-DT.us_locals1"]], "aliases": ["WEBA-DT.us_locals1", "WHMC-DT.us_locals1", "WITV-DT.us_locals1", "WJPM-DT.us_locals1", "WJWJ-DT.us_locals1", "WNEH-DT.us_locals1", "WNSC-DT.us_locals1", "WNTV-DT.us_locals1", "WRET-DT.us_locals1", "WRJA-DT.us_locals1", "WRLK-DT.us_locals1"]},
    "WECN.us": {"display": "WECN-DT", "sources": [["US_LOCALS1", "WECN-DT.us_locals1"]], "aliases": ["WECN-DT.us_locals1"]},
    "WECP.us": {"display": "WECP-LD", "sources": [["US_LOCALS1", "WECP-LD.us_locals1"]], "aliases": ["WECP-LD.us_locals1"]},
    "WECT.us": {"display": "WECT-DT", "sources": [["US_LOCALS1", "WECT-DT.us_locals1"]], "aliases": ["WECT-DT.us_locals1"]},
    "WEDE.us": {"display": "WEDE-CD", "sources": [["US_LOCALS1", "WEDE-CD.us_locals1"]], "aliases": ["WEDE-CD.us_locals1"]},
    "WEDU.us": {"display": "WEDU-DT", "sources": [["US_LOCALS1", "WEDU-DT.us_locals1"]], "aliases": ["WEDU-DT.us_locals1"]},
    "WEDW.us": {"display": "WEDW-DT", "sources": [["US_LOCALS1", "WEDW-DT.us_locals1"], ["US_LOCALS1", "WEDH-DT.us_locals1"], ["US_LOCALS1", "WEDN-DT.us_locals1"]], "aliases": ["WEDH-DT.us_locals1", "WEDN-DT.us_locals1", "WEDW-DT.us_locals1"]},
    "WEEK.2.us": {"display": "WEEK-DT2", "sources": [["US_LOCALS1", "WEEK-DT2.us_locals1"]], "aliases": ["WEEK-DT2.us_locals1"]},
    "WEEK.us": {"display": "WEEK-DT", "sources": [["US_LOCALS1", "WEEK-DT.us_locals1"]], "aliases": ["WEEK-DT.us_locals1"]},
    "WEFG.us": {"display": "WEFG-LD", "sources": [["US_LOCALS1", "WEFG-LD.us_locals1"]], "aliases": ["WEFG-LD.us_locals1"]},
    "WEHT.us": {"display": "WEHT-DT", "sources": [["US_LOCALS1", "WEHT-DT.us_locals1"]], "aliases": ["WEHT-DT.us_locals1"]},
    "WEIJ.us": {"display": "WEIJ-LD", "sources": [["US_LOCALS1", "WEIJ-LD.us_locals1"], ["US_LOCALS1", "WINM-DT.us_locals1"]], "aliases": ["WEIJ-LD.us_locals1", "WINM-DT.us_locals1"]},
    "WEIQ.us": {"display": "WEIQ-DT", "sources": [["US_LOCALS1", "WEIQ-DT.us_locals1"], ["US_LOCALS1", "WFIQ-DT.us_locals1"], ["US_LOCALS1", "WHIQ-DT.us_locals1"], ["US_LOCALS1", "WAIQ-DT.us_locals1"], ["US_LOCALS1", "WGIQ-DT.us_locals1"], ["US_LOCALS1", "WCIQ-DT.us_locals1"], ["US_LOCALS1", "WDIQ-DT.us_locals1"], ["US_LOCALS1", "WBIQ-DT.us_locals1"], ["US_LOCALS1", "WIIQ-DT.us_locals1"]], "aliases": ["WAIQ-DT.us_locals1", "WBIQ-DT.us_locals1", "WCIQ-DT.us_locals1", "WDIQ-DT.us_locals1", "WEIQ-DT.us_locals1", "WFIQ-DT.us_locals1", "WGIQ-DT.us_locals1", "WHIQ-DT.us_locals1", "WIIQ-DT.us_locals1"]},
    "WELU.us": {"display": "WELU-DT", "sources": [["US_LOCALS1", "WELU-DT.us_locals1"]], "aliases": ["WELU-DT.us_locals1"]},
    "WEMT.us": {"display": "WEMT-DT", "sources": [["US_LOCALS1", "WEMT-DT.us_locals1"]], "aliases": ["WEMT-DT.us_locals1"]},
    "WENH.us": {"display": "WENH-DT", "sources": [["US_LOCALS1", "WENH-DT.us_locals1"], ["US_LOCALS1", "WEKW-DT.us_locals1"], ["US_LOCALS1", "WLED-DT.us_locals1"], ["US_LOCALS1", "W50DP-D.us_locals1"]], "aliases": ["W50DP-D.us_locals1", "WEKW-DT.us_locals1", "WENH-DT.us_locals1", "WLED-DT.us_locals1"]},
    "WENY.2.us": {"display": "WENY-DT2", "sources": [["US_LOCALS1", "WENY-DT2.us_locals1"]], "aliases": ["WENY-DT2.us_locals1"]},
    "WENY.us": {"display": "WENY-DT", "sources": [["US_LOCALS1", "WENY-DT.us_locals1"]], "aliases": ["WENY-DT.us_locals1"]},
    "WEPH.us": {"display": "WEPH-DT", "sources": [["US_LOCALS1", "WEPH-DT.us_locals1"]], "aliases": ["WEPH-DT.us_locals1"]},
    "WESH.us": {"display": "WESH-DT", "sources": [["US_LOCALS1", "WESH-DT.us_locals1"], ["US_LOCALS1", "WESH-LD.us_locals1"]], "aliases": ["WESH-DT.us_locals1", "WESH-LD.us_locals1"]},
    "WEST.us": {"display": "WEST", "sources": [["US2", "West.TV.us2"], ["US_LOCALS1", "KAZD-DT.us_locals1"], ["US_LOCALS1", "WGTB-CD.us_locals1"]], "aliases": ["KAZD-DT.us_locals1", "WGTB-CD.us_locals1", "West.TV.us2"]},
    "WETA.us": {"display": "WETA (PBS) Washington", "sources": [["US_LOCALS1", "WETA-DT.us_locals1"]], "aliases": ["WETA-DT.us_locals1"]},
    "WETK.us": {"display": "WETK-DT", "sources": [["US_LOCALS1", "WETK-DT.us_locals1"], ["US_LOCALS1", "WVTB-DT.us_locals1"], ["US_LOCALS1", "WVTA-DT.us_locals1"], ["US_LOCALS1", "WVER-DT.us_locals1"], ["US_LOCALS1", "W20EH-D.us_locals1"]], "aliases": ["W20EH-D.us_locals1", "WETK-DT.us_locals1", "WVER-DT.us_locals1", "WVTA-DT.us_locals1", "WVTB-DT.us_locals1"]},
    "WETM.us": {"display": "WETM-DT", "sources": [["US_LOCALS1", "WETM-DT.us_locals1"]], "aliases": ["WETM-DT.us_locals1"]},
    "WETP.us": {"display": "WETP-DT", "sources": [["US_LOCALS1", "WETP-DT.us_locals1"], ["US_LOCALS1", "WKOP-DT.us_locals1"]], "aliases": ["WETP-DT.us_locals1", "WKOP-DT.us_locals1"]},
    "WEUX.us": {"display": "WEUX-DT", "sources": [["US_LOCALS1", "WEUX-DT.us_locals1"], ["US_LOCALS1", "WLAX-DT.us_locals1"]], "aliases": ["WEUX-DT.us_locals1", "WLAX-DT.us_locals1"]},
    "WEVV.2.us": {"display": "WEVV-DT2", "sources": [["US_LOCALS1", "WEVV-DT2.us_locals1"], ["US_LOCALS1", "W47EE-D.us_locals1"]], "aliases": ["W47EE-D.us_locals1", "WEVV-DT2.us_locals1"]},
    "WEVV.us": {"display": "WEVV-DT", "sources": [["US_LOCALS1", "WEVV-DT.us_locals1"]], "aliases": ["WEVV-DT.us_locals1"]},
    "WEWA.us": {"display": "WEWA-LD", "sources": [["US_LOCALS1", "WEWA-LD.us_locals1"]], "aliases": ["WEWA-LD.us_locals1"]},
    "WEWS.us": {"display": "WEWS-DT", "sources": [["US_LOCALS1", "WEWS-DT.us_locals1"]], "aliases": ["WEWS-DT.us_locals1"]},
    "WFAA.us": {"display": "WFAA (ABC) Dallas-Fort Worth", "sources": [["US_LOCALS1", "WFAA-DT.us_locals1"]], "aliases": ["WFAA-DT.us_locals1"]},
    "WFDC.us": {"display": "WFDC-DT", "sources": [["US_LOCALS1", "WFDC-DT.us_locals1"]], "aliases": ["WFDC-DT.us_locals1"]},
    "WFFC.us": {"display": "WFFC-LD", "sources": [["US_LOCALS1", "WFFC-LD.us_locals1"], ["US_LOCALS1", "W20EJ-D.us_locals1"]], "aliases": ["W20EJ-D.us_locals1", "WFFC-LD.us_locals1"]},
    "WFFF.us": {"display": "WFFF-DT", "sources": [["US_LOCALS1", "WFFF-DT.us_locals1"]], "aliases": ["WFFF-DT.us_locals1"]},
    "WFFT.us": {"display": "WFFT-DT", "sources": [["US_LOCALS1", "WFFT-DT.us_locals1"]], "aliases": ["WFFT-DT.us_locals1"]},
    "WFGC.us": {"display": "WFGC-DT", "sources": [["US_LOCALS1", "WFGC-DT.us_locals1"]], "aliases": ["WFGC-DT.us_locals1"]},
    "WFGX.us": {"display": "WFGX-DT", "sources": [["US_LOCALS1", "WFGX-DT.us_locals1"]], "aliases": ["WFGX-DT.us_locals1"]},
    "WFIE.us": {"display": "WFIE-DT", "sources": [["US_LOCALS1", "WFIE-DT.us_locals1"]], "aliases": ["WFIE-DT.us_locals1"]},
    "WFLA.us": {"display": "WFLA-DT", "sources": [["US_LOCALS1", "WFLA-DT.us_locals1"]], "aliases": ["WFLA-DT.us_locals1"]},
    "WFLD.us": {"display": "WFLD (FOX) Chicago", "sources": [["US_LOCALS1", "WFLD-DT.us_locals1"]], "aliases": ["WFLD-DT.us_locals1"]},
    "WFLI.us": {"display": "WFLI-DT", "sources": [["US_LOCALS1", "WFLI-DT.us_locals1"]], "aliases": ["WFLI-DT.us_locals1"]},
    "WFLX.us": {"display": "WFLX-DT", "sources": [["US_LOCALS1", "WFLX-DT.us_locals1"]], "aliases": ["WFLX-DT.us_locals1"]},
    "WFMJ.us": {"display": "WFMJ-DT", "sources": [["US_LOCALS1", "WFMJ-DT.us_locals1"]], "aliases": ["WFMJ-DT.us_locals1"]},
    "WFMY.us": {"display": "WFMY-DT", "sources": [["US_LOCALS1", "WFMY-DT.us_locals1"]], "aliases": ["WFMY-DT.us_locals1"]},
    "WFMZ.us": {"display": "WFMZ-LD", "sources": [["US_LOCALS1", "WFMZ-LD.us_locals1"], ["US_LOCALS1", "WFMZ-DT.us_locals1"]], "aliases": ["WFMZ-DT.us_locals1", "WFMZ-LD.us_locals1"]},
    "WFNA.us": {"display": "WFNA-DT", "sources": [["US_LOCALS1", "WFNA-DT.us_locals1"]], "aliases": ["WFNA-DT.us_locals1"]},
    "WFND.us": {"display": "WFND-LD", "sources": [["US_LOCALS1", "WFND-LD.us_locals1"]], "aliases": ["WFND-LD.us_locals1"]},
    "WFNY.us": {"display": "WFNY-CD", "sources": [["US_LOCALS1", "WFNY-CD.us_locals1"]], "aliases": ["WFNY-CD.us_locals1"]},
    "WFOR.us": {"display": "WFOR-DT", "sources": [["US_LOCALS1", "WFOR-DT.us_locals1"]], "aliases": ["WFOR-DT.us_locals1"]},
    "WFOX.us": {"display": "WFOX-DT", "sources": [["US_LOCALS1", "WFOX-DT.us_locals1"]], "aliases": ["WFOX-DT.us_locals1"]},
    "WFPA.us": {"display": "WFPA-CD", "sources": [["US_LOCALS1", "WFPA-CD.us_locals1"]], "aliases": ["WFPA-CD.us_locals1"]},
    "WFRV.us": {"display": "WFRV-DT", "sources": [["US_LOCALS1", "WFRV-DT.us_locals1"]], "aliases": ["WFRV-DT.us_locals1"]},
    "WFRZ.us": {"display": "WFRZ-LD", "sources": [["US_LOCALS1", "WFRZ-LD.us_locals1"]], "aliases": ["WFRZ-LD.us_locals1"]},
    "WFSB.us": {"display": "WFSB-DT", "sources": [["US_LOCALS1", "WFSB-DT.us_locals1"]], "aliases": ["WFSB-DT.us_locals1"]},
    "WFSG.us": {"display": "WFSG-DT", "sources": [["US_LOCALS1", "WFSG-DT.us_locals1"], ["US_LOCALS1", "WFSU-DT.us_locals1"]], "aliases": ["WFSG-DT.us_locals1", "WFSU-DT.us_locals1"]},
    "WFSU.2.us": {"display": "WFSU-DT2", "sources": [["US_LOCALS1", "WFSU-DT2.us_locals1"]], "aliases": ["WFSU-DT2.us_locals1"]},
    "WFTS.us": {"display": "WFTS-DT", "sources": [["US_LOCALS1", "WFTS-DT.us_locals1"]], "aliases": ["WFTS-DT.us_locals1"]},
    "WFTT.us": {"display": "WFTT-DT", "sources": [["US_LOCALS1", "WFTT-DT.us_locals1"]], "aliases": ["WFTT-DT.us_locals1"]},
    "WFTV.us": {"display": "WFTV-LD", "sources": [["US_LOCALS1", "WFTV-LD.us_locals1"], ["US_LOCALS1", "WFTV-DT.us_locals1"]], "aliases": ["WFTV-DT.us_locals1", "WFTV-LD.us_locals1"]},
    "WFTX.us": {"display": "WFTX-DT", "sources": [["US_LOCALS1", "WFTX-DT.us_locals1"]], "aliases": ["WFTX-DT.us_locals1"]},
    "WFUT.us": {"display": "WFUT-DT", "sources": [["US_LOCALS1", "WFUT-DT.us_locals1"], ["US_LOCALS1", "WTNC-LD.us_locals1"], ["US_LOCALS1", "KSTR-DT.us_locals1"]], "aliases": ["KSTR-DT.us_locals1", "WFUT-DT.us_locals1", "WTNC-LD.us_locals1"]},
    "WFVX.us": {"display": "WFVX-LD", "sources": [["US_LOCALS1", "WFVX-LD.us_locals1"]], "aliases": ["WFVX-LD.us_locals1"]},
    "WFWA.us": {"display": "WFWA-DT", "sources": [["US_LOCALS1", "WFWA-DT.us_locals1"]], "aliases": ["WFWA-DT.us_locals1"]},
    "WFWG.us": {"display": "WFWG-LD", "sources": [["US_LOCALS1", "WFWG-LD.us_locals1"]], "aliases": ["WFWG-LD.us_locals1"]},
    "WFXB.us": {"display": "WFXB-DT", "sources": [["US_LOCALS1", "WFXB-DT.us_locals1"]], "aliases": ["WFXB-DT.us_locals1"]},
    "WFXG.us": {"display": "WFXG-DT", "sources": [["US_LOCALS1", "WFXG-DT.us_locals1"]], "aliases": ["WFXG-DT.us_locals1"]},
    "WFXI.us": {"display": "WFXI-DT", "sources": [["US_LOCALS1", "WFXI-DT.us_locals1"]], "aliases": ["WFXI-DT.us_locals1"]},
    "WFXL.us": {"display": "WFXL-DT", "sources": [["US_LOCALS1", "WFXL-DT.us_locals1"]], "aliases": ["WFXL-DT.us_locals1"]},
    "WFXP.us": {"display": "WFXP-DT", "sources": [["US_LOCALS1", "WFXP-DT.us_locals1"]], "aliases": ["WFXP-DT.us_locals1"]},
    "WFXQ.us": {"display": "WFXQ-CD", "sources": [["US_LOCALS1", "WFXQ-CD.us_locals1"], ["US_LOCALS1", "WWLP-DT.us_locals1"]], "aliases": ["WFXQ-CD.us_locals1", "WWLP-DT.us_locals1"]},
    "WFXR.us": {"display": "WFXR-DT", "sources": [["US_LOCALS1", "WFXR-DT.us_locals1"]], "aliases": ["WFXR-DT.us_locals1"]},
    "WFXT.us": {"display": "WFXT (FOX) Boston", "sources": [["US_LOCALS1", "WFXT-DT.us_locals1"]], "aliases": ["WFXT-DT.us_locals1"]},
    "WFXU.us": {"display": "WFXU-DT", "sources": [["US_LOCALS1", "WFXU-DT.us_locals1"]], "aliases": ["WFXU-DT.us_locals1"]},
    "WFXV.us": {"display": "WFXV-DT", "sources": [["US_LOCALS1", "WFXV-DT.us_locals1"]], "aliases": ["WFXV-DT.us_locals1"]},
    "WFYI.us": {"display": "WFYI-DT", "sources": [["US_LOCALS1", "WFYI-DT.us_locals1"]], "aliases": ["WFYI-DT.us_locals1"]},
    "WGAL.us": {"display": "WGAL-DT", "sources": [["US_LOCALS1", "WGAL-DT.us_locals1"], ["US_LOCALS1", "WGAL-LD.us_locals1"]], "aliases": ["WGAL-DT.us_locals1", "WGAL-LD.us_locals1"]},
    "WGBC.2.us": {"display": "WGBC-DT2", "sources": [["US_LOCALS1", "WGBC-DT2.us_locals1"]], "aliases": ["WGBC-DT2.us_locals1"]},
    "WGBC.us": {"display": "WGBC-DT", "sources": [["US_LOCALS1", "WGBC-DT.us_locals1"]], "aliases": ["WGBC-DT.us_locals1"]},
    "WGBD.us": {"display": "WGBD-LD", "sources": [["US_LOCALS1", "WGBD-LD.us_locals1"], ["US_LOCALS1", "KOHC-CD.us_locals1"], ["US_LOCALS1", "KVAT-LD.us_locals1"], ["US_LOCALS1", "WUOA-LD.us_locals1"], ["US_LOCALS1", "WATV-LD.us_locals1"], ["US_LOCALS1", "WVEB-LD.us_locals1"], ["US_LOCALS1", "KVDF-CD.us_locals1"]], "aliases": ["KOHC-CD.us_locals1", "KVAT-LD.us_locals1", "KVDF-CD.us_locals1", "WATV-LD.us_locals1", "WGBD-LD.us_locals1", "WUOA-LD.us_locals1", "WVEB-LD.us_locals1"]},
    "WGBH.us": {"display": "WGBH (PBS) Boston", "sources": [["US_LOCALS1", "WGBH-DT.us_locals1"]], "aliases": ["WGBH-DT.us_locals1"]},
    "WGBO.us": {"display": "WGBO-DT", "sources": [["US_LOCALS1", "WGBO-DT.us_locals1"]], "aliases": ["WGBO-DT.us_locals1"]},
    "WGBX.us": {"display": "WGBX-DT", "sources": [["US_LOCALS1", "WGBX-DT.us_locals1"]], "aliases": ["WGBX-DT.us_locals1"]},
    "WGBY.us": {"display": "WGBY-DT", "sources": [["US_LOCALS1", "WGBY-DT.us_locals1"]], "aliases": ["WGBY-DT.us_locals1"]},
    "WGCE.us": {"display": "WGCE-CD", "sources": [["US_LOCALS1", "WGCE-CD.us_locals1"], ["US_LOCALS1", "K33EJ-D.us_locals1"], ["US_LOCALS1", "WYHB-CD.us_locals1"], ["US_LOCALS1", "WDWW-LD.us_locals1"], ["US_LOCALS1", "WYJJ-LD.us_locals1"], ["US_LOCALS1", "KPJO-LD.us_locals1"], ["US_LOCALS1", "KFKY-LD.us_locals1"], ["US_LOCALS1", "KMDF-LD.us_locals1"], ["US_LOCALS1", "KAZH-LD.us_locals1"], ["US_LOCALS1", "KVPX-LD.us_locals1"], ["US_LOCALS1", "W23FC-D.us_locals1"], ["US_LOCALS1", "K21DO-D.us_locals1"], ["US_LOCALS1", "K21OC-D.us_locals1"], ["US_LOCALS1", "KORY-CD.us_locals1"], ["US_LOCALS1", "WCZU-LD.us_locals1"]], "aliases": ["K21DO-D.us_locals1", "K21OC-D.us_locals1", "K33EJ-D.us_locals1", "KAZH-LD.us_locals1", "KFKY-LD.us_locals1", "KMDF-LD.us_locals1", "KORY-CD.us_locals1", "KPJO-LD.us_locals1", "KVPX-LD.us_locals1", "W23FC-D.us_locals1", "WCZU-LD.us_locals1", "WDWW-LD.us_locals1", "WGCE-CD.us_locals1", "WYHB-CD.us_locals1", "WYJJ-LD.us_locals1"]},
    "WGCU.us": {"display": "WGCU-DT", "sources": [["US_LOCALS1", "WGCU-DT.us_locals1"]], "aliases": ["WGCU-DT.us_locals1"]},
    "WGCW.us": {"display": "WGCW-LD", "sources": [["US_LOCALS1", "WGCW-LD.us_locals1"]], "aliases": ["WGCW-LD.us_locals1"]},
    "WGEM.us": {"display": "WGEM-DT", "sources": [["US_LOCALS1", "WGEM-DT.us_locals1"]], "aliases": ["WGEM-DT.us_locals1"]},
    "WGEN.us": {"display": "WGEN-LD", "sources": [["US_LOCALS1", "WGEN-LD.us_locals1"], ["US_LOCALS1", "WGEN-DT.us_locals1"], ["US_LOCALS1", "WVFW-CD.us_locals1"]], "aliases": ["WGEN-DT.us_locals1", "WGEN-LD.us_locals1", "WVFW-CD.us_locals1"]},
    "WGFL.3.us": {"display": "WGFL-DT3", "sources": [["US_LOCALS1", "WGFL-DT3.us_locals1"]], "aliases": ["WGFL-DT3.us_locals1"]},
    "WGFL.us": {"display": "WGFL-DT", "sources": [["US_LOCALS1", "WGFL-DT.us_locals1"]], "aliases": ["WGFL-DT.us_locals1"]},
    "WGGB.2.us": {"display": "WGGB-DT2", "sources": [["US_LOCALS1", "WGGB-DT2.us_locals1"]], "aliases": ["WGGB-DT2.us_locals1"]},
    "WGGB.us": {"display": "WGGB-DT", "sources": [["US_LOCALS1", "WGGB-DT.us_locals1"]], "aliases": ["WGGB-DT.us_locals1"]},
    "WGGN.us": {"display": "WGGN-DT", "sources": [["US_LOCALS1", "WGGN-DT.us_locals1"]], "aliases": ["WGGN-DT.us_locals1"]},
    "WGGS.us": {"display": "WGGS-DT", "sources": [["US_LOCALS1", "WGGS-DT.us_locals1"]], "aliases": ["WGGS-DT.us_locals1"]},
    "WGHP.us": {"display": "WGHP-DT", "sources": [["US_LOCALS1", "WGHP-DT.us_locals1"]], "aliases": ["WGHP-DT.us_locals1"]},
    "WGMB.us": {"display": "WGMB-DT", "sources": [["US_LOCALS1", "WGMB-DT.us_locals1"]], "aliases": ["WGMB-DT.us_locals1"]},
    "WGME.2.us": {"display": "WGME-DT2", "sources": [["US_LOCALS1", "WGME-DT2.us_locals1"]], "aliases": ["WGME-DT2.us_locals1"]},
    "WGME.us": {"display": "WGME-DT", "sources": [["US_LOCALS1", "WGME-DT.us_locals1"]], "aliases": ["WGME-DT.us_locals1"]},
    "WGN.us": {"display": "WGN (CW) Chicago", "sources": [["US_LOCALS1", "WGN-DT.us_locals1"]], "aliases": ["WGN-DT.us_locals1"]},
    "WGNM.us": {"display": "WGNM-DT", "sources": [["US_LOCALS1", "WGNM-DT.us_locals1"]], "aliases": ["WGNM-DT.us_locals1"]},
    "WGNO.us": {"display": "WGNO-DT", "sources": [["US_LOCALS1", "WGNO-DT.us_locals1"]], "aliases": ["WGNO-DT.us_locals1"]},
    "WGNT.us": {"display": "WGNT-DT", "sources": [["US_LOCALS1", "WGNT-DT.us_locals1"]], "aliases": ["WGNT-DT.us_locals1"]},
    "WGPS.us": {"display": "WGPS-LD", "sources": [["US_LOCALS1", "WGPS-LD.us_locals1"], ["US_LOCALS1", "KBZC-LD.us_locals1"], ["US_LOCALS1", "KQRO-LD.us_locals1"], ["US_LOCALS1", "WTNO-CD.us_locals1"], ["US_LOCALS1", "WUEO-LD.us_locals1"], ["US_LOCALS1", "KEHO-LD.us_locals1"], ["US_LOCALS1", "KONV-LD.us_locals1"], ["US_LOCALS1", "W16DQ-D.us_locals1"], ["US_LOCALS1", "KBTU-LD.us_locals1"], ["US_LOCALS1", "WWLM-CD.us_locals1"], ["US_LOCALS1", "KODF-LD.us_locals1"]], "aliases": ["KBTU-LD.us_locals1", "KBZC-LD.us_locals1", "KEHO-LD.us_locals1", "KODF-LD.us_locals1", "KONV-LD.us_locals1", "KQRO-LD.us_locals1", "W16DQ-D.us_locals1", "WGPS-LD.us_locals1", "WTNO-CD.us_locals1", "WUEO-LD.us_locals1", "WWLM-CD.us_locals1"]},
    "WGPT.us": {"display": "WGPT-DT", "sources": [["US_LOCALS1", "WGPT-DT.us_locals1"], ["US_LOCALS1", "WFPT-DT.us_locals1"], ["US_LOCALS1", "WMPB-DT.us_locals1"], ["US_LOCALS1", "WMPT-DT.us_locals1"], ["US_LOCALS1", "WWPB-DT.us_locals1"], ["US_LOCALS1", "WCPB-DT.us_locals1"]], "aliases": ["WCPB-DT.us_locals1", "WFPT-DT.us_locals1", "WGPT-DT.us_locals1", "WMPB-DT.us_locals1", "WMPT-DT.us_locals1", "WWPB-DT.us_locals1"]},
    "WGRZ.us": {"display": "WGRZ-DT", "sources": [["US_LOCALS1", "WGRZ-DT.us_locals1"]], "aliases": ["WGRZ-DT.us_locals1"]},
    "WGSC.us": {"display": "WGSC-CD", "sources": [["US_LOCALS1", "WGSC-CD.us_locals1"]], "aliases": ["WGSC-CD.us_locals1"]},
    "WGSI.us": {"display": "WGSI-CD", "sources": [["US_LOCALS1", "WGSI-CD.us_locals1"]], "aliases": ["WGSI-CD.us_locals1"]},
    "WGSR.us": {"display": "WGSR-LD", "sources": [["US_LOCALS1", "WGSR-LD.us_locals1"]], "aliases": ["WGSR-LD.us_locals1"]},
    "WGST-AM.us": {"display": "WGST-AM", "sources": [["US_LOCALS1", "WGST-AM.us_locals1"]], "aliases": ["WGST-AM.us_locals1"]},
    "WGTQ.us": {"display": "WGTQ-DT", "sources": [["US_LOCALS1", "WGTQ-DT.us_locals1"], ["US_LOCALS1", "WGTU-DT.us_locals1"]], "aliases": ["WGTQ-DT.us_locals1", "WGTU-DT.us_locals1"]},
    "WGVU.us": {"display": "WGVU-DT", "sources": [["US_LOCALS1", "WGVU-DT.us_locals1"], ["US_LOCALS1", "WGVK-DT.us_locals1"]], "aliases": ["WGVK-DT.us_locals1", "WGVU-DT.us_locals1"]},
    "WGXA.2.us": {"display": "WGXA-DT2", "sources": [["US_LOCALS1", "WGXA-DT2.us_locals1"]], "aliases": ["WGXA-DT2.us_locals1"]},
    "WGXA.us": {"display": "WGXA-DT", "sources": [["US_LOCALS1", "WGXA-DT.us_locals1"]], "aliases": ["WGXA-DT.us_locals1"]},
    "WHA.us": {"display": "WHA-DT", "sources": [["US_LOCALS1", "WHA-DT.us_locals1"], ["US_LOCALS1", "W19EN-D.us_locals1"], ["US_LOCALS1", "W24CL-D.us_locals1"], ["US_LOCALS1", "WPNE-DT.us_locals1"], ["US_LOCALS1", "WHRM-DT.us_locals1"], ["US_LOCALS1", "WLEF-DT.us_locals1"], ["US_LOCALS1", "W45CD-D.us_locals1"], ["US_LOCALS1", "WHLA-DT.us_locals1"], ["US_LOCALS1", "WHWC-DT.us_locals1"]], "aliases": ["W19EN-D.us_locals1", "W24CL-D.us_locals1", "W45CD-D.us_locals1", "WHA-DT.us_locals1", "WHLA-DT.us_locals1", "WHRM-DT.us_locals1", "WHWC-DT.us_locals1", "WLEF-DT.us_locals1", "WPNE-DT.us_locals1"]},
    "WHAM.2.us": {"display": "WHAM-DT2", "sources": [["US_LOCALS1", "WHAM-DT2.us_locals1"]], "aliases": ["WHAM-DT2.us_locals1"]},
    "WHAM.us": {"display": "WHAM-DT", "sources": [["US_LOCALS1", "WHAM-DT.us_locals1"]], "aliases": ["WHAM-DT.us_locals1"]},
    "WHAS.us": {"display": "WHAS-DT", "sources": [["US_LOCALS1", "WHAS-DT.us_locals1"]], "aliases": ["WHAS-DT.us_locals1"]},
    "WHBF.us": {"display": "WHBF-LD", "sources": [["US_LOCALS1", "WHBF-LD.us_locals1"], ["US_LOCALS1", "WHBF-DT.us_locals1"]], "aliases": ["WHBF-DT.us_locals1", "WHBF-LD.us_locals1"]},
    "WHBQ.us": {"display": "WHBQ-DT", "sources": [["US_LOCALS1", "WHBQ-DT.us_locals1"]], "aliases": ["WHBQ-DT.us_locals1"]},
    "WHBR.us": {"display": "WHBR-DT", "sources": [["US_LOCALS1", "WHBR-DT.us_locals1"], ["US_LOCALS1", "WVUP-CD.us_locals1"]], "aliases": ["WHBR-DT.us_locals1", "WVUP-CD.us_locals1"]},
    "WHCQ.us": {"display": "WHCQ-LD", "sources": [["US_LOCALS1", "WHCQ-LD.us_locals1"]], "aliases": ["WHCQ-LD.us_locals1"]},
    "WHDF.us": {"display": "WHDF-DT", "sources": [["US_LOCALS1", "WHDF-DT.us_locals1"]], "aliases": ["WHDF-DT.us_locals1"]},
    "WHDH.us": {"display": "WHDH-DT", "sources": [["US_LOCALS1", "WHDH-DT.us_locals1"]], "aliases": ["WHDH-DT.us_locals1"]},
    "WHDN.us": {"display": "WHDN-CD", "sources": [["US_LOCALS1", "WHDN-CD.us_locals1"], ["US_LOCALS1", "WHDT-DT.us_locals1"], ["US_LOCALS1", "WHDT-LD.us_locals1"]], "aliases": ["WHDN-CD.us_locals1", "WHDT-DT.us_locals1", "WHDT-LD.us_locals1"]},
    "WHDO.us": {"display": "WHDO-CD", "sources": [["US_LOCALS1", "WHDO-CD.us_locals1"]], "aliases": ["WHDO-CD.us_locals1"]},
    "WHEC.us": {"display": "WHEC-DT", "sources": [["US_LOCALS1", "WHEC-DT.us_locals1"]], "aliases": ["WHEC-DT.us_locals1"]},
    "WHFL.us": {"display": "WHFL-CD", "sources": [["US_LOCALS1", "WHFL-CD.us_locals1"]], "aliases": ["WHFL-CD.us_locals1"]},
    "WHIG.us": {"display": "WHIG-LD", "sources": [["US_LOCALS1", "WHIG-LD.us_locals1"]], "aliases": ["WHIG-LD.us_locals1"]},
    "WHIO.us": {"display": "WHIO-DT", "sources": [["US_LOCALS1", "WHIO-DT.us_locals1"]], "aliases": ["WHIO-DT.us_locals1"]},
    "WHIZ.2.us": {"display": "WHIZ-DT2", "sources": [["US_LOCALS1", "WHIZ-DT2.us_locals1"]], "aliases": ["WHIZ-DT2.us_locals1"]},
    "WHIZ.us": {"display": "WHIZ-DT", "sources": [["US_LOCALS1", "WHIZ-DT.us_locals1"]], "aliases": ["WHIZ-DT.us_locals1"]},
    "WHLT.us": {"display": "WHLT-DT", "sources": [["US_LOCALS1", "WHLT-DT.us_locals1"]], "aliases": ["WHLT-DT.us_locals1"]},
    "WHNO.us": {"display": "WHNO-DT", "sources": [["US_LOCALS1", "WHNO-DT.us_locals1"]], "aliases": ["WHNO-DT.us_locals1"]},
    "WHNT.us": {"display": "WHNT-DT", "sources": [["US_LOCALS1", "WHNT-DT.us_locals1"]], "aliases": ["WHNT-DT.us_locals1"]},
    "WHO.us": {"display": "WHO-DT", "sources": [["US_LOCALS1", "WHO-DT.us_locals1"]], "aliases": ["WHO-DT.us_locals1"]},
    "WHOI.us": {"display": "WHOI-DT", "sources": [["US_LOCALS1", "WHOI-DT.us_locals1"]], "aliases": ["WHOI-DT.us_locals1"]},
    "WHP.us": {"display": "WHP-DT", "sources": [["US_LOCALS1", "WHP-DT.us_locals1"]], "aliases": ["WHP-DT.us_locals1"]},
    "WHPM.us": {"display": "WHPM-LD", "sources": [["US_LOCALS1", "WHPM-LD.us_locals1"]], "aliases": ["WHPM-LD.us_locals1"]},
    "WHPS.us": {"display": "WHPS-CD", "sources": [["US_LOCALS1", "WHPS-CD.us_locals1"]], "aliases": ["WHPS-CD.us_locals1"]},
    "WHRO.us": {"display": "WHRO-DT", "sources": [["US_LOCALS1", "WHRO-DT.us_locals1"]], "aliases": ["WHRO-DT.us_locals1"]},
    "WHSU.us": {"display": "WHSU-CD", "sources": [["US_LOCALS1", "WHSU-CD.us_locals1"]], "aliases": ["WHSU-CD.us_locals1"]},
    "WHSV.5.us": {"display": "WHSV-DT5", "sources": [["US_LOCALS1", "WHSV-DT5.us_locals1"]], "aliases": ["WHSV-DT5.us_locals1"]},
    "WHSV.us": {"display": "WHSV-DT", "sources": [["US_LOCALS1", "WHSV-DT.us_locals1"], ["US_LOCALS1", "WHSV-CD.us_locals1"], ["US_LOCALS1", "WHSV-LD.us_locals1"], ["US_LOCALS1", "W40AS-D.us_locals1"]], "aliases": ["W40AS-D.us_locals1", "WHSV-CD.us_locals1", "WHSV-DT.us_locals1", "WHSV-LD.us_locals1"]},
    "WHTM.us": {"display": "WHTM-DT", "sources": [["US_LOCALS1", "WHTM-DT.us_locals1"]], "aliases": ["WHTM-DT.us_locals1"]},
    "WHTN.us": {"display": "WHTN-DT", "sources": [["US_LOCALS1", "WHTN-DT.us_locals1"]], "aliases": ["WHTN-DT.us_locals1"]},
    "WHUT.us": {"display": "WHUT-DT", "sources": [["US_LOCALS1", "WHUT-DT.us_locals1"]], "aliases": ["WHUT-DT.us_locals1"]},
    "WHVL.us": {"display": "WHVL-LD", "sources": [["US_LOCALS1", "WHVL-LD.us_locals1"]], "aliases": ["WHVL-LD.us_locals1"]},
    "WIAT.us": {"display": "WIAT-DT", "sources": [["US_LOCALS1", "WIAT-DT.us_locals1"]], "aliases": ["WIAT-DT.us_locals1"]},
    "WIAV.us": {"display": "WIAV-CD", "sources": [["US_LOCALS1", "WIAV-CD.us_locals1"]], "aliases": ["WIAV-CD.us_locals1"]},
    "WIBW.us": {"display": "WIBW-DT", "sources": [["US_LOCALS1", "WIBW-DT.us_locals1"]], "aliases": ["WIBW-DT.us_locals1"]},
    "WICD.us": {"display": "WICD-DT", "sources": [["US_LOCALS1", "WICD-DT.us_locals1"], ["US_LOCALS1", "WICS-DT.us_locals1"]], "aliases": ["WICD-DT.us_locals1", "WICS-DT.us_locals1"]},
    "WICU.us": {"display": "WICU-DT", "sources": [["US_LOCALS1", "WICU-DT.us_locals1"]], "aliases": ["WICU-DT.us_locals1"]},
    "WICZ.us": {"display": "WICZ-DT", "sources": [["US_LOCALS1", "WICZ-DT.us_locals1"]], "aliases": ["WICZ-DT.us_locals1"]},
    "WIDP.us": {"display": "WIDP-DT", "sources": [["US_LOCALS1", "WIDP-DT.us_locals1"]], "aliases": ["WIDP-DT.us_locals1"]},
    "WIFR.us": {"display": "WIFR-LD", "sources": [["US_LOCALS1", "WIFR-LD.us_locals1"]], "aliases": ["WIFR-LD.us_locals1"]},
    "WIIC.us": {"display": "WIIC-LD", "sources": [["US_LOCALS1", "WIIC-LD.us_locals1"]], "aliases": ["WIIC-LD.us_locals1"]},
    "WILL.us": {"display": "WILL-DT", "sources": [["US_LOCALS1", "WILL-DT.us_locals1"]], "aliases": ["WILL-DT.us_locals1"]},
    "WILM.us": {"display": "WILM-LD", "sources": [["US_LOCALS1", "WILM-LD.us_locals1"]], "aliases": ["WILM-LD.us_locals1"]},
    "WILT.us": {"display": "WILT-LD", "sources": [["US_LOCALS1", "WILT-LD.us_locals1"]], "aliases": ["WILT-LD.us_locals1"]},
    "WINK.us": {"display": "WINK-DT", "sources": [["US_LOCALS1", "WINK-DT.us_locals1"]], "aliases": ["WINK-DT.us_locals1"]},
    "WIPB.us": {"display": "WIPB-DT", "sources": [["US_LOCALS1", "WIPB-DT.us_locals1"]], "aliases": ["WIPB-DT.us_locals1"]},
    "WIPM.us": {"display": "WIPM-DT", "sources": [["US_LOCALS1", "WIPM-DT.us_locals1"], ["US_LOCALS1", "WIPR-DT.us_locals1"]], "aliases": ["WIPM-DT.us_locals1", "WIPR-DT.us_locals1"]},
    "WIRE.us": {"display": "WIRE-DT", "sources": [["US_LOCALS1", "WIRE-DT.us_locals1"]], "aliases": ["WIRE-DT.us_locals1"]},
    "WIRP.us": {"display": "WIRP-LD", "sources": [["US_LOCALS1", "WIRP-LD.us_locals1"], ["US_LOCALS1", "WHEH-LD.us_locals1"], ["US_LOCALS1", "KUOC-LD.us_locals1"]], "aliases": ["KUOC-LD.us_locals1", "WHEH-LD.us_locals1", "WIRP-LD.us_locals1"]},
    "WIRT.us": {"display": "WIRT-DT", "sources": [["US_LOCALS1", "WIRT-DT.us_locals1"], ["US_LOCALS1", "WDIO-DT.us_locals1"], ["US_LOCALS1", "K24MT-D.us_locals1"], ["US_LOCALS1", "K40MU-D.us_locals1"]], "aliases": ["K24MT-D.us_locals1", "K40MU-D.us_locals1", "WDIO-DT.us_locals1", "WIRT-DT.us_locals1"]},
    "WIS.2.us": {"display": "WIS-DT2", "sources": [["US_LOCALS1", "WIS-DT2.us_locals1"]], "aliases": ["WIS-DT2.us_locals1"]},
    "WIS.us": {"display": "WIS-DT", "sources": [["US_LOCALS1", "WIS-DT.us_locals1"]], "aliases": ["WIS-DT.us_locals1"]},
    "WISC.us": {"display": "WISC-DT", "sources": [["US_LOCALS1", "WISC-DT.us_locals1"]], "aliases": ["WISC-DT.us_locals1"]},
    "WISE.us": {"display": "WISE-DT", "sources": [["US_LOCALS1", "WISE-DT.us_locals1"]], "aliases": ["WISE-DT.us_locals1"]},
    "WISH.us": {"display": "WISH-DT", "sources": [["US_LOCALS1", "WISH-DT.us_locals1"], ["US_LOCALS1", "WISH-LD.us_locals1"]], "aliases": ["WISH-DT.us_locals1", "WISH-LD.us_locals1"]},
    "WISN.us": {"display": "WISN-DT", "sources": [["US_LOCALS1", "WISN-DT.us_locals1"]], "aliases": ["WISN-DT.us_locals1"]},
    "WITF.us": {"display": "WITF-DT", "sources": [["US_LOCALS1", "WITF-DT.us_locals1"]], "aliases": ["WITF-DT.us_locals1"]},
    "WITI.us": {"display": "WITI-DT", "sources": [["US_LOCALS1", "WITI-DT.us_locals1"]], "aliases": ["WITI-DT.us_locals1"]},
    "WITN.us": {"display": "WITN-DT", "sources": [["US_LOCALS1", "WITN-DT.us_locals1"]], "aliases": ["WITN-DT.us_locals1"]},
    "WIVB.us": {"display": "WIVB-DT", "sources": [["US_LOCALS1", "WIVB-DT.us_locals1"]], "aliases": ["WIVB-DT.us_locals1"]},
    "WIVT.us": {"display": "WIVT-DT", "sources": [["US_LOCALS1", "WIVT-DT.us_locals1"]], "aliases": ["WIVT-DT.us_locals1"]},
    "WIWN.us": {"display": "WIWN-DT", "sources": [["US_LOCALS1", "WIWN-DT.us_locals1"]], "aliases": ["WIWN-DT.us_locals1"]},
    "WIYE.us": {"display": "WIYE-LD", "sources": [["US_LOCALS1", "WIYE-LD.us_locals1"]], "aliases": ["WIYE-LD.us_locals1"]},
    "WJAC.us": {"display": "WJAC-LD", "sources": [["US_LOCALS1", "WJAC-LD.us_locals1"], ["US_LOCALS1", "W42DG-D.us_locals1"], ["US_LOCALS1", "WJAC-DT.us_locals1"]], "aliases": ["W42DG-D.us_locals1", "WJAC-DT.us_locals1", "WJAC-LD.us_locals1"]},
    "WJAL.us": {"display": "WJAL-DT", "sources": [["US_LOCALS1", "WJAL-DT.us_locals1"]], "aliases": ["WJAL-DT.us_locals1"]},
    "WJAR.2.us": {"display": "WJAR-DT2", "sources": [["US_LOCALS1", "WJAR-DT2.us_locals1"]], "aliases": ["WJAR-DT2.us_locals1"]},
    "WJAR.us": {"display": "WJAR-DT", "sources": [["US_LOCALS1", "WJAR-DT.us_locals1"]], "aliases": ["WJAR-DT.us_locals1"]},
    "WJAX.us": {"display": "WJAX-DT", "sources": [["US_LOCALS1", "WJAX-DT.us_locals1"]], "aliases": ["WJAX-DT.us_locals1"]},
    "WJBF.us": {"display": "WJBF-DT", "sources": [["US_LOCALS1", "WJBF-DT.us_locals1"]], "aliases": ["WJBF-DT.us_locals1"]},
    "WJBK.us": {"display": "WJBK-DT", "sources": [["US_LOCALS1", "WJBK-DT.us_locals1"]], "aliases": ["WJBK-DT.us_locals1"]},
    "WJCL.us": {"display": "WJCL-DT", "sources": [["US_LOCALS1", "WJCL-DT.us_locals1"]], "aliases": ["WJCL-DT.us_locals1"]},
    "WJCT.us": {"display": "WJCT-DT", "sources": [["US_LOCALS1", "WJCT-DT.us_locals1"]], "aliases": ["WJCT-DT.us_locals1"]},
    "WJDG.us": {"display": "WJDG-LD", "sources": [["US_LOCALS1", "WJDG-LD.us_locals1"], ["US_LOCALS1", "WJDW-LD.us_locals1"]], "aliases": ["WJDG-LD.us_locals1", "WJDW-LD.us_locals1"]},
    "WJET.us": {"display": "WJET-DT", "sources": [["US_LOCALS1", "WJET-DT.us_locals1"]], "aliases": ["WJET-DT.us_locals1"]},
    "WJGV.us": {"display": "WJGV-CD", "sources": [["US_LOCALS1", "WJGV-CD.us_locals1"]], "aliases": ["WJGV-CD.us_locals1"]},
    "WJHG.us": {"display": "WJHG-DT", "sources": [["US_LOCALS1", "WJHG-DT.us_locals1"]], "aliases": ["WJHG-DT.us_locals1"]},
    "WJHL.2.us": {"display": "WJHL-DT2", "sources": [["US_LOCALS1", "WJHL-DT2.us_locals1"]], "aliases": ["WJHL-DT2.us_locals1"]},
    "WJHL.us": {"display": "WJHL-DT", "sources": [["US_LOCALS1", "WJHL-DT.us_locals1"]], "aliases": ["WJHL-DT.us_locals1"]},
    "WJKT.us": {"display": "WJKT-DT", "sources": [["US_LOCALS1", "WJKT-DT.us_locals1"]], "aliases": ["WJKT-DT.us_locals1"]},
    "WJLA.us": {"display": "WJLA (ABC) Washington", "sources": [["US_LOCALS1", "WJLA-DT.us_locals1"]], "aliases": ["WJLA-DT.us_locals1"]},
    "WJMY.us": {"display": "WJMY-CD", "sources": [["US_LOCALS1", "WJMY-CD.us_locals1"], ["US_LOCALS1", "WBXM-CD.us_locals1"], ["US_LOCALS1", "WMBP-LD.us_locals1"], ["US_LOCALS1", "WTMU-LD.us_locals1"], ["US_LOCALS1", "WTHV-LD.us_locals1"], ["US_LOCALS1", "WTBM-CD.us_locals1"]], "aliases": ["WBXM-CD.us_locals1", "WJMY-CD.us_locals1", "WMBP-LD.us_locals1", "WTBM-CD.us_locals1", "WTHV-LD.us_locals1", "WTMU-LD.us_locals1"]},
    "WJOS.us": {"display": "WJOS-LD", "sources": [["US_LOCALS1", "WJOS-LD.us_locals1"]], "aliases": ["WJOS-LD.us_locals1"]},
    "WJPX.us": {"display": "WJPX-DT", "sources": [["US_LOCALS1", "WJPX-DT.us_locals1"]], "aliases": ["WJPX-DT.us_locals1"]},
    "WJRT.us": {"display": "WJRT-DT", "sources": [["US_LOCALS1", "WJRT-DT.us_locals1"]], "aliases": ["WJRT-DT.us_locals1"]},
    "WJSP.us": {"display": "WJSP-DT", "sources": [["US_LOCALS1", "WJSP-DT.us_locals1"], ["US_LOCALS1", "WGTV-DT.us_locals1"], ["US_LOCALS1", "WCES-DT.us_locals1"], ["US_LOCALS1", "WNGH-DT.us_locals1"], ["US_LOCALS1", "WMUM-DT.us_locals1"], ["US_LOCALS1", "WXGA-DT.us_locals1"], ["US_LOCALS1", "WABW-DT.us_locals1"], ["US_LOCALS1", "W08EG-D.us_locals1"], ["US_LOCALS1", "WACS-DT.us_locals1"], ["US_LOCALS1", "WVAN-DT.us_locals1"]], "aliases": ["W08EG-D.us_locals1", "WABW-DT.us_locals1", "WACS-DT.us_locals1", "WCES-DT.us_locals1", "WGTV-DT.us_locals1", "WJSP-DT.us_locals1", "WMUM-DT.us_locals1", "WNGH-DT.us_locals1", "WVAN-DT.us_locals1", "WXGA-DT.us_locals1"]},
    "WJTC.us": {"display": "WJTC-DT", "sources": [["US_LOCALS1", "WJTC-DT.us_locals1"]], "aliases": ["WJTC-DT.us_locals1"]},
    "WJTS.us": {"display": "WJTS-LD", "sources": [["US_LOCALS1", "WJTS-LD.us_locals1"]], "aliases": ["WJTS-LD.us_locals1"]},
    "WJTV.us": {"display": "WJTV-DT", "sources": [["US_LOCALS1", "WJTV-DT.us_locals1"]], "aliases": ["WJTV-DT.us_locals1"]},
    "WJW.us": {"display": "WJW-DT", "sources": [["US_LOCALS1", "WJW-DT.us_locals1"]], "aliases": ["WJW-DT.us_locals1"]},
    "WJWN.us": {"display": "WJWN-DT", "sources": [["US_LOCALS1", "WJWN-DT.us_locals1"]], "aliases": ["WJWN-DT.us_locals1"]},
    "WJXT.us": {"display": "WJXT-DT", "sources": [["US_LOCALS1", "WJXT-DT.us_locals1"]], "aliases": ["WJXT-DT.us_locals1"]},
    "WJXX.us": {"display": "WJXX-DT", "sources": [["US_LOCALS1", "WJXX-DT.us_locals1"]], "aliases": ["WJXX-DT.us_locals1"]},
    "WJYL.us": {"display": "WJYL-CD", "sources": [["US_LOCALS1", "WJYL-CD.us_locals1"], ["US_LOCALS1", "KBNY-LD.us_locals1"], ["US_LOCALS1", "WCHU-LD.us_locals1"], ["US_LOCALS1", "KSVN-CD.us_locals1"], ["US_LOCALS1", "KKAF-LD.us_locals1"], ["US_LOCALS1", "WVBG-LD.us_locals1"], ["US_LOCALS1", "K39JS-D.us_locals1"], ["US_LOCALS1", "WHNE-LD.us_locals1"], ["US_LOCALS1", "KFLA-LD.us_locals1"], ["US_LOCALS1", "KUPU-DT.us_locals1"], ["US_LOCALS1", "KRET-CD.us_locals1"], ["US_LOCALS1", "KVVV-LD.us_locals1"]], "aliases": ["K39JS-D.us_locals1", "KBNY-LD.us_locals1", "KFLA-LD.us_locals1", "KKAF-LD.us_locals1", "KRET-CD.us_locals1", "KSVN-CD.us_locals1", "KUPU-DT.us_locals1", "KVVV-LD.us_locals1", "WCHU-LD.us_locals1", "WHNE-LD.us_locals1", "WJYL-CD.us_locals1", "WVBG-LD.us_locals1"]},
    "WJYS.us": {"display": "WJYS-DT", "sources": [["US_LOCALS1", "WJYS-DT.us_locals1"]], "aliases": ["WJYS-DT.us_locals1"]},
    "WJZ.us": {"display": "WJZ-DT", "sources": [["US_LOCALS1", "WJZ-DT.us_locals1"]], "aliases": ["WJZ-DT.us_locals1"]},
    "WJZY.us": {"display": "WJZY-DT", "sources": [["US_LOCALS1", "WJZY-DT.us_locals1"]], "aliases": ["WJZY-DT.us_locals1"]},
    "WKAQ.us": {"display": "WKAQ-DT", "sources": [["US_LOCALS1", "WKAQ-DT.us_locals1"]], "aliases": ["WKAQ-DT.us_locals1"]},
    "WKAR.us": {"display": "WKAR-DT", "sources": [["US_LOCALS1", "WKAR-DT.us_locals1"]], "aliases": ["WKAR-DT.us_locals1"]},
    "WKBD.us": {"display": "WKBD-DT", "sources": [["US_LOCALS1", "WKBD-DT.us_locals1"]], "aliases": ["WKBD-DT.us_locals1"]},
    "WKBN.us": {"display": "WKBN-DT", "sources": [["US_LOCALS1", "WKBN-DT.us_locals1"]], "aliases": ["WKBN-DT.us_locals1"]},
    "WKBT.us": {"display": "WKBT-DT", "sources": [["US_LOCALS1", "WKBT-DT.us_locals1"]], "aliases": ["WKBT-DT.us_locals1"]},
    "WKBW.us": {"display": "WKBW-DT", "sources": [["US_LOCALS1", "WKBW-DT.us_locals1"]], "aliases": ["WKBW-DT.us_locals1"]},
    "WKCF.us": {"display": "WKCF-DT", "sources": [["US_LOCALS1", "WKCF-DT.us_locals1"]], "aliases": ["WKCF-DT.us_locals1"]},
    "WKEF.2.us": {"display": "WKEF-DT2", "sources": [["US_LOCALS1", "WKEF-DT2.us_locals1"]], "aliases": ["WKEF-DT2.us_locals1"]},
    "WKEF.us": {"display": "WKEF-DT", "sources": [["US_LOCALS1", "WKEF-DT.us_locals1"]], "aliases": ["WKEF-DT.us_locals1"]},
    "WKLS.us": {"display": "WKLS-FM", "sources": [["US_LOCALS1", "WKLS-FM.us_locals1"]], "aliases": ["WKLS-FM.us_locals1"]},
    "WKMJ.us": {"display": "WKMJ-DT", "sources": [["US_LOCALS1", "WKMJ-DT.us_locals1"]], "aliases": ["WKMJ-DT.us_locals1"]},
    "WKNO.us": {"display": "WKNO-DT", "sources": [["US_LOCALS1", "WKNO-DT.us_locals1"]], "aliases": ["WKNO-DT.us_locals1"]},
    "WKNX.us": {"display": "WKNX-DT", "sources": [["US_LOCALS1", "WKNX-DT.us_locals1"]], "aliases": ["WKNX-DT.us_locals1"]},
    "WKOB.us": {"display": "WKOB-LD", "sources": [["US_LOCALS1", "WKOB-LD.us_locals1"]], "aliases": ["WKOB-LD.us_locals1"]},
    "WKOF.us": {"display": "WKOF-DT", "sources": [["US_LOCALS1", "WKOF-DT.us_locals1"]], "aliases": ["WKOF-DT.us_locals1"]},
    "WKOH.us": {"display": "WKOH-DT", "sources": [["US_LOCALS1", "WKOH-DT.us_locals1"], ["US_LOCALS1", "WKGB-DT.us_locals1"], ["US_LOCALS1", "WKMA-DT.us_locals1"], ["US_LOCALS1", "WKMR-DT.us_locals1"], ["US_LOCALS1", "WKSO-DT.us_locals1"], ["US_LOCALS1", "WKPI-DT.us_locals1"], ["US_LOCALS1", "WKPD-DT.us_locals1"], ["US_LOCALS1", "WKLE-DT.us_locals1"], ["US_LOCALS1", "WKHA-DT.us_locals1"], ["US_LOCALS1", "WKMU-DT.us_locals1"], ["US_LOCALS1", "WKZT-DT.us_locals1"], ["US_LOCALS1", "WCVN-DT.us_locals1"], ["US_LOCALS1", "WKAS-DT.us_locals1"], ["US_LOCALS1", "WKON-DT.us_locals1"], ["US_LOCALS1", "WKPC-DT.us_locals1"]], "aliases": ["WCVN-DT.us_locals1", "WKAS-DT.us_locals1", "WKGB-DT.us_locals1", "WKHA-DT.us_locals1", "WKLE-DT.us_locals1", "WKMA-DT.us_locals1", "WKMR-DT.us_locals1", "WKMU-DT.us_locals1", "WKOH-DT.us_locals1", "WKON-DT.us_locals1", "WKPC-DT.us_locals1", "WKPD-DT.us_locals1", "WKPI-DT.us_locals1", "WKSO-DT.us_locals1", "WKZT-DT.us_locals1"]},
    "WKOW.us": {"display": "WKOW-DT", "sources": [["US_LOCALS1", "WKOW-DT.us_locals1"]], "aliases": ["WKOW-DT.us_locals1"]},
    "WKPV.us": {"display": "WKPV-DT", "sources": [["US_LOCALS1", "WKPV-DT.us_locals1"]], "aliases": ["WKPV-DT.us_locals1"]},
    "WKRC.us": {"display": "WKRC-DT", "sources": [["US_LOCALS1", "WKRC-DT.us_locals1"]], "aliases": ["WKRC-DT.us_locals1"]},
    "WKRG.us": {"display": "WKRG-DT", "sources": [["US_LOCALS1", "WKRG-DT.us_locals1"]], "aliases": ["WKRG-DT.us_locals1"]},
    "WKRN.us": {"display": "WKRN-DT", "sources": [["US_LOCALS1", "WKRN-DT.us_locals1"]], "aliases": ["WKRN-DT.us_locals1"]},
    "WKSY.us": {"display": "WKSY-LD", "sources": [["US_LOCALS1", "WKSY-LD.us_locals1"]], "aliases": ["WKSY-LD.us_locals1"]},
    "WKTC.us": {"display": "WKTC-DT", "sources": [["US_LOCALS1", "WKTC-DT.us_locals1"]], "aliases": ["WKTC-DT.us_locals1"]},
    "WKTV.us": {"display": "WKTV-DT", "sources": [["US_LOCALS1", "WKTV-DT.us_locals1"]], "aliases": ["WKTV-DT.us_locals1"]},
    "WKYC.us": {"display": "WKYC-DT", "sources": [["US_LOCALS1", "WKYC-DT.us_locals1"]], "aliases": ["WKYC-DT.us_locals1"]},
    "WKYT.us": {"display": "WKYT-DT", "sources": [["US_LOCALS1", "WKYT-DT.us_locals1"]], "aliases": ["WKYT-DT.us_locals1"]},
    "WKYU.us": {"display": "WKYU-DT", "sources": [["US_LOCALS1", "WKYU-DT.us_locals1"]], "aliases": ["WKYU-DT.us_locals1"]},
    "WLAE.us": {"display": "WLAE-DT", "sources": [["US_LOCALS1", "WLAE-DT.us_locals1"]], "aliases": ["WLAE-DT.us_locals1"]},
    "WLAJ.us": {"display": "WLAJ-DT", "sources": [["US_LOCALS1", "WLAJ-DT.us_locals1"]], "aliases": ["WLAJ-DT.us_locals1"]},
    "WLBT.us": {"display": "WLBT-DT", "sources": [["US_LOCALS1", "WLBT-DT.us_locals1"]], "aliases": ["WLBT-DT.us_locals1"]},
    "WLBZ.us": {"display": "WLBZ-DT", "sources": [["US_LOCALS1", "WLBZ-DT.us_locals1"], ["US_LOCALS1", "WGCI-LD.us_locals1"]], "aliases": ["WGCI-LD.us_locals1", "WLBZ-DT.us_locals1"]},
    "WLCN.us": {"display": "WLCN-CD", "sources": [["US_LOCALS1", "WLCN-CD.us_locals1"]], "aliases": ["WLCN-CD.us_locals1"]},
    "WLCU.us": {"display": "WLCU-CD", "sources": [["US_LOCALS1", "WLCU-CD.us_locals1"]], "aliases": ["WLCU-CD.us_locals1"]},
    "WLEX.us": {"display": "WLEX-DT", "sources": [["US_LOCALS1", "WLEX-DT.us_locals1"]], "aliases": ["WLEX-DT.us_locals1"]},
    "WLFI.us": {"display": "WLFI-DT", "sources": [["US_LOCALS1", "WLFI-DT.us_locals1"]], "aliases": ["WLFI-DT.us_locals1"]},
    "WLFL.us": {"display": "WLFL-DT", "sources": [["US_LOCALS1", "WLFL-DT.us_locals1"]], "aliases": ["WLFL-DT.us_locals1"]},
    "WLIO.us": {"display": "WLIO-DT", "sources": [["US_LOCALS1", "WLIO-DT.us_locals1"]], "aliases": ["WLIO-DT.us_locals1"]},
    "WLIW.us": {"display": "WLIW-DT", "sources": [["US_LOCALS1", "WLIW-DT.us_locals1"]], "aliases": ["WLIW-DT.us_locals1"]},
    "WLJC.us": {"display": "WLJC-DT", "sources": [["US_LOCALS1", "WLJC-DT.us_locals1"]], "aliases": ["WLJC-DT.us_locals1"]},
    "WLJT.us": {"display": "WLJT-DT", "sources": [["US_LOCALS1", "WLJT-DT.us_locals1"]], "aliases": ["WLJT-DT.us_locals1"]},
    "WLKY.us": {"display": "WLKY-DT", "sources": [["US_LOCALS1", "WLKY-DT.us_locals1"]], "aliases": ["WLKY-DT.us_locals1"]},
    "WLLA.us": {"display": "WLLA-DT", "sources": [["US_LOCALS1", "WLLA-DT.us_locals1"]], "aliases": ["WLLA-DT.us_locals1"]},
    "WLMA.us": {"display": "WLMA-DT", "sources": [["US_LOCALS1", "WLMA-DT.us_locals1"], ["US_LOCALS1", "WTLW-LD.us_locals1"]], "aliases": ["WLMA-DT.us_locals1", "WTLW-LD.us_locals1"]},
    "WLMB.us": {"display": "WLMB-DT", "sources": [["US_LOCALS1", "WLMB-DT.us_locals1"]], "aliases": ["WLMB-DT.us_locals1"]},
    "WLMF.us": {"display": "WLMF-LD", "sources": [["US_LOCALS1", "WLMF-LD.us_locals1"]], "aliases": ["WLMF-LD.us_locals1"]},
    "WLMT.us": {"display": "WLMT-DT", "sources": [["US_LOCALS1", "WLMT-DT.us_locals1"]], "aliases": ["WLMT-DT.us_locals1"]},
    "WLNM.us": {"display": "WLNM-LD", "sources": [["US_LOCALS1", "WLNM-LD.us_locals1"], ["US_LOCALS1", "WILX-DT.us_locals1"]], "aliases": ["WILX-DT.us_locals1", "WLNM-LD.us_locals1"]},
    "WLNS.us": {"display": "WLNS-DT", "sources": [["US_LOCALS1", "WLNS-DT.us_locals1"]], "aliases": ["WLNS-DT.us_locals1"]},
    "WLNY.us": {"display": "WLNY-DT", "sources": [["US_LOCALS1", "WLNY-DT.us_locals1"]], "aliases": ["WLNY-DT.us_locals1"]},
    "WLOO.us": {"display": "WLOO-DT", "sources": [["US_LOCALS1", "WLOO-DT.us_locals1"]], "aliases": ["WLOO-DT.us_locals1"]},
    "WLOS.us": {"display": "WLOS-DT", "sources": [["US_LOCALS1", "WLOS-DT.us_locals1"]], "aliases": ["WLOS-DT.us_locals1"]},
    "WLOV.us": {"display": "WLOV-DT", "sources": [["US_LOCALS1", "WLOV-DT.us_locals1"]], "aliases": ["WLOV-DT.us_locals1"]},
    "WLOX.2.us": {"display": "WLOX-DT2", "sources": [["US_LOCALS1", "WLOX-DT2.us_locals1"]], "aliases": ["WLOX-DT2.us_locals1"]},
    "WLOX.us": {"display": "WLOX-DT", "sources": [["US_LOCALS1", "WLOX-DT.us_locals1"]], "aliases": ["WLOX-DT.us_locals1"]},
    "WLPC.us": {"display": "WLPC-LD", "sources": [["US_LOCALS1", "WLPC-LD.us_locals1"]], "aliases": ["WLPC-LD.us_locals1"]},
    "WLPD.us": {"display": "WLPD-CD", "sources": [["US_LOCALS1", "WLPD-CD.us_locals1"]], "aliases": ["WLPD-CD.us_locals1"]},
    "WLPH.us": {"display": "WLPH-CD", "sources": [["US_LOCALS1", "WLPH-CD.us_locals1"], ["US_LOCALS1", "WBPH-DT.us_locals1"], ["US_LOCALS1", "WQAV-CD.us_locals1"]], "aliases": ["WBPH-DT.us_locals1", "WLPH-CD.us_locals1", "WQAV-CD.us_locals1"]},
    "WLRN.us": {"display": "WLRN-DT", "sources": [["US_LOCALS1", "WLRN-DT.us_locals1"]], "aliases": ["WLRN-DT.us_locals1"]},
    "WLS.us": {"display": "WLS (ABC) Chicago", "sources": [["US_LOCALS1", "WLS-DT.us_locals1"]], "aliases": ["WLS-DT.us_locals1"]},
    "WLTV.us": {"display": "WLTV (Univision) Miami", "sources": [["US_LOCALS1", "WLTV-DT.us_locals1"]], "aliases": ["WLTV-DT.us_locals1"]},
    "WLTX.us": {"display": "WLTX-DT", "sources": [["US_LOCALS1", "WLTX-DT.us_locals1"]], "aliases": ["WLTX-DT.us_locals1"]},
    "WLTZ.us": {"display": "WLTZ-DT", "sources": [["US_LOCALS1", "WLTZ-DT.us_locals1"]], "aliases": ["WLTZ-DT.us_locals1"]},
    "WLUC.us": {"display": "WLUC-DT", "sources": [["US_LOCALS1", "WLUC-DT.us_locals1"]], "aliases": ["WLUC-DT.us_locals1"]},
    "WLVI.us": {"display": "WLVI (CW) Boston", "sources": [["US_LOCALS1", "WLVI-DT.us_locals1"]], "aliases": ["WLVI-DT.us_locals1"]},
    "WLVO.us": {"display": "WLVO-LD", "sources": [["US_LOCALS1", "WLVO-LD.us_locals1"], ["US_LOCALS1", "WSWF-LD.us_locals1"], ["US_LOCALS1", "WRJK-LD.us_locals1"]], "aliases": ["WLVO-LD.us_locals1", "WRJK-LD.us_locals1", "WSWF-LD.us_locals1"]},
    "WLVT.us": {"display": "WLVT-DT", "sources": [["US_LOCALS1", "WLVT-DT.us_locals1"]], "aliases": ["WLVT-DT.us_locals1"]},
    "WLWK.us": {"display": "WLWK-CD", "sources": [["US_LOCALS1", "WLWK-CD.us_locals1"], ["US_LOCALS1", "WGBA-DT.us_locals1"]], "aliases": ["WGBA-DT.us_locals1", "WLWK-CD.us_locals1"]},
    "WLWT.us": {"display": "WLWT-DT", "sources": [["US_LOCALS1", "WLWT-DT.us_locals1"]], "aliases": ["WLWT-DT.us_locals1"]},
    "WLXI.us": {"display": "WLXI-DT", "sources": [["US_LOCALS1", "WLXI-DT.us_locals1"]], "aliases": ["WLXI-DT.us_locals1"]},
    "WLYH.us": {"display": "WLYH-DT", "sources": [["US_LOCALS1", "WLYH-DT.us_locals1"], ["US_LOCALS1", "WHLZ-LD21.us_locals1"]], "aliases": ["WHLZ-LD21.us_locals1", "WLYH-DT.us_locals1"]},
    "WMAE.us": {"display": "WMAE-DT", "sources": [["US_LOCALS1", "WMAE-DT.us_locals1"], ["US_LOCALS1", "WMAH-DT.us_locals1"], ["US_LOCALS1", "WMAB-DT.us_locals1"], ["US_LOCALS1", "WMPN-DT.us_locals1"], ["US_LOCALS1", "WMAO-DT.us_locals1"], ["US_LOCALS1", "WMAU-DT.us_locals1"], ["US_LOCALS1", "WMAW-DT.us_locals1"], ["US_LOCALS1", "WMAV-DT.us_locals1"]], "aliases": ["WMAB-DT.us_locals1", "WMAE-DT.us_locals1", "WMAH-DT.us_locals1", "WMAO-DT.us_locals1", "WMAU-DT.us_locals1", "WMAV-DT.us_locals1", "WMAW-DT.us_locals1", "WMPN-DT.us_locals1"]},
    "WMAQ.us": {"display": "WMAQ (NBC) Chicago", "sources": [["US_LOCALS1", "WMAQ-DT.us_locals1"]], "aliases": ["WMAQ-DT.us_locals1"]},
    "WMAR.us": {"display": "WMAR-DT", "sources": [["US_LOCALS1", "WMAR-DT.us_locals1"]], "aliases": ["WMAR-DT.us_locals1"]},
    "WMAZ.us": {"display": "WMAZ-DT", "sources": [["US_LOCALS1", "WMAZ-DT.us_locals1"]], "aliases": ["WMAZ-DT.us_locals1"]},
    "WMBB.us": {"display": "WMBB-DT", "sources": [["US_LOCALS1", "WMBB-DT.us_locals1"]], "aliases": ["WMBB-DT.us_locals1"]},
    "WMBC.us": {"display": "WMBC-DT", "sources": [["US_LOCALS1", "WMBC-DT.us_locals1"]], "aliases": ["WMBC-DT.us_locals1"]},
    "WMBD.us": {"display": "WMBD-DT", "sources": [["US_LOCALS1", "WMBD-DT.us_locals1"]], "aliases": ["WMBD-DT.us_locals1"]},
    "WMBF.us": {"display": "WMBF-DT", "sources": [["US_LOCALS1", "WMBF-DT.us_locals1"]], "aliases": ["WMBF-DT.us_locals1"]},
    "WMC.us": {"display": "WMC-DT", "sources": [["US_LOCALS1", "WMC-DT.us_locals1"]], "aliases": ["WMC-DT.us_locals1"]},
    "WMCN.us": {"display": "WMCN-DT", "sources": [["US_LOCALS1", "WMCN-DT.us_locals1"]], "aliases": ["WMCN-DT.us_locals1"]},
    "WMDN.us": {"display": "WMDN-DT", "sources": [["US_LOCALS1", "WMDN-DT.us_locals1"]], "aliases": ["WMDN-DT.us_locals1"]},
    "WMDT.us": {"display": "WMDT-DT", "sources": [["US_LOCALS1", "WMDT-DT.us_locals1"]], "aliases": ["WMDT-DT.us_locals1"]},
    "WMDV.us": {"display": "WMDV-LD", "sources": [["US_LOCALS1", "WMDV-LD.us_locals1"]], "aliases": ["WMDV-LD.us_locals1"]},
    "WMED.us": {"display": "WMED-DT", "sources": [["US_LOCALS1", "WMED-DT.us_locals1"], ["US_LOCALS1", "WMEM-DT.us_locals1"], ["US_LOCALS1", "WMEA-DT.us_locals1"], ["US_LOCALS1", "WMEB-DT.us_locals1"], ["US_LOCALS1", "WCBB-DT.us_locals1"], ["US_LOCALS1", "WMEB-LD.us_locals1"]], "aliases": ["WCBB-DT.us_locals1", "WMEA-DT.us_locals1", "WMEB-DT.us_locals1", "WMEB-LD.us_locals1", "WMED-DT.us_locals1", "WMEM-DT.us_locals1"]},
    "WMEU.us": {"display": "WMEU-CD", "sources": [["US_LOCALS1", "WMEU-CD.us_locals1"]], "aliases": ["WMEU-CD.us_locals1"]},
    "WMFD.us": {"display": "WMFD-DT", "sources": [["US_LOCALS1", "WMFD-DT.us_locals1"]], "aliases": ["WMFD-DT.us_locals1"]},
    "WMFP.us": {"display": "WMFP-DT", "sources": [["US_LOCALS1", "WMFP-DT.us_locals1"], ["US_LOCALS1", "WRNN-DT.us_locals1"], ["US_LOCALS1", "WMDE-DT.us_locals1"]], "aliases": ["WMDE-DT.us_locals1", "WMFP-DT.us_locals1", "WRNN-DT.us_locals1"]},
    "WMGM.us": {"display": "WMGM-DT", "sources": [["US_LOCALS1", "WMGM-DT.us_locals1"], ["US_LOCALS1", "WWJE-DT.us_locals1"], ["US_LOCALS1", "WFTY-DT.us_locals1"]], "aliases": ["WFTY-DT.us_locals1", "WMGM-DT.us_locals1", "WWJE-DT.us_locals1"]},
    "WMGT.us": {"display": "WMGT-DT", "sources": [["US_LOCALS1", "WMGT-DT.us_locals1"]], "aliases": ["WMGT-DT.us_locals1"]},
    "WMKG.us": {"display": "WMKG-CD", "sources": [["US_LOCALS1", "WMKG-CD.us_locals1"]], "aliases": ["WMKG-CD.us_locals1"]},
    "WMLW.us": {"display": "WMLW-DT", "sources": [["US_LOCALS1", "WMLW-DT.us_locals1"]], "aliases": ["WMLW-DT.us_locals1"]},
    "WMNS.us": {"display": "WMNS-LD", "sources": [["US_LOCALS1", "WMNS-LD.us_locals1"]], "aliases": ["WMNS-LD.us_locals1"]},
    "WMNT.us": {"display": "WMNT-CD", "sources": [["US_LOCALS1", "WMNT-CD.us_locals1"]], "aliases": ["WMNT-CD.us_locals1"]},
    "WMOR.us": {"display": "WMOR-DT", "sources": [["US_LOCALS1", "WMOR-DT.us_locals1"]], "aliases": ["WMOR-DT.us_locals1"]},
    "WMOW.us": {"display": "WMOW-DT", "sources": [["US_LOCALS1", "WMOW-DT.us_locals1"], ["US_LOCALS1", "WAOW-DT.us_locals1"]], "aliases": ["WAOW-DT.us_locals1", "WMOW-DT.us_locals1"]},
    "WMSN.us": {"display": "WMSN-DT", "sources": [["US_LOCALS1", "WMSN-DT.us_locals1"]], "aliases": ["WMSN-DT.us_locals1"]},
    "WMTJ.us": {"display": "WMTJ-DT", "sources": [["US_LOCALS1", "WMTJ-DT.us_locals1"], ["US_LOCALS1", "WQTO-DT.us_locals1"]], "aliases": ["WMTJ-DT.us_locals1", "WQTO-DT.us_locals1"]},
    "WMTV.us": {"display": "WMTV-DT", "sources": [["US_LOCALS1", "WMTV-DT.us_locals1"]], "aliases": ["WMTV-DT.us_locals1"]},
    "WMTW.us": {"display": "WMTW-LD", "sources": [["US_LOCALS1", "WMTW-LD.us_locals1"], ["US_LOCALS1", "WMTW-DT.us_locals1"]], "aliases": ["WMTW-DT.us_locals1", "WMTW-LD.us_locals1"]},
    "WMUN.us": {"display": "WMUN-CD", "sources": [["US_LOCALS1", "WMUN-CD.us_locals1"]], "aliases": ["WMUN-CD.us_locals1"]},
    "WMUR.us": {"display": "WMUR-DT", "sources": [["US_LOCALS1", "WMUR-DT.us_locals1"]], "aliases": ["WMUR-DT.us_locals1"]},
    "WMVS.us": {"display": "WMVS-DT", "sources": [["US_LOCALS1", "WMVS-DT.us_locals1"]], "aliases": ["WMVS-DT.us_locals1"]},
    "WMVT.us": {"display": "WMVT-DT", "sources": [["US_LOCALS1", "WMVT-DT.us_locals1"]], "aliases": ["WMVT-DT.us_locals1"]},
    "WMYD.us": {"display": "WMYD-DT", "sources": [["US_LOCALS1", "WMYD-DT.us_locals1"]], "aliases": ["WMYD-DT.us_locals1"]},
    "WMYO.us": {"display": "WMYO-CD", "sources": [["US_LOCALS1", "WMYO-CD.us_locals1"]], "aliases": ["WMYO-CD.us_locals1"]},
    "WMYT.us": {"display": "WMYT-DT", "sources": [["US_LOCALS1", "WMYT-DT.us_locals1"]], "aliases": ["WMYT-DT.us_locals1"]},
    "WMYV.us": {"display": "WMYV-DT", "sources": [["US_LOCALS1", "WMYV-DT.us_locals1"]], "aliases": ["WMYV-DT.us_locals1"]},
    "WNAC.2.us": {"display": "WNAC-DT2", "sources": [["US_LOCALS1", "WNAC-DT2.us_locals1"]], "aliases": ["WNAC-DT2.us_locals1"]},
    "WNAC.us": {"display": "WNAC-DT", "sources": [["US_LOCALS1", "WNAC-DT.us_locals1"]], "aliases": ["WNAC-DT.us_locals1"]},
    "WNBA.Atlanta.Dream.us": {"display": "WNBA - Atlanta Dream", "sources": [["US_SPORTS1", "WNBA-AtlantaDream.us"]], "aliases": ["WNBA-AtlantaDream.us"]},
    "WNBA.Chicago.Sky.us": {"display": "WNBA - Chicago Sky", "sources": [["US_SPORTS1", "WNBA-ChicagoSky.us"]], "aliases": ["WNBA-ChicagoSky.us"]},
    "WNBA.Dallas.Wings.us": {"display": "WNBA - Dallas Wings", "sources": [["US_SPORTS1", "WNBA-DallasWings.us"]], "aliases": ["WNBA-DallasWings.us"]},
    "WNBA.Golden.State.Valkyries.us": {"display": "WNBA - Golden State Valkyries", "sources": [["US_SPORTS1", "WNBA-GoldenStateValkyries.us"]], "aliases": ["WNBA-GoldenStateValkyries.us"]},
    "WNBA.Houston.Comets.us": {"display": "WNBA - Houston Comets", "sources": [["US_SPORTS1", "WNBA-HoustonComets.us"]], "aliases": ["WNBA-HoustonComets.us"]},
    "WNBA.Indiana.Fever.us": {"display": "WNBA - Indiana Fever", "sources": [["US_SPORTS1", "WNBA-IndianaFever.us"]], "aliases": ["WNBA-IndianaFever.us"]},
    "WNBA.Las.Vegas.Aces.us": {"display": "WNBA - Las Vegas Aces", "sources": [["US_SPORTS1", "WNBA-LasVegasAces.us"]], "aliases": ["WNBA-LasVegasAces.us"]},
    "WNBA.Los.Angeles.Sparks.us": {"display": "WNBA - Los Angeles Sparks", "sources": [["US_SPORTS1", "WNBA-LosAngelesSparks.us"]], "aliases": ["WNBA-LosAngelesSparks.us"]},
    "WNBA.Minnesota.Lynx.us": {"display": "WNBA - Minnesota Lynx", "sources": [["US_SPORTS1", "WNBA-MinnesotaLynx.us"]], "aliases": ["WNBA-MinnesotaLynx.us"]},
    "WNBA.New.York.Liberty.us": {"display": "WNBA - New York Liberty", "sources": [["US_SPORTS1", "WNBA-NewYorkLiberty.us"]], "aliases": ["WNBA-NewYorkLiberty.us"]},
    "WNBA.Phoenix.Mercury.us": {"display": "WNBA - Phoenix Mercury", "sources": [["US_SPORTS1", "WNBA-PhoenixMercury.us"]], "aliases": ["WNBA-PhoenixMercury.us"]},
    "WNBA.Portland.Fire.us": {"display": "WNBA - Portland Fire", "sources": [["US_SPORTS1", "WNBA-PortlandFire.us"]], "aliases": ["WNBA-PortlandFire.us"]},
    "WNBA.Seattle.Storm.us": {"display": "WNBA - Seattle Storm", "sources": [["US_SPORTS1", "WNBA-SeattleStorm.us"]], "aliases": ["WNBA-SeattleStorm.us"]},
    "WNBA.Toronto.Tempo.us": {"display": "WNBA - Toronto Tempo", "sources": [["US_SPORTS1", "WNBA-TorontoTempo.us"]], "aliases": ["WNBA-TorontoTempo.us"]},
    "WNBA.Washington.Mystics.us": {"display": "WNBA - Washington Mystics", "sources": [["US_SPORTS1", "WNBA-WashingtonMystics.us"]], "aliases": ["WNBA-WashingtonMystics.us"]},
    "WNBC.us": {"display": "WNBC (NBC) New York", "sources": [["US_LOCALS1", "WNBC-DT.us_locals1"]], "aliases": ["WNBC-DT.us_locals1"]},
    "WNBD.us": {"display": "WNBD-LD", "sources": [["US_LOCALS1", "WNBD-LD.us_locals1"]], "aliases": ["WNBD-LD.us_locals1"]},
    "WNBJ.us": {"display": "WNBJ-LD", "sources": [["US_LOCALS1", "WNBJ-LD.us_locals1"]], "aliases": ["WNBJ-LD.us_locals1"]},
    "WNCE.us": {"display": "WNCE-CD", "sources": [["US_LOCALS1", "WNCE-CD.us_locals1"]], "aliases": ["WNCE-CD.us_locals1"]},
    "WNCF.us": {"display": "WNCF-DT", "sources": [["US_LOCALS1", "WNCF-DT.us_locals1"]], "aliases": ["WNCF-DT.us_locals1"]},
    "WNCN.us": {"display": "WNCN-DT", "sources": [["US_LOCALS1", "WNCN-DT.us_locals1"]], "aliases": ["WNCN-DT.us_locals1"]},
    "WNCT.us": {"display": "WNCT-DT", "sources": [["US_LOCALS1", "WNCT-DT.us_locals1"]], "aliases": ["WNCT-DT.us_locals1"]},
    "WNDU.us": {"display": "WNDU-DT", "sources": [["US_LOCALS1", "WNDU-DT.us_locals1"]], "aliases": ["WNDU-DT.us_locals1"]},
    "WNDY.us": {"display": "WNDY-DT", "sources": [["US_LOCALS1", "WNDY-DT.us_locals1"]], "aliases": ["WNDY-DT.us_locals1"]},
    "WNED.us": {"display": "WNED-DT", "sources": [["US_LOCALS1", "WNED-DT.us_locals1"]], "aliases": ["WNED-DT.us_locals1"]},
    "WNEM.us": {"display": "WNEM-DT", "sources": [["US_LOCALS1", "WNEM-DT.us_locals1"]], "aliases": ["WNEM-DT.us_locals1"]},
    "WNET.us": {"display": "WNET (PBS) New York", "sources": [["US_LOCALS1", "WNET-DT.us_locals1"]], "aliases": ["WNET-DT.us_locals1"]},
    "WNEU.us": {"display": "WNEU-DT", "sources": [["US_LOCALS1", "WNEU-DT.us_locals1"], ["US_LOCALS1", "WRIW-CD.us_locals1"]], "aliases": ["WNEU-DT.us_locals1", "WRIW-CD.us_locals1"]},
    "WNGS.us": {"display": "WNGS-LD", "sources": [["US_LOCALS1", "WNGS-LD.us_locals1"], ["US_LOCALS1", "KRPC-LD.us_locals1"], ["US_LOCALS1", "K39GF-D.us_locals1"], ["US_LOCALS1", "WASV-LD.us_locals1"], ["US_LOCALS1", "WOOT-LD.us_locals1"], ["US_LOCALS1", "WDRH-LD.us_locals1"], ["US_LOCALS1", "WNGN-LD.us_locals1"], ["US_LOCALS1", "WDNP-LD.us_locals1"], ["US_LOCALS1", "KZGN-LD.us_locals1"]], "aliases": ["K39GF-D.us_locals1", "KRPC-LD.us_locals1", "KZGN-LD.us_locals1", "WASV-LD.us_locals1", "WDNP-LD.us_locals1", "WDRH-LD.us_locals1", "WNGN-LD.us_locals1", "WNGS-LD.us_locals1", "WOOT-LD.us_locals1"]},
    "WNGT.us": {"display": "WNGT-CD", "sources": [["US_LOCALS1", "WNGT-CD.us_locals1"]], "aliases": ["WNGT-CD.us_locals1"]},
    "WNHO.us": {"display": "WNHO-LD", "sources": [["US_LOCALS1", "WNHO-LD.us_locals1"]], "aliases": ["WNHO-LD.us_locals1"]},
    "WNIB.3.us": {"display": "WNIBDT3", "sources": [["US_LOCALS1", "WNIBDT3.us_locals1"]], "aliases": ["WNIBDT3.us_locals1"]},
    "WNIN.us": {"display": "WNIN-DT", "sources": [["US_LOCALS1", "WNIN-DT.us_locals1"]], "aliases": ["WNIN-DT.us_locals1"]},
    "WNIT.us": {"display": "WNIT-DT", "sources": [["US_LOCALS1", "WNIT-DT.us_locals1"]], "aliases": ["WNIT-DT.us_locals1"]},
    "WNJT.us": {"display": "WNJT-DT", "sources": [["US_LOCALS1", "WNJT-DT.us_locals1"], ["US_LOCALS1", "W23EX-D.us_locals1"], ["US_LOCALS1", "WNJS-DT.us_locals1"], ["US_LOCALS1", "WNJN-DT.us_locals1"], ["US_LOCALS1", "WNJB-DT.us_locals1"]], "aliases": ["W23EX-D.us_locals1", "WNJB-DT.us_locals1", "WNJN-DT.us_locals1", "WNJS-DT.us_locals1", "WNJT-DT.us_locals1"]},
    "WNJU.us": {"display": "WNJU (Telemundo) New York", "sources": [["US_LOCALS1", "WNJU-DT.us_locals1"]], "aliases": ["WNJU-DT.us_locals1"]},
    "WNKY.2.us": {"display": "WNKY-DT2", "sources": [["US_LOCALS1", "WNKY-DT2.us_locals1"]], "aliases": ["WNKY-DT2.us_locals1"]},
    "WNKY.us": {"display": "WNKY-DT", "sources": [["US_LOCALS1", "WNKY-DT.us_locals1"]], "aliases": ["WNKY-DT.us_locals1"]},
    "WNLO.CD.us": {"display": "WNLO-CD", "sources": [["US_LOCALS1", "WNLO-CD.us_locals1"], ["US_LOCALS1", "WVBT-DT.us_locals1"]], "aliases": ["WNLO-CD.us_locals1", "WVBT-DT.us_locals1"]},
    "WNLO.DT.us": {"display": "WNLO-DT", "sources": [["US_LOCALS1", "WNLO-DT.us_locals1"]], "aliases": ["WNLO-DT.us_locals1"]},
    "WNMF.us": {"display": "WNMF-LD", "sources": [["US_LOCALS1", "WNMF-LD.us_locals1"]], "aliases": ["WNMF-LD.us_locals1"]},
    "WNMU.us": {"display": "WNMU-DT", "sources": [["US_LOCALS1", "WNMU-DT.us_locals1"]], "aliases": ["WNMU-DT.us_locals1"]},
    "WNNE.us": {"display": "WNNE-DT", "sources": [["US_LOCALS1", "WNNE-DT.us_locals1"]], "aliases": ["WNNE-DT.us_locals1"]},
    "WNOL.us": {"display": "WNOL-DT", "sources": [["US_LOCALS1", "WNOL-DT.us_locals1"]], "aliases": ["WNOL-DT.us_locals1"]},
    "WNPI.us": {"display": "WNPI-DT", "sources": [["US_LOCALS1", "WNPI-DT.us_locals1"], ["US_LOCALS1", "WPBS-DT.us_locals1"]], "aliases": ["WNPI-DT.us_locals1", "WPBS-DT.us_locals1"]},
    "WNPT.us": {"display": "WNPT-DT", "sources": [["US_LOCALS1", "WNPT-DT.us_locals1"]], "aliases": ["WNPT-DT.us_locals1"]},
    "WNPX.us": {"display": "WNPX-DT", "sources": [["US_LOCALS1", "WNPX-DT.us_locals1"]], "aliases": ["WNPX-DT.us_locals1"]},
    "WNUV.us": {"display": "WNUV-DT", "sources": [["US_LOCALS1", "WNUV-DT.us_locals1"]], "aliases": ["WNUV-DT.us_locals1"]},
    "WNWO.us": {"display": "WNWO-DT", "sources": [["US_LOCALS1", "WNWO-DT.us_locals1"]], "aliases": ["WNWO-DT.us_locals1"]},
    "WNYA.us": {"display": "WNYA-DT", "sources": [["US_LOCALS1", "WNYA-DT.us_locals1"]], "aliases": ["WNYA-DT.us_locals1"]},
    "WNYE.us": {"display": "WNYE-DT", "sources": [["US_LOCALS1", "WNYE-DT.us_locals1"]], "aliases": ["WNYE-DT.us_locals1"]},
    "WNYF.us": {"display": "WNYF-CD", "sources": [["US_LOCALS1", "WNYF-CD.us_locals1"], ["US_LOCALS1", "WWNY-CD.us_locals1"]], "aliases": ["WNYF-CD.us_locals1", "WWNY-CD.us_locals1"]},
    "WNYJ.us": {"display": "WNYJ-DT", "sources": [["US_LOCALS1", "WNYJ-DT.us_locals1"]], "aliases": ["WNYJ-DT.us_locals1"]},
    "WNYO.us": {"display": "WNYO-DT", "sources": [["US_LOCALS1", "WNYO-DT.us_locals1"]], "aliases": ["WNYO-DT.us_locals1"]},
    "WNYW.us": {"display": "WNYW (FOX) New York", "sources": [["US_LOCALS1", "WNYW-DT.us_locals1"]], "aliases": ["WNYW-DT.us_locals1"]},
    "WOAI.2.us": {"display": "WOAI-DT2", "sources": [["US_LOCALS1", "WOAI-DT2.us_locals1"]], "aliases": ["WOAI-DT2.us_locals1"]},
    "WOAI.us": {"display": "WOAI-DT", "sources": [["US_LOCALS1", "WOAI-DT.us_locals1"]], "aliases": ["WOAI-DT.us_locals1"]},
    "WOAY.us": {"display": "WOAY-DT", "sources": [["US_LOCALS1", "WOAY-DT.us_locals1"]], "aliases": ["WOAY-DT.us_locals1"]},
    "WOCV.us": {"display": "WOCV-CD", "sources": [["US_LOCALS1", "WOCV-CD.us_locals1"], ["US_LOCALS1", "KQSY-LD.us_locals1"], ["US_LOCALS1", "KPOM-CD.us_locals1"], ["US_LOCALS1", "KDIT-CD.us_locals1"]], "aliases": ["KDIT-CD.us_locals1", "KPOM-CD.us_locals1", "KQSY-LD.us_locals1", "WOCV-CD.us_locals1"]},
    "WOFL.us": {"display": "WOFL-DT", "sources": [["US_LOCALS1", "WOFL-DT.us_locals1"]], "aliases": ["WOFL-DT.us_locals1"]},
    "WOGX.us": {"display": "WOGX-DT", "sources": [["US_LOCALS1", "WOGX-DT.us_locals1"]], "aliases": ["WOGX-DT.us_locals1"]},
    "WOHL.2.us": {"display": "WOHL-CD2", "sources": [["US_LOCALS1", "WOHL-CD2.us_locals1"]], "aliases": ["WOHL-CD2.us_locals1"]},
    "WOHL.us": {"display": "WOHL-CD", "sources": [["US_LOCALS1", "WOHL-CD.us_locals1"], ["US_LOCALS1", "WAMS-LD.us_locals1"]], "aliases": ["WAMS-LD.us_locals1", "WOHL-CD.us_locals1"]},
    "WOHZ.us": {"display": "WOHZ-CD", "sources": [["US_LOCALS1", "WOHZ-CD.us_locals1"], ["US_LOCALS1", "WTCL-LD.us_locals1"]], "aliases": ["WOHZ-CD.us_locals1", "WTCL-LD.us_locals1"]},
    "WOI.us": {"display": "WOI-DT", "sources": [["US_LOCALS1", "WOI-DT.us_locals1"]], "aliases": ["WOI-DT.us_locals1"]},
    "WOIL.us": {"display": "WOIL-CD", "sources": [["US_LOCALS1", "WOIL-CD.us_locals1"]], "aliases": ["WOIL-CD.us_locals1"]},
    "WOIO.us": {"display": "WOIO-DT", "sources": [["US_LOCALS1", "WOIO-DT.us_locals1"], ["US_LOCALS1", "WOIO-LD.us_locals1"]], "aliases": ["WOIO-DT.us_locals1", "WOIO-LD.us_locals1"]},
    "WOKZ.us": {"display": "WOKZ-CD", "sources": [["US_LOCALS1", "WOKZ-CD.us_locals1"], ["US_LOCALS1", "WOBC-LD.us_locals1"], ["US_LOCALS1", "WOHO-CD.us_locals1"], ["US_LOCALS1", "WXSP-CD.us_locals1"], ["US_LOCALS1", "WOLP-CD.us_locals1"], ["US_LOCALS1", "WOMS-CD.us_locals1"]], "aliases": ["WOBC-LD.us_locals1", "WOHO-CD.us_locals1", "WOKZ-CD.us_locals1", "WOLP-CD.us_locals1", "WOMS-CD.us_locals1", "WXSP-CD.us_locals1"]},
    "WOLO.us": {"display": "WOLO-DT", "sources": [["US_LOCALS1", "WOLO-DT.us_locals1"]], "aliases": ["WOLO-DT.us_locals1"]},
    "WONO.us": {"display": "WONO-CD", "sources": [["US_LOCALS1", "WONO-CD.us_locals1"]], "aliases": ["WONO-CD.us_locals1"]},
    "WOOD.us": {"display": "WOOD-LD", "sources": [["US_LOCALS1", "WOOD-LD.us_locals1"], ["US_LOCALS1", "WOOD-DT.us_locals1"]], "aliases": ["WOOD-DT.us_locals1", "WOOD-LD.us_locals1"]},
    "WORA.us": {"display": "WORA-DT", "sources": [["US_LOCALS1", "WORA-DT.us_locals1"], ["US_LOCALS1", "WRFB-DT.us_locals1"], ["US_LOCALS1", "W29EE-D.us_locals1"]], "aliases": ["W29EE-D.us_locals1", "WORA-DT.us_locals1", "WRFB-DT.us_locals1"]},
    "WORLD.Channel.us": {"display": "WORLD Channel", "sources": [["US2", "WORLD.Channel.us2"]], "aliases": ["WORLD.Channel.us2"]},
    "WORO.us": {"display": "WORO-DT", "sources": [["US_LOCALS1", "WORO-DT.us_locals1"]], "aliases": ["WORO-DT.us_locals1"]},
    "WOST.us": {"display": "WOST-DT", "sources": [["US_LOCALS1", "WOST-DT.us_locals1"]], "aliases": ["WOST-DT.us_locals1"]},
    "WOSU.us": {"display": "WOSU-DT", "sources": [["US_LOCALS1", "WOSU-DT.us_locals1"]], "aliases": ["WOSU-DT.us_locals1"]},
    "WOTF.us": {"display": "WOTF-DT", "sources": [["US_LOCALS1", "WOTF-DT.us_locals1"]], "aliases": ["WOTF-DT.us_locals1"]},
    "WOTM.us": {"display": "WOTM-LD", "sources": [["US_LOCALS1", "WOTM-LD.us_locals1"], ["US_LOCALS1", "WEAC-CD.us_locals1"]], "aliases": ["WEAC-CD.us_locals1", "WOTM-LD.us_locals1"]},
    "WOTV.us": {"display": "WOTV-DT", "sources": [["US_LOCALS1", "WOTV-DT.us_locals1"]], "aliases": ["WOTV-DT.us_locals1"]},
    "WOUB.us": {"display": "WOUB-DT", "sources": [["US_LOCALS1", "WOUB-DT.us_locals1"], ["US_LOCALS1", "WOUC-DT.us_locals1"]], "aliases": ["WOUB-DT.us_locals1", "WOUC-DT.us_locals1"]},
    "WOVA.us": {"display": "WOVA-LD", "sources": [["US_LOCALS1", "WOVA-LD.us_locals1"]], "aliases": ["WOVA-LD.us_locals1"]},
    "WOWK.us": {"display": "WOWK-DT", "sources": [["US_LOCALS1", "WOWK-DT.us_locals1"]], "aliases": ["WOWK-DT.us_locals1"]},
    "WOWT.us": {"display": "WOWT-DT", "sources": [["US_LOCALS1", "WOWT-DT.us_locals1"]], "aliases": ["WOWT-DT.us_locals1"]},
    "WPBF.us": {"display": "WPBF-DT", "sources": [["US_LOCALS1", "WPBF-DT.us_locals1"]], "aliases": ["WPBF-DT.us_locals1"]},
    "WPBI.2.us": {"display": "WPBI-LD2", "sources": [["US_LOCALS1", "WPBI-LD2.us_locals1"]], "aliases": ["WPBI-LD2.us_locals1"]},
    "WPBI.us": {"display": "WPBI-LD", "sources": [["US_LOCALS1", "WPBI-LD.us_locals1"]], "aliases": ["WPBI-LD.us_locals1"]},
    "WPBM.us": {"display": "WPBM-DT", "sources": [["US_LOCALS1", "WPBM-DT.us_locals1"]], "aliases": ["WPBM-DT.us_locals1"]},
    "WPBN.us": {"display": "WPBN-DT", "sources": [["US_LOCALS1", "WPBN-DT.us_locals1"], ["US_LOCALS1", "WTOM-DT.us_locals1"]], "aliases": ["WPBN-DT.us_locals1", "WTOM-DT.us_locals1"]},
    "WPBT.us": {"display": "WPBT-DT", "sources": [["US_LOCALS1", "WPBT-DT.us_locals1"], ["US_LOCALS1", "W31DC-D.us_locals1"]], "aliases": ["W31DC-D.us_locals1", "WPBT-DT.us_locals1"]},
    "WPBY.us": {"display": "WPBY-LD", "sources": [["US_LOCALS1", "WPBY-LD.us_locals1"]], "aliases": ["WPBY-LD.us_locals1"]},
    "WPCH.us": {"display": "Peachtree TV (WPCH) Atlanta", "sources": [["US2", "Peachtree.TV.us2"], ["US_LOCALS1", "WPCH-DT.us_locals1"]], "aliases": ["Peachtree.TV.us2", "WPCH-DT.us_locals1"]},
    "WPCT.us": {"display": "WPCT-DT", "sources": [["US_LOCALS1", "WPCT-DT.us_locals1"]], "aliases": ["WPCT-DT.us_locals1"]},
    "WPDE.us": {"display": "WPDE-DT", "sources": [["US_LOCALS1", "WPDE-DT.us_locals1"]], "aliases": ["WPDE-DT.us_locals1"]},
    "WPDP.us": {"display": "WPDP-CD", "sources": [["US_LOCALS1", "WPDP-CD.us_locals1"], ["US_LOCALS1", "WTVC-DT.us_locals1"]], "aliases": ["WPDP-CD.us_locals1", "WTVC-DT.us_locals1"]},
    "WPEC.us": {"display": "WPEC-DT", "sources": [["US_LOCALS1", "WPEC-DT.us_locals1"]], "aliases": ["WPEC-DT.us_locals1"]},
    "WPGA.DT.us": {"display": "WPGA-DT", "sources": [["US_LOCALS1", "WPGA-DT.us_locals1"]], "aliases": ["WPGA-DT.us_locals1"]},
    "WPGA.LD.us": {"display": "WPGA-LD", "sources": [["US_LOCALS1", "WPGA-LD.us_locals1"]], "aliases": ["WPGA-LD.us_locals1"]},
    "WPGH.us": {"display": "WPGH-DT", "sources": [["US_LOCALS1", "WPGH-DT.us_locals1"]], "aliases": ["WPGH-DT.us_locals1"]},
    "WPGX.us": {"display": "WPGX-DT", "sources": [["US_LOCALS1", "WPGX-DT.us_locals1"]], "aliases": ["WPGX-DT.us_locals1"]},
    "WPHA.us": {"display": "WPHA-CD", "sources": [["US_LOCALS1", "WPHA-CD.us_locals1"]], "aliases": ["WPHA-CD.us_locals1"]},
    "WPHL.us": {"display": "WPHL (CW) Philadelphia", "sources": [["US_LOCALS1", "WPHL-DT.us_locals1"]], "aliases": ["WPHL-DT.us_locals1"]},
    "WPHY.us": {"display": "WPHY-CD", "sources": [["US_LOCALS1", "WPHY-CD.us_locals1"]], "aliases": ["WPHY-CD.us_locals1"]},
    "WPIX.us": {"display": "WPIX (CW) New York", "sources": [["US_LOCALS1", "WPIX-DT.us_locals1"]], "aliases": ["WPIX-DT.us_locals1"]},
    "WPKD.us": {"display": "WPKD-DT", "sources": [["US_LOCALS1", "WPKD-DT.us_locals1"]], "aliases": ["WPKD-DT.us_locals1"]},
    "WPLG.us": {"display": "WPLG-DT", "sources": [["US_LOCALS1", "WPLG-DT.us_locals1"]], "aliases": ["WPLG-DT.us_locals1"]},
    "WPMT.us": {"display": "WPMT-DT", "sources": [["US_LOCALS1", "WPMT-DT.us_locals1"]], "aliases": ["WPMT-DT.us_locals1"]},
    "WPNT.us": {"display": "WPNT-DT", "sources": [["US_LOCALS1", "WPNT-DT.us_locals1"]], "aliases": ["WPNT-DT.us_locals1"]},
    "WPPT.us": {"display": "WPPT-DT", "sources": [["US_LOCALS1", "WPPT-DT.us_locals1"]], "aliases": ["WPPT-DT.us_locals1"]},
    "WPRI.2.us": {"display": "WPRI-DT2", "sources": [["US_LOCALS1", "WPRI-DT2.us_locals1"]], "aliases": ["WPRI-DT2.us_locals1"]},
    "WPRI.us": {"display": "WPRI-DT", "sources": [["US_LOCALS1", "WPRI-DT.us_locals1"]], "aliases": ["WPRI-DT.us_locals1"]},
    "WPRQ.us": {"display": "WPRQ-LD", "sources": [["US_LOCALS1", "WPRQ-LD.us_locals1"]], "aliases": ["WPRQ-LD.us_locals1"]},
    "WPSD.us": {"display": "WPSD-DT", "sources": [["US_LOCALS1", "WPSD-DT.us_locals1"]], "aliases": ["WPSD-DT.us_locals1"]},
    "WPSG.us": {"display": "WPSG-DT", "sources": [["US_LOCALS1", "WPSG-DT.us_locals1"]], "aliases": ["WPSG-DT.us_locals1"]},
    "WPSJ.us": {"display": "WPSJ-CD", "sources": [["US_LOCALS1", "WPSJ-CD.us_locals1"], ["US_LOCALS1", "KJJM-LD.us_locals1"], ["US_LOCALS1", "KOBS-LD.us_locals1"], ["US_LOCALS1", "KSSJ-LD.us_locals1"], ["US_LOCALS1", "WTAM-LD.us_locals1"], ["US_LOCALS1", "KLDF-CD.us_locals1"], ["US_LOCALS1", "WFEF-LD.us_locals1"], ["US_LOCALS1", "KMQV-LD.us_locals1"], ["US_LOCALS1", "WLEKLD.us_locals1"], ["US_LOCALS1", "WODP-LD.us_locals1"], ["US_LOCALS1", "KZMM-CD.us_locals1"], ["US_LOCALS1", "WTSJ-LD.us_locals1"], ["US_LOCALS1", "WDUM-LD.us_locals1"], ["US_LOCALS1", "KPFW-LD.us_locals1"], ["US_LOCALS1", "K17JI-D.us_locals1"], ["US_LOCALS1", "KPDF-CD.us_locals1"], ["US_LOCALS1", "KTOU-LD.us_locals1"], ["US_LOCALS1", "W30EH-D.us_locals1"], ["US_LOCALS1", "KSBO-CD.us_locals1"], ["US_LOCALS1", "WMVH-CD.us_locals1"], ["US_LOCALS1", "WQDI-LD.us_locals1"]], "aliases": ["K17JI-D.us_locals1", "KJJM-LD.us_locals1", "KLDF-CD.us_locals1", "KMQV-LD.us_locals1", "KOBS-LD.us_locals1", "KPDF-CD.us_locals1", "KPFW-LD.us_locals1", "KSBO-CD.us_locals1", "KSSJ-LD.us_locals1", "KTOU-LD.us_locals1", "KZMM-CD.us_locals1", "W30EH-D.us_locals1", "WDUM-LD.us_locals1", "WFEF-LD.us_locals1", "WLEKLD.us_locals1", "WMVH-CD.us_locals1", "WODP-LD.us_locals1", "WPSJ-CD.us_locals1", "WQDI-LD.us_locals1", "WTAM-LD.us_locals1", "WTSJ-LD.us_locals1"]},
    "WPSX.us": {"display": "WPSX-DT", "sources": [["US_LOCALS1", "WPSX-DT.us_locals1"]], "aliases": ["WPSX-DT.us_locals1"]},
    "WPTA.2.us": {"display": "WPTA-DT2", "sources": [["US_LOCALS1", "WPTA-DT2.us_locals1"]], "aliases": ["WPTA-DT2.us_locals1"]},
    "WPTA.us": {"display": "WPTA-DT", "sources": [["US_LOCALS1", "WPTA-DT.us_locals1"]], "aliases": ["WPTA-DT.us_locals1"]},
    "WPTD.us": {"display": "WPTD-DT", "sources": [["US_LOCALS1", "WPTD-DT.us_locals1"], ["US_LOCALS1", "W32DS-D.us_locals1"]], "aliases": ["W32DS-D.us_locals1", "WPTD-DT.us_locals1"]},
    "WPTO.us": {"display": "WPTO-DT", "sources": [["US_LOCALS1", "WPTO-DT.us_locals1"]], "aliases": ["WPTO-DT.us_locals1"]},
    "WPTV.us": {"display": "WPTV-DT", "sources": [["US_LOCALS1", "WPTV-DT.us_locals1"]], "aliases": ["WPTV-DT.us_locals1"]},
    "WPTZ.us": {"display": "WPTZ-DT", "sources": [["US_LOCALS1", "WPTZ-DT.us_locals1"]], "aliases": ["WPTZ-DT.us_locals1"]},
    "WPVI.us": {"display": "WPVI (ABC) Philadelphia", "sources": [["US_LOCALS1", "WPVI-DT.us_locals1"]], "aliases": ["WPVI-DT.us_locals1"]},
    "WPVN.us": {"display": "WPVN-CD", "sources": [["US_LOCALS1", "WPVN-CD.us_locals1"]], "aliases": ["WPVN-CD.us_locals1"]},
    "WPWR.us": {"display": "WPWR-DT", "sources": [["US_LOCALS1", "WPWR-DT.us_locals1"]], "aliases": ["WPWR-DT.us_locals1"]},
    "WPXI.us": {"display": "WPXI-DT", "sources": [["US_LOCALS1", "WPXI-DT.us_locals1"]], "aliases": ["WPXI-DT.us_locals1"]},
    "WPXT.us": {"display": "WPXT-DT", "sources": [["US_LOCALS1", "WPXT-DT.us_locals1"]], "aliases": ["WPXT-DT.us_locals1"]},
    "WQAD.us": {"display": "WQAD-DT", "sources": [["US_LOCALS1", "WQAD-DT.us_locals1"]], "aliases": ["WQAD-DT.us_locals1"]},
    "WQCW.us": {"display": "WQCW-DT", "sources": [["US_LOCALS1", "WQCW-DT.us_locals1"]], "aliases": ["WQCW-DT.us_locals1"]},
    "WQED.us": {"display": "WQED-DT", "sources": [["US_LOCALS1", "WQED-DT.us_locals1"]], "aliases": ["WQED-DT.us_locals1"]},
    "WQHS.us": {"display": "WQHS-DT", "sources": [["US_LOCALS1", "WQHS-DT.us_locals1"]], "aliases": ["WQHS-DT.us_locals1"]},
    "WQIZ.us": {"display": "WQIZ-LD", "sources": [["US_LOCALS1", "WQIZ-LD.us_locals1"], ["US_LOCALS1", "WGCT-CD.us_locals1"], ["US_LOCALS1", "WXCB-CD.us_locals1"], ["US_LOCALS1", "WOCB-CD.us_locals1"]], "aliases": ["WGCT-CD.us_locals1", "WOCB-CD.us_locals1", "WQIZ-LD.us_locals1", "WXCB-CD.us_locals1"]},
    "WQLN.us": {"display": "WQLN-DT", "sources": [["US_LOCALS1", "WQLN-DT.us_locals1"]], "aliases": ["WQLN-DT.us_locals1"]},
    "WQMC.us": {"display": "WQMC-LD", "sources": [["US_LOCALS1", "WQMC-LD.us_locals1"]], "aliases": ["WQMC-LD.us_locals1"]},
    "WQMY.us": {"display": "WQMY-DT", "sources": [["US_LOCALS1", "WQMY-DT.us_locals1"]], "aliases": ["WQMY-DT.us_locals1"]},
    "WQOW.us": {"display": "WQOW-DT", "sources": [["US_LOCALS1", "WQOW-DT.us_locals1"]], "aliases": ["WQOW-DT.us_locals1"]},
    "WQPT.us": {"display": "WQPT-DT", "sources": [["US_LOCALS1", "WQPT-DT.us_locals1"]], "aliases": ["WQPT-DT.us_locals1"]},
    "WQRF.us": {"display": "WQRF-DT", "sources": [["US_LOCALS1", "WQRF-DT.us_locals1"]], "aliases": ["WQRF-DT.us_locals1"]},
    "WQSJ.us": {"display": "WQSJ-CD", "sources": [["US_LOCALS1", "WQSJ-CD.us_locals1"]], "aliases": ["WQSJ-CD.us_locals1"]},
    "WRAL.us": {"display": "WRAL-DT", "sources": [["US_LOCALS1", "WRAL-DT.us_locals1"]], "aliases": ["WRAL-DT.us_locals1"]},
    "WRAY.us": {"display": "WRAY-DT", "sources": [["US_LOCALS1", "WRAY-DT.us_locals1"]], "aliases": ["WRAY-DT.us_locals1"]},
    "WRAZ.us": {"display": "WRAZ-DT", "sources": [["US_LOCALS1", "WRAZ-DT.us_locals1"]], "aliases": ["WRAZ-DT.us_locals1"]},
    "WRBL.us": {"display": "WRBL-DT", "sources": [["US_LOCALS1", "WRBL-DT.us_locals1"]], "aliases": ["WRBL-DT.us_locals1"]},
    "WRBW.us": {"display": "WRBW-DT", "sources": [["US_LOCALS1", "WRBW-DT.us_locals1"]], "aliases": ["WRBW-DT.us_locals1"]},
    "WRC.us": {"display": "WRC (NBC) Washington", "sources": [["US_LOCALS1", "WRC-DT.us_locals1"]], "aliases": ["WRC-DT.us_locals1"]},
    "WRCB.us": {"display": "WRCB-DT", "sources": [["US_LOCALS1", "WRCB-DT.us_locals1"]], "aliases": ["WRCB-DT.us_locals1"]},
    "WRCF.us": {"display": "WRCF-CD", "sources": [["US_LOCALS1", "WRCF-CD.us_locals1"]], "aliases": ["WRCF-CD.us_locals1"]},
    "WRCX.us": {"display": "WRCX-LD", "sources": [["US_LOCALS1", "WRCX-LD.us_locals1"]], "aliases": ["WRCX-LD.us_locals1"]},
    "WRDC.us": {"display": "WRDC-DT", "sources": [["US_LOCALS1", "WRDC-DT.us_locals1"]], "aliases": ["WRDC-DT.us_locals1"]},
    "WRDE.us": {"display": "WRDE-LD", "sources": [["US_LOCALS1", "WRDE-LD.us_locals1"]], "aliases": ["WRDE-LD.us_locals1"]},
    "WRDQ.us": {"display": "WRDQ-DT", "sources": [["US_LOCALS1", "WRDQ-DT.us_locals1"]], "aliases": ["WRDQ-DT.us_locals1"]},
    "WRDW.us": {"display": "WRDW-DT", "sources": [["US_LOCALS1", "WRDW-DT.us_locals1"]], "aliases": ["WRDW-DT.us_locals1"]},
    "WREG.us": {"display": "WREG-DT", "sources": [["US_LOCALS1", "WREG-DT.us_locals1"]], "aliases": ["WREG-DT.us_locals1"]},
    "WREP.us": {"display": "WREP-LD", "sources": [["US_LOCALS1", "WREP-LD.us_locals1"]], "aliases": ["WREP-LD.us_locals1"]},
    "WREX.us": {"display": "WREX-DT", "sources": [["US_LOCALS1", "WREX-DT.us_locals1"]], "aliases": ["WREX-DT.us_locals1"]},
    "WRGB.us": {"display": "WRGB-DT", "sources": [["US_LOCALS1", "WRGB-DT.us_locals1"]], "aliases": ["WRGB-DT.us_locals1"]},
    "WRGT.us": {"display": "WRGT-DT", "sources": [["US_LOCALS1", "WRGT-DT.us_locals1"]], "aliases": ["WRGT-DT.us_locals1"]},
    "WRGX.us": {"display": "WRGX-LD", "sources": [["US_LOCALS1", "WRGX-LD.us_locals1"]], "aliases": ["WRGX-LD.us_locals1"]},
    "WRIC.us": {"display": "WRIC-DT", "sources": [["US_LOCALS1", "WRIC-DT.us_locals1"]], "aliases": ["WRIC-DT.us_locals1"]},
    "WRLD.us": {"display": "WRLD-LD", "sources": [["US_LOCALS1", "WRLD-LD.us_locals1"]], "aliases": ["WRLD-LD.us_locals1"]},
    "WRLH.us": {"display": "WRLH-DT", "sources": [["US_LOCALS1", "WRLH-DT.us_locals1"]], "aliases": ["WRLH-DT.us_locals1"]},
    "WRMD.us": {"display": "WRMD-CD", "sources": [["US_LOCALS1", "WRMD-CD.us_locals1"]], "aliases": ["WRMD-CD.us_locals1"]},
    "WROC.us": {"display": "WROC-DT", "sources": [["US_LOCALS1", "WROC-DT.us_locals1"]], "aliases": ["WROC-DT.us_locals1"]},
    "WRR.101.9.us": {"display": "WRR 101.9", "sources": [["US2", "WRR.101.9.us2"]], "aliases": ["WRR.101.9.us2"]},
    "WRSP.us": {"display": "WRSP-DT", "sources": [["US_LOCALS1", "WRSP-DT.us_locals1"]], "aliases": ["WRSP-DT.us_locals1"]},
    "WRTD.us": {"display": "WRTD-CD", "sources": [["US_LOCALS1", "WRTD-CD.us_locals1"]], "aliases": ["WRTD-CD.us_locals1"]},
    "WRTV.us": {"display": "WRTV-DT", "sources": [["US_LOCALS1", "WRTV-DT.us_locals1"]], "aliases": ["WRTV-DT.us_locals1"]},
    "WRUA.us": {"display": "WRUA-DT", "sources": [["US_LOCALS1", "WRUA-DT.us_locals1"]], "aliases": ["WRUA-DT.us_locals1"]},
    "WRUF.us": {"display": "WRUF-LD", "sources": [["US_LOCALS1", "WRUF-LD.us_locals1"]], "aliases": ["WRUF-LD.us_locals1"]},
    "WRXY.us": {"display": "WRXY-DT", "sources": [["US_LOCALS1", "WRXY-DT.us_locals1"]], "aliases": ["WRXY-DT.us_locals1"]},
    "WRZB.us": {"display": "WRZB-LD", "sources": [["US_LOCALS1", "WRZB-LD.us_locals1"]], "aliases": ["WRZB-LD.us_locals1"]},
    "WSAV.2.us": {"display": "WSAV-DT2", "sources": [["US_LOCALS1", "WSAV-DT2.us_locals1"]], "aliases": ["WSAV-DT2.us_locals1"]},
    "WSAV.3.us": {"display": "WSAV-DT3", "sources": [["US_LOCALS1", "WSAV-DT3.us_locals1"]], "aliases": ["WSAV-DT3.us_locals1"]},
    "WSAV.us": {"display": "WSAV-DT", "sources": [["US_LOCALS1", "WSAV-DT.us_locals1"]], "aliases": ["WSAV-DT.us_locals1"]},
    "WSAZ.us": {"display": "WSAZ-DT", "sources": [["US_LOCALS1", "WSAZ-DT.us_locals1"]], "aliases": ["WSAZ-DT.us_locals1"]},
    "WSB.us": {"display": "WSB (ABC) Atlanta", "sources": [["US_LOCALS1", "WSB-LD.us_locals1"], ["US_LOCALS1", "WSB-DT.us_locals1"]], "aliases": ["WSB-DT.us_locals1", "WSB-LD.us_locals1"]},
    "WSBE.us": {"display": "WSBE-DT", "sources": [["US_LOCALS1", "WSBE-DT.us_locals1"]], "aliases": ["WSBE-DT.us_locals1"]},
    "WSBK.us": {"display": "WSBK-DT", "sources": [["US_LOCALS1", "WSBK-DT.us_locals1"]], "aliases": ["WSBK-DT.us_locals1"]},
    "WSBS.us": {"display": "WSBS-DT", "sources": [["US_LOCALS1", "WSBS-DT.us_locals1"], ["US_LOCALS1", "WSBS-CD.us_locals1"]], "aliases": ["WSBS-CD.us_locals1", "WSBS-DT.us_locals1"]},
    "WSBT.2.us": {"display": "WSBT-DT2", "sources": [["US_LOCALS1", "WSBT-DT2.us_locals1"]], "aliases": ["WSBT-DT2.us_locals1"]},
    "WSBT.us": {"display": "WSBT-DT", "sources": [["US_LOCALS1", "WSBT-DT.us_locals1"]], "aliases": ["WSBT-DT.us_locals1"]},
    "WSCV.us": {"display": "WSCV (Telemundo) Miami", "sources": [["US_LOCALS1", "WSCV-DT.us_locals1"]], "aliases": ["WSCV-DT.us_locals1"]},
    "WSEE.us": {"display": "WSEE-DT", "sources": [["US_LOCALS1", "WSEE-DT.us_locals1"]], "aliases": ["WSEE-DT.us_locals1"]},
    "WSFA.us": {"display": "WSFA-DT", "sources": [["US_LOCALS1", "WSFA-DT.us_locals1"]], "aliases": ["WSFA-DT.us_locals1"]},
    "WSFL.us": {"display": "WSFL-DT", "sources": [["US_LOCALS1", "WSFL-DT.us_locals1"]], "aliases": ["WSFL-DT.us_locals1"]},
    "WSFX.us": {"display": "WSFX-DT", "sources": [["US_LOCALS1", "WSFX-DT.us_locals1"]], "aliases": ["WSFX-DT.us_locals1"]},
    "WSHM.us": {"display": "WSHM-LD", "sources": [["US_LOCALS1", "WSHM-LD.us_locals1"]], "aliases": ["WSHM-LD.us_locals1"]},
    "WSIL.us": {"display": "WSIL-DT", "sources": [["US_LOCALS1", "WSIL-DT.us_locals1"], ["US_LOCALS1", "KPOB-DT.us_locals1"], ["US_LOCALS1", "K10KM-D.us_locals1"]], "aliases": ["K10KM-D.us_locals1", "KPOB-DT.us_locals1", "WSIL-DT.us_locals1"]},
    "WSJN.us": {"display": "WSJN-CD", "sources": [["US_LOCALS1", "WSJN-CD.us_locals1"]], "aliases": ["WSJN-CD.us_locals1"]},
    "WSJT.us": {"display": "WSJT-LD", "sources": [["US_LOCALS1", "WSJT-LD.us_locals1"]], "aliases": ["WSJT-LD.us_locals1"]},
    "WSJU.us": {"display": "WSJU-DT", "sources": [["US_LOCALS1", "WSJU-DT.us_locals1"]], "aliases": ["WSJU-DT.us_locals1"]},
    "WSKG.us": {"display": "WSKG-DT", "sources": [["US_LOCALS1", "WSKG-DT.us_locals1"], ["US_LOCALS1", "WSKA-DT.us_locals1"]], "aliases": ["WSKA-DT.us_locals1", "WSKG-DT.us_locals1"]},
    "WSKY.us": {"display": "WSKY-DT", "sources": [["US_LOCALS1", "WSKY-DT.us_locals1"]], "aliases": ["WSKY-DT.us_locals1"]},
    "WSLN.us": {"display": "WSLN-DT", "sources": [["US_LOCALS1", "WSLN-DT.us_locals1"]], "aliases": ["WSLN-DT.us_locals1"]},
    "WSLS.us": {"display": "WSLS-DT", "sources": [["US_LOCALS1", "WSLS-DT.us_locals1"]], "aliases": ["WSLS-DT.us_locals1"]},
    "WSMH.2.us": {"display": "WSMH-DT2", "sources": [["US_LOCALS1", "WSMH-DT2.us_locals1"]], "aliases": ["WSMH-DT2.us_locals1"]},
    "WSMH.us": {"display": "WSMH-DT", "sources": [["US_LOCALS1", "WSMH-DT.us_locals1"]], "aliases": ["WSMH-DT.us_locals1"]},
    "WSNN.us": {"display": "WSNN-LD", "sources": [["US_LOCALS1", "WSNN-LD.us_locals1"]], "aliases": ["WSNN-LD.us_locals1"]},
    "WSNS.us": {"display": "WSNS-DT", "sources": [["US_LOCALS1", "WSNS-DT.us_locals1"]], "aliases": ["WSNS-DT.us_locals1"]},
    "WSOC.us": {"display": "WSOC-LD", "sources": [["US_LOCALS1", "WSOC-LD.us_locals1"], ["US_LOCALS1", "WSOC-DT.us_locals1"], ["US_LOCALS1", "W26FA-D.us_locals1"]], "aliases": ["W26FA-D.us_locals1", "WSOC-DT.us_locals1", "WSOC-LD.us_locals1"]},
    "WSOT.us": {"display": "WSOT-LD", "sources": [["US_LOCALS1", "WSOT-LD.us_locals1"]], "aliases": ["WSOT-LD.us_locals1"]},
    "WSRE.us": {"display": "WSRE-DT", "sources": [["US_LOCALS1", "WSRE-DT.us_locals1"]], "aliases": ["WSRE-DT.us_locals1"]},
    "WSST.us": {"display": "WSST-DT", "sources": [["US_LOCALS1", "WSST-DT.us_locals1"]], "aliases": ["WSST-DT.us_locals1"]},
    "WSTE.us": {"display": "WSTE-DT", "sources": [["US_LOCALS1", "WSTE-DT.us_locals1"]], "aliases": ["WSTE-DT.us_locals1"]},
    "WSTM.us": {"display": "WSTM-DT", "sources": [["US_LOCALS1", "WSTM-DT.us_locals1"]], "aliases": ["WSTM-DT.us_locals1"]},
    "WSTR.us": {"display": "WSTR-DT", "sources": [["US_LOCALS1", "WSTR-DT.us_locals1"]], "aliases": ["WSTR-DT.us_locals1"]},
    "WSUR.us": {"display": "WSUR-DT", "sources": [["US_LOCALS1", "WSUR-DT.us_locals1"], ["US_LOCALS1", "WLII-DT.us_locals1"], ["US_LOCALS1", "WOLE-DT.us_locals1"]], "aliases": ["WLII-DT.us_locals1", "WOLE-DT.us_locals1", "WSUR-DT.us_locals1"]},
    "WSVF.us": {"display": "WSVF-CD", "sources": [["US_LOCALS1", "WSVF-CD.us_locals1"]], "aliases": ["WSVF-CD.us_locals1"]},
    "WSVI.us": {"display": "WSVI-DT", "sources": [["US_LOCALS1", "WSVI-DT.us_locals1"]], "aliases": ["WSVI-DT.us_locals1"]},
    "WSVN.us": {"display": "WSVN-DT", "sources": [["US_LOCALS1", "WSVN-DT.us_locals1"]], "aliases": ["WSVN-DT.us_locals1"]},
    "WSVW.us": {"display": "WSVW-LD", "sources": [["US_LOCALS1", "WSVW-LD.us_locals1"], ["US_LOCALS1", "W22EX-D.us_locals1"]], "aliases": ["W22EX-D.us_locals1", "WSVW-LD.us_locals1"]},
    "WSWB.us": {"display": "WSWB-DT", "sources": [["US_LOCALS1", "WSWB-DT.us_locals1"]], "aliases": ["WSWB-DT.us_locals1"]},
    "WSWG.us": {"display": "WSWG-DT", "sources": [["US_LOCALS1", "WSWG-DT.us_locals1"]], "aliases": ["WSWG-DT.us_locals1"]},
    "WSYM.us": {"display": "WSYM-DT", "sources": [["US_LOCALS1", "WSYM-DT.us_locals1"]], "aliases": ["WSYM-DT.us_locals1"]},
    "WSYR.us": {"display": "WSYR-DT", "sources": [["US_LOCALS1", "WSYR-DT.us_locals1"]], "aliases": ["WSYR-DT.us_locals1"]},
    "WSYT.us": {"display": "WSYT-DT", "sources": [["US_LOCALS1", "WSYT-DT.us_locals1"]], "aliases": ["WSYT-DT.us_locals1"]},
    "WSYX.2.us": {"display": "WSYX-DT2", "sources": [["US_LOCALS1", "WSYX-DT2.us_locals1"]], "aliases": ["WSYX-DT2.us_locals1"]},
    "WSYX.3.us": {"display": "WSYX-DT3", "sources": [["US_LOCALS1", "WSYX-DT3.us_locals1"]], "aliases": ["WSYX-DT3.us_locals1"]},
    "WSYX.us": {"display": "WSYX-DT", "sources": [["US_LOCALS1", "WSYX-DT.us_locals1"]], "aliases": ["WSYX-DT.us_locals1"]},
    "WTAE.us": {"display": "WTAE-DT", "sources": [["US_LOCALS1", "WTAE-DT.us_locals1"]], "aliases": ["WTAE-DT.us_locals1"]},
    "WTAJ.us": {"display": "WTAJ-DT", "sources": [["US_LOCALS1", "WTAJ-DT.us_locals1"]], "aliases": ["WTAJ-DT.us_locals1"]},
    "WTAP.us": {"display": "WTAP-DT", "sources": [["US_LOCALS1", "WTAP-DT.us_locals1"]], "aliases": ["WTAP-DT.us_locals1"]},
    "WTAT.us": {"display": "WTAT-DT", "sources": [["US_LOCALS1", "WTAT-DT.us_locals1"]], "aliases": ["WTAT-DT.us_locals1"]},
    "WTCE.us": {"display": "WTCE-DT", "sources": [["US_LOCALS1", "WTCE-DT.us_locals1"]], "aliases": ["WTCE-DT.us_locals1"]},
    "WTCI.us": {"display": "WTCI-DT", "sources": [["US_LOCALS1", "WTCI-DT.us_locals1"]], "aliases": ["WTCI-DT.us_locals1"]},
    "WTCN.us": {"display": "WTCN-CD", "sources": [["US_LOCALS1", "WTCN-CD.us_locals1"]], "aliases": ["WTCN-CD.us_locals1"]},
    "WTEN.us": {"display": "WTEN-DT", "sources": [["US_LOCALS1", "WTEN-DT.us_locals1"]], "aliases": ["WTEN-DT.us_locals1"]},
    "WTFL.us": {"display": "WTFL-LD", "sources": [["US_LOCALS1", "WTFL-LD.us_locals1"]], "aliases": ["WTFL-LD.us_locals1"]},
    "WTGL.us": {"display": "WTGL-DT", "sources": [["US_LOCALS1", "WTGL-DT.us_locals1"]], "aliases": ["WTGL-DT.us_locals1"]},
    "WTGS.us": {"display": "WTGS-DT", "sources": [["US_LOCALS1", "WTGS-DT.us_locals1"]], "aliases": ["WTGS-DT.us_locals1"]},
    "WTHC.us": {"display": "WTHC-LD", "sources": [["US_LOCALS1", "WTHC-LD.us_locals1"]], "aliases": ["WTHC-LD.us_locals1"]},
    "WTHI.2.us": {"display": "WTHI-DT2", "sources": [["US_LOCALS1", "WTHI-DT2.us_locals1"]], "aliases": ["WTHI-DT2.us_locals1"]},
    "WTHI.us": {"display": "WTHI-DT", "sources": [["US_LOCALS1", "WTHI-DT.us_locals1"]], "aliases": ["WTHI-DT.us_locals1"]},
    "WTHR.us": {"display": "WTHR-DT", "sources": [["US_LOCALS1", "WTHR-DT.us_locals1"]], "aliases": ["WTHR-DT.us_locals1"]},
    "WTIC.us": {"display": "WTIC-DT", "sources": [["US_LOCALS1", "WTIC-DT.us_locals1"]], "aliases": ["WTIC-DT.us_locals1"]},
    "WTIN.us": {"display": "WTIN-DT", "sources": [["US_LOCALS1", "WTIN-DT.us_locals1"], ["US_LOCALS1", "WAPA-DT.us_locals1"], ["US_LOCALS1", "WNJX-DT.us_locals1"]], "aliases": ["WAPA-DT.us_locals1", "WNJX-DT.us_locals1", "WTIN-DT.us_locals1"]},
    "WTIU.us": {"display": "WTIU-DT", "sources": [["US_LOCALS1", "WTIU-DT.us_locals1"]], "aliases": ["WTIU-DT.us_locals1"]},
    "WTJP.us": {"display": "WTJP-DT", "sources": [["US_LOCALS1", "WTJP-DT.us_locals1"], ["US_LOCALS1", "KDOR-DT.us_locals1"], ["US_LOCALS1", "WRBJ-DT.us_locals1"], ["US_LOCALS1", "WHFT-DT.us_locals1"], ["US_LOCALS1", "WWTO-DT.us_locals1"], ["US_LOCALS1", "KTBN-DT.us_locals1"], ["US_LOCALS1", "KPJR-DT.us_locals1"], ["US_LOCALS1", "KNMT-DT.us_locals1"], ["US_LOCALS1", "KPAZ-DT.us_locals1"], ["US_LOCALS1", "KTBW-DT.us_locals1"]], "aliases": ["KDOR-DT.us_locals1", "KNMT-DT.us_locals1", "KPAZ-DT.us_locals1", "KPJR-DT.us_locals1", "KTBN-DT.us_locals1", "KTBW-DT.us_locals1", "WHFT-DT.us_locals1", "WRBJ-DT.us_locals1", "WTJP-DT.us_locals1", "WWTO-DT.us_locals1"]},
    "WTJR.us": {"display": "WTJR-DT", "sources": [["US_LOCALS1", "WTJR-DT.us_locals1"]], "aliases": ["WTJR-DT.us_locals1"]},
    "WTJX.us": {"display": "WTJX-DT", "sources": [["US_LOCALS1", "WTJX-DT.us_locals1"]], "aliases": ["WTJX-DT.us_locals1"]},
    "WTKR.us": {"display": "WTKR-DT", "sources": [["US_LOCALS1", "WTKR-DT.us_locals1"]], "aliases": ["WTKR-DT.us_locals1"]},
    "WTLF.us": {"display": "WTLF-DT", "sources": [["US_LOCALS1", "WTLF-DT.us_locals1"]], "aliases": ["WTLF-DT.us_locals1"]},
    "WTLJ.us": {"display": "WTLJ-DT", "sources": [["US_LOCALS1", "WTLJ-DT.us_locals1"]], "aliases": ["WTLJ-DT.us_locals1"]},
    "WTLV.us": {"display": "WTLV-DT", "sources": [["US_LOCALS1", "WTLV-DT.us_locals1"]], "aliases": ["WTLV-DT.us_locals1"]},
    "WTMH.us": {"display": "WTMH-LD", "sources": [["US_LOCALS1", "WTMH-LD.us_locals1"], ["US_LOCALS1", "WKTB-CD.us_locals1"]], "aliases": ["WKTB-CD.us_locals1", "WTMH-LD.us_locals1"]},
    "WTMJ.us": {"display": "WTMJ-DT", "sources": [["US_LOCALS1", "WTMJ-DT.us_locals1"]], "aliases": ["WTMJ-DT.us_locals1"]},
    "WTMO.us": {"display": "WTMO-CD", "sources": [["US_LOCALS1", "WTMO-CD.us_locals1"], ["US_LOCALS1", "WMVJ-CD.us_locals1"]], "aliases": ["WMVJ-CD.us_locals1", "WTMO-CD.us_locals1"]},
    "WTMV.us": {"display": "WTMV-LD", "sources": [["US_LOCALS1", "WTMV-LD.us_locals1"]], "aliases": ["WTMV-LD.us_locals1"]},
    "WTNH.us": {"display": "WTNH-DT", "sources": [["US_LOCALS1", "WTNH-DT.us_locals1"]], "aliases": ["WTNH-DT.us_locals1"]},
    "WTNZ.us": {"display": "WTNZ-DT", "sources": [["US_LOCALS1", "WTNZ-DT.us_locals1"]], "aliases": ["WTNZ-DT.us_locals1"]},
    "WTOC.us": {"display": "WTOC-DT", "sources": [["US_LOCALS1", "WTOC-DT.us_locals1"]], "aliases": ["WTOC-DT.us_locals1"]},
    "WTOG.us": {"display": "WTOG-DT", "sources": [["US_LOCALS1", "WTOG-DT.us_locals1"]], "aliases": ["WTOG-DT.us_locals1"]},
    "WTOK.us": {"display": "WTOK-DT", "sources": [["US_LOCALS1", "WTOK-DT.us_locals1"]], "aliases": ["WTOK-DT.us_locals1"]},
    "WTOL.us": {"display": "WTOL-DT", "sources": [["US_LOCALS1", "WTOL-DT.us_locals1"]], "aliases": ["WTOL-DT.us_locals1"]},
    "WTOV.2.us": {"display": "WTOV-DT2", "sources": [["US_LOCALS1", "WTOV-DT2.us_locals1"]], "aliases": ["WTOV-DT2.us_locals1"]},
    "WTOV.us": {"display": "WTOV-DT", "sources": [["US_LOCALS1", "WTOV-DT.us_locals1"]], "aliases": ["WTOV-DT.us_locals1"]},
    "WTPC.us": {"display": "WTPC-DT", "sources": [["US_LOCALS1", "WTPC-DT.us_locals1"], ["US_LOCALS1", "WELF-DT.us_locals1"], ["US_LOCALS1", "WTBY-DT.us_locals1"]], "aliases": ["WELF-DT.us_locals1", "WTBY-DT.us_locals1", "WTPC-DT.us_locals1"]},
    "WTRF.2.us": {"display": "WTRF-DT2", "sources": [["US_LOCALS1", "WTRF-DT2.us_locals1"]], "aliases": ["WTRF-DT2.us_locals1"]},
    "WTRF.3.us": {"display": "WTRF-DT3", "sources": [["US_LOCALS1", "WTRF-DT3.us_locals1"]], "aliases": ["WTRF-DT3.us_locals1"]},
    "WTRF.us": {"display": "WTRF-DT", "sources": [["US_LOCALS1", "WTRF-DT.us_locals1"]], "aliases": ["WTRF-DT.us_locals1"]},
    "WTSP.us": {"display": "WTSP-DT", "sources": [["US_LOCALS1", "WTSP-DT.us_locals1"]], "aliases": ["WTSP-DT.us_locals1"]},
    "WTTA.us": {"display": "WTTA-DT", "sources": [["US_LOCALS1", "WTTA-DT.us_locals1"]], "aliases": ["WTTA-DT.us_locals1"]},
    "WTTE.us": {"display": "WTTE-DT", "sources": [["US_LOCALS1", "WTTE-DT.us_locals1"]], "aliases": ["WTTE-DT.us_locals1"]},
    "WTTG.us": {"display": "WTTG (FOX) Washington", "sources": [["US_LOCALS1", "WTTG-DT.us_locals1"]], "aliases": ["WTTG-DT.us_locals1"]},
    "WTTV.us": {"display": "WTTV-DT", "sources": [["US_LOCALS1", "WTTV-DT.us_locals1"], ["US_LOCALS1", "WTTK-DT.us_locals1"]], "aliases": ["WTTK-DT.us_locals1", "WTTV-DT.us_locals1"]},
    "WTTW.us": {"display": "WTTW (PBS) Chicago", "sources": [["US_LOCALS1", "WTTW-DT.us_locals1"]], "aliases": ["WTTW-DT.us_locals1"]},
    "WTVA.us": {"display": "WTVA-DT", "sources": [["US_LOCALS1", "WTVA-DT.us_locals1"]], "aliases": ["WTVA-DT.us_locals1"]},
    "WTVC.2.us": {"display": "WTVC-DT2", "sources": [["US_LOCALS1", "WTVC-DT2.us_locals1"]], "aliases": ["WTVC-DT2.us_locals1"]},
    "WTVD.us": {"display": "WTVD-DT", "sources": [["US_LOCALS1", "WTVD-DT.us_locals1"]], "aliases": ["WTVD-DT.us_locals1"]},
    "WTVE.us": {"display": "WTVE-DT", "sources": [["US_LOCALS1", "WTVE-DT.us_locals1"]], "aliases": ["WTVE-DT.us_locals1"]},
    "WTVF.us": {"display": "WTVF-DT", "sources": [["US_LOCALS1", "WTVF-DT.us_locals1"]], "aliases": ["WTVF-DT.us_locals1"]},
    "WTVG.us": {"display": "WTVG-DT", "sources": [["US_LOCALS1", "WTVG-DT.us_locals1"]], "aliases": ["WTVG-DT.us_locals1"]},
    "WTVI.us": {"display": "WTVI-LD", "sources": [["US_LOCALS1", "WTVI-LD.us_locals1"], ["US_LOCALS1", "WTVI-DT.us_locals1"]], "aliases": ["WTVI-DT.us_locals1", "WTVI-LD.us_locals1"]},
    "WTVJ.us": {"display": "WTVJ-DT", "sources": [["US_LOCALS1", "WTVJ-DT.us_locals1"]], "aliases": ["WTVJ-DT.us_locals1"]},
    "WTVK.us": {"display": "WTVK-DT", "sources": [["US_LOCALS1", "WTVK-DT.us_locals1"]], "aliases": ["WTVK-DT.us_locals1"]},
    "WTVM.us": {"display": "WTVM-DT", "sources": [["US_LOCALS1", "WTVM-DT.us_locals1"]], "aliases": ["WTVM-DT.us_locals1"]},
    "WTVO.us": {"display": "WTVO-DT", "sources": [["US_LOCALS1", "WTVO-DT.us_locals1"]], "aliases": ["WTVO-DT.us_locals1"]},
    "WTVP.us": {"display": "WTVP-DT", "sources": [["US_LOCALS1", "WTVP-DT.us_locals1"]], "aliases": ["WTVP-DT.us_locals1"]},
    "WTVQ.us": {"display": "WTVQ-DT", "sources": [["US_LOCALS1", "WTVQ-DT.us_locals1"]], "aliases": ["WTVQ-DT.us_locals1"]},
    "WTVR.us": {"display": "WTVR-DT", "sources": [["US_LOCALS1", "WTVR-DT.us_locals1"]], "aliases": ["WTVR-DT.us_locals1"]},
    "WTVS.us": {"display": "WTVS-DT", "sources": [["US_LOCALS1", "WTVS-DT.us_locals1"]], "aliases": ["WTVS-DT.us_locals1"]},
    "WTVT.us": {"display": "WTVT-DT", "sources": [["US_LOCALS1", "WTVT-DT.us_locals1"]], "aliases": ["WTVT-DT.us_locals1"]},
    "WTVW.us": {"display": "WTVW-DT", "sources": [["US_LOCALS1", "WTVW-DT.us_locals1"]], "aliases": ["WTVW-DT.us_locals1"]},
    "WTVX.us": {"display": "WTVX-DT", "sources": [["US_LOCALS1", "WTVX-DT.us_locals1"]], "aliases": ["WTVX-DT.us_locals1"]},
    "WTVY.us": {"display": "WTVY-DT", "sources": [["US_LOCALS1", "WTVY-DT.us_locals1"]], "aliases": ["WTVY-DT.us_locals1"]},
    "WTVZ.us": {"display": "WTVZ-DT", "sources": [["US_LOCALS1", "WTVZ-DT.us_locals1"]], "aliases": ["WTVZ-DT.us_locals1"]},
    "WTWC.2.us": {"display": "WTWC-DT2", "sources": [["US_LOCALS1", "WTWC-DT2.us_locals1"]], "aliases": ["WTWC-DT2.us_locals1"]},
    "WTWO.us": {"display": "WTWO-DT", "sources": [["US_LOCALS1", "WTWO-DT.us_locals1"]], "aliases": ["WTWO-DT.us_locals1"]},
    "WTWV.us": {"display": "WTWV-DT", "sources": [["US_LOCALS1", "WTWV-DT.us_locals1"]], "aliases": ["WTWV-DT.us_locals1"]},
    "WTXF.us": {"display": "WTXF (FOX) Philadelphia", "sources": [["US_LOCALS1", "WTXF-LD.us_locals1"], ["US_LOCALS1", "WTXF-DT.us_locals1"]], "aliases": ["WTXF-DT.us_locals1", "WTXF-LD.us_locals1"]},
    "WTXI.us": {"display": "WTXI-LD", "sources": [["US_LOCALS1", "WTXI-LD.us_locals1"]], "aliases": ["WTXI-LD.us_locals1"]},
    "WTXL.us": {"display": "WTXL-DT", "sources": [["US_LOCALS1", "WTXL-DT.us_locals1"]], "aliases": ["WTXL-DT.us_locals1"]},
    "WTZT.us": {"display": "WTZT-CD", "sources": [["US_LOCALS1", "WTZT-CD.us_locals1"]], "aliases": ["WTZT-CD.us_locals1"]},
    "WUAB.us": {"display": "WUAB-DT", "sources": [["US_LOCALS1", "WUAB-DT.us_locals1"]], "aliases": ["WUAB-DT.us_locals1"]},
    "WUBL.us": {"display": "WUBL-FM", "sources": [["US_LOCALS1", "WUBL-FM.us_locals1"]], "aliases": ["WUBL-FM.us_locals1"]},
    "WUBX.us": {"display": "WUBX-CD", "sources": [["US_LOCALS1", "WUBX-CD.us_locals1"]], "aliases": ["WUBX-CD.us_locals1"]},
    "WUCB.us": {"display": "WUCB-LD", "sources": [["US_LOCALS1", "WUCB-LD.us_locals1"]], "aliases": ["WUCB-LD.us_locals1"]},
    "WUCF.us": {"display": "WUCF-DT", "sources": [["US_LOCALS1", "WUCF-DT.us_locals1"]], "aliases": ["WUCF-DT.us_locals1"]},
    "WUFT.us": {"display": "WUFT-DT", "sources": [["US_LOCALS1", "WUFT-DT.us_locals1"]], "aliases": ["WUFT-DT.us_locals1"]},
    "WUHF.us": {"display": "WUHF-DT", "sources": [["US_LOCALS1", "WUHF-DT.us_locals1"]], "aliases": ["WUHF-DT.us_locals1"]},
    "WUJX.us": {"display": "WUJX-LD", "sources": [["US_LOCALS1", "WUJX-LD.us_locals1"]], "aliases": ["WUJX-LD.us_locals1"]},
    "WUMN.us": {"display": "WUMN-LD", "sources": [["US_LOCALS1", "WUMN-LD.us_locals1"]], "aliases": ["WUMN-LD.us_locals1"]},
    "WUND.us": {"display": "WUND-DT", "sources": [["US_LOCALS1", "WUND-DT.us_locals1"], ["US_LOCALS1", "W25AY-D.us_locals1"], ["US_LOCALS1", "WUNG-DT.us_locals1"], ["US_LOCALS1", "WUNK-DT.us_locals1"], ["US_LOCALS1", "WUNF-DT.us_locals1"], ["US_LOCALS1", "WUNL-DT.us_locals1"], ["US_LOCALS1", "WUNJ-DT.us_locals1"], ["US_LOCALS1", "W41DL-D.us_locals1"], ["US_LOCALS1", "W31AN-D.us_locals1"], ["US_LOCALS1", "W19HK-D.us_locals1"], ["US_LOCALS1", "WUNC-DT.20.us_locals1"], ["US_LOCALS1", "WUNU-DT.us_locals1"], ["US_LOCALS1", "W19CR-D.us_locals1"]], "aliases": ["W19CR-D.us_locals1", "W19HK-D.us_locals1", "W25AY-D.us_locals1", "W31AN-D.us_locals1", "W41DL-D.us_locals1", "WUNC-DT.20.us_locals1", "WUND-DT.us_locals1", "WUNF-DT.us_locals1", "WUNG-DT.us_locals1", "WUNJ-DT.us_locals1", "WUNK-DT.us_locals1", "WUNL-DT.us_locals1", "WUNU-DT.us_locals1"]},
    "WUNI.us": {"display": "WUNI-DT", "sources": [["US_LOCALS1", "WUNI-DT.us_locals1"], ["US_LOCALS1", "WUVN-DT.us_locals1"], ["US_LOCALS1", "WHTX-LD.us_locals1"]], "aliases": ["WHTX-LD.us_locals1", "WUNI-DT.us_locals1", "WUVN-DT.us_locals1"]},
    "WUPA.us": {"display": "WUPA (CBS) Atlanta", "sources": [["US_LOCALS1", "WUPA-DT.us_locals1"]], "aliases": ["WUPA-DT.us_locals1"]},
    "WUPV.us": {"display": "WUPV-DT", "sources": [["US_LOCALS1", "WUPV-DT.us_locals1"]], "aliases": ["WUPV-DT.us_locals1"]},
    "WUPW.us": {"display": "WUPW-DT", "sources": [["US_LOCALS1", "WUPW-DT.us_locals1"]], "aliases": ["WUPW-DT.us_locals1"]},
    "WURH.us": {"display": "WURH-CD", "sources": [["US_LOCALS1", "WURH-CD.us_locals1"]], "aliases": ["WURH-CD.us_locals1"]},
    "WUSA.us": {"display": "WUSA (CBS) Washington", "sources": [["US_LOCALS1", "WUSA-DT.us_locals1"]], "aliases": ["WUSA-DT.us_locals1"]},
    "WUSI.us": {"display": "WUSI-DT", "sources": [["US_LOCALS1", "WUSI-DT.us_locals1"], ["US_LOCALS1", "WSEC-DT.us_locals1"], ["US_LOCALS1", "WMEC-DT.us_locals1"], ["US_LOCALS1", "WQEC-DT.us_locals1"], ["US_LOCALS1", "WSIU-DT.us_locals1"]], "aliases": ["WMEC-DT.us_locals1", "WQEC-DT.us_locals1", "WSEC-DT.us_locals1", "WSIU-DT.us_locals1", "WUSI-DT.us_locals1"]},
    "WUTF.us": {"display": "WUTF-DT", "sources": [["US_LOCALS1", "WUTF-DT.us_locals1"], ["US_LOCALS1", "WXFT-DT.us_locals1"]], "aliases": ["WUTF-DT.us_locals1", "WXFT-DT.us_locals1"]},
    "WUTR.us": {"display": "WUTR-DT", "sources": [["US_LOCALS1", "WUTR-DT.us_locals1"]], "aliases": ["WUTR-DT.us_locals1"]},
    "WUTV.us": {"display": "WUTV-DT", "sources": [["US_LOCALS1", "WUTV-DT.us_locals1"]], "aliases": ["WUTV-DT.us_locals1"]},
    "WUVC.us": {"display": "WUVC-DT", "sources": [["US_LOCALS1", "WUVC-DT.us_locals1"]], "aliases": ["WUVC-DT.us_locals1"]},
    "WUVG.us": {"display": "WUVG-DT", "sources": [["US_LOCALS1", "WUVG-DT.us_locals1"], ["US_LOCALS1", "WUVG-LD.us_locals1"]], "aliases": ["WUVG-DT.us_locals1", "WUVG-LD.us_locals1"]},
    "WUVP.us": {"display": "WUVP-DT", "sources": [["US_LOCALS1", "WUVP-DT.us_locals1"]], "aliases": ["WUVP-DT.us_locals1"]},
    "WUWB.us": {"display": "WUWB-LD", "sources": [["US_LOCALS1", "WUWB-LD.us_locals1"]], "aliases": ["WUWB-LD.us_locals1"]},
    "WUXP.us": {"display": "WUXP-DT", "sources": [["US_LOCALS1", "WUXP-DT.us_locals1"]], "aliases": ["WUXP-DT.us_locals1"]},
    "WVAW.us": {"display": "WVAW-LD", "sources": [["US_LOCALS1", "WVAW-LD.us_locals1"]], "aliases": ["WVAW-LD.us_locals1"]},
    "WVCY.us": {"display": "WVCY-DT", "sources": [["US_LOCALS1", "WVCY-DT.us_locals1"], ["US_LOCALS1", "W26EE-D.us_locals1"]], "aliases": ["W26EE-D.us_locals1", "WVCY-DT.us_locals1"]},
    "WVEA.us": {"display": "WVEA-DT", "sources": [["US_LOCALS1", "WVEA-DT.us_locals1"]], "aliases": ["WVEA-DT.us_locals1"]},
    "WVEC.us": {"display": "WVEC-DT", "sources": [["US_LOCALS1", "WVEC-DT.us_locals1"]], "aliases": ["WVEC-DT.us_locals1"]},
    "WVEN.us": {"display": "WVEN-DT", "sources": [["US_LOCALS1", "WVEN-DT.us_locals1"]], "aliases": ["WVEN-DT.us_locals1"]},
    "WVFX.us": {"display": "WVFX-DT", "sources": [["US_LOCALS1", "WVFX-DT.us_locals1"]], "aliases": ["WVFX-DT.us_locals1"]},
    "WVGN.us": {"display": "WVGN-LD", "sources": [["US_LOCALS1", "WVGN-LD.us_locals1"]], "aliases": ["WVGN-LD.us_locals1"]},
    "WVIA.us": {"display": "WVIA-DT", "sources": [["US_LOCALS1", "WVIA-DT.us_locals1"], ["US_LOCALS1", "W20CP-D.us_locals1"]], "aliases": ["W20CP-D.us_locals1", "WVIA-DT.us_locals1"]},
    "WVII.us": {"display": "WVII-DT", "sources": [["US_LOCALS1", "WVII-DT.us_locals1"]], "aliases": ["WVII-DT.us_locals1"]},
    "WVIR.us": {"display": "WVIR-DT", "sources": [["US_LOCALS1", "WVIR-DT.us_locals1"], ["US_LOCALS1", "WVIR-CD.us_locals1"]], "aliases": ["WVIR-CD.us_locals1", "WVIR-DT.us_locals1"]},
    "WVIT.us": {"display": "WVIT-DT", "sources": [["US_LOCALS1", "WVIT-DT.us_locals1"]], "aliases": ["WVIT-DT.us_locals1"]},
    "WVIZ.us": {"display": "WVIZ-DT", "sources": [["US_LOCALS1", "WVIZ-DT.us_locals1"]], "aliases": ["WVIZ-DT.us_locals1"]},
    "WVLA.us": {"display": "WVLA-DT", "sources": [["US_LOCALS1", "WVLA-DT.us_locals1"]], "aliases": ["WVLA-DT.us_locals1"]},
    "WVLR.us": {"display": "WVLR-DT", "sources": [["US_LOCALS1", "WVLR-DT.us_locals1"]], "aliases": ["WVLR-DT.us_locals1"]},
    "WVLT.us": {"display": "WVLT-DT", "sources": [["US_LOCALS1", "WVLT-DT.us_locals1"]], "aliases": ["WVLT-DT.us_locals1"]},
    "WVNC.us": {"display": "WVNC-LD", "sources": [["US_LOCALS1", "WVNC-LD.us_locals1"]], "aliases": ["WVNC-LD.us_locals1"]},
    "WVNS.us": {"display": "WVNS-DT", "sources": [["US_LOCALS1", "WVNS-DT.us_locals1"]], "aliases": ["WVNS-DT.us_locals1"]},
    "WVNY.us": {"display": "WVNY-DT", "sources": [["US_LOCALS1", "WVNY-DT.us_locals1"]], "aliases": ["WVNY-DT.us_locals1"]},
    "WVOZ.us": {"display": "WVOZ-DT", "sources": [["US_LOCALS1", "WVOZ-DT.us_locals1"]], "aliases": ["WVOZ-DT.us_locals1"]},
    "WVQS.us": {"display": "WVQS-LD", "sources": [["US_LOCALS1", "WVQS-LD.us_locals1"]], "aliases": ["WVQS-LD.us_locals1"]},
    "WVTM.4.us": {"display": "WVTM-DT4", "sources": [["US_LOCALS1", "WVTM-DT4.us_locals1"]], "aliases": ["WVTM-DT4.us_locals1"]},
    "WVTM.us": {"display": "WVTM-DT", "sources": [["US_LOCALS1", "WVTM-DT.us_locals1"]], "aliases": ["WVTM-DT.us_locals1"]},
    "WVTV.2.us": {"display": "WVTV-DT2", "sources": [["US_LOCALS1", "WVTV-DT2.us_locals1"]], "aliases": ["WVTV-DT2.us_locals1"]},
    "WVTV.us": {"display": "WVTV-DT", "sources": [["US_LOCALS1", "WVTV-DT.us_locals1"]], "aliases": ["WVTV-DT.us_locals1"]},
    "WVUA.us": {"display": "WVUA-DT", "sources": [["US_LOCALS1", "WVUA-DT.us_locals1"], ["US_LOCALS1", "WVUA-CD.us_locals1"], ["US_LOCALS1", "WDVZ-CD.us_locals1"]], "aliases": ["WDVZ-CD.us_locals1", "WVUA-CD.us_locals1", "WVUA-DT.us_locals1"]},
    "WVUE.us": {"display": "WVUE-DT", "sources": [["US_LOCALS1", "WVUE-DT.us_locals1"]], "aliases": ["WVUE-DT.us_locals1"]},
    "WVUT.us": {"display": "WVUT-DT", "sources": [["US_LOCALS1", "WVUT-DT.us_locals1"]], "aliases": ["WVUT-DT.us_locals1"]},
    "WVUX.us": {"display": "WVUX-LD", "sources": [["US_LOCALS1", "WVUX-LD.us_locals1"]], "aliases": ["WVUX-LD.us_locals1"]},
    "WVVA.us": {"display": "WVVA-DT", "sources": [["US_LOCALS1", "WVVA-DT.us_locals1"]], "aliases": ["WVVA-DT.us_locals1"]},
    "WVVH.us": {"display": "WVVH-CD", "sources": [["US_LOCALS1", "WVVH-CD.us_locals1"]], "aliases": ["WVVH-CD.us_locals1"]},
    "WWAX.us": {"display": "WWAX-LD", "sources": [["US_LOCALS1", "WWAX-LD.us_locals1"]], "aliases": ["WWAX-LD.us_locals1"]},
    "WWAY.2.us": {"display": "WWAY-DT2", "sources": [["US_LOCALS1", "WWAY-DT2.us_locals1"]], "aliases": ["WWAY-DT2.us_locals1"]},
    "WWAY.3.us": {"display": "WWAY-DT3", "sources": [["US_LOCALS1", "WWAY-DT3.us_locals1"]], "aliases": ["WWAY-DT3.us_locals1"]},
    "WWAY.us": {"display": "WWAY-DT", "sources": [["US_LOCALS1", "WWAY-DT.us_locals1"]], "aliases": ["WWAY-DT.us_locals1"]},
    "WWBT.us": {"display": "WWBT-DT", "sources": [["US_LOCALS1", "WWBT-DT.us_locals1"]], "aliases": ["WWBT-DT.us_locals1"]},
    "WWCP.us": {"display": "WWCP-DT", "sources": [["US_LOCALS1", "WWCP-DT.us_locals1"]], "aliases": ["WWCP-DT.us_locals1"]},
    "WWCW.us": {"display": "WWCW-DT", "sources": [["US_LOCALS1", "WWCW-DT.us_locals1"]], "aliases": ["WWCW-DT.us_locals1"]},
    "WWDG.us": {"display": "WWDG-CD", "sources": [["US_LOCALS1", "WWDG-CD.us_locals1"], ["US_LOCALS1", "WTVU-CD.us_locals1"]], "aliases": ["WTVU-CD.us_locals1", "WWDG-CD.us_locals1"]},
    "WWDP.us": {"display": "WWDP-DT", "sources": [["US_LOCALS1", "WWDP-DT.us_locals1"]], "aliases": ["WWDP-DT.us_locals1"]},
    "WWDT.us": {"display": "WWDT-CD", "sources": [["US_LOCALS1", "WWDT-CD.us_locals1"]], "aliases": ["WWDT-CD.us_locals1"]},
    "WWE.Network.us": {"display": "WWE Network", "sources": [["PEACOCK1", "[PK6].WWE.Network.PEACOCK"]], "aliases": ["WWE.Network.us2", "[PK6].WWE.Network.PEACOCK"]},
    "WWEO.us": {"display": "WWEO-LD", "sources": [["US_LOCALS1", "WWEO-LD.us_locals1"]], "aliases": ["WWEO-LD.us_locals1"]},
    "WWHO.us": {"display": "WWHO-DT", "sources": [["US_LOCALS1", "WWHO-DT.us_locals1"]], "aliases": ["WWHO-DT.us_locals1"]},
    "WWJ.us": {"display": "WWJ-DT", "sources": [["US_LOCALS1", "WWJ-DT.us_locals1"]], "aliases": ["WWJ-DT.us_locals1"]},
    "WWL.us": {"display": "WWL-DT", "sources": [["US_LOCALS1", "WWL-DT.us_locals1"]], "aliases": ["WWL-DT.us_locals1"]},
    "WWLP.2.us": {"display": "WWLP-DT2", "sources": [["US_LOCALS1", "WWLP-DT2.us_locals1"]], "aliases": ["WWLP-DT2.us_locals1"]},
    "WWMT.us": {"display": "WWMT-DT", "sources": [["US_LOCALS1", "WWMT-DT.us_locals1"]], "aliases": ["WWMT-DT.us_locals1"]},
    "WWNY.us": {"display": "WWNY-DT", "sources": [["US_LOCALS1", "WWNY-DT.us_locals1"]], "aliases": ["WWNY-DT.us_locals1"]},
    "WWOR.us": {"display": "WWOR-DT", "sources": [["US_LOCALS1", "WWOR-DT.us_locals1"]], "aliases": ["WWOR-DT.us_locals1"]},
    "WWPI.us": {"display": "WWPI-LD", "sources": [["US_LOCALS1", "WWPI-LD.us_locals1"]], "aliases": ["WWPI-LD.us_locals1"]},
    "WWSB.us": {"display": "WWSB-DT", "sources": [["US_LOCALS1", "WWSB-DT.us_locals1"]], "aliases": ["WWSB-DT.us_locals1"]},
    "WWSI.us": {"display": "WWSI-DT", "sources": [["US_LOCALS1", "WWSI-DT.us_locals1"]], "aliases": ["WWSI-DT.us_locals1"]},
    "WWTI.us": {"display": "WWTI-DT", "sources": [["US_LOCALS1", "WWTI-DT.us_locals1"]], "aliases": ["WWTI-DT.us_locals1"]},
    "WWTV.2.us": {"display": "WWTV-DT2", "sources": [["US_LOCALS1", "WWTV-DT2.us_locals1"], ["US_LOCALS1", "WFQX-DT.us_locals1"], ["US_LOCALS1", "WFUP-DT.us_locals1"]], "aliases": ["WFQX-DT.us_locals1", "WFUP-DT.us_locals1", "WWTV-DT2.us_locals1"]},
    "WWTV.us": {"display": "WWTV-LD", "sources": [["US_LOCALS1", "WWTV-LD.us_locals1"], ["US_LOCALS1", "WWTV-DT.us_locals1"], ["US_LOCALS1", "WWUP-DT.us_locals1"]], "aliases": ["WWTV-DT.us_locals1", "WWTV-LD.us_locals1", "WWUP-DT.us_locals1"]},
    "WWTW.us": {"display": "WWTW-DT", "sources": [["US_LOCALS1", "WWTW-DT.us_locals1"]], "aliases": ["WWTW-DT.us_locals1"]},
    "WWVA.us": {"display": "WWVA-FM", "sources": [["US_LOCALS1", "WWVA-FM.us_locals1"]], "aliases": ["WWVA-FM.us_locals1"]},
    "WWXY.us": {"display": "WWXY-LD", "sources": [["US_LOCALS1", "WWXY-LD.us_locals1"]], "aliases": ["WWXY-LD.us_locals1"]},
    "WXCW.us": {"display": "WXCW-DT", "sources": [["US_LOCALS1", "WXCW-DT.us_locals1"]], "aliases": ["WXCW-DT.us_locals1"]},
    "WXEL.us": {"display": "WXEL-DT", "sources": [["US_LOCALS1", "WXEL-DT.us_locals1"]], "aliases": ["WXEL-DT.us_locals1"]},
    "WXFL.us": {"display": "WXFL-LD", "sources": [["US_LOCALS1", "WXFL-LD.us_locals1"]], "aliases": ["WXFL-LD.us_locals1"]},
    "WXIA.us": {"display": "WXIA (NBC) Atlanta", "sources": [["US_LOCALS1", "WXIA-DT.us_locals1"]], "aliases": ["WXIA-DT.us_locals1"]},
    "WXII.us": {"display": "WXII-DT", "sources": [["US_LOCALS1", "WXII-DT.us_locals1"]], "aliases": ["WXII-DT.us_locals1"]},
    "WXIN.us": {"display": "WXIN-DT", "sources": [["US_LOCALS1", "WXIN-DT.us_locals1"]], "aliases": ["WXIN-DT.us_locals1"]},
    "WXIX.us": {"display": "WXIX-DT", "sources": [["US_LOCALS1", "WXIX-DT.us_locals1"]], "aliases": ["WXIX-DT.us_locals1"]},
    "WXLV.us": {"display": "WXLV-DT", "sources": [["US_LOCALS1", "WXLV-DT.us_locals1"]], "aliases": ["WXLV-DT.us_locals1"]},
    "WXMI.us": {"display": "WXMI-DT", "sources": [["US_LOCALS1", "WXMI-DT.us_locals1"], ["US_LOCALS1", "W17DF-D.us_locals1"], ["US_LOCALS1", "W42CB-D.us_locals1"], ["US_LOCALS1", "WXMI-LD.us_locals1"]], "aliases": ["W17DF-D.us_locals1", "W42CB-D.us_locals1", "WXMI-DT.us_locals1", "WXMI-LD.us_locals1"]},
    "WXOW.us": {"display": "WXOW-DT", "sources": [["US_LOCALS1", "WXOW-DT.us_locals1"]], "aliases": ["WXOW-DT.us_locals1"]},
    "WXPX.us": {"display": "WXPX-DT", "sources": [["US_LOCALS1", "WXPX-DT.us_locals1"]], "aliases": ["WXPX-DT.us_locals1"]},
    "WXTV.us": {"display": "WXTV (Univision) New York", "sources": [["US_LOCALS1", "WXTV-DT.us_locals1"]], "aliases": ["WXTV-DT.us_locals1"]},
    "WXTX.us": {"display": "WXTX-DT", "sources": [["US_LOCALS1", "WXTX-DT.us_locals1"]], "aliases": ["WXTX-DT.us_locals1"]},
    "WXVO.us": {"display": "WXVO-LD", "sources": [["US_LOCALS1", "WXVO-LD.us_locals1"]], "aliases": ["WXVO-LD.us_locals1"]},
    "WXVT.us": {"display": "WXVT-LD", "sources": [["US_LOCALS1", "WXVT-LD.us_locals1"]], "aliases": ["WXVT-LD.us_locals1"]},
    "WXXA.us": {"display": "WXXA-DT", "sources": [["US_LOCALS1", "WXXA-DT.us_locals1"]], "aliases": ["WXXA-DT.us_locals1"]},
    "WXXI.us": {"display": "WXXI-DT", "sources": [["US_LOCALS1", "WXXI-DT.us_locals1"]], "aliases": ["WXXI-DT.us_locals1"]},
    "WXXV.2.us": {"display": "WXXV-DT2", "sources": [["US_LOCALS1", "WXXV-DT2.us_locals1"]], "aliases": ["WXXV-DT2.us_locals1"]},
    "WXXV.us": {"display": "WXXV-DT", "sources": [["US_LOCALS1", "WXXV-DT.us_locals1"]], "aliases": ["WXXV-DT.us_locals1"]},
    "WXYZ.us": {"display": "WXYZ-DT", "sources": [["US_LOCALS1", "WXYZ-DT.us_locals1"]], "aliases": ["WXYZ-DT.us_locals1"]},
    "WYAM.us": {"display": "WYAM-LD", "sources": [["US_LOCALS1", "WYAM-LD.us_locals1"]], "aliases": ["WYAM-LD.us_locals1"]},
    "WYBE.us": {"display": "WYBE-CD", "sources": [["US_LOCALS1", "WYBE-CD.us_locals1"]], "aliases": ["WYBE-CD.us_locals1"]},
    "WYBU.us": {"display": "WYBU-CD", "sources": [["US_LOCALS1", "WYBU-CD.us_locals1"]], "aliases": ["WYBU-CD.us_locals1"]},
    "WYCU.us": {"display": "WYCU-LD", "sources": [["US_LOCALS1", "WYCU-LD.us_locals1"], ["US_LOCALS1", "WYCI-DT.us_locals1"]], "aliases": ["WYCI-DT.us_locals1", "WYCU-LD.us_locals1"]},
    "WYCW.us": {"display": "WYCW-DT", "sources": [["US_LOCALS1", "WYCW-DT.us_locals1"]], "aliases": ["WYCW-DT.us_locals1"]},
    "WYDC.us": {"display": "WYDC-DT", "sources": [["US_LOCALS1", "WYDC-DT.us_locals1"]], "aliases": ["WYDC-DT.us_locals1"]},
    "WYES.us": {"display": "WYES-DT", "sources": [["US_LOCALS1", "WYES-DT.us_locals1"]], "aliases": ["WYES-DT.us_locals1"]},
    "WYFF.3.us": {"display": "WYFF-DT3", "sources": [["US_LOCALS1", "WYFF-DT3.us_locals1"]], "aliases": ["WYFF-DT3.us_locals1"]},
    "WYFF.us": {"display": "WYFF-DT", "sources": [["US_LOCALS1", "WYFF-DT.us_locals1"], ["US_LOCALS1", "W11AH-D.us_locals1"], ["US_LOCALS1", "W11AU-D.us_locals1"]], "aliases": ["W11AH-D.us_locals1", "W11AU-D.us_locals1", "WYFF-DT.us_locals1"]},
    "WYFX.us": {"display": "WYFX-LD", "sources": [["US_LOCALS1", "WYFX-LD.us_locals1"]], "aliases": ["WYFX-LD.us_locals1"]},
    "WYGN.us": {"display": "WYGN-LD", "sources": [["US_LOCALS1", "WYGN-LD.us_locals1"]], "aliases": ["WYGN-LD.us_locals1"]},
    "WYIN.us": {"display": "WYIN-DT", "sources": [["US_LOCALS1", "WYIN-DT.us_locals1"]], "aliases": ["WYIN-DT.us_locals1"]},
    "WYME.us": {"display": "WYME-CD", "sources": [["US_LOCALS1", "WYME-CD.us_locals1"], ["US_LOCALS1", "WWOO-LD.us_locals1"], ["US_LOCALS1", "K14MUD-2.us_locals1"], ["US_LOCALS1", "WVVC-LD.us_locals1"], ["US_LOCALS1", "KMJD-LD.us_locals1"], ["US_LOCALS1", "WTSN-CD.us_locals1"], ["US_LOCALS1", "WTMQ-LD.us_locals1"]], "aliases": ["K14MUD-2.us_locals1", "KMJD-LD.us_locals1", "WTMQ-LD.us_locals1", "WTSN-CD.us_locals1", "WVVC-LD.us_locals1", "WWOO-LD.us_locals1", "WYME-CD.us_locals1"]},
    "WYMT.us": {"display": "WYMT-DT", "sources": [["US_LOCALS1", "WYMT-DT.us_locals1"]], "aliases": ["WYMT-DT.us_locals1"]},
    "WYOU.us": {"display": "WYOU-DT", "sources": [["US_LOCALS1", "WYOU-DT.us_locals1"]], "aliases": ["WYOU-DT.us_locals1"]},
    "WYOW.us": {"display": "WYOW-DT", "sources": [["US_LOCALS1", "WYOW-DT.us_locals1"]], "aliases": ["WYOW-DT.us_locals1"]},
    "WYTU.us": {"display": "WYTU-LD", "sources": [["US_LOCALS1", "WYTU-LD.us_locals1"]], "aliases": ["WYTU-LD.us_locals1"]},
    "WYTV.us": {"display": "WYTV-DT", "sources": [["US_LOCALS1", "WYTV-DT.us_locals1"]], "aliases": ["WYTV-DT.us_locals1"]},
    "WYXN.us": {"display": "WYXN-LD", "sources": [["US_LOCALS1", "WYXN-LD.us_locals1"]], "aliases": ["WYXN-LD.us_locals1"]},
    "WYZZ.us": {"display": "WYZZ-DT", "sources": [["US_LOCALS1", "WYZZ-DT.us_locals1"]], "aliases": ["WYZZ-DT.us_locals1"]},
    "WZAW.us": {"display": "WZAW-LD", "sources": [["US_LOCALS1", "WZAW-LD.us_locals1"]], "aliases": ["WZAW-LD.us_locals1"]},
    "WZBJ.us": {"display": "WZBJ-CD", "sources": [["US_LOCALS1", "WZBJ-CD.us_locals1"], ["US_LOCALS1", "WZBJ-DT.us_locals1"]], "aliases": ["WZBJ-CD.us_locals1", "WZBJ-DT.us_locals1"]},
    "WZCD.us": {"display": "WZCD-LD", "sources": [["US_LOCALS1", "WZCD-LD.us_locals1"], ["US_LOCALS1", "WDEM-CD.us_locals1"]], "aliases": ["WDEM-CD.us_locals1", "WZCD-LD.us_locals1"]},
    "WZDC.us": {"display": "WZDC-CD", "sources": [["US_LOCALS1", "WZDC-CD.us_locals1"]], "aliases": ["WZDC-CD.us_locals1"]},
    "WZDX.us": {"display": "WZDX-DT", "sources": [["US_LOCALS1", "WZDX-DT.us_locals1"]], "aliases": ["WZDX-DT.us_locals1"]},
    "WZMQ.us": {"display": "WZMQ-DT", "sources": [["US_LOCALS1", "WZMQ-DT.us_locals1"]], "aliases": ["WZMQ-DT.us_locals1"]},
    "WZPJ.us": {"display": "WZPJ-LD", "sources": [["US_LOCALS1", "WZPJ-LD.us_locals1"]], "aliases": ["WZPJ-LD.us_locals1"]},
    "WZTD.us": {"display": "WZTD-LD", "sources": [["US_LOCALS1", "WZTD-LD.us_locals1"]], "aliases": ["WZTD-LD.us_locals1"]},
    "WZTV.2.us": {"display": "WZTV-DT2", "sources": [["US_LOCALS1", "WZTV-DT2.us_locals1"]], "aliases": ["WZTV-DT2.us_locals1"]},
    "WZTV.us": {"display": "WZTV-DT", "sources": [["US_LOCALS1", "WZTV-DT.us_locals1"]], "aliases": ["WZTV-DT.us_locals1"]},
    "WZVN.us": {"display": "WZVN-DT", "sources": [["US_LOCALS1", "WZVN-DT.us_locals1"]], "aliases": ["WZVN-DT.us_locals1"]},
    "WZZM.us": {"display": "WZZM-DT", "sources": [["US_LOCALS1", "WZZM-DT.us_locals1"]], "aliases": ["WZZM-DT.us_locals1"]},
    "Weather.Channel.us": {"display": "The Weather Channel", "sources": [["US2", "The.Weather.Channel.HD.us2"]], "aliases": ["The.Weather.Channel.HD.us2"]},
    "WeatherNation.us": {"display": "WeatherNation", "sources": [["US2", "Weather.Nation.TV.HD.us2"], ["US_LOCALS1", "WGDV-LD.us_locals1"]], "aliases": ["WGDV-LD.us_locals1", "Weather.Nation.TV.HD.us2"]},
    "Westerns.Plus.us": {"display": "Westerns Plus", "sources": [["US2", "Westerns.Plus.us2"]], "aliases": ["Westerns.Plus.us2"]},
    "Willow.2.Xtra.us": {"display": "Willow 2 Xtra", "sources": [["US2", "Willow.2.Xtra.us2"]], "aliases": ["Willow.2.Xtra.us2"]},
    "Willow.Cricket.us": {"display": "Willow Cricket", "sources": [["US2", "Willow.Cricket.HD.us2"]], "aliases": ["Willow.Cricket.HD.us2"]},
    "World.Fishing.Network.us": {"display": "World Fishing Network", "sources": [["US2", "World.Fishing.Network.HD.(US).us2"]], "aliases": ["World.Fishing.Network.HD.(US).us2"]},
    "World.Harvest.Television.us": {"display": "World Harvest Television", "sources": [["US2", "World.Harvest.Television.us2"]], "aliases": ["World.Harvest.Television.us2"]},
    "XEFE.mx": {"display": "XEFE-TDT", "sources": [["US_LOCALS1", "XEFE-TDT.us_locals1"]], "aliases": ["XEFE-TDT.us_locals1"]},
    "XEJ.mx": {"display": "XEJ-TDT", "sources": [["US_LOCALS1", "XEJ-TDT.us_locals1"]], "aliases": ["XEJ-TDT.us_locals1"]},
    "XEPM.mx": {"display": "XEPM-TDT", "sources": [["US_LOCALS1", "XEPM-TDT.us_locals1"], ["US_LOCALS1", "XHTAM-TDT.us_locals1"]], "aliases": ["XEPM-TDT.us_locals1", "XHTAM-TDT.us_locals1"]},
    "XERV.mx": {"display": "XERV-TDT", "sources": [["US_LOCALS1", "XERV-TDT.us_locals1"]], "aliases": ["XERV-TDT.us_locals1"]},
    "XET.mx": {"display": "XET-TDT", "sources": [["US_LOCALS1", "XET-TDT.us_locals1"], ["US_LOCALS1", "XHMEX-TDT.us_locals1"], ["US_LOCALS1", "XHNON-TDT.us_locals1"]], "aliases": ["XET-TDT.us_locals1", "XHMEX-TDT.us_locals1", "XHNON-TDT.us_locals1"]},
    "XEWT.mx": {"display": "XEWT-TDT", "sources": [["US_LOCALS1", "XEWT-TDT.us_locals1"]], "aliases": ["XEWT-TDT.us_locals1"]},
    "XHAB.mx": {"display": "XHAB-TDT", "sources": [["US_LOCALS1", "XHAB-TDT.us_locals1"]], "aliases": ["XHAB-TDT.us_locals1"]},
    "XHAS.mx": {"display": "XHAS-TDT", "sources": [["US_LOCALS1", "XHAS-TDT.us_locals1"]], "aliases": ["XHAS-TDT.us_locals1"]},
    "XHBC.mx": {"display": "XHBC-TDT", "sources": [["US_LOCALS1", "XHBC-TDT.us_locals1"]], "aliases": ["XHBC-TDT.us_locals1"]},
    "XHBJ.mx": {"display": "XHBJ-TDT", "sources": [["US_LOCALS1", "XHBJ-TDT.us_locals1"]], "aliases": ["XHBJ-TDT.us_locals1"]},
    "XHBM.mx": {"display": "XHBM-TDT", "sources": [["US_LOCALS1", "XHBM-TDT.us_locals1"], ["US_LOCALS1", "XHUAA-TDT.us_locals1"]], "aliases": ["XHBM-TDT.us_locals1", "XHUAA-TDT.us_locals1"]},
    "XHBR.mx": {"display": "XHBR-TDT", "sources": [["US_LOCALS1", "XHBR-TDT.us_locals1"]], "aliases": ["XHBR-TDT.us_locals1"]},
    "XHCNL.mx": {"display": "XHCNL-TDT", "sources": [["US_LOCALS1", "XHCNL-TDT.us_locals1"]], "aliases": ["XHCNL-TDT.us_locals1"]},
    "XHCTME.mx": {"display": "XHCTME-TDT", "sources": [["US_LOCALS1", "XHCTME-TDT.us_locals1"], ["US_LOCALS1", "XHCTTI-TDT.us_locals1"]], "aliases": ["XHCTME-TDT.us_locals1", "XHCTTI-TDT.us_locals1"]},
    "XHCTRM.mx": {"display": "XHCTRM-TDT", "sources": [["US_LOCALS1", "XHCTRM-TDT.us_locals1"], ["US_LOCALS1", "XHCTCJ-TDT.us_locals1"], ["US_LOCALS1", "XHCTNL-TDT.us_locals1"]], "aliases": ["XHCTCJ-TDT.us_locals1", "XHCTNL-TDT.us_locals1", "XHCTRM-TDT.us_locals1"]},
    "XHDTV.mx": {"display": "XHDTV-TDT", "sources": [["US_LOCALS1", "XHDTV-TDT.us_locals1"]], "aliases": ["XHDTV-TDT.us_locals1"]},
    "XHIJ.mx": {"display": "XHIJ-TDT", "sources": [["US_LOCALS1", "XHIJ-TDT.us_locals1"]], "aliases": ["XHIJ-TDT.us_locals1"]},
    "XHILA.mx": {"display": "XHILA-TDT", "sources": [["US_LOCALS1", "XHILA-TDT.us_locals1"]], "aliases": ["XHILA-TDT.us_locals1"]},
    "XHJCI.mx": {"display": "XHJCI-TDT", "sources": [["US_LOCALS1", "XHJCI-TDT.us_locals1"]], "aliases": ["XHJCI-TDT.us_locals1"]},
    "XHJK.mx": {"display": "XHJK-TDT", "sources": [["US_LOCALS1", "XHJK-TDT.us_locals1"]], "aliases": ["XHJK-TDT.us_locals1"]},
    "XHJUB.mx": {"display": "XHJUB-TDT", "sources": [["US_LOCALS1", "XHJUB-TDT.us_locals1"], ["US_LOCALS1", "XETV-TDT.us_locals1"]], "aliases": ["XETV-TDT.us_locals1", "XHJUB-TDT.us_locals1"]},
    "XHLAR.mx": {"display": "XHLAR-TDT", "sources": [["US_LOCALS1", "XHLAR-TDT.us_locals1"]], "aliases": ["XHLAR-TDT.us_locals1"]},
    "XHMEE.mx": {"display": "XHMEE-TDT", "sources": [["US_LOCALS1", "XHMEE-TDT.us_locals1"]], "aliases": ["XHMEE-TDT.us_locals1"]},
    "XHNAT.mx": {"display": "XHNAT-TDT", "sources": [["US_LOCALS1", "XHNAT-TDT.us_locals1"]], "aliases": ["XHNAT-TDT.us_locals1"]},
    "XHNSS.mx": {"display": "XHNSS-TDT", "sources": [["US_LOCALS1", "XHNSS-TDT.us_locals1"]], "aliases": ["XHNSS-TDT.us_locals1"]},
    "XHOR.mx": {"display": "XHOR-TDT", "sources": [["US_LOCALS1", "XHOR-TDT.us_locals1"], ["US_LOCALS1", "XHCJH-TDT.us_locals1"], ["US_LOCALS1", "XHNOA-TDT.us_locals1"], ["US_LOCALS1", "XHLAT-TDT.us_locals1"], ["US_LOCALS1", "XHTIT-TDT.us_locals1"], ["US_LOCALS1", "XHEXT-TDT.us_locals1"]], "aliases": ["XHCJH-TDT.us_locals1", "XHEXT-TDT.us_locals1", "XHLAT-TDT.us_locals1", "XHNOA-TDT.us_locals1", "XHOR-TDT.us_locals1", "XHTIT-TDT.us_locals1"]},
    "XHREY.mx": {"display": "XHREY-TDT", "sources": [["US_LOCALS1", "XHREY-TDT.us_locals1"], ["US_LOCALS1", "XHCJE-TDT.us_locals1"], ["US_LOCALS1", "XHFA-TDT.us_locals1"], ["US_LOCALS1", "XHAQ-TDT.us_locals1"], ["US_LOCALS1", "XHHE-TDT.us_locals1"], ["US_LOCALS1", "XHLNA-TDT.us_locals1"], ["US_LOCALS1", "XHMTA-TDT.us_locals1"], ["US_LOCALS1", "XHPNG-TDT.us_locals1"]], "aliases": ["XHAQ-TDT.us_locals1", "XHCJE-TDT.us_locals1", "XHFA-TDT.us_locals1", "XHHE-TDT.us_locals1", "XHLNA-TDT.us_locals1", "XHMTA-TDT.us_locals1", "XHPNG-TDT.us_locals1", "XHREY-TDT.us_locals1"]},
    "XHTJB.mx": {"display": "XHTJB-TDT", "sources": [["US_LOCALS1", "XHTJB-TDT.us_locals1"]], "aliases": ["XHTJB-TDT.us_locals1"]},
    "XHVTV.mx": {"display": "XHVTV-TDT", "sources": [["US_LOCALS1", "XHVTV-TDT.us_locals1"]], "aliases": ["XHVTV-TDT.us_locals1"]},
    "Xplore.us": {"display": "Xplore", "sources": [["US2", "Xplore.us2"]], "aliases": ["Xplore.us2"]},
    "Xumo.Free.Westerns.us": {"display": "Xumo Free Westerns", "sources": [["US2", "Xumo.Free.Westerns.us2"]], "aliases": ["Xumo.Free.Westerns.us2"]},
    "YES.Network.Overflow.us": {"display": "YES Network Overflow", "sources": [["US2", "Yes.Network.Overflow.us2"]], "aliases": ["Yes.Network.Overflow.us2"]},
    "YES.Network.us": {"display": "YES Network", "sources": [["US2", "Yes.Network.us2"]], "aliases": ["Yes.Network.us2"]},
    "YTA.Youtoo.America.us": {"display": "YTA Youtoo America", "sources": [["US2", "YTA.Youtoo.America.us2"], ["US_LOCALS1", "KUTA-LD.us_locals1"], ["US_LOCALS1", "K17MW-D.us_locals1"], ["US_LOCALS1", "KKEI-CD.us_locals1"], ["US_LOCALS1", "K25GA-D.us_locals1"], ["US_LOCALS1", "W45CL-D.us_locals1"], ["US_LOCALS1", "WAUR-LD.us_locals1"], ["US_LOCALS1", "WSPY-LD.us_locals1"], ["US_LOCALS1", "KABH-CD.us_locals1"], ["US_LOCALS1", "KPDR-LD.us_locals1"]], "aliases": ["K17MW-D.us_locals1", "K25GA-D.us_locals1", "KABH-CD.us_locals1", "KKEI-CD.us_locals1", "KPDR-LD.us_locals1", "KUTA-LD.us_locals1", "W45CL-D.us_locals1", "WAUR-LD.us_locals1", "WSPY-LD.us_locals1", "YTA.Youtoo.America.us2"]},
    "YTN.Radio.Korea.us": {"display": "YTN Radio Korea", "sources": [["US2", "YTN.Radio.Korea.us2"]], "aliases": ["YTN.Radio.Korea.us2"]},
    "Yes.us": {"display": "YesTV", "sources": [["US_LOCALS1", "YesTV.HD.us_locals1"]], "aliases": ["YesTV.HD.us_locals1"]},
    "Zee.TV.us": {"display": "Zee TV", "sources": [["US2", "Zee.TV.us2"]], "aliases": ["Zee.TV.us2"]},
    "Zona.Futbol.us": {"display": "Zona Futbol", "sources": [["US2", "Zona.Futbol.us2"]], "aliases": ["Zona.Futbol.us2"]},
    "ZooMoo.us": {"display": "ZooMoo", "sources": [["US2", "ZooMoo.us2"]], "aliases": ["ZooMoo.us2"]},
    "and.TV.us": {"display": "and TV", "sources": [["US2", "and.TV.us2"]], "aliases": ["and.TV.us2"]},
    "beIN.Sports.USA.us": {"display": "beIN Sports USA", "sources": [["US2", "beIN.Sports.USA.HD.us2"]], "aliases": ["beIN.Sports.USA.HD.us2"]},
    "beIN.Sports.en.Espanol.us": {"display": "beIN Sports en Español", "sources": [["US2", "beIN.Sports.En.Español.HD.us2"], ["US_LOCALS1", "WDOX-LD.us_locals1"], ["US_LOCALS1", "K07AAD-D.us_locals1"]], "aliases": ["K07AAD-D.us_locals1", "WDOX-LD.us_locals1", "beIN.Sports.En.Español.HD.us2"]},
    "i-CABLE.News.us": {"display": "i-CABLE News", "sources": [["US2", "i-CABLE.News.us2"]], "aliases": ["i-CABLE.News.us2"]},
    "i24NEWS.us": {"display": "i24 News English", "sources": [["US2", "i24.News.English.us2"]], "aliases": ["i24.News.English.us2"]},
    "iCable.Finance.Info.News.Channel.us": {"display": "iCable Finance Info News Channel", "sources": [["US2", "iCable.Finance.Info.News.Channel.us2"]], "aliases": ["iCable.Finance.Info.News.Channel.us2"]},
    "mtvU.us": {"display": "mtvU", "sources": [["US2", "mtv-U.us2"]], "aliases": ["mtv-U.us2"]},
    "tlnovelas.us": {"display": "Univision TL Novelas", "sources": [["US2", "Univision.TL.Novelas.us2"]], "aliases": ["Univision.TL.Novelas.us2"]},
    "truTV.West.us": {"display": "truTV (West)", "sources": [["US2", "truTV.HD.(Pacific).us2"]], "aliases": ["truTV.HD.(Pacific).us2"]},
    "truTV.us": {"display": "truTV", "sources": [["US2", "truTV.HD.us2"]], "aliases": ["truTV.HD.us2"]},
}

US_SOURCES = {
    "US2": "https://epgshare01.online/epgshare01/epg_ripper_US2.xml.gz",
    "US_LOCALS1": "https://epgshare01.online/epgshare01/epg_ripper_US_LOCALS1.xml.gz",
    "US_SPORTS1": "https://epgshare01.online/epgshare01/epg_ripper_US_SPORTS1.xml.gz",
    "FANDUEL1": "https://epgshare01.online/epgshare01/epg_ripper_FANDUEL1.xml.gz",
    "PLEX1": "https://epgshare01.online/epgshare01/epg_ripper_PLEX1.xml.gz",
    "PEACOCK1": "https://epgshare01.online/epgshare01/epg_ripper_PEACOCK1.xml.gz",
    "AUDACY1": "https://epgshare01.online/epgshare01/epg_ripper_AUDACY1.xml.gz",
    "ALJAZEERA1": "https://epgshare01.online/epgshare01/epg_ripper_ALJAZEERA1.xml.gz",
    "TBNPLUS1": "https://epgshare01.online/epgshare01/epg_ripper_TBNPLUS1.xml.gz",
}

def normalize_us_guide_id(xmltv_id):
    core = xmltv_id.split("@")[0]
    if core.endswith(".us"):
        core = core[:-3]
    core = re.sub(r"(?<=[A-Z])(?=[A-Z][a-z])", ".", core)
    core = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", ".", core)
    core = re.sub(r"\.+", ".", core).strip(".")
    return core + ".us"

US_GUIDE_MAP = {
    "00sReplay.us@SD": [["00s.Replay.us", "00s Replay"]],
    "2020.us@SD": [["20.20.us", "20/20"]],
    "25WordsOrLess.us@SD": [["25.Words.or.Less.us", "25 Words or Less"]],
    "3ABN.us@SD": [["3ABN.us", "3ABN"]],
    "48Hours.us@SD": [["48.Hours.us", "48 Hours"]],
    "4KTRAVELTV.us@SD": [["4K.TRAVEL.TV.us", "4K TRAVEL TV"]],
    "50CentAction.us@SD": [["50.Cent.Action.us", "50 Cent Action"]],
    "60Minutes.us@SD": [["60.Minutes.us", "60 Minutes"]],
    "70sCinema.us@SD": [["70s.Cinema.us", "70s Cinema"]],
    "80sRewind.us@SD": [["80s.Rewind.us", "80s Rewind"]],
    "90SKids.us@SD": [["90.s.Kids.us", "90's Kids"]],
    "90sKidsTV2.us@SD": [["90s.Kids.TV.2.us", "90s Kids TV 2"]],
    "90sThrowback.us@SD": [["90s.Throwback.us", "90s Throwback"]],
    "ABCNewsLive.us@SD": [["ABC.News.Live.us", "ABC News Live"]],
    "ACCDigitalNetwork.us@SD": [["ACC.Digital.Network.us", "ACC Digital Network"]],
    "ACCNetwork.us@SD": [["ACC.Network.us", "ACC Network"]],
    "AE.us@East": [["A.and.E.us", "A&E"]],
    "ALLBLKGems.us@SD": [["ALLBLK.Gems.us", "ALLBLK Gems"]],
    "AMC.us@East": [["AMC.us", "AMC+"]],
    "AMCPlus.us@SD": [["AMC.us", "AMC+"]],
    "AMERICASBOATINGCHANNEL.us@SD": [["AMERICA.S.BOATING.CHANNEL.us", "AMERICA'S BOATING CHANNEL"]],
    "AMERICATEV.us@SD": [["AMERICATEVE.us", "AMERICATEVÉ"]],
    "AWEPlus.us@SD": [["AWE.Plus.us", "AWE Plus"]],
    "AWSN.us@SD": [["AWSN.us", "AWSN"]],
    "AXSTV.us@SD": [["AXS.TV.us", "AXS TV"]],
    "AbsintheTV.us@SD": [["Absinthe.TV.us", "Absinthe TV"]],
    "AcapulcoShore.us@US": [["Acapulco.Shore.us", "Acapulco Shore"]],
    "AccuWeather.us@SD": [["AccuWeather.us", "AccuWeather"]],
    "ActionMax.us@East": [["ActionMAX.us", "ActionMAX"]],
    "ActionMax.us@West": [["ActionMAX.us", "ActionMAX"]],
    "ActionNewsJaxNow.us@SD": [["Action.News.Jax.us", "Action News Jax"]],
    "AfricanewsEnglish.fr@SD": [["Africanews.us", "Africanews"]],
    "AlfredHitchcockPresents.us@SD": [["Alfred.Hitchcock.Presents.us", "Alfred Hitchcock Presents"]],
    "AllBabiesChannel.us@SD": [["All.Babies.Channel.us", "All Babies Channel"]],
    "AllRealitybyWEtv.us@SD": [["All.Reality.We.TV.us", "All Reality We TV"]],
    "AltitudeSports.us@SD": [["Altitude.Sports.us", "Altitude Sports"]],
    "AlwaysFunny.us@SD": [["Always.Funny.us", "Always Funny"]],
    "AmericaSFunniestHomeVideos.us@SD": [["Americas.Funniest.Home.Videos.us", "America’s Funniest Home Videos"]],
    "AmericaSGotTalent.us@SD": [["America.s.Got.Talent.us", "America's Got Talent"]],
    "AmericaSNextTopModel.us@SD": [["America.s.Next.Top.Model.us", "America's Next Top Model"]],
    "AmericanCrimes.us@SD": [["American.Crimes.us", "American Crimes"]],
    "AmericanHeroesChannel.us@SD": [["American.Heroes.Channel.us", "American Heroes Channel"]],
    "AmericanNinjaWarrior.us@SD": [["American.Ninja.Warrior.us", "American Ninja Warrior"]],
    "AmericasTestKitchen.us@SD": [["Americas.Test.Kitchen.us", "America’s Test Kitchen"]],
    "AmericasValueChannel.us@SD": [["Americas.Value.Channel.us", "America's Value Channel"]],
    "AmericasVoiceNews.us@SD": [["America.s.Voice.News.us", "America's Voice News"]],
    "AncientAliens.us@SD": [["Ancient.Aliens.us", "Ancient Aliens"]],
    "Andromeda.us@SD": [["Andromeda.us", "Andromeda"]],
    "AnimalPlanet.us@East": [["Animal.Planet.us", "Animal Planet"]],
    "AnimexHIDIVE.us@SD": [["ANIME.x.HIDIVE.us", "ANIME x HIDIVE"]],
    "AntiquesRoadTrip.us@SD": [["Antiques.Road.Trip.us", "Antiques Road Trip"]],
    "AntiquesRoadshowUK.us@SD": [["Antiques.Roadshow.UK.us", "Antiques Roadshow UK"]],
    "Aspire.us@SD": [["Aspire.us", "Aspire"]],
    "BBCAmerica.us@East": [["BBC.America.us", "BBC America"]],
    "BBCDrama.uk": [["BBC.Drama.us", "BBC Drama"]],
    "BBCEarth.uk@US": [["BBC.Earth.us", "BBC Earth"]],
    "BBCNews.uk@NorthAmerica": [["BBC.News.us", "BBC News"]],
    "BET.us@East": [["BET.us", "BET"]],
    "BET.us@West": [["BET.us", "BET"]],
    "BETClassicsPlutoTV.us@France": [["BET.Classics.us", "BET Classics"]],
    "BETComedyMovies.us@SD": [["BET.Comedy.Movies.us", "BET Comedy Movies"]],
    "BETHer.us@East": [["BET.Her.us", "BET Her"]],
    "BETPlutoTV.us@US": [["BET.Pluto.TV.us", "BET Pluto TV"]],
    "BETThrowbacks.us@SD": [["BET.Throwbacks.us", "BET Throwbacks"]],
    "BETVisionaries.us@SD": [["BET.Visionaries.us", "BET Visionaries"]],
    "BETXTylerPerryComedy.us@SD": [["BET.x.Tyler.Perry.Comedy.us", "BET x Tyler Perry Comedy"]],
    "BETXTylerPerryDrama.us@SD": [["BET.x.Tyler.Perry.Drama.us", "BET x Tyler Perry Drama"]],
    "BOLLYWOOD4U.us@SD": [["BOLLYWOOD.4U.us", "BOLLYWOOD 4U"]],
    "BOLLYWOODTV.us@SD": [["BOLLYWOOD.TV.us", "BOLLYWOOD TV"]],
    "BYUtv.us@SD": [["BYUtv.us", "BYUtv"]],
    "BabyFirst.us@SD": [["BabyFirst.us", "BabyFirst"]],
    "BabySharkTV.us@SD": [["BABY.SHARK.TV.us", "BABY SHARK TV"]],
    "BabyTV.us@SD": [["Baby.TV.us", "BabyTV"]],
    "BachelorNation.us@SD": [["Bachelor.Nation.us", "Bachelor Nation"]],
    "BadGirlsClub.us@SD": [["Bad.Girls.Club.us", "Bad Girls Club"]],
    "BarRescue.us@SD": [["Bar.Rescue.us", "Bar Rescue"]],
    "BarkTV.us@SD": [["Bark.TV.us", "Bark TV"]],
    "BattlestarGalactica.us@SD": [["Battlestar.Galactica.us", "Battlestar Galactica"]],
    "BeachDay.us@SD": [["Beach.Day.us", "Beach Day"]],
    "BellatorMMA.us@SD": [["Bellator.MMA.us", "Bellator MMA"]],
    "BestOfBobbyFlayByFoodNetwork.us@SD": [["Best.of.Bobby.Flay.by.Food.Network.us", "Best of Bobby Flay by Food Network"]],
    "BestOfDrPhil.us@SD": [["Best.of.Dr.Phil.us", "Best of Dr. Phil"]],
    "BestofDrPhil.us@SD": [["Best.of.Dr.Phil.us", "Best of Dr. Phil"]],
    "BeverlyHillbillies.us@US": [["Beverly.Hillbillies.us", "Beverly Hillbillies"]],
    "BeverlyHills90210.us@Germany": [["Beverly.Hills.90210.us", "Beverly Hills 90210"]],
    "BeyondTheGates.us@SD": [["Beyond.the.Gates.us", "Beyond the Gates"]],
    "Big12.us@SD": [["Big12.us", "Big 12"]],
    "Big12Studios.us@SD": [["Big.12.Studios.us", "Big 12 Studios"]],
    "BigBrother.us@SD": [["Big.Brother.us", "Big Brother"]],
    "BigTenNetwork.us@SD": [["Big.Ten.Network.us", "Big Ten Network"]],
    "BigTenNetworkOverflow2.us@SD": [["Big.Ten.Network.Overflow2.us", "Big Ten Network Overflow 2"]],
    "BigTenNetworkOverflow3.us@SD": [["Big.Ten.Network.Overflow3.us", "Big Ten Network Overflow 3"]],
    "BigTenNetworkOverflow4.us@SD": [["Big.Ten.Network.Overflow4.us", "Big Ten Network Overflow 4"]],
    "BilliardTV.us@SD": [["Billiard.TV.us", "Billiard TV"]],
    "Bizaar.us@SD": [["Bizaar.us", "Bizaar"]],
    "BlackCinema.us@SD": [["BET.Cinema.us", "BET Cinema"]],
    "BlackFamilySitcoms.us@SD": [["Black.Family.Sitcoms.us", "Black Family Sitcoms"]],
    "BlackInkCrew.us@SD": [["Black.Ink.Crew.us", "Black Ink Crew"]],
    "BlazeLive.us@SD": [["Blaze.Live.us", "Blaze Live"]],
    "BloombergTV.us@Plus": [["Bloomberg.TV.us", "Bloomberg TV"]],
    "BloombergTV.us@US": [["Bloomberg.TV.us", "Bloomberg TV"]],
    "BlueBloods.us@SD": [["Blue.Bloods.us", "Blue Bloods"]],
    "Bonanza.us@SD": [["Bonanza.us", "Bonanza"]],
    "Boomerang.us@SD": [["Boomerang.us", "Boomerang"]],
    "BorutoNarutoNextGenerations.us@SD": [["Boruto.Naruto.Next.Generations.us", "Boruto: Naruto Next Generations"]],
    "Boston25.us@SD": [["Boston.25.us", "Boston 25"]],
    "BounceTV.us@SD": [["Bounce.TV.us", "Bounce TV"]],
    "BounceXL.us@SD": [["Bounce.XL.us", "Bounce XL"]],
    "BowlingTV.us@SD": [["Bowling.TV.us", "Bowling TV"]],
    "Bravo.us@East": [["Bravo.us", "Bravo"]],
    "BravoVault.us@SD": [["Bravo.Vault.us", "Bravo Vault"]],
    "BritBoxMysteries.us@SD": [["BritBox.Mysteries.us", "BritBox Mysteries"]],
    "BusinessRockstars.us@SD": [["Business.Rockstars.us", "Business Rockstars"]],
    "Buzzr.us@SD": [["Buzzr.us", "BUZZR"]],
    "CBSEnEspaOl.us@SD": [["CBS.en.espanol.us", "CBS en español"]],
    "CBSNews247.us@SD": [["CBS.News.24.7.us", "CBS News 24/7"]],
    "CBSNewsBaltimore.us@SD": [["CBS.News.Baltimore.us", "CBS News Baltimore"]],
    "CBSNewsBayArea.us@SD": [["CBS.News.Bay.Area.us", "CBS News Bay Area"]],
    "CBSNewsBoston.us@SD": [["CBS.News.Boston.us", "CBS News Boston"]],
    "CBSNewsChicago.us@SD": [["CBS.News.Chicago.us", "CBS News Chicago"]],
    "CBSNewsColorado.us@SD": [["CBS.News.Colorado.us", "CBS News Colorado"]],
    "CBSNewsDetroit.us@SD": [["CBS.News.Detroit.us", "CBS News Detroit"]],
    "CBSNewsLosAngeles.us@SD": [["CBS.News.Los.Angeles.us", "CBS News Los Angeles"]],
    "CBSNewsMiami.us@SD": [["CBS.News.Miami.us", "CBS News Miami"]],
    "CBSNewsMinnesota.us@SD": [["CBS.News.Minnesota.us", "CBS News Minnesota"]],
    "CBSNewsNewYork.us@SD": [["CBS.News.New.York.us", "CBS News New York"]],
    "CBSNewsPhiladelphia.us@SD": [["CBS.News.Philadelphia.us", "CBS News Philadelphia"]],
    "CBSNewsPittsburgh.us@SD": [["CBS.News.Pittsburgh.us", "CBS News Pittsburgh"]],
    "CBSNewsSacramento.us@SD": [["CBS.News.Sacramento.us", "CBS News Sacramento"]],
    "CBSNewsTexas.us@SD": [["CBS.News.Texas.us", "CBS News Texas"]],
    "CBSSportsGolazoNetwork.us@SD": [["CBS.Sports.Golazo.Network.us", "CBS Sports Golazo Network"]],
    "CBSSportsHQ.us@SD": [["CBS.Sports.HQ.us", "CBS Sports HQ"]],
    "CBSSportsNetworkUSA.us@SD": [["CBS.Sports.Network.us", "CBS Sports Network"]],
    "CCTV4America.cn@SD": [["CCTV.4.us", "CCTV-4"]],
    "CGTN.cn@SD": [["CGTN.us", "CGTN"]],
    "CGTNDocumentary.cn@SD": [["CGTN.Documentary.us", "CGTN Documentary"]],
    "CGTNGlobalBiz.cn@SD": [["CGTN.Global.Biz.us", "CGTN Global Biz"]],
    "CGTNSpanish.cn@SD": [["CGTN.Espanol.us", "CGTN Español"]],
    "CHRONOTV.us@SD": [["CHRONO.TV.us", "CHRONO TV"]],
    "CINEVAULT.us@SD": [["CINEVAULT.us", "CINEVAULT"]],
    "CJCTelevisionNetwork.us@SD": [["CJC.Television.Network.us", "CJC Television Network"]],
    "CMT.us@East": [["CMT.us", "CMT"]],
    "CMTEqualPlay.us@SD": [["CMT.Equal.Play.us", "CMT Equal Play"]],
    "CNBC.us@SD": [["CNBC.us", "CNBC"]],
    "CNBCWorld.us@SD": [["CNBC.World.us", "CNBC World"]],
    "CNN.us@SD": [["CNN.us", "CNN"]],
    "CNNHeadlines.us@SD": [["CNN.Headlines.us", "CNN Headlines"]],
    "CNNInternational.us@NorthAmerica": [["CNN.International.us", "CNN International"]],
    "CNNNoticias.us@SD": [["CNN.Noticias.us", "CNN Noticias"]],
    "CNNOriginals.us@SD": [["CNN.Originals.us", "CNN Originals"]],
    "CNNenEspanol.us@SD": [["CNN.en.Espanol.us", "CNN en Español"]],
    "CSI.us@SD": [["CSI.us", "CSI"]],
    "CSIMiami.us@SD": [["CSI.Miami.us", "CSI: Miami"]],
    "CSIMiamiEnEspaOl.us@SD": [["CSI.Miami.en.espanol.us", "CSI: Miami en español"]],
    "CSINY.us@SD": [["CSI.NY.us", "CSI: NY"]],
    "CSINYEnEspaOl.us@SD": [["CSI.NY.en.espanol.us", "CSI: NY en español"]],
    "CSIenespanol.us@SD": [["CSI.en.Espanol.us", "CSI en Español"]],
    "CSPAN.us@SD": [["C.SPAN.us", "C-SPAN"]],
    "CSPAN2.us@SD": [["C.SPAN2.us", "C-SPAN2"]],
    "CUISINECULTURE.us@SD": [["CUISINE.CULTURE.us", "CUISINE CULTURE"]],
    "CanelaTVClasicos.us@SD": [["Canela.TV.Clasicos.us", "Canela.TV Clasicos"]],
    "CarChase.us@SD": [["Car.Chase.us", "Car Chase"]],
    "CartoonNetwork.us@East": [["Cartoon.Network.us", "Cartoon Network"]],
    "CartoonNetwork.us@West": [["Cartoon.Network.us", "Cartoon Network"]],
    "CasosDeLaDraPolo.us@SD": [["Casos.de.la.Dra.Polo.us", "Casos de la Dra. Polo"]],
    "CatchyComedy.us@SD": [["Catchy.Comedy.us", "Catchy Comedy"]],
    "CentroamericaTV.us@SD": [["Centroamerica.TV.us", "Centroamérica TV"]],
    "Cheaters.us@SD": [["Cheaters.us", "Cheaters"]],
    "CheddarNews.us@SD": [["Cheddar.News.us", "Cheddar News"]],
    "CheersFrasier.us@SD": [["Cheers.Plus.Frasier.us", "Cheers + Frasier"]],
    "ChefVsChefByFoodNetwork.us@SD": [["Chef.vs.Chef.by.Food.Network.us", "Chef vs Chef by Food Network"]],
    "ChicagoSportsNetwork.us@SD": [["Chicago.Sports.Network.us", "Chicago Sports Network (CHSN)"]],
    "ChinaTravel.cn@SD": [["China.Travel.us", "China Travel"]],
    "ChipJoFeelsLikeHomeByMagnoliaNetwork.us@SD": [["Chip.and.Jo.Feels.Like.Home.by.Magnolia.Network.us", "Chip & Jo: Feels Like Home by Magnolia Network"]],
    "CineAdrenalina.us@SD": [["Cine.adrenalina.us", "Cine adrenalina"]],
    "CineAmor.us@SD": [["Cine.Amor.us", "Cine Amor"]],
    "CineAventura.us@SD": [["Cine.aventura.us", "Cine aventura"]],
    "CineEnEspaOl.us@SD": [["Cine.en.espanol.us", "Cine en español"]],
    "CineEstelar.us@SD": [["Cine.Estelar.us", "Cine Estelar"]],
    "CineLatino.us@SD": [["Cine.Latino.us", "Cinelatino"]],
    "CineMexicano.us@SD": [["Cine.Mexicano.us", "Cine Mexicano"]],
    "CinePremiere.us@SD": [["Cine.Premiere.us", "Cine Premiere"]],
    "CineRomantico.us@SD": [["Cine.Romantico.us", "Cine Romántico"]],
    "CineTerror.us@US": [["Cine.terror.us", "Cine terror"]],
    "Cinemax.us@East": [["Cinemax.us", "Cinemax"]],
    "Cinemax.us@West": [["Cinemax.us", "Cinemax"]],
    "CinemaxClassics.us@East": [["Cinemax.Classics.us", "Cinemax Classics"]],
    "CinemaxHits.us@East": [["Cinemax.Hits.us", "Cinemax Hits"]],
    "CinevaultWesterns.us@SD": [["CINEVAULT.Westerns.us", "CINEVAULT Westerns"]],
    "ClassicCarAuctionsByHistory.us@SD": [["Classic.Car.Auctions.by.History.us", "Classic Car Auctions by History"]],
    "ClassicMovieWesterns.us@SD": [["Classic.Movie.Westerns.us", "Classic Movie Westerns"]],
    "ClassicMoviesChannel.us@SD": [["Classic.Movies.Channel.us", "Classic Movies Channel"]],
    "ClassicTVComedy.us@SD": [["Classic.TV.Comedy.us", "Classic TV Comedy"]],
    "ClassicTVCrimeDrama.us@SD": [["Classic.TV.Crime.Drama.us", "Classic TV Crime Drama"]],
    "ClassicTVDrama.us@SD": [["Classic.TV.Drama.us", "Classic TV Drama"]],
    "ClassicTVFamilies.us@US": [["Classic.TV.Families.us", "Classic TV: Families"]],
    "Classica.us@SD": [["Classica.us", "Classica"]],
    "CleoTV.us@SD": [["Cleo.TV.us", "Cleo TV"]],
    "ClosedCaptionTest3.us@SD": [["Closed.Caption.Test3.us", "Closed Caption Test 3"]],
    "ColdCaseFilesByAE.us@SD": [["Cold.Case.Files.by.A.and.E.us", "Cold Case Files by A&E"]],
    "ComedyCentral.us@East": [["Comedy.Central.us", "Comedy Central"]],
    "ComedyCentral.us@West": [["Comedy.Central.us", "Comedy Central"]],
    "ComedyCentralPlutoTV.us@US": [["Comedy.Central.Pluto.TV.us", "Comedy Central Pluto TV"]],
    "ComedyCentralenEspanol.us@SD": [["Comedy.Centralen.Espanol.us", "Comedy Central en español"]],
    "ConfessByNosey.us@SD": [["Confess.by.Nosey.us", "Confess by Nosey"]],
    "ConstruccionesAsombrosas.us@SD": [["Construcciones.Asombrosas.us", "Construcciones Asombrosas"]],
    "CookSCountryChannel.us@SD": [["Cook.s.Country.Channel.us", "Cook's Country Channel"]],
    "CookingChannel.us@SD": [["Cooking.Channel.us", "Cooking Channel"]],
    "Cops.us@SD": [["COPS.us", "COPS"]],
    "CourtTV.us@SD": [["Court.TV.us", "Court TV"]],
    "CowboyChannel.us@SD": [["Cowboy.Channel.us", "The Cowboy Channel"]],
    "CoziTV.us@SD": [["Cozi.TV.us", "Cozi TV"]],
    "CraftsyTV.us@SD": [["CraftsyTV.us", "CraftsyTV"]],
    "CreatorTelevision.us@SD": [["Creator.Television.us", "Creator Television"]],
    "CremaTv.us@SD": [["crema.tv.us", "crema.tv"]],
    "Crime360.us@SD": [["A.and.E.Crime.360.us", "A&E Crime 360"]],
    "CrimePlusInvestigation.us@SD": [["Crime.Plus.Investigation.us", "Crime & Investigation Network"]],
    "Crimen.us@SD": [["Crimen.us", "Crimen"]],
    "CrimenesImperfectos.us@SD": [["Crimenes.imperfectos.us", "Crímenes imperfectos"]],
    "CriminalMinds.us@SD": [["Criminal.Minds.us", "Criminal Minds"]],
    "Crunchyroll.us@SD": [["Crunchyroll.us", "Crunchyroll"]],
    "DAZNRingside.us@SD": [["DAZN.Ringside.us", "DAZN Ringside"]],
    "DCCMakingTheTeam.us@SD": [["DCC.Making.the.Team.us", "DCC: Making the Team"]],
    "DRIVESPEED.us@SD": [["DRIVE.Plus.SPEED.us", "DRIVE + SPEED"]],
    "Dateline247.us@SD": [["Dateline.24.7.us", "Dateline 24/7"]],
    "DatingDisasters.us@SD": [["Dating.Disasters.us", "Dating Disasters"]],
    "Daystar.us@SD": [["Daystar.us", "Daystar"]],
    "DaystarEspanol.us@SD": [["Daystar.Espanol.us", "Daystar Español"]],
    "DaystarTV.us@SD": [["Daystar.TV.us", "Daystar TV"]],
    "DeFianceMedia.pr@SD": [["DeFiance.Media.us", "DeFiance Media"]],
    "DePelicula.us@SD": [["De.Pelicula.us", "De Película"]],
    "DePeliculaClasico.us@SD": [["De.Pelicula.Clasico.us", "De Película Clásico"]],
    "DealorNoDeal.us@SD": [["Deal.Or.No.Deal.us", "Deal Or No Deal"]],
    "Declassified.ca@SD": [["Declassified.us", "Declassified"]],
    "DefyTV.us@SD": [["Defy.TV.us", "Defy TV"]],
    "Degrassi.us@US": [["Degrassi.us", "Degrassi"]],
    "DegrassiVIDAATEST.us@SD": [["Degrassi.VIDAATEST.us", "Degrassi VIDAA TEST"]],
    "DeliciousEatsByFoodNetwork.us@SD": [["Delicious.Eats.by.Food.Network.us", "Delicious Eats by Food Network"]],
    "DemandAfrica.us@SD": [["Demand.Africa.us", "Demand Africa"]],
    "DestinationAmerica.us@SD": [["Destination.America.us", "Destination America"]],
    "Dinos247.us@SD": [["Dinos.24.7.us", "Dinos 24/7"]],
    "DiscoveringChina.cn@SD": [["Discovering.China.us", "Discovering China"]],
    "DiscoveryChannel.us@East": [["Discovery.Channel.us", "Discovery Channel"]],
    "DiscoveryFamilia.us@SD": [["Discovery.Familia.us", "Discovery Familia"]],
    "DiscoveryFamily.us@SD": [["Discovery.Family.us", "Discovery Family"]],
    "DiscoveryLife.us@SD": [["Discovery.Life.us", "Discovery Life"]],
    "DiscoveryenEspanol.us@SD": [["Discovery.en.Espanol.us", "Discovery en Español"]],
    "DisneyChannel.us@East": [["Disney.Channel.us", "Disney Channel"]],
    "DisneyChannel.us@West": [["Disney.Channel.us", "Disney Channel"]],
    "DisneyJunior.us@East": [["Disney.Junior.us", "Disney Junior"]],
    "DisneyXD.us@East": [["Disney.XD.us", "Disney XD"]],
    "DoctorWhoClassic.us@US": [["Doctor.Who.Classic.us", "Doctor Who Classic"]],
    "DogWhispererWithCesarMillan.us@SD": [["Dog.Whisperer.with.Cesar.Millan.us", "Dog Whisperer with Cesar Millan"]],
    "DogtheBountyHunter.us@US": [["Dog.the.Bounty.Hunter.us", "Dog the Bounty Hunter"]],
    "DraftKingsNetwork.us@SD": [["DraftKings.Network.us", "DraftKings Network"]],
    "DungeonTV.us@SD": [["Dungeon.TV.us", "Dungeon TV"]],
    "Dynasty.us@SD": [["Dynasty.us", "Dynasty"]],
    "E.us@East": [["E.us", "E!"]],
    "ENCORE.us@SD": [["ENCORE.Plus.us", "ENCORE+"]],
    "ESPN.us@SD": [["ESPN.us", "ESPN"]],
    "ESPN2.us@SD": [["ESPN2.us", "ESPN2"]],
    "ESPNDeportes.us@SD": [["ESPN.Deportes.us", "ESPN Deportes"]],
    "ESPNPlus1.us@SD": [["ESPN.Plus1.us", "ESPN+ 1"]],
    "ESPNPlus2.us@SD": [["ESPN2.us", "ESPN2"]],
    "ESPNPlus3.us@SD": [["ESPN.Plus3.us", "ESPN+ 3"]],
    "ESPNPlus4.us@SD": [["ESPN.Plus4.us", "ESPN+ 4"]],
    "ESPNPlus5.us@SD": [["ESPN.Plus5.us", "ESPN+ 5"]],
    "ESPNPlus6.us@SD": [["ESPN.Plus6.us", "ESPN+ 6"]],
    "ESPNPlus7.us@SD": [["ESPN.Plus7.us", "ESPN+ 7"]],
    "ESPNU.us@SD": [["ESPNU.us", "ESPNU"]],
    "ESPNews.us@SD": [["ESPNews.us", "ESPNEWS"]],
    "EWTN.us@SD": [["EWTN.us", "EWTN"]],
    "EWTNEspanol.us@SD": [["EWTN.Espanol.us", "EWTN Español"]],
    "EarthX.us@SD": [["Earth.X.us", "EarthX"]],
    "EbonyTVDrama.us@SD": [["Ebony.TV.Drama.us", "Ebony TV Drama"]],
    "ElReyRebel.us@SD": [["El.Rey.Rebel.us", "El Rey Rebel"]],
    "ElevationChurchNetwork.us@SD": [["Elevation.Church.Network.us", "Elevation Church Network"]],
    "Enlace.us@SD": [["Enlace.us", "Enlace"]],
    "EntertainmentTonight.us@SD": [["Entertainment.Tonight.us", "Entertainment Tonight"]],
    "EstrellaNews.us@SD": [["Estrella.News.us", "Estrella News"]],
    "EstrellaTV.us@SD": [["EstrellaTV.us", "Estrella TV"]],
    "EuronewsSpanish.fr@SD": [["Euronews.Espanol.us", "Euronews Español"]],
    "FAITHOPE.us@SD": [["FAITHOPE.us", "FAITHOPE"]],
    "FETV.us@SD": [["FETV.us", "FETV"]],
    "FIGHTTV.us@SD": [["FIGHT.TV.us", "FIGHT TV"]],
    "FOROtv.us@SD": [["FOROtv.us", "Foro TV"]],
    "FOXLOCALAtlanta.us@SD": [["FOX.LOCAL.Atlanta.us", "FOX LOCAL Atlanta"]],
    "FOXLOCALAustin.us@SD": [["FOX.LOCAL.Austin.us", "FOX LOCAL Austin"]],
    "FOXLOCALChicago.us@SD": [["FOX.LOCAL.Chicago.us", "FOX LOCAL Chicago"]],
    "FOXLOCALDallasFortWorth.us@SD": [["FOX.LOCAL.Dallas.Fort.Worth.us", "FOX LOCAL Dallas - Fort Worth"]],
    "FOXLOCALDetroit.us@SD": [["FOX.LOCAL.Detroit.us", "FOX LOCAL Detroit"]],
    "FOXLOCALHouston.us@SD": [["FOX.LOCAL.Houston.us", "FOX LOCAL Houston"]],
    "FOXLOCALLosAngeles.us@SD": [["FOX.LOCAL.Los.Angeles.us", "FOX LOCAL Los Angeles"]],
    "FOXLOCALMilwaukee.us@SD": [["FOX.LOCAL.Milwaukee.us", "FOX LOCAL Milwaukee"]],
    "FOXLOCALMinnesota.us@SD": [["FOX.LOCAL.Minnesota.us", "FOX LOCAL Minnesota"]],
    "FOXLOCALNewYork.us@SD": [["FOX.LOCAL.New.York.us", "FOX LOCAL New York"]],
    "FOXLOCALOrlando.us@SD": [["FOX.LOCAL.Orlando.us", "FOX LOCAL Orlando"]],
    "FOXLOCALPhiladelphia.us@SD": [["FOX.LOCAL.Philadelphia.us", "FOX LOCAL Philadelphia"]],
    "FOXLOCALPhoenix.us@SD": [["FOX.LOCAL.Phoenix.us", "FOX LOCAL Phoenix"]],
    "FOXLOCALSanFrancisco.us@SD": [["FOX.LOCAL.San.Francisco.us", "FOX LOCAL San Francisco"]],
    "FOXLOCALSeattle.us@SD": [["FOX.LOCAL.Seattle.us", "FOX LOCAL Seattle"]],
    "FOXLOCALTampaBay.us@SD": [["FOX.LOCAL.Tampa.Bay.us", "FOX LOCAL Tampa Bay"]],
    "FOXLOCALWashingtonDC.us@SD": [["FOX.LOCAL.Washington.DC.us", "FOX LOCAL Washington DC"]],
    "FOXSoul.us@SD": [["FOX.Soul.us", "FOX Soul"]],
    "FOXSports.us@SD": [["FOX.Sports.us", "FOX Sports"]],
    "FX.us@East": [["FX.us", "FX"]],
    "FXMovieChannel.us@SD": [["FX.Movie.Channel.us", "FX Movie Channel"]],
    "FXX.us@East": [["FXX.us", "FXX"]],
    "FYI.us@East": [["FYI.us", "FYI"]],
    "FailArmy.us@US": [["FailArmy.us", "FailArmy"]],
    "FamilyAffairChannel.us@SD": [["Family.Affair.Channel.us", "Family Affair Channel"]],
    "FamilyFeud.us@SD": [["Family.Feud.us", "Family Feud"]],
    "FamilyFeudClassic.us@SD": [["Family.Feud.Classic.us", "Family Feud Classic"]],
    "FamilyMovieClassics.us@SD": [["Family.Movie.Classics.us", "Family Movie Classics"]],
    "FamilyTies.us@SD": [["Family.Ties.us", "Family Ties"]],
    "FanDuelSportsNetworkCincinnati.us@SD": [["Fan.Duel.Sports.Network.Cincinnati.us", "FanDuel Sports Network Cincinnati"]],
    "FanDuelSportsNetworkDetroit.us@SD": [["FanDuel.Sports.Network.Detroit.us", "FanDuel Sports Network Detroit"]],
    "FanDuelSportsNetworkFlorida.us@SD": [["FanDuel.Sports.Network.Florida.us", "FanDuel Sports Network Florida"]],
    "FanDuelSportsNetworkIndiana.us@SD": [["Fan.Duel.Sports.Network.Indiana.us", "FanDuel Sports Network Indiana"]],
    "FanDuelSportsNetworkKansasCity.us@SD": [["FanDuel.Sports.Network.Kansas.City.us", "FanDuel Sports Network Kansas City"]],
    "FanDuelSportsNetworkMidwest.us@SD": [["FanDuel.Sports.Network.Midwest.us", "FanDuel Sports Network Midwest"]],
    "FanDuelSportsNetworkNorth.us@SD": [["FanDuel.Sports.Network.North.us", "FanDuel Sports Network North"]],
    "FanDuelSportsNetworkOhio.us@SD": [["FanDuel.Sports.Network.Ohio.us", "FanDuel Sports Network Ohio"]],
    "FanDuelSportsNetworkOklahoma.us@SD": [["Fan.Duel.Sports.Network.Oklahoma.us", "FanDuel Sports Network Oklahoma"]],
    "FanDuelSportsNetworkSoCal.us@SD": [["FanDuel.Sports.Network.SoCal.us", "FanDuel Sports Network SoCal"]],
    "FanDuelSportsNetworkSouth.us@SD": [["FanDuel.Sports.Network.South.us", "FanDuel Sports Network South"]],
    "FanDuelSportsNetworkSoutheast.us@SD": [["FanDuel.Sports.Network.Southeast.us", "FanDuel Sports Network Southeast"]],
    "FanDuelSportsNetworkSouthwest.us@SD": [["FanDuel.Sports.Network.Southwest.us", "FanDuel Sports Network Southwest"]],
    "FanDuelSportsNetworkSun.us@SD": [["FanDuel.Sports.Network.Sun.us", "FanDuel Sports Network Sun"]],
    "FanDuelSportsNetworkWest.us@SD": [["FanDuel.Sports.Network.West.us", "FanDuel Sports Network West"]],
    "FanDuelSportsNetworkWisconsin.us@SD": [["FanDuel.Sports.Network.Wisconsin.us", "FanDuel Sports Network Wisconsin"]],
    "FanDuelTV.us@SD": [["Fan.Duel.TV.us", "FanDuel TV"]],
    "FanDuelTVExtra.us@SD": [["FanDuel.TV.Extra.us", "FanDuel TV Extra"]],
    "FastTV.us@SD": [["MotorTrend.FAST.TV.us", "MotorTrend FAST TV"]],
    "FeelGoodDrama.us@SD": [["Feel.Good.Drama.us", "Feel Good Drama"]],
    "FieldStreamTV.us@SD": [["Field.and.Stream.TV.us", "Field & Stream TV"]],
    "FifthGear.us@UK": [["Fifth.Gear.us", "Fifth Gear"]],
    "FightNetwork.us@SD": [["Fight.Network.us", "Fight Network"]],
    "FilmRise.us@SD": [["FilmRise.us", "FilmRise"]],
    "Filmex.mx@SD": [["FILMEX.us", "FILMEX"]],
    "FilmexClasico.mx@SD": [["FILMEX.CLASICO.us", "FILMEX CLASICO"]],
    "FlicksofFury.us@SD": [["Flicks.of.Fury.us", "Flicks of Fury"]],
    "Flix.us@East": [["Flix.us", "Flix"]],
    "FoodNetwork.us@East": [["Food.Network.us", "Food Network"]],
    "FoosballTV.us@SD": [["Foosball.TV.us", "Foosball TV"]],
    "ForensicFiles.us@SD": [["Forensic.Files.us", "Forensic Files"]],
    "ForeverKids.us@SD": [["Forever.Kids.us", "Forever Kids"]],
    "FoxBusinessNetwork.us@SD": [["Fox.Business.Network.us", "Fox Business Network"]],
    "FoxDeportes.us@SD": [["Fox.Deportes.us", "Fox Deportes"]],
    "FoxNewsChannel.us@SD": [["Fox.News.us", "Fox News Channel"]],
    "FoxSoccerPlus.us@SD": [["Fox.Soccer.Plus.us", "Fox Soccer Plus"]],
    "FoxSports1.us@HD": [["Fox.Sports.1.us", "Fox Sports 1"]],
    "FoxSports2.us@HD": [["Fox.Sports.2.us", "Fox Sports 2"]],
    "FoxWeather.us@SD": [["Fox.Weather.us", "Fox Weather"]],
    "FreeSpeechTV.us@SD": [["Free.Speech.TV.us", "Free Speech TV"]],
    "Freeform.us@East": [["Freeform.us", "Freeform"]],
    "FrightFlix.us@SD": [["Frightflix.us", "Frightflix"]],
    "FunnyAF.us@SD": [["Funny.AF.us", "Funny AF"]],
    "Fuse.us@East": [["Fuse.us", "Fuse"]],
    "GETComedy.us@SD": [["GET.Comedy.us", "GET Comedy"]],
    "GaitherTV.us@SD": [["GaitherTV.us", "GaitherTV"]],
    "Galavision.us@East": [["Galavision.us", "Galavisión"]],
    "GameShowCentral.us@SD": [["Game.Show.Central.us", "Game Show Central"]],
    "GameShowNetwork.us@East": [["Game.Show.Network.us", "Game Show Network"]],
    "GarfieldandFriends.us@US": [["Garfield.and.Friends.us", "Garfield and Friends"]],
    "GeneralHLSTestChannel.us@SD": [["General.HLS.Test.Channel.us", "general HLS test channel"]],
    "GeneralHLSTestChannel2.us@SD": [["General.HLS.Test.Channel2.us", "general HLS test channel 2"]],
    "GeneralHLSTestChannel3.us@SD": [["General.HLS.Test.Channel3.us", "general HLS test channel 3"]],
    "GeneralHlsTestChannel4.us@SD": [["General.Hls.Test.Channel4.us", "general hls test channel 4"]],
    "GeneralHlsTestChannel5.us@SD": [["General.Hls.Test.Channel5.us", "general hls test channel 5"]],
    "GhostHunters.us@UK": [["Ghost.Hunters.us", "Ghost Hunters"]],
    "GoGoGadget.us@SD": [["Go.Go.Gadget.us", "Go Go Gadget!"]],
    "GodTV.us@SD": [["God.TV.us", "GOD TV"]],
    "GoldenTV.us@SD": [["GoldenTV.us", "GoldenTV"]],
    "GolfChannel.us@SD": [["Golf.Channel.us", "Golf Channel"]],
    "GolfNetwork.us@SD": [["Golf.Network.us", "Golf Network"]],
    "GolfPass.us@SD": [["GOLFPASS.us", "GOLFPASS"]],
    "GordonRamsaysHellsKitchen.us@SD": [["Gordon.Ramsay.s.Hell.s.Kitchen.us", "Gordon Ramsay's Hell's Kitchen"]],
    "GreatAmericanFamily.us@SD": [["Great.American.Family.us", "Great American Family"]],
    "GreatAmericanRomcoms.us@SD": [["Great.American.Romcoms.us", "Great American Romcoms"]],
    "Grit.us@SD": [["Grit.us", "Grit"]],
    "GritosTVByTrinian.us@SD": [["Gritos.TV.by.Trinian.us", "Gritos TV by Trinian"]],
    "GrowingUpHipHopWeTV.us@SD": [["Growing.Up.Hip.Hop.We.TV.us", "Growing Up Hip Hop We TV"]],
    "GrowthDayNetwork.us@SD": [["GrowthDay.Network.us", "GrowthDay Network"]],
    "Gunsmoke.us@SD": [["Gunsmoke.us", "Gunsmoke"]],
    "HBO.us@East": [["HBO.us", "HBO"]],
    "HBO.us@West": [["HBO.us", "HBO"]],
    "HBO2.us@East": [["HBO2.us", "HBO2"]],
    "HBOBoxing.us@SD": [["HBO.Boxing.us", "HBO Boxing"]],
    "HBOComedy.us@East": [["HBO.Comedy.us", "HBO Comedy"]],
    "HBOFamily.us@East": [["HBO.Family.us", "HBO Family"]],
    "HBOFamily.us@West": [["HBO.Family.us", "HBO Family"]],
    "HBOLatino.us@East": [["HBO.Latino.us", "HBO Latino"]],
    "HBOSignature.us@East": [["HBO.Signature.us", "HBO Signature"]],
    "HBOZone.us@East": [["HBO.Zone.us", "HBO Zone"]],
    "HDNetMovies.us@SD": [["HDNet.Movies.us", "HDNet Movies"]],
    "HGTV.us@East": [["HGTV.us", "HGTV"]],
    "HITN.us@SD": [["HITN.us", "HITN"]],
    "HLN.us@SD": [["HLN.us", "HLN"]],
    "HORRORTV.us@SD": [["HORROR.TV.us", "HORROR TV"]],
    "HORSETV.us@SD": [["HORSE.TV.us", "HORSE TV"]],
    "HSN.us@SD": [["HSN.us", "HSN"]],
    "HSN2.us@SD": [["HSN2.us", "HSN2"]],
    "HUNTFISHTV.us@SD": [["HUNT.FISH.TV.us", "HUNT FISH TV"]],
    "HallmarkChannel.us@East": [["Hallmark.Channel.us", "Hallmark Channel"]],
    "HallmarkFamily.us@SD": [["Hallmark.Family.us", "Hallmark Family"]],
    "HallmarkMoviesMore.us@SD": [["Hallmark.Movies.and.More.us", "Hallmark Movies & More"]],
    "HallmarkMoviesMysteries.us@East": [["Hallmark.Mystery.us", "Hallmark Mystery"]],
    "HappyDays.us@SD": [["Happy.Days.us", "Happy Days"]],
    "HauntTV.ca@SD": [["Haunt.TV.us", "Haunt TV"]],
    "Heartland.us@Web": [["Heartland.us", "Heartland"]],
    "HeartlandVIDAATEST.us@SD": [["Heartland.VIDAATEST.us", "Heartland VIDAA TEST"]],
    "HellsKitchen.us@UK": [["Hell.s.Kitchen.us", "Hell's Kitchen"]],
    "HeroesAndIcons.us@SD": [["Heroes.and.Icons.us", "Heroes & Icons"]],
    "History.us@East": [["History.us", "History"]],
    "HistoryenEspanol.us@SD": [["History.en.Espanol.us", "History en Español"]],
    "HitSitcoms.us@SD": [["Hit.Sitcoms.us", "Hit Sitcoms"]],
    "HoganSHeroes.us@SD": [["Hogan.s.Heroes.us", "Hogan's Heroes"]],
    "HomeCookingByFoodNetwork.us@SD": [["Home.Cooking.by.Food.Network.us", "Home Cooking by Food Network"]],
    "HomeDIY.us@SD": [["Home.DIY.us", "@Home DIY"]],
    "HomeMadeNation.us@SD": [["Home.Made.Nation.us", "Home.Made.Nation"]],
    "Homeful.ca@US": [["Homeful.us", "Homeful"]],
    "HopeChannel.us@SD": [["Hope.Channel.us", "Hope Channel"]],
    "HotBench.us@SD": [["Hot.Bench.us", "Hot Bench"]],
    "Hungry.us@SD": [["Hungry.us", "Hungry"]],
    "IFC.us@East": [["IFC.us", "IFC"]],
    "IHeart90s.us@SD": [["iHeart90s.us", "iHeart90s"]],
    "IHeartCountry.us@SD": [["iHeartCountry.us", "iHeartCountry"]],
    "IHeartCountryClassics.us@SD": [["iHeartCountry.Classics.us", "iHeartCountry Classics"]],
    "IHeartRadioHipHopBeats.us@SD": [["iHeartRadio.Hip.Hop.Beats.us", "iHeartRadio Hip Hop Beats"]],
    "ILoveLucy.us@SD": [["I.Love.Lucy.us", "I Love Lucy"]],
    "IMPACTTV.us@SD": [["IMPACTTV.us", "IMPACT TV"]],
    "INSP.us@SD": [["Insp.us", "INSP"]],
    "IONMystery.us@SD": [["Ion.Mystery.us", "Ion Mystery"]],
    "IONTV.us@East": [["Ion.Television.us", "Ion Television"]],
    "IceRoadTruckersByHistory.us@SD": [["Ice.Road.Truckers.by.History.us", "Ice Road Truckers by History"]],
    "ImpactGospel.us@SD": [["Impact.Gospel.us", "Impact Gospel"]],
    "InTouch.us@SD": [["In.Touch.Plus.us", "In Touch +"]],
    "InkMaster.us@SD": [["Ink.Master.us", "Ink Master"]],
    "Inuyasha.us@SD": [["Inuyasha.us", "Inuyasha"]],
    "Investiga.us@SD": [["Investiga.us", "Investiga"]],
    "InvestigationDiscovery.us@East": [["Investigation.Discovery.us", "Investigation Discovery"]],
    "ItsShowtimeattheApollo.us@SD": [["It.s.Showtime.at.the.Apollo.us", "It's Showtime at the Apollo"]],
    "JLTV.us@SD": [["JLTV.us", "JLTV"]],
    "JTVJewelryLove.us@SD": [["JTV.Jewelry.Love.us", "JTV Jewelry Love"]],
    "JerseyShore.us@SD": [["Jersey.Shore.us", "Jersey Shore"]],
    "JewelryTelevision.us@SD": [["Jewelry.Television.us", "Jewelry Television"]],
    "JewishLifeTV.us@SD": [["Jewish.Life.TV.us", "Jewish Life TV"]],
    "JewishLifeTelevision.us@SD": [["Jewish.Life.Television.us", "Jewish Life Television"]],
    "JoelOsteenNetwork.us@SD": [["Joel.Osteen.Network.us", "Joel Osteen Network"]],
    "JohnnyCarsonTV.us@SD": [["Johnny.Carson.TV.us", "Johnny Carson TV"]],
    "JudgeNosey.us@US": [["Judge.Nosey.us", "Judge Nosey"]],
    "JustforLaughs.us@UK": [["Just.for.Laughs.Comedy.us", "Just for Laughs Comedy"]],
    "JusticeCentral.us@SD": [["Justice.Central.us", "Justice Central"]],
    "KABCTV71.us@HD": [["KABCTV71.us", "KABC ABC Los Angeles"]],
    "KAET81.us@HD": [["KAET81.us", "KAET PBS Phoenix"]],
    "KARE111.us@HD": [["KARE111.us", "KARE NBC Minneapolis"]],
    "KASW611.us@HD": [["KASW611.us", "KASW CW Phoenix"]],
    "KCBSTV21.us@HD": [["KCBSTV21.us", "KCBS CBS Los Angeles"]],
    "KCET581.us@HD": [["KCET581.us", "KCET PBS Los Angeles"]],
    "KCNCTV41.us@HD": [["KCNCTV41.us", "KCNC CBS Denver"]],
    "KCPQ131.us@HD": [["KCPQ131.us", "KCPQ FOX Seattle"]],
    "KCRATV581.us@HD": [["KCRATV581.us", "KCRA NBC Sacramento"]],
    "KCTSTV91.us@HD": [["KCTSTV91.us", "KCTS PBS Seattle"]],
    "KDAF331.us@HD": [["KDAF331.us", "KDAF CW Dallas"]],
    "KDFW41.us@HD": [["KDFW41.us", "KDFW FOX Dallas"]],
    "KDVR311.us@HD": [["KDVR311.us", "KDVR FOX Denver"]],
    "KERATV131.us@HD": [["KERATV131.us", "KERA PBS Dallas"]],
    "KGODT1.us@SD": [["KGODT1.us", "KGO ABC San Francisco"]],
    "KHOU111.us@HD": [["KHOU111.us", "KHOU CBS Houston"]],
    "KIAH81.us@HD": [["KIAH81.us", "KIAH CW Houston"]],
    "KINGTV51.us@HD": [["KINGTV51.us", "KING NBC Seattle"]],
    "KIROTV71.us@HD": [["KIROTV71.us", "KIRO CBS Seattle"]],
    "KMAXTV311.us@HD": [["KMAXTV311.us", "KMAX CW Sacramento"]],
    "KMGHTV71.us@HD": [["KMGHTV71.us", "KMGH ABC Denver"]],
    "KMSPDT1.us@SD": [["KMSPDT1.us", "KMSP FOX Minneapolis"]],
    "KNBC41.us@HD": [["KNBC41.us", "KNBC NBC Los Angeles"]],
    "KNTV111.us@HD": [["KNTV111.us", "KNTV NBC San Francisco"]],
    "KNXVTV611.us@HD": [["KNXVTV611.us", "KNXV ABC Phoenix"]],
    "KOCETV501.us@HD": [["KOCETV501.us", "KOCE PBS Los Angeles"]],
    "KOCOWAKDrama.us@SD": [["KOCOWA.K.Drama.us", "KOCOWA K-Drama"]],
    "KOMOTV511.us@HD": [["KOMOTV511.us", "KOMO ABC Seattle"]],
    "KOVR131.us@HD": [["KOVR131.us", "KOVR CBS Sacramento"]],
    "KPHOTV51.us@HD": [["KPHOTV51.us", "KPHO CBS Phoenix"]],
    "KPIXTV51.us@HD": [["KPIXTV51.us", "KPIX CBS San Francisco"]],
    "KPNX121.us@HD": [["KPNX121.us", "KPNX NBC Phoenix"]],
    "KPRCTV391.us@HD": [["KPRCTV391.us", "KPRC NBC Houston"]],
    "KQED91.us@HD": [["KQED91.us", "KQED PBS San Francisco"]],
    "KRIV261.us@HD": [["KRIV261.us", "KRIV FOX Houston"]],
    "KRMA.us@HD": [["KRMA.us", "KRMA PBS Denver"]],
    "KRONTV71.us@HD": [["KRONTV71.us", "KRON CW San Francisco"]],
    "KSAZTV101.us@HD": [["KSAZTV101.us", "KSAZ FOX Phoenix"]],
    "KSTPTV51.us@HD": [["KSTPTV51.us", "KSTP ABC Minneapolis"]],
    "KSTW.us@HD": [["KSTW.us", "KSTW-DT"]],
    "KTLA51.us@HD": [["KTLA51.us", "KTLA CW Los Angeles"]],
    "KTRKTV131.us@HD": [["KTRKTV131.us", "KTRK ABC Houston"]],
    "KTTV111.us@HD": [["KTTV111.us", "KTTV FOX Los Angeles"]],
    "KTVI21.us@HD": [["KTVI21.us", "KTVI FOX St. Louis"]],
    "KTVT111.us@HD": [["KTVT111.us", "KTVT CBS Dallas"]],
    "KTVU41.us@HD": [["KTVU41.us", "KTVU FOX San Francisco"]],
    "KTXL401.us@HD": [["KTXL401.us", "KTXL FOX Sacramento"]],
    "KUHT81.us@HD": [["KUHT81.us", "KUHT PBS Houston"]],
    "KUSA91.us@HD": [["KUSA91.us", "KUSA NBC Denver"]],
    "KVIE61.us@HD": [["KVIE61.us", "KVIE PBS Sacramento"]],
    "KWGNTV91.us@HD": [["KWGNTV91.us", "KWGN CW Denver"]],
    "KXASTV51.us@HD": [["KXASTV51.us", "KXAS NBC Dallas"]],
    "KXTV101.us@HD": [["KXTV101.us", "KXTV ABC Sacramento"]],
    "KYWDT1.us@SD": [["KYWDT1.us", "KYW CBS Philadelphia"]],
    "KartoonChannel.us@SD": [["Kartoon.Channel.us", "Kartoon Channel"]],
    "KidsMovieClub.us@SD": [["Kids.Movie.Club.us", "Kids Movie Club"]],
    "KozoomTV.fr@SD": [["KOZOOM.TV.us", "KOZOOM TV"]],
    "LEGOKidsTV.us@SD": [["LEGO.Kids.TV.us", "LEGO Kids TV"]],
    "LUCHAPLUS.us@SD": [["LUCHA.PLUS.us", "LUCHA PLUS"]],
    "LaFamiliaDelBarrio.us@SD": [["La.Familia.del.Barrio.us", "La Familia del Barrio"]],
    "LasVegas.us@SD": [["Las.Vegas.us", "Las Vegas"]],
    "Lassie.us@SD": [["Lassie.us", "Lassie"]],
    "LatinoVibes.us@SD": [["Latino.Vibes.us", "Latino Vibes"]],
    "LawOrder.us@SD": [["Law.and.Order.us", "Law & Order"]],
    "LeaveItToBeaver.us@SD": [["Leave.It.to.Beaver.us", "Leave It to Beaver"]],
    "LetSMakeADeal.us@SD": [["Let.s.Make.A.Deal.us", "Let's Make A Deal"]],
    "LidiaSKitchen.us@SD": [["Lidia.s.Kitchen.us", "Lidia's Kitchen"]],
    "Lifetime.us@East": [["Lifetime.us", "Lifetime"]],
    "LifetimeMovieFavorites.us@SD": [["Lifetime.Movie.Favorites.us", "Lifetime Movie Favorites"]],
    "LifetimeMovies.us@East": [["Lifetime.Movies.us", "Lifetime Movie Network (LMN)"]],
    "LittleAngelSPlayroom.us@SD": [["Little.Angel.s.Playroom.us", "Little Angel's Playroom"]],
    "LittleAngelSPlayroomEnEspaOl.us@SD": [["Little.Angel.s.Playroom.en.Espanol.us", "Little Angel's Playroom en Español"]],
    "LittleHouseOnThePrairie.us@SD": [["Little.House.on.the.Prairie.us", "Little House on the Prairie"]],
    "LittleStarsUniverse.us@SD": [["Little.Stars.Universe.us", "Little Stars Universe"]],
    "LiveMusic.us@SD": [["Live.Music.us", "Live Music"]],
    "LiveNOWfromFOX.us@SD": [["LiveNOW.from.FOX.us", "LiveNOW from FOX"]],
    "LivePDPresents.us@SD": [["Live.PD.Presents.us", "Live PD Presents"]],
    "LivingWithEvil.us@SD": [["Living.With.Evil.us", "Living With Evil"]],
    "LocalNow.us@SD": [["Local.Now.us", "Local Now"]],
    "Logo.us@East": [["Logo.us", "Logo"]],
    "LogoPlutoTV.us@SD": [["Logo.Pluto.TV.us", "Logo Pluto TV"]],
    "LoveHipHop.us@SD": [["Love.and.Hip.Hop.us", "Love & Hip Hop"]],
    "LoveNature.us@SD": [["Love.Nature.us", "Love Nature"]],
    "LoveThePlanet.es@EN": [["Love.The.Planet.us", "Love The Planet"]],
    "MASN.us@SD": [["MASN.us", "MASN (Mid-Atlantic Sports Network)"]],
    "MASN2.us@SD": [["MASN2.us", "MASN2"]],
    "MGMPlus.us@East": [["MGM.Plus.us", "MGM+"]],
    "MGMPlusHits.us@East": [["MGM.Plus.Hits.us", "MGM+ Hits"]],
    "MGMPlusMarquee.us@SD": [["MGM.Plus.Marquee.us", "MGM+ Marquee"]],
    "MLB.us@SD": [["MLB.us", "MLB"]],
    "MLBNetwork.us@SD": [["MLB.Network.us", "MLB Network"]],
    "MLBStrikeZone.us@SD": [["MLB.Strike.Zone.us", "MLB Strike Zone"]],
    "MLBTeamDiamondbacks.us@SD": [["MLB.Team.Diamondbacks.us", "MLB Arizona Diamondbacks"]],
    "MLBTeamGuardians.us@SD": [["MLB.Team.Guardians.us", "MLB Cleveland Guardians"]],
    "MLBTeamPadres.us@SD": [["MLB.Team.Padres.us", "MLB San Diego Padres"]],
    "MLBTeamRockies.us@SD": [["MLB.Team.Rockies.us", "MLB Colorado Rockies"]],
    "MLBTeamTwins.us@SD": [["MLB.Team.Twins.us", "MLB Minnesota Twins"]],
    "MMATV.us@SD": [["MMA.TV.us", "MMA-TV"]],
    "MSAdrenalina.us@SD": [["Mas.adrenalina.us", "Más adrenalina"]],
    "MSG.us@SD": [["MSG.Network.us", "MSG Network"]],
    "MSGSportsnet.us@SD": [["MSG.Sportsnet.us", "MSG Sportsnet"]],
    "MSNBC.us@SD": [["MSNBC.us", "MSNBC"]],
    "MST3K.us@US": [["MST3K.us", "MST3K"]],
    "MTV.us@East": [["MTV.us", "MTV"]],
    "MTV.us@West": [["MTV.us", "MTV"]],
    "MTV2.us@East": [["MTV2.us", "MTV2"]],
    "MTVBiggestPop.us@US": [["MTV.Biggest.Pop.us", "MTV Biggest Pop"]],
    "MTVClassic.us@SD": [["MTV.Classic.us", "MTV Classic"]],
    "MTVFlowLatino.us@SD": [["MTV.Flow.Latino.us", "MTV Flow Latino"]],
    "MTVLive.us@SD": [["MTV.Live.us", "MTV Live"]],
    "MTVPlutoTV.us@US": [["MTV.Pluto.TV.us", "MTV Pluto TV"]],
    "MTVSpankinNew.us@US": [["MTV.Spankin.New.us", "MTV Spankin' New"]],
    "MTVenEspanol.us@SD": [["MTV.en.espanol.us", "MTV en español"]],
    "MagellanTVWildest.us@SD": [["MagellanTV.Wildest.us", "MagellanTV Wildest"]],
    "MagnoliaNetwork.us@East": [["Magnolia.Network.us", "Magnolia Network"]],
    "MarqueeSportsNetwork.us@SD": [["Marquee.Sports.Network.us", "Marquee Sports Network"]],
    "MatchedMarriedMeetByLifetime.us@SD": [["Matched.Married.Meet.by.Lifetime.us", "Matched Married Meet by Lifetime"]],
    "Matlock.us@SD": [["Matlock.us", "Matlock"]],
    "MaverickBlackCinema.us@SD": [["Maverick.Black.Cinema.us", "Maverick Black Cinema"]],
    "MaydayAirDisaster.us@SD": [["Mayday.Air.Disaster.us", "Mayday: Air Disaster"]],
    "MeTV.us@SD": [["MeTV.us", "MeTV+"]],
    "MeTVToons.us@SD": [["MeTV.Toons.us", "MeTV Toons"]],
    "MediacorpEntertainmentChinese.us@SD": [["Mediacorp.Entertainment.Chinese.us", "Mediacorp Entertainment – Chinese"]],
    "MediacorpEntertainmentEnglish.us@SD": [["Mediacorp.Entertainment.English.us", "Mediacorp Entertainment – English"]],
    "MediacorpEntertainmentTamil.us@SD": [["Mediacorp.Entertainment.Tamil.us", "Mediacorp Entertainment – Tamil"]],
    "MegaTV.us@SD": [["Mega.TV.us", "Mega TV"]],
    "MiMiedoCanal.us@SD": [["Mi.Miedo.Canal.us", "Mi Miedo Canal"]],
    "MiRazaCanal.us@SD": [["Mi.Raza.Canal.us", "Mi Raza Canal"]],
    "MiRazaCanalPlus.us@SD": [["Mi.Raza.Canal.Plus.us", "Mi Raza Canal Plus"]],
    "MidsomerMurders.us@SD": [["Midsomer.Murders.us", "Midsomer Murders"]],
    "MillionDollarListingVault.us@SD": [["Million.Dollar.Listing.Vault.us", "Million Dollar Listing Vault"]],
    "MissionImpossible.us@SD": [["Mission.Impossible.us", "Mission Impossible"]],
    "MisterRogersNeighborhood.us@SD": [["Mister.Rogers.Neighborhood.us", "Mister Rogers' Neighborhood"]],
    "Misteriossinresolver.us@SD": [["Misterios.sin.resolver.us", "Misterios sin resolver"]],
    "ModernMarvelsByHISTORY.us@SD": [["Modern.Marvels.by.History.us", "Modern Marvels by History"]],
    "MonsterJam.us@SD": [["Monster.Jam.us", "Monster Jam"]],
    "MonumentalSportsNetwork.us@SD": [["Monumental.Sports.Network.us", "Monumental Sports Network"]],
    "MoreMax.us@East": [["MoreMAX.us", "MoreMAX"]],
    "MoreMax.us@West": [["MoreMAX.us", "MoreMAX"]],
    "MoreTVDrama.us@SD": [["More.TV.Drama.us", "More TV Drama"]],
    "MoreTVSitcoms.us@SD": [["More.TV.Sitcoms.us", "More TV Sitcoms"]],
    "MoreTrueCrime.us@SD": [["More.True.Crime.us", "More True Crime"]],
    "MotorvisionTVEspaOl.us@SD": [["Motorvision.TV.Espanol.us", "Motorvision TV Español"]],
    "MovieSphereByLionsgate.us@SD": [["MovieSphere.by.Lionsgate.us", "MovieSphere by Lionsgate"]],
    "MoviesPageDRM.us@SD": [["Movies.Page.DRM.us", "Movies Page - DRM"]],
    "MoviesforGamers.us@SD": [["Movies.for.Gamers.us", "Movies for Gamers"]],
    "MultimediosUSA.us@SD": [["Multimedios.USA.us", "Multimedios USA"]],
    "MurderSheWrote.us@SD": [["Murder.She.Wrote.us", "Murder, She Wrote"]],
    "MysteryScienceTheater3000MST3K.us@SD": [["Mystery.Science.Theater.3000.MST3K.us", "Mystery Science Theater 3000 (MST3K)"]],
    "Mythbusters.us@UK": [["MythBusters.us", "MythBusters"]],
    "NASCARChannel.us@SD": [["NASCAR.Channel.us", "NASCAR Channel"]],
    "NAUTICALCHANNEL.us@SD": [["NAUTICAL.CHANNEL.us", "NAUTICAL CHANNEL"]],
    "NBABlazers.us@SD": [["NBA.Blazers.us", "NBA Blazers"]],
    "NBAMavs.us@SD": [["NBA.Mavs.us", "NBA Mavs"]],
    "NBATV.us@SD": [["NBA.TV.us", "NBA TV"]],
    "NBC10PhiladelphiaNews.us@SD": [["NBC.10.Philadelphia.News.us", "NBC 10 Philadelphia News"]],
    "NBC4NewYorkNews.us@SD": [["NBC.4.New.York.News.us", "NBC 4 New York News"]],
    "NBC5ChicagoNews.us@SD": [["NBC.5.Chicago.News.us", "NBC 5 Chicago News"]],
    "NBC6SouthFloridaNews.us@SD": [["NBC.6.South.Florida.News.us", "NBC 6 South Florida News"]],
    "NBC7SanDiegoNews.us@SD": [["NBC.7.San.Diego.News.us", "NBC 7 San Diego News"]],
    "NBCBayAreaNews.us@SD": [["NBC.Bay.Area.News.us", "NBC Bay Area News"]],
    "NBCBostonNews.us@SD": [["NBC.Boston.News.us", "NBC Boston News"]],
    "NBCComedyVault.us@SD": [["NBC.Comedy.Vault.us", "NBC Comedy Vault"]],
    "NBCConnecticutNews.us@SD": [["NBC.Connecticut.News.us", "NBC Connecticut News"]],
    "NBCDallasNews.us@SD": [["NBC.Dallas.News.us", "NBC Dallas News"]],
    "NBCLXHome.us@SD": [["NBC.LX.Home.us", "NBC LX Home"]],
    "NBCLosAngelesNews.us@SD": [["NBC.Los.Angeles.News.us", "NBC Los Angeles News"]],
    "NBCNewsNow.us@SD": [["NBC.News.NOW.us", "NBC News NOW"]],
    "NBCSportsBayArea.us@SD": [["NBC.Sports.Bay.Area.us", "NBC Sports Bay Area"]],
    "NBCSportsBoston.us@SD": [["NBC.Sports.Boston.us", "NBC Sports Boston"]],
    "NBCSportsCalifornia.us@SD": [["NBC.Sports.California.us", "NBC Sports California"]],
    "NBCSportsNow.us@SD": [["NBC.Sports.NOW.us", "NBC Sports Now"]],
    "NBCUniverso.us@East": [["NBC.Universo.us", "Universo East"]],
    "NBCWashingtonNews.us@SD": [["NBC.Washington.News.us", "NBC Washington News"]],
    "NESN.us@SD": [["NESN.us", "NESN"]],
    "NESNPlus.us@SD": [["NESN.us", "NESN"]],
    "NEWKoreanMOVIESSERIES.us@SD": [["NEW.Korean.MOVIES.and.SERIES.us", "NEW Korean MOVIES & SERIES"]],
    "NFLChannel.us@SD": [["NFL.Channel.us", "NFL Channel"]],
    "NFLNetwork.us@SD": [["NFL.Network.us", "NFL Network"]],
    "NFLRedZone.us@SD": [["NFL.RedZone.us", "NFL RedZone"]],
    "NHLKraken.us@SD": [["NHL.Kraken.us", "NHL Kraken"]],
    "NHLLightning.us@SD": [["NHL.Lightning.us", "NHL Tampa Bay Lightning"]],
    "NHLNetwork.us@SD": [["NHL.Network.us", "NHL Network"]],
    "NHLNetworkAlternate.us@SD": [["NHL.Network.Alternate.us", "NHL Network Alternate"]],
    "NRB.us@SD": [["NRB.us", "NRB"]],
    "NTDNews.us@SD": [["NTD.News.us", "NTD News"]],
    "Naruto.us@US": [["Naruto.us", "Naruto"]],
    "NashBridges.us@SD": [["Nash.Bridges.us", "Nash Bridges"]],
    "NatGeoMundo.us@SD": [["Nat.Geo.Mundo.us", "Nat Geo Mundo"]],
    "NationalGeographic.us@East": [["National.Geographic.us", "National Geographic"]],
    "NationalGeographicWild.us@East": [["National.Geographic.Wild.us", "National Geographic Wild"]],
    "NatureVision.us@SD": [["NatureVision.us", "NatureVision"]],
    "Naturescape.us@SD": [["Naturescape.us", "Naturescape"]],
    "News12NewYork.us@SD": [["News.12.New.York.us", "News 12 New York"]],
    "NewsNation.us@SD": [["NewsNation.us", "NewsNation"]],
    "Newsmax2.us@SD": [["Newsmax2.us", "Newsmax2"]],
    "NewsmaxTV.us@SD": [["Newsmax.TV.us", "Newsmax TV"]],
    "NextLevelSports.us@SD": [["Next.Level.Sports.us", "Next Level Sports"]],
    "NickJr.us@East": [["Nick.Jr.us", "Nick Jr"]],
    "NickJrPlutoTV.us@US": [["Nick.Jr.Pluto.TV.us", "Nick Jr. Pluto TV"]],
    "Nickelodeon.us@East": [["Nickelodeon.us", "Nickelodeon"]],
    "Nickelodeon.us@West": [["Nickelodeon.us", "Nickelodeon"]],
    "NickelodeonPlutoTV.us@SD": [["Nickelodeon.Pluto.TV.us", "Nickelodeon Pluto TV"]],
    "NickenEspanol.us@SD": [["Nickelodeon.en.espanol.us", "Nickelodeon en español"]],
    "Nicktoons.us@East": [["Nicktoons.us", "Nicktoons"]],
    "NoReservations.us@SD": [["No.Reservations.us", "No Reservations"]],
    "Nosey.us@US": [["Nosey.us", "Nosey"]],
    "NoseyDivorceCourt.us@SD": [["Divorce.Court.us", "Divorce Court"]],
    "NuestraTele.us@SD": [["Nuestra.Tele.us", "Nuestra Tele"]],
    "NuestraVision.us@SD": [["Nuestra.Vision.us", "Nuestra Visión"]],
    "OANPlus.us@SD": [["OAN.Plus.us", "OAN Plus"]],
    "OKGamer.us@SD": [["OK.Gamer.us", "OK Gamer"]],
    "ONEChampionship.us@SD": [["ONE.Championship.us", "ONE Championship"]],
    "OWN.us@East": [["OWN.us", "OWN (Oprah Winfrey Network)"]],
    "OWN.us@West": [["OWN.us", "OWN (Oprah Winfrey Network)"]],
    "OnTV4U.us@SD": [["OnTV4U.us", "OnTV4U"]],
    "OnePiece.us@SD": [["One.Piece.us", "One Piece"]],
    "OutdoorChannel.us@SD": [["Outdoor.Channel.us", "Outdoor Channel"]],
    "Ovation.us@SD": [["Ovation.us", "Ovation"]],
    "Oxygen.us@East": [["Oxygen.us", "Oxygen True Crime"]],
    "OxygenTrueCrimeArchives.us@SD": [["Oxygen.True.Crime.Archives.us", "Oxygen True Crime Archives"]],
    "PBRRidePass.us@SD": [["PBR.RidePass.us", "PBR RidePass"]],
    "PBSAntiquesRoadshow.us@SD": [["PBS.Antiques.Roadshow.us", "PBS Antiques Roadshow"]],
    "PBSKids.us@East": [["PBS.Kids.us", "PBS Kids"]],
    "PBSNature.us@SD": [["PBS.Nature.us", "PBS Nature"]],
    "PFLMMA.us@SD": [["PFL.MMA.us", "PFL MMA"]],
    "PGATour.us@SD": [["PGA.TOUR.us", "PGA TOUR"]],
    "POWERtubeTV.us@SD": [["POWERtube.TV.us", "POWERtube TV"]],
    "PVLL.us@SD": [["P.Plus.VLL.us", "P+ VLL"]],
    "ParamountMovieChannel.us@SD": [["Paramount.Movie.Channel.us", "Paramount Movie Channel"]],
    "ParamountNetwork.us@East": [["Paramount.Network.us", "Paramount Network"]],
    "ParamountPlusPicks.us@SD": [["Paramount.Plus.Picks.us", "Paramount+ Picks"]],
    "Pasiones.us@SD": [["Pasiones.us", "Pasiones"]],
    "PeppaPig.us@SD": [["Peppa.Pig.us", "Peppa Pig"]],
    "PerryMason.us@SD": [["Perry.Mason.us", "Perry Mason"]],
    "PickersPawn.us@SD": [["Pickers.and.Pawn.us", "Pickers & Pawn"]],
    "PickleballTV.us@SD": [["PickleballTV.us", "PickleballTV"]],
    "PlayersTV.us@SD": [["Players.TV.us", "Players TV"]],
    "PlutoTVAction.us@US": [["Pluto.TV.Action.us", "Pluto TV Action"]],
    "PlutoTVAdventure.us@US": [["Pluto.TV.Adventure.us", "Pluto TV Adventure"]],
    "PlutoTVAnime.us@USPlus": [["Pluto.TV.Anime.us", "Pluto TV Anime"]],
    "PlutoTVAnimeMovies.us@SD": [["Pluto.TV.Anime.Movies.us", "Pluto TV Anime Movies"]],
    "PlutoTVBackcountry.us@SD": [["Pluto.TV.Backcountry.us", "Pluto TV Backcountry"]],
    "PlutoTVCars.us@SD": [["Pluto.TV.Cars.us", "Pluto TV Cars"]],
    "PlutoTVCineComedia.us@US": [["Cine.comedia.us", "Cine comedia"]],
    "PlutoTVComedy.us@US": [["Pluto.TV.Comedy.us", "Pluto TV Comedy"]],
    "PlutoTVCompetition.us@SD": [["Pluto.TV.Competition.us", "Pluto TV Competition"]],
    "PlutoTVCrimeDrama.us@SD": [["Pluto.TV.Crime.Drama.us", "Pluto TV Crime Drama"]],
    "PlutoTVCrimeMovies.us@SD": [["Pluto.TV.Crime.Movies.us", "Pluto TV Crime Movies"]],
    "PlutoTVCultFilms.us@US": [["Pluto.TV.Cult.Films.us", "Pluto TV Cult Films"]],
    "PlutoTVDrama.us@US": [["Pluto.TV.Drama.us", "Pluto TV Drama"]],
    "PlutoTVElReinoInfantil.us@SD": [["El.Reino.Infantil.us", "El Reino Infantil"]],
    "PlutoTVFantastic.us@SD": [["Pluto.TV.Fantastic.us", "Pluto TV Fantastic"]],
    "PlutoTVFranchiseFavorites.us@SD": [["Pluto.TV.Franchise.Favorites.us", "Pluto TV Franchise Favorites"]],
    "PlutoTVGameShows.us@SD": [["Pluto.TV.Game.Shows.us", "Pluto TV Game Shows"]],
    "PlutoTVHistory.us@US": [["Pluto.TV.History.us", "Pluto TV History"]],
    "PlutoTVHometownDrama.us@SD": [["Pluto.TV.Hometown.Drama.us", "Pluto TV Hometown Drama"]],
    "PlutoTVHorror.us@US": [["Pluto.TV.Horror.us", "Pluto TV Horror"]],
    "PlutoTVIcons.us@SD": [["Pluto.TV.Icons.us", "Pluto TV Icons"]],
    "PlutoTVLives.us@US": [["Pluto.TV.Lives.us", "Pluto TV Lives"]],
    "PlutoTVMilitary.us@SD": [["Pluto.TV.Military.us", "Pluto TV Military"]],
    "PlutoTVNovelas.us@US": [["Pluto.TV.Novelas.us", "Pluto TV Novelas"]],
    "PlutoTVParanormal.us@US": [["Pluto.TV.Paranormal.us", "Pluto TV Paranormal"]],
    "PlutoTVPokemon.us@US": [["Pokemon.us", "Pokémon"]],
    "PlutoTVPride.us@SD": [["Pluto.TV.Pride.us", "Pluto TV Pride"]],
    "PlutoTVReaction.us@SD": [["Pluto.TV.Reaction.us", "Pluto TV Reaction"]],
    "PlutoTVReality.us@US": [["Pluto.TV.Reality.us", "Pluto TV Reality"]],
    "PlutoTVRomance.us@US": [["Pluto.TV.Romance.us", "Pluto TV Romance"]],
    "PlutoTVSciFi.us@US": [["Pluto.TV.Sci.Fi.us", "Pluto TV Sci-Fi"]],
    "PlutoTVScience.us@US": [["Pluto.TV.Science.us", "Pluto TV Science"]],
    "PlutoTVSpotlight.us@SD": [["Pluto.TV.Spotlight.us", "Pluto TV Spotlight"]],
    "PlutoTVStaffPicks.us@SD": [["Pluto.TV.Staff.Picks.us", "Pluto TV Staff Picks"]],
    "PlutoTVTerror.us@SD": [["Pluto.TV.Terror.us", "Pluto TV Terror"]],
    "PlutoTVTheTwilightZone.us@SD": [["The.Twilight.Zone.us", "The Twilight Zone"]],
    "PlutoTVThrillers.us@US": [["Pluto.TV.Thrillers.us", "Pluto TV Thrillers"]],
    "PlutoTVTrendingNow.us@SD": [["Pluto.TV.Trending.Now.us", "Pluto TV Trending Now"]],
    "PlutoTVTrueCrime.us@US": [["Pluto.TV.True.Crime.us", "Pluto TV True Crime"]],
    "PlutoTVWesterns.us@US": [["Pluto.TV.Westerns.us", "Pluto TV Westerns"]],
    "PokMonEnEspaOl.us@SD": [["Pokemon.en.espanol.us", "Pokémon en español"]],
    "PokerGO.us@SD": [["PokerGO.us", "PokerGO"]],
    "Pop.us@East": [["Pop.us", "Pop Network"]],
    "Positiv.us@SD": [["Positiv.us", "Positiv"]],
    "PowerNationTV.us@SD": [["PowerNation.us", "PowerNation"]],
    "PrimoTV.us@SD": [["Primo.TV.us", "Primo TV"]],
    "ProjectRunway.us@SD": [["Project.Runway.us", "Project Runway"]],
    "PropertyBrothers.us@SD": [["Property.Brothers.us", "Property Brothers"]],
    "PropertyReno.us@SD": [["Property.and.Reno.us", "Property & Reno"]],
    "PureFlixTV.us@SD": [["Pure.Flix.TV.us", "Pure Flix TV"]],
    "PursuitChannel.us@SD": [["Pursuit.Channel.us", "Pursuit Channel"]],
    "PursuitUP.us@SD": [["PursuitUp.us", "PursuitUp"]],
    "QVC.us@SD": [["QVC.us", "QVC"]],
    "QVC2.us@SD": [["QVC2.us", "QVC2"]],
    "QVC3.us@SD": [["QVC3.us", "QVC3"]],
    "QelloConcertsbyStingray.ca@SD": [["Qello.Concerts.us", "Qello Concerts"]],
    "RACERNetwork.us@SD": [["RACER.Network.us", "RACER Network"]],
    "RFDtv.us@SD": [["RFD.TV.us", "RFD-TV"]],
    "RVTV.us@HD": [["RVTV.us", "RVTV"]],
    "RacingAmerica.us@SD": [["Racing.America.us", "Racing America"]],
    "RainbowRangers.us@SD": [["Rainbow.Rangers.us", "Rainbow Rangers"]],
    "Rawhide.us@SD": [["Rawhide.us", "Rawhide"]],
    "RealAmericasVoice.us@SD": [["Real.America.s.Voice.us", "Real Americas Voice"]],
    "RealHousewivesVault.us@SD": [["Real.Housewives.Vault.us", "Real Housewives Vault"]],
    "RealMadridTV.es@SD": [["Real.Madrid.TV.us", "Real Madrid TV"]],
    "RecipeTV.us@SD": [["Recipe.TV.us", "Recipe TV"]],
    "Reelz.us@SD": [["Reelz.us", "Reelz"]],
    "Revolt.us@SD": [["Revolt.us", "Revolt"]],
    "Revry.us@SD": [["Revry.us", "Revry"]],
    "RevryHer.us@SD": [["Revry.Her.us", "Revry Her"]],
    "Ridiculousness.us@SD": [["Ridiculousness.us", "Ridiculousness"]],
    "RiffTrax.us@US": [["RiffTrax.us", "RiffTrax"]],
    "RoadToUFCAtTheWhiteHouse.us@SD": [["Road.to.UFC.at.the.White.House.us", "Road to UFC at the White House"]],
    "RomanceChannel.us@SD": [["Romance.Channel.us", "Romance Channel"]],
    "RusticRetreats.us@SD": [["Rustic.Retreats.us", "Rustic Retreats"]],
    "RyanandFriends.us@SD": [["Ryan.and.Friends.us", "Ryan and Friends"]],
    "RyzSportsNetwork.us@SD": [["Ryz.Sports.Network.us", "Ryz Sports Network"]],
    "SECNetwork.us@SD": [["SEC.Network.us", "SEC Network"]],
    "SNY.us@SD": [["SNY.us", "SNY (SportsNet New York)"]],
    "SPORTFISHINGTV.us@SD": [["SPORT.FISHING.TV.us", "SPORT FISHING TV"]],
    "STELLAR.us@SD": [["STELLAR.us", "STELLAR"]],
    "SWAT.us@SD": [["S.W.A.T.us", "S.W.A.T."]],
    "SailorMoon.us@SD": [["Sailor.Moon.us", "Sailor Moon"]],
    "SalaDeEmergenciasHistoriasInDitas.us@SD": [["Sala.de.Emergencias.Historias.Ineditas.us", "Sala de Emergencias: Historias Inéditas"]],
    "SalemNewsChannel.us@SD": [["Salem.News.Channel.us", "Salem News Channel"]],
    "SavedByTheBell.us@SD": [["Saved.by.the.Bell.us", "Saved by the Bell"]],
    "SchwabNetwork.us@SD": [["Schwab.Network.us", "Schwab Network"]],
    "Science.us@East": [["SCIENCE.us", "SCIENCE"]],
    "ScreamsTVByTrinian.us@SD": [["Screams.TV.by.Trinian.us", "Screams TV by Trinian"]],
    "ScreendreamsByInvincible.us@SD": [["Screendreams.by.Invincible.us", "Screendreams by Invincible"]],
    "ScrippsNews.us@SD": [["Scripps.News.us", "Scripps News"]],
    "SensicalJr.us@SD": [["Sensical.Jr.us", "Sensical Jr."]],
    "ShopHQ.us@SD": [["ShopHQ.us", "ShopHQ"]],
    "ShopLC.us@SD": [["Shop.LC.us", "Shop LC"]],
    "Showtime.us@East": [["Showtime.us", "Showtime"]],
    "Showtime.us@West": [["Showtime.us", "Showtime"]],
    "Showtime2.us@East": [["Showtime.2.us", "Showtime 2"]],
    "ShowtimeExtreme.us@East": [["Showtime.Extreme.us", "Showtime Extreme"]],
    "ShowtimeFamilyZone.us@East": [["Showtime.Family.Zone.us", "Showtime Family Zone"]],
    "ShowtimeNext.us@East": [["Showtime.Next.us", "Showtime Next"]],
    "ShowtimeShowcase.us@East": [["Showtime.Showcase.us", "Showtime Showcase"]],
    "ShoxBet.us@East": [["SHOxBET.us", "SHO×BET"]],
    "SitcomLegends.us@SD": [["Sitcom.Legends.us", "Sitcom Legends"]],
    "SketchyAF.us@SD": [["Sketchy.AF.us", "Sketchy AF"]],
    "SkyNews.uk@SD": [["Sky.News.us", "Sky News"]],
    "SlopesTV.us@SD": [["Slopes.TV.us", "Slopes TV"]],
    "SmithsonianChannel.us@East": [["Smithsonian.Channel.us", "Smithsonian Channel"]],
    "SmithsonianChannelSelects.us@SD": [["Smithsonian.Channel.Selects.us", "Smithsonian Channel Selects"]],
    "SomosNovelas.us@SD": [["Somos.Novelas.us", "Somos Novelas"]],
    "SonLife.us@SD": [["Son.Life.us", "SonLife"]],
    "SonyCine.us@SD": [["Sony.Cine.us", "Sony Cine"]],
    "SpaceCityHomeNetwork.us@SD": [["Space.City.Home.Network.us", "Space City Home Network"]],
    "SpaceLivepoweredbysen.uk@SD": [["Space.Live.Powered.by.Sen.us", "Space Live Powered by Sen"]],
    "SpectrumNews.us@SD": [["Spectrum.News.Plus.us", "Spectrum News+"]],
    "SpectrumNoticias.us@SD": [["Spectrum.Noticias.us", "Spectrum Noticias"]],
    "SpectrumSportsNet.us@SD": [["Spectrum.SportsNet.us", "Spectrum SportsNet"]],
    "SpectrumSportsNetLA.us@SD": [["Spectrum.SportsNet.LA.us", "Spectrum SportsNet LA"]],
    "Speedvision.us@SD": [["SPEEDVISION.us", "SPEEDVISION"]],
    "SpikeOutdoors.us@SD": [["Spike.Outdoors.us", "Spike Outdoors"]],
    "SpikePlutoTV.us@SD": [["Spike.Pluto.TV.us", "Spike Pluto TV"]],
    "SportPlusUSA.us@SD": [["Sport.Plus.USA.us", "Sport Plus U.S.A."]],
    "SportsGrid.us@SD": [["SportsGrid.us", "SportsGrid"]],
    "SportsNetPittsburgh.us@SD": [["Sports.Net.Pittsburgh.us", "SportsNet Pittsburgh"]],
    "SportsmanChannel.us@SD": [["Sportsman.Channel.us", "Sportsman Channel"]],
    "Stadium.us@SD": [["Stadium.us", "Stadium"]],
    "StarTrek.us@US": [["Star.Trek.us", "Star Trek"]],
    "StarTrekDeepSpaceNine.us@SD": [["Star.Trek.Deep.Space.Nine.us", "Star Trek: Deep Space Nine"]],
    "StarTrekTheNextGeneration.us@SD": [["Star.Trek.The.Next.Generation.us", "Star Trek: The Next Generation"]],
    "StarTrekVoyager.us@SD": [["Star.Trek.Voyager.us", "Star Trek: Voyager"]],
    "Stargate.us@SD": [["Stargate.us", "Stargate"]],
    "StartTV.us@SD": [["Start.TV.us", "Start TV"]],
    "Starz.us@East": [["Starz.us", "Starz"]],
    "Starz.us@West": [["Starz.us", "Starz"]],
    "StarzCinema.us@East": [["Starz.Cinema.us", "Starz Cinema"]],
    "StarzComedy.us@East": [["Starz.Comedy.us", "Starz Comedy"]],
    "StarzEdge.us@East": [["Starz.Edge.us", "Starz Edge"]],
    "StarzEncore.us@East": [["Starz.Encore.us", "Starz Encore"]],
    "StarzEncore.us@West": [["Starz.Encore.us", "Starz Encore"]],
    "StarzEncoreAction.us@East": [["Starz.Encore.Action.us", "Starz Encore Action"]],
    "StarzEncoreBlack.us@East": [["Starz.Encore.Black.us", "Starz Encore Black"]],
    "StarzEncoreClassic.us@East": [["Starz.Encore.Classic.us", "Starz Encore Classic"]],
    "StarzEncoreEspanol.us@East": [["Starz.Encore.Espanol.us", "Starz Encore Español"]],
    "StarzEncoreFamily.us@East": [["Starz.Encore.Family.us", "Starz Encore Family"]],
    "StarzEncoreSuspense.us@East": [["Starz.Encore.Suspense.us", "Starz Encore Suspense"]],
    "StarzInBlack.us@East": [["Starz.In.Black.us", "Starz in Black"]],
    "StarzKidsFamily.us@East": [["Starz.Kids.Family.us", "STARZ Kids & Family"]],
    "StashTV.us@SD": [["Stash.TV.us", "Stash TV"]],
    "StingrayClassicRock.ca@SD": [["Stingray.Classic.Rock.us", "Stingray Classic Rock"]],
    "StingrayDJAZZ.ca@SD": [["Stingray.DJAZZ.us", "Stingray DJAZZ"]],
    "StingrayEverything80s.ca@SD": [["Stingray.Remember.the.80s.us", "Stingray Remember the 80s"]],
    "StingrayExitosdelMomento.ca@SD": [["Stingray.Exitos.del.Momento.us", "Stingray Éxitos del Momento"]],
    "StingrayFlashback70s.ca@SD": [["Stingray.Flashback.70s.us", "Stingray Flashback 70s"]],
    "StingrayGreatestHits.ca@SD": [["Stingray.Greatest.Hits.us", "Stingray Greatest Hits"]],
    "StingrayHipHopRB.ca@SD": [["Stingray.HipHop.and.RnB.us", "Stingray HipHop and RnB"]],
    "StingrayHitList.ca@SD": [["Stingray.Hit.List.us", "Stingray Hit List"]],
    "StingrayHotCountry.ca@SD": [["Stingray.Hot.Country.us", "Stingray Hot Country"]],
    "StingrayPopAdult.ca@SD": [["Stingray.Pop.Adult.us", "Stingray Pop Adult"]],
    "StingrayRockAlternative.ca@SD": [["Stingray.Rock.Alternative.us", "Stingray Rock Alternative"]],
    "StingraySoulStorm.ca@SD": [["Stingray.Soul.Storm.us", "Stingray Soul Storm"]],
    "StorageWarsByAE.us@SD": [["Storage.Wars.by.A.and.E.us", "Storage Wars by A&E"]],
    "StoriesByAMC.us@SD": [["Stories.by.AMC.us", "Stories by AMC"]],
    "StrawberryShortcakeAndFriends.us@SD": [["Strawberry.Shortcake.and.Friends.us", "Strawberry Shortcake and Friends"]],
    "StrongmanChampionsLeague.uk@SD": [["Strongman.Champions.League.us", "Strongman Champions League"]],
    "SundanceTV.us@East": [["Sundance.TV.us", "Sundance TV"]],
    "SupermarketSweep.us@SD": [["Supermarket.Sweep.us", "Supermarket Sweep"]],
    "SupernaturalDrama.us@SD": [["Supernatural.Drama.us", "Supernatural Drama"]],
    "Survivor.us@SD": [["Survivor.us", "Survivor"]],
    "SwerveCombat.us@SD": [["Swerve.Combat.us", "Swerve Combat"]],
    "SwerveSports.us@SD": [["Swerve.Sports.us", "Swerve Sports"]],
    "Syfy.us@East": [["Syfy.us", "Syfy"]],
    "TBN.us@SD": [["TBN.us", "TBN"]],
    "TBS.us@East": [["TBS.us", "TBS"]],
    "TBS.us@West": [["TBS.us", "TBS"]],
    "TCM.us@East": [["Turner.Classic.Movies.us", "Turner Classic Movies"]],
    "TCM.us@West": [["TCM.us", "TCM (Turner Classic Movies)"]],
    "TCTNetwork.us@SD": [["TCT.Network.us", "TCT Network"]],
    "TESTMYRIDE.us@SD": [["TESTMYRIDE.us", "TEST MY RIDE"]],
    "THALAATV.us@SD": [["THALAA.TV.us", "THALAA TV"]],
    "THERINGTV.us@SD": [["THE.RING.TV.us", "THE RING TV"]],
    "TLC.us@East": [["TLC.us", "TLC"]],
    "TNAWrestlingChannel.pl@SD": [["TNA.Wrestling.us", "TNA Wrestling"]],
    "TNT.us@East": [["TNT.us", "TNT"]],
    "TNT.us@West": [["TNT.us", "TNT"]],
    "TODAYAllDay.us@SD": [["TODAY.All.Day.us", "TODAY All Day"]],
    "TOLLYTV.us@SD": [["TOLLY.TV.us", "TOLLY TV"]],
    "TUDN.us@SD": [["TUDN.us", "TUDN"]],
    "TVLand.us@East": [["TV.Land.us", "TV Land"]],
    "TVLandDrama.us@SD": [["TV.Land.Drama.us", "TV Land Drama"]],
    "TVLandSitcoms.us@SD": [["TV.Land.Sitcoms.us", "TV Land Sitcoms"]],
    "TVOne.us@SD": [["TV.One.us", "TV ONE"]],
    "TVOneCRIMEJUSTICEFASTCHANNEL.us@SD": [["TV.One.CRIME.and.JUSTICE.FAST.CHANNEL.us", "TV One CRIME & JUSTICE FAST CHANNEL"]],
    "TYTNetwork.us@SD": [["TYT.us", "TYT"]],
    "Tastemade.us@SD": [["Tastemade.us", "Tastemade"]],
    "TastemadeHome.us@SD": [["Tastemade.Home.us", "Tastemade Home"]],
    "TastemadeSmokehouse.us@SD": [["Tastemade.Smokehouse.us", "Tastemade Smokehouse"]],
    "TastemadeTravelChannel.us@SD": [["Tastemade.Travel.Channel.us", "Tastemade Travel Channel"]],
    "TeenMom.us@SD": [["Teen.Mom.us", "Teen Mom"]],
    "TeenNick.us@East": [["TeenNick.us", "TeenNick"]],
    "Telemundo.us@East": [["Telemundo.us", "Telemundo"]],
    "Telemundo.us@West": [["Telemundo.us", "Telemundo"]],
    "TelemundoDeportesAhora.us@SD": [["Telemundo.Deportes.Ahora.us", "Telemundo Deportes Ahora"]],
    "TelemundoNoticiasCalifornia.us@SD": [["Telemundo.Noticias.California.us", "Telemundo Noticias California"]],
    "TelemundoNoticiasFlorida.us@SD": [["Telemundo.Noticias.Florida.us", "Telemundo Noticias Florida"]],
    "TelemundoNoticiasNoreste.us@SD": [["Telemundo.Noticias.Noreste.us", "Telemundo Noticias Noreste"]],
    "TelemundoNoticiasTexas.us@SD": [["Telemundo.Noticias.Texas.us", "Telemundo Noticias Texas"]],
    "TelemundoTelenovelasClasicas.us@SD": [["Telemundo.telenovelas.clasicas.us", "Telemundo telenovelas clásicas"]],
    "TennisChannel.us@Plus2": [["Tennis.Channel.us", "Tennis Channel"]],
    "TennisChannel.us@SD": [["Tennis.Channel.us", "Tennis Channel"]],
    "TexasRangers.us@SD": [["Texas.Rangers.us", "Texas Rangers"]],
    "TheAddamsFamily.us@SD": [["The.Addams.Family.us", "The Addams Family"]],
    "TheAmazingRace.us@SD": [["The.Amazing.Race.us", "The Amazing Race"]],
    "TheAndyGriffithShow.us@SD": [["The.Andy.Griffith.Show.us", "The Andy Griffith Show"]],
    "TheBobRossChannel.us@SD": [["The.Bob.Ross.Channel.us", "The Bob Ross Channel"]],
    "TheBoldtheBeautiful.us@UK": [["The.Bold.and.the.Beautiful.us", "The Bold and the Beautiful"]],
    "TheBradyBunch.us@SD": [["The.Brady.Bunch.us", "The Brady Bunch"]],
    "TheCarolBurnettShow.us@SD": [["The.Carol.Burnett.Show.us", "The Carol Burnett Show"]],
    "TheCelebrityNameGameChannel.us@SD": [["The.Celebrity.Name.Game.Channel.us", "The Celebrity Name Game Channel"]],
    "TheChallenge.us@SD": [["The.Challenge.us", "The Challenge"]],
    "TheDesignNetwork.us@SD": [["The.Design.Network.us", "The Design Network"]],
    "TheEllenChannel.us@SD": [["The.Ellen.Channel.us", "The Ellen Channel"]],
    "TheEmerilLagasseChannel.us@SD": [["The.Emeril.Lagasse.Channel.us", "The Emeril Lagasse Channel"]],
    "TheFBI.us@SD": [["The.F.B.I.us", "The F.B.I."]],
    "TheFirst.us@SD": [["The.First.us", "The First"]],
    "TheFirst48ByAE.us@SD": [["The.First.48.by.A.and.E.us", "The First 48 by A&E"]],
    "TheHillsLagunaBeach.us@SD": [["The.Hills.Laguna.Beach.us", "The Hills / Laguna Beach"]],
    "TheHomestyleChannel.us@SD": [["The.Homestyle.Channel.us", "The Homestyle Channel"]],
    "TheJackHannaChannel.us@SD": [["The.Jack.Hanna.Channel.us", "The Jack Hanna Channel"]],
    "TheJamieOliverChannel.us@SD": [["The.Jamie.Oliver.Channel.us", "The Jamie Oliver Channel"]],
    "TheJudgeJudyChannel.us@SD": [["The.Judge.Judy.Channel.us", "The Judge Judy Channel"]],
    "TheLoneRanger.us@SD": [["The.Lone.Ranger.us", "The Lone Ranger"]],
    "TheLoveBoat.us@SD": [["The.Love.Boat.us", "The Love Boat"]],
    "TheLuckyDogChannel.us@SD": [["The.Lucky.Dog.Channel.us", "The Lucky Dog Channel"]],
    "TheMarthaStewartChannel.us@SD": [["The.Martha.Stewart.Channel.us", "The Martha Stewart Channel"]],
    "TheMovieChannel.us@East": [["The.Movie.Channel.us", "The Movie Channel"]],
    "TheMovieChannel.us@West": [["The.Movie.Channel.us", "The Movie Channel"]],
    "TheMovieChannelXtra.us@East": [["The.Movie.Channel.Xtra.us", "The Movie Channel Xtra"]],
    "TheNBAChannel.us@SD": [["The.NBA.Channel.us", "The NBA Channel"]],
    "TheNewDetectives.us@US": [["The.New.Detectives.us", "The New Detectives"]],
    "ThePetCollective.us@US": [["The.Pet.Collective.us", "The Pet Collective"]],
    "ThePriceIsRight.us@HD": [["The.Price.is.Right.us", "The Price is Right"]],
    "ThePriceIsRightTheBarkerEra.us@SD": [["The.Price.is.Right.The.Barker.Era.us", "The Price is Right: The Barker Era"]],
    "TheReuters60.pl@FAST": [["Reuters.60.us", "Reuters 60"]],
    "TheRifleman.us@SD": [["The.Rifleman.us", "The Rifleman"]],
    "TheVirginian.us@SD": [["The.Virginian.us", "The Virginian"]],
    "TheWalkingDeadUniverse.us@SD": [["The.Walking.Dead.Universe.us", "The Walking Dead Universe"]],
    "TheWalkingDeadenEspanol.us@SD": [["The.Walking.Dead.en.espanol.us", "The Walking Dead en español"]],
    "TheWeatherChannel.us@SD": [["The.Weather.Channel.us", "The Weather Channel"]],
    "TheWildWildWest.us@SD": [["The.Wild.Wild.West.us", "The Wild Wild West"]],
    "TheWuTangCollectionTV.us@SD": [["The.Wu.Tang.Collection.TV.us", "The Wu Tang Collection TV"]],
    "TheXFiles.us@SD": [["The.X.Files.us", "The X-Files"]],
    "TheYorkshireVetFriends.us@SD": [["The.Yorkshire.Vet.and.Friends.us", "The Yorkshire Vet & Friends"]],
    "ThisOldHouse.us@SD": [["This.Old.House.us", "This Old House"]],
    "ThreesCompany.us@SD": [["Three.s.Company.us", "Three's Company"]],
    "TikTokRadio.us@SD": [["TikTok.Radio.us", "TikTok Radio"]],
    "TinyHouseNation.us@SD": [["Tiny.House.Nation.us", "Tiny House Nation"]],
    "TodaySHomeowner.us@SD": [["Today.s.Homeowner.us", "Today's Homeowner"]],
    "TonyRobbinsNetwork.us@SD": [["Tony.Robbins.Network.us", "Tony Robbins Network"]],
    "TopGear.uk@SD": [["Top.Gear.us", "Top Gear"]],
    "TopRankClassics.us@SD": [["Top.Rank.Classics.us", "Top Rank Classics"]],
    "Tosh0.us@SD": [["Tosh.0.us", "Tosh.0"]],
    "TotallyTurtles.us@US": [["TOTALLY.TURTLES.us", "TOTALLY TURTLES"]],
    "ToughJobs.us@SD": [["Tough.Jobs.us", "Tough Jobs"]],
    "Tr3s.us@SD": [["Tr3s.us", "Tr3s: MTV, Música y Más"]],
    "TransformersTV.us@SD": [["Transformers.TV.us", "Transformers TV"]],
    "TravelChannel.us@East": [["Travel.Channel.us", "Travel Channel"]],
    "TrinityBroadcastingNetwork.us@SD": [["Trinity.Broadcasting.Network.us", "Trinity Broadcasting Network"]],
    "TrueHistory.us@SD": [["True.History.us", "True History"]],
    "Trufa.us@SD": [["Trufa.us", "Trufa"]],
    "TyCSportsFAN.us@SD": [["TyC.Sports.FAN.us", "TyC Sports FAN"]],
    "UEFAChampionsLeague.us@SD": [["UEFA.Champions.League.us", "UEFA Champions League"]],
    "UFC.us@SD": [["UFC.us", "UFC"]],
    "UPtv.us@SD": [["UPtv.us", "UPtv"]],
    "USANetwork.us@East": [["USA.Network.us", "USA Network"]],
    "UltimateBuilds.us@SD": [["Ultimate.Builds.us", "Ultimate Builds"]],
    "UnXplainedZone.us@SD": [["UnXplained.Zone.us", "UnXplained Zone"]],
    "UnchainedTV.us@SD": [["UnchainedTV.us", "UnchainedTV"]],
    "UniMas.us@West": [["UniMas.us", "UniMás"]],
    "UniversalAction.us@SD": [["Universal.Action.us", "Universal Action"]],
    "UniversalCrime.us@East": [["Universal.Crime.us", "Universal Crime"]],
    "UniversalMonsters.us@SD": [["Universal.Monsters.us", "Universal Monsters"]],
    "UniversalMovies.us@SD": [["Universal.Movies.us", "Universal Movies"]],
    "UniversalWesterns.us@SD": [["Universal.Westerns.us", "Universal Westerns"]],
    "Univision.us@East": [["Univision.us", "Univision"]],
    "Univision.us@West": [["Univision.us", "Univision"]],
    "UnivisionTelenovelas.us@SD": [["Univision.Telenovelas.us", "Univision Telenovelas"]],
    "UnsolvedMysteries.us@US": [["Unsolved.Mysteries.us", "Unsolved Mysteries"]],
    "VH1.us@East": [["VH1.us", "VH1"]],
    "VH1QueensOfReality.us@SD": [["VH1.Queens.of.Reality.us", "VH1 Queens of Reality"]],
    "VICETV.us@SD": [["Vice.TV.us", "Vice TV"]],
    "Vevo2K.us@SD": [["Vevo.2K.us", "Vevo 2K"]],
    "Vevo70s.us@SD": [["Vevo.70s.us", "Vevo 70s"]],
    "Vevo80s.us@SD": [["Vevo.80s.us", "Vevo 80s"]],
    "Vevo90s.us@SD": [["Vevo.90s.us", "Vevo 90s"]],
    "VevoConosLatinos.us@SD": [["Vevo.Iconos.Latinos.us", "Vevo Íconos Latinos"]],
    "VevoCountry.us@SD": [["Vevo.Country.us", "Vevo Country"]],
    "VevoPop.us@SD": [["Vevo.Pop.us", "Vevo Pop"]],
    "VevoRB.us@SD": [["Vevo.R.and.B.us", "Vevo R and B"]],
    "VevoRegionalMexicano.us@SD": [["Vevo.Regional.Mexicano.us", "Vevo Regional Mexicano"]],
    "VevoRock.us@SD": [["Vevo.Rock.us", "Vevo Rock"]],
    "VevoTrueSchoolHipHop.us@SD": [["Vevo.True.School.Hip.Hop.us", "Vevo True School Hip-Hop"]],
    "ViceEntertainment.us@SD": [["Vice.Entertainment.us", "Vice Entertainment"]],
    "VidasExtremas.us@SD": [["Vidas.Extremas.us", "Vidas Extremas"]],
    "Vme.us@SD": [["Vme.us", "Vme"]],
    "WABCTV71.us@HD": [["WABCTV71.us", "WABC ABC New York"]],
    "WAGATV51.us@HD": [["WAGATV51.us", "WAGA FOX Atlanta"]],
    "WAPAAmerica.us@SD": [["WAPA.America.us", "WAPA America"]],
    "WBBMTV91.us@HD": [["WBBMTV91.us", "WBBM CBS Chicago"]],
    "WBTS.us@HD": [["WBTS.us", "WBTS (NBC) Boston"]],
    "WBZDT1.us@SD": [["WBZDT1.us", "WBZ CBS Boston"]],
    "WCAU621.us@HD": [["WCAU621.us", "WCAU NBC Philadelphia"]],
    "WCBSTV21.us@HD": [["WCBSTV21.us", "WCBS CBS New York"]],
    "WCCOTV41.us@HD": [["WCCOTV41.us", "WCCO CBS Minneapolis"]],
    "WCVBTV501.us@SD": [["WCVBTV501.us", "WCVB ABC Boston"]],
    "WDCW501.us@HD": [["WDCW501.us", "WDCW CW Washington"]],
    "WDIVTV41.us@HD": [["WDIVTV41.us", "WDIV NBC Detroit"]],
    "WEDU.us@HD": [["WEDU.us", "WEDU-DT"]],
    "WESH241.us@HD": [["WESH241.us", "WESH NBC Orlando"]],
    "WETATV261.us@HD": [["WETATV261.us", "WETA PBS Washington"]],
    "WFAA81.us@HD": [["WFAA81.us", "WFAA ABC Dallas"]],
    "WFLATV81.us@HD": [["WFLATV81.us", "WFLA NBC Tampa"]],
    "WFLD501.us@HD": [["WFLD501.us", "WFLD FOX Chicago"]],
    "WFORTV41.us@HD": [["WFORTV41.us", "WFOR CBS Miami"]],
    "WFTSTV321.us@HD": [["WFTSTV321.us", "WFTS ABC Tampa"]],
    "WFTV91.us@HD": [["WFTV91.us", "WFTV ABC Orlando"]],
    "WFXT251.us@HD": [["WFXT251.us", "WFXT FOX Boston"]],
    "WGBH.us@HD": [["WGBH.us", "WGBH (PBS) Boston"]],
    "WGCLDT1.us@SD": [["WGCLDT1.us", "WANF CBS Atlanta"]],
    "WGNDT1.us@SD": [["WGNDT1.us", "WGN CW Chicago"]],
    "WHIOTV71.us@HD": [["WHIO.Dayton.us", "WHIO Dayton"]],
    "WHYYTV441.us@HD": [["WHYYTV441.us", "WHYY PBS Philadelphia"]],
    "WITZComedyTV.us@SD": [["WITZ.Comedy.TV.us", "WITZ Comedy TV"]],
    "WJBK21.us@HD": [["WJBK21.us", "WJBK FOX Detroit"]],
    "WJLATV71.us@HD": [["WJLATV71.us", "WJLA ABC Washington"]],
    "WKBDTV501.us@HD": [["WKBDTV501.us", "WKBD CW Detroit"]],
    "WKCF21.us@HD": [["WKCF21.us", "WKCF CW Orlando"]],
    "WKMGTV61.us@HD": [["WKMGTV61.us", "WKMG CBS Orlando"]],
    "WLIW471.us@HD": [["WLIW471.us", "WLIW PBS New York"]],
    "WLSDT1.us@SD": [["WLSDT1.us", "WLS ABC Chicago"]],
    "WLVI71.us@HD": [["WLVI71.us", "WLVI CW Boston"]],
    "WMAQTV51.us@HD": [["WMAQTV51.us", "WMAQ NBC Chicago"]],
    "WNBC471.us@HD": [["WNBC471.us", "WNBC NBC New York"]],
    "WNET211.us@HD": [["WNET211.us", "WNET PBS New York"]],
    "WNYW51.us@HD": [["WNYW51.us", "WNYW FOX New York"]],
    "WOFL651.us@HD": [["WOFL651.us", "WOFL FOX Orlando"]],
    "WPBT421.us@HD": [["WPBT421.us", "WPBT PBS Miami"]],
    "WPHLTV651.us@HD": [["WPHLTV651.us", "WPHL CW Philadelphia"]],
    "WPIX71.us@HD": [["WPIX71.us", "WPIX CW New York"]],
    "WPVITV61.us@HD": [["WPVITV61.us", "WPVI ABC Philadelphia"]],
    "WPXI111.us@HD": [["WPXI.Pittsburgh.us", "WPXI Pittsburgh"]],
    "WRCDT1.us@SD": [["WRCDT1.us", "WRC NBC Washington"]],
    "WSBDT1.us@SD": [["WSBDT1.us", "WSB ABC Atlanta"]],
    "WSFLTV391.us@HD": [["WSFLTV391.us", "WSFL CW Miami"]],
    "WSOCCharlotte.us@SD": [["WSOC.Charlotte.us", "WSOC Charlotte"]],
    "WSVN71.us@HD": [["WSVN71.us", "WSVN FOX Miami"]],
    "WTOG.us@HD": [["WTOG.us", "WTOG-DT"]],
    "WTSP101.us@HD": [["WTSP101.us", "WTSP CBS Tampa"]],
    "WTTG51.us@HD": [["WTTG51.us", "WTTG FOX Washington"]],
    "WTTW111.us@HD": [["WTTW111.us", "WTTW PBS Chicago"]],
    "WTVJ61.us@HD": [["WTVJ61.us", "WTVJ NBC Miami"]],
    "WTVS561.us@HD": [["WTVS561.us", "WTVS PBS Detroit"]],
    "WTVT131.us@HD": [["WTVT131.us", "WTVT FOX Tampa"]],
    "WTXFTV291.us@HD": [["WTXFTV291.us", "WTXF FOX Philadelphia"]],
    "WUCF.us@HD": [["WUCF.us", "WUCF-DT"]],
    "WUCW91.us@HD": [["WUCW91.us", "WUCW CW Minneapolis"]],
    "WUPA691.us@HD": [["WUPA691.us", "WUPA CW Atlanta"]],
    "WUSA91.us@HD": [["WUSA91.us", "WUSA CBS Washington"]],
    "WWJDT1.us@SD": [["WWJDT1.us", "WWJ CBS Detroit"]],
    "WXIATV111.us@HD": [["WXIATV111.us", "WXIA NBC Atlanta"]],
    "WXYZTV71.us@HD": [["WXYZTV71.us", "WXYZ ABC Detroit"]],
    "WaiLana.us@SD": [["Wai.Lana.us", "Wai Lana"]],
    "WarnerBrosTVSayYesToTheDress.us@SD": [["Warner.Bros.TV.Say.Yes.to.the.Dress.us", "Warner Bros. TV Say Yes to the Dress"]],
    "WarnerBrosTVSweetEscapes.us@SD": [["Warner.Bros.TV.Sweet.Escapes.us", "Warner Bros. TV Sweet Escapes"]],
    "WatchitScream.us@SD": [["Watchit.Scream.us", "Watchit Scream!"]],
    "WaypointTV.us@SD": [["WaypointTV.us", "WaypointTV"]],
    "WeTV.us@East": [["WE.tv.us", "WE tv"]],
    "WeatherNation.us@SD": [["WeatherNation.us", "WeatherNation"]],
    "WeatherNationBoston.us@SD": [["WeatherNation.Boston.us", "WeatherNation Boston"]],
    "WeatherNationCharlotte.us@SD": [["WeatherNation.Charlotte.us", "WeatherNation Charlotte"]],
    "WeatherNationDallasFtWorth.us@SD": [["WeatherNation.Dallas.Ft.Worth.us", "WeatherNation Dallas/Ft. Worth"]],
    "WeatherNationHouston.us@SD": [["WeatherNation.Houston.us", "WeatherNation Houston"]],
    "WeatherNationLosAngeles.us@SD": [["WeatherNation.Los.Angeles.us", "WeatherNation Los Angeles"]],
    "WeatherNationPhoenix.us@SD": [["WeatherNation.Phoenix.us", "WeatherNation Phoenix"]],
    "WeatherNationSaltLakeCity.us@SD": [["WeatherNation.Salt.Lake.City.us", "WeatherNation Salt Lake City"]],
    "WeatherNationSanFrancisco.us@SD": [["WeatherNation.San.Francisco.us", "WeatherNation San Francisco"]],
    "WeatherNationSeattle.us@SD": [["WeatherNation.Seattle.us", "WeatherNation Seattle"]],
    "WeatherNationWashingtonDC.us@SD": [["WeatherNation.Washington.D.C.us", "WeatherNation Washington D.C."]],
    "WesternBoundWrangledByINSP.us@SD": [["Western.Bound.Wrangled.by.INSP.us", "Western Bound Wrangled by INSP"]],
    "WesternTV.us@SD": [["Western.TV.us", "Western TV"]],
    "WickedTuna.us@SD": [["Wicked.Tuna.us", "Wicked Tuna"]],
    "WildEarth.za@SD": [["WildEarth.us", "WildEarth"]],
    "WildNOut.us@SD": [["Wild.N.Out.us", "Wild 'N Out"]],
    "Willow.us@SD": [["Willow.us", "Willow"]],
    "WineWatchesWhiskey.us@HD": [["Wine.Watches.and.Whiskey.us", "Wine, Watches & Whiskey"]],
    "WomensSportsNetwork.us@SD": [["Women.s.Sports.Network.us", "Women's Sports Network"]],
    "WorldOfLoveIsland.us@SD": [["World.of.Love.Island.us", "World of Love Island"]],
    "WorldPokerTour.us@US": [["World.Poker.Tour.us", "World Poker Tour"]],
    "XITEClassicCountry.nl@SD": [["XITE.Classic.Country.us", "XITE Classic Country"]],
    "XITEGospel.us@SD": [["XITE.Gospel.us", "XITE Gospel"]],
    "XITERockxMetal.nl@US": [["XITE.Rock.x.Metal.us", "XITE Rock x Metal"]],
    "XenaWarriorPrincess.us@SD": [["Xena.Warrior.Princess.us", "Xena Warrior Princess"]],
    "XtremeOutdoorByHISTORY.us@SD": [["Xtreme.Outdoor.by.HISTORY.us", "Xtreme Outdoor by HISTORY"]],
    "XumoFreeActionDramaTV.us@SD": [["Xumo.Free.Action.and.Drama.TV.us", "Xumo Free Action & Drama TV"]],
    "XumoFreeActionMovies.us@SD": [["Xumo.Free.Action.Movies.us", "Xumo Free Action Movies"]],
    "XumoFreeBlackCinema.us@SD": [["Xumo.Free.Black.Cinema.us", "Xumo Free Black Cinema"]],
    "XumoFreeComedyMovies.us@SD": [["Xumo.Free.Comedy.Movies.us", "Xumo Free Comedy Movies"]],
    "XumoFreeComedyTV.us@SD": [["Xumo.Free.Comedy.TV.us", "Xumo Free Comedy TV"]],
    "XumoFreeCrimeTV.us@SD": [["Xumo.Free.Crime.TV.us", "Xumo Free Crime TV"]],
    "XumoFreeDocumentaries.us@SD": [["Xumo.Free.Documentaries.us", "Xumo Free Documentaries"]],
    "XumoFreeFamilyMovies.us@SD": [["Xumo.Free.Family.Movies.us", "Xumo Free Family Movies"]],
    "XumoFreeFoodTV.us@SD": [["Xumo.Free.Food.TV.us", "Xumo Free Food TV"]],
    "XumoFreeGameShowTV.us@SD": [["Xumo.Free.Game.Show.TV.us", "Xumo Free Game Show TV"]],
    "XumoFreeHorrorThrillerMovies.us@SD": [["Xumo.Free.Horror.and.Thriller.Movies.us", "Xumo Free Horror & Thriller Movies"]],
    "XumoFreeKidsTV.us@SD": [["Xumo.Free.Kids.TV.us", "Xumo Free Kids TV"]],
    "XumoFreeMovies.us@SD": [["Xumo.Free.Movies.us", "Xumo Free Movies"]],
    "XumoFreeNatureWildlifeTV.us@SD": [["Xumo.Free.Nature.and.Wildlife.TV.us", "Xumo Free Nature & Wildlife TV"]],
    "XumoFreeRealityTV.us@SD": [["Xumo.Free.Reality.TV.us", "Xumo Free Reality TV"]],
    "XumoFreeSciFiFantasyMovies.us@SD": [["Xumo.Free.Sci.Fi.and.Fantasy.Movies.us", "Xumo Free Sci-Fi & Fantasy Movies"]],
    "XumoFreeTravelLifestyleTV.us@SD": [["Xumo.Free.Travel.and.Lifestyle.TV.us", "Xumo Free Travel & Lifestyle TV"]],
    "XumoFreeWesterns.us@SD": [["Xumo.Free.Westerns.us", "Xumo Free Westerns"]],
    "XumoHerFreeMovies.us@SD": [["Xumo.Her.Free.Movies.us", "Xumo Her Free Movies"]],
    "YESNetwork.us@SD": [["YES.Network.us", "YES Network"]],
    "YoMTV.us@SD": [["Yo.MTV.us", "Yo! MTV"]],
    "YuGiOh.us@SD": [["Yu.Gi.Oh.us", "Yu-Gi-Oh!"]],
    "ZenLIFEByStingray.us@SD": [["ZenLIFE.by.Stingray.us", "ZenLIFE by Stingray"]],
    "ZooMoo.us@SD": [["Zoo.Moo.us", "ZooMoo"]],
    "beINSPORTSXTRA.us@SD": [["beIN.SPORTS.XTRA.us", "beIN SPORTS XTRA"]],
    "eScapesXUMO.us@SD": [["eScapes.us", "eScapes"]],
    "iCarly.us@East": [["iCarly.TV.us", "iCarly TV"]],
    "theGrio.us@SD": [["The.Grio.us", "The Grio"]],
    "truTV.us@East": [["truTV.us", "truTV"]],
}

US_ALIAS_SPECS = []

def add_us_layer():
    src_channels = {}
    progs = {}
    for code, url in US_SOURCES.items():
        try:
            chs, prs = load_source_bytes(fetch(url))
        except Exception as e:
            print(f"FALHA {code} {url}: {e}", file=sys.stderr)
            continue
        src_channels[code] = chs
        for chid, lst in prs.items():
            progs[(code, chid)] = lst
        gc.collect()
    for final_id, spec in US_MAP.items():
        display = spec["display"]
        first_src_ch = None
        for code, src_id in spec["sources"]:
            if first_src_ch is None:
                first_src_ch = src_channels.get(code, {}).get(src_id)
        ensure_channel(final_id, display, first_src_ch)
        total = 0
        for code, src_id in spec["sources"]:
            n = 0
            for prb in progs.get((code, src_id), []):
                n += add_programme(ET.fromstring(prb), final_id, skip_placeholders=True)
            total += n
            report.append((final_id, f"{code}:{src_id}", n))
        for alias_id in spec.get("aliases", []):
            if alias_id != final_id:
                US_ALIAS_SPECS.append((alias_id, final_id, display))
    print(f"US camada: {len(US_MAP)} canais finais processados")

def add_us_guide():
    guide_path = None
    for d in GUIDE_DIRS:
        if d:
            cand = os.path.join(d, "guide-us.xml")
            if os.path.exists(cand):
                guide_path = cand
                break
    if not guide_path:
        print("SEM GUIA US guide-us.xml", file=sys.stderr)
        return
    id_map = dict(US_GUIDE_MAP)
    src_channels = {}
    try:
        for kind, el in stream_items(guide_path):
            if kind == "channel":
                src_channels[el.get("id")] = el
            else:
                break
    except Exception as e:
        print(f"FALHA GUIA US {guide_path}: {e}", file=sys.stderr)
        return
    for cid, ch in src_channels.items():
        if cid in id_map:
            continue
        dn = ch.find("display-name")
        display = (dn.text or "").strip() if dn is not None else ""
        final_id = normalize_us_guide_id(cid)
        if not display:
            display = final_id[:-3].replace(".", " ")
        id_map[cid] = [(final_id, display)]
    # canais Pluto US para a contagem de desc_255_restantes
    _pluto_us_path = os.path.join(os.path.dirname(guide_path), "guide-us-pluto-tv.xml")
    if os.path.exists(_pluto_us_path):
        try:
            for _kind, _el in stream_items(_pluto_us_path):
                if _kind == "channel" and _el.get("id") in id_map:
                    for _fid, _disp in id_map[_el.get("id")]:
                        PLUTO_FINAIS.add(_fid)
                elif _kind == "programme":
                    break
        except Exception:
            pass
    n = add_mapped(guide_path, id_map, "guide-us.xml")
    print("guide-us.xml programas mapeados:", n)

add_us_layer()
add_us_guide()
for _alias_id, _final_id, _display in US_ALIAS_SPECS:
    ensure_channel(_alias_id, _display, channels.get(_final_id))
    _n = 0
    for _pr in [p for p in programmes if p[0] == _final_id]:
        _n += add_programme(ET.fromstring(_pr[2]), _alias_id)
    report.append((_alias_id, f"alias:{_final_id}", _n))

UK_MAP = {
    "4seven.uk": {"display": "4seven", "sources": [["UK1", "4seven.uk"]], "aliases": []},
    "5ACTION.uk": {"display": "5Action", "sources": [["UK1", "5ACTION.uk"]], "aliases": []},
    "5SELECT.uk": {"display": "5Select", "sources": [["UK1", "5SELECT.uk"]], "aliases": []},
    "5STAR.Plus1.uk": {"display": "5STAR +1", "sources": [["UK1", "5STAR+1.uk"]], "aliases": ["5STAR+1.uk"]},
    "5STAR.uk": {"display": "5STAR", "sources": [["UK1", "5STAR.uk"]], "aliases": []},
    "5USA.Plus1.uk": {"display": "5USA +1", "sources": [["UK1", "5USA+1.uk"]], "aliases": ["5USA+1.uk"]},
    "5USA.uk": {"display": "5USA", "sources": [["UK1", "5.USA.uk"]], "aliases": ["5.USA.uk"]},
    "AAJ.TAK.uk": {"display": "Aaj Tak", "sources": [["UK1", "AAJ.TAK.uk"]], "aliases": []},
    "ARY.Digital.uk": {"display": "ARY Digital", "sources": [["UK1", "ARY.Digital.uk"]], "aliases": []},
    "ATN.uk": {"display": "ATN", "sources": [["UK1", "ATN.uk"]], "aliases": []},
    "Aastha.uk": {"display": "Aastha", "sources": [["UK1", "Aastha.uk"]], "aliases": []},
    "Ahlebait.TV.uk": {"display": "Ahlebait TV", "sources": [["UK1", "Ahlebait.TV.uk"]], "aliases": []},
    "Akaal.Channel.uk": {"display": "Akaal Channel", "sources": [["UK1", "Akaal.Channel.uk"]], "aliases": []},
    "Al.Jazeera.English.uk": {"display": "Al Jazeera English", "sources": [["UK1", "Al.Jazeera.HD.uk"]], "aliases": ["Al.Jazeera.HD.uk"]},
    "Alibi.Plus1.uk": {"display": "U&alibi +1", "sources": [["UK1", "alibi+1.uk"]], "aliases": ["alibi+1.uk"]},
    "Alibi.uk": {"display": "U&alibi", "sources": [["UK1", "U.and.alibi.HD.uk"], ["IE1", "U&Alibi.HD.ie"]], "aliases": ["U.and.alibi.HD.uk", "U.and.alibi.uk"]},
    "Animal.Planet.Plus1.uk": {"display": "Animal Planet +1", "sources": [["UK1", "Animal.Plnt+1.uk"]], "aliases": ["Animal.Plnt+1.uk"]},
    "Animal.Planet.uk": {"display": "Animal Planet", "sources": [["UK1", "Animal.Planet.uk"], ["IE1", "Animal.Planet.HD.ie"]], "aliases": []},
    "Arirang.TV.uk": {"display": "Arirang TV", "sources": [["UK1", "Arirang.TV.HD.uk"]], "aliases": ["Arirang.TV.HD.uk"]},
    "Arise.News.uk": {"display": "Arise News", "sources": [["UK1", "Arise.News.uk"]], "aliases": []},
    "Ayozat.TV.uk": {"display": "Ayozat TV", "sources": [["UK1", "Ayozat.TV.uk"]], "aliases": []},
    "B4U.Movies.uk": {"display": "B4U Movies", "sources": [["UK1", "B4U.Movies.uk"]], "aliases": []},
    "B4U.Music.uk": {"display": "B4U Music", "sources": [["UK1", "B4U.Music.uk"]], "aliases": []},
    "BBC.Alba.uk": {"display": "BBC ALBA", "sources": [["UK1", "BBC.ALBA.HD.uk"]], "aliases": ["BBC.ALBA.HD.uk"]},
    "BBC.Asian.Network.uk": {"display": "BBC Asian Network", "sources": [["UK1", "BBC.Asian.uk"]], "aliases": ["BBC.Asian.uk"]},
    "BBC.Four.uk": {"display": "BBC Four", "sources": [["UK1", "BBC.Four.HD.uk"]], "aliases": ["BBC.Four.HD.uk"]},
    "BBC.News.uk": {"display": "BBC News", "sources": [["UK1", "BBC.NEWS.HD.uk"], ["IE1", "BBC.News.24.ie"], ["IE1", "BBC.News.ie"]], "aliases": ["BBC.NEWS.HD.uk"]},
    "BBC.One.Northern.Ireland.uk": {"display": "BBC One Northern Ireland", "sources": [["UK1", "BBC.One.NI.HD.uk"], ["IE1", "BBC1.HD.ie"]], "aliases": ["BBC.One.NI.HD.uk"]},
    "BBC.One.Scotland.uk": {"display": "BBC One Scotland", "sources": [["UK1", "BBC.One.ScotHD.uk"]], "aliases": ["BBC.One.ScotHD.uk"]},
    "BBC.One.Wales.uk": {"display": "BBC One Wales", "sources": [["UK1", "BBC.One.Wal.HD.uk"]], "aliases": ["BBC.One.Wal.HD.uk"]},
    "BBC.One.uk": {"display": "BBC One", "sources": [["UK1", "BBC.One.Lon.HD.uk"], ["UK1", "BBC.One.Y.and.L.HD.uk"], ["UK1", "BBC.One.NE.and.C.HD.uk"], ["UK1", "BBC.One.Yorks.HD.uk"], ["UK1", "BBC.One.E.Mid.HD.uk"], ["UK1", "BBC.One.N.West.HD.uk"], ["UK1", "BBC.One.CI.HD.uk"], ["UK1", "BBC.One.S.East.HD.uk"], ["UK1", "BBC.One.WM.HD.uk"], ["UK1", "BBC.One.Sth.HD.uk"], ["UK1", "BBC.One.West.HD.uk"], ["UK1", "BBC.One.EastHD.uk"], ["UK1", "BBC.One.S.West.HD.uk"]], "aliases": ["BBC.One.Lon.HD.uk", "BBC.One.Y.and.L.HD.uk", "BBC.One.NE.and.C.HD.uk", "BBC.One.Yorks.HD.uk", "BBC.One.E.Mid.HD.uk", "BBC.One.N.West.HD.uk", "BBC.One.CI.HD.uk", "BBC.One.S.East.HD.uk", "BBC.One.WM.HD.uk", "BBC.One.Sth.HD.uk", "BBC.One.West.HD.uk", "BBC.One.EastHD.uk", "BBC.One.S.West.HD.uk", "BBC.One.HD.uk"]},
    "BBC.Parliament.uk": {"display": "BBC Parliament", "sources": [["UK1", "BBC.Parliament.HD.uk"]], "aliases": ["BBC.Parliament.HD.uk"]},
    "BBC.Radio.1.uk": {"display": "BBC Radio 1", "sources": [["UK1", "BBC.R1.uk"]], "aliases": ["BBC.R1.uk"]},
    "BBC.Radio.1Xtra.uk": {"display": "BBC Radio 1Xtra", "sources": [["UK1", "BBC.R1X.uk"]], "aliases": ["BBC.R1X.uk"]},
    "BBC.Radio.2.uk": {"display": "BBC Radio 2", "sources": [["UK1", "BBC.R2.uk"]], "aliases": ["BBC.R2.uk"]},
    "BBC.Radio.3.uk": {"display": "BBC Radio 3", "sources": [["UK1", "BBC.R3.uk"]], "aliases": ["BBC.R3.uk"]},
    "BBC.Radio.4.Extra.uk": {"display": "BBC Radio 4 Extra", "sources": [["UK1", "BBC.R4.Ex.uk"]], "aliases": ["BBC.R4.Ex.uk"]},
    "BBC.Radio.4.uk": {"display": "BBC Radio 4", "sources": [["UK1", "BBC.R4.FM.uk"]], "aliases": ["BBC.R4.FM.uk"]},
    "BBC.Radio.5.Live.uk": {"display": "BBC Radio 5 Live", "sources": [["UK1", "BBC.R5L.uk"]], "aliases": ["BBC.R5L.uk"]},
    "BBC.Radio.5.Sports.Extra.uk": {"display": "BBC Radio 5 Sports Extra", "sources": [["UK1", "BBC.R5SX.uk"]], "aliases": ["BBC.R5SX.uk"]},
    "BBC.Radio.6.Music.uk": {"display": "BBC Radio 6 Music", "sources": [["UK1", "BBC.6.Music.uk"]], "aliases": []},
    "BBC.Radio.Bristol.uk": {"display": "BBC Radio Bristol", "sources": [["UK1", "BBC.Radio.Bristol.DAB.uk"], ["UK1", "BBC.Radio.Bristol.104.6FM.uk"], ["UK1", "BBC.Radio.Bristol.94.9FM.uk"]], "aliases": ["BBC.Radio.Bristol.DAB.uk", "BBC.Radio.Bristol.104.6FM.uk", "BBC.Radio.Bristol.94.9FM.uk"]},
    "BBC.Radio.Cymru.2.uk": {"display": "BBC Radio Cymru 2", "sources": [["UK1", "BBC.R.Cymru.2.uk"]], "aliases": ["BBC.R.Cymru.2.uk"]},
    "BBC.Radio.Cymru.uk": {"display": "BBC Radio Cymru", "sources": [["UK1", "BBC.R.Cymru.uk"]], "aliases": ["BBC.R.Cymru.uk"]},
    "BBC.Radio.Foyle.uk": {"display": "BBC Radio Foyle", "sources": [["UK1", "BBC.R.Foyle.uk"]], "aliases": ["BBC.R.Foyle.uk"]},
    "BBC.Radio.London.uk": {"display": "BBC Radio London", "sources": [["UK1", "BBC.RLondon.uk"]], "aliases": ["BBC.RLondon.uk"]},
    "BBC.Radio.Scotland.uk": {"display": "BBC Radio Scotland", "sources": [["UK1", "BBC.R.Scot..uk"]], "aliases": ["BBC.R.Scot..uk"]},
    "BBC.Radio.Sussex.uk": {"display": "BBC Radio Sussex", "sources": [["UK1", "BBC.Radio.Sussex.uk"]], "aliases": []},
    "BBC.Radio.Ulster.uk": {"display": "BBC Radio Ulster", "sources": [["UK1", "BBC.R.Ulster.uk"]], "aliases": ["BBC.R.Ulster.uk"]},
    "BBC.Radio.Wales.uk": {"display": "BBC Radio Wales", "sources": [["UK1", "BBC.R.Wales.uk"]], "aliases": ["BBC.R.Wales.uk"]},
    "BBC.Radio.nan.Gaidheal.uk": {"display": "BBC Radio nan Gàidheal", "sources": [["UK1", "BBC.R.n.Gael.uk"]], "aliases": ["BBC.R.n.Gael.uk"]},
    "BBC.Red.Button.1.uk": {"display": "BBC Red Button 1", "sources": [["UK1", "BBC.RB.1.HD.uk"]], "aliases": ["BBC.RB.1.HD.uk"]},
    "BBC.Scotland.uk": {"display": "BBC Scotland", "sources": [["UK1", "BBCScotlandHD.uk"]], "aliases": ["BBCScotlandHD.uk"]},
    "BBC.Three.uk": {"display": "BBC Three", "sources": [["UK1", "BBC.Three.HD.uk"]], "aliases": ["BBC.Three.HD.uk"]},
    "BBC.Two.Northern.Ireland.uk": {"display": "BBC Two Northern Ireland", "sources": [["UK1", "BBC.Two.NI.HD.uk"]], "aliases": ["BBC.Two.NI.HD.uk"]},
    "BBC.Two.Wales.uk": {"display": "BBC Two Wales", "sources": [["UK1", "BBC.Two.Wal.HD.uk"]], "aliases": ["BBC.Two.Wal.HD.uk"]},
    "BBC.Two.uk": {"display": "BBC Two", "sources": [["UK1", "BBC.Two.HD.uk"], ["IE1", "BBC.TWO.HD.ie"]], "aliases": ["BBC.Two.HD.uk"]},
    "BBC.World.Service.uk": {"display": "BBC World Service", "sources": [["UK1", "BBC.WS.uk"]], "aliases": ["BBC.WS.uk"]},
    "BFBS.Radio.uk": {"display": "BFBS Radio", "sources": [["UK1", "BFBS.Radio.uk"]], "aliases": []},
    "BabyTV.uk": {"display": "BabyTV", "sources": [["UK1", "BabyTV.uk"]], "aliases": []},
    "Best.Direct.uk": {"display": "Best Direct", "sources": [["UK1", "Best.Direct.uk"]], "aliases": []},
    "Blaze.uk": {"display": "Blaze", "sources": [["UK1", "BLAZE.uk"], ["IE1", "Blaze.ie"]], "aliases": ["BLAZE.uk"]},
    "Bloomberg.uk": {"display": "Bloomberg TV", "sources": [["UK1", "Bloomberg.HD.uk"], ["IE1", "Bloomberg.ie"]], "aliases": ["Bloomberg.HD.uk"]},
    "Boomerang.Plus1.uk": {"display": "Boomerang +1", "sources": [["UK1", "Boomerang+1.uk"]], "aliases": ["Boomerang+1.uk"]},
    "Boomerang.uk": {"display": "Boomerang", "sources": [["IE1", "Boomerang.ie"], ["UK1", "Boomerang.HD.uk"]], "aliases": ["Boomerang.HD.uk"]},
    "CBBC.uk": {"display": "CBBC", "sources": [["UK1", "CBBC.HD.uk"], ["IE1", "CBBC.ie"]], "aliases": ["CBBC.HD.uk"]},
    "CBeebies.uk": {"display": "CBeebies", "sources": [["UK1", "CBeebies.HD.uk"], ["IE1", "Cbeebies.ie"]], "aliases": ["CBeebies.HD.uk"]},
    "CHSTV.uk": {"display": "CHSTV", "sources": [["UK1", "CHSTV.uk"]], "aliases": []},
    "CNBC.uk": {"display": "CNBC", "sources": [["UK1", "CNBC.HD.uk"]], "aliases": ["CNBC.HD.uk"]},
    "CNN.uk": {"display": "CNN", "sources": [["UK1", "CNN.HD.uk"], ["IE1", "CNN.HD.ie"]], "aliases": ["CNN.HD.uk"]},
    "Capital.XTRA.uk": {"display": "Capital XTRA", "sources": [["UK1", "Capital.XTRA.uk"]], "aliases": []},
    "Capital.uk": {"display": "Capital", "sources": [["UK1", "Capital.uk"]], "aliases": []},
    "Cartoon.Network.Plus1.uk": {"display": "Cartoon Network +1", "sources": [["UK1", "CN+1.uk"]], "aliases": ["CN+1.uk"]},
    "Cartoon.Network.uk": {"display": "Cartoon Network", "sources": [["IE1", "Cartoon.Network.ie"], ["UK1", "Cartoon.Net.HD.uk"], ["UK1", "Cartoon.Netwrk.uk"]], "aliases": ["Cartoon.Net.HD.uk", "Cartoon.Netwrk.uk"]},
    "Cartoonito.uk": {"display": "Cartoonito", "sources": [["UK1", "Cartoonito.uk"], ["IE1", "Cartoonito.ie"]], "aliases": []},
    "Challenge.uk": {"display": "Challenge", "sources": [["UK1", "Challenge.uk"], ["IE1", "Challenge.ie"]], "aliases": []},
    "Channel.4.Plus1.uk": {"display": "Channel 4 +1", "sources": [["UK1", "Channel.4+1.uk"], ["IE1", "Channel.4.+1.ie"]], "aliases": ["Channel.4+1.uk"]},
    "Channel.4.uk": {"display": "Channel 4", "sources": [["UK1", "Channel.4.HD.uk"], ["IE1", "Channel.4.HD.ie"]], "aliases": ["Channel.4.HD.uk"]},
    "Channel.5.Plus.1.uk": {"display": "Channel 5 +1", "sources": [["UK1", "Channel.5+1.uk"]], "aliases": ["Channel.5+1.uk"]},
    "Channel.5.uk": {"display": "Channel 5", "sources": [["UK1", "Channel.5.HD.uk"]], "aliases": ["Channel.5.HD.uk"]},
    "Channels.24.uk": {"display": "Channels 24", "sources": [["UK1", "Channels.24.uk"]], "aliases": []},
    "Classic.FM.uk": {"display": "Classic FM", "sources": [["UK1", "Classic.FM.uk"]], "aliases": []},
    "Clubland.TV.uk": {"display": "Clubland TV", "sources": [["UK1", "Clubland.TV.uk"]], "aliases": []},
    "Colors.Cineplex.uk": {"display": "Colors Cineplex", "sources": [["UK1", "ColorsCineplex.uk"]], "aliases": ["ColorsCineplex.uk"]},
    "Colors.Gujarati.uk": {"display": "Colors Gujarati", "sources": [["UK1", "ColorsGujarati.uk"]], "aliases": ["ColorsGujarati.uk"]},
    "Colors.Rishtey.uk": {"display": "Colors Rishtey", "sources": [["UK1", "ColorsRishtey.uk"]], "aliases": ["ColorsRishtey.uk"]},
    "Colors.uk": {"display": "Colors", "sources": [["UK1", "COLORS.HD.uk"]], "aliases": ["COLORS.HD.uk"]},
    "Comedy.Central.Plus1.uk": {"display": "Comedy Central +1", "sources": [["UK1", "ComedyCent+1.uk"]], "aliases": ["ComedyCent+1.uk"]},
    "Comedy.Central.uk": {"display": "Comedy Central", "sources": [["UK1", "ComedyCentHD.uk"], ["UK1", "ComedyCentral.uk"], ["IE1", "Comedy.HD.ie"], ["IE1", "Comedy.ie"]], "aliases": ["ComedyCentHD.uk", "ComedyCentral.uk"]},
    "Comedy.Xtra.uk": {"display": "Comedy Xtra", "sources": [["UK1", "ComedyXtra.uk"], ["IE1", "Comedy.Extra.ie"]], "aliases": ["ComedyXtra.uk"]},
    "Crime.Investigation.Plus1.uk": {"display": "Crime & Investigation +1", "sources": [["UK1", "Crime+Inv+1.uk"]], "aliases": ["Crime+Inv+1.uk"]},
    "Crime.Investigation.uk": {"display": "Crime & Investigation", "sources": [["UK1", "Crime+Inv.HD.uk"], ["IE1", "Crime.&.Investigation.HD.ie"]], "aliases": ["Crime+Inv.HD.uk"]},
    "Cruise1st.tv.uk": {"display": "Cruise1st.tv", "sources": [["UK1", "Cruise1st.tv.uk"]], "aliases": []},
    "DMAX.Plus1.uk": {"display": "DMAX +1", "sources": [["UK1", "DMAX+1.uk"]], "aliases": ["DMAX+1.uk"]},
    "DMAX.uk": {"display": "DMAX", "sources": [["UK1", "DMAX.uk"], ["IE1", "DMAX.ie"]], "aliases": []},
    "Dave.Ja.Vu.uk": {"display": "U&Dave ja vu", "sources": [["UK1", "U.and.Dave.ja.vu.uk"]], "aliases": ["U.and.Dave.ja.vu.uk"]},
    "Dave.uk": {"display": "U&Dave", "sources": [["UK1", "U.and.Dave.HD.uk"], ["IE1", "U&Dave.HD.ie"]], "aliases": ["U.and.Dave.HD.uk", "U.and.Dave.uk"]},
    "Daystar.uk": {"display": "Daystar", "sources": [["UK1", "DAYSTAR.HD.uk"]], "aliases": ["DAYSTAR.HD.uk"]},
    "Deen.TV.uk": {"display": "Deen TV", "sources": [["UK1", "Deen.TV.uk"]], "aliases": []},
    "Discovery.History.Plus1.uk": {"display": "Discovery History +1", "sources": [["UK1", "Disc.History+1.uk"]], "aliases": ["Disc.History+1.uk"]},
    "Discovery.History.uk": {"display": "Discovery History", "sources": [["UK1", "Disc.History.uk"], ["IE1", "Discovery.History.ie"]], "aliases": ["Disc.History.uk"]},
    "Discovery.Plus1.uk": {"display": "Discovery +1", "sources": [["UK1", "Discovery+1.uk"]], "aliases": ["Discovery+1.uk"]},
    "Discovery.Science.Plus1.uk": {"display": "Discovery Science +1", "sources": [["UK1", "Disc.Sci+1.uk"]], "aliases": ["Disc.Sci+1.uk"]},
    "Discovery.Science.uk": {"display": "Discovery Science", "sources": [["UK1", "Disc.Science.uk"], ["IE1", "Discovery.Science.ie"]], "aliases": ["Disc.Science.uk"]},
    "Discovery.Turbo.Plus1.uk": {"display": "Discovery Turbo +1", "sources": [["UK1", "Disc.Turbo+1.uk"]], "aliases": ["Disc.Turbo+1.uk"]},
    "Discovery.Turbo.uk": {"display": "Discovery Turbo", "sources": [["UK1", "Disc.Turbo.uk"], ["IE1", "Discovery.Turbo.ie"]], "aliases": ["Disc.Turbo.uk"]},
    "Discovery.uk": {"display": "Discovery Channel", "sources": [["UK1", "Discovery.HD.uk"], ["IE1", "Discovery.HD.ie"], ["IE1", "Discovery.ie"]], "aliases": ["Discovery.HD.uk"]},
    "Disney.Junior.uk": {"display": "Disney Junior", "sources": [["UK1", "Disney.Jr.HD.uk"]], "aliases": ["Disney.Jr.HD.uk"]},
    "Drama.Plus1.uk": {"display": "U&Drama +1", "sources": [["UK1", "U.and.Drama+1.uk"], ["UK1", "U.and.Drama.+1.uk"]], "aliases": ["U.and.Drama+1.uk", "U.and.Drama.+1.uk"]},
    "Drama.uk": {"display": "U&Drama", "sources": [["UK1", "U.and.Drama.uk"]], "aliases": ["U.and.Drama.uk"]},
    "E4.Extra.uk": {"display": "E4 Extra", "sources": [["UK1", "E4.Extra.uk"], ["IE1", "E4.Extra.ie"]], "aliases": []},
    "E4.Plus1.uk": {"display": "E4 +1", "sources": [["UK1", "E4+1.uk"], ["IE1", "E4+1.ie"]], "aliases": ["E4+1.uk"]},
    "E4.uk": {"display": "E4", "sources": [["UK1", "E4.HD.uk"], ["IE1", "E4.HD.ie"], ["IE1", "E4.ie"]], "aliases": ["E4.HD.uk"]},
    "EWTN.uk": {"display": "EWTN", "sources": [["UK1", "EWTN.Catholic.uk"]], "aliases": ["EWTN.Catholic.uk"]},
    "Eden.Plus1.uk": {"display": "U&Eden +1", "sources": [["UK1", "U.and.Eden+1.uk"]], "aliases": ["U.and.Eden+1.uk"]},
    "Eden.uk": {"display": "U&Eden", "sources": [["UK1", "U.and.Eden.uk"]], "aliases": ["U.and.Eden.uk"]},
    "Eman.Channel.uk": {"display": "Eman Channel", "sources": [["UK1", "Eman.Channel.uk"]], "aliases": []},
    "Euronews.uk": {"display": "Euronews", "sources": [["UK1", "Euronews.uk"], ["IE1", "Euronews.ie"]], "aliases": []},
    "Faith.World.TV.uk": {"display": "Faith World TV", "sources": [["UK1", "Faith.World.TV.uk"]], "aliases": []},
    "Film4.Plus1.uk": {"display": "Film4 +1", "sources": [["UK1", "Film4+1.uk"], ["IE1", "FILMFOUR.+1.ie"]], "aliases": ["Film4+1.uk"]},
    "Film4.uk": {"display": "Film4", "sources": [["UK1", "Film4.HD.uk"], ["IE1", "Film4.HD.ie"], ["IE1", "Film.Four.ie"]], "aliases": ["Film4.HD.uk"]},
    "Food.Network.Plus1.uk": {"display": "Food Network +1", "sources": [["UK1", "Food.Netwrk+1.uk"]], "aliases": ["Food.Netwrk+1.uk"]},
    "Food.Network.uk": {"display": "Food Network", "sources": [["UK1", "Food.Network.uk"], ["IE1", "Food.Network.ie"]], "aliases": []},
    "France.24.uk": {"display": "France 24", "sources": [["UK1", "FRANCE.24.HD.uk"]], "aliases": ["FRANCE.24.HD.uk"]},
    "GB.News.uk": {"display": "GB News", "sources": [["UK1", "GB.News.HD.uk"]], "aliases": ["GB.News.HD.uk"]},
    "GEO.News.uk": {"display": "GEO News", "sources": [["UK1", "GEO.News.uk"]], "aliases": []},
    "GEO.TV.uk": {"display": "GEO TV", "sources": [["UK1", "GEO.TV.uk"]], "aliases": []},
    "GOD.Channel.uk": {"display": "GOD Channel", "sources": [["UK1", "GOD.Channel.uk"], ["IE1", "The.God.Channel.ie"]], "aliases": []},
    "Gold.Plus1.uk": {"display": "U&Gold +1", "sources": [["UK1", "U.and.GOLD+1.uk"], ["IE1", "U&Gold.+1.ie"]], "aliases": ["U.and.GOLD+1.uk"]},
    "Gold.Radio.uk": {"display": "Gold Radio", "sources": [["UK1", "U.and.Gold.uk"]], "aliases": ["U.and.Gold.uk"]},
    "Gold.uk": {"display": "U&Gold", "sources": [["UK1", "U.and.GOLD.HD.uk"], ["IE1", "U&Gold.HD.ie"]], "aliases": ["U.and.GOLD.HD.uk", "U.and.GOLD.uk"]},
    "Good.News.TV.uk": {"display": "Good News TV", "sources": [["UK1", "Good.News.TV.uk"]], "aliases": []},
    "Great.Action.Plus1.uk": {"display": "GREAT! Action +1", "sources": [["UK1", "GREAT!action+1.uk"]], "aliases": ["GREAT!action+1.uk"]},
    "Great.Action.uk": {"display": "GREAT! Action", "sources": [["UK1", "GREAT!.action.uk"]], "aliases": ["GREAT!.action.uk"]},
    "Great.Movies.Plus1.uk": {"display": "GREAT! Movies +1", "sources": [["UK1", "GREAT!.movies+1.uk"]], "aliases": ["GREAT!.movies+1.uk"]},
    "Great.Movies.uk": {"display": "GREAT! Movies", "sources": [["UK1", "GREAT!.movies.uk"]], "aliases": ["GREAT!.movies.uk"]},
    "Great.Romance.Plus1.uk": {"display": "GREAT! Romance +1", "sources": [["UK1", "G!.romance+1.uk"]], "aliases": ["G!.romance+1.uk"]},
    "Great.Romance.uk": {"display": "GREAT! Romance", "sources": [["UK1", "GREAT!.romance.uk"]], "aliases": ["GREAT!.romance.uk"]},
    "Great.TV.Plus1.uk": {"display": "GREAT! TV +1", "sources": [["UK1", "GREAT!.tv+1.uk"]], "aliases": ["GREAT!.tv+1.uk"]},
    "Great.TV.uk": {"display": "GREAT! TV", "sources": [["UK1", "GREAT!.tv.uk"]], "aliases": ["GREAT!.tv.uk"]},
    "Greatest.Hits.Radio.West.Sussex.uk": {"display": "Greatest Hits Radio (West Sussex)", "sources": [["UK1", "Greatest.Hits.Radio.(West.Sussex).uk"]], "aliases": ["Greatest.Hits.Radio.(West.Sussex).uk"]},
    "Greatest.Hits.uk": {"display": "Greatest Hits", "sources": [["UK1", "Greatest.Hits.uk"]], "aliases": []},
    "HUM.Europe.uk": {"display": "HUM EUROPE", "sources": [["UK1", "HUM.EUROPE.uk"]], "aliases": ["HUM.EUROPE.uk"]},
    "HUM.Masala.uk": {"display": "HUM Masala", "sources": [["UK1", "HUM.Masala.uk"]], "aliases": []},
    "Heart.80s.uk": {"display": "Heart 80s", "sources": [["UK1", "Heart.80s.uk"]], "aliases": []},
    "Heart.90s.uk": {"display": "Heart 90s", "sources": [["UK1", "Heart.90s.uk"]], "aliases": []},
    "Heart.Dance.uk": {"display": "Heart Dance", "sources": [["UK1", "Heart.Dance.uk"]], "aliases": []},
    "Heart.Sussex.uk": {"display": "Heart Sussex", "sources": [["UK1", "Heart.Sussex.uk"]], "aliases": []},
    "Heart.uk": {"display": "Heart", "sources": [["UK1", "Heart.uk"]], "aliases": []},
    "High.Street.TV.1.uk": {"display": "High Street TV 1", "sources": [["UK1", "High.Street.TV.1.uk"]], "aliases": []},
    "High.Street.TV.2.uk": {"display": "High Street TV 2", "sources": [["UK1", "High.Street.TV.2.uk"]], "aliases": []},
    "High.Street.TV.3.uk": {"display": "High Street TV 3", "sources": [["UK1", "High.Street.TV.3.uk"]], "aliases": []},
    "High.Street.TV.4.uk": {"display": "High Street TV 4", "sources": [["UK1", "High.Street.TV.4.uk"]], "aliases": []},
    "ID.Plus.1.uk": {"display": "ID +1", "sources": [["UK1", "ID+1.uk"]], "aliases": ["ID+1.uk"]},
    "ID.uk": {"display": "ID", "sources": [["UK1", "ID.uk"], ["IE1", "ID.ie"]], "aliases": []},
    "IQRA.Bangla.uk": {"display": "IQRA BANGLA", "sources": [["UK1", "IQRA.BANGLA.uk"]], "aliases": ["IQRA.BANGLA.uk"]},
    "IQRA.TV.uk": {"display": "IQRA TV", "sources": [["UK1", "IQRA.TV.uk"]], "aliases": []},
    "ITV.Quiz.uk": {"display": "ITV Quiz", "sources": [["UK1", "ITV.Quiz.uk"]], "aliases": []},
    "ITV1.Plus1.uk": {"display": "ITV1 +1", "sources": [["UK1", "ITV1+1.uk"]], "aliases": ["ITV1+1.uk"]},
    "ITV1.uk": {"display": "ITV1", "sources": [["UK1", "ITV1.HD.uk"]], "aliases": ["ITV1.HD.uk"]},
    "ITV2.Plus1.uk": {"display": "ITV2 +1", "sources": [["UK1", "ITV2+1.uk"]], "aliases": ["ITV2+1.uk"]},
    "ITV2.uk": {"display": "ITV2", "sources": [["UK1", "ITV2.HD.uk"]], "aliases": ["ITV2.HD.uk"]},
    "ITV3.Plus1.uk": {"display": "ITV3 +1", "sources": [["UK1", "ITV3+1.uk"]], "aliases": ["ITV3+1.uk"]},
    "ITV3.uk": {"display": "ITV3", "sources": [["UK1", "ITV3.HD.uk"]], "aliases": ["ITV3.HD.uk"]},
    "ITV4.Plus1.uk": {"display": "ITV4 +1", "sources": [["UK1", "ITV4+1.uk"]], "aliases": ["ITV4+1.uk"]},
    "ITV4.uk": {"display": "ITV4", "sources": [["UK1", "ITV4.HD.uk"]], "aliases": ["ITV4.HD.uk"]},
    "Islam.Channel.Urdu.uk": {"display": "Islam Channel Urdu", "sources": [["UK1", "Islam.Ch.Urdu.uk"]], "aliases": ["Islam.Ch.Urdu.uk"]},
    "Islam.Channel.uk": {"display": "Islam Channel", "sources": [["UK1", "Islam.Channel.uk"]], "aliases": []},
    "Islam.TV.uk": {"display": "Islam TV", "sources": [["UK1", "Islam.TV.uk"]], "aliases": []},
    "Jewellery.Maker.uk": {"display": "Jewellery Maker", "sources": [["UK1", "JewelleryMaker.uk"]], "aliases": ["JewelleryMaker.uk"]},
    "KTV.uk": {"display": "KTV", "sources": [["UK1", "KTV.uk"]], "aliases": []},
    "Kanshi.TV.uk": {"display": "Kanshi TV", "sources": [["UK1", "Kanshi.TV.uk"]], "aliases": []},
    "LBC.News.uk": {"display": "LBC News", "sources": [["UK1", "LBC.News.uk"]], "aliases": []},
    "LBC.uk": {"display": "LBC", "sources": [["UK1", "LBC.uk"]], "aliases": []},
    "LFCTV.uk": {"display": "LFCTV", "sources": [["UK1", "LFCTV.HD.uk"]], "aliases": ["LFCTV.HD.uk"]},
    "Legend.Xtra.Plus1.uk": {"display": "Legend Xtra +1", "sources": [["UK1", "Legend.Xtra+1.uk"]], "aliases": ["Legend.Xtra+1.uk"]},
    "Legend.Xtra.uk": {"display": "Legend Xtra", "sources": [["UK1", "Legend.Xtra.uk"], ["IE1", "Legend.Xtra.ie"]], "aliases": []},
    "Legend.uk": {"display": "Legend", "sources": [["UK1", "Legend.uk"], ["UK1", "CBS.Justice.uk"], ["IE1", "Legend.ie"]], "aliases": ["CBS.Justice.uk"]},
    "Live.360.uk": {"display": "Live 360", "sources": [["UK1", "Live.360.uk"]], "aliases": []},
    "LoveWorld.uk": {"display": "LoveWorld", "sources": [["UK1", "LoveWorld.HD.uk"]], "aliases": ["LoveWorld.HD.uk"]},
    "MATV.National.uk": {"display": "MATV National", "sources": [["UK1", "MATV.National.uk"]], "aliases": []},
    "MTV.uk": {"display": "MTV", "sources": [["UK1", "MTV.HD.uk"], ["IE1", "MTV.ie"]], "aliases": ["MTV.HD.uk"]},
    "MUTV.uk": {"display": "MUTV", "sources": [["UK1", "MUTV.HD.uk"], ["IE1", "MUTV.ie"]], "aliases": ["MUTV.HD.uk"]},
    "Madani.Channel.uk": {"display": "Madani Channel", "sources": [["UK1", "Madani.Chnl.uk"]], "aliases": ["Madani.Chnl.uk"]},
    "More.Radio.Mid.Sussex.uk": {"display": "More Radio Mid Sussex", "sources": [["UK1", "More.Radio.Mid.Sussex.uk"]], "aliases": []},
    "More4.Plus1.uk": {"display": "More4 +1", "sources": [["UK1", "More4+1.uk"], ["IE1", "More4+1.ie"]], "aliases": ["More4+1.uk"]},
    "More4.uk": {"display": "More4", "sources": [["UK1", "More4.HD.uk"], ["IE1", "More4.HD.ie"], ["IE1", "More4.ie"]], "aliases": ["More4.HD.uk"]},
    "Movies.24.uk": {"display": "Movies24+", "sources": [["UK1", "Movies24+.uk"], ["UK1", "Movies24.uk"]], "aliases": ["Movies24+.uk"]},
    "NDTV.24x7.uk": {"display": "NDTV 24x7", "sources": [["UK1", "NDTV.24x7.uk"]], "aliases": []},
    "NHK.World.uk": {"display": "NHK World-Japan", "sources": [["UK1", "NHK.World.HD.uk"]], "aliases": ["NHK.World.HD.uk"]},
    "NOW.70s.uk": {"display": "NOW 70s", "sources": [["UK1", "NOW.70s.uk"]], "aliases": []},
    "NOW.80s.uk": {"display": "NOW 80s", "sources": [["UK1", "NOW.80s.uk"]], "aliases": []},
    "NOW.90s.uk": {"display": "NOW 90s", "sources": [["UK1", "NOW.90s.uk"]], "aliases": []},
    "NOW.90s00s.uk": {"display": "NOW 90s00s", "sources": [["UK1", "NOW.90s00s.uk"]], "aliases": []},
    "NOW.Rock.uk": {"display": "Now Rock", "sources": [["UK1", "Now.Rock.uk"]], "aliases": ["Now.Rock.uk"]},
    "NTV.uk": {"display": "NTV", "sources": [["UK1", "NTV.uk"]], "aliases": []},
    "Nat.Geo.Wild.uk": {"display": "National Geographic Wild", "sources": [["UK1", "NatGeoWild.HD.uk"], ["UK1", "Nat.Geo.Wild.uk"], ["IE1", "Nat.Geo.Wild.HD.ie"], ["IE1", "Nat.Geo.Wild.ie"]], "aliases": ["NatGeoWild.HD.uk"]},
    "National.Geographic.uk": {"display": "National Geographic", "sources": [["UK1", "Nat.Geo.HD.uk"], ["IE1", "National.Geographic.HD.ie"], ["IE1", "National.Geographic.ie"]], "aliases": ["Nat.Geo.HD.uk", "Nat.Geo.uk"]},
    "New.Vision.TV.uk": {"display": "New Vision TV", "sources": [["UK1", "New.Vision.TV.uk"]], "aliases": []},
    "Nick.Jr.Plus1.uk": {"display": "Nick Jr. +1", "sources": [["UK1", "Nick.Jr+1.uk"]], "aliases": ["Nick.Jr+1.uk"]},
    "Nick.Jr.Too.uk": {"display": "Nick Jr. Too", "sources": [["UK1", "Nick.Jr..Too.uk"]], "aliases": ["Nick.Jr..Too.uk"]},
    "Nick.Jr.uk": {"display": "Nick Jr.", "sources": [["UK1", "Nick.Jr..HD.uk"], ["IE1", "Nick.Junior.ie"]], "aliases": ["Nick.Jr..HD.uk"]},
    "Nickelodeon.Plus1.uk": {"display": "Nickelodeon +1", "sources": [["UK1", "Nickelodeon+1.uk"]], "aliases": ["Nickelodeon+1.uk"]},
    "Nickelodeon.uk": {"display": "Nickelodeon", "sources": [["UK1", "NickelodeonHD.uk"], ["IE1", "Nickelodeon.HD.ie"]], "aliases": ["NickelodeonHD.uk"]},
    "Nicktoons.uk": {"display": "Nicktoons", "sources": [["UK1", "Nicktoons.uk"], ["IE1", "Nick.Toons.ie"]], "aliases": []},
    "Noor.TV.uk": {"display": "Noor TV", "sources": [["UK1", "Noor.TV.uk"]], "aliases": []},
    "PBS.America.uk": {"display": "PBS America", "sources": [["UK1", "PBS.America.uk"]], "aliases": []},
    "PCNE.Chinese.uk": {"display": "PCNE Chinese", "sources": [["UK1", "PCNE.Chinese.HD.uk"]], "aliases": ["PCNE.Chinese.HD.uk"]},
    "PTC.Punjabi.uk": {"display": "PTC Punjabi", "sources": [["UK1", "PTC.PUNJABI.uk"]], "aliases": ["PTC.PUNJABI.uk"]},
    "Panjab.Radio.uk": {"display": "Panjab Radio", "sources": [["UK1", "Panjab.Radio.uk"]], "aliases": []},
    "Pitaara.uk": {"display": "Pitaara", "sources": [["UK1", "Pitaara..uk"]], "aliases": ["Pitaara..uk"]},
    "Politics.Punjab.uk": {"display": "Politics Punjab", "sources": [["UK1", "POLITICSPUNJAB.uk"]], "aliases": ["POLITICSPUNJAB.uk"]},
    "Premier.Sports.1.uk": {"display": "Premier Sports 1", "sources": [["UK1", "Premier.Sports.1.HD.uk"]], "aliases": ["Premier.Sports.1.HD.uk"]},
    "Premier.Sports.2.uk": {"display": "Premier Sports 2", "sources": [["UK1", "Premier.Sports.2.HD.uk"]], "aliases": ["Premier.Sports.2.HD.uk"]},
    "QVC.Beauty.uk": {"display": "QVC Beauty", "sources": [["UK1", "QVC.Beauty.uk"]], "aliases": []},
    "QVC.Extra.uk": {"display": "QVC Extra", "sources": [["UK1", "QVC.Extra.uk"]], "aliases": []},
    "QVC.Style.uk": {"display": "QVC Style", "sources": [["UK1", "QVC.Style.HD.uk"]], "aliases": ["QVC.Style.HD.uk"]},
    "QVC.uk": {"display": "QVC", "sources": [["UK1", "QVC.HD.uk"], ["IE1", "QVC.ie"]], "aliases": ["QVC.HD.uk"]},
    "Quest.Plus1.uk": {"display": "Quest +1", "sources": [["UK1", "QUEST+1.uk"]], "aliases": ["QUEST+1.uk"]},
    "Quest.Red.Plus1.uk": {"display": "Quest Red +1", "sources": [["UK1", "Quest.Red+1.uk"]], "aliases": ["Quest.Red+1.uk"]},
    "Quest.Red.uk": {"display": "Quest Red", "sources": [["UK1", "Quest.Red.uk"], ["IE1", "Quest.Red.ie"]], "aliases": []},
    "Quest.uk": {"display": "Quest", "sources": [["UK1", "QUEST.HD.uk"], ["IE1", "Discovery.Quest.HD.ie"]], "aliases": ["QUEST.HD.uk"]},
    "RTE.2FM.uk": {"display": "RTÉ 2FM", "sources": [["UK1", "RTÉ.2FM.uk"]], "aliases": ["RTÉ.2FM.uk"]},
    "RTE.Lyric.FM.uk": {"display": "RTÉ Lyric fm", "sources": [["UK1", "RTÉ.Lyric.fm.uk"]], "aliases": ["RTÉ.Lyric.fm.uk"]},
    "RTE.Radio.1.uk": {"display": "RTÉ Radio 1", "sources": [["UK1", "RTÉ.Radio.1.uk"]], "aliases": ["RTÉ.Radio.1.uk"]},
    "RTE.RnaG.uk": {"display": "RTÉ Raidió na Gaeltachta", "sources": [["UK1", "RTÉ.R.na.G.uk"]], "aliases": ["RTÉ.R.na.G.uk"]},
    "Racing.TV.uk": {"display": "Racing TV", "sources": [["UK1", "Racing.TV.HD.uk"], ["IE1", "Racing.UK.ie"]], "aliases": ["Racing.TV.HD.uk"]},
    "Radio.X.uk": {"display": "Radio X", "sources": [["UK1", "Radio.X.uk"]], "aliases": []},
    "Really.uk": {"display": "Really", "sources": [["UK1", "Really.uk"], ["IE1", "Really.ie"]], "aliases": []},
    "Revelation.uk": {"display": "Revelation", "sources": [["UK1", "revelation.uk"]], "aliases": ["revelation.uk"]},
    "Rewind.TV.uk": {"display": "Rewind TV", "sources": [["UK1", "Rewind.TV.uk"]], "aliases": []},
    "S4C.uk": {"display": "S4C", "sources": [["UK1", "S4C.HD.uk"]], "aliases": ["S4C.HD.uk"]},
    "STV.Plus.1.uk": {"display": "STV +1", "sources": [["UK1", "STV.Central.+1.uk"], ["UK1", "STV.North.+1.uk"]], "aliases": ["STV.Central.+1.uk", "STV.North.+1.uk"]},
    "STV.uk": {"display": "STV", "sources": [["UK1", "STV.HD.uk"], ["UK1", "STV.Central.uk"], ["UK1", "STV.North.uk"]], "aliases": ["STV.HD.uk", "STV.Central.uk", "STV.North.uk"]},
    "Sangat.uk": {"display": "Sangat", "sources": [["UK1", "Sangat.uk"]], "aliases": []},
    "Sanskar.uk": {"display": "Sanskar", "sources": [["UK1", "Sanskar.uk"]], "aliases": []},
    "Sikh.Channel.uk": {"display": "Sikh Channel", "sources": [["UK1", "Sikh.Channel.uk"]], "aliases": []},
    "Sky.Arts.uk": {"display": "Sky Arts", "sources": [["UK1", "Sky.Arts.HD.uk"], ["IE1", "Sky.Arts.HD.ie"], ["IE1", "Sky.Arts.ie"]], "aliases": ["Sky.Arts.HD.uk"]},
    "Sky.Atlantic.uk": {"display": "Sky Atlantic", "sources": [["UK1", "Sky.Atlantic.HD.uk"]], "aliases": ["Sky.Atlantic.HD.uk"]},
    "Sky.Cinema.Action.uk": {"display": "Sky Cinema Action", "sources": [["UK1", "Sky.Action.HD.uk"], ["UK1", "Sky.Action.uk"], ["IE1", "Sky.Action.HD.ie"], ["IE1", "Sky.Action.ie"]], "aliases": ["Sky.Action.HD.uk", "Sky.Action.uk"]},
    "Sky.Cinema.Comedy.uk": {"display": "Sky Cinema Comedy", "sources": [["IE1", "Sky.Cinema.Comedy.HD.ie"], ["IE1", "Sky.Cinema.Comedy.ie"], ["UK1", "Sky.Cinema.Comedy.uk"]], "aliases": []},
    "Sky.Cinema.Disney.uk": {"display": "Sky Cinema Disney", "sources": [["UK1", "Disney+CineHD.uk"]], "aliases": ["Disney+CineHD.uk"]},
    "Sky.Cinema.Drama.uk": {"display": "Sky Cinema Drama", "sources": [["UK1", "Sky.Drama.HD.uk"], ["IE1", "Sky.Drama.HD.ie"], ["IE1", "Sky.Drama.ie"]], "aliases": ["Sky.Drama.HD.uk"]},
    "Sky.Cinema.Family.uk": {"display": "Sky Cinema Family", "sources": [["UK1", "Sky.Family.HD.uk"], ["UK1", "SkyAdventureHD.uk"], ["UK1", "Sky.Adventure.uk"], ["IE1", "Sky.Family.HD.ie"], ["IE1", "Sky.Family.ie"]], "aliases": ["Sky.Family.HD.uk", "SkyAdventureHD.uk", "Sky.Adventure.uk", "Sky.Cinema.Adventure.uk"]},
    "Sky.Cinema.Greats.uk": {"display": "Sky Cinema Greats", "sources": [["UK1", "Sky.Greats.HD.uk"], ["UK1", "Sky.Greats.uk"], ["IE1", "Sky.Greats.HD.ie"], ["IE1", "Sky.Greats.ie"]], "aliases": ["Sky.Greats.HD.uk", "Sky.Greats.uk"]},
    "Sky.Cinema.Hits.uk": {"display": "Sky Cinema Hits", "sources": [["UK1", "Sky.Cinema.Hits.HD.uk"], ["UK1", "SkyMegaHitsHD.uk"], ["UK1", "Spider-Man.HD.uk"], ["IE1", "Sky.Hits.HD.ie"], ["IE1", "Sky.Hits.ie"]], "aliases": ["Sky.Cinema.Hits.HD.uk", "SkyMegaHitsHD.uk", "Spider-Man.HD.uk", "Sky.Cinema.Mega.Hits.uk", "Sky.Cinema.Spider-Man.uk"]},
    "Sky.Cinema.Horror.uk": {"display": "Sky Cinema Horror", "sources": [["UK1", "Sky.ScFi/HorHD.uk"], ["IE1", "Sky.Horror.HD.ie"], ["IE1", "Sky.Horror.ie"]], "aliases": ["Sky.ScFi/HorHD.uk", "Sky.Cinema.Sci-Fi.Horror.uk"]},
    "Sky.Cinema.Premiere.uk": {"display": "Sky Cinema Premiere", "sources": [["UK1", "SkyPremiereHD.uk"], ["UK1", "Sky.Premiere.uk"], ["IE1", "Sky.Premiere.HD.ie"], ["IE1", "Sky.Premiere.ie"]], "aliases": ["SkyPremiereHD.uk", "Sky.Premiere.uk"]},
    "Sky.Cinema.Select.uk": {"display": "Sky Cinema Select", "sources": [["UK1", "Sky.Cinema.Select.uk"], ["UK1", "EasterEpicsHD.uk"], ["UK1", "SkyValentineHD.uk"], ["UK1", "Sky.Valentine.uk"], ["IE1", "Sky.Select.HD.ie"], ["IE1", "Sky.Select.ie"]], "aliases": ["EasterEpicsHD.uk", "SkyValentineHD.uk", "Sky.Valentine.uk", "Sky.Cinema.Easter.Epics.uk", "Sky.Cinema.Valentine.uk"]},
    "Sky.Cinema.Thriller.uk": {"display": "Sky Cinema Thriller", "sources": [["UK1", "Sky.Thriller.HD.uk"], ["IE1", "Sky.Thriller.HD.ie"], ["IE1", "Sky.Thriller.ie"]], "aliases": ["Sky.Thriller.HD.uk"]},
    "Sky.Comedy.uk": {"display": "Sky Comedy", "sources": [["IE1", "Sky.Comedy.HD.ie"], ["IE1", "Sky.Comedy.ie"], ["UK1", "Sky.Comedy.HD.uk"]], "aliases": ["Sky.Comedy.HD.uk"]},
    "Sky.Crime.uk": {"display": "Sky Crime", "sources": [["UK1", "Sky.Crime.HD.uk"], ["IE1", "Sky.Crime.HD.ie"], ["IE1", "Sky.Crime.ie"]], "aliases": ["Sky.Crime.HD.uk"]},
    "Sky.Documentaries.uk": {"display": "Sky Documentaries", "sources": [["IE1", "Sky.Documentaries.HD.ie"], ["IE1", "Sky.Documentaries.ie"], ["UK1", "Sky.Documentaries.HD.uk"]], "aliases": ["Sky.Documentaries.HD.uk"]},
    "Sky.History.2.uk": {"display": "Sky History 2", "sources": [["UK1", "SkyHistory2HD.uk"], ["UK1", "Sky.History2.uk"], ["IE1", "Sky.History.2.ie"]], "aliases": ["SkyHistory2HD.uk", "Sky.History2.uk"]},
    "Sky.History.uk": {"display": "Sky History", "sources": [["UK1", "Sky.HistoryHD.uk"], ["IE1", "Sky.History.HD.ie"], ["IE1", "Sky.History.ie"]], "aliases": ["Sky.HistoryHD.uk"]},
    "Sky.Kids.uk": {"display": "Sky Kids", "sources": [["UK1", "Sky.Kids.HD.uk"]], "aliases": ["Sky.Kids.HD.uk"]},
    "Sky.Mix.uk": {"display": "Sky Mix", "sources": [["IE1", "Sky.Mix.HD.ie"], ["UK1", "Sky.Mix.HD.uk"]], "aliases": ["Sky.Mix.HD.uk"]},
    "Sky.Nature.uk": {"display": "Sky Nature", "sources": [["IE1", "Sky.Nature.HD.ie"], ["IE1", "Sky.Nature.ie"], ["UK1", "Sky.Nature.HD.uk"]], "aliases": ["Sky.Nature.HD.uk"]},
    "Sky.News.Arabia.uk": {"display": "Sky News Arabia", "sources": [["UK1", "SkyNewsArabia.uk"]], "aliases": ["SkyNewsArabia.uk"]},
    "Sky.News.uk": {"display": "Sky News", "sources": [["UK1", "Sky.News.HD.uk"], ["IE1", "Sky.News.HD.ie"], ["IE1", "Sky.News.ie"]], "aliases": ["Sky.News.HD.uk"]},
    "Sky.One.uk": {"display": "Sky Showcase", "sources": [["UK1", "Sky.One.HD.uk"], ["IE1", "SKY.One.HD.ie"], ["IE1", "SKY.One.ie"]], "aliases": ["Sky.One.HD.uk", "Sky.Showcase.uk"]},
    "Sky.Sci.Fi.uk": {"display": "Sky Sci-Fi", "sources": [["IE1", "Sky.Sci-Fi.HD.ie"], ["IE1", "Sky.Sci-Fi.ie"], ["UK1", "Sky.Sci-Fi.HD.uk"]], "aliases": ["Sky.Sci-Fi.HD.uk"]},
    "Sky.Sports.Action.uk": {"display": "Sky Sports Action", "sources": [["UK1", "SkySp.ActionHD.uk"], ["UK1", "SkySp.Action.uk"], ["IE1", "Sky.Sports.Action.HD.ie"], ["IE1", "Sky.Sports.Action.ie"]], "aliases": ["SkySp.ActionHD.uk", "SkySp.Action.uk"]},
    "Sky.Sports.Cricket.uk": {"display": "Sky Sports Cricket", "sources": [["UK1", "SkySpCricket.HD.uk"], ["UK1", "SkySp.Cricket.uk"], ["IE1", "Sky.Sports.Cricket.HD.ie"], ["IE1", "Sky.Sports.Cricket.ie"]], "aliases": ["SkySpCricket.HD.uk", "SkySp.Cricket.uk"]},
    "Sky.Sports.F1.uk": {"display": "Sky Sports F1", "sources": [["UK1", "SkySp.F1.HD.uk"], ["UK1", "SkySp.F1.uk"], ["IE1", "Sky.Sports.F1.HD.ie"], ["IE1", "Sky.Sports.F1.ie"]], "aliases": ["SkySp.F1.HD.uk", "SkySp.F1.uk"]},
    "Sky.Sports.Football.uk": {"display": "Sky Sports Football", "sources": [["UK1", "SkySp.Fball.HD.uk"], ["UK1", "SkySp.Fball.uk"], ["UK1", "Sky.Sports.Football.HD.uk"], ["IE1", "Sky.Sports.Football.HD.ie"], ["IE1", "Sky.Sports.Football.ie"]], "aliases": ["SkySp.Fball.HD.uk", "SkySp.Fball.uk", "Sky.Sports.Football.HD.uk"]},
    "Sky.Sports.Golf.uk": {"display": "Sky Sports Golf", "sources": [["UK1", "SkySp.Golf.HD.uk"], ["UK1", "SkySp.Golf.uk"], ["IE1", "Sky.Sports.Golf.HD.ie"], ["IE1", "Sky.Sports.Golf.ie"]], "aliases": ["SkySp.Golf.HD.uk", "SkySp.Golf.uk"]},
    "Sky.Sports.Main.Event.uk": {"display": "Sky Sports Main Event", "sources": [["UK1", "SkySpMainEvHD.uk"], ["IE1", "Sky.Sports.Main.Event.HD.ie"], ["IE1", "Sky.Sports.Main.Event.ie"]], "aliases": ["SkySpMainEvHD.uk"]},
    "Sky.Sports.Mix.uk": {"display": "Sky Sports Mix", "sources": [["UK1", "SkySp.Mix.HD.uk"], ["IE1", "Sky.Sports.Mix.HD.ie"], ["IE1", "Sky.Sports.Mix.ie"]], "aliases": ["SkySp.Mix.HD.uk"]},
    "Sky.Sports.NFL.uk": {"display": "Sky Sports NFL", "sources": [["UK1", "Sky.Sports.NFL.uk"]], "aliases": []},
    "Sky.Sports.News.uk": {"display": "Sky Sports News", "sources": [["UK1", "SkySp.News.HD.uk"], ["IE1", "Sky.Sports.News.HD.ie"], ["IE1", "Sky.Sports.News.ie"]], "aliases": ["SkySp.News.HD.uk"]},
    "Sky.Sports.Plus.uk": {"display": "Sky Sports+", "sources": [["UK1", "SkySp+HD.uk"], ["UK1", "SkySp+.uk"], ["IE1", "Sky.Sports.Plus.HD.ie"], ["IE1", "Sky.Sports.Plus.ie"]], "aliases": ["SkySp+HD.uk", "SkySp+.uk"]},
    "Sky.Sports.Premier.League.uk": {"display": "Sky Sports Premier League", "sources": [["UK1", "SkySp.PL.HD.uk"], ["IE1", "Sky.Sports.Premier.League.HD.ie"], ["IE1", "Sky.Sports.Premier.League.ie"]], "aliases": ["SkySp.PL.HD.uk"]},
    "Sky.Sports.Racing.uk": {"display": "Sky Sports Racing", "sources": [["UK1", "SkySp.Racing.HD.uk"], ["IE1", "Sky.Sports.Racing.HD.ie"]], "aliases": ["SkySp.Racing.HD.uk"]},
    "Sky.Sports.Tennis.uk": {"display": "Sky Sports Tennis", "sources": [["UK1", "SkySp.Tennis.HD.uk"], ["IE1", "Sky.Sports.Tennis.HD.ie"], ["IE1", "Sky.Sports.Tennis.ie"]], "aliases": ["SkySp.Tennis.HD.uk"]},
    "Sky.Sports.Ultra.HD.1.uk": {"display": "Sky Sports Ultra HD 1", "sources": [["UK1", "Sky.Sports.Ultra.HD.1.uk"]], "aliases": []},
    "Sky.Sports.Ultra.HD.2.uk": {"display": "Sky Sports Ultra HD 2", "sources": [["UK1", "Sky.Sports.Ultra.HD.2.uk"]], "aliases": []},
    "Sky.Witness.uk": {"display": "Sky Witness", "sources": [["UK1", "Sky.Witness.HD.uk"], ["IE1", "Sky.Witness.HD.ie"], ["IE1", "Sky.Witness.ie"]], "aliases": ["Sky.Witness.HD.uk"]},
    "Smooth.uk": {"display": "Smooth", "sources": [["UK1", "Smooth.uk"]], "aliases": []},
    "SonLife.uk": {"display": "SonLife", "sources": [["UK1", "SonLife.uk"]], "aliases": []},
    "Sony.MAX.2.uk": {"display": "Sony Max 2", "sources": [["UK1", "SONY.MAX.2.uk"]], "aliases": ["SONY.MAX.2.uk"]},
    "Sony.MAX.uk": {"display": "Sony Max", "sources": [["UK1", "SONY.MAX.HD.uk"]], "aliases": ["SONY.MAX.HD.uk"]},
    "Sony.SAB.uk": {"display": "Sony SAB", "sources": [["UK1", "SONY.SAB.uk"]], "aliases": ["SONY.SAB.uk"]},
    "Sony.TV.uk": {"display": "Sony TV", "sources": [["UK1", "SONY.TV.HD.uk"]], "aliases": ["SONY.TV.HD.uk"]},
    "TBN.UK.uk": {"display": "TBN UK", "sources": [["UK1", "TBN.UK.uk"]], "aliases": []},
    "TJC.uk": {"display": "TJC", "sources": [["UK1", "TJC.HD.uk"]], "aliases": ["TJC.HD.uk"]},
    "TLC.Plus1.uk": {"display": "TLC +1", "sources": [["UK1", "TLC+1.uk"]], "aliases": ["TLC+1.uk"]},
    "TLC.uk": {"display": "TLC", "sources": [["UK1", "TLC.HD.uk"], ["IE1", "TLC.HD.ie"]], "aliases": ["TLC.HD.uk"]},
    "TNT.Sports.1.uk": {"display": "TNT Sports 1", "sources": [["IE1", "TNT.Sports.1.HD.ie"], ["UK1", "TNT.Sports.1.HD.uk"]], "aliases": ["TNT.Sports.1.HD.uk"]},
    "TNT.Sports.10.uk": {"display": "TNT Sports 10", "sources": [["UK1", "TNT.Sports.10.HD.uk"]], "aliases": ["TNT.Sports.10.HD.uk"]},
    "TNT.Sports.2.uk": {"display": "TNT Sports 2", "sources": [["IE1", "TNT.Sports.2.HD.ie"], ["UK1", "TNT.Sports.2.HD.uk"]], "aliases": ["TNT.Sports.2.HD.uk"]},
    "TNT.Sports.3.uk": {"display": "TNT Sports 3", "sources": [["IE1", "TNT.Sports.3.HD.ie"], ["UK1", "TNT.Sports.3.HD.uk"]], "aliases": ["TNT.Sports.3.HD.uk"]},
    "TNT.Sports.4.uk": {"display": "TNT Sports 4", "sources": [["IE1", "TNT.Sports.4.HD.ie"], ["UK1", "TNT.Sports.4.HD.uk"]], "aliases": ["TNT.Sports.4.HD.uk"]},
    "TNT.Sports.5.uk": {"display": "TNT Sports 5", "sources": [["UK1", "TNT.Sports.5.HD.uk"]], "aliases": ["TNT.Sports.5.HD.uk"]},
    "TNT.Sports.6.uk": {"display": "TNT Sports 6", "sources": [["UK1", "TNT.Sports.6.HD.uk"]], "aliases": ["TNT.Sports.6.HD.uk"]},
    "TNT.Sports.7.uk": {"display": "TNT Sports 7", "sources": [["UK1", "TNT.Sports.7.HD.uk"]], "aliases": ["TNT.Sports.7.HD.uk"]},
    "TNT.Sports.8.uk": {"display": "TNT Sports 8", "sources": [["UK1", "TNT.Sports.8.HD.uk"]], "aliases": ["TNT.Sports.8.HD.uk"]},
    "TNT.Sports.9.uk": {"display": "TNT Sports 9", "sources": [["UK1", "TNT.Sports.9.HD.uk"]], "aliases": ["TNT.Sports.9.HD.uk"]},
    "TNT.Sports.Box.Office.2.uk": {"display": "TNT Sports Box Office 2", "sources": [["UK1", "TNT.Sports.Box.Office.2.uk"], ["UK1", "TNTSBoxOff2HD.uk"]], "aliases": ["TNTSBoxOff2HD.uk"]},
    "TNT.Sports.Box.Office.uk": {"display": "TNT Sports Box Office", "sources": [["UK1", "TNT.Sports.Box.Office.uk"], ["UK1", "TNT.Sport.BoxOffice.HD.uk"]], "aliases": ["TNT.Sport.BoxOffice.HD.uk"]},
    "TNT.Sports.Ultimate.uk": {"display": "TNT Sports Ultimate", "sources": [["UK1", "TNT.Sports.Ultimate.HD.uk"]], "aliases": ["TNT.Sports.Ultimate.HD.uk"]},
    "TRT.World.uk": {"display": "TRT World", "sources": [["UK1", "TRT.World.HD.uk"], ["UK1", "TRT.World.uk"]], "aliases": ["TRT.World.HD.uk"]},
    "TV.One.uk": {"display": "TV One", "sources": [["UK1", "TV.One.uk"]], "aliases": []},
    "TV.Warehouse.uk": {"display": "TV Warehouse", "sources": [["UK1", "TV.Warehouse.uk"]], "aliases": []},
    "TVC.News.uk": {"display": "TVC News", "sources": [["UK1", "TVC.News.uk"]], "aliases": []},
    "Takbeer.TV.uk": {"display": "Takbeer TV", "sources": [["UK1", "Takbeer.TV.uk"]], "aliases": []},
    "Talk.uk": {"display": "Talk", "sources": [["UK1", "TalkRadio.(TalkTV).uk"]], "aliases": ["TalkRadio.(TalkTV).uk"]},
    "Talking.Pictures.TV.uk": {"display": "Talking Pictures TV", "sources": [["UK1", "TalkingPictures.uk"]], "aliases": ["TalkingPictures.uk"]},
    "Together.uk": {"display": "Together", "sources": [["UK1", "Together.uk"]], "aliases": []},
    "Travelxp.uk": {"display": "Travelxp", "sources": [["UK1", "Travelxp.uk"]], "aliases": []},
    "True.Crime.Plus1.uk": {"display": "True Crime +1", "sources": [["UK1", "True.Crime.+1.uk"]], "aliases": ["True.Crime.+1.uk"]},
    "True.Crime.Xtra.uk": {"display": "True Crime Xtra", "sources": [["UK1", "True.Crime.Xtra.uk"], ["IE1", "True.Crime.Xtra.ie"]], "aliases": []},
    "True.Crime.uk": {"display": "True Crime", "sources": [["IE1", "True.Crime.ie"], ["UK1", "True.Crime.uk"]], "aliases": []},
    "U.Laughs.uk": {"display": "U&Laughs", "sources": [["UK1", "U.and.Laughs.uk"]], "aliases": ["U.and.Laughs.uk"]},
    "U.Real.Heroes.uk": {"display": "U&Real Heroes", "sources": [["UK1", "U.and.Real.Heroes.uk"]], "aliases": ["U.and.Real.Heroes.uk"]},
    "U.The.Past.uk": {"display": "U&The Past", "sources": [["UK1", "U.and.The.Past.uk"]], "aliases": ["U.and.The.Past.uk"]},
    "U.Transport.uk": {"display": "U&Transport", "sources": [["UK1", "U.and.Transport.uk"]], "aliases": ["U.and.Transport.uk"]},
    "UTV.uk": {"display": "UTV", "sources": [["UK1", "UTV.uk"]], "aliases": []},
    "Utsav.Bharat.uk": {"display": "Utsav Bharat", "sources": [["UK1", "Utsav.Bharat.uk"]], "aliases": []},
    "Utsav.Gold.uk": {"display": "Utsav Gold", "sources": [["UK1", "Utsav.Gold.HD.uk"], ["UK1", "Utsav.GOLD.uk"]], "aliases": ["Utsav.Gold.HD.uk", "Utsav.GOLD.uk"]},
    "Utsav.Plus.uk": {"display": "Utsav Plus", "sources": [["UK1", "Utsav.Plus.HD.uk"]], "aliases": ["Utsav.Plus.HD.uk"]},
    "Virgin.Media.Four.uk": {"display": "Virgin Media Four", "sources": [["IE1", "Virgin.Media.Four.HD.ie"], ["UK1", "Virgin.Media.Four.HD.uk"]], "aliases": ["Virgin.Media.Four.HD.uk"]},
    "Virgin.Media.One.Plus.1.uk": {"display": "Virgin Media One +1", "sources": [["IE1", "Virgin.Media.One.+1.ie"], ["UK1", "Virgin.Media.One.+1.uk"]], "aliases": ["Virgin.Media.One.+1.uk"]},
    "Virgin.Media.One.uk": {"display": "Virgin Media One", "sources": [["IE1", "Virgin.Media.One.HD.ie"], ["UK1", "Virgin.Media.One.HD.uk"]], "aliases": ["Virgin.Media.One.HD.uk"]},
    "Virgin.Media.Three.uk": {"display": "Virgin Media Three", "sources": [["IE1", "Virgin.Media.Three.HD.ie"], ["UK1", "Virgin.Media.Three.uk"]], "aliases": []},
    "Virgin.Media.Two.uk": {"display": "Virgin Media Two", "sources": [["IE1", "Virgin.Media.Two.HD.ie"], ["UK1", "Virgin.Media.Two.HD.uk"]], "aliases": ["Virgin.Media.Two.HD.uk"]},
    "Virgin.Radio.uk": {"display": "Virgin Radio", "sources": [["UK1", "Virgin.Radio.uk"]], "aliases": []},
    "W.Plus1.uk": {"display": "U&W +1", "sources": [["UK1", "U.and.W+1.uk"]], "aliases": ["U.and.W+1.uk"]},
    "W.uk": {"display": "U&W", "sources": [["UK1", "U.and.W.HD.uk"], ["IE1", "U&W.HD.ie"]], "aliases": ["U.and.W.HD.uk", "U.and.W.uk"]},
    "WRN.Europe.uk": {"display": "WRN Europe", "sources": [["UK1", "WRN.Europe.uk"]], "aliases": []},
    "Word.Network.uk": {"display": "Word Network", "sources": [["UK1", "Word.Network.uk"]], "aliases": []},
    "XXXpublicpikups.uk": {"display": "XXXpublicpikups", "sources": [["UK1", "XXXpublicpikups.uk"]], "aliases": []},
    "Yesterday.Plus1.uk": {"display": "U&Yesterday +1", "sources": [["UK1", "U.and.YESTERDAY+1.uk"]], "aliases": ["U.and.YESTERDAY+1.uk"]},
    "Yesterday.uk": {"display": "U&Yesterday", "sources": [["UK1", "U.and.YESTERDAY.uk"], ["IE1", "U&Yesterday.HD.ie"]], "aliases": ["U.and.YESTERDAY.uk"]},
    "Zee.Cinema.uk": {"display": "Zee Cinema", "sources": [["UK1", "Zee.Cinema.uk"]], "aliases": []},
    "Zee.TV.uk": {"display": "Zee TV", "sources": [["UK1", "Zee.TV.HD.uk"], ["IE1", "Zee.TV.ie"]], "aliases": ["Zee.TV.HD.uk"]},
    "iON.TV.uk": {"display": "iON TV", "sources": [["UK1", "iON.TV.uk"]], "aliases": []},
    "talkSPORT.uk": {"display": "talkSPORT", "sources": [["UK1", "talkSPORT.uk"]], "aliases": []},
}

UK_SOURCES = {
    "UK1": "https://epgshare01.online/epgshare01/epg_ripper_UK1.xml.gz",
    "IE1": "https://epgshare01.online/epgshare01/epg_ripper_IE1.xml.gz",
}

def normalize_uk_guide_id(xmltv_id):
    core = xmltv_id.split("@")[0]
    if core.endswith(".uk"):
        core = core[:-3]
    core = re.sub(r"(?<=[A-Z])(?=[A-Z][a-z])", ".", core)
    core = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", ".", core)
    core = re.sub(r"\.+", ".", core).strip(".")
    return core + ".uk"

UK_GUIDE_MAP = {
    "40Plus.uk@SD": [["40.Plus.uk", "TVX 40+"]],
    "4seven.uk@HD": [["4seven.uk", "4seven"]],
    "5Action.uk@HD": [["5ACTION.uk", "5Action"]],
    "5SELECT.uk@SD": [["5.SELECT.uk", "5SELECT"]],
    "5STAR.uk@Plus1": [["5STAR.uk", "5STAR"]],
    "5STAR.uk@SD": [["5STAR.uk", "5STAR"]],
    "5USA.uk@Plus1": [["5USA.uk", "5USA"]],
    "5USA.uk@SD": [["5USA.uk", "5USA"]],
    "ADULTSmiletv3.uk@SD": [["ADULT.Smiletv3.uk", "ADULT smileTV3"]],
    "ATNBanglaUK.uk@SD": [["ATN.uk", "ATN"]],
    "AdultChannel.uk@SD": [["Adult.Channel.uk", "Adult Channel"]],
    "AhlebaitTV.uk@SD": [["Ahlebait.TV.uk", "Ahlebait TV"]],
    "AkaalChannel.uk@SD": [["Akaal.Channel.uk", "Akaal Channel"]],
    "AnimalPlanet.uk@HD": [["Animal.Planet.uk", "Animal Planet"]],
    "AnimalPlanet.uk@Plus1": [["Animal.Planet.uk", "Animal Planet"]],
    "AriseNews.uk@SD": [["Arise.News.uk", "Arise News"]],
    "BBCAlba.uk@HD": [["BBC.Alba.uk", "BBC ALBA"]],
    "BBCAsianNetwork.uk@SD": [["BBC.Asian.Network.uk", "BBC Asian Network"]],
    "BBCFour.uk@UKHD": [["BBC.Four.uk", "BBC Four"]],
    "BBCNews.uk@UKHD": [["BBC.News.uk", "BBC News"]],
    "BBCOne.uk@CambridgeshireHD": [["BBC.One.uk", "BBC One"]],
    "BBCOne.uk@ChannelIslandsHD": [["BBC.One.uk", "BBC One"]],
    "BBCOne.uk@EastHD": [["BBC.One.uk", "BBC One"]],
    "BBCOne.uk@EastMidlandsHD": [["BBC.One.uk", "BBC One"]],
    "BBCOne.uk@LondonHD": [["BBC.One.uk", "BBC One"]],
    "BBCOne.uk@NorthEastCumbriaHD": [["BBC.One.uk", "BBC One"]],
    "BBCOne.uk@NorthWestHD": [["BBC.One.uk", "BBC One"]],
    "BBCOne.uk@NorthernIrelandHD": [["BBC.One.uk", "BBC One"]],
    "BBCOne.uk@OxfordshireHD": [["BBC.One.uk", "BBC One"]],
    "BBCOne.uk@ScotlandHD": [["BBC.One.uk", "BBC One"]],
    "BBCOne.uk@SouthEastHD": [["BBC.One.uk", "BBC One"]],
    "BBCOne.uk@SouthHD": [["BBC.One.uk", "BBC One"]],
    "BBCOne.uk@SouthWestHD": [["BBC.One.uk", "BBC One"]],
    "BBCOne.uk@WalesHD": [["BBC.One.uk", "BBC One"]],
    "BBCOne.uk@WestHD": [["BBC.One.uk", "BBC One"]],
    "BBCOne.uk@WestMidlandsHD": [["BBC.One.uk", "BBC One"]],
    "BBCOne.uk@YorkshireHD": [["BBC.One.uk", "BBC One"]],
    "BBCOne.uk@YorkshireLincolnshireHD": [["BBC.One.uk", "BBC One"]],
    "BBCParliament.uk@HD": [["BBC.Parliament.uk", "BBC Parliament"]],
    "BBCRadio1.uk@SD": [["BBC.Radio.1.uk", "BBC Radio 1"]],
    "BBCRadio1Xtra.uk@SD": [["BBC.Radio.1Xtra.uk", "BBC Radio 1Xtra"]],
    "BBCRadio2.uk@SD": [["BBC.Radio.2.uk", "BBC Radio 2"]],
    "BBCRadio3.uk@SD": [["BBC.Radio.3.uk", "BBC Radio 3"]],
    "BBCRadio4.uk@SD": [["BBC.Radio.4.uk", "BBC Radio 4"]],
    "BBCRadio4Extra.uk@SD": [["BBC.Radio.4.Extra.uk", "BBC Radio 4 Extra"]],
    "BBCRadio5Live.uk@SD": [["BBC.Radio.5.Live.uk", "BBC Radio 5 Live"]],
    "BBCRadio5SportsExtra.uk@SD": [["BBC.Radio.5.Sports.Extra.uk", "BBC Radio 5 Sports Extra"]],
    "BBCRadio6Music.uk@SD": [["BBC.Radio.6.Music.uk", "BBC Radio 6 Music"]],
    "BBCRadioBerkshire.uk@SD": [["BBC.Radio.Berkshire.uk", "BBC Radio Berkshire"]],
    "BBCRadioBristol.uk@SD": [["BBC.Radio.Bristol.uk", "BBC Radio Bristol"]],
    "BBCRadioCambridge.uk@SD": [["BBC.Radio.Cambridge.uk", "BBC Radio Cambridge"]],
    "BBCRadioCornwall.uk@SD": [["BBC.Radio.Cornwall.uk", "BBC Radio Cornwall"]],
    "BBCRadioCoventryWarwickshire.uk@SD": [["BBC.Radio.Coventry.Warwickshire.uk", "BBC CWR"]],
    "BBCRadioCumbria.uk@SD": [["BBC.Radio.Cumbria.uk", "BBC Radio Cumbria"]],
    "BBCRadioCymru.uk@SD": [["BBC.Radio.Cymru.uk", "BBC Radio Cymru"]],
    "BBCRadioCymru2.uk@SD": [["BBC.Radio.Cymru.2.uk", "BBC Radio Cymru 2"]],
    "BBCRadioDerby.uk@SD": [["BBC.Radio.Derby.uk", "BBC Radio Derby"]],
    "BBCRadioDevon.uk@SD": [["BBC.Radio.Devon.uk", "BBC Radio Devon"]],
    "BBCRadioEssex.uk@SD": [["BBC.Radio.Essex.uk", "BBC Radio Essex"]],
    "BBCRadioFoyle.uk@SD": [["BBC.Radio.Foyle.uk", "BBC Radio Foyle"]],
    "BBCRadioGloucestershire.uk@SD": [["BBC.Radio.Gloucestershire.uk", "BBC Radio Gloucestershire"]],
    "BBCRadioGuernsey.uk@SD": [["BBC.Radio.Guernsey.uk", "BBC Radio Guernsey"]],
    "BBCRadioHerefordWorcester.uk@SD": [["BBC.Radio.Hereford.Worcester.uk", "BBC H&W"]],
    "BBCRadioHumberside.uk@SD": [["BBC.Radio.Humberside.uk", "BBC Radio Humberside"]],
    "BBCRadioJersey.uk@SD": [["BBC.Radio.Jersey.uk", "BBC Radio Jersey"]],
    "BBCRadioKent.uk@SD": [["BBC.Radio.Kent.uk", "BBC Radio Kent"]],
    "BBCRadioLancashire.uk@SD": [["BBC.Radio.Lancashire.uk", "BBC Radio Lancashire"]],
    "BBCRadioLeeds.uk@SD": [["BBC.Radio.Leeds.uk", "BBC Radio Leeds"]],
    "BBCRadioLeicester.uk@SD": [["BBC.Radio.Leicester.uk", "BBC Radio Leicester"]],
    "BBCRadioLincolnshire.uk@SD": [["BBC.Radio.Lincolnshire.uk", "BBC Radio Lincolnshire"]],
    "BBCRadioLondon.uk@SD": [["BBC.Radio.London.uk", "BBC Radio London"]],
    "BBCRadioManchester.uk@SD": [["BBC.Radio.Manchester.uk", "BBC Radio Manchester"]],
    "BBCRadioMerseyside.uk@SD": [["BBC.Radio.Merseyside.uk", "BBC Radio Merseyside"]],
    "BBCRadioNewcastle.uk@SD": [["BBC.Radio.Newcastle.uk", "BBC Radio Newcastle"]],
    "BBCRadioNorfolk.uk@SD": [["BBC.Radio.Norfolk.uk", "BBC Radio Norfolk"]],
    "BBCRadioNorthampton.uk@SD": [["BBC.Radio.Northampton.uk", "BBC Radio Northampton"]],
    "BBCRadioNottingham.uk@SD": [["BBC.Radio.Nottingham.uk", "BBC Radio Nottingham"]],
    "BBCRadioOxford.uk@SD": [["BBC.Radio.Oxford.uk", "BBC Radio Oxford"]],
    "BBCRadioScotland.uk@SD": [["BBC.Radio.Scotland.uk", "BBC Radio Scotland"]],
    "BBCRadioSheffield.uk@SD": [["BBC.Radio.Sheffield.uk", "BBC Radio Sheffield"]],
    "BBCRadioShropshire.uk@SD": [["BBC.Radio.Shropshire.uk", "BBC Radio Shropshire"]],
    "BBCRadioSolent.uk@SD": [["BBC.Radio.Solent.uk", "BBC Radio Solent"]],
    "BBCRadioSolentDorset.uk@SD": [["BBC.Radio.Solent.Dorset.uk", "BBC Radio Solent Dorset"]],
    "BBCRadioSomerset.uk@SD": [["BBC.Radio.Somerset.uk", "BBC Radio Somerset"]],
    "BBCRadioStoke.uk@SD": [["BBC.Radio.Stoke.uk", "BBC Radio Stoke"]],
    "BBCRadioSuffolk.uk@SD": [["BBC.Radio.Suffolk.uk", "BBC Radio Suffolk"]],
    "BBCRadioSurrey.uk@SD": [["BBC.Radio.Surrey.uk", "BBC Radio Surrey"]],
    "BBCRadioSussex.uk@SD": [["BBC.Radio.Sussex.uk", "BBC Radio Sussex"]],
    "BBCRadioTees.uk@SD": [["BBC.Radio.Tees.uk", "BBC Radio Tees"]],
    "BBCRadioThreeCounties.uk@SD": [["BBC.Radio.Three.Counties.uk", "BBC Radio Three Counties"]],
    "BBCRadioUlster.uk@SD": [["BBC.Radio.Ulster.uk", "BBC Radio Ulster"]],
    "BBCRadioWM.uk@SD": [["BBC.Radio.WM.uk", "BBC Radio WM"]],
    "BBCRadioWales.uk@SD": [["BBC.Radio.Wales.uk", "BBC Radio Wales"]],
    "BBCRadioWiltshire.uk@SD": [["BBC.Radio.Wiltshire.uk", "BBC Radio Wiltshire"]],
    "BBCRadioYork.uk@SD": [["BBC.Radio.York.uk", "BBC Radio York"]],
    "BBCRadionanGaidheal.uk@SD": [["BBC.Radio.nan.Gaidheal.uk", "BBC Radio nan Gàidheal"]],
    "BBCRedButton1.uk@HD": [["BBC.Red.Button1.uk", "BBC RB 1 HD"]],
    "BBCRedButtonHD.uk@SD": [["BBC.Red.Button.HD.uk", "BBC Red Button HD"]],
    "BBCScotland.uk@HD": [["BBC.Scotland.uk", "BBC Scotland"]],
    "BBCThree.uk@HD": [["BBC.Three.uk", "BBC Three"]],
    "BBCTwo.uk@HD": [["BBC.Two.uk", "BBC Two"]],
    "BBCTwo.uk@NorthernIrelandHD": [["BBC.Two.uk", "BBC Two"]],
    "BBCTwo.uk@WalesHD": [["BBC.Two.uk", "BBC Two"]],
    "BBCWorldService.uk@SD": [["BBC.World.Service.uk", "BBC World Service"]],
    "BFBSRadio.uk@SD": [["BFBS.Radio.uk", "BFBS Radio"]],
    "BTSportMosaic.uk@SD": [["BT.Sport.Mosaic.uk", "BT Sport Mosaic"]],
    "BTSportMosaic2.uk@SD": [["BT.Sport.Mosaic2.uk", "BT Sport Mosaic 2"]],
    "Babenation.uk@SD": [["Babenation.uk", "Babenation"]],
    "BabesandBrazzers.uk@SD": [["Babes.and.Brazzers.uk", "Babes and Brazzers"]],
    "Babestation.uk@SD": [["Babestation.uk", "Babestation"]],
    "BabyTV.uk@UK": [["BabyTV.uk", "BabyTV"]],
    "BestDirect.uk@SD": [["Best.Direct.uk", "Best Direct"]],
    "Blaze.uk@Plus1": [["Blaze.uk", "Blaze"]],
    "Blaze.uk@SD": [["Blaze.uk", "Blaze"]],
    "Boomerang.uk@HD": [["Boomerang.uk", "Boomerang"]],
    "Boomerang.uk@Plus1": [["Boomerang.uk", "Boomerang"]],
    "BritAsia.uk@SD": [["Brit.Asia.uk", "Brit Asia"]],
    "CBBC.uk@HD": [["CBBC.uk", "CBBC"]],
    "CBeebies.uk@HD": [["CBeebies.uk", "CBeebies"]],
    "CNBCEurope.uk@HD": [["CNBC.Europe.uk", "CNBC HD"]],
    "CNBCUK.uk@HD": [["CNBCUK.uk", "CNBC UK HD"]],
    "Capital.uk@SD": [["Capital.uk", "Capital"]],
    "CapitalXTRA.uk@SD": [["Capital.XTRA.uk", "Capital XTRA"]],
    "CartoonClassics.uk@SD": [["Cartoon.Classics.uk", "Cartoon Classics"]],
    "CartoonNetwork.uk@HD": [["Cartoon.Network.uk", "Cartoon Network"]],
    "CartoonNetwork.uk@Plus1": [["Cartoon.Network.uk", "Cartoon Network"]],
    "Cartoonito.uk@HD": [["Cartoonito.uk", "Cartoonito"]],
    "Challenge.uk@SD": [["Challenge.uk", "Challenge"]],
    "Channel4.uk@UKHD": [["Channel.4.uk", "Channel 4"]],
    "Channel4.uk@UKPlus1": [["Channel.4.uk", "Channel 4"]],
    "Channel5.uk@HD": [["Channel5.uk", "5 HD"]],
    "Channel5.uk@Plus1": [["5.Plus1.uk", "5 +1"]],
    "ChannelS.uk@SD": [["CHSTV.uk", "CHSTV"]],
    "Channelbox.uk@SD": [["Channelbox.uk", "Channelbox"]],
    "ClassicFM.uk@SD": [["Classic.FM.uk", "Classic FM"]],
    "ClublandTV.uk@SD": [["Clubland.TV.uk", "Clubland TV"]],
    "ComedyCentral.uk@HD": [["Comedy.Central.uk", "Comedy Central"]],
    "ComedyCentral.uk@Plus1": [["Comedy.Central.uk", "Comedy Central"]],
    "ComedyCentralExtra.uk@SD": [["Comedy.Central.Extra.uk", "ComedyXtra"]],
    "CreateandCraft.uk@HD": [["Create.and.Craft.uk", "Create and Craft"]],
    "CrimePlusInvestigation.uk@HD": [["Crime.Plus.Investigation.uk", "Crime+Inv HD"]],
    "CrimePlusInvestigation.uk@Plus1": [["Crime.Plus.Investigation.uk", "Crime+Inv+1"]],
    "Cruise1stTV.uk@SD": [["Cruise1st.tv.uk", "Cruise1st.tv"]],
    "DMAX.uk@UK": [["DMAX.uk", "DMAX"]],
    "DMAX.uk@UKPlus1": [["DMAX.uk", "DMAX"]],
    "DMNews.uk@SD": [["DM.News.English.uk", "DM News English"]],
    "DeenTV.uk@SD": [["Deen.TV.uk", "Deen TV"]],
    "DiscoveryChannel.uk@HD": [["Discovery.Channel.uk", "Discovery HD"]],
    "DiscoveryChannel.uk@Plus1": [["Discovery.Plus1.uk", "Discovery +1"]],
    "DiscoveryHistory.uk@Plus1": [["Discovery.History.uk", "Discovery History"]],
    "DiscoveryHistory.uk@SD": [["Discovery.History.uk", "Discovery History"]],
    "DiscoveryScience.uk@Plus1": [["Discovery.Science.uk", "Discovery Science"]],
    "DiscoveryScience.uk@UKHD": [["Discovery.Science.uk", "Discovery Science"]],
    "DiscoveryTurbo.uk@Plus1": [["Discovery.Turbo.uk", "Discovery Turbo"]],
    "DiscoveryTurbo.uk@SD": [["Discovery.Turbo.uk", "Discovery Turbo"]],
    "DisneyJr.uk@HD": [["Disney.Jr.uk", "Disney Jr HD"]],
    "E4.uk@HD": [["E4.uk", "E4"]],
    "E4.uk@Plus1": [["E4.uk", "E4"]],
    "E4Extra.uk@SD": [["E4.Extra.uk", "E4 Extra"]],
    "EmanChannel.uk@SD": [["Eman.Channel.uk", "Eman Channel"]],
    "Eurosport1.fr@UKHD": [["Eurosport1.fr.uk", "Eurosport 1 HD"]],
    "Eurosport2.fr@UKHD": [["Eurosport2.fr.uk", "Eurosport 2 HD"]],
    "FaithWorldTV.uk@SD": [["Faith.World.TV.uk", "Faith World TV"]],
    "Film4.uk@HD": [["Film4.uk", "Film4"]],
    "Film4.uk@Plus1": [["Film4.uk", "Film4"]],
    "FoodNetwork.uk@Plus1": [["Food.Network.uk", "Food Network"]],
    "FoodNetwork.uk@SD": [["Food.Network.uk", "Food Network"]],
    "GBNews.uk@HD": [["GB.News.uk", "GB News"]],
    "GIGS.uk@SD": [["GIGS.uk", "GIGS"]],
    "GODTV.uk@SD": [["GOD.Channel.uk", "GOD Channel"]],
    "GREATMovies.uk@Plus1": [["Great.Movies.uk", "GREAT! Movies"]],
    "GREATRomanceMix.uk@SD": [["Great.Romance.Mix.uk", "Great! Romance Mix"]],
    "GREATaction.uk@Plus1": [["Great.Action.uk", "GREAT! Action"]],
    "GREATaction.uk@SD": [["Great.Action.uk", "GREAT! Action"]],
    "GREATmovies.uk@UK": [["Great.Movies.uk", "GREAT! Movies"]],
    "GREATmovies.uk@UKPlus1": [["Great.Movies.uk", "GREAT! Movies"]],
    "GREATmystery.uk@SD": [["Great.Mystery.uk", "Great! Mystery"]],
    "GREATromance.uk@UK": [["Great.Romance.uk", "GREAT! Romance"]],
    "GREATromance.uk@UKPlus1": [["Great.Romance.uk", "GREAT! Romance"]],
    "GREATtv.uk@Plus1": [["Great.TV.uk", "GREAT! TV"]],
    "GREATtv.uk@SD": [["Great.TV.uk", "GREAT! TV"]],
    "Gemporia.uk@SD": [["Gemporia.uk", "Gemporia"]],
    "GoldRadio.uk@SD": [["Gold.Radio.uk", "Gold Radio"]],
    "GreatPlayer.uk@SD": [["Great.Player.uk", "Great! Player"]],
    "GreatRomanceMix.uk@SD": [["Great.Romance.Mix.uk", "Great! Romance Mix"]],
    "HGTV.uk@Plus1": [["HGTV.uk", "HGTV +1"]],
    "HGTV.uk@SD": [["HGTV.uk", "HGTV"]],
    "Heart.uk@SD": [["Heart.uk", "Heart"]],
    "Heart80s.uk@SD": [["Heart.80s.uk", "Heart 80s"]],
    "Heart90s.uk@SD": [["Heart.90s.uk", "Heart 90s"]],
    "HeartDance.uk@SD": [["Heart.Dance.uk", "Heart Dance"]],
    "HighStreetTV.uk@SD": [["High.Street.TV.uk", "High Street TV"]],
    "HighStreetTV1.uk@SD": [["High.Street.TV1.uk", "High Street TV 1"]],
    "HighStreetTV2.uk@SD": [["High.Street.TV.2.uk", "High Street TV 2"]],
    "HighStreetTV3.uk@SD": [["High.Street.TV.3.uk", "High Street TV 3"]],
    "HobbyMaker.uk@HD": [["HobbyMaker.uk", "HobbyMaker"]],
    "HobbycraftTV.uk@SD": [["Hobbycraft.TV.uk", "Hobbycraft TV"]],
    "HorrorXtra.uk@Plus1": [["Legend.Xtra.Plus1.uk", "Legend Xtra +1"]],
    "HorrorXtra.uk@SD": [["Legend.Xtra.uk", "Legend Xtra"]],
    "ITV1.uk@AngliaHD": [["ITV1.uk", "ITV1"]],
    "ITV1.uk@AngliaPlus1": [["ITV1.uk", "ITV1"]],
    "ITV1.uk@BorderHD": [["ITV1.uk", "ITV1"]],
    "ITV1.uk@BorderPlus1": [["ITV1.uk", "ITV1"]],
    "ITV1.uk@BorderScotlandHD": [["ITV1.uk", "ITV1"]],
    "ITV1.uk@CentralHD": [["ITV1.uk", "ITV1"]],
    "ITV1.uk@CentralPlus1": [["ITV1.uk", "ITV1"]],
    "ITV1.uk@ChannelTelevisionHD": [["ITV1.uk", "ITV1"]],
    "ITV1.uk@GranadaHD": [["ITV1.uk", "ITV1"]],
    "ITV1.uk@GranadaPlus1": [["ITV1.uk", "ITV1"]],
    "ITV1.uk@LondonHD": [["ITV1.uk", "ITV1"]],
    "ITV1.uk@LondonPlus1": [["ITV1.uk", "ITV1"]],
    "ITV1.uk@MeridianHD": [["ITV1.uk", "ITV1"]],
    "ITV1.uk@MeridianPlus1": [["ITV1.uk", "ITV1"]],
    "ITV1.uk@TyneTeesHD": [["ITV1.uk", "ITV1"]],
    "ITV1.uk@TyneTeesPlus1": [["ITV1.uk", "ITV1"]],
    "ITV1.uk@WalesHD": [["ITV1.uk", "ITV1"]],
    "ITV1.uk@WalesPlus1": [["ITV1.uk", "ITV1"]],
    "ITV1.uk@WestCountryHD": [["ITV1.uk", "ITV1"]],
    "ITV1.uk@WestCountryPlus1": [["ITV1.uk", "ITV1"]],
    "ITV1.uk@WestHD": [["ITV1.uk", "ITV1"]],
    "ITV1.uk@WestPlus1": [["ITV1.uk", "ITV1"]],
    "ITV1.uk@YorkshireHD": [["ITV1.uk", "ITV1"]],
    "ITV1.uk@YorkshirePlus1": [["ITV1.uk", "ITV1"]],
    "ITV2.uk@HD": [["ITV2.uk", "ITV2"]],
    "ITV2.uk@Plus1": [["ITV2.uk", "ITV2"]],
    "ITV3.uk@HD": [["ITV3.uk", "ITV3"]],
    "ITV3.uk@Plus1": [["ITV3.uk", "ITV3"]],
    "ITV4.uk@HD": [["ITV4.uk", "ITV4"]],
    "ITV4.uk@Plus1": [["ITV4.uk", "ITV4"]],
    "ITVQuiz.uk@HD": [["ITV.Quiz.uk", "ITV Quiz"]],
    "ITVQuiz.uk@Plus1": [["ITV.Quiz.uk", "ITV Quiz"]],
    "IdealWorldTV.uk@HD": [["Ideal.World.TV.uk", "Ideal World HD"]],
    "InvestigationDiscovery.uk@Plus1": [["Investigation.Discovery.uk", "Investigation Discovery"]],
    "InvestigationDiscovery.uk@SD": [["Investigation.Discovery.uk", "Investigation Discovery"]],
    "IonTV.uk@SD": [["iON.TV.uk", "iON TV"]],
    "IqraBangla.uk@SD": [["IQRA.Bangla.uk", "IQRA BANGLA"]],
    "IqraTV.uk@SD": [["IQRA.TV.uk", "IQRA TV"]],
    "IslamChannel.uk@SD": [["Islam.Channel.uk", "Islam Channel"]],
    "IslamChannelUrdu.uk@SD": [["Islam.Channel.Urdu.uk", "Islam Channel Urdu"]],
    "IslamTV.uk@SD": [["Islam.TV.uk", "Islam TV"]],
    "JewelleryMaker.uk@SD": [["Jewellery.Maker.uk", "Jewellery Maker"]],
    "KMTV.uk@SD": [["KMTV.uk", "KMTV"]],
    "KanshiTV.uk@SD": [["Kanshi.TV.uk", "Kanshi TV"]],
    "KetchupToo.uk@SD": [["Ketchup.Too.uk", "Ketchup Too"]],
    "LBC.uk@SD": [["LBC.uk", "LBC"]],
    "LBCNews.uk@SD": [["LBC.News.uk", "LBC News"]],
    "LFCTV.uk@HD": [["LFCTV.uk", "LFCTV"]],
    "LatestTV.uk@SD": [["Latest.TV.uk", "Latest TV"]],
    "Legend.uk@SD": [["Legend.uk", "Legend"]],
    "LondonLive.uk@SD": [["London.Live.uk", "London Live"]],
    "MATVChannel.uk@SD": [["Apna.MA.TV.uk", "Apna MA TV"]],
    "MTA1World.uk@HD": [["MTA1.World.uk", "MTA1 World HD"]],
    "MTV.uk@HD": [["MTV.uk", "MTV"]],
    "MTV80s.uk@SD": [["MTV80s.uk", "MTV 80s"]],
    "MTVBase.uk@SD": [["MTV.Base.uk", "MTV XMAS"]],
    "MTVHits.uk@SD": [["MTV.Hits.uk", "MTV Hits"]],
    "MTVLive.uk@SD": [["MTV.Live.uk", "MTV Live HD"]],
    "MTVMusic.uk@SD": [["MTV.Music.uk", "MTV Music"]],
    "MUTV.uk@HD": [["MUTV.uk", "MUTV"]],
    "More4.uk@HD": [["More4.uk", "More4"]],
    "More4.uk@Plus1": [["More4.uk", "More4"]],
    "Movies24.uk@SD": [["Movies.24.uk", "Movies24+"]],
    "Movies24Plus.uk@SD": [["Movies.24.uk", "Movies24+"]],
    "MusicMemories.uk@SD": [["Music.Memories.uk", "Music & Memories"]],
    "MustHaveIdeas.uk@HD": [["Must.Have.Ideas.uk", "Must Have Ideas"]],
    "NOWRock.uk@SD": [["NOW.Rock.uk", "Now Rock"]],
    "NOWXMAS.uk@SD": [["NOWXMAS.uk", "NOW XMAS"]],
    "NationalGeographic.uk@HD": [["National.Geographic.uk", "National Geographic"]],
    "NationalGeographic.uk@Plus1": [["National.Geographic.uk", "National Geographic"]],
    "NationalGeographicWild.uk@HD": [["National.Geographic.Wild.uk", "NatGeoWild HD"]],
    "NewMediaTV.uk@SD": [["New.Media.TV.uk", "New Media TV"]],
    "NewVision.uk@SD": [["New.Vision.TV.uk", "New Vision TV"]],
    "NickJr.uk@HD": [["Nick.Jr.uk", "Nick Jr."]],
    "NickJr.uk@Plus1": [["Nick.Jr.uk", "Nick Jr."]],
    "NickJrToo.uk@SD": [["Nick.Jr.Too.uk", "Nick Jr. Too"]],
    "Nickelodeon.uk@HD": [["Nickelodeon.uk", "Nickelodeon"]],
    "Nickelodeon.uk@Plus1": [["Nickelodeon.uk", "Nickelodeon"]],
    "Nicktoons.uk@SD": [["Nicktoons.uk", "Nicktoons"]],
    "NoorTV.uk@SD": [["Noor.TV.uk", "Noor TV"]],
    "Nosey.uk@SD": [["Nosey.uk", "Nosey"]],
    "NottsTV.uk@SD": [["Notts.TV.uk", "Notts TV"]],
    "Now70s.uk@SD": [["NOW.70s.uk", "NOW 70s"]],
    "Now80s.uk@SD": [["NOW.80s.uk", "NOW 80s"]],
    "Now90s00s.uk@SD": [["Now90s00s.uk", "NOW 90s & 00s"]],
    "OdysseyTV.uk@SD": [["Odyssey.TV.uk", "Odyssey TV"]],
    "OnDemand365.uk@SD": [["On.Demand.365.uk", "On Demand 365"]],
    "OutdoorChannel.uk@SD": [["Outdoor.Channel.uk", "Outdoor Channel"]],
    "OutflixProud.uk@SD": [["OUTflix.Proud.uk", "OUTflix Proud"]],
    "PBC.uk@SD": [["PBC.uk", "PBC"]],
    "PBSAmerica.uk@SD": [["PBS.America.uk", "PBS America"]],
    "PanjabRadio.uk@SD": [["Panjab.Radio.uk", "Panjab Radio"]],
    "PanjabTV.uk@SD": [["Panjab.TV.uk", "Panjab TV"]],
    "PoliticsPunjab.uk@SD": [["Politics.Punjab.uk", "Politics Punjab"]],
    "Pop.uk@Plus1": [["POP.uk", "POP"]],
    "Pop.uk@SD": [["POP.uk", "POP"]],
    "PopMax.uk@Plus1": [["Pop.Max.uk", "Pop Max +1"]],
    "PopMax.uk@SD": [["Pop.Max.uk", "Pop Max"]],
    "PopUp.uk@SD": [["POP.UP.uk", "POP UP"]],
    "PremierRadio.uk@SD": [["Premier.Radio.uk", "Premier Radio"]],
    "PremierSports1.ie@HD": [["Premier.Sports1.ie.uk", "Premier 1 HD"]],
    "PremierSports2.ie@HD": [["Premier.Sports2.ie.uk", "Premier 2 HD"]],
    "PurposeMedia.uk@SD": [["Purpose.Media.uk", "Purpose Media"]],
    "QVC.uk@HD": [["QVC.uk", "QVC"]],
    "QVC2.uk@SD": [["QVC2.uk", "QVC2"]],
    "QVCBeauty.uk@SD": [["QVC.Beauty.uk", "QVC Beauty"]],
    "QVCExtra.uk@SD": [["QVC.Extra.uk", "QVC Extra"]],
    "QVCStyle.uk@HD": [["QVC.Style.uk", "QVC Style"]],
    "Quest.uk@HD": [["Quest.uk", "Quest"]],
    "Quest.uk@Plus1": [["Quest.uk", "Quest"]],
    "QuestRed.uk@Plus1": [["Quest.Red.uk", "Quest Red"]],
    "QuestRed.uk@SD": [["Quest.Red.uk", "Quest Red"]],
    "RNIBConnect.uk@SD": [["RNIB.Connect.uk", "RNIB Connect"]],
    "ROK.uk@SD": [["ROK.uk", "ROK"]],
    "RacingTV.uk@HD": [["Racing.TV.uk", "Racing TV"]],
    "RadioX.uk@SD": [["Radio.X.uk", "Radio X"]],
    "RealityXtra.uk@SD": [["True.Crime.Xtra.uk", "True Crime Xtra"]],
    "Really.uk@Plus1": [["Really.uk", "Really"]],
    "Really.uk@SD": [["Really.uk", "Really"]],
    "RevelationTV.uk@SD": [["Revelation.TV.uk", "Revelation TV"]],
    "RewindTV.uk@SD": [["Rewind.TV.uk", "Rewind TV"]],
    "S4C.uk@HD": [["S4C.uk", "S4C"]],
    "STVCentral.uk@HD": [["STV.Central.uk", "STV Central"]],
    "STVCentral.uk@Plus1": [["STV.Central.uk", "STV Central"]],
    "STVNorth.uk@Plus1": [["STV.North.uk", "STV North"]],
    "STVNorth.uk@SD": [["STV.North.uk", "STV North"]],
    "SangatTV.uk@SD": [["Sangat.uk", "Sangat"]],
    "ShopOnTV.uk@SD": [["Shop.On.TV.uk", "Shop On TV"]],
    "SikhChannel.uk@SD": [["Sikh.Channel.uk", "Sikh Channel"]],
    "SkyArts.uk@HD": [["Sky.Arts.uk", "Sky Arts"]],
    "SkyAtlantic.uk@HD": [["Sky.Atlantic.uk", "Sky Atlantic"]],
    "SkyAtlantic.uk@Plus1": [["Sky.Atlantic.uk", "Sky Atlantic"]],
    "SkyCinema5StarMovies.uk@HD": [["Sky.Cinema5.Star.Movies.uk", "Sky Cinema 5 Star Movies HD"]],
    "SkyCinema80s.uk@HD": [["Sky.Cinema80s.uk", "Sky Cinema 80s HD"]],
    "SkyCinemaAction.uk@HD": [["Sky.Cinema.Action.uk", "Sky Cinema Action"]],
    "SkyCinemaAnimation.uk@HD": [["Sky.Cinema.Animation.uk", "Sky Cinema Animation"]],
    "SkyCinemaComedy.uk@HD": [["Sky.Cinema.Comedy.uk", "Sky Cinema Comedy"]],
    "SkyCinemaDisney.uk@HD": [["Sky.Cinema.Disney.uk", "Sky Cinema Disney"]],
    "SkyCinemaDrama.uk@HD": [["Sky.Cinema.Drama.uk", "Sky Cinema Drama"]],
    "SkyCinemaEpics.uk@HD": [["Sky.Cinema.Epics.uk", "Sky Cinema Epics HD"]],
    "SkyCinemaFamily.uk@HD": [["Sky.Cinema.Family.uk", "Sky Cinema Family"]],
    "SkyCinemaFavourites.uk@HD": [["Sky.Cinema.Favourites.uk", "Sky Cinema Favourites HD"]],
    "SkyCinemaGreats.uk@HD": [["Sky.Cinema.Greats.uk", "Sky Cinema Greats"]],
    "SkyCinemaHits.uk@HD": [["Sky.Cinema.Hits.uk", "Sky Cinema Hits"]],
    "SkyCinemaPremiere.uk@HD": [["Sky.Cinema.Premiere.uk", "Sky Cinema Premiere"]],
    "SkyCinemaSciFiHorror.uk@HD": [["Sky.Cinema.Sci.Fi.Horror.uk", "Sky Cinema Sci-Fi and Horror"]],
    "SkyCinemaSelect.uk@HD": [["Sky.Cinema.Select.uk", "Sky Cinema Select"]],
    "SkyCinemaThriller.uk@HD": [["Sky.Cinema.Thriller.uk", "Sky Cinema Thriller"]],
    "SkyComedy.uk@HD": [["Sky.Comedy.uk", "Sky Comedy"]],
    "SkyCrime.uk@HD": [["Sky.Crime.uk", "Sky Crime"]],
    "SkyCrime.uk@Plus1": [["Sky.Crime.uk", "Sky Crime"]],
    "SkyDocumentaries.uk@HD": [["Sky.Documentaries.uk", "Sky Documentaries"]],
    "SkyHistory.uk@HD": [["Sky.History.uk", "Sky History"]],
    "SkyHistory.uk@Plus1": [["Sky.History.uk", "Sky History"]],
    "SkyHistory2.uk@HD": [["Sky.History.2.uk", "Sky History 2"]],
    "SkyKids.uk@HD": [["Sky.Kids.uk", "Sky Kids"]],
    "SkyMax.uk@HD": [["Sky.Max.uk", "Sky One HD"]],
    "SkyMix.uk@HD": [["Sky.Mix.uk", "Sky Mix"]],
    "SkyNature.uk@HD": [["Sky.Nature.uk", "Sky Nature"]],
    "SkyNews.uk@HD": [["Sky.News.uk", "Sky News"]],
    "SkyReplay.uk@SD": [["Sky.Replay.uk", "Sky Replay"]],
    "SkySciFi.uk@HD": [["Sky.Sci.Fi.uk", "Sky Sci-Fi"]],
    "SkyShowcase.uk@HD": [["Sky.One.uk", "Sky Showcase"]],
    "SkySportsBoxOffice.uk@HD": [["Sky.Sports.Box.Office.uk", "Sky Sports Box Office"]],
    "SkySportsCricket.uk@HD": [["Sky.Sports.Cricket.uk", "Sky Sports Cricket"]],
    "SkySportsDarts.uk@HD": [["Sky.Sports.Darts.uk", "Sky Sports Darts"]],
    "SkySportsDarts.uk@UltraHDR": [["Sky.Sports.Darts.uk", "Sky Sports Darts"]],
    "SkySportsF1.uk@HD": [["Sky.Sports.F1.uk", "Sky Sports F1"]],
    "SkySportsF1.uk@UltraHDR": [["Sky.Sports.F1.uk", "Sky Sports F1"]],
    "SkySportsFootball.uk@HD": [["Sky.Sports.Football.uk", "Sky Sports Football"]],
    "SkySportsGolf.uk@HD": [["Sky.Sports.Golf.uk", "Sky Sports Golf"]],
    "SkySportsMainEvent.uk@HD": [["Sky.Sports.Main.Event.uk", "Sky Sports Main Event"]],
    "SkySportsMainEvent.uk@UltraHDR": [["Sky.Sports.Main.Event.uk", "Sky Sports Main Event"]],
    "SkySportsMix.uk@HD": [["Sky.Sports.Mix.uk", "Sky Sports Mix"]],
    "SkySportsNFL.uk@HD": [["Sky.Sports.NFL.uk", "Sky Sports NFL"]],
    "SkySportsNews.uk@HD": [["Sky.Sports.News.uk", "Sky Sports News"]],
    "SkySportsPlus.uk@HD": [["Sky.Sports.Plus.uk", "Sky Sports+"]],
    "SkySportsPremierLeague.uk@HD": [["Sky.Sports.Premier.League.uk", "Sky Sports Premier League"]],
    "SkySportsRacing.uk@HD": [["Sky.Sports.Racing.uk", "Sky Sports Racing"]],
    "SkySportsTennis.uk@HD": [["Sky.Sports.Tennis.uk", "Sky Sports Tennis"]],
    "SkySportsUltraHD1.uk@UltraHDR": [["Sky.Sports.Ultra.HD1.uk", "Sky Sports Ultra HD 1"]],
    "SkySportsUltraHD2.uk@UltraHDR": [["Sky.Sports.Ultra.HD2.uk", "Sky Sports Ultra HD 2"]],
    "SkyWitness.uk@HD": [["Sky.Witness.uk", "Sky Witness"]],
    "SkyWitness.uk@Plus1": [["Sky.Witness.uk", "Sky Witness"]],
    "SmoothRadio.uk@SD": [["Smooth.uk", "Smooth"]],
    "SonyMax.uk@HD": [["Sony.MAX.uk", "Sony Max"]],
    "TBNUK.uk@SD": [["TBN.UK.uk", "TBN UK"]],
    "TJC.uk@HD": [["TJC.uk", "TJC"]],
    "TLC.uk@HD": [["TLC.uk", "TLC"]],
    "TLC.uk@Plus1": [["TLC.uk", "TLC"]],
    "TNTSports1.uk@HD": [["TNT.Sports.1.uk", "TNT Sports 1"]],
    "TNTSports10.uk@HD": [["TNT.Sports.10.uk", "TNT Sports 10"]],
    "TNTSports2.uk@HD": [["TNT.Sports.2.uk", "TNT Sports 2"]],
    "TNTSports3.uk@HD": [["TNT.Sports.3.uk", "TNT Sports 3"]],
    "TNTSports4.uk@HD": [["TNT.Sports.4.uk", "TNT Sports 4"]],
    "TNTSports5.uk@HD": [["TNT.Sports.5.uk", "TNT Sports 5"]],
    "TNTSports6.uk@HD": [["TNT.Sports.6.uk", "TNT Sports 6"]],
    "TNTSports7.uk@HD": [["TNT.Sports.7.uk", "TNT Sports 7"]],
    "TNTSports8.uk@HD": [["TNT.Sports.8.uk", "TNT Sports 8"]],
    "TNTSports9.uk@HD": [["TNT.Sports.9.uk", "TNT Sports 9"]],
    "TNTSportsBoxOffice.uk@HD": [["TNT.Sports.Box.Office.uk", "TNT Sports Box Office"]],
    "TNTSportsBoxOffice2.uk@HD": [["TNT.Sports.Box.Office.2.uk", "TNT Sports Box Office 2"]],
    "TNTSportsUltimate.uk@SD": [["TNT.Sports.Ultimate.uk", "TNT Sports Ultimate"]],
    "TVOne.uk@SD": [["TV.One.uk", "TV One"]],
    "TVWarehouse.uk@Plus1": [["TV.Warehouse.uk", "TV Warehouse"]],
    "TVWarehouse.uk@SD": [["TV.Warehouse.uk", "TV Warehouse"]],
    "TakbeerTV.uk@SD": [["Takbeer.TV.uk", "Takbeer TV"]],
    "TalkBirmingham.uk@SD": [["Birmingham.TV.uk", "Birmingham TV"]],
    "TalkBristol.uk@SD": [["Bristol.TV.uk", "Bristol TV"]],
    "TalkCardiff.uk@SD": [["Cardiff.TV.uk", "Cardiff TV"]],
    "TalkLeeds.uk@SD": [["Leeds.TV.uk", "Leeds TV"]],
    "TalkLiverpool.uk@SD": [["Liverpool.TV.uk", "Liverpool TV"]],
    "TalkNorthWales.uk@SD": [["North.Wales.TV.uk", "North Wales TV"]],
    "TalkTV.uk@HD": [["Talk.uk", "Talk"]],
    "TalkTeesside.uk@SD": [["Teesside.TV.uk", "Teesside TV"]],
    "TalkTyneWear.uk@SD": [["Talk.Tyne.Wear.uk", "Tyne & Wear TV"]],
    "TalkingPicturesTV.uk@SD": [["Talking.Pictures.TV.uk", "Talking Pictures TV"]],
    "TelevisionX.uk@SD": [["Television.X.uk", "Television X"]],
    "ThatSDanceFreeview.uk@SD": [["That.S.Dance.Freeview.uk", "That's Dance (Freeview)"]],
    "ThatSDanceMCRAndSky.uk@SD": [["That.S.Dance.MCR.And.Sky.uk", "That's Dance (MCR and Sky)"]],
    "ThatSFabulous.uk@SD": [["That.s.Fabulous.uk", "That's Fabulous"]],
    "ThatSFabulousMCR.uk@SD": [["That.S.Fabulous.MCR.uk", "That's Fabulous MCR"]],
    "ThatSMelody.uk@SD": [["That.s.Melody.uk", "That's Melody"]],
    "ThatSMelodyMCR.uk@SD": [["That.S.Melody.MCR.uk", "That's Melody MCR"]],
    "ThatSTV3.uk@SD": [["That.s.TV.3.uk", "That's TV 3"]],
    "ThatSTVMCR.uk@SD": [["That.STVMCR.uk", "That's TV MCR"]],
    "Thats20thCentury.uk@MCRFreeview": [["That.s.20th.Century.uk", "That's 20th Century"]],
    "Thats20thCentury.uk@SD": [["That.s.20th.Century.uk", "That's 20th Century"]],
    "Thats60s.uk@MCRFreeview": [["That.s.60s.uk", "That's 60s"]],
    "Thats60s.uk@SD": [["That.s.60s.uk", "That's 60s"]],
    "Thats70s.uk@SD": [["That.s.70s.uk", "That's 70s"]],
    "Thats90s.uk@SD": [["That.s.90s.uk", "That's 90s"]],
    "ThatsClassics.uk@SD": [["That.s.Classics.uk", "That's Classics"]],
    "ThatsEntertainment.uk@SD": [["That.s.Entertainment.uk", "That's Entertainment"]],
    "ThatsOldies.uk@MCRFreeview": [["That.s.Oldies.uk", "That's Oldies"]],
    "ThatsTV.uk@Aberdeen": [["That.s.TV.UK.uk", "That's TV UK"]],
    "ThatsTV.uk@Ayrshire": [["That.s.TV.UK.uk", "That's TV UK"]],
    "ThatsTV.uk@Belfast": [["That.s.TV.UK.uk", "That's TV UK"]],
    "ThatsTV.uk@Cambridgeshire": [["That.s.TV.UK.uk", "That's TV UK"]],
    "ThatsTV.uk@Cumbria": [["That.s.TV.UK.uk", "That's TV UK"]],
    "ThatsTV.uk@Glasgow": [["That.s.TV.UK.uk", "That's TV UK"]],
    "ThatsTV.uk@Hampshire": [["That.s.TV.UK.uk", "That's TV UK"]],
    "ThatsTV.uk@Humber": [["That.s.TV.UK.uk", "That's TV UK"]],
    "ThatsTV.uk@Lancashire": [["That.s.TV.UK.uk", "That's TV UK"]],
    "ThatsTV.uk@Lothian": [["That.s.TV.UK.uk", "That's TV UK"]],
    "ThatsTV.uk@Manchester": [["That.s.TV.UK.uk", "That's TV UK"]],
    "ThatsTV.uk@Norfolk": [["That.s.TV.UK.uk", "That's TV UK"]],
    "ThatsTV.uk@NorthYorkshire": [["That.s.TV.UK.uk", "That's TV UK"]],
    "ThatsTV.uk@Oxfordshire": [["That.s.TV.UK.uk", "That's TV UK"]],
    "ThatsTV.uk@SD": [["That.s.TV.UK.uk", "That's TV UK"]],
    "ThatsTV.uk@Solent": [["That.s.TV.UK.uk", "That's TV UK"]],
    "ThatsTV.uk@SouthYorkshire": [["That.s.TV.UK.uk", "That's TV UK"]],
    "ThatsTV.uk@Surrey": [["That.s.TV.UK.uk", "That's TV UK"]],
    "ThatsTV.uk@SwanseaBay": [["That.s.TV.UK.uk", "That's TV UK"]],
    "ThatsTV.uk@Tayside": [["That.s.TV.UK.uk", "That's TV UK"]],
    "ThatsTV.uk@ThamesValley": [["That.s.TV.UK.uk", "That's TV UK"]],
    "ThatsTV.uk@UKManchester": [["That.s.TV.UK.uk", "That's TV UK"]],
    "ThatsTV.uk@Wiltshire": [["That.s.TV.UK.uk", "That's TV UK"]],
    "ThatsTV.uk@York": [["That.s.TV.UK.uk", "That's TV UK"]],
    "ThatsTV2.uk@MCRFreeview": [["That.s.TV2.uk", "That's TV2"]],
    "ThatsTV2.uk@SD": [["That.s.TV2.uk", "That's TV2"]],
    "TimesRadio.uk@SD": [["Times.Radio.uk", "Times Radio"]],
    "TinyPop.uk@Plus1": [["Tiny.Pop.uk", "Tiny Pop"]],
    "TinyPop.uk@SD": [["Tiny.Pop.uk", "Tiny Pop"]],
    "TogetherTV.uk@Plus1": [["Together.TV.uk", "Together TV"]],
    "TogetherTV.uk@SD": [["Together.TV.uk", "Together TV"]],
    "TogetherTVIP.uk@SD": [["Together.TVIP.uk", "Together TV IP"]],
    "Trailblazer.uk@SD": [["Trailblazer.uk", "Trailblazer"]],
    "TrueCrime.uk@Plus1": [["True.Crime.uk", "True Crime"]],
    "TrueCrime.uk@SD": [["True.Crime.uk", "True Crime"]],
    "TrueCrimeXtra.uk@SD": [["True.Crime.Xtra.uk", "True Crime Xtra"]],
    "UAlibi.uk@HD": [["U.Alibi.uk", "U&Alibi HD"]],
    "UAlibi.uk@Plus1": [["Alibi.Plus1.uk", "U&alibi +1"]],
    "UDave.uk@HD": [["U.Dave.uk", "U&Dave HD"]],
    "UDaveJaVu.uk@SD": [["Dave.Ja.Vu.uk", "U&Dave ja vu"]],
    "UDrama.uk@HD": [["Drama.uk", "U&Drama"]],
    "UDrama.uk@Plus1": [["Drama.Plus1.uk", "U&Drama +1"]],
    "UEden.uk@HD": [["Eden.uk", "U&Eden"]],
    "UEden.uk@Plus1": [["Eden.Plus1.uk", "U&Eden +1"]],
    "UGold.uk@HD": [["U.Gold.uk", "U&Gold HD"]],
    "UGold.uk@Plus1": [["Gold.Plus1.uk", "U&Gold +1"]],
    "UTV.uk@HD": [["UTV.uk", "UTV"]],
    "UTV.uk@Plus1": [["UTV.uk", "UTV"]],
    "UW.uk@HD": [["W.uk", "U&W"]],
    "UW.uk@Plus1": [["W.Plus1.uk", "U&W +1"]],
    "UYesterday.uk@HD": [["Yesterday.uk", "U&Yesterday"]],
    "UYesterday.uk@Plus1": [["Yesterday.Plus1.uk", "U&Yesterday +1"]],
    "UtsavBharat.uk@SD": [["Utsav.Bharat.uk", "Utsav Bharat"]],
    "UtsavPlus.uk@HD": [["Utsav.Plus.uk", "Utsav Plus"]],
    "VirginRadio.uk@SD": [["Virgin.Radio.uk", "Virgin Radio"]],
    "WedotvBigStories.uk@SD": [["wedotv.Big.Stories.uk", "wedotv Big Stories"]],
    "WedotvMoviesUK.uk@SD": [["wedotv.Movies.uk", "wedotv Movies UK"]],
    "WildEarth.uk@SD": [["WildEarth.uk", "WildEarth"]],
    "XXXGirlGirl.uk@SD": [["XXX.Girl.Girl.uk", "XXX Girl Girl"]],
    "XpandedTV.uk@SD": [["Xpanded.TV.uk", "Xpanded TV"]],
    "ZeeTVUK.uk@HD": [["Zee.TVUK.uk", "Zee TV HD"]],
    "talkSPORT.uk@SD": [["talkSPORT.uk", "talkSPORT"]],
}

UK_ALIAS_SPECS = []

def add_uk_layer():
    src_channels = {}
    progs = {}
    for code, url in UK_SOURCES.items():
        try:
            chs, prs = load_source_bytes(fetch(url))
        except Exception as e:
            print(f"FALHA {code} {url}: {e}", file=sys.stderr)
            continue
        src_channels[code] = chs
        for chid, lst in prs.items():
            progs[(code, chid)] = lst
        gc.collect()
    for final_id, spec in UK_MAP.items():
        display = spec["display"]
        first_src_ch = None
        for code, src_id in spec["sources"]:
            if first_src_ch is None:
                first_src_ch = src_channels.get(code, {}).get(src_id)
        ensure_channel(final_id, display, first_src_ch)
        total = 0
        for code, src_id in spec["sources"]:
            n = 0
            for prb in progs.get((code, src_id), []):
                n += add_programme(ET.fromstring(prb), final_id, skip_placeholders=True)
            total += n
            report.append((final_id, f"{code}:{src_id}", n))
        for alias_id in spec.get("aliases", []):
            if alias_id != final_id:
                UK_ALIAS_SPECS.append((alias_id, final_id, display))
    print(f"UK camada: {len(UK_MAP)} canais finais processados")

def add_uk_guide():
    guide_path = None
    for d in GUIDE_DIRS:
        if d:
            cand = os.path.join(d, "guide-uk.xml")
            if os.path.exists(cand):
                guide_path = cand
                break
    if not guide_path:
        print("SEM GUIA UK guide-uk.xml", file=sys.stderr)
        return
    id_map = dict(UK_GUIDE_MAP)
    src_channels = {}
    try:
        for kind, el in stream_items(guide_path):
            if kind == "channel":
                src_channels[el.get("id")] = el
            else:
                break
    except Exception as e:
        print(f"FALHA GUIA UK {guide_path}: {e}", file=sys.stderr)
        return
    for cid, ch in src_channels.items():
        if cid in id_map:
            continue
        dn = ch.find("display-name")
        display = (dn.text or "").strip() if dn is not None else ""
        final_id = normalize_uk_guide_id(cid)
        if not display:
            display = final_id[:-3].replace(".", " ")
        id_map[cid] = [(final_id, display)]
    n = add_mapped(guide_path, id_map, "guide-uk.xml")
    print("guide-uk.xml programas mapeados:", n)

add_uk_layer()
add_uk_guide()
for _alias_id, _final_id, _display in UK_ALIAS_SPECS:
    ensure_channel(_alias_id, _display, channels.get(_final_id))
    _n = 0
    for _pr in [p for p in programmes if p[0] == _final_id]:
        _n += add_programme(ET.fromstring(_pr[2]), _alias_id)
    report.append((_alias_id, f"alias:{_final_id}", _n))


# ===== Camadas finais combinadas: NOS, BR alternativas, Pluto =====
import re as _re
GUIDE_DIR_FINAL = os.environ.get("EPG_IPTV_GUIDES") or next((d for d in GUIDE_DIRS if d and os.path.isdir(d)), "")

def _rebuild_interval_state():
    global intervals, kept_by_interval, seen, filler_intervals, filler_by_interval
    intervals = {}; kept_by_interval = {}; seen = set()
    filler_intervals = {}; filler_by_interval = {}
    for idx, (cid, start_s, blob) in enumerate(programmes):
        el = ET.fromstring(blob)
        st = parse_dt(el.get("start", "")); sp = parse_dt(el.get("stop", ""))
        if st is None: continue
        if sp is None or sp <= st: sp = st + timedelta(minutes=30)
        if _eh_preenchimento_el(el, _display_canal(cid)):
            filler_intervals.setdefault(cid, []).append((st, sp))
            filler_by_interval.setdefault(cid, {})[(st, sp)] = idx
        else:
            intervals.setdefault(cid, []).append((st, sp))
            kept_by_interval.setdefault(cid, {})[(st, sp)] = idx
        seen.add((cid, el.get("start"), el.get("stop")))
    for cid in intervals: intervals[cid].sort()
    for cid in filler_intervals: filler_intervals[cid].sort()


# ===== Camada francesa: alternativas com resumos reais =====
# FR_MAP: final_id -> [(fonte, id_origem), ...] por ordem de
# preferência. Fontes provadas a 19 de Dezembro de 2026 com
# títulos reais e mais resumos do que a FR1. A FR1 preenche
# falhas no fim. Programas limitados aos elementos que o
# TiviMate mostra.
FR_SOURCES = {
    "XMLTVFR": "https://xmltvfr.fr/xmltv/xmltv.xml.gz",
    "ORANGE_FR": "https://raw.githubusercontent.com/riverpso/epg/main/epg-orange.fr.xml.gz",
    "CANAL_PLUS": "https://raw.githubusercontent.com/riverpso/epg/main/epg-canal-plus.fr.xml.gz",
    "PLUTO": "https://raw.githubusercontent.com/riverpso/epg/main/epg-pluto.xml.gz",
    "NOS": "https://raw.githubusercontent.com/riverpso/epg/main/epg-nos.pt.xml.gz",
    "VODAFONE": "https://raw.githubusercontent.com/riverpso/epg/main/epg-vodafone.pt.xml.gz",
    "ORANGE_ES": "https://raw.githubusercontent.com/riverpso/epg/main/epg-orange.es.xml.gz",
    "MOVISTAR": "https://raw.githubusercontent.com/riverpso/epg/main/epg-movistar.es.xml.gz",
    "SKY_IT": "https://raw.githubusercontent.com/riverpso/epg/main/epg-sky.it.xml.gz",
    "FR1": "https://epgshare01.online/epgshare01/epg_ripper_FR1.xml.gz",
}

FR_MAP = {
    "Télénantes.fr": [("XMLTVFR", "Telenantes.fr")],
    "TV.RENNES.35.fr": [("XMLTVFR", "TVRennes35Bretagne.fr")],
    "Men's.Up.TV.fr": [("XMLTVFR", "MensUpTV.fr")],
    "TL7.fr": [("XMLTVFR", "TL7SaintEtienne.fr")],
    "Canal.32.fr": [("XMLTVFR", "Canal32.fr")],
    "TV.Vendée.fr": [("XMLTVFR", "TVVendee.fr")],
    "Val.de.Loire.TV.fr": [("XMLTVFR", "TVTours.fr")],
    "Pulaagu.fr": [("XMLTVFR", "Pulaagu.fr")],
    "BBC.NEWS.fr": [("XMLTVFR", "BBCWorldNews.uk")],
    "A.BOLA.TV.fr": [("XMLTVFR", "ABOLATV.pt")],
    "2M.Maroc.fr": [("XMLTVFR", "2MMonde.fr")],
    "Canal.Q.fr": [("XMLTVFR", "CanalQ.pt")],
    "Vosges.tv.fr": [("XMLTVFR", "VosgesTV.fr")],
    "CHERIFLA.TV.fr": [("XMLTVFR", "CheriflaTV.af")],
    "Mezzo.Live.HD.fr": [("XMLTVFR", "MezzoLiveHD.fr")],
    "Mezzo.fr": [("XMLTVFR", "Mezzo.fr")],
    "BFM.Business.fr": [("XMLTVFR", "BFMBusiness.fr")],
    "BBLACK.Caribbean.fr": [("XMLTVFR", "BBlackCaribbean.fr")],
    "CRTV.fr": [("XMLTVFR", "CRTV.af")],
    "2STV.fr": [("XMLTVFR", "2STV.sn")],
    "CDIRECT.fr": [("XMLTVFR", "Cdirect.af")],
    "Trace.Toca.fr": [("XMLTVFR", "TraceToca.fr")],
    "Equidia.fr": [("XMLTVFR", "Equidia.fr")],
    "Melody.d'Afrique.fr": [("XMLTVFR", "MelodyDAfrique.af")],
    "France.3.-.Corse.fr": [("XMLTVFR", "France3CorseViaStella.fr")],
    "BFM.Grand.Lille.fr": [("XMLTVFR", "BFMGrandLille.fr")],
    "BFM.TV.fr": [("XMLTVFR", "BFMTV.fr")],
    "Arte.Allemand.fr": [("XMLTVFR", "Arte.de")],
    "TV8.Moselle-Est.fr": [("XMLTVFR", "TV8MoselleEst.fr")],
    "Fashion.TV.fr": [("XMLTVFR", "FashionTV.fr")],
    "RTI.1.fr": [("XMLTVFR", "RTI1.ci")],
    "CANAL+LIVE.4.fr": [("XMLTVFR", "CanalPlusLive4.fr")],
    "CANAL+LIVE.6.fr": [("XMLTVFR", "CanalPlusLive6.fr")],
    "beIN.SPORTS.MAX.10.fr": [("XMLTVFR", "beINSPORTSMAX10.fr")],
    "BFM.Lyon.fr": [("XMLTVFR", "TeleLyonMetropole.fr")],
    "TECH.and.CO.fr": [("XMLTVFR", "01TV.fr")],
    "France.24.Anglais.fr": [("ORANGE_FR", "France24.fr@English")],
    "i24.news.fr": [("CANAL_PLUS", "i24NEWSFrench.il@SD"), ("XMLTVFR", "I24news.fr")],
    "CNBC.Europe.fr": [("ORANGE_FR", "CNBCEurope.uk@SD")],
    "RFM.TV.fr": [("CANAL_PLUS", "RFMTV.fr@SD")],
    "NRJ.Hits.fr": [("CANAL_PLUS", "NRJHits.fr@SD")],
    "beIN.SPORTS.MAX.8.fr": [("CANAL_PLUS", "beINSportsMax8.qa@France")],
    "beIN.SPORTS.MAX.9.fr": [("CANAL_PLUS", "beINSportsMax9.qa@France")],
    "EXPLORE.fr": [("PLUTO", "PlutoTVExplore.de")],
    "Record.News.fr": [("PLUTO", "PlutoTVRecordNews.br")],
    "CNN.International.fr": [("PLUTO", "CNNInternational.de")],
    "24h.fr": [("ORANGE_ES", "24Horas.es@SD"), ("NOS", "24Horas.pt")],
    "TVE.fr": [("NOS", "TVEInternacionalEuropeAsia.pt"), ("VODAFONE", "TVEInternacional.pt")],
    "Benfica.TV.fr": [("NOS", "BenficaTV.pt")],
    "Rai.Uno.fr": [("VODAFONE", "Rai1.pt"), ("SKY_IT", "Rai1.it@HD")],
    "ANDALUCIA.TV.fr": [("ORANGE_ES", "11200")],
    "TVG.EUROPA.fr": [("MOVISTAR", "GaliciaTVEuropa.es@SD")],
    "franceinfo:.fr": [("FR1", "France.info.fr")],
}

_FR_MANTER = {"title", "sub-title", "desc", "category", "episode-num", "date", "rating"}

def _fr_limpar(el):
    for child in list(el):
        if child.tag not in _FR_MANTER:
            el.remove(child)
    return el

def add_fr_layer():
    src_channels = {}
    progs = {}
    needed = {code for lst in FR_MAP.values() for code, _sid in lst}
    needed.add("FR1")
    for code in sorted(needed):
        url = FR_SOURCES[code]
        try:
            chs, prs = load_source_bytes(fetch(url))
        except Exception as e:
            print(f"FALHA FR {code} {url}: {e}", file=sys.stderr)
            continue
        src_channels[code] = chs
        for chid, lst in prs.items():
            progs[(code, chid)] = lst
        gc.collect()
    # Só finais com programas dadores são limpos e repostos;
    # restantes mantêm a grelha FR1 da base.
    finals = set()
    for final_id, lst in FR_MAP.items():
        for code, src_id in lst:
            if progs.get((code, src_id)):
                finals.add(final_id)
                break
    print(f"FR com programas dadores em {len(finals)} finais; restantes mantêm a grelha anterior")
    if not finals:
        return
    programmes[:] = [p for p in programmes if p[0] not in finals]
    _rebuild_interval_state()
    for final_id, lst in FR_MAP.items():
        if final_id not in finals:
            continue
        display = _display_canal(final_id) or final_id[:-3].replace(".", " ")
        first_src_ch = None
        for code, src_id in lst:
            if first_src_ch is None:
                first_src_ch = src_channels.get(code, {}).get(src_id)
        ensure_channel(final_id, display, first_src_ch)
        total = 0
        for code, src_id in lst:
            n = 0
            for prb in progs.get((code, src_id), []):
                n += add_programme(_fr_limpar(ET.fromstring(prb)), final_id, skip_placeholders=True)
            total += n
            report.append((final_id, f"FR:{code}:{src_id}", n))
        # FR1 preenche falhas com a mesma limpeza de elementos.
        if final_id != "franceinfo:.fr":
            n = 0
            for prb in progs.get(("FR1", final_id), []):
                n += add_programme(_fr_limpar(ET.fromstring(prb)), final_id, skip_placeholders=True)
            total += n
            report.append((final_id, f"FR:FR1:{final_id}", n))
        print(f"FR {final_id}: {total} programas")

add_fr_layer()


def add_nos_layer():
    import json as _json
    mapa = _json.load(open(os.environ.get("EPG_MAPA_NOS", os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "iptv-org-overlay", "mapa-nos.json")), encoding="utf-8"))
    mapping = mapa["mapping"]; names = mapa.get("names", {})
    finals = {v["final"] for v in mapping.values()}
    # NOS prioritária apenas onde a NOS traz programas: primeiro conta os
    # programas NOS por final; só esses finais são limpos e repostos.
    _nos_path = os.path.join(GUIDE_DIR_FINAL, "guide-nos.xml")
    if not os.path.exists(_nos_path):
        print(f"FALHA GUIA guide-nos.xml: guia NOS ausente em {_nos_path}", file=sys.stderr)
        return
    _nos_counts = Counter()
    try:
        _nos_iter = list(stream_items(_nos_path))
    except Exception as _e:
        print(f"FALHA GUIA guide-nos.xml: {_e}", file=sys.stderr)
        return
    for _kind, _el in _nos_iter:
        if _kind == "programme" and _el.get("channel") in mapping:
            _t = _el.find("title"); _tt = ((_t.text or "") if _t is not None else "").strip()
            if _tt not in PLACEHOLDER_TITLES:
                _nos_counts[mapping[_el.get("channel")]["final"]] += 1
    finals = {f for f in finals if _nos_counts.get(f, 0) > 0}
    print(f"NOS com programas em {len(finals)} finais; restantes mantêm a grelha anterior")
    before = len(programmes)
    programmes[:] = [p for p in programmes if p[0] not in finals]
    _rebuild_interval_state()
    id_map = {}
    for src, v in mapping.items():
        id_map[src] = [(v["final"], names.get(src, v["final"]))]
    n = add_mapped(os.path.join(GUIDE_DIR_FINAL, "guide-nos.xml"), id_map, "guide-nos.xml")
    print(f"NOS camada: {len(mapping)} canais mapeados, {n} programas (removidos {before-len(programmes)} anteriores dos finais NOS)")
    # aliases NOS declarados no mapa
    for src, v in mapping.items():
        for al in v.get("aliases", []):
            ensure_channel(al, names.get(src, al), channels.get(v["final"]))
            nn = 0
            for pr in [q for q in programmes if q[0] == v["final"]]:
                nn += add_programme(ET.fromstring(pr[2]), al)
            print(f"ALIAS NOS {al} <- {v['final']}: {nn}")

BR_ALT_EXCLUDE_FINALS = {"SundanceTV.br", "MaxUp.br", "StarLife.br", "NatGeoWild.br", "MixTV.br", "FX.br", "Max.br", "MaxPrime.br", "Max.Prime.br", "Sundance.TV.br"}
BR_ALT_GENERIC = {"Biblical Messages, Prayers and Faith Concentrations"}

def add_brazil_alt_guides():
    files = ["guide-br-alt-oficiais.xml", "guide-br-alt-mi.xml", "guide-br-alt-mi2.xml",
             "guide-br-alt-vivoplay.xml", "guide-br-alt-agregadores.xml",
             "guide-br-alt-mi-retry.xml", "guide-br-sky-oi.xml"]
    for fn in files:
        path = os.path.join(GUIDE_DIR_FINAL, fn)
        if not os.path.exists(path):
            print(f"BR ALT ausente: {fn}", file=sys.stderr); continue
        src_channels = {}
        for kind, el in stream_items(path):
            if kind == "channel": src_channels[el.get("id")] = el
            else: break
        id_map = {}
        for cid, ch in src_channels.items():
            if cid in BR_GUIDE_MAP:
                tg = [(f, d) for f, d in BR_GUIDE_MAP[cid] if f not in BR_ALT_EXCLUDE_FINALS]
                if tg: id_map[cid] = tg
                continue
            dn = ch.find("display-name")
            display = (dn.text or "").strip() if dn is not None else ""
            final_id = normalize_br_guide_id(cid)
            if final_id in BR_ALT_EXCLUDE_FINALS: continue
            if not display: display = final_id[:-3].replace(".", " ")
            id_map[cid] = [(final_id, display)]
        # passagem com filtro de títulos genéricos
        counts = Counter()
        for src, targets in id_map.items():
            for new_id, display in targets:
                ensure_channel(new_id, display, src_channels.get(src))
        for kind, el in stream_items(path):
            if kind != "programme": continue
            src = el.get("channel")
            if src not in id_map: continue
            t = el.find("title"); tt = ((t.text or "") if t is not None else "").strip()
            if tt in BR_ALT_GENERIC: continue
            for new_id, _d in id_map[src]:
                if new_id == "Golf.Channel.br" and tt in ("Golf", "Programação", "Programa", ""): continue
                counts[new_id] += add_programme(el, new_id, skip_placeholders=True)
        print(f"BR ALT {fn}: {sum(counts.values())} programas em {len([c for c in counts if counts[c]>0])} canais")

def _norm_name(s):
    s = _re.sub(r"[^a-z0-9 ]", " ", (s or "").lower())
    s = _re.sub(r"\b(hd|sd|uhd|4k|fhd)\b", " ", s)
    return _re.sub(r"\s+", " ", s).strip()

PLUTO_COUNTRIES = [("au","au"),("br","br"),("ca","ca"),("de","de"),("dk","dk"),("es","es"),
                   ("fi","fi"),("fr","fr"),("it","it"),("latam","mx"),("no","no"),("se","se"),("uk","uk")]

def add_pluto_layers():
    for cc, sfx in PLUTO_COUNTRIES:
        path = os.path.join(GUIDE_DIR_FINAL, f"guide-pluto-{cc}.xml")
        if not os.path.exists(path):
            print(f"PLUTO ausente: {cc}", file=sys.stderr); continue
        src_channels = {}
        for kind, el in stream_items(path):
            if kind == "channel": src_channels[el.get("id")] = el
            else: break
        # índice de finais existentes com o mesmo sufixo, por nome normalizado
        existing = {}
        for cid, ch in channels.items():
            if cid.endswith("." + sfx):
                dn = ch.find("display-name")
                existing[_norm_name(dn.text if dn is not None else cid)] = cid
        id_map = {}; merged = 0; created = 0
        for cid, ch in src_channels.items():
            dn = ch.find("display-name")
            display = (dn.text or "").strip() if dn is not None else ""
            key = _norm_name(display)
            if key and key in existing:
                id_map[cid] = [(existing[key], display)]; merged += 1
            else:
                core = cid.split("@")[0]
                if not core.endswith("." + sfx):
                    core = _re.sub(r"\.[a-z]{2}$", "", core) + "." + sfx
                if not display: display = core[:-(len(sfx)+1)].replace(".", " ")
                id_map[cid] = [(core, display)]; created += 1
        for _tgts in id_map.values():
            for _fid, _disp in _tgts:
                PLUTO_FINAIS.add(_fid)
        n = add_mapped(path, id_map, f"pluto-{cc}")
        print(f"PLUTO {cc}: {n} programas, {merged} fundidos em canais existentes, {created} canais próprios")

add_nos_layer()
add_brazil_alt_guides()
add_pluto_layers()
# Enriquecimento Pluto pela API perante resumos a 255 caracteres;
# o enriquecimento a partir das guias da recolha entra na fusão
# de add_programme por substituição perante prefixo estrito.
_pluto_api_enriquecidos, _pluto_desc_255 = _enriquecer_pluto_api()
print(f"PLUTO API: {_pluto_api_enriquecidos} programas enriquecidos; desc_255_restantes={_pluto_desc_255}")

# Remoção de canais britânicos extintos com grelha residual nas fontes
for _dead, _why in (("London.Live.uk", "encerrado a 19/01/2025, substituído pelo London TV"),
                    ("5.SELECT.uk", "encerrado a 21/10/2026, substituído pelo 5DRAMA")):
    if _dead in channels:
        del channels[_dead]
        programmes[:] = [p for p in programmes if p[0] != _dead]
        print(f"REMOVIDO {_dead}: {_why}")
_rebuild_interval_state()

# Snapshot of base programmes for aliases (applied after operator guides).
by_channel = {}
for p in programmes:
    by_channel.setdefault(p[0], []).append(p)

# iptv-org guides
guide_dir = None
for d in GUIDE_DIRS:
    if d and os.path.isdir(d):
        guide_dir = d
        break
if guide_dir:
    print("Guias iptv-org:", guide_dir)
    combined_path = os.path.join(guide_dir, "guide.xml")
    if os.path.exists(combined_path):
        combined_map = {}
        for id_map in IPTV_MAP.values():
            for src, targets in id_map.items():
                merged = combined_map.setdefault(src, [])
                for target in targets:
                    if target not in merged:
                        merged.append(target)
        try:
            n = add_mapped(combined_path, combined_map, "guide.xml")
            print("guide.xml programas mapeados:", n)
        except Exception as e:
            print(f"FALHA GUIA guide.xml: {e}", file=sys.stderr)
    for filename, id_map in IPTV_MAP.items():
        path = os.path.join(guide_dir, filename)
        if not os.path.exists(path):
            continue
        n = add_mapped(path, id_map, filename)
        print(filename, "programas mapeados:", n)
else:
    print("SEM PASTA DE GUIAS iptv-org", file=sys.stderr)

# epgshare alias-only extracts (fill gaps left by operator guides)
for code, url, id_map in EXTRA:
    try:
        data = fetch(url)
    except Exception as e:
        print(f"FALHA {code} {url}: {e}", file=sys.stderr)
        continue
    n = add_mapped(data, id_map, code)
    del data
    gc.collect()
    print(code, "alias programas:", n)

# Base aliases (fill gaps left by guides and extracts)
for src, targets in BASE_ALIASES.items():
    src_progs = by_channel.get(src, [])
    for new_id, display in targets:
        ensure_channel(new_id, display, channels.get(src))
        n = 0
        for pr in src_progs:
            n += add_programme(ET.fromstring(pr[2]), new_id)
        report.append((new_id, f"base:{src}", n))

# Kuriakos Cine official weekly schedule
def add_kuriakos_cine():
    new_id, display = "Kuriakos.Cine.pt", "Kuriakos Cine"
    ensure_channel(new_id, display, channels.get("Kuriakos.TV.pt"))
    try:
        page = fetch_text("https://kuriakos-cine.com/")
    except Exception as e:
        print(f"FALHA Kuriakos Cine: {e}", file=sys.stderr)
        report.append((new_id, "kuriakos-cine.com", 0))
        return
    controls = []
    for cid, day in re.findall(r'aria-controls="(elementor-tab-content-\d+)"[^>]*>(SEGUNDA|TERÇA|QUARTA|QUINTA|SEXTA|SÁBADO|DOMINGO)</div>', page):
        if (cid, day) not in controls:
            controls.append((cid, day))
    weekday = {"SEGUNDA": 0, "TERÇA": 1, "QUARTA": 2, "QUINTA": 3, "SEXTA": 4, "SÁBADO": 5, "DOMINGO": 6}
    positions = sorted((page.find('id="' + cid + '"'), cid, day) for cid, day in controls)
    schedules = {}
    for i, (idx, cid, day) in enumerate(positions):
        end = positions[i + 1][0] if i + 1 < len(positions) else len(page)
        block = page[idx:end]
        text = html.unescape(re.sub(r"<[^>]+>", "\n", block))
        items = []
        for line in text.splitlines():
            line = re.sub(r"\s+", " ", line).strip()
            m = re.match(r"^(\d{2}):(\d{2})\s*[–-]\s*(.+)$", line)
            if m:
                items.append((int(m.group(1)), int(m.group(2)), m.group(3).strip()))
        schedules[weekday[day]] = items
    tz = ZoneInfo("Europe/Lisbon")
    start_date = (now - timedelta(days=1)).astimezone(tz).date()
    n = 0
    for offset in range(0, 10):
        d = start_date + timedelta(days=offset)
        items = schedules.get(d.weekday(), [])
        for j, (hh, mm, title) in enumerate(items):
            start = datetime(d.year, d.month, d.day, hh, mm, tzinfo=tz)
            if j + 1 < len(items):
                nh, nm, _ = items[j + 1]
                stop = datetime(d.year, d.month, d.day, nh, nm, tzinfo=tz)
                if stop <= start:
                    stop += timedelta(days=1)
            else:
                stop = datetime(d.year, d.month, d.day, tzinfo=tz) + timedelta(days=1)
            if not (win_start <= start.astimezone(timezone.utc) <= win_end):
                continue
            pr = ET.Element("programme", {"start": fmt_dt(start), "stop": fmt_dt(stop), "channel": new_id})
            t = ET.SubElement(pr, "title", {"lang": "pt"})
            t.text = title
            c = ET.SubElement(pr, "category", {"lang": "pt"})
            c.text = "Religião"
            n += add_programme(pr, new_id)
    report.append((new_id, "kuriakos-cine.com", n))
    print("Kuriakos Cine programas:", n)

add_kuriakos_cine()

# Antena radios from MyRadioOnline schema events
def add_radio(slug, new_id, display):
    ensure_channel(new_id, display)
    try:
        page = fetch_text(f"https://myradioonline.pt/{slug}/programacao")
    except Exception as e:
        print(f"FALHA rádio {slug}: {e}", file=sys.stderr)
        report.append((new_id, f"myradioonline.pt/{slug}", 0))
        return
    m = re.search(r'<meta itemprop="image" content="([^"]+)"', page)
    if m and channels[new_id].find("icon") is None:
        ET.SubElement(channels[new_id], "icon", {"src": html.unescape(m.group(1))})
    events = re.findall(
        r'<span class="tt_time[^"]*" itemprop="startDate" content="([^"]+)">.*?<span itemprop="name">(.*?)</span><meta itemprop="endDate" content="([^"]+)">(.*?)(?=<div itemscope itemtype="https://schema.org/BroadcastEvent"|\Z)',
        page,
        re.S,
    )
    n = 0
    for start_s, title_html, stop_s, rest in events:
        try:
            start = datetime.fromisoformat(start_s)
            stop = datetime.fromisoformat(stop_s)
        except Exception:
            continue
        if stop <= start:
            stop = start + timedelta(minutes=30)
        title = html.unescape(re.sub(r"<[^>]+>", "", title_html)).strip()
        if not title:
            continue
        desc_m = re.search(r'<span itemprop="description">(.*?)</span>', rest, re.S)
        desc = html.unescape(re.sub(r"<[^>]+>", " ", desc_m.group(1))).strip() if desc_m else ""
        desc = re.sub(r"\s+", " ", desc)
        pr = ET.Element("programme", {"start": fmt_dt(start), "stop": fmt_dt(stop), "channel": new_id})
        t = ET.SubElement(pr, "title", {"lang": "pt"})
        t.text = title
        if desc:
            d = ET.SubElement(pr, "desc", {"lang": "pt"})
            d.text = desc
        c = ET.SubElement(pr, "category", {"lang": "pt"})
        c.text = "Rádio"
        n += add_programme(pr, new_id)
    report.append((new_id, f"myradioonline.pt/{slug}", n))
    print(display, "programas:", n)

add_radio("antena-1", "Antena.1.pt", "Antena 1")
add_radio("antena-2", "Antena.2.pt", "Antena 2")
add_radio("antena-3", "Antena.3.pt", "Antena 3")

# Tudonumclick fallback for channels whose operator source is unavailable.
def add_tudonumclick(slug, new_id, display, category):
    counts_now = Counter(p[0] for p in programmes)
    if counts_now[new_id] > 0:
        report.append((new_id, f"tudonumclick.com/{slug}", 0))
        return
    ensure_channel(new_id, display)
    weekday_slugs = ["segunda", "terca", "quarta", "quinta", "sexta", "sabado", "domingo"]
    schedules = {}
    for wd, wslug in enumerate(weekday_slugs):
        try:
            page = fetch_text(f"https://tudonumclick.com/programacao-tv/{slug}/{wslug}/")
        except Exception as e:
            print(f"FALHA tudonumclick {slug}/{wslug}: {e}", file=sys.stderr)
            continue
        items = []
        for m in re.finditer(r"<b>(\d{2}):(\d{2}) às (\d{2}):(\d{2})</b>.*?<b class=\"ml10 dib\">(.*?)</b>(?:.*?<p class=\"fs16 p10 channel_desc[^\"]*\">(.*?)</p>)?", page, re.S):
            title = html.unescape(re.sub(r"<[^>]+>", "", m.group(5))).strip()
            desc = html.unescape(re.sub(r"<[^>]+>", " ", m.group(6) or "")).strip()
            desc = re.sub(r"\s+", " ", desc)
            if title:
                items.append((int(m.group(1)), int(m.group(2)), int(m.group(3)), int(m.group(4)), title, desc))
        schedules[wd] = items
    tz = ZoneInfo("Europe/Lisbon")
    start_date = (now - timedelta(days=1)).astimezone(tz).date()
    n = 0
    for offset in range(0, 10):
        d = start_date + timedelta(days=offset)
        for sh, sm, eh, em, title, desc in schedules.get(d.weekday(), []):
            start = datetime(d.year, d.month, d.day, sh, sm, tzinfo=tz)
            stop = datetime(d.year, d.month, d.day, eh, em, tzinfo=tz)
            if stop <= start:
                stop += timedelta(days=1)
            if not (win_start <= start.astimezone(timezone.utc) <= win_end):
                continue
            pr = ET.Element("programme", {"start": fmt_dt(start), "stop": fmt_dt(stop), "channel": new_id})
            t = ET.SubElement(pr, "title", {"lang": "pt"})
            t.text = title
            if desc:
                dd = ET.SubElement(pr, "desc", {"lang": "pt"})
                dd.text = desc
            c = ET.SubElement(pr, "category", {"lang": "pt"})
            c.text = category
            n += add_programme(pr, new_id)
    report.append((new_id, f"tudonumclick.com/{slug}", n))
    print(display, "tudonumclick programas:", n)

add_tudonumclick("kanuca-tv", "Kanuca.TV.pt", "Kanuca TV", "Infantil")
add_tudonumclick("tv-brasil-int", "TV.Brasil.Internacional.pt", "TV Brasil Internacional", "Generalista")

# Enriquecimento Pluto e genéricos US antes da limpeza final:
# fonte original API Pluto TV por região com boot confirmado,
# elementos limitados ao que o TiviMate mostra e sub-títulos
# Samsung nos genéricos US.
_pluto_totais = _enriquecer_pluto()
print(f"PLUTO enriquecimento: {_pluto_totais}")
_samsung_enxertos = _enxertar_samsung_us()
print(f"SAMSUNG US enxertos: {_samsung_enxertos}")

# Preenchimento sobreposto a programa real sai; preenchimento
# sem programa real sobreposto fica no ficheiro.
_fill_removidos = _remover_preenchimento_sobreposto()
print(f"Preenchimentos removidos por sobreposição a programas reais: {_fill_removidos}")
_desc_255_restantes = 0
for _cid255, _s255, _blob255 in programmes:
    if _cid255 not in PLUTO_FINAIS and not _HEX24.match(_cid255 or ""):
        continue
    _el255 = ET.fromstring(_blob255)
    if any(len(d.text or "") == 255 for d in _el255.findall("desc")):
        _desc_255_restantes += 1
print(f"desc_255_restantes={_desc_255_restantes}")

# Drop channels with no programmes in window
with_prog = {p[0] for p in programmes}
dropped = [cid for cid in channels if cid not in with_prog]
for cid in dropped:
    del channels[cid]
print(f"Removidos {len(dropped)} canais sem programas na janela")

programmes.sort(key=lambda p: (p[0], p[1]))
out_path = os.environ.get("EPG_OUTPUT", os.path.join(os.environ.get("EPG_WORK", "."), "build", "epg-base.xml.gz"))
os.makedirs(os.path.dirname(out_path), exist_ok=True)
with gzip.open(out_path, "wb") as f:
    f.write(b'<?xml version="1.0" encoding="UTF-8"?>\n<tv generator-info-name="EPG PT-UK-US-ES-BR-FR-IT-CA + fontes online PT e BR" generator-info-url="https://epgshare01.online/">\n')
    for ch in channels.values():
        f.write(ET.tostring(ch, encoding="utf-8"))
        f.write(b"\n")
    for _cid, _start, pbytes in programmes:
        f.write(pbytes)
        f.write(b"\n")
    f.write(b"</tv>\n")
pt = [c for c in channels if c.endswith(".pt")]
pt_prog = sum(1 for p in programmes if p[0].endswith(".pt"))
print(f"TOTAL final: {len(channels)} canais ({len(pt)} .pt), {len(programmes)} programas ({pt_prog} .pt) -> {out_path}")
counts = Counter(p[0] for p in programmes)
for new_id, src, n in report:
    if n or new_id.endswith(".pt"):
        print(f"MAPA {new_id} <- {src}: {n} novos; total canal={counts[new_id]}")
