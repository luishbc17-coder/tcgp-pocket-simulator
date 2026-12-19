# Ciclo 5 — planejamento estratégico de sequências (beta)
Base ciclo 4, commit 326a902. CI do ciclo 4 concluída com sucesso. Não promover ou fazer merge automaticamente.

## Implementação
- Planejador estratégico com duas intenções explícitas (pressão e proteção), prefixos de 2–3 ações legais, busca em feixe com largura máxima de duas alternativas intermediárias por profundidade. Inclui alocação manual de energia, recuo, cura, desconto e apoiadores de dano/controle selecionados. O ataque e restante do turno são executados pelo motor e pela Integrada, não substituídos por uma estimativa.
- Protege a prova determinística terminal da Integrada; não interfere em auras de dano/efeitos especiais de energia, programação de cartas aleatórias ou jogadas já comprometidas. Usa só estado público e informação própria para gerar candidatos; não é árvore integral de todas as ações/regras. Não promete antecipar escolhas ocultas.
- Busca completa: no máximo três tentativas de proposta e uma busca por partida, até dois prefixos alternativos, três futuros hipotéticos pareados por prefixo, três turnos adicionais completos (rival/próprio/rival), com avaliação posicional congelada e ações efetivamente executadas. A referência e a alternativa usam a mesma hipótese e RNG inicial. Oponente estratégico; próprio futuro Integrado. A avaliação é uma aproximação, não uma probabilidade comprovada.
- Busca guiada: usa regressão regularizada para priorizar uma alternativa e orçamento pelo percentil 60 dos escores máximos **no treino**, nunca para executar uma ação sem a checagem de futuros. A busca direta por modelo aprendido só fica disponível se a calibração de ganho passar. Ambos os modos de busca mantêm a mesma regra de aceitação pré-especificada: média ≥0,10, pelo menos duas diferenças >0,02, nenhuma <−0,05.
- Referência congelada por ID, validação de pesos, importação opcional da configuração no Streamlit e comparação pareada explícita. Nenhuma memória/pesos privados no GitHub.

## Treinamento contrafactual
Sementes 1980000000 e 1987000000; 12 decks próprios (7,26,6,8,12,19,32,33,34,36,14,18) × quatro rivais (1,3,15,24). Primeira rodada 64 origens por confronto, segunda rodada 32. Uma situação por origem, reservatório entre até três momentos elegíveis, antes de conhecer o desfecho. Reexecução do prefixo original com verificação de log, vencedor, jogadores e RNG final; invariantes de estado no início/fim dos turnos (não auditoria por ação nessa coleta). Alternativas executam partida completa após a intervenção única. Empates tratados como não vitória.

- Primeira coleta: 3.072 origens, 6.178 partidas completas reais do motor, 1.261 grupos verificados / 1.845 alternativas.
- Segunda: 1.536 origens, 6.116 partidas completas do motor incluindo futuros hipotéticos, 632 grupos / 896 alternativas originais; 631 grupos com hipóteses compatíveis, duas continuações alternativas completas por hipótese para cada braço. Hipóteses advêm de listas publicamente compatíveis da memória histórica, não da mão ou ordem de compra reais do rival. Os rótulos desses futuros são aproximados pela distribuição de hipóteses.
- No total, 1.893 grupos e 2.741 alternativas originais: 166 ganham, 346 perdem, 2.229 preservam o indicador. 127 grupos têm ao menos uma alternativa que recupera vitória. 1.790 alternativas hipotéticas adicionais: 103 recuperam, 236 perdem, 1.451 preservam. Partidas totais de coleta: 12.294 (inclui replays e 3.052 execuções hipotéticas completas).
- Ajuste: 1.270 grupos; calibração: 623 grupos separados por hash de semente. Ridge por grupo; quando existem dois futuros adicionais, média dos deltas real e hipotéticos no ajuste. Calibração usa exclusivamente o delta da partida original, um candidato por grupo. Sete cortes fixos, mínimo 60 alterações, 30 discordâncias e Wilson inferior >50%, z=2,69. Nenhum aprovado. Orçamento guiado congelado em −0,02687639465532447 (percentil 60 do ajuste), não é limiar de aprovação competitiva. Avaliador posicional histórico (100 mil posições/8.818 partidas; Brier 0,19907 vs constante 0,25017) não foi reajustado com os resultados da validação deste ciclo.

## Testes independentes
Rival Estratégica original; todas as partidas de benchmark passam pelo motor auditado, contagem por real execução, sementes, lado e ordem pareados. Seis listas próprias de validação não foram usadas como deck próprio no ajuste; dois Glaceon (7 e 26) foram, mas rivais e sementes de validação são novos. As hipóteses pré-existentes podem conter listas de validação, sem rótulos competitivos novos. Intervalos simultâneos aproximados Wilson das discordâncias (6 comparações), não intervalos de odds do jogo real.

| Rodada / política | Partidas por braço | Vitórias referência | Vitórias candidata | Diferença | IC simultâneo | CPU relativa |
|---|---:|---:|---:|---:|---:|---:|
| Validação 1 / completa | 3.072 | 1.609 | 1.614 | +0,163 p.p. | −0,519 a +0,843 | 2,066× |
| Validação 2 / completa | 6.144 | 2.876 | 2.879 | +0,049 p.p. | −0,352 a +0,449 | 1,998× |
| Validação 2 / guiada | 6.144 | 2.876 | 2.878 | +0,033 p.p. | −0,196 a +0,261 | 1,447× |
| Validação 2 / guiada vs completa | 6.144 | 2.879 | 2.878 | −0,016 p.p. | −0,395 a +0,362 | 0,724× |

