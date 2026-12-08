"""Funde speakers da diarização por similaridade de voz (embeddings do pyannote).

Estratégia: para cada speaker, extrai o embedding médio de voz (até 20 segmentos
mais longos). Funde dois speakers apenas se a similaridade cosine entre os
embeddings for >= limiar (default 0.85) — sem heurística de duração/vizinhança,
evitando juntar pessoas diferentes por engano.

Depois da fusão, clusters de fala curtos (abaixo de
`diarizacao.absorver_fragmentos_segundos`) são absorvidos no speaker de maior
similaridade de voz, sem limiar absoluto, e cada decisão é registrada para
auditoria em `audio_paths(...)["fragmentos_json"]`.
"""
import json
import os
import sys
from pathlib import Path

import numpy as np
import torch
import torchaudio

# PyTorch 2.6+ carrega checkpoints com weights_only=True por padrão;
# os checkpoints do pyannote contêm classes customizadas que precisam ser permitidas.
from pyannote.audio.core.task import Problem, Resolution, Specifications
from pyannote.audio.models.embedding import XVectorMFCC, XVectorSincNet
from pyannote.audio.models.segmentation import PyanNet

torch.serialization.add_safe_globals([
    torch.torch_version.TorchVersion,
    Specifications,
    Problem,
    Resolution,
    XVectorMFCC,
    XVectorSincNet,
    PyanNet,
])

from pyannote.audio.models.embedding import XVectorSincNet

sys.path.insert(0, str(Path(__file__).parent))

from common import load_config, audio_paths

ROOT = Path(__file__).resolve().parent.parent


def carregar_token() -> str:
    """Lê o token do HuggingFace do .env do projeto (ou da env var)."""
    env_path = ROOT / ".env"
    if env_path.exists():
        for linha in env_path.read_text(encoding="utf-8").splitlines():
            linha = linha.strip()
            if linha.startswith("HUGGINGFACE_TOKEN="):
                token = linha.split("=", 1)[1].strip().strip('"').strip("'")
                if token and token != "hf_cole_seu_token_aqui":
                    return token
    token = os.environ.get("HUGGINGFACE_TOKEN", "")
    if token:
        return token
    raise RuntimeError("Token do HuggingFace não encontrado (veja .env.example)")


def fundir_por_similaridade_com_auditoria(
    embeddings: dict, por_speaker: dict, limiar: float, evidence_pairs: dict = None
) -> tuple:
    """Agrupa somente clusters em que todos os pares superam o limiar."""
    speakers = sorted(por_speaker)
    vetores = {}
    invalidos = set()
    for speaker in speakers:
        if speaker not in embeddings:
            continue
        try:
            vetor = np.asarray(embeddings[speaker], dtype=float)
            norma = float(np.linalg.norm(vetor))
            if vetor.ndim != 1 or not np.isfinite(vetor).all() or not np.isfinite(norma) or norma <= 0:
                invalidos.add(speaker)
                continue
            vetores[speaker] = vetor / norma
        except (TypeError, ValueError):
            invalidos.add(speaker)

    clusters = [{speaker} for speaker in speakers]
    decisoes = [
        {"tipo": "mantidos_baixa_confianca", "origens": [speaker],
         "similaridade": None, "limiar": limiar}
        for speaker in speakers if speaker not in vetores
    ]

    def similaridade_minima(esquerda, direita):
        if evidence_pairs is not None:
            pares = [
                evidence_pairs.get(tuple(sorted((a, b))))
                for a in esquerda for b in direita
            ]
            if any(
                not pair
                or pair.get("segmentos_esquerda", 0) < 2
                or pair.get("segmentos_direita", 0) < 2
                for pair in pares
            ):
                return None
            return min(pair["similaridade"] for pair in pares)
        if any(
            vetores[a].shape != vetores[b].shape
            for a in esquerda for b in direita
        ):
            return None
        scores = [
            float(np.dot(vetores[a], vetores[b]))
            for a in esquerda for b in direita
        ]
        if not scores or not all(np.isfinite(score) for score in scores):
            return None
        return min(scores)

    while True:
        elegiveis = []
        for i, esquerda in enumerate(clusters):
            for j in range(i + 1, len(clusters)):
                direita = clusters[j]
                if any(sp not in vetores for sp in esquerda | direita):
                    continue
                score = similaridade_minima(esquerda, direita)
                if score is not None and score >= limiar:
                    elegiveis.append((score, tuple(sorted(esquerda)), i, j))
        if not elegiveis:
            break
        score, _, i, j = sorted(elegiveis, key=lambda item: (-item[0], item[1], tuple(sorted(clusters[item[3]]))))[0]
        merged = clusters[i] | clusters[j]
        representante = sorted(
            merged,
            key=lambda sp: (-sum(s["end"] - s["start"] for s in por_speaker[sp]), sp),
        )[0]
        origens = sorted(merged)
        decisoes.append({
            "tipo": "fundidos", "origens": origens, "representante": representante,
            "similaridade": round(score, 4), "limiar": limiar,
        })
        clusters = [c for k, c in enumerate(clusters) if k not in (i, j)] + [merged]

    mapa = {}
    for cluster in clusters:
        representante = sorted(
            cluster,
            key=lambda sp: (-sum(s["end"] - s["start"] for s in por_speaker[sp]), sp),
        )[0]
        mapa.update({sp: representante for sp in cluster})

    for i, esquerda in enumerate(clusters):
        for direita in clusters[i + 1:]:
            for a in sorted(esquerda):
                for b in sorted(direita):
                    score = similaridade_minima({a}, {b}) if a in vetores and b in vetores else None
                    if score is None or score < limiar:
                        decisao = {
                            "tipo": "mantidos_baixa_confianca", "origens": [a, b],
                            "similaridade": round(score, 4) if score is not None else None,
                            "limiar": limiar,
                        }
                        if (
                            a in vetores and b in vetores
                            and vetores[a].shape != vetores[b].shape
                        ):
                            decisao["motivo"] = "dimensoes_incompativeis"
                        decisoes.append(decisao)
    return mapa, decisoes


