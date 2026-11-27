# -*- coding: utf-8 -*-
import os
import json
import clr
clr.AddReference('PresentationFramework')
clr.AddReference('PresentationCore')

from pyrevit import script  # Must precede wpf.
import wpf
from System.Windows import MessageBox, MessageBoxButton, Visibility
from System.Windows.Controls import ContextMenu, MenuItem, Separator
from System.Windows.Input import Cursors, Mouse
from System.Collections.ObjectModel import ObservableCollection
from bainona.ids import id_int
from bainona.wpf import OABaseWindow
from bainona.grid_ticks import enable_range_tick
from bainona.links import (collect_nested_placements, transform_angle_degrees,
                           is_reflected, site_transforms, link_doc_for_type,
                           project_location_transform)

from Autodesk.Revit.DB import FilteredElementCollector, RevitLinkType, RevitLinkInstance, Element

PATH_XAML = os.path.join(os.path.dirname(__file__), 'SyncLinkCoordsUI.xaml')

# Grid columns are identified by their header text: x:Name on a DataGridColumn
# is not reliable under wpf.LoadComponent. The right-click menu can show or hide
# every column except "Sync". "Via (parent link)" and "Parent Site" exist for
# nested sources only, so they stay hidden for a top-level source whatever the
# menu says.
ALWAYS_SHOWN_COLUMNS = ('Sync',)
NESTED_ONLY_COLUMNS = ('Via (parent link)', 'Parent Site')
DEFAULT_HIDDEN_COLUMNS = ('Instance Identifier', 'E/W (ft)', 'N/S (ft)')
COLUMNS_FILE = 'sync_link_coords_columns.json'

# Revit appends ' : location <SiteName>' to the display name of a link instance
# only when that instance is associated with a saved shared site.
SITE_MARKER = ' : location '
NOT_SHARED = '<Not Shared>'
UNKNOWN_SITE = '?'              # the sites of that file could not be read
SITE_CHAIN_SEP = ' > '

# A placement "sits on" a saved site when its transform equals that site's
# link -> host transform: origin within ~3 mm, axes within ~0.006 degrees.
SITE_ORIGIN_TOL = 0.01
SITE_BASIS_TOL = 1e-4


def _site_name(display_name):
    """Saved shared-site name out of an instance display name, or '<Not Shared>'."""
    if display_name and SITE_MARKER in display_name:
        return display_name.split(SITE_MARKER)[-1].strip() or NOT_SHARED
    return NOT_SHARED


def _same_placement(a, b):
    """True when two link -> host transforms put the link in the same place."""
    if is_reflected(a) != is_reflected(b):
        return False
    if a.Origin.DistanceTo(b.Origin) > SITE_ORIGIN_TOL:
        return False
    return (a.BasisX.IsAlmostEqualTo(b.BasisX, SITE_BASIS_TOL)
            and a.BasisY.IsAlmostEqualTo(b.BasisY, SITE_BASIS_TOL)
            and a.BasisZ.IsAlmostEqualTo(b.BasisZ, SITE_BASIS_TOL))


def _resolve_site(display_name, transform, sites):
    """
    Saved site a placement belongs to.

    The instance-name suffix wins. An instance Revit does not associate with a
    site reads '<Not Shared>' however it was placed (Link to All Sites
    placements do), so the placement is then compared with every saved site of
    the source file and the matching site name(s) are returned.
    """
    named = _site_name(display_name)
    if named != NOT_SHARED or transform is None:
        return named
    matches = [name for name, site_t in sites if _same_placement(transform, site_t)]
    return ', '.join(matches) if matches else NOT_SHARED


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


def _describe_shared(host_loc, transform):
    """
    (E/W, N/S, Elev) display strings: where the origin of a link -> host
    transform lands in the host's shared coordinates. `host_loc` is the host's
    project -> shared Transform.
    """
    if host_loc is None or transform is None:
        return ('?', '?', '?')
    try:
        p = host_loc.OfPoint(transform.Origin)
        return ('{0:.3f}'.format(p.X), '{0:.3f}'.format(p.Y), '{0:.3f}'.format(p.Z))
    except Exception:
        return ('?', '?', '?')


