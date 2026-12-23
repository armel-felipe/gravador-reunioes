import json
import os
import sys
import tempfile
import threading
import time
from contextlib import contextmanager
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

import limpar
from limpar import limpar_audios_antigos
from scripts.event_deletion import delete_event_folder
from scripts.processamento import create_job, save_job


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


def _criar_saidas_finais(evento: Path, *, transcricao: str = "transcrição", notas: str = "notas") -> None:
    transcricoes = evento / "transcricoes"
    notes_dir = evento / "notas"
    transcricoes.mkdir(parents=True, exist_ok=True)
    notes_dir.mkdir(parents=True, exist_ok=True)
    (transcricoes / f"{evento.name}.md").write_text(transcricao, encoding="utf-8")
    (notes_dir / f"{evento.name}.md").write_text(notas, encoding="utf-8")


def _criar_projeto(tmp_path: Path) -> tuple[Path, Path]:
    material = tmp_path / "99_material"
    material.mkdir()
    (tmp_path / "config.yaml").write_text(
        "caminhos:\n  material_dir: 99_material\n", encoding="utf-8"
    )
    return tmp_path, material


@contextmanager
def _replace_lock_after_acquire(lock_context, lock_path: Path):
    with lock_context as guard:
        held_path = lock_path.with_name(f"{lock_path.name}.held")
        lock_path.rename(held_path)
        lock_path.write_text("replacement", encoding="utf-8")
        try:
            yield guard
        finally:
            lock_path.unlink(missing_ok=True)
            held_path.rename(lock_path)


