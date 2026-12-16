"""`goodall activitywatch add` and `remove`: change whether an existing eval includes ActivityWatch.

Called by `cli.main`. Whether an eval includes ActivityWatch is first chosen
on the setup page, for a new eval. These commands change it afterwards, for
an eval account that is already set up, so a person who left ActivityWatch
out can add it, and one who has it can take it out again (goodall-ayy.25).
Both offer `--json`, ask no question (the settings page is where a person
chooses, ADR 0030) and can be run again: what is already true is reported
unchanged, and a run that stopped part way is finished by running it again.

`add` in a dedicated eval account, in this order, each change shown as it is made:

1. `activitywatch = true` in the eval config, committed on its own in the
   record repo. A person's other uncommitted edits to eval.toml are never
   swept into that commit: if there are any, goodall refuses first.
2. ActivityWatch installed with Homebrew, when it is not in the
   Applications folder and Homebrew is on this Mac. Without either, or when
   Homebrew fails, the rest still happens and a warning says how to finish.
3. What onboarding does for ActivityWatch (goodall.setup.activitywatch_setup):
   a port of its own in its two settings files, goodall's LaunchAgent, and
   its identifier recorded in local settings. The port is the one local
   settings already hold, so an ActivityWatch that was removed and is added
   again keeps its port, else 5610.

`add` in a mixed account, one the person also uses for other things (ADR
0021, amended 2026-12-12). There the ActivityWatch is the person's own, it
records the whole account all the time, and goodall keeps only what it
recorded inside work blocks. In this order:

1. The account's ActivityWatch is found as it is: the port its own
   settings name (5600 unless they say another), asked once for its
   identifier, which must be the one in this account's ActivityWatch
   folder. Goodall installs nothing, starts nothing, writes neither of
   ActivityWatch's settings files and no LaunchAgent. When it does not
   answer, or is another account's, `add` refuses and changes nothing.
2. `activitywatch = true` in the eval config, committed on its own, as in
   a dedicated account.
3. The port and identifier recorded in local settings. From here on
   ActivityWatch is part of this account's record
   (goodall.core.eval_config.activitywatch_is_used): each work block that ends
   gets a copy of what ActivityWatch recorded between its start and end.
4. The earlier work blocks filled in: for each ended work block that has
   no copy yet, what the account's ActivityWatch holds for that work
   block's time is copied, cut to its start and end, by the same function
   that copies a work block when it ends
   (goodall.capture.activitywatch_copies.copy_work_blocks). The report says how
   many were filled in. A copy that fails is a warning, and running `add`
   again fills in the rest.

`remove`, in this order:

1. ActivityWatch quit in this account, and goodall's LaunchAgent unloaded
   and deleted, so nothing starts it at the next sign-in. Not in a mixed
   account, where goodall started nothing and the ActivityWatch is the
   person's to quit.
2. `activitywatch = false` in the eval config, committed on its own.

Decisions a reader would otherwise reverse-engineer:

- **Remove leaves ActivityWatch's data and settings alone** (invariant 2,
  and as `goodall teardown` does): the port line in its settings files, its
  identifier file and everything it recorded. Copies already made into the
  log directory are records and stay. Local settings keep the port and
  identifier too, so adding it again finds the same port; they are unused
  while the eval config says `activitywatch = false`. The application itself
  stays installed: goodall does not uninstall what a person may use for
  other things.
- **Remove quits before it edits the config**, so a failure to quit leaves
  the config saying ActivityWatch is included and running the command again
  does the rest. Add does the config first, because the later steps only
  warn: an ActivityWatch that is not installed yet is finished by running
  `add` again.
- **In a mixed account `add` checks ActivityWatch before it edits the
  config**, the other way round from a dedicated account, because there
  goodall cannot finish the setup itself later: it never installs or
  starts the person's ActivityWatch. So a config that says ActivityWatch
  is included is never left beside an ActivityWatch goodall has not seen.
- **In a mixed account goodall never starts ActivityWatch**, at sign-in or
  at `goodall start`. Starting it would leave a program that records the
  whole account running after the work block, in an account used for
  other things; `goodall start` warns when it is not running instead
  (goodall.capture.activitywatch_running.check_it_answers).
- **Homebrew runs as this account, never with sudo**, with the terminal
  handed over, as the administrator install does
  (goodall.setup.activitywatch_application). In a standard eval account it
  often cannot install into the Applications folder; that is a warning, not
  a failure, and the next step is to install by hand.

What is never shown: ActivityWatch's identifier.
"""

