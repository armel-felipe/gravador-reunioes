# Nome da pasta nos detalhes do painel

## Intenção

Permitir que a pessoa copie o nome exato da pasta de evento para usá-lo em comandos, mesmo quando o evento ainda não tem um job.

## Comportamento

- Todo cartão mostra **Pasta do evento** dentro de **Detalhes do job**, com o `eventName` literal, incluindo data, horário, maiúsculas, underscores e sufixo.
- O disclosure existe também para cartões de eventos pendentes sem job. Nesses casos, mostra o nome da pasta; ID, atualização e etapas continuam ausentes.
- Os metadados existentes e a persistência do disclosure entre polls permanecem inalterados.

## Abordagens

- **Incluir a pasta na lista existente de metadados (escolhida):** reaproveita o disclosure e o layout atuais; como o nome da pasta sempre existe, os detalhes também são renderizados em cartões sem job.
- **Exibir a pasta diretamente no cartão:** rejeitada porque repete informação visual e não segue o pedido de colocá-la nos detalhes.

## Limites

Não altera API, filtros, estado dos jobs nem comandos. O valor exibido deve ser o nome exato recebido pelo renderizador, sem normalização de título ou formatação.

## Verificação

Testar cartão com job e cartão pendente sem job, confirmando o texto literal da pasta dentro do disclosure. Atualizar a documentação do painel e registrar a mudança no roadmap.
