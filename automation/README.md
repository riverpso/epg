# Automação diária do EPG

Esta pasta guarda os scripts que constroem o EPG todos os dias sem o
Muse. O fluxo `.github/workflows/epg-diario.yml` corre às 05h50 de
Lisboa, recolhe as fontes, constrói os vinte e dois ficheiros,
trata os pacotes de logótipos, verifica cada ficheiro e publica
apenas os aprovados neste repositório. Os vinte e dois ficheiros
são o EPG único `epg.xml.gz`, os dezanove ficheiros de operadora
(sete de Portugal e do Brasil e doze a cores dos outros países),
o Pluto TV separado branco `epg-pluto.xml.gz` e o Pluto TV
separado a cores `epg-plutotv-cores.xml.gz`.

## Regras de nomes

No EPG principal, os nomes de exibição dos canais ficam sem o HD
final, com os identificadores mantidos, por regra. A renomeação RTP Mundo entra no mesmo ponto: o canal
RTP Internacional exibe-se como RTP Mundo. As duas regras correm
no pós-processamento, antes da escrita do ficheiro final. Nas
entradas por operadora, o nome de exibição traz só o nome do
canal, sem nome de operadora. A operadora distingue-se apenas no
identificador técnico e no ficheiro de logótipo.

No EPG único, cada nome de exibição leva a operadora e o país
entre parênteses no fim, por exemplo «History (Claro BR)» e
«History (NOS PT)», pela etapa nomes-operadora de
`nomes_operadora.py`, depois da limpeza de nomes. País sempre em
maiúsculas. Nomes das operadoras exactamente como cada marca os
escreve: DirecTV, Xfinity, Canal+, Sky UK, NOS, DIGI, MEO.
Excepções curtas no sufixo, por decisão do utilizador: Movistar
Plus+ fica Movistar, «(Movistar ES)», Virgin Media fica Virgin,
«(Virgin UK)», TIMvision fica TIM, «(TIM IT)» e Sky Italia fica
Sky, «(Sky IT)», com o país uma só vez. Operadoras com país no
nome da marca ficam só com o nome da marca entre parênteses,
«History (Sky UK)», sem código do país outra vez. A operadora e
o país lêem-se da origem de cada entrada; entradas sem operadora
definida levam a origem e o país, por exemplo «(Pluto US)».
Nome do canal sem pontos, sem hífenes, sem dois pontos e sem
palavras coladas, excepto quando o nome verdadeiro do canal já
traz algum desses sinais na marca oficial, com as excepções
registadas por classe no módulo. Etiquetas e logótipos intactos.
Ficheiros de operadora e Pluto separados mantêm só o nome do
canal.

## EPG único completo

O EPG único leva categorias, créditos e resumos completos em
todos os países, sem forma leve fora de Portugal e sem cortes
de resumos, também nas entradas das operadoras dos países
novos. A forma completa substitui qualquer forma leve
anterior. O limite por ficheiro do GitHub pela via git é
100 MB, com guarda de 95 MB. Só perante excesso da guarda, o
aligeiramento faz-se por esta ordem: primeiro os canais
italianos, depois os franceses e depois os espanhóis, só até
caber abaixo de 100 MB. Aligeirar um país remove categorias e
créditos e corta os resumos a 90 caracteres nos programas
desse país. Se depois de italianos, franceses e espanhóis o
ficheiro continuar acima do limite, o aligeiramento continua
pelos restantes países por ordem decrescente de programas,
com portugueses e brasileiros sempre completos, até caber
abaixo de 100 MB. Se a primeira passagem não chegar, uma
segunda passagem nos mesmos países corta os resumos a 45
caracteres e retira sub-título e número de episódio nesses
países. Se mesmo assim passar de 100 MB, o EPG
único não publica e o ficheiro bom anterior fica.

## FIFA+

O canal FIFA+ de Portugal traz títulos e resumos em português
da fonte Rakuten Portugal, com os identificadores FIFAPlus.uk
e fifa-plus-pt-new para casar com as listas M3UPT e Rakuten. Os
canais FIFA+ dos outros países trazem títulos em inglês com o
jogo no título e resumo específico do jogo, por enxerto da
fonte Samsung TV Plus por episódio e hora, com subtítulo,
número de episódio e categoria da fonte Pluto TV. Nos
programas FIFA+ ficam só os elementos com uso no TiviMate:
title, sub-title, desc, category, episode-num, date e rating.
O icon do canal fica.

