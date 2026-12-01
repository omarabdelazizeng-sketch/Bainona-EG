# -*- coding: utf-8 -*-
"""Modal, detached Room Views editor. No Revit writes or transactions here."""
import io
import json
import math
import os

from pyrevit import script as pyscript
import clr
clr.AddReference('PresentationFramework')
clr.AddReference('PresentationCore')
clr.AddReference('WindowsBase')
import wpf
from System import TimeSpan
from System.Collections.ObjectModel import ObservableCollection
from System.Windows.Controls import ComboBox
from System.Windows.Input import Keyboard, ModifierKeys
from System.Windows.Threading import DispatcherTimer

from bainona.wpf import OABaseWindow
from bainona.grid_ticks import enable_range_tick
from bainona import room_views_logic as logic
from bainona.name_tokens import text_type

SCALES = [1, 2, 5, 10, 20, 25, 50, 75, 100, 125, 200, 250, 500]


class Choice(object):
    def __init__(self, key, label, phase_id=None, level_id=None,
                 family=None, valid_hosts=None, type_name=None, type_id=None):
        self.key, self.label = key, label
        self.phase_id, self.level_id = phase_id, level_id
        # Callout types: view family code, host plan ids Revit accepts, raw type name.
        self.family, self.valid_hosts, self.type_name = family, valid_hosts, type_name
        # Host plans: the plan's own ViewFamilyType id.
        self.type_id = type_id


class RoomRow(object):
    def __init__(self, data):
        self.data = data
        self.Number, self.Name, self.Level = data['number'], data['name'], data['level']
        self.Area = '{0:.2f}'.format(data['area'] * 0.09290304)
        self.CanSelect = data['placed'] and data['area'] > 0
        self.Placement = 'Placed' if data['placed'] else 'Unplaced'
        self.Tooltip = '' if self.CanSelect else 'Room is not placed'
        self.IsSelected = False


class HostRow(object):
    def __init__(self, key, label, options, selected=None):
        self.key, self.label, self.options = key, label, options
        self.selected = next((p for p in options if p.key == selected), options[0] if options else None)


def _settings_path():
    return os.path.join(os.environ.get('APPDATA', os.path.expanduser('~')), 'Bainona', 'room_views.json')


