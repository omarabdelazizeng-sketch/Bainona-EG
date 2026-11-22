# -*- coding: utf-8 -*-
"""sp_file_logic.py -- Shared Parameter file parser, serializer, validator and operations.

Pure Python logic compatible with both IronPython 2.7 (inside Revit) and CPython 3
(offline test harness). No Revit API imports, no WPF imports.

Revit Shared Parameter File Format Specification:
------------------------------------------------
Lines are tab-delimited.
Header lines:
    # This is a Revit shared parameter file.
    # Do not edit manually.
    *META	VERSION	MINVERSION
    META	2	1
    *GROUP	ID	NAME
    GROUP	<int>	<name>
    *PARAM	GUID	NAME	DATATYPE	DATACATEGORY	GROUP	VISIBLE	DESCRIPTION	USERMODIFIABLE	HIDEWHENNOVALUE
    PARAM	<guid>	<name>	<datatype>	<datacategory>	<group_id>	<visible>	<description>	<usermodifiable>	<hidewhennovalue>

Older files lack the last columns (HIDEWHENNOVALUE, or DESCRIPTION / USERMODIFIABLE).
This module reads and preserves the exact column set from the file without upgrading
silently on save.
"""

from __future__ import print_function

import io
import os
import re
import shutil
import tempfile
import time
import uuid

# Python 2/3 unicode compatibility
try:
    text_type = unicode  # noqa: F821
except NameError:
    text_type = str

# Characters rejected by Revit in parameter names:
# \ : { } [ ] | ; < > ? ` ~ plus tabs and newlines.
FORBIDDEN_NAME_CHARS = set(u'\\:{}[];|<>?`~')
FORBIDDEN_WHITESPACE = set(u'\t\r\n')

# Common built-in shared parameter data types offered in the UI dropdown.
# ForgeTypeId strings (e.g. autodesk.spec.string:text-2.0.0) or custom strings
# are supported and preserved verbatim.
COMMON_DATATYPES = [
    'TEXT',
    'INTEGER',
    'NUMBER',
    'LENGTH',
    'AREA',
    'VOLUME',
    'ANGLE',
    'SLOPE',
    'CURRENCY',
    'SPEED',
    'TIME',
    'MASS',
    'MASS_DENSITY',
    'TEMPERATURE',
    'ELECTRICAL_CURRENT',
    'ELECTRICAL_POTENTIAL',
    'ELECTRICAL_POWER',
    'HVAC_POWER',
    'HVAC_TEMPERATURE',
    'YESNO',
    'URL',
    'MATERIAL',
    'IMAGE',
    'MULTILINETEXT',
]

# Module-level session backup registry: maps normalized file path -> True
_SESSION_BACKUPS = set()


# =============================================================================
# VALIDATION MODEL
# =============================================================================

class ValidationIssue(object):
    """Represents a single validation error or warning."""
    def __init__(self, field, message, guid=None, group_id=None, severity='error'):
        self.field = field
        self.message = message
        self.guid = guid
        self.group_id = group_id
        self.severity = severity  # 'error' or 'warning'

    def __repr__(self):
        return '<ValidationIssue {0} {1}: {2}>'.format(
            self.severity.upper(), self.field, self.message)


class ValidationResult(object):
    """Holds all validation issues for a model."""
    def __init__(self, issues=None):
        self.issues = issues or []

    @property
    def is_valid(self):
        """True when there are zero errors (warnings are permitted)."""
        return not any(i.severity == 'error' for i in self.issues)

    @property
    def has_warnings(self):
        return any(i.severity == 'warning' for i in self.issues)

    @property
    def errors(self):
        return [i for i in self.issues if i.severity == 'error']

    @property
    def warnings(self):
        return [i for i in self.issues if i.severity == 'warning']

    def issues_for_guid(self, guid):
        if not guid:
            return []
        g_low = guid.lower()
        return [i for i in self.issues if i.guid and i.guid.lower() == g_low]

    def errors_for_guid(self, guid):
        return [i for i in self.issues_for_guid(guid) if i.severity == 'error']

    def warnings_for_guid(self, guid):
        return [i for i in self.issues_for_guid(guid) if i.severity == 'warning']

    def errors_for_group(self, group_id):
        return [i for i in self.issues if i.group_id == group_id and i.severity == 'error']


