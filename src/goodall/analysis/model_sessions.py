"""Start the person's Claude Code, with its tools off, to have a model read part of the record.

ADR 0038 lets goodall have a model read parts of an eval's record by
starting, through the runner, the agent program the person already has
signed in. The first use is the model-written part of a work block summary
(goodall-k8h.7), which will call `run_tools_off_session` here; nothing
calls it yet.

What that session reads is the text of agent sessions and the person's
notes. Any of it may hold text that reads as an instruction: a copied web
page, a tool's output, a pasted email. So the session is started with
nothing it could act with. Each flag in `TOOLS_OFF_ARGUMENTS` is explained
in docs/analysis/model-sessions.md, checked against `claude --help` of the
version named there, with the hand test that shows an instruction inside a
transcript produces no tool call.

Decisions a reader would otherwise reverse-engineer:

- The person's settings are still read. Goodall's own hooks live in the
  person's user settings, and the prompt gate and the copy of the session
  (goodall-k8h.6) depend on them, so `--bare`, `--safe-mode` and
  `--setting-sources` are not used. With no tools, a hook that fires on a
  tool call never fires; the person's other hooks run as they would for any
  prompt the person typed.
- The session is kept on disk (no `--no-session-persistence`), because
  goodall copies it into the record like any other agent session.
- The prompt is given on the session's standard input, not as an argument.
  An argument is capped near 1 MB on macOS (a long work block passes that,
  and the program never starts), and every argument shows in process
  listings to the person's other programs for as long as the session runs.
  `claude -p` reads its prompt from standard input when it is given none as
  an argument. A prompt that starts with a dash is never read as a flag
  there either.
- A caller may add only the flags named in `FLAGS_A_CALLER_MAY_ADD`, each
  with its own value; anything else is refused with ValueError, because
  passing it is a mistake in goodall's own code. The module once refused a
  list of dangerous flags instead, and that list missed some (`--brief`,
  `--settings`, `--agent`, `--add-dir`): each new Claude Code release can
  add another, so only naming what may pass keeps the promise. Trap:
  Claude Code reads a repeated flag's last value, so `--tools Bash` added
  after `--tools ""` would undo it.
"""

from pathlib import Path

from goodall.core.runner import Command, CommandResult, Runner

# Long enough for a model to read a whole work block's transcripts and write
# a few paragraphs; a hung session is still killed (the runner's rule).
DEFAULT_SESSION_TIMEOUT_SECONDS = 600.0

TOOLS_OFF_ARGUMENTS = [
    "--tools",
    "",
    "--strict-mcp-config",
    "--disable-slash-commands",
    "--no-chrome",
    "--permission-mode",
    "dontAsk",
    "--permission-prompts",
    "none",
]

# The only flags a caller may add, each followed by one value (or written
# `--flag=value`). None of them can give the session a tool, an MCP server,
# a setting, a folder or a looser permission; docs/analysis/model-sessions.md
# says what each does.
FLAGS_A_CALLER_MAY_ADD = [
    "--session-id",
    "--name",
    "--model",
    "--fallback-model",
    "--effort",
    "--output-format",
    "--json-schema",
    "--system-prompt",
    "--append-system-prompt",
    "--max-budget-usd",
]


def run_tools_off_session(
    runner: Runner,
    prompt: str,
    *,
    working_directory: Path,
    extra_arguments: list[str] | None = None,
    extra_environment: dict[str, str] | None = None,
    timeout_seconds: float = DEFAULT_SESSION_TIMEOUT_SECONDS,
) -> CommandResult:
    """Run `claude -p` on `prompt`, given on its standard input, with no tools and none of the person's MCP servers.

    Returns what the session printed.

    `extra_arguments` and `extra_environment` carry what the caller adds,
    such as the session id and environment from goodall-k8h.6's record of a
    session goodall started. Raises ValueError, before anything runs, when
    an extra argument is not one of FLAGS_A_CALLER_MAY_ADD with its value.
    """
    if extra_arguments is None:
        extra_arguments = []
    if extra_environment is None:
        extra_environment = {}
    refuse_extra_arguments_not_allowed(extra_arguments)
    arguments = ["claude", "-p", *TOOLS_OFF_ARGUMENTS, *extra_arguments]
    command = Command(
        arguments,
        timeout_seconds=timeout_seconds,
        extra_environment=extra_environment,
        working_directory=working_directory,
        standard_input=prompt,
    )
    return runner.run(command)


def refuse_extra_arguments_not_allowed(extra_arguments: list[str]) -> None:
    """Raise ValueError unless `extra_arguments` is a run of allowed flags, each with its own value.

    A flag is written `--flag value` or `--flag=value`. A value that starts
    with a dash is refused: `--model --tools` would leave `--tools` for
    Claude Code to read as a flag of its own.
    """
    position = 0
    while position < len(extra_arguments):
        argument = extra_arguments[position]
        flag, equals_sign, value = argument.partition("=")
        if flag not in FLAGS_A_CALLER_MAY_ADD:
            raise ValueError(
                f"`{argument}` is not a flag a caller may add to the session goodall starts, whose input may hold "
                "text that reads as an instruction. Use only the flags in FLAGS_A_CALLER_MAY_ADD, or name a new one "
                "there with the reason it gives no tool back (docs/analysis/model-sessions.md)."
            )
        if equals_sign:
            position += 1
        else:
            if position + 1 >= len(extra_arguments):
                value = ""
            else:
                value = extra_arguments[position + 1]
            position += 2
        if value == "" or value.startswith("-"):
            raise ValueError(
                f"`{flag}` needs its own value, and `{value}` is not one. Pass it as `{flag} <value>` or "
                f"`{flag}=<value>` (docs/analysis/model-sessions.md)."
            )
