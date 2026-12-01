# -*- coding: utf-8 -*-
"""
Link to All Sites -- placement through Revit's own "Location and Site" dialog.

RevitLinkInstance.Create(doc, type_id, ImportPlacement.Shared) makes Revit open
the dialog it shows when a person links a model "Auto - By Shared Coordinates".
A person would pick a site there and press OK; Revit then places the instance
AND associates it with that site, so Properties shows the site name instead of
<Not Shared>. Nothing is written to the linked file -- this is the same as
linking by shared coordinates by hand (Save shows no "Location Position Changed").

The Revit API cannot pick the site, so a background thread does what the person
would do:

    1. find the dialog: a top-level window titled "Location and Site" that
       belongs to THIS Revit process (FindWindowEx -- constant time; a UI
       Automation search of Revit's own tree slows down as the model grows)
    2. check it is the expected one, or press Cancel:
         - its label reads "Select the Position in '<this link file>'"
         - the Site tab is the selected tab
         - exactly one list holds exactly this link's site names
           (Revit marks a site that already has an instance " (in use)")
         - the wanted site is listed once and is NOT "in use"
    3. select the site the way a mouse click does -- LB_SETCURSEL followed by
       WM_COMMAND/LBN_SELCHANGE to the parent. (UI Automation's Select() only
       moves the highlight; the dialog's own handler never hears about it and
       Revit places the instance at the default site.)
    4. press OK, by its exact name, and wait until the window is destroyed so it
       can never be mistaken for the next dialog.

It never touches Duplicate..., Rename... or Delete -- those edit the sites inside
the linked file. The caller still verifies every placement (Revit's name suffix
and verify_placement against the derived site transform) and compares the
link's sites before and after.

Needs an English Revit: the dialog title, tab and button names are matched as
text. In any other language the window is simply not recognised; Revit's dialog
stays on screen for the person to answer, and the caller's checks catch the
result.
"""

import time
import ctypes

import clr
import System
clr.AddReference('UIAutomationClient')
clr.AddReference('UIAutomationTypes')
from System.Diagnostics import Process
from System.Threading import Thread, ThreadStart
from System.Windows.Automation import (
    AutomationElement,
    ControlType,
    InvokePattern,
    PropertyCondition,
    SelectionItemPattern,
    SelectionPattern,
    TreeScope,
)

DIALOG_TITLE = 'Location and Site'
IN_USE_SUFFIX = ' (in use)'

_LB_FINDSTRINGEXACT = 0x01A2
_LB_SETCURSEL = 0x0186
_LB_GETCURSEL = 0x0188
_WM_COMMAND = 0x0111
_LBN_SELCHANGE = 1

_POLL = 0.02          # how often the watcher looks for the dialog
_FILL_WAIT = 3.0      # the window can exist before its controls are filled
_GONE_WAIT = 10.0     # how long to wait for the dialog to close after OK


def _name(el):
    try:
        return (el.Current.Name or '').strip()
    except Exception:
        return ''


def _base_site_name(name):
    if name.endswith(IN_USE_SUFFIX):
        return name[:-len(IN_USE_SUFFIX)]
    return name


def _of_type(ct):
    return PropertyCondition(AutomationElement.ControlTypeProperty, ct)


