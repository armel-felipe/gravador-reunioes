"""Atribui o canal do microfone a um speaker da diarização mixada.

Uso: python scripts/mapear_microfone.py <nome_base>
"""
import json
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path

import numpy as np
import torch
import torchaudio

sys.path.insert(0, str(Path(__file__).parent))

from common import audio_paths, load_config
from fundir import carregar_modelo_embedding, carregar_token, extrair_embeddings_por_speaker

TAXAS_COMUNS = (16000, 44100, 48000)
TOLERANCIA_TAXA = 0.02
# O modelo de embeddings do pyannote (SincNet) só aceita 16 kHz; o WAV misto
# também é 16 kHz, então o PCM do microfone precisa ser reamostrado na conversão.
TAXA_EMBEDDING = 16000


def _desconhecido(motivo: str) -> dict:
    return {
        "status": "unknown",
        "reason": motivo,
        "mix_speaker": None,
        "mic_cluster": None,
        "similarity": None,
        "margin": None,
        "dominance": None,
        "candidates": [],
    }


def taxa_do_pcm(tamanho_bytes: int, duracao_s: float):
    """Deduz a taxa do PCM s16le mono a partir dos bytes e da duração do WAV."""
    if tamanho_bytes <= 0 or duracao_s <= 0:
        return None
    estimada = tamanho_bytes / 2 / duracao_s
    for taxa in TAXAS_COMUNS:
        if abs(estimada - taxa) / taxa <= TOLERANCIA_TAXA:
            return taxa
    return None


def decidir_mapeamento(
    embeddings_mix: dict,
    embeddings_mic: dict,
    duracao_mic: dict,
    limiar: float = 0.6,
    margem: float = 0.1,
    dominancia_minima: float = 0.7,
) -> dict:
    """Decide se o canal do microfone corresponde a um speaker do mix.

    Conservador por construção: qualquer dúvida resulta em `unknown`, e nesse
    caso nenhuma identidade é inferida.
    """
    resultado = _desconhecido("sem_fala_no_microfone")
    total = sum(duracao_mic.values()) if duracao_mic else 0.0
    if total <= 0 or not embeddings_mic:
        return resultado

    dominante = max(duracao_mic, key=lambda sp: duracao_mic[sp])
    dominio = duracao_mic[dominante] / total
    resultado["mic_cluster"] = dominante
    resultado["dominance"] = round(dominio, 4)

    if dominio < dominancia_minima:
        return {**resultado, "reason": "vozes_multiplas_no_microfone"}
    if dominante not in embeddings_mic:
        return {**resultado, "reason": "speaker_sem_embedding"}
    if not embeddings_mix:
        return {**resultado, "reason": "sem_embeddings_no_mix"}

    pontuacoes = sorted(
        (
            (speaker, float(np.dot(embeddings_mic[dominante], vetor)))
            for speaker, vetor in embeddings_mix.items()
        ),
        key=lambda item: -item[1],
    )
    melhor_speaker, melhor = pontuacoes[0]
    segundo = pontuacoes[1][1] if len(pontuacoes) > 1 else 0.0
    diferenca = melhor - segundo

    resultado["candidates"] = [
        {"mix_speaker": speaker, "similarity": round(valor, 4)}
        for speaker, valor in pontuacoes
    ]
    resultado["similarity"] = round(melhor, 4)
    resultado["margin"] = round(diferenca, 4)

    if melhor < limiar:
        return {**resultado, "reason": "baixa_confianca"}
    if diferenca < margem:
        return {**resultado, "reason": "empate"}
    return {**resultado, "status": "matched", "reason": None, "mix_speaker": melhor_speaker}


