# -*- coding: utf-8 -*-
"""Revisions page dialogs: New revision and Remove clouds. No Revit access and no writes.

Each ask_* function returns plain values for the ExternalEvent queue, or None.
"""
import datetime

from System.Collections.ObjectModel import ObservableCollection
from System.Windows import RoutedEventHandler, Visibility
from System.Windows.Controls.Primitives import ToggleButton

from bainona.grid_ticks import enable_range_tick
from bainona.sheet_studio_logic import counted, visible_text
from ssn_actions import _load, _ActionDialog
import ssn_revisions_plan as P

try:
    text_type = unicode
except NameError:
    text_type = str


class NewRevisionDialog(_ActionDialog):
    def __init__(self, owner, ticked):
        self.result = None
        _load(self, 'NewRevisionUI.xaml', owner)
        self.UI_date.Text = datetime.date.today().strftime('%Y-%m-%d')
        self.UI_put_on.IsChecked = False  # Ticks may be left over from another page: the user opts in.
        self.UI_put_on.Visibility = Visibility.Visible if ticked > 0 else Visibility.Collapsed
        self.UI_put_on_text.Text = u'Put it on the {0} (waits for Apply)'.format(counted(ticked, 'ticked sheet'))

    def UIe_create(self, sender, args):
        description = (self.UI_description.Text or u'').strip()
        date = (self.UI_date.Text or u'').strip()
        if not description and not date:
            self._show_error(u'Enter a description or a date.')
            return
        self.result = {'description': description, 'date': date,
                       'issued_to': (self.UI_issued_to.Text or u'').strip(),
                       'issued_by': (self.UI_issued_by.Text or u'').strip(),
                       'put_on': bool(self.UI_put_on.IsChecked)}
        self.Close()


class RevisionTick(object):
    def __init__(self, data):
        self.Id = data['id']
        self.IsSelected = False
        self.CanSelect = not data['reason']
        self.Seq = text_type(data['sequence'])
        self.Number, self.Description = data['number'], data['description']
        self.Clouds = text_type(data['clouds'])
        self.Reason = data['reason'] or None


class CloudLine(object):
    def __init__(self, line):
        self.Revision, self.DrawnIn = line['revision'], visible_text(line['drawn_in'])
        self.Sheets, self.Tags = visible_text(line['sheets']), text_type(line['tags'])
        self.Status, self.IsBlocked = line['status'], line['blocked']


class RemoveCloudsDialog(_ActionDialog):
    def __init__(self, owner, revisions, clouds, ticked_ids, numbers):
        self.result = None
        self._ready = False
        self._clouds, self._ticked_ids, self._numbers = list(clouds), list(ticked_ids), dict(numbers)
        self._choice = None
        _load(self, 'RemoveCloudsUI.xaml', owner)
        self._rows = [RevisionTick(item) for item in P.revisions_with_clouds(revisions, self._clouds)]
        self._collection = ObservableCollection[RevisionTick]()
        for row in self._rows:
            self._collection.Add(row)
        grid = self.UI_revisions
        grid.ItemsSource = self._collection
        self._tick_delegate = RoutedEventHandler(self.UIe_tick_clicked)
        grid.AddHandler(ToggleButton.ClickEvent, self._tick_delegate)
        enable_range_tick(self.UI_revisions, is_ticked=lambda row: row.IsSelected, set_ticked=self._set_ticks,
                          can_tick=lambda row: row.CanSelect, after=self._refresh)
        self.UI_where_all.IsChecked = True
        self.UI_sheets_ticked.IsEnabled = bool(self._ticked_ids)
        self.UI_sheets_ticked.Content = u'Only the {0}'.format(counted(len(self._ticked_ids), 'ticked sheet'))
        if self._ticked_ids:
            self.UI_sheets_ticked.IsChecked = True  # The narrower choice first.
        else:
            self.UI_sheets_all.IsChecked = True
        self.UI_keep.IsChecked = True
        self._ready = True
        self._refresh()

    def _set_ticks(self, rows, value):
        for row in rows:
            if row.CanSelect:
                row.IsSelected = bool(value)
        self.UI_revisions.Items.Refresh()

    def _where(self):
        if self.UI_where_sheets.IsChecked:
            return 'sheets'
        return 'views' if self.UI_where_views.IsChecked else 'all'

    def _refresh(self):
        if not self._ready:
            return
        revision_ids = [row.Id for row in self._rows if row.IsSelected and row.CanSelect]
        sheet_ids = list(self._ticked_ids) if self.UI_sheets_ticked.IsChecked else None
        choice = P.cloud_choice(self._clouds, revision_ids, self._where(), sheet_ids)
        self._choice = choice
        self.UI_clouds.ItemsSource = [CloudLine(line) for line in P.cloud_lines(choice, self._numbers)]
        self.UI_status.Text = P.choice_text(choice) if revision_ids else u'Tick the revisions whose clouds go'
        self.UI_btn_delete.IsEnabled = choice['clouds'] > 0
        self.UI_btn_delete.Content = (u'Delete {0}'.format(counted(choice['clouds'], 'cloud'))
                                      if choice['clouds'] else u'Delete clouds')
        self.UI_empty.Visibility = Visibility.Collapsed if self._rows else Visibility.Visible

    def UIe_tick_clicked(self, sender, args):
        self._refresh()

    def UIe_option_changed(self, sender, args):
        self._refresh()

    def UIe_delete(self, sender, args):
        self._refresh()
        if not self._choice or not self._choice['clouds']:
            return
        self.result = {'cloud_ids': [int(cid) for cid in self._choice['cloud_ids']],
                       'keep_on_sheets': bool(self.UI_keep.IsChecked)}
        self.Close()

    def dispose(self):
        self.UI_revisions.RemoveHandler(ToggleButton.ClickEvent, self._tick_delegate)
        self.UI_revisions.ItemsSource = None


def ask_new_revision(owner, ticked):
    dialog = NewRevisionDialog(owner, ticked)
    dialog.ShowDialog()
    return dialog.result


def ask_remove_clouds(owner, revisions, clouds, ticked_ids, numbers):
    """numbers: sheet id -> sheet number, for the cloud list."""
    dialog = RemoveCloudsDialog(owner, revisions, clouds, ticked_ids, numbers)
    try:
        dialog.ShowDialog()
    finally:
        dialog.dispose()
    return dialog.result
