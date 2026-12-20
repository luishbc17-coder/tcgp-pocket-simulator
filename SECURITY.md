# Segurança e dados privados

Guarde credenciais nos segredos do ambiente e mantenha os backups e os dados
de treino fora do repositório. Para testes locais, use private_inputs e
private_runs. Antes de enviar mudanças, confira os arquivos preparados com
`git diff --cached --name-only`. O .gitignore não protege arquivos já rastreados.

Não anexe memórias, chaves, partidas privadas ou pesos a issues, logs públicos
ou relatórios compartilhados. Se uma credencial for exposta, revogue-a
e substitua-a. Informe o responsável pelo projeto por canal privado.

Use o upload de backups apenas em uma instalação de confiança.
