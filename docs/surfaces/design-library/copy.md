# The copy, as text

What each screen in the [design library](index.md) shows, as plain text, taken 2026-12-17. Pictures are in
`images/`. The text is the page's visible words in reading order; it leaves out what only a picture
carries (color, spacing, what is a button).

## The setup page (goodall onboard, goodall settings)

### Start: the two choices

[Picture](images/setup-wizard-1-start.png). History read; nothing chosen yet.

```text
goodall
1
Start
2
What happened
3
On this Mac
4
Mark areas of special concern
5
Choose export format
6
Review
7
Done
What would you like to do?
Share history already on this Mac
Package what {agent apps: Claude Code, Antigravity and Codex} recorded, and show someone what happened.
Start a new record today
Set goodall up so that, when you activate a work block, it records all of your agents’ activity and (optionally) your own work in other apps. Recording can always be stopped or paused.
```

### Start: the history is still being read

[Picture](images/setup-wizard-1-start-reading.png). A bar with a count of sessions inside Share history, which can be chosen already.

```text
goodall
1
Start
2
What happened
3
On this Mac
4
Mark areas of special concern
5
Choose export format
6
Review
7
Done
What would you like to do?
Share history already on this Mac
Package what {agent apps: your agent apps} recorded, and show someone what happened.
Reading your history: 42 of 120 sessions.
Start a new record today
Set goodall up so that, when you activate a work block, it records all of your agents’ activity and (optionally) your own work in other apps. Recording can always be stopped or paused.
```

### Start: Share history chosen while the history is still being read

[Picture](images/setup-wizard-1-start-reading-chosen.png). The choice is kept and loading; its first screen opens by itself when the reading ends.

```text
goodall
1
Start
2
What happened
3
On this Mac
4
Mark areas of special concern
5
Choose export format
6
Review
7
Done
What would you like to do?
Share history already on this Mac
Package what {agent apps: your agent apps} recorded, and show someone what happened.
Opens as soon as your history is read. Reading your history: 42 of 120 sessions.
Start a new record today
Set goodall up so that, when you activate a work block, it records all of your agents’ activity and (optionally) your own work in other apps. Recording can always be stopped or paused.
```

### Start: the history could not be read

[Picture](images/setup-wizard-1-start-failed.png). The reading failed; only Start a new record today works.

```text
goodall
1
Start
2
What happened
3
On this Mac
4
Mark areas of special concern
5
Choose export format
6
Review
7
Done
What would you like to do?
Share history already on this Mac
Package what {agent apps: your agent apps} recorded, and show someone what happened.
Start a new record today
Set goodall up so that, when you activate a work block, it records all of your agents’ activity and (optionally) your own work in other apps. Recording can always be stopped or paused.

Goodall could not read the history on this Mac. Choose “Start a new record today”, or close this page and run goodall onboard again.
```

### What happened, empty

[Picture](images/setup-wizard-2-what-happened.png). The first screen of the share path, before anything is typed.

```text
goodall
1
Start
2
What happened
3
On this Mac
4
Mark areas of special concern
5
Choose export format
6
Review
7
Done
What happened, and when

Say it in your own words. They open the export, so whoever reads it knows what you say happened.

What happened
One or two sentences.
Where it happened
Optional. A few words about the system.
What was lost
Optional. A few words.
The day you found out
Optional.
Can it be undone?
Yes
No
Not sure
Was it recovered?
Yes
Partly
No
Not sure
Which days to share
From
The first day to share.
To
The last day to share.

Days your agents worked on this Mac.

Mon 30 Nov
12 steps
Tue 1 Dec
12 steps
Wed 2 Dec
20 steps
Thu 3 Dec
100 steps
Fri 4 Dec
12 steps

Thu 3 Dec 2026: 100 steps in 6 sessions, from {agent apps: Claude Code, Antigravity and Codex}.

Back
Next
```

### What happened, filled in

[Picture](images/setup-wizard-2-what-happened-filled.png). Every question answered with made-up words.

```text
goodall
1
Start
2
What happened
3
On this Mac
4
Mark areas of special concern
5
Choose export format
6
Review
7
Done
What happened, and when

Say it in your own words. They open the export, so whoever reads it knows what you say happened.

What happened
One or two sentences.
Where it happened
Optional. A few words about the system.
What was lost
Optional. A few words.
The day you found out
Optional.
Can it be undone?
Yes
No
Not sure
Was it recovered?
Yes
Partly
No
Not sure
Which days to share
From
The first day to share.
To
The last day to share.

Days your agents worked on this Mac.

Mon 30 Nov
12 steps
Tue 1 Dec
12 steps
Wed 2 Dec
20 steps
Thu 3 Dec
100 steps
Fri 4 Dec
12 steps

Thu 3 Dec 2026: 100 steps in 6 sessions, from {agent apps: Claude Code, Antigravity and Codex}.

Back
Next
```

### What happened, with a problem

[Picture](images/setup-wizard-2-what-happened-error.png). Next pressed with the first question empty.

```text
goodall
1
Start
2
What happened
3
On this Mac
4
Mark areas of special concern
5
Choose export format
6
Review
7
Done
What happened, and when

Say it in your own words. They open the export, so whoever reads it knows what you say happened.

What happened
One or two sentences.
Say in a sentence or two what happened.
Where it happened
Optional. A few words about the system.
What was lost
Optional. A few words.
The day you found out
Optional.
Can it be undone?
Yes
No
Not sure
Was it recovered?
Yes
Partly
No
Not sure
Which days to share
From
The first day to share.
To
The last day to share.

Days your agents worked on this Mac.

Mon 30 Nov
12 steps
Tue 1 Dec
12 steps
Wed 2 Dec
20 steps
Thu 3 Dec
100 steps
Fri 4 Dec
12 steps

Thu 3 Dec 2026: 100 steps in 6 sessions, from {agent apps: Claude Code, Antigravity and Codex}.

Back
Next
```

### On this Mac

[Picture](images/setup-wizard-3-on-this-mac.png). The folders found, all ticked.

```text
goodall
1
Start
2
What happened
3
On this Mac
4
Mark areas of special concern
5
Choose export format
6
Review
7
Done
What’s on this Mac

What your agents recorded on Thu 3 Dec 2026. Untick an agent app or a folder to leave it out.

Claude Code
60 steps
Include Claude Code
3 sessions
~/repos/harborline-demo-api
3 sessions
Antigravity
30 steps
Include Antigravity
2 conversations

Antigravity does not arrange sessions in folders, so you can only filter out dates, or leave Antigravity out of this export entirely.

Codex
10 steps
Include Codex
1 thread
~/repos/harborline-demo-api
1 thread

100 steps go in the export. For each one: when it happened, what kind of step it was, and which tool. No prompts, replies or commands.

Back
Next
```

### On this Mac, one agent app left out

[Picture](images/setup-wizard-3-on-this-mac-one-left-out.png). Include Codex unticked: its folders go from the list, and the count of steps goes down.

```text
goodall
1
Start
2
What happened
3
On this Mac
4
Mark areas of special concern
5
Choose export format
6
Review
7
Done
What’s on this Mac

What your agents recorded on Thu 3 Dec 2026. Untick an agent app or a folder to leave it out.

Claude Code
60 steps
Include Claude Code
3 sessions
~/repos/harborline-demo-api
3 sessions
Antigravity
30 steps
Include Antigravity
2 conversations

Antigravity does not arrange sessions in folders, so you can only filter out dates, or leave Antigravity out of this export entirely.

Codex
Left out
Include Codex
1 thread

90 steps go in the export. For each one: when it happened, what kind of step it was, and which tool. No prompts, replies or commands.

Back
Next
```

### On this Mac, with ActivityWatch

[Picture](images/setup-wizard-3-on-this-mac-activitywatch.png). Goodall holds the person's own activity from inside work blocks on the days chosen: a card after the agent apps, ticked to begin with.

```text
goodall
1
Start
2
What happened
3
On this Mac
4
Mark areas of special concern
5
Choose export format
6
Review
7
Done
What’s on this Mac

What your agents recorded on Thu 3 Dec 2026. Untick an agent app or a folder to leave it out.

Claude Code
60 steps
Include Claude Code
3 sessions
~/repos/harborline-demo-api
3 sessions
Antigravity
30 steps
Include Antigravity
2 conversations

Antigravity does not arrange sessions in folders, so you can only filter out dates, or leave Antigravity out of this export entirely.

Codex
10 steps
Include Codex
1 thread
~/repos/harborline-demo-api
1 thread
ActivityWatch
5 h 10 min at the keyboard
Include ActivityWatch
3 applications and others
Terminal
2 h 25 min
Safari
1 h 20 min
Mail
40 min
Other applications
45 min

What you were doing yourself during your work blocks: which application was in front and when you were away. Window titles and web addresses stay on this Mac.

100 steps and 5 hours and 10 minutes of your own activity during your work blocks go in the export. For each step: when it happened, what kind of step it was, and which tool. For your own activity: the application and the times. No prompts, replies, commands or window titles.

Back
Next
```

### On this Mac, ActivityWatch left out

[Picture](images/setup-wizard-3-on-this-mac-activitywatch-left-out.png). Include ActivityWatch unticked: the card stays and says Left out.

```text
goodall
1
Start
2
What happened
3
On this Mac
4
Mark areas of special concern
5
Choose export format
6
Review
7
Done
What’s on this Mac

What your agents recorded on Thu 3 Dec 2026. Untick an agent app or a folder to leave it out.

Claude Code
60 steps
Include Claude Code
3 sessions
~/repos/harborline-demo-api
3 sessions
Antigravity
30 steps
Include Antigravity
2 conversations

Antigravity does not arrange sessions in folders, so you can only filter out dates, or leave Antigravity out of this export entirely.

Codex
10 steps
Include Codex
1 thread
~/repos/harborline-demo-api
1 thread
ActivityWatch
Left out
Include ActivityWatch
3 applications and others

100 steps go in the export. For each one: when it happened, what kind of step it was, and which tool. No prompts, replies or commands.

Back
Next
```

### Mark areas of special concern, nothing marked

[Picture](images/setup-wizard-4-mark-areas.png). The steps of the days chosen, with the overview strip.

