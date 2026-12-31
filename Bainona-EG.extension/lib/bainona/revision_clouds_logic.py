# -*- coding: utf-8 -*-
"""Revision Clouds logic and Revit operations.

Pure helpers and Revit actions for collecting, filtering, and removing
revision clouds and attached revision tags by revision, sheet, and view,
while preserving the revisions themselves and sheet revision assignments.
"""
import sys
import traceback
from bainona.ids import id_int, make_id
from bainona.sheet_studio_logic import counted, natural_sort_key
from bainona.transactions import commit, safe_rollback, CommitFailed, TransactionStatus

try:
    text_type = unicode
    string_types = (basestring,)
except NameError:
    text_type = str
    string_types = (str,)

TX_NAME = 'Sheet Studio: remove revision clouds'
ISSUED = u'revision is issued: untick Issued in Revit first'
# Native wrappers of a Pending transaction must stay alive until Revit resolves it.
_unresolved_handles = []


def _unique(values):
    seen, out = set(), []
    for value in values:
        if value not in seen:
            seen.add(value)
            out.append(value)
    return out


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


# =============================================================================
# 1. PURE ROW MODEL & REVISION LABELS
# =============================================================================

def make_revision_label(sequence=None, number=None, description=None):
    """Format a consistent human-readable label for a revision.

    Examples:
        make_revision_label(1, 'A', 'Initial Issue') -> 'Seq 1 · Rev A · Initial Issue'
        make_revision_label(2, '', 'Tender') -> 'Seq 2 · Tender'
        make_revision_label(3, '01', '') -> 'Seq 3 · Rev 01'
    """
    parts = []
    if sequence is not None and str(sequence) != '':
        parts.append('Seq {0}'.format(sequence))
    if number:
        parts.append('Rev {0}'.format(number))
    if description:
        parts.append(text_type(description))
    return ' · '.join(parts) if parts else 'Revision'


def make_cloud_row(cloud_id, revision_id, revision_label='', owner_view_id=None,
                   owner_view_name='', owner_view_type='', sheet_id=None,
                   sheet_number='', sheet_name='', tag_ids=None,
                   owner_is_sheet=None, is_on_sheet=None,
                   sheet_ids=None, shown_ids=None, sheet_numbers=None, blocked=u''):
    """Build a normalised dictionary representing a single revision cloud.

    Parameters
    ----------
    cloud_id : int or ElementId
    revision_id : int or ElementId
    revision_label : str
    owner_view_id : int or ElementId, optional
    owner_view_name : str
    owner_view_type : str
    sheet_id : int or ElementId, optional
    sheet_number : str
    sheet_name : str
    tag_ids : list of int/ElementId, optional
    owner_is_sheet : bool, optional
    is_on_sheet : bool, optional
    sheet_ids : every sheet the cloud is on (default: sheet_id)
    shown_ids : sheets that carry its revision because of it (default: sheet_ids)
    sheet_numbers : numbers of sheet_ids (default: sheet_number)
    blocked : u'' or why it cannot be deleted

    Returns
    -------
    dict
    """
    cid = id_int(cloud_id)
    rid = id_int(revision_id)
    ovid = id_int(owner_view_id) if owner_view_id is not None else None
    sid = id_int(sheet_id) if sheet_id is not None else None
    tags = _unique(id_int(t) for t in (tag_ids or []))
    if sheet_ids is None:
        sheet_ids = [sid] if sid is not None else []
    sheet_ids = sorted(set(id_int(s) for s in sheet_ids))
    shown_ids = sorted(set(id_int(s) for s in shown_ids)) if shown_ids is not None else list(sheet_ids)
    if sheet_numbers is None:
        sheet_numbers = [sheet_number] if sheet_number else []

    vtype_str = text_type(owner_view_type or '')
    if owner_is_sheet is None:
        owner_is_sheet = (ovid is not None and ovid == sid) or ('Sheet' in vtype_str)
    if is_on_sheet is None:
        is_on_sheet = bool(owner_is_sheet or sid or sheet_number)

    return {
        'sheet_ids': sheet_ids,
        'shown_ids': shown_ids,
        'sheet_numbers': [text_type(n) for n in sheet_numbers],
        'blocked': text_type(blocked or u''),
        'cloud_id': cid,
        'revision_id': rid,
        'revision_label': text_type(revision_label or ''),
        'owner_view_id': ovid,
        'owner_view_name': text_type(owner_view_name or ''),
        'owner_view_type': vtype_str,
        'sheet_id': sid,
        'sheet_number': text_type(sheet_number or ''),
        'sheet_name': text_type(sheet_name or ''),
        'tag_ids': tags,
        'owner_is_sheet': bool(owner_is_sheet),
        'is_on_sheet': bool(is_on_sheet),
    }