# =============================================================================
# ENCODING & LINE ENDING DETECTION
# =============================================================================

def detect_encoding(raw_bytes):
    """Detect file encoding and BOM presence from raw bytes.

    Returns (encoding, has_bom).
    Revit writes UTF-16 LE with BOM (0xFF 0xFE). Some files are UTF-8 or UTF-8 BOM.
    """
    if raw_bytes.startswith(b'\xff\xfe'):
        return 'utf-16-le', True
    if raw_bytes.startswith(b'\xfe\xff'):
        return 'utf-16-be', True
    if raw_bytes.startswith(b'\xef\xbb\xbf'):
        return 'utf-8-sig', True

    # Try UTF-8 without BOM
    try:
        raw_bytes.decode('utf-8')
        return 'utf-8', False
    except UnicodeDecodeError:
        pass

    # Try UTF-16 LE without BOM
    try:
        raw_bytes.decode('utf-16-le')
        return 'utf-16-le', False
    except UnicodeDecodeError:
        pass

    # Fallback to latin-1 (lossless byte mapping)
    return 'latin-1', False


def decode_bytes(raw_bytes):
    """Decode raw bytes into text string and metadata.

    Returns (text, encoding, has_bom).
    """
    encoding, has_bom = detect_encoding(raw_bytes)
    if encoding == 'utf-16-le':
        # Skip 2-byte BOM if present
        payload = raw_bytes[2:] if has_bom else raw_bytes
        text = payload.decode('utf-16-le')
    elif encoding == 'utf-8-sig':
        # Skip 3-byte BOM
        text = raw_bytes[3:].decode('utf-8')
    elif encoding == 'utf-16-be':
        payload = raw_bytes[2:] if has_bom else raw_bytes
        text = payload.decode('utf-16-be')
    else:
        text = raw_bytes.decode(encoding)
    return text, encoding, has_bom


def detect_line_ending(text):
    """Detect predominant line ending (\\r\\n or \\n)."""
    if u'\r\n' in text:
        return u'\r\n'
    if u'\n' in text:
        return u'\n'
    return u'\r\n'


# =============================================================================
# PARSE & SERIALIZE
# =============================================================================

