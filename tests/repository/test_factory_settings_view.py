"""Tests for the factory's settings on its history page (goodall-xko).

The owner tunes the factory by changing a few constants in `tools/`, and
reads a run's history beside the settings it ran with. These tests check
that the page reads each setting from its constant rather than a copy, and
that `start` records the settings in the run_started event, so a past run
shows the settings it ran with even after a constant has changed.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from factory_workspace import FACTORY_COMMAND, FactoryWorkspace

sys.path.insert(0, str(FACTORY_COMMAND.parent))
import factory_calibration  # noqa: E402
import factory_history  # noqa: E402
import factory_log  # noqa: E402
import factory_runner  # noqa: E402
import factory_settings  # noqa: E402
import factory_settings_view  # noqa: E402

RUN = "2026-12-07T09:00:00Z"

CONSTANTS_THE_OWNER_TUNES = [
    "PERMISSION_MODE",
    "SEAT_MODEL_DEFAULT",
    "JUDGING_MODEL",
    "CONFIDENCE_NEEDED_FOR_READY_FOR_AGENT",
    "SESSION_IS_ASKED_TO_HAND_OFF_AFTER_SECONDS",
    "SESSION_IS_ASKED_ONCE_MORE_AFTER_SECONDS",
    "SECONDS_TO_ANSWER_THE_LAST_REQUEST",
    "SECONDS_BETWEEN_PASSES",
    "ATTEMPTS_BEFORE_AN_ISSUE_IS_PARKED",
    "DECISIONS_IN_A_BATCH",
    "DECISIONS_SHOWN_FROM_A_BATCH",
]


def run_started(**details: object) -> dict[str, object]:
    entry: dict[str, object] = {"version": 2, "kind": "event", "event": "run_started", "run": RUN, "at": RUN}
    entry.update(details)
    return entry


# --- From the outside: start records the settings ----------------------------------


def test_start_records_the_settings_the_run_starts_with(tmp_path: Path) -> None:
    workspace = FactoryWorkspace(tmp_path)
    workspace.install_tmux()
    workspace.make_repository()

    result = workspace.factory("start")

    assert result.returncode == 0, result.stderr
    run_started_entries = [entry for entry in workspace.log_entries() if entry.get("event") == "run_started"]
    assert len(run_started_entries) == 1
    recorded = run_started_entries[0]
    assert recorded["version"] == factory_log.RUN_STARTED_ENTRY_VERSION
    assert recorded["settings"] == {
        "PERMISSION_MODE": factory_settings.PERMISSION_MODE,
        "SEAT_MODEL_DEFAULT": factory_settings.SEAT_MODEL_DEFAULT,
        "JUDGING_MODEL": factory_settings.JUDGING_MODEL,
        "CONFIDENCE_NEEDED_FOR_READY_FOR_AGENT": factory_settings.CONFIDENCE_NEEDED_FOR_READY_FOR_AGENT,
        "SESSION_IS_ASKED_TO_HAND_OFF_AFTER_SECONDS": factory_runner.SESSION_IS_ASKED_TO_HAND_OFF_AFTER_SECONDS,
        "SESSION_IS_ASKED_ONCE_MORE_AFTER_SECONDS": factory_runner.SESSION_IS_ASKED_ONCE_MORE_AFTER_SECONDS,
        "SECONDS_TO_ANSWER_THE_LAST_REQUEST": factory_runner.SECONDS_TO_ANSWER_THE_LAST_REQUEST,
        "SECONDS_BETWEEN_PASSES": factory_runner.SECONDS_BETWEEN_PASSES,
        "ATTEMPTS_BEFORE_AN_ISSUE_IS_PARKED": factory_runner.ATTEMPTS_BEFORE_AN_ISSUE_IS_PARKED,
        "DECISIONS_IN_A_BATCH": factory_calibration.DECISIONS_IN_A_BATCH,
        "DECISIONS_SHOWN_FROM_A_BATCH": factory_calibration.DECISIONS_SHOWN_FROM_A_BATCH,
    }


# --- The settings themselves ---------------------------------------------------------


def test_the_settings_are_read_from_their_constants_when_asked() -> None:
    assert list(factory_settings_view.settings_now()) == CONSTANTS_THE_OWNER_TUNES


def test_a_changed_constant_shows_at_once(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(factory_runner, "SECONDS_BETWEEN_PASSES", 90)
    monkeypatch.setattr(factory_calibration, "DECISIONS_IN_A_BATCH", 30)

    settings = factory_settings_view.settings_now()

    assert settings["SECONDS_BETWEEN_PASSES"] == 90
    assert settings["DECISIONS_IN_A_BATCH"] == 30


def test_an_older_run_started_entry_reads_as_settings_not_recorded() -> None:
    upgraded = factory_log.upgrade_entry({"version": 1, "kind": "event", "event": "run_started", "run": RUN})

    assert upgraded["version"] == factory_log.RUN_STARTED_ENTRY_VERSION
    assert upgraded["settings"] is None


def test_other_version_1_events_are_left_as_they_are() -> None:
    entry: dict[str, object] = {"version": 1, "kind": "event", "event": "session_started", "run": RUN}

    assert factory_log.upgrade_entry(entry) == entry


# --- What the page shows -------------------------------------------------------------


def test_the_page_shows_each_setting_now_with_the_constant_that_sets_it() -> None:
    page = factory_history.page_in_html([], {})

    assert "Settings" in page
    for constant in CONSTANTS_THE_OWNER_TUNES:
        assert constant in page
    assert "tools/factory/factory_runner.py" in page
    assert "tools/factory/factory_calibration.py" in page
    assert f"<td>{factory_settings.PERMISSION_MODE}</td>" in page
    assert "pull request" in page  # how a setting is changed


def test_the_page_shows_durations_in_words(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(factory_runner, "SESSION_IS_ASKED_TO_HAND_OFF_AFTER_SECONDS", 3 * 60 * 60)
    monkeypatch.setattr(factory_runner, "SECONDS_BETWEEN_PASSES", 90)

    page = factory_history.page_in_html([], {})

    assert "<td>3 h</td>" in page
    assert "<td>1 min 30 s</td>" in page


def test_a_past_run_shows_the_settings_it_ran_with_and_what_changed_since(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(factory_runner, "SECONDS_BETWEEN_PASSES", 60)
    recorded = factory_settings_view.settings_now()
    recorded["SECONDS_BETWEEN_PASSES"] = 120

    page = factory_history.page_in_html([run_started(settings=recorded)], {})
    run_section = page.split(f"Run started {factory_history.local_time_of(RUN)}")[1]

    assert "differ from now: Time between the loop&#x27;s passes: 2 min (now 1 min)." in run_section
    assert run_section.count("(now") == 1
    assert "<li>Time between the loop&#x27;s passes: 2 min</li>" in run_section


def test_a_past_run_with_the_settings_of_now_says_so() -> None:
    page = factory_history.page_in_html([run_started(settings=factory_settings_view.settings_now())], {})

    assert "This run started with the settings shown above." in page


def test_a_run_from_before_settings_were_recorded_says_so() -> None:
    entry = factory_log.upgrade_entry({"version": 1, "kind": "event", "event": "run_started", "run": RUN, "at": RUN})

    page = factory_history.page_in_html([entry], {})
    run_section = page.split(f"Run started {factory_history.local_time_of(RUN)}")[1]

    assert "did not record its settings" in run_section


def test_a_recorded_setting_that_no_longer_exists_still_shows_by_its_name() -> None:
    page = factory_history.page_in_html([run_started(settings={"A_SETTING_SINCE_REMOVED": 7})], {})

    assert "A_SETTING_SINCE_REMOVED: 7 (no longer a setting)" in page
