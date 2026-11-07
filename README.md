# Topografia — base de dados topográficos para estradas (FreeCAD)

Módulo da **Fase 1** do plano de extensão do FreeCAD a projectos de estradas
(Civil 3D como referência funcional). Implementa o que a auditoria da Fase 0
mostrou não existir nem no núcleo, nem no Road Workbench, nem no CorridorRoad:
levantamento codificado disperso com breaklines e CSV pt-PT.

## Componentes

| Ficheiro | Papel |
|---|---|
| `freecad/topografia/csv_io.py` | Importador CSV/TXT: detecção automática de delimitador (`;` `,` tab `|`) e decimal (`,`/`.`), cabeçalhos PT/EN (`ponto;codigo;X;Y;cota`, `point,code,easting,northing,elevation`, …), mapeamento forçado por índices, **linhas rejeitadas com nº e motivo (zero perda silenciosa)**, utf-8-sig/latin-1 |
| `freecad/topografia/chaves.py` | Chaves de descrição (Description Keys): padrão → grupo/cor/breakline (`EP*` casa `EP`, `EP2`, …) |
| `freecad/topografia/triangulacao.py` | Delaunay (scipy) de pontos dispersos + **breaklines impostas**: atracamento de vértices colineares, densificação adaptativa, recuperação de arestas por flips, **resolução de cruzamentos por prioridade**, filtro opcional de aresta máxima com isenções por prioridade |
| `freecad/topografia/objetos/levantamento.py` | Objecto `Points::FeaturePython`: `Model` com pontos absolutos (E,N,cota)+número+código(+prioridade opcional); geometria LOCAL; origem absoluta em `Geolocalizacao` |
| `freecad/topografia/objetos/ponto.py` | Objecto `Part::FeaturePython` **por ponto**, aninhado na árvore dentro da pasta **"Points"** (um `Topografia::GrupoPontos` por levantamento — Show/Hide aplica-se ao conjunto): espelha a entrada do `Model` com `Numero`, `Codigo`, `E`/`N`, `Z`/cota, `Prioridade` e `Corte` (bool corte/aterro) editáveis no editor de propriedades; **Internal Name e Label = `Codigo_Numero`** (o tipo identifica-se directamente na árvore); selecção bidirecional desenho↔árvore; `Del` remove o ponto do levantamento; `PontosAlterados` no Levantamento sinaliza alterações e alerta para a reconstrução das TINs |
| `freecad/topografia/objetos/tin.py` | Objecto `Mesh::FeaturePython`: breaklines automáticas por código **ou desenhadas** (`Breaklines`), `ModeloTIN` persistível (vértices/triângulos absolutos) para handoff (p.ex. CorridorRoad), máscara/prioridade de triângulos por centroide, **`IgnorarCorte`** (recalcular sem os pontos `Corte=True`) |
| `freecad/topografia/objetos/polilinha.py` | Objecto `Part::FeaturePython` **por polilinha** (item próprio na árvore, dentro da pasta **"Polylines"** do Levantamento): linhas entre pontos e **arcos de 3 pontos** (vértice de passagem), referências estáveis `(levantamento, chave, v\|m)` que sobrevivem à regeneração dos pontos; paramétrico (a cota dos pontos move o traço); **`LinhaDeCorte`** classifica os seus pontos como corte; `MaquinaPolilinha` implementa o protocolo de captação (normal · arco armado · arco pendente) |
| `freecad/topografia/objetos/breaklines.py` | Objecto `Part::FeaturePython` com as breaklines desenhadas: polilinhas por referências estáveis `(levantamento, chave)`, `MapaArestas` para a selecção de segmentos (R4), edição em lote (apagar/dividir, prioridade, activa) |
| `freecad/topografia/objetos/curvas.py` | Objecto `Part::FeaturePython`: curvas de nível paramétricas (intervalo principal/intercalar), regeneram ao recomputar |
| `freecad/topografia/perfis.py` | Motor puro dos perfis (R8): arco de 3 pontos analítico (o mesmo do `Part.Arc`, validado por cross-check), estações globais ao longo do traçado e amostragem baricêntrica da TIN com **índice espacial por grelha** (mesma matemática do `interp_z`, O(1) por consulta) |
| `freecad/topografia/perfil_dados.py` | Modelo de apresentação do perfil (puro): segmentos Δs/Δz/i%/1:n/L com casos-limite tratados (Δs=0 fundido, falhas, platôs), formatadores (`PK 0+050`, `−2.50%`, `1:40`) e pontos notáveis (início/fim/extremos locais, lados alternados) |
| `freecad/topografia/objetos/perfil.py` | Objecto `Part::FeaturePython`: **perfil longitudinal do terreno** ao longo de uma `Polilinha` sobre a `TIN` — amostra a cota por estação (intervalo configurável), `Pontos` absolutos persistidos, polilinha 3D partida nas falhas (estações fora da superfície, contadas em `Estatisticas`) |
| `freecad/topografia/objetos/vista_perfil.py` | Objecto `Part::FeaturePython`: **folha do perfil** em plano X-Z isolado — escala 1:N com exagero ×k, moldura, grelha de estações/cotas (com cap de densidade) e etiquetas Draft idempotentes em notação quilométrica |

