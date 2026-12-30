"""Catch the factory up on pull requests that merged on GitHub (goodall-vx7h).

Why this exists. The owner merges on GitHub, and the factory used to learn of it late:
the hook that closes the issue of a merged pull request
(`.claude/hooks/pull_request_status.py`) runs only when some Claude session starts or is
prompted, so between prompts an issue whose work was on main stayed in progress and kept
everything it blocked out of the queues; an issue an owner's comment had sent back to open
was never closed at all; and the owner's comments on a pull request just before or after its
merge were never read, because the factory looked at open pull requests only.

What one pass does here, once a minute, from `tools/factory/main.py`:

1. One `gh pr list --state merged --base main` for every recently merged pull request. One
   call, not one for each pull request, so a pass every 60 seconds does not use up GitHub's
   hourly limit.
2. Closes each open or in-progress issue whose linked pull request is in that list, with the
   pull request in the reason, and sets `changed_beads` so the loop pushes Beads. The rule
   for "finished" is the hook's own (`is_finished`, loaded below), so it is written once: a
   pull request merged into another branch leaves its issue alone, as a stack needs.
3. For each pull request merged in the last `DAYS_A_MERGED_PULL_REQUEST_IS_READ` days, makes
   the same issue `tools/factory/factory_feedback.py` makes for an open pull request no
   seat holds, for each unanswered comment of the owner's that no issue has named.

Design decisions a reader would otherwise have to reverse-engineer:

- An issue made for late comments (`factory_late_comments_on` metadata) is never closed by this
  link: its external reference is the merged pull request, so that its comments count as queued,
  and the merge must not close the work the merge left undone. The hook skips it too.
- An issue a running session has taken is not closed under it. The session may be answering
  feedback on the very pull request that merged. "Taken" is what the send-back already uses
  (`factory_feedback.issues_in_hand`): the issue each running session took last. The pass
  closes it on the first pass after that session moves on.
- GitHub not answering changes nothing. No list means no closing and no new issues; the next
  pass tries again.
- A comment that a closed issue already named starts no work. That issue queued the comment,
  the seat did the work and its pull request merged: a second issue would do it twice. Only a
  comment nothing has named (written just before or after the merge) is queued. The cost: a
  seat that closed its issue without answering a queued comment is not asked again. The
  merge itself is the owner's judgment that the answer was enough.
- Each merged pull request's inline comments and reviews are read by REST calls, two for each
  pull request. They are read again only when its `updatedAt` changes
  (`factory_owner_comments.read_one_pull_request`), which any new comment changes.
- Standard library only (it runs under whichever `python3` is found).
"""

from __future__ import annotations

import importlib.util
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import ModuleType

import factory_feedback
import factory_owner_comments
import factory_runner
import seat

# The most merged pull requests one pass reads. A pass reads the newest; an older merge whose issue is
# still open is closed by the hook, which asks about each issue's own pull request.
MOST_MERGED_PULL_REQUESTS_READ = 100

# How long after a merge the owner's comments on a pull request are read for.
DAYS_A_MERGED_PULL_REQUEST_IS_READ = 3

HOOK_FILE = Path(__file__).resolve().parent.parent.parent / ".claude" / "hooks" / "pull_request_status.py"

# What the last pass read of each merged pull request's inline comments and reviews, by address.
kept_inline_readings: dict[str, tuple[str, list[factory_owner_comments.PullRequestComment]]] = {}


def the_hooks_rule() -> ModuleType:
    """The hook's module, loaded from its file, because `.claude/hooks/` is not a package."""
    specification = importlib.util.spec_from_file_location("pull_request_status", HOOK_FILE)
    assert specification is not None and specification.loader is not None
    module = importlib.util.module_from_spec(specification)
    # A dataclass looks its own module up by name while it is built, so the module must be there first.
    sys.modules[specification.name] = module
    specification.loader.exec_module(module)
    return module


def oldest_merge_read() -> str:
    """The earliest merge time whose comments are read, in the format GitHub gives times (UTC, so text compares)."""
    # `timezone.utc`, not `datetime.UTC`: the Mac's own python3, which runs the factory, is 3.9.
    now = datetime.now(timezone.utc)  # noqa: UP017
    earliest = now - timedelta(days=DAYS_A_MERGED_PULL_REQUEST_IS_READ)
    return earliest.strftime("%Y-%m-%dT%H:%M:%SZ")


