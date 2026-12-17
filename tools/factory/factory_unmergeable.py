"""The factory's second send-back: a pull request that cannot merge as it stands returns to its seat (goodall-3cf).

Why this exists. A session the factory starts does one issue, opens its pull
request and hands off. Afterwards nobody answers for the pull request, and
`factory_feedback` only reacts to comments. On 2026-12-08 two pull requests
sat in the owner's list while each conflicted with main and had no quality
gate on its head: the owner could not merge either, and the list said they
waited on the owner when they waited on a seat.

Who calls it. `tools/factory.py tick` and `run`, once a pass, right after
`factory_feedback.send_back_feedback`. `tools/factory/factory_owner.py` calls
`problem_with`, `sent_back_for_merged_in_work` and `seats_by_pull_request` to list such a pull request under
its seat.

What it does. For each open pull request linked to an in-progress issue a
seat wrote, it reads from GitHub whether the pull request conflicts with its
own base, and what its gates say on the head commit. When it conflicts, or
the gates failed, or no gate has reported on an old head, it puts the issue
back at the top of the seat's queue with a comment saying what is wrong, and
logs a `send_back` entry. The session that takes it is told the same things
as for feedback (`factory_runner.send_back_steps`).

Design decisions a reader would otherwise have to reverse-engineer:

- GitHub says `UNKNOWN` for a while after a push. That is "ask again next
  pass", never a conflict. Gates still running are likewise not a problem
  yet, and neither is a head commit under ten minutes old with no gate
  reported: the checks have not started.
- "Conflicts" is judged against the pull request's own base, which for a
  stacked pull request is another branch, not main. GitHub's `mergeable`
  already does that.
- One send-back for each head commit: the head's id is kept on the issue
  (`factory_unmergeable_sent_for`). A seat that fixes the problem changes the
  head, so a head that is still broken is a new send-back; the same head is
  never asked about twice.
- The comment says to merge the base in and never to rebase, because
  another branch may be stacked on this one.
- A second reason (goodall-81b): a pull request stacked on this one merged into this one's branch after the
  author's verdict. The verdicts then cover less than the branch holds, so the issue goes back for a new
  author's verdict, and the description is to name every issue the branch now holds. Only a verdict of the
  current round whose head differs from the branch's head counts, so a send-back, which ends the round,
  is never repeated for the same merge. A merge into main or into another branch never triggers it.
- Until the seat answers, the owner view lists such a pull request under the seat (goodall-icaz). The send-back
  ends the round, so that is read from the send-back's own record (`sent_back_for_merged_in_work`), not from GitHub.
- An issue at its attempts limit is parked, as `factory_feedback` does, except when the only problem is a
  conflict with the base (goodall-jjxv). Other work merging into the base causes that, not a failed attempt,
  and AGENTS.md says a seat fixes a conflict at once, so it never waits on the owner. Such a send-back marks
  the issue (`factory_runner.CONFLICT_SEND_BACK_KEY`) so that the `take` that follows is not counted either.
  It cannot loop: each send-back needs a new head, and only the seat pushes one.
- Standard library only (it runs under whichever `python3` is found).
"""

from __future__ import annotations

import json

import factory_feedback
import factory_log
import factory_review
import factory_runner
import seat

SENT_FOR_KEY = "factory_unmergeable_sent_for"
CONFLICTING = "CONFLICTING"
# CANCELLED is left out on purpose (goodall-lrg4): GitHub cancelled a macOS job at 15 minutes in the queue with
# no step run, and a cancel never shows the code failed. A head whose gates were only cancelled waits for a rerun.
FAILED_CONCLUSIONS = ["FAILURE", "TIMED_OUT", "ACTION_REQUIRED", "STARTUP_FAILURE"]
FAILED_STATES = ["FAILURE", "ERROR"]
MOST_SECONDS_BEFORE_NO_GATE_IS_ABSENT = 600
# The reason sentence of the merged-into send-back (goodall-81b). `send_back_unmergeable` writes it, and
# `sent_back_for_merged_in_work` finds it again in the log, so it lives in one place.
HOLDS_UNCOVERED_WORK = "it now holds work its author's verdict did not cover"
FIELDS = "number,url,state,isDraft,headRefName,baseRefName,headRefOid,mergeable,statusCheckRollup,commits,updatedAt"


