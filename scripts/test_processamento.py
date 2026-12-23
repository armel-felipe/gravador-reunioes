import json
import hashlib
import os
import shlex
import sys
import subprocess
import threading
import time
import shutil
from contextlib import contextmanager
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

from processamento import (
    JobAlreadyRunning,
    _append_event_log,
    create_job,
    event_lock,
    get_job_status,
    launch_job,
    run_job,
    stage_output_path,
    save_job,
    submission_lock,
    validate_event_name,
    validate_stage_output,
)
import processamento as processamento_module
from job_status import effective_job_status, list_recent_job_statuses
from event_deletion import delete_event_folder
import importlib.util

CLI_SPEC = importlib.util.spec_from_file_location(
    "processar_cli", Path(__file__).with_name("07_processar.py")
)
processar_cli = importlib.util.module_from_spec(CLI_SPEC)
CLI_SPEC.loader.exec_module(processar_cli)


def project_with_event(tmp_path, name="2026_10_21_09_00_reuniao"):
    (tmp_path / "config.yaml").write_text(
        'caminhos:\n  material_dir: "99_material"\n',
        encoding="utf-8",
    )
    audio_dir = tmp_path / "99_material" / name / "audio"
    audio_dir.mkdir(parents=True)
    (audio_dir / f"{name}.wav").write_bytes(b"fixture")
    return tmp_path


def _create_job(project_root, events, model_override=None):
    return create_job(
        project_root,
        events,
        participants_by_event={event: ["Participante"] for event in events},
        model_override=model_override,
    )


@contextmanager
def _replace_lock_after_acquire(lock_context, lock_path):
    with lock_context as guard:
        held_path = lock_path.with_name(f"{lock_path.name}.held")
        lock_path.rename(held_path)
        lock_path.write_text("replacement", encoding="utf-8")
        try:
            yield guard
        finally:
            lock_path.unlink(missing_ok=True)
            held_path.rename(lock_path)


def _write_review(project_root, event, job, status, speaker_ids, confirmed_map=None):
    path = stage_output_path(project_root, event, "revisar_falantes")
    diarization_path = stage_output_path(project_root, event, "fundir")
    manifest = {
        "status": status,
        "job_id": job["job_id"],
        "participants": job["participants_by_event"][event],
        "source_diarization_sha256": hashlib.sha256(
            diarization_path.read_bytes()
        ).hexdigest(),
        "speakers": [{"speaker": speaker} for speaker in speaker_ids],
        "confirmed_map": confirmed_map,
    }
    path.write_text(json.dumps(manifest), encoding="utf-8")
    return path


def _write_fusion_audit(project_root, event):
    audit = stage_output_path(project_root, event, "fundir").with_name(
        f"{event}_fusao.json"
    )
    audit.write_text('{"schema_version":2,"candidatos":[]}', encoding="utf-8")
    return audit


def test_create_job_persists_snapshot_and_model_override(tmp_path):
    project_with_event(tmp_path)
    job = _create_job(
        tmp_path,
        ["2026_10_21_09_00_reuniao"],
        "gemma-4-26b-a4b-it-q4_k_m",
    )

    saved = json.loads(
        (tmp_path / "99_material/.processamento/jobs" / f"{job['job_id']}.json")
        .read_text(encoding="utf-8")
    )
    assert saved["events"] == ["2026_10_21_09_00_reuniao"]
    assert saved["model_override"] == "gemma-4-26b-a4b-it-q4_k_m"
    assert saved["status"] == "queued"
    assert saved["events_state"]["2026_10_21_09_00_reuniao"]["status"] == "queued"


def test_create_job_persists_participants_per_event(tmp_path):
    event = "2026_12_07_reuniao"
    project_with_event(tmp_path, event)

    job = create_job(
        tmp_path,
        [event],
        participants_by_event={event: ["Ana", "Bruno"]},
    )

    assert job["participants_by_event"] == {event: ["Ana", "Bruno"]}
    assert job["events_state"][event]["participants"] == ["Ana", "Bruno"]


@pytest.mark.parametrize(
    "participants",
    [[], [""], [" Ana", "Ana"], ["Ana", 3]],
)
def test_create_job_rejeita_roster_vazio_ou_invalido(tmp_path, participants):
    event = "2026_12_07_reuniao"
    project_with_event(tmp_path, event)

    with pytest.raises(ValueError):
        create_job(
            tmp_path,
            [event],
            participants_by_event={event: participants},
        )


@pytest.mark.parametrize("name", ["../outside", "nested/event", "", ".", ".."])
def test_event_names_cannot_escape_material_root(name):
    with pytest.raises(ValueError):
        validate_event_name(name)


def test_create_job_rejects_empty_event_list(tmp_path):
    project_with_event(tmp_path)
    with pytest.raises(ValueError):
        _create_job(tmp_path, [])


def test_get_job_status_reads_manifest_without_side_effects(tmp_path):
    project_with_event(tmp_path)
    job = _create_job(tmp_path, ["2026_10_21_09_00_reuniao"])
    manifest_path = tmp_path / "99_material/.processamento/jobs" / f"{job['job_id']}.json"
    before = manifest_path.read_bytes()

    result = get_job_status(tmp_path, job["job_id"])

    assert result["job_id"] == job["job_id"]
    assert manifest_path.read_bytes() == before


def test_list_recent_job_statuses_reconciles_workers_and_isolates_bad_manifests(
    tmp_path,
):
    project_with_event(tmp_path)
    active = _create_job(tmp_path, ["2026_10_21_09_00_reuniao"])
    active["status"] = "running"
    active["launch_label"] = "com.example.active"
    save_job(tmp_path, active)
    (tmp_path / "99_material/.processamento/jobs/bad.json").write_text(
        "{incompleto", encoding="utf-8"
    )
    (tmp_path / "99_material/.processamento/jobs/partial.json").write_text(
        json.dumps({"status": "queued"}), encoding="utf-8"
    )

    class MissingLaunchd:
        returncode = 1

    def fake_runner(*_args, **_kwargs):
        return MissingLaunchd()

    result = list_recent_job_statuses(tmp_path, command_runner=fake_runner)

    assert len(result["jobs"]) == 1
    assert result["jobs"][0]["job_id"] == active["job_id"]
    assert result["jobs"][0]["status"] == "interrupted"
    assert len(result["warnings"]) == 2
    assert any("bad.json" in warning for warning in result["warnings"])
    assert any("partial.json" in warning for warning in result["warnings"])


def test_list_recent_job_statuses_prioritizes_active_jobs_and_limits_to_twenty(
    tmp_path,
):
    project_with_event(tmp_path)
    jobs_dir = tmp_path / "99_material/.processamento/jobs"
    for index in range(21):
        job = _create_job(tmp_path, [f"2026_10_21_09_00_reuniao"])
        (jobs_dir / f"{job['job_id']}.json").unlink()
        job["job_id"] = f"{index:032x}"
        job["status"] = "completed"
        job["created_at"] = f"2026-10-21T00:{index:02d}:00+00:00"
        jobs_dir.joinpath(f"{job['job_id']}.json").write_text(
            json.dumps(job), encoding="utf-8"
        )
    active = _create_job(tmp_path, ["2026_10_21_09_00_reuniao"])
    (jobs_dir / f"{active['job_id']}.json").unlink()
    active["status"] = "queued"
    active["created_at"] = "2020-01-01T00:00:00+00:00"
    jobs_dir.joinpath(f"{active['job_id']}.json").write_text(
        json.dumps(active), encoding="utf-8"
    )

    result = list_recent_job_statuses(
        tmp_path,
        command_runner=lambda *_args, **_kwargs: type(
            "Result", (), {"returncode": 0}
        )(),
    )

    assert len(result["jobs"]) == 20
    assert result["jobs"][0]["job_id"] == active["job_id"]
    assert all(job["status"] != "queued" for job in result["jobs"][1:])


def test_effective_job_status_leaves_terminal_job_unchanged(tmp_path):
    project_with_event(tmp_path)
    job = _create_job(tmp_path, ["2026_10_21_09_00_reuniao"])
    job["status"] = "completed"
    job["launch_label"] = "com.example.completed"

    def unexpected_runner(*_args, **_kwargs):
        raise AssertionError("launchctl não deve ser consultado para job concluído")

    assert effective_job_status(
        tmp_path, job, command_runner=unexpected_runner
    ) == job


