"""What a timeline entry may hold: the column rule, written as lists.

The timeline (GLOSSARY.md, ADR 0019) lists in time order what happened in
an eval, from every kind of raw record. Its one rule is the point of its
design: an entry holds only times, numbers and values from fixed lists,
plus a pointer to its place in a raw record. Anything a person or a website
could have written (a prompt, a reply, a window title, a page address, a
file path, a workstream's name, a note) stays in the raw record, and is
read from there when a person looks.

This module is that rule. It holds the lists, the shape of an entry, and
`entry_problems`, which the database (goodall.attribution.timeline) runs on every entry
before writing it. A value that is not in its column's list is never
written, whichever module made the entry, so a mistake in a rule shows up
as a refused entry and not as a leak.

Who calls it: the modules that turn raw records into entries
(goodall.attribution.timeline_claude, goodall.attribution.timeline_codex,
goodall.attribution.timeline_preview_antigravity, goodall.attribution.timeline_activitywatch,
goodall.attribution.timeline_records) build `TimelineEntry` values with the helpers
here, and goodall.attribution.timeline checks and stores them. Standard library only.

Decisions a reader would otherwise reverse-engineer:

- A name that is not on a list becomes that column's word for "something
  else" (`other_tool`, `other_application`, `other_model`), never the name
  itself. A tool, an application or a model can be named by anyone who
  writes one (a fine-tuned model's id can hold a client's name), so its
  name is only as safe as the list it was checked against. The pointer
  still leads to the real name.
- Every tool reached through MCP is `mcp_tool`. Its real name holds the
  name someone gave a server.
- The pointer is the one value that is not from a list: the raw record's
  path. For a Claude session it holds the project folder's name, which is
  made from the folder the agent ran in; for ActivityWatch it holds the
  Mac's hostname. ADR 0019 accepts this for a file that never leaves the
  Mac, and a release drops the pointers.
- Raise TIMELINE_RULES_VERSION whenever a list here, or a rule in one of
  the three modules above, changes what an entry holds. The rules are in
  docs/attribution/timeline.md; change both together (ADR 0004).
"""

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import PurePosixPath

from goodall.attribution.actor_labels import ACTOR_LABEL_RULES
from goodall.attribution.actor_labels_codex import CODEX_LABEL_RULE_NAMES
from goodall.attribution.human_actions import claude_code_markers
from goodall.attribution.human_activity import PROVISIONAL_CATEGORIES, UNCATEGORIZED

# The version of the rules that decide what a timeline entry holds.
TIMELINE_RULES_VERSION = "21"

# Where a raw record is kept: the log directory (copies of each agent
# app's files, and of ActivityWatch's data), the record repo (what
# a person wrote on purpose), or, for a preview
# (goodall.attribution.timeline_preview), where nothing has been copied,
# Claude Code's own projects folder, Codex's own folder (CODEX_HOME, or
# `~/.codex`) or Antigravity's (`~/.gemini`), each read in place.
IN_LOG_DIRECTORY = "log_directory"
IN_RECORD_REPO = "record_repo"
IN_CLAUDE_PROJECTS = "claude_projects"
IN_CODEX_HOME = "codex_home"
IN_GEMINI_FOLDER = "gemini_folder"
KEPT_IN = (IN_LOG_DIRECTORY, IN_RECORD_REPO, IN_CLAUDE_PROJECTS, IN_CODEX_HOME, IN_GEMINI_FOLDER)

# Which kind of raw record an entry came from. `goodall` is goodall's own
# record, in the log directory, of something it did itself: today, that
# it started an agent session (ADR 0038).
SOURCE_CLAUDE = "claude"
SOURCE_CODEX = "codex"
SOURCE_ACTIVITYWATCH = "activitywatch"
SOURCE_RECORD_REPO = "record_repo"
SOURCE_GOODALL = "goodall"
# Appended last, so the order of every earlier source, which breaks ties in time order, stays as it was.
SOURCE_ANTIGRAVITY = "antigravity"
SOURCES = (SOURCE_CLAUDE, SOURCE_CODEX, SOURCE_ACTIVITYWATCH, SOURCE_RECORD_REPO, SOURCE_GOODALL, SOURCE_ANTIGRAVITY)

