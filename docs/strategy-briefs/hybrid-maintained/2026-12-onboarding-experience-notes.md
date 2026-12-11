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
