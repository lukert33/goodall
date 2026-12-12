"""Tests for the factory's merge review in its shadow period: `review` and `verdict` (ADR 0035).

Under the merge rule a pull request may merge without the owner when the
author's seat and two other seats agree. In the shadow period the seats
only record what they would have decided: each posts a verdict on the pull
request and to the calibration log, and nothing merges. These tests hold
the script around the seats' judgment: who is asked, what a verdict must
hold, and what the three verdicts together come to.

These are outside-in tests: each one runs `python3 tools/factory.py` as a
separate process. Beads and GitHub are stand-ins (see `factory_workspace.py`).
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from factory_workspace import FactoryWorkspace

PULL_REQUEST = "https://github.com/example/goodall/pull/7"
OTHER_SEATS = ["analysis", "attribution-and-export", "factory", "foundations", "outreach", "setup-and-surfaces"]


@pytest.fixture
def workspace(tmp_path: Path) -> FactoryWorkspace:
    workspace = FactoryWorkspace(tmp_path)
    workspace.install_gh()
    workspace.make_repository()
    workspace.add_issue("goodall-aaa", assignee="capture", status="in_progress", external_ref=PULL_REQUEST)
    workspace.add_pull_request(7, files=["src/goodall/capture/hook.py", "tests/capture/test_hook.py"])
    return workspace


def review_issues(workspace: FactoryWorkspace) -> list[dict[str, object]]:
    """The review requests the factory has filed, in the order it filed them."""
    found: list[dict[str, object]] = []
    for issue in workspace.state()["issues"].values():
        assert isinstance(issue, dict)
        if "review" in (issue.get("labels") or []):
            found.append(issue)
    return found


def reviewers(workspace: FactoryWorkspace) -> list[str]:
    return [str(issue["assignee"]) for issue in review_issues(workspace)]


def write_verdict(workspace: FactoryWorkspace, **changes: object) -> str:
    """Write a verdict file: a yes, held with high confidence, unless a test changes it."""
    verdict: dict[str, object] = {
        "verdict": "yes",
        "confidence": 0.9,
        "reason": "It does what the issue asks, with a test for each case.",
        "assumptions": [{"assumption": "The hook is the only caller.", "confidence": 0.95}],
    }
    verdict.update(changes)
    verdict_file = workspace.base_directory / "verdict.json"
    verdict_file.write_text(json.dumps(verdict))
    return str(verdict_file)


def give_all_three_verdicts(workspace: FactoryWorkspace, **last_verdict_changes: object) -> None:
    """The author's verdict, then the two reviewers'. The last reviewer's verdict may be changed."""
    workspace.factory("verdict", "7", "--seat", "capture", "--file", write_verdict(workspace))
    first, second = reviewers(workspace)
    workspace.factory("verdict", "7", "--seat", first, "--file", write_verdict(workspace))
    result = workspace.factory(
        "verdict", "7", "--seat", second, "--file", write_verdict(workspace, **last_verdict_changes)
    )
    assert result.returncode == 0, result.stderr


def outcomes(workspace: FactoryWorkspace) -> list[dict[str, object]]:
    return [entry for entry in workspace.log_entries() if entry["kind"] == "merge_outcome"]


# --- Asking for the reviews -----------------------------------------------------


def test_review_asks_two_other_seats_at_the_top_of_their_queues(workspace: FactoryWorkspace) -> None:
    result = workspace.factory("review", "7")

    assert result.returncode == 0, result.stderr
    first, second = review_issues(workspace)
    for issue in [first, second]:
        assert issue["assignee"] in OTHER_SEATS
        assert issue["priority"] == 0
        assert issue["status"] == "open"
        assert sorted(workspace.labels(str(issue["id"]))) == ["ready-for-agent", "review"]
        assert PULL_REQUEST in str(issue["description"])
        assert "goodall-aaa" in str(issue["description"])
    assert first["assignee"] != second["assignee"]
    assert str(first["assignee"]) in result.stdout
    assert str(second["assignee"]) in result.stdout


