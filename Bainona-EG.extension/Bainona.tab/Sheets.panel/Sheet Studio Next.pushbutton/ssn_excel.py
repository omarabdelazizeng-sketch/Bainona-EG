# -*- coding: utf-8 -*-
"""The Excel button of the Sheets page: link a workbook, export the sheet list, import it back. No Revit access.

Import puts the changed values in the grid as waiting edits, like values typed there:
the same checks, Preview changes and Apply. The file itself is described in ssn_excel_plan.
"""
import os
import time

from pyrevit import script  # noqa: F401 -- must precede wpf
import clr
clr.AddReference('PresentationFramework')
from Microsoft.Win32 import OpenFileDialog, SaveFileDialog
from System import Action
from System.Collections.ObjectModel import ObservableCollection
from System.Windows import RoutedEventHandler
from System.Windows.Controls import Separator
from System.Windows.Controls.Primitives import PlacementMode, ToggleButton

from bainona.grid_ticks import enable_range_tick
from bainona.name_tokens import sanitize_filename
from bainona.sheet_studio_logic import counted, visible_text
from ssn_actions import _ActionDialog, _load
from ssn_window import WAIT_FOR_EDITS, _ui_guard
import ssn_excel_plan as plan

FILTER = 'Excel workbook (*.xlsx)|*.xlsx'
# Grid column -> its key in the file, for the columns that are not parameters.
FIXED = (('Number', 'number'), ('Name', 'name'), ('TitleBlock', 'title_block'), ('Revisions', 'revisions'),
         ('CurrentRevision', 'current_revision'), ('RevisionDate', 'revision_date'), ('Views', 'views'))
ATTRIBUTES = dict((key, name) for name, key in FIXED)
READ_ONLY = ('revisions', 'current_revision', 'revision_date', 'views')


