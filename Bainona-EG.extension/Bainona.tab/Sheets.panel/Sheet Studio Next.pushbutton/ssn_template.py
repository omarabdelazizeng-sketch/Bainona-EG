# -*- coding: utf-8 -*-
"""Export into a template: the ticked or shown sheets written into a COPY of the user's own workbook. No Revit access.

TemplateExport.open_dialog(): read the last template off the UI thread, the parameter list from Revit, show
TemplateDialog. TemplateExport.export_to(path, template): read the template again, the values from Revit, write the
copy off the UI thread (ssn_template_xlsx.fill). The template file itself is never changed.
"""
import json
import os
import time
from functools import wraps

from pyrevit import script  # noqa: F401 -- must precede wpf
import clr
clr.AddReference('PresentationFramework')
from Microsoft.Win32 import OpenFileDialog, SaveFileDialog
from System import Action
from System.Windows import MessageBox, MessageBoxButton, MessageBoxImage, MessageBoxResult, Visibility
from System.Windows.Controls import SelectionChangedEventHandler
from System.Windows.Controls.Primitives import Selector
from System.Windows.Input import Cursors, Key, Mouse

from bainona.sheet_studio_logic import counted, visible_text
from ssn_actions import _ActionDialog, _load
from ssn_link_reader import to_unc
from ssn_template_xlsx import TemplateError, describe, fill
from ssn_window import TOOL, _ui_guard
import ssn_template_plan as plan

FILTER = 'Excel workbook (*.xlsx)|*.xlsx'


def text(value):
    return u'{0}'.format(value)


def _show(part, shown):
    part.Visibility = Visibility.Visible if shown else Visibility.Collapsed


def _clears_busy(method):
    """A step that fails leaves the Excel button usable again (inside _ui_guard, which reports it)."""
    @wraps(method)
    def run(self, *args):
        try:
            return method(self, *args)
        except Exception:
            self._set_busy(False)
            raise
    return run


def read_template(item):
    """(description, file missing, note) of a saved template; raises TemplateError. Any thread."""
    if item is None:
        return None, False, u''
    if not os.path.isfile(item['path']):
        return None, True, u''
    try:
        return describe(item['path'], item['tab'], item['header_row']), False, u''
    except TemplateError as ex:
        if not item['tab']:
            raise
        # The saved tab or header row is gone: show the file as it is now, and say why.
        return describe(item['path']), False, u'{0} The list was looked for again.'.format(ex)


def _read_now(item):
    """read_template on the UI thread, with a wait cursor: (found, error)."""
    Mouse.OverrideCursor = Cursors.Wait
    try:
        return read_template(item), u''
    except TemplateError as ex:
        return None, text(ex)
    except Exception as ex:
        return None, u'The workbook could not be read: {0}'.format(ex)
    finally:
        Mouse.OverrideCursor = None


def choose_template(owner):
    dialog = OpenFileDialog()
    dialog.Title = 'Choose your Excel template with the sheet list'
    dialog.Filter = FILTER
    return to_unc(dialog.FileName) if dialog.ShowDialog(owner) else None


