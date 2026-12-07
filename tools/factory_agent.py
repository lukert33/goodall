"""Ask an agent for one judgment, and read its answer as JSON.

Why this exists. The factory (ADR 0035) is a plain script around a few
judgments only an agent can make: which seat's charter covers an issue, and
whether a pull request should merge. This module asks one such question and
hands back the answer, so the scripts that use it hold no detail of how an
agent is started.

Who calls it. `tools/factory_router.py`, and the factory's other parts as
they are built.

Design decisions a reader would otherwise have to reverse-engineer:

- The agent is Claude Code in print mode (`claude -p`), with the question on
  standard input, so a long question never meets a limit on the length of a
  command line and needs no quoting.
- The agent is a helper, like a subagent: it holds no seat (ADR 0032). It is
  started in an empty temporary folder, outside the repository, so that the
  repository's own hooks, which would wake a seat for it, do not run.
- It is given no tools (`--tools ""`). What it reads is the text of an issue
  or a diff, which anyone may have written, so it must be able to do nothing
  but answer. The caller checks every field of the answer before acting on it.
- It runs under whichever `python3` the caller finds, which on a Mac may be
  an old one, so it avoids newer syntax and library names.
- Standard library only, and it calls `subprocess` directly. This file is
  repository tooling, not part of the `goodall` package, so the package's
  runner gateway (AGENTS.md invariant 9) does not apply to it.
"""

from __future__ import annotations

import json
import subprocess
import tempfile

# The model that makes the factory's judgments. An alias, so that it follows
# Claude Code to the newest model of that name.
JUDGING_MODEL = "sonnet"
AGENT_TIMEOUT_SECONDS = 300


def ask(question: str) -> tuple[bool, str, str]:
    """Ask the agent one question. Returns (it answered, its answer or what went wrong, the model that answered).

    The model is the one Claude Code reports having used (`modelUsage` in its reply), not `JUDGING_MODEL`:
    an alias follows Claude Code to a newer model. It is "" when the reply does not name one.
    """
    arguments = ["claude", "-p", "--output-format", "json", "--model", JUDGING_MODEL, "--tools", ""]
    with tempfile.TemporaryDirectory(prefix="goodall-factory-") as empty_folder:
        try:
            completed = subprocess.run(
                arguments,
                input=question,
                capture_output=True,
                text=True,
                cwd=empty_folder,
                timeout=AGENT_TIMEOUT_SECONDS,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as error:
            return False, f"the agent could not be asked ({error})", ""

    if completed.returncode != 0:
        complaint = completed.stderr.strip() or "no reason given"
        return False, f"the agent did not answer ({complaint})", ""
    try:
        reply = json.loads(completed.stdout)
    except json.JSONDecodeError:
        return False, "the agent's reply was not the JSON that `claude -p --output-format json` gives", ""
    if not isinstance(reply, dict) or reply.get("is_error") or not isinstance(reply.get("result"), str):
        return False, "the agent's reply held no answer", ""
    return True, reply["result"], model_in(reply)


def model_in(reply: dict[str, object]) -> str:
    """The model a `claude -p --output-format json` reply says did the work, or "" when it names none."""
    usage = reply.get("modelUsage")
    if isinstance(usage, dict):
        for model in usage:
            return str(model)
    return ""


def json_object_in(answer: str) -> dict[str, object] | None:
    """The JSON object in an agent's answer, or None when there is not exactly one to read.

    An agent asked for JSON alone often wraps it in a code block or adds a
    sentence, so this reads from the first `{` to the last `}`.
    """
    start = answer.find("{")
    end = answer.rfind("}")
    if start == -1 or end < start:
        return None
    try:
        found = json.loads(answer[start : end + 1])
    except json.JSONDecodeError:
        return None
    if not isinstance(found, dict):
        return None
    return found