# Which agent app wrote a Claude family record, by the value of
# its `entrypoint` field (docs/capture/source-applications.md).
SOURCE_APPLICATIONS_BY_ENTRYPOINT = {
    "claude-desktop": "claude_desktop_code_tab",
    "cli": "claude_code_terminal",
    "sdk-cli": "claude_code_sdk",
}
# The same for the Codex family, by the `originator` of a rollout file's
# `session_meta` (docs/capture/source-applications.md).
SOURCE_APPLICATIONS_BY_ORIGINATOR = {
    "codex_exec": "codex_exec",
    "codex-tui": "codex_tui",
    "Codex Desktop": "codex_desktop",
}
# The same for the Antigravity family, by the folder in `~/.gemini` that
# keeps the conversation (goodall.capture.antigravity_family): its steps
# do not name the application that wrote them.
SOURCE_APPLICATIONS_BY_ANTIGRAVITY_FOLDER = {
    "antigravity": "antigravity_app",
    "antigravity-cli": "antigravity_cli",
    "antigravity-ide": "antigravity_ide",
}
OTHER_SOURCE_APPLICATION = "other_source_application"
SOURCE_APPLICATIONS = (
    *SOURCE_APPLICATIONS_BY_ENTRYPOINT.values(),
    *SOURCE_APPLICATIONS_BY_ORIGINATOR.values(),
    *SOURCE_APPLICATIONS_BY_ANTIGRAVITY_FOLDER.values(),
    OTHER_SOURCE_APPLICATION,
)

# Who produced an entry (ADR 0004). None when no rule could say.
ACTORS = ("human", "ai", "harness")

# What a transcript line is, when it is not a human action: a tool the
# model asked for, what came back, the model's words, its reasoning, or any
# other line (bookkeeping, injected context), whose `line_type` says more.
KIND_TOOL_CALL = "tool_call"
KIND_TOOL_RESULT = "tool_result"
KIND_MESSAGE_TEXT = "message_text"
KIND_THINKING = "thinking"
KIND_ENTRY = "entry"
KIND_UNFAMILIAR_ENTRY = "unfamiliar_entry"
TRANSCRIPT_KINDS = (
    KIND_TOOL_CALL,
    KIND_TOOL_RESULT,
    KIND_MESSAGE_TEXT,
    KIND_THINKING,
    KIND_ENTRY,
    KIND_UNFAMILIAR_ENTRY,
)

# What a person wrote on purpose, in the record repo: a note (ADR 0029),
# including a journal entry or intervention written before notes existed.
KIND_NOTE = "note"

# An agent session goodall started itself, from its record in the log
# directory (ADR 0038). Its prompt was goodall's, so its actor is `harness`.
KIND_GOODALL_STARTED_SESSION = "goodall_started_session"

# An agent briefing goodall wrote at a person's command, from its record in
# the record repo (docs/capture/agent-briefings.md).
KIND_AGENT_BRIEFING = "agent_briefing"

# A Codex thread that begins at a fork of another thread, when that thread
# is not among those the timeline read, so the part before the fork is not
# in it (goodall.attribution.timeline_codex, rule 13).
KIND_FORKED_FROM_THREAD_NOT_IN_TIMELINE = "forked_from_thread_not_in_timeline"

# Every kind of entry. The human action kinds, from transcripts and from
# ActivityWatch, are the ones goodall already has (docs/attribution/human-action-categories.md).
KINDS = (
    *PROVISIONAL_CATEGORIES.keys(),
    *TRANSCRIPT_KINDS,
    KIND_NOTE,
    KIND_GOODALL_STARTED_SESSION,
    KIND_AGENT_BRIEFING,
    KIND_FORKED_FROM_THREAD_NOT_IN_TIMELINE,
)

# What goodall started a session for, by the purpose its record names
# (goodall.capture.goodall_started_sessions). A purpose is one word goodall
# chose, but the record is a file in the log directory that anything in the
# account could write, so a purpose not here is `other_purpose`.
KNOWN_PURPOSES = ("work_block_summary",)
OTHER_PURPOSE = "other_purpose"
PURPOSES = (*KNOWN_PURPOSES, OTHER_PURPOSE)

