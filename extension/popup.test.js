const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");

function carregarPopup({ lastCaptureError = null } = {}) {
  const ids = [
    "nome",
    "toggle",
    "status",
    "timer",
    "comMic",
    "permMic",
    "serverStatus",
    "serverToggle",
    "serverConfirm",
    "confirmServerStop",
  ];
  const elementos = new Map(ids.map((id) => [id, {
    id,
    checked: true,
    disabled: false,
    hidden: false,
    textContent: "",
    value: "",
    listeners: new Map(),
    addEventListener(type, listener) {
      this.listeners.set(type, listener);
    },
    showModal() {},
    close() {},
  }]));
  let messageListener;
  const chrome = {
    runtime: {
      onMessage: {
        addListener(listener) { messageListener = listener; },
      },
      sendMessage(message, callback) {
        if (message.type === "getState") {
          callback({ recording: false, lastCaptureError });
        } else if (message.type === "server:status") {
          callback({ ok: true, state: "online" });
        }
      },
    },
    storage: {
      session: {
        get(_key, callback) { callback({}); },
        async remove() {},
      },
    },
    tabs: { create() {} },
  };
  const context = vm.createContext({
    chrome,
    clearInterval() {},
    Date,
    document: { getElementById: (id) => elementos.get(id) },
    navigator: { permissions: { query: async () => ({ state: "granted" }) } },
    nextServerState: () => ({ state: "online", message: "Online" }),
    setInterval() { return 1; },
    withMicPreflight: async (_mediaDevices, start) => start(),
    aguardarServidorOnline: async () => {},
  });
  vm.runInContext(
    fs.readFileSync(require.resolve("./popup.js"), "utf8"),
    context,
    { filename: "popup.js" },
  );

  return {
    elementos,
    sendMessage(message) { messageListener(message); },
  };
}

test("mostra no popup a falha persistida quando ele é reaberto", () => {
  const harness = carregarPopup({
    lastCaptureError: "Falha no processamento de áudio. A gravação foi interrompida.",
  });

  assert.equal(
    harness.elementos.get("status").textContent,
    "Erro: Falha no processamento de áudio. A gravação foi interrompida.",
  );
  assert.equal(harness.elementos.get("toggle").textContent, "Gravar");
});

test("mostra imediatamente no popup o erro de captura enviado pelo background", () => {
  const harness = carregarPopup();
  harness.sendMessage({
    type: "capture:error",
    error: "Gravação interrompida: erro no áudio.",
  });

  assert.equal(
    harness.elementos.get("status").textContent,
    "Erro: Gravação interrompida: erro no áudio.",
  );
  assert.equal(harness.elementos.get("toggle").textContent, "Gravar");
});