## Rádios portuguesas

As rádios portuguesas da lista M3UPT entram no EPG único
pela etapa final/radios_pt.py, com nomes de exibição
exactos da lista. As grelhas reais vêm das fontes oficiais:
JSON EPG da RTP para as rádios RTP, grelha dos sítios do
grupo Renascença para RFM, Renascença e Mega Hits, páginas
de programas Bauer para Comercial, M80, Cidade FM, Smooth
FM e Amália, e páginas de programação dos sítios das
restantes estações. Antena 1, Antena 2 e Antena 3 mantêm a
grelha real das operadoras perante falha do JSON da RTP. As
rádios sem grelha real recebem blocos hora a hora com o
título «A ouvir a rádio», com cobertura de 7 dias. Rádios
com grelha real levam o logótipo oficial colorido da
estação, guardado em logos/original e registado no
manifesto; rádios só com blocos genéricos ficam sem
logótipo. O estado por rádio, com a fonte usada ou a
ausência de grelha no sítio oficial, fica em
automation/radios-estado.json. Nos programas de rádio ficam
só title, desc e category.

## Grelhas próprias M3UPT

Canais M3UPT sem programas nas fontes de guia recebem os
programas semanais publicados pela fonte oficial do próprio
canal, registados com prova em `grelhas_proprias` de
`m3upt/lista-confirmada.json` e de `m3upt-pt/mapeamento.json`.
Só entram horários publicados pela fonte, convertidos para
UTC pelo fuso registado, sem datas inventadas. Os mesmos
programas entram no ficheiro de operadora M3UPT e no EPG
único. No EPG único o canal leva o logótipo branco guardado
em `logos/vodafone/`; no ficheiro M3UPT mantém o logótipo a
cores do pacote `logos/m3upt/`. Canal registado: Assim é
Portugal (`AssimePortugal.pt`), domingo às 14h, segunda às
22h e quinta às 17h de America/Sao_Paulo, 60 minutos cada,
da página oficial do programa, com blocos horários
«🎵🎶 A melhor música de Portugal 🎶🎵» nas restantes horas,
por excepção expressa registada.

## RTP Mundo

O canal RTP Mundo mantém o identificador e o nome de
exibição actuais, RTP.Internacional.pt e «RTP Mundo», e o
logótipo branco guardado em
logos/vodafone/RTP.Internacional.pt.png. Mudam só os
programas: a grelha vem do JSON oficial da RTP (canal 5,
região de Lisboa) convertida para XMLTV pela etapa
final/rtp_mundo.py. Nos programas ficam só os elementos com
uso no TiviMate: title, sub-title, desc, category,
episode-num, date e rating, sem imagem de programa.

## Operadoras a cores dos outros países

Regras registadas na automação publicada neste repositório e
neste README. Operadoras: Sky UK
(`sky-uk`), Virgin Media (`virgin-media`), Movistar Plus+
(`movistar`), Orange TV ES (`orange-es`), Canal+ (`canal-plus`),
Orange FR (`orange-fr`), Sky Italia (`sky-it`), TIMvision
(`timvision`), Bell (`bell`), Rogers (`rogers`), DirecTV
(`directv`) e Xfinity (`xfinity`). Ficheiros
`epg-<operadora>.<país>.xml.gz` e logótipos em `logos/<operadora>/`.

- Cada operadora tem grelha própria datada, logótipos a cores em
  `logos/<operadora>` e ficheiro `epg-<operadora>.<país>.xml.gz`
  completo (resumos completos sem corte, categorias e créditos
  onde a fonte os traz). Operadora sem fonte datada fica
  registada com razão, sem ficheiro inventado. Canal sem
  programas datados fica fora, com razão registada.
- Nomes de exibição só com o nome do canal: sem nome de operadora
  e sem HD, SD ou UHD final. Identificadores mantidos da grelha.
  Canais regionais com a região no nome. Canais +1/+24 com o
  sufixo no nome. Nomes duplicados resolvidos pela grelha (Sky
  Sport 251-259).
