"""Diarização com pyannote. Uso: python 02_diarizar.py <nome_base>"""
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from common import load_config, audio_paths

ROOT = Path(__file__).resolve().parent.parent


def normalizar_diarizacao(resultado) -> list[dict]:
    """Converte a saída Community-1 para o contrato interno de segmentos."""
    diarizacao = getattr(resultado, "speaker_diarization", None)
    itertracks = getattr(diarizacao, "itertracks", None)
    if not callable(itertracks):
        raise ValueError("Resultado pyannote sem diarização iterável.")

    segmentos = []
    for item in itertracks(yield_label=True):
        if not isinstance(item, (tuple, list)) or len(item) != 3:
            raise ValueError("Track pyannote inválido.")
        turno, _, speaker = item
        if not isinstance(speaker, str) or not speaker.strip():
            raise ValueError("Track pyannote sem rótulo de falante válido.")
        try:
            start = round(float(turno.start), 2)
            end = round(float(turno.end), 2)
        except (AttributeError, TypeError, ValueError) as exc:
            raise ValueError("Track pyannote sem tempos válidos.") from exc
        segmentos.append({"start": start, "end": end, "speaker": speaker})
    return segmentos


def preparar_kwargs_inferencia(config: dict) -> dict:
    """Inclui limites de falantes somente quando foram configurados."""
    return {
        chave: config[chave]
        for chave in ("min_speakers", "max_speakers")
        if config.get(chave) is not None
    }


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
    print("ERRO: token do HuggingFace não encontrado.")
    print("Crie o arquivo .env na raiz do projeto (copie de .env.example) e preencha HUGGINGFACE_TOKEN.")
    print("Token: https://huggingface.co/settings/tokens")
    sys.exit(1)


def main(nome_base: str):
    import torch
    from pyannote.audio import Pipeline

    cfg = load_config()
    paths = audio_paths(nome_base)
    token = carregar_token()
    pipeline = Pipeline.from_pretrained(
        cfg["diarizacao"]["model"],
        token=token,
    )
    # pyannote roda em CPU por padrão; usar MPS (Apple Silicon) quando disponível
    # acelera ~3-4x sem perder qualidade (mesmo modelo, mesmo resultado).
    device_name = cfg["diarizacao"].get("device", "auto")
    if device_name == "auto":
        device = torch.device("mps" if torch.backends.mps.is_available() else "cpu")
    else:
        device = torch.device(device_name)
    pipeline.to(device)
    kwargs = preparar_kwargs_inferencia(cfg["diarizacao"])
    diarization = pipeline(str(paths["wav"]), **kwargs)
    resultado = normalizar_diarizacao(diarization)
    with open(paths["diarizacao_json"], "w", encoding="utf-8") as f:
        json.dump(resultado, f, ensure_ascii=False, indent=2)
    print(f"Diarização: {len(resultado)} segmentos → {paths['diarizacao_json']}")


if __name__ == "__main__":
    main(sys.argv[1])
