# Ciclo 6 — especialização estratégica pelo arquétipo (beta)
Base ciclo 5 (b1bf021). Sem merge/deploy automático.

## Diagnóstico e arquitetura
Na memória do ciclo 5, as alternativas de pressão tiveram 82 recuperações, 117 perdas e 1.153 resultados iguais; as de proteção, 84 recuperações, 229 perdas e 1.076 resultados iguais (indicador de vitória). Assim, a baixa escolha de proteção não prova um viés a ser corrigido forçando recuos. As propostas defensivas eram frequentemente piores. Esta rodada compara mudanças no perfil ao longo da partida inteira, não apenas um prefixo.

- Classificação funcional do deck **próprio**: controle (efeitos de bloqueio, proteção, cura etc.), desenvolvimento (estágios, custo/energia, aceleração) ou tempo. Família: hash das principais cartas próprias, tipos de energia e classe funcional. Não usa lista oculta do rival, oponente por nome nem identificadores do jogador. Classificação heurística, não taxonomia formal.
- Portfólio de três braços experimentais congelados em relação à Integrada: pressão (mais dano/tempo), controle (sobrevivência e recuo defensivo legal com ataque disponível; mantém KO seguro), desenvolvimento (preparo e custo de energia; redireciona energia manual do Ativo apenas se o ataque já estiver disponível e não melhorar significativamente com a energia, e houver progresso tipado concreto em ataque do Banco). Aplicação por perfil durante o turno, flags antigas e modelo congelado preservados; abertura e prova terminal continuam próprias da Integrada. A ação especial de energia não interfere nas auras excluídas ou alvo Psychic Blaster. Não modifica motor, não garante otimização de toda a estratégia.
- Aprendizado de seleção por vitórias em partidas completas. Por classe funcional, escolhe o perfil mais positivo no ajuste; por família, regulariza ganho local em direção ao grupo com peso de 256 partidas fictícias no estimador (não contadas como simulações). O perfil base é opção real. Calibração em sementes e rivais separados; não retenta outros perfis depois de observar calibração. Exige pelo menos 512 partidas por grupo ou 192 por família, ≥20 pares discordantes, limite inferior Wilson pareado >0, correção simultânea pelo total de grupos e famílias. Família sem evidência volta ao grupo calibrado ou Integrada; veto familiar quando referência base escolhida ou delta negativo com suporte mínimo. A candidata **exploratória** usa escolhas de ajuste para medir generalização, não uma promoção. Sem retreino online ou mistura de rótulos de ações com rótulos de perfil completo. Memórias do ciclo 5 preservadas e a Integrada congelada continua carregando seu aprendizado anterior.
- Importação opcional no laboratório Streamlit, três grupos e famílias calibradas visíveis, comparador pareado com a Integrada e telemetria por perfil. Não há pesos/dados privados no Git.

## Ajuste e calibração
20 decks próprios (7,26,41,6,8,12,14,19,32,33,34,36,0,9,15,18,22,29,4,31) × 3 rivais × 64 partidas por braço × 4 braços, em cada rodada. Ajuste: rivais 1,2,3, sementes 2010000000 + índice de deck × 10000 + índice rival × 1000; calibração: rivais 5,11,21, sementes 2020000000 com mesma estrutura; zero sementes sobrepostas. 15.360 partidas completas auditadas por rodada. Rival Estratégica original. Os quatro braços compartilham sementes, lado e primeiro jogador. Empates não contam como vitória.

| Rodada | Braço | Vitórias / 3.840 | Ganho vs base | Pares ganhos/perdidos |
|---|---|---:|---:|---:|
| Ajuste | Integrada | 1.904 | — | — |
| Ajuste | Pressão | 1.933 | +0,755 p.p. | 79/50 |
| Ajuste | Controle | 1.916 | +0,313 p.p. | 73/61 |
| Ajuste | Desenvolvimento | 1.905 | +0,026 p.p. | 64/63 |
| Calibração | Integrada | 1.709 | — | — |
| Calibração | Pressão | 1.717 | +0,208 p.p. | 62/54 |
| Calibração | Controle | 1.699 | −0,260 p.p. | 55/65 |
| Calibração | Desenvolvimento | 1.714 | +0,130 p.p. | 67/62 |

19 famílias no ajuste (20 listas próprias); escolhas: 11 pressão, 4 desenvolvimento, 3 controle, 1 base. Os três grupos selecionaram pressão; calibração dos escolhidos: controle +0,456 p.p. (n=1.536, 27/20 recuperados/perdidos), desenvolvimento −0,065 p.p. (n=1.536, 19/20), tempo +0,260 p.p. (n=768, 16/14). **Zero grupos e zero famílias com variante ativa aprovada**, oito famílias vetam fallback e mantêm base, onze insuficientes. Módulo estrito passa em modo base; exploratório é apenas teste. Não alteramos cortes após observar dados.

## Holdout independente
16 decks próprios, 8 já presentes no ajuste (7,26,41,6,8,14,32,33), 8 listas novas (10,13,16,20,23,27,35,40); três rivais novos nesta rodada de aprendizado (17,24,25). Semente 2030000000 com a mesma estrutura. 192 partidas por confronto e braço. Comparação adicional pós-seleção do braço pressão global sem mudar o modelo, nas mesmas sementes, para distinguir especialização de efeito geral do perfil. Validação estrita por amostra separada, seed 2040000000, 8 partidas por confronto. 

