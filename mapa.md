# 🗺️ Mapa do Projeto — Gravador de Reuniões

Este documento descreve **todos os scripts, skills e arquivos de configuração** do projeto e para que servem.

---

## 📚 Governança da documentação

As mudanças funcionais do produto devem manter estes documentos sincronizados:

| Documento | Responsabilidade |
|---|---|
| `AGENTS.md` | Regras operacionais para agentes e critérios de conclusão |
| `README.md` | Visão geral, instalação, configuração e uso |
| `mapa.md` | Inventário técnico de scripts, skills, arquivos, ferramentas e fluxos |
| `ROADMAP.md` | Histórico permanente da evolução, além das tarefas planejadas |

Ao alterar o programa, atualize o inventário técnico e o comportamento documentado e registre a mudança no histórico do `ROADMAP.md`.

## 🧩 Skills do OpenWork (acionáveis no chat)

As skills ficam em `.opencode/skills/` e são carregadas pelo agente quando você pede algo no chat.
A fonte canônica de manutenção é `.opencode/skills/{skill}/SKILL.md` — a governança e a regra de execução estão em `AGENTS.md`.

### `processar-gravacao`
**Acionada por:** "processa a gravação de hoje", "processa a última gravação", "processa <nome>", "gera notas da reunião"

**O que faz:**
1. Localiza o evento em `99_material/<evento>/audio/` (o mais recente, ou o nome que você deu)
2. Inicia um job local one-shot via `07_processar.py`; a resposta do chat retorna sem esperar o pipeline longo
3. O worker roda em sequência: `01_transcrever.py` → `02_diarizar.py` → `fundir.py` → `mapear_microfone.py` → `03_alinhar.py` → `04_notas.py`
4. Persiste status e logs por evento, valida saídas e pode retomar após falha sem repetir etapas concluídas
5. Para todas as pendentes, cria um snapshot e processa eventos sequencialmente; não instala agenda recorrente
6. Consulte jobs com `status`; retome com `resume --job-id`, `resume --evento` ou `resume --pendentes`
7. Só informa conclusão após notas finais estarem gravadas e validadas

**Modelo:** usa o perfil selecionado em `llm.active` no `config.yaml`. O padrão do projeto é `llama-cpp`; a configuração atual seleciona `ollama-cloud` (`glm-5.3-flash:cloud`). Um ID pedido explicitamente vai como override por job, sem alterar `config.yaml`. Os perfis alternativos incluem `games-llama-cpp`, `ollama-local`, `llm-studio` e `openrouter`; para llama.cpp, configure o ID exatamente como retornado pelo endpoint `/v1/models`.

**Qualidade do prompt:** local e Cloud recebem o mesmo prompt. A geração deve preservar nomes, empresas, números, datas, decisões, responsáveis e prazos, sem inventar informações, com saída concisa.

---

### `gerar-nota-docx-identificada`
**Acionada por:** pedidos para gerar uma versão Word/DOCX de uma nota, identificar `SPEAKER_x`, listar participantes ou corrigir responsáveis.

**O que faz:** gera uma cópia DOCX com participantes no início. Usa nomes informados ou confirmados pelo usuário; mantém `SPEAKER_XX` quando o mapeamento não for claro e não altera a nota fonte ao criar o Word.

---

### `limpar-material`
**Acionada por:** "limpa o material", "limpa os áudios antigos" — ou pela automação diária (08:00)

**O que faz:**
1. Roda `05_limpar.py`, usando `limpeza.dias_retencao_audio` do `config.yaml` (5 dias nesta configuração)
2. Usa a modificação do WAV mais recente e exige transcrição diarizada e notas finais válidas; preserva jobs ativos e eventos aguardando revisão de falantes
3. Remove somente `audio/`, mantendo transcrições, notas e demais arquivos do evento fora dessa pasta
4. Registra `audio_retention.status=removed`, data e limite sem alterar o status do job; o painel também permite uma execução manual com outro limite, válido somente para ela
5. A limpeza automática e a manual compartilham a mesma lógica; o painel informa removidos e preservados e mantém **Áudio removido** visível

---

### `subir-servidor`
**Acionada por:** "sobe o servidor", "inicia o servidor", "liga o gravador", "para o servidor", "desliga o gravador"

