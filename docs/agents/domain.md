# Domain Docs

How the planning and engineering skills use this repo's domain documentation.
Bainona-EG is a single-context repo: one `GLOSSARY.md` and one `docs/adr/` at the repo root.

## Before exploring, read these

- **`GLOSSARY.md`** at the repo root: the project's own words (tool names, Revit terms as
  Bainona uses them).
- **`docs/adr/`**: decisions that touch the area you're about to work in.

Neither exists yet. If they don't exist, **proceed silently**: don't flag their absence and don't
create them upfront. `/domain-modeling` (reached through `/grill-with-docs`) creates them when a
term or a decision is actually settled.

These files are public, like the rest of the repo: no client names, project names or
model details in them.

## Use the glossary's vocabulary

When your output names a domain concept (an issue title, a refactor proposal, a hypothesis, a
test name), use the term as `GLOSSARY.md` defines it. Don't drift to synonyms it lists under
_Avoid_. If the concept isn't in the glossary yet, either you're inventing language the project
doesn't use (reconsider) or there's a real gap (note it for `/domain-modeling`).

## Flag ADR conflicts

If your output contradicts an existing ADR, say so rather than silently overriding:

> _Contradicts ADR-0007 (...), but worth reopening because…_

The hard rules in `CLAUDE.md` (no Revit writes inside `ShowDialog()`, never
`PublishCoordinates()` on a computed position, test in Revit before merge) outrank any ADR.