import tomllib
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from goodall.capture import activitywatch_copies, activitywatch_launch_agent
from goodall.capture.record_repo import run_git
from goodall.capture.work_block_records import ended_work_block_records
from goodall.core import exit_codes
from goodall.core.eval_config import (
    EVAL_CONFIG_FILE_NAME,
    EvalConfig,
    activitywatch_is_the_persons_own,
    check_eval_config_table,
    read_eval_config,
)
from goodall.core.local_settings import LocalSettings, read_local_settings
from goodall.core.runner import Command, CommandOutcome, Runner
from goodall.core.terminal import Failure, Terminal
from goodall.setup import activitywatch_application, activitywatch_setup, system_places
from goodall.setup.answers_file import EXISTING_EVAL, Answers
from goodall.setup.onboard import (
    ORDINARY_FILE,
    ChangeAction,
    CommitFiles,
    OnboardingPlan,
    PlannedChange,
    Planning,
    WriteFile,
    apply_plan,
    eval_config_not_committed_failure,
    git_identity_is_set,
    git_identity_missing_failure,
    plan_activitywatch,
    read_text_if_present,
    write_activitywatch_settings,
)
from goodall.setup.toml_writer import TABLE_HEADER_PATTERN, replace_top_level_value

Clock = Callable[[], datetime]

# The eval config key this module sets.
ACTIVITYWATCH_KEY = "activitywatch"


@dataclass
class ActivityWatchReport:
    """What one run came to, shown as text or as one JSON document.

    `outcome` is one of "applied", "nothing_to_change", "stopped" (a change
    failed part way) and "rejected" (nothing was changed, and the failures
    say why). `changes` holds each change in the order it was planned, as
    `PlannedChange.as_json` gives it. `activitywatch_is_the_persons_own` is
    True in a mixed account, where the ActivityWatch is the person's own; it
    only chooses the words a person reads at the end, and `as_json` leaves
    it out.
    """

    action: str
    outcome: str = "nothing_to_change"
    changes: list[dict[str, object]] = field(default_factory=list)
    # How many earlier work blocks `add` filled in from the account's ActivityWatch: mixed account mode only.
    work_blocks_filled_in: int = 0
    warnings: list[Failure] = field(default_factory=list)
    failures: list[Failure] = field(default_factory=list)
    activitywatch_is_the_persons_own: bool = False

    def as_json(self) -> dict[str, object]:
        warnings = []
        for warning in self.warnings:
            warnings.append(warning.as_json())
        failures = []
        for failure in self.failures:
            failures.append(failure.as_json())
        return {
            "action": self.action,
            "outcome": self.outcome,
            "changes": self.changes,
            "work_blocks_filled_in": self.work_blocks_filled_in,
            "warnings": warnings,
            "failures": failures,
        }


def run_activitywatch_add(terminal: Terminal, runner: Runner, clock: Clock, as_json: bool) -> int:
    """Add ActivityWatch to this eval account; return the exit code."""
    report = ActivityWatchReport(action="add")
    settings = read_settings_and_config(report, runner)
    if settings is None:
        return finish(terminal, report, as_json)
    local_settings, eval_config = settings
    if activitywatch_is_the_persons_own(local_settings):
        return add_in_mixed_account(terminal, runner, clock, as_json, report, local_settings, eval_config)

    planning = new_planning(local_settings, runner, clock())
    if not eval_config.activitywatch:
        plan_eval_config_choice(planning, local_settings, eval_config, wanted=True)
        if planning.failures:
            report.failures.extend(planning.failures)
            report.outcome = "rejected"
            return finish(terminal, report, as_json)
        if not make_changes(terminal, runner, planning, report, as_json):
            return finish(terminal, report, as_json)

    install_if_missing(terminal, runner, report, as_json)

    # Local settings are read again: the eval config's commit did not change
    # them, but a person may have, and the port is theirs to have set.
    again = read_local_settings()
    if isinstance(again, list):
        report.failures.extend(again)
        report.outcome = "stopped"
        return finish(terminal, report, as_json)
    planning = new_planning(again, runner, clock())
    plan_activitywatch(planning, again)
    if not make_changes(terminal, runner, planning, report, as_json):
        return finish(terminal, report, as_json)
    start_if_not_running(runner, report)
    return finish(terminal, report, as_json)


