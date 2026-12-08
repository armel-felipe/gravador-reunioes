import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from alinhar import alinhar_falas


def test_alinhar_falas_basico():
    transcricao = [
        {"start": 0.0, "end": 2.0, "text": "Bom dia"},
        {"start": 2.5, "end": 4.0, "text": "Vamos começar"},
    ]
    diarizacao = [
        {"start": 0.0, "end": 3.0, "speaker": "Falante 1"},
        {"start": 3.0, "end": 5.0, "speaker": "Falante 2"},
    ]
    falas = alinhar_falas(transcricao, diarizacao)
    assert falas[0]["speaker"] == "Falante 1"
    assert falas[1]["speaker"] == "Falante 2"


def test_alinhar_falas_sem_sobreposicao():
    transcricao = [{"start": 10.0, "end": 11.0, "text": "oi"}]
    diarizacao = [{"start": 0.0, "end": 5.0, "speaker": "Falante 1"}]
    falas = alinhar_falas(transcricao, diarizacao)
    assert falas[0]["speaker"] == "Desconhecido"


def test_rotulo_exibicao_usa_nome_apenas_quando_mapa_confirma():
    from alinhar import rotulo_exibicao

    mapa = {"status": "matched", "mix_speaker": "SPEAKER_00"}

    assert rotulo_exibicao("SPEAKER_00", mapa) == "Felipe Armel (SPEAKER_00)"
    assert rotulo_exibicao("SPEAKER_01", mapa) == "SPEAKER_01"
    assert rotulo_exibicao("SPEAKER_00", {"status": "unknown"}) == "SPEAKER_00"
    assert rotulo_exibicao("SPEAKER_00", None) == "SPEAKER_00"


def test_rotulo_exibicao_aplica_somente_mapa_confirmado():
    from alinhar import rotulo_exibicao

    confirmed = {
        "SPEAKER_00": {"kind": "participant", "name": "Ana"},
        "SPEAKER_01": {"kind": "participant", "name": "Ana"},
        "SPEAKER_02": {"kind": "incidental", "name": None},
        "SPEAKER_03": {"kind": "unknown", "name": None},
    }
    mic_match = {"status": "matched", "mix_speaker": "SPEAKER_04"}

    assert rotulo_exibicao("SPEAKER_00", mic_match, confirmed) == "Ana (SPEAKER_00)"
    assert rotulo_exibicao("SPEAKER_01", mic_match, confirmed) == "Ana (SPEAKER_01)"
    assert rotulo_exibicao("SPEAKER_02", mic_match, confirmed) == "Voz incidental (SPEAKER_02)"
    assert rotulo_exibicao("SPEAKER_03", mic_match, confirmed) == "SPEAKER_03"
    assert rotulo_exibicao("SPEAKER_04", mic_match, {}) == "SPEAKER_04"


def test_alinhar_entrypoint_recusa_execucao_sem_revisao_confirmada(tmp_path, monkeypatch):
    import importlib.util
    import json
    import pytest

    script_path = Path(__file__).parent / "03_alinhar.py"
    spec = importlib.util.spec_from_file_location("stage_alinhar", script_path)
    stage = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(stage)
    transcription = tmp_path / "transcricao.json"
    transcription.write_text(json.dumps([{"start": 0, "end": 1, "text": "oi"}]))
    diarization = tmp_path / "diarizacao.json"
    diarization.write_text(json.dumps([{
        "start": 0, "end": 1, "speaker": "SPEAKER_00",
    }]))
    paths = {
        "transcricao_json": transcription,
        "diarizacao_fundida_json": tmp_path / "missing-fused.json",
        "diarizacao_json": diarization,
        "mapa_voz_json": tmp_path / "mapa.json",
        "speaker_review_json": tmp_path / "missing-review.json",
        "transcricao_md": tmp_path / "transcricao.md",
    }
    monkeypatch.setattr(stage, "audio_paths", lambda _: paths)
    monkeypatch.setattr(stage, "ler_mapa_voz", lambda _: {
        "status": "matched", "mix_speaker": "SPEAKER_00",
    })

    with pytest.raises(RuntimeError, match="revisão confirmada"):
        stage.main("evento")
