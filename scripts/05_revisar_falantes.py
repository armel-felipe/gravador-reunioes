"""Create the local review package before transcript alignment."""

import argparse
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from common import audio_paths, ler_mapa_voz
from processamento import validate_event_name
from revisao_falantes import aplicar_sugestao_microfone, montar_revisao_falantes


def main(event: str, participants: list[str], job_id: str = None) -> dict:
    validate_event_name(event)
    paths = audio_paths(event)
    event_root = Path(paths["evento"])
    material_root = event_root.parent.resolve()
    resolved_event = event_root.resolve()
    temporary_root = paths["speaker_review_dir"].parent
    if not resolved_event.is_relative_to(material_root):
        raise ValueError("diretório do evento fora da pasta de material")
    if not temporary_root.resolve().is_relative_to(resolved_event):
        raise ValueError("diretório de revisão fora do evento")
    diarizacao_path = paths["diarizacao_fundida_json"]
    if not diarizacao_path.is_file():
        diarizacao_path = paths["diarizacao_json"]
    diarizacao = json.loads(diarizacao_path.read_text(encoding="utf-8"))
    fusao = {}
    if paths["fusao_json"].is_file():
        fusao = json.loads(paths["fusao_json"].read_text(encoding="utf-8"))
    manifest = montar_revisao_falantes(
        event,
        participants,
        diarizacao,
        fusao,
        paths["wav"],
        paths["speaker_review_dir"].parent,
    )
    manifest["job_id"] = job_id
    manifest["source_diarization_sha256"] = hashlib.sha256(
        diarizacao_path.read_bytes()
    ).hexdigest()
    manifest = aplicar_sugestao_microfone(
        manifest,
        ler_mapa_voz(paths["mapa_voz_json"]),
    )
    paths["speaker_review_json"].parent.mkdir(parents=True, exist_ok=True)
    paths["speaker_review_json"].write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Gera trechos para revisar os falantes.")
    parser.add_argument("event")
    parser.add_argument("--participants-json", required=True)
    parser.add_argument("--job-id")
    args = parser.parse_args()
    participants = json.loads(args.participants_json)
    result = main(args.event, participants, job_id=args.job_id)
    print(json.dumps({"status": result["status"], "speakers": len(result["speakers"])}))
