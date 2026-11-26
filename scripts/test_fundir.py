"""Testes da fusão de speakers (fundir.py)."""
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).parent))

from fundir import fundir_por_similaridade, re_rotular


def _vetor(orientacao: str) -> np.ndarray:
    v = {"x": [1.0, 0.0], "y": [0.0, 1.0]}[orientacao]
    v = np.array(v)
    return v / np.linalg.norm(v)


def test_fusao_basica_mantem_speakers_distintos():
    diarizacao = [
        {"start": 0.0, "end": 2.0, "speaker": "SPEAKER_00"},
        {"start": 3.0, "end": 5.0, "speaker": "SPEAKER_01"},
    ]
    embeddings = {"SPEAKER_00": _vetor("x"), "SPEAKER_01": _vetor("y")}
    por_speaker = {sp: [s for s in diarizacao if s["speaker"] == sp] for sp in embeddings}
    fundidos = fundir_por_similaridade(embeddings, por_speaker, limiar=0.85)
    resultado = re_rotular(diarizacao, fundidos)
    assert {s["speaker"] for s in resultado} == {"SPEAKER_00", "SPEAKER_01"}


def test_speaker_sem_embedding_nao_quebra_re_rotular():
    """Speaker com só segmentos curtos (<0.5s) não ganha embedding, mas existe
    na diarização — re_rotular não pode dar KeyError (bug real do evento
    2026_09_26_10_03_hub_imersivo_skills, SPEAKER_04 com 2 falas de 0.4s)."""
    diarizacao = [
        {"start": 0.0, "end": 2.0, "speaker": "SPEAKER_00"},
        {"start": 3.0, "end": 5.0, "speaker": "SPEAKER_01"},
        {"start": 6.0, "end": 6.3, "speaker": "SPEAKER_04"},  # sem embedding
    ]
    embeddings = {"SPEAKER_00": _vetor("x"), "SPEAKER_01": _vetor("y")}
    por_speaker = {sp: [s for s in diarizacao if s["speaker"] == sp] for sp in {s["speaker"] for s in diarizacao}}
    fundidos = fundir_por_similaridade(embeddings, por_speaker, limiar=0.85)
    resultado = re_rotular(diarizacao, fundidos)
    assert len(resultado) == 3
    assert resultado[2]["speaker"] in {"SPEAKER_00", "SPEAKER_01", "SPEAKER_02"}


def test_extrair_embeddings_por_speaker_normaliza_e_ignora_segmentos_curtos():
    import torch

    from fundir import extrair_embeddings_por_speaker

    diarizacao = [
        {"start": 0.0, "end": 1.0, "speaker": "SPEAKER_00"},
        {"start": 2.0, "end": 3.0, "speaker": "SPEAKER_00"},
        {"start": 4.0, "end": 4.2, "speaker": "SPEAKER_01"},
        {"start": 5.0, "end": 6.5, "speaker": "SPEAKER_02"},
    ]

    class ModeloFalso:
        def __call__(self, trecho):
            return torch.tensor([[1.0, float(trecho.shape[-1])]])

    waveform = torch.zeros(1, 16000 * 8)
    embeddings = extrair_embeddings_por_speaker(waveform, 16000, diarizacao, ModeloFalso())

    assert set(embeddings) == {"SPEAKER_00", "SPEAKER_02"}
    for vetor in embeddings.values():
        assert abs(float(np.linalg.norm(vetor)) - 1.0) < 1e-6


