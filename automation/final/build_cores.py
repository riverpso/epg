#!/usr/bin/env python3
"""Versão a cores do EPG único.

Mesma programação, canais e regras de nomes do EPG branco publicado;
só muda o pacote de logótipos para logos/cores com logótipos oficiais
a cores:
- portugueses: NOS a cores oficiais, depois DIGI, depois original;
- brasileiros: Vivo, Claro, Oi, Sky, depois original;
- Pluto TV: oficiais a cores sem marca Pluto TV (remoção por OCR);
- restantes: fonte oficial a cores do manifesto, normalizada;
- sem fonte a cores: ficheiro branco verificado, registado.

Ferramenta externa ao caminho diário (desenho final de 19 de
Dezembro de 2026): a construção diária não executa este módulo
como programa nem cria logótipos a cores. A execução directa
exige EPG_FERRAMENTA_LOGOS=1 e serve apenas trabalho de
logótipos fora da construção diária. A importação por
entradas_operadoras.py usa apenas constantes e a classe Fontes,
cuja leitura de imagens tem a mesma guarda.
"""
import argparse, gzip, hashlib, io, json, os, re, shutil, sys, unicodedata
import urllib.request
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
RAW_CORES = "https://raw.githubusercontent.com/riverpso/epg/main/logos/cores/"
RAW_VODAFONE = "https://raw.githubusercontent.com/riverpso/epg/main/logos/vodafone/"
OP_DIR = os.environ.get("EPG_OP_WORK", "/home/hatch/workspace/proactivity/epg-operadoras")
FINAL_DIR = os.environ.get("EPG_FINAL_WORK", "/home/hatch/workspace/proactivity/epg-final")
# os logótipos lêem-se das pastas públicas logos; a automação
# não guarda cópias de logótipos
GUIDES = os.environ.get("EPG_GUIDES_DIR", "/home/hatch/workspace/epg/iptv-org-epg/guides")
PLUTO_COUNTRIES = [("au","au"),("br","br"),("ca","ca"),("de","de"),("dk","dk"),("es","es"),
                   ("fi","fi"),("fr","fr"),("it","it"),("latam","mx"),("no","no"),("se","se"),("uk","uk")]

def norm(s):
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9]", "", s.lower())

def norm_nome(s):
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    s = re.sub(r"\b(hd|sd|uhd|4k|fhd)\b", " ", s.lower())
    return re.sub(r"[^a-z0-9]", "", s)

def fname_for(cid, used):
    n = unicodedata.normalize("NFKD", cid).encode("ascii", "ignore").decode()
    n = re.sub(r"[^A-Za-z0-9._-]", "-", n)
    name = n + ".png"
    if name in used and used[name] != cid:
        name = n + "-" + hashlib.sha1(cid.encode()).hexdigest()[:8] + ".png"
    used[name] = cid
    return name

def ler_canais(path):
    canais = {}
    order = []
    with gzip.open(path, "rb") as f:
        for _ev, el in ET.iterparse(f, events=("end",)):
            if el.tag == "channel":
                ic = el.find("icon")
                canais[el.get("id")] = {
                    "nome": el.findtext("display-name") or el.get("id"),
                    "url": ic.get("src") if ic is not None else None,
                }
                order.append(el.get("id"))
                el.clear()
            elif el.tag == "programme":
                break
    return canais, order

# ---------- normalização a cores ----------
def remover_fundo_uniforme(img):
    """Se a imagem não tem alfa útil e o fundo é uniforme, torna o
    fundo ligado às bordas transparente."""
    arr = np.asarray(img).astype(np.int32)
    a = arr[..., 3]
    if a.min() < 200:
        return img
    h, w = a.shape
    bordas = np.concatenate([arr[0, :, :3], arr[-1, :, :3],
                             arr[:, 0, :3], arr[:, -1, :3]])
    cor = np.median(bordas, axis=0)
    dist = np.abs(arr[..., :3] - cor).max(axis=2)
    perto = dist <= 28
    rot, _n = ndimage.label(perto)
    ids_borda = set(np.unique(np.concatenate(
        [rot[0, :], rot[-1, :], rot[:, 0], rot[:, -1]]))) - {0}
    if not ids_borda:
        return img
    fundo = np.isin(rot, list(ids_borda))
    if fundo.mean() < 0.08:
        return img
    out = arr.copy()
    out[fundo, 3] = 0
    # suaviza a aresta: píxeis vizinhos do fundo com cor próxima
    viz = ndimage.binary_dilation(fundo) & ~fundo & (dist <= 60)
    out[viz, 3] = 128
    return Image.fromarray(out.astype(np.uint8), "RGBA")

