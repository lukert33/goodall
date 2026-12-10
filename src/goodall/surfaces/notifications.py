"""Notifications: telling the person when a work block is started or stopped in the background.

Called by goodall.capture.work_block_commands. A background start or stop is one
made by something other than the person's own command (ADR 0021): signing
in or out, a script or schedule, or goodall ending a work block by itself.
That is the one moment the person does not already know what goodall is
doing, so each shows exactly one notification. A start or stop the person
typed, or chose from the menu bar icon, shows none.

How goodall knows a start or stop is "background":

- Signing in and out, and scripts and schedules, say so. They run
  `goodall start`, `goodall stop` or `goodall pause` with `--background`
  and a reason (`BACKGROUND_STARTS`, `BACKGROUND_STOPS`,
  `BACKGROUND_PAUSES`). `goodall sign-in`, which the first-run script
  runs at every sign-in (goodall.setup.sign_in), starts with `sign-in`. Nothing
  passes `sign-out` yet: whether anything can run dependably at sign-out
  waits for the hand test (`goodall-ayy.11`).
- Goodall's own endings count without being told. Settling
  (goodall.capture.work_block_commands.settle), which `goodall start`, `stop`,
  `pause` and `status` all do first, closes a work block left idle past the
  idle limit (an inferred end) and one whose marker it cannot read (an
  abnormal end). Each of those shows a notification even when the command
  was typed, because the person chose that command, not the closing, and
  when the command came from the menu bar icon nobody sees its output.
  Those are every place goodall ends a work block today; the automatic
  timeout (`goodall-fs9.30`) will be another.
- The menu bar icon's items run plain `goodall start --workstream NAME`
  and `goodall stop`, never `--background`: a click is the person's own
  command.

How a notification reaches the screen (compared 2026-11-27):

- It is shown by the menu bar icon's helper, so it appears under goodall's
  own name and macOS's permission for it belongs to the one bundle,
  `io.github.lukert33.goodall`, installed at `/Applications/goodall.app`
  (ADR 0024). Never by `osascript`, which shows it as Script Editor's.
- Goodall runs the helper's program directly, through the runner, as a
  second short-lived process of the same bundle:
  `.../goodall.app/Contents/MacOS/goodall-menu-bar-icon --notify TITLE BODY`.
  That process posts the notification and exits; it never draws an icon,
  so it works the same whether or not the icon is running. Its exit code
  says what happened, so a notification that was not shown becomes a
  warning with the reason.
- Rejected: `open -g /Applications/goodall.app --args --notify ...`. `open`
  hands `--args` only to an instance it launches; an instance already
  running gets nothing (open(1), and seen on this Mac). `open -n` does
  launch a second instance with the arguments, but `open` returns before
  the helper has tried, so goodall could never tell the person that the
  notification failed. It is the fallback if a directly run helper turns
  out not to be allowed to post.
- Rejected: a file in the folder the running icon watches. It reaches no
  one while the icon is not running, which is exactly when a sign-in start
  happens, and the helper would have to read, show and delete files,
  which is logic in the Swift.

What was and was not seen on a Mac (2026-11-27, a development account,
builds in a scratch folder, nothing installed): `open --args` to a running
instance delivered nothing; `open -n` started a second instance with the
arguments and exited 0 whatever the helper did; the helper run directly
read its own bundle identifier, drew no icon, and exited with the code
for "macOS has not asked yet", as an `open -n` launch of the same build
also reported. Not seen: a notification actually shown by a directly run
helper, because that needs the person to answer macOS's question first,
and a test must not ask it for the real bundle. Also open: whether an
ad-hoc signed rebuild keeps a permission given to the build before it, and
anything in `/Applications` or a standard account.

One notification is not about a start or stop (ADR 0021, consequence of
2026-12-01): when `goodall start`, typed or chosen from the menu bar icon,
leaves this account's ActivityWatch not recording
(goodall.capture.activitywatch_running), it shows "ActivityWatch is not recording".
The menu shows only commands that failed, and this start succeeded, so a
warning in its output would reach nobody who clicked. Goodall cannot tell a
click from a typed command, so a typed one shows it too, beside the same
warning in the terminal.

Two notifications are about a note, not a work block: "Note not saved"
and "Note not committed", from the note form (goodall.surfaces.note_form, `goodall
annotate --page`). The form's command usually runs from the menu bar
icon's Add note… item, where nobody sees its output until it ends, up to
an hour later, and the page cannot show goodall's answer (ADR 0012). So
when goodall refuses what the form saved, a notification is the one place
the person learns that, and why, while the form is still open to correct.
A typed `goodall annotate --page` shows it too, beside the terminal's own
message, for the same reason as ActivityWatch's: goodall cannot tell a
click from a typed command. Two more, "Mistake not saved" and "Mistake not
committed", do the same for the mistake form behind Mark mistake…
(goodall.surfaces.mistake_form, `goodall mistake mark --page`).

Everything the person reads is decided here: the title ("Recording
started", "Recording stopped" or "ActivityWatch is not recording"), and a
body giving the workstream and the reason. No word of it is "eval" (ADR 0021). The notification asks nothing
and has no buttons. The first-time question macOS asks for permission is
macOS's own; the helper asks for it when it starts and goodall says setup
is usable (goodall.surfaces.icon_state, `ask_notification_permission`), never here,
because a background moment is one the person may not be watching, and a
dismissed question counts as "no" for good.

Nothing here can stop a work block from starting or ending: by the time a
notification is asked for, the work block has started or ended, and one
that is not shown is a warning (`notification_not_shown_failure`). That
includes a Mac with no helper installed: the warning is shown even when a
typed command has already said in the terminal that goodall closed a work
block, so that "goodall never ends a work block without telling you" is
never quietly untrue.
"""

