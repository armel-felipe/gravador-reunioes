"""Cruza transcrição com diarização. Uso: python 03_alinhar.py <nome_base>"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from alinhar import alinhar_falas, rotulo_exibicao
from common import audio_paths, ler_mapa_voz
from revisao_falantes import carregar_mapa_confirmado


def main(nome_base: str):
    paths = audio_paths(nome_base)
    with open(paths["transcricao_json"], encoding="utf-8") as f:
        transcricao = json.load(f)
    # Usa a diarização fundida (por similaridade de voz) se existir
    diarizacao_path = paths["diarizacao_fundida_json"]
    if not diarizacao_path.exists():
        diarizacao_path = paths["diarizacao_json"]
    with open(diarizacao_path, encoding="utf-8") as f:
        diarizacao = json.load(f)
    mapa = ler_mapa_voz(paths["mapa_voz_json"])
    review_path = paths.get("speaker_review_json")
    if review_path is None or not review_path.is_file():
        raise RuntimeError("é necessária uma revisão confirmada dos falantes")
    confirmed_map = carregar_mapa_confirmado(
        review_path,
        {segment["speaker"] for segment in diarizacao},
        source_diarization_path=diarizacao_path,
    )
    falas = alinhar_falas(transcricao, diarizacao)
    linhas = []
    for f in falas:
        t = f"{int(f['start']//3600):02d}:{int(f['start']%3600//60):02d}:{int(f['start']%60):02d}"
        rotulo = rotulo_exibicao(f["speaker"], mapa, confirmed_map)
        linhas.append(f"**[{t}] {rotulo}:** {f['text']}")
    paths["transcricao_md"].parent.mkdir(parents=True, exist_ok=True)
    with open(paths["transcricao_md"], "w", encoding="utf-8") as f:
        f.write(f"# Transcrição — {nome_base}\n\n" + "\n\n".join(linhas) + "\n")
    print(f"Transcrição diarizada → {paths['transcricao_md']}")


if __name__ == "__main__":
    main(sys.argv[1])
