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

A memória admite até 50 mil rótulos de ação e 100 mil observações. O treino dá prioridade a derrotas nos replays e distribui novos casos conforme a cobertura e os efeitos disponíveis. As ações ainda são energia, recuo, apoiadores e táticas. A busca Monte Carlo fica para uma etapa posterior.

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