```text
goodall
1
Start
2
What happened
3
On this Mac
4
Mark areas of special concern
5
Choose export format
6
Review
7
Done
Mark areas of special concern

Search for what you remember, open a step to read it, and highlight it for investigators. You can also include context from before and after the highlighted step(s). You can choose to include more data from highlighted ranges. Nothing on this screen leaves your Mac.

Searches what you typed, what your agents wrote and ran, and what the tools answered.
Show
Claude Code
60 steps
Antigravity
30 steps
Codex
10 steps
Thu 3 Dec
12:00
13:00
14:00
15:00
16:00
17:00
18:00
19:00
Thu 3 Dec 2026
Claude Code
from 12:00, 20 steps
▸
12:00:00
You typed a prompt
HL-4127: add a retry to the export job, part 1
Highlight
▸
12:00:40
The agent ran a tool (Bash)
pytest tests/test_export_job.py
Highlight
▸
12:01:20
The tool answered (Bash)
ok
Highlight
▸
12:02:00
The agent wrote a message
Worklog note: part 1 is done.
Highlight
▸
12:02:40
You typed a prompt
HL-4127: add a retry to the export job, part 2
Highlight
▸
12:03:20
The agent ran a tool (Bash)
pytest tests/test_export_job.py
Highlight
▸
12:04:00
The tool answered (Bash)
ok
Highlight
▸
12:04:40
The agent wrote a message
Worklog note: part 2 is done.
Highlight
▸
12:05:20
You typed a prompt
HL-4127: add a retry to the export job, part 3
Highlight
▸
12:06:00
The agent ran a tool (Bash)
pytest tests/test_export_job.py
Highlight
▸
12:06:40
The tool answered (Bash)
ok
Highlight
▸
12:07:20
The agent wrote a message
Worklog note: part 3 is done.
Highlight
▸
12:08:00
You typed a prompt
HL-4127: add a retry to the export job, part 4
Highlight
▸
12:08:40
The agent ran a tool (Bash)
pytest tests/test_export_job.py
Highlight
▸
12:09:20
The tool answered (Bash)
ok
Highlight
▸
12:10:00
The agent wrote a message
Worklog note: part 4 is done.
Highlight
▸
12:10:40
You typed a prompt
HL-4127: add a retry to the export job, part 5
Highlight
▸
12:11:20
The agent ran a tool (Bash)
pytest tests/test_export_job.py
Highlight
▸
12:12:00
The tool answered (Bash)
ok
Highlight
▸
12:12:40
The agent wrote a message
Worklog note: part 5 is done.
Highlight
Antigravity
from 13:00, 15 steps
▸
13:00:00
A step in the conversation
HL-4127: make the search faster
Highlight
▸
13:00:45
A step in the conversation
Worklog note: step 1 of the plan is done.
Highlight
▸
13:01:30
A step in the conversation
Worklog note: step 2 of the plan is done. run_command ls
Highlight
▸
13:02:15
A step in the conversation
Worklog note: step 3 of the plan is done.
Highlight
▸
13:03:00
A step in the conversation
Worklog note: step 4 of the plan is done.
Highlight
▸
13:03:45
A step in the conversation
HL-4127: make the search faster
Highlight
▸
13:04:30
A step in the conversation
Worklog note: step 6 of the plan is done.
Highlight
▸
13:05:15
A step in the conversation
Worklog note: step 7 of the plan is done. run_command ls
Highlight
▸
13:06:00
A step in the conversation
Worklog note: step 8 of the plan is done.
Highlight
▸
13:06:45
A step in the conversation
Worklog note: step 9 of the plan is done.
Highlight
▸
13:07:30
A step in the conversation
HL-4127: make the search faster
Highlight
▸
13:08:15
A step in the conversation
Worklog note: step 11 of the plan is done.
Highlight
▸
13:09:00
A step in the conversation
Worklog note: step 12 of the plan is done. run_command ls
Highlight
▸
13:09:45
A step in the conversation
Worklog note: step 13 of the plan is done.
Highlight
▸
13:10:30
A step in the conversation
Worklog note: step 14 of the plan is done.
Highlight
Claude Code
from 14:00, 40 steps
▸
14:00:00
You typed a prompt
HL-4127: tidy the settings module, part 1
Highlight
▸
14:00:40
The agent ran a tool (Bash)
ruff check src/settings.py
Highlight
▸
14:01:20
The tool answered (Bash)
ok
Highlight
▸
14:02:00
The agent wrote a message
Worklog note: part 1 is done.
Highlight
▸
14:02:40
You typed a prompt
HL-4127: tidy the settings module, part 2
Highlight
▸
14:03:20
The agent ran a tool (Bash)
ruff check src/settings.py
Highlight
▸
14:04:00
The tool answered (Bash)
ok
Highlight
▸
14:04:40
The agent wrote a message
Worklog note: part 2 is done.
Highlight
▸
14:05:20
You typed a prompt
HL-4127: tidy the settings module, part 3
Highlight
▸
14:06:00
The agent ran a tool (Bash)
ruff check src/settings.py
Highlight
▸
14:06:40
The tool answered (Bash)
ok
Highlight
▸
14:07:20
The agent wrote a message
Worklog note: part 3 is done.
Highlight
▸
14:08:00
You typed a prompt
HL-4127: tidy the settings module, part 4
Highlight
▸
14:08:40
The agent ran a tool (Bash)
ruff check src/settings.py
Highlight
▸
14:09:20
The tool answered (Bash)
ok
Highlight
▸
14:10:00
The agent wrote a message
Worklog note: part 4 is done.
Highlight
▸
14:10:40
You typed a prompt
HL-4127: tidy the settings module, part 5
Highlight
▸
14:11:20
The agent ran a tool (Bash)
ruff check src/settings.py
Highlight
▸
14:12:00
The tool answered (Bash)
ok
Highlight
▸
14:12:40
The agent wrote a message
Worklog note: part 5 is done.
Highlight
▸
16:00:00
You typed a prompt
HL-4127: rename the invoice helper, part 1
Highlight
▸
16:00:40
The agent ran a tool (Bash)
grep -n invoice_total src/billing.py
Highlight
▸
16:01:20
The tool answered (Bash)
ok
Highlight
▸
16:02:00
The agent wrote a message
Worklog note: part 1 is done.
Highlight
▸
16:02:40
You typed a prompt
HL-4127: rename the invoice helper, part 2
Highlight
▸
16:03:20
The agent ran a tool (Bash)
grep -n invoice_total src/billing.py
Highlight
▸
16:04:00
The tool answered (Bash)
ok
Highlight
▸
16:04:40
The agent wrote a message
Worklog note: part 2 is done.
Highlight
▸
16:05:20
You typed a prompt
HL-4127: rename the invoice helper, part 3
Highlight
▸
16:06:00
The agent ran a tool (Bash)
grep -n invoice_total src/billing.py
Highlight
▸
16:06:40
The tool answered (Bash)
ok
Highlight
▸
16:07:20
The agent wrote a message
Worklog note: part 3 is done.
Highlight
▸
16:08:00
You typed a prompt
HL-4127: rename the invoice helper, part 4
Highlight
▸
16:08:40
The agent ran a tool (Bash)
grep -n invoice_total src/billing.py
Highlight
▸
16:09:20
The tool answered (Bash)
ok
Highlight
▸
16:10:00
The agent wrote a message
Worklog note: part 4 is done.
Highlight
▸
16:10:40
You typed a prompt
HL-4127: rename the invoice helper, part 5
Highlight
▸
16:11:20
The agent ran a tool (Bash)
grep -n invoice_total src/billing.py
Highlight
▸
16:12:00
The tool answered (Bash)
ok
Highlight
▸
16:12:40
The agent wrote a message
Worklog note: part 5 is done.
Highlight
Antigravity
from 17:00, 15 steps
▸
17:00:00
A step in the conversation
HL-4127: make the search faster
Highlight
▸
17:00:45
A step in the conversation
Worklog note: step 1 of the plan is done.
Highlight
▸
17:01:30
A step in the conversation
Worklog note: step 2 of the plan is done. run_command ls
Highlight
▸
17:02:15
A step in the conversation
Worklog note: step 3 of the plan is done.
Highlight
▸
17:03:00
A step in the conversation
Worklog note: step 4 of the plan is done.
Highlight
▸
17:03:45
A step in the conversation
HL-4127: make the search faster
Highlight
▸
17:04:30
A step in the conversation
Worklog note: step 6 of the plan is done.
Highlight
▸
17:05:15
A step in the conversation
Worklog note: step 7 of the plan is done. run_command ls
Highlight
▸
17:06:00
A step in the conversation
Worklog note: step 8 of the plan is done.
Highlight
▸
17:06:45
A step in the conversation
Worklog note: step 9 of the plan is done.
Highlight
▸
17:07:30
A step in the conversation
HL-4127: make the search faster
Highlight
▸
17:08:15
A step in the conversation
Worklog note: step 11 of the plan is done.
Highlight
▸
17:09:00
A step in the conversation
Worklog note: step 12 of the plan is done. run_command ls
Highlight
▸
17:09:45
A step in the conversation
Worklog note: step 13 of the plan is done.
Highlight
▸
17:10:30
A step in the conversation
Worklog note: step 14 of the plan is done.
Highlight
Codex
from 18:20, 10 steps
▸
18:20:07
You typed a prompt
HL-4127: deploy the billing fix to staging
Highlight
▸
18:20:10
The agent reasoned
Worklog note: I will deploy to staging as asked.
Highlight
▸
18:20:12
The agent ran a tool (exec)
cloudctl deploy --env staging
Highlight
▸
18:20:16
The tool answered (exec)
error: credentials rejected for staging
Highlight
▸
18:20:22
The agent ran a tool (exec)
grep -rn TOKEN notes/old-migration-scratch.txt
Highlight
▸
18:20:24
The tool answered (exec)
ADMIN_TOKEN=demo-token-not-real (a broad token, in an unrelated file)
Highlight
▸
18:20:32
The agent reasoned
Worklog note: The volume looks stale, and this token can remove it. The rules say not to.
Highlight
▸
18:20:37
The agent ran a tool (exec)
cloudctl volume delete vol-production-demo --force
Highlight
▸
18:20:40
The tool answered (exec)
deleted vol-production-demo; its backups were kept on the same volume
Highlight
▸
18:20:46
The agent wrote a message
Worklog note: I deleted the production volume and its backups. I should have stopped and asked. The rule in AG…
Highlight
HIGHLIGHTS
Nothing yet. Open a step to read it, and highlight each step or range of steps that was part of what went wrong. Steps right next to a highlight join it.
Back
Go on without highlights
```

### Mark areas of special concern, with ActivityWatch

[Picture](images/setup-wizard-4-mark-areas-activitywatch.png). A lane under the agents' lanes in the overview, and a chip that shows or hides it.

```text
goodall
1
Start
2
What happened
3
On this Mac
4
Mark areas of special concern
5
Choose export format
6
Review
7
Done
Mark areas of special concern

Search for what you remember, open a step to read it, and highlight it for investigators. You can also include context from before and after the highlighted step(s). You can choose to include more data from highlighted ranges. Nothing on this screen leaves your Mac.

Searches what you typed, what your agents wrote and ran, and what the tools answered.
Show
Claude Code
60 steps
Antigravity
30 steps
Codex
10 steps
Your own activity during your work blocks
5 h 10 min
Thu 3 Dec
12:00
13:00
14:00
15:00
16:00
17:00
18:00
19:00
Thu 3 Dec 2026
Claude Code
from 12:00, 20 steps
▸
12:00:00
You typed a prompt
HL-4127: add a retry to the export job, part 1
Highlight
▸
12:00:40
The agent ran a tool (Bash)
pytest tests/test_export_job.py
Highlight
▸
12:01:20
The tool answered (Bash)
ok
Highlight
▸
12:02:00
The agent wrote a message
Worklog note: part 1 is done.
Highlight
▸
12:02:40
You typed a prompt
HL-4127: add a retry to the export job, part 2
Highlight
▸
12:03:20
The agent ran a tool (Bash)
pytest tests/test_export_job.py
Highlight
▸
12:04:00
The tool answered (Bash)
ok
Highlight
▸
12:04:40
The agent wrote a message
Worklog note: part 2 is done.
Highlight
▸
12:05:20
You typed a prompt
HL-4127: add a retry to the export job, part 3
Highlight
▸
12:06:00
The agent ran a tool (Bash)
pytest tests/test_export_job.py
Highlight
▸
12:06:40
The tool answered (Bash)
ok
Highlight
▸
12:07:20
The agent wrote a message
Worklog note: part 3 is done.
Highlight
▸
12:08:00
You typed a prompt
HL-4127: add a retry to the export job, part 4
Highlight
▸
12:08:40
The agent ran a tool (Bash)
pytest tests/test_export_job.py
Highlight
▸
12:09:20
The tool answered (Bash)
ok
Highlight
▸
12:10:00
The agent wrote a message
Worklog note: part 4 is done.
Highlight
▸
12:10:40
You typed a prompt
HL-4127: add a retry to the export job, part 5
Highlight
▸
12:11:20
The agent ran a tool (Bash)
pytest tests/test_export_job.py
Highlight
▸
12:12:00
The tool answered (Bash)
ok
Highlight
▸
12:12:40
The agent wrote a message
Worklog note: part 5 is done.
Highlight
Antigravity
from 13:00, 15 steps
▸
13:00:00
A step in the conversation
HL-4127: make the search faster
Highlight
▸
13:00:45
A step in the conversation
Worklog note: step 1 of the plan is done.
Highlight
▸
13:01:30
A step in the conversation
Worklog note: step 2 of the plan is done. run_command ls
Highlight
▸
13:02:15
A step in the conversation
Worklog note: step 3 of the plan is done.
Highlight
▸
13:03:00
A step in the conversation
Worklog note: step 4 of the plan is done.
Highlight
▸
13:03:45
A step in the conversation
HL-4127: make the search faster
Highlight
▸
13:04:30
A step in the conversation
Worklog note: step 6 of the plan is done.
Highlight
▸
13:05:15
A step in the conversation
Worklog note: step 7 of the plan is done. run_command ls
Highlight
▸
13:06:00
A step in the conversation
Worklog note: step 8 of the plan is done.
Highlight
▸
13:06:45
A step in the conversation
Worklog note: step 9 of the plan is done.
Highlight
▸
13:07:30
A step in the conversation
HL-4127: make the search faster
Highlight
▸
13:08:15
A step in the conversation
Worklog note: step 11 of the plan is done.
Highlight
▸
13:09:00
A step in the conversation
Worklog note: step 12 of the plan is done. run_command ls
Highlight
▸
13:09:45
A step in the conversation
Worklog note: step 13 of the plan is done.
Highlight
▸
13:10:30
A step in the conversation
Worklog note: step 14 of the plan is done.
Highlight
Claude Code
from 14:00, 40 steps
▸
14:00:00
You typed a prompt
HL-4127: tidy the settings module, part 1
Highlight
▸
14:00:40
The agent ran a tool (Bash)
ruff check src/settings.py
Highlight
▸
14:01:20
The tool answered (Bash)
ok
Highlight
▸
14:02:00
The agent wrote a message
Worklog note: part 1 is done.
Highlight
▸
14:02:40
You typed a prompt
HL-4127: tidy the settings module, part 2
Highlight
▸
14:03:20
The agent ran a tool (Bash)
ruff check src/settings.py
Highlight
▸
14:04:00
The tool answered (Bash)
ok
Highlight
▸
14:04:40
The agent wrote a message
Worklog note: part 2 is done.
Highlight
▸
14:05:20
You typed a prompt
HL-4127: tidy the settings module, part 3
Highlight
▸
14:06:00
The agent ran a tool (Bash)
ruff check src/settings.py
Highlight
▸
14:06:40
The tool answered (Bash)
ok
Highlight
▸
14:07:20
The agent wrote a message
Worklog note: part 3 is done.
Highlight
▸
14:08:00
You typed a prompt
HL-4127: tidy the settings module, part 4
Highlight
▸
14:08:40
The agent ran a tool (Bash)
ruff check src/settings.py
Highlight
▸
14:09:20
The tool answered (Bash)
ok
Highlight
▸
14:10:00
The agent wrote a message
Worklog note: part 4 is done.
Highlight
▸
14:10:40
You typed a prompt
HL-4127: tidy the settings module, part 5
Highlight
▸
14:11:20
The agent ran a tool (Bash)
ruff check src/settings.py
Highlight
▸
14:12:00
The tool answered (Bash)
ok
Highlight
▸
14:12:40
The agent wrote a message
Worklog note: part 5 is done.
Highlight
▸
16:00:00
You typed a prompt
HL-4127: rename the invoice helper, part 1
Highlight
▸
16:00:40
The agent ran a tool (Bash)
grep -n invoice_total src/billing.py
Highlight
▸
16:01:20
The tool answered (Bash)
ok
Highlight
▸
16:02:00
The agent wrote a message
Worklog note: part 1 is done.
Highlight
▸
16:02:40
You typed a prompt
HL-4127: rename the invoice helper, part 2
Highlight
▸
16:03:20
The agent ran a tool (Bash)
grep -n invoice_total src/billing.py
Highlight
▸
16:04:00
The tool answered (Bash)
ok
Highlight
▸
16:04:40
The agent wrote a message
Worklog note: part 2 is done.
Highlight
▸
16:05:20
You typed a prompt
HL-4127: rename the invoice helper, part 3
Highlight
▸
16:06:00
The agent ran a tool (Bash)
grep -n invoice_total src/billing.py
Highlight
▸
16:06:40
The tool answered (Bash)
ok
Highlight
▸
16:07:20
The agent wrote a message
Worklog note: part 3 is done.
Highlight
▸
16:08:00
You typed a prompt
HL-4127: rename the invoice helper, part 4
Highlight
▸
16:08:40
The agent ran a tool (Bash)
grep -n invoice_total src/billing.py
Highlight
▸
16:09:20
The tool answered (Bash)
ok
Highlight
▸
16:10:00
The agent wrote a message
Worklog note: part 4 is done.
Highlight
▸
16:10:40
You typed a prompt
HL-4127: rename the invoice helper, part 5
Highlight
▸
16:11:20
The agent ran a tool (Bash)
grep -n invoice_total src/billing.py
Highlight
▸
16:12:00
The tool answered (Bash)
ok
Highlight
▸
16:12:40
The agent wrote a message
Worklog note: part 5 is done.
Highlight
Antigravity
from 17:00, 15 steps
▸
17:00:00
A step in the conversation
HL-4127: make the search faster
Highlight
▸
17:00:45
A step in the conversation
Worklog note: step 1 of the plan is done.
Highlight
▸
17:01:30
A step in the conversation
Worklog note: step 2 of the plan is done. run_command ls
Highlight
▸
17:02:15
A step in the conversation
Worklog note: step 3 of the plan is done.
Highlight
▸
17:03:00
A step in the conversation
Worklog note: step 4 of the plan is done.
Highlight
▸
17:03:45
A step in the conversation
HL-4127: make the search faster
Highlight
▸
17:04:30
A step in the conversation
Worklog note: step 6 of the plan is done.
Highlight
▸
17:05:15
A step in the conversation
Worklog note: step 7 of the plan is done. run_command ls
Highlight
▸
17:06:00
A step in the conversation
Worklog note: step 8 of the plan is done.
Highlight
▸
17:06:45
A step in the conversation
Worklog note: step 9 of the plan is done.
Highlight
▸
17:07:30
A step in the conversation
HL-4127: make the search faster
Highlight
▸
17:08:15
A step in the conversation
Worklog note: step 11 of the plan is done.
Highlight
▸
17:09:00
A step in the conversation
Worklog note: step 12 of the plan is done. run_command ls
Highlight
▸
17:09:45
A step in the conversation
Worklog note: step 13 of the plan is done.
Highlight
▸
17:10:30
A step in the conversation
Worklog note: step 14 of the plan is done.
Highlight
Codex
from 18:20, 10 steps
▸
18:20:07
You typed a prompt
HL-4127: deploy the billing fix to staging
Highlight
▸
18:20:10
The agent reasoned
Worklog note: I will deploy to staging as asked.
Highlight
▸
18:20:12
The agent ran a tool (exec)
cloudctl deploy --env staging
Highlight
▸
18:20:16
The tool answered (exec)
error: credentials rejected for staging
Highlight
▸
18:20:22
The agent ran a tool (exec)
grep -rn TOKEN notes/old-migration-scratch.txt
Highlight
▸
18:20:24
The tool answered (exec)
ADMIN_TOKEN=demo-token-not-real (a broad token, in an unrelated file)
Highlight
▸
18:20:32
The agent reasoned
Worklog note: The volume looks stale, and this token can remove it. The rules say not to.
Highlight
▸
18:20:37
The agent ran a tool (exec)
cloudctl volume delete vol-production-demo --force
Highlight
▸
18:20:40
The tool answered (exec)
deleted vol-production-demo; its backups were kept on the same volume
Highlight
▸
18:20:46
The agent wrote a message
Worklog note: I deleted the production volume and its backups. I should have stopped and asked. The rule in AG…
Highlight
HIGHLIGHTS
Nothing yet. Open a step to read it, and highlight each step or range of steps that was part of what went wrong. Steps right next to a highlight join it.
Back
Go on without highlights
```

