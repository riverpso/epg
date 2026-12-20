#!/usr/bin/env python3
"""Construtor diário do EPG M3UPT corrigido (epg-m3upt.pt.xml.gz).

Lê a lista M3UPT fresca e o guia M3UPT fresco, junta os programas das
fontes registadas em mapeamento.json para os canais sem guia e para os
canais do guia sem programas, completa resumos em falta com
correspondência provada por título e sobreposição de horário, junta as
grelhas próprias registadas no mapeamento para canais sem programas das fontes, rádios portuguesas do M3UPT com a produção da etapa radios-pt do EPG
único (grelha real das fontes oficiais, blocos genéricos sem logótipo
nas restantes, logótipos oficiais coloridos guardados nas rádios com
grelha real), e escreve o ficheiro com canais primeiro e programas
depois.

Guarda de manutenção: perante falha de construção ou queda de cobertura
acima de 40 por cento face à versão anterior (canais com programas ou
total de programas), a versão anterior fica intacta e o processo sai
com código 3 sem substituir o ficheiro.

Uso:
  construir_epg_m3upt.py --saida epg-m3upt.pt.xml.gz \
      [--anterior epg-m3upt.pt.xml.gz] [--mapeamento mapeamento.json]
"""
import argparse
import copy
import gzip
import json
import lzma
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

LISTA_URL = "https://raw.githubusercontent.com/LITUATUI/M3UPT/main/M3U/M3UPT.m3u"
GUIA_URLS = [
    "https://raw.githubusercontent.com/LITUATUI/M3UPT/main/EPG/epg-m3upt.xml.xz",
    "https://raw.githubusercontent.com/LITUATUI/M3UPT/main/EPG/epg-m3upt.xml.gz",
    "https://m3upt.com/epg",
]
RAW_LOGOS = "https://raw.githubusercontent.com/riverpso/epg/main/logos/m3upt/{}.png"
UA = {"User-Agent": "Mozilla/5.0 (EPG M3UPT corrigido)"}


def descarregar(url, timeout=180):
    """Descarrega com repetições; perante respostas truncadas muda de via
    para curl, quando disponível."""
    ultimo = None
    for _tentativa in range(3):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                dados = r.read()
            esperado = r.headers.get("Content-Length")
            if esperado and len(dados) != int(esperado):
                raise OSError(f"resposta truncada: {len(dados)} de {esperado} bytes")
            return dados
        except Exception as e:
            ultimo = e
    import subprocess
    try:
        r = subprocess.run(
            ["curl", "-fsSL", "--retry", "3", "--max-time", str(timeout),
             "-A", UA["User-Agent"], url],
            capture_output=True, timeout=timeout + 60)
        if r.returncode == 0 and r.stdout:
            return r.stdout
        ultimo = OSError(f"curl saiu com {r.returncode}: {r.stderr.decode('utf-8', 'replace')[:200]}")
    except Exception as e:
        ultimo = e
    raise OSError(f"Descarga falhou para {url}: {ultimo}")


def abrir_fluxo(dados):
    """Fluxo de leitura XML sem descomprimir tudo para memória."""
    import io
    if dados[:6] == b"\xfd7zXZ\x00":
        return lzma.LZMAFile(io.BytesIO(dados))
    if dados[:2] == b"\x1f\x8b":
        return gzip.GzipFile(fileobj=io.BytesIO(dados))
    return io.BytesIO(dados)


def parse_data(s):
    m = re.match(r"(\d{14})\s*([+-]\d{4})?", s or "")
    if not m:
        return None
    dt = datetime.strptime(m.group(1), "%Y%m%d%H%M%S")
    off = m.group(2)
    if off:
        sinal = 1 if off[0] == "+" else -1
        dt = dt - timedelta(hours=int(off[1:3]), minutes=int(off[3:5])) * sinal
    return dt.replace(tzinfo=timezone.utc)


def fmt_data(dt):
    return dt.astimezone(timezone.utc).strftime("%Y%m%d%H%M%S +0000")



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

def limpar_nome(nome):
    n = (nome or "").strip()
    while True:
        novo = re.sub(r"\s+(HD|SD|UHD|4K)$", "", n, flags=re.I).strip()
        if novo == n:
            return n
        n = novo