def test_the_first_reviewer_is_charged_with_finding_the_reason_to_say_no(workspace: FactoryWorkspace) -> None:
    workspace.factory("review", "7")

    first, second = review_issues(workspace)
    assert workspace.metadata(str(first["id"]))["factory_review_role"] == "challenger"
    assert workspace.metadata(str(second["id"]))["factory_review_role"] == "reviewer"
    assert "find the reason to say no" in str(first["description"])
    assert "find the reason to say no" not in str(second["description"])


def test_a_reviewer_is_given_the_issue_and_the_diff_and_not_the_authors_argument(workspace: FactoryWorkspace) -> None:
    workspace.factory("review", "7")

    description = str(review_issues(workspace)[0]["description"])
    assert "bd show goodall-aaa" in description
    assert "gh pr diff 7" in description
    assert "Do not read the pull request's description" in description
    assert "python3 tools/factory.py verdict 7" in description


def test_review_asks_the_seats_whose_directories_the_diff_touches_most(workspace: FactoryWorkspace) -> None:
    workspace.add_pull_request(
        7,
        files=[
            "src/goodall/capture/hook.py",
            "src/goodall/export/scout_export.py",
            "tests/export/test_scout_export.py",
            "src/goodall/setup/doctor.py",
        ],
    )

    workspace.factory("review", "7")

    assert reviewers(workspace) == ["attribution-and-export", "setup-and-surfaces"]


def test_review_then_asks_the_seats_with_the_shortest_queues(workspace: FactoryWorkspace) -> None:
    workspace.add_issue("goodall-busy-1", assignee="analysis", labels=["ready-for-agent"])
    workspace.add_issue("goodall-busy-2", assignee="attribution-and-export", labels=["ready-for-agent"])

    workspace.factory("review", "7")

    assert reviewers(workspace) == ["factory", "foundations"]


def test_review_asks_only_once_for_one_pull_request(workspace: FactoryWorkspace) -> None:
    workspace.factory("review", "7")

    result = workspace.factory("review", "7")

    assert result.returncode == 0, result.stderr
    assert len(review_issues(workspace)) == 2
    assert "already" in result.stdout


@pytest.mark.parametrize(
    "path",
    [
        "AGENTS.md",
        "CLAUDE.md",
        "GLOSSARY.md",
        "docs/adr/0035-a-new-decision.md",
        "docs/seats/capture.md",
        "docs/strategy-briefs/anything.md",
        ".claude/hooks/seat_wake.py",
        ".claude/settings.json",
        ".beads/hooks/commit-msg",
        ".github/scripts/human_maintained_commits.py",
        "tools/factory/factory_settings.py",
        "tools/factory/factory_review.py",
        "tools/factory/factory_calibration.py",
        "tools/factory/factory_log.py",
        "pyproject.toml",
        "uv.lock",
        "docs/DEPENDENCIES.md",
    ],
)
def test_a_pull_request_that_touches_what_waits_for_the_owner_is_not_reviewed(
    workspace: FactoryWorkspace, path: str
) -> None:
    workspace.add_pull_request(7, files=["src/goodall/capture/hook.py", path])

    result = workspace.factory("review", "7")

    assert result.returncode == 0, result.stderr
    assert review_issues(workspace) == []
    (outcome,) = outcomes(workspace)
    assert outcome["outcome"] == "waits_for_owner"
    assert outcome["reasons"] == [f"It changes {path}, which always waits for the owner."]
    (comment,) = workspace.pull_request_comments(7)
    assert path in comment
    assert "waits for the owner" in result.stdout


@pytest.mark.parametrize(
    "path",
    [
        "tests/repository/test_layout.py",
        ".github/workflows/quality-gates.yml",
        ".github/pull_request_template.md",
        ".claude/skills/factory/SKILL.md",
        ".claude/agents/partner.md",
        ".beads/config.yaml",
        "tools/factory.py",
        "tools/factory/factory_runner.py",
        "tools/factory/factory_router.py",
        "tools/factory/factory_agent.py",
        "tools/seat.py",
        "tools/seat_trailer.py",
    ],
)
def test_a_pull_request_that_touches_what_the_owner_let_go_is_sent_to_seats_for_review(
    workspace: FactoryWorkspace, path: str
) -> None:
    workspace.add_pull_request(7, files=["src/goodall/capture/hook.py", path])

    result = workspace.factory("review", "7")

    assert result.returncode == 0, result.stderr
    assert len(review_issues(workspace)) == 2


