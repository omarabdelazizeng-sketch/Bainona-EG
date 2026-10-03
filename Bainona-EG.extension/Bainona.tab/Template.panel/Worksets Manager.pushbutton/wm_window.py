# -*- coding: utf-8 -*-
# Worksets Manager -- WPF window (stages edits; NO Revit writes).
# Author: Omar Abdelaziz
#
# One editable grid of the model's user worksets. Every action here only
# STAGES: renames, new rows, "Visible in all views" toggles. Apply validates
# the staged rows, shows a preview, packs them into one plain-dict changeset
# (wm_model.build_changeset) and closes; script.py executes it after
# ShowDialog() returns -- the critical WPF rule.
#
# Tick vs staged: the Select checkbox only chooses rows for the toolbar
# buttons. Apply applies EVERY staged edit, ticked or not.

import os
import clr
clr.AddReference('PresentationFramework')
clr.AddReference('PresentationCore')
clr.AddReference('System.Windows.Forms')

import wpf
from System import Action
from System.Collections.ObjectModel import ObservableCollection
from System.Windows import MessageBox, MessageBoxButton, MessageBoxResult
from System.Windows.Controls import DataGridEditingUnit
from System.Windows.Forms import OpenFileDialog, SaveFileDialog, DialogResult
from System.Windows.Threading import DispatcherPriority

from bainona.wpf import OABaseWindow
import wm_io
import wm_model

PATH_XAML = os.path.join(os.path.dirname(__file__), 'WorksetsManagerUI.xaml')

PREVIEW_LINES = 25


