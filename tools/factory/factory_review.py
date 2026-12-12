"""The factory's merge review, in its shadow period: ask two seats, take verdicts, say what they come to.

Why this exists. Under the merge rule (ADR 0035) a pull request may merge
without the owner when the author's seat and two other seats agree, with
high confidence, that it moves the project forward while resting only on
assumptions they have high confidence are true. Before that rule is
trusted it runs in shadow for ten pull requests: the seats record what
they would have decided, the owner merges as before, and the two are
compared. This module is the shadow period. It merges nothing, and holds
no code that could.

Who calls it. `tools/factory.py`, for `review` and `verdict`:

- The author's seat gives its verdict when it has opened its pull request
  (`verdict`). That asks two other seats to review it.
- `review` asks for the two reviews by hand, for a pull request whose
  author gave no verdict.
- Each reviewing seat finds the request at the top of its queue, reviews,
  and gives its own verdict (`verdict`), which closes the request.
- The third verdict to arrive says what the three come to.

Design decisions a reader would otherwise have to reverse-engineer:

- A review request is a Beads issue at priority 0, assigned to the
  reviewing seat and labeled `ready-for-agent` and `review`, so it is at the
  top of that seat's queue and the runner starts the seat on it like any
  issue. Nothing new is stored. Which pull request it is for, and whether
  its seat is the challenger, is in the issue's metadata.
- A reviewer is told to read the issue and the diff, and not the pull
  request's description or comments: it judges the change, not the
  author's argument or another seat's verdict.
- The first reviewer is the challenger, charged with finding the reason to
  say no. Seats are the same model and share blind spots, so one of them
  is asked to look for what the others would miss.
- The reviewers are the seats whose directories the diff touches most,
  then the seats with the shortest queues. A seat's directories are read
  from the Directories line of its charter.
- What always waits for the owner is checked by path, here, before any seat
  is asked (`WAITS_FOR_THE_OWNER`, which follows the list in AGENTS.md,
  "Git"). Two entries on that list are judgments, not paths (anything
  upstream, and any change to what goodall copies, exports or promises
  about privacy), so each reviewer is told to say no to those.
- A verdict is a small JSON file the seat writes. Every field is checked
  before anything is posted, and a seat gives one verdict on a pull
  request in each round. A round ends when the pull request is sent back
  or when `review` finds new commits on its branch (the head commit is
  kept with each verdict and review request). The new round asks two
  fresh reviewers from every seat but the author's, earlier reviewers
  included, and wants a fresh verdict from the author too: an earlier yes
  was about code that has since changed. Earlier rounds stay in the log.
- The owner can pause the peer reviews (`PEER_REVIEWS_PAUSED` in
  `tools/factory/factory_settings.py`). While they are paused, `review` and an
  author's `verdict` ask no seat to review, and the pull request waits for
  the owner's coordinating session to merge it on green CI. The author's
  verdict is still posted and logged.
- "High confidence" is one number, `HIGH_CONFIDENCE`. It is the owner's to
  tune from the calibration log.
- Standard library only, under whichever `python3` is found (see
  `tools/seat.py`). GitHub is reached through `gh`, as an agent reaches it.
"""

from __future__ import annotations

import json
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path

import factory_hold
import factory_log
import factory_runner
import factory_settings
import seat

HIGH_CONFIDENCE = 0.8
PULL_REQUESTS_IN_THE_SHADOW_PERIOD = 10

# What always waits for the owner (AGENTS.md, "Git"), as paths. Everything else in `.claude/`, `.github/`,
# `.beads/`, `tools/` and `tests/repository/` goes to seats for review. A name with
# no slash matches a file of that name in any folder; a name that ends in a
# slash matches everything under that folder; anything else is one file.
WAITS_FOR_THE_OWNER = [
    "AGENTS.md",
    "CLAUDE.md",
    "GLOSSARY.md",
    "docs/adr/",
    "docs/seats/",
    "docs/strategy-briefs/",
    ".claude/hooks/",
    ".claude/settings.json",
    ".beads/hooks/",
    ".github/scripts/human_maintained_commits.py",
    "tools/factory/factory_settings.py",
    "tools/factory/factory_review.py",
    "tools/factory/factory_calibration.py",
    "tools/factory/factory_log.py",
    "pyproject.toml",
    "uv.lock",
    "docs/DEPENDENCIES.md",
]

# Log entries that end a round of reviews: the code the seats reviewed has since changed.
ROUND_ENDING_KINDS = ["send_back", "new_round"]

AUTHOR = "author"
CHALLENGER = "challenger"
REVIEWER = "reviewer"

WOULD_MERGE = "would_merge"
TO_OWNER = "to_owner"
WAITS_FOR_OWNER = "waits_for_owner"

