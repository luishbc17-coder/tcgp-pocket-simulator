# Laboratório de decisões 0.10.0 beta

## Como reproduzir

1. Importe a memória de IA no Laboratório de decisões. A versão do formato da memória permanece 0.9.24. Checkpoints de execução da série 0.9 não podem ser retomados na beta porque os casos mudaram. Termine as etapas antigas na versão de origem.
2. Em **Avaliar posições**, treine e exporte o diagnóstico. O ajuste final usa todas as observações válidas. As métricas vêm apenas das previsões fora do ajuste. Para cada deck pilotado, o teste exclui do treino esse deck em ambos os lados e todas as sementes de teste. Cada partida tem peso total 1, dividido entre seus registros. Empate conta como ausência de vitória.
3. Importe a memória do Montador na mesma sessão para disponibilizar listas de 20 cartas no seletor de treino. Os resultados agregados nunca são convertidos diretamente em rótulos de ações. Cada lista precisa passar pela compilação normal.
4. Para testar o aprendizado adaptativo, escolha pelo menos duas listas de treino e duas inéditas para confirmação. Ative a exploração direcionada e pelo menos uma geração de self-play. Use novas sementes. Guarde a configuração, o relatório e a memória. O processamento local opcional continua disponível via action_cli.py.
5. Compare a candidata com a Estratégica e o perfil campeão. Examine também derrotas por confronto. A meta exige ganho observado de pelo menos 5 pontos percentuais sobre a Estratégica e limites inferiores positivos para ambas as comparações pareadas em cada bateria executada. Uma rodada favorável ainda exige replicação. Não há promoção automática.

## Interpretação

O avaliador usa regressão logística sobre 22 características da posição, incluindo intercepto. A referência de Brier usa a frequência de vitórias no treino de cada divisão. Menor erro de Brier indica melhor previsão. O conjunto observacional é selecionado e contém vários momentos da mesma partida. Esse teste não estima o efeito de mudar uma jogada. Apenas a Posicional usa esses pesos, mediante escolha explícita na comparação.

O modelo de decisões usa cerca de dois terços das sementes para seleção e ajuste com validação cruzada por deck. O terço restante calibra o limite de intervenção com os pesos congelados. A calibração é exploratória. A confirmação usa partidas separadas. Perfis importados podem ter exposição histórica incompleta. Um histórico ausente não garante ineditismo.

A memória admite até 50 mil rótulos de ação e 100 mil observações. O treino dá prioridade a derrotas nos replays e distribui novos casos conforme a cobertura e os efeitos disponíveis. As ações ainda são energia, recuo, apoiadores e táticas. A busca Monte Carlo experimental está descrita abaixo.

## Teste mínimo

Execute na raiz com as dependências instaladas.

    python -m unittest discover -s tests -p test_learning_cycle.py -v

## Comparação da Posicional

No Montador, carregue a memória de IA e uma lista de 20 cartas. Abra **Planejamento · comparar pilotagens no mesmo deck**, prepare a Posicional ou reutilize o avaliador da mesma memória. Inclua a Planejadora e a Posicional na seleção. O relatório mostra o saldo pareado independentemente da ordem das duas. A Posicional permanece fora das buscas automáticas de listas.

A avaliação da posição corrige a nota das sequências de recuo e cura em até 12 pontos. Para energia, a IA pode redirecionar do banco ao ativo se o valor previsto subir pelo menos 0,03, sem sacrificar ataque disponível, dano projetado ou valor do turno seguinte. Ela preserva nocautes previstos e evita repetir a carga se todos os ataques já estiverem pagos. O modelo não identifica qual carta do banco deveria receber energia. Relacionar energia no ativo a vitórias é uma hipótese observacional sujeita a viés.

### Repetição local com adversário estratégico fixo

Cada linha usa 256 partidas por IA contra cada um de três rivais, na ordem Mega Altaria/Greninja, Hoopa/Mega Absol e Suicune/Baxcalibur. As sementes iniciais da interface foram 850000000 e 850100000, respectivamente. A simulação acrescentou 100000 e variou 1000 por rival.