def test_the_factory_settings_live_in_one_file_the_other_modules_read() -> None:
    tools = Path(__file__).resolve().parents[2] / "tools"
    settings = (tools / "factory" / "factory_settings.py").read_text()
    for name in [
        "PERMISSION_MODE",
        "SEAT_MODEL_DEFAULT",
        "SEAT_MODELS",
        "JUDGING_MODEL",
        "CONFIDENCE_NEEDED_FOR_READY_FOR_AGENT",
        "LABELS_THE_ROUTER_MAY_APPLY",
        "PEER_REVIEWS_PAUSED",
    ]:
        assert f"\n{name}" in settings
        for module in ["factory_runner.py", "factory_router.py", "factory_agent.py"]:
            for line in (tools / "factory" / module).read_text().splitlines():
                assert not line.startswith(f"{name} =") and not line.startswith(f"{name}:")


def test_review_refuses_a_pull_request_that_no_issue_is_linked_to(workspace: FactoryWorkspace) -> None:
    workspace.add_pull_request(8, files=["src/goodall/capture/hook.py"])

    result = workspace.factory("review", "8")

    assert result.returncode == 1
    assert "bd update <issue id> --external-ref" in result.stderr
    assert review_issues(workspace) == []


def test_review_refuses_a_pull_request_whose_issue_no_seat_holds(workspace: FactoryWorkspace) -> None:
    workspace.update_issue("goodall-aaa", assignee="Luke Thomas")

    result = workspace.factory("review", "7")

    assert result.returncode == 1
    assert "seat" in result.stderr


def test_review_dry_run_says_who_would_be_asked_and_changes_nothing(workspace: FactoryWorkspace) -> None:
    state_before = workspace.state()

    result = workspace.factory("review", "7", "--dry-run")

    assert result.returncode == 0, result.stderr
    assert workspace.state() == state_before
    assert workspace.pull_request_comments(7) == []
    assert "Dry run" in result.stdout
    assert "challenger" in result.stdout


# --- While the owner has paused the peer reviews ------------------------------------


def test_while_peer_reviews_are_paused_the_authors_verdict_is_posted_and_no_seat_is_asked(
    workspace: FactoryWorkspace,
) -> None:
    workspace.setting_changes["PEER_REVIEWS_PAUSED"] = True

    result = workspace.factory("verdict", "7", "--seat", "capture", "--file", write_verdict(workspace))

    assert result.returncode == 0, result.stderr
    assert review_issues(workspace) == []
    (comment,) = workspace.pull_request_comments(7)
    assert "the capture seat" in comment
    (entry,) = [entry for entry in workspace.log_entries() if entry["kind"] == "verdict"]
    assert entry["role"] == "author"
    assert "Peer reviews are paused" in result.stdout
    assert "coordinator" in result.stdout


@pytest.mark.parametrize("dry_run", [[], ["--dry-run"]])
def test_while_peer_reviews_are_paused_review_says_so_and_files_nothing(
    workspace: FactoryWorkspace, dry_run: list[str]
) -> None:
    workspace.setting_changes["PEER_REVIEWS_PAUSED"] = True
    issues_before = workspace.state()["issues"]

    result = workspace.factory("review", "7", *dry_run)

    assert result.returncode == 0, result.stderr
    assert workspace.state()["issues"] == issues_before
    assert workspace.log_entries() == []
    assert workspace.pull_request_comments(7) == []
    assert "Peer reviews are paused" in result.stdout
    assert "coordinator" in result.stdout


# --- Giving a verdict -----------------------------------------------------------


def test_a_verdict_is_posted_on_the_pull_request(workspace: FactoryWorkspace) -> None:
    workspace.factory("review", "7")
    reviewer = reviewers(workspace)[1]
    verdict_file = write_verdict(
        workspace,
        assumptions=[
            {"assumption": "The hook is the only caller.", "confidence": 0.95},
            {"assumption": "No eval has two work blocks open.", "confidence": 0.85},
        ],
    )

    result = workspace.factory("verdict", "7", "--seat", reviewer, "--file", verdict_file)

    assert result.returncode == 0, result.stderr
    (comment,) = workspace.pull_request_comments(7)
    assert f"the {reviewer} seat" in comment
    assert "yes" in comment
    assert "It does what the issue asks, with a test for each case." in comment
    assert "0.95: The hook is the only caller." in comment
    assert "0.85: No eval has two work blocks open." in comment
    assert "shadow period" in comment


