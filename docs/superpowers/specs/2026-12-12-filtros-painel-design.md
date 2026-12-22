# Filtros do painel: status múltiplo e intervalo de datas

## Intenção

Facilitar a localização de jobs e eventos no painel, que hoje aceita somente um status e um único dia.

## Abordagens consideradas

- **Seletor compacto com caixas de seleção (escolhida):** mantém a barra enxuta e permite marcar vários status com controles explícitos e acessíveis.
- **Lista de caixas sempre visível:** mais imediata, mas ocupa espaço vertical, especialmente em telas pequenas.

## Comportamento proposto

- Substituir o status único por um seletor compacto, acessível por teclado, com uma caixa por status.
- Nenhum status selecionado significa todos; múltiplos status são combinados com OR.
- Incluir campos de data **De** e **Até**, inclusivos; qualquer extremo pode ficar em branco para criar um intervalo aberto.
- O intervalo de datas e os status selecionados são combinados com AND.
- Datas continuam sendo extraídas do prefixo do nome do evento. Intervalo invertido não retorna eventos.
- Preservar a filtragem de jobs agregados e a restrição seletiva de `events_state`, participantes e artefatos aos eventos correspondentes.
- Aplicar filtros localmente aos dados do painel, sem alterar API, polling ou persistência dos valores entre sessões.
- Manter layout responsivo e rótulos associados aos controles.

## Escopo e validação

Alterar `server/dashboard/index.html`, `dashboard.css`, `dashboard.js`, `dashboard_filters.js` e seus testes. Atualizar `README.md`, `mapa.md` e `ROADMAP.md`. Validar combinações de status, limites inclusivos/abertos de data, filtros combinados, datas inválidas e eventos agregados; rodar as suítes Python e Node documentadas.
