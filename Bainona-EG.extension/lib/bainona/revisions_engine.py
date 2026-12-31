# -*- coding: utf-8 -*-
"""Sheet Studio P6: Revisions engine.

Provides pure matrix computation (build_matrix, stage_toggle, current_revision preview)
and Revit actions (apply_revision_changes, create_revision, read helpers) for
managing revision clouds, additional revisions, and sheet revision states.
"""
from bainona.ids import id_int, make_id
from bainona.sheet_studio_logic import counted
from bainona.transactions import assimilate, commit, safe_rollback

try:
    text_type = unicode
    string_types = (basestring,)
    integer_types = (int, long)
except NameError:
    text_type = str
    string_types = (str,)
    integer_types = (int,)


class UnresolvedTransaction(Exception):
    pass


# Native wrappers of a Pending transaction must stay alive until Revit resolves it.
_unresolved_handles = []


def _report():
    return {
        'summary': '',
        'details': [],
        'unresolved': False,
        'new_ids': [],
        'applied_edits': [],
        'skipped': {},
    }


def _rollback(tx):
    if tx is None:
        return
    try:
        from Autodesk.Revit import DB
        state = tx.GetStatus()
        if state == DB.TransactionStatus.Pending:
            raise UnresolvedTransaction('Revit transaction is Pending; its final outcome is unresolved.')
        if state == DB.TransactionStatus.Started:
            safe_rollback(tx)
            if tx.GetStatus() != DB.TransactionStatus.RolledBack:
                raise UnresolvedTransaction('Revit did not confirm rollback.')
    except UnresolvedTransaction:
        raise
    except Exception:
        safe_rollback(tx)


def _commit(tx):
    try:
        commit(tx)
    except Exception:
        try:
            from Autodesk.Revit import DB
            if tx.GetStatus() == DB.TransactionStatus.Pending:
                raise UnresolvedTransaction('Revit returned Pending.')
        except UnresolvedTransaction:
            raise
        except Exception:
            pass
        raise


def _start(doc, name, details):
    from Autodesk.Revit import DB
    tx = DB.Transaction(doc, name)
    try:
        if tx.Start() != DB.TransactionStatus.Started:
            raise RuntimeError('Could not start ' + name)
    except Exception:
        _rollback(tx)
        raise
    return tx


def _group(doc, name):
    from Autodesk.Revit import DB
    group = DB.TransactionGroup(doc, name)
    try:
        if group.Start() != DB.TransactionStatus.Started:
            raise RuntimeError('Could not start ' + name)
    except Exception:
        _rollback(group)
        raise
    return group


def _assimilate(group):
    try:
        assimilate(group)
    except Exception:
        try:
            from Autodesk.Revit import DB
            if group.GetStatus() == DB.TransactionStatus.Pending:
                raise UnresolvedTransaction('Transaction group completion is Pending; outcome unresolved.')
        except UnresolvedTransaction:
            raise
        except Exception:
            pass
        raise


def _finish_failure(report, group, tx, ex):
    if isinstance(ex, UnresolvedTransaction):
        report['unresolved'] = True
        report['details'].append(text_type(ex))
        report['summary'] = 'Unresolved Revit transaction — stopped; applied counts are unconfirmed'
        return
    try:
        _rollback(tx)
        _rollback(group)
    except UnresolvedTransaction as rollback_ex:
        report['unresolved'] = True
        report['details'].append(text_type(rollback_ex))
    report['details'].append(text_type(ex))
    if report['unresolved']:
        report['summary'] = 'Unresolved Revit transaction — stopped; applied counts are unconfirmed'
    else:
        report['applied_edits'] = []
        report['summary'] = 'Operation rolled back — no changes applied'


