# Issue tracker: Local Markdown

Used by the planning skills (`/wayfinder`, `/to-spec`, `/to-tickets`, `/prototype`, `/research`).
Bainona-EG is a public repo, so planning tickets are **not** GitHub Issues: they are local
markdown files that never leave this PC.

## Where tickets live

In the `.scratch/` folder of the **main checkout**: the first path `git worktree list` prints
(on the home PC `D:\Dev\repos\Bainona-EG\.scratch\`). Not in the worktree you are working in:
a worktree's own files vanish when it is removed, and other worktrees cannot see them.
`.scratch/` is in `.gitignore`, so nothing in it is ever committed. Switching the Revit bench
with `revit_bench.py` leaves it alone (git keeps ignored files across a checkout).

Tickets are per PC: the work PC has its own `.scratch/`.

## Conventions

- One feature per directory: `.scratch/<feature-slug>/`
- The spec is `.scratch/<feature-slug>/spec.md`
- Implementation issues are one file per ticket at `.scratch/<feature-slug>/issues/<NN>-<slug>.md`, numbered from `01`, never a single combined tickets file
- Triage state is a `Status:` line near the top of each issue file
- Comments and conversation history append to the bottom of the file under a `## Comments` heading

## When a skill says "publish to the issue tracker"

Create a new file under `.scratch/<feature-slug>/` in the main checkout (creating the directory if needed).

## When a skill says "fetch the relevant ticket"

Read the file at the referenced path. The user will normally pass the path or the issue number directly.

## Branches the skills would push

`/wayfinder` research and `/prototype` keep their findings on throwaway branches. In this repo
those branches stay **local**: never push a `research/*` or prototype branch. Put the findings,
or a pointer to the local branch, in the ticket file instead. Work that will be merged still
follows `CLAUDE.md` (worktree branch, PR, Revit bench, then merge).

## Wayfinding operations

Used by `/wayfinder`. The **map** is a file with one **child** file per ticket.

- **Map**: `.scratch/<effort>/map.md` (the Notes / Decisions-so-far / Fog body).
- **Child ticket**: `.scratch/<effort>/issues/NN-<slug>.md`, numbered from `01`, with the question in the body. A `Type:` line records the ticket type (`research`/`prototype`/`grilling`/`task`); a `Status:` line records `claimed`/`resolved`.
- **Blocking**: a `Blocked by: NN, NN` line near the top. A ticket is unblocked when every file it lists is `resolved`.
- **Frontier**: scan `.scratch/<effort>/issues/` for files that are open, unblocked, and unclaimed; first by number wins.
- **Claim**: set `Status: claimed` and save before any work.
- **Resolve**: append the answer under an `## Answer` heading, set `Status: resolved`, then add a context pointer (gist + link) under the `## Decisions so far` heading in `map.md`.