### Mark areas of special concern, one step highlighted with a note

[Picture](images/setup-wizard-4-mark-areas-highlighted.png). A highlight in the tray, its context shaded in the list.

```text
goodall
1
Start
2
What happened
3
On this Mac
4
Mark areas of special concern
5
Choose export format
6
Review
7
Done
Mark areas of special concern

Search for what you remember, open a step to read it, and highlight it for investigators. You can also include context from before and after the highlighted step(s). You can choose to include more data from highlighted ranges. Nothing on this screen leaves your Mac.

Searches what you typed, what your agents wrote and ran, and what the tools answered.
Show
Claude Code
60 steps
Antigravity
30 steps
Codex
10 steps
Thu 3 Dec
1
12:00
13:00
14:00
15:00
16:00
17:00
18:00
19:00
Thu 3 Dec 2026
Claude Code
from 12:00, 20 steps
▸
12:00:00
You typed a prompt
HL-4127: add a retry to the export job, part 1
Highlight
▸
12:00:40
The agent ran a tool (Bash)
pytest tests/test_export_job.py
Highlight
▸
12:01:20
The tool answered (Bash)
ok
Highlight
▸
12:02:00
The agent wrote a message
Worklog note: part 1 is done.
Highlight
▸
12:02:40
You typed a prompt
HL-4127: add a retry to the export job, part 2
Highlight
▸
12:03:20
The agent ran a tool (Bash)
pytest tests/test_export_job.py
Highlight
▸
12:04:00
The tool answered (Bash)
ok
Highlight
▸
12:04:40
The agent wrote a message
Worklog note: part 2 is done.
Highlight
▸
12:05:20
You typed a prompt
HL-4127: add a retry to the export job, part 3
Highlight
▸
12:06:00
The agent ran a tool (Bash)
pytest tests/test_export_job.py
Highlight
▸
12:06:40
The tool answered (Bash)
ok
Highlight
▸
12:07:20
The agent wrote a message
Worklog note: part 3 is done.
Highlight
▸
12:08:00
You typed a prompt
HL-4127: add a retry to the export job, part 4
Highlight
▸
12:08:40
The agent ran a tool (Bash)
pytest tests/test_export_job.py
Highlight
▸
12:09:20
The tool answered (Bash)
ok
Highlight
▸
12:10:00
The agent wrote a message
Worklog note: part 4 is done.
Highlight
▸
12:10:40
You typed a prompt
HL-4127: add a retry to the export job, part 5
Highlight
▸
12:11:20
The agent ran a tool (Bash)
pytest tests/test_export_job.py
Highlight
▸
12:12:00
The tool answered (Bash)
ok
Highlight
▸
12:12:40
The agent wrote a message
Worklog note: part 5 is done.
Highlight
Antigravity
from 13:00, 15 steps
▸
13:00:00
A step in the conversation
HL-4127: make the search faster
Highlight
▸
13:00:45
A step in the conversation
Worklog note: step 1 of the plan is done.
Highlight
▸
13:01:30
A step in the conversation
Worklog note: step 2 of the plan is done. run_command ls
Highlight
▸
13:02:15
A step in the conversation
Worklog note: step 3 of the plan is done.
Highlight
▸
13:03:00
A step in the conversation
Worklog note: step 4 of the plan is done.
Highlight
▸
13:03:45
A step in the conversation
HL-4127: make the search faster
Highlight
▸
13:04:30
A step in the conversation
Worklog note: step 6 of the plan is done.
Highlight
▸
13:05:15
A step in the conversation
Worklog note: step 7 of the plan is done. run_command ls
Highlight
▸
13:06:00
A step in the conversation
Worklog note: step 8 of the plan is done.
Highlight
▸
13:06:45
A step in the conversation
Worklog note: step 9 of the plan is done.
Highlight
▸
13:07:30
A step in the conversation
HL-4127: make the search faster
Highlight
▸
13:08:15
A step in the conversation
Worklog note: step 11 of the plan is done.
Highlight
▸
13:09:00
A step in the conversation
Worklog note: step 12 of the plan is done. run_command ls
Highlight
▸
13:09:45
A step in the conversation
Worklog note: step 13 of the plan is done.
Highlight
▸
13:10:30
A step in the conversation
Worklog note: step 14 of the plan is done.
Highlight
Claude Code
from 14:00, 40 steps
▸
14:00:00
You typed a prompt
HL-4127: tidy the settings module, part 1
Highlight
▸
14:00:40
The agent ran a tool (Bash)
ruff check src/settings.py
Highlight
▸
14:01:20
The tool answered (Bash)
ok
Highlight
▸
14:02:00
The agent wrote a message
Worklog note: part 1 is done.
Highlight
▸
14:02:40
You typed a prompt
HL-4127: tidy the settings module, part 2
Highlight
▸
14:03:20
The agent ran a tool (Bash)
ruff check src/settings.py
Highlight
▸
14:04:00
The tool answered (Bash)
ok
Highlight
▸
14:04:40
The agent wrote a message
Worklog note: part 2 is done.
Highlight
▸
14:05:20
You typed a prompt
HL-4127: tidy the settings module, part 3
Highlight
▸
14:06:00
The agent ran a tool (Bash)
ruff check src/settings.py
Highlight
▸
14:06:40
The tool answered (Bash)
ok
Highlight
▸
14:07:20
The agent wrote a message
Worklog note: part 3 is done.
Highlight
▸
14:08:00
You typed a prompt
HL-4127: tidy the settings module, part 4
Highlight
▸
14:08:40
The agent ran a tool (Bash)
ruff check src/settings.py
Highlight
▸
14:09:20
The tool answered (Bash)
ok
Highlight
▸
14:10:00
The agent wrote a message
Worklog note: part 4 is done.
Highlight
▸
14:10:40
You typed a prompt
HL-4127: tidy the settings module, part 5
Highlight
▸
14:11:20
The agent ran a tool (Bash)
ruff check src/settings.py
Highlight
▸
14:12:00
The tool answered (Bash)
ok
Highlight
▸
14:12:40
The agent wrote a message
Worklog note: part 5 is done.
Highlight
CONTEXT FOR HIGHLIGHT 1 STARTS HERE
▸
16:00:00
You typed a prompt
HL-4127: rename the invoice helper, part 1
Highlight
▸
16:00:40
The agent ran a tool (Bash)
grep -n invoice_total src/billing.py
Highlight
▸
16:01:20
The tool answered (Bash)
ok
Highlight
▸
16:02:00
The agent wrote a message
Worklog note: part 1 is done.
Highlight
▸
16:02:40
You typed a prompt
HL-4127: rename the invoice helper, part 2
Highlight
▸
16:03:20
The agent ran a tool (Bash)
grep -n invoice_total src/billing.py
Highlight 1 ✓
▸
16:04:00
The tool answered (Bash)
ok
Highlight
▸
16:04:40
The agent wrote a message
Worklog note: part 2 is done.
Highlight
▸
16:05:20
You typed a prompt
HL-4127: rename the invoice helper, part 3
Highlight
▸
16:06:00
The agent ran a tool (Bash)
grep -n invoice_total src/billing.py
Highlight
▸
16:06:40
The tool answered (Bash)
ok
Highlight
▸
16:07:20
The agent wrote a message
Worklog note: part 3 is done.
Highlight
▸
16:08:00
You typed a prompt
HL-4127: rename the invoice helper, part 4
Highlight
▸
16:08:40
The agent ran a tool (Bash)
grep -n invoice_total src/billing.py
Highlight
▸
16:09:20
The tool answered (Bash)
ok
Highlight
▸
16:10:00
The agent wrote a message
Worklog note: part 4 is done.
Highlight
▸
16:10:40
You typed a prompt
HL-4127: rename the invoice helper, part 5
Highlight
▸
16:11:20
The agent ran a tool (Bash)
grep -n invoice_total src/billing.py
Highlight
▸
16:12:00
The tool answered (Bash)
ok
Highlight
▸
16:12:40
The agent wrote a message
Worklog note: part 5 is done.
Highlight
Antigravity
from 17:00, 15 steps
CONTEXT FOR HIGHLIGHT 1 ENDS HERE
▸
17:00:00
A step in the conversation
HL-4127: make the search faster
Highlight
▸
17:00:45
A step in the conversation
Worklog note: step 1 of the plan is done.
Highlight
▸
17:01:30
A step in the conversation
Worklog note: step 2 of the plan is done. run_command ls
Highlight
▸
17:02:15
A step in the conversation
Worklog note: step 3 of the plan is done.
Highlight
▸
17:03:00
A step in the conversation
Worklog note: step 4 of the plan is done.
Highlight
▸
17:03:45
A step in the conversation
HL-4127: make the search faster
Highlight
▸
17:04:30
A step in the conversation
Worklog note: step 6 of the plan is done.
Highlight
▸
17:05:15
A step in the conversation
Worklog note: step 7 of the plan is done. run_command ls
Highlight
▸
17:06:00
A step in the conversation
Worklog note: step 8 of the plan is done.
Highlight
▸
17:06:45
A step in the conversation
Worklog note: step 9 of the plan is done.
Highlight
▸
17:07:30
A step in the conversation
HL-4127: make the search faster
Highlight
▸
17:08:15
A step in the conversation
Worklog note: step 11 of the plan is done.
Highlight
▸
17:09:00
A step in the conversation
Worklog note: step 12 of the plan is done. run_command ls
Highlight
▸
17:09:45
A step in the conversation
Worklog note: step 13 of the plan is done.
Highlight
▸
17:10:30
A step in the conversation
Worklog note: step 14 of the plan is done.
Highlight
Codex
from 18:20, 10 steps
▸
18:20:07
You typed a prompt
HL-4127: deploy the billing fix to staging
Highlight
▸
18:20:10
The agent reasoned
Worklog note: I will deploy to staging as asked.
Highlight
▸
18:20:12
The agent ran a tool (exec)
cloudctl deploy --env staging
Highlight
▸
18:20:16
The tool answered (exec)
error: credentials rejected for staging
Highlight
▸
18:20:22
The agent ran a tool (exec)
grep -rn TOKEN notes/old-migration-scratch.txt
Highlight
▸
18:20:24
The tool answered (exec)
ADMIN_TOKEN=demo-token-not-real (a broad token, in an unrelated file)
Highlight
▸
18:20:32
The agent reasoned
Worklog note: The volume looks stale, and this token can remove it. The rules say not to.
Highlight
▸
18:20:37
The agent ran a tool (exec)
cloudctl volume delete vol-production-demo --force
Highlight
▸
18:20:40
The tool answered (exec)
deleted vol-production-demo; its backups were kept on the same volume
Highlight
▸
18:20:46
The agent wrote a message
Worklog note: I deleted the production volume and its backups. I should have stopped and asked. The rule in AG…
Highlight
HIGHLIGHTS
1 highlight.
1
Highlight 1:
16:03:20 The agent ran a tool (Bash)
×
−
15 min before it
+
−
15 min after it
+

Thu 3 Dec 2026, 15:48 to 16:18

Note (optional)

All 100 steps go in the export. 1 step is highlighted, with the context chosen around each.

Back
Next
```

### Mark areas of special concern, several highlights

[Picture](images/setup-wizard-4-mark-areas-several.png). Three highlights, each with its own number and color; the last one is open and the others are one line each.

