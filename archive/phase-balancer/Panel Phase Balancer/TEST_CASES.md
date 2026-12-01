# Test Cases — Panel Phase Balancer

Version: 1.0.0.0 (`pending test`)  
Date: 14.11.2026  
Tool: `Bainona.tab/Electrical.panel/col1.stack/Panel Phase Balancer.pushbutton`  
Author: Omar Abdelaziz

---

## Overview

The **Panel Phase Balancer** reassigns 1-pole branch circuits across phases A, B, and C to achieve the Egyptian Code of Practice (ECP 203) / IEC unbalance threshold ($\le 10.0\%$) without altering downstream circuit contents or device assignments.

Circuit phasing in Revit is determined exclusively by the slot position in the panel schedule (`PanelScheduleView`). Moves are executed using `PanelScheduleView.MoveSlotTo`, guarded by `CanMoveSlotTo`, routed through verified empty slots or spaces. The tool **never alters panel slot counts** or template parameters (`RBS_ELEC_PANEL_MAX_1POLE_BREAKERS`).

---

## Test Scenarios

### TC-PB-01: Panel Already Balanced ($\text{Unbalance} \le 10\%$)
* **Objective:** Verify that an already balanced panel requires zero moves and cannot be re-applied.
* **Pre-conditions:** A 3-phase branch panel with Phase A = 10,000 VA, Phase B = 10,200 VA, Phase C = 9,800 VA ($\text{Unbalance} \approx 1.96\%$).
* **Execution:**
  1. Open Phase Balancer.
  2. Select the panel in the dropdown.
* **Expected Result:**
  * ComboBox shows badge: `1.96% [Balanced]`.
  * Status text: `"Panel is already balanced (2.0% <= 10.0% target). No moves needed."`
  * Preview DataGrid displays 0 proposed moves.
  * `Apply Phase Balance` button is disabled (`IsEnabled = False`).
  * 0 transactions opened.

---

### TC-PB-02: Unbalanced Panel with 1-Move Solution
* **Objective:** Verify that minimal-move refinement selects a single direct move when it satisfies the threshold.
* **Pre-conditions:** A 3-phase branch panel with Phase A = 12,000 VA (two 3,000 VA circuits), Phase B = 6,000 VA, Phase C = 3,000 VA ($\text{Unbalance} = 71.4\%$). Empty slot 5 exists on Phase C.
* **Execution:**
  1. Select the panel with target unbalance set to 10.0%.
  2. Review proposed moves.
  3. Click `Apply Phase Balance`.
* **Expected Result:**
  * Stage 1 single-move engine identifies that moving one 3,000 VA circuit from Phase A to empty slot 5 on Phase C reduces loads to A = 9,000 VA, B = 6,000 VA, C = 6,000 VA ($\text{Unbalance} = 28.6\%$), or brings it under target if delta allows.
  * Preview grid shows 1 move: `Relocate` to slot 5.
  * Physical move executed via `MoveSlotTo`.
  * Output window prints before/after summary table showing 1 move done, 0 skipped.

---

### TC-PB-03: Full Panel (Zero Empty Slots) with Needed Moves
* **Objective:** Verify that the tool never modifies panel slot capacity (`RBS_ELEC_PANEL_MAX_1POLE_BREAKERS`) and safely skips moves that lack a free slot to pass through.
* **Pre-conditions:** A 3-phase branch panel with all slots 100% occupied (0 empty slots, 0 spaces). Phase A is heavily loaded (60% unbalance).
* **Execution:**
  1. Select the full panel in the dialog.
  2. Review the preview grid and status bar.
* **Expected Result:**
  * Algorithm computes needed phase transfers, but physical move sequencer detects 0 empty slots available for direct moves or buffer swaps.
  * Moves are marked `Skipped` with reason: `"panel has no free slot -- add a space/spare to balance further"`.
  * Status text displays: `"Cannot balance: panel has no free slot -- add a space/spare to balance further"`.
  * `Apply Phase Balance` button is disabled.
  * No Revit writes or parameter changes to `RBS_ELEC_PANEL_MAX_1POLE_BREAKERS`.

