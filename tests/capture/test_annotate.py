"""Outside-in tests for `goodall annotate`, driven through `cli.main`.

Each test runs goodall the way a contributor (or an agent working for one)
would: with arguments, sometimes with text piped to standard input, a
captured terminal and the fake runner. It then checks only what that person
could observe: the exit code, what was printed, and the files and commits in
the record repo.

The eval account is built inside tmp_path: a home folder, local settings, a
record repo that is a real git repository with an eval config committed in
it, and a log directory. git runs for real through the fake runner, with the
developer's own git settings out of reach (HOME points at the temporary
home folder, and every `GIT_*` variable is removed).
"""

import io
import json
import os
import subprocess
import time
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from goodall.command_line import cli
from goodall.core import exit_codes
from goodall.core.caller import was_started_by_claude_code
from goodall.core.fake_runner import FakeRunner
from goodall.core.terminal import Terminal

EVAL_CONFIG_TEXT = """\
schema_version = 2
name = "goodall-pilot"
description = "Building a SaaS product to first recurring revenue with AI."
workstreams = ["engineering", "research", "go-to-market"]

[[contributors]]
id = "ada-lovelace"
display_name = "Ada Lovelace"

[[contributors]]
id = "grace-hopper"
display_name = "Grace Hopper"

[[scope]]
repository = "github.com/your-org/goodall-pilot-app"
paths = ["**"]
"""

# The line goodall shows wherever it shows notes (ADR 0029).
CORRECTING_THE_RECORD = "A note is never edited: to correct the record, add a new note with goodall annotate."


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
    """A pretend eval account: its home folder, local settings folder and record repo."""

    home_folder: Path
    config_directory: Path
    record_repo: Path

    def note_files(self) -> list[Path]:
        return sorted((self.record_repo / "notes").glob("*.md"))

    def commit_subjects(self) -> list[str]:
        return git(self.record_repo, "log", "--format=%s").splitlines()

    def add_remote(self) -> Path:
        """Give the record repo a remote set by hand: a bare repository beside the home folder."""
        remote = self.home_folder.parent / "remote.git"
        git(self.home_folder.parent, "clone", "--quiet", "--bare", str(self.record_repo), str(remote))
        git(self.record_repo, "remote", "add", "origin", str(remote))
        git(self.record_repo, "fetch", "--quiet", "origin")
        git(self.record_repo, "branch", "--quiet", "--set-upstream-to=origin/main")
        return remote


@pytest.fixture
def eval_account(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> EvalAccount:
    """An eval account whose local settings, eval config and record repo are all in order."""
    home_folder = tmp_path / "home"
    config_directory = home_folder / "goodall-config"
    record_repo = home_folder / "evals" / "goodall-pilot-records"
    log_directory = tmp_path / "EvalLogs" / "goodall-pilot"
    for folder in [config_directory, record_repo, log_directory]:
        folder.mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home_folder))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home_folder / ".config"))
    monkeypatch.setenv("GOODALL_CONFIG_DIR", str(config_directory))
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
    return EvalAccount(home_folder, config_directory, record_repo)


@dataclass
class GoodallRun:
    """What one run of goodall did, as the person who ran it would see it."""

    exit_code: int
    standard_output: str
    standard_error: str


def run_goodall(arguments: list[str], standard_input: io.StringIO | None = None) -> GoodallRun:
    """Run goodall with a captured terminal and the fake runner.

    `standard_input` is what was piped in; leave it out to run as if
    standard input were a terminal with a person at it.
    """
    if standard_input is None:
        standard_input = KeyboardInput()
    standard_output = io.StringIO()
    standard_error = io.StringIO()
    terminal = Terminal(standard_output=standard_output, standard_error=standard_error, standard_input=standard_input)
    exit_code = cli.main(arguments, terminal=terminal, runner=FakeRunner())
    return GoodallRun(exit_code, standard_output.getvalue(), standard_error.getvalue())


class KeyboardInput(io.StringIO):
    """Standard input that is a terminal: a person at a keyboard, not text piped in.

    Reading it fails the test, because goodall must never sit waiting for
    someone to type.
    """

    def isatty(self) -> bool:
        return True

    def read(self, size: int | None = -1) -> str:
        raise AssertionError("goodall read from the keyboard; it must never wait for typing")


def header_value(record_file: Path, key: str) -> str:
    """The value of `key` in a record file's metadata header, as written."""
    for line in record_file.read_text().splitlines():
        if line.startswith(f"{key} = "):
            return line.removeprefix(f"{key} = ")
    raise AssertionError(f"{key} is not in {record_file}")


