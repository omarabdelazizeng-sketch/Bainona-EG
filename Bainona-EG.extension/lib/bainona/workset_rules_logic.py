# -*- coding: utf-8 -*-
"""workset_rules_logic.py -- Pure business logic for Workset Rules.

Evaluates ordered rules against element facts and plans workset assignments.
Runs under both IronPython 2.7 (inside Revit) and CPython 3 (offline tests).
No Revit API references belong in this module.
"""

from __future__ import absolute_import

import copy
import fnmatch
import io
import json
import os
import re
import tempfile

try:
    unicode
except NameError:
    unicode = str

try:
    string_types = (basestring,)
except NameError:
    string_types = (str,)

SCHEMA_VERSION = 1
DEFAULT_FOLDER_NAME = 'workset_rules'


def to_unicode(val):
    """Safely convert any value to unicode string."""
    if val is None:
        return u''
    if isinstance(val, unicode):
        return val
    if isinstance(val, bytes):
        return val.decode('utf-8', 'replace')
    return unicode(val)


def normalize_pattern(pattern):
    """Normalize a pattern string, stripping leading/trailing whitespace."""
    if pattern is None:
        return u''
    return to_unicode(pattern).strip()


def match_pattern(text, pattern, op='wildcard'):
    """Match a text against a pattern.

    Supports:
      - Empty or None pattern matches anything (returns True).
      - Case-insensitive comparison.
      - Explicit ops: 'contains', 'starts_with', 'ends_with', 'equals'.
      - Pattern prefixes: 'contains:', 'starts:', 'ends:', 'equals:'.
      - Wildcards '*' and '?' via fnmatchcase.
      - Default when no wildcard/prefix: substring contains.
    """
    if pattern is None:
        return True
    pattern_str = normalize_pattern(pattern)
    if not pattern_str:
        return True

    text_str = to_unicode(text)

    # Check for prefix syntax in pattern string if op is default wildcard
    lower_pat = pattern_str.lower()
    if lower_pat.startswith(u'contains:'):
        op = 'contains'
        pattern_str = pattern_str[9:].strip()
    elif lower_pat.startswith(u'starts:') or lower_pat.startswith(u'startswith:'):
        op = 'starts_with'
        pattern_str = pattern_str[pattern_str.find(u':') + 1:].strip()
    elif lower_pat.startswith(u'ends:') or lower_pat.startswith(u'endswith:'):
        op = 'ends_with'
        pattern_str = pattern_str[pattern_str.find(u':') + 1:].strip()
    elif lower_pat.startswith(u'equals:') or lower_pat.startswith(u'exact:'):
        op = 'equals'
        pattern_str = pattern_str[pattern_str.find(u':') + 1:].strip()

    t_low = text_str.lower()
    p_low = pattern_str.lower()

    if op == 'contains':
        return p_low in t_low
    if op in ('starts_with', 'startswith'):
        return t_low.startswith(p_low)
    if op in ('ends_with', 'endswith'):
        return t_low.endswith(p_low)
    if op in ('equals', 'exact'):
        return t_low == p_low

    # Wildcard mode
    if u'*' in p_low or u'?' in p_low:
        return fnmatch.fnmatchcase(t_low, p_low)

    # If no wildcards or prefix, treat as literal contains
    return p_low in t_low


def match_parameter(params_dict, param_condition):
    """Match element parameter values against a condition dict.

    param_condition schema:
      {
        'key': 'builtin:...', 'guid:...', 'parameter:...',
        'op': 'equals' | 'contains' | 'empty' | 'not empty',
        'value': '<expected string>'
      }
    """
    if not param_condition:
        return True
    key = param_condition.get('key')
    if not key:
        return True

    op = to_unicode(param_condition.get('op', 'equals')).strip().lower()
    expected = to_unicode(param_condition.get('value', u'')).strip().lower()

    params = params_dict or {}
    actual_val = params.get(key)
    has_val = actual_val is not None and to_unicode(actual_val).strip() != u''

    if op == 'empty':
        return not has_val
    if op in ('not empty', 'not_empty'):
        return has_val

    actual_str = to_unicode(actual_val).strip().lower()
    if op == 'equals':
        return actual_str == expected
    if op == 'contains':
        return expected in actual_str

    return False


