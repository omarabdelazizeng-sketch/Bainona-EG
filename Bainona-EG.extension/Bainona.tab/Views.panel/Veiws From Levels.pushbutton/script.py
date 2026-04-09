# -*- coding: utf-8 -*-
__title__   = 'Views From\nLevels'
__author__  = 'Omar Abdelaziz'
__doc__     = """Version = 1.0
Date    = DD.MM.YYYY
_____________________________________________________________________
Description:

Generates Floor Plan, Reflected Ceiling Plan, or Structural Plan
views from selected levels. Each view is named {Prefix}{Level}{Suffix}.
If the resolved name already exists, it is auto-renamed with _1, _2 ...
to avoid collisions. Settings include: View Family Type, View Template
(global or per-level override), Scale, Scope Box, and crop activation.
_____________________________________________________________________
How-To:

1. Click the button.
2. Choose a View Type (Floor Plan / RCP / Structural Plan).
3. Select a View Family Type.
4. Configure Settings: Template, Scale, Scope Box, Crop.
5. Enter an optional Prefix and/or Suffix.
6. Check the levels to generate views for (use the search box to filter).
7. Optionally enable "Override template per level" for per-level control.
8. Click Generate Views.
_____________________________________________________________________
Last Updates:
- [DD.MM.YYYY] v1.0 -- Initial release
_____________________________________________________________________
TODO:
- [FEATURE] Assign Detail Level and Visual Style per generated view
- [FEATURE] Open first generated view automatically after creation
- [FEATURE] Support multiple view types in a single run
- [FEATURE] Export generated view list to CSV for QA
_____________________________________________________________________
"""


# =============================================================================
# STEP 1 -- IMPORTS
# =============================================================================

import os
import sys
import traceback

from Autodesk.Revit.DB import (
    BuiltInCategory,
    BuiltInParameter,
    ElementId,
    FilteredElementCollector,
    Level,
    Transaction,
    ViewFamily,
    ViewFamilyType,
    ViewPlan,
)
from Autodesk.Revit.UI import (
    TaskDialog,
    TaskDialogCommonButtons,
    TaskDialogResult,
)

from pyrevit import script as pyscript
from pyrevit import forms

import clr
clr.AddReference('PresentationFramework')
clr.AddReference('PresentationCore')
clr.AddReference('WindowsBase')

import wpf
from System.Windows       import (
    Window, Thickness, Visibility, CornerRadius,
    GridLength, VerticalAlignment, HorizontalAlignment,
)
from System.Windows.Controls import (
    Grid, ColumnDefinition,
    Border, StackPanel,
    CheckBox, ComboBox, ComboBoxItem,
)
from System.Windows.Input import MouseButtonState

from oa_utils import apply_oa_styles


# =============================================================================
# STEP 2 -- VARIABLES
# =============================================================================

output      = pyscript.get_output()
logger      = pyscript.get_logger()

uidoc       = __revit__.ActiveUIDocument   # noqa: F821
doc         = uidoc.Document
app         = __revit__.Application        # noqa: F821
PATH_SCRIPT = os.path.dirname(__file__)


# =============================================================================
# STEP 3 -- COLLECTOR FUNCTIONS
# =============================================================================

def get_all_levels(doc):
    """
    Returns all Level elements in the document sorted by elevation
    (lowest first). Returns an empty list if none found.
    """
    levels = (
        FilteredElementCollector(doc)
        .OfClass(Level)
        .WhereElementIsNotElementType()
        .ToElements()
    )
    return sorted(levels, key=lambda lvl: lvl.Elevation)


def get_view_family_types(doc, view_family):
    """
    Returns all ViewFamilyType elements whose ViewFamily matches
    the given ViewFamily enum value, sorted by name.
    Returns an empty list if none found.
    """
    all_vfts = (
        FilteredElementCollector(doc)
        .OfClass(ViewFamilyType)
        .ToElements()
    )
    return sorted(
        [vft for vft in all_vfts if vft.ViewFamily == view_family],
        key=lambda v: v.Name,
    )


def get_view_templates(doc):
    """
    Returns all ViewPlan elements that are view templates,
    sorted alphabetically by name. Returns an empty list if none found.
    """
    views = (
        FilteredElementCollector(doc)
        .OfClass(ViewPlan)
        .WhereElementIsNotElementType()
        .ToElements()
    )
    return sorted(
        [v for v in views if v.IsTemplate],
        key=lambda v: v.Name,
    )


