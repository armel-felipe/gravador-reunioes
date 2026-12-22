# Manifestos de eventos removidos

## Intenção

Evitar que o painel apresente como concluídos eventos cujas pastas foram removidas e manter essa remoção registrada no manifesto do job.

## Abordagens consideradas

- **Reconciliação persistente por evento (escolhida):** ao listar jobs, marcar como `deleted` eventos terminais cujo diretório não existe; persistir no manifesto e filtrar do painel.
- **Ocultar somente na resposta do painel:** corrigiria a tela, mas deixaria o manifesto indicando `completed`, sem registrar a remoção. Rejeitada porque o usuário pediu explicitamente o estado `deleted` como regra.

## Comportamento proposto

- Em leituras de status, reconciliar manifestos confinados sob `99_material/.processamento/jobs/`.
- Marcar `events_state[event].status` como `deleted` quando o job/evento não está ativo e a pasta `99_material/<evento>/` não existe.
- Marcar o job como `deleted` quando todos os seus eventos estiverem `deleted`; em jobs com vários eventos, preservar os eventos existentes e atualizar somente os removidos.
- Não converter em `deleted` eventos ativos nem eventos cuja pasta ainda existe, incluindo os que apenas perderam o áudio após retenção.
- O painel não exibe eventos com estado `deleted`; jobs sem eventos visíveis também não aparecem. As rotas seguras de artefatos continuam retornando 404 quando os arquivos não existem.
- Preservar o manifesto como histórico; não apagar jobs, eventos, notas ou transcrições.

## Escopo e validação

Alterar `scripts/job_status.py`, `server/dashboard.py` e testes correspondentes. Cobrir pasta ausente em job concluído, job ativo, job com vários eventos, pasta existente sem WAV e ocultação seletiva no painel. Atualizar `README.md`, `mapa.md` e `ROADMAP.md`; executar as suítes Python e Node documentadas.
