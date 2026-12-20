#!/usr/bin/env python3
"""Junção diária dos canais M3UPT aprovados.

Uso: juntar_m3upt_diario.py --in <epg.xml.gz> --out <saida.xml.gz> --via v3|final
Descarrega as fontes M3UPT frescas, junta os canais aprovados com
programas na janela de oito dias a partir de hoje (Europe/Lisbon),
sem sobreposições, e verifica o resultado. Os logótipos dos canais
vivem em logos/vodafone no repositório e só são refeitos quando o
logótipo oficial muda, com as regras registadas no relatório
relatorio-m3upt.md.
"""
import argparse
import gzip
import json
import lzma
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import os
BASE = os.environ.get('EPG_M3UPT_DIR', os.path.dirname(os.path.abspath(__file__)))
ICON = 'https://raw.githubusercontent.com/riverpso/epg/main/logos/vodafone/{}.png'


def parse_data(s):
    m = re.match(r'(\d{14})\s*([+-]\d{4})?', s or '')
    if not m:
        return None
    dt = datetime.strptime(m.group(1), '%Y%m%d%H%M%S')
    off = m.group(2)
    if off:
        sinal = 1 if off[0] == '+' else -1
        dt = dt - timedelta(hours=int(off[1:3]), minutes=int(off[3:5])) * sinal
    return dt.replace(tzinfo=timezone.utc)


def descarregar():
    os.makedirs(f'{BASE}/fontes', exist_ok=True)
    for nome in ('epg-m3upt.xml.xz', 'epg-locomotion.xml.xz'):
        dados = urllib.request.urlopen(
            f'https://raw.githubusercontent.com/LITUATUI/M3UPT/main/EPG/{nome}', timeout=120).read()
        open(f'{BASE}/fontes/{nome}', 'wb').write(dados)
        open(f'{BASE}/fontes/{nome[:-3]}', 'wb').write(lzma.decompress(dados))


def carregar(ids, inicio, fim):
    programas = {i: [] for i in ids}
    for nome in ('epg-m3upt.xml', 'epg-locomotion.xml'):
        for _ev, pr in ET.iterparse(f'{BASE}/fontes/{nome}', events=('end',)):
            if pr.tag == 'programme':
                if pr.get('channel') in programas:
                    ini = parse_data(pr.get('start'))
                    if ini and inicio <= ini < fim:
                        programas[pr.get('channel')].append(pr)
                        continue
                pr.clear()
    return programas



def gerar_grelhas_proprias(registos, inicio, fim):
    """Programas semanais recorrentes das grelhas próprias registadas.

    Cada registo traz fuso, fonte e slots com dia da semana
    (segunda=0 a domingo=6), hora local e duração. Só entram
    horários publicados pela fonte registada; a conversão para
    UTC faz-se pelo fuso do registo. Sem datas inventadas: os
    programas repetem o padrão semanal publicado dentro da
    janela pedida.
    """
    saida = {}
    for reg in registos or []:
        fuso = ZoneInfo(reg["fuso"])
        lista = []
        dia = inicio.date() - timedelta(days=1)
        ultimo = fim.date() + timedelta(days=1)
        while dia <= ultimo:
            for slot in reg.get("slots", []):
                if dia.weekday() != int(slot["dia_semana"]):
                    continue
                hora, minuto = (int(x) for x in slot["hora"].split(":"))
                ini_local = datetime(dia.year, dia.month, dia.day,
                                     hora, minuto, tzinfo=fuso)
                ini = ini_local.astimezone(timezone.utc)
                fim_pr = ini + timedelta(minutes=int(slot["duracao_min"]))
                if fim_pr <= inicio or ini >= fim:
                    continue
                pr = ET.Element("programme", {
                    "start": ini.strftime("%Y%m%d%H%M%S +0000"),
                    "stop": fim_pr.strftime("%Y%m%d%H%M%S +0000"),
                    "channel": reg["tvg_id"]})
                t = ET.SubElement(pr, "title")
                t.text = slot["titulo"]
                if slot.get("desc"):
                    d = ET.SubElement(pr, "desc")
                    d.text = slot["desc"]
                if slot.get("categoria"):
                    c = ET.SubElement(pr, "category")
                    c.text = slot["categoria"]
                lista.append(pr)
            dia += timedelta(days=1)
        blocos = reg.get("blocos_horarios")
        if blocos:
            hora_ini = inicio.replace(minute=0, second=0, microsecond=0)
            ocupados = [(datetime.strptime(p.get("start"), "%Y%m%d%H%M%S +0000").replace(tzinfo=timezone.utc),
                         datetime.strptime(p.get("stop"), "%Y%m%d%H%M%S +0000").replace(tzinfo=timezone.utc))
                        for p in lista]
            t = hora_ini
            while t < fim:
                t_fim = t + timedelta(hours=1)
                if not any(t < o_fim and o_ini < t_fim for o_ini, o_fim in ocupados):
                    pr = ET.Element("programme", {
                        "start": t.strftime("%Y%m%d%H%M%S +0000"),
                        "stop": t_fim.strftime("%Y%m%d%H%M%S +0000"),
                        "channel": reg["tvg_id"]})
                    tt = ET.SubElement(pr, "title")
                    tt.text = blocos["titulo"]
                    if blocos.get("desc"):
                        dd = ET.SubElement(pr, "desc")
                        dd.text = blocos["desc"]
                    if blocos.get("categoria"):
                        cc = ET.SubElement(pr, "category")
                        cc.text = blocos["categoria"]
                    lista.append(pr)
                t = t_fim
            lista.sort(key=lambda p: p.get("start"))
        saida[reg["tvg_id"]] = lista
    return saida

