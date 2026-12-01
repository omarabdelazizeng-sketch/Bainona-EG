# -*- coding: utf-8 -*-
"""Pure helpers for Family Health check and audit reporting.

Compatible with IronPython 2.7 (Revit runtime) and CPython 3 (offline tests).
No Revit API imports here; all logic is deterministic and testable offline.
"""

from __future__ import print_function

import io
import os
import re
import unicodedata

try:
    text_type = unicode
    string_types = (basestring,)
except NameError:
    text_type = str
    string_types = (str,)

from bainona.xlsx_core import WorksheetSpec, write_workbook


# -----------------------------------------------------------------------------
# CONSTANTS & SEVERITY
# -----------------------------------------------------------------------------

SEVERITY_INFO = 'info'
SEVERITY_WARN = 'warn'

CHECK_NO_INSTANCES = 'no_instances'
CHECK_UNUSED_TYPES = 'unused_types'
CHECK_IN_PLACE = 'in_place'
CHECK_MANY_TYPES = 'many_types'
CHECK_DUPLICATE_NAME = 'duplicate_name'
CHECK_NAME_CHARACTERS = 'name_characters'
CHECK_NAME_MATCHES_TYPE = 'name_matches_type'

ALL_CHECKS = (
    CHECK_NO_INSTANCES,
    CHECK_UNUSED_TYPES,
    CHECK_IN_PLACE,
    CHECK_MANY_TYPES,
    CHECK_DUPLICATE_NAME,
    CHECK_NAME_CHARACTERS,
    CHECK_NAME_MATCHES_TYPE,
)

CHECK_LABELS = {
    CHECK_NO_INSTANCES: u'No placed instances',
    CHECK_UNUSED_TYPES: u'Types with no instances',
    CHECK_IN_PLACE: u'In-place family (warn)',
    CHECK_MANY_TYPES: u'Many types (> threshold)',
    CHECK_DUPLICATE_NAME: u'Duplicate name pattern',
    CHECK_NAME_CHARACTERS: u'Invalid / non-ASCII name characters',
    CHECK_NAME_MATCHES_TYPE: u'Family name equals type name of another family',
}

CHECK_SEVERITY = {
    CHECK_NO_INSTANCES: SEVERITY_INFO,
    CHECK_UNUSED_TYPES: SEVERITY_INFO,
    CHECK_IN_PLACE: SEVERITY_WARN,
    CHECK_MANY_TYPES: SEVERITY_WARN,
    CHECK_DUPLICATE_NAME: SEVERITY_WARN,
    CHECK_NAME_CHARACTERS: SEVERITY_WARN,
    CHECK_NAME_MATCHES_TYPE: SEVERITY_WARN,
}

# Windows forbidden characters in file/directory names: < > : " / \ | ? *
WINDOWS_FORBIDDEN = frozenset(u'<>:"/\\|?*')

DEFAULT_MAX_TYPES = 50


def _text(val):
    if val is None:
        return u''
    if isinstance(val, text_type):
        return val
    try:
        return text_type(val)
    except Exception:
        try:
            return text_type(str(val), 'utf-8')
        except Exception:
            return text_type(str(val))


# -----------------------------------------------------------------------------
# FINDING DATA MODEL
# -----------------------------------------------------------------------------

class HealthFinding(object):
    """A single health finding for a family."""

    def __init__(self, check_id, message, severity=SEVERITY_WARN):
        self.check_id = check_id
        self.message = _text(message)
        self.severity = severity

    def to_dict(self):
        return {
            'check_id': self.check_id,
            'message': self.message,
            'severity': self.severity,
        }

    def __repr__(self):
        return u"HealthFinding(check={0}, severity={1}, message={2})".format(
            self.check_id, self.severity, repr(self.message)
        )

    def __eq__(self, other):
        if not isinstance(other, HealthFinding):
            return False
        return (self.check_id == other.check_id and
                self.severity == other.severity and
                self.message == other.message)


# -----------------------------------------------------------------------------
# ROW DATA MODEL
# -----------------------------------------------------------------------------