from dataclasses import dataclass

from goodall.capture import records
from goodall.core.runner import Command, CommandOutcome, Runner
from goodall.core.terminal import Failure
from goodall.surfaces import menu_bar_icon

# The helper's program inside goodall.app, as Info.plist's CFBundleExecutable names it.
HELPER_PROGRAM = "Contents/MacOS/goodall-menu-bar-icon"

# The argument that tells the helper to show one notification and exit.
NOTIFY_ARGUMENT = "--notify"

# What the helper's exit code means in `--notify` mode (menu-bar-icon/main.swift).
SHOWN = 0
NOT_ALLOWED = 3
NOT_ASKED_YET = 4

# The helper waits a few seconds for macOS at most twice; this is the limit on the whole.
NOTIFY_TIMEOUT_SECONDS = 15.0

NOTE_NOT_SAVED = "Note not saved"
NOTE_NOT_COMMITTED = "Note not committed"

# Why the note form's note was not saved, by the kind of the failure that
# stopped it, in words for a notification: no paths, no "eval". Each is a
# problem the person can fix on the form, which goodall keeps waiting on
# (goodall.surfaces.note_form.FIXABLE_ON_THE_FORM).
NOTE_REFUSAL_REASONS = {
    "record_refused": "It looks like it holds a secret, such as an API key, and goodall refuses a note that does.",
    "note_text_empty": "It has no text.",
    "note_text_too_long": "It is too long for a note.",
    "note_form_moment_later": "The moment it is about is later than when you opened the form.",
}

# Why, for a failure the person cannot fix on the form. These end the form's
# command, so the body points at where the full message is: the menu bar
# icon's log, which the icon writes as soon as the command ends, or the same
# command run in Terminal. Any kind not listed is a problem with the record
# repo (it cannot be found, read or committed to).
NOTE_FAILURE_REASONS = {
    "note_file_unreadable": "goodall could not read the file the note form saved.",
}
NOTE_FAILURE_REASON_OTHERWISE = "goodall could not put it in the record repo."

MISTAKE_NOT_SAVED = "Mistake not saved"
MISTAKE_NOT_COMMITTED = "Mistake not committed"

# Why the mistake form's mistake was not marked, by the kind of the failure
# that stopped it, as NOTE_REFUSAL_REASONS does for the note form. Each is a
# problem the person can fix on the form, which goodall keeps waiting on
# (goodall.surfaces.mistake_form.FIXABLE_ON_THE_FORM).
MISTAKE_REFUSAL_REASONS = {
    "record_refused": "It looks like it holds a secret, such as an API key, and goodall refuses a mistake that does.",
    "mistake_text_empty": "It has no text.",
    "mistake_text_too_long": "It is too long.",
}

# Why, for a failure the person cannot fix on the mistake form. Any kind not
# listed is a problem with the record repo.
MISTAKE_FAILURE_REASONS = {
    "mistake_file_unreadable": "goodall could not read the file the mistake form saved.",
}

PAGE_EDIT_NOT_SAVED = "Edit not saved"
SUMMARY_WRITTEN = "Summary written"
SUMMARY_NOT_WRITTEN = "Summary not written"

# Why an edit from the work blocks page was not saved, for the failures the
# person can put right on the page and save again
# (goodall.surfaces.retrospective.FIXABLE_ON_THE_PAGE). It adds "nothing to
# change" to the mistake form's reasons, since a change can be empty.
PAGE_EDIT_REFUSAL_REASONS = {
    **MISTAKE_REFUSAL_REASONS,
    "mistake_nothing_to_change": "It changes nothing.",
}

