# Sheet Studio acceptance

## W1–W4 — Excel Round Trip, Formats, Issue Register, Schedules → Excel (pending test)

Restart Revit completely to load updated modules. Test in a disposable project.
Record Revit build, sheet count, format choices, export results, and screenshots.
All live cases in this section remain **not run** by the implementer.

| ID | Steps and expected result |
|---|---|
| W1 — Sheets Excel Round Trip | On Sheets tab, filter sheets and show custom parameter columns. Click "Export Excel": SaveFileDialog prompts with default `<model> Sheets <yyyy-MM-dd>.xlsx`. Only visible (filtered) rows and displayed parameter columns are exported. Themed completion dialog offers to open the workbook. Open workbook in Excel and edit writable parameter values (e.g. Sheet Name, comments). Save workbook. Return to Sheet Studio and click "Import Excel": OpenFileDialog opens. Select modified workbook: edits are staged with cell tint and count updated; validation runs; Apply/Clear buttons appear. Edits are NOT directly applied to the model. A themed summary dialog reports staged count and lists any problems. If attempting to import a workbook from another model, a blocking dialog reports model mismatch. |
| W2 — Formats & Options | On Export tab, enable DGN, DWF, Images, NWC, IFC checkboxes. Verify compact option block appears for each: DGN setup combo (from list_setups) and xrefs; DWF image quality; Images format (PNG/JPG/TIFF) and resolution (150/300/600 DPI); NWC links and coordinates (disabled with explanation tooltip if exporter is not installed); IFC version (IFC4 / IFC2x3 CV2) and base quantities. Format suitability: 3D views accept NWC/IFC; sheets and 2D views show status "Not supported for this format" and stay unticked without failing other rows. Default folders: DGN `01 CAD`, DWF `03 DWF`, Images `04 Images`, NWC `05 Models`, IFC `05 Models`. Verify options persist across profile save and reload. |
| W3 — Schedules to Excel | On Export tab, check "Schedules → Excel". Switch to Views source: schedules (ViewSchedule, excluding revision/panel schedules and templates) appear in the source picker and grid. On Sheets source, verify "schedules placed on ticked sheets" option appears; ticking it collects schedules placed on selected sheets. Export executes: one workbook `<model> Schedules <yyyy-MM-dd>.xlsx` (one worksheet per schedule) is written into `06 Schedules` using `read_schedule` and `write_schedules_workbook` in the post-dialog export phase. Progress window displays one job; result row shows Exported or Failed. |
| W4 — Issue Register | On Export tab, check "Record this export as an issue". Choose or type Purpose (Tender, Construction, Information, Coordination, For approval) and enter Issued to. Issue folder preview updates live under issue root (`<yyyy-MM-dd> <Purpose> (<issue_id>)`). Export runs: files land in the issue subfolder; `record_issue` writes immutable manifest under `_register/issues/<issue_id>.json`; `regenerate_register` creates or updates `Issue Register.xlsx` with Files and Members sheets (only exported files counted as issued; members = ticked sheets with number/name/collection/revision). Result strip reports `Issue <id> recorded`. If `Issue Register.xlsx` is open in Excel, amber banner notes `Issue Register.xlsx is open in Excel — it will update on the next issue` and `pending_state` is preserved. |

## E — Export P2b (pending test)

Restart Revit completely for new shared `lib/bainona/` modules. Use a disposable
project and a new scratch issue folder. The existing runner's prior Revit 2025
verification does not establish acceptance of these new handlers. Record Revit
build, source count, format count, exported files, timing and screenshots. All
live cases in this section remain **not run** by the implementer.

| ID | Steps and expected result |
|---|---|
| E-X1 — Shared scope and pending edits | On Sheets choose a set, group, revision, title block and search. Switch to Export: same filter state and count. Change filters there and return: Sheets agrees. Tick two visible sheets and one hidden sheet: Export uses the two visible ticks; clear visible ticks and it uses all visible sources. Header names the scope and file count. Stage a sheet edit: amber bar shows the count, Apply/Clear stay hidden in the footer, clicking Export only draws attention to the bar. Apply edits first closes and applies before reopening; Discard restores source values. No export occurs within ShowDialog. |
| E-X2 — Formats and unavailable features | Enable PDF and DWG separately and together: source × format rows and Export count update. Uncheck both: empty state and disabled Export. DGN, DWF, Images, NWC, IFC, Schedules → Excel, Issue Register and Folder Tree are disabled; hover each disabled control to read Arrives in a later phase. |
| E-X3 — Queue and names | Inspect tick, number/name, format, filename, relative folder, paper, orientation and status. Double-click File Name and type a replacement, including the first typed character; Enter commits, Esc cancels. Reset name from the row context menu restores token naming. Switch tabs, Apply/reopen and return: override remains keyed by UniqueId and format even with duplicate sheet numbers. Make two sources produce the same destination: both rows turn red, planner sentence appears in tooltip, footer explains the clash and Export disables. Resolve the clash and export: primary states and DWG companion counts agree with files on disk; failed/skipped reasons remain available. |
| E-X4 — Path and Unicode preflight | Use Arabic and mixed-language names and verify readable preview and real filenames. Use a long issue root so PDF and DWG paths exceed planner limits; rows explain Too long and Export is blocked before any files are made. Check reserved/forbidden Windows characters are sanitized, and that PDF uses 02 PDF and DWG uses 01 CAD with subfolders on, root with subfolders off. Repeat collision test under all three existing-file policies. |
| E-X5 — Printable views | First toggle to Views loads once and shows printable non-template views, excluding sheets and schedules. Search, tick one printable plan and one 3D view, then export PDF and DWG. Test placed and unplaced views with View Name, View Type and Sheet Number tokens; a placed view resolves its sheet and an unplaced view gives an empty sheet token. Return to Sheets without losing filters/ticks. Opening/toggling/loading changes no model values. |
| E-X6 — Tokens and output | Remove/add/reorder available naming tokens and change separator: filename and first-row sample update. Test Current Revision, Revision Date, Project Number/Name, a loaded identity-specific sheet parameter and yyyy/MM/dd tokens. Browse an output folder, then use a dated root: the root resolves when Export is clicked. Check Overwrite, Skip existing and Add (2) suffix against existing files; manifest/report names reflect actual paths. Enable report/open-folder: UTF-8 CSV under _bainona contains file/state/size/seconds/reason, and output folder opens after completion. Repeat with both options off and with an inaccessible root: clear failure, no false exported state. |
| E-X7 — PDF and DWG options | Export two sheets of different paper sizes with One file per sheet, One combined file and Combined, grouped by a populated parameter. Inspect PDF page order, paper/orientation and grouped filename; only one PDF job/file exists per selected group, with ordered member IDs. Test a blank group value and duplicate sanitized group names. Exercise colour/grayscale/blackline, raster quality and all four Hide options. Select a named DWG setup and Revit default; toggle xrefs and inspect primary DWG, companion count and relative references. Missing/deleted setup is reported by the runner. |
| E-X8 — Profiles | Office default is available and cannot be deleted. Save As an Arabic-named profile, change all formats/options/naming/root/folder/policy/report/open flags, Save, close/reopen: last-used profile and settings restore. Switch profiles and delete a custom profile. Corrupt one JSON or last-used marker: defaults load with a visible status message. Test unwritable profile storage and an interrupted temp write: no partial replacement or silent successful save. |
| E-X9 — Run, cancel and regression | Start with two light sheets, then include a heavy A0 sheet. Main window closes before exporting; progress is owned by Revit, shows current file/count, elapsed/ETA and rows, and says Cancel stops after the current file. Finished files are kept. Click Cancel during a job: current file completes, remaining jobs are skipped/cancelled with reasons; no truncated output. Reopen on Export with summary, non-exported details and statuses. Force one failed file, retry and check the remaining outputs survive. Verify Sheets/Placeholders/Revisions, inline typing, Modify Names, Apply, Clear, Delete, Duplicate, discard prompt, Ctrl+D, paste, range ticks, keyboard shortcuts, saved geometry and light/dark minimum-size layout still work. No Save/Sync occurs. |

