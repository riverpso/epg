#!/bin/bash
# Recolhas frescas dirigidas do iptv-org para a reconstrução.
# Se uma recolha falhar (saída != 0) ou vier com zero programas, repõe a guia
# anterior guardada em guias-anteriores e regista a falha com a mensagem exacta.
set -u
EPGDIR="${EPG_IPTV_DIR:?EPG_IPTV_DIR em falta}"
REC="${EPG_REC_DIR:?EPG_REC_DIR em falta}"
ALT="${EPG_ALT_DIR:?EPG_ALT_DIR em falta}"
OVERLAY="${EPG_OVERLAY_DIR:?EPG_OVERLAY_DIR em falta}"
LOGD="$REC/logs"
mkdir -p "$LOGD"
cd "$EPGDIR" || exit 1

RESULTS="$REC/recolhas.json"
echo '{"recolhas":[]}' > "$RESULTS"

count_progs() {
  python3 -c "
import sys, xml.etree.ElementTree as ET
n=0; c=0
try:
    for ev,el in ET.iterparse(sys.argv[1],events=('end',)):
        if el.tag=='programme': n+=1
        elif el.tag=='channel': c+=1
        el.clear()
    print(c,n)
except Exception as e:
    print('ERRO', e)
" "$1" 2>/dev/null
}

record() {
  (
    flock -x 9
    python3 -c "
import json,sys
p='$RESULTS'; d=json.load(open(p))
d['recolhas'].append({'guia':sys.argv[1],'estado':sys.argv[2],'canais':sys.argv[3],'programas':sys.argv[4],'mensagem':sys.argv[5][:2000]})
json.dump(d,open(p,'w'),ensure_ascii=False,indent=1)
" "$1" "$2" "$3" "$4" "$5"
  ) 9>"$REC/recolhas.lock"
}

grab() {
  local name="$1" channels="$2" out="$3"; shift 3
  local log="$LOGD/grab-$name.log"
  local tmp="guides/.tmp-$out"
  echo "=== $name $(date -u +%H:%M:%S) ===" | tee -a "$LOGD/recolhas.log"
  timeout 2700 npm run grab -- --channels="$channels" --days=8 "$@" --output="$tmp" > "$log" 2>&1
  local rc=$?
  local counts=""; counts=$(count_progs "$tmp")
  local nprogs=0
  if [ "$counts" != "" ] && [ "${counts%% *}" != "ERRO" ]; then nprogs=$(echo "$counts" | awk '{print $2}'); fi
  if [ $rc -eq 0 ] && [ "$nprogs" -gt 0 ] 2>/dev/null; then
    mv "$tmp" "guides/$out"
    echo "$name OK $counts" | tee -a "$LOGD/recolhas.log"
    record "$out" "ok" "$(echo $counts|awk '{print $1}')" "$nprogs" ""
  elif [ $rc -eq 0 ]; then
    # zero programas conta como falha da fonte: repõe a anterior
    local msg0="recolha terminou com zero programas"
    echo "$name FALHA-ZERO counts=$counts" | tee -a "$LOGD/recolhas.log"
    rm -f "$tmp"
    if [ -f "$REC/guias-anteriores/$out" ]; then
      cp "$REC/guias-anteriores/$out" "guides/$out"
      local oldcounts0; oldcounts0=$(count_progs "guides/$out")
      record "$out" "falha-zero-reposta" "$(echo $oldcounts0|awk '{print $1}')" "$(echo $oldcounts0|awk '{print $2}')" "$msg0"
    else
      record "$out" "falha-zero-sem-anterior" "0" "0" "$msg0"
    fi
  else
    local msg; msg=$(tail -n 5 "$log" | tr '\n' ' ')
    echo "$name FALHA rc=$rc counts=$counts :: $msg" | tee -a "$LOGD/recolhas.log"
    rm -f "$tmp"
    if [ -f "$REC/guias-anteriores/$out" ]; then
      cp "$REC/guias-anteriores/$out" "guides/$out"
      local oldcounts; oldcounts=$(count_progs "guides/$out")
      record "$out" "falha-reposta-anterior" "$(echo $oldcounts|awk '{print $1}')" "$(echo $oldcounts|awk '{print $2}')" "rc=$rc $msg"
    else
      record "$out" "falha-sem-anterior" "0" "0" "rc=$rc $msg"
    fi
  fi
}