def add_in_mixed_account(
    terminal: Terminal,
    runner: Runner,
    clock: Clock,
    as_json: bool,
    report: ActivityWatchReport,
    local_settings: LocalSettings,
    eval_config: EvalConfig,
) -> int:
    """Include the person's own ActivityWatch, kept to work blocks, and fill in the earlier ones; the exit code.

    The four steps the module docstring lists for a mixed account.
    """
    report.activitywatch_is_the_persons_own = True
    now = clock()

    # 1. The account's ActivityWatch, as it is. Nothing is changed until it has answered as this account's.
    port = local_settings.activitywatch_port
    if port is None:
        port = activitywatch_setup.port_in_own_settings()
    found = activitywatch_setup.find_identifier_as_it_is(runner, port, activitywatch_setup.device_id_file())
    if isinstance(found, Failure):
        report.failures.append(found)
        report.outcome = "rejected"
        return finish(terminal, report, as_json)
    recorded_device_id = local_settings.activitywatch_device_id
    if recorded_device_id is not None and found != recorded_device_id:
        report.failures.append(activitywatch_setup.identifier_differs_warning(local_settings.settings_file))
        report.outcome = "rejected"
        return finish(terminal, report, as_json)

    # 2. The eval config.
    if not eval_config.activitywatch:
        planning = new_planning(local_settings, runner, now)
        plan_eval_config_choice(planning, local_settings, eval_config, wanted=True)
        if planning.failures:
            report.failures.extend(planning.failures)
            report.outcome = "rejected"
            return finish(terminal, report, as_json)
        if not make_changes(terminal, runner, planning, report, as_json):
            return finish(terminal, report, as_json)

    # 3. Its port and identifier in local settings.
    settings_recorded = local_settings.activitywatch_port == port and recorded_device_id == found
    if not settings_recorded:
        problem = write_activitywatch_settings(local_settings.settings_file, port, found, now)
        if problem is not None:
            report.failures.append(problem)
            report.outcome = "stopped"
            return finish(terminal, report, as_json)
        if not as_json:
            terminal.show_paragraph(
                f"Local settings: activitywatch_port = {port} and activitywatch_device_id recorded in "
                f"{local_settings.settings_file}, the ones this account's own ActivityWatch has. Nothing of "
                "ActivityWatch's is changed."
            )
    report.changes.append(
        {
            "id": "activitywatch_identifier",
            "what": "ActivityWatch identifier",
            "path": str(local_settings.settings_file),
            "action": "unchanged" if settings_recorded else "change",
            "details": [
                f"activitywatch_port = {port} and activitywatch_device_id, the ones this account's own "
                "ActivityWatch has; nothing of ActivityWatch's is changed"
            ],
            "done": not settings_recorded,
        }
    )

    # 4. The earlier work blocks.
    fill_in_earlier_work_blocks(runner, report, local_settings, port, found, now)
    return finish(terminal, report, as_json)


