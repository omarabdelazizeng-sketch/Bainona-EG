# -*- coding: utf-8 -*-
"""Change Bainona ribbon UI visibility only; never opens a Transaction.

Use the live AdWindows tree, including invisible panels. pyRevit's native UI
wrappers can omit invisible panels, preventing a later Show all from restoring
them. Its own ribbon.py matches an AdWindows panel by Source.Title as well.
"""

import os
import re

try:
    import clr
    clr.AddReference('AdWindows')
    from Autodesk.Windows import ComponentManager
except Exception:
    ComponentManager = None

from bainona import panel_prefs


def _log(message):
    try:
        from pyrevit import script
        script.get_logger().warning(message)
    except Exception:
        # A failed logger must never propagate into extension startup.
        return


def _get_ribbon():
    return ComponentManager.Ribbon if ComponentManager is not None else None


def _text(value):
    return ' '.join((value or '').split()).lower()


def _contains_name(identifier, name):
    # Delimit names: model must not match Models; Dev must not
    # match Development. Revit custom panel ids use % and _ delimiters.
    pattern = r'(^|[^a-z0-9]){0}($|[^a-z0-9])'.format(re.escape(_text(name)))
    return re.search(pattern, _text(identifier)) is not None


def _find_tab(ribbon):
    matches = []
    for tab in ribbon.Tabs:
        if (_text(getattr(tab, 'Title', '')) == 'bainona'
                or _text(getattr(tab, 'Id', '')) == 'bainona'):
            matches.append(tab)
    return matches[0] if len(matches) == 1 else None


def _find_panel(panels, record):
    aliases = set([_text(record['name']), _text(record['title'])])
    exact = []
    for panel in panels:
        source = getattr(panel, 'Source', None)
        if source is not None and _text(getattr(source, 'Title', '')) in aliases:
            exact.append(panel)
    if exact:
        return exact[0] if len(exact) == 1 else None
    by_id = []
    for panel in panels:
        source = getattr(panel, 'Source', None)
        identifiers = [getattr(panel, 'Id', ''), getattr(source, 'Id', '')]
        if any(_contains_name(value, record['name']) for value in identifiers):
            by_id.append(panel)
    return by_id[0] if len(by_id) == 1 else None


def apply_visibility(hidden_names):
    """Return (applied folder names, not_found/failed names); never raise.

    Sets BOTH visible and hidden panels, checks the property after setting it,
    and forces Dev/Help visible even if passed malicious/stale preferences.
    Does not change order, unload tools, or touch a Revit document.
    """
    applied, not_found = [], []
    try:
        ext_dir = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))
        records = panel_prefs.discover_panels(ext_dir)
        hidden = set(_text(name) for name in (hidden_names or []))
        names = [p['name'] for p in records]
        not_found = [n for n in (hidden_names or []) if n not in names]
        ribbon = _get_ribbon()
        tab = _find_tab(ribbon) if ribbon is not None else None
        if tab is None:
            _log('Ribbon Panels: Bainona tab is unavailable or ambiguous.')
            return applied, names + not_found
        panels = list(tab.Panels)
        used = set()
        for record in records:
            name = record['name']
            try:
                panel = _find_panel(panels, record)
                if panel is None or id(panel) in used:
                    not_found.append(name)
                    continue
                used.add(id(panel))
                visible = panel_prefs.is_locked(name) or _text(name) not in hidden
                panel.IsVisible = visible
                if bool(panel.IsVisible) != visible:
                    raise RuntimeError('Ribbon did not retain visibility state.')
                applied.append(name)
            except Exception as ex:
                not_found.append(name)
                _log('Ribbon Panels: {0}: {1}'.format(name, ex))
        return applied, not_found
    except Exception as ex:
        _log('Ribbon Panels: visibility could not be applied: {0}'.format(ex))
        # Include all records still pending if the ribbon itself became invalid.
        if 'records' in locals():
            not_found = list(dict.fromkeys(not_found + [
                p['name'] for p in records if p['name'] not in applied]))
        return applied, not_found
