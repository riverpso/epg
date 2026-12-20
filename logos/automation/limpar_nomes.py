"""Limpeza de nomes de exibição: HD, SD, UHD e 4K finais fora dos nomes.

Regra: nenhum nome de exibição termina em HD, SD, UHD ou 4K, separado
ou colado ao nome. Identificadores ficam intactos. Excepção registada:
FashionTV HD (identificador FashionTV.HD.br), marca f·HD com HD no
nome oficial.

Além do corte do símbolo final, reconstrói o nome limpo nos casos
malformados em que o nome junta fragmentos do identificador, do tipo
«BBC Four BBCFour uk IrelandHD» ou «CACCIA e Pesca CacciaePesca it SD».

Uso na automação: limpar_ficheiro(caminho) reescreve os nomes de
exibição de um EPG XMLTV comprimido em fluxo, sem tocar em
identificadores nem em programas, e devolve as contagens da limpeza.
nome_afectado(nome, cid) serve de guarda de verificação.
"""

import gzip
import os
import re
from xml.sax.saxutils import escape, unescape

TOKENS = ("UHD", "FHD", "HD", "SD", "4K")

# Excepções registadas: identificadores e nomes exactos fora da regra.
EXCEPCOES_ID = {"FashionTV.HD.br"}
EXCEPCOES_NOME = {"FashionTV HD"}

# Códigos de país vistos nos fragmentos técnicos dos nomes malformados.
PAISES_FRAGMENTO = {
    "uk", "ie", "it", "es", "fr", "de", "pt", "br", "us", "ca",
    "in", "tr", "at", "ch", "nl", "be", "mx", "ar", "au", "nz",
}

_RE_SEPARADO = re.compile(
    r"(?i)(^|[^0-9A-Za-zÀ-ÿ])((?:UHD|FHD|HD|SD|4K))[\s\)\]\.]*$")
_RE_COLADO = re.compile(
    r"(?<=[A-Za-z0-9À-ÿ])((?:UHD|FHD|HD|SD|4K))[\s\)\]\.]*$")
_RE_GRUPO_FINAL = re.compile(r"\s*\(([^()]*)\)\s*$")
_RE_FRAGMENTO = re.compile(r"^(.*?)\s+(\S+)\s+([a-z]{2})(?:\s+(\S+))?$")


def token_final(nome):
    """Devolve (token, tipo) se o nome termina num símbolo da regra."""
    n = (nome or "").strip()
    m = _RE_SEPARADO.search(n)
    if m:
        return m.group(2).upper(), "separado"
    m = _RE_COLADO.search(n)
    if m and len(n) > len(m.group(1)):
        return m.group(1).upper(), "colado"
    return None, None


def _letras(texto):
    return re.sub(r"[^0-9A-Za-zÀ-ÿ]", "", texto or "").lower()


def _camel(texto):
    """Separa palavras coladas: BBCOne -> BBC One, TNTSports -> TNT Sports."""
    if not texto:
        return texto
    s = re.sub(r"(?<=[a-zà-ÿ0-9])(?=[A-ZÀ-Þ])", " ", texto)
    s = re.sub(r"(?<=[A-ZÀ-Þ])(?=[A-ZÀ-Þ][a-zà-ÿ])", " ", s)
    return s


def _cortar_token(nome):
    """Corta o símbolo final repetidamente; devolve (nome, cortou_colado)."""
    colado = False
    n = nome.strip()
    for _ in range(4):
        m = _RE_GRUPO_FINAL.search(n)
        if m and token_final(m.group(1))[0]:
            n = n[:m.start()].rstrip()
            continue
        tok, tipo = token_final(n)
        if not tok:
            break
        if tipo == "colado":
            colado = True
            n = _RE_COLADO.sub("", n)
        else:
            n = _RE_SEPARADO.sub(r"\1", n)
        n = n.rstrip(" \t-–—/([.:;\"'")
    return n.strip(), colado


def _cortar_fragmento(nome, cid):
    """Corta fragmentos técnicos finais: «<limpo> <frag> <país> [região]».

    Devolve (nome, região) com região vazia perante ausência de corte
    ou de região no fragmento.
    """
    m = _RE_FRAGMENTO.match(nome.strip())
    if not m:
        return nome, ""
    limpo, frag, pais, regiao = m.group(1).strip(), m.group(2), m.group(3), m.group(4) or ""
    if pais not in PAISES_FRAGMENTO or not limpo:
        return nome, ""
    if _letras(frag) not in _letras(cid) and _letras(frag) not in _letras(limpo):
        return nome, ""
    regiao = _cortar_token(regiao)[0] if regiao else ""
    letras_frag = _letras(frag)
    letras_limpo = _letras(limpo)
    if (len(letras_frag) > len(letras_limpo) and letras_limpo
            and (letras_frag.startswith(letras_limpo)
                 or _subsequencia(letras_limpo, letras_frag))):
        # O fragmento traz o nome completo: SkySport251 reconstrói
        # «Sky Sport 251» e «SkySpMainEv» reconstrói «Sky Sports
        # Main Event», sem perder número nem ficar abreviado.
        reconstruido = _separar_digitos(_camel(_cortar_token(frag)[0]))
        reconstruido = _cortar_token(reconstruido)[0]
        if reconstruido:
            limpo = reconstruido
    return limpo, regiao