class ExcelMenu(object):
    def __init__(self, window):
        self.window, self.handler = window, window.handler  # handler: for _ui_guard.
        self._waiting = None  # A file that was read, until the sheets are read again.
        self._reading = False
        self._template = None  # ssn_template.TemplateExport, made on first use.
        self._tip = window.UI_btn_excel.ToolTip
        window.UI_btn_excel.Click += self.UIe_menu

    def dispose(self):
        self.window.UI_btn_excel.Click -= self.UIe_menu

    def _set_message(self, text):
        self.window._set_message(text)

    def update_controls(self):
        window = self.window
        busy = self._reading or (self._template is not None and self._template.busy)
        window.UI_btn_excel.IsEnabled = (window._idle() and window._loaded_once and not busy
                                         and not window._link_bar._busy and not window._staged)
        window.UI_btn_excel.ToolTip = WAIT_FOR_EDITS if window._staged else self._tip

    @_ui_guard('Excel')
    def UIe_menu(self, sender, args):
        window = self.window
        if not window._can_write():
            return
        menu = window._new_menu()
        if window._link_bar.link is None:
            menu.Items.Add(window._menu_item(u'Link a workbook…', self.UIe_link))
            menu.Items.Add(Separator())
        rows, ticked = self._rows()
        label = u'Export {0} {1}…'.format(u'the ticked' if ticked else u'the shown', counted(len(rows), 'row'))
        menu.Items.Add(window._menu_item(label, self.UIe_export, enabled=bool(rows)))
        menu.Items.Add(window._menu_item(label[:-1] + u' into a template…', self.UIe_template, enabled=bool(rows)))
        menu.Items.Add(window._menu_item(u'Import an exported list…', self.UIe_import))
        window._open_menu(menu, window.UI_btn_excel, PlacementMode.Bottom)

    def UIe_link(self, sender, args):
        self.window._link_bar.UIe_settings(sender, args)

    # ---------------------------------------------------------------- into a template (ssn_template)
    @_ui_guard('Export into a template')
    def UIe_template(self, sender, args):
        if self._template is None:
            from ssn_template import TemplateExport  # Here: the window opens even if that part fails to load.
            self._template = TemplateExport(self)
        self._template.open_dialog()

    def on_template(self, kind, data):
        if self._template is not None:
            self._template.on_reply(kind, data)

    # ---------------------------------------------------------------- values
    def _rows(self):
        """(rows to export in the order shown, True when they are the ticked ones)."""
        ticked = self.window._ticked_in_order()
        return (ticked, True) if ticked else (list(self.window._visible), False)

    def _columns(self):
        """The columns shown now; number and name always."""
        window = self.window
        found = [{'key': key, 'label': text(window._fixed_columns[name].Header), 'readonly': key in READ_ONLY,
                  'options': [item['label'] for item in window._tb_types] if key == 'title_block' else []}
                 for name, key in FIXED if name not in window._hidden_fixed]
        for key in window._shown_params:
            if key in window._loaded_params:
                spec = window._by_key[key]
                found.append({'key': key, 'label': spec['label'], 'readonly': bool(spec.get('readonly')),
                              'options': [u'Yes', u'No'] if spec.get('is_yesno') else []})
        return found

    def _value(self, row, key):
        """As Revit has it: raw number and name, the shown text for everything built from elements."""
        if key in ('title_block', 'revisions'):
            return self.window._original_display(row, key)
        if key in READ_ONLY:
            return getattr(row, ATTRIBUTES[key])
        return self.window._original(row, key)

    def _detached(self, row, keys):
        window = self.window
        return {'id': row.Id, 'unique_id': row.data['unique_id'], 'number': row.Number,
                'values': dict((key, self._value(row, key)) for key in keys),
                'readonly': set(key for key in keys if key in READ_ONLY or not window._editable(row, key))}

    # ---------------------------------------------------------------- export
    @_ui_guard('Export to Excel')
    def UIe_export(self, sender, args):
        window = self.window
        rows, ticked = self._rows()
        if not rows or not window._can_write():
            return
        dialog = SaveFileDialog()
        dialog.Title = 'Export the sheet list'
        dialog.Filter = FILTER
        dialog.FileName = u'{0} Sheets {1}.xlsx'.format(sanitize_filename(self.handler.title, replacement='_'),
                                                        time.strftime('%Y-%m-%d'))
        if dialog.ShowDialog(window):
            self.export_to(dialog.FileName)

    def export_to(self, path):
        window = self.window
        rows, ticked = self._rows()
        columns = self._columns()
        keys = [column['key'] for column in columns]
        try:
            plan.write(path, columns, [self._detached(row, keys) for row in rows], self.handler.title,
                       time.strftime('%d/%m/%Y %H:%M'))
        except plan.ReadError as ex:
            self._set_message(text(ex))
            return
        window._settled = u'Exported {0} and {1} to {2}'.format(
            counted(len(rows), 'ticked row' if ticked else 'row'), counted(len(columns), 'column'), path)
        self._set_message(window._settled)
        if window._confirm(u'Exported {0} to "{1}".\n\nOpen it in Excel now?'.format(
                counted(len(rows), 'row'), os.path.basename(path))):
            os.startfile(path)

    # ---------------------------------------------------------------- import
    @_ui_guard('Import from Excel')
    def UIe_import(self, sender, args):
        if not self.window._can_write():
            return
        dialog = OpenFileDialog()
        dialog.Title = 'Import a sheet list exported by Sheet Studio'
        dialog.Filter = FILTER
        if dialog.ShowDialog(self.window):
            self.import_from(dialog.FileName)

    def import_from(self, path):
        """Read the file off the UI thread, then the sheets again, then show what differs."""
        self._reading = True
        self.update_controls()
        self._set_message(u'Reading the workbook…')
        self.window._link_bar._background(lambda: plan.read(path), lambda data, error: self._on_file(path, data, error))

    @_ui_guard('Import from Excel')
    def _on_file(self, path, data, error):
        window = self.window
        self._reading = False
        if error or not window._can_write():
            self.update_controls()
            self._set_message(error or u'The import was stopped: something else changed meanwhile. Import again.')
            return
        aliases = dict((window._edit_keys[key], key) for key in ('number', 'name') if window._edit_keys.get(key))
        aliases['title_block_type'] = 'title_block'
        data = plan.with_aliases(data, aliases)
        wanted = plan.edited_keys(data)
        if not wanted:
            self.update_controls()
            self._set_message(u'Nothing to import: no cell was changed in {0} since it was exported'.format(
                os.path.basename(path)))
            return
        # Changed columns are shown, so the waiting edits can be seen; their values come with this read.
        window._shown_params.extend(key for key in wanted if key in window._by_key and key not in window._shown_params)
        hidden = [name for name, key in FIXED if key in wanted and name in window._hidden_fixed]
        if hidden:
            window._hidden_fixed = [name for name in window._hidden_fixed if name not in hidden]
            window._apply_fixed_visibility()
        self._waiting = (path, data)
        window.load()

    def on_snapshot(self):
        waiting, self._waiting = self._waiting, None
        if waiting:  # Not from here: Revit is still waiting for this call to return.
            self.window.Dispatcher.BeginInvoke(Action(lambda: self._show(*waiting)))

    def on_error(self):
        self._waiting = None
        if self._template is not None:
            self._template.on_error()

    @_ui_guard('Import from Excel')
    def _show(self, path, data):
        window = self.window
        if window.closed or not window._can_write():
            return
        fixed = set(key for unused, key in FIXED)
        known = [key for key in data['keys'] if key in fixed or key in window._by_key]
        sheets = dict((row.data['unique_id'], self._detached(row, known)) for row in window._rows)

        def convert(sheet, key, value):
            row = window._row_by_id[sheet['id']]
            staged = window._from_text(key, value)
            return None if window._same(row, key, staged) else staged
        try:
            items = plan.compare(data, sheets, convert, known)
        except plan.ReadError as ex:
            self._set_message(text(ex))
            return
        if not items:
            self._set_message(u'Nothing to import: Revit already has these values')
            return
        dialog = ImportDialog(window, items, path, data)
        dialog.ShowDialog()
        if dialog.result:
            self.stage(dialog.result)

    def stage(self, items):
        window = self.window
        window._staged.update(dict(((item['id'], item['field']), item['value']) for item in items))
        window._revalidate()
        window._refresh_view()
        window._update_status()
        self._set_message(u'{0} from Excel in the grid, in blue. Nothing is in Revit yet: press Preview changes'.format(
            counted(len(items), 'change')))


