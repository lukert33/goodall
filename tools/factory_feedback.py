"""The factory's send-back: feedback on a pull request returns the work to the seat that wrote it.

Why this exists. Once a session links a pull request to its issue, the
runner counts the attempt as done and the issue stays in progress until the
pull request merges. A seat's queue holds only open issues, so nothing
brought a seat back to its own pull request when a reviewing seat said no or
the owner commented on it. Each time, somebody filed a new issue by hand.

Who calls it. `tools/factory.py tick` and `run`, once at the start of each
pass, before the runner settles and starts seats.

What it does. For each open pull request linked to an in-progress issue that
a seat wrote, it looks for feedback newer than the time written on the
issue (`factory_feedback_seen_at`): a verdict whose answer is no, or a
comment from the owner. If there is some, it puts the same issue back at
the top of its seat's queue (status open, priority 0, its pull request link
kept), says in a comment on the issue which feedback it was sent back for,
and records where the branch is so the session that takes it is given a
worktree at that branch. That session, which may be the one that wrote the
change if it is still running (ADR 0036), changes the same branch, replies
to the feedback, and asks the seats for a fresh review (a new round,
`tools/factory_review.py`).

Design decisions a reader would otherwise have to reverse-engineer:

- Every comment on a pull request has the same author, because seats post
  with the owner's own GitHub account. So an owner's comment is any comment
  that does not begin with one of the factory's markers
  (`factory_review.VERDICT_COMMENT_START` and its siblings) and was not
  written by a bot account. A seat's reply to feedback must begin with the
  reply marker, or it would count as the owner's and send the work back
  again; the session's task says so.
- A pass keeps nothing in memory. The time of the newest feedback sent is on
  the issue, so a stopped loop loses nothing and the same feedback is never
  sent twice. The runner stamps the time when a session first takes an
  issue. An issue with no stamp (one the factory did not start) is stamped
  with now the first time it is seen, and sent nothing, so feedback already
  handled by hand does not come back.
- A no verdict that asks nothing of the author (its comment carries
  `factory_review.ASKS_NOTHING_LINE`) is not feedback to send back: the
  change only waits for a decision of the owner's, and the seat can do
  nothing about it. Any verdict that names such a decision
  (`factory_review.OWNER_DECISION_START`) gets the issue labeled
  needs-human-input with a comment naming the decision, and its status,
  priority and attempts are left alone. A no that asks for changes and
  names a decision is sent back for the changes, and the decision is
  listed too. goodall-k8h.1 ("Build the timeline for the active work
  block") was parked for want of this: its second no asked for nothing,
  and the owner was not told.
- A send-back counts as an attempt: the runner adds one when a session
  takes the issue. An issue already at the attempts limit is parked for the owner
  instead of sent back, so one that keeps coming back stops.
- The priority becomes 0 so the issue is at the top of the queue. Its old
  priority is not kept; the owner can set it again once the pull request merges.
- Standard library only (it runs under whichever `python3` is found).
"""

from __future__ import annotations

import json
from dataclasses import dataclass

import factory_log
import factory_review
import factory_runner
import seat

SEEN_AT_KEY = "factory_feedback_seen_at"
BRANCH_KEY = "factory_send_back_branch"
SEND_BACK_COMMENT_START = factory_runner.SEND_BACK_COMMENT_START
MOST_OF_A_COMMENT_TO_QUOTE = 1500


@dataclass
class Feedback:
    kind: str  # "a no verdict" or "a comment from the owner"
    body: str
    url: str
    created_at: str


@dataclass
class OwnerDecision:
    """A decision a verdict says the owner has to make before the pull request can merge."""

    decision: str
    url: str
    created_at: str


def is_a_verdict(body: str) -> bool:
    return body.lstrip().startswith(factory_review.VERDICT_COMMENT_START)


def is_a_no_verdict(body: str) -> bool:
    first_line = body.strip().splitlines()[0] if body.strip() else ""
    return is_a_verdict(body) and first_line.endswith(": no**")


