# -*- coding: utf-8 -*-
"""Revit-free Sheet Studio display logic and tolerant per-user preferences."""
import io
import json
import math
import os
import re
import uuid
import unicodedata

try:
    text_type = unicode
    string_types = (basestring,)
    integer_types = (int, long)
except NameError:
    text_type = str
    string_types = (str,)
    integer_types = (int,)


def natural_sort_key(value):
    # Tagged parts compare consistently in both Python 2 and 3.
    return tuple((1, int(p)) if p.isdigit() else (0, p.lower())
                 for p in re.split(r'(\d+)', text_type(value or '')))


def paper_size_label(width_mm, height_mm):
    w, h = float(width_mm or 0), float(height_mm or 0)
    if w <= 0 or h <= 0 or not all(math.isfinite(v) if hasattr(math, 'isfinite')
                                 else not (math.isinf(v) or math.isnan(v))
                                 for v in (w, h)):
        return u'—'
    short, tall = sorted((w, h))
    iso = [('A0', 841, 1189), ('A1', 594, 841), ('A2', 420, 594),
           ('A3', 297, 420), ('A4', 210, 297)]
    name, x, y = min(iso, key=lambda p: abs(short-p[1])+abs(tall-p[2]))
    # Family dimensions can differ slightly; custom sizes must stay custom.
    if abs(short-x) <= 5 and abs(tall-y) <= 5:
        return '{0} {1}'.format(name, 'Landscape' if w > h else 'Portrait')
    return u'{0:.0f} x {1:.0f} mm'.format(w, h)


def search_matches(row, query, shown_keys=()):
    values = [row.get('number', ''), row.get('name', '')]
    values.extend(row.get('params', {}).get(k, '') for k in shown_keys)
    haystack = u' '.join(text_type(v) for v in values).lower()
    return all(word in haystack for word in (query or '').lower().split())


def filter_matches(row, filters, set_members, group_key):
    """AND across groups; OR within each group. All identity uses sheet ids."""
    for group, selected in (filters or {}).items():
        if not selected:
            continue
        if group == 'sets':
            if not any(row['id'] in set_members.get(s, ()) for s in selected):
                return False
        elif group == 'checks':
            if 'hidden' in selected and not hidden_characters(row.get('number', '') + row.get('name', '')):
                return False
        else:
            field = {'group': group_key, 'revision': 'current_revision',
                     'title_block': 'title_block'}.get(group)
            value = row.get('params', {}).get(field, row.get(field, '')) or u'(None)'
            if field and value not in selected:
                return False
    return True


def hidden_characters(value):
    """Distinct invisible/control characters, preserving their source order."""
    found = []
    for char in text_type(value or ''):
        if (unicodedata.category(char) in ('Cc', 'Cf') or char == u'\u034f') and char not in found:
            found.append(char)
    return found


def visible_text(value):
    hidden = set(hidden_characters(value))
    return u''.join((unichr_compat(0x2400 + ord(c)) if ord(c) < 32 else
                     u'\u2421' if ord(c) == 127 else u'\u27e6U+{0:04X}\u27e7'.format(ord(c)))
                    if c in hidden else c for c in text_type(value or ''))


def unichr_compat(code):
    # IronPython: str is unicode (so `text_type is str`), yet chr() only takes
    # 0-255; unichr exists there and in CPython 2. CPython 3 has only chr().
    try:
        return unichr(code)  # noqa: F821 -- Python 2 / IronPython
    except NameError:
        return chr(code)


def hidden_character_tip(value):
    chars = hidden_characters(value)
    return (u'Contains a hidden character {0} — this is how two sheets were given the \'same\' number'
            .format(u', '.join(u'U+{0:04X}'.format(ord(c)) for c in chars))) if chars else text_type(value or '')


def fit_geometry(geometry, area, positioned=False, margin=12):
    """Clamp saved/default geometry to a monitor work area, all values in DIPs."""
    left, top, right, bottom = area
    top = max(0, top)
    width = min(geometry['width'], max(1, right-left-2*margin))
    height = min(geometry['height'], max(1, bottom-top-2*margin))
    x = geometry['left'] if positioned else left+(right-left-width)/2
    y = geometry['top'] if positioned else top+(bottom-top-height)/2
    return {'width': width, 'height': height,
            'left': max(left+margin, min(x, right-margin-width)),
            'top': max(0, top+margin, min(y, bottom-margin-height))}


def tick_range(ordered_ids, anchor, clicked):
    if anchor not in ordered_ids or clicked not in ordered_ids:
        return [clicked]
    a, b = sorted((ordered_ids.index(anchor), ordered_ids.index(clicked)))
    return ordered_ids[a:b+1]


