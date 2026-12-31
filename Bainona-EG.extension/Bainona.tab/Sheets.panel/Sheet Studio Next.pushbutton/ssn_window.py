# -*- coding: utf-8 -*-
"""Sheet Studio -- Sheets page (step 1 shell + step 2 editing and toolbar).

Modeless window. It holds detached rows only and never touches the Revit API:
every read and write is a request queued to ssn_handler (one ExternalEvent).
Results arrive through receive() on the Dispatcher.

Editing only STAGES values here (self._staged); nothing reaches the model until
Preview changes -> Apply sends one ('apply', ...) request.
"""
import os
from functools import wraps

from pyrevit import script  # noqa: F401 -- must precede wpf
from pyrevit.coreutils import envvars
import wpf
import clr
clr.AddReference('PresentationFramework')
# ListSortDirection lives in System.ComponentModel.TypeConverter on .NET 8
# (Revit 2025+) and in System.dll on .NET Framework (Revit 2024).
for _asm in ('System.ComponentModel.TypeConverter', 'System'):
    try:
        clr.AddReference(_asm)
    except Exception:  # noqa: BLE001 -- absent on the other runtime, by design
        pass
from System import Action, AppDomain, Object, String, TimeSpan
from System.Collections.Generic import Dictionary
from System.Collections.ObjectModel import ObservableCollection
from System.ComponentModel import ListSortDirection
from System.Windows import (Clipboard, Visibility, Thickness, RoutedEventHandler, TextTrimming, MessageBox,
                            MessageBoxButton, MessageBoxImage, MessageBoxResult,
                            HorizontalAlignment, FrameworkContentElement, LogicalTreeHelper)
from System.Windows.Controls import (CheckBox, ComboBox, TextBlock, TextBox, DockPanel, Dock,
                                    ContextMenu, MenuItem, Separator, DataGridTemplateColumn,
                                    DataGridLength, DataGridEditAction, DataGridEditingUnit,
                                    DataGridCell, DataGridCellInfo,
                                    ToolTipService)
from System.Windows.Controls.Primitives import ToggleButton, DataGridColumnHeader, PlacementMode
from System.Windows.Input import Key, Keyboard, ModifierKeys, TextCompositionEventArgs
from System.Windows.Markup import XamlReader
from System.Windows.Media import Visual, VisualTreeHelper
from System.Windows.Threading import DispatcherTimer

from bainona.wpf import OABaseWindow
from bainona.grid_ticks import enable_range_tick
from bainona.errors import report_error
from bainona.sheet_actions_logic import change_revisions
from bainona.sheet_sets import validate_set_name
from bainona.sheet_studio_logic import (search_matches, filter_matches, hidden_characters,
                                        hidden_character_tip, visible_text, natural_sort_key,
                                        load_json, save_json, counted, validate_sheet_edits,
                                        clipboard_column_text, clipboard_column_values, SHEET, PLACEHOLDER)
import ssn_session

HERE = os.path.dirname(__file__)
TOOL = 'Sheet Studio'

# Left-panel sections: (section suffix, filter group used by filter_matches).
# 'group' + group key 'collection' is how filter_matches filters Sheet Collection.
SECTIONS = (('kind', 'kind'), ('sets', 'sets'), ('collection', 'group'), ('parameter', 'parameter'), ('revision', 'revision'),
            ('title_block', 'title_block'), ('checks', 'checks'))
GROUP_KEY = 'collection'
# Fixed columns that can be hidden (Number and Name never can).
FIXED_HIDEABLE = (('TitleBlock', 'Title block'), ('Revisions', 'Revisions on sheet'),
                  ('CurrentRevision', 'Current revision'), ('RevisionDate', 'Revision date'), ('Views', 'Views'))
FIXED_KEYS = ('Number', 'Name') + tuple(key for key, unused in FIXED_HIDEABLE)
# Grid column (SortMemberPath) -> staged field. Parameter columns use their key.
COLUMN_FIELDS = {'Number': 'number', 'Name': 'name', 'TitleBlock': 'title_block', 'Revisions': 'revisions'}
FIELD_LABELS = {'number': u'Sheet number', 'name': u'Sheet name', 'title_block': u'Title block',
                'revisions': u'Revisions on sheet'}
WAIT_FOR_EDITS = u'Apply or discard edits first'
NEW_SOURCES = (('blank', u'Blank sheets…'), ('template', u'From a template sheet…'), ('levels', u'One per level…'),
               ('views', u'From views…'), ('excel', u'From an Excel list…'), None, ('placeholders', u'Placeholders…'))
XMLNS = u'xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation"'
# Parameter cell templates; {0} is the column slot (p0, p1, ...), never the raw key.
TEXT_CELL = (u'<DataTemplate ' + XMLNS + u'><Border Style="{{DynamicResource SSN_Cell}}" '
             u'Tag="{{Binding Cells[{0}].State}}" ToolTip="{{Binding Cells[{0}].Tip}}">'
             u'<TextBlock Text="{{Binding Cells[{0}].Text}}" Style="{{DynamicResource SSN_CellLabel}}"/>'
             u'</Border></DataTemplate>')
TEXT_EDIT = (u'<DataTemplate ' + XMLNS + u'><TextBox Text="{{Binding Cells[{0}].Text, Mode=OneWay}}" '
             u'Height="28" Margin="-6,-2" VerticalContentAlignment="Center"/></DataTemplate>')
YESNO_CELL = (u'<DataTemplate ' + XMLNS + u'><Border Style="{{DynamicResource SSN_Cell}}" '
              u'Tag="{{Binding Cells[{0}].State}}" ToolTip="{{Binding Cells[{0}].Tip}}">'
              u'<CheckBox Tag="{0}" IsChecked="{{Binding Cells[{0}].Flag, Mode=OneWay}}" '
              u'IsEnabled="{{Binding Cells[{0}].Enabled}}" HorizontalAlignment="Center" VerticalAlignment="Center"/>'
              u'</Border></DataTemplate>')
NO_BLOCK = u'(no title block)'
YES_WORDS = (u'yes', u'1', u'true')
NO_WORDS = (u'no', u'0', u'false')

try:
    text_type = unicode
except NameError:
    text_type = str


def columns_path():
    root = os.environ.get('APPDATA')
    if not root:
        raise EnvironmentError('APPDATA is unavailable')
    return os.path.join(root, 'Bainona', 'sheet_studio_columns.json')


def read_column_prefs():
    """Saved column choice; anything unreadable or malformed means the defaults."""
    try:
        data = load_json(columns_path(), {})
    except EnvironmentError:
        data = {}
    if not isinstance(data, dict):
        data = {}
    params = data.get('parameters')
    hidden = data.get('hidden')
    params = [text_type(k) for k in params if isinstance(k, (str, text_type))] if isinstance(params, list) else []
    fixed = dict(FIXED_HIDEABLE)
    hidden = ([text_type(k) for k in hidden if isinstance(k, (str, text_type)) and k in fixed]
              if isinstance(hidden, list) else [])
    chosen = data.get('filter_by')
    return params, hidden, text_type(chosen) if isinstance(chosen, (str, text_type)) else None


def _ui_guard(label):
    """Event handlers never raise into WPF: report, show in the footer, carry on."""
    def wrap(method):
        @wraps(method)
        def guarded(self, *args):
            try:
                return method(self, *args)
            except Exception as ex:
                report_error(label, ex, self.handler.output if getattr(self, 'handler', None) else None, TOOL)
                try:
                    self._set_message(u'{0} failed: {1}'.format(label, ex))
                except Exception:
                    pass  # The footer itself is unavailable; the error is already reported.
        return guarded
    return wrap


class CellView(object):
    """One parameter cell as shown: text, state ('' | staged | blocked | readonly), tooltip."""

    def __init__(self, text, state, tip, flag=False):
        self.Text = text
        self.State = state
        self.Tip = tip or None
        self.Flag = flag
        self.Enabled = state != 'readonly'


class SheetRow(object):
    """Detached row. Plain Python object; bindings are refreshed via Items.Refresh().

    Display attributes (Number, NumberState, ...) are filled by the window's
    _paint_row from the Revit values plus any staged edit."""

    def __init__(self, data, ticked=False):
        self.data = data
        self.Id = data['id']
        self.IsSelected = ticked
        self.IsPlaceholder = bool(data.get('is_placeholder'))
        self.Number = self.Name = self.TitleBlock = self.Revisions = u''
        self.NumberState = self.NameState = self.TitleBlockState = self.RevisionsState = u''
        self.NumberTip = self.NameTip = self.TitleBlockTip = self.RevisionsTip = None
        self.HasHidden = False
        self.CurrentRevision = data.get('current_revision', u'')
        self.RevisionDate = data.get('revision_date', u'')
        self.Views = u'—' if self.IsPlaceholder else text_type(data.get('views', 0))
        self.Cells = Dictionary[String, Object]()
        # Revisions page (ssn_revisions): one cell per revision ('r<id>') and the current revision after staging.
        self.RevCells = Dictionary[String, Object]()
        self.RevCurrent, self.RevCurrentState, self.RevCurrentTip = self.CurrentRevision, u'', None

    def sort_value(self, key):
        if key == 'Number':
            return self.data.get('number', u'')
        if key == 'Name':
            return self.data.get('name', u'')
        if key in FIXED_KEYS:
            return getattr(self, key)
        return self.data.get('params', {}).get(key, u'')


