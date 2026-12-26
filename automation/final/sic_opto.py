#!/usr/bin/env python3
"""SIC Replay e SIC Alta Definição pela fonte original SIC Opto.

Decisão do Pedro: escolher os dois canais especiais na fonte
original opto.sic.pt para o EPG único e usar a mesma conta,
isto é, a mesma fonte e a mesma recolha, para a versão branca
e para a versão a cores. Não há fonte diferente para cada
versão: uma recolha por canal alimenta as duas entradas, com
programas idênticos clonados.

Entradas:
- branca: SIC.Replay.pt e SIC.Alta.Definição.pt, nome visível
  SIC Replay e SIC Alta Definição, logótipo branco guardado em
  logos/vodafone;
- a cores: SIC.Replay.cor.pt e SIC.Alta.Definição.cor.pt, nome
  visível SIC Replay (Cor PT) e SIC Alta Definição (Cor PT),
  logótipo a cores original da SIC Opto quando acessível em
  logos/opto. Sem acesso público provado em 2026-12-22, com
  403: geo bloqueado daqui, fica reserva NOS guardada em
  logos/nos, sem inventar origem Opto.

A recolha segue a configuração pública opto.sic.pt do
iptv-org/epg em revisão fixada no fluxo diário: ficheiro de
canais próprio sic-opto.channels.xml, ao lado deste módulo,
com site opto.sic.pt e site_id de cada canal, e leitura do
serviço https://opto.sic.pt/api/v1/content/epg por janela de
oito dias. A configuração de origem declara título, número de
temporada e de episódio, início e fim; não declara resumo nem
categoria, por isso resumos e categorias ficam a zero nesta
fonte e nenhuma grelha é inventada. Perante falha da recolha
ou zero programas, as entradas ficam como estão no candidato e
a falha regista-se nas estatísticas, sem apagar programas bons
anteriores. A entrada NOS a cores destes dois canais deixa de
nascer em entradas_operadoras.py, para não haver terceira
versão duplicada ao lado da branca e da (Cor PT).
"""
import argparse
import copy
import gzip
import json
import os
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

RAW = "https://raw.githubusercontent.com/riverpso/epg/main/logos/"
ELEMENTOS_TIVIMATE = {"title", "sub-title", "desc", "category",
                      "episode-num", "date", "rating"}
CANAIS = [
    {"nome": "SIC Replay", "base": "SIC.Replay.pt",
     "cor": "SIC.Replay.cor.pt",
     "site_id": "d47400e0-19d9-4f71-94f4-2b4cfdc1a2ca",
     "logo_branco": "vodafone/SIC.Replay.pt.png",
     "logo_cor": "nos/SICReplay.pt.png"},
    {"nome": "SIC Alta Definição", "base": "SIC.Alta.Definição.pt",
     "cor": "SIC.Alta.Definição.cor.pt",
     "site_id": "549519c3-31fa-42de-a621-15e981082fd9",
     "logo_branco": "vodafone/SIC.Alta.Definicao.pt.png",
     "logo_cor": "nos/SICAltaDefinicao.pt.png"},
]


