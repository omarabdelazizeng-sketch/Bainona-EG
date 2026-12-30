# -*- coding: utf-8 -*-
"""The Excel link on the Sheets page: the bar, its settings and the sync preview. No Revit access.

Sync now = read the saved workbook (off the UI thread: an unreachable server must never
hold Revit), ask the handler for the sheets as they are now, compare, show the preview.
Nothing changes before Apply in the preview, and the workbook is never written.
"""
import json
import os
import time
import uuid

from pyrevit import script  # noqa: F401 -- must precede wpf
import clr
clr.AddReference('PresentationFramework')
from Microsoft.Win32 import OpenFileDialog
from System import Action
from System.Collections.ObjectModel import ObservableCollection
from System.Threading import ThreadPool, WaitCallback
from System.Windows import (MessageBox, MessageBoxButton, MessageBoxImage, MessageBoxResult, RoutedEventHandler,
                            Visibility)
from System.Windows.Controls import SelectionChangedEventHandler
from System.Windows.Controls.Primitives import Selector, ToggleButton
from System.Windows.Input import Cursors, Mouse

from bainona.grid_ticks import enable_range_tick
from bainona.sheet_studio_logic import counted, load_json, preference_path, save_json, visible_text
from ssn_actions import _ActionDialog, _load
from ssn_link_reader import Book, ReadError, stamp, to_unc
from ssn_new_plan import most_used_title_block
from ssn_window import WAIT_FOR_EDITS, _ui_guard
import ssn_link_logic as logic

TITLE = 'Sheet Studio'
NOT_USED = u'(not used)'
SEEN = 'excel_link_seen'

try:
    text_type = unicode
except NameError:
    text_type = str


def _show(part, shown):
    part.Visibility = Visibility.Visible if shown else Visibility.Collapsed


# ==================================================================== reading (any thread)
def link_rows(book, link):
    """The rows of the linked workbook, or an error the user can act on."""
    if link['kind'] == logic.TIDP:
        table = book.table(link['table'])
        if table is None:
            raise logic.LinkError(u'The workbook no longer has a table named "{0}".'.format(link['table']))
        return logic.tidp_rows(table)
    grid = book.grid(link['tab'])
    if grid is None:
        raise logic.LinkError(u'The workbook no longer has a tab named "{0}".'.format(link['tab']))
    return logic.list_rows(grid, link)


def read_source(path, link=None):
    """What the settings window needs: the TIDP rows when it is a TIDP, else the first useful tab."""
    book = Book(path)
    table = book.table(logic.TABLE)
    if table is not None:
        try:
            return {'path': path, 'book': book, 'tidp': logic.tidp_rows(table), 'tab': u'', 'grid': []}
        except logic.LinkError:
            pass  # A table with that name but other columns: an ordinary list.
    saved = link['tab'] if link and link['tab'] in book.tabs else None
    tab, grid = saved, book.grid(saved) if saved else []
    if not grid:
        for name in book.tabs:
            found = book.grid(name)
            if found and (not grid or logic.looks_like_list(found)):
                tab, grid = name, found
                if logic.looks_like_list(found):
                    break
    if not grid:
        raise ReadError(u'This workbook has no tab with values in it.')
    return {'path': path, 'book': book, 'tidp': None, 'tab': tab, 'grid': grid}


def _message(ex):
    if isinstance(ex, (logic.LinkError, ReadError)):
        return text_type(ex)
    return u'The workbook could not be read: {0}'.format(ex)


def _seen():
    seen = load_json(preference_path(SEEN), {})
    return seen if isinstance(seen, dict) else {}


