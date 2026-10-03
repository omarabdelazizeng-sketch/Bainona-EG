# -*- coding: utf-8 -*-
# Worksets Manager -- Revit side: read the model, execute and verify an Apply.
# Author: Omar Abdelaziz
#
# Called from script.py only, after the window has closed (the critical WPF
# rule: no Revit writes inside ShowDialog).
#
# Apply contract (agreed in the plan, reviewed against Codex):
#   1. Re-check the changeset against the model as it is NOW.
#   2. Take ownership of every existing workset the changeset touches, with no
#      transaction open (WorksharingUtils refuses to run inside one). Whatever
#      cannot be obtained is SKIPPED -- and the reduced changeset is re-checked,
#      because dropping one half of a swap would make the other half collide.
#   3. One TransactionGroup, assimilated -> ONE entry on the Undo stack:
#        temp names -> create -> final names -> default visibility.
#      Any step failing rolls back the whole group: all or nothing.
#   4. Re-read the model and verify every change. Nothing is reported OK
#      from what the API calls returned -- only from what the model now says.

from Autodesk.Revit.DB import (
    ElementWorksetFilter,
    FilteredElementCollector,
    FilteredWorksetCollector,
    NamingUtils,
    Transaction,
    TransactionGroup,
    Workset,
    WorksetDefaultVisibilitySettings,
    WorksetId,
    WorksetKind,
    WorksetTable,
    WorksharingUtils,
)
from System.Collections.Generic import List

import wm_model


# =============================================================================
# READ
# =============================================================================

def user_worksets(doc):
    return list(FilteredWorksetCollector(doc).OfKind(WorksetKind.UserWorkset).ToWorksets())


def element_count(doc, workset):
    """Elements on an OPEN workset, or None. A closed workset's elements are
    not loaded, so the caller must not show a count for it at all."""
    if not workset.IsOpen:
        return None
    try:
        return (FilteredElementCollector(doc)
                .WherePasses(ElementWorksetFilter(workset.Id, False))
                .GetElementCount())
    except Exception:
        return None


def collect_rows(doc):
    """Every user workset as a WorksetRow, sorted by name."""
    username = doc.Application.Username or u''
    try:
        active = doc.GetWorksetTable().GetActiveWorksetId().IntegerValue
    except Exception:
        active = None
    rows = []
    for ws in user_worksets(doc):
        ws_int = ws.Id.IntegerValue
        owner = ws.Owner or u''
        if owner and owner == username:
            owner = u'You'
        row = wm_model.WorksetRow(
            u'ws:{0}'.format(ws_int), ws.Name, ws.IsVisibleByDefault,
            ws_id=ws_int, element_count=element_count(doc, ws),
            is_open=ws.IsOpen, owner=owner, is_active=(ws_int == active))
        if row.IsActive:
            row.BaseNote = row.Note = u'Active workset'
        rows.append(row)
    rows.sort(key=lambda r: wm_model.norm(r.Name))
    return rows


def names_by_id(doc):
    return dict((ws.Id.IntegerValue, ws.Name) for ws in user_worksets(doc))


# =============================================================================
# APPLY
# =============================================================================

class ApplyReport(object):
    """What happened, for script.py to print and summarise."""

    def __init__(self):
        self.done      = []   # verified changes (text)
        self.skipped   = []   # not attempted, with reason
        self.failed    = []   # verification mismatches after commit
        self.aborted   = None # reason nothing was changed at all
        self.now_owned = []   # worksets this run checked out (outside Undo)


class _StepFailed(Exception):
    def __init__(self, step, error):
        Exception.__init__(self, u'{0}: {1}'.format(step, error))
        self.step = step


def _invalid_names(cs):
    """Names Revit itself would refuse (NamingUtils is the authority; the
    model's PROHIBITED_CHARS is only the window's early warning)."""
    bad = []
    names = [c['name'] for c in cs['creates']] + [r['new'] for r in cs['renames']]
    for name in names:
        try:
            if not NamingUtils.IsValidName(name):
                bad.append(name)
        except Exception:
            pass
    return bad


