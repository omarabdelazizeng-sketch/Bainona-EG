# -*- coding: utf-8 -*-
__title__ = 'Sheet Studio'
__author__ = 'Omar Abdelaziz'
__doc__ = """Version = 1.0.0.0
Stage and safely apply sheet numbers, names, parameters and title block edits.

How-To:
Open Sheet Studio, search or combine the sidebar filters, and tick sheets.
Use Columns... to choose parameters; Refresh rereads the model and keeps your place.
Use Modify Names for bulk changes; Apply commits staged cells to the model.
Delete and Duplicate work on ticked sheets after edits are applied or cleared.

Last Updates:
- [15.11.2026] pending test -- P1b editing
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
    from bainona.sheet_data import collect_snapshot, load_parameter_values
    from bainona.ids import make_id
    from bainona.sheet_studio_logic import load_json, normalise_state, preference_path, string_types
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
    picked = [key for key in picked if isinstance(key, string_types)]
    last_report, pending_edits = None, []
    while True:
        # Staged-only hidden columns must remain loaded across a modal reopen.
        pending_keys = [edit['key'] for edit in pending_edits if ':' in edit['key']]
        snapshot = collect_snapshot(doc, list(set(picked + pending_keys)), state['group_by'])
        valid_keys = set(spec['key'] for spec in snapshot['parameters'])
        picked = [key for key in picked if key in valid_keys]
        snapshot['selected_columns'] = picked
        sheet_ids = [row['id'] for row in snapshot['rows']]

        def parameter_loader(keys):
            # Reads are legal inside ShowDialog; the closure returns detached
            # plain values and never opens any transaction or changes the model.
            return load_parameter_values(doc, sheet_ids, keys)

        if DEBUG:
            _diagnostic('Snapshot timings (ms): {0}'.format(snapshot['timings']))
        started = time.time()
        window = OA_SheetStudioWindow(snapshot, state, __revit__.MainWindowHandle,  # noqa: F821
                                      parameter_loader=parameter_loader,
                                      last_report=last_report, pending_edits=pending_edits)
        if DEBUG:
            _diagnostic('Window construction (excluding Show): {0:.1f} ms'.format((time.time()-started)*1000))
        window.ShowDialog()
        state = window.session_state  # detached JSON-only state, no DB elements
        action, payload = window.result_action, window.result_payload
        picked = list(window._selected_columns)
        pending_edits = list(window.pending_edits)
        if action == 'refresh':
            picked = payload.get('selected_columns', window._selected_columns)
            # Dispatch seam for later phases: execute here, then reopen with state.
            if DEBUG:
                _diagnostic('Refresh: {0}'.format(payload))
            continue
        if action == 'apply':
            from ss_actions import apply_edits
            submitted = payload.get('edits', pending_edits)
            last_report = apply_edits(doc, submitted)
            applied = set((item['id'], item['key']) for item in last_report['applied_edits'])
            pending_edits = [edit for edit in submitted if (edit['id'], edit['key']) not in applied]
        elif action in ('delete', 'duplicate'):
            # Defense in depth: no model action may bypass the window's guard.
            if pending_edits:
                last_report = {'summary': 'Apply or clear edits first', 'details': [], 'unresolved': False}
                continue
            if action == 'delete':
                from ss_actions import delete_sheets
                last_report = delete_sheets(uidoc, payload.get('ids', []), payload.get('delete_view_ids', []))
            else:
                from ss_actions import duplicate_sheets
                last_report = duplicate_sheets(doc, payload.get('ids', []), payload.get('options', {}))
                for sid in last_report['new_ids']:
                    sheet = doc.GetElement(make_id(sid))
                    if sheet is not None:
                        state['ticks'][str(sid)] = sheet.UniqueId
        else:
            break
        if last_report.get('unresolved'):
            # Do not reopen WPF or start a new query/transaction while Revit is
            # still processing a Pending transaction. No success/rollback claim.
            _diagnostic(last_report['summary'] + '\n\n' + '\n'.join(last_report['details']))
            break


try:
    main()
except Exception:
    _diagnostic('Sheet Studio could not open or refresh.\n\n{0}'.format(traceback.format_exc()))