# Recolhas PT/BR em lotes paralelos de sítios distintos: as
# guias, os registos (flock) e os ficheiros temporários são
# independentes por recolha.
grab pt-custom custom.channels.xml guide.xml --maxConnections=5 --delay=100 --timeout=45000 &
grab br-mi br-mi.channels.xml guide-br-mi.xml --maxConnections=5 --delay=100 --timeout=45000 &
grab br-alt-mi br-alt-mi.channels.xml guide-br-alt-mi.xml --maxConnections=3 --timeout=60000 &
grab br-sky-oi br-sky-oi.channels.xml guide-br-sky-oi.xml --maxConnections=2 --delay=500 --timeout=60000 &
wait
grab nos nos.channels.xml guide-nos.xml --maxConnections=5 --delay=100 --timeout=45000 &
grab br-mi2 br-mi2.channels.xml guide-br-mi2.xml --maxConnections=5 --delay=100 --timeout=45000 &
grab br-alt-mi2 br-alt-mi2.channels.xml guide-br-alt-mi2.xml --maxConnections=3 --timeout=60000 &
grab br-alt-vivoplay br-alt-vivoplay.channels.xml guide-br-alt-vivoplay.xml --maxConnections=3 --timeout=60000 &
wait
grab br br.channels.xml guide-br.xml --maxConnections=5 --delay=100 --timeout=45000 &
grab br-mi3 br-mi3.channels.xml guide-br-mi3.xml --maxConnections=5 --delay=100 --timeout=45000 &
grab br-alt-mi-retry "$OVERLAY/br-alt-agregadores-mi.channels.xml" guide-br-alt-mi-retry.xml --maxConnections=3 --timeout=60000 &
grab vivo-full sites/vivoplay.com.br/vivoplay.com.br.channels.xml guide-vivo-full.xml --maxConnections=3 --delay=300 --timeout=60000 &
wait

recolher_oficiais() {
echo "=== br-alt-oficiais $(date -u +%H:%M:%S) ===" | tee -a "$LOGD/recolhas.log"
python3 "$ALT/recolher_oficiais_br.py" > "$LOGD/recolher-oficiais.log" 2>&1
rc=$?; counts=$(count_progs guides/guide-br-alt-oficiais.xml)
echo "br-alt-oficiais rc=$rc $counts" | tee -a "$LOGD/recolhas.log"
if [ $rc -ne 0 ] || [ "$(echo $counts|awk '{print $2}')" = "0" ]; then if [ -f "$REC/guias-anteriores/guide-br-alt-oficiais.xml" ]; then cp "$REC/guias-anteriores/guide-br-alt-oficiais.xml" guides/guide-br-alt-oficiais.xml; record guide-br-alt-oficiais.xml falha-reposta-anterior 0 0 "rc=$rc $(tail -n 5 $LOGD/recolher-oficiais.log | tr '\n' ' ')"; else record guide-br-alt-oficiais.xml falha-sem-anterior 0 0 "rc=$rc $(tail -n 5 $LOGD/recolher-oficiais.log | tr '\n' ' ')"; fi; else record guide-br-alt-oficiais.xml ok "$(echo $counts|awk '{print $1}')" "$(echo $counts|awk '{print $2}')" ""; fi
}

recolher_agregadores() {
echo "=== br-alt-agregadores $(date -u +%H:%M:%S) ===" | tee -a "$LOGD/recolhas.log"
python3 "$ALT/grab_agregadores.py" > "$LOGD/grab-agregadores.log" 2>&1
rc=$?; counts=$(count_progs guides/guide-br-alt-agregadores.xml)
echo "br-alt-agregadores rc=$rc $counts" | tee -a "$LOGD/recolhas.log"
if [ $rc -ne 0 ] || [ "$(echo $counts|awk '{print $2}')" = "0" ]; then if [ -f "$REC/guias-anteriores/guide-br-alt-agregadores.xml" ]; then cp "$REC/guias-anteriores/guide-br-alt-agregadores.xml" guides/guide-br-alt-agregadores.xml; record guide-br-alt-agregadores.xml falha-reposta-anterior 0 0 "rc=$rc $(tail -n 5 $LOGD/grab-agregadores.log | tr '\n' ' ')"; else record guide-br-alt-agregadores.xml falha-sem-anterior 0 0 "rc=$rc $(tail -n 5 $LOGD/grab-agregadores.log | tr '\n' ' ')"; fi; else record guide-br-alt-agregadores.xml ok "$(echo $counts|awk '{print $1}')" "$(echo $counts|awk '{print $2}')" ""; fi
}

