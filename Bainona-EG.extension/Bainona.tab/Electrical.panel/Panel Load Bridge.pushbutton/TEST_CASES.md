# Panel Load Bridge — Manual Revit Verification Matrix

Tool version under test: **1.4.0.0** (`script.py` and `bundle.yaml`).

This is the release-acceptance evidence pack for Panel Load Bridge. Run it in
a disposable copy of a scratch model and attach the requested screenshots,
pyRevit output, and save/sync result to the PR or release handoff. The offline
repository gate does not exercise Revit, WPF, electrical circuiting, or
worksharing behavior.

## Evidence to record for every executed case

- Revit version and pyRevit version; host-model type (local or workshared) and
  whether the source link is loaded.
- The host board, linked DP, level, distribution-system name, and source load
  classifications used. Capture the source DP panel schedule before running.
- The Panel Load Bridge grid/status, final task dialog, and pyRevit output
  summary (created, updated, skipped, and failed counts).
- Before/after host-board panel-schedule evidence, plus the result of Undo and
  Save or Synchronize with Central as applicable.

## Scratch-model baseline

Prepare a host model and one linked electrical model. In the link, place a DP
on a level that also exists at the corresponding transformed elevation in the
host; circuit at least one real terminal device to that DP for every load
classification under test. The source DP must therefore have branch circuits
and non-zero connected load. Place a host board on the matching host level,
with a usable distribution system and at least one available connector/slot.
Load and place the link in the host. Use a uniquely named disposable board and
link so created stand-ins and their `OA_PANEL_BRIDGE|<link instance id>|<DP id>`
Comments tag are easy to inspect.

The load is carried by the geometry-free carrier families in the tool's
`families/` folder (`PLB_Load_<classification>.rfa`), not by devices copied from
the link, so the source devices only need to exist to be READ. Confirm the
folder holds a family for every classification under test; for PLB-06 use one
source DP that also carries a classification with no family.

