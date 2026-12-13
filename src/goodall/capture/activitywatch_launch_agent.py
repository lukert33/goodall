"""Start this account's ActivityWatch through goodall's LaunchAgent, so launchd restarts it after a crash (ADR 0016).

ActivityWatch records only while it runs, and minutes when it was not
running are never recorded. Its own start-at-login option starts it at
sign-in but never again: if it quits or crashes during a work block,
nothing records until the next `goodall start` opens it. So onboarding
writes a LaunchAgent of goodall's own in the eval account
(system_places.activitywatch_agent_file), which launchd loads at every
sign-in: it starts ActivityWatch then, and starts it again if it crashes,
but not after a person quits it from its menu (system_places says why,
from ActivityWatch's source). A person who quits it on purpose sees it
stay quit until the next `goodall start` or sign-in.

Goodall quits it too (`quit_activitywatch`), each time a work block ends:
`goodall pause`, `goodall stop`, and the menu's Quit goodall, which stops
first (goodall-ayy.23). The owner decided on 2026-12-03 that pausing or
quitting goodall does the same to ActivityWatch, so that what goodall is
not recording, ActivityWatch is not recording either; the setup page says
so to a person choosing it.

Who calls it: goodall.capture.activitywatch_running, whenever goodall would start
ActivityWatch: `goodall onboard` asking it for its identifier, and every
`goodall start` that finds nothing answering on its port. goodall.setup.onboard
plans writing the file and uses the warnings below; goodall.setup.sign_in
retries the setup until the file is written; goodall.setup.activitywatch_checks
looks at the files for `goodall doctor`, and only looks.

What starting ActivityWatch does (`start_activitywatch`), each command
through the runner:

1. Without goodall's LaunchAgent file, `open -g -a ActivityWatch`, as
   goodall always did.
2. If ActivityWatch's launcher, aw-qt, already runs in this account
   (`pgrep -x -U <uid> aw-qt`), nothing is started: it is still starting
   (launchd starts it at sign-in while `goodall sign-in` runs), or it runs
   on a port other than the recorded one. The caller waits for it either
   way.
3. `launchctl kickstart gui/<uid>/<label>`: when the LaunchAgent is
   loaded, launchd starts the program, and the copy that runs is
   launchd's, so a crash is restarted. That is the case after a person
   quit it.
4. When launchd does not have it loaded (onboarding wrote it during this
   sign-in, and launchd only reads the folder when someone signs in),
   `launchctl bootstrap gui/<uid> <file>` loads it, and launchd starts the
   program at once (`RunAtLoad`).
5. When launchd refuses both, `open -g -a ActivityWatch`, as in 1.

Decisions a reader would otherwise reverse-engineer:

- launchd is asked to start ActivityWatch only at the moment goodall
  would otherwise open it: nothing answers on its port and no aw-qt runs
  in the account. Two traps make every other moment wrong. A second aw-qt
  exits with status 1 when it finds the first one running, which launchd
  takes for a crash and answers by starting it again every ten seconds.
  And an aw-qt that finds any ActivityWatch server answering on its port,
  another account's included, silently uses that one (ADR 0016). So
  onboarding writes the file but never loads it by itself, and a file
  that changed takes effect at the next sign-in rather than by stopping
  the ActivityWatch that is recording.
- `kickstart` is used without `-k`, which would kill a running copy first.
  `bootstrap` and `kickstart` are launchctl's current subcommands;
  `load` is its legacy one (launchctl(1)).
- The LaunchAgent names `/Applications/ActivityWatch.app` by its full path,
  as launchd needs. When ActivityWatch is not there, onboarding writes no
  LaunchAgent, because launchd would try to start a missing program every
  ten seconds; it warns instead, and the next sign-in tries again.
- ActivityWatch's own start-at-login option writes a LaunchAgent of its
  own (system_places.activitywatch_own_agent_file). With both, two copies
  start at every sign-in and one of them loses, so onboarding and doctor
  warn and say to turn it off in ActivityWatch's menu. Goodall never
  changes or deletes that file: it is ActivityWatch's.

- Quitting is `pkill -TERM -x -U <uid> aw-qt`: SIGTERM to the launcher,
  in this account only, whoever started it. aw-qt answers SIGTERM as it
  answers Quit in its own menu: it stops its server and watchers and exits
  with 0 (system_places.activitywatch_agent_text gives the source), so
  launchd leaves it quit. `launchctl bootout` would also unload the
  LaunchAgent, and the next start would have to load it again.
- After asking, goodall waits a few seconds for the launcher to be gone,
  checking with `pgrep`. A Record work block chosen right after Pause
  would otherwise find the old copy still on its way out, start nothing,
  and wait for a server that is shutting down.
- Not yet confirmed on a real Mac (docs/setup/administrator-install.md, item
  24): that the server and both watchers end with the launcher, and how
  long that takes.
- One gap: with recording at sign-in turned off, launchd still starts
  ActivityWatch at sign-in, and it records until the first work block
  ends.

Not done here, on purpose: in mixed account mode, or for an eval without
ActivityWatch, nothing about it is written, started or quit. A mixed
account's ActivityWatch is the person's own, used as it is (ADR 0021,
amended 2026-12-12); the callers check that first.
"""

