# -*- coding: utf-8 -*-
# lw_automation.py -- background UI-automation watcher for the Transfer Project
# Standards ("Select Items To Copy") dialog.
#
# Revit exposes NO API to configure Transfer Project Standards, so after the
# handler PostCommands the dialog we drive it from a worker thread with
# System.Windows.Automation: set Copy-from = source, Check None, tick EXACTLY
# the requested row(s) (see standards_catalog.py), VERIFY, then OK.
#
# The dialog is a CHILD of the Revit main window (not a desktop-level window),
# so we locate it by its distinctive 'Copy from:' combo + 'Check None' button
# and scope every action to their lowest common ancestor (the dialog), never to
# the whole Revit UI.
#
# FAIL-SAFE: only clicks OK after confirming the checked set is EXACTLY the
# requested row set (no more, no less). On any uncertainty -- a row not found,
# an extra row checked, anything -- it clicks Cancel and reports failure, so
# the handler can fall back to manual. Wrong/partial standards can never be
# transferred.
#
# Author: Omar Abdelaziz

import time

import clr
clr.AddReference('UIAutomationClient')
clr.AddReference('UIAutomationTypes')

from System.Windows.Automation import (
    AutomationElement,
    TreeScope,
    TreeWalker,
    PropertyCondition,
    Condition,
    ControlType,
    InvokePattern,
    TogglePattern,
    ToggleState,
    SelectionItemPattern,
    ExpandCollapsePattern,
)
from System.Threading import Thread, ThreadStart

_DUP_TITLE_HINTS = ('Duplicate Types',)


# =============================================================================
# Low-level helpers
# =============================================================================

def _ctype(ct):
    return PropertyCondition(AutomationElement.ControlTypeProperty, ct)


def _by_name(root, name):
    return root.FindFirst(
        TreeScope.Descendants,
        PropertyCondition(AutomationElement.NameProperty, name))


def _first(root, ct):
    return root.FindFirst(TreeScope.Descendants, _ctype(ct))


def _name(el):
    try:
        return (el.Current.Name or '').strip()
    except Exception:
        return ''


def _invoke(el):
    el.GetCurrentPattern(InvokePattern.Pattern).Invoke()


def _toggle_state(el):
    try:
        return el.GetCurrentPattern(TogglePattern.Pattern).Current.ToggleState
    except Exception:
        return None


def _runtime_id(el):
    try:
        return tuple(el.GetRuntimeId())
    except Exception:
        return None


def _ancestors(el):
    chain = []
    walker = TreeWalker.ControlViewWalker
    cur = el
    guard = 0
    while cur is not None and guard < 50:
        chain.append(cur)
        try:
            cur = walker.GetParent(cur)
        except Exception:
            break
        guard += 1
    return chain


def _lca(a, b):
    """Lowest common ancestor of two elements (the dialog that contains both)."""
    ids_b = set()
    for x in _ancestors(b):
        rid = _runtime_id(x)
        if rid is not None:
            ids_b.add(rid)
    for x in _ancestors(a):
        rid = _runtime_id(x)
        if rid is not None and rid in ids_b:
            return x
    return None


def _set_toggle_on(el):
    """Turn a toggle element On. Returns True if it ends up On."""
    try:
        tp = el.GetCurrentPattern(TogglePattern.Pattern)
        if tp.Current.ToggleState != ToggleState.On:
            tp.Toggle()
        return _toggle_state(el) == ToggleState.On
    except Exception:
        pass
    cb = _first(el, ControlType.CheckBox)
    if cb is None:
        try:
            parent = TreeWalker.ControlViewWalker.GetParent(el)
            if parent is not None:
                cb = _first(parent, ControlType.CheckBox)
        except Exception:
            cb = None
    if cb is not None:
        try:
            tp = cb.GetCurrentPattern(TogglePattern.Pattern)
            if tp.Current.ToggleState != ToggleState.On:
                tp.Toggle()
            return _toggle_state(cb) == ToggleState.On
        except Exception:
            return False
    return False


