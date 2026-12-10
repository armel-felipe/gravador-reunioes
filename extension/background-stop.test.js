const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");

function carregarBackground({ respostaOffscreen = new Promise(() => {}) } = {}) {
  const mensagensToaster = [];
  let listener;

  const chrome = {
    offscreen: {
      async hasDocument() { return true; },
      async closeDocument() {},
    },
    runtime: {
      onInstalled: { addListener() {} },
      onStartup: { addListener() {} },
      onMessage: { addListener(fn) { listener = fn; } },
      sendMessage: async () => respostaOffscreen,
    },
    storage: {
      session: {
        async get(keys) {
          if (keys === "recordingTabId") return { recordingTabId: 123 };
          return {};
        },
        async set() {},
        async remove() {},
      },
    },
    tabs: {
      async query() { return [{ id: 123 }]; },
      async sendMessage(tabId, mensagem) {
        mensagensToaster.push({ tabId, mensagem });
      },
    },
  };

  const contexto = vm.createContext({
    chrome,
    importScripts() {},
    MENSAGEM_PARAR_OFFSCREEN: "offscreen:stop",
    setTimeout,
    clearTimeout,
    Promise,
  });
  const codigo = fs.readFileSync(require.resolve("./background.js"), "utf8");
  vm.runInContext(codigo, contexto, { filename: "background.js" });

  return { listener, mensagensToaster };
}

test("esconde o toaster imediatamente enquanto a parada do offscreen finaliza", async () => {
  const { listener, mensagensToaster } = carregarBackground();
  const respostas = [];

  listener({ type: "stop" }, {}, (resposta) => respostas.push(resposta));
  await new Promise((resolve) => setTimeout(resolve, 20));

  assert.deepEqual(JSON.parse(JSON.stringify(mensagensToaster)), [
    { tabId: 123, mensagem: { type: "toaster:hide" } },
  ]);
  assert.deepEqual(respostas, []);
});

test("encerra a sessão e mostra erro no toaster quando o áudio falha", async () => {
  const estado = {
    recording: true,
    recordingTabId: 123,
    startTime: 1000,
  };
  const mensagensToaster = [];
  let listener;
  const chrome = {
    offscreen: {
      async hasDocument() { return true; },
      async closeDocument() {},
    },
    runtime: {
      onInstalled: { addListener() {} },
      onStartup: { addListener() {} },
      onMessage: { addListener(fn) { listener = fn; } },
      async sendMessage() { return { ok: true }; },
    },
    storage: {
      session: {
        async get(keys) {
          if (Array.isArray(keys)) {
            return Object.fromEntries(keys.map((key) => [key, estado[key]]));
          }
          return { [keys]: estado[keys] };
        },
        async set(values) { Object.assign(estado, values); },
        async remove(...keys) { keys.forEach((key) => delete estado[key]); },
      },
    },
    tabs: {
      async query() { return [{ id: 123 }]; },
      async sendMessage(tabId, message) {
        mensagensToaster.push({ tabId, message });
      },
    },
  };
  const context = vm.createContext({
    chrome,
    importScripts() {},
    MENSAGEM_PARAR_OFFSCREEN: "offscreen:stop",
    Promise,
    setTimeout,
    clearTimeout,
  });
  vm.runInContext(
    fs.readFileSync(require.resolve("./background.js"), "utf8"),
    context,
    { filename: "background.js" },
  );

  const response = await new Promise((resolve) => {
    const keepChannelOpen = listener({
      type: "capture:fatal-error",
      error: "Falha no processamento de áudio.",
    }, {}, resolve);
    assert.equal(keepChannelOpen, true);
  });

  assert.deepEqual(JSON.parse(JSON.stringify(response)), { ok: true });
  assert.equal(estado.recording, false);
  assert.equal(estado.startTime, undefined);
  assert.equal(estado.recordingTabId, undefined);
  assert.equal(estado.lastCaptureError, "Falha no processamento de áudio.");
  assert.deepEqual(JSON.parse(JSON.stringify(mensagensToaster.slice(-1))), [{
    tabId: 123,
    message: {
      type: "toaster:error",
      error: "Falha no processamento de áudio.",
    },
  }]);
});
