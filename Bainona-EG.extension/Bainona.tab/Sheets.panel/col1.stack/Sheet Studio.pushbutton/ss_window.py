# -*- coding: utf-8 -*-
"""Sheet Studio. WPF handlers stage detached values; script.py owns all writes."""
import os
import io
import time
import traceback
import copy
from functools import wraps
import clr
clr.AddReference('PresentationFramework')
clr.AddReference('PresentationCore')
clr.AddReference('System.Windows.Forms')
# ListSortDirection: System.ComponentModel.TypeConverter on .NET 8 (Revit 2025+),
# System.dll on .NET Framework (Revit 2022-2024). Reference whichever exists.
# Graphics similarly lives in System.Drawing.Common on .NET 8.
for _asm in ('System.ComponentModel.TypeConverter', 'System', 'System.Drawing.Common', 'System.Drawing'):
    try:
        clr.AddReference(_asm)
    except Exception:  # noqa: BLE001 -- absent on the other runtime, by design
        pass

# pyRevit must be imported before 'import wpf': it sets up the paths that
# make IronPython's wpf module loadable in a ribbon-button run
# (RampBuilder / Link Manager precedent). Without it: 'No module named _wpf'.
from pyrevit import script as _pyrevit_paths  # noqa: F401
import wpf
from System import Action, Object, String, IntPtr, Array
from System.Collections.Generic import Dictionary
from System.Collections.ObjectModel import ObservableCollection
from System.ComponentModel import ListSortDirection
from System.Windows import (Visibility, Thickness, HorizontalAlignment, VerticalAlignment,
                            FrameworkElementFactory, DataTemplate, WindowStartupLocation,
                            WindowState, SystemParameters, TextTrimming, RoutedEventHandler,
                            Style, Setter, Trigger, DataTrigger, Clipboard, MessageBox,
                            MessageBoxButton, MessageBoxImage, MessageBoxResult, UIElement)
from System.Windows.Controls import (CheckBox, TextBlock, StackPanel, DockPanel, Dock,
                                    Orientation, DataGridTextColumn, DataGridTemplateColumn,
                                    DataGridLength, ScrollViewer, TextBox, ComboBox,
                                    DataGridCell, DataGridCellInfo, DataGridEditingUnit,
                                    DataGridEditAction, ContextMenu, MenuItem, Control)
from System.Windows.Controls.Primitives import ToggleButton, ButtonBase
from System.Windows.Data import Binding, BindingMode, UpdateSourceTrigger
from System.Windows.Input import Key, Keyboard, ModifierKeys, Mouse, MouseButtonState, MouseButtonEventHandler
from System.Windows.Media import VisualTreeHelper, FontFamily
from System.Windows.Threading import DispatcherPriority
from System.Windows.Forms import Screen, OpenFileDialog, SaveFileDialog, DialogResult
from System.Windows.Interop import HwndSource, WindowInteropHelper
from System.Drawing import Graphics

from bainona.wpf import OABaseWindow
from bainona.grid_ticks import enable_range_tick
from ss_export import ExportMixin
from bainona.sheet_studio_logic import (natural_sort_key, search_matches, filter_matches,
                                        normalise_state, save_json, preference_path,
                                        visible_text, hidden_characters, hidden_character_tip,
                                        fit_geometry, tick_range, validate_sheet_edits,
                                        clipboard_column_values, counted)

HERE = os.path.dirname(__file__)
GRID_NAMES = ('UI_sheets_grid', 'UI_placeholders_grid', 'UI_rev_matrix_grid')
DISPLAY_FIELDS = {'Number': 'number', 'Name': 'name', 'TitleBlock': 'title_block',
                  'CurrentRev': 'current_revision', 'RevDate': 'revision_date',
                  'DrawnBy': 'drawn_by', 'CheckedBy': 'checked_by', 'Views': 'views',
                  'InSheetList': 'in_sheet_list'}


def content_text(value):
    """TextBlock bypasses WPF AccessText underscore processing on all controls."""
    block = TextBlock()
    block.Text = unicode(value or '')
    block.TextTrimming = TextTrimming.CharacterEllipsis
    block.ToolTip = block.Text
    return block


def readonly_header(label):
    panel = DockPanel()
    panel.ToolTip = 'Read-only parameter'
    icon = content_text(u'\ue72e')
    icon.FontFamily = FontFamily('Segoe MDL2 Assets')
    icon.FontSize = 11
    icon.Margin = Thickness(6, 0, 0, 0)
    icon.VerticalAlignment = VerticalAlignment.Center
    icon.SetResourceReference(TextBlock.ForegroundProperty, 'TextMuted')
    DockPanel.SetDock(icon, Dock.Right)
    panel.Children.Add(icon)
    panel.Children.Add(content_text(label))
    return panel


def _mouse_debug(window, phase, e=None):
    """Opt-in diagnostics only. Never handle input or release a pressed Button."""
    if os.environ.get('BAINONA_SHEET_STUDIO_DEBUG') != '1':
        return
    def label(element):
        if element is None:
            return 'None'
        return u'{0}({1}, pressed={2})'.format(element.GetType().Name, getattr(element, 'Name', ''),
                                             getattr(element, 'IsPressed', 'n/a'))
    try:
        point = Mouse.GetPosition(window)
        hit = window.InputHitTest(point)
        line = u'{0} {1} {2}: captured={3}; hit={4}; source={5}; handled={6}; xy={7}; size={8}x{9}\n'.format(
            time.strftime('%Y-%m-%d %H:%M:%S'), window.Title, phase, label(Mouse.Captured),
            label(hit), label(e.OriginalSource) if e else 'None', e.Handled if e else False,
            point, window.ActualWidth, window.ActualHeight)
        path = os.path.join(os.environ.get('APPDATA', ''), 'Bainona', 'sheet_studio', 'debug.log')
        folder = os.path.dirname(path)
        if not os.path.isdir(folder):
            os.makedirs(folder)
        with io.open(path, 'a', encoding='utf-8') as stream:
            stream.write(line)
    except Exception:
        # Use the existing visible error route if the explicitly requested log fails.
        report_ui_error(window, 'mouse diagnostics')


def initialise_dialog(window, owner):
    """Finish sizing before HWND creation and release stale modal capture once."""
    window.Owner = owner
    # Max constraints participate in the FIRST measure; no post-init Height
    # reassignment against WindowChrome. Preview lists remain in star rows.
    window.MaxHeight = max(window.MinHeight, min(window.Height, owner.ActualHeight-24))
    window.MaxWidth = max(window.MinWidth, min(window.Width, owner.ActualWidth-24))
    def ready(sender, e):
        _mouse_debug(window, e.RoutedEvent.Name if hasattr(e, 'RoutedEvent') else 'ContentRendered')
        # ContentRendered can follow a real input event: never break a new press.
        if Mouse.LeftButton != MouseButtonState.Pressed:
            Mouse.Capture(None)
    window.Loaded += ready
    window.ContentRendered += ready
    if os.environ.get('BAINONA_SHEET_STUDIO_DEBUG') == '1':
        for event, phase in ((UIElement.PreviewMouseLeftButtonDownEvent, 'PreviewMouseLeftButtonDown'),
                             (UIElement.PreviewMouseLeftButtonUpEvent, 'PreviewMouseLeftButtonUp')):
            def log(sender, e, phase=phase):
                _mouse_debug(window, phase, e)
            window.AddHandler(event, MouseButtonEventHandler(log), True)


def show_sheet_dialog(dialog):
    _mouse_debug(dialog.Owner, 'Before ShowDialog')
    Mouse.Capture(None)
    return dialog.ShowDialog()


def report_ui_error(window, handler):
    details = traceback.format_exc()
    path = os.path.join(os.environ.get('APPDATA', ''), 'Bainona', 'sheet_studio', 'errors.log')
    message = u'Something went wrong — details saved to errors.log'
    try:
        folder = os.path.dirname(path)
        if not os.path.isdir(folder):
            os.makedirs(folder)
        with io.open(path, 'a', encoding='utf-8') as stream:
            stream.write(u'\n{0} {1}\n{2}'.format(time.strftime('%Y-%m-%d %H:%M:%S'), handler, details))
    except Exception as ex:
        message = u'Something went wrong — errors.log could not be saved'
        details += u'\nLog failure: ' + unicode(ex)
    target = window if hasattr(window, 'UI_status') else window.Owner
    if target is not None:
        target._ui_error = message
        target.UI_status.Text = message
        target.UI_status.ToolTip = details
        target.UI_status.SetResourceReference(TextBlock.ForegroundProperty, 'BrandWarning')
        if hasattr(target, 'UI_result_strip'):
            target.UI_result_strip.Visibility = Visibility.Visible
            target.UI_result_summary.Text = message
            target.UI_result_details.Text = details
    if hasattr(window, 'UI_error'):
        window.UI_error.Text = message
        window.UI_error.ToolTip = details


def guard_ui_handlers(cls):
    """Wrap local AND inherited chrome handlers before LoadComponent wires them."""
    def guarded(method):
        @wraps(method)
        def invoke(self, *args):
            try:
                return method(self, *args)
            except Exception:
                # Closing must fail closed: a report/geometry/binding error
                # must not discard staged values or dispatch a stale payload.
                if method.__name__ == 'UIe_closing' and args:
                    args[-1].Cancel = True
                report_ui_error(self, method.__name__)
        return invoke
    for name in dir(cls):
        method = getattr(cls, name)
        if name.startswith('UIe_') and callable(method):
            setattr(cls, name, guarded(method))
    return cls


class SheetRow(object):
    def __init__(self, data, revisions, ticked=False):
        self.data = data
        self.Id = data['id']
        self.UniqueId = data['unique_id']
        self.IsSelected = ticked
        self.IsStaged = False
        self.State = 'Placeholder' if data['is_placeholder'] else 'Sheet'
        self.SheetGroup = ''
        self.Params = Dictionary[String, Object]()
        self.Values = Dictionary[String, Object]()
        self.Display = Dictionary[String, Object]()
        self.CellState = Dictionary[String, Object]()
        self.CellTips = Dictionary[String, Object]()
        self.RevText = Dictionary[String, Object]()
        self.RevTip = Dictionary[String, Object]()
        for key, value in data['params'].items():
            self.Params[key] = value
        for prop, key in DISPLAY_FIELDS.items():
            setattr(self, prop, visible_text(data[key]) if prop in ('Number', 'Name') else data[key])
            # Display aliases also let pure search inspect every shown column.
            data['params'][prop] = data[key]
        self.HasHidden = bool(hidden_characters(data['number'] + data['name']))
        self.NumberTip = hidden_character_tip(data['number'])
        self.NameTip = hidden_character_tip(data['name'])
        self.Warning = u'⚠' if self.HasHidden else ''
        self.HiddenTip = hidden_character_tip(data['number'] + data['name'])

    def build_matrix_cells(self, revisions, base_matrix, matrix_edits, revisions_by_id):
        sid = self.Id
        for rev in revisions:
            rid = rev['id']
            base_state = base_matrix.get((sid, rid), 'none')
            is_staged = (sid, rid) in matrix_edits
            current_state = matrix_edits.get((sid, rid), base_state)
            is_issued = bool(rev.get('issued', False))

            if current_state == 'cloud':
                txt = u'●'
                tip = u'Shown by a revision cloud \u2014 remove the cloud in Revit'
            elif current_state == 'additional':
                txt = u'✓'
                tip = u'Staged: will be included on sheet' if is_staged else (
                    u'Revision has been issued (locked)' if is_issued else u'Included on sheet'
                )
            else:
                txt = u''
                tip = u'Staged: will be removed from sheet' if is_staged else (
                    u'Revision has been issued (locked)' if is_issued else u'Not on sheet (click to include)'
                )

            key_str = str(rid)
            self.RevText[key_str] = txt
            self.RevTip[key_str] = tip

            cell_key = 'rev_' + key_str
            self.CellState[cell_key] = 'staged' if is_staged else ''
            self.CellTips[cell_key] = tip

    def build_membership(self, revisions):
        data = self.data
        self.Membership = Dictionary[String, Object]()
        self.Locks = Dictionary[String, Object]()
        self.RevisionTips = Dictionary[String, Object]()
        for rev in revisions:
            key = str(rev['id'])
            present = rev['id'] in data['all_revisions']
            cloud = rev['id'] in data['cloud_revisions']
            self.Membership[key] = present
            self.Locks[key] = u'\U0001f512' if cloud else ''
            self.RevisionTips[key] = ('Cloud-driven (inferred): in all revisions, absent from additional revisions.'
                                      if cloud else 'Additional revision (may also have clouds).' if present
                                      else 'Not on this sheet.')


