# -*- coding: utf-8 -*-
import os
import clr
clr.AddReference('PresentationFramework')
clr.AddReference('PresentationCore')

import wpf
from System import Uri, UriKind
from System.Windows import Window, WindowState, MessageBox, MessageBoxButton, ResourceDictionary
from System.Windows.Input import MouseButtonState
from System.Collections.ObjectModel import ObservableCollection
from Microsoft.Win32 import OpenFileDialog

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


class OA_FamilyReloaderWindow(Window):
    def __init__(self, open_revit_docs=None):
        wpf.LoadComponent(self, PATH_XAML)

        # Load shared styles programmatically to bypass pyRevit relative path parsing issues
        style_path = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..', 'lib', 'OAStyles.xaml'))
        if os.path.exists(style_path):
            res_dict = ResourceDictionary()
            res_dict.Source = Uri(style_path, UriKind.Absolute)
            self.Resources.MergedDictionaries.Add(res_dict)

        self.result_params    = None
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
            MessageBox.Show("Please add at least one Family file (.rfa).", "OA-Tools", MessageBoxButton.OK)
            return

        if self.prj_collection.Count == 0:
            MessageBox.Show("Please add at least one project (.rvt file or open project).", "OA-Tools", MessageBoxButton.OK)
            return

        self.result_params = {
            'rfa_paths': [item.Path for item in self.rfa_collection],
            'rvt_paths': [item.Path for item in self.prj_collection if not item.is_open],
            'open_docs': [item.doc  for item in self.prj_collection if item.is_open],
        }
        self.Close()

    # =========================================================================
    # WINDOW CONTROLS
    # =========================================================================
    def UIe_btn_cancel(self, sender, e):
        self.Close()

    def UIe_header_drag(self, sender, e):
        if e.LeftButton == MouseButtonState.Pressed:
            self.DragMove()

    def UIe_header_btn_minimize(self, sender, e):
        self.WindowState = WindowState.Minimized

    def UIe_header_btn_maximize(self, sender, e):
        if self.WindowState == WindowState.Maximized:
            self.WindowState = WindowState.Normal
            self.UI_btn_maximize.Content = u'□'
        else:
            self.WindowState = WindowState.Maximized
            self.UI_btn_maximize.Content = u'❐'

    def UIe_header_btn_close(self, sender, e):
        self.Close()
