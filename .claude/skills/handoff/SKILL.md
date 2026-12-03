---
name: handoff
description: End this agent session by handing off its seat. Finish the work in hand, write a handoff note for whoever holds the seat next, and free the seat. Use when the owner asks for a handoff or says to wrap up for now, or when you want to propose one because your context is deep or the work has reached a good place to stop.
---

# Handoff

A handoff is how an agent session in a seat ends (ADR 0032, and "Developing
goodall" in `GLOSSARY.md`). It is a request, never a kill: the owner asks you
for one, or you ask the owner. If you are asking, say why in a line and wait
for a yes before you start.

You know which seat you hold and this agent session's id from what
`tools/seat.py` printed when the seat woke. If you hold no seat, say so and
stop: there is nothing to hand off.

## Steps

1. **Bring the work to a stop you can describe.** Finish the change in hand
   if it is close. If it is not, leave it in a state the next holder can
   pick up: tests that show what is left, no half-applied edit.
2. **Commit and push** what is yours to commit, on your own branch, as
   AGENTS.md ("Git") allows. Say in the note what you left uncommitted and
   why.
3. **Put what you learned where it belongs.** A fact every seat should know
   goes in Beads memory (`bd remember`). A change you think your charter
   needs goes in the note as a proposal, or in a pull request of its own.
4. **Write the handoff note** to a file outside the repository's tracked
   files. The style is yours. The one test: someone with no memory of this
   work could continue from the note alone. That usually means the branch
   and pull request, the issues in play, what you would do next, and
   anything you are waiting on from the owner. You may add anything else you
   want the next holder or the owner to know. The note is public.
5. **Hand off**:

   ```bash
   python3 tools/seat.py handoff <key> --session <agent session id> --note-file <file>
   ```

   It keeps the note on the seat's Beads issue, frees the seat and pushes
   the Beads database. If it warns that the push failed, run `bd dolt push`
   and tell the owner.
6. **Tell the owner** the handoff is done, in a line or two, and do no more
   work as this seat.
