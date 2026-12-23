"""Durable, on-demand orchestration for recording processing jobs."""

from __future__ import annotations

import fcntl
import errno
import hashlib
import json
import os
import re
import shlex
import shutil
import stat
import subprocess
import sys
import uuid
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Optional

import yaml


STAGES = ("transcrever", "diarizar", "fundir", "mapear", "revisar_falantes", "alinhar", "notas")
_LOG_REDACTIONS = (
    (re.compile(r"(?i)(authorization\s*:\s*bearer\s+)[^\s]+"), r"\1[REDACTED]"),
    (re.compile(r"\bhf_[A-Za-z0-9]{10,}\b"), "[REDACTED]"),
    (re.compile(r"(?i)((?:api[_-]?key|token)\s*[:=]\s*)['\"]?[^\s,'\"]+"), r"\1[REDACTED]"),
)


class JobAlreadyRunning(RuntimeError):
    """Raised when an event is already locked by another worker."""


class LockIdentityChanged(ValueError):
    """Raised when a lock's directory entry no longer names its held inode."""


def validate_event_name(name: str) -> str:
    if not isinstance(name, str) or not name or name in {".", ".."}:
        raise ValueError("nome de evento inválido")
    if "/" in name or "\\" in name or Path(name).name != name:
        raise ValueError("nome de evento não pode conter caminho")
    return name


def validate_model_override(model: Optional[str]) -> Optional[str]:
    if model is None:
        return None
    if not isinstance(model, str) or not model.strip() or len(model) > 256:
        raise ValueError("identificador de modelo inválido")
    if any(ord(character) < 32 for character in model):
        raise ValueError("identificador de modelo contém caracteres de controle")
    return model


def validate_participants(participants: list[str]) -> list[str]:
    if not isinstance(participants, list) or not participants:
        raise ValueError("informe pelo menos um participante")
    normalized = []
    for participant in participants:
        if not isinstance(participant, str) or not participant.strip():
            raise ValueError("nome de participante inválido")
        name = participant.strip()
        if name in normalized:
            raise ValueError("a lista de participantes contém duplicatas")
        normalized.append(name)
    return normalized


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _material_root(project_root: Path) -> Path:
    config_path = Path(project_root) / "config.yaml"
    if not config_path.is_file():
        raise FileNotFoundError(f"config.yaml não encontrado em {project_root}")
    config = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
    configured = Path(config.get("caminhos", {}).get("material_dir", "99_material"))
    return configured if configured.is_absolute() else Path(project_root) / configured


def jobs_root(project_root: Path) -> Path:
    return _material_root(project_root) / ".processamento" / "jobs"


def event_state_path(project_root: Path, event: str) -> Path:
    return _material_root(project_root) / validate_event_name(event) / ".processamento" / "state.json"


def stage_output_path(project_root: Path, event: str, stage: str) -> Path:
    event_dir = _material_root(project_root) / validate_event_name(event)
    transcriptions = event_dir / "transcricoes"
    temporary = transcriptions / "_tmp"
    paths = {
        "transcrever": temporary / f"{event}_transcricao.json",
        "diarizar": temporary / f"{event}_diarizacao.json",
        "fundir": temporary / f"{event}_diarizacao_fundida.json",
        "mapear": temporary / f"{event}_mapa_voz.json",
        "revisar_falantes": temporary / f"{event}_revisao_falantes.json",
        "alinhar": transcriptions / f"{event}.md",
        "notas": event_dir / "notas" / f"{event}.md",
    }
    try:
        return paths[stage]
    except KeyError as error:
        raise ValueError(f"etapa desconhecida: {stage}") from error


