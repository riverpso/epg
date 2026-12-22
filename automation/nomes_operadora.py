"""Nomes de exibição do EPG único com operadora e país.

Formato: nome do canal seguido de operadora e país entre
parênteses, por exemplo «History (Claro BR)», «History (NOS PT)»,
«AXN WHITE (Orange UK)». País sempre em maiúsculas. Nomes das
operadoras exactamente como cada marca os escreve: DirecTV,
TIMvision, Xfinity, Canal+, Sky UK, NOS, DIGI, MEO, sem
normalização de maiúsculas quando a marca usa outra forma.
Excepções curtas por decisão do utilizador: Movistar Plus+
fica Movistar no sufixo, «(Movistar ES)», Virgin Media fica
Virgin no sufixo, «(Virgin UK)», TIMvision fica TIM no
sufixo, «(TIM IT)» e Sky Italia fica Sky no sufixo,
«(Sky IT)», com o país uma só vez. Operadoras com país no nome da marca
ficam só com o nome da marca entre parênteses, «History (Sky
UK)», sem código do país outra vez.

Regras de limpeza do nome do canal: sem pontos, sem hífenes, sem
dois pontos e sem palavras coladas, excepto quando o nome
verdadeiro do canal já traz algum desses sinais na marca oficial.
Sem HD, SD, UHD ou 4K finais, pela limpeza de limpar_nomes.py.
Etiquetas e logótipos intactos; mudam só os display-name das
entradas do EPG único.

A operadora e o país lêem-se da origem de cada entrada: segmento
de operadora no identificador, pasta do logótipo e sufixo de país
do identificador. Entradas sem operadora definida levam a origem
e o país no mesmo formato, por exemplo «(Pluto US)», «(Plex US)».

Excepções registadas, por classe:
- ponto em abreviatura oficial: Jr., Dr., St., Mr., Inc., Intl.,
  D.C.; siglário com pontos: F.B.I.; decimal em frequência:
  101.9; marca com sufixo de domínio: .TV, .tv, .dk; título
  oficial Tosh.0.
- hífen dentro de palavra composta oficial: Yu-Gi-Oh, X-Factor,
  Butt-Head; separador de título oficial com maiúsculas dos dois
  lados: «Sabrina - Total verhext!».
- dois pontos em título oficial com subtítulo: «CSI: Miami»;
  marca franceinfo: com dois pontos finais oficiais.
- palavra colada em marca oficial de palavra única: MeTV,
  MovieSphere, UniMás, beIN, FashionTV e restantes marcas de
  palavra única lidas do identificador sem segmentos separados.
  Palavras coladas técnicas, com nome igual aos segmentos do
  identificador juntos, separam-se com espaços.

Uso na automação: renomear_ficheiro(caminho) reescreve os nomes
de exibição do EPG único comprimido em fluxo, sem tocar em
identificadores, ícones nem programas, e devolve as contagens e
as excepções por classe. nome_base(nome) retira o sufixo de
operadora para comparações com o nome do canal.
"""

import gzip
import os
import re
from xml.sax.saxutils import escape, unescape

from limpar_nomes import limpar_nome

# Operadora por pasta de logótipo: (operadora, país ou None).
_PASTA_OPERADORA = {
    "vodafone": ("Vodafone", "PT"),
    "nos": ("NOS", "PT"),
    "digi": ("DIGI", "PT"),
    "vivo-branco": ("Vivo", "BR"),
    "claro": ("Claro", "BR"),
    "sky": ("Sky", "BR"),
    "oi": ("Oi", "BR"),
    "pluto-branco": ("Pluto", None),
}

# Operadora por segmento do identificador, padrão base.<op>.<país>.
# Nome da marca exactamente como a marca o escreve, com as
# excepções curtas Movistar e Virgin no sufixo.
_SEG_OPERADORA = {
    "nos": ("NOS", "PT"),
    "digi": ("DIGI", "PT"),
    "vodafone": ("Vodafone", "PT"),
    "meo": ("MEO", "PT"),
    "claro": ("Claro", "BR"),
    "oi": ("Oi", "BR"),
    "sky": ("Sky", "BR"),
    "vivo": ("Vivo", "BR"),
    "sky-uk": ("Sky UK", "UK"),
    "virgin-media": ("Virgin", "UK"),
    "movistar": ("Movistar", "ES"),
    "orange-es": ("Orange", "ES"),
    "canal-plus": ("Canal+", "FR"),
    "orange-fr": ("Orange", "FR"),
    "sky-it": ("Sky", "IT"),
    "timvision": ("TIM", "IT"),
    "bell": ("Bell", "CA"),
    "rogers": ("Rogers", "CA"),
    "directv": ("DirecTV", "US"),
    "xfinity": ("Xfinity", "US"),
    "mi-tv": ("Mi TV", "BR"),
    "mitv": ("Mi TV", "BR"),
}

