# Design library: how goodall looks today

Taken 2026-12-17, by `scripts/design_library/build.py` (goodall-d4kp). Every picture is of the real page,
written by goodall's own code from made-up data (the demo's made-up history and made-up account), so
nothing here is a real person's. The menu bar icon is drawn from the real menu model, not photographed:
macOS draws the real menu. Each picture has the page's words as text in [copy.md](copy.md), and a file in
`canvas/` that the owner edits on the design canvas. [README.md](README.md) says how a round of edits goes.

A change to a page that changes what a person sees is judged against these, and rebuilds them:

```
uv run python scripts/design_library/build.py
```

It needs Node 22 or later and Chrome (at /Applications/Google Chrome.app, or named in `GOODALL_CHROME`).
A screen that did not change keeps its picture and its date. `--only <name prefix>` rebuilds some screens for a
quick look and leaves the rest as it was; run it without `--only` before you commit.

## The setup page (goodall onboard, goodall settings)

| Screen | State | How to reach it | Taken |
|---|---|---|---|
| [Start: the two choices](images/setup-wizard-1-start.png) | History read; nothing chosen yet | `goodall onboard`, then Share history already on this Mac | 2026-12-15 |
| [Start: the history is still being read](images/setup-wizard-1-start-reading.png) | A bar with a count of sessions inside Share history, which can be chosen already | `goodall onboard`, then Share history already on this Mac (the page opens before the reading ends) | 2026-12-15 |
| [Start: Share history chosen while the history is still being read](images/setup-wizard-1-start-reading-chosen.png) | The choice is kept and loading; its first screen opens by itself when the reading ends | `goodall onboard`, then Share history already on this Mac before the reading ends | 2026-12-15 |
| [Start: the history could not be read](images/setup-wizard-1-start-failed.png) | The reading failed; only Start a new record today works | `goodall onboard`, then Share history already on this Mac (when the reading fails) | 2026-12-15 |
| [What happened, empty](images/setup-wizard-2-what-happened.png) | The first screen of the share path, before anything is typed | `goodall onboard`, then Share history already on this Mac | 2026-12-15 |
| [What happened, filled in](images/setup-wizard-2-what-happened-filled.png) | Every question answered with made-up words | `goodall onboard`, then Share history already on this Mac | 2026-12-15 |
| [What happened, with a problem](images/setup-wizard-2-what-happened-error.png) | Next pressed with the first question empty | `goodall onboard`, then Share history already on this Mac | 2026-12-15 |
| [On this Mac](images/setup-wizard-3-on-this-mac.png) | The folders found, all ticked | `goodall onboard`, then Share history already on this Mac | 2026-12-15 |
| [On this Mac, one agent app left out](images/setup-wizard-3-on-this-mac-one-left-out.png) | Include Codex unticked: its folders go from the list, and the count of steps goes down | `goodall onboard`, then Share history already on this Mac | 2026-12-15 |
| [On this Mac, with ActivityWatch](images/setup-wizard-3-on-this-mac-activitywatch.png) | Goodall holds the person's own activity from inside work blocks on the days chosen: a card after the agent apps, ticked to begin with | `goodall onboard`, then Share history already on this Mac | 2026-12-16 |
| [On this Mac, ActivityWatch left out](images/setup-wizard-3-on-this-mac-activitywatch-left-out.png) | Include ActivityWatch unticked: the card stays and says Left out | `goodall onboard`, then Share history already on this Mac | 2026-12-15 |
| [Mark areas of special concern, nothing marked](images/setup-wizard-4-mark-areas.png) | The steps of the days chosen, with the overview strip | `goodall onboard`, then Share history already on this Mac | 2026-12-15 |
| [Mark areas of special concern, with ActivityWatch](images/setup-wizard-4-mark-areas-activitywatch.png) | A lane under the agents' lanes in the overview, and a chip that shows or hides it | `goodall onboard`, then Share history already on this Mac | 2026-12-15 |
| [Mark areas of special concern, one step highlighted with a note](images/setup-wizard-4-mark-areas-highlighted.png) | A highlight in the tray, its context shaded in the list | `goodall onboard`, then Share history already on this Mac | 2026-12-15 |
| [Mark areas of special concern, several highlights](images/setup-wizard-4-mark-areas-several.png) | Three highlights, each with its own number and color; the last one is open and the others are one line each | `goodall onboard`, then Share history already on this Mac | 2026-12-15 |
| [Mark areas of special concern, searching](images/setup-wizard-4-mark-areas-search.png) | The search box holds a word; matching steps are opened and the rest folded | `goodall onboard`, then Share history already on this Mac | 2026-12-15 |
| [Choose export format, no notes or mistakes in range](images/setup-wizard-5-format-no-annotations.png) | The lowest format and the records of the highlighted steps can be chosen | `goodall onboard`, then Share history already on this Mac | 2026-12-17 |
| [Choose export format, with notes and mistakes in range](images/setup-wizard-5-format-with-annotations.png) | The annotations format can be chosen too, between them | `goodall onboard`, then Share history already on this Mac | 2026-12-17 |
| [Choose export format, the highlighted steps' records with no step highlighted](images/setup-wizard-5-format-records-no-highlight.png) | Next pressed: the page says to highlight a step or choose another format | `goodall onboard`, then Share history already on this Mac | 2026-12-17 |
| [Choose export format, with ActivityWatch](images/setup-wizard-5-format-activitywatch.png) | A row for the person's own activity, which every format includes | `goodall onboard`, then Share history already on this Mac | 2026-12-17 |
| [Review, with ActivityWatch](images/setup-wizard-6-review-activitywatch.png) | The activity in what goes, and its window titles and web addresses in what stays | `goodall onboard`, then Share history already on this Mac | 2026-12-16 |
| [Review, ActivityWatch left out](images/setup-wizard-6-review-activitywatch-left-out.png) | ActivityWatch named among what was left out, and nothing of it in what goes | `goodall onboard`, then Share history already on this Mac | 2026-12-15 |
| [Review, with the highlighted steps' records](images/setup-wizard-6-review-records.png) | One step highlighted: its record in what goes, the steps not highlighted in what stays | `goodall onboard`, then Share history already on this Mac | 2026-12-17 |
| [Review, before the export is made](images/setup-wizard-6-review.png) | What opens the export, what goes in it and what stays | `goodall onboard`, then Share history already on this Mac | 2026-12-15 |
| [Review, after Make the export is pressed](images/setup-wizard-7-making.png) | A bar with no length while goodall makes the export | `goodall onboard`, then Share history already on this Mac | 2026-12-15 |
| [Done](images/setup-wizard-7-done.png) | Goodall has said the export is made | `goodall onboard`, then Share history already on this Mac | 2026-12-15 |
| [Review: the export could not be made](images/setup-wizard-7-not-made.png) | Goodall has said the export failed | `goodall onboard`, then Share history already on this Mac | 2026-12-15 |
| [New record, opened from a standard account](images/setup-new-1-standard-account.png) | Nothing answered yet | `goodall onboard` on a Mac whose history is not offered | 2026-12-15 |
| [New record, opened from an administrator account](images/setup-new-2-administrator-account.png) | The account choice leans toward a separate account | `goodall onboard` on a Mac whose history is not offered | 2026-12-15 |
| [New record, answers entered](images/setup-new-3-filled.png) | The name, description, goal and name filled in | `goodall onboard` on a Mac whose history is not offered | 2026-12-15 |
| [New record, Finish pressed with answers missing](images/setup-new-4-problems.png) | The page lists what needs attention | `goodall onboard` on a Mac whose history is not offered | 2026-12-15 |
| [New record, joining an eval already set up](images/setup-new-5-existing-eval.png) | An existing eval's answers shown | `goodall onboard` on a Mac whose history is not offered | 2026-12-15 |
| [Settings](images/setup-settings-1.png) | `goodall settings`: the page for changing answers later | `goodall settings`, or Settings… in the menu bar icon's menu | 2026-12-15 |
| [Export summary](images/export-summary-page.png) | Opened when a shared history's export is made | Make the export on the setup page's Review screen | 2026-12-15 |
| [Export summary, with the highlighted steps' records](images/export-summary-page-records.png) | Opened when the export with the records of the highlighted steps is made | Make the export on the setup page's Review screen | 2026-12-17 |

## The note form

| Screen | State | How to reach it | Taken |
|---|---|---|---|
| [Add note, empty](images/note-form-1-empty.png) | Just opened; the moment starts at now | `goodall annotate --page`, or Add note… in the menu bar icon's menu | 2026-12-15 |
| [Add note, filled in](images/note-form-2-filled.png) | A note typed, the moment moved 5 minutes earlier | Same | 2026-12-15 |
| [Add note, saved with no words](images/note-form-3-problem.png) | Save note pressed with the note empty | Same | 2026-12-15 |
| [Add note, saved](images/note-form-4-saved.png) | What the page says once the file is handed to goodall | Same | 2026-12-15 |

## The mistake form

| Screen | State | How to reach it | Taken |
|---|---|---|---|
| [Mark mistake, empty](images/mistake-form-1-empty.png) | Just opened | `goodall mistake mark --page`, or Mark mistake… in the menu bar icon's menu | 2026-12-15 |
| [Mark mistake, filled in](images/mistake-form-2-filled.png) | A mistake described | Same | 2026-12-15 |
| [Mark mistake, saved with no words](images/mistake-form-3-problem.png) | Save mistake pressed with the text empty | Same | 2026-12-15 |
| [Mark mistake, saved](images/mistake-form-4-saved.png) | What the page says once the file is handed to goodall | Same | 2026-12-15 |

## The work blocks page

| Screen | State | How to reach it | Taken |
|---|---|---|---|
| [Work blocks](images/work-blocks-page.png) | The latest ended work block first, with its rows | `goodall summary`, or Work blocks… in the menu bar icon's menu | 2026-12-16 |

## The activity page

| Screen | State | How to reach it | Taken |
|---|---|---|---|
| [Activity](images/activity-page.png) | A made-up week, before anything is chosen | `goodall activity`, or Activity… in the menu bar icon's menu | 2026-12-15 |
| [Activity, what to export](images/activity-page-2-what-to-export.png) | The second screen | Continue to export on the activity page | 2026-12-15 |
| [Activity, review](images/activity-page-3-review.png) | The third screen, before the export is made | Review on the activity page | 2026-12-15 |
| [Activity export, Done](images/activity-done-page.png) | Opened when the export is made | Make the export on the activity page | 2026-12-15 |

## The teardown steps page

| Screen | State | How to reach it | Taken |
|---|---|---|---|
| [Teardown steps](images/teardown-steps-page.png) | The steps that are the person's own, none chosen | `goodall teardown --account-steps` | 2026-12-15 |

## The insights approval page

| Screen | State | How to reach it | Taken |
|---|---|---|---|
| [Insights approval, as it opens](images/insights-approval-page-1-open.png) | Everything ticked | The insights command, before it gives an agent any words | 2026-12-16 |
| [Insights approval, one app unticked](images/insights-approval-page-2-app-unticked.png) | The sentence drops its name | The insights command, before it gives an agent any words | 2026-12-16 |
| [Insights approval, one project unticked](images/insights-approval-page-3-project-unticked.png) | Antigravity is left out, and the page says why | The insights command, before it gives an agent any words | 2026-12-16 |
| [Insights approval, nothing ticked](images/insights-approval-page-4-nothing-ticked.png) | Approve is disabled and an error line takes the sentence's place | The insights command, before it gives an agent any words | 2026-12-16 |
| [Insights approval, after Approve](images/insights-approval-page-5-approved.png) | What the page says once the answer is handed to goodall | The insights command, before it gives an agent any words | 2026-12-16 |
| [Insights approval, after Cancel](images/insights-approval-page-6-cancelled.png) | What the page says once the answer is handed to goodall | The insights command, before it gives an agent any words | 2026-12-16 |

## The backfill choice page

| Screen | State | How to reach it | Taken |
|---|---|---|---|
| [Leave projects out of a backfill (a stub)](images/backfill-choice-page.png) | The sample copy kept for the demo; nothing opens it yet | `open docs/surfaces/backfill-choice-page-sample.html` | 2026-12-15 |

## The update page

| Screen | State | How to reach it | Taken |
|---|---|---|---|
| [Update goodall for every account](images/update-page.png) | A newer version exists and goodall is installed for every account | `goodall update --page`, or Update available… in the menu bar icon's menu | 2026-12-16 |

## The menu bar icon

| Screen | State | How to reach it | Taken |
|---|---|---|---|
| [Menu bar icon: Not set up](images/menu-bar-1-not-set-up.png) | Goodall is not set up here yet | The goodall icon in the menu bar; click it | 2026-12-14 |
| [Menu bar icon: Idle](images/menu-bar-2-idle.png) | Set up, not recording | The goodall icon in the menu bar; click it | 2026-12-14 |
| [Menu bar icon: Recording](images/menu-bar-3-recording.png) | A work block is running | The goodall icon in the menu bar; click it | 2026-12-14 |
| [Menu bar icon: Recording, near the time limit](images/menu-bar-4-recording-near-limit.png) | The limit is close; Keep recording is offered | The goodall icon in the menu bar; click it | 2026-12-14 |
| [Menu bar icon: Paused](images/menu-bar-5-paused.png) | A work block is paused | The goodall icon in the menu bar; click it | 2026-12-14 |
| [Menu bar icon: Stopping](images/menu-bar-6-stopping.png) | Stop recording was chosen and the command is running | The goodall icon in the menu bar; click it | 2026-12-14 |
| [Menu bar icon: Needs attention](images/menu-bar-7-needs-attention.png) | A menu command failed; a red mark stays until the menu is opened | The goodall icon in the menu bar; click it | 2026-12-16 |
| [Menu bar icon: A newer version exists](images/menu-bar-8-update-offered.png) | goodall is in the home folder; the item sits above Quit goodall | The goodall icon in the menu bar; click it | 2026-12-16 |
| [Menu bar icon: Updating](images/menu-bar-9-updating.png) | Update goodall to 0.2.0 was chosen and the command is running | The goodall icon in the menu bar; click it | 2026-12-16 |
| [Menu bar icon: The update did not work](images/menu-bar-10-update-did-not-work.png) | The command failed; the item stays | The goodall icon in the menu bar; click it | 2026-12-16 |
| [Menu bar icon: A newer version exists, while recording](images/menu-bar-11-update-gray-while-recording.png) | goodall update refuses during a work block, so the item is gray | The goodall icon in the menu bar; click it | 2026-12-16 |
| [Menu bar icon: A newer version exists, installed for every account](images/menu-bar-12-update-available.png) | Only an administrator can update; the item opens a page that says how | The goodall icon in the menu bar; click it | 2026-12-16 |
| [Menu bar icon: Opening the update page](images/menu-bar-13-opening-update-page.png) | Update available… was chosen and the command is running | The goodall icon in the menu bar; click it | 2026-12-16 |

## Parts to reuse

| Screen | State | How to reach it | Taken |
|---|---|---|---|
| [Messages](images/parts-1-messages.png) | The error line, and the other messages, each with when to use it | Not a screen goodall shows: a guide for building one | 2026-12-15 |

