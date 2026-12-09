"""Tests for marking routing decisions on the factory's history page (goodall-cat).

The owner calibrates the router (ADR 0035) by marking its decisions. The
page lists every routing decision, least sure first, with the issue's own
text, and takes the owner's marks through a form. A mark is written by the
same code as `factory.py calibrate`, then Beads is pushed.

The page's content is made by functions over the log's entries and the
issues, so most tests call them directly. Saving is tested outside-in: a
form is posted to the real server, on a free port on 127.0.0.1, with the
stand-in `bd` on PATH (see `factory_workspace.py`).
"""

from __future__ import annotations

import html
import http.client
import re
import subprocess
import sys
import threading
import urllib.parse
from collections.abc import Iterator
from pathlib import Path

import pytest
from factory_workspace import FACTORY_COMMAND, REPOSITORY_ROOT, FactoryWorkspace, wait_for_the_servers_background_reads

sys.path.insert(0, str(FACTORY_COMMAND.parent))
import factory_history  # noqa: E402
import factory_marking  # noqa: E402
import factory_settings  # noqa: E402

# --- Making the log ---------------------------------------------------------------


def triage(issue_id: str, confidence: float, **fields: object) -> dict[str, object]:
    entry: dict[str, object] = {
        "version": 3,
        "kind": "triage",
        "issue_id": issue_id,
        "seat": "capture",
        "label": "ready-for-agent",
        "label_the_agent_chose": "ready-for-agent",
        "label_applied": True,
        "labels_before": [],
        "confidence": confidence,
        "reason": f"The router's reason for {issue_id}.",
        "model": "",
        "decided_at": "2026-12-07T09:00:00Z",
    }
    entry.update(fields)
    return entry


def issue(issue_id: str, **fields: object) -> dict[str, object]:
    found: dict[str, object] = {
        "id": issue_id,
        "title": f"The title of {issue_id}",
        "description": f"The description of {issue_id}.",
        "status": "open",
    }
    found.update(fields)
    return found


def twenty_decisions() -> list[dict[str, object]]:
    """Twenty routing decisions, decision n made with confidence (n + 70) / 100, so 1 is the least sure."""
    entries: list[dict[str, object]] = []
    for number in range(1, 21):
        entries.append(triage(f"goodall-{number:03d}", (number + 70) / 100))
    return entries


def issues_for(entries: list[dict[str, object]]) -> dict[str, dict[str, object]]:
    issues: dict[str, dict[str, object]] = {}
    for entry in entries:
        if entry.get("kind") == "triage":
            issue_id = str(entry["issue_id"])
            issues[issue_id] = issue(issue_id)
    return issues


def mark_entry(decision: int, **fields: object) -> dict[str, object]:
    entry: dict[str, object] = {
        "version": 2,
        "kind": "mark",
        "decision": decision,
        "mark": "agree",
        "seat_judgment": "right",
        "label_judgment": "right",
        "marked_at": "2026-12-07T12:00:00Z",
    }
    entry.update(fields)
    return entry


def numbers_on(page: str) -> list[int]:
    return [int(number) for number in re.findall(r'data-decision="(\d+)"', page)]


def page_for(entries: list[dict[str, object]], query: dict[str, str] | None = None) -> str:
    return factory_marking.page_in_html(entries, issues_for(entries), query or {})


def words_on(page: str) -> str:
    """The page's text as a person reads it, with HTML's escapes undone."""
    return html.unescape(page)


# --- The list ---------------------------------------------------------------------


def test_routing_decisions_are_listed_least_sure_first_and_verdicts_are_left_out() -> None:
    entries = [
        triage("goodall-aaa", 0.9),
        {"version": 2, "kind": "verdict", "pull_request": "https://example.com/1", "confidence": 0.1},
        triage("goodall-bbb", 0.5),
        triage("goodall-ccc", 0.7),
    ]

    page = page_for(entries)

    # The verdict is decision 2, as `calibrate` numbers them, and is not on this page.
    assert numbers_on(page) == [3, 4, 1]


