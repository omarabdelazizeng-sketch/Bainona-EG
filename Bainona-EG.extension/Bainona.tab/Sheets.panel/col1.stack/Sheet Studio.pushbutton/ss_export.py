# -*- coding: utf-8 -*-
"""Export presentation only. Dispatch detached jobs; never export from WPF."""
import copy
from bainona.grid_ticks import enable_range_tick
import json
import os
import re
import time

from System import Action, Object
from System.Collections.ObjectModel import ObservableCollection
from System.Windows import Thickness, Visibility
from System.Windows.Controls import (Button, TextBlock, StackPanel, Orientation,
                                    ContextMenu, MenuItem, DataGridEditAction,
                                    DataGridCellInfo, DataGridEditingUnit, DataGridRow,
                                    CheckBox, DockPanel, Dock, ComboBox)
from System.Windows.Threading import DispatcherPriority
from System.Windows.Media.Animation import DoubleAnimation
from System import TimeSpan
from System.Windows.Forms import FolderBrowserDialog, DialogResult

from bainona.export_queue import (build_export_rows, select_export_sources,
                                  group_pdf_rows, queue_to_jobs, reconcile_file_selection,
                                  export_scope, DEFAULT_TEMPLATE, VIEW_TEMPLATE,
                                  group_schedules_rows, is_format_supported)
from bainona.export_profiles import (load_last_profile, load_profile, list_profiles,
                                     save_profile, delete_profile, set_last_profile, normalize_profile,
                                     profile_is_dirty, profile_caption, save_as_name, OFFICE_DEFAULT,
                                     DEFAULT_FOLDER_BY_FORMAT)
from bainona.issue_register import issue_folder_name, pending_state
from bainona.folder_tree import FolderTreeProfile, get_folders_to_create, creation_paths
from bainona.name_tokens import build_token_values, TOKEN_PATTERN
from bainona.sheet_studio_logic import natural_sort_key, counted, range_ticks
from System.Windows.Input import Keyboard, ModifierKeys
from System.Windows.Threading import DispatcherTimer

# Bump when the file-naming rules change, so saved export results that were
# named by the old rules no longer overwrite the preview.
NAMING_VERSION = 3
ALL_FORMATS = ('pdf', 'dwg', 'dgn', 'dwf', 'image', 'nwc', 'ifc', 'schedules')


class ExportRow(object):
    # Short chip labels that fit the Format column.
    _FORMAT_CHIPS = {'image': 'IMG', 'schedules': 'XLSX'}

    def __init__(self, data, selected=True):
        self.data = data
        self.Key = data['key']
        self.IsSelected = selected
        self.Number = data.get('number', '')
        self.Name = data.get('name', '')
        self.Format = self._FORMAT_CHIPS.get(data['format'], data['format'].upper())
        self.FileName = data.get('filename', data['stem'] + '.' + data['format'])
        self.Folder = data.get('folder', '') or '(root)'
        self.Paper = data.get('paper', data.get('size', 'Auto'))
        self.Orientation = data.get('orientation', 'Auto')
        self.Status = data['status']
        self.Problem = data.get('problem', '')
        self.HasProblem = bool(self.Problem)
        self.Companions = ''


