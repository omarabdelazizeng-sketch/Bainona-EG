# TEST_CASES — Level Elevation

## Theme — Field Atlas Blue (pending test, 14.11.2026)

Prerequisite: full Revit restart needed (lib/ changed).

- [ ] Light: confirm blue logo, left-aligned title and readable separator/unit/decimals controls at the existing window size.
- [ ] Dark: confirm white logo, readable add/remove radio states, inputs, hint and Apply/Cancel buttons.
- [ ] Main controls: switch Add/Remove, edit the separator, choose mm/cm/m and decimals; check that the existing options and validation are unchanged.
- [ ] Navigation: tab through radios and fields; verify header drag/minimize/close and Apply/Cancel without clipping.

## Approved audit fixes (pending test, 14.11.2026)

- [ ] RN-h: Apply rejects decimals -1, 7 and fractional/text input with a 0..6 message; 0 and 6 are accepted.
