"""Outside-in tests for `goodall briefing write`, driven through `cli.main`.

An agent briefing is a file goodall writes where the person chooses, quoting
their marked mistakes word for word, for them to give their agents. Giving
it to an agent steers the work that follows, so goodall records each one it
writes, with its exact text, in the record repo (GLOSSARY.md, ADR 0039).
Each test runs goodall as the person would, with the fake runner and real
git, and checks only what they could observe: the exit code, what was
printed, the file written, and the files and commits in the record repo.
"""

import io
import json
import os
import stat
import subprocess
import tomllib
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import pytest

from goodall.capture import record_repo as record_repo_module
from goodall.capture import records
from goodall.command_line import cli
from goodall.core import exit_codes
from goodall.core.fake_runner import FakeRunner
from goodall.core.terminal import Terminal

EVAL_CONFIG_TEXT = """\
schema_version = 2
name = "goodall-pilot"
description = "Building a SaaS product to first recurring revenue with AI."
workstreams = ["engineering", "research"]

[[contributors]]
id = "ada-lovelace"
display_name = "Ada Lovelace"

[[scope]]
repository = "github.com/your-org/goodall-pilot-app"
paths = ["**"]
"""

FIRST_WORK_BLOCK_ID = "20261116T090000Z-ada-lovelace-0a1b2c3d"
SECOND_WORK_BLOCK_ID = "20261117T090000Z-ada-lovelace-1b2c3d4e"

FIRST_WORDS = "The agent pushed straight to main without asking."
SECOND_WORDS = "I let the agent delete the fixtures folder.\nIt held the only copy of the sample data."
POSTMORTEM = "Why did it push? It was told to ship the fix.\nWhy no pull request? That was said in another session."

# A made-up key in the shape of a real one, which goodall must refuse.
FAKE_SECRET = "sk-" + "a" * 32


def git(working_directory: Path, *arguments: str) -> str:
    """Run git for the test's own setup or inspection, and return what it printed."""
    environment = {}
    for name, value in os.environ.items():
        if not name.startswith("GIT_"):
            environment[name] = value
    completed = subprocess.run(
        ["git", *arguments], cwd=working_directory, env=environment, capture_output=True, text=True, check=True
    )
    return completed.stdout


@dataclass
class EvalAccount:
    """A pretend eval account: its home folder, record repo, log directory, and a folder of the person's own."""

    home_folder: Path
    record_repo: Path
    own_folder: Path
    log_directory: Path

    def briefing_records(self) -> list[Path]:
        return sorted((self.record_repo / "agent-briefings").glob("*.md"))

    def commit_subjects(self) -> list[str]:
        return git(self.record_repo, "log", "--format=%s").splitlines()

    def commit_mistake(self, mistake: records.Mistake) -> str:
        """Commit `mistake`'s file in the record repo, as `goodall mistake` would, and return its version."""
        path = self.record_repo / records.relative_path_for(mistake)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(records.render_record(mistake), encoding="utf-8")
        git(self.record_repo, "add", "--", str(path))
        git(self.record_repo, "commit", "--quiet", "-m", f"Save mistake {mistake.id}", "--", str(path))
        return self.version_of(mistake.id)

    def version_of(self, mistake_id: str) -> str:
        """The commit that last saved the mistake `mistake_id`."""
        return git(self.record_repo, "log", "-1", "--format=%H", "--", f"mistakes/{mistake_id}.md").strip()


@pytest.fixture
def eval_account(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> EvalAccount:
    """An eval account whose local settings, eval config and record repo are all in order."""
    home_folder = tmp_path / "home"
    config_directory = home_folder / "goodall-config"
    record_repo = home_folder / "evals" / "goodall-pilot-records"
    log_directory = tmp_path / "EvalLogs" / "goodall-pilot"
    own_folder = home_folder / "Documents"
    for folder in [config_directory, record_repo, log_directory, own_folder]:
        folder.mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home_folder))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home_folder / ".config"))
    monkeypatch.setenv("GOODALL_CONFIG_DIR", str(config_directory))
    monkeypatch.delenv("CLAUDECODE", raising=False)
    for name in list(os.environ):
        if name.startswith("GIT_"):
            monkeypatch.delenv(name)
    (config_directory / "local-settings.toml").write_text(
        "schema_version = 1\n"
        'contributor = "ada-lovelace"\n'
        'main_workstream = "research"\n'
        'record_repo = "~/evals/goodall-pilot-records"\n'
        f'log_directory = "{log_directory}"\n'
        'secrets_manager = "1password"\n'
    )
    git(record_repo, "init", "--quiet", "--initial-branch=main")
    git(record_repo, "config", "user.name", "Ada Lovelace")
    git(record_repo, "config", "user.email", "ada.lovelace@example.org")
    (record_repo / "eval.toml").write_text(EVAL_CONFIG_TEXT)
    git(record_repo, "add", "eval.toml")
    git(record_repo, "commit", "--quiet", "-m", "Start the record repo")
    return EvalAccount(home_folder, record_repo, own_folder, log_directory)


