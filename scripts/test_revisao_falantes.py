import sys
from pathlib import Path

import numpy as np
import pytest
import torch
import torchaudio

sys.path.insert(0, str(Path(__file__).parent))

from revisao_falantes import (
    aplicar_sugestao_microfone,
    montar_revisao_falantes,
    validar_mapa_confirmado,
)


def test_monta_manifesto_com_trechos_locais_e_candidatos_ordenados(tmp_path):
    wav_path = tmp_path / "evento.wav"
    waveform = torch.zeros((1, 16000 * 4))
    waveform[0, 8000:24000] = 0.5
    torchaudio.save(str(wav_path), waveform, 16000)
    diarizacao = [
        {"start": 0.5, "end": 1.5, "speaker": "SPEAKER_00"},
        {"start": 2.0, "end": 3.0, "speaker": "SPEAKER_01"},
        {"start": 3.1, "end": 3.8, "speaker": "SPEAKER_02"},
    ]
    fusao = {
        "candidatos": [
            {"speakers": ["SPEAKER_00", "SPEAKER_01"], "similaridade": 0.77, "evidencias": 8},
            {"speakers": ["SPEAKER_01", "SPEAKER_02"], "similaridade": 0.91, "evidencias": 3},
        ]
    }

    manifest = montar_revisao_falantes(
        "evento",
        ["Ana", "Bruno"],
        diarizacao,
        fusao,
        wav_path,
        tmp_path / "_tmp",
    )

    assert manifest["status"] == "awaiting_confirmation"
    assert manifest["participants"] == ["Ana", "Bruno"]
    assert {speaker["speaker"] for speaker in manifest["speakers"]} == {
        "SPEAKER_00",
        "SPEAKER_01",
        "SPEAKER_02",
    }
    assert manifest["candidatos"][0]["similaridade"] == 0.91
    assert manifest["candidatos"][0]["evidencias"] == 3
    for speaker in manifest["speakers"]:
        clip = Path(speaker["clip"])
        assert clip.is_file()
        assert clip.stat().st_size > 0
        assert clip.parent == tmp_path / "_tmp" / "revisao_falantes"


def test_monta_revisao_rejeita_diretorio_de_clipes_apontando_para_fora(tmp_path):
    wav_path = tmp_path / "evento.wav"
    torchaudio.save(str(wav_path), torch.ones((1, 16000)), 16000)
    temporary = tmp_path / "_tmp"
    temporary.mkdir()
    external = tmp_path / "external"
    external.mkdir()
    (temporary / "revisao_falantes").symlink_to(external, target_is_directory=True)

    with pytest.raises(ValueError, match="fora do diretório temporário"):
        montar_revisao_falantes(
            "evento",
            ["Ana"],
            [{"start": 0.0, "end": 0.5, "speaker": "SPEAKER_00"}],
            {},
            wav_path,
            temporary,
        )

    assert list(external.iterdir()) == []


def test_cli_de_revisao_rejeita_nome_de_evento_com_caminho(monkeypatch):
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "stage_revisar", Path(__file__).with_name("05_revisar_falantes.py")
    )
    stage = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(stage)
    monkeypatch.setattr(
        stage, "audio_paths",
        lambda _: pytest.fail("não deve resolver caminhos para evento inválido"),
    )

    with pytest.raises(ValueError, match="nome de evento"):
        stage.main("../outside", ["Ana"])


def test_mapa_confirmado_exige_classificacao_valida_e_nome_do_roster():
    with pytest.raises(ValueError, match="participantes"):
        validar_mapa_confirmado(
            {"SPEAKER_00": {"kind": "participant", "name": "Carla"}},
            {"SPEAKER_00"},
            ["Ana"],
        )


def test_mapa_confirmado_exige_todos_os_rotulos():
    with pytest.raises(ValueError, match="todos"):
        validar_mapa_confirmado(
            {"SPEAKER_00": {"kind": "unknown", "name": None}},
            {"SPEAKER_00", "SPEAKER_01"},
            ["Ana"],
        )


@pytest.mark.parametrize(
    "entry",
    [
        {"kind": "unknown"},
        {"kind": "unknown", "name": None, "extra": "ignored"},
        {"kind": ["unknown"], "name": None},
    ],
)
def test_mapa_confirmado_rejeita_esquema_de_classificacao_invalido(entry):
    with pytest.raises(ValueError):
        validar_mapa_confirmado(
            {"SPEAKER_00": entry},
            {"SPEAKER_00"},
            ["Ana"],
        )


def test_match_do_microfone_e_apenas_sugestao_nao_confirmada():
    manifest = {
        "participants": ["Felipe Armel"],
        "speakers": [{"speaker": "SPEAKER_00", "suggested_name": None}],
    }

    result = aplicar_sugestao_microfone(
        manifest,
        {"status": "matched", "mix_speaker": "SPEAKER_00"},
    )

    assert result["speakers"][0]["suggested_name"] == "Felipe Armel"
    assert result["speakers"][0]["suggestion_reason"] == "mapa_microfone"
    assert "confirmed_map" not in result
