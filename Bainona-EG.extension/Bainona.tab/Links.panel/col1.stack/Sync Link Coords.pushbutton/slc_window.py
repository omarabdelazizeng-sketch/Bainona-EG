# -*- coding: utf-8 -*-
import os
import clr
clr.AddReference('PresentationFramework')
clr.AddReference('PresentationCore')

import wpf
from System.Windows import MessageBox, MessageBoxButton, Visibility
from System.Windows.Input import Cursors, Mouse
from System.Collections.ObjectModel import ObservableCollection
from bainona.wpf import OABaseWindow
from bainona.links import collect_nested_placements, transform_angle_degrees, is_reflected

from Autodesk.Revit.DB import FilteredElementCollector, RevitLinkType, RevitLinkInstance, Element

PATH_XAML = os.path.join(os.path.dirname(__file__), 'SyncLinkCoordsUI.xaml')

# Position of the "Via (parent link)" column in the grid. Toggled by index:
# x:Name on a DataGridColumn is not reliable under wpf.LoadComponent.
COL_VIA = 1

# Revit appends ' : location <SiteName>' to the display name of a link instance
# only when that instance is associated with a saved shared site.
SITE_MARKER = ' : location '
NOT_SHARED = '<Not Shared>'


def _site_name(display_name):
    """Saved shared-site name out of an instance display name, or '<Not Shared>'."""
    if display_name and SITE_MARKER in display_name:
        return display_name.split(SITE_MARKER)[-1].strip() or NOT_SHARED
    return NOT_SHARED


def _describe_transform(transform):
    """(x, y, z, angle) display strings for a link -> host transform."""
    try:
        angle = '{0:.2f}'.format(transform_angle_degrees(transform))
        if is_reflected(transform):
            angle += ' (M)'
        return ('{0:.3f}'.format(transform.Origin.X),
                '{0:.3f}'.format(transform.Origin.Y),
                '{0:.3f}'.format(transform.Origin.Z),
                angle)
    except Exception:
        return ('?', '?', '?', '?')


class LinkInstanceData(object):
    """Wrapper class for the DataGrid to track selection state."""
    def __init__(self, element_id, name, via='', x='', y='', z='', angle='', placement=None):
        self.Id = element_id
        self.Name = name
        self.Site = _site_name(name)
        self.Via = via
        self.X = x
        self.Y = y
        self.Z = z
        self.Angle = angle
        self.Placement = placement      # NestedPlacement, or None for a top-level instance
        self.IsSelected = True


class ArchSource(object):
    """
    One entry in the Arch combo: either a top-level link type, or a nested link
    FILE (all of its placements, however many projects nest it).
    """
    def __init__(self, name, key, type_id=None, placements=None):
        self.Name = name
        self.key = key
        self.type_id = type_id
        self.placements = placements

    @property
    def is_nested(self):
        return self.placements is not None


