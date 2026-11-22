# Merge & Purge Styles — Revit acceptance

Version = 1.0.0.0. **Pending test.** Offline tests and WPF renders are not live
Revit verification. Test on a disposable project copy, without save/sync.

Restart Revit fully for the new shared library, then reload the extension.
The new col2 stack will not appear with a single existing child. Acceptance via
the ribbon requires the separate Model Cleanup branch to have been merged; do
not add a dummy button to this branch. Record Revit/pyRevit versions and loaded
script path from the output. Run the same checks in light and dark themes.

| ID | Setup / steps | Expected evidence |
|---|---|---|
| MP-T01 | Duplicate a text type A/B. Place at least three TextNotes with A in two views. Keep a tag/label family as a control. Stage A to B. First click Apply merges; second click the red Delete 1 styles. | First click writes nothing. All three TextNotes use B; A is gone; tags/labels unchanged. Output source/target IDs, moved=3, Merged. Window reopens with status. |
| MP-T02 | Duplicate linear dimension types and place dimensions with A. Add an angular dimension type. | Only same-StyleType targets appear. All A Dimensions become B. Angular type is never a target for linear A. |
| MP-T03 | Place two FilledRegions of A in different views. Stage A to B. | Both retain their regions and use B; A is deleted. Borders/regions remain present. |
| MP-T04 | Create line styles A/B; draw detail lines using A in **two views**, plus a model line with A. Stage A to B. | Usage includes all three curves; every LineStyle becomes B; A's subcategory is deleted. No curves disappear. Built-in Thin Lines cannot be a source or purge tick, but may be a target. |
| MP-T05 | Create two line patterns A/B. Assign A to category and subcategory Projection/Cut slots. Also assign A in a view/filter override. Stage A to B. | Inline warning explicitly says overrides and family-internal uses are not scanned and unscanned line-pattern uses fall back to Solid. Counts represent only category slots. All scanned A slots become B; unrelated slots unchanged. Visually review the unscanned override outcome. |
| MP-T06 | Create Drafting fill patterns A/B and a Model pattern C. Use A in a FilledRegionType's foreground/background and a Material's four surface/cut slots. Stage A to B. | Six reference slots move. C is unavailable as a Drafting replacement. Built-in Solid fill is never a source or purge candidate. Warning covers unscanned view/filter overrides. |
| MP-T07 | Make two unused custom types and one used type. Enable Unused in scan and tick one custom type. Click Delete unused (ticked), then the red confirmation. | Only ticked style is deleted, with Deleted result. Unticked and used styles survive. Built-ins have disabled purge ticks. First click alone changes nothing. |
| MP-T08 | In a workshared test copy, another user owns one A user or the source style. Stage that source plus a separate editable source. | Owned source reports not applied with IDs; all its users remain A. Editable source succeeds. No source is partially merged. Repeat with an ownership/central edit conflict to exercise API rejection. |
| MP-T09 | Include a grouped or otherwise noneditable user and a separate editable source. Alternatively provoke a Revit commit failure and cancel its failure dialog. | Entire failed source rolls back; result never says Merged for rolled-back work. Independent source proceeds. If Commit returns Pending, batch stops with remaining rows Not run and never refreshes or opens another window. |
| MP-T10 | After each successful merge/purge, close the window and issue **Undo once**. | Deleted styles and every reassigned user return to the pre-action state. Redo restores the completed action. No save/sync occurs automatically. |
| MP-T11 | Stage A to B, then try B to C, B to A, A to itself, or purge a staged target. Search/filter across kinds and inspect the complete plan. Remove a staged row; change a choice after arming confirmation. | Chains/cycles/self merges and purge/merge conflicts cannot be staged. Hidden rows remain visible in the plan. Any plan/filter edit disarms the second click. Esc/Close exits without applying. |
| MP-T12 | Use Arabic style names, numeric codes with leading zeros, repeated names with copy/(2)/1 suffixes, plus distinct names with identical definitions. Test at minimum window size in both themes. | Correct candidate grouping; codes retain leading zeros. No clipped controls. Row combo/tick bindings work in IronPython; wheel scrolls without silently changing targets. |
| MP-T13 | Use a source with additional dependent content not covered by the scan. | If Document.Delete returns any unexpected dependent IDs, source deletion and all its reassignments roll back. Inspect that no dependent content is lost. Record any Revit-specific style-internal IDs that cause a conservative rejection. |

Record actual before/after IDs/counts, output table, screenshots for warnings,
one-Undo evidence, and any unresolved Revit behavior. Do not mark this tool tested
or change its version until acceptance is confirmed.
