#!/usr/bin/env python3
"""Entradas por operadora no EPG único.

- Ficheiro único epg.xml.gz, sem epg-cores separado.
- Portugueses: prioridade Vodafone na programação e no logótipo
  branco da entrada principal; NOS e DIGI preenchem canais e
  programas em falta. As três operadoras coexistem com entradas
  próprias: principal (Vodafone, branco), canal.nos.pt (NOS, a
  cores) e canal.digi.pt (DIGI, a cores), nome com a operadora.
- Brasileiros: entradas próprias Vivo, Claro, Oi e Sky com
  identificadores canal.operadora.br, programação e logótipo a
  cores da operadora; entrada principal com logótipo oficial a
  cores.
- Vodafone e Pluto TV mantêm logótipos brancos intactos.
- SIC Replay e SIC Alta Definição (decisão): a entrada predefinida usa a versão
  Vodafone aprovada, símbolo SIC da Vodafone com REPLAY e ALTA
  DEFINIÇÃO por baixo; a versão a cores fica na entrada NOS com
  identificador técnico SIC.Replay.NOS.pt e
  SIC.Alta.Definição.NOS.pt, nome de exibição sem operadora e
  programação da entrada base.
- Sem trocas de logótipos entre operadoras; ficheiros repetidos
  entre DIGI e NOS ficam em cada pasta.
- Restantes países: logótipo oficial a cores; Pluto branco.
- Países novos das operadoras a cores (Sky UK, Virgin Media,
  Movistar Plus+, Orange TV ES, Canal+, Orange FR, Sky Italia,
  TIMvision, Bell, Rogers, DirecTV e Xfinity): as entradas
  por operadora seguem as mesmas
  regras das portuguesas e brasileiras — entrada predefinida
  branca, entradas de operadora a cores com identificador técnico
  distinto, nomes de exibição sem operadora. O mecanismo genérico
  está escrito abaixo (OPS_PAISES). A forma das entradas novas é
  completa: sem cortes de resumos, sem retirar créditos nem
  categorias em nenhum país. Decisão registada: no EPG único
  as entradas base de todos os países são as brancas, com os
  desenhos white-logos existentes e sem alterações; as
  entradas de operadora a cores são adicionais, com
  identificadores próprios, sem dependência de operadora
  predefinida.
  e a pendência fica no relatório.
"""
import argparse, copy, gzip, hashlib, json, os, re, shutil, sys, unicodedata
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_cores as bc # noqa: E402
from pluto_nomes import mapa_nomes as pluto_mapa_nomes # noqa: E402
from PIL import Image # noqa: E402

OP_DIR = os.environ.get("EPG_OP_WORK", bc.OP_DIR)
RAW = "https://raw.githubusercontent.com/riverpso/epg/main/logos/"
OPS_PT = ("vodafone", "nos", "digi")
OPS_BR = ("vivo", "claro", "oi", "sky")
OP_NOME = {"vodafone": "Vodafone", "nos": "NOS", "digi": "DIGI",
           "vivo": "Vivo", "claro": "Claro", "oi": "Oi", "sky": "Sky"}

# Nome do ficheiro publicado por slug interno. O slug fica como
# identificador interno (pastas logos/<slug>, identificadores
# técnicos e relatórios). Esta etapa lê o intermédio interno
# epg-<slug>-completo.xml.gz, com o nome mantido e partilhado com
# enriquecer_operadoras.py; o nome publicado correspondente é
# SAIDA[<slug>].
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


def caminho_completo(op):
    """Intermédio interno completo da operadora (nome mantido);
    o ficheiro publicado da mesma operadora é SAIDA[op]."""
    return os.path.join(OP_DIR, f"epg-{op}-completo.xml.gz")

# Mecanismo genérico das entradas dos países novos.
# "predefinida" fica "branco": a entrada base de todos os
# países é a branca, com os desenhos white-logos existentes;
# nenhuma operadora é a entrada base.
# no relatório sem entradas criadas. "forma" é completa: sem
# cortes de resumos, sem retirar créditos nem categorias.
OPS_PAISES = {
    "sky-uk": {"sufixo": ".uk", "predefinida": "branco", "forma": "completa"},
    "virgin-media": {"sufixo": ".uk", "predefinida": "branco",
                     "forma": "completa"},
    "movistar": {"sufixo": ".es", "predefinida": "branco", "forma": "completa"},
    "orange-es": {"sufixo": ".es", "predefinida": "branco", "forma": "completa"},
    "canal-plus": {"sufixo": ".fr", "predefinida": "branco",
                   "forma": "completa"},
    "orange-fr": {"sufixo": ".fr", "predefinida": "branco",
                  "forma": "completa"},
    "sky-it": {"sufixo": ".it", "predefinida": "branco", "forma": "completa"},
    "timvision": {"sufixo": ".it", "predefinida": "branco",
                  "forma": "completa"},
    "bell": {"sufixo": ".ca", "predefinida": "branco", "forma": "completa"},
    "rogers": {"sufixo": ".ca", "predefinida": "branco", "forma": "completa"},
    "directv": {"sufixo": ".us", "predefinida": "branco", "forma": "completa"},
    "xfinity": {"sufixo": ".us", "predefinida": "branco", "forma": "completa"},
}

# Entradas de operadora restauradas da versão anterior entram
# no ficheiro base com o padrão base.<op>.<país>. Sem exclusão,
# os conjuntos de canais base incluem essas entradas, a
# criação fresca salta os identificadores já presentes e a
# reconstrução principal reescreve os canais só com os
# programas restaurados, sem fusão com o completo da
# operadora. A exclusão só atinge o identificador quando o
# identificador base resultante existe em canais, para não
# atingir canais genuínos com nome de operadora, como
# Canal.NOS.pt sem Canal.pt correspondente.
_OPS_ENTRADA_PT = ("nos", "digi")
_OPS_ENTRADA_BR = ("claro", "oi", "sky")


def base_de_entrada_operadora(cid):
    """Identificador base de uma entrada de operadora no
    padrão base.<op>.<país>, com op em nos, digi, claro, oi,
    sky e slugs de OPS_PAISES, incluindo a forma .NOS.pt.
    Devolve None perante outro padrão."""
    baixo = (cid or "").lower()
    for op in _OPS_ENTRADA_PT:
        marca = f".{op}.pt"
        if baixo.endswith(marca) and len(cid) > len(marca):
            return cid[: -len(marca)] + ".pt"
    for op in _OPS_ENTRADA_BR:
        marca = f".{op}.br"
        if baixo.endswith(marca) and len(cid) > len(marca):
            return cid[: -len(marca)] + ".br"
    for slug, cfg in OPS_PAISES.items():
        marca = f".{slug}{cfg['sufixo']}"
        if baixo.endswith(marca) and len(cid) > len(marca):
            return cid[: -len(marca)] + cfg["sufixo"]
    return None


def eh_entrada_operadora(cid, canais):
    """Entrada de operadora restaurada: padrão de operadora
    com identificador base existente em canais."""
    base = base_de_entrada_operadora(cid)
    return base is not None and base in canais

_QUALIDADE = {"hd", "sd", "uhd", "4k", "fhd"}
_OPERADORAS_SEG = {"vodafone", "nos", "digi", "vivo", "claro", "oi",
                   "sky"}
_PAISES_SEG = {"pt", "br", "uk", "us", "us2", "ca", "ca2", "es",
               "fr", "it", "de", "dk", "fi", "no", "se", "au", "mx",
               "ie", "in", "plex", "us_locals1"}
_RENOMEACOES_NOME = {"RTP.Internacional.pt": "RTP Mundo"}


def ficheiro_sem_qualidade(ficheiro):
    """Nome do ficheiro de logótipo sem o segmento de qualidade
    (Syfy.HD.br.png -> Syfy.br.png): o desenho branco guardado
    do mesmo canal serve a variante com qualidade no
    identificador, sem manter o endereço a cores da operadora
    na entrada principal."""
    return re.sub(r"\.(HD|SD|UHD|4K|FHD)(?=\.)", "",
                  ficheiro or "", flags=re.I)



_MARCAS_EMPRESA = (
    "France Télévisions", "National Geographic", "Warner Bros",
    "NBCUniversal", "NBC Universal", "ViacomCBS", "Viacom",
    "Paramount", "Disney", "Warner", "Sony", "Fox", "BBC", "Sky",
    "Canal+", "Discovery", "Euronews", "Mediaset", "Atresmedia",
    "Televisa", "Univision", "Telemundo", "Azteca", "Caracol",
    "RCN", "Globo", "Record", "SBT", "Band", "RTP", "SIC", "TVI",
    "Movistar", "Orange", "Vodafone", "Bell", "Rogers",
    "Xfinity", "DirecTV", "Virgin", "TIMvision", "TIM", "Claro",
    "Vivo", "Oi", "M6", "TF1", "RTL", "RAI", "AMC", "A&E",
)


def sem_marca_empresa(nome):
    """Marca de empresa ou de plataforma no fim do nome, sem
    integrar o nome do canal, sai do nome de exibição."""
    n = (nome or "").strip()
    for marca in _MARCAS_EMPRESA:
        m = re.search(r"(?i)\s+" + re.escape(marca) + r"\s*$", n)
        if m and n[:m.start()].strip():
            return n[:m.start()].strip()
    return n

