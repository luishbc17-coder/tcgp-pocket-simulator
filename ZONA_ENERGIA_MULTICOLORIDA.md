# Zona de Energia multicolorida

O editor continua aceitando um, dois ou três tipos, sem tipos repetidos. No motor, a Zona gera uma Energia em cada turno elegível, e exibe o próximo tipo. Quem começa ainda não pode anexar manualmente no primeiro turno da partida. Anexar usa o tipo gerado, não uma escolha arbitrária do jogador. A semente reproduz os sorteios; nos decks de um tipo, a Zona não consome sorteios extras.

Para as listas de dois ou três tipos, o simulador faz sorteios uniformes e independentes entre os tipos habilitados. É uma hipótese explícita para simulação técnica: não temos documentação do algoritmo interno do cliente oficial. Os efeitos que dão Energia adicional não consomem a ligação manual. Rainbow Cave usa a próxima Energia da fila no lugar da disponível, registra o descarte e só pode ser usado uma vez por turno, antes de consumir a Energia disponível.

A decisão de anexo para decks multicoloridos considera o tipo disponível, custos coloridos, Energias já ligadas e evoluções em mãos. A Planejadora conserva a verificação de vitória imediata e não promete a mesma busca de Energias futuras que faz em listas de um tipo. “Pronto para teste” significa que o simulador aceita a lista original e executa suas regras implementadas; não que todo ataque seja pagável com a configuração escolhida, nem que a estimativa seja competitivamente calibrada.

Fontes: [FAQ oficial de regras de batalha Pocket](https://support.pokemon.com/hc/en-us/articles/38906248102292-Pok%C3%A9mon-TCG-Pocket-Battle-Rules-FAQ) e [carta Rainbow Cave B4-155](https://raw.githubusercontent.com/PocketDecks/pokemon-tcg-pocket-cards/refs/heads/main/images/webp/cards/b4/155.webp).