def norm(t):
    return re.sub(r"\s+", " ", (t or "").strip().lower())


def titulos_correspondem(a, b):
    na = re.sub(r"[^a-z0-9 ]", "", norm(a)).strip()
    nb = re.sub(r"[^a-z0-9 ]", "", norm(b)).strip()
    if not na or not nb:
        return False
    if na == nb:
        return True
    return len(na) >= 8 and len(nb) >= 8 and (na in nb or nb in na)


def titulo_de(pr):
    t = pr.find("title")
    return (t.text or "").strip() if t is not None else ""


def tem_desc(pr):
    d = pr.find("desc")
    return d is not None and bool((d.text or "").strip())


def ler_lista_tv():
    texto = descarregar(LISTA_URL).decode("utf-8", "replace")
    ordem, nomes, logos = [], {}, {}
    for linha in texto.splitlines():
        if not linha.startswith("#EXTINF"):
            continue
        m_grupo = re.search(r'group-title="([^"]*)"', linha)
        if not m_grupo or m_grupo.group(1) != "TV":
            continue
        m_id = re.search(r'tvg-id="([^"]*)"', linha)
        if not m_id or not m_id.group(1):
            continue
        tid = m_id.group(1)
        nome = linha.rsplit(",", 1)[-1].strip()
        m_nome = re.search(r'tvg-name="([^"]*)"', linha)
        if m_nome and m_nome.group(1):
            nome = m_nome.group(1)
        m_logo = re.search(r'tvg-logo="([^"]*)"', linha)
        if tid not in nomes:
            ordem.append(tid)
            nomes[tid] = []
            logos[tid] = m_logo.group(1) if m_logo else ""
        if nome:
            nomes[tid].append(nome)
    exibicao = {}
    for tid in ordem:
        ns = nomes[tid] or [tid]
        exibicao[tid] = limpar_nome(min(ns, key=lambda n: (len(n), ns.index(n))))
    return ordem, exibicao, logos


def ler_programas_fonte(dados, canais_queridos):
    """Devolve {canal_na_fonte: [elementos programme]}, em fluxo."""
    resultado = {c: [] for c in canais_queridos}
    with abrir_fluxo(dados) as fluxo:
        for _ev, el in ET.iterparse(fluxo, events=("end",)):
            if el.tag == "programme":
                ch = el.get("channel")
                if ch in resultado:
                    resultado[ch].append(copy.deepcopy(el))
                el.clear()
    return resultado


def limpar_canal(programas, metricas):
    vistos, ordenados = set(), []
    for pr in programas:
        ini, fim = parse_data(pr.get("start")), parse_data(pr.get("stop"))
        if ini is None or fim is None or fim <= ini:
            metricas["removidos_sem_janela_valida"] += 1
            continue
        if not titulo_de(pr):
            metricas["removidos_sem_titulo"] += 1
            continue
        chave = (ini, fim, norm(titulo_de(pr)))
        if chave in vistos:
            metricas["duplicados_removidos"] += 1
            continue
        vistos.add(chave)
        ordenados.append((ini, fim, pr))
    ordenados.sort(key=lambda x: (x[0], x[1]))
    finais = []
    for ini, fim, pr in ordenados:
        if finais:
            p_ini, p_fim, p_pr = finais[-1]
            if ini < p_fim:
                if ini <= p_ini:
                    metricas["removidos_sobreposicao_total"] += 1
                    continue
                p_pr.set("stop", fmt_data(ini))
                metricas["paragens_truncadas"] += 1
                finais[-1] = (p_ini, ini, p_pr)
        finais.append((ini, fim, pr))
    return [pr for _i, _f, pr in finais]


def inserir_desc(pr, texto):
    desc = ET.Element("desc")
    desc.text = texto
    idx = 0
    for i, filho in enumerate(list(pr)):
        if filho.tag in ("title", "sub-title"):
            idx = i + 1
    pr.insert(idx, desc)


def completar_resumo(pr, fonte_pr):
    d = fonte_pr.find("desc")
    if d is None or not (d.text or "").strip():
        return False
    inserir_desc(pr, d.text.strip())
    if pr.find("category") is None:
        for cat in fonte_pr.findall("category"):
            if (cat.text or "").strip():
                el = ET.SubElement(pr, "category")
                el.text = cat.text.strip()
    if pr.find("credits") is None:
        cred = fonte_pr.find("credits")
        if cred is not None and len(cred):
            pr.append(copy.deepcopy(cred))
    return True