def _editable(doc, elements):
    if doc.IsReadOnly:
        return 'document is read-only'
    seen = set()
    for element in elements:
        if element is None:
            return 'an element no longer exists'
        eid = id_int(element.Id)
        if eid in seen:
            continue
        seen.add(eid)
        if not getattr(element, 'IsValidObject', True):
            return 'element {0} is no longer valid'.format(eid)
        if hasattr(element, 'GroupId') and id_int(element.GroupId) not in (None, -1):
            return 'element {0} belongs to a group'.format(eid)
        if not getattr(doc, 'IsWorkshared', False):
            continue
        try:
            from Autodesk.Revit import DB
            status = DB.WorksharingUtils.GetCheckoutStatus(doc, element.Id)
            if status == DB.CheckoutStatus.OwnedByOtherUser:
                tooltip = DB.WorksharingUtils.GetWorksharingTooltipInfo(doc, element.Id)
                owner = tooltip.Owner if tooltip and tooltip.Owner else 'another user'
                return 'owned by {0} (element {1})'.format(owner, eid)
        except Exception as ex:
            return 'could not check worksharing status: ' + text_type(ex)
    return ''


# =============================================================================
# 1. PURE PLANNING & MATRIX: build_matrix, stage_toggle, current_revisions
# =============================================================================

def calculate_current_revision(participating_revision_ids, revisions_by_id):
    """Return the revision with highest sequence among participating revision IDs.

    Parameters
    ----------
    participating_revision_ids : iterable of int
    revisions_by_id : dict mapping int -> dict
        Revisions dictionary containing at least 'sequence'.

    Returns
    -------
    dict or None
    """
    candidates = []
    for rid in participating_revision_ids:
        rev = revisions_by_id.get(id_int(rid))
        if rev is not None:
            candidates.append(rev)
    if not candidates:
        return None
    return max(candidates, key=lambda r: int(r.get('sequence', 0)))


def build_matrix(rows, revisions):
    """Build sheet x revision participation matrix and compute current revision per sheet.

    Parameters
    ----------
    rows : list of dict
        Each dict has 'id' (int), 'number' (str), 'name' (str),
        'cloud_revision_ids' (list/set of int), 'additional_revision_ids' (list/set of int).
    revisions : list of dict
        Sorted list of project revisions, each with 'id' (int), 'sequence' (int),
        'number' (str), 'description' (str), 'issued' (bool), etc.

    Returns
    -------
    dict
        {
            'matrix': dict mapping (sheet_id, revision_id) -> 'cloud' | 'additional' | 'none',
            'rows': list of dict,
            'revisions': list of dict,
            'current_revisions': dict mapping sheet_id -> revision dict or None
        }
    """
    matrix = {}
    current_revisions = {}
    revisions_by_id = dict((id_int(r['id']), r) for r in revisions)

    for row in rows:
        sid = id_int(row['id'])
        clouds = set(id_int(x) for x in row.get('cloud_revision_ids', []))
        additionals = set(id_int(x) for x in row.get('additional_revision_ids', []))

        active_rev_ids = set()
        for rev in revisions:
            rid = id_int(rev['id'])
            if rid in clouds:
                state = 'cloud'
                active_rev_ids.add(rid)
            elif rid in additionals:
                state = 'additional'
                active_rev_ids.add(rid)
            else:
                state = 'none'
            matrix[(sid, rid)] = state

        current_revisions[sid] = calculate_current_revision(active_rev_ids, revisions_by_id)

    return {
        'matrix': matrix,
        'rows': list(rows),
        'revisions': list(revisions),
        'current_revisions': current_revisions,
    }


