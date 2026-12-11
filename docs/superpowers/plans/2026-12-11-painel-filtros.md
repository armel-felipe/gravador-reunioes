# Painel de filtros de jobs Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Adicionar filtros por data e status/etapa ao painel e ocultar eventos processados cujo áudio foi retido.

**Architecture:** A API continuará fornecendo jobs enriquecidos, mas removerá do payload eventos concluídos sem áudio e com notas válidas. Um módulo JavaScript puro traduzirá estados de evento, extrairá `AAAA_MM_DD` e selecionará eventos; a página usará esse módulo para filtrar sem novas chamadas HTTP.

**Tech Stack:** FastAPI, Python 3.12, pytest, JavaScript nativo no navegador, Node test runner, HTML/CSS.

**Spec:** `docs/superpowers/specs/2026-12-11-painel-filtros.md`

## Global Constraints

- O painel permanece somente leitura e faz polling a cada 3 segundos.
- A data deve ser derivada somente do prefixo `AAAA_MM_DD_HH_MM` do nome do evento.
- Eventos com áudio ausente só podem ser ocultados quando suas notas concluídas forem válidas; jobs ativos devem continuar visíveis.
- `fundir`, `mapear` e `alinhar` pertencem a **Tratando falantes**; `revisar_falantes` aguardando confirmação pertence a **Aguardando revisão de falantes**.
- `completed_with_errors` deve ser exibido como **Concluído parcialmente**.
- Não adicionar dependências de runtime.
- Preservar alterações locais não relacionadas no workspace principal.

## Review Focus

- Evento antigo sem `audio/<evento>.wav`, mas com notas válidas: deve desaparecer sem remover eventos ativos do mesmo job.
- Nome de evento inválido ou sem prefixo de data: não pode quebrar a listagem nem gerar uma data incorreta.
- Job com múltiplos eventos: filtro de data/status deve manter o job apenas uma vez e exibir somente os eventos correspondentes.
- `revisar_falantes` aguardando confirmação: não pode ser confundido com tratamento concluído ou criação de nota.
- `completed_with_errors`: precisa aparecer como **Concluído parcialmente** tanto no badge quanto no filtro.

---

### Task 1: Ocultação segura de eventos processados sem áudio

**Files:**
- Modify: `server/dashboard.py`
- Test: `server/test_dashboard.py`

**Interfaces:**
- Produces: `_enrich_jobs(project_root: Path, jobs: list[dict], warnings: list[str]) -> list[dict]` continuará retornando jobs enriquecidos, mas com eventos antigos removidos.
- Consumes: `_artifact_path`, `_material_root`, `validate_event_name` e `stage_output_path` já existentes.

- [ ] **Step 1: Escrever os testes falhando**

Adicionar testes que criem um evento com notas válidas, removam seu WAV e verifiquem que o evento/job não aparece em `GET /api/jobs`; criar também um evento sem áudio e sem notas ou com job ativo e verificar que ele permanece visível.

- [ ] **Step 2: Rodar os testes e confirmar a falha**

Run: `.venv/bin/python -m pytest server/test_dashboard.py -k "audio or antigo or ativo" -v`

Expected: FAIL porque o painel atual retorna todos os eventos do manifesto.

- [ ] **Step 3: Implementar a filtragem mínima em `server/dashboard.py`**

Criar helpers privados para validar o caminho do WAV dentro do evento/material e para decidir se um evento tem notas válidas e áudio ausente. Em `_enrich_jobs`, filtrar `events`, `events_state`, `participants_by_event` e `artifacts_by_event` de forma consistente; descartar o job somente quando nenhum evento restar. Não transformar essa ausência esperada em warning.

- [ ] **Step 4: Rodar os testes e confirmar a aprovação**

Run: `.venv/bin/python -m pytest server/test_dashboard.py -k "audio or antigo or ativo" -v`

Expected: PASS.

- [ ] **Step 5: Rodar a suíte de regressão do servidor**

Run: `.venv/bin/python -m pytest server/test_dashboard.py -v`

Expected: PASS, incluindo links de artefatos, segurança de caminhos e contrato existente.

### Task 2: Contrato puro para data, etapas e filtragem do frontend

**Files:**
- Create: `server/dashboard/dashboard_filters.js`
- Create: `server/dashboard/dashboard_filters.test.js`
- Modify: `server/dashboard/index.html`
- Modify: `server/dashboard/dashboard.py`

**Interfaces:**
- Produces: `parseEventDate(eventName) -> string` (`YYYY-MM-DD` ou `""`), `eventFilterStatus(job, eventName) -> string` e `filterJobs(jobs, {date, status}) -> list`.
- Consumes: o formato atual de `events`, `events_state`, `artifacts_by_event` e `job.status`.

- [ ] **Step 1: Escrever testes Node falhando**

Cobrir: extração de `2026_12_04` de `2026_12_04_19_06_english_classes`; retorno vazio para nome inválido; tradução de `transcrever`, `diarizar`, `fundir`, `mapear`, `alinhar`, `revisar_falantes`, `notas` e `awaiting_speaker_review`; renome de `completed_with_errors`; filtro por data; filtro por etapa em job com dois eventos; e preservação de um job único no resultado.

