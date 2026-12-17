"""`goodall onboard`: set up this macOS user account for an eval from an answers file.

`goodall onboard --answers <file>` is the unattended path (ADR 0012): the
answers file is read and checked (goodall.setup.answers_file), every change it
calls for is worked out and shown, and only then are those changes made.
Plain `goodall onboard` opens the setup page instead (goodall.surfaces.setup_page),
which hands the answers file the page saved to
`onboarding_report_from_answers`, the function `--answers` uses too, so both
paths write the same files the same way. docs/setup/answers-file.md documents the
format and what each run does; docs/setup/setup-by-hand.md is the checklist
that runs it on a real Mac and checks what it made.

What it writes, in this order (each is one `PlannedChange`):

1. The record repo: a new folder made into a git repository with no
   remote, for a new eval. Goodall never adds a remote and never pushes
   (ADR 0023).
2. The eval config, `eval.toml`, for a new eval. For an existing eval the
   eval.toml already in the record repo is left exactly as it is, except that
   answers with an `[existing_eval]` workstream list (what `goodall settings`
   saves) add the new names to its workstreams line.
3. The construct file, `CONSTRUCT.md`, when the answers give a construct.
4. A commit of those two files, and only those; for an existing eval, a
   commit of eval.toml alone when a workstream was added. When git has no
   name or email for a new record repo, the record repo's own git settings
   get the missing ones first (`plan_record_repo_identity`).
5. The log directory, readable by this account only, whose name should end
   in `.noindex` (ADR 0019).
6. The env file, `.env` beside local settings, readable by this account
   only (Q33), holding only secret references (ADR 0010).
7. Local settings, `local-settings.toml`.
8. The Claude Code hooks, in Claude Code's user settings, merged with
   whatever else is there. Each hook command fails open: it does nothing
   when goodall is missing or broken, or while the hooks-off file exists
   (goodall.capture.hook_commands, goodall-kbl1). A hooks-off file already
   there is left alone, with a warning (goodall-wpiq): it is a person's
   switch, and removing it is theirs to choose.
9. The Antigravity hooks, goodall's entry in Antigravity's hooks file
   (`~/.gemini/config/hooks.json`), beside every other entry there.
10. In every account mode, a LaunchAgent in this account that runs
    `goodall update --check` once a day (goodall-oxkk.5,
    goodall.setup.system_places), with the goodall the hooks run. The plan
    shows its details only with `--plan`: the owner chose no announcement
    of the daily check, beyond the line in the docs' privacy section.
11. For an eval that includes ActivityWatch, in dedicated account mode
    only (in a mixed account the ActivityWatch is the person's own, and
    `goodall activitywatch add` includes it without changing it): a port
    of its own in ActivityWatch's two settings files; then a
    LaunchAgent in this account that starts ActivityWatch at sign-in and
    again after a crash (goodall.capture.activitywatch_launch_agent); then its port
    and identifier in local settings, found by asking it, and starting it
    first through that LaunchAgent if nothing answers
    (goodall.setup.activitywatch_setup, ADR 0016).

Local settings come late and the hooks last on purpose: until local
settings exist, goodall does not treat the account as set up, and once the
hooks are in, an eval account refuses prompts until a work block starts.
ActivityWatch comes after everything else because it is the one step that
can only warn: when ActivityWatch is not installed or does not answer in
time, onboarding still succeeds, with a warning that says what to do, and
the rest of the account is already set up.

How confirmation works without a question: the terminal never asks
(ADR 0012), so supplying the answers file is the confirmation. The whole
plan is printed before anything changes, and `--plan` prints the same plan
and changes nothing, so a person or a script can look first.

Safe to run again, and what that means for each kind of file:

- A file that is not there is written whole, by goodall's own TOML writer
  (goodall.setup.toml_writer).
- A file that already says what the answers say is left untouched, and the
  plan says "unchanged".
- Local settings and the env file are goodall's own files in this account,
  but a person may have edited them. A setting that differs has its one
  line replaced; a setting that is missing is appended in a block marked as
  added by goodall onboard; every other line, comments included, stays as
  it was. The plan names each setting it changes.
- `eval.toml` and `CONSTRUCT.md` are committed records a person may have
  edited on purpose, so goodall never rewrites one that exists. If one
  differs from the answers, the plan says so, as a warning, and leaves it.
- Claude Code's settings file is JSON, which has no comments. Goodall reads
  it, adds or replaces only its own hook commands, and writes it back with
  every other setting kept; the plan says which hooks it adds or replaces.
- Antigravity's hooks file is JSON too, a table of named entries. Goodall
  owns the entry named `goodall` and replaces it whole, so an entry a
  person turned off with "enabled": false is turned on again; every other
  entry is kept as it was.
- ActivityWatch's settings files are ActivityWatch's. Goodall adds one
  `port` line to each and changes nothing else; a file that already sets
  another port is left alone, with a warning. Its identifier is asked for
  only while local settings lack it, so a second run asks nothing.
- The LaunchAgent for ActivityWatch is goodall's own file, written whole
  when it differs. Writing it starts nothing: launchd loads it at the next
  sign-in, or when goodall next has to start ActivityWatch, so a changed
  one never stops the ActivityWatch that is recording. ActivityWatch's own
  start-at-login LaunchAgent is never touched; the plan warns about it.
- The update check's LaunchAgent is goodall's own file too, written whole
  when it differs, and loaded by launchd at the next sign-in.

Every file goodall would write is first read back through that file's own
reader (goodall.core.local_settings, goodall.core.eval_config), so onboarding can never
write a file that `goodall status` or `goodall doctor` would refuse.

With `[eval_account] create = true`, in an account other than the one it
names, this module hands the answers to goodall.setup.administrator_install,
which creates the eval account and stages its first sign-in setup instead
of setting up this account (ADR 0022).

Not done here, on purpose: installing ActivityWatch and granting the macOS
permissions its window watcher needs, which stay by hand; and the shared env
file, because what it should hold is not decided.
"""

import copy
import json
import os
import shlex
import stat
import tomllib
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from pathlib import Path

from goodall.capture import activitywatch_launch_agent
from goodall.capture.activitywatch_running import WAIT_SECONDS
from goodall.capture.activitywatch_server import INFO_PATH
from goodall.capture.antigravity_hook import HOOKS_ENTRY_NAME, antigravity_hooks_file, goodall_hooks_entry
from goodall.capture.claude_telemetry_settings import (
    FIXED_TELEMETRY_PORT,
    telemetry_environment,
    variables_not_set_for_goodall,
)
from goodall.capture.hook import KNOWN_EVENTS
from goodall.capture.hook_commands import (
    CLAUDE_CODE_TIMEOUT_SECONDS,
    claude_code_hook_command,
    hooks_are_off,
    hooks_off_file_as_written,
)
from goodall.capture.record_repo import COMMIT_TIMEOUT_SECONDS, IDENTITY_SETTINGS, run_git
from goodall.core import exit_codes
from goodall.core.eval_config import (
    EVAL_CONFIG_FILE_NAME,
    EvalConfig,
    activitywatch_is_the_persons_own,
    activitywatch_is_used,
    check_eval_config_table,
    contributor_not_in_roster_failure,
    find_this_contributor,
    main_workstream_is_known,
    main_workstream_unknown_failure,
    read_eval_config,
)
from goodall.core.eval_config import (
    SUPPORTED_SCHEMA_VERSION as EVAL_CONFIG_SCHEMA_VERSION,
)
from goodall.core.local_settings import (
    LocalSettings,
    LocalSettingsLocation,
    RelativeConfigDirectoryError,
    check_settings_table,
    expand_home_folder,
    find_local_settings_location,
    relative_config_directory_failure,
)
from goodall.core.runner import Runner
from goodall.core.terminal import Failure, Terminal
from goodall.setup import activitywatch_setup, administrator_install, system_places
from goodall.setup.activitywatch_setup import PortSetting, PortSettingState
from goodall.setup.answers_file import NEW_EVAL, Answers, NewEval, read_answers_file
from goodall.setup.antigravity_checks import read_antigravity_hooks
from goodall.setup.claude_code_checks import (
    claude_user_settings_file,
    is_full_path,
    read_claude_settings,
    read_goodall_hook_command,
)
from goodall.setup.env_files import EnvEntry, EnvFileNotRead, read_env_file, variable_as_shown
from goodall.setup.secrets_checks import ENV_FILE_NAME, OTHER_ACCOUNTS_PERMISSION_BITS
from goodall.setup.toml_writer import (
    TomlDocument,
    TomlValue,
    append_marked_block,
    remove_top_level_line,
    render_toml,
    replace_top_level_line,
    replace_top_level_value,
)

# The construct file's name at the top of the record repo.
CONSTRUCT_FILE_NAME = "CONSTRUCT.md"

# The end of a log directory's name that keeps Spotlight out (ADR 0019).
SPOTLIGHT_EXCLUDED_ENDING = ".noindex"

# Permissions: folders and files only this account may open, and the usual
# permissions for files anyone on the Mac may read, which the record repo's
# files are, like any repository's. A LaunchAgent must have the usual ones:
# launchd refuses one that the group or other accounts can change.
PRIVATE_FOLDER = 0o700
PRIVATE_FILE = 0o600
ORDINARY_FOLDER = 0o755
ORDINARY_FILE = 0o644

# Claude Code's matcher meaning "every tool", which PostToolUse needs.
EVERY_TOOL_MATCHER = "*"

# The program the hooks run, found on the PATH when the answers do not name one.
GOODALL_PROGRAM_NAME = "goodall"

# The domain of the placeholder address on record repo commits when git has
# no email (plan_record_repo_identity). `.invalid` is reserved for names
# that can never exist (RFC 2606), so the address reaches nobody.
PLACEHOLDER_EMAIL_DOMAIN = "goodall.invalid"


class ChangeAction(StrEnum):
    """What one planned change does. The values are what `--json` shows."""

    CREATE = "create"
    CHANGE = "change"
    UNCHANGED = "unchanged"


# The steps a planned change is made of. Each is a small record, so the plan
# holds exactly what will be written, and applying writes only that.


@dataclass(frozen=True)
class MakeFolder:
    """Make `path`, and any missing folder above it, unless it already exists; set `mode` on `path` itself."""

    path: Path
    mode: int


@dataclass(frozen=True)
class MakeGitRepository:
    """Run `git init` in `folder`."""

    folder: Path


@dataclass(frozen=True)
class WriteFile:
    """Write `text` to `path` with permissions `mode`, replacing the file in one step."""

    path: Path
    text: str
    mode: int


@dataclass(frozen=True)
class SetPermissions:
    """Set the permissions of `path` to `mode`."""

    path: Path
    mode: int


@dataclass(frozen=True)
class CommitFiles:
    """Stage and commit `relative_paths`, and only them, in the record repo."""

    record_repo: Path
    relative_paths: list[str]
    message: str


@dataclass(frozen=True)
class SetGitSetting:
    """Set one of the record repo's own git settings (`git config --local`), never a global one."""

    record_repo: Path
    setting: str
    value: str


@dataclass(frozen=True)
class RecordActivityWatchIdentifier:
    """Ask ActivityWatch on `port` for its identifier, then record the port and identifier in local settings.

    ActivityWatch is opened first if nothing answers. The one step whose
    problems are warnings, not failures: what it found is
    goodall.setup.activitywatch_setup's to judge. `recorded_device_id` is the
    identifier local settings already hold or the answers give, which a
    different answer never replaces. `now` dates the block of lines it adds.
    """

    port: int
    settings_file: Path
    own_device_id_file: Path
    recorded_device_id: str | None
    now: datetime