def stage_toggle(current_state, revision, sheet_id=None, revision_id=None, options=None):
    """Validate and compute toggled revision matrix cell state.

    Rules:
    - 'cloud' state cannot be modified / removed.
    - Issued revisions cannot be toggled unless options['allow_issued'] is True.

    Parameters
    ----------
    current_state : str
        'cloud', 'additional', or 'none'.
    revision : dict
        Revision dict with 'issued' (bool) and other metadata.
    sheet_id : int, optional
    revision_id : int, optional
    options : dict, optional
        - allow_issued: bool (default False)

    Returns
    -------
    dict
        {'allowed': bool, 'state': str, 'reason': str}
    """
    options = options or {}
    allow_issued = bool(options.get('allow_issued', False))

    if current_state == 'cloud':
        return {
            'allowed': False,
            'state': current_state,
            'reason': 'Revision is shown in revision clouds on this sheet and cannot be removed',
        }

    if revision and revision.get('issued') and not allow_issued:
        return {
            'allowed': False,
            'state': current_state,
            'reason': 'Revision has been issued and cannot be modified',
        }

    new_state = 'additional' if current_state == 'none' else 'none'
    return {
        'allowed': True,
        'state': new_state,
        'reason': '',
    }


def preview_current_revisions(matrix, revisions, staged_changes=None):
    """Compute preview of current revisions for all sheets after applying staged cell changes.

    Parameters
    ----------
    matrix : dict
        Base matrix mapping (sheet_id, revision_id) -> state.
    revisions : list of dict
    staged_changes : dict, optional
        Dict mapping (sheet_id, revision_id) -> new_state.

    Returns
    -------
    dict mapping sheet_id -> revision dict or None
    """
    staged_changes = staged_changes or {}
    revisions_by_id = dict((id_int(r['id']), r) for r in revisions)
    sheet_ids = sorted(set(sid for (sid, _) in matrix.keys()))

    previews = {}
    for sid in sheet_ids:
        active_ids = set()
        for rev in revisions:
            rid = id_int(rev['id'])
            state = staged_changes.get((sid, rid), matrix.get((sid, rid), 'none'))
            if state in ('cloud', 'additional'):
                active_ids.add(rid)
        previews[sid] = calculate_current_revision(active_ids, revisions_by_id)

    return previews


# =============================================================================
# 2. REVIT ACTIONS & READ HELPERS
# =============================================================================

def _id_list(ids):
    """ICollection[ElementId] for the Revit API (a Python list does not convert)."""
    try:
        from System.Collections.Generic import List
        from Autodesk.Revit.DB import ElementId
    except ImportError:  # offline tests
        return list(ids)
    out = List[ElementId]()
    for i in ids:
        out.Add(i)
    return out


def get_sheet_cloud_revision_ids(doc, sheet):
    """Get set of revision IDs (int) that appear in revision clouds on a sheet.

    Prefers ViewSheet.GetAllRevisionCloudIds (2024+), then Revision.GetAllRevisionCloudIds (2023.1+),
    falling back to RevisionCloud.GetSheetIds.
    """
    cloud_rev_ids = set()
    sid = id_int(sheet.Id)

    # 1. ViewSheet.GetAllRevisionCloudIds (2024+)
    if hasattr(sheet, 'GetAllRevisionCloudIds'):
        try:
            cloud_ids = sheet.GetAllRevisionCloudIds()
            if cloud_ids is not None:
                for cid in cloud_ids:
                    cloud = doc.GetElement(cid)
                    if cloud is not None and hasattr(cloud, 'RevisionId'):
                        cloud_rev_ids.add(id_int(cloud.RevisionId))
                return cloud_rev_ids
        except Exception:
            pass

    from Autodesk.Revit import DB

    # 2. Revision.GetAllRevisionCloudIds (2023.1+)
    if hasattr(DB.Revision, 'GetAllRevisionCloudIds'):
        try:
            for rev in DB.FilteredElementCollector(doc).OfClass(DB.Revision):
                cids = DB.Revision.GetAllRevisionCloudIds(doc, rev.Id)
                if cids:
                    for cid in cids:
                        cloud = doc.GetElement(cid)
                        if cloud and hasattr(cloud, 'GetSheetIds'):
                            if sid in [id_int(s) for s in cloud.GetSheetIds()]:
                                cloud_rev_ids.add(id_int(rev.Id))
            if cloud_rev_ids:
                return cloud_rev_ids
        except Exception:
            pass

    # 3. Fallback: RevisionCloud.GetSheetIds
    try:
        clouds = DB.FilteredElementCollector(doc).OfClass(DB.RevisionCloud).ToElements()
        for cloud in clouds:
            if hasattr(cloud, 'GetSheetIds') and hasattr(cloud, 'RevisionId'):
                sheet_ids = [id_int(s) for s in cloud.GetSheetIds()]
                if sid in sheet_ids:
                    cloud_rev_ids.add(id_int(cloud.RevisionId))
    except Exception:
        pass

    return cloud_rev_ids


