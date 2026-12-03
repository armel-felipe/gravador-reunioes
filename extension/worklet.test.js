const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const test = require("node:test");

test("PCM worklet timestamps each emitted chunk on the shared AudioContext clock", () => {
  const messages = [];
  let Processor;
  class AudioWorkletProcessor {
    constructor() {
      this.port = { postMessage: (message) => messages.push(message) };
    }
  }
  const context = {
    AudioWorkletProcessor,
    Float32Array,
    Int16Array,
    Math,
    registerProcessor: (_name, processor) => { Processor = processor; },
    currentFrame: 0,
  };
  const source = fs.readFileSync(path.join(__dirname, "worklet.js"), "utf8");
  vm.runInNewContext(source, context);

  const node = new Processor({ processorOptions: { channel: "mic" } });
  for (let block = 0; block < 64; block += 1) {
    context.currentFrame = block * 128;
    node.process(
      [[new Float32Array(128).fill(0.25)]],
      [[new Float32Array(128)]],
    );
  }

  assert.equal(messages.length, 2);
  assert.deepEqual(
    messages.map(({ channel, start_frame, pcm }) => ({
      channel,
      start_frame,
      byte_length: pcm.byteLength,
    })),
    [
      { channel: "mic", start_frame: 0, byte_length: 8192 },
      { channel: "mic", start_frame: 4096, byte_length: 8192 },
    ],
  );
});

test("PCM worklet flushes a partial chunk and acknowledges after posting it", () => {
  const messages = [];
  let Processor;
  class AudioWorkletProcessor {
    constructor() {
      this.port = { postMessage: (message) => messages.push(message) };
    }
  }
  const context = {
    AudioWorkletProcessor,
    Float32Array,
    Int16Array,
    Math,
    registerProcessor: (_name, processor) => { Processor = processor; },
    currentFrame: 256,
  };
  const source = fs.readFileSync(path.join(__dirname, "worklet.js"), "utf8");
  vm.runInNewContext(source, context);

  const node = new Processor({ processorOptions: { channel: "mic" } });
  node.process(
    [[new Float32Array(128).fill(0.25)]],
    [[new Float32Array(128)]],
  );

  node.port.onmessage({ data: { type: "flush" } });

  assert.equal(messages.length, 2);
  assert.deepEqual(
    {
      type: messages[0].type,
      channel: messages[0].channel,
      start_frame: messages[0].start_frame,
      byte_length: messages[0].pcm.byteLength,
    },
    { type: "audio", channel: "mic", start_frame: 256, byte_length: 256 },
  );
  assert.equal(messages[1].type, "flushed");
});