REVIEW_LABEL = "review"
PULL_REQUEST_METADATA_KEY = "factory_review_pull_request"
ROLE_METADATA_KEY = "factory_review_role"
ROUND_METADATA_KEY = "factory_review_round"
HEAD_METADATA_KEY = "factory_review_head"

# How each comment the factory and its seats post on a pull request begins. Every comment has the
# owner's login, so `tools/factory/factory_feedback.py` tells an owner's comment from these by the first line.
VERDICT_COMMENT_START = "**Verdict from"
OUTCOME_COMMENT_START = "**All three verdicts are in"
WAITS_COMMENT_START = "This pull request always waits for the owner"
REPLY_COMMENT_START = "**Reply from"

# Two lines a verdict's comment may carry, which `tools/factory/factory_feedback.py` reads back. A no
# verdict with the first line asks nothing of the author, so it is not sent back: the second
# line names what the owner has to decide. A no verdict with neither line (from before these
# lines existed) is read as one that asks for changes.
ASKS_NOTHING_LINE = "Asked of the author: nothing. The change waits for the owner."
ASKS_FOR_CHANGES_LINE = "Asked of the author: the changes the reason names."
OWNER_DECISION_START = "Waits for the owner to decide: "

SHADOW_SENTENCE = (
    "The merge rule is in its shadow period (ADR 0035), so nothing merges on this. The owner merges as before."
)


VERDICT_HELP = (
    "Give your seat's verdict on a pull request, under the merge rule (ADR 0035). The file is JSON in this "
    'shape: {"verdict": "yes" or "no", "confidence": <a number from 0 to 1: how sure you are that the change '
    'moves the project forward>, "reason": "<two or three sentences>", "assumptions": [{"assumption": '
    '"<something the change rests on>", "confidence": <0 to 1>}]}. Name every assumption the change rests '
    "on, including the ones you are sure of. The verdict is posted on the pull request and written to the "
    "calibration log. In the shadow period nothing merges on it. A no verdict also says "
    '"asks_for_changes": true when it asks the author to change something, or false when it asks nothing '
    "of the author and the change only waits for the owner (it touches what always waits for the owner, or "
    'stands on a decision not yet made). Any verdict may name "owner_decision": "<the decision the owner '
    'must make>", and one that asks for no changes must. A no that asks for changes is sent back to the '
    "author; the owner's decision is listed on the issue, which is labeled needs-human-input."
)


class ReviewProblem(Exception):
    """Something the caller has to act on. Its text says what to do next."""


@dataclass
class PullRequest:
    number: int
    url: str
    title: str
    is_draft: bool
    files: list[str]
    head: str = ""  # the commit the branch is at; empty when GitHub did not say


@dataclass
class Assumption:
    assumption: str
    confidence: float


@dataclass
class Verdict:
    """One seat's verdict on a pull request."""

    seat: str
    role: str
    says_yes: bool
    confidence: float  # that the change moves the project forward
    reason: str
    assumptions: list[Assumption]
    asks_for_changes: bool = False  # true only for a no that asks the author to change something
    owner_decision: str = ""  # the decision the owner has to make, on one line; empty when there is none


# --- GitHub and Beads ------------------------------------------------------------


def read_pull_request(reference: str) -> PullRequest:
    """Read a pull request, named by its number or its address, from GitHub."""
    succeeded, output, complaint = factory_runner.run_program(
        ["gh", "pr", "view", reference, "--json", "number,url,title,isDraft,state,files,headRefOid"]
    )
    if not succeeded:
        raise ReviewProblem(
            f"The pull request {reference} could not be read ({complaint or 'no reason given'}).\n"
            "Check its number with `gh pr list`, and that `gh auth status` shows you signed in."
        )
    found = json.loads(output)
    files: list[str] = []
    for changed_file in found.get("files") or []:
        files.append(str(changed_file.get("path")))
    return PullRequest(
        number=int(found["number"]),
        url=str(found["url"]),
        title=str(found.get("title") or ""),
        is_draft=bool(found.get("isDraft")),
        files=files,
        head=str(found.get("headRefOid") or ""),
    )


def comment_on_pull_request(pull_request: PullRequest, text: str) -> None:
    """Post a comment from a file, so no quoting can change the text."""
    with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False) as comment_file:
        comment_file.write(text)
    try:
        posted, _output, complaint = factory_runner.run_program(
            ["gh", "pr", "comment", str(pull_request.number), "--body-file", comment_file.name]
        )
    finally:
        Path(comment_file.name).unlink(missing_ok=True)
    if not posted:
        raise ReviewProblem(
            f"The comment could not be posted on {pull_request.url} ({complaint or 'no reason given'}).\n"
            "Nothing was recorded. Check `gh auth status`, then run this again."
        )