def make_family_health_row(
    id,
    name,
    category=u'(root)',
    is_in_place=False,
    is_editable=True,
    type_count=0,
    unused_type_count=0,
    instance_count=0,
    nested_family_count=None,
    is_shared=False,
    host_kind='none',
    type_names=None,
    purge_candidate=None
):
    """Construct a validated family health dictionary."""
    row = {
        'id': int(id) if id is not None else 0,
        'name': _text(name),
        'category': _text(category) if category else u'(root)',
        'is_in_place': bool(is_in_place),
        'is_editable': bool(is_editable),
        'type_count': int(type_count) if type_count is not None else 0,
        'unused_type_count': int(unused_type_count) if unused_type_count is not None else 0,
        'instance_count': int(instance_count) if instance_count is not None else 0,
        'nested_family_count': int(nested_family_count) if nested_family_count is not None else None,
        'is_shared': bool(is_shared),
        'host_kind': str(host_kind).lower() if host_kind else 'none',
        'type_names': [_text(t) for t in (type_names or [])],
        'purge_candidate': purge_candidate,
        'findings': [],
        'findings_text': u'',
        'has_problems': False,
        'has_warnings': False,
    }
    return row


# -----------------------------------------------------------------------------
# NAME NORMALIZATION (DUPLICATE DETECTION)
# -----------------------------------------------------------------------------

_COPY_PATTERNS = [
    re.compile(r'\s*-\s*copy$', re.IGNORECASE),
    re.compile(r'\s+copy$', re.IGNORECASE),
    re.compile(r'\s*\(\d+\)$'),
    re.compile(r'\s*_\d+$'),
    re.compile(r'\s+\d+$'),
    re.compile(r'\d+$'),
]


def normalize_family_name(name):
    """Normalize family name to detect duplicate variants.

    Rules:
    - Case-insensitive (lowercased)
    - Strips whitespace and collapses multiple spaces
    - Removes duplicate suffixes in a loop:
      - ' - Copy' / '-copy' / ' copy'
      - '(1)', '(2)', etc.
      - '_1', '_2', etc.
      - ' 1', ' 2', etc.
      - trailing digits
    - Preserves stem if removal would leave empty string.
    """
    raw = _text(name).strip().lower()
    if not raw:
        return u''

    s = raw
    changed = True
    while changed:
        changed = False
        for pat in _COPY_PATTERNS:
            sub = pat.sub(u'', s).rstrip()
            if sub and sub != s:
                s = sub
                changed = True
                break

    # Collapse consecutive spaces
    s = re.sub(r'\s+', u' ', s).strip()
    return s if s else raw


# -----------------------------------------------------------------------------
# INDIVIDUAL HEALTH CHECKS
# -----------------------------------------------------------------------------

def is_purge_candidate(family_id, symbol_ids, unused_ids):
    """Tri-state Revit purge decision: True/False, or None if unavailable.

    An empty symbol list alone is never proof that a family is unused.
    All inputs are detached integer ids; unused_ids is collected once per audit.
    """
    if unused_ids is None:
        return None
    if family_id in unused_ids:
        return True
    return bool(symbol_ids) and all(sid in unused_ids for sid in symbol_ids)


def check_no_instances(fam):
    """Report zero placements without assuming the family is unused."""
    if fam.get('instance_count', 0) != 0:
        return None
    candidate = fam.get('purge_candidate')
    if candidate is True:
        return HealthFinding(CHECK_NO_INSTANCES,
                             u'No placed instances (purge candidate)', SEVERITY_WARN)
    if candidate is False:
        return HealthFinding(CHECK_NO_INSTANCES,
                             u'No placed instances (retained by Revit)', SEVERITY_INFO)
    return HealthFinding(CHECK_NO_INSTANCES,
                         u'No placed instances (check before purging)', SEVERITY_INFO)


