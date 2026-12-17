# -*- coding: utf-8 -*-
"""Detached Model Cleanup decisions. Imports under IronPython 2.7 and CPython."""
from bainona.merge_purge_logic import text_type, validate_deleted_ids

# Group order is also deletion order. Within views, children precede parents.
GROUPS = (
    ('sheets', 'Empty sheets', 'No viewports or schedule instances. Active/open sheets are protected. Title blocks and annotations are NOT allowed cascades.'),
    ('placeholders', 'Placeholder sheets', 'Separate opt-in: placeholder sheets with no viewports or schedules.'),
    ('views', 'Views not on sheets', 'No Viewport or ScheduleSheetInstance placement (including legends). Templates, system/browser views, active/open views and parents with placed dependents are excluded.'),
    ('cad', 'CAD imports / links', 'Imports may be selected deliberately, even when visible. Links are protected. CAD types need zero ImportInstance users.'),
    ('filters', 'Unused view filters', 'Parameter and selection filters with zero GetFilters references across views AND templates.'),
    ('templates', 'Unused view templates', 'Zero ViewTemplateId assignments AND zero ViewFamilyType.DefaultTemplateId references. Used/default templates are listed locked.'),
    ('text', 'Unused text types', 'Merge & Purge: zero project TextNote users, across all views.'),
    ('dimension', 'Unused dimension types', 'Merge & Purge: zero project Dimension users, across all views.'),
    ('filled_region', 'Unused filled region types', 'Merge & Purge: zero project FilledRegion users, across all views.'),
    ('family_types', 'Unused family types', 'Zero FamilyInstance users of this symbol in a family retaining used symbols. System families are excluded; in-place families are protected.'),
    ('families', 'Unused families', 'Zero FamilyInstance users across ALL symbols. Only loadable families; in-place families are protected. Nested defaults may be refused by Revit.'),
    ('line_pattern', 'Unused line patterns', 'Merge & Purge: zero category/subcategory Projection/Cut slots. View/filter overrides and family-internal uses are NOT scanned.'),
    ('fill_pattern', 'Unused fill patterns', 'Merge & Purge: zero FilledRegionType/Material foreground/background slots. View/filter overrides are NOT scanned. Solid fill is excluded.'),
    ('rooms_unplaced', 'Unplaced rooms', 'Room.Location is None; no inference from a name or number.'),
    ('rooms_zero', 'Zero-area rooms', 'Room has a location and Area == 0: redundant or not enclosed; no distinction is inferred.'),
    ('spaces_unplaced', 'Unplaced spaces', 'Space.Location is None.'),
    ('spaces_zero', 'Zero-area spaces', 'Space has a location and Area == 0.'),
    ('areas_unplaced', 'Unplaced areas', 'Area.Location is None.'),
    ('areas_zero', 'Zero-area areas', 'Area has a location and Area == 0.'))
GROUP_KEYS = tuple(g[0] for g in GROUPS)
LABELS = dict((g[0], g[1]) for g in GROUPS)
RULES = dict((g[0], g[2]) for g in GROUPS)
HELP = ('Everything starts UNTICKED, including unused items. Select deliberately. '
        'Not on a sheet does not mean unused. All usage is rechecked inside each transaction. '
        'Only the displayed item id (or a family plus its listed symbols) may be deleted. '
        'Extra dependent elements cause rollback; view annotations are never allowed. '
        'A successful batch is one Undo step. Nothing is saved or synchronized automatically.')


def item(group, eid, unique_id, name='', detail='', used_by_count=0,
         protected_reason='', allowed_ids=None, **extra):
    if group not in GROUP_KEYS:
        raise ValueError('Unknown cleanup group.')
    eid = int(eid)
    if eid <= 0 or not unique_id:
        raise ValueError('A positive id and UniqueId are required.')
    if used_by_count is not None and used_by_count < 0:
        raise ValueError('Invalid usage count.')
    reason = text_type(protected_reason or '')
    if used_by_count is None:
        reason = reason or 'Usage could not be established.'
    row = dict(group=group, id=eid, unique_id=text_type(unique_id),
               name=text_type(name or ''), detail=text_type(detail or ''),
               used_by_count=used_by_count, default_ticked=False,
               protected=bool(reason), protected_reason=reason,
               allowed_ids=sorted(set(int(i) for i in (allowed_ids or [eid]))))
    row.update(extra)
    return row


def unused_reason(group, facts):
    """Return an explicit protection reason, or '' if the rule permits deletion.

    Missing/unknown usage is never interpreted as zero. CAD imports and off-sheet
    views are deliberately destructive opt-ins, not claims of zero usefulness.
    """
    if facts.get('used_by_count') is None:
        return 'Usage could not be established.'
    if group in ('views', 'sheets', 'placeholders'):
        for key, reason in (('active', 'Active view/sheet.'), ('open', 'Open in the UI.'),
                            ('system', 'System or browser view.'),
                            ('placed_dependents', 'Parent of a placed dependent view.')):
            if facts.get(key):
                return reason
    if group in ('families', 'family_types') and facts.get('in_place'):
        return 'In-place family; last type/family is protected.'
    if group in ('families', 'family_types') and facts.get('type_referenced'):
        return ('Category used through type parameters (profiles, heads, marks, '
                'view titles, spot symbols); usage cannot be counted, so never offered.')
    if group == 'cad' and facts.get('linked'):
        return 'Linked CAD instance; not offered for deletion.'
    if facts['used_by_count'] > 0:
        return 'Now in use ({0} references).'.format(facts['used_by_count'])
    return ''