@dataclass
class GoodallRun:
    """What one run of goodall did, as the person who ran it would see it."""

    exit_code: int
    standard_output: str
    standard_error: str


class KeyboardInput(io.StringIO):
    """Standard input that is a terminal, with a person at it: reading it fails the test."""

    def isatty(self) -> bool:
        return True

    def read(self, size: int | None = -1) -> str:
        raise AssertionError("goodall read from the keyboard; it must never wait for typing")


def written_at_clock() -> datetime:
    return datetime(2026, 12, 8, 14, 5, 9, tzinfo=UTC)


def run_goodall(arguments: list[str]) -> GoodallRun:
    """Run goodall with a captured terminal, the fake runner and a fixed clock."""
    standard_output = io.StringIO()
    standard_error = io.StringIO()
    terminal = Terminal(standard_output=standard_output, standard_error=standard_error, standard_input=KeyboardInput())
    exit_code = cli.main(arguments, terminal=terminal, runner=FakeRunner(), clock=written_at_clock)
    return GoodallRun(exit_code, standard_output.getvalue(), standard_error.getvalue())


def flattened(text: str) -> str:
    """`text` with every run of spaces and line breaks made one space, as a person reads wrapped output."""
    return " ".join(text.split())


def a_mistake(
    marked_at: datetime,
    text: str,
    work_block_id: str | None,
    suffix: str,
    impact: str = "unknown",
    postmortem_summary: str | None = None,
) -> records.Mistake:
    mistake = records.build_mistake("ada-lovelace", marked_at, text, work_block_id=work_block_id, suffix=suffix)
    return records.Mistake(
        schema_version=mistake.schema_version,
        id=mistake.id,
        contributor_id=mistake.contributor_id,
        marked_at=mistake.marked_at,
        work_block_id=mistake.work_block_id,
        impact=impact,
        made_by=mistake.made_by,
        caught=mistake.caught,
        mistake_origin=(),
        text=mistake.text,
        postmortem_summary=postmortem_summary,
    )


def two_mistakes(eval_account: EvalAccount) -> tuple[records.Mistake, records.Mistake]:
    """Commit two marked mistakes, one in each work block, the first with an impact and a postmortem summary."""
    first = a_mistake(
        datetime(2026, 11, 16, 11, 42, 5, tzinfo=UTC),
        FIRST_WORDS,
        FIRST_WORK_BLOCK_ID,
        "2d3e4f5a",
        impact="costly_fix",
        postmortem_summary=POSTMORTEM,
    )
    second = a_mistake(datetime(2026, 11, 17, 10, 0, 0, tzinfo=UTC), SECOND_WORDS, SECOND_WORK_BLOCK_ID, "3e4f5a6b")
    eval_account.commit_mistake(first)
    eval_account.commit_mistake(second)
    return first, second


def read_briefing_record(path: Path) -> tuple[dict[str, object], str]:
    """The header of an agent briefing's record, and its body exactly as it follows the blank line."""
    text = path.read_text(encoding="utf-8")
    assert text.startswith("+++\n")
    header_text, separator, body = text[len("+++\n") :].partition("\n+++\n\n")
    assert separator, text
    return tomllib.loads(header_text), body


# ---------------------------------------------------------------------------
# Writing a briefing
# ---------------------------------------------------------------------------


