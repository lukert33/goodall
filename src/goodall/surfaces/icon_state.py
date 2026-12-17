"""`goodall icon-state`: what the menu bar icon draws, read from disk and nothing else.

Called by `cli.main` when the menu bar icon's helper (the Swift program in
`menu-bar-icon/`, ADR 0024) runs `goodall icon-state --json`. The helper
holds no logic: it runs this command when the folder named in `watch_folder`
changes and about once a minute, and draws what the document says. A person
can run it too, without `--json`, to see the words the icon would show.

Why this is a command of its own and not `goodall status`:

- `goodall status` settles what earlier work blocks left behind: it can
  close a forgotten work block, commit to the record repo and copy agent
  sessions (goodall.capture.status). The icon asks every minute without anyone
  having asked it to, so its command must change nothing. This one reads
  local settings, the eval config and two small files in the log directory.
  It never writes a file, never starts a program (it is not even handed
  the runner), and never settles anything.
- `goodall status` answers a contributor or an agent ("may I proceed?"),
  with an exit code and a document to match. A `--read-only` flag would
  give one command two promises, two exit code rules and two documents.
  The icon is a different caller with a different question, as Claude Code
  is for `goodall hook`, so it gets its own command, named for its caller.

The document, which is a stable contract with the helper
(docs/surfaces/menu-bar-icon.md describes each key):

    schema_version      1
    state               "recording", "paused" or "not_recording"
    status_line         the first line of the menu, in words for a person
    account_mode        "dedicated" or "mixed"; null when setup is not usable
    work_block          {id, workstream, started_at} while recording, else null
    paused_work_block   {id, workstream, paused_at} while paused, else null
    workstreams         [{name, main}], the contributor's main workstream first
    enabled             {record_work_block, pause, stop_recording, add_note, mark_mistake, work_blocks,
                        keep_recording}: which menu items make sense now
    time_limit          {stops_at, near, keep_for_label} while recording a work block that has a
                        time limit, else null: when it stops (UTC), whether that is within the
                        warning window, and the words for the menu's first Keep recording choice
                        ("For another 2 h, until 15:47"). Null too once the person chose to keep
                        recording until they stop
    setup               {usable, reason}: reason is null when usable, else a sentence for a person
    watch_folder        the folder whose changes mean "ask again", or null
    ask_notification_permission   true once goodall is set up here: the icon may ask macOS
    hooks_off           true while the hooks-off file exists, so goodall's hooks do nothing
    hooks_off_line      while hooks_off, the gray line the menu shows under the status line; else null
    update              null, or {newest_version, install, label} when a newer goodall exists (goodall-oxkk.6):
                        install is "home_folder" or "every_account"; label is the menu item's title

Decisions a reader would otherwise reverse-engineer:

- The words and the choice of which menu items are enabled are made here,
  so the helper never decides anything and the Swift stays small.
- Add note… (`add_note`) is enabled whenever setup is usable, recording or
  not: a note may be about a moment outside any work block (ADR 0029).
  Adding the key did not raise `schema_version`, which goes up only when a
  key changes meaning or goes away.
- Mark mistake… (`mark_mistake`) is enabled under the same rule: a mistake
  may be marked during a work block, which it then names, or outside one,
  such as at a retrospective (ADR 0039, goodall.capture.mistake_command).
  Adding it did not raise `schema_version` either.
- Work blocks… (`work_blocks`) is enabled under the same rule: the page it
  opens (goodall.surfaces.work_block_page) reads work blocks that have ended,
  recording or not. Whether there is one yet is not this command's to find
  out (it reads two small files and builds nothing); `goodall summary` says so
  when there is none. Adding the key did not raise `schema_version`.
- The time limit is shown only while recording. A paused work block's
  deadline does not pass while the work block is paused, so there is
  nothing to warn of (goodall-ec0k). `near` uses the same constant as the
  warning notification, `time_limit_check.WARNING_BEFORE`, so the icon and
  the notification agree. The status line names the stop time only when it is
  near: a person who has hours left needs no reminder in every menu.
- Keep recording (`enabled.keep_recording`) is offered whenever a time
  limit applies and the work block is recording, not only inside the
  warning window: someone who sees the limit coming can extend early, and
  each choice adds the full limit again (goodall-ec0k, ADR 0024's
  amendment). Adding `time_limit` and this key did not raise
  `schema_version`.
- Nothing in `status_line` or `setup.reason` says "eval" (ADR 0021): the
  helper shows them as they are. That is why `setup.reason` is one of two
  fixed sentences and not the text of goodall's own failures, which name
  the eval account and eval.toml; it points at `goodall status`, which
  shows those in full.
- A work block that is overdue (no heartbeat for longer than
  work_blocks.IDLE_LIMIT) is shown as not recording, which is what the
  prompt gate already treats it as. Its marker is left alone: the next
  `goodall start`, `stop` or `status` closes it.
- A pause is shown only when no work block's marker is in place, because a
  pause left behind by a running work block is one settling forgets.
- `watch_folder` is the folder that holds `active-work-block.json` and
  `pause.json`. Before the first work block that folder does not exist,
  and this command may not create it, so it names the log directory,
  where the folder will appear. The helper watches whichever it is told.
- `ask_notification_permission` is when the icon asks macOS whether
  goodall may show notifications (goodall.surfaces.notifications): true exactly
  when setup is usable. macOS asks the person once, and a question
  dismissed or left unanswered counts as no until they change it in
  System Settings, so it must not come before setup has told them it is
  coming. The icon asks the first time it reads true, once per run; macOS
  shows nothing when it has its answer already.
- `hooks_off` and `hooks_off_line` (goodall-wpiq) are read whether or not
  setup is usable: the hooks-off file is in the settings folder and does
  not depend on the eval. While it exists no prompt is checked and no
  heartbeat is left (goodall.capture.hook_commands), and a start from the
  menu shows no terminal warning, so the menu says so itself. The line
  names the file as a person would type it. Adding the keys did not raise
  `schema_version`.
- `update` (goodall-oxkk.6) is read from the file `goodall update --check` keeps, whether or not setup is usable:
  a new version has nothing to do with the eval. The file's own `update_available` is not trusted, because
  `goodall update` does not rewrite the file: after a successful update it would go on saying "yes". The newest
  version in the file is compared with the version that is running now, and since each run of this command
  is a new process of whatever goodall is installed then, the offer goes away by itself once the update worked.
  `install` tells the menu which command the item runs: `goodall update` for a home-folder install, a page
  for the every-account install, which only an administrator can update. `enabled.update` is false while
  recording in a home-folder install (an update changes goodall under the hooks, which `goodall update` refuses
  during a work block), and true otherwise: the page changes nothing. Adding the keys did not raise
  `schema_version`.
- The exit code is 0 when setup is usable and 1 when it is not. The
  document is printed either way, and the helper reads the document.
"""

