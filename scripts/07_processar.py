"""Start, inspect, resume, or run a durable local processing job."""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from pendentes import eventos_pendentes
from processamento import (
    JobAlreadyRunning,
    _material_root,
    create_job,
    confirm_speaker_review,
    get_job_status,
    launch_job,
    list_jobs,
    load_job,
    run_job,
    save_job,
    stage_output_path,
    validate_model_override,
    validate_participants,
)


ROOT = Path(__file__).resolve().parent.parent
def _pending_events(project_root):
    return eventos_pendentes(str(_material_root(project_root)))


def _submit(project_root, events, participants_by_event, model_override, command_runner):
    job = create_job(
        project_root,
        events,
        participants_by_event=participants_by_event,
        model_override=model_override,
    )
    launched = launch_job(project_root, job["job_id"], command_runner=command_runner)
    return {"job_id": launched["job_id"], "status": launched["status"], "events": events}


def _effective_status(project_root, job, command_runner):
    if job.get("status") not in {"queued", "running"} or not job.get("launch_label"):
        return job
    check = command_runner(
        ["/bin/launchctl", "list", job["launch_label"]],
        check=False,
        capture_output=True,
        text=True,
    )
    if check.returncode != 0:
        view = dict(job)
        view["status"] = "interrupted"
        view["status_note"] = "job não está registrado no launchd; use resume para retomá-lo"
        return view
    return job


def _resume_job(project_root, job_id, command_runner, speaker_map=None, event=None):
    job = get_job_status(project_root, job_id)
    if job["status"] == "completed":
        raise ValueError("o job já foi concluído")
    awaiting = [
        name for name in job.get("events", [])
        if job.get("events_state", {}).get(name, {}).get("status") == "awaiting_speaker_review"
    ]
    was_awaiting_review = bool(awaiting)
    if awaiting:
        if speaker_map is None:
            raise ValueError("o job aguarda revisão; informe --speaker-map-json")
        selected_event = event or (awaiting[0] if len(awaiting) == 1 else None)
        if selected_event not in awaiting:
            raise ValueError("selecione com --evento o evento que aguarda revisão")
        job = confirm_speaker_review(project_root, job_id, selected_event, speaker_map)
    elif speaker_map is not None:
        already_confirmed = []
        for name in job.get("events", []):
            state = job.get("events_state", {}).get(name, {})
            if state.get("status") not in {
                "queued", "running", "interrupted", "failed"
            }:
                continue
            review_path = stage_output_path(project_root, name, "revisar_falantes")
            try:
                manifest = json.loads(review_path.read_text(encoding="utf-8"))
            except (OSError, UnicodeDecodeError, json.JSONDecodeError):
                continue
            if (
                isinstance(manifest, dict)
                and manifest.get("status") == "confirmed"
                and manifest.get("job_id") == job_id
                and manifest.get("participants")
                == job.get("participants_by_event", {}).get(name)
                and manifest.get("confirmed_map") == speaker_map
            ):
                already_confirmed.append(name)
        if len(already_confirmed) != 1:
            raise ValueError("o job não está aguardando essa revisão de falantes")
    if was_awaiting_review:
        launched = launch_job(project_root, job_id, command_runner=command_runner)
        return {"job_id": job_id, "status": launched["status"], "events": job["events"]}
    if job.get("launch_label") and job["status"] in {"queued", "running"}:
        check = command_runner(
            ["/bin/launchctl", "list", job["launch_label"]],
            check=False,
            capture_output=True,
            text=True,
        )
        if check.returncode == 0:
            return {"job_id": job_id, "status": "already_running", "events": job["events"]}
        job["status"] = "interrupted"
    job["status"] = "queued"
    job["error"] = None
    save_job(project_root, job)
    launched = launch_job(project_root, job_id, command_runner=command_runner)
    return {"job_id": job_id, "status": launched["status"], "events": job["events"]}


def _ensure_job_roster(project_root, job, single_names, participants_json):
    events = job.get("events", [])
    existing = job.get("participants_by_event")
    if isinstance(existing, dict) and set(existing) == set(events):
        try:
            validated = {
                name: validate_participants(existing[name])
                for name in events
            }
        except (TypeError, ValueError):
            validated = None
        if validated is not None:
            changed = False
            for name in events:
                state = job.setdefault("events_state", {}).setdefault(name, {})
                if state.get("participants") != validated[name]:
                    state["participants"] = validated[name].copy()
                    changed = True
            if job.get("participants_by_event") != validated:
                job["participants_by_event"] = validated
                changed = True
            if changed:
                save_job(project_root, job)
            return job
    participants = _participants_for_events(
        events, single_names, participants_json
    )
    participants = {
        name: validate_participants(participants[name])
        for name in events
    }
    job["participants_by_event"] = participants
    for name in events:
        job["events_state"][name]["participants"] = participants[name].copy()
    save_job(project_root, job)
    return job