def fundir_por_similaridade(embeddings: dict, por_speaker: dict, limiar: float) -> dict:
    """Wrapper compatível: retorna speaker original -> representante."""
    return fundir_por_similaridade_com_auditoria(embeddings, por_speaker, limiar)[0]


def re_rotular(diarizacao: list, fundidos: dict) -> list:
    """Re-rotula os speakers fundidos como SPEAKER_00, SPEAKER_01... na ordem de tempo de fala."""
    tempo_por_rotulo = {}
    for s in diarizacao:
        rotulo = fundidos[s["speaker"]]
        tempo_por_rotulo[rotulo] = tempo_por_rotulo.get(rotulo, 0) + (s["end"] - s["start"])
    ordem = sorted(tempo_por_rotulo, key=lambda r: -tempo_por_rotulo[r])
    mapa = {rotulo: f"SPEAKER_{i:02d}" for i, rotulo in enumerate(ordem)}
    return [dict(s, speaker=mapa[fundidos[s["speaker"]]]) for s in diarizacao]


def _mapear_candidatos_para_rotulos_finais(
    candidatos: list, diarizacao: list, fundidos: dict
) -> list:
    duracao_por_cluster = {}
    for segmento in diarizacao:
        representante = fundidos.get(segmento["speaker"], segmento["speaker"])
        duracao_por_cluster[representante] = (
            duracao_por_cluster.get(representante, 0.0)
            + segmento["end"] - segmento["start"]
        )
    ordem = sorted(
        duracao_por_cluster,
        key=lambda rotulo: (-duracao_por_cluster[rotulo], rotulo),
    )
    rotulo_final = {
        representante: f"SPEAKER_{index:02d}"
        for index, representante in enumerate(ordem)
    }
    origem_para_final = {
        origem: rotulo_final[representante]
        for origem, representante in fundidos.items()
        if representante in rotulo_final
    }
    resultado = []
    for candidato in candidatos:
        origens = candidato.get("speakers", [])
        if len(origens) != 2 or any(origem not in origem_para_final for origem in origens):
            continue
        finais = [origem_para_final[origem] for origem in origens]
        if finais[0] == finais[1]:
            continue
        resultado.append(dict(candidato, speakers=sorted(finais)))
    return resultado


MODELO_EMBEDDING = "pyannote/wespeaker-voxceleb-resnet34-LM"


def carregar_modelo_embedding(token: str):
    """Carrega o modelo de embeddings de voz usado na fusão e no mapa do microfone."""
    modelo = XVectorSincNet.from_pretrained(MODELO_EMBEDDING, use_auth_token=token)
    modelo.eval()
    return modelo


