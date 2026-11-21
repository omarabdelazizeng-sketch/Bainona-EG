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
