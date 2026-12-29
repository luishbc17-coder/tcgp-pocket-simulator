# Memória cumulativa da IA (experimental)

Dados versionados e preservados no Git, em branch separada do aplicativo.
`manifest.json` registra a origem, hashes SHA-256, contagens e esquemas.

- `training/paired-v1`: comparações de ações legais (lote 300 em diante);
  somente fit de desenvolvimento, com a divisão por seed preservada.
- `training/terminal-v1`: exemplos históricos 195/215/260 de valor terminal;
  esquema e rótulo distintos, não misturar com vantagem pareada.
- `diagnostics` e `evaluation`: auditoria e holdouts, nunca treinamento automático.
- `models`: checkpoints de referência/experimentais, nenhuma promoção.

Para validar e reconstruir, use `tools.memory305` no ramo de código.
Não são transcrições integrais de partidas; são os exemplos realmente
retidos pelos workflows. Dados anteriores não localizados não são inventados.
