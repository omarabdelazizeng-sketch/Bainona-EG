# Merge & Purge Styles — Revit API inventory

Inventory for the button's `script.py`, checked against the API references below
on 22 November 2026. API signatures were researched; behavior remains **pending
live Revit acceptance**. There are no Revit imports or writes in `mp_window.py`
or `bainona/merge_purge_logic.py`.

## Direct members, including dynamically accessed properties

All DB names below are in `Autodesk.Revit.DB`; the first row is in
`Autodesk.Revit.UI`. Inherited Element members are listed once.

| Owner | Every member used | Reference |
|---|---|---|
| UIApplication; UIDocument | `UIApplication.ActiveUIDocument`; `UIDocument.Document` | [UIApplication](https://www.revitapidocs.com/2025/51ca80e2-3e5f-7dd2-9d95-f210950c72ae.htm), [Document property](https://www.revitapidocs.com/2026/b2ec237a-74c9-d0ed-c192-65186d2d434e.htm) |
| Document; Settings; Categories | `Document.IsFamilyDocument`, `IsReadOnly`, `IsWorkshared`, `Settings`, `GetElement(ElementId)`, `Regenerate()`, `Delete(ElementId)`; `Settings.Categories`; `Categories.get_Item(BuiltInCategory)` and enumeration | [Document](https://www.revitapidocs.com/2025/db03274b-a107-aa32-9034-f3e0df4bb1ec.htm), [Delete](https://www.revitapidocs.com/2025.3/a0461dd1-71d9-4581-1604-2ef8c211dd60.htm), [category access](https://www.revitapidocs.com/2025/d390ecf6-e5db-d7c1-d7f2-766c0686e975.htm) |
| FilteredElementCollector | Constructor `(Document)`, `OfClass(Type)`, enumeration | [OfClass](https://www.revitapidocs.com/2024/b0a5f22c-6951-c3af-cd29-1f28f574035d.htm), [Autodesk filtering guide](https://help.autodesk.com/cloudhelp/2025/ENU/Revit-API/files/Revit_API_Developers_Guide/Basic_Interaction_with_Revit_Elements/Filtering/Revit_API_Revit_API_Developers_Guide_Basic_Interaction_with_Revit_Elements_Filtering_Applying_Filters_html.html) |
| Element / ElementType | `Id`, `Name`, `Parameters`, `GetTypeId()`, `ChangeTypeId(ElementId)`; IronPython fallback `Element.Name.GetValue(element)` is the CLR descriptor accessor for the Name property | [Element members inherited by TextNote](https://www.revitapidocs.com/2025/ecc1ce1c-d754-96d0-35db-ca2d1d84c57c.htm), [ChangeTypeId](https://help.autodesk.com/cloudhelp/2026/ENU/Revit-API-MainReference/files/html/479b5d94-abd3-db42-27d7-6a3eda12f285.htm) |
| Parameter | `Id`, `HasValue`, `StorageType`, `AsString()`, `AsDouble()`, `AsInteger()`, `AsElementId()` | [Parameter](https://www.revitapidocs.com/2025.3/333ff41b-e6a7-d959-60bf-c3bfae495581.htm) |
| DimensionType | `StyleType` | [StyleType](https://www.revitapidocs.com/2026/2c31c41a-cd12-4fef-2b2e-439012efc810.htm) |
| FilledRegionType | `ForegroundPatternId`, `BackgroundPatternId` (read/write for fill-pattern replacement); `ForegroundPatternColor`, `BackgroundPatternColor`, `IsMasking`, `LineWeight` (read for definition) | [FilledRegionType](https://www.revitapidocs.com/2025/850ae173-379b-bfd6-7295-3950ccc229ca.htm) |
| CurveElement | `LineStyle` (read/write); its returned GraphicsStyle inherits `Element.Id` | [LineStyle](https://www.revitapidocs.com/2025/691e64a2-e5ea-b619-4362-1a2c17e23b2f.htm) |
| Category; CategoryNameMap | `Id`, `Name`, `SubCategories`, `LineColor`, `GetGraphicsStyle(GraphicsStyleType)`, `GetLineWeight(GraphicsStyleType)`, `GetLinePatternId(GraphicsStyleType)`, `SetLinePatternId(ElementId, GraphicsStyleType)`; CategoryNameMap enumeration | [Category](https://www.revitapidocs.com/2025/d390ecf6-e5db-d7c1-d7f2-766c0686e975.htm), [GetLinePatternId](https://www.revitapidocs.com/2025/fb42b3c0-86d2-ae03-a5c0-7d499f78e67d.htm), [SetLinePatternId](https://www.revitapidocs.com/2025.3/bc84b2b6-fdaf-5949-244c-8a75cc688ec3.htm) |
| Color | `Red`, `Green`, `Blue` | [Color](https://www.revitapidocs.com/2025/3735f9b9-d477-09ea-25bd-67f34134595f.htm) |
| LinePatternElement; LinePattern; LinePatternSegment | `LinePatternElement.GetLinePattern()`, static `GetSolidPatternId()`; `LinePattern.GetSegments()`; `LinePatternSegment.Type`, `Length` | [GetLinePattern](https://www.revitapidocs.com/2026/da768e39-4e08-7586-6665-95c13c69f7b4.htm), [Solid](https://www.revitapidocs.com/2025/e52c87b7-4544-372f-70a6-00188f6fd252.htm), [LinePattern](https://www.revitapidocs.com/2025/a2de5c67-d9be-760b-638a-579500216874.htm), [segment](https://www.revitapidocs.com/2025/93ef103b-5ef6-054c-d5c5-8d2b5dc68b12.htm) |
| FillPatternElement; FillPattern | `FillPatternElement.GetFillPattern()`; `FillPattern.Target`, `HostOrientation`, `IsSolidFill`, `GetFillGrids()` | [GetFillPattern](https://www.revitapidocs.com/2025/ab2f6e79-2aef-2cac-0d53-bb2651ced0bc.htm), [FillPattern](https://www.revitapidocs.com/2025/cc546ee9-ba80-c13d-4b74-8c0e2517bc28.htm) |
| FillGrid; UV | `FillGrid.Angle`, `Offset`, `Shift`, `Origin`, `GetSegments()`; `UV.U`, `UV.V` | [FillGrid](https://www.revitapidocs.com/2025.3/6dfc3e2f-c869-d06e-876e-49c4007f7e59.htm), [UV](https://www.revitapidocs.com/2025/1724be37-059b-91ff-aa74-d1508082f76d.htm) |
| Material | `SurfaceForegroundPatternId`, `SurfaceBackgroundPatternId`, `CutForegroundPatternId`, `CutBackgroundPatternId` (all read/write through slot names) | [Material properties](https://www.revitapidocs.com/2025/0c1ef2f6-706a-5681-b96e-38ad30cf788f.htm) |
| WorksharingUtils | Static `GetCheckoutStatus(Document, ElementId)` | [Ownership check](https://www.revitapidocs.com/2025.3/1a4b4bbb-060d-1f42-fbb2-ab85081f8e7f.htm) |
| Transaction; TransactionGroup | Constructors `(Document, String)`; `Start()`; `GetStatus()` (Transaction directly; both through rollback verification) | [Transaction](https://www.revitapidocs.com/2025/308ebf8d-d96d-4643-cd1d-34fffcea53fd.htm), [TransactionGroup](https://www.revitapidocs.com/2025/f1113d30-4c36-7844-1537-aad7f095cea0.htm) |

The OfClass type arguments are **TextNoteType, TextNote, DimensionType, Dimension,
FilledRegionType, FilledRegion, CurveElement, LinePatternElement,
FillPatternElement, Material**. GraphicsStyle is obtained from Category and
CurveElement; it is not collected by OfClass.

Enum members used directly: `BuiltInCategory.OST_Lines`;
`BuiltInParameter.SYMBOL_NAME_PARAM`, `ALL_MODEL_TYPE_NAME` (capability checked);
`GraphicsStyleType.Projection`, `Cut`; `StorageType.String`, `Double`, `Integer`,
`ElementId`; `CheckoutStatus.OwnedByOtherUser`; `TransactionStatus.Started`,
`RolledBack`, `Uninitialized`, `Pending`. See the
[BuiltInParameter reference](https://www.revitapidocs.com/2025/fb011c91-be7e-f737-28c7-3f1e1917a0e0.htm)
and the corresponding owner-class references above. `RegenerationFailedException`
is recognized by exception type name, then only rollback/status APIs run.

## Indirect API members through required shared helpers

- `bainona.ids.id_int` / `make_id`: `ElementId.Value` on Revit 2024+;
  `ElementId.IntegerValue` on legacy versions; `ElementId(Int64)` or
  `ElementId(Int32)` construction. All integer conversion goes through these
  helpers; the script does not call either ID property directly.
- `bainona.transactions.commit`: `Transaction.Commit()` and
  `TransactionStatus.Committed`; `assimilate`: `TransactionGroup.Assimilate()`;
  `safe_rollback`: `GetStatus()`, `TransactionStatus.Started`, `RollBack()` on the
  supplied transaction/group. Explicit names bypass the helper's optional
  `GetName()` fallback so there is **no API call after a Pending result**.

## API-specific limits to verify in Revit

`Document.Delete` can cascade without prompting, so returned IDs must be contained
in the predeclared source style/subcategory/Projection/Cut set. Unexpected style
internals conservatively reject the source rather than broadening the allowlist.
`ChangeTypeId` can return a replacement element ID; v1 rejects that unexpected
case and rolls back. `GetLinePatternId == InvalidElementId` means no stored slot.
Solid line pattern is a special negative code, not an ordinary collected element.
Pattern counts exclude overrides and family-internal references.

`GetCheckoutStatus` is cached and cannot guarantee immediate editability; API
write/commit errors remain authoritative. Group assimilation should create one
Undo entry per action; verify Undo on a disposable model. A Pending commit's final
outcome remains unresolved and is not reported as success. See
[Autodesk's transaction guide](https://help.autodesk.com/cloudhelp/2026/ENU/Revit-API/files/Revit_API_Developers_Guide/Basic_Interaction_with_Revit_Elements/Transactions/Revit_API_Revit_API_Developers_Guide_Basic_Interaction_with_Revit_Elements_Transactions_Transaction_Classes_html.html)
and the button's `TEST_CASES.md`.