def test_write_quotes_every_marked_mistake_word_for_word_and_records_its_exact_text(
    eval_account: EvalAccount,
) -> None:
    first, second = two_mistakes(eval_account)
    destination = eval_account.own_folder / "briefing.md"

    run = run_goodall(["briefing", "write", "--to", str(destination)])

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    assert run.standard_error == ""
    briefing_text = destination.read_text(encoding="utf-8")
    for words in [FIRST_WORDS, SECOND_WORDS, POSTMORTEM, "Mistake impact: costly fix."]:
        assert words in briefing_text
    assert briefing_text.index(FIRST_WORDS) < briefing_text.index(SECOND_WORDS)

    [record_file] = eval_account.briefing_records()
    header, body = read_briefing_record(record_file)
    assert body == briefing_text
    assert header["schema_version"] == 3
    assert header["record_type"] == "agent_briefing"
    assert header["id"] == record_file.stem
    assert header["contributor_id"] == "ada-lovelace"
    assert header["written_at"] == written_at_clock()
    assert header["written_to"] == str(destination)
    assert header["work_block_ids"] == [FIRST_WORK_BLOCK_ID, SECOND_WORK_BLOCK_ID]
    assert header["quoted_mistake"] == [
        {"mistake_id": first.id, "version": eval_account.version_of(first.id)},
        {"mistake_id": second.id, "version": eval_account.version_of(second.id)},
    ]
    assert record_file.stem in briefing_text
    assert eval_account.commit_subjects()[0] == f"Add agent briefing {record_file.stem}"
    assert git(eval_account.record_repo, "status", "--porcelain") == ""
    assert str(destination) in flattened(run.standard_output)


def test_write_for_chosen_work_blocks_quotes_only_their_mistakes(eval_account: EvalAccount) -> None:
    first, second = two_mistakes(eval_account)
    outside = a_mistake(datetime(2026, 11, 18, 8, 0, 0, tzinfo=UTC), "Marked at a retrospective.", None, "4f5a6b7c")
    eval_account.commit_mistake(outside)
    destination = eval_account.own_folder / "briefing.md"

    run = run_goodall(["briefing", "write", "--to", str(destination), "--work-block", SECOND_WORK_BLOCK_ID])

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    briefing_text = destination.read_text(encoding="utf-8")
    assert SECOND_WORDS in briefing_text
    assert FIRST_WORDS not in briefing_text
    assert "Marked at a retrospective." not in briefing_text
    [record_file] = eval_account.briefing_records()
    header, _ = read_briefing_record(record_file)
    assert header["work_block_ids"] == [SECOND_WORK_BLOCK_ID]
    assert header["quoted_mistake"] == [{"mistake_id": second.id, "version": eval_account.version_of(second.id)}]


def test_write_with_no_work_block_chosen_takes_mistakes_marked_outside_any(eval_account: EvalAccount) -> None:
    outside = a_mistake(datetime(2026, 11, 18, 8, 0, 0, tzinfo=UTC), "Marked at a retrospective.", None, "4f5a6b7c")
    eval_account.commit_mistake(outside)
    destination = eval_account.own_folder / "briefing.md"

    run = run_goodall(["briefing", "write", "--to", str(destination)])

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    assert "Marked at a retrospective." in destination.read_text(encoding="utf-8")
    header, _ = read_briefing_record(eval_account.briefing_records()[0])
    assert header["work_block_ids"] == []


def test_write_quotes_the_last_saved_version_not_an_edit_still_uncommitted(eval_account: EvalAccount) -> None:
    first, _ = two_mistakes(eval_account)
    mistake_file = eval_account.record_repo / "mistakes" / f"{first.id}.md"
    mistake_file.write_text(mistake_file.read_text().replace(FIRST_WORDS, "Words not saved yet."))
    destination = eval_account.own_folder / "briefing.md"

    run = run_goodall(["briefing", "write", "--to", str(destination)])

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    briefing_text = destination.read_text(encoding="utf-8")
    assert FIRST_WORDS in briefing_text
    assert "Words not saved yet." not in briefing_text


