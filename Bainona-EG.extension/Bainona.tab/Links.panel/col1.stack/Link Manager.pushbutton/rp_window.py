# -*- coding: utf-8 -*-
# Link Manager -- Bulk Repath sub-dialog (data collection only, no Revit writes).
# Author: Omar Abdelaziz
#
# Pure Python find/replace over the stored path root of the selected links.
# The window computes the preview (new path + does-it-resolve-on-disk check)
# entirely in-process; it never touches the Revit API. On Apply it stashes the
# list of resolvable (link_id, new_path) changes into self.result_changes and
# closes -- script.py performs the actual RevitLinkType.LoadFrom writes after
# ShowDialog() returns, per the tool's no-writes-in-ShowDialog rule.

import os
import clr
clr.AddReference('PresentationFramework')
clr.AddReference('PresentationCore')

import wpf
from System.Windows import MessageBox, MessageBoxButton
from System.Collections.ObjectModel import ObservableCollection
from bainona.wpf import OABaseWindow

PATH_XAML = os.path.join(os.path.dirname(__file__), 'RepathUI.xaml')

# Label constants for the Resolves column / apply logic
_RESOLVE_YES      = 'Yes'
_RESOLVE_NO       = 'No'
_RESOLVE_NOMATCH  = 'No match'
_RESOLVE_SKIP     = 'Skipped (cloud)'
_DASH             = u'—'


def _ireplace(text, old, new):
    """
    Case-insensitive replace-all of `old` with `new` in `text`.
    Windows/UNC server roots are case-insensitive, so a relocated-server swap
    (e.g. \\\\OLDNAS\\ -> \\\\NEWNAS\\) must match regardless of case. `new` is
    substituted verbatim (preserving the case the user typed).
    """
    if not old:
        return text
    result = []
    low_text = text.lower()
    low_old = old.lower()
    i = 0
    while True:
        j = low_text.find(low_old, i)
        if j == -1:
            result.append(text[i:])
            break
        result.append(text[i:j])
        result.append(new)
        i = j + len(old)
    return ''.join(result)


# =============================================================================
# DATA CLASS
# =============================================================================

class RepathRow(object):
    """One preview row. Plain object; the grid binds read-only."""
    def __init__(self, link_id, name, current_path, path_status):
        self.LinkId      = link_id
        self.Name        = name
        self.CurrentPath = current_path or _DASH
        self.PathStatus  = path_status      # 'OK' / 'Missing' / 'Unknown'
        self.NewPath     = _DASH
        self.Resolves    = _DASH
        self.WillApply   = False            # only True for changed + resolvable


# =============================================================================
# WINDOW CLASS
# =============================================================================

class OA_RepathWindow(OABaseWindow):
    """
    Find/Replace-root preview dialog. No Revit writes happen here.
    On Apply, self.result_apply = True and self.result_changes holds the
    list of (link_id, new_path) for rows that changed AND resolve on disk.
    """

    def __init__(self, row_specs):
        """
        row_specs : list of (link_id, name, current_path, path_status) tuples
                    for the links the user ticked in the main window.
        """
        wpf.LoadComponent(self, PATH_XAML)
        super(OA_RepathWindow, self).__init__()   # injects OAStyles

        self.result_apply   = False
        self.result_changes = []   # list of (link_id, new_path)

        self._rows = [RepathRow(lid, name, path, pstat)
                      for (lid, name, path, pstat) in row_specs]
        self._previewed = False
        self._preview_texts = None     # (find, replace) used by the last Preview

        self._collection = ObservableCollection[RepathRow]()
        self._rebuild_collection()
        self.UI_preview_grid.ItemsSource = self._collection

    # =========================================================================
    # HELPERS
    # =========================================================================
    def _rebuild_collection(self):
        self._collection.Clear()
        for row in self._rows:
            self._collection.Add(row)

    def _compute_preview(self):
        """Recomputes NewPath / Resolves / WillApply for every row."""
        find    = (self.UI_find.Text or '').strip()
        replace = (self.UI_replace.Text or '').strip()

        changed, resolvable, skipped = 0, 0, 0
        for row in self._rows:
            # Cloud / RSN / BIM 360 (and any unresolved) links are never repathed.
            if row.PathStatus == 'Unknown':
                row.NewPath   = _DASH
                row.Resolves  = _RESOLVE_SKIP
                row.WillApply = False
                skipped += 1
                continue

            cur = row.CurrentPath if row.CurrentPath != _DASH else ''
            if find and find.lower() in cur.lower():
                new = _ireplace(cur, find, replace)
                row.NewPath = new
                if new == cur:
                    row.Resolves  = _RESOLVE_NOMATCH
                    row.WillApply = False
                    continue
                changed += 1
                exists = False
                try:
                    exists = os.path.isfile(new)
                except Exception:
                    exists = False
                if exists:
                    row.Resolves  = _RESOLVE_YES
                    row.WillApply = True
                    resolvable += 1
                else:
                    row.Resolves  = _RESOLVE_NO
                    row.WillApply = False
            else:
                row.NewPath   = cur or _DASH
                row.Resolves  = _RESOLVE_NOMATCH
                row.WillApply = False

        self._previewed = True
        self._preview_texts = (find, replace)
        self._rebuild_collection()
        self.UI_status_label.Text = (
            '{0} match(es), {1} resolve on disk (will apply), {2} skipped (cloud).'
            .format(changed, resolvable, skipped))

    # =========================================================================
    # HANDLERS
    # =========================================================================
    def UIe_btn_preview(self, sender, e):
        find = (self.UI_find.Text or '').strip()
        if not find:
            MessageBox.Show(
                'Enter the path root to find first.', 'Bulk Repath', MessageBoxButton.OK)
            return
        self._compute_preview()

    def UIe_btn_apply(self, sender, e):
        if not self._previewed:
            MessageBox.Show(
                'Click Preview first and review the proposed paths.',
                'Bulk Repath', MessageBoxButton.OK)
            return
        now = ((self.UI_find.Text or '').strip(),
               (self.UI_replace.Text or '').strip())
        if now != self._preview_texts:
            MessageBox.Show(
                'Find/Replace changed since the last Preview -- click Preview again.',
                'Bulk Repath', MessageBoxButton.OK)
            return
        changes = [(row.LinkId, row.NewPath) for row in self._rows if row.WillApply]
        if not changes:
            MessageBox.Show(
                'Nothing to apply -- no changed path resolves on disk.\n'
                'Only links whose new path exists are repathed.',
                'Bulk Repath', MessageBoxButton.OK)
            return
        self.result_apply   = True
        self.result_changes = changes
        self.Close()

    def UIe_btn_cancel(self, sender, e):
        self.result_apply   = False
        self.result_changes = []
        self.Close()

    # UIe_header_drag and UIe_header_btn_close are inherited from OABaseWindow.