from datetime import datetime, timedelta

from goodall.capture import hook_commands, work_blocks
from goodall.capture.time_limit_check import WARNING_BEFORE
from goodall.capture.work_block_commands import Clock, describe_duration, find_eval_for_work_blocks
from goodall.core import exit_codes
from goodall.core.eval_config import EvalForThisAccount
from goodall.core.local_settings import read_check_for_updates
from goodall.core.terminal import Failure, Terminal
from goodall.setup import update_check, update_command

# The version of the document's shape, written into it as `schema_version`.
ICON_STATE_SCHEMA_VERSION = 1

RECORDING = "recording"
PAUSED = "paused"
NOT_RECORDING = "not_recording"

NOT_RECORDING_LINE = "Not recording"

# Which kind of goodall install the `update` key describes, and the title of the menu item for the one only an
# administrator can update.
HOME_FOLDER_INSTALL = "home_folder"
EVERY_ACCOUNT_INSTALL = "every_account"
UPDATE_PAGE_LABEL = "Update available…"

# The two reasons setup can be unusable, in words the menu can show. Neither
# says "eval"; `goodall status` gives the full account.
NOT_SET_UP_REASON = (
    "goodall is not set up in this macOS user account yet. Run goodall status in Terminal to see what is needed."
)
CANNOT_RECORD_REASON = "goodall cannot record right now. Run goodall status in Terminal to see why."