class RevisionRow(object):
    def __init__(self, data):
        for prop, key in (('Seq', 'sequence'), ('Rev', 'number'), ('Date', 'date'),
                          ('Description', 'description'), ('Issued', 'issued')):
            setattr(self, prop, data[key])


@guard_ui_handlers
class OA_ColumnsWindow(OABaseWindow):
    def __init__(self, specs, selected, owner):
        self._ready = False
        self._specs = specs
        self.selected = set(selected)
        self.result_columns = None
        wpf.LoadComponent(self, os.path.join(HERE, 'ColumnsUI.xaml'))
        super(OA_ColumnsWindow, self).__init__()
        initialise_dialog(self, owner)
        self._ready = True
        self._populate()

    def _populate(self):
        self.UI_choices.Children.Clear()
        query = self.UI_search.Text.lower()
        previous = None
        ordered = sorted(self._specs, key=lambda p: (p['group'], p['key'] not in self.selected,
                                                    natural_sort_key(p['label'])))
        for spec in ordered:
            if query not in spec['label'].lower():
                continue
            heading = spec['group']
            if heading != previous:
                title = content_text(heading)
                title.Margin = Thickness(0, 8, 0, 12)
                title.SetResourceReference(TextBlock.ForegroundProperty, 'TextSecondary')
                self.UI_choices.Children.Add(title)
                previous = heading
            box = CheckBox()
            panel = DockPanel()
            if spec['readonly']:
                tag = content_text('read-only')
                tag.FontSize = 10
                tag.Margin = Thickness(10, 0, 0, 0)
                tag.SetResourceReference(TextBlock.ForegroundProperty, 'TextMuted')
                DockPanel.SetDock(tag, Dock.Right)
                panel.Children.Add(tag)
            panel.Children.Add(content_text(spec['label']))
            box.Content = panel
            box.Tag = spec['key']
            box.IsChecked = spec['key'] in self.selected
            box.ToolTip = 'Read-only parameter' if spec['readonly'] else 'Writable parameter'
            box.Margin = Thickness(0, 0, 0, 10)
            box.Click += self.UIe_choice_clicked
            self.UI_choices.Children.Add(box)

    def UIe_choice_clicked(self, sender, e):
        if sender.IsChecked:
            self.selected.add(sender.Tag)
        else:
            self.selected.discard(sender.Tag)

    def UIe_search_changed(self, sender, e):
        if self._ready:
            self._populate()

    def UIe_use(self, sender, e):
        self.result_columns = [p['key'] for p in self._specs if p['key'] in self.selected]
        self.Close()

    def UIe_cancel(self, sender, e):
        self.Close()


