# Captura de áudio com contextos independentes Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Separar o processamento PCM da reprodução física para que uma falha de saída HDMI/DisplayPort não interrompa a gravação da aba e do microfone.

**Architecture:** `extension/offscreen.js` usará um `AudioContext` silencioso com `sinkId: { type: "none" }` para os `AudioWorkletNode`s e um segundo `AudioContext` opcional para reproduzir somente o áudio da aba. O contexto de reprodução será best-effort e nunca acionará o caminho fatal da gravação; ambos serão encerrados na limpeza.

**Tech Stack:** JavaScript ES modules/scripts, Chrome Manifest V3, `AudioContext`, `AudioWorkletNode`, Node.js built-in test runner, pytest para a suíte do projeto.

**Spec:** `docs/superpowers/specs/2026-12-10-audio-dual-context-design.md`

## Global Constraints

- Processar e enviar PCM sem depender de alto-falantes, HDMI, DisplayPort ou interface USB de saída.
- Manter a reprodução audível do áudio da aba quando houver uma saída disponível.
- Tratar falha do contexto de reprodução como degradação de reprodução, não como falha da gravação.
- Preservar a captura do microfone, a temporização compartilhada e o protocolo WebSocket atual.
- Não adicionar dependências.
- Atualizar `mapa.md`, `README.md` e `ROADMAP.md` antes de considerar a mudança concluída.

## Review Focus

- `AudioContext` de processamento deve receber o sink silencioso e continuar em `running`; o teste será dono da Task 1.
- O contexto de reprodução deve ser distinto e consumir apenas o stream da aba; o teste será dono da Task 1.
- Falha no construtor ou no `resume()` da reprodução não pode enviar `capture:fatal-error`; o teste será dono da Task 1.
- Parada e falha fatal devem fechar os dois contextos sem fechar o contexto duas vezes; o teste será dono da Task 2.
- A documentação deve deixar claro que a saída física pode degradar sem invalidar o PCM; a conferência será dona da Task 3.

---

### Task 1: Especificar os contratos em testes Node

**Files:**
- Modify: `extension/offscreen-start.test.js`

**Interfaces:**
- Consumes: o listener de `start` carregado de `extension/offscreen.js` via VM.
- Produces: regressões que observam opções dos contextos, conexões de reprodução e isolamento de falhas.

- [ ] **Step 1: Write the failing tests**

  Adicionar testes que:
  - registrem cada instância fake de `AudioContext` e afirmem que a primeira recebe `{ sinkId: { type: "none" } }`;
  - afirmem que a reprodução cria uma segunda instância, conecta uma fonte baseada em `tabStream` ao `destination` dessa instância e não usa o `micStream`;
  - façam o contexto de reprodução falhar no construtor ou no `resume()` e afirmem `resposta.ok === true`, ausência de `capture:fatal-error` e sessão WebSocket iniciada;
  - afirmem que a parada fecha o contexto de processamento e o de reprodução.

- [ ] **Step 2: Run tests to verify they fail for the missing behavior**

  Run:

  ```bash
  node --test extension/offscreen-start.test.js
  ```

  Expected: FAIL because the código atual cria um único contexto sem `sinkId` silencioso e trata a reprodução como parte do mesmo grafo.

- [ ] **Step 3: Keep the test doubles behavior-focused**

  Ajustar somente os fakes necessários para distinguir contexto de processamento e reprodução, rastrear `createMediaStreamSource`, `connect`, `resume` e `close`, sem testar detalhes irrelevantes da implementação.

- [ ] **Step 4: Run the focused tests again**

  Run:

  ```bash
  node --test extension/offscreen-start.test.js
  ```

  Expected: the new assertions remain red until Task 2 is implemented; existing unrelated tests must keep failing only for the intended missing behavior.

---

### Task 2: Implementar processamento silencioso e reprodução isolada

**Files:**
- Modify: `extension/offscreen.js`
- Test: `extension/offscreen-start.test.js`

