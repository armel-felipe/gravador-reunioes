import json
import os
import shutil
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

sys.path.insert(0, str(Path(__file__).parent.parent))

from scripts.processamento import create_job, save_job, stage_output_path
import server.dashboard as dashboard_module
from server.dashboard import create_dashboard_app
from server.main import app as capture_app


EVENT = "2026_10_21_09_00_reuniao"


def _project(tmp_path):
    (tmp_path / "config.yaml").write_text(
        'caminhos:\n  material_dir: "99_material"\n'
        "limpeza:\n  dias_retencao_audio: 5\n",
        encoding="utf-8",
    )
    audio = tmp_path / "99_material" / EVENT / "audio"
    audio.mkdir(parents=True)
    (audio / f"{EVENT}.wav").write_bytes(b"fixture")
    return tmp_path


def _job(tmp_path, status="completed"):
    job = create_job(
        tmp_path,
        [EVENT],
        participants_by_event={EVENT: ["Ana", "Bruno"]},
    )
    job["status"] = status
    for state in job["events_state"].values():
        state["status"] = status
    save_job(tmp_path, job)
    return job


def _client(tmp_path):
    return TestClient(create_dashboard_app(tmp_path))


def _add_audio_event(tmp_path, event):
    audio = tmp_path / "99_material" / event / "audio"
    audio.mkdir(parents=True)
    (audio / f"{event}.wav").write_bytes(b"fixture")


def _final_artifacts(tmp_path, event=EVENT):
    transcription = stage_output_path(tmp_path, event, "alinhar")
    notes = stage_output_path(tmp_path, event, "notas")
    transcription.parent.mkdir(parents=True, exist_ok=True)
    notes.parent.mkdir(parents=True, exist_ok=True)
    transcription.write_text("# Transcrição diarizada\n", encoding="utf-8")
    notes.write_text("# Notas\n", encoding="utf-8")
    return transcription, notes


def _make_audio_old(tmp_path, event=EVENT, days=10):
    wav = tmp_path / "99_material" / event / "audio" / f"{event}.wav"
    timestamp = time.time() - days * 86400
    os.utime(wav, (timestamp, timestamp))
    return wav


def test_jobs_api_lista_evento_pendente_sem_job(tmp_path):
    _project(tmp_path)

    response = _client(tmp_path).get("/api/jobs")

    assert response.status_code == 200
    assert response.json()["pending_events"] == [EVENT]


def test_jobs_api_inclui_padrao_de_retencao_configurado(tmp_path):
    _project(tmp_path)

    response = _client(tmp_path).get("/api/jobs")

    assert response.status_code == 200
    assert response.json()["audio_retention_days"] == 5


def test_jobs_api_ignora_pendente_sem_audio_ou_com_notas(tmp_path):
    _project(tmp_path)
    (tmp_path / "99_material" / EVENT / "audio" / f"{EVENT}.wav").unlink()
    event_with_notes = "2026_10_22_09_00_com_notas"
    _add_audio_event(tmp_path, event_with_notes)
    notes = stage_output_path(tmp_path, event_with_notes, "notas")
    notes.parent.mkdir(parents=True)
    notes.write_text("# notas\n", encoding="utf-8")

    response = _client(tmp_path).get("/api/jobs")

    assert response.status_code == 200
    assert response.json()["pending_events"] == []


