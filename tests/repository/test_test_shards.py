"""Tests for `tools/test_shards.py`, which splits the test files into the
shards the quality gates run as parallel jobs (goodall-4yf7).

The promise that matters is that splitting loses nothing: every test file
pytest would collect runs in exactly one shard, and the workflow runs every
shard. The first tests call the tool the way the workflow does; the last
read the workflow's text (goodall has no YAML package of its own to parse
it with), so a shard added to the tool and forgotten in the
workflow fails here and not silently in CI.

The tool is repository tooling, not part of the `goodall` package, so these
tests call `subprocess` directly instead of going through the package's runner
gateway.
"""

import re
import subprocess
import sys
from pathlib import Path

# This file sits in tests/repository/, so the repository root is three levels up.
REPOSITORY_ROOT = Path(__file__).resolve().parent.parent.parent
SHARD_TOOL = REPOSITORY_ROOT / "tools" / "test_shards.py"
WORKFLOW = REPOSITORY_ROOT / ".github" / "workflows" / "quality-gates.yml"


def run_tool(*arguments: str, folder: Path = REPOSITORY_ROOT) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SHARD_TOOL), *arguments],
        capture_output=True,
        text=True,
        cwd=folder,
        check=False,
    )


def shard_names() -> list[str]:
    result = run_tool("names")
    assert result.returncode == 0, result.stderr
    return result.stdout.split()


def files_in(shard: str) -> list[str]:
    result = run_tool("files", shard)
    assert result.returncode == 0, result.stderr
    return result.stdout.split()


def every_test_file() -> list[str]:
    """What pytest collects from `tests/`, by its default file patterns."""
    found = []
    for path in (REPOSITORY_ROOT / "tests").rglob("*.py"):
        if path.name.startswith("test_") or path.name.endswith("_test.py"):
            found.append(path.relative_to(REPOSITORY_ROOT).as_posix())
    return sorted(found)


def test_every_test_file_runs_in_exactly_one_shard() -> None:
    seen_in: dict[str, list[str]] = {}
    for shard in shard_names():
        for path in files_in(shard):
            seen_in.setdefault(path, []).append(shard)

    assert sorted(seen_in) == every_test_file()
    for path, shards in seen_in.items():
        assert len(shards) == 1, f"{path} runs in {shards}"


def test_a_new_test_file_runs_in_the_rest_shard(tmp_path: Path) -> None:
    (tmp_path / "tests" / "somewhere").mkdir(parents=True)
    (tmp_path / "tests" / "somewhere" / "test_brand_new.py").write_text("")

    result = run_tool("files", "rest", folder=tmp_path)

    assert result.returncode == 0, result.stderr
    assert "tests/somewhere/test_brand_new.py" in result.stdout.split()


def test_a_shard_naming_a_file_that_is_gone_is_refused_with_what_to_do(tmp_path: Path) -> None:
    (tmp_path / "tests").mkdir()

    result = run_tool("files", "factory-send-back", folder=tmp_path)

    assert result.returncode == 1
    assert "tests/repository/test_factory_send_back.py" in result.stderr
    assert "tools/test_shards.py" in result.stderr


def test_an_unknown_shard_is_a_usage_error() -> None:
    result = run_tool("files", "no-such-shard")

    assert result.returncode == 2
    assert "rest" in result.stderr


def gates_job_text() -> str:
    """The `gates` job's lines in the workflow, up to the next job."""
    text = WORKFLOW.read_text()
    start = text.index("\n  gates:\n")
    end = text.index("\n  human-maintained-docs:\n")
    return text[start:end]


def test_the_workflow_runs_every_shard_and_the_other_checks_and_nothing_else() -> None:
    found = re.search(r"^ +shard: \[(.*)\]$", gates_job_text(), re.MULTILINE)

    assert found is not None
    matrix = []
    for name in found.group(1).split(","):
        matrix.append(name.strip())
    assert sorted(matrix) == sorted([*shard_names(), "checks"])


def test_the_gates_job_installs_from_the_lockfile_with_the_scout_extra() -> None:
    assert "run: uv sync --locked --extra scout\n" in gates_job_text()


def test_the_gates_time_out_after_15_minutes_again() -> None:
    assert "\n    timeout-minutes: 15\n" in gates_job_text()
