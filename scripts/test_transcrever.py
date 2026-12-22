import wave

import numpy as np
import pytest
from faster_whisper.audio import decode_audio


def test_decode_audio_accepts_wav_with_installed_pyav(tmp_path):
    wav_path = tmp_path / "sample.wav"
    samples = np.array([0, 1000, -1000, 0], dtype=np.int16)

    with wave.open(str(wav_path), "wb") as wav_file:
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)
        wav_file.setframerate(16000)
        wav_file.writeframes(samples.tobytes())

    decoded = decode_audio(str(wav_path), sampling_rate=16000)

    assert decoded.shape == (len(samples),)
    assert np.max(np.abs(decoded)) > 0
