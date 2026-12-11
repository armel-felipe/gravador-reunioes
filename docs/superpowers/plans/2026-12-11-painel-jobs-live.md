# Painel de Jobs Live Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Criar um painel HTML local em `/painel` que acompanhe automaticamente os jobs de processamento e disponibilize links locais para transcrição e notas concluídas.

**Architecture:** Reutilizar o FastAPI existente em `server/main.py`, adicionando uma API local de leitura dos manifestos em `99_material/.processamento/jobs/` e uma página estática sem dependências externas. O frontend fará polling a cada 3 segundos; a API reutilizará a reconciliação de estado do CLI com o `launchd` e limitará a lista a 20 jobs, priorizando jobs ativos.

**Tech Stack:** Python 3.12, FastAPI/Starlette, HTML/CSS/JavaScript nativos, pytest, Node test runner para testes JavaScript existentes.

**Spec:** `docs/superpowers/specs/2026-12-11-painel-jobs-live-design.md`

## Global Constraints

- Servir o painel somente em `127.0.0.1:8765`.
- Não adicionar autenticação externa, banco de dados ou dependências frontend.
- Atualizar automaticamente por polling de 3 segundos; não implementar SSE/WebSocket nesta versão.
- A primeira versão é somente leitura: não inicia, retoma ou cancela jobs.
- Ler manifestos existentes sem expor `.env`, tokens ou caminhos arbitrários.
- Validar todo caminho de artefato contra o diretório do evento.
- Tolerar manifestos inválidos ou incompletos sem derrubar os demais cards.
- Não alterar o WebSocket `/ws` nem o protocolo de captura de áudio.

## Review Focus

- Manifesto JSON inválido ou parcialmente escrito: deve gerar aviso isolado, sem falhar a lista inteira. **Testar em Task 1.**
- Job `queued`/`running` sem processo `launchd`: deve aparecer como `interrupted`, como no CLI. **Testar em Task 1.**
- Job `completed_with_errors`: deve permanecer visível como concluído com aviso. **Testar em Task 2.**
- Evento múltiplo e tentativa de traversal no link de artefato: somente o evento correto e os arquivos permitidos devem ser servidos. **Testar em Task 2.**
- Servidor sem jobs ou API indisponível durante o polling: a interface deve mostrar estado vazio ou indisponível e tentar novamente. **Testar em Task 3 e no QA manual.**

---

### Task 1: Compartilhar a leitura e reconciliação de jobs

**Files:**
- Create: `scripts/job_status.py`
- Modify: `scripts/07_processar.py:44-58,217-224`
- Test: `scripts/test_processamento.py` (novos testes próximos aos testes de status)

**Interfaces:**
- Produces `effective_job_status(project_root: Path, job: dict, command_runner=subprocess.run) -> dict`.
- Produces `list_recent_job_statuses(project_root: Path, command_runner=subprocess.run, limit: int = 20) -> dict`.
- O retorno de `list_recent_job_statuses` terá `jobs: list[dict]` e `warnings: list[str]`.
- `07_processar.py status` continuará imprimindo JSON com a chave `jobs` e passará a incluir `warnings` quando existirem.

- [x] **Step 1: Escrever testes falhando para a leitura resiliente e reconciliação**
  - Criar manifesto válido `queued` com `launch_label` ausente e confirmar que ele é listado.
  - Criar manifesto `running` cujo `launchctl list` falso retorne código diferente de zero e confirmar `status == "interrupted"` e `status_note`.
  - Criar um JSON inválido e um JSON incompleto no diretório de jobs e confirmar que os jobs válidos aparecem e os nomes inválidos entram em `warnings`.
  - Confirmar ordenação por jobs ativos/recentes e limite de 20.

- [x] **Step 2: Rodar os testes novos para confirmar a falha**

  ```bash
  .venv/bin/python -m pytest scripts/test_processamento.py -k "job_status or status_resiliente" -v
  ```

  Esperado: FAIL porque o módulo compartilhado e suas funções ainda não existem.

- [x] **Step 3: Implementar `scripts/job_status.py`**
  - Extrair a reconciliação atualmente duplicada em `07_processar.py`.
  - Ler cada manifesto individualmente, capturando `OSError`, `UnicodeDecodeError` e `JSONDecodeError`.
  - Ordenar como o CLI atual, priorizando `queued` e `running`, depois `created_at` decrescente, e aplicar `limit=20`.
  - Não alterar manifestos durante uma consulta.

