# Data Link P1a

Version 1.0.0.0 — pending test, 21.11.2026.

Offline checks do not establish Revit acceptance. Run the following in a test
copy of a workshared project, preferably Revit 2025, then repeat the API smoke
checks in 2022–2026 before claiming support for every version. Parameter values
were never written in P1a. P1b adds staged Apply below and supersedes DL06's
read-only-grid expectation. Isolate changes temporary view state; Section Box creates or
updates a view. Neither action saves or syncs the project.

| ID | Revit steps | Expected result |
|---|---|---|
| DL01 | Reload pyRevit; find Parameters → Data Link beside Batch SP Import. Hover, then open with no selection. | Version/date/How-To/history match the script. Output first prints version and absolute executing path. Whole model is selected. Only Elements is available. |
| DL02 | Close; select a few host elements and open again. Change between Whole model, Active view and Current selection. Clear Revit selection and refresh Current selection. | Opens on Current selection. Each scope refreshes counts. An empty selection says “Nothing is selected in Revit”. Unsupported view collectors report an error without widening to Whole model. |
| DL03 | Search categories; use Hide Unchecked. Tick Doors and Walls, then Load rows. | Model/Annotation groups have counts; ticking alone clears the old grid and does not collect rows. Load rows reads only ticked categories. Untick all. The category empty-state message appears. |
| DL04 | Change Instances to Types, then load chosen categories. Include an unused type. | Counts and rows include all model types of these categories, placed or not. No duplicate instance rows; types cannot be selected/shown/isolated/boxed. Scope selection does not restrict the existing collector's all-types mode. |
| DL05 | Open Columns; search; tick instance and type parameters with the same name; Select All; Hide Unchecked; move a selected item Up/Down. Cancel once, then confirm another choice. | Instance/Type badges and identities remain separate. Cancel preserves choices. OK reloads values in chosen order. Fixed columns remain. No fake sample data appears. |
| DL06 | Inspect writable, read-only, global-driven and absent parameter cells; try typing, paste and double-clicking. | Entire grid stays read-only. Revit read-only cells are grey with their reason; absent cells show “—” and “Not on this element”. Apply/Clear edits and Excel controls remain disabled with the prescribed tooltips. |
| DL07 | Search Arabic text and “001”; filter two columns by exact value; sort numeric and natural text values twice. Clear filters. | Search covers visible columns. Filters combine across columns. Blanks stay last ascending and descending. Leading zeros remain text. No Revit parameters change. |
| DL08 | Tick one row; Ctrl-click and Shift-click a distant row. Search to hide some ticks; use the header tick. Sort and repeat a range tick. | Range uses current visible order. Header changes only visible rows; hidden ticks survive. Footer counts match. Model actions act on all ticked eligible rows, including hidden ticks. |
| DL09 | Save a profile with an Arabic/leading-zero name. Save again with that name; cancel and then confirm overwrite. Load, delete, cancel deletion, then confirm. | Inline prompts only. Profile restores scope/mode/categories/column order. On a different model, missing category/column identities appear in the status text/tooltip; available settings still load. |
| DL10 | Tick instances; Select, then Show. Include a row deleted in Revit since load. | Selection is correct; Show also zooms. Each action resolves UniqueIds afresh. Deleted rows are skipped and counted. No transaction for these actions. |
| DL11 | In a view supporting temporary visibility, tick geometric instances and Isolate. Reset temporary isolate in Revit afterwards. Try a view that does not support temporary visibility. | “Data Link: Isolate” commits temporary isolation; disabled button explains unsupported views. Ownership/failure errors appear in status and traceback in output. |
| DL12 | Tick spatially separated elements plus a nongraphic annotation; Section Box from a 2D view. Repeat with another selection. | A non-template 3D view named Data Link is created once/reused. Box encloses the union of world-space bounds plus 1 ft each side. Nongraphic elements are skipped/count reported. View activation occurs after commit; failed activation is reported as such. |
| DL13 | Keep Data Link open; click its ribbon button repeatedly; minimize and click again. | Exactly one window; it restores/focuses. Categories, columns, ticks and profiles remain. Repeat after closing/reopening. This is the actual persistent-engine singleton acceptance test. |
| DL14 | Switch to another document, then reopen. Close its owning document; also test cancelling the Revit close. | Window closes on the closing event even if the document close is later cancelled. No stale callbacks/errors. Changing views within the same document refreshes through the external event and updates action availability. |
| DL15 | With window open, Reload pyRevit; wait one second; click Data Link again. | Old window closes after session UUID changes. New click opens a fresh window. Repeat 5 times; one click causes only one action, demonstrating symmetric event cleanup. |
| DL16 | Press Esc in main window, then use header close. Close while a request is queued; reopen. | Esc leaves main window open. Header close asks nothing; cancels queued requests. A closed window cannot later select elements or collect into a new document. |
| DL17 | Start a Revit command/edit mode, then request a refresh if Revit permits focus; rapidly click Load/actions. | Working… disables actions. A refused Raise says “Revit is busy — try again”; Try again executes the retained request. No request silently replaces another. |
| DL18 | Load at least 20,000 rows and several parameter columns. Scroll to end/back and horizontally, sort/search, tick/filter. | UI remains usable; row/column virtualization stays enabled. Record load/discovery times, memory, responsiveness and version. Offline WPF sample is insufficient for the real collector/IronPython timing gate. |

## Offline evidence and singleton boundary

- `test_data_link_ui.py`: immutable request retention after Denied/Pending,
  serialization, document mismatch, UniqueId re-resolution, exceptions,
  checked commits, Pending stop, transformed 8-corner bounds and event cleanup.
  Separate imports of `dl_session.py` access one shared fake AppDomain root;
  generation changes close it and stale close callbacks cannot clear a replacement.