def _checked_names(dialog):
    names = []
    try:
        allel = dialog.FindAll(TreeScope.Descendants, Condition.TrueCondition)
    except Exception:
        return names
    for el in allel:
        if _toggle_state(el) == ToggleState.On:
            names.append(_name(el))
    return names


def _dump(dialog, log):
    """Log the dialog's controls -- calibration aid (scoped, so it's small)."""
    try:
        log.append('  [dump] buttons: ' + ', '.join(
            repr(_name(b)) for b in dialog.FindAll(
                TreeScope.Descendants, _ctype(ControlType.Button)) if _name(b)))
    except Exception:
        pass
    for label, ct in (('combos', ControlType.ComboBox),
                      ('listitems', ControlType.ListItem),
                      ('dataitems', ControlType.DataItem),
                      ('checkboxes', ControlType.CheckBox)):
        try:
            vals = [_name(x) for x in dialog.FindAll(
                TreeScope.Descendants, _ctype(ct))]
            vals = [v for v in vals if v]
            if vals:
                log.append('  [dump] {0}: '.format(label)
                           + ', '.join(repr(v) for v in vals))
        except Exception:
            pass
    try:
        toggles = []
        for el in dialog.FindAll(TreeScope.Descendants, Condition.TrueCondition):
            st = _toggle_state(el)
            if st is not None:
                toggles.append('{0!r}={1}'.format(
                    _name(el), 'On' if st == ToggleState.On else 'Off'))
        if toggles:
            log.append('  [dump] toggles: ' + ', '.join(toggles))
    except Exception:
        pass


def _find_dialog():
    """Locate the Transfer dialog via its 'Copy from:' combo + 'Check None'
    button. Returns (dialog_element, copy_from_combo) or (None, None)."""
    root = AutomationElement.RootElement
    combo = root.FindFirst(
        TreeScope.Descendants,
        PropertyCondition(AutomationElement.NameProperty, 'Copy from:'))
    check_none = root.FindFirst(
        TreeScope.Descendants,
        PropertyCondition(AutomationElement.NameProperty, 'Check None'))
    if combo is None or check_none is None:
        return None, None
    dialog = _lca(combo, check_none)
    return dialog, combo


def _find_dialog_by_title(hints):
    try:
        wins = AutomationElement.RootElement.FindAll(
            TreeScope.Children, _ctype(ControlType.Window))
    except Exception:
        return None
    for w in wins:
        nm = _name(w)
        if any(h in nm for h in hints):
            return w
    return None


# =============================================================================
# Watcher
# =============================================================================

