# -*- coding: utf-8 -*-
"""Import Preview over detached, prevalidated results only."""
import os
from pyrevit import script  # Must precede wpf.
import wpf
import clr
clr.AddReference('System.Data')
from System import String
from System.Data import DataTable
from System.Windows import FrameworkElement
from bainona.wpf import OABaseWindow


class ImportPreviewWindow(OABaseWindow):
    def __init__(self, path, previews):
        self._ready = False
        self.result = None
        self._previews = previews
        self._resolutions = {}
        self._filter = 'all'
        wpf.LoadComponent(self, os.path.join(os.path.dirname(__file__), 'ImportPreviewUI.xaml'))
        OABaseWindow.__init__(self)
        self.UI_file.Text = os.path.basename(path)
        self.UI_file.ToolTip = path
        self._ready = True
        self._refresh()

    def _current(self):
        result = self._previews[1 if self.UI_blank_cells_clear.IsChecked else 0]
        for cell in result['cells']:
            cell['resolution'] = self._resolutions.get((cell['unique_id'], cell['column_id']), 'Keep Revit')
        return result

    def _summary(self):
        result = self._current()
        count = sum(1 for cell in result['cells'] if cell['status'] == 'change' or
                    (cell['status'] == 'conflict' and cell['resolution'] == 'Take file'))
        new_count = len(result.get('creations', ()))
        self.UI_stage_changes.IsEnabled = count + new_count > 0
        self.UI_stage_summary.Text = u'{0} cells / {1} new unplaced rows · then press Apply'.format(count, new_count)
        self.UI_skipped.Text = u'{0} problem cells and {1} missing rows skipped · hover status for details'.format(
            result['counts']['problem'], result['counts']['rows_not_found'])
        self.UI_skipped.Text += u' · {0} linked rows ignored (read-only)'.format(result['counts'].get('linked_ignored', 0))
        if new_count:
            self.UI_skipped.Text += u' · Level is information only; new unplaced rooms/spaces have no level until placed in Revit.'

    def _refresh(self):
        self._ready = False
        result = self._current()
        for name, status in (('all', 'all'), ('changes', 'change'), ('conflicts', 'conflict'), ('problems', 'problem'), ('new', 'new')):
            getattr(self, 'UI_filter_' + name).SetResourceReference(FrameworkElement.StyleProperty,
                'BrandPrimaryButton' if self._filter == status else 'BrandSecondaryButton')
        for key, count in result['counts'].items():
            control = getattr(self, 'UI_count_' + key, None)
            if control is not None:
                control.Text = str(count)
        self.UI_count_new_unplaced.Text = str(result['counts'].get('new_unplaced', 0))
        self._table = DataTable()
        for key in ('Key', 'Element', 'Category', 'Parameter', 'RevitValue', 'FileValue', 'Status', 'Detail', 'Resolution'):
            self._table.Columns.Add(key, String)
        self._cells = {}
        for index, cell in enumerate(result['cells']):
            if self._filter != 'all' and cell['status'] != self._filter:
                continue
            key = str(index)
            self._cells[key] = cell
            self._table.Rows.Add(key, cell['element'], cell['category'], cell['parameter'],
                                 cell['current'], cell['file'], 'New (unplaced)' if cell['status'] == 'new' else cell['status'].title(),
                                 cell['problem'] or cell.get('detail') or ('Changed in Revit since export' if cell['status'] == 'conflict' else
                                                    'Stage this value; Apply rechecks it'), cell['resolution'])
        self.UI_import_grid.ItemsSource = self._table.DefaultView
        self.UI_review_count.Text = u'{0} cells shown'.format(len(self._cells))
        self._ready = True
        self._summary()

    def UIe_filter(self, sender, args):
        self._filter = sender.Tag
        self._refresh()

    def UIe_blank(self, sender, args):
        if self._ready:
            self._refresh()

    def UIe_resolution(self, sender, args):
        if not self._ready or sender.DataContext is None or sender.SelectedValue is None:
            return
        cell = self._cells.get(sender.DataContext['Key'])
        if cell is not None and cell['status'] == 'conflict':
            choice = str(sender.SelectedValue)
            if choice == self._resolutions.get((cell['unique_id'], cell['column_id']), 'Keep Revit'):
                return  # Initial binding/recycling is not a user resolution.
            related = [cell]
            if cell['type_unique_id']:
                related = [c for preview in self._previews for c in preview['cells']
                           if c['status'] == 'conflict' and c['type_unique_id'] == cell['type_unique_id']
                           and c['column_id'] == cell['column_id']]
            for target in related:
                self._resolutions[(target['unique_id'], target['column_id'])] = choice
            self._refresh()

    def UIe_bulk(self, sender, args):
        for cell in self._current()['cells']:
            if cell['status'] == 'conflict':
                self._resolutions[(cell['unique_id'], cell['column_id'])] = str(sender.Tag)
        self._refresh()

    def UIe_stage_changes(self, sender, args):
        self.result = self._current()
        self.DialogResult = True

    def UIe_cancel(self, sender, args):
        self.Close()
