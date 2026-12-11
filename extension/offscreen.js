// Offscreen document: única página da extensão com acesso a mediaDevices/AudioContext.
// A captura usa AudioWorkletNode (API moderna) — o processamento roda em thread própria.
let ws = null;
let tabStream = null;
let micStream = null;
let workletNodes = [];
let ctx = null;
let playbackCtx = null;
let stopPromise = null;
let sessionStarted = false;
let audioFailurePromise = null;

async function fecharContexto(contexto) {
  if (!contexto || contexto.state === "closed") return;
  try {
    await contexto.close();
  } catch (e) {
    // O contexto pode já ter sido fechado pelo renderer.
  }
}

function interromperPorFalhaAudio() {
  if (audioFailurePromise) return audioFailurePromise;

  audioFailurePromise = (async () => {
    const currentWs = ws;
    const currentCtx = ctx;
    const currentPlaybackCtx = playbackCtx;
    const error = "Falha no dispositivo ou no processamento de áudio. A gravação foi interrompida.";

    if (tabStream) tabStream.getTracks().forEach((track) => track.stop());
    if (micStream) micStream.getTracks().forEach((track) => track.stop());
    tabStream = null;
    micStream = null;
    workletNodes = [];
    ws = null;
    ctx = null;
    playbackCtx = null;

    if (currentWs && currentWs.readyState < WebSocket.CLOSING) {
      if (currentWs.readyState === WebSocket.OPEN && sessionStarted) {
        currentWs.send(JSON.stringify({ type: "end" }));
      }
      currentWs.close();
    }
    sessionStarted = false;

    await fecharContexto(currentCtx);
    await fecharContexto(currentPlaybackCtx);

    try {
      await chrome.runtime.sendMessage({ type: "capture:fatal-error", error });
    } catch (e) {
      // O servidor ainda pode ter salvo os frames recebidos antes da falha.
    }
  })();

  return audioFailurePromise;
}

function connectWs() {
  return new Promise((resolve, reject) => {
    const s = new WebSocket("ws://127.0.0.1:8765/ws");
    s.onopen = () => resolve(s);
    s.onerror = () => reject(new Error("ws error"));
    s.onclose = () => reject(new Error("ws closed"));
    ws = s;
  });
}

function sendPcmToServer(channel, pcmBuffer, startFrame) {
  if (!ws || ws.readyState !== WebSocket.OPEN) return;
  const bytes = new Uint8Array(pcmBuffer);
  let bin = "";
  for (let i = 0; i < bytes.length; i++) bin += String.fromCharCode(bytes[i]);
  ws.send(JSON.stringify({
    type: "audio",
    channel,
    start_frame: startFrame,
    data: btoa(bin),
  }));
}

async function iniciarReproducaoDaAba(stream) {
  let contexto;
  try {
    contexto = new AudioContext();
    playbackCtx = contexto;
    const source = contexto.createMediaStreamSource(stream);
    const gain = contexto.createGain();
    gain.gain.value = 1;
    source.connect(gain);
    gain.connect(contexto.destination);

    const registrarFalha = () => {
      if (playbackCtx !== contexto || contexto.state === "closed") return;
      globalThis.console?.warn("A reprodução da aba foi desativada; a gravação continua.");
      playbackCtx = null;
      void fecharContexto(contexto);
    };
    contexto.addEventListener("error", registrarFalha);
    contexto.addEventListener("statechange", () => {
      if (contexto.state !== "running" && contexto.state !== "closed") {
        registrarFalha();
      }
    });
    await contexto.resume();
  } catch (e) {
    if (playbackCtx === contexto) playbackCtx = null;
    await fecharContexto(contexto);
    globalThis.console?.warn("Não foi possível reproduzir a aba; a gravação continua.");
  }
}

async function sendAudio(channel, stream, volume) {
  const source = ctx.createMediaStreamSource(stream);
  const gain = ctx.createGain();
  // tab: volume 1.0 (usuário continua ouvindo a reunião — o tabCapture silencia a aba)
  // mic: volume 0 (evita feedback do microfone com os alto-falantes)
  gain.gain.value = volume;

  const node = new AudioWorkletNode(ctx, "pcm16-processor", {
    processorOptions: { channel }
  });
  node.port.onmessage = (e) => {
    if (e.data.type === "audio") {
      sendPcmToServer(e.data.channel, e.data.pcm, e.data.start_frame);
    }
  };

  source.connect(node);
  node.connect(gain);
  gain.connect(ctx.destination);
  workletNodes.push(node);
}

function flushWorkletNodes() {
  return Promise.all(workletNodes.map((node) => new Promise((resolve) => {
    let timeout;
    const onMessage = (event) => {
      if (!event.data || event.data.type !== "flushed") return;
      clearTimeout(timeout);
      node.port.removeEventListener("message", onMessage);
      resolve();
    };
    node.port.addEventListener("message", onMessage);
    node.port.start();
    timeout = setTimeout(() => {
      node.port.removeEventListener("message", onMessage);
      resolve();
    }, 2000);
    node.port.postMessage({ type: "flush" });
  })));
}

