const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");
const position = require("./toaster-position.js");
const { prepararToaster } = require("./toaster-lifecycle.js");

test("loads toaster positioning before the content script", () => {
  const manifest = JSON.parse(
    fs.readFileSync(path.join(__dirname, "manifest.json"), "utf8"),
  );
  assert.deepEqual(manifest.content_scripts[0].js, [
    "toaster-lifecycle.js",
    "toaster-position.js",
    "toaster-content.js",
  ]);
});

class FakeElement {
  constructor(id = "") {
    this.id = id;
    this.style = { display: "none", left: "", top: "", right: "", bottom: "" };
    this.listeners = new Map();
    this.children = [];
    this.parentNode = null;
    this.textContent = "";
    this.disabled = false;
    this.attributes = {};
  }

  set cssText(value) {
    this._cssText = value;
  }

  get cssText() {
    return this._cssText || "";
  }

  set innerHTML(value) {
    this._innerHTML = value;
    for (const id of ["gravador-timer", "gravador-stop", "gravador-drag"]) {
      if (value.includes(`id="${id}"`)) {
        const child = new FakeElement(id);
        child.parentNode = this;
        const match = value.match(new RegExp(`<button[^>]*id="${id}"[^>]*>`));
        if (match) {
          for (const [, name, attribute] of match[0].matchAll(/([\w-]+)="([^"]*)"/g)) {
            child.setAttribute(name, attribute);
          }
        }
        this.children.push(child);
      }
    }
  }

  get innerHTML() {
    return this._innerHTML || "";
  }

  appendChild(child) {
    child.parentNode = this;
    this.children.push(child);
    return child;
  }

  removeChild(child) {
    this.children = this.children.filter((entry) => entry !== child);
    child.parentNode = null;
  }

  remove() {
    if (this.parentNode) this.parentNode.removeChild(this);
  }

  querySelector(selector) {
    return this.children.find((child) => `#${child.id}` === selector) || null;
  }

  addEventListener(type, listener) {
    const listeners = this.listeners.get(type) || [];
    listeners.push(listener);
    this.listeners.set(type, listeners);
  }

  setAttribute(name, value) {
    this.attributes[name] = value;
  }

  getAttribute(name) {
    return this.attributes[name] ?? null;
  }

  getBoundingClientRect() {
    return {
      left: Number.parseFloat(this.style.left) || 0,
      top: Number.parseFloat(this.style.top) || 0,
      width: 200,
      height: 40,
      right: (Number.parseFloat(this.style.left) || 0) + 200,
      bottom: (Number.parseFloat(this.style.top) || 0) + 40,
    };
  }

  setPointerCapture(pointerId) {
    this.capturedPointerId = pointerId;
  }

  dispatch(type, event = {}) {
    const listeners = this.listeners.get(type) || [];
    for (const listener of listeners) listener({ target: this, ...event });
  }
}

function createToasterContext(savedPosition = undefined, options = {}) {
  const elements = new Map();
  const documentElement = new FakeElement("documentElement");
  const document = {
    documentElement,
    createElement() {
      const element = new FakeElement();
      Object.defineProperty(element, "id", {
        get() { return this._id; },
        set(value) {
          this._id = value;
          elements.set(value, this);
        },
      });
      return element;
    },
    getElementById(id) {
      return elements.get(id) || null;
    },
  };
  let messageListener;
  let now = options.now ?? 10_000;
  let currentState = { recording: false, isRecordingTab: false };
  const storageWrites = [];
  const sentMessages = [];
  const windowListeners = new Map();
  const window = {
    innerWidth: options.innerWidth ?? 1000,
    innerHeight: options.innerHeight ?? 800,
    addEventListener(type, listener) {
      windowListeners.set(type, listener);
    },
  };
  const chrome = {
    runtime: {
      onMessage: {
        addListener(listener) {
          messageListener = listener;
        },
      },
      sendMessage(message, callback) {
        sentMessages.push(message);
        if (message.type === "getState" && callback) callback(currentState);
        if (message.type === "stop") return Promise.resolve({ ok: true });
        return Promise.resolve(currentState);
      },
    },
    storage: {
      local: {
        async get(key) {
          if (options.getRejects) throw new Error("storage unavailable");
          return { [key]: savedPosition };
        },
        async set(value) {
          if (options.setRejects) throw new Error("storage unavailable");
          storageWrites.push(value);
        },
      },
    },
  };
  const context = vm.createContext({
    chrome,
    clearInterval() {},
    Date: { now: () => now },
    desnormalizarPosicao: position.desnormalizarPosicao,
    document,
    limitarPosicao: position.limitarPosicao,
    normalizarPosicao: position.normalizarPosicao,
    prepararToaster,
    posicaoInicial: position.posicaoInicial,
    setInterval() { return 1; },
    window,
  });
  const source = fs.readFileSync(require.resolve("./toaster-content.js"), "utf8");
  vm.runInContext(source, context, { filename: "toaster-content.js" });

  return {
    chrome,
    elements,
    getMessageListener: () => messageListener,
    getNow: () => now,
    getWindowListener: (type) => windowListeners.get(type),
    setNow(value) { now = value; },
    setState(value) { currentState = value; },
    storageWrites,
    sentMessages,
    window,
  };
}

