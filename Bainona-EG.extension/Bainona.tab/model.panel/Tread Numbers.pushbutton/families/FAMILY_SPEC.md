# Bainona Tread Number — Authoring Walkthrough

The Tread Numbers tool **auto-loads every `.rfa`** in this `families/` folder, so end users
never pre-load anything. You author the family **once** in the Revit family editor, then
Save-As one **per documentation scale** and drop them here.

## Per-scale family set (size table)

Because a Generic Annotation is constant paper-size, and we want each circle to read like
**one tread (≈ tread depth) at every scale**, the circle + label sizes scale by
**k = 100 ÷ scale**. Author one family per scale, named `Bainona_TreadNumber_1-<scale>`, and
the tool **auto-selects the one matching the active view scale** (nearest match otherwise;
the untagged `Bainona_TreadNumber` is the fallback). All sizes below are **paper mm**:

| File | Circle **radius** | Label size |
|---|---|---|
| `Bainona_TreadNumber_1-20.rfa`  | 7.0 mm  | 7.5 mm |
| `Bainona_TreadNumber_1-25.rfa`  | 5.6 mm  | 6.0 mm |
| `Bainona_TreadNumber_1-50.rfa`  | 2.8 mm  | 3.0 mm |
| `Bainona_TreadNumber_1-100.rfa` | 1.4 mm  | 1.5 mm |
| `Bainona_TreadNumber_1-150.rfa` | 0.93 mm | 1.0 mm |

Fastest authoring: finish the 1:100 family, then **Save-As** for each other scale and change
only the circle radius + label text size per the table. (Text height can't be a family
parameter in Revit — that's why these are separate families, not types.) `1:150` is near the
legibility limit; many offices reuse the 1:100 size there or skip tread-numbering at 1:150.

> Graceful fallback: if a folder has no matching family, the tool lets the user pick any
> loaded Generic Annotation family in the dialog. The circle toggle only works if the chosen
> family carries `Show Circle`, and the number only appears with a `Number` parameter — so the
> bundled families are the intended path.

Each family must satisfy the same **contract** below (only the circle/label sizes differ).

> Graceful fallback: if the `.rfa` is missing, the tool just lets the user pick any other
> loaded Generic Annotation family in the dialog. But the circle toggle only works if the
> chosen family carries the `Show Circle` parameter, and the number only appears if it
> carries the `Number` parameter — so the bundled family is the intended path.

Budget ~15 minutes. Exact menu labels vary slightly by Revit version; the **contract**
(family name, category, the two parameter names, and centring on the origin) is what the
tool depends on and must match exactly.

---

## The contract the tool depends on

The tool finds the family **by name**, places one instance per tread **at the origin point**
of each tread (upright, never rotated), and writes **by parameter name**:

| File | Family name | Category |
|---|---|---|
| `Bainona_TreadNumber.rfa` (+ `_1-<scale>` variants) | matches the file name | **Generic Annotation** |

The tool reads the `_1-<scale>` suffix from the **family name** to match the view scale, so
keep the family's internal name in sync with its file name (e.g. file
`Bainona_TreadNumber_1-50.rfa` → family name `Bainona_TreadNumber_1-50`).

### Parameters (written by the tool)

| Param | Type | Binding | Set by the tool to | Drives |
|---|---|---|---|---|
| `Number`      | Text   | **Instance** | `"1"`, `"2"`, `"3"` … (continuous up the stair) | the visible label |
| `Show Circle` | Yes/No | **Instance** | `1` when the dialog's "Draw a circle" is ticked, else `0` | circle visibility |

Three non-negotiables:
1. **Generic Annotation** category (so it scales with the view at a constant paper size and
   places on a plan view via `NewFamilyInstance(point, symbol, view)`).
2. **Instance** parameters (each placed number is different / individually toggled).
3. **Centred on the origin** — the tool places the family at each tread point, so the number
   (and its circle) must straddle the origin so it sits *on* the tread, not offset from it.

---

## Step 1 — Create + category

1. **File → New → Annotation Symbol → "Generic Annotation.rft"** (Metric is fine).
2. If prompted for category, confirm **Generic Annotation**.

## Step 2 — The number label

3. **Create → Family Types → New Parameter** → **Family parameter** (not shared is fine) →
   Name `Number`, Discipline *Common*, Type *Text*, **Instance**. OK. Give it a default of
   `0` so the label has something to show in the editor.
4. **Create → Label**. Click at the **origin** (intersection of the two reference planes).
   In the Edit Label dialog add the `Number` parameter, set **Sample value** to e.g. `8`.
   Set the label's horizontal and vertical alignment to **Center / Middle** so it is centred
   on the origin.
5. Select the label → set its **Text** type (font, size, colour) on the Properties palette.
   This text type is what end users edit to change the number's **font / size / colour** — so
   pick sensible presentation defaults (e.g. a 2.5 mm bold architectural font). Edit Type to
   refine later; every placed number follows this type.

## Step 3 — The circle

6. Create a new subcategory for the circle so its graphics are user-controllable:
   **Manage → Object Styles → Modify Subcategories → New** → name it `Circle` (under Generic
   Annotation). Give it the line weight / colour / pattern you want as the default.
7. **Create → Line** → draw a **circle** centred on the **origin**, radius sized to comfortably
   enclose a two-digit number at the label's text size (≈ 1.5–2.0 mm paper at 1:1, i.e. size it
   visually around the sample `8`). Select the circle → set its **Subcategory** to `Circle`.
8. Add the visibility toggle: **Create → Family Types → New Parameter** → **Family parameter**,
   Name `Show Circle`, Type **Yes/No**, **Instance**. OK.
9. Select the circle → Properties → next to **Visible**, click the small **=** (Associate Family
   Parameter) button → pick `Show Circle`. Now the circle shows only when `Show Circle = 1`.

## Step 4 — Finish

10. **Flex test**: Family Types → change `Number` (e.g. `12`) and toggle `Show Circle` on/off →
    the label updates and the circle appears/hides, both **centred on the origin**.
11. Save as **`Bainona_TreadNumber.rfa`** in this `families/` folder.

---

## Step 5 — Verify against the tool

- [ ] File named **exactly** `Bainona_TreadNumber.rfa`; family name inside matches.
- [ ] Category is **Generic Annotation**.
- [ ] `Number` (Text) and `Show Circle` (Yes/No) are both **Instance** parameters.
- [ ] Label + circle are **centred on the origin**; flexing keeps them centred.
- [ ] Drop the `.rfa` into this folder → run **Tread Numbers** → it appears **pre-selected**
      in the dialog with no manual loading.

---

## Troubleshooting

| Symptom | Likely cause | Fix |
|---|---|---|
| Numbers place but show blank / `0` | label not bound to `Number`, or `Number` is a Type param | rebind the label to an **Instance** `Number` param |
| Circle never shows / never hides | `Show Circle` not associated to the circle's **Visible** property, or it's a Type param | associate Visible → `Show Circle` (**Instance**) |
| Numbers sit beside the tread, not on it | label/circle not centred on the family origin | re-centre both on the origin |
| Wrong font / colour | that's set by the **label's Text type** | Edit Type on the label, or pick a different text type |
| Family doesn't pre-select | filename / family-name mismatch | match `Bainona_TreadNumber` exactly |
| Treads numbered one too many / few | office convention vs `StairsRun.ActualTreadsNumber` | change `_tread_count()` in `script.py` |

---

## v2 (documented, not built)

- Rotate each number to align with the run direction (currently always upright).
- True winder-aware spacing (v1 spaces treads evenly by path arc-length).
- Expose text size / circle radius as instance params editable from the dialog.