## Convenções

- **Coordenadas**: `Model` em absolutas (UTM, metros); geometria em LOCAL
  (absoluto − `Geolocalizacao.Base`) — mitiga o kernel Mesh em float com
  coordenadas grandes (auditado na Fase 0).
- **Breaklines por código**: os pontos de um código, ordenados por número de
  ponto, formam UMA polilinha (prática de levantamento sequencial). Use
  códigos distintos por linha (`LE_E`/`LE_D`, não `LE` para ambas as margens).
- **Breaklines desenhadas** (R2–R5): polilinhas por selecção sequencial de
  pontos no desenho; referenciam os pontos por chave estável do `Model`
  (sobrevivem a reordenações/edições; ponto apagado = vértice omitido).
- **Prioridades (0–9, R7)**: breakline — ordena a imposição e decide a cota
  do vértice de partilha nos cruzamentos (a de prioridade mais alta manda;
  trocar prioridades e recomputar muda a malha); ponto — prioridade ≥ 5
  isenta os triângulos incidentes do filtro de aresta máxima e ganha o
  desempate de vértices coincidentes; triângulo — prioridade > 0 isenta-o
  do mesmo filtro; apagar triângulo = máscara por centroide (3 casas),
  com aviso quando a malha regenera sem correspondência.
- **Atribuição**: LGPL-2.1-or-later (compatível com o núcleo do FreeCAD).

## Autoria e fluxo de contribuição

O código foi desenvolvido com assistência de IA sob revisão humana; commits
têm mensagens em inglês, e pushes/PRs/publicações são feitos apenas pelo
mantenedor — ver [CONTRIBUTING.md](CONTRIBUTING.md).

## LandXML (saída)

`freecad/topografia/landxml_export.py` escreve LandXML 1.2 com a TIN em
coordenadas ABSOLUTAS (`<Surfaces><Surface><Definition surfType="TIN">`) e os
pontos do levantamento com o código no `desc` (`<CgPoints>`, equivalente
funcional dos Point Groups). O formato é validado por round-trip contra o
importador LandXML do CorridorRoad (`scan_landxml_root` → `sample_xy` idêntico).

## Instalação