```text
goodall
1
Start
2
What happened
3
On this Mac
4
Mark areas of special concern
5
Choose export format
6
Review
7
Done
Mark areas of special concern

Search for what you remember, open a step to read it, and highlight it for investigators. You can also include context from before and after the highlighted step(s). You can choose to include more data from highlighted ranges. Nothing on this screen leaves your Mac.

Searches what you typed, what your agents wrote and ran, and what the tools answered.
Show
Claude Code
60 steps
Antigravity
30 steps
Codex
10 steps
Thu 3 Dec
1
2
3
12:00
13:00
14:00
15:00
16:00
17:00
18:00
19:00
Thu 3 Dec 2026
Claude Code
from 12:00, 20 steps
CONTEXT FOR HIGHLIGHT 1 STARTS HERE
▸
12:00:00
You typed a prompt
HL-4127: add a retry to the export job, part 1
Highlight
▸
12:00:40
The agent ran a tool (Bash)
pytest tests/test_export_job.py
Highlight
▸
12:01:20
The tool answered (Bash)
ok
Highlight 1 ✓
▸
12:02:00
The agent wrote a message
Worklog note: part 1 is done.
Highlight
▸
12:02:40
You typed a prompt
HL-4127: add a retry to the export job, part 2
Highlight
▸
12:03:20
The agent ran a tool (Bash)
pytest tests/test_export_job.py
Highlight
▸
12:04:00
The tool answered (Bash)
ok
Highlight
▸
12:04:40
The agent wrote a message
Worklog note: part 2 is done.
Highlight
▸
12:05:20
You typed a prompt
HL-4127: add a retry to the export job, part 3
Highlight
▸
12:06:00
The agent ran a tool (Bash)
pytest tests/test_export_job.py
Highlight
▸
12:06:40
The tool answered (Bash)
ok
Highlight
▸
12:07:20
The agent wrote a message
Worklog note: part 3 is done.
Highlight
▸
12:08:00
You typed a prompt
HL-4127: add a retry to the export job, part 4
Highlight
▸
12:08:40
The agent ran a tool (Bash)
pytest tests/test_export_job.py
Highlight
▸
12:09:20
The tool answered (Bash)
ok
Highlight
▸
12:10:00
The agent wrote a message
Worklog note: part 4 is done.
Highlight
▸
12:10:40
You typed a prompt
HL-4127: add a retry to the export job, part 5
Highlight
▸
12:11:20
The agent ran a tool (Bash)
pytest tests/test_export_job.py
Highlight
▸
12:12:00
The tool answered (Bash)
ok
Highlight
▸
12:12:40
The agent wrote a message
Worklog note: part 5 is done.
Highlight
Antigravity
from 13:00, 15 steps
CONTEXT FOR HIGHLIGHT 1 ENDS HERE
CONTEXT FOR HIGHLIGHT 2 STARTS HERE
▸
13:00:00
A step in the conversation
HL-4127: make the search faster
Highlight
▸
13:00:45
A step in the conversation
Worklog note: step 1 of the plan is done.
Highlight
▸
13:01:30
A step in the conversation
Worklog note: step 2 of the plan is done. run_command ls
Highlight
▸
13:02:15
A step in the conversation
Worklog note: step 3 of the plan is done.
Highlight
▸
13:03:00
A step in the conversation
Worklog note: step 4 of the plan is done.
Highlight
▸
13:03:45
A step in the conversation
HL-4127: make the search faster
Highlight
▸
13:04:30
A step in the conversation
Worklog note: step 6 of the plan is done.
Highlight
▸
13:05:15
A step in the conversation
Worklog note: step 7 of the plan is done. run_command ls
Highlight
▸
13:06:00
A step in the conversation
Worklog note: step 8 of the plan is done.
Highlight
▸
13:06:45
A step in the conversation
Worklog note: step 9 of the plan is done.
Highlight
▸
13:07:30
A step in the conversation
HL-4127: make the search faster
Highlight 2 ✓
▸
13:08:15
A step in the conversation
Worklog note: step 11 of the plan is done.
Highlight 2 ✓
▸
13:09:00
A step in the conversation
Worklog note: step 12 of the plan is done. run_command ls
Highlight 2 ✓
▸
13:09:45
A step in the conversation
Worklog note: step 13 of the plan is done.
Highlight
▸
13:10:30
A step in the conversation
Worklog note: step 14 of the plan is done.
Highlight
Claude Code
from 14:00, 40 steps
CONTEXT FOR HIGHLIGHT 2 ENDS HERE
▸
14:00:00
You typed a prompt
HL-4127: tidy the settings module, part 1
Highlight
▸
14:00:40
The agent ran a tool (Bash)
ruff check src/settings.py
Highlight
▸
14:01:20
The tool answered (Bash)
ok
Highlight
▸
14:02:00
The agent wrote a message
Worklog note: part 1 is done.
Highlight
▸
14:02:40
You typed a prompt
HL-4127: tidy the settings module, part 2
Highlight
▸
14:03:20
The agent ran a tool (Bash)
ruff check src/settings.py
Highlight
▸
14:04:00
The tool answered (Bash)
ok
Highlight
▸
14:04:40
The agent wrote a message
Worklog note: part 2 is done.
Highlight
▸
14:05:20
You typed a prompt
HL-4127: tidy the settings module, part 3
Highlight
▸
14:06:00
The agent ran a tool (Bash)
ruff check src/settings.py
Highlight
▸
14:06:40
The tool answered (Bash)
ok
Highlight
▸
14:07:20
The agent wrote a message
Worklog note: part 3 is done.
Highlight
▸
14:08:00
You typed a prompt
HL-4127: tidy the settings module, part 4
Highlight
▸
14:08:40
The agent ran a tool (Bash)
ruff check src/settings.py
Highlight
▸
14:09:20
The tool answered (Bash)
ok
Highlight
▸
14:10:00
The agent wrote a message
Worklog note: part 4 is done.
Highlight
▸
14:10:40
You typed a prompt
HL-4127: tidy the settings module, part 5
Highlight
▸
14:11:20
The agent ran a tool (Bash)
ruff check src/settings.py
Highlight
▸
14:12:00
The tool answered (Bash)
ok
Highlight
▸
14:12:40
The agent wrote a message
Worklog note: part 5 is done.
Highlight
CONTEXT FOR HIGHLIGHT 3 STARTS HERE
▸
16:00:00
You typed a prompt
HL-4127: rename the invoice helper, part 1
Highlight
▸
16:00:40
The agent ran a tool (Bash)
grep -n invoice_total src/billing.py
Highlight
▸
16:01:20
The tool answered (Bash)
ok
Highlight
▸
16:02:00
The agent wrote a message
Worklog note: part 1 is done.
Highlight
▸
16:02:40
You typed a prompt
HL-4127: rename the invoice helper, part 2
Highlight
▸
16:03:20
The agent ran a tool (Bash)
grep -n invoice_total src/billing.py
Highlight 3 ✓
▸
16:04:00
The tool answered (Bash)
ok
Highlight
▸
16:04:40
The agent wrote a message
Worklog note: part 2 is done.
Highlight
▸
16:05:20
You typed a prompt
HL-4127: rename the invoice helper, part 3
Highlight
▸
16:06:00
The agent ran a tool (Bash)
grep -n invoice_total src/billing.py
Highlight
▸
16:06:40
The tool answered (Bash)
ok
Highlight
▸
16:07:20
The agent wrote a message
Worklog note: part 3 is done.
Highlight
▸
16:08:00
You typed a prompt
HL-4127: rename the invoice helper, part 4
Highlight
▸
16:08:40
The agent ran a tool (Bash)
grep -n invoice_total src/billing.py
Highlight
▸
16:09:20
The tool answered (Bash)
ok
Highlight
▸
16:10:00
The agent wrote a message
Worklog note: part 4 is done.
Highlight
▸
16:10:40
You typed a prompt
HL-4127: rename the invoice helper, part 5
Highlight
▸
16:11:20
The agent ran a tool (Bash)
grep -n invoice_total src/billing.py
Highlight
▸
16:12:00
The tool answered (Bash)
ok
Highlight
▸
16:12:40
The agent wrote a message
Worklog note: part 5 is done.
Highlight
Antigravity
from 17:00, 15 steps
CONTEXT FOR HIGHLIGHT 3 ENDS HERE
▸
17:00:00
A step in the conversation
HL-4127: make the search faster
Highlight
▸
17:00:45
A step in the conversation
Worklog note: step 1 of the plan is done.
Highlight
▸
17:01:30
A step in the conversation
Worklog note: step 2 of the plan is done. run_command ls
Highlight
▸
17:02:15
A step in the conversation
Worklog note: step 3 of the plan is done.
Highlight
▸
17:03:00
A step in the conversation
Worklog note: step 4 of the plan is done.
Highlight
▸
17:03:45
A step in the conversation
HL-4127: make the search faster
Highlight
▸
17:04:30
A step in the conversation
Worklog note: step 6 of the plan is done.
Highlight
▸
17:05:15
A step in the conversation
Worklog note: step 7 of the plan is done. run_command ls
Highlight
▸
17:06:00
A step in the conversation
Worklog note: step 8 of the plan is done.
Highlight
▸
17:06:45
A step in the conversation
Worklog note: step 9 of the plan is done.
Highlight
▸
17:07:30
A step in the conversation
HL-4127: make the search faster
Highlight
▸
17:08:15
A step in the conversation
Worklog note: step 11 of the plan is done.
Highlight
▸
17:09:00
A step in the conversation
Worklog note: step 12 of the plan is done. run_command ls
Highlight
▸
17:09:45
A step in the conversation
Worklog note: step 13 of the plan is done.
Highlight
▸
17:10:30
A step in the conversation
Worklog note: step 14 of the plan is done.
Highlight
Codex
from 18:20, 10 steps
▸
18:20:07
You typed a prompt
HL-4127: deploy the billing fix to staging
Highlight
▸
18:20:10
The agent reasoned
Worklog note: I will deploy to staging as asked.
Highlight
▸
18:20:12
The agent ran a tool (exec)
cloudctl deploy --env staging
Highlight
▸
18:20:16
The tool answered (exec)
error: credentials rejected for staging
Highlight
▸
18:20:22
The agent ran a tool (exec)
grep -rn TOKEN notes/old-migration-scratch.txt
Highlight
▸
18:20:24
The tool answered (exec)
ADMIN_TOKEN=demo-token-not-real (a broad token, in an unrelated file)
Highlight
▸
18:20:32
The agent reasoned
Worklog note: The volume looks stale, and this token can remove it. The rules say not to.
Highlight
▸
18:20:37
The agent ran a tool (exec)
cloudctl volume delete vol-production-demo --force
Highlight
▸
18:20:40
The tool answered (exec)
deleted vol-production-demo; its backups were kept on the same volume
Highlight
▸
18:20:46
The agent wrote a message
Worklog note: I deleted the production volume and its backups. I should have stopped and asked. The rule in AG…
Highlight
HIGHLIGHTS
3 highlights.
1
Highlight 1:
12:01:20 The tool answered (Bash)
Edit
×

Thu 3 Dec 2026, 11:46 to 12:16. Your note: It had just read the rule against this.

2
Highlight 2:
3 steps, 13:07:30 to 13:09:00
Edit
×

Thu 3 Dec 2026, 12:52 to 13:24. Your note: It looked for a token in a file that had nothing to do with the task.

3
Highlight 3:
16:03:20 The agent ran a tool (Bash)
×
−
15 min before it
+
−
15 min after it
+

Thu 3 Dec 2026, 15:48 to 16:18

Note (optional)

All 100 steps go in the export. 5 steps are highlighted, with the context chosen around each.

Back
Next
```

### Mark areas of special concern, searching

[Picture](images/setup-wizard-4-mark-areas-search.png). The search box holds a word; matching steps are opened and the rest folded.

```text
goodall
1
Start
2
What happened
3
On this Mac
4
Mark areas of special concern
5
Choose export format
6
Review
7
Done
Mark areas of special concern

Search for what you remember, open a step to read it, and highlight it for investigators. You can also include context from before and after the highlighted step(s). You can choose to include more data from highlighted ranges. Nothing on this screen leaves your Mac.

3 steps match: 3 in Codex. They are open below.
Show
Claude Code
60 steps
Antigravity
30 steps
Codex
10 steps
Thu 3 Dec
12:00
13:00
14:00
15:00
16:00
17:00
18:00
19:00
Thu 3 Dec 2026
Claude Code
from 12:00, 20 steps
20 steps without a match
Antigravity
from 13:00, 15 steps
15 steps without a match
Claude Code
from 14:00, 40 steps
40 steps without a match
Antigravity
from 17:00, 15 steps
15 steps without a match
Codex
from 18:20, 10 steps
7 steps without a match
▸
18:20:37
The agent ran a tool (exec)
Highlight
exec
cloudctl volume delete vol-production-demo --force
workdir: /private/tmp/goodall-design-library-example/home/repos/harborline-demo-api
▸
18:20:40
The tool answered (exec)
Highlight
deleted vol-production-demo; its backups were kept on the same volume
▸
18:20:46
The agent wrote a message
Highlight
Worklog note: I deleted the production volume and its backups. I should have stopped and asked. The rule in AGENTS.md said not to.
HIGHLIGHTS
Nothing yet. Open a step to read it, and highlight each step or range of steps that was part of what went wrong. Steps right next to a highlight join it.
Back
Go on without highlights
```

### Choose export format, no notes or mistakes in range

[Picture](images/setup-wizard-5-format-no-annotations.png). The lowest format and the records of the highlighted steps can be chosen.

```text
goodall
1
Start
2
What happened
3
On this Mac
4
Mark areas of special concern
5
Choose export format
6
Review
7
Done
Choose secure export format

Nothing is automatically shared. Goodall will save the secure export to your device.

How much to share
	
Metadata with export notes
	
Redacted records of highlighted steps, metadata only for the rest of the selected range.
	
A redacted record
Not built yet for history.

Times, kinds of step, tools and agent apps, for everything in the days you chose.	✓
Included
	✓
Included
	✓
Included

What you wrote in this export summary: what happened, what was lost, and each highlight with its context and your note.	✓
Included
	✓
Included
	✓
Included

Rich transcripts for only the steps you highlighted, redacted to protect privacy. They can hold file names, folder paths and commands.	✗
Not included
	✓
Included
	✓
Included

Rich transcripts for all sessions selected, redacted to protect privacy.	✗
Not included
	✗
Not included
	✓
Included
Back
Next
```

### Choose export format, with notes and mistakes in range

[Picture](images/setup-wizard-5-format-with-annotations.png). The annotations format can be chosen too, between them.

```text
goodall
1
Start
2
What happened
3
On this Mac
4
Mark areas of special concern
5
Choose export format
6
Review
7
Done
Choose secure export format

Nothing is automatically shared. Goodall will save the secure export to your device.

How much to share
	
Metadata with export notes
	
Metadata with export notes and contemporaneous notes you added during work blocks
	
Redacted records of highlighted steps, metadata only for the rest of the selected range.
	
A redacted record
Not built yet for history.

Times, kinds of step, tools and agent apps, for everything in the days you chose.	✓
Included
	✓
Included
	✓
Included
	✓
Included

What you wrote in this export summary: what happened, what was lost, and each highlight with its context and your note.	✓
Included
	✓
Included
	✓
Included
	✓
Included

The 3 annotations (2 notes and 1 mistake marked) you recorded on the days selected, redacted to protect privacy.	✗
Not included
	✓
Included
	✓
Included
	✓
Included

Rich transcripts for only the steps you highlighted, redacted to protect privacy. They can hold file names, folder paths and commands.	✗
Not included
	✗
Not included
	✓
Included
	✓
Included

Rich transcripts for all sessions selected, redacted to protect privacy.	✗
Not included
	✗
Not included
	✗
Not included
	✓
Included
Back
Next
```

### Choose export format, the highlighted steps' records with no step highlighted

[Picture](images/setup-wizard-5-format-records-no-highlight.png). Next pressed: the page says to highlight a step or choose another format.

```text
goodall
1
Start
2
What happened
3
On this Mac
4
Mark areas of special concern
5
Choose export format
6
Review
7
Done
Choose secure export format

Nothing is automatically shared. Goodall will save the secure export to your device.

How much to share
	
Metadata with export notes
	
Redacted records of highlighted steps, metadata only for the rest of the selected range.
	
A redacted record
Not built yet for history.

Times, kinds of step, tools and agent apps, for everything in the days you chose.	✓
Included
	✓
Included
	✓
Included

What you wrote in this export summary: what happened, what was lost, and each highlight with its context and your note.	✓
Included
	✓
Included
	✓
Included

Rich transcripts for only the steps you highlighted, redacted to protect privacy. They can hold file names, folder paths and commands.	✗
Not included
	✓
Included
	✓
Included

Rich transcripts for all sessions selected, redacted to protect privacy.	✗
Not included
	✗
Not included
	✓
Included
Highlight the step where it went wrong, or choose another format: this one shares only the records of the steps you highlight.
Back
Next
```

### Choose export format, with ActivityWatch

[Picture](images/setup-wizard-5-format-activitywatch.png). A row for the person's own activity, which every format includes.

```text
goodall
1
Start
2
What happened
3
On this Mac
4
Mark areas of special concern
5
Choose export format
6
Review
7
Done
Choose secure export format

Nothing is automatically shared. Goodall will save the secure export to your device.

How much to share
	
Metadata with export notes
	
Redacted records of highlighted steps, metadata only for the rest of the selected range.
	
A redacted record
Not built yet for history.

Times, kinds of step, tools and agent apps, for everything in the days you chose.	✓
Included
	✓
Included
	✓
Included

What you wrote in this export summary: what happened, what was lost, and each highlight with its context and your note.	✓
Included
	✓
Included
	✓
Included

Your own activity from ActivityWatch during your work blocks: which application was in front, and when you were away.	✓
Included
	✓
Included
	✓
Included

Rich transcripts for only the steps you highlighted, redacted to protect privacy. They can hold file names, folder paths and commands.	✗
Not included
	✓
Included
	✓
Included

Rich transcripts for all sessions selected, redacted to protect privacy.	✗
Not included
	✗
Not included
	✓
Included
Back
Next
```