def test_a_verdict_is_written_to_the_calibration_log(workspace: FactoryWorkspace) -> None:
    workspace.factory("review", "7")
    challenger = reviewers(workspace)[0]

    workspace.factory("verdict", "7", "--seat", challenger, "--file", write_verdict(workspace, confidence=0.85))

    (entry,) = [entry for entry in workspace.log_entries() if entry["kind"] == "verdict"]
    assert entry["pull_request"] == PULL_REQUEST
    assert entry["issue_id"] == "goodall-aaa"
    assert entry["seat"] == challenger
    assert entry["role"] == "challenger"
    assert entry["verdict"] == "yes"
    assert entry["confidence"] == 0.85
    assert entry["assumptions"] == [{"assumption": "The hook is the only caller.", "confidence": 0.95}]
    assert str(entry["decided_at"]).endswith("Z")


def test_a_reviewers_verdict_closes_its_review_request(workspace: FactoryWorkspace) -> None:
    workspace.factory("review", "7")
    first, second = review_issues(workspace)

    workspace.factory("verdict", "7", "--seat", str(first["assignee"]), "--file", write_verdict(workspace))

    assert workspace.issue(str(first["id"]))["status"] == "closed"
    assert workspace.issue(str(second["id"]))["status"] == "open"


def test_the_authors_verdict_asks_for_the_two_reviews(workspace: FactoryWorkspace) -> None:
    result = workspace.factory("verdict", "7", "--seat", "capture", "--file", write_verdict(workspace))

    assert result.returncode == 0, result.stderr
    assert len(review_issues(workspace)) == 2
    (entry,) = [entry for entry in workspace.log_entries() if entry["kind"] == "verdict"]
    assert entry["role"] == "author"


def test_the_seat_is_read_from_the_agent_sessions_own_seat(workspace: FactoryWorkspace) -> None:
    workspace.extra_environment["GOODALL_SEAT"] = "capture"

    result = workspace.factory("verdict", "7", "--file", write_verdict(workspace))

    assert result.returncode == 0, result.stderr
    assert workspace.log_entries()[0]["seat"] == "capture"


@pytest.mark.parametrize(
    "changes",
    [
        {"verdict": "maybe"},
        {"confidence": 2},
        {"confidence": True},
        {"reason": ""},
        {"assumptions": "none"},
        {"assumptions": [{"assumption": "It works."}]},
        {"assumptions": [{"assumption": "", "confidence": 0.9}]},
    ],
)
def test_a_verdict_that_cannot_be_used_is_refused_and_nothing_is_posted(
    workspace: FactoryWorkspace, changes: dict[str, object]
) -> None:
    result = workspace.factory("verdict", "7", "--seat", "capture", "--file", write_verdict(workspace, **changes))

    assert result.returncode == 1
    assert "verdict" in result.stderr
    assert workspace.pull_request_comments(7) == []
    assert workspace.comment_texts("goodall-factory") == []


def test_a_verdict_from_a_seat_that_was_not_asked_is_refused(workspace: FactoryWorkspace) -> None:
    workspace.factory("review", "7")
    not_asked = [seat for seat in OTHER_SEATS if seat not in reviewers(workspace)][0]

    result = workspace.factory("verdict", "7", "--seat", not_asked, "--file", write_verdict(workspace))

    assert result.returncode == 1
    assert "was not asked" in result.stderr
    assert workspace.pull_request_comments(7) == []


def test_a_seat_gives_one_verdict_on_a_pull_request(workspace: FactoryWorkspace) -> None:
    workspace.factory("verdict", "7", "--seat", "capture", "--file", write_verdict(workspace))

    result = workspace.factory(
        "verdict", "7", "--seat", "capture", "--file", write_verdict(workspace, verdict="no", asks_for_changes=True)
    )

    assert result.returncode == 1
    assert "already" in result.stderr
    assert len(workspace.pull_request_comments(7)) == 1


# --- What the three verdicts come to --------------------------------------------