- [x] **Step 4: Fazer o CLI consumir o módulo compartilhado**
  - Remover a implementação local equivalente de `_effective_status`.
  - Manter compatibilidade com os testes e com o formato JSON existente.

- [x] **Step 5: Rodar os testes e confirmar a passagem**

  ```bash
  .venv/bin/python -m pytest scripts/test_processamento.py -k "job_status or status_resiliente or status_sem_job_id" -v
  ```

  Esperado: todos os testes selecionados PASS.

- [x] **Step 6: Commitar**

  ```bash
  git add scripts/job_status.py scripts/07_processar.py scripts/test_processamento.py
  git commit -m "refactor: share resilient job status listing"
  ```

---

### Task 2: Expor API local do painel e artefatos seguros

**Files:**
- Create: `server/dashboard.py`
- Create: `server/test_dashboard.py`
- Modify: `server/main.py` (registro do router e rotas)

**Interfaces:**
- `GET /api/jobs` retorna `{ "jobs": [...], "warnings": [...] }`.
- Cada job inclui seus dados de estado e, por evento, `artifacts` com URLs para `transcricao` e `notas` quando os arquivos existirem.
- `GET /api/jobs/{job_id}/events/{event}/artifacts/{artifact}` aceita somente `artifact in {"transcricao", "notas"}` e retorna `FileResponse`.
- `GET /painel` retorna o arquivo HTML estático do painel.
- Caminhos são derivados de `stage_output_path`; nenhum caminho informado pelo cliente é usado diretamente no filesystem.

- [x] **Step 1: Escrever testes falhando para API, artefatos e segurança**
  - Usar `fastapi.testclient.TestClient` com um `tmp_path` contendo jobs válidos.
  - Testar listagem de jobs e `warnings`.
  - Testar `completed_with_errors` sem normalizá-lo para `failed`.
  - Testar job com dois eventos e links separados.
  - Testar que transcrição/notas existentes retornam 200 e conteúdo correto.
  - Testar que artefato desconhecido, job inexistente, evento inexistente e tentativa de `../` retornam 404/400 sem sair do material root.
  - Testar que `/painel` responde 200 com `text/html`.

- [x] **Step 2: Rodar os testes para confirmar a falha**

  ```bash
  .venv/bin/python -m pytest server/test_dashboard.py -v
  ```

  Esperado: FAIL porque as rotas ainda não existem.

- [x] **Step 3: Implementar `server/dashboard.py`**
  - Criar um `APIRouter` pequeno que injete `ROOT`/project root e use `list_recent_job_statuses`.
  - Adicionar enriquecimento de artefatos somente quando o arquivo validado existir.
  - Resolver artefatos por uma tabela fixa de tipos, com `Path.resolve()` e verificação de descendência no material root.
  - Transformar falha de leitura de um manifesto em aviso de API, não em erro 500.

- [x] **Step 4: Registrar o router em `server/main.py`**
  - Manter `/health` e `/ws` sem mudança de comportamento.
  - Servir `/painel` e `/api/jobs` no mesmo processo FastAPI.

- [x] **Step 5: Rodar os testes e confirmar a passagem**

  ```bash
  .venv/bin/python -m pytest server/test_dashboard.py server/test_audio_store.py -v
  ```

  Esperado: testes do dashboard e do servidor de áudio PASS.

- [x] **Step 6: Commitar**

  ```bash
  git add server/dashboard.py server/test_dashboard.py server/main.py
  git commit -m "feat: expose local job dashboard API"
  ```

---

### Task 3: Construir a interface HTML com atualização live

**Files:**
- Create: `server/dashboard/index.html`
- Create: `server/dashboard/dashboard.css`
- Create: `server/dashboard/dashboard.js`
- Modify: `server/dashboard.py` (servir a página e arquivos estáticos, se necessário)

**Interfaces:**
- O HTML deve conter uma região `#jobs`, uma região de aviso `#connection-status` e um texto de última atualização.
- O JavaScript deve consultar `/api/jobs` imediatamente e depois a cada 3000 ms.
- O JavaScript deve renderizar estados `queued`, `running`, `awaiting_speaker_review`, `completed`, `completed_with_errors`, `failed` e `interrupted`.
- O frontend não deve usar `innerHTML` com valores de manifestos sem escapar texto; URLs de artefatos devem vir da API.