# =============================================================================
# 2. FILTERING & SUMMARY HELPERS
# =============================================================================

def filter_clouds(clouds, revision_ids=None, where='all', sheet_numbers=None, sheet_ids=None):
    """Filter cloud rows by revision IDs, placement scope, and sheet numbers.

    Parameters
    ----------
    clouds : iterable of dict
        Cloud rows built via make_cloud_row.
    revision_ids : iterable of int, optional
        Only include clouds belonging to these revision IDs. None matches all;
        an EMPTY list matches nothing (no revision ticked must never mean every cloud).
    where : str
        'all' / 'both' : all clouds
        'sheets' / 'only_on_sheets' / 'on_sheets' : owner view is a sheet
        'views' / 'only_in_views' / 'in_views' : owner view is not a sheet
    sheet_numbers : iterable of str, optional
        If provided (not None), only include clouds whose sheet_number is in this list.
        None means no sheet filtering.
    sheet_ids : iterable of int, optional
        Only clouds on one of these sheets (any of their 'sheet_ids'). None = no filter,
        empty = nothing. Two sheets with the same number stay apart.

    Returns
    -------
    list of dict
    """
    rev_filter = set(id_int(r) for r in revision_ids) if revision_ids is not None else None
    sheet_filter = set(text_type(s) for s in sheet_numbers) if sheet_numbers is not None else None
    id_filter = set(id_int(s) for s in sheet_ids) if sheet_ids is not None else None

    where_clean = (where or 'all').lower()
    matched = []

    for cloud in clouds:
        # 1. Revision filter
        if rev_filter is not None and cloud['revision_id'] not in rev_filter:
            continue

        # 2. Where scope: 'on sheets' vs 'in views'
        owner_is_sheet = cloud.get('owner_is_sheet') or ('Sheet' in cloud.get('owner_view_type', ''))
        if where_clean in ('sheets', 'only_on_sheets', 'on_sheets'):
            if not owner_is_sheet:
                continue
        elif where_clean in ('views', 'only_in_views', 'in_views'):
            if owner_is_sheet:
                continue

        # 3. Sheet number filter
        if sheet_filter is not None:
            c_sheet = cloud.get('sheet_number', '')
            c_sheets = cloud.get('sheet_numbers')
            if c_sheets:
                if not any(text_type(s) in sheet_filter for s in c_sheets):
                    continue
            else:
                if text_type(c_sheet) not in sheet_filter:
                    continue

        # 4. Sheet id filter
        if id_filter is not None:
            on = cloud.get('sheet_ids')
            if on is None:
                on = [cloud['sheet_id']] if cloud.get('sheet_id') is not None else []
            if not id_filter.intersection(on):
                continue

        matched.append(cloud)

    return matched


def count_clouds_per_revision(clouds):
    """Return dict mapping revision_id -> count of clouds."""
    counts = {}
    for cloud in clouds:
        rid = cloud['revision_id']
        counts[rid] = counts.get(rid, 0) + 1
    return counts


