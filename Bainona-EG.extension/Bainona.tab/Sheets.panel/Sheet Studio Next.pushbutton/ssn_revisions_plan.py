# -*- coding: utf-8 -*-
"""Sheet Studio -- Revisions page planning. Pure: no Revit and no WPF (tested under CPython 3).

A table cell is one sheet x one revision. It is on the sheet as an additional revision (a tick,
staged on the window's 'revisions' field) or because of a revision cloud (a dot, read only).
"""
from bainona.revision_clouds_logic import filter_clouds, ISSUED
from bainona.sheet_studio_logic import counted

CLOUD = u'●'
TICK = u'✓'
CLOUD_TIP = u'Shown by a revision cloud. Remove the cloud to take it off.'
ISSUED_TIP = u'Issued: Revit does not add or remove an issued revision'


def revision_number(rev):
    """Column header: the revision number, or 'Seq n' when it has none (numbering per sheet)."""
    number = u'{0}'.format(rev.get('number') or u'')
    return number if number and not number.startswith(u'Seq ') else u'Seq {0}'.format(rev.get('sequence'))


def revision_label(rev):
    """Full label for menus and lists."""
    parts = [revision_number(rev), rev.get('date') or u'', rev.get('description') or u'']
    return u'  ·  '.join(part for part in parts if part)


def column_tip(rev):
    parts = [rev.get('date') or u'no date', rev.get('description') or u'no description',
             u'issued' if rev.get('issued') else u'not issued']
    return u'Seq {0}: '.format(rev.get('sequence')) + u' · '.join(parts)


def cell(on_additional, on_cloud, issued, staged, failed=u''):
    """(text, state, tooltip) of one cell. state: '' | 'staged' | 'blocked' | 'readonly'.

    staged: the cell differs from Revit. A revision that is additional AND on a cloud shows the dot."""
    text = CLOUD if on_cloud else TICK if on_additional else u''
    if on_cloud:
        # Staged on the Sheets page before the clouds were read: still counted in the footer, so still shown.
        return (text, 'staged', u'Staged. ' + CLOUD_TIP) if staged else (text, 'readonly', CLOUD_TIP)
    if issued:
        return text, 'readonly', ISSUED_TIP
    if failed:
        return text, 'blocked', failed
    if staged:
        return text, 'staged', u'Staged. Now in Revit: {0}'.format(u'not on the sheet' if on_additional else u'on the sheet')
    return text, u'', (u'On the sheet. Click to take it off.' if on_additional else u'Click to put it on the sheet.')


def locked_reason(on_cloud, issued):
    return CLOUD_TIP if on_cloud else ISSUED_TIP if issued else u''


def toggle_plan(clicked_on, cells):
    """One click on several rows gives all of them the same result: the opposite of the clicked cell.

    cells: [(key, on, locked reason)]. Returns {'value', 'change': [keys], 'locked': [(key, reason)]}."""
    value = not clicked_on
    change, locked = [], []
    for key, on, reason in cells:
        if reason:
            locked.append((key, reason))
        elif bool(on) != value:
            change.append(key)
    return {'value': value, 'change': change, 'locked': locked}


def highest(revision_ids, revisions_by_id):
    """The revision dict with the highest sequence of these ids, or None."""
    best = None
    for rid in revision_ids:
        rev = revisions_by_id.get(rid)
        if rev is not None and (best is None or rev.get('sequence', 0) > best.get('sequence', 0)):
            best = rev
    return best


def current_label(revision_ids, revisions_by_id):
    """The revision with the highest sequence of these ids ('' when none). Used for sheets with staged revisions."""
    best = highest(revision_ids, revisions_by_id)
    return revision_number(best) if best is not None else u''


def staged_sets(all_ids, original, now, cloud):
    """(before, after) revision ids of a sheet with staged additional revisions.

    all_ids: every revision on it in Revit; original / now: additional ids in Revit / staged; cloud: ids on it
    through a cloud. A cloud revision stays in 'after' whatever happens to the additional list."""
    cloud = set(cloud)
    before = set(all_ids) | cloud
    return before, set(now) | (before - set(original)) | cloud


def menu_revisions(revisions):
    """The revisions a menu can put on or take off: not issued, newest first."""
    return sorted((rev for rev in revisions if not rev.get('issued')), key=lambda rev: -rev.get('sequence', 0))


def exact_clouds(clouds):
    """{sheet id: set(revision ids)} that are on a sheet because of a cloud (GetSheetIds + owner sheet)."""
    out = {}
    for cloud in clouds or ():
        for sid in cloud.get('shown_ids') or ():
            out.setdefault(sid, set()).add(cloud['revision_id'])
    return out


