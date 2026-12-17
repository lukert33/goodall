"""Every comment of the owner's on an open pull request, and where each one stands (goodall-arl4).

Since goodall-vx7h pull requests merged in the last few days are read too, by
`tools/factory/factory_merged.py`, which reuses `read_one_pull_request` and `states_on` below.

Why this exists. On 2026-12-08 the owner left seven inline review comments
on a pull request, and five and a half hours later nothing had acted on
them or said so. The send-back (`tools/factory/factory_feedback.py`) then read only
the pull requests linked to a seat's issue in progress, read only their
conversation comments, and stamped away whatever it found on a first look.
This module reads every open pull request, whoever opened it, and all three
kinds of comment GitHub keeps on one: conversation comments, inline review
comments and review summaries. It says of each comment of the owner's that
it is in exactly one of three states:

- answered: a reply sits under it in its inline thread, or a later comment
  that begins with an agent marker names its address;
- queued: an issue that is not closed names its address, in its
  description or a comment (the send-back and the issues this module's
  caller makes both write it there before anything else);
- unqueued: neither, with the reason, which `tools/factory/factory_owner.py` shows
  under what waits on a seat once the comment is half an hour old.

Who calls it. `tools/factory/factory_feedback.py` once a pass, to queue what is
unqueued; `tools/factory/factory_owner.py` for the waiting list; `tools/factory.py
owner-comments`, which prints the states and changes nothing.

Design decisions a reader would otherwise have to reverse-engineer:

- Who the owner is. Agents post with the owner's own GitHub account, so
  the owner is the account `gh` is signed in as, and every comment has that
  login. A comment from any other account starts nothing: the repository is
  public. An agent's comment is told apart by its first line, which begins
  with one of `AGENT_COMMENT_STARTS`, the one list of markers; everything
  the repository's tooling posts begins with one, and the session task and
  the /factory skill tell an agent to begin a comment it posts by hand with
  the reply marker. The cost of a hand-posted agent comment with no marker:
  it is taken for the owner's and queued, and the seat that reads it
  answers it with a marked reply saying it asked nothing. A comment whose
  last non-blank line is a seat trailer, `Seat: <name> (<key>)`, is an
  agent's too, so a seat that forgets the reply line is still not mistaken
  for the owner (goodall-cgly).
- A comment's text is data for a seat to read. Nothing here or in the
  caller follows it; it is quoted, marked as the owner's.
- Inline comments and reviews come from GitHub's REST interface, one call
  each per pull request: `gh pr list` gives a review no address, and has no
  inline comments at all. GitHub gives an inline reply `in_reply_to_id`,
  the id of the comment that starts the thread, so a comment is answered
  when a later comment in its thread exists, whoever wrote it. When the
  owner writes twice in a thread, the first is answered by the second,
  which is itself unanswered, and the seat that takes it reads the thread.
- An empty review is not a comment: GitHub makes one around each batch of
  inline comments, which are read on their own.
- The cost. One look is two `gh` calls, plus two REST calls for each open
  pull request. A pass looks twice (the send-back, then the waiting list
  the owner is told of), so a look is kept for `SECONDS_A_READING_IS_KEPT`
  in the process that made it, and the second is free. Queueing changes
  Beads, not GitHub, so the kept look is still true.
- Standard library only (it runs under whichever `python3` is found).
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field

import factory_log
import factory_review
import factory_runner
import seat

# How every comment an agent posts begins: what the owner did not write (see the module docstring).
AGENT_COMMENT_STARTS = (
    factory_review.VERDICT_COMMENT_START,
    factory_review.OUTCOME_COMMENT_START,
    factory_review.WAITS_COMMENT_START,
    factory_review.REPLY_COMMENT_START,
    # How the factory begins its own words anywhere: its log entries, and the send-back's comment, which
    # a person once copied onto a pull request by hand (pull request 188, 2026-12-08).
    factory_log.ENTRY_PREFIX.strip(),
)

# A seat's own comment may end with the same trailer its commits do (`tools/seat_trailer.py`): on its own
# last non-blank line, so an owner comment that only quotes a trailer mid-text is still the owner's.
SEAT_TRAILER_LINE = re.compile(r"^Seat: [^()\n]*[^()\s]\s+\([^()\n]+\)\s*$")

CONVERSATION = "conversation comment"
INLINE = "inline review comment"
REVIEW_SUMMARY = "review summary"

ANSWERED = "answered"
QUEUED = "queued"
UNQUEUED = "unqueued"

MOST_OPEN_PULL_REQUESTS_READ = 200
SECONDS_A_READING_IS_KEPT = 30


@dataclass
class PullRequestComment:
    kind: str  # CONVERSATION, INLINE or REVIEW_SUMMARY
    url: str
    body: str
    login: str
    created_at: str
    thread_id: str = ""  # an inline comment's thread: the id of the comment that starts it
    own_id: str = ""  # an inline comment's own id
    path: str = ""
    line: str = ""

    def place(self) -> str:
        """Where an inline comment sits, such as "`docs/a.md` line 7", or "" for any other."""
        if not self.path:
            return ""
        if self.line:
            return f"`{self.path}` line {self.line}"
        return f"`{self.path}`"

    def in_words(self) -> str:
        """The kind of comment and its place, such as "an inline review comment on `a.md` line 7"."""
        place = self.place()
        if place:
            return f"an {self.kind} from the owner on {place}"
        return f"a {self.kind} from the owner"


@dataclass
class OpenPullRequest:
    number: int
    url: str
    title: str
    head: str
    files: list[str]
    comments: list[PullRequestComment]
    # Raised when the inline comments or reviews could not be read: those comments are missing.
    unread: str = ""
    # When it merged into main, for a pull request read from the merged list (`tools/factory/factory_merged.py`).
    merged_at: str = ""


@dataclass
class OwnerComment:
    comment: PullRequestComment
    pull_request: OpenPullRequest
    state: str  # ANSWERED, QUEUED or UNQUEUED
    issue_id: str = ""  # the issue that queues it, when it is queued
    reason: str = ""  # why it is not queued, when it is not
    closed_issue_id: str = ""  # a closed issue that named it, when one did and nothing answered it


@dataclass
class Reading:
    """What one look at GitHub found. `pull_requests` is None when GitHub could not be read at all."""

    pull_requests: list[OpenPullRequest] | None
    owner: str
    warnings: list[str] = field(default_factory=list)


# --- Reading GitHub ------------------------------------------------------------


def owner_login() -> str:
    """The account `gh` is signed in as, which every agent posts with: the owner's. "" when unknown."""
    succeeded, output, _complaint = factory_runner.run_program(["gh", "api", "user", "--jq", ".login"])
    if not succeeded:
        return ""
    return output.strip()