def collect_revisions(doc):
    """Collect all Revisions in sequence order from the document.

    Returns
    -------
    list of dict
        [{'id': int, 'sequence': int, 'number': str, 'description': str,
          'date': str, 'issued': bool, 'issued_to': str, 'issued_by': str}, ...]
    """
    from Autodesk.Revit import DB
    revs = list(DB.FilteredElementCollector(doc).OfClass(DB.Revision).ToElements())
    out = []
    for r in revs:
        sequence = getattr(r, 'SequenceNumber', 0)
        try:
            number = getattr(r, 'RevisionNumber', '')
        except Exception:
            # InvalidOperationException when revisions are numbered per sheet: there is
            # no project-wide number. Same text as sheet_data.collect_revisions.
            number = 'Seq {0}'.format(sequence)
        out.append({
            'id': id_int(r.Id),
            'sequence': sequence,
            'number': number,
            'description': getattr(r, 'Description', '') or '',
            'date': getattr(r, 'RevisionDate', '') or '',
            'issued': bool(getattr(r, 'Issued', False)),
            'issued_to': getattr(r, 'IssuedTo', '') or '',
            'issued_by': getattr(r, 'IssuedBy', '') or '',
        })
    out.sort(key=lambda r: int(r['sequence']))
    return out


def apply_revision_changes(doc, changes):
    """Apply additional revision changes to sheets.

    Merges with existing additional revision IDs; never removes cloud-derived revisions.

    Parameters
    ----------
    doc : Autodesk.Revit.DB.Document
    changes : dict or list
        Either:
        - dict: {sheet_id: {'add': [rev_ids], 'remove': [rev_ids]}}
        - dict: {(sheet_id, rev_id): 'additional' | 'none'}
        - list: [{'sheet_id': sid, 'add': [...], 'remove': [...]}, ...]

    Returns
    -------
    dict
        Report dict (_report): summary, details, unresolved, new_ids, applied_edits, skipped.
    """
    from Autodesk.Revit import DB
    report = _report()
    if not changes:
        report['summary'] = 'No revision changes to apply'
        return report

    # Normalise changes to {sheet_id: {'add': set(), 'remove': set()}}
    normalized = {}
    if isinstance(changes, dict):
        for key, val in changes.items():
            if isinstance(key, tuple) and len(key) == 2:
                sid, rid = id_int(key[0]), id_int(key[1])
                slot = normalized.setdefault(sid, {'add': set(), 'remove': set()})
                if val == 'additional':
                    slot['add'].add(rid)
                elif val == 'none':
                    slot['remove'].add(rid)
            else:
                sid = id_int(key)
                slot = normalized.setdefault(sid, {'add': set(), 'remove': set()})
                if isinstance(val, dict):
                    slot['add'].update(id_int(x) for x in val.get('add', []))
                    slot['remove'].update(id_int(x) for x in val.get('remove', []))
    elif isinstance(changes, (list, tuple)):
        for item in changes:
            sid = id_int(item.get('sheet_id'))
            slot = normalized.setdefault(sid, {'add': set(), 'remove': set()})
            slot['add'].update(id_int(x) for x in item.get('add', []))
            slot['remove'].update(id_int(x) for x in item.get('remove', []))

    group = tx = None
    applied_count = 0
    applied_notes = []

    try:
        group = _group(doc, 'Sheet Studio: Apply revision changes')
        tx = _start(doc, 'Sheet Studio: Update additional revisions batch', report['details'])

        for sid, action in sorted(normalized.items()):
            sheet = doc.GetElement(make_id(sid))
            if not isinstance(sheet, DB.ViewSheet):
                report['skipped'][sid] = 'sheet no longer exists'
                report['details'].append(u'Sheet id {0}: skipped — not a real sheet'.format(sid))
                continue

            reason = _editable(doc, [sheet])
            if reason:
                report['skipped'][sid] = reason
                report['details'].append(u'{0} [id {1}]: skipped — {2}'.format(sheet.SheetNumber, sid, reason))
                continue

            sub = DB.SubTransaction(doc)
            try:
                sub.Start()
                current_adds = set(id_int(x) for x in sheet.GetAdditionalRevisionIds())
                cloud_ids = get_sheet_cloud_revision_ids(doc, sheet)

                # Never touch cloud-derived revisions!
                valid_adds = set(action['add']) - cloud_ids
                valid_removes = set(action['remove']) - cloud_ids

                new_adds = (current_adds | valid_adds) - valid_removes

                id_list = _id_list([make_id(x) for x in sorted(new_adds)])
                sheet.SetAdditionalRevisionIds(id_list)
                doc.Regenerate()

                # Read-back verification
                actual_adds = set(id_int(x) for x in sheet.GetAdditionalRevisionIds())
                if actual_adds != new_adds:
                    raise ValueError('additional revision IDs read-back mismatch')

                _commit(sub)
                applied_count += 1
                report['applied_edits'].append(sid)
                applied_notes.append(u'Updated revisions on {0} — {1} [id {2}]'.format(
                    sheet.SheetNumber, sheet.Name, sid))
            except UnresolvedTransaction:
                raise
            except Exception as ex:
                _rollback(sub)
                report['skipped'][sid] = text_type(ex)
                report['details'].append(u'{0} [id {1}]: {2}'.format(sheet.SheetNumber, sid, text_type(ex)))

        _commit(tx)
        tx = None
        _assimilate(group)
        report['details'].extend(applied_notes)
        report['summary'] = u'{0} updated · {1} skipped'.format(
            counted(applied_count, 'sheet'), counted(len(report['skipped']), 'row'))
    except Exception as ex:
        _finish_failure(report, group, tx, ex)

    return report


