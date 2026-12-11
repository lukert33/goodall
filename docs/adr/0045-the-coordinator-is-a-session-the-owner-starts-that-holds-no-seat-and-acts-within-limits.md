# The coordinator is a session the owner starts that holds no seat and acts within limits

ADR 0032 gives every working session a seat and ADR 0040 gives a session that holds none the job of consulting: it commits nothing. During the factory's first week (8 and 9 December 2026) the owner ran a third kind of session to keep the work moving: merging green pull requests, restarting the factory, and fixing a conflict or a duplicate ADR number on a seat's branch. That work fits neither kind, and doing it from a consulting session meant breaking its rule, or leaving a conflict to block a stack. On 2026-12-10 the owner chose "ADR, may commit fixes": the **coordinator** is named, given limits, and allowed to commit. We rejected folding it into a seat because the work crosses every charter, and rejected leaving it unrecorded because a session that acts with no written limits is the thing ADR 0032 exists to prevent.

## Consequences

- **What it is.** A session the owner starts that holds no seat and is not a consulting session. It acts. For now only the owner starts one; the factory seat (ADR 0044, if accepted) may take over parts later.
- **What it may do.** Merge a pull request when CI is green on its head and it has reviewed it; start, stop and restart the factory; release a stalled seat's claim; relabel and route issues; record the owner's decisions in Beads, quoting the owner; and commit small fixes to a seat's branch, such as resolving a conflict or renumbering an ADR.
- **What it holds for the owner.** Dependencies; anything that changes what goodall copies or exports or promises about privacy; exceptions to an ADR; and the files AGENTS.md reserves for the owner, the strategy briefs included. This narrows nothing in AGENTS.md ("Git"): where that section says a change waits for the owner, the coordinator waits too.
- **How its commits are signed.** `Seat: Coordinator (coordinator)`. `coordinator` is not a seat key and has no charter, so `tools/seat_trailer.py` and the commit-message hook accept it as one extra key, and `seat.py` still lists only the seats.
- **How it speaks to seats.** Through Beads comments. It posts no unmarked GitHub comment, because the factory reads every comment on a pull request as the owner's unless marked as an agent's.
- **AGENTS.md** points to this ADR where it says what a session holds.
