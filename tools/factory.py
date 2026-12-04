#!/usr/bin/env python3
"""The factory command: what the owner starts and stops to keep the seats working.

Why this exists. Goodall is built from seats (ADR 0032), and a seat works
only while an agent session holds it. The factory (ADR 0034) finds ready
work for a free seat without the owner having to ask: a router gives each
ready issue to a seat, a runner starts a free seat on its queue, and a
merge rule lets agreeing seats merge a pull request. This command is the
one way in to all of it.

Who calls it. The owner, from the repository root, or an agent the owner
asks through the `/factory` skill (`.claude/skills/factory/SKILL.md`):

    python3 tools/factory.py start
    python3 tools/factory.py stop
    python3 tools/factory.py status [--json]
    python3 tools/factory.py looked <seat>
    python3 tools/factory.py route [--dry-run] [--limit N] [--json]
    python3 tools/factory.py tick

`start` begins a run and `stop` ends it. `status` says what each seat is
doing. `looked` tells the factory the owner has looked at a seat it was
skipping. `route` makes one pass of the router alone, and `tick` makes one
whole pass by hand: route, settle the agent sessions that have ended, and
start each free seat on its queue. `run` is the loop that `start` puts in a
tmux session; nobody types it. The merge rule's `review` and `calibrate`
are added by the pull request that builds them.

Design decisions a reader would otherwise have to reverse-engineer:

- This file only reads the command line and prints. Each part of the
  factory is a module beside it (`factory_router.py`, `factory_runner.py`,
  `factory_log.py`, `factory_agent.py`), found because Python puts a
  script's own folder first on its search path.
- The loop ends itself when a stop is asked for, and after five passes in
  a row that failed, so a broken Beads database is not retried for ever.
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
import time
from pathlib import Path

import factory_router
import factory_runner
import seat

EXIT_ERROR = 1
EXIT_USAGE_ERROR = 2


def parse_arguments(arguments: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="factory.py", description="Route ready issues to goodall's seats, and start free seats on them."
    )
    subcommands = parser.add_subparsers(dest="subcommand", required=True)

    subcommands.add_parser("start", help="Turn the factory on: begin a run.")
    subcommands.add_parser("stop", help="Turn the factory off. Agent sessions already running finish.")

    status_parser = subcommands.add_parser("status", help="Say what each seat is doing.")
    status_parser.add_argument("--json", action="store_true", help="Print the status as JSON.")

    looked_parser = subcommands.add_parser("looked", help="Say you have looked at a seat the factory is skipping.")
    looked_parser.add_argument("seat")

    subcommands.add_parser("tick", help="Make one whole pass by hand: route, settle and start.")

    run_parser = subcommands.add_parser("run", help="The loop that `start` runs in tmux. Not for typing.")
    run_parser.add_argument("--seconds-between-passes", type=int, default=factory_runner.SECONDS_BETWEEN_PASSES)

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
        f"Warning: what was asked is done, but the Beads database could not be pushed ({reason}). "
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


def run_tick() -> int:
    """One whole pass: route, then settle and start. Prints what happened."""
    routing = factory_router.route(dry_run=False, limit=0)
    if routing.decisions or routing.not_routed:
        print(routing_report_as_text(routing, dry_run=False))

    passed = factory_runner.one_pass()
    for line in passed.lines:
        print(line)

    if routing.decisions or routing.not_routed or passed.changed_beads:
        warning = push_beads()
        if warning:
            print(warning, file=sys.stderr)
    return 0


def run_loop(seconds_between_passes: int) -> int:
    """Make a pass, wait, and again, until a stop is asked for."""
    exit_code = 0
    failed_passes_in_a_row = 0
    while not factory_runner.stop_was_asked_for():
        try:
            run_tick()
            failed_passes_in_a_row = 0
        except (seat.SeatProblem, factory_runner.RunnerProblem) as problem:
            failed_passes_in_a_row += 1
            print(f"This pass failed: {problem}", file=sys.stderr)
            if failed_passes_in_a_row >= factory_runner.FAILED_PASSES_BEFORE_A_RUN_ENDS:
                print(
                    f"{failed_passes_in_a_row} passes in a row failed, so the factory has turned itself off. "
                    f"Fix what the messages above name, then run `{factory_runner.COMMAND} start`.",
                    file=sys.stderr,
                )
                exit_code = EXIT_ERROR
                break
        sys.stdout.flush()

        # Wait in short steps, so that a stop is noticed within a second.
        waited = 0
        while waited < seconds_between_passes and not factory_runner.stop_was_asked_for():
            time.sleep(1)
            waited += 1

    factory_runner.run_file().unlink(missing_ok=True)
    factory_runner.stop_file().unlink(missing_ok=True)
    return exit_code


def run_status(parsed: argparse.Namespace) -> int:
    current = factory_runner.status()
    if parsed.json:
        print(json.dumps(current))
    else:
        print(factory_runner.status_in_words(current))
    return 0


def run_looked(seat_key: str) -> int:
    print(factory_runner.looked(seat_key))
    warning = push_beads()
    if warning:
        print(warning, file=sys.stderr)
    return 0


def main(arguments: list[str]) -> int:
    parsed = parse_arguments(arguments)

    seat_key = getattr(parsed, "seat", "")
    if seat_key and seat_key not in seat.SEAT_KEYS:
        print(f"There is no {seat_key} seat. The seats are: {', '.join(seat.SEAT_KEYS)}.", file=sys.stderr)
        return EXIT_USAGE_ERROR

    try:
        if parsed.subcommand == "route":
            return run_route(parsed)
        if parsed.subcommand == "start":
            print(factory_runner.start(Path(__file__).resolve()))
        elif parsed.subcommand == "stop":
            print(factory_runner.stop())
        elif parsed.subcommand == "status":
            return run_status(parsed)
        elif parsed.subcommand == "looked":
            return run_looked(seat_key)
        elif parsed.subcommand == "tick":
            return run_tick()
        elif parsed.subcommand == "run":
            return run_loop(parsed.seconds_between_passes)
    except (seat.SeatProblem, factory_runner.RunnerProblem) as problem:
        # The seat command's helpers run `bd` for the factory too, and say what to do when Beads fails.
        print(str(problem), file=sys.stderr)
        return EXIT_ERROR
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