Step = (
    MakeFolder
    | MakeGitRepository
    | WriteFile
    | SetPermissions
    | CommitFiles
    | SetGitSetting
    | RecordActivityWatchIdentifier
)


@dataclass(frozen=True)
class PlannedChange:
    """One thing onboarding would set up, and how.

    - `id` is stable, such as "local_settings", for agents; `what` names it
      for a person, such as "Local settings".
    - `details` are short sentences saying what exactly changes, such as
      "main_workstream changes to engineering". They never hold a secret
      reference: env file lines are named by their variable only.
    - `steps` are what applying it does; an unchanged item has none.
    """

    id: str
    what: str
    path: Path
    action: ChangeAction
    details: list[str] = field(default_factory=list)
    steps: list[Step] = field(default_factory=list)

    def as_json(self, done: bool) -> dict[str, object]:
        """This change as `--json` shows it; `done` says whether this run made it."""
        return {
            "id": self.id,
            "what": self.what,
            "path": str(self.path),
            "action": str(self.action),
            "details": list(self.details),
            "done": done,
        }


@dataclass(frozen=True)
class OnboardingPlan:
    """Every change the answers call for, in the order they are made, and what to warn about."""

    answers: Answers
    changes: list[PlannedChange]
    warnings: list[Failure]

    @property
    def changes_to_make(self) -> list[PlannedChange]:
        """The changes that are not already true."""
        to_make = []
        for change in self.changes:
            if change.action != ChangeAction.UNCHANGED:
                to_make.append(change)
        return to_make


@dataclass(frozen=True)
class OnboardingReport:
    """What one run of goodall onboard came to, rendered once as text or as JSON.

    `outcome` is one of: "applied" (changes made), "nothing_to_change",
    "planned" (`--plan`: shown, not made), "rejected" (the answers or the
    machine stopped it before anything changed) and "stopped" (a change
    failed part way; what was done is marked).
    """

    answers_file: Path | None
    plan_only: bool
    outcome: str
    plan: OnboardingPlan | None = None
    done_ids: list[str] = field(default_factory=list)
    failures: list[Failure] = field(default_factory=list)
    # Warnings that arose while the changes were made, after the plan was
    # shown: only ActivityWatch's step makes any.
    warnings_while_applying: list[Failure] = field(default_factory=list)

    def as_json(self) -> dict[str, object]:
        """The stable `--json` document."""
        changes = []
        warnings = []
        if self.plan is not None:
            for change in self.plan.changes:
                changes.append(change.as_json(change.id in self.done_ids))
            for warning in self.plan.warnings:
                warnings.append(warning.as_json())
        for warning in self.warnings_while_applying:
            warnings.append(warning.as_json())
        failures = []
        for failure in self.failures:
            failures.append(failure.as_json())
        answers_file = None
        if self.answers_file is not None:
            answers_file = str(self.answers_file)
        return {
            "answers_file": answers_file,
            "plan_only": self.plan_only,
            "outcome": self.outcome,
            "changes": changes,
            "warnings": warnings,
            "failures": failures,
        }


def run_onboard(
    terminal: Terminal,
    runner: Runner,
    clock: Callable[[], datetime],
    answers_file: Path,
    plan_only: bool,
    as_json: bool,
) -> int:
    """`goodall onboard --answers <file>`, as cli.main calls it. Without --answers, goodall.surfaces.setup_page runs."""
    return onboard_from_answers_file(terminal, runner, clock, answers_file, plan_only=plan_only, as_json=as_json)


def onboard_from_answers_file(
    terminal: Terminal,
    runner: Runner,
    clock: Callable[[], datetime],
    answers_file: Path,
    *,
    plan_only: bool = False,
    as_json: bool = False,
    expected_one_time_code: str | None = None,
) -> int:
    """Read an answers file, show the plan, and make the changes unless `plan_only`; return the exit code.

    The one way in for both setup paths. `goodall onboard --answers` passes
    no `expected_one_time_code`; the setup page's waiting command passes the
    code it wrote into the page, so only the file that page saved is used.
    """
    reading = read_answers_file(answers_file, expected_one_time_code)
    if isinstance(reading, list):
        report = OnboardingReport(answers_file=answers_file, plan_only=plan_only, outcome="rejected", failures=reading)
        show_report(terminal, report, as_json)
        return exit_codes.ERROR
    return onboard_from_answers(terminal, runner, clock, reading, plan_only=plan_only, as_json=as_json)


def onboard_from_answers(
    terminal: Terminal,
    runner: Runner,
    clock: Callable[[], datetime],
    answers: Answers,
    *,
    plan_only: bool = False,
    as_json: bool = False,
) -> int:
    """Show the plan for answers already read and checked, and make the changes unless `plan_only`.

    Answers that ask for an eval account to be created, used in any other
    account, go to the administrator install instead (ADR 0022), which
    sets up nothing in this account.
    """
    if administrator_install.applies_to(answers):
        return administrator_install.run_administrator_install(
            terminal, runner, answers, plan_only=plan_only, as_json=as_json
        )
    report = onboarding_report_from_answers(terminal, runner, clock, answers, plan_only=plan_only, as_json=as_json)
    return report_exit_code(report)


def onboarding_report_from_answers(
    terminal: Terminal,
    runner: Runner,
    clock: Callable[[], datetime],
    answers: Answers,
    *,
    plan_only: bool = False,
    as_json: bool = False,
) -> OnboardingReport:
    """Set up this account from `answers`, as `onboard_from_answers` does, and return the report.

    Unlike `onboard_from_answers`, this never hands answers to the
    administrator install; a caller that may be given `[eval_account]
    create = true` checks `administrator_install.applies_to` first, as
    goodall.surfaces.setup_page does.

    The setup page's waiting command needs the outcome, not only the exit
    code: answers the machine refused ("rejected") can be corrected on the
    page that is still open, so it keeps waiting, while a change that failed
    part way ("stopped") ends the run.
    """
    planning = plan_onboarding(answers, runner, clock())
    if isinstance(planning, list):
        report = OnboardingReport(
            answers_file=answers.answers_file, plan_only=plan_only, outcome="rejected", failures=planning
        )
        show_report(terminal, report, as_json)
        return report
    plan = planning
    return show_and_make_plan(terminal, runner, plan, plan_only=plan_only, as_json=as_json)


def activitywatch_report(
    terminal: Terminal,
    runner: Runner,
    clock: Callable[[], datetime],
    answers: Answers,
    local_settings: LocalSettings,
) -> OnboardingReport:
    """Plan and make ActivityWatch's changes alone, in an account onboarding has already set up.

    goodall.setup.sign_in calls this at a later sign-in when the first one could
    not finish ActivityWatch's setup, for example because ActivityWatch was
    not installed yet. Only this part runs again, not the whole of
    onboarding: the staged answers can be older than the account's own
    files (Settings… may have added a workstream since), and running them
    again in full could undo that. `local_settings` are the account's as
    they are now; `answers` are the staged ones, which the plan names.
    """
    planning = Planning(answers=answers, runner=runner, now=clock())
    plan_activitywatch(planning, local_settings)
    plan = OnboardingPlan(answers=answers, changes=planning.changes, warnings=planning.warnings)
    return show_and_make_plan(terminal, runner, plan, plan_only=False, as_json=False)


def show_and_make_plan(
    terminal: Terminal, runner: Runner, plan: OnboardingPlan, *, plan_only: bool, as_json: bool
) -> OnboardingReport:
    """Show `plan`, make its changes unless `plan_only`, and show and return how that ended."""
    answers_file = plan.answers.answers_file
    if not as_json:
        show_plan(terminal, plan, plan_only=plan_only)
    if plan_only:
        report = OnboardingReport(answers_file=answers_file, plan_only=True, outcome="planned", plan=plan)
        show_report(terminal, report, as_json)
        return report
    if not plan.changes_to_make:
        report = OnboardingReport(answers_file=answers_file, plan_only=False, outcome="nothing_to_change", plan=plan)
        show_report(terminal, report, as_json)
        return report

    applied = apply_plan(plan, runner)
    if applied.failure is not None:
        report = OnboardingReport(
            answers_file=answers_file,
            plan_only=False,
            outcome="stopped",
            plan=plan,
            done_ids=applied.done_ids,
            failures=[applied.failure],
            warnings_while_applying=applied.warnings,
        )
        show_report(terminal, report, as_json)
        return report
    report = OnboardingReport(
        answers_file=answers_file,
        plan_only=False,
        outcome="applied",
        plan=plan,
        done_ids=applied.done_ids,
        warnings_while_applying=applied.warnings,
    )
    show_report(terminal, report, as_json)
    return report


def report_exit_code(report: OnboardingReport | administrator_install.InstallReport) -> int:
    """0 when what was asked is done (or was only planned), 1 when it was refused or stopped part way."""
    if report.outcome in ["rejected", "stopped"]:
        return exit_codes.ERROR
    return exit_codes.SUCCESS


# Planning: work out every change, touching nothing. Each `plan_...`
# function adds to `changes`, `warnings` and `failures` and changes no file;
# the only programs run are git's read-only questions.


@dataclass
class Planning:
    """What planning has found so far. Mutable on purpose: each step adds to it."""

    answers: Answers
    runner: Runner
    now: datetime
    changes: list[PlannedChange] = field(default_factory=list)
    warnings: list[Failure] = field(default_factory=list)
    failures: list[Failure] = field(default_factory=list)
    # Files in the record repo that already say something other than the
    # answers, which goodall leaves alone and so must not commit either.
    files_left_as_they_are: list[Path] = field(default_factory=list)


def plan_onboarding(answers: Answers, runner: Runner, now: datetime) -> OnboardingPlan | list[Failure]:
    """Every change `answers` call for, or the failures that stop onboarding before it changes anything."""
    try:
        location = find_local_settings_location()
    except RelativeConfigDirectoryError:
        return [relative_config_directory_failure()]

    planning = Planning(answers=answers, runner=runner, now=now)
    record_repo_is_git_repository = plan_record_repo(planning)
    eval_config = plan_eval_config(planning, location)
    if answers.new_eval is not None:
        plan_construct(planning, answers.new_eval)
        plan_record_repo_commit(planning, answers.new_eval, record_repo_is_git_repository)
    plan_log_directory(planning)
    plan_env_file(planning, location)
    local_settings = plan_local_settings(planning, location)
    if local_settings is not None and eval_config is not None:
        check_settings_against_eval(planning, local_settings, eval_config)
    plan_claude_code_hooks(planning)
    plan_antigravity_hooks(planning)
    plan_update_check_agent(planning)
    if (
        local_settings is not None
        and eval_config is not None
        and activitywatch_is_set_up_by_goodall(local_settings, eval_config)
    ):
        plan_activitywatch(planning, local_settings)

    if planning.failures:
        return planning.failures
    return OnboardingPlan(answers=answers, changes=planning.changes, warnings=planning.warnings)


