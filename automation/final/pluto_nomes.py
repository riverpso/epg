#!/usr/bin/env python3
"""Nomes dos ficheiros de logótipo Pluto TV.

Regra: o ficheiro de cada logótipo Pluto TV chama-se pelo nome do
canal e pelo código do país, no padrão dos outros logótipos do
repositório, em vez do identificador interno da Pluto TV. Canais
com o mesmo nome em países diferentes distinguem-se pelo código
do país. Ficheiros partilhados por vários canais ficam com o nome
do canal canónico do grupo: o canal cujo identificador coincide
com o nome antigo do ficheiro, ou o primeiro canal do país do
ficheiro antigo.
"""
import re
import unicodedata

HEX24 = re.compile(r'[0-9a-f]{24}')


def _sanitizar(nome):
    # marca Pluto TV fora em todas as formas: início, meio e
    # fim, com ou sem by
    nome = re.sub(r'(?i)\bby\s+pluto\s*tv\b', ' ', nome or '')
    nome = re.sub(r'(?i)\bby\s+pluto\b', ' ', nome)
    nome = re.sub(r'(?i)\bpluto\s*tv\b', ' ', nome)
    nome = re.sub(r'(?i)\bplutotv\b', ' ', nome)
    nome = re.sub(r'(?i)\bpluto\b', ' ', nome)
    nome = re.sub(r'(?i)plutotv(?=[A-Z])', '', nome)
    nome = nome.replace('+', ' Plus ')
    for a, b in (('ß', 'ss'), ('æ', 'ae'), ('Æ', 'Ae'), ('ø', 'o'), ('Ø', 'O'), ('đ', 'd'), ('Đ', 'D')):
        nome = nome.replace(a, b)
    nome = unicodedata.normalize('NFKD', nome).encode('ascii', 'ignore').decode()
    partes = []
    for tok in re.split(r'[^A-Za-z0-9]+', nome):
        if not tok:
            continue
        if tok.isupper() or any(c.isupper() for c in tok[1:]):
            partes.append(tok)
        else:
            partes.append(tok[:1].upper() + tok[1:])
    return ''.join(partes)


def _pais(cid):
    return cid.rsplit('.', 1)[-1]


def nome_de_cid(cid):
    """Nome de exibição derivado do identificador do canal:
    sem prefixo Pluto TV, sem sufixo de país e sem segmentos de
    qualidade. Identificador interno hexadecimal sem nome
    derivável devolve vazio."""
    base = cid.split('@', 1)[0]
    partes = [p for p in base.split('.') if p]
    while partes and partes[-1].lower() in (
            'pt', 'br', 'uk', 'us', 'us2', 'ca', 'ca2', 'es', 'fr',
            'it', 'de', 'dk', 'fi', 'no', 'se', 'au', 'mx', 'ie',
            'in', 'plex'):
        partes.pop()
    partes = [p for p in partes
              if p.lower() not in ('hd', 'sd', 'uhd', '4k', 'fhd')]
    texto = ' '.join(partes)
    texto = re.sub(r'(?i)^pluto\s*tv\s*', '', texto)
    texto = re.sub(r'(?i)^plutotv', '', texto)
    texto = re.sub(r'(?<=[a-z])(?=[A-Z])', ' ', texto)
    texto = re.sub(r'\s+', ' ', texto).strip()
    if not texto or HEX24.fullmatch(texto.replace(' ', '')):
        return ''
    return texto


def nome_novo(ficheiro_antigo, canais):
    """canais: lista de (cid, nome_de_exibicao) que usam o ficheiro."""
    base = ficheiro_antigo[:-4] if ficheiro_antigo.endswith('.png') else ficheiro_antigo
    cc_ficheiro = base.rsplit('.', 1)[-1] if '.' in base else ''
    canonico = None
    for cid, _nome in canais:
        if cid == base:
            canonico = (cid, _nome)
            break
    if canonico is None:
        nomeados = [(c, n) for c, n in canais if not HEX24.fullmatch(c.rsplit('.', 1)[0])]
        for cid, _nome in nomeados:
            if _pais(cid) == cc_ficheiro:
                canonico = (cid, _nome)
                break
        if canonico is None and nomeados:
            canonico = sorted(nomeados)[0]
    if canonico is None:
        for cid, _nome in canais:
            if _pais(cid) == cc_ficheiro:
                canonico = (cid, _nome)
                break
    if canonico is None:
        canonico = sorted(canais)[0]
    cid, nome = canonico
    # nome vazio ou técnico não serve de nome de ficheiro: usa
    # outro canal do grupo com nome real ou deriva do
    # identificador, sem identificador interno hexadecimal
    if not (nome or '').strip() or nome.strip() == cid:
        for _c, _n in canais:
            if (_n or '').strip() and _n.strip() != _c:
                nome = _n
                break
        else:
            nome = nome_de_cid(cid)
    stem = _sanitizar(nome)
    if not stem or HEX24.fullmatch(stem):
        stem = _sanitizar(nome_de_cid(cid))
    if not stem or HEX24.fullmatch(stem):
        stem = _sanitizar(cid.rsplit('.', 1)[0])
    return f'{stem}.{_pais(cid)}.png'


def mapa_nomes(grupos):
    """grupos: {ficheiro_antigo: [(cid, nome), ...]} -> {antigo: novo}.

    Colisões de nome novo entre ficheiros distintos resolvem-se com
    sufixo numérico determinístico (-2, -3, ...) pela ordem dos
    ficheiros antigos.
    """
    mapa = {}
    usados = {}
    for antigo in sorted(grupos):
        novo = nome_novo(antigo, grupos[antigo])
        if novo in usados:
            stem = novo[:-4]
            i = 2
            while f'{stem}-{i}.png' in usados:
                i += 1
            novo = f'{stem}-{i}.png'
        usados[novo] = antigo
        mapa[antigo] = novo
    return mapa
