# -*- coding: utf-8 -*-
# Settings -- ported tool, generated from its own source; see the panel README
# Author: Islam Abohadia

__title__  = 'Settings'
__author__ = 'Islam Abohadia'
__doc__ = """Version = 1.0.0.0
Date    = 17.12.2026
_____________________________________________________________________
Description:

Your own workset settings: what happens when you place elements, which
notices you see, and how the manager behaves.

_____________________________________________________________________
How-To:

1. Change what you need and click Save.
2. Restore defaults puts the original values back in the form.

_____________________________________________________________________
Notes:

* Saved for this Windows user only, in the Bainona folder under AppData.

_____________________________________________________________________
Last Updates:
- [17.12.2026] pending test -- Window no longer shows in the Windows taskbar.
- [16.12.2026] pending test -- New options: live watcher, wrong-workset notice, show the highlighted element in Review.
- [15.12.2026] 1.0.0.0 -- Initial release, pending test.
"""

import os

import clr
clr.AddReference('PresentationCore')
clr.AddReference('PresentationFramework')
clr.AddReference('WindowsBase')
from System.Windows import Visibility

import bws_common as common
import bws_ui as ui


class SettingsWindow(ui.ToolWindow):
    def __init__(self, xaml_file):
        ui.ToolWindow.__init__(self, xaml_file)
        self.btnSave.Click += self.on_save
        self.btnCancel.Click += lambda s, e: self.Close()
        self.btnDefaults.Click += lambda s, e: self.fill(dict(common.DEFAULT_SETTINGS))
        self.fill(common.load_settings())

    def fill(self, s):
        self.rbReassign.IsChecked = s['mode'] == common.MODE_REASSIGN
        self.rbFollow.IsChecked = s['mode'] == common.MODE_FOLLOW
        self.chkLive.IsChecked = bool(s.get('live', True))
        self.chkAudit.IsChecked = bool(s.get('audit_notice', True))
        self.chkFollowNotice.IsChecked = bool(s['follow_notice'])
        self.chkNudge.IsChecked = bool(s['nudge_enabled'])
        self.tbThreshold.Text = str(s['nudge_threshold'])
        self.chkUnmapped.IsChecked = bool(s['warn_unmapped'])
        self.chkFamily.IsChecked = bool(s['warn_family_load'])
        self.chkOthers.IsChecked = bool(s['warn_others'])
        self.chkOwner.IsChecked = bool(s['notify_owner'])
        self.chkMapping.IsChecked = bool(s['notify_mapping'])
        self.tbSeconds.Text = str(s['notice_seconds'])
        self.chkCheckout.IsChecked = bool(s['checkout_on_claim'])
        self.chkAutoFilters.IsChecked = bool(s.get('auto_category_filters', True))
        self.chkReviewAuto.IsChecked = bool(s.get('review_autoview', False))

    def _int(self, box, low, high, label):
        try:
            value = int((box.Text or '').strip())
        except Exception:
            value = None
        if value is None or value < low or value > high:
            raise ValueError('{}: enter a whole number from {} to {}.'.format(label, low, high))
        return value

    def on_save(self, sender, args):
        try:
            threshold = self._int(self.tbThreshold, 2, 50, 'Placements in a row')
            seconds = self._int(self.tbSeconds, 2, 30, 'Notice time')
        except ValueError as ex:
            self.txtError.Text = str(ex)
            self.txtError.Visibility = Visibility.Visible
            return
        self.txtError.Visibility = Visibility.Collapsed
        settings = common.load_settings()
        settings.update({
            'mode': common.MODE_FOLLOW if self.rbFollow.IsChecked else common.MODE_REASSIGN,
            'follow_notice': bool(self.chkFollowNotice.IsChecked),
            'nudge_enabled': bool(self.chkNudge.IsChecked),
            'nudge_threshold': threshold,
            'warn_unmapped': bool(self.chkUnmapped.IsChecked),
            'warn_family_load': bool(self.chkFamily.IsChecked),
            'warn_others': bool(self.chkOthers.IsChecked),
            'notify_owner': bool(self.chkOwner.IsChecked),
            'notify_mapping': bool(self.chkMapping.IsChecked),
            'notice_seconds': seconds,
            'checkout_on_claim': bool(self.chkCheckout.IsChecked),
            'auto_category_filters': bool(self.chkAutoFilters.IsChecked),
            'audit_notice': bool(self.chkAudit.IsChecked),
            'review_autoview': bool(self.chkReviewAuto.IsChecked),
        })
        common.save_settings(settings)
        live = bool(self.chkLive.IsChecked)
        if live != common.is_live():
            common.set_live(live)          # same as pressing the Live Watcher button
            common.sync_live_icon(live)
        self.Close()


def main():
    SettingsWindow(os.path.join(os.path.dirname(__file__), 'settings.xaml')).ShowDialog()


if __name__ == '__main__':
    from bainona.errors import run_tool
    run_tool(main, __title__)