### Export Round 2 — live findings U1–V3 (fixes pending live retest)

Claude's supplied Revit 2025 test on a 46-sheet copy confirmed tab launch,
shared sheet filters, absolute-root guard, per-file progress, two sheets exported
as PDF+DWG, manifests/CSV, restored results, and lazy loading of 112 views.
These are supplied acceptance results; the fixes below need a new full restart
and live retest. No Save/Sync is required.

| ID | Steps and expected result |
|---|---|
| U1 | Filter to six sheets with PDF enabled, leave only two PDF file rows ticked, then enable DWG. Only those sources' two new DWG rows are ticked. Header reads `4 files from 2 ticked sheets`; footer and Export button also count four. Repeat with ticks on DWG only, no file ticks (Sheets visible fallback), hidden source ticks, combined/grouped PDFs, and disable/re-enable a format. |
| U2 | Wheel over blank settings space, labels and each closed ComboBox: one notch scrolls 48 DIPs and never changes the ComboBox selection. Open a ComboBox: its list retains its wheel behavior. Test high-resolution partial deltas, both directions and top/bottom bounds in both themes. |
| F1 | Export at least two files with CSV enabled. Inspect raw bytes: exactly one `EF BB BF` at byte zero; no U+FEFF before later headers/fields/lines. Arabic, commas, quotes and multiline reasons round-trip through a CSV reader and Excel. Offline regression simulates IronPython's repeated utf-8-sig preamble. |
| F2 | Export two sheets sharing raster images to one CAD folder. Every companion keeps its exact staged filename. Matching size+SHA-256 reuses the existing output with `shared with <first job stem>`. Different content (including same-size different bytes) replaces the same-run file with `replaced a same-named companion from <job stem>`. Earlier-run companions overwrite only under Overwrite; Skip and Add (2) suffix retain them without renaming. Only primaries can be suffixed; reserved companion names are excluded from primary suffix candidates. Inspect raster/xref links in the resulting DWGs. |
| F3 | Export two sheets as PDF+DWG producing 14 companions. Summary: `4 files exported (+14 companion files), 0 failed, 0 skipped`. A DWG with two xref DWGs plus five PCP/images reports `+2 xrefs, +5 files`. Reopen twice: counts survive state normalization. Companion failure makes its job failed without inflating primary totals. |
| F4 | Inspect ready/exported/error Status cells: single-line labels are vertically centred, companion second line appears only when nonempty. Landscape/Portrait fit Orient. and retain a tooltip. Completed progress row shows primary size and seconds (e.g. `655 KB · 5.0 s`); failed/skipped rows do not invent a size. Check light/dark at minimum and default sizes. |
| V1 | With sheet set/group/revision/title-block/search filters selected, switch to Views: count is `N of 112 views`; available controls are view search, views' own View/Sheet Set membership, View Type and Placed on a sheet / Not placed. Sheet-only groups are hidden and do not constrain views. A set containing only a placed view's sheet must not imply that view belongs to the set. View Reset all clears view filters only. Return to Sheets: all sheet filters/search/group choices are intact. Reopen and compare both sources' saved filter states. |
| V2 | Switch Sheets/Views repeatedly after editing each naming pattern. Sheets default to `{Sheet Number} - {Sheet Name}`; views to `{View Type} - {View Name}`. Save/reload a profile and reopen: both templates survive independently; old profiles migrate the old pattern to Sheets only. A floor/ceiling plan named `00 - Zero Level` gets distinct filenames. Blank first/middle/last/consecutive tokens drop adjacent separators; intentional separators inside view names remain. Modify Names retains its original behavior. |
| V3 | First switch to Views with both formats: 224 rows, none ticked, header `Tick views to export`, Export disabled. Tick one file or source: only its intended files enable. Export/reopen and switch source repeatedly: explicit per-file choices survive. Sheets retains ticked-else-visible source scope. |

Offline checks cover queue construction, Arabic paths, collisions, overrides,
long roots, folders, source scope and profile storage. Real WPF checks cover
layout in both themes. They do not execute IronPython handlers or validate
native Revit PDF/DWG output, progress cancellation latency or combined page order.
Standalone view PDF paper/orientation currently uses the existing runner's Revit
Default setting (shown as Auto); check its actual page size and scale before
accepting view export. Cancellation is pumped between native export calls, so a
click during a heavy file is processed after that call returns.

## P1b (pending test)

Tool **1.0.0.0**, extension **1.43.0**. Restart Revit completely to load shared
modules. All live cases below are **not run** by the implementer. Use disposable
test models in Revit 2022/2023 and 2025, including a workshared model, placeholders,
duplicate numbers in different collections and a legacy number containing U+001F.

