# Ciclo 4 — coordenação de decisões e derrotas recuperáveis (beta)
Base: ciclo 3, commit 25d8d57. Não promover automaticamente nem fazer merge em main.

## Arquitetura
- Item P1-6/P1-7: interface única para a decisão final de energia manual normal e recuo ordinário em `TacticalAgent`; pilotos anteriores continuam com passagem direta. A nova candidata `CoordinatedPilot` consome alternativas legais, características públicas/próprias e duas cabeças treinadas sob a mesma referência Integrada.
- Protege finalizações projetadas e ataques úteis conforme guardas explícitas; não interfere na prova terminal, no Psychic Blaster, nas auras de dano por energia, nem em sequências já executadas. X Speed continua no fluxo anterior, exceto quando uma decisão explícita veta um recuo ordinário proposto.
- Não é consolidação integral das classes: combinações de energia/recuo/curas, escolhas de treinadores, habilidades e descontos hipotéticos não passam por este ponto. Não há atualização online de pesos.
- Congelamento por ID da referência, validação de esquema/pesos/limiares, importação opcional no laboratório Streamlit e comparação pareada explícita com a Integrada. Sem pesos ou memória privada no Git.

## Experimento contrafactual
Catálogo congelado do ciclo 3, memória de arquétipos privada, rival Estratégica original. Uma decisão elegível por partida de origem, amostragem reservatório sem escolher pelo resultado; alternativos legais avaliados em partidas completas. Replay da escolha original verifica igualdade integral do prefixo (incluindo RNG) e log final. Invariantes do motor verificadas no início e fim de cada turno, não auditoria de cada ação. Rótulo = diferença de indicador de vitória (empate e derrota equivalem a não vitória). Não são estimativas causais generalizáveis a outras políticas ou vários futuros aleatórios.

Treino: 10 decks × 4 rivais × 24 sementes × 2 tipos de decisão; 1.920 origens; 6.588 partidas reais com replays/alternativas. Separação por hash da semente, regressão ridge com pesos por grupo e sete cortes fixos; exige ≥100 grupos de ajuste, ≥50 mudanças no conjunto de calibração, ≥25 resultados discordantes e limite Wilson inferior >50% (z=2,69). Nenhum corte passou. Resultados não autorizam manipular os limites após a avaliação.

| Amostra / ação | Grupos verificados | Alternativas que ganham | Alternativas que perdem | Sem mudança de indicador | Grupos com vitória recuperável |
|---|---:|---:|---:|---:|---:|
| Ajuste/calibração energia | 899 | 59 | 150 | 1.443 | 44 |
| Ajuste/calibração recuo | 833 | 70 | 227 | 987 | 55 |
| Holdout energia | 267 | 10 | 37 | 362 | 9 |
| Holdout recuo | 230 | 20 | 33 | 257 | 16 |

Holdout novo: 576 origens, 1.792 partidas, 6 decks (4 não usados no ajuste como deck próprio, 3 variantes Glaceon) × 3 rivais diferentes, sementes novas. Nenhum rótulo reutilizado no ajuste. 124 grupos recuperáveis no total, 25 no holdout; 16 dos 25 eram variantes de Glaceon (original: 5; Vaporeon: 5; Suicune: 6). Não equivale a ganho realizável; alternativas pioram partidas com frequência maior. 
Calibração energia 616/283 grupos (ajuste/validação), recuo 571/262; ambas desativadas. O melhor corte em recuo com duas recuperações e nenhuma perda tem apenas oito casos, insuficiente e não promovido.

## Regressão pareada com candidata desativada
Sementes distintas do treino e holdout de intervenção. 576 pares / 1.152 partidas (18 confrontos × 32 sementes × 2 políticas), resultados e contagens de pilotagem idênticos em todos os pares; 270 vitórias de 576 (46,875%) em cada braço, diferença zero. Três variantes de Glaceon: ambas 45/96, 24/96 e 48/96 respectivamente. Nenhuma falha. Isto demonstra ausência observada de regressão na amostra, **não** aumento de força.
Total das três rodadas: **9.532 partidas reais**; 2.229 grupos de intervenção verificados, 3.655 alternativas (159 ganhos, 447 perdas, 3.049 sem mudança; ver tabela). 

## Reprodução e próximos passos
```bash
python coordination_experiment.py collect --artifact Aprendizado_Desenvolvimento_v0100.json --memory Memoria_IA_v0100_Arquetipos.json.gz --gameplay cards.gameplay.min.json --decks 7,26,6,8,12,19,32,33,34,36 --rivals 1,3,15,24 --games 24 --seed 1951000000
python coordination_experiment.py fit --artifact Aprendizado_Desenvolvimento_v0100.json --training treino.jsonl
python coordination_experiment.py collect --artifact Aprendizado_Coordenacao_v0100.json --memory Memoria_IA_v0100_Arquetipos.json.gz --gameplay cards.gameplay.min.json --decks 7,26,41,20,29,40 --rivals 2,17,25 --games 16 --seed 1961000000
python coordination_experiment.py test --artifact Aprendizado_Coordenacao_v0100.json --memory Memoria_IA_v0100_Arquetipos.json.gz --gameplay cards.gameplay.min.json --decks 7,26,41,20,29,40 --rivals 2,17,25 --games 32 --seed 1971000000
```
O conjunto privado preserva treino, holdout separado e comparação pareada; a CLI só ajusta os registros de treino. Próxima hipótese: avaliação contextual de sequências completas (energia + recuo + ataque + cura/controle), múltiplas continuações aleatórias válidas por situação e avaliação fora da família de decks. As 124 oportunidades não são ações a copiar cegamente; os rótulos ajudam a encontrar condições em que preservar a decisão original vale mais que trocar. Arquitetura P1-6 e desempenho competitivo P1-15 continuam abertos.

Validação: 27 execuções focadas (módulos de decisão, desenvolvimento, abertura, prova e sequência), seis novos testes da coordenação (inclui proteção de vitória, identidade, legalidade, invariância a dados escondidos, replay e calibração insuficiente), compilação geral e Ruff fatal. Três AppTests Streamlit do ciclo 2 também passaram nesta revisão. A suíte completa do ciclo 3 executou 183 testes com sucesso. A alteração do ciclo 4 é experimental, CI completa do novo commit será verificada.
