---
name: handoff
description: End this agent session by handing off its seat. Finish the work in hand, write a handoff note for whoever holds the seat next, and free the seat. Use when the owner asks for a handoff or says to wrap up for now, or when you want to propose one because your context is deep or the work has reached a good place to stop.
---

# Handoff

A handoff is how an agent session in a seat ends (ADR 0032, and "Developing
goodall" in `GLOSSARY.md`). It is a request, never a kill: the owner asks you
for one, or you ask the owner. If you are asking, say why in a line and wait
for a yes before you start.

An agent session the factory started has nobody to ask (ADR 0036). It hands
off when `python3 tools/factory.py next` says to, and otherwise when it
judges that the next holder would do the rest better than it would now. It
follows the same steps, and its note says where each issue it took stands.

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
4. **Bring your issues' statuses up to date**, so the note says what Beads
   says. A hook closes an issue once its pull request has merged into
   `main`, but before a prompt it asks GitHub at most once every ten
   minutes, so an issue whose pull request merged a moment ago can still
   show as in progress. Run the hook's check yourself:

   ```bash
   echo '{}' | python3 .claude/hooks/pull_request_status.py session-start
   ```

   Then read each issue you name in the note with `bd show <id>`, and write
   the status you see. An issue with a pull request linked to it is closed
   by the hook, when that pull request merges: do not run `bd close` on it
   yourself, even to make the note true. An issue with no pull request,
   such as a question that has been answered, you close with `bd close` as
   usual.
5. **Write the handoff note** to a file outside the repository's tracked
   files. The style is yours. The one test: someone with no memory of this
   work could continue from the note alone. That usually means the branch
   and pull request, the issues in play, what you would do next, and
   anything you are waiting on from the owner. You may add anything else you
   want the next holder or the owner to know. The note is public.
6. **Hand off**:

   ```bash
   python3 tools/seat.py handoff <key> --session <agent session id> --note-file <file>
   ```

   It keeps the note on the seat's Beads issue, frees the seat and pushes
   the Beads database. If it warns that the push failed, run `bd dolt push`
   and tell the owner.

   It first asks git what is not committed, or not pushed, where you woke
   and in the worktree of each issue your seat has in progress. If there is
   any, it lists it and the seat stays yours. Go back to step 2 for what is
   finished. For what you are leaving, check that your note says what it is
   and why, then run the command again with `--loose-ends-noted`: the list
   is kept under your note for the next holder.
7. **Tell the owner** the handoff is done, in a line or two, and do no more
   work as this seat.