class OA_SyncLinkCoordsWindow(OABaseWindow):
    def __init__(self, doc):
        wpf.LoadComponent(self, PATH_XAML)
        super(OA_SyncLinkCoordsWindow, self).__init__()   # injects OAStyles
        self.doc = doc
        self.result_params = None
        self._instance_collection = ObservableCollection[LinkInstanceData]()
        self.UI_instances_grid.ItemsSource = self._instance_collection

        self._top_sources = []
        self._nested_scan = None        # (placements, notes), filled on first tick
        self._nested_trace = []         # one line per document the scan read
        self._nested_caption = self.UI_chk_nested.Content

        self._load_link_types()

    # =========================================================================
    # SETUP & LOAD
    # =========================================================================
    def _load_link_types(self):
        """Finds all loaded RevitLinkTypes to populate the comboboxes."""
        link_types = FilteredElementCollector(self.doc).OfClass(RevitLinkType).ToElements()
        valid_types = [lt for lt in link_types if not lt.IsNestedLink]

        # Sort alphabetically by name
        valid_types.sort(key=lambda x: Element.Name.GetValue(x) or '')

        # The MEP combo is the TARGET and stays top-level only: Revit cannot
        # move or create an instance of a link that lives inside another link.
        self.UI_combo_mep.ItemsSource = valid_types

        self._top_sources = [
            ArchSource(Element.Name.GetValue(lt) or '', ('top', lt.Id.IntegerValue),
                       type_id=lt.Id)
            for lt in valid_types
        ]
        self.UI_combo_arch.ItemsSource = self._top_sources

    def _ensure_nested_scan(self):
        """Walk the links inside every loaded link, once. Read-only."""
        if self._nested_scan is None:
            Mouse.OverrideCursor = Cursors.Wait
            try:
                self._nested_scan = collect_nested_placements(
                    self.doc, trace=self._nested_trace)
            finally:
                Mouse.OverrideCursor = None
        return self._nested_scan

    def _nested_sources(self):
        """One ArchSource per nested link FILE, with every placement of it."""
        placements, notes = self._ensure_nested_scan()

        groups = {}
        order = []
        for p in placements:
            if p.group_key not in groups:
                groups[p.group_key] = []
                order.append(p.group_key)
            groups[p.group_key].append(p)

        sources = []
        seen_names = {}
        for gk in order:
            members = groups[gk]
            base = '{0}  (nested, {1} placement{2})'.format(
                members[0].type_name, len(members), '' if len(members) == 1 else 's')
            # Two different files can share a link name; keep the entries apart.
            count = seen_names.get(base, 0) + 1
            seen_names[base] = count
            name = base if count == 1 else '{0} #{1}'.format(base, count)
            sources.append(ArchSource(name, ('nested', gk), placements=members))

        sources.sort(key=lambda s: s.Name.lower())
        return sources

    def _rebuild_arch_sources(self):
        """Rebuild the Arch combo for the current checkbox state."""
        previous = self.UI_combo_arch.SelectedItem
        previous_key = previous.key if previous is not None else None

        sources = list(self._top_sources)
        show_nested = bool(self.UI_chk_nested.IsChecked)
        if show_nested:
            sources.extend(self._nested_sources())

        # Assigning ItemsSource drops the selection, which clears the grid.
        self.UI_combo_arch.ItemsSource = sources
        if previous_key is not None:
            for s in sources:
                if s.key == previous_key:
                    self.UI_combo_arch.SelectedItem = s
                    break

        if show_nested:
            self._nested_count = len(sources) - len(self._top_sources)
            # The Arch list changes silently when a source is already selected,
            # so say how many nested files were found next to the checkbox.
            self.UI_chk_nested.Content = '{0} - {1} found'.format(
                self._nested_caption, self._nested_count)
            self._report_nested_status(self._nested_count)
        else:
            self._nested_count = 0
            self.UI_chk_nested.Content = self._nested_caption
            self.UI_status_label.ToolTip = None
            if self.UI_combo_arch.SelectedItem is None:
                self.UI_status_label.Text = "Waiting for link selection..."

    def _show_nested_diagnostics(self):
        """Explain an empty nested list: what the scan actually read."""
        placements, notes = self._nested_scan
        lines = ['No nested links were found.', '', 'What the scan read:']
        lines.extend('  ' + t for t in self._nested_trace[:14])
        if len(self._nested_trace) > 14:
            lines.append('  ... {0} more'.format(len(self._nested_trace) - 14))
        if notes:
            lines.append('')
            lines.append('Notes:')
            lines.extend('  ' + msg for kind, msg in notes[:6])
            if len(notes) > 6:
                lines.append('  ... {0} more'.format(len(notes) - 6))
        MessageBox.Show('\n'.join(lines), 'BEC - nested links', MessageBoxButton.OK)

    def _report_nested_status(self, file_count):
        # With a source selected, the status line belongs to that selection.
        if self.UI_combo_arch.SelectedItem is not None:
            return
        placements, notes = self._nested_scan
        text = 'Nested links: {0} placement(s) in {1} file(s).'.format(
            len(placements), file_count)
        if notes:
            text += ' {0} note(s) - hover for details; list may be incomplete.'.format(len(notes))
        self.UI_status_label.Text = text
        self.UI_status_label.ToolTip = (
            '\n'.join(msg for kind, msg in notes) if notes else None)

    # =========================================================================
    # EVENT HANDLERS
    # =========================================================================
    def UIe_nested_toggled(self, sender, e):
        try:
            first_scan = self._nested_scan is None and bool(self.UI_chk_nested.IsChecked)
            self._rebuild_arch_sources()
            if first_scan and self._nested_count == 0:
                self._show_nested_diagnostics()
        except Exception as ex:
            self.UI_chk_nested.IsChecked = False
            self.UI_chk_nested.Content = self._nested_caption
            self.UI_combo_arch.ItemsSource = self._top_sources
            MessageBox.Show(
                "Could not read the nested links:\n\n{0}".format(str(ex)),
                "BEC", MessageBoxButton.OK)

    def UIe_arch_link_changed(self, sender, e):
        """Triggers when the user selects a source Arch link. Loads its instances."""
        self._instance_collection.Clear()
        selected = self.UI_combo_arch.SelectedItem

        if selected is None:
            self.UI_instances_grid.Columns[COL_VIA].Visibility = Visibility.Collapsed
            self.UI_status_label.Text = "Waiting for link selection..."
            return

        if selected.is_nested:
            self.UI_instances_grid.Columns[COL_VIA].Visibility = Visibility.Visible
            self._load_nested_rows(selected)
        else:
            self.UI_instances_grid.Columns[COL_VIA].Visibility = Visibility.Collapsed
            self._load_top_level_rows(selected)

    def _load_top_level_rows(self, selected):
        # Find all instances belonging to the selected Link Type
        instances = FilteredElementCollector(self.doc).OfClass(RevitLinkInstance).ToElements()
        arch_instances = [inst for inst in instances if inst.GetTypeId() == selected.type_id]

        for inst in arch_instances:
            try:
                x, y, z, angle = _describe_transform(inst.GetTotalTransform())
            except Exception:
                x, y, z, angle = ('?', '?', '?', '?')
            # The display name carries the shared site name; LinkInstanceData parses it
            self._instance_collection.Add(LinkInstanceData(
                inst.Id.IntegerValue, Element.Name.GetValue(inst) or '',
                x=x, y=y, z=z, angle=angle))

        self.UI_status_label.Text = "Found {} instance(s) with shared coordinates.".format(len(arch_instances))
        self.UI_status_label.ToolTip = None

    def _load_nested_rows(self, selected):
        for p in selected.placements:
            x, y, z, angle = _describe_transform(p.transform)
            self._instance_collection.Add(LinkInstanceData(
                p.leaf_id, p.display_name or '', via=p.via,
                x=x, y=y, z=z, angle=angle, placement=p))

        notes = self._nested_scan[1] if self._nested_scan else []
        text = "Found {} nested placement(s) (positions composed through the parent link).".format(
            len(selected.placements))
        if notes:
            text += " {} note(s) - hover; deletion of surplus MEP placements will be skipped.".format(len(notes))
        self.UI_status_label.Text = text
        self.UI_status_label.ToolTip = (
            '\n'.join(msg for kind, msg in notes) if notes else None)

    # =========================================================================
    # EXECUTION
    # =========================================================================
    def UIe_btn_sync(self, sender, e):
        mep_type = self.UI_combo_mep.SelectedItem
        arch_source = self.UI_combo_arch.SelectedItem

        if not mep_type or arch_source is None:
            MessageBox.Show("Please select both an MEP Link and an Arch Link.", "BEC", MessageBoxButton.OK)
            return

        selected_instances = [item for item in self._instance_collection if item.IsSelected]

        if not selected_instances:
            MessageBox.Show("Please select at least one shared coordinate instance to sync.", "BEC", MessageBoxButton.OK)
            return

        # Pass the data back to script.py for the actual Revit API transaction
        if arch_source.is_nested:
            notes = self._nested_scan[1] if self._nested_scan else []
            self.result_params = {
                'mep_type_id': mep_type.Id,
                'arch_instance_ids': [],
                'arch_nested': [item.Placement for item in selected_instances],
                'arch_nested_unreadable': len(notes),
                'nested_notes': [msg for kind, msg in notes],
            }
        else:
            self.result_params = {
                'mep_type_id': mep_type.Id,
                'arch_instance_ids': [item.Id for item in selected_instances],
                'arch_nested': [],
                'arch_nested_unreadable': 0,
                'nested_notes': [],
            }
        self.Close()

    def UIe_inst_checkbox_click(self, sender, e):
        """Propagates check/uncheck to all currently highlighted rows."""
        item = sender.DataContext
        if not item:
            return
        selected_items = list(self.UI_instances_grid.SelectedItems)
        if item in selected_items and len(selected_items) > 1:
            new_state = sender.IsChecked
            for s_item in selected_items:
                if s_item != item:
                    s_item.IsSelected = new_state
            self.UI_instances_grid.Items.Refresh()
            for s_item in selected_items:
                if s_item not in self.UI_instances_grid.SelectedItems:
                    self.UI_instances_grid.SelectedItems.Add(s_item)

    # =========================================================================
    # WINDOW CONTROLS
    # =========================================================================
    # UIe_header_drag, UIe_header_btn_close, UIe_header_btn_minimize,
    # and UIe_header_btn_maximize are inherited from OABaseWindow.

    def UIe_btn_cancel(self, sender, e):
        self.Close()
