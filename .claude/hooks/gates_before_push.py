#!/usr/bin/env python3
"""Claude Code hook: run the quick quality gates before an agent's `git push`.

Why this exists. AGENTS.md ("Testing") asks for four quality gates to pass
before a change is handed over. Agents have pushed branches that failed ruff
and mypy, found out from CI minutes later, and left a pull request that could
not merge when their session ended. Three of the four gates take seconds, so
this hook runs them at the moment of the push and refuses it with what they
said.

Who calls it. Claude Code, through `.claude/settings.json`, as a PreToolUse
hook on Bash, with the hook's JSON on standard input. If the command holds a
`git push` and a gate fails, it exits 2 with the reason on standard error;
Claude Code blocks the command and shows the agent the reason.

Design decisions a reader would otherwise have to reverse-engineer:

- `uv run pytest` is not run here. It takes minutes (goodall-6yz), longer
  than a hook may hold up a command, and AGENTS.md ("Git") lets an agent
  push work whose tests still fail as a draft pull request. A line that
  fails ruff or mypy is never worth pushing, so those are refused outright.
  The refusal names pytest so the agent runs it too.
- The gates read the files as they are on disk in the checkout the push
  runs in, not the commits being pushed. A fix that is made and not yet
  committed therefore passes here and still fails in CI. That is rare, and
  checking out the pushed commits elsewhere would cost more than the hook
  saves.
- A checkout with no `pyproject.toml` at its top is left alone: a
  `screenshots-` branch (AGENTS.md, "Git") holds images only.
- When a gate cannot be run at all (no `uv`, or it does not finish) the
  push is allowed. A broken check must not stop all work, and CI runs the
  same gates.
- Finding the `git push` in a Bash command is the work of
  `branch_merge_status.py`, the hook beside this one, which already follows
  `cd` and `git -C`. It is imported from there so the two hooks never
  disagree about where a push happens.
- Standard library only, and it calls `subprocess` directly. This file is
  repository tooling that runs before the `goodall` package is importable, so
  the package's runner gateway (AGENTS.md invariant 9) does not apply to it.
"""

from __future__ import annotations

import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

# The hooks folder is not a package, so the hook beside this one is found by
# putting the folder on the import path.
sys.path.insert(0, str(Path(__file__).resolve().parent))

import branch_merge_status  # noqa: E402

EXIT_ALLOW = 0
# Claude Code treats exit code 2 from a PreToolUse hook as "block this tool
# call and show standard error to the agent".
EXIT_BLOCK = 2

GATE_TIMEOUT_SECONDS = 90
# How much of a gate's output the agent is shown. The first lines name the
# files and the rules; the full output is one command away.
LINES_OF_OUTPUT_SHOWN = 30

QUICK_GATES = [
    ["uv", "run", "ruff", "check", "."],
    ["uv", "run", "ruff", "format", "--check", "."],
    ["uv", "run", "mypy"],
]
SLOW_GATE = "uv run pytest"


@dataclass
class GateFailure:
    """One gate that ran and found problems."""

    command: str
    output: str


def top_of_checkout(directory: Path) -> Path | None:
    """The top folder of the git checkout that holds `directory`, or None if there is none."""
    succeeded, output, _problem = branch_merge_status.run_command(
        ["git", "rev-parse", "--show-toplevel"], directory, branch_merge_status.GIT_TIMEOUT_SECONDS
    )
    if not succeeded or not output.strip():
        return None
    return Path(output.strip())


def run_gate(gate: list[str], checkout: Path) -> GateFailure | None:
    """Run one gate. Returns its failure, or None when it passed or could not be run."""
    try:
        completed = subprocess.run(
            gate, cwd=checkout, capture_output=True, text=True, timeout=GATE_TIMEOUT_SECONDS, check=False
        )
    except (OSError, subprocess.TimeoutExpired):
        # No `uv`, or a gate that hangs: not a failure of the code being pushed.
        return None
    if completed.returncode == 0:
        return None
    lines = (completed.stdout + completed.stderr).strip().splitlines()
    shown = lines[:LINES_OF_OUTPUT_SHOWN]
    if len(lines) > len(shown):
        shown.append(f"... and {len(lines) - len(shown)} more lines.")
    return GateFailure(command=" ".join(gate), output="\n".join(shown))


def failures_in(checkout: Path) -> list[GateFailure]:
    """Run every quick gate, so the agent sees all that is wrong in one refusal."""
    failures: list[GateFailure] = []
    for gate in QUICK_GATES:
        failure = run_gate(gate, checkout)
        if failure is not None:
            failures.append(failure)
    return failures


def refusal(checkout: Path, failures: list[GateFailure]) -> str:
    parts = [f'Blocked `git push`: a quality gate fails in {checkout} (AGENTS.md, "Testing").']
    for failure in failures:
        parts.append(f"\n`{failure.command}` said:\n{failure.output}")
    parts.append(
        "\nFix what it found, commit, and push again. `uv run ruff format .` fixes formatting by itself. "
        f"This hook does not run `{SLOW_GATE}`, which takes minutes: run it yourself before the pull "
        "request is marked ready."
    )
    return "\n".join(parts)


def main() -> int:
    hook_input = branch_merge_status.read_hook_input()
    tool_input = hook_input.get("tool_input")
    if not isinstance(tool_input, dict):
        return EXIT_ALLOW
    bash_command = tool_input.get("command")
    if not isinstance(bash_command, str):
        return EXIT_ALLOW

    starting_directory = branch_merge_status.directory_from_hook_input(hook_input)
    checked: set[Path] = set()
    for call in branch_merge_status.find_guarded_git_calls(bash_command, starting_directory):
        if call.subcommand != "push":
            continue
        checkout = top_of_checkout(call.directory)
        if checkout is None or checkout in checked:
            continue
        checked.add(checkout)
        if not (checkout / "pyproject.toml").is_file():
            continue
        failures = failures_in(checkout)
        if failures:
            print(refusal(checkout, failures), file=sys.stderr)
            return EXIT_BLOCK
    return EXIT_ALLOW


if __name__ == "__main__":
    sys.exit(main())
