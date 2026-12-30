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

    python3 tools/factory.py start
    python3 tools/factory.py stop
    python3 tools/factory.py status [--json]
    python3 tools/factory.py looked <seat>
    python3 tools/factory.py ask-handoff <seat>
    python3 tools/factory.py route [--dry-run] [--limit N] [--json]
    python3 tools/factory.py view [--port N]
    python3 tools/factory.py prune [--yes] [--json]
    python3 tools/factory.py tick
    python3 tools/factory.py alpha-issues
    python3 tools/factory.py hold <issue> [--reason TEXT]
    python3 tools/factory.py unhold <issue> [--reason TEXT]
    python3 tools/factory.py review <pull request> [--dry-run]
    python3 tools/factory.py verdict <pull request> [--seat <key>] --file <file>
    python3 tools/factory.py calibrate [--agree N ...] [--json] [--all]
        [--disagree N ... [--seat KEY] [--label LABEL] [--reason TEXT]]
        [--charter N ... [--seat KEY] [--charter-issue ID]]

And a seat's agent session that the factory started (ADR 0036):

    python3 tools/factory.py next --seat <key> --session <id>
    python3 tools/factory.py take <issue> --seat <key> --session <id>
    python3 tools/factory.py triaged <issue> --seat <key> --file <file>

`start` begins a run and `stop` ends it. `status` says what each seat is
doing, and names two open pull requests that add the same ADR number. `looked`
tells the factory the owner has looked at a seat it was skipping, and
`ask-handoff` asks the session the factory started in a seat to hand off.
`route` makes one pass of the router alone, and `tick` makes one
whole pass by hand: close the issues of merged pull requests, send back or queue the feedback on pull requests, route,
settle the agent sessions that have ended, and start each free seat whose
queue is not empty. `owner-comments` says where each of the owner's comments
on an open pull request, or one merged in the last few days, stands
(answered, queued, or neither) and changes nothing: it is the dry run of what a
pass would queue. `next` and `take` are how
that seat's session works its queue: `next` shows the queue or says to hand
off, and `take` makes one issue the session's own. `run` is the loop that `start` puts in a
tmux session; nobody types it. `review` asks two seats to review a pull
request and `verdict` is how a seat gives its own; in the shadow period
they record what the seats would decide and merge nothing. `calibrate`
shows the owner the decisions the factory was least sure of, takes the
owner's marks, and says how the shadow period stands. `view` serves the
factory's history page on this Mac, where the owner can also mark the
router's decisions and start or stop the factory with one button.

Design decisions a reader would otherwise have to reverse-engineer:

- This file only reads the command line and prints. Each part of the
  factory is a module beside it (`factory_router.py`, `factory_runner.py`,
  `factory_review.py`, `factory_calibration.py`, `factory_history.py`, `factory_log.py`,
  `factory_owner.py`, `factory_agent.py`), found because Python puts a script's own folder
  first on its search path.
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
import os
import sys
import time
from pathlib import Path

# `seat` lives in tools/, one folder up, beside the seat command. Python adds a script's own folder, but not
# when `tools/factory.py` runs this file with `runpy`, so both folders are put on the path here.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import factory_adr_numbers
import factory_alpha
import factory_calibration
import factory_defaults
import factory_feedback
import factory_history
import factory_hold
import factory_log
import factory_merged
import factory_owner
import factory_owner_comments
import factory_prune
import factory_review
import factory_router
import factory_runner
import factory_stacked
import factory_triage
import factory_unmergeable
import factory_watch
import seat

EXIT_ERROR = 1
EXIT_USAGE_ERROR = 2
SAY_WHICH_SEAT = (
    "Say which seat you hold: add `--seat <your seat's key>`. An agent session launched as a seat has it in "
    "GOODALL_SEAT already."
)


