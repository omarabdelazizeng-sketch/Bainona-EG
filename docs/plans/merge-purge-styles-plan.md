# Merge & Purge Styles v1

**Status:** 1.0.0.0, pending Revit acceptance. Implementation stays on
`feature/merge-purge-styles-v1`; no commit or branch change is part of this task.

## Scope and UI

Six kinds: TextNoteType, DimensionType (same StyleType), FilledRegionType,
OST_Lines Projection styles, LinePatternElement, FillPatternElement (same
Drafting/Model target). Modal Field Atlas Blue window: kind/search/duplicate and
unused filters; per-row replacement; explicit purge ticks; complete staged plan;
inline two-click confirmation. Groups suggest candidates; no automatic merge.
Normalised names or exact definition tuples connect duplicate groups. Missing
definition data disables signature matching. Failed usage scans disable that kind.

## Action and deletion contract

After ShowDialog returns, one TransactionGroup per action and one Transaction per
source. Re-resolve definitions, recount users, check ownership, move users,
regenerate, recount source, then delete only if zero. Check every moved slot before
and after deletion. Reject unexpected IDs returned by Document.Delete, rolling
back the complete source. One failed source does not block other sources. Commit
and assimilation use the shared checked helpers with explicit names. Pending
stops all API activity, including rollback/refresh/reopen; its outcome is unresolved.
Normal completion reopens the window with status and prints a per-source table.
One Undo reverses each completed action; no automatic save or synchronization.

| Kind | Scanned/moved users | Source protection |
|---|---|---|
| Text | Every project TextNote.ChangeTypeId | Built-in IDs |
| Dimension | Every project Dimension.ChangeTypeId | Built-in IDs; same StyleType |
| Filled region | Every project FilledRegion.ChangeTypeId | Built-in IDs |
| Line style | Every CurveElement.LineStyle, detail and model, every view | Negative category/style IDs and bracketed built-ins; delete subcategory only |
| Line pattern | Recursive Categories/SubCategories, Projection and Cut slots | Built-in IDs; Solid is a synthetic target |
| Fill pattern | Region foreground/background plus Material surface/cut foreground/background slots | Solid fill and negative IDs; same target |

The Renamer's OfClass collection patterns are reused. Its private rename scanners
transform names, omit unchanged rows and suppress errors, so they are unsuitable
for destructive usage counts and remain untouched. Counts for patterns mean
reference slots. They do **not** prove the pattern is globally unused.
View/filter overrides and line-pattern family-internal uses are not scanned;
unscanned line-pattern uses fall back to Solid on deletion. The warning is inline
for staged pattern merges and purges. Cached worksharing ownership is only a
precheck; Revit edit/commit failures still roll back that source.

## Delivery and acceptance

Pure/controller tests: `dev-scripts/test_merge_purge.py`, registered in
`run_checks.py`. Real WPF light/dark renders are under
`docs/mockups/merge-purge-styles/renders/`; these do not prove IronPython binding
or live Revit semantics. Execute the button's `TEST_CASES.md` on a disposable
project copy, including two-view detail lines, pattern warnings, ownership,
partial failure and Undo. See [API inventory](merge-purge-styles-api.md).

Placement: Template.panel/col2.stack; layout lists Merge & Purge Styles then
Model Cleanup. A one-child stack renders nothing until the separate Model Cleanup
branch is merged. No Template.panel bundle is added. Initial shared-module load
requires a full Revit restart before acceptance.

## Later

Material merging/purging; general Object Styles; view/filter override scan and
replacement; family-internal styles. Material **pattern slots** are included in
v1; materials themselves are not merge/purge sources.
