import os
import shutil
import subprocess
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def make_script(path: Path, contents: str) -> None:
    path.write_text(contents)
    path.chmod(0o755)


def prepare_runtime(tmp_path: Path):
    project = tmp_path / "project"
    (project / "native_host").mkdir(parents=True)
    (project / "server").mkdir()
    shutil.copy(ROOT / "native_host/server_control.py", project / "native_host/server_control.py")
    shutil.copy(ROOT / "start.sh", project / "start.sh")
    shutil.copy(ROOT / "native_host/native_host.sh", project / "native_host/native_host.sh")
    bindir = tmp_path / "bin"
    bindir.mkdir()
    make_script(bindir / "ffmpeg", "#!/bin/sh\nexit 0\n")
    make_script(
        bindir / "python3",
        "#!/bin/sh\n"
        "mkdir -p .venv/bin\n"
        "printf '#!/bin/sh\\nexit 0\\n' > .venv/bin/pip\n"
        "chmod +x .venv/bin/pip\n"
        "exit 0\n",
    )
    env = {**os.environ, "PATH": f"{bindir}:/usr/bin:/bin"}
    return project, bindir, env


def test_start_fails_clearly_without_python312_before_creating_venv(tmp_path):
    project, _, env = prepare_runtime(tmp_path)

    result = subprocess.run(
        ["bash", "start.sh"], cwd=project, env=env, text=True, capture_output=True
    )

    assert result.returncode != 0
    assert "python3.12" in result.stderr
    assert not (project / ".venv").exists()


def test_start_reuses_valid_venv_when_python312_is_absent_from_path(tmp_path):
    project, _, env = prepare_runtime(tmp_path)
    venv_python = project / ".venv" / "bin" / "python"
    venv_python.parent.mkdir(parents=True)
    log = tmp_path / "server-python-args"
    make_script(
        venv_python,
        "#!/bin/sh\n"
        "if [ \"$1\" = \"--version\" ]; then echo 'Python 3.12.8'; exit 0; fi\n"
        f"printf '%s\\n' \"$@\" > '{log}'\n",
    )

    result = subprocess.run(
        ["bash", "start.sh"], cwd=project, env=env, text=True, capture_output=True
    )

    assert result.returncode == 0, result.stderr
    assert log.read_text().splitlines() == [
        "-m", "uvicorn", "server.main:app", "--host", "127.0.0.1", "--port", "8765"
    ]


def test_start_preserves_existing_venv_when_python_is_not_312(tmp_path):
    project, bindir, env = prepare_runtime(tmp_path)
    venv = project / ".venv"
    (venv / "bin").mkdir(parents=True)
    marker = venv / "keep-me"
    marker.write_text("existing")
    make_script(
        venv / "bin/python",
        "#!/bin/sh\nprintf 'Python 3.11.9\\n'\n",
    )
    make_script(bindir / "python3.12", "#!/bin/sh\necho 'Python 3.12.8'\n")

    result = subprocess.run(
        ["bash", "start.sh"], cwd=project, env=env, text=True, capture_output=True
    )

    assert result.returncode != 0
    assert "3.12" in result.stderr
    assert marker.read_text() == "existing"


def test_native_host_works_with_chrome_minimal_path_using_project_venv(tmp_path):
    project, _, env = prepare_runtime(tmp_path)
    venv_python = project / ".venv" / "bin" / "python"
    venv_python.parent.mkdir(parents=True)
    log = tmp_path / "venv-python-args"
    make_script(
        venv_python,
        "#!/bin/sh\n"
        "if [ \"$1\" = \"--version\" ]; then echo 'Python 3.12.13'; exit 0; fi\n"
        f"printf '%s\\n' \"$@\" > '{log}'\n",
    )
    chrome_env = {**env, "PATH": "/usr/bin:/bin:/usr/sbin:/sbin"}

    result = subprocess.run(
        ["bash", "native_host/native_host.sh"],
        cwd=project,
        env=chrome_env,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0, result.stderr
    assert log.read_text().splitlines() == [str(project / "native_host/server_control.py")]


def test_native_host_rejects_non_312_project_venv(tmp_path):
    project, _, env = prepare_runtime(tmp_path)
    venv_python = project / ".venv" / "bin" / "python"
    venv_python.parent.mkdir(parents=True)
    make_script(venv_python, "#!/bin/sh\necho 'Python 3.11.9'\n")

    result = subprocess.run(
        ["bash", "native_host/native_host.sh"],
        cwd=project,
        env=env,
        capture_output=True,
        text=True,
    )

    assert result.returncode != 0
    assert "exige Python 3.12" in result.stderr