# ==================================================================== the flow
class TemplateExport(object):
    def __init__(self, menu):
        self.menu, self.window, self.handler = menu, menu.window, menu.handler  # handler: for _ui_guard.
        self.busy = False
        self._waiting = None  # (the reply kind, its arguments) while Revit reads.

    def _set_message(self, value):
        self.window._set_message(value)

    def _set_busy(self, busy, message=None):
        self.busy = busy
        self.menu.update_controls()
        if message is not None:
            self._set_message(message)

    def on_error(self):
        self._waiting = None
        self._set_busy(False)

    def _background(self, work, then):
        """work() off the UI thread; then(result, error) with a TemplateError as its message."""
        def guarded():
            try:
                return work(), u''
            except TemplateError as ex:
                return None, text(ex)

        def done(result, error):
            value, problem = result if result is not None else (None, error)
            then(value, problem)
        self.window._link_bar._background(guarded, done)

    def on_reply(self, kind, data):
        waiting, self._waiting = self._waiting, None
        if waiting and waiting[0] == kind:  # Not from here: Revit is still waiting for this call to return.
            step = self._show_dialog if kind == 'template_setup' else self._write
            self.window.Dispatcher.BeginInvoke(Action(lambda: step(data, *waiting[1])))
        elif waiting:
            self._waiting = waiting

    def _sheets(self):
        """What the grid knows of each row, in the order shown; placeholders too."""
        window = self.window
        sheets = []
        for row in self.menu._rows()[0]:
            blocks = row.data.get('title_blocks') or []
            revisions = window._original_display(row, 'revisions')
            sheets.append({'id': row.Id, 'number': row.data.get('number', u''), 'name': row.data.get('name', u''),
                           'title_block': window._original_display(row, 'title_block') if blocks else u'',
                           'revisions': u'' if revisions == u'—' else revisions,
                           'current_revision': row.CurrentRevision, 'revision_date': row.RevisionDate,
                           'views': u'' if row.IsPlaceholder else row.Views})
        return sheets

    # ---------------------------------------------------------------- the dialog
    @_ui_guard('Export into a template')
    @_clears_busy
    def open_dialog(self):
        if self.busy or not self.menu._rows()[0] or not self.window._can_write():
            return
        store = plan.load_store()
        item = plan.find(store, store['last']) or (store['items'][0] if store['items'] else None)
        self._set_busy(True, u'Reading the template…' if item else u'')
        self._background(lambda: read_template(item), lambda found, error: self._ask_setup(store, item, found, error))

    @_ui_guard('Export into a template')
    @_clears_busy
    def _ask_setup(self, store, item, found, error):
        self._waiting = ('template_setup', (store, item, found, error))
        self.window.submit_read('template_setup')

    @_ui_guard('Export into a template')
    @_clears_busy
    def _show_dialog(self, info, store, item, found, error):
        self._set_busy(False, u'')
        window = self.window
        if window.closed or not window._can_write():
            return
        dialog = TemplateDialog(window, info, store, item, found, error, len(self.menu._rows()[0]))
        dialog.ShowDialog()
        if not dialog.result:
            return
        target = SaveFileDialog()
        target.Title = 'Export into a copy of the template'
        target.Filter = FILTER
        target.FileName = plan.file_name(info['model'], dialog.result['name'], time.strftime('%Y-%m-%d'))
        if target.ShowDialog(window):
            self.export_to(target.FileName, dialog.result)

    # ---------------------------------------------------------------- the copy
    @_ui_guard('Export into a template')
    @_clears_busy
    def export_to(self, path, template):
        window = self.window
        sheets = self._sheets()
        if self.busy or not sheets or not window._can_write():
            return
        if plan.same_file(to_unc(path), template['path']):
            self._set_message(u'Choose another file name: the template itself is never changed')
            return
        self._set_busy(True, u'Reading the template…')
        self._background(lambda: describe(template['path'], template['tab'], template['header_row']),
                         lambda description, error: self._ask_values(path, template, sheets, description, error))

    @_ui_guard('Export into a template')
    @_clears_busy
    def _ask_values(self, path, template, sheets, description, error):
        if error:
            self._set_busy(False, error)
            return
        columns, gone, unused = plan.match(template, description)
        sources = dict((column['header'], column['source']) for column in columns)
        if not plan.ready(sources):
            self._set_busy(False, u'The template "{0}" has no column for the sheet number or name now. '
                                  u'Open Export into a template again'.format(template['name']))
            return
        self._set_message(u'Reading the sheet values…')
        self._waiting = ('template_values', (path, template, sheets, description, sources, gone))
        wanted = {'ids': [sheet['id'] for sheet in sheets], 'keys': plan.revit_keys(sources)}
        self.window.submit_read('template_values', json.dumps(wanted, ensure_ascii=False))

    @_ui_guard('Export into a template')
    @_clears_busy
    def _write(self, data, path, template, sheets, description, sources, gone):
        if self.window.closed:
            return
        found = plan.merge(sheets, data['values'], data['model'], data['project'])
        values, keep = plan.build(description, sources, found)
        self._set_message(u'Writing {0}…'.format(os.path.basename(path)))
        notes = []
        if len(found) < len(sheets):
            notes.append(u'{0} deleted meanwhile'.format(counted(len(sheets) - len(found), 'sheet')))
        if gone:
            notes.append(u'not in the template any more: {0}'.format(u', '.join(gone)))
        self._background(lambda: fill(template['path'], path, description['tab'], description['header_row'],
                                      values, keep),
                         lambda count, error: self._done(path, template, count, notes, error))

    @_ui_guard('Export into a template')
    @_clears_busy
    def _done(self, path, template, count, notes, error):
        window = self.window
        if error:
            self._set_busy(False, error)
            return
        window._settled = u'Exported {0} into a copy of "{1}": {2}'.format(counted(count, 'row'), template['name'], path)
        if notes:
            window._settled += u' · ' + u' · '.join(notes)
        self._set_busy(False, window._settled)
        if window._confirm(u'Exported {0} to "{1}".\n\nOpen it in Excel now?'.format(
                counted(count, 'row'), os.path.basename(path))):
            os.startfile(path)


