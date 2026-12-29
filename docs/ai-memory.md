# Memória cumulativa da IA

O ramo exclusivo `memory/experience-v1` preserva dados históricos e modelos
sem aumentar o checkout normal do aplicativo. A criação inicial não roda
nenhuma partida nova. O arquivo `manifest.json` inventaria cada arquivo, origem,
hash SHA-256, papel e contagens. O ramo deve ser avançado por commits normais;
não force-push, não apague o histórico, não misture avaliação com treinamento.

## Esquemas de experiência

- **Terminal-value-66-v1 (195, 215, 260):** 66 features e resultado terminal
  da trajetória. Carregador `terminal_batches`, que exige roster autorizado.
  A soma refere-se às partidas das três rodadas, não ao total de partidas
  integrais preservadas. Os arquivos contêm os exemplos retidos pelos coletores.
- **Paired-advantage-45x19-v1 (300+):** contexto público/próprio, diferença
  entre ação alternativa e referência, placar pareado. O carregador
  `paired_examples` verifica referência, roster, seeds e hashes. O split
  `seed % 5 == 0` continua desenvolvimento (não fit).
- **Diagnostics/evaluation:** relatórios, registros de alternativas sem
  features compatíveis e confrontos reservados. Somente auditoria.
- **Models:** checkpoints congelados. Nenhuma promoção automática.

## Próximos lotes

Para usar a memória em CI, faça checkout da branch de dados em um caminho
separado com depth 1, registrando o commit exato. Importe
`from tools.memory305 import paired_examples, terminal_batches`.
Para o modelo de vantagem pareada, passe somente os exemplos de fit retornados
por `paired_examples` à função de ajuste. Novas experiências precisam ser
coletadas em roster de treinamento e seeds novas; nunca holdout.

```sh
python -m tools.memory305 validate /path/to/archive
python -m tools.memory305 rebuild /path/to/archive --out candidate-memory.json
python -m tools.memory305 append-paired /path/to/archive /path/to/new-train \
  --run RUN_ID --stage STAGE --start FIRST_SEED --count BASELINE_GAMES
```

O comando append foi definido para os próximos lotes de mesmo esquema,
referência e roster. Depois da validação, registre um commit de dados (sem
reescrever histórico). Resultados de validação e versões reprovadas são
preservados como auditoria, não como decisões aprovadas. O rebuild inicial
verifica a equivalência dos coeficientes com o checkpoint 300 já existente.
Para uma referência/roster/esquema diferente, crie um novo domínio explícito
de memória e um novo split, não converta rótulos implicitamente.

A memória não contém trajetórias completas, cartas ocultas ou uma garantia
de que todos os artefatos de versões anteriores a 190 ainda existem.
