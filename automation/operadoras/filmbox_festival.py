#!/usr/bin/env python3
"""FilmBox+ Festival com programas da fonte DIGI nos três lados

- EPG Vodafone e EPG principal, canal português FilmBox.Festival.pt,
  logótipo Vodafone a preto e branco sem caixa verde.
- Ficheiro Claro, canal FILMBOX.FESTIVAL.br no padrão de
  identificadores Claro (palavras em maiúsculas separadas por pontos
  com sufixo .br, como FILM.ARTS.br), logótipo oficial a cores em
  logos/claro/FILMBOX.FESTIVAL.br.png, nome sem HD.
- EPG principal, versão brasileira FilmBox.Festival.br com os mesmos
  programas e logótipo oficial a cores do pacote Claro, para listas
  brasileiras ligarem directamente.

Corre antes da verificação e publicação: garante os canais e troca
os programas pelos da DIGI em cada ficheiro. Os horários vão em hora
universal, por isso o mesmo programa serve Portugal e Brasil com
conversão automática no aparelho.

Desenho final de logótipos (19 de Dezembro de 2026): nenhum
logótipo é criado, copiado ou convertido nesta etapa. O ícone só
entra perante ficheiro guardado existente na pasta; perante
ficheiro em falta o canal sai sem ícone e a falta regista-se no
relatório de faltas para logos_em_falta.
"""
import gzip
import json
import os
import sys

BASE = "https://raw.githubusercontent.com/riverpso/epg/main/"

# chave: (identificador, pacote, ficheiro)
CANAIS = {
    "pt": ("FilmBox.Festival.pt", "vodafone",
           "FilmBox.Festival.pt.png"),
    "claro": ("FILMBOX.FESTIVAL.br", "claro",
              "FILMBOX.FESTIVAL.br.png"),
    "br": ("FilmBox.Festival.br", "claro",
           "FILMBOX.FESTIVAL.br.png"),
}

FALTAS = []


def canal_xml(chave):
    cid, pacote, ficheiro = CANAIS[chave]
    logos_dir = os.environ.get("EPG_LOGOS_DIR")
    existe = bool(logos_dir) and os.path.exists(
        os.path.join(logos_dir, pacote, ficheiro))
    icone = (f'<icon src="{BASE}logos/{pacote}/{ficheiro}" />'
             if existe else "")
    if not existe:
        FALTAS.append({
            "canal_id": cid, "nome_exibicao": "FilmBox+ Festival",
            "pacote": pacote,
            "pais": cid.rsplit(".", 1)[-1].upper(),
            "ficheiro_esperado": ficheiro,
            "guia": "filmbox-festival",
            "razao": "ficheiro em falta na pasta"})
    return (f'<channel id="{cid}">'
            '<display-name lang="pt">FilmBox+ Festival</display-name>'
            f'{icone}</channel>')


def programas_digi(path):
    progs = []
    with gzip.open(path, "rt", encoding="utf-8", errors="ignore") as f:
        for line in f:
            if '<programme' in line and \
                    'channel="FilmBox.Festival.pt"' in line:
                progs.append(line.strip())
    return progs


def aplicar(alvo, progs_pt, canais):
    """canais: lista de chaves de CANAIS a garantir neste ficheiro."""
    tmp = alvo + ".filmbox.tmp.gz"
    presentes = {}
    with gzip.open(alvo, "rt", encoding="utf-8", errors="ignore") as f:
        for line in f:
            for chave in canais:
                cid = CANAIS[chave][0]
                if f'<channel id="{cid}"' in line:
                    presentes[chave] = True
    inseridos = set()
    skip_cid = None
    with gzip.open(alvo, "rt", encoding="utf-8", errors="ignore") as fin, \
            gzip.open(tmp, "wt", encoding="utf-8") as fout:
        for line in fin:
            if '<programme' in line:
                for chave in canais:
                    cid = CANAIS[chave][0]
                    if f'channel="{cid}"' in line:
                        skip_cid = cid if '</programme>' not in line \
                            else None
                        break
                else:
                    skip_cid = None
                if any(f'channel="{CANAIS[c][0]}"' in line
                       for c in canais):
                    continue
            if skip_cid:
                if '</programme>' in line:
                    skip_cid = None
                continue
            if '<programme' in line:
                for chave in canais:
                    if chave not in presentes and chave not in inseridos:
                        fout.write(canal_xml(chave) + "\n\n\n")
                        inseridos.add(chave)
            if '</tv>' in line:
                for chave in canais:
                    cid = CANAIS[chave][0]
                    for p in progs_pt:
                        fout.write(p.replace(
                            'channel="FilmBox.Festival.pt"',
                            f'channel="{cid}"') + "\n")
            fout.write(line)
    os.replace(tmp, alvo)
    print(f"filmbox: {alvo} canais={canais} "
          f"existiam={sorted(presentes)} programas={len(progs_pt)}")


def registar_faltas():
    caminho = os.environ.get("EPG_FILMBOX_FALTAS")
    if not caminho:
        return
    vistos = {}
    for f in FALTAS:
        vistos.setdefault((f["canal_id"], f["pacote"]), f)
    with open(caminho, "w", encoding="utf-8") as f:
        json.dump({"faltas": [vistos[k] for k in sorted(vistos)]}, f,
                  ensure_ascii=False, indent=1)


def main():
    digi = sys.argv[1]
    vodafone, claro, final = sys.argv[2], sys.argv[3], sys.argv[4]
    progs = programas_digi(digi)
    if not progs:
        print("filmbox: sem programas na DIGI, nada alterado")
        registar_faltas()
        return 0
    if os.path.exists(vodafone):
        aplicar(vodafone, progs, ["pt"])
    if os.path.exists(claro):
        aplicar(claro, progs, ["claro"])
    if os.path.exists(final):
        aplicar(final, progs, ["pt", "br"])
    registar_faltas()
    return 0


if __name__ == "__main__":
    sys.exit(main())