def test_effective_job_status_degrades_when_launchctl_times_out(tmp_path):
    project_with_event(tmp_path)
    job = _create_job(tmp_path, ["2026_10_21_09_00_reuniao"])
    job["status"] = "running"
    job["launch_label"] = "com.example.running"

    def timed_out_runner(*_args, **_kwargs):
        raise subprocess.TimeoutExpired("launchctl", 2)

    result = effective_job_status(
        tmp_path, job, command_runner=timed_out_runner
    )

    assert result["status"] == "running"
    assert "não foi possível verificar" in result["status_note"]


def test_list_recent_job_statuses_rejects_jobs_root_outside_material(tmp_path):
    project_with_event(tmp_path)
    jobs_dir = tmp_path / "99_material/.processamento/jobs"
    outside = tmp_path / "outside-jobs"
    outside.mkdir()
    outside_job = _create_job(tmp_path, ["2026_10_21_09_00_reuniao"])
    (jobs_dir / f"{outside_job['job_id']}.json").unlink()
    (outside / f"{outside_job['job_id']}.json").write_text(
        json.dumps(outside_job), encoding="utf-8"
    )
    jobs_dir.rmdir()
    jobs_dir.symlink_to(outside, target_is_directory=True)

    result = list_recent_job_statuses(tmp_path)

    assert result["jobs"] == []
    assert any("link simbólico" in warning for warning in result["warnings"])


def test_list_recent_marks_deleted_event_and_persists_manifest(tmp_path):
    event = "2026_10_21_09_00_reuniao"
    project_with_event(tmp_path, event)
    job = _create_job(tmp_path, [event])
    job["status"] = "completed"
    job["events_state"][event]["status"] = "completed"
    save_job(tmp_path, job)
    shutil.rmtree(tmp_path / "99_material" / event)

    result = list_recent_job_statuses(tmp_path)

    assert result["jobs"] == []
    saved_job = get_job_status(tmp_path, job["job_id"])
    assert saved_job["status"] == "deleted"
    assert saved_job["events_state"][event]["status"] == "deleted"
    manifest_path = tmp_path / "99_material/.processamento/jobs" / f"{job['job_id']}.json"
    persisted = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert persisted["status"] == "deleted"
    assert persisted["events_state"][event]["status"] == "deleted"


def test_list_recent_does_not_mark_active_event_deleted(tmp_path):
    event = "2026_10_21_09_00_reuniao"
    project_with_event(tmp_path, event)
    job = _create_job(tmp_path, [event])
    job["status"] = "running"
    job["events_state"][event]["status"] = "running"
    save_job(tmp_path, job)
    shutil.rmtree(tmp_path / "99_material" / event)

    result = list_recent_job_statuses(tmp_path)

    assert result["jobs"][0]["status"] == "running"
    assert result["jobs"][0]["events_state"][event]["status"] == "running"


def test_list_recent_marks_only_removed_event_deleted_in_multi_event_job(tmp_path):
    first = "2026_10_21_09_00_reuniao"
    second = "2026_10_22_09_00_reuniao"
    project_with_event(tmp_path, first)
    second_audio = tmp_path / "99_material" / second / "audio"
    second_audio.mkdir(parents=True)
    (second_audio / f"{second}.wav").write_bytes(b"fixture")
    job = _create_job(tmp_path, [first, second])
    job["status"] = "completed"
    for event in (first, second):
        job["events_state"][event]["status"] = "completed"
    save_job(tmp_path, job)
    shutil.rmtree(tmp_path / "99_material" / first)

    result = list_recent_job_statuses(tmp_path)

    listed = result["jobs"][0]
    assert listed["status"] == "completed"
    assert listed["events"] == [second]
    assert first not in listed["events_state"]
    assert listed["events_state"][second]["status"] == "completed"
    persisted = json.loads(
        (tmp_path / "99_material/.processamento/jobs" / f"{job['job_id']}.json")
        .read_text(encoding="utf-8")
    )
    assert persisted["status"] == "completed"
    assert persisted["events_state"][first]["status"] == "deleted"


def test_list_recent_omits_deleted_event_from_current_view_and_preserves_history(
    tmp_path,
):
    first = "2026_12_20_10_00_excluir"
    sibling = "2026_12_20_11_00_preservar"
    project_with_event(tmp_path, first)
    (tmp_path / "99_material" / sibling / "audio").mkdir(parents=True)
    (tmp_path / "99_material" / sibling / "audio" / f"{sibling}.wav").write_bytes(
        b"fixture"
    )
    job = _create_job(tmp_path, [first, sibling])
    job["status"] = "completed"
    for state in job["events_state"].values():
        state["status"] = "completed"
    save_job(tmp_path, job)
    shutil.rmtree(tmp_path / "99_material" / first)

    listed = list_recent_job_statuses(tmp_path, limit=None)

    assert len(listed["jobs"]) == 1
    assert listed["jobs"][0]["events"] == [sibling]
    assert list(listed["jobs"][0]["events_state"]) == [sibling]
    assert list(listed["jobs"][0]["participants_by_event"]) == [sibling]
    saved = get_job_status(tmp_path, job["job_id"])
    assert saved["events"] == [first, sibling]
    assert saved["events_state"][first]["status"] == "deleted"
    assert saved["events_state"][sibling]["status"] == "completed"


def test_launch_rejects_missing_event_after_job_creation(tmp_path):
    event = "2026_12_20_10_00_removed_before_launch"
    project_with_event(tmp_path, event)
    job = _create_job(tmp_path, [event])
    shutil.rmtree(tmp_path / "99_material" / event)
    submitted = []

    def fake_runner(command, **_kwargs):
        submitted.append(command)
        return subprocess.CompletedProcess(command, 0, "", "")

    with pytest.raises(ValueError, match="evento sem áudio"):
        launch_job(tmp_path, job["job_id"], command_runner=fake_runner)

    assert submitted == []
    rejected = get_job_status(tmp_path, job["job_id"])
    assert rejected["status"] == "rejected"
    assert event in rejected["error"]


def test_resume_batch_skips_deleted_event_and_worker_preserves_tombstone(tmp_path):
    deleted_event = "2026_12_20_10_00_deleted_batch_event"
    failed_event = "2026_12_20_10_01_failed_batch_event"
    project_with_event(tmp_path, deleted_event)
    failed_audio = tmp_path / "99_material" / failed_event / "audio"
    failed_audio.mkdir(parents=True)
    (failed_audio / f"{failed_event}.wav").write_bytes(b"failed event audio")
    job = _create_job(tmp_path, [deleted_event, failed_event])
    job["status"] = "completed_with_errors"
    job["events_state"][deleted_event]["status"] = "completed"
    job["events_state"][failed_event]["status"] = "failed"
    save_job(tmp_path, job)

    delete_event_folder(tmp_path, deleted_event, "EXCLUIR")
    launch_commands = []
    resume_code = processar_cli.main(
        ["resume", "--job-id", job["job_id"]],
        project_root=tmp_path,
        command_runner=lambda command, **kwargs: (
            launch_commands.append(command)
            or subprocess.CompletedProcess(command, 0, "", "")
        ),
    )

    assert resume_code == 0
    assert len(launch_commands) == 1
    resumed = get_job_status(tmp_path, job["job_id"])
    assert resumed["status"] == "queued"
    assert resumed["events_state"][deleted_event]["status"] == "deleted"

    stage_commands = []

    def fail_one_stage(command, **_kwargs):
        stage_commands.append(command)
        return subprocess.CompletedProcess(command, 1, "", "falha controlada")

    completed = run_job(tmp_path, job["job_id"], command_runner=fail_one_stage)

    assert completed["events_state"][deleted_event]["status"] == "deleted"
    assert completed["events_state"][failed_event]["status"] == "failed"
    assert len(stage_commands) == 1
    assert stage_commands[0][-1] == failed_event
    assert not (tmp_path / "99_material" / deleted_event).exists()