def fill_in_earlier_work_blocks(
    runner: Runner, report: ActivityWatchReport, local_settings: LocalSettings, port: int, device_id: str, now: datetime
) -> None:
    """Copy what ActivityWatch holds for each ended work block that has no copy yet, cut to that work block.

    Every ended work block of this contributor is offered, and
    goodall.capture.activitywatch_copies.copy_work_blocks passes over those that
    have their copy, so running `add` again copies nothing twice. A copy
    that could not be taken is a warning: the work blocks copied before it
    keep theirs, and the next `add`, or the next work block to end, tries
    the rest.
    """
    log_directory = local_settings.log_directory.path
    ended_work_blocks = []
    for record in ended_work_block_records(local_settings.record_repo.path, log_directory):
        if record.contributor_id != local_settings.contributor or record.ended_at is None:
            continue
        ended_work_blocks.append(activitywatch_copies.WorkBlockTime(record.id, record.started_at, record.ended_at))
    copies = activitywatch_copies.copy_work_blocks(
        runner, log_directory, port, device_id, local_settings.settings_file, now, ended_work_blocks
    )
    report.work_blocks_filled_in = copies.copied_count
    if copies.copied_count > 0:
        report.changes.append(
            {
                "id": "activitywatch_work_blocks_filled_in",
                "what": "Earlier work blocks",
                "path": str(log_directory / activitywatch_copies.COPIES_FOLDER_NAME),
                "action": "create",
                "details": [
                    f"{describe_work_blocks(copies.copied_count)} filled in: a copy of what ActivityWatch recorded "
                    "between its start and its end, and nothing from outside it"
                ],
                "done": True,
            }
        )
    if copies.problem is not None:
        report.warnings.append(not_filled_in_warning(copies.problem))


def describe_work_blocks(count: int) -> str:
    """`1 earlier work block`, `2 earlier work blocks`."""
    if count == 1:
        return "1 earlier work block"
    return f"{count} earlier work blocks"


def run_activitywatch_remove(terminal: Terminal, runner: Runner, clock: Clock, as_json: bool) -> int:
    """Take ActivityWatch out of this eval account; return the exit code."""
    report = ActivityWatchReport(action="remove")
    settings = read_settings_and_config(report, runner)
    if settings is None:
        return finish(terminal, report, as_json)
    local_settings, eval_config = settings

    report.activitywatch_is_the_persons_own = activitywatch_is_the_persons_own(local_settings)
    agent_file = system_places.activitywatch_agent_file()
    # In a mixed account the ActivityWatch is the person's own: goodall started none, and quits none.
    if not report.activitywatch_is_the_persons_own and (eval_config.activitywatch or agent_file.exists()):
        stopped = stop_activitywatch(terminal, runner, report, as_json)
        if not stopped:
            return finish(terminal, report, as_json)
    if eval_config.activitywatch:
        planning = new_planning(local_settings, runner, clock())
        plan_eval_config_choice(planning, local_settings, eval_config, wanted=False)
        if planning.failures:
            report.failures.extend(planning.failures)
            report.outcome = "stopped"
            return finish(terminal, report, as_json)
        make_changes(terminal, runner, planning, report, as_json)
    return finish(terminal, report, as_json)


def read_settings_and_config(report: ActivityWatchReport, runner: Runner) -> tuple[LocalSettings, EvalConfig] | None:
    """This account's local settings and eval config, or None after putting why not in `report`."""
    local_settings = read_local_settings()
    if isinstance(local_settings, list):
        report.failures.extend(local_settings)
        report.failures.append(not_set_up_failure(report.action))
        report.outcome = "rejected"
        return None
    eval_config = read_eval_config(local_settings.record_repo.path, local_settings.settings_file)
    if isinstance(eval_config, list):
        report.failures.extend(eval_config)
        report.outcome = "rejected"
        return None
    return local_settings, eval_config


def new_planning(local_settings: LocalSettings, runner: Runner, now: datetime) -> Planning:
    """An empty plan. The `Answers` only name this account's folders: nothing here is decided by an answers file."""
    answers = Answers(
        answers_file=local_settings.settings_file,
        text="",
        account_mode=local_settings.account_mode,
        eval_choice=EXISTING_EVAL,
        new_eval=None,
        contributor_id=local_settings.contributor,
        display_name=None,
        main_workstream=local_settings.main_workstream,
        record_repo=local_settings.record_repo,
        log_directory=local_settings.log_directory,
        secrets_manager=local_settings.secrets_manager,
        activitywatch_port=local_settings.activitywatch_port,
        activitywatch_device_id=local_settings.activitywatch_device_id,
    )
    return Planning(answers=answers, runner=runner, now=now)


