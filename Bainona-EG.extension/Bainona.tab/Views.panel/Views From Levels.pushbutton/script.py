# -*- coding: utf-8 -*-
__title__   = 'View\nManager'
__author__  = 'Omar Abdelaziz'
__doc__     = """Version = 1.0
Date    = 10.04.2026
_____________________________________________________________________
Description:

Batch-edit view properties across the entire model in a
spreadsheet-style DataGrid. Every editable property (Detail Level,
Discipline, Scale, View Template, Visual Style, Workset, Title on
Sheet, Crop View, Crop Region Visible, Section Box) is exposed as a
column. All changes are committed in one bulk undo-able Transaction.
_____________________________________________________________________
How-To:

1. Click the button — the View Manager window opens.
2. Edit any cell (ComboBox, TextBox, or CheckBox).
3. The status bar tracks how many rows have pending changes.
4. Click Apply Changes to commit everything in a single transaction.
5. Use the View Templates tab to batch-assign or clear templates.
_____________________________________________________________________
Last Updates:
- [10.04.2026] v1.0 -- Initial release (Phase 1)
_____________________________________________________________________
TODO:
- [FEATURE] Phase 2: Sun Path, Far Clipping, Orientation columns
- [FEATURE] Phase 2: Project info read-only columns (Author, Edited By, etc.)
- [FEATURE] Phase 2: Per-row modified indicator (dot) via INotifyPropertyChanged
- [FEATURE] Phase 2: Full dark ComboBox ControlTemplate
- [FEATURE] Phase 2: ResizeMode=CanResize with custom grip
- [FEATURE] Phase 3: Export / Import CSV
- [FEATURE] Phase 3: Save / Load V/S Sets
- [FEATURE] Phase 3: Batch Rename tool
- [REFACTOR] Move shared helpers to lib/oa_utils.py once a 2nd button needs them
_____________________________________________________________________
"""


# =============================================================================
# STEP 1 -- IMPORTS
# =============================================================================

import os
import sys
import traceback

from Autodesk.Revit.DB import (
    FilteredElementCollector,
    FilteredWorksetCollector,
    Transaction,
    View,
    ViewType,
    ViewDetailLevel,
    ViewDiscipline,
    DisplayStyle,
    ElementId,
    BuiltInParameter,
    BuiltInCategory,
    WorksetId,
    WorksetKind,
    ViewDuplicateOption,
)
from Autodesk.Revit.UI import (
    TaskDialog,
    TaskDialogCommonButtons,
    TaskDialogResult,
)

from pyrevit import script as pyscript

import clr
clr.AddReference('PresentationFramework')
clr.AddReference('PresentationCore')
clr.AddReference('System.Data')

import wpf
from System import Action
from System.Windows import Window, MessageBox, MessageBoxButton, MessageBoxResult
from System.Windows.Input import MouseButtonState
from System.Data import DataTable, DataColumn


# =============================================================================
# STEP 2 -- VARIABLES
# =============================================================================

output  = pyscript.get_output()
logger  = pyscript.get_logger()

uidoc        = __revit__.ActiveUIDocument   # noqa: F821
doc          = uidoc.Document
app          = __revit__.Application        # noqa: F821
PATH_SCRIPT  = os.path.dirname(__file__)
PATH_XAML         = os.path.join(PATH_SCRIPT, 'ViewManagerUI.xaml')
PATH_XAML_DUP     = os.path.join(PATH_SCRIPT, 'DuplicateUI.xaml')
PATH_XAML_RENAME  = os.path.join(PATH_SCRIPT, 'RenameUI.xaml')

# View types available in the type-filter bar (label → ViewTypeName column value)
# "All" means no filter. Order controls button order in the UI.
VIEW_TYPE_FILTER_OPTIONS = [
    ('All',           ''),
    ('3D',            '3D'),
    ('Floor Plan',    'Floor Plan'),
    ('Ceiling Plan',  'Ceiling Plan'),
    ('Section',       'Section'),
    ('Elevation',     'Elevation'),
    ('Detail',        'Detail'),
    ('Drafting',      'Drafting'),
    ('Legend',        'Legend'),
    ('Schedule',      'Schedule'),
    ('Sheet',         'Sheet'),
]

# Duplicate options displayed in the Duplicate dialog
DUPLICATE_OPTIONS = [
    ('Duplicate',          ViewDuplicateOption.Duplicate),
    ('With Detailing',     ViewDuplicateOption.WithDetailing),
    ('As Dependent',       ViewDuplicateOption.AsDependent),
]

# --- Display labels ---
NO_TEMPLATE_LABEL = '<None>'              # matches DiRoots reference exactly
NO_SCOPE_BOX_LABEL = '<None>'
NO_WORKSET_LABEL  = u'\u2014'             # —

# --- Yes / No list for boolean columns (reference uses dropdowns, not checkboxes) ---
YES_NO = ['Yes', 'No']

# --- Static combo lists ---
VIEW_SCALES = [
    '1:1', '1:2', '1:5', '1:10', '1:20', '1:25', '1:50', '1:75',
    '1:100', '1:150', '1:200', '1:250', '1:500', '1:750', '1:1000',
    '1:1250', '1:2500', '1:5000',
]

# Friendly view-type labels for the Type column (read-only)
VIEW_TYPE_LABELS = {
    'ThreeD':       '3D',
    'FloorPlan':    'Floor Plan',
    'CeilingPlan':  'Ceiling Plan',
    'Elevation':    'Elevation',
    'Section':      'Section',
    'Detail':       'Detail',
    'DraftingView': 'Drafting',
    'Legend':       'Legend',
    'Schedule':     'Schedule',
    'DrawingSheet': 'Sheet',
    'Rendering':    'Rendering',
    'Report':       'Report',
}

# Enum → display string (must match XAML x:Array exactly)
DETAIL_LEVEL_MAP = {
    ViewDetailLevel.Coarse: 'Coarse',
    ViewDetailLevel.Medium: 'Medium',
    ViewDetailLevel.Fine:   'Fine',
}
DISCIPLINE_MAP = {
    ViewDiscipline.Architectural: 'Architectural',
    ViewDiscipline.Structural:    'Structural',
    ViewDiscipline.Mechanical:    'Mechanical',
    ViewDiscipline.Electrical:    'Electrical',
    ViewDiscipline.Coordination:  'Coordination',
}
# DisplayStyle enum attribute names vary between Revit versions and IronPython builds.
# Build the map safely — silently skip any value that doesn't exist at runtime.
# If 'HiddenLine' is missing, 'Hidden Line' simply won't appear in the combo (fallback below).
_VS_ENTRIES = [
    ('Wireframe',        'Wireframe'),
    ('HiddenLine',       'Hidden Line'),
    ('Shading',          'Shaded'),
    ('ShadingWithEdges', 'Shaded with Edges'),
    ('FlatColors',       'Consistent Colors'),
    ('Realistic',        'Realistic'),
    ('RayTrace',         'Ray Trace'),
]
VISUAL_STYLE_MAP = {}
for _vs_attr, _vs_label in _VS_ENTRIES:
    try:
        VISUAL_STYLE_MAP[getattr(DisplayStyle, _vs_attr)] = _vs_label
    except AttributeError:
        pass   # This enum value is not available in the current Revit/IronPython build