def spatial_group(prefix, has_location, area):
    if prefix not in ('rooms', 'spaces', 'areas'):
        raise ValueError('Unknown spatial category.')
    if not has_location:
        return prefix + '_unplaced'
    if area is None:
        raise ValueError('Area is unreadable.')
    return prefix + '_zero' if area == 0 else None


def confirmation_ok(value):
    return value == 'DELETE'


def delete_plan(rows, selected, confirmation):
    """Validate ALL selected identities before starting any transaction."""
    if not confirmation_ok(confirmation):
        raise ValueError('Type exactly DELETE (case-sensitive).')
    index = dict((r['id'], r) for r in rows)
    if len(index) != len(rows) or len(set(r['unique_id'] for r in rows)) != len(rows):
        raise ValueError('Duplicate identity in scan.')
    selected = list(selected)
    if not selected or len(set(selected)) != len(selected):
        raise ValueError('Select at least one item, without duplicates.')
    occupied, jobs = set(), []
    for eid in selected:
        row = index.get(eid)
        if row is None or row['protected']:
            raise ValueError('Selected item is missing or protected.')
        if row['group'] not in GROUP_KEYS or row['used_by_count'] != 0:
            raise ValueError('Only zero-reference candidates may be selected.')
        allowed = set(row['allowed_ids'])
        if eid not in allowed or any(i <= 0 for i in allowed):
            raise ValueError('Invalid declared deletion set.')
        # internal_ids: the item's own category-less sub-elements Revit deletes with
        # it (merge_purge_logic.owned_internal_ids). Nothing else may be declared.
        internals = set(row.get('internal_ids') or [])
        if not internals.issubset(allowed) or eid in internals:
            raise ValueError('Invalid declared internal ids.')
        if row['group'] != 'families' and allowed.difference(internals) != set([eid]):
            raise ValueError('Only a family may declare additional symbol ids.')
        if occupied.intersection(allowed):
            raise ValueError('Overlapping deletion sets.')
        occupied.update(allowed)
        jobs.append(row)
    # Kahn topological order; a dependent view records its parent in delete_before.
    remaining = dict((r['id'], r) for r in jobs)
    ordered = []
    while remaining:
        blocked = set(parent for r in remaining.values()
                      for parent in r.get('delete_before', []) if parent in remaining)
        ready = [r for r in remaining.values() if r['id'] not in blocked]
        if not ready:
            raise ValueError('Cyclic deletion dependencies.')
        chosen = min(ready, key=lambda r: (GROUP_KEYS.index(r['group']), r['id']))
        ordered.append(chosen)
        del remaining[chosen['id']]
    return ordered


def check_deleted(row, deleted):
    """Use the shared cascade guard AND require the exact predeclared set."""
    deleted = set(deleted)
    extra = deleted.difference(row['allowed_ids'])
    if extra:
        raise ValueError('would also delete {0} elements'.format(len(extra)))
    validate_deleted_ids(row['id'], deleted, row['allowed_ids'])
    if deleted != set(row['allowed_ids']):
        raise ValueError('Revit did not delete exactly the predeclared ids.')


def summaries(rows, selected=()):
    selected = set(selected)
    return [dict(group=key, label=LABELS[key], total=sum(r['group'] == key for r in rows),
                 ticked=sum(r['group'] == key and r['id'] in selected and not r['protected'] for r in rows),
                 protected=sum(r['group'] == key and r['protected'] for r in rows))
            for key in GROUP_KEYS]


def report(row, result='Not run', reason='', deleted_count=0):
    return dict(group=row['group'], id=row['id'], unique_id=row['unique_id'],
                name=row['name'], result=result, reason=text_type(reason),
                deleted_count=deleted_count)


def report_summary(reports):
    return [dict(group=key, deleted=sum(r['result'] == 'Deleted' for r in reports if r['group'] == key),
                 skipped=sum(r['result'] == 'Skipped' for r in reports if r['group'] == key),
                 failed=sum(r['result'] == 'Failed' for r in reports if r['group'] == key),
                 unresolved=sum(r['result'] == 'Unresolved' for r in reports if r['group'] == key),
                 not_run=sum(r['result'] == 'Not run' for r in reports if r['group'] == key))
            for key in GROUP_KEYS if any(r['group'] == key for r in reports)]


EXPORT_HEADERS = ['Group', 'Element id', 'UniqueId', 'Name', 'Detail', 'Used by',
                  'Selected', 'Protected reason', 'Declared deletion ids']


def export_rows(rows, selected=()):
    selected = set(selected)
    return [[LABELS[r['group']], text_type(r['id']), r['unique_id'], r['name'],
             r['detail'], '?' if r['used_by_count'] is None else r['used_by_count'],
             'Yes' if r['id'] in selected and not r['protected'] else 'No',
             r['protected_reason'], ', '.join(text_type(i) for i in r['allowed_ids'])]
            for r in rows]