def test_resume_batch_skips_completed_event_after_audio_retention(tmp_path):
    retained_event = "2026_12_20_10_00_retained_batch_event"
    failed_event = "2026_12_20_10_01_failed_after_retention"
    project_with_event(tmp_path, retained_event)
    failed_audio = tmp_path / "99_material" / failed_event / "audio"
    failed_audio.mkdir(parents=True)
    (failed_audio / f"{failed_event}.wav").write_bytes(b"failed event audio")
    for stage in ("alinhar", "notas"):
        output = stage_output_path(tmp_path, retained_event, stage)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text("# saída válida\n", encoding="utf-8")
    wav = tmp_path / "99_material" / retained_event / "audio" / f"{retained_event}.wav"
    old_timestamp = time.time() - 10 * 86400
    os.utime(wav, (old_timestamp, old_timestamp))

    job = _create_job(tmp_path, [retained_event, failed_event])
    job["status"] = "completed_with_errors"
    job["events_state"][retained_event]["status"] = "completed"
    job["events_state"][failed_event]["status"] = "failed"
    save_job(tmp_path, job)
    from limpar import executar_limpeza_audios

    retention = executar_limpeza_audios(
        str(tmp_path / "99_material"), 5, project_root=tmp_path
    )
    assert retention["removed_events"] == [retained_event]

    launch_commands = []
    resume_code = processar_cli.main(
        ["resume", "--job-id", job["job_id"]],
        project_root=tmp_path,
        command_runner=lambda command, **kwargs: (
            launch_commands.append(command)
            or subprocess.CompletedProcess(command, 0, "", "")
        ),
    )

    assert resume_code == 0
    assert len(launch_commands) == 1
    resumed = get_job_status(tmp_path, job["job_id"])
    assert resumed["status"] == "queued"
    assert (
        resumed["events_state"][retained_event]["audio_retention"]["status"]
        == "removed"
    )
    assert resumed["events_state"][failed_event]["status"] == "failed"


def test_launch_with_no_runnable_events_does_not_submit_worker(tmp_path):
    first = "2026_12_20_10_00_all_deleted_first"
    second = "2026_12_20_10_01_all_deleted_second"
    project_with_event(tmp_path, first)
    second_audio = tmp_path / "99_material" / second / "audio"
    second_audio.mkdir(parents=True)
    (second_audio / f"{second}.wav").write_bytes(b"fixture")
    job = _create_job(tmp_path, [first, second])
    job["status"] = "completed_with_errors"
    for event in (first, second):
        job["events_state"][event]["status"] = "completed"
    save_job(tmp_path, job)

    delete_event_folder(tmp_path, first, "EXCLUIR")
    delete_event_folder(tmp_path, second, "EXCLUIR")
    submitted = []

    result = launch_job(
        tmp_path,
        job["job_id"],
        command_runner=lambda command, **kwargs: (
            submitted.append(command)
            or subprocess.CompletedProcess(command, 0, "", "")
        ),
    )

    assert result["status"] == "deleted"
    assert submitted == []
    saved = get_job_status(tmp_path, job["job_id"])
    assert saved["events_state"][first]["status"] == "deleted"
    assert saved["events_state"][second]["status"] == "deleted"


def test_cli_status_hides_deleted_event_but_keeps_direct_job_history(
    tmp_path, capsys
):
    event = "2026_12_20_10_00_cli_deleted"
    project_with_event(tmp_path, event)
    job = _create_job(tmp_path, [event])
    job["status"] = "completed"
    job["events_state"][event]["status"] = "completed"
    save_job(tmp_path, job)

    delete_event_folder(tmp_path, event, "EXCLUIR")
    assert processar_cli.main(["status"], project_root=tmp_path) == 0
    listed = json.loads(capsys.readouterr().out)
    assert listed["jobs"] == []

    assert (
        processar_cli.main(
            ["status", "--job-id", job["job_id"]], project_root=tmp_path
        )
        == 0
    )
    historical = json.loads(capsys.readouterr().out)
    assert historical["jobs"][0]["events"] == [event]
    assert historical["jobs"][0]["events_state"][event]["status"] == "deleted"


def test_list_recent_does_not_mark_existing_event_without_audio_deleted(tmp_path):
    event = "2026_10_21_09_00_reuniao"
    project_with_event(tmp_path, event)
    job = _create_job(tmp_path, [event])
    job["status"] = "completed"
    job["events_state"][event]["status"] = "completed"
    save_job(tmp_path, job)
    (tmp_path / "99_material" / event / "audio" / f"{event}.wav").unlink()

    result = list_recent_job_statuses(tmp_path)

    assert result["jobs"][0]["status"] == "completed"
    assert result["jobs"][0]["events_state"][event]["status"] == "completed"


def test_list_recent_isolates_manifest_with_non_string_event(tmp_path):
    event = "2026_10_21_09_00_reuniao"
    project_with_event(tmp_path, event)
    job = _create_job(tmp_path, [event])
    job["status"] = "completed"
    job["events_state"][event]["status"] = "completed"
    job["events"] = [event, {"invalid": "event"}]
    save_job(tmp_path, job)
    shutil.rmtree(tmp_path / "99_material" / event)

    result = list_recent_job_statuses(tmp_path)

    assert result["jobs"][0]["status"] == "completed"
    assert result["jobs"][0]["events"] == [{"invalid": "event"}]
    assert get_job_status(tmp_path, job["job_id"])["events"] == [
        event,
        {"invalid": "event"},
    ]


def test_event_lock_is_exclusive_and_released_after_exception(tmp_path):
    project_with_event(tmp_path)
    event = "2026_10_21_09_00_reuniao"

    with pytest.raises(RuntimeError, match="injected"):
        with event_lock(tmp_path, event):
            with pytest.raises(JobAlreadyRunning):
                with event_lock(tmp_path, event):
                    pass
            raise RuntimeError("injected")

    with event_lock(tmp_path, event):
        pass


@pytest.mark.parametrize(
    ("lock_kind", "swap_part"),
    [
        ("submission", "control"),
        ("event", "event"),
        ("event", "control"),
    ],
)
def test_lock_symlink_swap_is_rejected_without_creating_outside_lock(
    tmp_path, monkeypatch, lock_kind, swap_part
):
    event = "2026_10_21_09_00_symlink_swap"
    project_with_event(tmp_path, event)
    material = tmp_path / "99_material"

    if lock_kind == "submission":
        target_dir = material / ".processamento"
        parent_dir = material
        lock_path = target_dir / "submit.lock"
        outside_dir = tmp_path / "outside-submission-control"
        lock_context = lambda: submission_lock(tmp_path)
    elif swap_part == "event":
        target_dir = material / event
        parent_dir = material
        lock_path = target_dir / ".processamento" / "worker.lock"
        outside_dir = tmp_path / "outside-event"
        (outside_dir / ".processamento").mkdir(parents=True)
        lock_context = lambda: event_lock(tmp_path, event)
    else:
        target_dir = material / event / ".processamento"
        parent_dir = material / event
        lock_path = target_dir / "worker.lock"
        outside_dir = tmp_path / "outside-event-control"
        lock_context = lambda: event_lock(tmp_path, event)

    target_dir.mkdir(parents=True, exist_ok=True)
    outside_dir.mkdir(parents=True, exist_ok=True)
    target_parent_identity = (parent_dir.stat().st_dev, parent_dir.stat().st_ino)
    original_os_open = os.open
    original_path_open = Path.open
    swapped = []

    def during_swap(open_call):
        backup = target_dir.with_name(f"{target_dir.name}.held")
        target_dir.rename(backup)
        target_dir.symlink_to(outside_dir, target_is_directory=True)
        try:
            return open_call()
        finally:
            target_dir.unlink()
            backup.rename(target_dir)
            swapped.append(True)

    def path_open(path, *args, **kwargs):
        if Path(path) == lock_path:
            return during_swap(lambda: original_path_open(path, *args, **kwargs))
        return original_path_open(path, *args, **kwargs)

    def descriptor_open(path, flags, mode=0o777, *, dir_fd=None):
        if path == target_dir.name and dir_fd is not None:
            parent_stat = os.fstat(dir_fd)
            if (parent_stat.st_dev, parent_stat.st_ino) == target_parent_identity:
                return during_swap(
                    lambda: original_os_open(
                        path, flags, mode, dir_fd=dir_fd
                    )
                )
        return original_os_open(path, flags, mode, dir_fd=dir_fd)

    monkeypatch.setattr(Path, "open", path_open)
    monkeypatch.setattr(os, "open", descriptor_open)

    with pytest.raises((OSError, ValueError)):
        with lock_context():
            pass

    assert swapped
    assert not lock_path.exists()
    if lock_kind == "submission":
        assert not (outside_dir / "submit.lock").exists()
    elif swap_part == "event":
        assert not (outside_dir / ".processamento" / "worker.lock").exists()
    else:
        assert not (outside_dir / "worker.lock").exists()


@pytest.mark.parametrize("lock_kind", ["submission", "event"])
def test_lock_guard_detects_replacement(tmp_path, lock_kind):
    event = "2026_10_21_09_00_lock_identity"
    project_with_event(tmp_path, event)
    if lock_kind == "submission":
        lock_context = submission_lock(tmp_path)
        lock_path = tmp_path / "99_material" / ".processamento" / "submit.lock"
    else:
        lock_context = event_lock(tmp_path, event)
        lock_path = (
            tmp_path / "99_material" / event / ".processamento" / "worker.lock"
        )

    with lock_context as guard:
        held_path = lock_path.with_name(f"{lock_path.name}.held")
        lock_path.rename(held_path)
        lock_path.write_text("replacement", encoding="utf-8")
        try:
            with pytest.raises(ValueError, match="lock"):
                guard.assert_current()
        finally:
            lock_path.unlink(missing_ok=True)
            held_path.rename(lock_path)


