"""Tests for the one list of what waits on the owner: `python3 tools/factory.py waiting` (goodall-5t1).

On 2026-12-07 a parked issue, a skipped seat and a draft pull request other
work stood on all waited on the owner at once, and the owner found them by
reading pull requests. These tests hold that each kind appears in one list
with the step to take, and that a pass tells the owner of a new item once.

These are outside-in tests: each one runs `python3 tools/factory.py` as a
separate process, against stand-ins for Beads, GitHub, tmux and `osascript`
(see `factory_workspace.py`).
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from factory_workspace import FactoryWorkspace

URL = "https://github.com/example/goodall/pull/"


@pytest.fixture
def workspace(tmp_path: Path) -> FactoryWorkspace:
    workspace = FactoryWorkspace(tmp_path)
    workspace.install_tmux()
    workspace.make_repository()
    return workspace


def waiting(workspace: FactoryWorkspace) -> list[dict[str, str]]:
    result = workspace.factory("waiting", "--json")
    assert result.returncode == 0, result.stderr
    found: list[dict[str, str]] = json.loads(result.stdout)["waiting"]
    return found


def item_about(items: list[dict[str, str]], piece_of_text: str) -> dict[str, str]:
    for item in items:
        if piece_of_text in item["what"]:
            return item
    raise AssertionError(f"Nothing waiting mentions {piece_of_text!r}: {items}")


def skip_a_seat(workspace: FactoryWorkspace, seat_key: str) -> None:
    workspace.add_seat_comment(
        seat_key, "[seat] no-handoff session=s1 at=2020-01-01T00:00:00Z how=ended\nEnded without a note."
    )


def a_pull_request_the_seats_sent_to_the_owner(workspace: FactoryWorkspace, number: int) -> None:
    workspace.add_issue("goodall-rrr", assignee="capture", status="in_progress", external_ref=f"{URL}{number}")
    workspace.add_pull_request(number, files=["src/goodall/capture/hook.py"])
    workspace.add_log_entry(
        kind="merge_outcome", pull_request=f"{URL}{number}", issue_id="goodall-rrr", outcome="to_owner",
        reasons=["The analysis seat said no: it changes what goodall copies."], decided_at="2026-12-07T10:00:00Z",
    )  # fmt: skip


def test_a_parked_issue_a_skipped_seat_and_a_pull_request_for_the_owner_are_listed_with_the_next_step(
    workspace: FactoryWorkspace,
) -> None:
    workspace.add_issue("goodall-ppp", title="A stuck issue", labels=["parked", "needs-human-input"])
    skip_a_seat(workspace, "capture")
    a_pull_request_the_seats_sent_to_the_owner(workspace, 7)

    items = waiting(workspace)

    parked = item_about(items, "goodall-ppp")
    assert "A stuck issue" in parked["what"]
    assert "parked" in parked["what"]
    assert "bd show goodall-ppp" in parked["next_step"]
    skipped = item_about(items, "capture")
    assert skipped["next_step"] == "python3 tools/factory.py looked capture"
    pull_request = item_about(items, f"{URL}7")
    assert "it changes what goodall copies" in pull_request["what"]
    assert "gh pr view 7" in pull_request["next_step"]
    # A parked issue is listed once, though it carries needs-human-input too.
    assert len(items) == 3


@pytest.mark.parametrize("label", ["needs-human-input", "needs-human-factory-judgment"])
def test_an_issue_that_asks_for_the_owner_is_listed(workspace: FactoryWorkspace, label: str) -> None:
    workspace.add_issue("goodall-qqq", title="Which port", labels=[label])
    workspace.add_issue("goodall-sss", title="Done already", labels=[label], status="closed")

    items = waiting(workspace)

    asked = item_about(items, "goodall-qqq")
    assert label in asked["what"]
    assert "bd show goodall-qqq" in asked["next_step"]
    assert len(items) == 1


def test_a_pull_request_that_always_waits_for_the_owner_is_listed(workspace: FactoryWorkspace) -> None:
    workspace.add_pull_request(8, files=["AGENTS.md"])
    workspace.add_log_entry(
        kind="merge_outcome", pull_request=f"{URL}8", issue_id="goodall-rrr", outcome="waits_for_owner",
        reasons=["It changes AGENTS.md, which always waits for the owner."], decided_at="2026-12-07T10:00:00Z",
    )  # fmt: skip

    assert "AGENTS.md" in item_about(waiting(workspace), f"{URL}8")["what"]


def test_a_merged_pull_request_is_not_listed(workspace: FactoryWorkspace) -> None:
    a_pull_request_the_seats_sent_to_the_owner(workspace, 7)
    workspace.add_pull_request(7, files=[], state="MERGED")

    assert waiting(workspace) == []


def test_the_latest_outcome_for_a_pull_request_is_the_one_that_counts(workspace: FactoryWorkspace) -> None:
    a_pull_request_the_seats_sent_to_the_owner(workspace, 7)
    workspace.add_log_entry(
        kind="merge_outcome", pull_request=f"{URL}7", issue_id="goodall-rrr", outcome="would_merge",
        reasons=[], decided_at="2026-12-07T11:00:00Z",
    )  # fmt: skip

    assert waiting(workspace) == []


def test_a_pull_request_others_are_stacked_on_is_listed(workspace: FactoryWorkspace) -> None:
    workspace.add_pull_request(9, files=[], headRefName="claude/adrs", baseRefName="main")
    workspace.add_pull_request(10, files=[], headRefName="claude/uses-adrs", baseRefName="claude/adrs")

    items = waiting(workspace)

    stacked_on = item_about(items, f"{URL}9")
    assert f"{URL}10" in stacked_on["what"]
    assert len(items) == 1


def test_a_draft_pull_request_another_cites_is_listed(workspace: FactoryWorkspace) -> None:
    workspace.add_pull_request(11, files=[], isDraft=True, headRefName="claude/adrs", baseRefName="main")
    workspace.add_pull_request(12, files=[], headRefName="claude/other", baseRefName="main")
    workspace.add_pull_request_comment(
        12, f"**Verdict from the analysis seat, as a reviewer: no**\n\nIt rests on ADR 0037 in {URL}11.", "2026"
    )

    items = waiting(workspace)

    cited = item_about(items, f"{URL}11")
    assert "draft" in cited["what"]
    assert f"{URL}12" in cited["what"]


def test_nothing_waiting_is_said_plainly(workspace: FactoryWorkspace) -> None:
    result = workspace.factory("waiting")

    assert result.returncode == 0, result.stderr
    assert "Nothing waits on you." in result.stdout


def test_the_list_in_words_gives_each_step(workspace: FactoryWorkspace) -> None:
    skip_a_seat(workspace, "capture")

    result = workspace.factory("waiting")

    assert "python3 tools/factory.py looked capture" in result.stdout


def test_a_pass_tells_the_owner_of_a_new_item_once(workspace: FactoryWorkspace) -> None:
    skip_a_seat(workspace, "capture")

    first = workspace.factory("tick")
    workspace.factory("tick")

    assert first.returncode == 0, first.stderr
    (notification,) = workspace.notifications()
    assert any("capture" in argument for argument in notification)
    assert "waits on you" in first.stdout


def test_a_pass_tells_the_owner_only_of_what_is_new(workspace: FactoryWorkspace) -> None:
    skip_a_seat(workspace, "capture")
    workspace.factory("tick")
    workspace.add_issue("goodall-qqq", title="Which port", labels=["needs-human-input"])

    workspace.factory("tick")

    first, second = workspace.notifications()
    assert any("goodall-qqq" in argument for argument in second)
    assert not any("capture" in argument for argument in second)


def test_an_item_that_comes_back_is_told_again(workspace: FactoryWorkspace) -> None:
    workspace.add_issue("goodall-qqq", title="Which port", labels=["needs-human-input"])
    workspace.factory("tick")
    workspace.update_issue("goodall-qqq", labels=[])
    workspace.factory("tick")
    workspace.update_issue("goodall-qqq", labels=["needs-human-input"])

    workspace.factory("tick")

    assert len(workspace.notifications()) == 2


def test_a_pass_with_nothing_waiting_tells_nobody(workspace: FactoryWorkspace) -> None:
    workspace.factory("tick")

    assert workspace.notifications() == []


def test_a_notification_that_fails_is_reported_with_the_reason_osascript_gave(workspace: FactoryWorkspace) -> None:
    skip_a_seat(workspace, "capture")
    workspace.extra_environment["FAKE_OSASCRIPT_COMPLAINT"] = "execution error: Not authorized (-1743)"

    result = workspace.factory("tick")

    assert result.returncode == 0, result.stderr
    assert "Not authorized (-1743)" in result.stdout
    assert "no osascript here" not in result.stdout
    assert "waits on you" in result.stdout