class SheetStudioWindow(OABaseWindow):
    def __init__(self, handler, generation):
        self._ready = False
        self.closed = False
        self.generation = generation
        self.handler = handler  # Roots the handler and its ExternalEvent with the window.
        self._busy = self._pending = False
        self._unresolved = False
        self._loaded_once = False
        self._allow_close = False
        self._rows, self._visible = [], []
        self._parameters, self._by_key = [], {}
        self._loaded_params = set()
        self._sets_list, self._set_members = [], {}
        self._has_collections = False
        self._filters = dict((group, set()) for unused, group in SECTIONS)
        self._filters['kind'].add(SHEET)  # Placeholders are shown on request.
        self._levels, self._new_source = [], None
        self._sort_key, self._descending = 'Number', False
        self._saved_params, self._hidden_fixed, self._filter_param = read_column_prefs()
        self._building_filters = False
        self._shown_params = list(self._saved_params)
        self._param_columns = []
        self._param_slots = {}  # parameter key -> binding slot (p0, p1, ...)
        # Step 2 editing state (all detached values).
        self._all_data = []  # every row dict (number checks)
        self._row_by_id = {}
        self._edit_keys = {}
        self._tb_types, self._revisions, self._rev_by_id = [], [], {}
        self._staged = {}  # (sheet id, field) -> staged value
        self._staged_from = {}  # same key -> value the list had when staged, kept across a Refresh
        self._problems = {}  # (sheet id, field) -> validation reason (blocks Apply)
        self._failed = {}  # (sheet id, field) -> reason from the last Apply (stays staged)
        self._sent = set()  # keys of an Apply request still in flight
        self._editing = None
        self._pending_edit = None  # (field, value, targets) accepted by the grid, not staged yet
        self._refresh_due = False
        self._export_page = None  # Created the first time the Export page is opened.
        self._revisions_page = None  # Same for the Revisions page.
        self._export_locked = self._search_waiting = False
        self._settled = u''  # The footer message of the last finished action.
        self._export_data = None
        wpf.LoadComponent(self, os.path.join(HERE, 'SheetStudioNextUI.xaml'))
        OABaseWindow.__init__(self)
        self.UI_subtitle.Text = u'Sheets · {0}'.format(handler.title)
        from ssn_link import LinkBar  # Here, not at the top: it imports this module.
        self._link_bar = LinkBar(self)
        from ssn_excel import ExcelMenu
        self._excel = ExcelMenu(self)
        from ssn_window_fit import WindowFit  # Fits the screen; remembers size and place.
        self._fit = WindowFit(self)
        self._write_buttons = (self.UI_btn_new, self.UI_btn_duplicate, self.UI_btn_rename,
                               self.UI_btn_delete, self.UI_btn_sets, self.UI_btn_convert)
        self._button_tips = [b.ToolTip for b in self._write_buttons]

        grid = self.UI_sheets_grid
        self._fixed_columns = dict((col.SortMemberPath, col) for col in grid.Columns if col.SortMemberPath)
        self._header_tick = CheckBox()
        self._header_tick.ToolTip = 'Tick / untick all shown sheets'
        self._header_tick.HorizontalAlignment = HorizontalAlignment.Center
        self._header_tick.Click += self.UIe_tick_all
        grid.Columns[0].Header = self._header_tick
        self._collection = ObservableCollection[SheetRow]()
        grid.ItemsSource = self._collection
        self._tick_delegate = RoutedEventHandler(self.UIe_row_tick)
        grid.AddHandler(ToggleButton.ClickEvent, self._tick_delegate)
        # Right-click on a column header opens the column menu (wired here, not in XAML).
        grid.PreviewMouseRightButtonUp += self.UIe_grid_right_click
        self.PreviewKeyDown += self.UIe_window_key
        enable_range_tick(grid, is_ticked=lambda row: row.IsSelected,
                          set_ticked=self._set_ticks, after=self._update_status)
        self._fixed_columns['Number'].SortDirection = ListSortDirection.Ascending
        self._apply_fixed_visibility()

        self._search_timer = DispatcherTimer()
        self._search_timer.Interval = TimeSpan.FromMilliseconds(220)
        self._search_timer.Tick += self.UIe_search_tick
        self._lifetime_timer = DispatcherTimer()
        self._lifetime_timer.Interval = TimeSpan.FromMilliseconds(500)
        self._lifetime_timer.Tick += self.UIe_lifetime_tick
        self.Closing += self.UIe_closing
        self.Closed += self.UIe_closed
        self._ready = True
        self._lifetime_timer.Start()
        self._update_controls()

    # ================================================================ requests
    def load(self):
        """Queue a fresh read of every sheet (first open, Refresh, new columns)."""
        self.UI_loading.Visibility = Visibility.Visible if not self._loaded_once else Visibility.Collapsed
        self.handler.submit(('load', self._wanted_params()))

    def _wanted_params(self):
        """Parameters to read: the shown columns plus the one used as a filter."""
        extra = [self._filter_param] if self._filter_param and self._filter_param not in self._shown_params else []
        wanted = self._shown_params + extra
        if self._export_page is not None:  # Values used in file names and PDF groups.
            wanted += [key for key in self._export_page.wanted_params() if key not in wanted]
        return tuple(wanted)

    def _submit_write(self, request):
        self.handler.submit(tuple(request) + (self._wanted_params(),))

    def receive(self, kind, data):
        if self.closed:
            return
        if kind == 'busy':
            self._busy, self._pending = data['busy'], data['pending']
            self._set_message(data['message'])
        elif kind == 'idle':
            self._busy, self._pending = False, data['pending']
            self._unresolved = data['unresolved']
        elif kind == 'load':
            note = self._apply_snapshot(data)
            self._settled = ((data.get('message') or u'') + note).strip(u' ·')
            self._set_message(self._settled)
        elif kind == 'export_views':
            self._set_message(self._settled)  # Not this read's news: keep what the last action said.
            if self._export_page is not None:
                self._export_page.on_views(data['views'])
        elif kind == 'revision_clouds':
            self._set_message(self._settled)
            if self._revisions_page is not None:
                self._revisions_page.on_clouds(data)
        elif kind == 'new_views':
            self._set_message(self._settled)
            source, self._new_source = self._new_source, None
            if source:  # Not from here: Revit is still waiting for this call to return.
                self.Dispatcher.BeginInvoke(Action(lambda: self._open_new_sheets(source, data['views'])))
        elif kind == 'link_setup':
            self._link_bar.on_setup(data)
        elif kind == 'link_compare':
            self._link_bar.on_compare(data)
        elif kind in ('template_setup', 'template_values'):
            self._excel.on_template(kind, data)
        elif kind == 'ids_matched':
            self._set_message(u'')
            if self._export_page is not None:
                self._export_page.on_ids_matched(data['failures'])
        elif kind == 'note':
            self._settled = data['message']
            self._set_message(self._settled)
        elif kind == 'export_lock':
            self._set_export_lock(data['locked'])
        elif kind == 'exported':
            self._settled = data['summary']
            self._set_message(self._settled)
            if self._export_page is not None:
                self._export_page.on_result(data)
        elif kind == 'model_changed':
            if self._loaded_once:
                self.UI_changed_banner.Visibility = Visibility.Visible
        elif kind == 'error':
            self.UI_loading.Visibility = Visibility.Collapsed
            self._sent = set()  # Nothing from the request is confirmed; every edit stays staged.
            self._new_source = None
            self._link_bar.on_error()
            self._excel.on_error()
            if self._export_page is not None:
                self._export_page.on_error()
            if self._revisions_page is not None:
                self._revisions_page.on_error()
            self._set_message(data['message'])
        self._update_controls()

    # ================================================================ export page
    def _set_export_lock(self, locked):
        """While Revit exports, nothing in this window may react or start anything."""
        self._export_locked = locked
        self.IsEnabled = not locked
        if locked:
            self._lifetime_timer.Stop()
            self._search_waiting = self._search_timer.IsEnabled
            self._search_timer.Stop()
        else:
            self._lifetime_timer.Start()
            if self._search_waiting:
                self._search_timer.Start()

    def page(self):
        """The open page: 'sheets' | 'revisions' | 'export'."""
        if not self._ready:
            return 'sheets'
        return 'export' if self.UI_tab_export.IsChecked else 'revisions' if self.UI_tab_revisions.IsChecked else 'sheets'

    def on_export_page(self):
        return self.page() == 'export'

    @_ui_guard('Page')
    def UIe_page_changed(self, sender, args):
        if not self._ready:
            return
        self._commit_active()  # A value still being typed belongs to the Sheets page.
        page = self.page()
        export = page == 'export'
        if export and self._export_page is None:
            from ssn_export import ExportPage
            self._export_page = ExportPage(self)
            self.UI_export_host.Child = self._export_page
            if self._export_data is not None:
                # Only now: the page may ask for more values, and that reads self._export_page.
                data, self._export_data = self._export_data, None
                self._export_page.on_snapshot(data)
        if page == 'revisions' and self._revisions_page is None:
            from ssn_revisions import RevisionsPage
            self._revisions_page = RevisionsPage(self)
            self.UI_revisions_host.Child = self._revisions_page
        for part, shown in ((self.UI_page_sheets, page == 'sheets'), (self.UI_footer_sheets, not export),
                            (self.UI_page_revisions, page == 'revisions'),
                            (self.UI_page_export, export), (self.UI_footer_export, export)):
            part.Visibility = Visibility.Visible if shown else Visibility.Collapsed
        self.UI_subtitle.Text = u'{0} · {1}'.format(page.capitalize(), self.handler.title)
        if len(self._rows) != len(self._sheet_rows()):
            self._build_filters()  # Placeholders are on the Sheets page only.
            self._refresh_rows()
        if page == 'sheets':
            self._refresh_view()  # Ticks changed on another page show here too.
        self._update_status()
        self.show_filters()
        if export:
            self._export_page.on_shown()
        elif page == 'revisions':
            self._revisions_page.on_shown()

    def show_filters(self):
        """The filters on the left choose sheets: they do nothing for a list of views."""
        views = self.on_export_page() and self._export_page is not None and self._export_page.kind == 'views'
        self.UI_sheet_filters.IsEnabled = not views
        self.UI_sheet_filters.Opacity = 0.45 if views else 1.0

    @_ui_guard('Export')
    def UIe_export(self, sender, args):
        if self._export_page is not None:
            self._export_page.start_export()

    def submit_read(self, action, argument=None, settled=None):
        """Export page reads (views, IDS elements). ``settled``: the footer text to go back to."""
        if settled is not None:
            self._settled = settled
        self.handler.submit((action, argument))

    def submit_export(self, payload):
        """``payload`` is JSON text: the request queue accepts plain values only."""
        self.handler.submit(('export', payload))

    # ================================================================ snapshot
    def _apply_snapshot(self, data):
        self._commit_active()
        new_ids = set(data.get('new_ids') or ())
        # After New sheet / Duplicate only the new sheets are ticked, ready for the next action.
        ticked = new_ids or set(row.Id for row in self._rows if row.IsSelected)
        for key in self._staged:
            # A Refresh must not hide that the value under a waiting edit has changed.
            self._staged_from.setdefault(key, self._read_value(*key))
        self._all_data = list(data['rows'])
        self._rows = [SheetRow(r, r['id'] in ticked) for r in self._all_data]
        self._row_by_id = dict((row.Id, row) for row in self._rows)
        self._parameters = list(data.get('parameters', []))
        self._by_key = dict((p['key'], p) for p in self._parameters)
        self._loaded_params = set(data.get('loaded_parameters', []))
        self._shown_params = [k for k in self._shown_params if k in self._by_key]
        if self._filter_param not in self._by_key:
            # First run or another model: Sheet Group / Discipline when it exists.
            self._filter_param = data.get('group_by') if data.get('group_by') in self._by_key else None
            self._filters['parameter'].clear()
        self._sets_list = list(data.get('sets_list', []))
        self._set_members = dict((name, set(ids)) for name, ids in data.get('sets', {}).items())
        self._has_collections = bool(data.get('has_collections'))
        self._edit_keys = dict(data.get('edit_keys') or {})
        self._tb_types = list(data.get('title_block_types', []))
        self._levels = list(data.get('levels', []))
        self._revisions = list(data.get('revisions', []))
        self._rev_by_id = dict((r['id'], r) for r in self._revisions)
        self._merge_apply_report(data.get('apply_report'))
        self._link_bar.on_snapshot(data)
        self._excel.on_snapshot()
        self._loaded_once = True
        self.UI_loading.Visibility = Visibility.Collapsed
        self.UI_changed_banner.Visibility = Visibility.Collapsed
        self._build_param_columns()
        self._build_filters()
        self._revalidate()
        self._refresh_rows()
        if self._export_page is not None:
            self._export_page.on_snapshot(data)
        else:
            self._export_data = data  # Handed over when the page is first opened.
        if self._revisions_page is not None:
            self._revisions_page.on_snapshot()
        note = self._show_new(new_ids) or u''
        page_note = self._export_page.take_note() if self._export_page is not None else u''
        return note + (u' · ' + page_note if page_note else u'')

    def _show_new(self, new_ids):
        """Scroll to new sheets; filters that hide them are cleared. Returns a footer note."""
        wanted = [sid for sid in new_ids if sid in self._row_by_id]
        if not wanted:
            return u''
        note = u''
        hidden = lambda: not set(wanted) <= set(row.Id for row in self._visible)
        kinds = set(self._kind(self._row_by_id[sid]) for sid in wanted)
        if hidden() and self._filters['kind'] and not kinds <= self._filters['kind']:
            self._filters['kind'].update(kinds)
            self._build_filters()
            self._refresh_rows()
            note = u' · {0} are now shown'.format(u' and '.join(sorted(kinds)).lower())
        if hidden():
            self._reset_filters()
            self._filters['kind'].update(kinds)
            self._build_filters()
            self._refresh_rows()
            note = u' · filters cleared to show the new sheets'
        first = next(row for row in self._visible if row.Id in new_ids)
        self.UI_sheets_grid.SelectedItem = first
        self.UI_sheets_grid.ScrollIntoView(first)
        return note

    def _merge_apply_report(self, report):
        """Applied edits leave the stage; failed ones stay staged and turn red."""
        if report is not None:
            for sid, field in report.get('applied', ()):
                self._staged.pop((sid, field), None)
                self._failed.pop((sid, field), None)
            for sid, field, reason in report.get('failed', ()):
                if (sid, field) in self._staged:
                    self._failed[(sid, field)] = reason
            for key in report.get('stale', ()):
                self._staged_from.pop(tuple(key), None)  # The user is told: the new list value counts from here.
            self._sent = set()
        # Sheets that vanished take their edits with them; values now equal to
        # the model (e.g. someone else made the same change) are no longer edits.
        for key in list(self._staged):
            row = self._row_by_id.get(key[0])
            if row is None or self._same(row, key[1], self._staged[key]):
                self._staged.pop(key, None)
                self._failed.pop(key, None)
        for key in list(self._staged_from):
            if key not in self._staged:
                self._staged_from.pop(key)

    def _build_param_columns(self):
        grid = self.UI_sheets_grid
        for col in self._param_columns:
            grid.Columns.Remove(col)
        self._param_columns = []
        if self._sort_key not in FIXED_KEYS and self._sort_key not in self._shown_params:
            # The sorted column was hidden: fall back to Number, ascending.
            self._sort_key, self._descending = 'Number', False
            for col in grid.Columns:
                col.SortDirection = None
            self._fixed_columns['Number'].SortDirection = ListSortDirection.Ascending
        for key in self._shown_params:
            if key not in self._loaded_params:
                continue  # Arrives with the next load; never show a column of blanks.
            slot = self._param_slots.setdefault(key, u'p{0}'.format(len(self._param_slots)))
            spec = self._by_key[key]
            col = DataGridTemplateColumn()
            col.Header = spec['label']
            col.SortMemberPath = key
            col.Width = DataGridLength(150)
            if spec.get('is_yesno'):
                # Ticked in place (UIe_row_tick); there is no edit mode.
                col.CellTemplate = XamlReader.Parse(YESNO_CELL.format(slot))
                col.IsReadOnly = True
            else:
                col.CellTemplate = XamlReader.Parse(TEXT_CELL.format(slot))
                col.CellEditingTemplate = XamlReader.Parse(TEXT_EDIT.format(slot))
            grid.Columns.Add(col)
            self._param_columns.append(col)
            if key == self._sort_key:
                col.SortDirection = ListSortDirection.Descending if self._descending else ListSortDirection.Ascending
        self._paint_all()

    # ================================================================ painting
    def _cell_state(self, sid, field, editable):
        key = (sid, field)
        if key in self._problems or key in self._failed:
            return u'blocked'
        if key in self._staged:
            return u'staged'
        return u'' if editable else u'readonly'

    def _cell_tip(self, sid, field, now_text, default=None):
        key = (sid, field)
        reason = self._problems.get(key) or self._failed.get(key)
        if reason:
            return reason
        if key in self._staged:
            return u'Staged. Now in Revit: {0}'.format(now_text or u'(empty)')
        return default or None

    def _paint_all(self):
        for row in self._rows:
            self._paint_row(row)

    def _paint_row(self, row):
        data, sid = row.data, row.Id
        number = self._value(row, 'number')
        name = self._value(row, 'name')
        row.Number, row.Name = visible_text(number), visible_text(name)
        row.HasHidden = bool(hidden_characters(number + name))
        row.NumberState = self._cell_state(sid, 'number', self._editable(row, 'number'))
        row.NameState = self._cell_state(sid, 'name', self._editable(row, 'name'))
        row.NumberTip = self._cell_tip(sid, 'number', data.get('number'), hidden_character_tip(number))
        row.NameTip = self._cell_tip(sid, 'name', data.get('name'), hidden_character_tip(name))

        blocks = data.get('title_blocks') or []
        row.TitleBlock = self._display(row, 'title_block')
        row.TitleBlockState = self._cell_state(sid, 'title_block', self._editable(row, 'title_block'))
        default = (u'A placeholder gets a title block when it is converted' if row.IsPlaceholder else
                   u'This sheet has no title block' if not blocks else
                   u'{0} title blocks: {1}'.format(len(blocks), u'; '.join(b['label'] for b in blocks))
                   if len(blocks) > 1 else
                   u'Click again (or F2) to pick a title block type' if self._tb_types else
                   u'No title block types loaded in this model')
        row.TitleBlockTip = self._cell_tip(sid, 'title_block', self._original_display(row, 'title_block'), default)

        row.Revisions = self._display(row, 'revisions')
        row.RevisionsState = self._cell_state(sid, 'revisions', self._editable(row, 'revisions'))
        row.RevisionsTip = self._cell_tip(sid, 'revisions', self._original_display(row, 'revisions'),
                                          self._revisions_tip(row) if self._revisions else u'No revisions in this model')

        cells = row.Cells
        cells.Clear()
        for key in self._shown_params:
            slot = self._param_slots.get(key)
            if key not in self._loaded_params or slot is None:
                continue  # Its column is built with the next load.
            spec = self._by_key[key]
            text = self._value(row, key)
            editable = self._editable(row, key)
            state = self._cell_state(sid, key, editable)
            tip = self._cell_tip(sid, key, data.get('params', {}).get(key, u''),
                                 None if editable else u'Read-only on this sheet')
            flag = text.strip().lower() in YES_WORDS if spec.get('is_yesno') else False
            cells[slot] = CellView(text, state, tip, flag)

    def _revisions_tip(self, row):
        cloud = set(row.data.get('cloud_revisions', []))
        lines = []
        for rid in self._revision_ids(row):
            label = self._revision_label(rid, full=True)
            lines.append(label + (u'  (on a cloud)' if rid in cloud else u''))
        return u'\n'.join(lines) if lines else u'No revisions on this sheet. Click again (or F2) to add one.'

    # ================================================================ values
    def _original(self, row, field):
        """The value in the model as last read (comparable with a staged value)."""
        data = row.data
        if field in ('number', 'name'):
            return data.get(field, u'')
        if field == 'title_block':
            types = set(b['type_id'] for b in data.get('title_blocks') or [])
            return types.pop() if len(types) == 1 else None
        if field == 'revisions':
            return tuple(sorted(data.get('additional_revisions', [])))
        return data.get('params', {}).get(field, u'')

    def _value(self, row, field):
        key = (row.Id, field)
        return self._staged[key] if key in self._staged else self._original(row, field)

    def _same(self, row, field, value):
        original = self._original(row, field)
        if field == 'title_block':
            blocks = row.data.get('title_blocks') or []
            return original is not None and value == original and len(blocks) > 0
        if field == 'revisions':
            return tuple(sorted(value)) == original
        spec = self._by_key.get(field)
        if spec is not None and spec.get('is_yesno'):
            return ((value or u'').strip().lower() in YES_WORDS) == ((original or u'').strip().lower() in YES_WORDS)
        return (value or u'') == (original or u'')

    def _tb_label(self, type_id):
        return next((t['label'] for t in self._tb_types if t['id'] == type_id), u'(type {0})'.format(type_id))

    def _revision_ids(self, row, staged=True):
        additional = self._value(row, 'revisions') if staged else self._original(row, 'revisions')
        ids = set(additional) | set(row.data.get('cloud_revisions', []))
        return sorted(ids, key=lambda rid: (self._rev_by_id.get(rid, {}).get('sequence', 0), rid))

    def _revision_label(self, rid, full=False):
        rev = self._rev_by_id.get(rid)
        if rev is None:
            return u'(revision {0})'.format(rid)
        number = u'{0}'.format(rev.get('number') or u'Seq {0}'.format(rev.get('sequence')))
        if not full:
            return number
        parts = [number, rev.get('date') or u'', rev.get('description') or u'']
        return u'  ·  '.join(p for p in parts if p)

    def _display(self, row, field, staged=True):
        """Text for a title block / revisions cell."""
        if field == 'title_block':
            blocks = row.data.get('title_blocks') or []
            key = (row.Id, field)
            if staged and key in self._staged:
                return self._tb_label(self._staged[key]) + (u'  (all {0})'.format(len(blocks)) if len(blocks) > 1 else u'')
            if not blocks:
                return u'—' if row.IsPlaceholder else NO_BLOCK
            if len(blocks) > 1:
                return u'{0} title blocks'.format(len(blocks))
            return row.data.get('title_block', u'')
        ids = self._revision_ids(row, staged)
        return u', '.join(self._revision_label(rid) for rid in ids) if ids else u'—'

    def _original_display(self, row, field):
        return self._display(row, field, staged=False)

    def _editable(self, row, field):
        data = row.data
        readonly = data.get('readonly_parameters', [])
        if field in ('number', 'name'):
            return self._edit_keys.get(field) not in readonly
        if field == 'title_block':
            return bool(data.get('title_blocks')) and bool(self._tb_types)
        if field == 'revisions':
            return bool(self._revisions)
        return field in self._by_key and field not in readonly

    def _preview_text(self, row, field, value):
        if field == 'title_block':
            return self._tb_label(value) if value is not None else u'(mixed)'
        if field == 'revisions':
            ids = sorted(set(value) | set(row.data.get('cloud_revisions', [])),
                         key=lambda rid: (self._rev_by_id.get(rid, {}).get('sequence', 0), rid))
            return u', '.join(self._revision_label(rid) for rid in ids) or u'—'
        return visible_text(value) if value else u'(empty)'

    # ================================================================ staging
    def _stage(self, rows, field, value):
        """Stage one value on every row that can take it."""
        self._stage_pairs(field, [(row, value) for row in rows])

    def _stage_pairs(self, field, pairs, note=u''):
        """Stage a value per row; read-only cells are skipped and counted in the footer."""
        staged = skipped = 0
        for row, value in pairs:
            if field == 'number':
                value = (value or u'').strip()
            if not self._editable(row, field):
                skipped += 1
                continue
            key = (row.Id, field)
            self._failed.pop(key, None)
            self._staged_from.pop(key, None)
            if self._same(row, field, value):
                self._staged.pop(key, None)
            else:
                self._staged[key] = tuple(sorted(value)) if field == 'revisions' else value
                staged += 1
        self._revalidate()
        self._refresh_view()
        message = u'Staged {0}'.format(counted(staged, 'change')) if staged else u'No change staged'
        if skipped:
            message += u' · {0} read-only skipped'.format(counted(skipped, 'cell'))
        self._set_message(message + note)

    def _stage_all(self, edits):
        """Stage ready (sheet id, field, value) edits: Rename and Excel import."""
        for sid, field, value in edits:
            self._staged_from.pop((sid, field), None)
            self._staged[(sid, field)] = value

    def _revalidate(self):
        """Duplicate numbers, empty numbers, forbidden and hidden characters block Apply."""
        edits = [{'id': sid, 'key': field, 'value': value}
                 for (sid, field), value in self._staged.items() if field in ('number', 'name')]
        problems = validate_sheet_edits(self._all_data, edits, self._has_collections, block_hidden=True)
        self._problems = dict((key, reason) for key, reason in problems.items() if key in self._staged)
        self._paint_all()
        self._update_buttons()

    def _refresh_view(self):
        """Rebind rows after a stage. Never while a cell editor is open."""
        if self._revisions_page is not None:
            self._revisions_page.on_staged()
        if self._editing is not None:
            self._refresh_due = True
            return
        self._refresh_due = False
        grid = self.UI_sheets_grid
        grid.CommitEdit(DataGridEditingUnit.Row, True)
        grid.Items.Refresh()

    def _commit_active(self):
        if self._editing is not None:
            grid = self.UI_sheets_grid
            grid.CommitEdit(DataGridEditingUnit.Cell, True)
            grid.CommitEdit(DataGridEditingUnit.Row, True)
        self._stage_pending()  # Now, not on the next dispatcher turn: the caller reads self._staged.

    def _selected_rows(self):
        """Selected rows in the order shown."""
        order = dict((row.Id, index) for index, row in enumerate(self._visible))
        return sorted((item for item in self.UI_sheets_grid.SelectedItems if isinstance(item, SheetRow)),
                      key=lambda row: order.get(row.Id, len(order)))

    def _targets(self, row):
        """Rows a single edit goes to: every selected row when the edited row is one of them."""
        selected = [item for item in self.UI_sheets_grid.SelectedItems if isinstance(item, SheetRow)]
        if len(selected) > 1 and any(item is row for item in selected):
            return selected
        return [row]

    def _field_of(self, column):
        if column is None:
            return None
        key = column.SortMemberPath
        return COLUMN_FIELDS.get(key) or (key if key in self._by_key else None)

    # ================================================================ cell editing
    @_ui_guard('Edit')
    def UIe_begin_edit(self, sender, args):
        row = args.Row.Item
        field = self._field_of(args.Column)
        spec = self._by_key.get(field) or {}
        if (field is None or not isinstance(row, SheetRow) or self._sent or spec.get('is_yesno')
                or not self._editable(row, field)):
            args.Cancel = True
            if isinstance(row, SheetRow) and field and not self._editable(row, field):
                self._set_message(u'{0} is read-only on this sheet'.format(FIELD_LABELS.get(field) or spec.get('label', field)))
            return
        targets = self._targets(row)
        if field == 'revisions':
            args.Cancel = True  # A tick list, not an in-place editor.
            self.Dispatcher.BeginInvoke(Action(lambda: self._open_revisions(row, targets)))
            return
        self._editing = {'row': row, 'field': field, 'targets': targets, 'editor': None}

    def _find_editor(self, root):
        if isinstance(root, (TextBox, ComboBox)):
            return root
        for index in range(VisualTreeHelper.GetChildrenCount(root)):
            found = self._find_editor(VisualTreeHelper.GetChild(root, index))
            if found is not None:
                return found
        return None

    @_ui_guard('Edit')
    def UIe_prepare_edit(self, sender, args):
        editing = self._editing
        editor = self._find_editor(args.EditingElement)
        if editing is None or editor is None:
            return
        editing['editor'] = editor
        self._update_buttons()  # Apply and Preview take the value being typed, also when it is the first edit.
        row, field = editing['row'], editing['field']
        if isinstance(editor, ComboBox):
            editor.ItemsSource = [t['label'] for t in self._tb_types]
            current = self._value(row, 'title_block')
            editor.SelectedIndex = next((i for i, t in enumerate(self._tb_types) if t['id'] == current), -1)
            editor.DropDownClosed += self.UIe_picker_closed
            editor.Focus()
            self.Dispatcher.BeginInvoke(Action(lambda: setattr(editor, 'IsDropDownOpen', True)))
            return
        typed = args.EditingEventArgs
        # Raw value (hidden characters included), never the visible_text display.
        editor.Text = (typed.Text if isinstance(typed, TextCompositionEventArgs)
                       else u'{0}'.format(self._value(row, field) or u''))
        editor.Focus()
        if isinstance(typed, TextCompositionEventArgs):
            editor.CaretIndex = len(editor.Text)
        else:
            editor.SelectAll()

    @_ui_guard('Edit')
    def UIe_picker_closed(self, sender, args):
        sender.DropDownClosed -= self.UIe_picker_closed
        if self._editing is not None and self._editing.get('editor') is sender:
            self.UI_sheets_grid.CommitEdit(DataGridEditingUnit.Cell, True)

    @_ui_guard('Edit')
    def UIe_end_edit(self, sender, args):
        editing, self._editing = self._editing, None
        if editing is None or editing.get('editor') is None:
            return
        if args.EditAction != DataGridEditAction.Commit:
            self.Dispatcher.BeginInvoke(Action(self._after_cancel))
            return
        editor, field = editing['editor'], editing['field']
        if isinstance(editor, ComboBox):
            index = editor.SelectedIndex
            if not 0 <= index < len(self._tb_types):
                self.Dispatcher.BeginInvoke(Action(self._after_cancel))
                return
            value = self._tb_types[index]['id']
        else:
            value = editor.Text
        # Stage after the DataGrid finishes its own commit; Items.Refresh is illegal mid-edit.
        # _commit_active stages at once when a button needs the value earlier.
        self._pending_edit = (field, value, editing['targets'])
        self.Dispatcher.BeginInvoke(Action(self._stage_pending))

    @_ui_guard('Edit')
    def _stage_pending(self):
        pending, self._pending_edit = self._pending_edit, None
        if pending is not None:
            field, value, targets = pending
            self._stage(targets, field, value)

    @_ui_guard('Edit')
    def _after_cancel(self):
        if self._refresh_due:
            self._refresh_view()
        self._update_buttons()

    @_ui_guard('Edit')
    def UIe_grid_text(self, sender, args):
        # Template columns do not start editing on typing without this hook.
        if self._editing is None and args.Text and args.Text != u' ':
            self.UI_sheets_grid.BeginEdit(args)

    @_ui_guard('Keys')
    def UIe_grid_key(self, sender, args):
        grid = self.UI_sheets_grid
        if args.Key == Key.Escape and self._editing is not None:
            args.Handled = True
            grid.CancelEdit(DataGridEditingUnit.Cell)
            grid.CancelEdit(DataGridEditingUnit.Row)
            self._editing = None
            return
        if self._editing is not None:
            return  # The cell editor has its own copy, paste and Delete.
        control = Keyboard.Modifiers == ModifierKeys.Control
        action = (({Key.D: self._fill_down, Key.C: self._copy_cells, Key.V: self._paste_cells}.get(args.Key))
                  if control else
                  self._clear_cells if args.Key == Key.Delete and Keyboard.Modifiers == getattr(ModifierKeys, 'None')
                  else None)
        if action is not None:
            args.Handled = True
            action()

    @_ui_guard('Find')
    def UIe_window_key(self, sender, args):
        if args.Key == Key.F and Keyboard.Modifiers == ModifierKeys.Control:
            args.Handled = True
            self._commit_active()
            self.UI_search.Focus()
            self.UI_search.SelectAll()

    def _fill_down(self):
        """Ctrl+D: the first selected row's value (current column) goes to the other selected rows."""
        grid = self.UI_sheets_grid
        field = self._field_of(grid.CurrentCell.Column)
        selected = self._selected_rows()
        if field is None or len(selected) < 2:
            self._set_message(u'Ctrl+D: select two or more rows, with the cursor in an editable column')
            return
        if self._sent:
            return
        if field == 'revisions':
            # Adds only: replacing the list would drop revisions the other sheets have.
            add = [rid for rid in self._revision_ids(selected[0]) if not self._rev_by_id.get(rid, {}).get('issued')]
            self._stage_pairs(field, [(row, self._revisions_after(row, add)) for row in selected[1:]],
                              u' · Ctrl+D adds revisions, it never removes any')
            return
        value = self._value(selected[0], field)
        if field == 'title_block' and value is None:
            self._set_message(u'Ctrl+D: the first row has no single title block type to copy')
            return
        self._stage(selected[1:], field, value)

    # ================================================================ copy / paste / clear one column
    def _cell_text(self, row, column):
        field = self._field_of(column)
        if field in ('title_block', 'revisions'):
            return self._display(row, field)
        return self._value(row, field) if field else getattr(row, column.SortMemberPath, u'')

    def _copy_cells(self):
        """Ctrl+C: the current column of the selected rows, one per line, ready for Excel."""
        column, rows = self.UI_sheets_grid.CurrentCell.Column, self._selected_rows()
        if column is None or not column.SortMemberPath or not rows:
            self._set_message(u'Click a cell first: Ctrl+C copies its column for the selected rows')
            return
        Clipboard.SetText(clipboard_column_text([self._cell_text(row, column) for row in rows]))
        self._set_message(u'Copied {0} from {1}'.format(counted(len(rows), 'value'), column.Header))

    def _from_text(self, field, text):
        """A pasted text as a staged value; ValueError says why it cannot be used."""
        if field == 'title_block':
            wanted = text.strip().lower()
            match = [t['id'] for t in self._tb_types if t['label'].lower() == wanted]
            if not match:
                raise ValueError(u'no title block type is called "{0}"'.format(text.strip()))
            return match[0]
        if (self._by_key.get(field) or {}).get('is_yesno'):
            word = text.strip().lower()
            if word not in YES_WORDS + NO_WORDS:
                raise ValueError(u'"{0}" is not Yes or No'.format(text.strip()))
            return u'Yes' if word in YES_WORDS else u'No'
        return text

    def _paste_cells(self):
        """Ctrl+V: one value fills the selected rows; a column goes down from the first selected row."""
        column, rows = self.UI_sheets_grid.CurrentCell.Column, self._selected_rows()
        field = self._field_of(column)
        if self._sent or not rows:
            return
        if field is None or field == 'revisions':
            self._set_message(u'This column cannot be pasted into' + (
                u': click the cell again to tick revisions' if field else u''))
            return
        try:
            values = clipboard_column_values(Clipboard.GetText())
            if len(values) == 1:
                values = values * len(rows)
            else:
                start = next(i for i, row in enumerate(self._visible) if row is rows[0])
                rows = self._visible[start:start + len(values)]
                if len(rows) < len(values):
                    raise ValueError(u'the clipboard has {0} values, but the list ends after {1}'.format(
                        len(values), counted(len(rows), 'row')))
            pairs = [(row, self._from_text(field, value)) for row, value in zip(rows, values)]
        except ValueError as ex:
            self._set_message(u'Nothing pasted: {0}'.format(ex))
            return
        self._stage_pairs(field, pairs)

    def _clear_cells(self):
        """Delete key: empty the current column on the selected rows (staged like any edit)."""
        field, rows = self._field_of(self.UI_sheets_grid.CurrentCell.Column), self._selected_rows()
        if self._sent or not rows:
            return
        if field is None or field in COLUMN_FIELDS.values() or (self._by_key.get(field) or {}).get('is_yesno'):
            self._set_message(u'This column cannot be emptied')
            return
        self._stage(rows, field, u'')

    def _cell_menu(self):
        menu = self._new_menu()
        for label, action in ((u'Copy column values   Ctrl+C', self._copy_cells),
                              (u'Paste   Ctrl+V', self._paste_cells),
                              (u'Fill down   Ctrl+D', self._fill_down),
                              (u'Clear value   Delete', self._clear_cells)):
            menu.Items.Add(self._menu_item(label, self.UIe_cell_command, action))
        from ssn_menus import add_tick_items
        add_tick_items(self, menu)
        return menu

    @_ui_guard('Cell menu')
    def UIe_cell_command(self, sender, args):
        self._commit_active()
        sender.Tag()

    # ================================================================ yes / no + revisions
    def _yesno_clicked(self, box):
        slot = box.Tag
        field = next((k for k, s in self._param_slots.items() if s == slot), None)
        row = box.DataContext
        if field is None or not isinstance(row, SheetRow):
            return
        if self._sent or not self._editable(row, field):
            self._refresh_view()  # Undo the visual toggle.
            return
        self._stage(self._targets(row), field, u'Yes' if box.IsChecked else u'No')

    def _revisions_after(self, row, add=(), remove=()):
        return change_revisions(self._value(row, 'revisions'), row.data.get('cloud_revisions', []), add, remove)

    def _open_revisions(self, row, targets):
        if self._sent:
            return
        menu = self._new_menu()
        clouds = [set(target.data.get('cloud_revisions', [])) for target in targets]
        shown = set(self._revision_ids(row))
        touched = set()  # Only revisions clicked here change; the rest of every sheet's list stays.
        title = u'Revisions on {0}'.format(visible_text(row.data.get('number', u'')))
        if len(targets) > 1:
            title += u' and {0}'.format(counted(len(targets) - 1, 'more selected sheet'))
        menu.Items.Add(self._menu_item(title, None, enabled=False))
        menu.Items.Add(self._menu_item(u'Current revision (read from Revit): {0}'.format(row.CurrentRevision or u'—'),
                                       None, enabled=False))
        if len(targets) > 1:
            menu.Items.Add(self._menu_item(u'Only the revisions you click change on the other sheets', None,
                                           enabled=False))
        menu.Items.Add(Separator())
        items = []

        def clicked(sender, args):
            touched.add(sender.Tag)
        for rev in self._revisions:
            rid = rev['id']
            on_cloud, issued = all(rid in cloud for cloud in clouds), bool(rev.get('issued'))
            item = self._menu_item(self._revision_label(rid, full=True), clicked, tag=rid, checkable=True,
                                   checked=rid in shown, enabled=not (on_cloud or issued))
            if on_cloud:
                item.ToolTip = u'on a cloud'
            elif issued:
                item.ToolTip = u'Issued: Revit does not add or remove an issued revision'
            ToolTipService.SetShowOnDisabled(item, True)
            menu.Items.Add(item)
            items.append(item)

        def closed(sender, args):
            try:
                add = [item.Tag for item in items if item.Tag in touched and item.IsChecked]
                remove = [item.Tag for item in items if item.Tag in touched and not item.IsChecked]
                if touched:
                    self._stage_pairs('revisions', [(target, self._revisions_after(target, add, remove))
                                                    for target in targets])
            except Exception as ex:
                report_error('Revisions', ex, self.handler.output, TOOL)
        menu.Closed += closed
        self._open_menu(menu, self.UI_sheets_grid, PlacementMode.MousePoint)

    # ================================================================ filters
    def _option_values(self):
        counts = dict((group, {}) for unused, group in SECTIONS)
        for row in self._rows:
            counts['kind'][self._kind(row)] = counts['kind'].get(self._kind(row), 0) + 1
        rows = self._of_shown_kind()
        for name, members in self._set_members.items():
            counts['sets'][name] = sum(1 for row in rows if row.Id in members)
        by_parameter = self._filter_param in self._loaded_params
        for row in rows:
            for group, value in (('group', row.data.get(GROUP_KEY) or u'(None)'),
                                 ('parameter', row.data['params'].get(self._filter_param) or u'(None)'),
                                 ('revision', row.CurrentRevision or u'(None)'),
                                 ('title_block', row.data.get('title_block') or u'(None)')):
                if group != 'parameter' or by_parameter:
                    counts[group][value] = counts[group].get(value, 0) + 1
        hidden = sum(1 for row in rows if row.HasHidden)
        if hidden:
            counts['checks']['hidden'] = hidden
        return counts

    @staticmethod
    def _kind(row):
        return PLACEHOLDER if row.IsPlaceholder else SHEET

    def _of_shown_kind(self):
        """Rows the 'Sheets and placeholders' filter lets through; the other pages have sheets only."""
        if self.page() != 'sheets':
            return self._sheet_rows()
        kinds = self._filters['kind']
        return [row for row in self._rows if not kinds or self._kind(row) in kinds]

    def _sheet_rows(self):
        return [row for row in self._rows if not row.IsPlaceholder]

    def _build_filters(self):
        has_placeholders = any(row.IsPlaceholder for row in self._rows)
        self.UI_section_kind.Visibility = (Visibility.Visible if has_placeholders and self.page() == 'sheets'
                                           else Visibility.Collapsed)
        if not has_placeholders:
            self._filters['kind'] = set([SHEET])
        counts = self._option_values()
        self._build_parameter_choice()
        self.UI_section_collection.Visibility = Visibility.Visible if self._has_collections else Visibility.Collapsed
        if not self._has_collections:
            self._filters['group'].clear()
        for section, group in SECTIONS:
            panel = getattr(self, 'UI_filter_' + section)
            panel.Children.Clear()
            values = counts[group]
            # Prune values that vanished on refresh instead of trapping the user in an empty filter.
            self._filters[group].intersection_update(values.keys())
            if not values:
                panel.Children.Add(self._muted_text(u'Choose a parameter above' if group == 'parameter'
                                                    else u'None in this model'))
                continue
            for value in sorted(values, key=natural_sort_key, reverse=group == 'kind'):
                label = (u'Hidden characters' if group == 'checks' else
                         NO_BLOCK if group == 'title_block' and value == u'(None)' else value)
                panel.Children.Add(self._option(group, value, label, values[value]))
        self._update_badges()

    def _build_parameter_choice(self):
        spec = self._by_key.get(self._filter_param)
        self.UI_parameter_title.Text = spec['label'] if spec else u'Parameter'
        self.UI_section_parameter.Visibility = Visibility.Visible if self._parameters else Visibility.Collapsed
        self._building_filters = True
        try:
            self.UI_parameter_choice.ItemsSource = [p['label'] for p in self._parameters]
            self.UI_parameter_choice.SelectedIndex = next(
                (i for i, p in enumerate(self._parameters) if p['key'] == self._filter_param), -1)
        finally:
            self._building_filters = False

    @_ui_guard('Filter by parameter')
    def UIe_parameter_chosen(self, sender, args):
        index = self.UI_parameter_choice.SelectedIndex
        if self._building_filters or not 0 <= index < len(self._parameters):
            return
        self._filter_param = self._parameters[index]['key']
        self._filters['parameter'].clear()
        self._save_column_prefs()
        if self._filter_param not in self._loaded_params:
            self.load()  # Its values are read in Execute; the options arrive with the result.
        else:
            self._build_filters()
        self._refresh_rows()

    def _muted_text(self, text):
        block = TextBlock()
        block.Text = text
        block.Margin = Thickness(0, 2, 0, 6)
        block.SetResourceReference(TextBlock.ForegroundProperty, 'TextMuted')
        return block

    def _option(self, group, value, label, count):
        dock = DockPanel()
        dock.Margin = Thickness(0, 0, 0, 7)
        number = TextBlock()
        number.Text = str(count)
        number.Margin = Thickness(8, 0, 0, 0)
        number.SetResourceReference(TextBlock.ForegroundProperty, 'TextMuted')
        DockPanel.SetDock(number, Dock.Right)
        dock.Children.Add(number)
        box = CheckBox()
        text = TextBlock()
        text.Text = label
        text.TextTrimming = TextTrimming.CharacterEllipsis
        box.Content = text
        box.ToolTip = (u'Sheet or view names with an invisible character' if group == 'checks' else label)
        box.Tag = (group, value)
        box.IsChecked = value in self._filters[group]
        box.Click += self.UIe_filter_clicked
        dock.Children.Add(box)
        return dock

    def _filters_active(self):
        return bool(self.UI_search.Text.strip()) or any(
            values for group, values in self._filters.items() if group != 'kind')

    def _update_badges(self):
        for section, group in SECTIONS:
            count = len(self._filters[group])
            expander = getattr(self, 'UI_section_' + section)
            badge = getattr(self, 'UI_badge_' + section)
            getattr(self, 'UI_badge_{0}_text'.format(section)).Text = str(count)
            usual = group == 'kind' and self._filters[group] == set([SHEET])
            badge.Visibility = (Visibility.Visible if count and not usual and not expander.IsExpanded
                                else Visibility.Collapsed)

    @_ui_guard('Filter')
    def UIe_filter_clicked(self, sender, args):
        group, value = sender.Tag
        if sender.IsChecked:
            self._filters[group].add(value)
        else:
            self._filters[group].discard(value)
        if group == 'kind':
            self._build_filters()  # The other counts follow what is shown.
        self._update_badges()
        self._refresh_rows()

    @_ui_guard('Filter section')
    def UIe_section_toggled(self, sender, args):
        if self._ready:
            self._update_badges()

    @_ui_guard('Clear filters')
    def UIe_clear_filters(self, sender, args):
        self._reset_filters()

    def _reset_filters(self):
        for group, values in self._filters.items():
            if group != 'kind':
                values.clear()
        self.UI_search.Text = u''
        self._search_timer.Stop()
        self._build_filters()
        self._refresh_rows()

    @_ui_guard('Search')
    def UIe_search_changed(self, sender, args):
        if not self._ready:
            return
        self.UI_search_hint.Visibility = Visibility.Collapsed if self.UI_search.Text else Visibility.Visible
        self._search_timer.Stop()
        self._search_timer.Start()

    @_ui_guard('Search')
    def UIe_search_tick(self, sender, args):
        self._search_timer.Stop()
        self._refresh_rows()

    # ================================================================ rows
    def _refresh_rows(self):
        self._commit_active()  # Clearing the collection mid-edit throws.
        query = self.UI_search.Text
        shown = [k for k in self._shown_params if k in self._loaded_params]
        visible = [row for row in self._of_shown_kind()
                   if search_matches(row.data, query, shown)
                   and filter_matches(row.data, self._filters, self._set_members, GROUP_KEY, self._filter_param)]
        key = self._sort_key

        def order(row):
            return (natural_sort_key(row.sort_value(key)), natural_sort_key(row.data.get('number', u'')), row.Id)
        self._visible = sorted(visible, key=order, reverse=self._descending)
        self._collection.Clear()
        for row in self._visible:
            self._collection.Add(row)
        self._update_status()

    def _set_ticks(self, rows, value):
        for row in rows:
            row.IsSelected = bool(value)
        self.UI_sheets_grid.Items.Refresh()

    @_ui_guard('Tick')
    def UIe_row_tick(self, sender, args):
        source = args.OriginalSource
        if not isinstance(source, CheckBox) or Object.ReferenceEquals(source, self._header_tick):
            return
        if isinstance(source.Tag, (str, text_type)) and source.Tag in self._param_slots.values():
            self._yesno_clicked(source)  # A Yes/No parameter cell, not the row tick.
            return
        # The TwoWay binding already wrote IsSelected; only counts need updating.
        self._update_status()

    @_ui_guard('Tick all')
    def UIe_tick_all(self, sender, args):
        value = not (self._visible and all(row.IsSelected for row in self._visible))
        self._set_ticks(self._visible, value)
        self._update_status()

    @_ui_guard('Sort')
    def UIe_sorting(self, sender, args):
        args.Handled = True
        key = args.Column.SortMemberPath
        if not key:
            return
        self._descending = (not self._descending) if key == self._sort_key else False
        self._sort_key = key
        for col in self.UI_sheets_grid.Columns:
            col.SortDirection = None
        args.Column.SortDirection = ListSortDirection.Descending if self._descending else ListSortDirection.Ascending
        self._refresh_rows()

    def _ticked(self):
        return [row for row in self._rows if row.IsSelected]

    def _ticked_sheets(self):
        """For Export and Sets: a placeholder cannot be printed."""
        return [row for row in self._ticked() if not row.IsPlaceholder]

    def _update_status(self):
        rows = self._of_shown_kind()
        ticked = self._ticked_sheets() if self.page() != 'sheets' else self._ticked()
        total, shown = len(rows), len(self._visible)
        placeholders = sum(1 for row in rows if row.IsPlaceholder)
        names = u' and '.join(counted(count, word) for count, word in (
            (total - placeholders, 'sheet'), (placeholders, 'placeholder')) if count or word == 'sheet' and not total)
        visible_ids = set(row.Id for row in self._visible)
        hidden_ticked = sum(1 for row in ticked if row.Id not in visible_ids)
        if self._filters_active():
            text = u'{0} of {1} shown'.format(shown, names)
        else:
            text = names
        text += u' · {0} ticked'.format(len(ticked))
        if hidden_ticked:
            text += u' ({0} hidden by filters)'.format(hidden_ticked)
        self.UI_status.Text = text
        active = self._filters_active()
        self.UI_filter_state.Visibility = Visibility.Visible if active else Visibility.Collapsed
        self.UI_filter_state_text.Text = u'Showing {0} of {1}  '.format(shown, total)
        loaded = self._loaded_once
        self.UI_empty_none.Visibility = Visibility.Visible if loaded and not total else Visibility.Collapsed
        self.UI_empty_nomatch.Visibility = Visibility.Visible if loaded and total and not shown else Visibility.Collapsed
        visible_ticked = sum(1 for row in self._visible if row.IsSelected)
        self._header_tick.IsChecked = (False if not visible_ticked else
                                       True if visible_ticked == shown else None)
        self._update_buttons()
        if self._export_page is not None:
            self._export_page.on_sheets_changed()
        if self._revisions_page is not None:
            self._revisions_page.on_sheets_changed()

    def _set_message(self, text):
        self.UI_message.Text = text or u''
        self.UI_message.ToolTip = text or None

    def _update_controls(self):
        # Stays usable while a refused request waits, so the user can retry it.
        self.UI_btn_refresh.IsEnabled = not (self._busy or self._unresolved)
        self.UI_btn_columns.IsEnabled = self._loaded_once
        self._update_buttons()
        if self._export_page is not None:
            self._export_page.update_controls()
        if self._unresolved:
            self._set_message(u'Unresolved transaction. Close Sheet Studio and resolve Revit failures.')

    def _update_buttons(self):
        """Toolbar counts + enabled state, and the staged-edits footer."""
        idle = self._idle() and self._loaded_once and not self._sent
        staged = len(self._staged)
        blocked = len(set(self._problems) & set(self._staged))
        ticked = len(self._ticked())
        typing = self._editing is not None  # Clicking a button commits the open cell first.
        waiting = sum(1 for row in self._ticked() if row.IsPlaceholder)
        self.UI_btn_convert.Visibility = (Visibility.Visible if waiting or any(row.IsPlaceholder for row in self._visible)
                                          else Visibility.Collapsed)
        labels = ((None, 1), (u'Duplicate', ticked), (u'Rename selected…', ticked), (u'Delete', ticked), (None, 1),
                  (u'Convert…', waiting))  # Same order as _write_buttons.
        for button, tip, (label, count) in zip(self._write_buttons, self._button_tips, labels):
            if label is not None:  # Acts on the ticked rows: show the count, need at least one.
                button.Content = u'{0} ({1})'.format(label, count) if count else label
            button.IsEnabled = idle and not staged and count > 0
            button.ToolTip = WAIT_FOR_EDITS if staged else tip
        self.UI_staged_count.Text = (u'{0} waiting'.format(counted(staged, 'change')) if staged
                                     else u'No changes waiting')
        self.UI_blocked_count.Text = u'{0} blocked'.format(blocked)
        self.UI_blocked_count.Visibility = Visibility.Visible if blocked else Visibility.Collapsed
        self.UI_btn_discard.IsEnabled = bool(staged) and not self._sent
        self.UI_btn_preview.IsEnabled = bool(staged) or typing
        self.UI_btn_apply.Content = (u'Apply changes' if typing and not staged
                                     else u'Apply {0}'.format(counted(staged, 'change')))
        self.UI_btn_apply.IsEnabled = (bool(staged - blocked) or typing) and idle
        self._link_bar.update_controls()  # And the Excel button.
        if self._revisions_page is not None:
            self._revisions_page.update_controls()

    @_ui_guard('Refresh')
    def UIe_refresh(self, sender, args):
        if self._pending and not self._busy:
            self.handler.retry()  # Revit refused the last Raise; the request is still queued.
        else:
            self.load()

    # ================================================================ column menu
    def _new_menu(self):
        """A popup menu is outside the window tree: give it the window's resources."""
        menu = ContextMenu()
        try:
            # A ResourceDictionary may have several owners; theme colours then resolve in the popup.
            for dictionary in self.Resources.MergedDictionaries:
                menu.Resources.MergedDictionaries.Add(dictionary)
        except Exception:
            pass  # Menu still opens, with the default system colours.
        menu.Style = self.Resources['SSN_Menu']
        return menu

    def _menu_item(self, header, handler, tag=None, checkable=False, checked=False, enabled=True):
        item = MenuItem()
        item.Style = self.Resources['SSN_MenuItem']
        item.Header = header
        item.Tag = tag
        item.IsEnabled = enabled
        if checkable:
            item.IsCheckable = True
            item.IsChecked = checked
            item.StaysOpenOnClick = True
        if handler is not None:
            item.Click += handler
        return item

    def _column_menu(self):
        menu = self._new_menu()
        for key, label in FIXED_HIDEABLE:
            menu.Items.Add(self._menu_item(label, self.UIe_column_toggled, ('fixed', key), True,
                                           key not in self._hidden_fixed))
        if self._parameters:
            menu.Items.Add(Separator())
        shown = set(self._shown_params)
        for spec in self._parameters:
            label = spec['label'] + (u'  (read-only)' if spec.get('readonly') else u'')
            menu.Items.Add(self._menu_item(label, self.UIe_column_toggled, ('param', spec['key']), True,
                                           spec['key'] in shown))
        menu.Items.Add(Separator())
        menu.Items.Add(self._menu_item(u'Show all', self.UIe_columns_show_all))
        menu.Items.Add(self._menu_item(u'Reset to default', self.UIe_columns_reset))
        from ssn_menus import ColumnSearch
        ColumnSearch(self, menu)  # Kept alive by its handlers on the menu.
        return menu

    def _open_menu(self, menu, target, placement):
        menu.PlacementTarget = target
        menu.Placement = placement
        menu.IsOpen = True

    @_ui_guard('Columns')
    def UIe_columns_menu(self, sender, args):
        self._open_menu(self._column_menu(), self.UI_btn_columns, PlacementMode.Bottom)

    @_ui_guard('Columns')
    def UIe_grid_right_click(self, sender, args):
        node = args.OriginalSource
        while node is not None and not Object.ReferenceEquals(node, self.UI_sheets_grid):
            if isinstance(node, DataGridColumnHeader):
                args.Handled = True
                self._open_menu(self._column_menu(), self.UI_sheets_grid, PlacementMode.MousePoint)
                return
            if isinstance(node, DataGridCell) and self._editing is None and isinstance(node.DataContext, SheetRow):
                args.Handled = True
                row = node.DataContext
                if not any(item is row for item in self.UI_sheets_grid.SelectedItems):
                    self.UI_sheets_grid.SelectedItem = row
                self.UI_sheets_grid.CurrentCell = DataGridCellInfo(row, node.Column)
                self._open_menu(self._cell_menu(), self.UI_sheets_grid, PlacementMode.MousePoint)
                return
            if isinstance(node, Visual):
                node = VisualTreeHelper.GetParent(node)
            elif isinstance(node, FrameworkContentElement):
                node = node.Parent
            else:
                node = LogicalTreeHelper.GetParent(node)

    @_ui_guard('Columns')
    def UIe_column_toggled(self, sender, args):
        kind, key = sender.Tag
        if kind == 'fixed':
            if sender.IsChecked:
                self._hidden_fixed = [k for k in self._hidden_fixed if k != key]
            elif key not in self._hidden_fixed:
                self._hidden_fixed.append(key)
            self._apply_fixed_visibility()
        else:
            if sender.IsChecked and key not in self._shown_params:
                self._shown_params.append(key)
            elif not sender.IsChecked:
                self._shown_params = [k for k in self._shown_params if k != key]
            self._columns_changed()
        self._save_column_prefs()

    @_ui_guard('Columns')
    def UIe_columns_show_all(self, sender, args):
        self._hidden_fixed = []
        self._shown_params = [p['key'] for p in self._parameters]
        self._apply_fixed_visibility()
        self._columns_changed()
        self._save_column_prefs()

    @_ui_guard('Columns')
    def UIe_columns_reset(self, sender, args):
        self._hidden_fixed = []
        self._shown_params = []
        self._apply_fixed_visibility()
        self._columns_changed()
        self._save_column_prefs()

    def _columns_changed(self):
        if any(k not in self._loaded_params for k in self._shown_params):
            self.load()  # Values for a new column are read in Execute.
        else:
            self._build_param_columns()
            self._refresh_rows()

    def _apply_fixed_visibility(self):
        for key, unused in FIXED_HIDEABLE:
            self._fixed_columns[key].Visibility = (Visibility.Collapsed if key in self._hidden_fixed
                                                   else Visibility.Visible)

    def _save_column_prefs(self):
        # Keep keys that belong to other models (parameter ids differ per project).
        foreign = [k for k in self._saved_params if k not in self._by_key]
        self._saved_params = list(self._shown_params) + foreign
        try:
            error = save_json(columns_path(), {'version': 1, 'parameters': self._saved_params,
                                               'hidden': list(self._hidden_fixed),
                                               'filter_by': self._filter_param})
        except EnvironmentError as ex:
            error = text_type(ex)
        if error:
            self._set_message(u'Column choice not saved: {0}'.format(error))

    # ================================================================ toolbar
    # The dialogs live in ssn_actions (window side); each returns a request tuple
    # or None. Imported lazily so this window loads even before that file exists.
    def _can_write(self):
        self._commit_active()  # A value still being typed counts as a waiting edit.
        if self._staged:
            self._set_message(WAIT_FOR_EDITS)
            return False
        return self._idle() and self._loaded_once and not self._sent

    def _ticked_in_order(self):
        """Ticked rows as shown in the grid (the rename counter follows this), then hidden ones."""
        order = dict((row.Id, index) for index, row in enumerate(self._visible))
        return sorted(self._ticked(), key=lambda row: (order.get(row.Id, len(order)),
                                                       natural_sort_key(row.data.get('number', u''))))

    @_ui_guard('New sheet')
    def UIe_new_sheets(self, sender, args):
        if self._can_write():
            menu = self._new_menu()
            for entry in NEW_SOURCES:
                menu.Items.Add(Separator() if entry is None else
                               self._menu_item(entry[1], self.UIe_new_source, entry[0]))
            self._open_menu(menu, self.UI_btn_new, PlacementMode.Bottom)

    @_ui_guard('New sheet')
    def UIe_new_source(self, sender, args):
        if not self._can_write():
            return
        if sender.Tag in ('views', 'excel'):  # These need the views of the model first.
            self._new_source = sender.Tag
            self.submit_read('new_views')
        else:
            self._open_new_sheets(sender.Tag)

    @_ui_guard('Convert placeholders')
    def UIe_convert(self, sender, args):
        chosen = [row.data for row in self._ticked_in_order() if row.IsPlaceholder]
        if chosen and self._can_write():
            self._open_new_sheets('convert', (), chosen)

    @_ui_guard('New sheet')
    def _open_new_sheets(self, source, views=(), placeholders=()):
        if self.closed or not self._can_write():
            return
        import ssn_new_sheets
        if views:
            from ssn_export_plan import place_views
            from ssn_export_views import type_name
            views = ssn_new_sheets.view_choices(place_views(views, self._all_data), type_name)
        request = ssn_new_sheets.ask(self, source, {
            'rows': self._all_data, 'types': self._tb_types, 'levels': self._levels, 'views': views,
            'has_collections': self._has_collections, 'placeholders': placeholders})
        if request:
            self._submit_write(request)

    @_ui_guard('Duplicate')
    def UIe_duplicate(self, sender, args):
        ticked = self._ticked()
        if ticked and self._can_write():
            import ssn_actions
            request = ssn_actions.duplicate_request(self, [row.data for row in ticked], self._all_data,
                                                    self._has_collections)
            if request:
                self._submit_write(request)

    @_ui_guard('Rename selected')
    def UIe_rename(self, sender, args):
        ticked = self._ticked_in_order()
        if ticked and self._can_write():
            import ssn_actions
            specs = [spec for spec in self._parameters if spec['key'] in self._loaded_params]
            edits = ssn_actions.rename_edits(self, [row.data for row in ticked], self._all_data,
                                             self._has_collections, specs)
            if edits:
                # Same path as typed edits: one renumber method, and a refused one stays red.
                self._stage_all(edits)
                self._revalidate()
                self._refresh_view()
                self._send_staged([(sid, field) for sid, field, unused in edits])

    @_ui_guard('Delete')
    def UIe_delete(self, sender, args):
        ticked = self._ticked()
        if ticked and self._can_write():
            import ssn_actions
            request = ssn_actions.delete_request(self, [row.data for row in ticked])
            if request:
                self._submit_write(request)

    # ================================================================ footer: discard / preview / apply
    def _confirm(self, text):
        return MessageBox.Show(self, text, TOOL, MessageBoxButton.YesNo,
                               MessageBoxImage.Question) == MessageBoxResult.Yes

    @_ui_guard('Discard edits')
    def UIe_discard(self, sender, args):
        self._commit_active()
        if self._staged and not self._sent and self._confirm(
                u'Discard {0}? The model is not touched.'.format(counted(len(self._staged), 'staged change'))):
            self._staged, self._staged_from, self._problems, self._failed = {}, {}, {}, {}
            self._revalidate()
            self._refresh_view()
            self._set_message(u'Edits discarded')

    @_ui_guard('Preview changes')
    def UIe_preview(self, sender, args):
        self._open_preview()

    @_ui_guard('Apply')
    def UIe_apply(self, sender, args):
        self._open_preview()  # Apply always goes through the preview first.

    def _preview_items(self):
        items = []
        order = dict((row.Id, index) for index, row in enumerate(self._visible))
        keys = sorted(self._staged, key=lambda k: (order.get(k[0], len(order)),
                                                   natural_sort_key(self._row_by_id[k[0]].data.get('number', u'')),
                                                   FIELD_LABELS.get(k[1], k[1])))
        for key in keys:
            sid, field = key
            row = self._row_by_id[sid]
            value = self._staged[key]
            spec = self._by_key.get(field) or {}
            blocks = row.data.get('title_blocks') or []
            if key in self._problems:
                kind, status = 'blocked', self._problems[key]
            elif field == 'title_block' and len(blocks) > 1:
                kind = 'confirm'
                status = u'Changes all {0} title blocks on this sheet — tick to confirm'.format(len(blocks))
            elif key in self._failed:
                kind, status = 'change', u'Retry — last Apply failed: {0}'.format(self._failed[key])
            else:
                kind, status = 'change', u'Ready'
            current = (self._original_display(row, field) if field in ('title_block', 'revisions')
                       else self._preview_text(row, field, self._original(row, field)))
            items.append({'key': key, 'number': visible_text(row.data.get('number', u'')),
                          'name': visible_text(row.data.get('name', u'')),
                          'field': FIELD_LABELS.get(field) or spec.get('label', field),
                          'current': current, 'new': self._preview_text(row, field, value),
                          'status': status, 'kind': kind})
        return items

    def _open_preview(self):
        self._commit_active()
        if not self._staged:
            return
        from ssn_preview import PreviewChangesDialog
        dialog = PreviewChangesDialog(self._preview_items(), self)
        dialog.ShowDialog()
        self._send_staged(dialog.result_keys or ())

    def _send_staged(self, keys):
        """Queue these staged edits for writing; blocked ones stay behind."""
        keys = [key for key in keys if key in self._staged and key not in self._problems]
        if not keys:
            return
        if not (self._idle() and not self._sent):
            self._set_message(u'Revit is busy — try Apply again in a moment')
            return
        self._sent = set(keys)
        # Each edit carries the value the grid had: ssn_apply refuses a cell changed in Revit since.
        self._submit_write(('apply', tuple((sid, field, self._staged[(sid, field)], self._value_staged_from(sid, field))
                                           for sid, field in keys)))
        self._update_buttons()

    def _value_staged_from(self, sid, field):
        value = self._staged_from.get((sid, field))
        return self._read_value(sid, field) if value is None else value

    def _read_value(self, sid, field):
        """The value as the last snapshot read it, in the snapshot's own form; None when it has none."""
        row = self._row_by_id.get(sid)
        if row is None:
            return None
        data = row.data
        if field in ('number', 'name'):
            return data.get(field)
        if field == 'title_block':
            return tuple(sorted(set(block['type_id'] for block in data.get('title_blocks') or [])))
        if field == 'revisions':
            return tuple(sorted(data.get('additional_revisions', [])))
        params = data.get('params', {})
        return params[field] if field in params else None

    # ================================================================ sets
    @_ui_guard('Sets')
    def UIe_sets_menu(self, sender, args):
        if not self._can_write():
            return
        ticked = len(self._ticked_sheets())
        has_sets = bool(self._sets_list)
        menu = self._new_menu()
        menu.Items.Add(self._menu_item(u'Create set from {0}…'.format(counted(ticked, 'ticked sheet')),
                                       self.UIe_set_create, enabled=ticked > 0))
        menu.Items.Add(self._menu_item(u'Add {0} to set…'.format(counted(ticked, 'ticked sheet')),
                                       self.UIe_set_add, enabled=ticked > 0 and has_sets))
        menu.Items.Add(self._menu_item(u'Remove {0} from set…'.format(counted(ticked, 'ticked sheet')),
                                       self.UIe_set_remove, enabled=ticked > 0 and has_sets))
        menu.Items.Add(Separator())
        menu.Items.Add(self._menu_item(u'Delete set…', self.UIe_set_delete, enabled=has_sets))
        self._open_menu(menu, self.UI_btn_sets, PlacementMode.Bottom)

    def _idle(self):
        return not (self._busy or self._pending or self._unresolved)

    @_ui_guard('Create set')
    def UIe_set_create(self, sender, args):
        ticked = self._ticked_sheets()
        if not ticked or not self._idle():
            return
        dialog = SaveSetDialog(len(ticked), [s['name'] for s in self._sets_list], self)
        dialog.ShowDialog()
        if dialog.result_name:
            self._submit_write(('set_create', dialog.result_name,
                                tuple(row.Id for row in ticked), dialog.result_overwrite))

    @_ui_guard('Add to set')
    def UIe_set_add(self, sender, args):
        self._pick_and_submit('add', 'set_add')

    @_ui_guard('Remove from set')
    def UIe_set_remove(self, sender, args):
        self._pick_and_submit('remove', 'set_remove')

    @_ui_guard('Delete set')
    def UIe_set_delete(self, sender, args):
        self._pick_and_submit('delete', 'set_delete')

    def _pick_and_submit(self, mode, action):
        ticked = self._ticked_sheets()
        if not self._idle() or (mode != 'delete' and not ticked):
            return
        dialog = PickSetDialog(self._sets_list, mode, [row.Id for row in ticked], self)
        dialog.ShowDialog()
        target = dialog.result_set
        if target is None:
            return
        if mode == 'delete':
            self._submit_write((action, target['id']))
        else:
            self._submit_write((action, target['id'], tuple(row.Id for row in ticked)))

    # ================================================================ lifetime
    def UIe_lifetime_tick(self, sender, args):
        generation = envvars.get_pyrevit_env_var(envvars.SESSIONUUID_ENVVAR)
        if generation != self.generation:
            self.close_for_context(u'pyRevit Reload — Sheet Studio closed')

    def close_for_context(self, message):
        if self._export_locked:
            return  # Never under a running export; the handler checks again when it ends.
        self._set_message(message)
        self._allow_close = True  # Mandatory lifecycle close; never delay a document switch.
        self.Close()

    def UIe_closing(self, sender, args):
        if self._allow_close:
            return
        if self._busy:  # only accepted work blocks closing; dispose() drops a refused request
            args.Cancel = True
            self._set_message(u'Wait for the Revit operation to finish before closing.')
            return
        try:
            self._commit_active()
            if self._staged and not self._confirm(u'Close Sheet Studio and discard {0}?'.format(
                    counted(len(self._staged), 'staged change'))):
                args.Cancel = True
        except Exception as ex:
            report_error('Close', ex, self.handler.output, TOOL)  # Never trap the user in the window.

    def UIe_closed(self, sender, args):
        if self.closed:
            return
        self.closed = True
        self._search_timer.Stop()
        self._lifetime_timer.Stop()
        self._search_timer.Tick -= self.UIe_search_tick
        self._lifetime_timer.Tick -= self.UIe_lifetime_tick
        self.Closing -= self.UIe_closing
        self.Closed -= self.UIe_closed
        self.UI_sheets_grid.RemoveHandler(ToggleButton.ClickEvent, self._tick_delegate)
        self.UI_sheets_grid.PreviewMouseRightButtonUp -= self.UIe_grid_right_click
        self.PreviewKeyDown -= self.UIe_window_key
        self._header_tick.Click -= self.UIe_tick_all
        if self._export_page is not None:
            self._export_page.dispose()
        if self._revisions_page is not None:
            self._revisions_page.dispose()
        self._link_bar.dispose()
        self._excel.dispose()
        self.handler.dispose()
        ssn_session.release(AppDomain.CurrentDomain, self)
        self._rows, self._visible = [], []
        self.UI_sheets_grid.ItemsSource = None