---

### TC-PB-04: Panel with 3-Pole and 2-Pole Circuits
* **Objective:** Verify that multi-pole circuits are locked in place and treated as immutable base loads.
* **Pre-conditions:** A panel feeding one 3-pole RTU (15,000 VA), one 2-pole water heater (6,000 VA), and eight 1-pole lighting circuits (2,000 VA each).
* **Execution:**
  1. Select the panel and inspect the preview moves.
* **Expected Result:**
  * 3-pole load is divided equally (5,000 VA per phase).
  * 2-pole load is divided equally across its connected phases (3,000 VA each).
  * Neither the 3-pole nor the 2-pole circuit ever appears in the proposed moves grid.
  * Only 1-pole lighting circuits are proposed for relocation.

---

### TC-PB-05: User-Locked Slots (`IsSlotLocked == True`)
* **Objective:** Verify that circuits locked by the user in the panel schedule are never moved.
* **Pre-conditions:** A panel with 1-pole circuits where two circuits on Phase A are locked (`psv.IsSlotLocked(r, c) == True`).
* **Execution:**
  1. Open the tool and calculate balancing moves.
* **Expected Result:**
  * Locked slots are excluded from `is_movable`.
  * Their loads remain in the immutable base load of Phase A.
  * Neither locked circuit appears in the proposed moves table.

---

### TC-PB-06: Panel with Spares and Spaces
* **Objective:** Verify that space slots are cleared (`RemoveSpace`) before moving circuits into them, while spare breakers are kept intact.
* **Pre-conditions:** A panel containing one spare breaker (2,000 VA apparent load) and two empty space placeholders (0 VA).
* **Execution:**
  1. Select the panel and apply balancing moves.
* **Expected Result:**
  * The spare circuit remains in its assigned slot and is not moved.
  * When an empty space is targeted for a relocated circuit, `psv.RemoveSpace(row, col)` is called prior to `MoveSlotTo`.
  * Revit completes the move without throwing `BuiltInFailures.ElectricalFailures.CircuitsOverlapAndDeleteSpareSpace`.

---

### TC-PB-07: Single-Phase Panels and Switchboards
* **Objective:** Verify that unsupported equipment is listed greyed out with explicit explanation.
* **Pre-conditions:** Model contains a 1-phase 230V lighting board and a main switchboard (`PanelScheduleType.Switchboard`).
* **Execution:**
  1. Open Phase Balancer and inspect the panel dropdown.
* **Expected Result:**
  * The single-phase panel is visible but greyed/disabled (`IsEnabled = False`) with tag `[Single-phase panel]`.
  * The switchboard is visible but greyed/disabled with tag `[Switchboard (not supported)]`.
  * Selecting either item clears the preview grid and leaves the `Apply` button disabled.

---

### TC-PB-08: Read-Back Verification Mismatch & Automatic Rollback
* **Objective:** Verify that if Revit electrical calculation yields an unbalance worse than or substantially different from the preview, the transaction is rolled back.
* **Pre-conditions:** A test harness simulating an unexpected load shift post-move (or unbalance worsening).
* **Execution:**
  1. Trigger balancing with simulated post-move deviation.
* **Expected Result:**
  * Read-back check detects `verified_unbalance > initial_unbalance` or `abs(verified_unbalance - projected_unbalance) > 1.5%`.
  * `safe_rollback(tx)` is executed.
  * Model remains unchanged.
  * An error message is displayed to the user explaining the rollback.

---

## Unit Test Automation

The pure algorithm tests covering TC-PB-01 through TC-PB-06 are automated in:
`dev-scripts/test_phase_balancer.py`

Run offline via:
```bash
python dev-scripts/run_checks.py
```
All 23 test assertions pass without requiring Revit.