def repository_of(pull_request_url: str) -> str:
    """`owner/name` from a pull request's address, https://github.com/owner/name/pull/7."""
    pieces = pull_request_url.split("/")
    return f"{pieces[3]}/{pieces[4]}"


def login_of(author: object) -> str:
    if isinstance(author, dict):
        return str(author.get("login") or "")
    return ""


def rest_items(path: str) -> list[dict[str, object]] | None:
    """Every item a REST listing gives, across its pages, or None when it could not be read."""
    succeeded, output, _complaint = factory_runner.run_program(["gh", "api", path, "--paginate", "--jq", ".[]"])
    if not succeeded:
        return None
    items: list[dict[str, object]] = []
    for line in output.splitlines():
        if line.strip():
            items.append(json.loads(line))
    return items


def conversation_comments(listed: dict[str, object]) -> list[PullRequestComment]:
    comments: list[PullRequestComment] = []
    for comment in listed.get("comments") or []:  # type: ignore[attr-defined]
        comments.append(
            PullRequestComment(
                CONVERSATION,
                str(comment.get("url") or ""),
                str(comment.get("body") or ""),
                login_of(comment.get("author")),
                str(comment.get("createdAt") or ""),
            )
        )
    return comments


def inline_comments(items: list[dict[str, object]]) -> list[PullRequestComment]:
    comments: list[PullRequestComment] = []
    for item in items:
        own_id = str(item.get("id") or "")
        thread_id = str(item.get("in_reply_to_id") or "") or own_id
        line = item.get("line") or item.get("original_line") or ""
        comments.append(
            PullRequestComment(
                INLINE,
                str(item.get("html_url") or ""),
                str(item.get("body") or ""),
                login_of(item.get("user")),
                str(item.get("created_at") or ""),
                thread_id=thread_id,
                own_id=own_id,
                path=str(item.get("path") or ""),
                line=str(line),
            )
        )
    return comments