def _checkout(doc, ws_ints, output):
    """Make sure the current user owns every workset in `ws_ints`.

    Returns (owned set, newly owned set). Never raises: a failed checkout just
    means those worksets come back not owned and get skipped."""
    by_id = dict((ws.Id.IntegerValue, ws) for ws in user_worksets(doc))
    already = set(i for i in ws_ints if i in by_id and by_id[i].IsEditable)
    wanted = [i for i in ws_ints if i in by_id and i not in already]
    owned = set(already)
    if wanted:
        ids = List[WorksetId]([WorksetId(i) for i in wanted])
        try:
            got = WorksharingUtils.CheckoutWorksets(doc, ids)
            for wid in got:
                owned.add(wid.IntegerValue)
        except Exception as ex:
            output.print_md(u'&nbsp;&nbsp;&nbsp;[WARN] Could not check out worksets: {0}'.format(ex))
    return owned, owned - already


def _owner_of(doc, ws_int):
    for ws in user_worksets(doc):
        if ws.Id.IntegerValue == ws_int:
            return ws.Owner or u'another user'
    return u'nobody (workset missing)'


def _run_step(doc, step, work):
    t = Transaction(doc, u'Worksets Manager -- {0}'.format(step))
    try:
        t.Start()
        work()
        status = t.Commit()
    except Exception as ex:
        if t.HasStarted() and not t.HasEnded():
            try:
                t.RollBack()
            except Exception:
                pass
        raise _StepFailed(step, ex)
    if str(status) != 'Committed':
        raise _StepFailed(step, u'transaction ended as {0}'.format(status))


def execute(doc, cs, output):
    """Run a changeset (see wm_model.build_changeset). Returns ApplyReport."""
    report = ApplyReport()

    # [1] Re-check against the model as it is now.
    problems = wm_model.check_against_model(cs, names_by_id(doc))
    bad_names = _invalid_names(cs)
    if bad_names:
        problems.append(u'Revit refuses these names: {0}'.format(u', '.join(bad_names)))
    if problems:
        report.aborted = u'The model no longer matches what you staged:\n- ' + u'\n- '.join(problems)
        return report

    # [2] Ownership. Creating a workset needs none; renaming or changing an
    # existing workset needs it, and the model must be told before any
    # transaction opens.
    touched = sorted(set([r['id'] for r in cs['renames']] + [v['id'] for v in cs['visibility']]))
    owned, newly = _checkout(doc, touched, output)
    # Ownership is taken outside the Undo stack and stays taken even if the
    # Apply stops below -- so the report names it on every path out.
    _note_ownership(doc, report, newly)

    kept = {'creates': list(cs['creates']), 'renames': [], 'visibility': []}
    for key in ('renames', 'visibility'):
        for item in cs[key]:
            if item['id'] in owned:
                kept[key].append(item)
            else:
                label = item.get('old') or item.get('name')
                report.skipped.append(u'"{0}": owned by {1}'.format(label, _owner_of(doc, item['id'])))
    if report.skipped:
        problems = wm_model.check_against_model(kept, names_by_id(doc))
        if problems:
            report.aborted = (u'Some worksets could not be checked out, and without them '
                              u'the remaining renames would collide:\n- ' + u'\n- '.join(problems)
                              + u'\n\nNothing was changed.')
            return report
    if wm_model.changeset_is_empty(kept):
        report.aborted = u'Nothing left to apply after skipping worksets you could not check out.'
        return report

    # [3] One group, one Undo.
    renames = kept['renames']
    temps = wm_model.plan_temp_names(
        [r['id'] for r in renames],
        list(names_by_id(doc).values()) + [r['new'] for r in renames]
        + [c['name'] for c in kept['creates']])
    created = {}   # create key -> WorksetId int

    def _to_temp():
        for r in renames:
            WorksetTable.RenameWorkset(doc, WorksetId(r['id']), temps[r['id']])

    def _create():
        settings = WorksetDefaultVisibilitySettings.GetWorksetDefaultVisibilitySettings(doc)
        for c in kept['creates']:
            ws = Workset.Create(doc, c['name'])
            created[c['key']] = ws.Id.IntegerValue
            if not c['visible']:
                settings.SetWorksetVisibility(ws.Id, False)

    def _to_final():
        for r in renames:
            WorksetTable.RenameWorkset(doc, WorksetId(r['id']), r['new'])

    def _visibility():
        settings = WorksetDefaultVisibilitySettings.GetWorksetDefaultVisibilitySettings(doc)
        for v in kept['visibility']:
            settings.SetWorksetVisibility(WorksetId(v['id']), bool(v['visible']))

    steps = []
    if renames:
        steps.append(('rename to temporary names', _to_temp))
    if kept['creates']:
        steps.append(('create worksets', _create))
    if renames:
        steps.append(('rename to final names', _to_final))
    if kept['visibility']:
        steps.append(('visible in all views', _visibility))

    group = TransactionGroup(doc, u'Worksets Manager')
    try:
        group.Start()
        for step, work in steps:
            output.print_md(u'&nbsp;&nbsp;&nbsp;[..] {0}'.format(step))
            _run_step(doc, step, work)
        group.Assimilate()
    except Exception as ex:
        try:
            if group.HasStarted() and not group.HasEnded():
                group.RollBack()
        except Exception:
            pass
        report.aborted = (u'Apply failed and everything was rolled back -- the model '
                          u'is exactly as before.\n\n{0}'.format(ex))
        return report

    # [4] Verify from the model, not from the calls.
    _verify(doc, kept, created, temps, report)
    _note_ownership(doc, report, newly)    # re-read: names may have changed
    return report