def match_rule(element_facts, rule):
    """Evaluate whether element_facts satisfies all filters of rule.

    element_facts schema:
      {
        'category_id': int,
        'family': str,
        'type': str,
        'level': str,
        'params': {key: display_str},
        'current_workset': str,
        'is_pinned': bool
      }

    rule schema:
      {
        'enabled': bool,
        'category_ids': [int, ...] (empty = any),
        'family_pattern': str,
        'type_pattern': str,
        'level_names': [str, ...] (empty = any),
        'parameter': {key, op, value},
        'target_workset_name': str
      }
    """
    if not rule.get('enabled', True):
        return False

    # Target workset must be specified
    target = to_unicode(rule.get('target_workset_name', u'')).strip()
    if not target:
        return False

    # Category filter
    cat_ids = rule.get('category_ids')
    if cat_ids:
        elem_cat = element_facts.get('category_id')
        if elem_cat is None or elem_cat not in cat_ids:
            return False

    # Family pattern filter
    fam_pat = rule.get('family_pattern')
    if fam_pat:
        if not match_pattern(element_facts.get('family', u''), fam_pat):
            return False

    # Type pattern filter
    typ_pat = rule.get('type_pattern')
    if typ_pat:
        if not match_pattern(element_facts.get('type', u''), typ_pat):
            return False

    # Level filter
    levels = rule.get('level_names')
    if levels:
        elem_level = to_unicode(element_facts.get('level', u'')).strip().lower()
        level_set = set(to_unicode(lvl).strip().lower() for lvl in levels if lvl)
        if level_set and elem_level not in level_set:
            return False

    # Parameter condition filter
    param_cond = rule.get('parameter')
    if param_cond and param_cond.get('key'):
        if not match_parameter(element_facts.get('params', {}), param_cond):
            return False

    return True


def evaluate_rules(element_facts_list, rules):
    """Evaluate ordered rules against element facts.

    Rule Evaluation Policy:
      FIRST matching enabled rule wins.
      Elements where current_workset == target_workset are excluded from plan.

    Returns:
      plan: list of dicts:
        {
          'element_id': int,
          'unique_id': str,
          'category_name': str,
          'family': str,
          'type': str,
          'level': str,
          'from': str (current workset),
          'to': str (target workset),
          'rule_index': int (0-based),
          'rule_number': int (1-based)
        }
      summary: dict with 'per_rule', 'per_target', and 'total'.
    """
    plan = []
    summary_per_rule = {}
    summary_per_target = {}

    for elem in element_facts_list:
        for idx, rule in enumerate(rules):
            if not rule.get('enabled', True):
                continue
            if match_rule(elem, rule):
                target_ws = to_unicode(rule.get('target_workset_name', u'')).strip()
                current_ws = to_unicode(elem.get('current_workset', u'')).strip()

                # Record match in summary
                summary_per_rule[idx] = summary_per_rule.get(idx, 0) + 1

                # If element is already on target workset, exclude from plan
                if current_ws.lower() != target_ws.lower():
                    summary_per_target[target_ws] = summary_per_target.get(target_ws, 0) + 1
                    plan.append({
                        'element_id': elem.get('element_id'),
                        'unique_id': elem.get('unique_id', u''),
                        'category_id': elem.get('category_id'),
                        'category_name': elem.get('category_name', u''),
                        'family': elem.get('family', u''),
                        'type': elem.get('type', u''),
                        'level': elem.get('level', u''),
                        'from': current_ws,
                        'to': target_ws,
                        'rule_index': idx,
                        'rule_number': idx + 1,
                        'is_pinned': elem.get('is_pinned', False),
                    })
                break  # FIRST matching enabled rule wins

    summary = {
        'total': len(plan),
        'per_rule': summary_per_rule,
        'per_target': summary_per_target,
    }
    return plan, summary


# =============================================================================
# RULE SETS STORAGE (JSON v1)
# =============================================================================

def default_rule(name=u'New Rule'):
    """Return a default rule dictionary."""
    return {
        'enabled': True,
        'name': name,
        'category_ids': [],
        'family_pattern': u'',
        'type_pattern': u'',
        'level_names': [],
        'parameter': {
            'key': u'',
            'name': u'',
            'op': 'equals',
            'value': u'',
        },
        'target_workset_name': u'',
    }


def rules_directory(base_dir=None):
    """Return the directory path for saved rule sets."""
    if base_dir:
        return base_dir
    appdata = os.environ.get('APPDATA') or os.path.expanduser('~')
    return os.path.join(appdata, 'Bainona', DEFAULT_FOLDER_NAME)


def sanitize_filename(name):
    """Sanitize a name for safe file storage."""
    name = to_unicode(name).strip()
    return re.sub(r'[\\/*?:"<>|]', '_', name)


