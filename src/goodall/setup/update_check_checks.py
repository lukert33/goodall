"""The diagnostic check of the daily update check, under the heading "Updates" (goodall-oxkk.5).

`goodall doctor` runs `UPDATE_CHECK_CHECKS` after every other check of this
account, before the first sign-in setup shared by the whole Mac
(goodall.setup.doctor). One check: "Goodall looks for a newer version once a
day". It is on when local settings do not turn it off (`check_for_updates`,
goodall.core.local_settings) and the LaunchAgent onboarding writes is in
place (goodall.setup.system_places); it last ran when `update-check.json`
says it last found an answer (goodall.setup.update_check). When goodall
cannot read whether local settings turn it off, it is off, and the warning
says why.

Every problem is a warning, never a failure: without the daily check goodall
records exactly as before, and only stops saying when a newer version is out.

Decisions a reader would otherwise reverse-engineer:

- **Three days.** The LaunchAgent asks once a day while the account is
  signed in, and launchd runs a run missed while the Mac slept when it
  wakes, so an answer older than `LONGEST_QUIET_DAYS` means something stops
  it: the account was signed out, the Mac was offline, the LaunchAgent does
  not run, or this goodall is not a clone of goodall's own repository, in
  which case it asks nothing (goodall.setup.update_check). `goodall update
  --check` says which, except for the LaunchAgent, which the next step
  says how to test.
- **No answer yet.** Onboarding writes the LaunchAgent and launchd loads it at
  the next sign-in, so for a while there is no answer, which is fine. Once the
  LaunchAgent is older than the same three days and there is still no answer,
  that warns too. The LaunchAgent's own modification time is when it was
  written.
- **How long ago, not a clock time.** "2 hours ago" needs no time zone, so a
  person reads it the same on any Mac.
- **Only looks** (AGENTS.md invariant 5): it reads local settings, the
  answer file, and the LaunchAgent's modification time, and runs nothing.
  It never asks launchd whether the LaunchAgent is loaded: `launchctl print`
  only reads too, but the answer file already says whether it ran.

It waits for local settings to be found: in an account goodall was never set
up in, there is no LaunchAgent to look for, and that is one failure already.
"""

import os
from datetime import datetime, timedelta

from goodall.core.durations import counted, describe_time
from goodall.core.local_settings import read_check_for_updates
from goodall.core.terminal import Failure
from goodall.setup import system_places, update_check
from goodall.setup.checks import Check, CheckContext, CheckOutcome, passed, warned
from goodall.setup.settings_checks import LOCAL_SETTINGS_FOUND

GROUP = "Updates"

DAILY_CHECK = "updates.daily_check"

# How long the daily check may go without an answer before doctor warns.
LONGEST_QUIET_DAYS = 3


def check_daily_update_check(context: CheckContext) -> CheckOutcome:
    """The check is turned on, its LaunchAgent is in place, and it found an answer in the last three days."""
    if context.now is None:
        raise RuntimeError("Doctor must give the checks the time now, so they can tell how long ago the check ran.")
    setting = read_check_for_updates()
    if setting.problem is not None:
        return warned([settings_unreadable_warning(setting.problem)])
    if not setting.turned_on:
        return warned([turned_off_warning()])
    agent_file = system_places.update_check_agent_file()
    try:
        agent_written_at = datetime.fromtimestamp(os.stat(agent_file).st_mtime, tz=context.now.tzinfo)
    except OSError:
        return warned([agent_missing_warning()])

    looked_at = last_looked_at()
    if looked_at is None:
        since_written = context.now - agent_written_at
        if since_written > timedelta(days=LONGEST_QUIET_DAYS):
            return warned([never_looked_warning(since_written)])
        return passed("Goodall has not looked for a newer version yet. It looks once a day.")
    since_looked = context.now - looked_at
    if since_looked > timedelta(days=LONGEST_QUIET_DAYS):
        return warned([not_looked_lately_warning(since_looked)])
    return passed(f"Goodall last looked for a newer version {how_long_ago(since_looked)}.")


