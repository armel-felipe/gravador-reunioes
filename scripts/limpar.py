"""Apaga áudios com mais de N dias, mantendo transcrições e notas. Uso: python 05_limpar.py"""
import os
import stat
import json
import sys
from contextlib import nullcontext
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from common import ROOT, load_config
from processamento import (
    JobAlreadyRunning,
    _atomic_write_json,
    _atomic_write_json_at,
    _now,
    event_lock,
    event_state_path,
    jobs_root,
    submission_lock,
    save_job,
    validate_event_name,
    validate_stage_output,
)

ACTIVE_STATUSES = {"queued", "running", "awaiting_speaker_review"}
PROCESSING_STATUSES = {"queued", "running"}
MAX_RETENTION_DAYS = 9999


def _inside(path: Path, root: Path) -> bool:
    try:
        Path(path).resolve().relative_to(Path(root).resolve())
        return True
    except ValueError:
        return False


def _evento_tem_job_ativo(
    material_root: Path, evento: str, project_root: Path | None
) -> bool:
    jobs_dir = (
        jobs_root(project_root)
        if project_root is not None
        else material_root / ".processamento" / "jobs"
    )
    if jobs_dir.is_symlink() or not _inside(jobs_dir, material_root):
        return True
    if not jobs_dir.is_dir():
        return False

    review_states = []
    for manifest_path in jobs_dir.glob("*.json"):
        if manifest_path.is_symlink() or not _inside(manifest_path, jobs_dir):
            continue
        try:
            job = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            continue
        if not isinstance(job, dict):
            continue

        states = job.get("events_state")
        state = states.get(evento) if isinstance(states, dict) else None
        if evento not in (job.get("events") or []) and not isinstance(state, dict):
            continue
        if job.get("status") in PROCESSING_STATUSES:
            return True
        if isinstance(state, dict):
            if state.get("status") in PROCESSING_STATUSES:
                return True
            if state.get("status") == "awaiting_speaker_review":
                review_states.append(
                    (str(state.get("updated_at") or ""), "awaiting_speaker_review")
                )
            elif isinstance(state.get("status"), str):
                review_states.append(
                    (str(state.get("updated_at") or ""), state["status"])
                )
        elif job.get("status") == "awaiting_speaker_review":
            review_states.append(
                (str(job.get("updated_at") or ""), "awaiting_speaker_review")
            )

    return bool(
        review_states
        and max(review_states, key=lambda item: item[0])[1]
        == "awaiting_speaker_review"
    )