def text(value):
    return u'{0}'.format(value)


# ==================================================================== what the file changes
class ImportRow(object):
    WORDS = {plan.READY: u'Ready', plan.ASK: u'Check', plan.PROBLEM: u'Not used'}

    def __init__(self, item):
        self.item = item
        self.Kind, self.What = item['kind'], self.WORDS[item['kind']]
        self.CanSelect, self.IsSelected = item['kind'] != plan.PROBLEM, item['tick']
        self.Number, self.Column = visible_text(item['number']), visible_text(item['label'])
        used = item['field'] is not None
        self.Now = visible_text(item['now']) or (u'(empty)' if used else u'')
        self.New = visible_text(item['new']) or (u'(empty)' if used else u'')
        self.Note = visible_text(item['note'])


class ImportDialog(_ActionDialog):
    def __init__(self, window, items, path, data):
        self.result = None
        self.handler = window.handler  # For _ui_guard.
        self._rows = [ImportRow(item) for item in items]
        _load(self, 'ExcelImportUI.xaml', window)
        self.UI_book.Text = u'{0} · exported {1}'.format(path, data['exported'] or u'(unknown)')
        kinds = [row.Kind for row in self._rows]
        parts = [counted(kinds.count(plan.READY), 'change') + u' ready']
        for kind, words in ((plan.ASK, u'to check'), (plan.PROBLEM, u'not used')):
            if kind in kinds:
                parts.append(u'{0} {1}'.format(kinds.count(kind), words))
        self.UI_summary.Text = u' · '.join(parts)
        notes = []
        if data['title'] and data['title'] != window.handler.title:
            notes.append(u'The file was exported from "{0}", this model is "{1}".'.format(
                data['title'], window.handler.title))
        if not data['has_base']:
            notes.append(u'The file is from the earlier Sheet Studio: a difference may be a change made in Excel, '
                         u'or a change made in Revit after the export.')
        self._show_error(u' '.join(notes))
        self._collection = ObservableCollection[ImportRow]()
        for row in self._rows:
            self._collection.Add(row)
        self.UI_grid.ItemsSource = self._collection
        self._tick_delegate = RoutedEventHandler(self.UIe_row_tick)
        self.UI_grid.AddHandler(ToggleButton.ClickEvent, self._tick_delegate)
        enable_range_tick(self.UI_grid, is_ticked=lambda row: row.IsSelected, set_ticked=self._set_ticks,
                          can_tick=lambda row: row.CanSelect, after=self._update)
        self._update()

    def _set_message(self, value):
        self._show_error(value)  # For _ui_guard.

    def _set_ticks(self, rows, value):
        for row in rows:
            if row.CanSelect:
                row.IsSelected = bool(value)
        self.UI_grid.Items.Refresh()

    def UIe_row_tick(self, sender, args):
        self._update()  # The TwoWay binding already wrote IsSelected.

    def _ticked(self):
        return [row for row in self._rows if row.IsSelected and row.CanSelect]

    def _update(self):
        count = len(self._ticked())
        self.UI_btn_ok.Content = u'Put {0} in the grid'.format(counted(count, 'change'))
        self.UI_btn_ok.IsEnabled = count > 0

    @_ui_guard('Tick')
    def UIe_tick_shown(self, sender, args):
        self._set_ticks(self._rows, sender.Tag == 'all')
        self._update()

    @_ui_guard('Import from Excel')
    def UIe_ok(self, sender, args):
        items = [row.item for row in self._ticked()]
        if items:
            self.result = items
            self.Close()