def parse(text_or_bytes):
    """Parse shared parameter file text (or raw bytes) into a data model.

    Model dictionary structure:
    {
        'meta': {'version': 2, 'minversion': 1, ...},
        'meta_columns': ['VERSION', 'MINVERSION'],
        'groups': [{'id': int, 'name': str}, ...],
        'group_columns': ['ID', 'NAME'],
        'columns': ['GUID', 'NAME', 'DATATYPE', 'DATACATEGORY', 'GROUP', 'VISIBLE', ...],
        'params': [{
            'guid': str,
            'name': str,
            'datatype': str,
            'datacategory': str,
            'group_id': int,
            'visible': int (0 or 1),
            'description': str,
            'usermodifiable': int (0 or 1),
            'hidewhennovalue': int (0 or 1)
        }, ...],
        'unknown_lines': [str, ...],
        'header_lines': [str, ...],
        'line_ending': '\\r\\n' | '\\n',
        'trailing_newline': bool,
        'encoding': str,
        'has_bom': bool,
        '_unknown_line_entries': [{'pos': str, 'line': str}, ...]
    }
    """
    encoding = 'utf-8'
    has_bom = False
    if isinstance(text_or_bytes, bytes):
        text, encoding, has_bom = decode_bytes(text_or_bytes)
    else:
        text = text_type(text_or_bytes)

    line_ending = detect_line_ending(text)
    trailing_newline = text.endswith(u'\r\n') or text.endswith(u'\n') or text.endswith(u'\r')

    # Normalize splitlines while keeping empty lines
    raw_lines = text.splitlines()

    header_lines = []
    meta = {'version': 2, 'minversion': 1}
    meta_columns = ['VERSION', 'MINVERSION']
    groups = []
    group_columns = ['ID', 'NAME']
    columns = [
        'GUID', 'NAME', 'DATATYPE', 'DATACATEGORY', 'GROUP',
        'VISIBLE', 'DESCRIPTION', 'USERMODIFIABLE', 'HIDEWHENNOVALUE'
    ]
    params = []
    unknown_lines = []
    unknown_line_entries = []

    current_section = 'header'

    for line in raw_lines:
        line_clean = line.strip('\r\n')

        # Check section headers
        if line_clean.startswith('*META'):
            current_section = 'meta'
            parts = line_clean.split('\t')
            if len(parts) > 1:
                meta_columns = parts[1:]
            continue

        if line_clean.startswith('*GROUP'):
            current_section = 'group'
            parts = line_clean.split('\t')
            if len(parts) > 1:
                group_columns = parts[1:]
            continue

        if line_clean.startswith('*PARAM'):
            current_section = 'param'
            parts = line_clean.split('\t')
            if len(parts) > 1:
                columns = parts[1:]
            continue

        # Data rows
        if line_clean.startswith('META\t') or line_clean == 'META':
            current_section = 'meta_data'
            parts = line_clean.split('\t')
            vals = parts[1:]
            for idx, col in enumerate(meta_columns):
                val = vals[idx] if idx < len(vals) else ''
                col_up = col.upper()
                meta[col] = val
                if col_up == 'VERSION':
                    try:
                        meta['version'] = int(val)
                    except Exception:
                        meta['version'] = val
                elif col_up == 'MINVERSION':
                    try:
                        meta['minversion'] = int(val)
                    except Exception:
                        meta['minversion'] = val
            continue

        if line_clean.startswith('GROUP\t') or line_clean == 'GROUP':
            current_section = 'group_data'
            parts = line_clean.split('\t')
            # GROUP <id> <name>
            gid_str = parts[1] if len(parts) > 1 else '0'
            gname = parts[2] if len(parts) > 2 else ''
            try:
                gid = int(gid_str)
            except Exception:
                gid = gid_str
            groups.append({'id': gid, 'name': gname})
            continue

        if line_clean.startswith('PARAM\t') or line_clean == 'PARAM':
            current_section = 'param_data'
            parts = line_clean.split('\t')
            vals = parts[1:]
            p_dict = {
                'guid': '',
                'name': '',
                'datatype': 'TEXT',
                'datacategory': '',
                'group_id': 1,
                'visible': 1,
                'description': '',
                'usermodifiable': 1,
                'hidewhennovalue': 0,
            }
            for idx, col in enumerate(columns):
                val = vals[idx] if idx < len(vals) else ''
                col_up = col.upper()
                if col_up == 'GUID':
                    p_dict['guid'] = val.strip()
                elif col_up == 'NAME':
                    p_dict['name'] = val
                elif col_up == 'DATATYPE':
                    p_dict['datatype'] = val
                elif col_up == 'DATACATEGORY':
                    p_dict['datacategory'] = val
                elif col_up == 'GROUP':
                    try:
                        p_dict['group_id'] = int(val)
                    except Exception:
                        p_dict['group_id'] = val
                elif col_up == 'VISIBLE':
                    try:
                        p_dict['visible'] = int(val)
                    except Exception:
                        p_dict['visible'] = 0 if val == '0' else 1
                elif col_up == 'DESCRIPTION':
                    p_dict['description'] = val
                elif col_up == 'USERMODIFIABLE':
                    try:
                        p_dict['usermodifiable'] = int(val)
                    except Exception:
                        p_dict['usermodifiable'] = 0 if val == '0' else 1
                elif col_up == 'HIDEWHENNOVALUE':
                    try:
                        p_dict['hidewhennovalue'] = int(val)
                    except Exception:
                        p_dict['hidewhennovalue'] = 1 if val == '1' else 0
                else:
                    p_dict[col.lower()] = val
            params.append(p_dict)
            continue

        # Header comments vs other unknown lines
        if current_section == 'header' and line_clean.startswith('#'):
            header_lines.append(line_clean)
        else:
            unknown_lines.append(line_clean)
            unknown_line_entries.append({
                'pos': current_section,
                'line': line_clean
            })

    # Default header lines if absent
    if not header_lines:
        header_lines = [
            u'# This is a Revit shared parameter file.',
            u'# Do not edit manually.'
        ]

    return {
        'meta': meta,
        'meta_columns': meta_columns,
        'groups': groups,
        'group_columns': group_columns,
        'columns': columns,
        'params': params,
        'unknown_lines': unknown_lines,
        'header_lines': header_lines,
        'line_ending': line_ending,
        'trailing_newline': trailing_newline,
        'encoding': encoding,
        'has_bom': has_bom,
        '_unknown_line_entries': unknown_line_entries
    }