def latest_run_of_each_check(rollup: list[dict[str, object]]) -> list[dict[str, object]]:
    """Keep only the newest run of each check, so a run a newer one replaced does not count.

    The trap (goodall-ll92): when a seat pushes twice quickly, GitHub cancels the first run and the rollup
    lists it beside the second. Read alone, the cancelled run looked like a failure and a passing head was
    sent back. A check is identified by its workflow and name; the newest has the latest `startedAt` (UTC
    text in one format, so comparing text compares moments). A run with no start time is kept as it is.
    """
    newest: dict[tuple[str, str], dict[str, object]] = {}
    kept: list[dict[str, object]] = []
    for check in rollup:
        started_at = str(check.get("startedAt") or "")
        if check.get("__typename") == "StatusContext" or not started_at:
            kept.append(check)
            continue
        key = (str(check.get("workflowName") or ""), str(check.get("name") or ""))
        if key not in newest or started_at > str(newest[key].get("startedAt")):
            newest[key] = check
    return kept + list(newest.values())


def gate_state(rollup: list[dict[str, object]], head_committed_at: str) -> str:
    """What the gates on the head say: "failed", "absent", "running", "cancelled" or "passing"."""
    if not rollup:
        if (
            head_committed_at
            and factory_runner.seconds_since(head_committed_at) < MOST_SECONDS_BEFORE_NO_GATE_IS_ABSENT
        ):
            return "running"
        return "absent"
    running = False
    cancelled = False
    for check in latest_run_of_each_check(rollup):
        if check.get("__typename") == "StatusContext":
            if check.get("state") in FAILED_STATES:
                return "failed"
            if check.get("state") != "SUCCESS":
                running = True
        elif check.get("status") != "COMPLETED":
            running = True
        elif check.get("conclusion") in FAILED_CONCLUSIONS:
            return "failed"
        elif check.get("conclusion") == "CANCELLED":
            cancelled = True
    if running:
        return "running"
    return "cancelled" if cancelled else "passing"


def head_committed_at(pull_request: dict[str, object]) -> str:
    """When the head could have started its checks: the later of its commit time and the pull request's last update.

    The trap (goodall-h4r5): a seat commits, runs the long test suite, then pushes, so the commit's own date can
    be far older than the push. GitHub's `updatedAt` moves on a push (and on any comment, which only delays the
    send-back), and both are UTC times in the same format, so the later one is found by comparing the text.
    """
    committed = ""
    commits = pull_request.get("commits")
    if isinstance(commits, list) and commits and isinstance(commits[-1], dict):
        committed = str(commits[-1].get("committedDate") or "")
    updated = str(pull_request.get("updatedAt") or "")
    return max(committed, updated)


def problem_with(pull_request: dict[str, object]) -> str:
    """What stops this pull request merging as it stands, or "" when nothing does or GitHub has not decided."""
    reasons: list[str] = []
    if pull_request.get("mergeable") == CONFLICTING:
        reasons.append(f"it conflicts with {pull_request.get('baseRefName')}")
    rollup = pull_request.get("statusCheckRollup")
    # No list at all means the gates were not read, which says nothing; an empty list means none reported.
    if isinstance(rollup, list):
        checks = [check for check in rollup if isinstance(check, dict)]
        gates = gate_state(checks, head_committed_at(pull_request))
        if gates == "failed":
            reasons.append("its quality gates failed on the head commit")
        elif gates == "absent":
            reasons.append("no quality gate has reported on the head commit")
    return " and ".join(reasons)


def merged_into_branch_after_verdict(pull_request: dict[str, object], merged: list[dict[str, object]]) -> list[str]:
    """The addresses of pull requests merged into this one's branch after its author's verdict on an older head.

    `merged` is what `gh pr list --base <branch> --state merged` said. Empty when the current round has no
    author verdict (nothing was covered, and a round that follows a send-back starts fresh) or when the
    branch is still at the head the verdicts were given on.
    """
    url = str(pull_request.get("url"))
    head = str(pull_request.get("headRefOid") or "")
    verdict_head = ""
    verdict_at = ""
    for entry in factory_review.entries_for(factory_review.PullRequest(0, url, "", False, [])):
        if entry.get("kind") == "verdict" and entry.get("role") == factory_review.AUTHOR:
            verdict_head = str(entry.get("head") or "")
            verdict_at = str(entry.get("decided_at") or "")
    if not verdict_head or not head or verdict_head == head:
        return []
    addresses: list[str] = []
    for other in merged:
        # Both times are UTC in the same format, so comparing the text compares the moments.
        if str(other.get("mergedAt") or "") > verdict_at:
            addresses.append(str(other.get("url")))
    return addresses