def test_three_sure_yeses_would_merge_and_nothing_merges(workspace: FactoryWorkspace) -> None:
    give_all_three_verdicts(workspace)

    (outcome,) = outcomes(workspace)
    assert outcome["outcome"] == "would_merge"
    assert outcome["reasons"] == []
    assert outcome["shadow"] is True
    last_comment = workspace.pull_request_comments(7)[-1]
    assert "would merge" in last_comment
    assert "The owner merges as before" in last_comment
    # The stand-in for gh knows no `pr merge`, so a merge would have failed the verdict command above.
    assert workspace.pull_request(7)["state"] == "OPEN"


def test_no_outcome_is_recorded_until_all_three_verdicts_are_in(workspace: FactoryWorkspace) -> None:
    workspace.factory("verdict", "7", "--seat", "capture", "--file", write_verdict(workspace))
    workspace.factory("verdict", "7", "--seat", reviewers(workspace)[0], "--file", write_verdict(workspace))

    assert outcomes(workspace) == []


def test_any_no_sends_the_pull_request_to_the_owner_with_the_reason_named(workspace: FactoryWorkspace) -> None:
    give_all_three_verdicts(workspace, verdict="no", asks_for_changes=True, reason="The second case has no test.")

    (outcome,) = outcomes(workspace)
    assert outcome["outcome"] == "to_owner"
    second_reviewer = reviewers(workspace)[1]
    assert outcome["reasons"] == [f"The {second_reviewer} seat said no: The second case has no test."]
    assert "The second case has no test." in workspace.pull_request_comments(7)[-1]


def test_a_yes_held_with_low_confidence_sends_the_pull_request_to_the_owner(workspace: FactoryWorkspace) -> None:
    give_all_three_verdicts(workspace, confidence=0.6)

    (outcome,) = outcomes(workspace)
    assert outcome["outcome"] == "to_owner"
    assert "0.60" in str(outcome["reasons"])


def test_a_low_confidence_assumption_sends_the_pull_request_to_the_owner_with_it_named(
    workspace: FactoryWorkspace,
) -> None:
    give_all_three_verdicts(
        workspace,
        assumptions=[
            {"assumption": "The hook is the only caller.", "confidence": 0.95},
            {"assumption": "Codex writes one file for each session.", "confidence": 0.5},
        ],
    )

    (outcome,) = outcomes(workspace)
    assert outcome["outcome"] == "to_owner"
    reasons = outcome["reasons"]
    assert isinstance(reasons, list)
    (reason,) = reasons
    assert "Codex writes one file for each session." in reason
    assert "0.50" in reason
    assert "Codex writes one file for each session." in workspace.pull_request_comments(7)[-1]


def test_an_issue_filed_in_this_run_goes_to_the_owner(workspace: FactoryWorkspace) -> None:
    """Work that makes work is a runaway (ADR 0035): a seat cannot file an issue and have it merged in one run."""
    workspace.start_a_run(started_at="2026-12-04T09:00:00Z")
    workspace.update_issue("goodall-aaa", created_at="2026-12-04T10:00:00Z")

    give_all_three_verdicts(workspace)

    (outcome,) = outcomes(workspace)
    assert outcome["outcome"] == "to_owner"
    assert outcome["reasons"] == ["goodall-aaa was filed in the run that is going now."]


def test_an_issue_filed_before_this_run_may_merge(workspace: FactoryWorkspace) -> None:
    workspace.start_a_run(started_at="2026-12-04T09:00:00Z")
    workspace.update_issue("goodall-aaa", created_at="2026-12-03T10:00:00Z")

    give_all_three_verdicts(workspace)

    assert outcomes(workspace)[0]["outcome"] == "would_merge"


def test_a_draft_pull_request_goes_to_the_owner(workspace: FactoryWorkspace) -> None:
    workspace.add_pull_request(7, files=["src/goodall/capture/hook.py"], isDraft=True)

    give_all_three_verdicts(workspace)

    assert outcomes(workspace)[0]["reasons"] == ["The pull request is a draft."]


# --- New commits start a new round ----------------------------------------------


