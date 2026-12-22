import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import common


def test_audio_paths_inclui_relatorio_fusao(monkeypatch):
    nome_base = "2026_12_06_teste"
    monkeypatch.setattr(
        common,
        "load_config",
        lambda: {"caminhos": {"material_dir": "99_material"}},
    )
    paths = common.audio_paths(nome_base)
    assert paths["fusao_json"] == (
        Path("99_material") / nome_base / "transcricoes" / "_tmp"
        / f"{nome_base}_fusao.json"
    )