def get_scope_boxes(doc):
    """
    Returns all Scope Box (Volume of Interest) elements in the document,
    sorted by name. Returns an empty list if none found.
    """
    boxes = (
        FilteredElementCollector(doc)
        .OfCategory(BuiltInCategory.OST_VolumeOfInterest)
        .WhereElementIsNotElementType()
        .ToElements()
    )
    return sorted(boxes, key=lambda b: b.Name)


def get_standard_scales():
    """
    Returns the standard scale options as a list of (display_name, int_or_None).
    None represents 'From Template' (do not override the view's scale).
    """
    return [
        ('From Template', None),
        ('1 : 1',    1),
        ('1 : 2',    2),
        ('1 : 5',    5),
        ('1 : 10',   10),
        ('1 : 20',   20),
        ('1 : 25',   25),
        ('1 : 50',   50),
        ('1 : 75',   75),
        ('1 : 100',  100),
        ('1 : 150',  150),
        ('1 : 200',  200),
        ('1 : 250',  250),
        ('1 : 500',  500),
        ('1 : 1000', 1000),
    ]


# =============================================================================
# STEP 4 -- APPLICATOR FUNCTIONS
# =============================================================================

def resolve_view_name(doc, base_name):
    """
    Returns (final_name, was_renamed).
    If base_name is unique among ViewPlan names, returns it unchanged.
    Otherwise appends _1, _2, ... until a unique name is found.
    Collects the full existing-name set once to avoid repeated API calls.
    """
    existing = set(
        v.Name for v in FilteredElementCollector(doc)
            .OfClass(ViewPlan)
            .WhereElementIsNotElementType()
            .ToElements()
    )
    if base_name not in existing:
        return base_name, False

    counter = 1
    while True:
        candidate = '{0}_{1}'.format(base_name, counter)
        if candidate not in existing:
            return candidate, True
        counter += 1


def apply_view_template(view, template_id, output):
    """
    Assigns template_id to the view's ViewTemplateId property.
    Skips silently if template_id is None or InvalidElementId (= no template).
    Logs a warning and returns False if the assignment raises.

    IMPORTANT: call this BEFORE apply_scale / apply_scope_box, because a
    template may lock those parameters.
    """
    if template_id is None or template_id == ElementId.InvalidElementId:
        return True
    try:
        view.ViewTemplateId = template_id
        return True
    except Exception as ex:
        output.print_md(
            '**[WARN]** Template could not be applied to "{0}": {1}'.format(
                view.Name, str(ex)
            )
        )
        return False


def apply_scale(view, scale_value, output):
    """
    Sets view.Scale to scale_value.
    Does nothing if scale_value is None ('From Template').
    Warns if the scale is locked by an applied view template.
    Returns True on success.
    """
    if scale_value is None:
        return True
    try:
        view.Scale = scale_value
        return True
    except Exception as ex:
        output.print_md(
            '**[WARN]** Scale could not be set on "{0}" '
            '(probably locked by template): {1}'.format(view.Name, str(ex))
        )
        return False


def apply_scope_box(view, scope_box_id, output):
    """
    Associates a scope box element with the view via the
    VIEWER_VOLUME_OF_INTEREST_CROP built-in parameter.
    Does nothing if scope_box_id is None.
    Warns if the parameter is missing or read-only (template lock).
    Returns True on success.
    """
    if scope_box_id is None:
        return True
    try:
        param = view.get_Parameter(BuiltInParameter.VIEWER_VOLUME_OF_INTEREST_CROP)
        if param is None:
            output.print_md(
                '**[WARN]** Scope Box parameter not found on "{0}".'.format(view.Name)
            )
            return False
        if param.IsReadOnly:
            output.print_md(
                '**[WARN]** Scope Box is read-only on "{0}" '
                '(locked by template?).'.format(view.Name)
            )
            return False
        param.Set(scope_box_id)
        return True
    except Exception as ex:
        output.print_md(
            '**[WARN]** Scope Box could not be applied to "{0}": {1}'.format(
                view.Name, str(ex)
            )
        )
        return False


def apply_crop(view, crop_active, output):
    """
    Sets the crop region state on the view.
    CropBoxVisible is always set to match CropBoxActive.
    Returns True on success.
    """
    try:
        view.CropBoxActive  = crop_active
        view.CropBoxVisible = crop_active
        return True
    except Exception as ex:
        output.print_md(
            '**[WARN]** Crop could not be set on "{0}": {1}'.format(
                view.Name, str(ex)
            )
        )
        return False