def test_new_commits_after_the_verdicts_start_a_new_round_of_two_fresh_reviews(workspace: FactoryWorkspace) -> None:
    workspace.add_pull_request(7, files=["src/goodall/capture/hook.py"], headRefOid="aaa111")
    workspace.factory("verdict", "7", "--seat", "capture", "--file", write_verdict(workspace))
    first, second = reviewers(workspace)
    workspace.factory(
        "verdict", "7", "--seat", first, "--file", write_verdict(workspace, verdict="no", asks_for_changes=True)
    )
    workspace.factory(
        "verdict", "7", "--seat", second, "--file", write_verdict(workspace, verdict="no", asks_for_changes=True)
    )
    workspace.add_pull_request(7, files=["src/goodall/capture/hook.py"], headRefOid="bbb222")

    result = workspace.factory("review", "7")

    assert result.returncode == 0, result.stderr
    new_requests = review_issues(workspace)[2:]
    assert len(new_requests) == 2
    for request in new_requests:
        metadata = request["metadata"]
        assert isinstance(metadata, dict)
        assert metadata["factory_review_round"] == "1"
        assert metadata["factory_review_head"] == "bbb222"
    # Any seat but the author is eligible, including the two that said no.
    assert set(reviewers(workspace)[2:]) <= set(OTHER_SEATS)
    assert "capture" not in reviewers(workspace)
    # Each seat can give a verdict in round 1.
    again = workspace.factory("verdict", "7", "--seat", reviewers(workspace)[2], "--file", write_verdict(workspace))
    assert again.returncode == 0, again.stderr


def test_new_commits_on_a_pull_request_that_waits_for_the_owner_let_the_author_give_a_fresh_verdict(
    workspace: FactoryWorkspace,
) -> None:
    waiting_files = ["src/goodall/capture/hook.py", "AGENTS.md"]
    workspace.add_pull_request(7, files=waiting_files, headRefOid="aaa111")
    first = workspace.factory("verdict", "7", "--seat", "capture", "--file", write_verdict(workspace))
    assert first.returncode == 0, first.stderr
    refused = workspace.factory("verdict", "7", "--seat", "capture", "--file", write_verdict(workspace))
    assert refused.returncode != 0
    workspace.add_pull_request(7, files=waiting_files, headRefOid="bbb222")

    result = workspace.factory("review", "7")

    assert result.returncode == 0, result.stderr
    assert review_issues(workspace) == []
    kinds = [entry["kind"] for entry in workspace.log_entries()]
    assert kinds.count("new_round") == 1
    assert "round 1" in result.stdout
    again = workspace.factory("verdict", "7", "--seat", "capture", "--file", write_verdict(workspace))
    assert again.returncode == 0, again.stderr
    assert [outcome["outcome"] for outcome in outcomes(workspace)].count("waits_for_owner") == 2


def test_the_head_each_verdict_was_given_on_is_in_the_log(workspace: FactoryWorkspace) -> None:
    workspace.add_pull_request(7, files=["src/goodall/capture/hook.py"], headRefOid="aaa111")

    workspace.factory("verdict", "7", "--seat", "capture", "--file", write_verdict(workspace))

    verdicts = [entry for entry in workspace.log_entries() if entry["kind"] == "verdict"]
    assert verdicts[0]["head"] == "aaa111"


def test_review_with_the_head_unchanged_files_nothing(workspace: FactoryWorkspace) -> None:
    workspace.add_pull_request(7, files=["src/goodall/capture/hook.py"], headRefOid="aaa111")
    workspace.factory("verdict", "7", "--seat", "capture", "--file", write_verdict(workspace))

    result = workspace.factory("review", "7")

    assert len(review_issues(workspace)) == 2
    assert "already" in result.stdout


def test_a_new_round_closes_the_review_requests_nobody_answered(workspace: FactoryWorkspace) -> None:
    workspace.add_pull_request(7, files=["src/goodall/capture/hook.py"], headRefOid="aaa111")
    workspace.factory("review", "7")
    workspace.add_pull_request(7, files=["src/goodall/capture/hook.py"], headRefOid="bbb222")

    workspace.factory("review", "7")

    old_requests = review_issues(workspace)[:2]
    assert [request["status"] for request in old_requests] == ["closed", "closed"]
    assert len(review_issues(workspace)) == 4