# ==================================================================== dialogs
# Detached modal dialogs: no Revit access. Their results become queued requests.

class SaveSetDialog(OABaseWindow):
    def __init__(self, ticked_count, existing_names, owner):
        self._existing = [text_type(n).strip().lower() for n in existing_names]
        self.result_name = None
        self.result_overwrite = False
        wpf.LoadComponent(self, os.path.join(HERE, 'SaveSetUI.xaml'))
        OABaseWindow.__init__(self)
        self.Owner = owner
        self.UI_scope.Text = u'Save {0} as a new View/Sheet Set'.format(counted(ticked_count, 'ticked sheet'))
        self._validate()
        self.Loaded += self.UIe_loaded

    def UIe_loaded(self, sender, args):
        self.UI_set_name.Focus()

    def _validate(self):
        name = self.UI_set_name.Text.strip()
        error = validate_set_name(name) if name else u''
        duplicate = bool(name) and not error and name.lower() in self._existing
        replace = bool(self.UI_replace_existing.IsChecked)
        self.UI_replace_existing.Visibility = Visibility.Visible if duplicate else Visibility.Collapsed
        if duplicate:
            error = (u'A set named "{0}" exists; its sheets will be replaced.'.format(name) if replace
                     else u'A set named "{0}" already exists. Tick below to replace it.'.format(name))
        self.UI_validation_error.Text = error
        self.UI_validation_error.Visibility = Visibility.Visible if error else Visibility.Collapsed
        self.UI_btn_save.IsEnabled = bool(name) and not validate_set_name(name) and (not duplicate or replace)

    def UIe_set_name_changed(self, sender, args):
        self.UI_replace_existing.IsChecked = False  # The answer was about the other name.
        self._validate()

    def UIe_replace_checked(self, sender, args):
        self._validate()

    def UIe_btn_save(self, sender, args):
        if self.UI_btn_save.IsEnabled:
            self.result_name = self.UI_set_name.Text.strip()
            self.result_overwrite = bool(self.UI_replace_existing.IsChecked)
            self.Close()

    def UIe_btn_cancel(self, sender, args):
        self.Close()


