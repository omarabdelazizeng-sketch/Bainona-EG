# -*- coding: utf-8 -*-
import sys
import os

_lib = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..', '..', 'lib'))
if _lib not in sys.path:
    sys.path.insert(0, _lib)

from bec_rename_engine import CAT_FAMILY_TYPES
from bec_rename_ui import RenameToolWindow

doc = __revit__.ActiveUIDocument.Document  # noqa: F821

window = RenameToolWindow(
    doc=doc,
    categories=[CAT_FAMILY_TYPES],
    button_title="Family Types",
)
window.ShowDialog()

if window.result_action == "run":
    from pyrevit import script
    from bec_rename_engine import execute_rename

    output = script.get_output()
    output.print_md("# Family Types — Results")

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