def extrair_embeddings_por_speaker(
    waveform, sample_rate: int, diarizacao: list, modelo,
    return_segment_embeddings: bool = False,
) -> dict:
    """Embedding médio normalizado por speaker (até 20 segmentos mais longos, >= 0.5s)."""
    por_speaker = {}
    for s in diarizacao:
        por_speaker.setdefault(s["speaker"], []).append(s)

    embeddings = {}
    with torch.no_grad():
        for speaker, segs in por_speaker.items():
            segs_ordenados = sorted(segs, key=lambda s: s["end"] - s["start"], reverse=True)[:20]
            embs = []
            for s in segs_ordenados:
                if s["end"] - s["start"] < 0.5:
                    continue
                try:
                    inicio = int(s["start"] * sample_rate)
                    fim = int(s["end"] * sample_rate)
                    trecho = waveform[:, inicio:fim].unsqueeze(0)
                    if trecho.shape[-1] < sample_rate // 2:
                        continue
                    emb = modelo(trecho)
                    vector = emb.squeeze(0).cpu().numpy()
                    norm = np.linalg.norm(vector)
                    if np.isfinite(norm) and norm > 0:
                        embs.append(vector / norm)
                except Exception:
                    continue
            if embs:
                if return_segment_embeddings:
                    embeddings[speaker] = embs
                    continue
                vetor = np.mean(embs, axis=0)
                norm = np.linalg.norm(vetor)
                if np.isfinite(norm) and norm > 0:
                    embeddings[speaker] = vetor / norm
    return embeddings


def absorver_fragmentos(
    embeddings: dict,
    por_speaker: dict,
    limite_segundos: float = 60.0,
    fundidos: dict = None,
    limiar_similaridade: float = 0.85,
    evidence_pairs: dict = None,
) -> tuple:
    """Absorve clusters curtos somente quando a similaridade supera o limiar.

    `fundidos` é o mapa já produzido por `fundir_por_similaridade` (opcional);
    sem ele a absorção parte do mapa identidade. A unidade avaliada é o cluster
    pós-fusão (soma de fala de todos os rótulos que caíram nele), nunca um rótulo
    isolado já fundido, e o embedding do cluster é o do seu rótulo representante.
    Fragmentos são processados do mais curto para o mais longo, uma única
    passada, para que o resultado seja determinístico.
    """
    fundidos = dict(fundidos) if fundidos else {sp: sp for sp in por_speaker}
    duracao = {
        sp: sum(s["end"] - s["start"] for s in segs)
        for sp, segs in por_speaker.items()
    }

    def duracoes_por_cluster() -> dict:
        totais = {}
        for sp, rotulo in fundidos.items():
            totais[rotulo] = totais.get(rotulo, 0.0) + duracao.get(sp, 0.0)
        return totais

    totais = duracoes_por_cluster()
    fragmentos = sorted(
        (rotulo for rotulo, total in totais.items()
         if total < limite_segundos),
        key=lambda rotulo: (totais[rotulo], rotulo),
    )

    decisoes = []
    for fragmento in fragmentos:
        # Rótulo já absorvido junto com outro fragmento nesta mesma passada.
        if fundidos.get(fragmento) != fragmento:
            continue
        totais = duracoes_por_cluster()
        # O cluster pode ter crescido ao absorver fragmentos anteriores.
        if totais.get(fragmento, 0.0) >= limite_segundos:
            continue
        if fragmento not in embeddings:
            decisoes.append({
                "tipo": "mantido_baixa_confianca", "fragmento": fragmento,
                "motivo": "embedding_ausente", "duracao_s": round(totais[fragmento], 2),
                "limiar": limiar_similaridade,
            })
            continue
        if not _embedding_valido(embeddings[fragmento]):
            decisoes.append({
                "tipo": "mantido_baixa_confianca", "fragmento": fragmento,
                "motivo": "embedding_invalido", "duracao_s": round(totais[fragmento], 2),
                "limiar": limiar_similaridade,
            })
            continue
        destinos = [
            rotulo for rotulo in totais
            if rotulo != fragmento and rotulo in embeddings
            and _embedding_valido(embeddings[rotulo])
        ]
        dimensoes_incompativeis = set()
        evidencia_insuficiente = set()
        pontuacoes = {
            rotulo: None
            for rotulo in destinos
        }
        for rotulo in destinos:
            if evidence_pairs is not None:
                source_members = [
                    sp for sp, destino in fundidos.items() if destino == fragmento
                ]
                target_members = [
                    sp for sp, destino in fundidos.items() if destino == rotulo
                ]
                pair_scores = []
                for source in source_members:
                    for target in target_members:
                        pair = evidence_pairs.get(tuple(sorted((source, target))))
                        if (
                            not pair
                            or pair.get("segmentos_esquerda", 0) < 2
                            or pair.get("segmentos_direita", 0) < 2
                        ):
                            evidencia_insuficiente.add(rotulo)
                            pair_scores = []
                            break
                        pair_scores.append(pair["similaridade"])
                    if not pair_scores:
                        break
                if pair_scores:
                    pontuacoes[rotulo] = min(pair_scores)
                continue
            scores = [
                _similaridade(embeddings[sp], embeddings[membro])
                for sp, destino in fundidos.items()
                if destino == fragmento
                for membro, cluster_destino in fundidos.items()
                if cluster_destino == rotulo
            ]
            if any(score is None for score in scores):
                dimensoes_incompativeis.add(rotulo)
                continue
            if scores:
                pontuacoes[rotulo] = min(scores)
        pontuacoes = {
            rotulo: score for rotulo, score in pontuacoes.items()
            if score is not None and score >= limiar_similaridade
        }
        if not pontuacoes:
            decisoes.append({
                "tipo": "mantido_baixa_confianca", "fragmento": fragmento,
                "motivo": (
                    "evidencia_insuficiente" if evidencia_insuficiente
                    else "dimensoes_incompativeis" if dimensoes_incompativeis
                    else "similaridade_insuficiente"
                ),
                "duracao_s": round(totais[fragmento], 2),
                "limiar": limiar_similaridade,
            })
            continue
        alvo = max(pontuacoes, key=lambda rotulo: pontuacoes[rotulo])
        for sp, rotulo in fundidos.items():
            if rotulo == fragmento:
                fundidos[sp] = alvo
        decisoes.append({
            "fragmento": fragmento,
            "absorvido_em": alvo,
            "similaridade": round(pontuacoes[alvo], 4),
            "duracao_s": round(totais[fragmento], 2),
            "limiar": limiar_similaridade,
            "tipo": "absorção_fragmento",
        })
    return fundidos, decisoes


