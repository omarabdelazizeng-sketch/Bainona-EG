# -*- coding: utf-8 -*-
# sbc_window.py -- WPF window for Scope Box Copy. NO Revit writes here.
# Author: Omar Abdelaziz

import os

import wpf
from System.Collections.ObjectModel import ObservableCollection
from System.Windows import Visibility

from Autodesk.Revit.DB import (
    BuiltInParameter,
    ElementId,
    FilteredElementCollector,
    View,
)

from bainona.geometry import shared_coords_transform
from bainona.views import get_element_name, get_scope_box_elements
from bainona.wpf import OABaseWindow

PATH_XAML = os.path.join(os.path.dirname(__file__), 'ScopeBoxCopyUI.xaml')


# =============================================================================
# DATA ROWS  (plain Python objects -- IronPython INotifyPropertyChanged is
# unreliable, so the grids are refreshed explicitly instead)
# =============================================================================

class DocChoice(object):
    """One entry in the source-model combo."""

    def __init__(self, doc, label):
        self.Doc   = doc
        self.Label = label


class ScopeBoxRow(object):
    """One scope box in the source model."""

    def __init__(self, box_id, name, extents):
        self.IsSelected = True
        self.BoxId      = box_id     # ElementId in the SOURCE document
        self.Name       = name
        self.Extents    = extents
        self.InTargets  = '-'        # filled by _refresh_collisions()


class TargetDocRow(object):
    """One open document offered as a copy target."""

    def __init__(self, doc, title, location, worksharing, can_select, note):
        self.IsSelected    = False
        self.Doc           = doc
        self.Title         = title
        self.Location      = location
        self.Worksharing   = worksharing
        self.CanSelect     = can_select
        self.Note          = note
        self.ExistingCount = 0
        self.BoxNames      = set()   # lowercased scope box names already present
        self.ViewCounts    = None    # {lowercased box name: view count}, lazy


# =============================================================================
# WINDOW
# =============================================================================

