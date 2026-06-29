# -*- coding: utf-8 -*-
# lw_automation.py -- background UI-automation watcher for the Transfer Project
# Standards ("Select Items To Copy") dialog.
#
# Revit exposes NO API to configure Transfer Project Standards, so after the
# handler PostCommands the dialog we drive it from a worker thread with
# System.Windows.Automation: set Copy-from = source, Check None, tick ONLY
# Line Weights, VERIFY, then OK.
#
# FAIL-SAFE: the watcher only clicks OK if it has confirmed that exactly one
# item -- Line Weights -- is checked. On any uncertainty it clicks Cancel and
# reports failure, so the handler can fall back to manual. It can therefore
# never push the wrong standards into a file.
#
# Threads must not touch WPF / the pyRevit output window. The watcher collects
# log lines and hands them to the handler (handler.last_log); the handler
# flushes them to the output on the main thread.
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

# Dialog title candidates (English Revit). Non-English installs fall back to the
# "has a Check None button" heuristic below.
_TPS_TITLE_HINTS = ('Select Items To Copy', 'Select Items to Copy',
                    'Transfer Project Standards')
_DUP_TITLE_HINTS = ('Duplicate Types',)
_LINE_WEIGHTS    = 'line weights'


# =============================================================================
# Low-level UI Automation helpers (each guarded by the caller)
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
        tp = el.GetCurrentPattern(TogglePattern.Pattern)
        return tp.Current.ToggleState
    except Exception:
        return None


def _set_toggle_on(el):
    """Turn a toggle element On. Returns True if it ends up On."""
    # 1) the element itself supports TogglePattern
    try:
        tp = el.GetCurrentPattern(TogglePattern.Pattern)
        if tp.Current.ToggleState != ToggleState.On:
            tp.Toggle()
        return _toggle_state(el) == ToggleState.On
    except Exception:
        pass
    # 2) a checkbox inside it
    cb = _first(el, ControlType.CheckBox)
    if cb is None:
        # 3) a checkbox in the parent row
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


def _checked_names(window):
    """Names of every element in the dialog whose toggle is On."""
    names = []
    try:
        allel = window.FindAll(TreeScope.Descendants, Condition.TrueCondition)
    except Exception:
        return names
    for el in allel:
        if _toggle_state(el) == ToggleState.On:
            names.append(_name(el))
    return names


def _dump(window, log):
    """Log the dialog's buttons / combos / checked items -- calibration aid."""
    try:
        log.append('  [dump] buttons: ' + ', '.join(
            repr(_name(b)) for b in window.FindAll(
                TreeScope.Descendants, _ctype(ControlType.Button))))
    except Exception as ex:
        log.append('  [dump] buttons failed: {0}'.format(ex))
    try:
        log.append('  [dump] combos: ' + ', '.join(
            repr(_name(c)) for c in window.FindAll(
                TreeScope.Descendants, _ctype(ControlType.ComboBox))))
    except Exception:
        pass
    try:
        log.append('  [dump] checked: ' + ', '.join(
            repr(n) for n in _checked_names(window)))
    except Exception:
        pass


# =============================================================================
# Dialog discovery
# =============================================================================

