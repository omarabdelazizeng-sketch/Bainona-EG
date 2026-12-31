# -*- coding: utf-8 -*-
"""Sheet Studio -- Export page.

A UserControl inside the Sheet Studio window. It never touches the Revit API:
it plans files from the window's detached sheet rows (ssn_export_plan) and hands
one JSON request to the window; ssn_export_run does the export.

Two kinds of source: sheets (ticks shared with the Sheets page) and views and
schedules (their own list, ssn_export_views). Skipped files and typed names are
kept per kind. Saved profiles are the same files the earlier tool uses; settings
this page does not show are kept as they are.
"""
import copy
import json
import os
import time

from pyrevit import script  # noqa: F401 -- must precede wpf
import wpf
import clr
clr.AddReference('PresentationFramework')
clr.AddReference('System.Windows.Forms')
from System import Action, TimeSpan
from System.Collections.ObjectModel import ObservableCollection
from System.Windows import (Visibility, HorizontalAlignment, FontWeights, GridLength, GridUnitType, MessageBox,
                            MessageBoxButton, MessageBoxImage, MessageBoxResult)
from System.Windows.Controls import (CheckBox, DataGridEditAction, DataGridEditingUnit, Separator, TextChangedEventHandler,
                                     UserControl)
from System.Windows.Controls.Primitives import PlacementMode, TextBoxBase
from System.Windows.Forms import DialogResult, FolderBrowserDialog, OpenFileDialog
from System.Windows.Threading import DispatcherTimer

from bainona import export_profiles as profiles
from bainona.export_queue import resolve_root, source_key
from bainona.grid_ticks import enable_range_tick
from bainona.ids_check import DEFAULT_RUNTIME_PATH
from bainona.issue_register import (issue_folder_name, regenerate_register, PENDING_MARKER_NAME, REGISTER_DIR_NAME)
from bainona.sheet_studio_logic import counted
from bainona.wpf import OABaseWindow
import ssn_export_plan as plan
import ssn_finish_logic as view
from ssn_window import _ui_guard, ListSortDirection

try:
    text_type = unicode
except NameError:
    text_type = str

HERE = os.path.dirname(__file__)
REVIT_DEFAULT = u'<Revit default>'
MISSING = u' (not in this model)'
# Saved value -> text shown, in list order.
COLOURS = (('Color', u'Colour'), ('Grayscale', u'Greyscale'), ('Blackline', u'Black and white'))
PROCESSING = (('Vector', u'Vector'), ('Raster', u'Raster'))
QUALITY = (('Low', u'Low (72 DPI)'), ('Medium', u'Medium (150 DPI)'), ('High', u'High (300 DPI)'),
           ('Presentation', u'Presentation (600 DPI)'))
POLICIES = (('overwrite', u'Overwrite'), ('skip', u'Skip existing'), ('suffix', u'Keep both, add (2)'))
DWF_QUALITY = (('Low', u'Low'), ('Medium', u'Medium'), ('High', u'High'))
IMAGE_TYPES = (('PNG', u'PNG'), ('JPEG', u'JPEG'), ('TIFF', u'TIFF'))
IMAGE_SIZES = (('DPI_150', u'150 DPI'), ('DPI_300', u'300 DPI'), ('DPI_600', u'600 DPI'))
NWC_COORDINATES = (('Shared', u'Shared'), ('Internal', u'Project internal'))
IFC_VERSIONS = (('IFC4', u'IFC4'), ('IFC2x3 CV2', u'IFC2x3 Coordination View 2.0'))
PURPOSES = [u'Tender', u'Construction', u'Information', u'Coordination', u'For approval']
FORMAT_BOXES = plan.PAGE_FORMATS  # UI_format_<name> and UI_card_<name> for each.
HIDE_OPTIONS = ('hide_crop_boundaries', 'hide_scope_boxes', 'hide_reference_plane', 'hide_unreferenced_view_tags')
COMMON_TOKENS = (u'Project Number', u'Project Name', u'yyyy', u'MM', u'dd', u'#')
KIND_TOKENS = {'sheets': (u'Sheet Number', u'Sheet Name', u'Current Revision', u'Revision Date'),
               'views': (u'View Name', u'View Type', u'Sheet Number')}
ISSUE_TOKENS = (u'Purpose', u'Issued to', u'Issue Id')
WORDS = {'sheets': 'sheet', 'views': 'view'}
RESULT_TEXT = {'exported': (u'Exported', 'good'), 'failed': (u'Failed', 'bad'), 'skipped': (u'Skipped', '')}
PLAN_TEXT = {'Ready': (u'Ready', ''), 'Skipped': (u'Exists, will skip', ''), 'Duplicate name': (u'Duplicate name', 'bad'),
             'Too long': (u'Path too long', 'bad'), 'Failed': (u'Check name', 'bad')}


class FileRow(object):
    """One file of the list. The object is kept while its key is shown, so the selection survives a refresh."""

    def __init__(self, data):
        self.show(data, None)

    def show(self, data, result, word='sheet', sizes=None):
        """sizes: sheet id -> paper size from the snapshot; None for views (no Paper columns)."""
        self.data = data
        self.Result = result['state'] if result is not None else None
        self.Paper = self.Orientation = u''
        if sizes is not None and data.get('format') != 'schedules':
            self.Paper, self.Orientation = view.paper_columns([sizes.get(mid, u'') for mid in data.get('member_ids', ())])
        self.Key = data['key']
        self.IsSelected = bool(data.get('is_selected'))
        self.Number = data.get('number', u'')
        members = len(data.get('member_ids', ()))
        self.Name = (u'{0} ({1})'.format(data.get('name', u''), counted(members, word))
                     if self.Key.startswith('group:') else data.get('name', u''))
        self.Format = data['extension'][1:].upper()
        self.Stem = data.get('stem', u'')
        self.FileName = data.get('filename', u'')
        self.FullPath = data.get('full_path', u'')
        self.Folder = data.get('folder') or u'—'
        self.FileWeight = FontWeights.SemiBold if data.get('override') else FontWeights.Normal
        if result is not None:
            self.Status, self.Kind = RESULT_TEXT[result['state']]
            tip = result.get('reason') or u''
            if result.get('full_path'):
                self.FullPath = result['full_path']
                self.FileName = os.path.basename(result['full_path'])
            if result.get('companions'):
                self.Status += u' +{0}'.format(result['companions'])
                tip = (tip + u'\n' if tip else u'') + u'{0} beside it'.format(result['companion_text'])
        else:
            self.Status, self.Kind = PLAN_TEXT.get(data.get('status'), (data.get('status') or u'', ''))
            tip = data.get('problem') or u''
        self.StatusTip = tip or None
        self.FileTip = self.FileName + (u'\nTyped by hand: right-click to use the pattern again'
                                        if data.get('override') else u'')


