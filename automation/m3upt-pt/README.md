# EPG M3UPT corrigido

Guia XMLTV com os canais de televisão do grupo TV da lista M3UPT,
com identificadores iguais aos tvg-id da lista, nomes de exibição sem
HD, SD, UHD ou 4K final e logótipos a cores do pacote `logos/m3upt/`,
e com as rádios portuguesas do grupo Rádios da mesma lista, com a
produção da etapa `radios-pt` do EPG único: grelha real das fontes
oficiais onde existe, blocos hora a hora «A ouvir a rádio» sem
logótipo nas restantes e logótipos oficiais coloridos guardados em
`logos/original/` nas rádios com grelha real. As Antena 1, 2 e 3
tomam os programas das operadoras do EPG único publicado perante
falha da fonte da RTP. Três rádios não portuguesas ficam fora.

Endereço estável para o leitor de IPTV:

https://raw.githubusercontent.com/riverpso/epg/main/epg-m3upt.pt.xml.gz

Construção: `construir_epg_m3upt.py` lê a lista e o guia M3UPT frescos,
junta os programas das fontes registadas em `mapeamento.json` para os
canais sem guia e para os canais do guia sem programas e completa
resumos em falta com correspondência provada por título e sobreposição
de horário. Canais sem programas das fontes com grelha própria
registada em `grelhas_proprias` do mapeamento recebem os programas
semanais publicados pela fonte oficial do canal, com o logótipo a
cores do pacote `logos/m3upt/` sem troca. Sem programas inventados
e sem sobreposições por canal.

Regeneração diária pelo fluxo `.github/workflows/epg-m3upt.yml`, depois
da actualização diária do EPG principal. Perante falha de construção ou
queda de cobertura acima de 40 por cento face à versão anterior, a
versão anterior fica intacta e nada é publicado.

Os logótipos do pacote `logos/m3upt/` são estáticos. Um canal novo na
lista M3UPT sem logótipo no pacote usa o logótipo da própria lista até
o pacote ser actualizado.