def test_the_five_of_the_batch_that_is_due_are_marked_suggested() -> None:
    page = page_for(twenty_decisions())

    suggested = [int(number) for number in re.findall(r'data-decision="(\d+)" data-suggested="yes"', page)]
    assert suggested == [1, 2, 3, 4, 5]
    assert page.count("Suggested") >= 5


def test_a_decision_shows_the_issue_its_text_the_choice_how_sure_and_why() -> None:
    entries = [
        triage(
            "goodall-aaa", 0.62, seat="analysis", label="needs-human-hands", label_the_agent_chose="needs-human-hands"
        )
    ]
    issues = {
        "goodall-aaa": issue(
            "goodall-aaa",
            title="Fix <the> thing",
            description="What is wrong.",
            acceptance_criteria="It works.",
            notes="A note from yesterday.",
        )
    }

    page = factory_marking.page_in_html(entries, issues, {})

    assert "goodall-aaa" in page
    assert "Fix &lt;the&gt; thing" in page
    assert "What is wrong." in page
    assert "It works." in page
    assert "A note from yesterday." in page
    assert "0.62" in page
    assert "The router's reason for goodall-aaa." in words_on(page)


def test_an_issue_beads_cannot_show_still_lists_its_decision() -> None:
    page = factory_marking.page_in_html([triage("goodall-gone", 0.5)], {}, {})

    assert numbers_on(page) == [1]
    assert "Beads could not show this issue" in page


def test_a_ready_for_agent_the_router_replaced_for_low_confidence_is_said_in_words() -> None:
    entries = [triage("goodall-aaa", 0.7, label="needs-agent-triage", label_the_agent_chose="ready-for-agent")]

    page = words_on(page_for(entries))

    assert "The agent chose ready-for-agent" in page
    assert f"under the router's threshold of {factory_settings.CONFIDENCE_NEEDED_FOR_READY_FOR_AGENT}" in page


def test_a_label_a_person_gave_and_the_router_kept_is_said_in_words() -> None:
    entries = [triage("goodall-aaa", 0.9, label_applied=False)]

    page = page_for(entries)

    assert "kept the label a person gave" in page


@pytest.mark.parametrize(
    ("labels_before", "words"),
    [
        (["needs-agent-triage", "onboarding"], "Labels before routing: needs-agent-triage, onboarding"),
        ([], "Labels before routing: none"),
        (None, "Labels before routing: not recorded"),
    ],
)
def test_the_labels_the_issue_had_before_it_was_routed_are_shown(labels_before: object, words: str) -> None:
    entry = triage("goodall-aaa", 0.9)
    if labels_before is None:
        del entry["labels_before"]
        entry["version"] = 2  # written before the router recorded them
    else:
        entry["labels_before"] = labels_before

    assert words in page_for([entry])


def test_the_reason_box_says_the_log_is_public() -> None:
    page = page_for([triage("goodall-aaa", 0.9)])

    assert "public" in page


# --- The dropdowns -----------------------------------------------------------------


def options_of(page: str, name: str) -> list[str]:
    select = page.split(f'name="{name}"', 1)[1].split("</select>", 1)[0]
    return re.findall(r'<option value="([^"]+)"', select)


def selected_option(page: str, name: str) -> str:
    select = page.split(f'name="{name}"', 1)[1].split("</select>", 1)[0]
    found = re.search(r'<option value="([^"]+)" selected', select)
    assert found is not None
    return found.group(1)


def test_the_label_choices_are_the_triage_labels_in_the_triage_labels_doc() -> None:
    labels = factory_marking.triage_labels()

    doc = (REPOSITORY_ROOT / "docs" / "agents" / "triage-labels.md").read_text()
    for label in labels:
        assert f"| `{label}`" in doc
    assert "needs-human-factory-judgment" in labels
    for label in factory_settings.LABELS_THE_ROUTER_MAY_APPLY:
        assert label in labels
    assert "seat:foundations" not in labels


