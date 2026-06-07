# -*- coding: utf-8 -*-
import sys
import os

_lib = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..', '..', 'lib'))
if _lib not in sys.path:
    sys.path.insert(0, _lib)

from bec_rename_engine import (
    CAT_SHARED_PARAMS, CAT_PROJECT_PARAMS,
    CAT_FAMILIES, CAT_FAMILY_TYPES, CAT_ROOM_NAMES, CAT_WORKSETS,
)
from bec_rename_ui import RenameToolWindow

doc = __revit__.ActiveUIDocument.Document  # noqa: F821

window = RenameToolWindow(
    doc=doc,
    categories=[
        CAT_SHARED_PARAMS, CAT_PROJECT_PARAMS,
        CAT_FAMILIES, CAT_FAMILY_TYPES, CAT_ROOM_NAMES, CAT_WORKSETS,
    ],
    button_title="Model & Parameter Renamer",
)
window.ShowDialog()

if window.result_action == "run":
    from pyrevit import script
    from bec_rename_engine import execute_rename

    output = script.get_output()
    output.print_md("# Model & Parameter Renamer — Results")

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