def test_the_earlier_rounds_stay_in_the_log(workspace: FactoryWorkspace) -> None:
    workspace.add_pull_request(7, files=["src/goodall/capture/hook.py"], headRefOid="aaa111")
    workspace.factory("verdict", "7", "--seat", "capture", "--file", write_verdict(workspace))
    workspace.add_pull_request(7, files=["src/goodall/capture/hook.py"], headRefOid="bbb222")

    workspace.factory("review", "7")

    kinds = [entry["kind"] for entry in workspace.log_entries()]
    assert kinds.count("verdict") == 1
    assert kinds.count("new_round") == 1


def test_a_send_back_followed_by_new_commits_starts_one_round_not_two(workspace: FactoryWorkspace) -> None:
    workspace.add_pull_request(7, files=["src/goodall/capture/hook.py"], headRefOid="aaa111")
    workspace.factory("verdict", "7", "--seat", "capture", "--file", write_verdict(workspace))
    workspace.add_log_entry(kind="send_back", pull_request=PULL_REQUEST)
    workspace.add_pull_request(7, files=["src/goodall/capture/hook.py"], headRefOid="bbb222")

    workspace.factory("review", "7")

    request = review_issues(workspace)[-1]
    assert request["metadata"]["factory_review_round"] == "1"  # type: ignore[index]
    assert [entry["kind"] for entry in workspace.log_entries()].count("new_round") == 0


# --- What a no verdict asks for ----------------------------------------------------


def test_a_no_verdict_must_say_whether_it_asks_for_changes(workspace: FactoryWorkspace) -> None:
    result = workspace.factory("verdict", "7", "--seat", "capture", "--file", write_verdict(workspace, verdict="no"))

    assert result.returncode == 1
    assert "asks_for_changes" in result.stderr
    assert workspace.pull_request_comments(7) == []


def test_a_no_verdict_that_asks_for_nothing_must_name_the_owners_decision(workspace: FactoryWorkspace) -> None:
    verdict_file = write_verdict(workspace, verdict="no", asks_for_changes=False)

    result = workspace.factory("verdict", "7", "--seat", "capture", "--file", verdict_file)

    assert result.returncode == 1
    assert "owner_decision" in result.stderr
    assert workspace.pull_request_comments(7) == []


def test_a_verdict_that_waits_for_the_owner_says_so_on_the_pull_request_and_in_the_log(
    workspace: FactoryWorkspace,
) -> None:
    verdict_file = write_verdict(
        workspace,
        verdict="no",
        asks_for_changes=False,
        owner_decision="Whether the export may copy\nwindow titles.",
    )

    result = workspace.factory("verdict", "7", "--seat", "capture", "--file", verdict_file)

    assert result.returncode == 0, result.stderr
    (comment,) = workspace.pull_request_comments(7)
    assert "Asked of the author: nothing. The change waits for the owner." in comment
    assert "Waits for the owner to decide: Whether the export may copy window titles." in comment
    (entry,) = [entry for entry in workspace.log_entries() if entry["kind"] == "verdict"]
    assert entry["asks_for_changes"] is False
    assert entry["owner_decision"] == "Whether the export may copy window titles."


def test_a_no_verdict_that_asks_for_changes_says_so_on_the_pull_request(workspace: FactoryWorkspace) -> None:
    verdict_file = write_verdict(workspace, verdict="no", asks_for_changes=True)

    workspace.factory("verdict", "7", "--seat", "capture", "--file", verdict_file)

    (comment,) = workspace.pull_request_comments(7)
    assert "Asked of the author: the changes the reason names." in comment
    assert "Waits for the owner to decide" not in comment


def test_a_decision_a_verdict_names_is_among_the_reasons_it_goes_to_the_owner(workspace: FactoryWorkspace) -> None:
    give_all_three_verdicts(workspace, owner_decision="Whether to keep the old flag.")

    (outcome,) = outcomes(workspace)
    assert outcome["outcome"] == "to_owner"
    second_reviewer = reviewers(workspace)[1]
    assert outcome["reasons"] == [
        f"The {second_reviewer} seat says the owner has to decide: Whether to keep the old flag."
    ]


def test_a_reviewer_is_told_how_to_say_a_no_only_waits_for_the_owner(workspace: FactoryWorkspace) -> None:
    workspace.factory("review", "7")

    description = str(review_issues(workspace)[0]["description"])

    assert '"asks_for_changes": false' in description
    assert "owner_decision" in description
