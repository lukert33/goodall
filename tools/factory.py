#!/usr/bin/env python3
"""The factory command: what the owner starts and stops to keep the seats working.

Why this exists. Goodall is built from seats (ADR 0032), and a seat works
only while an agent session holds it. The factory (ADR 0035) finds ready
work for a free seat without the owner having to ask: a router gives each
ready issue to a seat, a runner starts a free seat on its queue, and a
merge rule lets agreeing seats merge a pull request. This command is the
one way in to all of it.

Who calls it. The owner, from the repository root, or an agent the owner
asks through the `/factory` skill (`.claude/skills/factory/SKILL.md`):

    python3 tools/factory.py route [--dry-run] [--limit N] [--json]

`route` makes one pass of the router. The runner's `start`, `stop` and
`status`, and the merge rule's `review` and `calibrate`, are added by the
pull requests that build them.

Design decisions a reader would otherwise have to reverse-engineer:

- This file only reads the command line and prints. Each part of the
  factory is a module beside it (`factory_router.py`, `factory_log.py`,
  `factory_agent.py`), found because Python puts a script's own folder
  first on its search path.
- Exit codes follow goodall's own (AGENTS.md, "Command-line conventions"):
  0 when what was asked is done, 1 when it is not, 2 for a usage error. A
  Beads database that could not be pushed is a warning and still 0: the
  routing happened, and only its backup is late.
- The router pushes the Beads database itself when it has changed
  something. The hook that pushes after an agent's `bd` commands does not
  see the `bd` calls this command makes.
- It runs under whichever `python3` is found, which on a Mac may be an old
  one, so it avoids newer syntax and library names. Standard library only.
"""

from __future__ import annotations

import argparse
import json
import sys

import factory_router
import seat

EXIT_ERROR = 1


def parse_arguments(arguments: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="factory.py", description="Route ready issues to goodall's seats.")
    subcommands = parser.add_subparsers(dest="subcommand", required=True)

    route_parser = subcommands.add_parser("route", help="Give each ready issue with no assignee to a seat.")
    route_parser.add_argument("--dry-run", action="store_true", help="Ask the agent, and change nothing in Beads.")
    route_parser.add_argument("--limit", type=int, default=0, help="Route only this many issues, most urgent first.")
    route_parser.add_argument("--json", action="store_true", help="Print the report as JSON.")

    return parser.parse_args(arguments)


def push_beads() -> str:
    """Back up the Beads database. Returns a warning, or "" when the push worked."""
    pushed, _output, complaint = seat.run_bd(["dolt", "push"])
    if pushed:
        return ""
    reason = complaint or "no reason given"
    return (
        f"Warning: the routing is done, but the Beads database could not be pushed ({reason}). "
        "It is not backed up yet: run `bd dolt push`."
    )


def routing_report_as_json(report: factory_router.RoutingReport, dry_run: bool, warning: str) -> str:
    decisions: list[dict[str, object]] = []
    for decision in report.decisions:
        decisions.append(
            {
                "issue_id": decision.issue_id,
                "seat": decision.seat,
                "label": decision.label,
                "label_the_agent_chose": decision.label_the_agent_chose,
                "label_applied": decision.label_applied,
                "confidence": decision.confidence,
                "reason": decision.reason,
            }
        )
    not_routed: list[dict[str, object]] = []
    for issue in report.not_routed:
        not_routed.append(
            {"issue_id": issue.issue_id, "problem": issue.problem, "left_for_the_owner": issue.left_for_the_owner}
        )
    return json.dumps({"dry_run": dry_run, "decisions": decisions, "not_routed": not_routed, "warning": warning})


def routing_report_as_text(report: factory_router.RoutingReport, dry_run: bool) -> str:
    lines: list[str] = []
    if dry_run:
        lines.append("Dry run: this is what the router would do. Nothing in Beads was changed.")
    if not report.decisions and not report.not_routed:
        lines.append("Nothing to route: every ready issue has an assignee.")
    for decision in report.decisions:
        lines.append(factory_router.sentence_about(decision))
    for issue in report.not_routed:
        if issue.left_for_the_owner:
            lines.append(
                f"{issue.issue_id}: not routed and left for the owner ({issue.problem}). "
                f"Assign it by hand with `bd update {issue.issue_id} -a <seat's key>`."
            )
        else:
            lines.append(f"{issue.issue_id}: not routed ({issue.problem}). The next pass will ask again.")
    return "\n".join(lines)


def run_route(parsed: argparse.Namespace) -> int:
    report = factory_router.route(dry_run=parsed.dry_run, limit=parsed.limit)

    warning = ""
    changed_beads = not parsed.dry_run and (report.decisions or report.not_routed)
    if changed_beads:
        warning = push_beads()

    if parsed.json:
        print(routing_report_as_json(report, parsed.dry_run, warning))
    else:
        print(routing_report_as_text(report, parsed.dry_run))
    if warning:
        print(warning, file=sys.stderr)
    return 0


def main(arguments: list[str]) -> int:
    parsed = parse_arguments(arguments)
    try:
        if parsed.subcommand == "route":
            return run_route(parsed)
    except seat.SeatProblem as problem:
        # The seat command's helpers run `bd` for the factory too, and say what to do when Beads fails.
        print(str(problem), file=sys.stderr)
        return EXIT_ERROR
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
