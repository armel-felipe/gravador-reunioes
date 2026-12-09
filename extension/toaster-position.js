function dimensaoValida(valor) {
  return Number.isFinite(valor) ? Math.max(0, valor) : 0;
}

function limitar(valor, minimo, maximo) {
  return Math.min(Math.max(valor, minimo), Math.max(minimo, maximo));
}

function limitarPosicao(
  left,
  top,
  viewportWidth,
  viewportHeight,
  toasterWidth,
  toasterHeight,
  margem = 8,
) {
  const largura = dimensaoValida(viewportWidth);
  const altura = dimensaoValida(viewportHeight);
  const larguraToaster = dimensaoValida(toasterWidth);
  const alturaToaster = dimensaoValida(toasterHeight);
  const safeMargin = dimensaoValida(margem);
  const maxLeft =
    larguraToaster > largura ? 0 : largura - larguraToaster - safeMargin;
  const maxTop =
    alturaToaster > altura ? 0 : altura - alturaToaster - safeMargin;

  return {
    left: limitar(dimensaoValida(left), 0, maxLeft),
    top: limitar(dimensaoValida(top), 0, maxTop),
  };
}

function posicaoInicial(viewportWidth, viewportHeight, toasterWidth, toasterHeight) {
  const largura = dimensaoValida(viewportWidth);
  const altura = dimensaoValida(viewportHeight);
  const larguraToaster = dimensaoValida(toasterWidth);
  const alturaToaster = dimensaoValida(toasterHeight);
  const left = Math.max(0, (largura - larguraToaster) / 2);
  const top = Math.min(16, Math.max(0, altura - alturaToaster));

  return limitarPosicao(
    left,
    top,
    largura,
    altura,
    larguraToaster,
    alturaToaster,
    0,
  );
}

function normalizarPosicao(
  left,
  top,
  viewportWidth,
  viewportHeight,
  toasterWidth,
  toasterHeight,
) {
  const clamped = limitarPosicao(
    left,
    top,
    viewportWidth,
    viewportHeight,
    toasterWidth,
    toasterHeight,
    0,
  );
  const travelX = Math.max(
    0,
    dimensaoValida(viewportWidth) - dimensaoValida(toasterWidth),
  );
  const travelY = Math.max(
    0,
    dimensaoValida(viewportHeight) - dimensaoValida(toasterHeight),
  );

  return {
    x: travelX === 0 ? 0 : clamped.left / travelX,
    y: travelY === 0 ? 0 : clamped.top / travelY,
  };
}

function desnormalizarPosicao(
  x,
  y,
  viewportWidth,
  viewportHeight,
  toasterWidth,
  toasterHeight,
) {
  const normalizedX = limitar(Number.isFinite(x) ? x : 0, 0, 1);
  const normalizedY = limitar(Number.isFinite(y) ? y : 0, 0, 1);
  const travelX = Math.max(
    0,
    dimensaoValida(viewportWidth) - dimensaoValida(toasterWidth),
  );
  const travelY = Math.max(
    0,
    dimensaoValida(viewportHeight) - dimensaoValida(toasterHeight),
  );

  return limitarPosicao(
    normalizedX * travelX,
    normalizedY * travelY,
    viewportWidth,
    viewportHeight,
    toasterWidth,
    toasterHeight,
    0,
  );
}

if (typeof module !== "undefined") {
  module.exports = {
    desnormalizarPosicao,
    limitarPosicao,
    normalizarPosicao,
    posicaoInicial,
  };
}