# ==================================================================== the bar
class LinkBar(object):
    """Owns every link control of the window and the steps of a sync."""

    def __init__(self, window):
        self.window, self.handler = window, window.handler  # handler: for _ui_guard.
        self.link = None
        self._stamp = None  # Of the file as last looked at; '' = not reachable.
        self._busy = False
        self._checking = False
        self._waiting = None  # What the answer from the handler is for.
        self._tips = [(button, button.ToolTip) for button in (window.UI_btn_link, window.UI_btn_link_settings,
                                                              window.UI_btn_sync)]
        self._clicks = ((window.UI_btn_link, self.UIe_settings), (window.UI_btn_link_settings, self.UIe_settings),
                        (window.UI_btn_sync, self.UIe_sync))
        for button, handler in self._clicks:
            button.Click += handler

    def dispose(self):
        for button, handler in self._clicks:
            button.Click -= handler

    def _set_message(self, text):
        self.window._set_message(text)

    # ---------------------------------------------------------------- state
    def on_snapshot(self, data):
        link = data.get('link')
        if link is None or self.link is None or link['path'] != self.link['path']:
            self._stamp = None
        self.link = link
        self._show_state()
        if link is not None and not self._checking:
            self._checking = True
            self._background(lambda: stamp(link['path']), self._on_stamp)

    def _on_stamp(self, value, error):
        self._checking = False
        self._stamp = value or u''
        self._show_state()

    def _show_state(self):
        window, link = self.window, self.link
        _show(window.UI_btn_link, link is None)
        _show(window.UI_link_bar, link is not None)
        if link is None:
            return
        window.UI_link_file.Text = os.path.basename(link['path'].replace('\\', os.sep))
        window.UI_link_file.ToolTip = link['path']
        window.UI_link_kind.Text = (u'TIDP' if link['kind'] == logic.TIDP else u'Tab "{0}"'.format(link['tab']))
        window.UI_link_synced.Text = (u'Last sync {0}'.format(link['synced']) if link['synced'] else u'Not synced yet')
        changed = bool(self._stamp and link['stamp'] and self._stamp != link['stamp']
                       and self._stamp != _seen().get(link['id']))
        window.UI_link_note.Text = (u'File not reachable' if self._stamp == u'' else
                                    u'Excel file changed since then' if changed else u'')

    def update_controls(self):
        window = self.window
        ready = window._idle() and window._loaded_once and not self._busy and not window._staged
        for button, tip in self._tips:
            button.IsEnabled = ready
            button.ToolTip = WAIT_FOR_EDITS if window._staged else tip
        window.UI_btn_sync.Content = u'Reading…' if self._busy else u'Sync now'

    def _set_busy(self, busy, message=None):
        self._busy = busy
        self.update_controls()
        if message is not None:
            self._set_message(message)

    def _mark_seen(self, value):
        """Per user: which saved version of the workbook this person has looked at."""
        self._stamp = value
        seen = _seen()
        if seen.get(self.link['id']) != value:
            seen[self.link['id']] = value
            save_json(preference_path(SEEN), seen)  # Only the "changed" note depends on it.
        self._show_state()

    def on_error(self):
        self._waiting = None
        self._set_busy(False)

    # ---------------------------------------------------------------- background work
    def _background(self, work, then):
        """Run work() on a pool thread; then(result, error text) on the window's thread."""
        window = self.window

        def finish(result, error):
            if not window.closed:
                then(result, error)

        def run(unused):
            result, error = None, u''
            try:
                result = work()
            except Exception as ex:
                error = _message(ex)
            try:
                window.Dispatcher.BeginInvoke(Action(lambda: finish(result, error)))
            except Exception:  # An exception on a pool thread would end Revit; the window is gone.
                pass
        ThreadPool.QueueUserWorkItem(WaitCallback(run))

    # ---------------------------------------------------------------- settings
    @_ui_guard('Excel link')
    def UIe_settings(self, sender, args):
        if self._busy or not self.window._can_write():
            return
        if self.link is None:
            path = choose_file(self.window)
            if path:
                self._open_settings(path)
        else:
            self._open_settings(self.link['path'])

    def _open_settings(self, path, note=u''):
        self._set_busy(True, u'Reading the workbook…')
        link = self.link
        self._background(lambda: read_source(path, link),
                         lambda source, error: self._ask_setup(path, source, error or note))

    @_ui_guard('Excel link')
    def _ask_setup(self, path, source, error):
        self._waiting = (path, source, error)
        self.window.submit_read('link_setup')

    def on_setup(self, info):
        waiting, self._waiting = self._waiting, None
        if waiting:  # Not from here: Revit is still waiting for this call to return.
            self.window.Dispatcher.BeginInvoke(Action(lambda: self._show_settings(info, *waiting)))

    @_ui_guard('Excel link')
    def _show_settings(self, info, path, source, error):
        self._set_busy(False, u'')
        window = self.window
        if window.closed or not window._can_write():
            return
        dialog = LinkDialog(window, self.link, info, path, source, error)
        dialog.ShowDialog()
        if dialog.result == 'remove':
            window._submit_write(('link_remove',))
        elif dialog.result and dialog.result != self.link:
            # IronPython: the default ASCII mode fails on letters like é.
            window._submit_write(('link_save', json.dumps(dialog.result, ensure_ascii=False)))

    # ---------------------------------------------------------------- sync
    @_ui_guard('Excel sync')
    def UIe_sync(self, sender, args):
        if self.link is None or self._busy or not self.window._can_write():
            return
        link = self.link

        def work():
            book = Book(link['path'])
            return link, link_rows(book, link), book.stamp
        self._set_busy(True, u'Reading the workbook…')
        self._background(work, self._on_rows)

    @_ui_guard('Excel sync')
    def _on_rows(self, result, error):
        if error:
            self._set_busy(False, error)
            if self.window._can_write():
                self._open_settings(self.link['path'], error)  # The way to point the link somewhere else.
            return
        self._waiting = result
        self.window.submit_read('link_compare')

    def on_compare(self, info):
        waiting, self._waiting = self._waiting, None
        if waiting:
            self.window.Dispatcher.BeginInvoke(Action(lambda: self._show_preview(info, *waiting)))

    @_ui_guard('Excel sync')
    def _show_preview(self, info, link, rows, taken):
        self._set_busy(False, u'')
        window = self.window
        if window.closed or not window._can_write():
            return
        if info['link'] != link:
            self._set_message(u'The link was changed by someone else. Press Refresh, then Sync now again')
            return
        result = logic.compare(rows, info['sheets'], link, info['project'])
        self._mark_seen(taken)
        new_models = logic.new_model_names(rows, link)
        if not result['items'] and not new_models:
            self._set_message(u'Nothing to sync · ' + logic.summary(result))
            return
        dialog = SyncDialog(window, result, link, taken, new_models)
        dialog.ShowDialog()
        if dialog.result == 'settings':
            self._open_settings(link['path'])
        elif dialog.result:
            window._submit_write(('link_sync', json.dumps(dialog.result, ensure_ascii=False)))


