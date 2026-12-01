# Align Viewports — Manual Test Cases
Tool version under test: 1.0.0.0

Run after deploying to `main` and **pyRevit → Reload** (or full Revit restart).
Aligns plan/RCP/area/structural plan viewports across sheets so the SAME MODEL POINT
sits at the SAME SHEET POSITION as on a reference sheet (our own take on DiRoots ViewAligner
"align by model coordinates"). Viewport moves only; single undo transaction.

---

## Core Alignment Scenarios

### TC-1: Three level plans on three sheets (identity & translation)
- **Setup:** Three sheets:
  - `A101`: Level 1 Floor Plan (1:100, reference).
  - `A102`: Level 2 Floor Plan (1:100, identical crop extents).
  - `A103`: Level 3 Floor Plan (1:100, crop extents shifted by 5 m in model space).
- **Execution:** Select `A101` as Reference Sheet. Leave crop option as "None".
- **Expectation:**
  - `A102` shows Move ~ 0.0 mm (or exact alignment delta) with status "Ready".
  - `A103` shows Move corresponding to the 5 m shift scaled to 1:100 (50.0 mm on sheet).
  - Click Align. Both target viewports move so that model grid intersection `A-1` sits at the exact same physical coordinates on sheets `A102` and `A103` as on `A101`.
  - Output report table confirms `Moved (mm)` and `Result: Aligned`.

### TC-2: Scope box copy
- **Setup:** Reference view on `A101` has a Scope Box assigned (`VIEWER_VOLUME_OF_INTEREST_CROP`). Target sheets `A102` and `A103` have no scope box.
- **Execution:** Select `A101` as Reference Sheet. The window auto-detects the scope box and enables "Copy reference crop first: Scope box". Select this option and click Align.
- **Expectation:**
  - Target views are assigned the reference view's Scope Box parameter.
  - Document regenerates.
  - Viewports are moved to match model coordinates.
  - Report table shows `Crop Action: Scope box assigned` and `Result: Aligned`.

### TC-3: Crop region shape copy
- **Setup:** Reference view on `A101` has a custom rectangular crop region. Target views have default / uncropped boundaries.
- **Execution:** Select `A101`. Choose "Copy reference crop first: Crop region shape". Click Align.
- **Expectation:**
  - Target views have `CropBoxActive = True` and receive the transformed reference crop box (X/Y extents match reference while Z view depth / level elevation is preserved).
  - Document regenerates and target viewports align.
  - Report table shows `Crop Action: Crop box copied`.

---

## Guardrails & Eligibility Skips

### TC-4: Rotated view skipped ("rotated differently")
- **Setup:** Target sheet `A104` hosts a floor plan whose `RightDirection` is rotated (e.g. 90° or different True North orientation).
- **Expectation:**
  - In the preview grid, `A104` displays `Move (mm): —` and `Preview Status: rotated differently`.
  - Row is unticked (`IsSelected = False`) by default.
  - If user filters by "Only sheets with an eligible viewport", `A104` is hidden.
  - If unticked, it is not touched during alignment.

### TC-5: Different view scale skipped ("scale differs")
- **Setup:** Target sheet `A105` hosts a plan view with Scale 1:50 (reference view is 1:100).
- **Expectation:**
  - In the preview grid, `A105` displays `Scale: 1:50`, `Move (mm): —`, and `Preview Status: scale differs`.
  - Row is unticked by default.
  - Not moved during alignment.

### TC-6: View template locks respected
- **Setup:** Target view on `A106` is governed by a View Template where Scope Box / Crop Region is locked (read-only).
- **Execution:** Select crop copy option "Scope box" or "Crop region shape". Click Align.
- **Expectation:**
  - Tool detects `IsReadOnly` on the target view parameter.
  - Crop copy is skipped without throwing an exception.
  - Viewport still moves to align with the reference model point.
  - Report table logs `Crop Action: Skipped (locked by template)` and `Result: Aligned`.

---

## Optional Features & Verification

### TC-7: Also match title position
- **Execution:** Tick "Also match title position" checkbox and click Align.
- **Expectation:**
  - Each target viewport receives the reference viewport's `LabelOffset` and `LabelLineLength`.
  - Horizontal compensation keeps title centrelines consistent across views with different name lengths.
  - Report table lists `Title matched`.

### TC-8: Read-back deviation verification
- **Expectation:**
  - After `target_vp.SetBoxCenter(new_center)`, the tool reads back `target_vp.GetBoxCenter()`.
  - If deviation between set and read-back position exceeds 0.1 mm, the output report table highlights `Aligned (deviation X.XX mm > 0.1 mm)`.
  - Normal alignments report clean `Aligned`.

### TC-9: Single undo transaction
- **Execution:** After aligning viewports across multiple sheets, press `Ctrl+Z` in Revit.
- **Expectation:**
  - Undo stack entry reads "Align Viewports".
  - All viewport positions, crop box modifications, and title offsets across all target sheets revert in a single undo step.

---

## Theme & UI Verification

- **TC-10 Light Theme:** Open window in Light theme; verify header logo, Oxanium/IBM Plex fonts, chamfered buttons, DataGrid selection checkboxes, and no clipped labels.
- **TC-11 Dark Theme:** Set Revit / Bainona theme to Dark; reopen window; verify all text, dropdowns, and borders switch to Dark tokens with zero white boxes.
- **TC-12 Inline Messages:** Attempting to click Align when no eligible targets are selected surfaces an inline error message in the footer bar; no modal popups appear.

## Added in review (exact alignment)

| ID | Steps | Expected |
|---|---|---|
| AV-X1 | Target view with its crop region OFF, or an annotation crop with uneven offsets. Align it to a reference sheet. | A grid intersection visible in both views sits at exactly the same sheet position (check with a detail line on both sheets). The report row has no "approximate" note on Revit 2022+. |
| AV-X2 | Compare the preview distance with the report. | The preview uses the crop-centre estimate; the report shows the real move. A difference is expected when the crop is off or the annotation crop is uneven. |
