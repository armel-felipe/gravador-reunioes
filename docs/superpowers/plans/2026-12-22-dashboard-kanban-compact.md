# Kanban compacto do dashboard Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Atualizar a apresentação de `/painel` para um Kanban compacto de cinco etapas, preservando os filtros, links e fluxo manual já existentes.

**Architecture:** Manter a API atual e agrupar os eventos retornados por `GET /api/jobs` em cinco colunas no navegador. `pending_events` permanece fora dos filtros de jobs, mas aparece na coluna **Aguardando** junto de eventos `queued`, com rótulos que os diferenciam. A implementação continua em HTML/CSS/JavaScript nativo.

**Tech Stack:** FastAPI existente, HTML sem framework, CSS, JavaScript nativo, pytest e Node `node:test`.

**Spec:** `docs/superpowers/specs/2026-12-22-dashboard-kanban-compact-design.md`

## Global Constraints

- Preservar a API `/api/jobs`, o polling de 3 segundos, atualização manual, filtros de período/status e links de artefatos.
- Manter `pending_events` independente dos filtros de jobs; distinguir pendências sem job de eventos `queued`.
- Quando um `pending_event` corresponder a um evento de job visível, renderizar um único cartão; se o filtro ocultar o job, preservar a pendência em **Aguardando**.
- Não adicionar drag-and-drop, edição de status, ações para iniciar/retomar jobs ou dependências.
- Preservar os tokens escuros e semânticos existentes; estado deve ter rótulo textual, não apenas cor.
- Manter os filtros acessíveis e a página sem overflow horizontal em telas estreitas.
- Não stagear nem commitar automaticamente; preservar alterações preexistentes, inclusive arquivos não relacionados.

## Review Focus

- **Job em lote com eventos em etapas diferentes:** cada evento deve ir para sua própria coluna; cobrir no teste de renderização de estados mistos.
- **Pendência junto de evento `queued` ou job terminal:** ambos ficam em **Aguardando** com rótulos distintos, e um evento presente também em job visível aparece uma só vez; cobrir contagem e conteúdo da coluna.
- **Filtros de período/status ativos:** devem filtrar os eventos de jobs, mas não ocultar `pending_events`; cobrir no teste da renderização com filtros.
- **Job parcialmente concluído, falho ou interrompido:** deve aparecer em **Com atenção**, preservando mensagem de erro e artefatos quando disponíveis; cobrir no teste de terminal states.
- **Lista vazia, nome longo ou evento sem prefixo de data válido:** manter estados vazios e fallback legível sem quebrar a coluna; cobrir no teste de nomes/estado vazio e validar visualmente em mobile.

---

### Task 1: Agrupar e renderizar eventos por etapa

**Files:**
- Modify: `server/dashboard/dashboard.js`
- Test: `server/dashboard/dashboard.test.js`

**Interfaces:**
- Consumes: `payload.jobs` e `payload.pending_events` de `GET /api/jobs`; usa `dashboardFilters.filterJobs()` e `dashboardFilters.eventFilterStatus(job, eventName)`.
- Produces: os contêineres de coluna `#lane-waiting-items`, `#lane-active-items`, `#lane-review-items`, `#lane-done-items` e `#lane-attention-items`, com contagens nos IDs correspondentes `*-count`.

- [x] **Step 1: Escrever testes de renderização que falham**

Estender o harness de `dashboard.test.js` para executar o script real e afirmar:

1. `pending_events` e eventos `queued` aparecem em **Aguardando**, com rótulos distintos.
2. `running`, `transcrever`, `diarizar`, `tratar_falantes` e `notas` aparecem em **Em andamento**; `awaiting_speaker_review` em **Revisão**; `completed` em **Concluído**; `completed_with_errors`, `failed` e `interrupted` em **Com atenção**.
3. Um job com eventos em estados diferentes gera cartões em colunas diferentes, incluindo etapa, erro e links de artefatos disponíveis por evento.
4. Um filtro que remove todos os jobs não remove `pending_events`; quando o mesmo evento está em um job visível, não criar cartão duplicado.
5. Colunas vazias mostram `Nenhum evento nesta etapa.`; nomes sem prefixo reconhecido continuam legíveis e nomes longos são inseridos como texto, não HTML.

- [x] **Step 2: Executar os testes novos e confirmar a falha**

Run: `node --test server/dashboard/dashboard.test.js`

Expected: FAIL porque o script ainda renderiza jobs em lista e pendências em seção separada.

- [x] **Step 3: Implementar a projeção e a renderização em `dashboard.js`**

