import os
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import limpar
from limpar import limpar_audios_antigos


def _criar_evento(raiz: Path, nome: str, idade_dias: float) -> Path:
    """Cria 99_material/<nome>/audio/<nome>.wav com mtime de idade_dias atrás."""
    evento = raiz / nome
    audio = evento / "audio"
    audio.mkdir(parents=True)
    wav = audio / f"{nome}.wav"
    wav.write_bytes(b"x")
    t = time.time() - idade_dias * 86400
    os.utime(wav, (t, t))
    return evento


def test_limpar_apaga_so_antigos():
    with tempfile.TemporaryDirectory() as tmp:
        velho = _criar_evento(Path(tmp), "2020_01_01_10_00_velho", 40)
        notas = velho / "notas"
        notas.mkdir()
        (notas / "2020_01_01_10_00_velho.md").write_text("notas")
        _criar_evento(Path(tmp), "2026_09_09_10_00_novo", 1)
        apagados = limpar_audios_antigos(tmp, dias=30)
        assert not (Path(tmp) / "2020_01_01_10_00_velho" / "audio").exists()
        assert (Path(tmp) / "2026_09_09_10_00_novo" / "audio" / "2026_09_09_10_00_novo.wav").exists()
        assert len(apagados) == 1


def test_limpar_mantem_transcricoes_e_notas():
    with tempfile.TemporaryDirectory() as tmp:
        evento = _criar_evento(Path(tmp), "2020_01_01_10_00_velho", 40)
        trans = evento / "transcricoes"
        notas = evento / "notas"
        trans.mkdir()
        notas.mkdir()
        (trans / "2020_01_01_10_00_velho.md").write_text("transcrição")
        (notas / "2020_01_01_10_00_velho.md").write_text("notas")
        limpar_audios_antigos(tmp, dias=30)
        # áudio apagado, transcrições e notas mantidas
        assert not (evento / "audio").exists()
        assert (trans / "2020_01_01_10_00_velho.md").exists()
        assert (notas / "2020_01_01_10_00_velho.md").exists()


def test_limpar_preserva_audio_antigo_sem_nota():
    with tempfile.TemporaryDirectory() as tmp:
        evento = _criar_evento(Path(tmp), "2020_01_01_10_00_sem_nota", 40)
        audio = evento / "audio" / "2020_01_01_10_00_sem_nota.wav"

        apagados = limpar_audios_antigos(tmp, dias=30)

        assert audio.exists()
        assert apagados == []


def test_limpar_remove_previews_locais_de_evento_com_audio_retido():
    with tempfile.TemporaryDirectory() as tmp:
        event = _criar_evento(Path(tmp), "2020_01_01_10_00_velho", 40)
        notes = event / "notas"
        notes.mkdir()
        (notes / f"{event.name}.md").write_text("notas")
        previews = event / "transcricoes" / "_tmp" / "revisao_falantes"
        previews.mkdir(parents=True)
        clip = previews / "SPEAKER_00.wav"
        clip.write_bytes(b"voice")

        limpar_audios_antigos(tmp, dias=30)

        assert not (event / "audio").exists()
        assert not clip.exists()
        assert not previews.exists()


def test_limpar_desvincula_preview_simbolico_sem_apagar_destino_externo():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        event = _criar_evento(root, "2020_01_01_10_00_velho", 40)
        notes = event / "notas"
        notes.mkdir()
        (notes / f"{event.name}.md").write_text("notas")
        temporary = event / "transcricoes" / "_tmp"
        temporary.mkdir(parents=True)
        external = root / "outside"
        external.mkdir()
        clip = external / "voice.wav"
        clip.write_bytes(b"private audio")
        (temporary / "revisao_falantes").symlink_to(
            external, target_is_directory=True
        )

        limpar_audios_antigos(tmp, dias=30)

        assert clip.read_bytes() == b"private audio"
        assert not (temporary / "revisao_falantes").exists()


def test_main_aplica_retencao_configurada_de_oito_dias(monkeypatch):
    with tempfile.TemporaryDirectory() as tmp:
        cfg = limpar.load_config()
        monkeypatch.setattr(
            limpar,
            "load_config",
            lambda: {
                **cfg,
                "caminhos": {**cfg["caminhos"], "material_dir": tmp},
            },
        )

        abaixo_do_limite = _criar_evento(Path(tmp), "2026_12_04_10_00_recente", 7.9)
        acima_do_limite = _criar_evento(Path(tmp), "2026_12_04_10_00_antigo", 8.1)
        for evento in (abaixo_do_limite, acima_do_limite):
            notas = evento / "notas"
            notas.mkdir()
            (notas / f"{evento.name}.md").write_text("notas")

        limpar.main()

        assert (abaixo_do_limite / "audio").exists()
        assert not (acima_do_limite / "audio").exists()
