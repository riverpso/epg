#!/usr/bin/env python3
"""Pós-processamento da reconstrução do EPG final combinado.

1. Compara a construção fresca com a versão final anterior.
2. Fonte falhada: mantém os programas bons anteriores na janela (restaura
   canais em falta e complementa canais presentes sem sobreposições).
3. Canal sem programas na janela fresca e sem falha de fonte: sai com razão.
4. Junta os 17 canais M3UPT da via final com fontes frescas.
5. Limpa sobreposições, remove canais sem programas e transpõe os endereços
   actuais dos ícones da versão final anterior, sem tocar nos logótipos.
"""
import copy
import gzip
import json
import os
import re
import sys
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone

WORK = os.environ.get("EPG_WORK", ".")
REC = os.environ.get("EPG_REC_DIR", os.path.join(WORK, "reconstrucao"))
PREV = os.environ.get("EPG_PREV_EPG", "")
BASE = os.environ.get("EPG_BASE_EPG", os.path.join(WORK, "build", "epg-base.xml.gz"))
OUT = os.environ.get("EPG_OUT_EPG", os.path.join(WORK, "build", "epg-final-prelogos.xml.gz"))
BUILD_LOG = os.environ.get("EPG_BUILD_LOG", os.path.join(REC, "logs", "build-final.log"))
from zoneinfo import ZoneInfo as _ZI
_win_env = os.environ.get("EPG_WINDOW_START", "")
if _win_env:
    _data = datetime.strptime(_win_env, "%Y-%m-%d").date()
else:
    _data = datetime.now(timezone.utc).astimezone(_ZI("Europe/Lisbon")).date()
WIN_START = datetime(_data.year, _data.month, _data.day,
                     tzinfo=_ZI("Europe/Lisbon")).astimezone(timezone.utc)
WIN_END = WIN_START + timedelta(days=8) # exclusivo

sys.path.insert(0, os.environ.get("EPG_M3UPT_DIR", os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "m3upt")))
import juntar_m3upt_diario as m3upt # noqa: E402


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


def stream(path):
    with gzip.open(path, "rb") as f:
        for _ev, el in ET.iterparse(f, events=("end",)):
            if el.tag in ("channel", "programme"):
                yield el.tag, el
                el.clear()


# ---------- falhas registadas ----------
falhas = [] # {fonte, mensagem, sufixos}
SCOPE = {
    "PT": [".pt"], "UK": [".uk"], "UK1": [".uk"], "IE1": [".ie"], "ES": [".es"],
    "FR": [".fr"], "IT": [".it"], "CA": [".ca"], "CA2": [".ca"],
    "BR1": [".br"], "BR2": [".br"],
    "CZ": [".pt"], "PL": [".pt"], "RO": [".pt"], "HU": [".pt"], "RS": [".pt"],
    "CH": [".pt"], "LU": [".pt"],
}


def scope_for(code):
    if code in SCOPE:
        return SCOPE[code]
    if code.startswith("US") or code in ("FANDUEL1", "PEACOCK1", "PLEX1", "AUDACY1", "TBNPLUS1", "ALJAZEERA1"):
        return [".us", ".us2", ".us_locals1"]
    return []


build_log = open(BUILD_LOG, encoding="utf-8", errors="ignore").read() if os.path.exists(BUILD_LOG) else ""
for m in re.finditer(r"FALHA (\S+) (\S+): (.+)", build_log):
    falhas.append({"fonte": f"epgshare {m.group(1)} {m.group(2)}", "mensagem": m.group(3).strip(),
                   "sufixos": scope_for(m.group(1))})