async function flushPromises() {
  await new Promise((resolve) => setImmediate(resolve));
}

test("shows at top-center when there is no saved position", async () => {
  const harness = createToasterContext();
  harness.getMessageListener()({ type: "toaster:show", startTime: 5000 });
  await flushPromises();

  const toaster = harness.elements.get("gravador-toaster");
  assert.equal(toaster.style.display, "flex");
  assert.equal(toaster.style.left, "400px");
  assert.equal(toaster.style.top, "16px");
  assert.ok(toaster.querySelector("#gravador-drag"));
});

test("restores a saved normalized position after measuring the toaster", async () => {
  const harness = createToasterContext({ x: 0.75, y: 0.5 });
  harness.getMessageListener()({ type: "toaster:show", startTime: 5000 });
  await flushPromises();

  const toaster = harness.elements.get("gravador-toaster");
  assert.equal(toaster.style.left, "600px");
  assert.equal(toaster.style.top, "380px");
});

test("moves only from the dedicated handle and persists after pointer release", async () => {
  const harness = createToasterContext();
  await flushPromises();
  harness.getMessageListener()({ type: "toaster:show", startTime: 5000 });
  await flushPromises();
  const toaster = harness.elements.get("gravador-toaster");
  const handle = toaster.querySelector("#gravador-drag");
  let prevented = false;

  handle.dispatch("pointerdown", {
    button: 0,
    clientX: 410,
    clientY: 25,
    isPrimary: true,
    pointerId: 7,
    preventDefault() { prevented = true; },
  });
  handle.dispatch("pointermove", {
    clientX: 510,
    clientY: 125,
    pointerId: 7,
    preventDefault() {},
  });
  handle.dispatch("pointerup", { pointerId: 7 });
  await flushPromises();

  assert.equal(prevented, true);
  assert.equal(handle.capturedPointerId, 7);
  assert.equal(toaster.style.left, "500px");
  assert.equal(toaster.style.top, "116px");
  assert.equal(harness.sentMessages.some((message) => message.type === "stop"), false);
  assert.deepEqual(JSON.parse(JSON.stringify(harness.storageWrites.at(-1))), {
    gravadorToasterPosition: { x: 0.625, y: 116 / 760 },
  });
});

test("keyboard arrows move the toaster and persist normalized coordinates", async () => {
  const harness = createToasterContext();
  await flushPromises();
  const toaster = harness.elements.get("gravador-toaster");
  const handle = toaster.querySelector("#gravador-drag");
  let prevented = false;

  handle.dispatch("keydown", {
    key: "ArrowRight",
    shiftKey: false,
    preventDefault() { prevented = true; },
  });
  await flushPromises();

  assert.equal(handle.getAttribute("aria-label"), "Mover painel de gravação");
  assert.equal(prevented, true);
  assert.equal(toaster.style.left, "410px");
  assert.equal(toaster.style.top, "16px");
  assert.deepEqual(JSON.parse(JSON.stringify(harness.storageWrites.at(-1))), {
    gravadorToasterPosition: { x: 410 / 800, y: 16 / 760 },
  });
});

test("keeps the original start time after moving and hiding/showing", async () => {
  const harness = createToasterContext();
  await flushPromises();
  harness.getMessageListener()({ type: "toaster:show", startTime: 5000 });
  await flushPromises();
  harness.setNow(12_000);
  harness.getMessageListener()({ type: "toaster:hide" });
  harness.getMessageListener()({ type: "toaster:show", startTime: 5000 });
  await flushPromises();

  assert.equal(
    harness.elements.get("gravador-toaster").querySelector("#gravador-timer").textContent,
    "00:07",
  );
});

test("continues showing the toaster when storage is unavailable", async () => {
  const harness = createToasterContext(undefined, { getRejects: true, setRejects: true });
  harness.getMessageListener()({ type: "toaster:show", startTime: 5000 });
  await flushPromises();

  const toaster = harness.elements.get("gravador-toaster");
  assert.equal(toaster.style.display, "flex");
  assert.equal(toaster.style.left, "400px");
});

test("keeps the toaster clamped after the viewport shrinks below its size", async () => {
  const harness = createToasterContext(undefined, { innerWidth: 1000, innerHeight: 800 });
  await flushPromises();
  const toaster = harness.elements.get("gravador-toaster");
  harness.window.innerWidth = 100;
  harness.window.innerHeight = 20;
  harness.getWindowListener("resize")();

  assert.equal(toaster.style.left, "0px");
  assert.equal(toaster.style.top, "0px");
});

test("clicking stop still sends exactly one stop message", async () => {
  const harness = createToasterContext();
  const stop = harness.elements.get("gravador-toaster").querySelector("#gravador-stop");
  stop.dispatch("click");
  await flushPromises();

  assert.equal(harness.sentMessages.filter((message) => message.type === "stop").length, 1);
});
