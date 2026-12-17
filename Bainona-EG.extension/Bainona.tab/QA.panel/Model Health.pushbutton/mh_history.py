# -*- coding: utf-8 -*-
"""mh_history.py -- score over time of one model (chart + table of saved scans).
NO Revit access here. result_file = the scan the user wants to open, or None."""

import os

from pyrevit import script as pyscript      # noqa: F401  (pyrevit before wpf)
import wpf

from System.Windows import FontWeights, TextAlignment
from System.Windows.Controls import Canvas, TextBlock
from System.Windows.Input import Cursors
from System.Windows.Media import DoubleCollection
from System.Windows.Shapes import Ellipse, Line, Rectangle, Shape

from bainona.wpf import OABaseWindow
from bainona import health_defs as hd
from bainona import health_standards as hs
from bainona import health_store as store

PATH_XAML = os.path.join(os.path.dirname(__file__), 'HealthHistoryUI.xaml')

_LEVEL_KEY = {'good': 'BrandSuccess', 'watch': 'BrandCaution', 'action': 'BrandDanger', 'none': 'TextMuted'}


class ScanRow(object):
    def __init__(self, p):
        std = hs.current()
        self.point = p
        self.Date = p['date'][:16]
        self.ScoreNum = p['score']
        self.Score = u'%d' % p['score']
        self.Level = 'none' if p['cancelled'] else hd.level(p['score'], std.good_min, std.watch_min)
        d = p.get('delta')
        self.Delta = u'' if d is None else (u'+%d' % d if d > 0 else u'%d' % d)
        self.Passed = u'%d' % p['passed']
        self.Warnings = u'%d' % p['warnings']
        self.Failed = u'%d' % p['failed']
        if p['cancelled']:
            self.Note = u'Cancelled - partial result (not drawn)'
        elif p['changed']:
            self.Note = u'Scan settings or standards changed'
        else:
            self.Note = u''


