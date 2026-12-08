"""Create the local review package before transcript alignment."""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from common import audio_paths, ler_mapa_voz
from revisao_falantes import aplicar_sugestao_microfone, montar_revisao_falantes


def main(event: str, participants: list[str]) -> dict:
    paths = audio_paths(event)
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
    args = parser.parse_args()
    participants = json.loads(args.participants_json)
    result = main(args.event, participants)
    print(json.dumps({"status": result["status"], "speakers": len(result["speakers"])}))
