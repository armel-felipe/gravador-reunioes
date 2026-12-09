"""Testes da decisão de mapeamento do microfone (função pura) e da taxa do PCM."""
import json
import subprocess
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))

from mapear_microfone import decidir_mapeamento, taxa_do_pcm


def _v(angulo_graus):
    rad = np.deg2rad(angulo_graus)
    return np.array([np.cos(rad), np.sin(rad)])


def test_decidir_mapeamento_matched_com_evidencia_clara():
    resultado = decidir_mapeamento(
        embeddings_mix={"SPEAKER_00": _v(0), "SPEAKER_01": _v(90)},
        embeddings_mic={"SPEAKER_00": _v(3)},
        duracao_mic={"SPEAKER_00": 100.0},
        limiar=0.6,
        margem=0.1,
        dominancia_minima=0.7,
    )

    assert resultado["status"] == "matched"
    assert resultado["mix_speaker"] == "SPEAKER_00"
    assert resultado["mic_cluster"] == "SPEAKER_00"
    assert resultado["reason"] is None
    assert resultado["dominance"] == 1.0


def test_decidir_mapeamento_unknown_por_baixa_confianca():
    resultado = decidir_mapeamento(
        embeddings_mix={"SPEAKER_00": _v(80), "SPEAKER_01": _v(90)},
        embeddings_mic={"SPEAKER_00": _v(0)},
        duracao_mic={"SPEAKER_00": 100.0},
        limiar=0.6,
        margem=0.1,
        dominancia_minima=0.7,
    )

    assert resultado["status"] == "unknown"
    assert resultado["reason"] == "baixa_confianca"


def test_decidir_mapeamento_unknown_por_empate():
    resultado = decidir_mapeamento(
        embeddings_mix={"SPEAKER_00": _v(0), "SPEAKER_01": _v(4)},
        embeddings_mic={"SPEAKER_00": _v(2)},
        duracao_mic={"SPEAKER_00": 100.0},
        limiar=0.6,
        margem=0.05,
        dominancia_minima=0.7,
    )

    assert resultado["status"] == "unknown"
    assert resultado["reason"] == "empate"


def test_decidir_mapeamento_unknown_quando_mic_tem_varias_vozes():
    resultado = decidir_mapeamento(
        embeddings_mix={"SPEAKER_00": _v(0)},
        embeddings_mic={"SPEAKER_00": _v(0), "SPEAKER_01": _v(90)},
        duracao_mic={"SPEAKER_00": 40.0, "SPEAKER_01": 60.0},
        limiar=0.6,
        margem=0.1,
        dominancia_minima=0.7,
    )

    assert resultado["status"] == "unknown"
    assert resultado["reason"] == "vozes_multiplas_no_microfone"
    assert resultado["dominance"] == 0.6


def test_decidir_mapeamento_unknown_sem_fala_no_microfone():
    resultado = decidir_mapeamento({}, {}, {}, limiar=0.6, margem=0.1, dominancia_minima=0.7)

    assert resultado["status"] == "unknown"
    assert resultado["reason"] == "sem_fala_no_microfone"


def test_decidir_mapeamento_unknown_quando_speaker_dominante_do_mic_nao_tem_embedding():
    resultado = decidir_mapeamento(
        embeddings_mix={"SPEAKER_00": _v(0)},
        embeddings_mic={"SPEAKER_01": _v(0)},
        duracao_mic={"SPEAKER_00": 100.0},
        limiar=0.6,
        margem=0.1,
        dominancia_minima=0.7,
    )

    assert resultado["status"] == "unknown"
    assert resultado["reason"] == "speaker_sem_embedding"


def test_taxa_do_pcm_reconhece_taxas_comuns():
    duracao = 5288.948375
    assert taxa_do_pcm(int(duracao * 44100) * 2, duracao) == 44100
    assert taxa_do_pcm(int(duracao * 48000) * 2, duracao) == 48000
    assert taxa_do_pcm(12345, 0) is None
    assert taxa_do_pcm(int(duracao * 22050) * 2, duracao) is None


def test_ler_mapa_voz_aceita_somente_status_conhecido(tmp_path):
    from common import ler_mapa_voz

    valido = tmp_path / "mapa.json"
    valido.write_text('{"status": "matched"}', encoding="utf-8")
    invalido = tmp_path / "ruim.json"
    invalido.write_text('{"status": "talvez"}', encoding="utf-8")
    corrompido = tmp_path / "ruim.txt"
    corrompido.write_text("nao e json", encoding="utf-8")

    assert ler_mapa_voz(valido) == {"status": "matched"}
    assert ler_mapa_voz(invalido) is None
    assert ler_mapa_voz(corrompido) is None


def _cfg_mapeamento():
    return {
        "mapeamento_mic": {
            "limiar": 0.6,
            "margem": 0.1,
            "dominancia_minima": 0.7,
        }
    }