def asks_for_nothing(body: str) -> bool:
    """Whether a verdict says it asks nothing of the author. A verdict from before the line existed does not."""
    for line in body.splitlines():
        if line.strip() == factory_review.ASKS_NOTHING_LINE:
            return True
    return False


def owner_decision_named_in(body: str) -> str:
    """The decision a verdict says the owner has to make, or "" when it names none."""
    for line in body.splitlines():
        if line.startswith(factory_review.OWNER_DECISION_START):
            return line[len(factory_review.OWNER_DECISION_START) :].strip()
    return ""


def is_a_factory_comment(body: str) -> bool:
    """A verdict, an outcome, or a seat's reply: what the owner did not write."""
    starts = (
        factory_review.VERDICT_COMMENT_START,
        factory_review.OUTCOME_COMMENT_START,
        factory_review.WAITS_COMMENT_START,
        factory_review.REPLY_COMMENT_START,
    )
    return body.lstrip().startswith(starts)


def feedback_in(comments: list[dict[str, object]], seen_at: str) -> tuple[list[Feedback], list[OwnerDecision]]:
    """The comments newer than `seen_at`: those that send work back, and the decisions left to the owner.

    What sends work back is a no verdict that asks for changes, and a comment from the owner.
    """
    found: list[Feedback] = []
    decisions: list[OwnerDecision] = []
    for comment in comments:
        created_at = str(comment.get("createdAt") or "")
        # Both times are UTC in one format, so comparing the text compares the times.
        if created_at <= seen_at:
            continue
        body = str(comment.get("body") or "")
        author = comment.get("author")
        login = str(author.get("login") or "") if isinstance(author, dict) else ""
        url = str(comment.get("url") or "")
        if is_a_verdict(body):
            decision = owner_decision_named_in(body)
            if decision:
                decisions.append(OwnerDecision(decision, url, created_at))
            if is_a_no_verdict(body) and not asks_for_nothing(body):
                found.append(Feedback("a no verdict", body, url, created_at))
        elif not is_a_factory_comment(body) and not login.endswith("[bot]"):
            found.append(Feedback("a comment from the owner", body, url, created_at))
    return found, decisions


def read_pull_request_state(pull_request_url: str) -> dict[str, object] | None:
    succeeded, output, _complaint = factory_runner.run_program(
        ["gh", "pr", "view", pull_request_url, "--json", "number,url,state,headRefName,comments"]
    )
    if not succeeded:
        return None
    found: dict[str, object] = json.loads(output)
    return found


def issues_with_pull_requests() -> list[dict[str, object]]:
    """In-progress issues a seat wrote that are linked to a pull request, other than review requests."""
    output = seat.bd_or_problem(["list", "--status", "in_progress", "--json", "--limit", "0"])
    found: list[dict[str, object]] = []
    for issue in json.loads(output):
        reference = str(issue.get("external_ref") or "")
        if "/pull/" not in reference or issue.get("assignee") not in seat.SEAT_KEYS:
            continue
        if factory_runner.REVIEW in factory_runner.labels_of(issue):
            continue
        found.append(issue)
    return found


def send_back_comment(pull_request_url: str, feedback: list[Feedback]) -> str:
    lines = [
        f"{SEND_BACK_COMMENT_START} for feedback on {pull_request_url}.",
        "",
        "The factory put this issue back at the top of its seat's queue. Change the same branch, reply to each "
        "piece of feedback, and ask the seats for a fresh review. The feedback:",
        "",
    ]
    for item in feedback:
        quoted = item.body.strip()
        if len(quoted) > MOST_OF_A_COMMENT_TO_QUOTE:
            quoted = quoted[:MOST_OF_A_COMMENT_TO_QUOTE] + " (cut short: read the rest at the link)"
        lines.append(f"{item.kind.capitalize()}, {item.url}:")
        lines.append("")
        for quoted_line in quoted.splitlines():
            lines.append(f"> {quoted_line}")
        lines.append("")
    return "\n".join(lines)


