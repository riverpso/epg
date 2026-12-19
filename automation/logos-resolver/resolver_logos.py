#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Resolvedor de logotipos para o EPG.

Critério: ícone correcto, não apenas presente. Cada logótipo tem de
corresponder ao canal certo, com a marca actual e a variante certa
quando a variante tem marca própria. Sem correspondência verificada,
o canal fica sem logótipo correcto e com razão registada. Nunca entra
logótipo de canal parecido, endereço adivinhado ou logótipo inventado.

Uso:
    python3 resolver_logos.py ENTRADA.xml.gz SAIDA.xml.gz [RELATORIO.md]
        [--indice indice-iptvorg-logos.json]
        [--inventario inventario-tv-logos.json]
        [--correccoes correccoes-visuais.json]

Verificação de endereços: pedido GET leve com leitura mínima, uma
tentativa por endereço, tempo limite de 15 segundos, no máximo 8
pedidos em simultâneo. Endereço sem resposta de sucesso com imagem
nunca entra na saída.
"""

import argparse
import hashlib
import os
import gzip
import json
import re
import sys
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor

MAX_CONCORRENCIA = 8
TEMPO_LIMITE = 15

# Modo mecânico (construção diária): sem criação nem substituição por
# qualidade. Logótipo guardado fica; candidato oficial verificado
# regista-se para a auditoria mensal; correcção registada em
# correccoes-visuais.json tem prioridade absoluta e nunca reverte
# para a fonte defeituosa registada; perante endereço morto mantém-se
# o ficheiro guardado na pasta perante existência, senão o canal
# fica sem ícone e a falta regista-se. O modo legado, com
# substituição por qualidade, fica como ferramenta externa ao
# caminho diário.
sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
try:
    import logos_mecanico as _lm
except Exception:  # noqa: BLE001
    _lm = None

RAW_LOGOS = "https://raw.githubusercontent.com/riverpso/epg/main/logos"

# ---------------------------------------------------------------------------
# Normalização e identidade de canal
# ---------------------------------------------------------------------------

NUMEROS_PALAVRA = {
    'one': '1', 'two': '2', 'three': '3', 'four': '4', 'five': '5',
    'six': '6', 'seven': '7', 'eight': '8', 'nine': '9', 'ten': '10',
}
TOKENS_FEED = {'east', 'west', 'pacific', 'alternate', 'stream', 'streaming',
               'feed', 'national'}
# Alias de identidade verificados: (país, canónico do canal) -> canónicos
# candidatos aceites, cada um com justificação registada no relatório.
ALIAS_IDENTIDADE = {
    # O SporTV sem número é o primeiro canal do pacote; SporTV 2 e 3 têm
    # logótipo próprio e nunca recebem o do primeiro.
    ('BR', 'sportv 1'): [('sportv', 'SporTV sem número é o primeiro canal do pacote SporTV')],
    # Rede Globo é o nome oficial da rede TV Globo no Brasil.
    ('BR', 'globo'): [('rede globo', 'Rede Globo é o nome oficial da rede Globo no Brasil')],
    ('BR', 'tv globo'): [('rede globo', 'Rede Globo é o nome oficial da rede Globo no Brasil')],
}
# Marcas antigas ou de outro serviço que nunca servem para o canal base.
MARCAS_ANTIGAS = {'hbo go', 'hbo now', 'hbo max'}

PAIS_POR_TOKEN = {
    'pt': 'PT', 'br': 'BR', 'us': 'US', 'us2': 'US', 'uk': 'GB', 'gb': 'GB',
    'es': 'ES', 'fr': 'FR', 'it': 'IT', 'ca': 'CA', 'ca2': 'CA',
}
PASTA_TVLOGOS = {
    'PT': 'portugal', 'BR': 'brazil', 'US': 'united-states',
    'GB': 'united-kingdom', 'ES': 'spain', 'FR': 'france',
    'IT': 'italy', 'CA': 'canada',
}
NOME_PAIS = {
    'PT': 'Portugal', 'BR': 'Brasil', 'US': 'Estados Unidos',
    'GB': 'Reino Unido', 'ES': 'Espanha', 'FR': 'França',
    'IT': 'Itália', 'CA': 'Canadá', '??': 'país por determinar',
}
REDES_AFILIADAS = {'abc', 'cbs', 'nbc', 'fox', 'ctv', 'cbc', 'tva', 'global',
                   'citytv', 'src', 'noovo', 'v'}


def _sem_acentos(s):
    s = unicodedata.normalize('NFKD', s or '')
    return ''.join(c for c in s if not unicodedata.combining(c))


def canonico(nome):
    """Chave de identidade do canal: variantes e números preservados."""
    s = nome or ''
    # Prefixo de cidade das fontes brasileiras: "São Paulo/SP Telecine Action"
    s = re.sub(r'^[^/]{1,40}/[A-Za-z]{2}\s+', '', s)
    s = re.sub(r'[¹²³⁴⁵⁶⁷⁸⁹⁰\*†‡]', ' ', s)
    # Parênteses finais são marcadores de feed ou de língua: "France 24 (I)"
    while re.search(r'\([^)]*\)\s*$', s):
        s = re.sub(r'\([^)]*\)\s*$', '', s).strip()
    s = s.replace('+', ' plus ')
    # Separação CamelCase sem partir siglas: SporTV fica sportv,
    # SkySpMainEv separa em sky sp main ev
    s = re.sub(r'(?<=[a-zà-ÿ])(?=[A-ZÀ-Þ][a-zà-ÿ])', ' ', s)
    s = re.sub(r'(?<=[A-ZÀ-Þ])(?=[A-ZÀ-Þ][a-zà-ÿ])', ' ', s)
    s = _sem_acentos(s).lower()
    s = re.sub(r'[^a-z0-9]+', ' ', s).strip()
    s = re.sub(r'\b(hd|sd|4k|uhd|fhd)\b', '', s)
    s = ' '.join(t[:-2] if t.endswith('hd') and len(t) > 3 else t
                 for t in s.split())
    # Separação letra/número: sportv2 -> sportv 2, rtp1 -> rtp 1
    s = re.sub(r'(?<=[a-z])(?=[0-9])', ' ', s)
    s = re.sub(r'(?<=[0-9])(?=[a-z])', ' ', s)
    toks = [NUMEROS_PALAVRA.get(t, t) for t in s.split()]
    # Expansões de abreviaturas das fontes britânicas
    out = []
    i = 0
    while i < len(toks):
        t = toks[i]
        prev = out[-1] if out else ''
        if t == 'skysp':
            out += ['sky', 'sports']
        elif t == 'sp' and prev == 'sky':
            out.append('sports')
        elif t == 'mainev':
            out += ['main', 'event']
        elif t == 'ev' and prev == 'main':
            out.append('event')
        elif t == 'fball':
            out.append('football')
        elif t == 'pl' and prev == 'sports':
            out += ['premier', 'league']
        elif t == 'hor' and prev == 'fi':
            out.append('horror')
        elif t == 'mais' and prev == 'hbo':
            out.append('plus')
        else:
            out.append(t)
        i += 1
    toks = out
    if toks and toks[0] == 'the':
        toks = toks[1:]
    # Conjunções não distinguem canais: "Discovery Home and Health"
    if len(toks) >= 3:
        toks = [t for t in toks if t not in ('and', 'e', 'y', 'et', 'und')]
    # Qualificadores de feed no fim não mudam a identidade do canal
    while len(toks) > 1 and toks[-1] in TOKENS_FEED:
        toks.pop()
    return ' '.join(toks)


GENERICOS_FINAIS = {'tv', 'channel', 'television', 'dt'}
LINGUAS_FINAIS = {'english', 'francais', 'espanol', 'portugues', 'deutsch',
                  'italiano', 'ingles'}
PAIS_NOME_TOKENS = {
    'PT': ('portugal',), 'BR': ('brasil', 'brazil'), 'ES': ('espana', 'spain'),
    'FR': ('france', 'franca'), 'IT': ('italia', 'italy'),
    'GB': ('uk', 'gb'), 'CA': ('canada',),
}
BASES_PACOTE = ('mlb extra innings', 'nfl sunday ticket', 'nhl centre ice',
                'nhl center ice', 'nba league pass', 'canal live',
                'sky sport', 'directv mlb extra innings')


def variantes_chave(canon, pais):
    """Chaves candidatas por ordem de identidade, com justificação.

    Devolve lista de (chave, justificação, só_país). A chave exacta vem
    primeiro; as restantes são equivalências de nome que não mudam a
    variante do canal.
    """
    toks = canon.split()
    vars_ = [(canon, '', False)]
    vistos = {canon}

    def junta(chave, just, so_pais=False):
        if chave and chave not in vistos and chave != canon:
            vistos.add(chave)
            vars_.append((chave, just, so_pais))

    for alias, just in ALIAS_IDENTIDADE.get((pais, canon), []):
        junta(alias, just)
    if re.match(r'bbc [12] .+', canon):
        resto = canon.split(' ', 2)[2]
        nacoes = {'scotland': 'scotland', 'wales': 'wales',
                  'northern ireland': 'northern ireland',
                  'ni': 'northern ireland'}
        base = ' '.join(canon.split()[:2])
        if resto in nacoes:
            junta(f"{base} {nacoes[resto]}",
                  'variante nacional da BBC com marca própria')
        else:
            junta(base, 'região inglesa da BBC partilha o logótipo nacional')
    if canon.startswith('france 3 ') and pais == 'FR':
        junta('france 3', 'edição regional da France 3 partilha a marca France 3')
    if canon == 'bbc world':
        junta('bbc world news', 'BBC World é hoje BBC World News')
    t = list(toks)
    while len(t) > 1 and t[-1] in GENERICOS_FINAIS:
        t.pop()
    junta(' '.join(t), 'sufixo genérico TV ou Channel')
    if len(toks) > 1 and toks[0] in ('tv', 'rede'):
        junta(' '.join(toks[1:]), 'prefixo genérico TV ou Rede')
    for nome_pais in PAIS_NOME_TOKENS.get(pais, ()):
        if canon.endswith(' ' + nome_pais):
            junta(canon[:-(len(nome_pais) + 1)],
                  'feed localizado com a marca da rede no país', True)
    if len(toks) > 1 and toks[-1] in LINGUAS_FINAIS:
        junta(' '.join(toks[:-1]), 'versão linguística com a mesma marca')
    if 'intl' in toks:
        junta(' '.join('international' if x == 'intl' else x for x in toks),
              'abreviatura Intl.')
    if canon.endswith(' plus 1'):
        junta(canon[:-7], 'canal +1 partilha a marca do canal principal')
    for base in BASES_PACOTE:
        if canon.startswith(base + ' '):
            resto = canon[len(base) + 1:].split()
            if all(x.isdigit() or x in ('nfl', 'nhl', 'mlb', 'nba', 'feed',
                                         'mlbei', 'nhlci') for x in resto):
                junta(base, 'feed numerado do pacote com a marca do pacote')
    return vars_


def familia(canon):
    """Base familiar: canónico sem números finais de feed.

    Afiliadas de rede partilham a família da rede: CTV Winnipeg e
    CTV Yorkton são família CTV.
    """
    toks = canon.split()
    if toks and toks[0] in REDES_AFILIADAS:
        if toks[0] == 'ctv' and len(toks) > 1 and toks[1] == '2':
            return 'ctv 2'
        return toks[0]
    while len(toks) > 1 and toks[-1].isdigit():
        toks.pop()
    return ' '.join(toks)


def pais_do_id(cid):
    if '.' in cid:
        tok = cid.rsplit('.', 1)[-1].lower()
        return PAIS_POR_TOKEN.get(tok, '??')
    return '??'


# ---------------------------------------------------------------------------
# Fontes
# ---------------------------------------------------------------------------

class Fontes:
    def __init__(self, caminho_indice, caminho_inventario):
        idx = json.load(open(caminho_indice, encoding='utf-8'))
        self.por_id = idx['por_id']
        self.id_minusculas = {k.lower(): k for k in self.por_id}
        # canónico -> [(id iptv, entrada)] por país e global, com
        # chaves variantes de nome e chave compacta (sem espaços)
        self.por_canon_pais = defaultdict(list)
        self.por_canon = defaultdict(list)
        self.por_compacto_pais = defaultdict(list)
        self.por_compacto = defaultdict(list)
        self.canonicos_conhecidos = set()
        for cid, e in self.por_id.items():
            nomes = [e['nome']] + (e.get('nomes_alternativos') or [])
            pais = (e.get('pais') or '').upper()
            vistos = set()
            for nm in nomes:
                c = canonico(nm)
                if not c or c in vistos:
                    continue
                vistos.add(c)
                self.canonicos_conhecidos.add(c)
                self.por_canon[c].append((cid, e))
                self.por_canon_pais[(pais, c)].append((cid, e))
                comp = c.replace(' ', '')
                self.por_compacto[comp].append((cid, e))
                self.por_compacto_pais[(pais, comp)].append((cid, e))
        inv = json.load(open(caminho_inventario, encoding='utf-8'))
        self.tvlogos = {}
        for pasta, entradas in inv['paises'].items():
            mapa = defaultdict(list)
            for e in entradas:
                c = canonico(e['nome_normalizado'])
                # tokens de apresentação não fazem parte da identidade
                toks = [t for t in c.split()
                        if t not in ('hz', 'icon', 'bug', 'alt', 'white',
                                     'light', 'color', 'colour', 'flat',
                                     'framed', 'horizontal', 'square')]
                c2 = ' '.join(toks)
                e2 = dict(e)
                e2['canonico'] = c2
                e2['apresentacao'] = c
                mapa[c2].append(e2)
                self.canonicos_conhecidos.add(c2)
            self.tvlogos[pasta] = mapa

    def entrada_por_id_epg(self, cid_epg, canon, pais):
        """Procura entrada iptv-org por identificador construído do EPG."""
        candidatos = []
        base = cid_epg
        # ids EPG brasileiros com prefixo de cidade: fica só a parte do canal
        if '..' in base:
            base = base.rsplit('..', 1)[-1]
        candidatos.append(base)
        if base.endswith('2') and '.' in base:
            candidatos.append(base[:-1]) # us2 -> us, ca2 -> ca
        # id construído do nome canónico: "telecine action" -> TelecineAction.br
        if pais != '??':
            sufixo = {'GB': 'uk'}.get(pais, pais.lower())
            compacto = ''.join(t.capitalize() if not t.isdigit() else t
                               for t in canon.split())
            candidatos.append(f'{compacto}.{sufixo}')
            compacto2 = canon.replace(' ', '')
            candidatos.append(f'{compacto2}.{sufixo}')
        for cand in candidatos:
            real = self.id_minusculas.get(cand.lower())
            if real:
                e = self.por_id[real]
                # identidade confirmada: nome canónico igual e país igual
                nomes = [e['nome']] + (e.get('nomes_alternativos') or [])
                if any(canonico(n) == canon for n in nomes) and \
                        (e.get('pais') or '').upper() == pais:
                    return real, e
        return None, None

    def candidatos_tvlogos(self, canon, pais):
        """Ficheiros tv-logos com identidade igual, país primeiro."""
        resultado = []
        pastas = []
        if pais in PASTA_TVLOGOS:
            pastas.append((PASTA_TVLOGOS[pais], 'tv-logos do país'))
        pastas.append(('international', 'tv-logos international'))
        for pasta, rotulo in pastas:
            mapa = self.tvlogos.get(pasta, {})
            entradas = list(mapa.get(canon, []))
            if not entradas:
                comp = canon.replace(' ', '')
                for chave, lista in mapa.items():
                    if chave.replace(' ', '') == comp:
                        entradas = list(lista)
                        break

            def nota(e):
                ap = e['apresentacao'].split()
                n = 0
                if 'bug' in ap:
                    n += 100
                if 'icon' in ap:
                    n += 40
                if 'alt' in ap:
                    n += 30
                if any(t.isdigit() and len(t) == 4 for t in ap):
                    n += 100 # logótipo com ano: marca antiga
                if 'logo' in ap:
                    n += 50
                if 'hz' in ap:
                    n += 5
                if 'white' in ap or 'light' in ap:
                    n += 8
                if e['ficheiro'].lower().endswith('.svg'):
                    n += 2
                return n

            entradas = [e for e in entradas if nota(e) < 100]
            entradas.sort(key=nota)
            for e in entradas[:4]:
                resultado.append((e['url'], rotulo, e['ficheiro']))
        return resultado


# ---------------------------------------------------------------------------
# Verificação de endereços
# ---------------------------------------------------------------------------

MAGIAS = [
    (b'\x89PNG\r\n\x1a\n', 'image/png'),
    (b'\xff\xd8\xff', 'image/jpeg'),
    (b'GIF87a', 'image/gif'),
    (b'GIF89a', 'image/gif'),
    (b'RIFF', 'image/webp'),
]


def verificar_url(url):
    """Uma tentativa: GET leve com leitura mínima. Devolve dict de estado."""
    try:
        pedido = urllib.request.Request(url, headers={
            'User-Agent': 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 '
                          '(KHTML, like Gecko) Chrome/126.0 Safari/537.36',
            'Accept': 'image/avif,image/webp,image/png,image/*,*/*;q=0.5',
        })
        with urllib.request.urlopen(pedido, timeout=TEMPO_LIMITE) as resp:
            estado = resp.status
            tipo = (resp.headers.get('Content-Type') or '').split(';')[0].strip().lower()
            corpo = resp.read(8192)
            final = resp.geturl()
        if not (200 <= estado < 300):
            return {'ok': False, 'estado': estado, 'tipo': tipo,
                    'motivo': f'HTTP {estado}'}
        if not corpo:
            return {'ok': False, 'estado': estado, 'tipo': tipo,
                    'motivo': 'resposta vazia'}
        magia = None
        for m, t in MAGIAS:
            if corpo.startswith(m):
                magia = t
                break
        if magia is None and (b'<svg' in corpo[:2048].lower() or
                              corpo.lstrip().startswith(b'<?xml')):
            magia = 'image/svg+xml'
        if magia or tipo.startswith('image/'):
            return {'ok': True, 'estado': estado, 'tipo': magia or tipo,
                    'motivo': 'imagem confirmada', 'final': final}
        return {'ok': False, 'estado': estado, 'tipo': tipo,
                'motivo': f'resposta não é imagem ({tipo or "sem tipo"})'}
    except urllib.error.HTTPError as e:
        return {'ok': False, 'estado': e.code, 'tipo': '',
                'motivo': f'HTTP {e.code}'}
    except Exception as e: # timeout, DNS, TLS, ligação recusada
        return {'ok': False, 'estado': None, 'tipo': '',
                'motivo': f'{type(e).__name__}: {e}'[:160]}


def verificar_lote(urls, rotulo, cache=None):
    """Verifica endereços únicos; reutiliza cache com menos de 7 dias."""
    import time
    unicos = sorted({u for u in urls if u})
    resultados = {}
    agora = time.time()
    por_verificar = []
    reutilizados = 0
    for u in unicos:
        entrada = (cache or {}).get(u)
        if entrada and agora - entrada.get('quando', 0) < 7 * 86400:
            resultados[u] = {k: entrada[k] for k in
                             ('ok', 'estado', 'tipo', 'motivo')}
            reutilizados += 1
        else:
            por_verificar.append(u)
    print(f'[verificação] {rotulo}: {len(unicos)} endereços únicos, '
          f'{reutilizados} do cache, {len(por_verificar)} por verificar',
          file=sys.stderr)
    feitos = 0
    if por_verificar:
        with ThreadPoolExecutor(max_workers=MAX_CONCORRENCIA) as pool:
            for url, res in zip(por_verificar,
                                pool.map(verificar_url, por_verificar)):
                resultados[url] = res
                if cache is not None:
                    cache[url] = {**res, 'quando': agora}
                feitos += 1
                if feitos % 400 == 0:
                    print(f'[verificação] {rotulo}: {feitos}/'
                          f'{len(por_verificar)}', file=sys.stderr)
    ok = sum(1 for r in resultados.values() if r['ok'])
    print(f'[verificação] {rotulo}: {ok} com imagem, '
          f'{len(resultados) - ok} sem sucesso', file=sys.stderr)
    return resultados


# ---------------------------------------------------------------------------
# Análise do ícone actual
# ---------------------------------------------------------------------------

PADROES_GENERICOS = ('generic_sources', 'clear-192', '/generic/',
                     'placeholder', 'noimage', 'no-image', 'no_image',
                     'sem-logo', 'sem_logo', 'default-logo', 'default_logo')
TOKENS_FICHEIRO_IGNORAR = {'ll', 'square', 'epg', 'logo', 'icon', 'hz',
                           'bug', 'alt', 'white', 'light', 'color',
                           'colour', 'default', 'new', 'img', 'image'}


def bem_formado(src):
    if not src or not isinstance(src, str):
        return False
    if any(c in src for c in ' \t\n<>"\''):
        return False
    try:
        p = urllib.parse.urlparse(src)
    except ValueError:
        return False
    if p.scheme not in ('http', 'https'):
        return False
    if not p.netloc or ':' in p.netloc.rsplit(':', 1)[-1] and \
            not p.netloc.rsplit(':', 1)[-1].isdigit():
        # host com "https:" colado ou porta inválida
        if 'https' in p.netloc or 'http' in p.netloc:
            return False
    if src.count('://') > 1:
        return False
    return True


def extrair_reparacoes(src):
    """Endereços completos dentro de um src mal formado, por ordem.

    Os valores srcset da cdn.sincroguia.tv trazem o endereço .webp,
    que responde 404, e o endereço .jpg do elemento img colado, que
    responde com imagem. Ambos são do mesmo canal e ambos passam
    por verificação real antes de entrar.
    """
    if not src:
        return []
    tokens = [t for t in re.findall(r'https?://[^\s"\']+', src)
              if bem_formado(t)]
    resultado = []
    if tokens:
        p = urllib.parse.urlparse(tokens[0])
        base = f'{p.scheme}://{p.netloc}'
        for m in re.finditer(r'src="(/[^"]+)"', src):
            cand = base + m.group(1)
            if bem_formado(cand) and cand not in resultado:
                resultado.append(cand)
    for t in tokens:
        if t not in resultado and t != src:
            resultado.append(t)
    return resultado


def canonico_ficheiro(url):
    """Identidade legível do nome do ficheiro, ou None se opaco."""
    try:
        p = urllib.parse.urlparse(url)
    except ValueError:
        return None
    nomes = []
    qs = urllib.parse.parse_qs(p.query)
    for chave in ('sourceUri', 'source', 'url'):
        for v in qs.get(chave, []):
            nomes.append(urllib.parse.unquote(v).rsplit('/', 1)[-1])
    nomes.append(urllib.parse.unquote(p.path).rsplit('/', 1)[-1])
    for nome in nomes:
        stem = re.sub(r'\.(png|jpe?g|gif|webp|svg)$', '', nome, flags=re.I)
        stem = re.sub(r'\.(webp|png|jpg)$', '', stem, flags=re.I)
        if not stem or re.fullmatch(r'[0-9a-f-]{20,}', stem.lower()):
            continue
        if re.match(r'(s\d|skychb|gnlzzgg)', stem.lower()):
            continue # identificador opaco da fonte (Gracenote, Sky)
        if re.fullmatch(r'[0-9]+', stem):
            continue
        toks = [t for t in re.split(r'[^a-z0-9]+', _sem_acentos(stem).lower())
                if t and t not in TOKENS_FICHEIRO_IGNORAR
                and not re.fullmatch(r'(h|w|v)\d+', t)
                and not re.fullmatch(r's\d{4,}', t)]
        if not toks:
            continue
        c = canonico(' '.join(toks))
        if c:
            return c
    return None


def host_de(url):
    try:
        return urllib.parse.urlparse(url or '').netloc or '(sem host)'
    except ValueError:
        return '(host inválido)'


# ---------------------------------------------------------------------------
# Leitura do EPG
# ---------------------------------------------------------------------------

def ler_canais(caminho):
    canais = []
    with gzip.open(caminho, 'rb') as f:
        for _ev, el in ET.iterparse(f, events=('end',)):
            if el.tag == 'channel':
                nomes = [(dn.text or '') for dn in el.findall('display-name')]
                icones = [ic.get('src') for ic in el.findall('icon')]
                canais.append({
                    'id': el.get('id', ''),
                    'nomes': nomes,
                    'nome': nomes[0] if nomes else el.get('id', ''),
                    'icones': [s for s in icones if s],
                    'n_icones': len(icones),
                })
                el.clear()
            elif el.tag == 'programme':
                break
    return canais


def escrever_saida(entrada, saida, decisoes):
    """Reescreve o EPG com os ícones decididos; programas intactos."""
    with gzip.open(entrada, 'rb') as fin, \
            gzip.open(saida, 'wb') as fout:
        fout.write(b"<?xml version='1.0' encoding='utf-8'?>\n")
        contexto = ET.iterparse(fin, events=('start', 'end'))
        raiz_aberta = False
        for ev, el in contexto:
            if ev == 'start' and el.tag == 'tv' and not raiz_aberta:
                attrs = ''.join(f' {k}="{ET._escape_attrib(v)}"'
                                for k, v in el.attrib.items())
                fout.write(f'<tv{attrs}>\n'.encode('utf-8'))
                raiz_aberta = True
            elif ev == 'end' and el.tag == 'channel':
                cid = el.get('id', '')
                dec = decisoes.get(cid)
                for ic in el.findall('icon'):
                    el.remove(ic)
                if dec and dec.get('url'):
                    novo = ET.Element('icon', {'src': dec['url']})
                    # ícone logo depois dos display-name
                    pos = 0
                    for i, filho in enumerate(el):
                        if filho.tag == 'display-name':
                            pos = i + 1
                    el.insert(pos, novo)
                fout.write(ET.tostring(el, encoding='utf-8') + b'\n')
                el.clear()
            elif ev == 'end' and el.tag == 'programme':
                fout.write(ET.tostring(el, encoding='utf-8') + b'\n')
                el.clear()
        fout.write(b'</tv>\n')


# ---------------------------------------------------------------------------
# Resolução
# ---------------------------------------------------------------------------

def gerar_candidatos(canal, fontes, bons_mesmo_ficheiro):
    """Lista ordenada de (url, fonte, detalhe) com identidade verificada."""
    canon = canal['canonico']
    pais = canal['pais']
    cands = []
    vistos = set()

    def junta(url, fonte, detalhe=''):
        if url and url not in vistos:
            vistos.add(url)
            cands.append((url, fonte, detalhe))

    def junta_entradas(entradas, fonte, just, limite=2):
        for cid_iptv, e in entradas[:limite]:
            for lg in e['logos'][:2]:
                junta(lg['url'], fonte,
                      cid_iptv + (f'; {just}' if just else ''))

    chaves = variantes_chave(canon, pais)
    # 1. iptv-org por identificador
    real, entrada = fontes.entrada_por_id_epg(canal['id'], canon, pais)
    if entrada:
        for lg in entrada['logos'][:3]:
            junta(lg['url'], 'iptv-org por identificador', real)
    # 2. iptv-org por nome e país, por chave variante e chave compacta
    for chave, just, _so_pais in chaves:
        junta_entradas(fontes.por_canon_pais.get((pais, chave), []),
                       'iptv-org por nome e país', just)
        junta_entradas(fontes.por_compacto_pais.get(
            (pais, chave.replace(' ', '')), []),
            'iptv-org por nome e país', just)
    # 3. tv-logos do país e international
    for chave, just, _so_pais in chaves:
        for url, rotulo, ficheiro in fontes.candidatos_tvlogos(chave, pais):
            junta(url, rotulo, ficheiro + (f'; {just}' if just else ''))
    # 4. Ícone verificado de outro canal do mesmo ficheiro com a mesma
    # identidade e o mesmo país
    for url, detalhe in bons_mesmo_ficheiro.get((pais, canon), []):
        junta(url, 'mesmo ficheiro, mesma identidade', detalhe)
    # 5. iptv-org por nome de outro país, só depois das fontes do país:
    # marca internacional sem versão nacional verificada
    for chave, just, so_pais in chaves:
        if so_pais:
            continue
        entradas = [x for x in fontes.por_canon.get(chave, [])
                    if (x[1].get('pais') or '').upper() != pais]
        entradas += [x for x in fontes.por_compacto.get(
            chave.replace(' ', ''), [])
            if (x[1].get('pais') or '').upper() != pais]
        for cid_iptv, e in entradas[:2]:
            pais_e = (e.get('pais') or '').upper()
            for lg in e['logos'][:2]:
                junta(lg['url'], 'iptv-org por nome (outro país)',
                      f'{cid_iptv} ({pais_e}); sem versão nacional nas '
                      f'fontes' + (f'; {just}' if just else ''))
    return cands


def candidato_rede(canal, fontes):
    """Logótipo de rede para afiliada sem marca local verificada."""
    canon = canal['canonico']
    toks = canon.split()
    if canal['pais'] not in ('US', 'CA') or not toks:
        return []
    if toks[0] not in REDES_AFILIADAS:
        return []
    rede = toks[0]
    if len(toks) > 1 and toks[1] == '2' and rede == 'ctv':
        rede = 'ctv 2'
    cands = []
    for cid_iptv, e in fontes.por_canon_pais.get((canal['pais'], rede), [])[:1]:
        for lg in e['logos'][:2]:
            cands.append((lg['url'], 'marca de rede (iptv-org)', cid_iptv))
    for url, _r, ficheiro in fontes.candidatos_tvlogos(rede, canal['pais']):
        cands.append((url, 'marca de rede (tv-logos)', ficheiro))
    return cands


def baixar_completo(url, limite=8 * 1024 * 1024):
    """Descarrega a imagem completa para conferência de hash."""
    try:
        pedido = urllib.request.Request(url, headers={
            'User-Agent': 'Mozilla/5.0 (X11; Linux x86_64) '
                          'AppleWebKit/537.36 (KHTML, like Gecko) '
                          'Chrome/126.0 Safari/537.36',
            'Accept': 'image/avif,image/webp,image/png,image/*,*/*;q=0.5',
        })
        with urllib.request.urlopen(pedido, timeout=TEMPO_LIMITE) as resp:
            if not (200 <= resp.status < 300):
                return None
            dados = resp.read(limite + 1)
        if not dados or len(dados) > limite:
            return None
        for m, _t in MAGIAS:
            if dados.startswith(m):
                return dados
        if b'<svg' in dados[:2048].lower() or \
                dados.lstrip().startswith(b'<?xml'):
            return dados
        return None
    except Exception:  # noqa: BLE001
        return None


def _ficheiro_saneado(cid):
    n = unicodedata.normalize('NFKD', cid).encode(
        'ascii', 'ignore').decode()
    return re.sub(r'[^A-Za-z0-9._-]', '-', n) + '.png'


def ficheiro_guardado(canal, manifest, logos_dir, pacote):
    """Ficheiro de logótipo existente na pasta para o canal.

    Devolve (caminho_relativo, url) ou (None, None). Leitura apenas:
    nenhum ficheiro é criado.
    """
    if not logos_dir:
        return None, None
    cid = canal['id']
    candidatos = []
    entrada = (manifest or {}).get(cid, {})
    ficheiro = entrada.get('ficheiro')
    if ficheiro:
        pasta = 'vodafone' if ficheiro.endswith('.pt.png') \
            else 'white-logos'
        candidatos.append(f'{pasta}/{ficheiro}')
        if pacote:
            candidatos.append(f'{pacote}/{ficheiro}')
    if pacote:
        candidatos.append(f'{pacote}/{cid}.png')
        candidatos.append(f'{pacote}/{_ficheiro_saneado(cid)}')
    for rel in candidatos:
        if os.path.exists(os.path.join(logos_dir, rel)):
            return rel, f'{RAW_LOGOS}/{rel}'
    return None, None


def decisoes_mecanicas(canais, correccoes, verif, manifest,
                       logos_dir, pacote):
    """Decisões do modo mecânico: leitura apenas, sem substituição
    por qualidade e sem criação. Correcção registada tem prioridade
    absoluta; perante falha da correcção mantém-se o guardado e
    nunca entra a fonte defeituosa registada nem candidato de
    qualidade."""
    decisoes = {}
    rel = {'modo': 'mecanico', 'candidatos_auditoria_mensal': [],
           'quebras_endereco_morto': [], 'correccoes_aplicadas': [],
           'correccoes_inacessiveis': [], 'sem_logotipo': [],
           'texto_perante_oficial_existente': []}

    def primeiro_verificado(cands):
        for url, fonte, detalhe in cands or []:
            if url and verif.get(url, {}).get('ok'):
                return url, fonte, detalhe
        return None

    for c in canais:
        dec = {'url': None, 'fonte': None, 'detalhe': '', 'categoria': '',
               'problema': c['problema'], 'nota': c['nota_rede']}
        rel_guardado, url_guardado = ficheiro_guardado(
            c, manifest, logos_dir, pacote)
        candidato = primeiro_verificado(c.get('candidatos'))
        if candidato is None:
            candidato = primeiro_verificado(c.get('candidatos_rede'))
        vman = manifest.get(c['id'], {})
        e_texto = vman.get('origem') in ('criado', 'criado-numerado') \
            or bool(vman.get('nome_texto'))
        if e_texto and candidato:
            rel['texto_perante_oficial_existente'].append(c['id'])
            rel['candidatos_auditoria_mensal'].append({
                'canal_id': c['id'], 'nome_exibicao': c['nome'],
                'problema': 'texto perante oficial existente',
                'candidato_url': candidato[0], 'fonte': candidato[1],
                'detalhe': candidato[2]})
        if c['id'] in correccoes:
            reg = correccoes[c['id']]
            # hash do ficheiro guardado na pasta, quando existe
            hash_guardado = None
            if rel_guardado and logos_dir:
                _pg = os.path.join(logos_dir, rel_guardado)
                if os.path.exists(_pg):
                    hash_guardado = hashlib.sha256(
                        open(_pg, 'rb').read()).hexdigest()
            if reg.get('url') is None:
                dec['categoria'] = 'sem logótipo correcto'
                dec['razao'] = reg.get('razao') or (
                    'correcção registada: sem logótipo correcto')
                rel['correccoes_aplicadas'].append({
                    'canal_id': c['id'], 'resultado': 'sem logótipo',
                    'razao': dec['razao']})
                rel['sem_logotipo'].append({
                    'canal_id': c['id'], 'nome_exibicao': c['nome'],
                    'pacote': pacote, 'razao': dec['razao']})
            else:
                dados = baixar_completo(reg['url'])
                sha = hashlib.sha256(dados).hexdigest() if dados else None
                defeituosa = False
                if _lm is not None:
                    defeituosa = _lm.url_e_defeituosa_registada(
                        reg['url'], reg, sha)
                ok = bool(dados) and not defeituosa and (
                    not reg.get('hash_corrigido')
                    or sha == reg['hash_corrigido'])
                if ok:
                    # endereço do ficheiro guardado quando o ficheiro
                    # na pasta já é o corrigido; sem ficheiro
                    # corrigido na pasta fica o endereço registado e
                    # a garantia mecânica da construção retira o
                    # ícone perante ficheiro corrigido em falta
                    _url_aplicada = url_guardado \
                        if url_guardado and hash_guardado == sha \
                        else reg['url']
                    dec.update(url=_url_aplicada,
                               fonte=reg.get('fonte', 'correcção visual'),
                               detalhe=reg.get('razao', ''),
                               categoria='correcção registada aplicada')
                    rel['correccoes_aplicadas'].append({
                        'canal_id': c['id'], 'url': _url_aplicada,
                        'sha256': sha, 'razao': reg.get('razao', '')})
                else:
                    # Nunca reverter para a fonte defeituosa: o
                    # endereço actual nunca se mantém perante
                    # correcção registada; o ficheiro guardado só
                    # se mantém quando o hash prova ser o corrigido
                    # (ou, sem hash corrigido registado, quando não
                    # é o defeituoso registado).
                    mantido = None
                    if url_guardado and hash_guardado:
                        if reg.get('hash_corrigido'):
                            if hash_guardado == reg['hash_corrigido']:
                                mantido = url_guardado
                        elif _lm is None or not \
                                _lm.url_e_defeituosa_registada(
                                    url_guardado, reg, hash_guardado):
                            mantido = url_guardado
                    dec.update(
                        url=mantido,
                        fonte='ficheiro corrigido guardado mantido '
                              'perante correcção inacessível'
                        if mantido else None,
                        categoria='correcção registada inacessível: '
                                  'guardado mantido' if mantido else
                                  'correcção registada inacessível: '
                                  'sem logótipo')
                    if not mantido:
                        dec['razao'] = ('correcção registada '
                                        'inacessível e sem ficheiro '
                                        'corrigido guardado na pasta')
                        rel['sem_logotipo'].append({
                            'canal_id': c['id'],
                            'nome_exibicao': c['nome'],
                            'pacote': pacote, 'razao': dec['razao']})
                    rel['correccoes_inacessiveis'].append({
                        'canal_id': c['id'], 'url': reg['url'],
                        'sha256_obtido': sha,
                        'hash_esperado': reg.get('hash_corrigido'),
                        'guardado_mantido': mantido})
        elif c['problema'] is None and not c['nota_rede']:
            dec.update(url=c['url_actual_ok'],
                       fonte='ícone actual mantido',
                       categoria='correcto mantido')
        elif c['problema'] == 'src mal formado reparado':
            dec.update(url=c['url_actual_ok'],
                       fonte='reparação do src actual (srcset)',
                       categoria='reparado')
        else:
            if c['problema'] == 'endereço morto':
                rel['quebras_endereco_morto'].append({
                    'canal_id': c['id'], 'nome_exibicao': c['nome'],
                    'url_morta': c['src'],
                    'guardado': rel_guardado})
            if candidato:
                rel['candidatos_auditoria_mensal'].append({
                    'canal_id': c['id'], 'nome_exibicao': c['nome'],
                    'problema': c['problema'] or c['nota_rede'],
                    'candidato_url': candidato[0],
                    'fonte': candidato[1], 'detalhe': candidato[2]})
            if c['url_actual_ok']:
                dec.update(url=c['url_actual_ok'],
                           fonte='guardado mantido: candidato para '
                                 'auditoria mensal',
                           categoria='guardado mantido com candidato')
            elif url_guardado:
                dec.update(url=url_guardado,
                           fonte='ficheiro guardado na pasta',
                           detalhe=rel_guardado,
                           categoria='guardado da pasta aplicado')
            else:
                dec['categoria'] = 'sem logótipo correcto'
                dec['razao'] = (
                    f"{c['problema'] or 'sem ícone'}; sem ficheiro "
                    f"guardado na pasta")
                rel['sem_logotipo'].append({
                    'canal_id': c['id'], 'nome_exibicao': c['nome'],
                    'pacote': pacote, 'razao': dec['razao']})
        decisoes[c['id']] = dec
        c['decisao'] = dec
    return decisoes, rel


def resolver(caminho_entrada, caminho_saida, caminho_relatorio,
             caminho_indice, caminho_inventario, caminho_correccoes=None,
             caminho_cache=None, modo='legado', caminho_manifest=None,
             logos_dir=None, pacote=None, caminho_relatorio_json=None):
    fontes = Fontes(caminho_indice, caminho_inventario)
    manifest = {}
    if caminho_manifest and os.path.exists(caminho_manifest):
        try:
            manifest = json.load(open(caminho_manifest, encoding='utf-8'))
        except (OSError, ValueError):
            manifest = {}
    cache = {}
    if caminho_cache:
        try:
            cache = json.load(open(caminho_cache, encoding='utf-8'))
        except (OSError, ValueError):
            cache = {}
    correccoes = {}
    if caminho_correccoes:
        if _lm is not None:
            correccoes = _lm.carregar_correccoes(caminho_correccoes)
        else:
            bruto = json.load(open(caminho_correccoes, encoding='utf-8'))
            correccoes = {cid: {'url': r.get('url'),
                                'fonte': r.get('fonte', 'correcção visual'),
                                'razao': r.get('razao') or r.get('nota', ''),
                                'data_registo': r.get('data_registo'),
                                'hash_corrigido': r.get('hash_corrigido'),
                                'origem_defeituosa':
                                    r.get('origem_defeituosa'),
                                'hash_defeituoso':
                                    r.get('hash_defeituoso'),
                                'ficheiro': r.get('ficheiro')}
                          for cid, r in bruto.items()}
    canais = ler_canais(caminho_entrada)
    for c in canais:
        c['pais'] = pais_do_id(c['id'])
        c['canonico'] = canonico(c['nome'])
        c['familia'] = familia(c['canonico'])
        c['src'] = c['icones'][0] if c['icones'] else None
    total = len(canais)
    print(f'[leitura] {total} canais', file=sys.stderr)

    # Partilha de ícones entre famílias diferentes
    por_url = defaultdict(list)
    for c in canais:
        if c['src']:
            por_url[c['src']].append(c)
    partilha_familias = {}
    for url, grupo in por_url.items():
        fams = {g['familia'] for g in grupo}
        canons = {g['canonico'] for g in grupo}
        partilha_familias[url] = (fams, canons)

    # Fase 1: verificar ícones actuais bem formados e reparações
    urls_fase1 = []
    for c in canais:
        src = c['src']
        if not src:
            continue
        if bem_formado(src):
            urls_fase1.append(src)
        else:
            reps = extrair_reparacoes(src)
            c['reparacoes'] = reps
            urls_fase1 += reps
    verif = verificar_lote(urls_fase1, 'ícones actuais', cache)

    # Análise de correspondência do ícone actual
    for c in canais:
        src = c['src']
        c['problema'] = None # None = correcto
        c['nota_rede'] = None
        c['url_actual_ok'] = None
        if not src:
            c['problema'] = 'sem ícone'
            continue
        generico = any(p in src for p in PADROES_GENERICOS)
        if not bem_formado(src):
            if generico:
                c['problema'] = 'ícone genérico partilhado'
            else:
                rep_ok = next((r for r in c.get('reparacoes', [])
                               if verif.get(r, {}).get('ok')), None)
                if rep_ok:
                    c['url_actual_ok'] = rep_ok
                    c['problema'] = 'src mal formado reparado'
                else:
                    c['problema'] = 'src mal formado'
            continue
        fams, canons = partilha_familias.get(src, ({c['familia']}, {c['canonico']}))
        if generico or len(fams) > 1:
            # Indicativos de estações afiliadas da mesma rede partilham
            # a marca da rede: CBVT, CBFT e CKTM são Radio-Canada
            grupo = por_url.get(src, [])
            indicativos = grupo and all(
                re.fullmatch(r'[a-z]{3,5}( dt)?', g['canonico'])
                for g in grupo) and c['pais'] in ('CA', 'US')
            if indicativos and not generico and \
                    verif.get(src, {}).get('ok'):
                c['url_actual_ok'] = src
                c['nota_rede'] = ('marca de rede por falta de marca '
                                  'local verificada')
            else:
                c['problema'] = 'ícone genérico partilhado'
            continue
        cf = canonico_ficheiro(src)
        if cf and cf in MARCAS_ANTIGAS and cf != c['canonico']:
            c['problema'] = f'marca antiga ou de outro serviço no ficheiro ({cf})'
            continue
        if cf and cf in fontes.canonicos_conhecidos and cf != c['canonico']:
            c['problema'] = f'ficheiro de outro canal ({cf})'
            continue
        if not verif.get(src, {}).get('ok'):
            c['problema'] = 'endereço morto'
            continue
        c['url_actual_ok'] = src
        if len(canons) > 1:
            pacote = any(k in c['familia'] for k in
                         ('extra innings', 'sunday ticket', 'centre ice',
                          'center ice', 'league pass'))
            c['nota_rede'] = ('logótipo do pacote, correcto para os feeds '
                              'numerados do pacote' if pacote else
                              'marca de rede por falta de marca local verificada')
    # Canais bons do mesmo ficheiro, por identidade e país
    bons = defaultdict(list)
    for c in canais:
        if c['url_actual_ok'] and c['problema'] is None and not c['nota_rede']:
            bons[(c['pais'], c['canonico'])].append(
                (c['url_actual_ok'], c['id']))

    # Fase 2: candidatos para quem precisa. No modo mecânico os
    # candidatos servem de registo para a auditoria mensal e nunca
    # substituem logótipo guardado; canais com logótipo de texto no
    # manifesto entram para assinalar oficial existente.
    def _e_texto(c):
        v = manifest.get(c['id'], {})
        return v.get('origem') in ('criado', 'criado-numerado') or \
            bool(v.get('nome_texto'))

    precisam = [c for c in canais
                if c['problema'] not in (None, 'src mal formado reparado')
                or c['nota_rede'] or c['id'] in correccoes
                or (modo == 'mecanico' and _e_texto(c))]
    urls_fase2 = []
    for c in precisam:
        cands = gerar_candidatos(c, fontes, bons)
        if c['id'] in correccoes and modo != 'mecanico':
            cor = correccoes[c['id']]
            cands = [(cor.get('url'), cor.get('fonte', 'correcção visual'),
                      cor.get('razao', ''))] + cands
        c['candidatos'] = cands
        c['candidatos_rede'] = candidato_rede(c, fontes)
        urls_fase2 += [u for u, _f, _d in cands]
        urls_fase2 += [u for u, _f, _d in c['candidatos_rede']]
    verif.update(verificar_lote(
        [u for u in urls_fase2 if u not in verif], 'substitutos', cache))
    if caminho_cache:
        json.dump(cache, open(caminho_cache, 'w', encoding='utf-8'))

    # Decisões
    if modo == 'mecanico':
        decisoes, rel_mecanico = decisoes_mecanicas(
            canais, correccoes, verif, manifest, logos_dir, pacote)
        escrever_saida(caminho_entrada, caminho_saida, decisoes)
        escrever_relatorio(caminho_relatorio, caminho_entrada, canais,
                           verif, fontes)
        if caminho_relatorio_json:
            with open(caminho_relatorio_json, 'w',
                      encoding='utf-8') as fh:
                json.dump(rel_mecanico, fh, ensure_ascii=False, indent=1)
        return canais, decisoes, verif
    decisoes = {}
    for c in canais:
        dec = {'url': None, 'fonte': None, 'detalhe': '', 'categoria': '',
               'problema': c['problema'], 'nota': c['nota_rede']}
        if c['problema'] is None and not c['nota_rede'] \
                and c['id'] not in correccoes:
            dec.update(url=c['url_actual_ok'], fonte='ícone actual mantido',
                       categoria='correcto mantido')
        elif c['problema'] == 'src mal formado reparado':
            dec.update(url=c['url_actual_ok'],
                       fonte='reparação do src actual (srcset)',
                       categoria='reparado')
        else:
            escolhido = None
            for url, fonte, detalhe in c.get('candidatos', []):
                if url is None:
                    # correcção visual: ícone actual é de outro canal e
                    # não há substituto verificado; fica sem logótipo
                    escolhido = (None, fonte, detalhe)
                    break
                if verif.get(url, {}).get('ok'):
                    escolhido = (url, fonte, detalhe)
                    break
            if escolhido and escolhido[0] is None:
                dec['categoria'] = 'sem logótipo correcto'
                dec['razao'] = escolhido[2] or (
                    'ícone actual de outro canal, confirmado por '
                    'inspecção visual, sem substituto verificado')
            elif escolhido:
                url, fonte, detalhe = escolhido
                if c['nota_rede'] and c['problema'] is None:
                    cat = 'marca própria substitui marca de rede'
                elif c['problema'] == 'sem ícone':
                    cat = 'preenchido'
                elif c['problema'] == 'endereço morto':
                    cat = 'substituído por endereço morto'
                else:
                    cat = 'substituído por erro de correspondência'
                dec.update(url=url, fonte=fonte, detalhe=detalhe,
                           categoria=cat, nota=None)
            elif c['url_actual_ok'] and c['nota_rede']:
                dec.update(url=c['url_actual_ok'],
                           fonte='ícone actual mantido com nota',
                           categoria='rede ou pacote com nota')
            else:
                rede_ok = None
                for url, fonte, detalhe in c.get('candidatos_rede', []):
                    if verif.get(url, {}).get('ok'):
                        rede_ok = (url, fonte, detalhe)
                        break
                if rede_ok:
                    dec.update(url=rede_ok[0], fonte=rede_ok[1],
                               detalhe=rede_ok[2],
                               categoria='rede ou pacote com nota',
                               nota='marca de rede por falta de marca local verificada')
                else:
                    dec['categoria'] = 'sem logótipo correcto'
                    dec['razao'] = razao_sem_logo(c, verif)
        decisoes[c['id']] = dec
        c['decisao'] = dec

    escrever_saida(caminho_entrada, caminho_saida, decisoes)
    escrever_relatorio(caminho_relatorio, caminho_entrada, canais, verif,
                       fontes)
    return canais, decisoes, verif


def razao_sem_logo(canal, verif):
    cands = canal.get('candidatos', [])
    if cands:
        mortos = sum(1 for u, _f, _d in cands if not verif.get(u, {}).get('ok'))
        return (f'correspondência encontrada mas {mortos} endereço(s) '
                f'candidato(s) sem resposta de sucesso')
    # variante sem marca própria: existe a base mas não a variante
    base = familia(canal['canonico'])
    if base != canal['canonico']:
        return ('variante sem logótipo próprio nas fontes; o logótipo da '
                'base não entra por ser de outra variante')
    return 'sem correspondência verificada nas fontes'


# ---------------------------------------------------------------------------
# Relatório
# ---------------------------------------------------------------------------

def escrever_relatorio(caminho, entrada, canais, verif, fontes):
    total = len(canais)
    com_src = sum(1 for c in canais if c['src'])
    correctos_antes = sum(1 for c in canais
                          if c['problema'] is None and not c['nota_rede'])
    rede_antes = sum(1 for c in canais if c['nota_rede'])
    depois_proprios = sum(1 for c in canais
                          if c['decisao']['url'] and not c['decisao']['nota'])
    depois_rede = sum(1 for c in canais
                      if c['decisao']['url'] and c['decisao']['nota'])
    sem_logo = [c for c in canais if not c['decisao']['url']]
    categorias = Counter(c['decisao']['categoria'] for c in canais)
    fontes_corr = Counter(c['decisao']['fonte'] for c in canais
                          if c['decisao']['categoria'] not in
                          ('correcto mantido', 'sem logótipo correcto'))
    # mortos e mal formados por host (ícones actuais)
    mortos_host = Counter()
    malformados_host = Counter()
    for c in canais:
        src = c['src']
        if not src:
            continue
        if not bem_formado(src):
            malformados_host[host_de(src)] += 1
        elif not verif.get(src, {}).get('ok'):
            mortos_host[host_de(src)] += 1
    trocas = [c for c in canais if c['problema'] not in
              (None, 'sem ícone', 'endereço morto', 'src mal formado reparado')]
    duplicados = sum(1 for c in canais if c['n_icones'] > 1)

    L = []
    L.append('# Logótipos do EPG: relatório de correcção\n')
    L.append(f'Ficheiro de entrada: `{entrada}`. Canais lidos: {total}. '
             f'O critério é correcção: cada logótipo corresponde ao canal '
             f'certo, com a marca actual e a variante certa. Endereço sem '
             f'resposta de sucesso nunca entra, e logótipo de canal '
             f'parecido nunca é apresentado como correcto.\n')
    L.append('## Resumo\n')
    L.append(f'Antes da correcção, {com_src} canais tinham elemento icon '
             f'com src e {total - com_src} não tinham ícone. Com ícone '
             f'correcto verificado antes: {correctos_antes}. Com marca de '
             f'rede ou de pacote assinalada antes: {rede_antes}. Depois da '
             f'correcção, {depois_proprios} canais ficam com logótipo '
             f'próprio correcto e verificado, {depois_rede} ficam com '
             f'marca de rede ou de pacote com nota expressa, e '
             f'{len(sem_logo)} ficam sem logótipo correcto, cada um com '
             f'razão registada neste relatório. A meta da versão final '
             f'combinada continua a ser todos os canais finais com '
             f'logótipo correcto; os restantes sem logótipo pedem fonte '
             f'nova verificada, nunca invenção.\n')
    L.append('Categorias da decisão, em contagem: ' +
             '; '.join(f'{k}: {v}' for k, v in categorias.most_common()) +
             f'. Canais com elemento icon duplicado na entrada: '
             f'{duplicados}; a saída de teste fica com um só icon por '
             f'canal.\n')
    L.append('## Contagem por país\n')
    L.append('| País | Canais | Correctos antes | Correctos depois | '
             'Substituídos | Rede/pacote com nota | Sem logótipo correcto |')
    L.append('|---|---|---|---|---|---|---|')
    paises = sorted({c['pais'] for c in canais},
                    key=lambda p: -sum(1 for c in canais if c['pais'] == p))
    for p in paises:
        grupo = [c for c in canais if c['pais'] == p]
        antes = sum(1 for c in grupo if c['problema'] is None and not c['nota_rede'])
        depois = sum(1 for c in grupo if c['decisao']['url'] and not c['decisao']['nota'])
        subst = sum(1 for c in grupo if c['decisao']['categoria'].startswith('substituído')
                    or c['decisao']['categoria'] == 'preenchido'
                    or c['decisao']['categoria'] == 'marca própria substitui marca de rede')
        rede = sum(1 for c in grupo if c['decisao']['url'] and c['decisao']['nota'])
        sem = sum(1 for c in grupo if not c['decisao']['url'])
        L.append(f'| {NOME_PAIS.get(p, p)} ({p}) | {len(grupo)} | {antes} | '
                 f'{depois} | {subst} | {rede} | {sem} |')
    L.append('')
    L.append('## Método e critério de correcção\n')
    L.append('A identidade de cada canal é a chave canónica do nome: '
             'minúsculas, sem acentos, sem pontuação, sem sufixos HD, SD '
             'e 4K, com números e palavras de variante preservados e com '
             'separação entre letras e números, de modo que SporTV 2, '
             'Telecine Action e HBO Family nunca casam com a base. '
             'Qualificadores de feed no fim do nome, como East, West ou '
             'Pacific, não mudam a identidade. Abreviaturas das fontes '
             'britânicas, como SkySp Main Ev, são expandidas para Sky '
             'Sports Main Event antes da comparação. A ordem de procura '
             'do substituto é: iptv-org por identificador, iptv-org por '
             'nome e país, tv-logos do país do canal, tv-logos '
             'international, ícone verificado de outro canal do mesmo '
             'ficheiro com a mesma identidade e o mesmo país, e '
             'iptv-org por nome de outro país só depois das fontes do '
             'país, para marcas internacionais sem versão nacional '
             'verificada. Equivalências de nome que não mudam a '
             'variante, como sufixo TV ou Channel, versão linguística, '
             'canal +1 e feed numerado de pacote, entram como chaves '
             'candidatas com justificação registada. Cada candidato '
             'passa por pedido real antes de entrar. O ícone actual '
             'só fica se o endereço responder '
             'com imagem, se o ficheiro não for genérico nem partilhado '
             'por famílias diferentes, e se o nome legível do ficheiro '
             'não apontar para outro canal nem para marca antiga. '
             'Logótipos com ano no nome do ficheiro, como abc-logo-1962, '
             'ficam de fora quando existe a marca actual.\n')
    L.append('## Ícones mortos ou mal formados por host\n')
    if mortos_host:
        L.append('Endereços bem formados sem resposta de sucesso com '
                 'imagem, por host: ' +
                 '; '.join(f'{h}: {n}' for h, n in mortos_host.most_common()) +
                 '.\n')
    else:
        L.append('Nenhum endereço bem formado ficou sem resposta de '
                 'sucesso com imagem.\n')
    if malformados_host:
        L.append('Endereços mal formados por host: ' +
                 '; '.join(f'{h}: {n}' for h, n in malformados_host.most_common()) +
                 '. Os valores srcset da cdn.sincroguia.tv trazem o '
                 'endereço .webp, que responde 404, e o endereço .jpg '
                 'do elemento img colado, que responde com imagem; '
                 'ambos são extraídos e verificados, e só entra o que '
                 'responder com imagem. O host television.telerama.fr '
                 'com https colado aponta para uma imagem transparente '
                 'partilhada por canais diferentes, por isso sai como '
                 'genérico e nunca é reparado.\n')
    L.append('## Correcções por fonte\n')
    L.append('| Fonte da correcção | Canais |')
    L.append('|---|---|')
    for f, n in fontes_corr.most_common():
        L.append(f'| {f} | {n} |')
    L.append('')
    L.append('## Trocas de correspondência encontradas na entrada\n')
    L.append(f'Canais com ícone de outro canal, marca antiga ou imagem '
             f'genérica partilhada: {len(trocas)}. Cada linha traz o '
             f'canal, o problema encontrado e o substituto verificado '
             f'ou a razão de ficar sem logótipo.\n')
    por_problema = defaultdict(list)
    for c in trocas:
        por_problema[c['problema']].append(c)
    for problema, grupo in sorted(por_problema.items(),
                                  key=lambda kv: -len(kv[1])):
        L.append(f'### {problema} ({len(grupo)} canais)\n')
        for c in grupo:
            d = c['decisao']
            if d['url']:
                L.append(f'- {c["nome"]} ({c["id"]}): substituto de '
                         f'{d["fonte"]} — {d["url"]}')
            else:
                L.append(f'- {c["nome"]} ({c["id"]}): sem substituto '
                         f'verificado — {d.get("razao", "")}')
        L.append('')
    L.append('## Marcas de rede ou de pacote mantidas com nota\n')
    com_nota = [c for c in canais if c['decisao']['url'] and c['decisao']['nota']]
    L.append(f'Canais com marca de rede ou de pacote por falta de marca '
             f'local verificada nas fontes: {len(com_nota)}. A marca de '
             f'rede só entra com esta nota expressa; com fonte local '
             f'verificada, a marca própria substitui a de rede.\n')
    for c in com_nota:
        L.append(f'- {c["nome"]} ({c["id"]}): {c["decisao"]["nota"]}')
    L.append('')
    L.append('## Canais sem logótipo correcto, por país e com razão\n')
    L.append(f'Total sem logótipo correcto: {len(sem_logo)}. Nenhum '
             f'destes canais recebe logótipo de canal parecido.\n')
    for p in paises:
        grupo = [c for c in sem_logo if c['pais'] == p]
        if not grupo:
            continue
        razoes = Counter(c['decisao'].get('razao', '') for c in grupo)
        L.append(f'### {NOME_PAIS.get(p, p)} ({p}): {len(grupo)} canais\n')
        L.append('Razões em contagem: ' +
                 '; '.join(f'{r} — {n}' for r, n in razoes.most_common()) +
                 '.\n')
        for c in grupo:
            L.append(f'- {c["nome"]} ({c["id"]}): '
                     f'{c["decisao"].get("razao", "")}')
        L.append('')
    L.append('## Amostra visual dos canais principais\n')
    L.append('Secção preenchida depois da inspecção visual da folha de '
             'contacto dos canais principais de Portugal, Brasil, '
             'Estados Unidos e Reino Unido, com dimensões e formato de '
             'cada imagem e com as trocas encontradas e corrigidas.\n')
    open(caminho, 'w', encoding='utf-8').write('\n'.join(L))
    print(f'[relatório] {caminho}', file=sys.stderr)


def main():
    ap = argparse.ArgumentParser(description='Resolvedor de logótipos do EPG')
    ap.add_argument('entrada')
    ap.add_argument('saida')
    ap.add_argument('relatorio', nargs='?', default=None)
    base = os.path.dirname(os.path.abspath(__file__))
    ap.add_argument('--indice', default=f'{base}/indice-iptvorg-logos.json')
    ap.add_argument('--inventario', default=f'{base}/inventario-tv-logos.json')
    ap.add_argument('--correccoes', default=None)
    ap.add_argument('--cache',
                    default=f'{base}/verificacao-cache.json')
    ap.add_argument('--modo', choices=('legado', 'mecanico'),
                    default='legado',
                    help='mecanico: construção diária, leitura apenas; '
                         'legado: ferramenta externa ao caminho diário')
    ap.add_argument('--manifest', default=None)
    ap.add_argument('--logos-dir', default=None)
    ap.add_argument('--pacote', default=None)
    ap.add_argument('--relatorio-json', default=None)
    args = ap.parse_args()
    relatorio = args.relatorio or (args.saida + '.md')
    resolver(args.entrada, args.saida, relatorio, args.indice,
             args.inventario, args.correccoes, args.cache,
             modo=args.modo, caminho_manifest=args.manifest,
             logos_dir=args.logos_dir, pacote=args.pacote,
             caminho_relatorio_json=args.relatorio_json)


if __name__ == '__main__':
    main()