def last_looked_at() -> datetime | None:
    """When the daily check last found an answer, or None when it has none, or none goodall can read."""
    answer = update_check.read_last_answer()
    if answer is None:
        return None
    checked_at = answer.get("checked_at")
    if not isinstance(checked_at, str):
        return None
    try:
        moment = datetime.fromisoformat(checked_at)
    except ValueError:
        return None
    # A time with no time zone cannot be compared with now; goodall always writes one.
    if moment.tzinfo is None:
        return None
    return moment


def how_long_ago(duration: timedelta) -> str:
    """`2 hours ago` under a day, then whole days: `4 days ago`."""
    if duration < timedelta(days=1):
        return describe_time(duration) + " ago"
    return counted(duration.days, "day") + " ago"


def turned_off_warning() -> Failure:
    return Failure(
        kind="update_check_turned_off",
        what_happened="Goodall does not look for a newer version: your local settings say check_for_updates = false.",
        why="Goodall will not tell you when a newer version is out.",
        what_to_do_next=(
            "Nothing, if you turned it off on purpose. To turn it on, change that line in your local settings to "
            "check_for_updates = true."
        ),
    )


def settings_unreadable_warning(problem: str) -> Failure:
    """The same words `goodall update --check` shows, said in the present tense: it asks nothing every day."""
    return Failure(
        kind="update_check_settings_unreadable",
        what_happened=f"Goodall does not look for a newer version. {problem}",
        why=(
            "Your local settings may turn the check off, so goodall asks nothing until it can read them, and will "
            "not tell you when a newer version is out."
        ),
        what_to_do_next=(
            "Fix your local settings: the Settings checks above say what is wrong in them. The line that turns the "
            "check off is check_for_updates = false, and check_for_updates = true turns it on."
        ),
    )


def agent_missing_warning() -> Failure:
    return Failure(
        kind="update_check_agent_missing",
        what_happened=(
            "Goodall does not look for a newer version once a day: there is no LaunchAgent for it at "
            f"{system_places.update_check_agent_file()}."
        ),
        why="goodall onboard writes it. Without it, goodall looks only when you run goodall update --check.",
        what_to_do_next="Run goodall onboard again, which writes it, or run goodall update --check now and then.",
    )


def not_looked_lately_warning(since_looked: timedelta) -> Failure:
    return Failure(
        kind="update_check_not_run_lately",
        what_happened=f"Goodall last found out whether a newer version exists {how_long_ago(since_looked)}.",
        why=QUIET_REASON,
        what_to_do_next=QUIET_NEXT_STEP,
    )


def never_looked_warning(since_written: timedelta) -> Failure:
    return Failure(
        kind="update_check_not_run_lately",
        what_happened=(
            "Goodall has never found out whether a newer version exists, though its daily check was set up "
            f"{how_long_ago(since_written)}."
        ),
        why=QUIET_REASON,
        what_to_do_next=QUIET_NEXT_STEP,
    )


QUIET_REASON = (
    "It finds out only while you are signed in to this account and this Mac is online, and only for a goodall "
    "installed from goodall's own repository."
)
# Trap: running `goodall update --check` by hand writes a fresh answer, so this
# warning goes away even when the daily LaunchAgent never runs. The second
# sentence says how to tell the two apart.
QUIET_NEXT_STEP = (
    "Run goodall update --check, which says what stops it. Its answer makes this warning go away even if the daily "
    "check does not run, so to tell whether it runs, sign out and back in, stay signed in past noon, and run goodall "
    "doctor the next day. If this warning is back, macOS does not run the daily check: launchctl print "
    f"gui/$(id -u)/{system_places.UPDATE_CHECK_LABEL} says whether it has loaded it."
)


UPDATE_CHECK_CHECKS: list[Check] = [
    Check(
        id=DAILY_CHECK,
        group=GROUP,
        summary="Goodall looks for a newer version once a day",
        prerequisites=[LOCAL_SETTINGS_FOUND],
        run=check_daily_update_check,
    ),
]
