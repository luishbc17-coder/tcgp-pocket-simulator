# Ciclo 6.6 — comparação pareada em sementes novas

Base 45c3f770db826c15ffbb2d1da35be94cdc3cfcc8. Mesmos 42 decks e cinco rivais fixos, sem espelhos. Dois lotes (3 600 000 000 e 3 700 000 000), oito rodadas por confronto e lote, com assento e início balanceados. Empate conta como não vitória. Os três braços usam o motor auditado. A configuração histórica 59095dd79d6ece1d reproduziu 820/820 desfechos de controle (quatro primeiras rodadas de cada confronto histórico). Isso não garante equivalência total entre versões.

Executar com os quatro arquivos privados restaurados pelo snapshot64.py em uma pasta separada, a partir da raiz da beta. Usar um arquivo de saída novo.

    OPENBLAS_NUM_THREADS=1 python benchmark66.py ../restored64 ../Benchmark_Ciclo66_v0101.json.gz

## Comparações globais

Intervalos aproximados simultâneos de 95% por Wilson e Bonferroni para três comparações pareadas. A incerteza cobre a variação das partidas para este painel fixo. A análise por deck é descritiva. Com as discordâncias históricas de 62/3280 e 943/13120, a aproximação normal bilateral com ajuste para três contrastes e 80% de poder indica efeitos mínimos de aproximadamente 0,78 p.p. para recuo versus integrada e 1,51 p.p. para integrada versus planejadora. São estimativas de planejamento, sem garantia de poder para o intervalo conservador.

- candidate_vs_reference +1.433 p.p. [+0.618, +2.242], 53 ganhos e 6 perdas.
- candidate_vs_planner +4.665 p.p. [+2.870, +6.440], 216 ganhos e 63 perdas.
- reference_vs_planner +3.232 p.p. [+1.579, +4.871], 167 ganhos e 61 perdas.
- planner 1577 vitórias, 65.48 segundos de CPU acumulados.
- reference 1683 vitórias, 107.24 segundos de CPU acumulados.
- candidate 1730 vitórias, 133.11 segundos de CPU acumulados.

## Resultados por grupo