recolher_oficiais &
recolher_agregadores &
wait

echo "=== us por sitio (paralelo) $(date -u +%H:%M:%S) ===" | tee -a "$LOGD/recolhas.log"
grab us-directv-com us-directv-com.channels.xml guide-us-directv-com.xml --maxConnections=5 --delay=100 --timeout=45000 &
grab us-pluto-tv us-pluto-tv.channels.xml guide-us-pluto-tv.xml --maxConnections=5 --delay=100 --timeout=45000 &
grab us-xumo-tv us-xumo-tv.channels.xml guide-us-xumo-tv.xml --maxConnections=2 --delay=500 --timeout=60000 &
grab us-ontvtonight-com us-ontvtonight-com.channels.xml guide-us-ontvtonight-com.xml --maxConnections=2 --delay=500 --timeout=60000 &
grab us-zap2it-com us-zap2it-com.channels.xml guide-us-zap2it-com.xml --maxConnections=2 --delay=500 --timeout=60000 &
wait
grab us-distro-tv us-distro-tv.channels.xml guide-us-distro-tv.xml --maxConnections=2 --delay=500 --timeout=60000 &
grab us-streamingtvguides-com us-streamingtvguides-com.channels.xml guide-us-streamingtvguides-com.xml --maxConnections=2 --delay=500 --timeout=60000 &
grab us-tcm-com us-tcm-com.channels.xml guide-us-tcm-com.xml --maxConnections=2 --delay=500 --timeout=60000 &
grab us-thesportplus-com us-thesportplus-com.channels.xml guide-us-thesportplus-com.xml --maxConnections=2 --delay=500 --timeout=60000 &
wait
echo "=== us por sitio terminado $(date -u +%H:%M:%S) ===" | tee -a "$LOGD/recolhas.log"