PLUTO_SFX = {"au": ".au", "br": ".br", "ca": ".ca", "de": ".de", "dk": ".dk", "es": ".es", "fi": ".fi", "fr": ".fr", "it": ".it", "latam": ".mx", "no": ".no", "se": ".se", "uk": ".uk"}
def _sufixos_guia(nome):
    n = (nome or "").lower()
    if "pluto" in n:
        for cc, sfx in PLUTO_SFX.items():
            if cc in n:
                return [sfx]
        return []
    if "br" in n or "vivo" in n:
        return [".br"]
    if "us" in n:
        return [".us", ".us2", ".us_locals1"]
    if "uk" in n:
        return [".uk"]
    return [".pt"]


for m in re.finditer(r"FALHA GUIA (\S+)(?: (\S+))?: (.+)", build_log):
    nome = m.group(2) or m.group(1)
    falhas.append({"fonte": f"guia {nome}",
                   "mensagem": m.group(3).strip(),
                   "sufixos": _sufixos_guia(nome)})
for m in re.finditer(r"FALHA Kuriakos Cine: (.+)", build_log):
    falhas.append({"fonte": "kuriakos-cine.com", "mensagem": m.group(1).strip(), "sufixos": [], "canais": ["Kuriakos.Cine.pt"]})
for m in re.finditer(r"FALHA rádio (\S+): (.+)", build_log):
    falhas.append({"fonte": f"myradioonline.pt/{m.group(1)}", "mensagem": m.group(2).strip(), "sufixos": [],
                   "canais": [{"antena-1": "Antena.1.pt", "antena-2": "Antena.2.pt", "antena-3": "Antena.3.pt"}.get(m.group(1), "")]})
for m in re.finditer(r"FALHA tudonumclick (\S+): (.+)", build_log):
    falhas.append({"fonte": f"tudonumclick.com/{m.group(1)}", "mensagem": m.group(2).strip(), "sufixos": [],
                   "canais": ["Kanuca.TV.pt", "TV.Brasil.Internacional.pt"]})
for m in re.finditer(r"PLUTO ausente: (\S+)", build_log):
    falhas.append({"fonte": f"guia pluto {m.group(1)} ausente", "mensagem": m.group(0).strip(), "sufixos": [PLUTO_SFX.get(m.group(1), "")]})
for m in re.finditer(r"BR ALT ausente: (\S+)", build_log):
    falhas.append({"fonte": f"guia br-alt {m.group(1)} ausente", "mensagem": m.group(0).strip(), "sufixos": [".br"]})
for m in re.finditer(r"(?:SEM GUIA|SEM GUIAS|SEM PASTA)[: ]?(\S*)", build_log):
    _nome = m.group(1) or ""
    _sfx = [".uk"] if "uk" in _nome.lower() else [".br"] if "br" in _nome.lower() else [".us", ".us2", ".us_locals1"] if "us" in _nome.lower() else [".pt"]
    falhas.append({"fonte": f"guia ausente {_nome}", "mensagem": m.group(0).strip(), "sufixos": _sfx})

recolhas = json.load(open(f"{REC}/recolhas.json", encoding="utf-8"))["recolhas"] if os.path.exists(f"{REC}/recolhas.json") else []
for r in recolhas:
    if r["estado"] != "ok":
        falhas.append({"fonte": f"recolha {r['guia']}", "mensagem": r["mensagem"],
                       "sufixos": _sufixos_guia(r["guia"]),
                       "nota": "fonte falhada: programas bons anteriores restaurados no âmbito da guia"})

failed_suffixes = set()
failed_channels = set()
for f in falhas:
    failed_suffixes.update(f.get("sufixos") or [])
    failed_channels.update(c for c in (f.get("canais") or []) if c)


def in_failed_scope(cid):
    if cid in failed_channels:
        return True
    return any(cid.endswith(s) for s in failed_suffixes)


def failure_messages_for(cid):
    msgs = []
    for f in falhas:
        if cid in (f.get("canais") or []) or any(cid.endswith(s) for s in (f.get("sufixos") or [])):
            msgs.append(f"{f['fonte']}: {f['mensagem']}")
    return msgs