| ID | Steps and expected result |
|---|---|
| E1 — Inline staging | F2, double-click and typing edit Number, Name and each writable extra parameter. Enter stages; Esc cancels the active cell without closing. Changed cells alone use BrandAccentSoft. Clear a string to stage an empty value. Status shows N staged edits; Apply/Clear appear only with edits and stay hidden on Export. Read-only headers are tagged and cannot edit. Clear Edits restores originals; closing with edits requires discard confirmation. No model writes occur before Apply. |
| E2 — Number validation | Swap A-101/A-102: final preview is valid. Attempt a blank number, a duplicate of an untouched sheet, and a placeholder number: offending cells turn red with a reason and Apply disables. Test every prohibited character and C0/C1 controls. Existing U+001F is shown visibly and survives unrelated edits; an attempted new control character is rejected. In 2025 equal numbers in distinct collection ids are valid, equal numbers in one collection are blocked, including sheets outside collections. |
| E3 — Apply and failure isolation | Apply the number swap plus names, text, integer, true yes/no and unit-bearing double edits. One undo item is named Sheet Studio: Apply edits; no temporary numbers remain. Force a final-number failure: the entire renumber transaction rolls back. Have Ahmed own one touched sheet/title block: that row is skipped with owner in details while independent rows commit. Force one parameter failure: all parameter/title-block edits on that sheet roll back; other sheets commit. Pending is unresolved and halts the reopen/write loop. Check model values, result counts, same rows/ticks/filter/sort/scroll and retained failed edits. No Save/Sync or coordinate operations occur. |
| E4 — Modify Names | Tick several rows; with no ticks, select one. Run each of the three tabs for Number and Name. Check case option, literal prefix/suffix, Arabic, Sheet Number/Sheet Name/counter with start/step/pad and a hidden parameter token. Duplicate parameter labels require an unambiguous token. Live preview shows old/new and conflicts in red; OK only stages. Cancel does nothing. Swapping numbers through the preview is validated against the complete projected document. |
| E5 — Delete | With an edit staged, Delete is blocked. Clear edits, tick sheets and review the scrollable confirmation including views/schedules becoming unplaced; legends/schedules placed elsewhere are identified correctly. Cancel writes nothing. Confirm deletes eligible sheets in one transaction with per-sheet rollback on failures. If active view is a target sheet, switch to another open non-target or safe plan before starting a transaction; otherwise skip it with a reason. Check dependent elements are owned/editable and no model views are deleted. |
| E6 — Title Block | Choose each loaded title-block type on ticked sheets. Staged title-block cell is tinted; Apply changes every instance with ChangeTypeId. Test 0 blocks (note, no new instance), multiple blocks (all changed and noted), an owned instance, a type not valid for an instance, and failed replacement rollback. Clear Edits restores the shown label. |
| E7 — Duplicate | Block while an edit is staged. Test 1 and 10 copies and reject 0/11/non-integers. Exercise With detailing / Without detailing / As dependent and each optional flag. Inspect numbers, legends/schedules, additional revisions and copied title-block parameters by identity, including duplicate labels. A failed source/copy rolls back without orphan views/sheets; other copies continue. New sheets are ticked on reopen; group undo removes all successful copies. |
| E8 — Fill and Excel paste | Select several cells in one editable column, Ctrl+D copies the top visible value down and stages each changed cell. Repeat Fill down from right-click. Clear value, Copy, Paste and Ctrl+V respect the current cell. Paste an Excel column with leading zeros, Arabic, blank middle/trailing cells and CRLF into consecutive displayed rows. Reject multi-column or overrun paste without partial staging. Read-only/mixed-column selections do not write. Esc while typing cancels instead of clearing/staging. |
| E9 — In-place columns | Add a not-yet-loaded parameter column. Window instance/handle stays the same; plain values load for all rows, newly added columns scroll into view, edits and ticks remain. Repeat for a grouping parameter and after visiting Placeholders. Failed loader shows an error and preserves state. doc.IsModified remains unchanged by loading. |
| E10 — Startup timings | Set BAINONA_SHEET_STUDIO_DEBUG=1 and record rows_ms, xaml_ms, theme_ms, columns_ms, filters_ms, layout_ms and total for cold/warm 46- and 300-sheet runs. Only the visible tab builds its rows/columns; revisiting does not rebuild them. Compare the same machine/model to the supplied ~700 ms P1a baseline. Turn flag off: no debug output. No numerical live speedup is claimed until these measurements exist. |
| E11 — Toolbar and regression | Modify Names, Delete, Title Block and Duplicate are enabled with meaningful tick counts and guards. New Sheets, Add to Set, Export Excel and Import Excel remain disabled with Coming soon. Sheets writes never execute within ShowDialog; script main() remains harness-callable. Verify P1a filters, hidden-character warnings, same-row reopen, themes, geometry, ranges and identity with duplicate numbers. |

