#!/usr/bin/env python3
"""Operadoras completas: resumos completos, categorias e créditos.

Regra: os ficheiros de operadora
levam resumos completos sem corte, categorias e créditos onde a
fonte os traz. Esta etapa corre depois de pacotes_logos.py escrever
os ficheiros resolvidos com o nome publicado de cada operadora
(mapa SAIDA abaixo, com o código do país: epg-vodafone.pt.xml.gz,
epg-sky.br.xml.gz, epg-sky.uk.xml.gz e restantes), com a lista
completa das 19 operadoras, e enriquece cada programa a partir da
versão completa reconstruída dessa execução (pool). O slug de OPS
fica como identificador interno; só o nome do ficheiro publicado
muda.

Correspondência por canal+início e, em falta, por início+título
normalizado. O resumo só entra se for mais longo que o actual; a
categoria e os créditos só entram se o programa ainda não os tiver.
Horários, títulos e canais não mudam.

Fonte secundária verificada: perante correspondência exacta sem
melhoria de resumo, um programa do pool em canal equivalente
(mesma chave de identificador ou de nome de exibição), com título
normalizado igual, início a até 5 minutos e fim igual ou
sobreposição maioritária (sobreposição acima de metade da
duração do programa de destino) serve de fonte. O desempate é por menor
diferença de início e, depois, por maior riqueza (resumo mais
longo, mais categorias, créditos presentes). O resumo só entra
se for mais longo que o actual; horários, títulos e canais do
destino não mudam; nenhum texto é gerado.

Variáveis de ambiente:
  EPG_OP_DIR   pasta dos ficheiros de operadora (por omissão,
               EPG_OP_WORK)
  EPG_FULL     pool completo reconstruído (por omissão,
               EPG_BASE_POOL)

Saídas: epg-<slug>-completo.xml.gz (intermédio interno, nome
mantido; lido por final/entradas_operadoras.py) e o mesmo conteúdo
sobre o ficheiro publicado SAIDA[<slug>]; registo em
operadoras-completas-stats.json.
"""
import gzip
import json
import os
import re
import unicodedata
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from xml.sax.saxutils import escape

FULL = os.environ.get("EPG_FULL") or os.environ.get("EPG_BASE_POOL", "")
BASE = os.environ.get("EPG_OP_DIR") or os.environ.get(
    "EPG_OP_WORK", os.path.dirname(os.path.abspath(__file__)))

OPS = ["vodafone", "nos", "digi", "vivo", "claro", "oi", "sky",
       "sky-uk", "virgin-media", "movistar", "orange-es",
       "canal-plus", "orange-fr", "sky-it", "timvision", "bell",
       "rogers", "directv", "xfinity"]

# Nome do ficheiro publicado por slug interno de OPS. O slug fica
# como identificador interno; o intermédio
# epg-<slug>-completo.xml.gz mantém o nome.
SAIDA = {
    "vodafone": "epg-vodafone.pt.xml.gz",
    "nos": "epg-nos.pt.xml.gz",
    "digi": "epg-digi.pt.xml.gz",
    "vivo": "epg-vivo.br.xml.gz",
    "claro": "epg-claro.br.xml.gz",
    "oi": "epg-oi.br.xml.gz",
    "sky": "epg-sky.br.xml.gz",
    "sky-uk": "epg-sky.uk.xml.gz",
    "virgin-media": "epg-virgin-media.uk.xml.gz",
    "movistar": "epg-movistar.es.xml.gz",
    "orange-es": "epg-orange.es.xml.gz",
    "canal-plus": "epg-canal-plus.fr.xml.gz",
    "orange-fr": "epg-orange.fr.xml.gz",
    "sky-it": "epg-sky.it.xml.gz",
    "timvision": "epg-timvision.it.xml.gz",
    "bell": "epg-bell.ca.xml.gz",
    "rogers": "epg-rogers.ca.xml.gz",
    "directv": "epg-directv.us.xml.gz",
    "xfinity": "epg-xfinity.us.xml.gz",
}

prog_re = re.compile(
    r'<programme start="(\d{14})[^"]*" stop="(\d{14})[^"]*" '
    r'channel="([^"]+)"')


def norm(s):
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


def nchan(c):
    return re.sub(r"[^a-z0-9]", "", (c or "").lower())


def unesc(s):
    return (s.replace("&lt;", "<").replace("&gt;", ">")
             .replace("&quot;", '"').replace("&apos;", "'")
             .replace("&amp;", "&"))


# ---------- fonte secundária verificada ----------
TOLERANCIA_INICIO_S = 5 * 60
prog_re_full = re.compile(
    r'<programme start="([^"]+)" stop="([^"]+)" '
    r'channel="([^"]+)"')


def _dt(s):
    s = (s or "").strip()
    try:
        return datetime.strptime(s, "%Y%m%d%H%M%S %z").astimezone(
            timezone.utc)
    except Exception:
        pass
    try:
        return datetime.strptime(s[:14], "%Y%m%d%H%M%S").replace(
            tzinfo=timezone.utc)
    except Exception:
        return None