# ---------- M3UPT: ids da via final ----------
lista = json.load(open(os.path.join(os.environ.get("EPG_M3UPT_DIR", os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "m3upt")), "lista-confirmada.json"), encoding="utf-8"))
ids25 = [c["tvg_id"] for c in lista["lista25"]]
ja_final = {c["tvg_id"] for c in lista["lista25"] if c["ja_na_final"]}
M3UPT_IDS = [i for i in ids25 if i not in ja_final] + ["MovieSphere.us"]
nomes_m3upt = {c["tvg_id"]: c["nome"] for c in lista["lista25"]}
nomes_m3upt["MovieSphere.us"] = "MovieSphere"

# ---------- construção fresca ----------
channels = {}
programmes = defaultdict(list) # cid -> [(start, stop, bytes)]
for kind, el in stream(BASE):
    if kind == "channel":
        channels[el.get("id")] = copy.deepcopy(el)
    else:
        st, sp = parse_dt(el.get("start")), parse_dt(el.get("stop"))
        if st is None:
            continue
        if sp is None or sp <= st:
            sp = st + timedelta(minutes=30)
            el.set("stop", sp.strftime("%Y%m%d%H%M%S +0000"))
        programmes[el.get("channel")].append((st, sp, ET.tostring(el, encoding="utf-8")))
fresh_counts = {cid: len(v) for cid, v in programmes.items()}
base_channels_n = len(channels)
print(f"base fresca: {base_channels_n} canais, {sum(fresh_counts.values())} programas")

# ---------- versão anterior: canais, ícones e programas na janela ----------
prev_channels = {}
prev_icons = {}
prev_counts_window = Counter()
for kind, el in stream(PREV):
    if kind == "channel":
        prev_channels[el.get("id")] = copy.deepcopy(el)
        ic = el.find("icon")
        if ic is not None and ic.get("src"):
            prev_icons[el.get("id")] = ic.get("src")
    else:
        st = parse_dt(el.get("start"))
        if st is not None and WIN_START <= st < WIN_END:
            prev_counts_window[el.get("channel")] += 1

missing = [cid for cid in prev_channels if cid not in channels and cid not in M3UPT_IDS]
restore_ids = {cid for cid in missing if in_failed_scope(cid) and prev_counts_window[cid] > 0}
topup_ids = {cid for cid in channels if in_failed_scope(cid) and prev_counts_window[cid] > 0 and cid not in M3UPT_IDS}
removed = []
for cid in missing:
    if cid in restore_ids:
        continue
    if prev_counts_window[cid] == 0:
        removed.append({"canal": cid, "nome": (prev_channels[cid].findtext("display-name") or ""),
                        "razao": "sem programas na janela fresca de oito dias (a versão anterior também não tinha programas nesta janela)"})
    else:
        removed.append({"canal": cid, "nome": (prev_channels[cid].findtext("display-name") or ""),
                        "razao": "sem programas na janela fresca nas fontes recolhidas, sem falha de fonte registada para este canal"})
print(f"em falta vs anterior: {len(missing)}; a restaurar por falha de fonte: {len(restore_ids)}; a complementar: {len(topup_ids)}; removidos: {len(removed)}")

# programas anteriores só para os canais alvo
targets = restore_ids | topup_ids | set(M3UPT_IDS)
prev_progs = defaultdict(list)
if targets:
    for kind, el in stream(PREV):
        if kind == "programme" and el.get("channel") in targets:
            st, sp = parse_dt(el.get("start")), parse_dt(el.get("stop"))
            if st is None or not (WIN_START <= st < WIN_END):
                continue
            if sp is None or sp <= st:
                sp = st + timedelta(minutes=30)
                el.set("stop", sp.strftime("%Y%m%d%H%M%S +0000"))
            prev_progs[el.get("channel")].append((st, sp, ET.tostring(el, encoding="utf-8")))


