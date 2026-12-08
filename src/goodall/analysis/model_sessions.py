"""Start the person's Claude Code, with its tools off, to have a model read part of the record.

ADR 0038 lets goodall have a model read parts of an eval's record by
starting, through the runner, the agent program the person already has
signed in. The first use is the model-written part of a work block summary
(goodall-k8h.7), which calls `run_tools_off_session` here.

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
- The prompt goes last, after `--`, so a prompt that starts with a dash is
  never read as a flag.
- An extra argument that could give a tool back is refused with
  ValueError, because passing one is a mistake in goodall's own code. Trap:
  Claude Code reads a repeated flag's last value, so `--tools Bash` added
  after `--tools ""` would undo the promise.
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

# Flags that would add a tool, an MCP server or a looser permission back.
FLAGS_THAT_GIVE_TOOLS_BACK = [
    "--tools",
    "--allowedTools",
    "--allowed-tools",
    "--mcp-config",
    "--chrome",
    "--permission-mode",
    "--permission-prompts",
    "--permission-prompt-tool",
    "--dangerously-skip-permissions",
    "--allow-dangerously-skip-permissions",
    "--plugin-dir",
    "--plugin-url",
    "--agents",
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
    """Run `claude -p` on `prompt` with no tools and none of the person's MCP servers, and return what it printed.

    `extra_arguments` and `extra_environment` carry what the caller adds,
    such as the session id and environment from goodall-k8h.6's record of a
    session goodall started. Raises ValueError, before anything runs, when
    an extra argument could give a tool back.
    """
    if extra_arguments is None:
        extra_arguments = []
    if extra_environment is None:
        extra_environment = {}
    for argument in extra_arguments:
        refuse_a_flag_that_gives_tools_back(argument)
    arguments = ["claude", "-p", *TOOLS_OFF_ARGUMENTS, *extra_arguments, "--", prompt]
    command = Command(
        arguments,
        timeout_seconds=timeout_seconds,
        extra_environment=extra_environment,
        working_directory=working_directory,
    )
    return runner.run(command)


def refuse_a_flag_that_gives_tools_back(argument: str) -> None:
    """Raise ValueError when `argument` is one of FLAGS_THAT_GIVE_TOOLS_BACK, written alone or as `--flag=value`."""
    flag = argument.split("=", 1)[0]
    if flag in FLAGS_THAT_GIVE_TOOLS_BACK:
        raise ValueError(
            f"`{argument}` could give the session goodall starts a tool back, and its input may hold text that "
            "reads as an instruction. Leave it out (docs/analysis/model-sessions.md)."
        )
