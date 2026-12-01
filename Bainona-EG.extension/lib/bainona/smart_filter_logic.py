# -*- coding: utf-8 -*-
"""Smart Filter rule model, evaluation, validation, and JSON persistence.

Pure Python logic for IronPython 2.7 and CPython 3 without Revit/WPF imports.
Evaluates nested rules over detached Data Link row dictionaries.
"""
from __future__ import print_function

import io
import json
import math
import os
import re
import tempfile
import unicodedata

from bainona.data_link_logic import FIXED_FIELDS, column_id
from bainona.name_tokens import sanitize_filename

try:
    text_type = unicode
    string_types = (basestring,)
    integer_types = (int, long)
except NameError:
    text_type = str
    string_types = (str,)
    integer_types = (int,)


# =============================================================================
# OPERATOR DEFINITIONS BY STORAGE
# =============================================================================

TEXT_OPERATORS = (
    u'equals',
    u'not equals',
    u'contains',
    u'does not contain',
    u'begins with',
    u'ends with',
    u'is empty',
    u'is not empty',
)

NUMBER_OPERATORS = (
    u'=',
    u'≠',
    u'>',
    u'≥',
    u'<',
    u'≤',
    u'is empty',
    u'has value',
)

YESNO_OPERATORS = (
    u'is Yes',
    u'is No',
)

ELEMENTID_OPERATORS = (
    u'equals',
    u'not equals',
)

NO_VALUE_OPERATORS = set([
    u'is empty',
    u'is not empty',
    u'has value',
    u'is Yes',
    u'is No',
])

FLOAT_EPSILON = 1e-9


# =============================================================================
# STRING AND NORMALIZATION HELPERS
# =============================================================================

def _text(value):
    return u'' if value is None else text_type(value)


def _norm_text(value):
    """Case-insensitive, literal, Arabic-safe NFC string normalization."""
    val = _text(value)
    if hasattr(val, 'casefold'):
        val = val.casefold()
    else:
        val = val.lower()
    return unicodedata.normalize('NFC', val)


def spec_storage_type(spec):
    """Determine rule storage type: 'text', 'number', 'yesno', or 'element_id'.

    Detects Yes/No from SpecTypeId or legacy ParameterType in spec data_type/name.
    """
    if spec is None:
        return 'text'
    data_type = _text(spec.get('data_type', '')).lower()
    storage = _text(spec.get('storage', 'String'))
    if 'yesno' in data_type or 'boolean' in data_type:
        return 'yesno'
    if storage in ('Double', 'Integer'):
        return 'number'
    if storage == 'ElementId':
        return 'element_id'
    return 'text'


def operators_for_storage(storage_type):
    """Return the tuple of supported operators for a storage type."""
    if storage_type == 'number':
        return NUMBER_OPERATORS
    if storage_type == 'yesno':
        return YESNO_OPERATORS
    if storage_type == 'element_id':
        return ELEMENTID_OPERATORS
    return TEXT_OPERATORS


def operator_requires_value(operator):
    """Return whether the operator requires a user-typed value."""
    return operator not in NO_VALUE_OPERATORS


def _to_float(value):
    """Safely convert a number value to float."""
    if value is None:
        return None
    if isinstance(value, (float,) + integer_types) and not isinstance(value, bool):
        return float(value)
    try:
        val_str = _text(value).strip()
        if not val_str:
            return None
        return float(val_str)
    except (ValueError, TypeError):
        return None


# =============================================================================
# RULE EVALUATION
# =============================================================================

def _get_cell_and_storage(row, col_id, spec=None):
    """Extract cell dictionary and storage type for a column from a row.

    Handles both fixed row fields and parameter cells.
    Returns (cell_dict or None, storage_type).
    """
    if col_id in FIXED_FIELDS:
        val = row.get(col_id)
        has_val = val is not None and _text(val).strip() != u''
        cell = {
            'display': _text(val),
            'raw': val,
            'has_value': has_val,
            'storage': 'String'
        }
        return cell, 'text'

    cells = row.get('cells')
    if not isinstance(cells, dict) or col_id not in cells:
        # Cell is absent on this row
        return None, spec_storage_type(spec)

    cell = cells[col_id]
    if not isinstance(cell, dict):
        return None, spec_storage_type(spec)

    st = spec_storage_type(spec)
    # If spec is not provided, deduce from cell storage
    if spec is None:
        raw = cell.get('raw')
        disp = _text(cell.get('display'))
        cell_storage = cell.get('storage')
        if cell_storage == 'ElementId':
            st = 'element_id'
        elif cell_storage in ('Double', 'Integer'):
            if disp in (u'Yes', u'No') and raw in (0, 1):
                st = 'yesno'
            else:
                st = 'number'
        else:
            st = 'text'

    return cell, st