# --- verificação US Pluto (frente F): início ---
# Verificação da recolha Pluto US: regista os canais sem
# programas reais (só programa de preenchimento ou sem
# programas) e, perante canais nessa situação, repete a
# recolha uma vez com fusão por substituição de canal: os
# programas da repetição substituem os do canal na guia
# principal apenas perante programas reais na repetição.
verificar_us_pluto() {
  local guia="guides/guide-us-pluto-tv.xml"
  local verif="$REC/us-pluto-verificacao.json"
  if [ ! -f "$guia" ]; then
    echo "us-pluto verificacao: guia ausente" | tee -a "$LOGD/recolhas.log"
    python3 -c "
import json,sys
json.dump({'guia':'guide-us-pluto-tv.xml','erro':'guia ausente','canais_sem_programas_reais':[]},open(sys.argv[1],'w'),ensure_ascii=False,indent=1)
" "$verif"
    return 0
  fi
  local sem_reais
  sem_reais=$(python3 - "$guia" "$verif" <<'PYEOF'
import json, re, sys
import xml.etree.ElementTree as ET
from datetime import datetime
TITULOS = {"Channel No Longer Available", "Canal no disponible", "Pck Preview",
           "COMUNICADO IMPORTANTE", "Canal Não Disponível",
           "Informação Não Disponibilizada Pelo Canal"}
def norm(s):
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", " ", (s or "").lower())).strip()
def dt(s):
    try:
        return datetime.strptime((s or "")[:14], "%Y%m%d%H%M%S")
    except Exception:
        return None
def reais_por_canal(path):
    root = ET.parse(path).getroot()
    displays = {c.get("id"): (c.findtext("display-name") or "") for c in root.findall("channel")}
    reais = {cid: 0 for cid in displays}
    total = 0
    for pr in root.findall("programme"):
        total += 1
        cid = pr.get("channel")
        titulo = (pr.findtext("title") or "").strip()
        desc = pr.find("desc")
        desc_txt = norm(desc.text if desc is not None else "")
        fill = titulo in TITULOS
        if not fill and desc_txt in ("no info available", "no information available"):
            s, e = dt(pr.get("start")), dt(pr.get("stop"))
            longo = bool(s and e and (e - s).total_seconds() >= 24 * 3600)
            fill = longo or norm(titulo) == norm(displays.get(cid, ""))
        if not fill:
            reais[cid] = reais.get(cid, 0) + 1
    return displays, reais, total
guia, verif = sys.argv[1], sys.argv[2]
displays, reais, total = reais_por_canal(guia)
sem = sorted(cid for cid, n in reais.items() if n == 0)
json.dump({"guia": "guide-us-pluto-tv.xml", "canais": len(displays),
           "programas": total, "programas_reais": sum(reais.values()),
           "canais_sem_programas_reais": sem, "repeticao": False},
          open(verif, "w"), ensure_ascii=False, indent=1)
print(len(sem))
PYEOF
)
  echo "us-pluto verificacao: canais sem programas reais=$sem_reais" | tee -a "$LOGD/recolhas.log"
  if [ "$sem_reais" != "" ] && [ "$sem_reais" -gt 0 ] 2>/dev/null; then
    grab us-pluto-tv-repeticao us-pluto-tv.channels.xml guide-us-pluto-tv-repeticao.xml --maxConnections=5 --delay=100 --timeout=45000
    if [ -f guides/guide-us-pluto-tv-repeticao.xml ]; then
      python3 - "$guia" guides/guide-us-pluto-tv-repeticao.xml "$verif" <<'PYEOF' | tee -a "$LOGD/recolhas.log"
import copy, json, re, sys
import xml.etree.ElementTree as ET
from datetime import datetime
TITULOS = {"Channel No Longer Available", "Canal no disponible", "Pck Preview",
           "COMUNICADO IMPORTANTE", "Canal Não Disponível",
           "Informação Não Disponibilizada Pelo Canal"}
def norm(s):
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", " ", (s or "").lower())).strip()
def dt(s):
    try:
        return datetime.strptime((s or "")[:14], "%Y%m%d%H%M%S")
    except Exception:
        return None
def eh_real(pr, displays):
    titulo = (pr.findtext("title") or "").strip()
    if titulo in TITULOS:
        return False
    desc = pr.find("desc")
    if norm(desc.text if desc is not None else "") in ("no info available", "no information available"):
        s, e = dt(pr.get("start")), dt(pr.get("stop"))
        longo = bool(s and e and (e - s).total_seconds() >= 24 * 3600)
        if longo or norm(titulo) == norm(displays.get(pr.get("channel"), "")):
            return False
    return True
guia, repeticao, verif = sys.argv[1], sys.argv[2], sys.argv[3]
main = ET.parse(guia); mroot = main.getroot()
rep = ET.parse(repeticao).getroot()
mdisp = {c.get("id"): (c.findtext("display-name") or "") for c in mroot.findall("channel")}
rdisp = {c.get("id"): (c.findtext("display-name") or "") for c in rep.findall("channel")}
rep_progs = {}
for pr in rep.findall("programme"):
    rep_progs.setdefault(pr.get("channel"), []).append(pr)
substituidos = []
for cid, progs in rep_progs.items():
    if not any(eh_real(pr, rdisp) for pr in progs):
        continue
    for pr in [p for p in mroot.findall("programme") if p.get("channel") == cid]:
        mroot.remove(pr)
    if cid not in mdisp:
        ch = rep.find(f"channel[@id='{cid}']")
        if ch is not None:
            mroot.insert(0, copy.deepcopy(ch))
    for pr in progs:
        mroot.append(copy.deepcopy(pr))
    substituidos.append(cid)
progs = mroot.findall("programme")
for pr in progs:
    mroot.remove(pr)
for pr in sorted(progs, key=lambda p: (p.get("channel") or "", p.get("start") or "")):
    mroot.append(pr)
main.write(guia, encoding="utf-8", xml_declaration=True)
displays = {c.get("id"): (c.findtext("display-name") or "") for c in mroot.findall("channel")}
reais = {cid: 0 for cid in displays}
for pr in mroot.findall("programme"):
    if eh_real(pr, displays):
        reais[pr.get("channel")] = reais.get(pr.get("channel"), 0) + 1
sem = sorted(cid for cid, n in reais.items() if n == 0)
json.dump({"guia": "guide-us-pluto-tv.xml", "canais": len(displays),
           "programas": len(mroot.findall("programme")),
           "programas_reais": sum(reais.values()),
           "canais_sem_programas_reais": sem, "repeticao": True,
           "canais_substituidos": sorted(substituidos)},
          open(verif, "w"), ensure_ascii=False, indent=1)
print(f"us-pluto repeticao: canais substituidos={len(substituidos)} canais sem programas reais={len(sem)}")
PYEOF
    fi
  fi
  local counts; counts=$(count_progs "$guia")
  record guide-us-pluto-tv.xml ok "$(echo $counts|awk '{print $1}')" "$(echo $counts|awk '{print $2}')" "verificacao US Pluto: canais sem programas reais registados em us-pluto-verificacao.json"
}
# --- verificação US Pluto (frente F): fim ---
verificar_us_pluto