Instalação pelo Addon Manager (quando registado no catálogo), por `git clone` de
https://github.com/melroleandro-solidreturn/freecad-topografia para `~/.local/share/FreeCAD/<versão>/Mod/Topografia`, ou ligação simbólica do directório
para `~/.local/share/FreeCAD/<versão>/Mod/Topografia`. O `Init.py` faz o
bootstrap do namespace `freecad.topografia` e é seguro em consola
(FreeCADCmd); o `InitGui.py` regista o workbench **Topografia** com os
comandos: Import survey (CSV), Create terrain TIN, Contour lines,
Terrain profile, Earthworks e Export LandXML — interface em inglês com catálogo pt-PT
(`freecad/topografia/resources/translations/`). Os comandos principais
abrem painéis de tarefa: o de importação mostra pré-visualização live
com o próprio motor (mapeamento/delimitador/decimal detectados e
sobreponíveis, linhas rejeitadas com motivo ANTES de importar); o de
TIN pré-marca as breaklines pelas chaves de descrição; o de
terraplenagem detecta TIN/alinhamento/perfil por varredura do documento
e exporta CSV e gráfico de mass haul; o export LandXML escreve um
ficheiro por objecto (sem sobreposições na multi-selecção); o de
**Editar pontos** dá uma tabela filtrável do levantamento (edição de
código/coordenadas, apagar, adicionar) que grava sobre o modelo completo
— linhas fora do filtro nunca são tocadas. Cabeçalhos clássicos
`P,N,E,Z,D` são reconhecidos nativamente; `BERMA*`/`LANCIL*` entram como
breaklines pelas chaves de descrição. Novidades de visualização:
**Etiquetas de curvas** (cotas paramétricas nas curvas principais,
idempotentes), **Etiquetas de pontos** (número centrado abaixo, cota à
esquerda justificada à direita e código à direita justificado à
esquerda — **três layers Draft independentes** com toggle próprio e
marcadores; âmbito por códigos) e **Folha de planta (TechDraw)** —
página A3 ISO com vista de topo automática, etiquetas e legenda de
códigos por grupo (PDF exportável; os layers de pontos entram como
vistas Draft).

### Selecção e edição no desenho (R1–R7)

- **Pontos na árvore**: cada ponto do levantamento (importado ou criado no
  painel *Editar pontos*) é um objecto `Ponto` próprio, dentro da pasta
  **"Points"** aninhada sob o `Levantamento` — o toggle de visibilidade
  (Space/árvore) na pasta aplica-se ao conjunto. A nuvem `Points` do pai
  deixa de se ver e os vértices dos filhos são o display. Clicar num
  vértice no 3D selecciona o item na árvore e vice-versa (selecção nativa,
  sem modo activo). Os dados editam-se directamente no editor de
  propriedades (separador Data: `Numero`, `Codigo`, `E`, `N`, `Z`/cota,
  `Prioridade`, `Corte`); cada edição escreve no `Model` e regenera
  kernel/TIN/curvas a jusante. `Del` sobre um ponto remove-o do
  levantamento (a TIN e as curvas seguem); apagar a pasta "Points" não
  apaga dados (o sync recria-a); apagar o `Levantamento` arrasta pasta e
  filhos. O `Model` continua a ser a fonte da verdade: ficheiros antigos
  (sem objectos filho) são reconstruídos ao abrir.
- **Código no cursor** (tooltip on-hover, sempre activo no workbench):
  ao passar o cursor sobre um ponto do levantamento na vista 3D aparece
  um tooltip junto ao rato com `Codigo nº Numero` (`EIXO nº 3`). Sem
  clique e sem objectos temporários — é um *ray casting* silencioso por
  movimento (com corte por bounding box; tolerância automática por
  levantamento, a mesma da captação). Um observador de documentos segue
  o documento activo (mudar de documento reancora o modo) e as edições
  de pontos (importação, edição, remoção reconstruem a cache no
  movimento seguinte); desliga com o workbench.
- **Nomes dos pontos**: Internal Name e Label = `Codigo_Numero` à criação
  (`EIXO_3`, `BERMA_ESQ_10`) — o tipo do ponto identifica-se directamente
  na árvore e os pontos agrupam-se por código na ordenação. O Name do
  FreeCAD é imutável: editar depois o código/número actualiza o **Label**
  (`XPTO_3`), nunca o Name; códigos+números duplicados (p.ex. dois
  levantamentos) são uniquificados automaticamente com sufixo
  (`EIXO_001`), tanto no Name como no Label. Sem código, o número leva o
  prefixo `Ponto` (`Ponto900`). Documentos antigos mantêm os Names
  `Ponto…`; para os regenerar no formato novo, apagar os objectos-ponto e
  recomputar (o sync recria-os, chaves preservadas).
