const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");

test("não abre sessão nem deixa áudio parcial se o microfone não puder iniciar", async () => {
  let runtimeListener;
  let websocketCount = 0;
  const mensagensServidor = [];
  const chamadasGetUserMedia = [];

  const tabTrack = { stopped: false, stop() { this.stopped = true; } };
  const tabStream = { getTracks: () => [tabTrack] };

  class FakeWebSocket {
    static OPEN = 1;
    static CLOSING = 2;

    constructor() {
      websocketCount += 1;
      this.readyState = FakeWebSocket.OPEN;
      queueMicrotask(() => this.onopen?.());
    }

    send(raw) {
      const mensagem = JSON.parse(raw);
      mensagensServidor.push(mensagem);
      if (mensagem.type === "start") {
        queueMicrotask(() => this.onmessage?.({
          data: JSON.stringify({ type: "started" }),
        }));
      }
    }

    close() {
      this.readyState = 3;
    }
  }

  const chrome = {
    runtime: {
      getURL: (path) => `chrome-extension://test/${path}`,
      onMessage: { addListener: (listener) => { runtimeListener = listener; } },
    },
  };

  const contexto = vm.createContext({
    chrome,
    WebSocket: FakeWebSocket,
    navigator: {
      mediaDevices: {
        async getUserMedia(constraints) {
          chamadasGetUserMedia.push(constraints);
          if (constraints.audio?.mandatory?.chromeMediaSource === "tab") {
            return tabStream;
          }
          const error = new Error("Permission dismissed");
          error.name = "NotAllowedError";
          throw error;
        },
      },
    },
    AudioContext: class {
      constructor() {
        this.sampleRate = 44100;
        this.audioWorklet = { addModule: async () => {} };
      }
      createMediaStreamSource() {
        return { connect() {} };
      }
      createGain() {
        return { gain: { value: 1 }, connect() {} };
      }
    },
    AudioWorkletNode: class {
      constructor() {
        const listeners = new Set();
        this.port = {
          addEventListener: (_type, listener) => listeners.add(listener),
          removeEventListener: (_type, listener) => listeners.delete(listener),
          start() {},
          postMessage(message) {
            if (message.type === "flush") {
              queueMicrotask(() => {
                for (const listener of listeners) listener({ data: { type: "flushed" } });
              });
            }
          },
        };
      }
      connect() {}
    },
    setTimeout,
    clearTimeout,
    Promise,
    Uint8Array,
    JSON,
    btoa: (value) => Buffer.from(value, "binary").toString("base64"),
    MENSAGEM_PARAR_OFFSCREEN: "stop-offscreen",
    aguardarEncerramento: async () => {},
  });

  vm.runInContext(
    fs.readFileSync(require.resolve("./offscreen.js"), "utf8"),
    contexto,
    { filename: "offscreen.js" },
  );

  const resposta = await new Promise((resolve) => {
    runtimeListener(
      { type: "start", nome: "teste_microfone", streamId: "stream-id", comMic: true },
      {},
      resolve,
    );
  });

  assert.equal(resposta.ok, false);
  assert.equal(chamadasGetUserMedia.length, 1);
  assert.equal(chamadasGetUserMedia[0].audio, true);
  assert.equal(websocketCount, 0);
  assert.deepEqual(mensagensServidor, []);
  assert.equal(tabTrack.stopped, false);
});

