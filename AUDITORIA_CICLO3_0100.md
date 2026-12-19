# Auditoria v0.10.0 beta — ciclo 3 (19/12/2026)

Escopo: P1 itens 14 (custo) e 15 (ganho competitivo). A beta continua separada de main e do Streamlit publicado. CI do ciclo 2 concluiu com sucesso. Não há retreino de pesos nem promoção de IA neste ciclo.

## Perfil antes da alteração

128 jogos completos da Integrada, em Glaceon original × Hoopa/Mega Absol, Glaceon/Suicune × Hydreigon/Mega Sableye, Mega Greninja/Greninja × Umbreon/Mega Absol e Butterfree/Mega Sceptile × Mega Greninja/Suicune, 32 por confronto, sementes 1930000000 + 1000 × índice do deck + 100 × índice do rival. cProfile: 10,515 s acumulados no batch, 6,498 s cumulativos em deepcopy (~61,8%); 4.028 prévias públicas acumulavam 6,455 s. Tempos cumulativos aninhados não são somáveis; profiling adiciona overhead. Gargalo dominante: copiar novamente dados de cartas que não mudam durante a busca, não a mera quantidade de turnos.

## Alteração

- `state_clone.clone_player` compartilha somente definições de cartas cuja estrutura foi verificada como imutável. Player, InPlay, mão, banco, energias, descartes, contadores e quaisquer campos mutáveis continuam copiados. Uma carta com listas em campos anotados como tuplas não é compartilhada. A prévia não incorpora cartas ocultas nem o RNG real.
- Usado na construção das prévias públicas de `turn_combo` (incluindo finalizador e seletiva) e na construção de cenários hipotéticos de Monte Carlo. Não mudou operadores, orçamento, limiar, profundidade, ordem de busca, modelo ou pesos. O rollback transacional da prova permanece com deepcopy integral.
- Comparação de pilotagens agora apresenta tempo de parede por política, novas partidas/segundo e séries reaproveitadas. Resgate de checkpoint/cache não é medição de velocidade; não aparece como novas partidas/s. Diagnóstico temporal não integra a memória de treino e não altera a identidade dos resultados determinísticos. Checkpoints deste ciclo permanecem compatíveis.
- `performance_experiment.py` reproduz o teste com o comparador anterior (deepcopy), novo e Evolução rápida. Rejeita qualquer divergência de resultado, telemetria, diagnósticos ou hash por partida de log, estado final, zonas e RNG.

## Benchmark real

Catálogo comunitário PocketDecks, 3.490 registros, blob Git dee0eae1a4bb4bb6b3a2a764ed48c3022d20937a. 42 listas compiladas sem erro. Artefato congelado de desenvolvimento e memória de arquétipos privados, preservados. 12 confrontos, 128 sementes novas por confronto e braço, ordem/assentos equilibrados; referência adversária Estratégica original. Semente 1935000000 + 1000 × índice do confronto. Execução com 4 workers, tempo de CPU somado por processo, braços antigo/novo em ordem alternada. Inclui auditoria, diagnóstico e hashing do estado; tempos não são garantia para Streamlit Cloud.