# The provisional category of a human action (goodall.attribution.human_activity).
CATEGORIES = (*sorted(set(PROVISIONAL_CATEGORIES.values())), UNCATEGORIZED)

# The types of transcript line Claude Code is known to write.
LINE_TYPES = claude_code_markers().known_entry_types
# The `type` of a step Antigravity is known to write (docs/capture/source-applications.md).
# A step of any other type has no line type.
ANTIGRAVITY_STEP_TYPES = ("USER_INPUT", "PLANNER_RESPONSE", "GENERIC", "SYSTEM_MESSAGE", "ERROR_MESSAGE")

# The names of the rules that give an actor label (docs/attribution/actor-label-rules.md).
LABEL_RULES = (*(rule.name for rule in ACTOR_LABEL_RULES), *CODEX_LABEL_RULE_NAMES)

# The tools the Claude family provides itself, by the name a transcript
# gives them. Names seen in the development account on 2026-11-26 (names
# only), and the older names Claude Code documents. A tool that is not here
# is `other_tool`; add its name when it is one the application ships.
KNOWN_TOOLS = (
    "Agent",
    "Artifact",
    "ArtifactComments",
    "ArtifactData",
    "AskUserQuestion",
    "Bash",
    "BashOutput",
    "CronCreate",
    "CronDelete",
    "CronList",
    "Edit",
    "EnterPlanMode",
    "EnterWorktree",
    "ExitPlanMode",
    "ExitWorktree",
    "Glob",
    "Grep",
    "KillShell",
    "ListAgents",
    "ListMcpResourcesTool",
    "ListPlugins",
    "ListSkills",
    "LS",
    "Monitor",
    "MultiEdit",
    "NotebookEdit",
    "NotebookRead",
    "PushNotification",
    "Read",
    "ReadMcpResourceTool",
    "RemoteTrigger",
    "ScheduleWakeup",
    "SearchPlugins",
    "SearchSkills",
    "SendMessage",
    "SendUserFile",
    "Skill",
    "SlashCommand",
    "Task",
    "TaskCreate",
    "TaskGet",
    "TaskList",
    "TaskOutput",
    "TaskStop",
    "TaskUpdate",
    "TodoRead",
    "TodoWrite",
    "ToolSearch",
    "WebFetch",
    "WebSearch",
    "Write",
)
# The tools the Codex family provides itself, by the name a rollout file
# gives them. Seen 2026-12-03: `exec`. Seen 2026-12-09 (codex-cli
# 0.171.0-alpha.13.2, namespace `collaboration`): `spawn_agent` and
# `wait_agent`, by which an agent starts a subagent and waits for it, as
# Claude's `Agent` does. Others exist in Codex's source and are `other_tool`
# until seen.
KNOWN_CODEX_TOOLS = ("exec", "spawn_agent", "wait_agent")
MCP_TOOL = "mcp_tool"
OTHER_TOOL = "other_tool"
TOOLS = (*KNOWN_TOOLS, *KNOWN_CODEX_TOOLS, MCP_TOOL, OTHER_TOOL)

# How the name of a tool reached through MCP begins.
MCP_TOOL_NAME_PREFIX = "mcp__"

# The applications goodall names when one was in front, by the name
# ActivityWatch's window watcher gives it on macOS. Browsers, terminals,
# editors, the agent apps, and what macOS itself shows. An
# application that is not here is `other_application`; add its name when
# knowing it matters to an eval.
KNOWN_APPLICATIONS = (
    "1Password",
    "Activity Monitor",
    "Antigravity",
    "Arc",
    "Brave Browser",
    "Calendar",
    "ChatGPT",
    "Chromium",
    "Claude",
    "Code",
    "Codex",
    "Cursor",
    "Finder",
    "Firefox",
    "Ghostty",
    "Google Chrome",
    "iTerm2",
    "loginwindow",
    "Mail",
    "Messages",
    "Microsoft Edge",
    "Notes",
    "Numbers",
    "Pages",
    "Preview",
    "Safari",
    "Slack",
    "System Settings",
    "Terminal",
    "TextEdit",
    "Warp",
    "Xcode",
    "Zed",
    "zoom.us",
)
OTHER_APPLICATION = "other_application"
APPLICATIONS = (*KNOWN_APPLICATIONS, OTHER_APPLICATION)

