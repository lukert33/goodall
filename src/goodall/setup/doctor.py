"""`goodall doctor`: checks this macOS user account and its eval setup, and changes nothing.

Called by `cli.main` when someone runs `goodall doctor` or
`goodall doctor --json`. It runs every check in `DOCTOR_CHECKS`, in order
(goodall.setup.checks explains how a failed check skips the ones that depend on
it), and shows the results either as a grouped report or as one JSON
document. Both are built from the same list of `CheckResult` records, so
they cannot disagree.

Exit code: 1 when any check failed, otherwise 0. Warnings do not fail it: a
warning means goodall works, in a reduced way. Nor does a check goodall
could not verify: it is reported as unverified, which is neither a pass nor
a failure, and the report says what the contributor can check by hand.

A healthy eval with secrets always has one unverified check, because the
field a secret reference names cannot be checked without reading the
secret. So when nothing failed or warned and only unverified checks
remain, the text report says "All checks passed." above the counts, and
why the rest were not checked (`closing_line`). The check keeps its
unverified status, in the report and in `--json`, so "not checked" is
never mistaken for "fine"; `--json` gets no closing line, because an agent
reads the counts.
Skips are not counted either, because a check is only ever skipped when
another check in the same report failed (goodall.setup.checks), so a report with
a skip already exits 1.

Doctor is strictly read-only (AGENTS.md invariant 5): it creates, changes
and deletes nothing, so a contributor can always run it first when
something seems wrong.

The JSON document, whose shape agents rely on:

    {
      "schema_version": 2,
      "summary": {"passed": 7, "warned": 0, "failed": 0, "skipped": 0, "unverified": 0},
      "checks": [CheckResult.as_json(), ...]
    }

In the account that ran the administrator install, nothing of goodall's
is set up, on purpose (docs/setup/administrator-install.md): the eval is in
the eval account. There the checks of an account's own setup could only
fail or be skipped, which reads as a broken install to the person who has
just done everything right. So when the staged answers name another
account as the eval account, and this account has no local settings of
its own, doctor runs only the checks of what the install left for the
whole Mac, and says where to check the rest (`eval_account_elsewhere`).
The JSON document then also has `eval_account_checked_elsewhere`, the eval
account's name.

`schema_version` is raised whenever a key changes meaning or disappears;
adding a key does not raise it. Nor does adding a status (and its count),
because an agent should treat any status other than "pass" and "warn" as
needing attention, and so reads a new one correctly.
"""

import os

from goodall.capture.work_block_commands import Clock
from goodall.core import exit_codes
from goodall.core.local_settings import RelativeConfigDirectoryError, find_local_settings_location
from goodall.core.runner import Command, Runner
from goodall.core.terminal import CheckResult, CheckStatus, Terminal, count_checks
from goodall.setup import administrator_install, system_places
from goodall.setup.activitywatch_checks import ACTIVITYWATCH_CHECKS
from goodall.setup.antigravity_checks import ANTIGRAVITY_CHECKS
from goodall.setup.checks import Check, CheckContext, run_checks
from goodall.setup.claude_code_checks import CLAUDE_CODE_CHECKS
from goodall.setup.first_sign_in_checks import FIRST_SIGN_IN_CHECKS
from goodall.setup.program_checks import PROGRAM_CHECKS
from goodall.setup.secrets_checks import CHECKS_UNVERIFIABLE_WITHOUT_A_SECRET, SECRETS_CHECKS
from goodall.setup.settings_checks import SETTINGS_CHECKS
from goodall.setup.telemetry_checks import TELEMETRY_CHECKS
from goodall.setup.update_check_checks import UPDATE_CHECK_CHECKS

# The layout of `goodall doctor --json`. Version 2 renamed a check's
# `waiting_for` to `waiting_for_check_id`, because its value is the id of
# another check (AGENTS.md, "Conventions from Rails").
DOCTOR_JSON_SCHEMA_VERSION = 2

# Every check doctor runs, in order. The settings checks come first, because
# they say which eval this account belongs to; then the checks that run
# other programs (tools, the eval account, the record repo); then the
# checks of the env file and the shared env file (secrets); then Claude
# Code's hooks; then the active work block's telemetry receiver; last, the
# eval account's ActivityWatch, which only an eval that includes it asks about;
# then whether goodall looks for a newer version once a day
# (goodall.setup.update_check_checks); and after everything about this account, the first sign-in setup shared by
# the whole Mac (goodall.setup.first_sign_in_checks). A check
# is shown under its group's heading wherever it runs: the secrets
# manager's command, which waits for the env file, is shown under "Tools".
DOCTOR_CHECKS: list[Check] = [
    *SETTINGS_CHECKS,
    *PROGRAM_CHECKS,
    *SECRETS_CHECKS,
    *CLAUDE_CODE_CHECKS,
    *ANTIGRAVITY_CHECKS,
    *TELEMETRY_CHECKS,
    *ACTIVITYWATCH_CHECKS,
    *UPDATE_CHECK_CHECKS,
    *FIRST_SIGN_IN_CHECKS,
]


