"""One list of what waits on the owner, and telling them when it grows (goodall-5t1).

Why this exists. On 2026-12-07 a parked issue, a seat skipped until the
owner looked, and a draft pull request that other work stood on all waited
on the owner at once. Each was shown only in the factory's tmux pane or in
`factory.py watch`, so the owner found them by reading pull requests. This
module gathers every kind into one list, each item with the step to take.

Who calls it. `tools/factory.py waiting` prints the list; `tools/factory.py`
tick and run call `tell_the_owner_of_what_is_new` once a pass; the history
page (`tools/factory/factory_history.py`) shows the list at its top; and
`tools/factory.py watch` shows it at its foot (`list_shown_by_watch`).

What waits on the owner:

- (listed first, under a heading of its own, and announced like the rest) an issue brought in from a GitHub
  issue an alpha tester wrote, labeled from-alpha and open, those where the person could not go on first
  (`tools/factory/factory_alpha.py`, goodall-xnjl.3). Nothing a stranger typed is shown here: the text is
  the fixed answer of the issue form;
- an issue the factory parked;
- a seat skipped until the owner looks (its last session left no handoff);
- (listed apart, under "Defaults taken for you", and never announced: a default a seat or the coordinator
  took on the owner's behalf, until the owner marks it seen; `tools/factory/factory_defaults.py`);
- an issue labeled needs-human-input or needs-human-factory-judgment;
- an open pull request whose latest merge outcome, in its current review
  round, sends it to the owner or says it always waits for the owner;
- an open pull request that another open one is stacked on, and an open
  draft that another open pull request cites (in its description or a
  comment): other work stands on it, so the owner has to merge or settle it.

What waits on a seat, listed apart:

- an open pull request that cannot merge as it stands;
- an open pull request the factory sent back because it holds merged-in work its author's verdict did not
  cover, until the seat gives a fresh author's verdict on the head or moves it (goodall-icaz);
- a comment of the owner's on an open pull request, more than half an hour
  old, that is neither answered nor queued on an issue, with its age and
  the reason (`tools/factory/factory_owner_comments.py`, goodall-arl4). A pass
  queues each one it can, so one listed here is one the factory failed to
  queue, or held back: its issue is parked, or a running session has it.

Design decisions a reader would otherwise have to reverse-engineer:

- Each item has a `key` that stays the same while the item waits, such as
  `skipped capture`. A pass compares the keys with those it told the owner
  of last time, kept in `.git/goodall-factory/owner-told.json`, and tells
  the owner only of the new ones. An item that goes away and comes back is
  told again, because the file holds only what waited at the last pass.
- When GitHub cannot be read, the pull request items are missing from that
  pass, not gone: the keys told before are kept, so they are not told again
  when GitHub answers.
- Each time the list is gathered it is saved, whole, in
  `.git/goodall-factory/owner-waiting.json`. `watch` redraws every five
  seconds, and gathering asks GitHub, so `watch` shows the saved list while
  it is under a minute old and gathers again only after that. A pass runs
  once a minute, so while the factory is on, `watch` rarely gathers at all.
  `watch` and `waiting` therefore list the same items, at most a minute
  apart (goodall-23i). The file is rebuilt at every gathering, so it keeps
  no shape of its own worth upgrading: one it cannot read is gathered again.
- The owner is told with a macOS notification through `osascript`, the text
  passed as an argument so no quoting can change it. When `osascript`
  fails, the pass reports that with the reason it gave and goes on. The
  trap: `osascript` exits 0 even when macOS's notification settings for
  Script Editor, under whose name it posts, keep the notification off the
  screen. A notification that never appears with no report line means
  those settings.
- Not goodall's own notifications (goodall-kxq, decided by the
  setup-and-surfaces seat, which owns them). Goodall posts its
  notifications through the menu bar icon's helper in
  `/Applications/goodall.app` (`src/goodall/surfaces/notifications.py`,
  ADR 0024). The factory runs in a development account that need not have
  goodall installed, and that bundle's notification permission belongs to
  whoever records an eval, so the owner's development messages neither
  depend on it nor appear under goodall's name.
- Standard library only (it runs under whichever `python3` is found).
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass

import factory_alpha
import factory_defaults
import factory_feedback
import factory_hold
import factory_log
import factory_owner_comments
import factory_review
import factory_runner
import factory_snapshot
import factory_unmergeable
import factory_usage
import seat

LABELS_THAT_ASK_FOR_THE_OWNER = [factory_runner.NEEDS_HUMAN_INPUT, "needs-human-factory-judgment"]
OUTCOMES_THAT_WAIT_FOR_THE_OWNER = [factory_review.TO_OWNER, factory_review.WAITS_FOR_OWNER]
PULL_REQUEST_KEY_START = "pull request "
NOTIFICATION_TITLE = "goodall factory"
# A macOS banner shows its title and about two lines of text before it is cut
# off, so the text is kept to what two lines hold (goodall-vb3r).
BANNER_MOST_CHARACTERS = 70
# Each kind of item in a banner: its name for one, and for more than one.
KIND_IN_WORDS = {
    "alpha_stopped": ("alpha report: a person could not go on", "alpha reports: people could not go on"),
    "alpha_bug": ("alpha bug report", "alpha bug reports"),
    "alpha_idea": ("alpha idea", "alpha ideas"),
    "parked": ("parked issue", "parked issues"),
    "skipped": ("skipped seat", "skipped seats"),
    "asks": ("issue that asks for you", "issues that ask for you"),
    "pull_request": ("pull request to decide", "pull requests to decide"),
    "stacked_on": ("pull request others stand on", "pull requests others stand on"),
    "cited_draft": ("draft others cite", "drafts others cite"),
    "default": ("default taken for you", "defaults taken for you"),
}
LIST_FILE_NAME = "owner-waiting.json"
LIST_FILE_VERSION = 1
# How old a saved list `watch` still shows: one pass of the factory's loop.
MOST_SECONDS_WATCH_SHOWS_A_SAVED_LIST = factory_runner.SECONDS_BETWEEN_PASSES
MOST_OPEN_PULL_REQUESTS_READ = 200
# How long a comment of the owner's may go unqueued before it is listed: a pass runs once a minute.
SECONDS_BEFORE_AN_UNQUEUED_COMMENT_IS_LISTED = 30 * 60


@dataclass
class WaitingItem:
    key: str  # the same while the item waits; see the module docstring
    # alpha_stopped, alpha_bug, alpha_idea, parked, skipped, asks, pull_request, stacked_on, cited_draft,
    # waits_on_seat, owner_comment, default
    kind: str
    what: str
    next_step: str
    waiting_on: str = "owner"  # "owner", or the key of the seat that has to fix the pull request


@dataclass
class WaitingList:
    items: list[WaitingItem]
    warnings: list[str]
    github_was_read: bool


DEFAULTS_HEADING = "Defaults taken for you:"
# The kind of each alpha item, loudest first: the person could not go on, then a bug, then an idea.
ALPHA_KINDS = ["alpha_stopped", "alpha_bug", "alpha_idea"]
ALPHA_KIND_OF_ISSUE_KIND = {
    factory_alpha.STOPPED: "alpha_stopped",
    factory_alpha.BUG: "alpha_bug",
    factory_alpha.IDEA: "alpha_idea",
}


def alpha_items(snapshot: factory_snapshot.Snapshot) -> list[WaitingItem]:
    """One item for each open issue brought in from a GitHub issue (goodall-xnjl.3), could-not-go-on first.

    The words come from the issue form's fixed answers and the issue's own address, never from what the
    stranger typed: see `factory_alpha.py`.
    """
    items: list[WaitingItem] = []
    for issue in issues_with_label(factory_alpha.LABEL, snapshot):
        issue_id = str(issue.get("id"))
        metadata = factory_runner.metadata_of(issue)
        kind = ALPHA_KIND_OF_ISSUE_KIND.get(metadata.get("alpha_kind", ""), "alpha_bug")
        answer = metadata.get("alpha_answer") or "no answer found"
        address = metadata.get(factory_alpha.ADDRESS_KEY, "")
        items.append(
            WaitingItem(
                f"alpha {issue_id}",
                kind,
                f"{issue_in_words(issue)} is from a person trying goodall. They answered: {answer} GitHub: {address}",
                f"bd show {issue_id}; read it on GitHub, reply there and close it there, then bd close {issue_id}",
            )
        )
    ranked: list[WaitingItem] = []
    for kind in ALPHA_KINDS:
        for item in items:
            if item.kind == kind:
                ranked.append(item)
    return ranked


def default_items(snapshot: factory_snapshot.Snapshot) -> list[WaitingItem]:
    """One item for each issue with a default the owner has not seen (goodall-0oup).

    It waits on nothing: the owner may reverse it, and `as_text` shows these apart from what waits on them.
    """
    by_issue: dict[str, list[dict[str, object]]] = {}
    for default in factory_defaults.not_seen(snapshot.log_entries):
        by_issue.setdefault(str(default.get("issue_id")), []).append(default)
    items: list[WaitingItem] = []
    for issue_id, defaults in by_issue.items():
        issue = snapshot.issues.get(issue_id, {"id": issue_id})
        texts: list[str] = []
        for default in defaults:
            texts.append(f"{default.get('default')} (by {default.get('by')})")
        items.append(
            WaitingItem(
                f"default {issue_id}",
                "default",
                f"{issue_in_words(issue)}: " + " ".join(texts),
                f"{factory_defaults.SEEN_COMMAND} {issue_id}; to reverse it, change the issue and say so in a comment",
            )
        )
    return items


# --- Gathering -----------------------------------------------------------------


def issue_in_words(issue: dict[str, object]) -> str:
    return f'{issue.get("id")} ("{issue.get("title") or ""}")'


def issues_with_label(label: str, snapshot: factory_snapshot.Snapshot) -> list[dict[str, object]]:
    """The issues not closed that carry a label, in the snapshot's order."""
    found: list[dict[str, object]] = []
    for issue in snapshot.issues.values():
        labels = issue.get("labels") or []
        assert isinstance(labels, list)
        if label in labels and issue.get("status") != "closed":
            found.append(issue)
    return found


