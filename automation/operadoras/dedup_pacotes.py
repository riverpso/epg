#!/usr/bin/env python3
"""Deduplicação dos pacotes de logótipos das operadoras.

Regras: um logótipo por identidade
de canal; canais distintos com logótipos distintos e correctos;
variantes do mesmo canal partilham o mesmo ficheiro por endereço,
sem ficheiros duplicados com conteúdo igual.

- Variantes (HD, SD, UHD, 4K, sufixo .3 da Claro, grafias do mesmo
  nome): um ficheiro canónico; os ícones do EPG das variantes
  apontam para ele; os ficheiros duplicados são apagados.
- Canais distintos com o mesmo ficheiro por engano: logótipo
  correcto de cada um, identificado por leitura do nome e do
  logótipo. Premiere 2 a 9 recebem logótipos numerados criados a
  partir do logótipo oficial Premiere; canais de teste recebem
  logótipos de texto com o nome; Daystar Español na NOS recebe o
  logótipo oficial Daystar Español da plataforma Vodafone.
- TV Justiça e TV Senado no pacote Vivo: conversão com marcas
  pretas e sombra uniforme, por regra.

Desenho final (19 de Dezembro de 2026): relatório apenas. A
construção diária não apaga, não cria e não reescreve logótipos;
grupos repetidos e partilhas propostas registam-se em
dedup-relatorio.json para a auditoria mensal. Os casos distintos
já resolvidos (Daystar Español, Premiere numerados, canais de
teste, TV Justiça e TV Senado) vivem nos ficheiros guardados das
pastas; o código de criação desses casos saiu do caminho diário.

Regra: os ficheiros
repetidos na DIGI e na NOS ficam. Cada operadora guarda o seu
logótipo original próprio na sua pasta, mesmo repetido face a
outra operadora. A deduplicação nunca atravessa pastas de
operadoras diferentes e, nos pacotes NOS e DIGI, não apaga
ficheiros repetidos nem reescreve ícones para um canónico: cada
variante mantém o seu ficheiro na pasta da sua operadora.

Operadoras a cores dos outros países: sky-uk, virgin-media, movistar, orange-es,
canal-plus, orange-fr, sky-it, timvision, bell, rogers, directv
e xfinity entram em PACOTES com deduplicação só dentro de cada
pacote. Repetidos entre operadoras ficam, cada operadora guarda
o seu ficheiro mesmo repetido. Canais distintos com o mesmo
ficheiro por engano ficam registados sem desenho inventado.
"""
import gzip
import hashlib
import io
import json
import os
import re
import sys
import xml.etree.ElementTree as ET
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PIL import Image, ImageDraw, ImageFont

from conversao_branco import converter

BASE = os.environ.get('EPG_OP_WORK', os.path.dirname(os.path.abspath(__file__)))
PACOTES = {'nos': 'epg-nos.pt.xml.gz', 'digi': 'epg-digi.pt.xml.gz',
           'vivo': 'epg-vivo.br.xml.gz', 'claro': 'epg-claro.br.xml.gz',
           'oi': 'epg-oi.br.xml.gz', 'sky': 'epg-sky.br.xml.gz',
           'sky-uk': 'epg-sky.uk.xml.gz',
           'virgin-media': 'epg-virgin-media.uk.xml.gz',
           'movistar': 'epg-movistar.es.xml.gz',
           'orange-es': 'epg-orange.es.xml.gz',
           'canal-plus': 'epg-canal-plus.fr.xml.gz',
           'orange-fr': 'epg-orange.fr.xml.gz',
           'sky-it': 'epg-sky.it.xml.gz',
           'timvision': 'epg-timvision.it.xml.gz',
           'bell': 'epg-bell.ca.xml.gz',
           'rogers': 'epg-rogers.ca.xml.gz',
           'directv': 'epg-directv.us.xml.gz',
           'xfinity': 'epg-xfinity.us.xml.gz'}
PAISES = ('sky-uk', 'virgin-media', 'movistar', 'orange-es',
          'canal-plus', 'orange-fr', 'sky-it', 'timvision', 'bell',
          'rogers', 'directv', 'xfinity')
FONTE = '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf'


def base_identidade(cid):
    s = cid.lower()
    s = re.sub(r'\.(pt|br|qa|kr)$', '', s)
    partes = [p for p in re.split(r'[.\s_-]+', s) if p]
    partes = [p for p in partes if p not in ('hd', 'sd', 'uhd', '4k', '3')]
    return ''.join(partes)


