# -*- coding: utf-8 -*-
"""Pure Parameter Link decisions over detached collector dictionaries.

Evaluates composition rules, generates row previews, and manages JSON rule sets.
Free of Revit and WPF dependencies; fully testable offline under CPython and IronPython.
"""
import io
import json
import os
import tempfile
import unicodedata

from bainona.data_link_logic import FIXED_FIELDS, cell_text
from bainona.name_tokens import sanitize_filename

try:
    text_type = unicode
    string_types = (basestring,)
    integer_types = (int, long)
except NameError:
    text_type = str
    string_types = (str,)
    integer_types = (int,)


def _text(value):
    return u'' if value is None else text_type(value)


def _text_ids(values, field, warnings):
    if not isinstance(values, (list, tuple)):
        warnings.append(u'{0} must be a list; cleared'.format(field))
        return []
    result, seen = [], set()
    invalid = False
    for value in values:
        if not isinstance(value, string_types):
            invalid = True
        elif value not in seen:
            result.append(text_type(value))
            seen.add(value)
    if invalid:
        warnings.append(u'Non-text ids in {0} were dropped'.format(field))
    return result


def parse_column_id(column_id):
    """Return (key, owner) from a column_id like 'builtin:-1001156|instance'."""
    column_id = _text(column_id)
    if '|' in column_id:
        key, owner = column_id.split('|', 1)
        return key, owner
    return column_id, 'instance'


def _parse_whole_number(text):
    """Parse text into an int if it represents a whole number, else return None."""
    s = _text(text).strip()
    if not s:
        return None
    sign = 1
    if s[0] == '+':
        s = s[1:]
    elif s[0] == '-':
        sign = -1
        s = s[1:]
    if not s:
        return None
    digits = []
    for ch in s:
        try:
            d = unicodedata.decimal(ch)
            digits.append(str(d))
        except (TypeError, ValueError):
            return None
    try:
        return sign * int(''.join(digits))
    except (ValueError, TypeError):
        return None


def normalise_rule(data):
    """Return a fresh normalised rule dictionary and a list of warnings."""
    warnings = []
    if not isinstance(data, dict):
        data = {}
        warnings.append(u'Invalid rule; defaults restored')

    name = _text(data.get('name', u'New Rule')).strip() or u'New Rule'

    rows_mode = data.get('rows_mode', 'instances')
    if rows_mode in ('instance', 'instances'):
        rows_mode = 'instances'
    elif rows_mode in ('type', 'types'):
        rows_mode = 'types'
    else:
        rows_mode = 'instances'
        warnings.append(u'Unknown rows_mode; using instances')

    category_ids = _text_ids(data.get('category_ids', []), 'category_ids', warnings)

    parts = []
    raw_parts = data.get('parts', [])
    if isinstance(raw_parts, (list, tuple)):
        for p in raw_parts:
            if isinstance(p, dict):
                kind = p.get('kind')
                if kind == 'param':
                    parts.append({'kind': 'param', 'column_id': _text(p.get('column_id', u''))})
                elif kind == 'text':
                    parts.append({'kind': 'text', 'value': _text(p.get('value', u''))})
                else:
                    warnings.append(u'Unknown part kind: {0}'.format(kind))

    separator = _text(data.get('separator', u''))
    skip_if_empty = bool(data.get('skip_if_empty', False))
    target = _text(data.get('target', data.get('target_column_id', u'')))
    enabled = bool(data.get('enabled', data.get('ticked', True)))

    rule = {
        'name': name,
        'rows_mode': rows_mode,
        'category_ids': category_ids,
        'parts': parts,
        'separator': separator,
        'skip_if_empty': skip_if_empty,
        'target': target,
        'enabled': enabled,
    }
    return rule, warnings


