"""Testes da fusão de speakers (fundir.py)."""
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).parent))

from fundir import fundir_por_similaridade, re_rotular


def test_fusao_completa_nao_encadeia_pares_limitrofes():
    from fundir import fundir_por_similaridade_com_auditoria

    def vetor(graus):
        rad = np.deg2rad(graus)
        return np.array([np.cos(rad), np.sin(rad)])

    embeddings = {speaker: vetor(graus) for speaker, graus in zip("ABC", (0, 35, 70))}
    por_speaker = {
        speaker: [{"start": 0.0, "end": 10.0, "speaker": speaker}]
        for speaker in embeddings
    }

    mapa, decisoes = fundir_por_similaridade_com_auditoria(
        embeddings, por_speaker, limiar=0.8
    )
    assert len(set(mapa.values())) == 2
    assert mapa["A"] == mapa["B"] or mapa["B"] == mapa["C"]
    assert mapa["A"] != mapa["C"]
    assert any(decisao["tipo"] == "fundidos" for decisao in decisoes)
    assert any(
        decisao["tipo"] == "mantidos_baixa_confianca"
        and decisao["origens"] == ["A", "C"]
        for decisao in decisoes
    )


def test_funde_duplicatas_com_evidencia_forte_e_audita():
    from fundir import fundir_por_similaridade_com_auditoria

    embeddings = {"A": _vetor("x"), "B": _vetor("x"), "C": _vetor("y")}
    por_speaker = {
        speaker: [{"start": 0.0, "end": 10.0, "speaker": speaker}]
        for speaker in embeddings
    }
    mapa, decisoes = fundir_por_similaridade_com_auditoria(
        embeddings, por_speaker, 0.85
    )
    assert mapa["A"] == mapa["B"] != mapa["C"]
    assert any(d["tipo"] == "fundidos" and d["origens"] == ["A", "B"]
               and d["similaridade"] == 1.0 for d in decisoes)


def test_embeddings_invalidos_ficam_separados_e_auditados():
    from fundir import fundir_por_similaridade_com_auditoria
    embeddings = {"A": np.zeros(2), "B": np.array([np.nan, 1.0])}
    por_speaker = {sp: [{"start": 0, "end": 4, "speaker": sp}] for sp in embeddings}
    mapa, decisoes = fundir_por_similaridade_com_auditoria(embeddings, por_speaker, 0.8)
    assert mapa == {"A": "A", "B": "B"}
    assert len([d for d in decisoes if d["tipo"] == "mantidos_baixa_confianca"]) >= 2


def test_embeddings_com_dimensoes_incompativeis_ficam_separados_e_auditados():
    from fundir import fundir_por_similaridade_com_auditoria

    embeddings = {"A": np.array([1.0, 2.0]), "B": np.array([1.0, 2.0, 3.0])}
    por_speaker = {
        speaker: [{"start": 0.0, "end": 10.0, "speaker": speaker}]
        for speaker in embeddings
    }

    mapa, decisoes = fundir_por_similaridade_com_auditoria(
        embeddings, por_speaker, 0.8
    )

    assert mapa == {"A": "A", "B": "B"}
    assert any(
        d["tipo"] == "mantidos_baixa_confianca"
        and d["origens"] == ["A", "B"]
        and d["similaridade"] is None
        and d["motivo"] == "dimensoes_incompativeis"
        for d in decisoes
    )
    from fundir import absorver_fragmentos, montar_relatorio_fusao

    por_speaker["A"][0]["end"] = 120.0
    mapa_absorcao, decisoes_fragmentos = absorver_fragmentos(
        embeddings, por_speaker, limite_segundos=60.0
    )
    assert mapa_absorcao == {"A": "A", "B": "B"}
    assert decisoes_fragmentos[0]["motivo"] == "dimensoes_incompativeis"
    relatorio = montar_relatorio_fusao(
        2, 2, 0.8, 0.85, decisoes, decisoes_fragmentos
    )
    assert relatorio["decisoes_fusao"] == decisoes
    assert relatorio["decisoes_fragmentos"] == decisoes_fragmentos