def _frame_signature(transform):
    """Hashable fingerprint of a transform's origin and axes (rounded to 1e-5)."""
    return tuple(round(v, 5) for v in (
        transform.Origin.X, transform.Origin.Y, transform.Origin.Z,
        transform.BasisX.X, transform.BasisX.Y, transform.BasisX.Z,
        transform.BasisY.X, transform.BasisY.Y, transform.BasisY.Z,
        transform.BasisZ.X, transform.BasisZ.Y, transform.BasisZ.Z))


def _copy_key(p):
    """
    Placements with the same key are ONE nested link seen through different
    copies of its parent: same parent link type, same position inside the parent
    file. A tower linked twice in the federated model gives every apartment in it
    two host instances with the same key. A placement whose parent could not be
    identified keeps a key of its own and is never treated as a copy.
    """
    # The pre-v2.7 lib (kept in memory by a Reload) has no `doc` and 4-tuple hops.
    hops = (getattr(p, 'hops', None) or ()) if hasattr(p, 'doc') else ()
    if not hops:
        return ('alone', p.leaf_id)
    last = hops[-1]
    try:
        return (last.key, _frame_signature(last.local))
    except Exception:
        return ('alone', p.leaf_id)


def _on_saved_site(transform, sites):
    """True when a link -> host transform equals one of the saved sites' transforms."""
    if transform is None:
        return False
    for name, site_t in sites:
        if _same_placement(transform, site_t):
            return True
    return False


def _hop_site_name(label, local, sites):
    """Site one hop sits on: name suffix, else geometry; '?' when sites is None."""
    named = _site_name(label)
    if named != NOT_SHARED:
        return named
    if sites is None:
        return UNKNOWN_SITE
    return _resolve_site(label, local, sites)