class TPSWatcher(object):

    def __init__(self, handler, ext_event):
        self.handler   = handler
        self.ext_event = ext_event

    def start(self, source_noext, tps_rows):
        """tps_rows: exact TPS dialog row names to tick (from
        standards_catalog.rows_for()). The watcher ticks every one and only
        clicks OK if the checked set ends up exactly equal to this list."""
        self._source_noext = (source_noext or '').lower()
        self._tps_rows     = list(tps_rows or [])
        t = Thread(ThreadStart(self._run))
        t.IsBackground = True
        t.Start()

    def _run(self):
        log = ['[watcher] looking for Transfer dialog...']
        ok = False
        try:
            ok = self._drive(log)
        except Exception as ex:
            log.append('[watcher] exception: {0}'.format(ex))
            ok = False
        self.handler.last_log = log
        self.handler.pending_action = 'transfer_done' if ok else 'manual_needed'
        try:
            self.ext_event.Raise()
        except Exception:
            pass

    def _drive(self, log):
        if not self._tps_rows:
            log.append('[watcher] no standards requested -> manual.')
            return False

        # 1) wait for the dialog
        dialog = combo = None
        for _ in range(60):                 # ~18s
            dialog, combo = _find_dialog()
            if dialog is not None and combo is not None:
                break
            time.sleep(0.3)
        if dialog is None or combo is None:
            log.append('[watcher] Transfer dialog not found -> manual.')
            return False

        log.append('[watcher] dialog scoped via Copy-from + Check None.')
        log.append('[watcher] requesting rows: {0}'.format(self._tps_rows))
        _dump(dialog, log)

        # 2) Copy from = source
        if not self._set_copy_from(combo, log):
            self._cancel(dialog, log)
            return False

        # 3) Check None
        cn = _by_name(dialog, 'Check None')
        if cn is None:
            log.append('[watcher] no "Check None" -> manual.')
            self._cancel(dialog, log)
            return False
        try:
            _invoke(cn)
        except Exception as ex:
            log.append('[watcher] Check None failed: {0} -> manual.'.format(ex))
            self._cancel(dialog, log)
            return False

        # 4) tick every requested row
        for row_name in self._tps_rows:
            el = _by_name(dialog, row_name)
            if el is None:
                log.append('[watcher] row {0!r} not found -> manual.'.format(row_name))
                self._cancel(dialog, log)
                return False
            if not _set_toggle_on(el):
                log.append('[watcher] could not tick {0!r} -> manual.'.format(row_name))
                self._cancel(dialog, log)
                return False

        # 5) FAIL-SAFE verify: checked set must be EXACTLY the requested rows
        checked  = sorted(n.lower() for n in _checked_names(dialog) if n)
        expected = sorted(n.lower() for n in self._tps_rows)
        log.append('[watcher] checked after ticking: {0}'.format(checked))
        if checked != expected:
            log.append('[watcher] checked set != requested set -> CANCEL (fail-safe).')
            self._cancel(dialog, log)
            return False

        # 6) OK
        ok_btn = _by_name(dialog, 'OK')
        if ok_btn is None:
            log.append('[watcher] no OK button -> manual.')
            self._cancel(dialog, log)
            return False
        try:
            _invoke(ok_btn)
        except Exception as ex:
            log.append('[watcher] OK failed: {0} -> manual.'.format(ex))
            self._cancel(dialog, log)
            return False

        # 7) optional Duplicate Types prompt
        self._accept_duplicate(log)

        # 8) wait for close
        for _ in range(40):
            d, _c = _find_dialog()
            if d is None:
                log.append('[watcher] transfer complete.')
                return True
            time.sleep(0.25)
        log.append('[watcher] dialog did not close after OK -> manual.')
        return False

    def _set_copy_from(self, combo, log):
        try:
            combo.GetCurrentPattern(ExpandCollapsePattern.Pattern).Expand()
        except Exception:
            pass
        time.sleep(0.2)
        items = combo.FindAll(TreeScope.Descendants, _ctype(ControlType.ListItem))
        avail = [_name(it) for it in items]
        match = None
        # exactly one candidate -> it must be the source
        if items.Count == 1:
            match = items[0]
        else:
            for it in items:
                if self._source_noext and self._source_noext in _name(it).lower():
                    match = it
                    break
        if match is None:
            log.append('[watcher] source {0!r} not in Copy-from list {1} -> manual.'
                       .format(self._source_noext, avail))
            return False
        try:
            match.GetCurrentPattern(SelectionItemPattern.Pattern).Select()
            log.append('[watcher] Copy-from set to {0!r}.'.format(_name(match)))
        except Exception as ex:
            log.append('[watcher] selecting source failed: {0} -> manual.'.format(ex))
            return False
        return True

    def _accept_duplicate(self, log):
        for _ in range(8):
            dup = _find_dialog_by_title(_DUP_TITLE_HINTS)
            if dup is not None:
                ok = _by_name(dup, 'OK')
                if ok is not None:
                    try:
                        _invoke(ok)
                        log.append('[watcher] accepted Duplicate Types prompt.')
                    except Exception:
                        pass
                return
            time.sleep(0.25)

    def _cancel(self, dialog, log):
        try:
            btn = _by_name(dialog, 'Cancel')
            if btn is not None:
                _invoke(btn)
                log.append('[watcher] dialog cancelled (no changes made).')
        except Exception:
            pass