def limpar_nome_exibicao(cid, nome):
    """Nome de exibição apenas com o nome do canal: sem
    operadora, sem identificador técnico e sem HD, SD ou UHD
    final. Perante nome igual ao identificador ou em forma
    técnica, o nome deriva do identificador sem sufixo de país,
    sem segmento de operadora e sem segmentos de qualidade."""
    if cid in _RENOMEACOES_NOME:
        return _RENOMEACOES_NOME[cid]
    nome = (nome or "").strip()
    tecnico = nome == cid or (
        "." in nome and " " not in nome and
        (nome.rsplit(".", 1)[-1].lower() in _PAISES_SEG or
         "@" in nome))
    if tecnico:
        base = cid.split("@", 1)[0]
        partes = [p for p in base.split(".") if p]
        while partes and partes[-1].lower() in _PAISES_SEG:
            partes.pop()
        partes = [p for p in partes
                  if p.lower() not in _OPERADORAS_SEG
                  and p.lower() not in _QUALIDADE]
        nome = " ".join(partes).strip() or nome
    nome = re.sub(r"\s+(HD|SD|UHD|4K|FHD)(\s+\S{1,2})?\s*$", "",
                  nome, flags=re.I)
    nome = re.sub(r"[.\s]+(HD|SD|UHD|4K|FHD)\s*$", "", nome,
                  flags=re.I)
    # marcas e atribuições de empresa fora dos nomes de
    # exibição: sufixo de atribuição com by seguido de marca de
    # empresa sai, no padrão Paramount+ by Viacom para
    # Paramount+; marca de plataforma repetida no fim do nome
    # sai também, com o nome do canal mantido
    nome = re.sub(r"(?i)\s+by\s+[A-ZÀ-Þ][^|]*$", "", nome)
    nome = sem_marca_empresa(nome)
    _toks = nome.split()
    if len(_toks) >= 2 and _toks[-1].lower() == _toks[0].lower():
        nome = " ".join(_toks[:-1])
    # marca Pluto TV fora dos nomes de exibição em todas as
    # formas: início, meio e fim, com ou sem by, on ou x
    if "pluto" in (cid or "").lower() or re.search(
            r"(?i)pluto", nome):
        nome = re.sub(r"(?i)\bby\s+pluto\s*tv\b", " ", nome)
        nome = re.sub(r"(?i)\bby\s+pluto\b", " ", nome)
        nome = re.sub(r"(?i)\bon\s+pluto\s*tv\b", " ", nome)
        nome = re.sub(r"(?i)\bx\s+pluto\s*tv\b", " ", nome)
        nome = re.sub(r"(?i)\bpluto\s*tv\b", " ", nome)
        nome = re.sub(r"(?i)\bplutotv\b", " ", nome)
        nome = re.sub(r"(?i)\bpluto\b", " ", nome)
        nome = re.sub(r"(?i)plutotv(?=[A-Z])", "", nome)
        nome = re.sub(r"\s+", " ", nome).strip(" -|·")
    return nome.strip() or (cid or "")



def norm(s):
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = re.sub(r"\b(hd|sd|uhd|4k|fhd)\b", " ", s.lower())
    return re.sub(r"[^a-z0-9]", "", s)

def parse_ts(s):
    return s or ""

def reparar_stop(el):
    from datetime import datetime, timedelta
    ini = el.get("start") or ""
    fim = el.get("stop") or ""
    def _p(s):
        try:
            return datetime.strptime(s[:14], "%Y%m%d%H%M%S")
        except Exception:
            return None
    st, sp = _p(ini), _p(fim)
    if st is not None and (sp is None or sp <= st):
        novo = st + timedelta(minutes=30)
        sufixo = ini[14:] if len(ini) > 14 else " +0000"
        el.set("stop", novo.strftime("%Y%m%d%H%M%S") + sufixo)

def carregar_programas(path, canais_alvo=None):
    """cid -> [(start, stop, xml_bytes)]"""
    progs = defaultdict(list)
    with gzip.open(path, "rb") as f:
        for _ev, el in ET.iterparse(f, events=("end",)):
            if el.tag == "programme":
                reparar_stop(el)
                cid = el.get("channel")
                if canais_alvo is None or cid in canais_alvo:
                    progs[cid].append((el.get("start") or "",
                                       el.get("stop") or "",
                                       ET.tostring(el, encoding="utf-8")))
                el.clear()
            elif el.tag == "channel":
                el.clear()
    return progs

def mapear(oc, pool):
    """operadora cid -> base cid (exacto, depois norm único/preferido)."""
    bynorm = defaultdict(list)
    for c, n in pool.items():
        bynorm[norm(c)].append(c)
        bynorm[norm(n)].append(c)
    mapa = {}
    sem = []
    for c, n in oc.items():
        if c in pool:
            mapa[c] = c
            continue
        cand = []
        for chave in (norm(c), norm(n)):
            cand.extend(bynorm.get(chave, []))
        cand = sorted(set(cand), key=lambda x: (".HD." in x, len(x), x))
        if cand:
            mapa[c] = cand[0]
        else:
            sem.append(c)
    return mapa, sem

