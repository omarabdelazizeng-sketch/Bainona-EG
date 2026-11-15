# -*- coding: utf-8 -*-
__title__ = 'Sheet Studio'
__author__ = 'Omar Abdelaziz'
__doc__ = """Version = 1.0.0.0
Read-only sheets, placeholders and revision membership in one workspace.

How-To:
Open Sheet Studio, search or combine the sidebar filters, and tick sheets.
Use Columns... to choose parameters; Refresh rereads the model and keeps your place.
Editing and exporting arrive in the next phase.

Last Updates:
- [15.11.2026] pending test -- P1a read-only workspace, filters and saved session.
- [15.11.2026] pending test -- fix: opens from the ribbon again (pyRevit imported before wpf).
"""
import os
import traceback

# Import pyRevit before ss_window (which imports wpf); see ss_window.py.
from pyrevit import script as _pyrevit_paths  # noqa: F401
import time

DEBUG = os.environ.get('BAINONA_SHEET_STUDIO_DEBUG', '').lower() in ('1', 'true')


def _diagnostic(message):
    # First output line proves exactly which installed copy is executing.
    from pyrevit import script as pyscript
    output = pyscript.get_output()
    output.print_md('Sheet Studio 1.0.0.0 | {0}'.format(os.path.abspath(__file__)))
    output.print_md(message)


def main():
    from bainona.sheet_data import collect_snapshot
    from bainona.sheet_studio_logic import load_json, normalise_state, preference_path
    from ss_window import OA_SheetStudioWindow
    from pyrevit import forms
    uidoc = __revit__.ActiveUIDocument  # noqa: F821
    if uidoc is None or uidoc.Document.IsFamilyDocument:
        forms.alert('Open a Revit project to browse its sheets.', title='Sheet Studio')
        return
    doc = uidoc.Document
    try:
        state = normalise_state(load_json(preference_path('state')))
    except EnvironmentError:
        state = normalise_state(None)
    stored = load_json(preference_path('columns'), {})
    picked = stored.get('selected', []) if isinstance(stored, dict) else []
    picked = picked if isinstance(picked, list) else []
    while True:
        # All API reads stay outside the modal window and its event handlers.
        snapshot = collect_snapshot(doc, picked, state['group_by'])
        if DEBUG:
            _diagnostic('Snapshot timings (ms): {0}'.format(snapshot['timings']))
        started = time.time()
        window = OA_SheetStudioWindow(snapshot, state, __revit__.MainWindowHandle)  # noqa: F821
        if DEBUG:
            _diagnostic('Window construction (excluding Show): {0:.1f} ms'.format((time.time()-started)*1000))
        window.ShowDialog()
        state = window.session_state  # detached JSON-only state, no DB elements
        action, payload = window.result_action, window.result_payload
        if action == 'refresh':
            picked = payload.get('selected_columns', window._selected_columns)
            # Dispatch seam for later phases: execute here, then reopen with state.
            if DEBUG:
                _diagnostic('Refresh: {0}'.format(payload))
            continue
        break


try:
    main()
except Exception:
    _diagnostic('Sheet Studio could not open or refresh.\n\n{0}'.format(traceback.format_exc()))