def _evento_falso(tmp_path, tamanho_pcm):
    """Cria caminhos mínimos de um evento, com PCM do tamanho pedido."""
    audio = tmp_path / "audio"
    bruto = audio / "bruto"
    bruto.mkdir(parents=True)
    mic = bruto / "evento_mic.pcm"
    mic.write_bytes(b"\x00" * tamanho_pcm)
    wav = audio / "evento.wav"
    wav.write_bytes(b"RIFF")
    diarizacao = tmp_path / "_tmp" / "evento_diarizacao_fundida.json"
    diarizacao.parent.mkdir(parents=True)
    diarizacao.write_text(
        json.dumps([{"start": 0.0, "end": 10.0, "speaker": "SPEAKER_00"}]),
        encoding="utf-8",
    )
    return {
        "evento": tmp_path,
        "wav": wav,
        "mic_pcm": mic,
        "diarizacao_fundida_json": diarizacao,
        "mapa_voz_json": tmp_path / "_tmp" / "evento_mapa_voz.json",
    }


def test_converter_pcm_interpreta_na_taxa_e_grava_16000(tmp_path, monkeypatch):
    from mapear_microfone import _converter_pcm

    chamadas = []

    def fake_run(command, **kwargs):
        chamadas.append(command)
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr("mapear_microfone.subprocess.run", fake_run)

    pcm = tmp_path / "mic.pcm"
    destino = tmp_path / "mic.wav"
    _converter_pcm(pcm, destino, 48000)

    command = chamadas[0]
    assert command[command.index("-i") + 1] == str(pcm)
    taxas_saida = [
        command[i + 1]
        for i, arg in enumerate(command)
        if arg == "-ar" and i > command.index("-i")
    ]
    assert taxas_saida == ["16000"]
    assert command[-1] == str(destino)


def test_mapear_evento_sem_pcm_devolve_sem_microfone(tmp_path, monkeypatch):
    from mapear_microfone import mapear_evento

    paths = _evento_falso(tmp_path, 0)
    paths["mic_pcm"] = tmp_path / "nao_existe.pcm"
    monkeypatch.setattr("mapear_microfone.audio_paths", lambda _: paths)

    resultado = mapear_evento("evento", _cfg_mapeamento())

    assert resultado["status"] == "unknown"
    assert resultado["reason"] == "sem_microfone"
    assert "created_at" not in resultado


def test_mapear_evento_com_pcm_vazio_devolve_sem_microfone(tmp_path, monkeypatch):
    from mapear_microfone import mapear_evento

    paths = _evento_falso(tmp_path, 0)
    monkeypatch.setattr("mapear_microfone.audio_paths", lambda _: paths)

    resultado = mapear_evento("evento", _cfg_mapeamento())

    assert resultado["status"] == "unknown"
    assert resultado["reason"] == "sem_microfone"


def test_mapear_evento_taxa_nao_suportada_devolve_taxa_indeterminada(tmp_path, monkeypatch):
    from mapear_microfone import mapear_evento

    paths = _evento_falso(tmp_path, int(22050 * 10) * 2)
    monkeypatch.setattr("mapear_microfone.audio_paths", lambda _: paths)
    monkeypatch.setattr("mapear_microfone._duracao_wav", lambda _: 10.0)

    resultado = mapear_evento("evento", _cfg_mapeamento())

    assert resultado["status"] == "unknown"
    assert resultado["reason"] == "taxa_indeterminada"


def test_mapear_evento_erro_do_ffprobe_degrada_sem_levantar(tmp_path, monkeypatch):
    from mapear_microfone import mapear_evento

    paths = _evento_falso(tmp_path, int(16000 * 10) * 2)
    monkeypatch.setattr("mapear_microfone.audio_paths", lambda _: paths)

    def fake_duracao(_):
        raise subprocess.CalledProcessError(1, ["ffprobe"])

    monkeypatch.setattr("mapear_microfone._duracao_wav", fake_duracao)

    resultado = mapear_evento("evento", _cfg_mapeamento())

    assert resultado["status"] == "unknown"
    assert resultado["reason"] == "erro:CalledProcessError"
    assert "created_at" not in resultado


def test_mapear_evento_erro_do_ffmpeg_degrada_sem_levantar(tmp_path, monkeypatch):
    from mapear_microfone import mapear_evento

    paths = _evento_falso(tmp_path, int(16000 * 10) * 2)
    monkeypatch.setattr("mapear_microfone.audio_paths", lambda _: paths)
    monkeypatch.setattr("mapear_microfone._duracao_wav", lambda _: 10.0)
    monkeypatch.setattr("mapear_microfone.carregar_token", lambda: "token")

    def fake_converter(*_):
        raise subprocess.CalledProcessError(1, ["ffmpeg"])

    monkeypatch.setattr("mapear_microfone._converter_pcm", fake_converter)

    resultado = mapear_evento("evento", _cfg_mapeamento())

    assert resultado["status"] == "unknown"
    assert resultado["reason"] == "erro:CalledProcessError"