def issue_items(snapshot: factory_snapshot.Snapshot) -> list[WaitingItem]:
    """Parked issues, then issues that ask for the owner. An issue is listed once."""
    items: list[WaitingItem] = []
    listed: set[str] = set()
    for issue in issues_with_label(factory_alpha.LABEL, snapshot):
        listed.add(str(issue.get("id")))  # listed under the alpha heading only
    for issue in issues_with_label(factory_runner.PARKED, snapshot):
        issue_id = str(issue.get("id"))
        if issue_id in listed:
            continue
        listed.add(issue_id)
        items.append(
            WaitingItem(
                f"parked {issue_id}",
                "parked",
                f"{issue_in_words(issue)} is parked after failed attempts.",
                f"bd show {issue_id}; its last comment says how to put it back in the queue",
            )
        )
    for label in LABELS_THAT_ASK_FOR_THE_OWNER:
        for issue in issues_with_label(label, snapshot):
            issue_id = str(issue.get("id"))
            if issue_id in listed:
                continue
            listed.add(issue_id)
            items.append(
                WaitingItem(
                    f"asks {issue_id}",
                    "asks",
                    f"{issue_in_words(issue)} is labeled {label}.",
                    f"bd show {issue_id}; answer it, then remove the label",
                )
            )
    return items