def put_back_in_the_queue(
    issue: dict[str, object],
    pull_request: dict[str, object],
    feedback: list[Feedback],
    report: factory_runner.PassReport,
) -> None:
    issue_id = str(issue.get("id"))
    seat_key = str(issue.get("assignee"))
    pull_request_url = str(issue.get("external_ref"))
    newest = max(item.created_at for item in feedback)
    # The comment first: if the pass dies between the two, the feedback is not lost, only said twice.
    factory_runner.add_comment(issue_id, send_back_comment(pull_request_url, feedback))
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
            f"{SEEN_AT_KEY}={newest}",
            "--set-metadata",
            f"{BRANCH_KEY}={pull_request.get('headRefName')}",
        ]
    )
    ended_round = factory_review.round_before_a_send_back(pull_request_url)
    factory_log.add_entry(
        {
            "kind": "send_back",
            "pull_request": pull_request_url,
            "issue_id": issue_id,
            "seat": seat_key,
            "feedback": [item.kind for item in feedback],
            "decided_at": seat.now_in_utc(),
            "run": factory_runner.run_started_at(),
        },
        f"{pull_request_url}: sent back to the {seat_key} seat for {len(feedback)} piece(s) of feedback.",
    )
    factory_review.close_requests_of_ended_round(pull_request_url, ended_round)
    report.changed_beads = True
    report.lines.append(
        f"{seat_key}: {issue_id} sent back for {len(feedback)} piece(s) of feedback on {pull_request_url}. "
        "It is at the top of the seat's queue."
    )


def owner_decisions_comment(issue_id: str, pull_request_url: str, decisions: list[OwnerDecision]) -> str:
    lines = [
        f"{pull_request_url} waits for the owner to decide. A seat's verdict named the decision, so this issue "
        f"is labeled {factory_runner.NEEDS_HUMAN_INPUT}:",
        "",
    ]
    for item in decisions:
        lines.append(f"- {item.decision} ({item.url})")
    lines += [
        "",
        f"Once it is decided, answer on the pull request, and remove the label: `bd update {issue_id} "
        f"--remove-label {factory_runner.NEEDS_HUMAN_INPUT}`.",
        "",
    ]
    return "\n".join(lines)


def tell_the_owner(
    issue: dict[str, object],
    decisions: list[OwnerDecision],
    newest: str,
    report: factory_runner.PassReport,
) -> None:
    """Label the issue needs-human-input and name the decisions. Status, priority and attempts stay as they are."""
    issue_id = str(issue.get("id"))
    seat_key = str(issue.get("assignee"))
    pull_request_url = str(issue.get("external_ref"))
    # The comment first: if the pass dies between the two, the decision is not lost, only said twice.
    factory_runner.add_comment(issue_id, owner_decisions_comment(issue_id, pull_request_url, decisions))
    seat.bd_or_problem(
        [
            "update",
            issue_id,
            "--add-label",
            factory_runner.NEEDS_HUMAN_INPUT,
            "--set-metadata",
            f"{SEEN_AT_KEY}={newest}",
        ]
    )
    named = " ".join(item.decision for item in decisions)
    factory_runner.record(
        "waits_for_owner",
        f"{pull_request_url} waits for the owner to decide: {named}",
        seat=seat_key,
        issue_id=issue_id,
        pull_request=pull_request_url,
        decisions=[item.decision for item in decisions],
        reason=named,
    )
    report.changed_beads = True
    report.lines.append(
        f"{seat_key}: {pull_request_url} waits for the owner to decide: {named} {issue_id} is labeled "
        f"{factory_runner.NEEDS_HUMAN_INPUT}."
    )