# --- países novos: variantes, regionais e línguas partilham ---
# Variantes do mesmo canal (+1/+24, HD/SD), regionais do mesmo
# canal (BBC One, ITV1, France 3, CBC, CTV), versões de língua do
# mesmo canal (France 24 English/Français) e canais de eventos
# numerados do mesmo serviço (Sky Sport 252-259, Big Ten
# Overflow) partilham o logótipo oficial do canal por endereço,
# sem ficheiros duplicados. Canais distintos com o mesmo ficheiro
# por engano (Sky Sports Cricket e Sky Sports Golf com logótipo
# genérico) ficam registados como distintos e a guarda de
# duplicados da publicação mantém o ficheiro anterior até o
# logótipo correcto entrar.
TOKENS_REMOVER = set(
    """bay hd sd uhd 4k plus1 plus24 ireland ie uk gb fr it es ca
    us ca2 us2 mena europe english french francais east west
    atlantic pacific international canada north south alpes alsace
    aquitaine auvergne basse normandie bourgogne bretagne centre
    val de loire champagne ardenne corse via stella cote d azur
    franche comte haute languedoc roussillon limousin lorraine
    midi pyrenees nord pas calais nouvelle paris ile pays
    picardie poitou charentes provence rhone noa caen rouen
    halifax edmonton ottawa toronto vancouver victoria montreal
    anglia border scotland granada london meridian wales ci emid
    lon ne nw ni scot se sw wal wst wm yks sth yl johns st sault
    ste marie overflow ultra""".split())


def _tokens_pais(nome):
    import unicodedata
    n = unicodedata.normalize("NFKD", nome or "") \
        .encode("ascii", "ignore").decode().lower()
    saida = []
    for tok in re.split(r"[^a-z0-9]+", n):
        tok = re.sub(r"^\d+", "", tok)
        if tok and tok not in TOKENS_REMOVER and not tok.isdigit():
            saida.append(tok)
    return saida


def _sem_vogais(tok):
    return re.sub(r"[aeiou]", "", tok) if len(tok) > 3 else tok


def _tok_ok(x, y):
    return (x == y or x.startswith(y) or y.startswith(x)
            or x.endswith(y) or y.endswith(x)
            or _sem_vogais(x) == _sem_vogais(y))


def _bases_compativeis(a, b):
    if a == b:
        return True
    curto, longo = (a, b) if len(a) <= len(b) else (b, a)
    return all(_tok_ok(curto[i], longo[i])
               for i in range(len(curto)))


def _grupo_partilha_pais(bases):
    return all(_bases_compativeis(bases[0], b) for b in bases[1:])


def canonico(ficheiros):
    def chave(f):
        cid = f[:-4]
        penalidade = 0
        if re.search(r'\.(HD|SD|3)\.', cid):
            penalidade += 2
        if cid.endswith(('.HD', '.SD')):
            penalidade += 2
        return (penalidade, len(cid), cid)
    return sorted(ficheiros, key=chave)[0]


def _exigir_ferramenta():
    if os.environ.get('EPG_FERRAMENTA_LOGOS') != '1':
        raise RuntimeError(
            'criação de logótipos fora do caminho diário: definir '
            'EPG_FERRAMENTA_LOGOS=1 apenas em trabalho externo à '
            'construção diária')