def _duracao_wav(caminho: Path) -> float:
    saida = subprocess.run(
        [
            "ffprobe",
            "-v", "error",
            "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1",
            str(caminho),
        ],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    return float(saida)


def _converter_pcm(pcm: Path, destino: Path, taxa: int) -> None:
    """Interpreta o PCM bruto na taxa derivada e grava WAV mono em 16 kHz."""
    subprocess.run(
        [
            "ffmpeg", "-y", "-loglevel", "error",
            "-f", "s16le", "-ar", str(taxa), "-ac", "1",
            "-i", str(pcm),
            "-ar", str(TAXA_EMBEDDING), "-ac", "1",
            "-c:a", "pcm_s16le",
            str(destino),
        ],
        check=True,
        capture_output=True,
        text=True,
    )


def _diarizar(caminho: Path, cfg: dict, token: str) -> list:
    from pyannote.audio import Pipeline

    pipeline = Pipeline.from_pretrained(cfg["diarizacao"]["model"], token=token)
    dispositivo = cfg["diarizacao"].get("device", "auto")
    if dispositivo == "auto":
        device = torch.device("mps" if torch.backends.mps.is_available() else "cpu")
    else:
        device = torch.device(dispositivo)
    pipeline.to(device)

    ajustes = {}
    if cfg["diarizacao"]["min_speakers"]:
        ajustes["min_speakers"] = cfg["diarizacao"]["min_speakers"]
    if cfg["diarizacao"]["max_speakers"]:
        ajustes["max_speakers"] = cfg["diarizacao"]["max_speakers"]

    resultado = pipeline(str(caminho), **ajustes)
    diarizacao = getattr(resultado, "speaker_diarization", resultado)
    itertracks = getattr(diarizacao, "itertracks", None)
    if not callable(itertracks):
        raise TypeError("resultado da diarização não expõe itertracks callable")

    return [
        {"start": round(turno.start, 2), "end": round(turno.end, 2), "speaker": rotulo}
        for turno, _, rotulo in itertracks(yield_label=True)
    ]


def mapear_evento(nome_base: str, cfg: dict = None) -> dict:
    """Diariza o canal do microfone e decide a qual speaker do mix ele corresponde."""
    try:
        cfg = cfg or load_config()
        paths = audio_paths(nome_base)
        pcm = paths["mic_pcm"]
        if not pcm.is_file() or pcm.stat().st_size == 0:
            return _desconhecido("sem_microfone")

        duracao = _duracao_wav(paths["wav"])
        taxa = taxa_do_pcm(pcm.stat().st_size, duracao)
        if taxa is None:
            return _desconhecido("taxa_indeterminada")

        token = carregar_token()
        ajustes = cfg.get("mapeamento_mic", {})
        with tempfile.TemporaryDirectory() as pasta:
            mic_wav = Path(pasta) / "mic.wav"
            _converter_pcm(pcm, mic_wav, taxa)
            diarizacao_mic = _diarizar(mic_wav, cfg, token)
            if not diarizacao_mic:
                return _desconhecido("sem_fala_no_microfone")

            modelo = carregar_modelo_embedding(token)
            waveform_mic, sr_mic = torchaudio.load(str(mic_wav))
            embeddings_mic = extrair_embeddings_por_speaker(
                waveform_mic, sr_mic, diarizacao_mic, modelo
            )

            with open(paths["diarizacao_fundida_json"], encoding="utf-8") as stream:
                diarizacao_mix = json.load(stream)
            waveform_mix, sr_mix = torchaudio.load(str(paths["wav"]))
            embeddings_mix = extrair_embeddings_por_speaker(
                waveform_mix, sr_mix, diarizacao_mix, modelo
            )

        duracao_mic = {}
        for segmento in diarizacao_mic:
            duracao_mic[segmento["speaker"]] = (
                duracao_mic.get(segmento["speaker"], 0.0)
                + (segmento["end"] - segmento["start"])
            )

        return decidir_mapeamento(
            embeddings_mix,
            embeddings_mic,
            duracao_mic,
            limiar=float(ajustes["limiar"]),
            margem=float(ajustes["margem"]),
            dominancia_minima=float(ajustes["dominancia_minima"]),
        )
    except Exception as erro:
        return _desconhecido(f"erro:{type(erro).__name__}")


def main(nome_base: str):
    cfg = load_config()
    mapa = mapear_evento(nome_base, cfg)
    mapa["created_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
    destino = audio_paths(nome_base)["mapa_voz_json"]
    destino.parent.mkdir(parents=True, exist_ok=True)
    temporario = destino.with_suffix(".tmp")
    temporario.write_text(
        json.dumps(mapa, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    temporario.replace(destino)
    detalhe = mapa.get("mix_speaker") or mapa.get("reason")
    print(f"Mapa do microfone: {mapa['status']} ({detalhe}) → {destino}")


if __name__ == "__main__":
    main(sys.argv[1])