# =============================================================================
# STEP 5 -- CREATION CORE
# =============================================================================

def create_single_view(doc, output, level, vft_id, settings):
    """
    Creates one ViewPlan from 'level' using 'vft_id', then applies all settings.
    Each call owns a single Transaction — failures are isolated per view.

    settings dict keys:
        prefix       (str)               -- view name prefix
        suffix       (str)               -- view name suffix
        template_id  (ElementId | None)  -- None = no template
        scale        (int | None)        -- None = from template
        scope_box_id (ElementId | None)  -- None = no scope box
        crop_active  (bool)              -- activate crop region?

    Returns:
        dict with keys:
            status        ('created' | 'renamed' | 'failed')
            original_name (str)   -- resolved name before _1/_2 check
            final_name    (str)   -- actual name given to the view
            level_name    (str)
            error         (str | None)
    """
    prefix    = settings.get('prefix', '')
    suffix    = settings.get('suffix', '')
    base_name = '{0}{1}{2}'.format(prefix, level.Name, suffix)

    final_name, was_renamed = resolve_view_name(doc, base_name)

    t = Transaction(doc, 'OA-Tools: Create View - {0}'.format(final_name))
    try:
        t.Start()

        new_view      = ViewPlan.Create(doc, vft_id, level.Id)
        new_view.Name = final_name

        # Apply template FIRST — it may lock scale / scope box parameters.
        apply_view_template(new_view, settings.get('template_id'), output)
        apply_scale(new_view,         settings.get('scale'),       output)
        apply_scope_box(new_view,     settings.get('scope_box_id'), output)
        apply_crop(new_view,          settings.get('crop_active', False), output)

        t.Commit()

        return {
            'status'       : 'renamed' if was_renamed else 'created',
            'original_name': base_name,
            'final_name'   : final_name,
            'level_name'   : level.Name,
            'error'        : None,
        }

    except Exception:
        try:
            t.RollBack()
        except Exception as rb_ex:
            output.print_md(
                '**[WARN]** RollBack also failed for "{0}": {1}'.format(
                    final_name, str(rb_ex)
                )
            )
        return {
            'status'       : 'failed',
            'original_name': base_name,
            'final_name'   : final_name,
            'level_name'   : level.Name,
            'error'        : traceback.format_exc(),
        }


# =============================================================================
# STEP 6 -- CLASSES
# =============================================================================