# ==================================================================== the dialog
class SourceRow(object):
    """One column of the template and what fills it."""

    def __init__(self, column, choices, source):
        self.header = column['header']
        self.keys = [key for key, unused in choices]
        self.Header = visible_text(column['header'])
        self.Sample = visible_text(column['sample']) or u'(empty)'
        self.SampleTip = self.Sample + (u'\n(a formula)' if column['formula'] else u'')
        self.Choices = [label for unused, label in choices]
        self.Choice = self.keys.index(source) if source in self.keys else 0

    @property
    def source(self):
        return self.keys[max(0, self.Choice)]


class TemplateDialog(_ActionDialog):
    def __init__(self, window, info, store, item, found, error, count):
        self.result = None
        self.handler = window.handler  # For _ui_guard.
        self._filling = True
        self._store, self._count = store, count
        self._targets = [(target[0], target[1]) for target in info['targets']]
        self._project = sorted(info['project'])
        self._items = list(store['items'])  # The saved ones and those added now (saved on Export).
        self._item, self._description, self._missing, self._error, self._gone = None, None, False, u'', []
        _load(self, 'ExportTemplateUI.xaml', window)
        self._match_changed = SelectionChangedEventHandler(self.UIe_match_changed)
        self.UI_match.AddHandler(Selector.SelectionChangedEvent, self._match_changed)
        self._filling = False
        self._show_item(item, found, error)

    def _set_message(self, value):
        self._show_error(value)  # For _ui_guard.

    # ---------------------------------------------------------------- one template
    def _show_item(self, item, found, error):
        description, missing, note = found or (None, False, u'')
        self._item, self._description, self._missing = item, description, missing
        self._error = error or (u'The file of this template is not there any more. Find it with Find file…, '
                                u'or remove the template.' if missing else u'') or note
        self._filling = True
        try:
            self.UI_template.ItemsSource = [entry['name'] for entry in self._items]
            self.UI_template.SelectedIndex = self._items.index(item) if item in self._items else -1
            self.UI_template.IsEnabled = bool(self._items)
            self.UI_path.Text = item['path'] if item else u''
            self.UI_name.Text = item['name'] if item else u''
            if description is not None:
                self._fill_description()
        finally:
            self._filling = False
        self.UI_btn_add.Content = u'Find file…' if missing else u'Add…'
        self.UI_btn_add.Style = self.FindResource('BrandPrimaryButton' if item is None or missing
                                                  else 'BrandSecondaryButton')
        _show(self.UI_btn_remove, item is not None)
        _show(self.UI_panel_left, description is not None)
        _show(self.UI_panel_match, description is not None)
        if description is None:
            self.UI_info.Text = (u'Add your own formatted Excel file with the list. Choose once which column gets '
                                 u'what; its logo, colours, drop-down lists and formulas are kept.' if item is None
                                 else u'')
        self._update()
        if item is None or missing:
            self.UI_btn_add.Focus()

    def _fill_description(self):
        description, item = self._description, self._item
        self.UI_tab.ItemsSource = description['tabs']
        self.UI_tab.SelectedItem = description['tab']
        self.UI_header_row.Text = text(description['header_row'])
        sources, self._gone = {}, []
        if item['columns']:
            columns, gone, new = plan.match(item, description)
            sources = dict((column['header'], column['source']) for column in columns)
            if description['tab'] == item['tab']:
                self._gone = gone
            taken = [source for source in sources.values() if source in (u'number', u'name')]
            sources.update(plan.suggest([column for column in description['columns'] if column['header'] in new],
                                        self._targets, self._project, taken))
        else:
            sources = plan.suggest(description['columns'], self._targets, self._project)
        self.UI_match.ItemsSource = [
            SourceRow(column, plan.options(self._targets, self._project, column['formula']),
                      sources.get(column['header'], u''))
            for column in description['columns']]
        where = u'Table "{0}" · '.format(description['table']) if description['table'] else u''
        self.UI_info.Text = u'{0}{1} in the list now.'.format(where, counted(description['rows'], 'row'))

    def _reread(self, tab, header_row):
        """The same file, another tab or header row."""
        Mouse.OverrideCursor = Cursors.Wait
        try:
            self._description, self._error = describe(self._item['path'], tab, header_row), u''
        except TemplateError as ex:
            self._error = text(ex)
        except Exception as ex:
            self._error = u'The workbook could not be read: {0}'.format(ex)
        finally:
            Mouse.OverrideCursor = None
        self._filling = True
        try:
            self._fill_description()
        finally:
            self._filling = False
        self._update()

    @_ui_guard('Template')
    def UIe_template_changed(self, sender, args):
        index = self.UI_template.SelectedIndex
        if self._filling or index < 0 or self._items[index] is self._item:
            return
        item = self._items[index]
        found, error = _read_now(item)
        self._show_item(item, found, error)

    @_ui_guard('Add a template')
    def UIe_add(self, sender, args):
        path = choose_template(self)
        if not path:
            return
        if self._missing:  # Find file: the same template, its file somewhere else.
            item = dict(self._item, path=path)
        else:
            item = next((entry for entry in self._items if plan.same_file(entry['path'], path)), None)
            if item is None:
                item = {'name': plan.free_name([entry['name'] for entry in self._items], plan.template_name(path)),
                        'path': path, 'tab': u'', 'header_row': 0, 'columns': []}
        found, error = _read_now(item)
        if found is None or found[0] is None:
            self._show_error(error or u'That file could not be found.')
            return
        if item not in self._items:
            if self._missing:
                self._items[self._items.index(self._item)] = item
            else:
                self._items.append(item)
        self._show_item(item, found, error)

    @_ui_guard('Remove a template')
    def UIe_remove(self, sender, args):
        item = self._item
        if item is None or MessageBox.Show(
                self, u'Remove the template "{0}" from this list? The Excel file itself stays as it is.'.format(
                    item['name']), TOOL, MessageBoxButton.YesNo, MessageBoxImage.Question) != MessageBoxResult.Yes:
            return
        self._items.remove(item)
        problem = u''
        if plan.find(self._store, item['name']) is not None:
            self._store = plan.remove(self._store, item['name'])
            problem = plan.save_store(self._store)
        following = self._items[0] if self._items else None
        found, error = _read_now(following) if following else (None, u'')
        self._show_item(following, found, problem or error)

    @_ui_guard('Tab')
    def UIe_tab_changed(self, sender, args):
        tab = self.UI_tab.SelectedItem
        if not self._filling and self._description and tab and tab != self._description['tab']:
            self._reread(tab, 0)

    def _header_changed(self):
        """Read the list again when another header row was typed; True when it was."""
        try:
            value = int(self.UI_header_row.Text.strip())
        except ValueError:
            value = 0
        if value == self._description['header_row']:
            return False
        if value < 1:
            self.UI_header_row.Text = text(self._description['header_row'])
        else:
            self._reread(self._description['tab'], value)
        return True

    @_ui_guard('Header row')
    def UIe_header_key(self, sender, args):
        if args.Key in (Key.Enter, Key.Return) and self._description:
            args.Handled = True
            if not self._header_changed():
                self._error = u''  # The row in the box is the one that was read.
                self._update()

    # ---------------------------------------------------------------- checks and result
    def _sources(self):
        return dict((row.header, row.source) for row in self.UI_match.ItemsSource or [])

    def _problem(self):
        """(what still has to be done, what will happen)."""
        if self._description is None:
            return self._error, u''
        if not plan.ready(self._sources()):
            return u'Choose the column for the sheet number or the sheet name.', u''
        problem = plan.name_problem(self.UI_name.Text, self._items, self._item)
        if problem:
            return problem, u''
        notes = [self._error] if self._error else []
        if self._gone:
            notes.append(u'Saved before, not in the file now: {0}.'.format(u', '.join(self._gone)))
        return u' '.join(notes), plan.status(self._count, self._description)

    def _update(self):
        problem, ready = self._problem()
        self._show_error(problem)
        self.UI_ready.Text = ready
        self.UI_btn_ok.IsEnabled = bool(ready)

    @_ui_guard('Name')
    def UIe_name_changed(self, sender, args):
        if not self._filling:
            self._update()

    @_ui_guard('Match columns')
    def UIe_match_changed(self, sender, args):
        if not self._filling:
            self._error = u''  # About an earlier read; the columns shown are the ones in use.
            # The TwoWay binding writes Choice in the same event, before or after this handler.
            self.Dispatcher.BeginInvoke(Action(self._update))

    @_ui_guard('Export into a template')
    def UIe_ok(self, sender, args):
        self._update()
        # A header row typed without Enter: the columns are read again and shown first.
        if not self.UI_btn_ok.IsEnabled or self._header_changed():
            return
        description = self._description
        item = {'name': self.UI_name.Text.strip(), 'path': self._item['path'], 'tab': description['tab'],
                'header_row': description['header_row'],
                'columns': [{'header': row.header, 'source': row.source} for row in self.UI_match.ItemsSource]}
        store = plan.save(self._store, item, self._item['name'])
        problem = plan.save_store(store)
        if problem:  # The export still works; only the choices are not kept for next time.
            MessageBox.Show(self, u'The template could not be saved for next time: {0}'.format(problem), TOOL,
                            MessageBoxButton.OK, MessageBoxImage.Warning)
        self.result = plan.find(store, store['last'])
        self.Close()