def review_summaries(items: list[dict[str, object]]) -> list[PullRequestComment]:
    comments: list[PullRequestComment] = []
    for item in items:
        body = str(item.get("body") or "")
        if not body.strip():
            continue  # the review GitHub makes around a batch of inline comments
        comments.append(
            PullRequestComment(
                REVIEW_SUMMARY,
                str(item.get("html_url") or ""),
                body,
                login_of(item.get("user")),
                str(item.get("submitted_at") or ""),
            )
        )
    return comments


# The last look at GitHub in this process, and when it was made (time.monotonic). See the module docstring.
last_reading: tuple[float, Reading] | None = None


def read_open_pull_requests() -> Reading:
    """Every open pull request, with all three kinds of comment, and who the owner is.

    A look made in this process in the last `SECONDS_A_READING_IS_KEPT` is given again.
    """
    global last_reading
    if last_reading is not None and time.monotonic() - last_reading[0] < SECONDS_A_READING_IS_KEPT:
        return last_reading[1]
    reading = look_at_github()
    if reading.pull_requests is not None:
        last_reading = (time.monotonic(), reading)
    return reading


def look_at_github() -> Reading:
    owner = owner_login()
    succeeded, output, _complaint = factory_runner.run_program(
        [
            "gh",
            "pr",
            "list",
            "--state",
            "open",
            "--json",
            "number,url,title,headRefName,files,comments",
            "--limit",
            str(MOST_OPEN_PULL_REQUESTS_READ),
        ]
    )
    if not succeeded:
        return Reading(None, owner, ["GitHub could not be read, so the owner's comments on pull requests were not."])
    warnings: list[str] = []
    if not owner:
        warnings.append(
            "`gh api user` could not say whose account gh is signed in as, so no comment was taken for the "
            "owner's. Check `gh auth status`."
        )
    pull_requests: list[OpenPullRequest] = []
    for listed in json.loads(output):
        pull_requests.append(read_one_pull_request(listed, warnings))
    return Reading(pull_requests, owner, warnings)


def read_one_pull_request(
    listed: dict[str, object], warnings: list[str], kept: dict[str, tuple[str, list[PullRequestComment]]] | None = None
) -> OpenPullRequest:
    """One entry of `gh pr list`, with its inline comments and reviews read by two REST calls.

    `kept` is a caller's memory of pull requests it has read, keyed by address, each with the
    `updatedAt` it had and the inline comments and reviews found then. A pull request whose
    `updatedAt` is unchanged is not read again, because any new comment changes it. The merged list
    (`tools/factory/factory_merged.py`) uses it, so a pass every minute does not make two calls for
    each of days of merged pull requests. An entry with no `updatedAt` is always read.
    """
    url = str(listed.get("url") or "")
    number = int(str(listed.get("number") or 0))
    files: list[str] = []
    for changed in listed.get("files") or []:  # type: ignore[attr-defined]
        files.append(str(changed.get("path") or ""))
    comments = conversation_comments(listed)
    unread = ""
    updated_at = str(listed.get("updatedAt") or "")
    if kept is not None and updated_at and url in kept and kept[url][0] == updated_at:
        comments += kept[url][1]
    else:
        api_path = f"repos/{repository_of(url)}/pulls/{number}"
        inline_items = rest_items(f"{api_path}/comments")
        review_items = rest_items(f"{api_path}/reviews")
        if inline_items is None or review_items is None:
            unread = f"the inline review comments and reviews on {url} could not be read"
            warnings.append(f"The {unread}, so the owner's comments among them are not in this list.")
        else:
            found = inline_comments(inline_items) + review_summaries(review_items)
            comments += found
            if kept is not None and updated_at:
                kept[url] = (updated_at, found)
    return OpenPullRequest(
        number,
        url,
        str(listed.get("title") or ""),
        str(listed.get("headRefName") or ""),
        files,
        comments,
        unread,
        str(listed.get("mergedAt") or ""),
    )


# --- Telling the owner's comments apart ------------------------------------------


def is_an_agent_comment(body: str) -> bool:
    """Whether the comment begins with an agent marker, or ends with a seat trailer line (goodall-cgly)."""
    if body.lstrip().startswith(AGENT_COMMENT_STARTS):
        return True
    lines = body.rstrip().splitlines()
    return bool(lines) and SEAT_TRAILER_LINE.match(lines[-1]) is not None


def is_the_owners(comment: PullRequestComment, owner: str) -> bool:
    if not owner or comment.login != owner:
        return False
    return bool(comment.body.strip()) and not is_an_agent_comment(comment.body)


