# -*- coding: utf-8 -*-
"""Detached Merge & Purge decisions; no Revit, CLR or WPF imports."""
import re

try:
    text_type = unicode
except NameError:
    text_type = str

KINDS = ('text', 'dimension', 'filled_region', 'line_style',
         'line_pattern', 'fill_pattern')
LABELS = ('Text types', 'Dimension types', 'Filled region types', 'Line styles',
          'Line patterns', 'Fill patterns')
PATTERN_WARNING = (
    'Usage counts cover the scan below only. View/filter graphic overrides '
    'are NOT scanned. Deleting a pattern can change those graphics. '
    'Line-pattern family-internal uses are NOT scanned. Unscanned line-pattern '
    'uses fall back to Solid when the source is deleted. Review the model after applying.')
SCAN_SCOPE = {
    'text': 'All project TextNotes; tag/label families are not touched.',
    'dimension': 'All project Dimensions; targets must have the same StyleType.',
    'filled_region': 'All project FilledRegions, in every view.',
    'line_style': 'All CurveElements, including detail and model lines in every view.',
    'line_pattern': 'Category/subcategory Projection and Cut slots only. Counts are slots.',
    'fill_pattern': 'FilledRegionType and Material foreground/background slots only. Counts are slots.'}


def style_row(kind, eid, name, usage_count, is_builtin=False, signature=None,
              subtype=None):
    eid = int(eid)
    if kind not in KINDS:
        raise ValueError('Unsupported style kind: {0}'.format(kind))
    if usage_count is not None and usage_count < 0:
        raise ValueError('Usage count must be non-negative or unknown.')
    return dict(kind=kind, id=int(eid), name=text_type(name or ''),
                usage_count=usage_count, is_builtin=bool(is_builtin or eid < 0),
                signature=signature, subtype=subtype)


def normalise_name(name):
    value = re.sub(r'\s+', ' ', text_type(name or '').strip()).lower()
    # Iterate: "Office copy (2)" is a common Revit/import suffix combination.
    # A bare number, or a code with leading zeros, remains an identity.
    while value:
        shorter = re.sub(r'(?:\s+\([1-9][0-9]*\)|\s+[1-9][0-9]*|\s+copy)$', '', value)
        if shorter == value or not shorter.strip():
            break
        value = shorter.strip()
    return value


def compatible(source, target):
    if source['id'] == target['id'] or source['kind'] != target['kind']:
        return False
    if source['kind'] in ('dimension', 'fill_pattern'):
        return (source.get('subtype') is not None and
                source.get('subtype') == target.get('subtype'))
    return True


def duplicate_groups(rows):
    """Connected groups by nonblank name OR complete definition, deterministically."""
    rows = sorted(rows, key=lambda r: r['id'])
    parents = dict((r['id'], r['id']) for r in rows)

    def root(eid):
        while parents[eid] != eid:
            parents[eid] = parents[parents[eid]]
            eid = parents[eid]
        return eid

    seen = {}
    for row in rows:
        scope = (row['kind'], row.get('subtype'))
        keys = []
        name = normalise_name(row['name'])
        if name:
            keys.append((scope, 'name', name))
        if row.get('signature') is not None:
            keys.append((scope, 'signature', row['signature']))
        for key in keys:
            if key in seen:
                a, b = root(row['id']), root(seen[key])
                parents[max(a, b)] = min(a, b)
            else:
                seen[key] = row['id']
    groups = {}
    for row in rows:
        groups.setdefault(root(row['id']), []).append(row['id'])
    return sorted([ids for ids in groups.values() if len(ids) > 1], key=lambda g: g[0])


def validate_plan(rows, plan):
    """Reject the whole invalid plan before any transaction is started."""
    index = dict((r['id'], r) for r in rows)
    if len(index) != len(rows):
        raise ValueError('Duplicate row identity in scan.')
    sources, targets = set(), set()
    for item in plan:
        sid, tid = item['source'], item['target']
        if sid not in index or tid not in index:
            raise ValueError('Source or target no longer exists in the scan.')
        if sid in sources:
            raise ValueError('A source can be staged only once.')
        source, target = index[sid], index[tid]
        if source['is_builtin']:
            raise ValueError('Built-in styles cannot be a source.')
        if not compatible(source, target):
            raise ValueError('Source and target must differ and have compatible kinds/subtypes.')
        if source['usage_count'] is None or target['usage_count'] is None:
            raise ValueError('Incomplete usage scan; action disabled.')
        sources.add(sid)
        targets.add(tid)
    if sources.intersection(targets):
        raise ValueError('No chains: a target cannot also be a source in this plan.')
    return True


def valid_targets(source, rows, plan):
    if source['is_builtin'] or source['usage_count'] is None:
        return []
    remaining = [p for p in plan if p['source'] != source['id']]
    try:
        validate_plan(rows, remaining)
    except ValueError:
        return []
    # Validate once, not once per candidate (which made a full grid cubic).
    sources = set(p['source'] for p in remaining)
    targets = set(p['target'] for p in remaining)
    if source['id'] in targets:
        return []
    valid = [r for r in rows if compatible(source, r) and
             r['usage_count'] is not None and r['id'] not in sources]
    return sorted(valid, key=lambda r: (r['name'].lower(), r['id']))


def purge_candidates(rows):
    return [r for r in rows if r['usage_count'] == 0 and not r['is_builtin']]


INTERNAL_CLASSES = ('Element', 'GraphicsStyle')


def owned_internal_ids(own_id, dependents):
    """Ids Revit always deletes together with a type: its own internal records.

    Seen live (Revit 2025): deleting a TextNoteType also deletes 3 category-less
    Element / GraphicsStyle records, a DimensionType 7, a FamilySymbol 1, so a
    strict "only the type itself" check rolled back every real merge or purge.
    `dependents` are (id, class_name, has_category[, name]) from GetDependentElements.
    A base-class ElementType counts only when it is UNNAMED (a Linear dimension
    style owns one); named types (arrowheads...), users (TextNote...), subclassed
    types and views are never included, so any other cascade is still refused.
    """
    own_id = int(own_id)
    ids = set()
    for dep in dependents:
        i, cls, has_category = int(dep[0]), dep[1], dep[2]
        name = dep[3] if len(dep) > 3 else None
        if i == own_id or has_category:
            continue
        if cls in INTERNAL_CLASSES or (cls == 'ElementType' and name == ''):
            ids.add(i)
    return sorted(ids)


def validate_deleted_ids(source_id, deleted, allowed):
    """Document.Delete may cascade: approve ONLY the predeclared style ids."""
    deleted, allowed = set(deleted), set(allowed)
    if source_id not in deleted:
        raise ValueError('Revit did not delete the requested style.')
    extra = deleted.difference(allowed)
    if extra:
        raise ValueError('Deletion affected {0} unexpected dependent element(s): {1}'.format(
            len(extra), ', '.join(text_type(i) for i in sorted(extra))))
    return True