# Marcas com o país no nome: o sufixo fica só com o nome da marca,
# sem código do país outra vez.
_MARCAS_COM_PAIS = {"Sky UK"}

# País por sufixo do identificador.
_SUFIXO_PAIS = {
    "pt": "PT", "br": "BR", "uk": "UK", "es": "ES", "fr": "FR",
    "it": "IT", "us": "US", "us2": "US", "us_locals1": "US",
    "ca": "CA", "ca2": "CA", "mx": "MX", "de": "DE", "dk": "DK",
    "se": "SE", "no": "NO", "fi": "FI", "au": "AU", "plex": "US",
    "peacock": "US", "sg": "SG", "ir": "IR", "ru": "RU",
    "mz": "MZ", "nl": "NL", "net": "QA",
}

# Origem das entradas base sem operadora, por país: a guia do país
# que alimenta a entrada base na construção.
_BASE_PAIS = {
    "UK": "Sky UK", "ES": "Movistar", "FR": "Canal+",
    "IT": "Sky", "CA": "Bell", "US": "DirecTV",
    "PT": "Vodafone", "BR": "Vivo", "DE": "ARD", "MX": "Televisa",
}

# Origem por sufixo especial do identificador.
_SUFIXO_ORIGEM = {
    "plex": ("Plex", "US"),
    "peacock": ("Peacock", "US"),
}

# Origem por identificador exacto ou prefixo, canais únicos.
_ID_ORIGEM = (
    ("AlJazeera.", ("Al Jazeera", "QA")),
    ("CNAInternational.", ("CNA", "SG")),
    ("HispanTV.", ("HispanTV", "IR")),
    ("RT.", ("RT", "RU")),
    ("TVMInternacional.", ("TVM", "MZ")),
    ("XITE.", ("XITE", "NL")),
)

_RE_SUFIXO_OP = re.compile(r"\s*\(([^()]*)\)\s*$")
_RE_CC_FINAL = re.compile(r"\s([A-Z]{2})$")


def _sufixos_conhecidos():
    sufixos = set(_MARCAS_COM_PAIS)
    # Sufixos antigos substituídos pelas formas curtas: ficam
    # reconhecidos para a regeneração retirar a forma anterior.
    sufixos.update({"Movistar Plus+ ES", "Virgin Media UK",
                    "TIMvision IT", "Sky Italia"})
    for rotulo, pais in list(_PASTA_OPERADORA.values()) + \
            list(_SEG_OPERADORA.values()) + \
            list(_SUFIXO_ORIGEM.values()) + \
            [o for _, o in _ID_ORIGEM]:
        if pais:
            sufixos.add(f"{rotulo} {pais}")
    for pais, rotulo in _BASE_PAIS.items():
        sufixos.add(rotulo if rotulo in _MARCAS_COM_PAIS
                    else f"{rotulo} {pais}")
    sufixos.update(f"Pluto {p}" for p in _SUFIXO_PAIS.values())
    return sufixos


_SUFIXOS_CONHECIDOS = _sufixos_conhecidos()


def nome_base(nome):
    """Nome do canal sem o sufixo « (Operadora CC)» final."""
    n = (nome or "").strip()
    m = _RE_SUFIXO_OP.search(n)
    if m:
        dentro = m.group(1).strip()
        if (dentro in _SUFIXOS_CONHECIDOS
                or _RE_CC_FINAL.search(dentro)
                or re.fullmatch(r"[A-Z]{2}", dentro)):
            return n[: m.start()].strip()
    return n


def sufixo_operadora(operadora, pais):
    """« (Operadora CC)», ou « (Marca)» perante marca com país."""
    if not operadora:
        return f" ({pais})" if pais else ""
    if operadora in _MARCAS_COM_PAIS or operadora.endswith(f" {pais}"):
        return f" ({operadora})"
    return f" ({operadora} {pais})" if pais else f" ({operadora})"


def _pais_de(cid):
    sufixo = (cid or "").rsplit(".", 1)[-1].lower()
    return _SUFIXO_PAIS.get(sufixo, "")


def origem_de(cid, icon_src=""):
    """(operadora, país) da entrada, lidos da origem."""
    cid = cid or ""
    baixo = cid.lower()
    for prefixo, origem in _ID_ORIGEM:
        if cid.startswith(prefixo):
            return origem
    sufixo = baixo.rsplit(".", 1)[-1]
    if sufixo in _SUFIXO_ORIGEM:
        return _SUFIXO_ORIGEM[sufixo]
    m = re.search(r"/logos/([^/]+)/", icon_src or "")
    pasta = m.group(1) if m else ""
    if pasta in _PASTA_OPERADORA:
        operadora, pais = _PASTA_OPERADORA[pasta]
        return operadora, pais or _pais_de(cid)
    for slug, origem in _SEG_OPERADORA.items():
        if f".{slug}." in baixo or baixo.endswith(f".{slug}"):
            return origem
    pais = _pais_de(cid)
    if pais in _BASE_PAIS:
        return _BASE_PAIS[pais], pais
    return "", pais