def count_tags_per_revision(clouds):
    """Return dict mapping revision_id -> count of attached tags."""
    counts = {}
    for cloud in clouds:
        rid = cloud['revision_id']
        counts[rid] = counts.get(rid, 0) + len(cloud.get('tag_ids', []))
    return counts


def summarize_clouds(clouds):
    """Return summary dictionary with totals and per-revision breakdown.

    Returns
    -------
    dict
        {
            'total_clouds': int,
            'total_tags': int,
            'by_revision': {
                rev_id: {
                    'cloud_count': int,
                    'tag_count': int,
                    'cloud_ids': list of int,
                    'tag_ids': list of int
                }
            }
        }
    """
    by_rev = {}
    total_tags = 0
    for cloud in clouds:
        rid = cloud['revision_id']
        cid = cloud['cloud_id']
        tids = cloud.get('tag_ids', [])
        total_tags += len(tids)

        if rid not in by_rev:
            by_rev[rid] = {
                'cloud_count': 0,
                'tag_count': 0,
                'cloud_ids': [],
                'tag_ids': []
            }
        by_rev[rid]['cloud_count'] += 1
        by_rev[rid]['tag_count'] += len(tids)
        by_rev[rid]['cloud_ids'].append(cid)
        by_rev[rid]['tag_ids'].extend(tids)

    return {
        'total_clouds': len(clouds),
        'total_tags': total_tags,
        'by_revision': by_rev,
    }


# =============================================================================
# 3. REVIT DATA COLLECTION (READ-ONLY)
# =============================================================================

def _other_owner(doc, DB, element_id):
    """Name of the other user who owns this element, or u''."""
    if not getattr(doc, 'IsWorkshared', False):
        return u''
    if DB.WorksharingUtils.GetCheckoutStatus(doc, element_id) != DB.CheckoutStatus.OwnedByOtherUser:
        return u''
    info = DB.WorksharingUtils.GetWorksharingTooltipInfo(doc, element_id)
    return text_type(info.Owner) if info is not None and info.Owner else u'another user'


def _group_size(doc, group_id):
    """Instances of the cloud's group type; None when unreadable (then the cloud stays blocked)."""
    try:
        return int(doc.GetElement(group_id).GroupType.Groups.Size)
    except Exception:
        return None


def cloud_blocked(doc, cloud):
    """u'' when Revit lets this cloud be deleted, else the reason. Facts measured in Revit 2024:
    an issued revision's cloud throws on Delete; a grouped one goes only when its group type has one instance."""
    from Autodesk.Revit import DB
    if hasattr(cloud, 'IsRevisionIssued'):
        issued = cloud.IsRevisionIssued()
    else:
        issued = bool(getattr(doc.GetElement(cloud.RevisionId), 'Issued', False))
    if issued:
        return ISSUED
    group_id = getattr(cloud, 'GroupId', None)
    if id_int(group_id) not in (None, -1):
        size = _group_size(doc, group_id)
        if size != 1:
            return (u'in a group placed {0} times: edit the group in Revit'.format(size) if size
                    else u'in a group: edit the group in Revit')
    owner = _other_owner(doc, DB, cloud.Id)
    if owner:
        return u'owned by {0}'.format(owner)
    view = doc.GetElement(cloud.OwnerViewId)
    if view is not None:
        owner = _other_owner(doc, DB, view.Id)
        if owner:
            return u'its view "{0}" is owned by {1}'.format(getattr(view, 'Name', u''), owner)
    validation = getattr(DB, 'DocumentValidation', None)
    if validation is not None and not validation.CanDeleteElement(doc, cloud.Id):
        return u'Revit does not allow deleting it'
    return u''


def _placements(doc, DB, notes):
    """{view id: set(sheet ids)} from every viewport."""
    placed = {}
    for viewport in DB.FilteredElementCollector(doc).OfClass(DB.Viewport).ToElements():
        try:
            placed.setdefault(id_int(viewport.ViewId), set()).add(id_int(viewport.SheetId))
        except Exception as ex:
            notes.append(u'A viewport could not be read ({0}): a cloud may miss a sheet'.format(ex))
    return placed