def test_a_mistake_changed_afterwards_leaves_the_recorded_briefing_as_it_was(eval_account: EvalAccount) -> None:
    first, _ = two_mistakes(eval_account)
    destination = eval_account.own_folder / "briefing.md"
    assert run_goodall(["briefing", "write", "--to", str(destination)]).exit_code == exit_codes.SUCCESS
    [record_file] = eval_account.briefing_records()
    recorded_before = record_file.read_text()

    changed = run_goodall(["mistake", "change", first.id, "--text", "Different words now."])

    assert changed.exit_code == exit_codes.SUCCESS, changed.standard_error
    assert record_file.read_text() == recorded_before
    assert FIRST_WORDS in record_file.read_text()


def test_write_json_prints_one_document_with_the_briefing_and_its_record(eval_account: EvalAccount) -> None:
    first, second = two_mistakes(eval_account)
    destination = eval_account.own_folder / "briefing.md"

    run = run_goodall(["briefing", "write", "--to", str(destination), "--json"])

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    document = json.loads(run.standard_output)
    [record_file] = eval_account.briefing_records()
    assert document == {
        "ok": True,
        "agent_briefing": {
            "id": record_file.stem,
            "written_at": "2026-12-08T14:05:09Z",
            "written_to": str(destination),
            "record_path": str(record_file),
            "work_block_ids": [FIRST_WORK_BLOCK_ID, SECOND_WORK_BLOCK_ID],
            "quoted_mistakes": [
                {"mistake_id": first.id, "version": eval_account.version_of(first.id)},
                {"mistake_id": second.id, "version": eval_account.version_of(second.id)},
            ],
        },
        "failures": [],
    }


def test_write_takes_a_destination_relative_to_the_folder_it_was_run_in(
    eval_account: EvalAccount, monkeypatch: pytest.MonkeyPatch
) -> None:
    two_mistakes(eval_account)
    monkeypatch.chdir(eval_account.own_folder)

    run = run_goodall(["briefing", "write", "--to", "briefing.md"])

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    destination = eval_account.own_folder / "briefing.md"
    assert destination.exists()
    header, _ = read_briefing_record(eval_account.briefing_records()[0])
    assert Path(str(header["written_to"])).resolve() == destination.resolve()
    assert Path(str(header["written_to"])).is_absolute()


# ---------------------------------------------------------------------------
# Refusals: nothing written, nothing recorded
# ---------------------------------------------------------------------------


def assert_nothing_written_or_recorded(eval_account: EvalAccount, commits_before: int) -> None:
    assert eval_account.briefing_records() == []
    assert len(eval_account.commit_subjects()) == commits_before
    assert git(eval_account.record_repo, "status", "--porcelain") == ""
    leftovers = []
    for path in eval_account.own_folder.iterdir():
        if path.name != "briefing.md":
            leftovers.append(path.name)
    assert leftovers == []


def test_with_no_marked_mistakes_nothing_is_written_and_it_says_how_to_mark_one(eval_account: EvalAccount) -> None:
    destination = eval_account.own_folder / "briefing.md"

    run = run_goodall(["briefing", "write", "--to", str(destination)])

    assert run.exit_code == exit_codes.ERROR
    assert not destination.exists()
    assert_nothing_written_or_recorded(eval_account, 1)
    assert "goodall mistake mark" in run.standard_error


def test_a_chosen_work_block_with_no_marked_mistakes_is_refused_by_name(eval_account: EvalAccount) -> None:
    two_mistakes(eval_account)
    empty_work_block_id = "20261119T090000Z-ada-lovelace-5a6b7c8d"
    destination = eval_account.own_folder / "briefing.md"

    run = run_goodall(
        [
            "briefing",
            "write",
            "--to",
            str(destination),
            "--work-block",
            FIRST_WORK_BLOCK_ID,
            "--work-block",
            empty_work_block_id,
        ]
    )

    assert run.exit_code == exit_codes.ERROR
    assert not destination.exists()
    assert_nothing_written_or_recorded(eval_account, 3)
    assert empty_work_block_id in flattened(run.standard_error)
    assert "goodall mistake list" in run.standard_error


def test_a_work_block_that_is_not_a_record_id_is_a_usage_error(eval_account: EvalAccount) -> None:
    two_mistakes(eval_account)
    destination = eval_account.own_folder / "briefing.md"

    run = run_goodall(["briefing", "write", "--to", str(destination), "--work-block", "../../etc"])

    assert run.exit_code == exit_codes.USAGE_ERROR
    assert not destination.exists()
    assert_nothing_written_or_recorded(eval_account, 3)