def serialize(model):
    """Serialize the shared parameter data model back to a text string.

    Round-trips unedited files byte-for-byte. Preserves the original column
    structure (does not add HIDEWHENNOVALUE or DESCRIPTION/USERMODIFIABLE
    if the original file lacked them), line endings, and unknown lines.
    """
    line_ending = model.get('line_ending', u'\r\n')
    lines = []

    # 1. Header comments
    header_lines = model.get('header_lines') or [
        u'# This is a Revit shared parameter file.',
        u'# Do not edit manually.'
    ]
    for h in header_lines:
        lines.append(h)

    # Any unknown lines recorded in header
    for entry in model.get('_unknown_line_entries', []):
        if entry.get('pos') == 'header':
            lines.append(entry['line'])

    # 2. META section
    meta_cols = model.get('meta_columns') or ['VERSION', 'MINVERSION']
    lines.append(u'*META\t' + u'\t'.join(meta_cols))
    meta_vals = []
    meta = model.get('meta') or {}
    for col in meta_cols:
        col_up = col.upper()
        if col_up == 'VERSION':
            meta_vals.append(text_type(meta.get('version', meta.get('VERSION', 2))))
        elif col_up == 'MINVERSION':
            meta_vals.append(text_type(meta.get('minversion', meta.get('MINVERSION', 1))))
        else:
            meta_vals.append(text_type(meta.get(col, '')))
    lines.append(u'META\t' + u'\t'.join(meta_vals))

    for entry in model.get('_unknown_line_entries', []):
        if entry.get('pos') in ('meta', 'meta_data'):
            lines.append(entry['line'])

    # 3. GROUP section
    group_cols = model.get('group_columns') or ['ID', 'NAME']
    lines.append(u'*GROUP\t' + u'\t'.join(group_cols))
    for group in model.get('groups', []):
        gid = text_type(group.get('id', ''))
        gname = text_type(group.get('name', ''))
        lines.append(u'GROUP\t{0}\t{1}'.format(gid, gname))

    for entry in model.get('_unknown_line_entries', []):
        if entry.get('pos') in ('group', 'group_data'):
            lines.append(entry['line'])

    # 4. PARAM section
    cols = model.get('columns') or [
        'GUID', 'NAME', 'DATATYPE', 'DATACATEGORY', 'GROUP',
        'VISIBLE', 'DESCRIPTION', 'USERMODIFIABLE', 'HIDEWHENNOVALUE'
    ]
    lines.append(u'*PARAM\t' + u'\t'.join(cols))
    for p in model.get('params', []):
        tokens = []
        for col in cols:
            col_up = col.upper()
            if col_up == 'GUID':
                tokens.append(text_type(p.get('guid', '')))
            elif col_up == 'NAME':
                tokens.append(text_type(p.get('name', '')))
            elif col_up == 'DATATYPE':
                tokens.append(text_type(p.get('datatype', 'TEXT')))
            elif col_up == 'DATACATEGORY':
                tokens.append(text_type(p.get('datacategory', '')))
            elif col_up == 'GROUP':
                tokens.append(text_type(p.get('group_id', 1)))
            elif col_up == 'VISIBLE':
                v = p.get('visible', 1)
                tokens.append(u'1' if v else u'0')
            elif col_up == 'DESCRIPTION':
                tokens.append(text_type(p.get('description', '')))
            elif col_up == 'USERMODIFIABLE':
                um = p.get('usermodifiable', 1)
                tokens.append(u'1' if um else u'0')
            elif col_up == 'HIDEWHENNOVALUE':
                hn = p.get('hidewhennovalue', 0)
                tokens.append(u'1' if hn else u'0')
            else:
                tokens.append(text_type(p.get(col.lower(), '')))
        lines.append(u'PARAM\t' + u'\t'.join(tokens))

    for entry in model.get('_unknown_line_entries', []):
        if entry.get('pos') in ('param', 'param_data'):
            lines.append(entry['line'])

    # Any extra unknown_lines added manually to model['unknown_lines']
    known_entries = set(e['line'] for e in model.get('_unknown_line_entries', []))
    for uline in model.get('unknown_lines', []):
        if uline not in known_entries:
            lines.append(uline)

    output_text = line_ending.join(lines)
    if model.get('trailing_newline', True):
        output_text += line_ending

    return output_text