@pytest.mark.parametrize("operation", ["create_job", "launch_job"])
def test_submission_consumers_validate_guard_after_yield(
    tmp_path, monkeypatch, operation
):
    event = "2026_10_21_09_00_submission_guard_consumer"
    project_with_event(tmp_path, event)
    if operation == "launch_job":
        job = _create_job(tmp_path, [event])
    lock_path = tmp_path / "99_material" / ".processamento" / "submit.lock"
    original_lock = processamento_module.submission_lock
    monkeypatch.setattr(
        processamento_module,
        "submission_lock",
        lambda *args, **kwargs: _replace_lock_after_acquire(
            original_lock(*args, **kwargs), lock_path
        ),
    )
    commands = []

    def command_runner(command, **kwargs):
        commands.append(command)
        return subprocess.CompletedProcess(command, 0, "", "")

    with pytest.raises(ValueError, match="identidade do lock"):
        if operation == "create_job":
            create_job(tmp_path, [event], {event: ["Participante"]})
        else:
            launch_job(tmp_path, job["job_id"], command_runner=command_runner)

    assert commands == []
    jobs_dir = tmp_path / "99_material" / ".processamento" / "jobs"
    if operation == "create_job":
        assert not list(jobs_dir.glob("*.json"))
    else:
        assert get_job_status(tmp_path, job["job_id"])["status"] == "queued"


def test_job_write_stays_in_held_control_directory_if_name_is_replaced(
    tmp_path, monkeypatch
):
    event = "2026_10_21_09_00_anchored_job_write"
    project_with_event(tmp_path, event)
    job = _create_job(tmp_path, [event])
    material = tmp_path / "99_material"
    control_dir = material / ".processamento"
    held_dir = material / ".processamento.held"
    original_assert = processamento_module._LockGuard.assert_current
    target_guard = None
    armed = False
    swapped = False

    def replace_control_after_validation(guard):
        nonlocal swapped
        original_assert(guard)
        if armed and guard is target_guard and not swapped:
            control_dir.rename(held_dir)
            control_dir.mkdir()
            swapped = True

    monkeypatch.setattr(
        processamento_module._LockGuard,
        "assert_current",
        replace_control_after_validation,
    )
    try:
        with processamento_module.submission_lock(tmp_path) as guard:
            target_guard = guard
            armed = True
            with pytest.raises(ValueError, match="identidade do lock"):
                save_job(tmp_path, job, lock_guard=guard)
            assert not list(control_dir.rglob("*.json"))
    finally:
        if control_dir.is_symlink():
            control_dir.unlink()
        elif control_dir.exists():
            shutil.rmtree(control_dir)
        if held_dir.exists():
            held_dir.rename(control_dir)

    assert swapped


def test_worker_validates_event_guard_after_yield_before_mutating_event(
    tmp_path, monkeypatch
):
    event = "2026_10_21_09_00_worker_guard_consumer"
    project_with_event(tmp_path, event)
    job = _create_job(tmp_path, [event])
    lock_path = tmp_path / "99_material" / event / ".processamento" / "worker.lock"
    original_lock = processamento_module.event_lock
    monkeypatch.setattr(
        processamento_module,
        "event_lock",
        lambda *args, **kwargs: _replace_lock_after_acquire(
            original_lock(*args, **kwargs), lock_path
        ),
    )
    commands = []

    def command_runner(command, **kwargs):
        commands.append(command)
        return subprocess.CompletedProcess(command, 1, "", "injected failure")

    with pytest.raises(ValueError, match="identidade do lock"):
        run_job(tmp_path, job["job_id"], command_runner=command_runner)

    assert commands == []
    assert get_job_status(tmp_path, job["job_id"])["events_state"][event]["status"] == "queued"


def test_run_job_executes_pipeline_in_order_and_records_state(tmp_path):
    event = "2026_10_21_09_00_reuniao"
    project_with_event(tmp_path, event)
    job = _create_job(tmp_path, [event])
    calls = []
    script_stage = {
        "01_transcrever.py": "transcrever",
        "02_diarizar.py": "diarizar",
        "fundir.py": "fundir",
        "mapear_microfone.py": "mapear",
        "05_revisar_falantes.py": "revisar_falantes",
        "03_alinhar.py": "alinhar",
        "04_notas.py": "notas",
    }

    def fake_runner(command, **kwargs):
        stage = script_stage[Path(command[1]).name]
        calls.append(stage)
        output = stage_output_path(tmp_path, event, stage)
        output.parent.mkdir(parents=True, exist_ok=True)
        if stage == "mapear":
            output.write_text('{"status": "unknown"}', encoding="utf-8")
        elif stage == "fundir":
            output.write_text('[{"speaker":"SPEAKER_00"}]', encoding="utf-8")
            _write_fusion_audit(tmp_path, event)
        elif stage == "revisar_falantes":
            output.write_text(
                '{"status":"awaiting_confirmation","speakers":[{"speaker":"SPEAKER_00"}]}',
                encoding="utf-8",
            )
        elif output.suffix == ".json":
            output.write_text('[{"text":"fala"}]', encoding="utf-8")
        else:
            output.write_text("# resultado\n", encoding="utf-8")
        return subprocess.CompletedProcess(command, 0, "ok", "")

    result = run_job(tmp_path, job["job_id"], command_runner=fake_runner)

    assert calls == ["transcrever", "diarizar", "fundir", "mapear", "revisar_falantes"]
    assert result["status"] == "awaiting_speaker_review"
    state = result["events_state"][event]
    assert state["status"] == "awaiting_speaker_review"
    assert state["completed_stages"] == [
        "transcrever", "diarizar", "fundir", "mapear", "revisar_falantes"
    ]


def test_run_job_skips_valid_outputs_when_resuming(tmp_path):
    event = "2026_10_21_09_00_reuniao"
    project_with_event(tmp_path, event)
    job = _create_job(tmp_path, [event])
    for stage in ("transcrever", "diarizar", "fundir"):
        output = stage_output_path(tmp_path, event, stage)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text('[{"speaker":"SPEAKER_00"}]', encoding="utf-8")
    _write_fusion_audit(tmp_path, event)
    mapa = stage_output_path(tmp_path, event, "mapear")
    mapa.write_text('{"status": "unknown"}', encoding="utf-8")
    review = _write_review(
        tmp_path,
        event,
        job,
        "confirmed",
        ["SPEAKER_00"],
        {"SPEAKER_00": {"kind": "participant", "name": "Participante"}},
    )
    calls = []
    script_stage = {"03_alinhar.py": "alinhar", "04_notas.py": "notas"}

    def fake_runner(command, **kwargs):
        stage = script_stage[Path(command[1]).name]
        calls.append(stage)
        output = stage_output_path(tmp_path, event, stage)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text("# resultado\n", encoding="utf-8")
        return subprocess.CompletedProcess(command, 0, "ok", "")

    result = run_job(tmp_path, job["job_id"], command_runner=fake_runner)

    assert calls == ["alinhar", "notas"]
    assert result["status"] == "completed"


def test_novo_job_nao_reusa_revisao_confirmada_com_roster_de_outro_job(tmp_path):
    event = "2026_12_07_reuniao"
    project_with_event(tmp_path, event)
    job = create_job(tmp_path, [event], {event: ["Bruno"]})
    for stage in ("transcrever", "diarizar"):
        output = stage_output_path(tmp_path, event, stage)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text('[{"speaker":"SPEAKER_00"}]', encoding="utf-8")
    fused = stage_output_path(tmp_path, event, "fundir")
    fused.write_text(
        '[{"speaker":"SPEAKER_00"},{"speaker":"SPEAKER_01"}]',
        encoding="utf-8",
    )
    _write_fusion_audit(tmp_path, event)
    stage_output_path(tmp_path, event, "mapear").write_text(
        '{"status":"unknown"}', encoding="utf-8"
    )
    review = stage_output_path(tmp_path, event, "revisar_falantes")
    review.write_text(json.dumps({
        "status": "confirmed",
        "participants": ["Ana"],
        "speakers": [{"speaker": "SPEAKER_00"}],
        "confirmed_map": {
            "SPEAKER_00": {"kind": "participant", "name": "Ana"},
        },
    }), encoding="utf-8")
    calls = []

    def fake_runner(command, **kwargs):
        calls.append(Path(command[1]).name)
        review.write_text(json.dumps({
            "status": "awaiting_confirmation",
            "participants": ["Bruno"],
            "speakers": [{"speaker": "SPEAKER_00"}],
        }), encoding="utf-8")
        return subprocess.CompletedProcess(command, 0, "", "")

    result = run_job(tmp_path, job["job_id"], command_runner=fake_runner)

    assert result["status"] == "awaiting_speaker_review"
    assert calls == ["05_revisar_falantes.py"]