def read_merged_pull_requests() -> tuple[list[factory_owner_comments.OpenPullRequest] | None, list[str], str]:
    """Every pull request recently merged into main, the warnings, and the owner's login.

    The first is None when GitHub could not be read at all.
    """
    owner = factory_owner_comments.owner_login()
    succeeded, output, _complaint = factory_runner.run_program(
        [
            "gh",
            "pr",
            "list",
            "--state",
            "merged",
            "--base",
            "main",
            "--json",
            "number,url,title,headRefName,files,comments,mergedAt,updatedAt",
            "--limit",
            str(MOST_MERGED_PULL_REQUESTS_READ),
        ]
    )
    if not succeeded:
        return None, ["GitHub could not be read, so merged pull requests were not."], owner
    warnings: list[str] = []
    pull_requests: list[factory_owner_comments.OpenPullRequest] = []
    oldest_read = oldest_merge_read()
    for listed in json.loads(output):
        # Both times are UTC in one format, so comparing the text compares the times.
        recent = str(listed.get("mergedAt") or "") >= oldest_read
        if recent:
            pull_requests.append(factory_owner_comments.read_one_pull_request(listed, warnings, kept_inline_readings))
        else:
            pull_requests.append(
                factory_owner_comments.OpenPullRequest(
                    int(str(listed.get("number") or 0)),
                    str(listed.get("url") or ""),
                    str(listed.get("title") or ""),
                    str(listed.get("headRefName") or ""),
                    [],
                    [],
                    merged_at=str(listed.get("mergedAt") or ""),
                )
            )
    return pull_requests, warnings, owner


def recently_merged(
    pull_requests: list[factory_owner_comments.OpenPullRequest],
) -> list[factory_owner_comments.OpenPullRequest]:
    """The pull requests whose comments are read: those with comments loaded, which are the recent ones."""
    oldest_read = oldest_merge_read()
    recent: list[factory_owner_comments.OpenPullRequest] = []
    for pull_request in pull_requests:
        if pull_request.merged_at >= oldest_read:
            recent.append(pull_request)
    return recent


def issues_waiting_on_a_pull_request() -> list[dict[str, object]]:
    """Open and in-progress issues whose external reference is a pull request."""
    found: list[dict[str, object]] = []
    for status in ["in_progress", "open"]:
        for issue in json.loads(seat.bd_or_problem(["list", "--status", status, "--json", "--limit", "0"])):
            if "/pull/" in str(issue.get("external_ref") or ""):
                found.append(issue)
    return found


def close_issues_of_merged_pull_requests(
    merged: list[factory_owner_comments.OpenPullRequest], report: factory_runner.PassReport
) -> None:
    """Close each open or in-progress issue linked to a pull request that merged into main."""
    rule = the_hooks_rule()
    merged_addresses = {pull_request.url for pull_request in merged}
    in_hand = factory_feedback.issues_in_hand()
    for issue in issues_waiting_on_a_pull_request():
        issue_id = str(issue.get("id"))
        address = str(issue.get("external_ref")).strip()
        # The list asked for main as the base, so a listed pull request is finished; the rule is asked anyway.
        if address not in merged_addresses or not rule.is_finished("MERGED", "main"):
            continue
        if issue_id in in_hand or rule.is_for_late_comments(issue):
            continue
        seat.bd_or_problem(
            [
                "close",
                issue_id,
                "--reason",
                rule.closing_reason(address, "the factory's pass"),
                "--actor",
                str(issue.get("assignee") or "factory"),
                "--force",
            ]
        )
        report.changed_beads = True
        report.lines.append(f'Closed {issue_id} ("{issue.get("title")}"): {address} has merged into main.')


def queue_owner_comments_on_merged_pull_requests(
    merged: list[factory_owner_comments.OpenPullRequest], owner: str, report: factory_runner.PassReport
) -> None:
    """Make an issue for each recently merged pull request that has an owner comment nothing has named."""
    for pull_request in recently_merged(merged):
        factory_feedback.queue_on_a_new_issue(pull_request, owner, report, merged=True)


def catch_up_on_merges() -> factory_runner.PassReport:
    """Close what merged and queue the owner's late comments. Reads GitHub once, writes Beads only."""
    report = factory_runner.PassReport()
    merged, warnings, owner = read_merged_pull_requests()
    report.lines += warnings
    if merged is None:
        return report
    close_issues_of_merged_pull_requests(merged, report)
    queue_owner_comments_on_merged_pull_requests(merged, owner, report)
    return report