def choose_file(owner):
    dialog = OpenFileDialog()
    dialog.Title = 'Choose the Excel workbook with the sheet list'
    dialog.Filter = 'Excel workbook (*.xlsx;*.xlsm)|*.xlsx;*.xlsm'
    return to_unc(dialog.FileName) if dialog.ShowDialog(owner) else None


# ==================================================================== link settings
class CheckItem(object):
    def __init__(self, value, count, ticked):
        self.value = value
        self.Label = u'{0}  ({1})'.format(visible_text(value) or u'(blank)', count)
        self.IsSelected = ticked


class MatchRow(object):
    """One Excel column and where it goes."""

    def __init__(self, header, sample, keys, labels, key):
        self.header = header
        self.keys = keys
        self.Header, self.Sample = visible_text(header), visible_text(sample) or u'(empty)'
        self.Choices = labels
        self.Choice = keys.index(key) if key in keys else 0

    @property
    def key(self):
        return self.keys[max(0, self.Choice)]


class LinkDialog(_ActionDialog):
    def __init__(self, window, link, info, path, source, error):
        self.result = None
        self.handler = window.handler  # For _ui_guard.
        self._filling = True
        self._link, self._path, self._source = link, path, None
        self._model_title = window.handler.title
        self._targets = [tuple(item) for item in info['targets']]
        self._project = sorted(info['project'])
        self._types = [item['label'] for item in window._tb_types]
        _load(self, 'ExcelLinkUI.xaml', window)
        usual = most_used_title_block(window._all_data, window._tb_types)
        usual = next((item['label'] for item in window._tb_types if item['id'] == usual), u'')
        wanted = link['title_block'] if link else usual
        self.UI_title_block.ItemsSource = [u'(None)'] + self._types
        self.UI_title_block.SelectedIndex = self._types.index(wanted) + 1 if wanted in self._types else 0
        self._match_changed = SelectionChangedEventHandler(self.UIe_match_changed)
        self.UI_match.AddHandler(Selector.SelectionChangedEvent, self._match_changed)
        _show(self.UI_btn_remove, link is not None)
        self.UI_btn_ok.Content = u'Save' if link else u'Link'
        self._filling = False
        self._use(path, source, error)

    def _set_message(self, text):
        self._show_error(text)  # For _ui_guard.

    # ---------------------------------------------------------------- the workbook
    def _use(self, path, source, error=u''):
        """Show another workbook (or why it cannot be used)."""
        self._path, self._source, self._read_error = path, source, error
        self.UI_path.Text = path
        saved = self._saved()
        self._filling = True
        try:
            tidp = bool(source and source['tidp'] is not None)
            _show(self.UI_panel_tidp, tidp)
            _show(self.UI_panel_list, bool(source) and not tidp)
            _show(self.UI_panel_match, bool(source))
            if tidp:
                self._fill_tidp(source['tidp'], saved)
            elif source:
                self.UI_tab.ItemsSource = source['book'].tabs
                self.UI_tab.SelectedItem = source['tab']
                row = saved['header_row'] if saved and saved['tab'] == source['tab'] else 0
                self._fill_list(row or logic.find_header_row(source['grid']))
        finally:
            self._filling = False
        self._show_same()
        self._update()

    def _saved(self):
        """The saved link when this is still the same kind of workbook."""
        kind = self._kind()
        return self._link if self._link and kind == self._link['kind'] else None

    def _kind(self):
        if self._source is None:
            return None
        return logic.TIDP if self._source['tidp'] is not None else logic.LIST

    def _fill_tidp(self, rows, saved):
        self.UI_info.Text = u'This is a TIDP with {0} (Type = DWG). The sheet number is its Sequential Number.'.format(
            counted(len(rows), 'drawing'))
        ticked = saved['models'] if saved else logic.suggest_models(rows, self._model_title)
        self._fill_checks(self.UI_models, logic.count_values(rows, 'models'), ticked)
        self._fill_checks(self.UI_disciplines, logic.count_values(rows, 'discipline'),
                          saved['disciplines'] if saved else [])
        sheet = [(key, label) for key, label, kind in self._targets if kind == 'text']
        project = [(key, key[len('project:'):]) for key in self._project]
        keys = [u''] + [key for key, label in sheet + project]
        labels = [NOT_USED] + [label for key, label in sheet] + [
            u'Project Information: {0} (compare only)'.format(label) for key, label in project]
        matches = []
        for field, label in logic.FIELDS:
            target = (saved['params'].get(field, u'') if saved else
                      logic.suggest_parameter(label, sheet) or logic.suggest_parameter(label, project))
            matches.append(MatchRow(label, rows[0][field] if rows else u'', keys, labels, target))
        self.UI_match.ItemsSource = matches

    def _fill_checks(self, control, values, ticked):
        control.ItemsSource = [CheckItem(value, count, value in ticked) for value, count in values]

    def _fill_list(self, header_row):
        self.UI_header_row.Text = text_type(header_row or u'')
        columns = logic.list_columns(self._source['grid'], header_row)
        saved = self._saved()
        if saved and self._source['tab'] == saved['tab']:
            chosen = dict((column['header'], column['key']) for column in saved['columns'])
        else:
            chosen = logic.suggest_columns([header for header, unused in columns],
                                           [(key, label) for key, label, unused in self._targets])
        keys = [u'', 'number', 'name'] + [key for key, unused, unused2 in self._targets]
        labels = [NOT_USED, u'Sheet number', u'Sheet name'] + [label for unused, label, unused2 in self._targets]
        self.UI_match.ItemsSource = [MatchRow(header, sample, keys, labels, chosen.get(header, u''))
                                     for header, sample in columns]
        self.UI_info.Text = u'{0} under the header row.'.format(counted(
            len([number for number, unused in self._source['grid'] if number > header_row]), 'row'))

    @_ui_guard('Choose workbook')
    def UIe_browse(self, sender, args):
        path = choose_file(self)
        if not path:
            return
        source, error = None, u''
        Mouse.OverrideCursor = Cursors.Wait
        try:
            source = read_source(path, self._link)
        except Exception as ex:
            error = _message(ex)
        finally:
            Mouse.OverrideCursor = None
        self._use(path, source, error)

    @_ui_guard('Tab')
    def UIe_tab_changed(self, sender, args):
        if self._filling or not self._source or not self.UI_tab.SelectedItem:
            return
        tab = self.UI_tab.SelectedItem
        Mouse.OverrideCursor = Cursors.Wait
        try:
            self._source['grid'] = self._source['book'].grid(tab) or []
            self._source['tab'] = tab
        finally:
            Mouse.OverrideCursor = None
        self._filling = True
        try:
            self._fill_list(logic.find_header_row(self._source['grid']))
        finally:
            self._filling = False
        self._show_same()
        self._update()

    @_ui_guard('Header row')
    def UIe_header_changed(self, sender, args):
        if self._filling or not self._source:
            return
        text = self.UI_header_row.Text.strip()
        self._filling = True
        try:
            self._fill_list(int(text) if text.isdigit() else 0)
            self.UI_header_row.CaretIndex = len(self.UI_header_row.Text)
        finally:
            self._filling = False
        self._update()

    # ---------------------------------------------------------------- checks and result
    def _show_same(self):
        """Another file or tab: only the user knows whether it is a newer copy of the same list."""
        saved = self._saved()
        other = bool(saved) and (saved['path'].lower() != self._path.lower() or saved['tab'] != self._source['tab'])
        _show(self.UI_same, other)
        if other:
            names = [os.path.basename(path.replace('\\', os.sep)).lower() for path in (saved['path'], self._path)]
            self.UI_same.IsChecked = names[0] == names[1] and saved['tab'] == self._source['tab']

    def _ticked(self, control):
        return [item.value for item in (control.ItemsSource or []) if item.IsSelected]

    def _columns(self):
        kinds = dict((key, (label, kind)) for key, label, kind in self._targets)
        found = []
        for row in self.UI_match.ItemsSource or []:
            if row.key:
                label, kind = kinds.get(row.key, (row.key, u'text'))
                found.append({'key': row.key, 'label': label, 'header': row.header, 'kind': kind})
        return found

    def _problem(self):
        """(what still has to be chosen, what is ready)."""
        if self._source is None:
            return self._read_error or u'Choose a workbook.', u''
        keys = [row.key for row in self.UI_match.ItemsSource or [] if row.key]
        twice = [key for key in set(keys) if keys.count(key) > 1 and not key.startswith('project:')]
        if self._kind() == logic.TIDP:
            models, disciplines = self._ticked(self.UI_models), self._ticked(self.UI_disciplines)
            if not models:
                return u'Tick at least one model name.', u''
            scope = {'kind': logic.TIDP, 'models': models, 'disciplines': disciplines}
            chosen = [row for row in self._source['tidp'] if logic.in_scope(row, scope)]
            ready = u'{0} of {1} for this model'.format(len(chosen), counted(len(self._source['tidp']), 'drawing'))
        else:
            if 'number' not in keys:
                return u'Choose which column is the sheet number.', u''
            ready = u'{0} matched'.format(counted(len(keys), 'column'))
        if twice:
            return u'Two columns go to the same place. Choose one for each.', u''
        return self._read_error, ready

    def _update(self):
        problem, ready = self._problem()
        self._show_error(problem)
        self.UI_ready.Text = ready
        self.UI_btn_ok.IsEnabled = bool(ready)

    @_ui_guard('Excel link')
    def UIe_changed(self, sender, args):
        if not self._filling:
            self._update()

    @_ui_guard('Match columns')
    def UIe_match_changed(self, sender, args):
        if not self._filling:
            # The TwoWay binding writes Choice in the same event, before or after this handler.
            self.Dispatcher.BeginInvoke(Action(self._update))

    @_ui_guard('Excel link')
    def UIe_ok(self, sender, args):
        self._update()
        if not self.UI_btn_ok.IsEnabled:
            return
        kind, saved = self._kind(), self._saved()
        same = saved is not None and (self.UI_same.Visibility != Visibility.Visible or bool(self.UI_same.IsChecked))
        index = self.UI_title_block.SelectedIndex
        value = {'v': 1, 'kind': kind, 'id': saved['id'] if same else uuid.uuid4().hex, 'path': self._path,
                 'title_block': self._types[index - 1] if index > 0 else u'',
                 'synced': saved['synced'] if same else u'', 'stamp': saved['stamp'] if same else u''}
        if kind == logic.TIDP:
            value.update({
                'models': self._ticked(self.UI_models), 'disciplines': self._ticked(self.UI_disciplines),
                'known_models': [name for name, count in logic.count_values(self._source['tidp'], 'models')],
                'params': dict((field, row.key) for (field, label), row in zip(logic.FIELDS, self.UI_match.ItemsSource)
                               if row.key)})
        else:
            value.update({'tab': self._source['tab'], 'header_row': int(self.UI_header_row.Text),
                          'columns': self._columns()})
        self.result = logic.normalise_link(value)
        self.Close()

    @_ui_guard('Remove link')
    def UIe_remove(self, sender, args):
        if MessageBox.Show(self, u'Remove the Excel link from this model? The sheets and the workbook stay as they are.',
                           TITLE, MessageBoxButton.YesNo, MessageBoxImage.Question) == MessageBoxResult.Yes:
            self.result = 'remove'
            self.Close()