# Inverse maps (display string → enum) used by the setters
DETAIL_LEVEL_MAP_INV  = {v: k for k, v in DETAIL_LEVEL_MAP.items()}
DISCIPLINE_MAP_INV    = {v: k for k, v in DISCIPLINE_MAP.items()}
VISUAL_STYLE_MAP_INV  = {v: k for k, v in VISUAL_STYLE_MAP.items()}


# =============================================================================
# STEP 3 -- DATA READERS  (pure functions, no Transaction needed)
# =============================================================================

# ─────────────────────────────────────────────
# 3-A  Entity collectors
# ─────────────────────────────────────────────

def get_all_views(doc):
    """Returns a list of all non-template, displayable View elements."""
    collector = FilteredElementCollector(doc).OfClass(View)
    result = []
    for v in collector:
        if v.IsTemplate:
            continue
        if v.ViewType == ViewType.Undefined:
            continue
        result.append(v)
    return result


def get_view_templates(doc):
    """Returns dict {template_name: ElementId} for every view template in the model."""
    collector = FilteredElementCollector(doc).OfClass(View)
    return {v.Name: v.Id for v in collector if v.IsTemplate}


def get_scope_boxes(doc):
    """Returns dict {name: ElementId} for every Scope Box in the model."""
    try:
        collector = FilteredElementCollector(doc).OfCategory(
            BuiltInCategory.OST_VolumeOfInterest)
        return {sb.Name: sb.Id for sb in collector if sb.Name}
    except Exception as ex:
        output.print_md('**[WARN] Could not read scope boxes: {0}**'.format(str(ex)))
        return {}



    """
    Returns dict {workset_name: WorksetId} for every user workset.
    Returns empty dict when the model is not workshared.
    """
    if not doc.IsWorkshared:
        return {}
    try:
        collector = FilteredWorksetCollector(doc).OfKind(WorksetKind.UserWorkset)
        return {ws.Name: ws.Id for ws in collector.ToWorksets()}
    except Exception as ex:
        output.print_md('**[WARN] Could not read worksets: {0}**'.format(str(ex)))
        return {}


def count_views_using_template(all_views, template_id):
    """Returns the number of views whose ViewTemplateId matches template_id."""
    return sum(1 for v in all_views if v.ViewTemplateId == template_id)


# ─────────────────────────────────────────────
# 3-B  Single-property readers  (one function per property)
# ─────────────────────────────────────────────

def read_view_type_label(view):
    """Returns a human-readable label for the view type."""
    key = str(view.ViewType)
    return VIEW_TYPE_LABELS.get(key, key)


def read_detail_level(view):
    """Returns the display string for the view's DetailLevel enum."""
    try:
        return DETAIL_LEVEL_MAP.get(view.DetailLevel, 'Medium')
    except Exception:
        return 'Medium'


def read_discipline(view):
    """Returns the display string for the view's Discipline enum."""
    try:
        return DISCIPLINE_MAP.get(view.Discipline, 'Coordination')
    except Exception:
        return 'Coordination'


def read_scale(view):
    """Returns the view scale as a '1:N' string, or '1:100' on failure."""
    try:
        s = view.Scale
        if s and s > 0:
            return '1:{0}'.format(s)
    except Exception:
        pass
    return '1:100'


def read_view_template_name(view):
    """Returns the name of the applied view template, or NO_TEMPLATE_LABEL."""
    try:
        tid = view.ViewTemplateId
        if tid == ElementId.InvalidElementId:
            return NO_TEMPLATE_LABEL
        tmpl = view.Document.GetElement(tid)
        if tmpl:
            return tmpl.Name
    except Exception:
        pass
    return NO_TEMPLATE_LABEL


def read_visual_style(view):
    """
    Returns the display string for the view's DisplayStyle enum.
    Falls back to the first available style in VISUAL_STYLE_MAP
    (map is built at startup and skips enum values missing in this Revit build).
    """
    try:
        label = VISUAL_STYLE_MAP.get(view.DisplayStyle)
        if label:
            return label
        # DisplayStyle value not in map — pick first available as safe fallback
        if VISUAL_STYLE_MAP:
            return list(VISUAL_STYLE_MAP.values())[0]
    except Exception:
        pass
    return 'Wireframe'


def read_workset_name(view):
    """Returns the name of the workset the view belongs to, or NO_WORKSET_LABEL."""
    try:
        param = view.get_Parameter(BuiltInParameter.ELEM_PARTITION_PARAM)
        if param:
            wid_int = param.AsInteger()
            ws_table = view.Document.GetWorksetTable()
            ws = ws_table.GetWorkset(WorksetId(wid_int))
            return ws.Name
    except Exception:
        pass
    return NO_WORKSET_LABEL


def read_title_on_sheet(view):
    """Returns the 'Title on Sheet' parameter value, or empty string."""
    try:
        param = view.LookupParameter('Title on Sheet')
        if param:
            val = param.AsString()
            return val if val is not None else ''
    except Exception:
        pass
    return ''


def read_associated_level(view):
    """Returns the associated level name for plan/section views, or NO_WORKSET_LABEL."""
    try:
        param = view.get_Parameter(BuiltInParameter.PLAN_VIEW_LEVEL)
        if param:
            val = param.AsString()
            return val if val else NO_WORKSET_LABEL
    except Exception:
        pass
    return NO_WORKSET_LABEL


def read_crop_view(view):
    """Returns 'Yes' if Crop View is active, else 'No'."""
    try:
        return 'Yes' if view.CropBoxActive else 'No'
    except Exception:
        return 'No'


def read_crop_visible(view):
    """Returns 'Yes' if Crop Region is visible, else 'No'."""
    try:
        return 'Yes' if view.CropBoxVisible else 'No'
    except Exception:
        return 'No'


def read_section_box(view):
    """Returns 'Yes' if Section Box is active on 3D views, else 'No'."""
    try:
        if view.ViewType == ViewType.ThreeD:
            return 'Yes' if view.IsSectionBoxActive else 'No'
    except Exception:
        pass
    return 'No'


def read_annotation_crop(view):
    """Returns 'Yes' if Annotation Crop is enabled, else 'No'."""
    try:
        param = view.get_Parameter(BuiltInParameter.VIEWER_ANNOTATION_CROP_ACTIVE)
        if param:
            return 'Yes' if param.AsInteger() == 1 else 'No'
    except Exception:
        pass
    return 'No'


