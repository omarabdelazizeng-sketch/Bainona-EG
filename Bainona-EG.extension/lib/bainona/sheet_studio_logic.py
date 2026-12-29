# -*- coding: utf-8 -*-
"""Revit-free Sheet Studio display logic and tolerant per-user preferences."""
import copy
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


def counted(count, singular, plural=None):
    """English count label, including zero and irregular plurals."""
    return u'{0} {1}'.format(count, singular if count == 1 else (plural or singular + 's'))


def unplaced_delete_candidates(rows):
    """Detached, unique definitions whose EVERY known placement is being deleted.

    Unknown/empty placement evidence fails closed. Backend rechecks live data;
    this list is the explicit consent boundary, never a blanket delete flag.
    """
    rows = list(rows)
    deleting = set(row['id'] for row in rows)
    items, placements = {}, {}
    for row in rows:
        for item in row.get('placed_contents', []):
            if not isinstance(item, dict) or 'id' not in item:
                continue
            vid = item['id']
            items[vid] = item
            known = item.get('sheet_ids', [])
            placements.setdefault(vid, set()).update(known or [-1])
    return [dict(items[vid]) for vid in sorted(items)
            if placements[vid] and placements[vid].issubset(deleting)]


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


SHEET, PLACEHOLDER = u'Sheets', u'Placeholders'  # The 'kind' filter: the window applies it itself.


def filter_matches(row, filters, set_members, group_key, parameter_key=None):
    """AND across groups; OR within each group. All identity uses sheet ids.

    The 'parameter' group filters by any loaded parameter (parameter_key)."""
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
            field = {'group': group_key, 'parameter': parameter_key, 'revision': 'current_revision',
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


def range_ticks(visible_keys, anchor, clicked, shift, blocked=()):
    """Keys a click ticks, in visible order. Shift extends from the anchor;
    blocked keys are skipped except the clicked one itself."""
    if not shift:
        return [clicked]
    keys = list(visible_keys)
    return [key for key in tick_range(keys, anchor, clicked)
            if key == clicked or key not in blocked]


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
           'ticks': {}, 'sort': {}, 'columns': {}, 'anchors': {}, 'scroll': {},
           'export': {}, 'export_results': {}}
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
    export = src.get('export', {})
    if isinstance(export, dict):
        clean_export = out['export']
        for key in ('profile', 'message', 'view_search'):
            if isinstance(export.get(key), string_types):
                clean_export[key] = text_type(export[key])
        if 'source' in export:
            clean_export['source'] = 'views' if export['source'] == 'views' else 'sheets'
        if isinstance(export.get('file_selection'), bool):
            clean_export['file_selection'] = export['file_selection']
        file_ticks = export.get('file_ticks')
        if isinstance(file_ticks, dict):
            clean_export['file_ticks'] = dict((text_type(key), value) for key, value in file_ticks.items()
                                              if isinstance(key, string_types) and isinstance(value, bool))
        view_filters = export.get('view_filters')
        if isinstance(view_filters, dict):
            clean_export['view_filters'] = {}
            for key in ('sets', 'view_type', 'placement'):
                values = view_filters.get(key, [])
                clean_export['view_filters'][key] = [text_type(v) for v in values if isinstance(v, string_types)] if isinstance(values, list) else []
        for key in ('unchecked', 'view_ticks'):
            values = export.get(key)
            if isinstance(values, list):
                clean_export[key] = [text_type(value) for value in values
                                     if isinstance(value, string_types)]
        overrides = export.get('overrides')
        if isinstance(overrides, dict):
            clean_export['overrides'] = {}
            for key, value in overrides.items():
                if not isinstance(key, string_types):
                    continue
                if isinstance(value, dict):
                    value = value.get('stem')
                if isinstance(value, string_types):
                    clean_export['overrides'][text_type(key)] = text_type(value)
        if 'settings' in export:
            # Use the same schema at both disk/session boundaries. Unknown
            # nested keys, CLR objects and malformed types cannot reach WPF.
            from bainona.export_profiles import normalize_profile
            clean_export['settings'], message = normalize_profile(export['settings'])
            if message:
                clean_export['message'] = message
    results = src.get('export_results', {})
    if isinstance(results, dict):
        states = ('planned', 'exported', 'post_processed', 'checked', 'issued',
                  'recorded', 'failed', 'skipped', 'cancelled')
        for key, value in results.items():
            if not isinstance(key, string_types) or not isinstance(value, dict):
                continue
            state = value.get('state')
            if not isinstance(state, string_types) or state not in states:
                continue
            record = {'state': text_type(state)}
            for field in ('reason', 'relative_path', 'full_path', 'stem', 'preview_signature'):
                record[field] = text_type(value[field]) if isinstance(value.get(field), string_types) else ''
            record['companion_count'] = int(_number(value.get('companion_count'), 0, 0, 1000000))
            record['xref_count'] = int(_number(value.get('xref_count'), 0, 0, record['companion_count']))
            record['other_companion_count'] = record['companion_count'] - record['xref_count']
            for field in ('size_bytes', 'duration_s'):
                record[field] = (_number(value[field], None, 0, 1e18)
                                 if value.get(field) is not None else None)
            out['export_results'][text_type(key)] = record
    return out