def issue_for(pull_request: PullRequest) -> dict[str, object]:
    """The Beads issue a pull request answers: the one linked to it."""
    output = seat.bd_or_problem(["list", "--external-ref", pull_request.url, "--all", "--json", "--limit", "0"])
    issues = json.loads(output)
    if not issues:
        raise ReviewProblem(
            f"No Beads issue is linked to {pull_request.url}, and a reviewer is given the issue and the diff.\n"
            f"Link it with `bd update <issue id> --external-ref {pull_request.url}`, then run this again."
        )
    issue: dict[str, object] = issues[0]
    return issue


def author_seat_of(issue: dict[str, object], pull_request: PullRequest) -> str:
    assignee = str(issue.get("assignee") or "")
    if assignee not in seat.SEAT_KEYS:
        raise ReviewProblem(
            f"{issue.get('id')}, the issue {pull_request.url} answers, is not assigned to a seat "
            f"(its assignee is {assignee or 'nobody'}), so there is no author's seat to agree.\n"
            "The merge rule is for pull requests a seat wrote. This one is the owner's to merge."
        )
    return assignee


def entries_for(pull_request: PullRequest) -> list[dict[str, object]]:
    """The log's entries for a pull request in its current round, oldest first.

    A round ends when the pull request is sent back to its author's seat (`tools/factory/factory_feedback.py`
    writes a `send_back` entry), or when `review` finds new commits on the branch after the round's
    verdicts (a `new_round` entry). Either way the code has changed, so a verdict or an outcome from
    before is about code that is gone. Earlier rounds stay in the log; this only reads the current one.
    """
    entries: list[dict[str, object]] = []
    for entry in factory_log.read_entries():
        if entry.get("pull_request") != pull_request.url:
            continue
        if entry.get("kind") in ROUND_ENDING_KINDS:
            entries = []
            continue
        entries.append(entry)
    return entries


def review_round(pull_request: PullRequest) -> int:
    """Which round of reviews a pull request is in: how many times a round has ended, from the start."""
    rounds_ended = 0
    for entry in factory_log.read_entries():
        if entry.get("kind") in ROUND_ENDING_KINDS and entry.get("pull_request") == pull_request.url:
            rounds_ended += 1
    return rounds_ended


def review_requests_for(pull_request: PullRequest, in_round: int | None = None) -> list[dict[str, object]]:
    """The review requests filed for a pull request in a round (the current one), the challenger's first."""
    current_round = review_round(pull_request) if in_round is None else in_round
    output = seat.bd_or_problem(
        ["list", "--has-metadata-key", PULL_REQUEST_METADATA_KEY, "--all", "--json", "--limit", "0"]
    )
    challengers: list[dict[str, object]] = []
    others: list[dict[str, object]] = []
    for issue in json.loads(output):
        metadata = factory_runner.metadata_of(issue)
        if metadata.get(PULL_REQUEST_METADATA_KEY) != pull_request.url:
            continue
        if metadata.get(ROUND_METADATA_KEY, "0") != str(current_round):
            continue
        if metadata.get(ROLE_METADATA_KEY) == CHALLENGER:
            challengers.append(issue)
        else:
            others.append(issue)
    return challengers + others


def head_of_current_round(pull_request: PullRequest) -> str:
    """The commit the current round's reviews were asked or given on. Empty when the round has none yet.

    A round that follows a send-back has none until `review` files its requests, so new commits that
    come after a send-back are part of the round they start, and no extra round is started.
    """
    head = ""
    for entry in entries_for(pull_request):
        if entry.get("kind") == "verdict" and entry.get("head"):
            head = str(entry["head"])
    if head:
        return head
    for request in review_requests_for(pull_request):
        head = factory_runner.metadata_of(request).get(HEAD_METADATA_KEY, "")
        if head:
            return head
    return ""


def has_new_commits(pull_request: PullRequest) -> bool:
    """Whether the branch has moved since the current round's reviews. An unknown head is not a move."""
    reviewed = head_of_current_round(pull_request)
    return bool(reviewed) and bool(pull_request.head) and reviewed != pull_request.head


def close_review_request(request: dict[str, object], reason: str) -> None:
    """Close a review request, as the seat it was asked of.

    Beads closes an issue that has an assignee only for that assignee, and its actor is otherwise
    git's user name, which is never a seat's key. Without `--actor` the close is refused after the
    verdict is already posted and logged, and the request stays in the seat's queue (goodall-brl).
    """
    arguments = ["close", str(request.get("id")), "--reason", reason]
    assignee = request.get("assignee")
    if assignee:
        arguments += ["--actor", str(assignee)]
    seat.bd_or_problem(arguments)


def round_before_a_send_back(pull_request_url: str) -> int:
    """The round a send-back is about to end. Read it before the `send_back` entry is logged."""
    return review_round(PullRequest(0, pull_request_url, "", False, []))


