# -*- coding: utf-8 -*-
# Live Watcher, 1.0.0.0, 25.12.2026 -- ported tool, generated from its own source; see the panel README
# Author: Islam Abohadia

__title__  = 'Live\nWatcher'
__author__ = 'Islam Abohadia'
__doc__ = """Put new elements on the right workset automatically.
Click to switch. Green = on, red = off.
"""
__context__ = 'zero-doc'

import os
import sys
import traceback


def _add_lib_paths():
    """This script also runs while pyRevit builds the ribbon. Make sure the
    panel's lib and the extension's lib are importable there too."""
    folder = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(folder) and not folder.lower().endswith('.extension'):
        folder = os.path.dirname(folder)
        lib = os.path.join(folder, 'lib')
        if os.path.isdir(lib) and lib not in sys.path:
            sys.path.append(lib)


_add_lib_paths()

import bws_common as common


def _start_watcher(uiapp):
    _add_lib_paths()      # pyRevit's older loader resets sys.path before __selfinit__
    try:
        import bws_watch
        bws_watch.start(uiapp)
    except Exception:
        common.shared_set('RUNNING', False)
        common.shared_set('ERROR', traceback.format_exc())


def __selfinit__(script_cmp, ui_button_cmp, __rvt__):
    """Runs when pyRevit builds the ribbon (Revit start and pyRevit Reload):
    starts the watcher, then shows its state. No startup.py change needed.
    pyRevit may put the default icon back after this; the watcher fixes it
    again once Revit is idle."""
    _start_watcher(__rvt__)
    try:
        common.sync_live_icon()
    except Exception:
        pass
    return True


if __name__ == '__main__':
    from pyrevit import forms

    new_state = not common.is_live()
    common.set_live(new_state)
    # only this extension's button (another tab may hold a copy of it)
    common.sync_live_icon(new_state)

    if not common.watcher_running():
        error = common.watcher_error().strip().splitlines()
        reason = error[-1] if error else 'it has not started in this Revit session'
        forms.alert('The setting was saved ({}), but the watcher itself is not running:\n{}\n\n'
                    'Close and reopen Revit to start it. If it still fails, report it with Help > Report Bug.'
                    .format('Live' if new_state else 'Offline', reason))