def test_jobs_api_exclui_eventos_ativos_e_mantem_falhos_pendentes(tmp_path):
    _project(tmp_path)
    _job(tmp_path, "running")

    queued_event = "2026_10_22_09_00_na_fila"
    review_event = "2026_10_22_09_00_em_revisao"
    failed_event = "2026_10_23_09_00_falhou"
    interrupted_event = "2026_10_24_09_00_interrompido"
    for event in (queued_event, review_event, failed_event, interrupted_event):
        _add_audio_event(tmp_path, event)

    queued_job = create_job(
        tmp_path, [queued_event], participants_by_event={queued_event: ["Ana"]}
    )
    queued_job["status"] = "queued"
    queued_job["events_state"][queued_event]["status"] = "queued"
    save_job(tmp_path, queued_job)

    review_job = create_job(
        tmp_path, [review_event], participants_by_event={review_event: ["Ana"]}
    )
    review_job["status"] = "completed"
    review_job["events_state"][review_event]["status"] = (
        "awaiting_speaker_review"
    )
    save_job(tmp_path, review_job)

    for event, status in (
        (failed_event, "failed"),
        (interrupted_event, "interrupted"),
    ):
        job = create_job(
            tmp_path, [event], participants_by_event={event: ["Ana"]}
        )
        job["status"] = status
        job["events_state"][event]["status"] = status
        save_job(tmp_path, job)

    response = _client(tmp_path).get("/api/jobs")

    assert response.status_code == 200
    assert response.json()["pending_events"] == [failed_event, interrupted_event]


def test_jobs_api_exclui_eventos_ativos_alem_dos_vinte_jobs_exibidos(tmp_path):
    _project(tmp_path)
    active_events = [EVENT] + [
        f"2026_10_22_09_00_ativo_{index:02d}" for index in range(20)
    ]
    for index, event in enumerate(active_events):
        if event != EVENT:
            _add_audio_event(tmp_path, event)
        job = create_job(
            tmp_path, [event], participants_by_event={event: ["Ana"]}
        )
        job["status"] = "running"
        job["created_at"] = f"2026-10-21T00:{index:02d}:00+00:00"
        job["events_state"][event]["status"] = "running"
        save_job(tmp_path, job)

    response = _client(tmp_path).get("/api/jobs")

    assert response.status_code == 200
    assert len(response.json()["jobs"]) == 20
    assert response.json()["pending_events"] == []


def test_jobs_api_retorna_lista_de_pendentes_vazia_sem_diretorio_de_material(
    tmp_path,
):
    _project(tmp_path)
    shutil.rmtree(tmp_path / "99_material")

    response = _client(tmp_path).get("/api/jobs")

    assert response.status_code == 200
    assert response.json()["pending_events"] == []


def test_jobs_api_inclui_artifacts_e_warnings_sem_quebrar_lista(tmp_path):
    _project(tmp_path)
    job = _job(tmp_path, "completed_with_errors")
    transcription = stage_output_path(tmp_path, EVENT, "alinhar")
    notes = stage_output_path(tmp_path, EVENT, "notas")
    transcription.parent.mkdir(parents=True, exist_ok=True)
    notes.parent.mkdir(parents=True, exist_ok=True)
    transcription.write_text("# transcrição\n", encoding="utf-8")
    notes.write_text("# notas\n", encoding="utf-8")
    jobs_dir = tmp_path / "99_material/.processamento/jobs"
    (jobs_dir / "bad.json").write_text("{", encoding="utf-8")

    response = _client(tmp_path).get("/api/jobs")

    assert response.status_code == 200
    payload = response.json()
    assert payload["jobs"][0]["status"] == "completed_with_errors"
    assert payload["jobs"][0]["artifacts_by_event"][EVENT] == {
        "transcricao": f"/api/jobs/{job['job_id']}/events/{EVENT}/artifacts/transcricao",
        "notas": f"/api/jobs/{job['job_id']}/events/{EVENT}/artifacts/notas",
    }
    assert any("bad.json" in warning for warning in payload["warnings"])


def test_jobs_api_oculta_evento_concluido_sem_audio_com_notas_validas(tmp_path):
    _project(tmp_path)
    _job(tmp_path, "completed")
    notes = stage_output_path(tmp_path, EVENT, "notas")
    notes.parent.mkdir(parents=True, exist_ok=True)
    notes.write_text("# notas concluídas\n", encoding="utf-8")
    (tmp_path / "99_material" / EVENT / "audio" / f"{EVENT}.wav").unlink()

    response = _client(tmp_path).get("/api/jobs")

    assert response.status_code == 200
    assert response.json()["jobs"] == []


