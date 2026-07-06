# Views From Levels

Generate Floor Plan and Ceiling Plan views for every level, across every discipline, in
one pass — instead of creating each plan view by hand.

!!! info "At a glance"
    - **Ribbon:** Bainona → Views → Views From Levels
    - **Use it to:** batch-create discipline plan views for a set of levels
    - **Revit:** 2021 – 2026

## What it does

Views From Levels builds a grid of **levels × disciplines** and creates a Floor Plan and/or
Ceiling Plan view for every checked combination, naming each one
`{Prefix}{Level}{Suffix}` and assigning a view template per plan type. Views are created
after the window closes, so every Revit write happens in a proper API context.

The discipline table ships with four rows pre-filled — **HVAC, Plumbing, Electrical, Fire
Fighting** — but rows are fully editable and you can add or remove them. You can also save
your discipline setup as a **preset** and load it again on future projects.

## When to use it

- Starting a new project and need a full set of MEP plan views per level
- Rolling out a new discipline (or renaming convention) across every level at once
- Reusing a studio-standard discipline setup via a saved preset

## The window

<figure markdown>
  ![The Views From Levels window](../../assets/tools/views/views-from-levels/dialog.png){ loading=lazy }
  <figcaption>Levels on the left, the discipline table on the right. The status bar shows exactly how many views will be created. Click to zoom.</figcaption>
</figure>

- **Levels** (left) — every level in the model, ticked by default, with **Select All**
- **Disciplines** (right) — one row per discipline: **Enabled · Discipline · Prefix ·
  Suffix · FP · CP · FP Template · CP Template**
- **Load Preset** / **Save Preset** — reuse a discipline setup as a JSON file
- **+ Add Row** / **- Remove Row** — customize the discipline list
- The status bar updates live: *"N levels — M disciplines enabled — Will create: X views"*

## Step by step

1. Open **Bainona → Views → Views From Levels**.
2. In the **Levels** panel, untick any levels you don't want views for (all are ticked by
   default).
3. In the **Disciplines** table, configure each row:
    - Tick **Enabled** for the disciplines you need.
    - Set **Prefix** / **Suffix** — the view name becomes `{Prefix}{Level}{Suffix}`.
    - Tick **FP** and/or **CP** to create a Floor Plan and/or Ceiling Plan for that row.
    - Pick a **FP Template** / **CP Template** from the dropdown, or leave `<None>`.
    - Use **+ Add Row** / **- Remove Row** to add a custom discipline or drop one you
      don't need.
4. Check the status bar for the view count, then click **Generate** and confirm.
5. Views are created; the output panel logs each one, and the summary reports **Created**
   vs. **Errors**.
6. You'll be asked whether to **save the discipline setup as a preset** — say yes to reuse
   it on the next project via **Load Preset**.

## Notes & limits

!!! tip "Editing multiple rows at once"
    Select several discipline rows, then edit one cell — the same value is applied to
    every selected row. Handy for setting the same template across many disciplines.

- Each view is created in its **own transaction**, so one failing combination doesn't stop
  the rest — check the output panel for any per-view errors.
- View names are made unique automatically if a name is already taken.
- **Not yet supported:** a per-row view **Discipline** parameter, and Area Plans /
  Structural Plans (both on the roadmap).