def _separar_digitos(nome):
    """Separa dígitos finais de palavras longas: Office2 -> Office 2.

    Palavras curtas ficam: F1 mantém-se F1.
    """
    saida = []
    for palavra in nome.split(" "):
        m = re.match(r"^([A-Za-zÀ-ÿ]{3,})([0-9]+)$", palavra)
        if m:
            saida.append(m.group(1) + " " + m.group(2))
        else:
            saida.append(palavra)
    return " ".join(saida)


def _regiao_id(cid):
    """Região do identificador após '@', sem o símbolo final."""
    if "@" not in (cid or ""):
        return ""
    regiao = cid.split("@", 1)[1]
    regiao = _cortar_token(regiao)[0]
    return regiao if _letras(regiao) else ""


def _base_id(cid):
    base = re.split(r"[.@#]", cid or "")[0]
    return base


def _subsequencia(parte, todo):
    it = iter(todo)
    return all(c in it for c in parte)


def _limpar_uma_passagem(original, cid):
    n, regiao_frag = _cortar_fragmento(original, cid)
    n, colado = _cortar_token(n)
    regiao = regiao_frag or (_regiao_id(cid) if colado else "")
    if regiao:
        regiao_palavras = _camel(regiao).split(" ")
        palavras = n.split(" ")
        ultima = _letras(palavras[-1]) if palavras else ""
        letras_regiao = _letras(regiao)
        if ultima and ultima != letras_regiao and (
                letras_regiao.startswith(ultima)
                or _subsequencia(ultima, letras_regiao)):
            # Última palavra é abreviatura da região: entra a região
            # completa do identificador, sem duplicação.
            n = " ".join(palavras[:-1] + regiao_palavras)
        elif letras_regiao not in _letras(n):
            n = (n + " " + " ".join(regiao_palavras)).strip()

    if colado or regiao_frag:
        # Reconstrução a partir da base do identificador quando as
        # letras do nome são subsequência das letras da base: nomes
        # truncados da fonte ganham o nome completo do canal.
        base = _base_id(cid)
        letras_n = _letras(n)
        letras_base = _letras(base)
        if (base and letras_base and letras_n
                and letras_base[0] == letras_n[0]
                and _subsequencia(letras_n, letras_base)
                and len(letras_base) >= len(letras_n)):
            n = _separar_digitos(_camel(base))
            if regiao and _letras(_camel(regiao)) not in _letras(n):
                n = (n + " " + _camel(regiao)).strip()
        elif " " not in n:
            n = _camel(n)
        else:
            n = " ".join(_camel(p) if re.search(r"[a-zà-ÿ][A-ZÀ-Þ]", p) else p
                         for p in n.split(" "))
            # Abreviatura da grelha Sky de 14 caracteres: «Sky Sp»
            # reconstrói «Sky Sports».
            n = re.sub(r"\bSky Sp\b", "Sky Sports", n)

    n, _ = _cortar_token(n)
    return re.sub(r"\s+", " ", n).strip(" \t-–—/([") or original


def limpar_nome(nome, cid=""):
    """Devolve o nome de exibição limpo, sem símbolo final da regra."""
    original = (nome or "").strip()
    if not original:
        return original
    if cid in EXCEPCOES_ID or original in EXCEPCOES_NOME:
        return original
    if not token_final(original)[0]:
        # Sem símbolo final não há correcção: nomes legítimos com
        # fragmentos ou palavras coladas ficam como estão.
        return original
    n = original
    for _ in range(3):
        novo = _limpar_uma_passagem(n, cid)
        if novo == n:
            break
        n = novo
    return n


def nome_afectado(nome, cid=""):
    """True perante símbolo final fora das excepções registadas."""
    n = (nome or "").strip()
    if not n:
        return False
    if cid in EXCEPCOES_ID or n in EXCEPCOES_NOME:
        return False
    return token_final(n)[0] is not None


_RE_CANAL_ID = re.compile(r'<channel\s+id="([^"]+)"')
_RE_NOME = re.compile(r"(<display-name[^>]*>)([^<]*)(</display-name>)")


def _limpar_bloco_canal(bloco, contagens):
    m = _RE_CANAL_ID.search(bloco)
    cid = m.group(1) if m else ""

    def _rep(mm):
        bruto = unescape(mm.group(2))
        limpo = limpar_nome(bruto, cid)
        if limpo != bruto.strip():
            contagens["nomes_alterados"] += 1
            if len(contagens["exemplos"]) < 10:
                contagens["exemplos"].append(
                    {"id": cid, "antes": bruto.strip(), "depois": limpo})
            return mm.group(1) + escape(limpo) + mm.group(3)
        return mm.group(0)

    return _RE_NOME.sub(_rep, bloco)


def limpar_ficheiro(caminho):
    """Limpa os nomes de exibição de um EPG XMLTV comprimido em fluxo.

    Reescreve apenas blocos <channel>; programas e restantes linhas
    passam intactos. Sem nomes alterados, o ficheiro fica como está.
    Devolve {"nomes_alterados": n, "exemplos": [...]}.
    """
    contagens = {"nomes_alterados": 0, "exemplos": []}
    temporario = caminho + ".nomes-limpos"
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
            fo.write(_limpar_bloco_canal(bloco, contagens))
            bloco = None
        if bloco is not None:
            fo.write(_limpar_bloco_canal(bloco, contagens))
    if contagens["nomes_alterados"]:
        os.replace(temporario, caminho)
    else:
        os.remove(temporario)
    return contagens