def _embedding_valido(embedding):
    try:
        vetor = np.asarray(embedding, dtype=float)
        norma = float(np.linalg.norm(vetor))
        return vetor.ndim == 1 and bool(np.isfinite(vetor).all()) and np.isfinite(norma) and norma > 0
    except (TypeError, ValueError):
        return False


def _similaridade(a, b):
    if not _embedding_valido(a) or not _embedding_valido(b):
        return None
    va, vb = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
    if va.shape != vb.shape:
        return None
    score = float(np.dot(va / np.linalg.norm(va), vb / np.linalg.norm(vb)))
    return score if np.isfinite(score) else None


def pontuar_pares_por_evidencia(embeddings_por_speaker: dict) -> list:
    """Calcula mediana das similaridades entre segmentos de cada par de vozes."""
    candidatos = []
    speakers = sorted(embeddings_por_speaker)
    for index, left in enumerate(speakers):
        for right in speakers[index + 1:]:
            scores = [
                score
                for vector_left in embeddings_por_speaker[left]
                for vector_right in embeddings_por_speaker[right]
                if (score := _similaridade(vector_left, vector_right)) is not None
            ]
            if not scores:
                continue
            candidatos.append({
                "speakers": [left, right],
                "similaridade": round(float(np.median(scores)), 4),
                "evidencias": len(scores),
                "segmentos_esquerda": len(embeddings_por_speaker[left]),
                "segmentos_direita": len(embeddings_por_speaker[right]),
                "automaticamente_elegivel": (
                    len(scores) >= 2
                    and len(embeddings_por_speaker[left]) >= 2
                    and len(embeddings_por_speaker[right]) >= 2
                ),
            })
    return sorted(
        candidatos,
        key=lambda pair: (-pair["similaridade"], pair["speakers"]),
    )


def fundir_por_embedding_com_auditoria(
    wav_path: str,
    diarizacao: list,
    token: str,
    limiar: float = 0.85,
    limite_fragmento_s: float = 60.0,
    limiar_fragmento: float = 0.85,
) -> tuple:
    """Executa fusão e absorção, retornando segmentos e auditoria detalhada."""
    if len({s["speaker"] for s in diarizacao}) <= 1:
        return diarizacao, [], [], []

    waveform, sample_rate = torchaudio.load(wav_path)
    modelo = carregar_modelo_embedding(token)
    por_speaker = {}
    for s in diarizacao:
        por_speaker.setdefault(s["speaker"], []).append(s)
    embeddings_por_segmento = extrair_embeddings_por_speaker(
        waveform, sample_rate, diarizacao, modelo, return_segment_embeddings=True
    )
    embeddings = {}
    for speaker, vectors in embeddings_por_segmento.items():
        centroid = np.mean(vectors, axis=0)
        norm = np.linalg.norm(centroid)
        if np.isfinite(norm) and norm > 0:
            embeddings[speaker] = centroid / norm
    candidatos = pontuar_pares_por_evidencia(embeddings_por_segmento)
    evidence_pairs = {
        tuple(pair["speakers"]): pair for pair in candidatos
    }

    fundidos, decisoes_fusao = fundir_por_similaridade_com_auditoria(
        embeddings, por_speaker, limiar, evidence_pairs=evidence_pairs
    )
    fundidos, decisoes_fragmentos = absorver_fragmentos(
        embeddings, por_speaker, limite_fragmento_s, fundidos,
        limiar_similaridade=limiar_fragmento,
        evidence_pairs=evidence_pairs,
    )
    for decision in decisoes_fusao:
        if len(decision.get("origens", [])) == 2:
            pair = evidence_pairs.get(tuple(sorted(decision["origens"])))
            if pair:
                decision["evidencias"] = pair["evidencias"]
    candidatos = _mapear_candidatos_para_rotulos_finais(
        candidatos, diarizacao, fundidos
    )
    return re_rotular(diarizacao, fundidos), decisoes_fusao, decisoes_fragmentos, candidatos


