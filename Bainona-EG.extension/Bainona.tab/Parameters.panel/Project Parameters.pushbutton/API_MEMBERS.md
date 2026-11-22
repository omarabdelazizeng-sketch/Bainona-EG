# Revit API inventory — Project Parameters v1

Reference check: 22 November 2026. This inventories the exact API surface rather
than claiming live behavior. There are no document-write calls in `pp_window.py`.

## Directly used by script.py

| Owner | Members |
|---|---|
| UIApplication | `ActiveUIDocument`, `Application`, `MainWindowHandle` (capability-checked, for modal ownership) |
| UIDocument | `Document` |
| Document | `IsReadOnly`, `IsLinked`, `IsFamilyDocument`, `IsWorkshared`, `ParameterBindings`, `ProjectInformation` |
| ProjectInfo / Element | `UniqueId` |
| WorksharingUtils | `GetCheckoutStatus(Document, ElementId)`, `GetModelUpdatesStatus(Document, ElementId)` |
| CheckoutStatus | `OwnedByOtherUser` |
| ModelUpdatesStatus | `UpdatedInCentral`, `DeletedInCentral` (other statuses are allowed through to Revit's transaction checks) |
| InternalDefinition | `Id`, `VariesAcrossGroups`, `SetAllowVaryBetweenGroups(Document, Boolean)` |
| Category | `Id`, `AllowsBoundParameters`, `GetCategory(Document, ElementId)` |
| ApplicationServices.Application | `Create`, `SharedParametersFilename` (get/set), `OpenSharedParameterFile()` |
| Creation.Application | `NewCategorySet()`, `NewInstanceBinding(CategorySet)`, `NewTypeBinding(CategorySet)` |
| CategorySet | `Insert(Category)` |
| DefinitionFile | `Groups` |
| DefinitionGroup | `Definitions` |
| Definition / ExternalDefinition | `Name`, `GUID` |
| BindingMap | `Insert(Definition, Binding, group)`, `ReInsert(Definition, Binding, group)`; group is `BuiltInParameterGroup` or `ForgeTypeId` according to available API |
| SharedParameterElement | `Lookup(Document, Guid)`, inherited `GetDefinition()` |
| Transaction | constructor `(Document, String)`, `Start()` |
| TransactionGroup | constructor `(Document, String)`, `Start()` |
| TransactionStatus | `Started`, `Pending`, `RolledBack` |

## Used through the new read adapters / shared helpers

| Helper | Additional members |
|---|---|
| scan_bindings | `Document.GetElement(ElementId)`; `BindingMap.ForwardIterator()`; `DefinitionBindingMapIterator.MoveNext()`, `Key`, `Current`; type checks `InstanceBinding`, `TypeBinding`, `SharedParameterElement`; `ElementBinding.Categories`; `SharedParameterElement.GuidValue`; `Definition.Name`, `InternalDefinition.Id`, `InternalDefinition.VariesAcrossGroups` |
| data_type | `Definition.GetDataType()`, `ForgeTypeId.TypeId`, `LabelUtils.GetLabelForSpec(ForgeTypeId)`; legacy capability fallback `Definition.ParameterType`, `LabelUtils.GetLabelFor(ParameterType)` |
| group_value / group_options | `Definition.ParameterGroup`, `BuiltInParameterGroup`, `LabelUtils.GetLabelFor(BuiltInParameterGroup)` while available; otherwise `Definition.GetGroupTypeId()`, `GroupTypeId` static properties, `LabelUtils.GetLabelForGroup(ForgeTypeId)`, `ForgeTypeId()` for Other |
| category_rows | `Document.Settings`, `Settings.Categories`, `Category.Id`, `Name`, `AllowsBoundParameters` |
| reserved_rows | `FilteredElementCollector(Document).OfClass(ParameterElement)`; `Element.Id`, `Element.Name`; `SharedParameterElement.GuidValue` |
| read_catalog / restore_sp_file | `Application.SharedParametersFilename` (get/set/read back), `OpenSharedParameterFile()`; `DefinitionFile.Groups`; `DefinitionGroup.Name`, `Definitions`; `ExternalDefinition.Name`, `GUID`, `GetDataType()` |
| ids.id_int / ids.make_id | `ElementId.Value` with legacy `IntegerValue` fallback; `ElementId(Int64)` / legacy `ElementId(Int32)` constructors |
| transactions.commit | `Transaction.Commit()`, compare `TransactionStatus.Committed`; explicit name supplied, so no post-commit `GetName()` |
| transactions.assimilate | `TransactionGroup.Assimilate()`, compare `TransactionStatus.Committed`; explicit name supplied |
| transactions.safe_rollback | `Transaction.GetStatus()` / `TransactionGroup.GetStatus()`, `RollBack()` only when Started; never called after Pending |

## API references checked

- [Parameter definition and binding API transitions](https://www.revitapidocs.com/2022/news) and [2024 deprecations](https://www.revitapidocs.com/2024/news).
- [Definition properties and data type behavior](https://help.autodesk.com/cloudhelp/2025/ITA/Revit-API/files/Revit_API_Developers_Guide/Basic_Interaction_with_Revit_Elements/Parameters/Revit_API_Revit_API_Developers_Guide_Basic_Interaction_with_Revit_Elements_Parameters_Definition_html.html).
- [ForwardIterator](https://www.revitapidocs.com/2026/6a74cb96-740e-1b30-fbc0-91e45202e797.htm), [ReInsert](https://www.revitapidocs.com/2025.3/6dbdd2ef-e286-dc2a-8102-d6fbfef7e973.htm).
- [Category API](https://www.revitapidocs.com/2025/d390ecf6-e5db-d7c1-d7f2-766c0686e975.htm), [NewCategorySet](https://www.revitapidocs.com/2025.3/43cc0dab-85d2-5e24-d6a7-2cccb6f39ad0.htm), [NewInstanceBinding](https://www.revitapidocs.com/2026/889f1519-d680-eaa0-1036-494656da065c.htm), [NewTypeBinding](https://www.revitapidocs.com/2025.3/4c434e0a-222a-b13f-276b-dde9630a95eb.htm).
- [Shared element identity, GetDefinition and collector](https://help.autodesk.com/cloudhelp/2024/ENU/Revit-API/files/Revit_API_Developers_Guide/Basic_Interaction_with_Revit_Elements/Parameters/Shared_Parameters/Revit_API_Revit_API_Developers_Guide_Basic_Interaction_with_Revit_Elements_Parameters_Shared_Parameters_SharedParameterElement_html.html), [Lookup](https://www.revitapidocs.com/2025/4dce82de-7495-523a-c8d4-4b3fc709e85e.htm), [GuidValue](https://www.revitapidocs.com/2025/5f6a55c4-a80f-225a-c26b-45e89e91c74c.htm).
- [SharedParametersFilename](https://www.revitapidocs.com/2025/d6b43cc8-9521-9ab3-569e-5e0c7a0205a8.htm), [OpenSharedParameterFile](https://www.revitapidocs.com/2025.3/e7698cec-f599-3078-f2e2-84e8d90f2b44.htm), [DefinitionGroup](https://www.revitapidocs.com/2025/f3556557-3140-3296-6321-475b952f9022.htm).
- [Group labels, including Other](https://www.revitapidocs.com/2025/fad046bf-b6c9-35cd-69f2-1d556ddbbc05.htm).
- [SetAllowVaryBetweenGroups](https://help.autodesk.com/cloudhelp/2026/ENU/Revit-API-MainReference/files/html/6f5af0cc-2ab3-153a-e07d-78fbc12aefc1.htm), [VariesAcrossGroups](https://help.autodesk.com/cloudhelp/2026/ENU/Revit-API-MainReference/files/html/089c01dd-030f-2621-cf30-0e60cb7c5868.htm).
- [Document status and ParameterBindings](https://help.autodesk.com/cloudhelp/2024/PTB/Revit-API/files/Revit_API_Developers_Guide/Introduction/Application_and_Document/Revit_API_Revit_API_Developers_Guide_Introduction_Application_and_Document_Document_Functions_html.html), [Document property list](https://www.revitapidocs.com/2024/261d1ad6-e33f-4d4e-e359-1663c3762abb.htm).
- [UIApplication and native modal owner handle](https://www.revitapidocs.com/2025/51ca80e2-3e5f-7dd2-9d95-f210950c72ae.htm).
- [WorksharingUtils](https://www.revitapidocs.com/2024/205fa377-e6ad-aef0-e783-35b50152c336.htm), [GetCheckoutStatus](https://www.revitapidocs.com/2026/c0c14d7d-d3a3-eeb7-9e21-fbf84597e5fb.htm), [GetModelUpdatesStatus cache limitation](https://www.revitapidocs.com/2025.3/346a8cda-0222-557c-8de7-deea05418868.htm), [ModelUpdatesStatus enum](https://www.revitapidocs.com/2025.3/2fc35e00-cdf2-8368-e6a6-032725492cbe.htm).
- [Commit and Pending](https://www.revitapidocs.com/2025.3/32714010-7138-f64f-8fde-a310354448e3.htm), [Assimilate](https://www.revitapidocs.com/2025/158471e4-5554-16ed-f9bf-f7499b86309c.htm), [TransactionGroup](https://www.revitapidocs.com/2025/f1113d30-4c36-7844-1537-aad7f095cea0.htm), [GetStatus](https://www.revitapidocs.com/2025/80db1b02-e36c-1c4e-1788-fd92b0d20a1f.htm), [TransactionStatus](https://www.revitapidocs.com/2025/29b9a7a8-6754-8310-e063-622b569bb6d5.htm).

Remaining live evidence: same-kind ReInsert must preserve stored values; group
overload execution across Revit versions; supported data types for vary-by-group;
parameter ownership conflicts; failure-processing Pending lifecycle. Worksharing
status checks are cached hints, so actual transaction outcomes remain decisive.