def test_jobs_api_mantem_evento_com_audio_removido_visivel(tmp_path):
    _project(tmp_path)
    job = _job(tmp_path, "completed")
    notes = stage_output_path(tmp_path, EVENT, "notas")
    notes.parent.mkdir(parents=True, exist_ok=True)
    notes.write_text("# notas concluídas\n", encoding="utf-8")
    (tmp_path / "99_material" / EVENT / "audio" / f"{EVENT}.wav").unlink()
    job["events_state"][EVENT]["audio_retention"] = {
        "status": "removed",
        "removed_at": "2026-12-23T10:00:00+00:00",
        "days": 5,
    }
    save_job(tmp_path, job)

    response = _client(tmp_path).get("/api/jobs")

    assert response.status_code == 200
    visible = response.json()["jobs"][0]
    assert visible["events"] == [EVENT]
    assert visible["events_state"][EVENT]["status"] == "completed"
    assert visible["events_state"][EVENT]["audio_retention"]["status"] == "removed"


def test_jobs_api_mantem_evento_sem_audio_sem_notas(tmp_path):
    _project(tmp_path)
    _job(tmp_path, "completed")
    (tmp_path / "99_material" / EVENT / "audio" / f"{EVENT}.wav").unlink()

    response = _client(tmp_path).get("/api/jobs")

    assert response.status_code == 200
    assert response.json()["jobs"][0]["events"] == [EVENT]


def test_jobs_api_oculta_evento_deletado_e_persiste_estado(tmp_path):
    _project(tmp_path)
    job = _job(tmp_path, "completed")
    shutil.rmtree(tmp_path / "99_material" / EVENT)

    response = _client(tmp_path).get("/api/jobs")

    assert response.status_code == 200
    assert response.json()["jobs"] == []
    manifest_path = (
        tmp_path / "99_material/.processamento/jobs" / f"{job['job_id']}.json"
    )
    persisted = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert persisted["status"] == "deleted"
    assert persisted["events_state"][EVENT]["status"] == "deleted"


def test_jobs_api_oculta_somente_evento_removido_de_job_multiplo(tmp_path):
    _project(tmp_path)
    other_event = "2026_10_22_09_00_outra_reuniao"
    other_audio = tmp_path / "99_material" / other_event / "audio"
    other_audio.mkdir(parents=True)
    (other_audio / f"{other_event}.wav").write_bytes(b"fixture")
    job = create_job(
        tmp_path,
        [EVENT, other_event],
        participants_by_event={EVENT: ["Ana"], other_event: ["Bruno"]},
    )
    job["status"] = "completed"
    for state in job["events_state"].values():
        state["status"] = "completed"
    save_job(tmp_path, job)
    shutil.rmtree(tmp_path / "99_material" / EVENT)

    response = _client(tmp_path).get("/api/jobs")

    assert response.status_code == 200
    visible_job = response.json()["jobs"][0]
    assert visible_job["status"] == "completed"
    assert visible_job["events"] == [other_event]
    assert list(visible_job["events_state"]) == [other_event]
    assert list(visible_job["participants_by_event"]) == [other_event]


def test_jobs_api_preserva_job_ativo_com_pasta_removida(tmp_path):
    _project(tmp_path)
    job = _job(tmp_path, "running")
    shutil.rmtree(tmp_path / "99_material" / EVENT)

    response = _client(tmp_path).get("/api/jobs")

    assert response.status_code == 200
    assert response.json()["jobs"][0]["events"] == [EVENT]
    assert response.json()["jobs"][0]["status"] == "running"
    manifest_path = (
        tmp_path / "99_material/.processamento/jobs" / f"{job['job_id']}.json"
    )
    persisted = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert persisted["status"] == "running"


def test_jobs_api_mantem_job_ativo_sem_audio_mesmo_com_notas(tmp_path):
    _project(tmp_path)
    _job(tmp_path, "running")
    notes = stage_output_path(tmp_path, EVENT, "notas")
    notes.parent.mkdir(parents=True, exist_ok=True)
    notes.write_text("# notas\n", encoding="utf-8")
    (tmp_path / "99_material" / EVENT / "audio" / f"{EVENT}.wav").unlink()

    response = _client(tmp_path).get("/api/jobs")

    assert response.status_code == 200
    assert response.json()["jobs"][0]["events"] == [EVENT]


