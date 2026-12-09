"""Outside-in tests for the where_caught analysis layer (docs/analysis/analysis-layers/where_caught.md).

The layer reads where each marked mistake was caught, as the person who
marked it said (ADR 0039), into a table that sits beside the timeline. Each
test marks and changes mistakes with `goodall mistake`, the way a person
does, then runs `goodall analyze where_caught` and reads its database. The
account and everything in it are made up (tests/work_block_account.py).
"""

import hashlib
import io
import json
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import pytest

from goodall.command_line import cli
from goodall.core import exit_codes
from goodall.core.fake_runner import FakeRunner
from goodall.core.terminal import Terminal
from work_block_account import MISTAKE_TEXT, PROJECT_FOLDER, SESSION_ID, Account, make_account, write_work_block

STARTED_AT = datetime(2026, 12, 7, 9, 30, 0, tzinfo=UTC)
LATER_MARKED_AT = datetime(2026, 12, 7, 14, 0, 0, tzinfo=UTC)
NOW = datetime(2026, 12, 8, 12, 0, 0, tzinfo=UTC)
SECOND_MISTAKE_TEXT = "I sent the planting dates to the supplier before checking them."

ORIGIN = {
    "kept_in": "log_directory",
    "path": f"transcripts/{PROJECT_FOLDER}/{SESSION_ID}.jsonl",
    "position": 4,
    "content_block": 0,
    "kind": "tool_call",
}


@dataclass(frozen=True)
class GoodallRun:
    exit_code: int
    standard_output: str
    standard_error: str

    def json_document(self) -> dict[str, object]:
        document: dict[str, object] = json.loads(self.standard_output)
        return document


def run_goodall(arguments: list[str], now: datetime = NOW) -> GoodallRun:
    """Run a goodall command in this process at the moment `now`, with a captured terminal and the fake runner."""
    standard_output = io.StringIO()
    standard_error = io.StringIO()
    terminal = Terminal(standard_output=standard_output, standard_error=standard_error)
    exit_code = cli.main(arguments, terminal=terminal, runner=FakeRunner(), clock=lambda: now)
    return GoodallRun(exit_code, standard_output.getvalue(), standard_error.getvalue())