def evaluate_rule(row, rule, spec=None):
    """Evaluate a single rule against a Data Link row dictionary.

    Rule = {'column_id': 'key|owner', 'operator': operator, 'value': value}
    Absent cell rule: only 'is empty' matches; all other operators return False.
    """
    if not isinstance(row, dict) or not isinstance(rule, dict):
        return False

    col_id = rule.get('column_id') or rule.get('column')
    if not col_id:
        return False

    op = rule.get('operator')
    if not op:
        return False

    cell, storage = _get_cell_and_storage(row, col_id, spec)

    # Absent cell check: only 'is empty' matches
    if cell is None:
        return op == u'is empty'

    has_value = bool(cell.get('has_value'))
    display = _text(cell.get('display'))
    raw = cell.get('raw')

    # Normalize operator aliases
    if op == u'!=':
        op = u'≠'
    elif op == u'>=':
        op = u'≥'
    elif op == u'<=':
        op = u'≤'

    # Common empty / has value evaluation
    if op == u'is empty':
        if storage == 'text':
            return not display or not has_value
        elif storage == 'number':
            return raw is None or not has_value
        elif storage == 'yesno':
            return raw is None or not has_value
        elif storage == 'element_id':
            return not display or raw in (None, u'', u'-1', -1) or not has_value
        return not display

    if op == u'is not empty':
        if storage == 'text':
            return bool(display) and has_value
        elif storage == 'number':
            return raw is not None and has_value
        elif storage == 'yesno':
            return raw is not None and has_value
        elif storage == 'element_id':
            return bool(display) and raw not in (None, u'', u'-1', -1) and has_value
        return bool(display)

    if op == u'has value':
        return has_value and (raw is not None or bool(display))

    # Storage-specific evaluations
    rule_val = rule.get('value')

    if storage == 'text':
        c = _norm_text(display)
        v = _norm_text(rule_val)
        if op == u'equals':
            return c == v
        if op == u'not equals':
            return c != v
        if op == u'contains':
            return v in c
        if op == u'does not contain':
            return v not in c
        if op == u'begins with':
            return c.startswith(v)
        if op == u'ends with':
            return c.endswith(v)
        return False

    if storage == 'number':
        if not has_value or raw is None:
            return False
        r_num = _to_float(raw)
        v_num = _to_float(rule_val)
        if r_num is None or v_num is None:
            return False

        diff = r_num - v_num
        if op == u'=':
            return abs(diff) < FLOAT_EPSILON
        if op == u'≠':
            return abs(diff) >= FLOAT_EPSILON
        if op == u'>':
            return diff > FLOAT_EPSILON
        if op == u'≥':
            return diff >= -FLOAT_EPSILON
        if op == u'<':
            return diff < -FLOAT_EPSILON
        if op == u'≤':
            return diff <= FLOAT_EPSILON
        return False

    if storage == 'yesno':
        if not has_value or raw is None:
            return False
        disp_norm = _norm_text(display)
        is_true = raw == 1 or disp_norm in (u'yes', u'true', u'1')
        if op == u'is Yes':
            return is_true
        if op == u'is No':
            return not is_true
        return False

    if storage == 'element_id':
        c = _norm_text(display)
        v = _norm_text(rule_val)
        if op == u'equals':
            return c == v
        if op == u'not equals':
            return c != v
        return False

    return False


