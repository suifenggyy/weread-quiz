import os
import shutil
import stat
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ROUTE_LAUNCHERS = {
    "启动PK.command": '".venv/bin/python" -m weread_quiz pk',
    "启动每日一答-瓜分天数.command":
        '".venv/bin/python" -m weread_quiz daily --route daily-days',
    "启动每日一答-瓜分书币.command":
        '".venv/bin/python" -m weread_quiz daily --route daily-coins',
}


@pytest.mark.parametrize(("name", "command"), ROUTE_LAUNCHERS.items())
def test_route_launcher_has_source_runtime_contract(name, command):
    path = ROOT / name
    text = path.read_text(encoding="ascii")

    assert text.startswith("#!/bin/bash\n")
    assert 'cd "$(dirname "$0")"' in text
    assert 'if [[ ! -x ".venv/bin/python" ]]' in text
    assert command in text
    assert path.stat().st_mode & stat.S_IXUSR


def test_first_configuration_launcher_copies_only_when_missing(tmp_path):
    launcher = tmp_path / "首次配置.command"
    shutil.copyfile(ROOT / "首次配置.command", launcher)
    (tmp_path / ".env.example").write_text("MODEL_NAME=example\n")
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    open_log = tmp_path / "open.log"
    fake_open = fake_bin / "open"
    fake_open.write_text("#!/bin/bash\nprintf '%s\\n' \"$*\" >> \"$OPEN_LOG\"\n")
    fake_open.chmod(0o755)
    env = {
        **os.environ,
        "PATH": f"{fake_bin}:/usr/bin:/bin",
        "OPEN_LOG": str(open_log),
    }

    first = subprocess.run(
        ["/bin/bash", str(launcher)],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert first.returncode == 0
    assert (tmp_path / ".env").read_text() == "MODEL_NAME=example\n"
    assert open_log.read_text().strip() == "-t .env"

    (tmp_path / ".env").write_text("MODEL_NAME=custom\n")
    second = subprocess.run(
        ["/bin/bash", str(launcher)],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert second.returncode == 0
    assert (tmp_path / ".env").read_text() == "MODEL_NAME=custom\n"
    assert open_log.read_text().splitlines() == ["-t .env", "-t .env"]
