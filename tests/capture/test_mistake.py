"""Outside-in tests for `goodall mistake`, driven through `cli.main`.

A marked mistake is one file in the record repo that the person may change,
every save a commit, the first version always kept (ADR 0039). Each test
runs goodall as the person would, with the fake runner and real git, and
checks only what they could observe: the exit code, what was printed, and
the files and commits in the record repo.
"""

import fcntl
import io
import json
import os
import subprocess
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from goodall.capture import record_repo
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

FIRST_WORDS = "The agent pushed straight to main without asking."

# An event address as `goodall timeline --json` gives one (ADR 0026).
ORIGIN = {
    "kept_in": "log_directory",
    "path": "transcripts/-Users-ada-app/0f6c1d2e-3a4b-4c5d-8e9f-a0b1c2d3e4f5.jsonl",
    "position": 41,
    "content_block": 1,
    "kind": "tool_call",
}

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
    """A pretend eval account: its home folder, settings folder, record repo and log directory."""

    home_folder: Path
    config_directory: Path
    record_repo: Path
    log_directory: Path

    def mistake_files(self) -> list[Path]:
        return sorted((self.record_repo / "mistakes").glob("*.md"))

    def commit_subjects(self) -> list[str]:
        return git(self.record_repo, "log", "--format=%s").splitlines()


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
    return EvalAccount(home_folder, config_directory, record_repo, log_directory)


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


def run_goodall(arguments: list[str], standard_input: io.StringIO | None = None) -> GoodallRun:
    """Run goodall with a captured terminal and the fake runner."""
    if standard_input is None:
        standard_input = KeyboardInput()
    standard_output = io.StringIO()
    standard_error = io.StringIO()
    terminal = Terminal(standard_output=standard_output, standard_error=standard_error, standard_input=standard_input)
    exit_code = cli.main(arguments, terminal=terminal, runner=FakeRunner())
    return GoodallRun(exit_code, standard_output.getvalue(), standard_error.getvalue())


def mark(eval_account: EvalAccount, text: str = FIRST_WORDS) -> Path:
    """Mark a mistake and return its file, failing the test if that did not work."""
    run = run_goodall(["mistake", "mark", text])
    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    [mistake_file] = eval_account.mistake_files()
    return mistake_file


def flattened(text: str) -> str:
    """`text` with every run of spaces and line breaks made one space, as a person reads wrapped output."""
    return " ".join(text.split())


# ---------------------------------------------------------------------------
# Marking a mistake
# ---------------------------------------------------------------------------


def test_mark_records_the_prose_with_every_judgment_unknown_and_commits_it(eval_account: EvalAccount) -> None:
    run = run_goodall(["mistake", "mark", FIRST_WORDS])

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    assert run.standard_error == ""
    [mistake_file] = eval_account.mistake_files()
    text = mistake_file.read_text()
    assert 'record_type = "mistake"' in text
    assert 'contributor_id = "ada-lovelace"' in text
    assert "marked_at = " in text
    assert 'impact = "unknown"' in text
    assert 'made_by = "unknown"' in text
    assert 'caught = "unknown"' in text
    assert "mistake_origin" not in text
    assert "work_block_id" not in text
    assert text.endswith(f"+++\n\n{FIRST_WORDS}\n")
    assert eval_account.commit_subjects()[0] == f"Mark mistake {mistake_file.stem}"
    assert git(eval_account.record_repo, "status", "--porcelain") == ""
    assert run.standard_output.startswith("Marked the mistake. It is committed in the record repo on this Mac.\n")
    assert mistake_file.stem in run.standard_output


def test_mark_takes_text_piped_in(eval_account: EvalAccount) -> None:
    run = run_goodall(["mistake", "mark"], standard_input=io.StringIO("First line.\nSecond line.\n"))

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    [mistake_file] = eval_account.mistake_files()
    assert mistake_file.read_text().endswith("+++\n\nFirst line.\nSecond line.\n")


def test_mark_with_no_text_at_a_keyboard_is_a_usage_error_that_shows_how_to_give_it(
    eval_account: EvalAccount,
) -> None:
    run = run_goodall(["mistake", "mark"])

    assert run.exit_code == exit_codes.USAGE_ERROR
    assert eval_account.mistake_files() == []
    assert "goodall mistake mark" in run.standard_error


