# -*- coding: utf-8 -*-
# boundary_window.py -- WPF settings window for boundary-defined ramps.
# NO Revit writes here. Choices are stashed on result_* and acted on in script.py.

import os
import traceback

import clr
clr.AddReference('PresentationFramework')
clr.AddReference('PresentationCore')

from pyrevit import script as pyscript  # must come before 'import wpf' to init PyRevit paths

import wpf
from System import Action
from System.Collections.ObjectModel import ObservableCollection
from System.Windows import MessageBox, MessageBoxButton, MessageBoxImage
from System.Windows.Threading import DispatcherPriority
from bainona.ids import id_int
from bainona.wpf import OABaseWindow
from Microsoft.Win32 import OpenFileDialog
from Autodesk.Revit.DB import FilteredElementCollector, FloorType, Level

import ramp_standards
import rb_geometry as geo
from floor_window import _get_unit_label, _parse_to_internal

PATH_XAML = os.path.join(os.path.dirname(__file__), 'boundary_ui.xaml')

# feet per display unit, for turning internal lengths back into readable text
_FROM_FEET = {
    'mm': 304.8,
    'cm': 30.48,
    'm':  0.3048,
    'ft': 1.0,
    'in': 12.0,
}

# Anything past this reads as a modelling mistake rather than a ramp.
_ABSURD_SLOPE = 0.50

# Rise mismatch we are willing to call "lands on the level" (1 mm).
_RISE_TOL = 0.001 / 0.3048


class SegmentRow(object):
    """One slope segment -- one of the axis lines the user picked.

    Plain Python object, no INotifyPropertyChanged (unreliable under
    IronPython). Only SlopeText is written back by the grid; every computed
    field is refreshed by rebuilding the collection.
    """

    def __init__(self, index, length_ft, length_text, slope_text):
        self.Index       = index
        self.LengthFt    = length_ft
        self.Label       = str(index + 1)
        self.LengthText  = length_text
        self.SlopeText   = slope_text
        self.ResolvedText = ''


