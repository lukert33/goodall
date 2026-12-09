"""Tests that many factory views share one read of Beads through a file (goodall-055d).

The outside-in tests run `factory.py watch` twice against the stand-in `bd` and count the calls it
saw. The unit tests drive `factory_shared_snapshot.take` with a read function of their own, so they
need no `bd`: the file's atomic write, the rule for when it is too old, the lock that lets one reader
at a time read, and a file that is damaged or half written.
"""

from __future__ import annotations

import json
import sys
import threading
import time
from pathlib import Path

import pytest
from factory_workspace import FACTORY_COMMAND, FactoryWorkspace

sys.path.insert(0, str(FACTORY_COMMAND.parent))
import factory_shared_snapshot  # noqa: E402
import factory_snapshot  # noqa: E402


@pytest.fixture
def workspace(tmp_path: Path) -> FactoryWorkspace:
    workspace = FactoryWorkspace(tmp_path)
    workspace.install_tmux()
    workspace.install_gh()
    workspace.make_repository()
    return workspace


def list_calls(workspace: FactoryWorkspace) -> int:
    """How many whole reads of Beads the stand-in saw: each starts with one `bd list`."""
    return len([call for call in workspace.bd_calls() if call and call[0] == "list"])


def watch_once(workspace: FactoryWorkspace) -> str:
    result = workspace.factory("watch", "--redraws", "1")
    assert result.returncode == 0, result.stderr
    return result.stdout


# --- Outside in: two views, one read -----------------------------------------------------------


def test_a_second_watch_uses_the_snapshot_the_first_read(workspace: FactoryWorkspace) -> None:
    workspace.add_issue("goodall-aaa", assignee="capture", labels=["ready-for-agent"])

    first = watch_once(workspace)
    second = watch_once(workspace)

    assert list_calls(workspace) == 1
    assert "1 queued" in first
    assert "1 queued" in second


def test_a_second_watch_reads_again_when_the_snapshot_is_older_than_the_limit(workspace: FactoryWorkspace) -> None:
    watch_once(workspace)
    shared_file = workspace.working_directory / ".git" / "goodall-factory" / factory_shared_snapshot.FILE_NAME
    contents = json.loads(shared_file.read_text())
    contents["read_at"] = time.time() - 3600
    shared_file.write_text(json.dumps(contents))

    watch_once(workspace)

    assert list_calls(workspace) == 2


def test_a_watch_with_a_damaged_snapshot_file_reads_for_itself_and_repairs_it(workspace: FactoryWorkspace) -> None:
    workspace.add_issue("goodall-aaa", assignee="capture", labels=["ready-for-agent"])
    watch_once(workspace)
    shared_file = workspace.working_directory / ".git" / "goodall-factory" / factory_shared_snapshot.FILE_NAME
    shared_file.write_text('{"version": 1, "read_at": ')

    screen = watch_once(workspace)

    assert "1 queued" in screen
    assert list_calls(workspace) == 2
    assert json.loads(shared_file.read_text())["version"] == factory_shared_snapshot.VERSION


# --- The file itself ---------------------------------------------------------------------------


def a_snapshot(issue_id: str = "goodall-aaa") -> factory_snapshot.Snapshot:
    return factory_snapshot.Snapshot(
        issues={issue_id: {"id": issue_id}},
        ready=[{"id": issue_id}],
        seat_comments={"capture": ["a note"]},
        log_entries=[{"kind": "event"}],
    )


class CountingRead:
    """A read function that counts its calls and gives a new snapshot each time."""

    def __init__(self) -> None:
        self.calls = 0

    def __call__(self) -> factory_snapshot.Snapshot:
        self.calls += 1
        return a_snapshot(f"goodall-{self.calls}")


def take(folder: Path, read: CountingRead, signature: object = "same", now: float | None = None) -> object:
    return factory_shared_snapshot.take(
        folder, lambda: signature, read, now=(lambda: now) if now is not None else time.time
    )


def test_a_fresh_file_is_used_and_read_at_comes_from_the_file(tmp_path: Path) -> None:
    read = CountingRead()
    first = factory_shared_snapshot.take(tmp_path, lambda: "same", read, now=lambda: 1000.0)

    second = factory_shared_snapshot.take(tmp_path, lambda: "same", read, now=lambda: 1003.0)

    assert read.calls == 1
    assert second.snapshot == first.snapshot
    assert second.read_at == 1000.0