class ExportMixin(object):
    ALL_FORMATS = ('pdf', 'dwg', 'dgn', 'dwf', 'image', 'nwc', 'ifc', 'schedules')

    def _init_export(self, view_loader):
        self._view_loader = view_loader
        self._export_views = None
        self._export_rebuilding = False
        self._export_editing = False
        self._export_rows = []
        self._export_last_tick = None
        self._export_view_last_tick = None
        self.UI_export_grid.ItemsSource = ObservableCollection[Object]()
        enable_range_tick(self.UI_export_grid, lambda row: row.IsSelected,
                          self._set_export_file_ticks)
        self._export_sources = []
        self._export_previous_rows = {}
        state = self.session_state.setdefault('export', {})
        self._export_source_kind = state.get('source', 'sheets')
        self._export_file_selection = state.get('file_selection', False)
        self._export_file_ticks = dict(state.get('file_ticks', {}))
        self._export_view_filters = copy.deepcopy(state.get('view_filters', {}))
        for key in ('sets', 'view_type', 'placement'):
            self._export_view_filters.setdefault(key, [])
        self._export_view_search = state.get('view_search', '')
        self._export_overrides = state.setdefault('overrides', {})
        self._export_unchecked = set(state.get('unchecked', []))
        self._view_ticks = set(state.get('view_ticks', []))
        self._export_results = self.session_state.setdefault('export_results', {})
        name, profile, message = load_last_profile()
        self._export_profile_name = state.get('profile', name)
        self._export_saved_profile, saved_message = load_profile(self._export_profile_name)
        message = message or saved_message
        profile = copy.deepcopy(self._export_saved_profile)
        if state.get('settings') and not message and not state.get('message'):
            profile, state_message = normalize_profile(state['settings'])
            message = state_message or message
        self._set_export_settings(profile)
        self.UI_export_sidebar_search.Text = self.UI_sheets_search.Text
        self.UI_export_group_by.ItemsSource = [label for key, label in self._group_options]
        self.UI_export_group_by.SelectedIndex = self.UI_group_by.SelectedIndex
        self.UI_source_sheets_label.Text = 'Sheets ({0})'.format(len(self._sheets))
        self.UI_source_views_label.Text = 'Views (load)'
        self.UI_source_views.IsChecked = state.get('source') == 'views'
        self.UI_source_sheets.IsChecked = not self.UI_source_views.IsChecked
        self._refresh_profile_names()
        self.UI_export_message.Text = state.get('message', '') or message
        self._export_profile_message = self.UI_export_message.Text
        self._render_token_chips()
        self._check_issue_pending()

    def _set_export_settings(self, settings):
        self._export_setting = copy.deepcopy(settings)
        self._name_templates = copy.deepcopy(settings.get('name_templates', {
            'sheets': settings.get('name_template', DEFAULT_TEMPLATE), 'views': VIEW_TEMPLATE}))
        self._export_rebuilding = True
        ALL_FORMATS = ('pdf', 'dwg', 'dgn', 'dwf', 'image', 'nwc', 'ifc', 'schedules')
        for fmt in ALL_FORMATS:
            box = getattr(self, 'UI_format_' + fmt, None)
            if box is not None:
                box.IsChecked = fmt in settings.get('formats', ['pdf'])
        nwc_box = getattr(self, 'UI_format_nwc', None)
        if nwc_box is not None and not self._snapshot.get('nwc_available', False):
            nwc_box.IsEnabled = False
            nwc_box.IsChecked = False
            nwc_box.ToolTip = "Navisworks exporter is not available in this Revit session"
        pdf = settings.get('pdf_options', {})
        dwg = settings.get('dwg_options', {})
        dgn = settings.get('dgn_options', {})
        dwf = settings.get('dwf_options', {})
        image = settings.get('image_options', {})
        nwc = settings.get('nwc_options', {})
        ifc = settings.get('ifc_options', {})
        sched = settings.get('schedules_options', {})
        issue = settings.get('issue_options', {})
        mode = pdf.get('mode', 'per_sheet')
        for key in ('per_sheet', 'combined', 'grouped'):
            getattr(self, 'UI_pdf_' + key).IsChecked = mode == key
        self._pdf_group_choices = [('current_revision', 'Current Revision'), ('title_block', 'Title Block')]
        self._pdf_group_choices += [(p['key'], p['label']) for p in self._specs]
        self.UI_pdf_group.ItemsSource = [label for key, label in self._pdf_group_choices]
        keys = [key for key, label in self._pdf_group_choices]
        group = pdf.get('group_parameter', '')
        if group and group not in keys:
            self._pdf_group_choices.append((group, group + ' (not in this model)'))
            keys.append(group)
            self.UI_pdf_group.ItemsSource = [label for key, label in self._pdf_group_choices]
        self.UI_pdf_group.SelectedIndex = keys.index(group) if group in keys else 0
        self.UI_pdf_colour.ItemsSource = ['Color', 'Grayscale', 'Black & White']
        self.UI_pdf_colour.SelectedIndex = ['Color', 'Grayscale', 'Blackline'].index(pdf.get('color_depth', 'Color'))
        self.UI_pdf_processing.ItemsSource = ['Vector', 'Raster']
        self.UI_pdf_processing.SelectedIndex = ['Vector', 'Raster'].index(pdf.get('processing', 'Vector'))
        self.UI_pdf_quality.ItemsSource = ['High (300 DPI)', 'Presentation (600)', 'Medium (150 DPI)', 'Low (72 DPI)']
        self.UI_pdf_quality.SelectedIndex = ['High', 'Presentation', 'Medium', 'Low'].index(pdf.get('raster_quality', 'High'))
        for key in ('hide_crop_boundaries', 'hide_scope_boxes', 'hide_reference_plane', 'hide_unreferenced_view_tags'):
            getattr(self, 'UI_' + key).IsChecked = pdf.get(key, True)
        setups = list(self._snapshot.get('dwg_setups', ['<Revit default>']))
        setup = dwg.get('dwg_setup_name', '')
        if setup and setup not in setups:
            setups.append(setup)
        self.UI_dwg_setup.ItemsSource = setups
        self.UI_dwg_setup.SelectedIndex = setups.index(setup) if setup in setups else 0
        self.UI_dwg_xrefs.IsChecked = dwg.get('export_xrefs', True)
        try:
            from bainona.autocad_post import find_autocad
            if not hasattr(self, '_autocad_installations'):
                self._autocad_installations = find_autocad()
            acad_list = self._autocad_installations
        except Exception:
            acad_list = []

        if getattr(self, 'UI_dwg_clean_viewport_frames', None) is not None:
            if not acad_list:
                self.UI_dwg_clean_viewport_frames.IsEnabled = False
                self.UI_dwg_clean_viewport_frames.IsChecked = False
                self.UI_dwg_clean_viewport_frames.ToolTip = (
                    "Full AutoCAD (accoreconsole.exe) was not found in registry "
                    "(HKLM\\SOFTWARE\\Autodesk\\AutoCAD\\R*\\ACAD-*)")
            else:
                self.UI_dwg_clean_viewport_frames.IsEnabled = True
                self.UI_dwg_clean_viewport_frames.IsChecked = bool(dwg.get('clean_viewport_frames', False))
                self.UI_dwg_clean_viewport_frames.ToolTip = (
                    "Move paper-space viewports to non-plot layer G-ANNO-NPLT via "
                    "{0} ({1})".format(acad_list[0]['product'], acad_list[0]['path']))

        if getattr(self, 'UI_dwg_clean_outside_titleblock', None) is not None:
            if not acad_list:
                self.UI_dwg_clean_outside_titleblock.IsEnabled = False
                self.UI_dwg_clean_outside_titleblock.IsChecked = False
                self.UI_dwg_clean_outside_titleblock.ToolTip = (
                    "Full AutoCAD (accoreconsole.exe) was not found in registry "
                    "(HKLM\\SOFTWARE\\Autodesk\\AutoCAD\\R*\\ACAD-*)")
            else:
                self.UI_dwg_clean_outside_titleblock.IsEnabled = True
                self.UI_dwg_clean_outside_titleblock.IsChecked = bool(dwg.get('clean_outside_titleblock', False))
                self.UI_dwg_clean_outside_titleblock.ToolTip = (
                    "Delete paper-space entities wholly outside the sheet title block via "
                    "{0} ({1})".format(acad_list[0]['product'], acad_list[0]['path']))
        if getattr(self, 'UI_dgn_setup', None) is not None:
            dgn_setups = list(self._snapshot.get('dgn_setups', ['<Revit default>']))
            dgn_setup = dgn.get('dgn_setup_name', '')
            if dgn_setup and dgn_setup not in dgn_setups:
                dgn_setups.append(dgn_setup)
            self.UI_dgn_setup.ItemsSource = dgn_setups
            self.UI_dgn_setup.SelectedIndex = dgn_setups.index(dgn_setup) if dgn_setup in dgn_setups else 0
        if getattr(self, 'UI_dgn_xrefs', None) is not None:
            self.UI_dgn_xrefs.IsChecked = dgn.get('export_xrefs', True)
        if getattr(self, 'UI_dwf_quality', None) is not None:
            self.UI_dwf_quality.ItemsSource = ['Low', 'Medium', 'High']
            dwf_q = dwf.get('dwf_image_quality', dwf.get('image_quality', 'High'))
            self.UI_dwf_quality.SelectedIndex = ['Low', 'Medium', 'High'].index(dwf_q) if dwf_q in ('Low', 'Medium', 'High') else 2
        if getattr(self, 'UI_image_format', None) is not None:
            self.UI_image_format.ItemsSource = ['PNG', 'JPEG', 'TIFF']
            img_f = image.get('image_type', image.get('file_type', 'PNG')).upper()
            self.UI_image_format.SelectedIndex = ['PNG', 'JPEG', 'TIFF'].index(img_f) if img_f in ('PNG', 'JPEG', 'TIFF') else 0
        if getattr(self, 'UI_image_resolution', None) is not None:
            self.UI_image_resolution.ItemsSource = ['150 DPI', '300 DPI', '600 DPI']
            img_r = str(image.get('image_resolution', image.get('resolution', 'DPI_300')))
            if '150' in img_r:
                idx = 0
            elif '600' in img_r:
                idx = 2
            else:
                idx = 1
            self.UI_image_resolution.SelectedIndex = idx
        if getattr(self, 'UI_nwc_links', None) is not None:
            self.UI_nwc_links.IsChecked = nwc.get('export_links', True)
        if getattr(self, 'UI_nwc_coordinates', None) is not None:
            self.UI_nwc_coordinates.ItemsSource = ['Shared', 'Internal']
            nwc_c = nwc.get('coordinates', 'Shared')
            self.UI_nwc_coordinates.SelectedIndex = 1 if str(nwc_c).lower() == 'internal' else 0
        if getattr(self, 'UI_ifc_version', None) is not None:
            self.UI_ifc_version.ItemsSource = ['IFC4', 'IFC2x3 CV2']
            ifc_v = ifc.get('ifc_version', ifc.get('version', 'IFC4'))
            self.UI_ifc_version.SelectedIndex = ['IFC4', 'IFC2x3 CV2'].index(ifc_v) if ifc_v in ('IFC4', 'IFC2x3 CV2') else 0
        if getattr(self, 'UI_ifc_base_quantities', None) is not None:
            self.UI_ifc_base_quantities.IsChecked = ifc.get('export_base_quantities', False)
        try:
            from bainona.ids_check import find_runtime
            if not hasattr(self, '_ids_runtime'):
                self._ids_runtime = find_runtime()
            ids_runtime = self._ids_runtime
        except Exception:
            ids_runtime = None
        if getattr(self, 'UI_ifc_ids_check', None) is not None:
            if not ids_runtime:
                self.UI_ifc_ids_check.IsEnabled = False
                self.UI_ifc_ids_check.IsChecked = False
                self.UI_ifc_ids_check.ToolTip = "IDS checker runtime not installed (%LOCALAPPDATA%\\Bainona\\ifc-runtime\\venv\\Scripts\\python.exe)"
                if getattr(self, 'UI_ifc_ids_path', None) is not None:
                    self.UI_ifc_ids_path.IsEnabled = False
                    self.UI_ifc_ids_path.Text = ifc.get('ids_path', '')
                if getattr(self, 'UI_ifc_ids_browse', None) is not None:
                    self.UI_ifc_ids_browse.IsEnabled = False
                if getattr(self, 'UI_ifc_ids_runtime_note', None) is not None:
                    self.UI_ifc_ids_runtime_note.Text = "IDS checker not installed"
                    try:
                        from System.Windows import Visibility
                        self.UI_ifc_ids_runtime_note.Visibility = Visibility.Visible
                    except Exception:
                        pass
            else:
                self.UI_ifc_ids_check.IsEnabled = True
                self.UI_ifc_ids_check.IsChecked = bool(ifc.get('ids_check', False))
                self.UI_ifc_ids_check.ToolTip = "Check IFC against IDS specifications using IfcOpenShell {0} and ifctester {1}".format(
                    ids_runtime.get('ifcopenshell_version', ''), ids_runtime.get('ifctester_version', '')
                )
                if getattr(self, 'UI_ifc_ids_path', None) is not None:
                    self.UI_ifc_ids_path.IsEnabled = True
                    self.UI_ifc_ids_path.Text = ifc.get('ids_path', '')
                if getattr(self, 'UI_ifc_ids_browse', None) is not None:
                    self.UI_ifc_ids_browse.IsEnabled = True
                if getattr(self, 'UI_ifc_ids_runtime_note', None) is not None:
                    try:
                        from System.Windows import Visibility
                        self.UI_ifc_ids_runtime_note.Visibility = Visibility.Collapsed
                    except Exception:
                        pass
        if getattr(self, 'UI_export_placed_schedules', None) is not None:
            self.UI_export_placed_schedules.IsChecked = sched.get('placed_schedules', sched.get('placed_on_sheets', True))
        if getattr(self, 'UI_issue_record', None) is not None:
            self.UI_issue_record.IsChecked = issue.get('record', False)
        if getattr(self, 'UI_issue_purpose', None) is not None:
            purposes = ['Tender', 'Construction', 'Information', 'Coordination', 'For approval']
            self.UI_issue_purpose.ItemsSource = purposes
            self.UI_issue_purpose.Text = issue.get('purpose', 'Tender')
        if getattr(self, 'UI_issue_issued_to', None) is not None:
            self.UI_issue_issued_to.Text = issue.get('issued_to', '')
        self.UI_name_template.Text = self._name_templates[self._export_source_kind]
        self.UI_name_separator.ItemsSource = [' - ', '_', '.', ' ', '']
        self.UI_name_separator.SelectedItem = settings.get('separator', ' - ')
        self._export_separator = settings.get('separator', ' - ')
        self.UI_output_folder.Text = settings.get('root', '')
        self.UI_subfolder.IsChecked = settings.get('subfolder_per_format', True)
        self.UI_report_csv.IsChecked = settings.get('report_csv', True)
        self.UI_open_folder.IsChecked = settings.get('open_folder', False)
        self.UI_existing_policy.ItemsSource = ['Overwrite', 'Skip existing', 'Add (2) suffix']
        policies = ['overwrite', 'skip', 'suffix']
        self.UI_existing_policy.SelectedIndex = policies.index(settings.get('existing_policy', 'overwrite'))
        if getattr(self, 'UI_issue_folder_preview', None) is not None:
            self._update_issue_preview()
        if getattr(self, 'UI_issue_pending_box', None) is not None:
            self._check_issue_pending()
        self._update_ids_result_ui()
        self._export_rebuilding = False

    def _get_export_settings(self):
        self._name_templates[self._export_source_kind] = self.UI_name_template.Text
        pdf = {'mode': 'combined' if self.UI_pdf_combined.IsChecked else 'grouped' if self.UI_pdf_grouped.IsChecked else 'per_sheet',
               'group_parameter': self._pdf_group_choices[max(0, self.UI_pdf_group.SelectedIndex)][0],
               'color_depth': ['Color', 'Grayscale', 'Blackline'][max(0, self.UI_pdf_colour.SelectedIndex)],
               'processing': ['Vector', 'Raster'][max(0, self.UI_pdf_processing.SelectedIndex)],
               'raster_quality': ['High', 'Presentation', 'Medium', 'Low'][max(0, self.UI_pdf_quality.SelectedIndex)]}
        for key in ('hide_crop_boundaries', 'hide_scope_boxes', 'hide_reference_plane', 'hide_unreferenced_view_tags'):
            pdf[key] = bool(getattr(self, 'UI_' + key).IsChecked)
        setup = unicode(self.UI_dwg_setup.SelectedItem or '')
        clean_vps = bool(self.UI_dwg_clean_viewport_frames.IsChecked) if getattr(self, 'UI_dwg_clean_viewport_frames', None) is not None else self._export_setting.get('dwg_options', {}).get('clean_viewport_frames', False)
        clean_tb = bool(self.UI_dwg_clean_outside_titleblock.IsChecked) if getattr(self, 'UI_dwg_clean_outside_titleblock', None) is not None else self._export_setting.get('dwg_options', {}).get('clean_outside_titleblock', False)
        dwg = {'dwg_setup_name': '' if setup == '<Revit default>' else setup,
               'export_xrefs': bool(self.UI_dwg_xrefs.IsChecked),
               'clean_viewport_frames': clean_vps,
               'clean_outside_titleblock': clean_tb}
        dgn_setup = unicode(self.UI_dgn_setup.SelectedItem or '') if getattr(self, 'UI_dgn_setup', None) is not None else self._export_setting.get('dgn_options', {}).get('dgn_setup_name', '')
        dgn_xrefs = bool(self.UI_dgn_xrefs.IsChecked) if getattr(self, 'UI_dgn_xrefs', None) is not None else self._export_setting.get('dgn_options', {}).get('export_xrefs', True)
        dgn = {'dgn_setup_name': '' if dgn_setup == '<Revit default>' else dgn_setup,
               'export_xrefs': dgn_xrefs}
        dwf_q = unicode(self.UI_dwf_quality.SelectedItem or 'High') if getattr(self, 'UI_dwf_quality', None) is not None else self._export_setting.get('dwf_options', {}).get('dwf_image_quality', 'High')
        dwf = {'dwf_image_quality': dwf_q, 'export_object_data': True}
        res_map = {'150 DPI': 'DPI_150', '300 DPI': 'DPI_300', '600 DPI': 'DPI_600'}
        img_f = unicode(self.UI_image_format.SelectedItem or 'PNG') if getattr(self, 'UI_image_format', None) is not None else self._export_setting.get('image_options', {}).get('image_type', 'PNG')
        img_r = res_map.get(unicode(self.UI_image_resolution.SelectedItem or '300 DPI'), 'DPI_300') if getattr(self, 'UI_image_resolution', None) is not None else self._export_setting.get('image_options', {}).get('image_resolution', 'DPI_300')
        image = {'image_type': img_f, 'image_resolution': img_r}
        nwc_l = bool(self.UI_nwc_links.IsChecked) if getattr(self, 'UI_nwc_links', None) is not None else self._export_setting.get('nwc_options', {}).get('export_links', True)
        nwc_c = unicode(self.UI_nwc_coordinates.SelectedItem or 'Shared') if getattr(self, 'UI_nwc_coordinates', None) is not None else self._export_setting.get('nwc_options', {}).get('coordinates', 'Shared')
        nwc = {'export_links': nwc_l, 'coordinates': nwc_c}
        ifc_v = unicode(self.UI_ifc_version.SelectedItem or 'IFC4') if getattr(self, 'UI_ifc_version', None) is not None else self._export_setting.get('ifc_options', {}).get('ifc_version', 'IFC4')
        ifc_b = bool(self.UI_ifc_base_quantities.IsChecked) if getattr(self, 'UI_ifc_base_quantities', None) is not None else self._export_setting.get('ifc_options', {}).get('export_base_quantities', False)
        ifc_chk = bool(self.UI_ifc_ids_check.IsChecked) if getattr(self, 'UI_ifc_ids_check', None) is not None else self._export_setting.get('ifc_options', {}).get('ids_check', False)
        ifc_p = unicode(self.UI_ifc_ids_path.Text or '') if getattr(self, 'UI_ifc_ids_path', None) is not None else self._export_setting.get('ifc_options', {}).get('ids_path', '')
        ifc = {'ifc_version': ifc_v, 'export_base_quantities': ifc_b, 'ids_check': ifc_chk, 'ids_path': ifc_p}
        sched_p = bool(self.UI_export_placed_schedules.IsChecked) if getattr(self, 'UI_export_placed_schedules', None) is not None else self._export_setting.get('schedules_options', {}).get('placed_schedules', True)
        sched = {'placed_schedules': sched_p}
        iss_rec = bool(self.UI_issue_record.IsChecked) if getattr(self, 'UI_issue_record', None) is not None else self._export_setting.get('issue_options', {}).get('record', False)
        iss_pur = unicode(self.UI_issue_purpose.Text or self.UI_issue_purpose.SelectedItem or '').strip() if getattr(self, 'UI_issue_purpose', None) is not None else self._export_setting.get('issue_options', {}).get('purpose', 'Tender')
        iss_to = unicode(self.UI_issue_issued_to.Text or '').strip() if getattr(self, 'UI_issue_issued_to', None) is not None else self._export_setting.get('issue_options', {}).get('issued_to', '')
        issue = {'record': iss_rec, 'purpose': iss_pur or 'Tender', 'issued_to': iss_to}
        formats = []
        all_fmts = getattr(self, 'ALL_FORMATS', ('pdf', 'dwg', 'dgn', 'dwf', 'image', 'nwc', 'ifc', 'schedules'))
        for fmt in all_fmts:
            ctrl = getattr(self, 'UI_format_' + fmt, None)
            if ctrl is not None:
                if getattr(ctrl, 'IsChecked', False):
                    formats.append(fmt)
            elif fmt in self._export_setting.get('formats', []):
                formats.append(fmt)
        folder_by_format = dict(DEFAULT_FOLDER_BY_FORMAT)
        folder_by_format.update(self._export_setting.get('folder_by_format', {}))
        return {'formats': formats,
                'pdf_options': pdf, 'dwg_options': dwg, 'dgn_options': dgn,
                'dwf_options': dwf, 'image_options': image, 'nwc_options': nwc,
                'ifc_options': ifc, 'schedules_options': sched, 'issue_options': issue,
                'name_template': self.UI_name_template.Text, 'name_templates': copy.deepcopy(self._name_templates),
                'separator': unicode(self.UI_name_separator.SelectedItem or ''),
                'root': self.UI_output_folder.Text,
                'folder_by_format': folder_by_format,
                'folder_tree': copy.deepcopy(self._export_setting['folder_tree']),
                'subfolder_per_format': bool(self.UI_subfolder.IsChecked),
                'existing_policy': ['overwrite', 'skip', 'suffix'][max(0, self.UI_existing_policy.SelectedIndex)],
                'report_csv': bool(self.UI_report_csv.IsChecked), 'open_folder': bool(self.UI_open_folder.IsChecked)}

    def _resolved_export_root(self):
        root = (getattr(self.UI_output_folder, 'Text', '') or '').strip()
        for token, value in (('yyyy', '%Y'), ('MM', '%m'), ('dd', '%d')):
            root = root.replace('{' + token + '}', time.strftime(value))
        return os.path.normpath(root) if root else ''

    def _folder_context(self):
        context = {'Purpose': '', 'Issue Id': '', 'Issued to': ''}
        context.update({'Project Number': self._snapshot.get('project_number', ''),
                        'Project Name': self._snapshot.get('project_name', ''),
                        'yyyy': time.strftime('%Y'), 'MM': time.strftime('%m'), 'dd': time.strftime('%d')})
        context.update(self._snapshot.get('project_tokens', {}))
        context.update(self._snapshot.get('token_values', {}))
        return context

    def _update_issue_preview(self):
        if self.UI_issue_record.IsChecked:
            purpose = unicode(self.UI_issue_purpose.Text or self.UI_issue_purpose.SelectedItem or '').strip() or 'Information'
            date_str = time.strftime('%Y-%m-%d')
            preview = issue_folder_name(date_str, purpose, 'id set on export')
            self.UI_issue_folder_preview.Text = u"Issue folder: {0}".format(preview)
            self.UI_issue_folder_preview.Visibility = Visibility.Visible
        else:
            self.UI_issue_folder_preview.Text = ''
            self.UI_issue_folder_preview.Visibility = Visibility.Collapsed

    def _check_issue_pending(self):
        root = self._resolved_export_root()
        if root and os.path.isabs(root) and os.path.isdir(root):
            try:
                is_p, _ = pending_state(root)
                self.UI_issue_pending_box.Visibility = Visibility.Visible if is_p else Visibility.Collapsed
            except Exception:
                self.UI_issue_pending_box.Visibility = Visibility.Collapsed
        else:
            self.UI_issue_pending_box.Visibility = Visibility.Collapsed

    def _load_export_token_parameters(self, settings):
        tree = FolderTreeProfile.from_dict(settings['folder_tree'])
        templates = [settings['name_template']] + tree.folder_templates + tree.empty_folders
        templates += list(tree.format_defaults.values()) + list(tree.source_overrides.values())
        names = set(m.group(1).strip() for template in templates for m in TOKEN_PATTERN.finditer(template))
        keys = [spec['key'] for spec in self._specs if names.intersection(
            (spec['key'], spec.get('label', ''), spec.get('name', '')))]
        if keys:
            self._load_parameters(keys)

    def _export_visible_sources(self):
        if self.UI_source_views.IsChecked:
            rows = []
            for item in self._export_views or []:
                search_text = u'{0} {1} {2}'.format(item.get('name', ''), item.get('view_type', ''), item.get('number', '')).lower()
                if not all(word in search_text for word in self._export_view_search.lower().split()):
                    continue
                sets = self._export_view_filters['sets']
                if sets and not any(name in item.get('sets', []) or
                                    item['id'] in self._snapshot['sets'].get(name, []) for name in sets):
                    continue
                types = self._export_view_filters['view_type']
                if types and item.get('view_type', '') not in types:
                    continue
                placement = 'Placed on a sheet' if item.get('sheet_ids') else 'Not placed'
                if self._export_view_filters['placement'] and placement not in self._export_view_filters['placement']:
                    continue
                row = copy.deepcopy(item)
                row['ticked'] = row['unique_id'] in self._view_ticks
                rows.append(row)
            return rows
        # Match the order currently displayed in Sheets, including its sort.
        rows = []
        for sheet in self._collections['UI_sheets_grid']:
            row = copy.deepcopy(sheet.data)
            row['ticked'] = sheet.Id in self._ticked_ids
            rows.append(row)
        return rows

    def _build_export_view_filters(self):
        counts = {'sets': {}, 'view_type': {}, 'placement': {'Placed on a sheet': 0, 'Not placed': 0}}
        for row in self._export_views or []:
            sets = set(row.get('sets', []))
            sets.update(name for name, ids in self._snapshot['sets'].items() if row['id'] in ids)
            for group, values in (('sets', sets), ('view_type', [row.get('view_type', '')]),
                                  ('placement', ['Placed on a sheet' if row.get('sheet_ids') else 'Not placed'])):
                for value in values:
                    counts[group][value] = counts[group].get(value, 0) + 1
        for group, panel in (('sets', self.UI_export_filter_sets), ('view_type', self.UI_export_filter_group),
                              ('placement', self.UI_export_filter_placement)):
            self._export_view_filters[group] = [v for v in self._export_view_filters[group] if v in counts[group]]
            panel.Children.Clear()
            for value in sorted(counts[group], key=natural_sort_key):
                dock = DockPanel()
                dock.Margin = Thickness(0, 0, 0, 8)
                count = TextBlock()
                count.Text = str(counts[group][value])
                count.SetResourceReference(TextBlock.ForegroundProperty, 'TextMuted')
                DockPanel.SetDock(count, Dock.Right)
                dock.Children.Add(count)
                box = CheckBox()
                text = TextBlock()
                text.Text = value
                box.Content = text
                box.Tag = (group, value)
                box.IsChecked = value in self._export_view_filters[group]
                box.Click += self.UIe_export_view_filter
                dock.Children.Add(box)
                panel.Children.Add(dock)

    def UIe_export_view_filter(self, sender, e):
        group, value = sender.Tag
        selected = self._export_view_filters[group]
        if sender.IsChecked and value not in selected:
            selected.append(value)
        elif not sender.IsChecked and value in selected:
            selected.remove(value)
        self._rebuild_export()

    def _update_export_sidebar(self, visible):
        views = bool(self.UI_source_views.IsChecked)
        self.UI_export_sheet_filters.Visibility = Visibility.Collapsed if views else Visibility.Visible
        self.UI_export_view_placement.Visibility = Visibility.Visible if views else Visibility.Collapsed
        self.UI_export_search_hint.Text = 'Search view name or type' if views else 'Search number, name, parameter'
        filters = self._export_view_filters if views else self._filters
        active = sum(len(v) for v in filters.values()) + bool(
            self._export_view_search.strip() if views else self.UI_sheets_search.Text.strip())
        self.UI_export_filters_active.Visibility = Visibility.Visible if active else Visibility.Collapsed
        self.UI_export_filters_active_text.Text = u'Filters active ({0}) · '.format(active)
        self.UI_export_filter_count.Text = '{0} of {1} {2}'.format(
            len(visible), len(self._export_views or []) if views else len(self._sheets), 'views' if views else 'sheets')

    def _rebuild_export(self):
        if not self._ready or self._export_rebuilding or not hasattr(self, '_export_setting') or self.UI_tabs.SelectedIndex != 3:
            return
        self._export_rebuilding = True
        try:
            settings = self._get_export_settings()
            self._load_export_token_parameters(settings)
            group_key = settings['pdf_options']['group_parameter']
            if settings['pdf_options']['mode'] == 'grouped' and group_key in self._by_key:
                self._load_parameters([group_key])
            visible = self._export_visible_sources()
            views = bool(self.UI_source_views.IsChecked)
            kind = 'views' if views else 'sheets'
            sources = visible if views else select_export_sources(visible)
            self._export_source_ticks = any(s.get('ticked') for s in visible)
            self._update_export_sidebar(visible)
            self._export_sources = sources
            for row in sources:
                tokens = row.setdefault('token_values', {})
                tokens.update(build_token_values(row, self._specs))
                tokens.update(self._snapshot.get('token_values', {}))
                tokens.update({'Project Number': self._snapshot.get('project_number', ''),
                               'Project Name': self._snapshot.get('project_name', ''),
                               'Current Revision': row.get('current_revision', ''), 'Revision Date': row.get('revision_date', ''),
                               'yyyy': time.strftime('%Y'), 'MM': time.strftime('%m'), 'dd': time.strftime('%d')})
            root = self._resolved_export_root()
            folders = settings['folder_by_format'] if settings['subfolder_per_format'] else {}
            rows = build_export_rows(sources, settings['formats'], settings['name_template'], folders,
                                     root, self._export_overrides, self._specs, settings['existing_policy'],
                                     select_sources=not views, folder_tree=settings['folder_tree'],
                                     subfolder_per_format=settings['subfolder_per_format'],
                                     context_tokens=self._folder_context())
            rows = [r for r in rows if not (r.get('format') == 'schedules' and r.get('unsuitable'))]
            sched = settings.get('schedules_options', {})
            if not views and 'schedules' in settings['formats'] and sched.get('placed_schedules', sched.get('placed_on_sheets', True)):
                placed_sched_ids = {}
                # `sources` is already "ticked sheets, else every visible sheet";
                # requiring a tick here dropped all schedules when nothing was
                # ticked (seen live).
                for s in sources:
                    for item in s.get('placed_contents', []):
                        if item.get('kind') == 'Schedule':
                            placed_sched_ids[item['id']] = item.get('label', 'Schedule')
                sched_rows = []
                for vid, vname in sorted(placed_sched_ids.items(), key=lambda x: natural_sort_key(x[1])):
                    sched_rows.append({
                        'key': 'schedule:{0}'.format(vid),
                        'row_keys': ['schedule:{0}'.format(vid)],
                        'source_id': vid,
                        'unique_id': 'schedule:{0}'.format(vid),
                        'member_ids': [vid],
                        'format': 'schedules',
                        'number': '',
                        'name': vname,
                        'stem': vname,
                        'folder': settings['folder_by_format'].get('schedules', '06 Schedules'),
                        'is_selected': True,
                        'source_ticked': True,
                        'unsuitable': False
                    })
                rows.extend(sched_rows)

            pdf = settings['pdf_options']
            if pdf['mode'] != 'per_sheet':
                # Combining must not silently add unticked sources to a PDF.
                prior = dict((r['key'], dict(r, is_selected=self._export_file_ticks[r['key']]))
                             for r in rows if r['key'] in self._export_file_ticks)
                prior.update((r.Key, dict(r.data, is_selected=r.IsSelected))
                             for r in self._export_previous_rows.get(kind, []))
                chosen = set(mid for r in prior.values() if r.get('is_selected') for mid in r['member_ids'])
                if views:
                    chosen.update(s['id'] for s in sources if s['unique_id'] in self._view_ticks)
                candidates = [r for r in rows if r['format'] != 'pdf' or not chosen or r['source_id'] in chosen]
                group_label = dict(getattr(self, '_pdf_group_choices', [])).get(pdf['group_parameter'], '')
                rows = group_pdf_rows(candidates, sources, pdf['mode'], pdf['group_parameter'], root,
                                      settings['existing_policy'], self._export_overrides, group_label)

            if 'schedules' in settings['formats']:
                # Resolve individual schedule ticks before their identities are
                # collapsed into workbook rows. Other formats cannot tick them.
                schedule_rows = [r for r in rows if r['format'] == 'schedules']
                schedule_previous = [dict(r, is_selected=self._export_file_ticks[r['key']])
                                     for r in schedule_rows if r['key'] in self._export_file_ticks]
                schedule_previous.extend(dict(r.data, is_selected=r.IsSelected)
                                         for r in self._export_previous_rows.get(kind, [])
                                         if r.data['format'] == 'schedules')
                reconcile_file_selection(schedule_rows, schedule_previous, self._export_unchecked,
                                         require_ticks=views)
                rows = group_schedules_rows(rows, root, settings['existing_policy'],
                                            settings['folder_by_format'],
                                            self._snapshot.get('title', ''))

            previous = [dict(r, is_selected=self._export_file_ticks[r['key']])
                        for r in rows if r['key'] in self._export_file_ticks]
            previous.extend(dict(r.data, is_selected=r.IsSelected)
                            for r in self._export_previous_rows.get(kind, []))
            reconcile_file_selection(rows, previous, self._export_unchecked, require_ticks=views)
            # The combined schedules workbook has schedule ids as members, so it
            # never matches the inherited sheet ticks and arrived unticked when
            # Schedules -> Excel was added after other formats (seen live).
            previous_keys = set(r['key'] for r in previous)
            for r in rows:
                if r['format'] == 'schedules':
                    if views:
                        r['is_selected'] = r['source_ticked'] and r['key'] not in self._export_unchecked
                    elif r['key'] not in previous_keys and r['key'] not in self._export_unchecked:
                        r['is_selected'] = True
            self._export_rows = []
            for data in rows:
                source = next((s for s in sources if s['id'] in data.get('member_ids', [])), {})
                size = source.get('size', 'Auto')
                data['paper'] = size if len(data.get('member_ids', [])) == 1 else 'Mixed'
                data['orientation'] = source.get('orientation', 'Auto')
                if data.get('format') == 'schedules':
                    data['paper'] = data['orientation'] = ''
                for orient in ('Landscape', 'Portrait'):
                    if size.endswith(' ' + orient) and len(data.get('member_ids', [])) == 1:
                        data['paper'] = size[:-len(orient)-1]
                        data['orientation'] = orient
                # NAMING_VERSION invalidates results saved before a change to the
                # naming rules (grouped "01" -> "Rev 01" kept showing "01.pdf").
                # The stem itself stays out: suffix policy changes it on purpose.
                signature = json.dumps([NAMING_VERSION, data['key'], root, settings['name_template'],
                                        self._export_overrides.get(data['key']), data['folder'],
                                        data.get('member_ids'), pdf, settings['dwg_options'],
                                        settings.get('dgn_options'), settings.get('dwf_options'),
                                        settings.get('image_options'), settings.get('nwc_options'),
                                        settings.get('ifc_options'), settings.get('schedules_options'),
                                        [s for s in sources if s['id'] in data.get('member_ids', [])]],
                                       sort_keys=True, ensure_ascii=False)
                data['preview_signature'] = signature
                row = ExportRow(data, data['is_selected'])
                result = self._export_results.get(row.Key)
                same_path = result and os.path.normcase(os.path.normpath(result.get('full_path', ''))) == os.path.normcase(os.path.normpath(data['full_path']))
                same_signature = result and result.get('preview_signature') == signature
                if result and not row.HasProblem and (same_signature or not result.get('preview_signature') and same_path):
                    row.Status = {'exported': 'Exported', 'failed': 'Failed', 'skipped': 'Skipped', 'cancelled': 'Skipped'}.get(result['state'], result['state'].title())
                    row.Problem = result.get('reason', '')
                    row.HasProblem = row.Status == 'Failed'
                    if result.get('full_path'):
                        row.FileName = os.path.basename(os.path.normpath(result['full_path']))
                        row.Problem = (row.Problem + '\n' if row.Problem else '') + result['full_path']
                    parts = []
                    for count, label in ((result.get('xref_count', 0), 'xrefs'),
                                          (result.get('other_companion_count', result.get('companion_count', 0)), 'files')):
                        if count:
                            parts.append('+{0} {1}'.format(count, label))
                    row.Companions = ', '.join(parts)
                self._export_rows.append(row)
            self._export_previous_rows[kind] = self._export_rows
            self._show_export_rows()
            self.UI_name_preview.Text = self._export_rows[0].FileName if self._export_rows else 'No files to preview'
            self._update_export_footer(root)
            self._capture_export_state()
        finally:
            self._export_rebuilding = False
        self._refresh_profile_names()

    def _show_export_rows(self):
        query = self.UI_export_search.Text.lower().strip()
        show = self.UI_export_show.SelectedIndex
        collection = ObservableCollection[Object]()
        for row in self._export_rows:
            if query and query not in (row.Name + ' ' + row.Number + ' ' + row.FileName).lower():
                continue
            if show == 1 and not row.IsSelected or show == 2 and not row.data.get('has_collision') or show == 3 and row.Status != 'Failed':
                continue
            collection.Add(row)
        self.UI_export_grid.ItemsSource = collection
        self.UI_export_empty.Visibility = Visibility.Collapsed if collection.Count else Visibility.Visible

    def _update_export_footer(self, root=None):
        scope = export_scope([dict(r.data, is_selected=r.IsSelected) for r in self._export_rows],
                             'views' if self.UI_source_views.IsChecked else 'sheets',
                             self._export_file_selection or self._export_source_ticks)
        count, clashes = scope['files'], scope['clashes']
        self.UI_export_scope.Text = scope['label']
        root = self._resolved_export_root() if root is None else root
        reason = ('Choose an absolute issue root folder' if not root or not os.path.isabs(root) else
                  'Resolve duplicate names before exporting' if clashes else
                  'Resolve invalid paths before exporting' if scope['problems'] else '')
        self.UI_export_footer.Text = u'{0} ready to export · {1}{2}'.format(
            counted(count, 'file'), counted(clashes, 'name clash', 'name clashes'), ' · ' + reason if reason else '')
        self.UI_export_button.IsEnabled = bool(count) and not reason
        self.UI_export_button.ToolTip = reason or 'Export the ticked files'
        self.UI_export_button_label.Text = u'Export {0}'.format(counted(count, 'file'))
        if self.UI_source_views.IsChecked:
            selected_ids = set(mid for r in self._export_rows if r.IsSelected for mid in r.data['member_ids'])
            for source in self._export_sources:
                if source['id'] in selected_ids:
                    self._view_ticks.add(source['unique_id'])
                else:
                    self._view_ticks.discard(source['unique_id'])
            for box in self.UI_export_view_choices.Children:
                box.IsChecked = box.Tag in self._view_ticks
        self._update_ids_result_ui()

    def _capture_export_state(self):
        self._export_file_ticks.update((r.Key, bool(r.IsSelected)) for r in self._export_rows)
        self.session_state['export'] = {'settings': self._get_export_settings(), 'profile': self._export_profile_name,
                                         'overrides': self._export_overrides, 'unchecked': list(self._export_unchecked),
                                         'file_selection': self._export_file_selection,
                                         'file_ticks': dict(self._export_file_ticks),
                                         'view_filters': copy.deepcopy(self._export_view_filters),
                                         'view_search': self._export_view_search,
                                         'view_ticks': list(self._view_ticks), 'source': 'views' if self.UI_source_views.IsChecked else 'sheets'}

    def UIe_export_setting(self, sender, e):
        if self._ready and not self._export_rebuilding:
            if sender == self.UI_name_template:
                self._render_token_chips()
            if sender == self.UI_pdf_group and self.UI_pdf_group.SelectedIndex >= 0:
                key = self._pdf_group_choices[self.UI_pdf_group.SelectedIndex][0]
                if key in self._by_key:
                    self._load_parameters([key])
            if sender in (self.UI_issue_record, self.UI_issue_purpose, self.UI_issue_issued_to):
                # Issue fields change no file rows: rebuilding the list on each
                # keystroke dropped typed characters (seen live).
                self._update_issue_preview()
                if sender != self.UI_issue_record:
                    self._refresh_profile_names()
                    return
            if sender in (getattr(self, 'UI_ifc_ids_check', None), getattr(self, 'UI_ifc_ids_path', None)):
                # IDS options change no file rows; a rebuild per keystroke drops typed characters.
                self._capture_export_state()
                self._refresh_profile_names()
                return
            if sender in (self.UI_output_folder, self.UI_name_template):
                if sender == self.UI_output_folder:
                    self._check_issue_pending()
                self._debounced_export_rebuild()
                return
            if sender == self.UI_output_folder:
                self._check_issue_pending()
            if sender == self.UI_format_schedules and self.UI_source_views.IsChecked:
                self._export_views = self._view_loader(include_schedules=bool(self.UI_format_schedules.IsChecked)) if self._view_loader else []
                self.UI_source_views_label.Text = 'Views ({0})'.format(len(self._export_views))
                self.UI_export_view_choices.Children.Clear()
                self._export_view_last_tick = None
                for row in self._export_views:
                    box = CheckBox()
                    text = TextBlock()
                    text.Text = row['name']
                    box.Content = text
                    box.ToolTip = row['name']
                    box.Tag = row['unique_id']
                    box.IsChecked = box.Tag in self._view_ticks
                    box.Margin = Thickness(0, 0, 0, 8)
                    box.Click += self.UIe_export_view_tick
                    self.UI_export_view_choices.Children.Add(box)
                self._build_export_view_filters()
            self._rebuild_export()

    def UIe_export_source(self, sender, e):
        if not self._ready or self._export_rebuilding:
            return
        kind = 'views' if self.UI_source_views.IsChecked else 'sheets'
        if kind != self._export_source_kind:
            self._name_templates[self._export_source_kind] = self.UI_name_template.Text
            self._export_source_kind = kind
            self._export_rebuilding = True
            self.UI_name_template.Text = self._name_templates[kind]
            self._export_rebuilding = False
            self._render_token_chips()
        if self.UI_source_views.IsChecked and self._export_views is None:
            self._export_views = self._view_loader(include_schedules=bool(self.UI_format_schedules.IsChecked)) if self._view_loader else []
            self.UI_source_views_label.Text = 'Views ({0})'.format(len(self._export_views))
            self.UI_export_view_choices.Children.Clear()
            self._export_view_last_tick = None
            for row in self._export_views:
                box = CheckBox()
                text = TextBlock()
                text.Text = row['name']
                box.Content = text
                box.ToolTip = row['name']
                box.Tag = row['unique_id']
                box.IsChecked = box.Tag in self._view_ticks
                box.Margin = Thickness(0, 0, 0, 8)
                box.Click += self.UIe_export_view_tick
                self.UI_export_view_choices.Children.Add(box)
        self.UI_export_view_picker.Visibility = Visibility.Visible if self.UI_source_views.IsChecked else Visibility.Collapsed
        self._export_rebuilding = True
        self.UI_export_sidebar_search.Text = self._export_view_search if kind == 'views' else self.UI_sheets_search.Text
        self.UI_export_group_by.ItemsSource = ['View Type'] if kind == 'views' else [label for key, label in self._group_options]
        self.UI_export_group_by.SelectedIndex = 0 if kind == 'views' else self.UI_group_by.SelectedIndex
        self._export_rebuilding = False
        if kind == 'views':
            self._build_export_view_filters()
        else:
            self._build_filters()
        self._rebuild_export()

    def UIe_export_view_tick(self, sender, e):
        value = bool(sender.IsChecked)
        shift = bool(Keyboard.Modifiers & ModifierKeys.Shift)
        boxes = [box for box in self.UI_export_view_choices.Children
                 if box.Visibility == Visibility.Visible]
        keys = range_ticks([box.Tag for box in boxes], self._export_view_last_tick,
                           sender.Tag, shift)
        self._export_view_last_tick = sender.Tag
        if len(keys) > 1:
            wanted = set(keys)
            for box in boxes:
                if box.Tag in wanted:
                    box.IsChecked = value  # does not raise Click
        # Final _view_ticks first: schedule materialising must see all of it.
        for tag in keys:
            if value:
                self._view_ticks.add(tag)
            else:
                self._view_ticks.discard(tag)
        for tag in keys:
            self._apply_export_view_tick(tag, value)
        self._rebuild_export()

    def _apply_export_view_tick(self, tag, checked):
        schedule_source = any(s['unique_id'] == tag and is_format_supported(s, 'schedules')
                              for s in self._export_views or [])
        if schedule_source:
            # A source tick edits workbook membership, not the whole workbook.
            # Materialise the current source choices before inheriting group ticks.
            for source in self._export_views or []:
                if is_format_supported(source, 'schedules'):
                    key = source['unique_id'] + '|schedules'
                    self._export_file_ticks[key] = source['unique_id'] in self._view_ticks
                    self._export_unchecked.discard(key)
            self._export_unchecked = set(key for key in self._export_unchecked
                                         if not key.startswith('schedules:combined'))
        for row in self._export_previous_rows.get('views', []):
            if schedule_source and row.data['format'] == 'schedules':
                continue
            if any(key.startswith(tag + '|') for key in row.data['row_keys']):
                row.IsSelected = bool(checked)
                if row.IsSelected:
                    self._export_unchecked.discard(row.Key)
                else:
                    self._export_unchecked.add(row.Key)

    def _debounced_export_rebuild(self):
        timer = getattr(self, '_export_setting_timer', None)
        if timer is None:
            timer = DispatcherTimer()
            timer.Interval = TimeSpan.FromMilliseconds(250)
            timer.Tick += self._export_setting_tick
            self._export_setting_timer = timer
        timer.Stop()
        timer.Start()

    def _export_setting_tick(self, sender, e):
        sender.Stop()
        if self._ready and not self._export_rebuilding:
            self._rebuild_export()

    def UIe_export_sidebar_search(self, sender, e):
        if not self._ready or self._export_rebuilding:
            return
        # Debounce: each rebuild re-plans every file row, so rebuilding per
        # keystroke made typing lag behind the keyboard (seen live).
        timer = getattr(self, '_export_search_timer', None)
        if timer is None:
            timer = DispatcherTimer()
            timer.Interval = TimeSpan.FromMilliseconds(250)
            timer.Tick += self._export_search_tick
            self._export_search_timer = timer
        timer.Stop()
        timer.Start()

    def _export_search_tick(self, sender, e):
        sender.Stop()
        if not self._ready or self._export_rebuilding:
            return
        sender = self.UI_export_sidebar_search
        if self.UI_source_views.IsChecked:
            self._export_view_search = sender.Text
            self._rebuild_export()
        elif self.UI_sheets_search.Text != sender.Text:
            self.UI_sheets_search.Text = sender.Text

    def UIe_export_group_changed(self, sender, e):
        if self._ready and not self._export_rebuilding and not self.UI_source_views.IsChecked and sender.SelectedIndex != self.UI_group_by.SelectedIndex:
            self.UI_group_by.SelectedIndex = sender.SelectedIndex

    def UIe_export_clear_filters(self, sender, e):
        if self.UI_source_views.IsChecked:
            self._export_view_filters = {'sets': [], 'view_type': [], 'placement': []}
            self._export_view_search = ''
            self.UI_export_sidebar_search.Text = ''
            self._build_export_view_filters()
            self._rebuild_export()
        else:
            self.UIe_clear_filters(sender, e)

    def UIe_export_settings_wheel(self, sender, e):
        # Tunnel before closed ComboBoxes can change their selection/eat a notch.
        combo = next((node for node in self._ancestors(e.OriginalSource) if isinstance(node, ComboBox)), None)
        if combo is not None and combo.IsDropDownOpen:
            return
        sender.ScrollToVerticalOffset(sender.VerticalOffset - e.Delta * 48.0 / 120.0)
        e.Handled = True

    def UIe_export_search(self, sender, e):
        if self._ready and hasattr(self, '_export_rows'):
            self._show_export_rows()

    def _set_export_file_ticks(self, items, value, refresh=True):
        self._export_file_selection = True
        for row in items:
            row.IsSelected = value
            if row.data['format'] == 'schedules':
                for key in row.data['row_keys']:
                    self._export_file_ticks[key] = value
                    self._export_unchecked.discard(key)
            if value:
                self._export_unchecked.discard(row.Key)
            else:
                self._export_unchecked.add(row.Key)
        if refresh:
            self.UI_export_grid.Items.Refresh()
        self._update_export_footer()
        self._capture_export_state()

    def UIe_export_tick(self, sender, e):
        # The clicked checkbox already shows its new state.
        clicked = sender.DataContext
        if not hasattr(clicked, 'Key') or not hasattr(clicked, 'data'):
            return  # recycled container without a row
        value = bool(sender.IsChecked)
        shift = bool(Keyboard.Modifiers & ModifierKeys.Shift)
        if not shift:
            self._export_last_tick = clicked.Key
            self._set_export_file_ticks([clicked], value, refresh=False)
            return
        # Header sorting reorders grid.Items, not ItemsSource: use Items.
        visible = [row for row in self.UI_export_grid.Items
                   if hasattr(row, 'Key') and hasattr(row, 'data')]
        by_key = dict((row.Key, row) for row in visible)
        blocked = [row.Key for row in visible if row.data.get('unsuitable')]
        keys = range_ticks([row.Key for row in visible], self._export_last_tick,
                           clicked.Key, True, blocked)
        self._export_last_tick = clicked.Key
        rows = [by_key[key] for key in keys if key in by_key]
        if clicked.Key not in by_key:
            rows = [clicked]
        if len(rows) <= 1:
            self._set_export_file_ticks(rows, value, refresh=False)
            return
        # Items.Refresh() throws mid-edit, so commit first; if a commit is
        # refused keep the ticks but skip the repaint.
        grid = self.UI_export_grid
        committed = (grid.CommitEdit(DataGridEditingUnit.Cell, True)
                     and grid.CommitEdit(DataGridEditingUnit.Row, True))
        self._set_export_file_ticks(rows, value, refresh=bool(committed))

    def UIe_export_select(self, sender, e):
        rows = list(self.UI_export_grid.ItemsSource)
        if sender.Tag == 'invert':
            checked = [row for row in rows if row.IsSelected]
            unchecked = [row for row in rows if not row.IsSelected]
            self._set_export_file_ticks(checked, False, refresh=False)
            self._set_export_file_ticks(unchecked, True, refresh=False)
        else:
            self._set_export_file_ticks(rows, sender.Tag == 'all', refresh=False)
        self._show_export_rows()

    def UIe_export_begin_edit(self, sender, e):
        e.Cancel = e.Column.Header != 'File Name'
        self._export_editing = not e.Cancel

    def UIe_export_double_click(self, sender, e):
        if sender.CurrentCell.Column is not None and sender.CurrentCell.Column.Header == 'File Name':
            sender.BeginEdit(e)

    def UIe_export_text_input(self, sender, e):
        if not self._export_editing and e.Text and sender.CurrentCell.Column is not None and sender.CurrentCell.Column.Header == 'File Name':
            if sender.BeginEdit(e):
                e.Handled = True

    def UIe_export_preparing_edit(self, sender, e):
        self.UIe_preparing_edit(sender, e)

    def UIe_export_edit_ending(self, sender, e):
        self._export_editing = False
        if e.EditAction == DataGridEditAction.Commit:
            editor = self._find_editor(e.EditingElement)
            value = editor.Text.strip()
            ext = '.' + e.Row.Item.data['format']
            if value.lower().endswith(ext):
                value = value[:-len(ext)]
            self._export_overrides[e.Row.Item.Key] = value
            self._export_results.pop(e.Row.Item.Key, None)
            self.Dispatcher.BeginInvoke(Action(self.UIe_export_repaint), DispatcherPriority.Background)

    def UIe_export_repaint(self):
        self._rebuild_export()

    def UIe_export_context(self, sender, e):
        container = next((v for v in self._ancestors(e.OriginalSource) if isinstance(v, DataGridRow)), None)
        row = container.Item if container is not None else sender.SelectedItem
        if row is None:
            return
        menu = ContextMenu()
        menu.SetResourceReference(ContextMenu.StyleProperty, 'SheetContextMenu')
        item = MenuItem()
        item.Header = TextBlock()
        item.Header.Text = 'Reset name'
        item.SetResourceReference(MenuItem.StyleProperty, 'SheetMenuItem')
        item.Tag = row.Key
        item.Click += self.UIe_export_reset_name
        menu.Items.Add(item)
        sender.ContextMenu = menu
        e.Handled = True
        menu.PlacementTarget = sender
        menu.IsOpen = True

    def UIe_export_reset_name(self, sender, e):
        self._export_overrides.pop(sender.Tag, None)
        self._export_results.pop(sender.Tag, None)
        self._rebuild_export()

    def _render_token_chips(self):
        self.UI_name_tokens.Children.Clear()
        for index, token in enumerate(re.findall(r'\{([^{}]+)\}', self.UI_name_template.Text)):
            button = Button()
            button.Height = 27
            button.Padding = Thickness(8, 0, 8, 0)
            button.Margin = Thickness(0, 0, 5, 5)
            button.SetResourceReference(Button.StyleProperty, 'BrandSecondaryButton')
            text = TextBlock()
            text.Text = u'{' + token + u'} ×'
            button.Content = text
            button.ToolTip = 'Click to remove; right-click to move left or right'
            button.Tag = index
            button.Click += self.UIe_export_remove_token
            menu = ContextMenu()
            menu.SetResourceReference(ContextMenu.StyleProperty, 'SheetContextMenu')
            for direction, label in ((-1, 'Move left'), (1, 'Move right')):
                item = MenuItem()
                item.Header = TextBlock()
                item.Header.Text = label
                item.SetResourceReference(MenuItem.StyleProperty, 'SheetMenuItem')
                item.Tag = (index, direction)
                item.Click += self.UIe_export_move_token
                menu.Items.Add(item)
            button.ContextMenu = menu
            self.UI_name_tokens.Children.Add(button)

    def UIe_export_remove_token(self, sender, e):
        matches = list(re.finditer(r'\{([^{}]+)\}', self.UI_name_template.Text))
        if sender.Tag >= len(matches):
            return
        match = matches[sender.Tag]
        left, right = self.UI_name_template.Text[:match.start()], self.UI_name_template.Text[match.end():]
        sep = unicode(self.UI_name_separator.SelectedItem or '')
        if sep and right.startswith(sep):
            right = right[len(sep):]
        elif sep and left.endswith(sep):
            left = left[:-len(sep)]
        self.UI_name_template.Text = left + right

    def UIe_export_move_token(self, sender, e):
        index, direction = sender.Tag
        matches = list(re.finditer(r'\{([^{}]+)\}', self.UI_name_template.Text))
        target = index + direction
        if target < 0 or target >= len(matches):
            return
        first, second = sorted((index, target))
        a, b = matches[first], matches[second]
        pattern = self.UI_name_template.Text
        self.UI_name_template.Text = (pattern[:a.start()] + b.group(0) + pattern[a.end():b.start()]
                                      + a.group(0) + pattern[b.end():])

    def UIe_export_add_token(self, sender, e):
        menu = ContextMenu()
        menu.SetResourceReference(ContextMenu.StyleProperty, 'SheetContextMenu')
        labels = ['Sheet Number', 'Sheet Name', 'View Name', 'View Type', 'Current Revision', 'Revision Date',
                  'Project Number', 'Project Name', 'yyyy', 'MM', 'dd']
        labels += [p['label'] for p in self._specs if p['key'] in self._snapshot.get('loaded_parameters', [])]
        for label in labels:
            item = MenuItem()
            text = TextBlock()
            text.Text = '{' + label + '}'
            item.Header = text
            item.SetResourceReference(MenuItem.StyleProperty, 'SheetMenuItem')
            item.Tag = label
            item.Click += self.UIe_export_add_token_choice
            menu.Items.Add(item)
        menu.PlacementTarget = sender
        menu.IsOpen = True

    def UIe_export_add_token_choice(self, sender, e):
        sep = unicode(self.UI_name_separator.SelectedItem or '') if self.UI_name_template.Text else ''
        self.UI_name_template.Text += sep + '{' + sender.Tag + '}'

    def UIe_export_separator(self, sender, e):
        if self._ready and not self._export_rebuilding:
            separator = unicode(sender.SelectedItem or '')
            old = self._export_separator
            parts = re.split(r'(\{[^{}]+\})', self.UI_name_template.Text)
            for index in range(0, len(parts), 2):
                if old:
                    parts[index] = parts[index].replace(old, separator)
            self._export_separator = separator
            self.UI_name_template.Text = ''.join(parts)

    def UIe_export_browse(self, sender, e):
        dialog = FolderBrowserDialog()
        try:
            dialog.Description = 'Choose the issue root folder'
            root = self._resolved_export_root()
            if os.path.isdir(root):
                dialog.SelectedPath = root
            if dialog.ShowDialog() == DialogResult.OK:
                self.UI_output_folder.Text = dialog.SelectedPath
                self._check_issue_pending()
                self._update_issue_preview()
        finally:
            dialog.Dispose()

    def UIe_ifc_ids_browse(self, sender, e):
        try:
            from System.Windows.Forms import OpenFileDialog, DialogResult
            dialog = OpenFileDialog()
            try:
                dialog.Title = 'Select Information Delivery Specification (IDS)'
                dialog.Filter = 'IDS files (*.ids;*.xml)|*.ids;*.xml|All files (*.*)|*.*'
                current = (self.UI_ifc_ids_path.Text or '').strip() if getattr(self, 'UI_ifc_ids_path', None) is not None else ''
                if current and os.path.isfile(current):
                    dialog.InitialDirectory = os.path.dirname(current)
                    dialog.FileName = os.path.basename(current)
                if dialog.ShowDialog() == DialogResult.OK:
                    if getattr(self, 'UI_ifc_ids_path', None) is not None:
                        self.UI_ifc_ids_path.Text = dialog.FileName
                    self.UIe_export_setting(sender, e)
            finally:
                dialog.Dispose()
        except Exception:
            pass

    def _update_ids_result_ui(self):
        btn = getattr(self, 'UI_btn_ifc_failures', None)
        lbl = getattr(self, 'UI_ifc_ids_result_text', None)
        if btn is None:
            return

        ids_res = getattr(self, '_last_ids_result', None)
        if not ids_res and hasattr(self, 'session_state'):
            ids_res = self.session_state.get('last_ids_result')
        if not ids_res:
            for res in (getattr(self, '_export_results', None) or {}).values():
                if isinstance(res, dict) and res.get('ids_check'):
                    ids_res = res['ids_check']
                    break

        self._last_ids_result = ids_res

        has_failures = False
        summary_text = ""
        if isinstance(ids_res, dict):
            from bainona.ids_check import summarize
            summary_text = summarize(ids_res)
            specs = ids_res.get('specifications') or []
            has_failures = any(s.get('status') == 'fail' and bool(s.get('failures')) for s in specs)

        if lbl is not None:
            lbl.Text = summary_text
        btn.IsEnabled = has_failures

    def UIe_btn_ifc_failures(self, sender, e):
        ids_res = getattr(self, '_last_ids_result', None)
        if not ids_res and hasattr(self, 'session_state'):
            ids_res = self.session_state.get('last_ids_result')
        if not ids_res:
            for res in (getattr(self, '_export_results', None) or {}).values():
                if isinstance(res, dict) and res.get('ids_check'):
                    ids_res = res['ids_check']
                    break
        if not ids_res:
            return

        failures = []
        for spec in (ids_res.get('specifications') or []):
            spec_name = spec.get('name') or u'Specification'
            for fail in (spec.get('failures') or []):
                item = dict(fail)
                item['specification'] = spec_name
                failures.append(item)

        if not failures:
            return

        if getattr(self, '_ifc_element_map', None) is None:
            cached = self.session_state.get('ifc_element_map') if hasattr(self, 'session_state') else None
            if cached is not None:
                self._ifc_element_map = cached
            elif callable(getattr(self, '_element_map_loader', None)):
                self._ifc_element_map = self._element_map_loader()
                if hasattr(self, 'session_state'):
                    self.session_state['ifc_element_map'] = self._ifc_element_map
            else:
                self._ifc_element_map = {}

        from bainona.ifc_element_map import match_ids_failures
        annotated_failures, found_count, not_found_count = match_ids_failures(
            failures, getattr(self, '_ifc_element_map', {})
        )

        from ss_dialogs import OA_IdsFailuresWindow
        from ss_window import show_sheet_dialog

        dialog = OA_IdsFailuresWindow(annotated_failures, owner=self)
        show_sheet_dialog(dialog)

        if dialog.result_action in ('ids_select', 'ids_isolate'):
            self._dispatch(dialog.result_action, dialog.result_payload)

    def _refresh_profile_names(self):
        rebuilding = self._export_rebuilding
        self._export_rebuilding = True
        try:
            caption = profile_caption(self._export_profile_name, self._get_export_settings(), self._export_saved_profile)
            names = list_profiles()
            if self._export_profile_name not in names:
                names.append(self._export_profile_name)
            # A TextBlock item avoids AccessText interpreting underscores in names.
            self.UI_export_profile.Items.Clear()
            for n in names:
                item = TextBlock()
                item.Text = caption if n == self._export_profile_name else n
                item.Tag = n
                self.UI_export_profile.Items.Add(item)
                if n == self._export_profile_name:
                    self.UI_export_profile.SelectedItem = item
            custom = self._export_profile_name.lower() != OFFICE_DEFAULT.lower()
            self.UI_profile_delete.IsEnabled = custom
            self.UI_profile_save.IsEnabled = custom
        finally:
            self._export_rebuilding = rebuilding

    def UIe_export_profile(self, sender, e):
        if not self._ready or self._export_rebuilding or sender.SelectedItem is None:
            return
        target = unicode(sender.SelectedItem.Tag)
        from ss_folders import confirm
        if profile_is_dirty(self._get_export_settings(), self._export_saved_profile):
            choice = confirm(self, 'Unsaved export profile',
                             'Save changes to "{0}" before switching profiles?'.format(self._export_profile_name),
                             ok='Save', choices=True)
            if choice is None or (choice == 'save' and not self._save_export_profile()):
                self._refresh_profile_names()
                return
        self._export_profile_name = target
        settings, message = load_profile(target)
        self._export_saved_profile = copy.deepcopy(settings)
        self._set_export_settings(settings)
        self.UI_export_message.Text = message
        set_last_profile(self._export_profile_name)
        self._refresh_profile_names()
        self._render_token_chips()
        self._rebuild_export()

    def UIe_export_profile_save(self, sender, e):
        self._save_export_profile(sender.Tag == 'as')

    def _save_export_profile(self, as_new=False):
        from ss_folders import OA_ExportProfileWindow, confirm
        from ss_window import show_sheet_dialog
        name = self._export_profile_name
        if as_new or name.lower() == OFFICE_DEFAULT.lower():
            dialog = OA_ExportProfileWindow(self, 'Save export profile as', 'Profile name',
                                            validator=lambda value: save_as_name(value, [], overwrite=True))
            show_sheet_dialog(dialog)
            if dialog.result is None:
                return False
            name = dialog.result
            match = next((n for n in list_profiles() if n.lower() == name.lower()), None)
            if match and not confirm(self, 'Overwrite export profile',
                                     'Replace the saved settings for "{0}"?'.format(match), ok='Overwrite'):
                return False
            name = save_as_name(name, list_profiles(), overwrite=True)
        settings = self._get_export_settings()
        try:
            name = save_profile(name, settings)
        except Exception as ex:
            from ss_window import report_ui_error
            report_ui_error(self, 'Save export profile')
            self.UI_export_message.Text = 'Could not save profile: ' + unicode(ex)
            return False
        self._export_profile_name = name
        self._export_saved_profile = copy.deepcopy(settings)
        self._refresh_profile_names()
        self.UI_export_message.Text = 'Profile saved: ' + name
        self._capture_export_state()
        return True

    def UIe_export_profile_delete(self, sender, e):
        from ss_folders import confirm
        if self._export_profile_name.lower() == OFFICE_DEFAULT.lower():
            return
        if not confirm(self, 'Delete export profile',
                       'Delete "{0}"? Its saved settings and current unsaved changes will be discarded.'.format(self._export_profile_name),
                       ok='Delete'):
            return
        delete_profile(self._export_profile_name)
        self._export_profile_name = 'Office default'
        settings, message = load_profile('Office default')
        self._export_saved_profile = copy.deepcopy(settings)
        self._set_export_settings(settings)
        set_last_profile('Office default')
        self._refresh_profile_names()
        self._render_token_chips()
        self._rebuild_export()

    def UIe_export_folders(self, sender, e):
        from ss_folders import OA_FolderTreeWindow
        from ss_window import show_sheet_dialog
        if not self.UI_export_grid.CommitEdit(DataGridEditingUnit.Cell, True):
            return
        self._rebuild_export()
        root = self._resolved_export_root()
        if not root or not os.path.isabs(root):
            self.UI_export_message.Text = 'Choose an absolute issue root before editing the tree.'
            return
        settings = self._get_export_settings()
        dialog = OA_FolderTreeWindow(self, settings['folder_tree'], [r.data for r in self._export_rows],
                                     self._export_sources, root, self._folder_context(),
                                     settings['subfolder_per_format'])
        show_sheet_dialog(dialog)
        if dialog.result_tree is not None:
            previous = copy.deepcopy(self._export_setting['folder_tree'])
            self._export_setting['folder_tree'] = dialog.result_tree
            # Office default needs a named copy; cancellation leaves the old tree.
            if not self._save_export_profile():
                self._export_setting['folder_tree'] = previous
            self._rebuild_export()

    def UIe_export(self, sender, e):
        if not self._commit_active() or not self.UI_export_grid.CommitEdit(DataGridEditingUnit.Cell, True):
            return
        if self._edits:
            self.UI_export_pending.Visibility = Visibility.Visible
            animation = DoubleAnimation(0.35, 1.0, TimeSpan.FromMilliseconds(350))
            animation.AutoReverse = True
            self.UI_export_pending.BeginAnimation(self.UI_export_pending.OpacityProperty, animation)
            return
        self._rebuild_export()
        if not self.UI_export_button.IsEnabled:
            return
        settings = self._get_export_settings()
        selected = [r.data for r in self._export_rows if r.IsSelected]
        try:
            folders = get_folders_to_create([r['folder'] for r in selected])
            creation_paths(self._resolved_export_root(), folders, [r['relative_path'] for r in selected])
        except ValueError as ex:
            self.UI_export_message.Text = unicode(ex)
            return
        # A deliberate repeat exports a newly planned file under suffix policy.
        # The reopened list retains the last actual filename until that action.
        for row in selected:
            for key in row.get('row_keys', []) + [row['key']]:
                self._export_results.pop(key, None)
        self._rebuild_export()
        selected = [r.data for r in self._export_rows if r.IsSelected]
        options = {'pdf': settings['pdf_options'],
                   'dwg': settings['dwg_options'],
                   'dgn': settings['dgn_options'],
                   'dwf': settings['dwf_options'],
                   'image': settings['image_options'],
                   'nwc': settings['nwc_options'],
                   'ifc': settings['ifc_options'],
                   'schedules': settings['schedules_options']}
        jobs = queue_to_jobs(selected, options)
        by_key = dict((r['key'], r) for r in selected)
        for job in jobs:
            job['preview_signature'] = by_key[job['key']]['preview_signature']
        # Issue members = the sheets actually in this export (not the Sheets-tab
        # ticks, which left the register's Members sheet empty -- seen live).
        exported_ids = set()
        for r in selected:
            for mid in r.get('member_ids', []):
                try:
                    exported_ids.add(int(mid))
                except (TypeError, ValueError):
                    pass
        members = []
        source_ids = set(src.get('id') for src in (getattr(self, '_export_sources', None) or [])
                         if not self.UI_source_views.IsChecked)
        for s in self._sheets:
            sid = getattr(s, 'Id', None) if not isinstance(s, dict) else s.get('id')
            sdata = getattr(s, 'data', s) if not isinstance(s, dict) else s
            if sid is None and isinstance(sdata, dict):
                sid = sdata.get('id')
            try:
                in_export = int(sid) in exported_ids
            except (TypeError, ValueError):
                in_export = False
            if not in_export and sid in source_ids:
                # A schedules workbook lists schedule ids; its sheets are members too.
                in_export = any(item.get('kind') == 'Schedule' and item.get('id') in exported_ids
                                for item in sdata.get('placed_contents', []))
            if in_export:
                members.append({'sheet_id': sid,
                                'unique_id': sdata.get('unique_id', ''),
                                'number': sdata.get('number', ''),
                                'name': sdata.get('name', ''),
                                'collection': sdata.get('collection', ''),
                                'revision': sdata.get('current_revision', ''),
                                'revision_on_sheet': sdata.get('current_revision', '')})
        set_last_profile(self._export_profile_name)
        self._capture_export_state()
        self._dispatch('export', {'jobs': jobs, 'root': self._resolved_export_root(),
                                  'policy': settings['existing_policy'], 'options': options,
                                  'report_csv': settings['report_csv'], 'open_folder': settings['open_folder'],
                                  'profile': self._export_profile_name,
                                  'issue': settings['issue_options'],
                                  'members': members})
