import json
import os
import wave
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
import pytest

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


def test_endpoint_rejeita_chunk_invalido_sem_abortar_sessao(monkeypatch):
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
    monkeypatch.setattr(main, "AUDIO_DIR", Path("."))
    websocket = FakeWebSocket()

    asyncio.run(main.ws_endpoint(websocket))

    assert store.finished
    assert [response["type"] for response in websocket.responses] == [
        "started", "error", "ended",
    ]