| Lista | Planejadora | Posicional | Mudanças favoráveis / desfavoráveis | Diferença e intervalo aproximado |
|---|---:|---:|---:|---:|
| Glaceon/Suicune | 447/768 | 462/768 | 35 / 20 | +1,95 p.p. [−1,45 a +5,32] |
| Mega Altaria/Greninja | 341/768 | 336/768 | 2 / 7 | −0,65 p.p. [−2,19 a +0,90] |

Sementes novas, com arquétipos presentes na memória. Os resultados não demonstram superioridade nem equivalência. O teste não mede a taxa de vitórias no jogo oficial.

## Especialistas por arquétipo

A família é identificada usando os IDs dos Pokémon evoluídos ou que valem pelo menos dois pontos, mais o conjunto de energias da própria lista. Se a lista não tiver esses Pokémon, usa o conjunto dos Pokémon. Alterações de Treinadores não mudam a família. Esse critério pode agrupar listas que exigem estratégias diferentes, de modo que a confirmação em partidas continua indispensável.

O modelo local parte do modelo geral, regularizado em direção a ele. Um grupo por partida recebe peso controlado pelo efeito da intervenção e pela quantidade de continuações. A reserva de calibração usa as mesmas sementes segregadas do modelo adaptativo. Exige ao menos 40 partidas para ajuste local e 25 para calibração com suporte; compara a precisão nas mesmas decisões e a evidência de intervenções com a geral. Isso é seleção exploratória de modelos, não prova de ganho em jogos completos. Famílias e decisões sem suporte usam os pesos gerais. A Especialista ainda está restrita à comparação de pilotagens e não é promovida automaticamente.

No Montador, abra o comparador de pilotagens e clique em **Treinar Especialistas** após importar a memória. O diagnóstico lista as famílias e os módulos calibrados. Em **Comparar com uma memória anterior**, importe a memória utilizada antes da coleta para manter uma referência congelada. Essa opção permite testar a regressão do modelo geral após novos rótulos. A interface carrega somente os pesos ajustados da referência na sessão adicional.

### Coleta de evidência

O utilitário expert_collect.py usa o motor e o coletor contrafactual auditados. Exemplo de execução fora do Streamlit.

    python expert_collect.py --memory memoria.json.gz --gameplay cards.gameplay.min.json --roster listas.json --seed 910000000 --cases 192 --workers 2 --output memoria_incrementada.json.gz

O JSON de listas tem as chaves decks e rivals, cada uma com listas de objetos com name, cards (ID para quantidade) e energy_types. Cada caso avalia até duas alternativas em quatro continuações; as sementes são reservadas mesmo quando a decisão não gera rótulo útil. O arquivo de saída mantém as observações e acrescenta somente preferências verificadas. Use uma semente nova, sem sobreposição à memória. O limite é 100 mil partidas por execução.

Em duas coletas locais, com 192 e 512 casos por lista, simulei 23.208 partidas em Glaceon/Suicune, Mega Altaria/Greninja, Mega Charizard Y/Entei e Mega Lucario/Lucario contra Hydreigon/Mega Absol, Mega Blaziken/Greninja e Mega Greninja/Suicune. Foram 2.196 casos verificados, 620 sem escolha elegível, zero erros reportados e 877 rótulos úteis novos. A memória passou de 1.516 para 2.393 rótulos, preservando as 100 mil posições. Nenhuma memória privada foi publicada no GitHub.

A calibração selecionou energia e recuo para a família Mega Lucario/Lucario e recuo para Mega Altaria/Greninja. Não selecionou outros módulos.

### Avaliação das novas políticas

A confirmação usou sementes 950000000 + 100000 por deck e três rivais fora da coleta nova (Giratina/Dragonair, Pikachu/Pawmot e Hoopa/Greninja). Na função de benchmark, soma-se 100000 ao bloco de sementes e 1000 por rival. São partidas independentes do ajuste, mas os decks podem ter aparecido na memória histórica.

| Deck | Planejadora original | Planejadora com novos rótulos | Especialista |
|---|---:|---:|---:|
| Glaceon / Suicune | 310/768 | 308/768 | 308/768 |
| Mega Altaria / Greninja | 284/768 | 282/768 | 284/768 |
| Mega Charizard Y / Entei | 399/768 | 382/768 | 382/768 |
| Mega Lucario / Lucario | 440/768 | 441/768 | 442/768 |
| Mega Sceptile / Greninja | não avaliada | 239/384 | 239/384 |
| Mega Lucario / Lycanroc | não avaliada | 221/384 | 221/384 |