def read_scope_box_name(view):
    """Returns the name of the applied Scope Box, or NO_SCOPE_BOX_LABEL if none."""
    try:
        param = view.get_Parameter(BuiltInParameter.VIEWER_VOLUME_OF_INTEREST_CROP)
        if param:
            sb_id = param.AsElementId()
            if sb_id and sb_id != ElementId.InvalidElementId:
                sb_elem = view.Document.GetElement(sb_id)
                if sb_elem:
                    return sb_elem.Name
    except Exception:
        pass
    return NO_SCOPE_BOX_LABEL


# =============================================================================
# STEP 4 -- DATA WRITERS  (called INSIDE an open Transaction, one per property)
# =============================================================================

def write_detail_level(view, level_str):
    """Sets the view's DetailLevel from a display string. Silent on no-match."""
    if level_str in DETAIL_LEVEL_MAP_INV:
        view.DetailLevel = DETAIL_LEVEL_MAP_INV[level_str]


def write_discipline(view, disc_str):
    """Sets the view's Discipline from a display string. Silent on no-match."""
    if disc_str in DISCIPLINE_MAP_INV:
        view.Discipline = DISCIPLINE_MAP_INV[disc_str]


def write_scale(view, scale_str):
    """
    Sets the view's Scale from a '1:N' display string.
    Silently skips if the string cannot be parsed or denominator <= 0.
    """
    try:
        parts = scale_str.split(':')
        if len(parts) == 2:
            denom = int(parts[1].strip())
            if denom > 0:
                view.Scale = denom
    except Exception:
        pass


def write_view_template(view, template_name, template_dict):
    """
    Assigns the named template to the view.
    Passing NO_TEMPLATE_LABEL removes the template (sets InvalidElementId).
    """
    if template_name == NO_TEMPLATE_LABEL:
        view.ViewTemplateId = ElementId.InvalidElementId
        return
    if template_name in template_dict:
        view.ViewTemplateId = template_dict[template_name]


def write_visual_style(view, style_str):
    """Sets the view's DisplayStyle from a display string. Silent on failure."""
    if style_str in VISUAL_STYLE_MAP_INV:
        try:
            view.DisplayStyle = VISUAL_STYLE_MAP_INV[style_str]
        except Exception:
            pass  # Some view types do not support DisplayStyle changes


def write_workset(view, workset_name, workset_dict):
    """
    Moves the view to a different workset via ELEM_PARTITION_PARAM.
    Silently skips if the parameter is read-only or workset not found.
    """
    if workset_name == NO_WORKSET_LABEL:
        return
    if workset_name not in workset_dict:
        return
    try:
        param = view.get_Parameter(BuiltInParameter.ELEM_PARTITION_PARAM)
        if param and not param.IsReadOnly:
            ws_id = workset_dict[workset_name]
            param.Set(ws_id.IntegerValue)
    except Exception:
        pass


def write_title_on_sheet(view, title):
    """Sets the 'Title on Sheet' parameter. Silently skips if read-only."""
    try:
        param = view.LookupParameter('Title on Sheet')
        if param and not param.IsReadOnly:
            param.Set(title)
    except Exception:
        pass


def write_crop_view(view, yn_str):
    """Sets CropBoxActive from a 'Yes'/'No' string. Silently skips unsupported views."""
    try:
        view.CropBoxActive = (yn_str == 'Yes')
    except Exception:
        pass


def write_crop_visible(view, yn_str):
    """Sets CropBoxVisible from a 'Yes'/'No' string. Silently skips unsupported views."""
    try:
        view.CropBoxVisible = (yn_str == 'Yes')
    except Exception:
        pass


def write_section_box(view, yn_str):
    """Sets IsSectionBoxActive on 3D views only from a 'Yes'/'No' string."""
    try:
        if view.ViewType == ViewType.ThreeD:
            view.IsSectionBoxActive = (yn_str == 'Yes')
    except Exception:
        pass


def write_annotation_crop(view, yn_str):
    """Sets Annotation Crop from a 'Yes'/'No' string. Silently skips if read-only."""
    try:
        param = view.get_Parameter(BuiltInParameter.VIEWER_ANNOTATION_CROP_ACTIVE)
        if param and not param.IsReadOnly:
            param.Set(1 if yn_str == 'Yes' else 0)
    except Exception:
        pass


def write_scope_box(view, scope_box_name, scope_box_dict):
    """
    Assigns the named Scope Box to the view via VIEWER_VOLUME_OF_INTEREST_CROP.
    Passing NO_SCOPE_BOX_LABEL removes the scope box (sets InvalidElementId).
    Silently skips if parameter is read-only or scope box not found.
    """
    try:
        param = view.get_Parameter(BuiltInParameter.VIEWER_VOLUME_OF_INTEREST_CROP)
        if param is None or param.IsReadOnly:
            return
        if scope_box_name == NO_SCOPE_BOX_LABEL:
            param.Set(ElementId.InvalidElementId)
        elif scope_box_name in scope_box_dict:
            param.Set(scope_box_dict[scope_box_name])
    except Exception:
        pass


def apply_row_to_view(view, data_row, template_dict, workset_dict, scope_box_dict):
    """
    Master writer — applies every editable DataTable column value to the view.
    Must be called inside an open Transaction.
    Each individual write_* function handles its own errors silently.
    This function raises only on catastrophic failures (e.g., null view).
    """
    write_detail_level(view,    str(data_row['DetailLevelStr']))
    write_discipline(view,      str(data_row['DisciplineStr']))
    write_scale(view,           str(data_row['ScaleStr']))
    write_view_template(view,   str(data_row['ViewTemplateName']), template_dict)
    write_visual_style(view,    str(data_row['VisualStyleStr']))
    write_workset(view,         str(data_row['WorksetName']), workset_dict)
    write_title_on_sheet(view,  str(data_row['TitleOnSheet']))
    write_annotation_crop(view, str(data_row['AnnotationCrop']))
    write_crop_view(view,       str(data_row['CropView']))
    write_crop_visible(view,    str(data_row['CropVisible']))
    write_section_box(view,     str(data_row['SectionBox']))
    write_scope_box(view,       str(data_row['ScopeBoxName']), scope_box_dict)


# =============================================================================
# STEP 4-B -- DUPLICATE & RENAME OPERATIONS
# =============================================================================

def make_unique_view_name(doc, desired_name):
    """
    Returns desired_name if no view already uses it.
    Otherwise appends (2), (3), … until an available name is found.
    """
    existing = set()
    collector = FilteredElementCollector(doc).OfClass(View)
    for v in collector:
        try:
            existing.add(v.Name)
        except Exception:
            pass
    if desired_name not in existing:
        return desired_name
    counter = 2
    while True:
        candidate = '{0} ({1})'.format(desired_name, counter)
        if candidate not in existing:
            return candidate
        counter += 1