| Deck (índice) × rival (índice) | Rápida | Integrada antes | Integrada depois | CPU antes (s) | CPU depois (s) |
|---|---:|---:|---:|---:|---:|
| Glaceon ex original (7) × Hoopa ex / Mega Absol ex (1) | 48/128 | 48/128 | 48/128 | 2.74 | 2.18 |
| Glaceon ex original (7) × Hydreigon / Mega Sableye ex (24) | 35/128 | 35/128 | 35/128 | 2.09 | 1.91 |
| Glaceon ex / Vaporeon (26) × Mega Greninja ex / Suicune ex (17) | 51/128 | 48/128 | 48/128 | 6.13 | 5.03 |
| Glaceon/Suicune (41) × Hoopa ex / Mega Absol ex (1) | 69/128 | 70/128 | 70/128 | 4.38 | 3.42 |
| Glaceon/Suicune (41) × Hydreigon / Mega Sableye ex (24) | 64/128 | 63/128 | 63/128 | 3.12 | 2.52 |
| Mega Greninja ex / Greninja ex (15) × Umbreon / Mega Absol ex (12) | 65/128 | 68/128 | 68/128 | 4.10 | 3.17 |
| Mega Greninja ex / Greninja ex (15) × Suicune ex / Baxcalibur (3) | 57/128 | 64/128 | 64/128 | 6.46 | 4.69 |
| Mega Manectric ex / Heliolisk (4) × Mega Charizard Y ex / Entei ex (2) | 65/128 | 66/128 | 66/128 | 3.14 | 2.49 |
| Butterfree / Mega Sceptile ex (20) × Mega Greninja ex / Suicune ex (17) | 109/128 | 110/128 | 110/128 | 3.40 | 2.79 |
| Greninja / Mega Mewtwo X ex (38) × Hydreigon / Mega Sableye ex (24) | 20/128 | 26/128 | 26/128 | 3.94 | 3.05 |
| Mega Gengar ex / Umbreon ex (40) × Umbreon / Mega Absol ex (12) | 66/128 | 64/128 | 64/128 | 3.97 | 2.97 |
| Chien-Pao ex / Baxcalibur (29) × Suicune ex / Baxcalibur (3) | 80/128 | 85/128 | 85/128 | 3.64 | 3.12 |
| **Total** | **729/1536** | **747/1536** | **747/1536** | **47,12** | **37,34** |

4.608 partidas efetivamente executadas (3 braços × 1.536). 1.536/1.536 pares antes/depois idênticos em todos os resultados, logs/estados/RNG finais e diagnósticos; 604 provas, zero divergências de prova; nenhuma falha de partida. **CPU −20,75%, vazão +26,19%** (1,262×), melhora em todos os 12 confrontos, redução entre 8,8% e 27,4%. Evolução rápida: 18,52 s CPU; Integrada antes custava 2,54× e agora custa 2,02×. O ganho de velocidade não é ganho de taxa de vitória.

**Item 15 ainda aberto.** A Integrada vence 48,63% contra 47,46% da Rápida (+1,17 p.p.; 33 pares recuperados, 15 perdidos; intervalo Wilson simultâneo aproximado −0,85 a +3,18 p.p. para 13 comparações). Não passa o gate escolhido no ciclo 2, e não deve virar referência de produção. Nas três variantes Glaceon (cinco confrontos), Rápida 267/640, Integrada 264/640 (−0,47 p.p.); amostra insuficiente para afirmar regressão, mas confirma prioridade para estudo contrafactual de controle/tempo e atacantes secundários. O próximo ciclo deve tratar arquitetura comum de decisão e aprender com os erros, sem reaproveitar estas sementes no treinamento.

Reprodução:
```bash
python performance_experiment.py --memory Memoria_IA_v0100_Arquetipos.json.gz \
  --gameplay cards.gameplay.min.json \
  --artifact Aprendizado_Desenvolvimento_v0100.json \
  --games 128 --workers 4 --seed 1935000000
```

Validação local inicial: 30 execuções focadas, 4 novos testes de clone, 11 execuções de integração/Streamlit incluindo novos testes e validação de throughput e cache. Compilação e Ruff fatal passaram. A suíte completa e a CI do novo commit são etapas de regressão adicionais. Nenhuma alteração na implantação hospedada.

### Checagem adicional das políticas de busca

Avaliador posicional ajustado apenas para esta checagem, usando a memória de arquétipos existente (Brier diagnóstico 0,19907 contra 0,25017 da previsão constante); não persistido. Monte Carlo e Turno combinado com o planejador congelado, 3 confrontos (7/1, 15/3, 41/24), 32 sementes por confronto, 1944000000 + 1000 × índice. Antigo vs novo: 96 pares em cada política, 384 partidas executadas, relatórios completos e primeiro replay de cada série idênticos, incluindo resultados por semente, telemetria e diagnósticos. 107 buscas Monte Carlo e 128 combinadas, com 642 e 774 pares de cenários respectivamente. Tempo CPU Monte Carlo 3,61→3,37 s (~6,5% menor); combinado 6,43→5,92 s (~7,9% menor). Pequena amostra de desempenho, não mede nova força competitiva.
