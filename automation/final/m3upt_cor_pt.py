#!/usr/bin/env python3
"""Entradas a cores (Cor PT) dos canais tirados do M3UPT.

Decisão do Pedro: as duas versões lado a lado no EPG único. A
entrada actual fica intacta. Ao lado dela nasce uma entrada
gémea a cores para todos os canais da lista confirmada M3UPT,
25 mais MovieSphere e Assim é Portugal. SIC Replay e SIC
Alta Definição ficam fora deste módulo, porque nascem em
sic_opto.py da mesma recolha opto.sic.pt para versão branca e
versão a cores, sem duplicação. O nome visível na grelha de
escolha de EPG é o nome inteiro do canal seguido de (Cor PT),
por exemplo SIC Replay (Cor PT). O identificador técnico é
estável e distinto: tronco do identificador base mais .cor.pt,
por exemplo AfricanewsEnglish.cor.pt e SIC.Replay.cor.pt.

Programas da entrada a cores: nos 18 canais da via final, os
mesmos programas já inseridos na entrada actual do candidato,
clonados sem cortes de resumos nem de categorias. Nos 9 canais
da lista confirmada marcados ja_na_final, que a via final não
junta outra vez porque já existem por outra fonte, os programas
vêm frescos da fonte M3UPT na mesma janela de oito dias, para a
versão a cores ser mesmo a versão dos canais tirados do M3UPT.
Perante
canal sem programas frescos nem base com programas, a entrada a
cores não nasce e a falta fica nas estatísticas, sem grelha
inventada.

Logótipo a cores: ficheiro guardado em logos/m3upt com o nome
do identificador base, por exemplo logos/m3upt/MovieSphere.us.png.
A construção diária só lê o ficheiro guardado e regista falta;
não cria nem substitui logótipos. Nos programas clonados ficam
só os elementos com uso no TiviMate: title, sub-title, desc,
category, episode-num, date e rating. Icon de programa e
credits saem da cópia a cores.
"""
import argparse
import copy
import gzip
import json
import os
import sys
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

RAW_COR = "https://raw.githubusercontent.com/riverpso/epg/main/logos/m3upt/"
ELEMENTOS_TIVIMATE = {"title", "sub-title", "desc", "category",
                      "episode-num", "date", "rating"}


def id_cor(base):
    tronco = base.rsplit(".", 1)[0] if "." in base else base
    return tronco + ".cor.pt"