def _chave_canal(s):
    return re.sub(r"[^a-z0-9]", "", norm(s))


def _riqueza(desc, cats, credits):
    return (len((desc or "").strip()), len(cats or []),
            1 if credits else 0)


def indexar_pool_tolerancia(path):
    """chave de canal equivalente -> [(inicio, fim,
    titulo_norm, desc, cats, credits)] do pool, só programas
    com resumo, categorias ou créditos. Canal equivalente:
    mesma chave de identificador ou de nome de exibição."""
    canais = {}
    por_canal = {}
    with gzip.open(path, "rb") as f:
        for _ev, el in ET.iterparse(f, events=("end",)):
            if el.tag == "channel":
                if el.get("id"):
                    canais[el.get("id")] = \
                        el.findtext("display-name") or ""
                el.clear()
            elif el.tag == "programme":
                st = _dt(el.get("start"))
                if st is not None:
                    sp = _dt(el.get("stop"))
                    titulo = el.findtext("title") or ""
                    desc = ""
                    for d in el.findall("desc"):
                        if (d.text or "").strip():
                            desc = d.text
                            break
                    cats = [(c.text or "") for c in
                            el.findall("category")
                            if (c.text or "").strip()]
                    cel = el.find("credits")
                    credits = (ET.tostring(cel, encoding="unicode")
                               if cel is not None else "")
                    if desc.strip() or cats or credits:
                        por_canal.setdefault(
                            el.get("channel"), []).append(
                            (st, sp, norm(titulo), desc, cats,
                             credits))
                el.clear()
    indice = {}
    for cid, progs in por_canal.items():
        for chave in {_chave_canal(cid),
                      _chave_canal(canais.get(cid, ""))}:
            if chave:
                indice.setdefault(chave, []).extend(progs)
    for chave in indice:
        indice[chave].sort(key=lambda p: p[0])
    return indice


def ler_canais_destino(path):
    """id -> nome de exibição do ficheiro de destino."""
    canais = {}
    with gzip.open(path, "rb") as f:
        for _ev, el in ET.iterparse(f, events=("end",)):
            if el.tag == "channel":
                if el.get("id"):
                    canais[el.get("id")] = \
                        el.findtext("display-name") or ""
                el.clear()
            elif el.tag == "programme":
                el.clear()
    return canais


def melhor_fonte_secundaria(indice, chaves, inicio, fim,
                            titulo_norm):
    """Melhor programa do pool em canal equivalente com título
    normalizado igual, início a até 5 minutos e fim igual ou
    sobreposição maioritária. Desempate: menor diferença de
    início, depois maior riqueza. Devolve (desc, cats,
    credits) ou None."""
    if inicio is None or not titulo_norm:
        return None
    candidatos = []
    vistos = set()
    for chave in chaves:
        for prog in indice.get(chave, []):
            if id(prog) in vistos:
                continue
            vistos.add(id(prog))
            st, sp, tit, desc, cats, credits = prog
            if tit != titulo_norm:
                continue
            dif = abs((st - inicio).total_seconds())
            if dif > TOLERANCIA_INICIO_S:
                continue
            if fim is not None and sp is not None:
                if sp != fim:
                    sobre = (min(sp, fim) - max(st, inicio)
                             ).total_seconds()
                    dur_destino = (fim - inicio).total_seconds()
                    if sobre * 2 <= dur_destino:
                        continue
            elif sp != fim:
                continue
            candidatos.append((dif, _riqueza(desc, cats, credits),
                               desc, cats, credits))
    if not candidatos:
        return None
    candidatos.sort(key=lambda c: (c[0],
                                   tuple(-v for v in c[1])))
    _dif, _riq, desc, cats, credits = candidatos[0]
    return desc, cats, credits


def process_block(txt, by_chan, by_title):
    m = prog_re.search(txt)
    if not m:
        return
    tm = re.search(r"<title[^>]*>(.*?)</title>", txt, re.S)
    if not tm:
        return
    dm = re.search(r"<desc[^>]*>(.*?)</desc>", txt, re.S)
    desc = unesc(dm.group(1)) if dm else ""
    cats = [unesc(c) for c in
            re.findall(r"<category[^>]*>(.*?)</category>", txt, re.S)]
    cm = re.search(r"<credits>.*?</credits>", txt, re.S)
    credits = cm.group(0) if cm else ""
    if not desc and not cats and not credits:
        return
    val = (desc, cats, credits)
    by_chan[(nchan(m.group(3)), m.group(1))] = val
    by_title.setdefault((m.group(1), norm(unesc(tm.group(1)))), val)


