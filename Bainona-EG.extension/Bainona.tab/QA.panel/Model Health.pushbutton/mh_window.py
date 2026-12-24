# -*- coding: utf-8 -*-
"""mh_window.py -- Model Health main window (MODELESS: Revit stays usable).

The window never touches the model. Everything that needs Revit goes to
mh_handler as a request (one queue, run by Revit through an ExternalEvent):
  scan_start / scan_step / scan_finish   the READ ONLY scan, one step per request,
                                         so Revit stays responsive and Cancel works
  prepare_fix / run_fix                  a fix list, then ONE transaction
  select / show / isolate                elements in the active view
The replies come back in receive(). Settings, history, export, Copy IDs and the
D5 approvals are files only - no Revit call.
"""

import math
import os
import traceback

from pyrevit import script as pyscript      # pyrevit first, then wpf
from pyrevit.coreutils import envvars
import wpf

from System import Action, AppDomain, TimeSpan
from System.Diagnostics import Process
from System.Windows import Clipboard, Point, Visibility
from System.Windows.Controls import TextBlock
from System.Windows.Media import EllipseGeometry, Geometry
from System.Windows.Shapes import Shape
from System.Windows.Threading import DispatcherPriority, DispatcherTimer
from Microsoft.Win32 import SaveFileDialog

from bainona.wpf import OABaseWindow
from bainona import health_defs as hd
from bainona import health_fixes as hf
from bainona import health_report as rep
from bainona import health_standards as hs
from bainona import health_store as store