def close_requests_of_ended_round(pull_request_url: str, ended_round: int) -> list[str]:
    """Close the review requests still open in a round a send-back ended (goodall-jep).

    Once the entry is logged, `review_requests_for` looks only at the next round, so `verdict`
    refuses a request of the old one as "not asked". Left open, such a request still sits in a
    seat's queue and costs a whole review that can never be given. Call this after logging the
    entry, with the round `round_before_a_send_back` returned.
    """
    pull_request = PullRequest(0, pull_request_url, "", False, [])
    closed: list[str] = []
    for request in review_requests_for(pull_request, in_round=ended_round):
        if request.get("status") != "closed":
            close_review_request(request, "The pull request was sent back to its author, which ended this round.")
            closed.append(str(request.get("id")))
    return closed


def start_new_round(pull_request: PullRequest, issue_id: str) -> None:
    """End the current round: log it, and close the review requests nobody answered.

    The round number is counted from the log, so writing the entry is what moves every later
    request and verdict into the new round.
    """
    reviewed = head_of_current_round(pull_request)
    unanswered = review_requests_for(pull_request)
    entry: dict[str, object] = {
        "kind": "new_round",
        "pull_request": pull_request.url,
        "issue_id": issue_id,
        "round": review_round(pull_request) + 1,
        "previous_head": reviewed,
        "head": pull_request.head,
        "started_at": seat.now_in_utc(),
    }
    sentence = (
        f"{pull_request.url}: new commits ({reviewed[:7]} to {pull_request.head[:7]}) start review round "
        f"{entry['round']}."
    )
    factory_log.add_entry(entry, sentence)
    for request in unanswered:
        if request.get("status") != "closed":
            close_review_request(request, "The branch changed, so a new round of reviews replaces this.")


# --- What always waits for the owner ----------------------------------------------


def paths_that_wait_for_the_owner(files: list[str]) -> list[str]:
    """The changed files that always wait for the owner, in the order the pull request lists them."""
    waiting: list[str] = []
    for path in files:
        for entry in WAITS_FOR_THE_OWNER:
            if entry.endswith("/"):
                matches = path.startswith(entry)
            elif "/" in entry:
                matches = path == entry
            else:
                matches = Path(path).name == entry
            if matches:
                waiting.append(path)
                break
    return waiting


# --- Who reviews ------------------------------------------------------------------


def charter_directories(seat_key: str) -> list[str]:
    """The directories a seat's charter names as its own."""
    lines = seat.charter_text(seat_key).splitlines()
    collected = ""
    collecting = False
    for line in lines:
        if line.startswith("- **Directories**"):
            collecting = True
        elif collecting and (line.startswith("- **") or line.startswith("#") or not line.strip()):
            break
        if collecting:
            collected += line + " "
    return re.findall(r"`([^`]+/)`", collected)


def choose_reviewers(pull_request: PullRequest, author_seat: str) -> list[str]:
    """The two seats to ask, the challenger first.

    The seats whose directories the diff touches most, then the seats with
    the shortest queues, then the order the seats are listed in.
    """
    candidates: list[tuple[int, int, int, str]] = []
    for position, seat_key in enumerate(seat.SEAT_KEYS):
        if seat_key == author_seat:
            continue
        directories = charter_directories(seat_key)
        files_touched = 0
        for path in pull_request.files:
            if any(path.startswith(directory) for directory in directories):
                files_touched += 1
        queue_length = len(factory_runner.queue_of(seat_key))
        candidates.append((-files_touched, queue_length, position, seat_key))
    candidates.sort()
    return [candidate[3] for candidate in candidates[:2]]


def review_request_text(pull_request: PullRequest, issue_id: str, seat_key: str, role: str) -> str:
    """What a reviewing seat is told. This is the description of its review request."""
    parts: list[str] = []
    parts.append(
        f"Review the pull request {pull_request.url} for the merge rule (ADR 0035). It answers the issue "
        f"{issue_id}. The rule is in its shadow period: your verdict is recorded and nothing merges on it."
    )
    if role == CHALLENGER:
        parts.append(
            "You are the challenger. Your charge is to find the reason to say no. Say yes only if you looked "
            "for one and found none."
        )
    parts.append(
        f"Read the issue (`bd show {issue_id}` and `bd comments {issue_id}`) and the diff "
        f"(`gh pr diff {pull_request.number}`). Check out the branch and run the tests if that helps you judge. "
        "Do not read the pull request's description or its comments: you are to judge the change from the "
        "issue and the diff, not from the author's argument or another seat's verdict."
    )
    parts.append(
        "The question is: does this change move the project forward, while resting only on assumptions you "
        "have high confidence are true? Say no if it is unclear that it moves the project forward. Say no, "
        "and say why, if it touches another project, or changes what goodall copies, exports or promises "
        "about privacy: those always wait for the owner."
    )
    parts.append(
        "Write your verdict to a file as JSON, in this shape:\n\n"
        '    {"verdict": "yes" or "no",\n'
        '     "confidence": <a number from 0 to 1: how sure you are that it moves the project forward>,\n'
        '     "reason": "<two or three sentences>",\n'
        '     "assumptions": [{"assumption": "<something the change rests on>", "confidence": <0 to 1>}],\n'
        '     "asks_for_changes": true or false (on a no),\n'
        '     "owner_decision": "<the decision the owner must make>" (when there is one)}\n\n'
        "Name every assumption the change rests on, including the ones you are sure of. A no says whether it "
        "asks the author for changes. When it asks for nothing, because the change only waits for the owner, set "
        '"asks_for_changes": false and name the owner\'s decision: the factory then tells the owner and does not '
        "send the work back to a seat that can do nothing about it. Then run:\n\n"
        f"    python3 tools/factory.py verdict {pull_request.number} --seat {seat_key} --file <file>\n\n"
        "That posts your verdict on the pull request, writes it to the calibration log and closes this issue."
    )
    parts.append("Change no code, open no pull request and merge nothing. When your verdict is given, hand off.")
    return "\n\n".join(parts) + "\n"