def test_relatorio_fusao_guarda_contagens_limites_e_preservados():
    from fundir import montar_relatorio_fusao
    decisoes_fusao = [
        {"tipo": "mantidos_baixa_confianca", "origens": ["SPEAKER_02", "SPEAKER_03"]}
    ]
    preservado = {
        "tipo": "mantido_baixa_confianca", "fragmento": "SPEAKER_05",
        "motivo": "embedding_ausente",
    }
    absorcoes = [
        {"tipo": "absorção_fragmento", "fragmento": "SPEAKER_04"},
        preservado,
    ]
    relatorio = montar_relatorio_fusao(5, 4, 0.85, 0.85, decisoes_fusao, absorcoes)
    assert relatorio["speakers_antes"] == 5
    assert relatorio["speakers_depois"] == 4
    assert relatorio["limiar_fusao"] == relatorio["limiar_fragmento"] == 0.85
    assert relatorio["decisoes_fragmentos"] == absorcoes
    assert relatorio["mantidos_fragmentos_baixa_confianca"] == [preservado]
    assert relatorio["mantidos_por_baixa_confianca"] == ["SPEAKER_02", "SPEAKER_03"]
    assert relatorio["fusoes_aceitas"] == 0
    assert relatorio["fragmentos_preservados"] == 1


def test_relatorio_conta_fusoes_aceitas_e_fragmentos_preservados():
    from fundir import montar_relatorio_fusao

    decisoes_fusao = [
        {"tipo": "fundidos", "origens": ["A", "B"]},
        {"tipo": "mantidos_baixa_confianca", "origens": ["A", "C"]},
    ]
    decisoes_fragmentos = [
        {"tipo": "absorção_fragmento", "fragmento": "D", "absorvido_em": "A"},
        {"tipo": "mantido_baixa_confianca", "fragmento": "E", "motivo": "embedding_ausente"},
        {"tipo": "mantido_baixa_confianca", "fragmento": "F", "motivo": "dimensoes_incompativeis"},
        {"tipo": "mantido_baixa_confianca", "fragmento": "G", "motivo": "similaridade_insuficiente"},
    ]

    relatorio = montar_relatorio_fusao(7, 5, 0.85, 0.85, decisoes_fusao, decisoes_fragmentos)

    assert relatorio["fusoes_aceitas"] == 1
    assert relatorio["fragmentos_preservados"] == 3


def test_fusao_seguida_de_absorcao_preserva_rotulo_com_dimensao_incompativel():
    from fundir import absorver_fragmentos, fundir_por_similaridade_com_auditoria, re_rotular

    diarizacao = [
        {"start": 0.0, "end": 40.0, "speaker": "A"},
        {"start": 40.0, "end": 80.0, "speaker": "B"},
        {"start": 80.0, "end": 85.0, "speaker": "C"},
    ]
    por_speaker = {
        speaker: [segment for segment in diarizacao if segment["speaker"] == speaker]
        for speaker in ("A", "B", "C")
    }
    embeddings = {
        "A": np.array([1.0, 0.0]),
        "B": np.array([1.0, 0.0]),
        "C": np.array([1.0, 0.0, 0.0]),
    }

    mapa_fusao, _ = fundir_por_similaridade_com_auditoria(embeddings, por_speaker, 0.85)
    mapa_final, decisoes = absorver_fragmentos(
        embeddings, por_speaker, 60, mapa_fusao, limiar_similaridade=0.85
    )

    rotulos_apos_fusao = [s["speaker"] for s in re_rotular(diarizacao, mapa_fusao)]
    rotulos_finais = [s["speaker"] for s in re_rotular(diarizacao, mapa_final)]
    assert mapa_fusao["A"] == mapa_fusao["B"]
    assert mapa_final["C"] == "C"
    assert rotulos_finais == rotulos_apos_fusao
    assert rotulos_finais[2] != rotulos_finais[0]
    assert any(
        d["fragmento"] == "C" and d["motivo"] == "dimensoes_incompativeis"
        for d in decisoes
    )


def test_fragmento_sem_confianca_suficiente_permanece_separado():
    from fundir import absorver_fragmentos
    diarizacao = [
        {"start": 0.0, "end": 120.0, "speaker": "SPEAKER_00"},
        {"start": 120.0, "end": 125.0, "speaker": "SPEAKER_01"},
    ]
    embeddings = {"SPEAKER_00": _vetor("x"), "SPEAKER_01": np.array([0.6, 0.8])}
    por_speaker = {
        speaker: [s for s in diarizacao if s["speaker"] == speaker]
        for speaker in embeddings
    }
    mapa, decisoes = absorver_fragmentos(
        embeddings, por_speaker, 60.0, limiar_similaridade=0.85
    )
    assert mapa["SPEAKER_01"] == "SPEAKER_01"
    assert decisoes[0]["motivo"] == "similaridade_insuficiente"