| Política | Vitórias / 9.216 | Δ vs Integrada | IC simultâneo aproximado | Custo CPU |
|---|---:|---:|---:|---:|
| Integrada | 4.171 | — | — | 1,000× |
| Candidata exploratória | 4.249 | **+0,846 p.p.** | +0,035 a +1,656 p.p. | 1,022× |
| Pressão fixa (análise adicional) | 4.244 | +0,792 p.p. | −0,013 a +1,596 p.p. | 0,998× |

Candidata: 198 vitórias recuperadas, 120 perdidas (+78 líquidas). O intervalo simultâneo aproximado da diferença é positivo por margem pequena (Wilson/Bonferroni, nove comparações para braços/escopos, não todos os possíveis subgrupos). Pressão fixa: 193 recuperadas, 120 perdidas. Candidata × pressão: 7 recuperadas, 2 perdidas (+0,054 p.p., IC −0,111 a +0,219), sem evidência de vantagem incremental da especialização. A melhora principal está no ajuste geral de perfil, não em uma vantagem comprovada por família.

| Escopo | Integrada | Candidata | Δ | Pressão fixa |
|---|---:|---:|---:|---:|
| 8 listas usadas no ajuste | 2.056/4.608 | 2.093/4.608 | +0,803 p.p. | 2.088 |
| 8 listas inéditas no ajuste | 2.115/4.608 | 2.156/4.608 | +0,890 p.p. | 2.156 |
| 3 Glaceon (subgrupo) | 725/1.728 | 735/1.728 | +0,579 p.p. | 730 |

Os intervalos dos subgrupos incluem zero. Nos oito decks novos a candidata usou pressão do grupo, exatamente o mesmo resultado de pressão fixa; não é prova de especialização individual fora do treino. Na rodada exploratória 8.064 partidas de pressão e 1.152 de desenvolvimento, 4.608 decisões por família e 4.608 por grupo. Nenhum grupo/família aprovado em calibração; decisão estrita preserva a Integrada. Em 384 pares independentes (768 partidas), resultados idênticos em todos os pares; não afirma equivalência em todas as situações. Nenhuma falha em partidas auditadas.

**59.136 partidas completas realmente executadas:** 15.360 ajuste + 15.360 calibração + 18.432 holdout original + 9.216 comparação adicional de pressão + 768 paridade estrita. A candidata tem evidência de melhora agregada neste holdout com custo ~2,2% maior, porém o pré-gate estrito não passou; não promover usando a mesma amostra já observada. Meta de +2 p.p. não alcançada. Recomenda-se replicação congelada antes de qualquer mudança de produção e uso controlado de múltiplas pilotagens na evolução futura do Montador.

## Reprodução
```bash
python archetype_strategy_experiment.py train --memory Memoria_IA_v0100_Arquetipos.json.gz --artifact Aprendizado_Sequencias_v0100.json --gameplay cards.gameplay.min.json --decks 7,26,41,6,8,12,14,19,32,33,34,36,0,9,15,18,22,29,4,31 --rivals 1,2,3 --games 64 --seed 2010000000
python archetype_strategy_experiment.py calibration --memory Memoria_IA_v0100_Arquetipos.json.gz --artifact Aprendizado_Sequencias_v0100.json --gameplay cards.gameplay.min.json --decks 7,26,41,6,8,12,14,19,32,33,34,36,0,9,15,18,22,29,4,31 --rivals 5,11,21 --games 64 --seed 2020000000
python archetype_strategy_experiment.py fit --memory Memoria_IA_v0100_Arquetipos.json.gz --artifact Aprendizado_Sequencias_v0100.json --gameplay cards.gameplay.min.json --train treino.jsonl --calibration calib.jsonl
python archetype_strategy_experiment.py test --memory Memoria_IA_v0100_Arquetipos.json.gz --artifact Aprendizado_Arquetipos_v0100.json --gameplay cards.gameplay.min.json --decks 7,26,41,6,8,14,32,33,10,13,16,20,23,27,35,40 --rivals 17,24,25 --games 192 --arms base,screen,pressure --seed 2030000000
python archetype_strategy_experiment.py test --memory Memoria_IA_v0100_Arquetipos.json.gz --artifact Aprendizado_Arquetipos_v0100.json --gameplay cards.gameplay.min.json --decks 7,26,41,6,8,14,32,33,10,13,16,20,23,27,35,40 --rivals 17,24,25 --games 8 --arms base,strict --seed 2040000000
```
A CLI também aceita memória privada .json.gz na opção --train e utiliza apenas train/calibration. Holdout e pressão adicional preservados separadamente, não usados na seleção/calibração. 15 testes focados aprovados (6 novos, 6 ciclo 5, 3 AppTests Streamlit), compilação e Ruff fatal sem falhas; Streamlit hospedado não testado. P1-6/P1-7 consolidação parcial, P1-15 ainda aberto quanto à meta competitiva.