def _atomic_write_json_at(directory_fd: int, name: str, value: dict) -> None:
    if not name or name in {".", ".."} or os.sep in name:
        raise ValueError("nome de arquivo inválido")
    temporary_name = f".{name}.{uuid.uuid4().hex}.tmp"
    temporary_fd = None
    temporary_created = False
    try:
        temporary_fd = os.open(
            temporary_name,
            os.O_WRONLY
            | os.O_CREAT
            | os.O_EXCL
            | getattr(os, "O_NOFOLLOW", 0)
            | getattr(os, "O_CLOEXEC", 0),
            0o600,
            dir_fd=directory_fd,
        )
        temporary_created = True
        payload = (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode(
            "utf-8"
        )
        remaining = memoryview(payload)
        while remaining:
            written = os.write(temporary_fd, remaining)
            remaining = remaining[written:]
        os.fsync(temporary_fd)
        os.replace(
            temporary_name,
            name,
            src_dir_fd=directory_fd,
            dst_dir_fd=directory_fd,
        )
        temporary_created = False
        os.fsync(directory_fd)
    finally:
        if temporary_fd is not None:
            if temporary_created:
                try:
                    current = os.stat(
                        temporary_name,
                        dir_fd=directory_fd,
                        follow_symlinks=False,
                    )
                    opened = os.fstat(temporary_fd)
                    if (current.st_dev, current.st_ino) == (
                        opened.st_dev,
                        opened.st_ino,
                    ):
                        os.unlink(temporary_name, dir_fd=directory_fd)
                except FileNotFoundError:
                    pass
            os.close(temporary_fd)


def _atomic_write_json(destination: Path, value: dict) -> None:
    parent_fd, descriptors, _ = _open_directory_chain(destination.parent, create=True)
    try:
        _atomic_write_json_at(parent_fd, destination.name, value)
    finally:
        for descriptor in reversed(descriptors):
            os.close(descriptor)


def _atomic_write_json_beneath(
    directory_fd: int, relative_path: Path, value: dict
) -> None:
    relative_path = Path(relative_path)
    if relative_path.is_absolute() or any(
        part in {"", ".", ".."} for part in relative_path.parts
    ):
        raise ValueError("caminho relativo inválido")
    descriptors = []
    parent_fd = directory_fd
    try:
        for part in relative_path.parts[:-1]:
            child_fd = _secure_directory_open(parent_fd, part, create=False)
            descriptors.append(child_fd)
            parent_fd = child_fd
        _atomic_write_json_at(parent_fd, relative_path.name, value)
    finally:
        for descriptor in reversed(descriptors):
            os.close(descriptor)


def _unlink_file_beneath(directory_fd: int, relative_path: Path) -> None:
    relative_path = Path(relative_path)
    if relative_path.is_absolute() or any(
        part in {"", ".", ".."} for part in relative_path.parts
    ):
        raise ValueError("caminho relativo inválido")
    descriptors = []
    parent_fd = directory_fd
    try:
        for part in relative_path.parts[:-1]:
            try:
                child_fd = _secure_directory_open(parent_fd, part, create=False)
            except ValueError as error:
                if isinstance(error.__cause__, FileNotFoundError):
                    return
                raise
            descriptors.append(child_fd)
            parent_fd = child_fd
        try:
            os.unlink(relative_path.name, dir_fd=parent_fd)
        except FileNotFoundError:
            pass
    finally:
        for descriptor in reversed(descriptors):
            os.close(descriptor)


def create_job(
    project_root: Path,
    events: list[str],
    participants_by_event: dict[str, list[str]],
    model_override: Optional[str] = None,
) -> dict:
    with submission_lock(project_root) as lock_guard:
        lock_guard.assert_current()
        return _create_job_locked(
            project_root,
            events,
            participants_by_event,
            model_override,
            lock_guard=lock_guard,
        )


def _create_job_locked(
    project_root: Path,
    events: list[str],
    participants_by_event: dict[str, list[str]],
    model_override: Optional[str] = None,
    lock_guard: _LockGuard | None = None,
) -> dict:
    model_override = validate_model_override(model_override)
    if not events:
        raise ValueError("nenhum evento para processar")
    names = [validate_event_name(event) for event in events]
    if len(set(names)) != len(names):
        raise ValueError("a lista de eventos contém duplicatas")
    if not isinstance(participants_by_event, dict) or set(participants_by_event) != set(names):
        raise ValueError("informe participantes para cada evento selecionado")
    participants = {
        event: validate_participants(participants_by_event[event])
        for event in names
    }
    material_root = _material_root(project_root)
    for event in names:
        event_dir = material_root / event
        audio_dir = event_dir / "audio"
        if not event_dir.is_dir() or not list(audio_dir.glob("*.wav")):
            raise ValueError(f"evento sem áudio WAV: {event}")

    now = _now()
    job_id = uuid.uuid4().hex
    job = {
        "job_id": job_id,
        "events": names,
        "participants_by_event": participants,
        "model_override": model_override,
        "status": "queued",
        "created_at": now,
        "updated_at": now,
        "events_state": {
            event: {
                "status": "queued",
                "participants": participants[event].copy(),
                "current_stage": None,
                "completed_stages": [],
                "started_at": None,
                "updated_at": now,
                "finished_at": None,
                "error": None,
            }
            for event in names
        },
    }
    save_job(project_root, job, lock_guard=lock_guard)
    return job


def load_job(project_root: Path, job_id: str) -> dict:
    if not job_id or any(char not in "0123456789abcdef" for char in job_id.lower()):
        raise ValueError("identificador de job inválido")
    path = jobs_root(project_root) / f"{job_id}.json"
    if not path.is_file():
        raise FileNotFoundError(f"job não encontrado: {job_id}")
    return json.loads(path.read_text(encoding="utf-8"))


def list_jobs(project_root: Path) -> list:
    root = jobs_root(project_root)
    if not root.exists():
        return []
    jobs = [json.loads(path.read_text(encoding="utf-8")) for path in root.glob("*.json")]
    return sorted(jobs, key=lambda job: job.get("created_at", ""), reverse=True)


def save_job(
    project_root: Path, job: dict, lock_guard: _LockGuard | None = None
) -> None:
    job["updated_at"] = _now()
    if lock_guard is not None:
        lock_guard.assert_current()
        if lock_guard.material_fd is None:
            raise LockIdentityChanged("lock sem raiz de material")
        if lock_guard.event_fd is None:
            if lock_guard.control_fd is None:
                raise LockIdentityChanged("lock de submissão sem controle")
            control_fd = lock_guard.control_fd
            close_control_fd = False
        else:
            control_fd = _secure_directory_open(
                lock_guard.material_fd, ".processamento", create=True
            )
            close_control_fd = True
        jobs_fd = None
        try:
            jobs_fd = _secure_directory_open(control_fd, "jobs", create=True)
            _atomic_write_json_at(jobs_fd, f"{job['job_id']}.json", job)
        finally:
            if jobs_fd is not None:
                os.close(jobs_fd)
            if close_control_fd:
                os.close(control_fd)
        lock_guard.assert_current()
        return
    _atomic_write_json(jobs_root(project_root) / f"{job['job_id']}.json", job)


def get_job_status(project_root: Path, job_id: str) -> dict:
    return load_job(project_root, job_id)


class _LockGuard:
    """Own open lock descriptors and verify their names still identify them."""

    def __init__(self, descriptors: list[int], entries: list[tuple]):
        self._descriptors = descriptors
        self._entries = entries
        self._locked = False
        self.material_fd: int | None = None
        self.control_fd: int | None = None
        self.event_fd: int | None = None
        self.event_parent_fd: int | None = None
        self.event_name: str | None = None

    def assert_current(self) -> None:
        for parent_fd, name, child_fd, kind, description in self._entries:
            try:
                current = os.stat(name, dir_fd=parent_fd, follow_symlinks=False)
                opened = os.fstat(child_fd)
            except OSError as error:
                raise LockIdentityChanged(
                    f"identidade do lock mudou: {description}"
                ) from error
            correct_type = (
                stat.S_ISDIR(current.st_mode)
                if kind == "directory"
                else stat.S_ISREG(current.st_mode)
            )
            if (
                not correct_type
                or current.st_dev != opened.st_dev
                or current.st_ino != opened.st_ino
            ):
                raise LockIdentityChanged(f"identidade do lock mudou: {description}")

    def close(self) -> None:
        if self._locked:
            try:
                fcntl.flock(self._descriptors[-1], fcntl.LOCK_UN)
            except OSError:
                pass
            self._locked = False
        for descriptor in reversed(self._descriptors):
            try:
                os.close(descriptor)
            except OSError:
                pass
        self._descriptors.clear()


def _secure_directory_open(parent_fd: int, name: str, create: bool) -> int:
    flags = (
        os.O_RDONLY
        | getattr(os, "O_DIRECTORY", 0)
        | getattr(os, "O_NOFOLLOW", 0)
        | getattr(os, "O_CLOEXEC", 0)
    )
    try:
        return os.open(name, flags, dir_fd=parent_fd)
    except FileNotFoundError as error:
        if not create:
            raise ValueError(f"diretório de lock inexistente: {name}") from error
        try:
            os.mkdir(name, 0o755, dir_fd=parent_fd)
        except FileExistsError:
            pass
        try:
            return os.open(name, flags, dir_fd=parent_fd)
        except OSError as open_error:
            raise ValueError(
                f"diretório de lock inválido ou substituído: {name}"
            ) from open_error
    except OSError as error:
        if error.errno in {errno.ELOOP, errno.ENOTDIR}:
            raise ValueError(f"diretório de lock inválido: {name}") from error
        raise


def _open_directory_chain(path: Path, create: bool) -> tuple[int, list[int], list[tuple]]:
    absolute = Path(os.path.abspath(os.fspath(path)))
    if absolute.parts[:2] == (os.sep, "var"):
        canonical_var = Path(os.path.realpath(os.sep + "var"))
        absolute = canonical_var.joinpath(*absolute.parts[2:])
    flags = (
        os.O_RDONLY
        | getattr(os, "O_DIRECTORY", 0)
        | getattr(os, "O_NOFOLLOW", 0)
        | getattr(os, "O_CLOEXEC", 0)
    )
    descriptor = os.open(absolute.anchor, flags)
    descriptors = [descriptor]
    entries = []
    parent_fd = descriptor
    try:
        for name in absolute.parts[1:]:
            child_fd = _secure_directory_open(parent_fd, name, create=create)
            entries.append((parent_fd, name, child_fd, "directory", str(absolute)))
            descriptors.append(child_fd)
            parent_fd = child_fd
        return parent_fd, descriptors, entries
    except BaseException:
        for opened_fd in reversed(descriptors):
            try:
                os.close(opened_fd)
            except OSError:
                pass
        raise


def _append_directory_entry(
    descriptors: list[int],
    entries: list[tuple],
    parent_fd: int,
    name: str,
    create: bool,
    description: str,
) -> int:
    child_fd = _secure_directory_open(parent_fd, name, create=create)
    descriptors.append(child_fd)
    entries.append((parent_fd, name, child_fd, "directory", description))
    return child_fd


def _append_lock_file(
    descriptors: list[int],
    entries: list[tuple],
    parent_fd: int,
    name: str,
    description: str,
) -> int:
    flags = (
        os.O_RDWR
        | os.O_CREAT
        | getattr(os, "O_NOFOLLOW", 0)
        | getattr(os, "O_NONBLOCK", 0)
        | getattr(os, "O_CLOEXEC", 0)
    )
    try:
        lock_fd = os.open(name, flags, 0o600, dir_fd=parent_fd)
    except OSError as error:
        if error.errno in {errno.ELOOP, errno.ENOTDIR, errno.ENOENT}:
            raise ValueError(f"arquivo de lock inválido ou substituído: {name}") from error
        raise
    if not stat.S_ISREG(os.fstat(lock_fd).st_mode):
        os.close(lock_fd)
        raise ValueError(f"arquivo de lock não é regular: {name}")
    descriptors.append(lock_fd)
    entries.append((parent_fd, name, lock_fd, "file", description))
    return lock_fd


def _lock_guard(
    directory_path: Path,
    lock_name: str,
    description: str,
    *,
    create_path: bool,
    create_control: bool,
    control_name: str,
    nonblocking: bool,
    conflict_message: str,
    event_parent_fd: int | None = None,
    event_name: str | None = None,
) -> _LockGuard:
    descriptors: list[int] = []
    guard = None
    try:
        directory_fd, descriptors, entries = _open_directory_chain(
            directory_path, create=create_path
        )
        if control_name:
            control_fd = _append_directory_entry(
                descriptors,
                entries,
                directory_fd,
                control_name,
                create=create_control,
                description=f"{description}/{control_name}",
            )
        else:
            control_fd = directory_fd
        lock_fd = _append_lock_file(
            descriptors,
            entries,
            control_fd,
            lock_name,
            f"{description}/{control_name}/{lock_name}" if control_name else lock_name,
        )
        guard = _LockGuard(descriptors, entries)
        guard.material_fd = directory_fd
        guard.control_fd = control_fd
        guard.event_parent_fd = event_parent_fd
        guard.event_name = event_name
        lock_flags = fcntl.LOCK_EX | (fcntl.LOCK_NB if nonblocking else 0)
        try:
            fcntl.flock(lock_fd, lock_flags)
        except BlockingIOError as error:
            raise JobAlreadyRunning(conflict_message) from error
        guard._locked = True
        guard.assert_current()
        return guard
    except BaseException:
        if guard is not None:
            guard.close()
        else:
            for opened_fd in reversed(descriptors):
                try:
                    os.close(opened_fd)
                except OSError:
                    pass
        raise


@contextmanager
def submission_lock(project_root: Path):
    """Serialize job submission and destructive event-folder changes."""
    project_root = Path(project_root).resolve()
    guard = _lock_guard(
        _material_root(project_root),
        "submit.lock",
        "lock de submissão",
        create_path=True,
        create_control=True,
        control_name=".processamento",
        nonblocking=False,
        conflict_message="lock de submissão ocupado",
    )
    try:
        yield guard
    finally:
        guard.close()


def launch_job(project_root: Path, job_id: str, command_runner=subprocess.run) -> dict:
    project_root = Path(project_root).resolve()
    with submission_lock(project_root) as lock_guard:
        lock_guard.assert_current()
        return _launch_job_locked(
            project_root, job_id, command_runner, lock_guard=lock_guard
        )


def _runnable_job_events(job: dict) -> list:
    events = job.get("events", [])
    states = job.get("events_state")
    if not isinstance(states, dict):
        states = {}

    runnable = []
    for event in events:
        state = states.get(event, {}) if isinstance(event, str) else {}
        if not isinstance(state, dict):
            state = {}
        if state.get("status") == "deleted":
            continue
        retention = state.get("audio_retention")
        if (
            state.get("status") == "completed"
            and isinstance(retention, dict)
            and retention.get("status") == "removed"
        ):
            continue
        runnable.append(event)
    return runnable


def _terminal_status_without_runnable_events(job: dict) -> str:
    states = job.get("events_state")
    if not isinstance(states, dict):
        states = {}
    event_states = [
        states.get(event, {}).get("status")
        for event in job.get("events", [])
        if isinstance(event, str) and isinstance(states.get(event, {}), dict)
    ]
    if event_states and all(status == "deleted" for status in event_states):
        return "deleted"
    if event_states and all(status in {"completed", "deleted"} for status in event_states):
        return (
            "completed"
            if all(status == "completed" for status in event_states)
            else "completed_with_errors"
        )
    return "completed_with_errors"


def _launch_job_locked(
    project_root: Path,
    job_id: str,
    command_runner,
    lock_guard: _LockGuard | None = None,
) -> dict:
    project_root = Path(project_root).resolve()
    if lock_guard is not None:
        lock_guard.assert_current()
    job = load_job(project_root, job_id)
    runnable_events = _runnable_job_events(job)
    if not runnable_events:
        job["status"] = _terminal_status_without_runnable_events(job)
        job["finished_at"] = _now()
        job["error"] = None
        save_job(project_root, job, lock_guard=lock_guard)
        return job

    material_root = _material_root(project_root)
    resolved_material_root = material_root.resolve()
    missing_audio = None
    for event in runnable_events:
        try:
            event = validate_event_name(event)
        except ValueError:
            missing_audio = str(event)
            break
        event_dir = material_root / event
        audio_dir = event_dir / "audio"
        if (
            event_dir.is_symlink()
            or not event_dir.is_dir()
            or not event_dir.resolve().is_relative_to(resolved_material_root)
            or audio_dir.is_symlink()
            or not audio_dir.is_dir()
            or not any(
                wav.is_file() and not wav.is_symlink()
                for wav in audio_dir.glob("*.wav")
            )
        ):
            missing_audio = event
            break
    if missing_audio is not None:
        error = f"evento sem áudio WAV: {missing_audio}"
        job["status"] = "rejected"
        job["finished_at"] = _now()
        job["error"] = error
        states = job.get("events_state")
        if isinstance(states, dict):
            for state in states.values():
                if isinstance(state, dict) and state.get("status") == "queued":
                    state["status"] = "rejected"
                    state["finished_at"] = _now()
                    state["error"] = error
        save_job(project_root, job, lock_guard=lock_guard)
        raise ValueError(error)

    for existing in list_jobs(project_root):
        if existing["job_id"] == job_id:
            continue
        if existing.get("status") not in {"queued", "running", "awaiting_speaker_review"}:
            continue
        overlapping = set(existing.get("events", [])) & set(job["events"])
        if not overlapping:
            continue
        label = existing.get("launch_label")
        active = False
        if existing.get("status") == "awaiting_speaker_review":
            active = True
        elif label:
            if lock_guard is not None:
                lock_guard.assert_current()
            check = command_runner(
                ["/bin/launchctl", "list", label],
                check=False,
                capture_output=True,
                text=True,
            )
            active = check.returncode == 0
        if active:
            job["status"] = "rejected"
            job["finished_at"] = _now()
            job["error"] = "evento já pertence a um job ativo"
            save_job(project_root, job, lock_guard=lock_guard)
            raise JobAlreadyRunning(f"já existe job ativo para: {', '.join(sorted(overlapping))}")
        existing["status"] = "interrupted"
        existing["finished_at"] = _now()
        existing["error"] = "job não está mais registrado no launchd; pode ser retomado"
        save_job(project_root, existing, lock_guard=lock_guard)

    label = f"com.armel.gravador-processamento.{job_id}"
    log_path = jobs_root(project_root) / f"{job_id}.log"
    worker = project_root / "scripts" / "07_processar.py"
    # Keep the venv's bin/python path; resolve() would follow its symlink out
    # of the virtual environment and could lose installed pipeline packages.
    python = Path(sys.executable).absolute()
    shell_command = (
        f"cd {shlex.quote(str(project_root))} && {shlex.quote(str(python))} "
        f"{shlex.quote(str(worker))} run --job-id {shlex.quote(job_id)} "
        f">> {shlex.quote(str(log_path))} 2>&1; worker_status=$?; "
        f"/bin/launchctl remove {shlex.quote(label)} >/dev/null 2>&1; "
        f"exit \"$worker_status\""
    )
    job["launch_label"] = label
    job["status"] = "queued"
    job["error"] = None
    save_job(project_root, job, lock_guard=lock_guard)
    if lock_guard is not None:
        lock_guard.assert_current()
    completed = command_runner(
        ["/bin/launchctl", "submit", "-l", label, "--", "/bin/bash", "-lc", shell_command],
        check=False,
        capture_output=True,
        text=True,
    )
    if completed.returncode != 0:
        job["status"] = "failed"
        job["finished_at"] = _now()
        job["error"] = "launchctl submit falhou"
        save_job(project_root, job, lock_guard=lock_guard)
        detail = (completed.stderr or completed.stdout or "").strip()
        raise RuntimeError(f"launchctl submit falhou: {detail[:300]}")
    return job


def validate_stage_output(stage: str, output: Path) -> bool:
    if not output.is_file() or output.stat().st_size == 0:
        return False
    if stage in {"transcrever", "diarizar", "fundir"}:
        try:
            data = json.loads(output.read_text(encoding="utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return False
        if not isinstance(data, list) or not data:
            return False
        if stage == "fundir":
            audit_path = output.with_name(
                output.name.replace("_diarizacao_fundida.json", "_fusao.json")
            )
            try:
                audit = json.loads(audit_path.read_text(encoding="utf-8"))
            except (OSError, UnicodeDecodeError, json.JSONDecodeError):
                return False
            return (
                isinstance(audit, dict)
                and audit.get("schema_version") == 2
                and isinstance(audit.get("candidatos"), list)
            )
        return True
    if stage == "mapear":
        try:
            data = json.loads(output.read_text(encoding="utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return False
        return isinstance(data, dict) and data.get("status") in {"matched", "unknown"}
    if stage == "revisar_falantes":
        try:
            data = json.loads(output.read_text(encoding="utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return False
        if (
            not isinstance(data, dict)
            or data.get("status") not in {"awaiting_confirmation", "confirmed"}
            or not isinstance(data.get("speakers"), list)
            or not data["speakers"]
            or any(
                not isinstance(speaker, dict)
                or not isinstance(speaker.get("speaker"), str)
                or not speaker["speaker"]
                for speaker in data["speakers"]
            )
        ):
            return False
        ids = [speaker["speaker"] for speaker in data["speakers"]]
        if len(ids) != len(set(ids)):
            return False
        if data.get("status") == "confirmed":
            from revisao_falantes import validar_mapa_confirmado

            try:
                validar_mapa_confirmado(
                    data.get("confirmed_map"),
                    set(ids),
                    data.get("participants"),
                )
            except (TypeError, ValueError):
                return False
        return True
    if stage in {"alinhar", "notas"}:
        return bool(output.read_text(encoding="utf-8").strip())
    raise ValueError(f"etapa desconhecida: {stage}")


def _event_log_path(project_root: Path, event: str) -> Path:
    return event_state_path(project_root, event).with_name("processamento.log")


def _append_event_log(
    project_root: Path,
    event: str,
    stage: str,
    stdout: str,
    stderr: str,
    lock_guard: _LockGuard | None = None,
) -> None:
    log_path = _event_log_path(project_root, event)
    text = f"\n[{_now()}] etapa={stage}\n"
    if stdout:
        safe_stdout = _sanitize_log_text(stdout)
        text += safe_stdout
        if not safe_stdout.endswith("\n"):
            text += "\n"
    if stderr:
        text += "[stderr]\n"
        safe_stderr = _sanitize_log_text(stderr)
        text += safe_stderr
        if not safe_stderr.endswith("\n"):
            text += "\n"

    if lock_guard is not None:
        lock_guard.assert_current()
        parent_fd = lock_guard.control_fd
        if parent_fd is None:
            raise LockIdentityChanged("lock do evento sem diretório de controle")
        descriptors = []
    else:
        parent_fd, descriptors, _ = _open_directory_chain(
            log_path.parent, create=True
        )

    log_fd = None
    try:
        try:
            log_fd = os.open(
                log_path.name,
                os.O_WRONLY
                | os.O_APPEND
                | os.O_CREAT
                | getattr(os, "O_NOFOLLOW", 0)
                | getattr(os, "O_CLOEXEC", 0),
                0o600,
                dir_fd=parent_fd,
            )
        except OSError as error:
            if error.errno in {errno.ELOOP, errno.ENOTDIR}:
                raise LockIdentityChanged(
                    f"identidade do lock mudou: {log_path}"
                ) from error
            raise
        if not stat.S_ISREG(os.fstat(log_fd).st_mode):
            raise ValueError("log do evento não é um arquivo regular")
        remaining = memoryview(text.encode("utf-8"))
        while remaining:
            written = os.write(log_fd, remaining)
            remaining = remaining[written:]
        if lock_guard is not None:
            lock_guard.assert_current()
    finally:
        if log_fd is not None:
            os.close(log_fd)
        for descriptor in reversed(descriptors):
            os.close(descriptor)


def _sanitize_log_text(text: str) -> str:
    for pattern, replacement in _LOG_REDACTIONS:
        text = pattern.sub(replacement, text)
    return text


def _save_event_state(
    project_root: Path,
    job: dict,
    event: str,
    state: dict,
    lock_guard: _LockGuard | None = None,
) -> None:
    if lock_guard is not None:
        lock_guard.assert_current()
    state["updated_at"] = _now()
    job["events_state"][event] = state
    save_job(project_root, job, lock_guard=lock_guard)
    if lock_guard is not None:
        lock_guard.assert_current()
        if lock_guard.control_fd is None:
            raise LockIdentityChanged("lock do evento sem diretório de controle")
        _atomic_write_json_at(lock_guard.control_fd, "state.json", state)
        lock_guard.assert_current()
    else:
        _atomic_write_json(event_state_path(project_root, event), state)


def _stage_scripts(project_root: Path) -> dict:
    scripts = Path(project_root) / "scripts"
    return {
        "transcrever": scripts / "01_transcrever.py",
        "diarizar": scripts / "02_diarizar.py",
        "fundir": scripts / "fundir.py",
        "mapear": scripts / "mapear_microfone.py",
        "revisar_falantes": scripts / "05_revisar_falantes.py",
        "alinhar": scripts / "03_alinhar.py",
        "notas": scripts / "04_notas.py",
    }


def _desatualizado(project_root: Path, event: str, stage: str, output: Path) -> bool:
    """Etapas derivadas do mapa precisam ser mais novas que ele."""
    if stage not in {"alinhar", "notas"}:
        return False
    mapa = stage_output_path(project_root, event, "mapear")
    if not (mapa.is_file() and output.is_file()):
        return False
    return output.stat().st_mtime < mapa.stat().st_mtime


def _source_diarization_sha256(project_root: Path, event: str) -> Optional[str]:
    path = stage_output_path(project_root, event, "fundir")
    if not path.is_file():
        path = stage_output_path(project_root, event, "diarizar")
    if not path.is_file():
        return None
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _review_matches_job(project_root: Path, job: dict, event: str, output: Path) -> bool:
    try:
        manifest = json.loads(output.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return False
    if not (
        isinstance(manifest, dict)
        and manifest.get("job_id") == job.get("job_id")
        and manifest.get("participants") == job.get("participants_by_event", {}).get(event)
        and manifest.get("source_diarization_sha256")
        == _source_diarization_sha256(project_root, event)
    ):
        return False
    diarization_path = stage_output_path(project_root, event, "fundir")
    try:
        diarizacao = json.loads(diarization_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return False
    if not isinstance(diarizacao, list) or any(
        not isinstance(segment, dict)
        or not isinstance(segment.get("speaker"), str)
        or not segment["speaker"]
        for segment in diarizacao
    ):
        return False
    ids = {segment["speaker"] for segment in diarizacao}
    entries = manifest.get("speakers")
    if (
        not isinstance(entries, list)
        or any(
            not isinstance(speaker, dict)
            or not isinstance(speaker.get("speaker"), str)
            or not speaker["speaker"]
            for speaker in entries
        )
    ):
        return False
    manifest_ids = [speaker["speaker"] for speaker in entries]
    if len(manifest_ids) != len(set(manifest_ids)) or set(manifest_ids) != ids:
        return False
    if manifest.get("status") == "confirmed":
        from revisao_falantes import validar_mapa_confirmado

        try:
            validar_mapa_confirmado(
                manifest.get("confirmed_map"),
                ids,
                manifest.get("participants"),
            )
        except (TypeError, ValueError):
            return False
    return True


def _remove_review_clips(
    project_root: Path,
    event: str,
    lock_guard: _LockGuard | None = None,
) -> None:
    if lock_guard is not None:
        lock_guard.assert_current()
    material_root = _material_root(project_root).resolve()
    event_dir = material_root / validate_event_name(event)
    if event_dir.is_symlink():
        raise ValueError("diretório do evento não pode ser um link simbólico")
    resolved_event = event_dir.resolve()
    if not resolved_event.is_relative_to(material_root):
        raise ValueError("diretório do evento fora da pasta de material")
    review_dir = event_dir / "transcricoes" / "_tmp" / "revisao_falantes"
    if review_dir.is_symlink():
        if lock_guard is not None:
            lock_guard.assert_current()
        review_dir.unlink()
        return
    if not review_dir.exists():
        return
    if not review_dir.resolve().is_relative_to(resolved_event):
        raise ValueError("diretório de revisão fora do evento")
    if lock_guard is not None:
        lock_guard.assert_current()
    shutil.rmtree(review_dir)


def _unlink_guarded_event_path(
    lock_guard: _LockGuard, event_root: Path, path: Path
) -> None:
    lock_guard.assert_current()
    if lock_guard.event_fd is None:
        raise LockIdentityChanged("lock sem descritor do evento")
    _unlink_file_beneath(lock_guard.event_fd, path.relative_to(event_root))
    lock_guard.assert_current()


def _run_event_pipeline(
    project_root: Path,
    job: dict,
    event: str,
    state: dict,
    stage_scripts: dict,
    command_runner,
    lock_guard: _LockGuard,
) -> bool:
    lock_guard.assert_current()
    event_root = _material_root(project_root) / event
    state["status"] = "running"
    state["started_at"] = state["started_at"] or _now()
    state["finished_at"] = None
    state["error"] = None
    _save_event_state(project_root, job, event, state, lock_guard=lock_guard)

    for stage in STAGES:
        lock_guard.assert_current()
        output = stage_output_path(project_root, event, stage)
        reusable = validate_stage_output(stage, output) and not _desatualizado(
            project_root, event, stage, output
        )
        if stage == "revisar_falantes" and reusable:
            reusable = _review_matches_job(project_root, job, event, output)
        if reusable:
            if stage not in state["completed_stages"]:
                state["completed_stages"].append(stage)
            state["current_stage"] = stage
            _save_event_state(project_root, job, event, state, lock_guard=lock_guard)
            if stage == "revisar_falantes" and _review_waiting(output):
                _pause_for_speaker_review(
                    project_root, job, event, state, output, lock_guard=lock_guard
                )
                return True
            continue

        state["current_stage"] = stage
        _save_event_state(project_root, job, event, state, lock_guard=lock_guard)
        if output.exists():
            _unlink_guarded_event_path(lock_guard, event_root, output)
        command = [sys.executable, str(stage_scripts[stage]), event]
        if stage == "notas" and job.get("model_override"):
            command.extend(["--modelo", job["model_override"]])
        if stage == "revisar_falantes":
            command.extend([
                "--participants-json",
                json.dumps(job["participants_by_event"][event], ensure_ascii=False),
                "--job-id",
                job["job_id"],
            ])
        lock_guard.assert_current()
        completed = command_runner(
            command,
            cwd=str(project_root),
            check=False,
            capture_output=True,
            text=True,
        )
        lock_guard.assert_current()
        _append_event_log(
            project_root,
            event,
            stage,
            completed.stdout or "",
            completed.stderr or "",
            lock_guard=lock_guard,
        )
        if completed.returncode != 0:
            _unlink_guarded_event_path(lock_guard, event_root, output)
            raise RuntimeError(
                f"etapa {stage} terminou com código {completed.returncode}"
            )
        if not validate_stage_output(stage, output):
            _unlink_guarded_event_path(lock_guard, event_root, output)
            raise RuntimeError(f"etapa {stage} terminou sem uma saída válida")
        if stage not in state["completed_stages"]:
            state["completed_stages"].append(stage)
        _save_event_state(project_root, job, event, state, lock_guard=lock_guard)
        if stage == "revisar_falantes" and _review_waiting(output):
            _pause_for_speaker_review(
                project_root, job, event, state, output, lock_guard=lock_guard
            )
            return True

    lock_guard.assert_current()
    state["status"] = "completed"
    state["current_stage"] = None
    state["finished_at"] = _now()
    state["error"] = None
    _remove_review_clips(project_root, event, lock_guard=lock_guard)
    _save_event_state(project_root, job, event, state, lock_guard=lock_guard)
    return False


def run_job(project_root: Path, job_id: str, command_runner=subprocess.run) -> dict:
    project_root = Path(project_root).resolve()
    job = load_job(project_root, job_id)
    runnable_events = _runnable_job_events(job)
    if not runnable_events:
        job["status"] = _terminal_status_without_runnable_events(job)
        job["finished_at"] = _now()
        job["error"] = None
        save_job(project_root, job)
        return job

    job["status"] = "running"
    save_job(project_root, job)
    stage_scripts = _stage_scripts(project_root)

    for event in runnable_events:
        state = job["events_state"][event]
        try:
            with event_lock(project_root, event) as lock_guard:
                try:
                    paused = _run_event_pipeline(
                        project_root,
                        job,
                        event,
                        state,
                        stage_scripts,
                        command_runner,
                        lock_guard,
                    )
                except LockIdentityChanged:
                    raise
                except Exception as error:
                    lock_guard.assert_current()
                    state["status"] = "failed"
                    state["finished_at"] = _now()
                    state["error"] = str(error)[:500]
                    _save_event_state(
                        project_root, job, event, state, lock_guard=lock_guard
                    )
                else:
                    if paused:
                        return job
        except (JobAlreadyRunning, LockIdentityChanged):
            raise

    statuses = [state["status"] for state in job["events_state"].values()]
    job["status"] = "completed" if all(s == "completed" for s in statuses) else "completed_with_errors"
    job["finished_at"] = _now()
    save_job(project_root, job)
    return job


def _review_waiting(output: Path) -> bool:
    data = json.loads(output.read_text(encoding="utf-8"))
    return data.get("status") == "awaiting_confirmation"


def _pause_for_speaker_review(
    project_root: Path,
    job: dict,
    event: str,
    state: dict,
    output: Path,
    lock_guard: _LockGuard | None = None,
) -> dict:
    if lock_guard is not None:
        lock_guard.assert_current()
    state["status"] = "awaiting_speaker_review"
    state["current_stage"] = "revisar_falantes"
    state["speaker_review_path"] = str(output)
    state["finished_at"] = None
    state["error"] = None
    job["status"] = "awaiting_speaker_review"
    job["finished_at"] = None
    job["error"] = None
    _save_event_state(project_root, job, event, state, lock_guard=lock_guard)
    return job


def confirm_speaker_review(
    project_root: Path, job_id: str, event: str, speaker_map: dict
) -> dict:
    project_root = Path(project_root).resolve()
    with event_lock(project_root, event) as lock_guard:
        lock_guard.assert_current()
        job = load_job(project_root, job_id)
        if event not in job.get("events", []):
            raise ValueError(f"evento não pertence ao job: {event}")
        state = job["events_state"][event]
        manifest_path = stage_output_path(project_root, event, "revisar_falantes")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        interrupted_confirmation = (
            state.get("status") == "awaiting_speaker_review"
            and isinstance(manifest, dict)
            and manifest.get("status") == "confirmed"
        )
        if (
            state.get("status") != "awaiting_speaker_review"
            or not isinstance(manifest, dict)
            or manifest.get("status") not in {"awaiting_confirmation", "confirmed"}
        ):
            raise ValueError("o job não está aguardando revisão de falantes")
        if (
            manifest.get("job_id") != job.get("job_id")
            or manifest.get("participants")
            != job.get("participants_by_event", {}).get(event)
            or manifest.get("source_diarization_sha256")
            != _source_diarization_sha256(project_root, event)
        ):
            raise ValueError("manifesto de revisão não corresponde ao job e à diarização")
        diarization_path = stage_output_path(project_root, event, "fundir")
        diarizacao = json.loads(diarization_path.read_text(encoding="utf-8"))
        if not isinstance(diarizacao, list) or any(
            not isinstance(segment, dict)
            or not isinstance(segment.get("speaker"), str)
            or not segment["speaker"]
            for segment in diarizacao
        ):
            raise ValueError("a diarização contém rótulos de falante inválidos")
        speaker_ids = {segment["speaker"] for segment in diarizacao}
        entries = manifest.get("speakers")
        if not isinstance(entries, list) or any(
            not isinstance(speaker, dict)
            or not isinstance(speaker.get("speaker"), str)
            or not speaker["speaker"]
            for speaker in entries
        ):
            raise ValueError("manifesto contém rótulos de falante inválidos")
        manifest_ids = [speaker["speaker"] for speaker in entries]
        if len(manifest_ids) != len(set(manifest_ids)) or set(manifest_ids) != speaker_ids:
            raise ValueError("manifesto não corresponde a todos os rótulos da diarização")
        from revisao_falantes import validar_mapa_confirmado

        confirmed = validar_mapa_confirmado(
            speaker_map,
            speaker_ids,
            job["participants_by_event"][event],
        )
        if manifest.get("status") == "confirmed":
            if manifest.get("confirmed_map") != confirmed or not interrupted_confirmation:
                raise ValueError("este manifesto já foi confirmado com outro estado")
        manifest["confirmed_map"] = confirmed
        manifest["status"] = "confirmed"
        lock_guard.assert_current()
        if lock_guard.event_fd is None:
            raise LockIdentityChanged("lock sem descritor do evento")
        event_root = _material_root(project_root) / event
        _atomic_write_json_beneath(
            lock_guard.event_fd,
            manifest_path.relative_to(event_root),
            manifest,
        )
        lock_guard.assert_current()
        for stage in ("alinhar", "notas"):
            _unlink_guarded_event_path(
                lock_guard,
                event_root,
                stage_output_path(project_root, event, stage),
            )
        state["status"] = "queued"
        state["error"] = None
        state["finished_at"] = None
        job["status"] = "queued"
        job["finished_at"] = None
        job["error"] = None
        save_job(project_root, job, lock_guard=lock_guard)
        lock_guard.assert_current()
        if lock_guard.control_fd is None:
            raise LockIdentityChanged("lock do evento sem diretório de controle")
        _atomic_write_json_at(lock_guard.control_fd, "state.json", state)
        lock_guard.assert_current()
        return job


@contextmanager
def event_lock(project_root: Path, event: str):
    project_root = Path(project_root).resolve()
    event = validate_event_name(event)
    material_root = _material_root(project_root)
    descriptors: list[int] = []
    guard = None
    try:
        material_fd, descriptors, entries = _open_directory_chain(
            material_root, create=False
        )
        event_fd = _append_directory_entry(
            descriptors,
            entries,
            material_fd,
            event,
            create=False,
            description=f"evento {event}",
        )
        control_fd = _append_directory_entry(
            descriptors,
            entries,
            event_fd,
            ".processamento",
            create=True,
            description=f"evento {event}/.processamento",
        )
        lock_fd = _append_lock_file(
            descriptors,
            entries,
            control_fd,
            "worker.lock",
            f"evento {event}/.processamento/worker.lock",
        )
        guard = _LockGuard(descriptors, entries)
        guard.material_fd = material_fd
        guard.control_fd = control_fd
        guard.event_fd = event_fd
        guard.event_parent_fd = material_fd
        guard.event_name = event
        try:
            fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise JobAlreadyRunning(
                f"evento já está sendo processado: {event}"
            ) from error
        guard._locked = True
        guard.assert_current()
        yield guard
    finally:
        if guard is not None:
            guard.close()
        else:
            for opened_fd in reversed(descriptors):
                try:
                    os.close(opened_fd)
                except OSError:
                    pass