def flattened(text: str) -> str:
    """`text` with every run of spaces and line breaks made one space, as a person reads wrapped output."""
    return " ".join(text.split())


# ---------------------------------------------------------------------------
# Writing a note
# ---------------------------------------------------------------------------


def test_annotate_records_the_text_given_as_an_argument_as_a_note_about_now_and_commits_it(
    eval_account: EvalAccount,
) -> None:
    run = run_goodall(["annotate", "The agent proposed Postgres; I agreed, because two workers will write at once."])

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    assert run.standard_error == ""
    [note_file] = eval_account.note_files()
    text = note_file.read_text()
    assert 'record_type = "note"' in text
    assert 'contributor_id = "ada-lovelace"' in text
    assert "work_block" not in text
    # Written as it happens, so it is about the moment it was written.
    assert header_value(note_file, "occurred_at") == header_value(note_file, "written_at")
    assert text.endswith("+++\n\nThe agent proposed Postgres; I agreed, because two workers will write at once.\n")
    assert eval_account.commit_subjects()[0] == f"Add note {note_file.stem}"
    assert git(eval_account.record_repo, "status", "--porcelain") == ""
    assert run.standard_output.startswith("Recorded your note. It is committed in the record repo on this Mac.\n")
    assert str(note_file) in run.standard_output
    assert CORRECTING_THE_RECORD in flattened(run.standard_output)


def test_annotate_reads_several_lines_piped_to_standard_input(eval_account: EvalAccount) -> None:
    piped_text = "# Chose Postgres\n\nThe agent proposed it; I agreed.\nDecided by me.\n"

    run = run_goodall(["annotate"], standard_input=io.StringIO(piped_text))

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    [note_file] = eval_account.note_files()
    assert note_file.read_text().endswith(
        "+++\n\n# Chose Postgres\n\nThe agent proposed it; I agreed.\nDecided by me.\n"
    )


def test_annotate_reads_its_text_from_a_file_written_in_any_editor(eval_account: EvalAccount, tmp_path: Path) -> None:
    draft = tmp_path / "Today's note.txt"
    draft.write_text("Chose Postgres over SQLite.\n\nThe agent wrote the comparison; I decided.\n")

    run = run_goodall(["annotate", "--file", str(draft)])

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    [note_file] = eval_account.note_files()
    assert note_file.read_text().endswith(
        "+++\n\nChose Postgres over SQLite.\n\nThe agent wrote the comparison; I decided.\n"
    )
    # The file is the contributor's own draft; goodall leaves it where it was.
    assert draft.exists()


def test_annotate_with_no_text_at_a_keyboard_fails_at_once_and_shows_how_to_pass_text(
    eval_account: EvalAccount,
) -> None:
    # KeyboardInput fails the test if goodall tries to read from it.
    run = run_goodall(["annotate"])

    assert run.exit_code == exit_codes.USAGE_ERROR
    assert run.standard_output == ""
    assert run.standard_error.startswith("FAIL  No text was given for the note.")
    assert 'goodall annotate "' in run.standard_error
    assert "| goodall annotate" in run.standard_error
    assert eval_account.note_files() == []


@pytest.mark.parametrize(
    ("arguments", "piped_text"),
    [
        (["annotate", "   "], None),
        (["annotate", ""], None),
        (["annotate"], ""),
        (["annotate"], "\n \t\n"),
    ],
)
def test_annotate_refuses_empty_or_blank_text(
    eval_account: EvalAccount, arguments: list[str], piped_text: str | None
) -> None:
    standard_input = None if piped_text is None else io.StringIO(piped_text)

    run = run_goodall(arguments, standard_input=standard_input)

    assert run.exit_code == exit_codes.USAGE_ERROR
    assert run.standard_error.startswith("FAIL  The text for the note is empty.")
    assert eval_account.note_files() == []
    assert eval_account.commit_subjects() == ["Start the record repo"]


def test_annotate_refuses_a_secret_without_repeating_it(eval_account: EvalAccount) -> None:
    private_text = "Line one is fine.\nPasted the key sk-ant-abcdefghijklmnopqrstuvwxyz0123 by mistake."

    run = run_goodall(["annotate"], standard_input=io.StringIO(private_text))

    assert run.exit_code == exit_codes.ERROR
    assert run.standard_error.startswith("FAIL  Goodall did not record the note")
    assert "secret" in run.standard_error
    assert "line 2" in run.standard_error
    assert "abcdefghijklmnop" not in run.standard_error + run.standard_output
    assert eval_account.note_files() == []


