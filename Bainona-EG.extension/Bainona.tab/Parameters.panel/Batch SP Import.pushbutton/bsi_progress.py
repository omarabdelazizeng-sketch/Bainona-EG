# -*- coding: utf-8 -*-
# Batch SP Import -- progress window (modeless during import run).
# Author: Omar Abdelaziz

import os
import clr
clr.AddReference('PresentationFramework')
clr.AddReference('PresentationCore')
clr.AddReference('WindowsBase')

import wpf
from System import Uri, UriKind, Action
from System.Windows import Window, ResourceDictionary
from System.Windows.Input import MouseButtonState
from System.Windows.Threading import DispatcherPriority

PATH_XAML = os.path.join(os.path.dirname(__file__), 'bsi_progress.xaml')


class OA_BSIProgressWindow(Window):
    """Modeless progress dialog shown while script.py iterates over .rvt files.

    Usage:
        prog = OA_BSIProgressWindow(n_files=3, n_params=12)
        prog.Show()
        prog.set_file(0, 'Tower-A.rvt'); prog.pump()
        prog.set_param(0, 'My_Param');   prog.pump()
        ...
        if prog.is_cancelled: break
        prog.close_window()
    """

    def __init__(self, n_files, n_params):
        wpf.LoadComponent(self, PATH_XAML)

        style_path = os.path.abspath(os.path.join(
            os.path.dirname(__file__), '..', '..', '..', 'lib', 'OAStyles.xaml'))
        if os.path.exists(style_path):
            res_dict = ResourceDictionary()
            res_dict.Source = Uri(style_path, UriKind.Absolute)
            self.Resources.MergedDictionaries.Add(res_dict)

        self.is_cancelled = False
        self._n_files     = max(1, int(n_files))
        self._n_params    = max(1, int(n_params))

        self.UI_pb_files.Maximum     = self._n_files
        self.UI_pb_params.Maximum    = self._n_params
        self.UI_lbl_file_count.Text  = 'File 0 / {0}'.format(self._n_files)
        self.UI_status.Text          = 'Starting...'

    # ----- public API ------------------------------------------------------

    def set_file(self, idx, name):
        """idx is 0-based; we display 1-based."""
        self.UI_lbl_file.Text       = name
        self.UI_pb_files.Value      = idx + 1
        self.UI_lbl_file_count.Text = 'File {0} / {1}'.format(idx + 1, self._n_files)
        self.UI_pb_params.Value     = 0
        self.UI_lbl_param.Text      = ''
        self.UI_status.Text         = 'Opening...'

    def set_param(self, idx, name):
        self.UI_pb_params.Value = idx + 1
        self.UI_lbl_param.Text  = name
        self.UI_status.Text     = 'Importing parameters...'

    def set_status(self, text):
        self.UI_status.Text = text

    def pump(self):
        """Force the UI to repaint between Revit operations. IronPython 2.7-
        safe equivalent of DoEvents -- runs all queued dispatcher work at
        Background priority and returns."""
        try:
            frame_action = Action(lambda: None)
            self.Dispatcher.Invoke(DispatcherPriority.Background, frame_action)
        except Exception:
            pass

    def close_window(self):
        try:
            self.Close()
        except Exception:
            pass

    # ----- handlers --------------------------------------------------------

    def UIe_btn_cancel(self, sender, e):
        self.is_cancelled = True
        self.UI_status.Text       = 'Cancelling after current file...'
        self.UI_btn_cancel.IsEnabled = False

    def UIe_header_drag(self, sender, e):
        if e.LeftButton == MouseButtonState.Pressed:
            self.DragMove()