class OA_GenerateViewsWindow(Window):
    """
    WPF dialog for the Views From Levels button.

    After ShowDialog() returns, read:
        .cancelled  (bool)          -- True if user closed without running
        .result     (list of dicts) -- one entry per selected level:
                                       {level, vft_id, template_id}
        .settings   (dict)          -- prefix, suffix, scale,
                                       scope_box_id, crop_active

    Design decisions reflected here:
        - Global template as default.
        - Override per-level: combos appear when override checkbox is ON.
          They are synced from global when override is first turned ON.
          Subsequent changes to global do NOT reset per-level combos.
        - Select All / Deselect All only affect currently visible rows
          (i.e., rows that pass the current search filter).
    """

    # Map RadioButton Content string → ViewFamily enum.
    # Defined at class level so UIe_radio_changed can access it before
    # __init__ completes (WPF may fire Checked during LoadComponent).
    _VF_MAP = {
        'Floor Plan'            : ViewFamily.FloorPlan,
        'Reflected Ceiling Plan': ViewFamily.CeilingPlan,
        'Structural Plan'       : ViewFamily.StructuralPlan,
    }

    def __init__(self):
        # ── pre-load Revit data before XAML is created ──────────────
        self._levels           = get_all_levels(doc)
        self._template_options = self._build_template_options()
        self._scope_options    = self._build_scope_options()
        self._level_data       = []   # populated in _build_all_level_rows
        self._override_active  = False

        # ── load XAML ───────────────────────────────────────────────
        xaml_path = os.path.join(PATH_SCRIPT, 'GenerateViewsUI.xaml')
        wpf.LoadComponent(self, xaml_path)

        # ── merge OAStyles (must be after LoadComponent) ─────────────
        apply_oa_styles(self)

        # ── populate dropdowns ───────────────────────────────────────
        self._populate_vft_combo('Floor Plan')
        self._fill_combo(self.UI_template_combo, self._template_options)
        self._fill_combo(self.UI_scale_combo,    get_standard_scales())
        self._fill_combo(self.UI_scope_combo,    self._scope_options)

        # ── build level rows and show them ──────────────────────────
        self._build_all_level_rows()
        self._refresh_levels_display('')

        # ── initial name preview ─────────────────────────────────────
        self._update_preview()

        # ── result state (read by main after ShowDialog) ─────────────
        self.cancelled = True
        self.result    = []
        self.settings  = {}

    # ─────────────────────────────────────────────────────────────────
    # Internal: data builders
    # ─────────────────────────────────────────────────────────────────

    def _build_template_options(self):
        """
        Returns [(display_name, ElementId), ...] for the template dropdowns.
        First entry is always 'None' (no template → ElementId.InvalidElementId).
        """
        templates = get_view_templates(doc)
        options   = [('— None —', ElementId.InvalidElementId)]
        options  += [(t.Name, t.Id) for t in templates]
        return options

    def _build_scope_options(self):
        """
        Returns [(display_name, ElementId | None), ...] for the scope box dropdown.
        First entry is always 'None' (no scope box → Python None).
        """
        boxes   = get_scope_boxes(doc)
        options = [('— None —', None)]
        options += [(b.Name, b.Id) for b in boxes]
        return options

    # ─────────────────────────────────────────────────────────────────
    # Internal: UI helpers
    # ─────────────────────────────────────────────────────────────────

    def _fill_combo(self, combo, options):
        """
        Populates a ComboBox from a list of (display_name, tag_value) tuples.
        tag_value is stored on ComboBoxItem.Tag for retrieval later.
        Selects the first item automatically.
        """
        combo.Items.Clear()
        for (name, value) in options:
            item         = ComboBoxItem()
            item.Content = name
            item.Tag     = value
            combo.Items.Add(item)
        if combo.Items.Count > 0:
            combo.SelectedIndex = 0

    def _populate_vft_combo(self, family_label):
        """Refills UI_vft_combo with ViewFamilyTypes for the active view type."""
        vf   = self._VF_MAP.get(family_label, ViewFamily.FloorPlan)
        vfts = get_view_family_types(doc, vf)
        self._fill_combo(
            self.UI_vft_combo,
            [(vft.Name, vft.Id) for vft in vfts],
        )

    def _get_combo_tag(self, combo):
        """
        Returns the Tag of the selected ComboBoxItem, or None if nothing selected.
        Used to extract ElementId / scale int / None from a combo.
        """
        item = combo.SelectedItem
        return item.Tag if item is not None else None

    def _update_preview(self):
        """
        Refreshes UI_name_preview using the first level name as a sample,
        or the placeholder text 'Level Name' if no levels exist.
        """
        try:
            prefix = self.UI_prefix.Text
            suffix = self.UI_suffix.Text
            sample = self._levels[0].Name if self._levels else 'Level Name'
            self.UI_name_preview.Text = 'Preview:  {0}{1}{2}'.format(
                prefix, sample, suffix
            )
        except Exception:
            pass   # UI not ready yet — safe to swallow

    # ─────────────────────────────────────────────────────────────────
    # Internal: level row management
    # ─────────────────────────────────────────────────────────────────

    def _build_all_level_rows(self):
        """
        Creates one widget row per level and caches them in self._level_data.
        Called once in __init__ — rows are reused across searches.
        """
        self._level_data = []
        for level in self._levels:
            row, cb, combo = self._make_level_row(level)
            self._level_data.append({
                'level'  : level,
                'cb'     : cb,
                'combo'  : combo,
                'row'    : row,
                'visible': True,   # track filter visibility
            })

    def _make_level_row(self, level):
        """
        Creates one level row: [CheckBox (level name)] [Template ComboBox].
        The ComboBox is Collapsed until override mode is activated.
        Returns (container_border, checkbox, template_combo).
        """
        # 2-column grid: name (flexible) | template combo (fixed)
        g  = Grid()
        c0 = ColumnDefinition()
        c1 = ColumnDefinition()
        c1.Width = GridLength(185)
        g.ColumnDefinitions.Add(c0)
        g.ColumnDefinitions.Add(c1)

        # Level checkbox
        cb            = CheckBox()
        cb.Content    = level.Name
        cb.IsChecked  = False
        cb.Margin     = Thickness(0, 2, 0, 2)
        cb.VerticalAlignment = VerticalAlignment.Center
        Grid.SetColumn(cb, 0)

        # Per-level template combo (hidden by default)
        combo                      = ComboBox()
        combo.Margin               = Thickness(8, 2, 0, 2)
        combo.Visibility           = Visibility.Collapsed
        combo.VerticalAlignment    = VerticalAlignment.Center
        self._fill_combo(combo, self._template_options)
        Grid.SetColumn(combo, 1)

        g.Children.Add(cb)
        g.Children.Add(combo)

        # Outer container for the row
        row         = Border()
        row.Padding = Thickness(4, 2, 4, 2)
        row.Child   = g

        return row, cb, combo

    def _refresh_levels_display(self, search_text):
        """
        Clears UI_levels_panel and re-adds only rows whose level name
        contains search_text (case-insensitive). Updates entry['visible'].
        """
        self.UI_levels_panel.Children.Clear()
        search = search_text.strip().lower()
        for entry in self._level_data:
            matches = (not search) or (search in entry['level'].Name.lower())
            entry['visible'] = matches
            if matches:
                self.UI_levels_panel.Children.Add(entry['row'])

    def _sync_per_level_combos_from_global(self):
        """
        Copies the global template selection index to every per-level combo.
        Called when the override checkbox is turned ON.
        """
        global_idx = self.UI_template_combo.SelectedIndex
        if global_idx < 0:
            global_idx = 0
        for entry in self._level_data:
            entry['combo'].SelectedIndex = global_idx

    # ─────────────────────────────────────────────────────────────────
    # UI Event Handlers
    # ─────────────────────────────────────────────────────────────────

    def UIe_header_drag(self, sender, e):
        if e.LeftButton == MouseButtonState.Pressed:
            self.DragMove()

    def UIe_header_btn_close(self, sender, e):
        self.cancelled = True
        self.Close()

    def UIe_radio_changed(self, sender, e):
        """Repopulates the VFT combo when the user switches view type."""
        try:
            self._populate_vft_combo(sender.Content)
        except Exception:
            pass   # may fire before UI_vft_combo is ready during LoadComponent

    def UIe_naming_changed(self, sender, e):
        self._update_preview()

    def UIe_search_changed(self, sender, e):
        self._refresh_levels_display(self.UI_search.Text)

    def UIe_override_changed(self, sender, e):
        """Shows or hides per-level template combos."""
        self._override_active = bool(self.UI_override_check.IsChecked)
        vis = Visibility.Visible if self._override_active else Visibility.Collapsed

        # When turning ON: sync all per-level combos from the global selection.
        # Subsequent global changes will NOT reset them (per design decision).
        if self._override_active:
            self._sync_per_level_combos_from_global()

        for entry in self._level_data:
            entry['combo'].Visibility = vis

    def UIe_btn_select_all(self, sender, e):
        """Checks all rows currently visible (i.e. passing the search filter)."""
        for entry in self._level_data:
            if entry['visible']:
                entry['cb'].IsChecked = True

    def UIe_btn_deselect_all(self, sender, e):
        """Unchecks all rows currently visible."""
        for entry in self._level_data:
            if entry['visible']:
                entry['cb'].IsChecked = False

    def UIe_btn_run(self, sender, e):
        """
        Validates inputs, packages them into self.result + self.settings,
        then closes the dialog so main() can proceed.
        """
        # ── validate: at least one level selected ──────────────────
        selected_entries = [
            entry for entry in self._level_data if entry['cb'].IsChecked
        ]
        if not selected_entries:
            TaskDialog.Show('OA-Tools', 'Please select at least one level.')
            return

        # ── validate: a VFT is available ───────────────────────────
        vft_tag = self._get_combo_tag(self.UI_vft_combo)
        if vft_tag is None:
            TaskDialog.Show(
                'OA-Tools',
                'No View Family Type is available for the selected view type.\n'
                'Ensure at least one type exists in the project.',
            )
            return

        # ── package per-level result list ───────────────────────────
        global_template_id = self._get_combo_tag(self.UI_template_combo)
        if global_template_id is None:
            global_template_id = ElementId.InvalidElementId

        self.result = []
        for entry in selected_entries:
            if self._override_active:
                tmpl_id = self._get_combo_tag(entry['combo'])
                if tmpl_id is None:
                    tmpl_id = ElementId.InvalidElementId
            else:
                tmpl_id = global_template_id

            self.result.append({
                'level'      : entry['level'],
                'vft_id'     : vft_tag,
                'template_id': tmpl_id,
            })

        # ── package global settings ─────────────────────────────────
        self.settings = {
            'prefix'      : self.UI_prefix.Text,
            'suffix'      : self.UI_suffix.Text,
            'scale'       : self._get_combo_tag(self.UI_scale_combo),
            'scope_box_id': self._get_combo_tag(self.UI_scope_combo),
            'crop_active' : bool(self.UI_crop_check.IsChecked),
        }

        self.cancelled = False
        self.Close()