def test_run_job_pauses_for_speaker_review(tmp_path):
    event = "2026_12_07_reuniao"
    project_with_event(tmp_path, event)
    job = _create_job(tmp_path, [event])
    for stage in ("transcrever", "diarizar"):
        output = stage_output_path(tmp_path, event, stage)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text('[{"speaker":"SPEAKER_00"}]', encoding="utf-8")
    fused = stage_output_path(tmp_path, event, "fundir")
    fused.write_text(
        '[{"speaker":"SPEAKER_00"},{"speaker":"SPEAKER_01"}]',
        encoding="utf-8",
    )
    _write_fusion_audit(tmp_path, event)
    mapping = stage_output_path(tmp_path, event, "mapear")
    mapping.parent.mkdir(parents=True, exist_ok=True)
    mapping.write_text('{"status":"unknown"}', encoding="utf-8")
    calls = []

    def fake_runner(command, **kwargs):
        calls.append(Path(command[1]).name)
        output = (
            tmp_path / "99_material" / event / "transcricoes" / "_tmp"
            / f"{event}_revisao_falantes.json"
        )
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(
            json.dumps({
                "status": "awaiting_confirmation",
                "speakers": [{"speaker": "SPEAKER_00"}],
            }),
            encoding="utf-8",
        )
        return subprocess.CompletedProcess(command, 0, "review ready", "")

    result = run_job(tmp_path, job["job_id"], command_runner=fake_runner)

    assert result["status"] == "awaiting_speaker_review"
    assert result["events_state"][event]["status"] == "awaiting_speaker_review"
    assert result["events_state"][event]["speaker_review_path"]
    assert calls == ["05_revisar_falantes.py"]
    assert not stage_output_path(tmp_path, event, "alinhar").exists()
    assert not stage_output_path(tmp_path, event, "notas").exists()


def _paused_review_job(tmp_path, event="2026_12_07_reuniao"):
    project_with_event(tmp_path, event)
    job = _create_job(tmp_path, [event])
    for stage in ("transcrever", "diarizar"):
        output = stage_output_path(tmp_path, event, stage)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text('[{"speaker":"SPEAKER_00"}]', encoding="utf-8")
    stage_output_path(tmp_path, event, "fundir").write_text(
        '[{"speaker":"SPEAKER_00"},{"speaker":"SPEAKER_01"}]',
        encoding="utf-8",
    )
    _write_fusion_audit(tmp_path, event)
    mapping = stage_output_path(tmp_path, event, "mapear")
    mapping.parent.mkdir(parents=True, exist_ok=True)
    mapping.write_text('{"status":"unknown"}', encoding="utf-8")
    manifest = _write_review(
        tmp_path,
        event,
        job,
        "awaiting_confirmation",
        ["SPEAKER_00", "SPEAKER_01"],
    )
    preview_dir = (
        tmp_path / "99_material" / event / "transcricoes" / "_tmp" / "revisao_falantes"
    )
    preview_dir.mkdir(parents=True)
    (preview_dir / "SPEAKER_00.wav").write_bytes(b"preview")
    state = job["events_state"][event]
    state["status"] = "awaiting_speaker_review"
    state["current_stage"] = "revisar_falantes"
    state["speaker_review_path"] = str(manifest)
    state["completed_stages"] = [
        "transcrever", "diarizar", "fundir", "mapear", "revisar_falantes"
    ]
    job["status"] = "awaiting_speaker_review"
    save_job(tmp_path, job)
    return job, manifest


def test_resume_requires_map_and_valid_confirmation_runs_only_final_stages(tmp_path):
    event = "2026_12_07_reuniao"
    job, manifest = _paused_review_job(tmp_path, event)
    for stage in ("alinhar", "notas"):
        output = stage_output_path(tmp_path, event, stage)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text("# stale output\n", encoding="utf-8")
    calls = []

    no_map_code = processar_cli.main(
        ["resume", "--job-id", job["job_id"]],
        project_root=tmp_path,
        command_runner=lambda command, **kwargs: (
            calls.append(command) or subprocess.CompletedProcess(command, 0, "", "")
        ),
    )
    assert no_map_code == 1
    assert get_job_status(tmp_path, job["job_id"])["status"] == "awaiting_speaker_review"
    assert calls == []

    invalid_map_code = processar_cli.main(
        [
            "resume",
            "--job-id",
            job["job_id"],
            "--speaker-map-json",
            json.dumps({
                "SPEAKER_00": {"kind": "participant", "name": "Not Listed"},
                "SPEAKER_01": {"kind": "incidental", "name": None},
            }),
        ],
        project_root=tmp_path,
        command_runner=lambda command, **kwargs: (
            calls.append(command) or subprocess.CompletedProcess(command, 0, "", "")
        ),
    )
    assert invalid_map_code == 1
    assert get_job_status(tmp_path, job["job_id"])["status"] == "awaiting_speaker_review"
    assert calls == []

    speaker_map = {
        "SPEAKER_00": {"kind": "participant", "name": "Participante"},
        "SPEAKER_01": {"kind": "incidental", "name": None},
    }
    resume_code = processar_cli.main(
        [
            "resume",
            "--job-id",
            job["job_id"],
            "--speaker-map-json",
            json.dumps(speaker_map),
        ],
        project_root=tmp_path,
        command_runner=lambda command, **kwargs: (
            calls.append(command) or subprocess.CompletedProcess(command, 0, "", "")
        ),
    )
    assert resume_code == 0
    assert json.loads(manifest.read_text(encoding="utf-8"))["status"] == "confirmed"
    assert calls[-1][1] == "submit"
    calls.clear()

    def fake_runner(command, **kwargs):
        calls.append(Path(command[1]).name)
        stage = "alinhar" if Path(command[1]).name == "03_alinhar.py" else "notas"
        output = stage_output_path(tmp_path, event, stage)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text("# pronto\n", encoding="utf-8")
        return subprocess.CompletedProcess(command, 0, "", "")

    result = run_job(tmp_path, job["job_id"], command_runner=fake_runner)
    assert result["status"] == "completed"
    assert calls == ["03_alinhar.py", "04_notas.py"]
    assert not (
        tmp_path / "99_material" / event / "transcricoes" / "_tmp" / "revisao_falantes"
    ).exists()


def test_confirm_rejeita_manifesto_malformado_mesmo_com_mapa_vazio(tmp_path):
    from processamento import confirm_speaker_review

    event = "2026_12_07_reuniao"
    job, manifest_path = _paused_review_job(tmp_path, event)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["speakers"] = [{}]
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    with pytest.raises(ValueError, match="rótulos de falante"):
        confirm_speaker_review(tmp_path, job["job_id"], event, {})


def test_confirm_retorna_idempotente_apos_manifesto_confirmado_e_job_pausado(tmp_path):
    from processamento import confirm_speaker_review

    event = "2026_12_07_reuniao"
    job, manifest_path = _paused_review_job(tmp_path, event)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    speaker_map = {
        "SPEAKER_00": {"kind": "participant", "name": "Participante"},
        "SPEAKER_01": {"kind": "incidental", "name": None},
    }
    manifest["status"] = "confirmed"
    manifest["confirmed_map"] = speaker_map
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    resumed = confirm_speaker_review(
        tmp_path, job["job_id"], event, speaker_map
    )

    assert resumed["status"] == "queued"
    assert resumed["events_state"][event]["status"] == "queued"


def test_resume_repetido_aceita_mapa_ja_confirmado_no_job(tmp_path):
    from processamento import confirm_speaker_review

    event = "2026_12_07_reuniao"
    job, _ = _paused_review_job(tmp_path, event)
    speaker_map = {
        "SPEAKER_00": {"kind": "participant", "name": "Participante"},
        "SPEAKER_01": {"kind": "incidental", "name": None},
    }
    confirm_speaker_review(tmp_path, job["job_id"], event, speaker_map)
    calls = []

    code = processar_cli.main(
        [
            "resume",
            "--job-id",
            job["job_id"],
            "--speaker-map-json",
            json.dumps(speaker_map),
        ],
        project_root=tmp_path,
        command_runner=lambda command, **kwargs: (
            calls.append(command) or subprocess.CompletedProcess(command, 0, "", "")
        ),
    )

    assert code == 0
    assert sum(command[1] == "submit" for command in calls) == 1


