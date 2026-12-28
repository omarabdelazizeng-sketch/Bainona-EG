# -*- coding: utf-8 -*-
# fp_window.py -- Family Purge window: choose files, results, confirm.
#
# NO Revit import and NO Revit call in this file. The window only collects
# choices into result_action / result_sources / result_rows / state, closes,
# and script.py does the Revit work after ShowDialog() returns.

import os
import re

import clr
clr.AddReference('PresentationFramework')
clr.AddReference('PresentationCore')
clr.AddReference('WindowsBase')
# ListSortDirection lives in System.ComponentModel.TypeConverter on .NET 8 (Revit 2025+).
for _asm in ('System.ComponentModel.TypeConverter', 'System'):
    try:
        clr.AddReference(_asm)
    except Exception:
        continue    # the other one has it on this .NET version

from pyrevit import script as _pyrevit_paths  # noqa: F401  Must precede wpf.
import wpf
from System import TimeSpan
from System.Collections.ObjectModel import ObservableCollection
from System.ComponentModel import ListSortDirection
from System.Diagnostics import Process
from System.Windows import Visibility
from System.Windows.Input import Mouse, Cursors
from System.Windows.Threading import DispatcherTimer

from bainona.wpf import OABaseWindow
from bainona.grid_ticks import enable_range_tick
from bainona.files import pick_files
from bainona.family_purge_logic import (
    ACT_CLEAN, ACT_DELETE, CHIP_ALL, CHIP_CLEAN, CHIP_UNUSED,
    categories, filter_rows, rows_for, footer, summary, confirm_lines,
    needs_ack, sort_rows)

try:
    text_type = unicode  # noqa: F821  IronPython 2.7
    string_types = basestring  # noqa: F821
except NameError:
    text_type = str
    string_types = str

PATH_XAML = os.path.join(os.path.dirname(__file__), 'FamilyPurgeUI.xaml')

FILE_FILTER = 'Revit files (*.rvt;*.rfa)|*.rvt;*.rfa'
ALL_CATEGORIES = u'All categories'
ALL_SOURCES = u'All files'
DOT = u'  ·  '
DETAIL_DEFAULT = u'Select a family to see what is unused inside it.'

CLEAN_TEXT = (u'Unused content inside each family is removed and the family is loaded back. '
              u'Placed families and their values stay as they are. A family placed many times '
              u'can take several seconds. The original of every family is kept in the backup '
              u'folder first.')
DELETE_TEXT = (u'These families are removed from the model. Revit is asked again just before the '
               u'deletion, and a family that is now in use is kept. The original of every family is '
               u'kept in the backup folder first.')

# Revit's own numbered backups (Door.0001.rfa) are never real families to scan.
_REVIT_BACKUP = re.compile(r'\.\d{4}\.rfa$', re.IGNORECASE)

# Numeric columns open sorted largest first; text columns A to Z.
_NUMERIC_SORT = ('SizeBytes', 'SavesBytes', 'Types', 'Placed')


def _plural(n, one, many):
    return one if n == 1 else many


def _norm_key(key):
    return key.lower() if isinstance(key, string_types) else key


def find_family_files(root):
    """Every .rfa under root, skipping Revit backups and *_backup folders."""
    found = []
    for folder, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if not d.lower().endswith('_backup')]
        for name in files:
            low = name.lower()
            if low.endswith('.rfa') and not _REVIT_BACKUP.search(low):
                found.append(os.path.join(folder, name))
    found.sort(key=lambda p: p.lower())
    return found


def _sorted_rows(rows, path, descending):
    """Sort by the raw attribute; None always goes last, whatever the direction."""
    known = []
    unknown = []
    for row in rows:
        if getattr(row, path, None) is None:
            unknown.append(row)
        else:
            known.append(row)

    def _key(row):
        value = getattr(row, path, None)
        if isinstance(value, string_types):
            return value.lower()
        return value

    try:
        known.sort(key=_key, reverse=descending)
    except TypeError:
        known.sort(key=lambda r: text_type(_key(r)), reverse=descending)
    return known + unknown


class _ComboItem(object):
    """One entry of the file filter. Shown through DisplayMemberPath="Label"."""

    def __init__(self, label, key):
        self.Label = label
        self.Key = key