| Grupo | Pares | Planejadora | Integrada | Recuo | Recuo − integrada (p.p.) | Recuo − planejadora (p.p.) |
|---|---:|---:|---:|---:|---:|---:|
| Total | 3280 | 48.08% | 51.31% | 52.74% | +1.43 | +4.66 |
| A | 1640 | 46.77% | 49.39% | 50.98% | +1.59 | +4.21 |
| B | 1640 | 49.39% | 53.23% | 54.51% | +1.28 | +5.12 |
| Glaceon | 240 | 43.75% | 45.42% | 45.83% | +0.42 | +2.08 |
| 0 · Mega Altaria/Greninja (Montador) | 64 | 42.19% | 56.25% | 54.69% | -1.56 | +12.50 |
| 1 · Hoopa ex / Mega Absol ex | 64 | 57.81% | 57.81% | 59.38% | +1.56 | +1.56 |
| 2 · Mega Charizard Y ex / Entei ex | 64 | 45.31% | 48.44% | 48.44% | +0.00 | +3.12 |
| 3 · Suicune ex / Baxcalibur | 64 | 57.81% | 68.75% | 68.75% | +0.00 | +10.94 |
| 4 · Mega Manectric ex / Heliolisk | 64 | 65.62% | 65.62% | 65.62% | +0.00 | +0.00 |
| 5 · Mega Lucario ex / Lucario | 80 | 63.75% | 66.25% | 67.50% | +1.25 | +3.75 |
| 6 · Umbreon ex protagonista | 80 | 31.25% | 33.75% | 32.50% | -1.25 | +1.25 |
| 7 · Glaceon ex original | 80 | 45.00% | 45.00% | 46.25% | +1.25 | +1.25 |
| 8 · Umbreon ex competitivo | 80 | 57.50% | 60.00% | 60.00% | +0.00 | +2.50 |
| 9 · Hydreigon / Mega Absol ex | 80 | 55.00% | 57.50% | 58.75% | +1.25 | +3.75 |
| 10 · Dragonair / Mega Rayquaza ex | 80 | 38.75% | 42.50% | 45.00% | +2.50 | +6.25 |
| 11 · Pikachu ex / Pawmot | 80 | 53.75% | 61.25% | 63.75% | +2.50 | +10.00 |
| 12 · Umbreon / Mega Absol ex | 80 | 58.75% | 61.25% | 61.25% | +0.00 | +2.50 |
| 13 · Giratina ex / Dragonair | 80 | 48.75% | 50.00% | 52.50% | +2.50 | +3.75 |
| 14 · Vespiquen ex / Shuckle ex | 80 | 60.00% | 60.00% | 61.25% | +1.25 | +1.25 |
| 15 · Mega Greninja ex / Greninja ex | 80 | 42.50% | 48.75% | 51.25% | +2.50 | +8.75 |
| 16 · Mega Mewtwo X ex / Mew ex | 80 | 51.25% | 55.00% | 56.25% | +1.25 | +5.00 |
| 17 · Mega Greninja ex / Suicune ex | 80 | 42.50% | 47.50% | 50.00% | +2.50 | +7.50 |
| 18 · Mega Sceptile ex / Greninja | 80 | 58.75% | 60.00% | 60.00% | +0.00 | +1.25 |
| 19 · Dedenne ex / Indeedee ex | 80 | 41.25% | 42.50% | 43.75% | +1.25 | +2.50 |
| 20 · Butterfree / Mega Sceptile ex | 80 | 57.50% | 60.00% | 61.25% | +1.25 | +3.75 |
| 21 · Umbreon / Mega Sableye ex | 80 | 67.50% | 68.75% | 72.50% | +3.75 | +5.00 |
| 22 · Raikou ex / Pawmot | 80 | 53.75% | 57.50% | 58.75% | +1.25 | +5.00 |
| 23 · Mega Blaziken ex / Greninja | 80 | 50.00% | 53.75% | 55.00% | +1.25 | +5.00 |
| 24 · Hydreigon / Mega Sableye ex | 80 | 63.75% | 63.75% | 66.25% | +2.50 | +2.50 |
| 25 · Hoopa ex / Greninja | 80 | 57.50% | 58.75% | 58.75% | +0.00 | +1.25 |
| 26 · Glaceon ex / Vaporeon | 80 | 31.25% | 36.25% | 36.25% | +0.00 | +5.00 |
| 27 · Mega Mewtwo X ex / Mega Diancie ex | 80 | 43.75% | 50.00% | 56.25% | +6.25 | +12.50 |
| 28 · Alolan Exeggutor ex / Ribombee | 80 | 37.50% | 40.00% | 40.00% | +0.00 | +2.50 |
| 29 · Chien-Pao ex / Baxcalibur | 80 | 45.00% | 51.25% | 51.25% | +0.00 | +6.25 |
| 30 · Mega Gardevoir ex / Mega Diancie ex | 80 | 32.50% | 46.25% | 48.75% | +2.50 | +16.25 |
| 31 · Mega Skarmory ex / Mantyke | 80 | 46.25% | 46.25% | 53.75% | +7.50 | +7.50 |
| 32 · Lopunny / Raboot | 80 | 33.75% | 36.25% | 37.50% | +1.25 | +3.75 |
| 33 · Azumarill / Lopunny | 80 | 47.50% | 51.25% | 52.50% | +1.25 | +5.00 |
| 34 · Pidgeot / Umbreon | 80 | 36.25% | 41.25% | 42.50% | +1.25 | +6.25 |
| 35 · Pawmot / Miraidon ex | 80 | 52.50% | 52.50% | 53.75% | +1.25 | +1.25 |
| 36 · Umbreon ex / Umbreon | 80 | 51.25% | 51.25% | 52.50% | +1.25 | +1.25 |
| 37 · Mega Tyranitar ex / Chingling | 80 | 43.75% | 41.25% | 42.50% | +1.25 | -1.25 |
| 38 · Greninja / Mega Mewtwo X ex | 80 | 31.25% | 40.00% | 45.00% | +5.00 | +13.75 |
| 39 · Mega Garchomp ex / Dragonair | 80 | 30.00% | 31.25% | 32.50% | +1.25 | +2.50 |
| 40 · Mega Gengar ex / Umbreon ex | 80 | 40.00% | 42.50% | 42.50% | +0.00 | +2.50 |
| 41 · Glaceon/Suicune | 80 | 55.00% | 55.00% | 55.00% | +0.00 | +0.00 |
