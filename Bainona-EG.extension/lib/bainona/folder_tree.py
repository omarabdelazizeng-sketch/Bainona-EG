# -*- coding: utf-8 -*-
"""Versioned folder tree profile schema, token resolver, and tolerant JSON store.

Handles versioned output folder trees, per-format defaults, per-source UniqueId overrides,
date/project/issue/sheet tokens with explicit empty-value rules, relative path validation,
empty folder creation lists, schema upgrades, and tolerant bad-JSON recovery.

Pure-Python module for Sheet Studio P2a+. No Revit API or WPF dependencies.
"""
import copy
import json
import os
import re
import unicodedata

from bainona.name_tokens import (
    TOKEN_PATTERN,
    WINDOWS_FORBIDDEN,
    WINDOWS_RESERVED,
    sanitize_filename,
)
from bainona.path_planner import validate_relative_folder, normalize_rel_path

try:
    text_type = unicode
    string_types = (basestring,)
    integer_types = (int, long)
except NameError:
    text_type = str
    string_types = (str,)
    integer_types = (int,)


FOLDER_TREE_SCHEMA_VERSION = 1

# Explicit empty-value rules for tokens in folder names
EMPTY_RULE_OMIT = 'omit_segment'
EMPTY_RULE_FALLBACK = 'fallback'
EMPTY_RULE_ERROR = 'error'
VALID_EMPTY_RULES = (EMPTY_RULE_OMIT, EMPTY_RULE_FALLBACK, EMPTY_RULE_ERROR)

DEFAULT_EMPTY_FALLBACK = 'Unassigned'

DEFAULT_TEMPLATES = [
    '{yyyy}-{MM}-{dd} {Purpose}',
    '{yyyy}-{MM}-{dd} {Purpose}/PDF',
    '{yyyy}-{MM}-{dd} {Purpose}/DWG',
    '{yyyy}-{MM}-{dd} {Purpose}/IFC',
    '{yyyy}-{MM}-{dd} {Purpose}/Excel',
]

DEFAULT_FORMAT_DEFAULTS = {
    'pdf': '{yyyy}-{MM}-{dd} {Purpose}/PDF',
    'dwg': '{yyyy}-{MM}-{dd} {Purpose}/DWG',
    'dgn': '{yyyy}-{MM}-{dd} {Purpose}/DWG',
    'dwf': '{yyyy}-{MM}-{dd} {Purpose}/DWG',
    'image': '{yyyy}-{MM}-{dd} {Purpose}/Images',
    'nwc': '{yyyy}-{MM}-{dd} {Purpose}/Navisworks',
    'ifc': '{yyyy}-{MM}-{dd} {Purpose}/IFC',
    'xlsx': '{yyyy}-{MM}-{dd} {Purpose}/Excel',
}


def _text(val):
    return u'' if val is None else text_type(val)


def sanitize_folder_segment(segment, replacement='_'):
    """Sanitize a single directory name segment under Windows rules."""
    seg = _text(segment).strip().rstrip(' .')
    if not seg:
        return ''
    clean = sanitize_filename(seg, replacement=replacement)
    # Check reserved name
    base = clean.split('.', 1)[0].upper()
    if base in WINDOWS_RESERVED:
        clean = replacement + clean
    return clean


class FolderTreeProfile(object):
    """Versioned profile configuration for output folder trees."""

    def __init__(self, name='Default', schema_version=FOLDER_TREE_SCHEMA_VERSION,
                 folder_templates=None, format_defaults=None, source_overrides=None,
                 empty_folders=None, empty_value_rule=EMPTY_RULE_OMIT,
                 empty_token_fallback=DEFAULT_EMPTY_FALLBACK):
        self.name = _text(name) or 'Default'
        self.schema_version = int(schema_version)
        self.folder_templates = list(folder_templates if folder_templates is not None else DEFAULT_TEMPLATES)
        self.format_defaults = dict(format_defaults if format_defaults is not None else DEFAULT_FORMAT_DEFAULTS)
        self.source_overrides = dict(source_overrides or {})
        self.empty_folders = list(empty_folders or [])

        rule = _text(empty_value_rule)
        if rule not in VALID_EMPTY_RULES:
            rule = EMPTY_RULE_OMIT
        self.empty_value_rule = rule
        self.empty_token_fallback = _text(empty_token_fallback) or DEFAULT_EMPTY_FALLBACK

    def to_dict(self):
        return {
            'schema_version': self.schema_version,
            'name': self.name,
            'folder_templates': list(self.folder_templates),
            'format_defaults': copy.deepcopy(self.format_defaults),
            'source_overrides': copy.deepcopy(self.source_overrides),
            'empty_folders': list(self.empty_folders),
            'empty_value_rule': self.empty_value_rule,
            'empty_token_fallback': self.empty_token_fallback,
        }

    @classmethod
    def from_dict(cls, data):
        return cls(
            name=data.get('name', 'Default'),
            schema_version=data.get('schema_version', FOLDER_TREE_SCHEMA_VERSION),
            folder_templates=data.get('folder_templates'),
            format_defaults=data.get('format_defaults'),
            source_overrides=data.get('source_overrides'),
            empty_folders=data.get('empty_folders'),
            empty_value_rule=data.get('empty_value_rule', EMPTY_RULE_OMIT),
            empty_token_fallback=data.get('empty_token_fallback', DEFAULT_EMPTY_FALLBACK),
        )