def fundir_por_embedding(
    wav_path: str,
    diarizacao: list,
    token: str,
    limiar: float = 0.85,
    limite_fragmento_s: float = 60.0,
) -> tuple:
    """Wrapper compatível: retorna (diarização, decisões de fragmentos)."""
    fundida, _, decisoes, _ = fundir_por_embedding_com_auditoria(
        wav_path, diarizacao, token, limiar, limite_fragmento_s, limiar
    )
    return fundida, decisoes


def montar_relatorio_fusao(antes, depois, limiar, limiar_fragmento,
                          decisoes_fusao, decisoes_fragmentos, candidatos=None):
    mantidos = sorted({
        speaker for decisao in decisoes_fusao
        if decisao["tipo"] == "mantidos_baixa_confianca"
        for speaker in decisao["origens"]
    })
    return {
        "schema_version": 2,
        "speakers_antes": antes,
        "speakers_depois": depois,
        "limiar_fusao": limiar,
        "limiar_fragmento": limiar_fragmento,
        "decisoes_fusao": decisoes_fusao,
        "decisoes_fragmentos": decisoes_fragmentos,
        "candidatos": candidatos or [],
        "fusoes_aceitas": sum(
            decisao["tipo"] == "fundidos" for decisao in decisoes_fusao
        ),
        "fragmentos_preservados": sum(
            decisao["tipo"] == "mantido_baixa_confianca"
            for decisao in decisoes_fragmentos
        ),
        "mantidos_fragmentos_baixa_confianca": [
            decisao for decisao in decisoes_fragmentos
            if decisao["tipo"] == "mantido_baixa_confianca"
        ],
        "mantidos_por_baixa_confianca": mantidos,
    }


def main(nome_base: str):
    cfg = load_config()
    paths = audio_paths(nome_base)
    token = carregar_token()
    with open(paths["diarizacao_json"], encoding="utf-8") as f:
        diarizacao = json.load(f)
    limiar = cfg.get("diarizacao", {}).get("limiar_fusao", 0.85)
    limite = cfg.get("diarizacao", {}).get("absorver_fragmentos_segundos", 60)
    antes = len({s["speaker"] for s in diarizacao})
    limiar_fragmento = cfg.get("diarizacao", {}).get("limiar_fusao", 0.85)
    fundida, decisoes_fusao, decisoes, candidatos = fundir_por_embedding_com_auditoria(
        str(paths["wav"]), diarizacao, token, limiar=limiar,
        limite_fragmento_s=limite, limiar_fragmento=limiar_fragmento,
    )
    depois = len({s["speaker"] for s in fundida})
    with open(paths["diarizacao_fundida_json"], "w", encoding="utf-8") as f:
        json.dump(fundida, f, ensure_ascii=False, indent=2)
    with open(paths["fragmentos_json"], "w", encoding="utf-8") as f:
        json.dump(decisoes, f, ensure_ascii=False, indent=2)
    with open(paths["fusao_json"], "w", encoding="utf-8") as f:
        json.dump(
            montar_relatorio_fusao(
                antes, depois, limiar, limiar_fragmento, decisoes_fusao, decisoes,
                candidatos=candidatos,
            ),
            f, ensure_ascii=False, indent=2,
        )
    reducao = " (redução acentuada)" if antes >= 4 and depois <= antes // 2 else ""
    print(
        f"Fusão: {antes} → {depois} speakers{reducao} (limiar {limiar}, "
        f"fragmentos {len(decisoes)}) → {paths['diarizacao_fundida_json']}"
    )


if __name__ == "__main__":
    main(sys.argv[1])
