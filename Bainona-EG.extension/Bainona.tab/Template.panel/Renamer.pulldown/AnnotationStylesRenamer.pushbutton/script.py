# -*- coding: utf-8 -*-
import sys
import os

_lib = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..', '..', 'lib'))
if _lib not in sys.path:
    sys.path.insert(0, _lib)

from bec_rename_engine import CAT_ANNO_STYLES
from bec_rename_ui import RenameToolWindow

doc = __revit__.ActiveUIDocument.Document  # noqa: F821

window = RenameToolWindow(
    doc=doc,
    categories=[CAT_ANNO_STYLES],
    button_title="Annotation Styles",
)
window.ShowDialog()

if window.result_action == "run":
    from pyrevit import script
    from bec_rename_engine import execute_rename

    output = script.get_output()
    output.print_md("# Annotation Styles — Results")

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