class SiteDialogDriver(object):
    """
    Background watcher. Usage, inside an open transaction:

        driver = SiteDialogDriver()
        try:
            for site in sites:
                driver.arm(file_labels, site_names, site)
                inst = RevitLinkInstance.Create(doc, type_id, ImportPlacement.Shared)
                driver.settle()
                driver.disarm()
                if driver.abort: raise ...
        finally:
            driver.stop()
    """

    def __init__(self):
        self._pid = Process.GetCurrentProcess().Id
        self._target = None
        self._labels = ()
        self._site_names = None
        self._done = False
        self._seen = False
        self._stop = False
        self.abort = None
        self.log = []
        thread = Thread(ThreadStart(self._run))
        thread.IsBackground = True
        thread.Start()

    # ---- main-thread side ---------------------------------------------------

    def arm(self, file_labels, site_names, target):
        """file_labels: names the dialog may show for the link file.
        site_names: every site name in the linked file (stripped)."""
        self._labels = tuple(file_labels)
        self._site_names = sorted(site_names)
        self.abort = None
        self._done = False
        self._seen = False
        self._target = target

    def settle(self, timeout=12.0):
        """After Create returns: wait until the watcher has finished with the dialog."""
        t_end = time.time() + timeout
        while self._seen and not self._done and time.time() < t_end:
            time.sleep(0.01)

    def disarm(self):
        self._target = None

    def stop(self):
        self._target = None
        self._stop = True

    # ---- watcher side ---------------------------------------------------------

    def _find(self):
        user32 = ctypes.windll.user32
        hwnd = 0
        for _ in range(16):   # another Revit session may have its own dialog open
            hwnd = user32.FindWindowExW(None, hwnd, None, DIALOG_TITLE)
            if not hwnd:
                return None
            pid = ctypes.c_ulong(0)
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value == self._pid:
                return AutomationElement.FromHandle(System.IntPtr(hwnd))
        return None

    def _button(self, dlg, label):
        for b in dlg.FindAll(TreeScope.Descendants, _of_type(ControlType.Button)):
            if _name(b) == label:
                return b
        return None

    def _cancel(self, dlg, why):
        self.abort = why
        self.log.append('CANCEL: ' + why)
        button = self._button(dlg, 'Cancel') if dlg is not None else None
        if button is not None:
            button.GetCurrentPattern(InvokePattern.Pattern).Invoke()

    def _drive(self, dlg, target):
        # 1. this dialog is about OUR link file
        texts = []
        t_end = time.time() + _FILL_WAIT
        while time.time() < t_end:
            texts = [_name(t) for t in dlg.FindAll(TreeScope.Descendants,
                                                   _of_type(ControlType.Text))]
            if texts:
                break
            time.sleep(0.05)
        wanted = ["Select the Position in '{0}'".format(lbl) for lbl in self._labels]
        if not any(t.startswith(w) for t in texts for w in wanted):
            return self._cancel(dlg, 'dialog is not about this link file (texts: {0})'.format(texts))

        # 2. the Site tab is the one showing
        site_tab = None
        for tab in dlg.FindAll(TreeScope.Descendants, _of_type(ControlType.TabItem)):
            if _name(tab) == 'Site':
                site_tab = tab
        if site_tab is None or not site_tab.GetCurrentPattern(
                SelectionItemPattern.Pattern).Current.IsSelected:
            return self._cancel(dlg, 'the Site tab is not the selected tab')

        # 3. the ONE list whose items are exactly this link's sites
        matches = []
        t_end = time.time() + _FILL_WAIT
        while not matches and time.time() < t_end:
            for lst in dlg.FindAll(TreeScope.Descendants, _of_type(ControlType.List)):
                items = list(lst.FindAll(TreeScope.Descendants, _of_type(ControlType.ListItem)))
                if sorted(_base_site_name(_name(i)) for i in items) == self._site_names:
                    matches.append((lst, items))
            if not matches:
                time.sleep(0.05)
        if len(matches) != 1:
            return self._cancel(dlg, '{0} lists match the site names of this link'.format(len(matches)))
        lst, items = matches[0]
        if len([i for i in items if _name(i) == target]) != 1:
            return self._cancel(dlg, 'site "{0}" is not free in the dialog (already in use?)'.format(target))

        # 4. select it the way a click does, and read the selection back
        hwnd = lst.Current.NativeWindowHandle
        if not hwnd:
            return self._cancel(dlg, 'the site list has no window handle')
        user32 = ctypes.windll.user32
        idx = user32.SendMessageW(hwnd, _LB_FINDSTRINGEXACT, -1, ctypes.c_wchar_p(target))
        if idx < 0:
            return self._cancel(dlg, 'site "{0}" not found in the list control'.format(target))
        user32.SendMessageW(hwnd, _LB_SETCURSEL, idx, 0)
        if user32.SendMessageW(hwnd, _LB_GETCURSEL, 0, 0) != idx:
            return self._cancel(dlg, 'the list did not accept the selection')
        ctrl_id = user32.GetDlgCtrlID(hwnd)
        user32.SendMessageW(user32.GetParent(hwnd), _WM_COMMAND,
                            (_LBN_SELCHANGE << 16) | (ctrl_id & 0xFFFF), hwnd)
        selected = [_name(s) for s in
                    lst.GetCurrentPattern(SelectionPattern.Pattern).Current.GetSelection()]
        if selected != [target]:
            return self._cancel(dlg, 'selection reads back as {0}'.format(selected))

        # 5. OK -- by exact name. Duplicate / Rename / Delete are never touched.
        ok = self._button(dlg, 'OK')
        if ok is None:
            return self._cancel(dlg, 'OK button not found')
        ok.GetCurrentPattern(InvokePattern.Pattern).Invoke()

    def _wait_gone(self, dlg):
        t_end = time.time() + _GONE_WAIT
        while time.time() < t_end:
            try:
                dlg.Current.Name          # raises once the window is destroyed
            except Exception:
                return
            time.sleep(0.02)
        self.log.append('the dialog was still open {0:.0f} s after OK/Cancel'.format(_GONE_WAIT))

    def _run(self):
        while not self._stop:
            target = self._target
            if target is not None and not self._done:
                dlg = None
                try:
                    dlg = self._find()
                    if dlg is not None:
                        self._seen = True
                        self._drive(dlg, target)
                        self._wait_gone(dlg)
                        self._done = True
                except Exception as ex:
                    try:
                        self._cancel(dlg, 'watcher error: {0}'.format(ex))
                    except Exception:
                        pass
                    self._done = True
            time.sleep(_POLL)


def is_english_revit(app):
    """The dialog is matched by its English texts."""
    try:
        return str(app.Language).startswith('English')
    except Exception:
        return False


def file_labels_for(linked_doc, link_type_name):
    """Names the dialog may use for the link file."""
    labels = set()
    for raw in (link_type_name, getattr(linked_doc, 'PathName', '') or ''):
        if raw:
            base = raw.replace('/', '\\').split('\\')[-1]
            labels.add(base)
            if not base.lower().endswith('.rvt'):
                labels.add(base + '.rvt')
    try:
        if linked_doc.Title:
            labels.add(linked_doc.Title + '.rvt')
            labels.add(linked_doc.Title)
    except Exception:
        pass
    return sorted(labels)
