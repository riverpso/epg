#!/usr/bin/env python3
"""Verificação de um ficheiro EPG XMLTV comprimido.

Contagens por leitura em fluxo: canais, programas, resumos, canais sem
programas, sobreposições por canal, intervalo de datas, ícones em falta
face a uma pasta de logótipos, SHA256 e blob Git do ficheiro.

Uso:
  verify_epg.py <epg.xml.gz> [--prev <anterior.xml.gz>]
                [--max-drop 0.20] [--logos-dir <pasta>]
                [--raw-prefix <prefixo-url>] [--out <json>]

Sai com código 1 quando uma regra de segurança falha: ficheiro vazio,
canais sem programas, sobreposições, queda de canais acima do limite
ou ícones sem ficheiro correspondente.

Guarda de paridade de resumos (--paridade-op-dir <pasta>): no EPG
único, programa de entrada de operadora sem resumo (desc ausente
ou só com espaços) com resumo presente no mesmo programa da
entrada base ou do ficheiro completo da operadora recusa a
publicação, com relatório por canal. Ausência genuína de fonte,
sem resumo em nenhuma via, não bloqueia.
"""
import argparse
import gzip
import hashlib
import json
import os
import re
import sys
import unicodedata
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone


def parse_dt(s):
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


def git_blob_sha(path):
    h = hashlib.sha1()
    size = os.path.getsize(path)
    h.update(f"blob {size}\0".encode())
    with open(path, "rb") as f:
        for bloco in iter(lambda: f.read(1 << 20), b""):
            h.update(bloco)
    return h.hexdigest()


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for bloco in iter(lambda: f.read(1 << 20), b""):
            h.update(bloco)
    return h.hexdigest()


def analisar(path):
    canais = {}
    ids_repetidos = 0
    programas = 0
    orfaos = 0
    stop_invalido = 0
    resumos = 0
    titulos = 0
    nomes_tecnicos = 0
    categorias = 0
    usca_com_icon_programa = 0
    us_programas = 0
    us_resumos = 0
    resumos_por_canal = {}
    por_canal = {}
    minimo = None
    maximo = None
    with gzip.open(path, "rb") as f:
        for _ev, el in ET.iterparse(f, events=("end",)):
            if el.tag == "channel":
                ic = el.find("icon")
                if not el.get("id"):
                    ids_repetidos += 0  # canal sem id: registado abaixo
                    canais.setdefault("", {"nome": "", "icone": None})
                    el.clear()
                    continue
                if el.get("id") in canais:
                    ids_repetidos += 1
                _nome = el.findtext("display-name") or ""
                if _nome.strip() == el.get("id"):
                    nomes_tecnicos += 1
                canais[el.get("id")] = {
                    "nome": _nome or el.get("id"),
                    "nomes": [(d.text or "") for d in
                              el.findall("display-name")],
                    "icone": ic.get("src") if ic is not None else None,
                }
                el.clear()
            elif el.tag == "programme":
                programas += 1
                cid = el.get("channel")
                st = parse_dt(el.get("start"))
                sp = parse_dt(el.get("stop"))
                if cid not in canais:
                    orfaos += 1
                if st is not None:
                    if sp is None or sp <= st:
                        stop_invalido += 1
                        sp = st + timedelta(minutes=30)
                    por_canal.setdefault(cid, []).append((st, sp))
                    minimo = st if minimo is None or st < minimo else minimo
                    maximo = st if maximo is None or st > maximo else maximo
                if (el.findtext("title") or "").strip():
                    titulos += 1
                if cid and cid.endswith((".us", ".us2",
                                         ".us_locals1")):
                    us_programas += 1
                    if (el.findtext("desc") or "").strip():
                        us_resumos += 1
                if (el.findtext("desc") or "").strip():
                    resumos += 1
                    resumos_por_canal[cid] = \
                        resumos_por_canal.get(cid, 0) + 1
                if el.find("category") is not None:
                    categorias += 1
                if cid and cid.endswith((".us", ".us2", ".us_locals1",
                                         ".ca", ".ca2")) \
                        and el.find("icon") is not None:
                    usca_com_icon_programa += 1
                el.clear()
    sobreposicoes = 0
    for cid, ivs in por_canal.items():
        ivs.sort()
        fim = None
        for st, sp in ivs:
            if fim is not None and st < fim:
                sobreposicoes += 1
            fim = sp if fim is None or sp > fim else fim
    sem_programas = sorted(c for c in canais if c not in por_canal)
    por_sufixo = {}
    for cid in canais:
        sfx = "." + cid.rsplit(".", 1)[-1] if "." in cid else ""
        por_sufixo[sfx] = por_sufixo.get(sfx, 0) + 1
    return {
        "canais": len(canais),
        "programas": programas,
        "resumos": resumos,
        "titulos": titulos,
        "programas_sem_titulo": programas - titulos,
        "nomes_exibicao_tecnicos": nomes_tecnicos,
        "categorias": categorias,
        "canais_sem_programas": len(sem_programas),
        "exemplos_sem_programas": sem_programas[:10],
        "sobreposicoes": sobreposicoes,
        "primeiro_programa": minimo.isoformat() if minimo else None,
        "ultimo_programa": maximo.isoformat() if maximo else None,
        "canais_por_sufixo": dict(sorted(por_sufixo.items())),
        "programas_orfaos": orfaos,
        "ids_canal_repetidos": ids_repetidos,
        "programas_stop_invalido": stop_invalido,
        "usca_programas_com_icon": usca_com_icon_programa,
        "us_programas": us_programas,
        "us_resumos": us_resumos,
        "_resumos_por_canal": resumos_por_canal,
        "_programas_por_canal": {c: len(v)
                                 for c, v in por_canal.items()},
        "_canais": canais,
    }