class OA_ScopeBoxCopyWindow(OABaseWindow):
    """
    Data-collection window. No Revit writes happen here.

    Result contract read by script.py after ShowDialog():

      result_action == 'copy'
          result_source_doc  = Document
          result_box_ids     = [ElementId]   (in the source document)
          result_target_docs = [Document]    (source always excluded)
          result_collision   = 'skip' | 'replace'
          result_basis       = 'internal' | 'shared'
          result_save        = bool

      result_action is None  -> user cancelled
    """

    def __init__(self, app, active_doc):
        wpf.LoadComponent(self, PATH_XAML)
        super(OA_ScopeBoxCopyWindow, self).__init__()   # injects OAStyles

        self.app        = app
        self.active_doc = active_doc

        # --- result contract -------------------------------------------------
        self.result_action      = None
        self.result_source_doc  = None
        self.result_box_ids     = []
        self.result_target_docs = []
        self.result_collision   = 'skip'
        self.result_basis       = 'internal'
        self.result_save        = False

        # --- state -----------------------------------------------------------
        self._suppress    = True     # blocks handlers during programmatic setup
        self._all_boxes   = []
        self._all_targets = []
        self._box_rows    = ObservableCollection[ScopeBoxRow]()
        self._target_rows = ObservableCollection[TargetDocRow]()

        self.UI_boxes_grid.ItemsSource   = self._box_rows
        self.UI_targets_grid.ItemsSource = self._target_rows

        self._load_sources()
        self._suppress = False

        self._reload_for_source()

    # =========================================================================
    # SETUP
    # =========================================================================

    def _candidate_docs(self):
        """
        Open documents this tool may read from or write to.

        Linked documents are excluded -- a transaction on a linked document
        throws. Family documents have no scope boxes.
        """
        docs = []
        try:
            for d in self.app.Documents:
                try:
                    if d.IsLinked or d.IsFamilyDocument:
                        continue
                except Exception:
                    continue
                docs.append(d)
        except Exception:
            pass
        return docs

    def _doc_title(self, doc):
        try:
            return doc.Title or 'Untitled'
        except Exception:
            return 'Untitled'

    def _doc_location(self, doc):
        """'Cloud (ACC)', the containing folder, or 'Not saved'."""
        try:
            if getattr(doc, 'IsModelInCloud', False):
                return 'Cloud (ACC)'
        except Exception:
            pass
        try:
            path = doc.PathName or ''
        except Exception:
            path = ''
        if not path:
            return 'Not saved'
        folder = os.path.dirname(path)
        return folder or path

    def _doc_worksharing(self, doc):
        try:
            if not doc.IsWorkshared:
                return 'Single-user'
            if getattr(doc, 'IsDetached', False):
                return 'Detached'
            return 'Workshared'
        except Exception:
            return '-'

    def _load_sources(self):
        """Fill the source combo with every candidate document."""
        choices = []
        for d in self._candidate_docs():
            label = '{0}  --  {1}'.format(self._doc_title(d), self._doc_location(d))
            choices.append(DocChoice(d, label))

        self.UI_source_combo.ItemsSource = choices

        # Default to the active document when it is among the candidates.
        picked = 0
        for i, choice in enumerate(choices):
            if choice.Doc.Equals(self.active_doc):
                picked = i
                break
        if choices:
            self.UI_source_combo.SelectedIndex = picked

    def _selected_source_doc(self):
        choice = self.UI_source_combo.SelectedItem
        return choice.Doc if choice is not None else None

    def _reload_for_source(self):
        """Rebuild both grids for the currently selected source document."""
        src = self._selected_source_doc()
        if src is None:
            return

        self._suppress = True
        try:
            self._load_boxes(src)
            self._load_targets(src)
        finally:
            self._suppress = False

        self._refresh_collisions()
        self._update_status()

    def _load_boxes(self, src_doc):
        """Read every scope box in the source document into the left grid."""
        self._all_boxes = []
        for sb in get_scope_box_elements(src_doc):
            self._all_boxes.append(ScopeBoxRow(
                sb.Id, get_element_name(sb), self._extents_text(sb)))

        self._box_rows.Clear()
        for row in self._all_boxes:
            self._box_rows.Add(row)

        if not self._all_boxes:
            self.UI_source_hint.Text = 'This model has no scope boxes.'
        else:
            self.UI_source_hint.Text = '{0} scope box(es) found.'.format(
                len(self._all_boxes))

    def _extents_text(self, scope_box):
        """
        Axis-aligned bounding-box size in feet, as an identification aid.
        A rotated scope box reports a larger box than its own footprint --
        this column is for telling boxes apart, not for measurement.
        """
        try:
            bb = scope_box.get_BoundingBox(None)
            if bb is None:
                return '-'
            return '{0:.0f} x {1:.0f} x {2:.0f}'.format(
                abs(bb.Max.X - bb.Min.X),
                abs(bb.Max.Y - bb.Min.Y),
                abs(bb.Max.Z - bb.Min.Z))
        except Exception:
            return '-'

    def _load_targets(self, src_doc):
        """Every candidate document except the source becomes a target row."""
        previously_ticked = set()
        for row in self._all_targets:
            if row.IsSelected:
                previously_ticked.add(self._doc_title(row.Doc))

        self._all_targets = []
        for d in self._candidate_docs():
            if d.Equals(src_doc):
                continue

            can_select = True
            note       = ''
            try:
                if d.IsReadOnly:
                    can_select = False
                    note       = 'Read-only'
            except Exception:
                pass

            row = TargetDocRow(
                d,
                self._doc_title(d),
                self._doc_location(d),
                self._doc_worksharing(d),
                can_select,
                note)

            for sb in get_scope_box_elements(d):
                name = get_element_name(sb)
                if name:
                    row.BoxNames.add(name.lower())
            row.ExistingCount = len(row.BoxNames)

            # Keep ticks across a source change where the model is still listed.
            if can_select and row.Title in previously_ticked:
                row.IsSelected = True

            self._all_targets.append(row)

        self._target_rows.Clear()
        for row in self._all_targets:
            self._target_rows.Add(row)

    # =========================================================================
    # DERIVED STATE
    # =========================================================================

    def _ticked_targets(self):
        return [r for r in self._all_targets if r.IsSelected and r.CanSelect]

    def _ticked_boxes(self):
        return [r for r in self._all_boxes if r.IsSelected]

    def _refresh_collisions(self):
        """
        Fill the 'In Targets' column: how many ticked targets already hold a
        scope box of that name.
        """
        targets = self._ticked_targets()
        for row in self._all_boxes:
            if not targets:
                row.InTargets = '-'
                continue
            key = (row.Name or '').lower()
            hits = len([t for t in targets if key in t.BoxNames])
            row.InTargets = '{0} / {1}'.format(hits, len(targets))
        self.UI_boxes_grid.Items.Refresh()

    def _ensure_view_counts(self, target_row):
        """
        Lazily count, per scope box name, how many views in this target are
        assigned to it. Only needed for the Replace warning, so it is computed
        on demand and cached -- a full view sweep per open document is wasted
        work when the user stays on Skip.
        """
        if target_row.ViewCounts is not None:
            return target_row.ViewCounts

        counts = {}
        try:
            # OfClass(View) includes view templates -- a template can carry a
            # scope box too, and losing that assignment is just as damaging.
            views = FilteredElementCollector(target_row.Doc).OfClass(
                View).WhereElementIsNotElementType()
            for v in views:
                try:
                    param = v.get_Parameter(
                        BuiltInParameter.VIEWER_VOLUME_OF_INTEREST_CROP)
                    if param is None:
                        continue
                    sb_id = param.AsElementId()
                    if sb_id is None or sb_id == ElementId.InvalidElementId:
                        continue
                    sb = target_row.Doc.GetElement(sb_id)
                    if sb is None:
                        continue
                    key = (get_element_name(sb) or '').lower()
                    if key:
                        counts[key] = counts.get(key, 0) + 1
                except Exception:
                    continue
        except Exception:
            pass

        target_row.ViewCounts = counts
        return counts

    def _collision_warning(self):
        """Text for the Replace warning, or '' when nothing would be re-pointed."""
        if not self.UI_rb_replace.IsChecked:
            return ''

        box_names = [(r.Name or '').lower() for r in self._ticked_boxes()]
        if not box_names:
            return ''

        replaced = 0
        views    = 0
        for t in self._ticked_targets():
            counts = self._ensure_view_counts(t)
            for key in box_names:
                if key in t.BoxNames:
                    replaced += 1
                    views    += counts.get(key, 0)

        if not replaced:
            return ''
        return ('REPLACE: {0} existing scope box(es) will be deleted and '
                're-copied. {1} view(s)/template(s) currently using them will '
                'be re-pointed at the new boxes automatically.'.format(
                    replaced, views))

    def _basis_warning(self):
        """Text for the shared-coordinates mismatch warning, or ''."""
        if not self.UI_rb_shared.IsChecked:
            return ''
        src = self._selected_source_doc()
        if src is None:
            return ''

        messages = []
        for t in self._ticked_targets():
            try:
                _, warning = shared_coords_transform(src, t.Doc)
            except Exception as ex:
                warning = 'could not be computed ({0})'.format(str(ex))
            if warning:
                messages.append('{0}: {1}'.format(t.Title, warning))

        if not messages:
            return ''
        return 'SHARED COORDINATES -- ' + '  |  '.join(messages)

    def _update_status(self):
        """Refresh the footer summary and the gold warning strip."""
        boxes   = len(self._ticked_boxes())
        targets = len(self._ticked_targets())
        self.UI_status_label.Text = '{0} scope box(es) -> {1} target model(s).'.format(
            boxes, targets)

        parts = []
        for text in (self._collision_warning(), self._basis_warning()):
            if text:
                parts.append(text)

        if parts:
            self.UI_warning_label.Text       = '\n'.join(parts)
            self.UI_warning_label.Visibility = Visibility.Visible
        else:
            self.UI_warning_label.Text       = ''
            self.UI_warning_label.Visibility = Visibility.Collapsed

    # =========================================================================
    # EVENTS
    # =========================================================================

    def UIe_source_changed(self, sender, e):
        if getattr(self, '_suppress', True):
            return
        self._reload_for_source()

    def UIe_box_check_clicked(self, sender, e):
        if getattr(self, '_suppress', True):
            return
        self._refresh_collisions()
        self._update_status()

    def UIe_target_check_clicked(self, sender, e):
        if getattr(self, '_suppress', True):
            return
        self._refresh_collisions()
        self._update_status()

    def UIe_option_changed(self, sender, e):
        # IsChecked="True" on the default radios fires Checked during
        # wpf.LoadComponent -- before __init__ has assigned any state. getattr
        # with a default is what keeps that first call harmless.
        if getattr(self, '_suppress', True):
            return
        self._update_status()

    def UIe_btn_boxes_all(self, sender, e):
        self._set_all(self._all_boxes, True)
        self.UI_boxes_grid.Items.Refresh()
        self._refresh_collisions()
        self._update_status()

    def UIe_btn_boxes_none(self, sender, e):
        self._set_all(self._all_boxes, False)
        self.UI_boxes_grid.Items.Refresh()
        self._refresh_collisions()
        self._update_status()

    def UIe_btn_targets_all(self, sender, e):
        for row in self._all_targets:
            row.IsSelected = bool(row.CanSelect)
        self.UI_targets_grid.Items.Refresh()
        self._refresh_collisions()
        self._update_status()

    def UIe_btn_targets_none(self, sender, e):
        self._set_all(self._all_targets, False)
        self.UI_targets_grid.Items.Refresh()
        self._refresh_collisions()
        self._update_status()

    def _set_all(self, rows, value):
        for row in rows:
            row.IsSelected = value

    def UIe_btn_copy(self, sender, e):
        src = self._selected_source_doc()
        if src is None:
            self._alert('Pick a source model first.')
            return

        boxes = self._ticked_boxes()
        if not boxes:
            self._alert('Tick at least one scope box to copy.')
            return

        targets = self._ticked_targets()
        if not targets:
            self._alert('Tick at least one target model.')
            return

        collision = 'replace' if self.UI_rb_replace.IsChecked else 'skip'

        if collision == 'replace':
            warning = self._collision_warning()
            if warning and not self._confirm(
                    warning + '\n\nDeleting and re-copying cannot be undone '
                              'once the models are saved. Continue?'):
                return

        self.result_source_doc  = src
        self.result_box_ids     = [r.BoxId for r in boxes]
        self.result_target_docs = [t.Doc for t in targets]
        self.result_collision   = collision
        self.result_basis       = 'shared' if self.UI_rb_shared.IsChecked else 'internal'
        self.result_save        = bool(self.UI_chk_save.IsChecked)
        self.result_action      = 'copy'
        self.Close()

    def UIe_btn_cancel(self, sender, e):
        self.result_action = None
        self.Close()

    # UIe_header_drag, UIe_header_btn_close, UIe_header_btn_minimize and
    # UIe_header_btn_maximize are inherited from OABaseWindow.