@pytest.fixture
def account(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Account:
    """A made-up account with one ended work block, in which one mistake was marked."""
    made = make_account(tmp_path, monkeypatch)
    write_work_block(made, STARTED_AT, with_mistake=True)
    return made


def mistake_ids(account: Account) -> list[str]:
    """The ids of the marked mistakes in the record repo, oldest first."""
    ids = []
    for mistake_file in sorted((account.record_repo / "mistakes").glob("*.md")):
        ids.append(mistake_file.stem)
    return ids


def change(mistake_id: str, *arguments: str) -> None:
    """Change a marked mistake with `goodall mistake change`, failing the test if that did not work."""
    run = run_goodall(["mistake", "change", mistake_id, *arguments])
    assert run.exit_code == exit_codes.SUCCESS, run.standard_error


def mark_a_second_mistake() -> None:
    """Mark a mistake after the work block, as a person might at a retrospective."""
    run = run_goodall(["mistake", "mark", SECOND_MISTAKE_TEXT], LATER_MARKED_AT)
    assert run.exit_code == exit_codes.SUCCESS, run.standard_error


def database_file(account: Account) -> Path:
    return account.log_directory / "analyses" / "where_caught" / "where_caught.sqlite3"


def read_rows(account: Account, query: str) -> list[tuple[object, ...]]:
    connection = sqlite3.connect(database_file(account))
    try:
        return list(connection.execute(query))
    finally:
        connection.close()


def fingerprint(folder: Path) -> dict[str, str]:
    """Every file under `folder` but git's own, by its path inside it, with a hash of its bytes."""
    fingerprints = {}
    for path in sorted(folder.rglob("*")):
        if path.is_file() and ".git" not in path.relative_to(folder).parts:
            fingerprints[str(path.relative_to(folder))] = hashlib.sha256(path.read_bytes()).hexdigest()
    return fingerprints


def test_where_caught_records_each_marked_mistake_as_the_person_said_and_its_origin(account: Account) -> None:
    [first_id] = mistake_ids(account)
    change(first_id, "--caught", "at_review", "--made-by", "agent", "--impact", "quick_fix")
    change(first_id, "--origin", json.dumps(ORIGIN))
    mark_a_second_mistake()
    second_id = mistake_ids(account)[1]
    record_repo_before = fingerprint(account.record_repo)

    analyze = run_goodall(["analyze", "where_caught", "--json"])

    assert analyze.exit_code == exit_codes.SUCCESS, analyze.standard_error
    document = analyze.json_document()
    assert document["layer"] == "where_caught"
    assert document["kind"] == "factual"
    assert document["counts"] == {
        "marked_mistakes": 2,
        "caught_at_review": 1,
        "caught_downstream": 0,
        "caught_not_said": 1,
        "traced_mistakes": 1,
        "unreadable_mistake_files": 0,
    }
    mistakes = read_rows(
        account, "SELECT kept_in, path, marked_at, made_by, caught, impact FROM mistakes ORDER BY marked_at"
    )
    assert mistakes == [
        ("record_repo", f"mistakes/{first_id}.md", "2026-12-07T09:42:00.000000Z", "agent", "at_review", "quick_fix"),
        ("record_repo", f"mistakes/{second_id}.md", "2026-12-07T14:00:00.000000Z", "unknown", "unknown", "unknown"),
    ]
    origins = read_rows(
        account,
        "SELECT mistakes.path, mistake_origins.kept_in, mistake_origins.path, position, content_block, kind "
        "FROM mistake_origins JOIN mistakes ON mistakes.id = mistake_origins.mistake_id",
    )
    assert origins == [(f"mistakes/{first_id}.md", *ORIGIN.values())]
    assert fingerprint(account.record_repo) == record_repo_before


def test_where_caught_holds_none_of_the_persons_prose(account: Account) -> None:
    [first_id] = mistake_ids(account)
    change(first_id, "--postmortem-summary", "SYNTHETIC-POSTMORTEM the dates came from an old file.")
    mark_a_second_mistake()

    analyze = run_goodall(["analyze", "where_caught"])

    assert analyze.exit_code == exit_codes.SUCCESS, analyze.standard_error
    database_bytes = database_file(account).read_bytes()
    for prose in [MISTAKE_TEXT, SECOND_MISTAKE_TEXT, "SYNTHETIC-POSTMORTEM"]:
        assert prose.encode() not in database_bytes


def test_where_caught_says_in_its_headline_how_many_were_caught_where(account: Account) -> None:
    [first_id] = mistake_ids(account)
    change(first_id, "--caught", "downstream")
    mark_a_second_mistake()

    analyze = run_goodall(["analyze", "where_caught"])

    assert analyze.exit_code == exit_codes.SUCCESS, analyze.standard_error
    printed = " ".join(analyze.standard_output.split())
    assert "2 marked mistakes: 0 caught at review, 1 caught downstream, and 1 where the person has not said." in printed
    assert "goodall detects no mistakes itself" in printed


def test_where_caught_follows_a_later_change_to_a_mistake_when_built_again(account: Account) -> None:
    [first_id] = mistake_ids(account)
    first = run_goodall(["analyze", "where_caught", "--json"])
    assert first.json_document()["counts"]["caught_not_said"] == 1  # type: ignore[index]

    change(first_id, "--caught", "downstream")
    second = run_goodall(["analyze", "where_caught", "--json"])

    assert second.exit_code == exit_codes.SUCCESS, second.standard_error
    assert second.json_document()["counts"]["caught_downstream"] == 1  # type: ignore[index]
    assert read_rows(account, "SELECT caught FROM mistakes") == [("downstream",)]


def test_an_unreadable_mistake_file_is_counted_and_left_out_without_stopping_the_layer(account: Account) -> None:
    mark_a_second_mistake()
    second_id = mistake_ids(account)[1]
    (account.record_repo / "mistakes" / f"{second_id}.md").write_text("not a mistake any more\n")

    analyze = run_goodall(["analyze", "where_caught", "--json"])

    assert analyze.exit_code == exit_codes.SUCCESS, analyze.standard_error
    counts = analyze.json_document()["counts"]
    assert counts["marked_mistakes"] == 1  # type: ignore[index]
    assert counts["unreadable_mistake_files"] == 1  # type: ignore[index]


def test_where_caught_builds_with_no_mistakes_marked(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    made = make_account(tmp_path, monkeypatch)
    write_work_block(made, STARTED_AT)

    analyze = run_goodall(["analyze", "where_caught"])

    assert analyze.exit_code == exit_codes.SUCCESS, analyze.standard_error
    assert "No mistakes have been marked." in " ".join(analyze.standard_output.split())
    assert read_rows(made, "SELECT count(*) FROM mistakes") == [(0,)]
