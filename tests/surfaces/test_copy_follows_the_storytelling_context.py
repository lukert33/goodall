"""Words goodall shows a person keep to the owner's two rules for them.

The rules are the owner's, in the storytelling context among their strategy
briefs (AGENTS.md, "Where guidance lives"), under "Style guidance": every
claim about goodall is exactly true today, and goodall says what it records,
not what agents will do. A copy pass on 2026-12-04 found sentences in
Terminal messages and the README that broke one or the other. These tests
hold the ones it found, by reading goodall's own source for the phrases, so
that a message put back in the old words fails here.

They are a list of known mistakes, not a proof: a new sentence in new words
passes. The storytelling context is what to read before writing one.
"""

from pathlib import Path

import pytest

import goodall

SOURCE_FOLDER = Path(goodall.__file__).parent
REPOSITORY_FOLDER = SOURCE_FOLDER.parent.parent

# Each of these said what an agent could or could not do, reach or read.
PHRASES_ABOUT_WHAT_AGENTS_DO = [
    "an agent could too",
    "safe to hand to an agent",
    "an agent could read",
    "an agent working in it",
    "nor an agent in it",
    "agents you run there cannot",
]

# Each of these promised more than goodall does today. The comment says what is true.
PHRASES_THAT_PROMISE_TOO_MUCH = [
    # ActivityWatch records for as long as it runs, hooks or no hooks.
    "so nothing is recorded and no prompt is refused",
    "so nothing is gated or recorded",
    "nothing is left recording",
    # Goodall records conversations with agents and, with ActivityWatch, window titles and web addresses.
    "anything you typed or viewed",
    # Nothing checks this.
    "nothing personal is recorded by mistake",
    # The first sign-in can still fail after the account is made.
    "never creates an account it cannot set up",
    # A standard account can still install software for itself.
    "one that cannot install software or change system settings",
    # The record repo is local; whether anyone else reads it is the person's choice.
    "which every contributor can read",
    # The page's one-time code is in a file any program in the account can read.
    "one another program wrote",
    # A later copy of ActivityWatch's data runs from the last copy to now, work block or not, and a
    # conversation continued in a work block is copied whole (goodall.capture.activitywatch_copies, ADR 0034).
    "goodall copies only what falls inside a work block",
    "until you record again is not recorded",
    "so nothing is being recorded",
    # Setup writes hooks into Claude Code's settings and a port into ActivityWatch's.
    "never changes another application's files",
    # `goodall delete` replaces a work block's record.
    "never edits or replaces a record once it is written",
    # A list of key formats catches the commonest keys, no more (goodall.core.quoting.KEY_FORMATS).
    "keeps secrets out of every record",
    "which goodall keeps out of the record",
    # A pointer into a raw record is a path, and a transcript's folder is named after the working folder.
    "page addresses or file paths",
    # A notification can fail to show, which is what this message reports.
    "so you always know",
    # Earlier downloads of a note are left in Downloads.
    "so the record holds the only copy",
    "holds the only copy of your note",
    # Written, and not yet committed.
    "The record itself is safe",
    # Only the applications goodall knows are copied, and telemetry is the thing missing here.
    "so the record of what the agents did is kept",
    "What an agent does is already in its transcript",
]


def shown_source_files() -> list[Path]:
    files = []
    for pattern in ("*.py", "*.html", "*.js"):
        files.extend(sorted(SOURCE_FOLDER.rglob(pattern)))
    return files


def files_holding(phrase: str) -> list[str]:
    found = []
    for file in shown_source_files():
        # Joined into one line, so a phrase split across two string literals still matches.
        text = " ".join(file.read_text(encoding="utf-8").replace('"', " ").split())
        if phrase in text:
            found.append(str(file.relative_to(SOURCE_FOLDER)))
    return found


@pytest.mark.parametrize("phrase", PHRASES_ABOUT_WHAT_AGENTS_DO)
def test_no_message_says_what_an_agent_can_or_cannot_do(phrase: str) -> None:
    assert files_holding(phrase) == []


@pytest.mark.parametrize("phrase", PHRASES_THAT_PROMISE_TOO_MUCH)
def test_no_message_promises_more_than_goodall_does_today(phrase: str) -> None:
    assert files_holding(phrase) == []


def test_the_readme_and_the_overview_say_what_an_export_holds_today() -> None:
    # The README is a short introduction since 2026-12-13 (goodall-ytjq); what it said at length about
    # recording and exports is in docs/overview.md, so the same sentences are held there.
    readme = " ".join((REPOSITORY_FOLDER / "README.md").read_text(encoding="utf-8").split())
    overview = " ".join((REPOSITORY_FOLDER / "docs" / "overview.md").read_text(encoding="utf-8").split())

    # The Scout export holds Claude Code conversations in full. Redaction is by pattern, version 0
    # (goodall.export.redaction), and misses names and context, so both say to read an export first.
    assert "miss names and context, so read it before sharing it" in readme
    assert "It misses names and context, so read an export before sharing it" in overview
    assert "Sharing is the person's choice" in overview
    # ActivityWatch records for as long as it runs, and a continued conversation is copied whole.
    assert "not only during a work block" in overview
    for text in (readme, overview):
        assert "Only redacted or derived data is shared" not in text
        assert "Nothing is recorded outside a work block" not in text
        assert "Nothing is recorded until you start a work block" not in text
        # Goodall copies nothing that conversations share (ADR 0034), so neither names a prompt history.
        assert "prompt history" not in text
        # The eval account is where goodall records; neither says what cannot be reached from it.
        assert "nothing outside it is recorded" not in text


def test_help_says_which_commands_are_not_built_yet() -> None:
    command_line = (SOURCE_FOLDER / "command_line" / "cli.py").read_text(encoding="utf-8")

    # sync and release only say they are not built (goodall.command_line.cli).
    assert command_line.count("Not built yet.") == 2


def test_the_export_says_what_it_holds_before_a_person_shares_it() -> None:
    export = " ".join(
        (SOURCE_FOLDER / "export" / "scout_export.py").read_text(encoding="utf-8").replace('"', " ").split()
    )

    # The Scout database holds Claude Code conversations in full; only a note's words are left out (ADR 0031).
    assert "holds the full text of your Claude Code conversations" in export
    assert "Nothing in it is redacted" in export
    assert "Sharing it is your choice" in export
    # A redacted export says what redaction is and is not (docs/export/redaction-rules.md).
    assert "matches patterns only" in export
    assert "It misses names" in export
    assert "Read it before you share it" in export
    for claim in ["privacy-preserving", "anonymized", "anonymous", "safe to share"]:
        assert claim not in export