def plan_record_repo(planning: Planning) -> bool:
    """Plan the record repo folder; return whether it is already a git repository of its own."""
    answers = planning.answers
    folder = answers.record_repo.path
    is_new_eval = answers.eval_choice == NEW_EVAL
    folder_state = describe_path(folder)
    if folder_state == "missing":
        if not is_new_eval:
            planning.failures.append(existing_record_repo_missing_failure(answers))
            return False
        planning.changes.append(
            PlannedChange(
                id="record_repo",
                what="Record repo",
                path=folder,
                action=ChangeAction.CREATE,
                details=["a new git repository with no remote; goodall commits to it and never pushes"],
                steps=[MakeFolder(folder, 0o755), MakeGitRepository(folder)],
            )
        )
        return False
    if folder_state != "folder":
        planning.failures.append(record_repo_not_a_folder_failure(answers, folder_state))
        return False

    if is_git_repository_of_its_own(planning.runner, folder):
        planning.changes.append(
            PlannedChange(id="record_repo", what="Record repo", path=folder, action=ChangeAction.UNCHANGED)
        )
        return True
    if not is_new_eval:
        planning.failures.append(existing_record_repo_not_git_failure(answers))
        return False
    if folder_is_empty(folder):
        planning.changes.append(
            PlannedChange(
                id="record_repo",
                what="Record repo",
                path=folder,
                action=ChangeAction.CREATE,
                details=["the empty folder becomes a git repository with no remote"],
                steps=[MakeGitRepository(folder)],
            )
        )
        return False
    planning.failures.append(record_repo_folder_not_empty_failure(answers))
    return False


def plan_eval_config(planning: Planning, location: LocalSettingsLocation) -> EvalConfig | None:
    """Plan eval.toml; return the eval config this account will belong to, once onboarding is done.

    For an existing eval eval.toml is read, and written only to add
    workstreams, when the answers carry a workstream list (plan_workstream_additions).
    """
    answers = planning.answers
    config_file = answers.record_repo.path / EVAL_CONFIG_FILE_NAME
    if answers.new_eval is None:
        # An existing eval: its eval.toml is read, never written.
        reading = read_eval_config(answers.record_repo.path, location.settings_file)
        if isinstance(reading, list):
            planning.failures.extend(reading)
            return None
        if answers.existing_workstreams is None:
            planning.changes.append(
                PlannedChange(id="eval_config", what="Eval config", path=config_file, action=ChangeAction.UNCHANGED)
            )
            return reading
        return plan_workstream_additions(planning, reading, config_file, answers.existing_workstreams)

    wanted_text = render_toml(eval_config_document(answers, answers.new_eval))
    wanted_table = tomllib.loads(wanted_text)
    # The safety net the module docstring describes: what goodall writes
    # must pass the eval config's own reader.
    wanted_config = check_eval_config_table(config_file, wanted_table)
    if isinstance(wanted_config, list):
        planning.failures.extend(wanted_config)
        return None

    existing_text = read_text_if_present(config_file)
    if existing_text is None:
        planning.changes.append(
            PlannedChange(
                id="eval_config",
                what="Eval config",
                path=config_file,
                action=ChangeAction.CREATE,
                details=[f"eval {answers.new_eval.name}, with you as its one contributor"],
                steps=[WriteFile(config_file, wanted_text, ORDINARY_FILE)],
            )
        )
        return wanted_config

    planning.changes.append(
        PlannedChange(id="eval_config", what="Eval config", path=config_file, action=ChangeAction.UNCHANGED)
    )
    try:
        existing_table = tomllib.loads(existing_text)
    except tomllib.TOMLDecodeError:
        existing_table = {}
    if existing_table != wanted_table:
        planning.files_left_as_they_are.append(config_file)
        planning.warnings.append(
            record_repo_file_differs_warning(config_file, differing_keys(existing_table, wanted_table))
        )
    # The eval this account belongs to is the one in the file, whatever the
    # answers said, so the cross-checks run against it.
    reading = read_eval_config(answers.record_repo.path, location.settings_file)
    if isinstance(reading, list):
        planning.failures.extend(reading)
        return None
    return reading


