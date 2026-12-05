"""A pretend `ls -lde`, for tests of what an access control list lets other accounts do.

`goodall.setup.administrator_install.describe_protection` asks `ls -lde`
(read only) for the listing of a file and every folder above it, because an
access control list can let another account write where the permission bits
say nobody can. A test cannot rely on the real listing: tests run on Linux as
well as macOS, and a temporary folder's real folders above it are the
machine's own. So a test scripts the listing with `script_listing`.
"""

from goodall.core.fake_runner import FakeRunner, ScriptedAnswer
from goodall.core.runner import Command, CommandOutcome

# An entry macOS puts on many of its own folders; it takes a right away, so it must not be reported.
HARMLESS_ENTRY = " 0: group:everyone deny delete"
GROUP_MAY_WRITE_ENTRY = " 0: group:staff allow list,search,add_file,add_subdirectory,delete_child"
USER_MAY_WRITE_ENTRY = " 0: user:ada allow read,write,append"


def script_listing(runner: FakeRunner, entries: dict[str, list[str]] | None = None) -> None:
    """Make `ls -lde` list every path it is given, with the access control list entries `entries` gives it.

    `entries` maps a path, as a string, to its entry lines, such as
    `GROUP_MAY_WRITE_ENTRY`. A path not in it has none.
    """
    entries = entries or {}

    def respond(command: Command) -> ScriptedAnswer:
        lines = []
        for path in command.arguments[2:]:
            lines.append(f"drwxr-xr-x  3 root  wheel  96 Aug 30 14:20 {path}")
            lines.extend(entries.get(path, []))
        return ScriptedAnswer(outcome=CommandOutcome.COMPLETED, exit_code=0, standard_output="\n".join(lines) + "\n")

    runner.answer_with("ls", respond)
