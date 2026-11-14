# TEST_CASES — Symbol & Detail Catalog

## Theme — Field Atlas Blue (pending test, 14.11.2026)

Prerequisite: full Revit restart needed (lib/ changed).

- [ ] Light: confirm blue logo, left-aligned title and readable category list/options at the existing window size.
- [ ] Dark: confirm white logo, readable category checkboxes, dropdowns/inputs and Generate/Cancel buttons.
- [ ] Main controls: exercise All/None, category selection, label text style, grouping, auto-create view, columns and all spacing fields.
- [ ] Navigation: use a long category list, verify scrolling and tab focus, then confirm header drag/minimize/close and Cancel/Generate validation.

## Approved audit fixes (pending test, 14.11.2026)

- [ ] LG-c: Reject NaN/infinity in each layout field, columns 0 or 1.5, and row offset 0 or negative with a message; accept whole columns >= 1 and positive row offset. Help describes category/view-dependent placement.