def test_an_existing_destination_is_refused_without_replace_and_left_as_it_was(eval_account: EvalAccount) -> None:
    two_mistakes(eval_account)
    destination = eval_account.own_folder / "briefing.md"
    destination.write_text("The person's own notes.\n")

    run = run_goodall(["briefing", "write", "--to", str(destination)])

    assert run.exit_code == exit_codes.ERROR
    assert destination.read_text() == "The person's own notes.\n"
    assert_nothing_written_or_recorded(eval_account, 3)
    assert "--replace" in run.standard_error


def test_replace_writes_over_an_existing_destination_and_records_it(eval_account: EvalAccount) -> None:
    two_mistakes(eval_account)
    destination = eval_account.own_folder / "briefing.md"
    destination.write_text("An older briefing.\n")

    run = run_goodall(["briefing", "write", "--to", str(destination), "--replace"])

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    assert FIRST_WORDS in destination.read_text()
    [record_file] = eval_account.briefing_records()
    assert read_briefing_record(record_file)[1] == destination.read_text()
    assert sorted(path.name for path in eval_account.own_folder.iterdir()) == ["briefing.md"]


def test_a_destination_that_is_a_folder_is_refused_even_with_replace(eval_account: EvalAccount) -> None:
    two_mistakes(eval_account)
    destination = eval_account.own_folder / "briefing.md"
    destination.mkdir()

    run = run_goodall(["briefing", "write", "--to", str(destination), "--replace"])

    assert run.exit_code == exit_codes.ERROR
    assert destination.is_dir()
    assert list(destination.iterdir()) == []
    assert eval_account.briefing_records() == []


@pytest.mark.parametrize("inside", ["briefing.md", "mistakes/briefing.md", ".git/briefing.md"])
def test_a_destination_inside_the_record_repo_is_refused(eval_account: EvalAccount, inside: str) -> None:
    two_mistakes(eval_account)
    destination = eval_account.record_repo / inside

    run = run_goodall(["briefing", "write", "--to", str(destination)])

    assert run.exit_code == exit_codes.USAGE_ERROR
    assert not destination.exists()
    assert eval_account.briefing_records() == []
    assert len(eval_account.commit_subjects()) == 3
    assert "record repo" in flattened(run.standard_error)


def test_a_destination_reached_through_a_link_into_the_record_repo_is_refused(eval_account: EvalAccount) -> None:
    two_mistakes(eval_account)
    link = eval_account.own_folder / "records-link"
    link.symlink_to(eval_account.record_repo)

    run = run_goodall(["briefing", "write", "--to", str(link / "briefing.md")])

    assert run.exit_code == exit_codes.USAGE_ERROR
    assert not (eval_account.record_repo / "briefing.md").exists()
    assert eval_account.briefing_records() == []


def test_a_destination_whose_folder_is_missing_is_refused_with_how_to_make_it(eval_account: EvalAccount) -> None:
    two_mistakes(eval_account)
    destination = eval_account.own_folder / "not-yet" / "briefing.md"

    run = run_goodall(["briefing", "write", "--to", str(destination)])

    assert run.exit_code == exit_codes.ERROR
    assert not destination.parent.exists()
    assert eval_account.briefing_records() == []
    assert "mkdir" in run.standard_error


def test_a_secret_in_a_saved_mistake_stops_the_briefing_and_is_never_repeated(eval_account: EvalAccount) -> None:
    two_mistakes(eval_account)
    # Committed with git by hand: goodall's own commands would have refused it.
    leaked = a_mistake(
        datetime(2026, 11, 18, 8, 0, 0, tzinfo=UTC), "Words.", FIRST_WORK_BLOCK_ID, "4f5a6b7c", impact="quick_fix"
    )
    leaked_path = eval_account.record_repo / records.relative_path_for(leaked)
    leaked_path.write_text(records.render_record(leaked).replace("Words.", f"The key was {FAKE_SECRET}."))
    git(eval_account.record_repo, "add", "--", str(leaked_path))
    git(eval_account.record_repo, "commit", "--quiet", "-m", "Edit by hand", "--", str(leaked_path))
    destination = eval_account.own_folder / "briefing.md"

    run = run_goodall(["briefing", "write", "--to", str(destination)])

    assert run.exit_code == exit_codes.ERROR
    assert not destination.exists()
    assert_nothing_written_or_recorded(eval_account, 4)
    assert FAKE_SECRET not in run.standard_error + run.standard_output
    assert leaked.id in flattened(run.standard_error)