- **Recalcular ignorando pontos de corte**: a árvore do FreeCAD não admite
  botões embutidos por item; a acção equivalente vive no **menu de contexto
  da TIN** (clique-direito → "Ignore cut points (recalculate)", entrada
  marcável) e na **toolbar** ("Recalculate ignoring cut points", activa
  com uma TIN seleccionada). Define `IgnorarCorte` na TIN e recomputa:
  os pontos `Corte=True` saem da triangulação (e das breaklines por
  código; as desenhadas mantêm-se), a estatística regista
  `corte_ignorados=N`, e a propriedade fica persistida — com o toggle
  ligado, editar cortes/cotas reconstrói automaticamente já sem os pontos
  de corte (o alerta `PontosAlterados` cobre o recompute suspenso).
  Desmarcar repõe a superfície com todos os pontos.
- **Desenhar polilinhas** (`T,P`): traço sobre pontos do levantamento com
  **linhas e arcos de 3 pontos**, um objecto próprio por polilinha na
  pasta `Levantamento ▸ Polylines` (toggle de visibilidade ao conjunto,
  `Del` apaga a polilinha, `Descricao` editável, `Estatisticas`
  inspecionável). Protocolo: cliques acrescentam vértices (linhas);
  **tecla A** (ou o botão do painel) arma o próximo conector como arco —
  o clique seguinte é o **ponto de passagem** e o próximo **fecha o
  arco** (one-shot, volta a linhas; A antes do primeiro clique faz do
  primeiro ponto o início do arco); **clicar de novo no 1º ponto**
  (≥3 vértices) ou "Fechar anel" conclui **fechada** (fecho recto);
  **Enter** conclui; **Backspace** cancela o arco em curso/desarma/desfaz
  o último; **ESC** fecha (a cadeia em curso descarta-se, as concluídas
  ficam). Degradões nunca quebram: arco colinear ou ponto de passagem
  órfão caem para linhas (contados em `Estatisticas`), ponto apagado é
  omitido; a polilinha segue as cotas dos pontos (paramétrica).
- **Linha de corte** (propriedade `LinhaDeCorte`, ou clique-direito na
  polilinha → "Cut line"): liga **classifica como corte** todos os pontos
  que a definem (`Corte=True`, com alerta `PontosAlterados` e efeito
  imediato numa TIN com `IgnorarCorte`); desligar ou **apagar** a linha
  desmarca esses pontos, **preservando os partilhados com outras linhas
  de corte** (extremos comuns de cadeias); marcações manuais fora da
  linha ficam intocadas e um ponto definidor desmarcado manualmente é
  reposto no recompute (a classificação deriva da linha). Limitação: a
  desmarcação no delete aplica-se ao `Del` na GUI (delete por consola não
  passa pelo ViewProvider).
- **Alerta de reconstrução** (`PontosAlterados` no Levantamento): True
  quando os pontos ou as suas propriedades mudaram desde a última
  reconstrução — com aviso na consola quando existem TINs que usam o
  levantamento; o `execute` da TIN limpa o flag ao reconstruir a
  superfície. A importação inicial de CSV não conta como alteração.

- **Seleccionar no desenho** (painel de tarefas, `T,S`): três separadores.
  *Pontos* — clique captura o ponto do levantamento mais próximo do raio
  de visão (tolerância configurável, por omissão metade da mediana da
  distância ao vizinho mais próximo); Shift+clique alterna, Backspace
  desfaz; os capturados podem ser **apagados** ou receber **prioridade**
  (0–9). *Segmentos* — clicando nas arestas das breaklines desenhadas
  selecciona-se o segmento ou, em modo "polilinha completa", a polilinha
  inteira; apagar um segmento parte/encurta/abre a polilinha, apagar a
  polilinha remove-a; a tabela define prioridade e estado activa.
  *Triângulos* — clique sobre a malha captura o triângulo (ray casting
  Möller–Trumbore sobre o `ModeloTIN`); os capturados podem ser
  **apagados** (saem da malha e das curvas) ou marcados com
  **prioridade** (isenção do filtro de aresta máxima).
  O *picking* é próprio (ray casting numpy, no referencial DESENHADO —
  locais): os view providers de `Points`/`Mesh` não expõem subelementos
  individuais — mas a captação de pontos também selecciona o objecto
  `Ponto` na árvore, e o clique nativo num vértice-filho funciona sem
  painel activo. (Rastreio da captação no Report View com a variável de
  ambiente `TOPOGRAFIA_DEBUG=1`.)