# =============================================================================
# STEP 7 -- MAIN
# =============================================================================

def main():

    # =========================================================================
    # [7-A] Pre-check: document open and has levels
    # =========================================================================
    output.print_md('**[7-A] Checking document...**')
    try:
        if doc is None:
            output.print_md('**[SKIP] [7-A] No active document.**')
            TaskDialog.Show('OA-Tools', 'No active Revit document found.')
            return

        levels = get_all_levels(doc)
        if not levels:
            output.print_md('**[SKIP] [7-A] No levels found in document.**')
            TaskDialog.Show('OA-Tools', 'No levels found in the current document.')
            return

    except Exception:
        output.print_md('**[ERROR] [7-A]:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        return

    output.print_md(
        '**[7-A]** {0} level(s) found -- OK'.format(len(levels))
    )

    # =========================================================================
    # [7-B] Show dialog and collect user input
    # =========================================================================
    output.print_md('**[7-B] Opening dialog...**')
    try:
        window = OA_GenerateViewsWindow()
        window.ShowDialog()
    except Exception:
        output.print_md('**[ERROR] [7-B] UI failed to load:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        TaskDialog.Show(
            'OA-Tools Error [7-B]',
            'Failed to open the dialog. See output panel for details.',
        )
        return

    if window.cancelled:
        output.print_md('**[SKIP] [7-B] User cancelled.**')
        return

    output.print_md(
        '**[7-B]** {0} level(s) selected -- OK'.format(len(window.result))
    )
    output.print_md(
        '**[7-B]** Settings — prefix: "{0}"  suffix: "{1}"  '
        'scale: {2}  crop: {3}'.format(
            window.settings['prefix'],
            window.settings['suffix'],
            window.settings['scale'],
            window.settings['crop_active'],
        )
    )

    # =========================================================================
    # [7-C] Generate views — one Transaction per (level × vft) pair
    # =========================================================================
    output.print_md('**[7-C] Generating views...**')

    results = []

    for item in window.result:
        level  = item['level']
        vft_id = item['vft_id']

        # Build per-view settings dict: global settings + per-level template.
        per_settings                = dict(window.settings)
        per_settings['template_id'] = item['template_id']

        output.print_md(
            '**[7-C]** Processing level: {0}'.format(level.Name)
        )

        res = create_single_view(doc, output, level, vft_id, per_settings)
        results.append(res)

        if res['status'] == 'created':
            output.print_md(
                '&nbsp;&nbsp;&nbsp;[OK] Created: **{0}**'.format(res['final_name'])
            )
        elif res['status'] == 'renamed':
            output.print_md(
                '&nbsp;&nbsp;&nbsp;[OK] Created (renamed): **{0}** '
                '← "{1}" already existed'.format(
                    res['final_name'], res['original_name']
                )
            )
        else:  # failed
            output.print_md(
                '&nbsp;&nbsp;&nbsp;**[ERROR]** Failed: {0}'.format(
                    res['original_name']
                )
            )
            output.print_md(
                '```\n{0}\n```'.format(res['error'])
            )

    # =========================================================================
    # [7-D] Summary
    # =========================================================================
    n_created = sum(1 for r in results if r['status'] == 'created')
    n_renamed = sum(1 for r in results if r['status'] == 'renamed')
    n_failed  = sum(1 for r in results if r['status'] == 'failed')

    output.print_md('---')
    output.print_md(
        '## Summary\n'
        '| | |\n'
        '|---|---|\n'
        '| Created | {0} |\n'
        '| Created (auto-renamed) | {1} |\n'
        '| Failed | {2} |'.format(n_created, n_renamed, n_failed)
    )

    if n_failed > 0:
        TaskDialog.Show(
            'OA-Tools — Views From Levels',
            '{0} view(s) created.\n'
            '{1} auto-renamed (name already existed).\n'
            '{2} failed — see the output panel for details.'.format(
                n_created + n_renamed, n_renamed, n_failed
            )
        )


if __name__ == '__main__':
    main()