def check_unused_types(fam, only_placed=True):
    """Check if family has types with zero placed instances.

    When only_placed is True, only flags families that have at least one instance
    placed (so completely unused families are reported under check_no_instances).
    """
    unused = fam.get('unused_type_count', 0)
    total = fam.get('type_count', 0)
    instances = fam.get('instance_count', 0)

    if unused > 0:
        if instances > 0 or not only_placed:
            return HealthFinding(
                CHECK_UNUSED_TYPES,
                u"{0} of {1} type(s) have no instances".format(unused, total),
                SEVERITY_INFO
            )
    return None


def check_in_place(fam):
    """Check if family is an in-place family."""
    if fam.get('is_in_place', False):
        return HealthFinding(
            CHECK_IN_PLACE,
            u"In-place family (degrades model performance)",
            SEVERITY_WARN
        )
    return None


def check_many_types(fam, max_types=DEFAULT_MAX_TYPES):
    """Check if family has more types than max_types threshold."""
    total = fam.get('type_count', 0)
    if total > max_types:
        return HealthFinding(
            CHECK_MANY_TYPES,
            u"Family has many types ({0} > {1})".format(total, max_types),
            SEVERITY_WARN
        )
    return None


def check_name_characters(fam):
    """Check for Windows-invalid characters or non-ASCII characters."""
    name = fam.get('name', u'')
    has_win_forbidden = any((c in WINDOWS_FORBIDDEN or unicodedata.category(c) == 'Cc' or ord(c) < 32) for c in name)
    has_non_ascii = any(ord(c) > 127 for c in name)

    if has_win_forbidden and has_non_ascii:
        return HealthFinding(
            CHECK_NAME_CHARACTERS,
            u"Name contains Windows-invalid and non-ASCII characters (blocks export)",
            SEVERITY_WARN
        )
    elif has_win_forbidden:
        return HealthFinding(
            CHECK_NAME_CHARACTERS,
            u"Name contains Windows-forbidden characters (<>:\"/\\|?*)",
            SEVERITY_WARN
        )
    elif has_non_ascii:
        return HealthFinding(
            CHECK_NAME_CHARACTERS,
            u"Name contains non-ASCII characters (blocks Export to library)",
            SEVERITY_WARN
        )
    return None


def check_duplicate_name(fam, category_families):
    """Check if name looks like a duplicate of another family in the same category."""
    fam_id = fam.get('id')
    norm = normalize_family_name(fam.get('name', u''))
    if not norm:
        return None

    matches = []
    for other in category_families:
        if other.get('id') == fam_id:
            continue
        other_norm = normalize_family_name(other.get('name', u''))
        if other_norm == norm:
            matches.append(other.get('name', u''))

    if matches:
        names_str = u", ".join(matches[:2])
        if len(matches) > 2:
            names_str += u" (+{0} more)".format(len(matches) - 2)
        return HealthFinding(
            CHECK_DUPLICATE_NAME,
            u"Possible duplicate of '{0}' in category '{1}'".format(names_str, fam.get('category', u'')),
            SEVERITY_WARN
        )
    return None


def check_name_matches_type(fam, category_families):
    """Check if family name equals a type name of another family in the same category."""
    fam_id = fam.get('id')
    fam_name_lower = fam.get('name', u'').strip().lower()
    if not fam_name_lower:
        return None

    matches = []
    for other in category_families:
        if other.get('id') == fam_id:
            continue
        for t_name in other.get('type_names', []):
            if _text(t_name).strip().lower() == fam_name_lower:
                matches.append(other.get('name', u''))
                break

    if matches:
        names_str = u", ".join(matches[:2])
        if len(matches) > 2:
            names_str += u" (+{0} more)".format(len(matches) - 2)
        return HealthFinding(
            CHECK_NAME_MATCHES_TYPE,
            u"Family name matches a type name of family '{0}' (confusing schedules)".format(names_str),
            SEVERITY_WARN
        )
    return None


# -----------------------------------------------------------------------------
# FULL HEALTH EVALUATION & SUMMARY
# -----------------------------------------------------------------------------

