# -*- coding: utf-8 -*-
"""mh_fix.py -- confirm window of a one-click fix. NO Revit writes here:
it only returns the ticked items (result_items); script.py runs the fix."""

import os

from pyrevit import script as pyscript      # noqa: F401  (pyrevit before wpf)
import wpf

from System.Windows import FrameworkElement, Visibility

from bainona.wpf import OABaseWindow
from bainona.grid_ticks import enable_range_tick

PATH_XAML = os.path.join(os.path.dirname(__file__), 'FixConfirmUI.xaml')


class _Row(object):
    def __init__(self, item):
        self.item = item
        self.Checked = item.Checked
        self.IdText = u'%d' % item.Id if item.Id else u''
        self.Name = item.Name
        self.Detail = item.Detail


class FixConfirmWindow(OABaseWindow):

    def __init__(self, plan):
        wpf.LoadComponent(self, PATH_XAML)
        super(FixConfirmWindow, self).__init__()
        self.plan = plan
        self.result_items = None
        self.result_mode = 'apply'            # 'apply' | 'approve' | 'unapprove'

        self.Title = u'Model Health - ' + plan.title
        self.UI_title.Text = plan.title
        self.UI_desc.Text = plan.description
        if plan.extra:
            self.UI_extra.Text = plan.extra
            self.UI_extra_box.Visibility = Visibility.Visible

        self._rows = [_Row(i) for i in plan.items]
        self.UI_items.ItemsSource = self._rows
        self._checkable = plan.checkable
        if not self._checkable:
            self.UI_items.Columns[0].Visibility = Visibility.Collapsed
            self.UI_items.Columns[1].Visibility = Visibility.Collapsed
            self.UI_items.Columns[3].Header = u'Count'
            self.UI_tick_buttons.Visibility = Visibility.Collapsed
        else:
            enable_range_tick(self.UI_items, lambda r: r.Checked, self._set_ticked, after=self._update, tick_column=0)
        if any(i.Sub is not None for i in plan.items):
            self.UI_items.Columns[1].Visibility = Visibility.Collapsed
            self.UI_items.Columns[2].Header = u'Fix'
            self.UI_items.Columns[3].Header = u'Items'

        if plan.skipped:
            shown = plan.skipped[:8]
            more = len(plan.skipped) - len(shown)
            self.UI_skipped.Text = (u'Skipped (%d) - not changed:  ' % len(plan.skipped) + u'   |   '.join(shown)
                                    + (u'   |   + %d more' % more if more > 0 else u''))
            self.UI_skipped.Visibility = Visibility.Visible

        if plan.deletes or plan.id == 'C1':
            self.UI_btn_apply.SetResourceReference(FrameworkElement.StyleProperty, 'BrandDangerButton')
        if getattr(plan, 'approvable', False):
            self.UI_btn_approve.Visibility = Visibility.Visible
            self.UI_btn_unapprove.Visibility = Visibility.Visible
            self.UI_footer.Text = u'DELETE = one Revit undo step. APPROVE / UNAPPROVE change no model data.'
        self._update()

    # ------------------------------------------------------------------
    def _chosen(self):
        if not self._checkable:
            return list(self.plan.items)
        for r in self._rows:
            r.item.Checked = bool(r.Checked)
        return [r.item for r in self._rows if r.Checked]

    def _update(self):
        n = self.plan.count(self._chosen())
        verb = u'DELETE' if (self.plan.deletes or self.plan.id == 'C1') else u'APPLY TO'
        self.UI_btn_apply.Content = u'%s %d' % (verb, n)
        self.UI_btn_apply.IsEnabled = n > 0
        if getattr(self.plan, 'approvable', False):
            chosen = self._chosen()
            a = len([i for i in chosen if not getattr(i, 'Approved', False)])
            u = len([i for i in chosen if getattr(i, 'Approved', False)])
            self.UI_btn_approve.Content = u'APPROVE %d' % a
            self.UI_btn_approve.IsEnabled = a > 0
            self.UI_btn_unapprove.Content = u'UNAPPROVE %d' % u
            self.UI_btn_unapprove.IsEnabled = u > 0
        if self._checkable:
            self.UI_count.Text = u'%d of %d ticked' % (len([r for r in self._rows if r.Checked]), len(self._rows))
        else:
            self.UI_count.Text = u'%d unused element(s) now - more may show up after each pass' % n

    def _set_ticked(self, rows, value):
        for r in rows:
            r.Checked = bool(value)
        self.UI_items.Items.Refresh()

    def UIe_row_tick(self, sender, e):
        row = sender.DataContext
        if isinstance(row, _Row):
            row.Checked = bool(sender.IsChecked)
        self._update()

    def UIe_btn_all(self, sender, e):
        self._set_ticked(self._rows, True)
        self._update()

    def UIe_btn_none(self, sender, e):
        self._set_ticked(self._rows, False)
        self._update()

    def UIe_btn_apply(self, sender, e):
        items = self._chosen()
        if not items:
            return
        self.result_items = items
        self.Close()

    def UIe_btn_approve(self, sender, e):
        self._finish('approve')

    def UIe_btn_unapprove(self, sender, e):
        self._finish('unapprove')

    def _finish(self, mode):
        items = self._chosen()
        if not items:
            return
        self.result_mode = mode
        self.result_items = items
        self.Close()

    def UIe_header_btn_close(self, sender, e):
        self.result_items = None
        self.Close()