def evaluate(row, rule_set, specs_by_col=None):
    """Evaluate a nested rule set against a row dictionary.

    Set = {'join': 'and'|'or', 'items': [rule or set]}, nesting max 2 levels.
    Empty items list evaluates to True.
    """
    if not isinstance(rule_set, dict):
        return True

    items = rule_set.get('items', [])
    if not items:
        return True

    join = _text(rule_set.get('join', 'and')).lower()

    for item in items:
        if not isinstance(item, dict):
            continue
        # Check if item is a nested set
        if 'join' in item or 'items' in item:
            matched = evaluate(row, item, specs_by_col)
        else:
            col_id = item.get('column_id') or item.get('column')
            spec = specs_by_col.get(col_id) if specs_by_col else None
            matched = evaluate_rule(row, item, spec)

        if join == 'or' and matched:
            return True
        if join != 'or' and not matched:
            return False

    return join != 'or'


# =============================================================================
# EVALUATION FAILURES & BATCH EVALUATION
# =============================================================================

def record_failure(failures, kind, element_id, error_text):
    """Record an evaluation failure for an element.

    Remembers count, up to 5 example element ids, and the first error text.
    """
    kind_text = _text(kind)
    if kind_text not in failures:
        failures[kind_text] = {
            'kind': kind_text,
            'count': 0,
            'example_ids': [],
            'first_error': _text(error_text)
        }
    entry = failures[kind_text]
    entry['count'] += 1
    eid_str = _text(element_id)
    if eid_str and len(entry['example_ids']) < 5 and eid_str not in entry['example_ids']:
        entry['example_ids'].append(eid_str)
    if not entry.get('first_error'):
        entry['first_error'] = _text(error_text)


class FilterEvaluationResult(object):
    """Container for filter evaluation results, failures, and counts."""

    def __init__(self, matches, non_matches, failures, failure_count, total_count=0):
        self.matches = matches
        self.non_matches = non_matches
        self.failures = failures
        self.failure_count = failure_count
        self.matched_count = len(matches)
        self.total_count = total_count

    def __getitem__(self, key):
        if key == 'matches' or key == 0:
            return self.matches
        if key == 'non_matches' or key == 1:
            return self.non_matches
        if key == 'failures' or key == 2:
            return self.failures
        if key == 'failure_count':
            return self.failure_count
        if key == 'matched_count':
            return self.matched_count
        if key == 'total_count':
            return self.total_count
        raise KeyError(key)

    def get(self, key, default=None):
        try:
            return self[key]
        except KeyError:
            return default

    def __contains__(self, key):
        return key in ('matches', 'non_matches', 'failures', 'failure_count', 'matched_count', 'total_count')

    def __iter__(self):
        return iter((self.matches, self.non_matches, self.failures))

    def __len__(self):
        return 3

    def __repr__(self):
        return (u"<FilterEvaluationResult matches={0} non_matches={1} failures={2}>"
                .format(len(self.matches), len(self.non_matches), self.failure_count))


def evaluate_rows(rows, rule_set, specs_by_col=None):
    """Evaluate a rule set across a sequence of row dicts.

    Never crashes the whole filter if a single row or rule evaluation raises.
    Tracks matches, non-matches, and failed elements.
    Returns FilterEvaluationResult.
    """
    matches = []
    non_matches = []
    failures = {}
    failure_count = 0

    if not rows:
        return FilterEvaluationResult([], [], failures, 0, 0)

    for row in rows:
        eid = u''
        if isinstance(row, dict):
            eid = row.get('element_id') or row.get('unique_id') or u''

        # If parameter read already recorded an error on this row
        if isinstance(row, dict) and row.get('error'):
            record_failure(failures, u'reading a parameter value', eid, row.get('error'))
            failure_count += 1
            continue

        try:
            matched = evaluate(row, rule_set, specs_by_col)
            if matched:
                matches.append(row)
            else:
                non_matches.append(row)
        except Exception as ex:
            record_failure(failures, u'evaluating a rule', eid, text_type(ex))
            failure_count += 1

    return FilterEvaluationResult(matches, non_matches, failures, failure_count, len(rows))


evaluate_filter = evaluate_rows
run_filter = evaluate_rows


# =============================================================================
# VALIDATION
# =============================================================================

def rule_set_columns(rule_set):
    """Collect unique column_ids referenced anywhere in the rule set."""
    columns = []
    seen = set()

    def _collect(item):
        if not isinstance(item, dict):
            return
        if 'items' in item:
            for child in item.get('items', []):
                _collect(child)
        else:
            col = item.get('column_id') or item.get('column')
            if col and col not in seen:
                columns.append(col)
                seen.add(col)

    _collect(rule_set)
    return columns


