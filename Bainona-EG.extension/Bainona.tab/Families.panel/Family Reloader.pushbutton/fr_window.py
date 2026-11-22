# -*- coding: utf-8 -*-
import os
import clr
clr.AddReference('PresentationFramework')
clr.AddReference('PresentationCore')

import wpf
from System.Windows import MessageBox, MessageBoxButton
from System.Collections.ObjectModel import ObservableCollection
from Microsoft.Win32 import OpenFileDialog

from bainona.wpf import OABaseWindow

PATH_XAML = os.path.join(os.path.dirname(__file__), 'ui.xaml')


class FileItem(object):
    """Wrapper to hold full path but display nicely in ListBox."""
    def __init__(self, full_path):
        self.Path = full_path
        self.Name = os.path.basename(full_path)


class ProjectItem(object):
    """Unified wrapper for both file-based and already-open Revit projects."""
    def __init__(self, full_path=None, doc=None):
        if doc:
            self.doc     = doc
            self.Path    = doc.PathName if doc.PathName else ''
            self.Name    = '[Open]  ' + (os.path.basename(doc.PathName) if doc.PathName else doc.Title)
            self.is_open = True
        else:
            self.doc     = None
            self.Path    = full_path
            self.Name    = os.path.basename(full_path)
            self.is_open = False


class OA_FamilyReloaderWindow(OABaseWindow):
    def __init__(self, open_revit_docs=None):
        wpf.LoadComponent(self, PATH_XAML)
        super(OA_FamilyReloaderWindow, self).__init__()   # injects OAStyles

        self.result_params    = None
        self.result_action    = None
        self._open_revit_docs = open_revit_docs or []

        self.rfa_collection = ObservableCollection[FileItem]()
        self.prj_collection = ObservableCollection[ProjectItem]()

        self.UI_list_rfa.ItemsSource = self.rfa_collection
        self.UI_list_prj.ItemsSource = self.prj_collection

    def _update_status(self):
        rfa_count = self.rfa_collection.Count
        prj_count = self.prj_collection.Count
        if rfa_count > 0 and prj_count > 0:
            self.UI_status_label.Text = "Ready to reload {0} {1} into {2} {3}.".format(
                rfa_count, 'family' if rfa_count == 1 else 'families',
                prj_count, 'project' if prj_count == 1 else 'projects',
            )
        else:
            self.UI_status_label.Text = "Waiting for files..."

    # =========================================================================
    # FILE LOADERS
    # =========================================================================
    def UIe_btn_add_rfa(self, sender, e):
        dlg = OpenFileDialog()
        dlg.Title = 'Select Family Files (RFA)'
        dlg.Filter = 'Revit Family Files (*.rfa)|*.rfa'
        dlg.Multiselect = True

        if dlg.ShowDialog():
            for filename in dlg.FileNames:
                if not any(item.Path == filename for item in self.rfa_collection):
                    self.rfa_collection.Add(FileItem(filename))
            self._update_status()

    def UIe_btn_clear_rfa(self, sender, e):
        self.rfa_collection.Clear()
        self._update_status()

    def UIe_btn_add_rvt(self, sender, e):
        dlg = OpenFileDialog()
        dlg.Title = 'Select Project Files (RVT)'
        dlg.Filter = 'Revit Project Files (*.rvt)|*.rvt'
        dlg.Multiselect = True

        if dlg.ShowDialog():
            for filename in dlg.FileNames:
                if not any(item.Path == filename for item in self.prj_collection):
                    self.prj_collection.Add(ProjectItem(full_path=filename))
            self._update_status()

    def UIe_btn_add_open_docs(self, sender, e):
        for doc in self._open_revit_docs:
            if not any(item.is_open and item.doc == doc for item in self.prj_collection):
                self.prj_collection.Add(ProjectItem(doc=doc))
        self._update_status()

    def UIe_btn_clear_prj(self, sender, e):
        self.prj_collection.Clear()
        self._update_status()

    # =========================================================================
    # EXECUTION
    # =========================================================================
    def UIe_btn_reload(self, sender, e):
        if self.rfa_collection.Count == 0:
            MessageBox.Show("Please add at least one Family file (.rfa).", "BEC", MessageBoxButton.OK)
            return

        if self.prj_collection.Count == 0:
            MessageBox.Show("Please add at least one project (.rvt file or open project).", "BEC", MessageBoxButton.OK)
            return

        self.result_action = 'reload'
        self.result_params = {
            'rfa_paths': [item.Path for item in self.rfa_collection],
            'rvt_paths': [item.Path for item in self.prj_collection if not item.is_open],
            'open_docs': [item.doc  for item in self.prj_collection if item.is_open],
        }
        self.Close()

    def UIe_btn_library(self, sender, e):
        self.result_action = 'open_library'
        self.result_params = None
        self.Close()

    # =========================================================================
    # WINDOW CONTROLS
    # =========================================================================
    def UIe_btn_cancel(self, sender, e):
        self.result_action = None
        self.result_params = None
        self.Close()

    # UIe_header_drag, UIe_header_btn_close, UIe_header_btn_minimize,
    # and UIe_header_btn_maximize are inherited from OABaseWindow.