- Logótipos: oficiais a cores do próprio canal, nunca de outra
  operadora, nunca brancos Vodafone nas operadoras a cores. Cada
  operadora guarda o seu ficheiro mesmo repetido, sem partilha
  forçada entre operadoras. PNG transparente 512x512 com
  transparência incluída (tamanhos dizem-se sempre com a
  transparência incluída), margem mínima de 12px em todos os
  lados, proporções intactas sem esticar nem esmagar, sem
  logótipo cortado. Sem letras HD no desenho quando existe
  variante sem HD. Marca oficial genuinamente monocromática fica
  registada como tal com fonte. Logótipo sem cor encontrado
  mantém-se com razão registada, sem desenho inventado.
- Programas: zero canais sem programas no ficheiro final, zero
  sobreposições, zero duração zero (stop inválido reparado com
  stop = início + 30min só em erro isolado; programas de
  substituição com mais de 48h cortados no fim da janela).
  Janela de 8 dias a partir do dia da execução. Dia sem fonte
  datada registado com a mensagem exacta da fonte.
- Fontes e recusas registadas por operadora com mensagens
  exactas (canalplus.com 401/timeout/403 Akamai,
  chaines-tv.orange.fr socket hang up/451, guidatv.sky.it túnel
  403), máximo 3 tentativas por lote, guia anterior reposta em
  falha.
- Publicação: verificação pelo blob e leitura pública de cada
  ficheiro, ficheiro reprovado mantém o publicado anterior,
  guarda de ícones com todos os pacotes, `last-run.json` com o
  registo. Tamanhos de logótipos sempre com transparência
  incluída.
- EPG único: as entradas por operadora dos países novos seguem
  as mesmas regras das portuguesas e brasileiras (entrada
  predefinida branca, entradas de operadora a cores com
  identificador técnico distinto, nomes de exibição sem
  operadora). A forma das entradas novas é completa: sem
  cortes de resumos, sem retirar créditos nem categorias em
  nenhum país, com aligeiramento só perante excesso de
  100 MB na ordem italianos, franceses, espanhóis e, se
  necessário, restantes países por ordem decrescente de
  programas, com portugueses e brasileiros sempre
  completos. Decisão
  registada: as entradas base de todos os países são
  as brancas, com os desenhos white-logos existentes e sem
  alterações; as entradas de operadora a cores são
  adicionais, com identificadores próprios, sem dependência
  de operadora predefinida.

Fontes de programas por operadora: recolha fresca do sítio da
operadora onde acessível (sky.com, virgintvgo.virginmedia.com,
movistarplus.es, orangetv.orange.es, canalplus.com com até 3
tentativas por lote, directv.com), com reposição da guia
anterior em falha. Onde o sítio recusa (chaines-tv.orange.fr
451/socket hang up, guidatv.sky.it túnel 403, canalplus.com
401/403 Akamai intermitente), programas datados dos mesmos
canais a partir da versão completa reconstruída dessa execução
(pool), com a fonte registada por canal em
`automation/operadoras/<operadora>-fontes.json`. Bell, Rogers e
Xfinity cortados do pool reconstruído com mapeamento por nome,
como a DIGI e o Brasil. TIMvision pela lista de canais registada
(Wikipédia italiana/TIM) com programas do pool.

## Regras de logótipos por operadora

Regras registadas. A automação aplica-as sem as reabrir:

- O EPG principal é um ficheiro único, `epg.xml.gz`. Não existe
  ficheiro `epg-cores.xml.gz` separado.
- Cada canal tem uma entrada predefinida com logótipo branco e
  identificador base. Em Portugal a predefinição é a Vodafone
  branca; no Brasil a predefinição é a Vivo, com os brancos do
  EPG único brasileiro nas versões brancas e monocromáticas da
  Vivo, na pasta `logos/vivo-branco`. Nos restantes países a
  entrada base fica com o logótipo branco no estilo Vodafone,
  na pasta `logos/white-logos`, com os desenhos existentes e
  sem alterações. Entrada base fora de Portugal nunca
  referencia a pasta `logos/vodafone` nem pasta a cores; a
  verificação de publicação reprova entrada base sem logótipo
  branco em `logos/white-logos` ou `logos/pluto-branco`.