def main():
    if not FULL or not os.path.exists(FULL):
        print(f"pool completo em falta ({FULL}): enriquecimento "
              f"sem fonte, ficheiros ficam como estão", flush=True)
        return 1
    print("a indexar o pool completo...", flush=True)
    by_chan = {}
    by_title = {}
    with gzip.open(FULL, "rt", encoding="utf-8", errors="ignore") as f:
        block = []
        inprog = False
        for line in f:
            if "<programme " in line and "</programme>" in line:
                process_block(line, by_chan, by_title)
            elif "<programme " in line:
                block = [line]
                inprog = True
            elif inprog:
                block.append(line)
                if "</programme>" in line:
                    process_block("".join(block), by_chan, by_title)
                    inprog = False
    print("canal+inicio:", len(by_chan), "inicio+titulo:",
          len(by_title), flush=True)
    print("a indexar a fonte secundária verificada...",
          flush=True)
    tol_indice = indexar_pool_tolerancia(FULL)
    print("canais equivalentes na fonte secundária:",
          len(tol_indice), flush=True)

    stats = {}
    for op in OPS:
        # src é o ficheiro publicado SAIDA[op]; dst é o intermédio
        # interno completo, com o nome mantido
        src = f"{BASE}/{SAIDA[op]}"
        dst = f"{BASE}/epg-{op}-completo.xml.gz"
        if not os.path.exists(src):
            stats[op] = {"estado": "sem-ficheiro-resolvido",
                         "ficheiro_saida": SAIDA[op]}
            print(op, "sem ficheiro resolvido: fica o publicado "
                      "anterior", flush=True)
            continue
        raw = gzip.open(src, "rt", encoding="utf-8",
                        errors="ignore").read()
        dest_canais = ler_canais_destino(src)
        st = {"ficheiro_saida": SAIDA[op],
              "programas": 0, "com_resumo": 0, "resumo_melhorado": 0,
              "com_categoria": 0, "categoria_adicionada": 0,
              "com_creditos": 0, "creditos_adicionados": 0,
              "correspondencias": 0,
              "correspondencias_tolerancia": 0,
              "resumo_melhorado_tolerancia": 0}

        def repl(mo, st=st):
            txt = mo.group(0)
            st["programas"] += 1
            m = prog_re.search(txt)
            tm = re.search(r"<title[^>]*>(.*?)</title>", txt, re.S)

            def aplicar(fdesc, fcats, fcredits, tolerancia=False):
                nonlocal txt
                melhorou = False
                dm = re.search(r"<desc[^>]*>(.*?)</desc>", txt,
                               re.S)
                cur = unesc(dm.group(1)) if dm else ""
                if fdesc and fdesc.strip() and \
                        len(fdesc.strip()) > len(cur.strip()):
                    nd = f'<desc lang="pt">{escape(fdesc)}</desc>'
                    txt = (txt[:dm.start()] + nd + txt[dm.end():]) \
                        if dm else txt.replace(
                            "</title>", "</title>" + nd, 1)
                    st["resumo_melhorado"] += 1
                    if tolerancia:
                        st["resumo_melhorado_tolerancia"] += 1
                    melhorou = True
                if fcats and "<category" not in txt:
                    txt = txt.replace(
                        "</programme>",
                        "".join(f'<category lang="pt">'
                                f"{escape(c)}</category>"
                                for c in fcats[:4])
                        + "</programme>", 1)
                    st["categoria_adicionada"] += 1
                if fcredits and "<credits>" not in txt:
                    txt = txt.replace("</programme>",
                                      fcredits + "</programme>", 1)
                    st["creditos_adicionados"] += 1
                return melhorou

            if m and tm:
                titulo_norm = norm(unesc(tm.group(1)))
                hit = by_chan.get((nchan(m.group(3)), m.group(1))) or \
                    by_title.get((m.group(1), titulo_norm))
                melhorou = False
                if hit:
                    st["correspondencias"] += 1
                    melhorou = aplicar(*hit)
                if not melhorou or "<category" not in txt or \
                        "<credits>" not in txt:
                    mf = prog_re_full.search(txt)
                    if mf:
                        ocid = mf.group(3)
                        chaves = {_chave_canal(ocid),
                                  _chave_canal(
                                      dest_canais.get(ocid, ""))}
                        sec = melhor_fonte_secundaria(
                            tol_indice, chaves,
                            _dt(mf.group(1)), _dt(mf.group(2)),
                            titulo_norm)
                        if sec:
                            st["correspondencias_tolerancia"] += 1
                            aplicar(*sec, tolerancia=True)
            if "<desc" in txt:
                st["com_resumo"] += 1
            if "<category" in txt:
                st["com_categoria"] += 1
            if "<credits>" in txt:
                st["com_creditos"] += 1
            return txt

        out = re.sub(r"<programme .*?</programme>", repl, raw,
                     flags=re.S)
        with gzip.open(dst, "wt", encoding="utf-8",
                       compresslevel=9) as fout:
            fout.write(out)
        # o ficheiro publicado da operadora é a versão completa
        with gzip.open(src, "wt", encoding="utf-8",
                       compresslevel=9) as fout:
            fout.write(out)
        st["bytes"] = os.path.getsize(dst)
        stats[op] = st
        print(op, st, flush=True)

    with open(f"{BASE}/operadoras-completas-stats.json", "w",
              encoding="utf-8") as f:
        json.dump({"stats": stats}, f, ensure_ascii=False, indent=1)
    print("feito")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
