"""Tests of which repository each Claude session worked in (goodall.capture.session_repositories).

The first tests run against the synthetic history (tests/claude_code_history.py),
whose repositories are real, so real git answers as it would on a Mac. The
home folder is always inside `tmp_path`: no test reads the real one.
"""

import json
from pathlib import Path

import pytest
from deeply_nested_json import nested_too_deep

from claude_code_history import SyntheticHistory, write_synthetic_history
from goodall.capture.session_repositories import (
    HowFound,
    RepositoryAnswer,
    RepositoryFinder,
    read_session_cwd,
    repositories_of_sessions,
)
from goodall.core.fake_runner import FakeRunner

GIT_QUESTION = ["rev-parse", "--path-format=absolute", "--git-common-dir"]


@pytest.fixture
def history(tmp_path: Path) -> SyntheticHistory:
    return write_synthetic_history(tmp_path / "home")


def transcript_of(history: SyntheticHistory, name: str) -> Path:
    transcript = history.sessions[name].transcript
    assert transcript is not None
    return transcript


def git_questions(runner: FakeRunner) -> list[Path | None]:
    """The folder of each `git rev-parse` the runner was asked to run, in order."""
    folders = []
    for command in runner.calls:
        assert command.arguments[0] == "git"
        assert command.arguments[-3:] == GIT_QUESTION
        folders.append(command.working_directory)
    return folders


def test_every_session_of_the_synthetic_history_is_placed_in_its_repository(history: SyntheticHistory) -> None:
    names = ["main_checkout", "first_worktree", "second_worktree", "deleted_worktree", "plain_folder"]
    names.append("second_repository")
    transcripts = []
    for name in names:
        transcripts.append(transcript_of(history, name))

    answers = repositories_of_sessions(RepositoryFinder(FakeRunner()), transcripts)

    example_app = history.home / "work" / "example-app"
    found = {}
    for name in names:
        answer = answers[transcript_of(history, name)]
        assert answer.cwd == history.sessions[name].cwd
        found[name] = (answer.repository, answer.how_found)
    assert found == {
        "main_checkout": (example_app, HowFound.GIT),
        "first_worktree": (example_app, HowFound.GIT),
        "second_worktree": (example_app, HowFound.GIT),
        "deleted_worktree": (example_app, HowFound.PATH_PREFIX),
        "plain_folder": (None, HowFound.NOT_A_REPOSITORY),
        "second_repository": (history.home / "work" / "example-library", HowFound.GIT),
    }


def test_a_deleted_worktree_is_placed_even_when_it_is_asked_about_first(history: SyntheticHistory) -> None:
    """The repositories found are matched against only after every folder that exists has been asked about."""
    transcripts = [transcript_of(history, "deleted_worktree"), transcript_of(history, "first_worktree")]

    answers = repositories_of_sessions(RepositoryFinder(FakeRunner()), transcripts)

    answer = answers[transcript_of(history, "deleted_worktree")]
    assert answer.repository == history.home / "work" / "example-app"
    assert answer.how_found == HowFound.PATH_PREFIX


def test_a_removed_worktree_is_placed_when_no_other_session_worked_in_its_repository(
    history: SyntheticHistory,
) -> None:
    """Every session of a repository may have run in a worktree since removed; git is asked about what held it."""
    runner = FakeRunner()
    transcripts = [transcript_of(history, "deleted_worktree"), transcript_of(history, "second_repository")]

    answers = repositories_of_sessions(RepositoryFinder(runner), transcripts)

    example_app = history.home / "work" / "example-app"
    answer = answers[transcript_of(history, "deleted_worktree")]
    assert answer.cwd == history.sessions["deleted_worktree"].cwd
    assert answer.repository == example_app
    assert answer.how_found == HowFound.PATH_PREFIX
    assert example_app in git_questions(runner)


def test_a_folder_that_is_gone_and_matches_no_repository_is_unattributed(history: SyntheticHistory) -> None:
    gone_folder = history.home / "work" / "gone-app" / "source"
    gone_worktree = history.home / "work" / "gone-app" / ".claude" / "worktrees" / "one"

    answers = RepositoryFinder(FakeRunner()).find(
        [history.sessions["second_repository"].cwd, gone_folder, gone_worktree]
    )

    assert answers[gone_folder] == RepositoryAnswer(gone_folder, None, HowFound.UNATTRIBUTED)
    assert answers[gone_worktree] == RepositoryAnswer(gone_worktree, None, HowFound.UNATTRIBUTED)


def test_a_removed_worktree_of_a_folder_that_is_no_repository_is_unattributed(history: SyntheticHistory) -> None:
    gone_worktree = history.sessions["plain_folder"].cwd / ".claude" / "worktrees" / "one"

    answers = RepositoryFinder(FakeRunner()).find([gone_worktree])

    assert answers[gone_worktree].how_found == HowFound.UNATTRIBUTED