- A predefinida tem prioridade de programação: a Vodafone manda
  nos canais portugueses e a Vivo nos brasileiros. As outras
  operadoras preenchem apenas canais e programas em falta na
  predefinida, sem apagar operadoras: todas coexistem.
- Cada operadora tem entradas próprias por canal, com
  identificador técnico `canal.operadora.pt` ou
  `canal.operadora.br`, programação da própria operadora e
  logótipo a cores próprio da pasta da operadora.
- O nome de exibição fica só com o nome do canal, sem nome de
  operadora, em todas as entradas. A distinção de operadora fica
  apenas no identificador técnico do canal e no nome do ficheiro
  de logótipo na pasta da operadora.
- As entradas Vodafone mantêm os logótipos brancos actuais,
  intactos, sem substituição. As entradas Pluto TV mantêm os
  logótipos brancos corrigidos sem marca Pluto TV, intactos.
- A NOS e a DIGI mantêm os logótipos a cores corrigidos, nas
  pastas `logos/nos` e `logos/digi`. Claro, Oi e Sky Brasil têm
  logótipos a cores próprios nas pastas `logos/claro`,
  `logos/oi` e `logos/sky`.
- Nunca trocar logótipos entre operadoras diferentes: um logótipo
  Sky não entra numa entrada Claro, e o mesmo vale para todos os
  pares de operadoras.
- Os ficheiros repetidos na DIGI e na NOS ficam: cada operadora
  guarda o seu logótipo original próprio na sua pasta, mesmo
  repetido face à outra operadora. A deduplicação nunca apaga um
  ficheiro por existir igual noutra pasta de operadora.
- A programação de cada operadora fica intacta nos ficheiros
  separados `epg-vodafone.pt.xml.gz`, `epg-nos.pt.xml.gz`,
  `epg-digi.pt.xml.gz`, `epg-vivo.br.xml.gz`, `epg-claro.br.xml.gz`,
  `epg-oi.br.xml.gz` e `epg-sky.br.xml.gz`. As regras do EPG único não
  mudam horários, títulos nem programas desses ficheiros.
- A etapa `final/entradas_operadoras.py` aplica estas regras ao
  `epg.xml.gz` depois dos portugueses completos, com a versão
  branca guardada como reserva local da execução e contagens de
  entradas e de canais por fonte prioritária no relatório.

## Regras Pluto TV: pastas e EPG a cores

Regras registadas. A automação aplica-as sem as reabrir:

- Existem duas pastas de logótipos Pluto TV no repositório:
  `logos/pluto-branco`, com os logótipos Pluto TV brancos
  corrigidos actuais, sem marca Pluto TV, um ficheiro por canal
  Pluto; e `logos/pluto-cores`, com os logótipos oficiais a cores
  dos mesmos canais, sem marca Pluto TV no desenho.
- Nas duas pastas valem as regras registadas: nenhum logótipo
  cortado, margem mínima de 12 píxeis em tela de 512 por 512,
  caixa útil até 488 píxeis, transparência nos quatro cantos e
  nos meios das letras e das formas onde o desenho tem
  transparência, letras inteiras sem partes roídas e acentos
  correctos, incluindo ã, á, é, ñ, ç, o, a, i, e, c, q e p.
- O EPG separado `epg-pluto.xml.gz` e o EPG único `epg.xml.gz`
  mantêm os logótipos brancos, sem mudança dos endereços actuais.
  Os brancos actuais nunca são substituídos por esta etapa.
- Existe um segundo EPG separado só Pluto TV,
  `epg-plutotv-cores.xml.gz`, com tudo incluído (resumos
  completos, categorias e créditos) e ícones a apontar para
  `logos/pluto-cores`, como os ficheiros das operadoras têm os
  seus logótipos a cores. O nome do ficheiro é
  `epg-plutotv-cores.xml.gz`, sem hífen entre pluto e tv.
