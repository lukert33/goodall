"""Tests of the person's own activity on the history path, from the page's data to the export (goodall-cw4m.2).

The page is given the activity inside work blocks that `goodall export
metadata --activity` would hold, the answers file says whether it goes, and
the export holds the same figures the page showed.
"""

# ruff: noqa: F811, F401
# (`history` and `no_real_waiting` are fixtures of test_history_share the tests use by importing them.)

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from test_history_share import (
    CODE,
    NOW,
    BrowserThatSaves,
    history,
    history_answers_text,
    no_real_waiting,
    read,
    run_onboard,
)

from claude_code_history import SyntheticHistory
from goodall.capture import records
from goodall.core import exit_codes
from goodall.surfaces import history_share
from goodall.surfaces.history_share import HistoryAnswers
from work_block_account import make_account

AW_HOSTNAME = "synthetic-mac"
PRIVATE_TITLE = "SYNTHETIC private window title"
PRIVATE_APPLICATION = "Synthetic Unlisted App"
ACTIVITY_DAY = "2026-12-01"


def aw_event(event_id: int, at: str, seconds: float, data: dict[str, object]) -> dict[str, object]:
    return {"id": event_id, "timestamp": at, "duration": seconds, "data": data}


def set_up_activity(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Goodall set up on this Mac, with one work block on 1 December, 09:00 to 10:00 UTC, and what ActivityWatch saw.

    Inside it: Terminal for 25 minutes, an application goodall has no name
    for for 20 (5 of them away), and Safari from 09:50, cut at 10:00.
    """
    account = make_account(tmp_path, monkeypatch)
    machine = records.MachineFacts("synthetic-mac", "26.1", "0.0.1", None)
    record = records.build_work_block_record(
        "ada-lovelace",
        "research",
        datetime(2026, 12, 1, 9, 0, tzinfo=UTC),
        machine,
        ended_at=datetime(2026, 12, 1, 10, 0, tzinfo=UTC),
        end_state="clean",
        suffix="0a1b2c3d",
    )
    record_file = account.record_repo / records.relative_path_for(record)
    record_file.parent.mkdir(parents=True, exist_ok=True)
    record_file.write_text(records.render_record(record), encoding="utf-8")
    window_events: list[object] = [
        aw_event(1, "2026-12-01T09:00:00+00:00", 1500, {"app": "Terminal", "title": PRIVATE_TITLE}),
        aw_event(2, "2026-12-01T09:30:00+00:00", 1200, {"app": PRIVATE_APPLICATION, "title": PRIVATE_TITLE}),
        aw_event(3, "2026-12-01T09:50:00+00:00", 1200, {"app": "Safari", "title": PRIVATE_TITLE}),
    ]
    afk_events: list[object] = [
        aw_event(1, "2026-12-01T09:00:00+00:00", 2400, {"status": "not-afk"}),
        aw_event(2, "2026-12-01T09:40:00+00:00", 300, {"status": "afk"}),
    ]
    copy_folder = account.log_directory / "activitywatch" / "20261201T100500.000000Z"
    (copy_folder / "events").mkdir(parents=True)
    buckets = {
        f"aw-watcher-window_{AW_HOSTNAME}": ("currentwindow", window_events),
        f"aw-watcher-afk_{AW_HOSTNAME}": ("afkstatus", afk_events),
    }
    listed: dict[str, object] = {}
    for bucket_id, (bucket_type, events) in buckets.items():
        listed[bucket_id] = {"id": bucket_id, "type": bucket_type, "hostname": AW_HOSTNAME}
        (copy_folder / "events" / f"{bucket_id}.json").write_text(json.dumps(events), encoding="utf-8")
    (copy_folder / "buckets.json").write_text(json.dumps(listed), encoding="utf-8")


def test_the_page_is_given_the_days_totals_and_the_lane_and_never_a_title_or_an_unlisted_name(
    history: SyntheticHistory, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    set_up_activity(tmp_path, monkeypatch)
    monkeypatch.setenv("TZ", "UTC")

    page_history: Any = history_share.history_for_page(history_runner(), NOW)

    activity = page_history["activity"]
    assert activity["days"] == [
        {
            "day": ACTIVITY_DAY,
            "applications": {"Terminal": 1500, "other_application": 900, "Safari": 600},
            "away_seconds": 300,
        }
    ]
    assert {"day": ACTIVITY_DAY, "from": 32400, "to": 33900, "kind": "application_focus"} in activity["spans"]
    assert {"day": ACTIVITY_DAY, "from": 34800, "to": 35100, "kind": "away_from_keyboard"} in activity["spans"]
    assert PRIVATE_TITLE not in json.dumps(page_history)
    assert PRIVATE_APPLICATION not in json.dumps(page_history)


def history_runner() -> Any:
    from goodall.core.runner import RealRunner

    return RealRunner()


def test_a_mac_goodall_was_never_set_up_on_has_no_activity_for_the_page(
    history: SyntheticHistory, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("GOODALL_CONFIG_DIR", str(tmp_path / "nothing-here"))

    page_history: Any = history_share.history_for_page(history_runner(), NOW)

    assert page_history["activity"] is None


def test_a_set_up_mac_with_no_activitywatch_copy_has_no_activity_for_the_page(
    history: SyntheticHistory, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    make_account(tmp_path, monkeypatch)

    page_history: Any = history_share.history_for_page(history_runner(), NOW)

    assert page_history["activity"] is None


def answers_with(activity_lines: str) -> str:
    return history_answers_text(folders=["/Users/example/code/garden"]) + activity_lines


def test_the_answers_file_says_the_activity_goes_or_is_left_out(tmp_path: Path) -> None:
    included = read(tmp_path, answers_with("\n[activity]\ninclude = true\n"))
    left_out = read(tmp_path, answers_with("\n[activity]\ninclude = false\n"))
    an_older_page = read(tmp_path, answers_with(""))

    assert isinstance(included, HistoryAnswers) and included.include_activity is True
    assert isinstance(left_out, HistoryAnswers) and left_out.include_activity is False
    assert isinstance(an_older_page, HistoryAnswers) and an_older_page.include_activity is False


def test_an_activity_answer_that_is_not_true_or_false_is_refused_naming_the_place(tmp_path: Path) -> None:
    refused = read(tmp_path, answers_with('\n[activity]\ninclude = "yes"\n'))

    assert isinstance(refused, list)
    shown = " ".join(failure.what_happened + failure.why + failure.what_to_do_next for failure in refused)
    assert "[activity] include must be true or false" in shown


def export_with(
    history: SyntheticHistory, activity_lines: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> dict[str, Any]:
    set_up_activity(tmp_path, monkeypatch)
    repository = str(history.sessions["main_checkout"].cwd)
    text = history_answers_text(folders=[repository]) + activity_lines
    browser = BrowserThatSaves(lambda code: text.replace(CODE, code), history.home / "Downloads")

    exit_code, _output, errors = run_onboard(browser)

    assert exit_code == exit_codes.SUCCESS, errors
    folder = history.home / "goodall-exports" / "the-agent-deleted-the-staging-database_2026-11-28_to_2026-12-08"
    document: dict[str, Any] = json.loads((folder / "timeline.json").read_text())
    return document


def test_a_wizard_answer_to_include_the_activity_makes_an_export_that_holds_the_figures_the_page_showed(
    history: SyntheticHistory, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TZ", "UTC")
    document = export_with(history, "\n[activity]\ninclude = true\n", tmp_path, monkeypatch)

    day = document["activity"]["days"][0]
    assert day["day"] == ACTIVITY_DAY
    assert day["applications"] == [
        {"application": "Terminal", "seconds": 1500},
        {"application": "other_application", "seconds": 900},
        {"application": "Safari", "seconds": 600},
    ]
    assert day["away_from_keyboard_seconds"] == 300
    assert document["activity"]["covers"] == "work_blocks_only"
    assert PRIVATE_TITLE not in json.dumps(document)


@pytest.mark.parametrize("lines", ["\n[activity]\ninclude = false\n", ""])
def test_the_export_holds_no_activity_when_it_is_left_out_or_never_asked_for(
    history: SyntheticHistory, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, lines: str
) -> None:
    document = export_with(history, lines, tmp_path, monkeypatch)

    assert "activity" not in document
