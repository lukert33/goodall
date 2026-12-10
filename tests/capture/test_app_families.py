"""Conformance tests run over every app family in APP_FAMILIES (goodall.capture.source_applications.AppFamily).

A test here holds for each family goodall copies, so a family added to
APP_FAMILIES is checked by it at once, and a test that needs to know what a
family should answer fails until the new family is given its answer.
"""

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from goodall.capture import records
from goodall.capture.agent_session_copies import APP_FAMILIES, GoodallStartedCopy, how_to_copy_goodall_started
from goodall.capture.source_applications import AgentSession, AppFamily

CLAUDE_SESSION_ID = "3f2a9c1e-7b4d-4e8a-9f10-2c3d4e5f6a7b"
ANTIGRAVITY_CONVERSATION_ID = "8d1e2f3a-4b5c-4d6e-8f7a-9b0c1d2e3f4a"
CODEX_THREAD_ID = "019ae5b2-7c41-7d83-9f0a-3b1c2d4e5f60"

# What each family reads from a work block record that names one agent
# session of each family.
IDS_NAMED_FOR_EACH_FAMILY = {
    "Claude": (CLAUDE_SESSION_ID,),
    "Antigravity": (ANTIGRAVITY_CONVERSATION_ID,),
    "Codex": (CODEX_THREAD_ID,),
}

# Whether each family can bear out a record that says goodall started one
# of its agent sessions. Goodall starts only Claude Code today, so every
# other family answers no, and a record naming one of its sessions is
# never borne out.
OPENS_AS_GOODALL_RUN_FOR_EACH_FAMILY = {
    "Claude": True,
    "Antigravity": False,
    "Codex": False,
}


def ended_record(
    claude_session_ids: tuple[str, ...],
    antigravity_conversation_ids: tuple[str, ...],
    codex_thread_ids: tuple[str, ...],
) -> records.WorkBlockRecord:
    return records.build_work_block_record(
        contributor_id="ada-lovelace",
        workstream="research",
        started_at=datetime(2026, 11, 16, 9, 30, tzinfo=UTC),
        machine=records.MachineFacts("ada-mac", "26.1", "0.1.0", None),
        ended_at=datetime(2026, 11, 16, 11, 30, tzinfo=UTC),
        end_state="stopped",
        claude_session_ids=claude_session_ids,
        antigravity_conversation_ids=antigravity_conversation_ids,
        codex_thread_ids=codex_thread_ids,
    )


def test_every_app_family_has_its_answer_written_down_here() -> None:
    family_names = set()
    for app_family in APP_FAMILIES:
        family_names.add(app_family.name)

    assert family_names == set(IDS_NAMED_FOR_EACH_FAMILY)
    assert family_names == set(OPENS_AS_GOODALL_RUN_FOR_EACH_FAMILY)


@pytest.mark.parametrize("app_family", APP_FAMILIES, ids=lambda app_family: app_family.name)
def test_each_app_family_reads_only_its_own_agent_sessions_from_a_work_block_record(app_family: AppFamily) -> None:
    record = ended_record((CLAUDE_SESSION_ID,), (ANTIGRAVITY_CONVERSATION_ID,), (CODEX_THREAD_ID,))

    assert app_family.ids_named_in_record(record) == IDS_NAMED_FOR_EACH_FAMILY[app_family.name]


@pytest.mark.parametrize("app_family", APP_FAMILIES, ids=lambda app_family: app_family.name)
def test_a_work_block_record_that_names_no_agent_session_names_none_for_any_app_family(app_family: AppFamily) -> None:
    record = ended_record((), (), ())

    assert app_family.ids_named_in_record(record) == ()


def write_headless_run(folder: Path, agent_session_id: str) -> AgentSession:
    """A folder holding what goodall's own headless, one-prompt, tools-off Claude run writes, named for the session.

    Every family is shown the same folder, so a family that answers yes
    for it is one whose sessions a goodall-started record can take out of
    `transcripts/`. Every value is synthetic.
    """
    lines = [
        {
            "type": "user",
            "entrypoint": "sdk-cli",
            "sessionId": agent_session_id,
            "timestamp": "2026-11-16T09:40:00.000Z",
            "message": {"role": "user", "content": "Summarize this synthetic work block."},
        },
        {
            "type": "assistant",
            "entrypoint": "sdk-cli",
            "sessionId": agent_session_id,
            "timestamp": "2026-11-16T09:40:05.000Z",
            "message": {"role": "assistant", "content": [{"type": "text", "text": "A synthetic summary."}]},
        },
    ]
    folder.mkdir(parents=True)
    contents = ""
    for line in lines:
        contents += json.dumps(line) + "\n"
    (folder / f"{agent_session_id}.jsonl").write_text(contents)
    return AgentSession(id=agent_session_id, folder=folder)


@pytest.mark.parametrize("app_family", APP_FAMILIES, ids=lambda app_family: app_family.name)
def test_only_an_app_family_goodall_starts_sessions_of_bears_out_a_goodall_started_record(
    app_family: AppFamily, tmp_path: Path
) -> None:
    agent_session = write_headless_run(tmp_path / "sessions", CLAUDE_SESSION_ID)

    assert app_family.opens_as_goodall_run(agent_session) is OPENS_AS_GOODALL_RUN_FOR_EACH_FAMILY[app_family.name]


@pytest.mark.parametrize("app_family", APP_FAMILIES, ids=lambda app_family: app_family.name)
def test_a_session_no_record_names_as_goodalls_is_copied_as_the_persons(app_family: AppFamily, tmp_path: Path) -> None:
    agent_session = write_headless_run(tmp_path / "sessions", CLAUDE_SESSION_ID)

    assert how_to_copy_goodall_started(app_family, agent_session, set(), set()) is GoodallStartedCopy.AS_THE_PERSONS


@pytest.mark.parametrize("app_family", APP_FAMILIES, ids=lambda app_family: app_family.name)
def test_a_goodall_started_record_is_passed_over_when_borne_out_and_noted_when_not(
    app_family: AppFamily, tmp_path: Path
) -> None:
    agent_session = write_headless_run(tmp_path / "sessions", CLAUDE_SESSION_ID)
    goodall_started = {(app_family.name, CLAUDE_SESSION_ID)}

    how_to_copy = how_to_copy_goodall_started(app_family, agent_session, goodall_started, set())

    if OPENS_AS_GOODALL_RUN_FOR_EACH_FAMILY[app_family.name]:
        assert how_to_copy is GoodallStartedCopy.PASS_OVER
    else:
        assert how_to_copy is GoodallStartedCopy.AS_THE_PERSONS_AND_NOTED


@pytest.mark.parametrize("app_family", APP_FAMILIES, ids=lambda app_family: app_family.name)
def test_a_goodall_started_session_a_person_resumed_is_copied_apart_only_when_its_record_is_borne_out(
    app_family: AppFamily, tmp_path: Path
) -> None:
    agent_session = write_headless_run(tmp_path / "sessions", CLAUDE_SESSION_ID)
    goodall_started = {(app_family.name, CLAUDE_SESSION_ID)}

    how_to_copy = how_to_copy_goodall_started(app_family, agent_session, goodall_started, goodall_started)

    if OPENS_AS_GOODALL_RUN_FOR_EACH_FAMILY[app_family.name]:
        assert how_to_copy is GoodallStartedCopy.APART
    else:
        assert how_to_copy is GoodallStartedCopy.AS_THE_PERSONS_AND_NOTED