def run_doctor(terminal: Terminal, runner: Runner, clock: Clock, as_json: bool) -> int:
    """Run every check, show the results, and return the exit code.

    `runner` is how the checks start other programs (goodall.core.runner).
    `clock` says what time it is, once, so every check agrees on which work
    block is active.
    """
    eval_account_name = eval_account_elsewhere(runner)
    checks = DOCTOR_CHECKS
    if eval_account_name is not None:
        checks = FIRST_SIGN_IN_CHECKS
    results = run_checks(checks, CheckContext(runner=runner, now=clock()))
    if as_json:
        document = doctor_document(results)
        if eval_account_name is not None:
            document["eval_account_checked_elsewhere"] = eval_account_name
        terminal.write_json(document)
    else:
        if eval_account_name is not None:
            terminal.show_paragraph(
                f"The eval account on this Mac is {eval_account_name}, not this account. That is as it should be. "
                "Here, goodall doctor checks only the files the administrator install put on this Mac for every "
                f"account. To check the rest, sign in to {eval_account_name} and run goodall doctor there."
            )
        terminal.show_check_report(results, closing_line(results))

    if count_checks(results).failed > 0:
        return exit_codes.ERROR
    return exit_codes.SUCCESS


def eval_account_elsewhere(runner: Runner) -> str | None:
    """The eval account's name, when this is the administrator account an install was run from; else None.

    Every one of these must hold, or doctor runs all its checks:

    - the staged answers file names an account other than this one, and
      root owns that file so no other account can change it;
    - this account has no goodall setup of its own (Try it out, beside an
      eval account, has local settings and gets every check);
    - this account is an administrator, so a second standard account that
      is not yet set up is not told all is well;
    - an account of that name is on this Mac, so staged files that outlive
      a deleted eval account do not point a person at an account that is
      gone.

    Both questions asked of macOS only read (`id -Gn`, `dscl . -list /Users`).
    """
    eval_account_name = administrator_install.staged_answers_name(runner)
    if eval_account_name is None or eval_account_name == system_places.current_account_name():
        return None
    try:
        settings_file = find_local_settings_location().settings_file
    except RelativeConfigDirectoryError:
        return None
    if os.path.lexists(settings_file):
        return None
    if administrator_install.check_administrator(runner) is not None:
        return None
    account_list = runner.run(Command(administrator_install.ACCOUNT_LIST_COMMAND))
    if not account_list.succeeded or eval_account_name not in account_list.standard_output.split():
        return None
    return eval_account_name


def closing_line(results: list[CheckResult]) -> str | None:
    """The sentence above the counts when nothing failed or warned but some checks are unverified, else None.

    It says the report is healthy, then why the rest were not checked:
    because checking would mean reading a secret, when that is the only
    reason, and otherwise only that they could not be checked (a secrets
    manager that did not answer is worth a second look). When every check
    passed, or anything failed or warned, the counts say it all.
    """
    counts = count_checks(results)
    if counts.failed > 0 or counts.warned > 0 or counts.unverified == 0:
        return None

    all_need_a_secret = True
    for result in results:
        if result.status == CheckStatus.UNVERIFIED and result.id not in CHECKS_UNVERIFIABLE_WITHOUT_A_SECRET:
            all_need_a_secret = False

    if counts.unverified == 1:
        things = "One thing goodall"
        verb = "is"
    else:
        things = f"{counts.unverified} things goodall"
        verb = "are"
    if all_need_a_secret:
        return f"All checks passed. {things} cannot check without reading a secret."
    return f"All checks passed. {things} could not check {verb} marked unverified."


def doctor_document(results: list[CheckResult]) -> dict[str, object]:
    """Build the `--json` document from the same results the report shows."""
    counts = count_checks(results)
    check_documents = []
    for result in results:
        check_documents.append(result.as_json())
    return {
        "schema_version": DOCTOR_JSON_SCHEMA_VERSION,
        "summary": {
            "passed": counts.passed,
            "warned": counts.warned,
            "failed": counts.failed,
            "skipped": counts.skipped,
            "unverified": counts.unverified,
        },
        "checks": check_documents,
    }
