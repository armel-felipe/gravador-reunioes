"""Apaga áudios com mais de N dias, mantendo transcrições e notas. Uso: python 05_limpar.py"""
import sys
import shutil
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from common import load_config


def _inside(path: Path, root: Path) -> bool:
    try:
        Path(path).resolve().relative_to(Path(root).resolve())
        return True
    except ValueError:
        return False


def _remover_previews(evento: Path) -> None:
    review_dir = evento / "transcricoes" / "_tmp" / "revisao_falantes"
    if review_dir.is_symlink():
        review_dir.unlink()
        return
    if review_dir.exists():
        if not _inside(review_dir, evento):
            return
        shutil.rmtree(review_dir)


def limpar_audios_antigos(material_dir: str, dias: int) -> list:
    """Apaga a pasta audio/ de cada evento (99_material/<evento>/audio) cujo wav
    tenha data de modificação > dias. Mantém transcrições e notas do evento.
    Retorna os caminhos apagados."""
    limite = datetime.now() - timedelta(days=dias)
    apagados = []
    raiz = Path(material_dir)
    raiz_resolvida = raiz.resolve()
    for evento in raiz.iterdir():
        if not evento.is_dir():
            continue
        if not _inside(evento, raiz_resolvida):
            continue
        audio_dir = evento / "audio"
        if not (evento / "notas" / f"{evento.name}.md").exists():
            continue
        if not audio_dir.exists():
            _remover_previews(evento)
            continue
        if not _inside(audio_dir, evento):
            continue
        wavs = list(audio_dir.glob("*.wav"))
        if not wavs:
            if not any(audio_dir.iterdir()):
                _remover_previews(evento)
            continue
        # Usa o wav mais recente do evento como referência de idade
        mais_recente = max(wavs, key=lambda p: p.stat().st_mtime)
        if datetime.fromtimestamp(mais_recente.stat().st_mtime) < limite:
            for p in audio_dir.rglob("*"):
                if p.is_file():
                    p.unlink()
                    apagados.append(str(p))
            # remove diretórios vazios do áudio
            for d in sorted(audio_dir.rglob("*"), reverse=True):
                if d.is_dir() and not any(d.iterdir()):
                    d.rmdir()
            if audio_dir.exists() and not any(audio_dir.iterdir()):
                audio_dir.rmdir()
            _remover_previews(evento)
    return apagados


def main():
    cfg = load_config()
    apagados = limpar_audios_antigos(cfg["caminhos"]["material_dir"], cfg["limpeza"]["dias_retencao_audio"])
    for a in apagados:
        print(f"Apagado: {a}")
    print(f"Total: {len(apagados)}")


if __name__ == "__main__":
    main()
