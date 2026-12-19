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
"""
import gzip
import os
import sys

BASE = "https://raw.githubusercontent.com/riverpso/epg/main/"

CANAIS = {
    "pt": ("FilmBox.Festival.pt",
           '<channel id="FilmBox.Festival.pt">'
           '<display-name lang="pt">FilmBox+ Festival</display-name>'
           f'<icon src="{BASE}logos/vodafone/'
           'FilmBox.Festival.pt.png" /></channel>'),
    "claro": ("FILMBOX.FESTIVAL.br",
              '<channel id="FILMBOX.FESTIVAL.br">'
              '<display-name lang="pt">FilmBox+ Festival</display-name>'
              f'<icon src="{BASE}logos/claro/'
              'FILMBOX.FESTIVAL.br.png" /></channel>'),
    "br": ("FilmBox.Festival.br",
           '<channel id="FilmBox.Festival.br">'
           '<display-name lang="pt">FilmBox+ Festival</display-name>'
           f'<icon src="{BASE}logos/claro/'
           'FILMBOX.FESTIVAL.br.png" /></channel>'),
}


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
                        fout.write(CANAIS[chave][1] + "\n\n\n")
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


def garantir_logotipo_claro():
    """Garante o logótipo a cores no pacote Claro publicado.

    O logótipo guardado na pasta pública fica como está; só
    perante ficheiro em falta é que se cria, a partir do
    logótipo oficial a cores do mesmo canal no pacote
    original público."""
    logos_dir = os.environ.get("EPG_LOGOS_DIR")
    if not logos_dir:
        return
    destino = os.path.join(logos_dir, "claro",
                           "FILMBOX.FESTIVAL.br.png")
    if os.path.exists(destino):
        return
    fonte = os.path.join(logos_dir, "original",
                         "FilmBox.Festival.pt.png")
    if os.path.exists(fonte):
        os.makedirs(os.path.dirname(destino), exist_ok=True)
        with open(fonte, "rb") as fin, open(destino, "wb") as fout:
            fout.write(fin.read())
        print(f"filmbox: logotipo Claro criado em {destino}")


def main():
    garantir_logotipo_claro()
    digi = sys.argv[1]
    vodafone, claro, final = sys.argv[2], sys.argv[3], sys.argv[4]
    progs = programas_digi(digi)
    if not progs:
        print("filmbox: sem programas na DIGI, nada alterado")
        return 0
    if os.path.exists(vodafone):
        aplicar(vodafone, progs, ["pt"])
    if os.path.exists(claro):
        aplicar(claro, progs, ["claro"])
    if os.path.exists(final):
        aplicar(final, progs, ["pt", "br"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