def normalise_rule_set(data):
    """Return a fresh v1 rule set dictionary and a list of warnings."""
    warnings = []
    if not isinstance(data, dict):
        data = {}
        warnings.append(u'Invalid rule set; defaults restored')
    version = data.get('version', 1)
    if (not isinstance(version, bool) and
            isinstance(version, integer_types + (float,)) and version > 1):
        raise ValueError('Rule set was saved by a newer Parameter Link')
    if isinstance(version, bool) or version != 1:
        warnings.append(u'Unknown rule set version; using version 1')

    rule_set = {
        'version': 1,
        'name': _text(data.get('name', u'Default Rules')).strip() or u'Default Rules',
        'rules': []
    }
    raw_rules = data.get('rules', [])
    if isinstance(raw_rules, (list, tuple)):
        for raw_rule in raw_rules:
            if isinstance(raw_rule, dict):
                norm_rule, rule_warns = normalise_rule(raw_rule)
                rule_set['rules'].append(norm_rule)
                warnings.extend(rule_warns)
    return rule_set, warnings


def compose(row, rule, target_storage=None):
    """Compose parts into a target value for a single row.

    Returns (value, problem):
    - target storage String -> the composed text (value=unicode, problem=None)
    - target storage Integer -> value=int if whole number, else (None, problem)
    - target storage Double -> (None, 'use a text target')
    - absent or uneditable target -> (None, problem)
    """
    if row.get('error'):
        return None, _text(row.get('error'))

    rule, _ = normalise_rule(rule)
    target_col = rule.get('target', u'')
    if not target_col:
        return None, u'No target parameter selected'

    target_cell = row.get('cells', {}).get(target_col)
    if target_storage is None:
        if target_cell is not None and 'storage' in target_cell:
            target_storage = target_cell.get('storage')
        else:
            target_storage = rule.get('target_storage', 'String')

    if target_cell is not None and not target_cell.get('editable', True):
        reason = target_cell.get('reason') or u'Target parameter is read-only'
        return None, reason

    parts = rule.get('parts', [])
    separator = rule.get('separator', u'')
    skip_if_empty = bool(rule.get('skip_if_empty', False))

    composed_parts = []
    for part in parts:
        kind = part.get('kind')
        if kind == 'param':
            col_id = part.get('column_id', u'')
            if col_id in FIXED_FIELDS:
                val = _text(row.get(col_id, u''))
            else:
                val = cell_text(row, col_id)
        elif kind == 'text':
            val = _text(part.get('value', u''))
        else:
            val = u''

        if skip_if_empty and val == u'':
            continue
        composed_parts.append(val)

    composed_text = separator.join(composed_parts)

    if target_storage == 'String':
        return composed_text, None
    elif target_storage == 'Integer':
        whole_num = _parse_whole_number(composed_text)
        if whole_num is None:
            return None, u'Value is not a whole number'
        return whole_num, None
    elif target_storage == 'Double':
        return None, u'use a text target'
    else:
        return None, u'use a text target'


def preview(rows, rule):
    """Preview rule effects across a list of row dicts.

    Returns list of 4-tuples: (unique_id, current, new, status)
    where status is 'OK', 'Unchanged', or 'Problem'.
    """
    rule, _ = normalise_rule(rule)
    target_col = rule.get('target', u'')
    results = []
    for row in rows:
        uid = _text(row.get('unique_id', u''))
        if target_col in FIXED_FIELDS:
            current = _text(row.get(target_col, u''))
        else:
            current = cell_text(row, target_col)

        value, problem = compose(row, rule)
        if problem:
            status = 'Problem'
            new = _text(problem)
        else:
            new = _text(value)
            if current == new:
                status = 'Unchanged'
            else:
                status = 'OK'
        results.append((uid, current, new, status))
    return results


def _ensure_folder(folder):
    if not os.path.isdir(folder):
        try:
            os.makedirs(folder)
        except OSError:
            if not os.path.isdir(folder):
                raise


def rules_dir(folder=None):
    """Return the rules folder, creating it if needed."""
    if folder is not None:
        _ensure_folder(folder)
        return folder
    root = os.environ.get('APPDATA') or os.path.expanduser('~')
    folder = os.path.join(root, 'Bainona', 'parameter_link', 'rules')
    _ensure_folder(folder)
    return folder


def last_ruleset_file(folder=None):
    """Return the path to the JSON file tracking the last used rule set."""
    if folder is not None:
        return os.path.join(folder, 'last_ruleset.json')
    root = os.environ.get('APPDATA') or os.path.expanduser('~')
    parent = os.path.join(root, 'Bainona', 'parameter_link')
    _ensure_folder(parent)
    return os.path.join(parent, 'last_ruleset.json')