**Interfaces:**
- Consumes: os contratos da Task 1.
- Produces: `ctx` como contexto de processamento silencioso; recurso separado de reprodução para o stream da aba; limpeza conjunta sem acoplamento de falhas.

- [ ] **Step 1: Implement the processing context**

  Criar o contexto principal com `new AudioContext({ sinkId: { type: "none" } })`, manter nele o `AudioWorkletNode`, o relógio de amostras, o `ctx.destination` silencioso e o `sample_rate` enviado ao servidor. Não alterar o formato das mensagens PCM nem o protocolo WebSocket.

- [ ] **Step 2: Implement optional tab playback**

  Criar um helper local para reproduzir somente `tabStream` em um `AudioContext` separado: `MediaStreamAudioSourceNode -> GainNode(volume 1) -> playbackCtx.destination`. A criação, `resume`, eventos de erro e mudança de estado desse contexto devem ser tratados com `try/catch` e logging local; não chamar `interromperPorFalhaAudio`.

- [ ] **Step 3: Integrate playback after processing is healthy**

  Iniciar a reprodução best-effort depois que o contexto de processamento estiver `running` e a sessão do servidor estiver confirmada. A resposta de `start` deve continuar `ok: true` quando somente a reprodução falhar.

- [ ] **Step 4: Extend cleanup**

  Fechar e zerar o contexto de reprodução em `stopRecording`, na falha fatal do processamento e no caminho de erro de inicialização. Preservar a idempotência existente e não enviar mais de uma mensagem `end`.

- [ ] **Step 5: Run focused tests to verify green**

  Run:

  ```bash
  node --test extension/offscreen-start.test.js
  ```

  Expected: PASS, incluindo os testes novos da Task 1.

- [ ] **Step 6: Run the complete JavaScript suite**

  Run:

  ```bash
  node --test extension/*.test.js
  ```

  Expected: todos os testes Node passam sem warnings de erro não tratado.

---

### Task 3: Atualizar documentação e validar o comportamento real

**Files:**
- Modify: `README.md`
- Modify: `mapa.md`
- Modify: `ROADMAP.md`

**Interfaces:**
- Consumes: comportamento implementado e testes verdes da Task 2.
- Produces: documentação operacional coerente e histórico permanente da mudança.

- [ ] **Step 1: Document the runtime behavior**

  Atualizar `README.md` com a separação entre processamento PCM silencioso e reprodução física best-effort, incluindo que uma saída HDMI/DisplayPort defeituosa pode deixar de reproduzir sem invalidar a gravação.

- [ ] **Step 2: Document affected files and flow**

  Atualizar `mapa.md` para registrar os dois `AudioContext`s em `extension/offscreen.js`, o sink silencioso, a reprodução separada e o comportamento de degradação.

- [ ] **Step 3: Record the roadmap entry**

  Adicionar uma task com ID único, data `2026-12-10`, status concluído, motivo, implementação e validação, preservando o histórico existente.

- [ ] **Step 4: Run project-wide verification**

  Run:

  ```bash
  .venv/bin/python -m pytest scripts/ server/ native_host/ -v
  node --test extension/*.test.js
  ```

  Expected: todas as suítes passam.

- [ ] **Step 5: Perform manual browser validation**

  Com uma saída funcional (som interno ou AG06/AG03), iniciar uma gravação real e confirmar:
  - PCM não-zero para `tab` e `mic`;
  - áudio da aba audível;
  - parada limpa e arquivo persistido.

  Repetir com a saída problemática, quando reproduzível, e confirmar que a falha da reprodução não encerra o processamento PCM. Registrar explicitamente se `tabCapture` ainda falhar antes de entregar o stream, pois esse é um limite fora do contexto de reprodução.

- [ ] **Step 6: Review documentation consistency**

  Conferir que `README.md`, `mapa.md`, `ROADMAP.md`, o spec e este plano descrevem a mesma arquitetura e que nenhum arquivo de produto fora do escopo foi alterado.
