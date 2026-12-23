# Etapa 1 — Referência e rastreabilidade (24/12/2026)

## Estado observado
- Referência de código da `main` antes do experimento: `5e93dbc6fca780fcbf887ac7491684389511fbe3` (PR #20 integrado).
- PR experimental: #21 (`experiment/bench-access-ab`); **não é uma promoção de IA padrão**.
- Candidata: `decision_v0921`; controle: `decision_before_bench_access` (congelado no PR #21).
- Confronto atual: `varied()` vs `deck('rival')`, energia água nos dois lados, crossover das atribuições de política, seed `930000`.
- Motor: `run_technical_batch` com `tactical_audit=True`, 1.000 partidas por lote, sem replay.
- Último A/B concluído: 5.000 partidas, 2.505 vitórias da candidata, 2.491 do controle e 4 empates; diferença de 0,280 p.p. sobre partidas decisivas. Resultado inconclusivo.
- Execução verificável: https://github.com/luishbc17-coder/tcgp-pocket-simulator/actions/runs/51419677219

## Limites do experimento
- O confronto é sintético e não estima o metagame real.
- A política `decision_before_bench_access` reproduz apenas o comportamento anterior de `_next_value`; demais componentes são compartilhados. Isso isola a mudança, mas **não** constitui uma baseline histórica de toda a IA.
- A opção padrão do aplicativo Streamlit ainda precisa ser confirmada diretamente no arquivo de interface. O valor padrão de `run_technical_batch` é `baseline`, o que **não** prova que o aplicativo seleciona essa opção.
- Não comparar percentuais de testes com decks, seeds ou versões de motor diferentes como se fossem o mesmo experimento.

## Portão de decisão
1. Rejeitar falhas do motor, jogos incompletos ou divergências de contabilização.
2. Triagem: candidato com pelo menos +3 pontos percentuais de vitórias decisivas, limite inferior do IC de 95% acima de 50%, e vantagem nas duas atribuições.
3. Mesmo passando na triagem, exigir novas seeds e confrontos independentes antes de promover.
4. Se inconclusivo, manter como experimento e investigar decisões; não declarar melhoria.

## Próximas verificações para encerrar a Etapa 1
- [ ] Confirmar o arquivo de entrada e a IA selecionada por padrão no Streamlit.
- [ ] Definir matriz fixa com mais de um confronto, preservando fixtures e identificadores.
- [ ] Registrar por execução: commit, políticas, seed, decks, versão do motor, partidas, falhas, vitórias e IC.
- [ ] Validar o portão automático e os testes do PR #21.
- [ ] Decidir merge ou encerramento do PR #21 após a validação.
