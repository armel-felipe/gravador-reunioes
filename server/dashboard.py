"""Local dashboard for durable processing jobs and persisted statuses."""

from __future__ import annotations

import shutil
import subprocess
import threading
from pathlib import Path
from urllib.parse import quote

import yaml
from fastapi import APIRouter, FastAPI, HTTPException
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse

from scripts.event_deletion import delete_event_folder
from scripts.job_status import list_recent_job_statuses, load_confined_job
from scripts.limpar import executar_limpeza_audios
from scripts.pendentes import eventos_pendentes
from scripts.processamento import (
    JobAlreadyRunning,
    _material_root,
    stage_output_path,
    validate_stage_output,
    validate_event_name,
)


ARTIFACT_STAGES = {
    "transcricao": "alinhar",
    "notas": "notas",
}
ACTIVE_JOB_STATUSES = {"queued", "running", "awaiting_speaker_review"}
MAX_DASHBOARD_JOBS = 20
DASHBOARD_DIR = Path(__file__).with_name("dashboard")
ORCA_BUNDLE_CLI = Path(
    "/Applications/Orca.app/Contents/Resources/bin/orca"
)
MIN_RETENTION_DAYS = 1
MAX_RETENTION_DAYS = 9999


def _configured_retention_days(project_root: Path) -> int:
    try:
        config = yaml.safe_load(
            (project_root / "config.yaml").read_text(encoding="utf-8")
        )
        days = config["limpeza"]["dias_retencao_audio"]
    except (OSError, UnicodeDecodeError, yaml.YAMLError, KeyError, TypeError):
        raise HTTPException(
            status_code=500, detail="configuração de retenção indisponível"
        )
    if (
        not isinstance(days, int)
        or isinstance(days, bool)
        or not MIN_RETENTION_DAYS <= days <= MAX_RETENTION_DAYS
    ):
        raise HTTPException(
            status_code=500, detail="configuração de retenção inválida"
        )
    return days


def _artifact_path(project_root: Path, event: str, artifact: str) -> Path:
    if artifact not in ARTIFACT_STAGES:
        raise HTTPException(status_code=404, detail="artefato desconhecido")

    try:
        event = validate_event_name(event)
        material_root = _material_root(project_root).resolve()
        event_dir = material_root / event
        if event_dir.is_symlink():
            raise ValueError("evento em link simbólico")
        resolved_event = event_dir.resolve()
        if not resolved_event.is_relative_to(material_root):
            raise ValueError("evento fora do material")

        candidate = stage_output_path(
            project_root, event, ARTIFACT_STAGES[artifact]
        )
        resolved_candidate = candidate.resolve()
        if not resolved_candidate.is_relative_to(resolved_event):
            raise ValueError("artefato fora do evento")
        if not resolved_candidate.is_relative_to(material_root):
            raise ValueError("artefato fora do material")
    except (OSError, TypeError, ValueError):
        raise HTTPException(status_code=404, detail="artefato não encontrado")

    try:
        valid = validate_stage_output(
            ARTIFACT_STAGES[artifact], resolved_candidate
        )
    except (OSError, UnicodeDecodeError, ValueError):
        valid = False
    if not valid:
        raise HTTPException(status_code=404, detail="artefato não encontrado")
    return resolved_candidate


def _artifact_url(job_id: str, event: str, artifact: str) -> str:
    return (
        f"/api/jobs/{quote(job_id, safe='')}/events/"
        f"{quote(event, safe='')}/artifacts/{artifact}"
    )


def _event_audio_present(project_root: Path, event: str) -> bool:
    try:
        event = validate_event_name(event)
        material_root = _material_root(project_root).resolve()
        event_dir = material_root / event
        if event_dir.is_symlink():
            return False
        resolved_event = event_dir.resolve()
        if not resolved_event.is_relative_to(material_root):
            return False

        audio = event_dir / "audio" / f"{event}.wav"
        resolved_audio = audio.resolve()
        if not resolved_audio.is_relative_to(resolved_event):
            return False
        if not resolved_audio.is_relative_to(material_root):
            return False
        return resolved_audio.is_file()
    except (OSError, TypeError, ValueError):
        return False


def _hide_archived_event(project_root: Path, job: dict, event: str) -> bool:
    if job.get("status") in ACTIVE_JOB_STATUSES:
        return False
    event_state = (job.get("events_state") or {}).get(event, {})
    retention = (
        event_state.get("audio_retention")
        if isinstance(event_state, dict)
        else None
    )
    if isinstance(retention, dict) and retention.get("status") == "removed":
        return False
    if _event_audio_present(project_root, event):
        return False
    try:
        _artifact_path(project_root, event, "notas")
    except HTTPException:
        return False
    return True


def _enrich_jobs(project_root: Path, jobs: list[dict], warnings: list[str]) -> list[dict]:
    enriched = []
    for job in jobs:
        view = dict(job)
        visible_events = []
        for event in job.get("events", []):
            if not isinstance(event, str):
                warnings.append(f"evento inválido no job {job.get('job_id', '?')}")
                continue
            event_state = (job.get("events_state") or {}).get(event, {})
            if job.get("status") == "deleted" or (
                isinstance(event_state, dict)
                and event_state.get("status") == "deleted"
            ):
                continue
            if not _hide_archived_event(project_root, job, event):
                visible_events.append(event)
        if not visible_events:
            continue
        view["events"] = visible_events
        for mapping_name in ("events_state", "participants_by_event"):
            mapping = job.get(mapping_name)
            if isinstance(mapping, dict):
                view[mapping_name] = {
                    event: mapping[event]
                    for event in visible_events
                    if event in mapping
                }
        artifacts_by_event = {}
        for event in visible_events:
            available = {}
            for artifact in ARTIFACT_STAGES:
                try:
                    _artifact_path(project_root, event, artifact)
                except HTTPException:
                    continue
                available[artifact] = _artifact_url(
                    job["job_id"], event, artifact
                )
            if available:
                artifacts_by_event[event] = available
        view["artifacts_by_event"] = artifacts_by_event
        enriched.append(view)
    return enriched


