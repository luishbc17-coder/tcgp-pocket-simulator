# Ciclo 7 — Montador: memória evolutiva e recombinação medida

## Implementação
- O otimizador anterior (controle) permanece disponível. Nova opção de reavaliar até quatro listas compatíveis da memória, limitada também a 20% dos slots de busca. Taxas históricas apenas priorizam hipóteses; toda lista é simulada novamente com o piloto corrente e paga pelo mesmo orçamento. Cartas fixas, foco, zona e estrutura permanecem obrigatórios.
- Exclui registros sem semente e registros próximos em semente aos três blocos correntes (proteção conservadora na convenção do simulador; não é garantia sobre arquivos externos). A validação final não retorna à busca corrente. Resultados completos entram na memória cumulativa com contexto, semente, piloto, rivais e catálogo identificados.
- Recombinação de dois vizinhos de uma troca, medidos contra o mesmo pai: até três slots por geração; prioriza mérito e recuperações distintas, verifica legalidade e deduplicação. Mede A, B, A+B contra o pai. Contraste de interação é exploratório, não uma prova causal.
- Interface expõe as duas opções, detalhes das combinações e exportação atualizada da memória. Recombinação fica **desligada por padrão**; reavaliação da memória, ligada (se não existir histórico compatível, nenhuma lista adicional). A regra conservadora de aprovação de decks não muda.

## Benchmark técnico com listas privadas (sem publicar memória)
Piloto estratégico original, foco fixado, objetivo competitivo, mesmos rivais, orçamento e sementes por braço. Vitória conta como vitória; empate não. Escolha da lista pelo mérito na validação interna (inclui referência); avaliação externa com rivais que não participaram da seleção corrente. Não são odds do jogo real.

Primeiro ensaio: quatro listas (Glaceon original, Glaceon/Vaporeon, Glaceon/Suicune, Umbreon ex), 1.800 partidas de orçamento por braço, 1.792 executadas; 24 pacotes testados. Confirmação externa: 384 jogos por lista. Não houve melhoria aprovada; pacote versus controle piorou Glaceon/Vaporeon em 2,86 p.p., inconclusivo; demais empatados.

Segundo ensaio: três listas Glaceon, 5.000 partidas por braço (4.992 realizadas; 40 candidatas), rivais de busca Hoopa/Mega Absol, Mega Charizard Y/Entei e Mega Gardevoir/Diancie. Confirmação externa com Suicune/Baxcalibur, Hydreigon/Mega Absol e Raikou/Pawmot, 768 partidas por lista. Sementes de busca 2300000000 + índice × 1000000; confirmação externa 2400000000 + índice × 1000000. Memória do Montador v09244 (72 registros).

| Lista | Original | Controle | Pacotes | Memória + pacotes | Só memória |
|---|---:|---:|---:|---:|---:|
| Glaceon original | 48,44% | 51,17% | 51,17% | 51,17% | 51,17% |
| Glaceon/Vaporeon | 20,70% | 26,17% | 20,57% | 45,57% | 45,57% |
| Glaceon/Suicune | 48,83% | 54,95% | 54,95% | 54,95% | 54,95% |

Glaceon/Vaporeon: só memória e memória+pacotes selecionam a mesma lista. Ganho externo versus controle **+19,40 p.p.**, intervalo pareado simultâneo aproximado +12,10 a +26,35 p.p. (três comparações na rodada, não uma garantia global). Internamente 24,13% → 46,01% (+21,87 p.p.), limite inferior +13,53 p.p., rival prioritário +20,31 p.p.; aprovada no protocolo. Foco competitivo preserva cópias fixadas, mas não assegura protagonismo. Os outros dois decks não têm melhoria confirmada e não foram aprovados. Pacotes isolados não melhoraram o resultado; a origem do ganho foi reutilização de memória com novas simulações. A ablação de memória isolada foi adicional pós-observação e repetiu as sementes externas para comparação pareada; não conta como replicação independente. Não generalizar a todo o meta.

## Replicação do ciclo 6 — pilotagem
16 listas próprias, 3 rivais novos da rodada (9,22,30), 64 jogos por confronto e braço, semente 2050000000. 9.216 jogos executados (3.072 por braço).
- Perfil exploratório: +1,270 p.p. vs Integrada; IC aproximado −0,262 a +2,794; 82 recuperadas / 43 perdidas, CPU 1,014×.
- Pressão fixa: +1,237 p.p.; IC −0,277 a +2,744; 80/42, CPU 0,990×.
- Glaceon: −0,174 p.p. em ambos. Replicação direcional global, porém inconclusiva, não aprova especialização: manter beta. Intervalos Wilson/Bonferroni aproximados (nove comparações).

Total de partidas executadas neste ciclo: 106.496, incluindo reexecuções pareadas da ablação adicional e não incluindo testes unitários. Não confundir com 106.496 sementes independentes.

## Reproduzir
`python deck_package_benchmark.py --portfolio MEMORIA_IA.json.gz --catalog gameplay.json --archive MEMORIA_MONTADOR.json --focus 7:a2a-022,26:a2a-022,41:a2a-022 --train-rivals 1,2,30 --test-rivals 3,9,22 --budget 5000 --games 256 --seed 2300000000`

Testes específicos: três testes de recombinação/integração/memória (inclui rejeição de sementes reutilizadas), um AppTest de interface, atualização e rerun. Compilação e Ruff de erros críticos. Gate de produção ainda pendente: ampliar decks e objetivos, latência no Streamlit real, confirmação de políticas e CI remoto.