# The models goodall names, by the id the agent app writes: a Claude
# assistant line's `message.model`, a Codex `turn_context`'s `model`. Ids
# seen in the development account's records on 2026-12-15, and the other
# current Claude ids. A model that is not here is `other_model`, which hides
# which model it was; the raw record still names it. Add an id when its
# model is in use, and raise TIMELINE_RULES_VERSION.
KNOWN_MODELS = (
    "claude-fable-5",
    "claude-fable-5-1",
    "claude-fable-5-2",
    "claude-haiku-5-5",
    "claude-opus-4-8",
    "claude-opus-5",
    "claude-opus-5-5",
    "claude-sonnet-5",
    "claude-sonnet-5-5",
    "gpt-6-luna",
)
OTHER_MODEL = "other_model"
MODELS = (*KNOWN_MODELS, OTHER_MODEL)

# How something ended: whether a tool's result was an error.
OUTCOME_OK = "ok"
OUTCOME_ERROR = "error"
OUTCOMES = (OUTCOME_OK, OUTCOME_ERROR)

# How a tool call touched the agent's memory (GLOSSARY.md, "Agent memory"):
# it read a memory file, wrote one whole, or edited one in place. Set on
# the tool call and on its result; which file it was stays in the raw
# record (goodall.attribution.timeline_claude, rule 7).
MEMORY_READ = "read"
MEMORY_WRITE = "write"
MEMORY_EDIT = "edit"
MEMORY_ACCESSES = (MEMORY_READ, MEMORY_WRITE, MEMORY_EDIT)


@dataclass(frozen=True)
class RawRecordPointer:
    """Where a raw record is: the folder it is kept in (KEPT_IN), and its path inside, with forward slashes.

    The path is the one value in the timeline that is not from a list (see
    the module docstring).
    """

    kept_in: str
    path: PurePosixPath


@dataclass(frozen=True)
class QuotedMistakePointer:
    """A marked mistake an agent briefing quoted: the pointer to its record, and the commit that saved the words quoted.

    `version` is a full git commit id, checked when the briefing is read,
    so it is a value of a fixed shape and never text anyone wrote.
    """

    mistake: RawRecordPointer
    version: str


@dataclass(frozen=True)
class TimelineEntry:
    """One thing that happened, as the timeline holds it.

    - `started_at` is when, with a time zone; `duration_seconds` is how long
      it lasted, or None for something that happened at a moment.
    - `source` says which kind of raw record it came from, and `kind` what
      it was. `actor` is who produced it, or None when no rule could say.
    - `raw_record` and `position` are the pointer: the file, and the place
      in it. For a transcript that is the line's number, counting from 1;
      for a copy of ActivityWatch's events it is the event's place in the
      file's list, counting from 0; for a record in the record repo, which
      is one file, it is None.
    - `content_block` is the entry's place in its transcript line's
      `message.content` list, counting from 0 as Claude Code numbered the
      list, for an entry that is one content block (a tool call, a tool
      result, a piece of the model's words or reasoning, or a human action
      a rule read from one tool result). It is None for everything else: a
      human action read from the line as a whole, a whole line, an
      ActivityWatch event and a record in the record repo. With the pointer
      and the kind it
      makes the entry's event address (event_address).
    - The rest say more where the kind has more to say, and are None
      otherwise: the agent app, the type of transcript line, the
      rule that gave the actor label, the tool, the application in front,
      the human action's category, the outcome, how a tool call and
      its result touched the agent's memory (`memory_access`), and, for a
      session goodall started, what for (`purpose`) and the pointer to the
      record of the work block it is about (`work_block`), when that work
      block is in the timeline. An agent briefing names the records of the
      work blocks it quoted from (`briefed_work_blocks`) and of each mistake
      it quoted, with the version quoted (`quoted_mistakes`), in the order
      its record gives them; both are empty for every other kind.
      `memory_before` is, for a tool call that changed the agent's memory,
      the pointer to Claude Code's backup of the memory file as it was just
      before (a file-edit backup in the log directory), when one was copied;
      it is None for every other entry.
      `in_subagent` is true for a line of a subagent's transcript or of a
      Codex rollout an agent started.
    - `model` is the model that wrote the entry, for an entry a model wrote
      (its words, reasoning, tool calls), from the list or `other_model`.
      It is None for every other entry, a person's prompt and a tool's
      result among them, and when the record does not say.
    """

    started_at: datetime
    duration_seconds: float | None
    source: str
    kind: str
    actor: str | None
    raw_record: RawRecordPointer
    position: int | None
    content_block: int | None = None
    source_application: str | None = None
    line_type: str | None = None
    label_rule: str | None = None
    tool: str | None = None
    application: str | None = None
    category: str | None = None
    outcome: str | None = None
    memory_access: str | None = None
    in_subagent: bool = False
    purpose: str | None = None
    work_block: RawRecordPointer | None = None
    briefed_work_blocks: tuple[RawRecordPointer, ...] = ()
    quoted_mistakes: tuple[QuotedMistakePointer, ...] = ()
    model: str | None = None
    memory_before: RawRecordPointer | None = None