def skipped_seat_items(snapshot: factory_snapshot.Snapshot) -> list[WaitingItem]:
    """The seats skipped until the owner looks, by the same test `factory_runner.status` uses.

    It does not call `status`, which reads every seat's queue too: this runs on every pass.
    """
    items: list[WaitingItem] = []
    for seat_key in seat.SEAT_KEYS:
        metadata = factory_runner.metadata_of(snapshot.seat_issue(seat_key) or {})
        seat_record = seat.seat_from_issue(seat_key, snapshot.seat_issue(seat_key))
        if factory_runner.in_flight_for(metadata) is not None or seat_record.is_held:
            continue
        if not factory_runner.waits_for_the_owner_to_look(seat_key, metadata, snapshot.comments_on_seat(seat_key)):
            continue
        items.append(
            WaitingItem(
                f"skipped {seat_key}",
                "skipped",
                f"The {seat_key} seat is skipped until you look: its last agent session left no handoff note.",
                f"{factory_runner.COMMAND} looked {seat_key}",
            )
        )
    return items


def usage_pause_items() -> list[WaitingItem]:
    """The pause of new sessions for weekly usage, when there is one (goodall-y44a). Nothing for the owner to do."""
    usage = factory_runner.current_usage()
    if not usage["paused"]:
        return []
    return [
        WaitingItem(
            "usage paused",
            "usage_paused",
            factory_usage.pause_sentence(usage),
            "Nothing: starts resume at the reset. "
            "To start sooner, raise USAGE_STOP_AT in tools/factory/factory_settings.py.",
        )
    ]