def test_annotate_keeps_an_email_address_in_a_notes_prose(eval_account: EvalAccount) -> None:
    # ADR 0031: a note is the person's own prose, and an email address is
    # often the plainest way to say who. The record repo stays on this Mac;
    # the Scout export leaves a note's prose out until redaction exists.
    run = run_goodall(["annotate", "Asked bob.smith@example.org about pricing; he said to wait."])

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    [note_file] = eval_account.note_files()
    assert note_file.read_text().endswith("+++\n\nAsked bob.smith@example.org about pricing; he said to wait.\n")
    assert eval_account.commit_subjects()[0] == f"Add note {note_file.stem}"


def test_annotate_given_both_text_and_a_file_is_a_usage_error(eval_account: EvalAccount, tmp_path: Path) -> None:
    draft = tmp_path / "note.txt"
    draft.write_text("From the file.\n")

    run = run_goodall(["annotate", "--file", str(draft), "From the argument."])

    assert run.exit_code == exit_codes.USAGE_ERROR
    assert run.standard_error.startswith("FAIL  Both text and a file were given for the note.")
    assert eval_account.note_files() == []


def test_annotate_with_a_file_that_is_not_there_names_it(eval_account: EvalAccount, tmp_path: Path) -> None:
    missing_draft = tmp_path / "no-such-note.txt"

    run = run_goodall(["annotate", "--file", str(missing_draft)])

    assert run.exit_code == exit_codes.USAGE_ERROR
    assert flattened(run.standard_error).startswith(f"FAIL Goodall could not read {missing_draft}")
    assert eval_account.note_files() == []


def test_annotate_with_a_file_that_is_not_text_says_so_without_showing_it(
    eval_account: EvalAccount, tmp_path: Path
) -> None:
    picture = tmp_path / "screenshot.png"
    picture.write_bytes(b"\x89PNG\r\n\x1a\n\xff\xfe\x00\x00")

    run = run_goodall(["annotate", "--file", str(picture)])

    assert run.exit_code == exit_codes.USAGE_ERROR
    assert "is not plain text" in flattened(run.standard_error)
    assert eval_account.note_files() == []


def test_annotate_refuses_text_longer_than_the_limit_and_keeps_text_at_the_limit(
    eval_account: EvalAccount, tmp_path: Path
) -> None:
    # About fifteen thousand words: far more than a note, as when a whole
    # transcript is pasted by mistake. Transcripts are kept as raw records.
    longest_allowed = "word " * 20_000
    too_long = longest_allowed + "x"

    refused_run = run_goodall(["annotate"], standard_input=io.StringIO(too_long))
    long_draft = tmp_path / "long.txt"
    long_draft.write_text(too_long)
    refused_file_run = run_goodall(["annotate", "--file", str(long_draft)])
    kept_run = run_goodall(["annotate"], standard_input=io.StringIO(longest_allowed))

    assert refused_run.exit_code == exit_codes.USAGE_ERROR
    assert refused_run.standard_error.startswith("FAIL  The text for the note is longer than 100000 characters.")
    assert refused_file_run.exit_code == exit_codes.USAGE_ERROR
    assert kept_run.exit_code == exit_codes.SUCCESS
    assert len(eval_account.note_files()) == 1


# ---------------------------------------------------------------------------
# --at: a note about an earlier moment
# ---------------------------------------------------------------------------