Validação 1: 8 decks (7,26,41,20,29,40,4,38) × 3 rivais (2,17,25) × 128 sementes × 2 braços; 6.144 partidas. 14 recuperações, 9 perdas. 1.187 buscas, 5.001 pares futuros parciais, 92 sequências comprometidas (50 pressão/42 proteção). Validação 2: mesmos 8 decks × 4 novos rivais (5,11,21,28) × 192 sementes × 3 braços, 18.432 partidas. Sementes 1990000000 e 2001000000, nunca usadas no treinamento. Completa: 18 recuperações, 15 perdas; 2.233 buscas, 9.396 pares, 128 sequências. Guiada: 5 recuperações, 3 perdas; 803 buscas, 2.409 pares, 43 sequências (42 pressão/1 proteção), 2.207 propostas filtradas. Nenhum erro de partida ou prefixo especulativo rejeitado reportado. Pares futuros parciais não contam como partidas completas no total.

**Total do ciclo: 36.870 partidas completas executadas no motor** (12.294 coleta, incluindo 3.052 hipóteses completas; 24.576 benchmark). Guiada usa 27,58% menos CPU que completa na mesma validação, 64,04% menos buscas e 74,36% menos pares parciais; CPU ainda 44,67% maior que a Integrada. Não é equivalência estatística formal, não demonstra aumento de força.

Glaceon (três listas): na validação 1, Integrada 544/1.152, completa 548/1.152 (+0,347 p.p.); na 2, Integrada 1.007/2.304, completa 1.008 (+0,043 p.p.) e guiada 1.006 (−0,043 p.p.). Individualmente na 2: original 381/768 em todos os braços; Vaporeon 209→208→208; Suicune 417→419→417. Inconclusivo, não aprovar. A guiada praticamente ignora proteção, um importante achado para os decks de controle.

## Gate e continuidade
Meta de volume (30–50 mil) atingida; meta de custo de até 2× da Integrada para a guiada atingida nesta máquina; metas de +2 p.p. global, +3 p.p. em controle e evidência estatística não atingidas. Arquitetura P1-6/P1-7 continua parcial; P1-15 aberto. Próxima hipótese: aprendizado distinto por objetivo estratégico, com propostas de proteção/controle deliberadamente equilibradas, mais estados de derrota e múltiplas continuações para evitar selecionar a intenção de pressão quase sempre. Não ajustar cortes com base nos holdouts já observados; validar em novas sementes e famílias. Nenhuma promoção automática, merge ou deploy.

## Reprodução
```bash
python strategic_sequence_experiment.py collect --memory Memoria_IA_v0100_Arquetipos.json.gz --artifact Aprendizado_Coordenacao_v0100.json --gameplay cards.gameplay.min.json --decks 7,26,6,8,12,19,32,33,34,36,14,18 --rivals 1,3,15,24 --games 64 --seed 1980000000
python strategic_sequence_experiment.py fit --memory Memoria_IA_v0100_Arquetipos.json.gz --artifact Aprendizado_Coordenacao_v0100.json --gameplay cards.gameplay.min.json --training treino.jsonl
python strategic_sequence_experiment.py collect_sampled --memory Memoria_IA_v0100_Arquetipos.json.gz --artifact Aprendizado_Sequencias_v0100.json --gameplay cards.gameplay.min.json --decks 7,26,6,8,12,19,32,33,34,36,14,18 --rivals 1,3,15,24 --games 32 --seed 1987000000
# Reajuste com as duas coletas concatenadas (ou Memoria_Sequencias_v0100.json.gz, chave train)
python strategic_sequence_experiment.py test --memory Memoria_IA_v0100_Arquetipos.json.gz --artifact Aprendizado_Sequencias_v0100.json --gameplay cards.gameplay.min.json --decks 7,26,41,20,29,40,4,38 --rivals 2,17,25 --games 128 --arms base,search --seed 1990000000
python strategic_sequence_experiment.py test --memory Memoria_IA_v0100_Arquetipos.json.gz --artifact Aprendizado_Sequencias_v0100.json --gameplay cards.gameplay.min.json --decks 7,26,41,20,29,40,4,38 --rivals 5,11,21,28 --games 192 --arms base,search,guided --seed 2001000000
```
A validação 1 foi feita com o modelo inicial; a busca completa não usa pesos de sequência e preserva a mesma regra de propostas/futuros. A 2 usa o modelo final congelado. Artefato privado guarda treino e validação separadamente; a CLI ajusta só chave train. O relatório e código são no Git sem dados privados.
Validação local final: 15 testes focados (seis novos, seis coordenação e três Streamlit AppTests), compilação e Ruff fatal sem falhas. Inicialmente teste sintético de prova usava Pokémon de zero pontos (corrigido fixture, sem mudança da política); repetição 15/15. CI ciclo 4 verde; CI completa ciclo 5 pendente. Streamlit hospedado não foi testado.
