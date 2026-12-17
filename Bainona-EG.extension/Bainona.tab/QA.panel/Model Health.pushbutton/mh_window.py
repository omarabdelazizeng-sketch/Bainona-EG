# -*- coding: utf-8 -*-
"""mh_window.py -- Model Health main window. NO Revit writes here.

The scan is READ ONLY and runs inside the window, one step at a time through
the WPF dispatcher, so the progress bar moves and Cancel works.
Select / Show / Copy IDs work inside the window (no transaction).
Isolate and the fixes need a transaction: the window stores result_action and
closes; script.py does the work and opens the window again.
"""

import math
import os
import traceback

from pyrevit import script as pyscript      # pyrevit first, then wpf
import wpf

from System import Action
from System.Collections.Generic import List
from System.Diagnostics import Process
from System.Windows import Clipboard, Point, Visibility
from System.Windows.Controls import TextBlock
from System.Windows.Media import EllipseGeometry, Geometry
from System.Windows.Shapes import Shape
from System.Windows.Threading import DispatcherPriority
from Microsoft.Win32 import SaveFileDialog

from Autodesk.Revit.DB import ElementId, ElementType

from bainona.wpf import OABaseWindow
from bainona.ids import make_id
from bainona import health_defs as hd
from bainona import health_fixes as hf
from bainona import health_report as rep
from bainona import health_standards as hs
from bainona import health_store as store
from bainona.health_scanner import HealthScanner, model_key

import mh_fix
import mh_history
import mh_settings

PATH_XAML = os.path.join(os.path.dirname(__file__), 'ModelHealthUI.xaml')

_LEVEL_KEY = {'good': 'BrandSuccess', 'watch': 'BrandCaution', 'action': 'BrandDanger', 'none': 'TextMuted'}
_STATUS_FILTERS = [
    None,
    (hd.FAIL, hd.WARN),
    (hd.FAIL,),
    (hd.WARN,),
    (hd.PASS,),
    (hd.NA,),
    (hd.EXCLUDED,),
]

try:
    unicode
except NameError:
    unicode = str


def _u(v):
    if v is None:
        return u''
    try:
        return unicode(v)
    except Exception:
        return u''


# =============================================================================
# ROWS (plain objects -- WPF binds to their attributes)
# =============================================================================

class AreaCard(object):
    def __init__(self, area, result):
        checks = [c for c in result.get('checks', []) if c.get('area') == area]
        sc = hd.area_score(result, area)
        std = hs.current()
        self.Area = area
        self.Title = hd.area_name(area)
        self.ScoreText = u'-' if sc < 0 else u'%d' % sc
        self.Level = hd.level(sc, std.good_min, std.watch_min)
        self.BarScale = max(0, sc) / 100.0
        f = len([c for c in checks if c.get('status') == hd.FAIL])
        w = len([c for c in checks if c.get('status') == hd.WARN])
        if checks and all(c.get('status') == hd.EXCLUDED for c in checks):
            self.CountText = u'excluded'
        elif not [c for c in checks if hd.counts(c)]:
            self.CountText = u'not available'
        elif f == 0 and w == 0:
            self.CountText = u'all good'
        else:
            self.CountText = u'%d fail  %d warn' % (f, w)


class CheckRow(object):
    def __init__(self, c, fixable):
        self.check = c
        self.Id = c.get('id')
        self.Area = hd.area_name(c.get('area'))
        self.Name = _u(c.get('name'))
        self.Note = hd.note_text(c.get('note'))
        self.Value = _u(c.get('value'))
        self.Pass = _u(c.get('pass_text'))
        self.Warn = _u(c.get('warn_text'))
        self.Weight = u'%d' % int(c.get('weight') or 0)
        self.Status = c.get('status')
        n = int(c.get('element_count') or 0)
        self.Elements = u'%d' % n if n else u''
        problem = self.Status in (hd.FAIL, hd.WARN)
        # D5 can always be opened (Edit) when it passes: approved worksets can be unapproved there.
        edit = fixable and not problem and self.Id in hf.ALWAYS_EDIT and self.Status == hd.PASS
        self.can_fix = (fixable and problem) or edit
        self.FixText = u'Edit' if edit else (u'Auto-fix' if self.can_fix else u'')
        self.Tip = self.Name + u'\n\nFix: ' + hd.fix_text(self.Id)

    def matches(self, text):
        t = text.lower()
        return any(t in (s or u'').lower() for s in (self.Id, self.Area, self.Name, self.Value, self.Note))