test("não marca a gravação como iniciada se o AudioContext permanecer suspenso", async () => {
  let runtimeListener;
  let websocketCount = 0;
  let resumeCalled = false;
  const mensagensServidor = [];
  const tabTrack = { stopped: false, stop() { this.stopped = true; } };
  const tabStream = { getTracks: () => [tabTrack] };

  class FakeWebSocket {
    static OPEN = 1;
    static CLOSING = 2;
    constructor() {
      websocketCount += 1;
      this.readyState = FakeWebSocket.OPEN;
      queueMicrotask(() => this.onopen?.());
    }
    send(raw) {
      const mensagem = JSON.parse(raw);
      mensagensServidor.push(mensagem);
      if (mensagem.type === "start") {
        queueMicrotask(() => this.onmessage?.({
          data: JSON.stringify({ type: "started" }),
        }));
      }
    }
    close() { this.readyState = 3; }
  }

  const contexto = vm.createContext({
    chrome: {
      runtime: {
        getURL: (path) => `chrome-extension://test/${path}`,
        onMessage: { addListener: (listener) => { runtimeListener = listener; } },
      },
    },
    WebSocket: FakeWebSocket,
    navigator: {
      mediaDevices: {
        async getUserMedia() { return tabStream; },
      },
    },
    AudioContext: class {
      constructor() {
        this.sampleRate = 44100;
        this.state = "suspended";
        this.audioWorklet = { addModule: async () => {} };
      }
      addEventListener() {}
      async resume() { resumeCalled = true; }
      async close() { this.state = "closed"; }
      createMediaStreamSource() { return { connect() {} }; }
      createGain() { return { gain: { value: 1 }, connect() {} }; }
    },
    AudioWorkletNode: class {
      constructor() {
        const listeners = new Set();
        this.port = {
          addEventListener: (_type, listener) => listeners.add(listener),
          removeEventListener: (_type, listener) => listeners.delete(listener),
          start() {},
          postMessage(message) {
            if (message.type === "flush") {
              queueMicrotask(() => {
                for (const listener of listeners) listener({ data: { type: "flushed" } });
              });
            }
          },
        };
      }
      connect() {}
    },
    setTimeout,
    clearTimeout,
    Promise,
    Uint8Array,
    JSON,
    btoa: (value) => Buffer.from(value, "binary").toString("base64"),
    MENSAGEM_PARAR_OFFSCREEN: "stop-offscreen",
    aguardarEncerramento: async () => {},
  });

  vm.runInContext(
    fs.readFileSync(require.resolve("./offscreen.js"), "utf8"),
    contexto,
    { filename: "offscreen.js" },
  );

  const resposta = await new Promise((resolve) => {
    runtimeListener(
      { type: "start", nome: "teste_audio_contexto", streamId: "stream-id", comMic: false },
      {},
      resolve,
    );
  });

  assert.equal(resposta.ok, false);
  assert.equal(resumeCalled, true);
  assert.equal(websocketCount, 0);
  assert.deepEqual(mensagensServidor, []);
  assert.equal(tabTrack.stopped, true);
});

test("interrompe a captura e comunica falha se o AudioContext emitir erro", async () => {
  let runtimeListener;
  let audioContext;
  const mensagensRuntime = [];
  const mensagensServidor = [];
  const tabTrack = { stopped: false, stop() { this.stopped = true; } };
  const tabStream = { getTracks: () => [tabTrack] };

  class FakeWebSocket {
    static OPEN = 1;
    static CLOSING = 2;
    constructor() {
      this.readyState = FakeWebSocket.OPEN;
      this.listeners = new Map();
      queueMicrotask(() => this.onopen?.());
    }
    addEventListener(type, listener) {
      const listeners = this.listeners.get(type) || [];
      listeners.push(listener);
      this.listeners.set(type, listeners);
    }
    removeEventListener(type, listener) {
      this.listeners.set(type, (this.listeners.get(type) || []).filter((item) => item !== listener));
    }
    send(raw) {
      const mensagem = JSON.parse(raw);
      mensagensServidor.push(mensagem);
      if (mensagem.type === "start") {
        queueMicrotask(() => this.onmessage?.({
          data: JSON.stringify({ type: "started" }),
        }));
      }
    }
    close() {
      this.readyState = 3;
      for (const listener of this.listeners.get("close") || []) listener();
    }
  }

  class FakeAudioContext {
    constructor() {
      audioContext = this;
      this.sampleRate = 44100;
      this.state = "running";
      this.listeners = new Map();
      this.audioWorklet = { addModule: async () => {} };
    }
    addEventListener(type, listener) {
      const listeners = this.listeners.get(type) || [];
      listeners.push(listener);
      this.listeners.set(type, listeners);
    }
    dispatch(type, event = {}) {
      for (const listener of this.listeners.get(type) || []) listener(event);
    }
    async resume() {}
    async close() { this.state = "closed"; }
    createMediaStreamSource() { return { connect() {} }; }
    createGain() { return { gain: { value: 1 }, connect() {} }; }
  }

  const contexto = vm.createContext({
    chrome: {
      runtime: {
        getURL: (path) => `chrome-extension://test/${path}`,
        onMessage: { addListener: (listener) => { runtimeListener = listener; } },
        async sendMessage(message) {
          mensagensRuntime.push(message);
        },
      },
    },
    WebSocket: FakeWebSocket,
    navigator: {
      mediaDevices: {
        async getUserMedia() { return tabStream; },
      },
    },
    AudioContext: FakeAudioContext,
    AudioWorkletNode: class {
      constructor() {
        this.port = {
          addEventListener() {},
          removeEventListener() {},
          start() {},
          postMessage() {},
        };
      }
      connect() {}
    },
    setTimeout,
    clearTimeout,
    Promise,
    Uint8Array,
    JSON,
    btoa: (value) => Buffer.from(value, "binary").toString("base64"),
    MENSAGEM_PARAR_OFFSCREEN: "stop-offscreen",
    aguardarEncerramento: async () => {},
  });

  vm.runInContext(
    fs.readFileSync(require.resolve("./offscreen.js"), "utf8"),
    contexto,
    { filename: "offscreen.js" },
  );

  const resposta = await new Promise((resolve) => {
    runtimeListener(
      { type: "start", nome: "teste_erro_audio", streamId: "stream-id", comMic: false },
      {},
      resolve,
    );
  });
  assert.equal(resposta.ok, true);

  audioContext.state = "closed";
  audioContext.dispatch("statechange");
  audioContext.dispatch("error", {
    error: new Error("audio renderer failed"),
  });
  await new Promise((resolve) => setImmediate(resolve));

  assert.equal(tabTrack.stopped, true);
  assert.equal(audioContext.state, "closed");
  assert.equal(mensagensServidor.at(-1).type, "end");
  assert.deepEqual(JSON.parse(JSON.stringify(mensagensRuntime)), [{
    type: "capture:fatal-error",
    error: "Falha no dispositivo ou no processamento de áudio. A gravação foi interrompida.",
  }]);
});