def test_each_decision_has_a_seat_and_a_label_dropdown_starting_on_what_the_router_chose() -> None:
    page = page_for([triage("goodall-aaa", 0.9, seat="analysis", label="needs-human-hands")])

    assert options_of(page, "seat-1") == factory_marking.seat_keys()
    assert options_of(page, "label-1") == factory_marking.triage_labels()
    assert selected_option(page, "seat-1") == "analysis"
    assert selected_option(page, "label-1") == "needs-human-hands"
    assert "router chose" in page
    assert 'name="charter-1"' in page


def test_a_retired_label_the_router_chose_is_still_a_choice() -> None:
    page = page_for([triage("goodall-aaa", 0.9, label="needs-triage")])

    assert selected_option(page, "label-1") == "needs-triage"


def test_a_mark_already_given_is_shown_with_when_and_a_changed_one_says_so() -> None:
    entries = [
        triage("goodall-aaa", 0.9),
        mark_entry(1, marked_at="2026-12-07T10:00:00Z"),
        mark_entry(
            1,
            mark="disagree",
            seat_judgment="wrong",
            label_judgment="right",
            right_seat="analysis",
            reason="It reads the record.",
            marked_at="2026-12-07T11:00:00Z",
        ),
    ]

    page = page_for(entries)

    assert "Marked disagree at 2026-12-07T11:00:00Z" in page
    assert "the right seat was analysis" in page
    assert "It reads the record." in page
    assert "It reads the record.." not in page
    assert "changed from agree (2026-12-07T10:00:00Z)" in page
    # The dropdown starts on the mark given, so saving it again keeps the same mark.
    assert selected_option(page, "seat-1") == "analysis"


# --- Filters -------------------------------------------------------------------------


def test_the_filters_narrow_the_list() -> None:
    entries = twenty_decisions()
    entries[5] = triage("goodall-006", 0.76, seat="analysis")
    entries[6] = triage("goodall-007", 0.77, label="needs-agent-triage", label_the_agent_chose="ready-for-agent")
    entries.append(mark_entry(1))

    # Decision 1 is marked, so four of the five are still due.
    assert numbers_on(page_for(entries, {"show": "due"})) == [2, 3, 4, 5]
    assert numbers_on(page_for(entries, {"show": "replaced"})) == [7]
    assert numbers_on(page_for(entries, {"seat": "analysis"})) == [6]
    assert numbers_on(page_for(entries, {"label": "needs-agent-triage"})) == [7]
    assert 1 not in numbers_on(page_for(entries, {"show": "unmarked"}))
    assert len(numbers_on(page_for(entries, {"show": "unmarked"}))) == 19


# --- The summary ----------------------------------------------------------------------


def test_the_summary_counts_the_marks_and_groups_the_disagreements_by_seat() -> None:
    entries = [
        triage("goodall-aaa", 0.9, seat="capture"),
        triage("goodall-bbb", 0.9, seat="capture"),
        triage("goodall-ccc", 0.9, seat="capture"),
        triage("goodall-ddd", 0.9, seat="outreach"),
        triage("goodall-eee", 0.9),
        mark_entry(1),
        mark_entry(2, mark="disagree", seat_judgment="wrong", label_judgment="right", right_seat="analysis"),
        mark_entry(3, mark="disagree", seat_judgment="wrong", label_judgment="right", right_seat="analysis"),
        mark_entry(4, mark="disagree", seat_judgment="right", label_judgment="wrong", right_label="needs-human-hands"),
    ]

    summary = factory_marking.summary_of(factory_marking.rows_for(entries, {}))

    assert summary.marked == 4
    assert summary.agreed == 1
    assert summary.disagreements_by_seat == {("capture", "analysis"): 2, ("outreach", "outreach"): 1}
    page = page_for(entries)
    assert "4 of 5 routing decisions are marked" in page
    assert "25% agreed" in page


# --- Saving: outside-in, through the server ---------------------------------------


@pytest.fixture
def workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> FactoryWorkspace:
    """A workspace whose stand-in `bd` this test process uses too, for the server it runs."""
    workspace = FactoryWorkspace(tmp_path)
    for name, value in workspace.environment().items():
        monkeypatch.setenv(name, value)
    return workspace