def _dependents(doc, DB, notes):
    """{primary view id: [dependent view ids]}. A cloud drawn in a dependent view belongs to the primary."""
    out = {}
    for view in DB.FilteredElementCollector(doc).OfClass(DB.View).ToElements():
        try:
            primary = id_int(view.GetPrimaryViewId())
            if primary not in (None, -1):
                out.setdefault(primary, []).append(id_int(view.Id))
        except Exception as ex:
            notes.append(u'A view could not be read ({0}): a cloud may miss a sheet'.format(ex))
    return out


def _tagged_ids(tag):
    if hasattr(tag, 'GetTaggedLocalElementIds'):
        return [id_int(i) for i in tag.GetTaggedLocalElementIds()]
    if hasattr(tag, 'TaggedLocalElementId'):
        value = id_int(tag.TaggedLocalElementId)
        return [] if value in (None, -1) else [value]
    if not hasattr(tag, 'GetTaggedElementIds'):
        return []  # The category also holds plain family instances, which tag nothing.
    out = []
    for link_id in tag.GetTaggedElementIds():
        value = id_int(getattr(link_id, 'HostElementId', None))
        if value in (None, -1):
            value = id_int(getattr(link_id, 'LinkedElementId', link_id))
        if value not in (None, -1):
            out.append(value)
    return out


def _tags_by_cloud(doc, DB, notes):
    cloud_tags = {}
    tags = (DB.FilteredElementCollector(doc).OfCategory(DB.BuiltInCategory.OST_RevisionCloudTags)
            .WhereElementIsNotElementType().ToElements())
    for tag in tags:
        try:
            tid = id_int(tag.Id)
            for cid in _tagged_ids(tag):
                cloud_tags.setdefault(cid, []).append(tid)
        except Exception as ex:
            notes.append(u'A revision tag could not be read ({0}): tag counts may be low'.format(ex))
    return cloud_tags


def _cloud_row(doc, DB, cloud, labels, sheets, placed, dependents, cloud_tags):
    cid, rid, ovid = id_int(cloud.Id), id_int(cloud.RevisionId), id_int(cloud.OwnerViewId)
    owner_view = doc.GetElement(cloud.OwnerViewId)
    ov_name = text_type(getattr(owner_view, 'Name', u'') or u'') if owner_view is not None else u''
    ov_type = text_type(getattr(owner_view, 'ViewType', u'')) if owner_view is not None else u''
    owner_is_sheet = isinstance(owner_view, DB.ViewSheet) or ('Sheet' in ov_type)
    # GetSheetIds: the sheets that carry the revision because of this cloud (none for a legend).
    shown = set(id_int(s) for s in cloud.GetSheetIds())
    if owner_is_sheet:
        shown.add(ovid)
    on = set(shown)
    for vid in [ovid] + list(dependents.get(ovid, ())):
        on.update(placed.get(vid, ()))
    known = sorted(s for s in on if s in sheets)
    numbers = sorted((sheets[s][0] for s in known), key=natural_sort_key)
    try:
        blocked = cloud_blocked(doc, cloud)
    except Exception as ex:
        blocked = u'could not be checked: {0}'.format(ex)
    return make_cloud_row(
        cloud_id=cid, revision_id=rid, revision_label=labels.get(rid, u'Rev {0}'.format(rid)),
        owner_view_id=ovid, owner_view_name=ov_name, owner_view_type=ov_type,
        sheet_id=ovid if owner_is_sheet else (min(on) if on else None),
        sheet_number=u', '.join(_unique(numbers)),
        sheet_name=u', '.join(sorted(set(sheets[s][1] for s in known))),
        tag_ids=cloud_tags.get(cid, []), owner_is_sheet=owner_is_sheet, is_on_sheet=bool(on),
        sheet_ids=on, shown_ids=shown, sheet_numbers=numbers, blocked=blocked)