def evaluate_families_health(families, max_types=DEFAULT_MAX_TYPES, only_placed_unused_types=True):
    """Run all health checks on a list of family rows and compute summary metrics.

    Parameters
    ----------
    families : list of dict
        Family rows produced by make_family_health_row or collector.
    max_types : int, optional
        Threshold for many_types check (default 50).
    only_placed_unused_types : bool, optional
        Whether unused_types applies only to families with placed instances (default True).

    Returns
    -------
    tuple of (list of dict, dict)
        (updated_families, summary_dict)
    """
    # Group by category for intra-category checks
    by_category = {}
    for fam in families:
        cat = fam.get('category', u'(root)')
        if cat not in by_category:
            by_category[cat] = []
        by_category[cat].append(fam)

    total_families = len(families)
    families_with_problems = 0
    counts_by_check = {chk: 0 for chk in ALL_CHECKS}
    cat_summary = {}

    for cat, cat_fams in by_category.items():
        cat_summary[cat] = {
            'total': len(cat_fams),
            'with_problems': 0,
            'counts_by_check': {chk: 0 for chk in ALL_CHECKS},
        }

    for fam in families:
        cat = fam.get('category', u'(root)')
        cat_fams = by_category.get(cat, [])

        if fam.get('id') == -1:
            # Collector placeholder for families it could not read: shown, never judged.
            fam['findings'] = []
            fam['findings_text'] = u'Could not be read; not checked'
            fam['has_problems'] = True
            fam['has_warnings'] = True
            continue

        findings = []

        # 1. No instances
        f1 = check_no_instances(fam)
        if f1:
            findings.append(f1)

        # 2. Unused types
        f2 = check_unused_types(fam, only_placed=only_placed_unused_types)
        if f2:
            findings.append(f2)

        # 3. In-place family
        f3 = check_in_place(fam)
        if f3:
            findings.append(f3)

        # 4. Many types
        f4 = check_many_types(fam, max_types=max_types)
        if f4:
            findings.append(f4)

        # 5. Duplicate name
        f5 = check_duplicate_name(fam, cat_fams)
        if f5:
            findings.append(f5)

        # 6. Name characters
        f6 = check_name_characters(fam)
        if f6:
            findings.append(f6)

        # 7. Name matches type of another family
        f7 = check_name_matches_type(fam, cat_fams)
        if f7:
            findings.append(f7)

        fam['findings'] = findings
        fam['findings_text'] = u"; ".join([f.message for f in findings])
        fam['has_problems'] = bool(findings)
        fam['has_warnings'] = any(f.severity == SEVERITY_WARN for f in findings)

        if findings:
            families_with_problems += 1
            cat_summary[cat]['with_problems'] += 1

            for f in findings:
                counts_by_check[f.check_id] = counts_by_check.get(f.check_id, 0) + 1
                cat_summary[cat]['counts_by_check'][f.check_id] = (
                    cat_summary[cat]['counts_by_check'].get(f.check_id, 0) + 1
                )

    summary = {
        'total_families': total_families,
        'families_with_problems': families_with_problems,
        'by_check': counts_by_check,
        'by_category': cat_summary,
    }

    return families, summary


# -----------------------------------------------------------------------------
# FILTERING
# -----------------------------------------------------------------------------

def filter_health_families(families, query=None, category=None, problems_only=False, active_check=None):
    """Filter evaluated family rows by search text, category, problem status, and check code."""
    q = _text(query).strip().lower() if query else u''
    cat = _text(category).strip() if category else None
    if cat in (u'(All)', u'', None):
        cat = None

    result = []
    for fam in families:
        if problems_only and not fam.get('has_problems', False):
            continue

        if cat is not None and fam.get('category') != cat:
            continue

        if active_check:
            check_match = any(f.check_id == active_check for f in fam.get('findings', []))
            if not check_match:
                continue

        if q:
            name_match = q in fam.get('name', u'').lower()
            cat_match = q in fam.get('category', u'').lower()
            findings_match = q in fam.get('findings_text', u'').lower()
            if not (name_match or cat_match or findings_match):
                continue

        result.append(fam)

    return result


# -----------------------------------------------------------------------------
# EXCEL EXPORT (xlsx_core)
# -----------------------------------------------------------------------------

