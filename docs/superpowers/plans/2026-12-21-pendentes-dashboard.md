# Pendências no dashboard Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Mostrar em uma seção separada do dashboard os eventos que ainda precisam de notas, sem iniciar o processamento pela interface.

**Architecture:** Acrescentar `pending_events` à resposta existente de `GET /api/jobs`, usando a regra canônica de `scripts.pendentes.eventos_pendentes` e removendo eventos já cobertos por qualquer job ativo, inclusive os que excederem os 20 jobs exibidos. O dashboard renderiza a lista no polling atual; a seção fica fora dos filtros de jobs.

**Tech Stack:** Python, FastAPI, pytest, HTML/CSS/JavaScript nativo, Node `node:test`.

**Spec:** `docs/superpowers/specs/2026-12-21-pendentes-dashboard-design.md`

## Global Constraints

- Evento pendente tem áudio WAV em `audio/` e não tem arquivo Markdown em `notas/`.
- Eventos em jobs `queued`, `running` ou `awaiting_speaker_review` não aparecem na lista de pendentes; permanecem na lista atual de processamentos.
- Eventos sem notas de jobs falhados ou interrompidos permanecem pendentes.
- O processamento continua manual e iniciado pelo chat; não adicionar controles nem dependências.
- Preservar filtros e comportamento atuais dos jobs.
- Atualizar `README.md`, `mapa.md` e `ROADMAP.md` conforme a governança do projeto.
- Preservar todas as alterações locais já existentes; não fazer stage ou commit automático de arquivos que também contenham trabalho anterior do usuário.

## Review Focus

- **Material vazio ou ausente:** a API deve responder com `pending_events: []`, sem falhar; cobrir com teste de API.
- **Evento com notas ou sem WAV:** não deve entrar na lista; cobrir ambos no teste de API.
- **Evento ativo em lote, inclusive além dos 20 jobs exibidos:** excluir da lista se o job ou o estado do evento for não terminal; cobrir com teste de API.
- **Evento falho/interrompido sem notas:** deve continuar pendente; cobrir os dois estados no teste de API.
- **Filtros locais de jobs:** não devem ocultar a seção de pendências; verificar no contrato do dashboard que a lista é renderizada diretamente do payload, sem passar pelo filtro de jobs.

---

### Task 1: Expor pendências na API

**Files:**
- Modify: `server/dashboard.py`
- Modify: `scripts/job_status.py`
- Test: `server/test_dashboard.py`

**Interfaces:**
- Consumes: `scripts.pendentes.eventos_pendentes(material_dir: str) -> list`
- Produces: `GET /api/jobs` inclui `pending_events: list[str]`, ordenada como a função canônica de pendências.

- [x] **Step 1: Escrever testes de API que falham**

Adicionar testes em `server/test_dashboard.py` para confirmar que:

1. Um evento com WAV e sem notas aparece em `pending_events`, mesmo sem manifesto de job.
2. Eventos com notas ou sem WAV não aparecem.
3. Um evento em job/estado ativo (`queued`, `running` ou `awaiting_speaker_review`) não aparece, mesmo que esse job fique além do limite dos 20 exibidos; eventos com job `failed` ou `interrupted` continuam aparecendo.
4. Sem eventos (incluindo material ainda inexistente), a resposta contém lista vazia.

- [x] **Step 2: Executar os testes novos e confirmar a falha**

Run: `.venv/bin/python -m pytest server/test_dashboard.py -k pendente -v`

Expected: FAIL porque `pending_events` ainda não é retornado pela API.

- [x] **Step 3: Implementar `pending_events` em `server/dashboard.py`**

Permitir `limit=None` em `list_recent_job_statuses` para retornar todos os estados internamente sem alterar o limite padrão. A API usa essa lista para montar o conjunto completo de eventos ativos e então mantém apenas os 20 jobs atuais no payload. Importar `eventos_pendentes`, tratar raiz de material inexistente como lista vazia e anexar ao payload somente pendências fora do conjunto ativo.

- [x] **Step 4: Executar testes de API do dashboard**

Run: `.venv/bin/python -m pytest server/test_dashboard.py -v`

Expected: todos os testes do dashboard passam.

### Task 2: Renderizar a seção e atualizar documentação

**Files:**
- Modify: `server/dashboard/index.html`
- Modify: `server/dashboard/dashboard.js`
- Modify: `server/dashboard/dashboard.css`
- Modify: `server/test_dashboard.py`
- Test: `server/dashboard/dashboard.test.js`
- Modify: `README.md`
- Modify: `mapa.md`
- Modify: `ROADMAP.md`

**Interfaces:**
- Consumes: `pending_events: list[str]` de `GET /api/jobs`.
- Produces: seção independente “Pendentes”, com `id="pending-count"` e `id="pending-events"`, atualizada no mesmo polling dos jobs.

- [x] **Step 1: Estender os testes de contrato da página**

Em `test_painel_retorna_html_com_contrato_basico`, afirmar a presença de `id="pending-count"` e `id="pending-events"`. Em `server/dashboard/dashboard.test.js`, executar o script real com um DOM mínimo: `renderiza contagem e nomes de pending_events` afirma contagem `"2"` e os dois nomes; `renderiza estado vazio de pending_events` afirma contagem `"0"` e a mensagem `Nenhum evento pendente.`.

- [x] **Step 2: Executar os testes de contrato e confirmar a falha**

Run: `.venv/bin/python -m pytest server/test_dashboard.py -k painel -v`

Expected: FAIL porque o HTML ainda não implementa a seção.

Run: `node --test server/dashboard/dashboard.test.js`

Expected: FAIL porque o script ainda não renderiza `pending_events`.

- [x] **Step 3: Implementar a seção na interface**

Adicionar a seção “Pendentes” em `index.html`; implementar `renderPendingEvents(events)` em `dashboard.js` para preencher `#pending-count` e `#pending-events` com contagem, nomes e mensagem de lista vazia; chamar a função a cada resposta do polling. Adicionar estilos coerentes e responsivos em `dashboard.css`. Renderizar diretamente a lista de pendências, sem aplicar os filtros de jobs. Atualizar o identificador de versão dos assets no HTML.

- [x] **Step 4: Atualizar README, mapa e roadmap**

Documentar no README a seção e sua atualização automática, registrar no mapa o novo campo da API e a seção do painel, e adicionar a mudança como R-026 concluída no histórico do ROADMAP, preenchendo validação com os resultados reais.

- [x] **Step 5: Executar validação completa**

Run: `.venv/bin/python -m pytest scripts/ server/ native_host/ -v`

Expected: suíte Python passa, com apenas skips/avisos já esperados.

Run: `node --test extension/*.test.js server/dashboard/*.test.js`

Expected: suíte Node passa.

Revisar coerência entre `README.md`, `mapa.md`, `ROADMAP.md` e a implementação. Não stagear nem commitar os arquivos locais alterados.