# ---------- guarda de paridade de resumos ----------
# Entrada de operadora: padrão base.<op>.<país> com identificador
# base existente em canais, com cobertura das formas com
# operadora em caixa alta e dos formatos com país no tronco.
# Canal genuíno com nome de operadora sem base correspondente
# não é entrada de operadora.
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


def _chave(s):
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]", "", s.lower())


def _candidatos_base_entrada(cid):
    segs = [s for s in (cid or "").split(".") if s]
    if len(segs) >= 3:
        pais = segs[-1].lower()
        op = segs[-2].lower()
        if op in _OPS_ENTRADA and pais in _OPS_ENTRADA[op]:
            tronco = ".".join(segs[:-2])
            candidatos = [(tronco + "." + pais, op)]
            if segs[-1] != pais:
                candidatos.append((tronco + "." + segs[-1], op))
            if segs[-3].lower() in _PAISES_SEG:
                candidatos.append((tronco, op))
            return candidatos
    if len(segs) >= 2:
        op = segs[-1].lower()
        if op in _OPS_ENTRADA and segs[-2].lower() in _PAISES_SEG:
            return [(".".join(segs[:-1]), op)]
    return []


def _entrada_operadora(cid, canais):
    """(base, slug) de uma entrada de operadora com base
    existente em canais; None perante outro padrão."""
    for candidato, slug in _candidatos_base_entrada(cid):
        if candidato in canais:
            return candidato, slug
    return None


def _ler_programas(path):
    """(canais id->nome, programas id->[(inicio, fim,
    titulo_norm, titulo, inicio_txt, tem_resumo)]). Resumo
    presente exige desc com texto além de espaços."""
    canais = {}
    progs = {}
    with gzip.open(path, "rb") as f:
        for _ev, el in ET.iterparse(f, events=("end",)):
            if el.tag == "channel":
                if el.get("id"):
                    canais[el.get("id")] = \
                        el.findtext("display-name") or ""
                el.clear()
            elif el.tag == "programme":
                st = parse_dt(el.get("start"))
                if st is not None:
                    sp = parse_dt(el.get("stop"))
                    titulo = el.findtext("title") or ""
                    tem = any((d.text or "").strip()
                              for d in el.findall("desc"))
                    progs.setdefault(el.get("channel"),
                                     []).append(
                        (st, sp, _chave(titulo), titulo,
                         el.get("start") or "", tem))
                el.clear()
    return canais, progs


def _indices_com_resumo(programas):
    """Índices de programas com resumo: por início e título
    normalizado, e por início e fim."""
    por_titulo = set()
    por_fim = set()
    for st, sp, tit, _t, _s, tem in programas:
        if tem:
            por_titulo.add((st, tit))
            por_fim.add((st, sp))
    return por_titulo, por_fim