class OA_WorksetsManagerWindow(OABaseWindow):
    """result_action    : 'apply' or None
    result_changeset : wm_model.build_changeset() dict when 'apply'
    """

    def __init__(self, rows, doc_title=u'', version=u''):
        wpf.LoadComponent(self, PATH_XAML)
        super(OA_WorksetsManagerWindow, self).__init__()   # injects OAStyles + chrome

        self.result_action = None
        self.result_changeset = None

        self._rows = list(rows)
        self._serial = 0                 # for 'new:<n>' keys
        self._standard = None            # [(name, visible_or_None)] from Import List
        self._standard_file = u''
        self._doc_title = doc_title or u''

        if version:
            self.UI_title.Text = u'Worksets Manager  v{0}'.format(version)

        self._collection = ObservableCollection[wm_model.WorksetRow]()
        self.UI_grid.ItemsSource = self._collection
        self._after_change()

    # =========================================================================
    # GRID PLUMBING
    # =========================================================================
    def _next_serial(self):
        self._serial += 1
        return self._serial

    def _apply_filter(self):
        if getattr(self, '_collection', None) is None:
            return    # TextChanged can fire while the XAML is still loading
        try:
            needle = (self.UI_txt_search.Text or u'').strip().lower()
        except Exception:
            needle = u''
        self._collection.Clear()
        for r in self._rows:
            if needle and needle not in (r.Name or u'').lower():
                continue
            self._collection.Add(r)

    def _commit_grid(self):
        """Push a cell still being typed into its row before anything reads
        the rows (Apply, toolbar buttons). Cell first, then row."""
        try:
            self.UI_grid.CommitEdit(DataGridEditingUnit.Cell, True)
            self.UI_grid.CommitEdit(DataGridEditingUnit.Row, True)
        except Exception:
            pass

    def _after_change(self, rebuild=True):
        """Recompute every derived flag, then redraw. The single place the
        grid is refreshed after any edit."""
        # End any cell AND row edit first: tabbing out of a name cell leaves
        # the row in its edit transaction, and both Items.Refresh and a
        # collection rebuild would otherwise throw or silently drop the edit.
        self._commit_grid()
        for r in self._rows:
            r.recompute()
        missing_changed = self._reflag_standard()
        wm_model.mark_problems(self._rows)
        if rebuild or missing_changed:
            self._apply_filter()
        else:
            try:
                self.UI_grid.Items.Refresh()
            except Exception:
                self._apply_filter()
        self._refresh_status()

    def _after_change_deferred(self):
        # CellEditEnding fires BEFORE the edited value reaches the row, and
        # Items.Refresh is not allowed inside the grid's edit transaction, so
        # cell edits re-enter here once the dispatcher is idle.
        try:
            self.Dispatcher.BeginInvoke(Action(self._after_edit),
                                        DispatcherPriority.Background)
        except Exception:
            pass

    def _after_edit(self):
        self._after_change(rebuild=False)

    def _reflag_standard(self):
        """Re-run the standards check against the CURRENT staged names and
        sync the Missing rows: renaming a row to a list name drops its Missing
        row, renaming away brings it back. Existing Missing row objects are
        kept (with their ticks). Returns True when the set of Missing rows
        changed, so the caller knows to rebuild rather than just redraw."""
        old = dict((wm_model.norm(r.Name), r) for r in self._rows if r.IsMissing)
        live = [r for r in self._rows if not r.IsMissing]
        if self._standard is None:
            wm_model.apply_standard(live, None)
            self._rows = live
            return bool(old)
        missing = wm_model.apply_standard(live, self._standard)
        rows = []
        for name, vis in missing:
            row = old.get(wm_model.norm(name))
            if row is None:
                row = wm_model.make_new_row(self._next_serial(), name,
                                            True if vis is None else vis, missing=True)
            rows.append(row)
        self._rows = live + rows
        return set(old.keys()) != set(wm_model.norm(n) for n, _ in missing)

    def _ticked(self, include_missing=False):
        return [r for r in self._rows
                if r.IsSelected and (include_missing or not r.IsMissing)]

    def _refresh_status(self):
        live = [r for r in self._rows if not r.IsMissing]
        staged = sum(1 for r in live if r.is_staged())
        problems = sum(1 for r in live if r.HasProblem)
        parts = [u'{0} worksets'.format(sum(1 for r in live if not r.IsNew))]
        parts.append(u'{0} staged change(s)'.format(staged))
        if problems:
            parts.append(u'{0} name problem(s)'.format(problems))
        if self._standard is not None:
            missing = sum(1 for r in self._rows if r.IsMissing)
            off = sum(1 for r in live if r.Standard == wm_model.STANDARD_OFF)
            parts.append(u'List "{0}": {1} missing, {2} not on list'.format(
                self._standard_file, missing, off))
        self.UI_status_label.Text = u'  ·  '.join(parts)

    # =========================================================================
    # GRID EVENTS
    # =========================================================================
    def UIe_grid_beginning_edit(self, sender, e):
        # Missing rows describe the imported list, not the model -- they are
        # not editable until staged with Add Missing.
        row = e.Row.Item if e.Row is not None else None
        if row is not None and getattr(row, 'IsMissing', False):
            e.Cancel = True

    def UIe_cell_edit_ending(self, sender, e):
        self._after_change_deferred()

    def UIe_visible_clicked(self, sender, e):
        self._after_change_deferred()

    def UIe_search_changed(self, sender, e):
        self._apply_filter()

    # =========================================================================
    # TOOLBAR -- rows
    # =========================================================================
    def UIe_btn_select_all(self, sender, e):
        for r in self._collection:
            r.IsSelected = True
        self._after_change(rebuild=False)

    def UIe_btn_select_none(self, sender, e):
        for r in self._rows:
            r.IsSelected = False
        self._after_change(rebuild=False)

    def UIe_btn_add(self, sender, e):
        self._commit_grid()
        name = wm_model.unique_name(u'New Workset', self._rows)
        row = wm_model.make_new_row(self._next_serial(), name)
        self._rows.append(row)
        try:
            self.UI_txt_search.Text = u''
        except Exception:
            pass
        self._after_change()
        try:
            self.UI_grid.SelectedItem = row
            self.UI_grid.ScrollIntoView(row)
        except Exception:
            pass

    def UIe_btn_clear_edits(self, sender, e):
        self._commit_grid()
        targets = self._ticked()
        if not targets:
            if not any(r.is_staged() for r in self._rows):
                self._alert('There are no staged edits to clear.')
                return
            if not self._confirm('No rows are ticked.\n\nClear ALL staged edits '
                                 '(new rows are removed)?'):
                return
            targets = [r for r in self._rows if not r.IsMissing]
        drop = set()
        for r in targets:
            if not r.reset():
                drop.add(r.Key)
        self._rows = [r for r in self._rows if r.Key not in drop]
        self._after_change()

    # =========================================================================
    # TOOLBAR -- import / export
    # =========================================================================
    def UIe_btn_import(self, sender, e):
        self._commit_grid()
        dlg = OpenFileDialog()
        dlg.Title = 'Worksets Manager -- import a workset list'
        dlg.Filter = wm_io.FILE_FILTER_OPEN
        if dlg.ShowDialog() != DialogResult.OK:
            return
        try:
            entries, warnings = wm_io.read_list(dlg.FileName)
        except wm_io.ListFileError as ex:
            self._alert(u'{0}'.format(ex))
            return
        if not entries:
            msg = u'No workset names found in that file.'
            if warnings:
                msg += u'\n\n' + u'\n'.join(warnings)
            self._alert(msg)
            return

        self._standard = entries
        self._standard_file = os.path.basename(dlg.FileName)
        self._after_change()

        live = [r for r in self._rows if not r.IsMissing]
        on = sum(1 for r in live if r.Standard != wm_model.STANDARD_OFF)
        off = len(live) - on
        missing = sum(1 for r in self._rows if r.IsMissing)
        diff = sum(1 for r in live if r.Standard == wm_model.STANDARD_VIS_DIFF)
        msg = (u'List: {0} name(s) from {1}\n\n'
               u'On the list: {2}\n'
               u'Not on the list: {3}\n'
               u'Missing from the model: {4}\n').format(
                   len(entries), self._standard_file, on, off, missing)
        if diff:
            msg += u'On the list but with a different visibility: {0}\n'.format(diff)
        msg += (u'\nNothing has been staged. Missing names are shown as grey rows -- '
                u'tick them and click Add Missing to stage them as new worksets.')
        if warnings:
            msg += u'\n\nWarnings:\n- ' + u'\n- '.join(warnings)
        self._alert(msg)

    def UIe_btn_add_missing(self, sender, e):
        self._commit_grid()
        missing = [r for r in self._rows if r.IsMissing]
        if not missing:
            self._alert('There are no Missing rows. Import a list first.')
            return
        targets = [r for r in missing if r.IsSelected]
        if not targets:
            if not self._confirm(u'No Missing rows are ticked.\n\nStage all {0} as '
                                 u'new worksets?'.format(len(missing))):
                return
            targets = missing
        for r in targets:
            r.IsMissing = False
            r.IsNew = True
            r.IsSelected = False
        self._after_change()

    def UIe_btn_clear_list(self, sender, e):
        if self._standard is None:
            return
        self._standard = None
        self._standard_file = u''
        self._rows = [r for r in self._rows if not r.IsMissing]
        self._after_change()

    def UIe_btn_export(self, sender, e):
        self._commit_grid()
        live = [r for r in self._rows if not r.IsMissing]
        if not live:
            self._alert('There are no worksets to export.')
            return
        dlg = SaveFileDialog()
        dlg.Title = 'Worksets Manager -- export worksets'
        dlg.Filter = wm_io.FILE_FILTER_SAVE
        dlg.FileName = u'{0} worksets'.format(self._doc_title or u'Model').strip()
        if dlg.ShowDialog() != DialogResult.OK:
            return
        path = dlg.FileName
        if not os.path.splitext(path)[1]:
            path += ('.xlsx', '.csv', '.txt')[max(0, min(2, dlg.FilterIndex - 1))]
        try:
            wm_io.write_list(path, [(r.final_name, r.Visible) for r in live])
        except wm_io.ListFileError as ex:
            self._alert(u'{0}'.format(ex))
            return
        staged = sum(1 for r in live if r.is_staged())
        msg = u'Exported {0} workset(s) to:\n{1}'.format(len(live), path)
        if staged:
            msg += (u'\n\nExported as shown in the grid, including {0} staged '
                    u'change(s) that are not applied yet.'.format(staged))
        self._alert(msg)

    # =========================================================================
    # TOOLBAR -- rename
    # =========================================================================
    def UIe_btn_rename(self, sender, e):
        self._commit_grid()
        config = {
            'find': self.UI_txt_find.Text or u'',
            'replace': self.UI_txt_replace.Text or u'',
            'prefix': self.UI_txt_prefix.Text or u'',
            'suffix': self.UI_txt_suffix.Text or u'',
            'case_sensitive': bool(self.UI_chk_case.IsChecked),
        }
        if not (config['find'] or config['prefix'] or config['suffix']):
            self._alert('Fill in Find, Prefix or Suffix first.')
            return
        if not self._ticked():
            self._alert('Tick the worksets to rename first.')
            return
        # Same transform the Renamer > Worksets button uses -- one rule set.
        from bec_rename_engine import apply_transform
        changed = wm_model.stage_transform(
            self._rows, lambda name: apply_transform(name, config))
        self._after_change()
        if not changed:
            self._alert('None of the ticked names changed.')

    # =========================================================================
    # APPLY / CLOSE
    # =========================================================================
    def UIe_btn_apply(self, sender, e):
        self._commit_grid()
        self._after_change(rebuild=False)

        problems = wm_model.validate(self._rows)
        if problems:
            self._alert(u'Fix these before applying:\n\n- ' + u'\n- '.join(problems))
            return
        cs = wm_model.build_changeset(self._rows)
        if wm_model.changeset_is_empty(cs):
            self._alert('No changes staged.\n\n'
                        '- Edit a name in the grid, or use Stage Rename on ticked rows\n'
                        '- Add Workset, or Import List + Add Missing\n'
                        '- Toggle Visible in all views')
            return

        lines = wm_model.changeset_lines(cs)
        msg = u'Apply {0} change(s)?\n\n'.format(len(lines))
        msg += u'\n'.join(lines[:PREVIEW_LINES])
        if len(lines) > PREVIEW_LINES:
            msg += u'\n... and {0} more'.format(len(lines) - PREVIEW_LINES)
        blocked = self._owned_by_others(cs)
        if blocked:
            msg += (u'\n\nThese are owned by someone else and will be skipped '
                    u'unless they relinquish first:\n- ' + u'\n- '.join(blocked))
        msg += (u'\n\nThe whole Apply is one Undo. Other users see the changes '
                u'after you sync.')
        if MessageBox.Show(msg, self.Title, MessageBoxButton.YesNo) != MessageBoxResult.Yes:
            return

        self.result_action = 'apply'
        self.result_changeset = cs
        self.Close()

    def _owned_by_others(self, cs):
        ids = set([r['id'] for r in cs['renames']] + [v['id'] for v in cs['visibility']])
        out = []
        for r in self._rows:
            if r.Id in ids and r.Owner and r.Owner != u'You':
                out.append(u'"{0}" ({1})'.format(r.OrigName, r.Owner))
        return out

    def UIe_header_btn_close(self, sender, e):
        self.result_action = None
        self.Close()