class PickSetDialog(OABaseWindow):
    TEXT = {
        'add': ('Add to View/Sheet Set', u'Add {0} to a set', 'Add to set',
                u'{0} of the ticked sheets are already in this set.'),
        'remove': ('Remove from View/Sheet Set', u'Remove {0} from a set', 'Remove from set',
                   u'{0} of the ticked sheets are in this set and will be removed.'),
        'delete': ('Delete View/Sheet Set', u'Choose the set to delete', 'Delete set',
                   u'Deletes the set only. Its sheets and views stay in the model.'),
    }

    def __init__(self, sets_list, mode, ticked_ids, owner):
        self._sets = list(sets_list)
        self._mode = mode
        self._ticked = set(ticked_ids)
        self.result_set = None
        wpf.LoadComponent(self, os.path.join(HERE, 'PickSetUI.xaml'))
        OABaseWindow.__init__(self)
        self.Owner = owner
        title, scope, action, unused = self.TEXT[mode]
        self.UI_title.Text = title
        self.UI_scope.Text = scope.format(counted(len(self._ticked), 'ticked sheet'))
        self.UI_btn_action.Content = action
        if mode == 'delete':
            self.UI_btn_action.SetResourceReference(self.UI_btn_action.StyleProperty, 'BrandDangerButton')
        for item in self._sets:
            self.UI_set_choice.Items.Add(u'{0}  ({1})'.format(item['name'], counted(len(item['member_ids']), 'member')))
        self.UI_btn_action.IsEnabled = bool(self._sets)
        if self._sets:
            self.UI_set_choice.SelectedIndex = 0
        else:
            self.UI_confirm_message.Text = u'No View/Sheet Sets in this model.'

    def UIe_set_selected(self, sender, args):
        index = self.UI_set_choice.SelectedIndex
        if index < 0:
            return
        template = self.TEXT[self._mode][3]
        if self._mode == 'delete':
            self.UI_confirm_message.Text = template
        else:
            inside = len(self._ticked & set(self._sets[index]['member_ids']))
            self.UI_confirm_message.Text = template.format(inside)

    def UIe_btn_action(self, sender, args):
        index = self.UI_set_choice.SelectedIndex
        if 0 <= index < len(self._sets):
            self.result_set = self._sets[index]
            self.Close()

    def UIe_btn_cancel(self, sender, args):
        self.Close()
