# Phase Balancer (archived)

Archived on 2026-11-16. The button is off the ribbon; the code is kept here, unchanged,
in case it is ever needed. This folder is outside `Bainona-EG.extension`, so pyRevit does
not load it and `dev-scripts/validate.py` does not scan it.

## What it was

**Panel Phase Balancer**, version 1.0.0.0, `pending test`. It rebalanced the 1-pole circuits
of a panel across phases A/B/C to bring the phase unbalance under the ECP 203 / IEC threshold
(default 10%). Circuits were moved with `PanelScheduleView.MoveSlotTo`, guarded by
`CanMoveSlotTo`, followed by a read-back check and a rollback if the result did not match.

## Why it was removed

- It was never run in Revit.
- It did not come from a request. It was idea 5 in the Antigravity brainstorm file
  `gemini-ideas-b4.md`, built and merged during the Nov 2026 button audit.
- Omar does not circuit branch panels in Revit, so there is nothing for it to balance.
- **Never run it on Panel Load Bridge stand-in panels.** Those copy the source panel's phase
  split on purpose, and balancing them would break that.

## What is in this folder

| Path | What it is |
|---|---|
| `Panel Phase Balancer/script.py` | Entry point: opens the window, then does the Revit work after `ShowDialog()` returns |
| `Panel Phase Balancer/pb_window.py` | WPF window code (no Revit writes) |
| `Panel Phase Balancer/pb_balance.py` | Pure-Python balancing algorithm (GLF-MMR minimal-move) and unbalance formula |
| `Panel Phase Balancer/PhaseBalancerUI.xaml` | Window layout |
| `Panel Phase Balancer/bundle.yaml` | Button title, tooltip and version |
| `Panel Phase Balancer/icon.png`, `icon.dark.png` | Ribbon icons |
| `Panel Phase Balancer/TEST_CASES.md` | Manual test cases for Revit |
| `test_phase_balancer.py` | Offline test of `pb_balance.py` (23 checks). Run: `python archive/phase-balancer/test_phase_balancer.py`. Not part of `run_checks.py` |

It still depends on shared modules that stay in the extension: `lib/bainona/ids.py`,
`transactions.py`, `errors.py` and `electrical.py` (`phase_loads`, `get_branch_circuits`,
`to_va`, `get_max_slots`).

## History

Added in commit `f534a30` (PR #158). Full history of the moved files:
`git log --follow -- "archive/phase-balancer/Panel Phase Balancer/script.py"`.

## How to restore

1. Move the folder back and add the suffix:
   `git mv "archive/phase-balancer/Panel Phase Balancer" "Bainona-EG.extension/Bainona.tab/Electrical.panel/col1.stack/Panel Phase Balancer.pushbutton"`
2. Re-add `- Panel Phase Balancer` to `layout:` in
   `Bainona-EG.extension/Bainona.tab/Electrical.panel/col1.stack/bundle.yaml`.
3. Move `test_phase_balancer.py` back to `dev-scripts/`, point its `BUNDLE` at the restored
   folder (the old path under `Electrical.panel/col1.stack/`), and re-add it to `CHECKS` in
   `dev-scripts/run_checks.py`.
4. In `dev-scripts/test_panel_prefs.py` restore the Electrical buttons expectation to
   `['Panel Load Bridge', 'Phase Balancer']`.
5. Restore the Panel Phase Balancer lines in `CLAUDE.md` (repo-layout tree) and `docs/tool-status.md`
   and add a changelog entry.
6. Do a full Revit restart, then test on a copy of a model using `TEST_CASES.md`.
