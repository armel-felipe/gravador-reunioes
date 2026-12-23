import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

from scripts.processamento import (
    JobAlreadyRunning,
    create_job,
    event_lock,
    get_job_status,
    save_job,
)
import scripts.processamento as processamento_module
from scripts.job_status import list_recent_job_statuses

try:
    import event_deletion
except ModuleNotFoundError as error:
    if error.name != "event_deletion":
        raise
    event_deletion = None


def _delete_event_folder(*args, **kwargs):
    assert event_deletion is not None, "event deletion service is not implemented"
    return event_deletion.delete_event_folder(*args, **kwargs)


def _project_with_events(root: Path, events: list[str]) -> tuple[Path, Path]:
    material = root / "99_material"
    material.mkdir(parents=True)
    (root / "config.yaml").write_text(
        'caminhos:\n  material_dir: "99_material"\n', encoding="utf-8"
    )
    for event in events:
        audio = material / event / "audio"
        audio.mkdir(parents=True)
        (audio / f"{event}.wav").write_bytes(b"fixture")
    return root, material


def _job_for_events(project_root: Path, events: list[str], status="completed"):
    job = create_job(
        project_root,
        events,
        participants_by_event={event: ["Participante"] for event in events},
    )
    job["status"] = status
    for state in job["events_state"].values():
        state["status"] = status
    save_job(project_root, job)
    return job


@pytest.mark.parametrize(
    "confirmation", [None, 123, [], "", "excluir", "EXCLUIR ", " EXCLUIR"]
)
def test_delete_event_requires_exact_confirmation(tmp_path, confirmation):
    event = "2026_12_20_10_00_confirmacao"
    project_root, material = _project_with_events(tmp_path, [event])

    with pytest.raises(ValueError, match="confirmação"):
        _delete_event_folder(project_root, event, confirmation)

    assert (material / event).is_dir()


def test_delete_pending_event_folder(tmp_path):
    event = "2026_12_20_10_00_pendente"
    project_root, material = _project_with_events(tmp_path, [event])

    result = _delete_event_folder(project_root, event, "EXCLUIR")

    assert result == {"event": event, "status": "deleted"}
    assert not (material / event).exists()


def test_delete_one_event_preserves_multi_event_job_history_and_sibling(tmp_path):
    event = "2026_12_20_10_00_remover"
    sibling = "2026_12_20_11_00_preservar"
    project_root, material = _project_with_events(tmp_path, [event, sibling])
    job = _job_for_events(project_root, [event, sibling])

    result = _delete_event_folder(project_root, event, "EXCLUIR")

    assert result == {"event": event, "status": "deleted"}
    assert not (material / event).exists()
    assert (material / sibling / "audio" / f"{sibling}.wav").is_file()
    saved = get_job_status(project_root, job["job_id"])
    assert saved["events"] == [event, sibling]
    assert saved["events_state"][event]["status"] == "deleted"
    assert saved["events_state"][sibling]["status"] == "completed"
    listed = list_recent_job_statuses(project_root, limit=None)["jobs"]
    assert len(listed) == 1
    assert listed[0]["events"] == [sibling]


@pytest.mark.parametrize(
    ("job_status", "event_status"),
    [
        ("queued", "queued"),
        ("running", "running"),
        ("awaiting_speaker_review", "awaiting_speaker_review"),
        ("completed", "awaiting_speaker_review"),
    ],
)
def test_delete_event_blocks_active_or_review_job(
    tmp_path, job_status, event_status
):
    event = "2026_12_20_10_00_ativo"
    project_root, material = _project_with_events(tmp_path, [event])
    job = _job_for_events(project_root, [event], status=job_status)
    job["events_state"][event]["status"] = event_status
    save_job(project_root, job)

    with pytest.raises(JobAlreadyRunning):
        _delete_event_folder(project_root, event, "EXCLUIR")

    assert (material / event / "audio" / f"{event}.wav").is_file()