# Where the menu bar icon writes what a command that failed printed
# (menu-bar-icon/main.swift, docs/surfaces/menu-bar-icon.md).
MENU_BAR_ICON_LOG = "~/Library/Logs/goodall/menu-bar-icon.log"

RECORDING_STARTED = "Recording started"
RECORDING_STOPPED = "Recording stopped"
RECORDING_STOPS_SOON = "Recording stops soon"
ACTIVITYWATCH_NOT_RECORDING = "ActivityWatch is not recording"

# The button on the time limit warning, by the name the helper knows it by.
KEEP_RECORDING_BUTTON = "keep-recording"

# The reasons a command may give with --background, and the words the body
# gives for each. A start, a stop and a pause each have their own, because
# signing in starts and signing out stops.
SIGN_IN = "sign-in"
SIGN_OUT = "sign-out"
SCRIPT = "script"
BACKGROUND_STARTS = {SIGN_IN: "because you signed in", SCRIPT: "started by a script or schedule"}
BACKGROUND_STOPS = {SIGN_OUT: "because you signed out", SCRIPT: "stopped by a script or schedule"}
BACKGROUND_PAUSES = {SCRIPT: "paused by a script or schedule"}


@dataclass(frozen=True)
class Notification:
    """One notification: its title, and the body under it."""

    title: str
    body: str
    # The name of a button the helper puts on the notification, or None for
    # none. Today only KEEP_RECORDING_BUTTON: the helper registers it by name
    # (menu-bar-icon/main.swift) and runs goodall keep-recording when it is
    # chosen.
    button: str | None = None

    @property
    def what_it_said(self) -> str:
        """What the notification said, as the warning puts it when it could not be shown: `recording started`.

        The title's first letter is made lowercase to fit inside a sentence,
        except when its first word is a name with capitals of its own, such
        as ActivityWatch.
        """
        first_word = self.title.split()[0]
        if first_word[1:] != first_word[1:].lower():
            return self.title
        return self.title[0].lower() + self.title[1:]


def background_start(workstream: str, reason: str) -> Notification:
    """The notification for a work block started by signing in or by a script."""
    return Notification(RECORDING_STARTED, f"On {workstream}, {BACKGROUND_STARTS[reason]}.")


def background_stop(workstream: str, reason: str) -> Notification:
    """The notification for a work block stopped by signing out or by a script."""
    return Notification(RECORDING_STOPPED, f"On {workstream}, {BACKGROUND_STOPS[reason]}.")


def background_pause(workstream: str, reason: str) -> Notification:
    """The notification for a work block paused by a script. A pause ends the work block, so it is a stop."""
    return Notification(RECORDING_STOPPED, f"On {workstream}, {BACKGROUND_PAUSES[reason]}.")


def closed_when_idle(workstream: str, idle_limit: str, last_activity: str) -> Notification:
    """The notification for a work block goodall closed at its last heartbeat (an inferred end).

    `idle_limit` and `last_activity` come already worded, as the terminal
    says them, so the two never disagree.
    """
    return Notification(
        RECORDING_STOPPED,
        f"On {workstream}. Nothing happened for more than {idle_limit}, so goodall stopped recording at the "
        f"last activity, {last_activity}.",
    )


def closed_at_time_limit(workstream: str, time_limit: str, deadline: str) -> Notification:
    """The notification for a work block goodall ended at its time limit (end state `timed_out`, ADR 0021).

    `time_limit` and `deadline` come already worded, as the terminal says
    them, so the two never disagree.
    """
    return Notification(
        RECORDING_STOPPED,
        f"On {workstream}. The work block reached its time limit of {time_limit}, so goodall stopped recording at "
        f"{deadline}. Start a new work block to keep recording.",
    )


def time_limit_near(workstream: str, time_limit: str, deadline: str) -> Notification:
    """The warning a few minutes before a work block reaches its time limit (goodall.capture.time_limit_check).

    `time_limit` and `deadline` come already worded, as the stopped
    notification words them. It carries a Keep recording button, which the
    helper answers by running `goodall keep-recording`
    (goodall.capture.keep_recording_command, which adds the time limit
    again), and the body names the command too, for a banner whose buttons
    macOS hides until it is expanded.
    """
    return Notification(
        RECORDING_STOPS_SOON,
        f"On {workstream}. The work block reaches its time limit of {time_limit} at {deadline}, and goodall stops "
        "recording then. To keep recording past it, choose Keep recording, or run goodall keep-recording.",
        button=KEEP_RECORDING_BUTTON,
    )