python3 - <<'PYEOF' > "$LOGD/merge-us.log" 2>&1
import xml.etree.ElementTree as ET, os
BASE=os.environ["EPG_IPTV_GUIDES"]
PARTS=["guide-us-directv-com.xml","guide-us-ontvtonight-com.xml","guide-us-pluto-tv.xml","guide-us-xumo-tv.xml","guide-us-zap2it-com.xml","guide-us-distro-tv.xml","guide-us-streamingtvguides-com.xml","guide-us-tcm-com.xml","guide-us-thesportplus-com.xml"]
channels={}; programmes=[]
for part in PARTS:
    p=f"{BASE}/{part}"
    if not os.path.exists(p):
        print(part,"ausente"); continue
    root=ET.parse(p).getroot()
    for ch in root.findall("channel"):
        if ch.get("id") not in channels: channels[ch.get("id")]=ch
    programmes.extend(root.findall("programme"))
    print(part,"canais acumulados:",len(channels),"programas acumulados:",len(programmes))
programmes.sort(key=lambda p:(p.get("channel") or "", p.get("start") or ""))
tv=ET.Element("tv",{"generator-info-name":"iptv-org/epg us","generator-info-url":"https://github.com/iptv-org/epg"})
for cid in sorted(channels): tv.append(channels[cid])
for p in programmes: tv.append(p)
ET.ElementTree(tv).write(f"{BASE}/guide-us.xml",encoding="utf-8",xml_declaration=True)
print("escrito guide-us.xml canais:",len(channels),"programas:",len(programmes))
PYEOF
echo "merge-us rc=$?" | tee -a "$LOGD/recolhas.log"
counts=$(count_progs guides/guide-us.xml)
if [ "$(echo $counts|awk '{print $2}')" -gt 0 ] 2>/dev/null; then record guide-us.xml ok "$(echo $counts|awk '{print $1}')" "$(echo $counts|awk '{print $2}')" ""; else record guide-us.xml falha-zero-sem-anterior 0 0 "fusao US sem programas"; fi

V6="$OVERLAY/uk"
# freeview com mais ligações: 2120 pedidos por execução
# esgotavam o limite de 2700 s com 5 ligações
grab uk-sky "$V6/uk-sky.channels.xml" guide-uk-sky.xml --maxConnections=5 --delay=100 --timeout=45000 &
grab uk-ee "$V6/uk-ee.channels.xml" guide-uk-ee.xml --maxConnections=5 --delay=100 --timeout=45000 &
grab uk-mytelly "$V6/uk-mytelly.channels.xml" guide-uk-mytelly.xml --maxConnections=5 --delay=100 --timeout=45000 &
grab uk-freeview "$V6/uk-freeview.channels.xml" guide-uk-freeview.xml --maxConnections=10 --delay=50 --timeout=45000 &
wait
grab uk-virgin "$V6/uk-virgin-reduced.channels.xml" guide-uk-virgin.xml --maxConnections=5 --delay=100 --timeout=45000 &
grab uk-mytelly2 "$V6/uk-mytelly-reduced.channels.xml" guide-uk-mytelly2.xml --maxConnections=5 --delay=100 --timeout=45000 &
grab uk-mytelly3 "$V6/uk-mytelly-reduced2.channels.xml" guide-uk-mytelly3.xml --maxConnections=5 --delay=100 --timeout=45000 &
grab uk-itvfix "$V6/uk-itvfix.channels.xml" guide-uk-itvfix.xml --maxConnections=5 --delay=100 --timeout=45000 &
grab uk-itvfix2 "$V6/uk-itvfix2.channels.xml" guide-uk-itvfix2.xml --maxConnections=5 --delay=100 --timeout=45000 &
wait