- **Desenhar breaklines** (`T,B`): modos *segmento* (2 cliques = 1
  segmento) e *polilinha* (cliques sequenciais; Enter conclui; clicar de
  novo no primeiro ponto ou "Fechar anel" fecha); prioridade 0–9 no
  desenho; cada polilinha é gravada de imediato no objecto
  `Breaklines` (vermelho) e fica disponível no painel da TIN.
- **Criar TIN**: além dos códigos, o painel lista os objectos
  `Breaklines` do documento — os marcados entram na malha com a
  prioridade definida.

### Perfil longitudinal do terreno (R8)

- **Terrain profile along polyline** (`T,F`): painel que varre o
  documento por Polilinhas (os alinhamentos) e TINs (o mesmo teste
  `ModeloTIN` da terraplenagem), com pré-selecção pela selecção
  actual, intervalo de amostragem (0,1–500 m, pré-definido 10) e vista
  2D opcional (escala horizontal 1:N e exagero vertical ×k).
- O objecto `Perfil` é paramétrico: liga `Polilinha` e `TIN` por
  links — editar a cota de um ponto do levantamento, a polilinha, os
  parâmetros da TIN ou o intervalo re-amostra no recompute.
  `Pontos` guarda `[{estacao, x, y, z}]` absolutos (`z=None` nas
  falhas); a `Shape` é a polilinha 3D em locais, **partida nas
  falhas** (estações fora da superfície, contadas em `Estatisticas` e
  avisadas na consola). O arco de 3 pontos da polilinha é respeitado
  (o motor reproduz o arco do `Part.Arc`, com cross-check nos testes)
  e uma polilinha fechada é percorrida com o fecho incluído.
- A `VistaPerfil` é a folha de projecto num plano X-Z isolado (mm):
  linha do terreno, moldura, grelha de estações (`PK 0+050`) e cotas,
  **bandas de dados** por estação-mestre (cotas interpoladas,
  distâncias e declive médio `−2.50% · 1:40`, «—» sem dados válidos),
  **escala gráfica** segmentada, **tira de título** (projecto ·
  alinhamento · data · escala H:V) com legenda e a escala indicada no
  canto superior. **Cotas notáveis** (início, fim e extremos locais,
  lados alternados com líder) e **rótulos de declive** rodados com o
  traçado (ângulo visual com exagero, limitados a ±60°) nos segmentos
  ≥ `ComprimentoMinimoRotulo` (20 m por defeito). As etiquetas Draft
  são **idempotentes** (recomputar nunca duplica) e a grelha dobra os
  intervalos acima de 400 linhas (assinado no `Resumo`). A posição da
  folha pergunta-se na criação (campos X/Y/Z pré-definidos ao lado da
  TIN). Apagar o Perfil na árvore arrasta as vistas e as etiquetas;
  por consola (`doc.removeObject`) as vistas ficam vazias e limpam as
  etiquetas no recompute seguinte.
- **Profile sheet (TechDraw)** (com uma vista seleccionada; também no
  menu de contexto): página A3 ISO com a vista de frente do perfil
  (`DrawViewPart`), os rótulos como **anotações nativas posicionadas**
  (mapeamento mundo→página determinístico — o `DrawViewDraft` não
  entrega os textos nesta build, verificado em GUI offscreen), selo
  preenchido (título = projecto, nº de desenho = alinhamento, data,
  escala) e legenda; a página ajusta a escala ao A3 (a folha 3D mantém
  a escala real). Exportação **PDF/SVG vetorial** pela GUI
  (`exporta_pdf`/`exporta_svg` em `gui/folha_perfil.py`). Limitação do
  fallback: os rótulos de declive saem horizontais na página (anotação
  não roda); no 3D ficam rodados com o traçado. A posição da folha
  escolhe-se também **com um clique na vista 3D** («Pick in 3D view»:
  hit na TIN ou no plano Y do valor actual; ESC cancela).