Number restrictions follow the existing Sheet Manager precedent and Autodesk's
[ViewSheet.SheetNumber contract](https://help.autodesk.com/cloudhelp/2026/ENU/Revit-API-MainReference/files/html/5f9129ba-b323-c55d-e27e-46d88bec503b.htm).
Studio also rejects control characters on edited numbers while preserving legacy
model values until explicitly edited. Revit remains the final authority when a
transaction assigns the number.

Offline evidence and the exact check totals are recorded in the delivery report.
XAML rendering checks structure and layout; it does not execute IronPython handlers.

## P1a (pending test)

Tool version: **1.0.0.0**. Extension version: **1.42.0**.
No Revit model writes or file exports exist in this phase.
Restart Revit completely before testing these new shared `lib/bainona/` modules.

### Offline evidence

- `python dev-scripts/run_checks.py`: validator, pure logic tests, panel count/order,
  element-id guard, shared button check and all production XAML renders.
- `dev-scripts/test_sheet_studio_logic.py`: 25 tests including selective parameter
  reads, lazy row membership, shared ticks, hidden characters, range ticking,
  screen clamping and inherited-handler error logging, plus natural ordering, ISO/custom sizes,
  AND/OR filters, duplicate-number identity, visible-column search, Unicode,
  malformed/missing preferences and detached state round-trip.
- Real `SheetStudioUI.xaml` renders in both themes with eight sample rows;
  sample rows are renderer-only and are never part of the production window.
- On this machine `powershell -File` is blocked by execution policy. The same
  renderer runs with `Parser.ParseFile(...).GetScriptBlock()`, as used by the
  repository health gate. No security setting is changed.

### Revit acceptance matrix

Run each applicable case in **Revit 2023 and 2025**; 2022 is supported by the
same capability gates but needs its own acceptance. Record model, build, count,
elapsed times and screenshots. All results below remain **not run**.

| Case | Steps and expected result |
|---|---|
| Entry | Sheets ribbon has Sheet Studio first and all existing tools. Open a project; normal opening creates no pyRevit output. No active project/family document shows a friendly message. |
| Real data | Subtitle has the document title and real-sheet count. Check sheet number/name, title-block family/type, current revision/date, author/checker, view count and Appears In Sheet List against Revit. |
| Collection identity | In 2025 use two collections containing the same sheet number. Both rows remain independent; ticking, set filters, refresh and reopen preserve the correct row by ID and UniqueId. In 2023 Sheet Collection is absent. |
| Title blocks | Include sheets without title blocks, with multiple blocks and with custom paper sizes. Inspect snapshot `size` and `schedules`; choose Approved By / Designed By as extra columns to inspect those values. ISO sizing allows a 5 mm family tolerance; larger custom sizes show W x H mm. |
| Parameters | Columns opens a searchable checkbox chooser. Choose a string, number, read-only and shared parameter; values agree with Revit display strings. Same-name definitions have distinct identity-suffixed labels and values. Cancel preserves the old choice. |
| Search | Type number, name, Arabic text and a value in a shown parameter. Terms match without a button; hidden parameter values do not match. Ctrl+F activates Sheets and selects the search text. |
| Filters | Tick two sets (OR), two group values (OR), and a current revision/title block (AND). Counts are full-document real-sheet counts. Change Group by and clear filters; removed set/value filters are pruned on refresh. |
| Tick all | Tick the header with a filter active: only visible rows change. Mixed header click selects all visible rows; a fully ticked header clears them. Hidden ticks survive. Placeholders have independent ticks; model booleans cannot be toggled. |
| Sort | Click Number both ways: A-2, A-11, A-101, A-1001 sort naturally. Sort a parameter column, then filter/refresh. Duplicate numbers never merge. |
| Placeholders | Real sheets excluded from this tab; Number, Name, grouping and chosen extra columns are read-only. Conversion/add/delete/build buttons are visible, disabled, and explain the next phase. |
| Revisions | Left list has sequence, revision label, date, description and issued status. Matrix has one column per revision, independent of duplicate revision labels. GetAllRevisionIds ticks are read-only; all-minus-additional cells have a lock and tooltip. Also test per-sheet numbering: project list uses Seq N; Current Rev uses GetRevisionNumberOnSheet. |
| Cloud caveat | Additional revisions can also have clouds. A tick without a lock does not prove that no clouds exist. This is stated in the matrix hint and data-module comment. |
| Export | Approved layout is disabled and greyed; centred next-phase message is legible. No export or PrintManager operations occur. |
| Refresh round-trip | Filter/search, tick sheets, sort, reorder/resize columns and scroll well down. Resize/move window. Refresh closes/reopens on the same tab, filters, ticks, order, widths and first visible row (redraw only). Try after deleting a filtered value externally. |
| Disk round-trip | Close with Esc/header X/Close, reopen and compare state. Verify `%APPDATA%\Bainona\sheet_studio\columns.json` and `state.json`. Ticks restore only for the same document key and matching UniqueId. Corrupt/delete either JSON: tool opens with defaults. Read-only folder gives a visible preference-save error and still closes. |
| Monitor changes | Save position, disconnect the monitor, reopen: window remains reachable. Test mixed DPI and maximise/restore; maximised windows reopen at saved restore bounds. |
| Empty states | Empty project, no placeholders, no revisions, and zero filter matches all have friendly grid messages. No exception or fictional rows. |
| Performance | Use 46 and 300 real sheets. Set `BAINONA_SHEET_STUDIO_DEBUG=1`; first diagnostic line includes version and absolute script path. Record snapshot `total_ms`, window construction excluding Show, and time to visible (targets <700 ms for 46 and <1500 ms for 300). Record cold and warm runs separately, plus interactive search and reopen. Disable the flag and confirm no output opens. |
| Read-only proof | Compare `doc.IsModified` before/after opening, ticking, choosing columns, sorting, refreshing and closing. No Transaction, parameter writes, saved-set changes or PrintManager changes. |

### Round 2 regression cases (F1–F9 / U1–U4)

| ID | Steps and expected result |
|---|---|
| F1 | Capture before/after timings on the same 46-sheet document, then repeat on 300 sheets. Snapshot reads fixed fields, selected extras and current Group by only; chooser definitions never format values. Placeholders columns and revision dictionaries/matrix build once on first visit. Export preview instantiates only on its tab. Scroll restoration runs at Dispatcher Background after Loaded. Adding an unloaded column or grouping field rereads through the modal reopen flow. |
| F2 | At 125% scaling with a 1536×816 DIP work area, open with defaults and with saved Top=-32 / oversized dimensions / disconnected-monitor coordinates. Entire window fits with margin and Top>=0. Repeat on Revit's secondary monitor at mixed DPI and after maximise/restore. |
| F3 | Use title block PROJ_TITLE, group/set 02_ID and shared/project parameters with underscores. Filter labels, chooser and buttons show every underscore; long text trims with a full tooltip. Inspect both runtime XAMLs: access-key controls contain TextBlocks. |
| F4 | Open Columns on first click; project/shared parameters and only approved sheet built-ins appear under Project parameters / Revit parameters. Fixed number/name/drawn/check/current revision/date/membership and unrelated view/family internals are absent. Search and selected-first ordering within each group work; read-only tags show. Same labels retain distinct identity keys. |
| F5 | Add multiple extra columns with a persisted reordered layout. New columns appear immediately after Name, which defaults to 260 DIPs and resizes down to 140; a horizontal scrollbar exposes all columns. Added column scrolls into view; width/order survive refresh. Repeat after first visiting Placeholders. |
| F6 | Filter 46 sheets to 3 and tick 3: footer reads Showing 3 of 46 sheets · 3 ticked. Tick another sheet, hide it and tick a placeholder: every tab and selection count reports the same global ID set, including hidden ticks. |
| F7 | COVER number A-001 followed by U+001F displays A-001␟, a warning/tint and the U+001F explanation. Check zero-width and bidi characters in numbers AND names, including Arabic text. Checks → Hidden characters (n) isolates them. Raw snapshot identities and model text remain unchanged. |
| F8 | In a test harness inject a handler exception, including an inherited chrome handler and a deferred callback. Traceback and handler name append to %APPDATA%/Bainona/sheet_studio/errors.log; red status says Something went wrong — details saved to errors.log. Chooser errors also show inside the dialog. Test log-write failure separately. First Columns click opens the dialog. |
| F9 | Matrix headers show 00 / 01; tooltip includes Seq 1 · 00 · date · description. Duplicate revision numbers remain separate ID-keyed columns. Per-sheet numbering still uses the explicit Seq N fallback when no project number exists. |
| U1 | Tick a row, Shift-click another after sorting/filtering: only the inclusive visible range changes. A filtered-out anchor affects only the new clicked row. Highlight several rows and Space: mixed becomes all ticked; all ticked becomes clear. All/None/Invert links affect visible rows and preserve hidden ticks. |
| U2 | With no active search/filter the active-filter reset line is hidden. Add two filters: Filters active (2) · Reset all. Search adds one to the count; Reset all clears search and all groups. |
| U3 | Search a nonexistent term or combine disjoint filters. Centred message reads No sheets match your search or filters. Clear search and filters is clickable and restores the rows. |
| U4 | Runtime and regenerated light/dark mockups show one Modify Names… and separate Export Excel / Import Excel buttons; all remain disabled with Coming soon tooltips. Old Rename / Build Number / Build Name / Excel dropdown cluster is absent. |

### Pending runtime boundaries

The first implementation was unable to query busy Revit sessions. For Round 2,
get_context confirmed Revit 2025.4.50.35, pid 10900, document PROJ-C_SheetStudio_TEST,
unmodified. The read-only baseline run_query was rejected with:
`MCP tool call requires approval, but approval policy is never`.
No script executed. No after timings or interactive live acceptance are claimed.
Claude's supplied pre-change measurements: snapshot 750–1000 ms for 46 sheets,
rows_ms 557, window construction about 1000 ms. These are reported findings,
not new measurements from this implementation session.

Highest-priority API verification:

- 2023/2025: `ScheduleSheetInstance.IsTitleblockRevisionSchedule`, `OwnerViewId`;
  title-block instance `SHEET_WIDTH`/`SHEET_HEIGHT` and symbol `FamilyName`.
- 2023/2025: `ViewSheet.GetCurrentRevision`, `GetAdditionalRevisionIds`,
  `GetAllRevisionIds`, `GetRevisionNumberOnSheet`, `GetAllPlacedViews().Count`;
  `Revision.RevisionNumber` exception under per-sheet numbering.
- 2023/2025: `ViewSheetSet.Views` (read-only) and `Parameter.Id`/`GUID`/`IsShared`.
- 2025 only: `DB.SheetCollection` and `ViewSheet.SheetCollectionId`; class and
  property are both checked with `hasattr` before use.

WPF binding, runtime revision templates, persistence under IronPython and
same-row reopen without flicker require live acceptance. Static XAML rendering
does not execute the Python event handlers or populate runtime columns.
# P1b round 2 — Revit 2025 acceptance (pending live retest)

Keep the already verified inline edits, two-pass swaps, duplicate blocking,
Apply/reopen, discard guard, name transforms, duplicate auto-ticks, title-block
swap and filter persistence as regression cases. Restart Revit after replacing
shared `lib/bainona` modules. Do not Save or Sync the test copy.

| ID | Case | Expected |
|---|---|---|
| B1-C | Columns: open directly and immediately after editing a grid cell; mouse-click Use columns, Cancel and header close. Repeat after moving/resizing; retain Enter/Esc. | Each action fires once; editor is committed before opening; Cancel preserves columns. |
| B1-M | Modify Names: all three tabs, populated preview, select/scroll a preview row; mouse-click OK and Cancel, then header close. Repeat after moving/resizing, including minimum size. | OK stages once, Cancel stages nothing; Enter/Esc still work; no lost MouseUp. |
| B1-D | Delete: scroll/select preview, toggle optional view deletion, mouse-click Delete ticked sheets, Cancel and header close; repeat moved/resized. | Cancel never dispatches; Delete dispatches exactly the listed sheet/view IDs once. Use a disposable copy and Undo. |
| B1-U | Duplicate: mouse-click Duplicate, Cancel and header close, directly and after editing the owner grid; repeat moved/resized. | Existing mouse behavior remains; Enter/Esc unchanged. |
| B1-X | Discard: stage one edit, close; mouse-click Keep editing, Discard edits and header close on separate runs, including after moving. | Keep editing/header close/Esc/default Enter keep edits; Discard closes once. |
| B1-log | Set `BAINONA_SHEET_STUDIO_DEBUG=1` in the Revit process environment before launch; repeat every B1 case. Repeat with flag unset. | `%APPDATA%/Bainona/sheet_studio/debug.log` records pre-show, Loaded/ContentRendered, PreviewMouseLeftButtonDown/Up, `Mouse.Captured`, pressed state and hit target. No log writes when unset. No release during an active button press. Capture trace is needed to establish the original cause. |
| B2 | Apply one/two edits, duplicate one/two sheets, delete one sheet; single-sheet filter/status and one Modify Names change. | `1 edit applied`, `1 sheet duplicated`, correct zero/one/many grammar throughout. |
| B3 | Stage duplicate A-104 with another sheet named THIRD FLOOR; hover the text and empty portion of each red cell. Also blank/invalid/stale inputs. | Reason begins `Same number as A-104 — THIRD FLOOR`; other errors explain the failure. |
| B4 | Valid Modify Names preview with changes, no changes, then conflicting numbers. | Success/secondary colour for valid/empty state; red only for errors. |
| B5 | Fixed and dynamic read-only headers in both themes; resize columns; hover lock. | Original label plus small MDL2 lock, tooltip `Read-only parameter`; no `[read-only]` suffix. |
| B6 | Open Title Block menu in light/dark; mouse/keyboard selection, many types and scrolling. | Theme-token surfaces/text/hover/border, no white icon gutter. Selection still stages. |
| B7-off | Delete sheet with plans/schedules/legends, leave new checkbox OFF. | All definitions remain; report says zero views deleted. |
| B7-on | Tick sheets holding sole placements; inspect unique eligible list, opt in, delete and Undo. Include a legend/schedule on two ticked sheets. | Only explicitly listed IDs removed, each counted once; one Undo restores sheets and views. |
| B7-shared | Include legend/schedule also placed on an unticked sheet. Test a sheet skipped for ownership and a view owned by another user; change a placement after preview if possible. | Shared definitions excluded; skipped sheets' placements keep their views; changed evidence/owned views reported as kept. |
| B7-cascade | Opt in to parent/dependent views, including a dependent absent from the approved list; force failure/rollback in a test fixture. | An unapproved view/sheet cascade rolls back that view deletion. Outer failure restores both sheets and views; no false success count. |
| B8 | Profile cold ribbon launch and warm launch, then each first action. | `ss_actions`, `ss_dialogs`, `name_tokens`, `bec_sheet_engine` are not loaded solely for an empty initial window. First action pays deferred import. No engine option enabled. Compare actual timings; no assumed speedup. |
| B9 | Success with details, skip/error with details, details-only report, report without details; expand, collapse, Dismiss, resize main window. | Details header visible whenever nonempty; expands via mouse/keyboard; no empty expander; strip remains dismissable and footer stays visible. |

Offline round-2 coverage: zero/one/many labels, conflict labels with final staged
names, conservative unique candidate selection, details-only/dismiss behavior,
and transactional deletion fixtures (opt-in/off, other placements, ownership,
active view, approved/unapproved cascades and outer rollback). These fixtures do
not establish native Revit behavior or the original B1 cause.

## P3b - Folder Tree and profiles (`pending test`)

**Setup:** Fully close and restart Revit (shared lib modules changed). Open a
disposable project with two printable sheets and one printable view. Give one
sheet a Sheet Group value and leave the other blank. Use a fresh writable issue
root, e.g. a scratch folder with `{yyyy}-{MM}-{dd}` in its name. Apply or discard
any staged sheet edits before export. These cases do not require Save or Sync.
Record Revit version, theme and actual output folder for acceptance.

| ID | Exact live steps | Expected |
|---|---|---|
| F1-01 | Open Sheet Studio > Export. Enable PDF and DWG, per-sheet PDF. Enter the issue root. Click Folder Tree. Resize to minimum, move the dialog, select each tree node; repeat in Light and Dark themes. | Button enabled; root node shows the date-resolved absolute root. Right list contains only current Export List files assigned to the selected template. Buttons, captions and footer fit; no white tree selection in Dark. |
| F1-02 | Select root > New Folder > `03 Reports`. Select it > New Folder > `Archive`. Rename `Archive` to `Record_Copy`. Try adding `Record_Copy` and `record_copy` again, then `..`, `C:\outside`, `/outside`, `a/b`, `bad:name`, `CON`, a trailing dot/space and a blank name. | Valid names and underscores display literally; duplicate/invalid names are blocked in the themed name dialog. Root cannot be renamed/deleted. No disk folders are created while editing. |
| F1-03 | Set PDF default to `02 PDF` and DWG default to `01 CAD`. Enable Show all files. Tick only sheet 1 PDF, select `03 Reports`, click Put selected here. Untick that file. Highlight sheet 2 DWG and drag it onto `03 Reports/Record_Copy`. | Only the selected source-format pairs move; PDF and DWG assignments stay independent. Rule reads Override. Unticked files are not silently assigned by Put selected here. Dragging highlighted rows uses the same assignment. |
| F1-04 | Change a default, rename a referenced parent and delete a referenced child (confirm). Cancel the dialog. Reopen and compare. Repeat changes and Save Tree. With Office default, cancel Save As once, then repeat and save as `P3b_A`. | Cancel/header close discard every tree edit. Rename updates descendant assignments; confirmed configuration delete sends affected assignments to root without deleting disk folders. Save Tree refreshes Export List Folder and saves the named profile. Cancelling Office-default Save As preserves the old tree. |
| F2-01 | In `P3b_A`, PDF defaults to `02 PDF`, DWG to `01 CAD`; retain a PDF override to `03 Reports`. Turn Subfolder per format off, inspect rows; turn it on again. Assign one other PDF explicitly to the root in Folder Tree. | Off: default-routed files use root, explicit overrides survive. On: format defaults return. An explicit root override remains at root. No cross-format override leakage. |
| F2-02 | Add `{yyyy}-{MM}-{dd} {Purpose}` and a child `{Sheet Group}`. Make that child the PDF default. Test Omit empty segment, Use fallback (`Unassigned`), and Report an error. Save Tree after each change; inspect both sheet rows. | Date resolves. Purpose is empty until issue context supplies it. Named Sheet Group resolves per file; blank values omit their segment, use the fallback, or show a row problem that blocks export. A missing/unloaded group parameter is loaded before routing; ambiguous same-name tokens report a problem. |
| F2-03 | Add empty `03 Reports/Record_Copy`, save the tree. Export only one small PDF. Inspect the root and manifest/report. Repeat with an existing file occupying the empty folder path. | The empty listed folder is NOT created (only the folder that receives the PDF, and its parents, exist); the primary goes to the previewed relative path. Everything is below the resolved root. A file occupying a folder path stops the batch with a visible reason and no adapter call. |
| F2-04 | Create a folder whose path equals a previewed PDF filename (including `.pdf`). Then use combined PDF while two member sources have different folder overrides. | File/folder clashes appear on rows. Combined PDF with differing destinations blocks and explains the ambiguity. Resolve by assigning members to one folder or switching to per-sheet PDF. No arbitrary first-member routing. |
| F3-01 | With Office default selected, inspect Save/Delete. Save As `P3b_A`; enter blank, `CON`, `bad:name`, then an existing name with different casing. Cancel overwrite; repeat and confirm overwrite. | Save/Delete disabled for Office default. Invalid names blocked; existing names require explicit overwrite confirmation, case-insensitively. Cancelling keeps both profiles/settings intact. |
| F3-02 | Save `P3b_A` with PDF+DWG, grouped PDF/colour/quality/hide options, DWG setup/xrefs, sheet pattern, view pattern, separator, tree/defaults/overrides, root, policy and report/open flags. Save distinct settings as `P3b_B`. Switch between A/B and between Sheets/Views. | Every setting restores, including the two independent name patterns and folder tree. Merely switching Sheets/Views does not dirty a saved profile. An unavailable model-specific group/setup is retained visibly rather than silently replaced. |
| F3-03 | Change one saved setting: observe `*`. Change it back: observe marker clears. Change again and switch profiles; separately choose Cancel, Discard, then Save. From edited Office default choose Save, then cancel its Save As dialog. | Cancel keeps current profile/settings. Discard applies target saved profile. Save persists the source before switching. Cancelled Save As cancels the switch. Marker reflects actual saved settings, not source tab, file ticks or selection. |
| F3-04 | On a custom profile click Delete, cancel; repeat and confirm. Close/reopen Sheet Studio, then fully restart Revit and reopen. | Cancel preserves profile. Confirm removes its JSON, selects Office default and restores its settings. Last-profile restore and persisted tree survive a full restart. Office default cannot be removed. |

Offline evidence: `test_sheet_studio_folders_profiles.py`, expanded Export UI
fixtures, and `test_sheet_studio_wpf.ps1` cover pure routing/persistence, dispatch
boundaries and both-theme layout. Native IronPython binding, mouse drag/drop,
dialog capture and real PDF/DWG output remain live acceptance items.

## P5–P7 — New Sheets, Placeholders, Revisions Matrix, Sheet Sets (`pending test`)

**Setup:** Open Revit 2022+ with a test model containing printable sheets, views not on sheets, levels, and revisions. Open Sheet Studio. Ensure dark and light themes render consistently.

| ID | Exact live steps | Expected |
|---|---|---|
| P5-01 | On Sheets tab toolbar, click "New Sheets…". Test 4 sources: Template Sheet, Views, Excel, and Placeholders. | Dialog opens (`NewSheetsUI.xaml`) centered on parent. Esc cancels, Enter triggers Create if valid rows > 0. Staged edits on main window block opening with warning. |
| P5-02 | Select Template source: choose a template sheet. Enable "One sheet per level" and tick 2 levels. Set number/name tokens (`A-{Level}-{#}` / `Level {Level} Plan`). Inspect preview grid. | Grid shows planned rows with token substitution. Valid row count reflects in Create button label ("Create (2) sheets"). Click Create: window closes, sheets are created in Revit, studio reopens on Sheets tab with new sheets ticked and scrolled into view. |
| P5-03 | Select Views source: type in search box (debounced 250ms). Select views not yet on sheets. Pick title block type. | 1 sheet per ticked view is planned. Clicking Create places each view on its respective newly created sheet. |
| P5-04 | Select Excel source: click "Save blank template…" and save .xlsx. Fill in Number and Name columns (including intentional duplicate). Browse and import the workbook. | Blank workbook saves with correct columns. Import populates preview grid; duplicate row appears in red with tooltip error; Create button counts only valid rows. |
| P5-05 | Select Placeholders source: enter count 5, start 101, step 1, prefix "A-", name "Unassigned". Click Create. | 5 placeholder sheets are planned and created without title blocks or viewports. |
| P5-06 | Switch to Placeholders tab: observe status "N placeholders · 0 ticked". Shift+click to range-select 3 placeholders. Status updates to "N placeholders · 3 ticked". Click "Delete (3)" and confirm. | Selected placeholders are deleted from Revit; grid and status bar refresh cleanly. |
| P5-07 | Tick 2 placeholders, click "Convert (2)…" (`ConvertPlaceholdersUI.xaml`). Pick a title block type. Optionally pick template sheet. Click Convert. | Native `ConvertToRealSheet` converts placeholders into real sheets preserving IDs. Sheet Studio reopens on Sheets tab with converted sheets ticked. |
| P6-01 | Switch to Revisions tab: inspect left list (Seq, Rev, Date, Description, Issued). Click "New Revision…" (`NewRevisionUI.xaml`). Fill in Description, Date, Issued to, Issued by. Click Create. | Dialog closes, new revision is created in Revit model, left list and matrix update with new revision column. |
| P6-02 | In Revisions matrix (right): click a blank cell for an unissued revision -> toggles to "✓" with `BrandAccentSoft` tint. Click again -> reverts. Apply (n) button shows staged count. Clear Edits discards staged toggles. | Cell toggling stages changes cleanly; cloud cells ("●") and issued revision cells are locked with informative tooltips. |
| P6-03 | Tick 3 sheets in matrix, pick revision in combo, click "Add (3)". Stage changes. Click Apply (3). | Changes applied to Revit sheets via `apply_revision_changes`. Matrix cells update to non-tinted "✓". Current Rev column reflects latest revision live. |
| P6-04 | Stage 1 revision edit, attempt to switch tabs or close window. | Discard confirmation dialog prompts to keep editing or discard staged revision edits before proceeding. |
| P7-01 | On Sheets tab, tick 3 sheets. Click "Sets (3) ▾" > "Save ticked as new set…". Enter existing set name -> warning prompts to replace/overwrite. Confirm overwrite. | Dialog validates name live; set is saved/updated in Revit; sidebar Sets filter refreshes immediately with the new/updated set. |
| P7-02 | Tick 2 sheets, click "Sets (2) ▾" > "Add ticked to set…". Select an existing set and confirm. | PickSet dialog confirms; sheets are merged into target set via `add_members`; set filter updates. |
| P7-03 | Tick 1 sheet in a set, click "Sets (1) ▾" > "Remove ticked from set…". Confirm removal. | Sheet is removed from set via `remove_members`; set updates. |
| P7-04 | Click "Sets ▾" > "Delete set…". Pick set and confirm deletion. | Set is deleted from Revit via `delete_set`; sidebar filter cleans up. |

## RR — Remove Clouds (pending test)

**Setup:** Open Revit 2022+ with a test model containing multiple revisions, sheets with revision clouds drawn directly on sheets, views placed on sheets with revision clouds, unplaced views with revision clouds, and revision cloud tags. Open Sheet Studio. Ensure dark and light themes render consistently.

| ID | Exact live steps | Expected |
|---|---|---|
| RR-01 | On Revisions tab toolbar, observe "Remove Clouds…" next to "New Revision…". Click "Remove Clouds…". | Dialog opens (`RemoveCloudsUI.xaml`) centered on parent. Esc cancels. Staged edits on main window block opening with warning. Revisions are listed with their respective cloud counts; All scope selected by default; tags checkbox checked by default; live count displays matching clouds and tags. |
| RR-02 | In RemoveCloudsUI dialog, toggle revision checklist checkboxes. Click Select None then Select All. | Unchecking revisions updates live count dynamically (e.g. "0 clouds (0 tags) will be deleted"). Delete Clouds button is disabled when count is 0. Select All re-checks all revisions and restores count. |
| RR-03 | Toggle Where scope: switch between "All", "Only on sheets", and "Only in views". | "Only on sheets" filters down to clouds drawn directly on ViewSheet elements. "Only in views" filters down to clouds drawn in model/drafting views. Live count updates immediately. |
| RR-04 | Enable "Filter by sheets" checkbox. Type in search box to filter sheet list. Tick specific sheets. | Sheet list expands with search box and tick list. Live count updates to include only clouds on or placed on the selected sheets. Unchecking "Filter by sheets" collapses the panel and removes sheet restrictions. |
| RR-05 | Toggle "Also delete revision tags attached to these clouds" checkbox on and off. | When enabled, live count displays tags (e.g. "4 clouds (3 tags) will be deleted"). When disabled, tag count drops to 0 tags (e.g. "4 clouds (0 tags) will be deleted") and tags are preserved during deletion. |
| RR-06 | Click "Delete Clouds" button once. Observe button styling and label. Click again to confirm. | First click enters inline confirmation: button label changes to "Delete N clouds" (e.g. "Delete 4 clouds") and style switches to `BrandDangerButton`. No modal MessageBox is displayed. Second click confirms: dialog closes, main window dispatches `remove_clouds` action and closes. |
| RR-07 | Cancel / Reset confirmation: click "Delete Clouds" once (turns red), then toggle any checkbox or scope radio. | Button immediately reverts from BrandDangerButton back to BrandSecondaryButton with label "Delete Clouds", resetting the confirmation step. Clicking Cancel or header close closes the dialog with no changes. |
| RR-08 | Model execution & Reopening: confirm deletion of selected revision clouds. | Target clouds (and tags if opted in) are deleted in one Transaction "Sheet Studio: remove revision clouds". Revision elements are never deleted and no sheet loses a revision assignment. After commit, Sheet Studio reopens on Revisions tab with report banner summarizing deleted clouds, tags, and any skipped elements. |
| RR-09 | Keep on sheets: a sheet whose title-block revision schedule shows Rev B ONLY because of a cloud on the sheet (or on a placed view). Delete that cloud with "Keep the revisions on the sheets' revision schedules" ticked, then repeat on Undo with it unticked. | Ticked: Rev B stays on the sheet's revision schedule (now listed in the sheet's additional revisions; report says "1 sheet kept their revisions"). Unticked: Rev B drops off that sheet. Ctrl+Z restores the cloud in both cases. |
| RR-09 | Worksharing guard: in a workshared model, have another user own a view or cloud element. Attempt removal. | Owned clouds/views are skipped and reported in the report details with owner name. Non-owned candidate clouds commit successfully. |