**O que faz:**
1. Checa se já está no ar (`curl http://127.0.0.1:8765/health`) e evita subir duplicado
2. Sobe o `./start.sh` **desacoplado da sessão** via `launchctl submit` (job `com.armel.gravador-servidor`) — sobrevive ao fechamento do terminal/app
3. Confirma que o `/health` responde `{"status":"ok"}` e informa PID e log (`/tmp/gravador_server.log`)
4. **Parar:** checa se está no ar, remove o job com `launchctl remove com.armel.gravador-servidor` e confirma que o job sumiu do `launchctl` e a porta parou de responder

O popup da extensão também controla o mesmo job depois que o host Native Messaging é instalado. O desligamento pede confirmação e encerra uma gravação ativa antes de remover o job.

---

## 🐍 Scripts do pipeline (`scripts/`)

> **Estrutura:** cada gravação é um evento — `99_material/<evento>/` com `audio/`, `transcricoes/` e `notas/`. O `<nome_base>` é o nome do evento (`YYYY_MM_DD_HH_MM_<nome>`).

### `01_transcrever.py` — Transcrição (Whisper)
- **Entrada:** `99_material/<evento>/audio/<evento>.wav`
- **Saída:** `99_material/<evento>/transcricoes/_tmp/<evento>_transcricao.json` (lista de `{start, end, text}`)
- **Tecnologia:** faster-whisper (local, Apple Silicon), modelo `turbo` (large-v3-turbo, ~1,6 GB baixado na 1ª execução; configurável via `whisper.model`)
- **Uso:** `.venv/bin/python scripts/01_transcrever.py <nome_base>`

### `02_diarizar.py` — Diarização de vozes (pyannote)
- **Entrada:** `99_material/<evento>/audio/<evento>.wav`
- **Saída:** `99_material/<evento>/transcricoes/_tmp/<evento>_diarizacao.json` (lista de `{start, end, speaker}`)
- **Tecnologia:** pyannote.audio (`speaker-diarization-3.1`), token do HuggingFace lido do `.env`
- **Uso:** `.venv/bin/python scripts/02_diarizar.py <nome_base>`
- **Nota:** na 1ª execução baixa os modelos (~1GB, uma única vez)

### `fundir.py` — Fusão de speakers (embeddings de voz)
- **Entrada:** `99_material/<evento>/transcricoes/_tmp/<evento>_diarizacao.json`
- **Saída:** o mesmo JSON com os rótulos remapeados (ex.: 5 "Falantes" → 3) e a auditoria dos fragmentos absorvidos em `transcricoes/_tmp/<evento>_fragmentos.json`
- **Lógica:** extrai o embedding médio de voz de cada speaker (até 20 segmentos mais longos, pyannote) e funde dois speakers apenas quando a similaridade cosine é ≥ limiar — configurável em `diarizacao.limiar_fusao` do `config.yaml` (default do código: 0,85) — sem heurística de duração/vizinhança. Speakers sem embedding (só falas < 0,5s) ficam com o próprio rótulo, sem quebrar
- **Uso:** `.venv/bin/python scripts/fundir.py <nome_base>`

### `mapear_microfone.py` — Mapa do speaker do microfone (`mapear`)
- **Entrada:** `99_material/<evento>/audio/bruto/<evento>_mic.pcm` e o WAV mixado
- **Saída:** `99_material/<evento>/transcricoes/_tmp/<evento>_mapa_voz.json` com `status` (`matched`/`unknown`), `mix_speaker` e evidências. Sem PCM válido, o status é `unknown` e nenhum vínculo é inventado
- **Lógica:** diariza o canal do microfone, compara embeddings de voz com cada speaker do mix e só confirma o vínculo quando a similaridade, a margem e a dominância passam dos limiares de `mapeamento_mic` no `config.yaml`
- **Uso:** `.venv/bin/python scripts/mapear_microfone.py <nome_base>`

### `03_alinhar.py` — Alinhamento (transcrição × diarização)
- **Entrada:** os dois JSONs acima e, quando existir, `transcricoes/_tmp/<evento>_mapa_voz.json`
- **Saída:** `99_material/<evento>/transcricoes/<evento>.md` (falas diarizadas com timestamps)
- **Lógica:** cada fala do Whisper recebe o rótulo do segmento de diarização que cobre o intervalo (sobreposição máxima). Com mapa `matched`, o speaker correspondente aparece como `Felipe Armel (SPEAKER_XX)`; nos demais casos, só o rótulo
- **Uso:** `.venv/bin/python scripts/03_alinhar.py <nome_base>`