def test_delete_event_api_requer_confirmacao_exata_sem_alterar_disco(tmp_path):
    _project(tmp_path)
    client = _client(tmp_path)
    event_dir = tmp_path / "99_material" / EVENT

    for payload in ({}, {"confirmation": "excluir"}, {"confirmation": "EXCLUIR "}):
        response = client.post(f"/api/events/{EVENT}/delete", json=payload)
        assert response.status_code == 422
        assert event_dir.is_dir()


def test_delete_event_api_remove_pasta_e_reconcilia_job_em_lote(tmp_path):
    _project(tmp_path)
    sibling = "2026_10_22_09_00_outra_reuniao"
    _add_audio_event(tmp_path, sibling)
    job = create_job(
        tmp_path,
        [EVENT, sibling],
        participants_by_event={EVENT: ["Ana"], sibling: ["Bruno"]},
    )
    job["status"] = "completed"
    for state in job["events_state"].values():
        state["status"] = "completed"
    save_job(tmp_path, job)

    response = _client(tmp_path).post(
        f"/api/events/{EVENT}/delete", json={"confirmation": "EXCLUIR"}
    )

    assert response.status_code == 200
    assert response.json() == {"event": EVENT, "status": "deleted"}
    assert not (tmp_path / "99_material" / EVENT).exists()
    persisted = json.loads(
        (
            tmp_path
            / "99_material/.processamento/jobs"
            / f"{job['job_id']}.json"
        ).read_text(encoding="utf-8")
    )
    assert persisted["events_state"][EVENT]["status"] == "deleted"
    assert persisted["events_state"][sibling]["status"] == "completed"
    listed = _client(tmp_path).get("/api/jobs").json()["jobs"]
    assert len(listed) == 1
    assert listed[0]["events"] == [sibling]


@pytest.mark.parametrize(
    ("job_status", "event_status"),
    [
        ("queued", "queued"),
        ("running", "running"),
        ("completed", "awaiting_speaker_review"),
    ],
)
def test_delete_event_api_rejeita_job_ativo_ou_em_revisao(
    tmp_path, job_status, event_status
):
    _project(tmp_path)
    job = _job(tmp_path, job_status)
    job["events_state"][EVENT]["status"] = event_status
    save_job(tmp_path, job)

    response = _client(tmp_path).post(
        f"/api/events/{EVENT}/delete", json={"confirmation": "EXCLUIR"}
    )

    assert response.status_code == 409
    assert (tmp_path / "99_material" / EVENT / "audio" / f"{EVENT}.wav").is_file()


def test_delete_event_api_retorna_404_para_evento_ausente(tmp_path):
    _project(tmp_path)
    missing = "2026_10_22_09_00_ausente"

    response = _client(tmp_path).post(
        f"/api/events/{missing}/delete", json={"confirmation": "EXCLUIR"}
    )

    assert response.status_code == 404
    assert (tmp_path / "99_material" / EVENT).is_dir()


def test_delete_event_api_rejeita_pasta_de_evento_symlink(tmp_path):
    _project(tmp_path)
    external = tmp_path / "outside" / EVENT
    external.mkdir(parents=True)
    marker = external / "nao-apagar.txt"
    marker.write_text("fora do material", encoding="utf-8")
    event_dir = tmp_path / "99_material" / EVENT
    shutil.rmtree(event_dir)
    event_dir.symlink_to(external, target_is_directory=True)

    response = _client(tmp_path).post(
        f"/api/events/{EVENT}/delete", json={"confirmation": "EXCLUIR"}
    )

    assert response.status_code == 422
    assert marker.read_text(encoding="utf-8") == "fora do material"


