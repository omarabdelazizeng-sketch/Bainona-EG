# -*- coding: utf-8 -*-
"""mh_settings.py -- Model Health settings. NO Revit writes here (files only).

Page 1  THIS MODEL - WHAT TO CHECK   -> %APPDATA%\\Bainona\\health\\<model>\\scan_settings.ini
Page 2  STANDARDS - ALL MODELS       -> %APPDATA%\\Bainona\\health\\standards.ini
                                        (+ an optional shared .ini on the server)
result: None (cancelled), 'saved' or 'scan' (save, then scan).
"""

import os

from pyrevit import script as pyscript      # noqa: F401  (pyrevit before wpf)
import wpf

from System import Action
from System.Windows import FontWeights, Thickness, Visibility
from System.Windows.Controls import CheckBox, TextBlock
from System.Windows.Threading import DispatcherPriority
from Microsoft.Win32 import OpenFileDialog, SaveFileDialog

from bainona.wpf import OABaseWindow
from bainona import health_defs as hd
from bainona import health_standards as hs
from bainona import health_store as store

PATH_XAML = os.path.join(os.path.dirname(__file__), 'HealthSettingsUI.xaml')

try:
    unicode
except NameError:
    unicode = str


def _split(text):
    return [x.strip() for x in (text or u'').split(u'|') if x.strip()]


def _float(text):
    return float((text or u'').strip().replace(u',', u'.'))


class RuleRow(object):
    def __init__(self, cid, rule, default):
        d = hd.get(cid)
        self.Id = cid
        self.Name = d.name if d else cid
        self.Fixed = rule.kind == hs.FIXED
        pc = u' %' if rule.pct else u''
        self.Rule = u'yes / no' if self.Fixed else ((u'<=' if rule.kind == hs.LOWER else u'>=') + pc)
        self.Pass = u'-' if self.Fixed else hs.num(rule.pass_value)
        self.Warn = u'-' if self.Fixed else hs.num(rule.warn_value)
        self.Weight = u'%d' % rule.weight
        self.default = default
        if self.Fixed:
            self.Default = u'-  |  -  |  %d' % default.weight
        else:
            self.Default = u'%s  |  %s  |  %d' % (hs.num(default.pass_value), hs.num(default.warn_value), default.weight)

    def changed(self):
        n = 0
        try:
            if int(self.Weight) != self.default.weight:
                n += 1
        except Exception:
            n += 1
        if not self.Fixed:
            for txt, dv in ((self.Pass, self.default.pass_value), (self.Warn, self.default.warn_value)):
                try:
                    if abs(_float(txt) - dv) > 1e-9:
                        n += 1
                except Exception:
                    n += 1
        return n