Total 10.752 partidas. Os intervalos de confirmação da Especialista contra a Planejadora com novos rótulos incluem zero em todas as listas. As duas listas fora das famílias calibradas reproduziram exatamente os resultados gerais. No conjunto de quatro listas, o aprendizado geral caiu de 1.433 para 1.413 vitórias, e a Especialista chegou a 1.416. Isso mostra que adicionar rótulos e aumentar a cobertura não garantem ganho de jogo. A candidata continua experimental; antes de substituir a referência, é necessário melhorar a qualidade de ações e validar com novas sementes e listas.


## Planejamento Monte Carlo experimental

No Montador, abra a comparação de pilotagens, escolha a referência geral (atual
ou importada de uma memória anterior) e prepare Monte Carlo com a memória
cumulativa de IA. Compare a candidata com a mesma referência. A política é
congelada e independente da seleção automática de decks.

O piloto examina uma alternativa plausível de energia ou recuo protegida pelos
critérios táticos da Planejadora, em até duas buscas por partida. Cada busca
compara seis cenários com o mesmo sorteio para ambas as ações. A busca usa até
80 listas distintas compatíveis da memória para reconstruir as zonas ocultas
condicionadas às cartas visíveis e tamanhos das zonas. Não lê a identidade das
cartas ocultas reais nem a ordem de compra ou o estado do gerador de moedas real.
A energia configurada do adversário é conhecida no simulador. A hipótese não
modela a posteriori exata, nem efeitos que revelam a ordem das próprias compras.
Sem hipótese compatível, com cenário inválido ou sem ganho consistente, mantém
a escolha original.

O restante do turno corrente é aproximado (energia ou recuo, possível recuo
simples e ataque, sem novos Treinadores intermediários). Depois são executados
dois turnos completos com a IA estratégica e o motor auditado. O valor final é
vitória, empate, derrota ou avaliação posicional congelada. O limiar de +0,12
de valor médio, quatro de seis deltas superiores a 0,02 e no máximo um inferior
a −0,02 é heurístico, não uma probabilidade de vitória validada. Busca
restrita por amostras, não uma árvore Monte Carlo completa.

### Confirmação local

Referência: Planejadora da memória anterior à coleta dos especialistas.
Hipóteses: memória cumulativa após a coleta dos especialistas; avaliador
posicional congelado da memória anterior. Seis adversários fixos em ordem:
Hoopa/Mega Absol, Mega Altaria/Greninja, Suicune/Baxcalibur, Giratina/Dragonair,
Pikachu/Pawmot e Hoopa/Greninja. Adversário com política estratégica original.
Sementes iniciais 980000000 e 990000000, acrescidas de 10000 por deck e 1000
por rival, na ordem da tabela. A primeira rodada usa 128 partidas por política
e rival; a repetição usa 256. As sementes são iguais entre as duas políticas e
distintas entre rodadas. Intervalos aproximados de discordância pareada,
ajustados para cinco comparações (quatro decks e total).

| Deck | Referência 1 | Monte Carlo 1 | Referência 2 | Monte Carlo 2 | Δ p.p. na repetição |
|---|---:|---:|---:|---:|---:|
| Glaceon / Suicune | 353/768 | 369/768 | 740/1536 | 774/1536 | +2,21 |
| Mega Altaria / Greninja | 300/768 | 306/768 | 620/1536 | 621/1536 | +0,07 |
| Mega Charizard Y / Entei | 392/768 | 394/768 | 847/1536 | 854/1536 | +0,46 |
| Mega Lucario / Lucario | 468/768 | 472/768 | 871/1536 | 868/1536 | −0,20 |
| Total | 1513/3072 | 1541/3072 | 3078/6144 | 3117/6144 | +0,63 |

Primeira rodada: +0,91 p.p. Repetição: +0,63 p.p., 66 pares melhorados e 27
piorados, intervalo aproximado ajustado de +0,015 a +1,253 p.p. A repetição
envolve 12.288 partidas; as duas rodadas totalizam 18.432. Foram realizadas
9.790 buscas, 58.740 cenários pareados e 550 mudanças de decisão, com zero
cenários inválidos reportados. Na repetição, o tempo somado das séries foi
243,2 s contra 77,4 s da referência (cerca de 3,1 vezes, medido nesta máquina
com execução em paralelo, não benchmark de latência no Streamlit).
Glaceon/Suicune apresentou ganho maior; Lucario teve pequena regressão na
segunda rodada. Os decks já podem estar presentes na memória e os resultados
são condicionais a este motor simplificado e aos rivais avaliados. A candidata
permanece experimental; a próxima etapa deve melhorar a escolha de ações
candidatas e ampliar a confirmação para listas ainda não avaliadas.


