<!--
Write for a reader who has not seen the issue or the conversation behind this
change. Keep every heading in this order; write "None" under one that does not
apply. The owner should be able to stop after the first section.
-->

## What the owner needs to decide

<!--
Put every request for the owner's attention here, and nowhere else. A question
found only further down counts as not asked.

If there is nothing to decide, write "Nothing", and then, if the pull request
still waits for the owner, the one rule that makes it wait.

Otherwise number the decisions, most important first. For each one, give:

- the question, in words that need no knowledge of the code
- what a person using goodall would notice with each answer
- what you recommend and why, and what happens if the owner just merges

Quote any new words a person will see. Then list, in a line each, the choices
you already made that the owner accepts by merging, and any risk or untested
part that could change their answer. Leave out file names, function names and
test results: they belong below.
-->

## What is the change?

<!--
What is different after this merges, in plain language, in a few sentences.
Put a longer account for reviewers of the code in a <details> block after them.
-->

## In service of what goal?

<!-- The outcome this moves forward, and the beads issue(s) it addresses (for example goodall-yjt.1). -->

## Does it introduce any dependencies?

<!--
"None", or for EACH new or upgraded package (runtime, development or build):

- What it is for, and why the standard library or an existing dependency was not enough
- Maintainer or organization, and the canonical repository
- Advisory history (OSV.dev, GitHub Security Advisories) and how quickly past issues were fixed
- License
- Direct and transitive dependency count
- The date these facts were checked
- Anything you could not verify
- Confirmation that the project owner approved it and that its row is in docs/DEPENDENCIES.md
  (if they have not approved it yet, ask in the first section)
-->

## Alternatives considered

<!-- Other approaches you weighed and why this one won. "None" is fine for a small change. -->

## How was it verified?

<!--
- The failing test(s) you started from, outermost first
- Results of: uv run pytest, uv run ruff check ., uv run ruff format --check ., uv run mypy
- Anything checked by hand, and anything you could not verify
-->

## Who did the work?

<!-- Which parts a person wrote and which parts an AI agent wrote, and which model. AI-authored commits keep their Co-Authored-By trailer. -->