def revision_rows(revisions, rows, clouds=None):
    """The model's revisions with the count of sheets (unique) and of clouds (None until clouds are read)."""
    row_ids = set(row['id'] for row in rows)
    sheets = dict((rev['id'], set()) for rev in revisions)
    for row in rows:
        for rid in set(row.get('additional_revisions') or ()) | set(row.get('cloud_revisions') or ()):
            if rid in sheets:
                sheets[rid].add(row['id'])
    counts = None
    if clouds is not None:
        counts = {}
        for cloud in clouds:
            rid = cloud['revision_id']
            counts[rid] = counts.get(rid, 0) + 1
            for sid in cloud.get('shown_ids') or ():
                if rid in sheets and sid in row_ids:
                    sheets[rid].add(sid)
    out = []
    for rev in revisions:
        out.append({'id': rev['id'], 'sequence': rev.get('sequence'), 'number': revision_number(rev),
                    'date': rev.get('date') or u'', 'description': rev.get('description') or u'',
                    'issued': bool(rev.get('issued')), 'issued_to': rev.get('issued_to') or u'',
                    'issued_by': rev.get('issued_by') or u'', 'sheets': len(sheets[rev['id']]),
                    'clouds': None if counts is None else counts.get(rev['id'], 0)})
    return out


def cloud_choice(clouds, revision_ids, where='all', sheet_ids=None):
    """What a removal would do. sheet_ids None = all sheets.

    Returns {'go', 'blocked', 'cloud_ids', 'clouds', 'tags' (unique), 'elsewhere'}: elsewhere = clouds that
    will go and also show on sheets outside sheet_ids."""
    matched = filter_clouds(clouds, revision_ids=revision_ids, where=where, sheet_ids=sheet_ids)
    go, blocked = [], []
    for cloud in matched:
        if cloud.get('blocked'):
            blocked.append(cloud)
        else:
            go.append(cloud)
    tags = set()
    for cloud in go:
        tags.update(cloud.get('tag_ids') or ())
    wanted = None if sheet_ids is None else set(sheet_ids)
    elsewhere = 0 if wanted is None else len([c for c in go if set(c.get('sheet_ids') or ()) - wanted])
    return {'go': go, 'blocked': blocked, 'cloud_ids': [c['cloud_id'] for c in go], 'clouds': len(go),
            'tags': len(tags), 'elsewhere': elsewhere}


def choice_text(choice):
    """'12 clouds and 9 tags will be deleted · 2 skipped · 3 of them also show on sheets that are not ticked'."""
    if not choice['clouds']:
        text = u'No cloud will be deleted'
    else:
        text = u'{0} and {1} will be deleted'.format(counted(choice['clouds'], 'cloud'), counted(choice['tags'], 'tag'))
    if choice['blocked']:
        text += u' · {0} skipped'.format(len(choice['blocked']))
    if choice['elsewhere']:
        text += u' · {0} of them also show on sheets that are not ticked'.format(choice['elsewhere'])
    return text


def cloud_lines(choice, sheet_numbers):
    """Rows of the dialog's cloud list: revision, drawn in, sheets, tags and what happens to it."""
    lines = []
    for cloud, status in [(c, u'Will be deleted') for c in choice['go']] + [(c, c['blocked']) for c in choice['blocked']]:
        numbers = [sheet_numbers.get(sid, u'?') for sid in cloud.get('sheet_ids') or ()]
        lines.append({'cloud_id': cloud['cloud_id'], 'revision': cloud.get('revision_label') or u'',
                      'drawn_in': (u'Sheet ' if cloud.get('owner_is_sheet') else u'') + (cloud.get('owner_view_name') or u''),
                      'sheets': u', '.join(numbers) or u'—', 'tags': len(cloud.get('tag_ids') or ()),
                      'status': status, 'blocked': bool(cloud.get('blocked'))})
    return lines


def revisions_with_clouds(revisions, clouds):
    """Left list of the Remove clouds dialog: revisions that have clouds. Issued ones cannot be ticked."""
    counts = {}
    for cloud in clouds:
        counts[cloud['revision_id']] = counts.get(cloud['revision_id'], 0) + 1
    out = []
    for rev in revisions:
        if counts.get(rev['id']):
            out.append({'id': rev['id'], 'sequence': rev.get('sequence'), 'number': revision_number(rev),
                        'description': rev.get('description') or u'', 'clouds': counts[rev['id']],
                        'reason': ISSUED if rev.get('issued') else u''})
    return out
