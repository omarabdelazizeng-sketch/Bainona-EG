# Family Reloader

Reload one or more RFA families into many Revit projects in a single run — both
file-based (closed) projects and ones already open in Revit.

!!! info "At a glance"
    - **Ribbon:** Bainona → Families → Family Reloader
    - **Use it to:** push updated families into several projects at once
    - **Revit:** 2021 – 2026

## What it does

Pick a set of family (`.rfa`) files and a set of projects, and Family Reloader loads each
family into every project, saving as it goes:

- **File-based projects** are opened, have the families reloaded, saved or synced, then
  closed automatically.
- **Already-open projects** have the families reloaded in place and are left open.

Each family reports a per-project status:

| Status | Meaning |
|:--|:--|
| **OK** | The family existed and was updated |
| **ADDED** | The family wasn't in the project — it's now been added |
| **SKIP** | The family existed but had no changes |
| **LOCKED** | The family is checked out by another user (workshared models) |

## When to use it

- You updated a shared family and need to push it into several project files
- You're rolling out a family-library update across a set of models
- You want to refresh a family in the model(s) you already have open, without hunting
  through *Insert → Load Family* in each one

## Before you start

!!! warning "It saves every project"
    For each project the tool saves (or syncs to central). Read-only files are detected and
    skipped automatically, but make sure you actually want the reload written to disk.

## Step by step

1. Open **Bainona → Families → Family Reloader**.

    <figure markdown>
      ![The Family Reloader window](../../assets/tools/families/family-reloader/dialog.png){ loading=lazy }
      <figcaption>Add families on the left, projects on the right, then reload. Click to zoom.</figcaption>
    </figure>

2. Under **1 · Family Files (.rfa)**, click **Add Families** and pick the family files
   (multi-select is supported). Use **Clear** to start over.
3. Under **2 · Projects (.rvt)**, add projects two ways — **Add Files** to browse for
   `.rvt` files, and **Add Open** to include projects already open in Revit (they show up
   tagged `[Open]`).
4. When the status bar reads *"Ready to reload N families into M projects,"* click
   **Reload Families**.
5. Review the per-project report in the pyRevit output panel and the summary table
   (OK · Added · Skipped · Locked · Linked · Read-only · Errors).

## Notes & limits

!!! note "One transaction per family"
    Each family loads in its own transaction, so a failure on one family never rolls back
    the others in that project.

- Families **overwrite** the existing version without prompting (parameter values included).
- **File-based** projects are opened, saved or synced (local vs. central is auto-detected),
  and closed for you; **open** projects stay open afterwards.
- A project currently loaded as a **Revit Link** in another open project is skipped — Revit
  can't run transactions on a linked document. Close the host project first, then re-run.
- **Read-only** project files are skipped and reported, never opened.
- On the roadmap: a **dry-run** mode that reports what would change without saving.
