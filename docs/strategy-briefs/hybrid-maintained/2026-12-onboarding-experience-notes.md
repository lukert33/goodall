Ideally, goodall would install ActivityWatch or automate as much of that installation as is convenient and secure.

### 2026-12-11
From Luke's hand test of a fresh install of main, https://github.com/lukert33/goodall/commit/01b52afffea4431d7c7885fac3b9dcde91509afc.

With reference to the plan at [outreach's backfill demo script](outreach/backfill-demo)

**High Priority**
1. The onboarding browser page makes no reference to assembling records from historic transcripts, and asks for data that is too anchored on the idea of specifically an open world eval in a separate profile. WE NEED TO STOP ANCHORING ON THIS.
2. `goodall report --since 2026-08-01 --repo ~/Atlas-Intelligence-Backend` raised `goodall: error: argument <command>: invalid choice: 'report', maybe you meant 'export'? (choose from 'onboard', 'doctor', 'start', 'stop', 'pause', 'fixblock', 'delete', 'status', 'icon-state', 'settings', 'annotate', 'timeline', 'analyze', 'hook', 'sign-in', 'sync', 'logs', 'export', 'dry-run', 'teardown', 'release')` despite the claim by outreach that it was "Built by goodall-1wj.5 ("Show a preview report of agent history with
goodall report") on goodall-1wj.4 ("Build a preview timeline straight from
Claude Code's projects folder"), with goodall-1wj.11 ("Count each
transcript entry once, and recognise side-session and relayed prompts").

3. We should note that for demos of the cli, using $DEMO placeholder constants is annoying because it's not illustrative.
4. Where is the timeline view? Where is the non-terminal UI for deselecting what should be copied into records?

### 2026-12-12
From the owner's hand test of the [backfill demo script](../../outreach/backfill-demo.md) in a demo account, main at https://github.com/lukert33/goodall/commit/29e005b7b9169b0eb56fa9f4f857fbd468f8783a.

1. There is no cue to tell the user what to do after they complete setup and get a toml file.
2. It's hard to just paste complex commands into a demo: it's not realistic that the person would know what to do.
3. Aside from that, export seems to fail:

   ```
   demo@Mac repos % goodall export metadata --since 2026-12-03 --until 2026-12-03 --repo ~/repos/harborline-demo-api --incident incident.toml --output ~/demo-export
   FAIL  The incident file incident.toml could not be read. Nothing was exported.

   Why   The evidence header shows what the incident file says, and goodall will not guess at a part it
         cannot read.

   Next  Fix the file, as docs/export/evidence-header.md describes, and run the export again; or leave
         out --incident to export with every part the person gives shown as not recorded.
   demo@Mac repos %
   ```

   Cause, added by Claude the same day: the command ran in `~/repos`, and `incident.toml` was in `~`, so there was no file at the path given. `read_incident_file` (`src/goodall/export/evidence_header.py`) reports a missing file as one that "could not be read" and says to fix it. The message does not say the file is missing or which folder goodall looked in, and the demo script does not say which folder to run the command from.