def save_last_ruleset_path(path, folder=None):
    """Remember the path of the last opened/saved rule set."""
    target_file = last_ruleset_file(folder)
    content = text_type(json.dumps({'path': _text(path)}, ensure_ascii=False, indent=2))
    try:
        with io.open(target_file, 'w', encoding='utf-8') as stream:
            stream.write(content)
    except Exception:
        pass


def get_last_ruleset_path(folder=None):
    """Retrieve the path of the last used rule set, or None."""
    target_file = last_ruleset_file(folder)
    if not os.path.isfile(target_file):
        return None
    try:
        with io.open(target_file, 'r', encoding='utf-8') as stream:
            data = json.load(stream)
            return data.get('path')
    except Exception:
        return None


def save_rule_set(rule_set, path):
    """Atomically publish UTF-8 JSON; keep old file on failure."""
    rule_set, _ = normalise_rule_set(rule_set)
    content = text_type(json.dumps(rule_set, ensure_ascii=False, indent=2))
    path = os.path.abspath(path)
    folder = os.path.dirname(path)
    _ensure_folder(folder)
    handle, temporary = tempfile.mkstemp(prefix='.param-link-', suffix='.tmp', dir=folder)
    os.close(handle)
    try:
        with io.open(temporary, 'w', encoding='utf-8') as stream:
            stream.write(content)
        if hasattr(os, 'replace'):
            os.replace(temporary, path)
        elif os.name == 'nt' and os.path.exists(path):
            from System.IO import File
            File.Replace(temporary, path, None)
        else:
            os.rename(temporary, path)
    finally:
        if os.path.exists(temporary):
            try:
                os.remove(temporary)
            except OSError:
                pass


def load_rule_set(path):
    """Return (rule_set, warnings); invalid JSON raises ValueError."""
    try:
        with io.open(path, 'r', encoding='utf-8') as stream:
            data = json.load(stream)
    except (ValueError, UnicodeError):
        raise ValueError(u'Invalid rule set JSON: {0}'.format(os.path.basename(path)))
    return normalise_rule_set(data)


def delete_rule_set(path):
    """Delete the rule set JSON file."""
    if os.path.isfile(path):
        os.remove(path)


def list_rule_sets(folder=None):
    """Return sorted list of (name, path) tuples in folder."""
    folder = rules_dir(folder)
    if not os.path.isdir(folder):
        return []
    result = []
    for filename in os.listdir(folder):
        path = os.path.join(folder, filename)
        if not filename.lower().endswith('.json') or not os.path.isfile(path):
            continue
        name = text_type(os.path.splitext(filename)[0])
        try:
            rule_set, _ = load_rule_set(path)
            name = rule_set.get('name') or name
        except ValueError:
            pass
        result.append((name, path))
    return sorted(result, key=lambda item: (item[0].lower(), item[0], item[1]))


def safe_ruleset_filename(name):
    """Sanitize name for use as a filename stem."""
    name = text_type(name).strip() if isinstance(name, string_types) else u''
    return sanitize_filename(name if name.rstrip(' .') else u'RuleSet')


def import_rule_set(source_path, target_rule_set, mode='append'):
    """Import rules from source_path into target_rule_set.

    mode: 'append' or 'replace'.
    Returns updated target_rule_set.
    """
    imported, warnings = load_rule_set(source_path)
    target, _ = normalise_rule_set(target_rule_set)
    if mode == 'replace':
        target['rules'] = list(imported['rules'])
        if imported.get('name'):
            target['name'] = imported['name']
    else:
        existing_names = set(r['name'] for r in target['rules'])
        for rule in imported['rules']:
            base_name = rule['name']
            candidate = base_name
            count = 2
            while candidate in existing_names:
                candidate = u'{0} ({1})'.format(base_name, count)
                count += 1
            rule['name'] = candidate
            existing_names.add(candidate)
            target['rules'].append(rule)
    return target


def export_rule_set(rule_set, destination_path):
    """Export rule_set to destination_path."""
    save_rule_set(rule_set, destination_path)