def _rule_set_path(name, base_dir=None):
    clean_name = sanitize_filename(name)
    if not clean_name:
        raise ValueError('Rule set name cannot be empty.')
    return os.path.join(rules_directory(base_dir), clean_name + '.json')


def validate_rule(rule):
    """Validate a single rule structure."""
    if not isinstance(rule, dict):
        raise ValueError('Rule must be an object.')
    category_ids = rule.get('category_ids')
    if category_ids is not None and not isinstance(category_ids, list):
        raise ValueError('category_ids must be a list.')
    level_names = rule.get('level_names')
    if level_names is not None and not isinstance(level_names, list):
        raise ValueError('level_names must be a list.')
    param = rule.get('parameter')
    if param is not None and not isinstance(param, dict):
        raise ValueError('parameter condition must be an object.')


def validate_rule_set(data):
    """Validate a loaded rule set structure."""
    if not isinstance(data, dict):
        raise ValueError('Rule set data must be a JSON object.')
    version = data.get('version')
    if version != SCHEMA_VERSION:
        raise ValueError('Unsupported rule set version: {0} (expected {1})'.format(version, SCHEMA_VERSION))
    rules = data.get('rules')
    if not isinstance(rules, list):
        raise ValueError('Rule set must contain a "rules" list.')
    for r in rules:
        validate_rule(r)
    return True


def _atomic_save_json(path, data):
    """Atomically save JSON data to path (IronPython + CPython safe)."""
    directory = os.path.dirname(path)
    if not os.path.isdir(directory):
        os.makedirs(directory)

    handle, temp_path = tempfile.mkstemp(prefix='.ruleset-', suffix='.tmp', dir=directory)
    os.close(handle)
    try:
        with io.open(temp_path, 'w', encoding='utf-8') as stream:
            content = to_unicode(json.dumps(data, ensure_ascii=False, indent=2))
            stream.write(content)
            stream.flush()

        if hasattr(os, 'replace'):
            os.replace(temp_path, path)
        elif os.path.exists(path):
            try:
                from System.IO import File
                File.Replace(temp_path, path, None)
            except Exception:
                os.remove(path)
                os.rename(temp_path, path)
        else:
            os.rename(temp_path, path)
    finally:
        if os.path.exists(temp_path):
            try:
                os.remove(temp_path)
            except Exception:
                pass


def list_rule_sets(base_dir=None):
    """Return sorted list of available rule set names."""
    folder = rules_directory(base_dir)
    if not os.path.isdir(folder):
        return []
    names = []
    for fn in os.listdir(folder):
        if fn.lower().endswith('.json') and not fn.startswith('.'):
            names.append(fn[:-5])
    return sorted(names, key=lambda n: n.lower())


def load_rule_set(name, base_dir=None):
    """Load a rule set by name. Returns dict with version, name, and rules."""
    path = _rule_set_path(name, base_dir)
    if not os.path.isfile(path):
        raise IOError('Rule set "{0}" not found at {1}'.format(name, path))

    with io.open(path, 'r', encoding='utf-8') as stream:
        data = json.load(stream)

    validate_rule_set(data)
    return data


def save_rule_set(name, rules, base_dir=None):
    """Atomically save rules under the given name."""
    clean_name = sanitize_filename(name)
    if not clean_name:
        raise ValueError('Please specify a valid rule set name.')

    data = {
        'version': SCHEMA_VERSION,
        'name': clean_name,
        'rules': copy.deepcopy(rules),
    }
    validate_rule_set(data)
    path = _rule_set_path(clean_name, base_dir)
    _atomic_save_json(path, data)
    return path


def delete_rule_set(name, base_dir=None):
    """Delete a rule set file."""
    path = _rule_set_path(name, base_dir)
    if os.path.isfile(path):
        os.remove(path)
        return True
    return False


def import_rule_set(file_path):
    """Import and validate a rule set from an external JSON file path."""
    if not os.path.isfile(file_path):
        raise IOError('File not found: {0}'.format(file_path))

    with io.open(file_path, 'r', encoding='utf-8') as stream:
        data = json.load(stream)

    validate_rule_set(data)
    return data


def export_rule_set(file_path, rules, name=None):
    """Export rules to a target JSON file path."""
    data = {
        'version': SCHEMA_VERSION,
        'name': to_unicode(name or os.path.splitext(os.path.basename(file_path))[0]),
        'rules': copy.deepcopy(rules),
    }
    validate_rule_set(data)
    _atomic_save_json(file_path, data)
    return file_path