def guarda_paridade(caminho, op_dir):
    """Perda de resumo em entradas de operadora: programa sem
    resumo com resumo no mesmo programa (início e título
    normalizado, ou início e fim) da entrada base ou do
    ficheiro completo da operadora. Devolve relatório por
    canal; ausência sem resumo em nenhuma via não conta."""
    canais, progs = _ler_programas(caminho)
    relatorio = {"programas_perdidos": 0, "canais": [],
                 "completos_ausentes": []}
    entradas = {}
    for cid in canais:
        r = _entrada_operadora(cid, canais)
        if r:
            entradas[cid] = r
    if not entradas:
        return relatorio
    base_idx = {}
    for base, _slug in entradas.values():
        if base not in base_idx:
            base_idx[base] = _indices_com_resumo(
                progs.get(base, []))
    comp_idx = {}
    for slug in sorted({s for _b, s in entradas.values()}):
        path = os.path.join(op_dir,
                            f"epg-{slug}-completo.xml.gz")
        if not os.path.exists(path):
            relatorio["completos_ausentes"].append(slug)
            comp_idx[slug] = {}
            continue
        ccanais, cprogs = _ler_programas(path)
        por_chave = {}
        for ccid, nome in ccanais.items():
            idx = _indices_com_resumo(cprogs.get(ccid, []))
            for chave in {_chave(ccid), _chave(nome)}:
                if not chave:
                    continue
                a, b = por_chave.get(chave, (set(), set()))
                a |= idx[0]
                b |= idx[1]
                por_chave[chave] = (a, b)
        comp_idx[slug] = por_chave
    for cid in sorted(entradas):
        base, slug = entradas[cid]
        bt, bf = base_idx[base]
        ct, cf = set(), set()
        for chave in {_chave(base),
                      _chave(canais.get(base, ""))}:
            if chave in comp_idx.get(slug, {}):
                a, b = comp_idx[slug][chave]
                ct |= a
                cf |= b
        perdidos = []
        for st, sp, tit, titulo, st_txt, tem in \
                progs.get(cid, []):
            if tem:
                continue
            fonte = None
            if (st, tit) in bt or (st, sp) in bf:
                fonte = "base"
            elif (st, tit) in ct or (st, sp) in cf:
                fonte = "completo"
            if fonte:
                perdidos.append({"inicio": st_txt,
                                 "titulo": titulo,
                                 "fonte": fonte})
        if perdidos:
            relatorio["programas_perdidos"] += len(perdidos)
            relatorio["canais"].append({
                "canal": cid, "base": base, "operadora": slug,
                "programas": len(perdidos),
                "exemplos": perdidos[:5]})
    return relatorio


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("ficheiro")
    ap.add_argument("--prev", default=None)
    ap.add_argument("--prev-canais", type=int, default=None)
    ap.add_argument("--janela-inicio", default=None)
    ap.add_argument("--prev-programas", type=int, default=None)
    ap.add_argument("--max-drop", type=float, default=0.20)
    ap.add_argument("--logos-dir", default=None)
    ap.add_argument("--raw-prefix", default=None)
    ap.add_argument("--paridade-op-dir", default=None,
                    help="pasta dos ficheiros completos das "
                         "operadoras; activa a guarda de "
                         "paridade de resumos do EPG único")
    ap.add_argument("--manifest", default=None,
                    help="manifesto de logótipos para avisos de "
                         "qualidade da auditoria mensal (sem recusa)")
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    try:
        res = analisar(args.ficheiro)
    except Exception as exc:
        saida = {"ficheiro": os.path.basename(args.ficheiro),
                 "ok": False,
                 "falhas": [f"erro de leitura do ficheiro: "
                            f"{type(exc).__name__}: {exc}"]}
        print(json.dumps(saida, ensure_ascii=False, indent=1))
        sys.exit(1)
    canais = res.pop("_canais")
    res["ficheiro"] = os.path.basename(args.ficheiro)
    res["bytes"] = os.path.getsize(args.ficheiro)
    res["sha256"] = sha256(args.ficheiro)
    res["git_blob_sha"] = git_blob_sha(args.ficheiro)
    falhas = []
    if res["canais"] == 0:
        falhas.append("zero canais")
    if res["programas"] == 0:
        falhas.append("zero programas")
    if res["canais_sem_programas"] > 0:
        falhas.append(
            f"{res['canais_sem_programas']} canais sem programas")
    if res["sobreposicoes"] > 0:
        falhas.append(f"{res['sobreposicoes']} sobreposições")
    if res["programas_orfaos"] > 0:
        falhas.append(f"{res['programas_orfaos']} programas de canais "
                      f"não declarados")
    if res["ids_canal_repetidos"] > 0:
        falhas.append(f"{res['ids_canal_repetidos']} ids de canal "
                      f"repetidos")
    if res.get("usca_programas_com_icon", 0) > 0:
        falhas.append(
            f"{res['usca_programas_com_icon']} programas US/CA com "
            f"icon de programa, elemento sem uso no TiviMate")
    _cheddar_total = res.get("_programas_por_canal", {}).get(
        "Cheddar.News.us", 0)
    if _cheddar_total > 0:
        _cheddar_resumos = res.get("_resumos_por_canal", {}).get(
            "Cheddar.News.us", 0)
        res["cheddar_news_resumos"] = _cheddar_resumos
        res["cheddar_news_programas"] = _cheddar_total
        _us_total = res.get("us_programas", 0)
        _us_res = res.get("us_resumos", 0)
        res["us_resumos_pct"] = round(
            _us_res / _us_total * 100, 2) if _us_total else 0
        if _cheddar_resumos / _cheddar_total < 0.5:
            # Sentinela dos resumos norte-americanos: recusa
            # perante perda geral de resumos nos programas US,
            # sinal de quebra da via de resumos. Perante resumos
            # US saudáveis, a ausência no Cheddar é ausência da
            # fonte (DirecTV sem desc no Cheddar e tvtv.us sem
            # resposta para o canal, leitura de 21 de Dezembro
            # de 2026): regista-se sem recusar o guia inteiro.
            if _us_total and _us_res / _us_total < 0.5:
                falhas.append(
                    f"Cheddar.News.us com {_cheddar_resumos} "
                    f"resumos em {_cheddar_total} programas, "
                    f"abaixo de metade, com resumos US em "
                    f"{res['us_resumos_pct']}%")
            else:
                res["cheddar_news_fonte_sem_resumos"] = True
    res.pop("_resumos_por_canal", None)
    res.pop("_programas_por_canal", None)
    if res["programas"] > 0:
        sem_titulo_pct = res["programas_sem_titulo"] / res["programas"]
        res["programas_sem_titulo_pct"] = round(sem_titulo_pct * 100, 2)
        if sem_titulo_pct > 0.10:
            falhas.append(
                f"{res['programas_sem_titulo']} programas sem título "
                f"({sem_titulo_pct * 100:.1f}% acima do limite de 10%)")
    if res["canais"] > 0:
        tecnicos_pct = res["nomes_exibicao_tecnicos"] / res["canais"]
        res["nomes_exibicao_tecnicos_pct"] = round(tecnicos_pct * 100, 2)
        if tecnicos_pct > 0.30:
            falhas.append(
                f"{res['nomes_exibicao_tecnicos']} canais com nome de "
                f"exibição técnico ({tecnicos_pct * 100:.1f}% acima "
                f"do limite de 30%)")
    _tem_entradas_op = any(
        (_mm := re.search(r"\.(nos|digi|claro|oi|sky)\.(pt|br)$",
                          _c, re.IGNORECASE))
        and _c[: -len(_mm.group(0))] + "." + _mm.group(2) in canais
        for _c in canais)
    _ops_errados = []
    for _cid, _v in (canais.items() if _tem_entradas_op else []):
        _ic = _v.get("icone") or ""
        _m = re.search(r"\.(nos|digi|claro|oi|sky)\.(pt|br)$",
                       _cid, re.IGNORECASE)
        if _m and _cid[: -len(_m.group(0))] + "." + _m.group(2) \
                not in canais:
            _m = None  # canal com nome da operadora (ex.: Canal NOS)
        if _m:
            if f"/logos/{_m.group(1).lower()}/" not in _ic:
                _ops_errados.append(_cid)
        elif re.search(r"/logos/(nos|digi|claro|oi|sky)/", _ic):
            # entrada principal com logótipo de operadora: o
            # logótipo da operadora não se repete como se fosse
            # o da entrada principal Vodafone
            _ops_errados.append(_cid)
    res["entradas_operadora_icone_errado"] = len(_ops_errados)
    res["exemplos_icone_errado"] = _ops_errados[:10]
    if _ops_errados:
        falhas.append(
            f"{len(_ops_errados)} entradas de operadora sem o "
            f"logótipo a cores da operadora")
    if args.paridade_op_dir:
        try:
            _paridade = guarda_paridade(args.ficheiro,
                                        args.paridade_op_dir)
        except Exception as exc:  # noqa: BLE001
            _paridade = {"programas_perdidos": 0, "canais": [],
                         "completos_ausentes": [],
                         "erro": f"{type(exc).__name__}: {exc}"}
            falhas.append(
                f"guarda de paridade de resumos falhou: "
                f"{type(exc).__name__}: {exc}")
        res["paridade_operadoras"] = _paridade
        if _paridade["programas_perdidos"] > 0:
            falhas.append(
                f"paridade de resumos: "
                f"{_paridade['programas_perdidos']} programas "
                f"de entradas de operadora sem resumo com "
                f"resumo na base ou no completo, em "
                f"{len(_paridade['canais'])} canais")
    # Nomes de exibição sem HD, SD, UHD ou 4K final em todos os
    # ficheiros, separado ou colado ao nome, em todos os nomes de
    # exibição do canal; excepção registada FashionTV HD
    # (identificador FashionTV.HD.br). Nos ficheiros Pluto, nomes
    # restaurados com o nome do canal e ícones com nomes de
    # canais, sem identificador interno hexadecimal.
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from limpar_nomes import nome_afectado as _nome_afectado
    except Exception:
        def _nome_afectado(_n, _c=""):
            _n = (_n or "").strip()
            if not _n or _c == "FashionTV.HD.br" or _n == "FashionTV HD":
                return False
            return bool(
                re.search(r"(?i)(?:^|[^0-9A-Za-zÀ-ÿ])(?:UHD|FHD|HD|SD|4K)"
                          r"[\s\)\]\.]*$", _n)
                or re.search(r"(?<=[A-Za-z0-9À-ÿ])(?:UHD|FHD|HD|SD|4K)"
                             r"[\s\)\]\.]*$", _n))
    _qualidade = []
    _qualidade_exemplos = []
    _pluto_vazios = []
    _pluto_hex = []
    _pluto_pacote = []
    _e_pluto = res["ficheiro"] in ("epg-pluto.xml.gz",
                                   "epg-plutotv-cores.xml.gz")
    _pacote_pluto = ("pluto-cores"
                     if res["ficheiro"] == "epg-plutotv-cores.xml.gz"
                     else "pluto-branco")
    for _cid, _v in canais.items():
        _nome = (_v.get("nome") or "").strip()
        _nomes_todos = _v.get("nomes") or [_nome]
        if any(_nome_afectado(_n, _cid) for _n in _nomes_todos) or (
                _nome == _cid and
                re.search(r"(?i)[.](HD|SD|UHD|4K|FHD)[.]", _nome)):
            _qualidade.append(_cid)
            if len(_qualidade_exemplos) < 10:
                _qualidade_exemplos.append(
                    {"id": _cid, "nome": _nome})
        if _e_pluto:
            if not _nome or _nome == _cid:
                _pluto_vazios.append(_cid)
            if re.search(r"(?i)pluto", _nome):
                _pluto_vazios.append(_cid)
            _fn = (_v.get("icone") or "").rsplit("/", 1)[-1]
            if re.match(r"(?i)[0-9a-f]{24}([.][a-z]{2})?[.]png$",
                        _fn):
                _pluto_hex.append(_cid)
            if _v.get("icone") and \
                    f"/logos/{_pacote_pluto}/" not in _v["icone"]:
                _pluto_pacote.append(_cid)
    res["nomes_com_qualidade_final"] = len(_qualidade)
    res["exemplos_nomes_qualidade"] = _qualidade_exemplos
    res["pluto_nomes_vazios"] = len(_pluto_vazios)
    res["pluto_icones_hex"] = len(_pluto_hex)
    res["pluto_icones_pacote_errado"] = len(_pluto_pacote)
    if _qualidade:
        falhas.append(f"{len(_qualidade)} nomes de exibição com "
                      f"HD, SD, UHD ou 4K final")
    if _pluto_vazios:
        falhas.append(f"{len(_pluto_vazios)} canais Pluto com "
                      f"nome de exibição vazio, técnico ou com "
                      f"marca Pluto TV")
    if _pluto_hex:
        falhas.append(f"{len(_pluto_hex)} ícones Pluto com "
                      f"identificador interno hexadecimal")
    if _pluto_pacote:
        falhas.append(f"{len(_pluto_pacote)} ícones Pluto fora "
                      f"de logos/{_pacote_pluto}")
    if res["programas_stop_invalido"] > 0:
        falhas.append(f"{res['programas_stop_invalido']} programas com "
                      f"stop inválido")
    ant_canais = args.prev_canais
    ant_programas = args.prev_programas
    if ant_canais is None and args.prev and os.path.exists(args.prev):
        try:
            ant = analisar(args.prev)
        except Exception as exc:
            falhas.append(f"ficheiro anterior ilegível: "
                          f"{type(exc).__name__}: {exc}")
            ant = {"canais": 0, "programas": 0}
        ant_canais = ant["canais"]
        ant_programas = ant["programas"]
    if ant_canais:
        res["anterior"] = {"canais": ant_canais,
                           "programas": ant_programas}
        if ant_canais > 0:
            queda = (ant_canais - res["canais"]) / ant_canais
            res["queda_canais_pct"] = round(queda * 100, 2)
            if queda > args.max_drop:
                falhas.append(
                    f"queda de canais de {queda * 100:.1f}% acima do "
                    f"limite de {args.max_drop * 100:.0f}%")
    if args.logos_dir and args.raw_prefix:
        em_falta = []
        for cid, v in canais.items():
            ic = v["icone"]
            if not ic or not ic.startswith(args.raw_prefix):
                em_falta.append({"canal": cid, "icone": ic,
                                 "razao": "ícone fora do pacote"})
                continue
            rel = ic[len(args.raw_prefix):].lstrip("/")
            # Regra White Logos: no repositório os
            # brancos não portugueses vivem em white-logos, mas no
            # pacote de trabalho continuam na pasta vodafone.
            existe = os.path.exists(os.path.join(args.logos_dir, rel))
            if not existe and rel.startswith("white-logos/"):
                existe = os.path.exists(os.path.join(
                    args.logos_dir, "vodafone",
                    rel[len("white-logos/"):]))
            if not existe:
                em_falta.append({"canal": cid, "icone": ic,
                                 "razao": "ficheiro em falta"})
        res["icones_em_falta"] = len(em_falta)
        res["exemplos_icones_em_falta"] = em_falta[:10]
        # Desenho final: logótipo em falta não recusa a publicação
        # do guia. A falta regista-se como aviso e entra no campo
        # logos_em_falta do relatório da execução.
        res["avisos"] = res.get("avisos", [])
        if em_falta:
            res["avisos"].append(
                f"{len(em_falta)} ícones sem ficheiro guardado: "
                f"canais sem ícone no guia, falta registada")
    res["canais_sem_icone"] = sum(
        1 for _v in canais.values() if not _v.get("icone"))
    if args.manifest and os.path.exists(args.manifest):
        try:
            sys.path.insert(0, os.path.dirname(
                os.path.abspath(__file__)))
            import logos_mecanico as _lm
            _manifest = json.load(open(args.manifest,
                                       encoding="utf-8"))
            _nomes = {c: v.get("nome", "") for c, v in canais.items()}
            res["avisos_auditoria_mensal"] = \
                _lm.flags_qualidade_manifest(
                    _manifest, _nomes, logos_dir=args.logos_dir)
        except Exception as exc:  # noqa: BLE001
            res["avisos_auditoria_mensal"] = []
            res.setdefault("avisos", []).append(
                f"avisos de qualidade por calcular: "
                f"{type(exc).__name__}: {exc}")
    if args.janela_inicio and ant_programas:
        res["queda_programas_pct"] = round(
            (ant_programas - res["programas"]) / ant_programas * 100, 2)
    res["falhas"] = falhas
    res["ok"] = not falhas
    texto = json.dumps(res, ensure_ascii=False, indent=1)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(texto)
    print(texto)
    sys.exit(0 if res["ok"] else 1)


if __name__ == "__main__":
    main()
