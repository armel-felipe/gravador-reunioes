// toaster-content.js — injeta o controle flutuante de gravação dentro da página.
(() => {
  // Substitui um toaster órfão deixado por uma versão anterior da extensão.
  // Isso é necessário porque o contexto do content script antigo pode ter
  // sido invalidado após o reload da extensão.
  prepararToaster(document, window);

  const el = document.createElement("div");
  el.id = "gravador-toaster";
  el.style.cssText = `
    position: fixed; left: 0; top: 0; z-index: 2147483647;
    background: #1e1e1e; color: #fff; font-family: system-ui, sans-serif;
    padding: 8px 10px; border-radius: 10px; box-shadow: 0 4px 16px rgba(0,0,0,0.4);
    display: none; align-items: center; gap: 10px; font-size: 14px;
    user-select: none; touch-action: none;
  `;
  el.innerHTML = `
    <span style="width:10px;height:10px;border-radius:50%;background:#ff3b30;display:inline-block;animation:gravadorPulse 1.2s infinite;"></span>
    <span id="gravador-timer" style="font-weight:bold;font-variant-numeric:tabular-nums;">00:00</span>
    <button id="gravador-drag" type="button" tabindex="0" aria-label="Mover painel de gravação" title="Arraste para mover. Use as setas; Shift+setas ajusta com passos menores." style="background:transparent;color:#bbb;border:0;padding:3px 5px;cursor:move;font-size:16px;line-height:1;">⠿</button>
    <button id="gravador-stop" style="background:#ff3b30;color:#fff;border:none;padding:5px 12px;border-radius:6px;cursor:pointer;font-size:13px;">Parar</button>
    <style>@keyframes gravadorPulse{0%,100%{opacity:1}50%{opacity:.3}}</style>
  `;
  document.documentElement.appendChild(el);

  const timerEl = el.querySelector("#gravador-timer");
  const stopBtn = el.querySelector("#gravador-stop");
  const dragHandle = el.querySelector("#gravador-drag");

  let startTime = null;
  let deveMostrar = false;
  let recebeuMensagemExplicita = false;
  let posicaoCarregada = false;
  let posicaoNaoSalva = false;
  let cicloPosicao = 0;
  let posicaoAtual = { left: 0, top: 0 };
  let arraste = null;

  function dimensoesToaster() {
    const rect = el.getBoundingClientRect();
    return { width: rect.width, height: rect.height };
  }

  function aplicarPosicao(left, top) {
    const { width, height } = dimensoesToaster();
    posicaoAtual = limitarPosicao(
      left,
      top,
      window.innerWidth,
      window.innerHeight,
      width,
      height,
    );
    el.style.left = `${posicaoAtual.left}px`;
    el.style.top = `${posicaoAtual.top}px`;
    el.style.right = "auto";
    el.style.bottom = "auto";
  }

  async function salvarPosicao() {
    if (!deveMostrar) return;
    const { width, height } = dimensoesToaster();
    const normalized = normalizarPosicao(
      posicaoAtual.left,
      posicaoAtual.top,
      window.innerWidth,
      window.innerHeight,
      width,
      height,
    );
    try {
      await chrome.storage.local.set({ gravadorToasterPosition: normalized });
      posicaoNaoSalva = false;
    } catch (e) {
      // Falha de persistência não deve bloquear a interação nem a gravação.
      posicaoNaoSalva = true;
    }
  }

  async function prepararPosicaoParaMostrar(cicloAtual) {
    const displayAnterior = el.style.display;
    el.style.display = "flex";
    el.style.visibility = "hidden";
    let saved = null;
    if (!posicaoNaoSalva) {
      try {
        const values = await chrome.storage.local.get("gravadorToasterPosition");
        saved = values && values.gravadorToasterPosition;
      } catch (e) {
        // A preferência é opcional; usa a posição inicial se o storage falhar.
      }
    }

    if (cicloAtual !== cicloPosicao || !deveMostrar) return;
    const { width, height } = dimensoesToaster();
    if (saved && Number.isFinite(saved.x) && Number.isFinite(saved.y)) {
      const restored = desnormalizarPosicao(
        saved.x,
        saved.y,
        window.innerWidth,
        window.innerHeight,
        width,
        height,
      );
      aplicarPosicao(restored.left, restored.top);
    } else if (!posicaoCarregada) {
      const initial = posicaoInicial(
        window.innerWidth,
        window.innerHeight,
        width,
        height,
      );
      aplicarPosicao(initial.left, initial.top);
    } else {
      aplicarPosicao(posicaoAtual.left, posicaoAtual.top);
    }
    posicaoCarregada = true;
    el.style.visibility = "";
    el.style.display = "flex";
  }

  // Se a extensão for recarregada/atualizada, o contexto é invalidado e o
  // content script antigo fica órfão na página. Detecta e se auto-destrói.
  function contextoInvalido(e) {
    return e && e.message && e.message.includes("Extension context invalidated");
  }

  function limparOrfao() {
    clearInterval(timerInterval);
    window.removeEventListener("resize", aoRedimensionar);
    arraste = null;
    if (el && el.parentNode) el.parentNode.removeChild(el);
    window.__gravadorToaster = false;
  }

  let parando = false;
  stopBtn.addEventListener("click", async (event) => {
    if (!event.isTrusted) return;
    if (parando) return;
    parando = true;
    stopBtn.disabled = true;
    stopBtn.textContent = "Parando…";
    try {
      const resposta = await chrome.runtime.sendMessage({ type: "stop" });
      if (resposta && resposta.ok === false) {
        throw new Error(resposta.error || "não foi possível parar a gravação");
      }
      return;
    } catch (e) {
      if (contextoInvalido(e)) limparOrfao();
      else {
        parando = false;
        stopBtn.disabled = false;
        stopBtn.textContent = "Parar";
      }
    }
  });

  function updateTimer() {
    if (!startTime) return;
    const elapsed = Math.floor((Date.now() - startTime) / 1000);
    const m = String(Math.floor(elapsed / 60)).padStart(2, "0");
    const s = String(elapsed % 60).padStart(2, "0");
    timerEl.textContent = `${m}:${s}`;
  }

  function mostrarToaster(novoStartTime) {
    startTime = novoStartTime || Date.now();
    deveMostrar = true;
    el.style.background = "#1e1e1e";
    stopBtn.disabled = false;
    stopBtn.textContent = "Parar";
    const cicloAtual = ++cicloPosicao;
    prepararPosicaoParaMostrar(cicloAtual).then(() => {
      if (cicloAtual !== cicloPosicao || !deveMostrar) return;
      updateTimer();
    });
  }

  function mostrarFalhaToaster(error) {
    startTime = null;
    deveMostrar = true;
    stopBtn.disabled = true;
    stopBtn.textContent = "Interrompida";
    timerEl.textContent = error || "Erro no áudio. A gravação foi interrompida.";
    el.style.background = "#7f1d1d";
    const cicloAtual = ++cicloPosicao;
    prepararPosicaoParaMostrar(cicloAtual);
  }

  function ocultarToaster() {
    deveMostrar = false;
    cicloPosicao += 1;
    arraste = null;
    el.style.display = "none";
    el.style.left = "0px";
    el.style.top = "0px";
    startTime = null;
  }

  dragHandle.addEventListener("pointerdown", (event) => {
    if (
      !deveMostrar ||
      !event.isTrusted ||
      event.isPrimary === false ||
      (event.button !== undefined && event.button !== 0)
    ) {
      return;
    }
    event.preventDefault();
    const rect = el.getBoundingClientRect();
    arraste = {
      pointerId: event.pointerId,
      offsetX: event.clientX - rect.left,
      offsetY: event.clientY - rect.top,
    };
    dragHandle.setPointerCapture(event.pointerId);
  });

  dragHandle.addEventListener("pointermove", (event) => {
    if (!event.isTrusted || !arraste || event.pointerId !== arraste.pointerId) return;
    event.preventDefault();
    aplicarPosicao(event.clientX - arraste.offsetX, event.clientY - arraste.offsetY);
  });

  function finalizarArraste(event) {
    if (!arraste || event.pointerId !== arraste.pointerId) return;
    arraste = null;
    if (event.isTrusted && deveMostrar) {
      posicaoNaoSalva = true;
      void salvarPosicao();
    }
  }

  dragHandle.addEventListener("pointerup", finalizarArraste);
  dragHandle.addEventListener("pointercancel", finalizarArraste);
  dragHandle.addEventListener("lostpointercapture", (event) => {
    if (arraste && event.pointerId === arraste.pointerId) arraste = null;
  });

  dragHandle.addEventListener("keydown", (event) => {
    if (!deveMostrar || !event.isTrusted) return;
    const passo = event.shiftKey ? 1 : 10;
    const deslocamentos = {
      ArrowDown: [0, passo],
      ArrowLeft: [-passo, 0],
      ArrowRight: [passo, 0],
      ArrowUp: [0, -passo],
    };
    const deslocamento = deslocamentos[event.key];
    if (!deslocamento) return;
    event.preventDefault();
    aplicarPosicao(
      posicaoAtual.left + deslocamento[0],
      posicaoAtual.top + deslocamento[1],
    );
    posicaoNaoSalva = true;
    void salvarPosicao();
  });

  function aoRedimensionar() {
    if (!deveMostrar) return;
    aplicarPosicao(posicaoAtual.left, posicaoAtual.top);
    posicaoNaoSalva = true;
    void salvarPosicao();
  }

  window.addEventListener("resize", aoRedimensionar);

  try {
    chrome.runtime.onMessage.addListener((msg) => {
      if (msg.type === "toaster:show") {
        recebeuMensagemExplicita = true;
        mostrarToaster(msg.startTime);
      } else if (msg.type === "toaster:error") {
        recebeuMensagemExplicita = true;
        mostrarFalhaToaster(msg.error);
      } else if (msg.type === "toaster:hide") {
        recebeuMensagemExplicita = true;
        ocultarToaster();
      }
    });
  } catch (e) {
    if (contextoInvalido(e)) limparOrfao();
  }

  // Estado inicial (ex.: página recarregou durante a gravação)
  try {
    chrome.runtime.sendMessage({ type: "getState" }, (resp) => {
      if (recebeuMensagemExplicita) return;
      if (resp && resp.recording && resp.isRecordingTab) {
        mostrarToaster(resp.startTime);
      } else {
        ocultarToaster();
      }
    });
  } catch (e) {
    if (contextoInvalido(e)) limparOrfao();
  }

  const timerInterval = setInterval(updateTimer, 1000);
})();
