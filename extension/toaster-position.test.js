const assert = require("node:assert/strict");
const test = require("node:test");
const {
  desnormalizarPosicao,
  limitarPosicao,
  normalizarPosicao,
  posicaoInicial,
} = require("./toaster-position.js");

test("starts centered at the top with a 16px safe margin", () => {
  assert.deepEqual(posicaoInicial(1000, 800, 200, 40), { left: 400, top: 16 });
});

test("clamps a dragged toaster to the viewport", () => {
  assert.deepEqual(limitarPosicao(990, 790, 1000, 800, 200, 40), {
    left: 792,
    top: 752,
  });
});

test("pins an oversized toaster to the top-left", () => {
  assert.deepEqual(limitarPosicao(40, 40, 100, 50, 200, 80), {
    left: 0,
    top: 0,
  });
});

test("normalizes and restores a position at the same viewport size", () => {
  const normalized = normalizarPosicao(400, 380, 1000, 800, 200, 40);
  assert.deepEqual(normalized, { x: 0.5, y: 0.5 });
  assert.deepEqual(
    desnormalizarPosicao(normalized.x, normalized.y, 1000, 800, 200, 40),
    { left: 400, top: 380 },
  );
});

test("clamps normalized coordinates when the viewport is smaller", () => {
  assert.deepEqual(desnormalizarPosicao(1, 1, 100, 50, 200, 80), {
    left: 0,
    top: 0,
  });
});

test("uses zero normalized coordinates when there is no travel distance", () => {
  assert.deepEqual(normalizarPosicao(20, 20, 200, 40, 200, 40), {
    x: 0,
    y: 0,
  });
});
