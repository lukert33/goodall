"""Split the test files into shards, so the quality gates run them as parallel jobs.

Who calls it: `.github/workflows/quality-gates.yml`, once for each shard in
its matrix, as `uv run pytest $(python3 tools/test_shards.py files <shard>)`.
`tests/repository/test_test_shards.py` checks that the matrix and the
shards named here agree.

Why it exists (goodall-4yf7): the tests grew to 10 to 14 minutes run one
after another, almost all of it the factory's tests in `tests/repository/`.
A GitHub runner job is cheap to add and pytest-xdist would be a new
dependency, so the tests are split across jobs instead.

Design decisions a reader might otherwise reverse:
- A shard names whole test files, and the shard `rest` is every test file
  no other shard names. A new test file therefore runs in `rest` without
  anyone remembering to place it, and no file can run twice or be skipped.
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

import sys
from pathlib import Path

REST = "rest"

# Each shard's test files, relative to the repository root. Keep the
# workflow's matrix in step with these names.
SHARDS: dict[str, list[str]] = {
    "factory-send-back": [
        "tests/repository/test_factory_send_back.py",
    ],
    "factory-runner": [
        "tests/repository/test_factory_runner.py",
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
        "tests/repository/test_factory_reported_models.py",
        "tests/repository/test_factory_switch.py",
        "tests/repository/test_factory_router.py",
        "tests/repository/test_factory_calibration.py",
    ],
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
    return [*SHARDS, REST]


def files_in(shard: str, root: Path) -> list[str]:
    """The test files the shard runs. Raises FileNotFoundError for a named file that is gone."""
    if shard != REST:
        for path in SHARDS[shard]:
            if not (root / path).is_file():
                raise FileNotFoundError(path)
        return SHARDS[shard]
    named = set()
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
        print("\n".join(files))
        return 0
    print(USAGE, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