## Turno combinado e evolução rápida

A comparação ganhou duas políticas experimentais, separadas de Monte Carlo.
O restante do turno da IA estratégica foi extraído para um método sem alterar
a ordem das ações históricas. Em um teste de paridade, as 384 partidas de
referência (24 confrontos × 16 sementes) reproduziram exatamente os resultados
anteriores. Nenhuma política experimental é promovida automaticamente.

**Turno combinado:** após a preparação, evoluções e habilidades iniciais,
gera até uma sequência tática de três ações (Apoiador, energia, recuo ou item
de mobilidade) e uma alternativa de compra (Research, Copycat ou Iono).
A proposta tática usa um feixe limitado de estados públicos, com ranking
heurístico de dano, pontos e recursos. A validação usa seis hipóteses pareadas
para cada alternativa e executa o restante *completo* do turno usando a
Planejadora congelada, inclusive Treinadores e ataque, depois dois turnos
com a IA estratégica. Após uma compra antecipada, o planejador de evolução
já existente reavalia evoluções e habilidades elegíveis antes de prosseguir.
O limiar da intervenção permanece +0,12 de valor médio, quatro deltas acima
de 0,02 e no máximo um abaixo de −0,02. Até duas buscas por partida. Não há
treinamento de novos pesos; as decisões são locais à posição simulada.

**Evolução rápida:** ablação leve que antecipa a compra apenas quando uma
evolução está ao alcance no multiconjunto conhecido de cartas da própria
lista restante, não na ordem de compras, e não existe outro Apoiador
concorrente além dos três de compra. Research mantém o limite de cinco
cartas em mão. Depois de comprar, reavalia evoluções e habilidades
imediatamente. Não constrói hipóteses nem realiza rollouts. A decisão é uma
heurística independente, não uma política treinada.

As hipóteses do turno combinado mantêm as limitações descritas acima.
O simulador não reproduz todo o jogo oficial. A busca não enumera todo
o espaço de ações e não garante a escolha ótima. Não se usa a identidade
das cartas ocultas reais do oponente nem o estado real do RNG para comparar
os cenários. A evolução rápida conhece somente a composição não ordenada
do próprio restante do deck e tamanho da mão adversária.

### Comparação local

Usou a mesma Planejadora congelada (ID 59095dd79d6ece1d), avaliador
posicional da memória anterior, hipóteses da memória cumulativa e
seis rivais fixos na ordem descrita na seção Monte Carlo. Sementes
1010000000 e 1020000000, acrescidas de 10000 por deck e 1000 por rival.
128 partidas por política e rival. As quatro primeiras listas já faziam
parte da avaliação; Hydreigon/Mega Absol e Mega Blaziken/Greninja são novas
como listas pilotadas neste comparador, mas podem estar na memória.
O teste rápido foi uma ablação posterior sobre blocos idênticos, permitindo
comparação pareada; as duas execuções reproduziram todas as referências.

| Lista | Ref. rodada 1 | Combinado 1 | Rápida 1 | Ref. rodada 2 | Combinado 2 | Rápida 2 |
|---|---:|---:|---:|---:|---:|---:|
| Glaceon / Suicune | 353 | 354 | 355 | 351 | 355 | 352 |
| Mega Altaria / Greninja | 295 | 322 | 330 | 333 | 349 | 361 |
| Mega Charizard Y / Entei | 399 | 403 | 400 | 404 | 407 | 405 |
| Mega Lucario / Lucario | 414 | 423 | 417 | 437 | 448 | 437 |
| Hydreigon / Mega Absol | — | — | — | 448 | 457 | 453 |
| Mega Blaziken / Greninja | — | — | — | 375 | 397 | 397 |
| Consolidado | 1461/3072 | 1502/3072 | 1502/3072 | 2348/4608 | 2413/4608 | 2405/4608 |