def test_fragmentos_nao_absorvidos_sao_auditados_com_motivo():
    from fundir import absorver_fragmentos

    por_speaker = {
        "longo": [{"start": 0.0, "end": 120.0, "speaker": "longo"}],
        "baixa": [{"start": 120.0, "end": 125.0, "speaker": "baixa"}],
        "ausente": [{"start": 125.0, "end": 127.0, "speaker": "ausente"}],
        "invalido": [{"start": 127.0, "end": 130.0, "speaker": "invalido"}],
    }
    mapa, decisoes = absorver_fragmentos(
        {
            "longo": _vetor("x"),
            "baixa": _vetor("y"),
            "invalido": np.zeros(2),
        },
        por_speaker,
        limite_segundos=60,
        limiar_similaridade=0.85,
    )

    preservados = {
        (d["fragmento"], d["motivo"])
        for d in decisoes
        if d["tipo"] == "mantido_baixa_confianca"
    }
    assert mapa["baixa"] == "baixa"
    assert mapa["ausente"] == "ausente"
    assert mapa["invalido"] == "invalido"
    assert preservados == {
        ("baixa", "similaridade_insuficiente"),
        ("ausente", "embedding_ausente"),
        ("invalido", "embedding_invalido"),
    }
    assert not any(d.get("tipo") == "absorção_fragmento" for d in decisoes)


@pytest.mark.parametrize("embedding", [np.zeros(2), np.array([np.inf, 1.0])])
def test_fragmento_com_embedding_invalido_permanece_separado(embedding):
    from fundir import absorver_fragmentos
    por_speaker = {
        "longo": [{"start": 0.0, "end": 120.0, "speaker": "longo"}],
        "curto": [{"start": 120.0, "end": 125.0, "speaker": "curto"}],
    }
    mapa, decisoes = absorver_fragmentos(
        {"longo": _vetor("x"), "curto": embedding}, por_speaker
    )
    assert mapa["curto"] == "curto"
    assert decisoes[0]["motivo"] == "embedding_invalido"


def test_seis_rotulos_sem_evidencia_nao_colapsam():
    from fundir import fundir_por_similaridade
    embeddings = {f"S{i}": np.array([np.cos(i * np.pi / 3), np.sin(i * np.pi / 3)])
                  for i in range(6)}
    por_speaker = {sp: [{"start": 0, "end": 10, "speaker": sp}] for sp in embeddings}
    mapa = fundir_por_similaridade(embeddings, por_speaker, 0.99)
    assert len(set(mapa.values())) > 1


def test_pares_usam_varios_embeddings_e_pontuacao_robusta():
    from fundir import pontuar_pares_por_evidencia

    embeddings = {
        "A": [np.array([1.0, 0.0]), np.array([1.0, 0.0]), np.array([0.0, 1.0])],
        "B": [np.array([1.0, 0.0]), np.array([0.8, 0.6])],
    }

    candidatos = pontuar_pares_por_evidencia(embeddings)

    assert candidatos[0]["speakers"] == ["A", "B"]
    assert candidatos[0]["evidencias"] == 6
    assert candidatos[0]["similaridade"] == 0.8


def test_par_com_evidencia_insuficiente_nao_e_candidato_a_fusao():
    from fundir import pontuar_pares_por_evidencia

    candidatos = pontuar_pares_por_evidencia(
        {"A": [np.array([1.0, 0.0])], "B": [np.array([1.0, 0.0])]}
    )

    assert candidatos[0]["evidencias"] == 1
    assert candidatos[0]["automaticamente_elegivel"] is False