@pytest.fixture
def server(workspace: FactoryWorkspace) -> Iterator[object]:
    running = factory_history.make_factory_server(0)
    thread = threading.Thread(target=running.serve_forever, daemon=True)
    thread.start()
    yield running
    running.shutdown()
    running.server_close()
    wait_for_the_servers_background_reads()


def add_decisions(workspace: FactoryWorkspace, count: int) -> None:
    for number in range(1, count + 1):
        issue_id = f"goodall-{number:03d}"
        workspace.add_issue(issue_id, assignee="capture", labels=["ready-for-agent"])
        workspace.add_log_entry(**triage(issue_id, 0.5 + number / 100))


def post(server: object, fields: dict[str, str], origin: str | None = "own") -> tuple[int, str]:
    port = server.server_address[1]  # type: ignore[attr-defined]
    headers = {"Content-Type": "application/x-www-form-urlencoded"}
    if origin == "own":
        headers["Origin"] = f"http://127.0.0.1:{port}"
    elif origin is not None:
        headers["Origin"] = origin
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
    connection.request("POST", "/marks", body=urllib.parse.urlencode(fields), headers=headers)
    response = connection.getresponse()
    body = response.read().decode()
    connection.close()
    return response.status, body


def get(server: object, path: str) -> tuple[int, str]:
    port = server.server_address[1]  # type: ignore[attr-defined]
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
    connection.request("GET", path)
    response = connection.getresponse()
    body = response.read().decode()
    connection.close()
    return response.status, body


def marks_in_the_log(workspace: FactoryWorkspace) -> list[dict[str, object]]:
    return [entry for entry in workspace.log_entries() if entry.get("kind") == "mark"]


def untouched(number: int) -> dict[str, str]:
    """The fields the page sends for a decision the owner left as the router chose."""
    return {f"seat-{number}": "capture", f"label-{number}": "ready-for-agent", f"reason-{number}": ""}


def test_the_marks_page_is_served_and_linked_from_the_history_page(workspace: FactoryWorkspace, server: object) -> None:
    add_decisions(workspace, 2)

    status, page = get(server, "/marks")
    _status, history = get(server, "/")

    assert status == 200
    assert numbers_on(page) == [1, 2]
    assert "The title of goodall-001" in page
    assert 'href="/marks"' in history


def test_one_save_keeps_an_agreement_and_a_disagreement_and_pushes_beads(
    workspace: FactoryWorkspace, server: object
) -> None:
    add_decisions(workspace, 3)
    fields = untouched(1) | untouched(2) | untouched(3)
    fields |= {"include-1": "on", "include-2": "on", "save": "all"}
    fields |= {"label-2": "needs-human-hands", "reason-2": "Only a person can sign in."}

    status, page = post(server, fields)

    assert status == 200
    first, second = marks_in_the_log(workspace)
    assert (first["decision"], first["mark"], first["seat_judgment"], first["label_judgment"]) == (
        1,
        "agree",
        "right",
        "right",
    )
    assert (second["decision"], second["mark"], second["seat_judgment"], second["label_judgment"]) == (
        2,
        "disagree",
        "right",
        "wrong",
    )
    assert second["right_label"] == "needs-human-hands"
    assert "right_seat" not in second
    assert second["reason"] == "Only a person can sign in."
    assert workspace.pushes() == 1
    assert "Kept marks on decisions 1 and 2" in page
    assert "pushed" in page


def test_a_save_for_one_decision_keeps_only_that_one(workspace: FactoryWorkspace, server: object) -> None:
    add_decisions(workspace, 2)
    fields = untouched(1) | untouched(2) | {"include-1": "on", "include-2": "on", "save": "2"}
    fields["seat-2"] = "analysis"

    post(server, fields)

    (only,) = marks_in_the_log(workspace)
    assert only["decision"] == 2
    assert only["seat_judgment"] == "wrong"
    assert only["right_seat"] == "analysis"


def test_the_charter_choice_is_kept_as_a_charter_mark(workspace: FactoryWorkspace, server: object) -> None:
    add_decisions(workspace, 1)
    fields = untouched(1) | {"seat-1": "analysis", "charter-1": "on", "save": "1"}

    post(server, fields)

    (only,) = marks_in_the_log(workspace)
    assert only["mark"] == "charter"
    assert only["seat_judgment"] == "charter"
    assert only["right_seat"] == "analysis"


