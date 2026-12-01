"""Make sure this account's ActivityWatch is running when a work block starts (ADR 0016).

ActivityWatch records which application and window were in front, and
whether the person was at the keyboard, only while it runs. Its history
lets goodall copy what it recorded at any later time, but minutes when it
was not running are never recorded at all. So `goodall start`, which the
menu bar icon's "Record work block" runs, checks it first.

Who calls it: goodall.work_block_commands, at every `goodall start` for an
eval whose config includes ActivityWatch, outside mixed account mode (ADR
0021). Never a hook, and never `goodall doctor`, whose checks change
nothing (AGENTS.md invariant 5) and so never start a program.
`goodall onboard` uses steps 1 and 3 below (`ask_opening_if_needed`) to
find the identifier it records (goodall.activitywatch_setup).

What it does:

1. Ask `/api/0/info` on the port in local settings, once, with the same
   credential-free local `curl` that copies and checks use
   (goodall.activitywatch_server).
2. If the answer's `device_id` is the one in local settings, ActivityWatch
   is running and nothing more is done.
3. If nothing is listening on the port (curl could not connect), open
   ActivityWatch with `open -g -a ActivityWatch`, through the runner. `-g`
   starts it without bringing it to the front, so the keyboard stays where
   the person left it. Then ask again, with curl itself trying once a
   second for up to `WAIT_SECONDS`, and compare the `device_id` as in 2.
4. Anything else is a problem, and nothing is opened: another account's
   ActivityWatch or a reset one (a different `device_id`), an answer that
   is not ActivityWatch's, an error status, or a server that answers too
   slowly. In each of those something is already on the port, and opening
   ActivityWatch would not change what answers there.

Decisions a reader would otherwise reverse-engineer:

- Opening is decided by curl's exit code 7, "could not connect", and by
  nothing else: that is the one answer that means the port is free.
- The wait is curl's `--retry-connrefused` with a time limit, rather than a
  loop here that sleeps, so all of the waiting happens inside one command
  the runner runs and bounds, and the fake runner answers it at once.
- `open -a ActivityWatch` finds the app by name, wherever macOS has it
  registered. On a Mac without it `open` exits 1 and says it is unable to
  find the application; that line is passed on in the problem.
- Nothing here can stop a work block from starting. The caller turns a
  problem into a warning, because recording the agents without
  ActivityWatch loses less than recording nothing (AGENTS.md, exit codes).

What is never shown: nothing from ActivityWatch's answer, as in
goodall.activitywatch_server.
"""

import json
from dataclasses import dataclass
from pathlib import Path

from goodall.activitywatch_server import (
    INFO_PATH,
    answer_unfamiliar_failure,
    curl_unavailable_failure,
    device_id_changed_failure,
    local_get,
    not_answering_failure,
)
from goodall.runner import Command, CommandOutcome, CommandResult, Runner
from goodall.terminal import Failure

# The application's name as macOS knows it, for `open -a`.
APPLICATION_NAME = "ActivityWatch"

# How long `open` may take to hand ActivityWatch to macOS. It returns once
# macOS has the request, not once ActivityWatch is up.
OPEN_TIMEOUT_SECONDS = 10.0

# How long goodall waits, after opening ActivityWatch, for its server to
# answer. Its server took a few seconds to come up in the hand test of
# 2026-11-26; this leaves room for a Mac that is busy just after sign-in,
# and is short enough that a menu click does not seem to hang.
WAIT_SECONDS = 15

# curl's exit code when nothing accepted the connection: the port is free.
CURL_COULD_NOT_CONNECT = 7


@dataclass(frozen=True)
class RunningCheck:
    """What making sure ActivityWatch runs did.

    `started` is True when it was not running and goodall opened it, and
    it now answers as this account's. `problem` says why it is not
    recording, with a next step; it is None when it is.
    """

    started: bool = False
    problem: Failure | None = None


@dataclass(frozen=True)
class InfoAsked:
    """What asking `/api/0/info`, and opening ActivityWatch first if nothing answered, came to.

    `answer` is the last answer curl gave, or None when `open` failed and
    nothing was asked again. `opened` is True when goodall ran `open`, and
    `open_problem` says why `open` did not work, when it did not.
    """

    answer: CommandResult | None
    opened: bool = False
    open_problem: str | None = None

    @property
    def nothing_answered_after_opening(self) -> bool:
        """True when goodall opened ActivityWatch and still nothing answered in time."""
        if not self.opened or self.answer is None:
            return False
        return could_not_connect(self.answer) or self.answer.outcome == CommandOutcome.TIMED_OUT