def latest_outcomes(entries: list[dict[str, object]]) -> dict[str, dict[str, object]]:
    """Each pull request's latest merge outcome in its current review round, by its address."""
    latest: dict[str, dict[str, object]] = {}
    for entry in entries:
        url = str(entry.get("pull_request") or "")
        if not url:
            continue
        if entry.get("kind") in factory_review.ROUND_ENDING_KINDS:
            # The code changed or went back to its seat: an earlier outcome is about code that is gone.
            latest.pop(url, None)
        elif entry.get("kind") == "merge_outcome":
            latest[url] = entry
    return latest


def open_pull_requests() -> list[dict[str, object]] | None:
    """Every open pull request, or None when GitHub could not be read."""
    succeeded, output, _complaint = factory_runner.run_program(
        [
            "gh",
            "pr",
            "list",
            "--state",
            "open",
            "--json",
            "number,url,title,isDraft,headRefName,baseRefName,headRefOid,mergeable,statusCheckRollup,commits,body,comments",
            "--limit",
            str(MOST_OPEN_PULL_REQUESTS_READ),
        ]
    )
    if not succeeded:
        return None
    found: list[dict[str, object]] = json.loads(output)
    return found


def text_of(pull_request: dict[str, object]) -> str:
    """A pull request's description and comments, where it would cite another."""
    pieces = [str(pull_request.get("body") or "")]
    for comment in pull_request.get("comments") or []:  # type: ignore[attr-defined]
        pieces.append(str(comment.get("body") or ""))
    return "\n".join(pieces)


def mentions(text: str, url: str) -> bool:
    """Whether `text` names the pull request at `url`, and not one whose number only starts the same."""
    start = text.find(url)
    while start != -1:
        after = text[start + len(url) : start + len(url) + 1]
        if not after.isdigit():
            return True
        start = text.find(url, start + 1)
    return False


