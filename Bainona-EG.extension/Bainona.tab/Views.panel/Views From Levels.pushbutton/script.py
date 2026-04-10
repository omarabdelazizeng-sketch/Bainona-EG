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
    WorksetId,
    WorksetKind,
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
from System.Windows import Window, MessageBox, MessageBoxButton, MessageBoxResult
from System.Windows.Input import MouseButtonState
from System.Data import DataTable, DataColumn, DataRowAction


# =============================================================================
# STEP 2 -- VARIABLES
# =============================================================================

output  = pyscript.get_output()
logger  = pyscript.get_logger()

uidoc        = __revit__.ActiveUIDocument   # noqa: F821
doc          = uidoc.Document
app          = __revit__.Application        # noqa: F821
PATH_SCRIPT  = os.path.dirname(__file__)
PATH_XAML    = os.path.join(PATH_SCRIPT, 'ViewManagerUI.xaml')

# --- Display labels ---
NO_TEMPLATE_LABEL = u'\u00abNone\u00bb'   # «None»
NO_WORKSET_LABEL  = u'\u2014'             # —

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
VISUAL_STYLE_MAP = {
    DisplayStyle.Wireframe:        'Wireframe',
    DisplayStyle.HiddenLine:       'Hidden Line',
    DisplayStyle.Shading:          'Shaded',
    DisplayStyle.ShadingWithEdges: 'Shaded with Edges',
    DisplayStyle.FlatColors:       'Consistent Colors',
    DisplayStyle.Realistic:        'Realistic',
}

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


def get_user_worksets(doc):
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
    """Returns the display string for the view's DisplayStyle enum."""
    try:
        return VISUAL_STYLE_MAP.get(view.DisplayStyle, 'Hidden Line')
    except Exception:
        return 'Hidden Line'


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
    """Returns True if Crop View is active."""
    try:
        return bool(view.CropBoxActive)
    except Exception:
        return False


def read_crop_visible(view):
    """Returns True if Crop Region is visible."""
    try:
        return bool(view.CropBoxVisible)
    except Exception:
        return False


def read_section_box(view):
    """Returns True if Section Box is active (3D views only; False for all others)."""
    try:
        if view.ViewType == ViewType.ThreeD:
            return bool(view.IsSectionBoxActive)
    except Exception:
        pass
    return False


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


def write_crop_view(view, enabled):
    """Sets CropBoxActive. Silently skips if the view doesn't support it."""
    try:
        view.CropBoxActive = bool(enabled)
    except Exception:
        pass


def write_crop_visible(view, enabled):
    """Sets CropBoxVisible. Silently skips if the view doesn't support it."""
    try:
        view.CropBoxVisible = bool(enabled)
    except Exception:
        pass


def write_section_box(view, enabled):
    """Sets IsSectionBoxActive on 3D views only. Silent for all other types."""
    try:
        if view.ViewType == ViewType.ThreeD:
            view.IsSectionBoxActive = bool(enabled)
    except Exception:
        pass


def apply_row_to_view(view, data_row, template_dict, workset_dict):
    """
    Master writer — applies every editable DataTable column value to the view.
    Must be called inside an open Transaction.
    Each individual write_* function handles its own errors silently.
    This function raises only on catastrophic failures (e.g., null view).
    """
    write_detail_level(view,   str(data_row['DetailLevelStr']))
    write_discipline(view,     str(data_row['DisciplineStr']))
    write_scale(view,          str(data_row['ScaleStr']))
    write_view_template(view,  str(data_row['ViewTemplateName']), template_dict)
    write_visual_style(view,   str(data_row['VisualStyleStr']))
    write_workset(view,        str(data_row['WorksetName']), workset_dict)
    write_title_on_sheet(view, str(data_row['TitleOnSheet']))
    write_crop_view(view,      data_row['CropViewEnabled'])
    write_crop_visible(view,   data_row['CropVisible'])
    write_section_box(view,    data_row['SectionBoxEnabled'])


# =============================================================================
# STEP 5 -- DATATABLE BUILDERS
# =============================================================================

