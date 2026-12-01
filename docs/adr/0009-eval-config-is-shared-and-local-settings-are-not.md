# The eval config is shared and local settings are not

Settings are split by one test: is this true for every contributor to the eval? What passes goes in the eval config, in the record repo: the eval's name, the roster of contributors, workstreams, declared scope and intervention categories. What is true only for one eval account on one machine goes in local settings: where the record repo and log directory are, which contributor the account is and their main workstream, and which secrets manager it uses. Its secret references sit beside local settings in the env file (ADR 0010). The two hold different keys and local settings never override the eval config, because an override would let two contributors' records disagree about what a workstream is. Secret references stay local even though a shared file would let a team agree on one vault layout once: a reference points into one person's secrets manager, vault names and managers can differ between people, and keeping references and email addresses out of the eval config means it can be published as it stands.

## Consequences

The declared scope names repositories by identity, never by a local path. The record repo's remote is read from git and stored nowhere else. Facts about a machine (hostname, operating system, tool versions) are written onto each work block as observations and appear in neither file.

Amended 2026-11-26 (owner): the record repo has no remote that goodall uses (ADR 0023), so for now an eval is one person's record and the eval config is shared with nobody. The split stays as it is, ready for the day several people's records are associated.

Amended 2026-12-01 (owner): intervention categories left the eval config when notes replaced interventions (ADR 0029), so eval config schema version 2 has no `intervention_categories`. A version 1 file that still lists them is read as version 2 with the key ignored, and never rewritten (ADR 0028).