def add_non_overlapping(cid, items):
    """items: [(start, stop, bytes)]; devolve quantos entraram."""
    existing = sorted(programmes.get(cid, []))
    intervals = [(s, e) for s, e, _b in existing]
    added = 0
    for st, sp, blob in sorted(items):
        overlap = any(st < e and sp > s for s, e in intervals)
        if overlap:
            continue
        intervals.append((st, sp))
        programmes[cid].append((st, sp, blob))
        added += 1
    return added


restaurados = []
for cid in sorted(restore_ids):
    channels[cid] = copy.deepcopy(prev_channels[cid])
    n = add_non_overlapping(cid, prev_progs.get(cid, []))
    restaurados.append({"canal": cid, "programas_mantidos": n, "falhas": failure_messages_for(cid)})
complementados = []
for cid in sorted(topup_ids):
    n = add_non_overlapping(cid, prev_progs.get(cid, []))
    if n:
        complementados.append({"canal": cid, "programas_anteriores_adicionados": n, "falhas": failure_messages_for(cid)})
print(f"restaurados: {len(restaurados)}; complementados com programas anteriores: {len(complementados)}")

# ---------- junção M3UPT fresca (via final) ----------
m3upt_stats = {}
m3upt_falha = None
try:
    m3upt.descarregar()
    fresh_m3upt = m3upt.carregar(set(M3UPT_IDS), WIN_START, WIN_END)
except Exception as e:
    m3upt_falha = f"{type(e).__name__}: {e}"
    fresh_m3upt = {}
    falhas.append({"fonte": "M3UPT https://raw.githubusercontent.com/LITUATUI/M3UPT/main/EPG/", "mensagem": m3upt_falha, "sufixos": []})
    print(f"FALHA M3UPT: {m3upt_falha}", file=sys.stderr)

for cid in M3UPT_IDS:
    limpos = m3upt.limpar(fresh_m3upt.get(cid, [])) if not m3upt_falha else []
    items = []
    for pr in limpos:
        st, sp = parse_dt(pr.get("start")), parse_dt(pr.get("stop"))
        if st is None:
            continue
        if sp is None or sp <= st:
            sp = st + timedelta(minutes=30)
            pr.set("stop", sp.strftime("%Y%m%d%H%M%S +0000"))
        items.append((st, sp, ET.tostring(pr, encoding="utf-8")))
    existed = cid in channels
    if not existed and items:
        ch = ET.Element("channel", {"id": cid})
        dn = ET.SubElement(ch, "display-name")
        dn.text = nomes_m3upt.get(cid, cid)
        channels[cid] = ch
    added = add_non_overlapping(cid, items) if items else 0
    restored_n = 0
    if added == 0 and not existed:
        # sem programas frescos: manter os bons anteriores na janela, se existirem
        if prev_progs.get(cid):
            channels[cid] = copy.deepcopy(prev_channels[cid])
            restored_n = add_non_overlapping(cid, prev_progs[cid])
    elif added == 0 and existed:
        restored_n = add_non_overlapping(cid, prev_progs.get(cid, []))
    m3upt_stats[cid] = {"nome": nomes_m3upt.get(cid, cid), "programas_frescos": added,
                        "programas_anteriores_mantidos": restored_n,
                        "total_no_ficheiro": len(programmes.get(cid, [])),
                        "ja_existia_na_base": existed,
                        "falha_fonte": m3upt_falha}
    if len(programmes.get(cid, [])) == 0:
        channels.pop(cid, None)
print("M3UPT:", json.dumps({k: v["total_no_ficheiro"] for k, v in m3upt_stats.items()}, ensure_ascii=False))

