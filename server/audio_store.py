"""Armazena chunks de áudio recebidos e gera o WAV mixado final."""
import json
import tempfile
import subprocess
import time
from pathlib import Path


class AudioStore:
    def __init__(
        self,
        base_dir: str,
        max_duration_seconds: int = 43200,
        future_tolerance_seconds: int = 5,
    ):
        # base_dir = 99_material (raiz do material); cada sessão cria
        # base_dir/<session_id>/audio/ com bruto/ e o wav mixado.
        if (
            not isinstance(max_duration_seconds, int)
            or isinstance(max_duration_seconds, bool)
            or max_duration_seconds <= 0
        ):
            raise ValueError("max_duration_seconds deve ser um inteiro positivo")
        if (
            not isinstance(future_tolerance_seconds, (int, float))
            or isinstance(future_tolerance_seconds, bool)
            or future_tolerance_seconds <= 0
        ):
            raise ValueError("future_tolerance_seconds deve ser positivo")
        self.base_dir = Path(base_dir)
        self.max_duration_seconds = max_duration_seconds
        self.future_tolerance_seconds = future_tolerance_seconds
        self.session_id = None
        self.sample_rate = 48000
        self._tab_path = None
        self._mic_path = None
        self._tab_fh = None
        self._mic_fh = None
        self._metadata_path = None
        self._chunks = {"tab": [], "mic": []}

    def start_session(self, session_id: str, nome: str, sample_rate: int = 48000):
        if self._tab_fh is not None:
            self._tab_fh.close()
        if self._mic_fh is not None:
            self._mic_fh.close()
        self.session_id = session_id
        self.sample_rate = int(sample_rate)
        self._max_frames = self.sample_rate * self.max_duration_seconds
        # Estrutura: 99_material/<session_id>/audio/bruto/ e <session_id>.wav
        self.bruto_dir = self.base_dir / session_id / "audio" / "bruto"
        self.bruto_dir.mkdir(parents=True, exist_ok=True)
        self._tab_path = self.bruto_dir / f"{session_id}_tab.pcm"
        self._mic_path = self.bruto_dir / f"{session_id}_mic.pcm"
        metadata_path = self.bruto_dir / f"{session_id}_metadata.json"
        self._metadata_path = metadata_path
        self._chunks = {"tab": [], "mic": []}
        metadata_path.write_text(
            json.dumps({"sample_rate": self.sample_rate, "encoding": "s16le"}, indent=2) + "\n",
            encoding="utf-8",
        )
        self._tab_fh = open(self._tab_path, "wb")
        self._mic_fh = open(self._mic_path, "wb")
        self._session_started_at = time.monotonic()

    def append(self, channel: str, chunk: bytes, start_frame: int = None):
        if channel == "tab":
            fh = self._tab_fh
        elif channel == "mic":
            fh = self._mic_fh
        else:
            raise ValueError(f"canal desconhecido: {channel!r}")
        if fh is None:
            # Chunk chegou depois do end/finish (áudio ainda em voo) — ignora.
            return
        if not isinstance(chunk, (bytes, bytearray, memoryview)) or len(chunk) % 2:
            raise ValueError("chunk PCM inválido: esperado PCM16 mono")
        if start_frame is not None and (
            not isinstance(start_frame, int) or isinstance(start_frame, bool) or start_frame < 0
        ):
            raise ValueError("start_frame deve ser um inteiro não negativo")
        chunks = self._chunks[channel]
        frames = len(chunk) // 2
        if start_frame is None:
            start_frame = chunks[-1]["start_frame"] + chunks[-1]["frames"] if chunks else 0
        expected_frame = chunks[-1]["start_frame"] + chunks[-1]["frames"] if chunks else None
        if expected_frame is not None and start_frame < expected_frame:
            raise ValueError(f"chunk fora de ordem ou sobreposto no canal {channel!r}")
        if start_frame + frames > self._max_frames:
            raise ValueError(
                f"chunk excede a duração máxima de {self.max_duration_seconds} segundos"
            )
        elapsed_seconds = time.monotonic() - self._session_started_at
        latest_allowed_frame = min(
            self._max_frames,
            int((elapsed_seconds + self.future_tolerance_seconds) * self.sample_rate),
        )
        if start_frame + frames > latest_allowed_frame:
            raise ValueError("timestamp do chunk está adiantado em relação à sessão")
        chunks.append({
            "start_frame": start_frame,
            "frames": frames,
            "byte_offset": fh.tell(),
        })
        fh.write(chunk)

    def finish(self) -> str:
        if self.session_id is None:
            # finish() já foi chamado (ou nunca houve sessão) — nada a fazer
            return ""
        if self._tab_fh is not None:
            self._tab_fh.close()
        if self._mic_fh is not None:
            self._mic_fh.close()
        self._tab_fh = None
        self._mic_fh = None
        wav_path = self.base_dir / self.session_id / "audio" / f"{self.session_id}.wav"
        starts = [
            chunks[0]["start_frame"]
            for chunks in self._chunks.values()
            if chunks
        ]
        ends = [
            chunks[-1]["start_frame"] + chunks[-1]["frames"]
            for chunks in self._chunks.values()
            if chunks
        ]
        if not starts or not ends:
            self.session_id = None
            return str(wav_path)
        origin_frame = min(starts)
        end_frame = max(ends)
        audio_dir = wav_path.parent
        audio_dir.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=".mix-aligned-", dir=audio_dir) as temporary:
            aligned_paths = {}
            for channel, raw_path in (("tab", self._tab_path), ("mic", self._mic_path)):
                aligned_path = Path(temporary) / f"{channel}.pcm"
                self._write_aligned_channel(
                    raw_path,
                    aligned_path,
                    self._chunks[channel],
                    origin_frame,
                    end_frame,
                )
                aligned_paths[channel] = aligned_path

            cmd = [
                "ffmpeg", "-y",
                "-f", "s16le", "-ar", str(self.sample_rate), "-ac", "1",
                "-i", str(aligned_paths["tab"]),
                "-f", "s16le", "-ar", str(self.sample_rate), "-ac", "1",
                "-i", str(aligned_paths["mic"]),
                "-filter_complex",
                "[0:a]volume=1.0[a0];[1:a]volume=1.0[a1];"
                "[a0][a1]amix=inputs=2:normalize=0,aresample=16000,"
                "pan=mono|c0=0.5*c0+0.5*c1",
                "-ar", "16000", "-ac", "1", "-c:a", "pcm_s16le",
                str(wav_path),
            ]
            r = subprocess.run(cmd, capture_output=True)
            if r.returncode != 0:
                raise RuntimeError(
                    f"ffmpeg falhou ao mixar {self.session_id}: {r.stderr.decode(errors='replace')}"
                )

        metadata = json.loads(self._metadata_path.read_text(encoding="utf-8"))
        metadata.update({
            "origin_frame": origin_frame,
            "channels": {
                channel: self._channel_metadata(chunks, origin_frame)
                for channel, chunks in self._chunks.items()
            },
        })
        self._metadata_path.write_text(
            json.dumps(metadata, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        self.session_id = None
        return str(wav_path)

    def _write_aligned_channel(self, raw_path, output_path, chunks, origin_frame, end_frame):
        cursor = origin_frame
        with Path(raw_path).open("rb") as raw, Path(output_path).open("wb") as output:
            for chunk in chunks:
                gap_frames = chunk["start_frame"] - cursor
                if gap_frames < 0:
                    raise RuntimeError("chunks de áudio fora de ordem")
                self._write_silence(output, gap_frames)
                raw.seek(chunk["byte_offset"])
                remaining = chunk["frames"] * 2
                while remaining:
                    block = raw.read(min(remaining, 1024 * 1024))
                    if not block:
                        raise RuntimeError("chunk PCM truncado antes de alinhar a mixagem")
                    output.write(block)
                    remaining -= len(block)
                cursor = chunk["start_frame"] + chunk["frames"]
            self._write_silence(output, end_frame - cursor)

    @staticmethod
    def _write_silence(file, frames):
        block = b"\x00" * 65536
        remaining = frames * 2
        while remaining:
            written = min(remaining, len(block))
            file.write(block[:written])
            remaining -= written

    @staticmethod
    def _channel_metadata(chunks, origin_frame):
        if not chunks:
            return {
                "start_frame": None,
                "end_frame": None,
                "offset_frames": None,
                "gaps": [],
            }
        gaps = []
        for previous, current in zip(chunks, chunks[1:]):
            previous_end = previous["start_frame"] + previous["frames"]
            if current["start_frame"] > previous_end:
                gaps.append({
                    "start_frame": previous_end,
                    "end_frame": current["start_frame"],
                })
        first_frame = chunks[0]["start_frame"]
        last = chunks[-1]
        return {
            "start_frame": first_frame,
            "end_frame": last["start_frame"] + last["frames"],
            "offset_frames": first_frame - origin_frame,
            "gaps": gaps,
        }
