# The insights command in an agent's shell: findings of a spike

Written 2026-12-16 for Beads `goodall-4ev6.11.4` ("Spike: how the insights
command waits for its page, fits agent output limits, and runs in agent
sandboxes"). The command itself is `goodall-4ev6.11.8` ("The insights
command: hand an agent the redacted words of approved sessions for a range
of days") and its page is `goodall-4ev6.11.6` ("The insights command's
approval page"). ADR 0048 is the decision both build.

The insights command is run by an agent, from that agent's own shell tool.
Each agent app decides how long that shell may run a command, how much of
its output the model sees, and what the command may read, write and open.
This doc says what each app allows, so the command is built to fit.

Each answer says where it comes from:

- **documented**: the app's official documentation, linked;
- **source**: the app's own source code, linked (Codex is open source);
- **hand-tested**: run on this Mac on 2026-12-16, in a Claude Code 2.1.326
  session, with no Claude Code sandbox turned on; for Codex, run the same
  day with `codex exec` 0.177.1 (the command line bundled inside the
  ChatGPT app), in a scratch git folder, with the Claude Code marks removed
  from its environment and Codex's own sandbox in its `read-only` and
  `workspace-write` modes (Beads `goodall-4ev6.11.9`);
- **unknown**: neither, with the safe fallback goodall takes.

## Q1. How the command waits for the page's answer

Goodall's pages answer by a file the browser saves to `~/Downloads`, and
goodall looks for it once a second for up to 60 minutes
(`WAIT_LIMIT_SECONDS` in `src/goodall/surfaces/pages.py`). A person may
take minutes to read the page.

| App | What happens to a command that runs long | Source |
|---|---|---|
| Claude Code | Foreground commands get 2 minutes unless the model asks for more, 10 minutes at most. A command still running at its timeout is **moved to the background, not stopped**, and the model is told when it ends. In a session a person works in (terminal, desktop app, VS Code) background commands have no time limit; in an unattended one (`claude -p`, the Agent SDK, cloud) they get 30 minutes by default and 2 hours at most. A command a subagent started stops when that subagent ends. | documented: [tools reference, timeout and background commands](https://code.claude.com/docs/en/tools-reference); [environment variables](https://code.claude.com/docs/en/env-vars) (`BASH_DEFAULT_TIMEOUT_MS`, `BASH_MAX_TIMEOUT_MS`). hand-tested: a 4-second command with a 2-second timeout was moved to the background and finished with its output and exit code. |
| Codex | Codex's default command tool (unified exec) returns to the model after at most 30 seconds (`MAX_YIELD_TIME_MS`) and **keeps the process running**; the model then polls it, waiting up to 5 minutes a poll (`DEFAULT_MAX_BACKGROUND_TERMINAL_TIMEOUT_MS`). The older one-shot command tool defaults to a 10-second timeout (`DEFAULT_EXEC_COMMAND_TIMEOUT_MS`) that the model can raise. | source: [`unified_exec/mod.rs`](https://github.com/openai/codex/blob/main/codex-rs/core/src/unified_exec/mod.rs), [`exec.rs`](https://github.com/openai/codex/blob/main/codex-rs/core/src/exec.rs). hand-tested: a command that slept 300 seconds returned its first line after about 1 second and kept running; the model polled it 11 times, about 30 seconds each, and saw it finish with exit code 0. |
| Antigravity | Not in its documentation. | unknown |

**Recommendation: one blocking call, as ADR 0048 has it.** The command
opens the page, waits, and prints the words only after Approve. Claude Code
and Codex both keep such a command alive past their foreground limit, so no
request id is needed for them. The command takes `--wait-minutes`, from 1 to
60 and 60 by default, so an agent that knows its own limit can have goodall
end the wait itself with a message ("the page was not answered; ask again")
rather than be stopped without one.

The safe fallback for an app that does stop the command (Antigravity is
unknown) needs nothing new: the page's file then lands in `~/Downloads`
with no command waiting for it, nothing is given, and the one-time code
means a later request never uses that old answer. The person asks again.

## Q2. Output size, and whether the words come in parts

| App | What the model sees of a command's output | Source |
|---|---|---|
| Claude Code | Up to about 30,000 characters inline. Past that, the model gets a 2,000-character preview and the path of a file Claude Code saved the whole output to, which it reads when it needs the rest. `bashOutputMaxChars` can raise the inline limit to 128,000. | documented: [tools reference, output limits](https://code.claude.com/docs/en/tools-reference) |
| Codex | 10,000 bytes by default (the model's `truncation_policy`), changeable with `tool_output_token_limit`; unified exec also caps a call at 10,000 tokens by default. What is past the limit is cut out of the middle. | source: [`model_info.rs`](https://github.com/openai/codex/blob/main/codex-rs/models-manager/src/model_info.rs), [`unified_exec/mod.rs`](https://github.com/openai/codex/blob/main/codex-rs/core/src/unified_exec/mod.rs). hand-tested: 1,000 numbered lines, 41,000 characters (about 10,250 tokens), printed twice. Once the model saw lines 1 to 244 and 757 to 1,000, about 19,500 characters; once all but lines 473 to 524, about 39,000. Each time the cut was in the middle, and the model was told only `Warning: truncated output (original token count: 10250)` and `…5250 tokens truncated…`, never which lines. |
| Antigravity | Not in its documentation. | unknown |

Two things follow. Past 30,000 characters Claude Code itself writes the
words to a file in its session folder, a copy ADR 0048 means to avoid, so
goodall must stay under that limit, not rely on it. And Codex cuts the
middle out, telling the model only how many tokens it dropped, and how much
it keeps varied from one call to the next (Q2's hand test), so the cut must
be goodall's.

**Recommendation: goodall cuts, at whole sessions, below each app's
limit.** At most 25,000 characters per call for Claude Code, and 8,000
bytes of UTF-8 for Codex and for any app goodall cannot name (Q3). The
output ends by saying what was left out (which days and sessions), as ADR
0048 already asks.

8,000 bytes is a few long prompts, so for any real range of days the words
are better given in parts: `--part N`, each part within the limit, each
saying "part N of M" and the command for the next. A later part must not
open a new page, so it needs the approval to cover the whole request: that
is a request id, which ADR 0048 does not yet allow. Until the owner
decides, the first build gives one part and says what was cut. The
amendment is under "For the owner".

## Q3. Which app is asking, and which session

| App | What its commands carry | Source |
|---|---|---|
| Claude Code | `CLAUDECODE=1`, and `CLAUDE_CODE_SESSION_ID`, which matches the session's `<id>.jsonl` under `~/.claude/projects/`. Claude Code's IDE extensions also set `CLAUDECODE=1` in their integrated terminals. | documented: [environment variables](https://code.claude.com/docs/en/env-vars). hand-tested: both set here, and the id named an existing session file. |
| Codex | `CODEX_THREAD_ID` (and `CODEX_SESSION_ID`, `CODEX_VERSION`); inside its sandbox also `CODEX_SANDBOX=seatbelt`. Codex's session files are `~/.codex/sessions/<year>/<month>/<day>/rollout-<time>-<id>.jsonl`. Not in OpenAI's documentation. | hand-tested: a command saw exactly `CODEX_APPLY_PATCH_PRESERVE_LINE_ENDINGS`, `CODEX_CI`, `CODEX_SANDBOX` (`seatbelt`), `CODEX_SANDBOX_NETWORK_DISABLED`, `CODEX_SESSION_ID`, `CODEX_THREAD_ID`, `CODEX_TOOL_CALL_ID` and `CODEX_VERSION`. `CODEX_THREAD_ID` and `CODEX_SESSION_ID` were equal and named the session's `rollout-…-<id>.jsonl`; a session run with `--ephemeral` leaves no such file, so goodall says "your agent" for it. source: [`shell_environment.rs`](https://github.com/openai/codex/blob/main/codex-rs/protocol/src/shell_environment.rs), [`exec_env.rs`](https://github.com/openai/codex/blob/main/codex-rs/core/src/exec_env.rs), [`spawn.rs`](https://github.com/openai/codex/blob/main/codex-rs/core/src/spawn.rs) |
| Antigravity | Nothing in Google's documentation. Third-party detectors read `ANTIGRAVITY_AGENT=1` and `ANTIGRAVITY_TRAJECTORY_ID`. | unknown; third-party: [expo/agent-cli-detector](https://github.com/expo/agent-cli-detector/blob/main/src/agents.ts) |

An environment variable is inherited, so a mark can be wrong without anyone
setting it on purpose: Codex started from a Claude Code terminal, or from
VS Code with the Claude Code extension, carries `CLAUDECODE=1` as well as
its own marks. A wrong name on the page would tell the person their words
go to a company they do not.

**Recommendation: name an app only when exactly one app's mark is present
and its session id names a session file of that app in this account's own
folder; otherwise "your agent".** Antigravity says "your agent" until a
hand test (below) confirms its variables. The session id is used to leave
the asking session out whenever one is present, even when the name is not
shown: leaving out a wrong session only gives less, never more.

## Q4. Sandboxes: reading, writing, opening a browser

The command must read `~/Downloads` and the three apps' folders
(`~/.claude/projects`, `~/.codex`, `~/.gemini`), write the list of
handed-over sessions in the log directory (which the person chose, often
outside their home folder), and open the page with macOS `open`.

| | Claude Code | Codex | Antigravity |
|---|---|---|---|
| Sandbox by default | Off until the person turns it on with `/sandbox`. | `workspace-write` with on-request approval in a trusted git folder; `read-only` otherwise. | On, in the default "Request Review" preset and in "Auto"; off in "Turbo". |
| Read the folders | Yes: most files, apart from Claude Code's own sign-in token files and other listed credentials. | Yes: the whole disk is readable. Hand-tested in `read-only` and `workspace-write`: `ls ~/Downloads` read every entry. | **No**: only the workspace, system folders and `read_file` rules are visible; user config folders are blocked. |
| Write the log directory | **No**: working directories and `$TMPDIR` only. | **No**: the workspace and `/tmp` only. Hand-tested in both modes: `touch` in the home folder was not run; Codex asked for the person's approval first. | **No**: project folders, temporary folders and `write_file` rules only. |
| Open the browser | **No** in the sandbox: `open` fails with `procNotFound` ([anthropics/claude-code#52231](https://github.com/anthropics/claude-code/issues/52231)). Outside it, yes (hand-tested). | **No**: its policy grants no Launch Services lookup. Hand-tested in both modes: `open https://example.com` exited 1 with `No application knows how to open URL … kLSExecutableIncorrectFormat` (error -10661). | unknown; it uses the same macOS Seatbelt mechanism, so likely no. |
| Leaving the sandbox | The model retries outside it, with the person's approval or auto mode's. | The model asks for escalation; the person approves. | The agent asks to run outside it; Request Review always pauses for approval. |
| Sources | documented: [sandboxing](https://code.claude.com/docs/en/sandboxing), [sandbox reference](https://code.claude.com/docs/en/sandbox-reference) | documented: [sandboxing](https://learn.chatgpt.com/codex/sandboxing), [approvals and security](https://learn.chatgpt.com/codex/agent-approvals-security); source: [`seatbelt.rs`](https://github.com/openai/codex/blob/main/codex-rs/sandboxing/src/seatbelt.rs), [`seatbelt_base_policy.sbpl`](https://github.com/openai/codex/blob/main/codex-rs/sandboxing/src/seatbelt_base_policy.sbpl) | documented: [terminal sandbox](https://antigravity.google/docs/sandbox), [agent permissions](https://antigravity.google/docs/permissions) |

The spike first imitated Codex's sandbox with macOS `sandbox-exec` and
Codex's base policy. The Codex results in the table are from the later
hand test with Codex itself (see the top of this doc), and agree with it.

**Recommendation: in every sandbox the three apps ship, the command cannot
do its work, so it checks before it opens the page and refuses with what to
do next.** Before anything else it tries to read each folder it needs and
to create a file in the log directory; if `open` then fails, it stops too.
The message says the command must run outside the agent's sandbox, and the
agent asks the person to allow that, the way each app already does. Goodall
probes rather than reads `CODEX_SANDBOX`, because only a probe covers all
three apps. Printing the page's path for the person to open by hand does
not help: a sandboxed command still could not read the answer in
`~/Downloads`.

macOS may also ask the person, once per app, whether that app may use the
Downloads folder (its privacy protection for that folder applies to the app
that started the command). Whether Codex and Antigravity trigger that
prompt is unknown here. The Codex hand test could not show it: its commands
were started from a Claude Code session, so macOS judged the request as
that terminal's, which already had access. Only Codex started from the
ChatGPT app shows it.

## Q5. No eval set up

With no eval set up there is no log directory for the list of handed-over
sessions. The analysis seat took the default on 2026-12-16 (recorded on
`goodall-4ev6.11.4`): **the command refuses, and says to run `goodall
onboard` first.** That keeps the list where ADR 0048 puts it, and needs no
change to it. Nothing found here argues against it.

## What a person must still check

Codex's answers are hand-tested now. Antigravity has only a window, so
these need a person's hands; they are step 2 of Beads `goodall-diwj`
("Ten minutes in the Antigravity and ChatGPT windows"):

1. In Antigravity, have the agent run `env | grep -i antigravity` and report
   the names: confirms Q3.
2. In Antigravity, have the agent run a command that takes 5 minutes
   (`python3 -c "import time; time.sleep(300)"`): does it wait, move it to
   the background, or stop it? And print 1,000 numbered lines
   (`python3 -c "[print(f'line {i:04d} ' + 'x'*30) for i in range(1, 1001)]"`):
   which lines does the model see? Confirms Q1 and Q2.
3. In Antigravity, with its default sandbox, have the agent run
   `ls ~/Downloads | wc -l` and `open https://example.com`: confirms Q4.
4. In Antigravity and in the ChatGPT app's Codex, the first time each runs
   `ls ~/Downloads`: does macOS ask whether the app may use the Downloads
   folder?

## For the owner

If the owner wants the words in parts (Q2), or Antigravity's hand test
shows it stops a long command (Q1), ADR 0048 would need one more
consequence. Proposed wording:

> An approval covers one request: the command's first output names a request id, and a later call with that id and `--part N` gets the next part of the same words, with no new page, for up to 60 minutes after Approve; goodall keeps the id and the approved choices, never the words.
