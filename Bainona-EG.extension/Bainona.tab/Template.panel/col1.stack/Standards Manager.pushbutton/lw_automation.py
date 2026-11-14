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

from System.Diagnostics import Process
from System.Windows.Automation import (
    AutomationElement,
    TreeScope,
    TreeWalker,
    PropertyCondition,
    AndCondition,
    Condition,
    ControlType,
    InvokePattern,
    TogglePattern,
    ToggleState,
    SelectionItemPattern,
    SelectionPattern,
    ValuePattern,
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
    try:
        el.GetCurrentPattern(InvokePattern.Pattern).Invoke()
        return True
    except Exception:
        pass
    try:
        el.GetCurrentPattern(TogglePattern.Pattern).Toggle()
        return True
    except Exception:
        pass
    return False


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


def _pid(el):
    try:
        return el.Current.ProcessId
    except Exception:
        return None


def _find_button_by_prefix(root, prefix):
    prefix_lower = prefix.lower()
    try:
        for ct in (ControlType.Button, ControlType.Custom, ControlType.Text):
            for el in root.FindAll(TreeScope.Descendants, _ctype(ct)):
                nm = _name(el).lower()
                if nm.startswith(prefix_lower) or prefix_lower in nm:
                    if ct == ControlType.Text:
                        try:
                            parent = TreeWalker.ControlViewWalker.GetParent(el)
                            if parent is not None:
                                return parent
                        except Exception:
                            pass
                    return el
    except Exception:
        pass
    return None


def _find_dialog(my_pid=None):
    """Locate the Transfer dialog via its 'Copy from:' combo + 'Check None'
    button. Restricted to THIS Revit process (SM-7). Returns (dialog_element, copy_from_combo)
    or (None, None)."""
    if my_pid is None:
        try:
            my_pid = Process.GetCurrentProcess().Id
        except Exception:
            my_pid = None

    root = AutomationElement.RootElement
    try:
        if my_pid is not None:
            pid_cond = PropertyCondition(AutomationElement.ProcessIdProperty, my_pid)
            combo_cond = AndCondition(pid_cond, PropertyCondition(AutomationElement.NameProperty, 'Copy from:'))
            check_none_cond = AndCondition(pid_cond, PropertyCondition(AutomationElement.NameProperty, 'Check None'))
        else:
            combo_cond = PropertyCondition(AutomationElement.NameProperty, 'Copy from:')
            check_none_cond = PropertyCondition(AutomationElement.NameProperty, 'Check None')

        combo = root.FindFirst(TreeScope.Descendants, combo_cond)
        check_none = root.FindFirst(TreeScope.Descendants, check_none_cond)
    except Exception:
        return None, None

    if combo is None or check_none is None:
        return None, None

    dialog = _lca(combo, check_none)
    if dialog is None:
        return None, None

    if my_pid is not None and _pid(dialog) != my_pid:
        return None, None

    return dialog, combo


def _find_duplicate_dialog(dialog=None, my_pid=None):
    """Find the Duplicate Types prompt owned by THIS Revit process (SM-5, SM-7).
    Checks both child windows of the TPS dialog and top-level windows."""
    if my_pid is None:
        try:
            my_pid = Process.GetCurrentProcess().Id
        except Exception:
            my_pid = None

    candidates = []
    if dialog is not None:
        try:
            child_wins = dialog.FindAll(TreeScope.Descendants, _ctype(ControlType.Window))
            for cw in child_wins:
                candidates.append(cw)
        except Exception:
            pass

    try:
        root_wins = AutomationElement.RootElement.FindAll(TreeScope.Children, _ctype(ControlType.Window))
        for rw in root_wins:
            candidates.append(rw)
    except Exception:
        pass

    for w in candidates:
        if my_pid is not None and _pid(w) != my_pid:
            continue
        nm = _name(w)
        if any(h in nm for h in _DUP_TITLE_HINTS):
            return w
        try:
            has_overwrite = _find_button_by_prefix(w, 'Overwrite') is not None
            has_new_only = _find_button_by_prefix(w, 'New Only') is not None
            if has_overwrite and has_new_only:
                return w
        except Exception:
            pass

    return None


# =============================================================================
# Watcher
# =============================================================================

class TPSWatcher(object):

    def __init__(self, handler, ext_event):
        self.handler   = handler
        self.ext_event = ext_event
        self._cancelled = False
        try:
            self._my_pid = Process.GetCurrentProcess().Id
        except Exception:
            self._my_pid = None

    def cancel(self):
        """Cancel the watcher thread and dismiss any open dialog (SM-1)."""
        self._cancelled = True
        try:
            d, _ = _find_dialog(self._my_pid)
            if d is not None:
                self._cancel(d, [])
        except Exception:
            pass

    def start(self, source_name, source_noext, tps_rows):
        """source_name: file name of source (e.g. Office_Standards.rvt).
        source_noext: file name without extension.
        tps_rows: exact TPS dialog row names to tick."""
        self._cancelled    = False
        self._source_name  = (source_name or '').strip().lower()
        self._source_noext = (source_noext or '').strip().lower()
        self._tps_rows     = list(tps_rows or [])
        t = Thread(ThreadStart(self._run))
        t.IsBackground = True
        t.Start()

    def _run(self):
        log = ['[watcher] looking for Transfer dialog...']
        outcome = 'manual'
        try:
            outcome = self._drive(log)
        except Exception as ex:
            log.append('[watcher] exception: {0}'.format(ex))
            outcome = 'manual'

        if self._cancelled or outcome == 'cancelled':
            log.append('[watcher] cancelled.')
            self.handler.last_log = log
            return

        self.handler.last_log = log
        # SM-6: Write to dedicated watcher_action slot (not shared with Stop)
        if outcome == 'done':
            self.handler.watcher_action = 'transfer_done'
        elif outcome == 'error':
            self.handler.watcher_action = 'transfer_error'
        else:
            self.handler.watcher_action = 'manual_needed'

        try:
            self.ext_event.Raise()
        except Exception:
            pass

    def _drive(self, log):
        if not self._tps_rows:
            log.append('[watcher] no standards requested -> manual.')
            return 'manual'

        # 1) wait for the dialog (SM-7: scoped to this Revit process)
        dialog = combo = None
        for _ in range(60):                 # ~18s
            if self._cancelled:
                return 'cancelled'
            dialog, combo = _find_dialog(self._my_pid)
            if dialog is not None and combo is not None:
                break
            time.sleep(0.3)
        if dialog is None or combo is None:
            log.append('[watcher] Transfer dialog not found -> manual.')
            return 'manual'

        log.append('[watcher] dialog scoped via Copy-from + Check None.')
        log.append('[watcher] requesting rows: {0}'.format(self._tps_rows))
        _dump(dialog, log)

        # 2) Copy from = source (SM-3, SM-4: exact match & read-back verify)
        if not self._set_copy_from(combo, log):
            self._cancel(dialog, log)
            return 'manual'

        # 3) Check None
        cn = _by_name(dialog, 'Check None')
        if cn is None:
            log.append('[watcher] no "Check None" -> manual.')
            self._cancel(dialog, log)
            return 'manual'
        try:
            _invoke(cn)
        except Exception as ex:
            log.append('[watcher] Check None failed: {0} -> manual.'.format(ex))
            self._cancel(dialog, log)
            return 'manual'

        # 4) tick every requested row
        for row_name in self._tps_rows:
            if self._cancelled:
                self._cancel(dialog, log)
                return 'cancelled'
            el = _by_name(dialog, row_name)
            if el is None:
                log.append('[watcher] row {0!r} not found -> manual.'.format(row_name))
                self._cancel(dialog, log)
                return 'manual'
            if not _set_toggle_on(el):
                log.append('[watcher] could not tick {0!r} -> manual.'.format(row_name))
                self._cancel(dialog, log)
                return 'manual'

        # 5) FAIL-SAFE verify: checked set must be EXACTLY the requested rows
        checked  = sorted(n.lower() for n in _checked_names(dialog) if n)
        expected = sorted(n.lower() for n in self._tps_rows)
        log.append('[watcher] checked after ticking: {0}'.format(checked))
        if checked != expected:
            log.append('[watcher] checked set != requested set -> CANCEL (fail-safe).')
            self._cancel(dialog, log)
            return 'manual'

        # 6) OK
        ok_btn = _by_name(dialog, 'OK')
        if ok_btn is None:
            log.append('[watcher] no OK button -> manual.')
            self._cancel(dialog, log)
            return 'manual'
        try:
            _invoke(ok_btn)
            log.append('[watcher] clicked OK.')
        except Exception as ex:
            log.append('[watcher] OK failed: {0} -> manual.'.format(ex))
            self._cancel(dialog, log)
            return 'manual'

        # 7 & 8) Wait for TPS dialog to close AND handle any Duplicate Types prompt (SM-5)
        for _ in range(60):                 # ~15s
            if self._cancelled:
                return 'cancelled'

            # Check for Duplicate Types prompt
            dup = _find_duplicate_dialog(dialog, self._my_pid)
            if dup is not None:
                log.append('[watcher] Duplicate Types prompt detected.')
                overwrite_btn = _find_button_by_prefix(dup, 'Overwrite')
                if overwrite_btn is not None and _invoke(overwrite_btn):
                    log.append('[watcher] clicked Overwrite on Duplicate Types prompt.')
                    for _d in range(20):
                        time.sleep(0.2)
                        if _find_duplicate_dialog(dialog, self._my_pid) is None:
                            break
                else:
                    log.append('[watcher] could not click Overwrite on Duplicate Types prompt -> error.')
                    cancel_btn = _find_button_by_prefix(dup, 'Cancel')
                    if cancel_btn is not None:
                        _invoke(cancel_btn)
                    return 'error'

            # Check if TPS dialog is closed
            d, _c = _find_dialog(self._my_pid)
            if d is None:
                time.sleep(0.3)
                dup_after = _find_duplicate_dialog(None, self._my_pid)
                if dup_after is not None:
                    overwrite_btn = _find_button_by_prefix(dup_after, 'Overwrite')
                    if overwrite_btn is not None and _invoke(overwrite_btn):
                        log.append('[watcher] clicked Overwrite on delayed Duplicate Types prompt.')
                        time.sleep(0.3)
                        return 'done'
                    else:
                        log.append('[watcher] delayed Duplicate Types prompt could not be answered -> error.')
                        cancel_btn = _find_button_by_prefix(dup_after, 'Cancel')
                        if cancel_btn is not None:
                            _invoke(cancel_btn)
                        return 'error'

                log.append('[watcher] transfer complete.')
                return 'done'

            time.sleep(0.25)

        dup = _find_duplicate_dialog(dialog, self._my_pid)
        if dup is not None:
            log.append('[watcher] Duplicate Types prompt could not be answered (timed out) -> error.')
            cancel_btn = _find_button_by_prefix(dup, 'Cancel')
            if cancel_btn is not None:
                _invoke(cancel_btn)
            return 'error'

        log.append('[watcher] dialog did not close after OK -> manual.')
        return 'manual'

    def _set_copy_from(self, combo, log):
        try:
            combo.GetCurrentPattern(ExpandCollapsePattern.Pattern).Expand()
        except Exception:
            pass
        time.sleep(0.2)
        items = combo.FindAll(TreeScope.Descendants, _ctype(ControlType.ListItem))
        avail = [_name(it) for it in items]

        # SM-3 & SM-4: Copy-from pick must match the source by exact name
        # (not substring), even when the list has one item.
        candidates = []
        for it in items:
            it_name = _name(it).strip().lower()
            if it_name == self._source_name or it_name == self._source_noext:
                candidates.append(it)

        if len(candidates) != 1:
            log.append('[watcher] exact match for source ({0!r} / {1!r}) not found in '
                       'Copy-from list {2} (found {3}) -> manual.'.format(
                           self._source_name, self._source_noext, avail, len(candidates)))
            return False

        match = candidates[0]
        try:
            match.GetCurrentPattern(SelectionItemPattern.Pattern).Select()
            time.sleep(0.1)
        except Exception as ex:
            log.append('[watcher] selecting source failed: {0} -> manual.'.format(ex))
            return False

        # Read the selection back and verify it is the source (SM-4)
        selected_name = None
        try:
            sp = combo.GetCurrentPattern(SelectionPattern.Pattern)
            sel = sp.Current.GetSelection()
            if sel and len(sel) > 0:
                selected_name = _name(sel[0]).strip().lower()
        except Exception:
            pass

        if not selected_name:
            try:
                vp = combo.GetCurrentPattern(ValuePattern.Pattern)
                selected_name = (vp.Current.Value or '').strip().lower()
            except Exception:
                pass

        if not selected_name:
            try:
                sip = match.GetCurrentPattern(SelectionItemPattern.Pattern)
                if sip.Current.IsSelected:
                    selected_name = _name(match).strip().lower()
            except Exception:
                pass

        if not selected_name or (selected_name != self._source_name and selected_name != self._source_noext):
            log.append('[watcher] Copy-from selection verification failed (got {0!r}, '
                       'expected {1!r} or {2!r}) -> manual.'.format(
                           selected_name, self._source_name, self._source_noext))
            return False

        try:
            combo.GetCurrentPattern(ExpandCollapsePattern.Pattern).Collapse()
        except Exception:
            pass

        log.append('[watcher] Copy-from set and verified to {0!r}.'.format(_name(match)))
        return True

    def _cancel(self, dialog, log):
        if dialog is None:
            return
        try:
            btn = _by_name(dialog, 'Cancel')
            if btn is not None:
                _invoke(btn)
                if log is not None:
                    log.append('[watcher] dialog cancelled (no changes made).')
        except Exception:
            pass