def ask_opening_if_needed(runner: Runner, port: int) -> InfoAsked:
    """Ask `/api/0/info` on `port`; if nothing is listening, open ActivityWatch and ask again, waiting a while.

    Steps 1 and 3 of the module docstring, shared by `goodall start`
    (make_sure_it_runs) and `goodall onboard`, which asks for the
    identifier to record (goodall.activitywatch_setup). Judging the answer
    is the caller's: the two compare it with different things.
    """
    first_answer = runner.run(local_get(port, INFO_PATH))
    if not could_not_connect(first_answer):
        return InfoAsked(answer=first_answer)
    opened = runner.run(Command(["open", "-g", "-a", APPLICATION_NAME], timeout_seconds=OPEN_TIMEOUT_SECONDS))
    if opened.problem is not None:
        return InfoAsked(answer=None, opened=True, open_problem=opened.problem)
    answer_after_opening = runner.run(local_get(port, INFO_PATH, retry_seconds=WAIT_SECONDS))
    return InfoAsked(answer=answer_after_opening, opened=True)


def make_sure_it_runs(runner: Runner, port: int, recorded_device_id: str, settings_file: Path) -> RunningCheck:
    """Check that this account's ActivityWatch answers on `port`, opening it if nothing does.

    `port` and `recorded_device_id` are the ones in local settings, and
    `settings_file` is named in a next step that tells the person to look
    there. Never raises for anything about ActivityWatch: what went wrong
    is the result's `problem`.
    """
    asked = ask_opening_if_needed(runner, port)
    if asked.open_problem is not None:
        return RunningCheck(problem=not_opened_failure(asked.open_problem))
    if asked.nothing_answered_after_opening:
        return RunningCheck(problem=opened_but_not_answering_failure(settings_file))
    assert asked.answer is not None
    problem = problem_with(asked.answer, recorded_device_id, settings_file)
    if problem is not None:
        return RunningCheck(problem=problem)
    return RunningCheck(started=asked.opened)


def could_not_connect(result: CommandResult) -> bool:
    """True when curl found nothing listening on the port."""
    return result.outcome == CommandOutcome.COMPLETED and result.exit_code == CURL_COULD_NOT_CONNECT


def problem_with(result: CommandResult, recorded_device_id: str, settings_file: Path) -> Failure | None:
    """Why the answer to `/api/0/info` is not this account's ActivityWatch, or None when it is."""
    if result.outcome == CommandOutcome.NOT_FOUND or result.outcome == CommandOutcome.COULD_NOT_START:
        return curl_unavailable_failure()
    if not result.succeeded:
        return not_answering_failure(timed_out=result.outcome == CommandOutcome.TIMED_OUT, settings_file=settings_file)
    device_id = device_id_in(result)
    if device_id is None:
        return answer_unfamiliar_failure()
    if device_id != recorded_device_id:
        return device_id_changed_failure(settings_file)
    return None


def device_id_in(result: CommandResult) -> str | None:
    """The `device_id` in an answer to `/api/0/info`, in lowercase, or None when the answer is not shaped as one.

    Lowercase because local settings record it so (goodall.local_settings).
    """
    try:
        info = json.loads(result.standard_output)
    except json.JSONDecodeError:
        return None
    if not isinstance(info, dict) or not isinstance(info.get("device_id"), str):
        return None
    device_id: str = info["device_id"]
    return device_id.lower()


def not_opened_failure(problem: str) -> Failure:
    """The failure for an ActivityWatch that macOS could not open, most often because it is not installed."""
    return Failure(
        kind="activitywatch_not_opened",
        what_happened=f"Nothing answered as ActivityWatch, and goodall could not open ActivityWatch: {problem}.",
        why=(
            "Goodall opens ActivityWatch when a work block starts and it is not running. macOS could not find it, "
            "or could not start it, in this account."
        ),
        what_to_do_next=(
            "Check that ActivityWatch is in the Applications folder and opens from there. If it is missing, ask "
            "whoever set up this Mac to install it (docs/setup-by-hand.md)."
        ),
    )


def opened_but_not_answering_failure(settings_file: Path) -> Failure:
    """The failure for an ActivityWatch that goodall opened and whose server still did not answer."""
    return Failure(
        kind="activitywatch_not_answering",
        what_happened=(
            f"Nothing answered as ActivityWatch, so goodall opened ActivityWatch, but it did not answer within "
            f"{WAIT_SECONDS} seconds on the port recorded in local settings."
        ),
        why=(
            "ActivityWatch may still be starting, its server may have stopped while its menu-bar icon stayed, or "
            "its own settings may name another port."
        ),
        what_to_do_next=(
            "Wait a minute and run goodall doctor. If ActivityWatch's menu-bar icon is there, quit it from that "
            "icon and open ActivityWatch again from Applications. If it still does not answer, check that the port "
            f"in its own settings is the one in activitywatch_port in {settings_file}."
        ),
        commands_to_try=("goodall doctor",),
    )