class ExportPage(UserControl):
    def __init__(self, window):
        self._filling = True  # True while code writes to the controls: their events are ignored.
        self.window = window
        self.handler = window.handler
        self._data, self._specs = {}, []
        self._rows = []
        # What the list shows: Show choice, search, sort. Viewing only: exports use self._rows.
        self._shown, self._show, self._query, self._sort = [], 'all', u'', (None, False)
        self.kind = 'sheets'
        self._picker = None  # The list of views, made when it is first shown.
        self._skips, self._names = {'sheets': set(), 'views': set()}, {'sheets': {}, 'views': {}}
        self._ids_checks = []
        self._ids_ready = os.path.isfile(DEFAULT_RUNTIME_PATH)
        self._results, self._result_members = {}, {}
        self._asked = set()  # Parameters already requested from Revit; never ask in a loop.
        self._editing = False
        self._note = u''  # Shown when the sheets have been read again (a read clears the footer).
        self._autocad = None
        self._group_keys, self._setup_names, self._dgn_names = [], [], []
        wpf.LoadComponent(self, os.path.join(HERE, 'ExportPageUI.xaml'))

        self._collection = ObservableCollection[FileRow]()
        self.UI_files_grid.ItemsSource = self._collection
        self._header_tick = CheckBox()
        self._header_tick.ToolTip = 'Tick / untick all files in the list'
        self._header_tick.HorizontalAlignment = HorizontalAlignment.Center
        self._header_tick.Click += self.UIe_tick_all
        self.UI_files_grid.Columns[0].Header = self._header_tick
        enable_range_tick(self.UI_files_grid, is_ticked=lambda row: row.IsSelected, set_ticked=self._set_ticks,
                          tick_column=self.UI_files_grid.Columns[0])
        self._timer = DispatcherTimer()
        self._timer.Interval = TimeSpan.FromMilliseconds(150)
        self._timer.Tick += self.UIe_rebuild_tick

        for combo, choices in ((self.UI_pdf_colour, COLOURS), (self.UI_pdf_processing, PROCESSING),
                               (self.UI_pdf_quality, QUALITY), (self.UI_policy, POLICIES),
                               (self.UI_dwf_quality, DWF_QUALITY), (self.UI_image_type, IMAGE_TYPES),
                               (self.UI_image_resolution, IMAGE_SIZES), (self.UI_nwc_coordinates, NWC_COORDINATES),
                               (self.UI_ifc_version, IFC_VERSIONS)):
            combo.ItemsSource = [label for unused, label in choices]
        self.UI_issue_purpose.ItemsSource = PURPOSES
        # An editable list: typing and choosing both end up as text.
        self.UI_issue_purpose.AddHandler(TextBoxBase.TextChangedEvent, TextChangedEventHandler(self.UIe_setting))
        self._profile, self._saved, message = profiles.load_last_profile()
        self._settings = copy.deepcopy(self._saved)
        self._fill_profiles()
        self._show_settings()
        self._show_autocad()
        self._fill_show(view.show_counts([]))
        self._filling = False
        if message:
            self._set_message(message)

    def _set_message(self, text):
        self.window._set_message(text)

    # ================================================================ called by the window
    def on_snapshot(self, data):
        self._data = data
        self._specs = list(data.get('parameters', []))
        self._fill_choices()
        self._ask_for_values()
        if self.kind == 'views':
            self._ask_for_views()
        self._schedule()

    def _ask_for_views(self, settled=None):
        self.window.submit_read('export_views', settled=settled)

    def on_views(self, views):
        if self._picker is not None:
            self._picker.show(plan.place_views(views, self._sheet_data()))
            self._schedule()

    def on_views_ticked(self):
        self._schedule()

    def on_error(self):
        self._note = u''  # The list was not refreshed, so do not say so later.

    def take_note(self):
        note, self._note = self._note, u''
        return note

    def on_sheets_changed(self):
        self._schedule()

    def on_shown(self):
        if self.kind == 'views':
            self._ask_for_views(settled=u'')  # Views may have been added or renamed meanwhile.
        self._schedule()
        self.update_controls()

    def update_controls(self):
        window = self.window
        self.UI_changed_banner.Visibility = window.UI_changed_banner.Visibility
        self.UI_btn_refresh.IsEnabled = window.UI_btn_refresh.IsEnabled
        chosen = [row.data for row in self._rows if row.IsSelected]
        files = len(chosen)
        sources = len(set(mid for row in chosen for mid in row.get('issue_sheets') or row['member_ids']))
        window.UI_export_count.Text = (u'{0} from {1}'.format(counted(files, 'file'), counted(sources, WORDS[self.kind]))
                                       if files else u'No files to export')
        if self.kind == 'views' and window.on_export_page():
            window.UI_status.Text = u'{0} ticked'.format(counted(len(self._ticked_ids()), 'view'))
        reason = self._block_reason([row.data for row in self._rows])
        if not reason and not window._idle():
            reason = u'Wait for Revit'
        window.UI_btn_export.Content = u'Export {0}'.format(counted(files, 'file')) if files else u'Export'
        window.UI_btn_export.IsEnabled = not reason
        window.UI_btn_export.ToolTip = reason or u'Export the ticked files'

    def wanted_params(self):
        return plan.needed_params(self._settings, self._specs)

    def _block_reason(self, rows):
        return plan.block_reason(rows, self._settings.get('root', u''), self._formats(), self.kind, self._settings,
                                 self._ids_ready)

    def on_result(self, data):
        checks = data.get('ids') or []
        if checks:
            self._ids_checks = checks
            self._show_ids()
        self._results = dict(data.get('results') or {})
        self._result_members = dict((row.Key, tuple(row.data['member_ids'])) for row in self._rows)
        self._schedule()

    def dispose(self):
        self._timer.Stop()
        self._timer.Tick -= self.UIe_rebuild_tick
        self._header_tick.Click -= self.UIe_tick_all
        self.UI_files_grid.ItemsSource = None
        if self._picker is not None:
            self._picker.dispose()

    # ================================================================ sources
    @_ui_guard('Sheets or views')
    def UIe_source(self, sender, args):
        kind = 'views' if self.UI_source_views.IsChecked else 'sheets'
        if kind == self.kind:
            return
        self._commit_cell()
        self.kind = kind
        self._forget_results()  # 'All sheets' and 'all views' are different files.
        views = kind == 'views'
        if views and self._picker is None:
            from ssn_export_views import ViewPicker
            self._picker = ViewPicker(self)
            self.UI_views_host.Child = self._picker
        self.UI_row_views.Height = GridLength(1, GridUnitType.Star) if views else GridLength(0)
        self.UI_row_views.MinHeight = 140 if views else 0
        self.UI_row_splitter.Height = GridLength(12 if views else 0)
        for part in (self.UI_views_host, self.UI_views_splitter):
            part.Visibility = Visibility.Visible if views else Visibility.Collapsed
        self._filling = True
        try:
            self._show_kind()
        finally:
            self._filling = False
        self.window.show_filters()
        if views:
            self._ask_for_views(settled=u'')
        else:
            self.window._update_status()
        self._schedule()
        self.update_controls()

    def _show_kind(self):
        """The few controls that read differently for sheets and for views."""
        views = self.kind == 'views'
        self.UI_pattern.Text = self._settings['name_templates'][self.kind]
        self.UI_pdf_per_sheet.Content = u'One file per view' if views else u'One file per sheet'
        self.UI_pdf_combined.Content = u'One file for all views' if views else u'One file for all sheets'
        self.UI_pdf_grouped.Content = u'One file per view type' if views else u'One file per group'
        self.UI_schedules_note.Text = (
            u'The ticked schedules go into one workbook, one tab each.' if views else
            u'The schedules placed on the ticked sheets go into one workbook, one tab each.')
        for column in self.UI_files_grid.Columns:  # Paper sizes are known for sheets only.
            if column.Header in (u'Paper', u'Orientation'):
                column.Visibility = Visibility.Collapsed if views else Visibility.Visible
        self._show_cards()

    def _sheet_data(self):
        return [row.data for row in self.window._sheet_rows()]

    def _sources(self):
        """What the file list is made from: the sheets shown on the Sheets page, or every view."""
        if self.kind == 'views':
            return self._picker.views() if self._picker is not None else []
        return [row.data for row in self.window._visible if not row.IsPlaceholder]

    def _ticked_ids(self):
        if self.kind == 'views':
            return self._picker.ticked_ids() if self._picker is not None else set()
        return set(row.Id for row in self.window._ticked_sheets())

    def _set_ticked_ids(self, after, before):
        window = self.window
        if self.kind == 'views':
            self._picker.set_ticked_ids(after)
            return
        by_id = window._row_by_id
        window._set_ticks([by_id[sid] for sid in after - before if sid in by_id], True)
        window._set_ticks([by_id[sid] for sid in before - after if sid in by_id], False)

    def _unavailable(self):
        return () if self._data.get('nwc_available', True) else ('nwc',)

    def _formats(self):
        return plan.active_formats(self._settings, self._unavailable())

    # ================================================================ settings
    @staticmethod
    def _index(choices, value):
        keys = [key for key, unused in choices]
        return keys.index(value) if value in keys else 0

    def _show_settings(self):
        """Settings -> controls. Callers hold self._filling."""
        settings = self._settings
        pdf, dwg = settings['pdf_options'], settings['dwg_options']
        for name in FORMAT_BOXES:
            getattr(self, 'UI_format_' + name).IsChecked = name in settings['formats']
        self.UI_pdf_per_sheet.IsChecked = pdf['mode'] == 'per_sheet'
        self.UI_pdf_combined.IsChecked = pdf['mode'] == 'combined'
        self.UI_pdf_grouped.IsChecked = pdf['mode'] == 'grouped'
        self.UI_pdf_colour.SelectedIndex = self._index(COLOURS, pdf['color_depth'])
        self.UI_pdf_processing.SelectedIndex = self._index(PROCESSING, pdf['processing'])
        self.UI_pdf_quality.SelectedIndex = self._index(QUALITY, pdf['raster_quality'])
        for name in HIDE_OPTIONS:
            getattr(self, 'UI_' + name).IsChecked = pdf[name]
        self.UI_dwg_xrefs.IsChecked = dwg['export_xrefs']
        self.UI_dwg_frames.IsChecked = dwg['clean_viewport_frames']
        self.UI_dwg_outside.IsChecked = dwg['clean_outside_titleblock']
        self.UI_dgn_xrefs.IsChecked = settings['dgn_options']['export_xrefs']
        self.UI_dwf_quality.SelectedIndex = self._index(DWF_QUALITY, settings['dwf_options']['dwf_image_quality'])
        self.UI_dwf_data.IsChecked = settings['dwf_options']['export_object_data']
        self.UI_image_type.SelectedIndex = self._index(IMAGE_TYPES, settings['image_options']['image_type'])
        self.UI_image_resolution.SelectedIndex = self._index(IMAGE_SIZES, settings['image_options']['image_resolution'])
        self.UI_nwc_coordinates.SelectedIndex = self._index(NWC_COORDINATES, settings['nwc_options']['coordinates'])
        self.UI_nwc_links.IsChecked = settings['nwc_options']['export_links']
        ifc, issue = settings['ifc_options'], settings['issue_options']
        self.UI_ifc_version.SelectedIndex = self._index(IFC_VERSIONS, ifc['ifc_version'])
        self.UI_ifc_quantities.IsChecked = ifc['export_base_quantities']
        self.UI_ifc_ids.IsChecked = ifc['ids_check']
        self.UI_ids_path.Text = ifc['ids_path']
        self.UI_issue_record.IsChecked = issue['record']
        self.UI_issue_purpose.Text = issue['purpose']
        self.UI_issue_to.Text = issue['issued_to']
        self.UI_report_csv.IsChecked = settings['report_csv']
        self.UI_root.Text = settings['root']
        self.UI_subfolder.IsChecked = settings['subfolder_per_format']
        self.UI_policy.SelectedIndex = self._index(POLICIES, settings['existing_policy'])
        self.UI_open_folder.IsChecked = settings['open_folder']
        self._fill_choices()
        self._show_kind()

    def _fill_setups(self, combo, saved, names):
        """A setup list with '<Revit default>' first. Returns the value behind each line."""
        values, labels = [u''] + list(names), [REVIT_DEFAULT] + list(names)
        if saved not in values:
            values.append(saved)
            labels.append(saved + (MISSING if self._data else u''))
        combo.ItemsSource = labels
        combo.SelectedIndex = values.index(saved)
        return values

    def _fill_choices(self):
        """The two lists that depend on the model. A saved choice this model lacks stays, marked."""
        was, self._filling = self._filling, True
        try:
            group = self._settings['pdf_options']['group_parameter']
            choices = [('current_revision', u'Current Revision'), ('title_block', u'Title Block')]
            choices += [(spec['key'], spec['label']) for spec in self._specs]
            if group not in [key for key, unused in choices]:
                choices.append((group, group + (MISSING if self._specs else u'')))
            self._group_keys = [key for key, unused in choices]
            self.UI_pdf_group.ItemsSource = [label for unused, label in choices]
            self.UI_pdf_group.SelectedIndex = self._group_keys.index(group)
            self._setup_names = self._fill_setups(
                self.UI_dwg_setup, self._settings['dwg_options']['dwg_setup_name'], self._data.get('dwg_setups') or [])
            self._dgn_names = self._fill_setups(
                self.UI_dgn_setup, self._settings['dgn_options']['dgn_setup_name'], self._data.get('dgn_setups') or [])
        finally:
            self._filling = was

    def _show_cards(self):
        def shown(value):
            return Visibility.Visible if value else Visibility.Collapsed
        formats, ifc = self._formats(), self._settings['ifc_options']
        for name in FORMAT_BOXES:
            getattr(self, 'UI_card_' + name).Visibility = shown(name in formats)
        self.UI_pdf_group_row.Visibility = shown(self._settings['pdf_options']['mode'] == 'grouped'
                                                 and self.kind == 'sheets')
        self.UI_ids_row.Visibility = shown(ifc['ids_check'] and self._ids_ready)
        self.UI_ids_note.Visibility = shown(ifc['ids_check'] and not self._ids_ready)
        self.UI_issue_fields.Visibility = shown(self._settings['issue_options']['record'])
        available = 'nwc' not in self._unavailable()
        self.UI_format_nwc.IsEnabled = available or 'nwc' in self._settings['formats']

    def _show_ids(self):
        """The result of the last IDS check, until the next one."""
        failures = sum(len(check['failures']) for check in self._ids_checks)
        self.UI_ids_summary.Text = u'\n'.join(u'{0}: {1}'.format(check['file'], check['summary'])
                                              for check in self._ids_checks)
        self.UI_btn_failures.IsEnabled = bool(failures)
        self.UI_ids_result.Visibility = Visibility.Visible if self._ids_checks else Visibility.Collapsed

    @_ui_guard('Failing elements')
    def UIe_failures(self, sender, args):
        if not self.window._idle():
            self._set_message(u'Revit is busy — try again in a moment')
            return
        failures = [failure for check in self._ids_checks for failure in check['failures']]
        self.window.submit_read('ids_match', json.dumps(failures, ensure_ascii=False), settled=u'')

    def on_ids_matched(self, failures):
        # This runs inside the Revit event: open the dialog after it has ended.
        self.Dispatcher.BeginInvoke(Action(lambda: self._open_failures(failures)))

    @_ui_guard('Failing elements')
    def _open_failures(self, failures):
        from ssn_export_dialogs import IdsFailuresDialog
        dialog = IdsFailuresDialog(failures, self.window)
        dialog.ShowDialog()
        if dialog.result_action:
            self.window.submit_read(dialog.result_action, dialog.result_ids)

    def _show_autocad(self):
        """The clean-up needs a full AutoCAD on this PC; without one the options are off, not hidden."""
        if self._autocad is None:
            try:
                from bainona.autocad_post import find_autocad
                self._autocad = list(find_autocad() or [])
            except Exception:
                self._autocad = []
        tip = (u'Runs {0} on each exported DWG'.format(self._autocad[0].get('product', 'AutoCAD')) if self._autocad
               else u'Full AutoCAD was not found on this PC')
        for box in (self.UI_dwg_frames, self.UI_dwg_outside):
            box.IsEnabled = bool(self._autocad)
            box.ToolTip = tip

    def _read_controls(self):
        pdf = {'mode': ('combined' if self.UI_pdf_combined.IsChecked else
                        'grouped' if self.UI_pdf_grouped.IsChecked else 'per_sheet'),
               'group_parameter': self._group_keys[max(0, self.UI_pdf_group.SelectedIndex)],
               'color_depth': COLOURS[max(0, self.UI_pdf_colour.SelectedIndex)][0],
               'processing': PROCESSING[max(0, self.UI_pdf_processing.SelectedIndex)][0],
               'raster_quality': QUALITY[max(0, self.UI_pdf_quality.SelectedIndex)][0]}
        for name in HIDE_OPTIONS:
            pdf[name] = bool(getattr(self, 'UI_' + name).IsChecked)
        return {'formats': [name for name in FORMAT_BOXES if getattr(self, 'UI_format_' + name).IsChecked],
                'pdf_options': pdf,
                'dwg_options': {'dwg_setup_name': self._setup_names[max(0, self.UI_dwg_setup.SelectedIndex)],
                                'export_xrefs': bool(self.UI_dwg_xrefs.IsChecked),
                                'clean_viewport_frames': bool(self.UI_dwg_frames.IsChecked),
                                'clean_outside_titleblock': bool(self.UI_dwg_outside.IsChecked)},
                'dgn_options': {'dgn_setup_name': self._dgn_names[max(0, self.UI_dgn_setup.SelectedIndex)],
                                'export_xrefs': bool(self.UI_dgn_xrefs.IsChecked)},
                'dwf_options': {'dwf_image_quality': DWF_QUALITY[max(0, self.UI_dwf_quality.SelectedIndex)][0],
                                'export_object_data': bool(self.UI_dwf_data.IsChecked)},
                'image_options': {'image_type': IMAGE_TYPES[max(0, self.UI_image_type.SelectedIndex)][0],
                                  'image_resolution': IMAGE_SIZES[max(0, self.UI_image_resolution.SelectedIndex)][0]},
                'nwc_options': {'coordinates': NWC_COORDINATES[max(0, self.UI_nwc_coordinates.SelectedIndex)][0],
                                'export_links': bool(self.UI_nwc_links.IsChecked)},
                'ifc_options': {'ifc_version': IFC_VERSIONS[max(0, self.UI_ifc_version.SelectedIndex)][0],
                                'export_base_quantities': bool(self.UI_ifc_quantities.IsChecked),
                                'ids_check': bool(self.UI_ifc_ids.IsChecked), 'ids_path': self.UI_ids_path.Text.strip()},
                'issue_options': {'record': bool(self.UI_issue_record.IsChecked),
                                  'purpose': self.UI_issue_purpose.Text.strip(), 'issued_to': self.UI_issue_to.Text.strip()},
                'report_csv': bool(self.UI_report_csv.IsChecked),
                'view_template' if self.kind == 'views' else 'name_template': self.UI_pattern.Text,
                'root': self.UI_root.Text.strip(),
                'subfolder_per_format': bool(self.UI_subfolder.IsChecked),
                'existing_policy': POLICIES[max(0, self.UI_policy.SelectedIndex)][0],
                'open_folder': bool(self.UI_open_folder.IsChecked)}

    @_ui_guard('Export setting')
    def UIe_setting(self, sender, args):
        if self._filling:
            return
        self._change(self._read_controls())

    def _change(self, values):
        self._settings = plan.overlay_settings(self._settings, values, self._saved['formats'])
        self._forget_results()
        self._show_cards()
        self._show_profile_state()
        self._schedule()

    def _forget_results(self):
        self._results, self._result_members = {}, {}

    @_ui_guard('Browse')
    def UIe_browse(self, sender, args):
        dialog = FolderBrowserDialog()
        try:
            dialog.Description = 'Folder to export to'
            current = resolve_root(self.UI_root.Text)
            if current and os.path.isdir(current):
                dialog.SelectedPath = current
            if dialog.ShowDialog() == DialogResult.OK:
                self.UI_root.Text = dialog.SelectedPath
        finally:
            dialog.Dispose()

    @_ui_guard('Browse')
    def UIe_browse_ids(self, sender, args):
        dialog = OpenFileDialog()
        try:
            dialog.Title = 'IDS file to check the IFC against'
            dialog.Filter = 'IDS files (*.ids;*.xml)|*.ids;*.xml'
            if os.path.isfile(self.UI_ids_path.Text):
                dialog.InitialDirectory = os.path.dirname(self.UI_ids_path.Text)
            if dialog.ShowDialog() == DialogResult.OK:
                self.UI_ids_path.Text = dialog.FileName
        finally:
            dialog.Dispose()

    @_ui_guard('Folders')
    def UIe_folders(self, sender, args):
        from ssn_export_dialogs import FolderDialog
        self._commit_cell()
        if self._missing_values():
            self._set_message(u'The values used in the names are being read. Try again in a moment.')
            self.window.load()
            return
        context, sources = self._context(), self._sources()
        tables = [] if self.kind == 'views' else plan.schedule_sources(sources, self._ticked_ids(),
                                                                       self._data.get('schedules'))
        dialog = FolderDialog(self.window, self._settings['folder_tree'], self._planned(),
                              plan.folder_sources(sources + tables, self._specs, context), self._target_root(), context,
                              self._settings['subfolder_per_format'])
        dialog.ShowDialog()
        if dialog.result_tree is not None:
            self._change({'folder_tree': dialog.result_tree})

    @_ui_guard('Update register')
    def UIe_update_register(self, sender, args):
        report = regenerate_register(resolve_root(self._settings['root']))
        notes = list(report.get('warnings') or [])
        if report.get('status') == 'update_pending':
            notes.insert(0, u'The register is still in use. Close Issue Register.xlsx and try again.')
        self._set_message(u' · '.join(notes) or u'Issue register updated')
        self._show_issue()

    @_ui_guard('Insert value')
    def UIe_token_menu(self, sender, args):
        window = self.window
        menu = window._new_menu()
        fixed = KIND_TOKENS[self.kind] + COMMON_TOKENS
        if self._settings['issue_options']['record']:
            fixed += ISSUE_TOKENS
        specs = self._specs if self.kind == 'sheets' else []
        for name in fixed:
            label = {u'#': u'Counter (#)', u'yyyy': u'Year (yyyy)', u'MM': u'Month (MM)', u'dd': u'Day (dd)'}.get(name, name)
            menu.Items.Add(window._menu_item(label, self.UIe_token, tag=name))
        if specs:
            menu.Items.Add(Separator())
        for spec in specs:
            menu.Items.Add(window._menu_item(spec['label'], self.UIe_token, tag=spec['label']))
        window._open_menu(menu, self.UI_btn_token, PlacementMode.Bottom)

    @_ui_guard('Insert value')
    def UIe_token(self, sender, args):
        text = u'{' + sender.Tag + u'}'
        start = self.UI_pattern.SelectionStart
        self.UI_pattern.SelectedText = text
        self.UI_pattern.SelectionLength = 0
        self.UI_pattern.SelectionStart = start + len(text)
        self.UI_pattern.Focus()

    # ================================================================ profiles
    def _fill_profiles(self):
        was, self._filling = self._filling, True
        try:
            self._profile_names = profiles.list_profiles()
            if self._profile not in self._profile_names:
                self._profile = profiles.OFFICE_DEFAULT
            self.UI_profile.ItemsSource = list(self._profile_names)
            self.UI_profile.SelectedIndex = self._profile_names.index(self._profile)
        finally:
            self._filling = was
        self._show_profile_state()

    def _dirty(self):
        return profiles.profile_is_dirty(self._settings, self._saved)

    def _show_profile_state(self):
        dirty = self._dirty()
        self.UI_profile_title.Text = u'Profile · unsaved changes' if dirty else u'Profile'
        self.UI_btn_profile_save.IsEnabled = dirty
        self.UI_btn_profile_delete.IsEnabled = self._profile != profiles.OFFICE_DEFAULT

    def _open_profile(self, name):
        self._saved, message = profiles.load_profile(name)
        self._profile = name
        self._settings = copy.deepcopy(self._saved)
        self._forget_results()
        self._filling = True
        try:
            self._show_settings()
        finally:
            self._filling = False
        self._fill_profiles()
        if message:
            self._set_message(message)
        else:
            profiles.set_last_profile(name)
        self._schedule()

    def _ask(self, text):
        return MessageBox.Show(self.window, text, 'Sheet Studio', MessageBoxButton.YesNo,
                               MessageBoxImage.Question) == MessageBoxResult.Yes

    @_ui_guard('Profile')
    def UIe_profile_chosen(self, sender, args):
        if self._filling or self.UI_profile.SelectedIndex < 0:
            return
        name = self._profile_names[self.UI_profile.SelectedIndex]
        if name == self._profile:
            return
        if self._dirty() and not self._ask(u"Switch to '{0}' and lose the unsaved export settings?".format(name)):
            self._fill_profiles()
            return
        self._open_profile(name)

    @_ui_guard('Save profile')
    def UIe_profile_save(self, sender, args):
        if self._profile == profiles.OFFICE_DEFAULT:
            self._save_as()
        else:
            self._save(self._profile)

    @_ui_guard('Save profile')
    def UIe_profile_save_as(self, sender, args):
        self._save_as()

    def _save_as(self):
        dialog = ProfileNameDialog(self._profile_names, self.window)
        dialog.ShowDialog()
        if dialog.result_name:
            self._save(dialog.result_name)

    def _save(self, name):
        self._profile = profiles.save_profile(name, self._settings)
        self._saved = copy.deepcopy(self._settings)
        self._fill_profiles()
        self._set_message(u"Saved profile '{0}'".format(self._profile))

    @_ui_guard('Delete profile')
    def UIe_profile_delete(self, sender, args):
        if self._profile != profiles.OFFICE_DEFAULT and self._ask(u"Delete the profile '{0}'?".format(self._profile)):
            name = self._profile
            profiles.delete_profile(name)
            self._open_profile(profiles.OFFICE_DEFAULT)
            self._set_message(u"Deleted profile '{0}'".format(name))

    # ================================================================ file list
    def _schedule(self):
        self._timer.Stop()
        self._timer.Start()

    @_ui_guard('Export list')
    def UIe_rebuild_tick(self, sender, args):
        if self.window._export_locked or self._editing:
            return  # The timer keeps running: the list is rebuilt right after.
        self._timer.Stop()
        if self.window.on_export_page():
            self._rebuild()

    def _context(self):
        context = dict(self._data.get('project_tokens') or {})
        issue = self._settings['issue_options']
        record = issue['record']
        context.update({'yyyy': time.strftime('%Y'), 'MM': time.strftime('%m'), 'dd': time.strftime('%d'),
                        'Purpose': issue['purpose'] if record else u'', 'Issued to': issue['issued_to'] if record else u'',
                        'Issue Id': plan.ISSUE_ID if record else u''})
        return context

    def _issue_folder(self):
        """The folder the next issue gets, with a stand-in for its number; '' when none is recorded."""
        issue = self._settings['issue_options']
        return issue_folder_name(time.strftime('%Y-%m-%d'), issue['purpose'], plan.ISSUE_ID) if issue['record'] else u''

    def _target_root(self):
        root, folder = resolve_root(self._settings['root']), self._issue_folder()
        return os.path.join(root, folder) if root and folder else root

    def _show_issue(self):
        issue = self._settings['issue_options']['record']
        root = resolve_root(self._settings['root'])
        self.UI_issue_note.Text = (u'Files go to a new folder: {0}. The issue is added to Issue Register.xlsx in the '
                                   u'export folder.'.format(self._issue_folder())) if issue else u''
        behind = issue and root and os.path.isfile(os.path.join(root, REGISTER_DIR_NAME, PENDING_MARKER_NAME))
        self.UI_register_pending.Visibility = Visibility.Visible if behind else Visibility.Collapsed

    def _planned(self):
        """Fresh rows from the sheets shown now. Never reuse an older list for an export."""
        kind, ticked, sources = self.kind, self._ticked_ids(), self._sources()
        self._skips[kind] = plan.prune_skipped(self._skips[kind], sources if kind == 'views' else self._sheet_data(), ticked)
        return plan.build_rows(sources, self._settings, self._settings['root'], ticked, self._skips[kind],
                               self._names[kind], self._specs if kind == 'sheets' else [], self._context(), kind,
                               self._data.get('schedules'), self.handler.title, self._issue_folder(), self._unavailable())

    def _rebuild(self):
        rows = self._planned()
        kept = dict((row.Key, row) for row in self._rows)
        sizes = (dict((row.Id, row.data.get('size') or u'') for row in self.window._sheet_rows())
                 if self.kind == 'sheets' else None)
        fresh = []
        for data in rows:
            result = self._results.get(data['key'])
            if result is not None and self._result_members.get(data['key']) != tuple(data['member_ids']):
                result = None  # A combined PDF whose sheets changed since the run.
            row = kept.get(data['key']) or FileRow(data)
            row.show(data, result, WORDS[self.kind], sizes)
            fresh.append(row)
        self._rows = fresh
        self._show_rows()
        self._show_list_state()
        self._ask_for_values()
        self.update_controls()

    @staticmethod
    def _facts(row):
        return {'ticked': row.IsSelected, 'status': row.data.get('status'), 'result': row.Result,
                'number': row.Number, 'name': row.Name, 'filename': row.FileName}

    def _fill_show(self, counts):
        labels = view.show_labels(counts)
        if list(self.UI_show.ItemsSource or []) == labels:
            return
        was, self._filling = self._filling, True
        try:
            self.UI_show.ItemsSource = labels
            self.UI_show.SelectedIndex = [key for key, unused in view.SHOW_CHOICES].index(self._show)
        finally:
            self._filling = was

    def _show_rows(self):
        """The Show choice, search and sort over self._rows. Never changes what is exported or its order."""
        facts = [self._facts(row) for row in self._rows]
        self._fill_show(view.show_counts(facts))
        rows = [self._rows[index] for index in view.shown_positions(facts, self._show, self._query)]
        key, descending = self._sort
        if key:
            rows = [rows[index] for index in view.sorted_positions([getattr(row, key, u'') for row in rows], descending)]
        self._shown = rows
        current = list(self._collection)
        gone = view.removed_positions([id(row) for row in current], [id(row) for row in rows])
        if gone is not None:  # Same rows, or some left out: remove only those (keeps selection and scroll).
            for index in reversed(gone):
                self._collection.RemoveAt(index)
            self.UI_files_grid.Items.Refresh()
            return
        grid = self.UI_files_grid
        scroller = grid.Template.FindName('DG_ScrollViewer', grid) if grid.Template is not None else None
        top = int(scroller.VerticalOffset) if scroller is not None and scroller.CanContentScroll else 0
        selected = [id(row) for row in grid.SelectedItems]
        self._collection.Clear()
        for row in rows:
            self._collection.Add(row)
        keep, first = view.kept_view([id(row) for row in current], [id(row) for row in rows], selected, top)
        by_id = dict((id(row), row) for row in rows)
        for key in keep:
            grid.SelectedItems.Add(by_id[key])
        if first is not None and scroller is not None:
            scroller.UpdateLayout()
            scroller.ScrollToVerticalOffset(first)  # Rows scroll one item per unit.

    def _view_changed(self):
        self._commit_cell()
        if self._editing:
            return  # The rows cannot be shown again while a file name is being typed.
        self._show_rows()
        self._show_list_state()

    @_ui_guard('Show files')
    def UIe_show_changed(self, sender, args):
        if self._filling or self.UI_show.SelectedIndex < 0:
            return
        self._show = view.SHOW_CHOICES[self.UI_show.SelectedIndex][0]
        self._view_changed()

    @_ui_guard('Search files')
    def UIe_files_search(self, sender, args):
        if self._filling:
            return
        self._query = self.UI_files_search.Text
        self._view_changed()

    @_ui_guard('Show files')
    def UIe_show_all(self, sender, args):
        self._show, self._query = 'all', u''
        was, self._filling = self._filling, True
        try:
            self.UI_files_search.Text = u''
            self.UI_show.SelectedIndex = 0
        finally:
            self._filling = was
        self._view_changed()

    @_ui_guard('Sort files')
    def UIe_files_sorting(self, sender, args):
        args.Handled = True  # The page sorts its own list; the grid must not reorder the collection.
        key = args.Column.SortMemberPath
        if not key:
            return
        self._sort = view.next_sort(self._sort[0], self._sort[1], key)
        for column in self.UI_files_grid.Columns:
            column.SortDirection = None
        if self._sort[0]:  # A third click: the export order again, no arrow.
            args.Column.SortDirection = ListSortDirection.Descending if self._sort[1] else ListSortDirection.Ascending
        self._view_changed()

    def _empty_text(self, sources, chosen):
        """Why the file list is empty."""
        formats, views = self._formats(), self.kind == 'views'
        if not formats:
            return u'Tick a format on the right.'
        if not views and not set(formats) - set(plan.MODEL_FORMATS):
            return u'{0} files come from 3D views: choose Views and schedules above.'.format(
                u' and '.join(fmt.upper() for fmt in formats))
        if views:
            return (u'Tick views or schedules in the list above.' if not chosen
                    else u'The ticked views make no file in the ticked formats.')
        if not sources:
            return u'No sheets to show. Check the search and the filters.'
        if chosen and 'pdf' not in formats:
            return u'The ticked sheets have no schedules to write to Excel.'
        return u'Tick sheets on the Sheets page: their files are listed here.'

    def _show_list_state(self):
        sources, chosen = self._sources(), self._ticked_ids()
        shown = set(source['id'] for source in sources)
        hidden = len(chosen - shown)
        ticked = sum(1 for row in self._rows if row.IsSelected)
        joined = self._settings['pdf_options']['mode'] != 'per_sheet' and 'pdf' in self._formats()
        left_out = sum(1 for source in sources if source['id'] in chosen
                       and source_key(source, 'pdf') in self._skips[self.kind]) if joined else 0
        word = WORDS[self.kind]
        if hidden:
            note = u'{0} hidden by filters will not be exported.'.format(counted(hidden, 'ticked sheet'))
        elif left_out:
            note = (u'{0} left out of the PDF: its PDF was unticked here before. '
                    u'Untick and tick the {1} to add it.'.format(counted(left_out, 'ticked ' + word), word))
        elif self._rows and not ticked and self.kind == 'sheets':
            note = u'Tick the files to export. Ticks are shared with the Sheets page.'
        else:
            note = u''
        shown_rows = set(id(row) for row in self._shown)
        unseen = view.hidden_note(sum(1 for row in self._rows if row.IsSelected and id(row) not in shown_rows))
        self.UI_list_note.Text = u' '.join(text for text in (unseen, note) if text)
        self._show_issue()
        note = plan.left_out_note(self._settings, self.kind, sources, chosen, self._unavailable())
        self.UI_formats_note.Text = note
        self.UI_formats_note.Visibility = Visibility.Visible if note else Visibility.Collapsed
        empty = u'' if self._rows else self._empty_text(sources, chosen)
        self.UI_empty.Text = empty
        self.UI_empty.Visibility = Visibility.Visible if empty else Visibility.Collapsed
        nothing_shown = bool(self._rows) and not self._shown  # A Show choice or search with no file.
        self.UI_show_empty_text.Text = view.empty_note(self._show, self._query) if nothing_shown else u''
        self.UI_show_empty.Visibility = Visibility.Visible if nothing_shown else Visibility.Collapsed
        seen = sum(1 for row in self._shown if row.IsSelected)  # The header tick acts on the shown rows.
        self._header_tick.IsChecked = False if not seen else True if seen == len(self._shown) else None
        # A file with one source: joined files and the workbook are named in another way.
        named = [row for row in self._rows if row.Key in row.data.get('row_keys', ())] or self._rows
        first = next((row for row in named if row.IsSelected), named[0] if named else None)
        self.UI_pattern_example.Text = u'Example: {0}'.format(first.data.get('filename', u'')) if first else u''

    def _missing_values(self):
        loaded = set(self._data.get('loaded_parameters') or ())
        return [key for key in self.wanted_params() if key not in loaded]

    def _ask_for_values(self):
        """A pattern or group may use a parameter that was not read yet: read it once."""
        missing = [key for key in self._missing_values() if key not in self._asked]
        if missing and self._data:
            self._asked.update(missing)
            self.window.load()

    def _set_ticks(self, rows, value):
        self._commit_cell()  # The grid cannot be refreshed while a file name is being typed.
        if self._editing:
            return
        joined = ('schedules',) if self._settings['pdf_options']['mode'] == 'per_sheet' else ('pdf', 'schedules')
        by_id = dict((source['id'], source) for source in self._sources())
        before = self._ticked_ids()
        after, self._skips[self.kind] = plan.set_file_ticks(
            [row.data for row in rows], value, before, self._skips[self.kind], self._formats(), joined,
            supported=lambda sid, fmt: sid in by_id and plan.makes_file(by_id[sid], fmt, self._data.get('schedules')))
        for row in rows:
            row.IsSelected = bool(value)
        self._set_ticked_ids(after, before)
        self.UI_files_grid.Items.Refresh()
        self.window._update_status()

    @_ui_guard('Tick all files')
    def UIe_tick_all(self, sender, args):
        self._commit_cell()
        rows = list(self._shown)  # Shown rows only: hidden files keep their ticks.
        if rows:
            self._set_ticks(rows, not all(row.IsSelected for row in rows))

    # ---------------------------------------------------------------- file names
    def _commit_cell(self):
        if self._editing:
            self.UI_files_grid.CommitEdit(DataGridEditingUnit.Cell, True)
            self.UI_files_grid.CommitEdit(DataGridEditingUnit.Row, True)

    @_ui_guard('File name')
    def UIe_prepare_edit(self, sender, args):
        self._editing = True
        editor = self.window._find_editor(args.EditingElement)
        if editor is not None:
            editor.Focus()
            editor.SelectAll()

    @_ui_guard('File name')
    def UIe_end_edit(self, sender, args):
        self._editing = False
        if args.EditAction != DataGridEditAction.Commit:
            return
        editor, row = self.window._find_editor(args.EditingElement), args.Row.Item
        if editor is None or not isinstance(row, FileRow):
            return
        text = editor.Text.strip()
        if text == row.Stem:
            return
        if text:
            self._names[self.kind][row.Key] = text
        else:
            self._names[self.kind].pop(row.Key, None)
        self._forget_results()
        self._schedule()

    @_ui_guard('File menu')
    def UIe_files_menu(self, sender, args):
        args.Handled = True
        rows = [row for row in self.UI_files_grid.SelectedItems if isinstance(row, FileRow)]
        if not rows:
            return
        window = self.window
        menu = window._new_menu()
        menu.Items.Add(window._menu_item(u'Use the pattern again', self.UIe_use_pattern,
                                         enabled=any(row.Key in self._names[self.kind] for row in rows)))
        menu.Items.Add(window._menu_item(u'Open file', self.UIe_open_file, tag=rows[0].FullPath,
                                         enabled=len(rows) == 1 and os.path.isfile(rows[0].FullPath)))
        window._open_menu(menu, self.UI_files_grid, PlacementMode.MousePoint)

    @_ui_guard('File name')
    def UIe_use_pattern(self, sender, args):
        for row in self.UI_files_grid.SelectedItems:
            self._names[self.kind].pop(row.Key, None)
        self._forget_results()
        self._schedule()

    @_ui_guard('Open file')
    def UIe_open_file(self, sender, args):
        os.startfile(sender.Tag)

    # ================================================================ export
    @_ui_guard('Refresh')
    def UIe_refresh(self, sender, args):
        self.window.UIe_refresh(sender, args)

    def start_export(self):
        window = self.window
        self._commit_cell()
        if not window._can_write():  # Says so itself when edits are waiting.
            if not window._staged:
                self._set_message(u'Revit is busy — try again in a moment')
            return
        if window.UI_changed_banner.Visibility == Visibility.Visible:
            self._note = u'The model changed, so the list was refreshed. Check it and press Export again.'
            window.load()
            return
        if self._missing_values():
            self._note = u'The values used in the file names were read. Check the list and press Export again.'
            window.load()
            return
        self._forget_results()
        self._rebuild()  # The files are planned from what is ticked right now.
        rows = [row.data for row in self._rows]
        reason = self._block_reason(rows)
        if reason:
            self._set_message(reason)
            return
        window.submit_export(plan.payload(rows, self._settings, self._settings['root'], self._profile, self.kind,
                                          self._sheet_data(), self._ids_ready))