def file_review_request(pull_request: PullRequest, issue_id: str, seat_key: str, role: str) -> None:
    with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False) as description_file:
        description_file.write(review_request_text(pull_request, issue_id, seat_key, role))
    try:
        review_issue_id = seat.bd_or_problem(
            [
                "create",
                f"Review pull request {pull_request.number} for the merge rule: {pull_request.title}",
                "-t",
                "task",
                "-p",
                "0",
                "-a",
                seat_key,
                "-l",
                f"{factory_runner.READY_FOR_AGENT},{REVIEW_LABEL}",
                "--body-file",
                description_file.name,
                "--silent",
            ]
        ).strip()
    finally:
        Path(description_file.name).unlink(missing_ok=True)
    seat.bd_or_problem(
        [
            "update",
            review_issue_id,
            "--set-metadata",
            f"{PULL_REQUEST_METADATA_KEY}={pull_request.url}",
            "--set-metadata",
            f"{ROLE_METADATA_KEY}={role}",
            "--set-metadata",
            f"{ROUND_METADATA_KEY}={review_round(pull_request)}",
            "--set-metadata",
            f"{HEAD_METADATA_KEY}={pull_request.head}",
        ]
    )


def ask_for_reviews(pull_request: PullRequest, issue: dict[str, object], dry_run: bool) -> str:
    """Ask two seats to review a pull request. Returns what to tell the caller."""
    issue_id = str(issue.get("id"))
    author_seat = author_seat_of(issue, pull_request)
    prefix = "Dry run: nothing was changed. " if dry_run else ""

    if factory_settings.PEER_REVIEWS_PAUSED:
        return (
            f"{prefix}Peer reviews are paused (PEER_REVIEWS_PAUSED in tools/factory/factory_settings.py), "
            "so no seat is "
            f"asked to review {pull_request.url}. It waits for the owner's coordinator to merge it on green CI."
        )

    if pull_request.url in factory_hold.held_pull_request_addresses_in_beads():
        return (
            f"{prefix}{pull_request.url} is on hold ({factory_hold.HOLD_LABEL} on its issue), so no seat is asked "
            f"to review it and no round starts. `{factory_runner.COMMAND} unhold {issue_id}` lifts the hold."
        )

    waiting = paths_that_wait_for_the_owner(pull_request.files)
    if waiting:
        # New commits end the round here too, though no seat is asked: the author's earlier verdict and the
        # recorded outcome are about code that has changed, and without a new round `verdict` refuses the
        # author a second one (goodall-9sy).
        round_note = ""
        if has_new_commits(pull_request):
            if dry_run:
                prefix += "New commits would start a new round. "
            else:
                start_new_round(pull_request, issue_id)
                round_note = (
                    f" This is review round {review_round(pull_request)}: the branch changed, so the "
                    f"{author_seat} seat should give a fresh verdict."
                )
        reasons = [f"It changes {path}, which always waits for the owner." for path in waiting]
        if not dry_run and not outcome_was_recorded(pull_request):
            comment_on_pull_request(
                pull_request,
                WAITS_COMMENT_START + ' (AGENTS.md, "Git"), so no seat was asked to '
                "review it:\n\n" + "\n".join(f"- {reason}" for reason in reasons) + "\n",
            )
            record_outcome(pull_request, issue_id, WAITS_FOR_OWNER, reasons)
        return (
            f"{prefix}{pull_request.url} always waits for the owner, so no seat is asked to review it. "
            + " ".join(reasons)
            + round_note
        )

    new_round_note = ""
    if has_new_commits(pull_request):
        if dry_run:
            prefix += "New commits would start a new round of reviews. "
        else:
            start_new_round(pull_request, issue_id)
            new_round_note = (
                f" This is review round {review_round(pull_request)}: the branch changed since the last round, so "
                f"the {author_seat} seat should give a fresh verdict too."
            )

    already_asked = (
        [] if new_round_note or (dry_run and has_new_commits(pull_request)) else review_requests_for(pull_request)
    )
    if already_asked:
        seats_asked = [str(request.get("assignee")) for request in already_asked]
        return f"{pull_request.url} already has its two reviewers: {seats_asked[0]} (the challenger) and " + (
            f"{seats_asked[1]}." if len(seats_asked) > 1 else "one other."
        )

    challenger, reviewer = choose_reviewers(pull_request, author_seat)
    if not dry_run:
        file_review_request(pull_request, issue_id, challenger, CHALLENGER)
        file_review_request(pull_request, issue_id, reviewer, REVIEWER)
    return (
        f"{prefix}{pull_request.url} (by the {author_seat} seat, for {issue_id}) is reviewed by {challenger}, "
        f"as the challenger, and {reviewer}. Each review is at the top of that seat's queue." + new_round_note
    )