def plan_workstream_additions(
    planning: Planning, eval_config: EvalConfig, config_file: Path, wanted_workstreams: list[str]
) -> EvalConfig | None:
    """Plan adding workstreams to an existing eval's eval.toml; return the eval config as it will be, or None.

    The one thing goodall changes in an eval.toml it did not write (the rule
    is in docs/surfaces/setup-page.md, "Settings"):

    - Only the `workstreams` line changes, and only by names added at its
      end. Every other line, comment and blank line stays as written.
    - Names are never removed or reordered. Work blocks already recorded
      name their workstream, and the eval config is published with the
      record; a workstream that vanished from it would leave records naming
      something the config does not.
    - The change is committed on its own, so a person's other uncommitted
      edits to eval.toml are never swept in: if eval.toml has any, goodall
      refuses and says to commit or discard them first.
    """
    answers = planning.answers
    record_repo = answers.record_repo.path
    current = list(eval_config.workstreams)
    dropped = [name for name in current if name not in wanted_workstreams]
    if dropped:
        planning.failures.append(workstream_removal_refused_failure(config_file, dropped))
        return None
    added = [name for name in wanted_workstreams if name not in current]
    if not added:
        planning.changes.append(
            PlannedChange(id="eval_config", what="Eval config", path=config_file, action=ChangeAction.UNCHANGED)
        )
        return eval_config

    status = run_git(planning.runner, record_repo, ["status", "--porcelain", "--", EVAL_CONFIG_FILE_NAME])
    if not status.succeeded or status.standard_output.strip() != "":
        planning.failures.append(eval_config_not_committed_failure(config_file))
        return None
    if not git_identity_is_set(planning.runner, record_repo):
        planning.failures.append(git_identity_missing_failure(record_repo))
        return None
    existing_text = read_text_if_present(config_file)
    new_text = None
    if existing_text is not None:
        new_text = replace_top_level_value(existing_text, "workstreams", current + added)
    if new_text is None:
        planning.failures.append(workstreams_line_not_replaceable_failure(config_file, added))
        return None
    # The safety net again: what goodall writes must pass the eval config's own reader.
    checked = check_eval_config_table(config_file, tomllib.loads(new_text))
    if isinstance(checked, list):
        planning.failures.extend(checked)
        return None

    planning.changes.append(
        PlannedChange(
            id="eval_config",
            what="Eval config",
            path=config_file,
            action=ChangeAction.CHANGE,
            details=[f"workstreams gain {', '.join(added)}; nothing else in eval.toml changes"],
            steps=[WriteFile(config_file, new_text, ORDINARY_FILE)],
        )
    )
    message = (
        f"Add workstream {', '.join(added)} to the eval config\n\n"
        f"Written by goodall for contributor {answers.contributor_id}. Only the workstreams line changed."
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
    return checked


def eval_config_document(answers: Answers, new_eval: NewEval) -> TomlDocument:
    """The eval.toml a new eval starts with: these answers, and this contributor as the whole roster."""
    top_level: dict[str, TomlValue] = {
        "schema_version": EVAL_CONFIG_SCHEMA_VERSION,
        "name": new_eval.name,
        "description": new_eval.description,
        "workstreams": new_eval.workstreams,
        "activitywatch": new_eval.activitywatch,
    }
    display_name = answers.display_name or answers.contributor_id
    contributors: list[dict[str, TomlValue]] = [{"id": answers.contributor_id, "display_name": display_name}]
    scope: list[dict[str, TomlValue]] = []
    for scope_entry in new_eval.scope:
        scope.append({"repository": scope_entry.repository, "paths": scope_entry.paths})
    arrays_of_tables = {"contributors": contributors}
    # An eval that named no repository gets no [[scope]] at all, not an empty one.
    if scope:
        arrays_of_tables["scope"] = scope
    return TomlDocument(
        top_level=top_level,
        arrays_of_tables=arrays_of_tables,
        comment_lines=[
            "The eval config: what is true for every contributor to this eval (ADR 0009).",
            "Written by goodall onboard. It may be published as it stands, so it holds no email address or secret.",
        ],
    )


def plan_construct(planning: Planning, new_eval: NewEval) -> None:
    """Plan CONSTRUCT.md, when the answers give a construct."""
    if new_eval.construct is None:
        return
    construct_file = planning.answers.record_repo.path / CONSTRUCT_FILE_NAME
    wanted_text = construct_text(new_eval)
    existing_text = read_text_if_present(construct_file)
    if existing_text is None:
        planning.changes.append(
            PlannedChange(
                id="construct",
                what="Construct",
                path=construct_file,
                action=ChangeAction.CREATE,
                details=["the question this eval sets out to measure"],
                steps=[WriteFile(construct_file, wanted_text, ORDINARY_FILE)],
            )
        )
        return
    planning.changes.append(
        PlannedChange(id="construct", what="Construct", path=construct_file, action=ChangeAction.UNCHANGED)
    )
    if existing_text != wanted_text:
        planning.files_left_as_they_are.append(construct_file)
        planning.warnings.append(record_repo_file_differs_warning(construct_file, []))


def construct_text(new_eval: NewEval) -> str:
    """What CONSTRUCT.md holds: a heading naming the eval, then the construct as the answers wrote it."""
    assert new_eval.construct is not None
    return f"# The construct of {new_eval.name}\n\n{new_eval.construct.strip()}\n"


def plan_record_repo_commit(planning: Planning, new_eval: NewEval, record_repo_is_git_repository: bool) -> None:
    """Plan the commit of eval.toml and CONSTRUCT.md: those this run writes, and those left uncommitted before.

    A file left uncommitted by an earlier run that stopped part way is
    committed now, but only when it says exactly what the answers say, so a
    person's own uncommitted edit is never swept into goodall's commit.
    """
    record_repo = planning.answers.record_repo.path
    file_names = [EVAL_CONFIG_FILE_NAME]
    if new_eval.construct is not None:
        file_names.append(CONSTRUCT_FILE_NAME)
    to_commit = []
    for file_name in file_names:
        path = record_repo / file_name
        created_now = False
        for change in planning.changes:
            if change.path == path and change.action == ChangeAction.CREATE:
                created_now = True
        if created_now:
            to_commit.append(file_name)
            continue
        if not record_repo_is_git_repository or path in planning.files_left_as_they_are:
            continue
        status = run_git(planning.runner, record_repo, ["status", "--porcelain", "--", file_name])
        if status.succeeded and status.standard_output.strip() != "":
            to_commit.append(file_name)

    if not to_commit:
        planning.changes.append(
            PlannedChange(
                id="record_repo_commit", what="Record repo commit", path=record_repo, action=ChangeAction.UNCHANGED
            )
        )
        return
    if not plan_record_repo_identity(planning, record_repo_is_git_repository):
        return
    message = (
        f"Start the record repo for eval {new_eval.name}\n\n"
        f"Written by goodall onboard for contributor {planning.answers.contributor_id}."
    )
    planning.changes.append(
        PlannedChange(
            id="record_repo_commit",
            what="Record repo commit",
            path=record_repo,
            action=ChangeAction.CREATE,
            details=[f"commits {' and '.join(to_commit)}, and nothing else"],
            steps=[CommitFiles(record_repo, to_commit, message)],
        )
    )


def plan_record_repo_identity(planning: Planning, record_repo_is_git_repository: bool) -> bool:
    """Make sure git has a name and email for the record repo's first commit; False when it cannot.

    A new eval account has no git identity, and goodall never asks for an
    email address. So when git has no `user.name` or `user.email` for the
    record repo, goodall sets the missing ones in that repository's own
    settings: the contributor's display name, and a placeholder address
    built from the contributor id that reaches nobody (PLACEHOLDER_EMAIL_DOMAIN).
    The record repo is local and never pushed (ADR 0023), so this only labels
    its local history. Only a missing setting is set, so an identity git
    already has, even half of one, is never overridden, and global git
    settings are never touched.

    Only a record repo this run makes, or one with no commits yet (a first
    setup that stopped part way), gets one: a repository with history is
    someone's, and its identity is theirs to give.
    """
    answers = planning.answers
    record_repo = answers.record_repo.path
    missing = missing_identity_settings(planning.runner, record_repo)
    if not missing:
        return True
    if record_repo_is_git_repository and has_commits(planning.runner, record_repo):
        planning.failures.append(git_identity_missing_failure(record_repo))
        return False
    values = {
        "user.name": answers.display_name or answers.contributor_id,
        "user.email": placeholder_email(answers.contributor_id),
    }
    settings_said = []
    steps: list[Step] = []
    for setting in missing:
        settings_said.append(f'{setting} "{values[setting]}"')
        steps.append(SetGitSetting(record_repo, setting, values[setting]))
    planning.changes.append(
        PlannedChange(
            id="record_repo_identity",
            what="Record repo git identity",
            path=record_repo / ".git" / "config",
            action=ChangeAction.CREATE,
            details=[
                f"git has no {' or '.join(missing)} for the record repo, so goodall sets the repository's own "
                + " and ".join(settings_said),
                f"{PLACEHOLDER_EMAIL_DOMAIN} is a name that reaches nobody",
                "only this repository's settings change, not your global git settings",
                "the record repo is never pushed, so this only labels its local history",
            ],
            steps=steps,
        )
    )
    return True


def placeholder_email(contributor_id: str) -> str:
    """The address on record repo commits when git has none: the contributor id at a domain that reaches nobody."""
    return f"{contributor_id}@{PLACEHOLDER_EMAIL_DOMAIN}"


def plan_log_directory(planning: Planning) -> None:
    """Plan the log directory: made readable by this account only, if it is not there yet."""
    log_directory = planning.answers.log_directory.path
    if not log_directory.name.endswith(SPOTLIGHT_EXCLUDED_ENDING):
        planning.warnings.append(log_directory_indexed_warning(planning.answers))
    folder_state = describe_path(log_directory)
    if folder_state == "missing":
        planning.changes.append(
            PlannedChange(
                id="log_directory",
                what="Log directory",
                path=log_directory,
                action=ChangeAction.CREATE,
                details=["a folder only this macOS user account can open"],
                steps=[MakeFolder(log_directory, PRIVATE_FOLDER)],
            )
        )
        return
    if folder_state != "folder":
        planning.failures.append(log_directory_not_a_folder_failure(planning.answers, folder_state))
        return
    planning.changes.append(
        PlannedChange(id="log_directory", what="Log directory", path=log_directory, action=ChangeAction.UNCHANGED)
    )
    if stat.S_IMODE(log_directory.stat().st_mode) & OTHER_ACCOUNTS_PERMISSION_BITS:
        planning.warnings.append(log_directory_open_to_others_warning(log_directory))


def plan_env_file(planning: Planning, location: LocalSettingsLocation) -> None:
    """Plan the env file: secret references only, readable by this account only."""
    env_file = location.config_directory / ENV_FILE_NAME
    references = planning.answers.secret_references
    wanted_lines = []
    for name, reference in references.items():
        wanted_lines.append(env_line(name, reference))

    reading = read_env_file(env_file)
    if isinstance(reading, EnvFileNotRead) and reading.missing:
        text = "\n".join(ENV_FILE_HEADER) + "\n"
        if wanted_lines:
            text += "\n" + "\n".join(wanted_lines) + "\n"
        details = ["readable by this macOS user account only"]
        for name in references:
            details.append(f"sets {variable_as_shown(name)} to its secret reference")
        planning.changes.append(
            PlannedChange(
                id="env_file",
                what="Env file",
                path=env_file,
                action=ChangeAction.CREATE,
                details=details,
                steps=[
                    MakeFolder(location.config_directory, PRIVATE_FOLDER),
                    WriteFile(env_file, text, PRIVATE_FILE),
                ],
            )
        )
        return
    if isinstance(reading, EnvFileNotRead) or reading.problems:
        planning.failures.append(env_file_unusable_failure(env_file))
        return

    lines = env_file.read_text(encoding="utf-8").splitlines(keepends=True)
    details = []
    lines_to_append: list[str] = []
    entries_by_name: dict[str, EnvEntry] = {}
    for entry in reading.entries:
        entries_by_name[entry.name] = entry
    for name, reference in references.items():
        existing_entry = entries_by_name.get(name)
        if existing_entry is None:
            lines_to_append.append(env_line(name, reference))
            details.append(f"adds {variable_as_shown(name)}, in a block marked as added by goodall onboard")
        elif existing_entry.value != reference:
            line_index = existing_entry.line_number - 1
            line_ending = ""
            if lines[line_index].endswith("\n"):
                line_ending = "\n"
            lines[line_index] = env_line(name, reference) + line_ending
            details.append(f"changes the secret reference of {variable_as_shown(name)}")
    text = "".join(lines)
    if lines_to_append:
        text = append_marked_block(text, added_marker(planning.now), lines_to_append)

    steps: list[Step] = []
    current_mode = stat.S_IMODE(env_file.stat().st_mode)
    if details:
        steps.append(WriteFile(env_file, text, PRIVATE_FILE))
    if current_mode & OTHER_ACCOUNTS_PERMISSION_BITS:
        details.append("made readable by this macOS user account only")
        if not steps:
            steps.append(SetPermissions(env_file, PRIVATE_FILE))
    action = ChangeAction.CHANGE if steps else ChangeAction.UNCHANGED
    planning.changes.append(
        PlannedChange(id="env_file", what="Env file", path=env_file, action=action, details=details, steps=steps)
    )


# The comment at the top of an env file goodall writes.
ENV_FILE_HEADER = [
    "# The env file: secret references only, never a secret itself (ADR 0010).",
    "# Written by goodall onboard. Only this macOS user account may read it.",
]


def env_line(name: str, reference: str) -> str:
    """One NAME=reference line. A reference with a space in it is quoted, as goodall.setup.env_files requires."""
    if " " in reference:
        return f'{name}="{reference}"'
    return f"{name}={reference}"


def plan_local_settings(planning: Planning, location: LocalSettingsLocation) -> LocalSettings | None:
    """Plan local settings; return them as they will be, checked by their own reader."""
    settings_file = location.settings_file
    wanted = wanted_local_settings(planning.answers)
    existing_text = read_text_if_present(settings_file)

    if existing_text is None:
        text = render_toml(
            TomlDocument(
                top_level=wanted,
                comment_lines=[
                    "Local settings: how this macOS user account takes part in its eval (ADR 0009).",
                    "Written by goodall onboard. After a hand edit, goodall status checks them.",
                ],
            )
        )
        local_settings = local_settings_as_written(planning, settings_file, text)
        planning.changes.append(
            PlannedChange(
                id="local_settings",
                what="Local settings",
                path=settings_file,
                action=ChangeAction.CREATE,
                details=[
                    f"contributor {planning.answers.contributor_id}, in {planning.answers.account_mode} account mode"
                ],
                steps=[
                    MakeFolder(location.config_directory, PRIVATE_FOLDER),
                    WriteFile(settings_file, text, PRIVATE_FILE),
                ],
            )
        )
        return local_settings

    try:
        existing_table = tomllib.loads(existing_text)
    except tomllib.TOMLDecodeError:
        planning.failures.append(local_settings_unusable_failure(settings_file))
        return None

    edit = edit_local_settings(
        existing_text, existing_table, wanted, planning.now, unwanted_local_settings(planning.answers)
    )
    for key in edit.keys_not_replaceable:
        if key in wanted:
            planning.failures.append(local_setting_not_replaceable_failure(settings_file, key, wanted[key]))
        else:
            planning.failures.append(local_setting_not_removable_failure(settings_file, key))
    text = edit.text
    details = edit.details

    local_settings = local_settings_as_written(planning, settings_file, text)
    if not details:
        planning.changes.append(
            PlannedChange(id="local_settings", what="Local settings", path=settings_file, action=ChangeAction.UNCHANGED)
        )
        return local_settings
    mode = stat.S_IMODE(settings_file.stat().st_mode)
    planning.changes.append(
        PlannedChange(
            id="local_settings",
            what="Local settings",
            path=settings_file,
            action=ChangeAction.CHANGE,
            details=details,
            steps=[WriteFile(settings_file, text, mode)],
        )
    )
    return local_settings


@dataclass(frozen=True)
class LocalSettingsEdit:
    """Local settings' text with some settings changed, what changed, and which settings could not be."""

    text: str
    details: list[str]
    keys_not_replaceable: list[str]


def edit_local_settings(
    existing_text: str,
    existing_table: dict[str, object],
    wanted: dict[str, TomlValue],
    now: datetime,
    unwanted: list[str],
) -> LocalSettingsEdit:
    """`existing_text` with each setting in `wanted` set, as the module docstring says goodall changes a file.

    A setting that differs has its one line replaced; one that is missing is
    appended in a block marked as added by goodall onboard on `now`'s date;
    every other line stays as it was. A setting whose line cannot be
    replaced on its own is left as it was and named in
    `keys_not_replaceable`, for the caller to say so. A setting in
    `unwanted` has its one line removed when the file has it, which is how
    a person's turning off use of a remote model provider is written.
    """
    text = existing_text
    details = []
    lines_to_append = []
    keys_not_replaceable = []
    for key, value in wanted.items():
        if key not in existing_table:
            lines_to_append.append(toml_setting_line(key, value))
            details.append(f"adds {key} = {shown_value(value)}, in a block marked as added by goodall onboard")
            continue
        if same_setting(key, existing_table[key], value):
            continue
        replaced = replace_top_level_line(text, key, toml_setting_line(key, value))
        if replaced is None:
            keys_not_replaceable.append(key)
            continue
        text = replaced
        details.append(f"{key} changes to {shown_value(value)}")
    for key in unwanted:
        if key not in existing_table:
            continue
        removed = remove_top_level_line(text, key)
        if removed is None:
            keys_not_replaceable.append(key)
            continue
        text = removed
        details.append(f"{key} is removed")
    if lines_to_append:
        text = append_marked_block(text, added_marker(now), lines_to_append)
    return LocalSettingsEdit(text=text, details=details, keys_not_replaceable=keys_not_replaceable)


def wanted_local_settings(answers: Answers) -> dict[str, TomlValue]:
    """The local settings the answers call for, in the order goodall writes them.

    Folders are kept as the answers wrote them, so `~/` stays `~/`. A setting
    the answers do not give (the ActivityWatch ones, the time limit) is left out, so a value
    already in the file stays as it is. When the answers leave the
    ActivityWatch ones out, onboarding finds them by asking ActivityWatch
    (plan_activitywatch) and records them in a step of their own.
    """
    wanted: dict[str, TomlValue] = {
        "schema_version": 1,
        "contributor": answers.contributor_id,
        "main_workstream": answers.main_workstream,
        "record_repo": answers.record_repo.as_written,
        "log_directory": answers.log_directory.as_written,
        "secrets_manager": answers.secrets_manager,
        "account_mode": answers.account_mode,
    }
    if answers.activitywatch_port is not None:
        wanted["activitywatch_port"] = answers.activitywatch_port
    if answers.activitywatch_device_id is not None:
        wanted["activitywatch_device_id"] = answers.activitywatch_device_id
    if answers.remote_model is not None and answers.remote_model.use and answers.remote_model.model is not None:
        wanted["remote_model"] = answers.remote_model.model
    if answers.work_block_time_limit_minutes is not None:
        wanted["work_block_time_limit_minutes"] = answers.work_block_time_limit_minutes
    return wanted


def unwanted_local_settings(answers: Answers) -> list[str]:
    """The local settings the answers call for removing: `remote_model` when they turn that use off."""
    if answers.remote_model is not None and not answers.remote_model.use:
        return ["remote_model"]
    return []


def same_setting(key: str, existing_value: object, wanted_value: TomlValue) -> bool:
    """True when a setting already says what is wanted; two spellings of one folder count as the same."""
    if key in ["record_repo", "log_directory"] and isinstance(existing_value, str) and isinstance(wanted_value, str):
        return expand_home_folder(existing_value) == expand_home_folder(wanted_value)
    if isinstance(existing_value, str) and key == "activitywatch_device_id":
        return existing_value.lower() == wanted_value
    return existing_value == wanted_value and type(existing_value) is type(wanted_value)


def toml_setting_line(key: str, value: TomlValue) -> str:
    """One `key = value` line of local settings."""
    rendered = render_toml(TomlDocument(top_level={key: value}))
    return rendered.rstrip("\n")


def shown_value(value: TomlValue) -> str:
    """A local setting's value as a plan shows it. Every one comes from checked answers, so none is a secret."""
    return toml_setting_line("x", value)[len("x = ") :]


def local_settings_as_written(planning: Planning, settings_file: Path, text: str) -> LocalSettings | None:
    """Read `text` back as local settings would be read; record its problems as failures."""
    checked = check_settings_table(settings_file, tomllib.loads(text))
    if isinstance(checked, list):
        planning.failures.extend(checked)
        return None
    return checked


def check_settings_against_eval(planning: Planning, local_settings: LocalSettings, eval_config: EvalConfig) -> None:
    """The cross-checks `goodall status` and `goodall doctor` will make, made now, before anything is written."""
    if find_this_contributor(local_settings, eval_config) is None:
        planning.failures.append(contributor_not_in_roster_failure(local_settings, eval_config))
    if not main_workstream_is_known(local_settings, eval_config):
        planning.failures.append(main_workstream_unknown_failure(local_settings, eval_config))


def hooks_goodall_program(planning: Planning) -> str | None:
    """The full path of the goodall the hooks run; None when there is none.

    The answers' own first. Then the goodall installed for every account
    (`/usr/local/goodall/bin/goodall`), when it is there, rather than the
    first on the PATH: a copy in a person's own folders is the kind that gets
    deleted while the hooks still name it (goodall-kbl1). The PATH last.

    Asked by each app's hook plan, so the failure is added only once.
    """
    program = planning.answers.goodall_program
    if program is not None:
        # The hook command's script tests the program before it runs it,
        # and a `~` inside its quotes is never expanded, so it would never run.
        program = os.path.expanduser(program)
    if program is None and os.access(system_places.installed_goodall(), os.X_OK):
        program = str(system_places.installed_goodall())
    if program is None:
        found = planning.runner.find_program(GOODALL_PROGRAM_NAME)
        if found is not None:
            program = str(found)
    if program is None or not is_full_path(program):
        failure = goodall_program_not_found_failure()
        if failure not in planning.failures:
            planning.failures.append(failure)
        return None
    return program


# The one thing about the hooks that changes what a person sees in their agent,
# so the plan says it. What each hook records is under the hood and stays out
# (the owner's comment on pull request 161, goodall-ayy.42).
PROMPT_GATE_CLAUSE = "one of them refuses a prompt when no work block is running (in an eval account)"


def plan_claude_code_hooks(planning: Planning) -> None:
    """Plan goodall's hooks and telemetry environment in Claude Code's user settings, leaving the rest as it is.

    The telemetry environment (goodall.capture.claude_telemetry_settings) is
    in the same change as the hooks because it is the same file, written
    once. A value of the person's own for one of its variables is replaced,
    and the plan names the variable (never its value, which may be an address
    they do not want shown).
    """
    settings_file = claude_user_settings_file()
    program = hooks_goodall_program(planning)
    if program is None:
        return

    if describe_path(settings_file) == "missing":
        settings: dict[str, object] = {}
        mode = PRIVATE_FILE
        action = ChangeAction.CREATE
    else:
        reading = read_claude_settings(settings_file)
        if isinstance(reading, Failure):
            planning.failures.append(reading)
            return
        settings = copy.deepcopy(reading)
        mode = stat.S_IMODE(settings_file.stat().st_mode)
        action = ChangeAction.CHANGE
        if settings.get("disableAllHooks") is True:
            planning.warnings.append(hooks_disabled_warning(settings_file))
    if hooks_are_off():
        planning.warnings.append(hooks_off_file_warning())

    hooks = settings.get("hooks", {})
    if not isinstance(hooks, dict):
        planning.failures.append(claude_hooks_unusable_failure(settings_file))
        return
    details = []
    for event in KNOWN_EVENTS:
        matcher_groups = hooks.get(event, [])
        if not isinstance(matcher_groups, list):
            planning.failures.append(claude_hooks_unusable_failure(settings_file))
            return
        hook = goodall_hook(program, event)
        existing_hooks = goodall_hooks_in(matcher_groups)
        if existing_hooks == [hook]:
            continue
        if existing_hooks:
            details.append(f"replaces goodall's earlier {event} hook")
        else:
            details.append(f"adds the {event} hook")
        hooks[event] = [*without_goodall_hooks(matcher_groups), goodall_matcher_group(event, hook)]
    settings["hooks"] = hooks

    env = settings.get("env", {})
    if not isinstance(env, dict):
        planning.failures.append(claude_env_unusable_failure(settings_file))
        return
    changed_variables = variables_not_set_for_goodall(env)
    if changed_variables:
        replaced_variables = [name for name in changed_variables if name in env]
        env.update(telemetry_environment())
        settings["env"] = env
        details.append(f"adds telemetry settings, port {FIXED_TELEMETRY_PORT}")
        if replaced_variables:
            details.append(f"replaces your own {', '.join(replaced_variables)}")

    if not details:
        planning.changes.append(
            PlannedChange(
                id="claude_code_hooks", what="Claude Code hooks", path=settings_file, action=ChangeAction.UNCHANGED
            )
        )
        return
    details.append(f"each runs {program}")
    details.append(PROMPT_GATE_CLAUSE)
    details.append("every other hook of yours is left alone")
    if action == ChangeAction.CHANGE:
        details.append("every other setting in the file is kept, and the file is written back as indented JSON")
    planning.changes.append(
        PlannedChange(
            id="claude_code_hooks",
            what="Claude Code hooks",
            path=settings_file,
            action=action,
            details=details,
            steps=[
                MakeFolder(settings_file.parent, PRIVATE_FOLDER),
                WriteFile(settings_file, json.dumps(settings, indent=2) + "\n", mode),
            ],
        )
    )


def plan_antigravity_hooks(planning: Planning) -> None:
    """Plan goodall's entry in Antigravity's hooks file, leaving every other entry in the file as it is.

    Antigravity reads the file whether or not it is installed yet, so the
    entry is written in every account: an account where Antigravity is
    installed later is gated from its first prompt.
    """
    hooks_file = antigravity_hooks_file()
    program = hooks_goodall_program(planning)
    if program is None:
        return
    reading = read_antigravity_hooks(hooks_file)
    if isinstance(reading, Failure):
        planning.failures.append(reading)
        return
    if reading is None:
        hooks: dict[str, object] = {}
        mode = PRIVATE_FILE
        action = ChangeAction.CREATE
    else:
        hooks = copy.deepcopy(reading)
        mode = stat.S_IMODE(hooks_file.stat().st_mode)
        action = ChangeAction.CHANGE

    entry = goodall_hooks_entry(program)
    if hooks.get(HOOKS_ENTRY_NAME) == entry:
        planning.changes.append(
            PlannedChange(
                id="antigravity_hooks", what="Antigravity hooks", path=hooks_file, action=ChangeAction.UNCHANGED
            )
        )
        return
    details = []
    if HOOKS_ENTRY_NAME in hooks:
        details.append("replaces goodall's earlier entry")
    else:
        details.append(f"adds goodall's entry, with hooks on {', '.join(entry)}")
    details.append(f"each runs {program} hook antigravity")
    details.append(PROMPT_GATE_CLAUSE)
    details.append("every other hook of yours is left alone")
    if action == ChangeAction.CHANGE:
        details.append("every other entry in the file is kept, and the file is written back as indented JSON")
    hooks[HOOKS_ENTRY_NAME] = entry
    planning.changes.append(
        PlannedChange(
            id="antigravity_hooks",
            what="Antigravity hooks",
            path=hooks_file,
            action=action,
            details=details,
            steps=[
                MakeFolder(hooks_file.parent, PRIVATE_FOLDER),
                WriteFile(hooks_file, json.dumps(hooks, indent=2) + "\n", mode),
            ],
        )
    )


def activitywatch_is_set_up_by_goodall(local_settings: LocalSettings, eval_config: EvalConfig) -> bool:
    """True when onboarding is to give ActivityWatch its port and LaunchAgent: the eval includes it, in dedicated mode.

    In mixed account mode the ActivityWatch is the person's own, and
    goodall changes nothing of it, even once `goodall activitywatch add`
    has included it (ADR 0021, amended 2026-12-12).
    """
    return activitywatch_is_used(local_settings, eval_config) and not activitywatch_is_the_persons_own(local_settings)


def plan_activitywatch(planning: Planning, local_settings: LocalSettings) -> None:
    """Plan ActivityWatch's port in its two settings files, then recording its port and identifier.

    Called only for an eval that includes ActivityWatch, in dedicated account
    mode. `local_settings` are as they will be once this run has written
    them. The port is the one they hold, from the answers or an earlier run,
    or else DEFAULT_EVAL_ACCOUNT_PORT. goodall.setup.activitywatch_setup says why
    each file is changed the way it is.
    """
    port = local_settings.activitywatch_port
    if port is None:
        port = activitywatch_setup.DEFAULT_EVAL_ACCOUNT_PORT
    settings_files = [
        ("activitywatch_server_settings", "ActivityWatch server settings", activitywatch_setup.server_settings_file()),
        (
            "activitywatch_watcher_settings",
            "ActivityWatch watcher settings",
            activitywatch_setup.client_settings_file(),
        ),
    ]
    readings = []
    for _, _, settings_file in settings_files:
        readings.append(activitywatch_setup.read_port_setting(settings_file, port))
    left_alone = False
    for reading in readings:
        if reading.state in [PortSettingState.OTHER_PORT, PortSettingState.UNREADABLE]:
            planning.warnings.append(activitywatch_setup.settings_left_alone_warning(reading, port))
            left_alone = True
    if left_alone:
        return

    for (change_id, what, _), reading in zip(settings_files, readings, strict=True):
        planning.changes.append(activitywatch_settings_change(change_id, what, reading, port))
    plan_activitywatch_launch_agent(planning)

    settings_file = local_settings.settings_file
    if local_settings.activitywatch_port is not None and local_settings.activitywatch_device_id is not None:
        planning.changes.append(
            PlannedChange(
                id="activitywatch_identifier",
                what="ActivityWatch identifier",
                path=settings_file,
                action=ChangeAction.UNCHANGED,
            )
        )
        return
    planning.changes.append(
        PlannedChange(
            id="activitywatch_identifier",
            what="ActivityWatch identifier",
            path=settings_file,
            action=ChangeAction.CHANGE,
            details=[
                f"asks ActivityWatch for its identifier at http://127.0.0.1:{port}{INFO_PATH}; if nothing answers "
                "there, first starts it through the LaunchAgent above (launchctl bootstrap, so launchd restarts it "
                "after a crash), or with open -g -a ActivityWatch when there is none, and waits up to "
                f"{WAIT_SECONDS} seconds",
                "checks that the identifier is the one in this account's own ActivityWatch folder, not another "
                "account's",
                f"then adds activitywatch_port = {port} and activitywatch_device_id to local settings, in a block "
                "marked as added by goodall onboard",
                "if ActivityWatch is not installed or does not answer, onboarding still succeeds and says what to do",
            ],
            steps=[
                RecordActivityWatchIdentifier(
                    port=port,
                    settings_file=settings_file,
                    own_device_id_file=activitywatch_setup.device_id_file(),
                    recorded_device_id=local_settings.activitywatch_device_id,
                    now=planning.now,
                )
            ],
        )
    )


def plan_activitywatch_launch_agent(planning: Planning) -> None:
    """Plan goodall's LaunchAgent for ActivityWatch, and warn when ActivityWatch's own start-at-login is on.

    Writing the file starts nothing (goodall.capture.activitywatch_launch_agent says
    why): launchd loads it at the next sign-in, or when goodall next has to
    start ActivityWatch. When ActivityWatch is not in the Applications
    folder no LaunchAgent is planned, with a warning, because launchd would
    keep trying to start a program that is not there.
    """
    if activitywatch_launch_agent.own_start_at_login_is_on():
        planning.warnings.append(activitywatch_launch_agent.own_start_at_login_warning())
    if not activitywatch_launch_agent.application_is_installed():
        planning.warnings.append(activitywatch_launch_agent.application_missing_warning())
        return
    agent_file = system_places.activitywatch_agent_file()
    wanted_text = system_places.activitywatch_agent_text()
    try:
        existing_text = read_text_if_present(agent_file)
    except (OSError, UnicodeDecodeError):
        existing_text = ""
    what = "ActivityWatch LaunchAgent"
    if existing_text == wanted_text:
        planning.changes.append(
            PlannedChange(id="activitywatch_launch_agent", what=what, path=agent_file, action=ChangeAction.UNCHANGED)
        )
        return
    steps: list[Step] = [
        MakeFolder(agent_file.parent, ORDINARY_FOLDER),
        WriteFile(agent_file, wanted_text, ORDINARY_FILE),
    ]
    if existing_text is None:
        planning.changes.append(
            PlannedChange(
                id="activitywatch_launch_agent",
                what=what,
                path=agent_file,
                action=ChangeAction.CREATE,
                details=[
                    f"a LaunchAgent that runs {system_places.activitywatch_program()} at each sign-in to this "
                    "account, and again within seconds if ActivityWatch crashes, but not after you quit it from its "
                    "menu",
                    "launchd loads it at your next sign-in, or below if ActivityWatch has to be started now",
                ],
                steps=steps,
            )
        )
        return
    planning.changes.append(
        PlannedChange(
            id="activitywatch_launch_agent",
            what=what,
            path=agent_file,
            action=ChangeAction.CHANGE,
            details=[
                "written again whole, as this goodall writes it",
                "launchd reads it again at your next sign-in, so the ActivityWatch running now is not stopped",
            ],
            steps=steps,
        )
    )


def plan_update_check_agent(planning: Planning) -> None:
    """Plan the LaunchAgent that runs `goodall update --check` once a day, in every account mode (goodall-oxkk.5).

    It runs the same goodall the hooks run, found the same way. Writing the
    file starts nothing: launchd loads it at the next sign-in. Loading it
    now would take a step of its own, through launchctl, that can fail
    while everything else worked, for a check that can wait a day; until
    then, `goodall update --check` works by hand. `check_for_updates =
    false` in local settings turns the check off without touching this file
    (goodall.setup.update_check).
    """
    program = hooks_goodall_program(planning)
    if program is None:
        return
    agent_file = system_places.update_check_agent_file()
    wanted_text = system_places.update_check_agent_text(program)
    try:
        existing_text = read_text_if_present(agent_file)
    except (OSError, UnicodeDecodeError):
        existing_text = ""
    what = "Update check LaunchAgent"
    if existing_text == wanted_text:
        planning.changes.append(
            PlannedChange(id="update_check_agent", what=what, path=agent_file, action=ChangeAction.UNCHANGED)
        )
        return
    steps: list[Step] = [
        MakeFolder(agent_file.parent, ORDINARY_FOLDER),
        WriteFile(agent_file, wanted_text, ORDINARY_FILE),
    ]
    turning_off = "check_for_updates = false in local settings turns the check off"
    if existing_text is None:
        action = ChangeAction.CREATE
        details = [
            f"a LaunchAgent that runs {program} update --check once a day, which asks GitHub for goodall's newest "
            "version number and sends nothing about you or your eval",
            "launchd loads it at your next sign-in",
            turning_off,
        ]
    else:
        action = ChangeAction.CHANGE
        details = ["written again whole, as this goodall writes it", "launchd reads it again at your next sign-in"]
    planning.changes.append(
        PlannedChange(id="update_check_agent", what=what, path=agent_file, action=action, details=details, steps=steps)
    )


def activitywatch_settings_change(change_id: str, what: str, reading: PortSetting, port: int) -> PlannedChange:
    """The planned change for one of ActivityWatch's settings files, which sets no other port."""
    path = reading.path
    if reading.state == PortSettingState.SAME:
        return PlannedChange(id=change_id, what=what, path=path, action=ChangeAction.UNCHANGED)
    assert reading.new_text is not None
    if reading.state == PortSettingState.MISSING:
        return PlannedChange(
            id=change_id,
            what=what,
            path=path,
            action=ChangeAction.CREATE,
            details=[
                f'a new file holding only port = "{port}" under [server]',
                "ActivityWatch reads it when it starts and keeps its own defaults for everything else",
            ],
            steps=[MakeFolder(path.parent, PRIVATE_FOLDER), WriteFile(path, reading.new_text, PRIVATE_FILE)],
        )
    mode = stat.S_IMODE(path.stat().st_mode)
    return PlannedChange(
        id=change_id,
        what=what,
        path=path,
        action=ChangeAction.CHANGE,
        details=[f'sets port = "{port}" under [server] on one line; every other line stays as it was'],
        steps=[WriteFile(path, reading.new_text, mode)],
    )


def goodall_commands_in(matcher_groups: list[object]) -> list[str]:
    """Every goodall hook command in one event's matcher groups, as written."""
    commands = []
    for hook in goodall_hooks_in(matcher_groups):
        commands.append(str(hook["command"]))
    return commands


def goodall_hooks_in(matcher_groups: list[object]) -> list[dict[str, object]]:
    """Every goodall hook in one event's matcher groups, each whole, its timeout included."""
    found = []
    for matcher_group in matcher_groups:
        for hook in hooks_of(matcher_group):
            if is_goodall_hook(hook):
                assert isinstance(hook, dict)
                found.append(hook)
    return found


def without_goodall_hooks(matcher_groups: list[object]) -> list[object]:
    """One event's matcher groups with goodall's own hook commands taken out.

    A group that held only goodall's commands goes with them; any other
    group, and anything goodall does not recognize, is kept as it was.
    """
    kept: list[object] = []
    for matcher_group in matcher_groups:
        hooks = hooks_of(matcher_group)
        other_hooks = []
        for hook in hooks:
            if not is_goodall_hook(hook):
                other_hooks.append(hook)
        if len(other_hooks) == len(hooks):
            kept.append(matcher_group)
            continue
        if other_hooks:
            assert isinstance(matcher_group, dict)
            kept.append({**matcher_group, "hooks": other_hooks})
    return kept


def hooks_of(matcher_group: object) -> list[object]:
    """The hooks in one matcher group, or none when it is not in Claude Code's shape."""
    if not isinstance(matcher_group, dict):
        return []
    hooks = matcher_group.get("hooks")
    if not isinstance(hooks, list):
        return []
    return hooks


def is_goodall_hook(hook: object) -> bool:
    """True for a `goodall hook ...` command hook, whichever goodall and event it names."""
    if not isinstance(hook, dict) or hook.get("type") != "command":
        return False
    command = hook.get("command")
    return isinstance(command, str) and read_goodall_hook_command(command) is not None


def goodall_hook(program: str, event: str) -> dict[str, object]:
    """One of goodall's Claude Code hooks: its fail-open command, and how long Claude Code waits for it."""
    return {
        "type": "command",
        "command": claude_code_hook_command(program, event),
        "timeout": CLAUDE_CODE_TIMEOUT_SECONDS,
    }


def goodall_matcher_group(event: str, hook: dict[str, object]) -> dict[str, object]:
    """The matcher group goodall adds for `event`, in the shape docs/capture/claude-code-hooks.md shows."""
    group: dict[str, object] = {}
    if event == "PostToolUse":
        group["matcher"] = EVERY_TOOL_MATCHER
    group["hooks"] = [hook]
    return group


# Small questions about the machine, asked without changing anything.


def describe_path(path: Path) -> str:
    """ "missing", "folder", "file", or why it cannot be reached; never raises.

    Trap: Path.exists() raises PermissionError when a folder above cannot be
    searched, so this asks with stat() and turns every error into words.
    """
    try:
        path_status = path.stat()
    except (FileNotFoundError, NotADirectoryError):
        return "missing"
    except OSError as stat_error:
        return f"cannot be reached: {stat_error.strerror}"
    if stat.S_ISDIR(path_status.st_mode):
        return "folder"
    return "file"


def folder_is_empty(folder: Path) -> bool:
    """True when `folder` holds nothing at all, hidden files included."""
    try:
        return next(folder.iterdir(), None) is None
    except OSError:
        return False


def read_text_if_present(path: Path) -> str | None:
    """The text of the file at `path`, or None when there is none."""
    try:
        return path.read_text(encoding="utf-8")
    except (FileNotFoundError, NotADirectoryError):
        return None


def is_git_repository_of_its_own(runner: Runner, folder: Path) -> bool:
    """True when `folder` is the top folder of a git repository, not a folder inside another one."""
    result = run_git(runner, folder, ["rev-parse", "--show-toplevel"])
    if not result.succeeded:
        return False
    return Path(result.standard_output.strip()).resolve() == folder.resolve()


def git_identity_is_set(runner: Runner, record_repo: Path) -> bool:
    """True when git has a name and an email to commit with in the record repo."""
    return not missing_identity_settings(runner, record_repo)


def missing_identity_settings(runner: Runner, record_repo: Path) -> list[str]:
    """Which of `user.name` and `user.email` git has no value for, asked from the nearest folder that exists."""
    folder = record_repo
    while describe_path(folder) != "folder" and folder != folder.parent:
        folder = folder.parent
    missing = []
    for setting in IDENTITY_SETTINGS:
        result = run_git(runner, folder, ["config", "--get", setting])
        if not result.standard_output.strip():
            missing.append(setting)
    return missing


def has_commits(runner: Runner, record_repo: Path) -> bool:
    """True when the record repo's current branch has at least one commit."""
    return run_git(runner, record_repo, ["rev-parse", "--verify", "--quiet", "HEAD"]).succeeded


def differing_keys(existing_table: dict[str, object], wanted_table: dict[str, object]) -> list[str]:
    """The top-level keys whose values differ between two parsed TOML files, in a stable order."""
    keys = []
    for key in [*wanted_table, *existing_table]:
        if key not in keys and existing_table.get(key) != wanted_table.get(key):
            keys.append(key)
    return keys


def added_marker(now: datetime) -> str:
    """The comment above a block goodall appends to a file a person may have edited."""
    return f"Added by goodall onboard on {now.date().isoformat()}."


# Applying: make exactly the planned changes, in order, stopping at the first
# that fails.


@dataclass
class AppliedPlan:
    """What applying a plan came to: the ids of the changes made, the failure that stopped it, and any warnings."""

    done_ids: list[str] = field(default_factory=list)
    failure: Failure | None = None
    warnings: list[Failure] = field(default_factory=list)


def apply_plan(plan: OnboardingPlan, runner: Runner) -> AppliedPlan:
    """Make every change in `plan`, stopping at the first that fails.

    A change whose step ended in a warning (ActivityWatch's) is not counted
    as made, and the changes after it are still made.
    """
    applied = AppliedPlan()
    for change in plan.changes_to_make:
        made = True
        for step in change.steps:
            if isinstance(step, RecordActivityWatchIdentifier):
                warning = record_activitywatch_identifier(step, runner)
                if warning is not None:
                    applied.warnings.append(warning)
                    made = False
                continue
            problem = apply_step(step, runner)
            if problem is not None:
                applied.failure = stopped_failure(change, problem)
                return applied
        if made:
            applied.done_ids.append(change.id)
    return applied


def record_activitywatch_identifier(step: RecordActivityWatchIdentifier, runner: Runner) -> Failure | None:
    """Ask ActivityWatch for its identifier and record it, with its port, in local settings; a warning if not.

    Local settings were written earlier in this run, so they are read again
    here, changed only in the two settings, and checked by their own reader
    before they are written back.
    """
    found = activitywatch_setup.find_identifier(runner, step.port, step.own_device_id_file)
    if isinstance(found, Failure):
        return found
    if step.recorded_device_id is not None and found != step.recorded_device_id:
        return activitywatch_setup.identifier_differs_warning(step.settings_file)
    return write_activitywatch_settings(step.settings_file, step.port, found, step.now)


def write_activitywatch_settings(settings_file: Path, port: int, device_id: str, now: datetime) -> Failure | None:
    """Record ActivityWatch's port and identifier in local settings, changing nothing else; what went wrong if not.

    The file is read here, changed only in the two settings, and checked
    by its own reader before it is written back. `now` dates the block of
    lines added. Also called by `goodall activitywatch add` in a mixed
    account (goodall.setup.activitywatch_command).
    """
    wanted: dict[str, TomlValue] = {"activitywatch_port": port, "activitywatch_device_id": device_id}
    try:
        existing_text = settings_file.read_text(encoding="utf-8")
        existing_table = tomllib.loads(existing_text)
        edit = edit_local_settings(existing_text, existing_table, wanted, now, [])
        if edit.keys_not_replaceable:
            key = edit.keys_not_replaceable[0]
            return local_setting_not_replaceable_failure(settings_file, key, wanted[key])
        checked = check_settings_table(settings_file, tomllib.loads(edit.text))
        if isinstance(checked, list):
            return checked[0]
        mode = stat.S_IMODE(settings_file.stat().st_mode)
        write_file_in_one_step(settings_file, edit.text, mode)
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError):
        return local_settings_unusable_failure(settings_file)
    return None