@guard_ui_handlers
class OA_SheetStudioWindow(ExportMixin, OABaseWindow):
    def __init__(self, snapshot, session_state=None, owner_handle=None,
                 parameter_loader=None, last_report=None, pending_edits=None,
                 view_loader=None, pending_revision_changes=None, cloud_loader=None,
                 element_map_loader=None):
        started = time.time()
        self.timings = {}
        self._ready = False
        self.result_action = 'close'
        self.result_payload = {}
        self.session_state = normalise_state(session_state)
        if self.session_state['document_key'] != snapshot['document_key']:
            self.session_state['anchors'] = {}
            self.session_state['scroll'] = {}
        self._snapshot = snapshot
        self._baseline = dict((r['id'], copy.deepcopy(r)) for r in snapshot['rows'])
        self._edit_keys = snapshot.get('edit_keys', {'number': 'number', 'name': 'name',
                                                   'title_block': 'title_block_type'})
        self._parameter_loader = parameter_loader
        self._view_loader = view_loader
        self._cloud_loader = cloud_loader
        self._element_map_loader = element_map_loader
        self._ifc_element_map = None
        self._edits = {}
        self._edit_originals = {}
        self._stale_errors = {}
        self._errors = {}
        self._matrix_edits = dict(pending_revision_changes) if pending_revision_changes else {}
        self._base_matrix = {}
        self._matrix_rev_columns = {}
        self._revisions_by_id = dict((r['id'], r) for r in snapshot.get('revisions', []))
        self._column_fields = {}
        self._editing = None
        self._refresh_queued = False
        self._closing_for_action = False
        self._close_accepted = False
        self._specs = snapshot['parameters']
        self._by_key = dict((p['key'], p) for p in self._specs)
        self._filters = self.session_state['filters']
        self._sort = self.session_state['sort']
        self._pref_error = ''
        self._ui_error = ''
        self._owner_handle = owner_handle
        self._last_tick = {}
        self._built_grids = set([GRID_NAMES[0]])
        self._restored_grids = set()
        ticks = self.session_state['ticks'] if self.session_state['document_key'] == snapshot['document_key'] else {}
        step = time.time()
        self._rows = [SheetRow(copy.deepcopy(r), snapshot['revisions'],
                              ticks.get(str(r['id'])) == r['unique_id']) for r in snapshot['rows']]
        self._row_by_id = dict((r.Id, r) for r in self._rows)
        self.timings['row_objects_ms'] = (time.time()-step)*1000
        self._ticked_ids = set(r.Id for r in self._rows if r.IsSelected)
        self._sheets = [r for r in self._rows if not r.data['is_placeholder']]
        self._placeholders = [r for r in self._rows if r.data['is_placeholder']]
        self._visible = []
        step = time.time()
        wpf.LoadComponent(self, os.path.join(HERE, 'SheetStudioUI.xaml'))
        self.timings['xaml_load_ms'] = (time.time()-step)*1000
        step = time.time()
        super(OA_SheetStudioWindow, self).__init__()
        self.timings['theme_merge_ms'] = (time.time()-step)*1000
        # Column headers have their own name scope under wpf.LoadComponent.
        self.UI_tick_all = self.UI_sheets_grid.Columns[0].Header
        self.UI_subtitle.Text = u'{0} · {1}'.format(snapshot['title'], counted(len(self._sheets), 'sheet'))
        self.UI_subtitle.ToolTip = u'Stage edits, then Apply · ' + counted(len(self._placeholders), 'placeholder')
        self._collections = {}
        for name in GRID_NAMES:
            collection = ObservableCollection[SheetRow]()
            self._collections[name] = collection
            getattr(self, name).ItemsSource = collection
        enable_range_tick(self.UI_sheets_grid, lambda row: row.IsSelected,
                          self._set_sheet_ticks)
        self._group_options = [(p['key'], p['label']) for p in self._specs]
        if snapshot['has_collections']:
            self._group_options.insert(0, ('collection', 'Sheet Collection'))
        self._group_options.append(('title_block', 'Title Block'))
        default = 'title_block'
        for name in ('Sheet Group', 'Discipline', 'Sheet Collection'):
            match = [p['key'] for p in self._specs if p['name'] == name]
            if name == 'Sheet Collection' and snapshot['has_collections']:
                match = ['collection']
            if match:
                default = match[0]
                break
        keys = [key for key, label in self._group_options]
        saved = self.session_state['group_by']
        self._group_key = snapshot.get('group_by', saved if saved in keys else default)
        self.UI_group_by.ItemsSource = [label for key, label in self._group_options]
        self.UI_group_by.SelectedIndex = keys.index(self._group_key)
        self.UI_sheets_search.Text = self.session_state['search']
        self._init_export(view_loader)
        self._selected_columns = snapshot.get('selected_columns', [])
        self._extra_columns = {}
        for row in self._rows:
            self._project_row(row)
        self._restore_pending_edits(pending_edits)
        step = time.time()
        self._configure_sheet_grid()
        self._apply_columns()
        self._assign_sort_keys()
        self.timings['grid_columns_ms'] = (time.time()-step)*1000
        step = time.time()
        self._restore_geometry()
        self.timings['geometry_ms'] = (time.time()-step)*1000
        self.UI_tabs.SelectedIndex = self.session_state['tab']
        self._active_tab = self.UI_tabs.SelectedIndex
        self._ready = True
        step = time.time()
        self._build_filters()
        self.timings['filter_build_ms'] = (time.time()-step)*1000
        # Build the selected deferred tab before filling collections. The former
        # order filled, sorted and restored twice on a non-Sheets saved tab.
        step = time.time()
        self._ensure_tab(refresh=False)
        self.timings['grid_columns_ms'] += (time.time()-step)*1000
        step = time.time()
        self._refresh_rows()
        self._validate_edits(refresh=False)
        self.timings['row_filter_sort_ms'] = (time.time()-step)*1000
        step = time.time()
        self._restore_layout()
        self.timings['layout_restore_ms'] = (time.time()-step)*1000
        self._show_report(last_report)
        if self._export_profile_message and not last_report:
            self._show_report({'summary': self._export_profile_message, 'details': [], 'unresolved': False})
        self.Loaded += self.UIe_loaded
        self.UI_tabs.SelectionChanged += self.UIe_tab_changed
        self.Closing += self.UIe_closing
        self.timings['total_ms'] = (time.time()-started)*1000
        if os.environ.get('BAINONA_SHEET_STUDIO_DEBUG', '').lower() in ('1', 'true'):
            from pyrevit import script as pyscript
            pyscript.get_output().print_md('Sheet Studio window timings (ms): {0}'.format(
                ', '.join('{0}={1:.1f}'.format(k, self.timings[k]) for k in sorted(self.timings))))

    def _restore_pending_edits(self, pending_edits):
        for edit in pending_edits or []:
            row = self._row_by_id.get(edit.get('id'))
            if row and row.UniqueId == edit.get('unique_id', row.UniqueId):
                key = edit.get('key')
                if key:
                    pair = (row.Id, key)
                    baseline = self._original_value(row, key)
                    original = copy.deepcopy(edit.get('original', baseline))
                    self._edits[pair] = edit.get('value')
                    self._edit_originals[pair] = original
                    if original != baseline:
                        self._stale_errors[pair] = ('The model value changed after this edit was staged. '
                                                    'Review and edit this cell again, or Clear Edits.')
                    self._project_row(row)

    def _original_value(self, row, key):
        data = self._baseline[row.Id]
        if key == self._edit_keys['number']:
            return data['number']
        if key == self._edit_keys['name']:
            return data['name']
        if key == self._edit_keys['title_block']:
            return sorted(b['type_id'] for b in data.get('title_blocks', []))
        return data.get('params', {}).get(key, '')

    def _project_row(self, row):
        """Keep display glyphs out of raw editor values and write payloads."""
        data = row.data
        for field in ('number', 'name'):
            key = self._edit_keys[field]
            value = self._edits.get((row.Id, key), self._original_value(row, key))
            value = unicode(value if value is not None else '')
            data[field] = value
            row.Values[key] = value
            row.Display[key] = visible_text(value)
            setattr(row, field.title(), visible_text(value))
        for key in list(data['params']):
            if key not in self._by_key:
                continue
            value = self._edits.get((row.Id, key), self._original_value(row, key))
            value = unicode(value if value is not None else '')
            data['params'][key] = value
            row.Params[key] = value
            row.Values[key] = value
            row.Display[key] = value
        key = self._edit_keys['title_block']
        if (row.Id, key) in self._edits:
            tid = self._edits[(row.Id, key)]
            row.TitleBlock = next((t['label'] for t in self._snapshot.get('title_block_types', [])
                                   if t['id'] == tid), unicode(tid))
            data['title_block'] = row.TitleBlock
        else:
            row.TitleBlock = self._baseline[row.Id]['title_block']
            data['title_block'] = row.TitleBlock
        row.HasHidden = bool(hidden_characters(data['number'] + data['name']))
        row.Warning = u'⚠' if row.HasHidden else ''
        row.NumberTip = hidden_character_tip(data['number'])
        row.NameTip = hidden_character_tip(data['name'])
        row.HiddenTip = hidden_character_tip(data['number'] + data['name'])
        for prop, field in DISPLAY_FIELDS.items():
            data['params'][prop] = data[field]
        row.IsStaged = any(sid == row.Id for sid, k in self._edits)

    def _cell_style(self, key):
        style = Style(DataGridCell)
        base = self.TryFindResource(clr.GetClrType(DataGridCell))
        if isinstance(base, Style):
            style.BasedOn = base
        selected = Trigger()
        selected.Property = DataGridCell.IsSelectedProperty
        selected.Value = True
        selected.Setters.Add(Setter(Control.BackgroundProperty, self.FindResource('BgAlt')))
        selected.Setters.Add(Setter(Control.BorderBrushProperty, self.FindResource('BrandNavyLight')))
        selected.Setters.Add(Setter(Control.BorderThicknessProperty, Thickness(1)))
        style.Triggers.Add(selected)
        trigger = DataTrigger()
        trigger.Binding = Binding('CellState[{0}]'.format(key))
        trigger.Value = 'staged'
        trigger.Setters.Add(Setter(Control.BackgroundProperty, self.FindResource('BrandAccentSoft')))
        style.Triggers.Add(trigger)
        error = DataTrigger()
        error.Binding = Binding('CellState[{0}]'.format(key))
        error.Value = 'error'
        error.Setters.Add(Setter(Control.BackgroundProperty, self.FindResource('BrandDangerSoft')))
        error.Setters.Add(Setter(Control.ForegroundProperty, self.FindResource('BrandWarning')))
        style.Triggers.Add(error)
        style.Setters.Add(Setter(DataGridCell.ToolTipProperty, Binding('CellTips[{0}]'.format(key))))
        return style

    def _editor_column(self, label, key, path, width, yesno=False):
        col = DataGridTemplateColumn()
        col.Header = label
        col.SortMemberPath = path
        col.Width = DataGridLength(width)
        col.MinWidth = 140 if path == 'Name' else 24
        col.CellStyle = self._cell_style(key)
        text = FrameworkElementFactory(TextBlock)
        text.SetBinding(TextBlock.TextProperty, Binding('Display[{0}]'.format(key)))
        text.SetValue(TextBlock.StyleProperty, self.Resources['CellText'])
        text.SetBinding(TextBlock.ToolTipProperty, Binding('CellTips[{0}]'.format(key)))
        text.SetValue(TextBlock.MarginProperty, Thickness(4, 0, 4, 0))
        template = DataTemplate()
        template.VisualTree = text
        col.CellTemplate = template
        root = FrameworkElementFactory(ComboBox if yesno else TextBox)
        binding = Binding('Values[{0}]'.format(key))
        binding.Mode = BindingMode.TwoWay
        binding.UpdateSourceTrigger = UpdateSourceTrigger.Explicit
        if yesno:
            root.SetValue(ComboBox.ItemsSourceProperty, Array[String](['', 'Yes', 'No']))
            root.SetBinding(ComboBox.SelectedItemProperty, binding)
        else:
            root.SetBinding(TextBox.TextProperty, binding)
        root.SetValue(Control.VerticalContentAlignmentProperty, VerticalAlignment.Center)
        edit = DataTemplate()
        edit.VisualTree = root
        col.CellEditingTemplate = edit
        self._column_fields[col] = key
        return col

    def _configure_sheet_grid(self):
        grid = self.UI_sheets_grid
        for col in list(grid.Columns):
            if isinstance(col, DataGridTextColumn):
                path = col.Binding.Path.Path
                if path in ('Number', 'Name'):
                    index = grid.Columns.IndexOf(col)
                    field = path.lower()
                    replacement = self._editor_column(col.Header, self._edit_keys[field], path,
                                                       col.Width.Value)
                    grid.Columns.Remove(col)
                    grid.Columns.Insert(index, replacement)
                else:
                    col.IsReadOnly = True
                    if path != 'Warning':
                        col.Header = readonly_header(unicode(col.Header))
                    if path == 'TitleBlock':
                        col.CellStyle = self._cell_style(self._edit_keys['title_block'])
            else:
                col.IsReadOnly = True
        grid.BeginningEdit += self.UIe_beginning_edit
        grid.PreparingCellForEdit += self.UIe_preparing_edit
        grid.PreviewTextInput += self.UIe_grid_text_input
        grid.CellEditEnding += self.UIe_cell_edit_ending
        grid.PreviewMouseRightButtonDown += self.UIe_cell_right_click
        menu = ContextMenu()
        for text, command in (('Fill down', 'fill'), ('Clear value', 'clear'),
                              ('Copy', 'copy'), ('Paste', 'paste')):
            item = MenuItem()
            item.Header = text
            item.Tag = command
            item.Click += self.UIe_cell_command
            menu.Items.Add(item)
        grid.ContextMenu = menu

    def _payload_edits(self):
        return [{'id': sid, 'unique_id': self._row_by_id[sid].UniqueId, 'key': key,
                 'value': value, 'original': self._edit_originals.get(
                     (sid, key), self._original_value(self._row_by_id[sid], key))}
                for (sid, key), value in sorted(self._edits.items())]

    @property
    def pending_edits(self):
        return self._payload_edits()

    @property
    def pending_revision_changes(self):
        return dict(self._matrix_edits)

    def _stage_cell(self, row, key, value, refresh=True):
        if not key:
            return
        original = self._original_value(row, key)
        if key == self._edit_keys['title_block']:
            unchanged = bool(original) and all(t == value for t in original)
        else:
            value = unicode(value if value is not None else '')
            unchanged = value == unicode(original if original is not None else '')
        if unchanged:
            self._edits.pop((row.Id, key), None)
            self._edit_originals.pop((row.Id, key), None)
        else:
            self._edits[(row.Id, key)] = value
            self._edit_originals[(row.Id, key)] = copy.deepcopy(original)
        self._stale_errors.pop((row.Id, key), None)
        self._project_row(row)
        if self._ready and refresh:
            self._validate_edits()

    def _validate_edits(self, refresh=True):
        self._errors = validate_sheet_edits(list(self._baseline.values()), self._payload_edits(),
                                           self._snapshot['has_collections'],
                                           self._edit_keys['number'], self._edit_keys['name'])
        self._errors.update(self._stale_errors)
        keys = set([self._edit_keys['number'], self._edit_keys['name'], self._edit_keys['title_block']])
        keys.update(self._selected_columns)
        keys.update(key for sid, key in self._edits)
        keys.update(key for sid, key in self._errors)
        for row in self._rows:
            for key in keys:
                error = self._errors.get((row.Id, key), '')
                row.CellState[key] = 'error' if error else 'staged' if (row.Id, key) in self._edits else ''
                tip = error
                if not tip and key in (self._edit_keys['number'], self._edit_keys['name']):
                    tip = hidden_character_tip(row.Values[key] if row.Values.ContainsKey(key) else '')
                if key == self._edit_keys['title_block'] and (row.Id, key) in self._edits:
                    count = len(row.data.get('title_blocks', []))
                    tip = 'No title blocks: Apply will report a note.' if count == 0 else (
                        'All {0} title block instances will change.'.format(count) if count > 1 else 'Title block change staged.')
                row.CellTips[key] = tip
        if refresh:
            for name in self._built_grids:
                getattr(self, name).Items.Refresh()
        self._update_status()

    def _show_report(self, report):
        report = report or {}
        self.UI_result_strip.Visibility = Visibility.Visible if report.get('summary') or report.get('details') else Visibility.Collapsed
        self.UI_result_summary.Text = report.get('summary', '')
        self.UI_result_details.Text = u'\n'.join(unicode(v) for v in report.get('details', []))
        self.UI_result_expander.Visibility = Visibility.Visible if report.get('details') else Visibility.Collapsed

    def _load_parameters(self, keys):
        missing = [k for k in keys if k not in self._snapshot.get('loaded_parameters', [])]
        if not missing:
            return
        if self._parameter_loader is None:
            raise RuntimeError('Parameter loader is unavailable; Refresh the model and retry.')
        loaded = self._parameter_loader(missing)
        snap_rows = dict((r['id'], r) for r in self._snapshot.get('rows', []))
        for sid, values in loaded.items():
            row = self._row_by_id.get(sid)
            snap_r = snap_rows.get(sid)
            if snap_r:
                snap_r.setdefault('params', {}).update(values)
            if row:
                for key, value in values.items():
                    self._baseline[sid]['params'][key] = value
                    row.data['params'][key] = value
                self._project_row(row)
        self._snapshot.setdefault('loaded_parameters', []).extend(missing)

    def _group_value(self, row):
        return row.data['params'].get(self._group_key, row.data.get(self._group_key, '')) or u'(None)'

    def _build_filters(self):
        self._ready = False
        for row in self._rows:
            row.SheetGroup = self._group_value(row)
            row.data['params']['SheetGroup'] = row.SheetGroup
        for grid in (self.UI_sheets_grid, self.UI_placeholders_grid):
            for col in grid.Columns:
                if isinstance(col, DataGridTextColumn) and col.Binding.Path.Path == 'SheetGroup':
                    col.Header = readonly_header(dict(self._group_options)[self._group_key])
        counts = {'sets': dict((name, sum(r.Id in ids for r in self._sheets)) for name, ids in self._snapshot['sets'].items()),
                  'group': {}, 'revision': {}, 'title_block': {},
                  'checks': {'hidden': sum(r.HasHidden for r in self._sheets)}}
        for row in self._sheets:
            for group, value in (('group', self._group_value(row)),
                                  ('revision', row.CurrentRev or u'(None)'), ('title_block', row.TitleBlock)):
                counts[group][value] = counts[group].get(value, 0) + 1
        for group, values in counts.items():
            for prefix in ('UI_filter_', 'UI_export_filter_'):
                if prefix == 'UI_export_filter_' and self.UI_source_views.IsChecked:
                    continue
                panel = getattr(self, prefix + group)
                panel.Children.Clear()
                # Prune removed sets / values on refresh instead of trapping users in an empty filter.
                self._filters[group] = [v for v in self._filters[group] if v in values]
                if not values:
                    text = TextBlock()
                    text.Text = 'None available'
                    text.SetResourceReference(TextBlock.ForegroundProperty, 'TextMuted')
                    panel.Children.Add(text)
                for value in sorted(values, key=natural_sort_key):
                    dock = DockPanel()
                    dock.Margin = Thickness(0, 0, 0, 8)
                    count = TextBlock()
                    count.Text = str(values[value])
                    count.SetResourceReference(TextBlock.ForegroundProperty, 'TextMuted')
                    DockPanel.SetDock(count, Dock.Right)
                    dock.Children.Add(count)
                    box = CheckBox()
                    box.Content = content_text('Hidden characters ({0})'.format(values[value]) if group == 'checks' else value)
                    box.ToolTip = value
                    box.Tag = (group, value)
                    box.IsChecked = value in self._filters[group]
                    box.Click += self.UIe_filter_clicked
                    dock.Children.Add(box)
                    panel.Children.Add(dock)
        self._ready = True

    def _ensure_tab(self, refresh=True):
        index = self.UI_tabs.SelectedIndex
        if index == 3:
            if self.UI_source_views.IsChecked and self._export_views is None:
                self.UIe_export_source(None, None)
            self._rebuild_export()
            return
        if index not in (1, 2):
            return
        name = GRID_NAMES[index]
        if name in self._built_grids:
            return
        self._built_grids.add(name)
        if index == 1:
            self._build_placeholder_grid()
            self._apply_columns(('UI_placeholders_grid',))
        elif index == 2:
            revisions = ObservableCollection[RevisionRow]()
            for data in self._snapshot.get('revisions', []):
                revisions.Add(RevisionRow(data))
            self.UI_revisions_grid.ItemsSource = revisions
            self.UI_revisions_grid_empty.Visibility = Visibility.Collapsed if revisions.Count else Visibility.Visible

            self.UI_revision_choice.Items.Clear()
            from System.Windows.Controls import ComboBoxItem
            for rev in self._snapshot.get('revisions', []):
                item = ComboBoxItem()
                item.Content = rev['number']
                item.Tag = rev['id']
                item.ToolTip = u'Seq {0} · {1} · {2}'.format(rev['sequence'], rev['number'], rev['description'])
                self.UI_revision_choice.Items.Add(item)
            if self.UI_revision_choice.Items.Count > 0:
                self.UI_revision_choice.SelectedIndex = self.UI_revision_choice.Items.Count - 1

            self._build_matrix()
        self._assign_sort_keys()
        if refresh:
            self._refresh_rows()
            self._restore_layout(names=(name,))

    def _build_placeholder_grid(self):
        grid = self.UI_placeholders_grid
        col = DataGridTemplateColumn()
        col.Width = DataGridLength(42)
        col.CanUserSort = False
        root = FrameworkElementFactory(CheckBox)
        binding = Binding('IsSelected')
        binding.Mode = BindingMode.TwoWay
        root.SetBinding(ToggleButton.IsCheckedProperty, binding)
        root.SetValue(CheckBox.HorizontalAlignmentProperty, HorizontalAlignment.Center)
        root.SetValue(CheckBox.VerticalAlignmentProperty, VerticalAlignment.Center)
        # Routed Click is attached once to the grid; avoid FEF delegate overloads.
        template = DataTemplate()
        template.VisualTree = root
        col.CellTemplate = template
        grid.Columns.Add(col)
        grid.AddHandler(ButtonBase.ClickEvent, RoutedEventHandler(self.UIe_row_check_clicked))
        for header, path, width, style in (('⚠', 'Warning', 28, 'WarningCell'),
                ('Number', 'Number', 120, 'NumberCell'), ('Name', 'Name', 260, 'NameCell'),
                ('Sheet Group', 'SheetGroup', 230, 'CellText'), ('State', 'State', 140, 'CellText')):
            col = DataGridTextColumn()
            col.Header = dict(self._group_options)[self._group_key] if path == 'SheetGroup' else header
            col.Binding = Binding(path)
            col.Width = DataGridLength(width)
            col.MinWidth = 140 if path == 'Name' else 24
            col.ElementStyle = self.Resources[style]
            col.IsReadOnly = True
            if path in ('Number', 'Name'):
                col.CellStyle = self._cell_style(self._edit_keys[path.lower()])
            grid.Columns.Add(col)

    def _apply_columns(self, names=('UI_sheets_grid', 'UI_placeholders_grid')):
        for grid_name in names:
            if grid_name not in self._built_grids:
                continue
            grid = getattr(self, grid_name)
            for col in self._extra_columns.get(grid_name, []):
                self._column_fields.pop(col, None)
                grid.Columns.Remove(col)
            cols = []
            for key in self._selected_columns:
                spec = self._by_key[key]
                writable = spec.get('writable', not spec.get('readonly')) and grid_name == 'UI_sheets_grid'
                if writable:
                    col = self._editor_column(spec['label'], key, key, 150, spec.get('is_yesno', False))
                else:
                    col = DataGridTextColumn()
                    col.Header = readonly_header(spec['label'])
                    col.Binding = Binding('Params[{0}]'.format(key))
                    col.Binding.Mode = BindingMode.OneWay
                    col.SortMemberPath = key
                    col.Width = DataGridLength(150)
                    col.IsReadOnly = True
                    col.ElementStyle = self.Resources['CellText']
                after_name = next(i+1 for i, c in enumerate(grid.Columns)
                                  if c.SortMemberPath == 'Name' or
                                  (isinstance(c, DataGridTextColumn) and c.Binding.Path.Path == 'Name'))
                grid.Columns.Insert(after_name+len(cols), col)
                cols.append(col)
            self._extra_columns[grid_name] = cols

    def _build_matrix(self):
        grid = self.UI_rev_matrix_grid
        grid.Sorting += self.UIe_grid_sorting
        grid.PreviewMouseLeftButtonUp += self.UIe_matrix_cell_click

        col_tick = DataGridTemplateColumn()
        col_tick.Width = DataGridLength(34)
        col_tick.CanUserSort = False
        root_tick = FrameworkElementFactory(CheckBox)
        binding_tick = Binding('IsSelected')
        binding_tick.Mode = BindingMode.TwoWay
        root_tick.SetBinding(ToggleButton.IsCheckedProperty, binding_tick)
        root_tick.SetValue(CheckBox.HorizontalAlignmentProperty, HorizontalAlignment.Center)
        root_tick.SetValue(CheckBox.VerticalAlignmentProperty, VerticalAlignment.Center)
        tmpl_tick = DataTemplate()
        tmpl_tick.VisualTree = root_tick
        col_tick.CellTemplate = tmpl_tick
        grid.Columns.Insert(0, col_tick)
        grid.AddHandler(ButtonBase.ClickEvent, RoutedEventHandler(self.UIe_row_check_clicked))

        if not self._base_matrix:
            from bainona.revisions_engine import build_matrix
            rows_data = [{'id': r.Id, 'number': r.Number, 'name': r.Name,
                          'cloud_revision_ids': r.data.get('cloud_revisions', []),
                          'additional_revision_ids': r.data.get('additional_revisions', [])}
                         for r in self._sheets]
            matrix_res = build_matrix(rows_data, self._snapshot.get('revisions', []))
            self._base_matrix = matrix_res['matrix']

        revisions = self._snapshot.get('revisions', [])
        for r in self._sheets:
            r.build_matrix_cells(revisions, self._base_matrix, self._matrix_edits, self._revisions_by_id)

        for rev in revisions:
            rid = rev['id']
            key = str(rid)
            col = DataGridTemplateColumn()
            col.Header = content_text(rev['number'])
            col.Header.ToolTip = u'Seq {0} · {1} · {2} · {3}'.format(
                rev['sequence'], rev['number'], rev['date'], rev['description'])
            col.Width = DataGridLength(65)
            col.IsReadOnly = True
            col.CanUserSort = False
            # DataGridColumn has no Tag (not a FrameworkElement) -- crashed live.
            self._matrix_rev_columns[col] = rid
            col.CellStyle = self._cell_style('rev_' + key)

            root = FrameworkElementFactory(TextBlock)
            root.SetBinding(TextBlock.TextProperty, Binding('RevText[{0}]'.format(key)))
            root.SetValue(TextBlock.HorizontalAlignmentProperty, HorizontalAlignment.Center)
            root.SetValue(TextBlock.VerticalAlignmentProperty, VerticalAlignment.Center)
            root.SetValue(TextBlock.FontSizeProperty, 13.0)
            root.SetBinding(TextBlock.ToolTipProperty, Binding('RevTip[{0}]'.format(key)))

            template = DataTemplate()
            template.VisualTree = root
            col.CellTemplate = template

            grid.Columns.Insert(grid.Columns.Count - 1, col)

    def _assign_sort_keys(self):
        for name in GRID_NAMES:
            for col in getattr(self, name).Columns:
                if isinstance(col, DataGridTextColumn) and not col.SortMemberPath:
                    col.SortMemberPath = col.Binding.Path.Path

    def _value(self, row, key):
        return row.data['params'].get(key, getattr(row, key, ''))

    def _refresh_rows(self):
        if self._ready and not self._commit_active():
            return
        shown = [c.SortMemberPath for c in self.UI_sheets_grid.Columns if c.SortMemberPath]
        visible = [r for r in self._sheets if search_matches(r.data, self.UI_sheets_search.Text, shown)
                   and filter_matches(r.data, self._filters, self._snapshot['sets'], self._group_key)]
        self._visible = visible
        for name, rows in ((GRID_NAMES[0], visible), (GRID_NAMES[1], self._placeholders), (GRID_NAMES[2], visible)):
            if name not in self._built_grids:
                continue
            key = self._sort.get(name + ':key', 'Number')
            reverse = self._sort.get(name + ':direction') == 'desc'
            ordered = sorted(rows, key=lambda r: (natural_sort_key(self._value(r, key)), r.Id), reverse=reverse)
            collection = self._collections[name]
            collection.Clear()
            for row in ordered:
                collection.Add(row)
            grid = getattr(self, name)
            for col in grid.Columns:
                col.SortDirection = (ListSortDirection.Descending if reverse else ListSortDirection.Ascending) if col.SortMemberPath == key else None
            empty = getattr(self, name + '_empty')
            empty.Visibility = Visibility.Collapsed if ordered else Visibility.Visible
        self.UI_filter_count.Text = u'{0} of {1}'.format(len(visible), counted(len(self._sheets), 'sheet'))
        active = sum(len(v) for v in self._filters.values()) + bool(self.UI_sheets_search.Text.strip())
        self.UI_filters_active.Visibility = Visibility.Visible if active else Visibility.Collapsed
        self.UI_filters_active_text.Text = u'Filters active ({0}) · '.format(active)
        self.UI_export_filter_count.Text = self.UI_filter_count.Text
        self.UI_export_filters_active.Visibility = self.UI_filters_active.Visibility
        self.UI_export_filters_active_text.Text = self.UI_filters_active_text.Text
        if not self.UI_source_views.IsChecked and self.UI_export_sidebar_search.Text != self.UI_sheets_search.Text:
            self.UI_export_sidebar_search.Text = self.UI_sheets_search.Text
        self._update_status()

    def _ticked_placeholders(self):
        return [row for row in (self._placeholders or []) if row is not None and getattr(row, 'Id', None) in self._ticked_ids]

    def _update_status(self):
        # Each tab counts its own rows: sheets and placeholders share one tick set
        # ("0 placeholders · 2 ticked" was seen live).
        ticked = len([r for r in (self._sheets or []) if r is not None and getattr(r, 'Id', None) in self._ticked_ids])
        self.UI_ticked.Text = '{0} ticked'.format(ticked)
        ticked_pl = len(self._ticked_placeholders())
        self.UI_placeholder_status.Text = u'{0} · {1} ticked'.format(counted(len(self._placeholders), 'placeholder'), ticked_pl)
        self.UI_status.Text = u'Showing {0} of {1} · {2} ticked'.format(len(self._visible), counted(len(self._sheets), 'sheet'), ticked)
        if self._edits:
            self.UI_status.Text += u' · ' + counted(len(self._edits), 'staged edit')
        if self._errors:
            self.UI_status.Text += u' · {0} invalid cells'.format(len(self._errors))

        # Placeholders tab button labels & states
        if hasattr(self, 'UI_btn_duplicate_placeholder_label'):
            self.UI_btn_duplicate_placeholder_label.Text = u'Duplicate ({0})…'.format(ticked_pl) if ticked_pl else u'Duplicate…'
        if hasattr(self, 'UI_btn_delete_placeholder_label'):
            self.UI_btn_delete_placeholder_label.Text = u'Delete ({0})'.format(ticked_pl) if ticked_pl else u'Delete'
        if hasattr(self, 'UI_btn_convert_placeholders_label'):
            self.UI_btn_convert_placeholders_label.Text = u'Convert ({0})…'.format(ticked_pl) if ticked_pl else u'Convert Ticked to Sheets…'
        if hasattr(self, 'UI_btn_duplicate_placeholder'):
            self.UI_btn_duplicate_placeholder.IsEnabled = bool(ticked_pl)
            self.UI_btn_duplicate_placeholder.ToolTip = 'Tick placeholders first' if not ticked_pl else 'Acts on ticked placeholders'
        if hasattr(self, 'UI_btn_delete_placeholder'):
            self.UI_btn_delete_placeholder.IsEnabled = bool(ticked_pl)
            self.UI_btn_delete_placeholder.ToolTip = 'Tick placeholders first' if not ticked_pl else 'Acts on ticked placeholders'
        if hasattr(self, 'UI_btn_convert_placeholders'):
            self.UI_btn_convert_placeholders.IsEnabled = bool(ticked_pl)
            self.UI_btn_convert_placeholders.ToolTip = 'Tick placeholders first' if not ticked_pl else 'Acts on ticked placeholders'

        actionable = len([r for r in (self._sheets or []) if r is not None and getattr(r, 'Id', None) in self._ticked_ids])

        # Sets button on Sheets tab
        if hasattr(self, 'UI_btn_sets_label'):
            self.UI_btn_sets_label.Text = u'Sets ({0}) ▾'.format(actionable) if actionable else u'Sets ▾'

        # Revisions tab buttons
        if hasattr(self, 'UI_btn_rev_add_label'):
            self.UI_btn_rev_add_label.Text = u'Add ({0})'.format(actionable) if actionable else u'Add'
        if hasattr(self, 'UI_btn_rev_remove_label'):
            self.UI_btn_rev_remove_label.Text = u'Remove ({0})'.format(actionable) if actionable else u'Remove'
        has_rev_choice = hasattr(self, 'UI_revision_choice') and self.UI_revision_choice.SelectedIndex >= 0
        if hasattr(self, 'UI_btn_rev_add'):
            self.UI_btn_rev_add.IsEnabled = bool(actionable) and has_rev_choice
            self.UI_btn_rev_add.ToolTip = 'Tick sheets first' if not actionable else 'Add/Remove revision for ticked sheets'
        if hasattr(self, 'UI_btn_rev_remove'):
            self.UI_btn_rev_remove.IsEnabled = bool(actionable) and has_rev_choice
            self.UI_btn_rev_remove.ToolTip = 'Tick sheets first' if not actionable else 'Add/Remove revision for ticked sheets'

        # Edit actions bar (Apply / Clear)
        matrix_edits = getattr(self, '_matrix_edits', {})
        if self.UI_tabs.SelectedIndex == 2:
            self.UI_edit_actions.Visibility = Visibility.Visible if matrix_edits else Visibility.Collapsed
            self.UI_apply.IsEnabled = bool(matrix_edits)
            count = len(matrix_edits)
            if hasattr(self.UI_apply, 'Content') and hasattr(self.UI_apply.Content, 'Text'):
                self.UI_apply.Content.Text = u'Apply ({0})'.format(count) if count else u'Apply'
            if matrix_edits:
                self.UI_status.Text += u' · ' + counted(len(matrix_edits), 'staged revision edit')
        elif self.UI_tabs.SelectedIndex == 0:
            self.UI_edit_actions.Visibility = Visibility.Visible if self._edits else Visibility.Collapsed
            self.UI_apply.IsEnabled = bool(self._edits) and not self._errors
            count = len(self._edits)
            if hasattr(self.UI_apply, 'Content') and hasattr(self.UI_apply.Content, 'Text'):
                self.UI_apply.Content.Text = u'Apply ({0})'.format(count) if count else u'Apply'
        else:
            self.UI_edit_actions.Visibility = Visibility.Collapsed

        self.UI_export_pending.Visibility = Visibility.Visible if self._edits else Visibility.Collapsed
        self.UI_export_pending_text.Text = u'{0} sheet edits are not applied yet'.format(len(self._edits))
        exporting = self.UI_tabs.SelectedIndex == 3
        self.UI_export_button.Visibility = Visibility.Visible if exporting else Visibility.Collapsed
        self.UI_export_footer.Visibility = Visibility.Visible if exporting else Visibility.Collapsed
        self.UI_status.Visibility = Visibility.Collapsed if exporting else Visibility.Visible
        self.UI_delete_label.Text = 'Delete ({0})'.format(actionable) if actionable else 'Delete'
        self.UI_duplicate_label.Text = u'Duplicate ({0})…'.format(actionable) if actionable else u'Duplicate…'
        for control in (self.UI_delete, self.UI_duplicate):
            control.ToolTip = 'Apply or clear edits first' if self._edits else 'Acts on ticked sheets'
        if self._pref_error:
            self.UI_status.Text += ' · Preferences could not be saved'
            self.UI_status.ToolTip = self._pref_error
        if self._ui_error:
            self.UI_status.Text = self._ui_error
            self.UI_status.SetResourceReference(TextBlock.ForegroundProperty, 'BrandWarning')
        count = sum(r.IsSelected for r in self._visible)
        self.UI_tick_all.IsChecked = True if self._visible and count == len(self._visible) else None if count else False
        if exporting:
            self._rebuild_export()

    def UIe_filter_clicked(self, sender, e):
        group, value = sender.Tag
        selected = self._filters[group]
        if sender.IsChecked and value not in selected:
            selected.append(value)
        elif not sender.IsChecked and value in selected:
            selected.remove(value)
        self._build_filters()
        self._refresh_rows()

    def UIe_group_changed(self, sender, e):
        if self._ready and self.UI_group_by.SelectedIndex >= 0:
            if not self._commit_active():
                return
            self._group_key = self._group_options[self.UI_group_by.SelectedIndex][0]
            self._filters['group'] = []
            if self._group_key in self._by_key and self._group_key not in self._snapshot.get('loaded_parameters', []):
                self._load_parameters([self._group_key])
            self._build_filters()
            self.UI_export_group_by.SelectedIndex = self.UI_group_by.SelectedIndex
            self._refresh_rows()

    def UIe_sheets_search_changed(self, sender, e):
        if self._ready:
            self._refresh_rows()

    def UIe_clear_filters(self, sender, e):
        for group in self._filters:
            self._filters[group] = []
        self.UI_sheets_search.Text = ''
        self._build_filters()
        self._refresh_rows()

    def UIe_grid_sorting(self, sender, e):
        e.Handled = True
        if not self._commit_active():
            return
        key = e.Column.SortMemberPath
        if not key:
            return
        name = sender.Name
        self._sort[name + ':direction'] = ('desc' if self._sort.get(name + ':key') == key and self._sort.get(name + ':direction') != 'desc' else 'asc')
        self._sort[name + ':key'] = key
        self._refresh_rows()

    def UIe_row_check_clicked(self, sender, e):
        # Direct assignment avoids reliance on the order of TwoWay source updates.
        if not isinstance(sender, CheckBox):
            sender = e.OriginalSource
        if isinstance(sender, CheckBox) and isinstance(sender.DataContext, SheetRow) and sender.IsHitTestVisible:
            grid = next((g for g in self._ancestors(sender) if getattr(g, 'Name', '') in GRID_NAMES), None)
            row = sender.DataContext
            ids = [r.Id for r in self._collections[grid.Name]] if grid else [row.Id]
            chosen = tick_range(ids, self._last_tick.get(grid.Name), row.Id) if grid and Keyboard.Modifiers & ModifierKeys.Shift else [row.Id]
            for item in self._rows:
                if item.Id in chosen:
                    self._set_tick(item, bool(sender.IsChecked))
            if grid:
                self._last_tick[grid.Name] = row.Id
            self._refresh_ticks()
        self._update_status()

    def _set_tick(self, row, value):
        row.IsSelected = value
        if value:
            self._ticked_ids.add(row.Id)
        else:
            self._ticked_ids.discard(row.Id)

    def _set_sheet_ticks(self, rows, value):
        for row in rows:
            self._set_tick(row, value)
        self._refresh_ticks()

    def _refresh_ticks(self):
        if not self._commit_active():
            return
        for name in self._built_grids:
            getattr(self, name).Items.Refresh()
        self._update_status()

    def _ancestors(self, node):
        while node is not None:
            yield node
            try:
                node = VisualTreeHelper.GetParent(node)
            except Exception:
                # Inline text/content elements are not Visual instances.
                node = getattr(node, 'Parent', None)

    def UIe_select_visible(self, sender, e):
        for row in self._visible:
            self._set_tick(row, not row.IsSelected if sender.Tag == 'invert' else sender.Tag == 'all')
        self._refresh_ticks()

    def UIe_grid_key_down(self, sender, e):
        if sender == self.UI_sheets_grid and self._editing is not None:
            return  # Let editor Space/Enter/Tab behave normally.
        if sender == self.UI_sheets_grid and Keyboard.Modifiers & ModifierKeys.Control:
            if e.Key == Key.D:
                self._fill_down()
                e.Handled = True
            elif e.Key == Key.V:
                self._paste_column()
                e.Handled = True
            elif e.Key == Key.C:
                self._copy_cells()
                e.Handled = True
        elif e.Key == Key.Space and sender != self.UI_sheets_grid:
            # Sheets Space is owned by bainona.grid_ticks (typing/edit guards
            # and selection restoration); retain the other tabs' existing path.
            rows = list(sender.SelectedItems)
            if not rows:
                rows = list(set(c.Item for c in sender.SelectedCells))
            value = not all(r.Id in self._ticked_ids for r in rows)
            for row in rows:
                self._set_tick(row, value)
            self._refresh_ticks()
            e.Handled = True

    def UIe_tick_all(self, sender, e):
        # A mixed header click always selects the visible rows.
        value = sender.IsChecked is not False
        for row in self._visible:
            self._set_tick(row, value)
        self._refresh_ticks()

    def UIe_btn_columns(self, sender, e):
        if not self._commit_active():
            return
        layout = self._capture_layout()
        dialog = OA_ColumnsWindow(self._specs, self._selected_columns, self)
        show_sheet_dialog(dialog)
        if dialog.result_columns is not None:
            added = [key for key in dialog.result_columns if key not in self._selected_columns]
            self._load_parameters(dialog.result_columns)
            self._selected_columns = dialog.result_columns
            self._apply_columns()
            self._assign_sort_keys()
            self._restore_layout(layout)
            self._validate_edits(refresh=False)
            try:
                self._pref_error = save_json(preference_path('columns'), {'version': 1, 'selected': self._selected_columns})
            except EnvironmentError as ex:
                self._pref_error = str(ex)
            self._refresh_rows()
            if added:
                self.session_state['focus_column'] = added[0]
                self.Dispatcher.BeginInvoke(Action(self.UIe_restore_scroll), DispatcherPriority.Background)

    def _request_refresh(self, reason):
        self.result_action = 'refresh'
        self.result_payload = {'reason': reason, 'selected_columns': self._selected_columns}
        self.Close()

    def UIe_btn_refresh(self, sender, e):
        if not self._commit_active() or self._block_staged():
            return
        self.result_action = 'refresh'
        self.result_payload = {'reason': 'user'}
        self.Close()

    def UIe_sheets_export_excel(self, sender, e):
        if not self._commit_active():
            return
        visible_rows = [row.data for row in self._collections['UI_sheets_grid']]
        if not visible_rows:
            self._alert('No sheets match the current filters.')
            return
        from bainona.name_tokens import sanitize_filename
        model_title = self._snapshot.get('title') or self._snapshot.get('model_title') or self._snapshot.get('project_name') or 'Model'
        clean_title = sanitize_filename(model_title, replacement='_')
        today_str = time.strftime('%Y-%m-%d')
        dlg = SaveFileDialog()
        dlg.Title = 'Export Sheets to Excel'
        dlg.Filter = 'Excel Workbooks (*.xlsx)|*.xlsx|All Files (*.*)|*.*'
        dlg.FileName = u"{0} Sheets {1}.xlsx".format(clean_title, today_str)
        if dlg.ShowDialog() != DialogResult.OK:
            return
        from bainona.sheet_xlsx import build_sheet_workbook
        export_snapshot = dict(self._snapshot)
        export_snapshot['rows'] = visible_rows
        export_snapshot['model_title'] = model_title
        build_sheet_workbook(export_snapshot, list(self._selected_columns), dlg.FileName)
        from ss_dialogs import OA_ExcelSummaryWindow
        summary = u'Exported {0} to "{1}".'.format(counted(len(visible_rows), 'sheet'), os.path.basename(dlg.FileName))
        dialog = OA_ExcelSummaryWindow('Export Excel', summary, file_path=dlg.FileName, owner=self)
        show_sheet_dialog(dialog)
        if dialog.result_open:
            try:
                os.startfile(dlg.FileName)
            except Exception:
                pass

    def UIe_sheets_import_excel(self, sender, e):
        if not self._commit_active() or self._block_staged():
            return
        dlg = OpenFileDialog()
        dlg.Title = 'Import Sheets from Excel'
        dlg.Filter = 'Excel Workbooks (*.xlsx)|*.xlsx|All Files (*.*)|*.*'
        if dlg.ShowDialog() != DialogResult.OK:
            return
        from bainona.sheet_xlsx import get_sheet_workbook_keys, read_sheet_workbook
        try:
            wb_keys = get_sheet_workbook_keys(dlg.FileName)
            param_keys = [k for k in wb_keys if k in self._by_key]
            if param_keys and self._parameter_loader is not None:
                self._load_parameters(param_keys)
        except Exception:
            pass
        read_res = read_sheet_workbook(dlg.FileName, self._snapshot)
        edits = read_res.get('edits', [])
        problems = read_res.get('problems', [])
        summary_info = read_res.get('summary', {})
        if any('Cannot import into current document' in p for p in problems):
            from ss_dialogs import OA_ExcelSummaryWindow
            summary = u'Import blocked: this workbook belongs to another model ("{0}").'.format(summary_info.get('model_title', ''))
            dialog = OA_ExcelSummaryWindow('Import Blocked', summary, problems=problems, owner=self)
            show_sheet_dialog(dialog)
            return
        staged_count = 0
        for edit in edits:
            row = self._row_by_id.get(edit.get('id'))
            if row:
                self._stage_cell(row, edit['key'], edit['value'], refresh=False)
                staged_count += 1
        if staged_count > 0:
            self._validate_edits()
        from ss_dialogs import OA_ExcelSummaryWindow
        summary = u'{0} staged from "{1}".'.format(counted(staged_count, 'edit'), os.path.basename(dlg.FileName))
        dialog = OA_ExcelSummaryWindow('Import Excel', summary, problems=problems, owner=self)
        show_sheet_dialog(dialog)

    def _commit_active(self):
        # CellEditEnding stages synchronously; the delayed repaint below never
        # carries a deferred value that an immediately clicked action could miss.
        for name in self._built_grids:
            grid = getattr(self, name)
            if not grid.CommitEdit(DataGridEditingUnit.Cell, True):
                return False
            if not grid.CommitEdit(DataGridEditingUnit.Row, True):
                return False
        if getattr(self, '_export_editing', False):
            if not self.UI_export_grid.CommitEdit(DataGridEditingUnit.Cell, True):
                return False
            if not self.UI_export_grid.CommitEdit(DataGridEditingUnit.Row, True):
                return False
        return True

    def _block_staged(self):
        if self._edits or self._matrix_edits:
            self._alert('Apply or clear edits first.')
            return True
        return False

    def _dispatch(self, action, payload):
        self.result_action = action
        self.result_payload = payload
        self._closing_for_action = True
        self._close_accepted = False
        self.Close()
        if not self._close_accepted:
            self.result_action = 'close'
            self.result_payload = {}
            self._closing_for_action = False

    def _ticked_sheets(self):
        return [row for row in self._sheets if row.Id in self._ticked_ids]

    def UIe_apply(self, sender, e):
        if not self._commit_active():
            return
        if self.UI_tabs.SelectedIndex == 2:
            if not self._matrix_edits:
                return
            self._dispatch('apply_revisions', {'changes': dict(self._matrix_edits)})
            return
        self._validate_edits()
        if self._edits and not self._errors:
            self._dispatch('apply', {'edits': self._payload_edits()})

    def UIe_clear_edits(self, sender, e):
        if not self._commit_active():
            return
        if self.UI_tabs.SelectedIndex == 2:
            self._matrix_edits.clear()
            from bainona.revisions_engine import preview_current_revisions
            previews = preview_current_revisions(self._base_matrix, self._snapshot.get('revisions', []), {})
            for r in self._sheets:
                r.build_matrix_cells(self._snapshot.get('revisions', []), self._base_matrix, self._matrix_edits, self._revisions_by_id)
                prev = previews.get(r.Id)
                r.CurrentRev = prev['number'] if prev else ''
            self.UI_rev_matrix_grid.Items.Refresh()
            self._update_status()
            return
        self._edits.clear()
        self._edit_originals.clear()
        self._stale_errors.clear()
        for row in self._rows:
            self._project_row(row)
        self._validate_edits()
        self._build_filters()
        self._refresh_rows()

    def UIe_modify_names(self, sender, e):
        if not self._commit_active():
            return
        rows = self._ticked_sheets()
        if not rows:
            current = self.UI_sheets_grid.CurrentCell.Item
            rows = [current] if isinstance(current, SheetRow) and not current.data['is_placeholder'] else []
        if not rows:
            self._alert('Tick sheets or select one sheet to modify its number or name.')
            return
        self._load_parameters([spec['key'] for spec in self._specs])
        from ss_dialogs import OA_ModifyNamesWindow
        dialog = OA_ModifyNamesWindow([copy.deepcopy(row.data) for row in rows],
                                     [copy.deepcopy(row.data) for row in self._rows], self._specs,
                                     self._edit_keys, self._snapshot['has_collections'], self)
        show_sheet_dialog(dialog)
        if dialog.result_edits is not None:
            for edit in dialog.result_edits:
                row = self._row_by_id.get(edit['id'])
                if row:
                    self._stage_cell(row, edit['key'], edit['value'], refresh=False)
            self._validate_edits()

    def UIe_title_block(self, sender, e):
        if not self._commit_active():
            return
        rows = self._ticked_sheets()
        if not rows:
            self._alert('Tick sheets before choosing a title block.')
            return
        menu = ContextMenu()
        menu.Style = self.Resources['SheetContextMenu']
        menu.ItemContainerStyle = self.Resources['SheetMenuItem']
        # Popup has a separate tree; explicitly carry this window's theme.
        menu.Resources.MergedDictionaries.Add(self.Resources)
        for typ in self._snapshot.get('title_block_types', []):
            item = MenuItem()
            item.Header = content_text(typ['label'])
            item.Tag = typ['id']
            item.Click += self.UIe_title_block_choice
            menu.Items.Add(item)
        if menu.Items.Count == 0:
            self._alert('There are no loaded title block types in this project.')
            return
        menu.PlacementTarget = sender
        sender.ContextMenu = menu
        menu.IsOpen = True

    def UIe_title_block_choice(self, sender, e):
        for row in self._ticked_sheets():
            self._stage_cell(row, self._edit_keys['title_block'], sender.Tag, refresh=False)
        self._validate_edits()

    def UIe_delete(self, sender, e):
        if not self._commit_active() or self._block_staged():
            return
        rows = self._ticked_sheets()
        if not rows:
            self._alert('Tick sheets to delete.')
            return
        from ss_dialogs import OA_DeleteWindow
        dialog = OA_DeleteWindow([copy.deepcopy(row.data) for row in rows], self)
        show_sheet_dialog(dialog)
        if dialog.result_confirmed:
            self._dispatch('delete', {'ids': [row.Id for row in rows],
                                      'delete_view_ids': dialog.result_view_ids})

    def UIe_duplicate(self, sender, e):
        if not self._commit_active() or self._block_staged():
            return
        rows = self._ticked_sheets()
        if not rows:
            self._alert('Tick sheets to duplicate.')
            return
        from ss_dialogs import OA_DuplicateWindow
        dialog = OA_DuplicateWindow(self)
        show_sheet_dialog(dialog)
        if dialog.result_options is not None:
            self._dispatch('duplicate', {'ids': [row.Id for row in rows],
                                         'options': dialog.result_options})

    def UIe_new_sheets(self, sender, e):
        if not self._commit_active() or self._block_staged():
            return
        from ss_new_sheets import OA_NewSheetsWindow
        views = self._view_loader(include_schedules=False) if self._view_loader else []
        unplaced = [v for v in views if not v.get('sheet_ids')]
        dialog = OA_NewSheetsWindow(self._snapshot, unplaced, owner=self, initial_source=0)
        show_sheet_dialog(dialog)
        if dialog.result_payload:
            self._dispatch('new_sheets', dialog.result_payload)

    def UIe_btn_add_placeholder(self, sender, e):
        if not self._commit_active() or self._block_staged():
            return
        from ss_new_sheets import OA_NewSheetsWindow
        views = self._view_loader(include_schedules=False) if self._view_loader else []
        unplaced = [v for v in views if not v.get('sheet_ids')]
        dialog = OA_NewSheetsWindow(self._snapshot, unplaced, owner=self, initial_source=3)
        show_sheet_dialog(dialog)
        if dialog.result_payload:
            self._dispatch('new_sheets', dialog.result_payload)

    def UIe_btn_duplicate_placeholder(self, sender, e):
        if not self._commit_active() or self._block_staged():
            return
        rows = self._ticked_placeholders()
        if not rows:
            self._alert('Tick placeholders to duplicate.')
            return
        from ss_dialogs import OA_DuplicateWindow
        dialog = OA_DuplicateWindow(self)
        show_sheet_dialog(dialog)
        if dialog.result_options is not None:
            self._dispatch('duplicate', {'ids': [row.Id for row in rows],
                                         'options': dialog.result_options})

    def UIe_btn_delete_placeholder(self, sender, e):
        if not self._commit_active() or self._block_staged():
            return
        rows = self._ticked_placeholders()
        if not rows:
            self._alert('Tick placeholders to delete.')
            return
        from ss_dialogs import OA_DeleteWindow
        dialog = OA_DeleteWindow([copy.deepcopy(row.data) for row in rows], self)
        show_sheet_dialog(dialog)
        if dialog.result_confirmed:
            self._dispatch('delete', {'ids': [row.Id for row in rows],
                                      'delete_view_ids': dialog.result_view_ids})

    def UIe_btn_convert_placeholders(self, sender, e):
        if not self._commit_active() or self._block_staged():
            return
        rows = self._ticked_placeholders()
        if not rows:
            self._alert('Tick placeholders to convert.')
            return
        from ss_new_sheets import OA_ConvertPlaceholdersWindow
        dialog = OA_ConvertPlaceholdersWindow(
            rows,
            self._snapshot.get('rows', []),
            self._snapshot.get('title_block_types', []),
            owner=self
        )
        show_sheet_dialog(dialog)
        if dialog.result_payload:
            self._dispatch('convert_placeholders', dialog.result_payload)

    def UIe_btn_new_revision(self, sender, e):
        if not self._commit_active() or self._block_staged():
            return
        from ss_revisions import OA_NewRevisionWindow
        dialog = OA_NewRevisionWindow(owner=self)
        show_sheet_dialog(dialog)
        if dialog.result_data:
            self._dispatch('new_revision', dialog.result_data)

    def UIe_btn_remove_clouds(self, sender, e):
        if not self._commit_active() or self._block_staged():
            return
        from ss_dialogs import OA_RemoveCloudsWindow
        from ss_window import show_sheet_dialog
        clouds = self._cloud_loader() if self._cloud_loader else self._snapshot.get('clouds', [])
        revisions = self._snapshot.get('revisions', [])
        sheets = [r.data for r in self._sheets]
        dialog = OA_RemoveCloudsWindow(revisions, clouds, sheets, owner=self)
        show_sheet_dialog(dialog)
        if dialog.result_payload:
            self._dispatch('remove_clouds', dialog.result_payload)

    def UIe_btn_rev_add(self, sender, e):
        if self.UI_revision_choice.SelectedIndex < 0:
            return
        item = self.UI_revision_choice.SelectedItem
        rid = item.Tag if hasattr(item, 'Tag') else None
        if rid is None:
            return
        from ss_revisions import apply_batch_revision_toggle
        from bainona.revisions_engine import preview_current_revisions
        ticked = [r for r in self._sheets if r.Id in self._ticked_ids]
        if not ticked:
            return
        new_edits, applied, skipped = apply_batch_revision_toggle(
            ticked, rid, 'add', self._base_matrix, self._matrix_edits, self._revisions_by_id
        )
        self._matrix_edits = new_edits
        previews = preview_current_revisions(self._base_matrix, self._snapshot.get('revisions', []), self._matrix_edits)
        for r in self._sheets:
            r.build_matrix_cells(self._snapshot.get('revisions', []), self._base_matrix, self._matrix_edits, self._revisions_by_id)
            prev = previews.get(r.Id)
            r.CurrentRev = prev['number'] if prev else ''
        self.UI_rev_matrix_grid.Items.Refresh()
        self._update_status()
        if skipped:
            self.UI_status.Text = u'Added to {0} sheets; {1} sheets skipped (cloud or issued)'.format(applied, skipped)

    def UIe_btn_rev_remove(self, sender, e):
        if self.UI_revision_choice.SelectedIndex < 0:
            return
        item = self.UI_revision_choice.SelectedItem
        rid = item.Tag if hasattr(item, 'Tag') else None
        if rid is None:
            return
        from ss_revisions import apply_batch_revision_toggle
        from bainona.revisions_engine import preview_current_revisions
        ticked = [r for r in self._sheets if r.Id in self._ticked_ids]
        if not ticked:
            return
        new_edits, applied, skipped = apply_batch_revision_toggle(
            ticked, rid, 'remove', self._base_matrix, self._matrix_edits, self._revisions_by_id
        )
        self._matrix_edits = new_edits
        previews = preview_current_revisions(self._base_matrix, self._snapshot.get('revisions', []), self._matrix_edits)
        for r in self._sheets:
            r.build_matrix_cells(self._snapshot.get('revisions', []), self._base_matrix, self._matrix_edits, self._revisions_by_id)
            prev = previews.get(r.Id)
            r.CurrentRev = prev['number'] if prev else ''
        self.UI_rev_matrix_grid.Items.Refresh()
        self._update_status()
        if skipped:
            self.UI_status.Text = u'Removed from {0} sheets; {1} sheets skipped (cloud or issued)'.format(applied, skipped)

    def UIe_matrix_cell_click(self, sender, e):
        dep = e.OriginalSource
        while dep is not None and not isinstance(dep, DataGridCell):
            # The first click often reports the cell's text Run, which is not a Visual:
            # VisualTreeHelper.GetParent throws on it, so a single click did nothing (seen live).
            try:
                dep = VisualTreeHelper.GetParent(dep)
            except Exception:
                from System.Windows import LogicalTreeHelper
                dep = LogicalTreeHelper.GetParent(dep)
        if dep is None:
            return
        cell = dep
        rid = self._matrix_rev_columns.get(cell.Column)
        if rid is None:
            return
        row = cell.DataContext
        if not isinstance(row, SheetRow):
            return

        sid = row.Id
        rev = self._revisions_by_id.get(rid)
        if not rev:
            return

        base_state = self._base_matrix.get((sid, rid), 'none')
        current_state = self._matrix_edits.get((sid, rid), base_state)

        from bainona.revisions_engine import stage_toggle, preview_current_revisions
        result = stage_toggle(current_state, rev, sheet_id=sid, revision_id=rid)
        if not result['allowed']:
            self.UI_status.Text = result['reason']
            self.UI_status.SetResourceReference(TextBlock.ForegroundProperty, 'BrandWarning')
            return

        new_state = result['state']
        if new_state == base_state:
            self._matrix_edits.pop((sid, rid), None)
        else:
            self._matrix_edits[(sid, rid)] = new_state

        previews = preview_current_revisions(self._base_matrix, self._snapshot.get('revisions', []), self._matrix_edits)
        for r in self._sheets:
            r.build_matrix_cells(self._snapshot.get('revisions', []), self._base_matrix, self._matrix_edits, self._revisions_by_id)
            prev = previews.get(r.Id)
            r.CurrentRev = prev['number'] if prev else ''

        self.UI_rev_matrix_grid.Items.Refresh()
        self._update_status()

    def UIe_btn_sets(self, sender, e):
        ticked = self._ticked_sheets()
        ticked_count = len(ticked)
        sets_list = self._snapshot.get('sets_list', [])
        has_sets = bool(sets_list)

        menu = ContextMenu()

        item_save = MenuItem()
        item_save.Header = 'Save ticked as new set…'
        item_save.IsEnabled = ticked_count > 0
        item_save.Click += self.UIe_save_set_clicked
        menu.Items.Add(item_save)

        item_add = MenuItem()
        item_add.Header = 'Add ticked to set…'
        item_add.IsEnabled = ticked_count > 0 and has_sets
        item_add.Click += self.UIe_add_to_set_clicked
        menu.Items.Add(item_add)

        item_remove = MenuItem()
        item_remove.Header = 'Remove ticked from set…'
        item_remove.IsEnabled = ticked_count > 0 and has_sets
        item_remove.Click += self.UIe_remove_from_set_clicked
        menu.Items.Add(item_remove)

        item_delete = MenuItem()
        item_delete.Header = 'Delete set…'
        item_delete.IsEnabled = has_sets
        item_delete.Click += self.UIe_delete_set_clicked
        menu.Items.Add(item_delete)

        menu.PlacementTarget = self.UI_btn_sets
        menu.IsOpen = True

    def UIe_save_set_clicked(self, sender, e):
        if not self._commit_active() or self._block_staged():
            return
        ticked = self._ticked_sheets()
        if not ticked:
            return
        from ss_sets import OA_SaveNewSetWindow
        existing = [s['name'] for s in self._snapshot.get('sets_list', [])]
        dialog = OA_SaveNewSetWindow(len(ticked), existing_names=existing, owner=self)
        show_sheet_dialog(dialog)
        if dialog.result_name:
            self._dispatch('save_set', {
                'name': dialog.result_name,
                'view_ids': [r.Id for r in ticked],
                'overwrite': dialog.result_overwrite
            })

    def UIe_add_to_set_clicked(self, sender, e):
        if not self._commit_active() or self._block_staged():
            return
        ticked = self._ticked_sheets()
        if not ticked:
            return
        from ss_sets import OA_PickSetWindow
        dialog = OA_PickSetWindow(self._snapshot.get('sets_list', []), mode='add', ticked_count=len(ticked), owner=self)
        show_sheet_dialog(dialog)
        if dialog.result_set:
            from bainona.sheet_sets import add_members
            target = dialog.result_set
            merged = add_members((target.get('member_ids') or target.get('views') or []), [r.Id for r in ticked])
            self._dispatch('save_set', {
                'name': target['name'],
                'view_ids': merged,
                'overwrite': True
            })

    def UIe_remove_from_set_clicked(self, sender, e):
        if not self._commit_active() or self._block_staged():
            return
        ticked = self._ticked_sheets()
        if not ticked:
            return
        from ss_sets import OA_PickSetWindow
        dialog = OA_PickSetWindow(self._snapshot.get('sets_list', []), mode='remove', ticked_count=len(ticked), owner=self)
        show_sheet_dialog(dialog)
        if dialog.result_set:
            from bainona.sheet_sets import remove_members
            target = dialog.result_set
            rem = remove_members((target.get('member_ids') or target.get('views') or []), [r.Id for r in ticked])
            self._dispatch('save_set', {
                'name': target['name'],
                'view_ids': rem,
                'overwrite': True
            })

    def UIe_delete_set_clicked(self, sender, e):
        if not self._commit_active() or self._block_staged():
            return
        from ss_sets import OA_PickSetWindow
        dialog = OA_PickSetWindow(self._snapshot.get('sets_list', []), mode='delete', owner=self)
        show_sheet_dialog(dialog)
        if dialog.result_set:
            target = dialog.result_set
            self._dispatch('delete_set', {
                'name': target['name'],
                'set_id': target.get('id')
            })

    def UIe_beginning_edit(self, sender, e):
        key = self._column_fields.get(e.Column)
        row = e.Row.Item
        if not key or key in row.data.get('readonly_parameters', []):
            e.Cancel = True
            return
        if key not in (self._edit_keys['number'], self._edit_keys['name']) and key not in row.data['params']:
            e.Cancel = True
            return
        self._editing = (row.Id, key)

    def _find_editor(self, root):
        if isinstance(root, (TextBox, ComboBox)):
            return root
        return next((v for v in self._descendants(root) if isinstance(v, (TextBox, ComboBox))), None)

    def UIe_grid_text_input(self, sender, e):
        # DataGridTemplateColumn (unlike DataGridTextColumn) never starts an
        # edit on typing, so "type to edit" needs this. Passing e makes the
        # typed character reach UIe_preparing_edit via EditingEventArgs.Text.
        if self._editing is not None or not e.Text or e.Text in u'\r\n\t\x1b':
            return
        cell = sender.CurrentCell
        if cell.Column is None or cell.Column not in self._column_fields:
            return
        if sender.BeginEdit(e):
            e.Handled = True

    def UIe_preparing_edit(self, sender, e):
        editor = self._find_editor(e.EditingElement)
        if editor is None:
            e.EditingElement.ApplyTemplate()
            editor = self._find_editor(e.EditingElement)
        if editor is not None:
            if isinstance(editor, ComboBox) and self._editing:
                sid, key = self._editing
                current = unicode(self._row_by_id[sid].Values[key])
                choices = ['', 'Yes', 'No']
                # Revit's display text can be 0/1 or localized. Preserve it on
                # an untouched editor rather than turning SelectedItem=None
                # into an accidental clear.
                if current not in choices:
                    choices.append(current)
                editor.ItemsSource = Array[String](choices)
                editor.SelectedItem = current
            editor.Focus()
            if isinstance(editor, TextBox):
                # A template column does not forward the first typed character
                # to its nested editor automatically as a text column does.
                typed = getattr(e.EditingEventArgs, 'Text', '')
                if typed:
                    editor.Text = typed
                    editor.CaretIndex = len(editor.Text)
                else:
                    editor.SelectAll()

    def UIe_cell_edit_ending(self, sender, e):
        key = self._column_fields.get(e.Column)
        row = e.Row.Item
        editor = self._find_editor(e.EditingElement)
        if e.EditAction == DataGridEditAction.Commit and key and editor is None:
            e.Cancel = True
            raise RuntimeError('The cell editor is unavailable. The edit was not committed.')
        self._editing = None
        if e.EditAction == DataGridEditAction.Commit and key and editor is not None:
            value = (editor.SelectedItem if editor.SelectedItem is not None else row.Values[key]) \
                    if isinstance(editor, ComboBox) else editor.Text
            self._stage_cell(row, key, value, refresh=False)
            self._validate_edits(refresh=False)
        if not self._refresh_queued:
            self._refresh_queued = True
            self.Dispatcher.BeginInvoke(Action(self.UIe_edit_repaint), DispatcherPriority.Background)

    def UIe_edit_repaint(self):
        self._refresh_queued = False
        if self._editing is None and self.IsVisible:
            for name in self._built_grids:
                getattr(self, name).Items.Refresh()
            self._update_status()

    def UIe_cell_right_click(self, sender, e):
        if not self._commit_active():
            e.Handled = True
            return
        cell = next((v for v in self._ancestors(e.OriginalSource) if isinstance(v, DataGridCell)), None)
        if cell is not None:
            info = DataGridCellInfo(cell.DataContext, cell.Column)
            if not sender.SelectedCells.Contains(info):
                sender.SelectedCells.Clear()
                sender.SelectedCells.Add(info)
            sender.CurrentCell = info

    def _selected_column_cells(self, editable=False):
        grid = self.UI_sheets_grid
        cells = list(grid.SelectedCells)
        if not cells and isinstance(grid.CurrentCell.Item, SheetRow):
            cells = [grid.CurrentCell]
        if not cells or len(set(c.Column for c in cells)) != 1:
            self._alert('Select cells in one column.')
            return [], None
        column = cells[0].Column
        key = self._column_fields.get(column)
        if editable and not key:
            self._alert('This column is read-only.')
            return [], None
        order = dict((row.Id, index) for index, row in enumerate(self._collections['UI_sheets_grid']))
        cells.sort(key=lambda c: order.get(c.Item.Id, len(order)))
        if editable and any(key in c.Item.data.get('readonly_parameters', []) for c in cells):
            self._alert('A selected parameter is read-only on this sheet.')
            return [], None
        if editable and any(not c.Item.Values.ContainsKey(key) for c in cells):
            self._alert('A selected parameter is unavailable on this sheet.')
            return [], None
        return cells, key

    def _fill_down(self):
        if not self._commit_active():
            return
        cells, key = self._selected_column_cells(editable=True)
        if len(cells) < 2:
            if cells:
                self._alert('Select at least two cells in one editable column to fill down.')
            return
        value = cells[0].Item.Values[key]
        for cell in cells[1:]:
            self._stage_cell(cell.Item, key, value, refresh=False)
        self._validate_edits()

    def _copy_cells(self):
        if not self._commit_active():
            return
        cells, key = self._selected_column_cells()
        if not cells:
            return
        values = []
        for cell in cells:
            if key:
                values.append(unicode(cell.Item.Values[key]))
            else:
                values.append(unicode(self._value(cell.Item, cell.Column.SortMemberPath)))
        # Quote embedded line breaks/tabs for round-tripping a single Excel column.
        encoded = [u'"' + value.replace('"', '""') + u'"' if any(c in value for c in '\r\n\t"')
                   else value for value in values]
        # Excel includes a record terminator. Without it a final empty selected
        # cell is indistinguishable from the preceding row's terminal newline.
        Clipboard.SetText(u'\r\n'.join(encoded) + u'\r\n')

    def _paste_column(self):
        if not self._commit_active():
            return
        cells, key = self._selected_column_cells(editable=True)
        if not cells:
            return
        if not Clipboard.ContainsText():
            self._alert('The clipboard has no text to paste.')
            return
        try:
            values = clipboard_column_values(Clipboard.GetText())
        except ValueError as ex:
            self._alert(unicode(ex))
            return
        ordered = list(self._collections['UI_sheets_grid'])
        start = ordered.index(cells[0].Item)
        if start+len(values) > len(ordered):
            self._alert('The clipboard contains more values than the remaining visible rows. Nothing was pasted.')
            return
        targets = ordered[start:start+len(values)]
        if any(key in row.data.get('readonly_parameters', []) or
               (key not in (self._edit_keys['number'], self._edit_keys['name']) and key not in row.data['params'])
               for row in targets):
            self._alert('A target parameter is unavailable or read-only. Nothing was pasted.')
            return
        for row, value in zip(targets, values):
            self._stage_cell(row, key, value, refresh=False)
        self._validate_edits()

    def UIe_cell_command(self, sender, e):
        command = sender.Tag
        if command == 'fill':
            self._fill_down()
        elif command == 'paste':
            self._paste_column()
        elif command == 'copy':
            self._copy_cells()
        elif command == 'clear' and self._commit_active():
            cells, key = self._selected_column_cells(editable=True)
            for cell in cells:
                self._stage_cell(cell.Item, key, '', refresh=False)
            self._validate_edits()

    def UIe_dismiss_result(self, sender, e):
        self.UI_result_strip.Visibility = Visibility.Collapsed

    def UIe_btn_close(self, sender, e):
        self.Close()

    def UIe_key_down(self, sender, e):
        if e.Key == Key.Escape:
            if getattr(self, '_export_editing', False):
                self.UI_export_grid.CancelEdit(DataGridEditingUnit.Cell)
                self.UI_export_grid.CancelEdit(DataGridEditingUnit.Row)
                self._export_editing = False
                e.Handled = True
                return
            if self._editing is not None:
                self.UI_sheets_grid.CancelEdit(DataGridEditingUnit.Cell)
                self.UI_sheets_grid.CancelEdit(DataGridEditingUnit.Row)
                self._editing = None
                e.Handled = True
                return
            self.Close()
            e.Handled = True
        elif e.Key == Key.F and (Keyboard.Modifiers & ModifierKeys.Control):
            if self.UI_tabs.SelectedIndex == 3:
                control = self.UI_export_sidebar_search
            else:
                self.UI_tabs.SelectedIndex = 0
                control = self.UI_sheets_search
            control.Focus()
            control.SelectAll()
            e.Handled = True

    def _column_key(self, col):
        return col.SortMemberPath or 'header:' + unicode(col.Header)

    def _capture_layout(self):
        layouts = dict(self.session_state['columns'])
        for name in self._built_grids:
            layouts[name] = dict((self._column_key(c), {
                'order': c.DisplayIndex,
                'width': c.ActualWidth if c.ActualWidth >= 24 else c.Width.Value if c.Width.IsAbsolute else 150})
                for c in getattr(self, name).Columns)
        return layouts

    def _restore_layout(self, layouts=None, names=GRID_NAMES):
        layouts = self.session_state['columns'] if layouts is None else layouts
        for name in names:
            grid = getattr(self, name)
            saved = layouts.get(name, {})
            for col in sorted(list(grid.Columns), key=lambda c: saved.get(self._column_key(c), {}).get('order', c.DisplayIndex)):
                item = saved.get(self._column_key(col))
                if item:
                    col.Width = DataGridLength(item['width'])
                    col.DisplayIndex = min(int(item['order']), grid.Columns.Count-1)
            # New definitions have no saved order. Insert them immediately after Name,
            # even when existing columns have a persisted custom order.
            name_col = next((c for c in grid.Columns if c.SortMemberPath == 'Name'), None)
            if name_col:
                added = [c for c in self._extra_columns.get(name, []) if self._column_key(c) not in saved]
                for offset, col in enumerate(added):
                    col.DisplayIndex = min(name_col.DisplayIndex+1+offset, grid.Columns.Count-1)

    def _restore_geometry(self):
        g = self.session_state['geometry']
        area = SystemParameters.WorkArea
        bounds = (area.Left, area.Top, area.Right, area.Bottom)
        if self._owner_handle:
            handle = self._owner_handle if isinstance(self._owner_handle, IntPtr) else IntPtr(self._owner_handle)
            WindowInteropHelper(self).Owner = handle
            screen = Screen.FromHandle(handle)
            # HwndSource supplies the target window's monitor-specific DPI transform.
            source = HwndSource.FromHwnd(handle)
            matrix = source.CompositionTarget.TransformFromDevice if source and source.CompositionTarget else None
            if matrix:
                sx, sy = matrix.M11, matrix.M22
            else:
                # Revit's main HWND can be native rather than an HwndSource.
                graphics = Graphics.FromHwnd(handle)
                try:
                    sx, sy = 96.0/graphics.DpiX, 96.0/graphics.DpiY
                finally:
                    graphics.Dispose()
            a = screen.WorkingArea
            bounds = (a.Left*sx, a.Top*sy, a.Right*sx, a.Bottom*sy)
        fitted = fit_geometry(g, bounds, self.session_state['positioned'])
        self.MinWidth = min(self.MinWidth, fitted['width'])
        self.MinHeight = min(self.MinHeight, fitted['height'])
        self.Width, self.Height = fitted['width'], fitted['height']
        self.WindowStartupLocation = WindowStartupLocation.Manual
        self.Left, self.Top = fitted['left'], fitted['top']

    def _descendants(self, node):
        for index in range(VisualTreeHelper.GetChildrenCount(node)):
            child = VisualTreeHelper.GetChild(node, index)
            yield child
            for nested in self._descendants(child):
                yield nested

    def _scroll_viewer(self, grid):
        return next((v for v in self._descendants(grid) if isinstance(v, ScrollViewer)), None)

    def UIe_loaded(self, sender, e):
        # Restore before the first interactive frame, after containers exist.
        self.Dispatcher.BeginInvoke(Action(self.UIe_restore_scroll), DispatcherPriority.Background)

    def UIe_tab_changed(self, sender, e):
        if self._ready and e.Source == self.UI_tabs:
            if not self._commit_active():
                self._ready = False
                self.UI_tabs.SelectedIndex = self._active_tab
                self._ready = True
                return
            if self._active_tab == 2 and self._matrix_edits:
                from ss_dialogs import OA_DiscardWindow
                dialog = OA_DiscardWindow(len(self._matrix_edits), self)
                show_sheet_dialog(dialog)
                if not dialog.result_confirmed:
                    self._ready = False
                    self.UI_tabs.SelectedIndex = 2
                    self._ready = True
                    return
                self._matrix_edits.clear()
                for r in self._sheets:
                    r.build_matrix_cells(self._snapshot.get('revisions', []), self._base_matrix, self._matrix_edits, self._revisions_by_id)
                self.UI_rev_matrix_grid.Items.Refresh()
            self._active_tab = self.UI_tabs.SelectedIndex
            self._ensure_tab()
            self._update_status()
            self.Dispatcher.BeginInvoke(Action(self.UIe_restore_scroll), DispatcherPriority.Background)

    def UIe_restore_scroll(self):
        index = self.UI_tabs.SelectedIndex
        names = (GRID_NAMES[index],) if index in (0, 1, 2) else ()
        for name in names:
            if name in self._restored_grids:
                continue
            grid = getattr(self, name)
            grid.UpdateLayout()
            anchor = self.session_state['anchors'].get(name)
            rows = list(self._collections[name])
            row = next((r for r in rows if r.Id == anchor), None)
            viewer = self._scroll_viewer(grid)
            if row is not None and viewer is not None:
                # Item-scrolling offset puts the anchor at the TOP, unlike ScrollIntoView.
                viewer.ScrollToVerticalOffset(rows.index(row))
            if viewer is not None:
                viewer.ScrollToHorizontalOffset(self.session_state['scroll'].get(name, 0))
                self._restored_grids.add(name)
        key = self.session_state.get('focus_column')
        if key:
            grid = self.UI_sheets_grid
            col = next((c for c in grid.Columns if c.SortMemberPath == key), None)
            if col and grid.Items.Count:
                grid.ScrollIntoView(grid.Items[0], col)
                self.session_state['focus_column'] = ''

    def UIe_closing(self, sender, e):
        self._close_accepted = False
        if not self._commit_active():
            e.Cancel = True
            return
        if (self._edits or self._matrix_edits) and not self._closing_for_action:
            from ss_dialogs import OA_DiscardWindow
            count = len(self._matrix_edits) if self._matrix_edits else len(self._edits)
            dialog = OA_DiscardWindow(count, self)
            show_sheet_dialog(dialog)
            if not dialog.result_confirmed:
                e.Cancel = True
                return
            self._edits.clear()
            self._matrix_edits.clear()
        state = self.session_state
        self._capture_export_state()
        state.update({'document_key': self._snapshot['document_key'], 'tab': self.UI_tabs.SelectedIndex,
                      'search': self.UI_sheets_search.Text, 'group_by': self._group_key,
                      'filters': self._filters, 'sort': self._sort, 'columns': self._capture_layout(),
                      'ticks': dict((str(r.Id), r.UniqueId) for r in self._rows if r.Id in self._ticked_ids),
                      'positioned': True})
        rect = self.RestoreBounds
        state['geometry'] = ({'left': rect.Left, 'top': rect.Top, 'width': rect.Width, 'height': rect.Height}
                             if self.WindowState != WindowState.Normal else
                             {'left': self.Left, 'top': self.Top, 'width': self.Width, 'height': self.Height})
        for name in self._built_grids:
            grid = getattr(self, name)
            viewer = self._scroll_viewer(grid)
            if viewer is not None:
                rows = list(self._collections[name])
                index = min(int(viewer.VerticalOffset), len(rows)-1)
                if index >= 0:
                    state['anchors'][name] = rows[index].Id
                state['scroll'][name] = viewer.HorizontalOffset
        self.session_state = normalise_state(state)
        try:
            self._pref_error = save_json(preference_path('state'), self.session_state)
        except EnvironmentError as ex:
            self._pref_error = str(ex)
        if self._pref_error:
            self._alert('Could not save Sheet Studio preferences.\n' + self._pref_error)
        self._close_accepted = True
