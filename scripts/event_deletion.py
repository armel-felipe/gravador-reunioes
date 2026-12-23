"""Confined, serialized deletion of inactive event folders."""

from __future__ import annotations

import os
import stat
import uuid
from pathlib import Path

try:
    from scripts.pendentes import eventos_pendentes
    from scripts.job_status import list_recent_job_statuses
    from scripts.processamento import (
        JobAlreadyRunning,
        _material_root,
        event_lock,
        stage_output_path,
        submission_lock,
        validate_event_name,
        validate_stage_output,
    )
except ModuleNotFoundError:  # Direct execution from scripts/ uses top-level imports.
    from pendentes import eventos_pendentes
    from job_status import list_recent_job_statuses
    from processamento import (
        JobAlreadyRunning,
        _material_root,
        event_lock,
        stage_output_path,
        submission_lock,
        validate_event_name,
        validate_stage_output,
    )


ACTIVE_STATUSES = {"queued", "running", "awaiting_speaker_review"}
MAX_DASHBOARD_JOBS = 20


def _has_symlink_component(path: Path) -> bool:
    current = Path(path.anchor)
    for component in path.parts[1:]:
        current /= component
        try:
            if stat.S_ISLNK(current.lstat().st_mode):
                return True
        except FileNotFoundError:
            return False
    return False


def _validated_event_directory(project_root: Path, event: str) -> tuple[Path, Path]:
    event = validate_event_name(event)
    if event == ".processamento" or event.startswith("."):
        raise ValueError("diretório reservado não pode ser excluído como evento")
    material_root = _material_root(project_root)
    material_root = Path(os.path.abspath(material_root))
    if (
        _has_symlink_component(material_root)
        or material_root.is_symlink()
        or not material_root.is_dir()
    ):
        raise ValueError("raiz de material inválida ou link simbólico")
    control_dir = material_root / ".processamento"
    submit_lock = control_dir / "submit.lock"
    if (
        control_dir.is_symlink()
        or (control_dir.exists() and not control_dir.is_dir())
        or submit_lock.is_symlink()
    ):
        raise ValueError("diretório de controle do material inválido")
    resolved_root = material_root.resolve(strict=True)
    event_dir = material_root / event
    if event_dir.is_symlink():
        raise ValueError("pasta do evento não pode ser um link simbólico")
    try:
        resolved_event = event_dir.resolve(strict=True)
    except FileNotFoundError:
        raise FileNotFoundError(f"evento não encontrado: {event}") from None
    if not resolved_event.is_relative_to(resolved_root) or resolved_event == resolved_root:
        raise ValueError("pasta do evento está fora da raiz de material")
    if not event_dir.is_dir():
        raise FileNotFoundError(f"evento não encontrado: {event}")
    event_control_dir = event_dir / ".processamento"
    worker_lock = event_control_dir / "worker.lock"
    if (
        event_control_dir.is_symlink()
        or (event_control_dir.exists() and not event_control_dir.is_dir())
        or worker_lock.is_symlink()
    ):
        raise ValueError("diretório ou lock de controle do evento inválido")
    return material_root, event_dir


def _event_has_audio(event_dir: Path, event: str) -> bool:
    audio_dir = event_dir / "audio"
    wav = audio_dir / f"{event}.wav"
    if audio_dir.is_symlink() or wav.is_symlink() or not wav.is_file():
        return False
    try:
        return wav.resolve().is_relative_to(event_dir.resolve())
    except OSError:
        return False


def _event_has_valid_notes(project_root: Path, event: str, event_dir: Path) -> bool:
    try:
        notes = stage_output_path(project_root, event, "notas")
        return (
            not notes.is_symlink()
            and notes.resolve().is_relative_to(event_dir.resolve())
            and validate_stage_output("notas", notes)
        )
    except (OSError, UnicodeDecodeError, ValueError):
        return False


def _assert_event_is_current_card(project_root: Path, event: str) -> None:
    result = list_recent_job_statuses(
        project_root, limit=MAX_DASHBOARD_JOBS
    )
    if result["warnings"]:
        raise ValueError(
            "não foi possível validar os eventos atuais; exclusão recusada"
        )
    _, event_dir = _validated_event_directory(project_root, event)
    for job in result["jobs"]:
        if event not in job.get("events", []):
            continue
        state = job.get("events_state", {}).get(event, {})
        if job.get("status") in ACTIVE_STATUSES:
            return
        if (
            isinstance(state, dict)
            and isinstance(state.get("audio_retention"), dict)
            and state["audio_retention"].get("status") == "removed"
        ):
            return
        if _event_has_audio(event_dir, event) or _event_has_valid_notes(
            project_root, event, event_dir
        ):
            return

    material_root = _material_root(project_root)
    if event in eventos_pendentes(str(material_root)):
        return
    raise ValueError("evento não corresponde a um card atual")


def _assert_event_is_inactive(project_root: Path, event: str) -> None:
    result = list_recent_job_statuses(project_root, limit=None)
    if result["warnings"]:
        raise ValueError(
            "não foi possível validar todos os manifestos de jobs; exclusão recusada"
        )
    for job in result["jobs"]:
        if event not in job.get("events", []):
            continue
        state = job.get("events_state", {}).get(event, {})
        if (
            job.get("status") in ACTIVE_STATUSES
            or state.get("status") in ACTIVE_STATUSES
        ):
            raise JobAlreadyRunning(
                f"evento pertence a um job ativo ou aguardando revisão: {event}"
            )