def test_absorver_fragmentos_junta_no_speaker_mais_similar():
    from fundir import absorver_fragmentos

    diarizacao = [
        {"start": 0.0, "end": 120.0, "speaker": "SPEAKER_00"},
        {"start": 120.0, "end": 400.0, "speaker": "SPEAKER_01"},
        {"start": 400.0, "end": 405.0, "speaker": "SPEAKER_02"},
    ]
    embeddings = {
        "SPEAKER_00": _vetor("x"),
        "SPEAKER_01": _vetor("y"),
        "SPEAKER_02": np.array([0.9, 0.4358898943540674]) / np.linalg.norm([0.9, 0.4358898943540674]),
    }
    por_speaker = {sp: [s for s in diarizacao if s["speaker"] == sp] for sp in embeddings}

    fundidos, decisoes = absorver_fragmentos(embeddings, por_speaker, limite_segundos=60.0)

    assert fundidos["SPEAKER_02"] == "SPEAKER_00"
    assert decisoes == [
        {
            "fragmento": "SPEAKER_02",
            "absorvido_em": "SPEAKER_00",
            "similaridade": 0.9,
            "duracao_s": 5.0,
        }
    ]


def test_absorver_fragmentos_nao_mexe_em_speaker_longo():
    from fundir import absorver_fragmentos

    diarizacao = [
        {"start": 0.0, "end": 90.0, "speaker": "SPEAKER_00"},
        {"start": 90.0, "end": 300.0, "speaker": "SPEAKER_01"},
    ]
    embeddings = {"SPEAKER_00": _vetor("x"), "SPEAKER_01": _vetor("y")}
    por_speaker = {sp: [s for s in diarizacao if s["speaker"] == sp] for sp in embeddings}

    fundidos, decisoes = absorver_fragmentos(embeddings, por_speaker, limite_segundos=60.0)

    assert fundidos == {"SPEAKER_00": "SPEAKER_00", "SPEAKER_01": "SPEAKER_01"}
    assert decisoes == []


def test_absorver_fragmentos_mantem_fragmento_sem_embedding():
    from fundir import absorver_fragmentos

    diarizacao = [
        {"start": 0.0, "end": 120.0, "speaker": "SPEAKER_00"},
        {"start": 120.0, "end": 122.0, "speaker": "SPEAKER_03"},
    ]
    embeddings = {"SPEAKER_00": _vetor("x")}
    por_speaker = {
        "SPEAKER_00": [diarizacao[0]],
        "SPEAKER_03": [diarizacao[1]],
    }

    fundidos, decisoes = absorver_fragmentos(embeddings, por_speaker, limite_segundos=60.0)

    assert fundidos["SPEAKER_03"] == "SPEAKER_03"
    assert decisoes == []


def test_absorver_fragmentos_respeita_cluster_longo_ja_fundido():
    """Fragmento curto não pode arrastar um cluster longo já fundido por similaridade.

    SPEAKER_02 (10 s) tem similaridade 0.87 com SPEAKER_01 e é fundido nele antes
    da absorção; o cluster resultante tem 210 s, então não é fragmento. Sem esse
    cuidado, a absorção desfaria a fusão por limiar (limiar_fusao)."""
    from fundir import absorver_fragmentos, fundir_por_similaridade

    def _v(graus):
        rad = np.deg2rad(graus)
        return np.array([np.cos(rad), np.sin(rad)])

    diarizacao = [
        {"start": 0.0, "end": 100.0, "speaker": "SPEAKER_00"},
        {"start": 100.0, "end": 300.0, "speaker": "SPEAKER_01"},
        {"start": 300.0, "end": 310.0, "speaker": "SPEAKER_02"},
    ]
    embeddings = {
        "SPEAKER_00": _v(0),
        "SPEAKER_01": _v(40),
        "SPEAKER_02": _v(70),
    }
    por_speaker = {sp: [s for s in diarizacao if s["speaker"] == sp] for sp in embeddings}

    fundidos_similaridade = fundir_por_similaridade(embeddings, por_speaker, limiar=0.85)
    fundidos, decisoes = absorver_fragmentos(
        embeddings, por_speaker, limite_segundos=60.0, fundidos=fundidos_similaridade
    )

    assert fundidos_similaridade["SPEAKER_02"] == "SPEAKER_01"
    assert fundidos == fundidos_similaridade
    assert decisoes == []
