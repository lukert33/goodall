"""Tests of the stub `bd` that tests/conftest.py puts first on PATH (goodall-fyth).

A real `bd` run with HOME at an empty folder creates `.beads` and `.config` there, which once
made the doctor's changes-nothing test fail now and then. The stub keeps every test away from the
real `bd`, and fails a test that reached it without saying so.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import seat  # noqa: E402


def snapshot(folder: Path) -> list[tuple[str, float]]:
    entries = []
    for path in sorted(folder.rglob("*")):
        entries.append((str(path.relative_to(folder)), path.stat().st_mtime))
    entries.append((".", folder.stat().st_mtime))
    return entries


@pytest.mark.calls_bd
def test_run_bd_process_leaves_the_home_folder_unchanged(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.chdir(tmp_path)
    before = snapshot(home)

    succeeded, _output, _complaint = seat.run_bd_process(["ready"])

    assert snapshot(home) == before
    assert list(home.iterdir()) == []
    assert succeeded is False
    log = Path(os.environ["GOODALL_STUB_BD_LOG"]).read_text()
    assert log.startswith("ready\t")
    assert "test_run_bd_process_leaves_the_home_folder_unchanged" in log


def test_a_test_that_reaches_the_stub_without_opting_in_is_failed(tmp_path: Path) -> None:
    """Run a small pytest session with this repository's conftest, whose one test starts `bd`."""
    shared_conftest = Path(__file__).resolve().parents[1] / "conftest.py"
    (tmp_path / "conftest.py").write_text(shared_conftest.read_text())
    (tmp_path / "test_calls_bd.py").write_text(
        "import subprocess\n\ndef test_calls_bd():\n    subprocess.run(['bd', 'ready'], check=False)\n"
    )

    completed = subprocess.run(
        [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "-q", str(tmp_path)],
        capture_output=True,
        text=True,
        cwd=tmp_path,
        check=False,
    )

    assert completed.returncode != 0
    assert "A real `bd` was started through PATH" in completed.stdout
    assert "ready\t" in completed.stdout