- [ ] **Step 2: Rodar os testes e confirmar a falha**

Run: `node --test server/dashboard/dashboard_filters.test.js`

Expected: FAIL porque o módulo de filtros ainda não existe.

- [ ] **Step 3: Implementar `dashboard_filters.js`**

Usar um módulo CommonJS compatível com navegador via `window.dashboardFilters`. O filtro deve clonar o job apenas o suficiente para restringir `events`, `events_state`, `participants_by_event` e `artifacts_by_event`; para status terminal (`queued`, `completed`, `completed_with_errors`, `failed`, `interrupted`), comparar `job.status`; para etapas, comparar o status derivado dos eventos.

- [ ] **Step 4: Expor o asset pelo FastAPI e carregar antes do painel**

Adicionar uma rota somente leitura para `/painel/dashboard_filters.js` com o mesmo confinamento dos assets existentes e incluir o script antes de `dashboard.js` em `index.html`.

- [ ] **Step 5: Rodar os testes Node e confirmar a aprovação**

Run: `node --test server/dashboard/dashboard_filters.test.js`

Expected: PASS.

### Task 3: Controles, badges e aplicação dos filtros no painel

**Files:**
- Modify: `server/dashboard/dashboard.js`
- Modify: `server/dashboard/index.html`
- Modify: `server/dashboard/dashboard.css`
- Modify: `server/test_dashboard.py`

**Interfaces:**
- Consumes: `window.dashboardFilters.parseEventDate`, `eventFilterStatus` e `filterJobs`.
- Produces: controles `#date-filter` e `#status-filter`, opções de status em português e renderização filtrada sem alterar o polling.

- [ ] **Step 1: Estender o teste de contrato do painel**

Verificar que o HTML contém os dois controles e o asset `dashboard_filters.js`, e que o JavaScript contém as labels **Transcrevendo áudio**, **Diarizando**, **Tratando falantes**, **Criando nota** e **Concluído parcialmente**.

- [ ] **Step 2: Rodar o teste e confirmar a falha**

Run: `.venv/bin/python -m pytest server/test_dashboard.py -k "painel or assets" -v`

Expected: FAIL porque os controles e labels ainda não existem.

- [ ] **Step 3: Implementar os controles e o estado dos filtros**

Adicionar um `<input type="date">` com opção de limpar e um `<select>` com todas as opções aprovadas. Popular/atualizar os controles sem apagar a escolha atual, chamar `renderJobs(filterJobs(lastJobs, filters))` em mudança e manter `lastJobs` separado do resultado filtrado para que o polling não perca dados.

- [ ] **Step 4: Atualizar badges e estados visíveis**

Usar o status derivado por evento quando um job em execução tiver uma etapa identificável; exibir `Concluído parcialmente` para `completed_with_errors`; renderizar a etapa em português, mantendo o valor técnico em detalhes quando útil.

- [ ] **Step 5: Adicionar estilo responsivo dos filtros**

Criar layout de filtros compatível com o toolbar existente, com foco visível e largura adequada em telas estreitas, sem remover os estados de conexão, vazio ou erro.

- [ ] **Step 6: Rodar os testes do painel**

Run: `.venv/bin/python -m pytest server/test_dashboard.py -v && node --test server/dashboard/dashboard_filters.test.js`

Expected: PASS.

### Task 4: Documentação e validação final

**Files:**
- Modify: `README.md`
- Modify: `mapa.md`
- Modify: `ROADMAP.md`
- Verify: `index.md`

**Interfaces:**
- Consumes: comportamento implementado nas Tasks 1–3.
- Produces: documentação operacional coerente e registro permanente da evolução.

- [ ] **Step 1: Atualizar `README.md`**

Documentar os filtros por data/status, os nomes das etapas e a ocultação de eventos sem áudio que já têm notas concluídas.

- [ ] **Step 2: Atualizar `mapa.md`**

Registrar o módulo de filtros JavaScript, os novos controles do dashboard e a regra de visibilidade de eventos antigos.

- [ ] **Step 3: Registrar a mudança no `ROADMAP.md`**

Criar um ID único com data `2026-12-11`, status concluído, motivo, implementação e validação, sem alterar o histórico das tasks anteriores.

- [ ] **Step 4: Conferir `index.md`**

Confirmar que a árvore continua coerente com os arquivos existentes; regenerar somente se a ferramenta de árvore detectar diferença.

- [ ] **Step 5: Executar a validação completa**

Run: `.venv/bin/python -m pytest scripts/ server/ native_host/ -v`

Expected: todos os testes Python passam, com os skips já esperados.

Run: `node --test extension/*.test.js server/dashboard/*.test.js`

Expected: todos os testes Node passam.

- [ ] **Step 6: Revisar o diff sem tocar em alterações não relacionadas**

Run: `git diff --check` e `git status --short`

Expected: nenhum erro de whitespace; somente arquivos da feature e o plano/spec/documentação desta tarefa aparecem como modificados, preservando as alterações locais preexistentes.