def closed_when_unreadable(workstream: str) -> Notification:
    """The notification for a work block goodall closed because it could not read its marker (an abnormal end)."""
    opening = f"On {workstream}."
    if workstream == records.UNKNOWN_WORKSTREAM:
        opening = "Workstream unknown."
    return Notification(
        RECORDING_STOPPED,
        f"{opening} goodall could not read what it was recording, so it stopped. Run goodall status in Terminal "
        "for details.",
    )


def activitywatch_not_recording(workstream: str) -> Notification:
    """The notification for a `goodall start` that left ActivityWatch not recording (ADR 0021, 2026-12-01).

    Shown for typed starts and menu bar icon starts alike, because goodall
    cannot tell them apart and the icon's menu shows no warnings. The
    details stay in the terminal's warning; the notification only points
    there.
    """
    return Notification(ACTIVITYWATCH_NOT_RECORDING, f"On {workstream}. Run goodall start in Terminal for details.")


def note_not_saved(failure_kind: str) -> Notification:
    """The notification for a note from the note form that goodall did not save, whatever stopped it.

    The owner's decision on lukert33/goodall#119: every failure that leaves
    the note unwritten shows this, so the person never has to wonder.
    `failure_kind` is the kind of the failure that stopped it. The kinds in
    NOTE_REFUSAL_REASONS keep goodall waiting for a corrected note; any
    other ends the form's command, so the body says why in a few words and
    where the full message is. A note written but not committed has its
    own notification (`note_not_committed`): it is on disk, and "not
    saved" would lead the person to write it twice.
    """
    reason = NOTE_REFUSAL_REASONS.get(failure_kind)
    if reason is None:
        failure_reason = NOTE_FAILURE_REASONS.get(failure_kind, NOTE_FAILURE_REASON_OTHERWISE)
        return Notification(
            NOTE_NOT_SAVED,
            f"{failure_reason} Copy your note from the form. The full message is in {MENU_BAR_ICON_LOG}, or run "
            "goodall annotate --page in Terminal to see it.",
        )
    return Notification(
        NOTE_NOT_SAVED, f"{reason} Change it on the form, which is still open, and press Save note again."
    )


def note_not_committed() -> Notification:
    """The notification for a note from the note form written into the record repo that git would not commit."""
    return Notification(
        NOTE_NOT_COMMITTED,
        "Your note is in the record repo, but git would not commit it. Run git status in the record repo to see it.",
    )


def mistake_not_saved(failure_kind: str) -> Notification:
    """The notification for a mistake from the mistake form that goodall did not mark, whatever stopped it.

    The same rule as `note_not_saved`: the kinds in MISTAKE_REFUSAL_REASONS
    keep goodall waiting for a corrected mistake; any other ends the form's
    command, so the body says why in a few words and where the full message
    is. A mistake left in the record repo but not committed has its own
    notification (`mistake_not_committed`), so the person does not mark it
    twice.
    """
    reason = MISTAKE_REFUSAL_REASONS.get(failure_kind)
    if reason is None:
        failure_reason = MISTAKE_FAILURE_REASONS.get(failure_kind, NOTE_FAILURE_REASON_OTHERWISE)
        return Notification(
            MISTAKE_NOT_SAVED,
            f"{failure_reason} Copy your words from the form. The full message is in {MENU_BAR_ICON_LOG}, or run "
            "goodall mistake mark --page in Terminal to see it.",
        )
    return Notification(
        MISTAKE_NOT_SAVED, f"{reason} Change it on the form, which is still open, and press Save mistake again."
    )


def page_edit_not_saved(failure_kind: str) -> Notification:
    """The notification for an edit from the work blocks page that goodall did not save, whatever stopped it.

    The page has its own buttons (Mark mistake, Save changes) and a change
    or a restore is not a mark, so it cannot reuse `mistake_not_saved`,
    whose words are for the mistake form. goodall keeps waiting for the
    page's next save either way; a failure the person cannot fix on the page
    says so, and where its full message is: the Terminal running
    `goodall summary`, where it is printed.
    """
    reason = PAGE_EDIT_REFUSAL_REASONS.get(failure_kind)
    if reason is None:
        failure_reason = MISTAKE_FAILURE_REASONS.get(failure_kind, NOTE_FAILURE_REASON_OTHERWISE)
        return Notification(
            PAGE_EDIT_NOT_SAVED,
            f"{failure_reason} The work blocks page still holds your words. The full message is in the Terminal "
            "window running goodall summary.",
        )
    return Notification(
        PAGE_EDIT_NOT_SAVED,
        f"{reason} Change it on the work blocks page, which is still open, and press Mark mistake or Save changes "
        "again.",
    )