def run_icon_state(terminal: Terminal, clock: Clock, as_json: bool) -> int:
    """Print what the menu bar icon should show, and return the exit code. Changes nothing."""
    eval_reading = find_eval_for_work_blocks()
    if isinstance(eval_reading, list):
        document = unusable_document(eval_reading)
        exit_code = exit_codes.ERROR
    else:
        document = icon_state_document(eval_reading, clock())
        exit_code = exit_codes.SUCCESS
    if as_json:
        terminal.write_json(document)
    else:
        terminal.show_paragraph(str(document["status_line"]))
        reason = setup_reason(document)
        if reason is not None:
            terminal.show_paragraph(reason)
        if isinstance(document["hooks_off_line"], str):
            terminal.show_paragraph(document["hooks_off_line"])
    return exit_code


def setup_reason(document: dict[str, object]) -> str | None:
    """The sentence saying why setup is not usable, out of a document; None when it is usable."""
    setup = document["setup"]
    if isinstance(setup, dict) and isinstance(setup.get("reason"), str):
        return str(setup["reason"])
    return None


def local_clock(moment: datetime) -> str:
    """A moment as the Mac's local time, such as 15:47, as the status line words it."""
    return moment.astimezone().strftime("%H:%M")


def icon_state_document(eval_for_this_account: EvalForThisAccount, now: datetime) -> dict[str, object]:
    """The document when goodall can be used in this account. Times are UTC, as in records."""
    settings = eval_for_this_account.local_settings
    log_directory = settings.log_directory.path

    marker = work_blocks.read_marker(log_directory)
    active = None
    if isinstance(marker, work_blocks.RunningWorkBlock) and not marker.is_over(now):
        active = marker
    pause = None
    if not isinstance(marker, work_blocks.RunningWorkBlock):
        pause = work_blocks.read_pause(log_directory)

    state = NOT_RECORDING
    status_line = NOT_RECORDING_LINE
    work_block = None
    paused_work_block = None
    time_limit = None
    if active is not None:
        state = RECORDING
        started_at = active.record.started_at
        status_line = f"Recording {active.record.workstream} since {describe_since(started_at, now)}"
        deadline = active.deadline
        if deadline is not None:
            near = now >= deadline - WARNING_BEFORE
            limit = timedelta(minutes=active.record.time_limit_minutes or 0)
            new_stop = deadline + limit
            time_limit = {
                "stops_at": work_blocks.format_timestamp(deadline),
                "near": near,
                # Words and local time are goodall's to write: the helper holds no logic of its own (ADR 0024).
                "keep_for_label": f"For another {describe_duration(limit)}, until {local_clock(new_stop)}",
            }
            if near:
                status_line += f". Stops at {local_clock(deadline)}."
        work_block = {
            "id": active.id,
            "workstream": active.record.workstream,
            "started_at": work_blocks.format_timestamp(started_at),
        }
    elif pause is not None:
        state = PAUSED
        status_line = f"Paused on {pause.workstream} since {describe_since(pause.paused_at, now)}"
        paused_work_block = {
            "id": pause.work_block_id,
            "workstream": pause.workstream,
            "paused_at": work_blocks.format_timestamp(pause.paused_at),
        }

    # The main workstream first, then the others in the eval config's order.
    workstreams = [{"name": settings.main_workstream, "main": True}]
    for workstream in eval_for_this_account.eval_config.workstreams:
        if workstream != settings.main_workstream:
            workstreams.append({"name": workstream, "main": False})

    update = update_offer()

    # Before the first work block the work-blocks folder is not there yet.
    watch_folder = work_blocks.WorkBlockFiles(log_directory).folder
    if not watch_folder.is_dir():
        watch_folder = log_directory

    return {
        "schema_version": ICON_STATE_SCHEMA_VERSION,
        "state": state,
        "status_line": status_line,
        "account_mode": settings.account_mode,
        "work_block": work_block,
        "paused_work_block": paused_work_block,
        "workstreams": workstreams,
        "enabled": {
            # `goodall start` while recording changes nothing, so it is not offered.
            "record_work_block": state != RECORDING,
            "pause": state == RECORDING,
            # While paused, `goodall stop` forgets the pause.
            "stop_recording": state != NOT_RECORDING,
            # A note may be about any moment, in a work block or not.
            "add_note": True,
            # A mistake may be marked in a work block, which it then names, or outside one.
            "mark_mistake": True,
            # The work block page lists work blocks that have ended, whatever is recording now.
            "work_blocks": True,
            # Offered while a time limit applies to the work block that is recording.
            "keep_recording": time_limit is not None,
            "update": update_is_enabled(update, state),
        },
        "time_limit": time_limit,
        "setup": {"usable": True, "reason": None},
        "watch_folder": str(watch_folder),
        "ask_notification_permission": True,
        **hooks_off_keys(),
        "update": update,
    }