# =============================================================================
# VALIDATION
# =============================================================================

def is_valid_guid(guid_str):
    """Check whether a string represents a valid GUID format."""
    if not guid_str:
        return False
    try:
        val = uuid.UUID(str(guid_str).strip())
        return str(val).lower() == str(guid_str).strip().lower()
    except Exception:
        return False


def validate_parameter_name(name):
    """Validate a parameter name string.

    Returns (is_valid, error_message_or_None).
    """
    if not name or not name.strip():
        return False, 'Parameter name cannot be empty.'

    for ch in name:
        if ch in FORBIDDEN_NAME_CHARS:
            return False, "Parameter name contains invalid character: '{0}'".format(ch)
        if ch in FORBIDDEN_WHITESPACE:
            return False, 'Parameter name cannot contain tabs or newlines.'

    return True, None


def validate_group_name(name):
    """Validate a parameter group name string.

    Returns (is_valid, error_message_or_None).
    """
    if not name or not name.strip():
        return False, 'Group name cannot be empty.'

    for ch in name:
        if ch in FORBIDDEN_NAME_CHARS:
            return False, "Group name contains invalid character: '{0}'".format(ch)
        if ch in FORBIDDEN_WHITESPACE:
            return False, 'Group name cannot contain tabs or newlines.'

    return True, None


