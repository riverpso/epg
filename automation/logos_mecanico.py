#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Protecção mecânica dos logótipos na construção diária.

Desenho final (decisões de 19 de Dezembro de 2026): a construção
diária não cria, não recria e não substitui logótipos. Lê apenas os
ficheiros existentes nas pastas de logótipos. Perante canal sem
ficheiro, o guia sai sem elemento de ícone para esse canal e a falta
fica registada em ``logos_em_falta`` no relatório da execução
(``automation/last-run.json``), com anotação de aviso no GitHub
Actions. Todo o trabalho de criar, recriar e substituir logótipos é
externo à construção diária e entra por ficheiros novos nas pastas
ou por registo aprovado em
``automation/logos-resolver/correccoes-visuais.json``.

Este módulo concentra as guardas mecânicas partilhadas:

- instantâneo de hashes das pastas de logótipos e comparação antes
  e depois da construção, com restauração e registo de violação
  perante alteração, apagamento ou criação não registada;
- registo de correcções visuais com prioridade absoluta: correcção
  registada nunca reverte para a fonte defeituosa registada;
- detecção de nome técnico em texto de logótipo, de logótipo
  genérico partilhado entre canais sem relação e de imagem vazia de
  píxeis visíveis, para assinalar à auditoria mensal de qualidade
  sem recusar publicação por qualidade;
- montagem do campo ``logos_em_falta`` e dos candidatos para a
  auditoria mensal.

Formato de ``logos_em_falta`` (lista, sempre presente, vazia perante
zero faltas), uma entrada por canal e guia:

    {"canal_id": "...", "nome_exibicao": "...", "pacote": "...",
     "pais": "PT", "ficheiro_esperado": "...", "guia": "epg.xml.gz",
     "razao": "ficheiro em falta na pasta"}