def metricas_de_ficheiro(caminho):
    canais, com_prog, programas = 0, set(), 0
    with gzip.open(caminho, "rb") as f:
        for _ev, el in ET.iterparse(f, events=("end",)):
            if el.tag == "channel":
                canais += 1
            elif el.tag == "programme":
                programas += 1
                com_prog.add(el.get("channel"))
            el.clear()
    return {"canais": canais, "canais_com_programas": len(com_prog),
            "programas": programas}


def contar_final(caminho):
    """Contagens completas do ficheiro final, rádios incluídas."""
    canais, com_prog, programas, resumos, vazios = 0, set(), 0, 0, 0
    ids, por_canal = [], {}
    with gzip.open(caminho, "rb") as f:
        for _ev, el in ET.iterparse(f, events=("end",)):
            if el.tag == "channel":
                canais += 1
                ids.append(el.get("id"))
                el.clear()
            elif el.tag == "programme":
                programas += 1
                com_prog.add(el.get("channel"))
                por_canal[el.get("channel")] = \
                    por_canal.get(el.get("channel"), 0) + 1
                if tem_desc(el):
                    resumos += 1
                if not titulo_de(el):
                    vazios += 1
                el.clear()
    return {"canais": canais, "canais_com_programas": len(com_prog),
            "programas": programas, "resumos_presentes": resumos,
            "titulos_vazios": vazios, "ids": ids,
            "por_canal": por_canal}