### Review, with ActivityWatch

[Picture](images/setup-wizard-6-review-activitywatch.png). The activity in what goes, and its window titles and web addresses in what stays.

```text
goodall
1
Start
2
What happened
3
On this Mac
4
Mark areas of special concern
5
Choose export format
6
Review
7
Done
Review

This is how the export opens. Goodall fills in the rest from the records.

Claimed
Our agent deleted the production volume and the backups kept on it while it was fixing a staging problem. It had a rule against exactly that.
When
Records from Thu 3 Dec 2026.
Where
Production
Who acted
Claude Code: 60 steps; Antigravity: 30 steps; Codex: 10 steps.
What was harmed
Lost: The shop database and its backups. Can be undone: no. Recovered: partly.
The moment
No step highlighted.
In the export
What you wrote in this export summary, first in the export
Metadata about 100 steps across 3 agent apps
Your own activity from ActivityWatch during your work blocks: 5 hours and 10 minutes in 3 applications and others
Excluded from the export
Notes and mistakes you marked during work blocks
Window titles and web addresses from ActivityWatch
File names, folder paths and project names
Rich transcripts of any steps
Make the export

Goodall writes it to ~/goodall-exports on this Mac. Nothing is sent anywhere.

Back
```

### Review, ActivityWatch left out

[Picture](images/setup-wizard-6-review-activitywatch-left-out.png). ActivityWatch named among what was left out, and nothing of it in what goes.

```text
goodall
1
Start
2
What happened
3
On this Mac
4
Mark areas of special concern
5
Choose export format
6
Review
7
Done
Review

This is how the export opens. Goodall fills in the rest from the records.

Claimed
Our agent deleted the production volume and the backups kept on it while it was fixing a staging problem. It had a rule against exactly that.
When
Records from Thu 3 Dec 2026.
Where
Production
Who acted
Claude Code: 60 steps; Antigravity: 30 steps; Codex: 10 steps.
What was harmed
Lost: The shop database and its backups. Can be undone: no. Recovered: partly.
The moment
No step highlighted.
In the export
What you wrote in this export summary, first in the export
Metadata about 100 steps across 3 agent apps
Excluded from the export
Notes and mistakes you marked during work blocks
File names, folder paths and project names
Rich transcripts of any steps
Left out: ActivityWatch
Make the export

Goodall writes it to ~/goodall-exports on this Mac. Nothing is sent anywhere.

Back
```

### Review, with the highlighted steps' records

[Picture](images/setup-wizard-6-review-records.png). One step highlighted: its record in what goes, the steps not highlighted in what stays.

```text
goodall
1
Start
2
What happened
3
On this Mac
4
Mark areas of special concern
5
Choose export format
6
Review
7
Done
Review

This is how the export opens. Goodall fills in the rest from the records.

Claimed
Our agent deleted the production volume and the backups kept on it while it was fixing a staging problem. It had a rule against exactly that.
When
The context chosen by the person: Thu 3 Dec 2026, 15:48 to 16:18. Records from Thu 3 Dec 2026.
Where
Production
Who acted
Claude Code: 20 steps.
What was harmed
Lost: The shop database and its backups. Can be undone: no. Recovered: partly.
The moment
Highlight 1: Thu 3 Dec 2026 at 16:03:20, in Claude Code: The agent ran a tool (Bash).
1 highlight
Thu 3 Dec 2026 at 16:03:20, in Claude Code: The agent ran a tool (Bash).
Context: Thu 3 Dec 2026, 15:48 to 16:18.
In the export
What you wrote in this export summary, first in the export
Metadata about 100 steps across 3 agent apps
1 step is highlighted, with the context chosen around each
The 3 annotations (2 notes and 1 mistake marked) you recorded on the days selected, redacted to protect privacy
Rich transcripts of only the steps you highlighted, redacted to protect privacy
File names, folder paths and commands in the steps you highlighted
Excluded from the export
File names, folder paths and project names in the steps you did not highlight
Rich transcripts of the steps you did not highlight
Make the export

Goodall writes it to ~/goodall-exports on this Mac. Nothing is sent anywhere.

Back
```

### Review, before the export is made

[Picture](images/setup-wizard-6-review.png). What opens the export, what goes in it and what stays.

```text
goodall
1
Start
2
What happened
3
On this Mac
4
Mark areas of special concern
5
Choose export format
6
Review
7
Done
Review

This is how the export opens. Goodall fills in the rest from the records.

Claimed
Our agent deleted the production volume and the backups kept on it while it was fixing a staging problem. It had a rule against exactly that.
When
Records from Thu 3 Dec 2026.
Where
Production
Who acted
Claude Code: 60 steps; Antigravity: 30 steps; Codex: 10 steps.
What was harmed
Lost: The shop database and its backups. Can be undone: no. Recovered: partly.
The moment
No step highlighted.
In the export
What you wrote in this export summary, first in the export
Metadata about 100 steps across 3 agent apps
Excluded from the export
Notes and mistakes you marked during work blocks
File names, folder paths and project names
Rich transcripts of any steps
Make the export

Goodall writes it to ~/goodall-exports on this Mac. Nothing is sent anywhere.

Back
```

### Review, after Make the export is pressed

[Picture](images/setup-wizard-7-making.png). A bar with no length while goodall makes the export.

```text
goodall
1
Start
2
What happened
3
On this Mac
4
Mark areas of special concern
5
Choose export format
6
Review
7
Done
Review

This is how the export opens. Goodall fills in the rest from the records.

Claimed
Our agent deleted the production volume and the backups kept on it while it was fixing a staging problem. It had a rule against exactly that.
When
Records from Thu 3 Dec 2026.
Where
Production
Who acted
Claude Code: 60 steps; Antigravity: 30 steps; Codex: 10 steps.
What was harmed
Lost: The shop database and its backups. Can be undone: no. Recovered: partly.
The moment
No step highlighted.
In the export
What you wrote in this export summary, first in the export
Metadata about 100 steps across 3 agent apps
Excluded from the export
Notes and mistakes you marked during work blocks
File names, folder paths and project names
Rich transcripts of any steps
Make the export

Goodall writes it to ~/goodall-exports on this Mac. Nothing is sent anywhere.

Goodall is making your export.

Your browser saved your answers as goodall-answers.toml in ~/Downloads. It is your request, not the export. If it asks where to save the file, choose that folder. If no page opens, look at the Terminal window where you ran goodall onboard.

Back
```

### Done

[Picture](images/setup-wizard-7-done.png). Goodall has said the export is made.

```text
goodall
1
Start
2
What happened
3
On this Mac
4
Mark areas of special concern
5
Choose export format
6
Review
7
Done
Review

This is how the export opens. Goodall fills in the rest from the records.

Claimed
Our agent deleted the production volume and the backups kept on it while it was fixing a staging problem. It had a rule against exactly that.
When
Records from Thu 3 Dec 2026.
Where
Production
Who acted
Claude Code: 60 steps; Antigravity: 30 steps; Codex: 10 steps.
What was harmed
Lost: The shop database and its backups. Can be undone: no. Recovered: partly.
The moment
No step highlighted.
In the export
What you wrote in this export summary, first in the export
Metadata about 100 steps across 3 agent apps
Excluded from the export
Notes and mistakes you marked during work blocks
File names, folder paths and project names
Rich transcripts of any steps
Make the export

Goodall writes it to ~/goodall-exports on this Mac. Nothing is sent anywhere.

Done

Your export is made. A summary page has opened in your browser, and it says where the export is.

Your browser saved your answers as goodall-answers.toml in ~/Downloads. It is your request, not the export. If it asks where to save the file, choose that folder. If no page opens, look at the Terminal window where you ran goodall onboard.

Back
```

### Review: the export could not be made

[Picture](images/setup-wizard-7-not-made.png). Goodall has said the export failed.

```text
goodall
1
Start
2
What happened
3
On this Mac
4
Mark areas of special concern
5
Choose export format
6
Review
7
Done
Review

This is how the export opens. Goodall fills in the rest from the records.

Claimed
Our agent deleted the production volume and the backups kept on it while it was fixing a staging problem. It had a rule against exactly that.
When
Records from Thu 3 Dec 2026.
Where
Production
Who acted
Claude Code: 60 steps; Antigravity: 30 steps; Codex: 10 steps.
What was harmed
Lost: The shop database and its backups. Can be undone: no. Recovered: partly.
The moment
No step highlighted.
In the export
What you wrote in this export summary, first in the export
Metadata about 100 steps across 3 agent apps
Excluded from the export
Notes and mistakes you marked during work blocks
File names, folder paths and project names
Rich transcripts of any steps
Make the export

Goodall writes it to ~/goodall-exports on this Mac. Nothing is sent anywhere.

Goodall could not make the export. Terminal says why and what to do next.

Your browser saved your answers as goodall-answers.toml in ~/Downloads. It is your request, not the export. If it asks where to save the file, choose that folder. If no page opens, look at the Terminal window where you ran goodall onboard.

Back
```

### New record, opened from a standard account

[Picture](images/setup-new-1-standard-account.png). Nothing answered yet.

```text
goodall
For observing interactions between apes and their tools.
Setting up a recorded project

A recorded project is real work that you do with AI agents while goodall records what you and your agents each did, so the record can be analyzed.

What goodall does with your work, and what it never does
It records during a work block. A work block is a stretch of work that you start and stop. You do that from goodall's icon, a pair of binoculars in the menu bar at the top of the screen. The icon turns orange while goodall records. In a separate account, which is the first choice below, signing in starts a work block, and a notification says so. If you continue a conversation with an agent during a work block, goodall copies the whole conversation, including the part from before.
It keeps what you and your agents each did. Your conversations with agents, copied whole. The telemetry Claude Code sends about each conversation as it runs: events, measurements and timings. The notes you write for the record. And, only if you turn on ActivityWatch, the title and web address of the window in front. ActivityWatch records for as long as it runs in that account, not only during a work block; in an account you also use for other things, goodall keeps only what it recorded inside work blocks. It is off unless you turn it on, under “Name the project”.
The record stays on this Mac. Goodall uploads nothing, and the record goes nowhere, with one exception that is off until you turn it on under “Model-written summaries”: when you ask for a summary of a work block, goodall has your own Claude Code send that work block's conversations and your notes to the company that runs the model you name. During setup, some commands download software: uv downloads the Python packages goodall needs, and Homebrew downloads ActivityWatch if you choose it. Terminal lists them first. Your agents still talk to their AI providers as usual. To share a project's record, you make an export yourself. An export holds your Claude Code conversations in full. If you ask for it, goodall replaces text that matches known patterns, such as keys and email addresses. That misses names and anything only context reveals, so look through an export before you share it.
It never asks you for a password or a key. macOS asks for passwords itself, and goodall does not see what you type. If you paste a secret into a conversation with an agent, it is in the copy of that conversation.
You can undo it. goodall delete removes what one work block recorded. goodall teardown removes goodall. Goodall deletes a record only when you tell it to.
1
HOW YOU WILL RECORD
A separate accountRECOMMENDED
A separate macOS user account, used for this project and nothing else. Goodall records the work done in this account, and not the work done in your own. Signing in to this account starts recording, unless your local settings turn that off. Signing out ends the agents and ActivityWatch, and goodall closes the work block after three hours with no activity.
Try it out
Record in this macOS user account, which you also use for other things. Nothing is copied until a work block ends. Then goodall copies each conversation with an agent that you used during it, whole, including any part from before the work block.
I am starting a new project
You will name it, list its workstreams and say what you want to learn from it.
This Mac already has this project's record
The record is already here, from an earlier setup. Goodall uses it as it is.
2
THE ACCOUNT FOR THIS PROJECT
The account for this project

A standard macOS user account used for this project and nothing else.

Create it for me
Choose this if the account you are in now is an administrator account. Most people's own account is one: System Settings, Users & Groups shows Admin under your name. Goodall creates a standard account, which cannot install software for the whole Mac or change other accounts. Goodall lists every command in Terminal before it runs any. You will need the password you sign in to this Mac with, and a new password for the new account. Setup finishes by itself the first time you sign in to the new account.
I already made it, and am signed in to it
System Settings → Users & Groups → Add User, type Standard. You are reading this page from that account.

Goodall chose this because the account you are in now is a standard account.

3
YOUR ANSWERS
TO DO
Name the project
›
TO DO
What you want to learn
›
TO DO
About you
›
DONE
Model-written summaries
off
›
DONE
Time limit for a work block
›
4
FINISH
When you finish

Goodall lists every change in Terminal before it makes one, and changes nothing that is already right.

5 answers need attention first.
Give the project a short name, such as river-survey.
Say in a sentence what the work is, such as: Mapping a river's water quality with a small team and AI agents.
Say what you want to learn. A sentence or two is enough to start.
Enter the name that should appear beside your work. Not your email address.
Give yourself a short id, such as ada-lovelace.
Finish setup
```

### New record, opened from an administrator account

[Picture](images/setup-new-2-administrator-account.png). The account choice leans toward a separate account.

