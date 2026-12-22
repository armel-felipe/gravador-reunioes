# Design: Kanban compacto no dashboard

## Intenção

Modernizar a leitura do dashboard de processamento com a direção **Kanban operacional** escolhida pelo usuário: mostrar mais eventos por tela e deixar claro em que etapa cada evento está, sem mudar o fluxo de processamento manual.

## Abordagens

- **Kanban aberto:** cartões maiores, com mais espaço para detalhes; descartado porque dá menos visibilidade simultânea ao volume de eventos.
- **Kanban operacional compacto (escolhido):** cinco colunas, cartões curtos e status/etapa em texto; escolhido por equilibrar densidade e leitura rápida.
- **Manter a lista linear atual:** descartada porque não atende ao pedido de uma aparência mais Kanban.

## Desenho

- Organizar cartões por evento nas colunas **Aguardando**, **Em andamento**, **Revisão**, **Concluído** e **Com atenção**.
- Em **Aguardando**, distinguir visual e textualmente pendências sem job de jobs `queued`; usar **Em andamento** para etapas ativas; **Revisão** para revisão de falantes; **Concluído** para `completed`; e **Com atenção** para `completed_with_errors`, `failed` e `interrupted`.
- Se um `pending_event` também estiver em um job que continua visível após os filtros, renderizar apenas o cartão do job em sua coluna de estado. Se o filtro ocultar esse job, manter o cartão pendente em **Aguardando**, sem deixar a pendência ser ocultada pelo filtro.
- Cada cartão mantém nome do evento, data/hora quando disponível, estado ou etapa atual, erro quando existir e links de transcrição/notas disponíveis.
- Preservar o tema escuro, os tokens semânticos já usados e os filtros locais de período/status. Manter a seção de pendências independente dos filtros, conforme comportamento atual.
- Em desktop, apresentar as cinco colunas lado a lado; em tablet, distribuir em três colunas; em telas estreitas, empilhar as colunas sem overflow horizontal da página.
- Manter o polling de três segundos e a atualização manual. O quadro é somente para consulta: sem drag-and-drop, edição de estado ou ações para iniciar/retomar jobs.

## Limites e validação

- Preservar API, regras de processamento e dependências; não alterar o contrato de `/api/jobs` se os dados atuais forem suficientes.
- Manter acessibilidade por teclado, foco visível e rótulos textuais para os estados, sem depender somente da cor.
- Cobrir renderização das colunas, contagens, eventos sem dados e filtros com testes; validar desktop e mobile.
- Atualizar `README.md`, `mapa.md` e `ROADMAP.md` após a implementação, conforme a governança do projeto.