@pytest.fixture
def new_york_time(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Make this Mac's local time New York's, so a time typed without a zone has a known meaning."""
    monkeypatch.setenv("TZ", "America/New_York")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


@pytest.mark.parametrize(
    ("at", "expected_utc"),
    [
        ("2026-11-16T09:30:00Z", "2026-11-16T09:30:00Z"),
        ("2026-11-16T10:30:00+01:00", "2026-11-16T09:30:00Z"),
        # No zone given: this Mac's local time, here New York, five hours behind UTC in November.
        ("2026-11-16 09:30", "2026-11-16T14:30:00Z"),
        ("2026-11-16T09:30:15", "2026-11-16T14:30:15Z"),
    ],
)
def test_annotate_at_an_earlier_moment_records_that_moment_and_is_named_from_it(
    eval_account: EvalAccount, new_york_time: None, at: str, expected_utc: str
) -> None:
    run = run_goodall(["annotate", "--at", at, "Stopped it."])

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    [note_file] = eval_account.note_files()
    assert header_value(note_file, "occurred_at") == expected_utc
    assert header_value(note_file, "written_at") != expected_utc
    # The file name sorts by the moment the note is about, not when it was written.
    assert note_file.name.startswith(expected_utc.replace("-", "").replace(":", ""))


def test_annotate_at_a_time_of_day_means_the_most_recent_one(eval_account: EvalAccount, new_york_time: None) -> None:
    two_hours_ago = datetime.now().astimezone() - timedelta(hours=2)
    expected_utc = two_hours_ago.replace(second=0, microsecond=0).astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")

    run = run_goodall(["annotate", "--at", two_hours_ago.strftime("%H:%M"), "Stopped it."])

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    [note_file] = eval_account.note_files()
    assert header_value(note_file, "occurred_at") == expected_utc


@pytest.mark.parametrize("at", ["2099-01-01T00:00:00Z", "half past nine", "2026-13-40 09:30", ""])
def test_annotate_at_a_moment_later_than_now_or_unreadable_is_a_usage_error_with_examples(
    eval_account: EvalAccount, at: str
) -> None:
    run = run_goodall(["annotate", "--at", at, "Stopped it."])

    assert run.exit_code == exit_codes.USAGE_ERROR
    assert "--at 14:05" in flattened(run.standard_error)
    assert eval_account.note_files() == []


def test_annotate_at_a_moment_later_than_now_says_why(eval_account: EvalAccount) -> None:
    run = run_goodall(["annotate", "--json", "--at", "2099-01-01T00:00:00Z", "Stopped it."])

    document = json.loads(run.standard_output)
    [failure] = document["failures"]
    assert failure["kind"] == "note_at_in_future"
    assert "later than now" in failure["what_happened"]


@pytest.mark.parametrize(
    "arguments",
    [
        ["annotate"],
        ["annotate", "--at", "soon", "Stopped."],
        ["annotate", "   "],
    ],
)
def test_every_command_offered_to_try_is_safe_to_paste_into_a_shell(
    eval_account: EvalAccount, arguments: list[str]
) -> None:
    run = run_goodall(arguments)

    try_lines = []
    in_try_block = False
    for line in run.standard_error.splitlines():
        if line.startswith("Try   "):
            in_try_block = True
        elif not line.startswith("      "):
            in_try_block = False
        if in_try_block:
            try_lines.append(line)
    assert try_lines != []
    for line in try_lines:
        # < and > are redirections in a shell: a placeholder like <time>
        # pasted as it stands would read or overwrite a file.
        assert "<" not in line and ">" not in line, line
        assert "goodall annotate" in line


# ---------------------------------------------------------------------------
# --json, and what the person sees
# ---------------------------------------------------------------------------


def test_annotate_json_prints_one_document_with_the_id_the_path_the_moment_and_whether_it_was_committed(
    eval_account: EvalAccount,
) -> None:
    run = run_goodall(["annotate", "--json", "--at", "2026-11-16T09:30:00Z", "Chose Postgres."])

    assert run.exit_code == exit_codes.SUCCESS
    assert run.standard_error == ""
    [note_file] = eval_account.note_files()
    # json.loads refuses trailing text, so this also proves nothing else was printed.
    document = json.loads(run.standard_output)
    assert document == {
        "record_type": "note",
        "id": note_file.stem,
        "path": str(note_file),
        "occurred_at": "2026-11-16T09:30:00Z",
        "work_block_id": None,
        "committed": True,
        "failures": [],
    }


def test_annotate_json_reports_a_usage_failure_in_the_same_shape(eval_account: EvalAccount) -> None:
    run = run_goodall(["annotate", "--json"])

    assert run.exit_code == exit_codes.USAGE_ERROR
    assert run.standard_error == ""
    document = json.loads(run.standard_output)
    assert sorted(document) == ["committed", "failures", "id", "occurred_at", "path", "record_type", "work_block_id"]
    assert document["id"] is None
    assert document["path"] is None
    assert document["occurred_at"] is None
    assert document["committed"] is False
    assert [failure["kind"] for failure in document["failures"]] == ["note_text_missing"]


def test_annotate_help_says_a_note_is_never_edited_and_how_to_correct_the_record(
    capsys: pytest.CaptureFixture[str],
) -> None:
    exit_code = cli.main(["annotate", "--help"])

    assert exit_code == exit_codes.SUCCESS
    help_text = flattened(capsys.readouterr().out)
    assert CORRECTING_THE_RECORD in help_text
    assert "--at" in help_text
    assert "--file" in help_text


def test_annotate_in_a_record_repo_with_a_remote_set_by_hand_is_committed_here_and_not_pushed(
    eval_account: EvalAccount,
) -> None:
    remote = eval_account.add_remote()

    run = run_goodall(["annotate", "Chose Postgres."])

    assert run.exit_code == exit_codes.SUCCESS
    assert run.standard_error == ""
    [note_file] = eval_account.note_files()
    assert eval_account.commit_subjects()[0] == f"Add note {note_file.stem}"
    assert git(remote, "log", "--format=%s", "main").splitlines() == ["Start the record repo"]


def test_annotate_that_git_will_not_commit_exits_1_and_says_why(eval_account: EvalAccount) -> None:
    hook = eval_account.record_repo / ".git" / "hooks" / "pre-commit"
    hook.write_text("#!/bin/sh\necho 'commits are frozen today' >&2\nexit 1\n")
    hook.chmod(0o755)

    run = run_goodall(["annotate", "Chose Postgres."])

    assert run.exit_code == exit_codes.ERROR
    assert run.standard_output == ""
    assert run.standard_error.startswith("FAIL  The record was written to")
    assert "commits are frozen today" in run.standard_error


def test_annotate_without_local_settings_exits_1_and_says_to_run_onboard(eval_account: EvalAccount) -> None:
    (eval_account.config_directory / "local-settings.toml").unlink()

    run = run_goodall(["annotate", "Chose Postgres."])

    assert run.exit_code == exit_codes.ERROR
    assert run.standard_error.startswith("FAIL  No local settings were found.")
    assert "goodall onboard" in run.standard_error


def test_annotate_with_the_record_repo_folder_missing_names_the_folder(eval_account: EvalAccount) -> None:
    eval_account.record_repo.rename(eval_account.record_repo.with_name("moved-away"))

    run = run_goodall(["annotate", "Chose Postgres."])

    assert run.exit_code == exit_codes.ERROR
    assert run.standard_error.startswith("FAIL  The record repo folder ~/evals/goodall-pilot-records does not exist.")
    assert "Nothing was recorded." in flattened(run.standard_error)


# ---------------------------------------------------------------------------
# A note is the person's own account: refused when Claude Code started it
# ---------------------------------------------------------------------------


class PipedInputThatMustNotBeRead(io.StringIO):
    """Piped-in text that fails the test if read: a refused command reads nothing."""

    def isatty(self) -> bool:
        return False

    def read(self, size: int | None = -1) -> str:
        raise AssertionError("goodall read standard input before refusing")


def test_inside_claude_code_annotate_refuses_and_records_nothing(
    eval_account: EvalAccount, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CLAUDECODE", "1")
    commits_before = eval_account.commit_subjects()

    run = run_goodall(["annotate", "SECRET-WORDS"])

    assert run.exit_code == exit_codes.ERROR
    assert run.standard_output == ""
    assert "was not recorded" in run.standard_error
    assert "Terminal app" in run.standard_error
    assert "do not try again" in run.standard_error
    assert "SECRET-WORDS" not in run.standard_error
    assert eval_account.note_files() == []
    assert eval_account.commit_subjects() == commits_before
    assert git(eval_account.record_repo, "status", "--porcelain") == ""


def test_inside_claude_code_json_failure_has_a_kind_an_agent_can_stop_on(
    eval_account: EvalAccount, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CLAUDECODE", "1")

    run = run_goodall(["annotate", "SECRET-WORDS", "--json"])

    assert run.exit_code == exit_codes.ERROR
    document = json.loads(run.standard_output)
    [failure] = document["failures"]
    assert failure["kind"] == "must_be_run_by_a_person"
    assert document["committed"] is False
    assert document["id"] is None
    assert "SECRET-WORDS" not in run.standard_output


def test_inside_claude_code_the_refusal_comes_before_reading_text_or_settings(
    eval_account: EvalAccount, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CLAUDECODE", "1")
    (eval_account.config_directory / "local-settings.toml").unlink()

    run = run_goodall(["annotate"], standard_input=PipedInputThatMustNotBeRead())

    assert run.exit_code == exit_codes.ERROR
    assert "was not recorded" in run.standard_error
    assert "local-settings" not in run.standard_error


def test_outside_claude_code_annotate_still_records(eval_account: EvalAccount) -> None:
    assert run_goodall(["annotate", "A note."]).exit_code == exit_codes.SUCCESS


@pytest.mark.parametrize(
    ("value", "expected"),
    [("1", True), ("0", False), ("", False), ("true", False), (None, False)],
)
def test_was_started_by_claude_code_only_for_the_value_claude_code_sets(value: str | None, expected: bool) -> None:
    environment = {}
    if value is not None:
        environment["CLAUDECODE"] = value

    assert was_started_by_claude_code(environment) is expected


# ---------------------------------------------------------------------------
# goodall journal and goodall intervene are gone
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("command", ["journal", "intervene"])
def test_the_commands_notes_replaced_are_gone(eval_account: EvalAccount, command: str) -> None:
    run = run_goodall([command, "A note."])

    assert run.exit_code == exit_codes.USAGE_ERROR
    assert eval_account.note_files() == []
