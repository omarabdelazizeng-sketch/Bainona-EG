# -*- coding: utf-8 -*-
"""Ribbon panel discovery and per-user preferences. No Revit/WPF dependencies.

Panel identities are folder names, not translated ribbon captions. Only custom
groups are persisted; merge reconstructs the two automatic groups on every run.
"""

import io
import json
import os
import re
import tempfile

try:
    STRING_TYPES = (basestring,)  # noqa: F821  IronPython 2.7
except NameError:
    STRING_TYPES = (str,)

ALWAYS_ON = 'Always on'
UNGROUPED = 'Ungrouped'
LOCKED_PANELS = ('Dev', 'Help')
DISCIPLINES = {
    'Dev': [ALWAYS_ON],
    'Help': [ALWAYS_ON],
    'Electrical': ['Electrical'],
    'Structure': ['Structural'],
    'model': ['Architecture'],
    'Coordination': ['MEP', 'Structural'],
}
PRESETS = ('All', 'Structural', 'Mechanical', 'Electrical', 'Plumbing',
           'Architecture')
_SUFFIXES = ('.panel', '.stack', '.pushbutton', '.smartbutton',
             '.pulldown')


def is_locked(name):
    return name.lower() in [x.lower() for x in LOCKED_PANELS]


def is_custom(name):
    return name.lower() not in (ALWAYS_ON.lower(), UNGROUPED.lower())


def _scalar(value):
    """Read the simple YAML scalars used by this repo's title/layout metadata.

    Deliberately not a general YAML reader: no dependency on pyRevit or PyYAML.
    Double-quoted titles decode YAML/JSON newline escapes; single quotes double
    their embedded quotes. Plain scalars may have an inline comment.
    """
    value = value.strip()
    if value.startswith('"'):
        match = re.match(r'"(?:[^"\\]|\\.)*"', value)
        if match:
            return json.loads(match.group(0))
    if value.startswith("'"):
        match = re.match(r"'((?:[^']|'')*)'", value)
        if match:
            return match.group(1).replace("''", "'")
    return re.split(r'\s+#', value, maxsplit=1)[0].strip()


def _metadata(folder):
    """Read top-level title and layout (block or inline list) only."""
    result = {}
    path = os.path.join(folder, 'bundle.yaml')
    if not os.path.isfile(path):
        return result
    with io.open(path, 'r', encoding='utf-8-sig') as stream:
        lines = stream.readlines()
    for index, line in enumerate(lines):
        match = re.match(r'^(title|layout):\s*(.*)$', line)
        if not match:
            continue
        key, value = match.groups()
        if key == 'title':
            if value.strip().startswith(('|', '>')):
                parts = []
                for child in lines[index + 1:]:
                    if child.strip() and not child[0].isspace():
                        break
                    parts.append(child.strip())
                result[key] = ' '.join(parts).strip()
            elif value.strip():
                result[key] = _scalar(value)
        else:
            items = []
            value = value.strip()
            if value.startswith('['):
                # All current inline layout names are plain or quoted scalars.
                items = [_scalar(x) for x in value[1:value.rfind(']')].split(',')
                         if x.strip()]
            else:
                for child in lines[index + 1:]:
                    if child.strip() and not child[0].isspace():
                        break
                    entry = re.match(r'^\s+-\s+(.+)', child)
                    if entry:
                        items.append(_scalar(entry.group(1)))
            result[key] = items
    return result


def _name(folder):
    return os.path.basename(folder).rsplit('.', 1)[0]


def _title(folder):
    return ' '.join(_metadata(folder).get('title', _name(folder)).split())


def _children(folder, suffixes):
    found = {}
    for entry in sorted(os.listdir(folder), key=lambda x: x.lower()):
        path = os.path.join(folder, entry)
        if (not entry.startswith(('.', '_')) and os.path.isdir(path)
                and entry.endswith(suffixes)):
            found[_name(path)] = path
    layout = _metadata(folder).get('layout')
    if layout:
        # Like pyRevit, omit children excluded by an explicit layout.
        names = [item.split('[', 1)[0].strip() for item in layout]
    else:
        names = sorted(found, key=lambda x: x.lower())
    return [found[name] for name in names if name in found]