def _unreadable_row(cloud, labels, ex):
    """A cloud that could not be read stays in the list, blocked, so no count leaves it out."""
    try:
        cid = id_int(cloud.Id)
    except Exception:
        return None
    try:
        rid = id_int(cloud.RevisionId)
    except Exception:
        rid = -1
    return make_cloud_row(cid, rid, labels.get(rid, u'Rev {0}'.format(rid)), owner_is_sheet=False,
                          is_on_sheet=False, sheet_ids=[], shown_ids=[], sheet_numbers=[],
                          blocked=u'could not be read: {0}'.format(ex))


def collect_revision_clouds(doc, problems=None):
    """Collect all RevisionCloud elements in doc and resolve their views, sheets and tags.

    Parameters
    ----------
    doc : Autodesk.Revit.DB.Document
    problems : list, optional
        Gets one line for everything that could not be read (a count may then be low).

    Returns
    -------
    list of dict
        Cloud rows built via make_cloud_row, with sheet_ids (every sheet it is on:
        GetSheetIds, its owner sheet, and the sheets of its view or a dependent of it),
        shown_ids (GetSheetIds + owner sheet), sheet_numbers and blocked.
    """
    from Autodesk.Revit import DB
    from bainona.revisions_engine import collect_revisions
    notes = problems if problems is not None else []

    labels = {}
    for r in collect_revisions(doc):
        labels[r['id']] = make_revision_label(r.get('sequence'), r.get('number'), r.get('description'))
    sheets = {}
    for sheet in DB.FilteredElementCollector(doc).OfClass(DB.ViewSheet):
        try:
            sheets[id_int(sheet.Id)] = (text_type(sheet.SheetNumber), text_type(getattr(sheet, 'Name', u'') or u''))
        except Exception as ex:
            notes.append(u'A sheet could not be read ({0})'.format(ex))
    placed = _placements(doc, DB, notes)
    dependents = _dependents(doc, DB, notes)
    cloud_tags = _tags_by_cloud(doc, DB, notes)

    rows = []
    for cloud in DB.FilteredElementCollector(doc).OfClass(DB.RevisionCloud).ToElements():
        try:
            rows.append(_cloud_row(doc, DB, cloud, labels, sheets, placed, dependents, cloud_tags))
        except Exception as ex:
            row = _unreadable_row(cloud, labels, ex)
            if row is None:
                notes.append(u'A revision cloud could not be read at all ({0})'.format(ex))
            else:
                rows.append(row)
    return rows


# =============================================================================
# 4. REVIT ACTION: REMOVE REVISION CLOUDS & TAGS
# =============================================================================

def _pending(ex):
    return isinstance(ex, CommitFailed) and ex.status == TransactionStatus.Pending


def _exists(doc, eid):
    element = doc.GetElement(make_id(eid))
    return element is not None and getattr(element, 'IsValidObject', True)


def _all_ids(doc, DB, tags):
    collector = DB.FilteredElementCollector(doc)
    if tags:
        collector = collector.OfCategory(DB.BuiltInCategory.OST_RevisionCloudTags).WhereElementIsNotElementType()
    else:
        collector = collector.OfClass(DB.RevisionCloud)
    return set(id_int(element.Id) for element in collector.ToElements())


def _borrowed_sheet(doc, DB, cloud, owners):
    """With keep: a sheet owned by someone else cannot get the revision back."""
    for sid in cloud.get('shown_ids') or ():
        if sid not in owners:
            try:
                owners[sid] = _other_owner(doc, DB, make_id(sid))
            except Exception as ex:
                owners[sid] = u'(could not be checked: {0})'.format(ex)
        if owners[sid]:
            number = getattr(doc.GetElement(make_id(sid)), 'SheetNumber', sid)
            return u'sheet {0} is owned by {1}: its revision could not be kept there'.format(number, owners[sid])
    return u''


