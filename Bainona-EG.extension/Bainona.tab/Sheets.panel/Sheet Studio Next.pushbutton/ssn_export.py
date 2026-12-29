# -*- coding: utf-8 -*-
"""Sheet Studio -- Export page (PDF and DWG).

A UserControl inside the Sheet Studio window. It never touches the Revit API:
it plans files from the window's detached sheet rows (ssn_export_plan) and hands
one JSON request to the window; ssn_export_run does the export.

Ticks are shared with the Sheets page. Saved profiles are the same files the
earlier tool uses; settings this page does not show are kept as they are.
"""
import copy
import os
import time

from pyrevit import script  # noqa: F401 -- must precede wpf
import wpf
import clr
clr.AddReference('PresentationFramework')
clr.AddReference('System.Windows.Forms')
from System import Action, TimeSpan
from System.Collections.ObjectModel import ObservableCollection
from System.Windows import (Visibility, HorizontalAlignment, FontWeights, MessageBox, MessageBoxButton,
                            MessageBoxImage, MessageBoxResult)
from System.Windows.Controls import CheckBox, DataGridEditAction, DataGridEditingUnit, Separator, UserControl
from System.Windows.Controls.Primitives import PlacementMode
from System.Windows.Forms import DialogResult, FolderBrowserDialog
from System.Windows.Threading import DispatcherTimer

from bainona import export_profiles as profiles
from bainona.export_queue import resolve_root, source_key
from bainona.grid_ticks import enable_range_tick
from bainona.sheet_studio_logic import counted
from bainona.wpf import OABaseWindow
import ssn_export_plan as plan
from ssn_window import _ui_guard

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
HIDE_OPTIONS = ('hide_crop_boundaries', 'hide_scope_boxes', 'hide_reference_plane', 'hide_unreferenced_view_tags')
FIXED_TOKENS = (u'Sheet Number', u'Sheet Name', u'Current Revision', u'Revision Date', u'Project Number',
                u'Project Name', u'yyyy', u'MM', u'dd', u'#')
RESULT_TEXT = {'exported': (u'Exported', 'good'), 'failed': (u'Failed', 'bad'), 'skipped': (u'Skipped', '')}
PLAN_TEXT = {'Ready': (u'Ready', ''), 'Skipped': (u'Exists, will skip', ''), 'Duplicate name': (u'Duplicate name', 'bad'),
             'Too long': (u'Path too long', 'bad'), 'Failed': (u'Check name', 'bad')}