def test_falha_de_limpeza_de_preview_permanece_retryavel(tmp_path, monkeypatch):
    import processamento
    from processamento import confirm_speaker_review

    event = "2026_12_07_reuniao"
    job, _ = _paused_review_job(tmp_path, event)
    confirm_speaker_review(tmp_path, job["job_id"], event, {
        "SPEAKER_00": {"kind": "participant", "name": "Participante"},
        "SPEAKER_01": {"kind": "incidental", "name": None},
    })
    preview_dir = (
        tmp_path / "99_material" / event / "transcricoes" / "_tmp" / "revisao_falantes"
    )
    original_rmtree = processamento.shutil.rmtree

    def fail_cleanup(path, *args, **kwargs):
        if Path(path) == preview_dir:
            if kwargs.get("ignore_errors"):
                return None
            raise OSError("injected cleanup failure")
        return original_rmtree(path, *args, **kwargs)

    monkeypatch.setattr(processamento.shutil, "rmtree", fail_cleanup)

    def final_stages(command, **kwargs):
        output = stage_output_path(
            tmp_path,
            event,
            "alinhar" if Path(command[1]).name == "03_alinhar.py" else "notas",
        )
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text("# result\n", encoding="utf-8")
        return subprocess.CompletedProcess(command, 0, "", "")

    failed = run_job(tmp_path, job["job_id"], command_runner=final_stages)
    assert failed["events_state"][event]["status"] == "failed"
    assert preview_dir.exists()

    monkeypatch.setattr(processamento.shutil, "rmtree", original_rmtree)
    completed = run_job(tmp_path, job["job_id"], command_runner=final_stages)
    assert completed["events_state"][event]["status"] == "completed"
    assert not preview_dir.exists()


def test_status_paused_job_keeps_review_artifact_path(tmp_path, capsys):
    event = "2026_12_07_reuniao"
    job, manifest = _paused_review_job(tmp_path, event)

    code = processar_cli.main(
        ["status", "--job-id", job["job_id"]],
        project_root=tmp_path,
        command_runner=lambda *_args, **_kwargs: None,
    )

    assert code == 0
    result = json.loads(capsys.readouterr().out)
    state = result["jobs"][0]["events_state"][event]
    assert result["jobs"][0]["status"] == "awaiting_speaker_review"
    assert state["speaker_review_path"] == str(manifest)


def test_worker_run_treats_review_pause_as_successful_nonterminal_state(monkeypatch):
    monkeypatch.setattr(
        processar_cli,
        "run_job",
        lambda *_args, **_kwargs: {"status": "awaiting_speaker_review"},
    )

    assert processar_cli.main(["run", "--job-id", "abc123"]) == 0


def test_paused_job_reserves_event_until_speaker_review_is_confirmed(tmp_path):
    event = "2026_12_07_reuniao"
    paused, _ = _paused_review_job(tmp_path, event)
    other = _create_job(tmp_path, [event])
    calls = []

    with pytest.raises(JobAlreadyRunning, match="já existe job ativo"):
        launch_job(
            tmp_path,
            other["job_id"],
            command_runner=lambda command, **kwargs: (
                calls.append(command) or subprocess.CompletedProcess(command, 0, "", "")
            ),
        )

    assert calls == []
    assert get_job_status(tmp_path, paused["job_id"])["status"] == "awaiting_speaker_review"


def test_review_manifest_is_valid_stage_output_only_with_speakers(tmp_path):
    event = "2026_12_07_reuniao"
    project_with_event(tmp_path, event)
    output = stage_output_path(tmp_path, event, "revisar_falantes")
    output.parent.mkdir(parents=True)
    output.write_text('{"status":"awaiting_confirmation","speakers":[]}', encoding="utf-8")
    assert validate_stage_output("revisar_falantes", output) is False
    output.write_text(
        '{"status":"awaiting_confirmation","speakers":[{}]}',
        encoding="utf-8",
    )
    assert validate_stage_output("revisar_falantes", output) is False
    output.write_text(
        '{"status":"awaiting_confirmation","speakers":[{"speaker":"SPEAKER_00"}]}',
        encoding="utf-8",
    )
    assert validate_stage_output("revisar_falantes", output) is True


def test_fusao_legada_sem_auditoria_de_evidencia_nao_e_reutilizavel(tmp_path):
    event = "2026_12_07_reuniao"
    project_with_event(tmp_path, event)
    output = stage_output_path(tmp_path, event, "fundir")
    output.parent.mkdir(parents=True)
    output.write_text('[{"speaker":"SPEAKER_00"}]', encoding="utf-8")
    audit = output.with_name(f"{event}_fusao.json")

    assert validate_stage_output("fundir", output) is False

    audit.write_text(
        '{"schema_version":2,"candidatos":[]}',
        encoding="utf-8",
    )
    assert validate_stage_output("fundir", output) is True


def test_stage_output_path_inclui_mapa_do_microfone(tmp_path):
    evento = "2026_11_25_10_00_reuniao"
    project_with_event(tmp_path, evento)
    caminho = stage_output_path(tmp_path, evento, "mapear")

    assert caminho.name == f"{evento}_mapa_voz.json"
    assert caminho.parent.name == "_tmp"


def test_validate_stage_output_rejeita_mapa_sem_status(tmp_path):
    evento = "2026_11_25_10_00_reuniao"
    project_with_event(tmp_path, evento)
    caminho = stage_output_path(tmp_path, evento, "mapear")
    caminho.parent.mkdir(parents=True)
    caminho.write_text('{"status": "talvez"}', encoding="utf-8")

    assert validate_stage_output("mapear", caminho) is False

    caminho.write_text('{"status": "unknown", "reason": "sem_microfone"}', encoding="utf-8")
    assert validate_stage_output("mapear", caminho) is True


def test_alinhar_desatualizado_pelo_mapa_e_refeito(tmp_path):
    evento = "2026_11_25_10_00_reuniao"
    project_with_event(tmp_path, evento)
    job = _create_job(tmp_path, [evento])

    for etapa in ("transcrever", "diarizar", "fundir"):
        saida = stage_output_path(tmp_path, evento, etapa)
        saida.parent.mkdir(parents=True, exist_ok=True)
        saida.write_text('[{"speaker":"SPEAKER_00"}]', encoding="utf-8")
    _write_fusion_audit(tmp_path, evento)

    mapa = stage_output_path(tmp_path, evento, "mapear")
    mapa.parent.mkdir(parents=True, exist_ok=True)
    mapa.write_text('{"status": "unknown"}', encoding="utf-8")
    review = _write_review(
        tmp_path,
        evento,
        job,
        "confirmed",
        ["SPEAKER_00"],
        {"SPEAKER_00": {"kind": "participant", "name": "Participante"}},
    )

    transcricao = stage_output_path(tmp_path, evento, "alinhar")
    transcricao.parent.mkdir(parents=True, exist_ok=True)
    transcricao.write_text("# velho\n", encoding="utf-8")
    notas = stage_output_path(tmp_path, evento, "notas")
    notas.parent.mkdir(parents=True, exist_ok=True)
    notas.write_text("# velho\n", encoding="utf-8")

    import os
    import time

    antigo = time.time() - 3600
    os.utime(transcricao, (antigo, antigo))
    os.utime(notas, (antigo, antigo))

    chamadas = []
    script_etapa = {"03_alinhar.py": "alinhar", "04_notas.py": "notas"}

    def fake_runner(command, **kwargs):
        etapa = script_etapa[Path(command[1]).name]
        chamadas.append(etapa)
        saida = stage_output_path(tmp_path, evento, etapa)
        saida.write_text(f"# {etapa}\n", encoding="utf-8")
        return subprocess.CompletedProcess(command, 0, "ok", "")

    run_job(tmp_path, job["job_id"], command_runner=fake_runner)

    assert chamadas == ["alinhar", "notas"]


