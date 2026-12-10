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

test("substitui o timer por uma falha visível e desativa a parada ao receber erro", () => {
  const harness = createToasterContext(undefined);
  harness.getMessageListener()({ type: "toaster:show", startTime: 5000 });
  harness.getMessageListener()({
    type: "toaster:error",
    error: "Gravação interrompida: erro no áudio.",
  });

  assert.equal(
    harness.elements.get("gravador-toaster").querySelector("#gravador-timer").textContent,
    "Gravação interrompida: erro no áudio.",
  );
  assert.equal(harness.elements.get("gravador-toaster").querySelector("#gravador-stop").disabled, true);
  assert.equal(harness.elements.get("gravador-toaster").querySelector("#gravador-stop").textContent, "Interrompida");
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
    if (this.style.display === "none") {
      const left = Number.parseFloat(this.style.left) || 0;
      const top = Number.parseFloat(this.style.top) || 0;
      return { left, top, width: 0, height: 0, right: left, bottom: top };
    }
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
  let currentState = options.initialState || { recording: false, isRecordingTab: false };
  const storageWrites = [];
  const sharedStorage = options.sharedStorage || { gravadorToasterPosition: savedPosition };
  let storageReads = 0;
  let storageSetAttempts = 0;
  let pendingStateCallback = null;
  let invalidRuntime = false;
  const sentMessages = [];
  const windowListeners = new Map();
  const window = {
    innerWidth: options.innerWidth ?? 1000,
    innerHeight: options.innerHeight ?? 800,
    addEventListener(type, listener) {
      windowListeners.set(type, listener);
    },
    removeEventListener(type) {
      windowListeners.delete(type);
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
        if (invalidRuntime) {
          return Promise.reject(new Error("Extension context invalidated"));
        }
        sentMessages.push(message);
        if (message.type === "getState" && callback) {
          if (options.deferState) pendingStateCallback = callback;
          else callback(currentState);
        }
        if (message.type === "stop") return Promise.resolve({ ok: true });
        return Promise.resolve(currentState);
      },
    },
    storage: {
      local: {
        async get(key) {
          storageReads += 1;
          if (options.getRejects) throw new Error("storage unavailable");
          return { [key]: sharedStorage[key] };
        },
        async set(value) {
          storageSetAttempts += 1;
          if (options.setRejects) throw new Error("storage unavailable");
          storageWrites.push(value);
          Object.assign(sharedStorage, value);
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
    invalidateRuntime() { invalidRuntime = true; },
    respondState(state) {
      currentState = state;
      pendingStateCallback?.(state);
      pendingStateCallback = null;
    },
    setNow(value) { now = value; },
    setState(value) { currentState = value; },
    storageWrites,
    storageReads: () => storageReads,
    storageSetAttempts: () => storageSetAttempts,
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
    isTrusted: true,
    pointerId: 7,
    preventDefault() { prevented = true; },
  });
  handle.dispatch("pointermove", {
    clientX: 510,
    clientY: 125,
    isTrusted: true,
    pointerId: 7,
    preventDefault() {},
  });
  handle.dispatch("pointerup", { isTrusted: true, pointerId: 7 });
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
  harness.getMessageListener()({ type: "toaster:show", startTime: 5000 });
  await flushPromises();
  const toaster = harness.elements.get("gravador-toaster");
  const handle = toaster.querySelector("#gravador-drag");
  let prevented = false;

  handle.dispatch("keydown", {
    key: "ArrowRight",
    shiftKey: false,
    isTrusted: true,
    preventDefault() { prevented = true; },
  });
  await flushPromises();

  assert.equal(handle.getAttribute("aria-label"), "Mover painel de gravação");
  assert.equal(
    handle.getAttribute("title"),
    "Arraste para mover. Use as setas; Shift+setas ajusta com passos menores.",
  );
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
  const toaster = harness.elements.get("gravador-toaster");
  const handle = toaster.querySelector("#gravador-drag");
  handle.dispatch("pointerdown", {
    button: 0, clientX: 410, clientY: 25, isPrimary: true, isTrusted: true, pointerId: 5,
    preventDefault() {},
  });
  handle.dispatch("pointermove", {
    clientX: 510, clientY: 125, isTrusted: true, pointerId: 5, preventDefault() {},
  });
  handle.dispatch("pointerup", { isTrusted: true, pointerId: 5 });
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
  const handle = toaster.querySelector("#gravador-drag");
  handle.dispatch("pointerdown", {
    button: 0, clientX: 410, clientY: 25, isPrimary: true, isTrusted: true, pointerId: 6,
    preventDefault() {},
  });
  handle.dispatch("pointermove", {
    clientX: 510, clientY: 125, isTrusted: true, pointerId: 6, preventDefault() {},
  });
  handle.dispatch("pointerup", { isTrusted: true, pointerId: 6 });
  await flushPromises();
  assert.equal(toaster.style.left, "500px");
  assert.equal(harness.storageSetAttempts(), 1);
});

test("keeps the toaster clamped after the viewport shrinks below its size", async () => {
  const harness = createToasterContext(undefined, { innerWidth: 1000, innerHeight: 800 });
  harness.getMessageListener()({ type: "toaster:show", startTime: 5000 });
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
  stop.dispatch("click", { isTrusted: true });
  await flushPromises();

  assert.equal(harness.sentMessages.filter((message) => message.type === "stop").length, 1);
});

test("page-generated stop clicks cannot stop an active recording", async () => {
  const harness = createToasterContext();
  const stop = harness.elements.get("gravador-toaster").querySelector("#gravador-stop");
  stop.dispatch("click", { isTrusted: false });
  await flushPromises();

  assert.equal(harness.sentMessages.filter((message) => message.type === "stop").length, 0);
});

test("does not read the global position from an inactive page", async () => {
  const harness = createToasterContext({ x: 0.75, y: 0.5 });
  await flushPromises();

  assert.equal(harness.storageReads(), 0);
});

test("an already-open tab reads the latest position when it starts recording", async () => {
  const sharedStorage = { gravadorToasterPosition: { x: 0.5, y: 0.5 } };
  const tabA = createToasterContext(undefined, { sharedStorage });
  const tabB = createToasterContext(undefined, { sharedStorage });
  await flushPromises();
  tabA.getMessageListener()({ type: "toaster:show", startTime: 5000 });
  await flushPromises();
  const handleA = tabA.elements.get("gravador-toaster").querySelector("#gravador-drag");
  handleA.dispatch("pointerdown", {
    button: 0, clientX: 410, clientY: 25, isPrimary: true, isTrusted: true, pointerId: 3,
    preventDefault() {},
  });
  handleA.dispatch("pointermove", {
    clientX: 510, clientY: 125, isTrusted: true, pointerId: 3, preventDefault() {},
  });
  handleA.dispatch("pointerup", { isTrusted: true, pointerId: 3 });
  await flushPromises();

  tabB.getMessageListener()({ type: "toaster:show", startTime: 5000 });
  await flushPromises();
  assert.equal(
    tabB.elements.get("gravador-toaster").style.left,
    tabA.elements.get("gravador-toaster").style.left,
  );
  assert.equal(
    tabB.elements.get("gravador-toaster").style.top,
    tabA.elements.get("gravador-toaster").style.top,
  );
});

test("resizing a hidden tab neither saves coordinates nor shows the toaster offscreen", async () => {
  const harness = createToasterContext({ x: 0.5, y: 0.5 });
  await flushPromises();
  harness.window.innerWidth = 300;
  harness.getWindowListener("resize")();
  await flushPromises();
  assert.equal(harness.storageWrites.length, 0);

  harness.getMessageListener()({ type: "toaster:show", startTime: 5000 });
  await flushPromises();
  const toaster = harness.elements.get("gravador-toaster");
  assert.ok(toaster.getBoundingClientRect().right <= harness.window.innerWidth);
});

test("an explicit show message wins over a late inactive state snapshot", async () => {
  const harness = createToasterContext(undefined, { deferState: true });
  harness.getMessageListener()({ type: "toaster:show", startTime: 5000 });
  await flushPromises();
  harness.respondState({ recording: false, isRecordingTab: false });

  assert.equal(harness.elements.get("gravador-toaster").style.display, "flex");
});

test("an explicit hide message wins over a late active state snapshot", async () => {
  const harness = createToasterContext(undefined, { deferState: true });
  harness.getMessageListener()({ type: "toaster:hide" });
  harness.respondState({ recording: true, isRecordingTab: true, startTime: 5000 });
  await flushPromises();

  assert.equal(harness.elements.get("gravador-toaster").style.display, "none");
});

test("hiding the toaster removes the saved coordinates from page-readable DOM", async () => {
  const harness = createToasterContext({ x: 0.75, y: 0.5 });
  harness.getMessageListener()({ type: "toaster:show", startTime: 5000 });
  await flushPromises();
  const toaster = harness.elements.get("gravador-toaster");
  assert.equal(toaster.style.left, "600px");

  harness.getMessageListener()({ type: "toaster:hide" });
  assert.equal(toaster.style.left, "0px");
  assert.equal(toaster.style.top, "0px");
});

test("restores the toaster from an active initial state snapshot", async () => {
  const harness = createToasterContext(undefined, {
    initialState: { recording: true, isRecordingTab: true, startTime: 5000 },
  });
  await flushPromises();

  const toaster = harness.elements.get("gravador-toaster");
  assert.equal(toaster.style.display, "flex");
  assert.equal(toaster.style.left, "400px");
});

test("untrusted page-generated pointer events cannot change or persist the position", async () => {
  const harness = createToasterContext();
  harness.getMessageListener()({ type: "toaster:show", startTime: 5000 });
  await flushPromises();
  const toaster = harness.elements.get("gravador-toaster");
  const handle = toaster.querySelector("#gravador-drag");
  handle.dispatch("pointerdown", {
    button: 0, clientX: 410, clientY: 25, isPrimary: true, isTrusted: false, pointerId: 4,
    preventDefault() {},
  });
  handle.dispatch("pointermove", {
    clientX: 510, clientY: 125, isTrusted: false, pointerId: 4, preventDefault() {},
  });
  handle.dispatch("pointerup", { isTrusted: false, pointerId: 4 });
  await flushPromises();

  assert.equal(toaster.style.left, "400px");
  assert.equal(harness.storageWrites.length, 0);
});

test("does not accept page-generated keyboard movement", async () => {
  const harness = createToasterContext();
  harness.getMessageListener()({ type: "toaster:show", startTime: 5000 });
  await flushPromises();
  const toaster = harness.elements.get("gravador-toaster");
  toaster.querySelector("#gravador-drag").dispatch("keydown", {
    key: "ArrowRight",
    isTrusted: false,
    preventDefault() {},
  });
  await flushPromises();

  assert.equal(toaster.style.left, "400px");
  assert.equal(harness.storageWrites.length, 0);
});

test("clears the drag gesture when pointer capture is lost", async () => {
  const harness = createToasterContext();
  harness.getMessageListener()({ type: "toaster:show", startTime: 5000 });
  await flushPromises();
  const toaster = harness.elements.get("gravador-toaster");
  const handle = toaster.querySelector("#gravador-drag");
  handle.dispatch("pointerdown", {
    button: 0, clientX: 410, clientY: 25, isPrimary: true, isTrusted: true, pointerId: 8,
    preventDefault() {},
  });
  handle.dispatch("lostpointercapture", { isTrusted: true, pointerId: 8 });
  handle.dispatch("pointermove", {
    clientX: 510, clientY: 125, isTrusted: true, pointerId: 8, preventDefault() {},
  });

  assert.equal(toaster.style.left, "400px");
  assert.equal(toaster.style.top, "16px");
});

test("removes resize handling when the extension context becomes invalid", async () => {
  const harness = createToasterContext();
  const resizeListener = harness.getWindowListener("resize");
  harness.invalidateRuntime();
  harness.elements.get("gravador-toaster").querySelector("#gravador-stop").dispatch("click", {
    isTrusted: true,
  });
  await flushPromises();

  assert.equal(typeof resizeListener, "function");
  assert.equal(harness.getWindowListener("resize"), undefined);
});