def apply_step(step: Step, runner: Runner) -> str | None:
    """Do one step; return what went wrong, as the end of a sentence, or None."""
    try:
        if isinstance(step, MakeFolder):
            if describe_path(step.path) != "folder":
                step.path.mkdir(parents=True, exist_ok=True)
                # Set after making, because the account's umask may have
                # taken bits away from what mkdir was asked for.
                step.path.chmod(step.mode)
            return None
        if isinstance(step, WriteFile):
            write_file_in_one_step(step.path, step.text, step.mode)
            return None
        if isinstance(step, SetPermissions):
            step.path.chmod(step.mode)
            return None
    except OSError as error:
        return f"{error.strerror} ({error.filename or ''})"
    if isinstance(step, MakeGitRepository):
        result = run_git(runner, step.folder, ["init", "--quiet"])
        if not result.succeeded:
            return f"git init did not work: {result.problem}"
        return None
    if isinstance(step, RecordActivityWatchIdentifier):
        raise AssertionError("apply_plan records ActivityWatch's identifier itself, because it can only warn")
    if isinstance(step, SetGitSetting):
        result = run_git(runner, step.record_repo, ["config", "--local", step.setting, step.value])
        if not result.succeeded:
            return f"git config did not work: {result.problem}"
        return None
    add_result = run_git(runner, step.record_repo, ["add", "--", *step.relative_paths])
    if not add_result.succeeded:
        return f"git add did not work: {add_result.problem}"
    commit_result = run_git(
        runner,
        step.record_repo,
        ["commit", "--quiet", "-m", step.message, "--", *step.relative_paths],
        timeout_seconds=COMMIT_TIMEOUT_SECONDS,
    )
    if not commit_result.succeeded:
        return f"git commit did not work: {commit_result.problem}"
    return None