# --- A verdict ---------------------------------------------------------------------


def is_a_confidence(value: object) -> bool:
    # A bool is a number to Python, and is not a confidence.
    return not isinstance(value, bool) and isinstance(value, (int, float)) and 0 <= value <= 1


def read_verdict_file(verdict_file: Path, seat_key: str, role: str) -> Verdict:
    """Read and check a seat's verdict. Every field is checked before anything is posted."""
    shape = (
        'It must be JSON in this shape: {"verdict": "yes" or "no", "confidence": <0 to 1>, "reason": "<text>", '
        '"assumptions": [{"assumption": "<text>", "confidence": <0 to 1>}], "asks_for_changes": true or false '
        '(on a no), "owner_decision": "<text>" (needed when a no asks for no changes)}. Correct the file and run '
        "this again."
    )
    try:
        found = json.loads(verdict_file.read_text())
    except (OSError, json.JSONDecodeError) as error:
        raise ReviewProblem(f"The verdict in {verdict_file} could not be read ({error}).\n{shape}") from error
    if not isinstance(found, dict):
        raise ReviewProblem(f"The verdict in {verdict_file} is not a JSON object.\n{shape}")

    problem = ""
    assumptions: list[Assumption] = []
    if found.get("verdict") not in ["yes", "no"]:
        problem = f'its "verdict" is {found.get("verdict")!r}, not "yes" or "no"'
    elif not is_a_confidence(found.get("confidence")):
        problem = f'its "confidence" is {found.get("confidence")!r}, not a number from 0 to 1'
    elif not isinstance(found.get("reason"), str) or not found["reason"].strip():
        problem = 'it has no "reason"'
    elif not isinstance(found.get("assumptions"), list):
        problem = 'its "assumptions" is not a list'
    else:
        for item in found["assumptions"]:
            if (
                not isinstance(item, dict)
                or not isinstance(item.get("assumption"), str)
                or not item["assumption"].strip()
                or not is_a_confidence(item.get("confidence"))
            ):
                problem = f"one of its assumptions has no text, or no confidence from 0 to 1 ({item!r})"
                break
            assumptions.append(Assumption(item["assumption"].strip(), float(item["confidence"])))

    # The decision is posted on one line, so the send-back can read it back from the comment.
    owner_decision = " ".join(str(found.get("owner_decision") or "").split())
    says_yes = found.get("verdict") == "yes"
    if problem:
        pass
    elif "owner_decision" in found and not isinstance(found["owner_decision"], str):
        problem = 'its "owner_decision" is not text'
    elif not says_yes and not isinstance(found.get("asks_for_changes"), bool):
        problem = (
            'it is a no and does not say "asks_for_changes": true when it asks the author to change something, '
            "false when it asks nothing of the author and the change only waits for the owner"
        )
    elif not says_yes and found["asks_for_changes"] is False and not owner_decision:
        problem = 'it is a no that asks for no changes, so its "owner_decision" must name what the owner decides'
    if problem:
        raise ReviewProblem(f"The verdict in {verdict_file} cannot be used: {problem}.\n{shape}")

    return Verdict(
        seat=seat_key,
        role=role,
        says_yes=says_yes,
        confidence=float(found["confidence"]),
        reason=found["reason"].strip(),
        assumptions=assumptions,
        asks_for_changes=not says_yes and found["asks_for_changes"] is True,
        owner_decision=owner_decision,
    )


def role_in_words(role: str) -> str:
    if role == AUTHOR:
        return "as the author"
    if role == CHALLENGER:
        return "as the reviewer charged with finding the reason to say no"
    return "as a reviewer"