def listed_tool(tool_name: str | None) -> str | None:
    """The word the timeline holds for a tool's name: the name if goodall lists it, `mcp_tool`, or `other_tool`."""
    if tool_name is None:
        return None
    if tool_name in KNOWN_TOOLS or tool_name in KNOWN_CODEX_TOOLS:
        return tool_name
    if tool_name.startswith(MCP_TOOL_NAME_PREFIX):
        return MCP_TOOL
    return OTHER_TOOL


def listed_application(application_name: str) -> str:
    """The word the timeline holds for an application's name: the name if goodall lists it, or `other_application`."""
    if application_name in KNOWN_APPLICATIONS:
        return application_name
    return OTHER_APPLICATION


def listed_model(model_id: object) -> str | None:
    """The word the timeline holds for a model's id: the id if goodall lists it, `other_model`, or None for no id.

    A raw record can hold anything where an id belongs, so a value that is
    not text, or is empty, is no model at all rather than `other_model`.
    """
    if not isinstance(model_id, str) or model_id == "":
        return None
    if model_id in KNOWN_MODELS:
        return model_id
    return OTHER_MODEL


def listed_purpose(purpose: str) -> str:
    """The word the timeline holds for what goodall started a session for: the purpose if listed, or `other_purpose`."""
    if purpose in KNOWN_PURPOSES:
        return purpose
    return OTHER_PURPOSE


def listed_originator(originator: object) -> str | None:
    """The agent app a Codex `originator` value stands for; None when the record carries none."""
    if not isinstance(originator, str) or originator == "":
        return None
    return SOURCE_APPLICATIONS_BY_ORIGINATOR.get(originator, OTHER_SOURCE_APPLICATION)


def listed_source_application(entrypoint: object) -> str | None:
    """The agent app an `entrypoint` value stands for; None when the record carries none."""
    if not isinstance(entrypoint, str) or entrypoint == "":
        return None
    return SOURCE_APPLICATIONS_BY_ENTRYPOINT.get(entrypoint, OTHER_SOURCE_APPLICATION)


