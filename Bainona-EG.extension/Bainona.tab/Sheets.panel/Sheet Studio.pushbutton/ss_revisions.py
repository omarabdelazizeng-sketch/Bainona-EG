# -*- coding: utf-8 -*-
"""Sheet Studio P6: Revisions UI, Matrix cell models, and pure helpers.

Provides MatrixCellViewModel, batch revision staging helpers, and OA_NewRevisionWindow
for creating project revisions and editing sheet revision participation.
"""
import datetime
import os
import sys

try:
    from pyrevit import script as _pyrevit_paths  # noqa: F401
except ImportError:
    pass
try:
    import wpf
    from System.Collections.ObjectModel import ObservableCollection
    from System.Windows import Visibility, Thickness, HorizontalAlignment, VerticalAlignment
    from bainona.wpf import OABaseWindow
except (ImportError, Exception):
    wpf = None
    class OABaseWindow(object):
        pass

from bainona.ids import id_int
from bainona.revisions_engine import stage_toggle, calculate_current_revision, preview_current_revisions
from bainona.sheet_studio_logic import natural_sort_key, visible_text

HERE = os.path.dirname(__file__)

try:
    text_type = unicode
    string_types = (basestring,)
except NameError:
    text_type = str
    string_types = (str,)


# =============================================================================
# 1. PURE MATRIX CELL MODELS & VIEW-MODELS
# =============================================================================

class MatrixCellViewModel(object):
    """View model for a single sheet x revision matrix cell."""

    def __init__(self, state, is_staged=False, tooltip=''):
        self.state = state  # 'cloud', 'additional', 'none'
        self.is_staged = is_staged
        self.is_cloud = (state == 'cloud')
        self.is_additional = (state == 'additional')
        self.is_none = (state == 'none')

        if self.is_cloud:
            self.text = u'\u25cf'  # ●
            self.tooltip = tooltip or u'Shown by a revision cloud \u2014 remove the cloud in Revit'
        elif self.is_additional:
            self.text = u'\u2713'  # ✓
            self.tooltip = tooltip or (u'Staged revision' if is_staged else u'Included on sheet')
        else:
            self.text = u''
            self.tooltip = tooltip or (u'Staged removal' if is_staged else u'Not on sheet (click to include)')

    def __repr__(self):
        return 'MatrixCellViewModel(state={0!r}, staged={1!r})'.format(self.state, self.is_staged)


def compute_matrix_cell(sheet_id, rev_id, base_matrix, staged_edits, revisions_by_id):
    """Compute MatrixCellViewModel for a given (sheet_id, rev_id)."""
    sid = id_int(sheet_id)
    rid = id_int(rev_id)
    base_state = base_matrix.get((sid, rid), 'none')
    is_staged = (sid, rid) in staged_edits
    current_state = staged_edits.get((sid, rid), base_state)

    rev = revisions_by_id.get(rid, {})
    is_issued = bool(rev.get('issued', False))

    tooltip = ''
    if current_state == 'cloud':
        tooltip = u'Shown by a revision cloud \u2014 remove the cloud in Revit'
    elif is_issued:
        tooltip = u'Revision has been issued and cannot be modified'
    elif is_staged:
        tooltip = u'Staged: will be included' if current_state == 'additional' else u'Staged: will be removed'

    return MatrixCellViewModel(current_state, is_staged=is_staged, tooltip=tooltip)


def apply_batch_revision_toggle(rows, revision_id, action, base_matrix, staged_edits, revisions_by_id):
    """Apply batch Add/Remove of a revision to selected sheet rows.

    Parameters
    ----------
    rows : list of dict / row objects
    revision_id : int
    action : str ('add' or 'remove')
    base_matrix : dict mapping (sheet_id, rev_id) -> state
    staged_edits : dict mapping (sheet_id, rev_id) -> state
    revisions_by_id : dict mapping rev_id -> revision dict

    Returns
    -------
    tuple
        (new_staged_edits, applied_count, skipped_count)
    """
    rid = id_int(revision_id)
    rev = revisions_by_id.get(rid)
    if not rev:
        return dict(staged_edits), 0, len(rows)

    target_state = 'additional' if action == 'add' else 'none'
    new_edits = dict(staged_edits)
    applied = 0
    skipped = 0

    for r in rows:
        sid = id_int(getattr(r, 'Id', None) or r.get('id'))
        base_state = base_matrix.get((sid, rid), 'none')
        current_state = new_edits.get((sid, rid), base_state)

        if current_state == target_state:
            continue

        result = stage_toggle(current_state, rev, sheet_id=sid, revision_id=rid)
        if result['allowed'] and result['state'] == target_state:
            if target_state == base_state:
                new_edits.pop((sid, rid), None)
            else:
                new_edits[(sid, rid)] = target_state
            applied += 1
        else:
            skipped += 1

    return new_edits, applied, skipped


# =============================================================================
# 2. NEW REVISION DIALOG
# =============================================================================

def _guard(method):
    def wrapped(*args, **kwargs):
        try:
            return method(*args, **kwargs)
        except Exception as ex:
            import traceback
            sys.stderr.write(u'NewRevision error: {0}\n{1}\n'.format(ex, traceback.format_exc()))
    return wrapped


class OA_NewRevisionWindow(OABaseWindow):
    def __init__(self, owner=None):
        self.result_data = None
        wpf.LoadComponent(self, os.path.join(HERE, 'NewRevisionUI.xaml'))
        super(OA_NewRevisionWindow, self).__init__()

        from ss_window import initialise_dialog
        if owner is not None:
            initialise_dialog(self, owner)

        # Pre-fill date with today's ISO date
        today_str = datetime.date.today().strftime('%Y-%m-%d')
        self.UI_date.Text = today_str
        self.Loaded += lambda sender, e: self.UI_description.Focus()

    @_guard
    def UIe_header_drag(self, sender, e):
        self.DragMove()

    @_guard
    def UIe_header_btn_close(self, sender, e):
        self.Close()

    @_guard
    def UIe_btn_create(self, sender, e):
        desc = self.UI_description.Text.strip()
        date = self.UI_date.Text.strip()
        issued_to = self.UI_issued_to.Text.strip()
        issued_by = self.UI_issued_by.Text.strip()

        self.result_data = {
            'description': desc,
            'date': date,
            'issued_to': issued_to,
            'issued_by': issued_by,
        }
        self.Close()

    @_guard
    def UIe_btn_cancel(self, sender, e):
        self.Close()
