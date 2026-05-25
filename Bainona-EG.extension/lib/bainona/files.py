# -*- coding: utf-8 -*-
# bainona/files.py  --  File-picker and I/O utilities.
# Moved from oa_utils.py. Import from here in new tools.

import clr
clr.AddReference('System.Windows.Forms')
from System.Windows.Forms import OpenFileDialog, DialogResult


def pick_files(title, file_filter):
    """
    Opens a standard Windows multi-select file picker.
    Returns a list of selected file paths, or an empty list if cancelled.

    Example::

        paths = pick_files('Select Families', 'Revit Family Files (*.rfa)|*.rfa')
    """
    dlg             = OpenFileDialog()
    dlg.Title       = title
    dlg.Filter      = file_filter
    dlg.Multiselect = True
    if dlg.ShowDialog() == DialogResult.OK:
        return list(dlg.FileNames)
    return []