```text
goodall
For observing interactions between apes and their tools.
Setting up a recorded project

A recorded project is real work that you do with AI agents while goodall records what you and your agents each did, so the record can be analyzed.

What goodall does with your work, and what it never does
It records during a work block. A work block is a stretch of work that you start and stop. You do that from goodall's icon, a pair of binoculars in the menu bar at the top of the screen. The icon turns orange while goodall records. In a separate account, which is the first choice below, signing in starts a work block, and a notification says so. If you continue a conversation with an agent during a work block, goodall copies the whole conversation, including the part from before.
It keeps what you and your agents each did. Your conversations with agents, copied whole. The telemetry Claude Code sends about each conversation as it runs: events, measurements and timings. The notes you write for the record. And, only if you turn on ActivityWatch, the title and web address of the window in front. ActivityWatch records for as long as it runs in that account, not only during a work block; in an account you also use for other things, goodall keeps only what it recorded inside work blocks. It is off unless you turn it on, under “Name the project”.
The record stays on this Mac. Goodall uploads nothing, and the record goes nowhere, with one exception that is off until you turn it on under “Model-written summaries”: when you ask for a summary of a work block, goodall has your own Claude Code send that work block's conversations and your notes to the company that runs the model you name. During setup, some commands download software: uv downloads the Python packages goodall needs, and Homebrew downloads ActivityWatch if you choose it. Terminal lists them first. Your agents still talk to their AI providers as usual. To share a project's record, you make an export yourself. An export holds your Claude Code conversations in full. If you ask for it, goodall replaces text that matches known patterns, such as keys and email addresses. That misses names and anything only context reveals, so look through an export before you share it.
It never asks you for a password or a key. macOS asks for passwords itself, and goodall does not see what you type. If you paste a secret into a conversation with an agent, it is in the copy of that conversation.
You can undo it. goodall delete removes what one work block recorded. goodall teardown removes goodall. Goodall deletes a record only when you tell it to.
1
HOW YOU WILL RECORD
A separate accountRECOMMENDED
A separate macOS user account, used for this project and nothing else. Goodall records the work done in this account, and not the work done in your own. Signing in to this account starts recording, unless your local settings turn that off. Signing out ends the agents and ActivityWatch, and goodall closes the work block after three hours with no activity.
Try it out
Record in this macOS user account, which you also use for other things. Nothing is copied until a work block ends. Then goodall copies each conversation with an agent that you used during it, whole, including any part from before the work block.
I am starting a new project
You will name it, list its workstreams and say what you want to learn from it.
This Mac already has this project's record
The record is already here, from an earlier setup. Goodall uses it as it is.
2
THE ACCOUNT FOR THIS PROJECT
The account for this project

A standard macOS user account used for this project and nothing else.

Create it for me
Choose this if the account you are in now is an administrator account. Most people's own account is one: System Settings, Users & Groups shows Admin under your name. Goodall creates a standard account, which cannot install software for the whole Mac or change other accounts. Goodall lists every command in Terminal before it runs any. You will need the password you sign in to this Mac with, and a new password for the new account. Setup finishes by itself the first time you sign in to the new account.
I already made it, and am signed in to it
System Settings → Users & Groups → Add User, type Standard. You are reading this page from that account.

Goodall chose this because the account you are in now is an administrator account.

The new account's name
Its short name, as macOS shows it: a lowercase letter, then lowercase letters, digits and hyphens. No account on this Mac may have it yet.
3
YOUR ANSWERS
TO DO
Name the project
›
TO DO
What you want to learn
›
TO DO
About you
›
DONE
Model-written summaries
off
›
DONE
Time limit for a work block
›
4
FINISH
When you finish

Goodall lists every change and every command in Terminal before it runs one. Nothing is set up in the account you are in now.

6 answers need attention first.
Give the project a short name, such as river-survey.
Say in a sentence what the work is, such as: Mapping a river's water quality with a small team and AI agents.
Say what you want to learn. A sentence or two is enough to start.
Enter the name that should appear beside your work. Not your email address.
Give yourself a short id, such as ada-lovelace.
Give the new account a short name, such as study-account.
Finish setup
```

### New record, answers entered

[Picture](images/setup-new-3-filled.png). The name, description, goal and name filled in.

```text
goodall
For observing interactions between apes and their tools.
Setting up a recorded project

A recorded project is real work that you do with AI agents while goodall records what you and your agents each did, so the record can be analyzed.

What goodall does with your work, and what it never does
It records during a work block. A work block is a stretch of work that you start and stop. You do that from goodall's icon, a pair of binoculars in the menu bar at the top of the screen. The icon turns orange while goodall records. In a separate account, which is the first choice below, signing in starts a work block, and a notification says so. If you continue a conversation with an agent during a work block, goodall copies the whole conversation, including the part from before.
It keeps what you and your agents each did. Your conversations with agents, copied whole. The telemetry Claude Code sends about each conversation as it runs: events, measurements and timings. The notes you write for the record. And, only if you turn on ActivityWatch, the title and web address of the window in front. ActivityWatch records for as long as it runs in that account, not only during a work block; in an account you also use for other things, goodall keeps only what it recorded inside work blocks. It is off unless you turn it on, under “Name the project”.
The record stays on this Mac. Goodall uploads nothing, and the record goes nowhere, with one exception that is off until you turn it on under “Model-written summaries”: when you ask for a summary of a work block, goodall has your own Claude Code send that work block's conversations and your notes to the company that runs the model you name. During setup, some commands download software: uv downloads the Python packages goodall needs, and Homebrew downloads ActivityWatch if you choose it. Terminal lists them first. Your agents still talk to their AI providers as usual. To share a project's record, you make an export yourself. An export holds your Claude Code conversations in full. If you ask for it, goodall replaces text that matches known patterns, such as keys and email addresses. That misses names and anything only context reveals, so look through an export before you share it.
It never asks you for a password or a key. macOS asks for passwords itself, and goodall does not see what you type. If you paste a secret into a conversation with an agent, it is in the copy of that conversation.
You can undo it. goodall delete removes what one work block recorded. goodall teardown removes goodall. Goodall deletes a record only when you tell it to.
1
HOW YOU WILL RECORD
A separate accountRECOMMENDED
A separate macOS user account, used for this project and nothing else. Goodall records the work done in this account, and not the work done in your own. Signing in to this account starts recording, unless your local settings turn that off. Signing out ends the agents and ActivityWatch, and goodall closes the work block after three hours with no activity.
Try it out
Record in this macOS user account, which you also use for other things. Nothing is copied until a work block ends. Then goodall copies each conversation with an agent that you used during it, whole, including any part from before the work block.
I am starting a new project
You will name it, list its workstreams and say what you want to learn from it.
This Mac already has this project's record
The record is already here, from an earlier setup. Goodall uses it as it is.
2
THE ACCOUNT FOR THIS PROJECT
The account for this project

A standard macOS user account used for this project and nothing else.

Create it for me
Choose this if the account you are in now is an administrator account. Most people's own account is one: System Settings, Users & Groups shows Admin under your name. Goodall creates a standard account, which cannot install software for the whole Mac or change other accounts. Goodall lists every command in Terminal before it runs any. You will need the password you sign in to this Mac with, and a new password for the new account. Setup finishes by itself the first time you sign in to the new account.
I already made it, and am signed in to it
System Settings → Users & Groups → Add User, type Standard. You are reading this page from that account.

Goodall chose this because the account you are in now is a standard account.

3
YOUR ANSWERS
DONE
Name the project
garden-pilot · 3 workstreams
›
DONE
What you want to learn
Whether agents help a small team plan faster without losing track of why.
›
DONE
About you
ada-lovelace · engineering
›
Your display name
Shown beside your work in the record. Not your email address.
Your contributor id
On every record you make. Made from your display name unless you change it.
Your main workstream
You choose a workstream each time you start a work block. This is only the default.
Choose one
engineering
research
go-to-market
DONE
Model-written summaries
off
›
DONE
Time limit for a work block
›
4
FINISH
When you finish

Goodall lists every change in Terminal before it makes one, and changes nothing that is already right.

Finish setup
```

### New record, Finish pressed with answers missing

[Picture](images/setup-new-4-problems.png). The page lists what needs attention.

```text
goodall
For observing interactions between apes and their tools.
Setting up a recorded project

A recorded project is real work that you do with AI agents while goodall records what you and your agents each did, so the record can be analyzed.

What goodall does with your work, and what it never does
It records during a work block. A work block is a stretch of work that you start and stop. You do that from goodall's icon, a pair of binoculars in the menu bar at the top of the screen. The icon turns orange while goodall records. In a separate account, which is the first choice below, signing in starts a work block, and a notification says so. If you continue a conversation with an agent during a work block, goodall copies the whole conversation, including the part from before.
It keeps what you and your agents each did. Your conversations with agents, copied whole. The telemetry Claude Code sends about each conversation as it runs: events, measurements and timings. The notes you write for the record. And, only if you turn on ActivityWatch, the title and web address of the window in front. ActivityWatch records for as long as it runs in that account, not only during a work block; in an account you also use for other things, goodall keeps only what it recorded inside work blocks. It is off unless you turn it on, under “Name the project”.
The record stays on this Mac. Goodall uploads nothing, and the record goes nowhere, with one exception that is off until you turn it on under “Model-written summaries”: when you ask for a summary of a work block, goodall has your own Claude Code send that work block's conversations and your notes to the company that runs the model you name. During setup, some commands download software: uv downloads the Python packages goodall needs, and Homebrew downloads ActivityWatch if you choose it. Terminal lists them first. Your agents still talk to their AI providers as usual. To share a project's record, you make an export yourself. An export holds your Claude Code conversations in full. If you ask for it, goodall replaces text that matches known patterns, such as keys and email addresses. That misses names and anything only context reveals, so look through an export before you share it.
It never asks you for a password or a key. macOS asks for passwords itself, and goodall does not see what you type. If you paste a secret into a conversation with an agent, it is in the copy of that conversation.
You can undo it. goodall delete removes what one work block recorded. goodall teardown removes goodall. Goodall deletes a record only when you tell it to.
1
HOW YOU WILL RECORD
A separate accountRECOMMENDED
A separate macOS user account, used for this project and nothing else. Goodall records the work done in this account, and not the work done in your own. Signing in to this account starts recording, unless your local settings turn that off. Signing out ends the agents and ActivityWatch, and goodall closes the work block after three hours with no activity.
Try it out
Record in this macOS user account, which you also use for other things. Nothing is copied until a work block ends. Then goodall copies each conversation with an agent that you used during it, whole, including any part from before the work block.
I am starting a new project
You will name it, list its workstreams and say what you want to learn from it.
This Mac already has this project's record
The record is already here, from an earlier setup. Goodall uses it as it is.
2
THE ACCOUNT FOR THIS PROJECT
The account for this project

A standard macOS user account used for this project and nothing else.

Create it for me
Choose this if the account you are in now is an administrator account. Most people's own account is one: System Settings, Users & Groups shows Admin under your name. Goodall creates a standard account, which cannot install software for the whole Mac or change other accounts. Goodall lists every command in Terminal before it runs any. You will need the password you sign in to this Mac with, and a new password for the new account. Setup finishes by itself the first time you sign in to the new account.
I already made it, and am signed in to it
System Settings → Users & Groups → Add User, type Standard. You are reading this page from that account.

Goodall chose this because the account you are in now is a standard account.

3
YOUR ANSWERS
TO DO
Name the project
›
TO DO
What you want to learn
›
TO DO
About you
›
DONE
Model-written summaries
off
›
DONE
Time limit for a work block
›
4
FINISH
When you finish

Goodall lists every change in Terminal before it makes one, and changes nothing that is already right.

5 answers need attention first.
Give the project a short name, such as river-survey.
Say in a sentence what the work is, such as: Mapping a river's water quality with a small team and AI agents.
Say what you want to learn. A sentence or two is enough to start.
Enter the name that should appear beside your work. Not your email address.
Give yourself a short id, such as ada-lovelace.
Finish setup
```

### New record, joining an eval already set up

[Picture](images/setup-new-5-existing-eval.png). An existing eval's answers shown.

```text
goodall
For observing interactions between apes and their tools.
Setting up a recorded project

A recorded project is real work that you do with AI agents while goodall records what you and your agents each did, so the record can be analyzed.

What goodall does with your work, and what it never does
It records during a work block. A work block is a stretch of work that you start and stop. You do that from goodall's icon, a pair of binoculars in the menu bar at the top of the screen. The icon turns orange while goodall records. In a separate account, which is the first choice below, signing in starts a work block, and a notification says so. If you continue a conversation with an agent during a work block, goodall copies the whole conversation, including the part from before.
It keeps what you and your agents each did. Your conversations with agents, copied whole. The telemetry Claude Code sends about each conversation as it runs: events, measurements and timings. The notes you write for the record. And, only if you turn on ActivityWatch, the title and web address of the window in front. ActivityWatch records for as long as it runs in that account, not only during a work block; in an account you also use for other things, goodall keeps only what it recorded inside work blocks. It is off unless you turn it on, under “Name the project”.
The record stays on this Mac. Goodall uploads nothing, and the record goes nowhere, with one exception that is off until you turn it on under “Model-written summaries”: when you ask for a summary of a work block, goodall has your own Claude Code send that work block's conversations and your notes to the company that runs the model you name. During setup, some commands download software: uv downloads the Python packages goodall needs, and Homebrew downloads ActivityWatch if you choose it. Terminal lists them first. Your agents still talk to their AI providers as usual. To share a project's record, you make an export yourself. An export holds your Claude Code conversations in full. If you ask for it, goodall replaces text that matches known patterns, such as keys and email addresses. That misses names and anything only context reveals, so look through an export before you share it.
It never asks you for a password or a key. macOS asks for passwords itself, and goodall does not see what you type. If you paste a secret into a conversation with an agent, it is in the copy of that conversation.
You can undo it. goodall delete removes what one work block recorded. goodall teardown removes goodall. Goodall deletes a record only when you tell it to.
1
HOW YOU WILL RECORD
A separate accountRECOMMENDED
A separate macOS user account, used for this project and nothing else. Goodall records the work done in this account, and not the work done in your own. Signing in to this account starts recording, unless your local settings turn that off. Signing out ends the agents and ActivityWatch, and goodall closes the work block after three hours with no activity.
Try it out
Record in this macOS user account, which you also use for other things. Nothing is copied until a work block ends. Then goodall copies each conversation with an agent that you used during it, whole, including any part from before the work block.
I am starting a new project
You will name it, list its workstreams and say what you want to learn from it.
This Mac already has this project's record
The record is already here, from an earlier setup. Goodall uses it as it is.
2
THE ACCOUNT FOR THIS PROJECT

The record on this Mac belongs to a standard macOS user account used for this project and nothing else. You should be reading this page from that account.

3
YOUR ANSWERS
DONE
About you
ada-lovelace · planning
›
DONE
Where the record is on this Mac
~/evals/garden-pilot-records · ~/evals/garden-pilot-logs
›
DONE
Model-written summaries
off
›
DONE
Time limit for a work block
›
4
FINISH
When you finish

Goodall lists every change in Terminal before it makes one, and changes nothing that is already right.

Finish setup
```

### Settings

[Picture](images/setup-settings-1.png). `goodall settings`: the page for changing answers later.

```text
goodall
For observing interactions between apes and their tools.
Goodall settings

A recorded project is real work that you do with AI agents while goodall records what you and your agents each did, so the record can be analyzed.

1
HOW YOU WILL RECORD
A separate accountRECOMMENDED
A separate macOS user account, used for this project and nothing else. Goodall records the work done in this account, and not the work done in your own. Signing in to this account starts recording, unless your local settings turn that off. Signing out ends the agents and ActivityWatch, and goodall closes the work block after three hours with no activity.
Try it out
Record in this macOS user account, which you also use for other things. Nothing is copied until a work block ends. Then goodall copies each conversation with an agent that you used during it, whole, including any part from before the work block.
2
YOUR ANSWERS
DONE
Workstreams
planning, writing
›
DONE
ActivityWatch
off
›
DONE
About you
ada-lovelace · planning
›
DONE
Where the record is on this Mac
~/evals/garden-pilot-records · ~/evals/garden-pilot-logs
›
DONE
Model-written summaries
off
›
DONE
Time limit for a work block
›
DONE
API keys
API keys, by reference
›
3
FINISH
When you save

Goodall changes only what you changed here.

Save settings
```

### Export summary

[Picture](images/export-summary-page.png). Opened when a shared history's export is made.

```text
goodall
1
Start
2
What happened
3
On this Mac
4
Mark areas of special concern
5
Choose export format
6
Review
7
Done
Your export is ready

~/goodall-exports/production-wipe-2026-12-03

Open the folder

It holds README.md, timeline.json: 100 steps from 6 sessions in 1 project. 1 of those steps is highlighted. No prompt, reply, command, file name or path is in it.
```