def test_mapear_evento_feliz_usa_16k_e_devolve_matched(tmp_path, monkeypatch):
    from mapear_microfone import mapear_evento

    paths = _evento_falso(tmp_path, int(48000 * 10) * 2)
    monkeypatch.setattr("mapear_microfone.audio_paths", lambda _: paths)
    monkeypatch.setattr("mapear_microfone._duracao_wav", lambda _: 10.0)
    monkeypatch.setattr("mapear_microfone.carregar_token", lambda: "token")
    monkeypatch.setattr("mapear_microfone.carregar_modelo_embedding", lambda _: object())

    conversoes = []

    def fake_converter(pcm, destino, taxa):
        conversoes.append((Path(pcm), Path(destino), taxa))

    monkeypatch.setattr("mapear_microfone._converter_pcm", fake_converter)

    segmentos_mic = [{"start": 0.0, "end": 10.0, "speaker": "SPEAKER_00"}]
    monkeypatch.setattr("mapear_microfone._diarizar", lambda *_: segmentos_mic)

    cargas = []

    def fake_load(caminho):
        cargas.append(str(caminho))
        return object(), 16000

    monkeypatch.setattr("mapear_microfone.torchaudio.load", fake_load)

    chamadas_embeddings = []

    def fake_extrair(waveform, sample_rate, diarizacao, modelo):
        chamadas_embeddings.append((sample_rate, diarizacao))
        if len(chamadas_embeddings) == 1:
            return {"SPEAKER_00": _v(0)}
        return {"SPEAKER_00": _v(0), "SPEAKER_01": _v(90)}

    monkeypatch.setattr(
        "mapear_microfone.extrair_embeddings_por_speaker", fake_extrair
    )

    resultado = mapear_evento("evento", _cfg_mapeamento())

    assert resultado["status"] == "matched"
    assert resultado["mix_speaker"] == "SPEAKER_00"
    assert "created_at" not in resultado
    assert conversoes[0][2] == 48000
    assert conversoes[0][1].name == "mic.wav"
    assert [sr for sr, _ in chamadas_embeddings] == [16000, 16000]
    assert cargas[0].endswith("mic.wav")
    assert cargas[1] == str(paths["wav"])


def test_diarizar_usa_token_e_preserva_dispositivo_e_ajustes(monkeypatch, tmp_path):
    import pyannote.audio
    from mapear_microfone import _diarizar

    chamadas = []

    class PipelineFalso:
        def to(self, device):
            chamadas.append(("to", device))

        def __call__(self, caminho, **ajustes):
            chamadas.append(("call", caminho, ajustes))

            class Resultado:
                @staticmethod
                def itertracks(yield_label):
                    assert yield_label is True
                    return iter([])

            return Resultado()

    def from_pretrained(modelo, *, token):
        chamadas.append(("pretrained", modelo, token))
        return PipelineFalso()

    monkeypatch.setattr(pyannote.audio.Pipeline, "from_pretrained", from_pretrained)

    resultado = _diarizar(
        tmp_path / "mic.wav",
        {"diarizacao": {
            "model": "pyannote/test",
            "device": "cpu",
            "min_speakers": 1,
            "max_speakers": 2,
        }},
        "hf-token",
    )

    assert resultado == []
    assert chamadas[0] == ("pretrained", "pyannote/test", "hf-token")
    assert chamadas[1][0] == "to"
    assert str(chamadas[1][1]) == "cpu"
    assert chamadas[2] == (
        "call", str(tmp_path / "mic.wav"), {"min_speakers": 1, "max_speakers": 2}
    )


def test_diarizar_extrai_annotation_de_diarize_output(monkeypatch, tmp_path):
    import pyannote.audio
    from mapear_microfone import _diarizar

    class Annotation:
        @staticmethod
        def itertracks(yield_label):
            assert yield_label is True
            return iter([
                (type("Turno", (), {"start": 1.234, "end": 2.345})(), None, "SPEAKER_00"),
                (type("Turno", (), {"start": 3.456, "end": 4.567})(), None, "SPEAKER_01"),
            ])

    class DiarizeOutput:
        speaker_diarization = Annotation()

    class PipelineFalso:
        def to(self, _device):
            pass

        def __call__(self, _caminho, **_ajustes):
            return DiarizeOutput()

    monkeypatch.setattr(
        pyannote.audio.Pipeline,
        "from_pretrained",
        lambda *_args, **_kwargs: PipelineFalso(),
    )

    resultado = _diarizar(
        tmp_path / "mic.wav",
        {"diarizacao": {
            "model": "pyannote/test",
            "device": "cpu",
            "min_speakers": None,
            "max_speakers": None,
        }},
        "hf-token",
    )

    assert resultado == [
        {"start": 1.23, "end": 2.35, "speaker": "SPEAKER_00"},
        {"start": 3.46, "end": 4.57, "speaker": "SPEAKER_01"},
    ]
