#!/usr/bin/env python3
"""Regra: portugueses completos.

Categorias, creditos e resumos completos apenas nos canais
portugueses (.pt). Os restantes paises ficam na forma leve:
titulo e resumo cortado a 90 caracteres. Compressao zopfli
quando disponivel. Guarda de tamanho: acima de 41,5 MB o
ficheiro nao e substituido e o passo falha sem publicar.
"""
import gzip
import os
import sys
import xml.etree.ElementTree as ET

LIMITE = 41_500_000
PT_REMOVER = {'icon', 'image', 'rating', 'url', 'star-rating'}


def transforma(src, dst):
    stats = {'pt': 0, 'pt_categorias': 0, 'pt_creditos': 0,
             'outros': 0}
    with gzip.open(src, 'rb') as fin, \
            gzip.open(dst, 'wb', compresslevel=9) as fout:
        fout.write(b'<?xml version="1.0" encoding="UTF-8"?>\n')
        fout.write(b'<tv generator-info-name="EPG">\n')
        for _ev, el in ET.iterparse(fin, events=('end',)):
            if el.tag == 'channel':
                fout.write(ET.tostring(el, encoding='utf-8'))
                fout.write(b'\n')
                el.clear()
            elif el.tag == 'programme':
                cid = el.get('channel') or ''
                if cid.endswith('.pt'):
                    stats['pt'] += 1
                    for filho in list(el):
                        if filho.tag in PT_REMOVER:
                            el.remove(filho)
                            continue
                        if filho.tag == 'episode-num' and \
                                filho.get('system') != 'xmltv_ns':
                            el.remove(filho)
                            continue
                        if filho.tag == 'category':
                            stats['pt_categorias'] += 1
                        elif filho.tag == 'credits':
                            stats['pt_creditos'] += 1
                else:
                    stats['outros'] += 1
                    for filho in list(el):
                        if filho.tag not in ('title', 'desc'):
                            el.remove(filho)
                            continue
                        if 'lang' in filho.attrib:
                            del filho.attrib['lang']
                        if filho.tag == 'desc' and filho.text and \
                                len(filho.text) > 90:
                            corte = filho.text[:90].rsplit(' ', 1)[0]
                            filho.text = corte + '…'
                fout.write(ET.tostring(el, encoding='utf-8'))
                fout.write(b'\n')
                el.clear()
        fout.write(b'</tv>\n')
    return stats


def recomprime(src, dst):
    try:
        from zopfli.gzip import compress
    except ImportError:
        return False
    with gzip.open(src, 'rb') as f, open(dst, 'wb') as out:
        while True:
            bloco = f.read(20_000_000)
            if not bloco:
                break
            out.write(compress(bloco, numiterations=1))
    return True


def main():
    src = sys.argv[1]
    tmp = src + '.pt-tmp'
    stats = transforma(src, tmp)
    ztmp = src + '.pt-zopfli'
    if recomprime(tmp, ztmp):
        os.replace(ztmp, tmp)
    tamanho = os.path.getsize(tmp)
    print(f"portugueses completos: {stats}; tamanho {tamanho}")
    if tamanho > LIMITE:
        os.remove(tmp)
        print('::error::EPG acima da guarda de 41,5 MB: '
              'sem publicar', flush=True)
        return 1
    os.replace(tmp, src)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