def verdict_comment(verdict: Verdict) -> str:
    """A verdict as it is posted on the pull request."""
    name = seat.read_seat(verdict.seat).name
    who = f"the {verdict.seat} seat" + (f" ({name})" if name else "")
    answer = "yes" if verdict.says_yes else "no"
    lines = [f"{VERDICT_COMMENT_START} {who}, {role_in_words(verdict.role)}: {answer}**", "", verdict.reason, ""]
    if not verdict.says_yes:
        lines.append(ASKS_FOR_CHANGES_LINE if verdict.asks_for_changes else ASKS_NOTHING_LINE)
    if verdict.owner_decision:
        lines.append(OWNER_DECISION_START + verdict.owner_decision)
    if not verdict.says_yes or verdict.owner_decision:
        lines.append("")
    lines.append(f"That it moves the project forward: confidence {verdict.confidence:.2f}.")
    lines.append("")
    if verdict.assumptions:
        lines.append("Assumptions this change rests on, each with a confidence:")
        lines.append("")
        for assumption in verdict.assumptions:
            lines.append(f"- {assumption.confidence:.2f}: {assumption.assumption}")
    else:
        lines.append("It named no assumption the change rests on.")
    lines += ["", f"_{SHADOW_SENTENCE}_", ""]
    return "\n".join(lines)


def verdicts_given(pull_request: PullRequest) -> list[Verdict]:
    """Every verdict already in the calibration log for a pull request, oldest first."""
    verdicts: list[Verdict] = []
    for entry in entries_for(pull_request):
        if entry.get("kind") != "verdict":
            continue
        assumptions: list[Assumption] = []
        listed = entry.get("assumptions") or []
        assert isinstance(listed, list)
        for item in listed:
            assumptions.append(Assumption(str(item.get("assumption")), float(item.get("confidence"))))
        verdicts.append(
            Verdict(
                seat=str(entry.get("seat")),
                role=str(entry.get("role")),
                says_yes=entry.get("verdict") == "yes",
                confidence=float(str(entry.get("confidence"))),
                reason=str(entry.get("reason")),
                assumptions=assumptions,
                asks_for_changes=entry.get("asks_for_changes") is True,
                owner_decision=str(entry.get("owner_decision") or ""),
            )
        )
    return verdicts


def record_verdict(pull_request: PullRequest, issue_id: str, verdict: Verdict) -> None:
    assumptions: list[dict[str, object]] = []
    for assumption in verdict.assumptions:
        assumptions.append({"assumption": assumption.assumption, "confidence": assumption.confidence})
    answer = "yes" if verdict.says_yes else "no"
    entry: dict[str, object] = {
        "version": factory_log.VERDICT_ENTRY_VERSION,
        "kind": "verdict",
        "pull_request": pull_request.url,
        "issue_id": issue_id,
        "seat": verdict.seat,
        "role": verdict.role,
        "verdict": answer,
        "confidence": verdict.confidence,
        "reason": verdict.reason,
        "assumptions": assumptions,
        "asks_for_changes": verdict.asks_for_changes,
        "owner_decision": verdict.owner_decision,
        # The model of the seat's session, when the factory started it; "" when it cannot be known.
        "model": factory_runner.model_of_seat(verdict.seat),
        "head": pull_request.head,
        "decided_at": seat.now_in_utc(),
    }
    sentence = (
        f"{pull_request.url}: the {verdict.seat} seat, {role_in_words(verdict.role)}, said {answer} with "
        f"confidence {verdict.confidence:.2f}. {verdict.reason}"
    )
    factory_log.add_entry(entry, sentence)


def give_verdict(reference: str, seat_key: str, verdict_file: Path) -> str:
    """Take one seat's verdict on a pull request: post it, log it, and say what follows."""
    pull_request = read_pull_request(reference)
    issue = issue_for(pull_request)
    issue_id = str(issue.get("id"))
    author_seat = author_seat_of(issue, pull_request)

    review_request: dict[str, object] | None = None
    if seat_key == author_seat:
        role = AUTHOR
    else:
        for request in review_requests_for(pull_request):
            if request.get("assignee") == seat_key:
                review_request = request
        if review_request is None:
            raise ReviewProblem(
                f"The {seat_key} seat was not asked to review {pull_request.url}, so it gives no verdict on it.\n"
                "Its reviewers are chosen by `python3 tools/factory.py review`. Give a verdict only on a review "
                "request in your own queue."
            )
        role = factory_runner.metadata_of(review_request).get(ROLE_METADATA_KEY, REVIEWER)

    verdict = read_verdict_file(verdict_file, seat_key, role)
    earlier = verdicts_given(pull_request)
    if any(given.seat == seat_key for given in earlier):
        raise ReviewProblem(
            f"The {seat_key} seat has already given its verdict on {pull_request.url}. "
            "A seat gives one in each round.\n"
            "If the branch has new commits since, run "
            f"`python3 tools/factory.py review {pull_request.number}` to start a new round, then give it again."
        )

    comment_on_pull_request(pull_request, verdict_comment(verdict))
    record_verdict(pull_request, issue_id, verdict)
    lines = [f"The {seat_key} seat's verdict is posted on {pull_request.url} and written to the calibration log."]

    if role == AUTHOR:
        lines.append(ask_for_reviews(pull_request, issue, dry_run=False))
    elif review_request is not None:
        close_review_request(review_request, f"The verdict is on {pull_request.url}.")

    all_verdicts = earlier + [verdict]
    roles_in = {given.role for given in all_verdicts}
    if roles_in >= {AUTHOR, CHALLENGER, REVIEWER} and not outcome_was_recorded(pull_request):
        lines.append(settle_outcome(pull_request, issue, all_verdicts))
    return "\n".join(lines)