## Testes

Correr dentro do FreeCADCmd (build 26.3-dev deste clone):

```bash
/mnt/hypatia/FreeCAD/build/debug/bin/FreeCADCmd tests/run_all.py
# 287 passed: csv_io, chaves, triangulação (prioridades/cruzamentos),
#             objectos, pontos na árvore (pasta Points, edição, Corte,
#             PontosAlterados, nomes Codigo_Numero, superfície sem pontos
#             de corte, delete, save-reopen), polilinhas (protocolo,
#             arcos, pastas, parametricidade, linha de corte),
#             breaklines desenhadas, TIN R5 (não regressão com
#             snapshot), curvas, terraplenagem, LandXML round-trip,
#             handoff CorridorRoad, painéis da GUI, picking (raio),
#             máscara de triângulos, integração R1→R7, docs antigos,
#             hover do código do ponto (cache, tolerância, gestor),
#             perfis (arco vs Part.Arc, estações, índice espacial ≡
#             interp_z, falhas fora da superfície, parametricidade,
#             folha 2D com bandas/escala gráfica/título, etiquetas
#             idempotentes, notáveis e declives, folha TechDraw com
#             selo e rótulos nativos, posição via cursor, save-reopen)
```

O teste de handoff (`tests/test_prw_handoff.py`) prova que a TIN deste módulo
alimenta directamente o `TinSamplingService` do CorridorRoad via `TINSurface`
— a integração decidida no gate da Fase 0, sem ficheiro intermédio.

## Limitações conhecidas (v0.2.0)

- Um objecto documento por ponto: levantamentos muito grandes (>5000
  pontos, aviso na consola) tornam o ficheiro e a árvore pesados — o
  mesmo trade-off das etiquetas de pontos (3 objectos por ponto).
- O perfil só aceita alinhamentos `Polilinha` do próprio workbench e
  superfícies `TIN` (o `ModeloTIN`); malhas importadas de fora e
  alinhamentos CorridorRoad ficam para iterações seguintes. As bandas
  alinham com as estações-mestre (não por ponto de amostra); não há
  paginação multi-folha para perfis mais largos que o A3 à escala
  escolhida; a exportação PDF/SVG exige a GUI (as vistas TechDraw
  precisam da página aberta em modo offscreen, como a folha de planta).
- Os objectos `Ponto` removidos por consola (`doc.removeObject`) sem
  escrita no `Model` são recriados no próximo recompute do Levantamento
  (o dado nunca se perde); o caminho suportado é o `Del` na GUI ou os
  painéis.

- Os callbacks de evento de Python não consomem o clique: durante a
  captação no viewport o clique também chega à selecção normal (os modos
  limpam-na após processar); limitação idêntica à dos trackers do Draft.
- O tooltip do código no cursor ancora na vista 3D activa no momento em
  que o workbench liga: mudar de documento reancora (observador), mas
  abrir uma segunda vista do mesmo documento não; e se o cursor sair da
  vista exactamente sobre um ponto, o tooltip só desaparece no movimento
  seguinte.
- Apagar triângulos usa máscara por centroide (3 casas): entre
  regenerações da malha a correspondência é aproximada — triângulos
  cuja vizinhança mudou muito podem perder a máscara (aviso na consola).
- Etiquetas de cota só nas curvas principais (uma por nível, no fio mais
  comprido); cores por ponto e estilos por classe de curva são limitações
  do FreeCAD (uma cor por objecto; `Points` sem cor por ponto).
- A folha TechDraw exige a página aberta (double-click) para as vistas
  calcularem em GUI offscreen; com GL real abre normal.
- LandXML de saída cobre superfície e pontos (alinhamentos/perfis ficam para o PRW).
