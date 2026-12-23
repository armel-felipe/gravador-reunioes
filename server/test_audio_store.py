import json
import os
import wave
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
import pytest
from starlette.websockets import WebSocketDisconnect

sys.path.insert(0, str(Path(__file__).parent.parent))

from server.audio_store import AudioStore


def _pcm_silence(duration: float = 0.25, sample_rate: int = 16000) -> bytes:
    """Gera silêncio em PCM16 little-endian mono (mesmo formato da extensão)."""
    return b"\x00\x00" * int(duration * sample_rate)


def test_start_append_finish_creates_mixed_wav():
    with tempfile.TemporaryDirectory() as tmp:
        store = AudioStore(base_dir=tmp)
        session_id = "2026_09_09_14_30_reuniao"
        store.start_session(session_id, "reuniao", sample_rate=16000)
        # 0.25s de silêncio em cada canal (PCM16 raw)
        chunk = _pcm_silence()
        store.append("tab", chunk)
        store.append("mic", chunk)
        wav_path = store.finish()
        assert wav_path.endswith(".wav")
        assert os.path.exists(wav_path)
        assert os.path.getsize(wav_path) > 100
        # Estrutura nova: tmp/<session_id>/audio/bruto/*.pcm e tmp/<session_id>/audio/<session_id>.wav
        assert os.path.exists(os.path.join(tmp, session_id, "audio", "bruto", f"{session_id}_tab.pcm"))
        assert os.path.exists(os.path.join(tmp, session_id, "audio", "bruto", f"{session_id}_mic.pcm"))
        # wav decodificável: pcm_s16le, 16000 Hz, mono
        probe = subprocess.run(
            ["ffprobe", "-v", "error", "-select_streams", "a:0",
             "-show_entries", "stream=codec_name,sample_rate,channels",
             "-of", "csv=p=0", wav_path],
            check=True, capture_output=True, text=True,
        )
        assert probe.stdout.strip() == "pcm_s16le,16000,1"


def test_append_canal_desconhecido_levanta_erro():
    with tempfile.TemporaryDirectory() as tmp:
        store = AudioStore(base_dir=tmp)
        store.start_session("2026_09_09_14_30_reuniao", "reuniao", sample_rate=16000)
        with pytest.raises(ValueError):
            store.append("outro", b"\x00\x00")
def test_start_session_persiste_taxa_pcm_e_codificacao():
    with tempfile.TemporaryDirectory() as tmp:
        store = AudioStore(base_dir=tmp)
        session_id = "2026_09_09_14_30_reuniao"
        store.start_session(session_id, "reuniao", sample_rate=44100)

        metadata_path = Path(tmp) / session_id / "audio" / "bruto" / f"{session_id}_metadata.json"
        assert json.loads(metadata_path.read_text(encoding="utf-8")) == {
            "sample_rate": 44100,
            "encoding": "s16le",
        }


def test_mixa_microfone_no_frame_de_inicio_em_vez_de_alinhar_no_zero():
    with tempfile.TemporaryDirectory() as tmp:
        store = AudioStore(base_dir=tmp)
        session_id = "2026_11_24_10_00_offset"
        store.start_session(session_id, "offset", sample_rate=16000)
        tab = np.full(16, 1000, dtype="<i2").tobytes()
        mic = np.full(10, 2000, dtype="<i2").tobytes()

        store.append("tab", tab, start_frame=100)
        store.append("mic", mic, start_frame=106)
        wav_path = store.finish()

        with wave.open(wav_path, "rb") as audio:
            assert audio.getnframes() == 16
            mixed = np.frombuffer(audio.readframes(16), dtype="<i2")

        assert np.all(np.abs(mixed[:6] - 500) <= 1)
        assert np.all(np.abs(mixed[6:] - 1500) <= 1)

        metadata_path = (
            Path(tmp) / session_id / "audio" / "bruto" / f"{session_id}_metadata.json"
        )
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        assert metadata["channels"]["tab"]["start_frame"] == 100
        assert metadata["channels"]["mic"]["start_frame"] == 106