def build_parser():
    parser = argparse.ArgumentParser(description="Processa gravações sob demanda em segundo plano.")
    subparsers = parser.add_subparsers(dest="action", required=True)

    start = subparsers.add_parser("start", help="inicia um job local desacoplado")
    start_target = start.add_mutually_exclusive_group(required=True)
    start_target.add_argument("--evento")
    start_target.add_argument("--pendentes", action="store_true")
    start.add_argument("--modelo")
    start.add_argument("--participante", action="append")
    start.add_argument("--participantes-json")

    run = subparsers.add_parser("run", help=argparse.SUPPRESS)
    run.add_argument("--job-id", required=True)

    status = subparsers.add_parser("status", help="consulta jobs recentes ou um job específico")
    status.add_argument("--job-id")

    resume = subparsers.add_parser("resume", help="retoma um job ou eventos pendentes")
    resume_target = resume.add_mutually_exclusive_group(required=True)
    resume_target.add_argument("--job-id")
    resume_target.add_argument("--evento")
    resume_target.add_argument("--pendentes", action="store_true")
    resume.add_argument("--participante", action="append")
    resume.add_argument("--participantes-json")
    resume.add_argument("--speaker-map-json")

    return parser


def main(argv=None, project_root=None, command_runner=None):
    from subprocess import run as default_command_runner

    project_root = Path(project_root or ROOT).resolve()
    command_runner = command_runner or default_command_runner
    args = build_parser().parse_args(argv)
    try:
        if args.action == "run":
            job = run_job(project_root, args.job_id)
            return 0 if job["status"] in {"completed", "awaiting_speaker_review"} else 1

        if args.action == "start":
            model_override = validate_model_override(args.modelo)
            events = [args.evento] if args.evento else _pending_events(project_root)
            if not events:
                print(json.dumps({"status": "no_pending_events", "events": []}, ensure_ascii=False))
                return 0
            if args.pendentes and args.participante is not None:
                raise ValueError("--pendentes exige --participantes-json com chaves por evento")
            participants_by_event = _participants_for_events(
                events, args.participante, args.participantes_json
            )
            result = _submit(
                project_root, events, participants_by_event, model_override, command_runner
            )
            print(json.dumps(result, ensure_ascii=False))
            return 0

        if args.action == "status":
            jobs = [get_job_status(project_root, args.job_id)] if args.job_id else list_jobs(project_root)
            result = [_effective_status(project_root, job, command_runner) for job in jobs]
            if not args.job_id:
                result.sort(key=lambda job: job.get("created_at", ""), reverse=True)
                result.sort(key=lambda job: 0 if job["status"] in {"queued", "running"} else 1)
                result = result[:20]
            print(json.dumps({"jobs": result}, ensure_ascii=False, indent=2))
            return 0

        if args.action == "resume":
            speaker_map = _speaker_map_from_json(args.speaker_map_json)
            if args.job_id:
                job = get_job_status(project_root, args.job_id)
                job = _ensure_job_roster(
                    project_root, job, args.participante, args.participantes_json
                )
                result = _resume_job(
                    project_root, args.job_id, command_runner,
                    speaker_map=speaker_map,
                )
            elif args.evento:
                candidates = [
                    job for job in list_jobs(project_root)
                    if args.evento in job.get("events", [])
                ]
                previous = next(
                    (
                        job for job in candidates
                        if job.get("events_state", {}).get(args.evento, {}).get("status")
                        == "awaiting_speaker_review"
                    ),
                    None,
                ) or next(
                    (
                        job for job in candidates
                        if job.get("status") in {
                            "queued", "running", "interrupted", "failed", "completed_with_errors"
                        }
                    ),
                    None,
                )
                if previous:
                    previous = _ensure_job_roster(
                        project_root,
                        previous,
                        args.participante,
                        args.participantes_json,
                    )
                    result = _resume_job(
                        project_root, previous["job_id"], command_runner,
                        speaker_map=speaker_map,
                        event=args.evento,
                    )
                else:
                    if speaker_map is not None:
                        raise ValueError("não há job aguardando revisão para esse evento")
                    participants = _participants_for_events(
                        [args.evento], args.participante, args.participantes_json
                    )
                    result = _submit(
                        project_root, [args.evento], participants, None, command_runner
                    )
            else:
                events = _pending_events(project_root)
                if not events:
                    print(json.dumps({"status": "no_pending_events", "events": []}, ensure_ascii=False))
                    return 0
                if args.participante is not None:
                    raise ValueError("--pendentes exige --participantes-json com chaves por evento")
                participants = _participants_for_events(
                    events, args.participante, args.participantes_json
                )
                result = _submit(project_root, events, participants, None, command_runner)
            print(json.dumps(result, ensure_ascii=False))
            return 0
    except (FileNotFoundError, JobAlreadyRunning, ValueError, RuntimeError) as error:
        print(str(error), file=sys.stderr)
        return 1
    return 2


def _speaker_map_from_json(value):
    if value is None:
        return None
    try:
        speaker_map = json.loads(value)
    except json.JSONDecodeError as error:
        raise ValueError("--speaker-map-json deve conter JSON válido") from error
    if not isinstance(speaker_map, dict):
        raise ValueError("--speaker-map-json deve conter um objeto")
    return speaker_map


def _participants_for_events(events, single_names, participants_json):
    if single_names is not None:
        if len(events) != 1 or participants_json is not None:
            raise ValueError("--participante só pode ser usado com um evento")
        return {events[0]: single_names}
    if not participants_json:
        raise ValueError("informe participantes com --participante ou --participantes-json")
    try:
        participants = json.loads(participants_json)
    except json.JSONDecodeError as error:
        raise ValueError("--participantes-json deve conter um objeto JSON válido") from error
    if not isinstance(participants, dict) or set(participants) != set(events):
        raise ValueError("--participantes-json deve cobrir exatamente os eventos selecionados")
    return participants


if __name__ == "__main__":
    raise SystemExit(main())