class FileRow(object):
    """One file of the list. The object is kept while its key is shown, so the selection survives a refresh."""

    def __init__(self, data):
        self.show(data, None)

    def show(self, data, result):
        self.data = data
        self.Key = data['key']
        self.IsSelected = bool(data.get('is_selected'))
        self.Number = data.get('number', u'')
        members = len(data.get('member_ids', ()))
        self.Name = (u'{0} ({1})'.format(data.get('name', u''), counted(members, 'sheet'))
                     if self.Key.startswith('group:') else data.get('name', u''))
        self.Format = data['format'].upper()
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
                tip = (tip + u'\n' if tip else u'') + u'{0} beside it'.format(counted(result['companions'], 'linked file'))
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
        self._skipped, self._overrides = set(), {}
        self._results, self._result_members = {}, {}
        self._asked = set()  # Parameters already requested from Revit; never ask in a loop.
        self._editing = False
        self._note = u''  # Shown when the sheets have been read again (a read clears the footer).
        self._autocad = None
        self._group_keys, self._setup_names = [], []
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
                               (self.UI_pdf_quality, QUALITY), (self.UI_policy, POLICIES)):
            combo.ItemsSource = [label for unused, label in choices]
        self._profile, self._saved, message = profiles.load_last_profile()
        self._settings = copy.deepcopy(self._saved)
        self._fill_profiles()
        self._show_settings()
        self._show_autocad()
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
        self._schedule()

    def take_note(self):
        note, self._note = self._note, u''
        return note

    def on_sheets_changed(self):
        self._schedule()

    def on_shown(self):
        self._schedule()
        self.update_controls()

    def update_controls(self):
        window = self.window
        self.UI_changed_banner.Visibility = window.UI_changed_banner.Visibility
        self.UI_btn_refresh.IsEnabled = window.UI_btn_refresh.IsEnabled
        chosen = [row.data for row in self._rows if row.IsSelected]
        files = len(chosen)
        sheets = len(set(mid for row in chosen for mid in row['member_ids']))
        window.UI_export_count.Text = (u'{0} from {1}'.format(counted(files, 'file'), counted(sheets, 'sheet'))
                                       if files else u'No files to export')
        reason = plan.block_reason([row.data for row in self._rows], self._settings.get('root', u''),
                                   self._settings.get('formats', []))
        if not reason and not window._idle():
            reason = u'Wait for Revit'
        window.UI_btn_export.Content = u'Export {0}'.format(counted(files, 'file')) if files else u'Export'
        window.UI_btn_export.IsEnabled = not reason
        window.UI_btn_export.ToolTip = reason or u'Export the ticked files'

    def wanted_params(self):
        return plan.needed_params(self._settings, self._specs)

    def on_result(self, data):
        self._results = dict(data.get('results') or {})
        self._result_members = dict((row.Key, tuple(row.data['member_ids'])) for row in self._rows)
        self._schedule()

    def dispose(self):
        self._timer.Stop()
        self._timer.Tick -= self.UIe_rebuild_tick
        self._header_tick.Click -= self.UIe_tick_all
        self.UI_files_grid.ItemsSource = None

    # ================================================================ settings
    @staticmethod
    def _index(choices, value):
        keys = [key for key, unused in choices]
        return keys.index(value) if value in keys else 0

    def _show_settings(self):
        """Settings -> controls. Callers hold self._filling."""
        settings = self._settings
        pdf, dwg = settings['pdf_options'], settings['dwg_options']
        self.UI_format_pdf.IsChecked = 'pdf' in settings['formats']
        self.UI_format_dwg.IsChecked = 'dwg' in settings['formats']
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
        self.UI_pattern.Text = settings['name_templates']['sheets']
        self.UI_root.Text = settings['root']
        self.UI_subfolder.IsChecked = settings['subfolder_per_format']
        self.UI_policy.SelectedIndex = self._index(POLICIES, settings['existing_policy'])
        self.UI_open_folder.IsChecked = settings['open_folder']
        self._fill_choices()
        self._show_cards()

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
            setup = self._settings['dwg_options']['dwg_setup_name']
            names = list(self._data.get('dwg_setups') or [])
            labels = [REVIT_DEFAULT] + names
            self._setup_names = [u''] + names
            if setup not in self._setup_names:
                self._setup_names.append(setup)
                labels.append(setup + (MISSING if self._data else u''))
            self.UI_dwg_setup.ItemsSource = labels
            self.UI_dwg_setup.SelectedIndex = self._setup_names.index(setup)
        finally:
            self._filling = was

    def _show_cards(self):
        def shown(value):
            return Visibility.Visible if value else Visibility.Collapsed
        formats = self._settings['formats']
        self.UI_card_pdf.Visibility = shown('pdf' in formats)
        self.UI_card_dwg.Visibility = shown('dwg' in formats)
        self.UI_pdf_group_row.Visibility = shown(self._settings['pdf_options']['mode'] == 'grouped')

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
        return {'formats': [fmt for fmt, box in (('pdf', self.UI_format_pdf), ('dwg', self.UI_format_dwg)) if box.IsChecked],
                'pdf_options': pdf,
                'dwg_options': {'dwg_setup_name': self._setup_names[max(0, self.UI_dwg_setup.SelectedIndex)],
                                'export_xrefs': bool(self.UI_dwg_xrefs.IsChecked),
                                'clean_viewport_frames': bool(self.UI_dwg_frames.IsChecked),
                                'clean_outside_titleblock': bool(self.UI_dwg_outside.IsChecked)},
                'name_template': self.UI_pattern.Text, 'root': self.UI_root.Text.strip(),
                'subfolder_per_format': bool(self.UI_subfolder.IsChecked),
                'existing_policy': POLICIES[max(0, self.UI_policy.SelectedIndex)][0],
                'open_folder': bool(self.UI_open_folder.IsChecked)}

    @_ui_guard('Export setting')
    def UIe_setting(self, sender, args):
        if self._filling:
            return
        self._settings = plan.overlay_settings(self._settings, self._read_controls(), self._saved['formats'])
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

    @_ui_guard('Insert value')
    def UIe_token_menu(self, sender, args):
        window = self.window
        menu = window._new_menu()
        for name in FIXED_TOKENS:
            label = {u'#': u'Counter (#)', u'yyyy': u'Year (yyyy)', u'MM': u'Month (MM)', u'dd': u'Day (dd)'}.get(name, name)
            menu.Items.Add(window._menu_item(label, self.UIe_token, tag=name))
        if self._specs:
            menu.Items.Add(Separator())
        for spec in self._specs:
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
        note = plan.missing_note(self._settings)
        self.UI_profile_note.Text = note
        self.UI_profile_note.Visibility = Visibility.Visible if note else Visibility.Collapsed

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
        context.update({'yyyy': time.strftime('%Y'), 'MM': time.strftime('%m'), 'dd': time.strftime('%d'),
                        'Purpose': u'', 'Issue Id': u'', 'Issued to': u''})
        return context

    def _planned(self):
        """Fresh rows from the sheets shown now. Never reuse an older list for an export."""
        window = self.window
        ticked = set(row.Id for row in window._ticked())
        self._skipped = plan.prune_skipped(self._skipped, [row.data for row in window._rows], ticked)
        return plan.build_rows([row.data for row in window._visible], self._settings, self._settings['root'],
                               ticked, self._skipped, self._overrides, self._specs, self._context())

    def _rebuild(self):
        rows = self._planned()
        kept = dict((row.Key, row) for row in self._rows)
        fresh = []
        for data in rows:
            result = self._results.get(data['key'])
            if result is not None and self._result_members.get(data['key']) != tuple(data['member_ids']):
                result = None  # A combined PDF whose sheets changed since the run.
            row = kept.get(data['key']) or FileRow(data)
            row.show(data, result)
            fresh.append(row)
        same = [row.Key for row in fresh] == [row.Key for row in self._rows]
        self._rows = fresh
        if same:
            self.UI_files_grid.Items.Refresh()  # Keeps selection and scroll position.
        else:
            self._collection.Clear()
            for row in fresh:
                self._collection.Add(row)
        self._show_list_state()
        self._ask_for_values()
        self.update_controls()

    def _show_list_state(self):
        window = self.window
        shown = set(row.Id for row in window._visible)
        hidden = sum(1 for row in window._ticked() if row.Id not in shown)
        ticked = sum(1 for row in self._rows if row.IsSelected)
        joined = self._settings['pdf_options']['mode'] != 'per_sheet' and 'pdf' in self._settings['formats']
        left_out = sum(1 for row in window._visible if row.IsSelected
                       and source_key(row.data, 'pdf') in self._skipped) if joined else 0
        if hidden:
            note = u'{0} hidden by filters will not be exported.'.format(counted(hidden, 'ticked sheet'))
        elif left_out:
            note = (u'{0} left out of the PDF: its PDF was unticked here before. '
                    u'Untick and tick the sheet to add it.'.format(counted(left_out, 'ticked sheet')))
        elif self._rows and not ticked:
            note = u'Tick the files to export. Ticks are shared with the Sheets page.'
        else:
            note = u''
        self.UI_list_note.Text = note
        if self._rows:
            empty = u''
        elif not self._settings['formats'] or not set(plan.PAGE_FORMATS) & set(self._settings['formats']):
            empty = u'Tick PDF or DWG on the right.'
        elif not window._visible:
            empty = u'No sheets to show. Check the search and the filters.'
        else:
            empty = u'Tick sheets on the Sheets page: they go into one PDF here.'
        self.UI_empty.Text = empty
        self.UI_empty.Visibility = Visibility.Visible if empty else Visibility.Collapsed
        self._header_tick.IsChecked = False if not ticked else True if ticked == len(self._rows) else None
        first = next((row for row in self._rows if row.IsSelected), self._rows[0] if self._rows else None)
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
        window = self.window
        formats = [fmt for fmt in self._settings['formats'] if fmt in plan.PAGE_FORMATS]
        joined = () if self._settings['pdf_options']['mode'] == 'per_sheet' else ('pdf',)
        before = set(row.Id for row in window._ticked())
        after, self._skipped = plan.set_file_ticks([row.data for row in rows], value, before, self._skipped,
                                                   formats, joined)
        for row in rows:
            row.IsSelected = bool(value)
        by_id = window._row_by_id
        window._set_ticks([by_id[sid] for sid in after - before if sid in by_id], True)
        window._set_ticks([by_id[sid] for sid in before - after if sid in by_id], False)
        self.UI_files_grid.Items.Refresh()
        window._update_status()

    @_ui_guard('Tick all files')
    def UIe_tick_all(self, sender, args):
        self._commit_cell()
        if self._rows:
            self._set_ticks(list(self._rows), not all(row.IsSelected for row in self._rows))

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
            self._overrides[row.Key] = text
        else:
            self._overrides.pop(row.Key, None)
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
                                         enabled=any(row.Key in self._overrides for row in rows)))
        menu.Items.Add(window._menu_item(u'Open file', self.UIe_open_file, tag=rows[0].FullPath,
                                         enabled=len(rows) == 1 and os.path.isfile(rows[0].FullPath)))
        window._open_menu(menu, self.UI_files_grid, PlacementMode.MousePoint)

    @_ui_guard('File name')
    def UIe_use_pattern(self, sender, args):
        for row in self.UI_files_grid.SelectedItems:
            self._overrides.pop(row.Key, None)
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
        reason = plan.block_reason(rows, self._settings['root'], self._settings['formats'])
        if reason:
            self._set_message(reason)
            return
        window.submit_export(plan.payload(rows, self._settings, self._settings['root'], self._profile))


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