def test_rejeita_frame_alem_da_duracao_maxima():
    with tempfile.TemporaryDirectory() as tmp:
        store = AudioStore(base_dir=tmp, max_duration_seconds=1)
        store.start_session("limite", "limite", sample_rate=10)

        with pytest.raises(ValueError, match="duração máxima"):
            store.append("tab", b"\x00\x00", start_frame=10)


def test_rejeita_timestamp_muito_a_frente_do_tempo_real_da_sessao():
    with tempfile.TemporaryDirectory() as tmp:
        store = AudioStore(base_dir=tmp, max_duration_seconds=43200)
        store.start_session("timestamp_futuro", "timestamp_futuro", sample_rate=10)

        with pytest.raises(ValueError, match="adiantado"):
            store.append("tab", b"\x00\x00", start_frame=10000)


def test_rejeita_chunk_sobreposto_sem_corromper_o_proximo():
    with tempfile.TemporaryDirectory() as tmp:
        store = AudioStore(base_dir=tmp, max_duration_seconds=1)
        store.start_session("sobreposto", "sobreposto", sample_rate=10)
        store.append("tab", b"\x01\x00" * 4, start_frame=2)

        with pytest.raises(ValueError, match="fora de ordem ou sobreposto"):
            store.append("tab", b"\x02\x00" * 4, start_frame=5)

        store.append("tab", b"\x03\x00" * 2, start_frame=6)


def test_endpoint_rejeita_chunk_invalido_sem_abortar_sessao(monkeypatch, tmp_path):
    import asyncio
    from server import main

    class FakeStore:
        def __init__(self, *_args, **_kwargs):
            self.finished = False

        def start_session(self, *_args):
            pass

        def append(self, *_args, **_kwargs):
            raise ValueError("chunk fora de ordem")

        def finish(self):
            self.finished = True
            return "audio.wav"

    class FakeWebSocket:
        headers = {"origin": "chrome-extension://test"}

        def __init__(self):
            self.messages = iter([
                {"type": "start", "nome": "teste", "sample_rate": 16000},
                {"type": "audio", "channel": "tab", "data": "AA==", "start_frame": 0},
                {"type": "end"},
            ])
            self.responses = []

        async def accept(self):
            pass

        async def receive_text(self):
            return json.dumps(next(self.messages))

        async def send_text(self, message):
            self.responses.append(json.loads(message))

        async def close(self, **_kwargs):
            pass

    store = FakeStore()
    monkeypatch.setattr(main, "AudioStore", lambda *_args, **_kwargs: store)
    (tmp_path / "config.yaml").write_text(
        'caminhos:\n  material_dir: "99_material"\n', encoding="utf-8"
    )
    monkeypatch.setattr(main, "ROOT", tmp_path)
    monkeypatch.setattr(main, "AUDIO_DIR", tmp_path / "99_material")
    websocket = FakeWebSocket()

    asyncio.run(main.ws_endpoint(websocket))

    assert store.finished
    assert [response["type"] for response in websocket.responses] == [
        "started", "error", "ended",
    ]