def make_changes(
    terminal: Terminal, runner: Runner, planning: Planning, report: ActivityWatchReport, as_json: bool
) -> bool:
    """Show `planning`'s changes, make them, and add what happened to `report`; False when one failed."""
    plan = OnboardingPlan(answers=planning.answers, changes=planning.changes, warnings=planning.warnings)
    if not as_json:
        show_plan(terminal, plan)
    report.warnings.extend(plan.warnings)
    if not plan.changes_to_make:
        add_changes_to_report(report, plan, [])
        return True
    applied = apply_plan(plan, runner)
    add_changes_to_report(report, plan, applied.done_ids)
    report.warnings.extend(applied.warnings)
    if applied.failure is not None:
        report.failures.append(applied.failure)
        report.outcome = "stopped"
        return False
    return True


def add_changes_to_report(report: ActivityWatchReport, plan: OnboardingPlan, done_ids: list[str]) -> None:
    for change in plan.changes:
        report.changes.append(change.as_json(change.id in done_ids))


def show_plan(terminal: Terminal, plan: OnboardingPlan) -> None:
    """The rows of what is about to change, and what each does, before any of it is made."""
    if not plan.changes_to_make and not plan.warnings:
        return
    rows = []
    for change in plan.changes:
        rows.append([str(change.action), change.what, str(change.path)])
    terminal.show_rows(["Change", "What", "Path"], rows)
    for change in plan.changes:
        if change.details:
            terminal.show_paragraph(f"{change.what}: " + "; ".join(change.details) + ".")


def plan_eval_config_choice(
    planning: Planning, local_settings: LocalSettings, eval_config: EvalConfig, wanted: bool
) -> None:
    """Plan setting `activitywatch` in the eval config to `wanted` and committing that alone; failures go in `planning`.

    Only that one line changes. An existing line keeps its comment; a
    missing one is added right after the last line above the first table.
    What is written must pass the eval config's own reader and say what was
    asked, or goodall leaves the file alone.
    """
    config_file = eval_config.config_file
    record_repo = local_settings.record_repo.path
    status = run_git(planning.runner, record_repo, ["status", "--porcelain", "--", EVAL_CONFIG_FILE_NAME])
    if not status.succeeded or status.standard_output.strip() != "":
        planning.failures.append(eval_config_not_committed_failure(config_file))
        return
    if not git_identity_is_set(planning.runner, record_repo):
        planning.failures.append(git_identity_missing_failure(record_repo))
        return
    existing_text = read_text_if_present(config_file)
    new_text = None
    if existing_text is not None:
        new_text = text_with_choice(existing_text, wanted)
    checked = None
    if new_text is not None:
        try:
            checked = check_eval_config_table(config_file, tomllib.loads(new_text))
        except tomllib.TOMLDecodeError:
            checked = None
    if checked is None or isinstance(checked, list) or checked.activitywatch != wanted:
        planning.failures.append(choice_not_replaceable_failure(config_file, wanted))
        return
    assert new_text is not None

    word = "true" if wanted else "false"
    planning.changes.append(
        PlannedChange(
            id="eval_config",
            what="Eval config",
            path=config_file,
            action=ChangeAction.CHANGE,
            details=[f"{ACTIVITYWATCH_KEY} becomes {word}; nothing else in eval.toml changes"],
            steps=[WriteFile(config_file, new_text, ORDINARY_FILE)],
        )
    )
    if wanted:
        subject = "Include ActivityWatch in the eval"
    else:
        subject = "Leave ActivityWatch out of the eval"
    message = (
        f"{subject}\n\nWritten by goodall activitywatch {'add' if wanted else 'remove'} for contributor "
        f"{local_settings.contributor}. Only the {ACTIVITYWATCH_KEY} line changed."
    )
    planning.changes.append(
        PlannedChange(
            id="record_repo_commit",
            what="Record repo commit",
            path=record_repo,
            action=ChangeAction.CREATE,
            details=[f"commits {EVAL_CONFIG_FILE_NAME}, and nothing else"],
            steps=[CommitFiles(record_repo, [EVAL_CONFIG_FILE_NAME], message)],
        )
    )