def validate_set(rule_set, specs, depth=1):
    """Validate a rule set against available column specs.

    Returns a list of human-readable problem descriptions.
    """
    problems = []
    if not isinstance(rule_set, dict):
        return [u'Rule set must be a dictionary']

    if depth > 2:
        return [u'Rule set nesting exceeds maximum of 2 levels']

    join = _text(rule_set.get('join', '')).lower()
    if join not in ('and', 'or'):
        problems.append(u"Rule set join must be 'and' or 'or', got '{0}'".format(join))

    # Build available columns lookup
    spec_map = {}
    if isinstance(specs, (list, tuple)):
        for s in specs:
            if isinstance(s, dict):
                spec_map[column_id(s)] = s
    elif isinstance(specs, dict):
        spec_map = specs

    for col in FIXED_FIELDS:
        if col not in spec_map:
            spec_map[col] = {'key': col, 'name': col.replace('_', ' ').title(),
                             'owner': 'instance', 'storage': 'String'}

    items = rule_set.get('items')
    if not isinstance(items, (list, tuple)):
        problems.append(u'Rule set items must be a list')
        return problems

    for idx, item in enumerate(items):
        if not isinstance(item, dict):
            problems.append(u'Item #{0} in rule set is not a valid rule or group'.format(idx + 1))
            continue

        if 'join' in item or 'items' in item:
            # Nested set
            sub_problems = validate_set(item, spec_map, depth=depth + 1)
            problems.extend(sub_problems)
        else:
            # Rule
            col_id = item.get('column_id') or item.get('column')
            if not col_id:
                problems.append(u'Rule #{0} has no column selected'.format(idx + 1))
                continue

            if col_id not in spec_map:
                problems.append(u"Column '{0}' not found in model".format(col_id))
                continue

            spec = spec_map[col_id]
            st = spec_storage_type(spec)
            valid_ops = operators_for_storage(st)

            op = item.get('operator')
            if not op:
                problems.append(u"Rule on '{0}' has no operator".format(col_id))
                continue

            # Normalize alias
            norm_op = op
            if norm_op == u'!=':
                norm_op = u'≠'
            elif norm_op == u'>=':
                norm_op = u'≥'
            elif norm_op == u'<=':
                norm_op = u'≤'

            if norm_op not in valid_ops and op not in valid_ops:
                problems.append(u"Operator '{0}' is not valid for {1} column '{2}'".format(op, st, col_id))

            val = item.get('value')
            if operator_requires_value(norm_op):
                if val is None or _text(val).strip() == u'':
                    problems.append(u"Value missing for operator '{0}' on column '{1}'".format(op, col_id))
                elif st == 'number':
                    if _to_float(val) is None:
                        problems.append(u"Value '{0}' is not a valid number for column '{1}'".format(val, col_id))

    return problems


# =============================================================================
# PERSISTENCE (ATOMIC SAVE / LOAD / DELETE)
# =============================================================================

def normalise_rule_set(data):
    """Normalize rule set dictionary, enforcing version 1 schema.

    Returns (clean_rule_set_data, warnings).
    """
    warnings = []
    if not isinstance(data, dict):
        warnings.append(u'Invalid rule set data; defaults restored')
        data = {}

    version = data.get('version', 1)
    if (not isinstance(version, bool) and
            isinstance(version, integer_types + (float,)) and version > 1):
        raise ValueError('Rule set was saved by a newer Smart Filter')
    if isinstance(version, bool) or version != 1:
        warnings.append(u'Unknown rule set version; using version 1')

    name = _text(data.get('name', u'')).strip()
    scope = _text(data.get('scope', 'model')).lower()
    if scope not in ('model', 'view', 'selection'):
        scope = 'model'

    raw_cats = data.get('category_ids', [])
    cat_ids = []
    if isinstance(raw_cats, (list, tuple)):
        seen_cats = set()
        for cid in raw_cats:
            if isinstance(cid, string_types) and cid not in seen_cats:
                cat_ids.append(text_type(cid))
                seen_cats.add(cid)

    raw_set = data.get('rule_set')
    if not isinstance(raw_set, dict):
        raw_set = {'join': 'and', 'items': []}

    clean_set = _clean_set(raw_set, depth=1)

    result = {
        'version': 1,
        'name': name,
        'scope': scope,
        'category_ids': cat_ids,
        'rule_set': clean_set
    }
    return result, warnings