def test_um_segmento_de_um_lado_nao_evidencia_multipla():
    from fundir import pontuar_pares_por_evidencia

    candidatos = pontuar_pares_por_evidencia({
        "A": [np.array([1.0, 0.0])],
        "B": [np.array([1.0, 0.0]), np.array([1.0, 0.0])],
    })

    assert candidatos[0]["evidencias"] == 2
    assert candidatos[0]["segmentos_esquerda"] == 1
    assert candidatos[0]["segmentos_direita"] == 2
    assert candidatos[0]["automaticamente_elegivel"] is False


def test_absorcao_fragmento_nao_funde_com_evidencia_de_um_unico_trecho():
    from fundir import absorver_fragmentos

    por_speaker = {
        "A": [{"start": 0.0, "end": 120.0, "speaker": "A"}],
        "B": [{"start": 120.0, "end": 125.0, "speaker": "B"}],
    }
    embeddings = {"A": _vetor("x"), "B": _vetor("x")}
    evidence_pairs = {
        ("A", "B"): {"similaridade": 1.0, "evidencias": 1},
    }

    result, decisions = absorver_fragmentos(
        embeddings,
        por_speaker,
        fundidos={"A": "A", "B": "B"},
        limiar_similaridade=0.85,
        evidence_pairs=evidence_pairs,
    )

    assert result["B"] == "B"
    assert any(
        decision["fragmento"] == "B"
        and decision["motivo"] == "evidencia_insuficiente"
        for decision in decisions
    )


def test_absorcao_fragmento_rejeita_produto_cartesiano_de_um_segmento():
    from fundir import absorver_fragmentos

    por_speaker = {
        "A": [{"start": 0.0, "end": 120.0, "speaker": "A"}],
        "B": [{"start": 120.0, "end": 125.0, "speaker": "B"}],
    }
    result, decisions = absorver_fragmentos(
        {"A": _vetor("x"), "B": _vetor("x")},
        por_speaker,
        fundidos={"A": "A", "B": "B"},
        evidence_pairs={
            ("A", "B"): {
                "similaridade": 1.0,
                "evidencias": 2,
                "segmentos_esquerda": 1,
                "segmentos_direita": 2,
            },
        },
    )

    assert result["B"] == "B"
    assert any(decision.get("motivo") == "evidencia_insuficiente" for decision in decisions)


def test_candidatos_de_fusao_usam_rotulos_finais_e_omitem_pares_fundidos():
    from fundir import _mapear_candidatos_para_rotulos_finais

    diarizacao = [
        {"start": 0.0, "end": 5.0, "speaker": "raw-00"},
        {"start": 6.0, "end": 10.0, "speaker": "raw-01"},
        {"start": 11.0, "end": 12.0, "speaker": "raw-02"},
    ]
    fundidos = {"raw-00": "raw-00", "raw-01": "raw-00", "raw-02": "raw-02"}
    candidatos = [
        {"speakers": ["raw-00", "raw-01"], "similaridade": 1.0, "evidencias": 4},
        {"speakers": ["raw-00", "raw-02"], "similaridade": 0.91, "evidencias": 3},
    ]

    resultado = _mapear_candidatos_para_rotulos_finais(
        candidatos, diarizacao, fundidos
    )

    assert len(resultado) == 1
    assert resultado[0]["speakers"] == ["SPEAKER_00", "SPEAKER_01"]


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

    fundidos, decisoes = absorver_fragmentos(
        embeddings, por_speaker, limite_segundos=60.0, limiar_similaridade=0.85
    )

    assert fundidos["SPEAKER_02"] == "SPEAKER_00"
    assert decisoes == [
        {
            "fragmento": "SPEAKER_02",
            "absorvido_em": "SPEAKER_00",
            "similaridade": 0.9,
            "duracao_s": 5.0,
            "limiar": 0.85,
            "tipo": "absorção_fragmento",
        }
    ]


def test_absorver_fragmentos_exige_similaridade_completa_entre_membros():
    from fundir import absorver_fragmentos

    def vetor(graus):
        rad = np.deg2rad(graus)
        return np.array([np.cos(rad), np.sin(rad)])

    por_speaker = {
        sp: [{"start": i * 5.0, "end": (i + 1) * 5.0, "speaker": sp}]
        for i, sp in enumerate("ABC")
    }
    embeddings = {sp: vetor(graus) for sp, graus in zip("ABC", (0, 30, 60))}

    fundidos, decisoes = absorver_fragmentos(
        embeddings, por_speaker, limite_segundos=60, limiar_similaridade=0.85
    )

    assert np.dot(embeddings["A"], embeddings["B"]) >= 0.85
    assert np.dot(embeddings["B"], embeddings["C"]) >= 0.85
    assert np.dot(embeddings["A"], embeddings["C"]) < 0.85
    assert fundidos["A"] == fundidos["B"]
    assert fundidos["C"] != fundidos["A"]
    assert len([d for d in decisoes if d["tipo"] == "absorção_fragmento"]) == 1


