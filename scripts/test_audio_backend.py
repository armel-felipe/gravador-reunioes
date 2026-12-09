"""Regression tests for pyannote's TorchCodec-backed audio reader."""

import numpy as np
import soundfile as sf


def test_pyannote_audio_decodes_wav_through_torchcodec(tmp_path):
    from pyannote.audio import Audio

    wav = tmp_path / "tone.wav"
    sample_rate = 16_000
    samples = np.zeros(sample_rate, dtype=np.float32)
    sf.write(wav, samples, sample_rate, subtype="PCM_16")

    waveform, decoded_rate = Audio()(str(wav))

    assert decoded_rate == sample_rate
    assert waveform.shape == (1, sample_rate)
    assert np.isfinite(waveform.numpy()).all()