Na primeira rodada, ambas as candidatas ganham +1,33 p.p. Na repetição,
Combinado +1,41 p.p. (74 melhoradas e 9 pioradas), Rápida +1,24 p.p.
(70 melhoradas e 13 pioradas). Intervalos aproximados, ajustados para
21 comparações (três pares de políticas × seis listas e total), na repetição:
Combinado contra referência [+0,56; +2,26] p.p., Rápida [+0,36; +2,10] p.p.,
Combinado contra Rápida [−0,97; +1,32] p.p. A vantagem entre as duas
candidatas é inconclusiva. A primeira rodada ajustada para 15 comparações
deu [+0,25; +2,41] e [+0,19; +2,47] p.p., respectivamente.

Total de 30.720 partidas executadas incluindo a referência repetida nos
testes da Rápida; 23.040 combinações distintas de política/partida.
Combinado executou 11.027 buscas, 68.658 pares de cenários, 404 intervenções
(355 compras antecipadas e 49 sequências táticas), zero cenários inválidos
reportados nas avaliações finais. Rápida executou 1.471 compras antecipadas.
Na repetição, os tempos somados por política foram 374,7 s (Combinado)
contra 57,4 s (referência do Combinado), e 53,8 s (Rápida) contra 53,9 s
(referência da Rápida). Medições locais em paralelo, sujeitas a contenção
da máquina; não representam latência do Streamlit. A busca Combinada
teve custo cerca de 6,5 vezes superior; a Rápida teve custo aproximadamente
igual à sua referência. A Rápida é candidata prioritária para testar
eficiência; não há prova de ganho de 3–5 p.p. no conjunto completo.


## Aprendizado de decisões combinadas e busca seletiva

Este estágio treina um modelo novo, separado dos pesos anteriores. A referência
é Evolução rápida derivada da Planejadora congelada de ID 59095dd79d6ece1d.
O coletor simula uma partida da referência e seleciona a primeira, segunda
ou terceira oportunidade elegível, conforme o índice da semente. Para cada
uma, salva o estado apenas na execução local, repete o restante da partida
da referência e exige log e resultado idênticos. Em seguida, aplica uma
alternativa (a melhor combinação tática proposta ou uma compra diferente da
Evolução rápida) e simula até o final. Cada turno passa pela validação de
estado. Um jogo fornece no máximo um rótulo. O alvo é +1 se a alternativa
vence e a referência não, −1 no caso contrário e 0 se o indicador de vitória
é igual. Empate e derrota contam como não vitória neste alvo.

O modelo de regressão linear com regularização aprende a diferença assinada
de vitória em 31 características públicas da posição, da alternativa e das
zonas de cartas. Não usa ID de carta, seed, identidade de cartas adversárias
ocultas ou estado do RNG. A seleção de limiar usa um bloco separado de
sementes (hash determinístico de seed, cerca de 1/3 dos casos). Exige ao
menos 60 casos, 30 pares com resultado de vitória diferente e limite de
Wilson maior que 0,5 para a fração de mudanças favoráveis. Essa calibração
é exploratória; não representa probabilidade calibrada de vitória.
O modelo é congelado durante todas as avaliações.

Duas políticas novas no Montador:

- Decisão aprendida: aceita o candidato quando o escore excede o limiar.
  Até duas intervenções por partida. Sem rollouts.
- Busca seletiva: só avalia cenários quando o escore excede o limiar.
  Referência local é a Evolução rápida; seis hipóteses pareadas, restante
  completo do turno e dois turnos futuros; mantém o limiar de intervenção
  do turno combinado. Até duas buscas por partida. A hipótese usa as
  limitações do modelo de cartas ocultas descritas antes.

Para preparar, importe a memória cumulativa e a referência de IA anterior,
selecione a Planejadora de ID indicado no arquivo privado
Aprendizado_Seletivo_v0100.json, e carregue o arquivo no comparador de
pilotagens. A Decisão aprendida aparece sem simulação adicional; a Busca
seletiva exige o avaliador de posições e o catálogo. Compare com a
Evolução rápida congelada da mesma referência. A política e os pesos não
são instalados automaticamente nem publicados em produção.