python3 - <<'PY' > "$LOGD/merge-uk.log" 2>&1
import xml.etree.ElementTree as ET
import os
BASE=os.environ["EPG_IPTV_GUIDES"]
PARTS=["guide-uk-sky.xml","guide-uk-ee.xml","guide-uk-mytelly.xml","guide-uk-freeview.xml","guide-uk-virgin.xml","guide-uk-mytelly2.xml","guide-uk-mytelly3.xml","guide-uk-itvfix.xml","guide-uk-itvfix2.xml"]
channels={}; programmes=[]
for part in PARTS:
    import os as _os
    if not _os.path.exists(f"{BASE}/{part}"):
        print(part,"ausente"); continue
    root=ET.parse(f"{BASE}/{part}").getroot()
    for ch in root.findall("channel"):
        if ch.get("id") not in channels: channels[ch.get("id")]=ch
    programmes.extend(root.findall("programme"))
    print(part,"canais acumulados:",len(channels),"programas acumulados:",len(programmes))
programmes.sort(key=lambda p:(p.get("channel") or "", p.get("start") or ""))
tv=ET.Element("tv",{"generator-info-name":"iptv-org/epg uk reconstrucao 2026-12-17","generator-info-url":"https://github.com/iptv-org/epg"})
for cid in sorted(channels): tv.append(channels[cid])
for p in programmes: tv.append(p)
ET.ElementTree(tv).write(f"{BASE}/guide-uk.xml",encoding="utf-8",xml_declaration=True)
print("escrito guide-uk.xml canais:",len(channels),"programas:",len(programmes))
PY
merge_rc=$?
echo "merge-uk rc=$merge_rc" | tee -a "$LOGD/recolhas.log"
counts=$(count_progs guides/guide-uk.xml)
if [ $merge_rc -eq 0 ] && [ "$(echo $counts|awk '{print $2}')" -gt 0 ] 2>/dev/null; then record guide-uk.xml ok "$(echo $counts|awk '{print $1}')" "$(echo $counts|awk '{print $2}')" ""; else record guide-uk.xml falha-sem-anterior 0 0 "fusao UK rc=$merge_rc counts=$counts"; fi

for cc in au br ca de; do grab "pluto-$cc" "sites/pluto.tv/pluto.tv_${cc}.channels.xml" "guide-pluto-${cc}.xml" --maxConnections=3 --delay=200 --timeout=60000 & done; wait
for cc in dk es fi fr; do grab "pluto-$cc" "sites/pluto.tv/pluto.tv_${cc}.channels.xml" "guide-pluto-${cc}.xml" --maxConnections=3 --delay=200 --timeout=60000 & done; wait
for cc in it latam no se uk; do grab "pluto-$cc" "sites/pluto.tv/pluto.tv_${cc}.channels.xml" "guide-pluto-${cc}.xml" --maxConnections=3 --delay=200 --timeout=60000 & done; wait

# --- operadoras a cores dos outros países ---
# Recolha fresca do sítio da operadora onde acessível, com a guia
# anterior reposta em falha e a mensagem exacta registada em
# recolhas.json. Grelhas completas em iptv-org-overlay/op-*.xml
# (a grelha reduzida de 4 canais da Virgin Media não serve: a
# op-virgin-media é a completa). Canal+ em lotes com até 3
# tentativas por lote. Orange FR e Sky IT recusam nesta rede
# (chaines-tv.orange.fr socket hang up/451; guidatv.sky.it túnel
# 403): a recolha tenta e regista a mensagem exacta, e os
# programas vêm do pool reconstruído no construtor. DirecTV já
# corre acima como guide-us-directv-com.xml.
grab3() {
  local name="$1" channels="$2" out="$3"; shift 3
  local tentativa
  for tentativa in 1 2 3; do
    grab "$name-t$tentativa" "$channels" "$out" "$@"
    if [ -f "guides/$out" ] && [ "$(count_progs "guides/$out" | awk '{print $2}')" -gt 0 ] 2>/dev/null; then
      # grab() já registou a tentativa; marca a guia como ok
      break
    fi
  done
}

