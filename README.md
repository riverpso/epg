# EPG

Guia electrónico de programação em formato XMLTV, actualizado todos os dias.

Países incluídos: Portugal, Reino Unido, Estados Unidos, Espanha, Brasil, França, Itália e Canadá.

Endereço estável para o leitor de IPTV:

https://raw.githubusercontent.com/riverpso/epg/main/epg.xml.gz

O ficheiro inclui canais, logótipos, resumos e categorias quando as fontes os fornecem.

## Ficheiros

23 ficheiros publicados todos os dias: `epg.xml.gz` (EPG único),
`epg-pluto.xml.gz` (só Pluto TV), `epg-plutotv-cores.xml.gz`
(Pluto TV a cores) e 20 ficheiros de operadora:
`epg-vodafone.xml.gz`, `epg-nos.xml.gz`, `epg-digi.xml.gz`,
`epg-vivo.xml.gz`, `epg-claro.xml.gz`, `epg-oi.xml.gz`,
`epg-sky.xml.gz`, `epg-mi-tv.xml.gz`, `epg-sky-uk.xml.gz`, `epg-virgin-media.xml.gz`,
`epg-movistar.xml.gz`, `epg-orange-es.xml.gz`,
`epg-canal-plus.xml.gz`, `epg-orange-fr.xml.gz`,
`epg-sky-it.xml.gz`, `epg-timvision.xml.gz`, `epg-bell.xml.gz`,
`epg-rogers.xml.gz`, `epg-directv.xml.gz` e
`epg-xfinity.xml.gz`. Logótipos em `logos/<operadora>/`. A
automação diária está em `automation/` e corre no GitHub
Actions às 05h50 de Lisboa.

## EPG único completo

Por regra, o EPG único leva
categorias, créditos e resumos completos em todos os países, sem
forma leve fora de Portugal. O limite por ficheiro do GitHub pela
via git é 100 MB, com guarda de 95 MB. Se o ficheiro passar da
guarda, o aligeiramento faz-se por esta ordem: primeiro os canais italianos, depois os franceses e
depois os espanhóis, só até caber abaixo de 100 MB. Aligeirar um
país remove categorias e créditos e corta os resumos a 90
caracteres nos programas desse país. Se mesmo assim passar de
100 MB, o EPG único não publica e o ficheiro bom anterior fica.
Este registo convive com os portugueses completos
(completos só nos canais .pt, forma leve nos
restantes): a tensão entre os dois registos fica assinalada
para decisão, sem apagar nenhum deles.

## mi.tv Brasil

Ficheiro `epg-mi-tv.xml.gz` com canais brasileiros do guia
mi.tv Brasil que as grelhas Vivo, Claro, Oi e Sky não têm.
Variantes regionais só do Rio de Janeiro cidade e de São
Paulo; afiliadas de outras cidades e regiões ficam fora.
Canais nacionais únicos sem variante regional mantêm-se.
Entradas sem programas datados e entradas extintas ficam
fora. Nomes de exibição sem HD, SD, UHD nem 4K finais e sem
marcas fora do nome do canal; identificadores técnicos
mantidos. Logótipos oficiais a cores em `logos/mi-tv`, PNG
transparente 512x512 com transparência incluída, sem letras
HD no desenho. Variantes regionais do Rio e de São Paulo
nas versões HD da fonte, excepto SBT e Record nas versões
SD; TV Brasil São Paulo fica na SD por a entrada HD não
trazer grelha. A construção diária está em
`automation/operadoras/build_mi_tv.py`.

## Operadoras a cores dos outros países

Regras registadas
na automação publicada neste repositório e neste README, com
leitura de volta do repositório como prova. Operadoras: Sky UK
(`sky-uk`), Virgin Media (`virgin-media`), Movistar Plus+
(`movistar`), Orange TV ES (`orange-es`), Canal+ (`canal-plus`),
Orange FR (`orange-fr`), Sky Italia (`sky-it`), TIMvision
(`timvision`), Bell (`bell`), Rogers (`rogers`), DirecTV
(`directv`) e Xfinity (`xfinity`). Ficheiros
`epg-<operadora>.xml.gz` e logótipos em `logos/<operadora>/`.

- Cada operadora tem grelha própria datada, logótipos a cores em
  `logos/<operadora>` e ficheiro `epg-<operadora>.xml.gz`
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
  operadora). Decisão registada: as entradas base de todos os
  países são as brancas, com os desenhos white-logos
  existentes e sem alterações; as entradas de operadora a
  cores são adicionais, com identificadores próprios, sem
  dependência de operadora predefinida. A forma das entradas
  novas é completa: sem cortes de resumos, sem retirar
  créditos nem categorias em nenhum país. O mecanismo
  genérico está escrito em
  `automation/final/entradas_operadoras.py`.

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

## Regras de logótipos por operadora no EPG único

Regras que a automação aplica sem as reabrir:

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
  identificador técnico distinto, programação da própria
  operadora e logótipo a cores próprio da pasta da operadora.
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
- Nunca trocar logótipos entre operadoras diferentes: um
  logótipo Sky não entra numa entrada Claro, e o mesmo vale para
  todos os pares de operadoras.
- Os ficheiros repetidos na DIGI e na NOS ficam: cada operadora
  guarda o seu logótipo original próprio na sua pasta, mesmo
  repetido face à outra operadora. A deduplicação nunca apaga um
  ficheiro por existir igual noutra pasta de operadora e é só
  dentro de cada pacote.
- A programação de cada operadora fica intacta nos ficheiros
  separados de operadora. As regras do EPG único não mudam
  horários, títulos nem programas desses ficheiros.
- A etapa `final/entradas_operadoras.py` aplica estas regras ao
  `epg.xml.gz`, com a versão branca guardada como reserva local
  da execução e contagens de entradas e de canais por fonte
  prioritária no relatório.