def validate_profile(profile_or_dict):
    """Validate profile structure and return a list of human-readable problem sentences."""
    data = profile_or_dict.to_dict() if hasattr(profile_or_dict, 'to_dict') else dict(profile_or_dict)
    problems = []

    templates = data.get('folder_templates', [])
    if not isinstance(templates, list):
        problems.append("Profile 'folder_templates' must be a list of paths.")
    else:
        for tpl in templates:
            ok, _, err = validate_relative_folder(_text(tpl))
            if not ok:
                problems.append("Folder template '{0}' is invalid: {1}".format(tpl, err))

    defaults = data.get('format_defaults', {})
    if not isinstance(defaults, dict):
        problems.append("Profile 'format_defaults' must be a dictionary.")
    else:
        for fmt, tpl in defaults.items():
            ok, _, err = validate_relative_folder(_text(tpl))
            if not ok:
                problems.append("Format default for '{0}' is invalid: {1}".format(fmt, err))

    overrides = data.get('source_overrides', {})
    if not isinstance(overrides, dict):
        problems.append("Profile 'source_overrides' must be a dictionary.")
    else:
        for uid, tpl in overrides.items():
            ok, _, err = validate_relative_folder(_text(tpl))
            if not ok:
                problems.append("Source override for '{0}' is invalid: {1}".format(uid, err))

    empty_dirs = data.get('empty_folders', [])
    if not isinstance(empty_dirs, list):
        problems.append("Profile 'empty_folders' must be a list of paths.")
    else:
        for tpl in empty_dirs:
            ok, _, err = validate_relative_folder(_text(tpl))
            if not ok:
                problems.append("Empty folder '{0}' is invalid: {1}".format(tpl, err))

    rule = data.get('empty_value_rule')
    if rule not in VALID_EMPTY_RULES:
        problems.append("Profile 'empty_value_rule' must be one of {0}.".format(VALID_EMPTY_RULES))

    return problems


def resolve_folder_template(template, context_tokens=None, row=None,
                            empty_value_rule=EMPTY_RULE_OMIT,
                            empty_token_fallback=DEFAULT_EMPTY_FALLBACK):
    """Resolve a folder template with token values applying the empty-value rule.

    Segments are resolved individually.
    - EMPTY_RULE_OMIT: if a segment becomes empty due to empty tokens, it is omitted.
    - EMPTY_RULE_FALLBACK: empty token values are replaced with empty_token_fallback.
    - EMPTY_RULE_ERROR: raises ValueError if any token resolves to an empty value.
    """
    tpl = normalize_rel_path(template)
    if not tpl:
        return ''

    # Combine context tokens with row tokens if provided
    combined_values = dict(context_tokens or {})
    if row:
        combined_values.update(row.get('token_values', {}))
        combined_values.update(row.get('params', {}))
        if 'number' in row:
            combined_values['Sheet Number'] = row['number']
            combined_values['Number'] = row['number']
        if 'name' in row:
            combined_values['Sheet Name'] = row['name']
            combined_values['Name'] = row['name']

    segments = tpl.split('/')
    resolved_segments = []

    for seg in segments:
        seg = seg.strip()
        if not seg:
            continue

        had_tokens = bool(TOKEN_PATTERN.search(seg))

        def replace_token(match):
            token_name = match.group(1).strip()
            val = combined_values.get(token_name)
            val_str = _text(val).strip() if val is not None else u''

            if not val_str:
                if empty_value_rule == EMPTY_RULE_ERROR:
                    raise ValueError("Token {{{0}}} resolved to an empty value in folder '{1}'."
                                     .format(token_name, template))
                elif empty_value_rule == EMPTY_RULE_FALLBACK:
                    return empty_token_fallback
                else:
                    # For OMIT rule, return empty string
                    return u''
            return val_str

        resolved_seg = TOKEN_PATTERN.sub(replace_token, seg).strip()

        # If rule was OMIT and segment became empty after having tokens: omit this segment
        if had_tokens and not resolved_seg and empty_value_rule == EMPTY_RULE_OMIT:
            continue

        clean_seg = sanitize_folder_segment(resolved_seg)
        if clean_seg:
            resolved_segments.append(clean_seg)

    result = '/'.join(resolved_segments)
    ok, norm, err = validate_relative_folder(result)
    if not ok:
        raise ValueError("Resolved folder '{0}' failed validation: {1}".format(result, err))
    return norm


