# Lotes Planta: Alolan Exeggutor ex e Mega Venusaur ex

As listas **Alolan Exeggutor ex / Ribombee** e **Mega Venusaur ex / Venusaur** foram liberadas com as receitas originais, 20 cartas de cada lado e Zona somente Planta.

## Alolan Exeggutor ex / Ribombee

- **Ribombee C1-015:** Honey Gather cria um Item Mel Doce temporário direto na mão. Não busca carta e não altera a lista original. Cada Ribombee pode gerar um por turno, respeitando o limite da mão. Mel Doce escolhe um Pokémon próprio e cura 20 por cara, lançando moeda até a primeira coroa. A edição colecionável Mel Doce C1-119 também é reconhecida, mas não foi acrescentada à receita do preset.
- **Exeggcute A1a-001:** Growth Spurt liga uma Energia Planta ao atacante; o custo é uma Incolor. Não causa dano.
- **Alolan Exeggutor ex C1-005:** Long-Neck Hammering causa 100 no Ativo e 50 a um Pokémon aleatório do Banco adversário, sem Fraqueza no Banco.
- **Celebi B3-004:** Time Recall dá acesso, enquanto Celebi está em jogo, aos ataques das cartas que de fato estão abaixo do Pokémon evoluído, com o custo original de cada ataque. Uma fase pulada pelo Doce Raro não aparece na pilha.

Interação a verificar no cliente: o texto público de Ribombee não detalha o que ocorre quando Mel Doce gerado é devolvido ao baralho. O simulador o mantém identificado como carta temporária da partida, inclusive se embaralhada nela por um efeito, sem expiração inventada nem inclusão na lista de partida. Essa interação específica com Copycat/Mars não foi corroborada no cliente oficial.

## Mega Venusaur ex / Venusaur

- **Ivysaur B1a-002:** Synthesis liga duas Energias Planta ao atacante, sem causar dano.
- **Mega Venusaur ex B1a-004:** Critical Bloom causa 120 e deixa o Ativo adversário Envenenado e Adormecido; entram em vigor as proteções e a Checagem Pokémon já modeladas.
- **Venusaur C1-003:** Sunny Heal cura até 30 do Ativo próprio uma vez por turno por usuário, mesmo com Venusaur no Banco. A cura não remove as Condições Especiais.

Cartas: [Ribombee](https://raw.githubusercontent.com/PocketDecks/pokemon-tcg-pocket-cards/main/images/webp/cards/c1/015.webp), [Mel Doce](https://raw.githubusercontent.com/PocketDecks/pokemon-tcg-pocket-cards/main/images/webp/cards/c1/119.webp), [Celebi](https://raw.githubusercontent.com/PocketDecks/pokemon-tcg-pocket-cards/main/images/webp/cards/b3/004.webp), [Alolan Exeggutor ex](https://raw.githubusercontent.com/PocketDecks/pokemon-tcg-pocket-cards/main/images/webp/cards/c1/005.webp), [Ivysaur](https://raw.githubusercontent.com/PocketDecks/pokemon-tcg-pocket-cards/main/images/webp/cards/b1a/002.webp), [Mega Venusaur ex](https://raw.githubusercontent.com/PocketDecks/pokemon-tcg-pocket-cards/main/images/webp/cards/b1a/004.webp) e [Venusaur](https://raw.githubusercontent.com/PocketDecks/pokemon-tcg-pocket-cards/main/images/webp/cards/c1/003.webp).

## Verificação

240 partidas auditadas sem falhas entre as duas listas e cinco oponentes, com metade das partidas na IA Estratégica e a outra metade na IA Planejadora. Registro integral de sementes em `VALIDACAO_ULTIMOS_PLANTA.json`.

- **Alolan Exeggutor ex / Ribombee** contra **Mega Venusaur ex / Venusaur**, IA Estratégica, semente **20261125**: Honey Gather, 20 de cura com Mel Doce, Growth Spurt herdado com Time Recall e 50 no Banco com Long-Neck Hammering.
- **Mega Venusaur ex / Venusaur** contra **Alolan Exeggutor ex / Ribombee**, IA Estratégica, semente **20261119**: aparecem Synthesis, Critical Bloom e cura com Sunny Heal.
