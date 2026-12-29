# -*- coding: utf-8 -*-
"""The New sheets window, also used to convert placeholders. No Revit access and no writes.

The list on the right is exactly what will be made: rows with a problem say why and
are left out. ssn_new_plan decides; ssn_new_writes checks the rows again and writes.
"""
import json
import os

from pyrevit import script  # noqa: F401 -- must precede wpf
import clr
clr.AddReference('PresentationFramework')
from Microsoft.Win32 import OpenFileDialog, SaveFileDialog
from System import Action
from System.Collections.ObjectModel import ObservableCollection
from System.Windows import GridLength, GridUnitType, HorizontalAlignment, Visibility
from System.Windows.Controls import CheckBox, DataGridEditAction, DataGridEditingUnit

from bainona.grid_ticks import enable_range_tick
from bainona.sheet_studio_logic import counted, natural_sort_key, visible_text
from bainona.xlsx_core import WorksheetSpec, read_sheet_names, read_workbook, write_workbook
from ssn_actions import _ActionDialog, _load, _whole
from ssn_window import _ui_guard
import ssn_new_plan as plan

try:
    text_type = unicode
except NameError:
    text_type = str

TITLES = {'blank': u'New blank sheets', 'template': u'New sheets from a template sheet', 'levels': u'New sheets by level',
          'views': u'New sheets from views', 'excel': u'New sheets from an Excel list',
          'placeholders': u'New placeholders', 'convert': u'Convert placeholders to sheets'}
VIEW_MODES = (('empty', u'Leave them out'), ('views', u'Copy without detailing'), ('detailing', u'Copy with detailing'),
              ('dependent', u'Copy as dependent views'))
EMPTY = {'levels': u'Tick levels on the left.', 'views': u'Tick views on the left.', 'excel': u'Choose an Excel file.',
         'template': u'Choose a template sheet.'}
NO_TEMPLATE, ALL_TYPES = u'(No template sheet)', u'All types'


class PickRow(object):
    """A level or a view that can be ticked."""

    def __init__(self, data, detail):
        self.data = data
        self.Id = data['id']
        self.Name, self.Detail = visible_text(data['name']), detail
        self.IsSelected = False
        self.search = u' '.join((self.Name, detail)).lower()


class PlanRow(object):
    def __init__(self, item, title_block, views):
        self.Key = item['key']
        self.Number, self.Name = visible_text(item['number']), visible_text(item['name'])
        self.TitleBlock, self.Views = title_block, views
        self.Reason, self.IsBlocked = item['reason'], bool(item['reason'])


def _show(parts):
    for part, shown in parts:
        part.Visibility = Visibility.Visible if shown else Visibility.Collapsed