### `04_notas.py` — Geração de notas (LLM)
- **Entrada:** `99_material/<evento>/transcricoes/<evento>.md` e `transcricoes/_tmp/<evento>_mapa_voz.json`
- **Saída:** `99_material/<evento>/notas/<evento>.md` (participantes, resumo executivo, tópicos, decisões, plano de ação)
- **Participantes:** a lista é derivada dos rótulos da transcrição, na ordem da primeira aparição e sem duplicatas. Só entram `SPEAKER_XX` válidos; `Desconhecido` e textos arbitrários são ignorados. Quando o mapa confirma o vínculo, aparece `Felipe Armel (SPEAKER_XX)`. Não existe mais a linha fixa `Felipe Armel (microfone)`
- **Tecnologia:** o perfil `llm.active` seleciona entre llama.cpp, LM Studio, Ollama local, Ollama Cloud e OpenRouter; cada perfil define sua própria URL, modelo e autenticação. O padrão é llama.cpp com `qwen3.6-35b-a3b-uncensored-heretic-native-mtp-preserved-apex-i-compact`. Cada chamada espera até 1.200 s pela resposta e até 30 s pela conexão, configuráveis por provider; não há timeout total para o job.
- **Uso:** `.venv/bin/python scripts/04_notas.py <nome_base> [--modelo <ID>]` (override apenas nesta execução)

### `05_limpar.py` — Limpeza de áudios antigos
- **Entrada:** `99_material/` (eventos com `audio/`)
- **Saída:** remove apenas `audio/` quando o WAV mais recente excede `limpeza.dias_retencao_audio`, a transcrição diarizada e as notas passam pela validação, não há job ativo e o evento não aguarda revisão de falantes. Mantém todos os arquivos fora de `audio/` e persiste o metadado de áudio removido sem alterar o status do processamento. A execução automática e a rota manual do painel chamam a lógica compartilhada em `limpar.py`.
- **Uso:** `.venv/bin/python scripts/05_limpar.py`

### `06_pendentes.py` — Lista de pendentes
- **Entrada:** `99_material/`
- **Saída:** eventos com áudio mas **sem** `notas/<evento>.md` (o arquivo de notas é o marcador de "processado")
- **Uso:** `.venv/bin/python scripts/06_pendentes.py`

### `07_processar.py` — Jobs locais sob demanda
- **Entrada:** `start --evento <nome_base>` ou `start --pendentes` (snapshot atual)
- **Saída:** job ID imediato; manifesto em `99_material/.processamento/jobs/`, estado e log em cada evento
- **Lógica:** submete um worker one-shot via `launchctl`; não depende do tempo limite do chat e não tem timeout total. Cada chamada ao LLM na etapa de notas tem timeout próprio. `status` lista a projeção corrente sem eventos `deleted`; `status --job-id` mantém a visão histórica. `resume` retoma etapas ausentes usando saídas válidas. Repouso do Mac pausa o job.
- **Uso:** `.venv/bin/python scripts/07_processar.py start --evento <nome_base>`; `status`; `resume --job-id <job_id>`

---

## 🧩 Módulos de apoio (`scripts/`)