def write_file_in_one_step(path: Path, text: str, mode: int) -> None:
    """Write `text` to `path` with permissions `mode`, so no reader ever sees half a file.

    The text goes to a temporary file beside it, made with the final
    permissions from the start (so a private file is never readable by
    others, even briefly), which is then renamed over `path`.
    """
    temporary_file = path.parent / f".{path.name}.goodall-tmp"
    file_descriptor = os.open(temporary_file, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
    try:
        with os.fdopen(file_descriptor, "w", encoding="utf-8") as temporary:
            temporary.write(text)
        temporary_file.chmod(mode)
        temporary_file.replace(path)
    except OSError:
        temporary_file.unlink(missing_ok=True)
        raise


# Showing what happened, as text or as one JSON document.


# The changes whose details only repeat what their name and path in the table say. A run that makes the changes
# leaves them out; `--plan` shows them. The others (hooks, env file, local settings, ActivityWatch) say something a
# person may not expect, such as that Claude Code refuses a prompt when no work block is running.
DETAILS_FOR_PLAN_ONLY = (
    "record_repo",
    "eval_config",
    "construct",
    "record_repo_commit",
    "log_directory",
    "update_check_agent",
)


def show_plan(terminal: Terminal, plan: OnboardingPlan, *, plan_only: bool) -> None:
    """Write the plan: one row per change, then the details of each, then the warnings.

    A run that makes the changes leaves out the details of the changes in
    DETAILS_FOR_PLAN_ONLY: the owner found the wall of text after saving
    the settings overwhelming (goodall-8lj). `--plan` shows every detail.
    """
    terminal.show_paragraph(f"Setting up this macOS user account from the answers file {plan.answers.answers_file}.")
    rows = []
    for change in plan.changes:
        rows.append([str(change.action), change.what, str(change.path)])
    terminal.show_rows(["Change", "What", "Path"], rows)
    for change in plan.changes:
        if change.details and (plan_only or change.id not in DETAILS_FOR_PLAN_ONLY):
            terminal.show_paragraph(f"{change.what}: " + "; ".join(change.details) + ".")
    if plan.warnings:
        terminal.show_warnings(plan.warnings)


def show_report(terminal: Terminal, report: OnboardingReport, as_json: bool) -> None:
    """Write how the run ended: the JSON document, or the closing words and any failure."""
    if as_json:
        terminal.write_json(report.as_json())
        return
    if report.warnings_while_applying:
        terminal.show_warnings(report.warnings_while_applying)
    if report.failures:
        terminal.show_failures(report.failures)
    if report.outcome == "planned":
        terminal.show_paragraph(
            "Nothing was changed: this was the plan only. Run the same command without --plan to make these changes."
        )
    elif report.outcome == "nothing_to_change":
        terminal.show_paragraph(
            "Nothing to change: everything already matches the answers file. Next: run goodall doctor, which "
            "checks the whole setup."
        )
    elif report.outcome == "applied":
        terminal.show_paragraph(
            f"Done. Goodall made {len(report.done_ids)} of the changes above and nothing else. Next: run goodall "
            "doctor, which checks the whole setup, then goodall start to record your first work block."
        )
    elif report.outcome == "stopped" and report.plan is not None:
        terminal.show_paragraph(
            f"Stopped after {len(report.done_ids)} of {len(report.plan.changes_to_make)} changes. Running the same "
            "command again makes only the changes still missing."
        )


# Failures and warnings. Each says what happened, why it matters and what to
# do next; none repeats a value that could be a secret.


def stopped_failure(change: PlannedChange, problem: str) -> Failure:
    """The failure for a change that could not be made part way through onboarding."""
    return Failure(
        kind="onboard_change_failed",
        what_happened=f"Goodall could not finish {change.what.lower()} at {change.path}: {problem}.",
        why="Onboarding stops at the first change that fails, so it never builds on something that is not there.",
        what_to_do_next=(
            "Fix what is named above, then run the same goodall onboard command again: changes already made are "
            "reported unchanged, and only what is still missing is made."
        ),
    )


def existing_record_repo_missing_failure(answers: Answers) -> Failure:
    """The failure for an existing eval whose record repo is not where the answers say."""
    return Failure(
        kind="record_repo_missing",
        what_happened=(
            f"The answers say the eval already exists, but there is no record repo at {answers.record_repo.path}. "
            "Nothing was changed."
        ),
        why='With eval = "existing", goodall uses the record repo already on this Mac and makes no new one.',
        what_to_do_next=(
            'Correct [folders] record_repo in the answers file, or set eval = "new" with a [new_eval] section to '
            "start a new eval there."
        ),
    )


def existing_record_repo_not_git_failure(answers: Answers) -> Failure:
    """The failure for an existing eval whose record repo folder is not a git repository of its own."""
    return Failure(
        kind="record_repo_not_git_repository",
        what_happened=(
            f"The record repo folder {answers.record_repo.path} is not a git repository of its own. Nothing was "
            "changed."
        ),
        why="Goodall keeps the eval's records by committing them in the record repo, so it must be one.",
        what_to_do_next=(
            "Correct [folders] record_repo in the answers file to the record repo's top folder, the one holding "
            "eval.toml and .git."
        ),
    )


def record_repo_not_a_folder_failure(answers: Answers, folder_state: str) -> Failure:
    """The failure for a record repo path that is a file, or that cannot be reached."""
    return Failure(
        kind="record_repo_not_a_folder",
        what_happened=(
            f"The record repo path {answers.record_repo.path} is not a folder goodall can use: {folder_state}. "
            "Nothing was changed."
        ),
        why="The record repo is a folder holding a git repository.",
        what_to_do_next=(
            "Choose another [folders] record_repo in the answers file, or move what is there, then run it again."
        ),
    )


def record_repo_folder_not_empty_failure(answers: Answers) -> Failure:
    """The failure for a new eval whose record repo folder already holds files but no git repository."""
    return Failure(
        kind="record_repo_folder_not_empty",
        what_happened=(
            f"The folder {answers.record_repo.path} already holds files and is not a git repository, so goodall did "
            "not make it the record repo. Nothing was changed."
        ),
        why="Goodall does not turn a folder of someone's files into a repository, where its files would be committed.",
        what_to_do_next=(
            "Choose a folder that does not exist yet or is empty for [folders] record_repo, such as "
            "~/evals/goodall-pilot-records, and run it again."
        ),
    )


def log_directory_not_a_folder_failure(answers: Answers, folder_state: str) -> Failure:
    """The failure for a log directory path that is a file, or that cannot be reached."""
    return Failure(
        kind="log_directory_not_a_folder",
        what_happened=(
            f"The log directory path {answers.log_directory.path} is not a folder goodall can use: {folder_state}. "
            "Nothing was changed."
        ),
        why="Raw records are written into the log directory, so it must be a folder this account can open.",
        what_to_do_next="Choose another [folders] log_directory in the answers file, or move what is there.",
    )


def git_identity_missing_failure(record_repo: Path) -> Failure:
    """The failure for a machine where git has no name or email for the record repo's first commit."""
    return Failure(
        kind="record_repo_identity_missing",
        what_happened=(f"git has no name or email to put on the first commit in {record_repo}. Nothing was changed."),
        why=(
            "Every commit in the record repo names who made it. Goodall gives a record repo it makes an identity of "
            "its own when git has none, but this one already has history, so its identity is yours to give. The "
            "commits stay on this Mac."
        ),
        what_to_do_next="Tell git who you are, with your own name and email, then run goodall onboard again.",
        commands_to_try=(
            'git config --global user.name "Your Name"',
            'git config --global user.email "you@example.org"',
        ),
    )


def env_file_unusable_failure(env_file: Path) -> Failure:
    """The failure for an existing env file goodall cannot read or that has lines it cannot read."""
    return Failure(
        kind="env_file_unusable",
        what_happened=(
            f"The env file at {env_file} cannot be read, or has a line goodall cannot read, so goodall did not change "
            "it. Nothing was changed."
        ),
        why="Goodall changes only lines it understands, so it never loses one you wrote.",
        what_to_do_next=(
            "Run goodall doctor, which names each line to correct, fix them, then run goodall onboard again."
        ),
    )


def local_settings_unusable_failure(settings_file: Path) -> Failure:
    """The failure for existing local settings that are not valid TOML."""
    return Failure(
        kind="local_settings_not_toml",
        what_happened=(
            f"The local settings at {settings_file} are not valid TOML, so goodall did not change them. Nothing was "
            "changed."
        ),
        why="Goodall changes only settings it can read, so it never loses one you wrote.",
        what_to_do_next="Run goodall status, which says where the mistake is, fix it, then run goodall onboard again.",
    )


def local_setting_not_removable_failure(settings_file: Path, key: str) -> Failure:
    """The failure for a setting goodall was asked to remove but cannot take out on its one line."""
    return Failure(
        kind="local_setting_not_removable",
        what_happened=(
            f"Local settings at {settings_file} set {key} in a way goodall cannot remove on one line, so goodall did "
            "not change the file. Nothing was changed."
        ),
        why="Goodall changes a setting only by its one line, so the rest of the file stays as you wrote it.",
        what_to_do_next=f"Delete the {key} line from that file by hand, then run goodall onboard again.",
    )


def local_setting_not_replaceable_failure(settings_file: Path, key: str, value: TomlValue) -> Failure:
    """The failure for a setting goodall cannot change on its one line."""
    return Failure(
        kind="local_setting_not_replaceable",
        what_happened=(
            f"Local settings at {settings_file} set {key} in a way goodall cannot change on one line, so goodall did "
            "not change the file. Nothing was changed."
        ),
        why="Goodall changes a setting only by replacing its one line, so the rest of the file stays as you wrote it.",
        what_to_do_next=(
            f"Change that setting by hand to {toml_setting_line(key, value)}, then run goodall onboard again."
        ),
    )


def goodall_program_not_found_failure() -> Failure:
    """The failure for a machine where goodall cannot tell which goodall the Claude Code hooks should run."""
    return Failure(
        kind="goodall_program_not_found",
        what_happened=(
            "Goodall could not find the full path of the goodall command for the Claude Code hooks to run. Nothing "
            "was changed."
        ),
        why=(
            "Claude Code may run hooks without the folders your terminal adds to PATH, so each hook names goodall by "
            "its full path; without one, the prompt gate could not run."
        ),
        what_to_do_next=(
            "Run command -v goodall in Terminal and write the full path it prints in the answers file as "
            '[claude_code] goodall_program = "/Users/you/.local/bin/goodall", then run goodall onboard again.'
        ),
    )


def claude_env_unusable_failure(settings_file: Path) -> Failure:
    """The failure for Claude Code settings whose `env` is not a {...} table."""
    return Failure(
        kind="claude_code_env_unusable",
        what_happened=(
            f"The env setting in Claude Code's settings at {settings_file} is not a {{...}} table, so goodall did "
            "not change the file, and cannot tell Claude Code where to send its telemetry. Nothing was changed."
        ),
        why="Claude Code reads its telemetry settings from that table, and goodall does not guess at another shape.",
        what_to_do_next=(
            'Open that file in a text editor, make "env" a table of names and values (or delete it), and run '
            "goodall onboard again."
        ),
    )


def claude_hooks_unusable_failure(settings_file: Path) -> Failure:
    """The failure for Claude Code settings whose hooks are not in the shape Claude Code uses."""
    return Failure(
        kind="claude_code_hooks_unusable",
        what_happened=(
            f"The hooks in Claude Code's settings at {settings_file} are not in the shape Claude Code uses, so "
            "goodall did not change the file. Nothing was changed."
        ),
        why="Goodall adds its hooks beside yours, and does not guess how to merge with a shape it does not know.",
        what_to_do_next=(
            "Compare the hooks in that file with docs/capture/claude-code-hooks.md in goodall's documentation, correct "
            "them, and run goodall onboard again."
        ),
    )


def record_repo_file_differs_warning(path: Path, keys: list[str]) -> Failure:
    """The warning for eval.toml or CONSTRUCT.md that already says something other than the answers."""
    which = ""
    if keys:
        which = f" (it differs in {', '.join(keys)})"
    return Failure(
        kind="record_repo_file_differs",
        what_happened=(
            f"{path} already exists and says something other than the answers{which}. Goodall left it as it is."
        ),
        why=(
            "It is a committed record a person may have edited on purpose, so goodall never rewrites it. The eval "
            "goes on using what the file says."
        ),
        what_to_do_next=(
            "If the answers are right, edit the file by hand to match and commit the change with git in the record "
            "repo. Otherwise nothing needs doing."
        ),
    )


def workstream_removal_refused_failure(config_file: Path, dropped: list[str]) -> Failure:
    """The failure for answers that would remove workstreams from the eval config."""
    return Failure(
        kind="workstream_removal_refused",
        what_happened=(
            f"The answers leave out {', '.join(dropped)}, which the eval config at {config_file} already lists. "
            "Nothing was changed."
        ),
        why=(
            "Goodall only adds workstreams. Work blocks already recorded name their workstream, and a workstream "
            "that vanished from the eval config would leave records naming something it does not list."
        ),
        what_to_do_next=(
            f"Keep {', '.join(dropped)} in the list. To retire a workstream, edit the workstreams line of "
            "eval.toml by hand and commit the change with git in the record repo."
        ),
    )


def eval_config_not_committed_failure(config_file: Path) -> Failure:
    """The failure for an eval.toml with changes git has not committed, when goodall must edit it."""
    return Failure(
        kind="eval_config_not_committed",
        what_happened=(
            f"The eval config at {config_file} has changes that are not committed, or git could not say. "
            "Nothing was changed."
        ),
        why=(
            "Goodall commits its own edit to the eval config on its own, and it will not sweep your uncommitted "
            "edits into that commit."
        ),
        what_to_do_next=(
            "Run git status in the record repo, commit your changes to eval.toml (or undo them), then run the "
            "command again."
        ),
    )


def workstreams_line_not_replaceable_failure(config_file: Path, added: list[str]) -> Failure:
    """The failure for an eval.toml whose workstreams line goodall cannot safely edit."""
    return Failure(
        kind="workstreams_line_not_replaceable",
        what_happened=(
            f"Goodall could not add {', '.join(added)} to the workstreams in {config_file}. Nothing was changed."
        ),
        why=(
            "It edits only a workstreams line written as one whole line above the first [table], and this file's "
            "is written some other way."
        ),
        what_to_do_next=(
            f"Add {', '.join(added)} to the workstreams list in eval.toml by hand, commit the change with git in "
            "the record repo, then run goodall status."
        ),
    )


def log_directory_indexed_warning(answers: Answers) -> Failure:
    """The warning for a log directory whose name does not keep Spotlight out (ADR 0019)."""
    return Failure(
        kind="log_directory_not_noindex",
        what_happened=f"The log directory {answers.log_directory.path} does not end in {SPOTLIGHT_EXCLUDED_ENDING}.",
        why=(
            "Spotlight leaves a folder alone when its name ends in .noindex, so goodall's copies of transcripts do "
            "not appear among your own files when you search the Mac."
        ),
        what_to_do_next=(
            f"Consider a log directory whose name ends in {SPOTLIGHT_EXCLUDED_ENDING}, such as "
            "~/evals/goodall-pilot-logs.noindex, in [folders] log_directory."
        ),
    )


def log_directory_open_to_others_warning(log_directory: Path) -> Failure:
    """The warning for an existing log directory other accounts on the Mac can open."""
    return Failure(
        kind="log_directory_open_to_others",
        what_happened=f"Other macOS user accounts on this Mac can open the log directory {log_directory}.",
        why="It holds every raw record, transcripts included, which are among the most private files goodall keeps.",
        what_to_do_next="Goodall left it as it is. To keep others out, run the command below.",
        commands_to_try=(f"chmod 700 {shlex.quote(str(log_directory))}",),
    )


def hooks_off_file_warning() -> Failure:
    """The warning for a hooks-off file that would keep every goodall hook off once onboarding is done."""
    switch = hooks_off_file_as_written()
    return Failure(
        kind="goodall_hooks_turned_off",
        what_happened=f"{switch} exists, so the hooks goodall is adding will do nothing until it is gone.",
        why=(
            "That file turns every goodall hook off, the switch for when goodall itself is not working. Left in "
            "place, goodall would not check your prompts in Claude Code and Antigravity or note that you are active."
        ),
        what_to_do_next="Goodall left the file alone. Unless you turned the hooks off on purpose, delete it:",
        commands_to_try=(f"rm {switch}",),
    )


def hooks_disabled_warning(settings_file: Path) -> Failure:
    """The warning for Claude Code settings that turn every hook off."""
    return Failure(
        kind="claude_code_hooks_disabled",
        what_happened=f"Claude Code's settings at {settings_file} turn every hook off with disableAllHooks.",
        why=(
            "With hooks off, the prompt gate never runs, so Claude Code takes a prompt whether or not you are "
            "recording."
        ),
        what_to_do_next="Goodall left that setting alone. Remove the disableAllHooks line from that file by hand.",
    )