def limpar_programa(pr, novo_cid):
    copia = copy.deepcopy(pr)
    copia.set("channel", novo_cid)
    for filho in list(copia):
        if filho.tag not in ELEMENTOS_TIVIMATE:
            copia.remove(filho)
    return copia


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--epg", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--stats", required=True)
    ap.add_argument("--lista-confirmada", required=True)
    ap.add_argument("--logos-dir", default=None,
                    help="pasta logos do repositório, para "
                         "confirmar ficheiros guardados")
    args = ap.parse_args()

    lista = json.load(open(args.lista_confirmada, encoding="utf-8"))
    alvos = []
    for canal in lista["lista25"]:
        alvos.append({
            "nome": canal["nome"],
            "base": canal["tvg_id"],
            "logo": canal["tvg_id"] + ".png",
            "fonte": "m3upt-fresco" if canal.get("ja_na_final")
                     else "clone-base",
        })
    alvos.append({"nome": "MovieSphere", "base": "MovieSphere.us",
                  "logo": "MovieSphere.us.png",
                  "fonte": "clone-base"})
    for grelha in lista.get("grelhas_proprias", []):
        alvos.append({"nome": grelha["nome"],
                      "base": grelha["tvg_id"],
                      "logo": grelha["tvg_id"] + ".png",
                      "fonte": "clone-base"})

    # Programas frescos M3UPT só para os ja_na_final. A junção
    # diária já sabe descarregar e limpar sem sobreposições.
    frescos = {}
    falha_fresco = None
    ids_frescos = [a["base"] for a in alvos
                   if a["fonte"] == "m3upt-fresco"]
    if ids_frescos:
        try:
            m3upt_dir = os.environ.get(
                "EPG_M3UPT_DIR",
                os.path.join(os.path.dirname(os.path.abspath(__file__)),
                             "..", "m3upt"))
            sys.path.insert(0, m3upt_dir)
            import juntar_m3upt_diario as m3upt
            hoje = datetime.now(ZoneInfo("Europe/Lisbon")).date()
            inicio = datetime(hoje.year, hoje.month, hoje.day,
                              tzinfo=timezone.utc)
            fim = inicio + timedelta(days=8)
            m3upt.descarregar()
            brutos = m3upt.carregar(set(ids_frescos), inicio, fim)
            for cid in ids_frescos:
                frescos[cid] = m3upt.limpar(brutos.get(cid, []))
        except Exception as exc:  # noqa: BLE001
            falha_fresco = f"{type(exc).__name__}: {exc}"

    bases_clone = {a["base"] for a in alvos
                   if a["fonte"] == "clone-base"}
    canais_existentes = set()
    programas_base = {cid: [] for cid in bases_clone}
    with gzip.open(args.epg, "rb") as f:
        for _ev, el in ET.iterparse(f, events=("end",)):
            if el.tag == "channel":
                if el.get("id"):
                    canais_existentes.add(el.get("id"))
                el.clear()
            elif el.tag == "programme":
                cid = el.get("channel")
                if cid in programas_base:
                    programas_base[cid].append(copy.deepcopy(el))
                el.clear()

    novos_canais = []
    novos_programas = []
    stats = {}
    for alvo in alvos:
        base = alvo["base"]
        novo_id = id_cor(base)
        if alvo["fonte"] == "m3upt-fresco":
            origem = frescos.get(base, [])
        else:
            origem = programas_base.get(base, [])
        logo_ok = None
        if args.logos_dir:
            logo_ok = os.path.exists(os.path.join(
                args.logos_dir, "m3upt", alvo["logo"]))
        registo = {
            "nome": alvo["nome"],
            "base": base,
            "id_cor": novo_id,
            "nome_visivel": f"{alvo['nome']} (Cor PT)",
            "fonte_programas": alvo["fonte"],
            "base_presente": base in canais_existentes,
            "programas": 0,
            "resumos": 0,
            "categorias": 0,
            "logo": RAW_COR + alvo["logo"],
            "logo_guardado": logo_ok,
            "criada": False,
            "razao": "",
        }
        if novo_id in canais_existentes:
            registo["razao"] = "identificador a cores já existe"
            stats[novo_id] = registo
            continue
        if not origem:
            registo["razao"] = (
                "sem programas frescos M3UPT na janela"
                if alvo["fonte"] == "m3upt-fresco"
                else "entrada base sem programas no candidato")
            if falha_fresco and alvo["fonte"] == "m3upt-fresco":
                registo["razao"] += f"; falha da fonte: {falha_fresco}"
            stats[novo_id] = registo
            continue
        canal = ET.Element("channel", {"id": novo_id})
        dn = ET.SubElement(canal, "display-name")
        dn.text = registo["nome_visivel"]
        ET.SubElement(canal, "icon", {"src": registo["logo"]})
        novos_canais.append(canal)
        for pr in origem:
            copia = limpar_programa(pr, novo_id)
            novos_programas.append(copia)
            registo["programas"] += 1
            if (copia.findtext("desc") or "").strip():
                registo["resumos"] += 1
            if copia.find("category") is not None:
                registo["categorias"] += 1
        registo["criada"] = True
        stats[novo_id] = registo

    tmp = args.out + ".tmp"
    with gzip.open(args.epg, "rb") as fin, \
            gzip.open(tmp, "wb", compresslevel=9) as fout:
        fout.write(b"<?xml version='1.0' encoding='utf-8'?>\n")
        aberto = False
        canais_escritos = False
        for ev, el in ET.iterparse(fin, events=("start", "end")):
            if ev == "start" and el.tag == "tv" and not aberto:
                attrs = "".join(
                    f' {k}="{ET._escape_attrib(v)}"'
                    for k, v in el.attrib.items())
                fout.write(f"<tv{attrs}>\n".encode("utf-8"))
                aberto = True
            elif ev == "end" and el.tag == "channel":
                fout.write(ET.tostring(el, encoding="utf-8") + b"\n")
                el.clear()
            elif ev == "end" and el.tag == "programme":
                if not canais_escritos:
                    for canal in novos_canais:
                        fout.write(ET.tostring(
                            canal, encoding="utf-8") + b"\n")
                    canais_escritos = True
                fout.write(ET.tostring(el, encoding="utf-8") + b"\n")
                el.clear()
        if not canais_escritos:
            for canal in novos_canais:
                fout.write(ET.tostring(canal, encoding="utf-8") + b"\n")
        for pr in novos_programas:
            fout.write(ET.tostring(pr, encoding="utf-8") + b"\n")
        fout.write(b"</tv>\n")
    os.replace(tmp, args.out)

    resumo = {
        "alvos": len(alvos),
        "criadas": sum(1 for r in stats.values() if r["criada"]),
        "sem_criar": [r for r in stats.values() if not r["criada"]],
        "programas_adicionados": sum(
            r["programas"] for r in stats.values()),
        "resumos_adicionados": sum(
            r["resumos"] for r in stats.values()),
        "categorias_adicionadas": sum(
            r["categorias"] for r in stats.values()),
        "falha_fonte_fresca": falha_fresco,
        "canais": stats,
    }
    with open(args.stats, "w", encoding="utf-8") as f:
        json.dump(resumo, f, ensure_ascii=False, indent=1)
    print(json.dumps({k: resumo[k] for k in (
        "alvos", "criadas", "programas_adicionados",
        "resumos_adicionados", "categorias_adicionadas")},
        ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