@pytest.mark.parametrize("target", [".processamento", "pasta-generica"])
def test_delete_event_api_rejeita_pastas_que_nao_sao_eventos(
    tmp_path, target
):
    _project(tmp_path)
    target_dir = tmp_path / "99_material" / target
    target_dir.mkdir()
    sentinel = target_dir / "preservar.txt"
    sentinel.write_text("preservar", encoding="utf-8")

    response = _client(tmp_path).post(
        f"/api/events/{target}/delete", json={"confirmation": "EXCLUIR"}
    )

    assert response.status_code == 422
    assert sentinel.read_text(encoding="utf-8") == "preservar"


def test_artifacts_sao_servidos_apenas_para_job_evento_e_tipo_conhecidos(tmp_path):
    _project(tmp_path)
    job = _job(tmp_path)
    transcription = stage_output_path(tmp_path, EVENT, "alinhar")
    transcription.parent.mkdir(parents=True, exist_ok=True)
    transcription.write_text("# conteúdo seguro\n", encoding="utf-8")
    client = _client(tmp_path)

    response = client.get(
        f"/api/jobs/{job['job_id']}/events/{EVENT}/artifacts/transcricao"
    )

    assert response.status_code == 200
    assert response.text == "# conteúdo seguro\n"
    assert client.get(
        f"/api/jobs/{job['job_id']}/events/{EVENT}/artifacts/desconhecido"
    ).status_code == 404
    assert client.get(
        f"/api/jobs/{job['job_id']}/events/../artifacts/transcricao"
    ).status_code in {404, 400}
    assert client.get(
        f"/api/jobs/{job['job_id']}/events/outro/artifacts/transcricao"
    ).status_code == 404


def test_artifact_vazio_nao_e_exposto(tmp_path):
    _project(tmp_path)
    job = _job(tmp_path)
    transcription = stage_output_path(tmp_path, EVENT, "alinhar")
    transcription.parent.mkdir(parents=True, exist_ok=True)
    transcription.write_text("", encoding="utf-8")

    response = _client(tmp_path).get(
        f"/api/jobs/{job['job_id']}/events/{EVENT}/artifacts/transcricao"
    )

    assert response.status_code == 404


