# Auditoria P0 — TCG Pocket Lab v0.10.0 beta

Base inspecionada: commit `d27eccd9a8158f016f207aca1feb533d63f7a57b` da PR #1.
Objetivo: integridade funcional e reprodutibilidade, não aumentar artificialmente taxas de vitória.
Sem merge ou deploy em produção.

| Item | Diagnóstico | Correção/garantia |
|---|---|---|
| 1. Sintaxe em specialist | Não reproduzido no HEAD | Compilação e instanciação do especialista em teste de regressão. |
| 2. Importação de memória 0.9.24 | Não reproduzido no HEAD; já aceitava a versão atual | Contrato compartilhado em memory_versions; validação explícita de perfil e testes das dez versões suportadas (0.9.21.2 a 0.9.24). |
| 3. Divergência da prova de vitória | Confirmado por injeção de prova inválida e prova não terminal; antes a exceção podia interromper a partida após mutação | Execução transacional: snapshot para rollback, restauração do tabuleiro, mãos, baralho, RNG, log, trace e diagnóstico; fallback à política anterior; divergências contadas e exibidas na UI. Erros de invariantes e falhas inesperadas continuam visíveis. |
| 4. Argumentos de can_pay_energy | Incompatibilidade de assinatura não reproduzida nas chamadas estáticas inspecionadas; dois argumentos são suportados para estimativa | Teste de vinculação à assinatura e de custo tipado, tributo Sticky Membrane e desconto Barry. Nenhuma alteração na regra de energia. |
| 5. Teste de versão antiga | Confirmado nas quatro suítes históricas do ZIP; não estavam no HEAD | Restauradas as quatro suítes, comparando a versão exportada com a constante de contrato. Testes de compatibilidade continuam exigindo leitura das versões antigas. |

## Execução de prova

A busca segue usando exclusivamente as informações permitidas. O snapshot completo existe para restaurar o estado **se a execução de uma prova já escolhida divergir**; ele não alimenta a escolha da ação. Só incrementamos a métrica de prova concluída após vitória confirmada e auditoria do estado. Um erro de invariante não é convertido em sucesso nem ignorado. A política não tenta uma segunda prova após divergência.

Os identificadores de política de finalização e integração mudam (schema 2) para evitar reaproveitar checkpoints/resultados do comportamento anterior. As memórias de abertura, desenvolvimento, treinamento e os pesos anteriores permanecem compatíveis. Checkpoints de comparações de schema antigo precisam ser refeitos; não se deve misturar suas séries com o novo identificador.

## Validação

- Testes novos: `PYTHONPATH=.:tests python -m unittest test_audit_p0 -v`.
- Regressão: `PYTHONPATH=.:tests python -m unittest discover -s tests -v`.
- Compilação: `python -m compileall -q .`.
- Leitura local de duas memórias reais (100.000 situações cada, 1.516 e 2.393 rótulos), incluindo teste em cópia em memória com o identificador 0.9.24. Nenhum arquivo privado alterado ou enviado ao GitHub.
- Suite reconstruída a partir de arquivos verificados pelo SHA do HEAD e testes históricos do ZIP, sem clone Git completo. A integração real do Streamlit está reservada para o próximo ciclo.

### Resultado da execução local concluída

- **171 execuções de teste em 31 suítes, todas aprovadas**, incluindo as oito novas verificações P0 e as quatro suítes históricas restauradas. Executadas separadamente por módulo em paralelo, com código de saída zero em cada uma. Seis suítes antigas extras do ZIP foram testadas localmente sem fazer parte deste PR.
- 2.048 partidas auditadas em quatro confrontos sintéticos (256 sementes por braço e confronto): módulo finalizador e integrado antes/depois. 1.024 pares com resultados individuais e diagnósticos idênticos; 717 provas concluídas em cada braço; zero divergências naturais ou falhas de execução na amostra. Injeção deliberada de falha confirmou o rollback em testes unitários. Isso mede preservação do comportamento, não força competitiva nem ausência universal de bugs.
- A compilação e os testes de assinatura passaram; o código publicado permanece na branch beta. Teste E2E em Streamlit, arquitetura, performance e demais prioridades P1–P3 permanecem pendentes.
