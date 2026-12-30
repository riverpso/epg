#!/usr/bin/env python3
"""Actualização diária completa do EPG sem o Muse.

Corre no GitHub Actions (ou localmente para teste) e faz:
1. recolhas frescas do iptv-org com reposição da guia anterior em
   falha de fonte;
2. construção do EPG único final com restauração dos programas bons
   anteriores nos canais de fontes falhadas e junção M3UPT;
3. construção dos dezanove ficheiros de operadora (sete de
   Portugal e do Brasil e doze a cores dos outros países);
4. logótipos apenas lidos das pastas guardadas, sem criação
   nem substituição na construção diária; perante ficheiro em
   falta o canal sai sem ícone e a falta regista-se em
   logos_em_falta;
5. verificação de cada ficheiro candidato e publicação apenas dos
   aprovados: ficheiro que falhe a verificação mantém o anterior
   publicado e regista a falha em automation/last-run.json.

Variáveis de ambiente:
  EPG_REPO_DIR raiz do repositório riverpso/epg (checkout)
  EPG_WORK pasta de trabalho temporária
  EPG_WINDOW_START primeiro dia da janela (AAAA-MM-DD); por omissão,
                    hoje em Europe/Lisbon
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

AUT = os.path.dirname(os.path.abspath(__file__))
REPO = os.environ.get("EPG_REPO_DIR", os.path.join(AUT, ".."))
WORK = os.environ.get("EPG_WORK", "/tmp/epg-work")
IPTV = os.path.join(WORK, "iptv-org-epg")
GUIDES = os.path.join(IPTV, "guides")
REC = os.path.join(WORK, "reconstrucao")
BUILD = os.path.join(WORK, "build")
OPW = os.path.join(WORK, "operadoras")
LOGOS = os.path.join(WORK, "logos")
LOGOS_BACKUP = os.path.join(WORK, "logos-backup")
M3UPT = os.path.join(WORK, "m3upt")
ALTW = os.path.join(WORK, "alt")
LOGS = os.path.join(WORK, "logs")
OVERLAY = os.path.join(AUT, "iptv-org-overlay")
RAW_BASE = "https://raw.githubusercontent.com/riverpso/epg/main/logos"

OPERADORAS_PT_BR = ["vodafone", "nos", "digi", "vivo", "claro",
                    "oi", "sky"]
# Operadoras a cores dos outros países: Sky UK, Virgin Media,
# Movistar Plus+,
# Orange TV ES, Canal+, Orange FR, Sky Italia, TIMvision, Bell,
# Rogers, DirecTV e Xfinity. Cada uma tem grelha própria datada,
# logótipos a cores em logos/<operadora> e ficheiro completo
# epg-<operadora>.<país>.xml.gz (ver SAIDA_POR_OPERADORA).
OPERADORAS_PAISES = ["sky-uk", "virgin-media", "movistar",
                     "orange-es", "canal-plus", "orange-fr",
                     "sky-it", "timvision", "bell", "rogers",
                     "directv", "xfinity"]
OPERADORAS = OPERADORAS_PT_BR + OPERADORAS_PAISES
# Nome do ficheiro de saída publicado por slug de operadora: o
# nome inclui o código do país. O slug continua a ser o
# identificador interno (etapas, pastas de logótipos e
# resolvido_ok); só o nome de saída muda. Slugs com país no
# próprio slug (sky-uk, orange-es, orange-fr e sky-it) perdem
# esse sufixo no nome: epg-sky.uk.xml.gz, epg-orange.es.xml.gz,
# epg-orange.fr.xml.gz e epg-sky.it.xml.gz.
SAIDA_POR_OPERADORA = {
    "vodafone": "epg-vodafone.pt.xml.gz",
    "nos": "epg-nos.pt.xml.gz",
    "digi": "epg-digi.pt.xml.gz",
    "vivo": "epg-vivo.br.xml.gz",
    "claro": "epg-claro.br.xml.gz",
    "oi": "epg-oi.br.xml.gz",
    "sky": "epg-sky.br.xml.gz",
    "mi-tv": "epg-mi-tv.br.xml.gz",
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
# Mapa inverso: do nome de saída publicado para o slug interno.
# Substitui a antiga extracção por corte do nome do ficheiro,
# que com o código do país já não devolve o slug.
OPERADORA_POR_SAIDA = {v: k for k, v in SAIDA_POR_OPERADORA.items()}
# 22 ficheiros: EPG único, 19 de operadora, Pluto TV separado e
# Pluto TV a cores
FICHEIROS = ["epg.xml.gz"] + [SAIDA_POR_OPERADORA[op] for op in OPERADORAS] + ["epg-pluto.xml.gz", "epg-plutotv-cores.xml.gz"]

falhas_globais = []

sys.path.insert(0, AUT)
import logos_mecanico as lm  # noqa: E402


def _hash_ficheiro_logo(rel):
    p = os.path.join(LOGOS, rel)
    if not rel or not os.path.exists(p):
        return None
    return hashlib.sha256(open(p, "rb").read()).hexdigest()


def _ficheiro_saneado_logo(cid):
    import re as _re
    import unicodedata as _ud
    n = _ud.normalize("NFKD", cid).encode("ascii", "ignore").decode()
    return _re.sub(r"[^A-Za-z0-9._-]", "-", n) + ".png"


def remover_icones_sem_ficheiro(caminho, guia, correccoes=None,
                                manifest=None):
    """Garantia mecânica de ícones sobre um guia candidato.

    Retira elementos de ícone cujo ficheiro guardado não existe
    nas pastas e regista as faltas. Perante correcção visual
    registada, o ícone só fica quando aponta para ficheiro
    guardado com o hash corrigido registado; correcção sem
    logótipo correcto, fonte defeituosa registada e ficheiro
    corrigido em falta retiram o ícone e registam a falta.
    Nenhum logótipo é criado e nenhum endereço é inventado."""
    import gzip as _gz
    import xml.etree.ElementTree as _ET
    correccoes = correccoes or {}
    manifest = manifest or {}
    pacote_guia = OPERADORA_POR_SAIDA.get(guia) or (
        "pluto-branco" if guia == "epg-pluto.xml.gz" else
        "pluto-cores" if guia == "epg-plutotv-cores.xml.gz" else "")
    # identificadores do guia, para reconhecer entradas de
    # operadora com base presente (mesma regra da guarda)
    _ids_guia = set()
    try:
        with _gz.open(caminho, "rb") as _f_ids:
            for _ev_i, _el_i in _ET.iterparse(
                    _f_ids, events=("end",)):
                if _el_i.tag == "channel":
                    if _el_i.get("id"):
                        _ids_guia.add(_el_i.get("id"))
                    _el_i.clear()
                elif _el_i.tag == "programme":
                    break
    except Exception:
        _ids_guia = set()

    def _entrada_op(cid):
        _m = re.search(r"\.(nos|digi|claro|oi|sky)\.(pt|br)$",
                       cid, re.IGNORECASE)
        if not _m:
            return None
        _base = cid[: -len(_m.group(0))] + "." + _m.group(2)
        if _base in _ids_guia:
            return _m.group(1).lower(), _base
        _base2 = cid[: -len(_m.group(0))] + "." + \
            _m.group(2).lower()
        if _base2 in _ids_guia:
            return _m.group(1).lower(), _base2
        return None

    _hashes_pacote = {}

    def _ficheiro_por_hash(pacote, hash_alvo):
        if not pacote or not hash_alvo:
            return None
        if pacote not in _hashes_pacote:
            _mapa = {}
            _dir = os.path.join(LOGOS, pacote)
            if os.path.isdir(_dir):
                for _fn in sorted(os.listdir(_dir)):
                    if _fn.endswith(".png"):
                        _h = _hash_ficheiro_logo(
                            pacote + "/" + _fn)
                        if _h:
                            _mapa.setdefault(_h, _fn)
            _hashes_pacote[pacote] = _mapa
        _fn = _hashes_pacote[pacote].get(hash_alvo)
        return pacote + "/" + _fn if _fn else None

    faltas = []
    tmp = caminho + ".sem-faltas.tmp"
    with _gz.open(caminho, "rb") as fin, _gz.open(tmp, "wb") as fout:
        fout.write(b"<?xml version='1.0' encoding='utf-8'?>\n")
        ctx = _ET.iterparse(fin, events=("start", "end"))
        aberto = False
        for ev, el in ctx:
            if ev == "start" and el.tag == "tv" and not aberto:
                attrs = "".join(f' {k}="{_ET._escape_attrib(v)}"'
                                for k, v in el.attrib.items())
                fout.write(f"<tv{attrs}>\n".encode("utf-8"))
                aberto = True
            elif ev == "end" and el.tag == "channel":
                cid = el.get("id", "")
                dn = el.find("display-name")
                nome = (dn.text if dn is not None else cid) or cid
                reg = correccoes.get(cid)
                icones = el.findall("icon")
                if reg is not None and reg.get("url") is None:
                    for ic in icones:
                        el.remove(ic)
                    _fic = (manifest.get(cid, {}).get("ficheiro")
                            or f"{cid}.png")
                    faltas.append(lm.entrada_falta(
                        cid, nome, pacote_guia or "white-logos", _fic,
                        guia,
                        razao="correcção registada: sem logótipo "
                              "correcto"))
                elif reg is not None:
                    # candidatos a ficheiro guardado do canal,
                    # pela pasta certa do canal: entrada de
                    # operadora fica com o logótipo a cores da
                    # operadora (o hash corrigido registado é o
                    # da versão branca da entrada principal e
                    # não substitui o a cores); guias Pluto
                    # ficam na pasta Pluto do guia, sem nomes
                    # hexadecimais; entrada principal nunca
                    # recebe logótipo de pasta de operadora.
                    _mf = manifest.get(cid, {}).get("ficheiro")
                    _srcs = []
                    for ic in icones:
                        src = ic.get("src") or ""
                        if src.startswith(RAW_BASE):
                            _srcs.append(
                                src[len(RAW_BASE):].lstrip("/"))
                    _e_pluto_g = guia in PLUTO_PAR
                    _op_e = _entrada_op(cid) \
                        if guia == "epg.xml.gz" else None
                    candidatos = []
                    _hash_c = reg.get("hash_corrigido")
                    if _e_pluto_g:
                        _hexfn = re.compile(
                            r"(?i)[0-9a-f]{24}([.][a-z]{2})?"
                            r"[.]png$")
                        for rel in _srcs:
                            if rel.startswith(
                                    pacote_guia + "/") and \
                                    not _hexfn.match(
                                        rel.rsplit("/", 1)[-1]):
                                candidatos.append(rel)
                        _por_hash = _ficheiro_por_hash(
                            pacote_guia, _hash_c)
                        if _por_hash and not _hexfn.match(
                                _por_hash.rsplit("/", 1)[-1]):
                            candidatos.append(_por_hash)
                        candidatos.append(
                            f"{pacote_guia}/"
                            f"{_ficheiro_saneado_logo(cid)}")
                    elif _op_e:
                        _op_c, _base_c = _op_e
                        for rel in _srcs:
                            if rel.startswith(_op_c + "/"):
                                candidatos.append(rel)
                        _por_hash = _ficheiro_por_hash(
                            _op_c, _hash_c)
                        if _por_hash:
                            candidatos.append(_por_hash)
                        for _fn_c in (
                                _base_c + ".png", cid + ".png",
                                _ficheiro_saneado_logo(_base_c),
                                _ficheiro_saneado_logo(cid),
                                _mf or "",
                                reg.get("ficheiro") or ""):
                            if _fn_c:
                                candidatos.append(
                                    _op_c + "/" + _fn_c)
                    else:
                        candidatos.extend(_srcs)
                        if _mf:
                            candidatos.append(
                                ("vodafone"
                                 if _mf.endswith(".pt.png")
                                 else "white-logos") + "/" + _mf)
                        if pacote_guia:
                            candidatos.append(
                                f"{pacote_guia}/{cid}.png")
                            candidatos.append(
                                f"{pacote_guia}/"
                                f"{_ficheiro_saneado_logo(cid)}")
                        if guia == "epg.xml.gz":
                            candidatos = [
                                r for r in candidatos
                                if not re.match(
                                    r"(nos|digi|claro|oi|sky)/",
                                    r)]
                    corrigido_rel = None
                    for rel in candidatos:
                        h = _hash_ficheiro_logo(rel)
                        if h is None:
                            continue
                        if _hash_c and h == _hash_c:
                            corrigido_rel = rel
                            break
                        if (_e_pluto_g or _op_e) and \
                                not lm.url_e_defeituosa_registada(
                                    f"{RAW_BASE}/{rel}", reg, h):
                            corrigido_rel = rel
                            break
                        if not (_e_pluto_g or _op_e) and \
                                not _hash_c and \
                                not lm.url_e_defeituosa_registada(
                                    f"{RAW_BASE}/{rel}", reg, h):
                            corrigido_rel = rel
                            break
                    for ic in icones:
                        el.remove(ic)
                    if corrigido_rel:
                        novo = _ET.Element(
                            "icon",
                            {"src": f"{RAW_BASE}/{corrigido_rel}"})
                        pos = 0
                        for i, filho in enumerate(el):
                            if filho.tag == "display-name":
                                pos = i + 1
                        el.insert(pos, novo)
                    else:
                        _fic = (_mf or reg.get("ficheiro")
                                or f"{cid}.png")
                        _pac_f = (_op_e[0] if _op_e else
                                  pacote_guia or "white-logos")
                        faltas.append(lm.entrada_falta(
                            cid, nome, _pac_f, _fic, guia,
                            razao="correcção registada pendente de "
                                  "ficheiro corrigido na pasta"))
                else:
                    for ic in icones:
                        src = ic.get("src") or ""
                        if src.startswith(RAW_BASE):
                            rel = src[len(RAW_BASE):].lstrip("/")
                            pacote = rel.split("/", 1)[0] \
                                if "/" in rel else ""
                            ficheiro = rel.rsplit("/", 1)[-1]
                            if not os.path.exists(
                                    os.path.join(LOGOS, rel)):
                                # entrada de operadora com o
                                # ficheiro guardado na pasta da
                                # operadora sob outro nome do
                                # canal: o endereço passa para
                                # esse ficheiro
                                _op_e2 = _entrada_op(cid) \
                                    if guia == "epg.xml.gz" \
                                    else None
                                _alt = None
                                if _op_e2:
                                    for _fn_a in (
                                            _op_e2[1] + ".png",
                                            cid + ".png",
                                            _ficheiro_saneado_logo(
                                                _op_e2[1]),
                                            ficheiro):
                                        _rel_a = (_op_e2[0] + "/"
                                                  + _fn_a)
                                        if os.path.exists(
                                                os.path.join(
                                                    LOGOS, _rel_a)):
                                            _alt = _rel_a
                                            break
                                if _alt:
                                    ic.set(
                                        "src",
                                        f"{RAW_BASE}/{_alt}")
                                else:
                                    el.remove(ic)
                                    faltas.append(
                                        lm.entrada_falta(
                                            cid, nome, pacote,
                                            ficheiro, guia))
                fout.write(_ET.tostring(el, encoding="utf-8") + b"\n")
                el.clear()
            elif ev == "end" and el.tag == "programme":
                fout.write(_ET.tostring(el, encoding="utf-8") + b"\n")
                el.clear()
        fout.write(b"</tv>\n")
    os.replace(tmp, caminho)
    return faltas


def ler_json_seguro(caminho, padrao=None):
    try:
        with open(caminho, encoding="utf-8") as f:
            return json.load(f)
    except Exception:  # noqa: BLE001
        return padrao if padrao is not None else {}


def log(msg):
    print(f"[{datetime.now(timezone.utc).strftime('%H:%M:%S')}] {msg}",
          flush=True)


def correr(nome, cmd, env=None, cwd=None, obrigatorio=False):
    caminho_log = os.path.join(LOGS, nome + ".log")
    log(f"a correr {nome}: {' '.join(cmd[:6])}...")
    with open(caminho_log, "w", encoding="utf-8") as lf:
        r = subprocess.run(cmd, env=env, cwd=cwd, stdout=lf,
                           stderr=subprocess.STDOUT)
    if r.returncode != 0:
        cauda = ""
        try:
            with open(caminho_log, encoding="utf-8", errors="ignore") as f:
                cauda = " ".join(f.read().splitlines()[-5:])[:500]
        except Exception:
            pass
        falhas_globais.append({"etapa": nome, "rc": r.returncode,
                               "mensagem": cauda})
        log(f"FALHA {nome} rc={r.returncode}: {cauda[:200]}")
        print(f"::error::Etapa {nome} falhou (rc={r.returncode}): "
              f"{cauda[:300]}", flush=True)
        if obrigatorio:
            raise SystemExit(f"etapa obrigatória falhou: {nome}")
        return False
    log(f"ok {nome}")
    return True


def _parse_dt_verificador(s):
    """Mesma leitura de datas de verify_epg.parse_dt."""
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


def _canais_epg(caminho):
    """Identificador e primeiro nome de exibição por canal, em fluxo."""
    import gzip as _gz_canais
    import xml.etree.ElementTree as _ET_canais
    canais = {}
    if not caminho or not os.path.exists(caminho):
        return canais
    with _gz_canais.open(caminho, "rb") as f:
        for _ev, el in _ET_canais.iterparse(f, events=("end",)):
            if el.tag == "channel":
                cid = el.get("id") or ""
                if cid not in canais:
                    canais[cid] = el.findtext("display-name") or cid
                el.clear()
            elif el.tag == "programme":
                el.clear()
    return canais


def _limpar_sobreposicoes_epg(caminho, etapa):
    """Descarta só programas sobrepostos, sem retirar canais.

    Leitura XML em fluxo, independente da ordem dos atributos.
    Datas e intervalos seguem verify_epg.analisar: fim ausente,
    inválido ou não posterior ao início vale início mais 30
    minutos; programa sem início válido fica, porque o verificador
    não o conta para sobreposições; por canal, ordenação por início
    e fim, mantém-se o primeiro e descarta-se cada programa que
    comece antes do maior fim já visto nesse canal, incluindo fins
    de programas descartados, tal como o verificador conta. Todas
    as declarações de canal são reescritas, mesmo canal que fique
    sem programas nesta limpeza.
    """
    import gzip as _gz_sobre
    import xml.etree.ElementTree as _ET_sobre
    from datetime import timedelta as _td_sobre

    nomes = {}
    intervalos = {}
    programas_antes = 0
    programas_por_canal = {}
    with _gz_sobre.open(caminho, "rb") as f:
        for _ev, el in _ET_sobre.iterparse(f, events=("end",)):
            if el.tag == "channel":
                cid = el.get("id") or ""
                if cid not in nomes:
                    nomes[cid] = el.findtext("display-name") or cid
                el.clear()
            elif el.tag == "programme":
                cid = el.get("channel") or ""
                programas_por_canal[cid] = \
                    programas_por_canal.get(cid, 0) + 1
                inicio = _parse_dt_verificador(el.get("start"))
                if inicio is not None:
                    fim = _parse_dt_verificador(el.get("stop"))
                    if fim is None or fim <= inicio:
                        fim = inicio + _td_sobre(minutes=30)
                    intervalos.setdefault(cid, []).append(
                        (inicio, fim, programas_antes))
                programas_antes += 1
                el.clear()

    manter = set(range(programas_antes))
    descartados_por_canal = {}
    for cid, ivs in intervalos.items():
        ivs.sort()
        maior_fim = None
        for inicio, fim, idx in ivs:
            if maior_fim is not None and inicio < maior_fim:
                manter.discard(idx)
                descartados_por_canal[cid] = \
                    descartados_por_canal.get(cid, 0) + 1
            maior_fim = fim if maior_fim is None or \
                fim > maior_fim else maior_fim
    descartados = programas_antes - len(manter)

    if descartados:
        tmp = caminho + ".sem-sobreposicoes"
        idx = 0
        aberto = False
        with _gz_sobre.open(caminho, "rb") as fin, \
                _gz_sobre.open(tmp, "wb", compresslevel=9) as fout:
            fout.write(b"<?xml version='1.0' encoding='utf-8'?>\n")
            for ev, el in _ET_sobre.iterparse(
                    fin, events=("start", "end")):
                if ev == "start" and el.tag == "tv" and not aberto:
                    attrs = "".join(
                        f' {k}="{_ET_sobre._escape_attrib(v)}"'
                        for k, v in el.attrib.items())
                    fout.write(f"<tv{attrs}>\n".encode("utf-8"))
                    aberto = True
                elif ev == "end" and el.tag == "channel":
                    fout.write(_ET_sobre.tostring(
                        el, encoding="utf-8") + b"\n")
                    el.clear()
                elif ev == "end" and el.tag == "programme":
                    if idx in manter:
                        fout.write(_ET_sobre.tostring(
                            el, encoding="utf-8") + b"\n")
                    idx += 1
                    el.clear()
            fout.write(b"</tv>\n")
        os.replace(tmp, caminho)

    canais_depois = _canais_epg(caminho) if descartados else nomes
    canais_saidos = [
        {"id": cid, "nome": nomes[cid],
         "causa": "declaração de canal ausente depois da limpeza"}
        for cid in sorted(set(nomes) - set(canais_depois))]
    por_canal = {}
    for cid in sorted(descartados_por_canal):
        antes = programas_por_canal.get(cid, 0)
        fora = descartados_por_canal[cid]
        por_canal[cid] = {
            "nome": nomes.get(cid, cid),
            "programas_antes": antes,
            "programas_descartados": fora,
            "programas_depois": antes - fora,
            "causa": "programa sobreposto a programa anterior "
                     "mantido ou ao maior fim já visto no canal; "
                     "mantém-se o primeiro por início e fim",
        }
    stats = {
        "etapa": etapa,
        "programas_antes": programas_antes,
        "programas_descartados": descartados,
        "programas_depois": programas_antes - descartados,
        "canais_antes": len(nomes),
        "canais_depois": len(canais_depois),
        "canais_saidos": canais_saidos,
        "por_canal": por_canal,
    }
    log(f"sobreposições removidas do EPG único ({etapa}): "
        f"{descartados} programas em {len(por_canal)} canais; "
        f"canais {len(nomes)} para {len(canais_depois)}")
    return stats


def verificar(caminho, prev=None, max_drop=0.20, logos=False,
              prev_stats=None, paridade_op_dir=None):
    cmd = [sys.executable, os.path.join(AUT, "verify_epg.py"), caminho,
           "--max-drop", str(max_drop),
           "--janela-inicio", os.environ.get("EPG_WINDOW_START", "")]
    if paridade_op_dir:
        cmd += ["--paridade-op-dir", paridade_op_dir]
    if prev_stats and prev_stats.get("canais"):
        cmd += ["--prev-canais", str(prev_stats["canais"]),
                "--prev-programas", str(prev_stats.get("programas", 0))]
    elif prev:
        cmd += ["--prev", prev]
    if logos:
        cmd += ["--logos-dir", LOGOS, "--raw-prefix", RAW_BASE,
                "--manifest", os.path.join(WORK, "logos-manifest.json")]
    r = subprocess.run(cmd, capture_output=True, text=True)
    try:
        dados = json.loads(r.stdout)
    except Exception:
        dados = {"ok": False, "falhas": [f"verificação sem saída: "
                                         f"{r.stderr[-600:]}"]}
    return dados


PLUTO_PAR = ("epg-pluto.xml.gz", "epg-plutotv-cores.xml.gz")


def _hash_programas_epg(caminho):
    """Hash canónico dos programas de um EPG: canal, início,
    fim e elementos completos de cada programa. Ícones de canal
    ficam fora, pelo que branco e cores têm o mesmo hash
    perante programas iguais. Hash semântico, igual ao de
    build_pluto_pastas.hash_programas: atributos ordenados,
    texto sem espaços de formatação e icon de programa fora;
    diferenças só de serialização não contam como programas
    diferentes."""
    import gzip as _gz_h
    import xml.etree.ElementTree as _ET_h
    h = hashlib.sha256()
    n = 0
    with _gz_h.open(caminho, "rb") as f:
        for _ev, el in _ET_h.iterparse(f, events=("end",)):
            if el.tag == "programme":
                _filhos = tuple(
                    (ch.tag, tuple(sorted(ch.attrib.items())),
                     (ch.text or "").strip(),
                     tuple((nn.tag,
                            tuple(sorted(nn.attrib.items())),
                            (nn.text or "").strip())
                           for nn in ch))
                    for ch in el if ch.tag != "icon")
                h.update(repr((el.get("channel"), el.get("start"),
                               el.get("stop"),
                               _filhos)).encode())
                h.update(b"\n")
                n += 1
                el.clear()
            elif el.tag == "channel":
                el.clear()
    return h.hexdigest(), n


def _par_pluto_aprovado(hash_branco, hash_cores, v_branco, v_cores,
                        dups_branco, dups_cores):
    """Par Pluto atómico: aprovado apenas perante verificações
    aprovadas nos dois ficheiros, sem duplicados e com hashes
    de programas iguais."""
    if not hash_branco or hash_branco != hash_cores:
        return False
    if not (v_branco or {}).get("ok") or not (v_cores or {}).get("ok"):
        return False
    if dups_branco or dups_cores:
        return False
    return True


def hashes_pack(pasta):
    saida = {}
    if not os.path.isdir(pasta):
        return saida
    for f in sorted(os.listdir(pasta)):
        if f.endswith(".png"):
            saida[f] = hashlib.sha256(
                open(os.path.join(pasta, f), "rb").read()).hexdigest()
    return saida


def duplicados_pack(pasta, ficheiros_referenciados):
    """Hashes repetidos entre ficheiros distintos referenciados."""
    por_hash = {}
    for f in ficheiros_referenciados:
        p = os.path.join(pasta, f)
        if not os.path.exists(p):
            continue
        h = hashlib.sha256(open(p, "rb").read()).hexdigest()
        por_hash.setdefault(h, []).append(f)
    return {h: fs for h, fs in por_hash.items() if len(fs) > 1}


def icones_referenciados(caminho_epg, pacote):
    import gzip
    import re
    refs = set()
    padrao = re.compile(r"logos/" + pacote + r"/([^\"/]+\.png)")
    try:
        with gzip.open(caminho_epg, "rt", encoding="utf-8",
                       errors="ignore") as f:
            for linha in f:
                for m in padrao.finditer(linha):
                    refs.add(m.group(1))
    except Exception as e: # noqa: BLE001
        falhas_globais.append(
            {"etapa": "icones-referenciados", "rc": 1,
             "mensagem": f"{caminho_epg}: {type(e).__name__}: {e}"[:300]})
    return refs


def main():
    inicio = datetime.now(timezone.utc)
    janela = os.environ.get("EPG_WINDOW_START") or \
        inicio.astimezone(ZoneInfo("Europe/Lisbon")).date().isoformat()
    os.environ["EPG_WINDOW_START"] = janela
    log(f"janela: {janela} (8 dias)")

    for d in (WORK, BUILD, OPW, M3UPT, ALTW, LOGS, REC, GUIDES,
              os.path.join(REC, "logs"),
              os.path.join(REC, "guias-anteriores"),
              os.path.join(WORK, "fontes-cache"),
              os.path.join(WORK, "logos-cache")):
        os.makedirs(d, exist_ok=True)

    # --- preparação das pastas de trabalho ---
    if os.path.isdir(os.path.join(REPO, "logos")):
        shutil.copytree(os.path.join(REPO, "logos"), LOGOS,
                        dirs_exist_ok=True)
        shutil.copytree(os.path.join(REPO, "logos"), LOGOS_BACKUP,
                        dirs_exist_ok=True)
    os.makedirs(LOGOS, exist_ok=True)
    for nome in os.listdir(os.path.join(AUT, "operadoras")):
        src = os.path.join(AUT, "operadoras", nome)
        if os.path.isfile(src) and not nome.endswith(".py"):
            shutil.copyfile(src, os.path.join(OPW, nome))
    for nome in ("lista-confirmada.json", "logos-registo.json",
                 "juntar_m3upt_diario.py"):
        shutil.copyfile(os.path.join(AUT, "m3upt", nome),
                        os.path.join(M3UPT, nome))
    shutil.copyfile(os.path.join(AUT, "final", "alt", "em-falta-br.json"),
                    os.path.join(ALTW, "em-falta-br.json"))
    manifest_work = os.path.join(WORK, "logos-manifest.json")
    shutil.copyfile(os.path.join(AUT, "data", "logos-manifest.json"),
                    manifest_work)
    # Instantâneo dos logótipos guardados: a guarda mecânica no
    # fim compara hashes e recusa publicação perante alteração,
    # apagamento ou criação não registada.
    hashes_logos_antes = lm.instantaneo_hashes(LOGOS)
    log(f"logótipos guardados no instantâneo inicial: "
        f"{len(hashes_logos_antes)}")

    env = dict(os.environ)
    env.update({
        "EPG_WORK": WORK, "EPG_REPO_DIR": REPO,
        "EPG_IPTV_DIR": IPTV, "EPG_IPTV_GUIDES": GUIDES,
        "EPG_IPTV_SITES": os.path.join(IPTV, "sites"),
        "EPG_REC_DIR": REC, "EPG_ALT_DIR": os.path.join(AUT, "final",
                                                        "alt"),
        "EPG_ALT_WORK": ALTW, "EPG_OVERLAY_DIR": OVERLAY,
        "EPG_OP_WORK": OPW,
        "EPG_OP_SCRIPTS": os.path.join(AUT, "operadoras"),
        "EPG_LOGOS_DIR": LOGOS,
        "EPG_LOGOS_VODAFONE_DIR": os.path.join(LOGOS, "vodafone"),
        "EPG_LOGOS_CACHE": os.path.join(WORK, "logos-cache"),
        "EPG_M3UPT_DIR": M3UPT,
        "EPG_MAPA_NOS": os.path.join(OVERLAY, "mapa-nos.json"),
        "EPG_PREV_EPG": os.path.join(REPO, "epg.xml.gz"),
        "EPG_BASE_EPG": os.path.join(BUILD, "epg-base.xml.gz"),
        "EPG_OUT_EPG": os.path.join(BUILD, "epg-final-prelogos.xml.gz"),
        "EPG_BUILD_LOG": os.path.join(REC, "logs", "build-final.log"),
        "EPG_OUTPUT": os.path.join(BUILD, "epg-base.xml.gz"),
        "PYTHONUNBUFFERED": "1",
    })

    # --- 1. recolhas ---
    correr("recolhas", ["bash", os.path.join(AUT, "final",
                                             "recolher_fresco.sh")],
           env=env)
    recolhas = {}
    rp = os.path.join(REC, "recolhas.json")
    if os.path.exists(rp):
        recolhas = json.load(open(rp, encoding="utf-8"))
        boas = {r["guia"] for r in recolhas.get("recolhas", [])
                if r.get("estado") == "ok"}
        for g in sorted(boas):
            origem = os.path.join(GUIDES, g)
            if os.path.exists(origem):
                shutil.copyfile(origem,
                                os.path.join(REC, "guias-anteriores", g))

    # --- 2. construção do EPG único ---
    build_ok = correr("build-final",
                      [sys.executable, os.path.join(AUT, "final",
                                                    "build_final.py")],
                      env=env)
    # o log da construção é a entrada do pós-processamento
    shutil.copyfile(os.path.join(LOGS, "build-final.log"),
                    os.path.join(REC, "logs", "build-final.log"))
    pos_ok = False
    if build_ok:
        pos_ok = correr("pos-processamento",
                        [sys.executable, os.path.join(
                            AUT, "final", "pos_processamento.py")],
                        env=env)
    pos_rel = {}
    pp = os.path.join(REC, "pos-processamento.json")
    if os.path.exists(pp):
        pos_rel = json.load(open(pp, encoding="utf-8"))

    # --- 3. operadoras ---
    # grelha DIGI fresca da página oficial; em falha fica o
    # instantâneo guardado no repositório
    try:
        import urllib.request
        req = urllib.request.Request(
            "https://www.digi.pt/tv/canais",
            headers={"User-Agent": "Mozilla/5.0"})
        pagina = urllib.request.urlopen(req, timeout=30).read() \
            .decode("utf-8", "ignore")
        if pagina.count('alt="') >= 50:
            with open(os.path.join(OPW, "digi-canais.html"), "w",
                      encoding="utf-8") as f:
                f.write(pagina)
            log("grelha DIGI actualizada da página oficial")
        else:
            raise ValueError("página DIGI sem canais legíveis")
    except Exception as e: # noqa: BLE001
        falhas_globais.append(
            {"etapa": "digi-grelha-refresh", "rc": 1,
             "mensagem": f"{type(e).__name__}: {e}"[:300]})
        log(f"grelha DIGI mantida do instantâneo: {e}")
    env["EPG_BASE_POOL"] = os.path.join(BUILD,
                                        "epg-final-prelogos.xml.gz")
    env["EPG_FULL"] = env["EPG_BASE_POOL"]
    env["EPG_OP_DIR"] = OPW
    etapas_ok = {}
    for etapa, op in (("vodafone", "vodafone"), ("nos", "nos"),
                      ("digi-solo", "digi")):
        e = dict(env, ETAPA=etapa)
        etapas_ok[op] = correr(
            f"operadoras-{op}",
            [sys.executable, os.path.join(AUT, "operadoras",
                                          "build_operadoras.py")],
            env=e, cwd=os.path.join(AUT, "operadoras"))
    br_ok = correr("operadoras-br",
                   [sys.executable, os.path.join(
                       AUT, "operadoras", "build_operadoras_br2.py")],
                   env=env, cwd=os.path.join(AUT, "operadoras"))
    for op in ("vivo", "claro", "oi", "sky"):
        etapas_ok[op] = br_ok

    # Operadoras a cores dos outros países: uma etapa por slug,
    # com etapas_ok próprio. Em falha de uma operadora, só o
    # ficheiro dela mantém o publicado anterior; as recusas das
    # fontes ficam registadas com as mensagens exactas em
    # <slug>-fontes.json e em recolhas.json.
    for op in OPERADORAS_PAISES:
        etapas_ok[op] = correr(
            f"operadoras-{op}",
            [sys.executable, os.path.join(
                AUT, "operadoras", "build_operadoras_paises.py"), op],
            env=env, cwd=os.path.join(AUT, "operadoras"))

    resolver = os.path.join(AUT, "logos-resolver", "resolver_logos.py")
    correccoes = os.path.join(AUT, "logos-resolver",
                              "correccoes-visuais.json")
    resolvido_ok = {}
    for op in OPERADORAS:
        sem = os.path.join(OPW, f"epg-{op}-sem-logos.xml.gz")
        res = os.path.join(OPW, f"epg-{op}-resolvido.xml.gz")
        if not etapas_ok.get(op) or not os.path.exists(sem):
            resolvido_ok[op] = False
            continue
        resolvido_ok[op] = correr(
            f"resolver-{op}",
            [sys.executable, resolver, sem, res,
             os.path.join(LOGS, f"resolver-{op}.md"),
             "--correccoes", correccoes, "--modo", "mecanico",
             "--manifest", manifest_work, "--logos-dir", LOGOS,
             "--pacote", op,
             "--relatorio-json",
             os.path.join(LOGS, f"resolver-{op}.json")],
            env=env)

    # --- 4. logótipos das operadoras ---
    # Os logótipos vivem nas pastas públicas logos e a construção
    # lê-os directamente daí. Não há criação nem reconstrução
    # diária de logótipos: canal sem ficheiro guardado sai sem
    # ícone e a falta regista-se em logos_em_falta.
    correr("pacotes-logos",
           [sys.executable, os.path.join(AUT, "operadoras",
                                         "pacotes_logos.py")],
           env=env, cwd=os.path.join(AUT, "operadoras"))
    # ficheiro final Vodafone a partir do resolvido
    vf_res = os.path.join(OPW, "epg-vodafone-resolvido.xml.gz")
    if resolvido_ok.get("vodafone") and os.path.exists(vf_res):
        sys.path.insert(0, os.path.join(AUT, "operadoras"))
        os.environ.update(env)
        import pacotes_logos as _pl # noqa: E402
        _pl.reescreve(vf_res, os.path.join(
            OPW, SAIDA_POR_OPERADORA["vodafone"]), "vodafone")
    # garantir_icones_vodafone.py saiu do caminho diário: perante
    # ficheiro em falta regista-se logos_em_falta, sem criação.
    # Deduplicação só dentro de cada pacote: variantes do mesmo
    # canal partilham o ficheiro canónico por endereço e os
    # duplicados saem; repetidos entre operadoras diferentes
    # ficam, cada operadora guarda o seu ficheiro mesmo repetido.
    # Nos países novos, regionais, línguas e eventos numerados do
    # mesmo canal partilham; canais distintos com o mesmo ficheiro
    # por engano ficam registados e a guarda de duplicados mantém
    # o ficheiro publicado anterior.
    correr("dedup-pacotes",
           [sys.executable, os.path.join(AUT, "operadoras",
                                         "dedup_pacotes.py")],
           env=env, cwd=os.path.join(AUT, "operadoras"))

    # --- 5. logótipos do EPG único ---
    final_candidato = os.path.join(BUILD, "epg.xml.gz")
    final_logos_ok = False
    if pos_ok:
        res_final = os.path.join(BUILD, "epg-final-resolvido.xml.gz")
        if correr("resolver-final",
                  [sys.executable, resolver,
                   os.path.join(BUILD, "epg-final-prelogos.xml.gz"),
                   res_final,
                   os.path.join(LOGS, "resolver-final.md"),
                   "--correccoes", correccoes, "--modo", "mecanico",
                   "--manifest", manifest_work, "--logos-dir", LOGOS,
                   "--relatorio-json",
                   os.path.join(LOGS, "resolver-final.json")],
                  env=env):
            final_logos_ok = correr(
                "final-logos",
                [sys.executable, os.path.join(AUT, "final",
                                              "final_logos.py"),
                 "--epg", res_final, "--out", final_candidato,
                 "--manifest", manifest_work,
                 "--pack", os.path.join(LOGOS, "vodafone"),
                 "--logos-dir", LOGOS,
                 "--op-metodos", os.path.join(OPW,
                                              "correccao-metodos.json"),
                 "--op-epg", vf_res,
                 "--fontes-cache", os.path.join(WORK, "fontes-cache"),
                 "--relatorio", os.path.join(LOGS,
                                             "final-logos.json")],
                env=env)

    # EPG separado só Pluto TV, completo:
    # canais Pluto de todos os países com resumos completos, categorias
    # e créditos, logótipos brancos Vodafone sem marca Pluto TV
    correr("pluto-separado",
           [sys.executable, os.path.join(AUT, "final",
                                         "build_pluto_separado.py"),
            "--src", final_candidato,
            "--out", os.path.join(BUILD, "epg-pluto.xml.gz"),
            "--guides", GUIDES,
            "--stats", os.path.join(LOGS, "pluto-separado.json")],
           env=env)

    # FilmBox+ Festival: programas da DIGI nos três lados: canal português
    # sem cor no Vodafone e no principal, canal Claro
    # FILMBOX.FESTIVAL.br no padrão Claro com logótipo a cores e
    # versão brasileira FilmBox.Festival.br no principal
    correr("filmbox-festival",
           [sys.executable, os.path.join(AUT, "operadoras",
                                         "filmbox_festival.py"),
            os.path.join(OPW, SAIDA_POR_OPERADORA["digi"]),
            os.path.join(OPW, SAIDA_POR_OPERADORA["vodafone"]),
            os.path.join(OPW, SAIDA_POR_OPERADORA["claro"]),
            final_candidato],
           env=dict(env, EPG_FILMBOX_FALTAS=os.path.join(
               LOGS, "filmbox-faltas.json")),
           cwd=os.path.join(AUT, "operadoras"))

    # Operadoras completas: resumos completos sem corte,
    # categorias e créditos a partir
    # do EPG único completo desta execução, por correspondência
    # canal e início, com recurso a início e título, sem resumos
    # inventados. Corre depois de pacotes_logos.py escrever os
    # ficheiros resolvidos das 19 operadoras (e depois do FilmBox+
    # Festival), com a lista completa; escreve
    # epg-<operadora>-completo.xml.gz para as entradas do EPG
    # único e o mesmo conteúdo sobre o ficheiro de saída da
    # operadora (SAIDA_POR_OPERADORA).
    env_enriq = dict(env, EPG_FULL=final_candidato, EPG_OP_DIR=OPW)
    if correr("operadoras-completas",
              [sys.executable, os.path.join(
                  AUT, "operadoras", "enriquecer_operadoras.py")],
              env=env_enriq, cwd=os.path.join(AUT, "operadoras")):
        for _op in OPERADORAS:
            _completo = os.path.join(OPW, f"epg-{_op}-completo.xml.gz")
            if os.path.exists(_completo):
                shutil.copyfile(_completo, os.path.join(
                    OPW, SAIDA_POR_OPERADORA[_op]))

    # Pastas Pluto TV branco e cores e EPG Pluto TV a cores:
    # logos/pluto-branco com os brancos corrigidos,
    # logos/pluto-cores com os oficiais a cores sem marca Pluto
    # TV, semente nos logótipos publicados em logos/pluto-cores
    # e canais novos pela API Pluto. O epg-pluto.xml.gz e o EPG
    # único mantêm os brancos; os a cores ficam só no
    # epg-plutotv-cores.xml.gz. Nomes dos ficheiros Pluto pelo
    # nome do canal e código do país, gerados por
    # final/pluto_nomes.py; o epg-pluto.xml.gz fica reescrito
    # com ícones em logos/pluto-branco e o EPG único recebe os
    # mesmos nomes na etapa de entradas por operadora.
    correr("pluto-pastas",
           [sys.executable, os.path.join(AUT, "final",
                                         "build_pluto_pastas.py"),
            "--pluto-epg", os.path.join(BUILD, "epg-pluto.xml.gz"),
            "--logos-dir", LOGOS,
            "--seed", os.path.join(LOGOS, "pluto-cores"),
            "--out-epg", os.path.join(BUILD,
                                      "epg-plutotv-cores.xml.gz"),
            "--out-pluto-epg", os.path.join(BUILD, "epg-pluto.xml.gz"),
            "--stats", os.path.join(LOGS, "pluto-pastas.json")],
           env=env)

    # Entradas por operadora no EPG único: ficheiro único
    # epg.xml.gz sem epg-cores separado. Entrada predefinida com
    # logótipo branco e identificador base: Vodafone em Portugal
    # e Vivo no Brasil, com prioridade de programação da
    # predefinida e preenchimento pelas outras operadoras.
    # Entradas de operadora com identificador canal.operadora e
    # logótipos a cores próprios; nome de exibição só com o nome
    # do canal, sem nome de operadora. Vodafone e Pluto TV com
    # logótipos brancos intactos; NOS e DIGI com logótipos a
    # cores corrigidos mantidos, ficheiros repetidos incluídos;
    # sem trocas entre operadoras; programação de cada operadora
    # intacta nos ficheiros separados. SIC Replay e SIC Alta
    # Definição: predefinida com a versão Vodafone aprovada e
    # versão a cores na entrada NOS. As entradas dos países
    # novos seguem o mesmo mecanismo genérico, em forma
    # completa: sem cortes de resumos, sem retirar créditos nem
    # categorias. Decisão registada: as entradas base de
    # todos os países são as brancas, com os desenhos
    # white-logos existentes e sem alterações; as entradas
    # de operadora a cores são adicionais, com
    # identificadores próprios, sem dependência de
    # operadora predefinida (ver
    # final/entradas_operadoras.py e o README). Perante
    # falha desta etapa, o EPG único não
    # publica.
    entradas_ok = False
    if final_logos_ok and os.path.exists(final_candidato):
        reserva_branca = os.path.join(BUILD, "epg-branco-reserva.xml.gz")
        shutil.copyfile(final_candidato, reserva_branca)
        entradas_candidato = os.path.join(
            BUILD, "epg-entradas-candidato.xml.gz")
        env_entradas = dict(
            env, EPG_OP_WORK=OPW, EPG_LOGOS_DIR=LOGOS,
            EPG_GUIDES_DIR=GUIDES,
            EPG_FINAL_WORK=BUILD)
        entradas_ok = correr(
            "entradas-operadoras",
            [sys.executable, os.path.join(
                AUT, "final", "entradas_operadoras.py"),
             "--epg", reserva_branca,
             "--out", entradas_candidato,
             "--cores-pack", os.path.join(LOGOS, "cores"),
             "--manifest", os.path.join(
                 AUT, "data", "logos-manifest.json"),
             "--relatorio", os.path.join(
                 LOGS, "entradas-operadoras.json"),
             "--branco-pack", os.path.join(LOGOS, "vodafone"),
             "--pluto-epg", os.path.join(BUILD, "epg-pluto.xml.gz"),
             "--fontes-cache", os.path.join(BUILD, "fontes-cache")],
            env=env_entradas)
        if entradas_ok and os.path.exists(entradas_candidato):
            shutil.copyfile(entradas_candidato, final_candidato)

    # FIFA+ no EPG único: português em Portugal, com os
    # identificadores FIFAPlus.uk e fifa-plus-pt-new e
    # programas da fonte Rakuten Portugal; inglês nos outros
    # países, com o jogo no título e resumo específico do
    # jogo por enxerto Samsung por episódio e hora. Nos
    # programas FIFA+ ficam só os elementos com uso no
    # TiviMate: title, sub-title, desc, category,
    # episode-num, date e rating; o icon do canal fica.
    # Perante falha das fontes dadoras, os FIFA+ ficam como
    # estão e a falha regista-se nas estatísticas da etapa.
    if final_logos_ok and os.path.exists(final_candidato):
        fifa_candidato = os.path.join(
            BUILD, "epg-fifa-candidato.xml.gz")
        if correr("fifa-plus",
                  [sys.executable, os.path.join(
                      AUT, "final", "fifa_plus.py"),
                   "--epg", final_candidato,
                   "--out", fifa_candidato,
                   "--stats", os.path.join(
                       LOGS, "fifa-plus.json")],
                  env=env) and os.path.exists(fifa_candidato):
            shutil.copyfile(fifa_candidato, final_candidato)

    # Alternativas UK, ES e IT no EPG único: canais pobres
    # substituídos por fontes provadas com títulos e resumos
    # reais (ficheiros de operadora, Sky Hawk, Freeview,
    # epgshare01 IT1 e Samsung TV Plus). Nos programas
    # substituídos ficam só os elementos com uso no
    # TiviMate; o icon do canal fica. Perante falha de uma
    # fonte dadora, o canal fica como está e a falha
    # regista-se nas estatísticas da etapa.
    if final_logos_ok and os.path.exists(final_candidato):
        ukesit_candidato = os.path.join(
            BUILD, "epg-uk-es-it-candidato.xml.gz")
        if correr("uk-es-it",
                  [sys.executable, os.path.join(
                      AUT, "final", "uk_es_it.py"),
                   "--epg", final_candidato,
                   "--out", ukesit_candidato,
                   "--stats", os.path.join(
                       LOGS, "uk-es-it.json")],
                  env=env) and os.path.exists(ukesit_candidato):
            shutil.copyfile(ukesit_candidato, final_candidato)

    # TVI Ficção no EPG único: canal TVIFiccao.pt com a grelha
    # das páginas de guia do sítio da TVI convertidas para
    # XMLTV, com televisao.tv como fonte de recurso perante
    # falha da fonte oficial. Nos programas ficam só os
    # elementos com uso no TiviMate: title, sub-title, desc,
    # category, episode-num, date e rating; o icon do canal
    # fica, com o logótipo branco guardado em
    # logos/vodafone/TVIFiccao.pt.png. Perante falha das duas
    # fontes, o canal fica como está e a falha regista-se nas
    # estatísticas da etapa.
    if final_logos_ok and os.path.exists(final_candidato):
        tvificcao_candidato = os.path.join(
            BUILD, "epg-tvi-ficcao-candidato.xml.gz")
        if correr("tvi-ficcao",
                  [sys.executable, os.path.join(
                      AUT, "final", "tvi_ficcao.py"),
                   "--epg", final_candidato,
                   "--out", tvificcao_candidato,
                   "--stats", os.path.join(
                       LOGS, "tvi-ficcao.json")],
                  env=env) and os.path.exists(tvificcao_candidato):
            shutil.copyfile(tvificcao_candidato, final_candidato)

    # RTP Mundo com a fonte M3UPT (decisão de 2026-12-20): o
    # canal mantém o identificador e o nome de exibição
    # actuais, RTP.Internacional.pt e «RTP Mundo», e o
    # logótipo branco guardado em
    # logos/vodafone/RTP.Internacional.pt.png. Mudam só os
    # programas, vindos do canal RTPMundo.pt do guia M3UPT,
    # com a grelha oficial RTP recolhida para 20 e 21 de
    # Dezembro de 2026 a prevalecer nas janelas desses dias.
    # Nos programas ficam só os elementos com uso no
    # TiviMate: title, sub-title, desc, category,
    # episode-num, date e rating, sem imagem de programa.
    # Perante falha da fonte M3UPT, o canal fica como está e
    # a falha regista-se nas estatísticas da etapa.
    if final_logos_ok and os.path.exists(final_candidato):
        rtpmundo_candidato = os.path.join(
            BUILD, "epg-rtp-mundo-candidato.xml.gz")
        if correr("rtp-mundo",
                  [sys.executable, os.path.join(
                      AUT, "final", "rtp_mundo.py"),
                   "--epg", final_candidato,
                   "--out", rtpmundo_candidato,
                   "--stats", os.path.join(
                       LOGS, "rtp-mundo.json")],
                  env=env) and os.path.exists(rtpmundo_candidato):
            shutil.copyfile(rtpmundo_candidato, final_candidato)


    # Rádios portuguesas do M3UPT no EPG único: grelhas reais
    # das fontes oficiais (JSON da RTP, grelha dos sítios do
    # grupo Renascença, páginas de programas Bauer e páginas
    # de programação das estações) e blocos hora a hora
    # «A ouvir a rádio» nas rádios sem grelha real, com
    # cobertura de 7 dias. Rádios com grelha real levam o
    # logótipo oficial colorido guardado em logos/original e
    # registado no manifesto; rádios só com blocos genéricos
    # ficam sem logótipo. Nomes de exibição exactos da lista
    # M3UPT. O estado por rádio, com a fonte usada ou a
    # ausência de grelha, fica em automation/radios-estado.json.
    # Perante falha da etapa, o EPG único fica como está e a
    # falha regista-se nas estatísticas.
    if final_logos_ok and os.path.exists(final_candidato):
        radios_candidato = os.path.join(
            BUILD, "epg-radios-candidato.xml.gz")
        if correr("radios-pt",
                  [sys.executable, os.path.join(
                      AUT, "final", "radios_pt.py"),
                   "--epg", final_candidato,
                   "--out", radios_candidato,
                   "--stats", os.path.join(
                       LOGS, "radios-pt.json"),
                   "--estado", os.path.join(
                       AUT, "radios-estado.json"),
                   "--manifest", manifest_work,
                   "--logos-dir", LOGOS],
                  env=env) and os.path.exists(radios_candidato):
            shutil.copyfile(radios_candidato, final_candidato)

    # Entradas a cores (Cor PT) dos canais tirados do M3UPT e
    # SIC Replay e SIC Alta Definição pela fonte original:
    # versão actual intacta e gémea a cores lado a lado.
    # Perante falha de uma etapa, o candidato fica como está
    # nessa etapa e a falha regista-se nas estatísticas.
    if final_logos_ok and os.path.exists(final_candidato):
        cor_candidato = os.path.join(
            BUILD, "epg-m3upt-cor-pt-candidato.xml.gz")
        if correr("m3upt-cor-pt",
                  [sys.executable, os.path.join(
                      AUT, "final", "m3upt_cor_pt.py"),
                   "--epg", final_candidato,
                   "--out", cor_candidato,
                   "--stats", os.path.join(
                       LOGS, "m3upt-cor-pt.json"),
                   "--lista-confirmada", os.path.join(
                       AUT, "m3upt", "lista-confirmada.json"),
                   "--logos-dir", LOGOS],
                  env=env) and os.path.exists(cor_candidato):
            shutil.copyfile(cor_candidato, final_candidato)
    if final_logos_ok and os.path.exists(final_candidato):
        sic_candidato = os.path.join(
            BUILD, "epg-sic-opto-candidato.xml.gz")
        if correr("sic-opto",
                  [sys.executable, os.path.join(
                      AUT, "final", "sic_opto.py"),
                   "--epg", final_candidato,
                   "--out", sic_candidato,
                   "--stats", os.path.join(LOGS, "sic-opto.json"),
                   "--logos-dir", LOGOS],
                  env=env) and os.path.exists(sic_candidato):
            shutil.copyfile(sic_candidato, final_candidato)
    # Tradução guardada só de resumos e subtítulos dos canais
    # .pt em língua estrangeira; títulos ficam como estão.
    if final_logos_ok and os.path.exists(final_candidato):
        traducao_candidato = os.path.join(
            BUILD, "epg-traducao-pt-candidato.xml.gz")
        if correr("traducao-pt",
                  [sys.executable, os.path.join(
                      AUT, "final", "traducao_pt.py"),
                   "--epg", final_candidato,
                   "--out", traducao_candidato,
                   "--stats", os.path.join(
                       LOGS, "traducao-pt.json"),
                   "--cache", os.path.join(
                       AUT, "final", "traducoes-pt.json"),
                   "--canais", os.path.join(
                       AUT, "final", "canais-traducao-pt.json")],
                  env=env) and os.path.exists(traducao_candidato):
            shutil.copyfile(traducao_candidato, final_candidato)

    # Sem sobreposições no EPG único, depois de Cor PT, SIC e
    # tradução: leitura XML em fluxo, qualquer ordem de atributos,
    # mesmas datas do verificador. Descarta só programas
    # sobrepostos, mantém o primeiro por início e fim e não retira
    # canal nenhum. Estatísticas por canal ficam para last-run.
    sobreposicoes_stats = []
    if final_logos_ok and os.path.exists(final_candidato):
        try:
            sobreposicoes_stats.append(_limpar_sobreposicoes_epg(
                final_candidato, "depois-traducao"))
        except Exception as _e_sobre:  # noqa: BLE001
            falhas_globais.append(
                {"etapa": "sobreposicoes-depois-traducao", "rc": 1,
                 "mensagem": f"{type(_e_sobre).__name__}: "
                             f"{_e_sobre}"[:300]})
            print(f"::error::Limpeza de sobreposições depois da "
                  f"tradução falhou: {_e_sobre}", flush=True)

    _paridade_estado = [False]

    def _reparar_paridade():
        # Paridade de resumos reparada antes da verificação: programa
        # de entrada de operadora sem resumo com resumo no mesmo
        # programa da entrada base ou do ficheiro completo da
        # operadora recebe esse resumo, com o mesmo emparelhamento
        # da guarda de paridade (início e título normalizado, ou
        # início e fim). Nenhum resumo é inventado: só entra resumo
        # que já existe numa das vias do mesmo programa.
        if final_logos_ok and os.path.exists(final_candidato):
            try:
                sys.path.insert(0, AUT)
                from verify_epg import (_entrada_operadora as _ent_op,
                                        _chave as _chave_par,
                                        parse_dt as _parse_par)
                import gzip as _gz_par
                import xml.etree.ElementTree as _ET_par

                def _desc_de(_el):
                    for _d in _el.findall("desc"):
                        if (_d.text or "").strip():
                            return (_d.text, dict(_d.attrib))
                    return None

                # Passagem leve em três leituras: primeiro as
                # chaves necessárias (programas de entradas de
                # operadora sem resumo), depois o índice só com os
                # resumos dessas chaves e por fim a escrita. O
                # índice completo de resumos ocupava memória a mais
                # e derrubava o corredor nas passagens seguintes.
                _canais_par = {}
                _entradas_par = {}
                _nec_base_t = set()
                _nec_base_f = set()
                _nec_comp = {}
                with _gz_par.open(final_candidato, "rb") as _f:
                    for _ev, _el in _ET_par.iterparse(
                            _f, events=("end",)):
                        if _el.tag == "channel":
                            if _el.get("id"):
                                _canais_par[_el.get("id")] = \
                                    _el.findtext(
                                        "display-name") or ""
                            _el.clear()
                        elif _el.tag == "programme":
                            _cid_n = _el.get("channel")
                            if _cid_n not in _entradas_par:
                                _r_n = _ent_op(_cid_n, _canais_par)
                                _entradas_par[_cid_n] = _r_n
                            _r_n = _entradas_par[_cid_n]
                            if _r_n and not _desc_de(_el):
                                _st = _parse_par(_el.get("start"))
                                if _st is not None:
                                    _sp = _parse_par(_el.get("stop"))
                                    _kt = (_st.isoformat(),
                                           _chave_par(
                                               _el.findtext(
                                                   "title") or ""))
                                    _kf = (_st.isoformat(),
                                           _sp.isoformat()
                                           if _sp else "")
                                    _base_n, _slug_n = _r_n
                                    _nec_base_t.add((_base_n, _kt))
                                    _nec_base_f.add((_base_n, _kf))
                                    for _ch_n in {
                                            _chave_par(_base_n),
                                            _chave_par(
                                                _canais_par.get(
                                                    _base_n, ""))}:
                                        if _ch_n:
                                            _nec_comp.setdefault(
                                                _slug_n, set()).add(
                                                    (_ch_n, _kt))
                                            _nec_comp[_slug_n].add(
                                                (_ch_n, _kf))
                            _el.clear()
                _entradas_par = {k: v for k, v in
                                 _entradas_par.items() if v}

                def _indice_filtrado(_path, _aceita):
                    _canais_i = {}
                    _idx_t = {}
                    _idx_f = {}
                    with _gz_par.open(_path, "rb") as _f:
                        for _ev, _el in _ET_par.iterparse(
                                _f, events=("end",)):
                            if _el.tag == "channel":
                                if _el.get("id"):
                                    _canais_i[_el.get("id")] = \
                                        _el.findtext(
                                            "display-name") or ""
                                _el.clear()
                            elif _el.tag == "programme":
                                _desc = _desc_de(_el)
                                _st = _parse_par(_el.get("start"))
                                if _desc and _st is not None:
                                    _sp = _parse_par(_el.get("stop"))
                                    _kt = (_st.isoformat(),
                                           _chave_par(
                                               _el.findtext(
                                                   "title") or ""))
                                    _kf = (_st.isoformat(),
                                           _sp.isoformat()
                                           if _sp else "")
                                    _cid_i = _el.get("channel")
                                    if _aceita(_cid_i, _canais_i,
                                               _kt, _kf):
                                        _idx_t.setdefault(
                                            _cid_i, {})[_kt] = _desc
                                        _idx_f.setdefault(
                                            _cid_i, {})[_kf] = _desc
                                _el.clear()
                    return _canais_i, _idx_t, _idx_f

                _reparados = 0
                if _entradas_par and (_nec_base_t or _nec_base_f):
                    _canais_b, _base_t, _base_f = _indice_filtrado(
                        final_candidato,
                        lambda _c, _m, _kt, _kf:
                            (_c, _kt) in _nec_base_t or
                            (_c, _kf) in _nec_base_f)
                    _comp_par = {}
                    for _slug_par in sorted(
                            {s for _b, s in _entradas_par.values()}):
                        _path_c = os.path.join(
                            OPW, f"epg-{_slug_par}-completo.xml.gz")
                        _nec_s = _nec_comp.get(_slug_par, set())
                        if not os.path.exists(_path_c) or not _nec_s:
                            _comp_par[_slug_par] = {}
                            continue
                        _cc, _ct, _cf = _indice_filtrado(
                            _path_c,
                            lambda _c, _m, _kt, _kf, _n=_nec_s:
                                any((_ch, _kt) in _n or
                                    (_ch, _kf) in _n
                                    for _ch in
                                    {_chave_par(_c),
                                     _chave_par(_m.get(_c, ""))}
                                    if _ch))
                        _por_chave = {}
                        for _ccid, _cnome in _cc.items():
                            for _chave_c in {_chave_par(_ccid),
                                             _chave_par(_cnome)}:
                                if not _chave_c:
                                    continue
                                _a, _b = _por_chave.get(
                                    _chave_c, ({}, {}))
                                _a.update(_ct.get(_ccid, {}))
                                _b.update(_cf.get(_ccid, {}))
                                _por_chave[_chave_c] = (_a, _b)
                        _comp_par[_slug_par] = _por_chave

                    def _resumo_fonte(_cid_p, _el_p):
                        _base_p, _slug_p = _entradas_par[_cid_p]
                        _st = _parse_par(_el_p.get("start"))
                        if _st is None:
                            return None
                        _sp = _parse_par(_el_p.get("stop"))
                        _tit = _chave_par(
                            _el_p.findtext("title") or "")
                        _kt = (_st.isoformat(), _tit)
                        _kf = (_st.isoformat(),
                               _sp.isoformat() if _sp else "")
                        _d = _base_t.get(_base_p, {}).get(_kt) or \
                            _base_f.get(_base_p, {}).get(_kf)
                        if _d:
                            return _d
                        for _chave_c in {_chave_par(_base_p),
                                         _chave_par(
                                             _canais_par.get(
                                                 _base_p, ""))}:
                            _a, _b = _comp_par.get(_slug_p, {}).get(
                                _chave_c, ({}, {}))
                            _d = _a.get(_kt) or _b.get(_kf)
                            if _d:
                                return _d
                        return None

                    _tmp_par = final_candidato + ".paridade"
                    with _gz_par.open(final_candidato, "rb") as _fin, \
                            _gz_par.open(_tmp_par, "wb") as _fout:
                        _fout.write(
                            b"<?xml version='1.0' encoding='utf-8'?>\n")
                        _aberto_par = False
                        for _ev, _el in _ET_par.iterparse(
                                _fin, events=("start", "end")):
                            if _ev == "start" and _el.tag == "tv" \
                                    and not _aberto_par:
                                _attrs = "".join(
                                    f' {k}="'
                                    f'{_ET_par._escape_attrib(v)}"'
                                    for k, v in _el.attrib.items())
                                _fout.write(
                                    f"<tv{_attrs}>\n".encode("utf-8"))
                                _aberto_par = True
                            elif _ev == "end" and _el.tag == "channel":
                                _fout.write(_ET_par.tostring(
                                    _el, encoding="utf-8") + b"\n")
                                _el.clear()
                            elif _ev == "end" and \
                                    _el.tag == "programme":
                                _cid_p = _el.get("channel")
                                if _cid_p in _entradas_par and \
                                        not _desc_de(_el):
                                    _d = _resumo_fonte(_cid_p, _el)
                                    if _d:
                                        _novo_desc = _ET_par.Element(
                                            "desc", _d[1])
                                        _novo_desc.text = _d[0]
                                        _pos_d = 0
                                        for _i_d, _filho in enumerate(
                                                _el):
                                            if _filho.tag in (
                                                    "title",
                                                    "sub-title"):
                                                _pos_d = _i_d + 1
                                        _el.insert(_pos_d, _novo_desc)
                                        _reparados += 1
                                _fout.write(_ET_par.tostring(
                                    _el, encoding="utf-8") + b"\n")
                                _el.clear()
                        _fout.write(b"</tv>\n")
                    os.replace(_tmp_par, final_candidato)
                log(f"resumos de paridade reparados no EPG único: "
                    f"{_reparados}")
                import gc as _gc_par
                try:
                    del _base_t, _base_f, _comp_par
                except NameError:
                    pass
                del _nec_base_t, _nec_base_f, _nec_comp
                del _canais_par, _entradas_par
                _gc_par.collect()
            except Exception as _e_par:  # noqa: BLE001
                falhas_globais.append(
                    {"etapa": "paridade-reparacao", "rc": 1,
                     "mensagem": f"{type(_e_par).__name__}: "
                                 f"{_e_par}"[:300]})
                print(f"::error::Reparação de paridade falhou: "
                      f"{_e_par}", flush=True)

        _paridade_estado[0] = True

    # Preparação dos candidatos de operadora antes da
    # verificação: ids de canal repetidos fora (fica a primeira
    # declaração), programas sobrepostos por canal fora (fica o
    # primeiro por início e fim) e icon de programa fora nos
    # ficheiros US e CA, elemento sem uso no TiviMate. A mesma
    # regra de sobreposições do EPG único, sem tocar em títulos,
    # resumos, categorias nem créditos dos programas mantidos.
    def _preparar_operadora(_path_op, _sem_icon_programa):
        import gzip as _gz_op
        import xml.etree.ElementTree as _ET_op
        from datetime import datetime as _dt_op

        def _inst_op(_txt):
            _txt = (_txt or "").strip()
            for _fmt in ("%Y%m%d%H%M%S %z", "%Y%m%d%H%M%S"):
                try:
                    return _dt_op.strptime(
                        _txt, _fmt).timestamp()
                except Exception:
                    continue
            return None

        _intervalos_op = {}
        _idx_op = 0
        with _gz_op.open(_path_op, "rb") as _f:
            for _ev, _el in _ET_op.iterparse(_f, events=("end",)):
                if _el.tag == "programme":
                    _si = _inst_op(_el.get("start"))
                    _ei = _inst_op(_el.get("stop"))
                    _intervalos_op.setdefault(
                        _el.get("channel"), []).append(
                            (_si if _si is not None else 0.0,
                             _ei if _ei is not None else 0.0,
                             _idx_op))
                    _idx_op += 1
                    _el.clear()
                elif _el.tag == "channel":
                    _el.clear()
        _manter_op = set()
        for _ivs_op in _intervalos_op.values():
            _ivs_op.sort()
            _fim_op = None
            for _s_op, _e_op, _i_op in _ivs_op:
                if _fim_op is not None and _s_op < _fim_op:
                    continue
                _manter_op.add(_i_op)
                _fim_op = _e_op if _fim_op is None or \
                    _e_op > _fim_op else _fim_op
        _tmp_op = _path_op + ".preparado"
        _vistos_op = set()
        _idx_op = 0
        with _gz_op.open(_path_op, "rb") as _fin, \
                _gz_op.open(_tmp_op, "wb") as _fout:
            _fout.write(b"<?xml version='1.0' encoding='utf-8'?>\n")
            _aberto_op = False
            for _ev, _el in _ET_op.iterparse(
                    _fin, events=("start", "end")):
                if _ev == "start" and _el.tag == "tv" \
                        and not _aberto_op:
                    _attrs = "".join(
                        f' {k}="{_ET_op._escape_attrib(v)}"'
                        for k, v in _el.attrib.items())
                    _fout.write(f"<tv{_attrs}>\n".encode("utf-8"))
                    _aberto_op = True
                elif _ev == "end" and _el.tag == "channel":
                    _cid_op = _el.get("id")
                    if _cid_op not in _vistos_op:
                        _vistos_op.add(_cid_op)
                        _fout.write(_ET_op.tostring(
                            _el, encoding="utf-8") + b"\n")
                    _el.clear()
                elif _ev == "end" and _el.tag == "programme":
                    if _idx_op in _manter_op:
                        if _sem_icon_programa:
                            for _ic_op in _el.findall("icon"):
                                _el.remove(_ic_op)
                        _fout.write(_ET_op.tostring(
                            _el, encoding="utf-8") + b"\n")
                    _idx_op += 1
                    _el.clear()
            _fout.write(b"</tv>\n")
        os.replace(_tmp_op, _path_op)

    for _op_prep in OPERADORAS:
        _cand_prep = os.path.join(
            OPW, SAIDA_POR_OPERADORA[_op_prep])
        if os.path.exists(_cand_prep):
            try:
                _preparar_operadora(
                    _cand_prep,
                    _op_prep in ("bell", "rogers", "directv",
                                 "xfinity"))
            except Exception as _e_prep:  # noqa: BLE001
                falhas_globais.append(
                    {"etapa": "preparacao-operadora", "rc": 1,
                     "mensagem": f"{_op_prep}: "
                                 f"{type(_e_prep).__name__}: "
                                 f"{_e_prep}"[:300]})

    # --- 6. verificação e publicação por ficheiro ---
    resultados = {}
    # EPG único completo em todos os países: categorias,
    # créditos e resumos completos sem forma leve, também nas
    # entradas das operadoras dos países novos. Limite de
    # 100 MB por ficheiro do GitHub pela via git. Só perante
    # excesso da guarda de 95 MB, aligeiramento por esta ordem:
    # italianos, franceses, espanhóis, norte-americanos,
    # canadianos, britânicos e brasileiros, só até caber abaixo
    # de 100 MB, com paragem assim que o ficheiro ficar na guarda
    # de 95 MB. Portugal fica sempre completo. Aligeirar um país: remover categorias e créditos
    # nos programas desse país, com resumos integrais da fonte,
    # sem corte de resumos.
    # Se depois de italianos, franceses e espanhóis o ficheiro
    # continuar acima do limite, o aligeiramento continua pelos
    # restantes países por ordem decrescente de programas, com
    # portugueses e brasileiros sempre completos, até caber
    # abaixo de 100 MB. Só perante excesso de 100 MB depois do
    # aligeiramento de todos os países da ordem, corte de
    # recurso dos resumos a 120 caracteres por fronteira de
    # palavra, com reticências, sem corte a meio de palavra,
    # pela mesma ordem alargada. Se ainda passar de 100 MB, o
    # EPG único não publica. A
    # forma completa substitui qualquer forma leve anterior:
    # sem cortes de resumos, sem retirar créditos nem
    # categorias em nenhum país, salvo o aligeiramento por
    # excesso de tamanho na ordem acima.
    LIMITE = 95 * 1024 * 1024
    if os.path.exists(final_candidato) and \
            os.path.getsize(final_candidato) > LIMITE:
        import gzip as _gz
        import re as _re

        # Canais Pluto fora do aligeiramento: sem corte de
        # resumos e sem remoção de categorias e créditos nos
        # programas dos canais do EPG Pluto separado.
        _pluto_ids = set()
        _pluto_cand = os.path.join(BUILD, "epg-pluto.xml.gz")
        if os.path.exists(_pluto_cand):
            with _gz.open(_pluto_cand, "rt", encoding="utf-8",
                          errors="ignore") as _fi:
                for _linha in _fi:
                    _m = _re.search(r'<channel id="([^"]+)"', _linha)
                    if _m:
                        _pluto_ids.add(_m.group(1))
                    if "<programme" in _linha:
                        break

        def _cortar_desc_palavra(m):
            # Corte de recurso por fronteira de palavra: nunca
            # corta a meio de palavra; termina com reticências.
            _texto = m.group(2)
            if len(_texto) <= 120:
                return m.group(0)
            _corte = _texto[:120].rsplit(" ", 1)[0].rstrip()
            if not _corte:
                _corte = _texto[:120]
            return m.group(1) + _corte + "…" + m.group(3)

        def _cortar_desc_palavra_60(m):
            _texto = m.group(2)
            if len(_texto) <= 60:
                return m.group(0)
            _corte = _texto[:60].rsplit(" ", 1)[0].rstrip()
            if not _corte:
                _corte = _texto[:60]
            return m.group(1) + _corte + "…" + m.group(3)


        def _cortar_desc_palavra_40(m):
            _texto = m.group(2)
            if len(_texto) <= 40:
                return m.group(0)
            _corte = _texto[:40].rsplit(" ", 1)[0].rstrip()
            if not _corte:
                _corte = _texto[:40]
            return m.group(1) + _corte + "…" + m.group(3)

        def _aligeirar(sufixos, cortar_desc=False, profundo=False,
                       sem_uso=False, cortar_desc_60=False,
                       cortar_desc_40=False):
            _tmp = final_candidato + ".compacto"
            _prog = _re.compile(
                r'(<programme[^>]*channel="[^"]*\.(?:'
                + "|".join(sufixos) + r')"[^>]*>)(.*?)(</programme>)',
                _re.S)
            _desc = _re.compile(r"(<desc[^>]*>)([^<]*)(</desc>)")
            with _gz.open(final_candidato, "rt", encoding="utf-8",
                          errors="ignore") as _fi:
                _txt = _fi.read()

            def _rep(m):
                _cid_m = _re.search(r'channel="([^"]+)"', m.group(1))
                if _cid_m and _cid_m.group(1) in _pluto_ids:
                    return m.group(0)
                _corpo = _re.sub(r"<category[^>]*>[^<]*</category>",
                                 "", m.group(2))
                _corpo = _re.sub(r"<credits>.*?</credits>", "",
                                 _corpo, flags=_re.S)
                if profundo:
                    # passagem funda de recurso: sem ícones de
                    # programa e sem espaços de formatação
                    # entre elementos, com sub-título e número
                    # de episódio mantidos
                    _corpo = _re.sub(r"<icon[^>]*/>", "", _corpo)
                    _corpo = _re.sub(r"<icon[^>]*>.*?</icon>", "",
                                     _corpo, flags=_re.S)
                    _corpo = _re.sub(r">\s+<", "><", _corpo)
                if sem_uso:
                    # elementos de programa sem uso no
                    # TiviMate fora: icon de programa, date,
                    # rating, star-rating e restantes fora
                    # de title, sub-title, desc, category e
                    # episode-num
                    _corpo = _re.sub(
                        r"<icon[^>]*/>", "", _corpo)
                    _corpo = _re.sub(
                        r"<icon[^>]*>.*?</icon>", "",
                        _corpo, flags=_re.S)
                    for _tag in ("date", "rating", "star-rating",
                                 "country", "language", "length",
                                 "previously-shown", "premiere",
                                 "new", "last-chance", "video",
                                 "audio", "review"):
                        _corpo = _re.sub(
                            r"<" + _tag + r"[^>]*>[^<]*</"
                            + _tag + r">", "", _corpo)
                        _corpo = _re.sub(
                            r"<" + _tag + r"[^>]*/>", "",
                            _corpo)
                if cortar_desc:
                    _corpo = _desc.sub(_cortar_desc_palavra, _corpo)
                if cortar_desc_60:
                    _corpo = _desc.sub(_cortar_desc_palavra_60,
                                       _corpo)
                if cortar_desc_40:
                    _corpo = _desc.sub(_cortar_desc_palavra_40,
                                       _corpo)
                return m.group(1) + _corpo + m.group(3)

            _txt = _prog.sub(_rep, _txt)
            with _gz.open(_tmp, "wt", encoding="utf-8",
                          compresslevel=9) as _fo:
                _fo.write(_txt)
            os.replace(_tmp, final_candidato)

        # Passagem global de elementos sem uso no TiviMate e
        # de espaços de formatação, antes do aligeiramento por
        # países: icon de programa e restantes elementos fora
        # de title, sub-title, desc, category, episode-num,
        # date, rating e credits saem em todos os canais, sem
        # tocar em resumos, categorias nem créditos.
        def _sem_uso_global():
            _tmp = final_candidato + ".compacto"
            with _gz.open(final_candidato, "rt", encoding="utf-8",
                          errors="ignore") as _fi:
                _txt = _fi.read()
            _antes = len(_txt)
            _prog_todos = _re.compile(
                r"(<programme[^>]*>)(.*?)(</programme>)", _re.S)

            def _rep_todos(m):
                _corpo = _re.sub(r"<icon[^>]*/>", "", m.group(2))
                _corpo = _re.sub(r"<icon[^>]*>.*?</icon>", "",
                                 _corpo, flags=_re.S)
                for _tag in ("star-rating", "country", "language",
                             "orig-language", "length",
                             "previously-shown", "premiere", "new",
                             "last-chance", "video", "audio",
                             "review", "subtitles"):
                    _corpo = _re.sub(
                        r"<" + _tag + r"[^>]*>[^<]*</" + _tag + r">",
                        "", _corpo)
                    _corpo = _re.sub(r"<" + _tag + r"[^>]*/>", "",
                                     _corpo)
                _corpo = _re.sub(r">\s+<", "><", _corpo)
                return m.group(1) + _corpo + m.group(3)

            _txt = _prog_todos.sub(_rep_todos, _txt)

            # Fusão de programas consecutivos com canal,
            # título, sub-título, resumo, categorias,
            # episódio, data, classificação e créditos
            # iguais: o primeiro fica com o fim do último.
            # Sem perda de conteúdo, com menos elementos
            # de programa. Excepção: os blocos de uma hora
            # «🎵🎶 A melhor música de Portugal 🎶🎵» do
            # Assim é Portugal ficam hora a hora, sem fusão,
            # por esse título exacto.
            _blocos = list(_prog_todos.finditer(_txt))
            if _blocos:
                _saida = []
                _pos = 0
                _ant = None

                def _chave_bloco(m):
                    _cid = _re.search(r'channel="([^"]+)"',
                                      m.group(1))
                    _tit = _re.search(
                        r"<title[^>]*>([^<]*)</title>", m.group(2))
                    _sub = _re.search(
                        r"<sub-title[^>]*>([^<]*)</sub-title>",
                        m.group(2))
                    _desc = _re.search(
                        r"<desc[^>]*>([^<]*)</desc>", m.group(2))
                    _cats = tuple(_re.findall(
                        r"<category[^>]*>([^<]*)</category>",
                        m.group(2)))
                    _eps = tuple(_re.findall(
                        r"<episode-num[^>]*>([^<]*)</episode-num>",
                        m.group(2)))
                    _datas = tuple(_re.findall(
                        r"<date>([^<]*)</date>", m.group(2)))
                    _ratings = tuple(_re.findall(
                        r"<rating[^>]*>\s*<value>([^<]*)</value>",
                        m.group(2)))
                    _cred = _re.search(
                        r"<credits>.*?</credits>", m.group(2),
                        _re.S)
                    return (
                        _cid.group(1) if _cid else "",
                        _tit.group(1) if _tit else "",
                        _sub.group(1) if _sub else "",
                        _desc.group(1) if _desc else "",
                        _cats, _eps, _datas, _ratings,
                        _cred.group(0) if _cred else "")

                _fundidos = 0
                for _m in _blocos:
                    _ini = _re.search(r'start="([^"]+)"',
                                      _m.group(1))
                    if _ant is not None:
                        _ant_fim = _re.search(
                            r'stop="([^"]+)"', _ant[1])
                        if (_chave_bloco(_m) == _ant[0]
                                and _ant[0][1] != (
                                    "🎵🎶 A melhor música "
                                    "de Portugal 🎶🎵")
                                and _ant_fim is not None
                                and _ini is not None
                                and _ant_fim.group(1)
                                == _ini.group(1)):
                            _novo_fim = _re.search(
                                r'stop="([^"]+)"', _m.group(1))
                            _ant[1] = _re.sub(
                                r'stop="[^"]+"',
                                'stop="' + _novo_fim.group(1) + '"',
                                _ant[1], count=1)
                            _fundidos += 1
                            # o bloco fundido sai do texto: sem
                            # avançar _pos, o programa original
                            # voltava a sair entre blocos e
                            # sobrepunha o programa fundido
                            _pos = _m.end()
                            continue
                    _saida.append(_txt[_pos:_m.start()])
                    _ant = [_chave_bloco(_m), _m.group(1),
                            _m.group(2)]
                    _saida.append(_ant)
                    _pos = _m.end()
                _saida.append(_txt[_pos:])
                _partes = []
                for _p in _saida:
                    if isinstance(_p, list):
                        _partes.append(_p[1] + _p[2]
                                       + "</programme>")
                    else:
                        _partes.append(_p)
                _txt = "".join(_partes)
                del _partes, _saida, _blocos
                import gc as _gc_fus
                _gc_fus.collect()
                print(f"::warning::programas consecutivos "
                      f"fundidos: {_fundidos}", flush=True)
            with _gz.open(_tmp, "wt", encoding="utf-8",
                          compresslevel=9) as _fo:
                _fo.write(_txt)
            os.replace(_tmp, final_candidato)
            return _antes - len(_txt)

        _poupanca_global = _sem_uso_global()
        _reparar_paridade()
        falhas_globais.append(
            {"etapa": "tamanho-epg-unico", "rc": 0,
             "mensagem": f"elementos sem uso no TiviMate e "
                         f"espaços de formatação fora em todos "
                         f"os canais: {_poupanca_global} "
                         f"caracteres de XML removidos"})
        print(f"::warning::elementos sem uso fora em todos "
              f"os canais: {_poupanca_global} caracteres",
              flush=True)

        _ordem = [("italianos", ["it"]),
                  ("franceses", ["fr"]),
                  ("espanhóis", ["es"]),
                  ("norte-americanos", ["us", "us2", "us_locals1"]),
                  ("canadianos", ["ca", "ca2"]),
                  ("britânicos", ["uk"]),
                  ("brasileiros", ["br"])]
        # restantes países por ordem decrescente de programas,
        # com portugueses sempre completos
        with _gz.open(final_candidato, "rt", encoding="utf-8",
                      errors="ignore") as _fi:
            _txt0 = _fi.read()
        from collections import Counter as _Counter
        _cont = _Counter(_re.findall(
            r'<programme[^>]*channel="[^"]*\.([a-z0-9_]+)"',
            _txt0))
        del _txt0
        _cobertos = {"pt", "it", "fr", "es", "us", "us2",
                     "us_locals1", "ca", "ca2", "uk", "br"}
        for _suf0, _n0 in _cont.most_common():
            if _suf0 not in _cobertos:
                _ordem.append((f"canais .{_suf0}", [_suf0]))

        def _lotes(ordem, n=4):
            # aligeiramento em lotes de grupos consecutivos da
            # ordem fixada: uma leitura e uma recompressão por
            # lote, com medição do tamanho real entre lotes e
            # paragem nos 99 MB
            for i in range(0, len(ordem), n):
                lote = ordem[i:i + n]
                yield (", ".join(p for p, _ in lote),
                       [s for _, ss in lote for s in ss])
        for _pais, _suf in _lotes(_ordem):
            # paragem nos 99 MB: margem de segurança face ao
            # limite de 100 MB, sem aligeirar além do necessário
            if os.path.getsize(final_candidato) <= 99_000_000:
                break
            _aligeirar(_suf)
            falhas_globais.append(
                {"etapa": "tamanho-epg-unico", "rc": 0,
                 "mensagem": f"EPG único acima de 95 MB: canais "
                             f"{_pais} aligeirados pela ordem "
                             f"fixada"})
            print(f"::warning::EPG único acima de 95 MB; canais "
                  f"{_pais} aligeirados", flush=True)
        if os.path.getsize(final_candidato) > 99_000_000:
            # Passagem funda de recurso antes de qualquer corte
            # de resumos: sem sub-título nem número de episódio
            # e sem espaços de formatação, pela mesma ordem,
            # com portugueses sempre completos.
            for _pais, _suf in _lotes(_ordem):
                if os.path.getsize(final_candidato) <= \
                        99_000_000:
                    break
                _aligeirar(_suf, profundo=True)
                falhas_globais.append(
                    {"etapa": "tamanho-epg-unico", "rc": 0,
                     "mensagem": f"EPG único acima de 100 MB: "
                                 f"canais {_pais} aligeirados "
                                 f"em passagem funda"})
                print(f"::warning::EPG único acima de 100 MB; "
                      f"canais {_pais} aligeirados em passagem "
                      f"funda", flush=True)
        if os.path.getsize(final_candidato) > 99_000_000:
            # Corte de recurso: resumos a 120 caracteres por
            # fronteira de palavra, só perante excesso real do
            # limite de 100 MB depois do aligeiramento de todos
            # os países da ordem, pela mesma ordem alargada,
            # com portugueses sempre completos.
            for _pais, _suf in _lotes(_ordem):
                if os.path.getsize(final_candidato) <= \
                        99_000_000:
                    break
                _aligeirar(_suf, cortar_desc=True)
                falhas_globais.append(
                    {"etapa": "tamanho-epg-unico", "rc": 0,
                     "mensagem": f"EPG único acima de 100 MB: "
                                 f"resumos {_pais} cortados a "
                                 f"120 caracteres por palavra"})
                print(f"::warning::EPG único acima de 100 MB; "
                      f"resumos {_pais} cortados por palavra",
                      flush=True)
        if os.path.getsize(final_candidato) > 99_000_000:
            # Passagem de elementos sem uso no TiviMate nos
            # programas dos países aligeirados, pela mesma
            # ordem, com portugueses sempre completos e
            # canais Pluto fora.
            for _pais, _suf in _lotes(_ordem):
                if os.path.getsize(final_candidato) <= \
                        99_000_000:
                    break
                _aligeirar(_suf, sem_uso=True)
                falhas_globais.append(
                    {"etapa": "tamanho-epg-unico", "rc": 0,
                     "mensagem": f"EPG único acima de 100 MB: "
                                 f"elementos sem uso fora "
                                 f"nos canais {_pais}"})
                print(f"::warning::EPG único acima de 100 MB; "
                      f"elementos sem uso fora nos canais "
                      f"{_pais}", flush=True)
        if os.path.getsize(final_candidato) > 99_000_000:
            # Último corte de recurso: resumos a 60
            # caracteres por fronteira de palavra, pela
            # mesma ordem, com portugueses sempre
            # completos.
            for _pais, _suf in _lotes(_ordem):
                if os.path.getsize(final_candidato) <= \
                        99_000_000:
                    break
                _aligeirar(_suf, cortar_desc_60=True)
                falhas_globais.append(
                    {"etapa": "tamanho-epg-unico", "rc": 0,
                     "mensagem": f"EPG único acima de 100 MB: "
                                 f"resumos {_pais} cortados a "
                                 f"60 caracteres por palavra"})
                print(f"::warning::EPG único acima de 100 MB; "
                      f"resumos {_pais} cortados a 60 "
                      f"caracteres por palavra", flush=True)

        if os.path.getsize(final_candidato) > 99_000_000:
            # Último corte de recurso: resumos a 40
            # caracteres por fronteira de palavra, pela
            # mesma ordem, com portugueses sempre
            # completos e canais Pluto fora.
            for _pais, _suf in _lotes(_ordem):
                if os.path.getsize(final_candidato) <= \
                        99_000_000:
                    break
                _aligeirar(_suf, cortar_desc_40=True)
                falhas_globais.append(
                    {"etapa": "tamanho-epg-unico", "rc": 0,
                     "mensagem": f"EPG único acima de 100 MB: "
                                 f"resumos {_pais} cortados a "
                                 f"40 caracteres por palavra"})
                print(f"::warning::EPG único acima de 100 MB; "
                      f"resumos {_pais} cortados a 40 "
                      f"caracteres por palavra",
                      flush=True)
        if os.path.getsize(final_candidato) > 99_000_000:
            falhas_globais.append(
                {"etapa": "tamanho-epg-unico", "rc": 1,
                 "mensagem": "EPG único acima de 100 MB mesmo "
                             "depois do aligeiramento e do corte "
                             "de recurso por países: "
                             "não publica"})
            print(f"::error::EPG único acima de 100 MB "
                  f"({os.path.getsize(final_candidato)} bytes); "
                  f"não publica", flush=True)
            final_logos_ok = False

    if not _paridade_estado[0]:
        _reparar_paridade()

    # Garantia mecânica de ícones: nenhum candidato referencia
    # ficheiro em falta e nenhuma correcção registada reverte
    # para a fonte defeituosa. Perante referência sem ficheiro
    # guardado, o canal sai sem ícone e a falta regista-se;
    # nenhum logótipo é criado na construção diária.
    _correccoes_garantia = lm.carregar_correccoes(correccoes)
    _manifest_garantia = ler_json_seguro(manifest_work, {})
    faltas_icones = []
    for _cand_c, _guia_c in [
            (final_candidato, "epg.xml.gz"),
            (os.path.join(BUILD, "epg-pluto.xml.gz"),
             "epg-pluto.xml.gz"),
            (os.path.join(BUILD, "epg-plutotv-cores.xml.gz"),
             "epg-plutotv-cores.xml.gz")] + [
            (os.path.join(OPW, SAIDA_POR_OPERADORA[_op]),
             SAIDA_POR_OPERADORA[_op]) for _op in OPERADORAS]:
        if os.path.exists(_cand_c):
            faltas_icones += remover_icones_sem_ficheiro(
                _cand_c, _guia_c, _correccoes_garantia,
                _manifest_garantia)
    if faltas_icones:
        log(f"ícones sem ficheiro guardado retirados: "
            f"{len(faltas_icones)}")

    # Guarda mecânica dos logótipos guardados, antes da
    # publicação: comparação de hashes com o instantâneo inicial.
    # Perante alteração, apagamento ou criação sem registo de
    # correcção aprovada, os ficheiros guardados são repostos e a
    # publicação desta execução é recusada, com a violação
    # registada; os guias e logótipos publicados ficam como estão.
    _protegidos = lm.hashes_protegidos_por_ficheiro(
        _correccoes_garantia, _manifest_garantia)
    logos_violacoes, hashes_logos_depois, _resto_guarda = \
        lm.aplicar_guarda_hashes(LOGOS, LOGOS_BACKUP,
                                 hashes_logos_antes, _protegidos)
    logos_alteracoes_evitadas = [
        v for v in logos_violacoes
        if v["tipo"] == "logotipo_guardado_alterado"]
    logos_publicacao_recusada = bool(logos_violacoes or _resto_guarda)
    if logos_violacoes:
        falhas_globais.append({
            "etapa": "guarda-logotipos", "rc": 1,
            "mensagem": f"{len(logos_violacoes)} violação(ões) à "
                        f"protecção dos logótipos guardados, "
                        f"repostas a partir da reserva; "
                        f"publicação recusada"})
        log(f"violações à protecção de logótipos guardados: "
            f"{len(logos_violacoes)}")
        print("::error::Publicação recusada: alteração não "
              "registada a logótipo guardado", flush=True)
    if _resto_guarda:
        falhas_globais.append({
            "etapa": "guarda-logotipos", "rc": 1,
            "mensagem": f"reposição incompleta de logótipos "
                        f"guardados: {_resto_guarda}"})
    log(f"hashes de logótipos guardados: antes "
        f"{len(hashes_logos_antes)}, depois "
        f"{len(hashes_logos_depois)}")

    candidatos = {"epg.xml.gz": final_candidato,
                  "epg-pluto.xml.gz": os.path.join(
                      BUILD, "epg-pluto.xml.gz"),
                  "epg-plutotv-cores.xml.gz": os.path.join(
                      BUILD, "epg-plutotv-cores.xml.gz")}
    for op in OPERADORAS:
        candidatos[SAIDA_POR_OPERADORA[op]] = os.path.join(
            OPW, SAIDA_POR_OPERADORA[op])
    # Limpeza de nomes de exibição em todos os candidatos: HD, SD,
    # UHD e 4K finais fora dos nomes, com reconstrução do nome
    # limpo nos casos com fragmentos do identificador e excepção
    # registada FashionTV HD. Corre antes da verificação; a guarda
    # em verify_epg.py recusa publicar perante símbolo final
    # restante fora das excepções.

    nomes_limpos_stats = {}

    sys.path.insert(0, AUT)

    try:

        from limpar_nomes import limpar_ficheiro as _limpar_nomes

    except Exception as _e_limpar:  # noqa: BLE001

        _limpar_nomes = None

        falhas_globais.append(
            {"etapa": "limpar-nomes", "rc": 1,
             "mensagem": f"módulo de limpeza indisponível: "
                         f"{type(_e_limpar).__name__}: {_e_limpar}"[:300]})

    if _limpar_nomes is not None:

        for _nome_cand, _cand_n in candidatos.items():

            if not os.path.exists(_cand_n):

                continue

            try:

                _res_n = _limpar_nomes(_cand_n)

            except Exception as _e_n:  # noqa: BLE001

                falhas_globais.append(
                    {"etapa": "limpar-nomes", "rc": 1,
                     "mensagem": f"{_nome_cand}: "
                                 f"{type(_e_n).__name__}: {_e_n}"[:300]})

                continue

            nomes_limpos_stats[_nome_cand] = _res_n["nomes_alterados"]

            if _res_n["nomes_alterados"]:

                log(f"nomes limpos em {_nome_cand}: "
                    f"{_res_n['nomes_alterados']}")

    # Nomes de exibição do EPG único com operadora e país entre
    # parênteses, por exemplo «History (Claro BR)»: país em
    # maiúsculas, operadora com primeira letra maiúscula e siglas
    # oficiais mantidas. Só o EPG único; ficheiros de operadora e
    # Pluto separados mantêm o nome do canal. Etiquetas e
    # logótipos intactos.

    try:

        from nomes_operadora import renomear_ficheiro as _renomear_op

    except Exception as _e_renomear:  # noqa: BLE001

        _renomear_op = None

        falhas_globais.append(
            {"etapa": "nomes-operadora", "rc": 1,
             "mensagem": f"módulo de nomes com operadora indisponível: "
                         f"{type(_e_renomear).__name__}: {_e_renomear}"[:300]})

    if _renomear_op is not None and os.path.exists(final_candidato):

        try:

            _res_op = _renomear_op(final_candidato)

            log(f"nomes com operadora no EPG único: "
                f"{_res_op['nomes_alterados']} alterados, "
                f"excepções {_res_op['excepcoes']}")

        except Exception as _e_op:  # noqa: BLE001

            falhas_globais.append(
                {"etapa": "nomes-operadora", "rc": 1,
                 "mensagem": f"epg.xml.gz: "
                             f"{type(_e_op).__name__}: {_e_op}"[:300]})

    # Segunda limpeza de sobreposições do EPG único, depois do
    # aligeiramento e da fusão de programas consecutivos e antes
    # de qualquer verificação: mesma leitura XML em fluxo, mesmas
    # datas do verificador, descarta só programas sobrepostos,
    # mantém o primeiro e não retira canal nenhum.
    if final_logos_ok and os.path.exists(final_candidato):
        try:
            sobreposicoes_stats.append(_limpar_sobreposicoes_epg(
                final_candidato, "depois-aligeiramento-fusao"))
        except Exception as _e_sobre2:  # noqa: BLE001
            falhas_globais.append(
                {"etapa": "sobreposicoes-depois-aligeiramento-fusao",
                 "rc": 1,
                 "mensagem": f"{type(_e_sobre2).__name__}: "
                             f"{_e_sobre2}"[:300]})
            print(f"::error::Limpeza de sobreposições depois do "
                  f"aligeiramento e da fusão falhou: {_e_sobre2}",
                  flush=True)

    # Estatísticas das etapas novas e diferença de canais do EPG
    # único para last-run: tradução, Cor PT, SIC, sobreposições por
    # canal nas duas limpezas e canais que entram ou saem face ao
    # publicado anterior, com nome e causa registada ou ausência de
    # causa nomeada. A limpeza de sobreposições não retira canais.
    estatisticas_etapas_epg = {
        "traducao_pt": ler_json_seguro(
            os.path.join(LOGS, "traducao-pt.json"), {}),
        "cor_pt": ler_json_seguro(
            os.path.join(LOGS, "m3upt-cor-pt.json"), {}),
        "sic_opto": ler_json_seguro(
            os.path.join(LOGS, "sic-opto.json"), {}),
        "sobreposicoes": sobreposicoes_stats,
    }
    _canais_prev_epg = _canais_epg(os.path.join(REPO, "epg.xml.gz"))
    _candidato_epg_existe = os.path.exists(final_candidato)
    _canais_cand_epg = _canais_epg(final_candidato) \
        if _candidato_epg_existe else dict(_canais_prev_epg)
    _cor_ids = set((estatisticas_etapas_epg["cor_pt"].get(
        "canais") or {}).keys())
    _sic_bases = set((estatisticas_etapas_epg["sic_opto"].get(
        "canais") or {}).keys())
    _sic_ids = set()
    for _base_sic in _sic_bases:
        _sic_ids.add(_base_sic)
        _sic_ids.add(_base_sic + ".cor.pt")

    def _causa_canal_epg(cid, entrou):
        if entrou and cid in _cor_ids:
            return "entrada Cor PT criada nesta construção"
        if entrou and cid in _sic_ids:
            return "entrada SIC Opto criada ou reaplicada nesta construção"
        if entrou:
            return ("presente no candidato e ausente no publicado "
                    "anterior; etapa de origem não registada")
        return ("ausente no candidato e presente no publicado "
                "anterior; causa não registada nas etapas; limpeza "
                "de sobreposições não retira canais")

    diferenca_canais_epg = {
        "base": "epg.xml.gz publicado anterior",
        "candidato": "epg.xml.gz candidato desta construção",
        "candidato_existe": _candidato_epg_existe,
        "canais_antes": len(_canais_prev_epg),
        "canais_depois": len(_canais_cand_epg),
        "diferenca": len(_canais_cand_epg) - len(_canais_prev_epg),
        "entraram": [
            {"id": cid, "nome": _canais_cand_epg[cid],
             "causa": _causa_canal_epg(cid, True)}
            for cid in sorted(set(_canais_cand_epg) -
                              set(_canais_prev_epg))],
        "sairam": [
            {"id": cid, "nome": _canais_prev_epg[cid],
             "causa": _causa_canal_epg(cid, False)}
            for cid in sorted(set(_canais_prev_epg) -
                              set(_canais_cand_epg))],
    }
    diferenca_canais_epg["entraram_total"] = len(
        diferenca_canais_epg["entraram"])
    diferenca_canais_epg["sairam_total"] = len(
        diferenca_canais_epg["sairam"])

    # Par Pluto atómico: branco e cores publicam apenas em
    # conjunto, perante verificações aprovadas nos dois
    # ficheiros, sem duplicados e com hashes de programas
    # iguais (guarda de igualdade entre branco e cores).
    pluto_pre = {}
    pluto_hashes = {}
    pluto_par_ok = False
    if final_logos_ok and not logos_publicacao_recusada \
            and all(os.path.exists(candidatos[n])
                              for n in PLUTO_PAR):
        for nome in PLUTO_PAR:
            prev_p = os.path.join(REPO, nome)
            prev_stats_p = verificar(prev_p) \
                if os.path.exists(prev_p) else None
            v_p = verificar(candidatos[nome],
                            prev_stats=prev_stats_p, logos=True)
            pacote_p = "pluto-cores" \
                if nome == "epg-plutotv-cores.xml.gz" else "pluto-branco"
            refs_p = icones_referenciados(candidatos[nome], pacote_p)
            dups_p = duplicados_pack(os.path.join(LOGOS, pacote_p),
                                     refs_p)
            pluto_pre[nome] = {"v": v_p, "dups": dups_p,
                               "prev_stats": prev_stats_p,
                               "pacote": pacote_p}
            pluto_hashes[nome] = _hash_programas_epg(
                candidatos[nome])[0]
        pluto_par_ok = _par_pluto_aprovado(
            pluto_hashes.get(PLUTO_PAR[0], ""),
            pluto_hashes.get(PLUTO_PAR[1], ""),
            pluto_pre[PLUTO_PAR[0]]["v"],
            pluto_pre[PLUTO_PAR[1]]["v"],
            pluto_pre[PLUTO_PAR[0]]["dups"],
            pluto_pre[PLUTO_PAR[1]]["dups"])
        if pluto_hashes.get(PLUTO_PAR[0]) != \
                pluto_hashes.get(PLUTO_PAR[1]):
            falhas_globais.append(
                {"etapa": "pluto-par-igualdade", "rc": 1,
                 "mensagem": "hashes de programas divergem entre "
                             "branco e cores: par Pluto recusado"})
            print("::error::Par Pluto recusado: hashes de "
                  "programas divergem entre branco e cores",
                  flush=True)
    if pluto_par_ok:
        _tmps = []
        for nome in PLUTO_PAR:
            _tmp_p = os.path.join(REPO, nome + ".tmp-par")
            shutil.copyfile(candidatos[nome], _tmp_p)
            _tmps.append(_tmp_p)
        for nome, _tmp_p in zip(PLUTO_PAR, _tmps):
            os.replace(_tmp_p, os.path.join(REPO, nome))
        log("par Pluto publicado em conjunto: branco e cores")
    publicados = []
    for nome in FICHEIROS:
        prev = os.path.join(REPO, nome)
        cand = candidatos[nome]
        entrada = {"estado": "mantido", "falhas": []}
        prev_stats = None
        if nome in PLUTO_PAR:
            pre = pluto_pre.get(nome)
            if pre:
                prev_stats = pre["prev_stats"]
                v = pre["v"]
                entrada.update({k: v[k] for k in (
                    "canais", "programas", "resumos",
                    "canais_sem_programas", "sobreposicoes", "bytes",
                    "sha256", "git_blob_sha", "queda_canais_pct",
                    "icones_em_falta",
                    "exemplos_icones_em_falta") if k in v})
                entrada["falhas"].extend(v.get("falhas", []))
                entrada["hash_programas"] = pluto_hashes.get(nome, "")
                if pre["dups"]:
                    entrada["falhas"].append(
                        f"{len(pre['dups'])} logótipos duplicados entre canais "
                        f"distintos no pacote {pre['pacote']}")
                    entrada["duplicados"] = {h[:12]: fs for h, fs in
                                             list(pre["dups"].items())[:10]}
                if pluto_hashes.get(PLUTO_PAR[0]) != pluto_hashes.get(PLUTO_PAR[1]):
                    entrada["falhas"].append(
                        "hashes de programas divergem entre branco e cores")
                if pluto_par_ok:
                    entrada["estado"] = "publicado"
                    publicados.append(nome)
                    log(f"publicado {nome}: {v.get('canais', 0)} canais, "
                        f"{v.get('programas', 0)} programas (par Pluto atómico)")
                else:
                    entrada["falhas"].append(
                        "par Pluto atómico recusado: branco e cores mantidos")
                    log(f"mantido {nome}: par Pluto atómico recusado")
                    print(f"::warning::{nome} mantido sem publicar: "
                          f"{'; '.join(entrada['falhas'])[:300]}",
                          flush=True)
            else:
                entrada["falhas"].append(
                    "par Pluto sem candidato válido nos dois ficheiros")
                log(f"mantido {nome}: par Pluto sem candidato válido")
                prev_stats = verificar(prev) if os.path.exists(prev) else None
        else:
            pronto = os.path.exists(cand)
            if logos_publicacao_recusada:
                pronto = False
                entrada["falhas"].append(
                    "publicação recusada pela guarda de "
                    "logótipos: alteração não registada a "
                    "logótipo guardado")
            if nome == "epg.xml.gz" and not final_logos_ok:
                pronto = False
                entrada["falhas"].append("construção ou logótipos do EPG "
                                         "único falharam")
            if nome == "epg.xml.gz" and not entradas_ok:
                pronto = False
                entrada["falhas"].append("entradas por operadora "
                                         "falharam: sem publicar")
            if nome == "epg-pluto.xml.gz" and not final_logos_ok:
                pronto = False
                entrada["falhas"].append("construção do EPG único "
                                         "falhou")
            if nome == "epg-plutotv-cores.xml.gz" and not final_logos_ok:
                pronto = False
                entrada["falhas"].append("construção do EPG único "
                                         "falhou")
            if nome not in ("epg.xml.gz", "epg-pluto.xml.gz",
                            "epg-plutotv-cores.xml.gz"):
                op = OPERADORA_POR_SAIDA[nome]
                if not resolvido_ok.get(op):
                    pronto = False
                    entrada["falhas"].append("recolha ou resolução de "
                                             "logótipos da operadora "
                                             "falhou")
            prev_stats = verificar(prev) if os.path.exists(prev) else None
            if pronto:
                # guarda de paridade de resumos só no candidato do
                # EPG único: perda de resumo em entrada de
                # operadora com resumo na base ou no completo
                # recusa a publicação, com relatório por canal
                v = verificar(cand, prev_stats=prev_stats, logos=True,
                              paridade_op_dir=OPW
                              if nome == "epg.xml.gz" else None)
                entrada.update({k: v[k] for k in (
                    "canais", "programas", "resumos",
                    "canais_sem_programas", "sobreposicoes", "bytes",
                    "sha256", "git_blob_sha", "queda_canais_pct",
                    "icones_em_falta", "canais_sem_icone",
                    "avisos_auditoria_mensal",
                    "nomes_com_qualidade_final",
                    "exemplos_nomes_qualidade",
                    "exemplos_icones_em_falta",
                    "entradas_operadora_icone_errado",
                    "exemplos_icone_errado",
                    "paridade_operadoras") if k in v})
                entrada["falhas"].extend(v.get("falhas", []))
                if v.get("cheddar_news_fonte_sem_resumos"):
                    falhas_globais.append(
                        {"etapa": "cheddar-fonte", "rc": 0,
                         "mensagem": "Cheddar.News.us sem "
                                     "resumos na fonte com "
                                     "resumos US saudáveis: "
                                     f"{v.get('cheddar_news_resumos', 0)}"
                                     f" resumos em "
                                     f"{v.get('cheddar_news_programas', 0)}"
                                     f" programas, resumos US "
                                     f"{v.get('us_resumos_pct', 0)}%"})
                    print("::warning::Cheddar.News.us sem resumos "
                          "na fonte; resumos US saudáveis",
                          flush=True)
                _paridade = v.get("paridade_operadoras") or {}
                if _paridade.get("programas_perdidos"):
                    falhas_globais.append(
                        {"etapa": "paridade-operadoras", "rc": 1,
                         "mensagem": f"EPG único recusado: "
                                     f"{_paridade['programas_perdidos']} "
                                     f"programas de entradas de "
                                     f"operadora sem resumo com "
                                     f"resumo na base ou no completo, "
                                     f"em {len(_paridade['canais'])} "
                                     f"canais"})
                    print(f"::error::Paridade de resumos: EPG único "
                          f"recusado, "
                          f"{_paridade['programas_perdidos']} "
                          f"programas perdidos em "
                          f"{len(_paridade['canais'])} canais",
                          flush=True)
                # duplicados de logótipos referenciados no pacote
                # No EPG único, os ícones vivem em vodafone (brancos
                # Vodafone), pluto-branco (Pluto renomeados), cores e
                # vivo-branco. No epg-pluto.xml.gz vivem em
                # pluto-branco.
                # Repetidos entre operadoras diferentes são regra de
                # Registam-se sem bloquear.
                pacote = "pluto-cores" if nome == "epg-plutotv-cores.xml.gz" else "pluto-branco" if nome == "epg-pluto.xml.gz" else "vodafone" if nome == "epg.xml.gz" else OPERADORA_POR_SAIDA[nome]
                refs = icones_referenciados(cand, pacote)
                dups = duplicados_pack(os.path.join(LOGOS, pacote), refs)
                if dups:
                    # Qualidade: assinala-se para a auditoria
                    # mensal, sem travar a publicação do guia.
                    entrada.setdefault("avisos", []).append(
                        f"{len(dups)} logótipos duplicados entre canais "
                        f"distintos no pacote {pacote}")
                    entrada["duplicados"] = {h[:12]: fs for h, fs in
                                             list(dups.items())[:10]}
                if v.get("ok"):
                    shutil.copyfile(cand, prev)
                    entrada["estado"] = "publicado"
                    publicados.append(nome)
                    log(f"publicado {nome}: {v['canais']} canais, "
                        f"{v['programas']} programas")
                else:
                    log(f"mantido {nome}: {entrada['falhas']}")
                    print(f"::warning::{nome} mantido sem publicar: "
                          f"{'; '.join(entrada['falhas'])[:300]}",
                          flush=True)
            else:
                log(f"mantido {nome}: sem candidato válido")
        if os.path.exists(prev):
            vp = prev_stats if entrada["estado"] == "mantido" \
                and prev_stats and prev_stats.get("canais") \
                else verificar(prev)
            entrada.setdefault("canais_publicados",
                               vp.get("canais", 0))
            entrada.setdefault("programas_publicados",
                               vp.get("programas", 0))
            entrada["sha256_publicado"] = vp.get("sha256", "")
            entrada["git_blob_sha_publicado"] = vp.get(
                "git_blob_sha", "")
            if not vp.get("canais"):
                entrada["falhas"].append(
                    "verificação do ficheiro anterior sem contagens")
        resultados[nome] = entrada

    # --- 7. guarda mecânica dos logótipos guardados ---
    # A guarda correu antes da publicação (secção 6): comparação
    # de hashes, reposição dos guardados e recusa de publicação
    # perante violação não registada. Aqui fica só a reposição de
    # referências a partir da reserva, sem sincronização que
    # apague ficheiros.
    restaurados = []
    logos_novos = []
    log(f"hashes de logótipos guardados: antes "
        f"{len(hashes_logos_antes)}, depois "
        f"{len(hashes_logos_depois)}, alterados por publicar: 0")
    if publicados and not logos_publicacao_recusada:
        destino_logos = os.path.join(REPO, "logos")
        # guarda: todo o ícone de todo o EPG publicado tem ficheiro
        for nome in FICHEIROS:
            caminho = os.path.join(REPO, nome)
            if not os.path.exists(caminho):
                continue
            for pacote in tuple(OPERADORAS) + ("original",
                                               "vivo-branco",
                                               "pluto-branco",
                                               "pluto-cores",
                                               "white-logos",
                                               "cores"):
                for f in icones_referenciados(caminho, pacote):
                    alvo = os.path.join(destino_logos, pacote, f)
                    if not os.path.exists(alvo):
                        reserva = os.path.join(LOGOS_BACKUP, pacote, f)
                        if os.path.exists(reserva):
                            shutil.copyfile(reserva, alvo)
                            restaurados.append(f"{pacote}/{f}")
        if restaurados:
            log(f"logótipos restaurados da guarda: {restaurados}")

    # --- 7b. faltas e candidatos para a auditoria mensal ---
    faltas_todas = list(faltas_icones)
    candidatos_todos = []
    quebras_todas = []
    _pacotes_rel = ler_json_seguro(
        os.path.join(OPW, "pacotes-logos-relatorio.json"), {})
    faltas_todas += _pacotes_rel.get("faltas", [])
    _final_rel = ler_json_seguro(
        os.path.join(LOGS, "final-logos.json"), {})
    faltas_todas += _final_rel.get("faltas", [])
    candidatos_todos += _final_rel.get(
        "candidatos_auditoria_mensal", [])
    _entradas_rel = ler_json_seguro(
        os.path.join(LOGS, "entradas-operadoras.json"), {})
    faltas_todas += _entradas_rel.get("faltas_logos", [])
    _pluto_rel = ler_json_seguro(
        os.path.join(LOGS, "pluto-pastas.json"), {})
    faltas_todas += _pluto_rel.get("faltas", [])
    _filmbox_rel = ler_json_seguro(
        os.path.join(LOGS, "filmbox-faltas.json"), {})
    faltas_todas += _filmbox_rel.get("faltas", [])
    for _op in OPERADORAS:
        _res_rel = ler_json_seguro(
            os.path.join(LOGS, f"resolver-{_op}.json"), {})
        candidatos_todos += _res_rel.get(
            "candidatos_auditoria_mensal", [])
        quebras_todas += _res_rel.get("quebras_endereco_morto", [])
        for _sem in _res_rel.get("sem_logotipo", []):
            faltas_todas.append(lm.entrada_falta(
                _sem.get("canal_id", ""), _sem.get("nome_exibicao", ""),
                _op, f"{_sem.get('canal_id', '')}.png",
                SAIDA_POR_OPERADORA[_op],
                razao=_sem.get("razao", "sem logótipo guardado")))
    _res_final_rel = ler_json_seguro(
        os.path.join(LOGS, "resolver-final.json"), {})
    candidatos_todos += _res_final_rel.get(
        "candidatos_auditoria_mensal", [])
    quebras_todas += _res_final_rel.get("quebras_endereco_morto", [])
    for _nome_f, _entrada_f in resultados.items():
        for _av in _entrada_f.get("avisos_auditoria_mensal", []) or []:
            candidatos_todos.append(_av)
    logos_em_falta = lm.deduplicar_faltas(faltas_todas)
    _vistos_cand = {}
    for _cand in candidatos_todos:
        _chave = (_cand.get("canal_id"), _cand.get("defeito")
                  or _cand.get("problema"))
        _vistos_cand.setdefault(_chave, _cand)
    candidatos_auditoria = [_vistos_cand[k] for k in sorted(
        _vistos_cand, key=lambda k: (str(k[0]), str(k[1])))]
    _anotacao = lm.anotacao_aviso_faltas(logos_em_falta)
    if _anotacao:
        print(_anotacao, flush=True)
    log(f"logos_em_falta: {len(logos_em_falta)}; candidatos para "
        f"auditoria mensal: {len(candidatos_auditoria)}")

    # --- 8. registos de volta ao repositório ---
    shutil.copyfile(manifest_work,
                    os.path.join(AUT, "data", "logos-manifest.json"))
    for op in OPERADORAS_PAISES:
        src = os.path.join(OPW, f"{op}-fontes.json")
        if os.path.exists(src):
            shutil.copyfile(src, os.path.join(
                AUT, "operadoras", f"{op}-fontes.json"))
    for nome in ("operadoras-completas-stats.json",
                 "correccao-metodos.json", "mapeamento-vodafone.json",
                 "vodafone-originais.json", "vodafone-canais-cache.json",
                 "logos-origens.json", "dedup-relatorio.json",
                 "estatisticas.json", "estatisticas-br.json"):
        src = os.path.join(OPW, nome)
        if os.path.exists(src):
            shutil.copyfile(src, os.path.join(AUT, "operadoras", nome))
    shutil.copyfile(os.path.join(M3UPT, "logos-registo.json"),
                    os.path.join(AUT, "m3upt", "logos-registo.json"))
    cache_res = os.path.join(AUT, "logos-resolver",
                             "verificacao-cache.json")
    if os.path.exists(cache_res):
        pass # o resolvedor escreve directamente no ficheiro do repo

    fim = datetime.now(timezone.utc)
    pluto_stats = {}
    _ps_path = os.path.join(LOGS, "pluto-separado.json")
    if os.path.exists(_ps_path):
        try:
            pluto_stats = json.load(open(_ps_path, encoding="utf-8"))
        except Exception:
            pluto_stats = {}
    _pp_path = os.path.join(LOGS, "pluto-pastas.json")
    pluto_pastas_stats = {}
    if os.path.exists(_pp_path):
        try:
            pluto_pastas_stats = json.load(open(_pp_path, encoding="utf-8"))
        except Exception:
            pluto_pastas_stats = {}
    desc_255_restantes = pluto_stats.get(
        "desc_255_restantes",
        pluto_pastas_stats.get("desc_255_restantes", 0))
    last = {
        "inicio_utc": inicio.isoformat(),
        "fim_utc": fim.isoformat(),
        "janela": {"inicio": janela, "dias": 8},
        "evento": os.environ.get("GITHUB_EVENT_NAME", "local"),
        "run_id": os.environ.get("GITHUB_RUN_ID", ""),
        "run_url": (f"{os.environ.get('GITHUB_SERVER_URL', '')}/"
                    f"{os.environ.get('GITHUB_REPOSITORY', '')}/actions/"
                    f"runs/{os.environ.get('GITHUB_RUN_ID', '')}"),
        "iptv_org_commit": os.environ.get("IPTV_ORG_COMMIT", ""),
        "ficheiros": resultados,
        "publicados": publicados,
        "desc_255_restantes": desc_255_restantes,
        "pluto_par": {
            "publicado_em_conjunto": bool(pluto_par_ok),
            "hash_programas_branco": pluto_hashes.get(PLUTO_PAR[0], ""),
            "hash_programas_cores": pluto_hashes.get(PLUTO_PAR[1], ""),
            "hashes_iguais": bool(pluto_hashes.get(PLUTO_PAR[0]))
            and pluto_hashes.get(PLUTO_PAR[0])
            == pluto_hashes.get(PLUTO_PAR[1]),
        },
        "recolhas": recolhas.get("recolhas", []),
        "falhas_fontes": pos_rel.get("falhas_fontes", []),
        "canais_restaurados": len(pos_rel.get(
            "canais_restaurados_fonte_falhada", [])),
        "falhas_etapas": falhas_globais,
        "estatisticas_etapas_epg_unico": estatisticas_etapas_epg,
        "diferenca_canais_epg_unico": diferenca_canais_epg,
        "nomes_hd_limpos": nomes_limpos_stats,
        "logos_restaurados": restaurados,
        "logos_alteracoes_evitadas": logos_alteracoes_evitadas,
        "logos_novos": logos_novos,
        "logos_em_falta": logos_em_falta,
        "logos_em_falta_total": len(logos_em_falta),
        "candidatos_auditoria_mensal": candidatos_auditoria,
        "quebras_endereco_morto": quebras_todas,
        "logos_violacoes_mecanicas": logos_violacoes,
        "logos_publicacao_recusada": logos_publicacao_recusada,
        "logos_hashes_antes": len(hashes_logos_antes),
        "logos_hashes_depois": len(hashes_logos_depois),
        "resultado": "ok" if "epg.xml.gz" in publicados else
                     "parcial" if publicados and
                     resultados.get("epg.xml.gz", {}).get(
                         "canais_publicados") else
                     "epg-unico-mantido",
    }
    with open(os.path.join(AUT, "last-run.json"), "w",
              encoding="utf-8") as f:
        json.dump(last, f, ensure_ascii=False, indent=1)
    log(f"terminado em {(fim - inicio).total_seconds():.0f}s; "
        f"publicados: {publicados}")
    # sucesso do fluxo: pelo menos um ficheiro publicado ou EPG único
    # mantido por regra de segurança com falhas registadas
    return 0


if __name__ == "__main__":
    sys.exit(main())
