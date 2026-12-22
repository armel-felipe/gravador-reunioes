# Design: Pendências no dashboard

## Intenção

Mostrar no painel quais eventos ainda precisam chegar à etapa de notas. O processamento continua sendo iniciado manualmente pelo chat; o painel não ganha controles para iniciar ou retomar jobs.

## Abordagens

- **Seção separada “Pendentes” (escolhida):** torna o backlog visível sem misturá-lo ao histórico de jobs.
- **Misturar pendências na lista de jobs:** descartada porque eventos sem job passariam a parecer execuções registradas e complicariam filtros e estados.

## Desenho

- Adicionar à resposta usada pelo painel a lista de eventos que têm áudio WAV e ainda não têm notas Markdown, reutilizando `scripts.pendentes.eventos_pendentes`.
- Exibir uma seção “Pendentes” separada, com contagem e nomes dos eventos; mostrar estado vazio quando não houver itens.
- Excluir da seção os eventos já presentes em jobs não terminais (`queued`, `running` ou `awaiting_speaker_review`), pois eles já aparecem na lista de processamentos. Eventos sem notas cujo job falhou ou foi interrompido continuam pendentes.
- Atualizar a seção no mesmo ciclo de atualização do painel. Não criar ação para iniciar processamento, nem alterar o fluxo manual existente.

## Limites e validação

- Manter o painel local e a arquitetura atual, sem dependências novas.
- Preservar os filtros e a apresentação dos jobs existentes.
- Cobrir a API e a interface com testes para eventos sem notas, eventos já processados, eventos sem áudio e eventos associados a jobs ativos ou encerrados.
- Preservar alterações locais já existentes nos arquivos do projeto.
