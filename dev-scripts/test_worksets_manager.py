# -*- coding: utf-8 -*-
"""Offline tests for Worksets Manager's pure model (wm_model.py).

Runs in CPython; wm_model imports neither Revit nor WPF, so the shipped module
is imported directly from the pushbutton folder.

    python dev-scripts/test_worksets_manager.py

What these guard: the parts of an Apply that are decided BEFORE Revit is
touched -- list parsing (Excel's "01" -> 1.0 trap), name validation, the
staged-row changeset, the final-namespace check, and the temp-name pass that
lets swaps and name reuse succeed inside one Apply. A wrong answer in any of
these is a rename that collides half-way through or a workset created twice.
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TOOL = os.path.abspath(os.path.join(
    HERE, '..', 'Bainona-EG.extension', 'Bainona.tab', 'Template.panel',
    'Worksets Manager.pushbutton'))
sys.path.insert(0, TOOL)

import wm_model as m  # noqa: E402


_failures = []
_passes = [0]


def check(label, condition, detail=''):
    if condition:
        _passes[0] += 1
    else:
        _failures.append('{0}{1}'.format(label, ('  --  ' + detail) if detail else ''))


def existing(ws_id, name, visible=True):
    return m.WorksetRow(u'ws:{0}'.format(ws_id), name, visible, ws_id=ws_id,
                        element_count=0)


# =============================================================================
# [1] text + visibility parsing
# =============================================================================

check('[1] whole float loses .0', m.to_text(1.0) == u'1')
check('[1] real float kept', m.to_text(1.5) == u'1.5')
check('[1] None -> blank', m.to_text(None) == u'')
for raw, want in ((u'Yes', True), (u'no', False), (1, True), (0.0, False),
                  (True, True), (u'', None), (u'maybe', None), (None, None)):
    check('[1] parse_visible({0!r})'.format(raw), m.parse_visible(raw) is want)

check('[1] blank name refused', m.name_problem(u'   ') is not None)
check('[1] prohibited char refused', m.name_problem(u'A:B') is not None)
check('[1] reserved temp prefix refused', m.name_problem(u'wm_temp_7') is not None)
check('[1] ordinary name accepted', m.name_problem(u'LNK_AR - Tower A') is None)


# =============================================================================
# [2] list files -> entries
# =============================================================================

table = [
    [u'Workset Name', u'Visible In All Views'],
    [u'Walls', u'Yes'],
    [u'LNK_AR', u'No'],
    [1.0, u''],                 # numeric cell: Excel's "01"
    [u'walls', u'No'],          # case-insensitive duplicate
    [u'Bad|Name', u'Yes'],
    [u'', u'Yes'],              # blank name, skipped silently
]
entries, warns = m.entries_from_table(table)
check('[2] header row skipped, order kept',
      [e[0] for e in entries] == [u'Walls', u'LNK_AR', u'1'], repr(entries))
check('[2] visibility read', entries[0][1] is True and entries[1][1] is False)
check('[2] blank visibility -> None', entries[2][1] is None)
check('[2] numeric cell warned first', warns and u'leading zeros' in warns[0], repr(warns))
check('[2] duplicate warned', any(u'duplicate' in w for w in warns), repr(warns))
check('[2] bad name warned', any(u'unusable' in w for w in warns), repr(warns))

headerless, _ = m.entries_from_table([[u'A', u'no'], [u'B']])
check('[2] headerless: col 1 name, col 2 visibility',
      headerless == [(u'A', False), (u'B', None)], repr(headerless))

name_only, _ = m.entries_from_table([[u'Name'], [u'X'], [u'Y']])
check('[2] name-only header has no visibility',
      name_only == [(u'X', None), (u'Y', None)], repr(name_only))

lines, _ = m.entries_from_lines([u'﻿Walls\r\n', u'#Links', u'', u'LNK_AR\tNo', u'  Doors  '])
check('[2] txt: BOM, blanks, tab visibility, trim; "#" names are names, not comments',
      lines == [(u'Walls', None), (u'#Links', None), (u'LNK_AR', False), (u'Doors', None)],
      repr(lines))


# =============================================================================
# [3] row staging + status
# =============================================================================

r = existing(10, u'Walls')
check('[3] fresh row unstaged', not r.is_staged() and r.Status == u'')
r.Name = u'Walls '          # trailing space only
r.recompute()
check('[3] whitespace-only edit is not a rename', not r.renamed())
r.Name = u'AR_Walls'
r.Visible = False
r.recompute()
check('[3] rename + visibility status', r.Status == u'Renamed + Visibility', r.Status)
check('[3] dirty flags', r.NameDirty and r.VisDirty)
check('[3] reset keeps existing row', r.reset() and r.Name == u'Walls' and r.Visible)

closed = m.WorksetRow(u'ws:11', u'Closed', True, ws_id=11, element_count=0, is_open=False)
check('[3] closed workset never shows 0', u'closed' in closed.ElementsLabel, closed.ElementsLabel)

new = m.make_new_row(1, u'Doors')
check('[3] new row is staged and removable', new.is_staged() and new.reset() is False)
miss = m.make_new_row(2, u'Furniture', missing=True)
check('[3] missing row is not staged', not miss.is_staged() and miss.Status == m.STATUS_MISSING)

rows = [existing(1, u'New Workset'), existing(2, u'New Workset 2')]
check('[3] unique_name skips taken', m.unique_name(u'New Workset', rows) == u'New Workset 3')


# =============================================================================
# [4] find / replace staging + standards check
# =============================================================================

rows = [existing(1, u'AR_Walls'), existing(2, u'AR_Doors'), m.make_new_row(3, u'AR_X', missing=True)]
for x in rows:
    x.IsSelected = True
rows[1].IsSelected = False
n = m.stage_transform(rows, lambda s: s.replace(u'AR_', u'ARC_'))
check('[4] only ticked, non-missing rows change', n == 1 and rows[0].Name == u'ARC_Walls'
      and rows[1].Name == u'AR_Doors' and rows[2].Name == u'AR_X')

rows = [existing(1, u'Walls', True), existing(2, u'Old', True), existing(3, u'Links', True)]
missing = m.apply_standard(rows, [(u'walls', None), (u'Links', False), (u'Doors', True)])
check('[4] case-insensitive match', rows[0].Standard == m.STANDARD_ON)
check('[4] not on list', rows[1].Standard == m.STANDARD_OFF)
check('[4] visibility difference flagged', rows[2].Standard == m.STANDARD_VIS_DIFF)
check('[4] missing names returned, nothing staged',
      missing == [(u'Doors', True)] and not any(x.is_staged() for x in rows))
rows[1].Name = u'Doors'
rows[1].recompute()
missing = m.apply_standard(rows, [(u'walls', None), (u'Links', False), (u'Doors', True)])
check('[4] renaming to a list name clears the flag and the missing entry',
      rows[1].Standard == m.STANDARD_ON and missing == [])


# =============================================================================
# [5] validation + changeset
# =============================================================================

rows = [existing(1, u'A'), existing(2, u'B')]
rows[0].Name, rows[1].Name = u'B', u'A'      # swap
for x in rows:
    x.recompute()
check('[5] swap validates', m.validate(rows) == [], repr(m.validate(rows)))

rows = [existing(1, u'A'), m.make_new_row(5, u'a')]
check('[5] new row clashing with existing (case) blocked', len(m.validate(rows)) == 1)

rows = [existing(1, u'A'), m.make_new_row(5, u'A', missing=True)]
check('[5] missing rows do not clash', m.validate(rows) == [])

rows = [existing(1, u'A'), m.make_new_row(5, u'')]
check('[5] blank new name blocked', any(u'blank' in p for p in m.validate(rows)))

rows = [existing(1, u'A'), existing(2, u'B'), m.make_new_row(3, u'a'), m.make_new_row(4, u'x|y')]
rows[1].BaseNote = u'Active workset'
probs = m.mark_problems(rows)
check('[5] both clashing rows flagged', rows[0].HasProblem and rows[2].HasProblem, repr(probs))
check('[5] bad char flagged on its row', u'contains' in rows[3].Note.lower(), rows[3].Note)
check('[5] clean row keeps its base note', not rows[1].HasProblem and rows[1].Note == u'Active workset')
rows[2].Name = u'C'
m.mark_problems(rows)
check('[5] fixing the clash clears both flags', not rows[0].HasProblem and not rows[2].HasProblem)

rows = [existing(1, u'Keep'), existing(2, u'Old', True), m.make_new_row(3, u'Fresh'),
        m.make_new_row(4, u'Ignored', missing=True)]
rows[1].Name = u'Renamed'
rows[1].Visible = False
rows[2].Visible = False
for x in rows:
    x.recompute()
cs = m.build_changeset(rows)
check('[5] creates', cs['creates'] == [{'key': u'new:3', 'name': u'Fresh', 'visible': False}], repr(cs))
check('[5] renames', cs['renames'] == [{'id': 2, 'old': u'Old', 'new': u'Renamed'}], repr(cs))
check('[5] visibility', cs['visibility'] == [{'id': 2, 'name': u'Renamed', 'visible': False}], repr(cs))
check('[5] untouched + missing rows excluded', len(m.changeset_lines(cs)) == 3)
check('[5] empty changeset detected', m.changeset_is_empty(m.build_changeset([existing(1, u'A')])))


# =============================================================================
# [6] temp names + live-model recheck
# =============================================================================

temps = m.plan_temp_names([4, 7], [u'Walls', u'WM_TEMP_4'])
check('[6] temp avoids taken names (case-insensitive)', temps[4] == u'WM_TEMP_4_2', repr(temps))
check('[6] temp per id', temps[7] == u'WM_TEMP_7')
check('[6] temps are valid workset names', all(m.norm(t).startswith(u'wm_temp_') for t in temps.values()))

model = {1: u'A', 2: u'B', 3: u'C'}
swap = {'creates': [], 'visibility': [],
        'renames': [{'id': 1, 'old': u'A', 'new': u'B'}, {'id': 2, 'old': u'B', 'new': u'A'}]}
check('[6] swap passes the model check', m.check_against_model(swap, model) == [])

reuse = {'creates': [{'key': u'new:1', 'name': u'A', 'visible': True}], 'visibility': [],
         'renames': [{'id': 1, 'old': u'A', 'new': u'Z'}]}
check('[6] create reusing a name a rename frees passes', m.check_against_model(reuse, model) == [])

clash = {'creates': [{'key': u'new:1', 'name': u'c', 'visible': True}], 'renames': [], 'visibility': []}
check('[6] create clashing with untouched workset fails', len(m.check_against_model(clash, model)) == 1)

stale = {'creates': [], 'visibility': [], 'renames': [{'id': 2, 'old': u'Was', 'new': u'X'}]}
check('[6] renamed-since-load detected', len(m.check_against_model(stale, model)) == 1)

gone = {'creates': [], 'renames': [], 'visibility': [{'id': 99, 'name': u'X', 'visible': False}]}
check('[6] deleted-since-load detected', len(m.check_against_model(gone, model)) == 1)


# =============================================================================

print('')
if _failures:
    print('FAILED {0} of {1} checks:'.format(len(_failures),
                                             len(_failures) + _passes[0]))
    for f in _failures:
        print('  x  {0}'.format(f))
    sys.exit(1)

print('worksets manager: all {0} checks passed.'.format(_passes[0]))
sys.exit(0)