## T1 — PDF Processing: Vector / Raster (confirmed 2026-11-30)

**Setup:** Restart Revit completely (new code in `lib/bainona/`). Use one A1 plan sheet with hatches, text and an image. Offline evidence: `test_sheet_export.py`, `test_export_profiles.py`, `test_sheet_studio_export_ui.py`, `test_sheet_studio_wpf.ps1`. Live results (2026-11-30, Revit 2024.2): passed on the real button (plan sheets, one file per sheet) and through `_do_export` (combined two-sheet PDF, Low / Medium / Presentation). T1-06 to T1-08 are covered offline only.

| ID | Exact live steps | Expected |
|---|---|---|
| T1-01 | Export tab, PDF OPTIONS, light then dark theme. | "Processing" (Vector / Raster) is beside "Colour"; "Raster quality" is full width below. Processing starts on Vector. Nothing is clipped. |
| T1-02 | Processing = Vector, export one sheet to PDF, zoom in and select text. | Lines stay sharp at any zoom and text can be selected (a view Revit must raster, e.g. shaded or transparent, may still be an image). |
| T1-03 | Processing = Raster, Raster quality = Low, export the same sheet. | The sheet's views are raster images (text and title block lines stay vector, that is Revit's own behaviour). Use a sheet with a model view: a sheet without views looks the same as Vector. The row changed from Exported to Ready before this export, because an option changed. |
| T1-04 | Processing = Raster, Raster quality = Presentation, export the same sheet. | Clearly finer pixels than T1-03 (the quality setting still applies). |
| T1-05 | Processing = Raster, then Vector, with One combined file and with Combined, grouped by. | Combined and grouped PDFs follow the setting, like one file per sheet. |
| T1-06 | Load a profile saved before this change. | Loads with no error message, Processing = Vector, caption has no `*`. |
| T1-07 | Set Raster, Save As a new profile, switch to Office default, switch back. Close and reopen Sheet Studio. | Office default shows Vector; the new profile shows Raster, also after reopening. |
| T1-08 | Export DWG with Processing = Raster. | DWG output is unchanged. |