def resolve_folder_for_source(profile, source_row, fmt, context_tokens=None):
    """Determine the target folder for a source row and format using profile rules."""
    uid = _text(source_row.get('unique_id') or source_row.get('id') or '')
    fmt_key = _text(fmt).lower()

    # 1. Source UniqueId override
    if uid and uid in profile.source_overrides:
        template = profile.source_overrides[uid]
    # 2. Format default
    elif fmt_key in profile.format_defaults:
        template = profile.format_defaults[fmt_key]
    # 3. Fallback to format name
    else:
        template = fmt_key.upper()

    return resolve_folder_template(
        template,
        context_tokens=context_tokens,
        row=source_row,
        empty_value_rule=profile.empty_value_rule,
        empty_token_fallback=profile.empty_token_fallback,
    )


def get_folders_to_create(profile, context_tokens=None, planned_folders=None):
    """Compute complete, sorted, unique list of relative folders to create on disk."""
    to_create = set()

    # 1. Empty folders explicitly declared in profile
    for tpl in profile.empty_folders:
        try:
            resolved = resolve_folder_template(
                tpl,
                context_tokens=context_tokens,
                empty_value_rule=profile.empty_value_rule,
                empty_token_fallback=profile.empty_token_fallback,
            )
            if resolved:
                to_create.add(resolved)
        except Exception:
            pass

    # 2. Folder templates that do not require per-file tokens
    for tpl in profile.folder_templates:
        try:
            resolved = resolve_folder_template(
                tpl,
                context_tokens=context_tokens,
                empty_value_rule=profile.empty_value_rule,
                empty_token_fallback=profile.empty_token_fallback,
            )
            if resolved:
                to_create.add(resolved)
        except Exception:
            pass

    # 3. Any folders planned for actual files
    for fld in planned_folders or []:
        norm = normalize_rel_path(fld)
        if norm:
            to_create.add(norm)

    # Also add intermediate parent folders
    all_parents = set(to_create)
    for folder in to_create:
        parts = folder.split('/')
        for i in range(1, len(parts)):
            all_parents.add('/'.join(parts[:i]))

    return sorted(all_parents)


def restore_profile_json(data_or_str):
    """Tolerantly restore a FolderTreeProfile from JSON string or dict.

    Handles bad JSON, corrupt data, older schema versions, and missing fields.
    Never raises an unhandled exception.
    """
    if isinstance(data_or_str, string_types):
        try:
            parsed = json.loads(data_or_str)
        except Exception:
            # Corrupted JSON: return clean default profile
            return FolderTreeProfile()
    elif isinstance(data_or_str, dict):
        parsed = dict(data_or_str)
    else:
        return FolderTreeProfile()

    if not isinstance(parsed, dict):
        return FolderTreeProfile()

    # Version upgrade path
    ver = parsed.get('schema_version', 0)
    if ver < FOLDER_TREE_SCHEMA_VERSION:
        # Migrate older fields if any
        if 'templates' in parsed and 'folder_templates' not in parsed:
            parsed['folder_templates'] = parsed.pop('templates')
        if 'defaults' in parsed and 'format_defaults' not in parsed:
            parsed['format_defaults'] = parsed.pop('defaults')
        parsed['schema_version'] = FOLDER_TREE_SCHEMA_VERSION

    # Tolerantly fill missing or corrupted fields
    name = _text(parsed.get('name')) or 'Default'
    templates = parsed.get('folder_templates')
    if not isinstance(templates, list):
        templates = DEFAULT_TEMPLATES

    fmt_defaults = parsed.get('format_defaults')
    if not isinstance(fmt_defaults, dict):
        fmt_defaults = DEFAULT_FORMAT_DEFAULTS

    overrides = parsed.get('source_overrides')
    if not isinstance(overrides, dict):
        overrides = {}

    empty_dirs = parsed.get('empty_folders')
    if not isinstance(empty_dirs, list):
        empty_dirs = []

    rule = parsed.get('empty_value_rule')
    if rule not in VALID_EMPTY_RULES:
        rule = EMPTY_RULE_OMIT

    fallback = _text(parsed.get('empty_token_fallback')) or DEFAULT_EMPTY_FALLBACK

    return FolderTreeProfile(
        name=name,
        schema_version=FOLDER_TREE_SCHEMA_VERSION,
        folder_templates=templates,
        format_defaults=fmt_defaults,
        source_overrides=overrides,
        empty_folders=empty_dirs,
        empty_value_rule=rule,
        empty_token_fallback=fallback,
    )


def save_profile(profile, path):
    """Serialize profile to JSON file with UTF-8 encoding."""
    path = os.path.abspath(path)
    parent = os.path.dirname(path)
    if not os.path.exists(parent):
        os.makedirs(parent)

    payload = json.dumps(profile.to_dict(), indent=2, ensure_ascii=False)
    payload_bytes = payload.encode('utf-8') if isinstance(payload, text_type) else payload
    with open(path, 'wb') as fp:
        fp.write(payload_bytes)


def load_profile(path):
    """Load profile from path using tolerant JSON restore."""
    if not os.path.exists(path):
        return FolderTreeProfile()
    try:
        with open(path, 'rb') as fp:
            raw = fp.read().decode('utf-8')
        return restore_profile_json(raw)
    except Exception:
        return FolderTreeProfile()
