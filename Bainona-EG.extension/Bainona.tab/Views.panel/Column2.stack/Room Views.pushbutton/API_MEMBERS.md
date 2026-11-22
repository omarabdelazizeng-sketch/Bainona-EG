# Room Views API inventory

Every direct Revit API member referenced by `script.py` is listed below.
Constructor names are shown as `ctor`. Inherited properties are listed under
their declaring type. This inventory supports review across Revit 2022–2026;
it does not assert live acceptance in any of those releases.

| Declaring type | Members |
|---|---|
| UIApplication | `ActiveUIDocument` |
| UIDocument | `Document` |
| Document | `Phases`, `ActiveView`, `GetElement(ElementId)`, `Regenerate()`, `Delete(ElementId)`, `IsWorkshared`, `IsFamilyDocument`, `IsReadOnly`, `IsModifiable` |
| Element | `Id`, `Name`, `get_Parameter(BuiltInParameter)`, `get_BoundingBox(View)`, `LevelId` |
| FilteredElementCollector | `ctor(Document)`, `OfCategory(BuiltInCategory)`, `OfClass(Type)`, `WhereElementIsNotElementType()`, enumeration |
| SpatialElement | `Area`, `Location`, `Number`, `GetBoundarySegments(SpatialElementBoundaryOptions)` |
| LocationPoint | `Point` |
| Level | `Elevation` |
| BoundarySegment | `GetCurve()` |
| Curve | `Tessellate()` |
| SpatialElementBoundaryOptions | `ctor()`, `Dispose()` |
| View | `IsTemplate`, `ViewType`, `GenLevel`, `ViewTemplateId`, `Scale`, `DetailLevel`, `CropBox`, `CropBoxActive`, `RightDirection`, `UpDirection`, `ViewDirection`, `IsValidViewTemplate(ElementId)`, `GetCropRegionShapeManager()` |
| ViewPlan | type check |
| ViewFamilyType | type argument, `ViewFamily` |
| ViewSection | `CreateCallout(Document, ElementId, ElementId, XYZ, XYZ)`, `IsViewFamilyTypeValidForCallout(Document, ElementId, ElementId)`, `CreateSection(Document, ElementId, BoundingBoxXYZ)` |
| ElevationMarker | `CreateElevationMarker(Document, ElementId, XYZ, int)`, `CreateElevation(Document, ElementId, int)` |
| ElementTransformUtils | `RotateElement(Document, ElementId, Line, double)` |
| XYZ | `ctor(double,double,double)`, `X`, `Y`, `Z`, `BasisZ`, `DotProduct(XYZ)`, `Multiply(double)`, `Add(XYZ)` |
| Transform | `Identity`, `Origin`, `BasisX`, `BasisY`, `BasisZ`, `Inverse`, `OfPoint(XYZ)` |
| BoundingBoxXYZ | `ctor()`, `Min`, `Max`, `Transform` |
| Line | `CreateBound(XYZ,XYZ)` |
| CurveLoop | `ctor()`, `Append(Curve)`, `CreateViaOffset(CurveLoop,double,XYZ)` |
| ViewCropRegionShapeManager | `CanHaveShape`, `IsCropRegionShapeValid(CurveLoop)`, `SetCropShape(CurveLoop)`, `Dispose()` |
| Parameter | `AsElementId()`, `AsString()`, `IsReadOnly`, `Set(ElementId)`, `Set(int)`, `Set(double)` |
| Transaction | `ctor(Document,string)`, `Start()`, `GetFailureHandlingOptions()`, `SetFailureHandlingOptions(FailureHandlingOptions)`, `GetStatus()`, `Dispose()` |
| TransactionGroup | `ctor(Document,string)`, `Start()`, `Dispose()` |
| SubTransaction | `ctor(Document)`, `Start()`, `GetStatus()`, `Dispose()` |
| FailureHandlingOptions | `SetForcedModalHandling(bool)` |
| WorksharingUtils | `GetCheckoutStatus(Document,ElementId)` |
| BuiltInCategory | `OST_Rooms` |
| BuiltInParameter | `ROOM_NAME`, `ROOM_PHASE_ID`, `VIEW_PHASE`, `VIEWER_BOUND_FAR_CLIPPING`, `VIEWER_BOUND_OFFSET_FAR` |
| ViewFamily | `FloorPlan`, `Detail`, `Elevation`, `Section` |
| ViewType | `FloorPlan` |
| ViewDetailLevel | `Coarse`, `Medium`, `Fine` (selected via `getattr`) |
| CheckoutStatus | `OwnedByOtherUser` |
| TransactionStatus | `Started`, `Pending` |

`Element.Name.GetValue(element)` is the IronPython property bridge. The metadata
names of the indexers are `Element.Parameter` and `Element.BoundingBox`.

Shared wrappers additionally invoke `Transaction.Commit`, `SubTransaction.Commit`,
`TransactionGroup.Assimilate`, `GetStatus`, `GetName`, and `RollBack`.
All ids use `bainona.ids.id_int` / `make_id`, including the 64-bit
`ElementId.Value` on 2024+. No `Room.Phase` property is assumed.

Names/signatures were checked against installed Autodesk XML documentation for
2023 and 2025. The Dispose methods, inherited `GenLevel`, and `OST_Rooms` were
also checked by reflection on the installed 2023 assembly because the XML omits
some of those entries. This is metadata evidence, not model-execution evidence.

## Behavior references

- [CreateCallout](https://help.autodesk.com/cloudhelp/2026/ENU/Revit-API-MainReference/files/html/272ce735-271e-6ae3-8b36-c31207c99e56.htm): compatible FloorPlan/Detail types; rectangle aligned with host axes.
- [CreateSection](https://help.autodesk.com/cloudhelp/2026/ENU/Revit-API-MainReference/files/html/d6228f68-3643-8aaf-72bb-f9a0b4125886.htm): orthonormal bounding frame and far depth.
- [ElevationMarker](https://help.autodesk.com/cloudhelp/2026/ENU/Revit-API-MainReference/files/html/ca59d2f7-4cd0-d13d-22a0-c153ac8310d4.htm): rotate a populated marker and inspect its views.
- [ViewDirection](https://help.autodesk.com/cloudhelp/2026/ENU/Revit-API-MainReference/files/html/822149b4-d843-3370-286b-c3bc8c82abff.htm): toward the viewer; negated for wall-facing labels.
- [SetCropShape](https://help.autodesk.com/cloudhelp/2026/ENU/Revit-API-MainReference/files/html/548c4181-2779-40a2-8276-b7a43a85a161.htm): one planar polygon of straight lines.
- [CreateViaOffset](https://help.autodesk.com/cloudhelp/2026/ENU/Revit-API-MainReference/files/html/6cffc624-d197-0f3b-b68c-26b9c9a0adf8.htm): positive offset is right of a CCW loop, outward.

## Acceptance limits

- No live creation, template interaction, worksharing or undo acceptance was run.
- Marker type must support four hosted views. Four temporary views establish
  actual directions; unticked views are removed in the same room transaction.
- Room location is used verbatim; it can differ from the polygon centroid.
- Longest edge uses endpoint chords. Curved crops are tessellated; multiple
  loops use the largest outline with an explicit warning.
- Template-controlled phase/crop/far depth can reject a room. Effective
  scale/detail overrides are reported after regeneration and commit.
