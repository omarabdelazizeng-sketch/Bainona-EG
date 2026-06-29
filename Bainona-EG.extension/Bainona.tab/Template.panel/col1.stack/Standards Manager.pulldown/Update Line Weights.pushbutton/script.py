# -*- coding: utf-8 -*-
# Update Line Weights -- batch-push one office Line Weights table to many files.
# Author: Omar Abdelaziz

__title__  = 'Update Line Weights'
__author__ = 'Omar Abdelaziz'

# Modeless window + ExternalEvent: the IronPython engine must stay alive after
# main() returns so the window's button callbacks keep working. Without this,
# clicking "Save & Next" after launch would fail with a dead-engine error.
__persistentengine__ = True

__doc__    = """Version = 1.0
Date    = 29.06.2026

Push one office-standard Line Weights table out to many project files using
Transfer Project Standards. The global Line Weights table has no Revit API
(CF-3772), so this drives the batch loop -- open / save-sync / close each file
and pop the Transfer dialog -- while you tick "Line Weights" + OK per file.
"""

# =============================================================================
# IMPORTS
# =============================================================================

import os
import re
import traceback

from Autodesk.Revit.DB import OpenOptions, ModelPathUtils
from Autodesk.Revit.UI import ExternalEvent, TaskDialog
from System.Windows.Interop import WindowInteropHelper

from pyrevit import script as pyscript

from oa_utils import pick_files
from lw_window import OA_LineWeightsWindow, TargetRow
from lw_handler import LineWeightsHandler

output = pyscript.get_output()
uiapp  = __revit__                       # noqa: F821  (UIApplication)
app    = __revit__.Application           # noqa: F821

_BACKUP_RE = re.compile(r'\.\d{4}\.rvt$', re.IGNORECASE)


# =============================================================================
# HELPERS
# =============================================================================

def _find_open_doc(path):
    """Return an already-open Document matching path, or None."""
    target = os.path.normcase(os.path.abspath(path))
    for d in app.Documents:
        try:
            if d.PathName and os.path.normcase(os.path.abspath(d.PathName)) == target:
                return d
        except Exception:
            pass
    return None


def _ensure_template_open(path):
    """Make sure the source template is open (background); return its Document."""
    existing = _find_open_doc(path)
    if existing is not None:
        return existing
    model_path = ModelPathUtils.ConvertUserVisiblePathToModelPath(path)
    return app.OpenDocumentFile(model_path, OpenOptions())


# =============================================================================
# MAIN
# =============================================================================

def main():

    # [1] Pick the source / office-standard .rvt
    src = pick_files('Select the OFFICE-STANDARD source file (the correct Line '
                     'Weights table)', 'Revit Project Files (*.rvt)|*.rvt')
    if not src:
        output.print_md('**[SKIP] Cancelled -- no source file.**')
        return
    template_path = src[0]

    # [2] Pick the target project files
    targets = pick_files('Select the TARGET project files to update',
                         'Revit Project Files (*.rvt)|*.rvt')
    if not targets:
        output.print_md('**[SKIP] Cancelled -- no target files.**')
        return

    # [3] Filter: drop the source itself and any *.0001.rvt backups, de-dupe
    src_norm = os.path.normcase(os.path.abspath(template_path))
    rows     = []
    seen     = set()
    idx      = 0
    for p in targets:
        norm = os.path.normcase(os.path.abspath(p))
        if norm == src_norm:
            continue
        if _BACKUP_RE.search(p):
            continue
        if norm in seen:
            continue
        seen.add(norm)
        idx += 1
        rows.append(TargetRow(idx, p))

    if not rows:
        TaskDialog.Show(__title__,
                        'No valid target files (after removing the source file '
                        'and backups).')
        return

    # [4] Ensure the source template is open for the whole batch (Transfer needs it)
    try:
        _ensure_template_open(template_path)
    except Exception as ex:
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        TaskDialog.Show(__title__,
                        'Could not open the source template:\n{0}'.format(str(ex)))
        return

    output.print_md('## Update Line Weights')
    output.print_md('- Source : `{0}`'.format(os.path.basename(template_path)))
    output.print_md('- Targets: **{0}** file(s)'.format(len(rows)))
    output.print_md('Use the window: click **Start / Save & Next**, transfer '
                    '**Line Weights** in the dialog, then **Save & Next** again.')

    # [5] Wire up the modeless window + external event (all Revit work happens
    #     in the handler, never in the window's WPF handlers).
    handler   = LineWeightsHandler(template_path, rows)
    ext_event = ExternalEvent.Create(handler)
    window    = OA_LineWeightsWindow(rows, template_path, handler, ext_event)
    handler.window = window

    # Root the modeless window to the Revit main window (z-order + lifetime).
    try:
        WindowInteropHelper(window).Owner = uiapp.MainWindowHandle
    except Exception:
        pass

    window.Show()


if __name__ == '__main__':
    from bainona.errors import run_tool
    run_tool(main, __title__)
