#!/usr/bin/env python3
"""FERRAMENTA EXTERNA AO CAMINHO DIÁRIO (desde 19 de Dezembro de 2026).

A construção diária não cria logótipos nem repõe ficheiros: perante
ficheiro em falta regista logos_em_falta. Este ficheiro fica como
ferramenta de trabalho externo e recusa execução sem
EPG_FERRAMENTA_LOGOS=1.

Garante ficheiro para cada ícone referenciado pelo EPG Vodafone.

Para cada ícone de logos/vodafone em falta no pacote de trabalho:
repõe do pacote anterior quando existe; senão converte o logótipo
a cores do mesmo canal dos pacotes original, NOS ou DIGI para o
branco Vodafone; sem fonte do próprio canal, cria logótipo de
texto branco com o nome do canal. Nunca usa logótipo de outro
canal. Cada criação fica registada na saída.
"""
import argparse
import gzip
import os
import re
import shutil
import sys
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PIL import Image, ImageDraw, ImageFont

import os as _os
if _os.environ.get("EPG_FERRAMENTA_LOGOS") != "1":
    raise SystemExit("ferramenta externa ao caminho diário: definir EPG_FERRAMENTA_LOGOS=1 apenas em trabalho externo à construção diária")

ap = argparse.ArgumentParser()
ap.add_argument("--epg", required=True)
ap.add_argument("--logos-dir", required=True)
ap.add_argument("--backup", default="")
a = ap.parse_args()

FONTE = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
destino_dir = os.path.join(a.logos_dir, "vodafone")
os.makedirs(destino_dir, exist_ok=True)

canais = {}
with gzip.open(a.epg, "rb") as f:
    for _ev, el in ET.iterparse(f, events=("end",)):
        if el.tag == "channel":
            ic = el.find("icon")
            dn = el.find("display-name")
            canais[el.get("id")] = {
                "icon": ic.get("src") if ic is not None else None,
                "nome": (dn.text or el.get("id")) if dn is not None else el.get("id"),
            }
            el.clear()
        elif el.tag == "programme":
            el.clear()

def texto_branco(nome):
    tela = Image.new("RGBA", (512, 512), (0, 0, 0, 0))
    d = ImageDraw.Draw(tela)
    tamanho = 90
    while tamanho > 20:
        fonte = ImageFont.truetype(FONTE, tamanho)
        cx = d.textbbox((0, 0), nome, font=fonte)
        if cx[2] - cx[0] <= 470:
            break
        tamanho -= 6
    fonte = ImageFont.truetype(FONTE, tamanho)
    cx = d.textbbox((0, 0), nome, font=fonte)
    d.text(((512 - (cx[2] - cx[0])) // 2 - cx[0],
            (512 - (cx[3] - cx[1])) // 2 - cx[1]),
           nome, fill=(255, 255, 255, 255), font=fonte)
    return tela

criados = []
falhas = []
for cid, info in sorted(canais.items()):
    url = info["icon"] or ""
    m = re.search(r"/logos/vodafone/([^/]+)$", url)
    if not m:
        continue
    fn = m.group(1)
    destino = os.path.join(destino_dir, fn)
    if os.path.exists(destino):
        continue
    feito = None
    if a.backup and os.path.exists(os.path.join(a.backup, fn)):
        shutil.copyfile(os.path.join(a.backup, fn), destino)
        feito = "reposto do pacote anterior"
    else:
        for pacote in ("original", "nos", "digi"):
            fonte = os.path.join(a.logos_dir, pacote, fn)
            if not os.path.exists(fonte):
                continue
            try:
                from conversao_branco import converter
                img, metodo, _diag = converter(Image.open(fonte).convert("RGBA"))
            except Exception as e:  # noqa: BLE001
                img, metodo = None, f"erro {e}"
            if img is not None:
                img.save(destino)
                feito = f"convertido do pacote {pacote} ({metodo})"
                break
    if not feito:
        try:
            texto_branco(info["nome"]).save(destino)
            feito = "logótipo de texto branco criado com o nome do canal"
        except Exception as e:  # noqa: BLE001
            falhas.append(f"{cid}: {e}")
            continue
    criados.append(f"{cid} {fn}: {feito}")

for c in criados:
    print("ícone garantido:", c)
print(f"canais: {len(canais)}; ícones criados: {len(criados)}; falhas: {len(falhas)}")
if falhas:
    print("FALHAS:", "; ".join(falhas))
    sys.exit(1)
