# Auditoria 6.1 (v0.10.1)

Revisão auditada: `aa3bd0bddece274ed69e5f406be0fc6a2e8e86cc`.

## Achado P0: proveniência de execução
A pasta local usada pelo ciclo 6 continha duas divergências entre 39 módulos observados (importação inicial e amostragem em execução).
- sequence_pilot.py: 76cbbca6a1cccdbeed796f672803b6d00f11cff4 local vs 2636d102fdd17b03771774c0cc9f6c3709b58996 GitHub. Diferenças de comportamento.
- action_adaptive.py: 8e5caf0da2c6a28605c7abe22a2b2d45a91240a9 local vs 18a9aaa797c65a0ba13c88f8fddfc4ed2c3f9321 GitHub. Diferenças no treinamento. Paridade observada ao substituir apenas esse módulo adicional, com o modelo congelado.
Reexecutamos o mesmo protocolo em uma cópia isolada com todos os 39 módulos conferidos. Os quatro arquivos de entrada tiveram os mesmos SHA-256 originais. O manifesto cobre os módulos observados, não toda a árvore de dependências ou o ambiente.

## Resultados (mesmas sementes; reprodução, não novo holdout)
| Lote | Pares | Ganhos | Perdas | Delta p.p. |
|---|---:|---:|---:|---:|
| 3400000000 | 1640 | 24 | 5 | +1.1585 |
| 3500000000 | 1640 | 28 | 5 | +1.4024 |
| Total | 3280 | 52 | 10 | +1.2805 |

Referência 1667/3280; candidata 1709/3280. IC pareado conservador aproximado de 95%: [0.5559, 2.0012] p.p. CPU +23.84%. Grupos Glaceon: 99 vs 98 vitórias/240; diferença -0.4167 p.p., inconclusiva. Em comparação com o relatório anterior, 23 resultados da referência, 28 da candidata e 184 registros de busca diferiram. O +1.40 p.p. anterior não deve ser apresentado como evidência referente ao commit auditado. O ganho acumulado de +3.18 p.p. ainda requer revalidação de proveniência.

As duas reexecuções após correção da primeira divergência coincidiram com as duas reexecuções após correção da segunda divergência, excluídos tempos CPU. Dados privados conservados na memória da auditoria. Seis testes de busca, seis de seleção/coleta e dois de integridade aprovados localmente. A execução anterior do GitHub Actions encontra-se concluída com sucesso.

## Preflight
A partir da revisão auditada (com o verificador e manifesto desta auditoria disponíveis), executar:
    python benchmark_integrity.py --root . --manifest manifest_ciclo6.json

Exemplo de comando da reprodução com os artefatos privados previamente recuperados:
    OPENBLAS_NUM_THREADS=1 python reply_search.py --memory Memoria_IA_v0100_Arquetipos.json.gz --catalog cards.json --artifact Aprendizado_Arquetipos_v0100.json --value Aprendizado_Sequencias_v0100.json --output Resultado_A.json.gz --workers 7
    OPENBLAS_NUM_THREADS=1 python -c 'import reply_search as s; s.BASE=3500000000; s.main()' --memory Memoria_IA_v0100_Arquetipos.json.gz --catalog cards.json --artifact Aprendizado_Arquetipos_v0100.json --value Aprendizado_Sequencias_v0100.json --output Resultado_B.json.gz --workers 7

SHA-256:
- memória: c3b3c13926ab5aef1f3aaff865beb96ddb0abfd16b20af0f63b1fcda81e5efd1
- catálogo: 8ef44d1a0d43ce2dbcce25d602617ce22432962216cd2bb2700482fc4232bed5
- aprendizado: 329bf958dbce1ad947265f4944de1d1c2f11e166eb8f8d3d2d354c5e12bb69
- valor: 0a463fe922b4719368994e07982f47d14a6c92a65709dceb2451e65e04283ea8

## Pendências
P0: testes completos de paridade, verificar correspondência de índice/ação; investigar isolamento de informações e instrumentação duplicada. P1: logs por instância, configuração explícita do seletor, manifesto de catálogo e dimensões, CI na main (workflow beta atualmente só push beta/** e pull_request), análise de poder. P2: reorganização de módulos/testes e documentação. Ausência de gitignore, pyproject.toml, CONTRIBUTING.md e LICENSE confirmada para a revisão auditada. Decisão sobre licença deve considerar direitos de terceiros e escopo do projeto.
Nenhuma alteração na política estável. Não promover apenas com a reprodução das sementes já examinadas. A etapa 6.2 deve priorizar controles de identidade e testes antes de novas hipóteses.
