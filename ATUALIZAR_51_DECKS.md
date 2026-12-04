# TCG Pocket Lab: os 51 decks disponíveis para teste técnico

Este é o lote dos nove decks que faltavam. As receitas de 20 cartas são as originais. As quatro listas que usam mais de um tipo de Energia passam a funcionar com a Zona multicolorida. O lote é baseado no commit publicado `9ebbff2bad8cb059bfa1f55a41f950c3b380229d`, que já contém os quatro lotes anteriores.

## Instalar e verificar

Extraia o ZIP e suba juntos na raiz do GitHub os **13 arquivos Python**. Os demais arquivos são guias e resultados. O cabeçalho continua **v0.9.15**. Em **Mais → Diagnóstico**, procure **Pacote 51 decks** e clique em **Baixar e comparar dados gameplay**. A contagem usa o catálogo recebido pelo app, por isso pode mudar com novas cartas.

Na base consultada em 4/12, **1.559 de 3.377 IDs** têm regras reconhecidas. **51 de 51 decks cadastrados** estão prontos para simulação técnica. Isso não significa que todas as cartas do Pocket estejam implementadas, que todo ataque seja pagável na receita original, nem que o simulador estime taxas de vitória do ranqueado. A v0.9.15 continua experimental.

## Replays das nove novas listas

Em **Meu deck**, carregue a lista da esquerda. Em **Duelo**, escolha o adversário, selecione **Planejadora v0.9.15** e execute a **partida de depuração** com a semente abaixo. Os eventos de referência estão em `REPLAYS_51_DECKS.json`.

| Meu deck | Adversário | Semente |
| --- | --- | ---: |
| Giratina ex / Dragonair | Hoopa ex / Mega Absol ex | 20261204 |
| Dragonair / Mega Rayquaza ex | Hoopa ex / Mega Absol ex | 20261209 |
| Dedenne ex / Indeedee ex | Hoopa ex / Mega Absol ex | 20261210 |
| Mega Garchomp ex / Dragonair | Solgaleo ex / Melmetal | 20261219 |
| Alolan Exeggutor ex / Ribombee | Hoopa ex / Mega Absol ex | 20261204 |
| Mega Gardevoir ex / Mega Diancie ex | Hoopa ex / Mega Absol ex | 20261205 |
| Mega Skarmory ex / Mantyke | Solgaleo ex / Melmetal | 20261212 |
| Mega Dragonite ex / Suicune ex | Hoopa ex / Mega Absol ex | 20261225 |
| Mega Venusaur ex / Venusaur | Hoopa ex / Mega Absol ex | 20261217 |

A rodada integrada executou **2.016 partidas auditadas** nas duas políticas, sem falhas. Testei os nove replays na interface local do Streamlit. A suíte passou com **791 testes e 9 subtestes**. Veja os arquivos `LOTE_*.md` e `ZONA_ENERGIA_MULTICOLORIDA.md` para regras, fontes e casos específicos não verificados no cliente oficial.