def tela512(img):
    _exigir_ferramenta()
    img = img.convert('RGBA')
    caixa = img.getbbox()
    if caixa:
        img = img.crop(caixa)
    img.thumbnail((416, 416))
    tela = Image.new('RGBA', (512, 512), (0, 0, 0, 0))
    tela.paste(img, ((512 - img.width) // 2, (512 - img.height) // 2), img)
    return tela


def premiere_numerado(base_img, numero):
    _exigir_ferramenta()
    tela = Image.new('RGBA', (512, 512), (0, 0, 0, 0))
    logo = base_img.convert('RGBA')
    caixa = logo.getbbox()
    if caixa:
        logo = logo.crop(caixa)
    logo.thumbnail((400, 220))
    tela.paste(logo, ((512 - logo.width) // 2, 110), logo)
    d = ImageDraw.Draw(tela)
    fonte = ImageFont.truetype(FONTE, 150)
    texto = str(numero)
    cx = d.textbbox((0, 0), texto, font=fonte)
    d.text(((512 - (cx[2] - cx[0])) // 2 - cx[0], 300), texto,
           fill=(0, 0, 0, 255), font=fonte)
    return tela


def texto_logo(nome):
    _exigir_ferramenta()
    tela = Image.new('RGBA', (512, 512), (0, 0, 0, 0))
    d = ImageDraw.Draw(tela)
    tamanho = 90
    while tamanho > 20:
        fonte = ImageFont.truetype(FONTE, tamanho)
        cx = d.textbbox((0, 0), nome, font=fonte)
        if cx[2] - cx[0] <= 470:
            break
        tamanho -= 6
    cx = d.textbbox((0, 0), nome, font=fonte)
    d.text(((512 - (cx[2] - cx[0])) // 2 - cx[0],
            (512 - (cx[3] - cx[1])) // 2 - cx[1]),
           nome, fill=(255, 255, 255, 255), font=fonte)
    return tela


def main():
    relatorio = {}
    apagar_repo = []
    partilhas_epg = {}  # pacote -> {cid variante: cid canónico}
    def nomes_por_ficheiro(pacote, epg_ficheiro):
        mapa = {}
        caminho = os.path.join(BASE, epg_ficheiro)
        if not os.path.exists(caminho):
            return mapa
        try:
            tree = ET.parse(gzip.open(caminho, 'rb'))
        except Exception: # noqa: BLE001
            return mapa
        for c in tree.getroot().findall('channel'):
            ic = c.find('icon')
            if ic is not None and ic.get('src'):
                mapa[ic.get('src').rsplit('/', 1)[-1]] = \
                    c.findtext('display-name') or c.get('id') or ''
        return mapa

    def cid_por_ficheiro(pacote, epg_ficheiro):
        """Nos países novos o ficheiro é o identificador saneado;
        o mapa ficheiro -> canal lê-se dos ícones do EPG."""
        mapa = {}
        caminho = os.path.join(BASE, epg_ficheiro)
        if not os.path.exists(caminho):
            return mapa
        try:
            tree = ET.parse(gzip.open(caminho, 'rb'))
        except Exception:  # noqa: BLE001
            return mapa
        for c in tree.getroot().findall('channel'):
            ic = c.find('icon')
            if ic is not None and ic.get('src'):
                mapa[ic.get('src').rsplit('/', 1)[-1]] = c.get('id')
        return mapa

    for pacote, epg_ficheiro in PACOTES.items():
        pasta = os.path.join(os.environ.get('EPG_LOGOS_DIR', os.path.join(BASE, 'logos')), pacote)
        if not os.path.isdir(pasta):
            relatorio[pacote] = {'grupos': [], 'partilhas': {},
                                 'pasta_ausente': pasta}
            partilhas_epg[pacote] = {}
            continue
        fmap = cid_por_ficheiro(pacote, epg_ficheiro) \
            if pacote in PAISES else {}
        nmap = nomes_por_ficheiro(pacote, epg_ficheiro) \
            if pacote in PAISES else {}
        hashes = defaultdict(list)
        for f in sorted(os.listdir(pasta)):
            h = hashlib.sha256(open(os.path.join(pasta, f), 'rb').read())
            hashes[h.hexdigest()].append(f)
        grupos = []
        partilhas = {}
        for h, fs in hashes.items():
            if len(fs) < 2:
                continue
            if pacote in PAISES:
                bases_l = [_tokens_pais(nmap.get(f, f[:-4]))
                           for f in fs]
                bases = {' '.join(b) for b in bases_l}
                partilha = _grupo_partilha_pais(bases_l)
            else:
                bases = {base_identidade(fmap.get(f, f[:-4]))
                         for f in fs}
                partilha = len(bases) == 1
            grupos.append({'hash': h, 'ficheiros': fs,
                           'bases': sorted(bases)})
            if partilha:
                can = canonico(fs)
                for f in fs:
                    if f != can:
                        partilhas[fmap.get(f, f[:-4])] = \
                            fmap.get(can, can[:-4])
            else:
                # canais distintos: tratar caso a caso abaixo
                grupos[-1]['distintos'] = True
        relatorio[pacote] = {'grupos': grupos, 'partilhas': partilhas}
        partilhas_epg[pacote] = partilhas
    # Relatório apenas: nenhum ficheiro é apagado, criado ou
    # reescrito e nenhum ícone de EPG é alterado nesta etapa.
    # Grupos repetidos entre canais distintos ficam assinalados
    # como candidatos para a auditoria mensal.
    for pacote in PACOTES:
        if pacote in ('nos', 'digi'):
            relatorio[pacote]['repetidos_mantidos'] = True
    relatorio['vodafone'] = {
        'partilhas_propostas': {'SPORTTV1.pt': 'SPORTTV.pt'}}
    pasta = os.path.join(os.environ.get(
        'EPG_LOGOS_DIR', os.path.join(BASE, 'logos')), 'original')
    mapa_original = {}
    grupos_original = 0
    if os.path.isdir(pasta):
        hashes = defaultdict(list)
        for f in sorted(os.listdir(pasta)):
            _caminho = os.path.join(pasta, f)
            if not os.path.isfile(_caminho):
                continue
            h = hashlib.sha256(open(_caminho, 'rb').read())
            hashes[h.hexdigest()].append(f)
        for h, fs in hashes.items():
            if len(fs) < 2:
                continue
            grupos_original += 1
            can = canonico(fs)
            for f in fs:
                if f != can:
                    mapa_original[f[:-4]] = can[:-4]
    relatorio['original'] = {'partilhas_propostas': mapa_original,
                             'grupos': grupos_original}
    relatorio['apagar_repo'] = []
    relatorio['modo'] = 'relatorio_apenas'
    with open(os.path.join(BASE, 'dedup-relatorio.json'), 'w') as f:
        json.dump(relatorio, f, ensure_ascii=False, indent=1)
    for pacote in PACOTES:
        print(pacote, 'partilhas propostas:',
              len(partilhas_epg[pacote]))
    print('original partilhas propostas:', len(mapa_original))
    print('apagar no repo: 0 (relatório apenas)')

if __name__ == '__main__':
    main()
