"""Work block records carrying made-up machine facts that no export may carry.

Every work block record holds what goodall observed about the machine it
ran on (goodall.capture.records.MachineFacts): the Mac's hostname, its
macOS version, goodall's version and Claude Code's version. The owner
decided on 2026-11-17 that the hostname never leaves before release, and
no export has a reason to carry any of the four from a work block record.
Today no export reads them at all, so the rule holds only because nothing
was written to break it; the export tests use this module to make sure it
keeps holding (goodall-5rj.5; docs/export/redaction-rules.md).

`give_work_blocks_machine_facts` rewrites every work block record already
in a record repo so its machine facts are the values below, keeping
everything else the record says. Each value is distinctive, so finding it
anywhere in an export can only mean it came from a work block record.
Every value here is made up.
"""

import dataclasses
from pathlib import Path

from goodall.capture import records

MACHINE_FACTS = records.MachineFacts(
    hostname="zq7-machine-fact-hostname",
    macos_version="zq7-machine-fact-macos",
    goodall_version="zq7-machine-fact-goodall",
    claude_code_version="zq7-machine-fact-claude-code",
)

# Every value an export must never carry.
MACHINE_FACT_VALUES = (
    "zq7-machine-fact-hostname",
    "zq7-machine-fact-macos",
    "zq7-machine-fact-goodall",
    "zq7-machine-fact-claude-code",
)


def give_work_blocks_machine_facts(record_repo: Path) -> int:
    """Rewrite each work block record in the record repo with MACHINE_FACTS; return how many there were.

    The count lets a test check that it planted the values in at least one
    record, so a fixture that stops writing work blocks cannot make the
    test pass by having nothing to find.
    """
    rewritten = 0
    for record_file in sorted((record_repo / records.WORK_BLOCKS_FOLDER).rglob("*.json")):
        parsed = records.parse_work_block_record(record_file.read_text(encoding="utf-8"))
        assert parsed.record is not None, parsed.problems
        with_machine_facts = dataclasses.replace(parsed.record, machine=MACHINE_FACTS)
        record_file.write_text(records.render_record(with_machine_facts), encoding="utf-8")
        rewritten += 1
    return rewritten