def test_a_saved_mistake_that_cannot_be_read_stops_the_briefing(eval_account: EvalAccount) -> None:
    first, _ = two_mistakes(eval_account)
    mistake_file = eval_account.record_repo / "mistakes" / f"{first.id}.md"
    mistake_file.write_text("not a mistake any more\n")
    git(eval_account.record_repo, "commit", "--quiet", "-am", "Break it by hand")
    destination = eval_account.own_folder / "briefing.md"

    run = run_goodall(["briefing", "write", "--to", str(destination)])

    assert run.exit_code == exit_codes.ERROR
    assert not destination.exists()
    assert eval_account.briefing_records() == []
    assert f"goodall mistake versions {first.id}" in run.standard_error


@pytest.mark.parametrize("replace", [False, True])
def test_a_destination_folder_goodall_may_not_write_in_leaves_nothing_recorded(
    eval_account: EvalAccount, replace: bool
) -> None:
    two_mistakes(eval_account)
    locked_folder = eval_account.own_folder / "locked"
    locked_folder.mkdir()
    locked_folder.chmod(0o500)
    destination = locked_folder / "briefing.md"
    arguments = ["briefing", "write", "--to", str(destination), "--json"]
    if replace:
        arguments.append("--replace")

    try:
        run = run_goodall(arguments)
    finally:
        locked_folder.chmod(0o700)

    assert run.exit_code == exit_codes.ERROR
    assert list(locked_folder.iterdir()) == []
    assert eval_account.briefing_records() == []
    assert len(eval_account.commit_subjects()) == 3
    document = json.loads(run.standard_output)
    assert [failure["kind"] for failure in document["failures"]] == ["agent_briefing_not_written"]


def refuse_every_commit(eval_account: EvalAccount) -> None:
    hook = eval_account.record_repo / ".git" / "hooks" / "pre-commit"
    hook.write_text("#!/bin/sh\necho 'commits are frozen today' >&2\nexit 1\n")
    hook.chmod(0o755)


def test_when_git_will_not_commit_the_record_no_briefing_file_is_left(eval_account: EvalAccount) -> None:
    two_mistakes(eval_account)
    refuse_every_commit(eval_account)
    destination = eval_account.own_folder / "briefing.md"

    run = run_goodall(["briefing", "write", "--to", str(destination)])

    assert run.exit_code == exit_codes.ERROR
    assert not destination.exists()
    assert_nothing_written_or_recorded(eval_account, 3)
    assert "commits are frozen today" in run.standard_error
    assert "run the same command again" in flattened(run.standard_error)


def test_when_git_will_not_commit_a_replacing_briefing_the_old_file_is_put_back(eval_account: EvalAccount) -> None:
    two_mistakes(eval_account)
    refuse_every_commit(eval_account)
    destination = eval_account.own_folder / "briefing.md"
    destination.write_text("An older briefing.\n")

    run = run_goodall(["briefing", "write", "--to", str(destination), "--replace", "--json"])

    assert run.exit_code == exit_codes.ERROR
    assert destination.read_text() == "An older briefing.\n"
    assert_nothing_written_or_recorded(eval_account, 3)
    document = json.loads(run.standard_output)
    assert document["ok"] is False
    assert document["agent_briefing"] is None
    assert [failure["kind"] for failure in document["failures"]] == ["agent_briefing_not_recorded"]


def test_when_the_record_cannot_be_written_no_briefing_file_is_left_and_git_is_not_blamed(
    eval_account: EvalAccount,
) -> None:
    two_mistakes(eval_account)
    # A plain file where the folder of briefing records belongs: the record
    # cannot be written, and git never runs.
    blocking_file = eval_account.record_repo / "agent-briefings"
    blocking_file.write_text("Not a folder.\n")
    git(eval_account.record_repo, "add", "agent-briefings")
    git(eval_account.record_repo, "commit", "--quiet", "-m", "Block the folder")
    destination = eval_account.own_folder / "briefing.md"

    run = run_goodall(["briefing", "write", "--to", str(destination), "--json"])

    assert run.exit_code == exit_codes.ERROR
    assert not destination.exists()
    assert list(eval_account.own_folder.iterdir()) == []
    assert blocking_file.read_text() == "Not a folder.\n"
    assert git(eval_account.record_repo, "status", "--porcelain") == ""
    document = json.loads(run.standard_output)
    kinds = [failure["kind"] for failure in document["failures"]]
    assert kinds == ["record_already_exists"]
    assert "Git did not commit" not in run.standard_output