@pytest.mark.parametrize("end_kind", ["end", "disconnect"])
def test_endpoint_mantem_lock_de_evento_durante_captura(
    tmp_path, monkeypatch, end_kind
):
    import asyncio
    from datetime import datetime

    from scripts.processamento import JobAlreadyRunning, event_lock
    from scripts.event_deletion import delete_event_folder
    from server import main

    project_root = tmp_path / "project"
    material = project_root / "99_material"
    project_root.mkdir()
    (project_root / "config.yaml").write_text(
        "caminhos:\n  material_dir: 99_material\n", encoding="utf-8"
    )
    event = "2026_12_23_10_00_capture_lock"
    wav = material / event / "audio" / f"{event}.wav"
    wav.parent.mkdir(parents=True)
    wav.write_bytes(b"existing card audio")

    class FixedDatetime:
        @classmethod
        def now(cls):
            return datetime(2026, 12, 23, 10, 0)

    class FakeStore:
        def __init__(self, *_args, **_kwargs):
            self.marker = None
            self.finished = False

        def start_session(self, session_id, *_args):
            self.marker = material / session_id / "audio" / "bruto" / "capture.pcm"
            self.marker.parent.mkdir(parents=True, exist_ok=True)
            self.marker.write_bytes(b"recording")

        def finish(self):
            self.finished = True
            return str(wav)

    class FakeWebSocket:
        headers = {"origin": "chrome-extension://test"}

        def __init__(self):
            self.messages = iter([
                {"type": "start", "nome": "capture lock", "sample_rate": 16000},
                {"type": "end"},
            ])
            self.responses = []
            self.deletion_blocked = False

        async def accept(self):
            pass

        async def receive_text(self):
            message = next(self.messages)
            if message["type"] == "end":
                try:
                    delete_event_folder(project_root, event, "EXCLUIR")
                except JobAlreadyRunning:
                    self.deletion_blocked = True
                if end_kind == "disconnect":
                    raise WebSocketDisconnect()
            return json.dumps(message)

        async def send_text(self, message):
            self.responses.append(json.loads(message))

        async def close(self, **_kwargs):
            pass

    store = FakeStore()
    monkeypatch.setattr(main, "ROOT", project_root)
    monkeypatch.setattr(main, "AUDIO_DIR", material)
    monkeypatch.setattr(main, "datetime", FixedDatetime)
    monkeypatch.setattr(main, "AudioStore", lambda *_args, **_kwargs: store)
    websocket = FakeWebSocket()

    asyncio.run(main.ws_endpoint(websocket))

    assert websocket.deletion_blocked
    assert store.marker.is_file()
    assert wav.is_file()
    assert store.finished
    with event_lock(project_root, event):
        pass


def test_capture_validates_event_guard_before_appending_after_replacement(
    tmp_path, monkeypatch
):
    import asyncio
    from datetime import datetime

    from server import main

    project_root = tmp_path / "project"
    material = project_root / "99_material"
    project_root.mkdir()
    (project_root / "config.yaml").write_text(
        "caminhos:\n  material_dir: 99_material\n", encoding="utf-8"
    )
    session_id = "2026_12_23_10_00_capture_guard"
    lock_path = material / session_id / ".processamento" / "worker.lock"

    class FixedDatetime:
        @classmethod
        def now(cls):
            return datetime(2026, 12, 23, 10, 0)

    class FakeStore:
        def __init__(self, *_args, **_kwargs):
            self.started = False
            self.append_calls = 0
            self.finished = False

        def start_session(self, *_args):
            self.started = True

        def append(self, *_args, **_kwargs):
            self.append_calls += 1

        def finish(self):
            self.finished = True
            return "audio.wav"

    class FakeWebSocket:
        headers = {"origin": "chrome-extension://test"}

        def __init__(self):
            self.messages = iter([
                {"type": "start", "nome": "capture guard", "sample_rate": 16000},
                {"type": "audio", "channel": "tab", "data": "AA=="},
                {"type": "end"},
            ])
            self.held_lock = lock_path.with_name("worker.lock.held")

        async def accept(self):
            pass

        async def receive_text(self):
            message = next(self.messages)
            if message["type"] == "audio":
                lock_path.rename(self.held_lock)
                lock_path.write_text("replacement", encoding="utf-8")
            return json.dumps(message)

        async def send_text(self, _message):
            pass

        async def close(self, **_kwargs):
            pass

    store = FakeStore()
    websocket = FakeWebSocket()
    monkeypatch.setattr(main, "ROOT", project_root)
    monkeypatch.setattr(main, "AUDIO_DIR", material)
    monkeypatch.setattr(main, "datetime", FixedDatetime)
    monkeypatch.setattr(main, "AudioStore", lambda *_args, **_kwargs: store)
    try:
        with pytest.raises(ValueError, match="identidade do lock"):
            asyncio.run(main.ws_endpoint(websocket))
    finally:
        lock_path.unlink(missing_ok=True)
        if websocket.held_lock.exists():
            websocket.held_lock.rename(lock_path)

    assert store.started
    assert store.append_calls == 0
    assert not store.finished
