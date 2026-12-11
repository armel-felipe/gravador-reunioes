import json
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
    save_job(tmp_path, job)
    return job


def _client(tmp_path):
    return TestClient(create_dashboard_app(tmp_path))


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
    assert 'id="jobs"' in response.text
    assert 'id="connection-status"' in response.text
    assert 'id="date-filter"' in response.text
    assert 'id="status-filter"' in response.text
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


def test_rotas_de_captura_continuam_disponiveis_apos_registrar_painel():
    client = TestClient(capture_app)

    assert client.get("/health").json() == {"status": "ok"}
    with pytest.raises(WebSocketDisconnect) as error:
        with client.websocket_connect(
            "/ws", headers={"origin": "https://example.invalid"}
        ):
            pass
    assert error.value.code == 1008
