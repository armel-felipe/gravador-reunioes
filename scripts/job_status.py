"""Resilient status views and deletion reconciliation for processing jobs."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

try:
    from processamento import (
        _atomic_write_json,
        _material_root,
        _now,
        jobs_root,
        validate_event_name,
    )
except ModuleNotFoundError:  # Imported as scripts.job_status by the FastAPI app.
    from scripts.processamento import (
        _atomic_write_json,
        _material_root,
        _now,
        jobs_root,
        validate_event_name,
    )


ACTIVE_STATUSES = {"queued", "running"}
NONTERMINAL_EVENT_STATUSES = ACTIVE_STATUSES | {"awaiting_speaker_review"}


def _reconciliation_failure_view(job: dict, message: str) -> dict:
    view = dict(job)
    view["status_note"] = message
    return view


def _confined_jobs_root(project_root: Path) -> tuple[Path | None, str | None]:
    try:
        material_root = _material_root(project_root).resolve()
        root = jobs_root(project_root)
        if root.is_symlink():
            return None, "diretório de jobs é um link simbólico; leitura recusada"
        root_resolved = root.resolve()
        if not root_resolved.is_relative_to(material_root):
            return None, "diretório de jobs está fora do material; leitura recusada"
    except (OSError, ValueError):
        return None, "não foi possível validar o diretório de jobs"
    return root_resolved, None


def load_confined_job(project_root: Path, job_id: str) -> dict:
    """Load a job only when both its root and manifest stay inside material."""
    if not job_id or any(char not in "0123456789abcdef" for char in job_id.lower()):
        raise ValueError("identificador de job inválido")
    root, error = _confined_jobs_root(project_root)
    if root is None:
        raise FileNotFoundError(error or "diretório de jobs inválido")
    path = root / f"{job_id}.json"
    if path.is_symlink() or not path.resolve().is_relative_to(root):
        raise FileNotFoundError(f"job não encontrado: {job_id}")
    if not path.is_file():
        raise FileNotFoundError(f"job não encontrado: {job_id}")
    return json.loads(path.read_text(encoding="utf-8"))


def effective_job_status(
    project_root: Path,
    job: dict,
    command_runner=subprocess.run,
) -> dict:
    """Return a job view reconciled with launchd without mutating its manifest."""
    if job.get("status") not in ACTIVE_STATUSES or not job.get("launch_label"):
        return job

    try:
        check = command_runner(
            ["/bin/launchctl", "list", job["launch_label"]],
            check=False,
            capture_output=True,
            text=True,
            timeout=2,
        )
    except (OSError, subprocess.TimeoutExpired):
        return _reconciliation_failure_view(
            job,
            "não foi possível verificar o worker no launchd; tente novamente",
        )
    if check.returncode == 0:
        return job
    view = dict(job)
    view["status"] = "interrupted"
    view["status_note"] = "job não está registrado no launchd; use resume para retomá-lo"
    return view


def _reconcile_deleted_events(
    project_root: Path,
    manifest_path: Path,
    jobs_root_path: Path,
    job: dict,
) -> bool:
    """Persist deleted state for terminal events whose directories are gone."""
    if job.get("status") in NONTERMINAL_EVENT_STATUSES:
        return False
    if manifest_path.is_symlink() or not manifest_path.resolve().is_relative_to(
        jobs_root_path
    ):
        return False

    events = job.get("events")
    states = job.get("events_state")
    if not isinstance(events, list):
        return False
    if not isinstance(states, dict):
        states = {}
        job["events_state"] = states

    material_root = _material_root(project_root).resolve()
    changed = False
    for event in events:
        try:
            event = validate_event_name(event)
        except ValueError:
            continue
        state = states.get(event)
        if not isinstance(state, dict):
            state = {}
            states[event] = state
        if (
            job.get("status") in NONTERMINAL_EVENT_STATUSES
            or state.get("status") in NONTERMINAL_EVENT_STATUSES
        ):
            continue

        event_dir = material_root / event
        if event_dir.is_symlink() or event_dir.is_dir():
            continue
        if state.get("status") != "deleted":
            state["status"] = "deleted"
            changed = True

    if not changed:
        return False

    if events and all(
        isinstance(event, str)
        and isinstance(states.get(event), dict)
        and states[event].get("status") == "deleted"
        for event in events
    ):
        job["status"] = "deleted"
    job["updated_at"] = _now()
    _atomic_write_json(manifest_path, job)
    return True


def _read_job_manifests(project_root: Path) -> tuple[list[dict], list[str]]:
    root, error = _confined_jobs_root(project_root)
    if root is None:
        return [], [error or "não foi possível validar o diretório de jobs"]
    if not root.exists():
        return [], []

    jobs = []
    warnings = []
    for path in root.glob("*.json"):
        try:
            if path.is_symlink() or not path.resolve().is_relative_to(root):
                warnings.append(f"manifesto fora da raiz de jobs: {path.name}")
                continue
        except OSError:
            warnings.append(f"não foi possível validar {path.name}")
            continue
        try:
            job = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
            warnings.append(f"não foi possível ler {path.name}: {error}")
            continue
        if (
            not isinstance(job, dict)
            or not isinstance(job.get("job_id"), str)
            or not job.get("job_id")
            or not isinstance(job.get("status"), str)
            or not isinstance(job.get("events"), list)
        ):
            warnings.append(f"manifesto incompleto: {path.name}")
            continue
        _reconcile_deleted_events(project_root, path, root, job)
        jobs.append(job)
    return jobs, warnings


def list_recent_job_statuses(
    project_root: Path,
    command_runner=subprocess.run,
    limit: int | None = 20,
) -> dict:
    """List recent jobs, isolating malformed manifests from valid results.

    Pass ``limit=None`` to return every reconciled job.
    """
    if limit is not None and (
        not isinstance(limit, int) or isinstance(limit, bool) or limit < 0
    ):
        raise ValueError("limite de jobs inválido")

    jobs, warnings = _read_job_manifests(project_root)
    views = []
    for job in jobs:
        view = effective_job_status(project_root, job, command_runner=command_runner)
        events = view.get("events")
        states = view.get("events_state")
        if isinstance(events, list) and isinstance(states, dict):
            visible_events = [
                event
                for event in events
                if not (
                    isinstance(event, str)
                    and isinstance(states.get(event), dict)
                    and states[event].get("status") == "deleted"
                )
            ]
            if not visible_events:
                continue
            view = dict(view)
            view["events"] = visible_events
            view["events_state"] = {
                event: state
                for event, state in states.items()
                if event in visible_events
            }
            participants = view.get("participants_by_event")
            if isinstance(participants, dict):
                view["participants_by_event"] = {
                    event: people
                    for event, people in participants.items()
                    if event in visible_events
                }
        views.append(view)
    views.sort(key=lambda job: job.get("created_at", ""), reverse=True)
    views.sort(key=lambda job: 0 if job.get("status") in ACTIVE_STATUSES else 1)
    return {
        "jobs": views if limit is None else views[:limit],
        "warnings": warnings,
    }