def test_a_folder_this_account_may_not_look_at_is_unattributed_and_stops_nothing(history: SyntheticHistory) -> None:
    closed_folder = history.home / "closed"
    hidden_folder = closed_folder / "app"
    hidden_folder.mkdir(parents=True)
    closed_folder.chmod(0o000)
    try:
        finder = RepositoryFinder(FakeRunner(), given_folders=[hidden_folder])
        answers = finder.find([hidden_folder, history.sessions["deleted_worktree"].cwd])
    finally:
        closed_folder.chmod(0o700)

    assert answers[hidden_folder] == RepositoryAnswer(hidden_folder, None, HowFound.UNATTRIBUTED)
    assert answers[history.sessions["deleted_worktree"].cwd].how_found == HowFound.PATH_PREFIX


def test_a_folder_that_is_gone_is_placed_in_a_repository_given_by_the_person(history: SyntheticHistory) -> None:
    example_app = history.home / "work" / "example-app"
    transcripts = [transcript_of(history, "deleted_worktree")]

    answers = repositories_of_sessions(RepositoryFinder(FakeRunner(), given_folders=[example_app]), transcripts)

    answer = answers[transcript_of(history, "deleted_worktree")]
    assert answer.repository == example_app
    assert answer.how_found == HowFound.PATH_PREFIX


def test_a_given_worktree_stands_for_its_repository(history: SyntheticHistory) -> None:
    transcripts = [transcript_of(history, "deleted_worktree")]

    finder = RepositoryFinder(FakeRunner(), given_folders=[history.sessions["first_worktree"].cwd])

    answers = repositories_of_sessions(finder, transcripts)

    assert answers[transcript_of(history, "deleted_worktree")].repository == history.home / "work" / "example-app"


def test_a_given_folder_that_is_gone_is_cut_at_its_worktrees_folder(tmp_path: Path) -> None:
    """Nothing is left on disk to ask git about, so the path alone says which repository a worktree was of."""
    gone_repository = tmp_path / "gone-app"
    finder = RepositoryFinder(FakeRunner(), given_folders=[gone_repository / ".claude" / "worktrees" / "one"])

    answers = finder.find([gone_repository / ".claude" / "worktrees" / "two" / "source"])

    answer = answers[gone_repository / ".claude" / "worktrees" / "two" / "source"]
    assert answer.repository == gone_repository
    assert answer.how_found == HowFound.PATH_PREFIX


def test_a_folder_inside_a_repository_is_placed_in_it(history: SyntheticHistory) -> None:
    inner_folder = history.home / "work" / "example-app" / "source" / "deep"
    inner_folder.mkdir(parents=True)

    answers = RepositoryFinder(FakeRunner()).find([inner_folder])

    assert answers[inner_folder].repository == history.home / "work" / "example-app"
    assert answers[inner_folder].how_found == HowFound.GIT


def test_a_gone_folder_with_a_name_that_only_starts_like_a_repository_is_unattributed(
    history: SyntheticHistory,
) -> None:
    """`example-app-old` is beside `example-app`, not inside it: whole folder names are compared, not letters."""
    example_app = history.home / "work" / "example-app"
    look_alike = history.home / "work" / "example-app-old"

    answers = RepositoryFinder(FakeRunner()).find([example_app, look_alike])

    assert answers[look_alike].repository is None
    assert answers[look_alike].how_found == HowFound.UNATTRIBUTED


def test_the_innermost_matching_repository_wins_for_a_folder_that_is_gone(tmp_path: Path) -> None:
    outer = tmp_path / "outer"
    inner = outer / "vendor" / "inner"
    finder = RepositoryFinder(FakeRunner(), given_folders=[outer, inner])

    answers = finder.find([inner / "source"])

    assert answers[inner / "source"].repository == inner


def test_git_is_asked_once_for_each_folder(history: SyntheticHistory) -> None:
    runner = FakeRunner()
    finder = RepositoryFinder(runner)
    first_worktree = history.sessions["first_worktree"].cwd
    plain_folder = history.sessions["plain_folder"].cwd

    finder.find([first_worktree, plain_folder, first_worktree])
    finder.find([plain_folder, first_worktree])

    assert git_questions(runner) == [first_worktree, plain_folder]


def test_git_is_never_asked_about_a_folder_that_is_gone(history: SyntheticHistory) -> None:
    runner = FakeRunner()

    RepositoryFinder(runner).find([history.home / "work" / "gone-app" / "source"])

    assert runner.calls == []


def test_git_runs_free_of_the_git_settings_goodall_inherited(history: SyntheticHistory) -> None:
    """GIT_DIR, set while another repository's hook runs, would make every folder answer as that repository."""
    runner = FakeRunner()

    RepositoryFinder(runner).find([history.sessions["plain_folder"].cwd])

    assert runner.calls[0].removed_environment_prefixes == ["GIT_"]