def test_a_file_older_than_the_limit_is_read_again(tmp_path: Path) -> None:
    read = CountingRead()
    factory_shared_snapshot.take(tmp_path, lambda: "same", read, now=lambda: 1000.0)

    later = factory_shared_snapshot.take(
        tmp_path, lambda: "same", read, now=lambda: 1000.0 + factory_shared_snapshot.SECONDS_A_SNAPSHOT_IS_SHARED + 1
    )

    assert read.calls == 2
    assert later.snapshot.issues == {"goodall-2": {"id": "goodall-2"}}


def test_a_file_written_before_a_change_is_not_used_after_it(tmp_path: Path) -> None:
    read = CountingRead()
    factory_shared_snapshot.take(tmp_path, lambda: "before", read, now=lambda: 1000.0)

    factory_shared_snapshot.take(tmp_path, lambda: "after", read, now=lambda: 1001.0)

    assert read.calls == 2


def test_the_signature_is_compared_the_way_it_reads_back_from_json(tmp_path: Path) -> None:
    read = CountingRead()
    signature = (("a", 1), None, (3, 4))
    factory_shared_snapshot.take(tmp_path, lambda: signature, read, now=lambda: 1000.0)

    factory_shared_snapshot.take(tmp_path, lambda: signature, read, now=lambda: 1001.0)

    assert read.calls == 1


@pytest.mark.parametrize(
    "contents",
    [
        "",
        "not json",
        '{"version": 1, "read_at": 1000.0, "sig',
        "[]",
        '{"version": 99, "read_at": 1000.0, "signature": "same", "snapshot": {}}',
        '{"version": 1, "read_at": "soon", "signature": "same", "snapshot": {}}',
        '{"version": 1, "read_at": 1000.0, "signature": "same", "snapshot": {"issues": []}}',
    ],
)
def test_a_corrupt_or_half_written_file_is_read_around_and_rewritten(tmp_path: Path, contents: str) -> None:
    (tmp_path / factory_shared_snapshot.FILE_NAME).write_text(contents)
    read = CountingRead()

    result = factory_shared_snapshot.take(tmp_path, lambda: "same", read, now=lambda: 1001.0)

    assert read.calls == 1
    assert result.snapshot.issues == {"goodall-1": {"id": "goodall-1"}}
    again = factory_shared_snapshot.take(tmp_path, lambda: "same", read, now=lambda: 1002.0)
    assert read.calls == 1
    assert again.read_at == 1001.0


def test_the_file_is_replaced_whole_and_no_temporary_file_is_left(tmp_path: Path) -> None:
    factory_shared_snapshot.take(tmp_path, lambda: "same", CountingRead(), now=lambda: 1000.0)

    names = sorted(path.name for path in tmp_path.iterdir())

    assert factory_shared_snapshot.FILE_NAME in names
    assert [name for name in names if name.endswith(".tmp")] == []
    json.loads((tmp_path / factory_shared_snapshot.FILE_NAME).read_text())


def test_a_read_that_fails_leaves_the_old_file_alone_and_raises(tmp_path: Path) -> None:
    factory_shared_snapshot.take(tmp_path, lambda: "same", CountingRead(), now=lambda: 1000.0)
    before = (tmp_path / factory_shared_snapshot.FILE_NAME).read_text()

    def failing_read() -> factory_snapshot.Snapshot:
        raise RuntimeError("Beads could not answer.")

    with pytest.raises(RuntimeError):
        factory_shared_snapshot.take(tmp_path, lambda: "changed", failing_read, now=lambda: 1001.0)

    assert (tmp_path / factory_shared_snapshot.FILE_NAME).read_text() == before


def test_a_file_that_cannot_be_written_still_gives_the_snapshot(tmp_path: Path) -> None:
    folder = tmp_path / "not-a-folder"
    folder.write_text("a file where the folder should be")
    read = CountingRead()

    result = factory_shared_snapshot.take(folder, lambda: "same", read, now=lambda: 1000.0)

    assert result.snapshot.issues == {"goodall-1": {"id": "goodall-1"}}


def test_readers_at_the_same_moment_make_one_read_between_them(tmp_path: Path) -> None:
    calls: list[int] = []
    release = threading.Event()

    def slow_read() -> factory_snapshot.Snapshot:
        calls.append(1)
        release.wait(timeout=5)
        return a_snapshot()

    results: list[object] = []

    def reader() -> None:
        results.append(factory_shared_snapshot.take(tmp_path, lambda: "same", slow_read))

    threads = [threading.Thread(target=reader) for _ in range(3)]
    for thread in threads:
        thread.start()
    time.sleep(0.3)
    release.set()
    for thread in threads:
        thread.join(timeout=10)

    assert len(calls) == 1
    assert len(results) == 3
