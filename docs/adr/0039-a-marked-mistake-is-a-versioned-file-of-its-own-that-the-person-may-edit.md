# A marked mistake is a versioned file of its own, that the person may edit

A mistake is recorded only when a person marks it, and each marked mistake is one file in the record repo that the person may edit, with every save a commit so earlier versions can be read and restored. It holds the person's prose, the moment they marked it, its mistake impact, who made it, where it was caught, its mistake origin when they can point to one, and a postmortem summary (`GLOSSARY.md`). This partly reverses ADR 0029, which said a person's own account is a note with prose and a moment and no other field, and that nothing a person writes is edited. We kept that for notes and made mistakes a second kind of thing, because an account of a mistake is closer to analysis than to a record of one moment: the person learns more about it later, at a retrospective, and the account should come to say what they then believe. In the owner's words (2026-12-07): "mistakes are a high priority primitive so they should be their own kind of thing", and "they are more like analysis to me than records of what happened at a point in time like notes." Goodall detects no mistakes itself in version 1: "identification of important mistakes is one of the top applications of human judgment." We rejected a note with a marker, whose facts an analysis layer would work out later, because the person is the only source of those facts; and records beside the mistake with the latest standing, as `goodall fixblock` works, because git already keeps every version of a file.

## Consequences

- The first version is always kept as the first commit: the moment the person marked the mistake and their first words about it. An analyst can tell what was noticed in the moment from what was concluded later.
- Marking a mistake during a work block asks for prose only. Mistake impact, who made it, where it was caught, the mistake origin and the postmortem summary are added at a retrospective, and each starts as unknown.
- ADR 0029's reason still holds where it applied: nothing with fixed values is asked at the busiest moment.
- A mistake origin points into the record by event address (ADR 0026), so it survives a rebuild of the timeline.
- A mistake may be untraced. Goodall never requires an origin and never guesses one.
- Anything that quotes a mistake to someone else keeps the text it quoted, because the mistake may change afterwards. An agent briefing does this.
- A marked mistake holds the person's prose, so it stays out of exports until redaction, as a note does (ADR 0031).
- Where a mistake was caught keeps its two values and unknown (ADR 0018). Mistake impact is the person's judgment of their own work and is not an oversight score.
- `goodall-acp.7` ("Derived layer: where each error was caught"), which is about detecting mistakes, is out of version 1.
