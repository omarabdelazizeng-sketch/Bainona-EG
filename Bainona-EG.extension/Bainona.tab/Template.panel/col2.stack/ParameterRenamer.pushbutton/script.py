# -*- coding: utf-8 -*-
import sys
import os

_lib = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..', '..', 'lib'))
if _lib not in sys.path:
    sys.path.insert(0, _lib)

from bec_rename_engine import CAT_SHARED_PARAMS, CAT_PROJECT_PARAMS
from bec_rename_ui import RenameToolWindow

doc = __revit__.ActiveUIDocument.Document  # noqa: F821

window = RenameToolWindow(
    doc=doc,
    categories=[CAT_SHARED_PARAMS, CAT_PROJECT_PARAMS],
    button_title="Parameter Renamer",
)
window.ShowDialog()