def limpar(lista):
    vistos, ordenados = set(), []
    for pr in sorted(lista, key=lambda p: (parse_data(p.get('start')), parse_data(p.get('stop')) or parse_data(p.get('start')))):
        ini = parse_data(pr.get('start'))
        fim = parse_data(pr.get('stop')) or ini
        t = pr.find('title')
        chave = (ini, fim, t.text if t is not None else '')
        if chave in vistos:
            continue
        vistos.add(chave)
        ordenados.append((ini, fim, pr))
    finais, ultimo = [], None
    for ini, fim, pr in ordenados:
        if ultimo is not None and ini < ultimo:
            continue
        finais.append(pr)
        ultimo = max(fim, ini)
    return finais


def juntar_fluxo(caminho_in, caminho_out, canais_txt, progs_txt):
    canais_b, progs_b = canais_txt.encode(), progs_txt.encode()
    inseriu, cauda = False, b''
    with gzip.open(caminho_in, 'rb') as fin, gzip.open(caminho_out, 'wb', compresslevel=9) as fout:
        while True:
            bloco = fin.read(1 << 20)
            if not bloco:
                break
            dados = cauda + bloco
            if not inseriu:
                pos = dados.find(b'<programme')
                if pos >= 0:
                    fout.write(dados[:pos]); fout.write(canais_b); fout.write(b'\n')
                    dados = dados[pos:]; inseriu = True
                else:
                    fout.write(dados[:-64]); cauda = dados[-64:]; continue
            if len(dados) > 64:
                fout.write(dados[:-64]); cauda = dados[-64:]
            else:
                cauda = dados
        pos = cauda.rfind(b'</tv>')
        if pos < 0:
            raise SystemExit('fecho </tv> não encontrado')
        fout.write(cauda[:pos]); fout.write(progs_b); fout.write(b'\n'); fout.write(cauda[pos:])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--in', dest='entrada', required=True)
    ap.add_argument('--out', dest='saida', required=True)
    ap.add_argument('--via', choices=('v3', 'final'), required=True)
    args = ap.parse_args()
    hoje = datetime.now(ZoneInfo('Europe/Lisbon')).date()
    inicio = datetime(hoje.year, hoje.month, hoje.day, tzinfo=timezone.utc)
    fim = inicio + timedelta(days=8)
    lista = json.load(open(f'{BASE}/lista-confirmada.json'))
    ids25 = [c['tvg_id'] for c in lista['lista25']]
    so_v3 = {c['tvg_id'] for c in lista['lista25'] if c['ja_na_final']}
    grelhas = lista.get('grelhas_proprias', [])
    ids_grelha = [g['tvg_id'] for g in grelhas]
    ids = ids25 + ['MovieSphere.us'] if args.via == 'v3' else [i for i in ids25 if i not in so_v3] + ['MovieSphere.us']
    ids = ids + [i for i in ids_grelha if i not in ids]
    nomes = {c['tvg_id']: c['nome'] for c in lista['lista25']}
    nomes['MovieSphere.us'] = 'MovieSphere'
    nomes.update({g['tvg_id']: g['nome'] for g in grelhas})
    descarregar()
    programas = carregar(set(ids), inicio, fim)
    for cid, gerados in gerar_grelhas_proprias(grelhas, inicio, fim).items():
        if not programas.get(cid):
            programas[cid] = gerados
    canais_txt, progs_txt, stats = [], [], {}
    for cid in ids:
        limpos = limpar(programas.get(cid, []))
        stats[cid] = len(limpos)
        if not limpos:
            continue
        ch = ET.Element('channel', {'id': cid})
        dn = ET.SubElement(ch, 'display-name'); dn.text = nomes.get(cid, cid)
        ET.SubElement(ch, 'icon', {'src': ICON.format(cid)})
        canais_txt.append(ET.tostring(ch, encoding='unicode'))
        progs_txt.extend(ET.tostring(p, encoding='unicode') for p in limpos)
    sem = [c for c, n in stats.items() if n == 0]
    if sem:
        print('AVISO canais M3UPT sem programas na janela:', sem)
    juntar_fluxo(args.entrada, args.saida, '\n'.join(canais_txt), '\n'.join(progs_txt))
    print(json.dumps({'via': args.via, 'janela': [str(inicio.date()), str(fim.date())],
                      'canais_juntos': len(canais_txt), 'programas': len(progs_txt),
                      'sem_programas': sem}, ensure_ascii=False))


if __name__ == '__main__':
    main()
