"""Conformance tests run over every app family in APP_FAMILIES (goodall.capture.source_applications.AppFamily).

A test here holds for each family goodall copies, so a family added to
APP_FAMILIES is checked by it at once, and a test that needs to know what a
family should answer fails until the new family is given its answer.
"""

from datetime import UTC, datetime

import pytest

from goodall.capture import records
from goodall.capture.agent_session_copies import APP_FAMILIES
from goodall.capture.source_applications import AppFamily

CLAUDE_SESSION_ID = "3f2a9c1e-7b4d-4e8a-9f10-2c3d4e5f6a7b"
ANTIGRAVITY_CONVERSATION_ID = "8d1e2f3a-4b5c-4d6e-8f7a-9b0c1d2e3f4a"

# What each family reads from a work block record that names one agent
# session of each family that has a field in the record. Codex has none:
# goodall hears nothing from Codex while a work block runs (no hooks yet),
# so its sessions are matched by the times in their records alone.
IDS_NAMED_FOR_EACH_FAMILY = {
    "Claude": (CLAUDE_SESSION_ID,),
    "Antigravity": (ANTIGRAVITY_CONVERSATION_ID,),
    "Codex": (),
}


def ended_record(
    claude_session_ids: tuple[str, ...], antigravity_conversation_ids: tuple[str, ...]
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
    )


def test_every_app_family_has_its_answer_written_down_here() -> None:
    family_names = set()
    for app_family in APP_FAMILIES:
        family_names.add(app_family.name)

    assert family_names == set(IDS_NAMED_FOR_EACH_FAMILY)


@pytest.mark.parametrize("app_family", APP_FAMILIES, ids=lambda app_family: app_family.name)
def test_each_app_family_reads_only_its_own_agent_sessions_from_a_work_block_record(app_family: AppFamily) -> None:
    record = ended_record((CLAUDE_SESSION_ID,), (ANTIGRAVITY_CONVERSATION_ID,))

    assert app_family.ids_named_in_record(record) == IDS_NAMED_FOR_EACH_FAMILY[app_family.name]


@pytest.mark.parametrize("app_family", APP_FAMILIES, ids=lambda app_family: app_family.name)
def test_a_work_block_record_that_names_no_agent_session_names_none_for_any_app_family(app_family: AppFamily) -> None:
    record = ended_record((), ())

    assert app_family.ids_named_in_record(record) == ()
