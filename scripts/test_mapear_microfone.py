"""Testes da decisão de mapeamento do microfone (função pura) e da taxa do PCM."""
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
