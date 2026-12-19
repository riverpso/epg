#!/usr/bin/env python3
"""Actualização diária completa do EPG sem o Muse.

Corre no GitHub Actions (ou localmente para teste) e faz:
1. recolhas frescas do iptv-org com reposição da guia anterior em
   falha de fonte;
2. construção do EPG único final com restauração dos programas bons
   anteriores nos canais de fontes falhadas e junção M3UPT;
3. construção dos dezanove ficheiros de operadora (sete de
   Portugal e do Brasil e doze a cores dos outros países);
4. pacotes de logótipos com a técnica corrigida;
5. verificação de cada ficheiro candidato e publicação apenas dos
   aprovados: ficheiro que falhe a verificação mantém o anterior
   publicado e regista a falha em automation/last-run.json.

Variáveis de ambiente:
  EPG_REPO_DIR raiz do repositório riverpso/epg (checkout)
  EPG_WORK pasta de trabalho temporária
  EPG_WINDOW_START primeiro dia da janela (AAAA-MM-DD); por omissão,
                    hoje em Europe/Lisbon
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

AUT = os.path.dirname(os.path.abspath(__file__))
REPO = os.environ.get("EPG_REPO_DIR", os.path.join(AUT, ".."))
WORK = os.environ.get("EPG_WORK", "/tmp/epg-work")
IPTV = os.path.join(WORK, "iptv-org-epg")
GUIDES = os.path.join(IPTV, "guides")
REC = os.path.join(WORK, "reconstrucao")
BUILD = os.path.join(WORK, "build")
OPW = os.path.join(WORK, "operadoras")
LOGOS = os.path.join(WORK, "logos")
LOGOS_BACKUP = os.path.join(WORK, "logos-backup")
M3UPT = os.path.join(WORK, "m3upt")
ALTW = os.path.join(WORK, "alt")
LOGS = os.path.join(WORK, "logs")
OVERLAY = os.path.join(AUT, "iptv-org-overlay")
RAW_BASE = "https://raw.githubusercontent.com/riverpso/epg/main/logos"

OPERADORAS_PT_BR = ["vodafone", "nos", "digi", "vivo", "claro",
                    "oi", "sky"]
# Operadoras a cores dos outros países: Sky UK, Virgin Media,
# Movistar Plus+,
# Orange TV ES, Canal+, Orange FR, Sky Italia, TIMvision, Bell,
# Rogers, DirecTV e Xfinity. Cada uma tem grelha própria datada,
# logótipos a cores em logos/<operadora> e ficheiro completo
# epg-<operadora>.xml.gz.
OPERADORAS_PAISES = ["sky-uk", "virgin-media", "movistar",
                     "orange-es", "canal-plus", "orange-fr",
                     "sky-it", "timvision", "bell", "rogers",
                     "directv", "xfinity"]
OPERADORAS = OPERADORAS_PT_BR + OPERADORAS_PAISES
# 22 ficheiros: EPG único, 19 de operadora, Pluto TV separado e
# Pluto TV a cores
FICHEIROS = ["epg.xml.gz"] + [f"epg-{op}.xml.gz" for op in OPERADORAS] + ["epg-pluto.xml.gz", "epg-plutotv-cores.xml.gz"]

falhas_globais = []


def log(msg):
    print(f"[{datetime.now(timezone.utc).strftime('%H:%M:%S')}] {msg}",
          flush=True)


def correr(nome, cmd, env=None, cwd=None, obrigatorio=False):
    caminho_log = os.path.join(LOGS, nome + ".log")
    log(f"a correr {nome}: {' '.join(cmd[:6])}...")
    with open(caminho_log, "w", encoding="utf-8") as lf:
        r = subprocess.run(cmd, env=env, cwd=cwd, stdout=lf,
                           stderr=subprocess.STDOUT)
    if r.returncode != 0:
        cauda = ""
        try:
            with open(caminho_log, encoding="utf-8", errors="ignore") as f:
                cauda = " ".join(f.read().splitlines()[-5:])[:500]
        except Exception:
            pass
        falhas_globais.append({"etapa": nome, "rc": r.returncode,
                               "mensagem": cauda})
        log(f"FALHA {nome} rc={r.returncode}: {cauda[:200]}")
        print(f"::error::Etapa {nome} falhou (rc={r.returncode}): "
              f"{cauda[:300]}", flush=True)
        if obrigatorio:
            raise SystemExit(f"etapa obrigatória falhou: {nome}")
        return False
    log(f"ok {nome}")
    return True


def verificar(caminho, prev=None, max_drop=0.20, logos=False,
              prev_stats=None):
    cmd = [sys.executable, os.path.join(AUT, "verify_epg.py"), caminho,
           "--max-drop", str(max_drop),
           "--janela-inicio", os.environ.get("EPG_WINDOW_START", "")]
    if prev_stats and prev_stats.get("canais"):
        cmd += ["--prev-canais", str(prev_stats["canais"]),
                "--prev-programas", str(prev_stats.get("programas", 0))]
    elif prev:
        cmd += ["--prev", prev]
    if logos:
        cmd += ["--logos-dir", LOGOS, "--raw-prefix", RAW_BASE]
    r = subprocess.run(cmd, capture_output=True, text=True)
    try:
        dados = json.loads(r.stdout)
    except Exception:
        dados = {"ok": False, "falhas": [f"verificação sem saída: "
                                         f"{r.stderr[-600:]}"]}
    return dados


def hashes_pack(pasta):
    saida = {}
    if not os.path.isdir(pasta):
        return saida
    for f in sorted(os.listdir(pasta)):
        if f.endswith(".png"):
            saida[f] = hashlib.sha256(
                open(os.path.join(pasta, f), "rb").read()).hexdigest()
    return saida


def duplicados_pack(pasta, ficheiros_referenciados):
    """Hashes repetidos entre ficheiros distintos referenciados."""
    por_hash = {}
    for f in ficheiros_referenciados:
        p = os.path.join(pasta, f)
        if not os.path.exists(p):
            continue
        h = hashlib.sha256(open(p, "rb").read()).hexdigest()
        por_hash.setdefault(h, []).append(f)
    return {h: fs for h, fs in por_hash.items() if len(fs) > 1}


def icones_referenciados(caminho_epg, pacote):
    import gzip
    import re
    refs = set()
    padrao = re.compile(r"logos/" + pacote + r"/([^\"/]+\.png)")
    try:
        with gzip.open(caminho_epg, "rt", encoding="utf-8",
                       errors="ignore") as f:
            for linha in f:
                for m in padrao.finditer(linha):
                    refs.add(m.group(1))
    except Exception as e: # noqa: BLE001
        falhas_globais.append(
            {"etapa": "icones-referenciados", "rc": 1,
             "mensagem": f"{caminho_epg}: {type(e).__name__}: {e}"[:300]})
    return refs


def main():
    inicio = datetime.now(timezone.utc)
    janela = os.environ.get("EPG_WINDOW_START") or \
        inicio.astimezone(ZoneInfo("Europe/Lisbon")).date().isoformat()
    os.environ["EPG_WINDOW_START"] = janela
    log(f"janela: {janela} (8 dias)")

    for d in (WORK, BUILD, OPW, M3UPT, ALTW, LOGS, REC, GUIDES,
              os.path.join(REC, "logs"),
              os.path.join(REC, "guias-anteriores"),
              os.path.join(WORK, "fontes-cache"),
              os.path.join(WORK, "logos-cache")):
        os.makedirs(d, exist_ok=True)

    # --- preparação das pastas de trabalho ---
    if os.path.isdir(os.path.join(REPO, "logos")):
        shutil.copytree(os.path.join(REPO, "logos"), LOGOS,
                        dirs_exist_ok=True)
        shutil.copytree(os.path.join(REPO, "logos"), LOGOS_BACKUP,
                        dirs_exist_ok=True)
    os.makedirs(LOGOS, exist_ok=True)
    for nome in os.listdir(os.path.join(AUT, "operadoras")):
        src = os.path.join(AUT, "operadoras", nome)
        if os.path.isfile(src) and not nome.endswith(".py"):
            shutil.copyfile(src, os.path.join(OPW, nome))
    for nome in ("lista-confirmada.json", "logos-registo.json",
                 "juntar_m3upt_diario.py"):
        shutil.copyfile(os.path.join(AUT, "m3upt", nome),
                        os.path.join(M3UPT, nome))
    shutil.copyfile(os.path.join(AUT, "final", "alt", "em-falta-br.json"),
                    os.path.join(ALTW, "em-falta-br.json"))
    manifest_work = os.path.join(WORK, "logos-manifest.json")
    shutil.copyfile(os.path.join(AUT, "data", "logos-manifest.json"),
                    manifest_work)

    env = dict(os.environ)
    env.update({
        "EPG_WORK": WORK, "EPG_REPO_DIR": REPO,
        "EPG_IPTV_DIR": IPTV, "EPG_IPTV_GUIDES": GUIDES,
        "EPG_IPTV_SITES": os.path.join(IPTV, "sites"),
        "EPG_REC_DIR": REC, "EPG_ALT_DIR": os.path.join(AUT, "final",
                                                        "alt"),
        "EPG_ALT_WORK": ALTW, "EPG_OVERLAY_DIR": OVERLAY,
        "EPG_OP_WORK": OPW,
        "EPG_OP_SCRIPTS": os.path.join(AUT, "operadoras"),
        "EPG_LOGOS_DIR": LOGOS,
        "EPG_LOGOS_VODAFONE_DIR": os.path.join(LOGOS, "vodafone"),
        "EPG_LOGOS_CACHE": os.path.join(WORK, "logos-cache"),
        "EPG_M3UPT_DIR": M3UPT,
        "EPG_MAPA_NOS": os.path.join(OVERLAY, "mapa-nos.json"),
        "EPG_PREV_EPG": os.path.join(REPO, "epg.xml.gz"),
        "EPG_BASE_EPG": os.path.join(BUILD, "epg-base.xml.gz"),
        "EPG_OUT_EPG": os.path.join(BUILD, "epg-final-prelogos.xml.gz"),
        "EPG_BUILD_LOG": os.path.join(REC, "logs", "build-final.log"),
        "EPG_OUTPUT": os.path.join(BUILD, "epg-base.xml.gz"),
        "PYTHONUNBUFFERED": "1",
    })

    # --- 1. recolhas ---
    correr("recolhas", ["bash", os.path.join(AUT, "final",
                                             "recolher_fresco.sh")],
           env=env)
    recolhas = {}
    rp = os.path.join(REC, "recolhas.json")
    if os.path.exists(rp):
        recolhas = json.load(open(rp, encoding="utf-8"))
        boas = {r["guia"] for r in recolhas.get("recolhas", [])
                if r.get("estado") == "ok"}
        for g in sorted(boas):
            origem = os.path.join(GUIDES, g)
            if os.path.exists(origem):
                shutil.copyfile(origem,
                                os.path.join(REC, "guias-anteriores", g))

    # --- 2. construção do EPG único ---
    build_ok = correr("build-final",
                      [sys.executable, os.path.join(AUT, "final",
                                                    "build_final.py")],
                      env=env)
    # o log da construção é a entrada do pós-processamento
    shutil.copyfile(os.path.join(LOGS, "build-final.log"),
                    os.path.join(REC, "logs", "build-final.log"))
    pos_ok = False
    if build_ok:
        pos_ok = correr("pos-processamento",
                        [sys.executable, os.path.join(
                            AUT, "final", "pos_processamento.py")],
                        env=env)
    pos_rel = {}
    pp = os.path.join(REC, "pos-processamento.json")
    if os.path.exists(pp):
        pos_rel = json.load(open(pp, encoding="utf-8"))

    # --- 3. operadoras ---
    # grelha DIGI fresca da página oficial; em falha fica o
    # instantâneo guardado no repositório
    try:
        import urllib.request
        req = urllib.request.Request(
            "https://www.digi.pt/tv/canais",
            headers={"User-Agent": "Mozilla/5.0"})
        pagina = urllib.request.urlopen(req, timeout=30).read() \
            .decode("utf-8", "ignore")
        if pagina.count('alt="') >= 50:
            with open(os.path.join(OPW, "digi-canais.html"), "w",
                      encoding="utf-8") as f:
                f.write(pagina)
            log("grelha DIGI actualizada da página oficial")
        else:
            raise ValueError("página DIGI sem canais legíveis")
    except Exception as e: # noqa: BLE001
        falhas_globais.append(
            {"etapa": "digi-grelha-refresh", "rc": 1,
             "mensagem": f"{type(e).__name__}: {e}"[:300]})
        log(f"grelha DIGI mantida do instantâneo: {e}")
    env["EPG_BASE_POOL"] = os.path.join(BUILD,
                                        "epg-final-prelogos.xml.gz")
    env["EPG_FULL"] = env["EPG_BASE_POOL"]
    env["EPG_OP_DIR"] = OPW
    etapas_ok = {}
    for etapa, op in (("vodafone", "vodafone"), ("nos", "nos"),
                      ("digi-solo", "digi")):
        e = dict(env, ETAPA=etapa)
        etapas_ok[op] = correr(
            f"operadoras-{op}",
            [sys.executable, os.path.join(AUT, "operadoras",
                                          "build_operadoras.py")],
            env=e, cwd=os.path.join(AUT, "operadoras"))
    br_ok = correr("operadoras-br",
                   [sys.executable, os.path.join(
                       AUT, "operadoras", "build_operadoras_br2.py")],
                   env=env, cwd=os.path.join(AUT, "operadoras"))
    for op in ("vivo", "claro", "oi", "sky"):
        etapas_ok[op] = br_ok

    # Operadoras a cores dos outros países: uma etapa por slug,
    # com etapas_ok próprio. Em falha de uma operadora, só o
    # ficheiro dela mantém o publicado anterior; as recusas das
    # fontes ficam registadas com as mensagens exactas em
    # <slug>-fontes.json e em recolhas.json.
    for op in OPERADORAS_PAISES:
        etapas_ok[op] = correr(
            f"operadoras-{op}",
            [sys.executable, os.path.join(
                AUT, "operadoras", "build_operadoras_paises.py"), op],
            env=env, cwd=os.path.join(AUT, "operadoras"))

    resolver = os.path.join(AUT, "logos-resolver", "resolver_logos.py")
    correccoes = os.path.join(AUT, "logos-resolver",
                              "correccoes-visuais.json")
    resolvido_ok = {}
    for op in OPERADORAS:
        sem = os.path.join(OPW, f"epg-{op}-sem-logos.xml.gz")
        res = os.path.join(OPW, f"epg-{op}-resolvido.xml.gz")
        if not etapas_ok.get(op) or not os.path.exists(sem):
            resolvido_ok[op] = False
            continue
        resolvido_ok[op] = correr(
            f"resolver-{op}",
            [sys.executable, resolver, sem, res,
             os.path.join(LOGS, f"resolver-{op}.md"),
             "--correccoes", correccoes],
            env=env)

    # --- 4. logótipos das operadoras ---
    # Os logótipos vivem nas pastas públicas logos e a construção
    # lê-os directamente daí. Não há reconstrução diária de
    # pacotes: só se cria logótipo para canal novo sem logótipo
    # na pasta ou perante ficheiro em falta.
    correr("pacotes-logos",
           [sys.executable, os.path.join(AUT, "operadoras",
                                         "pacotes_logos.py")],
           env=env, cwd=os.path.join(AUT, "operadoras"))
    # ficheiro final Vodafone a partir do resolvido
    vf_res = os.path.join(OPW, "epg-vodafone-resolvido.xml.gz")
    if resolvido_ok.get("vodafone") and os.path.exists(vf_res):
        sys.path.insert(0, os.path.join(AUT, "operadoras"))
        os.environ.update(env)
        import pacotes_logos as _pl # noqa: E402
        _pl.reescreve(vf_res, os.path.join(OPW, "epg-vodafone.xml.gz"),
                      "vodafone")
    correr("garantir-icones-vodafone",
           [sys.executable, os.path.join(
               AUT, "operadoras", "garantir_icones_vodafone.py"),
            "--epg", os.path.join(OPW, "epg-vodafone.xml.gz"),
            "--logos-dir", LOGOS,
            "--backup", os.path.join(LOGOS_BACKUP, "vodafone")],
           env=env, cwd=os.path.join(AUT, "operadoras"))
    # Deduplicação só dentro de cada pacote: variantes do mesmo
    # canal partilham o ficheiro canónico por endereço e os
    # duplicados saem; repetidos entre operadoras diferentes
    # ficam, cada operadora guarda o seu ficheiro mesmo repetido.
    # Nos países novos, regionais, línguas e eventos numerados do
    # mesmo canal partilham; canais distintos com o mesmo ficheiro
    # por engano ficam registados e a guarda de duplicados mantém
    # o ficheiro publicado anterior.
    correr("dedup-pacotes",
           [sys.executable, os.path.join(AUT, "operadoras",
                                         "dedup_pacotes.py")],
           env=env, cwd=os.path.join(AUT, "operadoras"))

    # --- 5. logótipos do EPG único ---
    final_candidato = os.path.join(BUILD, "epg.xml.gz")
    final_logos_ok = False
    if pos_ok:
        res_final = os.path.join(BUILD, "epg-final-resolvido.xml.gz")
        if correr("resolver-final",
                  [sys.executable, resolver,
                   os.path.join(BUILD, "epg-final-prelogos.xml.gz"),
                   res_final,
                   os.path.join(LOGS, "resolver-final.md"),
                   "--correccoes", correccoes], env=env):
            final_logos_ok = correr(
                "final-logos",
                [sys.executable, os.path.join(AUT, "final",
                                              "final_logos.py"),
                 "--epg", res_final, "--out", final_candidato,
                 "--manifest", manifest_work,
                 "--pack", os.path.join(LOGOS, "vodafone"),
                 "--logos-dir", LOGOS,
                 "--op-metodos", os.path.join(OPW,
                                              "correccao-metodos.json"),
                 "--op-epg", vf_res,
                 "--fontes-cache", os.path.join(WORK, "fontes-cache"),
                 "--relatorio", os.path.join(LOGS,
                                             "final-logos.json")],
                env=env)

    # EPG separado só Pluto TV, completo:
    # canais Pluto de todos os países com resumos completos, categorias
    # e créditos, logótipos brancos Vodafone sem marca Pluto TV
    correr("pluto-separado",
           [sys.executable, os.path.join(AUT, "final",
                                         "build_pluto_separado.py"),
            "--src", final_candidato,
            "--out", os.path.join(BUILD, "epg-pluto.xml.gz"),
            "--guides", GUIDES,
            "--stats", os.path.join(LOGS, "pluto-separado.json")],
           env=env)

    # FilmBox+ Festival: programas da DIGI nos três lados: canal português
    # sem cor no Vodafone e no principal, canal Claro
    # FILMBOX.FESTIVAL.br no padrão Claro com logótipo a cores e
    # versão brasileira FilmBox.Festival.br no principal
    correr("filmbox-festival",
           [sys.executable, os.path.join(AUT, "operadoras",
                                         "filmbox_festival.py"),
            os.path.join(OPW, "epg-digi.xml.gz"),
            os.path.join(OPW, "epg-vodafone.xml.gz"),
            os.path.join(OPW, "epg-claro.xml.gz"),
            final_candidato],
           env=env, cwd=os.path.join(AUT, "operadoras"))

    # Operadoras completas: resumos completos sem corte,
    # categorias e créditos a partir
    # do EPG único completo desta execução, por correspondência
    # canal e início, com recurso a início e título, sem resumos
    # inventados. Corre depois de pacotes_logos.py escrever os
    # ficheiros resolvidos das 19 operadoras (e depois do FilmBox+
    # Festival), com a lista completa; escreve
    # epg-<operadora>-completo.xml.gz para as entradas do EPG
    # único e o mesmo conteúdo sobre epg-<operadora>.xml.gz.
    env_enriq = dict(env, EPG_FULL=final_candidato, EPG_OP_DIR=OPW)
    if correr("operadoras-completas",
              [sys.executable, os.path.join(
                  AUT, "operadoras", "enriquecer_operadoras.py")],
              env=env_enriq, cwd=os.path.join(AUT, "operadoras")):
        for _op in OPERADORAS:
            _completo = os.path.join(OPW, f"epg-{_op}-completo.xml.gz")
            if os.path.exists(_completo):
                shutil.copyfile(_completo,
                                os.path.join(OPW, f"epg-{_op}.xml.gz"))

    # Pastas Pluto TV branco e cores e EPG Pluto TV a cores:
    # logos/pluto-branco com os brancos corrigidos,
    # logos/pluto-cores com os oficiais a cores sem marca Pluto
    # TV, semente nos logótipos publicados em logos/pluto-cores
    # e canais novos pela API Pluto. O epg-pluto.xml.gz e o EPG
    # único mantêm os brancos; os a cores ficam só no
    # epg-plutotv-cores.xml.gz. Nomes dos ficheiros Pluto pelo
    # nome do canal e código do país, gerados por
    # final/pluto_nomes.py; o epg-pluto.xml.gz fica reescrito
    # com ícones em logos/pluto-branco e o EPG único recebe os
    # mesmos nomes na etapa de entradas por operadora.
    correr("pluto-pastas",
           [sys.executable, os.path.join(AUT, "final",
                                         "build_pluto_pastas.py"),
            "--pluto-epg", os.path.join(BUILD, "epg-pluto.xml.gz"),
            "--logos-dir", LOGOS,
            "--seed", os.path.join(LOGOS, "pluto-cores"),
            "--out-epg", os.path.join(BUILD,
                                      "epg-plutotv-cores.xml.gz"),
            "--out-pluto-epg", os.path.join(BUILD, "epg-pluto.xml.gz"),
            "--stats", os.path.join(LOGS, "pluto-pastas.json")],
           env=env)

    # Entradas por operadora no EPG único: ficheiro único
    # epg.xml.gz sem epg-cores separado. Entrada predefinida com
    # logótipo branco e identificador base: Vodafone em Portugal
    # e Vivo no Brasil, com prioridade de programação da
    # predefinida e preenchimento pelas outras operadoras.
    # Entradas de operadora com identificador canal.operadora e
    # logótipos a cores próprios; nome de exibição só com o nome
    # do canal, sem nome de operadora. Vodafone e Pluto TV com
    # logótipos brancos intactos; NOS e DIGI com logótipos a
    # cores corrigidos mantidos, ficheiros repetidos incluídos;
    # sem trocas entre operadoras; programação de cada operadora
    # intacta nos ficheiros separados. SIC Replay e SIC Alta
    # Definição: predefinida com a versão Vodafone aprovada e
    # versão a cores na entrada NOS. As entradas dos países
    # novos seguem o mesmo mecanismo genérico, em forma
    # completa: sem cortes de resumos, sem retirar créditos nem
    # categorias. Decisão registada: as entradas base de
    # todos os países são as brancas, com os desenhos
    # white-logos existentes e sem alterações; as entradas
    # de operadora a cores são adicionais, com
    # identificadores próprios, sem dependência de
    # operadora predefinida (ver
    # final/entradas_operadoras.py e o README). Perante
    # falha desta etapa, o EPG único não
    # publica.
    entradas_ok = False
    if final_logos_ok and os.path.exists(final_candidato):
        reserva_branca = os.path.join(BUILD, "epg-branco-reserva.xml.gz")
        shutil.copyfile(final_candidato, reserva_branca)
        entradas_candidato = os.path.join(
            BUILD, "epg-entradas-candidato.xml.gz")
        env_entradas = dict(
            env, EPG_OP_WORK=OPW, EPG_LOGOS_DIR=LOGOS,
            EPG_GUIDES_DIR=GUIDES,
            EPG_FINAL_WORK=BUILD)
        entradas_ok = correr(
            "entradas-operadoras",
            [sys.executable, os.path.join(
                AUT, "final", "entradas_operadoras.py"),
             "--epg", reserva_branca,
             "--out", entradas_candidato,
             "--cores-pack", os.path.join(LOGOS, "cores"),
             "--manifest", os.path.join(
                 AUT, "data", "logos-manifest.json"),
             "--relatorio", os.path.join(
                 LOGS, "entradas-operadoras.json"),
             "--branco-pack", os.path.join(LOGOS, "vodafone"),
             "--pluto-epg", os.path.join(BUILD, "epg-pluto.xml.gz"),
             "--fontes-cache", os.path.join(BUILD, "fontes-cache")],
            env=env_entradas)
        if entradas_ok and os.path.exists(entradas_candidato):
            shutil.copyfile(entradas_candidato, final_candidato)

    # sem sobreposições no EPG único: por canal, programas
    # ordenados por início e fim; mantém-se o primeiro e
    # descartam-se os que sobrepõem um programa mantido. Os
    # resumos, categorias e créditos dos programas mantidos
    # ficam completos, sem cortes.
    if final_logos_ok and os.path.exists(final_candidato):
        import gzip as _gz2
        import re as _re2
        _prog_re = _re2.compile(
            r'<programme[^>]*channel="([^"]+)"[^>]*'
            r'start="([^"]+)"[^>]*stop="([^"]+)"')
        _prog_re2 = _re2.compile(
            r'<programme[^>]*start="([^"]+)"[^>]*'
            r'stop="([^"]+)"[^>]*channel="([^"]+)"')
        from datetime import datetime as _dt2

        def _instante(_txt):
            _txt = (_txt or "").strip()
            for _fmt in ("%Y%m%d%H%M%S %z", "%Y%m%d%H%M%S"):
                try:
                    return _dt2.strptime(_txt, _fmt).timestamp()
                except Exception:
                    continue
            return None
        _intervalos = {}
        _idx = 0
        with _gz2.open(final_candidato, "rt", encoding="utf-8",
                       errors="ignore") as _fi:
            for _linha in _fi:
                if "<programme" in _linha:
                    _m = _prog_re.search(_linha) or \
                        _prog_re2.search(_linha)
                    if _m:
                        if _m.re is _prog_re:
                            _cid, _s, _e = _m.groups()
                        else:
                            _s, _e, _cid = _m.groups()
                        _si, _ei = _instante(_s), _instante(_e)
                        if _si is not None and _ei is not None:
                            _intervalos.setdefault(_cid, []).append(
                                (_si, _ei, _idx))
                        else:
                            _intervalos.setdefault(_cid, []).append(
                                (0.0, 0.0, _idx))
                    _idx += 1
        _manter = set()
        _descartados = 0
        for _cid, _ivs in _intervalos.items():
            _ivs.sort()
            _fim = None
            for _s, _e, _i in _ivs:
                if _fim is not None and _s < _fim:
                    _descartados += 1
                    continue
                _manter.add(_i)
                _fim = _e if _fim is None or _e > _fim else _fim
        if _descartados:
            _tmp = final_candidato + ".sem-sobreposicoes"
            _idx = 0
            _bloco = None
            with _gz2.open(final_candidato, "rt",
                           encoding="utf-8",
                           errors="ignore") as _fi, \
                    _gz2.open(_tmp, "wt", encoding="utf-8",
                              compresslevel=9) as _fo:
                for _linha in _fi:
                    if _bloco is None and "<programme" in _linha:
                        _bloco = _linha
                        if "</programme>" not in _linha:
                            continue
                    elif _bloco is not None:
                        _bloco += _linha
                        if "</programme>" not in _linha:
                            continue
                    else:
                        _fo.write(_linha)
                        continue
                    if _idx in _manter:
                        _fo.write(_bloco)
                    _idx += 1
                    _bloco = None
            os.replace(_tmp, final_candidato)
            log(f"sobreposições removidas do EPG único: "
                f"{_descartados}")

    # --- 6. verificação e publicação por ficheiro ---
    resultados = {}
    # EPG único completo em todos os países: categorias,
    # créditos e resumos completos sem forma leve, também nas
    # entradas das operadoras dos países novos. Limite de
    # 100 MB por ficheiro do GitHub pela via git. Só perante
    # excesso da guarda de 95 MB, aligeiramento por esta ordem:
    # primeiro canais italianos,
    # depois franceses, depois espanhóis, só até caber abaixo de
    # 100 MB. Aligeirar um país: remover categorias e créditos e
    # cortar resumos a 90 caracteres nos programas desse país.
    # Se depois de italianos, franceses e espanhóis o ficheiro
    # continuar acima do limite, o aligeiramento continua pelos
    # restantes países por ordem decrescente de programas, com
    # portugueses e brasileiros sempre completos, até caber
    # abaixo de 100 MB. Se a primeira passagem não chegar, uma
    # segunda passagem nos mesmos países corta os resumos a 45
    # caracteres e retira sub-título e número de episódio
    # nesses países. Se ainda passar de 100 MB, o EPG único
    # não publica. A
    # forma completa substitui qualquer forma leve anterior:
    # sem cortes de resumos, sem retirar créditos nem
    # categorias em nenhum país, salvo o aligeiramento por
    # excesso de tamanho na ordem acima.
    LIMITE = 95 * 1024 * 1024
    if os.path.exists(final_candidato) and \
            os.path.getsize(final_candidato) > LIMITE:
        import gzip as _gz
        import re as _re

        def _aligeirar(sufixos, corte=90, profundo=False):
            _tmp = final_candidato + ".compacto"
            _prog = _re.compile(
                r'(<programme[^>]*channel="[^"]*\.(?:'
                + "|".join(sufixos) + r')"[^>]*>)(.*?)(</programme>)',
                _re.S)
            _desc = _re.compile(
                r"(<desc[^>]*>)([^<]{%d})[^<]*(</desc>)" % corte)
            with _gz.open(final_candidato, "rt", encoding="utf-8",
                          errors="ignore") as _fi:
                _txt = _fi.read()

            def _rep(m):
                _corpo = _re.sub(r"<category[^>]*>[^<]*</category>",
                                 "", m.group(2))
                _corpo = _re.sub(r"<credits>.*?</credits>", "",
                                 _corpo, flags=_re.S)
                if profundo:
                    _corpo = _re.sub(
                        r"<sub-title[^>]*>[^<]*</sub-title>", "",
                        _corpo)
                    _corpo = _re.sub(
                        r"<episode-num[^>]*>[^<]*</episode-num>",
                        "", _corpo)
                _corpo = _desc.sub(r"\1\2\3", _corpo)
                # espaços de formatação entre elementos fora,
                # sem tocar no texto dos elementos
                _corpo = _re.sub(r">\s+<", "><", _corpo)
                return m.group(1) + _corpo + m.group(3)

            _txt = _prog.sub(_rep, _txt)
            with _gz.open(_tmp, "wt", encoding="utf-8",
                          compresslevel=9) as _fo:
                _fo.write(_txt)
            os.replace(_tmp, final_candidato)

        _ordem = [("italianos", ["it"]),
                  ("franceses", ["fr"]),
                  ("espanhóis", ["es"])]
        # restantes países por ordem decrescente de programas,
        # com portugueses e brasileiros sempre completos
        with _gz.open(final_candidato, "rt", encoding="utf-8",
                      errors="ignore") as _fi:
            _txt0 = _fi.read()
        from collections import Counter as _Counter
        _cont = _Counter(_re.findall(
            r'<programme[^>]*channel="[^"]*\.([a-z]{2}\d*)"',
            _txt0))
        del _txt0
        for _suf0, _n0 in _cont.most_common():
            if _suf0 not in ("pt", "br", "it", "fr", "es"):
                _ordem.append((f"canais .{_suf0}", [_suf0]))
        for _pais, _suf in _ordem:
            if os.path.getsize(final_candidato) <= LIMITE:
                break
            _aligeirar(_suf)
            falhas_globais.append(
                {"etapa": "tamanho-epg-unico", "rc": 0,
                 "mensagem": f"EPG único acima de 95 MB: canais "
                             f"{_pais} aligeirados pela ordem "
                             f"fixada"})
            print(f"::warning::EPG único acima de 95 MB; canais "
                  f"{_pais} aligeirados", flush=True)
        # segunda passagem mais funda nos mesmos países, só se
        # a primeira não chegar: resumos a 45 caracteres e sem
        # sub-título nem número de episódio nesses países,
        # com portugueses e brasileiros sempre completos
        if os.path.getsize(final_candidato) > LIMITE:
            for _pais, _suf in _ordem:
                if os.path.getsize(final_candidato) <= LIMITE:
                    break
                _aligeirar(_suf, corte=45, profundo=True)
                falhas_globais.append(
                    {"etapa": "tamanho-epg-unico", "rc": 0,
                     "mensagem": f"EPG único acima de 95 MB: "
                                 f"canais {_pais} aligeirados "
                                 f"em segunda passagem"})
                print(f"::warning::EPG único acima de 95 MB; "
                      f"canais {_pais} aligeirados em segunda "
                      f"passagem", flush=True)
        if os.path.getsize(final_candidato) > 100 * 1024 * 1024:
            falhas_globais.append(
                {"etapa": "tamanho-epg-unico", "rc": 1,
                 "mensagem": "EPG único acima de 100 MB mesmo "
                             "depois do aligeiramento por países: "
                             "não publica"})
            print(f"::error::EPG único acima de 100 MB "
                  f"({os.path.getsize(final_candidato)} bytes); "
                  f"não publica", flush=True)
            final_logos_ok = False

    # garantia de ícones: nenhum candidato referencia ficheiro
    # em falta; perante referência sem ficheiro cria-se o
    # logótipo de texto do canal e regista-se a criação
    sys.path.insert(0, os.path.join(AUT, "operadoras"))
    try:
        from pacotes_logos import texto as _texto_logo
    except Exception:
        _texto_logo = None
    if _texto_logo is not None:
        import gzip as _gz3
        import re as _re3
        for _cand_c in [final_candidato,
                        os.path.join(BUILD, "epg-pluto.xml.gz"),
                        os.path.join(BUILD,
                                     "epg-plutotv-cores.xml.gz")] + \
                [os.path.join(OPW, f"epg-{_op}.xml.gz")
                 for _op in OPERADORAS]:
            if not os.path.exists(_cand_c):
                continue
            _canais_c = {}
            with _gz3.open(_cand_c, "rt", encoding="utf-8",
                           errors="ignore") as _fi:
                for _linha in _fi:
                    _m = _re3.search(r'<channel id="([^"]+)"',
                                     _linha)
                    if _m:
                        _dn = _re3.search(
                            r"<display-name[^>]*>([^<]*)", _linha)
                        _ic = _re3.search(r'<icon src="([^"]+)"',
                                          _linha)
                        _canais_c[_m.group(1)] = (
                            _dn.group(1) if _dn else _m.group(1),
                            _ic.group(1) if _ic else "")
                    if "<programme" in _linha:
                        break
            for _cid_c, (_nome_c, _ic_c) in _canais_c.items():
                if not _ic_c.startswith(RAW_BASE):
                    continue
                _rel = _ic_c[len(RAW_BASE):].lstrip("/")
                _alvo = os.path.join(LOGOS, _rel)
                if not os.path.exists(_alvo):
                    os.makedirs(os.path.dirname(_alvo),
                                exist_ok=True)
                    _texto_logo(_nome_c or _cid_c).save(_alvo)
                    log(f"ícone criado em falta: {_rel}")

    candidatos = {"epg.xml.gz": final_candidato,
                  "epg-pluto.xml.gz": os.path.join(
                      BUILD, "epg-pluto.xml.gz"),
                  "epg-plutotv-cores.xml.gz": os.path.join(
                      BUILD, "epg-plutotv-cores.xml.gz")}
    for op in OPERADORAS:
        candidatos[f"epg-{op}.xml.gz"] = os.path.join(
            OPW, f"epg-{op}.xml.gz")
    publicados = []
    for nome in FICHEIROS:
        prev = os.path.join(REPO, nome)
        cand = candidatos[nome]
        entrada = {"estado": "mantido", "falhas": []}
        pronto = os.path.exists(cand)
        if nome == "epg.xml.gz" and not final_logos_ok:
            pronto = False
            entrada["falhas"].append("construção ou logótipos do EPG "
                                     "único falharam")
        if nome == "epg.xml.gz" and not entradas_ok:
            pronto = False
            entrada["falhas"].append("entradas por operadora "
                                     "falharam: sem publicar")
        if nome == "epg-pluto.xml.gz" and not final_logos_ok:
            pronto = False
            entrada["falhas"].append("construção do EPG único "
                                     "falhou")
        if nome == "epg-plutotv-cores.xml.gz" and not final_logos_ok:
            pronto = False
            entrada["falhas"].append("construção do EPG único "
                                     "falhou")
        if nome not in ("epg.xml.gz", "epg-pluto.xml.gz",
                        "epg-plutotv-cores.xml.gz"):
            op = nome[4:-7]
            if not resolvido_ok.get(op):
                pronto = False
                entrada["falhas"].append("recolha ou resolução de "
                                         "logótipos da operadora "
                                         "falhou")
        prev_stats = verificar(prev) if os.path.exists(prev) else None
        if pronto:
            v = verificar(cand, prev_stats=prev_stats, logos=True)
            entrada.update({k: v[k] for k in (
                "canais", "programas", "resumos",
                "canais_sem_programas", "sobreposicoes", "bytes",
                "sha256", "git_blob_sha", "queda_canais_pct",
                "icones_em_falta",
                "exemplos_icones_em_falta") if k in v})
            entrada["falhas"].extend(v.get("falhas", []))
            # duplicados de logótipos referenciados no pacote
            # No EPG único, os ícones vivem em vodafone (brancos
            # Vodafone), pluto-branco (Pluto renomeados), cores e
            # vivo-branco. No epg-pluto.xml.gz vivem em
            # pluto-branco.
            # Repetidos entre operadoras diferentes são regra de
            # Registam-se sem bloquear.
            pacote = "pluto-cores" if nome == "epg-plutotv-cores.xml.gz" else "pluto-branco" if nome == "epg-pluto.xml.gz" else "vodafone" if nome == "epg.xml.gz" else nome[4:-7]
            refs = icones_referenciados(cand, pacote)
            dups = duplicados_pack(os.path.join(LOGOS, pacote), refs)
            if dups:
                entrada["falhas"].append(
                    f"{len(dups)} logótipos duplicados entre canais "
                    f"distintos no pacote {pacote}")
                entrada["duplicados"] = {h[:12]: fs for h, fs in
                                         list(dups.items())[:10]}
            if v.get("ok") and not dups:
                shutil.copyfile(cand, prev)
                entrada["estado"] = "publicado"
                publicados.append(nome)
                log(f"publicado {nome}: {v['canais']} canais, "
                    f"{v['programas']} programas")
            else:
                log(f"mantido {nome}: {entrada['falhas']}")
                print(f"::warning::{nome} mantido sem publicar: "
                      f"{'; '.join(entrada['falhas'])[:300]}",
                      flush=True)
        else:
            log(f"mantido {nome}: sem candidato válido")
        if os.path.exists(prev):
            vp = prev_stats if entrada["estado"] == "mantido" \
                and prev_stats and prev_stats.get("canais") \
                else verificar(prev)
            entrada.setdefault("canais_publicados",
                               vp.get("canais", 0))
            entrada.setdefault("programas_publicados",
                               vp.get("programas", 0))
            entrada["sha256_publicado"] = vp.get("sha256", "")
            entrada["git_blob_sha_publicado"] = vp.get(
                "git_blob_sha", "")
            if not vp.get("canais"):
                entrada["falhas"].append(
                    "verificação do ficheiro anterior sem contagens")
        resultados[nome] = entrada

    # --- 7. pacotes de logótipos: publicar com guarda de ícones ---
    restaurados = []
    logos_alteracoes_evitadas = []
    logos_novos = []
    if publicados:
        destino_logos = os.path.join(REPO, "logos")
        # sincronização por pacote apenas dos ficheiros publicados,
        # com remoção de ficheiros apagados pela deduplicação
        pacotes_publicados = set()
        for nome in publicados:
            pacotes_publicados.add(
                "pluto-cores" if nome == "epg-plutotv-cores.xml.gz"
                else "pluto-branco" if nome == "epg-pluto.xml.gz"
                else "vodafone" if nome == "epg.xml.gz"
                else nome[4:-7])
        if "epg-pluto.xml.gz" in publicados or \
                "epg-plutotv-cores.xml.gz" in publicados:
            pacotes_publicados.add("pluto-branco")
            pacotes_publicados.add("pluto-cores")
        if "epg.xml.gz" in publicados:
            pacotes_publicados.add("vivo-branco")
            pacotes_publicados.add("cores")
            pacotes_publicados.add("pluto-branco")
            pacotes_publicados.add("white-logos")
        if pacotes_publicados:
            pacotes_publicados.add("original")
    # logótipos aprovados ficam fixos no pacote
    # Vodafone guardados nas pastas públicas. Perante
        for pacote in sorted(pacotes_publicados):
            origem = os.path.join(LOGOS, pacote)
            reserva_dir = os.path.join(LOGOS_BACKUP, pacote)
            if not os.path.isdir(origem):
                continue
            hashes_reserva = hashes_pack(reserva_dir)
            hashes_actuais = hashes_pack(origem)
            for f, sha_novo in sorted(hashes_actuais.items()):
                sha_guardado = hashes_reserva.get(f)
                if sha_guardado is None:
                    logos_novos.append(f"{pacote}/{f}")
                    continue
                if sha_guardado != sha_novo:
                    logos_alteracoes_evitadas.append({
                        "pacote": pacote,
                        "ficheiro": f,
                        "sha256_guardado": sha_guardado,
                        "sha256_gerado": sha_novo,
                    })
                    shutil.copyfile(os.path.join(reserva_dir, f),
                                    os.path.join(origem, f))
        if logos_alteracoes_evitadas:
            log(f"alterações de logótipos guardados evitadas: "
                f"{len(logos_alteracoes_evitadas)}")
        if logos_novos:
            log(f"logótipos novos criados: {len(logos_novos)}")
        for pacote in sorted(pacotes_publicados):
            origem = os.path.join(LOGOS, pacote)
            if not os.path.isdir(origem):
                continue
            destino = os.path.join(destino_logos, pacote)
            os.makedirs(destino, exist_ok=True)
            actuais = set(os.listdir(origem))
            for f in actuais:
                shutil.copyfile(os.path.join(origem, f),
                                os.path.join(destino, f))
            for f in os.listdir(destino):
                if f not in actuais:
                    os.remove(os.path.join(destino, f))
        # guarda: todo o ícone de todo o EPG publicado tem ficheiro
        for nome in FICHEIROS:
            caminho = os.path.join(REPO, nome)
            if not os.path.exists(caminho):
                continue
            for pacote in tuple(OPERADORAS) + ("original",
                                               "vivo-branco",
                                               "pluto-branco",
                                               "pluto-cores",
                                               "white-logos",
                                               "cores"):
                for f in icones_referenciados(caminho, pacote):
                    alvo = os.path.join(destino_logos, pacote, f)
                    if not os.path.exists(alvo):
                        reserva = os.path.join(LOGOS_BACKUP, pacote, f)
                        if os.path.exists(reserva):
                            shutil.copyfile(reserva, alvo)
                            restaurados.append(f"{pacote}/{f}")
        if restaurados:
            log(f"logótipos restaurados da guarda: {restaurados}")

    # --- 8. registos de volta ao repositório ---
    shutil.copyfile(manifest_work,
                    os.path.join(AUT, "data", "logos-manifest.json"))
    for op in OPERADORAS_PAISES:
        src = os.path.join(OPW, f"{op}-fontes.json")
        if os.path.exists(src):
            shutil.copyfile(src, os.path.join(
                AUT, "operadoras", f"{op}-fontes.json"))
    for nome in ("operadoras-completas-stats.json",
                 "correccao-metodos.json", "mapeamento-vodafone.json",
                 "vodafone-originais.json", "vodafone-canais-cache.json",
                 "logos-origens.json", "dedup-relatorio.json",
                 "estatisticas.json", "estatisticas-br.json"):
        src = os.path.join(OPW, nome)
        if os.path.exists(src):
            shutil.copyfile(src, os.path.join(AUT, "operadoras", nome))
    shutil.copyfile(os.path.join(M3UPT, "logos-registo.json"),
                    os.path.join(AUT, "m3upt", "logos-registo.json"))
    cache_res = os.path.join(AUT, "logos-resolver",
                             "verificacao-cache.json")
    if os.path.exists(cache_res):
        pass # o resolvedor escreve directamente no ficheiro do repo

    fim = datetime.now(timezone.utc)
    last = {
        "inicio_utc": inicio.isoformat(),
        "fim_utc": fim.isoformat(),
        "janela": {"inicio": janela, "dias": 8},
        "evento": os.environ.get("GITHUB_EVENT_NAME", "local"),
        "run_id": os.environ.get("GITHUB_RUN_ID", ""),
        "run_url": (f"{os.environ.get('GITHUB_SERVER_URL', '')}/"
                    f"{os.environ.get('GITHUB_REPOSITORY', '')}/actions/"
                    f"runs/{os.environ.get('GITHUB_RUN_ID', '')}"),
        "iptv_org_commit": os.environ.get("IPTV_ORG_COMMIT", ""),
        "ficheiros": resultados,
        "publicados": publicados,
        "recolhas": recolhas.get("recolhas", []),
        "falhas_fontes": pos_rel.get("falhas_fontes", []),
        "canais_restaurados": len(pos_rel.get(
            "canais_restaurados_fonte_falhada", [])),
        "falhas_etapas": falhas_globais,
        "logos_restaurados": restaurados,
        "logos_alteracoes_evitadas": logos_alteracoes_evitadas,
        "logos_novos": logos_novos,
        "resultado": "ok" if "epg.xml.gz" in publicados else
                     "parcial" if publicados and
                     resultados.get("epg.xml.gz", {}).get(
                         "canais_publicados") else
                     "epg-unico-mantido",
    }
    with open(os.path.join(AUT, "last-run.json"), "w",
              encoding="utf-8") as f:
        json.dump(last, f, ensure_ascii=False, indent=1)
    log(f"terminado em {(fim - inicio).total_seconds():.0f}s; "
        f"publicados: {publicados}")
    # sucesso do fluxo: pelo menos um ficheiro publicado ou EPG único
    # mantido por regra de segurança com falhas registadas
    return 0


if __name__ == "__main__":
    sys.exit(main())