- A etapa `final/build_pluto_pastas.py` corre depois da etapa
  `pluto-separado`: copia os brancos corrigidos do pacote
  vodafone para `logos/pluto-branco`, mantém os a cores de
  `logos/pluto-cores` e busca o `colorLogoPNG` oficial à API
  Pluto para canais novos sem ficheiro, enquadrado nas regras
  acima. Canal sem logótipo oficial na API Pluto fica registado
  em falta nas estatísticas da etapa e bloqueia a publicação do
  `epg-plutotv-cores.xml.gz` nessa execução, sem substituir os
  brancos.
- A verificação final conta canais e ficheiros nas duas pastas,
  exige zero ícones em falta face aos canais Pluto do EPG, zero
  palavras Pluto no desenho por OCR e zero problemas de margem,
  cantos e tamanho, com folhas de verificação em fundo escuro e
  claro guardadas no relatório do trabalho.
- Nomes de exibição Pluto com o nome do canal, sem marca Pluto
  TV e sem nomes vazios: perante nome vazio ou igual ao
  identificador, o nome restaura-se da guia Pluto ou deriva do
  identificador do canal. A marca sai em todas as formas, no
  início, no meio e no fim do nome, com ou sem by: Pluto TV
  Travel, Travel Pluto, Travel Pluto TV e Travel by Pluto TV
  ficam Travel. Referências de ícone Pluto com nomes
  de ficheiro de canais e código do país nas pastas
  `logos/pluto-branco` e `logos/pluto-cores`, sem
  identificadores internos hexadecimais, sem alteração dos
  desenhos guardados. A verificação reprova nomes Pluto vazios,
  ícones com identificador interno e ícones fora da pasta do
  ficheiro.

## Regras de segurança

- Recolha falhada de uma fonte repõe a guia anterior dessa fonte e
  regista a falha. Os canais dessa fonte mantêm os programas bons
  anteriores dentro da janela.
- Ficheiro candidato com zero canais, zero programas, canais sem
  programas, sobreposições, queda de canais superior a 20% ou ícones
  sem ficheiro não substitui o ficheiro publicado.
- Cada execução grava `automation/last-run.json` com contagens,
  SHA256, blob Git de cada ficheiro, recolhas e falhas.

## Estrutura

- `run_daily.py`: orquestrador da construção diária.
- `verify_epg.py`: verificação de contagens, sobreposições e ícones.
- `final/`: recolhas, construção do EPG único, pós-processamento
  com junção M3UPT, logótipos do EPG único, entradas por
  operadora em `entradas_operadoras.py`, Pluto TV separado em
  `build_pluto_separado.py` e pastas Pluto branco e cores em
  `build_pluto_pastas.py`, com nomes Pluto em `pluto_nomes.py`.
- `operadoras/`: construção dos dezanove ficheiros de operadora
  e dos pacotes de logótipos. Inclui `build_operadoras.py`
  (Vodafone, NOS e DIGI), `build_operadoras_br2.py` (Vivo, Claro,
  Oi e Sky Brasil), `build_operadoras_paises.py` (doze
  operadoras a cores dos outros países, grelhas em
  `grelhas-paises/`), `enriquecer_operadoras.py` (resumos
  completos, categorias e créditos das 19 operadoras),
  `pacotes_logos.py` (logótipos guardados nas pastas públicas;
  só cria logótipo para canal novo sem ficheiro),
  `dedup_pacotes.py` (deduplicação só dentro de cada pacote;
  repetidos entre operadoras ficam) e
  `garantir_icones_vodafone.py`. Os logótipos criados ficam em
  caixa de 488 píxeis em tela de 512, margem de 12, centrados,
  no enquadramento dos originais Vodafone.
- `m3upt/`: junção dos canais M3UPT aprovados e logótipos deles.
- `logos-resolver/`: resolução de logótipos oficiais por canal.
- `iptv-org-overlay/`: ficheiros de canais personalizados sobre o
  iptv-org/epg clonado na revisão fixada no fluxo, incluindo as
  grelhas `op-<operadora>.channels.xml` das recolhas por
  operadora dos países novos.
- `data/`: manifesto de logótipos do EPG único.

## Horário

O GitHub agenda em UTC. O fluxo agenda 04:50 e 05:50 UTC e deixa
passar apenas a execução que cai nas 05h de Lisboa: 05:50 UTC no
Inverno e 04:50 UTC no Verão. A hora de Lisboa fica às 05h50 todo o
ano.