def _number(value, default, low, high):
    # Type-check first: IronPython's float(None) raises SystemError
    # (a .NET NullReferenceException), not the TypeError CPython raises.
    if isinstance(value, bool) or not isinstance(value, integer_types + (float,) + string_types):
        return default
    try:
        n = float(value)
        return n if low <= n <= high else default
    except (ValueError, TypeError, OverflowError):
        return default


def normalise_state(value):
    """Return a fresh, JSON-only state; ignore corrupt/old/unknown fields."""
    src = value if isinstance(value, dict) else {}
    out = {'version': 1, 'tab': int(_number(src.get('tab'), 0, 0, 3)),
           'search': '', 'group_by': '', 'document_key': '', 'filters': {},
           'ticks': {}, 'sort': {}, 'columns': {}, 'anchors': {}, 'scroll': {}}
    for key in ('search', 'group_by', 'document_key'):
        if isinstance(src.get(key), string_types):
            out[key] = src[key]
    for key in ('sets', 'group', 'revision', 'title_block', 'checks'):
        vals = src.get('filters', {})
        vals = vals.get(key, []) if isinstance(vals, dict) else []
        out['filters'][key] = [v for v in vals if isinstance(v, string_types)] if isinstance(vals, list) else []
    for key in ('ticks', 'sort', 'anchors'):
        vals = src.get(key, {})
        if isinstance(vals, dict):
            out[key] = dict((text_type(k), v) for k, v in vals.items()
                            if isinstance(v, string_types + integer_types) and not isinstance(v, bool))
    cols = src.get('columns', {})
    if isinstance(cols, dict):
        for grid, layout in cols.items():
            if not isinstance(layout, dict):
                continue
            out['columns'][grid] = {}
            for key, item in layout.items():
                if isinstance(item, dict):
                    out['columns'][grid][key] = {
                        'width': _number(item.get('width'), 120, 24, 3000),
                        'order': int(_number(item.get('order'), 0, 0, 10000))}
    geometry = src.get('geometry', {})
    geometry = geometry if isinstance(geometry, dict) else {}
    out['geometry'] = dict((key, _number(geometry.get(key), default, low, high))
                           for key, default, low, high in (
                               ('width', 1500, 1250, 10000), ('height', 880, 740, 10000),
                               ('left', 0, -30000, 30000), ('top', 0, -30000, 30000)))
    out['positioned'] = src.get('positioned') is True
    out['focus_column'] = src.get('focus_column', '') if isinstance(src.get('focus_column', ''), string_types) else ''
    scroll = src.get('scroll', {})
    if isinstance(scroll, dict):
        out['scroll'] = dict((text_type(k), _number(v, 0, 0, 1000000)) for k, v in scroll.items())
    return out


def decode_state(text):
    try:
        return normalise_state(json.loads(text))
    except (ValueError, TypeError):
        return normalise_state(None)


def load_json(path, default=None):
    try:
        with io.open(path, 'r', encoding='utf-8') as stream:
            return json.load(stream)
    except (IOError, OSError, ValueError, TypeError):
        return default


def save_json(path, value):
    """Preferences only. Return a failure message without opening pyRevit output."""
    temporary = None
    try:
        folder = os.path.dirname(path)
        if not os.path.isdir(folder):
            os.makedirs(folder)
        # Serialize before touching the previous file.
        content = json.dumps(value, ensure_ascii=True, indent=2)
        temporary = path + '.' + uuid.uuid4().hex + '.tmp'
        with io.open(temporary, 'w', encoding='utf-8') as stream:
            stream.write(text_type(content))
        if hasattr(os, 'replace'):
            os.replace(temporary, path)
        elif os.name == 'nt':
            from System.IO import File
            if File.Exists(path):
                File.Replace(temporary, path, None)
            else:
                File.Move(temporary, path)
        else:
            os.rename(temporary, path)
        return ''
    except (IOError, OSError, ValueError, TypeError) as ex:
        return text_type(ex)
    except Exception as ex:
        # System.IO errors under IronPython are CLR exceptions.
        return text_type(ex)
    finally:
        if temporary and os.path.isfile(temporary):
            try:
                os.remove(temporary)
            except OSError:
                pass  # A failed convenience save must not prevent closing.


def preference_path(name):
    root = os.environ.get('APPDATA')
    if not root:
        raise EnvironmentError('APPDATA is unavailable')
    return os.path.join(root, 'Bainona', 'sheet_studio', name + '.json')