def sem_sobreposicao(candidatos, ocupados):
    saida = []
    intervalos = sorted(ocupados)
    for (s, e, xml) in candidatos:
        if any(s < e2 and s2 < e for (s2, e2) in intervalos):
            continue
        saida.append((s, e, xml))
        intervalos.append((s, e))
        intervalos.sort()
    return saida

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--epg", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--cores-pack", required=True)
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--relatorio", required=True)
    ap.add_argument("--branco-pack", default=os.path.join(bc.FINAL_DIR, "logos", "vodafone"))
    ap.add_argument("--fontes-cache", default=os.path.join(bc.FINAL_DIR, "fontes-cache"))
    ap.add_argument("--pluto-epg", default="",
                    help="epg-pluto.xml.gz já reescrito pela etapa "
                         "pluto-pastas, fonte dos nomes novos")
    args = ap.parse_args()

    canais, order = bc.ler_canais(args.epg)
    manifest = json.load(open(args.manifest, encoding="utf-8"))
    fontes = bc.Fontes(args.fontes_cache)
    pluto_ids = bc.conjunto_pluto(canais, order)
    # canais Pluto do ficheiro separado entram no conjunto,
    # para o ícone apontar para pluto-branco mesmo quando o
    # canal base traz outra pasta
    if getattr(args, "pluto_epg", None) and \
            os.path.exists(args.pluto_epg):
        _pc_u, _ = bc.ler_canais(args.pluto_epg)
        for _c in _pc_u:
            if _c in canais:
                pluto_ids.setdefault(
                    _c, _c.rsplit(".", 1)[-1])
    exacts, mapas = {}, {}
    for op in OPS_PT + OPS_BR:
        exacts[op], mapas[op] = bc.mapa_operadora(op)
    mapa_orig = bc.mapa_original()

    # conjuntos base sem entradas de operadora restauradas:
    # essas entradas são recriadas frescas a partir do
    # completo da operadora, com a base como referência
    pt_pool = {c: canais[c]["nome"] for c in order
               if c.endswith(".pt")
               and not c.endswith(".cor.pt")
               and not eh_entrada_operadora(c, canais)}
    br_pool = {c: canais[c]["nome"] for c in order
               if c.endswith(".br")
               and not eh_entrada_operadora(c, canais)}
    op_canais = {}
    op_mapa = {}
    op_sem = {}
    for op in OPS_PT:
        oc, _ = bc.ler_canais(caminho_completo(op))
        op_canais[op] = oc
        op_mapa[op], op_sem[op] = mapear(
            {c: i["nome"] for c, i in oc.items()}, pt_pool)
    for op in OPS_BR:
        oc, _ = bc.ler_canais(caminho_completo(op))
        op_canais[op] = oc
        op_mapa[op], op_sem[op] = mapear(
            {c: i["nome"] for c, i in oc.items()}, br_pool)
    for op in OPS_PT + OPS_BR:
        print(op, "mapeados", len(op_mapa[op]), "sem mapa", len(op_sem[op]), flush=True)

    # programas: base PT e BR, operadoras
    base_pt_progs = carregar_programas(args.epg, set(pt_pool) | set(br_pool))
    op_progs = {}
    for op in OPS_PT + OPS_BR:
        op_progs[op] = carregar_programas(caminho_completo(op))
        print(op, "programas", sum(len(v) for v in op_progs[op].values()), flush=True)

    # fontes brasileiras extra com resumos e títulos de
    # episódio reais: lima vivoplay (Box Kids e infantis) e
    # marcos mitv (ZooMoo, Boa Vontade TV, TV Cultura e
    # Band). Entram como dadores de resumos e preenchimento
    # dos principais brasileiros, com mapeamento por nome
    # normalizado para a base .br. Perante falha de
    # descarregamento, a fonte fica de fora sem parar a
    # construção.
    def _abrir_xml_extra(caminho):
        with open(caminho, "rb") as _f:
            _magia = _f.read(2)
        if _magia == b"\x1f\x8b":
            return gzip.open(caminho, "rb")
        return open(caminho, "rb")

    def _ler_canais_extra(caminho):
        _canais = {}
        with _abrir_xml_extra(caminho) as _f:
            for _ev, _el in ET.iterparse(_f, events=("end",)):
                if _el.tag == "channel":
                    _dn = _el.find("display-name")
                    _canais[_el.get("id")] = {
                        "nome": ((_dn.text or "").strip()
                                 if _dn is not None else "")}
                    _el.clear()
                elif _el.tag == "programme":
                    # fontes com canais e programas intercalados
                    # (mitv): continuar a ler canais até ao fim
                    _el.clear()
        return _canais

    def _carregar_programas_extra(caminho):
        _progs = defaultdict(list)
        with _abrir_xml_extra(caminho) as _f:
            for _ev, _el in ET.iterparse(_f, events=("end",)):
                if _el.tag == "programme":
                    reparar_stop(_el)
                    _progs[_el.get("channel")].append(
                        (_el.get("start") or "",
                         _el.get("stop") or "",
                         ET.tostring(_el, encoding="utf-8")))
                    _el.clear()
                elif _el.tag == "channel":
                    _el.clear()
        return _progs

    _FONTES_EXTRA_BR = {
        "vivoplay": "https://raw.githubusercontent.com/"
                    "limaalef/BrazilTVEPG/main/vivoplay.xml",
        "mitv": "https://github.com/marcoshimselfxd/"
                "EPG-Scrapper-BR/raw/main/epg_mitv.xml",
    }
    extra_br_progs = {}  # base cid -> [(start, stop, xml)]
    for _nome_extra, _url_extra in _FONTES_EXTRA_BR.items():
        try:
            import urllib.request as _urlreq
            os.makedirs(args.fontes_cache, exist_ok=True)
            _caminho_extra = os.path.join(
                args.fontes_cache, f"br-{_nome_extra}.xml")
            _req = _urlreq.Request(
                _url_extra, headers={"User-Agent": "Mozilla/5.0"})
            with _urlreq.urlopen(_req, timeout=180) as _resp:
                _dados = _resp.read()
            with open(_caminho_extra, "wb") as _f:
                _f.write(_dados)
            _oc_extra = _ler_canais_extra(_caminho_extra)
            _mapa_extra, _sem_extra = mapear(
                {c: i["nome"] for c, i in _oc_extra.items()},
                br_pool)
            _progs_extra = _carregar_programas_extra(
                _caminho_extra)
            for _ocid_extra, _bcid_extra in _mapa_extra.items():
                extra_br_progs.setdefault(
                    _bcid_extra, []).extend(
                        _progs_extra.get(_ocid_extra, []))
            print("fonte extra BR", _nome_extra, "mapeados",
                  len(_mapa_extra), "sem mapa",
                  len(_sem_extra), flush=True)
        except Exception as _e_extra: # noqa: BLE001
            print("fonte extra BR", _nome_extra, "falhou:",
                  _e_extra, flush=True)

    # operadoras dos países novos: canais e programas completos,
    # quando o ficheiro da execução existe
    paises_pendentes = {}
    paises_activos = {}
    for op, cfg in OPS_PAISES.items():
        caminho_op = caminho_completo(op)
        if not os.path.exists(caminho_op):
            paises_pendentes[op] = {
                "razao": "sem ficheiro completo da operadora nesta "
                         "execução",
                "predefinida": cfg["predefinida"],
                "forma": cfg["forma"]}
            continue
        oc, _ = bc.ler_canais(caminho_op)
        op_canais[op] = oc
        pool_pais = {c: canais[c]["nome"] for c in order
                     if c.endswith(cfg["sufixo"])
                     and not eh_entrada_operadora(c, canais)}
        op_mapa[op], op_sem[op] = mapear(
            {c: i["nome"] for c, i in oc.items()}, pool_pais)
        op_progs[op] = carregar_programas(caminho_op)
        print(op, "mapeados", len(op_mapa[op]), "sem mapa",
              len(op_sem[op]), flush=True)
        # decisão registada: entradas base brancas em todos
        # os países novos, com os desenhos white-logos
        # existentes e sem alterações; as entradas de
        # operadora a cores são adicionais, com
        # identificadores próprios, sem dependência de
        # operadora predefinida
        paises_activos[op] = cfg

    # canais novos (principais) a partir de operadoras sem mapa
    novos_canais = {} # cid -> {nome, url}
    novos_progs = defaultdict(list)
    contagens = Counter()
    faltas_logos = []
    # inverso base -> operadora cid
    inv = {op: {} for op in OPS_PT + OPS_BR}
    for op in OPS_PT + OPS_BR:
        for ocid, bcid in op_mapa[op].items():
            inv[op].setdefault(bcid, ocid)
    for op in paises_activos:
        inv[op] = {}
        for ocid, bcid in op_mapa[op].items():
            inv[op].setdefault(bcid, ocid)

    def logo_operadora_url(op, ocid):
        """Endereço do logótipo a cores da operadora, resolvido
        para ficheiro guardado na pasta da operadora perante
        existência (nome do ícone da guia da operadora, mapa
        exacto do resolvedor, identificador do canal e da
        base e ficheiro do manifesto). Perante ficheiro em
        falta em todas as vias, o endereço fica o do nome
        esperado e a falta regista-se para criação fora da
        construção diária."""
        info = op_canais[op].get(ocid, {})
        url = info.get("url") or ""
        ficheiro = url.rsplit("/", 1)[-1] if url else ocid + ".png"
        pack = os.path.join(os.path.dirname(args.cores_pack), op)
        candidatos = [ficheiro, ocid + ".png"]
        _cam = exacts.get(op, {}).get(ocid)
        if _cam:
            candidatos.append(os.path.basename(_cam))
        _base_l = op_mapa.get(op, {}).get(ocid)
        if _base_l:
            candidatos.append(_base_l + ".png")
            candidatos.append(bc.fname_for(_base_l, {}))
            _mf_l = (manifest.get(_base_l, {}) or {}).get(
                "ficheiro")
            if _mf_l:
                candidatos.append(_mf_l)
        candidatos.append(bc.fname_for(ocid, {}))
        for _fn_l in candidatos:
            if _fn_l and os.path.exists(
                    os.path.join(pack, _fn_l)):
                return RAW + op + "/" + _fn_l
        _falta_l = {
            "canal_id": _base_l or ocid,
            "nome_exibicao": info.get("nome") or ocid,
            "pacote": op,
            "pais": "PT" if op in OPS_PT else "BR",
            "ficheiro_esperado": ficheiro,
            "guia": "epg.xml.gz",
            "razao": "sem ficheiro a cores guardado na pasta "
                     "da operadora"}
        if not any(f.get("pacote") == op and
                   f.get("ficheiro_esperado") == ficheiro and
                   f.get("canal_id") == _falta_l["canal_id"]
                   for f in faltas_logos):
            faltas_logos.append(_falta_l)
        return RAW + op + "/" + ficheiro

    def base_de(op, ocid):
        if ocid in op_mapa[op]:
            return op_mapa[op][ocid]
        # canal novo: principal com o id da operadora
        sufixo = ".pt" if op in OPS_PT else ".br"
        base = ocid if ocid.endswith(sufixo) else ocid + sufixo
        if base not in canais and base not in novos_canais:
            nome = op_canais[op][ocid]["nome"]
            if op in OPS_PT:
                # principal portuguesa: logótipo branco convertido
                # do oficial a cores da operadora, para o pacote
                # vodafone (publicado com o EPG). Repetidos na pasta
                # Vodafone: com o mesmo hash do ficheiro com o nome
                # técnico original da fonte Vodafone, o endereço
                # fica o do original; com desenho diferente, o
                # ficheiro novo fica <nome>.pt.alt.png.
                # Desenho final: leitura apenas. Sem conversão nem
                # criação: ficheiro branco guardado, ou ficheiro
                # principal guardado do mesmo canal, ou endereço
                # do ficheiro guardado da operadora.
                caminho = exacts[op].get(ocid)
                destino = os.path.join(args.branco_pack, base + ".png")
                ocid_vdf = inv["vodafone"].get(base)
                principal = (ocid_vdf + ".png") if ocid_vdf else None
                caminho_principal = (os.path.join(
                    args.branco_pack, principal) if principal else None)
                _sem_q_pt = ficheiro_sem_qualidade(base + ".png")
                _wl_pt = os.path.join(
                    os.path.dirname(args.branco_pack),
                    "white-logos", _sem_q_pt)
                if os.path.exists(destino):
                    url = RAW + "vodafone/" + base + ".png"
                elif caminho_principal and os.path.exists(
                        caminho_principal):
                    url = RAW + "vodafone/" + principal
                elif _sem_q_pt != base + ".png" and os.path.exists(
                        os.path.join(args.branco_pack, _sem_q_pt)):
                    url = RAW + "vodafone/" + _sem_q_pt
                elif _sem_q_pt != base + ".png" and os.path.exists(
                        _wl_pt):
                    url = RAW + "white-logos/" + _sem_q_pt
                elif caminho:
                    url = logo_operadora_url(op, ocid)
                    faltas_logos.append({
                        "canal_id": base, "nome_exibicao": nome,
                        "pacote": "vodafone", "pais": "PT",
                        "ficheiro_esperado": base + ".png",
                        "guia": "epg.xml.gz",
                        "razao": "sem ficheiro branco guardado; "
                                 "endereço da operadora mantido"})
                else:
                    url = logo_operadora_url(op, ocid)
                novos_canais[base] = {"nome": nome, "url": url}
                contagens["principais_novos_pt"] += 1
            else:
                # principal brasileira: versão branca e
                # monocromática da Vivo (predefinição brasileira)
                caminho = exacts[op].get(ocid)
                ficheiro = bc.fname_for(base, {})
                vb_pack = os.path.join(os.path.dirname(args.cores_pack),
                                       "vivo-branco")
                destino = os.path.join(vb_pack, ficheiro)
                _wl_novo = os.path.join(
                    os.path.dirname(args.cores_pack),
                    "white-logos", ficheiro)
                _sem_q_br = ficheiro_sem_qualidade(ficheiro)
                if os.path.exists(destino):
                    url = RAW + "vivo-branco/" + ficheiro
                elif os.path.exists(_wl_novo):
                    url = RAW + "white-logos/" + ficheiro
                elif _sem_q_br != ficheiro and os.path.exists(
                        os.path.join(vb_pack, _sem_q_br)):
                    # branco guardado do mesmo canal sem o
                    # segmento de qualidade (Syfy.HD.br usa
                    # Syfy.br.png): a entrada principal nunca
                    # fica com o logótipo a cores da operadora
                    url = RAW + "vivo-branco/" + _sem_q_br
                elif _sem_q_br != ficheiro and os.path.exists(
                        os.path.join(
                            os.path.dirname(args.cores_pack),
                            "white-logos", _sem_q_br)):
                    url = RAW + "white-logos/" + _sem_q_br
                else:
                    url = logo_operadora_url(op, ocid)
                    faltas_logos.append({
                        "canal_id": base, "nome_exibicao": nome,
                        "pacote": "vivo-branco", "pais": "BR",
                        "ficheiro_esperado": ficheiro,
                        "guia": "epg.xml.gz",
                        "razao": "sem ficheiro branco Vivo guardado; "
                                 "endereço da operadora mantido"})
                novos_canais[base] = {"nome": nome, "url": url}
                contagens["principais_novos_br"] += 1
            novos_progs[base] = list(op_progs[op].get(ocid, []))
        return base

    # entradas de operadora (a predefinida é a entrada base:
    # Vodafone em Portugal, Vivo no Brasil)
    entradas_op = {} # novo cid -> {nome, url, op, base}

    def _cobertura_desc(progs):
        total = len(progs)
        if not total:
            return (0, 0)
        com = 0
        for (_s, _e, _xml) in progs:
            try:
                _el = ET.fromstring(_xml)
            except ET.ParseError:
                continue
            if any((d.text or "").strip()
                   for d in _el.findall("desc")):
                com += 1
        return (com, total)

    for op in ("nos", "digi", "claro", "oi", "sky"):
        sufixo = ".pt" if op in OPS_PT else ".br"
        for ocid in op_canais[op]:
            base = base_de(op, ocid)
            novo_id = base[: -len(sufixo)] + f".{op}" + sufixo
            if novo_id in entradas_op:
                # variantes da mesma operadora para a mesma
                # base: os programas da entrada vêm da
                # variante com mais resumos no candidato
                # completo da operadora; identificador,
                # nome e logótipo ficam os da primeira.
                # Vale para Portugal e para o Brasil: as
                # entradas .claro.br, .oi.br e .sky.br levam
                # os programas do candidato de operadora
                # brasileiro rico, com o mapeamento
                # .br para .operadora.br.
                _actual = entradas_op[novo_id]
                _com_a, _tot_a = _cobertura_desc(
                    op_progs[op].get(_actual["ocid"], []))
                _com_n, _tot_n = _cobertura_desc(
                    op_progs[op].get(ocid, []))
                _frac_a = _com_a / _tot_a if _tot_a else 0
                _frac_n = _com_n / _tot_n if _tot_n else 0
                if (_frac_n, _com_n) > (_frac_a, _com_a):
                    _actual["ocid"] = ocid
                    contagens[
                        "variante_rica_pt" if op in OPS_PT
                        else "variante_rica_br"] += 1
                continue
            # identificador pré-existente em canais é entrada
            # restaurada: o registo fresco substitui os
            # programas restaurados, com marcação para não
            # duplicar o canal em todos_canais nem escrever
            # os programas restaurados na passagem base
            preexistente = novo_id in canais
            nome_base = (canais.get(base) or novos_canais.get(base) or
                         {"nome": op_canais[op][ocid]["nome"]})["nome"]
            # Correcção: nome de exibição só
            # com o nome do canal; a operadora fica apenas no
            # identificador técnico e no ficheiro de logótipo.
            entradas_op[novo_id] = {
                "nome": nome_base,
                "url": logo_operadora_url(op, ocid),
                "op": op, "base": base, "ocid": ocid,
                "preexistente": preexistente}
            contagens[f"entradas_{op}"] += 1
            if preexistente:
                contagens["entradas_preexistentes"] += 1

    # Entradas genéricas dos países novos: identificador
    # técnico base.<slug><sufixo>, logótipo a cores próprio da
    # pasta da operadora, nome de exibição só com o nome do
    # canal. Decisão registada: a entrada base de todos os
    # países é a branca, com os desenhos white-logos
    # existentes e sem alterações; nenhuma operadora é a
    # entrada base, e todas as entradas de operadora a cores
    # são adicionais.
    for op, cfg in paises_activos.items():
        sufixo = cfg["sufixo"]
        for ocid in op_canais[op]:
            base = op_mapa[op].get(ocid)
            if not base:
                continue
            novo_id = base[: -len(sufixo)] + f".{op}" + sufixo \
                if base.endswith(sufixo) else base + f".{op}"
            if novo_id in entradas_op:
                continue
            # mesmo registo fresco perante identificador
            # pré-existente, com a mesma marcação de não
            # duplicação das entradas portuguesas e
            # brasileiras
            preexistente = novo_id in canais
            entradas_op[novo_id] = {
                "nome": canais[base]["nome"],
                "url": logo_operadora_url(op, ocid),
                "op": op, "base": base, "ocid": ocid,
                "preexistente": preexistente}
            contagens[f"entradas_{op}"] += 1
            if preexistente:
                contagens["entradas_preexistentes"] += 1

    # SIC Replay e SIC Alta Definição: canais NOS sem entrada na
    # grelha NOS recolhida. Por decisão, a predefinida branca é a versão Vodafone
    # aprovada e a versão a cores fica nesta entrada NOS, com
    # identificador técnico .NOS.pt, nome de exibição sem
    # operadora e programação da entrada base.
    # A versão a cores destes dois canais é a entrada (Cor PT)
    # criada depois por sic_opto.py; não nasce terceira versão.
    sic_nos = {}
    # os logótipos a cores destas entradas vivem na pasta
    # pública logos/nos; só se cria perante ficheiro em falta
    nos_pack = os.path.join(os.path.dirname(args.branco_pack), "nos")
    for base, ficheiro_nos in sic_nos.items():
        if base not in canais:
            continue
        novo_id = base[:-len(".pt")] + ".NOS.pt"
        if novo_id in entradas_op:
            continue
        # entrada SIC restaurada com .NOS.pt: registo fresco
        # com programas_base mantido, sem duplicação do canal
        # nem dos programas restaurados
        preexistente_sic = novo_id in canais
        destino_nos = os.path.join(nos_pack, ficheiro_nos)
        if os.path.exists(destino_nos):
            url_nos = RAW + "nos/" + ficheiro_nos
        else:
            url_nos = ""
            faltas_logos.append({
                "canal_id": novo_id,
                "nome_exibicao": canais[base]["nome"],
                "pacote": "nos", "pais": "PT",
                "ficheiro_esperado": ficheiro_nos,
                "guia": "epg.xml.gz",
                "razao": "ficheiro em falta na pasta"})
        entradas_op[novo_id] = {
            "nome": canais[base]["nome"],
            "url": url_nos,
            "op": "nos", "base": base, "ocid": base,
            "programas_base": True,
            "preexistente": preexistente_sic}
        contagens["entradas_nos"] += 1
        contagens["entradas_nos_sic"] += 1
        if preexistente_sic:
            contagens["entradas_preexistentes"] += 1

    # programação principal PT com prioridade Vodafone
    pt_main_progs = {}
    fonte_pt = Counter()
    for bcid in pt_pool:
        progs = []
        ocupados = []
        ocid_v = inv["vodafone"].get(bcid)
        if ocid_v:
            progs = list(op_progs["vodafone"].get(ocid_v, []))
            ocupados = [(s, e) for (s, e, _x) in progs]
            fonte_pt["vodafone"] += 1
        # preenchimento com a base sem sobreposição
        resto = sem_sobreposicao(base_pt_progs.get(bcid, []), ocupados)
        if resto and ocid_v:
            fonte_pt["vodafone_com_preenchimento"] += 1
        elif not ocid_v:
            fonte_pt["sem_vodafone_base"] += 1
        progs = sorted(progs + resto)
        # preenchimento adicional pelos candidatos completos
        # NOS e DIGI mapeados para a mesma base, sem
        # sobreposição: o principal português prefere a
        # fonte com programas e resumos reais
        ocupados = [(s, e) for (s, e, _x) in progs]
        for _op_pt in ("nos", "digi"):
            _ocid_pt = inv[_op_pt].get(bcid)
            if not _ocid_pt:
                continue
            _resto_pt = sem_sobreposicao(
                op_progs[_op_pt].get(_ocid_pt, []), ocupados)
            if _resto_pt:
                progs = sorted(progs + _resto_pt)
                ocupados = [(s, e) for (s, e, _x) in progs]
                fonte_pt[f"preenchimento_{_op_pt}"] += 1
        # sem sobreposições finais
        limpos = []
        occ = []
        for (s, e, xml) in progs:
            if any(s < e2 and s2 < e for (s2, e2) in occ):
                continue
            limpos.append((s, e, xml))
            occ.append((s, e))
        pt_main_progs[bcid] = limpos
    print("fontes PT principais:", dict(fonte_pt), flush=True)

    # programação principal BR com prioridade Vivo (predefinição)
    br_main_progs = {}
    fonte_br = Counter()
    for bcid in br_pool:
        progs = []
        ocupados = []
        ocid_v = inv["vivo"].get(bcid)
        if ocid_v:
            progs = list(op_progs["vivo"].get(ocid_v, []))
            ocupados = [(s, e) for (s, e, _x) in progs]
            fonte_br["vivo"] += 1
        resto = sem_sobreposicao(base_pt_progs.get(bcid, []), ocupados)
        if resto and ocid_v:
            fonte_br["vivo_com_preenchimento"] += 1
        elif not ocid_v:
            fonte_br["sem_vivo_base"] += 1
        progs = sorted(progs + resto)
        # preenchimento adicional pelos candidatos completos
        # Claro, Oi e Sky mapeados para a mesma base, sem
        # sobreposição, e pelas fontes brasileiras extra
        # vivoplay e mitv: o principal brasileiro prefere a
        # fonte com programas e resumos reais, como o
        # principal português com NOS e DIGI
        ocupados = [(s, e) for (s, e, _x) in progs]
        for _op_br in ("claro", "oi", "sky"):
            _ocid_br = inv[_op_br].get(bcid)
            if not _ocid_br:
                continue
            _resto_br = sem_sobreposicao(
                op_progs[_op_br].get(_ocid_br, []), ocupados)
            if _resto_br:
                progs = sorted(progs + _resto_br)
                ocupados = [(s, e) for (s, e, _x) in progs]
                fonte_br[f"preenchimento_{_op_br}"] += 1
        _resto_extra = sem_sobreposicao(
            extra_br_progs.get(bcid, []), ocupados)
        if _resto_extra:
            progs = sorted(progs + _resto_extra)
            ocupados = [(s, e) for (s, e, _x) in progs]
            fonte_br["preenchimento_extra"] += 1
        limpos = []
        occ = []
        for (s, e, xml) in progs:
            if any(s < e2 and s2 < e for (s2, e2) in occ):
                continue
            limpos.append((s, e, xml))
            occ.append((s, e))
        br_main_progs[bcid] = limpos
    print("fontes BR principais:", dict(fonte_br), flush=True)

    # programação das entradas base dos países novos: fica a
    # programação base, sem prioridade de operadora; as
    # entradas de operadora a cores levam a programação
    # completa da própria operadora
    pais_main_progs = {}
    pools_activos = set()

    # ícones dos canais principais e restantes países
    def fonte_url(cid):
        v = manifest.get(cid, {})
        url = v.get("fonte") or ""
        if url.startswith("http"):
            return url
        canon = v.get("canonico")
        if canon:
            u2 = manifest.get(canon, {}).get("fonte") or ""
            if u2.startswith("http"):
                return u2
        return None

    def oficial_cor(cid, nome):
        # Leitura apenas: endereço do ficheiro guardado no pacote
        # original perante existência; sem criação nem conversão.
        caminho = bc.procurar(mapa_orig, cid, nome)
        if caminho:
            return RAW + "original/" + os.path.basename(caminho), \
                "cores-original"
        raise ValueError("sem ficheiro guardado no pacote original")

    used = {}
    icones = {}
    origens = Counter()
    falhas = []
    # Sem pré-recolha nem descarregamento: a construção diária lê
    # apenas os ficheiros guardados nas pastas.
    vivo_branco_pack = os.path.join(os.path.dirname(args.cores_pack),
                                    "vivo-branco")

    def vivo_branco(cid, nome):
        """Endereço do branco Vivo guardado. Perante ficheiro em
        falta levanta ValueError e o chamador mantém o endereço
        actual do canal, com a falta registada: nenhuma conversão
        é feita na construção diária."""
        ficheiro = bc.fname_for(cid, {})
        destino = os.path.join(vivo_branco_pack, ficheiro)
        if os.path.exists(destino):
            return RAW + "vivo-branco/" + ficheiro, \
                "vivo-branco-existente"
        # ficheiro do manifesto guardado em vivo-branco ou em
        # white-logos: branco guardado do mesmo canal, sem
        # conversão nem criação na construção diária
        _mf = (manifest.get(cid, {}) or {}).get("ficheiro") or ""
        _cands = (_mf, ficheiro,
                  ficheiro_sem_qualidade(_mf),
                  ficheiro_sem_qualidade(ficheiro))
        for _cand in _cands:
            if _cand and os.path.exists(
                    os.path.join(vivo_branco_pack, _cand)):
                return RAW + "vivo-branco/" + _cand, \
                    "vivo-branco-manifesto"
        _wl_pack = os.path.join(os.path.dirname(args.cores_pack),
                                "white-logos")
        for _cand in _cands:
            if _cand and os.path.exists(
                    os.path.join(_wl_pack, _cand)):
                return RAW + "white-logos/" + _cand, \
                    "branco-white-logos-guardado"
        faltas_logos.append({
            "canal_id": cid, "nome_exibicao": nome,
            "pacote": "vivo-branco", "pais": "BR",
            "ficheiro_esperado": ficheiro, "guia": "epg.xml.gz",
            "razao": "ficheiro em falta na pasta"})
        raise ValueError("sem ficheiro branco Vivo guardado")

    # Nomes dos ficheiros Pluto TV pelo nome do canal e código do
    # país: no EPG único, os ícones
    # Pluto apontam para logos/pluto-branco com os nomes novos. A
    # fonte dos nomes é o epg-pluto.xml.gz reescrito pela etapa
    # pluto-pastas; sem ele, os nomes derivam do agrupamento por
    # ficheiro antigo com a mesma função de pluto_nomes.py.
    _novo_pluto = {}
    if args.pluto_epg and os.path.exists(args.pluto_epg):
        _pc, _po = bc.ler_canais(args.pluto_epg)
        for _cid, _info in _pc.items():
            _u = _info.get("url") or ""
            if "/logos/pluto-branco/" in _u and _u.endswith(".png"):
                _novo_pluto[_cid] = _u.rsplit("/", 1)[-1]
    _grupos_pluto = defaultdict(list)
    _ficheiro_pluto = {}
    for cid in pluto_ids:
        if cid in _novo_pluto:
            continue
        _url = canais[cid].get("url") or ""
        _fn = _url.rsplit("/", 1)[-1] if _url.endswith(".png") else cid + ".png"
        _ficheiro_pluto[cid] = _fn
        _grupos_pluto[_fn].append((cid, canais[cid]["nome"]))
    _mapa_pluto = pluto_mapa_nomes(dict(_grupos_pluto)) if _grupos_pluto else {}
    for cid, _fn in _ficheiro_pluto.items():
        _novo_pluto[cid] = _mapa_pluto[_fn]

    def icone_operadora(cid):
        """Canais base com sufixo de operadora no identificador
        (ex.: SIC.nos.pt, SIC.Replay.NOS.pt) são entradas de
        operadora: logótipo a cores da operadora, não o branco
        Vodafone da entrada principal. O sufixo reconhece-se
        sem distinção de maiúsculas, com a mesma expressão da
        guarda de verificação."""
        _m_op = re.search(
            r"\.(nos|digi|claro|oi|sky)\.(pt|br)$", cid,
            re.IGNORECASE)
        if not _m_op:
            return None
        op = _m_op.group(1).lower()
        sufixo = "." + _m_op.group(2).lower()
        base = cid[: -len(_m_op.group(0))] + sufixo
        if base not in canais:
            # base com a grafia do sufixo do identificador
            base_alt = cid[: -len(_m_op.group(0))] + "." + \
                _m_op.group(2)
            if base_alt in canais:
                base = base_alt
            else:
                return None  # canal com nome da operadora
        if op == "nos" and base in sic_nos:
            return RAW + "nos/" + sic_nos[base]
        ocid = inv.get(op, {}).get(base)
        if ocid:
            return logo_operadora_url(op, ocid)
        return RAW + op + "/" + base + ".png"

    for cid in order:
        nome = canais[cid]["nome"]
        if cid in pluto_ids:
            icones[cid] = RAW + "pluto-branco/" + _novo_pluto[cid]
            origens["branco-pluto"] += 1
            continue
        _op_url = icone_operadora(cid)
        if _op_url:
            icones[cid] = _op_url
            origens["cores-operadora-base"] += 1
            continue
        if cid.endswith(".pt"):
            icones[cid] = canais[cid]["url"]
            origens["branco-vodafone-pt"] += 1
            continue
        if cid.endswith(".br"):
            try:
                url, origem = vivo_branco(cid, nome)
                icones[cid] = url
                origens[origem] += 1
            except Exception as e: # noqa: BLE001
                falhas.append([cid, f"{type(e).__name__}: {e}"[:160]])
                icones[cid] = canais[cid]["url"]
                origens["branco-sem-fonte-vivo"] += 1
            continue
        # restantes países: entrada base branca com os
        # desenhos white-logos existentes, sem alterações
        _url_b = canais[cid]["url"] or ""
        _fn_b = _url_b.rsplit("/", 1)[-1] if _url_b else cid + ".png"
        _wl = os.path.join(os.path.dirname(args.branco_pack),
                           "white-logos", _fn_b)
        if "/white-logos/" in _url_b or os.path.exists(_wl):
            icones[cid] = RAW + "white-logos/" + _fn_b
        else:
            icones[cid] = _url_b
        origens["branco-base"] += 1

    # escrita
    todos_canais = []
    _pos_canal = {}
    for cid in order:
        _pos_canal[cid] = len(todos_canais)
        todos_canais.append((cid, canais[cid]["nome"], icones[cid]))
    for cid, info in novos_canais.items():
        if cid not in _pos_canal:
            _pos_canal[cid] = len(todos_canais)
            todos_canais.append((cid, info["nome"], info["url"]))
    for cid, info in entradas_op.items():
        if info.get("preexistente") and cid in _pos_canal:
            # canal já presente pela entrada restaurada:
            # fica uma só entrada, com nome e logótipo
            # frescos da operadora
            todos_canais[_pos_canal[cid]] = (
                cid, info["nome"], info["url"])
        elif cid not in _pos_canal:
            _pos_canal[cid] = len(todos_canais)
            todos_canais.append((cid, info["nome"], info["url"]))

    def xml_canal(cid, nome, url):
        el = ET.Element("channel", {"id": cid})
        dn = ET.SubElement(el, "display-name")
        dn.text = limpar_nome_exibicao(cid, nome)
        if url:
            ic = ET.SubElement(el, "icon", {"src": url})
        return ET.tostring(el, encoding="utf-8")

    def _sem_espacos(el):
        for _e in el.iter():
            if _e.tail and not _e.tail.strip():
                _e.tail = None
        el.tail = None
        return el

    # programas portugueses e brasileiros: só os
    # elementos que o TiviMate mostra, title, sub-title,
    # desc, category, episode-num, date e rating; icon
    # de programa e restantes elementos sem uso saem. O
    # icon do canal fica, escrito em xml_canal.
    _ELEMENTOS_TIVIMATE = {"title", "sub-title", "desc",
                           "category", "episode-num",
                           "date", "rating"}

    def xml_prog(xml_bytes, novo_cid=None):
        el = ET.fromstring(xml_bytes)
        if novo_cid is not None:
            el.set("channel", novo_cid)
        # _fundir_unico fica definido abaixo, antes da
        # escrita: preenche o resumo em falta a partir de
        # entrada equivalente do mesmo canal
        _fundir_unico(el, novo_cid or el.get("channel"))
        _cid_final = novo_cid or el.get("channel") or ""
        if _cid_final.endswith((".pt", ".br")):
            for _filho in list(el):
                if _filho.tag not in _ELEMENTOS_TIVIMATE:
                    el.remove(_filho)
        return ET.tostring(_sem_espacos(el), encoding="utf-8")

    # Fusão de segurança na escrita das entradas de
    # operadora: programa da operadora sem resumo procura
    # na entrada base, em pt_main_progs ou br_main_progs, o
    # mesmo início e título normalizado, ou o mesmo início
    # e fim, e copia o resumo e as categorias e créditos
    # em falta, sem alterar horário, título nem canal.
    _indice_base_cache = {}

    def _titulos_norm(el):
        return {norm(t.text or "") for t in el.findall("title")
                if (t.text or "").strip()}

    def _instante_base(txt):
        # instante de início com conversão de fuso: fontes
        # brasileiras extra escrevem -0300 e os candidatos
        # de operadora +0000; a correspondência de dadores
        # faz-se pelo instante, não pela cadeia crua
        from datetime import datetime as _dt_b
        from datetime import timezone as _tz_b
        txt = (txt or "").strip()
        if not txt:
            return None
        try:
            return int(_dt_b.strptime(
                txt, "%Y%m%d%H%M%S %z").timestamp())
        except Exception:
            pass
        try:
            return int(_dt_b.strptime(
                txt[:14], "%Y%m%d%H%M%S").replace(
                    tzinfo=_tz_b.utc).timestamp())
        except Exception:
            return None

    def _chave_inicio(el):
        instante = _instante_base(el.get("start"))
        if instante is not None:
            return instante
        return el.get("start") or ""

    def _indice_base(base):
        if base in _indice_base_cache:
            return _indice_base_cache[base]
        if base.endswith(".pt"):
            fonte = list(pt_main_progs.get(base, []))
            # candidatos completos das operadoras
            # portuguesas mapeados para a mesma base entram
            # no índice de dadores de resumos: as entradas
            # NOS e DIGI e o principal português recebem
            # resumos reais do ficheiro de operadora rico
            for _op_pt in OPS_PT:
                _ocid_pt = inv[_op_pt].get(base)
                if _ocid_pt:
                    fonte.extend(
                        op_progs[_op_pt].get(_ocid_pt, []))
        elif base.endswith(".br"):
            fonte = list(br_main_progs.get(base, []))
            # candidatos completos das operadoras
            # brasileiras mapeados para a mesma base e
            # fontes extra vivoplay e mitv entram no
            # índice de dadores: as entradas .claro.br,
            # .oi.br e .sky.br e o principal brasileiro
            # recebem resumos, categorias e títulos de
            # episódio reais do candidato de operadora
            # rico, com o texto inteiro
            for _op_br in OPS_BR:
                _ocid_br = inv[_op_br].get(base)
                if _ocid_br:
                    fonte.extend(
                        op_progs[_op_br].get(_ocid_br, []))
            fonte.extend(extra_br_progs.get(base, []))
        else:
            fonte = []
        por_inicio = defaultdict(list)
        for (_s, _e, _xml) in fonte:
            try:
                _el = ET.fromstring(_xml)
            except ET.ParseError:
                continue
            por_inicio[_chave_inicio(_el)].append(
                (_el.get("stop") or "", _titulos_norm(_el), _el))
        _indice_base_cache[base] = por_inicio
        return por_inicio

    def _sem_resumo(el):
        descs = el.findall("desc")
        return not descs or all(
            not (d.text or "").strip() for d in descs)

    def _pos_apos_titulos(el):
        pos = 0
        for i, filho in enumerate(list(el)):
            if filho.tag in ("title", "sub-title"):
                pos = i + 1
        return pos

    def fundir_resumo(xml_bytes, base):
        """Cópia de resumo, categorias e créditos em falta
        a partir do programa correspondente da entrada
        base. Resumo cortado que é prefixo estrito do
        resumo dador da mesma língua fica substituído
        pelo texto inteiro do dador. Sub-título e número
        de episódio em falta copiam-se do dador, com os
        títulos de episódio reais das fontes ricas.
        Devolve (xml_bytes, fundido)."""
        try:
            el = ET.fromstring(xml_bytes)
        except ET.ParseError:
            return xml_bytes, False
        candidatos = _indice_base(base).get(
            _chave_inicio(el), [])
        if not candidatos:
            return xml_bytes, False
        titulos = _titulos_norm(el)
        fim = el.get("stop") or ""
        fim_instante = _instante_base(fim)
        correspondente = None
        for (_fim, _titulos, _el) in candidatos:
            if titulos and titulos & _titulos:
                correspondente = _el
                break
        if correspondente is None:
            for (_fim, _titulos, _el) in candidatos:
                if fim and (_fim == fim or
                            (fim_instante is not None and
                             _instante_base(_fim) ==
                             fim_instante)):
                    correspondente = _el
                    break
        if correspondente is None:
            return xml_bytes, False
        descs_base = [d for d in correspondente.findall("desc")
                      if (d.text or "").strip()]
        if not descs_base:
            return xml_bytes, False
        alterado = False
        if _sem_resumo(el):
            for d in el.findall("desc"):
                el.remove(d)
            pos = _pos_apos_titulos(el)
            for d in descs_base:
                el.insert(pos, copy.deepcopy(d))
                pos += 1
            alterado = True
        else:
            # texto inteiro em vez do corte: resumo actual
            # prefixo estrito do dador da mesma língua sai
            # e entra o resumo completo do dador
            pos = _pos_apos_titulos(el)
            for d in list(el.findall("desc")):
                texto = (d.text or "").strip()
                if not texto:
                    continue
                for d_base in descs_base:
                    texto_base = (d_base.text or "").strip()
                    if (d_base.get("lang") or "") == \
                            (d.get("lang") or "") and \
                            len(texto_base) > len(texto) and \
                            texto_base.startswith(texto):
                        idx = list(el).index(d)
                        el.remove(d)
                        el.insert(idx, copy.deepcopy(d_base))
                        alterado = True
                        break
            pos = _pos_apos_titulos(el)
            for d in el.findall("desc"):
                pos = list(el).index(d) + 1
        # títulos de episódio reais: sub-título e número
        # de episódio em falta vêm do dador
        for _tag_ep in ("sub-title", "episode-num"):
            if el.find(_tag_ep) is None:
                _ep_base = correspondente.find(_tag_ep)
                if _ep_base is not None and \
                        (_ep_base.text or "").strip():
                    el.insert(pos, copy.deepcopy(_ep_base))
                    pos += 1
                    alterado = True
        cats_existentes = {
            ((c.text or "").strip(), c.get("lang") or "")
            for c in el.findall("category")}
        for c in correspondente.findall("category"):
            chave = ((c.text or "").strip(),
                     c.get("lang") or "")
            if chave not in cats_existentes:
                el.insert(pos, copy.deepcopy(c))
                pos += 1
                cats_existentes.add(chave)
                alterado = True
        creditos_base = correspondente.find("credits")
        if creditos_base is not None:
            creditos = el.find("credits")
            if creditos is None:
                el.insert(pos, copy.deepcopy(creditos_base))
                alterado = True
            else:
                existentes = {
                    (f.tag, (f.text or "").strip())
                    for f in list(creditos)}
                for f in list(creditos_base):
                    chave = (f.tag, (f.text or "").strip())
                    if chave not in existentes:
                        creditos.append(copy.deepcopy(f))
                        existentes.add(chave)
                        alterado = True
        if not alterado:
            return xml_bytes, False
        return ET.tostring(el, encoding="utf-8"), True

    # Fusão de resumos entre entradas equivalentes do mesmo
    # canal no EPG único, em todos os países: entradas
    # duplicadas do mesmo canal (base, numeradas de grelha e
    # de operadora) partilham o resumo do programa
    # correspondente. Equivalência por chave principal de
    # identificador e por entrada de operadora ligada à
    # base; candidatas por nome e por tronco sem número
    # final só ficam equivalentes com programas partilhados
    # verificados. Correspondência verificada programa a
    # programa: mesmo grupo de canal equivalente, título
    # normalizado igual e instante de início igual com
    # conversão de fuso; perante vários dadores, prefere-se
    # o de fim igual e resumo mais longo. A versão sem
    # resumo recebe a cópia do resumo da versão enriquecida,
    # sem texto inventado e sem alterar horários, títulos
    # nem canais. Casos provados: Sky.Uno.+..it recebe de
    # Sky.Uno.+.it e Rai1.it recebe de Rai.1.HD..101.it nos
    # boletins sem resumo da entrada base.
    from datetime import datetime as _dt_fusao
    from datetime import timezone as _tz_fusao

    _OPS_SEG_FUSAO = _OPERADORAS_SEG | set(OPS_PAISES) | {
        "nos", "digi", "vivo", "claro", "oi", "sky",
        "vodafone"}
    _DESC_SEM_VALOR = {
        "seminformacao", "semdescricao", "nodescription",
        "noinformationavailable", "informacaonaodisponibilizada"}

    def _pais_cid(cid):
        partes = (cid or "").split("@", 1)[0].split(".")
        if partes and partes[-1].lower() in _PAISES_SEG:
            return partes[-1].lower()
        return ""

    def _segmentos_id(cid):
        partes = [p for p in (cid or "").split("@", 1)[0].split(".")
                  if p]
        while partes and partes[-1].lower() in _PAISES_SEG:
            partes.pop()
        return [p for p in partes
                if p.lower() not in _QUALIDADE
                and p.lower() not in _OPS_SEG_FUSAO]

    def _juntar_segmentos(partes):
        return "".join(
            re.sub(r"[^a-z0-9+]", "", p.lower()) for p in partes)

    def _chave_id(cid):
        # chave principal: números mantidos; segmentos
        # vazios, qualidade, operadora e país fora. Igualdade
        # nesta chave é o mesmo canal com outra grafia de
        # identificador, como Sky.Uno.+..it e Sky.Uno.+.it
        return _juntar_segmentos(_segmentos_id(cid))

    def _chave_id_tronco(cid):
        # chave candidata: número final fora, para
        # Rai.1.HD..101.it candidatar-se a Rai1.it. Só vira
        # equivalência com verificação de programas
        # partilhados, para TNT Sports 1 e TNT Sports 2 e
        # Sky Sport 251 e Sky Sport 252 ficarem distintos
        partes = _segmentos_id(cid)
        if len(partes) >= 2 and partes[-1].isdigit():
            partes = partes[:-1]
        return _juntar_segmentos(partes)

    def _chave_nome(cid, nome):
        # nome cru normalizado, sem retirar marcas de
        # empresa: São Paulo/SP AMC e São Paulo/SP Band
        # ficam distintos. O sinal + distingue o canal
        # desfasado (Sky Uno +) do directo (Sky Uno)
        chave = norm(nome)
        if "+" in (nome or "") or "+" in (cid or ""):
            chave += "+"
        return chave

    def _chave_nome_tronco(cid, nome):
        # nome candidato sem o número final, para
        # Rai 1 HD 101 candidatar-se a Rai1
        tokens = [t for t in re.split(
            r"[^A-Za-zÀ-ÿ0-9+]+", nome or "") if t]
        if len(tokens) >= 2 and tokens[-1].isdigit():
            tokens = tokens[:-1]
        chave = norm(" ".join(tokens))
        if "+" in (nome or "") or "+" in (cid or ""):
            chave += "+"
        return chave

    def _raiz_em(pai, cid):
        pai.setdefault(cid, cid)
        raiz = cid
        while pai[raiz] != raiz:
            raiz = pai[raiz]
        while pai[cid] != raiz:
            pai[cid], cid = raiz, pai[cid]
        return raiz

    def _unir_em(pai, a, b):
        ra, rb = _raiz_em(pai, a), _raiz_em(pai, b)
        if ra != rb:
            pai[max(ra, rb)] = min(ra, rb)

    _pai_fusao = {}
    _pai_cand = {}

    def _unir_fusao(a, b):
        _unir_em(_pai_fusao, a, b)
        _unir_em(_pai_cand, a, b)

    _nomes_fusao = {}
    for _cid, _nome, _url in todos_canais:
        _nomes_fusao[_cid] = _nome
    _por_chave_id = defaultdict(list)
    _por_chave_cand = defaultdict(list)
    for _cid, _nome in _nomes_fusao.items():
        _pais = _pais_cid(_cid)
        _kid = _chave_id(_cid)
        if _kid:
            _por_chave_id[(_pais, _kid)].append(_cid)
        for _chave in ((_pais, "nome",
                        _chave_nome(_cid, _nome)),
                       (_pais, "tronco-id",
                        _chave_id_tronco(_cid)),
                       (_pais, "tronco-nome",
                        _chave_nome_tronco(_cid, _nome))):
            if _chave[2]:
                _por_chave_cand[_chave].append(_cid)
    for _cids in _por_chave_id.values():
        for _cid in _cids[1:]:
            _unir_fusao(_cids[0], _cid)
    for _novo_id, _info in entradas_op.items():
        if _info.get("base") in _nomes_fusao:
            _unir_fusao(_novo_id, _info["base"])
    for _cids in _por_chave_cand.values():
        for _cid in _cids[1:]:
            _unir_em(_pai_cand, _cids[0], _cid)
    _componentes_cand = defaultdict(list)
    for _cid in _nomes_fusao:
        _componentes_cand[_raiz_em(_pai_cand, _cid)].append(_cid)
    _candidatos = {c for v in _componentes_cand.values()
                   if len(v) >= 2 for c in v}

    def _instante_fusao(txt):
        txt = (txt or "").strip()
        if not txt:
            return None
        try:
            return int(_dt_fusao.strptime(
                txt, "%Y%m%d%H%M%S %z").timestamp())
        except Exception:
            pass
        try:
            return int(_dt_fusao.strptime(
                txt[:14], "%Y%m%d%H%M%S").replace(
                    tzinfo=_tz_fusao.utc).timestamp())
        except Exception:
            return None

    def _titulo_norm_fusao(el):
        t = el.find("title")
        return norm(t.text or "") if t is not None else ""

    # (raiz, título normalizado, início) -> dadores
    # (fim, -comprimento, cid, [desc em bytes])
    _dadores = defaultdict(list)

    def _registar_dador(el, raiz, cid_dador):
        descs = [d for d in el.findall("desc")
                 if (d.text or "").strip()
                 and norm(d.text) not in _DESC_SEM_VALOR]
        if not descs:
            return
        titulo = _titulo_norm_fusao(el)
        inicio = _instante_fusao(el.get("start"))
        if not titulo or inicio is None:
            return
        fim = _instante_fusao(el.get("stop"))
        comp = sum(len((d.text or "").strip()) for d in descs)
        _dadores[(raiz, titulo, inicio)].append(
            (fim, -comp, cid_dador,
             [ET.tostring(d, encoding="utf-8") for d in descs]))

    def _registar_lista(progs, raiz, cid_dador):
        if raiz is None:
            return
        for (_s, _e, _xml) in progs:
            try:
                _el = ET.fromstring(_xml)
            except ET.ParseError:
                continue
            _registar_dador(_el, raiz, cid_dador)

    # verificação das candidatas: duas entradas candidatas
    # só ficam equivalentes com programas partilhados de
    # título normalizado e instante iguais em número e
    # proporção bastantes. Sem programas de um dos lados,
    # não há verificação e não há equivalência candidata
    _assinaturas = defaultdict(set)

    def _assinar_lista(progs, cid):
        if cid not in _candidatos:
            return
        for (_s, _e, _xml) in progs:
            try:
                _el = ET.fromstring(_xml)
            except ET.ParseError:
                continue
            _titulo = _titulo_norm_fusao(_el)
            _inicio = _instante_fusao(_el.get("start"))
            if _titulo and _inicio is not None:
                _assinaturas[cid].add((_titulo, _inicio))

    _base_candidatos = {}
    _alvo_cand = {c for c in _candidatos if c in canais}
    if _alvo_cand:
        _base_candidatos = carregar_programas(args.epg, _alvo_cand)
        for _cid, _progs in _base_candidatos.items():
            _assinar_lista(_progs, _cid)
    for _bcid, _progs in pt_main_progs.items():
        _assinar_lista(_progs, _bcid)
    for _bcid, _progs in br_main_progs.items():
        _assinar_lista(_progs, _bcid)
    for _cid, _progs in novos_progs.items():
        _assinar_lista(_progs, _cid)
    for _novo_id, _info in entradas_op.items():
        if _info.get("programas_base"):
            continue
        _assinar_lista(
            op_progs[_info["op"]].get(_info["ocid"], []), _novo_id)

    def _equivalentes_verificados(a, b, partilhados):
        menor = min(len(_assinaturas.get(a, ())),
                    len(_assinaturas.get(b, ())))
        if menor <= 0:
            return False
        if menor <= 2:
            # assinaturas mínimas: todos os programas
            # partilhados e pelo menos um título com
            # substância, para títulos genéricos sozinhos
            # não ligarem canais distintos; TG1 ao lado de
            # Che tempo fa continua a verificar Rai 1
            titulos = {t for (t, _i) in
                       _assinaturas[a] & _assinaturas[b]}
            return partilhados == menor and any(
                len(t) >= 5 for t in titulos)
        if menor < 12:
            return partilhados >= 2 and partilhados * 2 >= menor
        # limiar de 10%: RaiStoria.it e Rai.Storia..5054.it
        # partilham 21 de 148 programas (14%) com grelhas de
        # granularidade distinta entre fontes; canais
        # distintos da mesma família, como TNT Sports 1 e
        # 2, ficam abaixo por títulos de eventos diferentes
        return partilhados >= 3 and partilhados * 10 >= menor

    _ligacoes_verificadas = 0
    for _componente in _componentes_cand.values():
        if len(_componente) < 2:
            continue
        _indice_pares = defaultdict(list)
        for _cid in _componente:
            for _chave_prog in _assinaturas.get(_cid, ()):
                _indice_pares[_chave_prog].append(_cid)
        _contagem_pares = Counter()
        for _cids_prog in _indice_pares.values():
            if len(_cids_prog) < 2:
                continue
            _ordenados = sorted(set(_cids_prog))
            for _i in range(len(_ordenados)):
                for _j in range(_i + 1, len(_ordenados)):
                    _contagem_pares[(_ordenados[_i],
                                     _ordenados[_j])] += 1
        for (_a, _b), _partilhados in _contagem_pares.items():
            if _equivalentes_verificados(_a, _b, _partilhados):
                _unir_em(_pai_fusao, _a, _b)
                _ligacoes_verificadas += 1
    _grupos_fusao = defaultdict(list)
    for _cid in _nomes_fusao:
        _grupos_fusao[_raiz_em(_pai_fusao, _cid)].append(_cid)
    _grupo_por_cid = {}
    for _raiz, _cids in _grupos_fusao.items():
        if len(_cids) >= 2:
            for _cid in _cids:
                _grupo_por_cid[_cid] = _raiz
    print(f"fusão único: "
          f"{sum(1 for v in _grupos_fusao.values() if len(v) >= 2)} "
          f"grupos com duplicados, {len(_grupo_por_cid)} canais, "
          f"{_ligacoes_verificadas} ligações verificadas",
          flush=True)

    # dadores da base: programas dos canais em grupos com
    # duplicados, incluindo as entradas numeradas de grelha;
    # a leitura de candidatas já traz esses programas
    for _cid, _progs in _base_candidatos.items():
        if _cid in _grupo_por_cid:
            _registar_lista(_progs, _grupo_por_cid[_cid], _cid)
    for _bcid, _progs in pt_main_progs.items():
        _registar_lista(_progs, _grupo_por_cid.get(_bcid), _bcid)
    for _bcid, _progs in br_main_progs.items():
        _registar_lista(_progs, _grupo_por_cid.get(_bcid), _bcid)
    for _cid, _progs in novos_progs.items():
        _registar_lista(_progs, _grupo_por_cid.get(_cid), _cid)
    for _novo_id, _info in entradas_op.items():
        if _info.get("programas_base"):
            continue
        _registar_lista(
            op_progs[_info["op"]].get(_info["ocid"], []),
            _grupo_por_cid.get(_novo_id), _novo_id)
    # fontes brasileiras extra como dadoras dos grupos
    # brasileiros equivalentes
    for _bcid, _progs in extra_br_progs.items():
        _registar_lista(_progs, _grupo_por_cid.get(_bcid),
                        _bcid)

    _fusao_unico_contagens = Counter()

    def _fundir_unico(el, cid):
        raiz = _grupo_por_cid.get(cid)
        if raiz is None:
            return False
        titulo = _titulo_norm_fusao(el)
        inicio = _instante_fusao(el.get("start"))
        if not titulo or inicio is None:
            return False
        candidatos = _dadores.get((raiz, titulo, inicio))
        if not candidatos:
            return False
        fim = _instante_fusao(el.get("stop"))
        # fim igual primeiro; depois resumo mais longo
        candidatos = sorted(
            candidatos,
            key=lambda c: (0 if (fim is not None and c[0] == fim)
                           else 1, c[1], c[2]))
        _fim_d, _neg, _cid_d, descs = candidatos[0]
        if _sem_resumo(el):
            for d in el.findall("desc"):
                el.remove(d)
            pos = _pos_apos_titulos(el)
            for d_bytes in descs:
                el.insert(pos, ET.fromstring(d_bytes))
                pos += 1
            _fusao_unico_contagens[cid] += 1
            _fusao_unico_contagens["_total"] += 1
            return True
        # texto inteiro em vez do corte: resumo actual
        # prefixo estrito do dador da mesma língua fica
        # substituído pelo resumo completo do dador
        alterado = False
        for d in list(el.findall("desc")):
            texto = (d.text or "").strip()
            if not texto:
                continue
            for d_bytes in descs:
                d_dador = ET.fromstring(d_bytes)
                texto_dador = (d_dador.text or "").strip()
                if (d_dador.get("lang") or "") == \
                        (d.get("lang") or "") and \
                        len(texto_dador) > len(texto) and \
                        texto_dador.startswith(texto):
                    idx = list(el).index(d)
                    el.remove(d)
                    el.insert(idx, d_dador)
                    alterado = True
                    break
        if alterado:
            _fusao_unico_contagens[cid] += 1
            _fusao_unico_contagens["_total"] += 1
            _fusao_unico_contagens["_prefixos"] += 1
        return alterado
    # fim da fusão de resumos entre entradas equivalentes

    total_progs = 0
    with gzip.open(args.out, "wb") as fout:
        fout.write(b'<?xml version="1.0" encoding="UTF-8"?>\n<tv>\n')
        for cid, nome, url in todos_canais:
            fout.write(xml_canal(cid, nome, url) + b"\n")
        # programas base (sem PT principais, tratados à parte)
        with gzip.open(args.epg, "rb") as fin:
            for _ev, el in ET.iterparse(fin, events=("end",)):
                if el.tag == "programme":
                    reparar_stop(el)
                    cid = el.get("channel")
                    # entradas de operadora recriadas frescas
                    # não escrevem os programas restaurados
                    # nesta passagem: a escrita fresca da
                    # operadora substitui-os por completo
                    if cid not in pt_pool and cid not in br_pool \
                            and cid not in pools_activos \
                            and cid not in entradas_op:
                        _fundir_unico(el, cid)
                        fout.write(ET.tostring(_sem_espacos(el), encoding="utf-8") + b"\n")
                        total_progs += 1
                    el.clear()
                elif el.tag == "channel":
                    el.clear()
        for bcid, progs in pt_main_progs.items():
            for (_s, _e, xml) in progs:
                xml, _fundido_pt = fundir_resumo(xml, bcid)
                if _fundido_pt:
                    contagens["fusao_resumos_pt_principal"] += 1
                fout.write(xml_prog(xml, bcid) + b"\n")
                total_progs += 1
        for bcid, progs in br_main_progs.items():
            for (_s, _e, xml) in progs:
                xml, _fundido_br = fundir_resumo(xml, bcid)
                if _fundido_br:
                    contagens["fusao_resumos_br_principal"] += 1
                fout.write(xml_prog(xml, bcid) + b"\n")
                total_progs += 1
        for bcid, progs in pais_main_progs.items():
            for (_s, _e, xml) in progs:
                fout.write(xml_prog(xml, bcid) + b"\n")
                total_progs += 1
        for cid, progs in novos_progs.items():
            for (_s, _e, xml) in progs:
                fout.write(xml_prog(xml, cid) + b"\n")
                total_progs += 1
        for novo_id, info in entradas_op.items():
            if info.get("programas_base"):
                fonte_progs = pt_main_progs.get(info["base"], [])
            else:
                fonte_progs = op_progs[info["op"]].get(info["ocid"], [])
            for (_s, _e, xml) in fonte_progs:
                if not info.get("programas_base"):
                    xml, _fundido = fundir_resumo(
                        xml, info["base"])
                    if _fundido:
                        contagens["fusao_resumos"] += 1
                fout.write(xml_prog(xml, novo_id) + b"\n")
                total_progs += 1
        fout.write(b"</tv>\n")

    rel = {
        "canais_base": len(order),
        "canais_total": len(todos_canais),
        "programas_total": total_progs,
        "entradas_por_operadora": {op: contagens[f"entradas_{op}"]
                                   for op in ("nos", "digi", "claro",
                                              "oi", "sky")},
        "entradas_preexistentes": contagens[
            "entradas_preexistentes"],
        "fusao_resumos": contagens["fusao_resumos"],
        "fusao_resumos_pt_principal": contagens[
            "fusao_resumos_pt_principal"],
        "variante_rica_pt": contagens["variante_rica_pt"],
        "variante_rica_br": contagens["variante_rica_br"],
        "fusao_resumos_br_principal": contagens[
            "fusao_resumos_br_principal"],
        "fusao_unico": {
            "grupos_com_duplicados": sum(
                1 for v in _grupos_fusao.values() if len(v) >= 2),
            "canais_em_grupos": len(_grupo_por_cid),
            "ligacoes_verificadas": _ligacoes_verificadas,
            "programas_preenchidos": _fusao_unico_contagens[
                "_total"],
            "por_canal": {
                c: n for c, n in sorted(
                    _fusao_unico_contagens.items())
                if c != "_total"},
        },
        "principais_pt_por_fonte": dict(fonte_pt),
        "principais_br_por_fonte": dict(fonte_br),
        "principais_novos_pt": contagens["principais_novos_pt"],
        "principais_novos_br": contagens["principais_novos_br"],
        "origens_icones": dict(origens),
        "faltas_logos": faltas_logos,
        "pluto_canais": len(pluto_ids),
        "falhas": falhas,
        "sem_mapa": {op: op_sem[op] for op in OPS_PT + OPS_BR},
        "entradas_paises": {op: contagens[f"entradas_{op}"]
                            for op in paises_activos},
        "ficheiros_saida_operadoras": {
            op: SAIDA[op] for op in OPS_PT + OPS_BR
            + tuple(paises_activos)},
        "paises_decisoes_pendentes": paises_pendentes,
    }
    with open(args.relatorio, "w", encoding="utf-8") as f:
        json.dump(rel, f, ensure_ascii=False, indent=1)
    print(json.dumps({k: v for k, v in rel.items() if k != "sem_mapa"},
                     ensure_ascii=False)[:1000], flush=True)

if __name__ == "__main__":
    main()