Esquema de ``correccoes-visuais.json``: objecto canal -> registo com
``url`` (endereço do logótipo corrigido; ``null`` significa sem
logótipo correcto), ``fonte``, ``razao``, ``data_registo``,
``hash_corrigido`` (SHA256 do ficheiro corrigido, quando conhecido),
``origem_defeituosa`` e ``hash_defeituoso`` (origem e SHA256 do
logótipo defeituoso substituído, quando conhecidos). Registos
antigos só com ``url``, ``fonte`` e ``nota`` continuam legíveis:
``nota`` vale como ``razao``.
"""

import hashlib
import json
import os
import re
import shutil
import unicodedata
from collections import defaultdict

RAW_BASE = "https://raw.githubusercontent.com/riverpso/epg/main/logos"

# Limiar de píxeis visíveis: imagem com menos píxeis opacos do que
# este valor conta como vazia. 512x512 tem 262144 píxeis; um texto
# mínimo legível passa de vários milhares de píxeis opacos.
LIMIAR_PIXEIS_VISIVEIS = 50
ALFA_VISIVEL = 16

PAIS_POR_TOKEN = {
    "pt": "PT", "br": "BR", "us": "US", "us2": "US", "uk": "GB",
    "gb": "GB", "es": "ES", "fr": "FR", "it": "IT", "ca": "CA",
    "ca2": "CA",
}

SUFIXOS_OPERADORA = ("nos", "digi", "vodafone", "vivo", "claro", "oi",
                     "sky", "movistar", "orange", "canal-plus",
                     "virgin-media", "timvision", "bell", "rogers",
                     "directv", "xfinity")


def sha256_ficheiro(caminho):
    h = hashlib.sha256()
    with open(caminho, "rb") as f:
        for bloco in iter(lambda: f.read(1 << 20), b""):
            h.update(bloco)
    return h.hexdigest()


def sha256_bytes(dados):
    return hashlib.sha256(dados).hexdigest()


def pais_do_id(cid):
    if cid and "." in cid:
        tok = cid.rsplit(".", 1)[-1].lower()
        return PAIS_POR_TOKEN.get(tok, "??")
    return "??"


# ---------------------------------------------------------------------------
# Instantâneo de hashes e guarda mecânica
# ---------------------------------------------------------------------------

def instantaneo_hashes(raiz_logos):
    """Mapa caminho relativo -> SHA256 de todos os ficheiros."""
    saida = {}
    if not os.path.isdir(raiz_logos):
        return saida
    for base, _dirs, ficheiros in os.walk(raiz_logos):
        for nome in sorted(ficheiros):
            p = os.path.join(base, nome)
            rel = os.path.relpath(p, raiz_logos).replace(os.sep, "/")
            saida[rel] = sha256_ficheiro(p)
    return saida


def comparar_instantaneos(antes, depois):
    alterados = sorted(r for r in antes
                       if r in depois and antes[r] != depois[r])
    apagados = sorted(r for r in antes if r not in depois)
    novos = sorted(r for r in depois if r not in antes)
    return {"alterados": alterados, "apagados": apagados,
            "novos": novos}


def aplicar_guarda_hashes(raiz_logos, raiz_reserva, hashes_antes,
                          hashes_protegidos=None):
    """Compara o estado actual com o instantâneo inicial.

    Perante alteração ou apagamento de logótipo guardado sem registo
    de correcção com o hash novo, repõe o ficheiro guardado a partir
    da reserva e regista a violação. Perante ficheiro novo criado
    pela construção, retira-o da pasta de trabalho e regista a
    violação: a construção diária não cria logótipos. Devolve
    (violacoes, hashes_depois) com hashes_depois igual ao
    instantâneo inicial perante reposição completa.
    """
    protegidos = hashes_protegidos or {}
    depois = instantaneo_hashes(raiz_logos)
    comp = comparar_instantaneos(hashes_antes, depois)
    violacoes = []
    for rel in comp["alterados"]:
        if depois[rel] in protegidos.get(rel, set()):
            continue  # alteração registada como correcção aprovada
        violacoes.append({
            "tipo": "logotipo_guardado_alterado", "ficheiro": rel,
            "sha256_guardado": hashes_antes[rel],
            "sha256_gerado": depois[rel]})
        reserva = os.path.join(raiz_reserva, rel)
        if os.path.exists(reserva):
            shutil.copyfile(reserva, os.path.join(raiz_logos, rel))
    for rel in comp["apagados"]:
        violacoes.append({
            "tipo": "logotipo_guardado_apagado", "ficheiro": rel,
            "sha256_guardado": hashes_antes[rel]})
        reserva = os.path.join(raiz_reserva, rel)
        if os.path.exists(reserva):
            destino = os.path.join(raiz_logos, rel)
            os.makedirs(os.path.dirname(destino), exist_ok=True)
            shutil.copyfile(reserva, destino)
    for rel in comp["novos"]:
        violacoes.append({
            "tipo": "logotipo_criado_na_construcao_diaria",
            "ficheiro": rel, "sha256_gerado": depois[rel]})
        p = os.path.join(raiz_logos, rel)
        if os.path.exists(p):
            os.remove(p)
    hashes_depois = instantaneo_hashes(raiz_logos)
    resto = comparar_instantaneos(hashes_antes, hashes_depois)
    resto = {k: v for k, v in resto.items() if v}
    return violacoes, hashes_depois, resto


# ---------------------------------------------------------------------------
# Registo de correcções visuais
# ---------------------------------------------------------------------------

def normalizar_correccao(reg):
    reg = dict(reg or {})
    return {
        "url": reg.get("url"),
        "fonte": reg.get("fonte", "correcção visual"),
        "razao": reg.get("razao") or reg.get("nota", ""),
        "data_registo": reg.get("data_registo"),
        "hash_corrigido": reg.get("hash_corrigido"),
        "origem_defeituosa": reg.get("origem_defeituosa"),
        "hash_defeituoso": reg.get("hash_defeituoso"),
        "ficheiro": reg.get("ficheiro"),
    }


def carregar_correccoes(caminho):
    if not caminho or not os.path.exists(caminho):
        return {}
    bruto = json.load(open(caminho, encoding="utf-8"))
    return {cid: normalizar_correccao(reg)
            for cid, reg in bruto.items()}


def hashes_protegidos_por_ficheiro(correccoes, manifest=None):
    """Mapa caminho relativo -> hashes aprovados por correcção.

    Liga cada correcção ao ficheiro do manifesto do canal quando o
    manifesto o nomeia; o hash corrigido registado é o único hash
    novo aceite para esse ficheiro na guarda mecânica.
    """
    saida = defaultdict(set)
    manifest = manifest or {}
    for cid, reg in (correccoes or {}).items():
        h = reg.get("hash_corrigido")
        if not h:
            continue
        ficheiro = reg.get("ficheiro") or \
            manifest.get(cid, {}).get("ficheiro")
        if ficheiro:
            pacote = "vodafone" if ficheiro.endswith(".pt.png") \
                else "white-logos"
            saida[f"{pacote}/{ficheiro}"].add(h)
            saida[ficheiro].add(h)
    return dict(saida)


def url_e_defeituosa_registada(url, reg, sha256_conteudo=None):
    """True perante endereço ou conteúdo iguais ao defeituoso."""
    if not reg:
        return False
    if url and reg.get("origem_defeituosa") and \
            url == reg["origem_defeituosa"]:
        return True
    if sha256_conteudo and reg.get("hash_defeituoso") and \
            sha256_conteudo == reg["hash_defeituoso"]:
        return True
    return False


# ---------------------------------------------------------------------------
# Qualidade assinalada para a auditoria mensal (sem recusa diária)
# ---------------------------------------------------------------------------

def _sem_acentos(s):
    s = unicodedata.normalize("NFKD", s or "")
    return "".join(c for c in s if not unicodedata.combining(c))


def nome_tecnico(texto, cid=None):
    """Nome de texto com forma técnica: identificador com pontos,
    hexadecimal interno, sufixo de país ou de operadora, código."""
    t = (texto or "").strip()
    if not t:
        return True
    if cid and t == cid:
        return True
    if re.fullmatch(r"[0-9a-f]{24}", t, flags=re.I):
        return True
    if re.search(r"[A-Za-z0-9]\.[A-Za-z0-9]", t):
        return True  # pontos de identificador: Canal.HD.pt
    baixo = _sem_acentos(t).lower()
    toks = [x for x in re.split(r"[^a-z0-9]+", baixo) if x]
    if toks and toks[-1] in PAIS_POR_TOKEN:
        return True
    if toks and toks[-1] in SUFIXOS_OPERADORA:
        return True
    if re.fullmatch(r"[a-z0-9_-]+", baixo) and \
            re.search(r"\d{4,}", baixo):
        return True  # código com sequência numérica longa
    return False


def pixeis_visiveis(caminho_ou_imagem):
    """Contagem de píxeis com alfa acima do limiar de visibilidade."""
    try:
        from PIL import Image
        if isinstance(caminho_ou_imagem, (str, os.PathLike)):
            img = Image.open(caminho_ou_imagem).convert("RGBA")
        else:
            img = caminho_ou_imagem.convert("RGBA")
        alfa = img.getchannel("A")
        hist = alfa.histogram()
        return int(sum(hist[ALFA_VISIVEL + 1:]))
    except Exception:  # noqa: BLE001
        return None


def imagem_vazia(caminho_ou_imagem, limiar=LIMIAR_PIXEIS_VISIVEIS):
    n = pixeis_visiveis(caminho_ou_imagem)
    if n is None:
        return None
    return n < limiar


def familia_simples(nome):
    s = _sem_acentos(nome or "").lower()
    toks = [t for t in re.split(r"[^a-z0-9]+", s) if t]
    toks = [t for t in toks if t not in ("hd", "sd", "uhd", "4k",
                                         "fhd", "tv", "channel")]
    while len(toks) > 1 and toks[-1].isdigit():
        toks.pop()
    return " ".join(toks)


def flags_qualidade_manifest(manifest, nomes=None, logos_dir=None,
                             oficiais_existentes=None):
    """Assinala defeitos de qualidade sem recusar publicação.

    Devolve lista de candidatos para a auditoria mensal:
    texto com nome técnico, genérico partilhado entre canais sem
    relação, texto perante oficial existente nas fontes ligadas e
    imagem vazia de píxeis visíveis. ``oficiais_existentes`` é o
    conjunto de canais com oficial verificado nas fontes ligadas,
    calculado pelo resolvedor; perante ausência, esse defeito fica
    por assinalar nesta passagem.
    """
    nomes = nomes or {}
    oficiais = oficiais_existentes or set()
    candidatos = []
    por_ficheiro = defaultdict(list)
    for cid, v in (manifest or {}).items():
        if v.get("ficheiro"):
            por_ficheiro[v["ficheiro"]].append(cid)
    for cid, v in sorted((manifest or {}).items()):
        origem = v.get("origem", "")
        texto = v.get("nome_texto", "")
        e_texto = origem in ("criado", "criado-numerado") or bool(texto)
        nome = nomes.get(cid, "")
        if e_texto and nome_tecnico(texto or nome, cid):
            candidatos.append({
                "canal_id": cid, "nome_exibicao": nome,
                "defeito": "texto_com_nome_tecnico",
                "detalhe": f"texto registado: {texto!r}"})
        if e_texto and cid in oficiais:
            candidatos.append({
                "canal_id": cid, "nome_exibicao": nome,
                "defeito": "texto_perante_oficial_existente",
                "detalhe": "oficial verificado nas fontes ligadas"})
        if logos_dir and v.get("ficheiro"):
            pacote = "vodafone" if v["ficheiro"].endswith(".pt.png") \
                else "white-logos"
            p = os.path.join(logos_dir, pacote, v["ficheiro"])
            if os.path.exists(p):
                n = pixeis_visiveis(p)
                if n is not None and n < LIMIAR_PIXEIS_VISIVEIS:
                    candidatos.append({
                        "canal_id": cid, "nome_exibicao": nome,
                        "defeito": "imagem_vazia_de_pixeis_visiveis",
                        "detalhe": f"{n} píxeis visíveis, limiar "
                                   f"{LIMIAR_PIXEIS_VISIVEIS}"})
    for ficheiro, cids in sorted(por_ficheiro.items()):
        if len(cids) < 2:
            continue
        familias = {familia_simples(nomes.get(c, c)) for c in cids}
        # partilha legítima: mesma família ou variantes numeradas
        bases = {re.sub(r"\s+\d+$", "", f) for f in familias}
        if len(bases) > 1:
            for cid in sorted(cids):
                v = manifest.get(cid, {})
                if v.get("origem") in ("criado", "criado-numerado") \
                        or v.get("nome_texto"):
                    candidatos.append({
                        "canal_id": cid,
                        "nome_exibicao": nomes.get(cid, ""),
                        "defeito": "generico_partilhado",
                        "detalhe": f"ficheiro {ficheiro} partilhado "
                                   f"por {len(cids)} canais de "
                                   f"famílias distintas"})
    return candidatos


# ---------------------------------------------------------------------------
# Faltas e relatório da execução
# ---------------------------------------------------------------------------

def entrada_falta(cid, nome, pacote, ficheiro_esperado, guia,
                  razao="ficheiro em falta na pasta"):
    return {
        "canal_id": cid,
        "nome_exibicao": nome or cid,
        "pacote": pacote,
        "pais": pais_do_id(cid),
        "ficheiro_esperado": ficheiro_esperado,
        "guia": guia,
        "razao": razao,
    }


def deduplicar_faltas(faltas):
    vistos = {}
    for f in faltas or []:
        chave = (f.get("canal_id"), f.get("pacote"), f.get("guia"))
        vistos.setdefault(chave, f)
    return [vistos[k] for k in sorted(vistos, key=lambda k: (
        str(k[2]), str(k[1]), str(k[0])))]


def anotacao_aviso_faltas(faltas, limite=40):
    """Linha de anotação de aviso do GitHub Actions."""
    if not faltas:
        return None
    canais = "; ".join(
        f"{f['nome_exibicao']} ({f['canal_id']}, {f['pacote']})"
        for f in faltas[:limite])
    resto = ""
    if len(faltas) > limite:
        resto = f"; e mais {len(faltas) - limite} no campo " \
                f"logos_em_falta de automation/last-run.json"
    return (f"::warning title=Logótipos em falta::"
            f"{len(faltas)} logótipo(s) em falta: {canais}{resto}")


def escrever_json(caminho, dados):
    os.makedirs(os.path.dirname(os.path.abspath(caminho)),
                exist_ok=True)
    with open(caminho, "w", encoding="utf-8") as f:
        json.dump(dados, f, ensure_ascii=False, indent=1)