def test_mark_during_a_work_block_names_it(eval_account: EvalAccount) -> None:
    now = datetime.now(UTC).replace(microsecond=0)
    work_block_id = "20261116T093000Z-ada-lovelace-7f3a9c2e"
    work_block = {
        "schema_version": 2,
        "record_type": "work_block",
        "id": work_block_id,
        "contributor_id": "ada-lovelace",
        "workstream": "research",
        "started_at": (now - timedelta(minutes=30)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "ended_at": (now + timedelta(minutes=30)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "end_state": "clean",
        "machine": {
            "hostname": "ada-mac",
            "macos_version": "26.1",
            "goodall_version": "0.1.0",
            "claude_code_version": None,
        },
        "claude_session_ids": [],
    }
    (eval_account.record_repo / "work-blocks").mkdir()
    (eval_account.record_repo / "work-blocks" / f"{work_block_id}.json").write_text(json.dumps(work_block))

    mistake_file = mark(eval_account)

    assert f'work_block_id = "{work_block_id}"' in mistake_file.read_text()


def test_mark_refuses_a_secret_in_the_prose_and_records_nothing(eval_account: EvalAccount) -> None:
    run = run_goodall(["mistake", "mark", f"The agent printed {FAKE_SECRET} into the log."])

    assert run.exit_code == exit_codes.ERROR
    assert eval_account.mistake_files() == []
    assert FAKE_SECRET not in run.standard_error
    assert "secret" in run.standard_error


def test_mark_refuses_prose_holding_the_postmortem_heading(eval_account: EvalAccount) -> None:
    run = run_goodall(["mistake", "mark", "Wrong.\n\n## Postmortem summary\n\nWhy."])

    assert run.exit_code == exit_codes.ERROR
    assert eval_account.mistake_files() == []
    assert "## Postmortem summary" in flattened(run.standard_error)


# ---------------------------------------------------------------------------
# Changing a mistake, each change a commit and the first version kept
# ---------------------------------------------------------------------------


def test_change_sets_each_judgment_in_a_commit_of_its_own_and_keeps_the_first_version(
    eval_account: EvalAccount,
) -> None:
    mistake_file = mark(eval_account)
    mistake_id = mistake_file.stem
    first_text = mistake_file.read_text()

    impact_run = run_goodall(["mistake", "change", mistake_id, "--impact", "costly_fix"])
    who_run = run_goodall(["mistake", "change", mistake_id, "--made-by", "hybrid", "--caught", "downstream"])

    assert impact_run.exit_code == exit_codes.SUCCESS, impact_run.standard_error
    assert who_run.exit_code == exit_codes.SUCCESS, who_run.standard_error
    text = mistake_file.read_text()
    assert 'impact = "costly_fix"' in text
    assert 'made_by = "hybrid"' in text
    assert 'caught = "downstream"' in text
    assert text.endswith(f"+++\n\n{FIRST_WORDS}\n")
    assert eval_account.commit_subjects()[:3] == [
        f"Change mistake {mistake_id}",
        f"Change mistake {mistake_id}",
        f"Mark mistake {mistake_id}",
    ]
    first_commit = git(eval_account.record_repo, "log", "--format=%H", "--reverse", "--", f"mistakes/{mistake_id}.md")
    first_commit = first_commit.splitlines()[0]
    assert git(eval_account.record_repo, "show", f"{first_commit}:mistakes/{mistake_id}.md") == first_text


def test_change_rewrites_the_prose_and_adds_a_postmortem_summary_below_its_heading(
    eval_account: EvalAccount,
) -> None:
    mistake_file = mark(eval_account)

    run = run_goodall(
        [
            "mistake",
            "change",
            mistake_file.stem,
            "--text",
            "The agent pushed to main; I had told it to open a pull request.",
            "--postmortem-summary",
            "Why? The instruction was in an earlier session.\nWhy? Nothing carried it over.",
        ]
    )

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    assert mistake_file.read_text().endswith(
        "+++\n\nThe agent pushed to main; I had told it to open a pull request.\n\n## Postmortem summary\n\n"
        "Why? The instruction was in an earlier session.\nWhy? Nothing carried it over.\n"
    )
    shown = run_goodall(["mistake", "show", mistake_file.stem, "--json"])
    document = json.loads(shown.standard_output)
    assert document["mistake"]["text"] == "The agent pushed to main; I had told it to open a pull request."
    assert document["mistake"]["postmortem_summary"] == (
        "Why? The instruction was in an earlier session.\nWhy? Nothing carried it over."
    )


def test_change_traces_a_mistake_to_event_addresses_and_untraced_removes_them(eval_account: EvalAccount) -> None:
    mistake_file = mark(eval_account)
    second_origin = {"kept_in": "log_directory", "path": "activitywatch/aw-watcher-window.json"}

    traced = run_goodall(
        ["mistake", "change", mistake_file.stem, "--origin", json.dumps(ORIGIN), "--origin", json.dumps(second_origin)]
    )

    assert traced.exit_code == exit_codes.SUCCESS, traced.standard_error
    assert "[[mistake_origin]]" in mistake_file.read_text()
    document = json.loads(run_goodall(["mistake", "show", mistake_file.stem, "--json"]).standard_output)
    assert document["mistake"]["mistake_origin"] == [
        ORIGIN,
        {
            "kept_in": "log_directory",
            "path": "activitywatch/aw-watcher-window.json",
            "position": None,
            "content_block": None,
            "kind": None,
        },
    ]

    untraced = run_goodall(["mistake", "change", mistake_file.stem, "--untraced"])

    assert untraced.exit_code == exit_codes.SUCCESS, untraced.standard_error
    assert "mistake_origin" not in mistake_file.read_text()


def test_change_refuses_an_origin_that_is_not_an_event_address(eval_account: EvalAccount) -> None:
    mistake_file = mark(eval_account)
    before = mistake_file.read_text()

    run = run_goodall(["mistake", "change", mistake_file.stem, "--origin", '{"path": "x.jsonl"}'])

    assert run.exit_code == exit_codes.USAGE_ERROR
    assert mistake_file.read_text() == before
    assert "kept_in" in run.standard_error


def test_change_refuses_an_impact_that_is_not_one_of_the_four_or_unknown(eval_account: EvalAccount) -> None:
    mistake_file = mark(eval_account)

    run = run_goodall(["mistake", "change", mistake_file.stem, "--impact", "severe"])

    assert run.exit_code == exit_codes.USAGE_ERROR
    assert 'impact = "unknown"' in mistake_file.read_text()


def test_change_with_nothing_to_change_is_a_usage_error(eval_account: EvalAccount) -> None:
    mistake_file = mark(eval_account)

    run = run_goodall(["mistake", "change", mistake_file.stem])

    assert run.exit_code == exit_codes.USAGE_ERROR
    assert len(eval_account.commit_subjects()) == 2


def test_change_of_a_mistake_that_is_not_there_says_how_to_find_the_id(eval_account: EvalAccount) -> None:
    run = run_goodall(["mistake", "change", "20261116T093000Z-ada-lovelace-7f3a9c2e", "--impact", "quick_fix"])

    assert run.exit_code == exit_codes.ERROR
    assert "goodall mistake list" in run.standard_error


def test_change_refuses_a_secret_in_the_postmortem_summary_and_leaves_the_file_as_it_was(
    eval_account: EvalAccount,
) -> None:
    mistake_file = mark(eval_account)
    before = mistake_file.read_text()

    run = run_goodall(["mistake", "change", mistake_file.stem, "--postmortem-summary", f"It used {FAKE_SECRET}."])

    assert run.exit_code == exit_codes.ERROR
    assert mistake_file.read_text() == before
    assert FAKE_SECRET not in run.standard_error
    assert len(eval_account.commit_subjects()) == 2


def test_a_change_made_by_hand_is_committed_as_a_version_of_its_own_before_goodall_changes_it(
    eval_account: EvalAccount,
) -> None:
    mistake_file = mark(eval_account)
    edited_by_hand = mistake_file.read_text().replace(FIRST_WORDS, "Edited in TextEdit.")
    mistake_file.write_text(edited_by_hand)

    run = run_goodall(["mistake", "change", mistake_file.stem, "--impact", "quick_fix"])

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    mistake_id = mistake_file.stem
    assert eval_account.commit_subjects()[:3] == [
        f"Change mistake {mistake_id}",
        f"Record a change made by hand to mistake {mistake_id}",
        f"Mark mistake {mistake_id}",
    ]
    assert "Edited in TextEdit." in mistake_file.read_text()


# ---------------------------------------------------------------------------
# Versions and restoring one
# ---------------------------------------------------------------------------


def test_versions_lists_every_saved_version_newest_first_with_the_first_marked(eval_account: EvalAccount) -> None:
    mistake_file = mark(eval_account)
    run_goodall(["mistake", "change", mistake_file.stem, "--impact", "quick_fix"])

    run = run_goodall(["mistake", "versions", mistake_file.stem, "--json"])

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    document = json.loads(run.standard_output)
    assert sorted(document) == ["failures", "id", "record_type", "versions"]
    assert document["id"] == mistake_file.stem
    assert [version["description"] for version in document["versions"]] == [
        f"Change mistake {mistake_file.stem}",
        f"Mark mistake {mistake_file.stem}",
    ]
    assert [version["first"] for version in document["versions"]] == [False, True]
    for version in document["versions"]:
        assert sorted(version) == ["committed_at", "description", "first", "version"]


def test_restore_puts_an_earlier_version_back_as_a_new_commit_and_keeps_every_other(
    eval_account: EvalAccount,
) -> None:
    mistake_file = mark(eval_account)
    first_text = mistake_file.read_text()
    run_goodall(["mistake", "change", mistake_file.stem, "--impact", "project_damage", "--text", "Rewritten."])
    versions = json.loads(run_goodall(["mistake", "versions", mistake_file.stem, "--json"]).standard_output)
    first_version = versions["versions"][-1]["version"]

    run = run_goodall(["mistake", "restore", mistake_file.stem, first_version])

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    assert mistake_file.read_text() == first_text
    assert eval_account.commit_subjects()[0] == f"Restore mistake {mistake_file.stem} to version {first_version[:12]}"
    assert (
        len(json.loads(run_goodall(["mistake", "versions", mistake_file.stem, "--json"]).standard_output)["versions"])
        == 3
    )


def test_restore_refuses_a_version_that_is_not_one_of_this_mistakes(eval_account: EvalAccount) -> None:
    mistake_file = mark(eval_account)
    before = mistake_file.read_text()
    start_commit = git(eval_account.record_repo, "rev-list", "--max-parents=0", "HEAD").strip()

    run = run_goodall(["mistake", "restore", mistake_file.stem, start_commit])

    assert run.exit_code == exit_codes.ERROR
    assert mistake_file.read_text() == before
    assert f"goodall mistake versions {mistake_file.stem}" in run.standard_error


# ---------------------------------------------------------------------------
# Showing and listing
# ---------------------------------------------------------------------------


def test_mark_json_prints_one_document_whose_keys_are_always_the_same(eval_account: EvalAccount) -> None:
    run = run_goodall(["mistake", "mark", "--json", FIRST_WORDS])

    assert run.exit_code == exit_codes.SUCCESS
    [mistake_file] = eval_account.mistake_files()
    document = json.loads(run.standard_output)
    assert sorted(document) == ["committed", "failures", "id", "mistake", "path", "record_type", "version"]
    assert document["record_type"] == "mistake"
    assert document["id"] == mistake_file.stem
    assert document["path"] == str(mistake_file)
    assert document["committed"] is True
    assert document["version"] == git(eval_account.record_repo, "rev-parse", "HEAD").strip()
    assert sorted(document["mistake"]) == [
        "caught",
        "contributor_id",
        "id",
        "impact",
        "made_by",
        "marked_at",
        "mistake_origin",
        "postmortem_summary",
        "text",
        "work_block_id",
    ]
    assert document["mistake"]["impact"] == "unknown"
    assert document["mistake"]["mistake_origin"] == []
    assert document["mistake"]["postmortem_summary"] is None

    refused = run_goodall(["mistake", "mark", "--json"])
    refused_document = json.loads(refused.standard_output)
    assert sorted(refused_document) == sorted(document)
    assert refused_document["mistake"] is None
    assert refused_document["committed"] is False


def test_list_shows_each_mistake_with_its_impact_and_first_line(eval_account: EvalAccount) -> None:
    mistake_file = mark(eval_account)

    run = run_goodall(["mistake", "list"])
    document = json.loads(run_goodall(["mistake", "list", "--json"]).standard_output)

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    assert mistake_file.stem in run.standard_output
    assert FIRST_WORDS in flattened(run.standard_output)
    assert sorted(document) == ["failures", "mistakes", "record_type"]
    assert [mistake["id"] for mistake in document["mistakes"]] == [mistake_file.stem]


def test_show_labels_the_impact_with_the_glossary_term_mistake_impact(eval_account: EvalAccount) -> None:
    mistake_file = mark(eval_account)
    run_goodall(["mistake", "change", mistake_file.stem, "--impact", "costly_fix"])

    run = run_goodall(["mistake", "show", mistake_file.stem])

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    assert "Mistake impact" in flattened(run.standard_output)
    assert "costly fix" in flattened(run.standard_output)


# ---------------------------------------------------------------------------
# A mistake is the person's own account
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "arguments",
    [
        ["mistake", "mark", FIRST_WORDS],
        ["mistake", "change", "20261116T093000Z-ada-lovelace-7f3a9c2e", "--impact", "quick_fix"],
        ["mistake", "restore", "20261116T093000Z-ada-lovelace-7f3a9c2e", "abc123"],
    ],
)
def test_inside_claude_code_marking_changing_and_restoring_are_refused_and_record_nothing(
    eval_account: EvalAccount, monkeypatch: pytest.MonkeyPatch, arguments: list[str]
) -> None:
    monkeypatch.setenv("CLAUDECODE", "1")

    run = run_goodall(arguments)

    assert run.exit_code == exit_codes.ERROR
    assert eval_account.mistake_files() == []
    assert eval_account.commit_subjects() == ["Start the record repo"]
    assert "Terminal app" in flattened(run.standard_error)
    assert FIRST_WORDS not in run.standard_error


def test_mistake_on_its_own_lists_its_commands(capsys: pytest.CaptureFixture[str]) -> None:
    exit_code = cli.main(["mistake"])

    output = capsys.readouterr()
    assert exit_code == exit_codes.USAGE_ERROR
    for command in ["mark", "change", "versions", "restore", "show", "list"]:
        assert command in output.out + output.err


def test_versions_as_text_offers_a_whole_restore_command_for_the_first_version(eval_account: EvalAccount) -> None:
    mistake_file = mark(eval_account)
    first_version = git(eval_account.record_repo, "rev-parse", "HEAD").strip()

    run = run_goodall(["mistake", "versions", mistake_file.stem])

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    assert f"Try   goodall mistake restore {mistake_file.stem} {first_version[:12]}" in run.standard_output
    assert "<" not in run.standard_output


# ---------------------------------------------------------------------------
# Files changed by hand, and commits git refuses
# ---------------------------------------------------------------------------


def test_change_refuses_a_file_whose_header_id_is_not_its_name_and_writes_over_nothing(
    eval_account: EvalAccount,
) -> None:
    first_file = mark(eval_account)
    first_text = first_file.read_text()
    copy_id = first_file.stem[:-8] + "0000beef"
    copy_file = first_file.parent / f"{copy_id}.md"
    copy_file.write_text(first_text.replace(FIRST_WORDS, "Copied by hand."))

    run = run_goodall(["mistake", "change", copy_id, "--impact", "quick_fix"])

    assert run.exit_code == exit_codes.ERROR
    assert first_file.read_text() == first_text
    assert "file name" in flattened(run.standard_error)


def test_restore_puts_back_a_version_over_a_file_broken_by_hand(eval_account: EvalAccount) -> None:
    mistake_file = mark(eval_account)
    first_text = mistake_file.read_text()
    first_version = git(eval_account.record_repo, "rev-parse", "HEAD").strip()
    mistake_file.write_text(first_text.replace('impact = "unknown"', "impact = unknown"))

    run = run_goodall(["mistake", "restore", mistake_file.stem, first_version])

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    assert mistake_file.read_text() == first_text
    assert git(eval_account.record_repo, "status", "--porcelain") == ""


def test_a_secret_pasted_into_the_file_by_hand_is_never_committed(eval_account: EvalAccount) -> None:
    mistake_file = mark(eval_account)
    mistake_file.write_text(mistake_file.read_text().replace(FIRST_WORDS, f"The key was {FAKE_SECRET}."))

    run = run_goodall(["mistake", "change", mistake_file.stem, "--impact", "quick_fix"])

    assert run.exit_code == exit_codes.ERROR
    assert FAKE_SECRET not in git(eval_account.record_repo, "log", "-p", "--all")
    assert len(eval_account.commit_subjects()) == 2


def test_a_change_git_will_not_commit_puts_the_file_back_and_names_the_mistake(eval_account: EvalAccount) -> None:
    mistake_file = mark(eval_account)
    before = mistake_file.read_text()
    hook = eval_account.record_repo / ".git" / "hooks" / "pre-commit"
    hook.write_text("#!/bin/sh\necho 'commits are frozen today' >&2\nexit 1\n")
    hook.chmod(0o755)

    run = run_goodall(["mistake", "change", mistake_file.stem, "--impact", "quick_fix", "--json"])

    assert run.exit_code == exit_codes.ERROR
    assert mistake_file.read_text() == before
    document = json.loads(run.standard_output)
    assert document["id"] == mistake_file.stem
    assert [failure["kind"] for failure in document["failures"]] == ["mistake_change_not_committed"]
    assert "commits are frozen today" in document["failures"][0]["what_happened"]


def test_list_passes_over_a_file_not_named_by_a_mistake_id(eval_account: EvalAccount) -> None:
    mistake_file = mark(eval_account)
    (mistake_file.parent / "README.md").write_text("Notes about this folder.\n")

    document = json.loads(run_goodall(["mistake", "list", "--json"]).standard_output)

    assert [mistake["id"] for mistake in document["mistakes"]] == [mistake_file.stem]
    assert document["failures"] == []


def refuse_every_commit(eval_account: EvalAccount) -> Path:
    """Add a pre-commit hook to the record repo that refuses every commit, and return it to remove later."""
    hook = eval_account.record_repo / ".git" / "hooks" / "pre-commit"
    hook.write_text("#!/bin/sh\necho 'commits are frozen today' >&2\nexit 1\n")
    hook.chmod(0o755)
    return hook


def test_a_secret_in_a_header_comment_added_by_hand_is_never_committed(eval_account: EvalAccount) -> None:
    mistake_file = mark(eval_account)
    lines = mistake_file.read_text().split("\n")
    impact_line_number = lines.index('impact = "unknown"') + 1
    mistake_file.write_text(
        mistake_file.read_text().replace('impact = "unknown"', f'impact = "unknown" # {FAKE_SECRET}')
    )

    run = run_goodall(["mistake", "change", mistake_file.stem, "--impact", "quick_fix"])

    assert run.exit_code == exit_codes.ERROR
    assert FAKE_SECRET not in git(eval_account.record_repo, "log", "-p", "--all")
    assert FAKE_SECRET not in run.standard_error
    assert f"Line {impact_line_number} of" in flattened(run.standard_error)
    assert len(eval_account.commit_subjects()) == 2


def test_a_change_retried_after_git_refused_it_is_committed(eval_account: EvalAccount) -> None:
    mistake_file = mark(eval_account)
    hook = refuse_every_commit(eval_account)
    refused = run_goodall(["mistake", "change", mistake_file.stem, "--impact", "quick_fix"])
    assert refused.exit_code == exit_codes.ERROR
    hook.unlink()

    run = run_goodall(["mistake", "change", mistake_file.stem, "--impact", "quick_fix"])

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    assert eval_account.commit_subjects()[:2] == [
        f"Change mistake {mistake_file.stem}",
        f"Mark mistake {mistake_file.stem}",
    ]
    assert git(eval_account.record_repo, "status", "--porcelain") == ""


def test_a_mark_git_will_not_commit_leaves_nothing_behind_so_running_it_again_marks_it(
    eval_account: EvalAccount,
) -> None:
    hook = refuse_every_commit(eval_account)

    refused = run_goodall(["mistake", "mark", FIRST_WORDS])

    assert refused.exit_code == exit_codes.ERROR
    assert eval_account.mistake_files() == []
    assert git(eval_account.record_repo, "status", "--porcelain") == ""
    assert "commits are frozen today" in refused.standard_error
    assert "run the same command again" in flattened(refused.standard_error)
    assert "git commit" not in refused.standard_error
    hook.unlink()
    mark(eval_account)
    assert len(eval_account.commit_subjects()) == 2


@pytest.mark.parametrize(
    ("field", "replacement"),
    [("marked_at", "marked_at = 2020-01-01T00:00:00Z"), ("contributor_id", 'contributor_id = "grace-hopper"')],
)
def test_a_hand_edit_to_a_field_that_never_changes_is_refused(
    eval_account: EvalAccount, field: str, replacement: str
) -> None:
    roster_with_two = EVAL_CONFIG_TEXT.replace(
        "[[scope]]", '[[contributors]]\nid = "grace-hopper"\ndisplay_name = "Grace Hopper"\n\n[[scope]]'
    )
    (eval_account.record_repo / "eval.toml").write_text(roster_with_two)
    git(eval_account.record_repo, "commit", "--quiet", "-am", "Add a contributor")
    mistake_file = mark(eval_account)
    lines = []
    for line in mistake_file.read_text().split("\n"):
        if line.startswith(f"{field} = "):
            line = replacement
        lines.append(line)
    mistake_file.write_text("\n".join(lines))

    run = run_goodall(["mistake", "change", mistake_file.stem, "--impact", "quick_fix"])

    assert run.exit_code == exit_codes.ERROR
    assert field in run.standard_error
    assert f"goodall mistake versions {mistake_file.stem}" in run.standard_error
    assert eval_account.commit_subjects()[0] == f"Mark mistake {mistake_file.stem}"


@pytest.mark.parametrize("deletion_committed", [False, True])
def test_restore_brings_back_a_mistake_whose_file_was_deleted_by_hand(
    eval_account: EvalAccount, deletion_committed: bool
) -> None:
    mistake_file = mark(eval_account)
    first_text = mistake_file.read_text()
    first_version = git(eval_account.record_repo, "rev-parse", "HEAD").strip()
    if deletion_committed:
        git(eval_account.record_repo, "rm", "--quiet", "--", f"mistakes/{mistake_file.name}")
        git(eval_account.record_repo, "commit", "--quiet", "-m", "Remove a mistake")
    else:
        mistake_file.unlink()

    run = run_goodall(["mistake", "restore", mistake_file.stem, first_version])

    assert run.exit_code == exit_codes.SUCCESS, run.standard_error
    assert mistake_file.read_text() == first_text
    assert git(eval_account.record_repo, "status", "--porcelain") == ""


def test_change_of_a_mistake_whose_file_was_deleted_offers_to_restore_it(eval_account: EvalAccount) -> None:
    mistake_file = mark(eval_account)
    mistake_file.unlink()

    run = run_goodall(["mistake", "change", mistake_file.stem, "--impact", "quick_fix"])

    assert run.exit_code == exit_codes.ERROR
    assert f"goodall mistake versions {mistake_file.stem}" in run.standard_error
    assert not mistake_file.exists()


def test_change_with_empty_text_is_a_usage_error_as_mark_is(eval_account: EvalAccount) -> None:
    mistake_file = mark(eval_account)
    before = mistake_file.read_text()

    run = run_goodall(["mistake", "change", mistake_file.stem, "--text", "  "])

    assert run.exit_code == exit_codes.USAGE_ERROR
    assert mistake_file.read_text() == before
    assert len(eval_account.commit_subjects()) == 2


def test_inside_claude_code_the_json_refusal_names_the_mistake_given(
    eval_account: EvalAccount, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CLAUDECODE", "1")
    mistake_id = "20261116T093000Z-ada-lovelace-7f3a9c2e"

    run = run_goodall(["mistake", "change", mistake_id, "--impact", "quick_fix", "--json"])

    assert run.exit_code == exit_codes.ERROR
    assert json.loads(run.standard_output)["id"] == mistake_id


def test_a_change_waits_for_another_goodall_command_changing_the_record_repo_and_then_gives_up(
    eval_account: EvalAccount, monkeypatch: pytest.MonkeyPatch
) -> None:
    mistake_file = mark(eval_account)
    before = mistake_file.read_text()
    monkeypatch.setattr(record_repo, "LOCK_WAIT", timedelta(milliseconds=50))
    lock_file = eval_account.record_repo / ".git" / "goodall-record-repo.lock"
    descriptor = os.open(lock_file, os.O_WRONLY | os.O_CREAT, 0o600)
    fcntl.flock(descriptor, fcntl.LOCK_EX)
    try:
        run = run_goodall(["mistake", "change", mistake_file.stem, "--impact", "quick_fix"])
    finally:
        os.close(descriptor)

    assert run.exit_code == exit_codes.ERROR
    assert mistake_file.read_text() == before
    assert "another goodall command" in flattened(run.standard_error)
    assert len(eval_account.commit_subjects()) == 2
