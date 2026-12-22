import json
import shutil
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

sys.path.insert(0, str(Path(__file__).parent.parent))

from scripts.processamento import create_job, save_job, stage_output_path
from server.dashboard import create_dashboard_app
from server.main import app as capture_app


EVENT = "2026_10_21_09_00_reuniao"


def _project(tmp_path):
    (tmp_path / "config.yaml").write_text(
        'caminhos:\n  material_dir: "99_material"\n',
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


def test_jobs_api_lista_evento_pendente_sem_job(tmp_path):
    _project(tmp_path)

    response = _client(tmp_path).get("/api/jobs")

    assert response.status_code == 200
    assert response.json()["pending_events"] == [EVENT]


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