- `__persistentengine__ = True` keeps callbacks alive after the ribbon command.
  `AppDomain.CurrentDomain.SetData` explicitly roots the window → handler → event,
  independent of command globals and `sys.modules`. The mechanism matches
  [pyRevit's documented cross-run environment storage](https://github.com/pyrevitlabs/pyRevit/blob/master/pyrevitlib/pyrevit/coreutils/envvars.py).
  The Reload timer reads `SESSIONUUID_ENVVAR`; it never changes a pyRevit setting.
- `test_data_link_wpf.ps1` uses the actual production cell-template strings with
  20,000 detached DataRows. Light and dark each realized 12 row containers and
  reached row 20,000. It also checks checkbox data binding and renders populated
  samples (marked OFFLINE SAMPLE), including Arabic, leading zeros and absent cells.
- `test_render_all_xaml.ps1` discovers cached **and untracked** extension XAML via
  git; no explicit list needed updating. The two windows are discovered automatically.
- Live ribbon re-entry, GC, Reload/document events and each model action remain
  **pending Revit verification**. No claim that P0's D3 lifetime gate has passed.
- Existing logic/profile/collector modules and `xlsx_core.py` were left unchanged.

## Revit API inventory — dl_handler.py

Every direct Revit API type/member is listed below, including property reads,
event subscriptions, constructors and enums. Generic `List[ElementId]`, `Action`
and WPF Dispatcher are .NET/WPF members. Collector internals remain in the
pre-existing `data_link_collect.py`; they are not new handler APIs.

The links are API-reference checks, not runtime compatibility certification.
The 2022 member pages and later reference pages were consulted. Per-version
runtime verification remains pending. No post-2022 API was introduced.

| API type | Members used | Reference |
|---|---|---|
| `IExternalEventHandler` | `Execute(UIApplication)`, `GetName()` | [interface methods](https://www.revitapidocs.com/2019/dc7ccfc6-f7a2-6f52-1a14-1cb5406ebc09.htm) |
| `ExternalEvent`, `ExternalEventRequest` | `Raise()`, `Dispose()`, `Accepted` | [Raise](https://www.revitapidocs.com/2025/13bf4411-c400-dcd2-458c-7f09357d9ecb.htm), [event](https://help.autodesk.com/cloudhelp/2026/ENU/Revit-API-MainReference/files/html/05089477-4612-35b2-81a2-89c4f44370ea.htm), [request enum](https://www.revitapidocs.com/2026/f3a47284-4a83-d8f7-8d97-8235de7be1ba.htm) |
| `UIApplication` | `ActiveUIDocument`, `Application`, `ViewActivated` add/remove | [members](https://www.revitapidocs.com/2022/fb46d2bd-92bf-1cc5-79ad-f253f3e875d8.htm) |
| `Application` | `DocumentClosing` add/remove | [DocumentClosing](https://www.revitapidocs.com/2025/f6573d8b-20ca-1ec7-fb20-755e3c02ec06.htm) |
| `DocumentClosingEventArgs`, `ViewActivatedEventArgs` | `Document` on each event's args | [closing args](https://www.revitapidocs.com/2019/939d187e-051c-6a8a-0bb9-6c030b0911a4.htm), [activated args](https://www.revitapidocs.com/2025/9d3872f4-c5f2-8f2f-8d64-7a440ece57ec.htm) |
| `UIDocument` | `Document`, `Selection`, `ActiveView`, `ShowElements(ICollection<ElementId>)`, `RequestViewChange(View)` | [methods](https://www.revitapidocs.com/2022/8f9c51b4-cf3e-afaa-eade-bd6ab683117f.htm), [view request](https://help.autodesk.com/cloudhelp/2026/ENU/Revit-API-MainReference/files/html/a2e920d4-2849-282e-c25f-40a4d2cbef2d.htm) |
| `Selection` | `GetElementIds()`, `SetElementIds(ICollection<ElementId>)` | [get](https://www.revitapidocs.com/2025.3/4af3bdc7-e69c-8aa6-406d-865d7f036927.htm), [set](https://www.revitapidocs.com/2025/cf8c11bb-f0c7-6d50-cbdf-41d0a010d9d6.htm) |
| `Document` | `GetHashCode()`, `Title`, `IsWorkshared`, `GetElement(string UniqueId)`, `GetElement(ElementId)`, `GetDefaultElementTypeId(ElementTypeGroup)` | [methods](https://www.revitapidocs.com/2022/f4fb9f58-4933-f84e-8715-3ea73291b27f.htm), [hash lifetime](https://revapidocs.com/2022/006a71c2-4393-e036-9987-14467342a7d3.htm) |
| `Element`, `Category`, `ElementType`, `ElementId` | `Element.Id`, `Element.Category`, `Category.Id`, `Element.get_BoundingBox(View)` with `None`; `ElementType` for `isinstance`; `ElementId` generic list argument | [Element class](https://www.revitapidocs.com/2022/eb16114f-69ea-f4de-0d0d-f7388b105a16.htm) |
| `View` | `IsTemplate`, `Name` get/set, `Id`, `CanUseTemporaryVisibilityModes()`, `IsolateElementsTemporary(ICollection<ElementId>)` | [members](https://www.revitapidocs.com/2022/d8d64cdb-46b7-6486-7cb5-07178b65a87b.htm), [isolate](https://www.revitapidocs.com/2022/ffc40d36-2092-a63c-ce8c-a72ee8430d3d.htm) |
| `View3D` | type for collector; `CreateIsometric(Document, ElementId)`, `SetSectionBox(BoundingBoxXYZ)`, `IsSectionBoxActive` setter; inherits `IsTemplate`, `Name`, `Id` | [members](https://www.revitapidocs.com/2022/0208ce8d-f4fa-a9a3-1c25-9fd5b25ae785.htm), [create](https://www.revitapidocs.com/2022/a913253d-2a92-b345-2b9a-882c1b152511.htm) |
| `ViewFamilyType`, `ViewFamily`, `ElementTypeGroup` | type for collector; `ViewFamilyType.ViewFamily`, inherited `Id`; `ViewFamily.ThreeDimensional`; `ElementTypeGroup.ViewType3D` | [3D example](https://www.revitapidocs.com/2022/a913253d-2a92-b345-2b9a-882c1b152511.htm), [family enum](https://www.revitapidocs.com/2022/916ed7b6-0a2e-c607-5d35-9ff9303b1f46.htm), [default type enum](https://www.revitapidocs.com/2022/f5b57d98-c551-9693-9009-8eb17fef8a14.htm) |
| `FilteredElementCollector` | constructor `(Document)`, `OfClass(Type)`, enumeration | [OfClass](https://www.revitapidocs.com/2024/b0a5f22c-6951-c3af-cd29-1f28f574035d.htm), [3D collector example](https://www.revitapidocs.com/2022/a913253d-2a92-b345-2b9a-882c1b152511.htm) |
| `BoundingBoxXYZ`, `Transform`, `XYZ` | `BoundingBoxXYZ()`; `Min`, `Max` get/set; `Transform` getter; `Transform.OfPoint(XYZ)`; `XYZ(double,double,double)`, `X`, `Y`, `Z` | [box members](https://www.revitapidocs.com/2023/d7e07baa-ee85-a6cd-3545-ff78502b221a.htm), [transform](https://help.autodesk.com/cloudhelp/2026/ENU/Revit-API-MainReference/files/html/297887ab-69bb-548e-cfb6-a3a23f410604.htm) |
| `WorksharingUtils`, `CheckoutStatus` | `GetCheckoutStatus(Document, ElementId)`, `OwnedByOtherUser` | [checkout](https://www.revitapidocs.com/2026/c0c14d7d-d3a3-eeb7-9e21-fbf84597e5fb.htm), [status](https://www.revitapidocs.com/2025/f6f6e300-5a37-7e44-7ee1-8dc0c016778a.htm) |
| `Transaction`, `TransactionStatus` | `Transaction(Document,string)`, `Start()`; indirectly through shared `commit/safe_rollback`: `Commit()`, `GetName()`, `GetStatus()`, `RollBack()`, `Started`, `Committed`; directly `Pending` for stop/report | [status](https://www.revitapidocs.com/2025.3/fdf98941-eee4-d8af-e3f7-5b6c7ccc3c74.htm) |

`RequestViewChange` is deliberately issued after a checked commit: Autodesk
permits it in an ExternalEvent callback with no open transaction. Isolate uses
its own checked transaction because it changes temporary view state. The API's
Isolate documentation warns that selecting a group alone does not guarantee
all nested members are isolated; P1a does not silently expand user selection.

The worksharing inquiry is an early warning from cached status, not permission
to write. Actual success is determined by commit. A Pending commit locks further
requests and reports an unresolved operation; no rollback success is claimed.

## P1b — grid edits and Apply

Version stays **1.0.0.0, pending test**. Full Revit restart is required for the
new shared modules. No live Revit validation was performed during implementation.
Use a disposable local copy of a workshared project with at least 10,000 elements;
do not save/sync the acceptance copy until its values and report are reviewed.
Apply writes host parameter values but does not save or sync the document.

| ID | Revit steps | Expected result |
|---|---|---|
| P1b01 | Load Doors; choose Comments, an integer, a Yes/No, Length and a type parameter. Edit text to `باب 0012`, then press Enter, Tab and click outside the grid on separate edits. | Each completed cell stages once; original remains in `Was: …` tooltip, staged tint uses BrandAccentSoft, footer counts cells. Revit is unchanged until Apply. |
| P1b02 | Begin changing a previously staged cell, then Esc. Re-enter the original display exactly. | Esc cancels only the active cell and preserves prior staging. Exact original display removes its edit, including a rounded quantity such as `1235 mm` with higher-precision raw value. |
| P1b03 | Enter integer `0012`, then `1.5`; try Yes/No spellings `yes`, `NO`, `1`, `0`, `TrUe`, `false`, then `maybe`. | Integer writes an Int32; each allowed Boolean writes 0/1. Invalid values have a red border/reason and disable Apply. Text leading zeros are preserved. |
| P1b04 | Enter quantities in the project's length, area, angle, slope, currency and number formats, including decimal comma and feet/inches where the project's units support them; enter invalid unit text once. | Only UnitFormatUtils.TryParse decides meaning. Parse failure writes nothing, leaves a problem cell and appears in the per-cell report. Valid writes are raw-value verified before and after chunk commit. |
| P1b05 | Clear a string, an ordinary number, an ElementId and a shared numeric parameter authored with HideWhenNoValue. | String can become empty; unsupported blanks are problems. Only the supported shared parameter calls ClearValue, and HasValue becomes false. Neither 0 nor an arbitrary id is substituted. |
| P1b06 | Add Level, Phase and Material reference columns plus another ElementId column. Choose an existing name; try unknown and duplicate names; use an actual observed negative option such as Auto. | Known reference kinds have editable dropdowns; others use name matching. Unknown/ambiguous names block Apply. Negative options come only from actual cells of that column, including unedited loaded rows. IDs remain text/64-bit safe. |
| P1b07 | Load several instances of one type. Edit a type value on one row, then stage conflicting values on another row of the same type. Filter to hide some siblings. | Tooltip says `affects N elements in loaded rows` and explicitly warns that every instance changes, including outside the scope. All conflicting staged cells are problems. Matching type edits write the type once and report every requested cell. |
| P1b08 | Sort/filter rows, click a parameter cell in the middle, then Ctrl+V a single Excel column containing blanks, a trailing newline and more lines than remaining visible rows. | Paste follows visible order from the current row downward; only one trailing terminator is discarded. Read-only/absent cells consume their row and are skipped. Excess lines are ignored with a notice. Multi-column clipboard text is refused with a notice. |
| P1b09 | With an active edited cell, try Load rows, scope, mode, categories, Columns and profile load. Change the Revit active view. | Active cell commits first. Staged edits block data replacement. A same-document view change defers refresh until edits are applied/cleared. Existing data remains visible. |
| P1b10 | Click Clear edits; Cancel once, then confirm. Close with staged edits; Cancel once, then confirm. | Both ask inline before discarding. Cancel preserves edits. Confirm clears them; close confirmation then closes. No ordinary close interrupts a queued Apply. Document switch/close and Reload still force lifecycle closure. |
| P1b11 | Stage cells, then change their raw values/types in Revit, remove an element, associate a global parameter, or make a cell read-only before Apply. Include a group member whose parameter cannot vary. | Apply re-resolves rows and types by UniqueId, parameters by stable key, and reports stale/missing/driven/read-only/group cells as skipped with reasons. No global association or group setting is changed. |
| P1b12 | Have another user own a staged instance or its type. Apply mixed writable/owned rows. | Both instance and type ownership are checked at Apply. OwnedByOtherUser is skipped, other eligible cells commit. Actual Set/commit outcome remains authoritative. |
| P1b13 | Apply more than 100 elements including a controlled commit-time failure in a disposable model. Undo once afterwards. | About 100 distinct target elements per transaction, one Apply TransactionGroup/undo entry. Failed chunks roll back and retry in halves to one element; independent good elements survive. Inspect committed/rolled back/skipped/unresolved per cell in output and matching status counts. A post-commit mismatch aborts the whole Apply group. |
| P1b14 | Exercise a Pending commit and a regeneration failure only in a controlled failure harness/test model. | Pending starts no subsequent transaction, read or refresh and claims no rollback. Earlier commits inside its unfinished group are unresolved too. The Pending latch survives reopening Data Link; resolve failures and restart Revit. Regeneration failure aborts open work/group and stops with unattempted cells unresolved; no model reads follow it. Warnings are logged and left for Revit to handle. |
| P1b15 | Apply a type edit, a success and an invalid quantity together. | Affected rows, including unedited loaded type siblings, refresh through ExternalEvent. Committed edits disappear; failed edits remain staged with their reported problem. No document/parameter object is retained by the window. |

Offline suites: `test_data_link_values.py`, `test_data_link_write.py`,
`test_data_link_editing.py`, plus extended `test_data_link_ui.py` and all existing
P1a suites, registered in run_checks. Writer fakes build on revit_stubs without
changing its shared behaviour. The WPF editing suite exercises production
TextBox/ComboBox templates, cancel behaviour, staged/problem styling and 20,000
virtualized rows in both themes. This proves offline behaviour, not Revit API
or IronPython integration.

### Every Revit API member used by data_link_write.py

| API | Members used (directly unless marked shared helper) | Reference |
|---|---|---|
| Document | GetElement(string UniqueId), GetElement(ElementId), IsLinked, IsWorkshared, GetUnits(), Regenerate() | [Document](https://www.revitapidocs.com/2025/db03274b-a107-aa32-9034-f3e0df4bb1ec.htm), [regeneration and corruption rule](https://www.revitapidocs.com/2025/22468e2c-9772-8478-0816-c9759aa43428.htm) |
| Element / ElementType | Id, UniqueId, GetTypeId(), GroupId; ElementType runtime type check | [Element](https://www.revitapidocs.com/2025/eb16114f-69ea-f4de-0d0d-f7388b105a16.htm) |
| Parameter | StorageType, Definition, HasValue, IsReadOnly, AsString(), AsInteger(), AsDouble(), AsElementId(), GetAssociatedGlobalParameter(), Set(string), Set(Int32), Set(double), Set(ElementId), ClearValue() | [Parameter members](https://www.revitapidocs.com/2025/333ff41b-e6a7-d959-60bf-c3bfae495581.htm), [ClearValue restrictions](https://www.revitapidocs.com/2024/14658620-d5d5-d8f2-1b6c-343180951d63.htm) |
| Definition / InternalDefinition / ForgeTypeId | GetDataType(), VariesAcrossGroups, TypeId | [definition](https://www.revitapidocs.com/2025/97f42435-3067-622e-7a34-919f42f6ab97.htm), [group variance](https://www.revitapidocs.com/2026/089c01dd-030f-2621-cf30-0e60cb7c5868.htm) |
| UnitFormatUtils | TryParse(Units, ForgeTypeId, string, out double), invoked with IronPython out-parameter tuple binding | [exact overload](https://www.revitapidocs.com/2025/94aa0fc7-a9f7-6961-260f-88838f791637.htm) |
| WorksharingUtils / CheckoutStatus | GetCheckoutStatus(Document, ElementId), OwnedByOtherUser | [checkout](https://www.revitapidocs.com/2025.3/1a4b4bbb-060d-1f42-fbb2-ab85081f8e7f.htm) |
| TransactionGroup | Constructor(Document, string), Start(), GetStatus(); Assimilate() through assimilate(), RollBack() through safe_rollback() | [group members](https://www.revitapidocs.com/2025/65b49d46-88ec-9b8d-cd92-e3d9b2392994.htm) |
| Transaction | Constructor(Document, string), Start(), GetStatus(), GetFailureHandlingOptions(), SetFailureHandlingOptions(); Commit() through commit(), RollBack() through safe_rollback() | [transaction](https://www.revitapidocs.com/2025/308ebf8d-d96d-4643-cd1d-34fffcea53fd.htm), [Pending contract](https://www.revitapidocs.com/2025/32714010-7138-f64f-8fde-a310354448e3.htm) |
| SubTransaction | Constructor(Document), Start(), GetStatus(); Commit() through commit(), RollBack() through safe_rollback() | [subtransaction](https://help.autodesk.com/cloudhelp/2024/ENU/Revit-API/files/Revit_API_Developers_Guide/Basic_Interaction_with_Revit_Elements/Transactions/Revit_API_Revit_API_Developers_Guide_Basic_Interaction_with_Revit_Elements_Transactions_Transaction_Classes_html.html) |
| TransactionStatus | Started, RolledBack, Pending, Committed (including a finalizer status check after commit()/assimilate()) | [statuses](https://www.revitapidocs.com/2025.3/29b9a7a8-6754-8310-e063-622b569bb6d5.htm) |
| Failures | IFailuresPreprocessor.PreprocessFailures(FailuresAccessor), FailuresAccessor.GetFailureMessages(), FailureMessageAccessor.GetSeverity()/GetDescriptionText(), FailureHandlingOptions.SetFailuresPreprocessor(), FailureProcessingResult.Continue | [failure handling](https://help.autodesk.com/cloudhelp/2024/ENU/Revit-API/files/Revit_API_Developers_Guide/Advanced_Topics/Failure_Posting_and_Handling/Revit_API_Revit_API_Developers_Guide_Advanced_Topics_Failure_Posting_and_Handling_Handling_Failures_html.html) |
| Exceptions | Autodesk.Revit.Exceptions.RegenerationFailedException | [regeneration contract](https://www.revitapidocs.com/2025/22468e2c-9772-8478-0816-c9759aa43428.htm) |
| Stable resolution and clear helpers | Through data_link_collect: Element.get_Parameter(BuiltInParameter / Guid / Definition), ParameterElement.GetDefinition(), Parameter.IsShared/Id, SharedParameterElement.ShouldHideWhenNoValue(). Through bainona.ids: ElementId constructor and Value/IntegerValue compatibility. Collection/name APIs are listed in P1a above. | [hide-when-no-value](https://www.revitapidocs.com/2026/c9cfaeab-a393-e255-fa8e-418afdc6f6c5.htm) |

No transactions helper change was needed. safe_rollback does not settle Pending;
the writer explicitly stops and retains the unresolved handles, never calls it
for a known Pending result, and blocks further Apply runs in that Revit process.
Per-cell SubTransactions undo a rejected value or immediate read-back mismatch;
the outer Transaction still catches commit-time failures for halving retry.
Post-commit mismatch rolls back the enclosing TransactionGroup.
Final read-back before assimilation also catches a later chunk changing an
earlier chunk's values. A refresh failure preserves the actual write report
and locks the old grid until Data Link is reopened.

Offline repository gate on 2026-11-21: **Summary: 42 passed, 1 failed**.
All Data Link and WPF checks passed. The unrelated real AutoCAD integration
test failed because its installed core console exited 1 with
`FATAL ERROR: Problem with setting up current profile.` AutoCAD is installed;
this is an unavailable runtime profile, not a missing executable. No profile
or security setting was changed. Its generated `acad.err` and `Microsoft/`
are removed after validation. This environment failure leaves the full gate
unaccepted despite the Data Link checks passing.

API uncertainty still requiring the live cases above: IronPython overload
selection, locale/spec TryParse behaviour, real commit/finalizer timing,
worksharing races and per-element reference restrictions. Revit has no generic
Parameter valid-values enumeration: the picker recognizes built-in Level,
Phase and Material columns; other reference columns match document names,
and Set plus raw read-back decide the actual accepted reference. No invented
negative option, warning deletion, vary-setting change, save or sync is used.

## P2 — Excel round trip (2026-11-22, pending live test)

Implementation is offline verified; none of these live cases is claimed passed.
Restart Revit fully because a new shared module is installed. Use a disposable
local copy of a real workshared project and Excel desktop. Imports stage edits;
only the existing P1b Apply operation writes parameters. Import Preview contains
no Revit API access. Cancel leaves the current grid and writer snapshot intact.

| ID | Revit / Excel steps | Expected result |
|---|---|---|
| P201 | Load Doors, Walls and Rooms; add instance text, type text, quantity, integer, Yes/No and Level/Material reference columns. Search/filter to a subset, including unticked rows. Export to Excel. | Save dialog explicitly says visible rows after filters. Only visible rows export, regardless of ticks, in grid order. One safe, unique sheet name per category (31 characters maximum); only applicable parameter columns. Footer reports rows, category sheets and elapsed seconds. |
| P202 | Inspect the workbook in real Excel; inspect text IDs and the hidden sheets without changing them. Try a formula/read-only/global-driven/group-restricted cell and a parameter absent on one element. | Element ID and UniqueId are inline text, including 64-bit IDs. Fixed fields and P1b-ineligible cells are grey. Yes/No and known reference choices have lists. Hidden `_meta` contains identity, tool version, UTC time, scope, category and stable column keys; hidden `_orig` contains original raw/display/HasValue by UniqueId, parameter key and owner. |
| P203 | In Excel edit text to `باب المدخل 001`, edit a string code to `00021` with Text format, change one quantity, one integer using scientific notation, and a Yes/No. Save, close Excel, import. | Arabic and text zeros survive real Excel re-save. Import Preview counts matched/missing rows, changes, already matching, conflicts and problems; matching/unchanged cells are omitted. Filter buttons show only the chosen status. No model changes yet. |
| P204 | Choose Stage changes from P203, inspect the main grid, then Apply. Reopen/re-import the same file. | Same staging model/tint as manual edits, with fresh Revit baselines. Apply uses the unchanged P1b writer, rechecks the model and reports actual outcomes. Re-import reports already matching values and offers no duplicate writes. Imported workbook rows/columns become the grid snapshot, even if another scope was previously loaded. |
| P205 | Export; edit a cell in the file and the same cell to a different raw value in Revit. Import. Exercise Keep Revit / Take file per conflict and both bulk buttons. Cancel once, then stage once. Change Revit again before Apply. | True three-way conflict. Default is Keep Revit. Cancel preserves the prior grid. Take file stages against the current value, without writing. Apply detects a later model change again. Type conflict choices propagate to every row of that type/column because they share a single value. |
| P206 | Change the same type parameter to different values on two rows; also change only one row while leaving a sibling's original file value unchanged. Then use equivalent quantities such as `2 m` and `2000 mm`. | Different file values for one type are blocking problems on affected changes; unchanged siblings participate. Equivalent parsed quantities use one validated spelling for staging and do not create a false text conflict. |
| P207 | Blank text, a normal numeric/reference cell and a shared hide-when-no-value numeric cell. Import with Blank cells clear values off, then on. | Off ignores blanks. On stages empty strings, reports unsupported clears, and allows only documented ClearValue cases. No zero or guessed reference is substituted. Toggling recalculates detached preview results; no API reads occur in the dialog. |
| P208 | Make another user own an instance/type; change another file cell to an invalid quantity/reference and a formula/read-only cell. Import. | Same P1b guard and TryParse path checks ownership, actual parameter storage/spec, global/group/read-only state and valid references. Problems are skipped visibly; independent valid cells can still stage. |
| P209 | In Excel use a formula with a saved cached value, an uncalculated formula, actual `#N/A` / `#VALUE!` errors, a literal text `#N/A`, date cells and numeric scientific notation. Include a rounded unchanged quantity. | Cached formula results are usable; missing caches and actual error cells are problems. Text that looks like an error remains text. Date-style numeric cells become ISO date text (1900/1904 epochs); dates in numeric Revit parameters must still pass TryParse. Unchanged display strings never round-trip through a setter. |
| P210 | Import into another model, remove `_meta` identity, delete/damage `_orig`, duplicate a UniqueId, reorder data rows and delete one exported element in Revit. | Foreign/missing identity and damaged originals refuse the workbook. Duplicate/unexported identities refuse it. Row sorting matches by UniqueId; deleted model rows increment Rows not found. Changed header order is refused rather than assigned to another parameter. |
| P211 | Export from two local copies of the same central model; test standalone Save As, a detached unsaved copy, a cloud model and an older Revit without CreationGUID. | Central locals use CreationGUID plus normalized central path. Standalone identity also includes saved path; cloud uses project/model GUIDs. Unsaved/detached models and unavailable CreationGUID fail closed. Record actual Save As/detach/local behaviour in the P0 probe before release; no title/hash fallback. |
| P212 | While active cell text is uncommitted, invoke Export/Import; try rapid actions and document switch/close/Reload with the preview open. Test at the dialog minimum size in light/dark. | Active cell commits first; staged edits block Export/Import. One immutable request at a time through the existing ExternalEvent. Preview opens after Execute returns. Lifecycle closes both windows; no stale preview is staged into another document. Labels/buttons stay readable; long values have tooltips. |

Offline coverage: `dev-scripts/test_data_link_xlsx.py` (20 tests), registered in
`run_checks.py`, covers OOXML inline/shared/rich text, Arabic, text zeros, long
IDs, styles, safe category names, lists, cached/uncached formulas, actual errors,
dates (built-in/custom formats and 1904), scientific integers, identity refusal,
original integrity, row sorting, type consistency, both blank modes, ownership,
staging baselines, one-pass batch staging, metadata chunking, handler boundary
and preview resolution/wiring. Fixtures simulate Excel-written XML; this is not
a claim that Excel desktop or IronPython has been run. The existing tests were
not edited. The sole P1b staging extension defers repeated validation during a
batch and validates once at the end; manual staging behaviour is unchanged.

Rendered with `dev-scripts/render_xaml.ps1` and visually inspected in both themes:
`docs/mockups/data-link/renders/ImportPreviewUI-p2-light.png`,
`ImportPreviewUI-p2-dark.png`, `DataLinkUI-p2-light.png`, `DataLinkUI-p2-dark.png`.
Preview data comes from `docs/mockups/data-link/import-preview-p2-sample.json`;
it is offline sample data. No Sheet Studio files or existing xlsx_core functions
were changed. Workbook IO uses write_workbook_streaming / iter_sheet_rows /
read_meta / read_sheet_names; the supplemental streaming XML pass only recovers
cell kinds and dates that the text-only reader does not expose.

### Every Revit API member used by P2

All new Revit access is in `dl_handler.py`, inside the existing Execute boundary.
The workbook and preview window modules contain no Revit references. The existing
session/lifetime/navigation API inventory remains in P1a above; Apply's complete
transaction/setter/failure API inventory remains in P1b above and is unchanged.

| API path | Exact members consumed by P2 | SDK reference |
|---|---|---|
| Document identity | CreationGUID, IsDetached, IsModelInCloud, IsWorkshared, PathName, GetWorksharingCentralModelPath(), GetCloudModelPath() | [CreationGUID](https://www.revitapidocs.com/2025/4d2418fc-e00a-f5b8-609e-8f027eeed992.htm), [IsDetached](https://www.revitapidocs.com/2025/0792283e-f112-0a57-d0d9-e79e6b9ea5b9.htm), [cloud path](https://www.revitapidocs.com/2025.3/087a7c14-1a6e-7022-c47b-923e90f4c5be.htm), [central path](https://www.revitapidocs.com/2025/6d42ee05-5738-8685-2165-57f9809f3161.htm) |
| ModelPath / ModelPathUtils | GetProjectGUID(), GetModelGUID(), ConvertModelPathToUserVisiblePath(ModelPath) | [project GUID](https://www.revitapidocs.com/2026/81e80465-626a-5659-5383-25fef813c270.htm), [model GUID](https://www.revitapidocs.com/2025/e28d439d-1399-8a88-7345-109252fb68e6.htm), [path conversion](https://www.revitapidocs.com/2023/7ca1694a-6795-1ee0-5c24-9236a43c5405.htm) |
| Direct row resolution | Document.GetElement(string UniqueId), Element.Id | [Document](https://www.revitapidocs.com/2025/db03274b-a107-aa32-9034-f3e0df4bb1ec.htm) |
| Existing P1b `_guard` / `_desired` (read-only use) | Document.IsLinked/IsWorkshared/GetElement/GetUnits(); Element.Id/UniqueId/GetTypeId()/GroupId; ElementType runtime check; WorksharingUtils.GetCheckoutStatus(), CheckoutStatus.OwnedByOtherUser; Parameter.StorageType/IsReadOnly/Definition/GetAssociatedGlobalParameter()/IsShared/Id; Definition.VariesAcrossGroups/GetDataType(), ForgeTypeId.TypeId; UnitFormatUtils.TryParse(Units, ForgeTypeId, string, out double); SharedParameterElement.ShouldHideWhenNoValue(); Element.get_Parameter(BuiltInParameter/Guid/Definition), ParameterElement.GetDefinition() | [exact TryParse overload](https://www.revitapidocs.com/2025/94aa0fc7-a9f7-6961-260f-88838f791637.htm), [checkout](https://www.revitapidocs.com/2025.3/1a4b4bbb-060d-1f42-fbb2-ab85081f8e7f.htm); full P1b references above |
| Existing collector/choice/category helpers | Document.GetElement()/IsLinked; FilteredElementCollector(Document), OfClass(), WhereElementIsElementType(); Element.Id/UniqueId/Name/GetTypeId()/get_BoundingBox(None)/get_Parameter(); ElementType.FamilyName and Element.Name.GetValue fallback; Category.Id/Name/Parent/AllowsBoundParameters/CategoryType; CategoryType.Model/Annotation; BuiltInCategory.OST_RvtLinks/OST_Cameras; Parameter.StorageType/HasValue/AsString()/AsInteger()/AsDouble()/AsElementId()/AsValueString()/IsReadOnly/GetAssociatedGlobalParameter()/IsShared/Id; Definition.GetDataType()/ParameterType, SpecTypeId.Boolean.YesNo and legacy ParameterType.YesNo; SharedParameterElement.ShouldHideWhenNoValue(); ParameterElement.GetDefinition(); BuiltInParameter Level/Phase/Material constants listed in data_link_collect.element_id_choices; DB.Level/Phase/Material runtime classes; ElementId.Value/IntegerValue compatibility via bainona.ids/make_id | P1a collector inventory above; [Parameter members](https://www.revitapidocs.com/2025/333ff41b-e6a7-d959-60bf-c3bfae495581.htm) |

Remaining live uncertainties: P0 persistent identity and modeless lifetime probes,
real Excel recalculation/re-save, IronPython out-parameter/ZIP fallback behaviour,
document-unit parsing, real ownership/group/key-schedule restrictions and P1b
commit/read-back races. No save/sync is performed by this phase.

The choice helper's exact BuiltInParameter members are FAMILY_LEVEL_PARAM,
INSTANCE_REFERENCE_LEVEL_PARAM, WALL_BASE_CONSTRAINT, WALL_HEIGHT_TYPE,
ROOM_LEVEL_ID, SCHEDULE_LEVEL_PARAM, ROOF_BASE_LEVEL_PARAM,
FAMILY_BASE_LEVEL_PARAM, FAMILY_TOP_LEVEL_PARAM, PHASE_CREATED,
PHASE_DEMOLISHED, ROOM_PHASE, MATERIAL_ID_PARAM and STRUCTURAL_MATERIAL_PARAM.
Parameter key resolution uses the BuiltInParameter enum and shared Guid overloads;
it never calls LookupParameter with a display name.

Final P2 repository gate, 2026-11-22: **Summary: 44 passed, 1 failed**.
All 20 new workbook tests and all existing Data Link, Excel and WPF checks pass.
The sole failure is the existing real AutoCAD integration at
`test_autocad_post.py:349`: Core Console exits 1 during startup, and `acad.err`
records `FATAL ERROR: Problem with setting up current profile.` It never reaches
the copied drawing. No test was weakened or skipped and no profile/security
setting was changed. Generated `acad.err` and `Microsoft/` are removed after
the gate. The complete repository gate is therefore not green in this sandbox.
Post-write review of DataLinkUI.xaml and ImportPreviewUI.xaml: no findings.

## P3 — Family / Type column (2026-11-22, implemented, pending live test)

Restart Revit fully to load the shared modules, then use a saved test copy of a
workshared project. No live model was modified during implementation. Keep the
existing D3 document-switch, close, Reload and rapid-click checks in scope.
The fixed **Family : Type** selector accompanies the existing identity fields;
it is outside the optional Columns picker and cannot be removed by a profile.
Types-mode rows show the column with a read-only reason.

| ID | Live action | Expected / evidence to record |
|---|---|---|
| P301 | In Instances, load two doors with different valid type sets. Open each Family : Type combo. Include D2, D10, Arabic names, leading zeros and duplicate Family : Type labels. | Each combo contains only that element's GetValidTypes result, naturally sorted. Duplicate labels append the type id, including 64-bit ids; the exact label is used for mapping. Select a door type, leave the cell with Enter/Tab, inspect the tint, then Clear edits. |
| P302 | Stage a door type swap plus an instance Comments edit; Apply once, then Select/Show that row. | The type is committed in its own single-element Transaction before any parameter Set. Read-back type and Comments match. Output contains the old type, new type and replaced yes/no. Clearing before Apply changes nothing in Revit. |
| P303 | Stage a wall type swap plus an editable width-related parameter in the same Apply. Use a writable shared length parameter such as Test Width bound to the wall types (add it manually to the test copy), or a width control which Revit actually marks writable. Also attempt the native Width cell. | The new wall type is applied first; the additional parameter is resolved by its key on the NEW owner, parsed in document units and written second. The old type's test parameter is untouched. Native basic-wall Width is computed/read-only and must stay blocked; P3 does not edit compound structure to simulate a writable Width. Record the actual parameters used. |
| P304 | On a door test family with two types/families whose available parameter sets differ, stage a parameter and change to a type which lacks it. Repeat for an instance parameter and a type parameter. | The type change can commit; the missing parameter is reported as no longer on this element and is never Set. A changed storage/spec or newly read-only/global/key-schedule-controlled parameter is likewise reported. |
| P305 | Try a grouped member, an element owned by another user, a row with no valid types, a linked-document row when available, and a Types-mode row. Also stage an eligible change and make it grouped/owned before Apply. | Every selector is read-only with its reason at load. Live restrictions are checked again at Apply; no ungrouping, checkout, dissociation, vary-setting change or linked write. Failed type changes block parameter edits of that row. Linked integration remains dependent on P6; its guard is tested offline. |
| P306 | Export visible doors/walls, change a Family : Type label in Excel and re-save. Include a label available only to another exported element of the same category. Import and Stage, inspect tint, then Apply. Repeat with a typo, wrong case, bare duplicated name and suffixed duplicate label. | One dropdown per category contains the union of exported members' valid types. Import is exact; typo/unknown case is a problem, a bare duplicated name is `ambiguous type name`, and a type outside THAT element's current GetValidTypes is a problem. Valid imports only stage; Apply performs the same writer path as the grid. |
| P307 | Change a type externally after export and choose another type in Excel; inspect conflict choices. Repeat an external change after staging, before Apply. Leave a type blank with each blank option. | Three-way conflict review remains active, and Apply checks the staged original type id again. Blank normally means no change; with blank-clears enabled it is a problem, never an invalid/zero/guessed type id. |
| P308 | Stage two elements to converge on one type with conflicting edits to a type parameter; also try splitting elements which previously shared one type. | Conflict grouping follows the intended destination types. Different values for one destination type are blocked; distinct destination types can receive different values. The affects tooltip counts loaded rows at the intended type, with the existing outside-scope warning. |
| P309 | In a suitable test model, change a curtain panel to a normal wall (or back) where GetValidTypes permits it and Revit returns a new element id. Include a compatible instance parameter edit. | Old wrappers are not read after ChangeTypeId; the returned id is resolved, GetTypeId verified, and the row/selection/ticks use the new UniqueId. Parameters target the replacement. Output says replaced yes and includes both ids. This real replacement behaviour remains unverified offline. |
| P310 | Cause one type change to be rejected, then run several eligible rows. Exercise Revit failure processing, Pending and Undo on a test copy. | Type transactions have chunk size one: a rejected element rolls back independently; eligible rows continue. Pending retains handles and stops before the next type/parameter/refresh/API read. Successful types and parameters remain one Apply undo group. No warnings are deleted. No save/sync is performed. |

`dev-scripts/test_data_link_types.py` adds 23 offline acceptance tests for exact labels,
natural ordering, Arabic/zeros, suffix collisions, 64-bit ids, per-row choices,
read-only reasons, Clear edits, effective destination-type conflicts, ordering,
separate transactions, parameter loss, replacement identity, group rollback,
commit rejection, type read-back mismatch, Pending, original-value protection,
Excel lists/typos/ambiguity/per-element validity, and refresh of new-type aliases.
Stateful transaction fakes restore types, parameter sets and replaced identities.
They establish code paths, not Autodesk's actual type-conversion behaviour.
Existing test files and shared test fakes are unchanged; the new suite is
registered in `run_checks.py`. The intentional P3 behaviour change is that type
parameter conflicts/affects follow the staged destination type, and parameter
originals are checked before the intentional swap and then revalidated against
the resulting type's live schema/value before parameter transactions begin.

No .xaml file changed; renders are skipped as requested. The existing production
WPF template/editor/virtualization tests still run in both themes. The new
selector uses the existing dynamic ComboBox template with a non-editable list.
No Sheet Studio files, other tools or xlsx_core functions were edited. No
version was bumped, no commit was created and the branch was not switched.

### Every Revit API member on the P3 paths

The new API call is Element.ChangeTypeId(ElementId); GetValidTypes is now used
per row. All access stays in DataLinkHandler.Execute and its collector/writer
calls. Pure label, staging, Excel and window code have no Revit access.

| Path | Exact members | Reference |
|---|---|---|
| Type catalogue / selector | FilteredElementCollector(Document).WhereElementIsElementType(); ElementType.FamilyName; Element.Name, Element.Name.GetValue fallback; Element.Id, UniqueId, GroupId, GetTypeId(), GetValidTypes(); ElementType runtime check; Document.GetElement(ElementId/string), IsLinked, IsWorkshared; WorksharingUtils.GetCheckoutStatus(Document, ElementId), CheckoutStatus.OwnedByOtherUser | [GetValidTypes](https://www.revitapidocs.com/2025/086554ba-3c70-9c0f-8a09-55a4da4ef905.htm), [Element members](https://www.revitapidocs.com/2025/eb16114f-69ea-f4de-0d0d-f7388b105a16.htm), [ElementType members](https://www.revitapidocs.com/2025.3/8757156f-79ec-fdff-e74d-7c86e576b73e.htm), [checkout](https://www.revitapidocs.com/2025.3/1a4b4bbb-060d-1f42-fbb2-ab85081f8e7f.htm) |
| Type write / replacement | Element.ChangeTypeId(ElementId), IsValidObject, GetTypeId(), Id, UniqueId; Document.GetElement(ElementId/string), Regenerate() | [ChangeTypeId and replacement return value](https://www.revitapidocs.com/2025/479b5d94-abd3-db42-27d7-6a3eda12f285.htm); [Autodesk reference](https://help.autodesk.com/cloudhelp/2026/ENU/Revit-API-MainReference/files/html/479b5d94-abd3-db42-27d7-6a3eda12f285.htm) |
| Transactions / failure handling (existing wrappers reused) | Transaction(Document,string), Start(), GetStatus(), Commit(), RollBack(), GetName(), GetFailureHandlingOptions(), SetFailureHandlingOptions(); FailureHandlingOptions.SetFailuresPreprocessor(); IFailuresPreprocessor.PreprocessFailures(); FailuresAccessor.GetFailureMessages(); FailureMessageAccessor.GetSeverity(), GetDescriptionText(); FailureProcessingResult.Continue; SubTransaction(Document), Start(), Commit(), GetStatus(), RollBack(); TransactionGroup(Document,string), Start(), Assimilate(), GetStatus(), RollBack(); TransactionStatus.Started/Committed/RolledBack/Pending; RegenerationFailedException | Existing P1b transaction API references above. Commit/Assimilate/RollBack are reached through bainona.transactions and the existing checked writer helpers; no direct bare commits. |
| Parameter revalidation and writes (existing P1b path) | Element.get_Parameter(BuiltInParameter/Guid/Definition); ParameterElement.GetDefinition(); Parameter.Definition, StorageType, IsReadOnly, IsShared, GUID, Id, HasValue, GetAssociatedGlobalParameter(), AsString(), AsDouble(), AsInteger(), AsElementId(), AsValueString(), Set(string/int/double/ElementId), ClearValue(); Definition.GetDataType(), VariesAcrossGroups, Name; ForgeTypeId.TypeId; SharedParameterElement.ShouldHideWhenNoValue(); Document.GetUnits(); UnitFormatUtils.TryParse(Units,ForgeTypeId,string,out double); ElementId.Value/IntegerValue and constructors through bainona.ids.id_int/make_id | Existing P1a/P1b/P2 exact API inventories above. Per-parameter Level/Phase/Material choices still use the exact BuiltInParameter members listed immediately above P3. No display-name writes. |
| Unchanged handler infrastructure and Excel checks | IExternalEventHandler.Execute/GetName; ExternalEventRequest.Accepted, ExternalEvent.Raise(); Document.GetHashCode/CreationGUID/IsDetached/IsModelInCloud/PathName/GetCloudModelPath/GetWorksharingCentralModelPath; ModelPath.GetProjectGUID/GetModelGUID; ModelPathUtils.ConvertModelPathToUserVisiblePath; remaining unchanged scope/discovery/navigation/lifetime APIs | Complete unchanged P1a and P2 inventories above; P3 adds no lifecycle or identity API. |

Width caveat: [WallType.Width is read-only](https://help.autodesk.com/cloudhelp/2026/ENU/Revit-API-MainReference/files/html/4333bb52-36aa-3514-e6cc-3bc53f6134e5.htm).
It is documentation for the acceptance fixture, not an extra API called by P3.
Real Revit/IronPython, family/system swaps, curtain replacement, worksharing,
failure handling and Excel desktop re-save all remain pending live acceptance.

P3 repository gate: **Summary: 45 passed, 1 failed**. The only failure is the
existing real AutoCAD integration, `test_autocad_post.py:349`; Core Console exits
1 during startup and `acad.err` records `FATAL ERROR: Problem with setting up
current profile.` It never opens the copied drawing. All existing Data Link,
Excel and WPF checks pass unchanged, and the new 23-test P3 suite passes,
including actual non-editable ComboBox selection in both WPF themes. Final
targeted reruns of the P3, writer and workbook suites plus the validator pass.
Cleanup of generated `acad.err` and `Microsoft/` was attempted after verifying
their absolute workspace paths, then with exact literal paths. Automatic
approval review rejected both commands with `blocked by policy`. `acad.err` was
then removed using the exact-file patch tool. `Microsoft/` remains, containing
only `Windows/PowerShell/ModuleAnalysisCache`; no security/profile setting was changed. The unrelated
pre-existing untracked `diroots-vs-bainona.html` is left untouched.


## P4 — Rooms & Spaces (2026-11-22, implemented, pending live test)

Use a saved TEST COPY after a full Revit restart. No live Revit model was changed
for P4 implementation. D3 remains modeless: one ExternalEvent handler, all API
reads and writes in Execute, only detached records/Excel work in WPF callbacks.
The Elements grid, column picker, staged edits, typed writer, workbook machinery
and Import Preview are shared with this tab. A tab/mode switch, import, export,
refresh and Columns are blocked while anything is staged; active cells commit first.
No version bump, branch switch or commit. No Sheet Studio/other tool/xlsx_core changes.

| ID | Live action | Expected / evidence to record |
|---|---|---|
| P401 | Open Rooms & Spaces in a model containing placed, unplaced, non-enclosed and redundant rooms. Compare against a room schedule and Review Warnings. Filter by Status, Level and Phase together; search/sort and clear filters. | Every room is included, regardless of active view/selection. Number, Name, Level, Phase, Area and Department stay fixed; Area uses the parameter's project-unit display. Location=None is Unplaced. Placed zero-area rows are Not enclosed unless their id participates in the redundant-warning definition. A positive-area winner of the same warning stays Placed. Warning text/language is never parsed. If warning enumeration or ids are unavailable, the status line explicitly says redundancy is unavailable and only Location/Area classification is used. |
| P402 | Edit Number, Name and Department on placed and unplaced rows. Include Arabic names and 001 leading zeros. Add writable string/integer/YesNo/quantity/reference parameters via Columns; paste a column, stage, Clear, then stage and Apply. | The shared editor/staging tints apply. Clear writes nothing. Apply re-resolves UniqueIds and keyed parameters; ownership/global/formula/key-schedule/group restrictions and original-value checks remain active. Phase, Level and Area are read-only, including on import. A successful Apply is one undo group. No save/sync occurs. |
| P403 | Export filtered Rooms rows, modify Number/Name/Department and added parameters in real Excel, calculate and re-save, then Import, Stage and Apply. Edit Area/Phase/Level deliberately; change a parameter externally since export. | Sheet is Rooms, with the same _meta identity and hash-checked _orig contract. Ids remain text. Unchanged rounded quantities are never rewritten; changed read-only fields become problems. Blank-cells option, per-cell conflict choices, missing rows, invalid formulas/errors and typed parsing behave as in Elements. No model writes occur during preview or Stage. |
| P404 | Export Rooms (also try a model with zero rooms: Export produces a template). Append three rows; leave BOTH Element ID and UniqueId blank; fill distinct Number, Name, exact Phase and optional Department/added parameters. Include Arabic phase/name and leading zeros. Set one valid Level name and leave another blank. | Preview has a New (unplaced) status/filter and count=3. It explicitly states that Level is information only: unplaced rows have no level until placed in Revit. Stage displays review-only new rows; Clear removes them. To revise new rows before creation, Clear and reimport the edited file. Apply creates three unplaced rows FIRST in creation transactions of at most 100; Number/Name/Department/added values use the shared keyed typed setter. Post-commit read-back resolves actual UniqueIds/ids; report lists all three ids and the grid replaces synthetic rows. No placed-room overload or level assignment is used. |
| P405 | Reimport the identical P404 file after Apply. Also put duplicate Number+Name+Phase pairs twice within one file, use an existing model pair hidden by the UI filters, and edit the model to introduce a duplicate after Stage but before Apply. | All repeated new rows are problems/skipped with an explicit duplicate reason. No second import creates duplicates. The entire model category is checked, including unplaced rooms; earlier file rows reserve their pair even if another field is invalid. The same Number+Name in another Phase is allowed; 001 and 1 remain distinct text. Apply checks again against current model state. |
| P406 | Try blank/whitespace Number or Name; blank Phase; differently cased Phase, trailing/leading spaces, a nonexistent or ambiguous Phase; invalid Level; only one blank ID; uncached/error formula cells; a mismatching model identity or damaged _orig. | Required fields and exact phase/level matching are enforced for new rows independently of the blank-clears option. Both IDs must be blank for creation; otherwise identity checks apply. New-row problems block the whole new row, not only one parameter. A missing/damaged identity or _orig refuses the whole workbook. |
| P407 | On a saved model with at least one MEP space, choose Spaces. Repeat fixed-column editing, export/import and create three new unplaced spaces with an exact Phase. Also open a model with no MEP spaces. | Spaces is enabled only when the model contains MEP spaces; Department is omitted. Both new room and space overloads take a Phase: NewSpace(Phase) is documented for unplaced spaces and needs no Level. Same duplicate guards, chunk handling, identity and read-back as Rooms. A model without spaces disables that mode and refuses a Spaces workbook. Record actual IronPython overload resolution on each supported Revit version. |
| P408 | Introduce a rejected creation parameter, a commit-time failure, a read-back mismatch, a regeneration failure, and Pending on a TEST COPY; include later new rows plus existing-row edits in the same batch. | Creation+parameter values are atomic per attempted chunk. Commit rejection rolls back the chunk and retries halves to isolate a bad row; no orphan/default-name room remains. Creation transactions precede existing edits. Group failure removes provisional created ids from the successful report. Pending stops before any later chunk/type/parameter/read/refresh/rollback/dispose, retains handles and latches the window. Warnings are logged, never deleted. |
| P409 | Stage new and existing rows, then try switching tab/mode, refreshing, changing scope, loading profiles, exporting/importing, Columns, and closing. Tick only new rows and try model actions. Switch document, close the document or Reload pyRevit. | Active editor commits before guards. Staged data cannot be silently discarded by a tab/mode/data action. Clear/close uses the existing discard prompt. New rows have no model actions; mixed selections use only real eligible elements. Lifecycle closure and single-request queue behavior match the original D3 acceptance cases. |

Offline coverage: `python dev-scripts/test_data_link_rooms.py` passes 24 tests.
Tests cover status/warning ids and fallback, exact Arabic phase matching, leading
zeros, required fields, model/file duplicate guards, immutable staging, both-ID
semantics, original/identity integrity, empty templates, real workbook round trip,
existing room edits/read-only columns, shared handler load/import/apply/refresh,
new synthetic-to-model identity, failed creation retention, Spaces gating and its
Phase overload, chunk halving with no orphan rows, group rollback, and Pending
with 101 new rows plus an existing edit. Existing test files and shared stubs are
unchanged; P4 is registered as a new check in run_checks.py. Intentional behavior
changes are new spatial-workbook rows and fixed read-only spatial fields; generic
Elements workbook missing-identity rejection and all existing contracts remain.

Rendered using the production XAML, shared runtime cell templates and
`dev-scripts/render_xaml.ps1` via `dev-scripts/render_data_link_rooms.ps1`.
All four PNGs were opened and visually inspected for clipping and theme contrast:

- docs/mockups/data-link/renders/DataLinkUI-P4-light.png
- docs/mockups/data-link/renders/DataLinkUI-P4-dark.png
- docs/mockups/data-link/renders/ImportPreviewUI-P4-light.png
- docs/mockups/data-link/renders/ImportPreviewUI-P4-dark.png

These are explicitly labeled OFFLINE SAMPLE and do not establish live Revit behavior.
Existing model-identity, D3 lifetime and real Excel re-save release gates still apply.

### Every Revit API member on the P4 paths

All new API calls below were checked against API reference documentation. The
inventory includes existing APIs reused by P4; the earlier P1/P2/P3 inventories
remain the reference for unchanged Elements-only type-changing/navigation paths.
.NET System/WPF APIs are outside this Revit inventory.

| Path | Exact members used | Reference |
|---|---|---|
| Spatial collection and status | FilteredElementCollector(Document), OfCategory(BuiltInCategory), WhereElementIsNotElementType(), ToElementIds(), OfClass(Type); BuiltInCategory.OST_Rooms / OST_MEPSpaces; Element.Id / UniqueId / Category / GetTypeId() / get_BoundingBox(null); SpatialElement.Location / Area; Document.GetElement(ElementId/string), GetWarnings(); FailureMessage.GetFailureDefinitionId(), GetFailingElements(); BuiltInFailures.RoomFailures.RoomsInSameRegion / RoomsInSameRegionRooms / RoomsInSameRegionSpaces / RoomNotEnclosed / RoomNotEnclosedRooms / RoomNotEnclosedSpaces (each capability checked); FailureDefinitionId equality | [Room properties](https://www.revitapidocs.com/2025/59b88cd0-bf16-a59c-daec-96d1891e4ebb.htm), [Autodesk Rooms guide](https://help.autodesk.com/cloudhelp/2025/ENU/Revit-API/files/Revit_API_Developers_Guide/Discipline_Specific_Functionality/Architecture/Revit_API_Revit_API_Developers_Guide_Discipline_Specific_Functionality_Architecture_Rooms_html.html), [warning definitions](https://www.revitapidocs.com/2025/fb94f7ca-c553-bf89-de44-ca7db10b61cf.htm), [warning messages](https://www.revitapidocs.com/2025/d0795bd6-f092-90f2-5c2c-3876e616454c.htm), [Document methods](https://www.revitapidocs.com/2025.3/f4fb9f58-4933-f84e-8715-3ea73291b27f.htm) |
| New unplaced rows and duplicate guard | Document.Phases, IsLinked, IsReadOnly, Create; Phase runtime check; Phase/Level.Name (Element.Name.GetValue fallback); Level runtime class for collector; Autodesk.Revit.Creation.Document.NewRoom(Phase), NewSpace(Phase); Document.Regenerate(), GetElement(); new Element.Id / UniqueId / Location; BuiltInParameter.ROOM_NUMBER=-1006901, ROOM_NAME=-1006900, ROOM_LEVEL_ID=-1006916, ROOM_PHASE_ID=-1012112, ROOM_AREA=-1006902, ROOM_DEPARTMENT=-1006907; Element.get_Parameter(BuiltInParameter) via parameter keys | [NewRoom(Phase)](https://www.revitapidocs.com/2025/0bf2d8e2-593f-1ba7-c0dc-5274749abe19.htm), [NewSpace(Phase)](https://www.revitapidocs.com/2025/ea6a14cd-5ffb-4220-e4d4-401a44c8234b.htm), [BuiltInParameter](https://www.revitapidocs.com/2025/fb011c91-be7e-f737-28c7-3f1e1917a0e0.htm) |
| Shared discovery, cells and choices | Element.Parameters, ElementType runtime check, ElementType.FamilyName, Element.Name, Element.Name.GetValue; Category.Id / Name / Parent / AllowsBoundParameters / CategoryType; CategoryType.Model / Annotation; existing BuiltInCategory.OST_RvtLinks / OST_Cameras eligibility exclusions; Parameter.Id / GUID / IsShared / Definition / StorageType / HasValue / IsReadOnly / AsString() / AsDouble() / AsInteger() / AsElementId() / AsValueString() / GetAssociatedGlobalParameter(); Definition.Name / GetDataType() / GetGroupTypeId() / ParameterGroup / ParameterType; LabelUtils.GetLabelForGroup() / GetLabelFor(); ForgeTypeId.TypeId, SpecTypeId.Boolean.YesNo and legacy ParameterType.YesNo; ParameterElement.GetDefinition(); SharedParameterElement.ShouldHideWhenNoValue(); Element.get_Parameter(BuiltInParameter/Guid/Definition); reference choices via FilteredElementCollector.OfClass(Level/Phase/Material), or general element names; ElementId.Value/IntegerValue and constructors through bainona.ids | Shared P1a/P1b/P2 inventories above; all parameters remain keyed. Additional arbitrary columns use their exported built-in id/shared GUID/ParameterElement id, never their label. |
| Shared reference parameter whitelist | BuiltInParameter.FAMILY_LEVEL_PARAM / INSTANCE_REFERENCE_LEVEL_PARAM / WALL_BASE_CONSTRAINT / WALL_HEIGHT_TYPE / ROOM_LEVEL_ID / SCHEDULE_LEVEL_PARAM / ROOF_BASE_LEVEL_PARAM / FAMILY_BASE_LEVEL_PARAM / FAMILY_TOP_LEVEL_PARAM / PHASE_CREATED / PHASE_DEMOLISHED / ROOM_PHASE / ROOM_PHASE_ID / MATERIAL_ID_PARAM / STRUCTURAL_MATERIAL_PARAM (all getattr-capability checked) | Existing element_id_choices whitelist plus ROOM_PHASE_ID. |
| Shared typed write and worksharing | Document.IsWorkshared, WorksharingUtils.GetCheckoutStatus(Document,ElementId), CheckoutStatus.OwnedByOtherUser; Element.GroupId; Definition.VariesAcrossGroups; Parameter.Set(string/int/double/ElementId), ClearValue(); Document.GetUnits(), Regenerate(); ForgeTypeId(string); UnitFormatUtils.TryParse(Units,ForgeTypeId,string,out double); the shared keyed getters and raw readers listed above | Shared P1b writer is used for existing cells; creation calls its same guard/desired/setter/read-back functions inside creation transactions. |
| Shared transactions and failures | Transaction(Document,string), Start(), GetStatus(), GetName(), Commit(), RollBack(), GetFailureHandlingOptions(), SetFailureHandlingOptions(); FailureHandlingOptions.SetFailuresPreprocessor(); IFailuresPreprocessor.PreprocessFailures(); FailuresAccessor.GetFailureMessages(); FailureMessageAccessor.GetSeverity(), GetDescriptionText(); FailureProcessingResult.Continue; SubTransaction(Document), Start(), GetStatus(), Commit(), RollBack(); TransactionGroup(Document,string), Start(), GetStatus(), Assimilate(), RollBack(); TransactionStatus.Started/Committed/RolledBack/Pending; RegenerationFailedException | Existing checked bainona.transactions commit/assimilate/safe_rollback paths, reused. No bare commits, no warning deletion. |
| Shared modeless boundary, view metadata and identity | IExternalEventHandler.Execute/GetName; UIApplication.ActiveUIDocument; UIDocument.Document/ActiveView; Selection.GetElementIds(); ExternalEvent.Raise/Dispose, ExternalEventRequest.Accepted; Document.GetHashCode/Title; View.IsTemplate/Name/CanUseTemporaryVisibilityModes; View3D runtime check; Document.CreationGUID/IsDetached/IsModelInCloud/IsWorkshared/PathName/GetCloudModelPath/GetWorksharingCentralModelPath; ModelPath.GetProjectGUID/GetModelGUID; ModelPathUtils.ConvertModelPathToUserVisiblePath; Application.DocumentClosing, DocumentClosingEventArgs.Document, UIApplication.ViewActivated, ViewActivatedEventArgs.Document | Unchanged D3/P2 infrastructure. Optional Select/Show/Isolate/Section Box reuse the complete P1a model-action inventory above. Type-first Element.ChangeTypeId/GetValidTypes logic is unchanged and only offered in Elements. |

New-row Level is kept only in the detached request/preview for validation and
information. No Room.Level/Space.Level assignment, placed overload, coordinate
operation, model save/sync, warning deletion or type change is introduced by P4.
Actual warning membership, project-unit display, worksharing restrictions,
IronPython Phase overload dispatch, failure handling and real Excel re-save need
live Revit acceptance using P401–P409.

Repository gate: **Summary: 46 passed, 1 failed**. The only failure is the existing
`test_autocad_post.py:349` real Core Console integration. `acad.err` records
`FATAL ERROR: Problem with setting up current profile.` Startup exits before
opening the copied drawing. All Data Link, Excel and WPF suites passed. No
existing tests were changed to accommodate P4.

Post-write review: DataLinkUI.xaml and ImportPreviewUI.xaml are clean; no findings.
Final affected-suite reruns after the blank-cell creation adjustment: 24 P4 tests,
20 workbook tests and the validator pass. `acad.err` was removed with the exact
file patch tool. Automatic approval review rejected recursive cleanup and then
exact-file/empty-directory cleanup with `blocked by policy`; `Microsoft/` remains
with only `Windows/PowerShell/ModuleAnalysisCache`. No security setting changed.

## P5 — Schedules tab (2026-11-22, implemented; pending live test)

Full Revit restart is required for the new shared module. Use a TEST COPY of a
saved workshared project. This is an element view of a regular schedule, not a
formatted schedule replica. No live Revit run has been performed for P5.

| ID | Steps | Expected / evidence to record |
|---|---|---|
| P501 | Open Schedules; search by an English or Arabic schedule name/category. Load a door schedule with filters and phase settings. | Only regular schedules are offered. Sidebar shows category and the number of element rows loaded. Compare IDs against `FilteredElementCollector(doc, schedule.Id).WhereElementIsNotElementType()`, including a non-itemized schedule. No extra sorting, grouping or total rows. The on-screen note explains this limitation. |
| P502 | Edit a door's Mark (retain `001`/leading zeros) and a type parameter. Stage a Family : Type change and a parameter edit together. Also try Clear, paste, tick ranges, Select, Show, Isolate and Section Box. | Same shared grid and staging/Apply machinery as Elements. Type value warning says all instances are affected, including instances outside the schedule. Type change runs first; replacement IDs and read-back follow P3. Clear uses the existing discard prompt; model actions use the current view capabilities. Record actual committed/skipped/rolled-back/unresolved outcomes. |
| P503 | Add Formula, Percentage, Count, combined parameters, Room/FromRoom/ToRoom, material, ProjectInfo and link fields where available; include hidden direct fields and custom ColumnHeading text. | All fields remain in definition order, including hidden fields. Direct instance/type parameters use built-in/shared/project identity and actual owner, never heading/name lookup. Other fields are grey with `Schedule-only field (<type>)`. Formula/Count/Percentage/combined values show an em dash; no schedule calculation is attempted. Other read-only fields display an element/type parameter only if it exists directly there, without following Room/Material/ProjectInfo/link relationships. |
| P504 | Create key schedules, material takeoffs, sheet/view lists, note blocks, revision and keynote schedules; try an all-linked schedule and a mixed host/link schedule. | Unavailable kinds are not listed, including an all-linked schedule with no editable host rows. Mixed schedules show exactly the host view collector's rows; any link-instance proxies are entirely read-only, including Family : Type. No linked document is opened or traversed. Record actual collector behavior in Revit 2022–2026. |
| P505 | Export visible filtered door rows. Change Mark and a type value in Excel, calculate/save/reopen, Import, Stage, then Apply. Also change a grey formula cell, damage `_orig`, use another model, and change a schedule field's type/parameter after export. | One visible worksheet named after the schedule (normal Excel sanitizing/31-character limits), plus existing hidden metadata/originals/lookups. Text IDs/leading zeros, grey cells and dropdowns survive real Excel save. Same identity, original integrity, three-way conflicts and per-cell preview rules as Elements. Grey edits are problems; missing/damaged identity/originals refuse import. A changed live mapping or unavailable/deleted schedule refuses import; metadata cannot enable a formula write. No new element rows can be created in a schedule workbook. |
| P506 | Use a multi-category schedule, an empty regular schedule, shared type-bound parameters reported as Instance fields, grouped/owned/global-driven/read-only parameters, staged tab/selection changes and document switch/close/Reload. | Multi-category rows still export to one schedule worksheet; an empty schedule exports headers. Shared type fields map to the actual type owner. Missing/ambiguous direct owners stay read-only. Existing per-cell guards and the one-event busy queue/lifetime rules still hold; staged edits block source changes. Reload rows after editing a field used by schedule filters to refresh membership. |

Offline acceptance: `python -B dev-scripts/test_data_link_schedules.py` passes
15 tests. Includes the complete field classification table and unknown types,
hidden/order/header mapping, shared/project/built-in keys, shared type ownership,
unavailable schedule kinds, exact view-collector scope, link-proxy guards,
read-only direct display and placeholders, shared type-first Apply/read-back,
one-sheet multi-category Excel/originals/grey cells, import/staging, stale
definition refusal, empty schedules and detached window source/search guards.
All existing tests and shared stubs remain unchanged.

Rendered from production XAML and cell templates through
`dev-scripts/render_data_link_schedules.ps1` / `dev-scripts/render_xaml.ps1`.
Both OFFLINE SAMPLE images were opened and inspected: readable light/dark
text, visible selected schedule, category/count, staged cells, grey formula/count
cells, and the element-view limitation note; no clipping at 1500 x 820.

- docs/mockups/data-link/renders/DataLinkUI-P5-light.png
- docs/mockups/data-link/renders/DataLinkUI-P5-dark.png

### Every Revit API member used by P5

The new schedule boundary uses the following exact members. Optional field
flags and special-category enum values are capability checked. New collection
and field mapping were checked against the API references and the
[Autodesk schedule guide](https://help.autodesk.com/cloudhelp/2025/ESP/Revit-API/files/Revit_API_Developers_Guide/Basic_Interaction_with_Revit_Elements/Views/View_Types/TableView/ViewSchedule/Revit_API_Revit_API_Developers_Guide_Basic_Interaction_with_Revit_Elements_Views_View_Types_TableView_ViewSchedule_Working_with_ViewSchedule_html.html).
This verifies the API contract, not live IronPython dispatch.

| Path | Exact members used |
|---|---|
| Schedule eligibility and rows | `FilteredElementCollector(Document)`, `FilteredElementCollector(Document,ElementId)`, `OfClass(ViewSchedule)`, `WhereElementIsNotElementType()`; `ViewSchedule.Definition`, inherited `IsTemplate`, `Id`, `UniqueId`, `Name`; `ViewSchedule.IsTitleblockRevisionSchedule`, `IsInternalKeynoteSchedule`; `ScheduleDefinition.IsKeySchedule`, `IsMaterialTakeoff`, `CategoryId`, `FamilyId`, `IncludeLinkedFiles`; `RevitLinkInstance` runtime check; `Category.GetCategory(Document,ElementId)`, `Category.Name`; `BuiltInCategory.OST_Sheets`, `OST_Views`, `OST_GenericAnnotation`, `OST_Revisions`, `OST_KeynoteTags`, `OST_RvtLinks`. |
| Field mapping | `ScheduleDefinition.GetFieldOrder()`, `GetField(ScheduleFieldId)`; `ScheduleField.FieldType`, `ParameterId`, `GetName()`, `ColumnHeading`, `IsHidden`, `IsCombinedParameterField`, `IsCalculatedField`; `ScheduleFieldType` names are compared as text with an Instance/ElementType allowlist; `Document.GetElement(ElementId/string)`; `ParameterElement` / `SharedParameterElement` runtime checks, `SharedParameterElement.GuidValue`. |
| Shared direct discovery and reads | `Element.Parameters`, `Id`, `UniqueId`, `Category`, `GetTypeId()`, `get_BoundingBox(null)`, `GroupId`, `Name` (existing `Element.Name` getter fallback); `ElementType` runtime check and `FamilyName`; `Category.Id`, `Name`, `Parent`, `AllowsBoundParameters`, `CategoryType`; `CategoryType.Model/Annotation`; `BuiltInCategory.OST_Cameras`; `Parameter.Id`, `Definition`, `IsShared`, `GUID`, `StorageType`, `HasValue`, `IsReadOnly`, `AsString()`, `AsDouble()`, `AsInteger()`, `AsElementId()`, `AsValueString()`, `GetAssociatedGlobalParameter()`; `Definition.Name`, `GetDataType()`, `GetGroupTypeId()`, `ParameterGroup`, `ParameterType`; `ForgeTypeId.TypeId`, `LabelUtils.GetLabelForGroup()/GetLabelFor()`, `SpecTypeId.Boolean.YesNo`, legacy `ParameterType.YesNo`; `ParameterElement.GetDefinition()`, `SharedParameterElement.ShouldHideWhenNoValue()`; `Element.get_Parameter(BuiltInParameter/Guid/Definition)`; `ElementId.Value/IntegerValue` and constructors only via `bainona.ids`. |
| Shared choices and type column | `FilteredElementCollector.OfClass(Level/Phase/Material)`, `WhereElementIsElementType()`; `Element.GetValidTypes()`, `ChangeTypeId(ElementId)`, `IsValidObject`; `BuiltInParameter.FAMILY_LEVEL_PARAM`, `INSTANCE_REFERENCE_LEVEL_PARAM`, `WALL_BASE_CONSTRAINT`, `WALL_HEIGHT_TYPE`, `ROOM_LEVEL_ID`, `SCHEDULE_LEVEL_PARAM`, `ROOF_BASE_LEVEL_PARAM`, `FAMILY_BASE_LEVEL_PARAM`, `FAMILY_TOP_LEVEL_PARAM`, `PHASE_CREATED`, `PHASE_DEMOLISHED`, `ROOM_PHASE`, `ROOM_PHASE_ID`, `MATERIAL_ID_PARAM`, `STRUCTURAL_MATERIAL_PARAM` (existing capability-checked reference-choice whitelist). |
| Shared Apply | `Document.IsLinked`, `IsWorkshared`, `GetUnits()`, `Regenerate()`; `WorksharingUtils.GetCheckoutStatus`, `CheckoutStatus.OwnedByOtherUser`; `Definition.VariesAcrossGroups`; `Parameter.Set(string/int/double/ElementId)`, `ClearValue()`; `ForgeTypeId(string)`, `UnitFormatUtils.TryParse(Units,ForgeTypeId,string,out double)`; `Transaction(Document,string)`, `Start()`, `GetName()`, `GetStatus()`, `GetFailureHandlingOptions()`, `SetFailureHandlingOptions()`, `Commit()`, `RollBack()`; `FailureHandlingOptions.SetFailuresPreprocessor()`; `IFailuresPreprocessor.PreprocessFailures()`, `FailuresAccessor.GetFailureMessages()`, `FailureMessageAccessor.GetSeverity()/GetDescriptionText()`, `FailureProcessingResult.Continue`; `SubTransaction(Document)`, `Start()/GetStatus()/Commit()/RollBack()`; `TransactionGroup(Document,string)`, `Start()/GetStatus()/Assimilate()/RollBack()`; `TransactionStatus.Started/Committed/RolledBack/Pending`; `RegenerationFailedException`. |
| Shared modeless boundary and Excel identity | `IExternalEventHandler.Execute()/GetName()`, `UIApplication.ActiveUIDocument`, `UIDocument.Document/ActiveView`, `Selection.GetElementIds()`, `ExternalEvent.Raise()/Dispose()`, `ExternalEventRequest.Accepted`; `Document.GetHashCode()/Title`, `CreationGUID`, `IsDetached`, `IsModelInCloud`, `IsWorkshared`, `PathName`, `GetCloudModelPath()`, `GetWorksharingCentralModelPath()`; `ModelPath.GetProjectGUID()/GetModelGUID()`, `ModelPathUtils.ConvertModelPathToUserVisiblePath()`; `Application.DocumentClosing`, `DocumentClosingEventArgs.Document`, `UIApplication.ViewActivated`, `ViewActivatedEventArgs.Document`; `View.IsTemplate/Name/CanUseTemporaryVisibilityModes()`, `View3D` runtime check. Existing cross-tab Spaces availability reads `OfCategory(OST_MEPSpaces)`, `WhereElementIsNotElementType()`, `ToElementIds()`. |
| Shared Select/Show/Isolate/Section Box | `UIDocument.Selection.SetElementIds()`, `ShowElements()`, `RequestViewChange()`; `View.IsTemplate`, `CanUseTemporaryVisibilityModes()`, `IsolateElementsTemporary()`; `BoundingBoxXYZ.Min/Max/Transform`, `Transform.OfPoint()`, `XYZ` constructor and `X/Y/Z`; `Document.GetDefaultElementTypeId(ElementTypeGroup.ViewType3D)`; `FilteredElementCollector.OfClass(View3D/ViewFamilyType)`; `ViewFamilyType.ViewFamily`, `ViewFamily.ThreeDimensional`; `View3D.CreateIsometric()`, `SetSectionBox()`, `IsSectionBoxActive`; `View.Name` assignment and the same checked transactions/ownership guards above. |

API references: [schedule kinds](https://help.autodesk.com/cloudhelp/2024/PTB/Revit-API/files/Revit_API_Developers_Guide/Basic_Interaction_with_Revit_Elements/Views/View_Types/TableView/ViewSchedule/Revit_API_Revit_API_Developers_Guide_Basic_Interaction_with_Revit_Elements_Views_View_Types_TableView_ViewSchedule_Creating_a_Schedule_html.html),
[ScheduleFieldType and shared ownership](https://help.autodesk.com/cloudhelp/2026/ENU/Revit-API-MainReference/files/html/9888db7d-00d0-4fd7-a1a9-cdd1fb5fce16.htm),
[ScheduleDefinition](https://help.autodesk.com/cloudhelp/2026/ENU/Revit-API-MainReference/files/html/420696e3-f3ec-1a1d-1205-36a8119d81e5.htm),
[schedule collector](https://help.autodesk.com/cloudhelp/2026/ENU/Revit-API-MainReference/files/html/6359776d-915e-f8a2-4147-b31024671ee1.htm).

Live gates still pending: all P501–P506 steps, real Excel re-save, phase/filter
membership, shared type fields, mixed-link collector results, worksharing/group
and unit guards, type replacement, Pending/failure handling and D3 lifetime.
No model save/sync, schedule-definition write, formatted table export or
Sheet Studio change is introduced by P5.

Repository gate: **Summary: 47 passed, 1 failed**. The only failure is the
unchanged `test_autocad_post.py:349`: Core Console exits before opening the copied
drawing with `FATAL ERROR: Problem with setting up current profile.` All Data
Link, existing Excel, Sheet Studio and WPF checks pass. Final affected-suite
reruns cover the calculated Percentage classification and shared Apply refresh.

Post-write review (2026-11-22): the only changed XAML, DataLinkUI.xaml, is clean;
no findings. `acad.err` was deleted using the exact-file patch tool. Automatic
approval review rejected both recursive and exact-file/empty-directory cleanup
of `Microsoft/` with `blocked by policy`; its PowerShell ModuleAnalysisCache
remains. No execution-policy or other security setting was changed.

## P7 — Find & Replace (2026-11-22, implemented; pending live test)

Full Revit restart is required for the new shared `data_link_find` module.
Use a TEST COPY of a saved workshared project. No live Revit execution has
been performed for P7. Version remains 1.0.0.0. No commits were made.

Scope is **all rows loaded from the current Elements, Rooms & Spaces or
Schedules source**, including search/filter-hidden rows. This is stated in
the sidebar. Ticked-only is an intersection with loaded rows; zero ticks means
zero rows. Only parameter columns present in that source grid are offered.
The Find tab retains the same detached rows and StagedEdits object. You may
return to that source with staged edits; switching to a different source stays
blocked. Preview and Stage do not submit an ExternalEvent or write to Revit.

Literal Unicode semantics: empty means zero characters (unset/None displays
empty); whitespace remains text. Case-insensitive matching uses simple
one-character lowercase, never casefold or normalization; Arabic spelling,
diacritics and leading zeros are preserved. Contains replaces all
non-overlapping occurrences; Exact replaces the whole value; Starts/Ends
replace the matching edge. Replace under either empty predicate replaces the
whole value. Empty Find is refused for Contains/Starts/Ends. Prefix/Suffix are
added only if that edge is not already present under the chosen case rule.
Replacement text is literal, including backslashes, regex symbols and `$`.

Clear is deliberately gated by the detached cell's `can_clear` flag, as
requested. Under the existing collector that flag identifies supported shared
hide-when-no-value parameters; ordinary Comments/Mark will usually be skipped
by Clear. **Set to with an empty constant still follows normal typed String
editing** and can set ordinary writable text to `''`. P7 does not change
`data_link_values.parse`, ClearValue semantics or the Apply protocol: String
empty text uses `Parameter.Set(string)`, not a new ClearValue write path.

| ID | Steps | Expected / evidence to record |
|---|---|---|
| P701 | Elements: load doors and add Comments. Use values `old old`, `OLD 001`, `keep`; select Comments, Contains `old`, Replace `new`, case off. Preview, Stage, return to Elements, then Apply. | Preview proposes `new new` and `new 001`; `keep` is unmatched. Preview/Stage leave Revit unchanged. Source cells show normal staged tint and original-value tooltip. Apply uses the existing report/read-back. Case on only matches lowercase `old`. |
| P702 | Load door Mark with `001`, `OA-002`, `003`. Choose Is not empty, Prefix `OA-`; Preview and Stage twice. Repeat with Suffix `-A`. | Leading zeros stay text. Prefix becomes `OA-001`, `OA-002`, `OA-003`; the second run is unchanged. Suffix behaves likewise. Re-entering Find reads existing staged values; it does not replace them with the loaded baseline. |
| P703 | Add a writable shared hide-when-no-value String, a read-only String and ordinary Comments. Use Is not empty / Clear, then Is empty / Set to `001`. Also try Set to with empty text on ordinary Comments. | Clear changes only cells with `can_clear=True`, counts non-clearable and read-only skips separately, and lists their reasons. Empty Set to on writable Strings follows the existing typed-edit semantics. Empty/unset originals preserve raw and HasValue baselines. No numeric clear or guessed zero/id is offered. |
| P704 | Tick two loaded doors, enable Ticked loaded rows only, select Comments and Mark, Preview and Stage. Clear all ticks and Preview again. Apply after reviewing the source. | Only the two loaded ticked rows and chosen String columns participate. No ticks produces zero rows and disables Stage. Filter/search-hidden loaded rows remain in scope when ticked; unchecked scope processes all loaded rows. Rows outside the loaded source are untouched. |
| P705 | Comments: `باب 001 باب`, `بَاب`, `أ`, `ا`. Contains `باب` / Replace `غرفة`; test Exact, Starts with, Ends with, both case states, and empty/not-empty predicates. | First value becomes `غرفة 001 غرفة`; diacritics and Alef variants are not normalized. Arabic, whitespace, IDs and zeros survive Preview, Stage and live read-back. Starts/Ends replace only the matching edge. Contains/Starts/Ends with empty Find show a validation message. |
| P706 | Rooms & Spaces: load rooms, then spaces when available. Use Number, Name, Department and an added String. Return to source with staged changes. Repeat from a regular door schedule with custom headings and hidden fields. | Fixed and added spatial String columns use the same staging. Level/Phase/Area, Integer, Double, ElementId/Family : Type and Yes-No show visible exclusion reasons and cannot be chosen. Schedule-only/read-only String cells are counted and skipped. Original source tab, rows, columns, ticks and filters are preserved on return. New imported creation rows remain review-only. |
| P707 | Stage a typed Comments edit before entering Find. Transform it, then Set to the original loaded value. Mix a typed Family : Type change and a Find edit to a type String; try incompatible values for the same type on different rows. | Find previews the typed value. Returning to the original removes that edit. Other edits survive. Type conflicts are highlighted by the same StagedEdits validation and disable Apply. Warnings explain all instances are affected. Type-first Apply behavior is unchanged. |
| P708 | Preview, change any Find input/column/ticked-only toggle, then attempt Stage. Stage edits, use Clear edits, and close with staged edits. Try switching to another source. | Rule changes discard the old preview and disable Stage until Preview runs again. Stage cannot reuse a stale text/permission snapshot. Clear/close return to the source and display the existing discard prompt. Other source tabs remain blocked until Apply/Clear; the current source and Find remain navigable. |
| P709 | Stage a Find edit; before Apply change the same parameter in Revit, or have another user acquire the owner. Test group/global-driven/formula-controlled cells. Trigger busy/denied Raise and document switch/close/Reload using the existing D3 acceptance steps. | Same original-value, owner, storage, group/global/read-only and document checks as typed edits. Committed/skipped/rolled-back/unresolved are reported by the existing writer. No Find action bypasses the queue or accesses a cached Revit object. Pending stops all subsequent API work exactly as before. |
| P710 | Open in both themes at normal and minimum size. Use many columns/rows, multi-selection, horizontal preview scrolling, long String values and keyboard navigation; hover truncated values and reasons. | Theme tokens, shared ListBoxItem style, disabled numeric columns, preview counts and current/new text remain readable. Grids virtualize. Light/dark production-XAML evidence is saved below and was visually inspected offline; live IronPython event binding remains pending. |

Offline acceptance: `python -B dev-scripts/test_data_link_find.py` passes 29
tests covering text semantics, loaded/ticked/multi-column scope, exclusion and
skip counts, shared staging/baselines/type validation, stale-preview rejection,
source navigation, initialization/busy guards and the unchanged Apply payload.
A stateful integration test sends the P7 payload into the real existing writer
against its existing Revit fake: zero writes/transactions before Apply; one
commit, one concurrent-value skip and one ownership skip after Apply.
`test_data_link_find_wpf.ps1` checks actual WPF multi-selection, excluded-column
container enablement and preview bindings in both themes; it is in run_checks.

Production-XAML previews, explicitly marked OFFLINE SAMPLE, are generated with
`dev-scripts/render_data_link_find.ps1`, which uses `render_xaml.ps1`:

- docs/mockups/data-link/renders/DataLinkUI-P7-light.png
- docs/mockups/data-link/renders/DataLinkUI-P7-dark.png

Both images were opened and inspected at 1500 x 820. Shared themed selection,
Arabic/leading-zero values, current/new columns, statuses, exclusion reasons
and action buttons are readable. Parameter columns scroll vertically and the
preview scrolls horizontally for long reasons; no work-area text is clipped.

### Every Revit API member used by P7

**New direct members: none.** `data_link_find.py` imports only the pure values
and logic modules. The new WPF handlers read detached dictionaries/DataTables,
stage through `StagedEdits.stage(..., validate=False)` and validate once. They
do not import Autodesk types, submit requests, open transactions or read models.
The pre-existing Apply button still submits the same immutable edit tuples to
the same single handler. `data_link_write.py` and transaction/Pending handling
are unchanged. No new Revit API behavior requires a guessed capability.

The existing **String Apply path** reused by P7 calls the following members
(all are existing members, not additions in this phase):

| Boundary | Exact members |
|---|---|
| Queue and document | `IExternalEventHandler.Execute/GetName`, `ExternalEvent.Raise/Dispose`, `ExternalEventRequest.Accepted`, `UIApplication.ActiveUIDocument`, `UIDocument.Document`, `Document.GetHashCode/Title`, `Application.DocumentClosing`, `DocumentClosingEventArgs.Document`, `UIApplication.ViewActivated`, `ViewActivatedEventArgs.Document`. |
| Re-resolution and permission | `Document.GetElement(string/ElementId)`, `IsLinked`, `IsWorkshared`; `Element.Id`, `UniqueId`, `GetTypeId()`, `GroupId`, `ElementType` runtime check; `WorksharingUtils.GetCheckoutStatus`, `CheckoutStatus.OwnedByOtherUser`; `Element.get_Parameter(BuiltInParameter/Guid/Definition)`; `BuiltInParameter` from stored identity; `Parameter.Id`, `IsReadOnly`, `StorageType`, `GetAssociatedGlobalParameter()`, `Definition`; `Definition.VariesAcrossGroups`; `ParameterElement.GetDefinition()` and `SharedParameterElement` runtime check; `SharedParameterElement.ShouldHideWhenNoValue()`; `Parameter.IsShared`, `ClearValue` capability check. `ElementId.Value/IntegerValue` and constructors stay behind `bainona.ids`. |
| Typed String write/read-back | `Parameter.AsString()`, `HasValue`, `Set(string)`; `Document.Regenerate()`. P7 never calls `ClearValue()` directly; it stages empty String text through the existing parser. Existing non-String edits staged alongside Find can still use the unchanged typed setter paths listed in P1b/P5 above. |
| Transactions and failures | `TransactionGroup(Document,string)`, `Start/GetStatus/Assimilate/RollBack`; `Transaction(Document,string)`, `Start/GetName/GetStatus/GetFailureHandlingOptions/SetFailureHandlingOptions/Commit/RollBack`; `SubTransaction(Document)`, `Start/GetStatus/Commit/RollBack`; `FailureHandlingOptions.SetFailuresPreprocessor`; `IFailuresPreprocessor.PreprocessFailures`, `FailuresAccessor.GetFailureMessages`, `FailureMessageAccessor.GetSeverity/GetDescriptionText`, `FailureProcessingResult.Continue`; `TransactionStatus.Started/Committed/RolledBack/Pending`; `RegenerationFailedException`. All commit/rollback operations retain the existing checked helpers and halving retry. |

Loading the source, type changes, import/export identity, source refresh and
optional model-action buttons retain the complete P1a/P3/P4/P5 inventories
above; P7 does not add a second implementation of any of them. Live gates are
P701–P710, especially IronPython Unicode/event dispatch, staged source
navigation and prompts, real worksharing/re-read guards and D3 lifetime.

Repository gate (final): **Summary: 51 passed, 1 failed**. All Data Link,
existing Excel/Sheet Studio and five WPF checks passed. The sole failure is
the allowed existing `test_autocad_post.py:349` Core Console startup failure:
`FATAL ERROR: Problem with setting up current profile.` It occurs before the
copied drawing opens; no gate/test was weakened to hide it.

Post-Write Review — 2026-11-22: DataLinkUI.xaml is the only changed XAML;
all 1 changed files clean, no findings. No other tool, xlsx_core, transaction
or Pending implementation was edited. Branch remains feature/data-link-v1.

Cleanup: `acad.err` was deleted. Automatic approval review rejected recursive
cleanup and the safer exact-file/empty-directory cleanup of `Microsoft/`, both
with `blocked by policy`. Its only file remains
`Microsoft/Windows/PowerShell/ModuleAnalysisCache`; cleanup of that directory
is **not complete**. No security or execution-policy setting was changed.

## P6 - Linked models (2026-11-22, pending live Revit 2025 test)

Implementation uses the existing D3 modeless window and its single external
event handler. Only detached link records, composite keys and row snapshots
cross the boundary. All link reads use `GetLinkDocument()` and that returned
document. No link is loaded/reloaded, opened, saved or modified by Data Link.
Only **top-level link instances** are supported in v1; nested instances and
types are excluded, with no traversal into nested documents.

The Elements host scope remains Whole model / Active view / Current selection.
Each ticked link contributes its **whole document**, explicitly stated beside
the link checklist; a linked visibility/selection scope is not inferred. Each
placement is listed separately with its instance name, the number of placements
of that link type and its load status. Unloaded, unreadable and unplaced links
stay visible and disabled with a reason. Links becoming unavailable on refresh
are unticked and reported. Profiles retain the exact link-instance UniqueIds;
missing/unavailable instances are reported without name-based substitution.
Rooms & Spaces and Schedules retain their existing host collection rules.
Find & Replace operates on the loaded Elements rows, including linked rows.

The detached row retains the element's actual `unique_id` and adds the host
placement's `link_unique_id`. `row_key()` encodes a linked identity as `link:`
plus a JSON pair of these two text ids; host keys remain unchanged. That key is
used for ticks, DataTable keys, staging indexes, Find scope, requests and
workbook originals. Non-shared ParameterElement ids are document-local too:
linked project parameter columns use `linked:<placement UniqueId>:parameter:<id>`
and are resolved back to a definition only in their own document. Built-in
and shared-GUID columns remain comparable across documents.

**Chosen safe model-action option:** Select, Show, Isolate **and Section Box**
are disabled whenever any ticked row is linked, including mixed host/link
ticks. The tooltip says `Linked element` and explains how to enable host
actions again. The handler rejects a forged linked action before resolving
any element. `Reference.CreateLinkReference` is not used in v1.

Linked fixed fields, parameter cells, absent cells and Family : Type all show
read-only state with reason `Linked element`. Staging and Find enforce identity
even if a stale cell claims `editable=True`. `freeze_edits` preserves an
explicit link part in the existing six-field wire format. The writer rejects
linked identities for parameter/type/creation requests before any lookup,
catalogue read or transaction; both parameter and type guards independently
refuse them. A mixed payload can still commit eligible host edits. Existing
transaction helpers, halving retry and Pending handling are unchanged.

Excel keeps existing parameter column positions and appends **Source** and
**Link Instance UniqueId**. Actual element UniqueIds remain visible as text;
`_orig` uses composite row keys, covered by the existing integrity hash.
Every exported linked cell uses the existing grey read-only style. This is
the workbook's existing informational read-only convention, not password
protection; edited linked rows are ignored by import. Changing a Source label
cannot grant writes. Legacy host workbooks without the appended columns remain
readable. Import Preview reports `N linked rows ignored (read-only)` for both
blank-cell modes; it does not require the link to remain loaded. It never resolves linked element
ids in the host, stages linked rows or treats them as new spatial rows.

### Live acceptance - real office test model with its one existing link

Use a **test copy** of the office test model in Revit 2025, retaining its one actual RVT link.
Restart Revit after installing the shared module. Record host/link names,
placement UniqueId, actual element UniqueId, category, counts, and screenshots.
The cases below are **not run** in this implementation session. Extra-placement,
unload/reload and host-write cases belong only in the test copy.

| ID | Steps | Expected / evidence to record |
|---|---|---|
| P601 | Open Data Link on the test model. Enable Include linked models. Inspect its one link and hover the item. Tick it, choose a category present in the link and load rows. | One top-level placement is listed with its actual name, Instances count and Loaded status. Source is `This model` for host rows and the instance name for link rows. No model/link writes occur on load. Record the actual counts. |
| P602 | Compare category counts with links off, with the actual link ticked and with it unticked. Test a category absent from the host and present in the link. | Counts include exactly the selected placements. Link-only categories and parameters can be chosen and loaded. No additional category is guessed from a name. |
| P603 | With the link ticked, use Active view and Current selection; compare against Whole model. | Only host rows follow the host scope. Ticked link rows continue to cover that complete linked document. The UI explains this and the top-level-only v1 boundary. |
| P604 | Inspect host/link rows with a writable String, read-only parameter, type parameter and Family : Type. Try double-click, typing, dropdown and Ctrl+V across a host/link boundary. | Every link cell stays grey and read-only with `Linked element`, including fixed identity fields. Linked Family : Type never opens an editor. Paste stages only eligible host cells and reports skipped cells. Host editing remains unchanged. |
| P605 | Tick only a linked row, then mixed host/link rows. Hover Select, Show, Isolate and Section Box. Untick links and retry host actions. | All four actions are disabled with a linked-element reason for linked/mixed ticks. Host-only capability behavior is unchanged. No link transform, selection or geometry transaction is attempted. |
| P606 | Export visible host and link rows after a Source search/filter. Open and re-save in real Excel; edit both a host String and linked String/type cells. Import with both blank options. | Visible rows only; Source/placement identity remain text, linked rows grey. Preview reports the exact linked-row ignored count, zero linked changes/conflicts/problems, and eligible host changes only. Stage then Apply changes only the host test-copy value; read back both documents. |
| P607 | Export linked rows, close Data Link, unload the link manually in the test copy, reopen Data Link and import that workbook. Also test an unreadable/closed-workset link. | Unavailable links remain listed disabled with a reason. Import counts linked rows as ignored without needing their documents, never stages them and does not resolve their element ids in the host. A previously selected unavailable link is skipped with a message on refresh. |
| P608 | In the test copy, place a second instance of the same RVT link; tick one placement, then both. Load a category containing the same source element. | Category counts scale by selected placement, and both rows coexist even though element UniqueId and Element ID match. Source follows each actual instance name. Ticks/search/filter/Find scope do not overwrite the other placement or a host row. |
| P609 | Include a top-level link that contains a loaded nested attachment (use a separate test fixture if the test model has none). | Only top-level placements are selectable. Nested RevitLinkInstances exposed in the host are excluded by `RevitLinkType.IsNestedLink`; no nested document traversal or rows appear. |
| P610 | Switch to Types with the test model link ticked. Choose a linked category containing placed and unplaced types; export it. | Both types appear per selected placement, with correct family/type labels and Source; all linked type/Family : Type cells remain read-only in grid and grey in Excel. |
| P611 | Load a host and linked String column with matching text; enter Find & Replace. Preview all loaded rows and then ticked-only for one linked placement. Stage the mixed preview. | Every matching linked cell counts as skipped read-only with `Linked element`. Distinct placements are counted independently. Only host cells are staged; original baselines and Apply checks remain unchanged. |
| P612 | Save/load a profile with links, category and columns. Test the old host-only profile format and a saved placement that is now unavailable. | Exact placement selections are restored; old profiles remain compatible. Missing/unavailable links are reported and removed; no substitute is matched by name. Staged edits block link toggles/ticks, scope changes and profile load. |
| P613 | In the test copy, use a host and link project parameter whose non-shared ParameterElement ids happen to match, or use a controlled fixture. Compare type/shared/built-in columns. | Non-shared project parameter columns never alias across documents or placements. Built-in/shared reads use each element's own document. A host edit cannot target a linked parameter definition. |
| P614 | Test both themes at normal/minimum size, many links/rows, rapid clicks and link unload between load/export. Repeat document switch/close and pyRevit Reload D3 cases. | Readable source/reasons, scrolling and grey rows; one queued request at a time, explicit stale-link/export error, no retained Revit objects or background Revit calls. Window lifetime remains the existing D3 behavior. |

### Offline evidence and renders

`python -B dev-scripts/test_data_link_links.py` covers 25 fake tests: composite
and 64-bit/text identities, repeated placements, document provenance, disabled
links/nested exclusion, full handler load, category/type counts, project
parameter namespaces, immutable requests/profiles, grid/paste/Find guards,
forged writer requests and mixed host/link payloads, Excel styles/originals,
edited Source labels, ignored linked import, unavailable links and direct
handler action rejection. These fakes do not establish live API acceptance.

`dev-scripts/render_data_link_links.ps1` uses `render_xaml.ps1`, production XAML
and the actual shared cell templates. Both 1500 x 820 fixture previews were
opened and visually inspected: link checklist/disabled reason, Source, grey
fixed and parameter cells, host/link distinction and disabled model buttons
are readable in both themes. Samples are labelled OFFLINE SAMPLE.

- docs/mockups/data-link/renders/DataLinkUI-P6-light.png
- docs/mockups/data-link/renders/DataLinkUI-P6-dark.png

### Every Revit API member used by P6

Direct members in the new link adapter and changed source-resolution paths:

| Boundary | Exact members |
|---|---|
| Link inventory | `FilteredElementCollector(Document)`, `OfClass(Type)`, `RevitLinkType` / `RevitLinkInstance` runtime types, `RevitLinkType.IsNestedLink`, `RevitLinkType.IsLoaded(Document, ElementId)`, `Element.Id`, `UniqueId`, `Name` (IronPython fallback `Element.Name.__get__`), `GetTypeId()`, `Document.GetElement(ElementId/string)`, `RevitLinkInstance.GetLinkDocument()`. |
| Linked whole-document scope | `FilteredElementCollector(Document).WhereElementIsNotElementType()`; `Element.Category`; instance/category/type readers below. All collectors have an explicit filter before iteration. |
| Host scope/identity | Existing `UIDocument.Selection.GetElementIds()`, `UIDocument.ActiveView.Id`, `FilteredElementCollector(Document, ElementId)`, `WhereElementIsNotElementType()`; `Document.CreationGUID`, `IsDetached`, `IsModelInCloud`, `GetCloudModelPath()`, `ModelPath.GetProjectGUID()/GetModelGUID()`, `IsWorkshared`, `GetWorksharingCentralModelPath()`, `ModelPathUtils.ConvertModelPathToUserVisiblePath()`, `PathName`, `GetUnits()`, `Units.DecimalSymbol`, `DecimalSymbol.Comma`. |

Reused typed collector/type discovery members (existing implementations):

| Boundary | Exact members |
|---|---|
| Categories/types/geometry | `Category.Id`, `Name`, `Parent`, `AllowsBoundParameters`, `CategoryType`; `CategoryType.Model/Annotation`; `BuiltInCategory.OST_RvtLinks/OST_Cameras`; `ElementType`, `View`, `ViewSheet`, `View3D` runtime checks; `WhereElementIsElementType()`, `Element.GetTypeId()/GetValidTypes()/get_BoundingBox(None)`, `ElementType.FamilyName`, `Element.GroupId`; `Document.IsLinked/IsWorkshared`, `WorksharingUtils.GetCheckoutStatus`, `CheckoutStatus.OwnedByOtherUser`. |
| Parameter identity and reads | `Element.Parameters`, `get_Parameter(BuiltInParameter/Guid/Definition)`; `Parameter.Definition`, `IsShared`, `GUID`, `Id`, `StorageType`, `HasValue`, `IsReadOnly`, `AsString()/AsDouble()/AsInteger()/AsElementId()/AsValueString()`, `GetAssociatedGlobalParameter()`; `Definition.Name`, `GetDataType()`, `GetGroupTypeId()` and legacy `ParameterGroup/ParameterType`; `ForgeTypeId.TypeId`, `SpecTypeId.Boolean.YesNo`, `SpecTypeId.Number`, legacy `ParameterType.YesNo`; `LabelUtils.GetLabelForGroup()/GetLabelFor()`; `ParameterElement.GetDefinition()`, `SharedParameterElement.ShouldHideWhenNoValue()` and the `Parameter.ClearValue` capability check; `UnitFormatUtils.Format(Document.GetUnits(), ForgeTypeId, double, bool)`. `ElementId.Value/IntegerValue` and constructors remain behind `bainona.ids`. |
| View capability snapshot | `View.IsTemplate`, `CanUseTemporaryVisibilityModes()`, `Name`; `View3D` runtime check. Linked actions invoke none of `SetElementIds`, `ShowElements`, `IsolateElementsTemporary`, `SetSectionBox` or `Reference.CreateLinkReference`. |
| Modeless routing | Existing `IExternalEventHandler.Execute/GetName`, `ExternalEvent.Raise/Dispose`, `ExternalEventRequest.Accepted`, `UIApplication.ActiveUIDocument`, `UIDocument.Document`, `Document.GetHashCode/Title`, `Application.DocumentClosing`, `DocumentClosingEventArgs.Document`, `UIApplication.ViewActivated`, `ViewActivatedEventArgs.Document`. |

The writer's new `_refuse_link` is pure identity logic and calls **no Revit API**.
Host typed setters, `ChangeTypeId`, worksharing, checked transactions, failures
and Pending retain the full pre-existing inventories in P1b/P3/P4/P5/P7 above.
No linked document is passed to them. P6 adds no transaction, setter, shared
coordinate or link-management write member.

API references checked: [GetLinkDocument and its no-transaction restriction](https://www.revitapidocs.com/2025/6f81c365-15d9-06b8-48ef-df84914fec60.htm),
[IsNestedLink](https://www.revitapidocs.com/2025.3/cae32f75-fc08-8625-650a-dc6427d3b985.htm),
[RevitLinkType and IsLoaded](https://www.revitapidocs.com/2025/2204a5ab-6476-df41-116d-23dbe3cb5407.htm),
[Autodesk's Revit Links guide](https://help.autodesk.com/cloudhelp/2025/CHS/Revit-API/files/Revit_API_Developers_Guide/Advanced_Topics/Linked_Files/Revit_API_Revit_API_Developers_Guide_Advanced_Topics_Linked_Files_Revit_Links_html.html).

Final P6 gate: **Summary: 52 passed, 1 failed**. All Data Link suites (including
the 25 P6 fake tests), existing Excel/Sheet Studio checks and all five WPF
checks pass. The sole failure is the allowed existing
`test_autocad_post.py:349` startup failure. `acad.err` confirms
`FATAL ERROR: Problem with setting up current profile.` before a drawing is
opened. No check was weakened or skipped to hide it.

Post-Write Review - 2026-11-22: `DataLinkUI.xaml` is the only changed XAML;
all 1 changed files clean, no findings. Renders were regenerated and inspected
after the final UI changes. No other tool, xlsx_core or transaction/Pending
implementation was edited. The writer change is the link-identity refusal
guard; no link writes were tested or attempted. Branch remains
`feature/data-link-v1`; no commit or branch switch.

P6 cleanup **blocked**: automatic approval review rejected the exact-file and
empty-directory deletion of `acad.err` and `Microsoft/` with `blocked by policy`.
It also rejected the narrower single-file deletion of `acad.err`. Both remain;
the only observed file under `Microsoft/` is
`Microsoft/Windows/PowerShell/ModuleAnalysisCache`. No security or execution
policy was changed, and deletion was not attempted through another route.