def text_with_choice(existing_text: str, wanted: bool) -> str | None:
    """`existing_text` with its top-level `activitywatch` line set to `wanted`, or None when that is not safe."""
    try:
        existing_table = tomllib.loads(existing_text)
    except tomllib.TOMLDecodeError:
        return None
    if ACTIVITYWATCH_KEY in existing_table:
        return replace_top_level_value(existing_text, ACTIVITYWATCH_KEY, wanted)
    lines = existing_text.splitlines(keepends=True)
    insert_at = len(lines)
    for position, line in enumerate(lines):
        if TABLE_HEADER_PATTERN.match(line):
            insert_at = position
            break
    while insert_at > 0 and lines[insert_at - 1].strip() == "":
        insert_at -= 1
    if insert_at > 0 and not lines[insert_at - 1].endswith("\n"):
        lines[insert_at - 1] += "\n"
    word = "true" if wanted else "false"
    lines.insert(insert_at, f"{ACTIVITYWATCH_KEY} = {word}\n")
    return "".join(lines)


def install_if_missing(terminal: Terminal, runner: Runner, report: ActivityWatchReport, as_json: bool) -> None:
    """Have Homebrew install ActivityWatch when it is missing; a warning, never a failure, says what to do otherwise."""
    if activitywatch_launch_agent.application_is_installed():
        return
    command = activitywatch_application.homebrew_install_command()
    if command is None:
        report.warnings.append(not_installed_warning(homebrew_found=False, problem=None))
        return
    if not as_json:
        terminal.show_paragraph(
            "ActivityWatch is not in the Applications folder, so goodall runs "
            f"`{command.as_typed}`: " + "; ".join(activitywatch_application.homebrew_install_details()) + "."
        )
    result = runner.run(command)
    if result.outcome != CommandOutcome.COMPLETED or result.exit_code != 0:
        problem = result.problem or f"it exited with {result.exit_code}"
        report.warnings.append(not_installed_warning(homebrew_found=True, problem=problem))
        report.changes.append(install_change(done=False, command=command))
        return
    if not activitywatch_launch_agent.application_is_installed():
        report.warnings.append(
            not_installed_warning(homebrew_found=True, problem="it finished, but ActivityWatch is still not there")
        )
        report.changes.append(install_change(done=False, command=command))
        return
    report.changes.append(install_change(done=True, command=command))


def start_if_not_running(runner: Runner, report: ActivityWatchReport) -> None:
    """Start ActivityWatch when nothing runs it, which is the case after `remove` and `add` again.

    Writing the LaunchAgent starts nothing, and the identifier step starts
    ActivityWatch only when it has no identifier to record yet. Nothing is
    started while ActivityWatch is missing: that is the warning already
    reported. A start that fails is a warning, as at sign-in.
    """
    if not activitywatch_launch_agent.application_is_installed():
        return
    if activitywatch_launch_agent.launcher_is_running(runner) is not False:
        return
    attempt = activitywatch_launch_agent.start_activitywatch(runner)
    if attempt.problem is not None:
        report.warnings.append(not_started_warning(attempt.problem))
        return
    report.changes.append(
        {
            "id": "activitywatch_started",
            "what": "ActivityWatch running",
            "path": str(system_places.activitywatch_program()),
            "action": "change",
            "details": ["started in this account, through goodall's LaunchAgent"],
            "done": True,
        }
    )


def install_change(done: bool, command: Command) -> dict[str, object]:
    return {
        "id": "activitywatch_application",
        "what": "ActivityWatch application",
        "path": str(system_places.activitywatch_application()),
        "action": "create",
        "details": [command.as_typed],
        "done": done,
    }