def test_artifact_route_rejeita_jobs_root_simbolico(tmp_path):
    _project(tmp_path)
    job = _job(tmp_path)
    jobs_dir = tmp_path / "99_material/.processamento/jobs"
    outside = tmp_path / "outside-jobs"
    outside.mkdir()
    (outside / f"{job['job_id']}.json").write_text(
        (jobs_dir / f"{job['job_id']}.json").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    (jobs_dir / f"{job['job_id']}.json").unlink()
    jobs_dir.rmdir()
    jobs_dir.symlink_to(outside, target_is_directory=True)
    transcription = stage_output_path(tmp_path, EVENT, "alinhar")
    transcription.parent.mkdir(parents=True, exist_ok=True)
    transcription.write_text("# conteúdo\n", encoding="utf-8")

    response = _client(tmp_path).get(
        f"/api/jobs/{job['job_id']}/events/{EVENT}/artifacts/transcricao"
    )

    assert response.status_code == 404


def test_open_artifacts_abre_no_orca_com_caminhos_validados(
    tmp_path, monkeypatch
):
    _project(tmp_path)
    job = _job(tmp_path)
    transcription, notes = _final_artifacts(tmp_path)
    commands = []
    fallbacks = []
    monkeypatch.setattr(
        shutil,
        "which",
        lambda name: "/opt/homebrew/bin/orca" if name == "orca" else None,
    )

    def run(command, **kwargs):
        commands.append((command, kwargs))

    monkeypatch.setattr(
        dashboard_module.subprocess,
        "run",
        run,
    )
    monkeypatch.setattr(
        dashboard_module.subprocess,
        "Popen",
        lambda command, **kwargs: fallbacks.append((command, kwargs)),
    )
    client = _client(tmp_path)

    for artifact in ("transcricao", "notas"):
        response = client.post(
            f"/api/jobs/{job['job_id']}/events/{EVENT}/artifacts/{artifact}/open"
        )
        assert response.status_code == 202

    assert commands == [
        (
            [
                "/opt/homebrew/bin/orca",
                "file",
                "open",
                str(transcription.resolve()),
                "--focus",
                "--json",
            ],
            {
                "cwd": tmp_path,
                "check": True,
                "capture_output": True,
                "text": True,
            },
        ),
        (
            [
                "/opt/homebrew/bin/orca",
                "file",
                "open",
                str(notes.resolve()),
                "--focus",
                "--json",
            ],
            {
                "cwd": tmp_path,
                "check": True,
                "capture_output": True,
                "text": True,
            },
        ),
    ]
    assert fallbacks == []


def test_open_artifacts_aceita_caminho_com_espacos_e_unicode(tmp_path, monkeypatch):
    project_root = tmp_path / "projeto com café"
    project_root.mkdir()
    _project(project_root)
    job = _job(project_root)
    transcription, _ = _final_artifacts(project_root)
    commands = []
    monkeypatch.setattr(
        shutil,
        "which",
        lambda name: "/opt/homebrew/bin/orca" if name == "orca" else None,
    )
    monkeypatch.setattr(
        dashboard_module.subprocess,
        "run",
        lambda command, **kwargs: commands.append((command, kwargs)),
    )
    monkeypatch.setattr(
        dashboard_module.subprocess,
        "Popen",
        lambda *args, **kwargs: pytest.fail("não deve usar o app padrão"),
    )

    response = _client(project_root).post(
        f"/api/jobs/{job['job_id']}/events/{EVENT}/artifacts/transcricao/open"
    )

    assert response.status_code == 202
    assert commands == [
        (
            [
                "/opt/homebrew/bin/orca",
                "file",
                "open",
                str(transcription.resolve()),
                "--focus",
                "--json",
            ],
            {
                "cwd": project_root,
                "check": True,
                "capture_output": True,
                "text": True,
            },
        )
    ]


def test_open_artifacts_retorna_erro_quando_orca_indisponivel(
    tmp_path, monkeypatch
):
    _project(tmp_path)
    job = _job(tmp_path)
    _final_artifacts(tmp_path)
    launched = []
    monkeypatch.setattr(shutil, "which", lambda _: None)
    monkeypatch.setattr(
        dashboard_module,
        "ORCA_BUNDLE_CLI",
        tmp_path / "Orca.app/Contents/Resources/bin/orca",
        raising=False,
    )
    monkeypatch.setattr(
        dashboard_module.subprocess,
        "run",
        lambda *args, **kwargs: launched.append((args, kwargs)),
    )
    monkeypatch.setattr(
        dashboard_module.subprocess,
        "Popen",
        lambda *args, **kwargs: launched.append((args, kwargs)),
    )

    response = _client(tmp_path).post(
        f"/api/jobs/{job['job_id']}/events/{EVENT}/artifacts/notas/open"
    )

    assert response.status_code == 503
    assert launched == []


def test_open_artifacts_usa_cli_embutido_quando_orca_falta_no_path(
    tmp_path, monkeypatch
):
    _project(tmp_path)
    job = _job(tmp_path)
    transcription, _ = _final_artifacts(tmp_path)
    embedded_cli = (
        tmp_path / "Orca.app/Contents/Resources/bin/orca"
    )
    embedded_cli.parent.mkdir(parents=True)
    embedded_cli.write_text("#!/bin/sh\n", encoding="utf-8")
    commands = []
    monkeypatch.setattr(shutil, "which", lambda _: None)
    monkeypatch.setattr(
        dashboard_module,
        "ORCA_BUNDLE_CLI",
        embedded_cli,
        raising=False,
    )
    monkeypatch.setattr(
        dashboard_module.subprocess,
        "run",
        lambda command, **kwargs: commands.append((command, kwargs)),
    )
    monkeypatch.setattr(
        dashboard_module.subprocess,
        "Popen",
        lambda *args, **kwargs: pytest.fail("não deve usar o app padrão"),
    )

    response = _client(tmp_path).post(
        f"/api/jobs/{job['job_id']}/events/{EVENT}/artifacts/transcricao/open"
    )

    assert response.status_code == 202
    assert commands[0][0] == [
        str(embedded_cli),
        "file",
        "open",
        str(transcription.resolve()),
        "--focus",
        "--json",
    ]
    assert commands[0][1] == {
        "cwd": tmp_path,
        "check": True,
        "capture_output": True,
        "text": True,
    }


def test_open_artifacts_retorna_erro_quando_orca_falha_sem_fallback(
    tmp_path, monkeypatch
):
    _project(tmp_path)
    job = _job(tmp_path)
    _, notes = _final_artifacts(tmp_path)
    commands = []
    fallbacks = []
    monkeypatch.setattr(
        shutil,
        "which",
        lambda name: "/opt/homebrew/bin/orca" if name == "orca" else None,
    )

    def run(command, **kwargs):
        commands.append((command, kwargs))
        raise dashboard_module.subprocess.CalledProcessError(1, command)

    monkeypatch.setattr(dashboard_module.subprocess, "run", run)
    monkeypatch.setattr(
        dashboard_module.subprocess,
        "Popen",
        lambda *args, **kwargs: fallbacks.append((args, kwargs)),
    )

    response = _client(tmp_path).post(
        f"/api/jobs/{job['job_id']}/events/{EVENT}/artifacts/notas/open"
    )

    assert response.status_code == 503
    assert commands[0][0] == [
        "/opt/homebrew/bin/orca",
        "file",
        "open",
        str(notes.resolve()),
        "--focus",
        "--json",
    ]
    assert fallbacks == []


def test_open_artifact_rejeita_job_evento_tipo_e_symlink_invalidos(
    tmp_path, monkeypatch
):
    _project(tmp_path)
    job = _job(tmp_path)
    transcription, _ = _final_artifacts(tmp_path)
    outside = tmp_path / "outside.md"
    outside.write_text("# externo\n", encoding="utf-8")
    transcription.unlink()
    transcription.symlink_to(outside)
    launched = []
    monkeypatch.setattr(
        shutil,
        "which",
        lambda name: "/opt/homebrew/bin/orca" if name == "orca" else None,
    )
    monkeypatch.setattr(
        dashboard_module.subprocess,
        "Popen",
        lambda command, **kwargs: launched.append(command),
    )
    monkeypatch.setattr(
        dashboard_module.subprocess,
        "run",
        lambda command, **kwargs: launched.append(command),
    )
    client = _client(tmp_path)

    responses = [
        client.post(
            f"/api/jobs/{'f' * 32}/events/{EVENT}/artifacts/transcricao/open"
        ),
        client.post(
            f"/api/jobs/{job['job_id']}/events/outro/artifacts/transcricao/open"
        ),
        client.post(
            f"/api/jobs/{job['job_id']}/events/{EVENT}/artifacts/desconhecido/open"
        ),
        client.post(
            f"/api/jobs/{job['job_id']}/events/{EVENT}/artifacts/transcricao/open"
        ),
    ]

    assert all(response.status_code == 404 for response in responses)
    assert launched == []


@pytest.mark.parametrize("days", [0, -1, True, 10000, "5"])
def test_audio_retention_rejeita_limite_invalido_sem_apagar(tmp_path, days):
    _project(tmp_path)

    response = _client(tmp_path).post("/api/audio/retention", json={"days": days})

    assert response.status_code == 422
    assert (tmp_path / "99_material" / EVENT / "audio" / f"{EVENT}.wav").is_file()


def test_audio_retention_remove_audio_e_retorna_relatorio(tmp_path):
    _project(tmp_path)
    job = _job(tmp_path)
    transcription, notes = _final_artifacts(tmp_path)
    wav = _make_audio_old(tmp_path)

    response = _client(tmp_path).post("/api/audio/retention", json={"days": 5})

    assert response.status_code == 200
    assert response.json()["removed_events"] == [EVENT]
    assert response.json()["removed_files"] == [str(wav)]
    assert response.json()["ignored_events"] == []
    assert not wav.exists()
    assert transcription.is_file()
    assert notes.is_file()
    persisted = json.loads(
        (tmp_path / "99_material/.processamento/jobs" / f"{job['job_id']}.json")
        .read_text(encoding="utf-8")
    )
    assert persisted["events_state"][EVENT]["status"] == "completed"
    assert persisted["events_state"][EVENT]["audio_retention"]["days"] == 5


def test_audio_retention_serializa_execucoes_concorrentes(tmp_path, monkeypatch):
    _project(tmp_path)
    entered = threading.Event()
    release = threading.Event()

    def slow_cleanup(material_dir, days, *, project_root):
        entered.set()
        assert release.wait(timeout=3)
        return {"removed_files": [], "removed_events": [], "ignored_events": []}

    monkeypatch.setattr(
        dashboard_module, "executar_limpeza_audios", slow_cleanup, raising=False
    )
    client = _client(tmp_path)

    with ThreadPoolExecutor(max_workers=1) as executor:
        first = executor.submit(
            client.post, "/api/audio/retention", json={"days": 5}
        )
        assert entered.wait(timeout=3)
        second = client.post("/api/audio/retention", json={"days": 5})
        release.set()
        first_response = first.result(timeout=3)

    assert first_response.status_code == 200
    assert second.status_code == 409


def test_painel_retorna_html_com_contrato_basico(tmp_path):
    _project(tmp_path)

    response = _client(tmp_path).get("/painel")

    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
    assert 'id="connection-status"' in response.text
    assert 'id="period-filter"' in response.text
    assert 'id="period-amount"' in response.text
    assert 'id="period-unit"' in response.text
    for lane in ("waiting", "active", "review", "done", "attention"):
        assert f'id="lane-{lane}-count"' in response.text
        assert f'id="lane-{lane}-items"' in response.text
    assert 'id="period-from"' in response.text
    assert 'id="period-to"' in response.text
    assert 'id="apply-relative-period"' in response.text
    assert 'id="apply-custom-period"' in response.text
    assert 'id="status-filter"' in response.text
    assert "<details" in response.text
    assert 'type="checkbox"' in response.text
    assert 'href="/painel/dashboard.css?v=' in response.text
    assert 'src="/painel/dashboard_filters.js?v=' in response.text
    assert 'src="/painel/dashboard.js?v=' in response.text
    assert "dashboard_filters.js" in response.text
    assert "dashboard.js" in response.text
    assert "dashboard.css" in response.text


def test_painel_assets_e_script_de_atualizacao(tmp_path):
    _project(tmp_path)
    client = _client(tmp_path)

    css = client.get("/painel/dashboard.css")
    filters = client.get("/painel/dashboard_filters.js")
    script = client.get("/painel/dashboard.js")

    assert css.status_code == 200
    assert filters.status_code == 200
    assert script.status_code == 200
    assert "3000" in script.text
    assert "/api/jobs" in script.text
    assert "AbortController" in script.text
    assert "Transcrevendo áudio" in script.text
    assert "Diarizando" in script.text
    assert "Tratando falantes" in script.text
    assert "Criando nota" in script.text
    assert "Concluído parcialmente" in script.text
    assert ".status-filter" in css.text
    assert ".status-options" in css.text
    assert ".period-panel" in css.text
    assert ".period-relative-controls" in css.text
    assert ".period-custom-controls" in css.text
    assert ".card-details {" in css.text
    assert ".details-toggle {" in css.text
    assert "@media (max-width: 650px)" in css.text
    assert ".period-panel { width: 100%; }" in css.text


def test_rotas_de_captura_continuam_disponiveis_apos_registrar_painel():
    client = TestClient(capture_app)

    assert client.get("/health").json() == {"status": "ok"}
    with pytest.raises(WebSocketDisconnect) as error:
        with client.websocket_connect(
            "/ws", headers={"origin": "https://example.invalid"}
        ):
            pass
    assert error.value.code == 1008
