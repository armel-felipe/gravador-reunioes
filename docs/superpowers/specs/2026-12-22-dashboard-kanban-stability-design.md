# Estabilidade do Kanban do painel

## Intenção

Mostrar cada pasta de evento uma única vez, no estado real mais recente do evento, e manter o disclosure **Detalhes do job** aberto durante os polls automáticos até a pessoa fechá-lo.

## Comportamento proposto

- Para cada nome de evento/pasta, escolher o job cuja entrada `events_state[event].updated_at` seja mais recente. Desempatar pelo `job.created_at`; quando faltar o horário do evento, usar `job.updated_at` e depois `job.created_at`.
- Escolher o estado canônico antes dos filtros de período/status. Um filtro não deve ressuscitar um job histórico depois que outro job mais recente já representa a pasta.
- Para eventos com estado terminal (`completed`, `completed_with_errors`, `failed`, `interrupted`), respeitar `events_state[event].status` mesmo se `current_stage` ainda guardar uma etapa antiga. Uma etapa atual só classifica estados não terminais.
- Persistir a abertura dos detalhes por nome de evento durante substituições do DOM causadas pelo polling. O disclosure fecha apenas quando a pessoa clicar para fechá-lo.
- Manter API, intervalo de atualização, filtros, cinco colunas, pendências e links de artefatos.

## Abordagens consideradas

- **Último `updated_at` do evento (escolhida):** reflete o estado mais recente de cada pasta e lida com retries que aparecem em vários jobs.
- **Job criado mais recentemente:** simples, mas não representa tão bem o último progresso individual do evento.
- **Mesclar estados de vários jobs:** rejeitada porque combina tentativas históricas e pode exibir etapa/artefato de execuções diferentes.

## Limites

Não altera o pipeline nem o formato da API, não cria ações para iniciar/retomar/mover jobs e não combina artefatos de jobs diferentes. Nomes de pasta são a identidade estável do card e do disclosure.

## Verificação

Cobrir com testes: seleção de um card pelo último `updated_at`, filtros aplicados após a seleção, prioridade de estado terminal sobre etapa antiga e persistência da abertura entre polls até o fechamento explícito. Conferir o resultado no navegador do Orca.