## T2 — Create only the folders that receive files (confirmed 2026-11-30)

**Setup:** Restart Revit completely (new code in `lib/bainona/`). Use the default Folder Tree (`01 CAD`, `02 PDF`, ... as saved) and an empty test export root. Offline evidence: `test_folder_tree.py`, `test_sheet_studio_folders_profiles.py`, `test_sheet_export.py`. Live results (2026-11-30, Revit 2024.2): T2-01 and T2-04 passed on the real button (the five formats together too); T2-05 and T2-06 through `_do_export`. T2-07 not run.

| ID | Exact live steps | Expected |
|---|---|---|
| T2-01 | Default tree, tick formats PDF only, export one sheet to the empty root. | Only the PDF folder (e.g. `02 PDF`) exists in the root, holding the file. No empty folders for the other formats, no `~stg-` folder. |
| T2-02 | Tick PDF + DWG, export one sheet. | Exactly the PDF folder and the DWG folder exist, each holding its file; nothing else. |
| T2-03 | PDF + DWG ticked, untick the DWG rows in the queue, export. | No DWG folder is created. |
| T2-04 | Export several sheets, press Cancel in the progress window after the first file. | The folder holding the first file stays; a folder that would only have received later files is not left behind empty. No `~stg-` folder. |
| T2-05 | Cause a failing export (e.g. DWG with an unavailable setup, or a read-only output root) into a new, empty root. | The run reports the failure; no empty folders created by this run remain; no `~stg-` folder. |
| T2-06 | Before exporting, create an empty folder `02 PDF` by hand in the root, then run a PDF export that fails or is cancelled before writing. | The hand-made `02 PDF` is still there (never removed); folders created by this run are gone. |
| T2-07 | Record as an issue (Issue Register) with PDF only. | The issue folder holds only the folder(s) that received files plus `_bainona`; the Issue Register still updates. |
| T2-08 | After every case above, look in the root for `~stg-xxxxxx` and in the manifest `errors`. | No `~stg-` folder. If one could not be deleted (locked file), the manifest errors name it. |