def stop_activitywatch(terminal: Terminal, runner: Runner, report: ActivityWatchReport, as_json: bool) -> bool:
    """Quit this account's ActivityWatch and delete goodall's LaunchAgent for it; False after a failure in `report`."""
    agent_file = system_places.activitywatch_agent_file()
    running = activitywatch_launch_agent.launcher_is_running(runner)
    if running is not False:
        if not as_json:
            terminal.show_paragraph("Asking ActivityWatch to quit in this account.")
        problem = activitywatch_launch_agent.quit_activitywatch(runner)
        if problem is not None:
            report.failures.append(could_not_quit_failure(problem))
            report.outcome = "stopped"
            return False
        report.changes.append(
            {
                "id": "activitywatch_stopped",
                "what": "ActivityWatch running",
                "path": str(system_places.activitywatch_program()),
                "action": "change",
                "details": ["asked to quit in this account; its data and settings are kept"],
                "done": running is True,
            }
        )
    if agent_file.exists():
        # Not loaded is fine, and so is a failure here: the file is what starts it at sign-in, and it is deleted next.
        runner.run(
            Command(
                [activitywatch_launch_agent.LAUNCHCTL, "bootout", activitywatch_launch_agent.service_target()],
                timeout_seconds=activitywatch_launch_agent.LAUNCHCTL_TIMEOUT_SECONDS,
            )
        )
        try:
            agent_file.unlink()
        except OSError as error:
            report.failures.append(could_not_delete_agent_failure(agent_file, error))
            report.outcome = "stopped"
            return False
        report.changes.append(
            {
                "id": "activitywatch_launch_agent",
                "what": "ActivityWatch LaunchAgent",
                "path": str(agent_file),
                "action": "change",
                "details": ["unloaded and deleted, so nothing starts ActivityWatch at sign-in"],
                "done": True,
            }
        )
    return True


def finish(terminal: Terminal, report: ActivityWatchReport, as_json: bool) -> int:
    """Show how the run ended, and return its exit code: 1 only when it was rejected or stopped."""
    if report.outcome == "nothing_to_change":
        for change in report.changes:
            if change["done"]:
                report.outcome = "applied"
                break
    if report.outcome == "nothing_to_change" and report.action == "add" and report.warnings:
        # Nothing changed, but not everything is finished either.
        pass
    if as_json:
        terminal.write_json(report.as_json())
    else:
        show_report(terminal, report)
    if report.outcome in ["rejected", "stopped"]:
        return exit_codes.ERROR
    return exit_codes.SUCCESS


def show_report(terminal: Terminal, report: ActivityWatchReport) -> None:
    if report.warnings:
        terminal.show_warnings(report.warnings)
    if report.failures:
        terminal.show_failures(report.failures)
    if report.outcome == "nothing_to_change":
        if report.action == "add" and report.activitywatch_is_the_persons_own:
            terminal.show_paragraph(
                "Nothing to change: this eval already includes ActivityWatch, and every earlier work block has its "
                "copy."
            )
        elif report.action == "add":
            terminal.show_paragraph("Nothing to change: this eval already includes ActivityWatch and it is set up.")
        elif report.activitywatch_is_the_persons_own:
            terminal.show_paragraph("Nothing to change: this eval does not include ActivityWatch.")
        else:
            terminal.show_paragraph("Nothing to change: this eval does not include ActivityWatch and none runs.")
    elif report.outcome == "applied":
        if report.action == "add" and report.activitywatch_is_the_persons_own:
            if report.work_blocks_filled_in > 0:
                filled_in = (
                    f"Filled in {describe_work_blocks(report.work_blocks_filled_in)} from this account's ActivityWatch."
                )
            else:
                filled_in = "No earlier work block needed filling in."
            terminal.show_paragraph(
                "Done. This eval now includes ActivityWatch, kept to work blocks: goodall copies only what "
                "ActivityWatch recorded between a work block's start and its end, and nothing from the rest of your "
                f"day. {filled_in} Goodall does not start or quit ActivityWatch in this account, so keep it running "
                "while you record. Next: run goodall doctor, which checks the whole setup."
            )
        elif report.action == "add":
            terminal.show_paragraph(
                "Done. Next: run goodall doctor, which checks the whole setup. Grant ActivityWatch's window watcher "
                "the macOS permissions it asks for, if you have not."
            )
        elif report.activitywatch_is_the_persons_own:
            terminal.show_paragraph(
                "Done. Goodall keeps the copies it made for your work blocks and copies no more. Your ActivityWatch "
                "is left as it was. Run goodall activitywatch add to include it again."
            )
        else:
            terminal.show_paragraph(
                "Done. Goodall keeps everything ActivityWatch recorded, its settings and its application, and "
                "records no more of it. Run goodall activitywatch add to include it again."
            )
    elif report.outcome == "stopped":
        terminal.show_paragraph(
            f"Stopped part way. Running goodall activitywatch {report.action} again makes only the changes "
            "still missing."
        )


# Failures and warnings. Each says what happened, why it matters and what to do next.