def duplicate_views(doc, source_views, suffix_list, dup_option):
    """
    Duplicates each view in source_views once per entry in suffix_list.
    New view name = original_name + suffix  (suffix may be empty).
    Returns (created_count, error_count, error_messages).
    Must be called inside an open Transaction.
    """
    created  = 0
    errors   = 0
    messages = []

    for view in source_views:
        for suffix in suffix_list:
            try:
                new_id   = view.Duplicate(dup_option)
                new_view = doc.GetElement(new_id)
                base     = view.Name + suffix
                new_view.Name = make_unique_view_name(doc, base)
                created += 1
                output.print_md('&nbsp;&nbsp;&nbsp;[OK] {0}'.format(new_view.Name))
            except Exception as ex:
                msg = '{0} + "{1}": {2}'.format(view.Name, suffix, str(ex))
                output.print_md('&nbsp;&nbsp;&nbsp;[WARN] {0}'.format(msg))
                messages.append(msg)
                errors += 1

    return created, errors, messages


def rename_views(doc, views, prefix, suffix):
    """
    Renames each view to: prefix + current_name + suffix.
    Empty prefix/suffix is allowed.
    Must be called inside an open Transaction.
    Returns (renamed_count, error_count).
    """
    renamed = 0
    errors  = 0
    for view in views:
        try:
            original = view.Name
            desired  = '{0}{1}{2}'.format(prefix, original, suffix)
            view.Name = make_unique_view_name(doc, desired)
            output.print_md('&nbsp;&nbsp;&nbsp;[OK] {0}  →  {1}'.format(original, view.Name))
            renamed += 1
        except Exception as ex:
            output.print_md('&nbsp;&nbsp;&nbsp;[WARN] {0}: {1}'.format(view.Name, str(ex)))
            errors += 1
    return renamed, errors


# =============================================================================
# STEP 5 -- DATATABLE BUILDERS
# =============================================================================

def build_views_datatable(views):
    """
    Constructs the DataTable that backs the Views DataGrid.
    One row per View element. Returns the populated DataTable.

    Column name → XAML Binding path (must match exactly):
      ViewName, ViewTypeName         — frozen read-only
      DetailLevelStr, DisciplineStr  — combo (static list)
      ScaleStr                       — combo (dynamic)
      ViewTemplateName               — combo (dynamic)
      VisualStyleStr                 — combo (static list)
      WorksetName                    — combo (dynamic)
      TitleOnSheet                   — text editable
      AssociatedLevel                — read-only
      AnnotationCrop                 — combo Yes/No
      CropView                       — combo Yes/No
      CropVisible                    — combo Yes/No
      SectionBox                     — combo Yes/No
      ScopeBoxName                   — combo (dynamic)
    """
    dt = DataTable('Views')

    # Identity / read-only display columns
    dt.Columns.Add(DataColumn('ElementId',        int))   # hidden key — not shown in grid
    dt.Columns.Add(DataColumn('ViewName',         str))
    dt.Columns.Add(DataColumn('ViewTypeName',     str))

    # Editable combo / text columns
    dt.Columns.Add(DataColumn('DetailLevelStr',   str))
    dt.Columns.Add(DataColumn('DisciplineStr',    str))
    dt.Columns.Add(DataColumn('ScaleStr',         str))
    dt.Columns.Add(DataColumn('ViewTemplateName', str))
    dt.Columns.Add(DataColumn('VisualStyleStr',   str))
    dt.Columns.Add(DataColumn('WorksetName',      str))
    dt.Columns.Add(DataColumn('TitleOnSheet',     str))

    # Project-info read-only
    dt.Columns.Add(DataColumn('AssociatedLevel',  str))

    # Yes/No combo columns (NOT bool — DataGridComboBoxColumn needs string)
    dt.Columns.Add(DataColumn('AnnotationCrop',   str))
    dt.Columns.Add(DataColumn('CropView',         str))
    dt.Columns.Add(DataColumn('CropVisible',      str))
    dt.Columns.Add(DataColumn('SectionBox',       str))

    # Scope box dynamic combo
    dt.Columns.Add(DataColumn('ScopeBoxName',     str))

    # --- Phase 2 stubs (add DataColumn here when implementing) ---
    # dt.Columns.Add(DataColumn('SunPath',          str))   # Yes/No
    # dt.Columns.Add(DataColumn('FarClipping',      str))   # numeric text
    # dt.Columns.Add(DataColumn('LockedOrientation',str))   # Yes/No
    # dt.Columns.Add(DataColumn('Author',           str))   # read-only
    # dt.Columns.Add(DataColumn('EditedBy',         str))   # read-only
    # dt.Columns.Add(DataColumn('ProjectName',      str))   # read-only
    # dt.Columns.Add(DataColumn('ProjectNumber',    str))   # read-only
    # dt.Columns.Add(DataColumn('ProjectStatus',    str))   # read-only
    # dt.Columns.Add(DataColumn('ProjectAddress',   str))   # read-only
    # dt.Columns.Add(DataColumn('OrgName',          str))   # read-only
    # dt.Columns.Add(DataColumn('OrgDesc',          str))   # read-only
    # dt.Columns.Add(DataColumn('IfcBuildingGUID',  str))   # read-only
    # dt.Columns.Add(DataColumn('IfcProjectGUID',   str))   # read-only
    # dt.Columns.Add(DataColumn('IfcSiteGUID',      str))   # read-only

    for view in views:
        try:
            row = dt.NewRow()
            row['ElementId']         = view.Id.IntegerValue
            row['ViewName']          = view.Name
            row['ViewTypeName']      = read_view_type_label(view)
            row['DetailLevelStr']    = read_detail_level(view)
            row['DisciplineStr']     = read_discipline(view)
            row['ScaleStr']          = read_scale(view)
            row['ViewTemplateName']  = read_view_template_name(view)
            row['VisualStyleStr']    = read_visual_style(view)
            row['WorksetName']       = read_workset_name(view)
            row['TitleOnSheet']      = read_title_on_sheet(view)
            row['AssociatedLevel']   = read_associated_level(view)
            row['AnnotationCrop']    = read_annotation_crop(view)
            row['CropView']          = read_crop_view(view)
            row['CropVisible']       = read_crop_visible(view)
            row['SectionBox']        = read_section_box(view)
            row['ScopeBoxName']      = read_scope_box_name(view)
            dt.Rows.Add(row)
        except Exception as ex:
            view_name = getattr(view, 'Name', '?')
            output.print_md('**[WARN] Skipped view "{0}": {1}**'.format(view_name, str(ex)))

    return dt


def build_templates_datatable(doc, template_dict, all_views):
    """
    Constructs the DataTable that backs the View Templates DataGrid.
    Calculates how many views currently use each template.
    """
    dt = DataTable('Templates')
    dt.Columns.Add(DataColumn('TemplateId',   int))
    dt.Columns.Add(DataColumn('TemplateName', str))
    dt.Columns.Add(DataColumn('Discipline',   str))
    dt.Columns.Add(DataColumn('UsedByCount',  int))

    for name in sorted(template_dict.keys()):
        try:
            eid   = template_dict[name]
            tmpl  = doc.GetElement(eid)
            if tmpl is None:
                continue
            disc_str = read_discipline(tmpl)
            used     = count_views_using_template(all_views, eid)
            row = dt.NewRow()
            row['TemplateId']   = eid.IntegerValue
            row['TemplateName'] = name
            row['Discipline']   = disc_str
            row['UsedByCount']  = used
            dt.Rows.Add(row)
        except Exception as ex:
            output.print_md('**[WARN] Skipped template "{0}": {1}**'.format(name, str(ex)))

    return dt