def test_run_job_continues_batch_after_event_failure(tmp_path):
    first = "2026_10_21_09_00_primeiro"
    second = "2026_10_21_10_00_segundo"
    project_with_event(tmp_path, first)
    audio_dir = tmp_path / "99_material" / second / "audio"
    audio_dir.mkdir(parents=True)
    (audio_dir / f"{second}.wav").write_bytes(b"fixture")
    job = _create_job(tmp_path, [first, second])
    calls = []
    script_stage = {
        "01_transcrever.py": "transcrever",
        "02_diarizar.py": "diarizar",
        "fundir.py": "fundir",
        "mapear_microfone.py": "mapear",
        "05_revisar_falantes.py": "revisar_falantes",
        "03_alinhar.py": "alinhar",
        "04_notas.py": "notas",
    }

    def fake_runner(command, **kwargs):
        stage = script_stage[Path(command[1]).name]
        event = command[2]
        calls.append((event, stage))
        if event == first and stage == "diarizar":
            return subprocess.CompletedProcess(command, 1, "", "falha de teste")
        output = stage_output_path(tmp_path, event, stage)
        output.parent.mkdir(parents=True, exist_ok=True)
        if stage == "mapear":
            output.write_text('{"status": "unknown"}', encoding="utf-8")
        elif stage == "fundir":
            output.write_text('[{"segment":1}]', encoding="utf-8")
            _write_fusion_audit(tmp_path, event)
        elif stage == "revisar_falantes":
            output.write_text(
                '{"status":"awaiting_confirmation","speakers":[{"speaker":"SPEAKER_00"}]}',
                encoding="utf-8",
            )
        elif output.suffix == ".json":
            output.write_text('[{"segment":1}]', encoding="utf-8")
        else:
            output.write_text("# resultado\n", encoding="utf-8")
        return subprocess.CompletedProcess(command, 0, "ok", "")

    result = run_job(tmp_path, job["job_id"], command_runner=fake_runner)

    assert result["events_state"][first]["status"] == "failed"
    assert result["events_state"][second]["status"] == "awaiting_speaker_review"
    assert result["status"] == "awaiting_speaker_review"
    assert any(event == second for event, _ in calls)


def test_run_job_removes_output_from_failed_stage_before_resume(tmp_path):
    event = "2026_10_21_09_00_reuniao"
    project_with_event(tmp_path, event)
    job = _create_job(tmp_path, [event])

    def failed_after_writing(command, **kwargs):
        output = stage_output_path(tmp_path, event, "transcrever")
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text('[{"text":"parcial"}]', encoding="utf-8")
        return subprocess.CompletedProcess(command, 1, "", "falha")

    result = run_job(tmp_path, job["job_id"], command_runner=failed_after_writing)

    assert result["events_state"][event]["status"] == "failed"
    assert not stage_output_path(tmp_path, event, "transcrever").exists()


def test_launch_job_submits_unique_launchd_job_and_returns_immediately(tmp_path):
    project_root = tmp_path / "project with space"
    project_root.mkdir()
    project_with_event(project_root)
    job = _create_job(project_root, ["2026_10_21_09_00_reuniao"])
    calls = []

    def fake_runner(command, **kwargs):
        calls.append(command)
        return subprocess.CompletedProcess(command, 0, "", "")

    result = launch_job(project_root, job["job_id"], command_runner=fake_runner)

    assert result["status"] == "queued"
    assert len(calls) == 1
    assert calls[0][:5] == [
        "/bin/launchctl",
        "submit",
        "-l",
        f"com.armel.gravador-processamento.{job['job_id']}",
        "--",
    ]
    assert "run --job-id" in calls[0][-1]
    assert shlex.quote(str(project_root.resolve())) in calls[0][-1]


def test_launch_job_failure_is_recorded(tmp_path):
    project_with_event(tmp_path)
    job = _create_job(tmp_path, ["2026_10_21_09_00_reuniao"])

    def failed_runner(command, **kwargs):
        return subprocess.CompletedProcess(command, 71, "", "launch failed")

    with pytest.raises(RuntimeError, match="launchctl submit falhou"):
        launch_job(tmp_path, job["job_id"], command_runner=failed_runner)
    assert get_job_status(tmp_path, job["job_id"])["status"] == "failed"


def test_launch_job_rejects_duplicate_active_event(tmp_path):
    event = "2026_10_21_09_00_reuniao"
    project_with_event(tmp_path, event)
    first = _create_job(tmp_path, [event])
    calls = []

    def fake_runner(command, **kwargs):
        calls.append(command)
        if command[1] == "list":
            return subprocess.CompletedProcess(command, 0, "pid\tstatus\tlabel", "")
        return subprocess.CompletedProcess(command, 0, "", "")

    launch_job(tmp_path, first["job_id"], command_runner=fake_runner)
    second = _create_job(tmp_path, [event])

    with pytest.raises(JobAlreadyRunning):
        launch_job(tmp_path, second["job_id"], command_runner=fake_runner)

    assert sum(command[1] == "submit" for command in calls) == 1
    assert get_job_status(tmp_path, second["job_id"])["status"] == "rejected"


def test_cli_start_event_returns_job_id_without_waiting(tmp_path):
    event = "2026_10_21_09_00_reuniao"
    project_with_event(tmp_path, event)
    calls = []

    def fake_runner(command, **kwargs):
        calls.append(command)
        return subprocess.CompletedProcess(command, 0, "", "")

    code = processar_cli.main(
        ["start", "--evento", event, "--participante", "Ana", "--participante", "Bruno"],
        project_root=tmp_path,
        command_runner=fake_runner,
    )

    assert code == 0
    assert len(calls) == 1
    assert calls[0][1] == "submit"


def test_cli_start_event_requires_participants_before_creating_job(tmp_path, capsys):
    event = "2026_10_21_09_00_reuniao"
    project_with_event(tmp_path, event)
    calls = []

    code = processar_cli.main(
        ["start", "--evento", event],
        project_root=tmp_path,
        command_runner=lambda command, **kwargs: calls.append(command),
    )

    assert code == 1
    assert "participante" in capsys.readouterr().err
    assert not list((tmp_path / "99_material/.processamento/jobs").glob("*.json"))
    assert calls == []


def test_cli_status_without_job_id_lists_jobs(tmp_path, capsys):
    project_with_event(tmp_path)
    job = _create_job(tmp_path, ["2026_10_21_09_00_reuniao"])
    calls = []

    def fake_runner(command, **kwargs):
        calls.append(command)
        return subprocess.CompletedProcess(command, 1, "", "not loaded")

    code = processar_cli.main(["status"], project_root=tmp_path, command_runner=fake_runner)

    assert code == 0
    result = json.loads(capsys.readouterr().out)
    assert result["jobs"][0]["job_id"] == job["job_id"]
    assert result["jobs"][0]["status"] == "queued"
    assert calls == []  # jobs without a launchd label need no state mutation/query


def test_cli_start_pending_snapshots_events_before_launch(tmp_path, monkeypatch):
    event = "2026_10_21_09_00_reuniao"
    project_with_event(tmp_path, event)
    monkeypatch.setattr(processar_cli, "_pending_events", lambda _: [event])
    calls = []

    def fake_runner(command, **kwargs):
        calls.append(command)
        return subprocess.CompletedProcess(command, 0, "", "")

    code = processar_cli.main(
        [
            "start",
            "--pendentes",
            "--participantes-json",
            json.dumps({event: ["Ana", "Bruno"]}),
        ],
        project_root=tmp_path,
        command_runner=fake_runner,
    )

    assert code == 0
    saved_jobs = list((tmp_path / "99_material/.processamento/jobs").glob("*.json"))
    assert len(saved_jobs) == 1
    saved = json.loads(saved_jobs[0].read_text(encoding="utf-8"))
    assert saved["events"] == [event]
    assert sum(command[1] == "submit" for command in calls) == 1


@pytest.mark.parametrize("participant_json", [None, "{}"])
def test_cli_start_pending_requires_complete_participant_map(
    tmp_path, monkeypatch, capsys, participant_json
):
    event = "2026_10_21_09_00_reuniao"
    project_with_event(tmp_path, event)
    monkeypatch.setattr(processar_cli, "_pending_events", lambda _: [event])
    args = ["start", "--pendentes"]
    if participant_json is not None:
        args.extend(["--participantes-json", participant_json])

    code = processar_cli.main(args, project_root=tmp_path, command_runner=lambda *_args, **_kwargs: None)

    assert code == 1
    assert "participante" in capsys.readouterr().err
    assert not list((tmp_path / "99_material/.processamento/jobs").glob("*.json"))


def test_cli_batch_nao_aceita_participante_sem_chave_de_evento(tmp_path, monkeypatch, capsys):
    event = "2026_10_21_09_00_reuniao"
    project_with_event(tmp_path, event)
    monkeypatch.setattr(processar_cli, "_pending_events", lambda _: [event])

    code = processar_cli.main(
        ["start", "--pendentes", "--participante", "Ana"],
        project_root=tmp_path,
        command_runner=lambda *_args, **_kwargs: None,
    )

    assert code == 1
    assert "participantes-json" in capsys.readouterr().err
    assert not list((tmp_path / "99_material/.processamento/jobs").glob("*.json"))


