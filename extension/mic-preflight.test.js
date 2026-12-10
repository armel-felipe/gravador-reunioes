const test = require("node:test");
const assert = require("node:assert/strict");
const { withMicPreflight } = require("./mic-preflight.js");

test("mantém o stream de permissão aberto até a captura real começar", async () => {
  let stopped = false;
  const stream = { getTracks: () => [{ stop: () => { stopped = true; } }] };
  const mediaDevices = { getUserMedia: async () => stream };

  const result = await withMicPreflight(mediaDevices, async () => {
    assert.equal(stopped, false);
    return { ok: true };
  });

  assert.deepEqual(result, { ok: true });
  assert.equal(stopped, true);
});

test("libera o stream de permissão mesmo se a inicialização falhar", async () => {
  let stopped = false;
  const stream = { getTracks: () => [{ stop: () => { stopped = true; } }] };
  const mediaDevices = { getUserMedia: async () => stream };

  await assert.rejects(
    withMicPreflight(mediaDevices, async () => {
      throw new Error("capture failed");
    }),
    /capture failed/,
  );

  assert.equal(stopped, true);
});