async function startRecording(nome, streamId, comMic) {
  sessionStarted = false;
  audioFailurePromise = null;
  try {
    // Adquire todos os canais pedidos antes de abrir a sessão no servidor.
    // Assim, uma falha de permissão no microfone não deixa uma gravação vazia
    // da aba parecendo ter sido iniciada.
    if (comMic) {
      try {
        micStream = await navigator.mediaDevices.getUserMedia({ audio: true });
      } catch (e) {
        if (e && e.name === "NotAllowedError") {
          throw new Error(
            "O Chrome não liberou o microfone para a extensão. Use “Permitir microfone” e tente gravar novamente."
          );
        }
        throw new Error(`Não foi possível iniciar o microfone: ${e}`);
      }
    }

    // Consome o streamId logo após obter o microfone; ele expira em ~5s.
    tabStream = await navigator.mediaDevices.getUserMedia({
      audio: { mandatory: { chromeMediaSource: "tab", chromeMediaSourceId: streamId } }
    });

    // Prepara e ativa o relógio de áudio antes de abrir uma sessão persistente.
    // Um AudioContext suspenso não chama o AudioWorklet e enviaria zero chunks.
    ctx = new AudioContext({ sinkId: { type: "none" } });
    const contextoAudio = ctx;
    const aoFalharAudio = () => {
      if (stopPromise) return;
      void interromperPorFalhaAudio();
    };
    contextoAudio.addEventListener("error", aoFalharAudio);
    contextoAudio.addEventListener("statechange", () => {
      if (ctx === contextoAudio && contextoAudio.state !== "running") {
        aoFalharAudio();
      }
    });
    await ctx.audioWorklet.addModule(chrome.runtime.getURL("worklet.js"));
    await ctx.resume();
    if (ctx.state !== "running") {
      throw new Error(`AudioContext não iniciou (estado: ${ctx.state}).`);
    }

    // 2. Só abre a sessão no servidor depois que os canais e o áudio estão prontos.
    ws = await connectWs();
    ws.send(JSON.stringify({ type: "start", nome, sample_rate: ctx.sampleRate }));

    // 3. Espera a confirmação do servidor antes de prosseguir.
    //    Se o servidor rejeitar (nome inválido, etc.), aborta com o erro.
    await new Promise((resolve, reject) => {
      const socket = ws;
      const timeout = setTimeout(() => reject(new Error("timeout aguardando servidor")), 5000);
      const limpar = () => {
        clearTimeout(timeout);
        socket.removeEventListener("close", aoFechar);
        socket.removeEventListener("error", aoErroWebSocket);
      };
      const aoFechar = () => {
        limpar();
        reject(new Error("conexão encerrada durante a inicialização do áudio"));
      };
      const aoErroWebSocket = () => {
        limpar();
        reject(new Error("falha na conexão com o servidor de gravação"));
      };
      socket.addEventListener("close", aoFechar, { once: true });
      socket.addEventListener("error", aoErroWebSocket, { once: true });
      socket.onmessage = (e) => {
        const msg = JSON.parse(e.data);
        if (msg.type === "started") {
          limpar();
          sessionStarted = true;
          resolve(msg);
        } else if (msg.type === "error") {
          limpar();
          reject(new Error(msg.message));
        }
      };
    });

    // 4. Inicia o monitoramento e a captura
    await sendAudio("tab", tabStream, 1.0);

    if (comMic) {
      await sendAudio("mic", micStream, 0);
    }
    await iniciarReproducaoDaAba(tabStream);
    return { ok: true };
  } catch (e) {
    if (ws && ws.readyState === WebSocket.OPEN) {
      if (tabStream) tabStream.getTracks().forEach((t) => t.stop());
      if (micStream) micStream.getTracks().forEach((t) => t.stop());
      if (workletNodes.length) await flushWorkletNodes();
      if (sessionStarted) ws.send(JSON.stringify({ type: "end" }));
      ws.close();
    }
    if (tabStream) tabStream.getTracks().forEach((t) => t.stop());
    if (micStream) micStream.getTracks().forEach((t) => t.stop());
    tabStream = null;
    micStream = null;
    ws = null;
    if (ctx) {
      const contextoParaFechar = ctx;
      ctx = null;
      await fecharContexto(contextoParaFechar);
    }
    const contextoDeReproducao = playbackCtx;
    playbackCtx = null;
    await fecharContexto(contextoDeReproducao);
    sessionStarted = false;
    throw e;
  }
}

function stopRecording() {
  // O toaster e o background podem disparar a parada quase simultaneamente.
  // Compartilhar a mesma Promise evita dois handshakes no mesmo WebSocket.
  if (stopPromise) return stopPromise;

  stopPromise = (async () => {
    const currentWs = ws;
    const currentPlaybackCtx = playbackCtx;
    if (tabStream) tabStream.getTracks().forEach((t) => t.stop());
    if (micStream) micStream.getTracks().forEach((t) => t.stop());
    if (currentWs && currentWs.readyState === WebSocket.OPEN) {
      try {
        await flushWorkletNodes();
        await aguardarEncerramento(currentWs);
      } catch (e) {
        // O servidor ainda salva o que recebeu quando a conexão cai.
      } finally {
        currentWs.close();
      }
    }
    if (tabStream) tabStream.getTracks().forEach((t) => t.stop());
    if (micStream) micStream.getTracks().forEach((t) => t.stop());
    tabStream = null;
    micStream = null;
    workletNodes = [];
    ws = null;
    sessionStarted = false;
    playbackCtx = null;
    if (ctx) {
      const contextoParaFechar = ctx;
      ctx = null;
      await fecharContexto(contextoParaFechar);
    }
    playbackCtx = null;
    await fecharContexto(currentPlaybackCtx);
    return { ok: true };
  })();

  stopPromise = stopPromise.finally(() => {
    stopPromise = null;
  });
  return stopPromise;
}

chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  if (msg.type === "start") {
    startRecording(msg.nome, msg.streamId, msg.comMic !== false).then(sendResponse).catch((e) => sendResponse({ ok: false, error: String(e) }));
    return true;
  }
  if (msg.type === MENSAGEM_PARAR_OFFSCREEN) {
    stopRecording().then(sendResponse).catch((e) => sendResponse({ ok: false, error: String(e) }));
    return true;
  }
});