# --- What the three verdicts come to -------------------------------------------------


def outcome_was_recorded(pull_request: PullRequest) -> bool:
    for entry in entries_for(pull_request):
        if entry.get("kind") == "merge_outcome":
            return True
    return False


def record_outcome(pull_request: PullRequest, issue_id: str, outcome: str, reasons: list[str]) -> None:
    entry: dict[str, object] = {
        "kind": "merge_outcome",
        "pull_request": pull_request.url,
        "issue_id": issue_id,
        "outcome": outcome,
        "reasons": reasons,
        "shadow": True,
        "decided_at": seat.now_in_utc(),
    }
    if outcome == WOULD_MERGE:
        sentence = f"{pull_request.url}: under the merge rule the seats would merge it."
    elif outcome == TO_OWNER:
        sentence = f"{pull_request.url}: under the merge rule it goes to the owner. " + " ".join(reasons)
    else:
        sentence = f"{pull_request.url}: it always waits for the owner. " + " ".join(reasons)
    factory_log.add_entry(entry, sentence)


def reasons_it_goes_to_the_owner(
    pull_request: PullRequest, issue: dict[str, object], verdicts: list[Verdict]
) -> list[str]:
    """Every reason the three verdicts do not add up to a merge. An empty list means they do."""
    reasons: list[str] = []
    if pull_request.is_draft:
        reasons.append("The pull request is a draft.")

    # An issue filed by a seat is never merged in the run it was filed in (ADR 0035). Both times
    # are UTC in one format, so comparing the text compares the times.
    run_started_at = factory_runner.run_started_at()
    if run_started_at and str(issue.get("created_at") or "") >= run_started_at:
        reasons.append(f"{issue.get('id')} was filed in the run that is going now.")

    for role in [AUTHOR, CHALLENGER, REVIEWER]:
        for verdict in verdicts:
            if verdict.role != role:
                continue
            if verdict.owner_decision:
                reasons.append(f"The {verdict.seat} seat says the owner has to decide: {verdict.owner_decision}")
            if not verdict.says_yes:
                reasons.append(f"The {verdict.seat} seat said no: {verdict.reason}")
                continue
            if verdict.confidence < HIGH_CONFIDENCE:
                reasons.append(
                    f"The {verdict.seat} seat's yes was held with confidence {verdict.confidence:.2f}, under "
                    f"the {HIGH_CONFIDENCE:.2f} the rule asks for."
                )
            for assumption in verdict.assumptions:
                if assumption.confidence < HIGH_CONFIDENCE:
                    reasons.append(
                        f"The {verdict.seat} seat holds an assumption with confidence "
                        f"{assumption.confidence:.2f}: {assumption.assumption}"
                    )
    return reasons


def settle_outcome(pull_request: PullRequest, issue: dict[str, object], verdicts: list[Verdict]) -> str:
    """Say, on the pull request and in the log, what the three verdicts come to. Merges nothing."""
    reasons = reasons_it_goes_to_the_owner(pull_request, issue, verdicts)
    if reasons:
        outcome = TO_OWNER
        comment = (
            OUTCOME_COMMENT_START + ".** Under the merge rule (ADR 0035) this pull request goes to the "
            "owner, because:\n\n" + "\n".join(f"- {reason}" for reason in reasons) + f"\n\n{SHADOW_SENTENCE}\n"
        )
        told = f"All three verdicts are in: under the merge rule {pull_request.url} goes to the owner."
    else:
        outcome = WOULD_MERGE
        comment = (
            OUTCOME_COMMENT_START + ".** Under the merge rule (ADR 0035) this pull request would merge "
            "without the owner: three seats said yes, and every assumption they named is held with high "
            f"confidence.\n\n{SHADOW_SENTENCE}\n"
        )
        told = f"All three verdicts are in: under the merge rule {pull_request.url} would merge."
    comment_on_pull_request(pull_request, comment)
    record_outcome(pull_request, str(issue.get("id")), outcome, reasons)
    return told + " Nothing merges in the shadow period."