test("não converte erro tardio do AudioContext em falha durante parada normal", async () => {
  let runtimeListener;
  let audioContext;
  let flushListener;
  const mensagensRuntime = [];
  const mensagensServidor = [];
  const tabTrack = { stopped: false, stop() { this.stopped = true; } };
  const tabStream = { getTracks: () => [tabTrack] };

  class FakeWebSocket {
    static OPEN = 1;
    static CLOSING = 2;
    constructor() {
      this.readyState = FakeWebSocket.OPEN;
      this.listeners = new Map();
      queueMicrotask(() => this.onopen?.());
    }
    addEventListener(type, listener) {
      const listeners = this.listeners.get(type) || [];
      listeners.push(listener);
      this.listeners.set(type, listeners);
    }
    removeEventListener(type, listener) {
      this.listeners.set(type, (this.listeners.get(type) || []).filter((item) => item !== listener));
    }
    send(raw) {
      const mensagem = JSON.parse(raw);
      mensagensServidor.push(mensagem);
      if (mensagem.type === "start") {
        queueMicrotask(() => this.onmessage?.({
          data: JSON.stringify({ type: "started" }),
        }));
      }
    }
    close() { this.readyState = 3; }
  }

  class FakeAudioContext {
    constructor() {
      audioContext = this;
      this.sampleRate = 44100;
      this.state = "running";
      this.listeners = new Map();
      this.audioWorklet = { addModule: async () => {} };
    }
    addEventListener(type, listener) {
      const listeners = this.listeners.get(type) || [];
      listeners.push(listener);
      this.listeners.set(type, listeners);
    }
    dispatch(type) {
      for (const listener of this.listeners.get(type) || []) listener({});
    }
    async resume() {}
    async close() { this.state = "closed"; }
    createMediaStreamSource() { return { connect() {} }; }
    createGain() { return { gain: { value: 1 }, connect() {} }; }
  }

  const contexto = vm.createContext({
    chrome: {
      runtime: {
        getURL: (path) => `chrome-extension://test/${path}`,
        onMessage: { addListener: (listener) => { runtimeListener = listener; } },
        async sendMessage(message) { mensagensRuntime.push(message); },
      },
    },
    WebSocket: FakeWebSocket,
    navigator: { mediaDevices: { async getUserMedia() { return tabStream; } } },
    AudioContext: FakeAudioContext,
    AudioWorkletNode: class {
      constructor() {
        const listeners = new Set();
        this.port = {
          addEventListener(_type, listener) { listeners.add(listener); },
          removeEventListener(_type, listener) { listeners.delete(listener); },
          start() {},
          postMessage(message) {
            if (message.type === "flush") {
              flushListener = () => {
                for (const listener of listeners) listener({ data: { type: "flushed" } });
              };
            }
          },
        };
      }
      connect() {}
    },
    setTimeout,
    clearTimeout,
    Promise,
    Uint8Array,
    JSON,
    btoa: (value) => Buffer.from(value, "binary").toString("base64"),
    MENSAGEM_PARAR_OFFSCREEN: "stop-offscreen",
    aguardarEncerramento: async (socket) => {
      socket.send(JSON.stringify({ type: "end" }));
    },
  });

  vm.runInContext(
    fs.readFileSync(require.resolve("./offscreen.js"), "utf8"),
    contexto,
    { filename: "offscreen.js" },
  );

  const inicio = await new Promise((resolve) => {
    runtimeListener(
      { type: "start", nome: "teste_parada_normal", streamId: "stream-id", comMic: false },
      {},
      resolve,
    );
  });
  assert.equal(inicio.ok, true);

  const parada = new Promise((resolve) => {
    runtimeListener({ type: "stop-offscreen" }, {}, resolve);
  });
  audioContext.dispatch("error");
  assert.deepEqual(JSON.parse(JSON.stringify(mensagensRuntime)), []);

  flushListener();
  const respostaParada = await parada;
  assert.equal(respostaParada.ok, true);
  assert.equal(tabTrack.stopped, true);
  assert.equal(mensagensServidor.at(-1).type, "end");
  assert.deepEqual(JSON.parse(JSON.stringify(mensagensRuntime)), []);
});