# =============================================================================
# STEP 6 -- WINDOW CLASS
# =============================================================================

class OA_ViewManagerWindow(Window):
    """
    OA-Tools View Manager main window.

    Architecture:
      - ItemsSource for both grids is a DataTable.DefaultView (DataView).
        WPF binds DataRowView properties natively.
      - Dirty tracking: UIe_views_cell_edit_ending captures the ElementId from
        e.Row.Item on every Commit action and adds it to _dirty_ids.
        DataTable.RowChanged is NOT subscribed — it fires synchronously during
        WPF edit operations and touching the visual tree from inside it causes
        re-entrancy that crashes Revit.
      - Status updates are always deferred via Dispatcher.BeginInvoke so they
        never run mid-event.
      - Apply: one bulk Transaction over all dirty rows, then grid rebuild.
      - Template apply: a separate Transaction (does not go through the dirty set).
    """

    def __init__(self):
        wpf.LoadComponent(self, PATH_XAML)

        # Internal state
        self._dirty_ids      = set()   # int ElementIds with pending changes
        self._is_loading     = False   # True while populating DataTable (suppresses CellEditEnding)
        self._template_dict  = {}      # {name: ElementId}  — loaded once
        self._workset_dict   = {}      # {name: WorksetId}  — loaded once
        self._scope_box_dict = {}      # {name: ElementId}  — loaded once
        self._dt_views       = None    # DataTable for Views tab
        self._dt_templates   = None    # DataTable for Templates tab
        self._active_type_filter = ''  # '' = All; otherwise a ViewTypeName string
        self._search_text    = ''      # current search box text

        self._initial_load()

    # =========================================================================
    # [6-A] SETUP — initial data load
    # =========================================================================

    def _initial_load(self):
        """Entry point: loads all model data and populates both grids."""
        output.print_md('**[6-A] View Manager — loading...**')
        try:
            self._load_supporting_data()
        except Exception:
            output.print_md('**[ERROR] [6-A] Supporting data load failed:**')
            output.print_md('```\n{0}\n```'.format(traceback.format_exc()))

        try:
            self._load_views_grid()
        except Exception:
            output.print_md('**[ERROR] [6-A] Views grid load failed:**')
            output.print_md('```\n{0}\n```'.format(traceback.format_exc()))

        try:
            self._load_templates_grid()
        except Exception:
            output.print_md('**[ERROR] [6-A] Templates grid load failed:**')
            output.print_md('```\n{0}\n```'.format(traceback.format_exc()))

        self._update_status()
        output.print_md('**[6-A] View Manager — ready.**')

    def _load_supporting_data(self):
        """
        Reads templates, worksets, scope boxes.
        Sets ItemsSource on all dynamic combo columns in the views grid.
        """
        self._template_dict  = get_view_templates(doc)
        self._workset_dict   = get_user_worksets(doc)
        self._scope_box_dict = get_scope_boxes(doc)

        template_names  = [NO_TEMPLATE_LABEL] + sorted(self._template_dict.keys())
        workset_names   = sorted(self._workset_dict.keys()) if self._workset_dict else [NO_WORKSET_LABEL]
        scope_box_names = [NO_SCOPE_BOX_LABEL] + sorted(self._scope_box_dict.keys())

        # Dynamic combo columns — accessed by Header string.
        # (x:Name on DataGridColumn is unreliable in IronPython; use _get_column instead)
        col_scale         = self._get_column(self.UI_views_grid, 'View Scale')
        col_template      = self._get_column(self.UI_views_grid, 'View Template')
        col_workset       = self._get_column(self.UI_views_grid, 'Workset')
        col_scope_box     = self._get_column(self.UI_views_grid, 'Scope Box')
        col_annot_crop    = self._get_column(self.UI_views_grid, 'Annotation Crop')
        col_crop_view     = self._get_column(self.UI_views_grid, 'Crop View')
        col_crop_visible  = self._get_column(self.UI_views_grid, 'Crop Region Visible')
        col_section_box   = self._get_column(self.UI_views_grid, 'Section Box')

        if col_scale:        col_scale.ItemsSource        = VIEW_SCALES
        if col_template:     col_template.ItemsSource     = template_names
        if col_workset:      col_workset.ItemsSource      = workset_names
        if col_scope_box:    col_scope_box.ItemsSource    = scope_box_names
        if col_annot_crop:   col_annot_crop.ItemsSource   = YES_NO
        if col_crop_view:    col_crop_view.ItemsSource    = YES_NO
        if col_crop_visible: col_crop_visible.ItemsSource = YES_NO
        if col_section_box:  col_section_box.ItemsSource  = YES_NO

        output.print_md('&nbsp;&nbsp;&nbsp;[OK] Templates: {0} | Worksets: {1} | Scope Boxes: {2}'.format(
            len(self._template_dict), len(self._workset_dict), len(self._scope_box_dict)))

    def _load_views_grid(self):
        """
        Builds and binds the views DataTable.
        Does NOT subscribe to DataTable.RowChanged — dirty tracking is handled
        entirely by UIe_views_cell_edit_ending to avoid WPF re-entrancy crashes.
        """
        self._is_loading = True
        try:
            all_views = get_all_views(doc)
            self._dt_views = build_views_datatable(all_views)
            self.UI_views_grid.ItemsSource = self._dt_views.DefaultView
            output.print_md('&nbsp;&nbsp;&nbsp;[OK] Loaded {0} views'.format(len(all_views)))
        finally:
            self._is_loading = False

    def _load_templates_grid(self):
        """Builds and binds the templates DataTable (read-only grid)."""
        all_views = get_all_views(doc)
        self._dt_templates = build_templates_datatable(doc, self._template_dict, all_views)
        self.UI_templates_grid.ItemsSource = self._dt_templates.DefaultView
        output.print_md('&nbsp;&nbsp;&nbsp;[OK] Loaded {0} templates'.format(
            self._dt_templates.Rows.Count))

    def _rebuild_views_grid(self):
        """
        Rebuilds the views DataTable from the current model state.
        Called after any transaction that modifies views (Apply / Template Apply).
        Resets dirty tracking.
        """
        self._dirty_ids.clear()
        self._load_views_grid()
        self._load_templates_grid()
        self._update_status()

    # =========================================================================
    # [6-B] STATUS BAR
    # =========================================================================

    def _update_status(self):
        """Refreshes all four Run elements in the status bar."""
        try:
            total   = self._dt_views.Rows.Count if self._dt_views else 0
            sel     = self.UI_views_grid.SelectedItems.Count
            dirty   = len(self._dirty_ids)
            self.UI_lbl_sel_count.Text     = str(sel)
            self.UI_lbl_total_count.Text   = str(total)
            self.UI_lbl_mod_count.Text     = str(dirty)
            self.UI_lbl_pending_count.Text = str(dirty)
        except Exception:
            pass  # Never interrupt the UI for a status update failure

    # =========================================================================
    # [6-C] DIRTY TRACKING
    # =========================================================================
    # Dirty tracking is done in UIe_views_cell_edit_ending (see [6-E]).
    # DataTable.RowChanged is NOT subscribed — it fires synchronously during
    # WPF edit operations and modifying WPF elements from inside it causes
    # re-entrancy that crashes Revit.

    # =========================================================================
    # [6-D] UTILITY
    # =========================================================================

    def _get_column(self, datagrid, header_text):
        """Returns the DataGridColumn whose Header matches header_text, or None."""
        for col in datagrid.Columns:
            if str(col.Header) == header_text:
                return col
        return None

    def _confirm(self, message):
        """Shows a Yes/No MessageBox. Returns True if user clicks Yes."""
        result = MessageBox.Show(
            message,
            'OA-Tools | View Manager',
            MessageBoxButton.YesNo
        )
        return str(result) == 'Yes'

    def _alert(self, message):
        """Shows an OK MessageBox."""
        MessageBox.Show(message, 'OA-Tools | View Manager', MessageBoxButton.OK)

    # =========================================================================
    # [6-E] GRID EVENTS
    # =========================================================================

    def UIe_views_selection_changed(self, sender, e):
        self._update_status()

    def UIe_views_cell_edit_ending(self, sender, e):
        """
        Tracks dirty rows and defers the status bar update.

        CRITICAL RULES — both prevent Revit crashes:
        1. Never call CommitEdit() here. CellEditEnding is itself called BY
           CommitEdit internally; calling it again creates infinite recursion
           that overflows the stack and crashes Revit.
        2. Never modify WPF elements synchronously here. The DataGrid is in the
           middle of an edit operation; touching the visual tree re-entrantly
           can corrupt WPF state and crash Revit. Use Dispatcher.BeginInvoke
           to defer any UI update until after the current event chain finishes.
        """
        if self._is_loading:
            return
        if str(e.EditAction) == 'Commit':
            try:
                # e.Row.Item is the DataRowView — read ElementId before the
                # row commits so we always capture the correct identity.
                row_view = e.Row.Item
                eid = int(row_view['ElementId'])
                self._dirty_ids.add(eid)
                # Defer status bar update to after this event chain finishes.
                self.Dispatcher.BeginInvoke(Action(self._update_status))
            except Exception:
                pass

    def UIe_tab_changed(self, sender, e):
        self._update_status()

    # =========================================================================
    # [6-F] TOOLBAR — Views tab
    # =========================================================================

    def UIe_btn_reload_click(self, sender, e):
        """Reloads all data from model, discarding pending changes."""
        if self._dirty_ids:
            if not self._confirm(
                'You have {0} unsaved change(s).\nReload and discard them?'.format(
                    len(self._dirty_ids))):
                return
        output.print_md('**[6-F] Reload requested.**')
        self._rebuild_views_grid()
        self._load_supporting_data()

    def UIe_btn_select_all_click(self, sender, e):
        self.UI_views_grid.SelectAll()
        self._update_status()

    def UIe_btn_deselect_click(self, sender, e):
        self.UI_views_grid.UnselectAll()
        self._update_status()

    def UIe_views_search_changed(self, sender, e):
        """Filters the views grid by view name."""
        try:
            self._search_text = self.UI_views_search.Text.strip()
            self._apply_grid_filter()
        except Exception as ex:
            output.print_md('**[WARN] Search filter error: {0}**'.format(str(ex)))

    def UIe_type_filter_click(self, sender, e):
        """
        Handles clicks on the type-filter toggle buttons.
        Each button carries its filter value in the Tag property.
        Highlight the active button, clear the rest, apply the filter.
        """
        try:
            tag = str(sender.Tag) if sender.Tag is not None else ''
            self._active_type_filter = tag
            # Update button highlight via IsChecked-like background swap
            for child in self.UI_type_filter_bar.Children:
                is_active = (str(child.Tag) if child.Tag is not None else '') == tag
                child.Background = self.Resources['accent'] if is_active else self.Resources['bg2']
            self._apply_grid_filter()
        except Exception as ex:
            output.print_md('**[WARN] Type filter error: {0}**'.format(str(ex)))

    def _apply_grid_filter(self):
        """
        Combines _active_type_filter and _search_text into a single DataView.RowFilter.
        Uses AND when both are active.
        """
        if self._dt_views is None:
            return
        parts = []
        if self._active_type_filter:
            parts.append("ViewTypeName = '{0}'".format(self._active_type_filter))
        if self._search_text:
            safe = self._search_text.replace("'", "''")
            parts.append("ViewName LIKE '%{0}%'".format(safe))
        self._dt_views.DefaultView.RowFilter = ' AND '.join(parts)

    # =========================================================================
    # [6-G] TOOLBAR — View Templates tab
    # =========================================================================

    def UIe_template_search_changed(self, sender, e):
        """Filters the templates grid by template name."""
        try:
            text = self.UI_template_search.Text.strip().replace("'", "''")
            if text:
                self._dt_templates.DefaultView.RowFilter = "TemplateName LIKE '%{0}%'".format(text)
            else:
                self._dt_templates.DefaultView.RowFilter = ''
        except Exception as ex:
            output.print_md('**[WARN] Template search error: {0}**'.format(str(ex)))

    def UIe_btn_apply_template_click(self, sender, e):
        """Applies the highlighted template to every selected row in the Views tab."""
        selected_template_row = self.UI_templates_grid.SelectedItem
        if selected_template_row is None:
            self._alert('Select a template in the list first.')
            return

        selected_view_rows = list(self.UI_views_grid.SelectedItems)
        if not selected_view_rows:
            self._alert('Select one or more views in the Views tab first.')
            return

        template_name = str(selected_template_row['TemplateName'])

        if self._dirty_ids:
            if not self._confirm(
                'Applying a template will refresh the grid and discard '
                '{0} pending change(s).\nContinue?'.format(len(self._dirty_ids))):
                return

        self._apply_template_to_selected(template_name, selected_view_rows)

    def UIe_btn_clear_template_click(self, sender, e):
        """Removes the view template from every selected view."""
        selected_view_rows = list(self.UI_views_grid.SelectedItems)
        if not selected_view_rows:
            self._alert('Select one or more views in the Views tab first.')
            return

        if self._dirty_ids:
            if not self._confirm(
                'Clearing templates will refresh the grid and discard '
                '{0} pending change(s).\nContinue?'.format(len(self._dirty_ids))):
                return

        self._apply_template_to_selected(NO_TEMPLATE_LABEL, selected_view_rows)

    # =========================================================================
    # [6-F2] DUPLICATE VIEWS
    # =========================================================================

    def UIe_btn_duplicate_click(self, sender, e):
        """Opens the Duplicate dialog, then runs the duplicate transaction."""
        selected_rows = list(self.UI_views_grid.SelectedItems)
        if not selected_rows:
            self._alert('Select one or more views to duplicate first.')
            return

        # Check: Sheets and Schedules cannot be duplicated
        bad = [str(r['ViewTypeName']) for r in selected_rows
               if str(r['ViewTypeName']) in ('Sheet', 'Schedule', 'Legend')]
        if bad:
            self._alert(
                'The following view types cannot be duplicated:\n{0}\n\n'
                'Deselect them and try again.'.format(', '.join(set(bad))))
            return

        try:
            dlg = OA_DuplicateDialog()
        except Exception:
            output.print_md('**[ERROR] [6-F2] Could not open Duplicate dialog:**')
            output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
            return

        if not dlg.ShowDialog():
            return  # user cancelled

        suffix_list = dlg.get_suffixes()
        dup_option  = dlg.get_dup_option()

        if not suffix_list:
            self._alert('Enter at least one suffix (or leave blank for a plain copy).')
            return

        source_views = []
        for dr in selected_rows:
            eid = int(dr['ElementId'])
            v   = doc.GetElement(ElementId(eid))
            if v:
                source_views.append(v)

        output.print_md('**[6-F2] Duplicating {0} view(s) × {1} suffix(es)...**'.format(
            len(source_views), len(suffix_list)))

        t = Transaction(doc, 'OA-Tools: View Manager -- Duplicate Views')
        try:
            t.Start()
            created, errors, msgs = duplicate_views(doc, source_views, suffix_list, dup_option)
            t.Commit()
            output.print_md('**[6-F2] Transaction committed -- OK**')
        except Exception as ex:
            try:
                t.RollBack()
                output.print_md('**[6-F2] Transaction rolled back.**')
            except Exception as rb_ex:
                output.print_md('**[WARN] RollBack failed: {0}**'.format(str(rb_ex)))
            output.print_md('**[ERROR] [6-F2]:**')
            output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
            TaskDialog.Show('OA-Tools Error [Duplicate]', str(ex))
            return

        self._rebuild_views_grid()
        output.print_md('---')
        output.print_md(
            '## Duplicate Summary\n| | |\n|---|---|\n'
            '| Created | {0} |\n| Errors  | {1} |'.format(created, errors))

    # =========================================================================
    # [6-F3] RENAME VIEWS
    # =========================================================================

    def UIe_btn_rename_click(self, sender, e):
        """Opens the Rename dialog for prefix/suffix on selected views."""
        selected_rows = list(self.UI_views_grid.SelectedItems)
        if not selected_rows:
            self._alert('Select one or more views to rename first.')
            return

        try:
            dlg = OA_RenameDialog()
        except Exception:
            output.print_md('**[ERROR] [6-F3] Could not open Rename dialog:**')
            output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
            return

        if not dlg.ShowDialog():
            return  # user cancelled

        prefix = dlg.get_prefix()
        suffix = dlg.get_suffix()

        if not prefix and not suffix:
            self._alert('Enter at least a prefix or a suffix.')
            return

        source_views = []
        for dr in selected_rows:
            eid = int(dr['ElementId'])
            v   = doc.GetElement(ElementId(eid))
            if v:
                source_views.append(v)

        output.print_md('**[6-F3] Renaming {0} view(s) — prefix="{1}" suffix="{2}"...**'.format(
            len(source_views), prefix, suffix))

        t = Transaction(doc, 'OA-Tools: View Manager -- Rename Views')
        try:
            t.Start()
            renamed, errors = rename_views(doc, source_views, prefix, suffix)
            t.Commit()
            output.print_md('**[6-F3] Transaction committed -- OK**')
        except Exception as ex:
            try:
                t.RollBack()
                output.print_md('**[6-F3] Transaction rolled back.**')
            except Exception as rb_ex:
                output.print_md('**[WARN] RollBack failed: {0}**'.format(str(rb_ex)))
            output.print_md('**[ERROR] [6-F3]:**')
            output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
            TaskDialog.Show('OA-Tools Error [Rename]', str(ex))
            return

        self._rebuild_views_grid()
        output.print_md('---')
        output.print_md(
            '## Rename Summary\n| | |\n|---|---|\n'
            '| Renamed | {0} |\n| Errors  | {1} |'.format(renamed, errors))

    def UIe_btn_apply_click(self, sender, e):
        """Commits all pending changes to the model in a single bulk Transaction."""
        success = self._apply_all_changes()
        if success:
            self._rebuild_views_grid()

    def UIe_btn_cancel_click(self, sender, e):
        self.Close()

    # =========================================================================
    # [6-I] HEADER
    # =========================================================================

    def UIe_header_drag(self, sender, e):
        if e.LeftButton == MouseButtonState.Pressed:
            self.DragMove()

    def UIe_header_btn_close(self, sender, e):
        self.Close()
        sys.exit()

    # =========================================================================
    # [6-J] TRANSACTION — bulk apply all dirty rows
    # =========================================================================

    def _apply_all_changes(self):
        """
        One bulk Transaction over every dirty row.
        Returns True on success (or nothing to apply), False on transaction failure.

        Pattern:
          t.Start()
          for each dirty row → apply_row_to_view()
          t.Commit()
          on exception → t.RollBack()
        """
        if not self._dirty_ids:
            self._alert('No pending changes to apply.')
            output.print_md('**[6-J] No pending changes.**')
            return False

        # Build (ElementId_int, DataRow) pairs for every dirty row
        rows_to_apply = []
        for dr in self._dt_views.Rows:
            eid = int(dr['ElementId'])
            if eid in self._dirty_ids:
                rows_to_apply.append((eid, dr))

        output.print_md('**[6-J] Applying {0} modified view(s)...**'.format(len(rows_to_apply)))

        success_count = 0
        error_count   = 0

        t = Transaction(doc, 'OA-Tools: View Manager -- Batch Apply')
        try:
            t.Start()
            output.print_md('**[6-J] Transaction started -- OK**')

            for eid, dr in rows_to_apply:
                view_elem = doc.GetElement(ElementId(eid))
                if view_elem is None:
                    output.print_md('**[WARN] View ID {0} not found — skipped.**'.format(eid))
                    error_count += 1
                    continue
                try:
                    apply_row_to_view(view_elem, dr, self._template_dict, self._workset_dict, self._scope_box_dict)
                    output.print_md('&nbsp;&nbsp;&nbsp;[OK] {0}'.format(str(dr['ViewName'])))
                    success_count += 1
                except Exception as row_ex:
                    output.print_md('**[WARN] {0} — {1}**'.format(
                        str(dr['ViewName']), str(row_ex)))
                    error_count += 1

            t.Commit()
            output.print_md('**[6-J] Transaction committed -- OK**')

        except Exception as ex:
            try:
                t.RollBack()
                output.print_md('**[6-J] Transaction rolled back.**')
            except Exception as rb_ex:
                output.print_md('**[WARN] RollBack also failed: {0}**'.format(str(rb_ex)))
            output.print_md('**[ERROR] [6-J] Bulk apply failed:**')
            output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
            TaskDialog.Show('OA-Tools Error [View Manager]', str(ex))
            return False

        self._dirty_ids.clear()
        output.print_md('---')
        output.print_md(
            '## Apply Summary\n'
            '| | |\n|---|---|\n'
            '| Applied OK | {0} |\n'
            '| Errors / skipped | {1} |'.format(success_count, error_count)
        )
        return True

    # =========================================================================
    # [6-K] TRANSACTION — template apply (separate from bulk apply)
    # =========================================================================

    def _apply_template_to_selected(self, template_name, selected_data_rows):
        """
        Dedicated Transaction to assign (or clear) a view template on selected views.
        Kept separate from the bulk apply so the user can mix both workflows
        without confusion about what ended up in the undo stack.
        """
        count = len(selected_data_rows)
        output.print_md('**[6-K] Applying template "{0}" to {1} view(s)...**'.format(
            template_name, count))

        success_count = 0
        error_count   = 0

        t = Transaction(doc, 'OA-Tools: View Manager -- Apply Template')
        try:
            t.Start()
            output.print_md('**[6-K] Transaction started -- OK**')

            for dr in selected_data_rows:
                try:
                    eid = int(dr['ElementId'])
                    view_elem = doc.GetElement(ElementId(eid))
                    if view_elem is None:
                        error_count += 1
                        continue
                    write_view_template(view_elem, template_name, self._template_dict)
                    output.print_md('&nbsp;&nbsp;&nbsp;[OK] {0}'.format(str(dr['ViewName'])))
                    success_count += 1
                except Exception as row_ex:
                    output.print_md('**[WARN] {0} — {1}**'.format(
                        str(dr.get('ViewName', '?')), str(row_ex)))
                    error_count += 1

            t.Commit()
            output.print_md('**[6-K] Transaction committed -- OK**')

        except Exception as ex:
            try:
                t.RollBack()
                output.print_md('**[6-K] Transaction rolled back.**')
            except Exception as rb_ex:
                output.print_md('**[WARN] RollBack also failed: {0}**'.format(str(rb_ex)))
            output.print_md('**[ERROR] [6-K] Template apply failed:**')
            output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
            TaskDialog.Show('OA-Tools Error [View Manager]', str(ex))
            return

        # Refresh grid to reflect the applied template values
        self._rebuild_views_grid()

        output.print_md('---')
        output.print_md(
            '## Template Summary\n'
            '| | |\n|---|---|\n'
            '| Applied OK | {0} |\n'
            '| Errors / skipped | {1} |'.format(success_count, error_count)
        )




