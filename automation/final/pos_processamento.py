#!/usr/bin/env python3
"""Pós-processamento da reconstrução do EPG final combinado.

1. Compara a construção fresca com a versão final anterior.
2. Fonte falhada: mantém os programas bons anteriores na janela (restaura
   canais em falta e complementa canais presentes sem sobreposições).
   Entradas de operadora ficam fora da restauração e do complemento:
   a etapa de entradas recria-as frescas a partir do completo da
   operadora.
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


# ---------- defesa na restauração: entradas de operadora ----------
# Entradas de operadora da versão anterior (padrão
# base.<op>.<país>, com identificador base existente em canais)
# ficam fora dos conjuntos de restauração e de complemento:
# restaurá-las reintroduz programas sem fusão com o completo da
# operadora, e a etapa de entradas recria-as frescas a partir
# desse completo. O critério é o mesmo da exclusão nos
# conjuntos base da etapa de entradas, com cobertura das
# formas com operadora em caixa alta (SIC.Replay.NOS.pt) e dos
# formatos com país no tronco (Baby.TV.pt.nos.pt, com o país
# já no tronco, e X.us2.directv, com o país no tronco e a
# operadora no fim sem país). Canal genuíno com nome de
# operadora sem identificador base correspondente (Canal.NOS.pt
# sem Canal.pt) não é entrada de operadora e fica nos
# conjuntos.
_OPS_ENTRADA = {
    "nos": {"pt"}, "digi": {"pt"},
    "claro": {"br"}, "oi": {"br"}, "sky": {"br"},
    "sky-uk": {"uk"}, "virgin-media": {"uk"},
    "movistar": {"es"}, "orange-es": {"es"},
    "canal-plus": {"fr"}, "orange-fr": {"fr"},
    "sky-it": {"it"}, "timvision": {"it"},
    "bell": {"ca"}, "rogers": {"ca"},
    "directv": {"us"}, "xfinity": {"us"},
}
_PAISES_SEG = {"pt", "br", "uk", "us", "us2", "ca", "ca2", "es",
               "fr", "it", "de", "dk", "fi", "no", "se", "au",
               "mx", "ie", "in", "plex", "us_locals1"}


def _candidatos_base_entrada(cid):
    """Identificadores base candidatos de uma entrada de
    operadora, por ordem de preferência. Lista vazia perante
    outro padrão."""
    segs = [s for s in (cid or "").split(".") if s]
    if len(segs) >= 3:
        pais = segs[-1].lower()
        op = segs[-2].lower()
        if op in _OPS_ENTRADA and pais in _OPS_ENTRADA[op]:
            tronco = ".".join(segs[:-2])
            candidatos = [tronco + "." + pais]
            if segs[-1] != pais:
                candidatos.append(tronco + "." + segs[-1])
            if segs[-3].lower() in _PAISES_SEG:
                # país já no tronco: o tronco é a própria base
                candidatos.append(tronco)
            return candidatos
    if len(segs) >= 2:
        op = segs[-1].lower()
        if op in _OPS_ENTRADA and segs[-2].lower() in _PAISES_SEG:
            # país no tronco e operadora no fim sem país
            return [".".join(segs[:-1])]
    return []


def base_de_entrada_operadora(cid, canais):
    """Identificador base de uma entrada de operadora com base
    existente em canais; None perante outro padrão ou sem base
    correspondente."""
    for candidato in _candidatos_base_entrada(cid):
        if candidato in canais:
            return candidato
    return None


def eh_entrada_operadora(cid, canais):
    """Entrada de operadora: padrão base.<op>.<país> (com as
    formas em caixa alta e com país no tronco) e identificador
    base existente em canais."""
    return base_de_entrada_operadora(cid, canais) is not None


def excluir_entradas_operadora(ids, canais):
    """Separa um conjunto em (mantidos, entradas de operadora
    excluídas), pelo critério de eh_entrada_operadora."""
    mantidos = set()
    excluidos = set()
    for cid in ids:
        if eh_entrada_operadora(cid, canais) or \
                (cid or "").endswith(".cor.pt"):
            excluidos.add(cid)
        else:
            mantidos.add(cid)
    return mantidos, excluidos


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
grelhas_proprias = lista.get("grelhas_proprias", [])
M3UPT_IDS = [i for i in ids25 if i not in ja_final] + ["MovieSphere.us"] + [g["tvg_id"] for g in grelhas_proprias if g["tvg_id"] not in ids25]
nomes_m3upt = {c["tvg_id"]: c["nome"] for c in lista["lista25"]}
nomes_m3upt["MovieSphere.us"] = "MovieSphere"
nomes_m3upt.update({g["tvg_id"]: g["nome"] for g in grelhas_proprias})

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
# defesa na restauração: entradas de operadora fora dos
# conjuntos de restauração e de complemento, com o critério de
# base existente no universo de canais frescos e anteriores;
# a etapa de entradas recria-as frescas a partir do completo
# da operadora
universo_canais = set(channels) | set(prev_channels)
restore_ids, _exc_restauracao = excluir_entradas_operadora(
    {cid for cid in missing if in_failed_scope(cid) and prev_counts_window[cid] > 0},
    universo_canais)
topup_ids, _exc_complemento = excluir_entradas_operadora(
    {cid for cid in channels if in_failed_scope(cid) and prev_counts_window[cid] > 0 and cid not in M3UPT_IDS},
    universo_canais)
entradas_op_fora_restauracao = [
    {"canal": cid,
     "base": base_de_entrada_operadora(cid, universo_canais),
     "razao": "entrada de operadora excluída da restauração; "
              "recriada fresca a partir do completo da "
              "operadora na etapa de entradas"}
    for cid in sorted(missing)
    if eh_entrada_operadora(cid, universo_canais)]
entradas_op_sem_complemento = sorted(_exc_complemento)
removed = []
for cid in missing:
    if cid in restore_ids:
        continue
    if eh_entrada_operadora(cid, universo_canais):
        continue
    if prev_counts_window[cid] == 0:
        removed.append({"canal": cid, "nome": (prev_channels[cid].findtext("display-name") or ""),
                        "razao": "sem programas na janela fresca de oito dias (a versão anterior também não tinha programas nesta janela)"})
    else:
        removed.append({"canal": cid, "nome": (prev_channels[cid].findtext("display-name") or ""),
                        "razao": "sem programas na janela fresca nas fontes recolhidas, sem falha de fonte registada para este canal"})
print(f"em falta vs anterior: {len(missing)}; a restaurar por falha de fonte: {len(restore_ids)}; a complementar: {len(topup_ids)}; removidos: {len(removed)}; entradas de operadora fora da restauração: {len(entradas_op_fora_restauracao)}; sem complemento: {len(entradas_op_sem_complemento)}")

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


DESC_PREENCHIMENTO = {"no info available", "no information available"}
TITULOS_PREENCHIMENTO = {
    "Channel No Longer Available", "Canal no disponible", "Pck Preview",
    "COMUNICADO IMPORTANTE", "Canal Não Disponível",
    "Informação Não Disponibilizada Pelo Canal",
}


def _norm_simples(s):
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", " ", (s or "").lower())).strip()


def _display_de(cid):
    for fonte in (channels, prev_channels):
        ch = fonte.get(cid)
        if ch is not None:
            dn = ch.find("display-name")
            if dn is not None and (dn.text or "").strip():
                nome = (dn.text or "").strip()
                # Sufixo de operadora e país do EPG único publicado
                # fora da comparação com títulos de programas.
                nome = re.sub(
                    r"\s*\((?:[^()]*\s[A-Z]{2}|Sky Italia)\)\s*$",
                    "", nome)
                return nome.strip()
    return ""


def _eh_preenchimento_blob(blob, cid):
    try:
        el = ET.fromstring(blob)
    except Exception:
        return False
    titulo = (el.findtext("title") or "").strip()
    if titulo in TITULOS_PREENCHIMENTO:
        return True
    desc = el.find("desc")
    if _norm_simples(desc.text if desc is not None else "") not in DESC_PREENCHIMENTO:
        return False
    display = _display_de(cid)
    if display and _norm_simples(titulo) == _norm_simples(display):
        return True
    st, sp = parse_dt(el.get("start")), parse_dt(el.get("stop"))
    if st is not None and sp is not None and sp - st >= timedelta(hours=24):
        return True
    return False


def _enriquecer_blob(blob_mantido, blob_dador):
    """Enriquece o programa mantido com o dador: substituição de
    desc perante prefixo estrito mais longo, por língua, e
    elementos em falta. Devolve (blob, alterado)."""
    mantido = ET.fromstring(blob_mantido)
    dador = ET.fromstring(blob_dador)
    changed = False
    for new_desc in dador.findall("desc"):
        nt = new_desc.text or ""
        if not nt.strip() or _norm_simples(nt) in DESC_PREENCHIMENTO:
            continue
        lang = new_desc.get("lang")
        alvo = None
        for cand in mantido.findall("desc"):
            if cand.get("lang") == lang:
                alvo = cand
                break
        if alvo is None:
            mantido.append(copy.deepcopy(new_desc))
            changed = True
            continue
        kt = alvo.text or ""
        if not kt.strip() or _norm_simples(kt) in DESC_PREENCHIMENTO:
            idx = list(mantido).index(alvo)
            mantido.remove(alvo)
            mantido.insert(idx, copy.deepcopy(new_desc))
            changed = True
        elif len(nt) > len(kt) and nt.startswith(kt):
            idx = list(mantido).index(alvo)
            mantido.remove(alvo)
            mantido.insert(idx, copy.deepcopy(new_desc))
            changed = True
    for tag in ("category", "sub-title", "episode-num", "credits", "icon"):
        if mantido.find(tag) is None and dador.find(tag) is not None:
            mantido.append(copy.deepcopy(dador.find(tag)))
            changed = True
    if changed:
        return ET.tostring(mantido, encoding="utf-8"), True
    return blob_mantido, False


enriquecidos_restauracao = 0
preenchimentos_substituidos = 0


def add_non_overlapping(cid, items):
    """items: [(start, stop, bytes)]; devolve quantos entraram.

    Programa de preenchimento nunca bloqueia programa real nem
    fornece elementos. Perante sobreposição entre programas
    reais, o mantido recebe o resumo integral perante prefixo
    estrito mais longo, nos dois sentidos: resumo fresco
    integral não é substituído por resumo restaurado curto, e
    resumo fresco curto recebe o resumo integral restaurado.
    """
    global enriquecidos_restauracao, preenchimentos_substituidos
    added = 0
    for st, sp, blob in sorted(items):
        sobrepostos = [j for j, (s, e, _b) in enumerate(programmes.get(cid, []))
                       if st < e and sp > s]
        if _eh_preenchimento_blob(blob, cid):
            # preenchimento só entra sem sobreposição alguma e
            # nunca fornece elementos
            if not sobrepostos:
                programmes[cid].append((st, sp, blob))
                added += 1
            continue
        if not sobrepostos:
            programmes[cid].append((st, sp, blob))
            added += 1
            continue
        reais = [j for j in sobrepostos
                 if not _eh_preenchimento_blob(programmes[cid][j][2], cid)]
        if not reais:
            # só preenchimento sobreposto: o programa real entra
            # no lugar do preenchimento
            for j in sobrepostos:
                s0, e0, _b0 = programmes[cid][j]
                programmes[cid][j] = (st, sp, blob)
                preenchimentos_substituidos += 1
                break
            added += 1
            continue
        for j in reais:
            s0, e0, b0 = programmes[cid][j]
            novo_blob, alterado = _enriquecer_blob(b0, blob)
            if alterado:
                programmes[cid][j] = (s0, e0, novo_blob)
                enriquecidos_restauracao += 1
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
    for cid, gerados in m3upt.gerar_grelhas_proprias(grelhas_proprias, WIN_START, WIN_END).items():
        if not fresh_m3upt.get(cid):
            fresh_m3upt[cid] = gerados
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
def _reparar_stop(st, sp, blob):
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
        return sp, blob, True
    return sp_blob, blob, False


for cid in sorted(channels):
    items = sorted(programmes.get(cid, []))
    # programas reais primeiro: preenchimento nunca bloqueia
    # programa real, mesmo com início anterior
    reais = [it for it in items if not _eh_preenchimento_blob(it[2], cid)]
    fills = [it for it in items if _eh_preenchimento_blob(it[2], cid)]
    kept = []
    kept_intervals = []
    last_end = None
    for st, sp, blob in reais:
        if last_end is not None and st < last_end:
            overlaps_removed += 1
            continue
        sp, blob, reparado = _reparar_stop(st, sp, blob)
        if reparado:
            stops_reparados += 1
        kept.append((st, sp, blob))
        kept_intervals.append((st, sp))
        last_end = max(sp, st)
    for st, sp, blob in fills:
        if any(st < e and sp > s for s, e in kept_intervals):
            overlaps_removed += 1
            continue
        sp, blob, reparado = _reparar_stop(st, sp, blob)
        if reparado:
            stops_reparados += 1
        kept.append((st, sp, blob))
        kept_intervals.append((st, sp))
    kept.sort()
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
desc_255_restantes = 0
for _cid255, _st255, _blob255 in final_programmes:
    try:
        _el255 = ET.fromstring(_blob255)
    except Exception:
        continue
    if any(len(d.text or "") == 255 for d in _el255.findall("desc")):
        desc_255_restantes += 1
resumo = {
    "janela": {"inicio": WIN_START.isoformat(), "fim_exclusivo": WIN_END.isoformat()},
    "base_fresca": {"canais": base_channels_n, "programas": sum(fresh_counts.values())},
    "final": {"canais": len(final_channels), "programas": len(final_programmes)},
    "sobreposicoes_removidas_na_limpeza": overlaps_removed,
    "desc_255_restantes": desc_255_restantes,
    "programas_enriquecidos_restauracao": enriquecidos_restauracao,
    "preenchimentos_substituidos": preenchimentos_substituidos,
    "nomes_exibicao_ajustados_sem_hd": nomes_sem_hd,
    "stops_reparados": stops_reparados,
    "falhas_fontes": falhas,
    "recolhas": recolhas,
    "canais_restaurados_fonte_falhada": restaurados,
    "canais_complementados": complementados,
    "entradas_operadora_fora_da_restauracao": entradas_op_fora_restauracao,
    "entradas_operadora_sem_complemento": entradas_op_sem_complemento,
    "canais_removidos": removed,
    "canais_novos": novos,
    "m3upt": m3upt_stats,
}
json.dump(resumo, open(f"{REC}/pos-processamento.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(f"FINAL reconstruído: {len(final_channels)} canais, {len(final_programmes)} programas -> {OUT}")
print(f"removidos {len(removed)}, novos {len(novos)}, sobreposições removidas {overlaps_removed}")