import os
import time
from dataclasses import dataclass

from goodall.core.runner import Command, CommandOutcome, Runner
from goodall.core.terminal import Failure
from goodall.setup import system_places

# launchd's command, and the one that finds a program by name, by their full
# paths: launchd gives the programs it starts a short PATH.
LAUNCHCTL = "/bin/launchctl"
PGREP = "/usr/bin/pgrep"
PKILL = "/usr/bin/pkill"

# ActivityWatch's launcher as the system lists it: the file name of the
# program inside its application (system_places).
LAUNCHER_PROCESS_NAME = "aw-qt"

# The application's name as macOS knows it, for `open -a`.
APPLICATION_NAME = "ActivityWatch"

# How long each command may take. `open` returns once macOS has the
# request, and launchctl once launchd has it, not once ActivityWatch is up.
OPEN_TIMEOUT_SECONDS = 10.0
LAUNCHCTL_TIMEOUT_SECONDS = 10.0
PGREP_TIMEOUT_SECONDS = 5.0

# pgrep's exit code when no program matched, and pkill's the same.
PGREP_NONE_FOUND = 1
PKILL_NONE_FOUND = 1

# After asking ActivityWatch to quit: how many times goodall looks for its
# launcher, and how long it waits between looks. Five seconds in all, which
# a menu click can bear; how long quitting really takes is not yet measured.
QUIT_CHECKS = 10
QUIT_CHECK_SECONDS = 0.5

# Waiting between those looks. A name of its own so a test can count the
# waits and not spend them.
wait = time.sleep


@dataclass(frozen=True)
class StartAttempt:
    """What asking for ActivityWatch to start did.

    `started` is True when goodall had macOS or launchd start it,
    `already_starting` when its launcher was found running and nothing was
    started, and `problem` says, as the end of a sentence, why it could
    not be started at all.
    """

    started: bool = False
    already_starting: bool = False
    problem: str | None = None


def start_activitywatch(runner: Runner) -> StartAttempt:
    """Start this account's ActivityWatch, through goodall's LaunchAgent when there is one; see the module docstring."""
    if not system_places.activitywatch_agent_file().exists():
        return open_application(runner)
    launcher_running = launcher_is_running(runner)
    if launcher_running is True:
        return StartAttempt(already_starting=True)
    if launcher_running is None:
        # Whether a copy runs is unknown, so launchd is not asked to start
        # one that could compete; `open` brings a running copy forward.
        return open_application(runner)
    kickstart = runner.run(
        Command([LAUNCHCTL, "kickstart", service_target()], timeout_seconds=LAUNCHCTL_TIMEOUT_SECONDS)
    )
    if kickstart.succeeded:
        return StartAttempt(started=True)
    bootstrap = runner.run(
        Command(
            [LAUNCHCTL, "bootstrap", domain_target(), str(system_places.activitywatch_agent_file())],
            timeout_seconds=LAUNCHCTL_TIMEOUT_SECONDS,
        )
    )
    if bootstrap.succeeded:
        return StartAttempt(started=True)
    return open_application(runner)


def quit_activitywatch(runner: Runner) -> str | None:
    """Ask this account's ActivityWatch to quit and wait a little for it to be gone; None when it is.

    Otherwise what went wrong, as the end of a sentence. An ActivityWatch
    that was not running is not a problem. See the module docstring for
    why SIGTERM, and why the wait.
    """
    result = runner.run(
        Command(
            [PKILL, "-TERM", "-x", "-U", str(os.getuid()), LAUNCHER_PROCESS_NAME],
            timeout_seconds=PGREP_TIMEOUT_SECONDS,
        )
    )
    if result.outcome != CommandOutcome.COMPLETED:
        return result.problem or "pkill could not be run"
    if result.exit_code == PKILL_NONE_FOUND:
        return None
    if result.exit_code != 0:
        return f"pkill exited with {result.exit_code}"
    for _ in range(QUIT_CHECKS):
        if launcher_is_running(runner) is not True:
            return None
        wait(QUIT_CHECK_SECONDS)
    return f"it was asked to quit and was still running {QUIT_CHECKS * QUIT_CHECK_SECONDS:g} seconds later"