def build_views_datatable(views):
    """
    Constructs the DataTable that backs the Views DataGrid.
    One row per View element. Returns the populated DataTable.
    """
    dt = DataTable('Views')

    # Identity / read-only display columns
    dt.Columns.Add(DataColumn('ElementId',        int))   # hidden key
    dt.Columns.Add(DataColumn('ViewName',         str))
    dt.Columns.Add(DataColumn('ViewTypeName',     str))

    # Editable columns (must match XAML binding paths exactly)
    dt.Columns.Add(DataColumn('DetailLevelStr',   str))
    dt.Columns.Add(DataColumn('DisciplineStr',    str))
    dt.Columns.Add(DataColumn('ScaleStr',         str))
    dt.Columns.Add(DataColumn('ViewTemplateName', str))
    dt.Columns.Add(DataColumn('VisualStyleStr',   str))
    dt.Columns.Add(DataColumn('WorksetName',      str))
    dt.Columns.Add(DataColumn('TitleOnSheet',     str))

    # Project-info read-only columns
    dt.Columns.Add(DataColumn('AssociatedLevel',  str))

    # Boolean flag columns
    dt.Columns.Add(DataColumn('CropViewEnabled',  bool))
    dt.Columns.Add(DataColumn('CropVisible',      bool))
    dt.Columns.Add(DataColumn('SectionBoxEnabled',bool))

    # --- Phase 2 stubs (add DataColumn here when implementing) ---
    # dt.Columns.Add(DataColumn('SunPath',   bool))
    # dt.Columns.Add(DataColumn('Author',    str))
    # dt.Columns.Add(DataColumn('EditedBy',  str))
    # dt.Columns.Add(DataColumn('ProjectName', str))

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
            row['CropViewEnabled']   = read_crop_view(view)
            row['CropVisible']       = read_crop_visible(view)
            row['SectionBoxEnabled'] = read_section_box(view)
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
        WPF binds DataRowView properties natively — no INotifyPropertyChanged needed.
      - Dirty tracking: DataTable.RowChanged fires on every cell edit.
        The handler adds the ElementId to _dirty_ids (a Python set).
      - Apply: one bulk Transaction over all dirty rows, then grid rebuild.
      - Template apply: a separate Transaction (does not go through the dirty set).
    """

    def __init__(self):
        wpf.LoadComponent(self, PATH_XAML)

        # Internal state
        self._dirty_ids     = set()   # int ElementIds with pending changes
        self._is_loading    = False   # True while populating DataTable (suppresses RowChanged)
        self._template_dict = {}      # {name: ElementId}  — loaded once
        self._workset_dict  = {}      # {name: WorksetId}  — loaded once
        self._dt_views      = None    # DataTable for Views tab
        self._dt_templates  = None    # DataTable for Templates tab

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
        """Reads templates and worksets; sets ItemsSource on the dynamic combo columns."""
        self._template_dict = get_view_templates(doc)
        self._workset_dict  = get_user_worksets(doc)

        template_names = [NO_TEMPLATE_LABEL] + sorted(self._template_dict.keys())
        workset_names  = sorted(self._workset_dict.keys()) if self._workset_dict else [NO_WORKSET_LABEL]

        # Dynamic combo columns — accessed by Header string (x:Name on DataGridColumn
        # is unreliable in IronPython; use the _get_column helper instead)
        col_scale    = self._get_column(self.UI_views_grid, 'Scale')
        col_template = self._get_column(self.UI_views_grid, 'View Template')
        col_workset  = self._get_column(self.UI_views_grid, 'Workset')

        if col_scale:    col_scale.ItemsSource    = VIEW_SCALES
        if col_template: col_template.ItemsSource = template_names
        if col_workset:  col_workset.ItemsSource  = workset_names

        output.print_md('&nbsp;&nbsp;&nbsp;[OK] Templates: {0} | Worksets: {1}'.format(
            len(self._template_dict), len(self._workset_dict)))

    def _load_views_grid(self):
        """Builds and binds the views DataTable. Subscribes to RowChanged."""
        self._is_loading = True
        try:
            all_views = get_all_views(doc)
            self._dt_views = build_views_datatable(all_views)
            # Subscribe AFTER population to avoid false dirty triggers
            self._dt_views.RowChanged += self._on_views_row_changed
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
        # Unsubscribe old event before discarding the DataTable
        if self._dt_views is not None:
            try:
                self._dt_views.RowChanged -= self._on_views_row_changed
            except Exception:
                pass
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

    def _on_views_row_changed(self, sender, e):
        """
        Fires on every DataTable cell change.
        Adds the ElementId to _dirty_ids and refreshes the status bar.
        Skipped while _is_loading is True to prevent false positives during populate.
        """
        if self._is_loading:
            return
        if e.Action == DataRowAction.Change:
            try:
                eid = int(e.Row['ElementId'])
                self._dirty_ids.add(eid)
                self._update_status()
            except Exception:
                pass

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
        Forces an immediate commit so rapid navigation doesn't lose edits.
        Standard pyRevit WPF DataGrid workaround.
        """
        if str(e.EditAction) == 'Commit':
            try:
                self.UI_views_grid.CommitEdit()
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
        """Filters the views grid by view name using DataView.RowFilter (SQL LIKE)."""
        try:
            text = self.UI_views_search.Text.strip().replace("'", "''")
            if text:
                self._dt_views.DefaultView.RowFilter = "ViewName LIKE '%{0}%'".format(text)
            else:
                self._dt_views.DefaultView.RowFilter = ''
        except Exception as ex:
            output.print_md('**[WARN] Search filter error: {0}**'.format(str(ex)))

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
    # [6-H] FOOTER BUTTONS
    # =========================================================================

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
                    apply_row_to_view(view_elem, dr, self._template_dict, self._workset_dict)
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