def pull_request_items(
    pull_requests: list[dict[str, object]],
    entries: list[dict[str, object]] | None = None,
    issues: list[dict[str, object]] | None = None,
) -> list[WaitingItem]:
    """What the open pull requests ask of the owner.

    `entries` is the log and `issues` every issue Beads holds, when a view has read them already.
    A pull request the factory sent back for merged-in work (goodall-81b) is listed under its seat until
    the seat gives a fresh author's verdict or moves the head, from the issue and the log, with no gh call.
    """
    items: list[WaitingItem] = []
    if entries is None:
        entries = factory_log.read_entries()
    outcomes = latest_outcomes(entries)
    if issues is None:
        issues = json.loads(seat.bd_or_problem(["list", "--json", "--limit", "0"]))
    seats = factory_unmergeable.seats_by_pull_request_from(issues)
    if issues is None:
        held = factory_hold.held_pull_request_addresses_in_beads()
    else:
        held = factory_hold.held_pull_request_addresses(issues)
    for pull_request in pull_requests:
        url = str(pull_request.get("url"))
        if url in held:
            continue
        number = pull_request.get("number")
        look = f"gh pr view {number} --web"

        # A pull request that cannot merge waits on the seat that wrote it, whatever else is true of it.
        problem = factory_unmergeable.problem_with(pull_request)
        if not problem and url in seats:
            # Sent back for merged-in work: nothing is wrong on GitHub, so read the send-back's own record.
            for issue in issues:
                if issue.get("external_ref") == url and factory_unmergeable.sent_back_for_merged_in_work(
                    pull_request, issue, entries
                ):
                    problem = factory_unmergeable.HOLDS_UNCOVERED_WORK
        if problem and url in seats:
            items.append(
                WaitingItem(
                    f"{PULL_REQUEST_KEY_START}{url} on its seat",
                    "waits_on_seat",
                    f"{url} waits on the {seats[url]} seat: {problem}.",
                    "none for you: the factory sends it back to the seat",
                    seats[url],
                )
            )
            continue

        outcome = outcomes.get(url)
        if outcome is not None and outcome.get("outcome") in OUTCOMES_THAT_WAIT_FOR_THE_OWNER:
            reasons = " ".join(str(reason) for reason in outcome.get("reasons") or [])  # type: ignore[attr-defined]
            items.append(
                WaitingItem(
                    f"{PULL_REQUEST_KEY_START}{url}",
                    "pull_request",
                    f"{url} waits for you to merge it or say what to change. {reasons}".strip(),
                    look,
                )
            )

        head = str(pull_request.get("headRefName") or "")
        stacked: list[str] = []
        citing: list[str] = []
        for other in pull_requests:
            if other is pull_request:
                continue
            if head and other.get("baseRefName") == head:
                stacked.append(str(other.get("url")))
            elif pull_request.get("isDraft") and mentions(text_of(other), url):
                citing.append(str(other.get("url")))
        if stacked:
            items.append(
                WaitingItem(
                    f"{PULL_REQUEST_KEY_START}stacked on {url}",
                    "stacked_on",
                    f"{url} has open work stacked on it: {', '.join(stacked)}. It merges first.",
                    look,
                )
            )
        if citing:
            items.append(
                WaitingItem(
                    f"{PULL_REQUEST_KEY_START}cited draft {url}",
                    "cited_draft",
                    f"{url} is a draft, and other open work cites it: {', '.join(citing)}. "
                    "Finish it, or say what happens to what stands on it.",
                    look,
                )
            )
    return items