class BoundaryRampWindow(OABaseWindow):

    def __init__(self, doc, seg_lengths_ft):
        wpf.LoadComponent(self, PATH_XAML)
        super(BoundaryRampWindow, self).__init__()   # injects OAStyles

        self.doc          = doc
        self.config       = pyscript.get_config()
        self._raw_lengths = list(seg_lengths_ft)
        self.seg_lengths  = list(seg_lengths_ft)
        self.unit         = _get_unit_label(doc) or 'ft'
        self._suspend     = True     # block recompute while we populate

        # Result fields -- lengths in internal feet, slopes dimensionless
        self.result_action         = None
        self.result_floor_type_id  = None
        self.result_base_level_id  = None
        self.result_base_offset    = 0.0
        self.result_top_level_id   = None
        self.result_top_offset     = 0.0
        self.result_slopes         = []
        self.result_clamp_outside  = False
        self.result_reverse        = False
        self.result_polygonise     = False
        self.result_standard       = None

        self._rows = []
        self._resolved = []          # slopes after the Auto row is solved
        self._valid = False

        self._load_floor_types()
        self._load_levels()
        self._restore_config()
        self._apply_reverse()
        self._build_rows()
        self._load_auto_combo()
        self._load_standards()

        self._suspend = False
        self._recompute()

    # =========================================================================
    # UNITS
    # =========================================================================

    def _fmt_len(self, ft):
        """Internal feet -> a readable length in the document's unit."""
        factor = _FROM_FEET.get(self.unit, 1.0)
        v = ft * factor
        if self.unit == 'mm':
            return '{0:.0f} mm'.format(v)
        return '{0:.3f} {1}'.format(v, self.unit)

    # =========================================================================
    # SETUP
    # =========================================================================

    def _load_floor_types(self):
        try:
            types = [t for t in FilteredElementCollector(self.doc)
                     .OfClass(FloorType).ToElements() if t.IsValidObject]
            self.UI_combo_types.ItemsSource = types
            if types:
                last_id = self.config.get_option('brb_last_type_id', -1)
                idx = next((i for i, t in enumerate(types)
                            if id_int(t.Id) == last_id), 0)
                self.UI_combo_types.SelectedIndex = idx
        except Exception:
            pass

    def _load_levels(self):
        try:
            levels = sorted(
                FilteredElementCollector(self.doc).OfClass(Level).ToElements(),
                key=lambda lv: getattr(lv, 'ProjectElevation', getattr(lv, 'Elevation', 0.0)))
            self._levels = list(levels)
            self.UI_combo_base_level.ItemsSource = self._levels
            self.UI_combo_top_level.ItemsSource  = self._levels
            if not self._levels:
                return

            base_idx = 0
            top_idx  = min(1, len(self._levels) - 1)
            try:
                gen_lv = getattr(self.doc.ActiveView, 'GenLevel', None)
                if gen_lv:
                    base_idx = next((i for i, lv in enumerate(self._levels)
                                     if lv.Id == gen_lv.Id), 0)
                    top_idx = min(base_idx + 1, len(self._levels) - 1)
            except Exception:
                pass

            saved_base = self.config.get_option('brb_base_level', '')
            saved_top  = self.config.get_option('brb_top_level', '')
            if saved_base:
                found = next((i for i, lv in enumerate(self._levels)
                              if lv.Name == saved_base), -1)
                if found >= 0:
                    base_idx = found
            if saved_top:
                found = next((i for i, lv in enumerate(self._levels)
                              if lv.Name == saved_top), -1)
                if found >= 0:
                    top_idx = found

            self.UI_combo_base_level.SelectedIndex = base_idx
            self.UI_combo_top_level.SelectedIndex  = top_idx
        except Exception:
            self._levels = []

    def _apply_reverse(self):
        """Order seg_lengths base-end first.

        Which way the axis runs depends on how the lines were drawn and picked,
        which the user cannot see. Rather than guess, row 1 always means the
        segment at the base level and this checkbox says which physical end
        that is.
        """
        self.seg_lengths = list(self._raw_lengths)
        if bool(self.UI_chk_reverse.IsChecked):
            self.seg_lengths.reverse()

    def _build_rows(self):
        saved = self.config.get_option('brb_slopes', [])
        self._rows = []
        for i, L in enumerate(self.seg_lengths):
            txt = ''
            if i < len(saved):
                txt = str(saved[i])
            if not txt:
                txt = '6%' if len(self.seg_lengths) > 1 else '10%'
            self._rows.append(SegmentRow(i, L, self._fmt_len(L), txt))

        self._collection = ObservableCollection[object]()
        self._refresh_collection()
        self.UI_profile_grid.ItemsSource = self._collection

        if len(self.seg_lengths) == 1:
            self.UI_lbl_profile_hint.Text = (
                'One axis line picked, so the ramp has a single slope. Pick '
                'several lines end to end next time to get a transition.')

    def _refresh_collection(self):
        """Re-seat the rows so the computed column redraws.

        Plain Python objects raise no change notification under IronPython, so
        a rebuild is the only way to refresh a bound column. It resets grid
        selection, so callers avoid it when nothing changed.
        """
        try:
            self._collection.Clear()
            for r in self._rows:
                self._collection.Add(r)
        except Exception:
            pass

    def _load_auto_combo(self):
        items = ['Nothing — use the slopes exactly as typed']
        for i in range(len(self.seg_lengths)):
            items.append('Segment {0}'.format(i + 1))
        self.UI_combo_auto.ItemsSource = items

        # Default: the longest segment, which on a car ramp is the main run.
        default = 0
        if len(self.seg_lengths) > 1:
            longest = max(range(len(self.seg_lengths)),
                          key=lambda i: self.seg_lengths[i])
            default = longest + 1

        saved = self.config.get_option('brb_auto_index', -2)
        if isinstance(saved, int) and 0 <= saved < len(items):
            default = saved
        self.UI_combo_auto.SelectedIndex = default

    def _load_standards(self):
        try:
            standards = ramp_standards.get_all_standards()
            self.UI_combo_standards.ItemsSource = standards
            if standards:
                last = self.config.get_option('brb_last_standard', '')
                idx  = next((i for i, s in enumerate(standards)
                             if s.Name == last), 0)
                self.UI_combo_standards.SelectedIndex = idx
        except Exception:
            pass

    def _restore_config(self):
        try:
            self.UI_txt_base_offset.Text = self.config.get_option('brb_base_offset_raw', '0')
            self.UI_txt_top_offset.Text  = self.config.get_option('brb_top_offset_raw', '0')
            self.UI_chk_reverse.IsChecked    = bool(self.config.get_option('brb_reverse', False))
            self.UI_chk_clamp.IsChecked      = bool(self.config.get_option('brb_clamp', False))
            self.UI_chk_polygonise.IsChecked = bool(self.config.get_option('brb_polygonise', False))
            check_enabled = bool(self.config.get_option('brb_check_enabled', False))
            self.UI_chk_standards.IsChecked = check_enabled
            self.UI_standards_row.IsEnabled = check_enabled
            self.UI_standards_row.Opacity   = 1.0 if check_enabled else 0.35
        except Exception:
            pass

    def _save_config(self):
        try:
            self.config.brb_base_offset_raw = self.UI_txt_base_offset.Text
            self.config.brb_top_offset_raw  = self.UI_txt_top_offset.Text
            self.config.brb_slopes    = [r.SlopeText for r in self._rows]
            self.config.brb_auto_index = self.UI_combo_auto.SelectedIndex
            self.config.brb_reverse    = bool(self.UI_chk_reverse.IsChecked)
            self.config.brb_clamp      = bool(self.UI_chk_clamp.IsChecked)
            self.config.brb_polygonise = bool(self.UI_chk_polygonise.IsChecked)
            if self.UI_combo_types.SelectedItem:
                self.config.brb_last_type_id = id_int(self.UI_combo_types.SelectedItem.Id)
            if self.UI_combo_base_level.SelectedItem:
                self.config.brb_base_level = self.UI_combo_base_level.SelectedItem.Name
            if self.UI_combo_top_level.SelectedItem:
                self.config.brb_top_level = self.UI_combo_top_level.SelectedItem.Name
            if self.UI_combo_standards.SelectedItem:
                self.config.brb_last_standard = self.UI_combo_standards.SelectedItem.Name
            self.config.brb_check_enabled = bool(self.UI_chk_standards.IsChecked)
            pyscript.save_config()
        except Exception:
            pass

    # =========================================================================
    # LIVE RECOMPUTE
    # =========================================================================

    def _target_rise(self):
        """Internal feet from base level+offset to top level+offset, or None."""
        base_lv = self.UI_combo_base_level.SelectedItem
        top_lv  = self.UI_combo_top_level.SelectedItem
        if base_lv is None or top_lv is None:
            return None
        base_off = _parse_to_internal(self.UI_txt_base_offset.Text)
        top_off  = _parse_to_internal(self.UI_txt_top_offset.Text)
        if base_off is None:
            base_off = 0.0
        if top_off is None:
            top_off = 0.0
        base_elev = getattr(base_lv, 'ProjectElevation', getattr(base_lv, 'Elevation', 0.0))
        top_elev  = getattr(top_lv, 'ProjectElevation', getattr(top_lv, 'Elevation', 0.0))
        return (top_elev + top_off) - (base_elev + base_off)

    def _auto_index(self):
        """Row index the user asked us to solve, or -1 for none."""
        return self.UI_combo_auto.SelectedIndex - 1

    def _recompute(self):
        """Resolve every slope and describe the result. No Revit calls."""
        if self._suspend:
            return
        try:
            self._valid = False
            problems = []

            target = self._target_rise()
            if target is None:
                self._set_status('Pick a base and a top level.', 'warn')
                return

            slopes = []
            for r in self._rows:
                m = geo.parse_slope(r.SlopeText)
                slopes.append(0.0 if m is None else m)

            auto_i = self._auto_index()

            for i, r in enumerate(self._rows):
                if i == auto_i:
                    continue
                if geo.parse_slope(r.SlopeText) is None:
                    problems.append(
                        'Segment {0} has no readable slope.'.format(i + 1))

            if auto_i >= 0:
                solved, err = geo.solve_auto_slope(
                    self.seg_lengths, slopes, auto_i, target)
                if err:
                    self._set_status(err, 'bad')
                    return
                slopes[auto_i] = solved

            self._resolved = slopes

            prof = geo.Profile(self.seg_lengths, slopes, 0.0)
            achieved = prof.total_rise
            miss = achieved - target

            changed = False
            for i, r in enumerate(self._rows):
                tag = '  (solved)' if i == auto_i else ''
                text = geo.format_slope(slopes[i]) + tag
                if text != r.ResolvedText:
                    r.ResolvedText = text
                    changed = True
            if changed:
                self._refresh_collection()

            for i, m in enumerate(slopes):
                if abs(m) > _ABSURD_SLOPE:
                    problems.append(
                        'Segment {0} works out at {1} — check the levels and '
                        'the axis lengths.'.format(i + 1, geo.format_slope(m)))
                elif target > 0 and m < 0:
                    problems.append(
                        'Segment {0} falls while the ramp overall climbs.'.format(i + 1))
                elif target < 0 and m > 0:
                    problems.append(
                        'Segment {0} climbs while the ramp overall falls.'.format(i + 1))

            lines = []
            lines.append('Total run {0} over {1} segment{2}.'.format(
                self._fmt_len(prof.total_length), len(self.seg_lengths),
                '' if len(self.seg_lengths) == 1 else 's'))

            if abs(miss) <= _RISE_TOL:
                lines.append('Rise {0} — lands exactly on the top level.'.format(
                    self._fmt_len(achieved)))
                level = 'ok'
            else:
                lines.append(
                    'Rise {0}, but the top level needs {1}. The ramp will end '
                    '{2} {3} the top level.'.format(
                        self._fmt_len(achieved), self._fmt_len(target),
                        self._fmt_len(abs(miss)),
                        'above' if miss > 0 else 'below'))
                level = 'warn'

            if problems:
                lines.extend(problems)
                level = 'bad' if any('works out at' in p for p in problems) else 'warn'

            self._valid = not any('no readable slope' in p for p in problems)
            self._set_status('\n'.join(lines), level)

        except Exception:
            self._set_status(traceback.format_exc(), 'bad')

    def _set_status(self, text, level):
        self.UI_lbl_status.Text = text
        if level == 'ok':
            self.UI_status_border.Background = self.TryFindResource('BrandSuccessSoft')
        elif level == 'bad':
            self.UI_status_border.Background = self.TryFindResource('BrandDangerSoft')
        else:
            self.UI_status_border.Background = self.TryFindResource('BrandCautionSoft')

    # =========================================================================
    # HEADER CHROME
    # =========================================================================
    # UIe_header_drag, UIe_header_btn_close, UIe_header_btn_minimize and
    # UIe_header_btn_maximize are inherited from OABaseWindow.

    # =========================================================================
    # HANDLERS
    # =========================================================================

    def UIe_inputs_changed(self, sender, e):
        self._recompute()

    def UIe_chk_reverse_changed(self, sender, e):
        """Re-point the profile at the other end of the axis.

        The typed slopes stay on their row, because a row means a position in
        the ramp (base end first), not a particular line the user picked.
        """
        texts = [r.SlopeText for r in self._rows]
        self._suspend = True
        try:
            self._apply_reverse()
            for i, r in enumerate(self._rows):
                r.LengthFt = self.seg_lengths[i]
                r.LengthText = self._fmt_len(self.seg_lengths[i])
                r.SlopeText = texts[i]
                r.ResolvedText = ''
            self._refresh_collection()
        finally:
            self._suspend = False
        self._recompute()

    def UIe_cell_edit_ending(self, sender, e):
        # The edited value is not on the row object yet -- recompute once WPF
        # has committed it.
        try:
            self.Dispatcher.BeginInvoke(
                DispatcherPriority.Background, Action(self._recompute))
        except Exception:
            self._recompute()

    def UIe_btn_swap_levels(self, sender, e):
        self._suspend = True
        try:
            base_item   = self.UI_combo_base_level.SelectedItem
            top_item    = self.UI_combo_top_level.SelectedItem
            base_offset = self.UI_txt_base_offset.Text
            top_offset  = self.UI_txt_top_offset.Text
            self.UI_combo_base_level.SelectedItem = top_item
            self.UI_combo_top_level.SelectedItem  = base_item
            self.UI_txt_base_offset.Text = top_offset
            self.UI_txt_top_offset.Text  = base_offset
        finally:
            self._suspend = False
        self._recompute()

    def UIe_chk_standards_changed(self, sender, e):
        enabled = bool(self.UI_chk_standards.IsChecked)
        self.UI_standards_row.IsEnabled = enabled
        self.UI_standards_row.Opacity   = 1.0 if enabled else 0.35

    def UIe_btn_upload_standard(self, sender, e):
        try:
            dlg = OpenFileDialog()
            dlg.Title  = 'Select Standard JSON File'
            dlg.Filter = 'JSON Files (*.json)|*.json'
            if dlg.ShowDialog() == True:
                ramp_standards.upload_standard(dlg.FileName)
                self._load_standards()
        except Exception:
            pass

    def UIe_btn_create(self, sender, e):
        try:
            self.UI_profile_grid.CommitEdit()
            self._recompute()

            if not self.UI_combo_types.SelectedItem:
                MessageBox.Show('Pick a floor type.', 'Ramp Builder',
                                MessageBoxButton.OK, MessageBoxImage.Warning)
                return
            if not self.UI_combo_base_level.SelectedItem or \
                    not self.UI_combo_top_level.SelectedItem:
                MessageBox.Show('Pick a base and a top level.', 'Ramp Builder',
                                MessageBoxButton.OK, MessageBoxImage.Warning)
                return
            if not self._valid:
                MessageBox.Show(
                    'One or more segments has no readable slope.\n\n'
                    'Type 12%, 1:8 or 0.125 — or let the tool solve that '
                    'segment using the picker below the table.',
                    'Ramp Builder', MessageBoxButton.OK, MessageBoxImage.Warning)
                return

            base_off = _parse_to_internal(self.UI_txt_base_offset.Text.strip() or '0')
            top_off  = _parse_to_internal(self.UI_txt_top_offset.Text.strip() or '0')
            if base_off is None or top_off is None:
                MessageBox.Show(
                    'Invalid base or top offset.\n\nExamples: 100mm   -50mm   0.1m. '
                    'No unit = mm; blank = 0.',
                    'Ramp Builder', MessageBoxButton.OK, MessageBoxImage.Warning)
                return

            self.result_action        = 'create'
            self.result_floor_type_id = self.UI_combo_types.SelectedItem.Id
            self.result_base_level_id = self.UI_combo_base_level.SelectedItem.Id
            self.result_base_offset   = base_off
            self.result_top_level_id  = self.UI_combo_top_level.SelectedItem.Id
            self.result_top_offset    = top_off
            self.result_slopes        = list(self._resolved)
            self.result_clamp_outside = bool(self.UI_chk_clamp.IsChecked)
            self.result_reverse       = bool(self.UI_chk_reverse.IsChecked)
            self.result_polygonise    = bool(self.UI_chk_polygonise.IsChecked)
            self.result_standard      = (self.UI_combo_standards.SelectedItem
                                         if self.UI_chk_standards.IsChecked else None)

            self._save_config()
            self.Close()
        except Exception:
            MessageBox.Show(traceback.format_exc(), 'Ramp Builder',
                            MessageBoxButton.OK, MessageBoxImage.Error)

    def UIe_btn_cancel(self, sender, e):
        self.Close()
