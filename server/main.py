"""Servidor local de captura — recebe áudio da extensão e salva em 99_material/audio."""
import base64
import json
import re
from contextlib import ExitStack
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

import uvicorn
import yaml
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.concurrency import run_in_threadpool

from scripts.processamento import (
    JobAlreadyRunning,
    LockIdentityChanged,
    _LockGuard,
    event_lock,
    submission_lock,
)
from server.audio_store import AudioStore
from server.dashboard import create_dashboard_router

ROOT = Path(__file__).resolve().parent.parent
# Nome digitado no popup: aceita letras, números, espaços, hífens, underscores e acentos.
# Apenas caracteres de controle e separadores de caminho são proibidos (segurança).
NOME_RE = re.compile(r"^[^/\\\x00-\x1f]{1,80}$")


def sanitizar_nome_arquivo(nome: str) -> str:
    """Converte o nome digitado em um sufixo seguro para nome de arquivo."""
    return re.sub(r"[^A-Za-z0-9_-]+", "_", nome).strip("_") or "reuniao"


def origin_permitida(origin: str) -> bool:
    if not origin:
        return False
    if origin.startswith("chrome-extension://"):
        return True
    host = urlsplit(origin).hostname
    return host in ("localhost", "127.0.0.1")


def load_config() -> dict:
    with open(ROOT / "config.yaml") as f:
        return yaml.safe_load(f)


app = FastAPI()
app.include_router(create_dashboard_router(ROOT))
# O AudioStore cria 99_material/<evento>/audio/ com bruto/ e o wav mixado.
CONFIG = load_config()
AUDIO_DIR = Path(CONFIG["caminhos"]["material_dir"])
MAX_RECORDING_DURATION_SECONDS = CONFIG["gravacao"]["max_duracao_segundos"]


def _start_capture_session(
    store: AudioStore, session_id: str, nome: str, sample_rate: int
) -> tuple[ExitStack, _LockGuard]:
    capture_lock = ExitStack()
    try:
        with submission_lock(ROOT) as submission_guard:
            submission_guard.assert_current()
            (AUDIO_DIR / session_id).mkdir(parents=True, exist_ok=True)
            event_guard = capture_lock.enter_context(event_lock(ROOT, session_id))
            event_guard.assert_current()
            store.start_session(session_id, nome, sample_rate)
    except Exception:
        capture_lock.close()
        raise
    return capture_lock, event_guard


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.websocket("/ws")
async def ws_endpoint(ws: WebSocket):
    origin = ws.headers.get("origin", "")
    if not origin_permitida(origin):
        await ws.close(code=1008)
        return
    await ws.accept()
    # Cada conexão tem seu próprio store — conexões simultâneas não interferem.
    store = AudioStore(
        AUDIO_DIR,
        max_duration_seconds=MAX_RECORDING_DURATION_SECONDS,
        future_tolerance_seconds=CONFIG["gravacao"]["tolerancia_frames_futuros_segundos"],
    )
    started = False
    capture_lock = None
    event_guard = None
    try:
        while True:
            msg = json.loads(await ws.receive_text())
            if msg.get("type") == "start":
                if started:
                    await ws.send_text(json.dumps({
                        "type": "error",
                        "message": "sessão já iniciada",
                    }))
                    continue
                nome = msg.get("nome", "reuniao")
                if not NOME_RE.match(nome):
                    await ws.send_text(json.dumps({"type": "error", "message": "nome inválido"}))
                    await ws.close(code=1008)
                    return
                sample_rate = msg.get("sample_rate", 48000)
                if not isinstance(sample_rate, int) or isinstance(sample_rate, bool) or sample_rate <= 0:
                    await ws.send_text(json.dumps({"type": "error", "message": "sample_rate inválido"}))
                    await ws.close(code=1008)
                    return
                now = datetime.now()
                session_id = now.strftime("%Y_%m_%d_%H_%M") + "_" + sanitizar_nome_arquivo(nome)
                try:
                    capture_lock, event_guard = await run_in_threadpool(
                        _start_capture_session,
                        store,
                        session_id,
                        nome,
                        sample_rate,
                    )
                except JobAlreadyRunning:
                    await ws.send_text(json.dumps({
                        "type": "error",
                        "message": "evento já está gravando ou sendo processado",
                    }))
                    continue
                started = True
                await ws.send_text(json.dumps({"type": "started", "session_id": session_id}))
            elif msg.get("type") == "audio":
                if not started:
                    await ws.send_text(json.dumps({"type": "error", "message": "sessão não iniciada"}))
                    continue
                channel = msg.get("channel", "tab")
                chunk = base64.b64decode(msg["data"])
                start_frame = msg.get("start_frame")
                if start_frame is not None and (
                    not isinstance(start_frame, int)
                    or isinstance(start_frame, bool)
                    or start_frame < 0
                ):
                    await ws.send_text(json.dumps({
                        "type": "error",
                        "message": "start_frame inválido",
                    }))
                    continue
                try:
                    event_guard.assert_current()
                    store.append(channel, chunk, start_frame=start_frame)
                except LockIdentityChanged:
                    raise
                except ValueError as erro:
                    await ws.send_text(json.dumps({
                        "type": "error",
                        "message": str(erro),
                    }))
            elif msg.get("type") == "end":
                if not started:
                    await ws.send_text(json.dumps({"type": "error", "message": "sessão não iniciada"}))
                    continue
                event_guard.assert_current()
                wav = await run_in_threadpool(store.finish)
                event_guard.assert_current()
                started = False
                if capture_lock is not None:
                    capture_lock.close()
                    capture_lock = None
                await ws.send_text(json.dumps({"type": "ended", "wav": wav}))
                break
    except WebSocketDisconnect:
        # Gravação interrompida: salva o que chegou (só se ainda não finalizou)
        if started:
            try:
                event_guard.assert_current()
                await run_in_threadpool(store.finish)
                event_guard.assert_current()
            except LockIdentityChanged:
                raise
            except Exception:
                pass
    finally:
        if capture_lock is not None:
            capture_lock.close()


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8765)