def _find_tps_window():
    """Find the open Transfer Project Standards dialog, or None."""
    try:
        wins = AutomationElement.RootElement.FindAll(
            TreeScope.Children, _ctype(ControlType.Window))
    except Exception:
        return None
    for w in wins:
        nm = _name(w)
        if any(h in nm for h in _TPS_TITLE_HINTS):
            return w
    # Locale fallback: the dialog has a distinctive "Check None" button.
    for w in wins:
        if _by_name(w, 'Check None') is not None:
            return w
    return None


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
    """Spawns a worker thread that drives one Transfer dialog, then raises the
    handler's ExternalEvent with 'transfer_done' (success) or 'manual_needed'
    (fail-safe)."""

    def __init__(self, handler, ext_event):
        self.handler   = handler
        self.ext_event = ext_event

    def start(self, source_noext):
        self._source_noext = (source_noext or '').lower()
        t = Thread(ThreadStart(self._run))
        t.IsBackground = True
        t.Start()

    # -- worker thread (NO WPF / output access here) --------------------------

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
        # 1) wait for the dialog (PostCommand fires it after Execute returns)
        window = None
        for _ in range(60):                 # ~18s at 0.3s
            window = _find_tps_window()
            if window is not None:
                break
            time.sleep(0.3)
        if window is None:
            log.append('[watcher] dialog never appeared -> manual.')
            return False

        log.append('[watcher] dialog found: {0!r}'.format(_name(window)))
        _dump(window, log)

        # 2) Copy from = source
        if not self._set_copy_from(window, log):
            self._cancel(window, log)
            return False

        # 3) Check None
        btn = _by_name(window, 'Check None')
        if btn is None:
            log.append('[watcher] no "Check None" button -> manual.')
            self._cancel(window, log)
            return False
        try:
            _invoke(btn)
        except Exception as ex:
            log.append('[watcher] Check None failed: {0} -> manual.'.format(ex))
            self._cancel(window, log)
            return False

        # 4) tick Line Weights
        lw = _by_name(window, 'Line Weights')
        if lw is None:
            log.append('[watcher] no "Line Weights" item -> manual.')
            self._cancel(window, log)
            return False
        if not _set_toggle_on(lw):
            log.append('[watcher] could not tick Line Weights -> manual.')
            self._cancel(window, log)
            return False

        # 5) FAIL-SAFE verify: exactly {Line Weights} checked
        checked = [n.lower() for n in _checked_names(window) if n]
        log.append('[watcher] checked after tick: {0}'.format(checked))
        if checked != [_LINE_WEIGHTS]:
            log.append('[watcher] checked set is not exactly Line Weights '
                       '-> CANCEL (fail-safe).')
            self._cancel(window, log)
            return False

        # 6) OK
        ok_btn = _by_name(window, 'OK')
        if ok_btn is None:
            log.append('[watcher] no OK button -> manual.')
            self._cancel(window, log)
            return False
        try:
            _invoke(ok_btn)
        except Exception as ex:
            log.append('[watcher] OK failed: {0} -> manual.'.format(ex))
            self._cancel(window, log)
            return False

        # 7) optional "Duplicate Types" prompt -> accept
        self._accept_duplicate(log)

        # 8) wait for the dialog to close
        for _ in range(40):
            if _find_tps_window() is None:
                log.append('[watcher] transfer complete.')
                return True
            time.sleep(0.25)
        log.append('[watcher] dialog did not close after OK -> manual.')
        return False

    # -- steps ----------------------------------------------------------------

    def _set_copy_from(self, window, log):
        combo = _first(window, ControlType.ComboBox)
        if combo is None:
            log.append('[watcher] no "Copy from" combo -> manual.')
            return False
        # Already on the source?
        if self._source_noext and self._source_noext in _name(combo).lower():
            return True
        try:
            combo.GetCurrentPattern(ExpandCollapsePattern.Pattern).Expand()
        except Exception:
            pass
        items = combo.FindAll(TreeScope.Descendants, _ctype(ControlType.ListItem))
        match = None
        avail = []
        for it in items:
            nm = _name(it)
            avail.append(nm)
            if self._source_noext and self._source_noext in nm.lower():
                match = it
                break
        if match is None:
            log.append('[watcher] source not in Copy-from list {0} -> manual.'
                       .format(avail))
            return False
        try:
            match.GetCurrentPattern(SelectionItemPattern.Pattern).Select()
        except Exception as ex:
            log.append('[watcher] selecting source failed: {0} -> manual.'.format(ex))
            return False
        return True

    def _accept_duplicate(self, log):
        for _ in range(8):                  # ~2s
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

    def _cancel(self, window, log):
        try:
            btn = _by_name(window, 'Cancel')
            if btn is not None:
                _invoke(btn)
                log.append('[watcher] dialog cancelled (no changes made).')
        except Exception:
            pass
