# Shorter copy, round 1: proposals (goodall-4748)

Written 2026-12-14. **Nothing on screen has changed.** Each block below puts today's words
(from [the design library's copy](../design-library/copy.md)) beside a shorter proposal, in
the order a person meets the screens. The owner answers screen by screen; a screen's words change
only after its answer, and the same pull request retakes that screen in the design library.

The rules for these words are in `storytelling-context.md` in the owner's strategy briefs
(`docs/strategy-briefs/human-maintained/`): every claim exactly true today, and say what goodall
records, not what agents will do. They are not restated here. Each proposal keeps every claim
today's words make that a careful person could check, and adds none. Where a proposal drops a claim,
the "Dropped" line says so, so the owner can say whether it should live somewhere else.

How to answer: reply per screen number with *yes*, *no*, or your own words. Quote-and-edit is fine.

Where feedback looks like a lasting rule (for example "never explain the download"), the owner may
want it in `storytelling-context.md`. Candidates from this round are at the end.

## 1. Setup page: Start

| | Today | Proposal |
|---|---|---|
| Heading | What would you like to do? | What do you want to do? |
| Choice 1 | **Share history already on this Mac**: Package what Claude Code, Antigravity and Codex recorded, and show someone what happened. | **Share history on this Mac**: Package what Claude Code, Antigravity and Codex recorded. |
| Choice 2 | **Start a new record today**: Goodall records what you and your agents each do from now on. This is the full setup. | **Start a new record**: Goodall records what you and your agents each do from now on. |
| Reading | Reading your history: 42 of 120 sessions. | Reading history: 42 of 120 sessions. |
| Failed | Goodall could not read the history on this Mac. Choose “Start a new record today”, or close this page and run goodall onboard again. | Goodall could not read the history on this Mac. Start a new record, or close this page and run goodall onboard again. |

Dropped: "and show someone what happened" (the export is what is shared; the goal is stated on the next
screen), "This is the full setup" (says nothing a person can act on).

## 2. Setup page: What happened

| | Today | Proposal |
|---|---|---|
| Heading | What happened, and when | What happened |
| Intro | Say it in your own words. They open the export, so whoever reads it knows what you say happened. | Your words open the export. |
| What happened hint | One or two sentences. | One or two sentences. (unchanged) |
| Where hint | Optional. A few words about the system. | Optional. Which system. |
| What was lost hint | Optional. A few words. | Optional. |
| Which days | Which days to share / The first day to share. / The last day to share. / Days your agents worked on this Mac. | Days to share / First day / Last day / Days your agents worked on this Mac. |
| Problem | (error text kept as is) | (unchanged) |

Dropped: nothing a person relied on.

## 3. Setup page: On this Mac

| | Today | Proposal |
|---|---|---|
| Intro | What your agents recorded on Thu 3 Dec 2026. Untick a folder to leave it out. | Recorded on Thu 3 Dec 2026. Untick a folder to leave it out. |
| Antigravity | ALWAYS INCLUDED. Antigravity keeps no folder for a conversation, so these can’t be left out. | Always included: Antigravity keeps no folder for a conversation. |
| Total | 100 steps go in the export. For each one: when it happened, what kind of step it was, and which tool. No prompts, replies or commands. | 100 steps go in the export: when, what kind, which tool. No prompts, replies or commands. |

## 4. Setup page: Mark areas of special concern

| | Today | Proposal |
|---|---|---|
| Intro | Search for what you remember, open a step to read it, and highlight it for investigators. You can also include context from before and after the highlighted step(s). You can choose to include more data from highlighted ranges. Nothing on this screen leaves your Mac. | Search for what you remember, open a step to read it, and highlight it. You can add context from before and after. Nothing on this screen leaves your Mac. |
| Search hint | Searches what you typed, what your agents wrote and ran, and what the tools answered. | Searches your prompts, what your agents wrote and ran, and tool answers. |

Dropped: "for investigators" (names a reader goodall cannot promise), "You can choose to include more
data from highlighted ranges" (repeats the screen after this one).

## 5. Setup page: Choose export format

| | Today | Proposal |
|---|---|---|
| Intro | Goodall will save the secure export to your device, and you decide who to share it with. | Goodall saves the export on this Mac. You decide who gets it. |
| Row labels | The records of the steps you highlighted, with keys and addresses replaced | Highlighted steps, with keys and addresses replaced |
| | The conversations in full, with keys and addresses replaced | Full conversations, with keys and addresses replaced |
| | Times, kinds of step, tools and applications, for everything in the days you chose | Times, kinds of step, tools and applications, for the days you chose |
| Stays heading | Stays on this Mac in every format you can choose | Stays on this Mac, in every format |
| Stays rows | Every prompt you typed, and every reply, which you could read on the last screen / Every command, and what any tool read or returned / File names, folder paths and project names / The records themselves, which goodall reads and never changes | Prompts and replies / Commands, and what tools read or returned / File names, folder paths and project names / The records themselves, which goodall never changes |

Dropped: "secure" (a claim we cannot show a careful person; suggest the owner decides whether a
security claim belongs here at all).

## 6. Setup page: Review

| | Today | Proposal |
|---|---|---|
| Intro | This is how the export opens. Goodall fills in the rest from the records. | How the export opens. Goodall fills in the rest from the records. |
| In the export | What you wrote in this export summary, first in the export / 100 steps, from every application: Thu 3 Dec 2026 / Times, kinds of step and tools | Your summary / 100 steps from every application, Thu 3 Dec 2026 / Times, kinds of step and tools |
| Stays | Every prompt, reply and command / File names, folder paths and project names | (unchanged) |
| Under button | Goodall writes it to ~/goodall-exports on this Mac. Nothing is sent anywhere. | Saved to ~/goodall-exports. Nothing is sent anywhere. |

## 7. Setup page: Done and "could not be made"

| | Today | Proposal |
|---|---|---|
| Done | Your export is made. A summary page has opened in your browser, and it says where the export is. | Your export is made. A summary page has opened in your browser. |
| Answers file | Your browser saved your answers as goodall-answers.toml in ~/Downloads. It is your request, not the export. If it asks where to save the file, choose that folder. If no page opens, look at the Terminal window where you ran goodall onboard. | Your browser saved goodall-answers.toml in ~/Downloads. It is your request, not the export. If it asks where to save, choose that folder. If no page opens, look in the Terminal window where you ran goodall onboard. |
| Failed | Goodall could not make the export. Terminal says why and what to do next. | (unchanged) |

## 8. New record and Settings (the long page)

This page is the longest, so the proposal changes its two longest blocks, and leaves the account
choices and answer rows for round 2.

| | Today | Proposal |
|---|---|---|
| Intro | A recorded project is real work that you do with AI agents while goodall records what you and your agents each did, so the record can be analyzed. | A recorded project is real work you do with AI agents. Goodall records what you and your agents each did, so the record can be analyzed. |
| Disclosure heading | What goodall does with your work, and what it never does | What goodall does with your work |
| Disclosure 1 | It records during a work block. A work block is a stretch of work that you start and stop. You do that from goodall's icon, a pair of binoculars in the menu bar at the top of the screen. The icon turns orange while goodall records. In a separate account, which is the first choice below, signing in starts a work block, and a notification says so. If you continue a conversation with an agent during a work block, goodall copies the whole conversation, including the part from before. | It records during a work block: a stretch of work you start and stop from the binoculars icon in the menu bar. The icon turns orange while goodall records. In a separate account (the first choice below), signing in starts a work block, and a notification says so. A conversation you continue during a work block is copied whole, including the part from before. |
| Disclosure 2 | It keeps what you and your agents each did. Your conversations with agents, copied whole. The telemetry Claude Code sends about each conversation as it runs: events, measurements and timings. The notes you write for the record. And, only if you turn on ActivityWatch, the title and web address of the window in front. ActivityWatch records for as long as it runs in that account, not only during a work block; in an account you also use for other things, goodall keeps only what it recorded inside work blocks. It is off unless you turn it on, under “Name the project”. | It keeps your conversations with agents, copied whole; the telemetry Claude Code sends about each conversation (events, measurements, timings); and your notes. Only if you turn on ActivityWatch (under “Name the project”): the title and web address of the window in front. ActivityWatch records whenever it runs in that account; in an account you also use for other things, goodall keeps only what it recorded inside work blocks. |
| Disclosure 3 | The record stays on this Mac. Goodall uploads nothing, and the record goes nowhere, with one exception that is off until you turn it on under “Model-written summaries”: when you ask for a summary of a work block, goodall has your own Claude Code send that work block's conversations and your notes to the company that runs the model you name. During setup, some commands download software: uv downloads the Python packages goodall needs, and Homebrew downloads ActivityWatch if you choose it. Terminal lists them first. Your agents still talk to their AI providers as usual. To share a project's record, you make an export yourself. An export holds your Claude Code conversations in full. If you ask for it, goodall replaces text that matches known patterns, such as keys and email addresses. That misses names and anything only context reveals, so look through an export before you share it. | The record stays on this Mac, and goodall uploads nothing. One exception, off until you turn it on under “Model-written summaries”: when you ask for a summary, goodall has your own Claude Code send that work block's conversations and your notes to the company that runs the model you name. Setup downloads software (uv fetches Python packages; Homebrew fetches ActivityWatch if you choose it), and Terminal lists each command first. You share a record only by making an export. An export holds your Claude Code conversations in full. If you ask, goodall replaces text that matches known patterns, such as keys and email addresses. That misses names and anything only context reveals, so look through an export before you share it. |
| Disclosure 4 | It never asks you for a password or a key. macOS asks for passwords itself, and goodall does not see what you type. If you paste a secret into a conversation with an agent, it is in the copy of that conversation. | Goodall never asks for a password or a key; macOS asks, and goodall does not see what you type. A secret you paste into a conversation is in the copy of that conversation. |
| Disclosure 5 | You can undo it. goodall delete removes what one work block recorded. goodall teardown removes goodall. Goodall deletes a record only when you tell it to. | goodall delete removes what one work block recorded. goodall teardown removes goodall. Goodall deletes a record only when you tell it to. |

Dropped: "Your agents still talk to their AI providers as usual" (it is about agents, not what goodall
records; the storytelling rule says to delete such a sentence).

## 9. Note form and mistake form

| | Today | Proposal |
|---|---|---|
| Note intro | Your own account of a moment in the work: what happened, and who proposed or decided what. Goodall keeps it in the record on this Mac. | Your own account of a moment in the work. Goodall keeps it on this Mac. |
| Note hint | What happened, and who proposed or decided what. Press ⌘+Return to save. | What happened, and who proposed or decided what. ⌘+Return saves. |
| Moment hint | On this Mac's clock. It starts at when you opened this form; move it earlier if the note is about something that happened before. | On this Mac's clock. Starts when you opened this form; move it earlier if needed. |
| Good to know | A note is never edited. To correct the record, add a new note. / The first time, your browser may ask whether this page may download a file. Allow it: the downloaded file is how your note reaches goodall. / When you press Save note, your browser saves the note as goodall-note.toml in ~/Downloads. Within a second or two goodall records it on this Mac and deletes that downloaded file. There is nothing more to do: you can close this tab. / If goodall cannot record the note, a notification says why. Change your note here and press Save note again. | A note is never edited. To correct the record, add a new note. / Saving downloads goodall-note.toml to ~/Downloads (your browser may ask first: allow it). Goodall records it within a second or two and deletes the file. Then you can close this tab. / If goodall cannot record it, a notification says why: change your note and save again. |
| Saved | (long line plus the three above) | Saved as goodall-note.toml in ~/Downloads. Goodall records it within a second or two and deletes the file. You can close this tab. If a notification says goodall could not record it, change your note and save again. (the three "Good to know" lines are hidden once saved) |
| Mistake intro | Your own account of something that went wrong, in a few words. Goodall keeps it in the record on this Mac. | Your own account of something that went wrong. Goodall keeps it on this Mac. |
| Mistake good to know | Who made the mistake, what it cost and where it was caught start as unknown. You can add them later with goodall mistake change, and change your words too: goodall keeps every version, and the first one always holds these words and when you marked it. | Who made it, what it cost and where it was caught start as unknown. Add them later with goodall mistake change. Goodall keeps every version, and the first holds your words and when you marked it. |
| Problem | Say what went wrong first. | (unchanged) |

## 10. Work blocks page

| | Today | Proposal |
|---|---|---|
| Intro | What you asked, what your agents did, and the notes and mistakes you marked, one work block at a time. Only you see this page: it holds the words you and your agents wrote. | What you asked, what your agents did, and your notes and mistakes, one work block at a time. Only you see this page. |
| List hint | Newest first. Choose one to read what happened in it. | Newest first. |

Dropped: "it holds the words you and your agents wrote" (the reason "only you" matters is obvious;
say if you want it back).

## 11. Activity page

| | Today | Proposal |
|---|---|---|
| Intro | garden-pilot, Sat, Dec 5 to Fri, Dec 11. This account is for this eval alone, so everything in it is part of the record. | garden-pilot, Sat, Dec 5 to Fri, Dec 11. This account is for this eval alone, so all of it is in the record. |
| Days hint | The days with something recorded. Click one to see it alone, or set a range. | Days with something recorded. Click one, or set a range. |
| What to export intro | Goodall makes a folder on this Mac. Nothing is sent anywhere: who gets it is up to you. | Goodall makes a folder on this Mac. Nothing is sent anywhere. |
| Redacted unavailable | The redacted record needs goodall's optional scout extra, which is not installed here, so it cannot be chosen. | The redacted record needs goodall's optional scout extra, which is not installed. |
| What you chose rows | You chose every day of the record, so there is nothing to narrow. / No export can leave out an application yet, so every application is in it. / No export can leave out a workstream yet, so every workstream is in it. | Every day of the record. / Every application (leaving one out is not built yet). / Every workstream (leaving one out is not built yet). |
| Review intro | This is what goodall will make. Nothing is made until you press the button. | What goodall will make. Nothing is made until you press the button. |
| Done | It is on this Mac, and nothing has been sent. Who gets the folder is up to you. | On this Mac. Nothing has been sent. Who gets the folder is up to you. |

## 12. Teardown steps page

| | Today | Proposal |
|---|---|---|
| Intro | Goodall has removed what it installed. These steps are yours: goodall cannot do them or check them. For each, say you did it, or skip it. Goodall writes what you chose into the eval's record. | Goodall has removed what it installed. These steps are yours: goodall cannot do or check them. Mark each done or skipped; goodall writes your choice into the eval's record. |
| Good to know | Skipping a step is fine, and is written down as skipped. It stays yours to do. / When you press Save, your browser saves a small file as goodall-teardown-steps.toml in ~/Downloads. Within a second or two goodall records your choices and you can close this tab. The file holds no secrets and no private writing. / The first time, your browser may ask whether this page may download a file. Allow it. | Skipping is fine; it is written down as skipped and stays yours to do. / Save downloads goodall-teardown-steps.toml to ~/Downloads (your browser may ask first: allow it). It holds no secrets and no private writing. Goodall records your choices within a second or two; then you can close this tab. |

## 13. Backfill choice page (a stub, nothing opens it yet)

| | Today | Proposal |
|---|---|---|
| Intro | Where you worked with Claude Code on this Mac, from the history Claude Code still keeps. A ticked project would be included in a backfill; untick one to leave it out. | Projects you worked on with Claude Code on this Mac, from the history it still keeps. Untick one to leave it out of a backfill. |

Leave the "Not built yet" banner as it is.

## 14. Menu bar icon (the menu and tool tip)

The menu rows are already short. Proposals touch only the status lines, where the tool tip matches.

| State | Today | Proposal |
|---|---|---|
| Not set up | Goodall is not set up on this Mac yet. Run goodall onboard in Terminal. | Not set up. Run goodall onboard in Terminal. |
| Recording near limit | Recording planning since 09:30. Stops at 12:30 unless you keep recording | Recording planning since 09:30. Stops at 12:30 unless you keep recording. (unchanged; add the full stop only) |
| Needs attention | "Stop recording" did not work. Details are in ~/evals/garden-pilot-logs | "Stop recording" did not work. Details: ~/evals/garden-pilot-logs |

## Candidate lasting rules for `storytelling-context.md` (the owner decides)

1. A sentence about what the page's own button does (the download, the file name, closing the tab) is said
   once, in the state that matters, not three times across the states.
2. A hint repeats nothing its label already says.
3. "Secure" and "for investigators" are claims about who or what goodall cannot promise; leave them out
   unless a feature makes them true.

## Open questions for the owner

1. Round 2 will cover the account choices, the answer rows, the per-answer pages the setup page opens,
   and the notification texts. Is that the right order?
2. The three repeated download explanations (note, mistake, teardown) could share one short line. Do
   you want the word "allow it" kept in every one?
3. May the heading "What would you like to do?" become "What do you want to do?" (a tone change as
   much as a length change)?