def _keep_on_sheet(doc, DB, sheet, lost):
    """Put revisions that left with their clouds back as additional ones. u'' or the reason."""
    sub = DB.SubTransaction(doc)
    try:
        sub.Start()
        extra = set(id_int(r) for r in sheet.GetAdditionalRevisionIds()) | set(lost)
        sheet.SetAdditionalRevisionIds(_id_list([make_id(r) for r in sorted(extra)]))
        doc.Regenerate()
        missing = set(lost) - set(id_int(r) for r in sheet.GetAllRevisionIds())
        if missing:
            raise ValueError(u'read-back is missing {0}'.format(counted(len(missing), 'revision')))
        commit(sub)
        return u''
    except Exception as ex:
        if _pending(ex):
            raise
        safe_rollback(sub)
        return text_type(ex) or ex.__class__.__name__


def _delete(doc, DB, go, delete_tags, out):
    """All clouds in ONE SubTransaction; if Revit refuses, one SubTransaction per cloud. True if any went."""
    per_cloud = []
    for cloud in go:
        per_cloud.append((cloud, [cloud['cloud_id']] + (list(cloud.get('tag_ids') or ()) if delete_tags else [])))
    everything = []
    for unused, ids in per_cloud:
        everything.extend(ids)
    sub = DB.SubTransaction(doc)
    try:
        sub.Start()
        doc.Delete(_id_list([make_id(i) for i in _unique(everything)]))
        commit(sub)
        return True
    except Exception as ex:
        if _pending(ex):
            raise
        safe_rollback(sub)
        out['batch_error'] = text_type(ex) or ex.__class__.__name__
    done = False
    for cloud, ids in per_cloud:
        live = [i for i in ids if _exists(doc, i)]
        if cloud['cloud_id'] not in live:
            continue
        sub = DB.SubTransaction(doc)
        try:
            sub.Start()
            doc.Delete(_id_list([make_id(i) for i in live]))
            commit(sub)
            done = True
        except Exception as ex:
            if _pending(ex):
                raise
            safe_rollback(sub)
            out['refused'][cloud['cloud_id']] = u'Revit refused to delete it: {0}'.format(ex)
    return done


def _remove_once(doc, DB, go, delete_tags, keep):
    """One transaction. Rolled back when nothing went or a kept revision could not be written back."""
    out = {'refused': {}, 'failed_sheets': {}, 'kept': [], 'batch_error': u''}
    affected = sorted(set(sid for cloud in go for sid in cloud.get('shown_ids') or ()))
    tx = DB.Transaction(doc, TX_NAME)
    if tx.Start() != DB.TransactionStatus.Started:
        raise RuntimeError(u'Could not start transaction "{0}"'.format(TX_NAME))
    try:
        before = []
        if keep:
            for sid in affected:
                sheet = doc.GetElement(make_id(sid))
                if isinstance(sheet, DB.ViewSheet):
                    before.append((sid, sheet, set(id_int(r) for r in sheet.GetAllRevisionIds())))
        went = _delete(doc, DB, go, delete_tags, out)
        if went and before:
            doc.Regenerate()
            for sid, sheet, revisions in before:
                lost = revisions - set(id_int(r) for r in sheet.GetAllRevisionIds())
                if not lost:
                    continue
                reason = _keep_on_sheet(doc, DB, sheet, lost)
                number = getattr(sheet, 'SheetNumber', sid)
                if reason:
                    out['failed_sheets'][sid] = (number, reason)
                else:
                    out['kept'].append((number, len(lost)))
        if not went or out['failed_sheets']:
            safe_rollback(tx)
            out['kept'] = []
            return out
        commit(tx)
        return out
    except Exception as ex:
        if _pending(ex):
            _unresolved_handles.append(tx)
            raise
        safe_rollback(tx)
        raise


