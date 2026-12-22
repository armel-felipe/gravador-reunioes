# Captura de áudio fail-closed Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Encerrar imediatamente gravações quando o AudioContext falhar e avisar o usuário, sem manter estado de gravação ativo.

**Architecture:** O documento offscreen detecta erro crítico do AudioContext e envia uma mensagem fatal ao service worker. O background encerra a sessão e as tracks, limpa o estado persistido e comunica a falha ao toaster da aba e ao popup reaberto.

**Tech Stack:** Chrome Manifest V3, Web Audio API, JavaScript, `node:test`.

## Global Constraints

- Alterar somente o fluxo de captura e sua notificação de falha.
- Nunca continuar a gravação após erro crítico de áudio.
- Preservar o áudio já recebido; não apresentar uma sessão falha como concluída com sucesso.
- Não modificar nem incluir no commit alterações locais fora do escopo da captura.

---

### Task 1: Falha do AudioContext no documento offscreen

**Files:**
- Modify: `extension/offscreen.js`
- Test: `extension/offscreen-start.test.js`

**Interfaces:**
- Consumes: eventos `error` e mudança para estado não operacional do `AudioContext`.
- Produces: mensagem `capture:fatal-error` com texto legível e cleanup idempotente.

- [x] **Step 1: Escrever teste vermelho**

Adicionar um caso de teste com `AudioContext` falso que dispara `error` depois de iniciar. Verificar que o erro é comunicado, as tracks param, o WebSocket não recebe mais áudio e a falha não retorna estado de gravação ativa.

- [x] **Step 2: Rodar regressão específica**

Run: `node --test extension/offscreen-start.test.js`
Expected: FAIL porque `offscreen.js` ainda não trata o evento `error`.

- [x] **Step 3: Implementar tratamento fatal idempotente**

Instalar o listener do contexto antes de conectar os canais. Na primeira falha, marcar a sessão como falha, encerrar a captura e notificar o background. Ignorar eventos repetidos enquanto a limpeza estiver em curso. Não reiniciar o contexto nem continuar a gravação.

- [x] **Step 4: Rodar regressão específica**

Run: `node --test extension/offscreen-start.test.js`
Expected: PASS; os testes de inicialização existentes continuam passando.

### Task 2: Limpeza no background e aviso visível

**Files:**
- Modify: `extension/background.js`
- Modify: `extension/toaster-content.js`
- Modify: `extension/popup.js`
- Test: `extension/background-stop.test.js`
- Test: `extension/toaster-content.test.js`
- Test: `extension/popup.test.js`

**Interfaces:**
- Consumes: `{ type: "capture:fatal-error", error }` enviado pelo documento offscreen.
- Produces: estado de sessão parado, `toaster:error` na aba de gravação e mensagem persistida para o popup.

- [x] **Step 1: Escrever testes vermelhos**

Cobrir a limpeza de `recording`, `startTime` e `recordingTabId`; confirmar envio de `toaster:error` à aba correta e disponibilização da mensagem de falha ao popup quando ele for aberto.

- [x] **Step 2: Rodar testes específicos**

Run: `node --test extension/background-stop.test.js extension/toaster-content.test.js extension/popup.test.js`
Expected: FAIL nos novos comportamentos; `extension/popup.test.js` será criado para cobrir a leitura da falha persistida.

- [x] **Step 3: Implementar propagação e apresentação do erro**

O background encerra o offscreen e a sessão de forma idempotente, grava a falha em `chrome.storage.session` e encaminha `toaster:error` à aba que gravava. O toaster troca o estado de gravação por uma mensagem de erro, sem botão que sugira retomada. O popup exibe a falha ao consultar o estado.

- [x] **Step 4: Rodar testes específicos**

Run: `node --test extension/background-stop.test.js extension/toaster-content.test.js extension/popup.test.js`
Expected: PASS.

### Task 3: Verificação final e commit seletivo

**Files:**
- Teste: `extension/*.test.js`
- Alterações para commit: somente arquivos do fluxo de captura alterados nesta tarefa e testes correspondentes.

- [x] **Step 1: Rodar a suíte completa da extensão**

Run: `node --test extension/*.test.js`
Expected: exit code 0, sem testes falhos.

- [x] **Step 2: Verificar diff e escopo**

Run: `git diff --check` e `git status --short`.
Expected: sem erros de whitespace; nenhum arquivo fora da captura será preparado para commit.

- [x] **Step 3: Fazer commit das mudanças verificadas**

Adicionar explicitamente somente os arquivos da captura, revisar `git diff --cached`, então commitar com a mensagem `fix(extension): stop recording on audio context failure`.