# =============================================================================
# STEP 6-B -- DUPLICATE DIALOG
# =============================================================================

class OA_DuplicateDialog(Window):
    """
    Small modal dialog for the Duplicate Views operation.

    Fields:
      - Suffixes  : comma-separated list of suffixes (e.g. "-LC, -HC, -FIRE")
                    Leave blank for a single plain copy.
      - Mode      : Duplicate / With Detailing / As Dependent

    Returns:
      ShowDialog() → True if user clicked Duplicate, False/None if cancelled.
      get_suffixes() → list of stripped suffix strings (at least [''] for plain copy)
      get_dup_option() → ViewDuplicateOption enum value
    """

    def __init__(self):
        wpf.LoadComponent(self, PATH_XAML_DUP)
        self._confirmed = False

    def get_suffixes(self):
        """Returns list of suffix strings from the comma-separated input."""
        try:
            raw = self.UI_dup_suffixes.Text.strip()
            if not raw:
                return ['']   # plain copy, no suffix
            parts = [s.strip() for s in raw.split(',') if s.strip() or s == '']
            return parts if parts else ['']
        except Exception:
            return ['']

    def get_dup_option(self):
        """Returns the selected ViewDuplicateOption."""
        try:
            tag = str(self.UI_dup_mode.SelectedItem.Tag)
            for label, option in DUPLICATE_OPTIONS:
                if label == tag:
                    return option
        except Exception:
            pass
        return ViewDuplicateOption.Duplicate

    def ShowDialog(self):
        """Blocks until the user clicks Duplicate or Cancel."""
        import clr as _clr
        _clr.AddReference('System.Windows.Forms')
        super(OA_DuplicateDialog, self).ShowDialog()
        return self._confirmed

    def UIe_btn_ok_click(self, sender, e):
        self._confirmed = True
        self.Close()

    def UIe_btn_cancel_click(self, sender, e):
        self._confirmed = False
        self.Close()

    def UIe_header_drag(self, sender, e):
        if e.LeftButton == MouseButtonState.Pressed:
            self.DragMove()


