# Workset Rules -- Test Cases (v1.0.0.0)

Manual and automated verification test plan for **Workset Rules** (`Coordination.panel/Workset Rules.pushbutton`).

---

## Pre-Conditions

1. Revit 2022-2026 (target testing Revit 2025).
2. Workshared Revit project with user worksets enabled (e.g. `Workset1`, `AR-Doors`, `AR-Walls`, `AR-Structural`).
3. Bainona-EG extension loaded.

---

## Test Cases Matrix

| ID | Title | Scenario / Steps | Expected Result | Pass / Fail |
|---|---|---|---|---|
| **TC-01** | Non-workshared Model Gate | Open a non-workshared project (standalone `.rvt`) and click **Workset Rules**. | Tool immediately terminates with a clear message in the pyRevit output window explaining that Workset Rules requires a workshared project. No WPF window opens; no transaction starts. | [ ] |
| **TC-02** | Rule Evaluation: First Match Wins | Configure Rule 1: Category = `Doors`, Target = `AR-Doors`. Configure Rule 2: Category = `Doors`, Family Pattern = `*Double*`, Target = `AR-DoubleDoors`. Run **Preview**. | All doors (including double doors) match Rule 1 and plan to move to `AR-Doors`. Rule 2 count is 0 because Rule 1 won on first match. | [ ] |
| **TC-03** | Wildcard Matching (* and ?) | Configure Rule: Family Pattern = `*Single*`, Type Pattern = `09?? x *`. Run **Preview**. | Elements matching `Single` anywhere in family name and matching pattern `09` followed by two characters and `x` in type name are captured. Non-matching items are skipped. | [ ] |
| **TC-04** | Arabic Character Support | In a model with Arabic worksets and families (e.g. Workset `أعمال معمارية`, Family `باب خشبي`), configure rules targeting them. Run **Preview** and **Apply**. | Arabic strings display properly with no Unicode/encoding crashes. Matching elements reassign to the Arabic workset successfully. | [ ] |
| **TC-05** | Empty Filters Match Any | Configure a rule with empty category, empty family/type pattern, empty levels, and empty parameter filter, targeting `Target-All`. Run **Preview**. | All model elements with a writable workset parameter in scope match and are planned to reassign to `Target-All`. | [ ] |
| **TC-06** | Unchanged Elements Excluded | Run **Preview** on a model where 50 elements match a rule targeting `AR-Walls`, but 30 of them are already on `AR-Walls`. | Only the 20 elements whose current workset is not `AR-Walls` appear in the preview grid and execution plan. | [ ] |
| **TC-07** | Parameter Condition Filter | Configure Rule: Parameter = `Comments` `contains` `Phase-A`, Target = `AR-PhaseA`. Run **Preview**. | Only elements with `Comments` containing `Phase-A` match. Elements with empty or different comments do not match. | [ ] |
| **TC-08** | Grouped Element Skip | Place a Model Group containing model elements (e.g. a group of desks/doors). Configure a rule matching those elements. Click **Apply**. | Elements inside the Model Group (`GroupId != InvalidElementId`) are safely skipped. The pyRevit execution report lists them under "Skipped Elements" with reason: `Element is in a Model Group (GroupId: ...)`. Group is not corrupted. | [ ] |
| **TC-09** | Owned by Other User Skip | In a multi-user central model, borrow an element using User B. As User A, run Workset Rules matching that element. Click **Apply**. | Element has `CheckoutStatus == OwnedByOtherUser`. Workset Rules skips it without throwing; the pyRevit report lists it under "Skipped Elements" with reason: `Owned by another user`. | [ ] |
| **TC-10** | Host-Controlled Element (Read-Only) | Model a hosted door or window whose workset is controlled by its host wall. Configure a rule matching doors. Click **Apply**. | In Revit, hosted elements with read-only partition parameters are detected (`param.IsReadOnly == True`). The element is skipped and reported with reason: `Workset parameter is read-only (e.g. host controlled)`. | [ ] |
| **TC-11** | Create Missing Target Workset | Type a target workset name that does NOT exist in the model (e.g. `AR-Finishes-New`). Tick **Create missing target workset**. Click **Apply**. | In its own transaction, `Workset.Create` creates `AR-Finishes-New`. Then elements are successfully reassigned to the new workset. | [ ] |
| **TC-12** | Missing Workset Not Ticked | Specify a non-existent target workset name without ticking **Create missing target workset**. Click **Apply**. | Tool does NOT create any workset. Elements targeting the missing workset are skipped and reported with reason: `Target workset does not exist`. | [ ] |
| **TC-13** | Chunked Transactions (500 per tx) | Run rules on a large model (> 1,200 elements to reassign). Click **Apply**. | Elements are processed and committed in 500-element chunks inside one `TransactionGroup("Workset Rules")`. All writes complete cleanly. | [ ] |
| **TC-14** | Full Undo Rollback | Immediately after **Apply** completes and closes, press **Ctrl+Z** (Undo). | The entire batch of reassigned elements reverts to their previous worksets in one single Undo step (`Workset Rules`), confirming proper TransactionGroup assimilation. | [ ] |
| **TC-15** | Rule Set JSON v1 Persistence | Add several rules, type `Standard Architectural` in Rule Set name, click **Save**. Delete a rule. Re-select `Standard Architectural`. Click **Export** to JSON and **Import** on another project. | Rules are saved to `%APPDATA%\Bainona\workset_rules\Standard Architectural.json`. Loading restores the exact rules. Export/Import transfers the rules seamlessly. | [ ] |
| **TC-16** | Preview Invalidation Gate | Open window, run Preview (Apply button becomes enabled). Edit a rule's family pattern or toggle an active checkbox. | Apply button immediately disables. Status says "Rules modified. Click 'Preview' to evaluate the reassignment plan." Preview must be re-run before Apply can be clicked. | [ ] |