A coleta também pode ser reproduzida por selective_collect.py, por exemplo
com a memória anterior, catálogo de gameplay e JSON de roster contendo
decks e rivals. Cada objeto de roster contém name, cards (ID para quantidade)
e energy_types. Use blocos novos de sementes; os resultados não são
adicionados automaticamente à memória anterior.

    python selective_collect.py --memory memoria_anterior.json.gz --gameplay cards.gameplay.min.json --roster listas.json --seed 1150000000 --cases 256 --workers 4 --output aprendizado_seletivo.json

### Coleta e calibração na beta correta

Seis listas de coleta: Mega Altaria/Greninja, Mega Charizard Y/Entei,
Mega Lucario/Lucario, Hydreigon/Mega Absol, Mega Blaziken/Greninja,
Glaceon/Suicune. Quatro rivais: Hoopa/Mega Absol, Suicune/Baxcalibur,
Pikachu/Pawmot, Hoopa/Greninja. Semente 1150000000, com 10000 por lista
e 1000 por rival. 256 jogos-fonte por confronto. 12.270 execuções,
3.063 contraexemplos verificados, 141 alternativas favoráveis e 80
desfavoráveis. 1.979 casos no ajuste e 1.084 na calibração. Limiar
0,00870167031898587 selecionou 542 casos da calibração (46 favoráveis,
17 desfavoráveis, saldo +29).

Validação de decisão isolada com quatro outras listas pilotadas:
Mega Manectric/Heliolisk, Mega Sceptile/Greninja, Glaceon/Vaporeon,
Mega Tyranitar/Chingling; rivais Giratina/Dragonair, Mega Greninja/Suicune,
Hydreigon/Mega Sableye. Semente 1160000000, 128 casos por confronto.
2.702 execuções e 583 casos verificados. O limiar congelado selecionou
344, dos quais 23 favoráveis e 7 desfavoráveis. Esse saldo é condicional
às oportunidades e não é a taxa de vitória da política completa.
Uma coleta exploratória anterior foi descartada após identificar a
diferença entre PLANNER_SCHEMA 1 do ZIP antigo e PLANNER_SCHEMA 2 da beta.
Os números aqui são exclusivamente da beta correta. Nenhum erro foi
reportado na coleta final, e o arquivo de rótulos permanece privado.

### Confirmação da política completa

Teste final independente com semente 1170000000, 256 partidas por política
e rival nas quatro listas da validação de decisão isolada (sementes novas).
Teste adicional com semente 1180000000, 128 partidas por política e rival
em Butterfree/Mega Sceptile, Mega Mewtwo X/Mega Diancie, Mega Gardevoir/Mega
Diancie e Pawmot/Miraidon. Rivais Glaceon ex original, Dragonair/Mega
Rayquaza e Umbreon/Mega Absol. Em cada bloco, acresce 10000 por lista
pilotada e 1000 por rival. Essas listas não fizeram parte da coleta
deste modelo; podem ter aparecido na memória histórica. Políticas
congeladas, adversários com IA estratégica original.

| Deck | Evolução rápida | Busca seletiva | Decisão aprendida |
|---|---:|---:|---:|
| Mega Manectric / Heliolisk | 473/768 | 482/768 | 488/768 |
| Mega Sceptile / Greninja | 468/768 | 480/768 | 491/768 |
| Glaceon / Vaporeon | 193/768 | 193/768 | 193/768 |
| Mega Tyranitar / Chingling | 342/768 | 348/768 | 353/768 |
| Butterfree / Mega Sceptile | 300/384 | 303/384 | 305/384 |
| Mega Mewtwo X / Mega Diancie | 181/384 | 181/384 | 179/384 |
| Mega Gardevoir / Mega Diancie | 125/384 | 129/384 | 131/384 |
| Pawmot / Miraidon | 238/384 | 238/384 | 236/384 |
| Total | 2320/4608 | 2354/4608 | 2376/4608 |

13.824 partidas completas de avaliação, além de 14.972 execuções da
coleta e validação isolada (incluindo replays da referência). Busca
seletiva +0,74 p.p., 39 pares melhorados e 5 piorados; Decisão aprendida
+1,22 p.p., 145 melhorados e 89 piorados. Intervalos aproximados ajustados
para 18 comparações (duas políticas contra referência × oito listas
e total): Seletiva [+0,10; +1,37] p.p.; Aprendida [−0,27; +2,67] p.p.
A melhoria da Seletiva é pequena, porém positiva no agregado deste
experimento. A Aprendida tem ganho pontual maior, mas ainda inconclusivo
e apresenta regressões em duas listas. O agregado combina 768 partidas por
política nas primeiras quatro listas e 384 nas adicionais, ponderadas pela
quantidade de partidas.