def test_control_c_before_the_record_is_committed_leaves_no_briefing_file(
    eval_account: EvalAccount, monkeypatch: pytest.MonkeyPatch
) -> None:
    two_mistakes(eval_account)
    real_run_git = record_repo_module.run_git

    def interrupted_at_commit(runner: object, record_repo: Path, arguments: list[str], **options: object) -> object:
        if arguments[0] == "commit":
            raise KeyboardInterrupt
        return real_run_git(runner, record_repo, arguments, **options)  # type: ignore[arg-type]

    monkeypatch.setattr(record_repo_module, "run_git", interrupted_at_commit)
    destination = eval_account.own_folder / "briefing.md"

    with pytest.raises(KeyboardInterrupt):
        run_goodall(["briefing", "write", "--to", str(destination)])

    assert not destination.exists()
    assert_nothing_written_or_recorded(eval_account, 3)


def test_control_c_before_a_replacing_briefing_is_recorded_puts_the_old_file_back(
    eval_account: EvalAccount, monkeypatch: pytest.MonkeyPatch
) -> None:
    two_mistakes(eval_account)
    real_run_git = record_repo_module.run_git

    def interrupted_at_commit(runner: object, record_repo: Path, arguments: list[str], **options: object) -> object:
        if arguments[0] == "commit":
            raise KeyboardInterrupt
        return real_run_git(runner, record_repo, arguments, **options)  # type: ignore[arg-type]

    monkeypatch.setattr(record_repo_module, "run_git", interrupted_at_commit)
    destination = eval_account.own_folder / "briefing.md"
    destination.write_text("An older briefing.\n")

    with pytest.raises(KeyboardInterrupt):
        run_goodall(["briefing", "write", "--to", str(destination), "--replace"])

    assert destination.read_text() == "An older briefing.\n"
    assert_nothing_written_or_recorded(eval_account, 3)


def test_replace_keeps_the_permissions_of_the_file_it_writes_over(eval_account: EvalAccount) -> None:
    two_mistakes(eval_account)
    destination = eval_account.own_folder / "briefing.md"
    destination.write_text("An older briefing.\n")
    destination.chmod(0o600)

    run = run_goodall(["briefing", "write", "--to", str(destination), "--replace"])

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    assert FIRST_WORDS in destination.read_text()
    assert stat.S_IMODE(destination.stat().st_mode) == 0o600


def test_a_destination_inside_the_record_repo_spelled_in_other_letter_case_is_refused(
    eval_account: EvalAccount,
) -> None:
    two_mistakes(eval_account)
    other_case = eval_account.record_repo.parent / eval_account.record_repo.name.upper()
    if not other_case.exists():
        pytest.skip("this volume tells letter case apart, so the other spelling is another folder")
    destination = other_case / "briefing.md"

    run = run_goodall(["briefing", "write", "--to", str(destination), "--json"])

    assert run.exit_code == exit_codes.USAGE_ERROR
    assert not (eval_account.record_repo / "briefing.md").exists()
    assert eval_account.briefing_records() == []
    document = json.loads(run.standard_output)
    assert [failure["kind"] for failure in document["failures"]] == ["agent_briefing_destination_in_record_repo"]


@pytest.mark.parametrize("inside", ["briefing.md", "claude-code/briefing.md"])
def test_a_destination_inside_the_log_directory_is_refused(eval_account: EvalAccount, inside: str) -> None:
    two_mistakes(eval_account)
    (eval_account.log_directory / "claude-code").mkdir()
    destination = eval_account.log_directory / inside

    run = run_goodall(["briefing", "write", "--to", str(destination), "--json"])

    assert run.exit_code == exit_codes.USAGE_ERROR
    assert not destination.exists()
    assert eval_account.briefing_records() == []
    document = json.loads(run.standard_output)
    [failure] = document["failures"]
    assert failure["kind"] == "agent_briefing_destination_in_log_directory"
    assert "log directory" in failure["what_happened"]
    assert "outside" in failure["what_to_do_next"]