def test_marking_does_not_move_the_issue(workspace: FactoryWorkspace, server: object) -> None:
    add_decisions(workspace, 1)
    fields = untouched(1) | {"seat-1": "analysis", "label-1": "needs-human-hands", "save": "1"}

    post(server, fields)

    assert workspace.issue("goodall-001")["assignee"] == "capture"
    assert workspace.labels("goodall-001") == ["ready-for-agent"]


def test_a_save_that_fails_says_so_keeps_what_was_typed_and_says_what_to_do(
    workspace: FactoryWorkspace, server: object
) -> None:
    add_decisions(workspace, 1)
    workspace.make_bd_fail()
    fields = untouched(1) | {"label-1": "needs-human-hands", "reason-1": "Typed with care.", "save": "1"}

    status, page = post(server, fields)

    assert status == 200
    assert "Nothing was kept" in page
    assert "bd doctor" in page


def test_a_failed_push_says_the_marks_are_kept_but_not_backed_up(workspace: FactoryWorkspace, server: object) -> None:
    add_decisions(workspace, 1)
    workspace.make_push_fail()

    _status, page = post(server, untouched(1) | {"save": "1"})

    assert len(marks_in_the_log(workspace)) == 1
    assert "Kept marks on decision 1" in page
    assert "bd dolt push" in page


def test_a_seat_that_does_not_exist_is_refused_and_nothing_is_kept(workspace: FactoryWorkspace, server: object) -> None:
    add_decisions(workspace, 1)

    _status, page = post(server, untouched(1) | {"seat-1": "nobody", "save": "1"})

    assert marks_in_the_log(workspace) == []
    assert "Nothing was kept" in page


def test_a_save_with_nothing_chosen_says_so(workspace: FactoryWorkspace, server: object) -> None:
    add_decisions(workspace, 1)

    _status, page = post(server, untouched(1) | {"save": "all"})

    assert marks_in_the_log(workspace) == []
    assert "No decision was chosen to save" in page


def test_a_post_from_another_page_is_refused(workspace: FactoryWorkspace, server: object) -> None:
    add_decisions(workspace, 1)

    assert post(server, untouched(1) | {"save": "1"}, origin="http://evil.example")[0] == 403
    assert post(server, untouched(1) | {"save": "1"}, origin=None)[0] == 403
    assert marks_in_the_log(workspace) == []