- [x] **Step 1: Escrever teste de contrato para a página**
  - Verificar com `TestClient` que o HTML referencia os arquivos JS/CSS e os IDs `jobs` e `connection-status`.
  - Verificar que o script contém o intervalo de 3000 ms e o endpoint `/api/jobs`.

- [x] **Step 2: Rodar o teste para confirmar a falha**

  ```bash
  .venv/bin/python -m pytest server/test_dashboard.py -k "pagina or assets" -v
  ```

  Esperado: FAIL até os assets existirem e serem servidos.

- [x] **Step 3: Implementar HTML/CSS/JS nativos**
  - Criar cabeçalho com estado de conexão, horário da última atualização e botão de atualização manual.
  - Criar cards compactos por job e sublinhas por evento.
  - Destacar revisão de falantes, erro e conclusão com aviso.
  - Mostrar links de transcrição/notas somente quando a API fornecê-los.
  - Mostrar estado vazio e estado indisponível sem apagar o último conteúdo válido durante uma falha transitória.

- [x] **Step 4: Servir os assets pelo FastAPI**
  - Montar somente o diretório estático do dashboard.
  - Manter a rota local e sem acesso genérico ao filesystem.

- [x] **Step 5: Rodar testes**

  ```bash
  .venv/bin/python -m pytest server/test_dashboard.py -v
  ```

  Esperado: todos os testes da página, assets e API PASS.

- [x] **Step 6: Commitar**

  ```bash
  git add server/dashboard server/dashboard.py server/test_dashboard.py
  git commit -m "feat: add live local jobs dashboard"
  ```

---

### Task 4: Documentar operação e atualizar a árvore

**Files:**
- Modify: `README.md`
- Modify: `mapa.md`
- Modify: `ROADMAP.md`
- Modify: `index.md` (regenerado pelo script da skill)

**Interfaces:**
- README deve documentar `http://127.0.0.1:8765/painel`, o polling de 3 segundos e a dependência do servidor local.
- mapa deve registrar `server/dashboard.py`, os assets e os endpoints.
- ROADMAP deve registrar a mudança com ID único, data, status, motivo, implementação e validação.
- `index.md` deve refletir os novos arquivos sem incluir conteúdo de `.env`.

- [x] **Step 1: Atualizar documentação**
  - Explicar como iniciar o servidor e abrir o painel.
  - Explicar os estados de revisão de falantes, conclusão com aviso e erro.
  - Registrar que o painel é somente leitura na primeira versão.

- [x] **Step 2: Regenerar `index.md`**

  ```bash
  npm --version
  node /Users/mac/.agents/skills/visualize-arvore-projeto/scripts/generate-index.mjs
  ```

  Esperado: `index.md` atualizado com cabeçalho correto e links HTML.

- [x] **Step 3: Verificar coerência**

  ```bash
  git diff --check
  grep -n "painel" README.md mapa.md ROADMAP.md
  ```

- [x] **Step 4: Commitar**

  ```bash
  git add README.md mapa.md ROADMAP.md index.md
  git commit -m "docs: document live jobs dashboard"
  ```

---

### Task 5: QA integrado e revisão final

**Files:**
- No new files; verify all files from Tasks 1–4.

- [x] **Step 1: Rodar a suíte Python completa**

  ```bash
  .venv/bin/python -m pytest scripts/ server/ native_host/ -v
  ```

  Esperado: zero falhas.

- [x] **Step 2: Rodar a suíte Node existente**

  ```bash
  node --test extension/*.test.js
  ```

  Esperado: zero falhas.

- [x] **Step 3: Fazer QA manual**
  - Iniciar o servidor pela raiz com `launchctl` conforme a skill `subir-servidor`.
  - Abrir `/painel` no Chrome.
  - Confirmar o job `c0219e61af4c497a95de88852c0b9464` ou o job vigente.
  - Confirmar atualização automática após mudança de estado.
  - Confirmar links para transcrição/notas de um job concluído.
  - Confirmar estado de revisão de falantes em um job pausado.
  - Confirmar estado de erro/indisponibilidade e recuperação após a API voltar.

- [x] **Step 4: Verificar diff e estado do Git**

  ```bash
  git diff --check
  git status --short --branch
  ```

  Esperado: apenas alterações desta feature, sem `.env` ou material gerado indevido.

- [x] **Step 5: Commitar qualquer ajuste final isolado**

  ```bash
  git add <arquivos-ajustados>
  git commit -m "test: verify live jobs dashboard"
  ```