# =============================================================================
# STEP 6-C -- RENAME DIALOG
# =============================================================================

class OA_RenameDialog(Window):
    """
    Small modal dialog for the Rename Views operation.

    Fields:
      - Prefix  : text prepended to every selected view name
      - Suffix  : text appended to every selected view name

    Both can be used together. At least one must be non-empty.
    """

    def __init__(self):
        wpf.LoadComponent(self, PATH_XAML_RENAME)
        self._confirmed = False

    def get_prefix(self):
        try:
            return self.UI_rename_prefix.Text.strip()
        except Exception:
            return ''

    def get_suffix(self):
        try:
            return self.UI_rename_suffix.Text.strip()
        except Exception:
            return ''

    def ShowDialog(self):
        super(OA_RenameDialog, self).ShowDialog()
        return self._confirmed

    def UIe_btn_ok_click(self, sender, e):
        self._confirmed = True
        self.Close()

    def UIe_btn_cancel_click(self, sender, e):
        self._confirmed = False
        self.Close()

    def UIe_header_drag(self, sender, e):
        if e.LeftButton == MouseButtonState.Pressed:
            self.DragMove()


# =============================================================================
# STEP 7 -- MAIN
# =============================================================================

def main():

    # =========================================================================
    # [7-A] Launch window
    # =========================================================================
    output.print_md('**[7-A] Launching View Manager...**')
    try:
        window = OA_ViewManagerWindow()
    except Exception as ex:
        output.print_md('**[ERROR] [7-A] Could not create window:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        TaskDialog.Show('OA-Tools Error', str(ex))
        return

    output.print_md('**[7-A] Window created -- OK**')
    window.ShowDialog()
    output.print_md('**[7-A] View Manager closed.**')


if __name__ == '__main__':
    main()