class ElemRow(object):
    def __init__(self, ref):
        self.Id = ref[0] if ref else 0
        self.Category = _u(ref[1]) if len(ref) > 1 else u''
        self.Name = _u(ref[2]) if len(ref) > 2 else u''


# =============================================================================
# WINDOW
# =============================================================================

class ModelHealthWindow(OABaseWindow):

    def __init__(self, doc, uidoc, version, state=None, message=None, autoscan=False):
        wpf.LoadComponent(self, PATH_XAML)
        super(ModelHealthWindow, self).__init__()

        self.doc = doc
        self.uidoc = uidoc
        self.version = version
        self.model = model_key(doc)
        self.result_action = None            # None | ('isolate', [ids]) | ('fix', plan, items)

        self._ready = False
        self._closed = False
        self._scanning = False
        self._cancel = False
        self._scanner = None
        self._step = 0
        self._rows = []
        self._source_note = u''
        self._autoscan = autoscan
        self._message = message

        st = state or {}
        self._result = st.get('result')
        self._source_note = st.get('source_note') or u''
        self._area = st.get('area')
        self._sel_check = st.get('check')
        self.UI_combo_status.SelectedIndex = st.get('status', 0)
        self.UI_combo_lang.SelectedIndex = st.get('lang', 0)
        self.UI_search.Text = st.get('search') or u''
        self._ready = True

        if self._result is None:
            self._result = store.latest(self.model)
            if self._result is not None:
                self._message = self._message or (
                    u'Showing the last saved scan (%s). Press NEW SCAN to check the model again.'
                    % self._result.get('scan_date'))

        self._render()
        self._status(self._message or hs.load_note() or u'Ready.')
        self.Loaded += self._on_loaded
        self.Closing += self._on_closing

    # ------------------------------------------------------------------ state
    def state(self):
        """What the window shows -- given back when it opens again."""
        return {
            'result': self._result,
            'source_note': self._source_note,
            'area': self._area,
            'check': self._sel_check,
            'status': max(0, self.UI_combo_status.SelectedIndex),
            'lang': max(0, self.UI_combo_lang.SelectedIndex),
            'search': self.UI_search.Text or u'',
        }

    def _on_loaded(self, sender, e):
        def start():
            if self._autoscan:
                self._start_scan()
            elif not store.options_exist(self.model):
                self._open_settings(first_time=True)
            elif self._result is None:
                self._start_scan()
        self._post(start)

    def _on_closing(self, sender, e):
        self._closed = True
        self._cancel = True

    def UIe_header_btn_close(self, sender, e):
        self.result_action = None
        self.Close()

    # ------------------------------------------------------------------ helpers
    def _status(self, text):
        self.UI_status_label.Text = text or u''

    def _post(self, fn):
        """Run fn later on the UI thread, after the window has painted."""
        def run():
            if self._closed:
                return
            try:
                fn()
            except Exception:
                self._fail(traceback.format_exc())
        self.Dispatcher.BeginInvoke(DispatcherPriority.Background, Action(run))

    def _fail(self, tb):
        self._end_scan_ui()
        self._status(u'Something went wrong - see the pyRevit output window.')
        try:
            out = pyscript.get_output()
            out.print_md(u'**Model Health - error**')
            out.print_md(u'```\n%s\n```' % tb)
        except Exception:
            pass

    def _model_ok(self):
        if self._result is None:
            return False
        return store.clean(self._result.get('model_name')) == store.clean(self.model)

    # ------------------------------------------------------------------ render
    def _render(self):
        r = self._result
        if r is None:
            self.UI_verdict.Text = u'No scan yet'
            self.UI_model_name.Text = self.model
            self.UI_date_line.Text = u'Press NEW SCAN to check the model.'
            self._set_ring(-1)
            for chip, txt in ((self.UI_chip_pass, u'0 passed'), (self.UI_chip_warn, u'0 warnings'),
                              (self.UI_chip_fail, u'0 failed'), (self.UI_chip_na, u'0 N/A')):
                chip.Text = txt
            self.UI_areas.ItemsSource = None
            self.UI_checks.ItemsSource = None
            self._show_elements(None)
            self._update_buttons()
            return

        score = int(r.get('score') or 0)
        std = hs.current()
        lv = hd.level(score, std.good_min, std.watch_min)
        self._set_ring(score)
        self.UI_verdict.Text = hd.t(lv if lv != 'none' else 'noscore')
        self.UI_verdict.SetResourceReference(TextBlock.ForegroundProperty, _LEVEL_KEY[lv])
        self.UI_model_name.Text = _u(r.get('model_name'))
        self.UI_chip_pass.Text = u'%d passed' % hd.count_status(r, hd.PASS)
        self.UI_chip_warn.Text = u'%d warnings' % hd.count_status(r, hd.WARN)
        self.UI_chip_fail.Text = u'%d failed' % hd.count_status(r, hd.FAIL)
        na, ex = hd.count_status(r, hd.NA), hd.count_status(r, hd.EXCLUDED)
        self.UI_chip_na.Text = u'%d N/A' % na + (u'  +%d excluded' % ex if ex else u'')

        line = u'%sScanned %s  |  %s' % (self._source_note, r.get('scan_date'), store.delta_text(r, store.previous(r)))
        if r.get('cancelled'):
            line += u'  |  CANCELLED - partial result'
        if not store.is_default_standards(r):
            line += u'  |  custom standards'
        self.UI_date_line.Text = line

        cards = [AreaCard(a, r) for a in hd.AREAS]
        self._ready = False
        self.UI_areas.ItemsSource = cards
        self.UI_areas.SelectedIndex = -1
        for i, c in enumerate(cards):
            if c.Area == self._area:
                self.UI_areas.SelectedIndex = i
        self._ready = True

        self._rows = [CheckRow(c, hf.can_fix(c.get('id'), self.doc)) for c in r.get('checks', [])]
        self._apply_filter()
        self._update_buttons()

    def _set_ring(self, score):
        std = hs.current()
        lv = hd.level(score, std.good_min, std.watch_min)
        key = _LEVEL_KEY[lv]
        self.UI_ring_score.Text = u'-' if score < 0 else u'%d' % score
        self.UI_ring_score.SetResourceReference(TextBlock.ForegroundProperty, key)
        self.UI_ring_arc.SetResourceReference(Shape.StrokeProperty, key)
        c, rad = 48.0, 43.5
        if score <= 0:
            self.UI_ring_arc.Data = None
        elif score >= 100:
            self.UI_ring_arc.Data = EllipseGeometry(Point(c, c), rad, rad)
        else:
            a = math.radians(360.0 * score / 100.0)
            x = c + rad * math.sin(a)
            y = c - rad * math.cos(a)
            large = 1 if score > 50 else 0
            self.UI_ring_arc.Data = Geometry.Parse(
                'M %.2f,%.2f A %.2f,%.2f 0 %d 1 %.2f,%.2f' % (c, c - rad, rad, rad, large, x, y))

    def _apply_filter(self):
        flt =_STATUS_FILTERS[max(0, self.UI_combo_status.SelectedIndex)]
        text = (self.UI_search.Text or u'').strip()
        rows = []
        for row in self._rows:
            if self._area and row.check.get('area') != self._area:
                continue
            if flt and row.Status not in flt:
                continue
            if text and not row.matches(text):
                continue
            rows.append(row)
        self.UI_checks.ItemsSource = rows
        self.UI_filter_text.Text = u'%d of %d checks' % (len(rows), len(self._rows)) if self._rows else u''
        self.UI_btn_all_areas.IsEnabled = self._area is not None
        sel = None
        for row in rows:
            if row.Id == self._sel_check:
                sel = row
        if sel is not None:
            self.UI_checks.SelectedItem = sel
            try:
                self.UI_checks.ScrollIntoView(sel)
            except Exception:
                pass
        else:
            self._show_elements(None)

    def _show_elements(self, row):
        if row is None:
            self.UI_elem_title.Text = u'Pick a check above to see its elements.'
            self.UI_elem_fix.Text = u''
            self.UI_elements.ItemsSource = None
            self._update_buttons()
            return
        c = row.check
        title = u'%s  %s - %s' % (row.Id, row.Name, row.Value)
        if row.Note:
            title += u'  (%s)' % row.Note
        self.UI_elem_title.Text = title
        refs = c.get('elements') or []
        total = int(c.get('element_count') or 0)
        if total > len(refs):
            count = u'%d of %d elements listed' % (len(refs), total)
        elif refs:
            count = u'%d element(s)' % len(refs)
        else:
            count = u'No elements for this check.'
        self.UI_elem_fix.Text = count + u'      Fix: ' + hd.fix_text(row.Id)
        self.UI_elements.ItemsSource = [ElemRow(ref) for ref in refs]
        self._update_buttons()

    def _selected_row(self):
        return self.UI_checks.SelectedItem

    def _update_buttons(self):
        busy = self._scanning
        has = self._result is not None
        row = self._selected_row()
        has_elems = row is not None and bool(row.check.get('elements'))
        for b in (self.UI_btn_scan, self.UI_btn_settings, self.UI_btn_history):
            b.IsEnabled = not busy
        self.UI_btn_export.IsEnabled = has and not busy
        safe = has and any(c.get('id') in hf.SAFE_SET and c.get('status') in (hd.FAIL, hd.WARN)
                           for c in self._result.get('checks', []))
        self.UI_btn_fix_safe.IsEnabled = safe and not busy and self._model_ok()
        for b in (self.UI_btn_select, self.UI_btn_show, self.UI_btn_isolate, self.UI_btn_copy):
            b.IsEnabled = has_elems and not busy
        self.UI_btn_fix.IsEnabled = row is not None and row.can_fix and not busy and self._model_ok()
        self.UI_btn_fix.Content = u'EDIT' if (row is not None and row.FixText == u'Edit') else u'FIX'

    # ------------------------------------------------------------------ filters
    def UIe_area_selected(self, sender, e):
        if not self._ready:
            return
        card = self.UI_areas.SelectedItem
        self._area = card.Area if card is not None else None
        self._apply_filter()

    def UIe_btn_all_areas(self, sender, e):
        self.UI_areas.SelectedIndex = -1

    def UIe_filter_changed(self, sender, e):
        if not self._ready:
            return
        self._apply_filter()

    def UIe_check_selected(self, sender, e):
        row = self._selected_row()
        if row is not None:
            self._sel_check = row.Id
        self._show_elements(row)

    # ------------------------------------------------------------------ scan
    def UIe_btn_scan(self, sender, e):
        self._start_scan()

    def _start_scan(self):
        if self._scanning or self._closed:
            return
        self._scanner = HealthScanner(self.doc, store.excluded(self.model), self.version,
                                      store.approved_worksets(self.model))
        self._step = 0
        self._cancel = False
        self._scanning = True
        self.UI_progress.Maximum = len(self._scanner.steps)
        self.UI_progress.Value = 0
        self.UI_btn_cancel_scan.IsEnabled = True
        self.UI_progress_row.Visibility = Visibility.Visible
        self._update_buttons()
        self._status(u'Scanning (read only - nothing in the model is changed) ...')
        self._post(self._next_label)

    def _next_label(self):
        n = len(self._scanner.steps)
        if self._cancel or self._step >= n:
            self._finish_scan()
            return
        label = self._scanner.steps[self._step][0]
        if self._scanner.step_skipped(self._step):
            self._step += 1
            self._post(self._next_label)
            return
        self.UI_progress_text.Text = u'Step %d of %d: %s ...' % (self._step + 1, n, label)
        self.UI_progress.Value = self._step
        self._post(self._run_step)

    def _run_step(self):
        self._scanner.run_step(self._step)
        self._step += 1
        self.UI_progress.Value = self._step
        self._post(self._next_label)

    def _finish_scan(self):
        r = self._scanner.finish(self._cancel)
        try:
            store.save_scan(r)
        except Exception:
            self._log(u'Could not save the scan', traceback.format_exc())
        if self._scanner.errors:
            out = pyscript.get_output()
            out.print_md(u'**Model Health - some checks could not be read (they show N/A):**')
            for area, tb in self._scanner.errors:
                out.print_md(u'**%s**\n```\n%s\n```' % (area, tb))
        self._result = r
        self._source_note = u''
        self._end_scan_ui()
        self._render()
        if r.get('cancelled'):
            self._status(u'Scan cancelled - partial result (saved, not drawn in the history chart).')
        else:
            self._status(u'Scan done in %s s - score %d. Saved to the history.' % (r.get('duration_sec'), r.get('score')))

    def _end_scan_ui(self):
        self._scanning = False
        self.UI_progress_row.Visibility = Visibility.Collapsed
        self._update_buttons()

    def UIe_btn_cancel_scan(self, sender, e):
        self._cancel = True
        self.UI_btn_cancel_scan.IsEnabled = False
        self.UI_progress_text.Text = u'Cancelling after this step ...'

    def _log(self, title, tb):
        try:
            out = pyscript.get_output()
            out.print_md(u'**Model Health - %s**\n```\n%s\n```' % (title, tb))
        except Exception:
            pass

    # ------------------------------------------------------------------ settings / history
    def UIe_btn_settings(self, sender, e):
        self._open_settings(first_time=False)

    def _open_settings(self, first_time):
        w = mh_settings.SettingsWindow(self.model, first_time)
        w.Owner = self
        w.ShowDialog()
        if w.result == 'scan':
            self._start_scan()
        elif w.result == 'saved':
            self._status(u'Settings saved. Press NEW SCAN to check the model with them.')
            self._render()
        elif first_time and self._result is None:
            self._status(u'Press NEW SCAN to check the model (the default settings are used).')

    def UIe_btn_history(self, sender, e):
        w = mh_history.HistoryWindow(self.model)
        w.Owner = self
        w.ShowDialog()
        if w.result_file:
            r = store.load_scan(w.result_file)
            if r is None:
                self._alert(u'This scan file can\'t be read.')
                return
            self._result = r
            self._source_note = u'Saved scan - '
            self._render()
            self._status(u'Showing a saved scan from %s. Press NEW SCAN to check the model now.' % r.get('scan_date'))

    def UIe_btn_folder(self, sender, e):
        path = store.folder(self.model)
        try:
            if not os.path.isdir(path):
                os.makedirs(path)
            Process.Start('explorer.exe', u'"%s"' % path)
        except Exception as ex:
            self._alert(u'Could not open the folder:\n%s\n\n%s' % (path, ex))

    # ------------------------------------------------------------------ export
    def UIe_btn_export(self, sender, e):
        r = self._result
        if r is None:
            return
        ar = self.UI_combo_lang.SelectedIndex == 1
        dlg = SaveFileDialog()
        dlg.Title = u'Export the Model Health report'
        dlg.Filter = u'HTML report (*.html)|*.html'
        dlg.FileName = rep.default_file_name(r, ar) + u'.html'
        if dlg.ShowDialog(self) != True:   # noqa: E712 (nullable bool)
            return
        html_path = dlg.FileName
        xlsx_path = os.path.splitext(html_path)[0] + u'.xlsx'
        try:
            rep.export(r, store.previous(r), ar, html_path, xlsx_path, self.version)
        except Exception as ex:
            self._log(u'export failed', traceback.format_exc())
            self._alert(u'The report could not be written:\n%s\n\nIf the Excel file is open, close it and try again.' % ex)
            return
        self._status(u'Report saved: %s  (+ the Excel file next to it)' % html_path)
        try:
            Process.Start(html_path)
        except Exception:
            pass

    # ------------------------------------------------------------------ elements
    def _chosen_refs(self):
        rows = list(self.UI_elements.SelectedItems) if self.UI_elements.SelectedItems.Count else \
            list(self.UI_elements.ItemsSource or [])
        return [r.Id for r in rows if r.Id]

    def _element_ids(self, ints, no_types=False):
        ids = List[ElementId]()
        for n in ints:
            try:
                e = self.doc.GetElement(make_id(n))
            except Exception:
                e = None
            if e is None:
                continue
            if no_types and isinstance(e, ElementType):
                continue
            ids.Add(e.Id)
        return ids

    def UIe_btn_select(self, sender, e):
        ids = self._element_ids(self._chosen_refs())
        if ids.Count == 0:
            self._status(u'None of these elements is in the model any more.')
            return
        self.uidoc.Selection.SetElementIds(ids)
        self._status(u'%d element(s) selected in Revit.' % ids.Count)

    def UIe_btn_show(self, sender, e):
        ids = self._element_ids(self._chosen_refs(), no_types=True)
        if ids.Count == 0:
            self._status(u'Nothing to show (types or elements no longer in the model).')
            return
        try:
            self.uidoc.Selection.SetElementIds(ids)
            self.uidoc.ShowElements(ids)
            self._status(u'Showing %d element(s).' % ids.Count)
        except Exception as ex:
            self._status(u'Revit can\'t show these elements: %s' % ex)

    def UIe_elem_double_click(self, sender, e):
        if self.UI_elements.SelectedItem is not None:
            self.UIe_btn_show(sender, e)

    def UIe_btn_copy(self, sender, e):
        refs = self._chosen_refs()
        if not refs:
            return
        Clipboard.SetText(u';'.join(u'%d' % n for n in refs))
        self._status(u'%d id(s) copied.' % len(refs))

    def UIe_btn_isolate(self, sender, e):
        refs = self._chosen_refs()
        if not refs:
            return
        self.result_action = ('isolate', refs)
        self.Close()

    # ------------------------------------------------------------------ fixes
    def UIe_btn_fix(self, sender, e):
        row = self._selected_row()
        if row is not None and row.can_fix:
            self._do_fix(row.Id)

    def UIe_row_fix(self, sender, e):
        """'Auto-fix' link in the checks grid: select that row and open its fix."""
        row = getattr(sender, 'DataContext', None)
        if row is None or not getattr(row, 'can_fix', False):
            return
        try:
            self.UI_checks.SelectedItem = row
        except Exception:
            pass
        e.Handled = True
        self._do_fix(row.Id)

    def _set_approved(self, items, approve):
        """D5: approve / unapprove empty worksets (a file on this PC - no model change), then scan again."""
        names = store.approved_worksets(self.model)
        chosen = [i.Name for i in items]
        if approve:
            names.extend(chosen)
        else:
            names = [x for x in names if not any(hs.same(x, c) for c in chosen)]
        try:
            store.save_approved(self.model, names)
        except Exception as ex:
            self._alert(u'The approved worksets could not be saved:\n%s' % ex)
            return
        self.UI_status_label.Text = (u'%d workset(s) approved - scanning again ...' if approve
                                     else u'%d workset(s) unapproved - scanning again ...') % len(chosen)
        self._start_scan()

    def UIe_btn_fix_safe(self, sender, e):
        self._do_fix('SAFE')

    def _do_fix(self, cid):
        if self._scanning:
            return
        if self.doc.IsReadOnly:
            self._alert(u'This model is read-only - nothing can be fixed.')
            return
        if not self._model_ok():
            self._alert(u'The scan shown is of another model. Press NEW SCAN first.')
            return
        try:
            plan = hf.prepare(self.doc, cid, store.approved_worksets(self.model))
        except Exception as ex:
            self._log(u'could not prepare the fix', traceback.format_exc())
            self._alert(u'The fix could not be prepared:\n%s' % ex)
            return
        if plan is None:
            return
        if not plan.items:
            msg = u'Nothing to fix - it is already fine.'
            if cid == 'D5':
                msg = u'There are no empty user worksets in this model - nothing to delete or approve.'
            if cid in ('D2', 'D3', 'D5', 'L6', 'L7') and not self.doc.IsWorkshared:
                msg = u'The model is not workshared - there are no worksets to move to.'
            if plan.skipped:
                msg += u'\n\nSkipped (%d):\n' % len(plan.skipped) + u'\n'.join(plan.skipped[:20])
            self._alert(msg)
            return
        dlg = mh_fix.FixConfirmWindow(plan)
        dlg.Owner = self
        dlg.ShowDialog()
        if not dlg.result_items:
            return
        mode = getattr(dlg, 'result_mode', 'apply')
        if mode in ('approve', 'unapprove'):
            self._set_approved(dlg.result_items, mode == 'approve')
            return
        self.result_action = ('fix', plan, dlg.result_items)
        self.Close()