def _gravar_job(
    project_root: Path,
    event: str,
    *,
    job_id: str = "a" * 32,
    status: str = "completed",
    event_status: str | None = None,
) -> Path:
    jobs_dir = project_root / "99_material" / ".processamento" / "jobs"
    jobs_dir.mkdir(parents=True, exist_ok=True)
    path = jobs_dir / f"{job_id}.json"
    path.write_text(
        json.dumps(
            {
                "job_id": job_id,
                "events": [event],
                "status": status,
                "updated_at": "2026-12-23T10:00:00+00:00",
                "events_state": {
                    event: {
                        "status": event_status or status,
                        "completed_stages": ["alinhar", "notas"],
                        "updated_at": "2026-12-23T10:00:00+00:00",
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    return path


def test_limpar_apaga_so_antigos():
    with tempfile.TemporaryDirectory() as tmp:
        velho = _criar_evento(Path(tmp), "2020_01_01_10_00_velho", 40)
        _criar_saidas_finais(velho)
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


def test_limpar_preserva_previews_fora_da_pasta_audio():
    with tempfile.TemporaryDirectory() as tmp:
        event = _criar_evento(Path(tmp), "2020_01_01_10_00_velho", 40)
        _criar_saidas_finais(event)
        previews = event / "transcricoes" / "_tmp" / "revisao_falantes"
        previews.mkdir(parents=True)
        clip = previews / "SPEAKER_00.wav"
        clip.write_bytes(b"voice")

        limpar_audios_antigos(tmp, dias=30)

        assert not (event / "audio").exists()
        assert clip.exists()
        assert previews.exists()


def test_limpar_preserva_preview_simbolico_e_destino_externo():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        event = _criar_evento(root, "2020_01_01_10_00_velho", 40)
        _criar_saidas_finais(event)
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
        assert (temporary / "revisao_falantes").is_symlink()


@pytest.mark.parametrize("dias", [0, -1, True, 10000])
def test_executar_limpeza_rejeita_limite_invalido_sem_apagar_audio(
    tmp_path, dias
):
    project_root, material = _criar_projeto(tmp_path)
    event = _criar_evento(material, "2026_12_01_10_00_limite_invalido", 10)
    _criar_saidas_finais(event)

    with pytest.raises(ValueError):
        limpar.executar_limpeza_audios(
            str(material), dias, project_root=project_root
        )

    assert (event / "audio" / f"{event.name}.wav").is_file()


def test_main_aplica_retencao_configurada(monkeypatch):
    with tempfile.TemporaryDirectory() as tmp:
        project_root = Path(tmp)
        project_root, material = _criar_projeto(project_root)
        cfg = limpar.load_config()
        dias = cfg["limpeza"]["dias_retencao_audio"]
        monkeypatch.setattr(
            limpar,
            "load_config",
            lambda: {
                **cfg,
                "caminhos": {**cfg["caminhos"], "material_dir": str(material)},
            },
        )
        monkeypatch.setattr(limpar, "ROOT", project_root, raising=False)

        abaixo_do_limite = _criar_evento(material, "2026_12_04_10_00_recente", dias - 0.1)
        acima_do_limite = _criar_evento(material, "2026_12_04_10_00_antigo", dias + 0.1)
        for evento in (abaixo_do_limite, acima_do_limite):
            _criar_saidas_finais(evento)

        limpar.main()

        assert (abaixo_do_limite / "audio").exists()
        assert not (acima_do_limite / "audio").exists()


@pytest.mark.parametrize(
    ("transcricao", "notas", "expected_reason"),
    [
        ("", "notas prontas", "transcri"),
        ("transcrição diarizada", "", "notas"),
    ],
)
def test_executar_limpeza_preserva_audio_quando_saida_final_falta(
    tmp_path, transcricao, notas, expected_reason
):
    project_root, material = _criar_projeto(tmp_path)
    event = _criar_evento(material, "2026_12_01_10_00_incompleto", 10)
    _criar_saidas_finais(event, transcricao=transcricao, notas=notas)

    result = limpar.executar_limpeza_audios(
        str(material), 5, project_root=project_root
    )

    assert (event / "audio" / f"{event.name}.wav").is_file()
    assert result["removed_files"] == []
    assert len(result["ignored_events"]) == 1
    assert result["ignored_events"][0]["event"] == event.name
    assert expected_reason in result["ignored_events"][0]["reason"].lower()


def test_executar_limpeza_remove_audio_e_persiste_estado_sem_trocar_status(
    tmp_path,
):
    project_root, material = _criar_projeto(tmp_path)
    event = _criar_evento(material, "2026_12_01_10_00_processado", 10)
    _criar_saidas_finais(event)
    event_state_path = event / ".processamento" / "state.json"
    event_state_path.parent.mkdir(parents=True)
    event_state_path.write_text(
        json.dumps({"status": "completed", "completed_stages": ["alinhar", "notas"]}),
        encoding="utf-8",
    )
    job_path = _gravar_job(project_root, event.name)

    result = limpar.executar_limpeza_audios(
        str(material), 5, project_root=project_root
    )

    assert result["removed_events"] == [event.name]
    assert result["removed_files"] == [
        str(event / "audio" / f"{event.name}.wav")
    ]
    assert result["ignored_events"] == []
    assert not (event / "audio").exists()
    assert (event / "transcricoes" / f"{event.name}.md").read_text() == "transcrição"
    assert (event / "notas" / f"{event.name}.md").read_text() == "notas"
    event_state = json.loads(event_state_path.read_text(encoding="utf-8"))
    job = json.loads(job_path.read_text(encoding="utf-8"))
    retention = event_state["audio_retention"]
    assert retention["status"] == "removed"
    assert retention["days"] == 5
    assert retention["removed_at"]
    assert job["status"] == "completed"
    assert job["events_state"][event.name]["status"] == "completed"
    assert job["events_state"][event.name]["audio_retention"] == retention


@pytest.mark.parametrize("lock_kind", ["submission", "event"])
def test_retention_validates_lock_after_yield_before_deleting_audio(
    tmp_path, monkeypatch, lock_kind
):
    project_root, material = _criar_projeto(tmp_path)
    event = _criar_evento(material, "2026_12_01_10_00_retention_guard", 10)
    _criar_saidas_finais(event)
    event_state_path = event / ".processamento" / "state.json"
    event_state_path.parent.mkdir(parents=True)
    event_state_path.write_text(
        json.dumps({"status": "completed", "completed_stages": ["alinhar", "notas"]}),
        encoding="utf-8",
    )
    _gravar_job(project_root, event.name)

    if lock_kind == "submission":
        original_lock = limpar.submission_lock
        lock_path = material / ".processamento" / "submit.lock"
        lock_name = "submission_lock"
    else:
        original_lock = limpar.event_lock
        lock_path = event / ".processamento" / "worker.lock"
        lock_name = "event_lock"
    monkeypatch.setattr(
        limpar,
        lock_name,
        lambda *args, **kwargs: _replace_lock_after_acquire(
            original_lock(*args, **kwargs), lock_path
        ),
    )

    with pytest.raises(ValueError, match="identidade do lock"):
        limpar.executar_limpeza_audios(
            str(material), 5, project_root=project_root
        )

    assert (event / "audio" / f"{event.name}.wav").is_file()


@pytest.mark.parametrize(
    ("job_status", "event_status"),
    [
        ("running", "running"),
        ("queued", "queued"),
        ("completed", "awaiting_speaker_review"),
    ],
)
def test_executar_limpeza_preserva_evento_com_job_ativo(
    tmp_path, job_status, event_status
):
    project_root, material = _criar_projeto(tmp_path)
    event = _criar_evento(material, "2026_12_01_10_00_ativo", 10)
    _criar_saidas_finais(event)
    _gravar_job(
        project_root,
        event.name,
        status=job_status,
        event_status=event_status,
    )

    result = limpar.executar_limpeza_audios(
        str(material), 5, project_root=project_root
    )

    assert (event / "audio" / f"{event.name}.wav").is_file()
    assert result["removed_events"] == []
    assert result["ignored_events"][0]["event"] == event.name
    assert result["ignored_events"][0]["reason"]


@pytest.mark.parametrize("symlink_target", ["event", "audio"])
def test_executar_limpeza_nao_remove_audio_por_caminho_simbolico(
    tmp_path, symlink_target
):
    project_root, material = _criar_projeto(tmp_path)
    event_name = "2026_12_01_10_00_link"
    external = tmp_path / "outside"

    if symlink_target == "event":
        outside_event = _criar_evento(tmp_path / "outside-events", event_name, 10)
        _criar_saidas_finais(outside_event)
        (material / event_name).symlink_to(outside_event, target_is_directory=True)
        external_audio = outside_event / "audio" / f"{event_name}.wav"
    else:
        event = _criar_evento(material, event_name, 10)
        _criar_saidas_finais(event)
        external.mkdir()
        external_audio = external / f"{event_name}.wav"
        external_audio.write_bytes(b"private audio")
        os.utime(
            external_audio,
            (time.time() - 10 * 86400, time.time() - 10 * 86400),
        )
        (event / "audio" / f"{event.name}.wav").unlink()
        (event / "audio").rmdir()
        (event / "audio").symlink_to(external, target_is_directory=True)

    result = limpar.executar_limpeza_audios(
        str(material), 5, project_root=project_root
    )

    assert external_audio.is_file()
    assert result["removed_events"] == []
    assert result["ignored_events"][0]["event"] == event_name


def test_retention_serializes_delete_before_state_persistence(
    tmp_path, monkeypatch
):
    project_root, material = _criar_projeto(tmp_path)
    event = _criar_evento(material, "2026_12_01_10_00_race_retention", 10)
    _criar_saidas_finais(event)
    state_path = event / ".processamento" / "state.json"
    state_path.parent.mkdir()
    state_path.write_text(
        json.dumps({"status": "completed", "completed_stages": ["alinhar", "notas"]}),
        encoding="utf-8",
    )
    job = create_job(
        project_root,
        [event.name],
        participants_by_event={event.name: ["Participante"]},
    )
    job["status"] = "completed"
    job["events_state"][event.name]["status"] = "completed"
    save_job(project_root, job)

    state_write_entered = threading.Event()
    release_state_write = threading.Event()
    deletion_started = threading.Event()
    deletion_finished = threading.Event()
    original_atomic_write = limpar._atomic_write_json_at

    def pause_state_write(directory_fd, name, payload):
        if name == "state.json":
            state_write_entered.set()
            assert release_state_write.wait(timeout=3)
        return original_atomic_write(directory_fd, name, payload)

    monkeypatch.setattr(limpar, "_atomic_write_json_at", pause_state_write)

    def delete_event():
        deletion_started.set()
        result = delete_event_folder(project_root, event.name, "EXCLUIR")
        deletion_finished.set()
        return result

    with ThreadPoolExecutor(max_workers=2) as executor:
        cleanup = executor.submit(
            limpar.executar_limpeza_audios,
            str(material),
            5,
            project_root=project_root,
        )
        assert state_write_entered.wait(timeout=3)
        deletion = executor.submit(delete_event)
        assert deletion_started.wait(timeout=3)
        try:
            assert not deletion_finished.wait(timeout=0.2)
        finally:
            release_state_write.set()

        cleanup.result(timeout=3)
        assert deletion.result(timeout=3) == {
            "event": event.name,
            "status": "deleted",
        }

    assert not event.exists()
    saved = json.loads(
        (material / ".processamento" / "jobs" / f"{job['job_id']}.json")
        .read_text(encoding="utf-8")
    )
    assert saved["events_state"][event.name]["status"] == "deleted"
