# A session started without a seat key is consulting, and keeps Beads current first

ADR 0040 made the consulting session a kind of session but left open how a session knows which kind it is, and whether a session the owner opens is one by default. The owner proposed on 2026-12-07 that sessions opened in the Claude Code app consult and do not implement, which moves implementation into the factory. This decision is hard to reverse because every seat's habits and hooks follow it, and it trades the owner's convenience of starting an implementing session anywhere for a seat that is never held by accident (three seats were held by sessions the factory did not start on 2026-12-07). We rejected detecting the app, which fails in other tools, and rejected a flag to say "consulting", because a session that forgets it would take a seat by mistake.

## Consequences

- **How a session knows.** The factory starts its sessions with `GOODALL_SEAT=<key>` set. A session started without it is consulting. `GOODALL_SEAT=<key>` set by hand is the owner's explicit way to open an implementing session.
- **Loading a seat's context** means reading, and only reading: the charter, the latest handoff note, the queue and the issues in progress. It does not mark the seat held, so the factory can still start it (ADR 0040).
- **Its first duty is keeping Beads current:** updating issues and filing new ones, with the labels ADR 0040 gives. Where it writes on a seat's issue, the comment begins with the line `**Consulting session:**`, so the seat can tell it from its own history. This replaces ADR 0040's rejection of any comment on a seat's issue, for notes only; a consulting session still leaves no handoff note and changes no issue's assignee or status for a seat.
- **When it takes effect:** once the factory hand test passes (goodall-skd, "Owner hand test: turn the factory on for one seat and one small issue"). Until then a session without the key may still take a seat as ADR 0032 says.
- **Built by** goodall-6el (the session-start hook and a read-only command to load a seat's context), and AGENTS.md and the glossary are updated there when the change takes effect.