def not_set_up_failure(action: str) -> Failure:
    return Failure(
        kind="activitywatch_command_not_set_up",
        what_happened=f"goodall activitywatch {action} changes an eval account already set up, and this one is not.",
        why="It edits the eval config in the record repo that local settings name.",
        what_to_do_next="Run goodall onboard first, then run this command again.",
    )


def not_filled_in_warning(problem: Failure) -> Failure:
    """The warning for earlier work blocks whose copies of ActivityWatch's data could not all be taken."""
    return Failure(
        kind="activitywatch_work_blocks_not_filled_in",
        what_happened=(
            "ActivityWatch is included, but goodall could not copy what it recorded during every earlier work "
            f"block: {problem.what_happened}"
        ),
        why=(
            "The work blocks already filled in keep their copies, and the rest can be copied while ActivityWatch "
            "still holds what it recorded during them."
        ),
        what_to_do_next=f"{problem.what_to_do_next} Then run goodall activitywatch add again to fill in the rest.",
        commands_to_try=("goodall activitywatch add",),
    )


def choice_not_replaceable_failure(config_file: Path, wanted: bool) -> Failure:
    word = "true" if wanted else "false"
    return Failure(
        kind="activitywatch_choice_not_replaceable",
        what_happened=f"Goodall could not set {ACTIVITYWATCH_KEY} = {word} in {config_file}. Nothing was changed.",
        why=(
            "It edits one whole top-level line and checks the result with the eval config's own reader. This file's "
            "line is written in a way it cannot edit safely, or the result would not read back as asked."
        ),
        what_to_do_next=(
            f"Write {ACTIVITYWATCH_KEY} = {word} above the first [table] in eval.toml by hand, commit it with git "
            "in the record repo, then run the same goodall activitywatch command again."
        ),
    )


def not_installed_warning(homebrew_found: bool, problem: str | None) -> Failure:
    if homebrew_found:
        what_happened = f"ActivityWatch was not installed: Homebrew could not do it ({problem})."
        why = (
            "A common cause is a Homebrew that another account on this Mac installed and owns, or an eval account "
            "that may not write to the Applications folder."
        )
    else:
        what_happened = "ActivityWatch is not in the Applications folder, and Homebrew is not on this Mac."
        why = "Goodall installs ActivityWatch only through Homebrew, which checks what it downloads."
    return Failure(
        kind="activitywatch_not_installed",
        what_happened=(
            f"{what_happened} The eval now includes ActivityWatch, and goodall has not set it up yet, so nothing of "
            "it records."
        ),
        why=why,
        what_to_do_next=(
            f"Install ActivityWatch {system_places.ACTIVITYWATCH_TESTED_VERSION} into the Applications folder (an "
            f"administrator can: download it from {system_places.ACTIVITYWATCH_DOWNLOADS_ADDRESS}), then run "
            "goodall activitywatch add again to finish."
        ),
    )


def not_started_warning(problem: str) -> Failure:
    return Failure(
        kind="activitywatch_not_started",
        what_happened=f"ActivityWatch is included in the eval but goodall could not start it: {problem}.",
        why="Nothing of it records until it runs. It starts by itself at the next sign-in.",
        what_to_do_next="Open ActivityWatch from the Applications folder, then run goodall doctor to check it.",
    )


def could_not_quit_failure(problem: str) -> Failure:
    return Failure(
        kind="activitywatch_could_not_quit",
        what_happened=f"ActivityWatch could not be asked to quit: {problem}. Nothing else was changed.",
        why="Goodall changes the eval config last, so that the config never says ActivityWatch is gone while it runs.",
        what_to_do_next=(
            "Quit ActivityWatch yourself from its menu bar icon, then run goodall activitywatch remove again."
        ),
    )


def could_not_delete_agent_failure(agent_file: Path, error: OSError) -> Failure:
    return Failure(
        kind="activitywatch_agent_not_deleted",
        what_happened=f"Goodall could not delete its LaunchAgent for ActivityWatch at {agent_file}: {error.strerror}.",
        why="Left in place, it would start ActivityWatch again at the next sign-in.",
        what_to_do_next="Delete that file yourself, then run goodall activitywatch remove again.",
    )