def recolher(canal, inicio, fim, fixture=None):
    if fixture is not None:
        itens = fixture.get(canal["site_id"], [])
    else:
        url = ("https://opto.sic.pt/api/v1/content/epg"
               f"?startDate={int(inicio.timestamp())}"
               f"&endDate={int(fim.timestamp())}"
               f"&channels={canal['site_id']}")
        pedido = urllib.request.Request(
            url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(pedido, timeout=60) as resp:
            itens = json.loads(resp.read().decode("utf-8"))
    if not isinstance(itens, list):
        return []
    programas = []
    for item in itens:
        titulo = (item.get("title") or "").strip()
        if not titulo or not item.get("start_time") \
                or not item.get("end_time"):
            continue
        ini = datetime.fromtimestamp(item["start_time"],
                                     tz=timezone.utc)
        fim_p = datetime.fromtimestamp(item["end_time"],
                                       tz=timezone.utc)
        if fim_p <= ini:
            fim_p = ini + timedelta(minutes=30)
        pr = ET.Element("programme", {
            "start": ini.strftime("%Y%m%d%H%M%S +0000"),
            "stop": fim_p.strftime("%Y%m%d%H%M%S +0000"),
            "channel": canal["base"]})
        ET.SubElement(pr, "title").text = titulo
        temporada = item.get("season_number")
        episodio = item.get("episode_number")
        if temporada and episodio:
            ET.SubElement(pr, "sub-title").text = (
                f"T{int(temporada):02d}: E{int(episodio)}")
            ET.SubElement(pr, "episode-num",
                          {"system": "xmltv_ns"}).text = (
                f"{int(temporada) - 1}.{int(episodio) - 1}.")
        programas.append(pr)
    programas.sort(key=lambda p: (p.get("start"), p.get("stop")))
    limpos, ocupados = [], []
    for pr in programas:
        ini, fim_p = pr.get("start"), pr.get("stop")
        if any(ini < e2 and s2 < fim_p for s2, e2 in ocupados):
            continue
        ocupados.append((ini, fim_p))
        limpos.append(pr)
    return limpos


def clonar(programas, novo_id):
    copias = []
    for pr in programas:
        copia = copy.deepcopy(pr)
        copia.set("channel", novo_id)
        for filho in list(copia):
            if filho.tag not in ELEMENTOS_TIVIMATE:
                copia.remove(filho)
        copias.append(copia)
    return copias


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--epg", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--stats", required=True)
    ap.add_argument("--logos-dir", default=None)
    ap.add_argument("--fixture-json", default=None,
                    help="só para teste local sem rede")
    args = ap.parse_args()

    fixture = None
    if args.fixture_json:
        fixture = json.load(open(args.fixture_json, encoding="utf-8"))
    hoje = datetime.now(ZoneInfo("Europe/Lisbon")).date()
    inicio = datetime(hoje.year, hoje.month, hoje.day,
                      tzinfo=timezone.utc)
    fim = inicio + timedelta(days=8)

    recolhidos, stats = {}, {}
    for canal in CANAIS:
        registo = {"nome": canal["nome"], "base": canal["base"],
                   "cor": canal["cor"], "fonte": "opto.sic.pt",
                   "site_id": canal["site_id"], "programas": 0,
                   "resumos": 0, "categorias": 0,
                   "logo_branco": RAW + canal["logo_branco"],
                   "logo_cor": RAW + canal["logo_cor"],
                   "aplicada": False, "razao": ""}
        for chave, rel in (("logo_branco_guardado",
                            canal["logo_branco"]),
                           ("logo_cor_guardado",
                            canal["logo_cor"])):
            registo[chave] = (
                os.path.exists(os.path.join(args.logos_dir, rel))
                if args.logos_dir else None)
        try:
            programas = recolher(canal, inicio, fim, fixture)
        except Exception as exc:  # noqa: BLE001
            programas = []
            registo["razao"] = f"falha da recolha: {exc}"
        if programas:
            recolhidos[canal["base"]] = programas
            registo["programas"] = len(programas)
            registo["aplicada"] = True
        elif not registo["razao"]:
            registo["razao"] = "fonte opto.sic.pt com zero programas"
        stats[canal["base"]] = registo

    ids_alvo = {c["base"] for c in CANAIS} | {c["cor"] for c in CANAIS}
    ids_aplicar = set()
    for canal in CANAIS:
        if canal["base"] in recolhidos:
            ids_aplicar.add(canal["base"])
            ids_aplicar.add(canal["cor"])

    novos_canais = []
    for canal in CANAIS:
        if canal["base"] not in recolhidos:
            continue
        for cid, nome, logo in (
                (canal["base"], canal["nome"], canal["logo_branco"]),
                (canal["cor"], f"{canal['nome']} (Cor PT)",
                 canal["logo_cor"])):
            el = ET.Element("channel", {"id": cid})
            ET.SubElement(el, "display-name").text = nome
            ET.SubElement(el, "icon", {"src": RAW + logo})
            novos_canais.append(el)

    tmp = args.out + ".tmp"
    with gzip.open(args.epg, "rb") as fin, \
            gzip.open(tmp, "wb", compresslevel=9) as fout:
        fout.write(b"<?xml version='1.0' encoding='utf-8'?>\n")
        aberto = canais_escritos = False
        for ev, el in ET.iterparse(fin, events=("start", "end")):
            if ev == "start" and el.tag == "tv" and not aberto:
                attrs = "".join(
                    f' {k}="{ET._escape_attrib(v)}"'
                    for k, v in el.attrib.items())
                fout.write(f"<tv{attrs}>\n".encode("utf-8"))
                aberto = True
            elif ev == "end" and el.tag == "channel":
                if el.get("id") not in ids_aplicar:
                    fout.write(ET.tostring(el, encoding="utf-8")
                               + b"\n")
                el.clear()
            elif ev == "end" and el.tag == "programme":
                if not canais_escritos:
                    for canal_el in novos_canais:
                        fout.write(ET.tostring(canal_el,
                                               encoding="utf-8")
                                   + b"\n")
                    canais_escritos = True
                if el.get("channel") not in ids_aplicar:
                    fout.write(ET.tostring(el, encoding="utf-8")
                               + b"\n")
                el.clear()
        if not canais_escritos:
            for canal_el in novos_canais:
                fout.write(ET.tostring(canal_el, encoding="utf-8")
                           + b"\n")
        for canal in CANAIS:
            programas = recolhidos.get(canal["base"], [])
            for pr in clonar(programas, canal["base"]):
                fout.write(ET.tostring(pr, encoding="utf-8") + b"\n")
            for pr in clonar(programas, canal["cor"]):
                fout.write(ET.tostring(pr, encoding="utf-8") + b"\n")
        fout.write(b"</tv>\n")
    os.replace(tmp, args.out)

    resumo = {"canais": stats,
              "aplicados": sum(1 for r in stats.values()
                               if r["aplicada"]),
              "programas_por_versao": sum(
                  r["programas"] for r in stats.values())}
    with open(args.stats, "w", encoding="utf-8") as f:
        json.dump(resumo, f, ensure_ascii=False, indent=1)
    print(json.dumps(resumo, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