| Arquivo | Função |
|---|---|
| `common.py` | `load_config()` (lê `config.yaml`), `audio_paths(nome_base)` (caminhos padronizados) e `ler_mapa_voz(caminho)` (lê o mapa do microfone) |
| `alinhar.py` | Lógica pura de alinhamento e rótulo de exibição (testável, usada pelo `03_alinhar.py` e pelo `notas.py`) |
| `mapear_microfone.py` | Lógica pura e execução do mapa do microfone (testável, usada pelo estágio `mapear` do worker) |
| `notas.py` | Lógica de prompt, composição da lista de participantes e chamada ao perfil LLM ativo (testável, usada pelo `04_notas.py`) |
| `limpar.py` | Critérios e execução compartilhada da limpeza (testeável; usada por `05_limpar.py` e pela rota manual do painel); coordena submissão/worker/captura com exclusão, remove `audio/` pelo descritor do evento e revalida guards antes de remover ou persistir estado |
| `pendentes.py` | Lógica de listagem de pendentes (testável, usada pelo `06_pendentes.py`) |
| `processamento.py` | Manifestos, locks por evento e trava compartilhada de submissão (criação/lançamento/captura/retenção/exclusão), abertos com `dir_fd`/`O_NOFOLLOW` e guardas que verificam identidade por inode; grava jobs, estado e logs relativamente aos descritores verificados, valida áudio somente para eventos que precisam de processamento, mantém etapas/worker sequenciais e pula tombstones ou saídas concluídas cujo áudio foi removido por retenção |
| `job_status.py` | Listagem e reconciliação resiliente: consulta `launchd`, persiste tombstones `deleted` para eventos terminais removidos, omite-os da projeção corrente da CLI/painel e preserva a consulta histórica por ID |
| `event_deletion.py` | Exclui permanentemente somente eventos atuais de job ou pendências sob a raiz configurada; exige `EXCLUIR`, rejeita diretórios de controle, pastas arbitrárias e links simbólicos, compara o inode com o evento bloqueado, move a entrada para quarentena temporária e remove o conteúdo pelo descritor do evento, preservando histórico e irmãos |
| `test_processamento.py` | Testes de persistência, retomada de lotes com eventos excluídos/áudio retido, substituição de locks por symlinks, identidade dos guards, estados sem trabalho executável, status, reconciliação e submissão do launchd |
| `test_event_deletion.py` | Testes de confirmação, confinamento, troca de locks, identidade antes da exclusão, estados ativos, tombstones e preservação de irmãos/histórico |
| `test_alinhar.py` | Testes do alinhamento |
| `test_notas.py` | Testes de prompts, lista de participantes e geração de notas |
| `test_limpar.py` | Testes da limpeza, validação de saídas e concorrência determinística entre retenção e exclusão |
| `test_pendentes.py` | Testes da listagem de pendentes |
| `test_fundir.py` | Testes da fusão de speakers (inclui regressão do `KeyError` de speaker sem embedding) |
| `test_mapear_microfone.py` | Testes do mapa do microfone (decisão por similaridade, taxa do PCM e casos sem microfone) |
| `requirements.txt` | Dependências do pipeline (faster-whisper, pyannote, huggingface_hub, numpy, pyyaml, pytest) |

---

## 🌐 Servidor local (`server/`)

| Arquivo | Função |
|---|---|
| `main.py` | API FastAPI: `GET /health`, WebSocket `/ws` e router do painel. Recebe áudio da extensão (canais `tab` e `mic`), valida Origin/nome, serializa o início da captura com submissão e mantém o lock do evento até `end`/desconexão. Escuta só em `127.0.0.1:8765` |
| `dashboard.py` | `GET /painel`, `GET /api/jobs` (padrão de retenção e `pending_events`), abertura segura por `POST /api/jobs/{job_id}/events/{event}/artifacts/{artifact}/open` usando `orca file open` sem shell a partir do diretório do projeto; resolve o CLI pelo `PATH` ou bundle padrão `/Applications/Orca.app` e reporta falhas sem fallback para o app do sistema. Também fornece limpeza por `POST /api/audio/retention` e exclusão por `POST /api/events/{event}/delete` com `{"confirmation":"EXCLUIR"}`; limita a 20 jobs, isola manifestos inválidos e oculta tombstones |
| `dashboard/` | `index.html`, `dashboard.css`, `dashboard.js` e `dashboard_filters.js`; Kanban responsivo de cinco colunas, um cartão atual por pasta, pendências fora dos filtros, detalhes com nome literal e cópia, abertura de transcrição/notas, limpeza manual de áudio e lixeira por evento com diálogo acessível e confirmação exata `EXCLUIR` (desabilitada se evento ou job estiver na fila, execução ou revisão; anuncia a pasta literal), feedback de erro/sucesso e alvo preservado durante o polling; polling de 3s, filtros locais, assets versionados e estados de conexão/vazio/erro |
| `audio_store.py` | `AudioStore`: salva os brutos (`.pcm` de cada canal em `bruto/`) e mixa em `.wav` 16kHz mono via ffmpeg |
| `test_audio_store.py` | Testes do armazenamento/mixagem e do lock de captura no endpoint WebSocket, inclusive liberação após `end` e desconexão |
| `test_dashboard.py` | Testes da API de jobs/exclusão, rejeição de diretórios que não são eventos, padrão de retenção, pendências, abertura de artefatos no Orca com caminhos validados e falhas sem fallback, persistência de tombstones, segurança de caminhos e contrato dos assets |
| `dashboard.test.js` | Testes de colunas/filtros, exclusão por card e estados bloqueados, diálogo/validação/cancelamento/erro, polling, abertura de artefatos no Orca e estados acessíveis, limpeza e estados vazios |
| `dashboard_filters.test.js` | Testes Node da extração de data, agrupamento de etapas, prioridade de status terminal e filtragem seletiva de jobs/eventos |
| `requirements.txt` | Dependências do servidor (fastapi, uvicorn, websockets, pytest) |

---

## 🧩 Extensão Chrome (`extension/`)