class LinkInstanceData(object):
    """Wrapper class for the DataGrid to track selection state."""
    def __init__(self, element_id, name, site, via='', x='', y='', z='', angle='',
                 placement=None, parent_site='', east='', north='', elev=''):
        self.Id = element_id
        self.Name = name
        self.Site = site
        self.ParentSite = parent_site
        self.Via = via
        self.X = x
        self.Y = y
        self.Z = z
        self.Angle = angle
        self.East = east
        self.North = north
        self.Elev = elev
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
        enable_range_tick(self.UI_instances_grid, lambda item: item.IsSelected,
                          self._set_instance_ticks)

        self._top_sources = []
        self._nested_scan = None        # (placements, notes), filled on first tick
        self._nested_trace = []         # one line per document the scan read
        self._nested_caption = self.UI_chk_nested.Content
        self._site_cache = {}           # source key -> (sites, problem text)
        self._hop_cache = {}            # NestedHop.key -> sites, or None
        self._host_loc = None           # host project -> shared Transform
        self._host_loc_read = False

        self._nested_columns_on = False     # a nested source is selected
        self._show_copies = False           # list copies of a placement too (session only)
        self._copies_item = None            # the menu item that toggles it
        self._hidden_columns = self._load_hidden_columns()
        self._column_items = {}             # header -> MenuItem
        self._build_column_menu()
        self._apply_column_visibility()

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
            ArchSource(Element.Name.GetValue(lt) or '', ('top', id_int(lt.Id)),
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
            distinct = len(set(_copy_key(m) for m in members))
            copies = len(members) - distinct
            base = '{0}  (nested, {1} placement{2}{3})'.format(
                members[0].type_name, distinct, '' if distinct == 1 else 's',
                ', {0} duplicate{1}'.format(copies, '' if copies == 1 else 's') if copies else '')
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
            self._show_nested_columns(False)
            self.UI_status_label.Text = "Waiting for link selection..."
            return

        if selected.is_nested:
            self._show_nested_columns(True)
            self._load_nested_rows(selected)
        else:
            self._show_nested_columns(False)
            self._load_top_level_rows(selected)

    def _show_nested_columns(self, visible):
        self._nested_columns_on = visible
        for header in NESTED_ONLY_COLUMNS:
            item = self._column_items.get(header)
            if item is not None:
                item.IsEnabled = visible
        if self._copies_item is not None:
            self._copies_item.IsEnabled = visible
        self._apply_column_visibility()

    # =========================================================================
    # COLUMN MENU  (right-click anywhere on the grid)
    # =========================================================================
    def _toggleable_columns(self):
        return [c for c in self.UI_instances_grid.Columns
                if str(c.Header) not in ALWAYS_SHOWN_COLUMNS]

    def _columns_path(self):
        appdata = os.environ.get('APPDATA')
        if not appdata:
            return None
        return os.path.join(appdata, 'Bainona', COLUMNS_FILE)

    def _load_hidden_columns(self):
        """Headers hidden last time; the defaults when nothing usable is saved."""
        try:
            path = self._columns_path()
            if path and os.path.isfile(path):
                with open(path, 'r') as f:
                    hidden = json.load(f).get('hidden')
                if isinstance(hidden, list):
                    return set(str(h) for h in hidden)
        except Exception:
            pass    # a convenience restore, never a hard requirement
        return set(DEFAULT_HIDDEN_COLUMNS)

    def _save_hidden_columns(self):
        try:
            path = self._columns_path()
            if not path:
                return
            folder = os.path.dirname(path)
            if not os.path.isdir(folder):
                os.makedirs(folder)
            with open(path, 'w') as f:
                json.dump({'version': 1, 'hidden': sorted(self._hidden_columns)}, f, indent=2)
        except Exception:
            pass    # the choice still applies for this session

    def _build_column_menu(self):
        menu = ContextMenu()
        for col in self._toggleable_columns():
            header = str(col.Header)
            nested_only = header in NESTED_ONLY_COLUMNS
            item = MenuItem()
            item.Header = header + '   (nested only)' if nested_only else header
            item.Tag = header
            item.IsCheckable = True
            item.IsChecked = header not in self._hidden_columns
            item.IsEnabled = (not nested_only) or self._nested_columns_on
            item.StaysOpenOnClick = True
            item.Click += self.UIe_column_menu_click
            self._column_items[header] = item
            menu.Items.Add(item)

        menu.Items.Add(Separator())
        show_all = MenuItem()
        show_all.Header = 'Show all columns'
        show_all.Click += self.UIe_columns_show_all
        menu.Items.Add(show_all)
        reset = MenuItem()
        reset.Header = 'Reset to default'
        reset.Click += self.UIe_columns_reset
        menu.Items.Add(reset)

        menu.Items.Add(Separator())
        copies = MenuItem()
        copies.Header = 'Show duplicate placements   (nested only)'
        copies.ToolTip = ('A nested link seen through another copy of its parent link, e.g. a '
                          'tower linked twice. Hidden by default; shown unticked.')
        copies.IsCheckable = True
        copies.IsChecked = self._show_copies
        copies.IsEnabled = self._nested_columns_on
        copies.StaysOpenOnClick = True
        copies.Click += self.UIe_show_copies_click
        self._copies_item = copies
        menu.Items.Add(copies)

        self.UI_instances_grid.ContextMenu = menu

    def _apply_column_visibility(self):
        for col in self._toggleable_columns():
            header = str(col.Header)
            show = header not in self._hidden_columns
            if header in NESTED_ONLY_COLUMNS and not self._nested_columns_on:
                show = False
            col.Visibility = Visibility.Visible if show else Visibility.Collapsed

    def _set_hidden_columns(self, hidden):
        self._hidden_columns = set(hidden)
        for header, item in self._column_items.items():
            item.IsChecked = header not in self._hidden_columns
        self._apply_column_visibility()
        self._save_hidden_columns()

    def UIe_column_menu_click(self, sender, e):
        header = str(sender.Tag)
        if sender.IsChecked:
            self._hidden_columns.discard(header)
        else:
            self._hidden_columns.add(header)
        self._apply_column_visibility()
        self._save_hidden_columns()

    def UIe_columns_show_all(self, sender, e):
        self._set_hidden_columns(())

    def UIe_columns_reset(self, sender, e):
        self._set_hidden_columns(DEFAULT_HIDDEN_COLUMNS)

    def UIe_show_copies_click(self, sender, e):
        """Show or hide the duplicate placements; ticks the user made are kept."""
        self._show_copies = bool(sender.IsChecked)
        selected = self.UI_combo_arch.SelectedItem
        if selected is None or not selected.is_nested:
            return
        ticks = dict((item.Id, item.IsSelected) for item in self._instance_collection)
        self._instance_collection.Clear()
        self._load_nested_rows(selected, ticks)

    def _host_location(self):
        """The host's project -> shared Transform, or None when it cannot be read."""
        if not self._host_loc_read:
            self._host_loc_read = True
            try:
                self._host_loc = project_location_transform(self.doc.ActiveProjectLocation)
            except Exception:
                self._host_loc = None
        return self._host_loc

    def _hop_sites(self, hop):
        """
        Saved sites of the file `hop` places, as placements INSIDE the file that
        owns the hop: [(name, Transform)], or None when either document is not
        loaded or its sites cannot be read. Cached per document pair.
        """
        if hop.key in self._hop_cache:
            return self._hop_cache[hop.key]

        sites = None
        try:
            if hop.owner_doc is not None and hop.child_doc is not None:
                sites = site_transforms(hop.owner_doc, hop.child_doc)[0]
        except Exception:
            sites = None
        self._hop_cache[hop.key] = sites
        return sites

    def _nested_sites(self, p, host_sites):
        """
        (parent site text, nested file's site) for one nested placement.

        Each link on the way down is compared with the saved sites of the file
        it places, using its OWN transform inside its owner. That does not depend
        on how the links above it are placed, so a nested file standing on a
        saved site reads that site's name even when the parent sits on a
        different tower. Falls back to comparing the host-level placement with
        the sites as seen from this model (v2.5) when the hops cannot be read.
        """
        names = []
        # The pre-v2.7 lib (kept in memory by a Reload) has no `doc` and 4-tuple hops.
        hops = (getattr(p, 'hops', None) or ()) if hasattr(p, 'doc') else ()
        for hop in hops:
            names.append(_hop_site_name(hop.label, hop.local, self._hop_sites(hop)))

        leaf = names[-1] if names else UNKNOWN_SITE
        if leaf in (NOT_SHARED, UNKNOWN_SITE):
            composed = _resolve_site(p.display_name or '', p.transform, host_sites)
            if composed != NOT_SHARED:
                leaf = composed
        return (SITE_CHAIN_SEP.join(names[:-1]), leaf)

    def _saved_sites(self, selected):
        """
        ([(site name, link -> host Transform)], problem text) for the selected
        Arch file. Read-only; cached per source. The problem text is '' unless
        the file's sites could not be read.
        """
        if selected.key in self._site_cache:
            return self._site_cache[selected.key]

        sites = []
        problem = ''
        try:
            if selected.is_nested:
                ar_doc = None
                for p in selected.placements:
                    ar_doc = getattr(p, 'doc', None)
                    if ar_doc is not None:
                        break
            else:
                ar_doc = link_doc_for_type(self.doc, selected.type_id)
            if ar_doc is None:
                problem = 'The file is not open, so its saved sites cannot be read.'
            else:
                sites, errors = site_transforms(self.doc, ar_doc)
                if errors:
                    problem = 'Could not read site(s): {0}'.format(
                        '; '.join('{0} ({1})'.format(n, m) for n, m in errors))
        except Exception as ex:
            problem = 'Could not read the saved sites: {0}'.format(str(ex))

        self._site_cache[selected.key] = (sites, problem)
        return self._site_cache[selected.key]

    @staticmethod
    def _sites_tooltip(sites, problem, host_loc):
        """Hover text listing the file's saved sites in the same units as the grid."""
        lines = []
        if problem:
            lines.append(problem)
        if sites:
            lines.append('Saved sites in this file -- shared E/W, N/S, Elev (ft)  |  '
                         'as host placements X, Y, Z (ft), angle:')
            for name, site_t in sites:
                lines.append('  {0}:  {1}  |  {2}'.format(
                    name,
                    ',  '.join(_describe_shared(host_loc, site_t)),
                    ',  '.join(_describe_transform(site_t))))
        elif not problem:
            lines.append('This file has no saved shared sites.')
        return lines

    @staticmethod
    def _status_tooltip(site_lines, note_lines, max_notes=8):
        """Saved sites first, then the scan notes (capped -- there can be 100+)."""
        lines = list(site_lines)
        if note_lines:
            if lines:
                lines.append('')
            lines.extend(note_lines[:max_notes])
            if len(note_lines) > max_notes:
                lines.append('... {0} more note(s)'.format(len(note_lines) - max_notes))
        return '\n'.join(lines) if lines else None

    def _load_top_level_rows(self, selected):
        # Find all instances belonging to the selected Link Type
        instances = FilteredElementCollector(self.doc).OfClass(RevitLinkInstance).ToElements()
        arch_instances = [inst for inst in instances if inst.GetTypeId() == selected.type_id]

        sites, problem = self._saved_sites(selected)
        host_loc = self._host_location()
        on_site = 0
        for inst in arch_instances:
            name = Element.Name.GetValue(inst) or ''
            try:
                transform = inst.GetTotalTransform()
            except Exception:
                transform = None
            if transform is not None:
                x, y, z, angle = _describe_transform(transform)
            else:
                x, y, z, angle = ('?', '?', '?', '?')
            east, north, elev = _describe_shared(host_loc, transform)
            site = _resolve_site(name, transform, sites)
            if site != NOT_SHARED:
                on_site += 1
            self._instance_collection.Add(LinkInstanceData(
                id_int(inst.Id), name, site, x=x, y=y, z=z, angle=angle,
                east=east, north=north, elev=elev))

        self.UI_status_label.Text = "Found {} instance(s), {} on a saved site.".format(
            len(arch_instances), on_site)
        self.UI_status_label.ToolTip = self._status_tooltip(
            self._sites_tooltip(sites, problem, host_loc), [])

    @staticmethod
    def _duplicate_ids(placements, sites):
        """
        Host ids of the placements that are copies of another one.

        A nested link has the same position inside its parent file whichever
        copy of the parent carries it, so a parent linked twice (a tower copied
        in the federated model) lists every nested link twice. One placement per
        position is kept: the one sitting on a saved site, else the lowest
        element id (the older link instance).
        """
        groups = {}
        for p in placements:
            groups.setdefault(_copy_key(p), []).append(p)

        copies = set()
        for members in groups.values():
            if len(members) < 2:
                continue
            members.sort(key=lambda m: m.leaf_id)
            keep = members[0]
            for m in members:
                if _on_saved_site(m.transform, sites):
                    keep = m
                    break
            copies.update(m.leaf_id for m in members if m is not keep)
        return copies

    def _load_nested_rows(self, selected, ticks=None):
        """
        Fill the grid for a nested source. `ticks` ({host id: bool}) restores the
        user's Sync ticks when the rows are rebuilt; a duplicate starts unticked.
        """
        sites, problem = self._saved_sites(selected)
        host_loc = self._host_location()
        copy_ids = self._duplicate_ids(selected.placements, sites)
        on_site = 0
        shown = 0
        old_lib = False         # a Reload keeps the previous lib/ in memory
        no_parent = 0
        for p in selected.placements:
            is_copy = p.leaf_id in copy_ids
            if is_copy and not self._show_copies:
                continue
            x, y, z, angle = _describe_transform(p.transform)
            east, north, elev = _describe_shared(host_loc, p.transform)
            if not hasattr(p, 'doc'):
                old_lib = True
            elif not p.hops:
                no_parent += 1
            parent_site, site = self._nested_sites(p, sites)
            if site not in (NOT_SHARED, UNKNOWN_SITE):
                on_site += 1
            item = LinkInstanceData(
                p.leaf_id, p.display_name or '',
                site + '  [duplicate]' if is_copy else site, via=p.via,
                x=x, y=y, z=z, angle=angle, placement=p,
                parent_site=parent_site, east=east, north=north, elev=elev)
            item.IsSelected = (ticks or {}).get(p.leaf_id, not is_copy)
            self._instance_collection.Add(item)
            shown += 1

        notes = self._nested_scan[1] if self._nested_scan else []
        text = "Found {0} nested placement(s), {1} matched to a saved site.".format(
            shown, on_site)
        if copy_ids:
            text += (" {0} duplicate(s) shown, unticked.".format(len(copy_ids))
                     if self._show_copies else
                     " {0} duplicate(s) hidden.".format(len(copy_ids)))
        if old_lib:
            text += " Restart Revit fully -- the old nested scan is still loaded."
        elif no_parent:
            text += " {0} placement(s) have no identified parent link.".format(no_parent)
        if notes:
            text += " {0} note(s) - hover; deletion of surplus MEP placements will be skipped.".format(len(notes))
        self.UI_status_label.Text = text

        key_lines = [
            'Parent Site = saved site each parent link sits on. Shared Site = saved site of the',
            'nested file, read from the nested link\'s own placement inside its parent.',
            'E/W, N/S, Elev = where the nested file\'s origin lands in this model\'s shared coordinates.',
        ]
        if copy_ids:
            key_lines.extend([
                'Duplicate = the same nested link at the same position inside its parent link, seen',
                'through another copy of that parent (e.g. a tower linked twice). One placement per',
                'position is listed. Right-click the grid > Show duplicate placements to list the rest.',
            ])
        key_lines.extend(t for t in self._nested_trace
                         if t.startswith('nested placements') or ' link instance(s) in this model' in t)
        key_lines.append('')
        self.UI_status_label.ToolTip = self._status_tooltip(
            key_lines + self._sites_tooltip(sites, problem, host_loc),
            [msg for kind, msg in notes])

    # =========================================================================
    # EXECUTION
    # =========================================================================
    def UIe_btn_sync(self, sender, e):
        mep_type = self.UI_combo_mep.SelectedItem
        arch_source = self.UI_combo_arch.SelectedItem

        if not mep_type or arch_source is None:
            MessageBox.Show("Please select both an MEP Link and an Arch Link.", "BEC", MessageBoxButton.OK)
            return

        if arch_source.type_id == mep_type.Id:
            self.UI_status_label.Text = "The MEP target and Arch source must be different link types."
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

    def UIe_btn_copy_site_names(self, sender, e):
        """
        Run in the MEP file itself: script.py creates, in THIS file, the AR site
        names it is missing. Names only -- Sync Coordinates from the federated
        later publishes each site's real position. The MEP combo is not used.
        """
        arch_source = self.UI_combo_arch.SelectedItem
        if arch_source is None or arch_source.is_nested:
            MessageBox.Show(
                "Pick the AR link (a link placed directly in this file) in the "
                "right combo box first.", "BEC", MessageBoxButton.OK)
            return
        self.result_params = {
            'action': 'copy_site_names',
            'arch_type_id': arch_source.type_id,
        }
        self.Close()

    def _set_instance_ticks(self, items, value):
        for item in items:
            item.IsSelected = value
        self.UI_instances_grid.Items.Refresh()

    def UIe_inst_checkbox_click(self, sender, e):
        """Propagates check/uncheck to all currently highlighted rows."""
        item = sender.DataContext
        if not item:
            return
        selected_items = list(self.UI_instances_grid.SelectedItems)
        if item in selected_items and len(selected_items) > 1:
            self._set_instance_ticks(selected_items, bool(sender.IsChecked))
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