# ---------- limpeza final: ordenação, sobreposições, canais vazios, ícones ----------
final_channels = {}
final_programmes = []
overlaps_removed = 0
nomes_sem_hd = 0
stops_reparados = 0
for cid in sorted(channels):
    items = sorted(programmes.get(cid, []))
    kept = []
    last_end = None
    for st, sp, blob in items:
        if last_end is not None and st < last_end:
            overlaps_removed += 1
            continue
        m_stop = re.search(rb'stop="([^"]*)"', blob)
        sp_blob = parse_dt(m_stop.group(1).decode("utf-8", "ignore")) if m_stop else None
        if sp_blob is None or sp_blob <= st:
            # stop inválido, nulo ou ausente: repara para início + 30 minutos
            sp = st + timedelta(minutes=30)
            novo_stop = sp.strftime("%Y%m%d%H%M%S +0000")
            if m_stop:
                blob = re.sub(rb'stop="[^"]*"',
                              f'stop="{novo_stop}"'.encode(), blob, count=1)
            else:
                blob = re.sub(rb'(start="[^"]*")',
                              rb'\1 stop="' + novo_stop.encode() + b'"',
                              blob, count=1)
            stops_reparados += 1
        else:
            sp = sp_blob
        kept.append((st, sp, blob))
        last_end = max(sp, st)
    if not kept:
        continue
    ch = copy.deepcopy(channels[cid])
    # regra: nomes de exibição sem o HD final,
    # identificadores mantidos; RTP Internacional exibe-se RTP Mundo
    for dn in ch.findall("display-name"):
        nome = (dn.text or "").strip()
        if cid == "RTP.Internacional.pt" or nome == "RTP Internacional":
            nome = "RTP Mundo"
        if cid in ("TDM.pt", "CanalMacau.pt"):
            nome = "Canal Macau"
        nome = re.sub(r"\s+HD$", "", nome)
        if nome and nome != dn.text:
            dn.text = nome
            nomes_sem_hd += 1
    icon = ch.find("icon")
    if cid in prev_icons:
        if icon is None:
            icon = ET.SubElement(ch, "icon")
        icon.set("src", prev_icons[cid])
    elif icon is None and cid in M3UPT_IDS:
        ET.SubElement(ch, "icon", {"src": m3upt.ICON.format(cid)})
    final_channels[cid] = ch
    final_programmes.extend((cid, st, blob) for st, _sp, blob in kept)

final_programmes.sort(key=lambda x: (x[0], x[1]))
with gzip.open(OUT, "wb", compresslevel=9) as f:
    f.write(b'<?xml version="1.0" encoding="UTF-8"?>\n<tv generator-info-name="EPG final combinado" generator-info-url="https://epgshare01.online/">\n')
    for cid in sorted(final_channels):
        f.write(ET.tostring(final_channels[cid], encoding="utf-8"))
        f.write(b"\n")
    for _cid, _st, blob in final_programmes:
        f.write(blob)
        f.write(b"\n")
    f.write(b"</tv>\n")

novos = sorted(set(final_channels) - set(prev_channels))
resumo = {
    "janela": {"inicio": WIN_START.isoformat(), "fim_exclusivo": WIN_END.isoformat()},
    "base_fresca": {"canais": base_channels_n, "programas": sum(fresh_counts.values())},
    "final": {"canais": len(final_channels), "programas": len(final_programmes)},
    "sobreposicoes_removidas_na_limpeza": overlaps_removed,
    "nomes_exibicao_ajustados_sem_hd": nomes_sem_hd,
    "stops_reparados": stops_reparados,
    "falhas_fontes": falhas,
    "recolhas": recolhas,
    "canais_restaurados_fonte_falhada": restaurados,
    "canais_complementados": complementados,
    "canais_removidos": removed,
    "canais_novos": novos,
    "m3upt": m3upt_stats,
}
json.dump(resumo, open(f"{REC}/pos-processamento.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(f"FINAL reconstruído: {len(final_channels)} canais, {len(final_programmes)} programas -> {OUT}")
print(f"removidos {len(removed)}, novos {len(novos)}, sobreposições removidas {overlaps_removed}")