def summary_written() -> Notification:
    """The notification for a model-written summary kept after the work blocks page asked for it.

    The person is looking at the browser while a model reads the work block,
    which takes a while, so this says when to look again.
    """
    return Notification(
        SUMMARY_WRITTEN, "A model wrote a summary of the work block. Reload the work blocks page to read it."
    )


def summary_not_written(reason: str) -> Notification:
    """The notification for a summary the work blocks page asked for that goodall did not write.

    `reason` is goodall's own few words (never the model's or the person's),
    and the full message is in the Terminal window running goodall summary.
    """
    return Notification(
        SUMMARY_NOT_WRITTEN,
        f"{reason} Nothing was kept. The full message is in the Terminal window running goodall summary.",
    )


def mistake_not_committed() -> Notification:
    """The notification for a mistake from the mistake form left in the record repo that git would not commit."""
    return Notification(
        MISTAKE_NOT_COMMITTED,
        "Your mistake is in the record repo, but git would not commit it. Run git status in the record repo to see it.",
    )


def show(runner: Runner, notification: Notification) -> Failure | None:
    """Ask the menu bar icon's helper to show `notification`; a warning when it was not shown, else None."""
    helper = menu_bar_icon.installed_helper()
    if helper is None:
        return notification_not_shown_failure(notification, "the menu bar icon is not installed on this Mac")
    arguments = [str(helper / HELPER_PROGRAM), NOTIFY_ARGUMENT, notification.title, notification.body]
    if notification.button is not None:
        arguments.append(notification.button)
    result = runner.run(Command(arguments, timeout_seconds=NOTIFY_TIMEOUT_SECONDS))
    if result.succeeded:
        return None
    if result.outcome == CommandOutcome.COMPLETED and result.exit_code == NOT_ALLOWED:
        return notifications_not_allowed_failure(notification)
    if result.outcome == CommandOutcome.COMPLETED and result.exit_code == NOT_ASKED_YET:
        return notifications_not_asked_yet_failure(notification)
    problem = result.problem
    assert problem is not None
    return notification_not_shown_failure(notification, problem)


def notification_not_shown_failure(notification: Notification, problem: str) -> Failure:
    """The warning for a notification that could not be shown. What the command did is as it said regardless."""
    return Failure(
        kind="notification_not_shown",
        what_happened=f"goodall could not show a notification that {notification.what_it_said}: {problem}.",
        why=(
            "goodall shows one whenever recording starts or stops without your own command, when ActivityWatch "
            "is not recording at a start, and when a note or a mistake saved on one of its forms is not recorded. "
            "This one did not appear. Everything else is as this command says."
        ),
        what_to_do_next=(
            "Run goodall status to see whether goodall is recording. If the menu bar icon is not installed, ask "
            "whoever set up goodall on this Mac to install it."
        ),
        commands_to_try=("goodall status",),
    )


def notifications_not_asked_yet_failure(notification: Notification) -> Failure:
    """The warning for a notification macOS would not show because it has not asked the person yet.

    macOS asks when the menu bar icon first starts once goodall is set up
    (goodall.surfaces.icon_state). Until then goodall is not listed in System
    Settings, so the next step is to bring the icon back, not to go there.
    """
    return Failure(
        kind="notification_not_shown",
        what_happened=(
            f"goodall could not show a notification that {notification.what_it_said}: macOS has not yet asked "
            "whether goodall may show notifications."
        ),
        why=(
            "macOS asks once, when the menu bar icon first starts after goodall is set up. Until you answer, you "
            "are not told when recording starts or stops without your own command. Everything else is as "
            "this command says."
        ),
        what_to_do_next=(
            "Run goodall start, which brings the menu bar icon back, and choose Allow when macOS asks. Run goodall "
            "status to see whether goodall is recording."
        ),
        commands_to_try=("goodall status",),
    )


def notifications_not_allowed_failure(notification: Notification) -> Failure:
    """The warning for a notification macOS would not show, because goodall is not allowed to show any."""
    return Failure(
        kind="notification_not_shown",
        what_happened=(
            f"goodall could not show a notification that {notification.what_it_said}: macOS is not letting goodall "
            "show notifications."
        ),
        why=(
            "macOS asks once whether goodall may show notifications, and a question that was dismissed or left "
            "unanswered counts as no. Without them you are not told when recording starts or stops without your "
            "own command. Everything else is as this command says."
        ),
        what_to_do_next=(
            "Open System Settings > Notifications > goodall and turn on Allow notifications. Run goodall status to "
            "see whether goodall is recording."
        ),
        commands_to_try=("goodall status",),
    )