def _assert_directory_entry_matches(parent_fd: int, name: str, directory_fd: int) -> None:
    try:
        entry = os.stat(name, dir_fd=parent_fd, follow_symlinks=False)
        opened = os.fstat(directory_fd)
    except OSError as error:
        raise ValueError(f"identidade do evento mudou: {name}") from error
    if (
        not stat.S_ISDIR(entry.st_mode)
        or entry.st_dev != opened.st_dev
        or entry.st_ino != opened.st_ino
    ):
        raise ValueError(f"identidade do evento mudou: {name}")


def _remove_directory_contents(directory_fd: int) -> None:
    directory_flags = (
        os.O_RDONLY
        | getattr(os, "O_DIRECTORY", 0)
        | getattr(os, "O_NOFOLLOW", 0)
        | getattr(os, "O_CLOEXEC", 0)
    )
    for name in os.listdir(directory_fd):
        try:
            entry = os.stat(name, dir_fd=directory_fd, follow_symlinks=False)
        except FileNotFoundError:
            continue
        if stat.S_ISDIR(entry.st_mode):
            try:
                child_fd = os.open(name, directory_flags, dir_fd=directory_fd)
            except OSError as error:
                raise ValueError(f"conteúdo do evento foi substituído: {name}") from error
            try:
                opened = os.fstat(child_fd)
                if (entry.st_dev, entry.st_ino) != (opened.st_dev, opened.st_ino):
                    raise ValueError(f"conteúdo do evento foi substituído: {name}")
                _remove_directory_contents(child_fd)
                _assert_directory_entry_matches(directory_fd, name, child_fd)
                os.rmdir(name, dir_fd=directory_fd)
            finally:
                os.close(child_fd)
        else:
            os.unlink(name, dir_fd=directory_fd)


def delete_event_folder(
    project_root: Path, event: str, confirmation: str
) -> dict:
    """Permanently remove one configured material event after typed confirmation."""
    if type(confirmation) is not str or confirmation != "EXCLUIR":
        raise ValueError("confirmação inválida: digite EXCLUIR")
    event = validate_event_name(event)
    project_root = Path(project_root).resolve()
    # Check before submission_lock creates its lock file beneath material_root.
    _validated_event_directory(project_root, event)

    # Both job creation/submission and this destructive action share this lock.
    with submission_lock(project_root) as submission_guard:
        _, event_dir = _validated_event_directory(project_root, event)
        # Reject arbitrary material directories before event_lock creates a
        # control directory inside the target. Revalidate after acquiring it
        # below to close the race with workers and capture.
        _assert_event_is_current_card(project_root, event)
        with event_lock(project_root, event) as event_guard:
            # Revalidate after taking the event lock, before inspecting jobs or data.
            material_root, event_dir = _validated_event_directory(project_root, event)
            _assert_event_is_current_card(project_root, event)
            _assert_event_is_inactive(project_root, event)
            submission_guard.assert_current()
            event_guard.assert_current()
            root_fd = event_guard.event_parent_fd
            event_fd = event_guard.event_fd
            if (
                root_fd is None
                or event_fd is None
                or event_guard.event_name != event
            ):
                raise ValueError("lock do evento sem raiz de material verificada")
            _assert_directory_entry_matches(root_fd, event, event_fd)
            quarantine_name = f".{event}.deleting-{uuid.uuid4().hex}"
            os.rename(
                event,
                quarantine_name,
                src_dir_fd=root_fd,
                dst_dir_fd=root_fd,
            )
            quarantined = True
            try:
                try:
                    _assert_directory_entry_matches(
                        root_fd, quarantine_name, event_fd
                    )
                except ValueError:
                    # A swapped-in directory was moved aside, not deleted.
                    try:
                        os.stat(event, dir_fd=root_fd, follow_symlinks=False)
                    except FileNotFoundError:
                        os.rename(
                            quarantine_name,
                            event,
                            src_dir_fd=root_fd,
                            dst_dir_fd=root_fd,
                        )
                        quarantined = False
                    raise

                control_fd = event_guard.control_fd
                lock_fd = event_guard._descriptors[-1]
                _assert_directory_entry_matches(event_fd, ".processamento", control_fd)
                lock_entry = os.stat(
                    "worker.lock",
                    dir_fd=control_fd,
                    follow_symlinks=False,
                )
                lock_opened = os.fstat(lock_fd)
                if (
                    not stat.S_ISREG(lock_entry.st_mode)
                    or (lock_entry.st_dev, lock_entry.st_ino)
                    != (lock_opened.st_dev, lock_opened.st_ino)
                ):
                    raise ValueError("identidade do lock do evento mudou")

                _remove_directory_contents(event_fd)
                submission_guard.assert_current()
                _assert_directory_entry_matches(
                    root_fd, quarantine_name, event_fd
                )
                os.rmdir(quarantine_name, dir_fd=root_fd)
                quarantined = False
            finally:
                if quarantined:
                    try:
                        _assert_directory_entry_matches(
                            root_fd, quarantine_name, event_fd
                        )
                        os.stat(event, dir_fd=root_fd, follow_symlinks=False)
                    except FileNotFoundError:
                        os.rename(
                            quarantine_name,
                            event,
                            src_dir_fd=root_fd,
                            dst_dir_fd=root_fd,
                        )
                    except (OSError, ValueError):
                        # Preserve any concurrently installed entry; never
                        # recursively remove a name that failed inode checks.
                        pass
            # Reconciliation persists per-event tombstones without rewriting history.
            list_recent_job_statuses(project_root, limit=None)

    return {"event": event, "status": "deleted"}