def commit_by_hand(eval_account: EvalAccount, mistake: records.Mistake, text: str) -> None:
    """Commit `text` as `mistake`'s file with git by hand, as goodall's own commands never would."""
    path = eval_account.record_repo / records.relative_path_for(mistake)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    git(eval_account.record_repo, "add", "--", str(path))
    git(eval_account.record_repo, "commit", "--quiet", "-m", "Edit by hand", "--", str(path))


def test_an_unreadable_mistake_in_another_work_block_does_not_stop_a_briefing_for_this_one(
    eval_account: EvalAccount,
) -> None:
    first, second = two_mistakes(eval_account)
    # The header still names its work block; an unknown key makes it unreadable.
    broken_text = records.render_record(first).replace("+++\n", "+++\nnot_a_field = 1\n", 1)
    commit_by_hand(eval_account, first, broken_text)
    destination = eval_account.own_folder / "briefing.md"

    run = run_goodall(["briefing", "write", "--to", str(destination), "--work-block", SECOND_WORK_BLOCK_ID])

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    assert SECOND_WORDS in destination.read_text()
    header, _ = read_briefing_record(eval_account.briefing_records()[0])
    assert header["quoted_mistake"] == [{"mistake_id": second.id, "version": eval_account.version_of(second.id)}]


def test_an_unreadable_mistake_in_the_chosen_work_block_stops_the_briefing(eval_account: EvalAccount) -> None:
    first, _ = two_mistakes(eval_account)
    broken_text = records.render_record(first).replace("+++\n", "+++\nnot_a_field = 1\n", 1)
    commit_by_hand(eval_account, first, broken_text)
    destination = eval_account.own_folder / "briefing.md"

    run = run_goodall(["briefing", "write", "--to", str(destination), "--work-block", FIRST_WORK_BLOCK_ID])

    assert run.exit_code == exit_codes.ERROR
    assert not destination.exists()
    assert f"goodall mistake versions {first.id}" in run.standard_error


def test_a_mistake_whose_work_block_cannot_be_read_stops_a_briefing_for_any_work_block(
    eval_account: EvalAccount,
) -> None:
    first, _ = two_mistakes(eval_account)
    commit_by_hand(eval_account, first, "not a mistake any more\n")
    destination = eval_account.own_folder / "briefing.md"

    run = run_goodall(["briefing", "write", "--to", str(destination), "--work-block", SECOND_WORK_BLOCK_ID])

    assert run.exit_code == exit_codes.ERROR
    assert not destination.exists()
    assert eval_account.briefing_records() == []
    assert f"goodall mistake versions {first.id}" in run.standard_error


def test_inside_claude_code_writing_a_briefing_is_refused_before_anything_is_read(
    eval_account: EvalAccount, monkeypatch: pytest.MonkeyPatch
) -> None:
    two_mistakes(eval_account)
    monkeypatch.setenv("CLAUDECODE", "1")
    destination = eval_account.own_folder / "briefing.md"

    run = run_goodall(["briefing", "write", "--to", str(destination), "--json"])

    assert run.exit_code == exit_codes.ERROR
    assert not destination.exists()
    assert_nothing_written_or_recorded(eval_account, 3)
    document = json.loads(run.standard_output)
    assert document == {"ok": False, "agent_briefing": None, "failures": document["failures"]}
    assert [failure["kind"] for failure in document["failures"]] == ["must_be_run_by_a_person"]
    assert FIRST_WORDS not in run.standard_output


def test_write_without_a_destination_is_a_usage_error(eval_account: EvalAccount) -> None:
    run = run_goodall(["briefing", "write"])

    assert run.exit_code == exit_codes.USAGE_ERROR
    assert eval_account.briefing_records() == []


def test_briefing_on_its_own_lists_its_commands(capsys: pytest.CaptureFixture[str]) -> None:
    exit_code = cli.main(["briefing"])

    assert exit_code == exit_codes.USAGE_ERROR
    assert "write" in capsys.readouterr().err