class HistoryWindow(OABaseWindow):

    def __init__(self, model):
        wpf.LoadComponent(self, PATH_XAML)
        super(HistoryWindow, self).__init__()
        self.model = model
        self.result_file = None
        self._ready = False

        self.UI_model.Text = u'— ' + model
        self._trend = store.trend(model)
        self._pts = [p for p in self._trend if not p['cancelled']]
        self._rows = [ScanRow(p) for p in reversed(self._trend)]
        self.UI_scans.ItemsSource = self._rows

        self.UI_combo_area.Items.Add(u'None')
        for a in hd.AREAS:
            self.UI_combo_area.Items.Add(hd.area_name(a))
        self.UI_combo_area.SelectedIndex = 0
        self._summary()
        self._ready = True

    # ------------------------------------------------------------------ summary
    def _summary(self):
        pts = self._pts
        if not self._trend:
            self.UI_summary.Text = u'No saved scans of this model yet.'
            return
        if not pts:
            self.UI_summary.Text = u'%d scan(s), all cancelled - nothing to draw.' % len(self._trend)
            return
        best = max(pts, key=lambda p: p['score'])
        txt = u'%d scans from %s to %s   |   latest %d   |   best %d (%s)' % (
            len(pts), pts[0]['date'][:10], pts[-1]['date'][:10], pts[-1]['score'], best['score'], best['date'][:10])
        if len(pts) > 1:
            d = pts[-1]['score'] - pts[0]['score']
            txt += u'   |   since the first scan: %s' % (u'+%d' % d if d > 0 else u'%d' % d)
        self.UI_summary.Text = txt

    # ------------------------------------------------------------------ chart
    def UIe_chart_size(self, sender, e):
        self._draw()

    def UIe_area_changed(self, sender, e):
        if self._ready:
            self._draw()

    def _draw(self):
        cv = self.UI_chart
        cv.Children.Clear()
        w, h = cv.ActualWidth, cv.ActualHeight
        if w < 60 or h < 60:
            return
        l, r, t, b = 34.0, 16.0, 12.0, 24.0
        pw, ph = w - l - r, h - t - b
        pts = self._pts
        n = len(pts)
        std = hs.current()

        def X(i):
            return l + pw / 2.0 if n <= 1 else l + pw * i / float(n - 1)

        def Y(s):
            return t + ph * (1 - max(0, min(100, s)) / 100.0)

        for top, bot, key, op in ((100, std.good_min, 'BrandSuccess', 0.10), (std.good_min, std.watch_min, 'BrandCaution', 0.10),
                                  (std.watch_min, 0, 'BrandDanger', 0.08)):
            rc = Rectangle()
            rc.Width = pw
            rc.Height = max(0.0, Y(bot) - Y(top))
            rc.SetResourceReference(Shape.FillProperty, key)
            rc.Opacity = op
            self._place(rc, l, Y(top))

        for g in (0, 25, 50, 75, 100):
            ln = self._line(l, Y(g), l + pw, Y(g), 'BorderLight', 1)
            cv.Children.Add(ln)
            tb = self._text(u'%d' % g, 'TextMuted', 10.5)
            tb.Width = 26
            tb.TextAlignment = TextAlignment.Right
            self._place(tb, l - 32, Y(g) - 8)

        if n == 0:
            tb = self._text(u'No scans to draw yet.', 'TextMuted', 12)
            self._place(tb, l + 10, t + ph / 2 - 10)
            return

        # area line (optional)
        ai = self.UI_combo_area.SelectedIndex - 1
        if 0 <= ai < len(hd.AREAS):
            for i in range(1, n):
                a0, a1 = pts[i - 1]['areas'][ai], pts[i]['areas'][ai]
                if a0 < 0 or a1 < 0:
                    continue
                ln = self._line(X(i - 1), Y(a0), X(i), Y(a1), 'TextSecondary', 1.5)
                ln.StrokeDashArray = DoubleCollection([1.0, 2.0])
                cv.Children.Add(ln)

        # total line
        for i in range(1, n):
            ln = self._line(X(i - 1), Y(pts[i - 1]['score']), X(i), Y(pts[i]['score']), 'BrandNavy', 2.5)
            if pts[i]['changed']:
                ln.StrokeDashArray = DoubleCollection([3.0, 3.0])
            cv.Children.Add(ln)

        sel = self.UI_scans.SelectedItem
        sel_file = sel.point['file'] if sel is not None else None
        step = max(1, -(-n // 9))
        for i, p in enumerate(pts):
            last = i == n - 1
            big = last or p['file'] == sel_file
            size = 12.0 if big else 8.0
            dot = Ellipse()
            dot.Width = dot.Height = size
            dot.SetResourceReference(Shape.FillProperty, _LEVEL_KEY[hd.level(p['score'], std.good_min, std.watch_min)])
            dot.SetResourceReference(Shape.StrokeProperty, 'BgCard' if p['file'] != sel_file else 'TextPrimary')
            dot.StrokeThickness = 1.5 if p['file'] != sel_file else 2.0
            dot.Cursor = Cursors.Hand
            d = p.get('delta')
            dot.ToolTip = u'%s  -  %d%s' % (p['date'][:16], p['score'],
                                            (u' (%s%d)' % (u'+' if d > 0 else u'', d)) if d is not None else u'')
            dot.Tag = p['file']
            dot.MouseLeftButtonDown += self._dot_click
            self._place(dot, X(i) - size / 2, Y(p['score']) - size / 2)
            if n <= 24 or last or i % step == 0:
                tb = self._text(u'%d' % p['score'], 'TextPrimary', 11, bold=True)
                tb.Width = 40
                tb.TextAlignment = TextAlignment.Center
                self._place(tb, X(i) - 20, Y(p['score']) - 24)
            if i % step == 0 or (last and i % step >= step / 2.0):
                tb = self._text(p['date'][:10], 'TextMuted', 10.5)
                tb.Width = 80
                tb.TextAlignment = TextAlignment.Center
                x = X(i) - 40
                x = max(0, min(w - 80, x))
                self._place(tb, x, h - b + 4)

    def _line(self, x1, y1, x2, y2, key, thick):
        ln = Line()
        ln.X1, ln.Y1, ln.X2, ln.Y2 = x1, y1, x2, y2
        ln.StrokeThickness = thick
        ln.SetResourceReference(Shape.StrokeProperty, key)
        return ln

    def _text(self, text, key, size, bold=False):
        tb = TextBlock()
        tb.Text = text
        tb.FontSize = size
        if bold:
            tb.FontWeight = FontWeights.Bold
        tb.SetResourceReference(TextBlock.ForegroundProperty, key)
        return tb

    def _place(self, el, x, y):
        Canvas.SetLeft(el, x)
        Canvas.SetTop(el, y)
        self.UI_chart.Children.Add(el)

    def _dot_click(self, sender, e):
        f = sender.Tag
        for row in self._rows:
            if row.point['file'] == f:
                self.UI_scans.SelectedItem = row
                self.UI_scans.ScrollIntoView(row)
                if e.ClickCount >= 2:
                    self._open(row)
                break
        e.Handled = True

    # ------------------------------------------------------------------ table
    def UIe_scan_selected(self, sender, e):
        self.UI_btn_open.IsEnabled = self.UI_scans.SelectedItem is not None
        if self._ready:
            self._draw()

    def UIe_scan_double_click(self, sender, e):
        row = self.UI_scans.SelectedItem
        if row is not None:
            self._open(row)

    def UIe_btn_open(self, sender, e):
        row = self.UI_scans.SelectedItem
        if row is not None:
            self._open(row)

    def _open(self, row):
        self.result_file = store.file_of(self.model, row.point)
        self.Close()

    def UIe_header_btn_close(self, sender, e):
        self.result_file = None
        self.Close()