def parse_arguments(arguments: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="factory.py", description="Route ready issues to goodall's seats, and start free seats on them."
    )
    subcommands = parser.add_subparsers(dest="subcommand", required=True)

    subcommands.add_parser("start", help="Turn the factory on: begin a run.")
    subcommands.add_parser("stop", help="Turn the factory off, and ask the agent sessions running to hand off.")

    status_parser = subcommands.add_parser("status", help="Say what each seat is doing.")
    status_parser.add_argument("--json", action="store_true", help="Print the status as JSON.")

    watch_parser = subcommands.add_parser(
        "watch", help="Show seats, queues, failures and what waits on you, redrawn every few seconds."
    )
    watch_parser.add_argument("--redraws", type=int, default=0, help="Draw this many times and stop. 0 goes on.")
    watch_parser.add_argument("--seconds-between-redraws", type=int, default=factory_watch.SECONDS_BETWEEN_REDRAWS)

    waiting_parser = subcommands.add_parser(
        "waiting", help="List everything that waits on you, each with the next step to take."
    )
    waiting_parser.add_argument("--json", action="store_true", help="Print the list as JSON.")

    subcommands.add_parser(
        "alpha-issues",
        help="Bring each new GitHub issue from an alpha tester into Beads, labeled from-alpha (a pass does this too).",
    )

    owner_comments_parser = subcommands.add_parser(
        "owner-comments",
        help="Say where each of your comments on an open pull request stands, and change nothing.",
    )
    owner_comments_parser.add_argument("--json", action="store_true", help="Print the list as JSON.")

    looked_parser = subcommands.add_parser("looked", help="Say you have looked at a seat the factory is skipping.")
    looked_parser.add_argument("seat")

    ask_handoff_parser = subcommands.add_parser(
        "ask-handoff", help="Ask the agent session the factory started in a seat to hand off."
    )
    ask_handoff_parser.add_argument("seat")

    seat_from_the_environment = os.environ.get("GOODALL_SEAT", "")
    next_parser = subcommands.add_parser(
        "next", help="For a seat's agent session: see your queue, or be told to hand off."
    )
    next_parser.add_argument("--seat", default=seat_from_the_environment, help="Your seat's key.")
    next_parser.add_argument("--session", required=True, help="This agent session's id.")

    take_parser = subcommands.add_parser("take", help="For a seat's agent session: make an issue in your queue yours.")
    take_parser.add_argument("issue", help="The issue's id.")
    take_parser.add_argument("--seat", default=seat_from_the_environment, help="Your seat's key.")
    take_parser.add_argument("--session", required=True, help="This agent session's id.")

    triaged_parser = subcommands.add_parser(
        "triaged", help="For a seat's agent session: say what you decided about an issue you took for triage."
    )
    triaged_parser.add_argument("issue", help="The issue's id.")
    triaged_parser.add_argument("--seat", default=seat_from_the_environment, help="Your seat's key.")
    triaged_parser.add_argument("--session", default="", help="This agent session's id.")
    triaged_parser.add_argument("--file", required=True, type=Path, help="The JSON file your triage is in.")

    default_parser = subcommands.add_parser(
        "default",
        help="Record a default you took for the owner on an issue: a comment, and a line in `waiting` until seen.",
    )
    default_parser.add_argument("issue")
    default_parser.add_argument("--by", required=True, help='Who took it: a seat\'s key, or "coordinator".')
    default_parser.add_argument("--text", required=True, help="The default, in a sentence the owner can reverse.")

    defaults_seen_parser = subcommands.add_parser(
        "defaults-seen", help="Mark the defaults taken for you on issues as seen, so `waiting` stops listing them."
    )
    defaults_seen_parser.add_argument("issues", nargs="*", help="The issues whose defaults you have seen.")
    defaults_seen_parser.add_argument("--all", action="store_true", help="Mark every default seen.")

    hold_parser = subcommands.add_parser(
        "hold", help="Put an issue's pull request on hold: no send-back, review requests or waiting entry."
    )
    hold_parser.add_argument("issue")
    hold_parser.add_argument("--reason", default="the owner asked for it", help="Why, for the comment on the issue.")

    unhold_parser = subcommands.add_parser("unhold", help="Lift the hold on an issue's pull request.")
    unhold_parser.add_argument("issue")
    unhold_parser.add_argument("--reason", default="the owner lifted it", help="Why, for the comment on the issue.")

    review_parser = subcommands.add_parser("review", help="Ask two seats to review a pull request.")
    review_parser.add_argument("pull_request", help="The pull request's number or address.")
    review_parser.add_argument("--dry-run", action="store_true", help="Say who would be asked, and change nothing.")

    verdict_parser = subcommands.add_parser(
        "verdict", help="Give your seat's verdict on a pull request.", description=factory_review.VERDICT_HELP
    )
    verdict_parser.add_argument("pull_request", help="The pull request's number or address.")
    verdict_parser.add_argument("--seat", default=os.environ.get("GOODALL_SEAT", ""), help="Your seat's key.")
    verdict_parser.add_argument("--file", required=True, type=Path, help="The JSON file your verdict is in.")

    calibrate_parser = subcommands.add_parser("calibrate", help="See the decisions to mark, and mark them.")
    calibrate_parser.add_argument("--agree", nargs="*", default=[], help="The numbers of decisions you agree with.")
    calibrate_parser.add_argument("--disagree", nargs="*", default=[], help="The numbers you disagree with.")
    calibrate_parser.add_argument(
        "--charter",
        nargs="*",
        default=[],
        help="The numbers of routing decisions where the router followed the charters as written, "
        "and the charter is what you would change.",
    )
    calibrate_parser.add_argument("--seat", default="", help="With --disagree or --charter: the seat it should go to.")
    calibrate_parser.add_argument(
        "--label", default="", help="With --disagree: the triage label it should have had, even one that is gone."
    )
    calibrate_parser.add_argument(
        "--reason",
        default="",
        help="Why, in a sentence. It is your words about an issue, and the calibration log is public: "
        "keep out anything private.",
    )
    calibrate_parser.add_argument(
        "--charter-issue", default="", help="With --charter: the Beads issue where the charter question is filed."
    )
    calibrate_parser.add_argument(
        "--all", action="store_true", help="List every decision not yet marked, least sure first."
    )
    calibrate_parser.add_argument("--json", action="store_true", help="Print the report as JSON.")

    view_parser = subcommands.add_parser("view", help="Serve the factory's history page on this Mac until stopped.")
    view_parser.add_argument(
        "--port",
        type=int,
        default=factory_history.DEFAULT_PORT,
        help=f"The port on 127.0.0.1; 0 picks any free one. Default: {factory_history.DEFAULT_PORT}.",
    )

    prune_parser = subcommands.add_parser(
        "prune", help="Remove the worktrees the factory made, once nothing in them can be lost."
    )
    prune_parser.add_argument("--yes", action="store_true", help="Remove them. Without it, only list them.")
    prune_parser.add_argument("--json", action="store_true", help="Print the report as JSON.")

    subcommands.add_parser("tick", help="Make one whole pass by hand: feedback, route, settle and start.")

    run_parser = subcommands.add_parser("run", help="The loop that `start` runs in tmux. Not for typing.")
    run_parser.add_argument("--seconds-between-passes", type=int, default=factory_runner.SECONDS_BETWEEN_PASSES)

    route_parser = subcommands.add_parser("route", help="Give each ready issue with no assignee to a seat.")
    route_parser.add_argument("--dry-run", action="store_true", help="Ask the agent, and change nothing in Beads.")
    route_parser.add_argument("--limit", type=int, default=0, help="Route only this many issues, most urgent first.")
    route_parser.add_argument("--json", action="store_true", help="Print the report as JSON.")

    return parser.parse_args(arguments)