def _buttons(folder):
    titles, count = [], 0
    for child in _children(folder, _SUFFIXES[1:]):
        if child.endswith(('.pushbutton', '.smartbutton')):
            titles.append(_title(child))
            count += 1
        else:
            sub_titles, sub_count = _buttons(child)
            count += sub_count
            if child.endswith('.pulldown'):
                titles.append(_title(child))
            else:
                titles.extend(sub_titles)
    return titles, count


def discover_panels(ext_dir):
    """Return ordered dict records: name/title/buttons/count/tags/locked."""
    tab = os.path.join(ext_dir, 'Bainona.tab')
    result = []
    for folder in _children(tab, ('.panel',)):
        name = _name(folder)
        buttons, count = _buttons(folder)
        result.append({'name': name, 'title': _title(folder),
                       'buttons': buttons, 'count': count,
                       'tags': list(DISCIPLINES.get(name, ['All'])),
                       'locked': is_locked(name)})
    return result


def defaults():
    return {'version': 1, 'groups': [], 'hidden': []}


def settings_path():
    return os.path.join(os.environ.get('APPDATA') or os.path.expanduser('~'),
                        'Bainona', 'panels.json')


def _validate(prefs):
    if not isinstance(prefs, dict) or prefs.get('version') != 1:
        raise ValueError('Unsupported panel preferences version.')
    for key in ('groups', 'hidden'):
        if not isinstance(prefs.get(key), list):
            raise ValueError('Invalid panel preferences: {0}.'.format(key))
    for name in prefs['hidden']:
        if not isinstance(name, STRING_TYPES):
            raise ValueError('Panel names must be strings.')
    for group in prefs['groups']:
        if (not isinstance(group, dict)
                or not isinstance(group.get('name'), STRING_TYPES)
                or not group['name'].strip()
                or not isinstance(group.get('panels'), list)
                or any(not isinstance(x, STRING_TYPES) for x in group['panels'])):
            raise ValueError('Invalid panel group.')


def load(path=None):
    """Missing, corrupt, unreadable and future-version files use defaults."""
    try:
        with io.open(path or settings_path(), 'r', encoding='utf-8-sig') as stream:
            prefs = json.load(stream)
        _validate(prefs)
        return prefs
    except Exception:
        return defaults()


def _atomic_replace(source, target):
    if hasattr(os, 'replace'):
        os.replace(source, target)
    elif os.name == 'nt':
        # IronPython 2.7: os.rename cannot overwrite an existing Windows file.
        # File.Replace is atomic on the same volume and keeps the old file on
        # failure; never delete the user's settings before replacing them.
        from System.IO import File
        if File.Exists(target):
            File.Replace(source, target, None)
        else:
            File.Move(source, target)
    else:
        os.rename(source, target)


def save(prefs, path=None):
    """Atomically save custom groups + hidden names; report IO errors upstream."""
    _validate(prefs)
    data = {'version': 1,
            'groups': [{'name': g['name'], 'panels': list(g['panels'])}
                       for g in prefs['groups'] if is_custom(g['name'])],
            'hidden': [n for n in prefs['hidden'] if not is_locked(n)]}
    path = os.path.abspath(path or settings_path())
    folder = os.path.dirname(path)
    if not os.path.isdir(folder):
        os.makedirs(folder)
    descriptor, temp_path = tempfile.mkstemp(prefix='panels-', suffix='.tmp',
                                           dir=folder)
    try:
        with os.fdopen(descriptor, 'wb') as stream:
            stream.write(json.dumps(data, ensure_ascii=True, indent=2).encode('utf-8'))
            stream.flush()
            if hasattr(os, 'fsync'):  # not guaranteed on IronPython 2.7
                os.fsync(stream.fileno())
        _atomic_replace(temp_path, path)
    finally:
        if os.path.exists(temp_path):
            os.remove(temp_path)