def unusable_document(failures: list[Failure]) -> dict[str, object]:
    """The document when goodall cannot be used in this account: the same keys, and nothing to offer.

    No work block can be active while goodall cannot find its eval or write
    to its log directory (ADR 0008), so the state is "not recording".
    There is no folder to watch; the helper asks again on its slow poll.
    """
    update = update_offer()
    reason = CANNOT_RECORD_REASON
    for failure in failures:
        if failure.kind == "local_settings_missing":
            reason = NOT_SET_UP_REASON
    return {
        "schema_version": ICON_STATE_SCHEMA_VERSION,
        "state": NOT_RECORDING,
        "status_line": NOT_RECORDING_LINE,
        "account_mode": None,
        "work_block": None,
        "paused_work_block": None,
        "workstreams": [],
        "enabled": {
            "record_work_block": False,
            "pause": False,
            "stop_recording": False,
            "add_note": False,
            "mark_mistake": False,
            "work_blocks": False,
            "keep_recording": False,
            "update": update_is_enabled(update, NOT_RECORDING),
        },
        "time_limit": None,
        "setup": {"usable": False, "reason": reason},
        "watch_folder": None,
        "ask_notification_permission": False,
        **hooks_off_keys(),
        "update": update,
    }


def update_offer() -> dict[str, object] | None:
    """The `update` key: what the menu offers when a newer goodall exists, else None. Reads one small file."""
    setting = read_check_for_updates()
    if not setting.turned_on:
        # Off by choice, or goodall cannot tell: the kept answer may be stale, and a person who turned the check
        # off should not be offered an update from it.
        return None
    answer = update_check.read_last_answer()
    if answer is None:
        return None
    newest_version = answer.get("newest_version")
    if not isinstance(newest_version, str):
        return None
    newest_numbers = update_check.version_numbers(newest_version, update_check.VERSION_PATTERN)
    installed_numbers = update_check.version_numbers(update_command.installed_version(), update_check.VERSION_PATTERN)
    if newest_numbers is None or installed_numbers is None or newest_numbers <= installed_numbers:
        return None
    if update_command.running_from_every_account_install():
        return {"newest_version": newest_version, "install": EVERY_ACCOUNT_INSTALL, "label": UPDATE_PAGE_LABEL}
    return {
        "newest_version": newest_version,
        "install": HOME_FOLDER_INSTALL,
        "label": f"Update goodall to {newest_version}",
    }


def update_is_enabled(update: dict[str, object] | None, state: str) -> bool:
    """Whether the update item can be chosen now: the page always, `goodall update` only outside a work block."""
    if update is None:
        return False
    if update["install"] == EVERY_ACCOUNT_INSTALL:
        return True
    return state != RECORDING


def hooks_off_keys() -> dict[str, object]:
    """`hooks_off` and `hooks_off_line`, the same whether or not setup is usable."""
    if hook_commands.hooks_are_off():
        return {"hooks_off": True, "hooks_off_line": hook_commands.hooks_off_menu_line()}
    return {"hooks_off": False, "hooks_off_line": None}


def describe_since(moment: datetime, now: datetime) -> str:
    """A moment in this Mac's local time, short enough for a menu: `09:30`, or `Mon 16 Nov, 09:30` on another day."""
    local_moment = moment.astimezone()
    if local_moment.date() == now.astimezone().date():
        return local_moment.strftime("%H:%M")
    return local_moment.strftime("%a %d %b, %H:%M")
