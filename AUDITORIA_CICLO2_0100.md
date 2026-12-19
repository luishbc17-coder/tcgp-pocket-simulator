# Auditoria v0.10.0 beta — ciclo 2
Data: 19/12/2026. Branch beta/aprendizado-0100; sem merge na produção.

| Item | Entrega |
|---|---|
| 9 | CombinedPilot separa erro de candidato especulativo de falha do motor, referência e invariantes. Exceções de programação não viram fallback. Schema combinado 2. |
| 10 | Busca de slot com default explícito; sem StopIteration se elemento desaparecer. |
| 11 | Chaves por conteúdo de situações, listas, rótulos, catálogo e política. Resultado e checkpoint da comparação vinculados ao contexto completo. Checkpoints anteriores de pilotagem não são reutilizados na UI; memórias continuam compatíveis. |
| 12 | Testes reais do motor, propagação de falhas, mutação de memória, divergência de identidade e equilíbrio do desenho. |
| 13 | AppTest Streamlit 1.68, navegação no web_app, comparação real de 96 partidas via widgets e invalidação após mudança no catálogo; fixtures sintéticas substituem rede externa e arquivos pessoais. Não é teste do ambiente de produção hospedado. |
| 29 | Uma única estimativa: diferença de taxas de vitória (empate = não vitória). Intervalos de Wilson para proporções discordantes, Bonferroni para global, confrontos e candidatos. Triagem requer >=100 pares por rival, assentos e ordem equilibrados, limite inferior global >=+3 p.p. e sem limite inferior por rival abaixo de -3 p.p. |
| 31 | Workflow no PR e beta: compilação, Ruff para erros fatais e suíte unittest. |

A triagem usa identidade das listas compiladas, política adversária, semente e offset. Os totais globais ponderam por partidas; a comparação de pilotagem usa mesmo número por rival. A incerteza é aproximada, não traduz probabilidade real no metagame. Sementes comuns não garantem trajetórias RNG iguais. Não promove modelos automaticamente. O método não mede melhoria de treino nesta etapa; o objetivo é evitar ganhos falsos e falhas mascaradas.

Testes locais: 171 execuções nas 31 suítes anteriores (incluem importações de classes de testes), mais 5 testes de validação e 3 testes Streamlit. Compilação e Ruff fatal passaram. Seis suítes históricas que estavam apenas no arquivo de referência foram restauradas para que a CI cubra o mesmo conjunto.

Pendências: verificar execução remota da CI, repetir em ambiente beta hospedado com catálogo real e memória autorizada; rever fallback de outras políticas e custo de processamento no próximo ciclo; refatoração e melhoria de aprendizado exigem benchmarks independentes e revisão arquitetural.

CI: primeira execução remota compilou e passou Ruff, mas a descoberta de testes encontrou nomes duplicados na raiz. Ajustado PYTHONPATH para deixar unittest inserir tests/ antes da raiz; nova execução remota necessária.