def test_git_answers_in_english_so_its_refusal_can_be_read(history: SyntheticHistory) -> None:
    """A folder in no repository is told from a failure by git's own words, which follow the person's language."""
    runner = FakeRunner()

    RepositoryFinder(runner).find([history.sessions["plain_folder"].cwd])

    assert runner.calls[0].extra_environment == {"LC_ALL": "C"}


def test_a_folder_git_could_not_be_asked_about_is_unattributed_not_called_a_plain_folder(tmp_path: Path) -> None:
    folder = tmp_path / "work"
    folder.mkdir()
    runner = FakeRunner(real_programs=[])
    runner.answer_not_found(["git", *GIT_QUESTION])

    answers = RepositoryFinder(runner).find([folder])

    assert answers[folder].repository is None
    assert answers[folder].how_found == HowFound.UNATTRIBUTED


def test_a_folder_git_refuses_to_read_is_unattributed(tmp_path: Path) -> None:
    folder = tmp_path / "work"
    folder.mkdir()
    runner = FakeRunner(real_programs=[])
    refusal = "fatal: detected dubious ownership in repository at '/example'"
    runner.answer(["git", *GIT_QUESTION], exit_code=128, standard_error=refusal)

    answers = RepositoryFinder(runner).find([folder])

    assert answers[folder].how_found == HowFound.UNATTRIBUTED


def test_a_bare_repository_is_named_by_its_own_folder(tmp_path: Path) -> None:
    folder = tmp_path / "work"
    folder.mkdir()
    runner = FakeRunner(real_programs=[])
    runner.answer(["git", *GIT_QUESTION], standard_output="/example/app.git\n")

    answers = RepositoryFinder(runner).find([folder])

    assert answers[folder].repository == Path("/example/app.git")


def write_transcript(path: Path, records: list[object]) -> Path:
    lines = []
    for record in records:
        lines.append(json.dumps(record))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def test_the_cwd_is_read_from_the_first_record_that_has_one(tmp_path: Path) -> None:
    transcript = write_transcript(
        tmp_path / "session.jsonl",
        [
            {"type": "custom-title", "customTitle": "An example title"},
            {"type": "user", "cwd": "", "message": {"content": "An example prompt."}},
            {"type": "user", "cwd": "relative/folder", "message": {"content": "An example prompt."}},
            {"type": "user", "cwd": "/example/first", "message": {"content": "An example prompt."}},
            {"type": "user", "cwd": "/example/second", "message": {"content": "An example prompt."}},
        ],
    )

    assert read_session_cwd(transcript) == Path("/example/first")


def test_a_cwd_inside_a_message_is_not_the_sessions_cwd(tmp_path: Path) -> None:
    """Only the record's own top-level field counts: the word "cwd" in a prompt or a tool's input says nothing."""
    transcript = write_transcript(
        tmp_path / "session.jsonl",
        [
            {"type": "user", "message": {"content": 'An example prompt that says "cwd": "/example/typed".'}},
            {"type": "assistant", "message": {"content": [{"type": "tool_use", "input": {"cwd": "/example/tool"}}]}},
            ["cwd", "/example/list"],
        ],
    )

    assert read_session_cwd(transcript) is None


def test_lines_that_are_not_json_are_passed_over(tmp_path: Path) -> None:
    transcript = tmp_path / "session.jsonl"
    transcript.write_bytes(b'not json "cwd"\n\xff\xfe "cwd"\n{"cwd": "/example/real"}\n')

    assert read_session_cwd(transcript) == Path("/example/real")


def test_a_line_nested_too_deeply_to_parse_is_passed_over(tmp_path: Path) -> None:
    transcript = tmp_path / "session.jsonl"
    too_deep = '{"cwd": ' + nested_too_deep() + "}"
    transcript.write_text(too_deep + '\n{"cwd": "/example/real"}\n', encoding="utf-8")

    assert read_session_cwd(transcript) == Path("/example/real")


def test_a_transcript_that_cannot_be_read_has_no_cwd(tmp_path: Path) -> None:
    assert read_session_cwd(tmp_path / "missing.jsonl") is None


def test_a_session_with_no_cwd_in_its_records_is_unattributed(tmp_path: Path) -> None:
    transcript = write_transcript(tmp_path / "session.jsonl", [{"type": "custom-title", "customTitle": "A title"}])
    runner = FakeRunner()

    answers = repositories_of_sessions(RepositoryFinder(runner), [transcript])

    assert answers[transcript].cwd is None
    assert answers[transcript].repository is None
    assert answers[transcript].how_found == HowFound.UNATTRIBUTED
    assert runner.calls == []
