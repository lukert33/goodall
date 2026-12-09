"""`goodall dry-run`: checks that the last finished work block recorded everything it should have, and changes nothing.

Called by `cli.main` for `goodall dry-run` and `goodall dry-run --json`. It
works like `goodall doctor` (goodall.setup.doctor): a list of checks, run in
order by goodall.setup.checks.run_checks, shown as one report or one JSON
document built from the same results. Where doctor asks whether the account
is set up, this asks whether a work block actually recorded: the record in
the record repo, the copies of agent sessions, and the telemetry receipts
(goodall.setup.dry_run_checks explains each line and what it leaves out).

It never starts a work block or a model, and writes nothing (AGENTS.md
invariant 5). The name is the owner's; what it checks is the real work block,
not a rehearsal of one (goodall-ayy.3, decided 2026-12-09).

Exit code: 1 when any check failed, otherwise 0. A skipped check always
follows a failed one, so failures alone decide. A line that could not be
verified is neither.

The JSON document, whose shape agents rely on:

    {
      "schema_version": 1,
      "work_block_id": "<id of the work block checked>" or null,
      "summary": {"passed": 9, "warned": 0, "failed": 0, "skipped": 0, "unverified": 0},
      "checks": [CheckResult.as_json(), ...]
    }

`work_block_id` is null when no finished work block was found. Checks
carry the same fields as in `goodall doctor --json`, and their ids begin
`settings.` or `dry_run.`.
"""

from goodall.capture.work_block_commands import Clock
from goodall.core import exit_codes
from goodall.core.runner import Runner
from goodall.core.terminal import CheckResult, Terminal, count_checks
from goodall.setup.checks import CheckContext, run_checks
from goodall.setup.dry_run_checks import dry_run_checks
from goodall.setup.settings_checks import (
    LOCAL_SETTINGS_FOUND,
    LOCAL_SETTINGS_VALID,
    RECORD_REPO_FOUND,
    SETTINGS_CHECKS,
)

# The layout of `goodall dry-run --json`.
DRY_RUN_JSON_SCHEMA_VERSION = 1

# The settings checks the dry run builds on: where the record repo and the log directory are.
SETTINGS_CHECKS_NEEDED = [LOCAL_SETTINGS_FOUND, LOCAL_SETTINGS_VALID, RECORD_REPO_FOUND]


def run_dry_run(terminal: Terminal, runner: Runner, clock: Clock, as_json: bool) -> int:
    """Run the checks, show the results, and return the exit code."""
    checks = []
    for check in SETTINGS_CHECKS:
        if check.id in SETTINGS_CHECKS_NEEDED:
            checks.append(check)
    checks.extend(dry_run_checks())

    context = CheckContext(runner=runner, now=clock())
    results = run_checks(checks, context)

    work_block_id = None
    if context.last_work_block is not None:
        work_block_id = context.last_work_block.id
    if as_json:
        terminal.write_json(dry_run_document(results, work_block_id))
    else:
        terminal.show_check_report(results, closing_line(results, work_block_id))

    if count_checks(results).failed > 0:
        return exit_codes.ERROR
    return exit_codes.SUCCESS


def closing_line(results: list[CheckResult], work_block_id: str | None) -> str | None:
    """The sentence above the counts: which work block was checked, and that all of it was recorded when it was."""
    if work_block_id is None:
        return None
    counts = count_checks(results)
    if counts.failed > 0 or counts.skipped > 0 or counts.unverified > 0:
        return f"Checked work block {work_block_id}."
    return f"Checked work block {work_block_id}: everything it should have recorded is there."


def dry_run_document(results: list[CheckResult], work_block_id: str | None) -> dict[str, object]:
    """Build the `--json` document from the same results the report shows."""
    counts = count_checks(results)
    check_documents = []
    for result in results:
        check_documents.append(result.as_json())
    return {
        "schema_version": DRY_RUN_JSON_SCHEMA_VERSION,
        "work_block_id": work_block_id,
        "summary": {
            "passed": counts.passed,
            "warned": counts.warned,
            "failed": counts.failed,
            "skipped": counts.skipped,
            "unverified": counts.unverified,
        },
        "checks": check_documents,
    }