| Arquivo | Função |
|---|---|
| `manifest.json` | Manifesto MV3 com captura, offscreen, armazenamento, scripting e `nativeMessaging` |
| `popup.html` / `popup.js` | Estado do servidor, ligar/desligar com confirmação e gravação |
| `server-control.js` | Estados e polling do health check |
| `background.js` | Coordena gravação, parada segura e mensagens Native Messaging |
| `offscreen.html` / `offscreen.js` | Página oculta que de fato captura (única com acesso a `mediaDevices`/`AudioContext`): captura aba + microfone, usa um `AudioContext` silencioso (`sinkId: { type: "none" }`) para `AudioWorkletNode`/PCM16 e um segundo contexto best-effort para reproduzir a aba; falha da saída física não encerra a gravação |
| `worklet.js` | Processador de áudio (AudioWorklet): converte Float32 → PCM16 (acumulando 4096 samples) em thread própria e envia ao offscreen via `port.postMessage()` |
| `toaster-content.js` | Content script: injeta o controle flutuante (toast) na página — ponto vermelho, timer e botão Parar no canto inferior direito |
| `icons/` | Ícones 16/48/128 |

**Fluxo de mensagens:** popup → `chrome.runtime.sendMessage` → background (service worker) → offscreen document → WebSocket → servidor.

**Validação operacional (2026-12-10):** uma captura real pelo popup no Chrome confirmou 2.392.320 bytes em cada PCM bruto (`tab` e `mic`), com amostras não-zero nos dois canais e encerramento normal da sessão WebSocket. A separação entre o contexto silencioso de processamento e o contexto best-effort de reprodução não alterou o protocolo PCM/WebSocket.

---

## ⚙️ Configuração e infraestrutura

| Arquivo | Função |
|---|---|
| `AGENTS.md` | Porta de entrada para agentes: governança das skills, regra de execução, servidor local e regras críticas |
| `config.yaml` | Configuração central: modelo do Whisper, diarização, Ollama (local/cloud), caminhos, retenção de áudio |
| `.env` (não versionado) | Token do HuggingFace (`HUGGINGFACE_TOKEN=`) — copie de `.env.example` |
| `.env.example` | Modelo do `.env` com instruções |
| `.opencode/skills/` | Skills operacionais acionáveis no chat (`subir-servidor`, `processar-gravacao`, `limpar-material`) |
| `start.sh` | Sobe o servidor: cria o venv na 1ª vez, instala dependências (server + scripts), inicia uvicorn em `127.0.0.1:8765` |
| `native_host/server_control.py` | Host Native Messaging: aceita somente `status`, `start` e `stop`, usando health check e `launchctl` |
| `native_host/install_native_host.sh` | Registra o host no Chrome para o usuário atual |
| `.gitignore` | Ignora `.env`, `.venv`, `99_material/` (conteúdo gerado) |
| `99_material/` | Material gerado: um diretório por evento (`<evento>/audio/` com `bruto/`, `transcricoes/` com `_tmp/`, `notas/`) |

---

## 🔄 Fluxo completo (visão geral)

```
[Chat] "sobe o servidor" / "para o servidor" → skill subir-servidor → ./start.sh / launchctl remove (launchd, 127.0.0.1:8765)
    │
    ▼
[Chrome] extensão captura aba + mic
    │  WebSocket (PCM16, canais tab/mic)
    ▼
[Servidor] 127.0.0.1:8765 → salva brutos → mixa em .wav 16kHz mono
    │
    ▼
[Chat OpenWork] "processa a gravação de hoje" → skill processar-gravacao
    │
    ├─ 01_transcrever.py  → transcricao.json (timestamps)
    ├─ 02_diarizar.py     → diarizacao.json (Falante 1, 2...)
    ├─ fundir.py          → funde speakers por similaridade de voz (+ fragmentos.json)
    ├─ mapear_microfone.py → mapa_voz.json (speaker do microfone ou unknown)
    ├─ 03_alinhar.py      → <evento>/transcricoes/<evento>.md (diarizado e mapeado)
    └─ 04_notas.py        → <evento>/notas/<evento>.md (resumo + plano de ação)
    │
    ▼
[Painel] http://127.0.0.1:8765/painel → acompanha jobs, abre artefatos, limpa áudio e exclui pastas inativas com confirmação (polling 3s)
    │
    ▼
[Automação diária 08:00] skill limpar-material → limpeza compartilhada com a API: limite do config.yaml, transcrição diarizada + notas válidas, sem job ativo
```