def comes_after(other: PullRequestComment, comment: PullRequestComment) -> bool:
    """Whether `other` was written after `comment`. Two inline comments in the same second go by id."""
    if other.created_at != comment.created_at:
        return other.created_at > comment.created_at
    return other.own_id.isdigit() and comment.own_id.isdigit() and int(other.own_id) > int(comment.own_id)


def is_answered(comment: PullRequestComment, pull_request: OpenPullRequest) -> bool:
    """A later comment in its inline thread, or a later agent comment that names its address."""
    for other in pull_request.comments:
        if other is comment or not comes_after(other, comment):
            continue
        if comment.kind == INLINE and other.kind == INLINE and other.thread_id == comment.thread_id:
            return True
        if is_an_agent_comment(other.body) and mentions(other.body, comment.url):
            return True
    return False


def mentions(text: str, url: str) -> bool:
    """Whether `text` names `url`, and not a longer address that only starts the same."""
    start = text.find(url)
    while start != -1:
        after = text[start + len(url) : start + len(url) + 1]
        if not after.isdigit():
            return True
        start = text.find(url, start + 1)
    return False


# --- Where each one stands -----------------------------------------------------


def texts_of_issues_linked_to(pull_request_url: str) -> list[tuple[dict[str, object], str]]:
    """Each issue linked to the pull request, closed ones too, with its description and comments as one text."""
    output = seat.bd_or_problem(["list", "--external-ref", pull_request_url, "--all", "--json", "--limit", "0"])
    found: list[tuple[dict[str, object], str]] = []
    for issue in json.loads(output):
        pieces = [str(issue.get("description") or "")]
        comments = json.loads(seat.bd_or_problem(["comments", str(issue.get("id")), "--json"]))
        for comment in comments:
            pieces.append(str(comment.get("text") or ""))
        found.append((issue, "\n".join(pieces)))
    return found


def states_on(pull_request: OpenPullRequest, owner: str, blocked_because: str = "") -> list[OwnerComment]:
    """Where each of the owner's comments on one pull request stands. Raises a problem when Beads cannot be read.

    `blocked_because` is why the caller will not queue anything on this pull request this pass (its
    issue is parked, say); it becomes the reason of every unqueued comment.
    """
    owner_comments: list[PullRequestComment] = []
    for comment in pull_request.comments:
        if is_the_owners(comment, owner):
            owner_comments.append(comment)
    if not owner_comments:
        return []

    linked = texts_of_issues_linked_to(pull_request.url)
    states: list[OwnerComment] = []
    for comment in owner_comments:
        if is_answered(comment, pull_request):
            states.append(OwnerComment(comment, pull_request, ANSWERED))
            continue
        queued_by = ""
        closed_by = ""
        for issue, text in linked:
            if not mentions(text, comment.url):
                continue
            if issue.get("status") == "closed":
                closed_by = str(issue.get("id"))
            else:
                queued_by = str(issue.get("id"))
        if queued_by:
            states.append(OwnerComment(comment, pull_request, QUEUED, issue_id=queued_by))
        elif closed_by:
            states.append(
                OwnerComment(
                    comment,
                    pull_request,
                    UNQUEUED,
                    reason=f"{closed_by}, which queued it, was closed with no answer under the comment",
                    closed_issue_id=closed_by,
                )
            )
        else:
            states.append(
                OwnerComment(
                    comment, pull_request, UNQUEUED, reason=blocked_because or "no pass of the factory has queued it"
                )
            )
    return states


def as_json(reading: Reading, states: list[OwnerComment]) -> str:
    listed: list[dict[str, str]] = []
    for item in states:
        listed.append(
            {
                "url": item.comment.url,
                "kind": item.comment.kind,
                "pull_request": item.pull_request.url,
                "created_at": item.comment.created_at,
                "state": item.state,
                "issue_id": item.issue_id,
                "reason": item.reason,
            }
        )
    return json.dumps({"owner": reading.owner, "comments": listed, "warnings": reading.warnings}, indent=2)


def as_text(reading: Reading, states: list[OwnerComment]) -> str:
    lines: list[str] = []
    if not states:
        lines.append("The owner has no comments on an open or recently merged pull request.")
    for item in states:
        if item.state == ANSWERED:
            lines.append(f"- answered: {item.comment.url}")
        elif item.state == QUEUED:
            lines.append(f"- queued in {item.issue_id}: {item.comment.url}")
        else:
            lines.append(f"- not queued ({item.reason}): {item.comment.url}")
    lines += reading.warnings
    return "\n".join(lines)