def normalizar(img):
    img = img.convert("RGBA")
    img = remover_fundo_uniforme(img)
    a = np.asarray(img)[..., 3]
    ys, xs = (a > 20).nonzero()
    if len(ys) == 0:
        raise ValueError("imagem vazia")
    recorte = img.crop((xs.min(), ys.min(), xs.max() + 1, ys.max() + 1))
    escala = min(488 / recorte.width, 488 / recorte.height)
    nw = max(1, round(recorte.width * escala))
    nh = max(1, round(recorte.height * escala))
    red = recorte.resize((nw, nh), Image.LANCZOS)
    tela = Image.new("RGBA", (512, 512), (0, 0, 0, 0))
    tela.paste(red, ((512 - nw) // 2, (512 - nh) // 2), red)
    return tela

def margem_ok(img):
    a = np.asarray(img.convert("RGBA"))[..., 3]
    ys, xs = (a > 20).nonzero()
    if len(ys) == 0:
        return False
    return min(xs.min(), img.width - 1 - xs.max(),
               ys.min(), img.height - 1 - ys.max()) >= 12

class Fontes:
    def __init__(self, cache_dir):
        self.cache = cache_dir
        os.makedirs(cache_dir, exist_ok=True)

    def img(self, url):
        # Ferramenta externa ao caminho diário: a construção diária
        # não descarrega logótipos.
        if os.environ.get("EPG_FERRAMENTA_LOGOS") != "1":
            raise RuntimeError(
                "descarregamento de logótipos fora do caminho "
                "diário: definir EPG_FERRAMENTA_LOGOS=1 apenas em "
                "trabalho externo à construção diária")
        chave = hashlib.sha1(url.encode()).hexdigest()
        caminho = os.path.join(self.cache, chave + ".img")
        if os.path.exists(caminho):
            try:
                return Image.open(caminho).convert("RGBA")
            except Exception:
                os.remove(caminho)
        alvo = url
        if alvo.lower().endswith(".svg"):
            alvo = alvo + "?width=1024"
        req = urllib.request.Request(alvo, headers={"User-Agent": "Mozilla/5.0"})
        data = urllib.request.urlopen(req, timeout=12).read()
        with open(caminho, "wb") as f:
            f.write(data)
        return Image.open(io.BytesIO(data)).convert("RGBA")

# ---------- Pluto: remoção da marca por OCR ----------
_ocr_engine = None
def ocr_palavras(img):
    global _ocr_engine
    if _ocr_engine is None:
        from rapidocr_onnxruntime import RapidOCR
        _ocr_engine = RapidOCR()
    palavras = []
    arr = np.asarray(img.convert("RGBA"))
    # canvas 1: alfa a preto sobre branco
    c1 = np.full((512, 512, 3), 255, np.uint8)
    c1[arr[..., 3] > 120] = 0
    # canvas 2: cores sobre branco
    alfa = arr[..., 3:4].astype(np.float32) / 255.0
    c2 = (arr[..., :3] * alfa + 255 * (1 - alfa)).astype(np.uint8)
    for canvas in (c1, c2):
        tmp = "/tmp/ocr-cores.png"
        Image.fromarray(canvas).save(tmp)
        out, _ = _ocr_engine(tmp)
        if out:
            for box, txt, conf in out:
                xs = [p[0] for p in box]; ys = [p[1] for p in box]
                palavras.append({"txt": txt, "x0": int(min(xs)), "x1": int(max(xs)),
                                 "y0": int(min(ys)), "y1": int(max(ys))})
    return palavras

def eh_pluto(txt):
    t = txt.lower().replace(" ", "")
    return "plut" in t or t in ("pluto", "plute", "plutoe")

def remover_marca_pluto(img):
    """Remove componentes com a marca Pluto TV; devolve (img, removeu)."""
    import cv2
    palavras = ocr_palavras(img)
    plutos = [w for w in palavras if eh_pluto(w["txt"])]
    if not plutos:
        return img, False
    regs = [(max(0, w["x0"] - 16), min(512, w["x1"] + 16),
             max(0, w["y0"] - 14), min(512, w["y1"] + 14)) for w in plutos]
    for w in palavras:
        t = w["txt"].lower().strip()
        if t in ("by", "on", "de", "x", "tv", "pa", "på", "op", "su", "en") or len(t) <= 2:
            for (x0, x1, y0, y1) in regs:
                if abs(w["x1"] - x0) < 70 or abs(w["x0"] - x1) < 70 or \
                   abs(w["y1"] - y0) < 50 or abs(w["y0"] - y1) < 50:
                    regs.append((max(0, w["x0"] - 12), min(512, w["x1"] + 12),
                                 max(0, w["y0"] - 12), min(512, w["y1"] + 12)))
                    break
    arr = np.asarray(img).copy()
    opaco = (arr[..., 3] > 200).astype(np.uint8)
    n, lab = cv2.connectedComponents(opaco, connectivity=8)
    remover = np.zeros((512, 512), bool)
    for (x0, x1, y0, y1) in regs:
        remover[y0:y1, x0:x1] = True
    rem = np.zeros((512, 512), bool)
    for i in range(1, n):
        ys, xs = np.where(lab == i)
        if len(ys) == 0:
            continue
        comp = lab == i
        inter = (comp & remover).sum()
        if inter == 0:
            continue
        frac = inter / comp.sum()
        cy, cx = ys.mean(), xs.mean()
        dentro = any(x0 <= cx <= x1 and y0 <= cy <= y1 for (x0, x1, y0, y1) in regs)
        if dentro or frac > 0.30:
            rem |= comp
    # pílulas: componente grande cuja caixa contém o centro de uma região
    for i in range(1, n):
        ys, xs = np.where(lab == i)
        if len(ys) < 800:
            continue
        for (x0, x1, y0, y1) in regs:
            cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
            if xs.min() <= cx <= xs.max() and ys.min() <= cy <= ys.max():
                banda = np.zeros((512, 512), bool)
                banda[max(0, y0 - 30):min(512, y1 + 30), :] = True
                if ((lab == i) & banda).sum() / len(ys) > 0.55:
                    rem |= lab == i
    arr[rem, 3] = 0
    # limpa resíduos dentro das regiões expandidas
    arr[remover & (arr[..., 3] > 0) & rem, 3] = 0
    return Image.fromarray(arr, "RGBA"), True

def pluto_sem_marca_cor(img):
    """Normaliza, remove a marca e verifica por OCR. Devolve (img, ok)."""
    img = normalizar(img)
    for _ in range(3):
        img, removeu = remover_marca_pluto(img)
        if not removeu:
            break
        img = normalizar(img)
    resto = [w for w in ocr_palavras(img) if eh_pluto(w["txt"])]
    return img, len(resto) == 0

# ---------- mapas das operadoras ----------
# Nome do ficheiro publicado por slug interno, nas operadoras
# lidas por mapa_operadora. O slug fica como identificador
# interno (pastas logos/<slug> e relatórios). O ficheiro lido
# aqui é o intermédio interno epg-<slug>-completo.xml.gz, com o
# nome mantido e partilhado com enriquecer_operadoras.py; o nome
# publicado correspondente é SAIDA[<slug>].
SAIDA = {
    "vodafone": "epg-vodafone.pt.xml.gz",
    "nos": "epg-nos.pt.xml.gz",
    "digi": "epg-digi.pt.xml.gz",
    "vivo": "epg-vivo.br.xml.gz",
    "claro": "epg-claro.br.xml.gz",
    "oi": "epg-oi.br.xml.gz",
    "sky": "epg-sky.br.xml.gz",
}


def caminho_completo(op):
    """Intermédio interno completo da operadora (nome mantido);
    o ficheiro publicado da mesma operadora é SAIDA[op]."""
    return os.path.join(OP_DIR, f"epg-{op}-completo.xml.gz")


def mapa_operadora(op):
    """(exact: id -> caminho, norm: norm(id/nome) -> caminho)."""
    epg = caminho_completo(op)
    pack = os.path.join(os.environ.get("EPG_LOGOS_DIR", os.path.join(OP_DIR, "logos")), op)
    exact = {}
    mapa = {}
    if not os.path.exists(epg):
        return exact, mapa
    canais, _ = ler_canais(epg)
    for cid, info in canais.items():
        url = info["url"] or ""
        ficheiro = url.rsplit("/", 1)[-1] if url else cid + ".png"
        caminho = os.path.join(pack, ficheiro)
        if not os.path.exists(caminho):
            caminho = os.path.join(pack, cid + ".png")
        if not os.path.exists(caminho):
            continue
        exact[cid] = caminho
        for chave in (norm(cid), norm_nome(cid), norm(info["nome"]),
                      norm_nome(info["nome"])):
            if chave:
                mapa.setdefault(chave, caminho)
    return exact, mapa

def mapa_original():
    pack = os.path.join(os.environ.get("EPG_LOGOS_DIR", os.path.join(OP_DIR, "logos")), "original")
    mapa = {}
    for f in os.listdir(pack):
        if f.endswith(".png"):
            cid = f[:-4]
            mapa.setdefault(norm(cid), os.path.join(pack, f))
            mapa.setdefault(norm_nome(cid), os.path.join(pack, f))
    return mapa

def procurar(mapa, cid, nome):
    for chave in (norm(cid), norm_nome(cid), norm(nome), norm_nome(nome),
                  norm(re.sub(r"\.(HD|SD|UHD|4K)\.", ".", cid)),
                  norm(re.sub(r"\.[a-z]{2}$", "", cid))):
        if chave and chave in mapa:
            return mapa[chave]
    return None

def conjunto_pluto(canais, order):
    def display(cid):
        return canais[cid]["nome"]
    def norm2(s):
        s = re.sub(r"[^a-z0-9 ]", " ", (s or "").lower())
        s = re.sub(r"\b(hd|sd|uhd|4k|fhd)\b", " ", s)
        return re.sub(r"\s+", " ", s).strip()
    pluto_ids = {}
    merged = []
    for cc, sfx in PLUTO_COUNTRIES:
        path = os.path.join(GUIDES, f"guide-pluto-{cc}.xml")
        if not os.path.exists(path):
            continue
        src_ch = {}
        with open(path, encoding="utf-8", errors="ignore") as f:
            for line in f:
                m = re.search(r'<channel id="([^"]+)">', line)
                if m:
                    dm = re.search(r'<display-name[^>]*>([^<]*)</display-name>', line)
                    src_ch[m.group(1)] = dm.group(1).strip() if dm else ""
                if "<programme" in line:
                    break
        existing = {}
        for cid in order:
            if cid.endswith("." + sfx):
                existing[norm2(display(cid))] = cid
        for cid, disp in src_ch.items():
            core = cid.split("@")[0]
            if not core.endswith("." + sfx):
                core = re.sub(r"\.[a-z]{2}$", "", core) + "." + sfx
            key = norm2(disp)
            if key and key in existing and existing[key] != core:
                merged.append(existing[key])
            elif core in canais:
                pluto_ids[core] = cc
    for cid in order:
        if "pluto" in cid.lower() and cid not in pluto_ids:
            sfx = cid.rsplit(".", 1)[-1]
            pluto_ids[cid] = "us" if sfx == "us" else sfx
    us_guide = os.path.join(GUIDES, "guide-us-pluto-tv.xml")
    if os.path.exists(us_guide):
        with open(us_guide, encoding="utf-8", errors="ignore") as f:
            for line in f:
                m = re.search(r'<channel id="([^"]+)">', line)
                if m:
                    core = m.group(1).split("@")[0]
                    if core in canais and core not in pluto_ids:
                        pluto_ids[core] = "us"
                if "<programme" in line:
                    break
    return pluto_ids

def _exigir_ferramenta():
    if os.environ.get("EPG_FERRAMENTA_LOGOS") != "1":
        raise RuntimeError(
            "build_cores fora do caminho diário: definir "
            "EPG_FERRAMENTA_LOGOS=1 apenas em trabalho externo "
            "à construção diária")


def main():
    _exigir_ferramenta()
    ap = argparse.ArgumentParser()
    ap.add_argument("--epg", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--pack", required=True)
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--relatorio", required=True)
    ap.add_argument("--branco-pack", default=os.path.join(FINAL_DIR, "logos", "vodafone"))
    ap.add_argument("--fontes-cache", default=os.path.join(FINAL_DIR, "fontes-cache"))
    args = ap.parse_args()

    os.makedirs(args.pack, exist_ok=True)
    canais, order = ler_canais(args.epg)
    manifest = json.load(open(args.manifest, encoding="utf-8"))
    fontes = Fontes(args.fontes_cache)
    pluto_ids = conjunto_pluto(canais, order)
    print("canais Pluto:", len(pluto_ids), flush=True)

    exacts = {}
    mapas = {}
    for op in ("nos", "digi", "vodafone", "vivo", "claro", "oi", "sky"):
        exacts[op], mapas[op] = mapa_operadora(op)
    mapa_orig = mapa_original()
    print({k: len(v) for k, v in mapas.items()}, "original:", len(mapa_orig), flush=True)

    def atribuir_operadora(cid, nome, ops):
        """Variante de uma só operadora -> (op, caminho). Entrada
        principal (várias operadoras ou nenhuma) -> (None, None).
        Sem trocas: correspondência exacta manda; correspondência
        normalizada só conta quando é de uma única operadora."""
        exactas = [op for op in ops if cid in exacts[op]]
        if len(exactas) == 1:
            return exactas[0], exacts[exactas[0]][cid]
        if len(exactas) > 1:
            return None, None
        norm_ops = []
        for op in ops:
            caminho = procurar(mapas[op], cid, nome)
            if caminho:
                norm_ops.append((op, caminho))
        if len(norm_ops) == 1:
            return norm_ops[0]
        return None, None

    def oficial_cor(cid, nome):
        caminho = procurar(mapa_orig, cid, nome)
        if caminho:
            return normalizar(Image.open(caminho)), "cores-original", \
                os.path.relpath(caminho, OP_DIR)
        url = fonte_url(cid)
        if url:
            return normalizar(fontes.img(url)), "cores-fonte", url
        raise ValueError("sem fonte oficial a cores")

    # logótipo a cores lido da pasta pública da NOS para os
    # canais Food Network criados em falta
    food_nos = os.path.join(os.environ.get("EPG_LOGOS_DIR", os.path.join(OP_DIR, "logos")), "nos", "FoodNetworkEMEA.pt.png")
    food_canais = {"Food.Network.HD.pt", "Food.Network.uk", "Food.Network.br",
                   "Food.Network.us", "Food.Network.it", "Food.Network.ca2"}
    food_plus1 = {"Food.Netwrk+1.uk", "Food.Network.Plus1.uk"}

    def fonte_url(cid):
        v = manifest.get(cid, {})
        url = v.get("fonte") or ""
        if url.startswith("http"):
            return url
        canon = v.get("canonico")
        if canon:
            u2 = manifest.get(canon, {}).get("fonte") or ""
            if u2.startswith("http"):
                return u2
        return None

    def ficheiro_branco(cid):
        url_base = canais.get(cid, {}).get("url") or ""
        f = url_base.rsplit("/", 1)[-1] if url_base else ""
        if f and os.path.exists(os.path.join(args.branco_pack, f)):
            return os.path.join(args.branco_pack, f)
        v = manifest.get(cid, {})
        f = v.get("ficheiro")
        if f and os.path.exists(os.path.join(args.branco_pack, f)):
            return os.path.join(args.branco_pack, f)
        return None

    # ficheiros por canal e pré-recolha paralela das fontes a
    # cores apenas para os logótipos em falta: os guardados nas
    # pastas públicas ficam como estão
    ficheiros = {}
    _used_pre = {}
    for cid in order:
        ficheiros[cid] = fname_for(cid, _used_pre)
    urls = set()
    for cid in order:
        if cid in pluto_ids:
            continue
        if os.path.exists(os.path.join(args.pack, ficheiros[cid])):
            continue
        u = fonte_url(cid)
        if u:
            urls.add(u)
    print("fontes a pré-recolher:", len(urls), flush=True)
    from concurrent.futures import ThreadPoolExecutor
    def _baixar(u):
        try:
            fontes.img(u)
        except Exception:
            pass
    with ThreadPoolExecutor(max_workers=16) as ex:
        list(ex.map(_baixar, urls))
    print("pré-recolha concluída", flush=True)

    novo = {}
    falhas = []
    for cid in order:
        nome = canais[cid]["nome"]
        ficheiro = ficheiros[cid]
        destino = os.path.join(args.pack, ficheiro)
        entrada = {"ficheiro": ficheiro, "origem": "", "fonte": "", "nota": "",
                   "url": RAW_CORES + ficheiro}
        try:
            img = None
            if cid not in pluto_ids and os.path.exists(destino):
                entrada.update(origem="guardado",
                               nota="logótipo guardado na pasta "
                                    "pública, mantido como está")
                novo[cid] = entrada
                continue
            if cid in pluto_ids:
                # Correcção: Pluto TV mantém os
                # logótipos brancos corrigidos sem marca, intactos.
                branco = ficheiro_branco(cid)
                if not branco:
                    raise ValueError("sem logótipo branco Pluto")
                entrada.update(origem="branco-pluto",
                               ficheiro=os.path.basename(branco),
                               url=RAW_VODAFONE + os.path.basename(branco),
                               nota="Pluto TV mantém o logótipo branco "
                                    "corrigido sem marca, intacto")
                novo[cid] = entrada
                continue
            if cid in food_canais and os.path.exists(food_nos):
                img = normalizar(Image.open(food_nos))
                entrada.update(origem="cores-nos", fonte="logos/nos/FoodNetworkEMEA.pt.png",
                               nota="disco vermelho oficial com letras brancas")
            elif cid in food_plus1 and os.path.exists(food_nos):
                base = normalizar(Image.open(food_nos))
                reduzido = base.resize((380, 380), Image.LANCZOS)
                tela = Image.new("RGBA", (512, 512), (0, 0, 0, 0))
                tela.paste(reduzido, (6, 66), reduzido)
                d = ImageDraw.Draw(tela)
                fonte_t = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 56)
                d.text((392, 222), "+1", fill=(220, 30, 30, 255), font=fonte_t)
                img = tela
                entrada.update(origem="cores-nos", fonte="logos/nos/FoodNetworkEMEA.pt.png",
                               nota="disco vermelho oficial com +1 ao lado")
            elif cid in pluto_ids:
                url = fonte_url(cid)
                if url:
                    bruto = fontes.img(url)
                    img, ok = pluto_sem_marca_cor(bruto)
                    if not ok:
                        raise ValueError("marca Pluto persiste após remoção")
                    entrada.update(origem="pluto-cores-sem-marca", fonte=url,
                                   nota="oficial a cores com marca Pluto TV removida por OCR")
                else:
                    raise ValueError("sem fonte a cores Pluto")
            elif cid.endswith(".pt"):
                op, caminho = atribuir_operadora(
                    cid, nome, ("nos", "digi", "vodafone"))
                if op == "vodafone":
                    # Correcção: entradas Vodafone
                    # mantêm os logótipos brancos actuais, intactos.
                    branco = ficheiro_branco(cid)
                    if not branco:
                        raise ValueError("sem logótipo branco Vodafone")
                    entrada.update(origem="branco-vodafone",
                                   ficheiro=os.path.basename(branco),
                                   url=RAW_VODAFONE + os.path.basename(branco),
                                   nota="variante Vodafone mantém o "
                                        "logótipo branco actual, intacto")
                    novo[cid] = entrada
                    continue
                elif op:
                    img = normalizar(Image.open(caminho))
                    entrada.update(origem=f"cores-{op}",
                                   fonte=os.path.relpath(caminho, OP_DIR),
                                   nota=f"variante {op} com logótipo "
                                        f"a cores da {op}")
                else:
                    img, origem, fonte = oficial_cor(cid, nome)
                    entrada.update(origem=origem, fonte=fonte,
                                   nota="entrada principal com logótipo "
                                        "oficial a cores do canal")
            elif cid.endswith(".br"):
                op, caminho = atribuir_operadora(
                    cid, nome, ("vivo", "claro", "oi", "sky"))
                if op:
                    img = normalizar(Image.open(caminho))
                    entrada.update(origem=f"cores-{op}",
                                   fonte=os.path.relpath(caminho, OP_DIR),
                                   nota=f"variante {op} com logótipo "
                                        f"a cores da {op}")
                else:
                    img, origem, fonte = oficial_cor(cid, nome)
                    entrada.update(origem=origem, fonte=fonte,
                                   nota="entrada principal com logótipo "
                                        "oficial a cores do canal")
            else:
                url = fonte_url(cid)
                if not url:
                    caminho = procurar(mapa_orig, cid, nome)
                    if caminho:
                        img = normalizar(Image.open(caminho))
                        entrada.update(origem="cores-original",
                                       fonte=os.path.relpath(caminho, OP_DIR))
                    else:
                        raise ValueError("sem fonte a cores")
                else:
                    img = normalizar(fontes.img(url))
                    entrada.update(origem="cores-fonte", fonte=url)
            if img is None or not margem_ok(img):
                raise ValueError("normalização sem margem")
            img.save(destino)
        except Exception as e: # noqa: BLE001
            falhas.append([cid, f"{type(e).__name__}: {e}"[:200]])
            branco = ficheiro_branco(cid)
            if branco:
                shutil.copyfile(branco, destino)
                entrada.update(origem="branco-sem-fonte-cor",
                               nota="sem fonte oficial a cores verificável; "
                                    "logótipo branco verificado mantido")
            else:
                raise
        novo[cid] = entrada

    # deduplicação por hash dentro da mesma origem, com partilhas
    # por endereço; variantes de operadoras diferentes nunca partilham
    hashes = defaultdict(list)
    for cid, v in novo.items():
        if v["origem"].startswith("branco-"):
            continue
        p = os.path.join(args.pack, v["ficheiro"])
        chave = (hashlib.sha256(open(p, "rb").read()).hexdigest(),
                 v["origem"])
        hashes[chave].append(cid)
    partilhas = 0
    for grupo in hashes.values():
        if len(grupo) < 2:
            continue
        if all(novo[c]["origem"] == "guardado" for c in grupo):
            continue
        grupo_ord = sorted(grupo, key=lambda c: (
            0 if novo[c]["origem"] == "guardado" else 1,
            len(novo[c]["ficheiro"]), novo[c]["ficheiro"]))
        canonico = grupo_ord[0]
        for cid in grupo_ord[1:]:
            partilhas += 1
            novo[cid].setdefault("origem_pre_partilha", novo[cid]["origem"])
            novo[cid]["origem"] = "partilha"
            novo[cid]["canonico"] = canonico
            novo[cid]["ficheiro"] = novo[canonico]["ficheiro"]
            novo[cid]["url"] = novo[canonico]["url"]
    # ficheiros guardados sem canal actual ficam na pasta
    # pública como estão; nada é apagado por falta de referência

    # reescrita dos ícones em fluxo, programação intacta
    with gzip.open(args.epg, "rb") as fin, gzip.open(args.out, "wb") as fout:
        fout.write(b'<?xml version="1.0" encoding="UTF-8"?>\n')
        ctx = ET.iterparse(fin, events=("start", "end"))
        aberto = False
        for ev, el in ctx:
            if ev == "start" and el.tag == "tv" and not aberto:
                attrs = "".join(f' {k}="{ET._escape_attrib(v)}"' for k, v in el.attrib.items())
                fout.write(f"<tv{attrs}>\n".encode("utf-8"))
                aberto = True
            elif ev == "end" and el.tag == "channel":
                cid = el.get("id")
                for ic in el.findall("icon"):
                    el.remove(ic)
                ic = ET.SubElement(el, "icon")
                ic.set("src", novo[cid]["url"])
                fout.write(ET.tostring(el, encoding="utf-8") + b"\n")
                el.clear()
            elif ev == "end" and el.tag == "programme":
                fout.write(ET.tostring(el, encoding="utf-8") + b"\n")
                el.clear()
        fout.write(b"</tv>\n")

    rel = {
        "canais": len(novo),
        "origens": dict(Counter(v["origem"] for v in novo.values())),
        "entradas_por_operadora": {
            op: sum(1 for v in novo.values()
                    if v.get("origem_pre_partilha", v["origem"])
                    == f"cores-{op}")
            for op in ("nos", "digi", "vivo", "claro", "oi", "sky")},
        "ficheiros_saida_operadoras": dict(SAIDA),
        "branco_vodafone_intacto": sum(
            1 for v in novo.values() if v["origem"] == "branco-vodafone"),
        "branco_pluto_intacto": sum(
            1 for v in novo.values() if v["origem"] == "branco-pluto"),
        "pluto_canais": len(pluto_ids),
        "partilhas": partilhas,
        "ficheiros_pack": len([f for f in os.listdir(args.pack) if f.endswith(".png")]),
        "falhas": falhas,
    }
    with open(args.relatorio, "w", encoding="utf-8") as f:
        json.dump({"relatorio": rel, "canais": novo}, f, ensure_ascii=False, indent=1)
    print(json.dumps(rel, ensure_ascii=False)[:800], flush=True)

if __name__ == "__main__":
    main()