class ProfileNameDialog(OABaseWindow):
    """Asks for the name of a new export profile."""

    def __init__(self, names, owner):
        self._names = list(names)
        self.result_name = None
        wpf.LoadComponent(self, os.path.join(HERE, 'ProfileNameUI.xaml'))
        OABaseWindow.__init__(self)
        self.Owner = owner
        self._validate()
        self.Loaded += self.UIe_loaded

    def UIe_loaded(self, sender, args):
        self.UI_profile_name.Focus()

    def _validate(self):
        name = self.UI_profile_name.Text.strip()
        replace = bool(self.UI_replace_existing.IsChecked)
        taken = name.lower() in [old.lower() for old in self._names if old != profiles.OFFICE_DEFAULT]
        error = u''
        if name:
            try:
                profiles.save_as_name(name, self._names, overwrite=taken)
            except ValueError as ex:
                error = text_type(ex)
        self.UI_replace_existing.Visibility = Visibility.Visible if taken else Visibility.Collapsed
        self.UI_validation_error.Text = error
        self.UI_validation_error.Visibility = Visibility.Visible if error else Visibility.Collapsed
        self.UI_btn_save.IsEnabled = bool(name) and not error and (replace or not taken)

    def UIe_name_changed(self, sender, args):
        self.UI_replace_existing.IsChecked = False  # The answer was about the other name.
        self._validate()

    def UIe_replace_checked(self, sender, args):
        self._validate()

    def UIe_btn_save(self, sender, args):
        if self.UI_btn_save.IsEnabled:
            self.result_name = self.UI_profile_name.Text.strip()
            self.Close()

    def UIe_btn_cancel(self, sender, args):
        self.Close()