def sent_back_for_merged_in_work(
    pull_request: dict[str, object], issue: dict[str, object] | None, entries: list[dict[str, object]]
) -> bool:
    """Whether the factory sent this pull request back for merged-in work and the seat has not answered yet.

    Uses only what a view already holds (the issue and the log), so a redraw makes no gh call. The send-back
    ends the round, so `merged_into_branch_after_verdict` is false by design afterwards and cannot be used.
    True when the issue was sent back for this very head (`SENT_FOR_KEY`), the latest `send_back` entry for the
    pull request gives the merged-in reason, and no author verdict on this head came after it. A new head, or a
    fresh author's verdict on this one, ends it.
    """
    head = str(pull_request.get("headRefOid") or "")
    if issue is None or not head or factory_runner.metadata_of(issue).get(SENT_FOR_KEY) != head:
        return False
    url = str(pull_request.get("url"))
    sent_back_at = ""
    for entry in entries:
        if entry.get("pull_request") != url:
            continue
        if entry.get("kind") == "send_back":
            reasons = " ".join(str(reason) for reason in entry.get("feedback") or [])  # type: ignore[attr-defined]
            sent_back_at = str(entry.get("decided_at") or "") if HOLDS_UNCOVERED_WORK in reasons else ""
        elif entry.get("kind") == "verdict" and entry.get("role") == factory_review.AUTHOR and sent_back_at:
            if entry.get("head") == head and str(entry.get("decided_at") or "") > sent_back_at:
                sent_back_at = ""
    return bool(sent_back_at)


def read_merged_into(branch: str) -> list[dict[str, object]]:
    """Pull requests whose base was this branch and that have merged. A failed read says nothing, so is empty."""
    succeeded, output, _complaint = factory_runner.run_program(
        ["gh", "pr", "list", "--base", branch, "--state", "merged", "--json", "number,url,mergedAt", "--limit", "50"]
    )
    if not succeeded:
        return []
    found: list[dict[str, object]] = json.loads(output)
    return found


def seats_by_pull_request() -> dict[str, str]:
    """The seat that wrote each pull request, by its address. Open issues count: a sent-back one is open."""
    return seats_by_pull_request_from(json.loads(seat.bd_or_problem(["list", "--json", "--limit", "0"])))


def seats_by_pull_request_from(issues: list[dict[str, object]]) -> dict[str, str]:
    """The same, from issues a view has read already, so a redraw asks Beads no more (goodall-g6t.1)."""
    found: dict[str, str] = {}
    for issue in issues:
        reference = str(issue.get("external_ref") or "")
        if "/pull/" in reference and issue.get("assignee") in seat.SEAT_KEYS and issue.get("status") != "closed":
            found[reference] = str(issue["assignee"])
    return found


def read_pull_request(pull_request_url: str) -> dict[str, object] | None:
    succeeded, output, _complaint = factory_runner.run_program(["gh", "pr", "view", pull_request_url, "--json", FIELDS])
    if not succeeded:
        return None
    found: dict[str, object] = json.loads(output)
    return found


def send_back_comment(pull_request_url: str, base: str, problem: str) -> str:
    return "\n".join(
        [
            f"{factory_feedback.SEND_BACK_COMMENT_START} because {pull_request_url} cannot merge as it stands.",
            "",
            f"The factory found that {problem}.",
            "",
            "The factory put this issue back at the top of its seat's queue. Change the same branch: merge "
            f"`{base}` into it and fix what the merge needs, and never rebase a branch, because another may be "
            "stacked on it. Push, and check that the quality gates pass on the new head. If other work was "
            "merged into this branch after your verdict, name in the description every issue it now holds, "
            "and treat the description as out of date until it does. Then give a fresh author's verdict with "
            "`factory.py verdict`, and `factory.py review` starts the new round.",
            "",
        ]
    )