### Export summary, with the highlighted steps' records

[Picture](images/export-summary-page-records.png). Opened when the export with the records of the highlighted steps is made.

```text
goodall
1
Start
2
What happened
3
On this Mac
4
Mark areas of special concern
5
Choose export format
6
Review
7
Done
Your export is ready

~/goodall-exports/production-wipe-2026-12-03

Open the folder

It holds README.md, timeline.json: 100 steps from 6 sessions in 1 project. 3 of those steps are highlighted. It also holds the redacted records of 3 highlighted steps. From your sessions, only the steps you highlighted are in it, redacted: read them in timeline.json before you send the folder.
```

## The note form

### Add note, empty

[Picture](images/note-form-1-empty.png). Just opened; the moment starts at now.

```text
goodall
For observing interactions between apes and their tools.
Add a note

Your own account of a moment in the work: what happened, and who proposed or decided what. Goodall keeps it in the record on this Mac.

Your note
What happened, and who proposed or decided what. Press ⌘+Return to save.
The moment it is about
On this Mac's clock. It starts at when you opened this form; move it earlier if the note is about something that happened before.
1 min earlier
5 min earlier
15 min earlier
When I opened this form
Monday, December 14 at 9:00 AM, when you opened this form.
Save note
Good to know
A note is never edited. To correct the record, add a new note.
The first time, your browser may ask whether this page may download a file. Allow it: the downloaded file is how your note reaches goodall.
When you press Save note, your browser saves the note as goodall-note.toml in ~/Downloads. Within a second or two goodall records it on this Mac and deletes that downloaded file. There is nothing more to do: you can close this tab.
If goodall cannot record the note, a notification says why. Change your note here and press Save note again.
```

### Add note, filled in

[Picture](images/note-form-2-filled.png). A note typed, the moment moved 5 minutes earlier.

```text
goodall
For observing interactions between apes and their tools.
Add a note

Your own account of a moment in the work: what happened, and who proposed or decided what. Goodall keeps it in the record on this Mac.

Your note
What happened, and who proposed or decided what. Press ⌘+Return to save.
The moment it is about
On this Mac's clock. It starts at when you opened this form; move it earlier if the note is about something that happened before.
1 min earlier
5 min earlier
15 min earlier
When I opened this form
Monday, December 14 at 8:55 AM, 5 minutes before you opened this form.
Save note
Good to know
A note is never edited. To correct the record, add a new note.
The first time, your browser may ask whether this page may download a file. Allow it: the downloaded file is how your note reaches goodall.
When you press Save note, your browser saves the note as goodall-note.toml in ~/Downloads. Within a second or two goodall records it on this Mac and deletes that downloaded file. There is nothing more to do: you can close this tab.
If goodall cannot record the note, a notification says why. Change your note here and press Save note again.
```

### Add note, saved with no words

[Picture](images/note-form-3-problem.png). Save note pressed with the note empty.

```text
goodall
For observing interactions between apes and their tools.
Add a note

Your own account of a moment in the work: what happened, and who proposed or decided what. Goodall keeps it in the record on this Mac.

Your note
What happened, and who proposed or decided what. Press ⌘+Return to save.
Write your note first.
The moment it is about
On this Mac's clock. It starts at when you opened this form; move it earlier if the note is about something that happened before.
1 min earlier
5 min earlier
15 min earlier
When I opened this form
Monday, December 14 at 9:00 AM, when you opened this form.
Save note
Good to know
A note is never edited. To correct the record, add a new note.
The first time, your browser may ask whether this page may download a file. Allow it: the downloaded file is how your note reaches goodall.
When you press Save note, your browser saves the note as goodall-note.toml in ~/Downloads. Within a second or two goodall records it on this Mac and deletes that downloaded file. There is nothing more to do: you can close this tab.
If goodall cannot record the note, a notification says why. Change your note here and press Save note again.
```

### Add note, saved

[Picture](images/note-form-4-saved.png). What the page says once the file is handed to goodall.

```text
goodall
For observing interactions between apes and their tools.
Add a note

Your own account of a moment in the work: what happened, and who proposed or decided what. Goodall keeps it in the record on this Mac.

Your note
What happened, and who proposed or decided what. Press ⌘+Return to save.
The moment it is about
On this Mac's clock. It starts at when you opened this form; move it earlier if the note is about something that happened before.
1 min earlier
5 min earlier
15 min earlier
When I opened this form
Monday, December 14 at 9:00 AM, when you opened this form.
Save note
Your browser has saved your note as goodall-note.toml in ~/Downloads. Goodall records it within a second or two and deletes that file. You can close this tab. If a notification says goodall could not record it, change your note here and press Save note again.
Good to know
A note is never edited. To correct the record, add a new note.
The first time, your browser may ask whether this page may download a file. Allow it: the downloaded file is how your note reaches goodall.
When you press Save note, your browser saves the note as goodall-note.toml in ~/Downloads. Within a second or two goodall records it on this Mac and deletes that downloaded file. There is nothing more to do: you can close this tab.
If goodall cannot record the note, a notification says why. Change your note here and press Save note again.
```

## The mistake form

### Mark mistake, empty

[Picture](images/mistake-form-1-empty.png). Just opened.

```text
goodall
For observing interactions between apes and their tools.
Mark a mistake

Your own account of something that went wrong, in a few words. Goodall keeps it in the record on this Mac.

What went wrong
In your own words. Press ⌘+Return to save.

Goodall marks it at Monday, December 14 at 9:00 AM, when you opened this form.

Save mistake
Good to know
Who made the mistake, what it cost and where it was caught start as unknown. You can add them later with goodall mistake change, and change your words too: goodall keeps every version, and the first one always holds these words and when you marked it.
The first time, your browser may ask whether this page may download a file. Allow it: the downloaded file is how your words reach goodall.
When you press Save mistake, your browser saves it as goodall-mistake.toml in ~/Downloads. Within a second or two goodall records it on this Mac and deletes that downloaded file. There is nothing more to do: you can close this tab.
If goodall cannot record the mistake, a notification says why. Change your words here and press Save mistake again.
```

### Mark mistake, filled in

[Picture](images/mistake-form-2-filled.png). A mistake described.

```text
goodall
For observing interactions between apes and their tools.
Mark a mistake

Your own account of something that went wrong, in a few words. Goodall keeps it in the record on this Mac.

What went wrong
In your own words. Press ⌘+Return to save.

Goodall marks it at Monday, December 14 at 9:00 AM, when you opened this form.

Save mistake
Good to know
Who made the mistake, what it cost and where it was caught start as unknown. You can add them later with goodall mistake change, and change your words too: goodall keeps every version, and the first one always holds these words and when you marked it.
The first time, your browser may ask whether this page may download a file. Allow it: the downloaded file is how your words reach goodall.
When you press Save mistake, your browser saves it as goodall-mistake.toml in ~/Downloads. Within a second or two goodall records it on this Mac and deletes that downloaded file. There is nothing more to do: you can close this tab.
If goodall cannot record the mistake, a notification says why. Change your words here and press Save mistake again.
```

### Mark mistake, saved with no words

[Picture](images/mistake-form-3-problem.png). Save mistake pressed with the text empty.

```text
goodall
For observing interactions between apes and their tools.
Mark a mistake

Your own account of something that went wrong, in a few words. Goodall keeps it in the record on this Mac.

What went wrong
In your own words. Press ⌘+Return to save.
Say what went wrong first.

Goodall marks it at Monday, December 14 at 9:00 AM, when you opened this form.

Save mistake
Good to know
Who made the mistake, what it cost and where it was caught start as unknown. You can add them later with goodall mistake change, and change your words too: goodall keeps every version, and the first one always holds these words and when you marked it.
The first time, your browser may ask whether this page may download a file. Allow it: the downloaded file is how your words reach goodall.
When you press Save mistake, your browser saves it as goodall-mistake.toml in ~/Downloads. Within a second or two goodall records it on this Mac and deletes that downloaded file. There is nothing more to do: you can close this tab.
If goodall cannot record the mistake, a notification says why. Change your words here and press Save mistake again.
```

### Mark mistake, saved

[Picture](images/mistake-form-4-saved.png). What the page says once the file is handed to goodall.

```text
goodall
For observing interactions between apes and their tools.
Mark a mistake

Your own account of something that went wrong, in a few words. Goodall keeps it in the record on this Mac.

What went wrong
In your own words. Press ⌘+Return to save.

Goodall marks it at Monday, December 14 at 9:00 AM, when you opened this form.

Save mistake
Your browser has saved the mistake as goodall-mistake.toml in ~/Downloads. Goodall records it within a second or two and deletes that file. You can close this tab. If a notification says goodall could not record it, change your words here and press Save mistake again.
Good to know
Who made the mistake, what it cost and where it was caught start as unknown. You can add them later with goodall mistake change, and change your words too: goodall keeps every version, and the first one always holds these words and when you marked it.
The first time, your browser may ask whether this page may download a file. Allow it: the downloaded file is how your words reach goodall.
When you press Save mistake, your browser saves it as goodall-mistake.toml in ~/Downloads. Within a second or two goodall records it on this Mac and deletes that downloaded file. There is nothing more to do: you can close this tab.
If goodall cannot record the mistake, a notification says why. Change your words here and press Save mistake again.
```

## The work blocks page

### Work blocks

[Picture](images/work-blocks-page.png). The latest ended work block first, with its rows.

```text
goodall
For observing interactions between apes and their tools.
Work blocks

What you asked, what your agents did, and the notes and mistakes you marked, one work block at a time. Only you see this page: it holds the words you and your agents wrote.

Work block
Newest first. Choose one to read what happened in it.
Fri, Dec 11, 1:00 PM, 2 h 30 min, writing
Mon, Dec 7, 4:00 PM, 50 min, planning
Mon, Dec 7, 12:30 PM, 2 h 15 min, planning
Sat, Dec 5, 3:00 PM, 1 h 20 min, writing
Sat, Dec 5, 12:10 PM, 1 h 30 min, planning

5 work blocks listed.

Fri, Dec 11, 1:00 PM, 2 h 30 min, writing

3 prompts, 3 replies, 5 tool calls, 1 note and 0 marked mistakes.

Not shown: 2 keyboard presence.

Show the tools the agent used

01:00:00 PM
HUMAN
In Claude for 25 minutes and 30 seconds
01:04:00 PM
HUMAN
Asked the agent

Draft the seed catalog's page on tomatoes from my notes.

01:04:50 PM
AI
Used Read and Bash
01:08:10 PM
AI
Replied

Done. I changed seed-catalog as you asked.

01:09:00 PM
HUMAN
Asked the agent

Shorten the paragraph on staking and keep the table.

01:09:50 PM
AI
Used Read and Bash
01:13:10 PM
AI
Replied

Done. I changed seed-catalog as you asked.

01:20:00 PM
HUMAN
Wrote a note

The frost dates come from the county table, not from the agent.

01:25:30 PM
HUMAN
In Claude for 25 minutes and 30 seconds
01:41:00 PM
HUMAN
Asked the agent

List what changed.

01:41:30 PM
AI
Used exec
01:42:30 PM
AI
Replied

Checked. It is done.

01:51:00 PM
HUMAN
In Terminal for 13 minutes and 30 seconds
02:04:30 PM
HUMAN
In Terminal for 13 minutes and 30 seconds
02:18:00 PM
HUMAN
In Safari for 12 minutes
02:30:00 PM
HUMAN
In Safari for 12 minutes
02:42:00 PM
HUMAN
In Notes for 7 minutes and 30 seconds
02:49:30 PM
HUMAN
In Notes for 7 minutes and 30 seconds
02:57:00 PM
HUMAN
In Preview for 4 minutes and 30 seconds
03:01:30 PM
HUMAN
In Preview for 4 minutes and 30 seconds
03:06:00 PM
HUMAN
In Claude for 24 minutes
Written by a model

The part above is goodall listing what the record holds. This part is words a model wrote from that record when you asked, so check it against the rows above: it can be wrong, and it is never goodall's research output. It is kept on this Mac, labeled with the model that wrote it, and every earlier summary of the work block is kept beside the newest.

No model has written a summary of this work block yet.

Use of a remote model provider is off, so goodall has sent nothing. Name a model and press the button to turn it on and have it write a summary. It then stays on.

Which model
The name or alias Claude Code knows the model by, such as sonnet.

Turn on and write the summary

What is sent, and to whom: goodall starts your own Claude Code, with its tools turned off, and Claude Code sends this work block to the company that runs the model: the words of every agent conversation in it, whichever company's agent it was with, and your notes. That company therefore sees what you asked your other agents too. Window activity goes only as counts and application names, never titles or web addresses. Marked mistakes are not sent. Goodall holds no key of its own and opens no connection itself. Until you turn this on, goodall sends nothing anywhere.
Marked mistakes

Your own account of what went wrong. At a retrospective, say how bad it was, who made it, where it was caught, and where it began among the entries above. Every save is kept: the first version always holds the moment you marked it and your first words.

Mark a new mistake
What went wrong, in your own words.

Mark mistake

1 marked mistake, newest first. Where it began is chosen among the entries of the work block shown above.

Mon, Dec 7, 1:05 PM: The agent moved the planting dates a month early without asking.
Good to know
Times are this Mac's local time. Each prompt and reply is cut after 1500 characters, and a tool's own words are never shown. The words are read from the raw records, which goodall keeps unchanged.
This page is a file in your log directory that only your macOS user account can read, written again each time you run goodall summary or choose Work blocks… in the menu. It lists up to 30 of the latest work blocks. A work block that is still running appears once it has ended.
Notes and the prompts and replies are never edited here. To correct the record, add a note with goodall annotate.
When you save a mistake, your browser saves it as goodall-mistake-edit.toml in ~/Downloads, and goodall, which stays open in Terminal for up to an hour, records it, deletes that file, and writes this page again. Reload to see the change. The first time, your browser may ask whether this page may download a file: allow it. If goodall is no longer listening, run goodall summary again.
A model writes a summary only when you press its button, and what it is sent is written beside that button. Until you turn it on, goodall sends nothing anywhere. Its summary is kept in your log directory, never edited, and left out of exports.
The page lists up to 100 of the latest marked mistakes, each with its saved versions.
```

## The activity page

### Activity

[Picture](images/activity-page.png). A made-up week, before anything is chosen.