class SettingsWindow(OABaseWindow):

    def __init__(self, model, first_time=False):
        wpf.LoadComponent(self, PATH_XAML)
        super(SettingsWindow, self).__init__()
        self.model = model
        self.result = None
        self._loading = True
        self._boxes = {}            # check id -> CheckBox
        self._area_boxes = {}       # area -> CheckBox

        self.UI_model.Text = model
        if first_time:
            self.UI_first_note.Visibility = Visibility.Visible
            self.UI_btn_save.Visibility = Visibility.Collapsed

        std = hs.load()
        self._build_checks(store.excluded(model), std)
        self._fill_standards(std)
        shared = hs.shared_file()
        self.UI_shared_path.Text = shared
        if shared:
            self.UI_src_shared.IsChecked = True
        else:
            self.UI_src_local.IsChecked = True
        self._update_src()
        note = hs.load_note()
        src = hs.loaded_from()
        self._status(note or (u'Standards in use: ' + (src if src else u'the default office standards')))
        self._loading = False
        self._update_changed()

    def _status(self, text):
        self.UI_status.Text = text or u''
        self.UI_status.ToolTip = text or None

    # =========================================================================
    # PAGE 1 -- what to check
    # =========================================================================
    def _build_checks(self, excluded, std):
        panel = self.UI_checks_panel
        panel.Children.Clear()
        for area in hd.AREAS:
            head = CheckBox()
            label = TextBlock()
            label.Text = hd.area_name(area)
            label.FontWeight = FontWeights.SemiBold
            head.Content = label
            head.Margin = Thickness(0, 10, 0, 4)
            head.Tag = area
            head.Click += self._area_click
            panel.Children.Add(head)
            self._area_boxes[area] = head
            for d in [c for c in hd.CHECKS if c.area == area]:
                cb = CheckBox()
                cb.Content = u'%s     %s     (weight %d)' % (d.id, d.name, std.weight(d.id))
                cb.Margin = Thickness(24, 2, 0, 2)
                cb.IsChecked = d.id not in excluded
                cb.Tag = d.id
                cb.Click += self._check_click
                panel.Children.Add(cb)
                self._boxes[d.id] = cb
        self._sync_areas()

    def _sync_areas(self):
        for area, head in self._area_boxes.items():
            states = [bool(self._boxes[c.id].IsChecked) for c in hd.CHECKS if c.area == area]
            if all(states):
                head.IsChecked = True
            elif not any(states):
                head.IsChecked = False
            else:
                head.IsChecked = None
        n = len([b for b in self._boxes.values() if b.IsChecked])
        self.UI_count.Text = u'%d of %d checks included' % (n, len(self._boxes))

    def _area_click(self, sender, e):
        value = bool(sender.IsChecked)
        for c in hd.CHECKS:
            if c.area == sender.Tag:
                self._boxes[c.id].IsChecked = value
        self._sync_areas()

    def _check_click(self, sender, e):
        self._sync_areas()

    def UIe_btn_all(self, sender, e):
        for b in self._boxes.values():
            b.IsChecked = True
        self._sync_areas()

    def UIe_btn_none(self, sender, e):
        for b in self._boxes.values():
            b.IsChecked = False
        self._sync_areas()

    # =========================================================================
    # PAGE 2 -- standards
    # =========================================================================
    def _fill_standards(self, std):
        was = self._loading
        self._loading = True
        defaults = hs.StandardsData.defaults()
        self.UI_datum_ws.Text = std.datum_workset
        self.UI_scope_ws.Text = std.scope_box_workset
        self.UI_link_prefixes.Text = u'|'.join(std.link_prefixes)
        self.UI_link_names.Text = u'|'.join(std.link_names)
        self.UI_cad_ws.Text = std.cad_link_workset
        self.UI_good.Text = u'%d' % std.good_min
        self.UI_watch.Text = u'%d' % std.watch_min
        self._rules = [RuleRow(cid, std.rule(cid), defaults.rule(cid)) for cid in hd.CHECK_IDS if std.rule(cid) is not None]
        self.UI_rules.ItemsSource = self._rules
        self._loading = was
        self._update_changed()

    def _collect(self):
        """(StandardsData, [problems]) from what the page shows."""
        s = hs.StandardsData.defaults()
        errs = []
        s.datum_workset = (self.UI_datum_ws.Text or u'').strip()
        s.scope_box_workset = (self.UI_scope_ws.Text or u'').strip()
        s.link_prefixes = _split(self.UI_link_prefixes.Text)
        s.link_names = _split(self.UI_link_names.Text)
        s.cad_link_workset = (self.UI_cad_ws.Text or u'').strip()
        try:
            s.good_min = int((self.UI_good.Text or u'').strip())
            s.watch_min = int((self.UI_watch.Text or u'').strip())
        except ValueError:
            errs.append(u'Score levels must be whole numbers.')
        for row in self._rules:
            r = s.rule(row.Id)
            try:
                r.weight = int((row.Weight or u'').strip())
            except ValueError:
                errs.append(row.Id + u': weight must be a whole number 1 - 5.')
            if not row.Fixed:
                try:
                    r.pass_value = _float(row.Pass)
                    r.warn_value = _float(row.Warn)
                except ValueError:
                    errs.append(row.Id + u': Pass and Warn must be numbers.')
        if not errs:
            errs = s.problems()
        return s, errs

    def _update_changed(self):
        if self._loading:
            return
        n = sum(r.changed() for r in self._rules)
        d = hs.StandardsData.defaults()
        for val, dv in ((self.UI_datum_ws.Text, d.datum_workset), (self.UI_scope_ws.Text, d.scope_box_workset),
                        (self.UI_link_prefixes.Text, u'|'.join(d.link_prefixes)),
                        (self.UI_link_names.Text, u'|'.join(d.link_names)),
                        (self.UI_cad_ws.Text, d.cad_link_workset),
                        (self.UI_good.Text, u'%d' % d.good_min), (self.UI_watch.Text, u'%d' % d.watch_min)):
            if (val or u'').strip() != dv:
                n += 1
        self.UI_changed.Text = (u'Same as the default office standards' if n == 0
                                else u'%d value(s) differ from the default' % n)

    def UIe_std_changed(self, sender, e):
        self._update_changed()

    def UIe_rule_begin_edit(self, sender, e):
        row = e.Row.Item
        header = u'%s' % e.Column.Header
        if isinstance(row, RuleRow) and row.Fixed and header in (u'Pass', u'Warn'):
            e.Cancel = True

    def UIe_rule_edit_end(self, sender, e):
        # the binding writes the value after this event -- count again afterwards
        self.Dispatcher.BeginInvoke(DispatcherPriority.Background, Action(self._update_changed))

    def UIe_src_changed(self, sender, e):
        self._update_src()

    def _update_src(self):
        shared = bool(self.UI_src_shared.IsChecked)
        self.UI_shared_path.IsEnabled = shared
        self.UI_btn_browse.IsEnabled = shared

    def UIe_btn_browse(self, sender, e):
        dlg = OpenFileDialog()
        dlg.Title = u'Shared standards file (pick one, or type a new name)'
        dlg.Filter = u'Model Health standards (*.ini)|*.ini|All files (*.*)|*.*'
        dlg.CheckFileExists = False
        cur = (self.UI_shared_path.Text or u'').strip()
        if cur:
            try:
                dlg.InitialDirectory = os.path.dirname(cur)
            except Exception:
                pass
            dlg.FileName = os.path.basename(cur)
        else:
            dlg.FileName = u'Bainona_standards.ini'
        if dlg.ShowDialog(self) != True:   # noqa: E712
            return
        path = dlg.FileName
        self.UI_shared_path.Text = path
        self.UI_src_shared.IsChecked = True
        if os.path.isfile(path) and self._confirm(u'This file exists. Load its standards into the page?\n\n%s' % path):
            self._import(path)

    def _import(self, path):
        try:
            std = hs.StandardsData.read(path)
        except Exception as ex:
            self._alert(u'The file can\'t be read:\n%s' % ex)
            return
        self._fill_standards(std)
        probs = std.problems()
        if probs:
            self._alert(u'The file has values that need fixing before SAVE:\n\n' + u'\n'.join(probs[:15]))
        self._status(u'Loaded: %s - press SAVE to use these standards.' % path)
        self.UI_tabs.SelectedIndex = 1

    def UIe_btn_import(self, sender, e):
        dlg = OpenFileDialog()
        dlg.Title = u'Import standards'
        dlg.Filter = u'Model Health standards (*.ini)|*.ini|All files (*.*)|*.*'
        if dlg.ShowDialog(self) == True:   # noqa: E712
            self._import(dlg.FileName)

    def UIe_btn_export(self, sender, e):
        std, errs = self._collect()
        if errs:
            self._alert(u'Fix these values first:\n\n' + u'\n'.join(errs[:15]))
            return
        dlg = SaveFileDialog()
        dlg.Title = u'Export standards'
        dlg.Filter = u'Model Health standards (*.ini)|*.ini'
        dlg.FileName = u'Bainona_standards.ini'
        if dlg.ShowDialog(self) != True:   # noqa: E712
            return
        try:
            std.write(dlg.FileName)
            self._status(u'Exported: %s' % dlg.FileName)
        except Exception as ex:
            self._alert(u'The file could not be written:\n%s' % ex)

    def UIe_btn_reset(self, sender, e):
        self._fill_standards(hs.StandardsData.defaults())
        self._status(u'Default standards loaded into the page - press SAVE to use them.')

    # =========================================================================
    # SAVE
    # =========================================================================
    def UIe_btn_save(self, sender, e):
        self._save(scan=False)

    def UIe_btn_save_scan(self, sender, e):
        self._save(scan=True)

    def _save(self, scan):
        excluded = [cid for cid in hd.CHECK_IDS if not self._boxes[cid].IsChecked]
        if len(excluded) == len(hd.CHECK_IDS):
            self.UI_tabs.SelectedIndex = 0
            self._alert(u'Tick at least one check.')
            return
        std, errs = self._collect()
        if errs:
            self.UI_tabs.SelectedIndex = 1
            self._alert(u'Fix these standards values first:\n\n' + u'\n'.join(errs[:15]))
            return
        shared = (self.UI_shared_path.Text or u'').strip() if self.UI_src_shared.IsChecked else u''
        if self.UI_src_shared.IsChecked and not shared:
            self.UI_tabs.SelectedIndex = 1
            self._alert(u'Choose the shared standards file (Browse...) or pick "On this PC only".')
            return

        same_path = os.path.normcase(shared) == os.path.normcase(hs.shared_file())
        if std.signature() != hs.current().signature() or not same_path:
            if shared and os.path.isfile(shared):
                try:
                    existing = hs.StandardsData.read(shared).signature()
                except Exception:
                    existing = None
                if existing != std.signature() and not self._confirm(
                        u'Save these standards into the shared file?\n\n%s\n\n'
                        u'Every PC that uses this file gets them at its next scan.' % shared):
                    return
            try:
                hs.save(std, shared)
            except Exception as ex:
                self._alert(u'The standards could not be saved (nothing was changed):\n%s' % ex)
                return
        try:
            store.save_options(self.model, excluded)
        except Exception as ex:
            self._alert(u'The scan settings could not be saved:\n%s' % ex)
            return
        self.result = 'scan' if scan else 'saved'
        self.Close()

    def UIe_header_btn_close(self, sender, e):
        self.result = None
        self.Close()