def _persistir_audio_removido(
    material_root: Path,
    evento: str,
    retention: dict,
    project_root: Path | None,
    lock_guards: tuple = (),
) -> None:
    _assert_locks_current(*lock_guards)
    event_dir = material_root / validate_event_name(evento)
    if event_dir.is_symlink() or not event_dir.is_dir():
        raise FileNotFoundError("evento removido; retenção não persistida")
    state_path = (
        event_state_path(project_root, evento)
        if project_root is not None
        else event_dir / ".processamento" / "state.json"
    )
    if state_path.is_symlink() or not _inside(state_path, event_dir):
        raise ValueError("estado do evento fora da pasta; persistência recusada")
    try:
        state = json.loads(state_path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        state = {}
    if not isinstance(state, dict):
        raise ValueError("estado do evento inválido")
    state["audio_retention"] = retention
    _assert_locks_current(*lock_guards)
    event_guard = next(
        (
            guard
            for guard in lock_guards
            if getattr(guard, "event_fd", None) is not None
        ),
        None,
    )
    if event_guard is not None:
        if event_guard.control_fd is None:
            raise ValueError("lock do evento sem diretório de controle")
        _atomic_write_json_at(event_guard.control_fd, "state.json", state)
        event_guard.assert_current()
    else:
        _atomic_write_json(state_path, state)

    manifest_root = (
        jobs_root(project_root)
        if project_root is not None
        else material_root / ".processamento" / "jobs"
    )
    if manifest_root.is_symlink() or not _inside(manifest_root, material_root):
        return
    for manifest_path in manifest_root.glob("*.json"):
        if manifest_path.is_symlink() or not _inside(manifest_path, manifest_root):
            continue
        try:
            job = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            continue
        if not isinstance(job, dict):
            continue
        states = job.get("events_state")
        event_state = states.get(evento) if isinstance(states, dict) else None
        if not isinstance(event_state, dict):
            continue
        if job.get("status") in ACTIVE_STATUSES or event_state.get(
            "status"
        ) in ACTIVE_STATUSES:
            continue
        event_state["audio_retention"] = retention
        _assert_locks_current(*lock_guards)
        submission_guard = next(
            (
                guard
                for guard in lock_guards
                if getattr(guard, "event_fd", None) is None
            ),
            None,
        )
        if submission_guard is not None:
            save_job(project_root, job, lock_guard=submission_guard)
        else:
            _atomic_write_json(manifest_path, job)


def _assert_locks_current(*guards) -> None:
    for guard in guards:
        if guard is not None:
            guard.assert_current()


def _avaliar_evento_para_retencao(
    event_dir: Path,
    evento: str,
    root_resolved: Path,
    dias: int,
    limite: datetime,
    project_root: Path | None,
) -> tuple[Path | None, str | None]:
    if event_dir.is_symlink() or not event_dir.is_dir() or not _inside(
        event_dir, root_resolved
    ):
        return None, "pasta do evento fora do material"

    audio_dir = event_dir / "audio"
    if not audio_dir.exists():
        return None, None
    if audio_dir.is_symlink() or not _inside(audio_dir, event_dir):
        return None, "pasta de áudio fora do evento"
    wavs = [
        wav
        for wav in audio_dir.glob("*.wav")
        if wav.is_file() and not wav.is_symlink() and _inside(wav, event_dir)
    ]
    if not wavs:
        return None, "nenhum WAV válido encontrado"
    if _evento_tem_job_ativo(root_resolved, evento, project_root):
        return None, "job de processamento ativo"

    mais_recente = max(wavs, key=lambda wav: wav.stat().st_mtime)
    if datetime.fromtimestamp(mais_recente.stat().st_mtime) >= limite:
        return None, "áudio ainda dentro da retenção"
    if not _validar_saida(event_dir, evento, "alinhar"):
        return None, "transcrição diarizada ausente ou inválida"
    if not _validar_saida(event_dir, evento, "notas"):
        return None, "notas ausentes ou inválidas"
    return audio_dir, None


def _remove_tree_entry_at(
    parent_fd: int,
    name: str,
    display_path: Path,
    removed_files: list[str],
    lock_guards: tuple,
) -> None:
    entry = os.stat(name, dir_fd=parent_fd, follow_symlinks=False)
    if not stat.S_ISDIR(entry.st_mode):
        _assert_locks_current(*lock_guards)
        os.unlink(name, dir_fd=parent_fd)
        removed_files.append(str(display_path))
        return

    flags = (
        os.O_RDONLY
        | getattr(os, "O_DIRECTORY", 0)
        | getattr(os, "O_NOFOLLOW", 0)
        | getattr(os, "O_CLOEXEC", 0)
    )
    try:
        child_fd = os.open(name, flags, dir_fd=parent_fd)
    except OSError as error:
        raise ValueError(f"pasta de áudio foi substituída: {display_path}") from error
    try:
        opened = os.fstat(child_fd)
        if (entry.st_dev, entry.st_ino) != (opened.st_dev, opened.st_ino):
            raise ValueError(f"pasta de áudio foi substituída: {display_path}")
        for child_name in os.listdir(child_fd):
            _remove_tree_entry_at(
                child_fd,
                child_name,
                display_path / child_name,
                removed_files,
                lock_guards,
            )
        _assert_locks_current(*lock_guards)
        current = os.stat(name, dir_fd=parent_fd, follow_symlinks=False)
        if (
            not stat.S_ISDIR(current.st_mode)
            or (current.st_dev, current.st_ino) != (opened.st_dev, opened.st_ino)
        ):
            raise ValueError(f"pasta de áudio foi substituída: {display_path}")
        os.rmdir(name, dir_fd=parent_fd)
    finally:
        os.close(child_fd)


def _remover_audio_e_persistir(
    audio_dir: Path,
    evento: str,
    dias: int,
    root_resolved: Path,
    project_root: Path | None,
    lock_guards: tuple = (),
) -> list[str]:
    event_files = []
    _assert_locks_current(*lock_guards)
    event_guard = next(
        (
            guard for guard in lock_guards
            if getattr(guard, "event_fd", None) is not None
        ),
        None,
    )
    if event_guard is not None:
        if audio_dir.name != "audio" or event_guard.event_fd is None:
            raise ValueError("pasta de áudio não corresponde ao evento bloqueado")
        _remove_tree_entry_at(
            event_guard.event_fd,
            "audio",
            audio_dir,
            event_files,
            lock_guards,
        )
    else:
        for path in audio_dir.rglob("*"):
            if path.is_file():
                _assert_locks_current(*lock_guards)
                path.unlink()
                event_files.append(str(path))
        for directory in sorted(audio_dir.rglob("*"), reverse=True):
            if (
                directory.is_dir()
                and not directory.is_symlink()
                and not any(directory.iterdir())
            ):
                _assert_locks_current(*lock_guards)
                directory.rmdir()
        if audio_dir.exists() and not any(audio_dir.iterdir()):
            _assert_locks_current(*lock_guards)
            audio_dir.rmdir()

    retention = {
        "status": "removed",
        "removed_at": _now(),
        "days": dias,
    }
    if project_root is not None:
        _assert_locks_current(*lock_guards)
        _persistir_audio_removido(
            root_resolved, evento, retention, project_root, lock_guards
        )
    return event_files


def _validar_saida(event_dir: Path, evento: str, stage: str) -> bool:
    output = (
        event_dir / "transcricoes" / f"{evento}.md"
        if stage == "alinhar"
        else event_dir / "notas" / f"{evento}.md"
    )
    if output.is_symlink() or not _inside(output, event_dir):
        return False
    try:
        return validate_stage_output(stage, output)
    except (OSError, UnicodeDecodeError, ValueError):
        return False


def _executar_limpeza_audios(
    material_dir: str, dias: int, project_root: Path | None
) -> dict:
    if (
        not isinstance(dias, int)
        or isinstance(dias, bool)
        or not 1 <= dias <= MAX_RETENTION_DAYS
    ):
        raise ValueError("dias de retenção deve ser um inteiro entre 1 e 9999")

    limite = datetime.now() - timedelta(days=dias)
    removed_files = []
    removed_events = []
    ignored_events = []
    material_root = Path(material_dir)
    if not material_root.exists():
        return {
            "removed_files": removed_files,
            "removed_events": removed_events,
            "ignored_events": ignored_events,
        }
    root_resolved = material_root.resolve()
    submit_context = (
        submission_lock(project_root)
        if project_root is not None
        else nullcontext(None)
    )
    with submit_context as submission_guard:
        _assert_locks_current(submission_guard)
        try:
            event_dirs = list(material_root.iterdir())
        except FileNotFoundError:
            event_dirs = []
        for event_dir in event_dirs:
            _assert_locks_current(submission_guard)
            evento = event_dir.name
            try:
                validate_event_name(evento)
            except ValueError:
                continue

            audio_dir, ignored_reason = _avaliar_evento_para_retencao(
                event_dir, evento, root_resolved, dias, limite, project_root
            )
            if ignored_reason:
                ignored_events.append(
                    {"event": evento, "reason": ignored_reason}
                )
                continue
            if audio_dir is None:
                continue

            if project_root is None:
                _assert_locks_current(submission_guard)
                removed_files.extend(
                    _remover_audio_e_persistir(
                        audio_dir,
                        evento,
                        dias,
                        root_resolved,
                        project_root,
                        (submission_guard,),
                    )
                )
                removed_events.append(evento)
                continue

            try:
                with event_lock(project_root, evento) as event_guard:
                    lock_guards = tuple(
                        guard
                        for guard in (submission_guard, event_guard)
                        if guard is not None
                    )
                    _assert_locks_current(*lock_guards)
                    audio_dir, ignored_reason = _avaliar_evento_para_retencao(
                        event_dir,
                        evento,
                        root_resolved,
                        dias,
                        limite,
                        project_root,
                    )
                    if ignored_reason:
                        ignored_events.append(
                            {"event": evento, "reason": ignored_reason}
                        )
                        continue
                    if audio_dir is None:
                        continue
                    _assert_locks_current(*lock_guards)
                    removed_files.extend(
                        _remover_audio_e_persistir(
                            audio_dir,
                            evento,
                            dias,
                            root_resolved,
                            project_root,
                            lock_guards,
                        )
                    )
                    removed_events.append(evento)
            except JobAlreadyRunning:
                ignored_events.append(
                    {"event": evento, "reason": "evento ativo ou em uso"}
                )

    return {
        "removed_files": removed_files,
        "removed_events": removed_events,
        "ignored_events": ignored_events,
    }


def executar_limpeza_audios(
    material_dir: str, dias: int, *, project_root: Path
) -> dict:
    """Remove áudio elegível e persiste o estado de retenção do evento."""
    return _executar_limpeza_audios(material_dir, dias, Path(project_root))


def limpar_audios_antigos(material_dir: str, dias: int) -> list[str]:
    """Compatibilidade: devolve os caminhos de áudio removidos."""
    return _executar_limpeza_audios(material_dir, dias, None)["removed_files"]


def main():
    cfg = load_config()
    result = executar_limpeza_audios(
        cfg["caminhos"]["material_dir"],
        cfg["limpeza"]["dias_retencao_audio"],
        project_root=ROOT,
    )
    for path in result["removed_files"]:
        print(f"Apagado: {path}")
    print(f"Total: {len(result['removed_files'])}")


if __name__ == "__main__":
    main()