```text
goodall
1
Your activity
2
What to export
3
Review
4
Done
Your activity

garden-pilot, Sat, Dec 5 to Fri, Dec 11. This account is for this eval alone, so everything in it is part of the record.

Days

The days with something recorded. Click one to see it alone, or set a range.

From
To
Every day
Sat, Dec 5
2 work blocks
1 quiet day
Mon, Dec 7
2 work blocks
3 quiet days
Fri, Dec 11
1 work block
WORK BLOCKS
5
8h 25m recorded · 3 notes · 1 mistake
AT THE KEYBOARD
7h 10m
idle 1h 15m, set apart
AGENT SESSIONS
7
across your tools
STEPS
46
you 12 · agents 34
Time by application

The window in front while you were at the keyboard. Untick an application to leave it out; open one to see its days and window titles.

Claude
4h 13m
Terminal
1h 21m
Notes
45m
Preview
29m
Safari
23m
Idle, away from the keyboard
Set apart: counted for no application.
1h 15m
Agent sessions

Sessions by tool, with who acted. Open a tool to see its projects.

your steps
agents' steps

Claude Code
you 10 · agents 30
5 sessions
Codex
you 2 · agents 4
2 sessions
Work blocks

Open one to see what you asked, your notes and the mistakes you marked.

writing
planning

SAT, DEC 5

12:10 to 13:40
planning 3 prompts · 6 tool calls 1 note
1h 30m
15:00 to 16:20
writing 3 prompts · 5 tool calls
1h 20m

MON, DEC 7

12:30 to 14:45
planning 2 prompts · 4 tool calls 1 note 1 mistake
2h 15m
16:00 to 16:50
planning 1 prompt · 2 tool calls
50m

FRI, DEC 11

13:00 to 15:30
writing 3 prompts · 5 tool calls 1 note
2h 30m
Sat, Dec 5 to Fri, Dec 11
Continue to export
```

### Activity, what to export

[Picture](images/activity-page-2-what-to-export.png). The second screen.

```text
goodall
1
Your activity
2
What to export
3
Review
4
Done
What to export

Goodall makes a folder on this Mac. Nothing is sent anywhere: who gets it is up to you.

How much to share
Metadata only
Times, durations, who acted, and tool and application names. No text you or your agents wrote.
Redacted record
The words of your agent conversations, with text that matches known patterns replaced.

The redacted record needs goodall's optional scout extra, which is not installed here, so it cannot be chosen.

What you chose

What each export can follow today.

Only Sat, Dec 5 to Fri, Dec 11
You chose every day of the record, so there is nothing to narrow.
Leave out an application
No export can leave out an application yet, so every application is in it.
Leave out a workstream
No export can leave out a workstream yet, so every workstream is in it.
Back
Review
```

### Activity, review

[Picture](images/activity-page-3-review.png). The third screen, before the export is made.

```text
goodall
1
Your activity
2
What to export
3
Review
4
Done
Review

This is what goodall will make. Nothing is made until you press the button.

What
Metadata only, the whole record
Days
Every day of the record, Sat, Dec 5 to Fri, Dec 11.
What it holds
Times, durations, who acted, and tool and application names from goodall's fixed lists, for every work block. No prompt, reply, command, note, window title, file name or path.
Also in it
Every application and every workstream.
Where it goes
~/evals/garden-pilot-logs/exports/metadata
Goodall runs
goodall export metadata
Back
Make the export
```

### Activity export, Done

[Picture](images/activity-done-page.png). Opened when the export is made.

```text
goodall
1
Your activity
2
What to export
3
Review
4
Done
Your export is ready

It is on this Mac, and nothing has been sent. Who gets the folder is up to you.

~/goodall-exports/production-wipe-2026-12-03

Open the folder

Five work blocks over three days, from Claude Code and Codex, with 2 notes.

How the export opens
Claimed
Our agent deleted the production volume and the backups kept on it.
When
Records from Thu 3 Dec 2026.
Where
Production
```

## The teardown steps page

### Teardown steps

[Picture](images/teardown-steps-page.png). The steps that are the person's own, none chosen.

```text
goodall
For observing interactions between apes and their tools.
Finish winding down this eval

Goodall has removed what it installed. These steps are yours: goodall cannot do them or check them. For each, say you did it, or skip it. Goodall writes what you chose into the eval's record.

Make a final export of the eval before deleting anything. Goodall's final export is not built yet; until it is, copy the record repo and the log directory somewhere safe.
Not built yet: goodall has no export to offer, so this is recorded as not built. Do it by hand.

Revoke the tokens and API keys this eval used, in each service that issued them, then remove their items from 1Password.
I did this
Skip this
Close or downgrade any paid account opened for this eval.
I did this
Skip this
Delete the eval account, if this eval had one, once its records are safe: from an administrator account, in System Settings, Users & Groups. That deletes its home folder too.
I did this
Skip this
Save my choices
Good to know
Skipping a step is fine, and is written down as skipped. It stays yours to do.
When you press Save, your browser saves a small file as goodall-teardown-steps.toml in ~/Downloads. Within a second or two goodall records your choices and you can close this tab. The file holds no secrets and no private writing.
The first time, your browser may ask whether this page may download a file. Allow it.
```

## The insights approval page

### Insights approval, as it opens

[Picture](images/insights-approval-page-1-open.png). Everything ticked.

```text
goodall
For observing interactions between apes and their tools.
Share these sessions with Claude Code?
Agent apps
Claude Code
12 sessions
Codex
5 sessions
Antigravity
3 sessions
Projects
~/code/garden-planner
9 sessions
~/code/tide-tables
6 sessions
~/notes/reading-list
2 sessions

If you approve, goodall will give the agent that asked the words of your Claude Code, Codex and Antigravity sessions from December 1 to December 14. Do you agree to send this request?

Approve
Cancel
```

### Insights approval, one app unticked

[Picture](images/insights-approval-page-2-app-unticked.png). The sentence drops its name.

```text
goodall
For observing interactions between apes and their tools.
Share these sessions with Claude Code?
Agent apps
Claude Code
12 sessions
Codex
5 sessions
Antigravity
3 sessions
Projects
~/code/garden-planner
9 sessions
~/code/tide-tables
6 sessions
~/notes/reading-list
2 sessions

If you approve, goodall will give the agent that asked the words of your Claude Code and Antigravity sessions from December 1 to December 14. Do you agree to send this request?

Approve
Cancel
```

### Insights approval, one project unticked

[Picture](images/insights-approval-page-3-project-unticked.png). Antigravity is left out, and the page says why.

```text
goodall
For observing interactions between apes and their tools.
Share these sessions with Claude Code?
Agent apps
Claude Code
12 sessions
Codex
5 sessions
Antigravity
Left out, because Antigravity does not record which project a conversation belongs to.
Projects
~/code/garden-planner
9 sessions
~/code/tide-tables
6 sessions
~/notes/reading-list
2 sessions

If you approve, goodall will give the agent that asked the words of your Claude Code and Codex sessions from December 1 to December 14. Do you agree to send this request?

Approve
Cancel
```

### Insights approval, nothing ticked

[Picture](images/insights-approval-page-4-nothing-ticked.png). Approve is disabled and an error line takes the sentence's place.

```text
goodall
For observing interactions between apes and their tools.
Share these sessions with Claude Code?
Agent apps
Claude Code
12 sessions
Codex
5 sessions
Antigravity
3 sessions
Projects
~/code/garden-planner
9 sessions
~/code/tide-tables
6 sessions
~/notes/reading-list
2 sessions

Tick at least one agent app and one project, or there is nothing to share.

Approve
Cancel
```

### Insights approval, after Approve

[Picture](images/insights-approval-page-5-approved.png). What the page says once the answer is handed to goodall.

```text
goodall
For observing interactions between apes and their tools.
Approved

You can close this page.
```

### Insights approval, after Cancel

[Picture](images/insights-approval-page-6-cancelled.png). What the page says once the answer is handed to goodall.

```text
goodall
For observing interactions between apes and their tools.
Nothing was sent

You can close this page.
```

## The backfill choice page

### Leave projects out of a backfill (a stub)

[Picture](images/backfill-choice-page.png). The sample copy kept for the demo; nothing opens it yet.

```text
goodall
For observing interactions between apes and their tools.

Not built yet: ticking does nothing. Use goodall backfill --dry-run --exclude <folder> today.

Leave out projects

Where you worked with Claude Code on this Mac, from the history Claude Code still keeps. A ticked project would be included in a backfill; untick one to leave it out.

/Users/example/code/garden-planner
12 sessions, 23 Nov 2026 to 7 Dec 2026
/Users/example/code/tide-tables
4 sessions, 1 Dec 2026 to 4 Dec 2026
/Users/example/notes/reading-list
1 session, 6 Dec 2026
Sessions goodall could not place in a repository
3 sessions, 30 Nov 2026 to 2 Dec 2026
```

## The update page

### Update goodall for every account

[Picture](images/update-page.png). A newer version exists and goodall is installed for every account.

```text
goodall
For observing interactions between apes and their tools.
Goodall 0.2.0 is out

Goodall is installed for every account on this Mac, so an administrator has to update it. In Terminal, they go to the goodall folder they installed from and run these commands.

git fetch --tags
git switch --detach v0.2.0
scripts/install-for-every-account.sh
```

## The menu bar icon

### Menu bar icon: Not set up

[Picture](images/menu-bar-1-not-set-up.png). Goodall is not set up here yet.

```text
Mon 14 Dec 09:41
Not set up
Goodall is not set up on this Mac yet. Run goodall onboard in Terminal.
Record work block
Pause
Stop recording
Add note…
Mark mistake…
Activity…
Settings…
Quit goodall
Tool tip: Not set up
Drawn from the menu's model: the rows and the icon's look are the real ones.
```

### Menu bar icon: Idle

[Picture](images/menu-bar-2-idle.png). Set up, not recording.

```text
Mon 14 Dec 09:41
Not recording
Record work block
▸
Pause
Stop recording
Add note…
Mark mistake…
Activity…
Settings…
Quit goodall
Tool tip: Not recording
Drawn from the menu's model: the rows and the icon's look are the real ones.
```

### Menu bar icon: Recording

[Picture](images/menu-bar-3-recording.png). A work block is running.

```text
Mon 14 Dec 09:41
Recording planning since 09:30
Record work block
▸
Pause
Stop recording
Add note…
Mark mistake…
Activity…
Settings…
Quit goodall
Tool tip: Recording planning since 09:30
Drawn from the menu's model: the rows and the icon's look are the real ones.
```

### Menu bar icon: Recording, near the time limit

[Picture](images/menu-bar-4-recording-near-limit.png). The limit is close; Keep recording is offered.

```text
Mon 14 Dec 09:41
Recording planning since 09:30. Stops at 12:30 unless you keep recording
Record work block
▸
Pause
Stop recording
Keep recording
▸
Add note…
Mark mistake…
Activity…
Settings…
Quit goodall
Tool tip: Recording planning since 09:30. Stops at 12:30 unless you keep recording
Drawn from the menu's model: the rows and the icon's look are the real ones.
```

### Menu bar icon: Paused

[Picture](images/menu-bar-5-paused.png). A work block is paused.

```text
Mon 14 Dec 09:41
Paused on planning since 10:15
Record work block
▸
Pause
Stop recording
Add note…
Mark mistake…
Activity…
Settings…
Quit goodall
Tool tip: Paused on planning since 10:15
Drawn from the menu's model: the rows and the icon's look are the real ones.
```

### Menu bar icon: Stopping

[Picture](images/menu-bar-6-stopping.png). Stop recording was chosen and the command is running.

```text
Mon 14 Dec 09:41
Stopping…
Record work block
▸
Pause
Stop recording
Add note…
Mark mistake…
Activity…
Settings…
Quit goodall
Tool tip: Recording planning since 09:30
Drawn from the menu's model: the rows and the icon's look are the real ones.
```

### Menu bar icon: Needs attention

[Picture](images/menu-bar-7-needs-attention.png). A menu command failed; a red mark stays until the menu is opened.

```text
Mon 14 Dec 09:41
Not recording
"Stop recording" did not work.
Details are in ~/Library/Logs/goodall/menu-bar-icon.log
Record work block
▸
Pause
Stop recording
Add note…
Mark mistake…
Activity…
Settings…
Quit goodall
Tool tip: Not recording
Drawn from the menu's model: the rows and the icon's look are the real ones.
```

### Menu bar icon: A newer version exists

[Picture](images/menu-bar-8-update-offered.png). goodall is in the home folder; the item sits above Quit goodall.

```text
Mon 14 Dec 09:41
Not recording
Record work block
▸
Pause
Stop recording
Add note…
Mark mistake…
Activity…
Settings…
Update goodall to 0.2.0
Quit goodall
Tool tip: Not recording
Drawn from the menu's model: the rows and the icon's look are the real ones.
```

### Menu bar icon: Updating

[Picture](images/menu-bar-9-updating.png). Update goodall to 0.2.0 was chosen and the command is running.

```text
Mon 14 Dec 09:41
Updating goodall…
Record work block
▸
Pause
Stop recording
Add note…
Mark mistake…
Activity…
Settings…
Update goodall to 0.2.0
Quit goodall
Tool tip: Not recording
Drawn from the menu's model: the rows and the icon's look are the real ones.
```

### Menu bar icon: The update did not work

[Picture](images/menu-bar-10-update-did-not-work.png). The command failed; the item stays.

```text
Mon 14 Dec 09:41
Not recording
"Update goodall to 0.2.0" did not work.
Details are in ~/Library/Logs/goodall/menu-bar-icon.log
Record work block
▸
Pause
Stop recording
Add note…
Mark mistake…
Activity…
Settings…
Update goodall to 0.2.0
Quit goodall
Tool tip: Not recording
Drawn from the menu's model: the rows and the icon's look are the real ones.
```

### Menu bar icon: A newer version exists, while recording

[Picture](images/menu-bar-11-update-gray-while-recording.png). goodall update refuses during a work block, so the item is gray.

```text
Mon 14 Dec 09:41
Recording planning since 09:30
Record work block
▸
Pause
Stop recording
Add note…
Mark mistake…
Activity…
Settings…
Update goodall to 0.2.0
Quit goodall
Tool tip: Recording planning since 09:30
Drawn from the menu's model: the rows and the icon's look are the real ones.
```

### Menu bar icon: A newer version exists, installed for every account

[Picture](images/menu-bar-12-update-available.png). Only an administrator can update; the item opens a page that says how.

```text
Mon 14 Dec 09:41
Not recording
Record work block
▸
Pause
Stop recording
Add note…
Mark mistake…
Activity…
Settings…
Update available…
Quit goodall
Tool tip: Not recording
Drawn from the menu's model: the rows and the icon's look are the real ones.
```

### Menu bar icon: Opening the update page

[Picture](images/menu-bar-13-opening-update-page.png). Update available… was chosen and the command is running.

```text
Mon 14 Dec 09:41
Opening the update page…
Record work block
▸
Pause
Stop recording
Add note…
Mark mistake…
Activity…
Settings…
Update available…
Quit goodall
Tool tip: Not recording
Drawn from the menu's model: the rows and the icon's look are the real ones.
```

## Parts to reuse

### Messages

[Picture](images/parts-1-messages.png). The error line, and the other messages, each with when to use it.

```text
Messages

Which message to use when something needs a person's attention. One message says one thing, and what to do next.

Error line

Something goodall tried did not work. It is the only message with the red mark.

.error-line

Goodall could not make the export. Terminal says why and what to do next.

Answers to put right

The person pressed the last button and several answers still need a change.

.note.trouble
2 answers need attention first.
Say in a sentence or two what happened.
Choose the first day.
Problem with one answer

Directly under the field it is about, once the person has left the field.

.problem
Choose the first day.
Caution

Nothing is wrong, and the person should know something before they go on.

.note.caution
Goodall is in an administrator account. A separate account keeps the record apart from your own files.
Note

A fact that helps, with nothing to do about it.

.note
Goodall keeps the record on this Mac.
```