def test_view_serves_the_marks_page(tmp_path: Path) -> None:
    workspace = FactoryWorkspace(tmp_path)
    workspace.add_issue("goodall-001", title="Route me")
    workspace.add_log_entry(**triage("goodall-001", 0.5))
    process = subprocess.Popen(
        [sys.executable, str(FACTORY_COMMAND), "view"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        cwd=tmp_path,
        env=workspace.environment(),
    )
    try:
        assert process.stdout is not None
        first_line = process.stdout.readline()
        address = first_line.split("is at ")[1].split(" ")[0]
        port = int(address.rsplit(":", 1)[1].rstrip("/"))
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
        connection.request("GET", "/marks")
        body = connection.getresponse().read().decode()
    finally:
        process.terminate()
        process.wait(timeout=10)

    assert "Route me" in body


# --- What a review found (the partner's review on 2026-12-07) ----------------------------


def test_the_first_button_in_the_form_saves_the_ticked_decisions() -> None:
    """Enter in a reason box presses the form's first button, which must not be one decision's own save."""
    page = page_for([triage("goodall-aaa", 0.5), triage("goodall-bbb", 0.6)])

    form = page.split('<form method="post"', 1)[1]
    first_button = re.search(r'<button type="submit" name="save" value="([^"]+)"', form)
    assert first_button is not None
    assert first_button.group(1) == "all"


def test_the_threshold_shown_is_the_one_the_decision_was_made_under() -> None:
    entries = [
        triage(
            "goodall-aaa",
            0.85,
            label="needs-agent-triage",
            label_the_agent_chose="ready-for-agent",
            confidence_needed=0.9,
        )
    ]

    assert "under the router's threshold of 0.9" in words_on(page_for(entries))


def test_the_router_records_its_threshold_with_each_decision(tmp_path: Path) -> None:
    workspace = FactoryWorkspace(tmp_path)
    workspace.add_issue("goodall-aaa")
    workspace.answer(
        "goodall-aaa", {"seat": "capture", "label": "ready-for-agent", "confidence": 0.9, "reason": "Why."}
    )

    workspace.factory("route")

    (entry,) = workspace.log_entries()
    assert entry["confidence_needed"] == factory_settings.CONFIDENCE_NEEDED_FOR_READY_FOR_AGENT


def test_a_save_of_one_decision_keeps_the_unsaved_choices_on_the_others(
    workspace: FactoryWorkspace, server: object
) -> None:
    add_decisions(workspace, 2)
    fields = untouched(1) | untouched(2) | {"seat-2": "analysis", "include-2": "on", "save": "1"}

    _status, page = post(server, fields)

    assert selected_option(page, "seat-2") == "analysis"


def test_saving_a_bare_disagreement_again_keeps_it_a_disagreement(workspace: FactoryWorkspace, server: object) -> None:
    add_decisions(workspace, 1)
    workspace.add_log_entry(**mark_entry(1, mark="disagree", seat_judgment="", label_judgment=""))

    post(server, untouched(1) | {"reason-1": "Now with a reason.", "save": "1"})

    latest = marks_in_the_log(workspace)[-1]
    assert latest["mark"] == "disagree"
    assert latest["reason"] == "Now with a reason."


def test_a_label_an_earlier_mark_gave_can_be_saved_again(workspace: FactoryWorkspace, server: object) -> None:
    add_decisions(workspace, 1)
    workspace.add_log_entry(
        **mark_entry(1, mark="disagree", seat_judgment="right", label_judgment="wrong", right_label="needs-design")
    )

    _status, page = post(server, untouched(1) | {"label-1": "needs-design", "reason-1": "Changed.", "save": "1"})

    assert "Kept marks on decision 1" in page
    assert marks_in_the_log(workspace)[-1]["right_label"] == "needs-design"


def test_a_charter_mark_saved_again_keeps_its_charter_issue(workspace: FactoryWorkspace, server: object) -> None:
    add_decisions(workspace, 1)
    workspace.add_log_entry(
        **mark_entry(
            1,
            mark="charter",
            seat_judgment="charter",
            label_judgment="right",
            right_seat="analysis",
            charter_issue="goodall-xyz",
        )
    )

    post(server, untouched(1) | {"seat-1": "analysis", "charter-1": "on", "reason-1": "Changed.", "save": "1"})

    assert marks_in_the_log(workspace)[-1]["charter_issue"] == "goodall-xyz"


def test_saving_a_mark_exactly_as_it_was_writes_nothing_new(workspace: FactoryWorkspace, server: object) -> None:
    add_decisions(workspace, 1)
    workspace.add_log_entry(**mark_entry(1))

    _status, page = post(server, untouched(1) | {"save": "1"})

    assert len(marks_in_the_log(workspace)) == 1
    assert "already marked so" in page


def test_the_page_may_not_be_shown_inside_another_page(workspace: FactoryWorkspace, server: object) -> None:
    port = server.server_address[1]  # type: ignore[attr-defined]
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
    connection.request("GET", "/marks")
    response = connection.getresponse()
    response.read()
    connection.close()

    assert response.getheader("X-Frame-Options") == "DENY"
    assert "frame-ancestors 'none'" in str(response.getheader("Content-Security-Policy"))


def test_a_choice_carried_back_after_a_failed_save_still_shows_as_changed() -> None:
    entries = [triage("goodall-aaa", 0.9)]
    submitted = {"seat-1": "analysis", "label-1": "ready-for-agent", "reason-1": ""}

    page = factory_marking.page_in_html(entries, issues_for(entries), {}, ("Nothing was kept.", False), submitted)

    assert selected_option(page, "seat-1") == "analysis"
    assert 'name="seat-1" data-start="capture"' in page
