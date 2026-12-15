"""`goodall feedback`: open GitHub's new-issue page for goodall in the browser.

Called by goodall.command_line.feedback_command. A person who hits a problem
reaches the issue form in one step, and failure messages elsewhere can say
"run goodall feedback".

Design decisions a reader would otherwise reverse-engineer:
- Goodall makes no network call of its own (invariant 9): it asks macOS to
  `open` an address, through the runner, and the browser does the rest.
- The address is a fixed string. An address is kept in browser history and in
  server logs, so nothing from the record repo, the log directory, a
  transcript or this Mac goes into it, not even the version.
- A failed open is exit 1 that gives the address, so the person can open it
  by hand.
"""

from goodall.core import exit_codes
from goodall.core.runner import Command, Runner
from goodall.core.terminal import Failure, Terminal

NEW_ISSUE_ADDRESS = "https://github.com/lukert33/goodall/issues/new/choose"


def run_feedback(terminal: Terminal, runner: Runner, as_json: bool) -> int:
    """Open the new-issue page and say what happened; return the exit code."""
    problem = runner.run(Command(["open", NEW_ISSUE_ADDRESS])).problem
    if problem is None:
        if as_json:
            terminal.write_json({"url": NEW_ISSUE_ADDRESS, "opened": True})
        else:
            terminal.show_paragraph(f"Opened GitHub's new-issue page for goodall in your browser: {NEW_ISSUE_ADDRESS}")
            terminal.show_paragraph("Nothing from your record was attached.")
        return exit_codes.SUCCESS
    failure = Failure(
        kind="feedback_page_not_opened",
        what_happened=f"Goodall could not open GitHub's new-issue page in your browser ({problem}).",
        why="Goodall asks macOS to open the address, and macOS did not.",
        what_to_do_next=f"Open {NEW_ISSUE_ADDRESS} in your browser yourself. Nothing from your record is needed.",
    )
    if as_json:
        terminal.write_json({"url": NEW_ISSUE_ADDRESS, "opened": False, "failures": [failure.as_json()]})
    else:
        terminal.show_failure(failure)
    return exit_codes.ERROR