def _note_ownership(doc, report, ws_ints):
    current = names_by_id(doc)
    report.now_owned = sorted(current.get(i, u'?') for i in ws_ints)


def _verify(doc, cs, created, temps, report):
    current = dict((ws.Id.IntegerValue, ws) for ws in user_worksets(doc))

    def _vis(ws_int):
        ws = current.get(ws_int)
        return None if ws is None else ws.IsVisibleByDefault

    for c in cs['creates']:
        ws_int = created.get(c['key'])
        ws = current.get(ws_int)
        if ws is None or ws.Name != c['name']:
            report.failed.append(u'Create "{0}": not found after commit'.format(c['name']))
        elif _vis(ws_int) != bool(c['visible']):
            report.failed.append(u'Create "{0}": visibility reads {1}'.format(c['name'], _vis(ws_int)))
        else:
            report.done.append(u'Created "{0}"{1}'.format(
                c['name'], u'' if c['visible'] else u' (hidden in all views)'))
    for r in cs['renames']:
        ws = current.get(r['id'])
        if ws is None or ws.Name != r['new']:
            report.failed.append(u'Rename "{0}" -> "{1}": workset reads "{2}"'.format(
                r['old'], r['new'], ws.Name if ws else u'(missing)'))
        else:
            report.done.append(u'Renamed "{0}" -> "{1}"'.format(r['old'], r['new']))
    for v in cs['visibility']:
        if _vis(v['id']) != bool(v['visible']):
            report.failed.append(u'Visible in all views "{0}": reads {1}'.format(v['name'], _vis(v['id'])))
        else:
            report.done.append(u'Visible in all views "{0}" -> {1}'.format(
                v['name'], u'Yes' if v['visible'] else u'No'))
    # Only THIS run's temp names count: a workset someone named WM_TEMP_...
    # by hand is not a leftover, and must not fail a successful Apply.
    ours = set(wm_model.norm(t) for t in temps.values())
    leftovers = [ws.Name for ws in current.values() if wm_model.norm(ws.Name) in ours]
    if leftovers:
        report.failed.append(u'Temporary names left behind: {0}'.format(u', '.join(leftovers)))