class FamilyPurgeWindow(OABaseWindow):

    def __init__(self, sources, rows=None, state=None, banner=u'', make_sources=None):
        self._busy = True
        wpf.LoadComponent(self, PATH_XAML)
        super(FamilyPurgeWindow, self).__init__()   # injects OAStyles

        self.state = dict(state or {})
        self._make_sources_fn = make_sources
        self._sources = list(sources or [])
        self._has_results = rows is not None
        self._rows = sort_rows(list(rows)) if rows else []
        self._shown = []
        self._chip = CHIP_ALL
        self._sort_path = None
        self._sort_desc = False
        self._files_msg = u''
        self._pending_action = None
        self._pending_rows = []
        self._ack_needed = False
        self._done = False

        # Results read by script.py after ShowDialog(). None = closed.
        self.result_action = None
        self.result_sources = None
        self.result_rows = None

        self._source_col = ObservableCollection[object]()
        self.UI_sources_grid.ItemsSource = self._source_col
        enable_range_tick(self.UI_sources_grid, is_ticked=lambda s: s.IsSelected,
                          set_ticked=self._set_source_ticks, can_tick=lambda s: s.CanScan,
                          tick_column=self.UI_sources_grid.Columns[0])

        self._row_col = ObservableCollection[object]()
        self.UI_rows_grid.ItemsSource = self._row_col
        enable_range_tick(self.UI_rows_grid, is_ticked=lambda r: r.IsSelected,
                          set_ticked=self._set_row_ticks, can_tick=lambda r: r.CanTick,
                          tick_column=self.UI_rows_grid.Columns[0])

        self._confirm_col = ObservableCollection[object]()
        self.UI_confirm_grid.ItemsSource = self._confirm_col

        self._timer = DispatcherTimer()
        self._timer.Interval = TimeSpan.FromMilliseconds(250)
        self._timer.Tick += self._on_search_tick
        self.Closing += self._on_closing

        self._rebuild_sources()
        self._update_files_status()
        if self._has_results:
            self._init_results(banner)
            self.UI_btn_to_results.Visibility = Visibility.Visible
            self._show_page('results')
        else:
            self._show_page('files')
        self._busy = False

    # =========================================================================
    # PAGES AND STATE
    # =========================================================================

    def _show_page(self, name):
        pages = (('files', self.UI_page_files), ('results', self.UI_page_results),
                 ('confirm', self.UI_page_confirm))
        for key, page in pages:
            page.Visibility = Visibility.Visible if key == name else Visibility.Collapsed

    def _save_state(self):
        self.state['search'] = text_type(self.UI_txt_search.Text or u'')
        self.state['category'] = self._category()
        self.state['source'] = self._source_key()
        self.state['chip'] = self._chip
        self.state['sources'] = list(self._sources)

    def _finish(self, action):
        self.result_action = action
        self._done = True
        self.Close()

    def _on_closing(self, sender, e):
        self._timer.Stop()
        if not self._done:
            # X, Close, Alt+F4: nothing to do.
            self.result_action = None
            self.result_sources = None
            self.result_rows = None
        self._save_state()

    def _ticked_sources(self):
        return [s for s in self._sources if s.IsSelected and s.CanScan]

    # =========================================================================
    # PAGE 1: CHOOSE FILES
    # =========================================================================

    def _rebuild_sources(self):
        self._source_col.Clear()
        for source in self._sources:
            self._source_col.Add(source)

    def _update_files_status(self):
        ticked = len(self._ticked_sources())
        counts = u'{0} listed{1}{2} ticked'.format(len(self._sources), DOT, ticked)
        self.UI_files_status.Text = (self._files_msg + DOT + counts) if self._files_msg else counts
        self.UI_btn_scan.Content = u'Scan ({0} {1})'.format(ticked, _plural(ticked, u'file', u'files'))
        self.UI_btn_scan.IsEnabled = ticked > 0

    def _add_paths(self, paths):
        if not paths:
            return
        if self._make_sources_fn is None:
            self._alert(u'Files cannot be added from here.')
            return
        new, error = [], None
        Mouse.OverrideCursor = Cursors.Wait
        try:
            new = list(self._make_sources_fn(list(paths)) or [])
        except Exception as ex:
            error = ex
        finally:
            Mouse.OverrideCursor = None
        if error is not None:
            self._alert(u'Could not read the files:\n{0}'.format(error))
            return

        seen = set(_norm_key(s.Key) for s in self._sources)
        added = duplicates = blocked = 0
        for source in new:
            key = _norm_key(source.Key)
            if key in seen:
                duplicates += 1
                continue
            seen.add(key)
            self._sources.append(source)
            added += 1
            if not source.CanScan:
                blocked += 1
        parts = [u'{0} added'.format(added)]
        if duplicates:
            parts.append(u'{0} already listed'.format(duplicates))
        if blocked:
            parts.append(u'{0} cannot be scanned'.format(blocked))
        self._files_msg = u', '.join(parts) + u'.'
        self._rebuild_sources()
        self._update_files_status()

    def UIe_btn_add_files(self, sender, e):
        paths = pick_files('Select models or families', FILE_FILTER)
        self._add_paths(paths)

    def UIe_btn_add_folder(self, sender, e):
        from pyrevit import forms
        root = forms.pick_folder(title='Folder to scan for families')
        if not root:
            return
        Mouse.OverrideCursor = Cursors.Wait
        try:
            paths = find_family_files(root)
        finally:
            Mouse.OverrideCursor = None
        if not paths:
            self._files_msg = u'No .rfa files found in {0}.'.format(root)
            self._update_files_status()
            return
        self._add_paths(paths)

    def UIe_btn_remove(self, sender, e):
        chosen = list(self.UI_sources_grid.SelectedItems)
        if not chosen:
            self._alert(u'Highlight one or more rows to remove.')
            return
        drop = set(id(s) for s in chosen)
        self._sources = [s for s in self._sources if id(s) not in drop]
        self._files_msg = u'{0} removed.'.format(len(chosen))
        self._rebuild_sources()
        self._update_files_status()

    def _set_source_ticks(self, items, value):
        for source in items:
            source.IsSelected = bool(value and source.CanScan)
        self.UI_sources_grid.Items.Refresh()
        self._update_files_status()

    def UIe_btn_tick_sources(self, sender, e):
        self._set_source_ticks(self._sources, True)

    def UIe_btn_untick_sources(self, sender, e):
        self._set_source_ticks(self._sources, False)

    def UIe_source_tick(self, sender, e):
        # The TwoWay binding has already written IsSelected; only counts move.
        self._update_files_status()

    def UIe_btn_scan(self, sender, e):
        ticked = self._ticked_sources()
        if not ticked:
            return
        self.result_sources = ticked
        self._finish('scan')

    def UIe_btn_to_results(self, sender, e):
        self._show_page('results')

    def UIe_btn_close(self, sender, e):
        self.Close()

    # =========================================================================
    # PAGE 2: RESULTS
    # =========================================================================

    def _init_results(self, banner):
        if banner:
            self.UI_banner_text.Text = banner
            self.UI_banner.Visibility = Visibility.Visible
        folder = self.state.get('backup_folder')
        has_folder = bool(folder) and os.path.isdir(folder)
        self.UI_btn_backups.Visibility = Visibility.Visible if has_folder else Visibility.Collapsed

        # Category filter.
        self.UI_cmb_category.Items.Clear()
        self.UI_cmb_category.Items.Add(ALL_CATEGORIES)
        wanted = self.state.get('category')
        index = 0
        for i, name in enumerate(categories(self._rows)):
            self.UI_cmb_category.Items.Add(name)
            if wanted is not None and name == wanted:
                index = i + 1
        self.UI_cmb_category.SelectedIndex = index

        # File filter, built from the rows so it lists only scanned files.
        pairs = {}
        for row in self._rows:
            pairs.setdefault(row.SourceKey, row.FileName)
        items = [_ComboItem(ALL_SOURCES, None)]
        for key, name in sorted(pairs.items(), key=lambda kv: text_type(kv[1]).lower()):
            items.append(_ComboItem(name, key))
        self.UI_cmb_source.Items.Clear()
        wanted = self.state.get('source')
        index = 0
        for i, item in enumerate(items):
            self.UI_cmb_source.Items.Add(item)
            if wanted is not None and item.Key == wanted:
                index = i
        self.UI_cmb_source.SelectedIndex = index
        many = len(pairs) > 1
        self.UI_panel_source.Visibility = Visibility.Visible if many else Visibility.Collapsed
        file_col = getattr(self, 'UI_col_file', None) or self._get_column(self.UI_rows_grid, 'File')
        if file_col is not None:
            file_col.Visibility = Visibility.Visible if many else Visibility.Collapsed

        chip = self.state.get('chip', CHIP_ALL)
        self._set_chip(chip if chip in (CHIP_ALL, CHIP_CLEAN, CHIP_UNUSED) else CHIP_ALL)
        self.UI_txt_search.Text = self.state.get('search', u'') or u''

        self._apply_filter()
        self._update_tiles()

    def _category(self):
        if self.UI_cmb_category.SelectedIndex <= 0:
            return None
        return self.UI_cmb_category.SelectedItem

    def _source_key(self):
        item = self.UI_cmb_source.SelectedItem
        return item.Key if item is not None else None

    def _apply_filter(self):
        shown = filter_rows(self._rows,
                            query=text_type(self.UI_txt_search.Text or u'').strip(),
                            category=self._category(),
                            source_key=self._source_key(),
                            chip=self._chip)
        shown = list(shown)
        if self._sort_path:
            shown = _sorted_rows(shown, self._sort_path, self._sort_desc)
        self._shown = shown
        self._rebuild_rows()
        self._update_footer()

    def _rebuild_rows(self):
        self._row_col.Clear()
        for row in self._shown:
            self._row_col.Add(row)

    def _update_tiles(self):
        s = summary(self._rows)
        self.UI_tile_families.Text = text_type(s['families'])
        self.UI_tile_size.Text = s['total_text']
        self.UI_tile_clean.Text = u'{0} · saves {1}'.format(s['cleanable'], s['saves_text'])
        self.UI_tile_unused.Text = text_type(s['unused'])

    def _update_footer(self):
        info = footer(self._rows)
        live = len([r for r in self._rows if not getattr(r, 'Deleted', False)])
        self.UI_ticked_text.Text = u'{0}{1}{2} of {3} shown'.format(
            info['ticked_text'], DOT, len(self._shown), live)
        clean = len(rows_for(self._rows, ACT_CLEAN))
        delete = len(rows_for(self._rows, ACT_DELETE))
        self.UI_btn_clean.Content = u'Clean inside ({0})'.format(clean)
        self.UI_btn_clean.IsEnabled = clean > 0
        saves = info.get('clean_saves_text')
        if clean and saves:
            self.UI_btn_clean.ToolTip = u'Saves about {0}.'.format(saves)
        else:
            self.UI_btn_clean.ToolTip = u'Remove unused content inside the ticked families and load them back.'
        self.UI_btn_delete.Content = u'Delete unused ({0})'.format(delete)
        self.UI_btn_delete.IsEnabled = delete > 0

    def _set_row_ticks(self, items, value):
        for row in items:
            row.IsSelected = bool(value and row.CanTick)
        self.UI_rows_grid.Items.Refresh()
        self._update_footer()

    def UIe_row_tick(self, sender, e):
        # The TwoWay binding has already written IsSelected; only counts move.
        self._update_footer()

    def UIe_btn_tick_shown(self, sender, e):
        self._set_row_ticks(self._shown, True)

    def UIe_btn_untick_rows(self, sender, e):
        self._set_row_ticks(self._rows, False)

    def UIe_search_changed(self, sender, e):
        if self._busy:
            return
        self._timer.Stop()
        self._timer.Start()

    def _on_search_tick(self, sender, e):
        self._timer.Stop()
        self._apply_filter()

    def UIe_filter_changed(self, sender, e):
        if not self._busy:
            self._apply_filter()

    def _set_chip(self, chip):
        self._chip = chip
        self.UI_chip_all.IsChecked = chip == CHIP_ALL
        self.UI_chip_clean.IsChecked = chip == CHIP_CLEAN
        self.UI_chip_unused.IsChecked = chip == CHIP_UNUSED

    def UIe_chip(self, sender, e):
        chips = {'UI_chip_all': CHIP_ALL, 'UI_chip_clean': CHIP_CLEAN, 'UI_chip_unused': CHIP_UNUSED}
        self._set_chip(chips.get(sender.Name, CHIP_ALL))
        if not self._busy:
            self._apply_filter()

    def UIe_rows_sorting(self, sender, e):
        # WPF's own sort compares boxed values and throws on None or on mixed
        # int / long / float, so the rows are sorted here on the raw number.
        e.Handled = True
        column = e.Column
        path = column.SortMemberPath
        if not path:
            return
        if path == self._sort_path:
            self._sort_desc = not self._sort_desc
        else:
            self._sort_path = path
            self._sort_desc = path in _NUMERIC_SORT
        for col in self.UI_rows_grid.Columns:
            col.SortDirection = None
        column.SortDirection = (ListSortDirection.Descending if self._sort_desc
                                else ListSortDirection.Ascending)
        self._shown = _sorted_rows(self._shown, self._sort_path, self._sort_desc)
        self._rebuild_rows()

    def UIe_rows_selection(self, sender, e):
        row = self.UI_rows_grid.SelectedItem
        detail = getattr(row, 'DetailText', u'') if row is not None else u''
        self.UI_detail_text.Text = u'Unused inside: {0}'.format(detail) if detail else DETAIL_DEFAULT

    def UIe_btn_backups(self, sender, e):
        folder = self.state.get('backup_folder')
        if not folder or not os.path.isdir(folder):
            self.UI_btn_backups.Visibility = Visibility.Collapsed
            return
        try:
            # explorer.exe by name: .NET 8 (Revit 2025+) does not open a bare folder path.
            Process.Start('explorer.exe', u'"{0}"'.format(folder))
        except Exception as ex:
            self._alert(u'Could not open the backup folder:\n{0}'.format(ex))

    def UIe_btn_change_files(self, sender, e):
        self._show_page('files')

    def UIe_btn_rescan(self, sender, e):
        # The files that produced these results, in list order.
        keys = set(_norm_key(r.SourceKey) for r in self._rows)
        again = [s for s in self._sources if _norm_key(s.Key) in keys and s.CanScan]
        listed = set(_norm_key(s.Key) for s in again)
        for row in self._rows:
            src = getattr(row, 'Source', None)
            if src is not None and _norm_key(src.Key) not in listed and src.CanScan:
                again.append(src)
                listed.add(_norm_key(src.Key))
        if not again:
            again = self._ticked_sources()
        if not again:
            self._alert(u'There is nothing to scan again. Use Change files.')
            return
        self.result_sources = again
        self._finish('rescan')

    def UIe_btn_clean(self, sender, e):
        self._open_confirm(ACT_CLEAN)

    def UIe_btn_delete(self, sender, e):
        self._open_confirm(ACT_DELETE)

    # =========================================================================
    # PAGE 3: CONFIRM
    # =========================================================================

    def _open_confirm(self, action):
        rows = list(rows_for(self._rows, action))
        if not rows:
            return
        lines = list(confirm_lines(rows, action))
        n = len(rows)
        families = _plural(n, u'family', u'families')
        self._pending_action = action
        self._pending_rows = rows
        if action == ACT_CLEAN:
            self.UI_confirm_title.Text = u'Clean {0} {1} inside'.format(n, families)
            self.UI_confirm_text.Text = CLEAN_TEXT
            show, hide = self.UI_btn_confirm, self.UI_btn_confirm_delete
            show.Content = u'Clean {0} {1}'.format(n, families)
        else:
            self.UI_confirm_title.Text = u'Delete {0} unused {1}'.format(n, families)
            self.UI_confirm_text.Text = DELETE_TEXT
            show, hide = self.UI_btn_confirm_delete, self.UI_btn_confirm
            show.Content = u'Delete {0} {1}'.format(n, families)
        # Ticks survive a filter, so say when the list on screen was not the whole list.
        shown = set(id(r) for r in self._shown)
        hidden = len([r for r in rows if id(r) not in shown])
        if hidden:
            self.UI_confirm_text.Text += (
                u' Note: {0} of the {1} ticked {2} {3} hidden by the current search or filter.'.format(
                    hidden, n, families, u'is' if hidden == 1 else u'are'))
        show.Visibility = Visibility.Visible
        hide.Visibility = Visibility.Collapsed

        self._confirm_col.Clear()
        for line in lines:
            self._confirm_col.Add(line)

        self._ack_needed = bool(needs_ack(lines))
        self.UI_chk_ack.IsChecked = False
        self.UI_chk_ack.Visibility = Visibility.Visible if self._ack_needed else Visibility.Collapsed
        self._update_confirm_button()
        self._show_page('confirm')

    def _confirm_allowed(self):
        return bool(self._pending_rows) and (not self._ack_needed or bool(self.UI_chk_ack.IsChecked))

    def _update_confirm_button(self):
        allowed = self._confirm_allowed()
        self.UI_btn_confirm.IsEnabled = allowed
        self.UI_btn_confirm_delete.IsEnabled = allowed

    def UIe_ack_changed(self, sender, e):
        self._update_confirm_button()

    def UIe_btn_back(self, sender, e):
        self._pending_action = None
        self._pending_rows = []
        self._show_page('results')

    def UIe_btn_confirm(self, sender, e):
        if self._pending_action is None or not self._confirm_allowed():
            return
        self.result_rows = list(self._pending_rows)
        self.result_sources = self._ticked_sources()
        self._finish(self._pending_action)