# ==================================================================== sync preview
class SyncRow(object):
    KINDS = {logic.GROUP_NEW: 'new', logic.GROUP_CHANGED: 'change', logic.GROUP_LINK: 'change',
             logic.GROUP_NUMBER: 'confirm', logic.GROUP_OTHER: 'confirm', logic.GROUP_PROBLEM: 'blocked',
             logic.GROUP_GONE: 'report'}

    def __init__(self, item):
        self.item = item
        row, sheet = item['row'], item['sheet']
        self.Group, self.Kind = item['group'], self.KINDS[item['group']]
        self.CanSelect, self.IsSelected = item['can_apply'], item['tick']
        self.Number = visible_text((row or sheet)['number'])
        self.Name = visible_text((row or {}).get('name') or (sheet or {}).get('name'))
        self.Row = text_type(row['row']) if row else u''
        self.Detail = u'\n'.join(([visible_text(logic.describe(item['changes']))] if item['changes'] else [])
                                 + item['notes'])


class SyncDialog(_ActionDialog):
    def __init__(self, window, result, link, taken, new_models):
        self.result = None
        self.handler = window.handler  # For _ui_guard.
        self._filling = True
        self._link, self._taken, self._new_models = link, taken, new_models
        self._title_block = next((item['id'] for item in window._tb_types
                                  if item['label'] == link['title_block']), None)
        self._all = [SyncRow(item) for item in result['items']]
        _load(self, 'ExcelSyncUI.xaml', window)
        saved = time.strftime('%d/%m/%Y %H:%M', time.localtime(int(taken.split(u'|')[0])))
        self.UI_book.Text = u'{0} · saved {1}'.format(link['path'], saved)
        self.UI_summary.Text = logic.summary(result)
        counts = [(group, len([row for row in self._all if row.Group == group])) for group in logic.GROUPS]
        self._groups = [None] + [group for group, count in counts if count]
        self.UI_group.ItemsSource = [u'Everything ({0})'.format(len(self._all))] + [
            u'{0} ({1})'.format(group, count) for group, count in counts if count]
        self.UI_group.SelectedIndex = 0
        self._collection = ObservableCollection[SyncRow]()
        self.UI_grid.ItemsSource = self._collection
        self._tick_delegate = RoutedEventHandler(self.UIe_row_tick)
        self.UI_grid.AddHandler(ToggleButton.ClickEvent, self._tick_delegate)
        enable_range_tick(self.UI_grid, is_ticked=lambda row: row.IsSelected, set_ticked=self._set_ticks,
                          can_tick=lambda row: row.CanSelect, after=self._update)
        self._filling = False
        self._rebuild()

    def _set_message(self, text):
        self._show_error(text)  # For _ui_guard.

    def _rebuild(self):
        group = self._groups[max(0, self.UI_group.SelectedIndex)]
        self._collection.Clear()
        for row in self._all:
            if group is None or row.Group == group:
                self._collection.Add(row)
        self._update()

    def _ticked(self):
        return [row for row in self._all if row.IsSelected and row.CanSelect]

    def _update(self):
        ticked = self._ticked()
        no_block = bool(self._link['title_block']) and self._title_block is None and any(
            row.item['sheet'] is None for row in ticked)
        self.UI_btn_ok.Content = u'Apply {0}'.format(counted(len(ticked), 'row')) if ticked else u'Apply'
        self.UI_btn_ok.IsEnabled = bool(ticked) and not no_block
        notes = []
        shown = set(id(row) for row in self._collection)
        hidden = len([row for row in ticked if id(row) not in shown])
        if no_block:
            notes.append(u'The title block "{0}" is not in this model. Choose another one in Link settings.'.format(
                self._link['title_block']))
        if hidden:
            notes.append(u'{0} ticked but not in the list shown.'.format(counted(hidden, 'row')))
        if self._new_models:
            notes.append(u'New model names in the TIDP, not taken here: {0}.'.format(u', '.join(self._new_models)))
        self._show_error(u' '.join(notes))

    def _set_ticks(self, rows, value):
        for row in rows:
            if row.CanSelect:
                row.IsSelected = bool(value)
        self.UI_grid.Items.Refresh()

    def UIe_row_tick(self, sender, args):
        self._update()  # The TwoWay binding already wrote IsSelected.

    @_ui_guard('Tick')
    def UIe_tick_shown(self, sender, args):
        self._set_ticks(list(self._collection), sender.Tag == 'all')
        self._update()

    @_ui_guard('Show')
    def UIe_group_changed(self, sender, args):
        if not self._filling:
            self._rebuild()

    @_ui_guard('Link settings')
    def UIe_settings(self, sender, args):
        self.result = 'settings'
        self.Close()

    @_ui_guard('Apply')
    def UIe_ok(self, sender, args):
        self._update()
        if self.UI_btn_ok.IsEnabled:
            plan = logic.build_plan([row.item for row in self._ticked()], self._link)
            self.result = dict(plan, link=self._link, stamp=self._taken, title_block=self._title_block)
            self.Close()
