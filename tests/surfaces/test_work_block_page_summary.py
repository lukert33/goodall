"""Outside-in tests for the work block page's model-written summary: its control, and what it keeps and shows.

The page's button makes the browser save `goodall-mistake-edit.toml` with the
action `summarize` (goodall.surfaces.summary_request); `goodall summary`,
still listening, turns use of a remote model provider on when the file
carries a model and the setting is off, has the person's own Claude Code
write the summary (goodall.analysis.model_written_summary), and writes the
page again with it, labeled with the model, apart from the factual part
(ADR 0038). The harness is the mistake edits' own (test_work_block_page_edits);
the person's Claude Code is the analysis tests' pretend one. Everything is invented.
"""

import os
import tomllib
from pathlib import Path

import pytest
from test_work_block_page_edits import STARTED_AT, Session

from pretend_claude import MODEL, SUMMARY_TEXT, PretendClaude
from work_block_account import Account, make_account, write_work_block


@pytest.fixture
def account(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Account:
    return make_account(tmp_path, monkeypatch)


@pytest.fixture
def session(account: Account, monkeypatch: pytest.MonkeyPatch) -> Session:
    return Session(account, monkeypatch)


def settings_file() -> Path:
    return Path(os.environ["GOODALL_CONFIG_DIR"]) / "local-settings.toml"


def remote_model_setting() -> object:
    return tomllib.loads(settings_file().read_text()).get("remote_model")


def ask_lines(work_block_id: str, model: str | None = None) -> list[str]:
    lines = ['action = "summarize"', f'work_block_id = "{work_block_id}"']
    if model is not None:
        lines.append(f'remote_model = "{model}"')
    return lines


def test_the_page_says_use_of_a_remote_model_provider_is_off_and_lists_no_model_summary(
    account: Account, session: Session
) -> None:
    write_work_block(account, STARTED_AT, with_note=True, with_mistake=False)

    session.run([lambda document: None])

    document = session.documents[0]
    assert document["remote_model"] is None
    assert document["work_blocks"][0]["model_summaries"] == []


def test_asking_while_off_with_a_model_turns_it_on_writes_the_summary_and_the_page_shows_it(
    account: Account, session: Session
) -> None:
    work_block_id = write_work_block(account, STARTED_AT, with_note=True, with_mistake=False)
    claude = PretendClaude()

    exit_code = session.run(
        [lambda document: ask_lines(work_block_id, MODEL)], other_programs={"claude": claude.respond}
    )

    assert exit_code == 0
    assert remote_model_setting() == MODEL
    assert len(claude.commands) == 1
    final = session.final_document()
    assert final["remote_model"] == MODEL
    shown = final["work_blocks"][0]["model_summaries"]
    assert len(shown) == 1
    assert shown[0]["text"] == SUMMARY_TEXT
    assert shown[0]["model_asked"] == MODEL
    assert shown[0]["models_used"] == ["claude-sonnet-5-5"]
    assert shown[0]["written_at"].endswith("Z")
    # The factual part is still its own rows, with none of the model's words in it.
    for row in final["work_blocks"][0]["rows"]:
        assert row["text"] != SUMMARY_TEXT


def test_asking_while_on_needs_no_model_and_leaves_the_setting_alone(account: Account, session: Session) -> None:
    work_block_id = write_work_block(account, STARTED_AT, with_note=True, with_mistake=False)
    settings_file().write_text(settings_file().read_text() + 'remote_model = "opus"\n')
    claude = PretendClaude()

    session.run([lambda document: ask_lines(work_block_id)], other_programs={"claude": claude.respond})

    assert remote_model_setting() == "opus"
    assert len(claude.commands) == 1
    assert len(session.final_document()["work_blocks"][0]["model_summaries"]) == 1


def test_asking_while_off_without_a_model_starts_nothing_and_says_how_to_turn_it_on(
    account: Account, session: Session
) -> None:
    work_block_id = write_work_block(account, STARTED_AT, with_note=True, with_mistake=False)
    claude = PretendClaude()

    exit_code = session.run([lambda document: ask_lines(work_block_id)], other_programs={"claude": claude.respond})

    assert exit_code == 0
    assert claude.commands == []
    assert remote_model_setting() is None
    assert "turn on" in session.standard_error.getvalue().lower()
    assert session.notifications
    assert "summary" in session.notifications[0][0].lower()


def test_a_model_name_that_could_be_a_flag_is_refused_and_changes_no_setting(
    account: Account, session: Session
) -> None:
    work_block_id = write_work_block(account, STARTED_AT, with_note=True, with_mistake=False)
    claude = PretendClaude()

    session.run([lambda document: ask_lines(work_block_id, "--dangerous")], other_programs={"claude": claude.respond})

    assert claude.commands == []
    assert remote_model_setting() is None


def test_a_session_that_fails_leaves_the_setting_on_and_says_so_in_a_notification(
    account: Account, session: Session
) -> None:
    work_block_id = write_work_block(account, STARTED_AT, with_note=True, with_mistake=False)
    claude = PretendClaude(exit_code=1, is_error=True)

    session.run([lambda document: ask_lines(work_block_id, MODEL)], other_programs={"claude": claude.respond})

    assert remote_model_setting() == MODEL
    assert session.final_document()["work_blocks"][0]["model_summaries"] == []
    assert session.notifications
    assert "summary" in session.notifications[-1][0].lower()


def test_a_summary_of_a_work_block_that_is_not_listed_starts_nothing(account: Account, session: Session) -> None:
    write_work_block(account, STARTED_AT, with_note=True, with_mistake=False)
    claude = PretendClaude()

    session.run(
        [lambda document: ask_lines("2026-12-01T00:00:00Z-ada-lovelace-abcd1234", MODEL)],
        other_programs={"claude": claude.respond},
    )

    assert claude.commands == []