class NewSheetsDialog(_ActionDialog):
    """data: rows (every sheet), types, levels, views, has_collections, placeholders (rows to convert)."""

    def __init__(self, source, data, owner):
        self.result = None
        self.handler = owner.handler  # For _ui_guard.
        self._filling = True
        self.source, self._data = source, data
        self._types = list(data['types'])
        self._labels = dict((item['id'], item['label']) for item in self._types)
        self._labels.update({None: u'(None)', 'template': u'As the template'})
        self._views = list(data.get('views') or ())
        self._view_names = dict((view['id'], view['name']) for view in self._views)
        self._templates = [row for row in data['rows'] if not row.get('is_placeholder')]
        self._typed, self._planned, self._excel, self._pick = {}, [], [], []
        _load(self, 'NewSheetsNextUI.xaml', owner)
        self._setup()
        self._filling = False
        self._refresh()
        self.Loaded += self.UIe_loaded

    def _set_message(self, text):
        self._show_error(text)  # For _ui_guard.

    # ================================================================ set up
    def _setup(self):
        source = self.source
        picks, layout = source in ('levels', 'views'), source != 'placeholders'
        numbers = source not in ('excel', 'convert')
        self.UI_title.Text = self.Title = TITLES[source]
        _show(((self.UI_panel_list, picks), (self.UI_panel_search, source == 'views'),
               (self.UI_panel_each, source == 'views'), (self.UI_panel_excel, source == 'excel'),
               (self.UI_panel_numbers, numbers), (self.UI_panel_count, not picks), (self.UI_panel_layout, layout),
               (self.UI_panel_mode, source in ('template', 'convert')), (self.UI_values, source != 'convert'),
               (self.UI_slots_note, source in ('views', 'excel')), (self.UI_token, picks),
               (self.UI_placeholder_note, not layout), (self.UI_rows_hint, source != 'convert')))
        self.UI_row_list.Height = GridLength(1, GridUnitType.Star) if picks else GridLength(0)
        if picks:
            self.UI_col_count.Width = GridLength(0)
        else:
            self.UI_col_token.Width = GridLength(0)
        self.UI_rows.Columns[2].Visibility = Visibility.Visible if layout else Visibility.Collapsed
        self.UI_rows.Columns[3].Visibility = (Visibility.Visible if source in ('views', 'excel') else
                                              Visibility.Collapsed)
        self.UI_rows.IsReadOnly = source == 'convert'
        if source in ('placeholders', 'convert'):
            self.UI_rows_title.Text = u'Placeholders to {0}'.format('convert' if source == 'convert' else 'create')
        self._collection = ObservableCollection[PlanRow]()
        self.UI_rows.ItemsSource = self._collection
        self.UI_count.Text, self.UI_step.Text = u'1', u'1'
        self.UI_start.Text = plan.free_number(u'A-101', self._data['rows'])
        self.UI_name.Text = plan.DEFAULT_NAMES.get(source, u'')
        self.UI_token.ItemsSource = [u'Insert value'] + [
            u'{' + name + u'}' for name in plan.NAME_TOKENS.get(source, ()) + ('Sheet Number', '#')]
        self.UI_token.SelectedIndex = 0
        first = u'Choose a sheet' if source == 'template' else NO_TEMPLATE
        self.UI_template.ItemsSource = [first] + [
            visible_text(u'{0} - {1}'.format(row['number'], row['name'])) for row in self._templates]
        self.UI_template.SelectedIndex = 0
        self.UI_template_title.Text = u'Template sheet' if source == 'template' else u'Template sheet (optional)'
        self.UI_mode.ItemsSource = [label for unused, label in VIEW_MODES]
        self.UI_mode.SelectedIndex = 0
        self._show_template()
        if picks:
            self._setup_list()

    def _setup_list(self):
        levels = self.source == 'levels'
        if levels:
            self._pick = [PickRow(level, level['elevation_text']) for level in self._data['levels']]
        else:
            # A view that is on a sheet already can only go on another one when Revit allows it twice.
            self._pick = [PickRow(view, view['type']) for view in self._views if view['again'] or not view['sheets']]
            self.UI_list.Columns[2].Header = u'Type'
            self.UI_type.ItemsSource = [ALL_TYPES] + sorted(set(row.Detail for row in self._pick))
            self.UI_type.SelectedIndex = 0
        self.UI_list_title.Text = u'Levels' if levels else u'Views not on a sheet yet, legends and schedules'
        self._shown = ObservableCollection[PickRow]()
        self.UI_list.ItemsSource = self._shown
        self._header_tick = CheckBox()
        self._header_tick.ToolTip = 'Tick / untick everything shown'
        self._header_tick.HorizontalAlignment = HorizontalAlignment.Center
        self._header_tick.Click += self.UIe_tick_all
        self.UI_list.Columns[0].Header = self._header_tick
        enable_range_tick(self.UI_list, is_ticked=lambda row: row.IsSelected, set_ticked=self._set_ticks,
                          tick_column=self.UI_list.Columns[0])
        self._show_list()

    def UIe_loaded(self, sender, args):
        target = {'views': self.UI_search, 'levels': self.UI_list, 'excel': self.UI_btn_browse,
                  'template': self.UI_template, 'convert': self.UI_title_block}.get(self.source, self.UI_start)
        target.Focus()

    # ================================================================ the list of levels or views
    def _show_list(self):
        words = self.UI_search.Text.lower().split()
        kind = self.UI_type.SelectedItem if self.UI_type.SelectedIndex > 0 else None
        self._shown.Clear()
        for row in self._pick:
            if (kind is None or row.Detail == kind) and all(word in row.search for word in words):
                self._shown.Add(row)
        self.UI_list_empty.Text = (u'Nothing matches the search.' if self._pick else
                                   u'This model has no levels.' if self.source == 'levels' else
                                   u'Every view in this model is on a sheet already.')
        _show(((self.UI_list_empty, not self._shown.Count), (self.UI_search_hint, not self.UI_search.Text)))
        self._show_ticks()

    def _show_ticks(self):
        shown = list(self._shown)
        ticked = sum(1 for row in shown if row.IsSelected)
        self._header_tick.IsChecked = False if not ticked else True if ticked == len(shown) else None
        self.UI_list_count.Text = u'{0} ticked'.format(sum(1 for row in self._pick if row.IsSelected))

    def _set_ticks(self, rows, value):
        for row in rows:
            row.IsSelected = bool(value)
        self.UI_list.Items.Refresh()
        self._show_ticks()
        self._refresh()

    @_ui_guard('Tick all')
    def UIe_tick_all(self, sender, args):
        shown = list(self._shown)
        if shown:
            self._set_ticks(shown, not all(row.IsSelected for row in shown))
        else:
            self._header_tick.IsChecked = False

    @_ui_guard('Search views')
    def UIe_list_filter(self, sender, args):
        if not self._filling:
            self._show_list()

    # ================================================================ settings
    def _template_id(self):
        index = self.UI_template.SelectedIndex
        return self._templates[index - 1]['id'] if index > 0 else None

    def _show_template(self):
        """The title block list starts with the template's own one while a template is chosen."""
        chosen = self._template_id() is not None
        self._block_ids = ['template' if chosen else None] + [item['id'] for item in self._types]
        self.UI_title_block.ItemsSource = [
            u'As on the template sheet' if chosen else self._labels[None]] + [item['label'] for item in self._types]
        usual = plan.most_used_title_block(self._data['rows'], self._types)
        self.UI_title_block.SelectedIndex = 0 if chosen else self._block_ids.index(usual)
        _show(((self.UI_panel_copy, chosen),))

    @_ui_guard('Template sheet')
    def UIe_template_changed(self, sender, args):
        if self._filling:
            return
        self._filling = True
        try:
            self._show_template()
        finally:
            self._filling = False
        self._refresh()

    @_ui_guard('Insert value')
    def UIe_token(self, sender, args):
        if self._filling or self.UI_token.SelectedIndex < 1:
            return
        self.UI_name.SelectedText = self.UI_token.SelectedItem
        self.UI_name.CaretIndex = self.UI_name.SelectionStart + self.UI_name.SelectionLength
        self.UI_token.SelectedIndex = 0
        self.UI_name.Focus()

    @_ui_guard('New sheets')
    def UIe_changed(self, sender, args):
        if not self._filling:
            self._refresh()

    # ================================================================ Excel
    @_ui_guard('Excel list')
    def UIe_browse(self, sender, args):
        dialog = OpenFileDialog()
        dialog.Filter = 'Excel workbook (*.xlsx)|*.xlsx'
        if dialog.ShowDialog(self):
            self._read_excel(dialog.FileName)

    def _read_excel(self, path):
        self._typed, self._excel = {}, []
        self.UI_path.Text = path
        try:
            tab, rows = plan.table_rows(read_workbook(path), read_sheet_names(path))
            self._excel = plan.excel_items(rows, self._types, self._views)
            self.UI_excel_info.Text = u'{0} in the tab "{1}"'.format(counted(len(rows), 'row'), tab)
        except Exception as ex:
            self.UI_excel_info.Text = u'This file cannot be used. {0}'.format(ex)
        self._refresh()

    @_ui_guard('Empty list')
    def UIe_blank_list(self, sender, args):
        dialog = SaveFileDialog()
        dialog.Filter = 'Excel workbook (*.xlsx)|*.xlsx'
        dialog.FileName = 'Sheet list.xlsx'
        if dialog.ShowDialog(self):
            write_workbook(dialog.FileName, [WorksheetSpec('Sheets', headers=plan.TEMPLATE_HEADERS, rows=[],
                                                           column_widths={0: 18, 1: 40, 2: 40, 3: 60})])
            self.UI_excel_info.Text = u'Saved: {0}'.format(dialog.FileName)

    # ================================================================ the plan
    def _items(self):
        """(items, what is wrong with the settings)."""
        source = self.source
        if source == 'excel':
            return self._excel, u''
        step = _whole(self.UI_step.Text, 1, 1000)
        if step is None:
            return [], u'Enter a step from 1 to 1000.'
        if source in ('levels', 'views'):
            chosen = [row.data for row in self._pick if row.IsSelected]
            if len(chosen) > plan.MAX_ROWS:
                return [], u'Tick at most {0}.'.format(plan.MAX_ROWS)
            return (plan.level_items(chosen) if source == 'levels' else
                    plan.view_items(chosen, bool(self.UI_one_each.IsChecked))), u''
        count = _whole(self.UI_count.Text, 1, 200)
        if count is None:
            return [], u'Enter how many, from 1 to 200.'
        if source == 'template' and self._template_id() is None:
            return [], u''
        return plan.count_items(count), u''

    def _title_block(self):
        return self._block_ids[max(0, self.UI_title_block.SelectedIndex)] if self.source != 'placeholders' else None

    def _refresh(self):
        if self.source == 'convert':
            block, wrong = self._title_block(), u''
            self._planned = [{'key': row['id'], 'number': row['number'], 'name': row['name'], 'title_block': block,
                              'view_ids': [], 'reason': u''} for row in self._data['placeholders']]
        else:
            items, wrong = self._items()
            options = {'start': self.UI_start.Text, 'step': _whole(self.UI_step.Text, 1, 1000) or 1,
                       'name': self.UI_name.Text, 'title_block': self._title_block()}
            self._planned = plan.plan_rows(items, options, self._data['rows'], self._data['has_collections'],
                                           self._views, self._typed)
        self._collection.Clear()
        for item in self._planned:
            names = u', '.join(self._view_names.get(vid, u'?') for vid in item['view_ids'])
            self._collection.Add(PlanRow(item, self._labels.get(item['title_block'], u'?'), visible_text(names) or u'—'))
        ready, left = len(self._ready()), sum(1 for item in self._planned if item['reason'])
        self._show_error(wrong or (u'{0} with a problem will be left out.'.format(counted(left, 'row')) if left else u''))
        self.UI_rows_empty.Text = u'' if self._planned or wrong else EMPTY.get(self.source, u'')
        noun = 'placeholder' if self.source in ('placeholders', 'convert') else 'sheet'
        verb = u'Convert' if self.source == 'convert' else u'Create'
        self.UI_btn_create.Content = u'{0} {1}'.format(verb, counted(ready, noun))
        self.UI_btn_create.IsEnabled = bool(ready) and not wrong

    def _ready(self):
        return [item for item in self._planned if not item['reason']]

    @_ui_guard('Edit')
    def UIe_row_edited(self, sender, args):
        if args.EditAction != DataGridEditAction.Commit:
            return
        field = 'number' if args.Column.DisplayIndex == 0 else 'name'
        text, row = args.EditingElement.Text, args.Row.Item
        if text == (row.Number if field == 'number' else row.Name):
            return
        if field == 'number' and not text.strip():
            self._typed.pop((row.Key, field), None)  # Back to the automatic number.
        else:
            self._typed[(row.Key, field)] = text
        # The grid is still closing the cell: show the new plan right after that.
        self.Dispatcher.BeginInvoke(Action(self._after_edit))

    def _after_edit(self):
        if self.IsVisible:
            self._refresh()

    @_ui_guard('Create')
    def UIe_create(self, sender, args):
        before = len(self._ready())
        typed = dict(self._typed)
        self.UI_rows.CommitEdit(DataGridEditingUnit.Row, True)
        if self._typed != typed:
            self._refresh()
            if len(self._ready()) != before:
                return  # What was typed last changed the list: show it before writing.
        rows = self._ready()
        if not rows or not self.UI_btn_create.IsEnabled:
            return
        template = self._template_id() if self.source != 'placeholders' else None
        payload = {'kind': self.source, 'title_block': self._title_block(), 'template_id': template,
                   'mode': VIEW_MODES[max(0, self.UI_mode.SelectedIndex)][0] if self.source in ('template', 'convert')
                   else 'empty',
                   'legends': bool(self.UI_legends.IsChecked), 'schedules': bool(self.UI_schedules.IsChecked),
                   'values': bool(self.UI_values.IsChecked) and self.source != 'convert',
                   'rows': [dict((name, item[name]) for name in ('key', 'number', 'name', 'title_block', 'view_ids'))
                            for item in rows]}
        # IronPython: the default ASCII mode fails on letters like é.
        self.result = ('convert' if self.source == 'convert' else 'new_sheets', json.dumps(payload, ensure_ascii=False))
        self.Close()


def ask(owner, source, data):
    dialog = NewSheetsDialog(source, data, owner)
    dialog.ShowDialog()
    return dialog.result


def view_choices(views, type_name):
    """Views from ssn_export_plan.place_views -> what the planner and this window need."""
    return sorted(({'id': view['id'], 'name': view['name'], 'type': type_name(view['view_type']),
                    'again': bool(view.get('is_schedule')) or view['view_type'] == 'Legend',
                    'sheets': [number for number in view['number'].split(u', ') if number]} for view in views),
                  key=lambda view: (natural_sort_key(view['type']), natural_sort_key(view['name']), view['id']))
