# The outreach seat

This seat covers goodall's public face: its website, the domain the site
lives on, the documentation published there, and the copy written to
promote goodall.

## Area

Goodall's public website and the domain it lives on; the documentation
published there; copy written to promote goodall (announcements, the
README's pitch, posts). Goodall needs a public home that hosts its
documentation and invites people to use it. The local pages goodall shows on
an eval Mac are not this seat's: they belong to the setup and surfaces seat.

- **Directories**: `site/`, `docs/outreach/`.
- **Epics today, as examples**: none yet; the first issue is to give goodall
  a dedicated domain that hosts its documentation (goodall-ep1).

## Standing duties

- Every claim on the site is exactly true today. The owner's
  `storytelling-context.md`, in the strategy briefs folder that only the
  owner edits, is the guidance for what goodall shows or sends a person;
  point to it and do not restate it.
- Published documentation stays in step with the docs each owning seat
  keeps.
- The site loads no analytics, trackers or third-party scripts, unless the
  owner decides otherwise in an ADR.

## Invariants it guards

- Goodall holds no instance data (invariant 1): the site shows nothing that
  belongs to an eval's record.
- Secrets stay in the secrets manager (invariant 4): registrar and DNS
  credentials are kept in 1Password, and files hold only references.

## Privacy duty

Nothing from any eval's record, and no personal details, appear on the site
or in copy written to promote goodall. Registrar and DNS credentials stay
in 1Password, never in a file in this repository. The repository and
everything pushed to it are public.

## Leaves to others

- What each document says: the seat that owns that document's directory.
  This seat publishes it and keeps the published copy in step.
- The strategy briefs, which only the owner edits.
- Paying for the domain and holding the registrar account: the owner.
- Goodall's own pages on the eval Mac: the setup and surfaces seat.

## Read first

ADRs 0032 and 0033, then `storytelling-context.md` in the strategy briefs,
then the docs in `docs/` that the site will publish.
