# Goodall

Goodall records what a person and their AI agents each did while doing real work together, so that the record can be analyzed and published. These are the terms it uses for that record and the setup around it.

## Language

### Evals and accounts

**Open-world eval**:
A study of what AI can do on real work in the real world, with a person working alongside the agents, as opposed to a benchmark run in a sandbox.
_Avoid_: Benchmark, experiment

**Construct**:
The question an eval sets out to measure, written down before the work starts. The setup page asks for it as "What do you want to learn about AI's impact on this project?".
_Avoid_: Research question, hypothesis

**Project**, **recorded project**:
What the setup page calls an eval, for a person who has never heard the word (the owner's decision of 2026-12-04). "Recorded project" where "project" alone could mean any work. Code, docs and issues keep "eval"; other words goodall shows a person have not been changed yet (goodall-ayy.39).

**macOS user account**:
One login on a Mac with its own home folder, the kind created under Users & Groups in System Settings. Written out in full; shortened to "account" only where the same paragraph has already said "macOS user account".
_Avoid_: Profile, user profile, macOS account, login

**Eval account**:
A standard (non-admin) macOS user account used for one eval and nothing else. It is the boundary of what the eval records: nothing outside it is recorded, and inside it only work in a work block is. The AI provider accounts signed in there need not be made for the eval (ADR 0020).
_Avoid_: Project account, eval machine, eval profile, sandbox

**AI provider account**:
A person's account with a company that offers AI models, such as a Claude account. It may be shared between an eval and other uses; goodall neither requires one made for the eval nor checks which is signed in (ADR 0020). The one place "provider" is the right word: for a program, say agent app or app family.
_Avoid_: Project account, eval login, model account

**Development account**:
An ordinary account where goodall itself is developed. It is outside any eval.

**Contributor**:
A person taking part in an eval, identified on every record their eval account produces. Agents are not contributors; records identify them by model and tool.
_Avoid_: User, participant, subject, agent contributor

**Roster**:
The list of an eval's contributors, each with an id and a display name.
_Avoid_: Team list, members

**Workstream**:
A named division of an eval's work, such as engineering or go-to-market, used to attribute effort and cost.
_Avoid_: Lane, track, category

**Administrator account**:
A macOS user account that can install software for the whole Mac and create other accounts. Goodall is installed from one, and the eval account is created from one (ADR 0022). An eval account is never an administrator account.
_Avoid_: Admin account, admin user, root, owner account

**Dedicated account mode**:
Recording in an eval account. The recommended way to run an eval: signing in to the account means recording (ADR 0021).
_Avoid_: Eval mode, isolated mode, standard mode

**Mixed account mode**:
Recording work blocks in a macOS user account the person also uses for other things, offered as a second choice so a person can try goodall on their own work (ADR 0021). ActivityWatch, when the person adds it, is their own and is kept to work blocks: goodall copies only what it recorded between a work block's start and end. On the setup page it is labeled "Try it out".
_Avoid_: Own-account mode, try-it-out mode, personal mode, demo mode

**Project**:
The work output itself, made for the outside world: the product, the paper, the business. An eval is the record of its making. Goodall's own things are never named for the project.
_Avoid_: Project (for an eval), project config, project account, project settings

**First sign-in setup**:
The setup goodall completes by itself the first time a person signs in to a new eval account, from pieces the administrator install put in place beforehand (ADR 0022).
_Avoid_: First-login setup, first run, bootstrap

**Administrator install**:
What `goodall onboard` does in an administrator account when the answers file asks for an eval account: it stages first sign-in setup where only root can change it and creates the eval account as a standard account, running each privileged command with the terminal handed over (ADR 0022, docs/setup/administrator-install.md). It sets up nothing in the administrator account itself.
_Avoid_: Admin install, system install, root setup

**First-run script**:
The short script, owned by root, that a LaunchAgent runs at every sign-in to every account. It runs `goodall sign-in`, which does nothing outside the eval account (ADR 0022).
_Avoid_: Login script, login hook, startup script

### Recording

**Recording**:
What goodall is doing while a work block is active. "Record" is the verb goodall uses with people ("goodall is recording", "record a work block"), chosen because it is the clearest word for consent (ADR 0021).
_Avoid_: Tracking, monitoring, logging, capturing (in words shown to a person)

**Menu bar icon**:
Goodall's icon in the Mac's menu bar. It is the recording indicator, showing whether goodall is recording, paused or not recording, and its menu starts, pauses and stops a work block (ADR 0024).
_Avoid_: Recording indicator (as a separate thing), tray icon, status item, menu bar app

**Pause**:
Ending the active work block with the intention of continuing. Recording again starts a new work block that names the one it continues. While paused, goodall is not recording.
_Avoid_: Suspend, break, hold

**Background start**, **background stop**:
A work block started or stopped by something other than the person's own command: signing in or out, a schedule or script, or goodall ending a block by itself. Each shows a notification (ADR 0021).
_Avoid_: Auto-start (as a noun for the event), silent start, automatic session

**Work block**:
A logged stretch of one contributor's work on one workstream, with a start and an end. Many agent sessions can fall inside one work block.
_Avoid_: Session (when a work block is meant), shift, timebox

**Agent app**:
A desktop or command-line program in which a person works with an agent, and whose own records of that work goodall copies: the Claude desktop app and Claude Code in a terminal, for example. With a person, name the agent apps where you can ("Claude Code, Antigravity and Codex"). "Application" alone means any program whose window ActivityWatch saw in front. In code and data the field keeps its older name, `source_application`.
_Avoid_: Source application, source (unqualified), harness, agent program, provider, vendor, tool

**App family**:
The agent apps from one maker that keep their records of agent sessions in the same place and form. Named for the product its apps carry, never for a model or a company: "the Claude family", "the Antigravity family", "the Codex family".
_Avoid_: Provider, vendor, platform, ecosystem, OpenAI family, GPT family

**Agent session**:
One conversation with an agent in one agent app, identified by that app's own id for it.
_Avoid_: Session (unqualified), run, chat, thread

**Claude session**:
An agent session in Claude Code, identified by Claude Code's own session id.
_Avoid_: Session (unqualified), run, chat

**Agent memory**:
The notes an agent keeps for itself, across its agent sessions in one project, and reads and changes with its own tools as it works. In the Claude family these are the files Claude Code keeps in `projects/<project folder>/memory/` inside its config folder. The agent writes them for itself: an agent briefing is written by goodall for a person to give their agents, and a handoff note is left by a seat while goodall is being built.
_Avoid_: Memory (by itself), context, CLAUDE.md (instructions a person writes for the agent), agent briefing, handoff note

**Prompt gate**:
The check that refuses a prompt to an agent while no work block is active, in dedicated account mode, unless the person chose to pause or stop recording and has not recorded since.
_Avoid_: Session gate, guard, lock

**Hooks-off file**:
The file `~/.config/goodall/hooks-off`, whose presence turns every goodall hook off at once, in every agent app, without editing any settings. It is the way around goodall when goodall itself is not working (ADR 0046).
_Avoid_: Kill switch, bypass flag

**Heartbeat**:
Evidence, left each time a hook fires, that a work block was still active at that moment.

**Inferred end**:
The end of a work block that nobody closed, taken from its last heartbeat.

### Records

**Record repo**:
The git repository, separate from goodall and from the work itself, that holds one eval's own records. It is local: goodall commits to it and never pushes (ADR 0023).
_Avoid_: Eval repo, project repo, instance repo

**Log directory**:
The folder, outside any repository, where an eval's raw records are kept.
_Avoid_: Log volume, logs folder

**Raw record**:
Something captured exactly as its source produced it: a transcript or a telemetry file.
_Avoid_: Raw log, source data

**Derived record**:
Something computed from raw records and goodall's own records, which can always be regenerated.
_Avoid_: Processed data, output

**Timeline**:
The derived record, one per eval, that lists in time order every entry from every agent app's transcripts, from ActivityWatch, and from notes. Each entry holds only times, numbers and values from fixed lists, plus a pointer to its place in a raw record; anything a person or a website could have written stays in the raw record.
_Avoid_: Rich local log, local log, event log, index

**Analysis layer**:
One style of analysis run over an eval's record, named after that style (such as `document_fidelity`). It keeps its conclusions in its own database, pointing at events by their event address, and never changes the records it reads (ADR 0026).
_Avoid_: Plugin, lens, analyzer, module

**Event address**:
Where an event sits in a raw record and what it is: the record's place (`kept_in`, `path`), the line or position in it, the content block within that line as Claude Code numbered it, and the entry's kind. Unlike a timeline entry's `id`, it stays the same when the timeline is rebuilt.
_Avoid_: Entry id, row id

**Factual layer**:
An analysis layer whose values two analysts with different theories of good oversight would both accept as true of the record. Regenerable: deleted and rebuilt on every run.
_Avoid_: Objective layer, neutral layer

**Judgmental layer**:
An analysis layer whose values depend on a theory or come from a model. Each run is kept, because it cannot be rebuilt byte for byte; a published one names its theory and author (ADR 0027).
_Avoid_: Subjective layer, opinion layer, classifier

**Transcript**:
An agent app's own file, or files, recording one agent session.
_Avoid_: Log, conversation log, chat history

**Telemetry**:
The stream of events, metrics and traces Claude Code emits about a session as it runs.
_Avoid_: Metrics, OTel data, logs

**Telemetry receiver**:
Goodall's own program that listens on 127.0.0.1 for Claude Code's telemetry and keeps each request as one line, from `goodall start` to `goodall stop`, one per work block (ADR 0002).
_Avoid_: Collector, OTel server, listener

**Receipt log**:
The file `receipts.jsonl` beside the telemetry files, where goodall's receiver records each request it stored: a sequence number, when it arrived, where its line is, and the length and hash of the body as sent (ADR 0013). A raw record, because none of it can be regenerated.
_Avoid_: Index, manifest, audit log

**Note**:
A contributor's own prose about the work, written by them and never by an agent, and associated with one moment on the timeline, not a stretch of time. The prose may describe the time over which things played out. Writing one is to **annotate** the timeline.
_Avoid_: Annotation (as a noun), journal entry, log entry, diary entry, comment

**Eval config**:
The settings that are true for every contributor to one eval: its name, roster, workstreams, declared scope, and whether it includes ActivityWatch.
_Avoid_: Project config, project file, settings

**Local settings**:
The settings true for one eval account on one machine: where its record repo and log directory are, which contributor it is and their main workstream, which secrets manager it uses, and, when the eval includes ActivityWatch, the port and identifier of the account's own ActivityWatch.
_Avoid_: Local config, machine config, pointer file

**Setup page**:
The page goodall opens in a browser to ask a person the questions needed to set up an eval account. Nothing is listening behind it.
_Avoid_: Wizard, onboarding form, web app, dashboard

**Note form**:
The page goodall opens in a browser, from the menu bar icon's Add note… or `goodall annotate --page`, to ask for one note: its prose and the moment it is about. Like the setup page, nothing is listening behind it (ADR 0030).
_Avoid_: Note dialog, note window, journal form, intervention form

**Answers file**:
The file holding one person's answers to the setup questions, produced by the setup page or written by hand for unattended setup.
_Avoid_: Config file, setup file, response file

**Secrets manager**:
A program that stores secrets outside files and can hand one to a program it launches.
_Avoid_: Vault, password manager, keychain

**Secret reference**:
A pointer to a secret held in a secrets manager, which names the secret without containing it.
_Avoid_: Secret, key, credential (for the pointer itself)

**Env file**:
The file in an eval account, named `.env`, that lists environment variable names and the secret reference each resolves to. It holds nothing else.
_Avoid_: Dotenv, secrets file, credentials file

**Shared env file**:
The file in the record repo, named `.env.shared`, that lists the non-secret environment variables every contributor's launched programs need.
_Avoid_: Public env file, plain env file, dev env file

**Declared scope**:
The repositories, and paths inside them, that count as an eval's dataset. Repositories are named by identity, not by where a copy sits on one machine. Declaring one is optional, and recording does not depend on it.
_Avoid_: Dataset boundary, org

### Attribution

**Intervention**:
A moment when a person overrode, corrected, redirected or rescued an agent, or had to act because the agent could not. Interventions are detected by analysis of the raw record; in the timeline one may show as a mixture of entries, such as a human transcript action, a note and a window in front, that is not fixed ahead of time.
_Avoid_: Override, correction, human-in-the-loop event

**Human transcript action**:
Something the person did in an agent session that the agent app wrote into its transcript, such as a prompt typed, a tool call refused or a reply interrupted, found by versioned rules. A prompt sent through the SDK is not one until a rule can tell a person from a script.
_Avoid_: Human action, user event, human turn

**Actor label**:
The answer, for one entry in a record, to who produced it: human, AI or harness.
_Avoid_: Attribution tag, author, role

**Harness**:
The software around the model that produces entries neither the person nor the model wrote, such as tool results and injected instructions. It is inside an agent app, and is not a name for one.
_Avoid_: System, scaffold, tool

**Corroboration**:
Checking an eval's own records against records someone else holds and the researcher cannot edit.
_Avoid_: Verification, validation, audit

**Delegation**:
Handing a piece of work to an AI agent.
_Avoid_: Amplification, disempowerment, automation rate

**Delegated edit**:
A change an AI agent made to a file through one of its file-editing tools (in the Claude family: Edit, MultiEdit, Write and NotebookEdit). The `document_fidelity` analysis layer follows what became of each one.
_Avoid_: AI edit, agent write

**Delegation event**:
One tool call an AI agent made, counted as a piece of delegation whether or not anything follows it to an outcome. A delegated edit is one kind; web research, shell commands, subagents and file reads are others. The `document_fidelity` layer's sufficiency report counts them by tool group.
_Avoid_: Action (a person's, in goodall's vocabulary), task

**Analyzable edit**:
A delegated edit with every ingredient the `document_fidelity` layer needs to tie it to an outcome: an instruction, a before-state, an after-state, its lines found, and at least one later version of the file.
_Avoid_: Valid edit, complete edit

**Rework**:
A later change to lines a delegated edit wrote, seen in a later version of the file. It says the text did not stay as the agent wrote it, not that it was wrong; whether a rework fixed a mistake is a judgment goodall's own output does not make.
_Avoid_: Correction, fix, mistake (for the change itself), corruption (DELEGATE-52's word for what it measures against a known target)

**Mistake**:
Something wrong in the work that was later noticed. Each mistake is recorded with where it was caught, as one of two values: **caught at review**, before the work left the person's hands, or **caught downstream**, after it had effects. It has three subtypes, by who made it.
_Avoid_: Error, error catch, bug, failure, oversight score, over-reliance, quality of review

**Agent mistake**:
A mistake made in work an AI agent produced.
_Avoid_: AI error, hallucination, model failure

**Human mistake**:
A mistake made in work the person produced, including an instruction they gave an agent.
_Avoid_: User error, operator error

**Hybrid mistake**:
A mistake that the person and an agent both contributed to, such as an agent filling a gap in an unclear instruction the wrong way.
_Avoid_: Shared error, joint failure

**Marked mistake**:
A mistake a person recorded. Only a person marks mistakes: goodall detects none itself.
_Avoid_: Flagged mistake, reported mistake, human-identified mistake

**Mistake origin**:
The moment or moments in the record where a mistake was made, as the person who marked it has pointed to them.
_Avoid_: Origin (by itself), root cause, source

**Traced mistake**, **untraced mistake**:
A marked mistake is traced when it has a mistake origin and untraced when it has none. Who made a mistake can be known without tracing it.
_Avoid_: Attributed mistake, located mistake

**Postmortem summary**:
The account of why a mistake happened, looking back, such as a five whys. Any marked mistake may have one; for an untraced mistake it is the only account of the cause.
_Avoid_: Cause account, root cause analysis, explanation

**Mistake impact**:
What a marked mistake cost, as the person who marked it judges, as one of four values. **Quick fix**: put right in minutes, with nothing else affected. **Costly fix**: put right, but it took real time or money. **Project damage**: set the project back in a way fixing did not fully undo. **Harm beyond the project**: affected people or things outside it. Unknown until the person says.
_Avoid_: Impact (by itself), severity, priority, seriousness, rework (for a costly fix)

**Agent briefing**:
A file goodall writes for a person to give their agents, holding what the record has to tell them, such as the marked mistakes. Goodall records each one it writes and keeps its exact text, because giving it to an agent steers the work that follows.
_Avoid_: Mistake briefing, export (it is not prepared for sharing with other people), memory, context file

**Work block summary**:
Goodall's account of one work block, shown to the person whose work it is. It has two parts: a factual part built from the record each time it is shown, and, when the person has turned on use of a remote model provider, a part written by a remotely hosted model, kept as a judgmental layer's run and labeled with the model that wrote it.
_Avoid_: Report, recap, digest, session summary

**Retrospective**:
A person's review of one or more work blocks, in which they read the work block summaries and mark mistakes. It is something the person does, not a record of its own.
_Avoid_: Review (which is where a mistake may be caught), debrief, postmortem (a postmortem summary is about one mistake)

**Off-agent work**:
What a person does for the eval outside any agent session, such as searching, reading, or writing instructions for an agent to follow.
_Avoid_: Manual work, human-only work

**Outcome record**:
A record of what actually went out into the world, such as a sent email, against which an agent's draft can be compared.
_Avoid_: Final output, deliverable

**Redaction policy**:
The versioned rules that decide what is removed from records before they are shared. Goodall has a default, and each eval may make it stricter or looser.
_Avoid_: Anonymization, scrubbing, sanitizing

**Export**:
A redacted or derived layer prepared for sharing, stamped with the versions of the redaction policy and derivation rules that produced it. A raw record is never an export.
_Avoid_: Release, dump, dataset

### Developing goodall

These terms describe how goodall itself is built. None of them is part of an eval or of what goodall records: a record still identifies an agent by model and tool.

**Seat**:
A named, lasting role in building goodall, covering one area of it. Every agent session that works on goodall holds one seat, except a consulting session (which includes a session used only as an interface to `factory.py` or `seat.py`), and a seat is held by one agent session at a time. The seat keeps its history when the model or tool behind it changes. A subagent holds no seat: it helps the agent that directs it, and its work counts as that seat's.
_Avoid_: Agent (when the lasting role is meant), persona, role agent, crew member

**Consulting session**:
An agent session that reads, reports, discusses and files issues with the owner, and holds no seat, makes no commits and writes no handoff note. Any session started without `GOODALL_SEAT` is one (ADR 0042); the owner opens an implementing session by setting it. What it files is labeled `seat:<key>` and `filed-by-consulting`. It never marks a seat held, so the factory can still start that seat.
_Avoid_: Advisor session, read-only seat, guest seat

**Charter**:
What the owner has written about one seat: the area it covers, its standing duties, and what it leaves to others.
_Avoid_: Persona, system prompt, job description

**Handoff note**:
What the agent holding a seat writes as its agent session ends, for whoever holds the seat next: where the work stands and what it would do next.
_Avoid_: Summary, session log, memory

**Factory**:
What the owner starts and stops to keep the seats working without being asked: a router, a runner, and the rule by which agreeing seats may merge a pull request.
_Avoid_: Orchestrator, swarm, pipeline, fleet

**Queue**:
A seat's ready issues in Beads: assigned to the seat's key, labeled `ready-for-agent`, and blocked by nothing. A review request is at the top of it.
_Avoid_: Backlog, inbox, task list

**Router**:
The part of the factory that gives each ready issue with no assignee to the seat whose charter covers it, and applies a triage label.
_Avoid_: Dispatcher, triager, scheduler

**Runner**:
The part of the factory that starts one agent session for each free seat whose queue is not empty, and settles each issue that session took. The session works the queue by its own judgment: which issues to take, whether to give one to a subagent, and when to hand off. Not the runner module inside goodall, which starts other programs (ADR 0011).
_Avoid_: Launcher, supervisor, worker pool

**Run**:
The time from one start of the factory to the next stop, named by the time it started.
_Avoid_: Cycle, batch, shift

**Verdict**:
What a seat posts on a pull request under the merge rule: a yes or a no, and the assumptions the change rests on, with a confidence for each.
_Avoid_: Approval, review (when the yes or no is meant), vote

**Shadow period**:
The first ten pull requests under the merge rule, in which seats post verdicts and the owner still merges, so the two can be compared.
_Avoid_: Trial, dry run, beta

**Calibration log**:
The one record of every triage label the router applied and every verdict a seat gave, from which the owner is shown a few to mark agree or disagree.
_Avoid_: Audit log, decision log, history

**Runaway**:
The factory continuing to spend or change things in a way the owner would not have chosen, with nobody noticing.
_Avoid_: Loop, incident, thrash

**Capture**:
The builders' word for the part of goodall that records work as it happens: the hooks, the work block, the copies of each agent app's records, and the telemetry. With a person, goodall says "recording".
_Avoid_: Collection, ingestion, tracking

**Surface**:
Anything goodall shows a person outside the terminal: one of its own pages, the menu bar icon and its menu, or a notification.
_Avoid_: Front end, UI, screen
