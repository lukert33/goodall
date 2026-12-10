"""Split the test files into shards, so the quality gates run them as parallel jobs.

Who calls it: `.github/workflows/quality-gates.yml`, once for each shard in
its matrix, as `uv run pytest $(python3 tools/test_shards.py files <shard>)`.
`tests/repository/test_test_shards.py` checks that the matrix and the
shards named here agree, and that every test pytest collects runs in
exactly one shard.

Why it exists (goodall-4yf7): the tests grew to 10 to 14 minutes run one
after another, almost all of it the factory's tests in `tests/repository/`.
A GitHub runner job is cheap to add and pytest-xdist would be a new
dependency, so the tests are split across jobs instead.

Design decisions a reader might otherwise reverse:
- A shard names whole test files, and the shard `rest` is every test file
  no other shard names. A new test file therefore runs in `rest` without
  anyone remembering to place it, and no file can run twice or be skipped.
- A file too slow for one job by itself is split: its test functions are
  dealt in turn, in the order they are written, to the shards listed for it,
  and those shards run them as pytest node ids (`file::test_name`, which
  takes in every parametrized case). The functions are found by reading the
  file with `ast`, not by importing it, so nothing installed is needed. A
  split file may hold only top-level test functions: a test class would
  not be dealt, so one is refused.
- Only slow files are named. The split is by hand, from timings taken on
  2026-12-08, because a table of durations would go stale without anyone
  noticing; when one job grows slow, move a file to another shard here and
  in the workflow's matrix.
- A named file that no longer exists is an error, not a silent skip: a
  renamed slow file would otherwise drop out of its shard and land in
  `rest`, and the split would slowly stop balancing.
- Standard library only, so it runs under the runner's own `python3`
  without depending on what `uv sync` installed.

Exit codes follow goodall's: 0 success, 1 error, 2 usage error.
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path

REST = "rest"

# Each shard's test files, relative to the repository root. Keep the
# workflow's matrix in step with these names.
SHARDS: dict[str, list[str]] = {
    "factory-send-back": [
        "tests/repository/test_factory_send_back.py",
    ],
    "factory-owner-comments": [
        "tests/repository/test_factory_owner_comments.py",
    ],
    "factory-review": [
        "tests/repository/test_factory_review.py",
        "tests/repository/test_factory_triage.py",
        "tests/repository/test_factory_watch.py",
    ],
    "factory-other": [
        "tests/repository/test_factory_events.py",
        "tests/repository/test_seat_command.py",
        "tests/repository/test_factory_waiting.py",
        "tests/repository/test_factory_unmergeable.py",
        "tests/repository/test_factory_stacked.py",
        "tests/repository/test_factory_reported_models.py",
        "tests/repository/test_factory_switch.py",
        "tests/repository/test_factory_router.py",
        "tests/repository/test_factory_calibration.py",
    ],
    # Taken out of `rest` on 2026-12-09, when it had become the slowest job
    # (205 seconds; every other shard took under 115). These two took about
    # 70 and 60 seconds of it.
    "factory-more": [
        "tests/repository/test_factory_live.py",
        "tests/repository/test_factory_activity.py",
        "tests/repository/test_factory_hold.py",
        "tests/repository/test_factory_marking.py",
        "tests/repository/test_factory_models.py",
        "tests/repository/test_seat_session_end_hook.py",
        "tests/repository/test_factory_history.py",
        "tests/repository/test_seat_wake_hook.py",
        "tests/repository/test_factory_worktree_hook.py",
    ],
    "capture-and-export": [
        "tests/capture/test_agent_session_copies.py",
        "tests/capture/test_logs.py",
        "tests/capture/test_delete_work_block.py",
        "tests/capture/test_hook.py",
        "tests/capture/test_activitywatch_copies.py",
        "tests/capture/test_mistake.py",
        "tests/capture/test_work_blocks.py",
        "tests/capture/test_telemetry_receiver_accounting.py",
        "tests/export/test_export_scout.py",
        "tests/analysis/test_analyze.py",
    ],
}

# Files split between shards: each file's test functions are dealt in turn
# to the shards listed. The runner's tests took 254 seconds in one job on
# 2026-12-08, too close to the five minutes a job may take.
SPLIT_FILES: dict[str, list[str]] = {
    "tests/repository/test_factory_runner.py": ["factory-runner-1", "factory-runner-2"],
}

USAGE = (
    "Usage: python3 tools/test_shards.py names\n"
    "       python3 tools/test_shards.py files <shard>\n"
    "`names` lists the shards; `files` lists the test files one shard runs."
)


def every_test_file(root: Path) -> list[str]:
    """Every file under `tests/` that pytest collects by its default patterns."""
    found = []
    for path in (root / "tests").rglob("*.py"):
        if path.name.startswith("test_") or path.name.endswith("_test.py"):
            found.append(path.relative_to(root).as_posix())
    return sorted(found)


def shard_names() -> list[str]:
    names = list(SHARDS)
    for shards in SPLIT_FILES.values():
        for shard in shards:
            if shard not in names:
                names.append(shard)
    names.append(REST)
    return names


class ShardProblem(Exception):
    """A shard cannot say what it runs; the message says what to change."""


def test_functions_in(path: str, root: Path) -> list[str]:
    """The names of a file's top-level test functions, in the order they are written."""
    tree = ast.parse((root / path).read_text(), filename=path)
    names = []
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name.startswith("Test"):
            raise ShardProblem(
                f"{path} is split between shards and holds the test class {node.name}, which would not run. "
                "Make its tests top-level functions, or stop splitting the file in tools/test_shards.py."
            )
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test"):
            names.append(node.name)
    return names


def files_in(shard: str, root: Path) -> list[str]:
    """What the shard runs: whole test files, and node ids of the tests dealt to it from split files."""
    if shard != REST:
        entries = []
        for path in SHARDS.get(shard, []):
            if not (root / path).is_file():
                raise FileNotFoundError(path)
            entries.append(path)
        for path, shards in SPLIT_FILES.items():
            if shard not in shards:
                continue
            if not (root / path).is_file():
                raise FileNotFoundError(path)
            functions = test_functions_in(path, root)
            for position, function in enumerate(functions):
                if shards[position % len(shards)] == shard:
                    entries.append(f"{path}::{function}")
        return entries
    named = set(SPLIT_FILES)
    for paths in SHARDS.values():
        named.update(paths)
    rest = []
    for path in every_test_file(root):
        if path not in named:
            rest.append(path)
    return rest


def main(arguments: list[str]) -> int:
    root = Path.cwd()
    if arguments == ["names"]:
        print("\n".join(shard_names()))
        return 0
    if len(arguments) == 2 and arguments[0] == "files":
        shard = arguments[1]
        if shard not in shard_names():
            print(f"There is no shard named {shard!r}. The shards are: {', '.join(shard_names())}.", file=sys.stderr)
            return 2
        try:
            files = files_in(shard, root)
        except FileNotFoundError as error:
            print(
                f"The shard {shard!r} names {error.args[0]}, which does not exist under {root}.\n"
                "Run this from the repository root. If the file was renamed or removed, "
                "update its shard in tools/test_shards.py.",
                file=sys.stderr,
            )
            return 1
        except ShardProblem as problem:
            print(str(problem), file=sys.stderr)
            return 1
        print("\n".join(files))
        return 0
    print(USAGE, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