def validate(model):
    """Run full validation across all groups and parameters in a model.

    Checks:
    - Unique GUIDs per file (error on duplicates).
    - Valid GUID format (error on malformed GUIDs).
    - Non-empty names (error).
    - Names without tabs, newlines, or characters Revit rejects: \\ : { } [ ] | ; < > ? ` ~ (error).
    - Group IDs that exist (error if a parameter points to a non-existent group).
    - Unique parameter names per file (warning on duplicate names).
    - Unique group names (warning on duplicate group names).

    Returns a ValidationResult object.
    """
    issues = []
    groups = model.get('groups', [])
    params = model.get('params', [])

    # Group validation
    existing_group_ids = set()
    group_names_seen = {}
    for g in groups:
        gid = g.get('id')
        gname = g.get('name', '')
        existing_group_ids.add(gid)

        valid, err = validate_group_name(gname)
        if not valid:
            issues.append(ValidationIssue(
                field='group_name',
                message=err,
                group_id=gid,
                severity='error'
            ))

        g_lower = gname.strip().lower()
        if g_lower in group_names_seen:
            group_names_seen[g_lower].append(gid)
        else:
            group_names_seen[g_lower] = [gid]

    for g_lower, id_list in group_names_seen.items():
        if len(id_list) > 1:
            for gid in id_list:
                issues.append(ValidationIssue(
                    field='group_name',
                    message="Duplicate group name: '{0}'".format(g_lower),
                    group_id=gid,
                    severity='warning'
                ))

    # Parameter validation
    seen_guids = {}
    seen_names = {}

    for p in params:
        guid = p.get('guid', '').strip()
        name = p.get('name', '')
        gid = p.get('group_id')

        # GUID format
        if not is_valid_guid(guid):
            issues.append(ValidationIssue(
                field='guid',
                message="Invalid GUID format: '{0}'".format(guid),
                guid=guid,
                severity='error'
            ))

        # GUID uniqueness
        guid_lower = guid.lower()
        if guid_lower in seen_guids:
            seen_guids[guid_lower].append(guid)
        else:
            seen_guids[guid_lower] = [guid]

        # Name validation
        valid_name, name_err = validate_parameter_name(name)
        if not valid_name:
            issues.append(ValidationIssue(
                field='name',
                message=name_err,
                guid=guid,
                severity='error'
            ))

        # Name uniqueness (warning only, Revit allows duplicates across groups)
        name_lower = name.strip().lower()
        if name_lower in seen_names:
            seen_names[name_lower].append((guid, gid))
        else:
            seen_names[name_lower] = [(guid, gid)]

        # Group reference
        if gid not in existing_group_ids:
            issues.append(ValidationIssue(
                field='group',
                message="Parameter '{0}' references non-existent group ID {1}.".format(name, gid),
                guid=guid,
                severity='error'
            ))

    # Report duplicate GUID errors
    for guid_lower, guid_list in seen_guids.items():
        if len(guid_list) > 1:
            for g in guid_list:
                issues.append(ValidationIssue(
                    field='guid',
                    message="Duplicate GUID: '{0}'".format(g),
                    guid=g,
                    severity='error'
                ))

    # Report duplicate parameter name warnings
    for name_lower, guid_gid_list in seen_names.items():
        if len(guid_gid_list) > 1:
            for g, _ in guid_gid_list:
                issues.append(ValidationIssue(
                    field='name',
                    message="Duplicate parameter name: '{0}'".format(name_lower),
                    guid=g,
                    severity='warning'
                ))

    return ValidationResult(issues)


# =============================================================================
# MODEL OPERATIONS
# =============================================================================

def add_group(model, name):
    """Add a new group with the next available numeric ID.

    Returns the new group dict.
    """
    valid, err = validate_group_name(name)
    if not valid:
        raise ValueError(err)

    groups = model.get('groups', [])
    existing_ids = [g['id'] for g in groups if isinstance(g['id'], int)]
    next_id = (max(existing_ids) + 1) if existing_ids else 1

    new_group = {'id': next_id, 'name': name.strip()}
    groups.append(new_group)
    return new_group


def rename_group(model, group_id, new_name):
    """Rename an existing group by ID.

    Returns the updated group dict.
    """
    valid, err = validate_group_name(new_name)
    if not valid:
        raise ValueError(err)

    for g in model.get('groups', []):
        if g['id'] == group_id:
            g['name'] = new_name.strip()
            return g

    raise KeyError("Group ID {0} not found in model.".format(group_id))


def delete_group(model, group_id):
    """Delete an empty group. Raises ValueError if any parameters belong to it."""
    params = model.get('params', [])
    belonging = [p for p in params if p.get('group_id') == group_id]
    if belonging:
        raise ValueError(
            "Cannot delete group ID {0} because it contains {1} parameter(s). "
            "Move or delete them first.".format(group_id, len(belonging)))

    groups = model.get('groups', [])
    for idx, g in enumerate(groups):
        if g['id'] == group_id:
            del groups[idx]
            return True

    return False


def move_params_to_group(model, guids, target_group_id):
    """Move parameters identified by GUIDs to the target group ID.

    Returns the count of moved parameters.
    """
    groups = model.get('groups', [])
    if not any(g['id'] == target_group_id for g in groups):
        raise ValueError("Target group ID {0} does not exist.".format(target_group_id))

    guid_set = set(g.strip().lower() for g in guids)
    count = 0
    for p in model.get('params', []):
        if p.get('guid', '').strip().lower() in guid_set:
            p['group_id'] = target_group_id
            count += 1
    return count


