# A note's prose may hold email addresses, and stays out of exports until redaction exists

A note's prose may contain email addresses, and goodall no longer refuses one there. Until the redaction policy is built, no export carries a note's prose. The refusal came from the first record formats (2026-11-16), written when the record repo was pushed to a shared remote and every record had to be safe to publish. Since then the record repo has become local and never pushed (ADR 0023), and data leaves the Mac only through an export under a versioned redaction policy (ADR 0017). A note is the person's own prose about their work (ADR 0029). It will name customers, suppliers and colleagues whatever goodall checks, and an email address is often the plainest way to say who. Refusing that one pattern costs the person a note at a busy moment, and buys a false sense that the rest of the prose is safe. ADR 0017 already says no pattern-matching pass can be trusted to find private text. So privacy is handled where data leaves: as ADR 0016 did for window titles and page addresses, the Scout export leaves a note's prose out until redaction is designed. It keeps the note's moment and work block, so an analyst still sees that a note was written and when. We rejected keeping the refusal, which protects one kind of personal data while names pass, and warning without refusing, which interrupts just the same.

## Consequences

- Email addresses are still refused everywhere else in goodall's own records: in ids, names, the eval config and every structured field, where they have no reason to be.
- Secret shapes are still refused everywhere, a note's prose included (invariant 4). A leaked key does harm by itself; a name or an address needs context to.
- A note's prose still never reaches the timeline or an analysis layer's database (ADR 0019, ADR 0026).
- The note form stops checking prose for email addresses, and keeps checking it for secrets.
- When the redaction policy is built (goodall-5rj.1), it decides how a note's prose enters an export, and this ADR's export rule is revisited then.
