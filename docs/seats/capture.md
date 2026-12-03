# The capture seat

This seat covers how goodall records work as it happens: the hooks, the work
block, the copies of each source application's own records, the telemetry,
and goodall's own records in the record repo.

## Area

- **Epics**: Capture (goodall-fs9), Record repo (goodall-g1k), Antigravity
  family at parity with the Claude family (goodall-crf).
- **Hooks**: `hook.py`, `hook_problems.py`, `antigravity_hook.py`.
- **Work blocks**: `work_blocks.py`, `work_block_commands.py`, `status.py`,
  `fixblock.py`, `work_block_deletion.py`, `delete_command.py`.
- **Source applications and their copies**: `source_applications.py`,
  `claude_family.py`, `antigravity_family.py`, `agent_session_copies.py`,
  `verbatim_copies.py`.
- **ActivityWatch while recording**: `activitywatch_server.py`,
  `activitywatch_running.py`, `activitywatch_launch_agent.py`,
  `activitywatch_copies.py`.
- **Telemetry**: `telemetry_capture.py`, `telemetry_receiver.py`,
  `telemetry_receivers.py`, `telemetry_receipts.py`.
- **Goodall's own records**: `records.py`, `record_repo.py`.
- **Docs**: `docs/claude-code-hooks.md`, `docs/antigravity-hooks.md`,
  `docs/record-schemas.md`, `docs/work-block-endings.md`,
  `docs/source-applications.md`.

## Standing duties

- When a source application's real behavior matters, test it by hand
  against the real application and save what held and what did not, dated,
  in Beads memory.
- Keep the hook and record docs true in the same change as the behavior.
- A change to the shape of a file goodall cannot rebuild raises its version,
  and older versions are upgraded on read (ADR 0028).
- Keep the prompt gate fast: it runs on every prompt.

## Invariants it guards

- Raw records stay verbatim (invariant 2).
- The record repo is local (invariant 6).
- The hook path is standard library only (invariant 7).
- Goodall holds no instance data (invariant 1).

## Privacy duty

Nothing is recorded outside the eval account, and inside it only work in a
work block. Capturing a new kind of data is a decision for the owner and an
ADR, never a side effect of another change. Raw records stay on the Mac.

## Leaves to others

- Setting capture up and checking that it is set up: the setup and surfaces
  seat. This seat says what must be true; that seat asks, installs and
  diagnoses.
- Everything computed from the records (labels, human actions, the
  timeline, exports): the analysis seat.
- The runner, the command line's skeleton and the terminal module: the
  foundations seat.

## Read first

ADRs 0002, 0003, 0005, 0013, 0014, 0015, 0016, 0019, 0020, 0023 and 0028,
then the docs listed under Area.