def test_delete_event_blocks_worker_lock(tmp_path):
    event = "2026_12_20_10_00_worker_lock"
    project_root, material = _project_with_events(tmp_path, [event])

    with event_lock(project_root, event):
        with pytest.raises(JobAlreadyRunning):
            _delete_event_folder(project_root, event, "EXCLUIR")

    assert (material / event / "audio" / f"{event}.wav").is_file()


def test_delete_event_rejects_event_symlink_and_preserves_target(tmp_path):
    event = "2026_12_20_10_00_symlink"
    project_root, material = _project_with_events(tmp_path, [])
    external = tmp_path / "outside" / event
    (external / "audio").mkdir(parents=True)
    wav = external / "audio" / f"{event}.wav"
    wav.write_bytes(b"outside")
    (material / event).symlink_to(external, target_is_directory=True)

    with pytest.raises(ValueError):
        _delete_event_folder(project_root, event, "EXCLUIR")

    assert wav.read_bytes() == b"outside"
    assert not (material / ".processamento").exists()
    assert (material / event).is_symlink()


def test_delete_event_rejects_invalid_name_and_missing_event(tmp_path):
    project_root, material = _project_with_events(
        tmp_path, ["2026_12_20_10_00_existe"]
    )

    with pytest.raises(ValueError):
        _delete_event_folder(project_root, "../outside", "EXCLUIR")
    with pytest.raises(FileNotFoundError):
        _delete_event_folder(project_root, "2026_12_20_11_00_missing", "EXCLUIR")

    assert (material / "2026_12_20_10_00_existe").is_dir()


def test_delete_event_rejects_symlinked_material_root(tmp_path):
    event = "2026_12_20_10_00_material_link"
    project_root = tmp_path / "project"
    project_root.mkdir()
    external_material = tmp_path / "outside-material"
    (external_material / event / "audio").mkdir(parents=True)
    wav = external_material / event / "audio" / f"{event}.wav"
    wav.write_bytes(b"outside")
    (project_root / "linked-material").symlink_to(
        external_material, target_is_directory=True
    )
    (project_root / "config.yaml").write_text(
        "caminhos:\n  material_dir: linked-material\n", encoding="utf-8"
    )

    with pytest.raises(ValueError):
        _delete_event_folder(project_root, event, "EXCLUIR")

    assert wav.read_bytes() == b"outside"
    assert not (external_material / ".processamento").exists()


def test_delete_event_rejects_symlinked_material_control_directory(tmp_path):
    event = "2026_12_20_10_00_control_link"
    project_root, material = _project_with_events(tmp_path, [event])
    outside_control = tmp_path / "outside-control"
    outside_control.mkdir()
    sentinel = outside_control / "preservar.txt"
    sentinel.write_text("preservar", encoding="utf-8")
    (material / ".processamento").symlink_to(
        outside_control, target_is_directory=True
    )

    with pytest.raises(ValueError):
        _delete_event_folder(project_root, event, "EXCLUIR")

    assert sentinel.read_text(encoding="utf-8") == "preservar"
    assert not (outside_control / "submit.lock").exists()
    assert (material / event).is_dir()


def test_delete_event_rejects_symlinked_event_control_directory(tmp_path):
    event = "2026_12_20_10_00_event_control_link"
    project_root, material = _project_with_events(tmp_path, [event])
    outside_control = tmp_path / "outside-event-control"
    outside_control.mkdir()
    sentinel = outside_control / "preservar.txt"
    sentinel.write_text("preservar", encoding="utf-8")
    (material / event / ".processamento").symlink_to(
        outside_control, target_is_directory=True
    )

    with pytest.raises(ValueError):
        _delete_event_folder(project_root, event, "EXCLUIR")

    assert sentinel.read_text(encoding="utf-8") == "preservar"
    assert not (outside_control / "worker.lock").exists()
    assert (material / event).is_dir()


