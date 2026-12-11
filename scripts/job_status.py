"""Resilient, read-only views of durable processing jobs."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

try:
    from processamento import _material_root, jobs_root
except ModuleNotFoundError:  # Imported as scripts.job_status by the FastAPI app.
    from scripts.processamento import _material_root, jobs_root


ACTIVE_STATUSES = {"queued", "running"}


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
        jobs.append(job)
    return jobs, warnings


def list_recent_job_statuses(
    project_root: Path,
    command_runner=subprocess.run,
    limit: int = 20,
) -> dict:
    """List recent jobs, isolating malformed manifests from valid results."""
    if not isinstance(limit, int) or isinstance(limit, bool) or limit < 0:
        raise ValueError("limite de jobs inválido")

    jobs, warnings = _read_job_manifests(project_root)
    views = [
        effective_job_status(project_root, job, command_runner=command_runner)
        for job in jobs
    ]
    views.sort(key=lambda job: job.get("created_at", ""), reverse=True)
    views.sort(key=lambda job: 0 if job.get("status") in ACTIVE_STATUSES else 1)
    return {"jobs": views[:limit], "warnings": warnings}