def only_conflicts(pull_request: dict[str, object], problem: str) -> bool:
    """Whether a conflict with the base is the whole of what stops this pull request merging (goodall-jjxv)."""
    return problem == f"it conflicts with {pull_request.get('baseRefName')}"


def send_back(
    issue: dict[str, object], pull_request: dict[str, object], problem: str, report: factory_runner.PassReport
) -> None:
    issue_id = str(issue.get("id"))
    seat_key = str(issue.get("assignee"))
    pull_request_url = str(issue.get("external_ref"))
    head = str(pull_request.get("headRefOid"))
    conflict_mark = ["--unset-metadata", factory_runner.CONFLICT_SEND_BACK_KEY]
    if only_conflicts(pull_request, problem):
        conflict_mark = ["--set-metadata", f"{factory_runner.CONFLICT_SEND_BACK_KEY}=1"]
    # The comment first: if the pass dies between the two, the problem is not lost, only said twice.
    factory_runner.add_comment(
        issue_id, send_back_comment(pull_request_url, str(pull_request.get("baseRefName")), problem)
    )
    seat.bd_or_problem(
        [
            "update",
            issue_id,
            "--status",
            "open",
            "--priority",
            "0",
            "--add-label",
            factory_runner.READY_FOR_AGENT,
            "--set-metadata",
            f"{SENT_FOR_KEY}={head}",
            "--set-metadata",
            f"{factory_feedback.BRANCH_KEY}={pull_request.get('headRefName')}",
            *conflict_mark,
        ]
    )
    ended_round = factory_review.round_before_a_send_back(pull_request_url)
    factory_log.add_entry(
        {
            "kind": "send_back",
            "pull_request": pull_request_url,
            "issue_id": issue_id,
            "seat": seat_key,
            "feedback": [f"cannot merge: {problem}"],
            "decided_at": seat.now_in_utc(),
            "run": factory_runner.run_started_at(),
        },
        f"{pull_request_url}: sent back to the {seat_key} seat because {problem}.",
    )
    factory_review.close_requests_of_ended_round(pull_request_url, ended_round)
    report.changed_beads = True
    report.lines.append(f"{seat_key}: {issue_id} sent back because {pull_request_url} cannot merge: {problem}.")


def send_back_unmergeable() -> factory_runner.PassReport:
    """One look at every open pull request a seat wrote. Sends back each that cannot merge."""
    report = factory_runner.PassReport()
    issues_in_hand: set[str] = set()
    for seat_key in seat.SEAT_KEYS:
        in_flight = factory_runner.in_flight_for(factory_runner.seat_metadata(seat_key))
        if in_flight is not None and in_flight.taken:
            issues_in_hand.add(in_flight.taken[-1])

    for issue in factory_feedback.issues_with_pull_requests():
        issue_id = str(issue.get("id"))
        if issue_id in issues_in_hand or factory_runner.PARKED in factory_runner.labels_of(issue):
            continue
        pull_request = read_pull_request(str(issue.get("external_ref")))
        if pull_request is None or pull_request.get("state") != "OPEN":
            continue
        problem = problem_with(pull_request)
        head = str(pull_request.get("headRefOid") or "")
        if not problem and head and factory_runner.metadata_of(issue).get(SENT_FOR_KEY) != head:
            holds = merged_into_branch_after_verdict(
                pull_request, read_merged_into(str(pull_request.get("headRefName")))
            )
            if holds:
                problem = f"{HOLDS_UNCOVERED_WORK}, merged into its branch by " + ", ".join(holds)
        if not problem or not head or factory_runner.metadata_of(issue).get(SENT_FOR_KEY) == head:
            continue
        attempts_used = factory_runner.attempts_so_far(issue) >= factory_runner.ATTEMPTS_BEFORE_AN_ISSUE_IS_PARKED
        if attempts_used and not only_conflicts(pull_request, problem):
            seen_at = factory_runner.metadata_of(issue).get(factory_feedback.SEEN_AT_KEY, seat.now_in_utc())
            factory_feedback.park_instead(issue, seen_at, report, f"its pull request cannot merge: {problem}")
            seat.bd_or_problem(["update", issue_id, "--set-metadata", f"{SENT_FOR_KEY}={head}"])
        else:
            send_back(issue, pull_request, problem, report)
    return report