def _choose(doc, DB, payload, fresh, report):
    """The clouds this run is about. An explicit cloud_ids list is the whole truth (empty = none)."""
    if payload.get('cloud_ids') is not None:
        wanted = set(id_int(c) for c in payload['cloud_ids'])
        chosen = [c for c in fresh if c['cloud_id'] in wanted]
        gone = len(wanted) - len(chosen)
        if gone:
            report['details'].append(u'{0} no longer in the model'.format(
                counted(gone, 'chosen cloud is', 'chosen clouds are')))
        return chosen
    return filter_clouds(fresh, revision_ids=payload.get('revision_ids'), where=payload.get('where', 'all'),
                         sheet_numbers=payload.get('sheet_numbers'), sheet_ids=payload.get('sheet_ids'))


def remove_revision_clouds(doc, payload):
    """Delete revision clouds (their tags always go with them) by revision, sheet, and view.

    Parameters
    ----------
    doc : Autodesk.Revit.DB.Document
    payload : dict
        - revision_ids : list of int (target revisions); missing or None = all, empty = none
        - where : str ('all', 'sheets', 'views')
        - sheet_numbers : list of str, optional (selected sheet numbers; old caller)
        - sheet_ids : list of int, optional (selected sheets, by id)
        - delete_tags : bool (also name the tags in the delete; Revit deletes them with the cloud anyway)
        - keep_on_sheets : bool (default True): a revision that was only on a sheet because of
          a deleted cloud is added back as an additional revision
        - cloud_ids : list of int, optional: when present the exact clouds (empty = none)

    Blocked clouds are skipped, never sent to Delete. Counts are elements that existed before
    and are gone after.

    Returns
    -------
    dict
        {'summary', 'details', 'unresolved', 'rolled_back', 'deleted_clouds', 'deleted_tags',
         'deleted_cloud_ids', 'deleted_tag_ids', 'skipped' {cloud id: reason}, 'per_revision'}
    """
    from Autodesk.Revit import DB
    from bainona.revisions_engine import collect_revisions

    report = {
        'summary': '',
        'details': [],
        'unresolved': False,
        'rolled_back': False,
        'deleted_clouds': 0,
        'deleted_tags': 0,
        'deleted_cloud_ids': [],
        'deleted_tag_ids': [],
        'skipped': {},
        'per_revision': {},
    }
    delete_tags = bool(payload.get('delete_tags', True))
    keep = bool(payload.get('keep_on_sheets', True))
    rev_by_id = dict((r['id'], r) for r in collect_revisions(doc))
    problems = []
    fresh = collect_revision_clouds(doc, problems)
    report['details'].extend(problems)
    candidates = _choose(doc, DB, payload, fresh, report)
    if not candidates:
        report['summary'] = u'Nothing deleted: no matching revision clouds'
        return report

    skipped, go, owners = [], [], {}
    workshared = getattr(doc, 'IsWorkshared', False)
    for cloud in candidates:
        reason = cloud.get('blocked') or u''
        if not reason and keep and workshared:
            reason = _borrowed_sheet(doc, DB, cloud, owners)
        if reason:
            skipped.append((cloud, reason))
        else:
            go.append(cloud)

    clouds_before, tags_before = _all_ids(doc, DB, False), _all_ids(doc, DB, True)
    kept, attempt = [], list(go)
    try:
        while attempt:
            out = _remove_once(doc, DB, attempt, delete_tags, keep)
            if out['batch_error']:
                report['details'].append(u'Deleting all at once failed ({0}); deleted one by one'.format(
                    out['batch_error']))
            refused, failed = out['refused'], out['failed_sheets']
            for cloud in attempt:
                if cloud['cloud_id'] in refused:
                    skipped.append((cloud, refused[cloud['cloud_id']]))
            if not failed:
                kept = out['kept']
                break
            # That attempt was rolled back. Try again without the clouds of the failed sheets.
            remaining, dropped = [], False
            for cloud in attempt:
                if cloud['cloud_id'] in refused:
                    continue
                hit = [sid for sid in cloud.get('shown_ids') or () if sid in failed]
                if hit:
                    dropped = True
                    skipped.append((cloud, u'its revision could not be kept on sheet {0}: {1}'.format(*failed[hit[0]])))
                else:
                    remaining.append(cloud)
            if not dropped:  # No cloud explains the failed sheets: stop rather than loop.
                why = u'; '.join(u'sheet {0}: {1}'.format(*value) for value in failed.values())
                for cloud in remaining:
                    skipped.append((cloud, u'revisions could not be kept ({0})'.format(why)))
                remaining = []
            attempt = remaining
    except Exception as ex:
        if _pending(ex):
            # Pending: Revit still owns the outcome; make no further API calls.
            report['unresolved'] = True
            report['summary'] = 'Transaction is Pending; final outcome unresolved'
            report['details'].append('Revit returned TransactionStatus.Pending during remove revision clouds.')
            return report
        report['rolled_back'] = True
        report['summary'] = u'Remove revision clouds rolled back: {0}'.format(ex)
        report['details'].append(traceback.format_exc())
        return report

    deleted = set(i for i in clouds_before if not _exists(doc, i))
    deleted_tags = set(i for i in tags_before if not _exists(doc, i))
    report['deleted_cloud_ids'], report['deleted_tag_ids'] = sorted(deleted), sorted(deleted_tags)
    report['deleted_clouds'], report['deleted_tags'] = len(deleted), len(deleted_tags)

    for cloud, reason in skipped:
        report['skipped'].setdefault(cloud['cloud_id'], reason)
    for cloud in candidates:
        entry = report['per_revision'].setdefault(cloud['revision_id'],
                                                  {'deleted_clouds': 0, 'deleted_tags': 0, 'skipped': 0})
        if cloud['cloud_id'] in deleted:
            entry['deleted_clouds'] += 1
            entry['deleted_tags'] += len([t for t in cloud.get('tag_ids') or () if t in deleted_tags])
        elif cloud['cloud_id'] in report['skipped']:
            entry['skipped'] += 1
    if kept:
        report['details'].append(u'{0} kept their revisions on the revision schedule'.format(counted(len(kept), 'sheet')))
        for number, count in kept:
            report['details'].append(u'Sheet {0}: kept {1} as additional revision(s)'.format(number, count))
    for rid in sorted(report['per_revision']):
        entry, info = report['per_revision'][rid], rev_by_id.get(rid, {})
        report['details'].append(u'Rev {0} ({1}): {2} clouds deleted, {3} tags deleted, {4} skipped'.format(
            info.get('number', rid), info.get('description') or u'no description',
            entry['deleted_clouds'], entry['deleted_tags'], entry['skipped']))
    for cloud, reason in skipped:
        report['details'].append(u'Cloud {0}: skipped — {1}'.format(cloud['cloud_id'], reason))
    still = [c['cloud_id'] for c in go if c['cloud_id'] not in deleted and c['cloud_id'] not in report['skipped']]
    if still:
        report['details'].append(u'{0} clouds unexpectedly still exist after deletion: {1}'.format(len(still), still))

    total_skipped = len(report['skipped'])
    if deleted:
        report['summary'] = u'{0} deleted ({1}) · {2} skipped'.format(
            counted(len(deleted), 'cloud'), counted(len(deleted_tags), 'tag'), counted(total_skipped, 'cloud'))
    else:
        first = (u' (cloud {0}: {1})'.format(skipped[0][0]['cloud_id'], skipped[0][1])) if skipped else u''
        report['summary'] = u'Nothing deleted · {0} skipped{1}'.format(counted(total_skipped, 'cloud'), first)
    return report
