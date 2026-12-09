import importlib.util
from pathlib import Path

import pytest


SCRIPT = Path(__file__).with_name("02_diarizar.py")


def carregar_modulo_diarizar():
    """Carrega o script sem importar torch ou pyannote."""
    spec = importlib.util.spec_from_file_location("diarizar_under_test", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class ResultadoCommunity:
    def __init__(self, tracks):
        self.speaker_diarization = self
        self._tracks = tracks

    def itertracks(self, yield_label=False):
        assert yield_label
        return iter(self._tracks)


class Turno:
    def __init__(self, start, end):
        self.start = start
        self.end = end


def test_normaliza_turnos_community1_para_formato_interno():
    diarizar = carregar_modulo_diarizar()
    resultado = ResultadoCommunity([
        (Turno(1.236, 2.784), "track_0", "SPEAKER_00"),
        (Turno(3.456, 4.001), "track_1", "SPEAKER_01"),
    ])

    assert diarizar.normalizar_diarizacao(resultado) == [
        {"start": 1.24, "end": 2.78, "speaker": "SPEAKER_00"},
        {"start": 3.46, "end": 4.0, "speaker": "SPEAKER_01"},
    ]


def test_normaliza_resultado_vazio_como_lista_vazia():
    diarizar = carregar_modulo_diarizar()

    assert diarizar.normalizar_diarizacao(ResultadoCommunity([])) == []


def test_rejeita_resultado_sem_diarizacao_ou_tracks_validos():
    diarizar = carregar_modulo_diarizar()

    with pytest.raises((TypeError, ValueError)):
        diarizar.normalizar_diarizacao(object())

    with pytest.raises((TypeError, ValueError)):
        diarizar.normalizar_diarizacao(ResultadoCommunity([(Turno(0, 1), "track", None)]))


def test_omite_limites_de_falantes_nulos_dos_kwargs():
    diarizar = carregar_modulo_diarizar()

    assert diarizar.preparar_kwargs_inferencia({
        "min_speakers": None,
        "max_speakers": None,
    }) == {}
