#!/usr/bin/env python3
"""Tradução guardada de resumos e subtítulos.

Âmbito fechado: só elementos desc e sub-title dos canais
listados em canais-traducao-pt.json, canais .pt em língua
estrangeira. Títulos ficam como estão. A chave da cache é
SHA-1 do texto exacto; texto sem cache fica como está e a
falta regista-se nas estatísticas, sem tradução inventada.
Prefixo de temporada S com dois dígitos passa a T só em
sub-title traduzido ou já português nesse padrão; códigos
de época desportiva como S202627 ficam como estão.
"""
import argparse
import gzip
import hashlib
import json
import os
import re
import xml.etree.ElementTree as ET

TEMPORADA = re.compile(r"^S(\d{2})(?=$|[\s:.\-])")


def traduzir(texto, cache):
    if not texto:
        return texto, False
    chave = hashlib.sha1(texto.encode("utf-8")).hexdigest()
    novo = cache.get(chave)
    return (novo, True) if novo else (texto, False)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--epg", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--stats", required=True)
    ap.add_argument("--cache", required=True)
    ap.add_argument("--canais", required=True)
    args = ap.parse_args()

    cache = json.load(open(args.cache, encoding="utf-8"))
    canais = set(json.load(open(args.canais, encoding="utf-8")))
    stats = {
        "canais_ambito": len(canais),
        "entradas_cache": len(cache),
        "programas_ambito": 0,
        "resumos_vistos": 0,
        "resumos_traduzidos": 0,
        "subtitulos_vistos": 0,
        "subtitulos_traduzidos": 0,
        "temporadas_convertidas": 0,
        "textos_sem_cache": 0,
        "canais_com_traducao": [],
    }
    canais_com = set()
    tmp = args.out + ".tmp"
    with gzip.open(args.epg, "rb") as fin, \
            gzip.open(tmp, "wb", compresslevel=9) as fout:
        fout.write(b"<?xml version='1.0' encoding='utf-8'?>\n")
        aberto = False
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
                if el.get("channel") in canais:
                    stats["programas_ambito"] += 1
                    for tag, visto, feito in (
                            ("desc", "resumos_vistos",
                             "resumos_traduzidos"),
                            ("sub-title", "subtitulos_vistos",
                             "subtitulos_traduzidos")):
                        for filho in el.findall(tag):
                            if not (filho.text or "").strip():
                                continue
                            stats[visto] += 1
                            novo, ok = traduzir(filho.text, cache)
                            if ok:
                                filho.text = novo
                                stats[feito] += 1
                                canais_com.add(el.get("channel"))
                            else:
                                stats["textos_sem_cache"] += 1
                            if tag == "sub-title":
                                convertido, n = TEMPORADA.subn(
                                    r"T\1", filho.text or "", count=1)
                                if n:
                                    filho.text = convertido
                                    stats["temporadas_convertidas"] += 1
                fout.write(ET.tostring(el, encoding="utf-8") + b"\n")
                el.clear()
        fout.write(b"</tv>\n")
    os.replace(tmp, args.out)
    stats["canais_com_traducao"] = sorted(canais_com)
    with open(args.stats, "w", encoding="utf-8") as f:
        json.dump(stats, f, ensure_ascii=False, indent=1)
    print(json.dumps({k: v for k, v in stats.items()
                      if k != "canais_com_traducao"},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