def entry_problems(entry: TimelineEntry) -> list[str]:
    """Everything about an entry that breaks the column rule, as plain sentences; none when it may be written.

    A sentence names the column and never the value, because the value is
    exactly what must not be shown.
    """
    problems = []
    if entry.started_at.tzinfo is None:
        problems.append("started_at has no time zone")
    # The timeline writes every time in UTC and keeps when an entry ended.
    # A time at the very edge of the calendar, or a duration of thousands of
    # years, cannot be written that way, and Python raises rather than
    # answer. A raw record can hold either, so each is a problem here.
    try:
        entry.started_at.astimezone(UTC)
    except (OverflowError, ValueError):
        problems.append("started_at cannot be written as a time in UTC")
    if entry.duration_seconds is not None and entry.duration_seconds < 0:
        problems.append("duration_seconds is negative")
    elif entry.duration_seconds is not None:
        try:
            (entry.started_at + timedelta(seconds=entry.duration_seconds)).astimezone(UTC)
        except (OverflowError, ValueError):
            problems.append("duration_seconds cannot be added to started_at")
    if entry.position is not None and entry.position < 0:
        problems.append("position is negative")
    if entry.content_block is not None and entry.content_block < 0:
        problems.append("content_block is negative")
    if entry.raw_record.kept_in not in KEPT_IN:
        problems.append("raw_record.kept_in is not on its list")
    if entry.raw_record.path.is_absolute() or ".." in entry.raw_record.path.parts:
        problems.append("raw_record.path does not stay inside its folder")
    if entry.memory_before is not None:
        if entry.memory_before.kept_in not in KEPT_IN:
            problems.append("memory_before.kept_in is not on its list")
        if entry.memory_before.path.is_absolute() or ".." in entry.memory_before.path.parts:
            problems.append("memory_before.path does not stay inside its folder")
    listed_values: list[tuple[str, str | None, tuple[str, ...], bool]] = [
        ("source", entry.source, SOURCES, True),
        ("kind", entry.kind, KINDS, True),
        ("actor", entry.actor, ACTORS, False),
        ("source_application", entry.source_application, SOURCE_APPLICATIONS, False),
        ("line_type", entry.line_type, (*LINE_TYPES, *ANTIGRAVITY_STEP_TYPES), False),
        ("label_rule", entry.label_rule, LABEL_RULES, False),
        ("tool", entry.tool, TOOLS, False),
        ("application", entry.application, APPLICATIONS, False),
        ("category", entry.category, CATEGORIES, False),
        ("outcome", entry.outcome, OUTCOMES, False),
        ("memory_access", entry.memory_access, MEMORY_ACCESSES, False),
        ("purpose", entry.purpose, PURPOSES, False),
        ("model", entry.model, MODELS, False),
    ]
    for column, value, allowed_values, required in listed_values:
        if value is None:
            if required:
                problems.append(f"{column} is missing")
            continue
        if value not in allowed_values:
            problems.append(f"{column} is not on its list")
    return problems


@dataclass(frozen=True)
class EventAddress:
    """Where an event is, said so that it stays the same on every build (ADR 0026).

    Anything outside the timeline, such as an analysis layer, points at an
    entry by this and never by its `id`, which every build numbers afresh.
    Every part but `kind` is read from the verbatim raw record, so a rules
    version that finds one more entry on a line moves no other entry's
    address. That is also why `content_block` is the place in the raw list,
    not a count of the entries goodall made from the line.
    """

    kept_in: str
    path: PurePosixPath
    position: int | None
    content_block: int | None
    kind: str


def positions_are_lines(path: PurePosixPath) -> bool:
    """Whether a raw record's positions are line numbers: a transcript or a rollout file, compressed or not.

    Elsewhere, as in ActivityWatch's copies, a position is an event's.
    """
    return path.name.endswith(".jsonl") or path.name.endswith(".jsonl.zst")


def event_address(entry: TimelineEntry) -> EventAddress:
    """The event address of one entry."""
    return EventAddress(
        kept_in=entry.raw_record.kept_in,
        path=entry.raw_record.path,
        position=entry.position,
        content_block=entry.content_block,
        kind=entry.kind,
    )


@dataclass(frozen=True)
class TimelineWorkBlock:
    """One ended work block, as the timeline holds it: when it ran, how it ended, and where its record is.

    Its id and its workstream are not held: the id is the name of the
    record's file, which the pointer gives, and a workstream's name is a
    person's words. `account_mode` is `dedicated` or `mixed` (ADR 0021),
    or None when the record holds a value off that list
    (goodall.attribution.timeline_records.account_mode_of).
    """

    started_at: datetime
    ended_at: datetime
    end_state: str | None
    account_mode: str | None
    raw_record: RawRecordPointer


@dataclass
class SourceEntries:
    """What one kind of raw record gave the timeline.

    `problems` holds a plain sentence for each file that could not be read.
    `without_a_time` counts the records that are in no entry because they
    carry no time goodall can read, or are in a shape no rule knows: they
    are still in the raw record.
    """

    entries: list[TimelineEntry] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)
    without_a_time: int = 0

    def add(self, other: "SourceEntries") -> None:
        """Take in what another reading gave."""
        self.entries.extend(other.entries)
        self.problems.extend(other.problems)
        self.without_a_time += other.without_a_time