Telemetria: a Seletiva evitou 2.227 buscas pelo limiar, realizou 3.373
buscas e 20.238 pares de cenários, com 135 intervenções confirmadas.
A Aprendida executou 3.250 intervenções. Não houve erro de partida ou
falha de busca reportados nessas séries. Tempos somados localmente:
62,2 s referência, 259,2 s seletiva, 100,8 s aprendida (aproximadamente
4,17× e 1,62×, respectivamente; medição paralela sujeita a contenção).
A Seletiva não está comprovadamente mais eficiente que a Combinada em
teste diretamente pareado. Ambas continuam experimentais, sem promoção.
Ainda não atingimos a meta de 3–5 p.p. de ganho consolidado sobre a
referência congelada. Os próximos alvos são aprender alternativas mais
variadas, detectar situações de alto risco e obter um preditor barato
antes de construir o feixe de candidatos.

14 testes automatizados (incluindo quatro novos) aprovados; fluxo de
importação e preparação de ambas as políticas exercitado com controles
simulados. A interface Streamlit real continua pendente.

## 18/12 — Aprendizado da abertura e finalização verificada

- A escolha padrão do Ativo inicial continua intacta; a pilotagem opcional recebe somente a própria mão inicial, a composição conhecida do deck, os tipos da zona e a ordem de jogo.
- Coleta pareada em 12 decks, quatro rivais estratégicos, 9.216 sementes iniciais; 15.938 partidas efetivamente executadas (incluindo replays de controle e alternativas). 3.192 jogos com escolha distinta, 2.179 para ajuste, 1.013 para calibração. Rótulos de vitória no jogo inteiro, com auditoria ao fim de cada turno. Ridge ponderada por jogo; corte 0,001. Na calibração, 277 intervenções, 40 vitórias recuperadas e 16 perdidas.
- Teste independente da abertura em oito outros decks, três rivais não usados na coleta, 256 sementes por confronto; referência Evolução rápida vs Estratégica original em ambos os braços. 3.851/6.144 (62,68%) → 3.931/6.144 (63,98%), +1,30 p.p.; intervalo simultâneo aproximado +0,27 a +2,33 p.p.; 141 vitórias recuperadas, 61 perdidas. Escolheu alternativa em 691 das 1.895 oportunidades. Alguns decks pioraram; destaque Greninja/Mega Mewtwo X ex +8,07 p.p., sem alegação de significância individual. O modelo fica experimental e exige a referência congelada correspondente.
- Finalizador determinístico separado: antes de gastar Apoiador, explora até 36 posições públicas com até três preparações legais (energia, recuo, Apoiadores/Itens determinísticos). Aceita exclusivamente vitória terminal provada pelo motor e descarta ramos aleatórios. Teste de 1.536 sementes pareadas em quatro decks e três rivais: 950 → 963 vitórias, +0,85 p.p., 13 recuperadas e nenhuma perdida; IC simultâneo -0,22 a +1,90 p.p. (inconclusivo). 438 provas, incluindo vitórias que a referência já encontrava. Custo local de série 22,2 → 57,2 segundos somados; requer otimização antes da promoção.
- Não somar os ganhos: modelos ainda não foram comparados em conjunto. Dados privados de treino, referência congelada e relatório de teste permanecem no arquivo Aprendizado_Abertura_v0100.json, fora do GitHub. Próximo foco: contrafactuais de energia nos três primeiros turnos e desenvolvimento do atacante secundário, seguidos de ablação conjunta e validação por arquétipo.

## 18/12 — Desenvolvimento de atacantes e pilotagem integrada

