"""Move a stacked pull request onto its new base when the pull request below it merges (goodall-y2j2).

Why this exists. A pull request stacked on another has that one's branch as its base. When the lower one
merges, GitHub leaves the upper one pointing at the old branch, and the coordinator had to retarget it by
hand (16 times on 2026-12-09) before anything else about it could be judged.

Who calls it. `tools/factory.py tick` and `run`, once a pass, before `factory_unmergeable`.

What it does. For each open pull request whose base is not `main`, it asks GitHub for a merged pull request
whose head is that base branch. When there is one, it retargets the open pull request to the merged one's own
base (so a three-deep stack steps down one level at a time), and comments on the issue that owns it, so the
seat sees the change on its next wake.

Design decisions a reader would otherwise have to reverse-engineer:

- It never merges anything and never resolves a conflict. A pull request that merges cleanly is retargeted
  and left for CI. One that now conflicts is found by `factory_unmergeable` on a later pass, because GitHub
  says `UNKNOWN` for a while after a base changes, and that module sends the issue back to its seat with the
  instruction to merge the new base in.
- Nothing is remembered. After the retarget the pull request's base is no longer the merged branch, so the
  same pull request is never found twice. A pull request with no issue is still retargeted; it just has no
  one to tell.
- A failed read or edit says nothing and is tried again on the next pass.
- Standard library only (it runs under whichever `python3` is found).
"""

from __future__ import annotations

import json

import factory_feedback
import factory_runner

DEFAULT_BRANCH = "main"


def read_open_pull_requests() -> list[dict[str, object]]:
    succeeded, output, _complaint = factory_runner.run_program(
        ["gh", "pr", "list", "--state", "open", "--json", "number,url,headRefName,baseRefName", "--limit", "100"]
    )
    if not succeeded:
        return []
    found: list[dict[str, object]] = json.loads(output)
    return found


def merged_base_of(branch: str) -> str:
    """The base the merged pull request whose head was this branch went into, or "" when none merged."""
    succeeded, output, _complaint = factory_runner.run_program(
        ["gh", "pr", "list", "--head", branch, "--state", "merged", "--json", "number,baseRefName", "--limit", "5"]
    )
    if not succeeded:
        return ""
    merged: list[dict[str, object]] = json.loads(output)
    if not merged:
        return ""
    return str(merged[0].get("baseRefName") or "")


def retarget_comment(pull_request_url: str, old_base: str, new_base: str) -> str:
    return "\n".join(
        [
            f"[factory] Retargeted {pull_request_url} from `{old_base}` to `{new_base}`, because the pull request "
            f"below it merged.",
            "",
            f"Merge `{new_base}` into this branch (never rebase: another may be stacked on it) if the pull "
            "request now conflicts or is behind. If it merges cleanly, nothing is needed; CI runs on its own.",
            "",
        ]
    )


def retarget_stacked() -> factory_runner.PassReport:
    """One look at every open pull request. Retargets each whose base branch's pull request has merged."""
    report = factory_runner.PassReport()
    # Read lazily: a pass that retargets nothing, nearly every pass, must not ask Beads for anything.
    issue_by_pull_request: dict[str, dict[str, object]] | None = None

    for pull_request in read_open_pull_requests():
        old_base = str(pull_request.get("baseRefName") or "")
        if not old_base or old_base == DEFAULT_BRANCH:
            continue
        new_base = merged_base_of(old_base)
        if not new_base:
            continue
        url = str(pull_request.get("url"))
        edited, _output, _complaint = factory_runner.run_program(["gh", "pr", "edit", url, "--base", new_base])
        if not edited:
            continue
        report.lines.append(
            f"{url}: retargeted from {old_base} to {new_base}, because the pull request below it merged."
        )
        if issue_by_pull_request is None:
            issue_by_pull_request = {}
            for seat_issue in factory_feedback.issues_with_pull_requests():
                issue_by_pull_request[str(seat_issue.get("external_ref"))] = seat_issue
        issue = issue_by_pull_request.get(url)
        if issue is not None:
            factory_runner.add_comment(str(issue.get("id")), retarget_comment(url, old_base, new_base))
            report.changed_beads = True
    return report