import mh_fix
import mh_history
import mh_session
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

    def __init__(self, handler, version, generation):
        wpf.LoadComponent(self, PATH_XAML)
        super(ModelHealthWindow, self).__init__()

        self.handler = handler
        self.version = version
        self.generation = generation
        self.model = handler.model
        self.closed = False

        self._ready = False
        self._closed = False
        self._scanning = False
        self._waiting = False                # a fix / prepare request is with Revit
        self._cancel = False
        self._labels = []
        self._skipped = []
        self._step = 0
        self._rows = []
        self._source_note = u''
        self._area = None
        self._sel_check = None
        self.UI_combo_status.SelectedIndex = 0
        self.UI_combo_lang.SelectedIndex = 0
        self._ready = True

        self._result = store.latest(self.model)
        message = None
        if self._result is not None:
            message = (u'Showing the last saved scan (%s). Press NEW SCAN to check the model again.'
                       % self._result.get('scan_date'))

        self._render()
        self._status(message or hs.load_note() or u'Ready.')
        self.Loaded += self._on_loaded
        self.Closing += self._on_closing
        self.Closed += self._on_closed

        self._lifetime_timer = DispatcherTimer()
        self._lifetime_timer.Interval = TimeSpan.FromMilliseconds(700)
        self._lifetime_timer.Tick += self._on_lifetime_tick
        self._lifetime_timer.Start()

    def _on_loaded(self, sender, e):
        def start():
            if not store.options_exist(self.model):
                self._open_settings(first_time=True)
            elif self._result is None:
                self._start_scan()
        self._post(start)

    def _on_closing(self, sender, e):
        self._closed = True
        self._cancel = True

    def _on_closed(self, sender, e):
        self.closed = True
        try:
            self._lifetime_timer.Stop()
        except Exception:
            pass
        mh_session.release(AppDomain.CurrentDomain, self)
        if self.handler is not None:
            self.handler.dispose()

    def _on_lifetime_tick(self, sender, e):
        """pyRevit Reload closes the window; a request Revit refused is tried again."""
        try:
            if envvars.get_pyrevit_env_var(envvars.SESSIONUUID_ENVVAR) != self.generation:
                self.close_for_context(u'Model Health closed after pyRevit Reload')
                return
            if self.handler is not None and self.handler.pending and not self.handler.busy:
                self.handler.retry()
        except Exception:
            pass

    def close_for_context(self, message):
        self._status(message)
        self.Close()

    def UIe_header_btn_close(self, sender, e):
        self.Close()

    # ------------------------------------------------------------------ replies from Revit
    def receive(self, kind, data):
        if self.closed:
            return
        try:
            if kind == 'scan_start':
                self._labels = data['labels']
                self._skipped = data['skipped']
                self._step = 0
                self.UI_progress.Maximum = len(self._labels)
                self._next_step()
            elif kind == 'scan_step':
                self._step = data['index'] + 1
                self.UI_progress.Value = self._step
                self._next_step()
            elif kind == 'scan_finish':
                self._finish_scan(data['result'], data['errors'])
            elif kind == 'prepare_fix':
                # receive() runs inside Revit's call: never open a dialog here.
                # _post waits until Revit has handed control back.
                self._waiting = False
                self._update_buttons()
                cid, plan = data['cid'], data['plan']
                self._post(lambda: self._show_fix(cid, plan))
            elif kind == 'run_fix':
                self._waiting = False
                self._update_buttons()
                self._status(data['message'])
                if data.get('n'):
                    self._post(self._start_scan)
                elif not data.get('ok'):
                    msg = data['message']
                    self._post(lambda: self._alert(msg))
            elif kind in ('select', 'show', 'section_box', 'zoom', 'isolate'):
                self._status(data.get('message'))
            elif kind == 'busy':
                self._status(data.get('message'))
            elif kind == 'error':
                action = data.get('action') or u''
                if action.startswith('scan') and self._scanning:
                    self._end_scan_ui()
                self._waiting = False
                self._update_buttons()
                self._status(data.get('message'))
                if action in ('prepare_fix', 'run_fix'):
                    msg = data.get('message')
                    self._post(lambda: self._alert(msg))
            elif kind == 'idle':
                if data.get('unresolved'):
                    self._status(u'Revit left a transaction open - close Model Health and finish the Revit message.')
        except Exception:
            self._fail(traceback.format_exc())

    def _send(self, request):
        if self.handler is None or self.handler.closed:
            return False
        if self.handler.unresolved:
            self._alert(u'Revit left a transaction open. Close Model Health and finish the Revit message first.')
            return False
        self.handler.submit(request)
        return True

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
        self._waiting = False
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

        self._rows = [CheckRow(c, self._can_fix(c.get('id'))) for c in r.get('checks', [])]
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

    def _can_fix(self, cid):
        if cid == 'C1' and not self.handler.can_purge:
            return False                       # purge needs Document.GetUnusedElements (2024+)
        return hf.can_fix(cid)

    def _update_buttons(self):
        busy = self._scanning or self._waiting
        has = self._result is not None
        row = self._selected_row()
        has_elems = row is not None and bool(row.check.get('elements'))
        for b in (self.UI_btn_scan, self.UI_btn_settings, self.UI_btn_history):
            b.IsEnabled = not busy
        self.UI_btn_export.IsEnabled = has and not busy
        safe = has and any(c.get('id') in hf.SAFE_SET and c.get('status') in (hd.FAIL, hd.WARN)
                           for c in self._result.get('checks', []))
        self.UI_btn_fix_safe.IsEnabled = safe and not busy and self._model_ok()
        for b in (self.UI_btn_select, self.UI_btn_show, self.UI_btn_section, self.UI_btn_isolate, self.UI_btn_copy):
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
        if self._scanning or self._closed or self._waiting:
            return
        self._step = 0
        self._cancel = False
        self._scanning = True
        self.UI_progress.Value = 0
        self.UI_progress_text.Text = u'Starting the scan ...'
        self.UI_btn_cancel_scan.IsEnabled = True
        self.UI_progress_row.Visibility = Visibility.Visible
        self._update_buttons()
        self._status(u'Scanning (read only - nothing in the model is changed). You can keep working in Revit.')
        if not self._send(('scan_start', sorted(store.excluded(self.model)), self.version,
                           store.approved_worksets(self.model))):
            self._end_scan_ui()

    def _next_step(self):
        """Ask Revit for the next step; each step is its own request, so Revit stays usable in between."""
        n = len(self._labels)
        while self._step < n and self._skipped[self._step] and not self._cancel:
            self._step += 1
        if self._cancel or self._step >= n:
            self.UI_progress_text.Text = u'Finishing ...'
            self._send(('scan_finish', bool(self._cancel)))
            return
        self.UI_progress_text.Text = u'Step %d of %d: %s ...' % (self._step + 1, n, self._labels[self._step])
        self.UI_progress.Value = self._step
        self._send(('scan_step', self._step))

    def _finish_scan(self, r, errors):
        try:
            store.save_scan(r)
        except Exception:
            self._log(u'Could not save the scan', traceback.format_exc())
        if errors:
            out = pyscript.get_output()
            out.print_md(u'**Model Health - some checks could not be read (they show N/A):**')
            for area, tb in errors:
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

    def UIe_btn_select(self, sender, e):
        refs = self._chosen_refs()
        if refs:
            self._send(('select', refs))

    def UIe_btn_show(self, sender, e):
        refs = self._chosen_refs()
        if refs:
            self._send(('show', refs))

    def UIe_btn_section(self, sender, e):
        refs = self._chosen_refs()
        if refs:
            self._send(('section_box', refs))

    def UIe_elem_id_click(self, sender, e):
        """Element ID link in the elements grid: show that one element."""
        row = getattr(sender, 'DataContext', None)
        if row is None or not getattr(row, 'Id', None):
            return
        e.Handled = True
        try:
            self.UI_elements.SelectedItem = row
        except Exception:
            pass
        if not self._scanning:
            self._send(('show', [row.Id]))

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
        if refs:
            self._send(('isolate', refs))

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
        """Step 1: ask Revit for the fix list (read only). The reply opens the confirm dialog."""
        if self._scanning or self._waiting:
            return
        if self.handler.read_only:
            self._alert(u'This model is read-only - nothing can be fixed.')
            return
        if not self._model_ok():
            self._alert(u'The scan shown is of another model. Press NEW SCAN first.')
            return
        self._waiting = True
        self._update_buttons()
        self._status(u'Preparing the fix list ...')
        if not self._send(('prepare_fix', cid, store.approved_worksets(self.model))):
            self._waiting = False
            self._update_buttons()

    def _show_fix(self, cid, plan):
        """Step 2 (after Revit has handed control back): confirm, then send ONE fix request."""
        self._status(u'Ready.')
        if plan is None:
            return
        if not plan.items:
            msg = u'Nothing to fix - it is already fine.'
            if cid == 'D5':
                msg = u'There are no empty user worksets in this model - nothing to delete or approve.'
            if cid in ('D2', 'D3', 'D5', 'L6', 'L7') and not self.handler.workshared:
                msg = u'The model is not workshared - there are no worksets to move to.'
            if plan.skipped:
                msg += u'\n\nSkipped (%d):\n' % len(plan.skipped) + u'\n'.join(plan.skipped[:20])
            self._alert(msg)
            return
        dlg = mh_fix.FixConfirmWindow(plan)
        dlg.Owner = self
        dlg.ShowDialog()
        if not dlg.result_items or self._closed:
            return
        mode = getattr(dlg, 'result_mode', 'apply')
        if mode in ('approve', 'unapprove'):
            self._set_approved(dlg.result_items, mode == 'approve')
            return
        if self._scanning or self._waiting:
            return
        self._waiting = True
        self._update_buttons()
        self._status(u'Fixing "%s" (one Revit undo step) ...' % plan.title)
        if not self._send(('run_fix', plan, list(dlg.result_items))):
            self._waiting = False
            self._update_buttons()
