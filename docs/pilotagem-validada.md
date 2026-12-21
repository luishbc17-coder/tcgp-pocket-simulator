# Pilotagem padrão validada — Montador

A v0.10.2 é a candidata selecionada após os painéis de 18.432 partidas
históricas e 9.216 partidas C2. O pacote privado original não faz parte do
repositório nem dos relatórios de comparação.

## Ativação

Em uma instalação de confiança, abra Montador → Opções avançadas →
Configurar IA, selecione o arquivo privado `IA_Privada_v0102.zip` e toque em
**Ativar IA validada**. O arquivo é verificado por SHA-256 e as entradas do
snapshot e o manifesto de fontes são validados antes de criar a política.
A v0.10.2 passa a ser a primeira opção de pilotagem da sessão. A política
Estratégica original continua disponível para comparação e contingência.

O arquivo é enviado ao servidor que hospeda o aplicativo. Não faça upload em
uma instalação na qual não confia. O marcador da sessão e os relatórios
contêm apenas a identidade da política, não seus pesos. A ativação não grava
o pacote no GitHub nem habilita o pacote automaticamente para outras sessões.
Após reinício do processo, a ativação de sessão pode ser necessária novamente.

Para uma instalação própria, o operador pode configurar a variável de ambiente
`TCG_PRIVATE_PILOT_BUNDLE` com o caminho privado, fora da árvore publicada,
para o pacote autorizado. Sem o pacote validado, não há v0.10.2: o Montador
exibe a contingência. O conteúdo privado nunca deve ser incluído no repositório.

## Escopo

O padrão se aplica às simulações de montagem, evolução, confirmação e comparação
do Montador. As rotas históricas de treino/benchmark e o identificador
`strategic` não são reatribuídos à nova campeã. A triagem que usa a campeã roda
no processo verificado, sem transferência de pesos aos subprocessos. A seleção
simétrica usa a mesma pilotagem em ambos os lados; outras políticas podem ser
fixadas para os adversários nas opções avançadas.

O SHA do arquivo estatístico atualizado foi incluído no manifesto verificado;
a compatibilidade com snapshots anteriores é restrita aos hashes originais
conhecidos. A validação da política continua exigindo a identidade exata do
pacote. Resultados simulados não garantem desempenho em partidas humanas.