def open_application(runner: Runner) -> StartAttempt:
    """`open -g -a ActivityWatch`: `-g` starts it without bringing it to the front, so the keyboard stays put."""
    opened = runner.run(Command(["open", "-g", "-a", APPLICATION_NAME], timeout_seconds=OPEN_TIMEOUT_SECONDS))
    if opened.problem is not None:
        return StartAttempt(problem=opened.problem)
    return StartAttempt(started=True)


def launcher_is_running(runner: Runner) -> bool | None:
    """True when ActivityWatch's launcher runs in this account, False when it does not, None when pgrep could not say.

    `-U` with this account's user id keeps another account's ActivityWatch
    out; `-x` matches the whole name only.
    """
    result = runner.run(
        Command(
            [PGREP, "-x", "-U", str(os.getuid()), LAUNCHER_PROCESS_NAME],
            timeout_seconds=PGREP_TIMEOUT_SECONDS,
        )
    )
    if result.outcome != CommandOutcome.COMPLETED:
        return None
    if result.exit_code == 0:
        return True
    if result.exit_code == PGREP_NONE_FOUND:
        return False
    return None


def domain_target() -> str:
    """launchd's name for this account's sign-in session, where its LaunchAgents run."""
    return f"gui/{os.getuid()}"


def service_target() -> str:
    """launchd's name for goodall's ActivityWatch LaunchAgent in this account's session."""
    return f"{domain_target()}/{system_places.ACTIVITYWATCH_LABEL}"


def agent_is_written() -> bool:
    """True when goodall's LaunchAgent for ActivityWatch is in place, saying exactly what goodall writes."""
    try:
        return system_places.activitywatch_agent_file().read_text(encoding="utf-8") == (
            system_places.activitywatch_agent_text()
        )
    except (OSError, UnicodeDecodeError):
        return False


def application_is_installed() -> bool:
    """True when ActivityWatch's launcher is where the LaunchAgent will look for it."""
    return system_places.activitywatch_program().is_file()


def own_start_at_login_is_on() -> bool:
    """True when ActivityWatch's own start-at-login option has written its LaunchAgent."""
    return os.path.lexists(system_places.activitywatch_own_agent_file())


# Warnings. None stops onboarding or a start; each says what to do next.


def own_start_at_login_warning() -> Failure:
    """The warning for ActivityWatch's own start-at-login option, turned on beside goodall's LaunchAgent."""
    own_agent_file = system_places.activitywatch_own_agent_file()
    return Failure(
        kind="activitywatch_own_start_at_login",
        what_happened=(
            f"ActivityWatch's own start-at-login option is on: its LaunchAgent {own_agent_file} is there. "
            "Goodall left it alone, because it is ActivityWatch's file."
        ),
        why=(
            "Goodall's LaunchAgent starts ActivityWatch at sign-in and again after a crash; ActivityWatch's own "
            "starts it at sign-in only. With both, two copies start at every sign-in and one stops at once. When "
            "goodall's is the one that stops, launchd keeps starting it again, and a crash later in the day is "
            "not restarted."
        ),
        what_to_do_next=(
            "In ActivityWatch's menu-bar menu, turn off its Start at login option, which removes its file. "
            "Goodall's LaunchAgent starts it from then on. Then run goodall doctor."
        ),
        commands_to_try=("goodall doctor",),
    )


def application_missing_warning() -> Failure:
    """The warning for an ActivityWatch that is not where the LaunchAgent would start it."""
    program = system_places.activitywatch_program()
    return Failure(
        kind="activitywatch_application_missing",
        what_happened=(
            f"ActivityWatch is not in the Applications folder ({program} is not there), so goodall did not write "
            "the LaunchAgent that starts it at sign-in and again after a crash."
        ),
        why=(
            "launchd starts a program by its full path, and would try every ten seconds to start one that is not there."
        ),
        what_to_do_next=(
            "Ask whoever set up this Mac to install ActivityWatch in the Applications folder "
            "(docs/setup/setup-by-hand.md, Part 1). Then run goodall onboard again with the same answers file. In an "
            "eval account the administrator install set up, signing in again does the same: each sign-in tries "
            "until it is done."
        ),
    )