def create_dashboard_router(project_root: Path) -> APIRouter:
    project_root = Path(project_root).resolve()
    router = APIRouter()
    retention_lock = threading.Lock()

    @router.get("/api/jobs")
    async def jobs():
        result = await run_in_threadpool(
            list_recent_job_statuses, project_root, limit=None
        )
        active_events = set()
        for job in result["jobs"]:
            events = job.get("events", [])
            if not isinstance(events, list):
                continue
            states = job.get("events_state")
            for event in events:
                if not isinstance(event, str):
                    continue
                event_state = (
                    states.get(event, {}) if isinstance(states, dict) else {}
                )
                if job.get("status") in ACTIVE_JOB_STATUSES or (
                    isinstance(event_state, dict)
                    and event_state.get("status") in ACTIVE_JOB_STATUSES
                ):
                    active_events.add(event)

        try:
            pending_events = await run_in_threadpool(
                eventos_pendentes, str(_material_root(project_root))
            )
        except FileNotFoundError:
            pending_events = []
        result["pending_events"] = [
            event for event in pending_events if event not in active_events
        ]
        result["jobs"] = _enrich_jobs(
            project_root,
            result["jobs"][:MAX_DASHBOARD_JOBS],
            result["warnings"],
        )
        result["audio_retention_days"] = _configured_retention_days(project_root)
        return result

    @router.post("/api/events/{event}/delete")
    async def delete_event(event: str, payload: dict):
        confirmation = payload.get("confirmation") if isinstance(payload, dict) else None
        try:
            return await run_in_threadpool(
                delete_event_folder, project_root, event, confirmation
            )
        except FileNotFoundError:
            raise HTTPException(status_code=404, detail="evento não encontrado")
        except JobAlreadyRunning as error:
            raise HTTPException(status_code=409, detail=str(error))
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error))

    @router.get("/api/jobs/{job_id}/events/{event}/artifacts/{artifact}")
    async def artifact(job_id: str, event: str, artifact: str):
        try:
            job = load_confined_job(project_root, job_id)
        except (OSError, TypeError, ValueError, UnicodeDecodeError):
            raise HTTPException(status_code=404, detail="job não encontrado")
        if event not in job.get("events", []):
            raise HTTPException(status_code=404, detail="evento não encontrado")
        path = _artifact_path(project_root, event, artifact)
        return FileResponse(path)

    @router.post(
        "/api/jobs/{job_id}/events/{event}/artifacts/{artifact}/open",
        status_code=202,
    )
    async def open_artifact(job_id: str, event: str, artifact: str):
        try:
            job = load_confined_job(project_root, job_id)
        except (OSError, TypeError, ValueError, UnicodeDecodeError):
            raise HTTPException(status_code=404, detail="job não encontrado")
        if event not in job.get("events", []):
            raise HTTPException(status_code=404, detail="evento não encontrado")
        path = _artifact_path(project_root, event, artifact)
        try:
            executable = shutil.which("orca")
            if not executable and ORCA_BUNDLE_CLI.is_file():
                executable = str(ORCA_BUNDLE_CLI)
            if not executable:
                raise FileNotFoundError("orca CLI indisponível")
            await run_in_threadpool(
                subprocess.run,
                [
                    executable,
                    "file",
                    "open",
                    str(path),
                    "--focus",
                    "--json",
                ],
                cwd=project_root,
                check=True,
                capture_output=True,
                text=True,
            )
        except (OSError, subprocess.CalledProcessError):
            raise HTTPException(
                status_code=503,
                detail="não foi possível abrir o artefato no Orca",
            )
        return {"status": "opening"}

    @router.post("/api/audio/retention")
    async def audio_retention(payload: dict):
        days = payload.get("days") if isinstance(payload, dict) else None
        if (
            not isinstance(days, int)
            or isinstance(days, bool)
            or not MIN_RETENTION_DAYS <= days <= MAX_RETENTION_DAYS
        ):
            raise HTTPException(
                status_code=422,
                detail="dias deve ser um inteiro entre 1 e 9999",
            )
        if not retention_lock.acquire(blocking=False):
            raise HTTPException(
                status_code=409, detail="limpeza de áudio já está em andamento"
            )
        try:
            try:
                report = await run_in_threadpool(
                    executar_limpeza_audios,
                    str(_material_root(project_root)),
                    days,
                    project_root=project_root,
                )
            except ValueError as error:
                raise HTTPException(status_code=422, detail=str(error))
            return report
        finally:
            retention_lock.release()

    @router.get("/painel")
    async def dashboard():
        return FileResponse(DASHBOARD_DIR / "index.html", media_type="text/html")

    @router.get("/painel/dashboard.css")
    async def dashboard_css():
        return FileResponse(DASHBOARD_DIR / "dashboard.css", media_type="text/css")

    @router.get("/painel/dashboard_filters.js")
    async def dashboard_filters_js():
        return FileResponse(
            DASHBOARD_DIR / "dashboard_filters.js",
            media_type="application/javascript",
        )

    @router.get("/painel/dashboard.js")
    async def dashboard_js():
        return FileResponse(
            DASHBOARD_DIR / "dashboard.js",
            media_type="application/javascript",
        )

    return router


def create_dashboard_app(project_root: Path) -> FastAPI:
    app = FastAPI()
    app.include_router(create_dashboard_router(project_root))
    return app