def add_parameter(model, name, datatype='TEXT', group_id=None, visible=1,
                  description='', usermodifiable=1, hidewhennovalue=0, datacategory=''):
    """Add a new parameter with a newly generated UUID4 GUID.

    Returns the created parameter dict.
    """
    groups = model.get('groups', [])
    if group_id is None:
        if groups:
            group_id = groups[0]['id']
        else:
            default_group = add_group(model, 'Parameters')
            group_id = default_group['id']

    new_guid = str(uuid.uuid4())
    new_param = {
        'guid': new_guid,
        'name': name.strip(),
        'datatype': datatype,
        'datacategory': datacategory,
        'group_id': group_id,
        'visible': 1 if visible else 0,
        'description': description,
        'usermodifiable': 1 if usermodifiable else 0,
        'hidewhennovalue': 1 if hidewhennovalue else 0
    }
    model.setdefault('params', []).append(new_param)
    return new_param


def duplicate_parameter(model, source_guid):
    """Duplicate an existing parameter with a fresh UUID4 and a unique name.

    The new name appends ' copy' (or ' copy 2', ' copy 3', etc.) ensuring uniqueness.
    Returns the newly created parameter dict.
    """
    source = None
    source_guid_low = str(source_guid).strip().lower()
    for p in model.get('params', []):
        if p.get('guid', '').strip().lower() == source_guid_low:
            source = p
            break

    if not source:
        raise KeyError("Source parameter GUID '{0}' not found.".format(source_guid))

    existing_names = set(p.get('name', '').strip().lower() for p in model.get('params', []))
    base_name = source.get('name', '')
    candidate = u'{0} copy'.format(base_name)
    counter = 2
    while candidate.strip().lower() in existing_names:
        candidate = u'{0} copy {1}'.format(base_name, counter)
        counter += 1

    new_guid = str(uuid.uuid4())
    dup = dict(source)
    dup['guid'] = new_guid
    dup['name'] = candidate
    model.get('params', []).append(dup)
    return dup


def edit_parameter(model, guid, **kwargs):
    """Edit fields on an existing parameter.

    Allowed kwargs: name, datatype, datacategory, group_id, visible,
    description, usermodifiable, hidewhennovalue.
    """
    guid_low = str(guid).strip().lower()
    for p in model.get('params', []):
        if p.get('guid', '').strip().lower() == guid_low:
            for k, v in kwargs.items():
                p[k] = v
            return p
    raise KeyError("Parameter GUID '{0}' not found.".format(guid))


def delete_parameter(model, guid):
    """Delete a parameter by GUID.

    Note: Projects that already bound this shared parameter retain it;
    this only removes its definition from the text file.
    Returns True if found and removed, False otherwise.
    """
    guid_low = str(guid).strip().lower()
    params = model.get('params', [])
    for idx, p in enumerate(params):
        if p.get('guid', '').strip().lower() == guid_low:
            del params[idx]
            return True
    return False


def _ireplace(text, old, new):
    """Case-insensitive literal replacement of `old` with `new` in `text`."""
    if not old:
        return text
    result = []
    low_text = text.lower()
    low_old = old.lower()
    i = 0
    while True:
        j = low_text.find(low_old, i)
        if j == -1:
            result.append(text[i:])
            break
        result.append(text[i:j])
        result.append(new)
        i = j + len(old)
    return ''.join(result)


def find_replace_names(model, find_text, replace_text, match_case=False, preview_only=False):
    """Find and replace text inside parameter names (literal search).

    Returns a preview list of dictionaries:
    [{'guid': str, 'old_name': str, 'new_name': str, 'group_id': int}, ...]
    If preview_only is False, applies the replacement to model['params'].
    """
    if not find_text:
        return []

    preview = []
    for p in model.get('params', []):
        old_name = p.get('name', '')
        if match_case:
            if find_text in old_name:
                new_name = old_name.replace(find_text, replace_text)
            else:
                new_name = old_name
        else:
            new_name = _ireplace(old_name, find_text, replace_text)

        if new_name != old_name:
            preview.append({
                'guid': p.get('guid'),
                'old_name': old_name,
                'new_name': new_name,
                'group_id': p.get('group_id')
            })
            if not preview_only:
                p['name'] = new_name

    return preview