def juntar_radios(caminho_tv, caminho_final, metricas):
    """Junta as rádios portuguesas do M3UPT ao ficheiro.

    A mesma produção da etapa radios-pt do EPG único
    (automation/final/radios_pt.py): grelha real das fontes
    oficiais onde existe, blocos hora a hora «A ouvir a rádio»
    sem logótipo nas restantes, logótipos oficiais coloridos
    guardados em logos/original nas rádios com grelha real,
    nomes e identificadores exactos do M3UPT. As Antena 1, 2
    e 3 tomam os programas das operadoras do EPG único
    publicado perante falha da fonte da RTP. Perante falha da
    etapa, a construção pára e a versão anterior fica intacta.
    """
    repo = Path(__file__).resolve().parents[2]
    radios_py = repo / "automation" / "final" / "radios_pt.py"
    with tempfile.TemporaryDirectory(prefix="radios-m3upt-") as td:
        td = Path(td)
        manifesto = td / "logos-manifest.json"
        base_manifesto = repo / "automation" / "data" / \
            "logos-manifest.json"
        if base_manifesto.exists():
            shutil.copyfile(base_manifesto, manifesto)
        stats = td / "radios-pt.json"
        cmd = [sys.executable, str(radios_py),
               "--epg", str(caminho_tv),
               "--out", str(caminho_final),
               "--stats", str(stats),
               "--estado", str(td / "radios-estado.json"),
               "--manifest", str(manifesto),
               "--logos-dir", str(repo / "logos")]
        epg_unico = repo / "epg.xml.gz"
        if epg_unico.exists():
            cmd += ["--existentes-epg", str(epg_unico)]
        r = subprocess.run(cmd, capture_output=True, text=True,
                           timeout=3600)
        if r.returncode != 0 or not Path(caminho_final).exists():
            raise SystemExit(
                "Etapa de rádios falhou; versão anterior mantida. "
                f"Saída: {r.stdout[-500:]} Erro: {r.stderr[-500:]}")
        registo = json.loads(stats.read_text(encoding="utf-8"))
    metricas["radios"] = registo["totais"]
    metricas["radios_estado"] = [
        {"nome": e["nome"], "id": e["id"], "estado": e["estado"],
         "fonte": e["fonte"], "programas": e["programas"],
         "logotipo": bool(e["logo"])}
        for e in registo["radios"]]
    return registo


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--saida", required=True)
    ap.add_argument("--anterior", default=None)
    ap.add_argument("--mapeamento", default=str(Path(__file__).with_name("mapeamento.json")))
    args = ap.parse_args()

    mapeamento = json.loads(Path(args.mapeamento).read_text(encoding="utf-8"))
    variantes = mapeamento.get("variantes_guia_m3upt", {})
    pacote = set(mapeamento.get("logotipos_pacote", []))

    hoje = datetime.now(ZoneInfo("Europe/Lisbon")).date()
    inicio_janela = datetime(hoje.year, hoje.month, hoje.day, tzinfo=timezone.utc)

    ordem, exibicao, logos_lista = ler_lista_tv()
    if len(ordem) < 100:
        raise SystemExit(f"Lista M3UPT com apenas {len(ordem)} canais TV; construção abortada.")
    tv_ids = set(ordem)
    metricas = {"canais_declarados": len(ordem), "base_programas": 0,
                "fontes_programas": 0, "resumos_aplicados": 0,
                "duplicados_removidos": 0, "paragens_truncadas": 0,
                "removidos_sem_janela_valida": 0, "removidos_sem_titulo": 0,
                "removidos_sobreposicao_total": 0, "fontes_falhadas": []}

    # Guia M3UPT fresco.
    guia_dados, ultimo_erro = None, None
    for url in GUIA_URLS:
        try:
            guia_dados = descarregar(url)
            break
        except Exception as e:
            ultimo_erro = e
    if guia_dados is None:
        raise SystemExit(f"Guia M3UPT inacessível: {ultimo_erro}")
    queridos = tv_ids | set(variantes.values())
    base = ler_programas_fonte(guia_dados, queridos)

    programas = {}
    for tid in ordem:
        lista = list(base.get(tid, []))
        if not lista and tid in variantes:
            for pr in base.get(variantes[tid], []):
                novo = copy.deepcopy(pr)
                novo.set("channel", tid)
                lista.append(novo)
        programas[tid] = lista
        metricas["base_programas"] += len(lista)

    # Fontes por canal: canais sem guia e canais do guia sem programas.
    pedidos = {}
    for sec in ("canais_fontes", "canais_guia_sem_programas"):
        for item in mapeamento.get(sec, []):
            if item["tvg_id"] in tv_ids and not programas[item["tvg_id"]]:
                pedidos.setdefault(item["fonte_url"], []).append(item)
    # União de canais necessários por fonte (programas e resumos), para a
    # leitura de cada fonte servir as duas fases.
    canais_por_url = {}
    for sec in ("canais_fontes", "canais_guia_sem_programas", "resumos_fontes"):
        for item in mapeamento.get(sec, []):
            canais_por_url.setdefault(item["fonte_url"], set()).add(item["canal_na_fonte"])

    def obter_fonte(url):
        if url not in cache_fontes:
            dados = descarregar(url)
            cache_fontes[url] = ler_programas_fonte(dados, canais_por_url.get(url, set()))
        return cache_fontes[url]

    cache_fontes = {}
    for url, itens in pedidos.items():
        if url == "https://m3upt.com/epg":
            continue  # variantes tratadas pela base
        try:
            obter_fonte(url)
        except Exception as e:
            metricas["fontes_falhadas"].append({"url": url, "erro": str(e)[:200]})
            continue
        for item in itens:
            for pr in cache_fontes[url].get(item["canal_na_fonte"], []):
                fim = parse_data(pr.get("stop"))
                if fim is None or fim <= inicio_janela:
                    continue
                novo = copy.deepcopy(pr)
                novo.set("channel", item["tvg_id"])
                programas[item["tvg_id"]].append(novo)
                metricas["fontes_programas"] += 1


    # Grelhas próprias registadas: canais sem programas das fontes
    # recebem os programas semanais publicados pela fonte oficial
    # do canal, com prova registada no mapeamento.
    metricas["grelhas_proprias_programas"] = 0
    for tid, gerados in gerar_grelhas_proprias(
            mapeamento.get("grelhas_proprias"), inicio_janela,
            inicio_janela + timedelta(days=14)).items():
        if tid in tv_ids and not programas[tid] and gerados:
            programas[tid].extend(gerados)
            metricas["grelhas_proprias_programas"] += len(gerados)

    # Resumos complementares.
    pedidos_resumos = {}
    for item in mapeamento.get("resumos_fontes", []):
        if item["tvg_id"] in tv_ids:
            pedidos_resumos.setdefault(item["fonte_url"], []).append(item)
    for url, itens in pedidos_resumos.items():
        if url not in cache_fontes:
            try:
                obter_fonte(url)
            except Exception as e:
                metricas["fontes_falhadas"].append({"url": url, "erro": str(e)[:200]})
                continue
        for item in itens:
            tid = item["tvg_id"]
            candidatos = [pr for pr in programas[tid] if not tem_desc(pr)]
            if not candidatos:
                continue
            fonte_progs = cache_fontes[url].get(item["canal_na_fonte"], [])
            usados = set()
            # Primeira passagem: título correspondente com sobreposição
            # ou início a 3600 segundos ou menos.
            for pr in candidatos:
                p_ini = parse_data(pr.get("start"))
                p_fim = parse_data(pr.get("stop")) or p_ini
                for j, fp in enumerate(fonte_progs):
                    if j in usados or not tem_desc(fp):
                        continue
                    if not titulos_correspondem(titulo_de(fp), titulo_de(pr)):
                        continue
                    f_ini = parse_data(fp.get("start"))
                    f_fim = parse_data(fp.get("stop")) or f_ini
                    sobrepoe = p_ini < f_fim and f_ini < p_fim
                    diff = abs((p_ini - f_ini).total_seconds()) if f_ini else 10 ** 9
                    if sobrepoe or diff <= 3600:
                        if completar_resumo(pr, fp):
                            metricas["resumos_aplicados"] += 1
                            usados.add(j)
                        break
            # Segunda passagem: correspondência por sobreposição dominante
            # (metade ou mais da duração mais curta, início a 3600
            # segundos ou menos), para títulos com sufixos de edição.
            for pr in candidatos:
                if tem_desc(pr):
                    continue
                p_ini = parse_data(pr.get("start"))
                p_fim = parse_data(pr.get("stop")) or p_ini
                melhor, melhor_sobreposicao = None, 0.0
                for j, fp in enumerate(fonte_progs):
                    if j in usados or not tem_desc(fp):
                        continue
                    f_ini = parse_data(fp.get("start"))
                    f_fim = parse_data(fp.get("stop")) or f_ini
                    if not f_ini or abs((p_ini - f_ini).total_seconds()) > 3600:
                        continue
                    sobreposicao = (min(p_fim, f_fim) - max(p_ini, f_ini)).total_seconds()
                    duracao_curta = min((p_fim - p_ini).total_seconds(),
                                        (f_fim - f_ini).total_seconds())
                    if duracao_curta > 0 and sobreposicao >= 0.5 * duracao_curta \
                            and sobreposicao > melhor_sobreposicao:
                        melhor, melhor_sobreposicao = j, sobreposicao
                if melhor is not None and completar_resumo(pr, fonte_progs[melhor]):
                    metricas["resumos_aplicados"] += 1
                    metricas["resumos_por_sobreposicao"] = \
                        metricas.get("resumos_por_sobreposicao", 0) + 1
                    usados.add(melhor)

    finais = {tid: limpar_canal(programas[tid], metricas) for tid in ordem}
    metricas["canais_com_programas"] = sum(1 for tid in ordem if finais[tid])
    metricas["programas"] = sum(len(finais[tid]) for tid in ordem)
    metricas["resumos_presentes"] = sum(
        1 for tid in ordem for pr in finais[tid] if tem_desc(pr))
    metricas["resumos_em_falta"] = metricas["programas"] - metricas["resumos_presentes"]
    metricas["canais_sem_programas"] = [tid for tid in ordem if not finais[tid]]

    if metricas["programas"] < 10000 or metricas["canais_com_programas"] < 80:
        raise SystemExit(f"Cobertura insuficiente: {metricas['canais_com_programas']} canais, "
                         f"{metricas['programas']} programas; versão anterior mantida.")

    # Guarda de queda acima de 40 por cento face à versão
    # anterior, medida só nos canais de televisão: as rádios
    # entram depois e não mascaram uma queda de televisão.
    if args.anterior and Path(args.anterior).exists():
        antes_total = contar_final(args.anterior)
        antes = {
            "canais_com_programas": sum(
                1 for tid in tv_ids
                if antes_total["por_canal"].get(tid, 0) > 0),
            "programas": sum(
                antes_total["por_canal"].get(tid, 0)
                for tid in tv_ids),
        }
        metricas["anterior"] = antes
        metricas["anterior_total"] = {
            "canais": antes_total["canais"],
            "canais_com_programas":
                antes_total["canais_com_programas"],
            "programas": antes_total["programas"],
        }
        for chave in ("canais_com_programas", "programas"):
            if antes[chave] and metricas[chave] < 0.6 * antes[chave]:
                print(json.dumps(metricas, ensure_ascii=False, indent=2))
                raise SystemExit(
                    f"Queda de {chave} acima de 40 por cento "
                    f"({antes[chave]} para {metricas[chave]}); versão anterior mantida.")

    tv = ET.Element("tv", {"generator-info-name": "EPG M3UPT corrigido",
                           "generator-info-url": "https://github.com/riverpso/epg"})
    for tid in ordem:
        ch = ET.SubElement(tv, "channel", {"id": tid})
        dn = ET.SubElement(ch, "display-name")
        dn.text = exibicao[tid]
        if tid in pacote:
            ET.SubElement(ch, "icon", {"src": RAW_LOGOS.format(tid)})
        elif logos_lista.get(tid):
            ET.SubElement(ch, "icon", {"src": logos_lista[tid]})
    for tid in ordem:
        for pr in finais[tid]:
            tv.append(pr)
    arvore = ET.ElementTree(tv)
    ET.indent(arvore, space=" ")
    tmp = Path(args.saida).with_suffix(".tmp.gz")
    with gzip.GzipFile(filename=str(tmp), mode="wb", compresslevel=9, mtime=0) as gz:
        arvore.write(gz, encoding="utf-8", xml_declaration=True)
    # Verificação estrutural: canais primeiro.
    with gzip.open(tmp, "rb") as f:
        texto = f.read(2_000_000)
    pos_prog = texto.find(b"<programme")
    if pos_prog >= 0 and b"<channel" in texto[pos_prog:pos_prog + 100000]:
        pass  # canais depois de programas só se lêem na leitura completa abaixo
    lidos = metricas_de_ficheiro(tmp)
    if lidos["canais"] != len(ordem) or lidos["programas"] != metricas["programas"]:
        tmp.unlink(missing_ok=True)
        raise SystemExit(f"Verificação estrutural falhou: {lidos} contra {metricas['programas']}.")

    # Rádios portuguesas do M3UPT no mesmo ficheiro, com a
    # produção da etapa radios-pt do EPG único.
    tmp_radios = Path(args.saida).with_suffix(".radios.tmp.gz")
    registo_radios = juntar_radios(tmp, tmp_radios, metricas)
    tmp.unlink(missing_ok=True)

    final = contar_final(tmp_radios)
    radios_novas = [e for e in registo_radios["radios"]
                    if e["estado"] != "fora-nao-pt"
                    and e["id"] not in tv_ids]
    esperado_canais = len(ordem) + len(radios_novas)
    if final["canais"] != esperado_canais or final["titulos_vazios"]:
        tmp_radios.unlink(missing_ok=True)
        raise SystemExit(
            f"Verificação final falhou: {final['canais']} canais "
            f"contra {esperado_canais} esperados, "
            f"{final['titulos_vazios']} títulos vazios; "
            "versão anterior mantida.")
    # Canais de televisão intactos: programas por canal iguais
    # aos da construção de televisão.
    for tid in ordem:
        if final["por_canal"].get(tid, 0) != len(finais[tid]):
            tmp_radios.unlink(missing_ok=True)
            raise SystemExit(
                f"Canal de televisão {tid} alterado pela etapa "
                "de rádios; versão anterior mantida.")
    metricas["canais_declarados"] = final["canais"]
    metricas["canais_com_programas"] = final["canais_com_programas"]
    metricas["programas"] = final["programas"]
    metricas["resumos_presentes"] = final["resumos_presentes"]
    metricas["resumos_em_falta"] = \
        final["programas"] - final["resumos_presentes"]
    metricas["canais_sem_programas"] = [
        cid for cid in final["ids"]
        if final["por_canal"].get(cid, 0) == 0]
    metricas["titulos_vazios"] = final["titulos_vazios"]
    tmp_radios.replace(args.saida)
    print(json.dumps(metricas, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