grab op-sky-uk "$OVERLAY/op-sky-uk.channels.xml" guide-op-sky-uk.xml --maxConnections=3 --delay=200 --timeout=60000 &
grab op-virgin-media "$OVERLAY/op-virgin-media.channels.xml" guide-op-virgin-media.xml --maxConnections=2 --delay=300 --timeout=90000 &
grab op-movistar "$OVERLAY/op-movistar.channels.xml" guide-op-movistar.xml --maxConnections=3 --delay=200 --timeout=60000 &
grab op-orange-es "$OVERLAY/op-orange-es.channels.xml" guide-op-orange-es.xml --maxConnections=3 --delay=200 --timeout=60000 &
wait

# Orange FR e Sky IT em segundo plano durante os lotes Canal+:
# sítios distintos, guias e registos independentes; a espera
# fecha antes do fim das recolhas
grab3 op-orange-fr "$OVERLAY/op-orange-fr.channels.xml" guide-op-orange-fr.xml --maxConnections=2 --timeout=60000 &
PID_ORANGE_FR=$!
grab3 op-sky-it "$OVERLAY/op-sky-it.channels.xml" guide-op-sky-it.xml --maxConnections=2 --timeout=60000 &
PID_SKY_IT=$!

# Canal+ em lotes de 20 canais, até 3 tentativas por lote
# (canalplus.com 401/timeout/403 Akamai intermitente)
echo "=== op-canal-plus em lotes $(date -u +%H:%M:%S) ===" | tee -a "$LOGD/recolhas.log"
mkdir -p "$REC/canal-batches"
python3 - <<'PYEOF'
import os, xml.etree.ElementTree as ET
src = os.path.join(os.environ["EPG_OVERLAY_DIR"], "op-canal-plus.channels.xml")
dst = os.path.join(os.environ["EPG_REC_DIR"], "canal-batches")
canais = ET.parse(src).getroot().findall("channel")
for i in range(0, len(canais), 20):
    raiz = ET.Element("channels")
    for c in canais[i:i+20]:
        raiz.append(c)
    ET.ElementTree(raiz).write(os.path.join(dst, f"batch-{i//20:02d}.channels.xml"), encoding="utf-8", xml_declaration=True)
print("lotes canal-plus:", (len(canais) + 19) // 20)
PYEOF
for lote in "$REC"/canal-batches/batch-*.channels.xml; do
  nome=$(basename "$lote" .channels.xml)
  grab3 "op-canal-plus-$nome" "$lote" "guide-op-canal-plus-$nome.xml" --maxConnections=2 --timeout=90000
done
python3 - <<'PYEOF' > "$LOGD/merge-canal-plus.log" 2>&1
import glob, os, xml.etree.ElementTree as ET
BASE = os.environ["EPG_IPTV_GUIDES"]
channels = {}; programmes = []
for part in sorted(glob.glob(os.path.join(BASE, "guide-op-canal-plus-batch-*.xml"))):
    root = ET.parse(part).getroot()
    for ch in root.findall("channel"):
        channels.setdefault(ch.get("id"), ch)
    programmes.extend(root.findall("programme"))
programmes.sort(key=lambda p: (p.get("channel") or "", p.get("start") or ""))
tv = ET.Element("tv", {"generator-info-name": "iptv-org/epg canalplus.com", "generator-info-url": "https://github.com/iptv-org/epg"})
for cid in sorted(channels): tv.append(channels[cid])
for p in programmes: tv.append(p)
ET.ElementTree(tv).write(os.path.join(BASE, "guide-op-canal-plus.xml"), encoding="utf-8", xml_declaration=True)
print("guide-op-canal-plus.xml canais:", len(channels), "programas:", len(programmes))
PYEOF
counts=$(count_progs guides/guide-op-canal-plus.xml)
if [ "$(echo $counts|awk '{print $2}')" -gt 0 ] 2>/dev/null; then record guide-op-canal-plus.xml ok "$(echo $counts|awk '{print $1}')" "$(echo $counts|awk '{print $2}')" ""; else record guide-op-canal-plus.xml falha-zero-sem-anterior 0 0 "lotes Canal+ sem programas (401/timeout/403 Akamai); programas do pool no construtor"; fi

wait $PID_ORANGE_FR $PID_SKY_IT

echo "=== RECOLHAS TERMINADAS $(date -u +%H:%M:%S) ===" | tee -a "$LOGD/recolhas.log"
cat "$RESULTS"