def merge(prefs, discovered):
    """Return an independent, repaired snapshot including automatic groups."""
    try:
        _validate(prefs)
    except Exception:
        prefs = defaults()
    names = [panel['name'] for panel in discovered]
    locked = [name for name in names if is_locked(name)]
    groups = [{'name': ALWAYS_ON, 'panels': locked}]
    assigned = set(locked)
    group_names = set([ALWAYS_ON.lower(), UNGROUPED.lower()])
    for group in prefs['groups']:
        name = group['name'].strip()
        if name.lower() in group_names:
            continue
        group_names.add(name.lower())
        members = []
        for panel in group['panels']:
            if panel in names and panel not in assigned:
                members.append(panel)
                assigned.add(panel)
        groups.append({'name': name, 'panels': members})
    remaining = [name for name in names if name not in assigned]
    if remaining:
        groups.append({'name': UNGROUPED, 'panels': remaining})
    hidden = [name for name in names
              if name in prefs['hidden'] and not is_locked(name)]
    return {'version': 1, 'groups': groups, 'hidden': hidden}


def _group(prefs, name):
    for group in prefs['groups']:
        if group['name'] == name:
            return group
    raise ValueError('Group does not exist: {0}'.format(name))


def _unique_name(prefs, name, current=None):
    if not isinstance(name, STRING_TYPES) or not name.strip():
        raise ValueError('Enter a non-empty group name.')
    name = name.strip()
    if not is_custom(name):
        raise ValueError('That name is reserved for an automatic group.')
    if any(g['name'].lower() == name.lower() and g['name'] != current
           for g in prefs['groups']):
        raise ValueError('A group with that name already exists.')
    return name


def create_group(prefs, name):
    name = _unique_name(prefs, name)
    group = {'name': name, 'panels': []}
    index = next((i for i, g in enumerate(prefs['groups'])
                  if g['name'] == UNGROUPED), len(prefs['groups']))
    prefs['groups'].insert(index, group)
    return name


def rename_group(prefs, old_name, new_name):
    if not is_custom(old_name):
        raise ValueError('Automatic groups cannot be renamed.')
    group = _group(prefs, old_name)
    group['name'] = _unique_name(prefs, new_name, current=old_name)
    return group['name']


def _ungrouped(prefs):
    for group in prefs['groups']:
        if group['name'] == UNGROUPED:
            return group
    group = {'name': UNGROUPED, 'panels': []}
    prefs['groups'].append(group)
    return group


def delete_group(prefs, name):
    if not is_custom(name):
        raise ValueError('Automatic groups cannot be deleted.')
    group = _group(prefs, name)
    if group['panels']:
        _ungrouped(prefs)['panels'].extend(group['panels'])
    prefs['groups'].remove(group)


def move_panel(prefs, panel, target):
    if is_locked(panel) or target == ALWAYS_ON:
        raise ValueError('Dev and Help must stay in Always on.')
    source = next((g for g in prefs['groups'] if panel in g['panels']), None)
    if source is None:
        raise ValueError('Unknown panel: {0}'.format(panel))
    destination = _ungrouped(prefs) if target == UNGROUPED else _group(prefs, target)
    if source is destination:
        return
    source['panels'].remove(panel)
    destination['panels'].append(panel)
    if source['name'] == UNGROUPED and not source['panels']:
        prefs['groups'].remove(source)


def set_panel_visible(prefs, panel, visible):
    hidden = [name for name in prefs['hidden'] if name != panel]
    if not visible and not is_locked(panel):
        hidden.append(panel)
    prefs['hidden'] = hidden


def set_group_visible(prefs, name, visible):
    for panel in _group(prefs, name)['panels']:
        set_panel_visible(prefs, panel, visible)


def group_state(prefs, name):
    members = _group(prefs, name)['panels']
    shown = sum(1 for panel in members if panel not in prefs['hidden'])
    if not shown:
        return False
    return True if shown == len(members) else None


def preset_panels(discovered, preset):
    if preset not in PRESETS:
        raise ValueError('Unknown preset: {0}'.format(preset))
    result = []
    for panel in discovered:
        tags = panel['tags']
        if (preset == 'All' or is_locked(panel['name']) or 'All' in tags
                or preset in tags
                or (preset in ('Mechanical', 'Plumbing') and 'MEP' in tags)):
            result.append(panel['name'])
    return result


def apply_preset(prefs, discovered, preset):
    shown = set(preset_panels(discovered, preset))
    prefs['hidden'] = [p['name'] for p in discovered if p['name'] not in shown]