| ID | Case and setup | Action | Expected result / acceptance evidence | Version or model requirement |
|---|---|---|---|---|
| PLB-01 | Prerequisites and level scope. Use the baseline; add a second linked DP with branch circuits on a different level. | Choose the host board in **Find DPs**. | The setup view identifies the board level and distribution system. The review grid offers only linked, circuited DPs whose transformed location resolves to the chosen board's level; the other-level DP is not offered. | Any supported Revit; baseline scratch model. |
| PLB-02 | Happy path and linked source. Use one selected, same-level linked DP whose classifications all have a carrier family. | Keep its row ticked and build it. | One host stand-in DP is created from the link and fed to the selected board. Each classification with load has up to three `PLB_Load_<classification>` carriers placed fresh in the host, one circuit per carrier, and the DP is the ONLY element copied out of the link. The grid's linked DP/classification values and output summary identify the source; nothing is manually authored. | Any supported Revit; loaded link required. |
| PLB-03 | Distribution-system matching. Use a linked DP with a valid distribution system and compatible connectors/poles. | Build its row, then inspect the host stand-in. | The stand-in has a distribution system before circuiting and can be connected to the board. Record the linked and host display names and the successful result. Do not compare cross-document element ids: they are not evidence of identity. | Any supported Revit; compatible source DP, host board, and family connectors. |
| PLB-04 | First-panel computed-load verification. Make the first selected row have known non-zero connected load per classification. | Build the selected rows and immediately inspect the first created stand-in's panel schedule and the selected board's schedule. | The created stand-in's computed connected load agrees with the source values for classifications with carriers, within the tool's tolerance, and the board's native panel schedule includes the stand-in. Record source, stand-in, and board totals. Connected load—not a pre-diversified value—is the comparison target: compare the stand-in's apparent (connected) columns, not its True Load columns, which carry the diversity (see PLB-15). | Any supported Revit; carrier families present. |
| PLB-05 | Re-run/update idempotence. Complete PLB-02, then change a source DP load and re-run against the same host board and link placement. | Select the same row and build again. | The tagged stand-in is updated in place rather than duplicated; output reports an update, not another created DP. Its name/load reflects the current source read, and its existing carriers are reused rather than added to. Count tagged host stand-ins and `PLB_Load_*` instances before and after. | Any supported Revit; run once first. |
| PLB-06 | Classification with no carrier family. Use a linked DP carrying a load classification for which `families/` holds no `PLB_Load_*` file, alongside classifications that do. | Build the row. | The panel is built with the classifications that have families. The missing one is named in that panel's problems ("load dropped, no carrier family for ...") and its load is left out; nothing is guessed. Adding the family file and re-running updates the panel in place. | Any supported Revit; fixture with an uncovered classification. |
| PLB-07 | Worksets/worksharing. Start from a workshared local with permission to create/use a user workset; repeat with an existing non-default user workset. | At setup choose `OA_Panel Bridge` when it is offered for creation, then build. Repeat using the existing workset. | New stand-in DP and placed carriers are on the chosen workset. If the default workset is absent, it is created before the review grid opens; record that transaction separately. Confirm the normal local save/sync outcome. | Workshared model and suitable permissions required. |
| PLB-08 | Cancellation and invalid selection. Run separate attempts: cancel the setup dialog; cancel the review grid; click **Build Panels** after Select None; choose a host board with no same-level circuited linked DP. | Perform each action without confirming a build. | Setup cancellation writes nothing. Grid cancellation creates no bridge elements or circuits; if `OA_Panel Bridge` did not exist, its earlier creation is an expected setup-stage side effect and must be recorded, not misreported as a bridge element. No selected rows prompts for at least one panel. No matching rows shows the level-scoped no-panels message and creates no bridge elements. | Any supported Revit; baseline plus no-match fixture. |
| PLB-09 | Revit 2024 zero-voltage guard. Use a fixture that causes a newly created electrical circuit to report 0 V (the documented REVIT-180706 family condition). | Build a selected row. | The run stops with the `REVIT-180706` message advising Revit 2024.2+ or type parameters for Voltage/Number of Poles. Capture output and the dialog; do not treat a successful 2024.2+ run as proof this guard executed. | **Revit 2024.0 or 2024.1** and a reproducing family fixture required. |
| PLB-10 | Per-panel failure, rollback, and unintended-element check. Include one row that will fail during copy, distribution-system application, carrier circuiting, feeder circuiting, or connection; retain one valid row as a control. | Build both rows. | The failing row is reported as failed and its transaction rolls back: no stand-in, placed carriers, or circuits remain for that failed row. The valid row may commit independently. Count elements/tags/circuits before and after rather than relying only on the dialog. | Any supported Revit; deliberately failing but safe scratch fixture required. |
| PLB-11 | First-panel mismatch stop. Use a scratch fixture where a carrier family in `families/` has been replaced by one whose load is not driven by `BEC Bridge Load` (for example, a hard-coded load), and place it first in selection order. | Build two or more selected rows. | The first stand-in is committed, reported as created, then the run stops with a computed-load mismatch; later rows are not built. This is not a rollback case—record the retained first panel, its mismatch, and the absence of later selected stand-ins. | Any supported Revit; non-responsive carrier family fixture required. |
| PLB-12 | Undo and save/sync evidence. Perform after a successful multi-row run; use a workshared local for the sync variant. | Use Revit Undo twice (the build group, then the separately committed first/pilot panel; a third time if the workset was created), inspect the model, then rerun if needed and Save (local) or Synchronize with Central (workshared). | Undo removes the committed bridge operation's stand-ins/carriers/circuits as Revit presents it; record the exact result and any workset-creation caveat from PLB-07. The post-run Save or Sync succeeds, or its real failure is recorded with no claim of acceptance. | Local model for Save; workshared local and central access for Sync. |
| PLB-13 | Nothing heavy is copied. Use a linked DP whose terminal devices are face-hosted or under Copy/Monitor (the case that broke v2.0). Note the host's family and type counts first. | Build the row. | The build succeeds; no device from the link is copied. The only new families are `PLB_Load_*` carriers, and no new device types from the link appear in the host. | Any supported Revit; link with face-hosted / monitored devices. |
| PLB-14 | Mixed-classification circuit, first class has no family. Use a linked DP with a circuit whose classifications read like `SOCKETS - NORMAL; SOCKET-1`, where the first has no `PLB_Load_*` file and the second does; also leave one empty circuit on that DP. | Open the review grid, read the row's Status (hover for the full text), then build it. | The empty circuit raises no warning. The mixed circuit is noted as "attributed all N VA to <the class that has a family>" and the built stand-in carries that load: its total matches the source panel instead of being short by that circuit. | Any supported Revit; fixture with a mixed circuit. Needs a full Revit restart after updating `lib/`. |
| PLB-15 | Source diversity in the board's True Load columns. Use a linked DP whose Total Estimated Demand is below its Total Connected (for example DB-1B-T1, about 0.5265), fed from a board whose schedule template has Overall Diversity and True Load R/Y/B/Total columns. Run once with the carrier families as shipped by an earlier version (no `BEC Bridge PF` parameter), then once more. | Build the row, then open the board's native panel schedule. Re-run the same row. | First run: each loaded `PLB_Load_*` family is reloaded once and gains `BEC Bridge PF`; existing circuits and loads are kept. The stand-in's row shows Overall Diversity equal to the source DP's Total Estimated Demand divided by Total Connected, and True Load R/Y/B/Total equal to the source's Load After Diversity per phase (DB-1B-T1: 3.607 / 3.185 / 3.185 / 9.978 kW). The red connected columns and the board's Total Estimated Demand are unchanged from before the run. A source with no diversity (demand equal to connected) shows 1.0 and true load equal to connected. Re-run: no further reload, no duplicates, same values. | Any supported Revit; fixture with diversity below 1. Needs a full Revit restart after updating `lib/`. |

## Acceptance notes

- A warning row (for example, a classification with no carrier family) is advisory;
  an error row is blocked by the review window. Preserve the grid status in
  the evidence instead of assuming every warning is a full-load pass.
- The first created panel is the automated self-check. An update-only rerun
  does not perform that first-created-panel check, so PLB-04 remains required
  for release acceptance.
- PLB-09 through PLB-11 are negative tests, not reasons to introduce runtime
  test hooks or to modify production behavior merely for verification.

## Theme — Field Atlas Blue (pending test, 14.11.2026)

Run after PLB-02 (Light) and again in Dark.

| ID | Case | Expected result |
|---|---|---|
| PLB-T1 | Open **Find DPs** (setup) in Light. | Bainona logo and title show; chamfered buttons with readable text; no clipped labels. |
| PLB-T2 | Open the review grid in Light. | Rows, hover and selection are readable; status text readable; Build Panels button readable. |
| PLB-T3 | Switch the Theme button (Dev panel) to Dark, reopen the tool, repeat PLB-T1 and PLB-T2. | No white boxes, dropdowns or scrollbars; text readable on the dark background. |
| PLB-T4 | In Dark, open the Level and workset dropdowns in setup and select a value. | Dropdown opens and the selected value is applied. |
| PLB-T5 | In Dark, Select None, then Cancel the review grid. | Buttons work; nothing is created (same as PLB-08). |
