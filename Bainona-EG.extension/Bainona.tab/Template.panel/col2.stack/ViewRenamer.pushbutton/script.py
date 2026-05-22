# -*- coding: utf-8 -*-
import sys
import os

_lib = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..', '..', 'lib'))
if _lib not in sys.path:
    sys.path.insert(0, _lib)

from bec_rename_engine import CAT_VIEW_TEMPLATES, CAT_SHEETS_VIEWS
from bec_rename_ui import RenameToolWindow

doc = __revit__.ActiveUIDocument.Document  # noqa: F821

window = RenameToolWindow(
    doc=doc,
    categories=[CAT_VIEW_TEMPLATES, CAT_SHEETS_VIEWS],
    button_title="View Renamer",
)
window.ShowDialog()
print("[BEC script] ShowDialog returned, result_action={0!r}, "
      "result_selected has {1} categories".format(
          window.result_action,
          len(window.result_selected) if window.result_selected else 0))

if window.result_action == "run":
    from pyrevit import script
    from bec_rename_engine import execute_rename

    output = script.get_output()
    output.print_md("# View Renamer — Results")

    errors = execute_rename(
        doc,
        window.result_selected,
        window.result_sp_config,
        lambda msg: output.print_md(msg),
    )

    if errors == 0:
        output.print_md("**Rename complete — 0 errors.**")
    else:
        output.print_md("**Rename completed with {0} error(s).**".format(errors))