Guardar `pending_events` separadamente dos jobs filtrados. Criar cartões por evento usando `dashboardFilters.eventFilterStatus()`; converter o prefixo conhecido `YYYY_MM_DD_HH_MM_` em uma linha curta de data/hora e exibir o sufixo como nome, substituindo `_` por espaço. Se o prefixo não corresponder, exibir o nome original. Incluir `job_id` em detalhe secundário quando houver, usar `textContent` para conteúdo dinâmico e manter links existentes de transcrição/notas.

- [x] **Step 4: Rodar novamente os testes Node do dashboard**

Run: `node --test server/dashboard/dashboard.test.js`

Expected: todos os testes de renderização passam; a suíte de filtros existente permanece inalterada.

### Task 2: Aplicar o layout Kanban compacto e atualizar o contrato HTML

**Files:**
- Modify: `server/dashboard/index.html`
- Modify: `server/dashboard/dashboard.css`
- Test: `server/test_dashboard.py`

**Interfaces:**
- Consumes: os cinco contêineres/contadores definidos na Task 1.
- Produces: cinco colunas com IDs `lane-{waiting,active,review,done,attention}-{items,count}`; mantém intactos os IDs dos controles de período, status, atualização, conexão, atualização recente e avisos.

- [x] **Step 1: Atualizar o teste de contrato da página**

Em `test_painel_retorna_html_com_contrato_basico`, substituir as expectativas de `#jobs`, `#pending-count` e `#pending-events` pela presença das cinco colunas e contadores. Manter as asserções dos filtros, estado da conexão e URLs dos assets.

- [x] **Step 2: Executar o teste de contrato para confirmar a falha**

Run: `.venv/bin/python -m pytest server/test_dashboard.py::test_painel_retorna_html_com_contrato_basico -v`

Expected: FAIL porque o HTML ainda usa a lista de jobs e a seção separada de pendências.

- [x] **Step 3: Implementar a estrutura do quadro**

Substituir as seções separadas por cinco colunas rotuladas **Aguardando**, **Em andamento**, **Revisão**, **Concluído** e **Com atenção**. Preservar a ordem do cabeçalho, filtros, avisos e atualização. Atualizar os identificadores de versão dos assets para `20261222-1`.

- [x] **Step 4: Implementar os estilos compactos e responsivos**

Usar os tokens atuais; criar cartões densos com nome, status textual, data/etapa e informações secundárias. Manter as cores como apoio, com foco visível e wrapping de nomes. Usar cinco colunas em desktop, três até `1050px`, duas até `700px` e uma até `480px`, sem scroll horizontal da página. Preservar a disposição e operação dos filtros em mobile.

- [x] **Step 5: Rodar os testes de contrato e assets do dashboard**

Run: `.venv/bin/python -m pytest server/test_dashboard.py -k painel -v`

Expected: os contratos do HTML e assets passam, incluindo os controles de filtro e as rotas atuais.

### Task 3: Sincronizar documentação e validar o produto

**Files:**
- Modify: `README.md`
- Modify: `mapa.md`
- Modify: `ROADMAP.md`

**Interfaces:**
- Consumes: o comportamento final do quadro e os resultados reais das suítes de teste.
- Produces: documentação coerente com cinco colunas, filtros, estados e ausência de ações para iniciar processamento.

- [x] **Step 1: Atualizar o README**

Substituir a descrição da seção separada de pendências pela organização Kanban e explicar que **Aguardando** inclui pendências sem job e jobs na fila, com filtros ainda aplicados somente a jobs.

- [x] **Step 2: Atualizar o mapa do projeto**

Atualizar a descrição de `server/dashboard/` e `dashboard.test.js` para documentar as cinco colunas e os testes de renderização.

- [x] **Step 3: Registrar a evolução no roadmap**

Adicionar **R-027** como concluída, com data `2026-12-22`, motivo, implementação e resultados reais de validação; preservar o histórico existente, inclusive R-026.

- [x] **Step 4: Executar a validação completa**

Run: `.venv/bin/python -m pytest scripts/ server/ native_host/ -v`

Result: 214 passed, 1 skipped, 1 pre-existing Starlette deprecation warning.

Run: `node --test extension/*.test.js server/dashboard/*.test.js`

Result: 81 passed, 0 failed.

Verificar a documentação e o comportamento responsivo em desktop `1440×900` e mobile `390×844`, se o servidor local já estiver disponível. Confirmar cinco colunas no desktop, empilhamento no mobile, legibilidade de nomes longos e funcionamento dos filtros; não iniciar o servidor fora do fluxo documentado. Result: visual check at both sizes; `impeccable measure align` reported 0 findings over 97 elements and 59 related pairs.