def clear_selection_state(state):
    """Detached copy of a normalised state with no ticks and no old export
    results (a fresh launch). Settings, profile, filters, layout are kept."""
    if not isinstance(state, dict):
        return normalise_state(None)
    out = copy.deepcopy(state)
    out['ticks'] = {}
    out['export_results'] = {}
    out.pop('last_ids_result', None)
    export = out.get('export')
    if isinstance(export, dict):
        for key in ('file_ticks', 'unchecked', 'file_selection', 'view_ticks', 'overrides'):
            export.pop(key, None)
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
        # ensure_ascii=True fails on IronPython for Latin-1 range characters such as
        # "·", "²", "°" (its encoder decodes them with the 'unknown' codec): the "·"
        # in export notes blocked saving preferences (seen live). Written as UTF-8.
        content = json.dumps(value, ensure_ascii=False, indent=2)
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


def validate_sheet_edits(rows, edits, has_collections=False, number_key='number', name_key='name',
                         block_hidden=False):
    """Return {(sheet id, parameter key): message} for detached staged edits.

    All final numbers participate, including unticked sheets and placeholders.
    A collision is relevant when at least one member's number is being edited;
    existing unrelated errors do not prevent a name/parameter edit elsewhere.
    Existing raw text (notably legacy U+001F numbers) is never normalised away.
    Staged whitespace cleanup matches Sheet Manager's writer; invalid raw
    control characters are checked BEFORE stripping so they cannot disappear.
    block_hidden also refuses invisible format characters (Sheet Studio rebuild);
    the old tool and the Excel import only warn about them.
    """
    # Keep token machinery off the first-paint path when there are no edits.
    edits = list(edits)
    if not edits:
        return {}
    from bainona.name_tokens import revit_name_error
    rows = list(rows)
    by_id = dict((row['id'], row) for row in rows)
    changes, errors = {}, {}
    for edit in edits:
        sid, key = edit['id'], edit['key']
        if sid not in by_id:
            errors[(sid, key)] = 'Sheet is no longer available; refresh before applying.'
            continue
        row = by_id[sid]
        if edit.get('unique_id') and row.get('unique_id') and edit['unique_id'] != row['unique_id']:
            errors[(sid, key)] = 'Sheet identity changed; refresh before applying.'
            continue
        if (sid, key) in changes:
            errors[(sid, key)] = 'The same cell was staged more than once.'
        changes[(sid, key)] = edit.get('value')
        if key in (number_key, name_key):
            error = revit_name_error(edit.get('value'), allow_blank=key == name_key,
                                    field='Sheet number' if key == number_key else 'Sheet name')
            hidden = hidden_characters(edit.get('value')) if block_hidden else None
            if not error and hidden:
                error = u'{0} contains hidden characters: {1}'.format(
                    'Sheet number' if key == number_key else 'Sheet name',
                    u', '.join(u'U+{0:04X}'.format(ord(char)) for char in hidden))
            if error:
                errors[(sid, key)] = error
    final_numbers = {}
    for row in rows:
        sid = row['id']
        value = changes.get((sid, number_key), row.get('number', ''))
        number = u'' if value is None else text_type(value)
        if (sid, number_key) in changes:
            number = number.strip()
        # Collection ELEMENT identity, never its possibly repeated display name.
        scope = row.get('collection_id', -1) if has_collections else None
        final_numbers.setdefault((scope, number), []).append(sid)
    for (_scope, number), ids in final_numbers.items():
        if len(ids) < 2 or not any((sid, number_key) in changes for sid in ids):
            continue
        scope_label = 'this Sheet Collection' if has_collections else 'the document'
        detail = u'Duplicate sheet number "{0}" in {1} (sheet ids {2}).'.format(
            visible_text(number), scope_label, ', '.join(text_type(sid) for sid in ids))
        for sid in ids:
            if (sid, number_key) not in errors:
                others = [u'{0} — {1}'.format(visible_text(number), visible_text(
                    changes.get((other, name_key), by_id[other].get('name', ''))))
                    for other in ids if other != sid]
                errors[(sid, number_key)] = u'Same number as {0}. {1}'.format(u'; '.join(others), detail)
    return errors


def clipboard_column_text(values):
    """One column of cells for Excel: quote tabs/line breaks/quotes, end every record.

    Without the final line ending a last EMPTY cell could not be told apart from
    the terminator of the row above it.
    """
    cells = [text_type(u'' if value is None else value) for value in values]
    return u''.join((u'"' + cell.replace(u'"', u'""') + u'"' if any(c in cell for c in u'\r\n\t"') else cell)
                    + u'\r\n' for cell in cells)


def clipboard_column_values(value):
    """Read one Excel/TSV clipboard column, including quoted multiline cells.

    Reject extra columns and malformed quoting before staging ANY destination.
    Preserve blank rows, Arabic and leading zeros. One terminal line ending is
    a record terminator, not an additional blank destination cell.
    """
    value = u'' if value is None else text_type(value)
    result, cell = [], []
    quoted, closed, at_start = False, False, True
    index = 0
    while index < len(value):
        char = value[index]
        if quoted:
            if char == '"':
                if index+1 < len(value) and value[index+1] == '"':
                    cell.append('"')
                    index += 2
                    continue
                quoted, closed = False, True
            else:
                cell.append(char)
        elif char == '\t':
            raise ValueError('Paste one column of values at a time.')
        elif char in ('\r', '\n'):
            result.append(u''.join(cell))
            cell, closed, at_start = [], False, True
            if char == '\r' and index+1 < len(value) and value[index+1] == '\n':
                index += 1
        elif closed:
            raise ValueError('Unexpected text after a quoted clipboard value.')
        elif char == '"' and at_start:
            quoted, at_start = True, False
        else:
            cell.append(char)
            at_start = False
        index += 1
    if quoted:
        raise ValueError('A quoted clipboard value is not closed.')
    if not value or value[-1] not in ('\r', '\n') or closed or cell:
        result.append(u''.join(cell))
    return result