def test_absorver_fragmento_compara_com_todos_os_membros_do_destino():
    from fundir import absorver_fragmentos

    def vetor(graus):
        rad = np.deg2rad(graus)
        return np.array([np.cos(rad), np.sin(rad)])

    por_speaker = {
        "A": [{"start": 0.0, "end": 20.0, "speaker": "A"}],
        "B": [{"start": 20.0, "end": 100.0, "speaker": "B"}],
        "C": [{"start": 100.0, "end": 105.0, "speaker": "C"}],
    }
    embeddings = {sp: vetor(graus) for sp, graus in zip("ABC", (0, 30, 60))}

    mapa, decisoes = absorver_fragmentos(
        embeddings,
        por_speaker,
        limite_segundos=60,
        fundidos={"A": "B", "B": "B", "C": "C"},
        limiar_similaridade=0.85,
    )

    assert np.dot(embeddings["C"], embeddings["B"]) >= 0.85
    assert np.dot(embeddings["C"], embeddings["A"]) < 0.85
    assert mapa["C"] == "C"
    assert decisoes[0]["motivo"] == "similaridade_insuficiente"


def test_absorver_fragmento_com_destino_de_dimensoes_mistas_fica_separado():
    from fundir import absorver_fragmentos

    por_speaker = {
        "membro_compativel": [{"start": 0.0, "end": 40.0, "speaker": "membro_compativel"}],
        "membro_incompativel": [{"start": 40.0, "end": 80.0, "speaker": "membro_incompativel"}],
        "fragmento": [{"start": 80.0, "end": 85.0, "speaker": "fragmento"}],
    }
    embeddings = {
        "membro_compativel": np.array([1.0, 0.0]),
        "membro_incompativel": np.array([1.0, 0.0, 0.0]),
        "fragmento": np.array([1.0, 0.0]),
    }

    mapa, decisoes = absorver_fragmentos(
        embeddings,
        por_speaker,
        limite_segundos=60,
        fundidos={
            "membro_compativel": "membro_compativel",
            "membro_incompativel": "membro_compativel",
            "fragmento": "fragmento",
        },
    )

    assert mapa["fragmento"] == "fragmento"
    assert any(
        d["tipo"] == "mantido_baixa_confianca"
        and d["fragmento"] == "fragmento"
        and d["motivo"] == "dimensoes_incompativeis"
        for d in decisoes
    )


def test_absorver_fragmentos_nao_mexe_em_speaker_longo():
    from fundir import absorver_fragmentos

    diarizacao = [
        {"start": 0.0, "end": 90.0, "speaker": "SPEAKER_00"},
        {"start": 90.0, "end": 300.0, "speaker": "SPEAKER_01"},
    ]
    embeddings = {"SPEAKER_00": _vetor("x"), "SPEAKER_01": _vetor("y")}
    por_speaker = {sp: [s for s in diarizacao if s["speaker"] == sp] for sp in embeddings}

    fundidos, decisoes = absorver_fragmentos(
        embeddings, por_speaker, limite_segundos=60.0, limiar_similaridade=0.85
    )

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
    assert decisoes[0]["motivo"] == "embedding_ausente"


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


def test_carregar_modelo_embedding_usa_token(monkeypatch):
    import fundir

    chamadas = []

    class Modelo:
        def eval(self):
            chamadas.append(("eval",))

    class XVectorSincNetFalso:
        @staticmethod
        def from_pretrained(nome, *, token):
            chamadas.append((nome, token))
            return Modelo()

    monkeypatch.setattr(fundir, "XVectorSincNet", XVectorSincNetFalso)

    modelo = fundir.carregar_modelo_embedding("hf-token")

    assert isinstance(modelo, Modelo)
    assert chamadas == [(fundir.MODELO_EMBEDDING, "hf-token"), ("eval",)]
