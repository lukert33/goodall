# The insights approval page

Opened by the insights command (ADR 0048, Beads goodall-4ev6.11.6) before it
gives an agent any words of a person's sessions. The page, top to bottom: the
title ("Share these sessions with Claude Code?", or "your agent" when goodall
cannot tell which app asked), **Agent apps** (each ticked, with its session
count), **Projects** (each ticked, with its session count), the owner's
sentence naming the apps that will go and the days, then **Approve** and
**Cancel**. The words are the owner's (2026-12-16); a change to them is the
owner's.

| State | What the page does |
| --- | --- |
| Opens | Everything ticked. |
| An app unticked | The sentence drops its name. |
| A project unticked | Antigravity (any app with no folder of its own) is unticked and cannot be ticked; its second line says why. |
| Nothing would go | Approve is disabled and an error line replaces the sentence. |
| After Approve | "Approved", then "You can close this page." |
| After Cancel | "Nothing was sent", then "You can close this page." |

Days have no tick boxes: the sentence says the range ("on December 1", "from
December 1 to December 14", or with years when the range crosses one), and a
person who wants other days cancels and asks again.

How it answers is ADR 0012 and ADR 0030, as for the teardown steps page: no
server, and Approve or Cancel makes the browser save
`goodall-insights-approval.toml` in `~/Downloads`, which the waiting command
picks up. The file holds the outcome, the app names in goodall's records and
the folders that stayed ticked. Goodall checks it again: it accepts only apps
and folders it listed, an approval needs one of each, and an app with no
folders is refused while a project is unticked. The page remembers nothing
between requests. Code: `goodall.surfaces.insights_approval_page.ask`.

Hand checks the tests cannot make (no real browser is used): the boxes read
with their counts in VoiceOver, a disabled Approve is announced, and the
download prompt appears once in Safari and Chrome.