**Treino:** decisão de uma única energia manual por partida, nos quatro primeiros turnos próprios, sobre a Abertura aprendida congelada (`cbeb3244a119626b`). 12 decks, quatro rivais Estratégicos, 7.680 sementes fonte (160 por confronto; semente inicial 1610000000). Seleção por reservatório independente do resultado; replay do estado completo e RNG para cada alternativa. 25.712 partidas completas verificadas sem erros reportados, 6.213 grupos de alternativas; 4.092 ajuste, 2.121 calibração, 7.836 pares de ajuste. Funcionalidades: custo energético tipado, ataque pagável, ganho de ataque, risco público de KO, mobilidade, evolução conhecida/possível, energia excedente e interações com perigo/tempo. Não usa cartas ocultas adversárias, ordem do deck, seed ou nome de carta como entrada de decisão. Protege setups/KO imediato e delega habilidades de anexação e o hook especializado Psychic Blaster ao motor original. Ridge ponderada por partida; corte 0,0492904; 213 decisões na calibração, 21 recuperações/9 perdas. Os parâmetros são congelados; não há retreino online.

**Experimentos independentes:** oito decks não usados para coletar abertura/energia e três rivais fora da coleta em cada uma das duas baterias. 192 sementes por confronto, quatro pilotagens, 18.432 partidas por bateria (36.864 total). Segunda bateria usa adversários pilotados pela própria Abertura aprendida; decks/rivais e sementes diferentes da primeira. Referência em ambas: Evolução rápida.

| Pilotagem | Bateria 1 (n=4.608) | Bateria 2 (n=4.608) | Consolidado (n=9.216) |
|---|---:|---:|---:|
| Evolução rápida | 1.997 | 2.490 | 4.487 (48,69%) |
| Abertura aprendida | 2.002 | 2.504 | 4.506 (48,89%) |
| Desenvolvimento (inclui Abertura) | 2.076 | 2.580 | 4.656 (50,52%) |
| Integrada (inclui Desenvolvimento e prova de vitória) | 2.121 | 2.607 | 4.728 (51,30%) |

Ganho integrado +2,69 p.p. na primeira, +2,54 p.p. na segunda; consolidado +2,615 p.p. (IC simultâneo aproximado +1,417 a +3,805 p.p., comparação pareada com correção conservadora por 114 comparações). 362 vitórias recuperadas e 121 perdidas; saldo +241. Energia incremental sobre Abertura: +1,628 p.p. (+0,725 a +2,525), 211 recuperadas/61 perdidas; 1.797 redirecionamentos. Prova sobre Desenvolvimento: +0,781 p.p. (+0,360 a +1,201), 72 recuperadas/zero perdidas nesta amostra. Abertura sozinha +0,206 p.p. (intervalo inclui zero). Os 16 decks tiveram saldo integrado positivo na amostra, sem inferência individual. Glaceon original +0,17 p.p.; Glaceon/Suicune +1,56 p.p.; Mega Greninja/Greninja +5,90 p.p.

A Integrada chama a prova antes do desenvolvimento; pré-filtro de custo energético evita buscas sem ataque pagável mesmo relaxando retirada, Barry e tributos. 12.851 turnos dispensados do finalizador por esse pré-filtro nas duas baterias. Ainda custa aproximadamente 2,82× e 1,93× a referência (44,3→125,1 s e 115,4→222,2 s de séries somadas; máquina compartilhada). Desenvolvimento barato: 1,33× e 1,15×. Não promover automaticamente; meta +3–5 p.p. ainda não atingida no consolidado. Não executado no Streamlit real. Próximo foco: acelerar a prova e buscar progresso específico para decks de controle/Glaceon, que ganharam menos.

Validação automatizada: 30 testes da bateria focada aprovados, mais novo teste de comparação pareada do desenvolvimento/integração. Coleta reprodutível em `development_experiment.py` (collect/fit/test; artefatos privados, sem dados no GitHub). Reprodução usa a memória de arquétipos, catálogo compilado de jogo, artefato de abertura e estes parâmetros:
- Treino: decks 0,1,2,3,5,9,11,14,23,26,30,31; rivais 13,18,25,27; 160 jogos por confronto.
- Teste 1: decks 4,7,10,17,28,38,40,41; rivais 12,22,24; seed 1700000000; 192 jogos por confronto e braço; adversário Estratégica.
- Teste 2: decks 8,12,15,20,29,32,35,37; rivais 7,17,41; seed 1800000000; 192 jogos por confronto e braço; adversário Abertura.
- Artefato privado `Aprendizado_Desenvolvimento_v0100.json`: referência, abertura, modelo de energia, rótulos e validações. Não é necessário enviar ao Streamlit de produção.