def age_in_words(seconds: float) -> str:
    minutes = int(seconds // 60)
    if minutes < 120:
        return f"{minutes} minutes"
    hours = minutes // 60
    if hours < 48:
        return f"{hours} hours"
    return f"{hours // 24} days"


def owner_comment_items(snapshot: factory_snapshot.Snapshot) -> tuple[list[WaitingItem], list[str]]:
    """The owner's comments more than half an hour old that are neither answered nor queued, and any warnings.

    Beads is read only through `snapshot`, so this adds no calls to a view's budget (goodall-g6t.1).
    """
    reading = factory_owner_comments.read_open_pull_requests()
    if reading.pull_requests is None:
        return [], reading.warnings
    linked: dict[str, dict[str, object]] = {}
    for linked_issue in factory_feedback.issues_with_pull_requests(list(snapshot.issues.values())):
        linked[str(linked_issue.get("external_ref"))] = linked_issue
    seat_issues: dict[str, dict[str, object] | None] = {}
    for seat_key in seat.SEAT_KEYS:
        seat_issues[seat_key] = snapshot.seat_issue(seat_key)
    in_hand = factory_feedback.issues_in_hand(seat_issues)
    items: list[WaitingItem] = []
    held = factory_hold.held_pull_request_addresses(list(snapshot.issues.values()))
    for pull_request in reading.pull_requests:
        if pull_request.url in held:
            continue
        issue = linked.get(pull_request.url)
        blocked_because = factory_feedback.why_nothing_is_queued_on(issue, in_hand)
        if issue is not None:
            waiting_on = str(issue.get("assignee"))
        else:
            waiting_on = factory_feedback.seat_whose_charter_covers(pull_request.files) or "the router"
        for state in factory_owner_comments.states_on(pull_request, reading.owner, blocked_because):
            if state.state != factory_owner_comments.UNQUEUED:
                continue
            age = factory_runner.seconds_since(state.comment.created_at)
            if age < SECONDS_BEFORE_AN_UNQUEUED_COMMENT_IS_LISTED:
                continue
            items.append(
                WaitingItem(
                    f"owner comment {state.comment.url}",
                    "owner_comment",
                    f"Your {state.comment.kind} {state.comment.url}, {age_in_words(age)} old, is neither answered "
                    f"nor queued: {state.reason}.",
                    f"`{factory_runner.COMMAND} tick` queues it, or answer it on the pull request",
                    waiting_on,
                )
            )
    return items, reading.warnings


def gather(snapshot: factory_snapshot.Snapshot | None = None) -> WaitingList:
    """Everything that waits on the owner. Raises a problem when Beads cannot be read.

    Beads is read once, in `snapshot`, which a view that has one already passes in (goodall-g6t.1).
    """
    if snapshot is None:
        snapshot = factory_snapshot.take()
    items = (
        alpha_items(snapshot)
        + issue_items(snapshot)
        + skipped_seat_items(snapshot)
        + usage_pause_items()
        + default_items(snapshot)
    )
    warnings: list[str] = []
    pull_requests = open_pull_requests()
    if pull_requests is None:
        warnings.append(
            "GitHub could not be read, so pull requests are not in this list. Check `gh auth status`, "
            "then run this again."
        )
    else:
        items += pull_request_items(pull_requests, snapshot.log_entries, list(snapshot.issues.values()))
        comment_items, comment_warnings = owner_comment_items(snapshot)
        items += comment_items
        warnings += comment_warnings
    return WaitingList(items, warnings, pull_requests is not None)


def save(waiting: WaitingList) -> None:
    """Keep the list just gathered, for `watch` to show (see the module docstring)."""
    items: list[dict[str, str]] = []
    for item in waiting.items:
        items.append(asdict(item))
    saved = {
        "version": LIST_FILE_VERSION,
        "gathered_at": seat.now_in_utc(),
        "items": items,
        "warnings": waiting.warnings,
        "github_was_read": waiting.github_was_read,
    }
    factory_runner.factory_folder().joinpath(LIST_FILE_NAME).write_text(json.dumps(saved, indent=2) + "\n")


def gather_and_save(snapshot: factory_snapshot.Snapshot | None = None) -> WaitingList:
    """Gather the list, as `gather` does, and keep it for `watch`."""
    waiting = gather(snapshot)
    save(waiting)
    return waiting


def saved_list_if_recent() -> WaitingList | None:
    """The list saved in the last minute, or None when there is none or it cannot be read."""
    try:
        saved = json.loads(factory_runner.factory_folder().joinpath(LIST_FILE_NAME).read_text())
        if saved.get("version") != LIST_FILE_VERSION:
            return None
        gathered_at = str(saved["gathered_at"])
        items: list[WaitingItem] = []
        for item in saved["items"]:
            items.append(
                WaitingItem(
                    str(item["key"]),
                    str(item["kind"]),
                    str(item["what"]),
                    str(item["next_step"]),
                    str(item.get("waiting_on") or "owner"),
                )
            )
        warnings = [str(warning) for warning in saved["warnings"]]
        github_was_read = bool(saved["github_was_read"])
    except (OSError, json.JSONDecodeError, KeyError, TypeError, AttributeError):
        return None
    age = factory_runner.seconds_since(gathered_at)
    # A time in the future (a clock set back) is not trusted as recent.
    if age < 0 or age > MOST_SECONDS_WATCH_SHOWS_A_SAVED_LIST:
        return None
    return WaitingList(items, warnings, github_was_read)


def list_shown_by_watch(snapshot: factory_snapshot.Snapshot | None = None) -> WaitingList:
    """The saved list while it is under a minute old, or a new one, gathered and saved."""
    recent = saved_list_if_recent()
    if recent is not None:
        return recent
    return gather_and_save(snapshot)


# --- Showing -------------------------------------------------------------------


def owner_items(waiting: WaitingList) -> list[WaitingItem]:
    """The items that wait on the owner, not on a seat."""
    found: list[WaitingItem] = []
    for item in waiting.items:
        if item.waiting_on == "owner":
            found.append(item)
    return found


# Most urgent first. A kind not listed (a due calibration is not an item) sorts after every listed kind.
KINDS_LOUDEST_FIRST = [
    *ALPHA_KINDS,
    "asks",
    "parked",
    "skipped",
    "pull_request",
    "stacked_on",
    "cited_draft",
    "owner_comment",
    "default",
]
MOST_ITEMS_SHOWN_FIRST = 3


def loudest(
    items: list[WaitingItem], count: int = MOST_ITEMS_SHOWN_FIRST
) -> tuple[list[WaitingItem], list[WaitingItem]]:
    """Split the owner's items into the `count` loudest and the rest, for the views that lead with a few.

    Python's sort is stable, so items of one kind keep the order they were given in.
    """

    def rank(item: WaitingItem) -> int:
        if item.kind in KINDS_LOUDEST_FIRST:
            return KINDS_LOUDEST_FIRST.index(item.kind)
        return len(KINDS_LOUDEST_FIRST)

    ranked = sorted(items, key=rank)
    return ranked[:count], ranked[count:]


def seat_items(waiting: WaitingList) -> list[WaitingItem]:
    """The items that wait on a seat: a pull request that cannot merge as it stands."""
    found: list[WaitingItem] = []
    for item in waiting.items:
        if item.waiting_on != "owner":
            found.append(item)
    return found


def as_json(waiting: WaitingList) -> str:
    listed: list[dict[str, str]] = []
    for item in waiting.items:
        listed.append(asdict(item))
    return json.dumps({"waiting": listed, "warnings": waiting.warnings}, indent=2)


def as_text(waiting: WaitingList) -> str:
    lines: list[str] = []
    for_the_owner = []
    defaults = []
    alpha = []
    for item in owner_items(waiting):
        if item.kind == "default":
            defaults.append(item)
        elif item.kind in ALPHA_KINDS:
            alpha.append(item)
        else:
            for_the_owner.append(item)
    if alpha:
        lines.append(factory_alpha.HEADING)
        for item in alpha:
            lines.append(f"- {item.what}")
            lines.append(f"  Next: {item.next_step}")
    if not for_the_owner:
        if not alpha:
            lines.append("Nothing waits on you.")
    else:
        lines.append("Waiting on you:")
        for item in for_the_owner:
            lines.append(f"- {item.what}")
            lines.append(f"  Next: {item.next_step}")
    if defaults:
        lines.append(DEFAULTS_HEADING)
        for item in defaults:
            lines.append(f"- {item.what}")
            lines.append(f"  Next: {item.next_step}")
    for_seats = seat_items(waiting)
    if for_seats:
        lines.append("Waiting on a seat:")
        for item in for_seats:
            lines.append(f"- {item.what}")
    lines += waiting.warnings
    return "\n".join(lines)


# --- Telling the owner ---------------------------------------------------------


def keys_told_before() -> set[str]:
    try:
        found = json.loads(factory_runner.factory_folder().joinpath("owner-told.json").read_text())
    except (OSError, json.JSONDecodeError):
        return set()
    return set(found.get("keys") or [])


def notify(text: str) -> str:
    """Hand a macOS notification to `osascript`. Returns why it failed, or "" when it did not.

    "" means `osascript` accepted it, not that it reached the screen: see the
    module docstring for the settings that can still keep it off.
    """
    succeeded, _output, complaint = factory_runner.run_program(
        [
            "osascript",
            "-e",
            "on run argv",
            "-e",
            f'display notification (item 1 of argv) with title "{NOTIFICATION_TITLE}"',
            "-e",
            "end run",
            text,
        ]
    )
    if succeeded:
        return ""
    return complaint or "osascript failed and gave no reason"


def kind_in_words(kind: str, count: int) -> str:
    one, more_than_one = KIND_IN_WORDS.get(kind, ("thing", "things"))
    if count == 1:
        return one
    return more_than_one


def banner_text(new_items: list[WaitingItem]) -> str:
    """What the notification says: how many new items, and of what kind.

    Only the count and the kind fit in a banner (goodall-vb3r). An earlier
    text began a sentence about the first item and ended with a command to
    type, and the banner cut it off before either could be read. The items
    themselves, each with its next step, are in the pass's report and in
    `factory.py waiting`.
    """
    count_of_each_kind: dict[str, int] = {}
    for item in new_items:
        count_of_each_kind[item.kind] = count_of_each_kind.get(item.kind, 0) + 1
    total = len(new_items)
    verb = "waits" if total == 1 else "wait"
    if len(count_of_each_kind) == 1:
        (kind,) = count_of_each_kind
        return f"{total} new {kind_in_words(kind, total)} {verb} on you."
    commonest_kind = ""
    commonest_count = 0
    # Ties go to the kind seen first, which is the order the list is gathered in.
    for kind, count in count_of_each_kind.items():
        if count > commonest_count:
            commonest_kind = kind
            commonest_count = count
    if commonest_count == 1:
        return f"{total} new things of different kinds wait on you."
    return (
        f"{total} new things wait on you, {commonest_count} of them {kind_in_words(commonest_kind, commonest_count)}."
    )


def tell_the_owner_of_what_is_new() -> factory_runner.PassReport:
    """Once a pass: tell the owner of each item that was not waiting at the last pass."""
    report = factory_runner.PassReport()
    waiting = gather_and_save()
    told_before = keys_told_before()
    keys_now: set[str] = set()
    for item in owner_items(waiting):
        if item.kind != "default":  # a default is listed, never announced
            keys_now.add(item.key)
    if not waiting.github_was_read:
        for key in told_before:
            if key.startswith(PULL_REQUEST_KEY_START):
                keys_now.add(key)

    new_items: list[WaitingItem] = []
    for item in owner_items(waiting):
        if item.kind != "default" and item.key not in told_before:
            new_items.append(item)

    if new_items:
        failure = notify(banner_text(new_items))
        if failure:
            report.lines.append(f"The owner could not be notified ({failure}). The new items follow.")
        for item in new_items:
            report.lines.append(f"New, waits on you: {item.what} Next: {item.next_step}")
        factory_runner.record(
            "owner_told",
            f"The owner was told of {len(new_items)} new thing(s) waiting on them.",
            keys=[item.key for item in new_items],
        )

    factory_runner.factory_folder().joinpath("owner-told.json").write_text(
        json.dumps({"keys": sorted(keys_now)}, indent=2)
    )
    return report