class OA_RoomViewsWindow(OABaseWindow):
    def __init__(self, rooms, phases, levels, plans, types, templates, existing, phase_id):
        self._ready = False
        self.result_action, self.result_payload = None, None
        self._rooms, self._phases, self._levels = rooms, phases, levels
        self._plans, self._types, self._templates = plans, types, templates
        self._existing, self._hosts, self._anchor = existing, [], None
        self._host_choices = {}
        self._callout_restored = False
        self._filter_pending = False
        self._collection = ObservableCollection[RoomRow]()
        self._timer = DispatcherTimer()
        self._timer.Interval = TimeSpan.FromMilliseconds(250)
        self._timer.Tick += self.UIe_debounce
        wpf.LoadComponent(self, os.path.join(os.path.dirname(__file__), 'RoomViewsUI.xaml'))
        super(OA_RoomViewsWindow, self).__init__()
        self.UI_rooms.ItemsSource = self._collection
        enable_range_tick(self.UI_rooms, lambda row: row.IsSelected,
                          self._set_room_ticks, can_tick=lambda row: row.CanSelect)
        self.UI_phase.ItemsSource = phases
        self.UI_phase.SelectedItem = next((p for p in phases if p.key == phase_id), phases[-1] if phases else None)
        self.UI_level.ItemsSource = ['All levels'] + [l.label for l in levels]
        self.UI_level.SelectedIndex = 0
        for kind in logic.KINDS:
            self._control(kind, 'type').ItemsSource = types[kind]
            self._control(kind, 'type').SelectedIndex = 0
            self._control(kind, 'scale').ItemsSource = SCALES
            self._control(kind, 'scale').SelectedItem = 50
            self._control(kind, 'template').ItemsSource = templates
            self._control(kind, 'template').SelectedIndex = 0
        for name, index in [('UI_crop', 0), ('UI_detail', 2), ('UI_align', 0), ('UI_labels', 0)]:
            getattr(self, name).SelectedIndex = index
        self._load_settings()
        self._ready = True
        self._filter_rooms()
        self._init_callout_type()

    def _control(self, kind, field):
        return getattr(self, 'UI_{0}_{1}'.format(kind, field))

    def _host_plans(self):
        return [h.selected for h in self._hosts if h.selected]

    def _init_callout_type(self):
        """Keep a restored callout type valid for the hosts; else pick the default."""
        control = self._control('callout', 'type')
        hosts = self._host_plans()
        host_ids = [p.key for p in hosts]
        if self._callout_restored and logic.callout_type_valid(control.SelectedItem, host_ids):
            return
        choice = logic.default_callout_type(self._types['callout'], host_ids,
                                            [p.type_id for p in hosts])
        if choice is not None:
            control.SelectedItem = choice
        self._update()

    def _phase_key(self):
        return self.UI_phase.SelectedItem.key if self.UI_phase.SelectedItem else None

    def _selected(self):
        return [r.data for r in self._rooms if r.IsSelected and r.CanSelect and r.data['phase_id'] == self._phase_key()]

    def _filter_rooms(self):
        self._collection.Clear()
        query = text_type(self.UI_search.Text).strip().lower()
        level = self.UI_level.SelectedItem
        for row in self._rooms:
            if row.data['phase_id'] != self._phase_key():
                continue
            if level and level != 'All levels' and row.Level != level:
                continue
            if query and query not in (row.Number + ' ' + row.Name).lower():
                continue
            self._collection.Add(row)
        self._anchor = None
        self._update_hosts()
        self._update()

    def _update_hosts(self):
        for row in self._hosts:
            if row.selected:
                self._host_choices[(self._phase_key(), row.key)] = row.selected.key
        selected = self._selected()
        level_ids = set(r['level_id'] for r in (selected or [r.data for r in self._rooms if r.data['phase_id'] == self._phase_key()]))
        self._hosts = []
        for level in self._levels:
            if level.key not in level_ids:
                continue
            options = [p for p in self._plans if p.level_id == level.key and p.phase_id == self._phase_key()]
            self._hosts.append(HostRow(level.key, level.label, options,
                                       self._host_choices.get((self._phase_key(), level.key))))
        self.UI_hosts.ItemsSource = self._hosts

    def _snapshot(self):
        settings = {}
        for kind in logic.KINDS:
            settings[kind] = {'enabled': bool(self._control(kind, 'enabled').IsChecked),
                              'pattern': text_type(self._control(kind, 'pattern').Text),
                              'type_id': self._control(kind, 'type').SelectedItem.key if self._control(kind, 'type').SelectedItem else None,
                              'template_id': self._control(kind, 'template').SelectedItem.key if self._control(kind, 'template').SelectedItem else -1,
                              'scale': self._control(kind, 'scale').SelectedItem}
        settings['crop'] = 'Room boundary' if self.UI_crop.SelectedIndex == 1 else 'Rectangle'
        settings['detail'] = ('Coarse', 'Medium', 'Fine')[max(0, self.UI_detail.SelectedIndex)]
        settings['align'] = 'Longest edge' if self.UI_align.SelectedIndex == 1 else 'Project north'
        settings['labels'] = ('Compass', 'Letters', 'Numbers')[max(0, self.UI_labels.SelectedIndex)]
        settings['directions'] = [i for i in range(4) if getattr(self, 'UI_dir{0}'.format(i)).IsChecked]
        for key, control in [('callout_offset', self.UI_callout_offset), ('side', self.UI_side),
                             ('top', self.UI_top), ('bottom', self.UI_bottom), ('section_offset', self.UI_section_offset)]:
            # Disabled groups do not block creation because of stale offsets.
            enabled = settings['callout' if key == 'callout_offset' else 'section' if key == 'section_offset' else 'elevation']['enabled']
            settings[key] = logic.nonnegative_mm(control.Text, key.replace('_', ' ').capitalize()) if enabled else 0
        settings['rotation'] = 0.0
        if settings['elevation']['enabled']:
            try:
                rotation = float(self.UI_rotation.Text)
            except (TypeError, ValueError, OverflowError):
                raise ValueError('Rotation must be a finite number in degrees.')
            if math.isnan(rotation) or math.isinf(rotation):
                raise ValueError('Rotation must be a finite number in degrees.')
            settings['rotation'] = rotation * math.pi / 180.0
        return settings

    def _validate(self, selected, settings):
        if not selected:
            raise ValueError('No rooms ticked. Tick at least one placed, non-zero-area room.')
        if not any(settings[k]['enabled'] for k in logic.KINDS):
            raise ValueError('Enable at least one view kind.')
        if settings['elevation']['enabled'] and not settings['directions']:
            raise ValueError('Tick at least one elevation direction.')
        for kind in logic.KINDS:
            if settings[kind]['enabled'] and settings[kind]['type_id'] is None:
                raise ValueError('No {0} view family type is available.'.format(kind))
        if settings['callout']['enabled'] or settings['elevation']['enabled']:
            available = set(h.key for h in self._hosts if h.selected)
            missing = sorted(set(r['level'] for r in selected if r['level_id'] not in available))
            if missing:
                raise ValueError('No host floor plan in this phase for: ' + ', '.join(missing))
        if settings['callout']['enabled']:
            callout = self._control('callout', 'type').SelectedItem
            levels = set(r['level_id'] for r in selected)
            bad = [h.selected.label for h in self._hosts
                   if h.selected and h.key in levels and not logic.callout_type_valid(callout, [h.selected.key])]
            if bad:
                raise ValueError(u'Callout type {0} is not valid for host plan: {1}'.format(
                    callout.label, u', '.join(bad)))

    def _update(self):
        if not self._ready:
            return
        labels = logic.LABELS[('Compass', 'Letters', 'Numbers')[max(0, self.UI_labels.SelectedIndex)]]
        for i in range(4):
            getattr(self, 'UI_dir{0}'.format(i)).Content = labels[i]
        selected = self._selected()
        count = 0
        error = ''
        try:
            settings = self._snapshot()
            rows = logic.preview_names(selected, settings, self._existing)
            count = len(rows)
            previews = []
            for kind in logic.KINDS:
                names = [r['name'] for r in rows if r['kind'] == kind][:3]
                if names:
                    previews.append(u'{0}: {1}'.format(kind.capitalize(), u' / '.join(names)))
            self.UI_preview.Text = u'\n'.join(previews) or 'Tick rooms to preview the first 3 names per kind.'
            self._validate(selected, settings)
        except ValueError as ex:
            error = text_type(ex)
        self.UI_summary.Text = 'Will create {0} views for {1} rooms'.format(count, len(selected))
        self.UI_validation.Text = error or 'Ready. One undo entry; each room commits independently.'
        self.UI_create.IsEnabled = not bool(error)

    def UIe_changed(self, sender, event):
        if self._ready:
            self._timer.Stop()
            self._timer.Start()

    def UIe_search(self, sender, event):
        self._filter_pending = True
        self.UIe_changed(sender, event)

    def UIe_debounce(self, sender, event):
        self._timer.Stop()
        if self._filter_pending:
            self._filter_pending = False
            self._filter_rooms()
        else:
            self._update()

    def UIe_filter(self, sender, event):
        if self._ready:
            self._filter_rooms()

    def UIe_phase(self, sender, event):
        if self._ready:
            # Do not carry host choices across phase ids.
            self._hosts = []
            self._filter_rooms()

    def _set_room_ticks(self, items, value):
        for row in items:
            if row.CanSelect:
                row.IsSelected = value
        self.UI_rooms.Items.Refresh()
        self._update_hosts()
        self._update()

    def _tick_rows(self, clicked, value):
        visible = list(self.UI_rooms.Items)  # actual display/sort order
        if clicked not in visible:
            return
        index = visible.index(clicked)
        modifiers = Keyboard.Modifiers
        if modifiers & ModifierKeys.Shift and self._anchor in visible:
            start = visible.index(self._anchor)
            targets = visible[min(start, index):max(start, index) + 1]
        elif modifiers & ModifierKeys.Control and clicked in list(self.UI_rooms.SelectedItems):
            targets = list(self.UI_rooms.SelectedItems)
        else:
            targets = [clicked]
        self._anchor = clicked
        self._set_room_ticks(targets, value)

    def UIe_tick(self, sender, event):
        self._tick_rows(sender.DataContext, bool(sender.IsChecked))

    def UIe_grid_key(self, sender, event):
        # Space, editor guards and selection restoration belong to grid_ticks.
        return

    def UIe_all(self, sender, event):
        self._set_room_ticks(list(self._collection), True)

    def UIe_none(self, sender, event):
        self._set_room_ticks([row for row in self._rooms
                              if row.data['phase_id'] == self._phase_key()], False)

    def UIe_options_wheel(self, sender, event):
        # A closed combo should not change its selection while scrolling options.
        if isinstance(event.OriginalSource, ComboBox) and event.OriginalSource.IsDropDownOpen:
            return
        sender.ScrollToVerticalOffset(sender.VerticalOffset - event.Delta / 3.0)
        event.Handled = True

    def _load_settings(self):
        path = _settings_path()
        if not os.path.isfile(path):
            return
        try:
            with io.open(path, 'r', encoding='utf-8') as stream:
                saved = json.load(stream)
            if not isinstance(saved, dict) or saved.get('version') != 1:
                raise ValueError('Unsupported settings format.')
            for kind in logic.KINDS:
                group = saved.get(kind, {})
                for field in ('type', 'template'):
                    control = self._control(kind, field)
                    # Callout labels carry the family; older files saved the bare type name.
                    match = next((c for c in control.Items if c.label == group.get(field)), None)
                    if match is None and field == 'type':
                        match = next((c for c in control.Items
                                      if getattr(c, 'type_name', None) == group.get(field)), None)
                    if match:
                        control.SelectedItem = match
                        if kind == 'callout' and field == 'type':
                            self._callout_restored = True
                self._control(kind, 'enabled').IsChecked = group.get('enabled', kind != 'section') is True
                if isinstance(group.get('pattern'), type(u'')):
                    self._control(kind, 'pattern').Text = group['pattern']
                if group.get('scale') in SCALES:
                    self._control(kind, 'scale').SelectedItem = group['scale']
            for name in ('callout_offset', 'side', 'top', 'bottom', 'section_offset', 'rotation'):
                if name in saved:
                    getattr(self, 'UI_' + name).Text = text_type(saved[name])
            for name in ('crop', 'detail', 'align', 'labels'):
                control = getattr(self, 'UI_' + name)
                for item in control.Items:
                    if text_type(item.Content) == saved.get(name):
                        control.SelectedItem = item
            for i in range(4):
                getattr(self, 'UI_dir{0}'.format(i)).IsChecked = i in saved.get('directions', [0, 1, 2, 3])
            for phase in self._phases:
                if phase.label == saved.get('phase'):
                    self.UI_phase.SelectedItem = phase
            for plan in self._plans:
                level = next((l.label for l in self._levels if l.key == plan.level_id), '')
                if plan.label == saved.get('hosts', {}).get(level):
                    self._host_choices[(plan.phase_id, plan.level_id)] = plan.key
        except Exception as ex:
            pyscript.get_logger().warning('Room Views settings could not be fully restored: %s', ex)

    def _save_settings(self, settings):
        saved = dict(settings)
        saved['version'] = 1
        saved['phase'] = self.UI_phase.SelectedItem.label
        saved['hosts'] = dict((h.label, h.selected.label) for h in self._hosts if h.selected)
        for kind in logic.KINDS:
            saved[kind] = dict(settings[kind])
            for field in ('type', 'template'):
                item = self._control(kind, field).SelectedItem
                saved[kind][field] = item.label if item else ''
        for name in ('callout_offset', 'side', 'top', 'bottom', 'section_offset', 'rotation'):
            saved[name] = text_type(getattr(self, 'UI_' + name).Text)
        path = _settings_path()
        folder = os.path.dirname(path)
        if not os.path.isdir(folder):
            os.makedirs(folder)
        with io.open(path, 'w', encoding='utf-8') as stream:
            stream.write(text_type(json.dumps(saved, ensure_ascii=False, indent=2)))

    def UIe_create(self, sender, event):
        self._timer.Stop()
        try:
            settings = self._snapshot()
            rooms = self._selected()
            self._validate(rooms, settings)
            names = logic.preview_names(rooms, settings, self._existing)
            self._save_settings(settings)
        except (ValueError, IOError, OSError) as ex:
            self.UI_validation.Text = text_type(ex)
            return
        self.result_payload = {'rooms': rooms, 'phase_id': self._phase_key(), 'settings': settings,
                               'names': names, 'hosts': dict((h.key, h.selected.key) for h in self._hosts if h.selected)}
        self.result_action = 'create'
        self.Close()

    def UIe_cancel(self, sender, event):
        self._timer.Stop()
        self.Close()

    def UIe_closed(self, sender, event):
        self._timer.Stop()