def _letras(texto):
    return re.sub(r"[^0-9A-Za-zÀ-ÿ]", "", texto or "").lower()


def _camel(texto):
    s = re.sub(r"(?<=[a-zà-ÿ0-9])(?=[A-ZÀ-Þ])", " ", texto)
    s = re.sub(r"(?<=[A-ZÀ-Þ])(?=[A-ZÀ-Þ][a-zà-ÿ])", " ", s)
    return s


# Ponto em abreviatura ou marca oficial: fica.
_RE_PONTO_OK = re.compile(
    r"(?i)\b(Jr|Sr|Dr|Dra|St|Mr|Mrs|Ms|Inc|Intl|D\.C|U\.S|U\.K)\.")
_RE_SIGLARIO = re.compile(r"\b(?:[A-Z]\.){2,}")
_RE_DECIMAL = re.compile(r"\d\.\d")
_RE_MARCA_TV = re.compile(r"(?i)\.(tv|dk)\b")


def _limpar_pontos(nome, excepcoes):
    saida = []
    for palavra in nome.split(" "):
        if "." not in palavra:
            saida.append(palavra)
            continue
        if (_RE_PONTO_OK.search(palavra) or _RE_SIGLARIO.search(palavra)
                or _RE_DECIMAL.search(palavra)
                or _RE_MARCA_TV.search(palavra)
                or palavra.rstrip("!") == "Tosh.0"):
            excepcoes["ponto_marca"] += 1
            saida.append(palavra)
            continue
        if palavra.endswith("..."):
            palavra = palavra[:-3]
        palavra = palavra.replace(".", " ")
        saida.append(palavra)
    return re.sub(r"\s+", " ", " ".join(saida)).strip()


def _limpar_hifens(nome, excepcoes):
    # Separador de título oficial: maiúsculas dos dois lados.
    partes = nome.split(" - ")
    if len(partes) > 1:
        limpas = []
        for i, parte in enumerate(partes):
            if i and parte[:1].isupper() and limpas[-1][-1:].isalnum():
                excepcoes["hifen_titulo"] += 1
                limpas.append(parte)
            elif i:
                limpas[-1] = limpas[-1] + " " + parte
            else:
                limpas.append(parte)
        nome = " - ".join(limpas)
    saida = []
    for palavra in nome.split(" "):
        if "-" in palavra and palavra != "-":
            if re.search(r"[A-Za-zÀ-ÿ]-[A-Za-zÀ-ÿ]", palavra):
                excepcoes["hifen_composto"] += 1
                saida.append(palavra)
                continue
            palavra = palavra.strip("-")
            palavra = palavra.replace("-", " ")
        saida.append(palavra)
    return re.sub(r"\s+", " ", " ".join(saida)).strip()


def _limpar_dois_pontos(nome, excepcoes):
    if nome.rstrip() == "franceinfo:":
        excepcoes["dois_pontos_marca"] += 1
        return nome
    if ": " in nome:
        excepcoes["dois_pontos_titulo"] += 1
        return nome
    return nome.replace(":", " ")


def _limpar_coladas(nome, cid, excepcoes):
    """Separa palavras coladas técnicas; marcas ficam.

    Técnica: nome de palavra única cujas letras igualam os
    segmentos do identificador juntos, com dois ou mais
    segmentos. Marca: palavra única de segmento único no
    identificador, ou nome com espaços.
    """
    if " " in nome:
        return nome
    base = re.split(r"[@#]", cid or "")[0]
    segmentos = [p for p in base.split(".") if p]
    while segmentos and segmentos[-1].lower() in _SUFIXO_PAIS:
        segmentos.pop()
    segmentos = [p for p in segmentos
                 if p.lower() not in _SEG_OPERADORA
                 and p.lower() not in ("hd", "sd", "uhd", "4k", "fhd")]
    if len(segmentos) >= 2 and _letras(nome) == _letras("".join(segmentos)):
        reconstruido = " ".join(_camel(p) for p in segmentos)
        reconstruido = re.sub(r"\s+", " ", reconstruido).strip()
        if reconstruido and reconstruido != nome:
            return reconstruido
    if re.search(r"[a-zà-ÿ][A-ZÀ-Þ]", nome):
        excepcoes["colada_marca"] += 1
    return nome