def create_revision(doc, description='', date='', issued_to='', issued_by='', numbering=None):
    """Create a new project Revision element.

    Parameters
    ----------
    doc : Autodesk.Revit.DB.Document
    description : str, optional
    date : str, optional
    issued_to : str, optional
    issued_by : str, optional
    numbering : any, optional

    Returns
    -------
    int
        ElementId integer of the newly created Revision.
    """
    from Autodesk.Revit import DB
    tx = DB.Transaction(doc, 'Sheet Studio: Create Revision')
    try:
        if tx.Start() != DB.TransactionStatus.Started:
            raise RuntimeError('Could not start Create Revision transaction')
        rev = DB.Revision.Create(doc)
        if description:
            rev.Description = text_type(description)
        if date:
            rev.RevisionDate = text_type(date)
        if issued_to:
            rev.IssuedTo = text_type(issued_to)
        if issued_by:
            rev.IssuedBy = text_type(issued_by)
        _commit(tx)
        return id_int(rev.Id)
    except Exception:
        try:
            _rollback(tx)  # Raises UnresolvedTransaction when the transaction is Pending.
        except UnresolvedTransaction:
            _unresolved_handles.append(tx)
            raise
        raise


# =============================================================================
# 3. REVISION CLOUDS HELPERS & REVIT OPERATIONS
# =============================================================================
from bainona.revision_clouds_logic import (  # noqa: F401, E402
    make_revision_label,
    make_cloud_row,
    filter_clouds,
    count_clouds_per_revision,
    count_tags_per_revision,
    summarize_clouds,
    collect_revision_clouds,
    remove_revision_clouds,
)