def _clean_set(set_obj, depth=1):
    """Recursively clean rule set structure, enforcing max 2 levels."""
    join = _text(set_obj.get('join', 'and')).lower()
    if join not in ('and', 'or'):
        join = 'and'

    items = []
    for item in set_obj.get('items', []):
        if not isinstance(item, dict):
            continue
        if ('join' in item or 'items' in item) and depth < 2:
            items.append(_clean_set(item, depth=depth + 1))
        else:
            col = item.get('column_id') or item.get('column')
            op = item.get('operator')
            val = item.get('value')
            if col and op:
                items.append({
                    'column_id': text_type(col),
                    'operator': text_type(op),
                    'value': val
                })

    return {'join': join, 'items': items}


def _ensure_folder(folder):
    if not os.path.isdir(folder):
        try:
            os.makedirs(folder)
        except OSError:
            if not os.path.isdir(folder):
                raise


def rules_dir(folder=None):
    """Return the rules directory path, ensuring it exists."""
    if folder is not None:
        _ensure_folder(folder)
        return folder
    root = os.environ.get('APPDATA') or os.path.expanduser('~')
    folder = os.path.join(root, 'Bainona', 'smart_filter', 'rules')
    _ensure_folder(folder)
    return folder


def safe_ruleset_filename(name):
    """A safe filename stem (no .json suffix), preserving Arabic characters."""
    name = _text(name).strip() if isinstance(name, string_types) else u''
    return sanitize_filename(name if name.rstrip(' .') else u'RuleSet')


def list_rule_sets(folder=None):
    """List saved rule sets as sorted (display_name, file_path) pairs."""
    target_dir = rules_dir(folder)
    if not os.path.isdir(target_dir):
        return []

    result = []
    for filename in os.listdir(target_dir):
        if not filename.lower().endswith('.json'):
            continue
        path = os.path.join(target_dir, filename)
        if not os.path.isfile(path):
            continue
        stem = text_type(os.path.splitext(filename)[0])
        name = stem
        try:
            with io.open(path, 'r', encoding='utf-8') as stream:
                data = json.load(stream)
            if isinstance(data, dict) and data.get('name'):
                name = _text(data['name'])
        except Exception:
            pass
        result.append((name, path))

    return sorted(result, key=lambda item: (item[0].lower(), item[0], item[1]))


def save_rule_set(rule_set_data, path):
    """Atomically save rule set data to a UTF-8 JSON file."""
    clean, _warnings = normalise_rule_set(rule_set_data)
    content = text_type(json.dumps(clean, ensure_ascii=False, indent=2))
    path = os.path.abspath(path)
    folder = os.path.dirname(path)
    _ensure_folder(folder)

    handle, temporary = tempfile.mkstemp(prefix='.smart-filter-', suffix='.tmp', dir=folder)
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
    """Load rule set data from a JSON file, returning (clean_data, warnings)."""
    try:
        with io.open(path, 'r', encoding='utf-8') as stream:
            data = json.load(stream)
    except (ValueError, UnicodeError):
        raise ValueError(u'Invalid rule set JSON: {0}'.format(os.path.basename(path)))
    return normalise_rule_set(data)


def delete_rule_set(path):
    """Delete a rule set file."""
    if os.path.exists(path):
        os.remove(path)


def apply_rule_set(rule_set_data, available_specs):
    """Inspect rule set against available specs, reporting missing columns."""
    clean, _ = normalise_rule_set(rule_set_data)
    cols_in_rules = rule_set_columns(clean.get('rule_set', {}))

    available_cols = set()
    for s in available_specs:
        if isinstance(s, dict):
            available_cols.add(column_id(s))
    for f in FIXED_FIELDS:
        available_cols.add(f)

    missing = [c for c in cols_in_rules if c not in available_cols]
    return clean, missing