def renomear_nome(nome, cid="", icon_src="", excepcoes=None):
    """Nome de exibição final: canal limpo mais (Operadora CC)."""
    if excepcoes is None:
        excepcoes = {"ponto_marca": 0, "hifen_titulo": 0,
                     "hifen_composto": 0, "dois_pontos_titulo": 0,
                     "dois_pontos_marca": 0, "colada_marca": 0}
    base = nome_base((nome or "").strip())
    # Símbolo de qualidade antes de região entre parênteses ou
    # colado após sinal de mais: «History Television HD (Canada)»
    # e «SkySp+HD» perdem o símbolo, com a região mantida.
    base = re.sub(r"\s+(?:HD|SD|UHD|4K|FHD)(\s*\([^()]*\))\s*$",
                  r"\1", base, flags=re.I)
    m_mais = re.match(r"^(.+?)\+(?:HD|SD|UHD|4K|FHD)$", base, flags=re.I)
    if m_mais:
        base = _camel(m_mais.group(1)) + "+"
        base = re.sub(r"\bSky Sp\b", "Sky Sports", base)
    base = limpar_nome(base, cid)
    base = _limpar_pontos(base, excepcoes)
    base = _limpar_hifens(base, excepcoes)
    base = _limpar_dois_pontos(base, excepcoes)
    base = _limpar_coladas(base, cid, excepcoes)
    base = limpar_nome(base, cid)
    base = re.sub(r"\s+", " ", base).strip(" \t-–—/([") or (nome or "").strip()
    operadora, pais = origem_de(cid, icon_src)
    return base + sufixo_operadora(operadora, pais)


# Alias exacto da lista M3UPT nas Antena 1, 2 e 3: segundo
# display-name com o nome exacto da lista, para o leitor casar
# por nome. Fica sem sufixo de operadora; o nome principal da
# entrada leva o sufixo como os restantes.
_ALIAS_EXACTO_M3UPT = {
    "Antena.1.pt": "Rádio RTP Antena 1",
    "Antena.2.pt": "Rádio RTP Antena 2",
    "Antena.3.pt": "Rádio RTP Antena 3",
}

_RE_CANAL_ID = re.compile(r'<channel\s+id="([^"]+)"')
_RE_NOME = re.compile(r"(<display-name[^>]*>)([^<]*)(</display-name>)")
_RE_ICON = re.compile(r'<icon\s+src="([^"]+)"')


def _renomear_bloco_canal(bloco, contagens):
    m = _RE_CANAL_ID.search(bloco)
    cid = m.group(1) if m else ""
    ic = _RE_ICON.search(bloco)
    icon_src = ic.group(1) if ic else ""

    def _rep(mm):
        bruto = unescape(mm.group(2))
        if bruto.strip() == _ALIAS_EXACTO_M3UPT.get(cid):
            return mm.group(0)
        novo = renomear_nome(bruto, cid, icon_src,
                             contagens["excepcoes"])
        if novo != bruto.strip():
            contagens["nomes_alterados"] += 1
            if len(contagens["exemplos"]) < 12:
                contagens["exemplos"].append(
                    {"id": cid, "antes": bruto.strip(), "depois": novo})
            return mm.group(1) + escape(novo) + mm.group(3)
        return mm.group(0)

    return _RE_NOME.sub(_rep, bloco)


def renomear_ficheiro(caminho):
    """Renomeia os nomes de exibição do EPG único em fluxo.

    Reescreve apenas blocos <channel>; programas e restantes
    linhas passam intactos. Devolve contagens, exemplos e
    excepções por classe.
    """
    contagens = {"nomes_alterados": 0, "exemplos": [],
                 "excepcoes": {"ponto_marca": 0, "hifen_titulo": 0,
                               "hifen_composto": 0,
                               "dois_pontos_titulo": 0,
                               "dois_pontos_marca": 0,
                               "colada_marca": 0}}
    temporario = caminho + ".nomes-operadora"
    bloco = None
    with gzip.open(caminho, "rt", encoding="utf-8",
                   errors="ignore") as fi, \
            gzip.open(temporario, "wt", encoding="utf-8",
                      compresslevel=9) as fo:
        for linha in fi:
            if bloco is None and "<channel" in linha:
                bloco = linha
                if "</channel>" not in linha:
                    continue
            elif bloco is not None:
                bloco += linha
                if "</channel>" not in linha:
                    continue
            else:
                fo.write(linha)
                continue
            fo.write(_renomear_bloco_canal(bloco, contagens))
            bloco = None
        if bloco is not None:
            fo.write(_renomear_bloco_canal(bloco, contagens))
    if contagens["nomes_alterados"]:
        os.replace(temporario, caminho)
    else:
        os.remove(temporario)
    return contagens