def build_health_report_sheets(families, summary, project_name=u'Active Project', date_str=None):
    """Build 'Summary' and 'Families' WorksheetSpec objects for Excel report."""
    if not date_str:
        import datetime
        date_str = datetime.date.today().strftime('%Y-%m-%d')

    total_fams = summary.get('total_families', len(families))
    prob_fams = summary.get('families_with_problems', 0)
    by_check = summary.get('by_check', {})
    by_cat = summary.get('by_category', {})

    # Sheet 1: Summary
    summary_headers = [u'Metric / Check', u'Value', u'Severity', u'Notes']
    summary_rows = [
        [u'Project Name', _text(project_name), u'', u''],
        [u'Audit Date', _text(date_str), u'', u''],
        [u'Total Families in Project', total_fams, u'info', u'All loadable and in-place families'],
        [u'Families with Findings', prob_fams, u'warn' if any(f.get('has_warnings') for f in families) else u'info', u'Families flagged by one or more health checks'],
        [u'Nested Family Count', u'N/A', u'info', u'Nested family count is omitted (opening each family is too slow in a project). Purge belongs to Model Cleanup.'],
        [u'', u'', u'', u''],
        [u'CHECK BREAKDOWN', u'FLAGGED COUNT', u'SEVERITY', u'DESCRIPTION'],
    ]

    for chk in ALL_CHECKS:
        count = by_check.get(chk, 0)
        sev = CHECK_SEVERITY.get(chk, SEVERITY_WARN)
        if chk == CHECK_NO_INSTANCES and any(
                f.check_id == chk and f.severity == SEVERITY_WARN
                for fam in families for f in fam.get('findings', [])):
            sev = SEVERITY_WARN
        desc = CHECK_LABELS.get(chk, chk)
        summary_rows.append([desc, count, sev, u''])

    summary_rows.append([u'', u'', u'', u''])
    summary_rows.append([u'CATEGORY BREAKDOWN', u'TOTAL FAMILIES', u'WITH FINDINGS', u''])
    for cat_name in sorted(by_cat.keys()):
        cdata = by_cat[cat_name]
        summary_rows.append([
            cat_name,
            cdata.get('total', 0),
            cdata.get('with_problems', 0),
            u''
        ])

    summary_sheet = WorksheetSpec(
        name=u'Summary',
        headers=summary_headers,
        rows=summary_rows,
        column_widths={0: 36, 1: 18, 2: 14, 3: 50},
        freeze_header=True
    )

    # Sheet 2: Families
    fam_headers = [
        u'Family Name',
        u'Category',
        u'Types',
        u'Unused Types',
        u'Instances',
        u'In-Place',
        u'Shared',
        u'Host Kind',
        u'Status',
        u'Findings'
    ]

    fam_rows = []
    # Sort families by Category, then Family Name
    sorted_fams = sorted(families, key=lambda f: (f.get('category', u'').lower(), f.get('name', u'').lower()))
    for fam in sorted_fams:
        status_str = (u'Problem' if fam.get('has_warnings') else
                      u'Info' if fam.get('has_problems') else u'Clean')
        fam_rows.append([
            fam.get('name', u''),
            fam.get('category', u''),
            fam.get('type_count', 0),
            fam.get('unused_type_count', 0),
            fam.get('instance_count', 0),
            u'Yes' if fam.get('is_in_place') else u'No',
            u'Yes' if fam.get('is_shared') else u'No',
            fam.get('host_kind', u'none'),
            status_str,
            fam.get('findings_text', u'')
        ])

    families_sheet = WorksheetSpec(
        name=u'Families',
        headers=fam_headers,
        rows=fam_rows,
        column_widths={0: 34, 1: 22, 2: 10, 3: 14, 4: 12, 5: 10, 6: 10, 7: 12, 8: 12, 9: 60},
        freeze_header=True
    )

    return [summary_sheet, families_sheet]


def export_health_report_to_excel(file_path, families, summary, project_name=u'Active Project'):
    """Generate and write the Family Health Excel report to file_path."""
    sheets = build_health_report_sheets(families, summary, project_name=project_name)
    write_workbook(file_path, sheets)
    return True