@pytest.mark.parametrize("lock_kind", ["submission", "worker"])
def test_delete_event_rejects_symlinked_lock_file(tmp_path, lock_kind):
    event = f"2026_12_20_10_00_{lock_kind}_lock_link"
    project_root, material = _project_with_events(tmp_path, [event])
    outside_lock = tmp_path / f"outside-{lock_kind}-lock"
    outside_lock.write_text("preservar", encoding="utf-8")
    if lock_kind == "submission":
        lock_path = material / ".processamento" / "submit.lock"
        lock_path.parent.mkdir(parents=True)
    else:
        lock_path = material / event / ".processamento" / "worker.lock"
        lock_path.parent.mkdir(parents=True)
    lock_path.symlink_to(outside_lock)

    with pytest.raises(ValueError):
        _delete_event_folder(project_root, event, "EXCLUIR")

    assert outside_lock.read_text(encoding="utf-8") == "preservar"
    assert (material / event).is_dir()


@pytest.mark.parametrize("target_name", [".processamento", "pasta-generica"])
def test_delete_event_rejects_control_or_non_event_directory(tmp_path, target_name):
    project_root, material = _project_with_events(
        tmp_path, ["2026_12_20_10_00_evento_valido"]
    )
    target_dir = material / target_name
    target_dir.mkdir()
    sentinel = target_dir / "preservar.txt"
    sentinel.write_text("preservar", encoding="utf-8")

    with pytest.raises(ValueError):
        _delete_event_folder(project_root, target_name, "EXCLUIR")

    assert sentinel.read_text(encoding="utf-8") == "preservar"
    assert not (target_dir / ".processamento").exists()


def test_delete_lock_guard_detects_replacement_before_removal(
    tmp_path, monkeypatch
):
    event = "2026_12_20_10_00_lock_guard_revalidation"
    project_root, material = _project_with_events(tmp_path, [event])
    lock_path = material / ".processamento" / "submit.lock"
    original_check = event_deletion._assert_event_is_inactive
    held_path = lock_path.with_name("submit.lock.held")

    def replace_lock_after_inactivity_check(root, event_name):
        original_check(root, event_name)
        lock_path.rename(held_path)
        lock_path.write_text("replacement", encoding="utf-8")

    monkeypatch.setattr(
        event_deletion,
        "_assert_event_is_inactive",
        replace_lock_after_inactivity_check,
    )
    try:
        with pytest.raises(ValueError, match="lock"):
            _delete_event_folder(project_root, event, "EXCLUIR")
    finally:
        lock_path.unlink(missing_ok=True)
        if held_path.exists():
            held_path.rename(lock_path)

    assert (material / event).is_dir()


def test_delete_does_not_remove_real_directory_moved_into_event_name(
    tmp_path, monkeypatch
):
    event = "2026_12_20_10_00_locked_event"
    sibling = "2026_12_20_10_01_sibling_event"
    project_root, material = _project_with_events(tmp_path, [event, sibling])
    sibling_audio = material / sibling / "audio" / f"{sibling}.wav"
    original = material / event
    held = material / f"{event}.held"
    sibling_path = material / sibling
    original_assert_current = processamento_module._LockGuard.assert_current
    event_checks = []

    def replace_event_after_guard_validation(guard):
        original_assert_current(guard)
        if guard.event_name == event:
            event_checks.append(True)
            if len(event_checks) == 2:
                original.rename(held)
                sibling_path.rename(original)

    monkeypatch.setattr(
        processamento_module._LockGuard,
        "assert_current",
        replace_event_after_guard_validation,
    )
    try:
        with pytest.raises(ValueError, match="identidade|evento|lock"):
            _delete_event_folder(project_root, event, "EXCLUIR")
    finally:
        if original.exists() and not sibling_path.exists():
            original.rename(sibling_path)
        if held.exists() and not original.exists():
            held.rename(original)

    assert sibling_audio.is_file()
    assert original.is_dir()