# =============================================================================
# FILE I/O & ATOMIC SAVE WITH BACKUP
# =============================================================================

def read_sp_file(file_path):
    """Read a shared parameter .txt file from disk.

    Detects encoding (UTF-16 LE BOM / UTF-8) and returns the parsed model dict
    with 'file_path' stored.
    """
    with open(file_path, 'rb') as f:
        raw_bytes = f.read()

    model = parse(raw_bytes)
    model['file_path'] = os.path.abspath(file_path)
    return model


def _atomic_replace(temp_path, target_path):
    """Replace target_path with temp_path safely across Python versions and OS."""
    if hasattr(os, 'replace'):
        os.replace(temp_path, target_path)
        return

    # IronPython / .NET fallback
    try:
        import System.IO
        System.IO.File.Copy(temp_path, target_path, True)
        try:
            System.IO.File.Delete(temp_path)
        except Exception:
            pass
        return
    except Exception:
        pass

    # Windows Python 2.7 fallback
    if os.path.exists(target_path):
        os.remove(target_path)
    os.rename(temp_path, target_path)


def save_sp_file(file_path, model, session_state=None, force_backup=False):
    """Safely save a shared parameter file.

    Features:
    1. Before the first save of a session, copies the original file to:
       "<name>.bak-<yyyymmdd-HHMMSS>.txt" in the same folder.
    2. Writes atomically to a temp file in the same directory, then replaces.
    3. Writes in the original encoding (UTF-16 LE / UTF-8) and BOM.
    4. Preserves the original column structure without upgrading silently.

    Returns dict {'saved_path': str, 'backup_path': str or None}.
    """
    if session_state is None:
        session_state = _SESSION_BACKUPS

    abs_path = os.path.abspath(file_path)
    norm_path = os.path.normcase(os.path.normpath(abs_path))
    folder = os.path.dirname(abs_path)
    if not os.path.isdir(folder):
        os.makedirs(folder)

    backup_path = None
    # Session backup: create once per session if original file exists
    if os.path.exists(abs_path) and (norm_path not in session_state or force_backup):
        base_name, _ = os.path.splitext(os.path.basename(abs_path))
        stamp = time.strftime('%Y%m%d-%H%M%S')
        backup_filename = u'{0}.bak-{1}.txt'.format(base_name, stamp)
        backup_path = os.path.join(folder, backup_filename)
        shutil.copy2(abs_path, backup_path)
        session_state.add(norm_path)

    # Serialize model to text
    text = serialize(model)

    # Encode according to model['encoding'] and model['has_bom']
    encoding = model.get('encoding', 'utf-16-le')
    has_bom = model.get('has_bom', True)

    if encoding == 'utf-16-le':
        bom = b'\xff\xfe' if has_bom else b''
        payload = text.encode('utf-16-le')
        raw_bytes = bom + payload
    elif encoding in ('utf-8-sig', 'utf-8'):
        bom = b'\xef\xbb\xbf' if has_bom or encoding == 'utf-8-sig' else b''
        payload = text.encode('utf-8')
        raw_bytes = bom + payload
    else:
        raw_bytes = text.encode(encoding)

    # Write to atomic temp file in same directory
    fd, temp_path = tempfile.mkstemp(prefix='sp_save_', suffix='.tmp', dir=folder)
    try:
        with os.fdopen(fd, 'wb') as f:
            f.write(raw_bytes)
        _atomic_replace(temp_path, abs_path)
    finally:
        if os.path.exists(temp_path):
            try:
                os.remove(temp_path)
            except Exception:
                pass

    model['file_path'] = abs_path
    return {'saved_path': abs_path, 'backup_path': backup_path}