def park_instead(
    issue: dict[str, object],
    newest: str,
    report: factory_runner.PassReport,
    why: str = "its pull request got feedback again",
) -> None:
    issue_id = str(issue.get("id"))
    seat_key = str(issue.get("assignee"))
    seat.bd_or_problem(
        [
            "update",
            issue_id,
            "--remove-label",
            factory_runner.READY_FOR_AGENT,
            "--add-label",
            factory_runner.NEEDS_HUMAN_INPUT,
            "--add-label",
            factory_runner.PARKED,
            "--set-metadata",
            f"{SEEN_AT_KEY}={newest}",
        ]
    )
    factory_runner.add_comment(
        issue_id,
        f"The factory parked this issue: {why}, and the {seat_key} seat has "
        f"already used its {factory_runner.ATTEMPTS_BEFORE_AN_ISSUE_IS_PARKED} attempts (the first build counts "
        "as one, each send-back as another). The feedback is on the pull request. It stays assigned to "
        f"{seat_key} and is in no queue.\n\nTo send it back once you have looked: `bd update {issue_id} "
        f"--status open --remove-label {factory_runner.PARKED} --remove-label {factory_runner.NEEDS_HUMAN_INPUT} "
        f"--add-label {factory_runner.READY_FOR_AGENT} --unset-metadata factory_attempts`.\n",
    )
    factory_runner.record(
        "issue_parked",
        f"{issue_id} was parked for the owner: {why} and the {seat_key} seat had used its attempts.",
        seat=seat_key,
        issue_id=issue_id,
        reason=f"{why}, after the attempts were used",
    )
    report.changed_beads = True
    report.lines.append(
        f"{seat_key}: {issue_id}: {why}, but the seat has used its attempts. It is parked for the owner: "
        f"it is labeled {factory_runner.PARKED} and {factory_runner.NEEDS_HUMAN_INPUT}."
    )


def send_back_feedback() -> factory_runner.PassReport:
    """One look at every open pull request a seat wrote. Sends back the ones with new feedback."""
    report = factory_runner.PassReport()
    # The issue a running session took last is the one it most likely still has in hand: it may be
    # opening that pull request or replying on it this minute. Feedback on it waits for a later pass.
    # An issue the session took earlier is sent back at once, so the same session can answer it.
    issues_in_hand: set[str] = set()
    for seat_key in seat.SEAT_KEYS:
        in_flight = factory_runner.in_flight_for(factory_runner.seat_metadata(seat_key))
        if in_flight is not None and in_flight.taken:
            issues_in_hand.add(in_flight.taken[-1])

    for issue in issues_with_pull_requests():
        issue_id = str(issue.get("id"))
        if issue_id in issues_in_hand or factory_runner.PARKED in factory_runner.labels_of(issue):
            continue
        pull_request_url = str(issue.get("external_ref"))
        pull_request = read_pull_request_state(pull_request_url)
        if pull_request is None:
            report.lines.append(
                f"{issue_id}: {pull_request_url} could not be read, so it was not checked for feedback."
            )
            continue
        if pull_request.get("state") != "OPEN":
            continue

        comments = pull_request.get("comments") or []
        assert isinstance(comments, list)
        seen_at = factory_runner.metadata_of(issue).get(SEEN_AT_KEY, "")
        if not seen_at:
            # Not started by the factory: feedback up to now was handled some other way.
            seat.bd_or_problem(["update", issue_id, "--set-metadata", f"{SEEN_AT_KEY}={seat.now_in_utc()}"])
            report.changed_beads = True
            continue

        feedback, decisions = feedback_in(comments, seen_at)
        if feedback:
            if factory_runner.attempts_so_far(issue) >= factory_runner.ATTEMPTS_BEFORE_AN_ISSUE_IS_PARKED:
                park_instead(issue, max(item.created_at for item in feedback), report)
            else:
                put_back_in_the_queue(issue, pull_request, feedback, report)
        if decisions:
            # After a send-back, so the time it stamps is the newest of everything seen in this pass.
            newest = max([item.created_at for item in decisions] + [item.created_at for item in feedback])
            tell_the_owner(issue, decisions, newest, report)
    return report