def routing_report_as_json(report: factory_router.RoutingReport, dry_run: bool, warning: str) -> str:
    decisions: list[dict[str, object]] = []
    for decision in report.decisions:
        decisions.append(
            {
                "issue_id": decision.issue_id,
                "issue_title": decision.issue_title,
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
            {
                "issue_id": issue.issue_id,
                "issue_title": issue.issue_title,
                "problem": issue.problem,
                "left_for_the_owner": issue.left_for_the_owner,
            }
        )
    return json.dumps(
        {
            "dry_run": dry_run,
            "decisions": decisions,
            "not_routed": not_routed,
            "warning": warning,
            "signed_out_problem": report.signed_out_problem,
        }
    )


def routing_report_as_text(report: factory_router.RoutingReport, dry_run: bool) -> str:
    lines: list[str] = []
    if dry_run:
        lines.append("Dry run: this is what the router would do. Nothing in Beads was changed.")
    if not report.decisions and not report.not_routed and not report.signed_out_problem:
        lines.append("Nothing to route: every ready issue has an assignee.")
    for decision in report.decisions:
        lines.append(factory_router.sentence_about(decision))
    for issue in report.not_routed:
        name = f"{issue.issue_id} ({json.dumps(issue.issue_title)})"
        if issue.left_for_the_owner:
            lines.append(
                f"{name}: not routed and left for the owner ({issue.problem}). "
                f"Assign it by hand with `bd update {issue.issue_id} -a <seat's key>`."
            )
        else:
            lines.append(f"{name}: not routed ({issue.problem}). The next pass will ask again.")
    if report.signed_out_problem:
        lines.append(f"Routing stopped: {report.signed_out_problem}. No issue was counted as failed.")
    return "\n".join(lines)


def run_route(parsed: argparse.Namespace) -> int:
    report = factory_router.route(dry_run=parsed.dry_run, limit=parsed.limit)

    warning = ""
    changed_beads = not parsed.dry_run and (report.decisions or report.not_routed)
    if changed_beads:
        warning = factory_log.push_beads()

    if parsed.json:
        print(routing_report_as_json(report, parsed.dry_run, warning))
    else:
        print(routing_report_as_text(report, parsed.dry_run))
    if warning:
        print(warning, file=sys.stderr)
    return 0


def run_tick() -> int:
    """One whole pass: feedback, route, then settle and start. Prints what happened.

    The feedback comes before the router, which gives a seat to an issue made for the owner's comments
    on a pull request no seat holds, in the same pass.

    Beads is read once per seat and queue in the pass, not ten times (`seat.reading_once`, goodall-fogy).
    """
    with seat.reading_once():
        return run_tick_reading_once()


def run_tick_reading_once() -> int:
    retargeted = factory_stacked.retarget_stacked()
    # Before the send-back, so a merged pull request's issue is closed before anything is sent back on it.
    caught_up = factory_merged.catch_up_on_merges()
    # Before the router, so an alpha issue is routed in the pass that finds it.
    brought_in = factory_alpha.bring_in_new_issues()
    for line in brought_in.lines:
        print(line)
    sent_back = factory_feedback.send_back_feedback()
    sent_back_unmergeable = factory_unmergeable.send_back_unmergeable()
    for line in retargeted.lines + caught_up.lines + sent_back.lines + sent_back_unmergeable.lines:
        print(line)

    routing = factory_router.route(dry_run=False, limit=0)
    if routing.decisions or routing.not_routed or routing.signed_out_problem:
        print(routing_report_as_text(routing, dry_run=False))
    # Seats' sessions would fail to sign in the same way, so a signed-out pass starts none.
    passed = factory_runner.PassReport() if routing.signed_out_problem else factory_runner.one_pass()
    passed.changed_beads = (
        passed.changed_beads
        or brought_in.changed_beads
        or retargeted.changed_beads
        or caught_up.changed_beads
        or sent_back.changed_beads
        or sent_back_unmergeable.changed_beads
    )
    for line in passed.lines:
        print(line)
    if passed.a_session_ended:
        for line in factory_prune.prune_after_a_session_ended():
            print(line)
    # After the pass, so what it parked or skipped is told in the same minute.
    for line in factory_owner.tell_the_owner_of_what_is_new().lines:
        print(line)
    if factory_calibration.is_due():
        print(f"A calibration is due: run `{factory_runner.COMMAND} calibrate` and mark the decisions it shows.")

    if routing.decisions or routing.not_routed or passed.changed_beads:
        warning = factory_log.push_beads()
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
    clashes = factory_adr_numbers.clashes()
    if parsed.json:
        current["adr_number_clashes"] = clashes
        print(json.dumps(current))
    else:
        print(factory_runner.status_in_words(current))
        if clashes:
            print("\nTwo open pull requests add the same ADR number:\n" + factory_adr_numbers.in_words(clashes))
    return 0


def run_owner_comments(parsed: argparse.Namespace) -> int:
    """Where each of the owner's comments on an open or recently merged pull request stands. Reads GitHub and Beads."""
    reading = factory_owner_comments.read_open_pull_requests()
    states: list[factory_owner_comments.OwnerComment] = []
    for pull_request in reading.pull_requests or []:
        states += factory_owner_comments.states_on(pull_request, reading.owner)
    merged, merged_warnings, _owner = factory_merged.read_merged_pull_requests()
    reading.warnings += merged_warnings
    for pull_request in factory_merged.recently_merged(merged or []):
        states += factory_owner_comments.states_on(pull_request, reading.owner)
    print(
        factory_owner_comments.as_json(reading, states)
        if parsed.json
        else factory_owner_comments.as_text(reading, states)
    )
    return EXIT_ERROR if reading.pull_requests is None else 0


def run_looked(seat_key: str) -> int:
    print(factory_runner.looked(seat_key))
    warning = factory_log.push_beads()
    if warning:
        print(warning, file=sys.stderr)
    return 0


def run_ask_handoff(seat_key: str) -> int:
    print(factory_runner.ask_for_handoff(seat_key))
    warning = factory_log.push_beads()
    if warning:
        print(warning, file=sys.stderr)
    return 0


def run_next(parsed: argparse.Namespace, seat_key: str) -> int:
    """What a seat's agent session is told when it asks for work. Changes nothing."""
    if not seat_key:
        print(SAY_WHICH_SEAT, file=sys.stderr)
        return EXIT_USAGE_ERROR
    print(factory_runner.what_is_next(seat_key, parsed.session))
    return 0


def run_take(parsed: argparse.Namespace, seat_key: str) -> int:
    if not seat_key:
        print(SAY_WHICH_SEAT, file=sys.stderr)
        return EXIT_USAGE_ERROR
    print(factory_runner.take(seat_key, parsed.session, parsed.issue))
    warning = factory_log.push_beads()
    if warning:
        print(warning, file=sys.stderr)
    return 0


def run_triaged(parsed: argparse.Namespace, seat_key: str) -> int:
    if not seat_key:
        print(SAY_WHICH_SEAT, file=sys.stderr)
        return EXIT_USAGE_ERROR
    print(factory_triage.triaged(parsed.issue, seat_key, parsed.file))
    warning = factory_log.push_beads()
    if warning:
        print(warning, file=sys.stderr)
    return 0


def run_review(parsed: argparse.Namespace) -> int:
    pull_request = factory_review.read_pull_request(parsed.pull_request)
    issue = factory_review.issue_for(pull_request)
    print(factory_review.ask_for_reviews(pull_request, issue, dry_run=parsed.dry_run))
    if not parsed.dry_run:
        warning = factory_log.push_beads()
        if warning:
            print(warning, file=sys.stderr)
    return 0


def run_verdict(parsed: argparse.Namespace, seat_key: str) -> int:
    if not seat_key:
        print(
            "Say which seat is giving the verdict: add `--seat <your seat's key>`. An agent session launched "
            "as a seat has it in GOODALL_SEAT already.",
            file=sys.stderr,
        )
        return EXIT_USAGE_ERROR
    print(factory_review.give_verdict(parsed.pull_request, seat_key, parsed.file))
    warning = factory_log.push_beads()
    if warning:
        print(warning, file=sys.stderr)
    return 0


def run_calibrate(parsed: argparse.Namespace) -> int:
    if parsed.agree or parsed.disagree or parsed.charter:
        if parsed.agree and (parsed.seat or parsed.label or parsed.reason or parsed.charter_issue):
            print(
                "An agreement says both were right, so it takes no --seat, --label, --reason or --charter-issue.\n"
                "Mark what was wrong with --disagree or --charter, in a separate command.",
                file=sys.stderr,
            )
            return EXIT_USAGE_ERROR
        print(
            factory_calibration.mark(
                parsed.agree,
                parsed.disagree,
                parsed.charter,
                right_seat=parsed.seat,
                right_label=parsed.label,
                reason=parsed.reason,
                charter_issue=parsed.charter_issue,
            )
        )
        warning = factory_log.push_beads()
        if warning:
            print(warning, file=sys.stderr)
        return 0
    current = factory_calibration.report(parsed.all)
    if parsed.json:
        print(json.dumps(current))
    else:
        print(factory_calibration.report_in_words(current))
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
            print(factory_runner.start(Path(__file__).resolve().parent.parent / "factory.py"))
        elif parsed.subcommand == "stop":
            print(factory_runner.stop())
        elif parsed.subcommand == "status":
            return run_status(parsed)
        elif parsed.subcommand == "watch":
            return factory_watch.watch(parsed.redraws, parsed.seconds_between_redraws)
        elif parsed.subcommand == "waiting":
            waiting = factory_owner.gather_and_save()
            print(factory_owner.as_json(waiting) if parsed.json else factory_owner.as_text(waiting))
        elif parsed.subcommand == "alpha-issues":
            brought_in = factory_alpha.bring_in_new_issues()
            for line in brought_in.lines or ["No new GitHub issues to bring in."]:
                print(line)
            if brought_in.changed_beads:
                warning = factory_log.push_beads()
                if warning:
                    print(warning, file=sys.stderr)
        elif parsed.subcommand == "owner-comments":
            return run_owner_comments(parsed)
        elif parsed.subcommand == "looked":
            return run_looked(seat_key)
        elif parsed.subcommand == "ask-handoff":
            return run_ask_handoff(seat_key)
        elif parsed.subcommand == "next":
            return run_next(parsed, seat_key)
        elif parsed.subcommand == "take":
            return run_take(parsed, seat_key)
        elif parsed.subcommand == "triaged":
            return run_triaged(parsed, seat_key)
        elif parsed.subcommand == "default":
            print(factory_defaults.record(parsed.issue, parsed.by, parsed.text))
            warning = factory_log.push_beads()
            if warning:
                print(warning, file=sys.stderr)
        elif parsed.subcommand == "defaults-seen":
            print(factory_defaults.mark_seen(parsed.issues, parsed.all))
            warning = factory_log.push_beads()
            if warning:
                print(warning, file=sys.stderr)
        elif parsed.subcommand == "hold":
            print(factory_hold.set_hold(parsed.issue, parsed.reason))
        elif parsed.subcommand == "unhold":
            print(factory_hold.lift_hold(parsed.issue, parsed.reason))
        elif parsed.subcommand == "review":
            return run_review(parsed)
        elif parsed.subcommand == "verdict":
            return run_verdict(parsed, seat_key)
        elif parsed.subcommand == "calibrate":
            return run_calibrate(parsed)
        elif parsed.subcommand == "view":
            print(factory_history.serve(parsed.port))
        elif parsed.subcommand == "prune":
            decisions = factory_prune.prune(and_remove=parsed.yes)
            print(
                factory_prune.as_json(decisions, parsed.yes)
                if parsed.json
                else factory_prune.as_text(decisions, parsed.yes)
            )
        elif parsed.subcommand == "tick":
            return run_tick()
        elif parsed.subcommand == "run":
            return run_loop(parsed.seconds_between_passes)
    except (
        seat.SeatProblem,
        factory_runner.RunnerProblem,
        factory_review.ReviewProblem,
        factory_calibration.CalibrationProblem,
    ) as problem:
        # The seat command's helpers run `bd` for the factory too, and say what to do when Beads fails.
        print(str(problem), file=sys.stderr)
        return EXIT_ERROR
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