## T3 — Shift+click range ticking (confirmed 2026-11-30)

**Setup:** Restart Revit completely (new code in `lib/bainona/`). Use a model with 10+ sheets, some placeholders, 2+ revisions, 10+ views and 2+ schedules. Offline evidence: `test_sheet_studio_logic.py` (`range_ticks`), `test_sheet_studio_export_ui.py`. Live results (2026-11-30, Revit 2024.2): Export list and Sheets grid passed on the real button; view list, Placeholders, Revisions, sorted, searched, Show: Ticked and after an edit passed in the real window outside Revit. T3-05 is covered offline only.

| ID | Exact live steps | Expected |
|---|---|---|
| T3-01 | Export tab, Source = Sheets. Tick one file row, then Shift+click the checkbox of a row five rows lower. | All rows between the two, both included, become ticked; the footer count follows. |
| T3-02 | Sort the Export list by a header (e.g. Name, descending), tick one row, Shift+click a row lower in the sorted order. | The range follows the order shown on screen, not the original order. |
| T3-03 | Type a search term in the sidebar search so only some rows show, then tick a row and Shift+click another visible row. | Only visible rows in the range are ticked; hidden rows stay as they were. |
| T3-04 | Set Show: Ticked, then Shift+click an already ticked row against the anchor row. | Range unticks (new state of the clicked box applies to the range); rows leave the list as expected for the filter and nothing throws. |
| T3-05 | Tick formats incl. Schedules so a schedules row sits in the range; Shift+click across it, then export-preview/footer. | The schedules row is ticked with the rest; its workbook entries are included in the queue. Unticking the range removes it again. |
| T3-06 | Click a row's File Name cell into edit mode (text cursor visible), then Shift+click another row's checkbox. | Range is ticked, no error, edit is kept or committed; the grid repaints. |
| T3-07 | Source = Views. Open the "Tick printable views" expander, tick one view in its list, then Shift+click another five below. (This list is not filtered by the sidebar search, so every row in it is in range.) | Every view in the range is ticked once; the export list rebuilds once. Shift+click again with the opposite state unticks the range. |
| T3-08 | Regression: on the Sheets, Placeholders and Revisions tabs tick a row and Shift+click another, also after sorting and after editing a cell. | Range ticking still works exactly as before. A plain click still ticks one row only. |

