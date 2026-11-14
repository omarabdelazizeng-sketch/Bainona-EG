# TEST_CASES — Annotation Legend

## Theme — Field Atlas Blue (pending test, 14.11.2026)

Prerequisite: full Revit restart needed (lib/ changed).

- [ ] Light: confirm blue logo and left-aligned title; scroll through all sections and verify labels, fields and Generate/Cancel remain readable.
- [ ] Dark: confirm white logo, themed dropdowns/inputs, checkbox states and readable spacing/layout fields.
- [ ] Main controls: toggle included style categories, 2D/3D labels, bold headers, used-only and title/date; choose label types and edit spacing/columns.
- [ ] Navigation: tab through settings, scroll to the final options and exercise header drag/minimize/close plus Cancel/Generate validation.

## Approved audit fixes (pending test, 14.11.2026)

- [ ] LG-a: The 3D type picker follows the 3D checkbox, including restored settings; How-To states that project Legends/Drafting views do not support 3D model text.
- [ ] AL-1 (3D model text disabled in project context):
  - Setup: Open Annotation Legend dialog.
  - Steps: Check the "3D text (family-only)" checkbox control.
  - Verify: Checkbox is disabled with tooltip explaining NewModelText is family-only. The execution path rejects `mode_3d` with an informative message and only places 2D text notes.
  - Reproduction of old bug: Selecting 3D model text in project context called `doc.Create.NewModelText()` which threw because `NewModelText` is only valid on `FamilyItemFactory`.
- [ ] AL-2 (LineStyle assignment failure & row atomicity):
  - Setup: Include dimension styles or line styles where one subcategory or dimension generation throws an exception.
  - Steps: Run Annotation Legend.
  - Verify: A failed LineStyle assignment causes the row to fail rather than being swallowed into a mismatched style label. Each row is wrapped in a SubTransaction, so helper lines for a failed dimension row are rolled back rather than orphaned.
  - Reproduction of old bug: Previously, LineStyle exceptions were swallowed (`except: pass`), and failed dimension creation left behind helper tick lines.
- [ ] AL-3 (Bold headers option):
  - Setup: Run Annotation Legend with Title header enabled.
  - Steps: Toggle "Bold headers" checkbox on and off across two runs.
  - Verify: When "Bold headers" is ticked, the title label "ANNOTATION LEGEND (date)" is formatted bold. When unticked, it is formatted regular text.
  - Reproduction of old bug: Previously, the title was hardcoded to `bold=True` regardless of the user's checkbox setting.