def test_cli_status_reports_interrupted_job_without_known_job_id(tmp_path, monkeypatch, capsys):
    event = "2026_10_21_09_00_reuniao"
    project_with_event(tmp_path, event)
    job = _create_job(tmp_path, [event])
    job["status"] = "running"
    job["launch_label"] = f"com.armel.gravador-processamento.{job['job_id']}"
    from processamento import save_job

    save_job(tmp_path, job)

    def missing_job(command, **kwargs):
        return subprocess.CompletedProcess(command, 113, "", "not loaded")

    code = processar_cli.main(["status"], project_root=tmp_path, command_runner=missing_job)

    assert code == 0
    result = json.loads(capsys.readouterr().out)
    assert result["jobs"][0]["status"] == "interrupted"
    assert "resume" in result["jobs"][0]["status_note"]


def test_cli_status_lists_active_jobs_before_recent_completed_jobs(tmp_path, capsys):
    event_one = "2026_10_21_09_00_ativo"
    event_two = "2026_10_21_10_00_concluido"
    project_with_event(tmp_path, event_one)
    second_audio = tmp_path / "99_material" / event_two / "audio"
    second_audio.mkdir(parents=True)
    (second_audio / f"{event_two}.wav").write_bytes(b"fixture")
    active = _create_job(tmp_path, [event_one])
    active["status"] = "running"
    active["launch_label"] = f"com.armel.gravador-processamento.{active['job_id']}"
    completed = _create_job(tmp_path, [event_two])
    completed["status"] = "completed"
    from processamento import save_job

    save_job(tmp_path, active)
    save_job(tmp_path, completed)

    def active_runner(command, **kwargs):
        return subprocess.CompletedProcess(command, 0, "active", "")

    code = processar_cli.main(["status"], project_root=tmp_path, command_runner=active_runner)

    assert code == 0
    result = json.loads(capsys.readouterr().out)
    assert result["jobs"][0]["job_id"] == active["job_id"]
    assert result["jobs"][0]["status"] == "running"


def test_cli_resume_by_event_reuses_latest_retryable_job(tmp_path):
    event = "2026_10_21_09_00_reuniao"
    project_with_event(tmp_path, event)
    job = _create_job(tmp_path, [event])
    job["status"] = "failed"
    job["error"] = "falha anterior"
    from processamento import save_job

    save_job(tmp_path, job)
    calls = []

    def fake_runner(command, **kwargs):
        calls.append(command)
        return subprocess.CompletedProcess(command, 0, "", "")

    code = processar_cli.main(["resume", "--evento", event], project_root=tmp_path, command_runner=fake_runner)

    assert code == 0
    assert len(list((tmp_path / "99_material/.processamento/jobs").glob("*.json"))) == 1
    assert sum(command[1] == "submit" for command in calls) == 1


def test_resume_por_evento_prefere_job_aguardando_revisao_a_rejeitado(tmp_path):
    event = "2026_10_21_09_00_reuniao"
    paused, _ = _paused_review_job(tmp_path, event)
    rejected = _create_job(tmp_path, [event])
    rejected["status"] = "rejected"
    rejected["created_at"] = "9999-12-31T23:59:59+00:00"
    save_job(tmp_path, rejected)
    calls = []

    code = processar_cli.main(
        [
            "resume",
            "--evento",
            event,
            "--speaker-map-json",
            json.dumps({
                "SPEAKER_00": {"kind": "participant", "name": "Participante"},
                "SPEAKER_01": {"kind": "incidental", "name": None},
            }),
        ],
        project_root=tmp_path,
        command_runner=lambda command, **kwargs: (
            calls.append(command) or subprocess.CompletedProcess(command, 0, "", "")
        ),
    )

    assert code == 0
    assert get_job_status(tmp_path, paused["job_id"])["status"] == "queued"
    assert get_job_status(tmp_path, rejected["job_id"])["status"] == "rejected"
    assert sum(command[1] == "submit" for command in calls) == 1


def test_cli_resume_migra_roster_ausente_em_job_legado(tmp_path):
    event = "2026_10_21_09_00_reuniao"
    project_with_event(tmp_path, event)
    job = _create_job(tmp_path, [event])
    job.pop("participants_by_event")
    job["events_state"][event].pop("participants")
    job["status"] = "interrupted"
    save_job(tmp_path, job)
    calls = []

    code = processar_cli.main(
        ["resume", "--job-id", job["job_id"], "--participante", "Ana"],
        project_root=tmp_path,
        command_runner=lambda command, **kwargs: (
            calls.append(command) or subprocess.CompletedProcess(command, 0, "", "")
        ),
    )

    saved = get_job_status(tmp_path, job["job_id"])
    assert code == 0
    assert saved["participants_by_event"] == {event: ["Ana"]}
    assert saved["events_state"][event]["participants"] == ["Ana"]
    assert sum(command[1] == "submit" for command in calls) == 1


def test_event_log_redacts_tokens(tmp_path):
    event = "2026_10_21_09_00_reuniao"
    project_with_event(tmp_path, event)

    _append_event_log(
        tmp_path,
        event,
        "diarizar",
        "Authorization: Bearer abcdef123456",
        "HUGGINGFACE_TOKEN=hf_abcdefghijklmnop",
    )

    log = (tmp_path / "99_material" / event / ".processamento/processamento.log").read_text()
    assert "[REDACTED]" in log
    assert "abcdef123456" not in log
    assert "hf_abcdefghijklmnop" not in log


def test_parallel_submissions_for_same_event_create_only_one_launchd_job(tmp_path):
    event = "2026_10_21_09_00_reuniao"
    project_with_event(tmp_path, event)
    first = _create_job(tmp_path, [event])
    second = _create_job(tmp_path, [event])
    active_labels = set()
    submitted_labels = []
    guard = threading.Lock()

    def fake_runner(command, **kwargs):
        if command[1] == "list":
            with guard:
                active = command[2] in active_labels
            return subprocess.CompletedProcess(command, 0 if active else 113, "", "")
        with guard:
            submitted_labels.append(command[3])
            active_labels.add(command[3])
        time.sleep(0.1)
        return subprocess.CompletedProcess(command, 0, "", "")

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [
            pool.submit(launch_job, tmp_path, job["job_id"], fake_runner)
            for job in (first, second)
        ]
        outcomes = []
        for future in futures:
            try:
                outcomes.append(future.result())
            except JobAlreadyRunning:
                outcomes.append("duplicate")

    assert len(submitted_labels) == 1
    assert outcomes.count("duplicate") == 1


@pytest.mark.skipif(os.environ.get("RUN_LAUNCHD_INTEGRATION") != "1", reason="requires explicit macOS launchd integration run")
def test_launchctl_worker_survives_return_from_submit(tmp_path):
    event = "2026_10_21_09_00_fixture"
    project_with_event(tmp_path, event)
    scripts_dir = tmp_path / "scripts"
    scripts_dir.mkdir()
    marker = tmp_path / "worker-finished.txt"
    worker = scripts_dir / "07_processar.py"
    worker.write_text(
        "import json, pathlib, sys, time\n"
        "root = pathlib.Path(__file__).resolve().parent.parent\n"
        "job_id = sys.argv[sys.argv.index('--job-id') + 1]\n"
        "job = json.loads((root / '99_material/.processamento/jobs' / f'{job_id}.json').read_text())\n"
        "marker = pathlib.Path(job['fixture_marker'])\n"
        "count = int(marker.read_text()) + 1 if marker.exists() else 1\n"
        "marker.write_text(str(count))\n",
        encoding="utf-8",
    )
    job = _create_job(tmp_path, [event])
    job["fixture_marker"] = str(marker)
    save_job(tmp_path, job)
    label = f"com.armel.gravador-processamento.{job['job_id']}"

    try:
        launch_job(tmp_path, job["job_id"])
        assert not marker.exists()
        visible_status = processar_cli._effective_status(
            tmp_path,
            get_job_status(tmp_path, job["job_id"]),
            subprocess.run,
        )
        assert visible_status["status"] in {"queued", "running"}
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline and not marker.exists():
            time.sleep(0.2)
        deadline = time.monotonic() + 13
        while time.monotonic() < deadline:
            time.sleep(0.1)
        assert marker.read_text(encoding="utf-8") == "1"
    finally:
        subprocess.run(["/bin/launchctl", "remove", label], check=False, capture_output=True, text=True)