## T4 — Fresh launch starts with a clean selection (confirmed 2026-11-30)

**Setup:** Restart Revit completely (new code in `lib/bainona/`). Offline evidence: `test_sheet_studio_logic.py` (`clear_selection_state`, AST check of `main()`). Live results (2026-11-30, Revit 2024.2): T4-01, T4-03 and T4-05 (after an export) passed on the real button; T4-02, T4-04 and T4-06 in the real window outside Revit. T4-07 not run.

| ID | Exact live steps | Expected |
|---|---|---|
| T4-01 | Tick several sheets on the Sheets tab and several rows on the Export tab. Close Sheet Studio, open it again from the ribbon. | Nothing is ticked on the Sheets, Placeholders and Revisions tabs. The Export list is back to its default: every visible sheet (nothing ticked means all). |
| T4-02 | Before closing, change an export setting (e.g. PDF Processing), set a search, a group-by and a filter, switch to Views source. Close and reopen. | Settings, profile, search, group-by, filters and source are still as left. |
| T4-03 | Export one sheet, then look at the Export list status columns. Close and reopen Sheet Studio. | The previous export result states are gone on a fresh launch. |
| T4-04 | Rename a file in the Export list (File Name override), close and reopen. | The override is gone; default names are shown. |
| T4-05 | Tick sheets, use an action that reopens the window by itself (Export, Apply or Refresh). | After the reopen the ticks are kept and the export results are shown. |
| T4-06 | Tick views in the Views sidebar list, close and reopen with Source = Views. | No view is ticked. |
| T4-07 | Close Sheet Studio with ticks, open it in another model and back. | Fresh launch each time: nothing ticked. |

## T5 — Export settings per format (confirmed 2026-11-30)

**Setup:** A pyRevit Reload is enough (XAML only). Offline evidence: `dev-scripts/test_sheet_studio_wpf.ps1` (card visibility, both themes). Live results (2026-11-30, Revit 2024.2): T5-01 and T5-02 passed on the real button; T5-03 and T5-04 in the real window outside Revit, both themes.

| ID | Exact live steps | Expected |
|---|---|---|
| T5-01 | Export tab, look at the right-hand settings panel with PDF and DWG ticked. | FORMATS first, then one bordered card per ticked format (PDF, DWG), each with a header strip and a blue accent bar on its left. FILE NAMING, OUTPUT, ISSUE REGISTER and PROFILE follow below a separator line, as plain sections. |
| T5-02 | Tick DGN, DWF, Images, NWC, IFC and Schedules → Excel one at a time, then untick each. | The card of a format appears when it is ticked and disappears when it is unticked; the other cards do not move or change. With no format ticked the text "Tick a format to see its settings." shows. |
| T5-03 | Tick DGN, untick "Export views on sheets as xrefs", untick DGN, tick DGN again. Repeat with one combo box (e.g. DWG Export setup). | The value is exactly as you left it; hiding a card resets nothing. |
| T5-04 | Pick another Export profile (e.g. one that ticks only IFC), then back to the first. | The cards shown match the ticked formats of each profile and the values inside them are the profile's. |
| T5-05 | Tick PDF and IFC only, change a setting in the DWG card first (before unticking DWG), then export. | Only PDF and IFC files are produced, using the PDF and IFC settings; the hidden DWG settings are not used. |

## IDS — Select Failing Elements (pending test)

**Setup:** Open Revit 2022+ with a test model containing a 3D view and walls. Have an IDS file (e.g. requiring `Pset_WallCommon.FireRating = '2HR'`). Ensure one wall has the required property and at least one wall is missing it. Open Sheet Studio and switch to Export tab.

| ID | Exact live steps | Expected |
|---|---|---|
| IDS-01 | In Export tab, tick IFC format. Tick "Check against IDS" and browse to the test IDS rule file. Select 3D view / model and click Export. | Export completes. Primary IFC file is exported and companion Excel IDS report is generated. Under IFC options, IDS status shows (e.g. `IDS: 1 passed, 1 failed`) and "Failing elements…" button becomes enabled. |
| IDS-02 | Click "Failing elements…". | Dialog opens (`IdsFailuresUI.xaml`) centered on parent. DataGrid displays the failing entities with Specification, Facet, Expected, Actual, GlobalId, Entity Type, and Revit Element status (`Yes (Id: <id>)` in green bold for found elements, `No (not found)` in muted text for unmapped entities). Specification filter combo lists all specifications with failure counts. |
| IDS-03 | In IdsFailuresUI, filter by specification, test Select All / Select None, and tick the failing wall. Click "Select in Revit". | Dialog and Sheet Studio close without transactions. In Revit, the failing wall element is selected in the active document (`uidoc.Selection.SetElementIds`). Sheet Studio reopens on the Export tab with status banner summarizing selected elements and any unmapped entities. |
| IDS-04 | Click "Failing elements…" again (using cached element map). Tick the failing wall. Click "Isolate in new 3D view". | Dialog and Sheet Studio close. Transaction "Sheet Studio: IDS failures 3D view" creates an isometric 3D view named "IDS failures <yyyy-mm-dd HH-MM>" using the first 3D ViewFamilyType. The new view becomes active, and the failing wall is temporarily isolated. Sheet Studio reopens on Export tab with confirmation status line. |
| IDS-05 | In pyRevit output window, inspect diagnostic lines when an entity cannot be mapped to a Revit element. | Unmapped IFC entities (e.g. types or spatial containers) are explicitly listed with their GlobalId and entity type. |



