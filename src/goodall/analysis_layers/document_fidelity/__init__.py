"""The `document_fidelity` analysis layer: what became of each edit an agent made to a file.

An analysis layer (ADR 0026, docs/analysis-layers.md) is one style of
analysis run over an eval's record, into a database of its own. This one
adapts DELEGATE-52 (docs/related-work.md, "DELEGATE-52: LLMs corrupt
documents when you delegate") to real work. DELEGATE-52 asks a model to make
a reversible edit to a document and scores how much of the original comes
back. Real work has no original to score against, so this layer follows
each **delegated edit** (GLOSSARY.md) instead: the instruction the person
gave before it, what the tool reported back, and the copy Claude Code kept
of the file before it. It then replays each file's edits on that copy and
compares the result with the copy Claude Code kept next, which shows when
something other than the agent's edit tools changed the file.

It is factual: two analysts with different theories of good oversight would
both accept that an edit happened, which prompt came before it, which
backup holds the file before it, and whether the edits alone turn one
backup into the next. So it is rebuilt from scratch on every run.

What it writes: the table `delegated_edits`, one row for each delegated
edit (goodall.analysis_layers.document_fidelity.delegated_edits, which
holds the rules, with the text rules of the replay in
goodall.analysis_layers.document_fidelity.replays). Like the timeline it holds only numbers, values from
fixed lists, event addresses and Claude Code's hash of a file's path,
never text a person or a website wrote (ADR 0019). The rules and their
limits are in docs/analysis-layers/document_fidelity.md; change a rule, that
page and RULES_VERSION together.

Who calls it: goodall.analysis_layers lists `build`, and
goodall.analyze_command runs it for `goodall analyze document_fidelity`.
"""

from goodall.analysis_layers.document_fidelity import delegated_edits
from goodall.analysis_layers.layer import LayerInputs, open_database

# The version of this layer's rules (docs/analysis-layers/document_fidelity.md).
# Version 2 added the replay check (rule d).
RULES_VERSION = "2"


def build(inputs: LayerInputs) -> dict[str, int]:
    """Write the layer's tables, reading the timeline and, read-only, the raw records it points into.

    Returns the counts `goodall analyze --json` reports: how many delegated
    edits there are, how many have an instruction, a before-state and an
    after-state, how many replays had each outcome, and how many edits were
    followed by a change outside the agent.
    """
    connection = open_database(inputs)
    try:
        with connection:
            counts = delegated_edits.write_delegated_edits(connection, inputs.log_directory)
    finally:
        connection.close()
    return counts
