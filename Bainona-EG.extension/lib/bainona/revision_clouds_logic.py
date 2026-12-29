# -*- coding: utf-8 -*-
"""Revision Clouds logic and Revit operations.

Pure helpers and Revit actions for collecting, filtering, and removing
revision clouds and attached revision tags by revision, sheet, and view,
while preserving the revisions themselves and sheet revision assignments.
"""
import sys
import traceback
from bainona.ids import id_int, make_id
from bainona.sheet_studio_logic import counted
from bainona.transactions import commit, safe_rollback, CommitFailed, TransactionStatus

try:
    text_type = unicode
    string_types = (basestring,)
except NameError:
    text_type = str
    string_types = (str,)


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
                   owner_is_sheet=None, is_on_sheet=None):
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

    Returns
    -------
    dict
    """
    cid = id_int(cloud_id)
    rid = id_int(revision_id)
    ovid = id_int(owner_view_id) if owner_view_id is not None else None
    sid = id_int(sheet_id) if sheet_id is not None else None
    tags = [id_int(t) for t in (tag_ids or [])]

    vtype_str = text_type(owner_view_type or '')
    if owner_is_sheet is None:
        owner_is_sheet = (ovid is not None and ovid == sid) or ('Sheet' in vtype_str)
    if is_on_sheet is None:
        is_on_sheet = bool(owner_is_sheet or sid or sheet_number)

    return {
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

def filter_clouds(clouds, revision_ids=None, where='all', sheet_numbers=None):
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

    Returns
    -------
    list of dict
    """
    rev_filter = set(id_int(r) for r in revision_ids) if revision_ids is not None else None
    sheet_filter = set(text_type(s) for s in sheet_numbers) if sheet_numbers is not None else None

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

def collect_revision_clouds(doc):
    """Collect all RevisionCloud elements in doc and resolve their views, sheets and tags.

    Parameters
    ----------
    doc : Autodesk.Revit.DB.Document

    Returns
    -------
    list of dict
        Cloud rows built via make_cloud_row.
    """
    from Autodesk.Revit import DB
    from bainona.revisions_engine import collect_revisions

    # 1. Revision metadata and labels
    revisions = collect_revisions(doc)
    rev_labels = {}
    for r in revisions:
        rid = r['id']
        rev_labels[rid] = make_revision_label(r.get('sequence'), r.get('number'), r.get('description'))

    # 2. Viewports map: view_id -> [(sheet_id, sheet_number, sheet_name), ...]
    viewport_sheets = {}
    try:
        viewports = DB.FilteredElementCollector(doc).OfClass(DB.Viewport).ToElements()
        for vp in viewports:
            try:
                vid = id_int(vp.ViewId)
                sid = id_int(vp.SheetId)
                sheet = doc.GetElement(vp.SheetId)
                s_num = getattr(sheet, 'SheetNumber', '') if sheet else ''
                s_name = getattr(sheet, 'Name', '') if sheet else ''
                viewport_sheets.setdefault(vid, []).append((sid, s_num, s_name))
            except Exception:
                pass
    except Exception:
        pass

    # 3. Match RevisionCloudTags to RevisionClouds
    cloud_tags = {}
    try:
        tags = (DB.FilteredElementCollector(doc)
                .OfCategory(DB.BuiltInCategory.OST_RevisionCloudTags)
                .WhereElementIsNotElementType()
                .ToElements())
        for tag in tags:
            tid = id_int(tag.Id)
            matched_cids = []
            if hasattr(tag, 'GetTaggedLocalElementIds'):
                try:
                    matched_cids = [id_int(i) for i in tag.GetTaggedLocalElementIds()]
                except Exception:
                    pass
            elif hasattr(tag, 'TaggedLocalElementId'):
                try:
                    t_val = id_int(tag.TaggedLocalElementId)
                    if t_val not in (None, -1):
                        matched_cids = [t_val]
                except Exception:
                    pass
            elif hasattr(tag, 'GetTaggedElementIds'):
                try:
                    for le in tag.GetTaggedElementIds():
                        eid = id_int(getattr(le, 'LinkedElementId', le))
                        if eid not in (None, -1):
                            matched_cids.append(eid)
                except Exception:
                    pass

            for cid in matched_cids:
                cloud_tags.setdefault(cid, []).append(tid)
    except Exception:
        pass

    # 4. Collect RevisionClouds
    rows = []
    clouds = DB.FilteredElementCollector(doc).OfClass(DB.RevisionCloud).ToElements()
    for cloud in clouds:
        cid = id_int(cloud.Id)
        rid = id_int(cloud.RevisionId)
        ovid = id_int(cloud.OwnerViewId)
        owner_view = doc.GetElement(cloud.OwnerViewId)
        ov_name = getattr(owner_view, 'Name', '') if owner_view else ''
        ov_type = str(getattr(owner_view, 'ViewType', '')) if owner_view else ''

        owner_is_sheet = isinstance(owner_view, DB.ViewSheet) or ('Sheet' in ov_type)
        if owner_is_sheet:
            sid = ovid
            s_num = getattr(owner_view, 'SheetNumber', '') if owner_view else ''
            s_name = ov_name
            is_on_sheet = True
        elif ovid in viewport_sheets:
            placed = viewport_sheets[ovid]
            sid = placed[0][0]
            s_num = u', '.join(sorted(set(p[1] for p in placed)))
            s_name = u', '.join(sorted(set(p[2] for p in placed)))
            is_on_sheet = True
        else:
            sid = None
            s_num = ''
            s_name = ''
            is_on_sheet = False

        row = make_cloud_row(
            cloud_id=cid,
            revision_id=rid,
            revision_label=rev_labels.get(rid, 'Rev {0}'.format(rid)),
            owner_view_id=ovid,
            owner_view_name=ov_name,
            owner_view_type=ov_type,
            sheet_id=sid,
            sheet_number=s_num,
            sheet_name=s_name,
            tag_ids=cloud_tags.get(cid, []),
            owner_is_sheet=owner_is_sheet,
            is_on_sheet=is_on_sheet
        )
        rows.append(row)

    return rows


# =============================================================================
# 4. REVIT ACTION: REMOVE REVISION CLOUDS & TAGS
# =============================================================================

def remove_revision_clouds(doc, payload):
    """Delete revision clouds (and optionally attached tags) by revision, sheet, and view.

    Parameters
    ----------
    doc : Autodesk.Revit.DB.Document
    payload : dict
        - revision_ids : list of int (target revisions); missing or None = all, empty = none
        - where : str ('all', 'sheets', 'views')
        - sheet_numbers : list of str, optional (selected sheet numbers)
        - delete_tags : bool (whether to delete attached revision tags, default True)
        - cloud_ids : list of int, optional (explicit cloud IDs to remove)
        - tag_ids : list of int, optional (explicit tag IDs to remove)

    Returns
    -------
    dict
        Report dict matching Sheet Studio standard:
        {'summary': str, 'details': list, 'unresolved': bool,
         'deleted_clouds': int, 'deleted_tags': int, 'skipped': dict}
    """
    from Autodesk.Revit import DB
    from bainona.revisions_engine import collect_revisions

    report = {
        'summary': '',
        'details': [],
        'unresolved': False,
        'deleted_clouds': 0,
        'deleted_tags': 0,
        'skipped': {},
        'per_revision': {},
    }

    delete_tags = bool(payload.get('delete_tags', True))
    keep_on_sheets = bool(payload.get('keep_on_sheets', True))
    revision_ids = payload.get('revision_ids')
    target_revision_ids = None if revision_ids is None else set(id_int(r) for r in revision_ids)
    where_scope = payload.get('where', 'all')
    sheet_numbers = payload.get('sheet_numbers')

    # Revisions in doc for label formatting
    revisions = collect_revisions(doc)
    rev_by_id = dict((r['id'], r) for r in revisions)

    # Re-collect fresh from doc
    fresh_clouds = collect_revision_clouds(doc)

    # Filter candidate clouds
    if payload.get('cloud_ids'):
        explicit_cids = set(id_int(c) for c in payload['cloud_ids'])
        candidates = [c for c in fresh_clouds if c['cloud_id'] in explicit_cids]
    else:
        candidates = filter_clouds(
            fresh_clouds,
            revision_ids=target_revision_ids,
            where=where_scope,
            sheet_numbers=sheet_numbers
        )

    if not candidates:
        report['summary'] = 'No matching revision clouds found to remove'
        return report

    # Check worksharing checkout status for each candidate cloud and its owner view
    clouds_to_delete = []
    skipped_clouds = {}  # rid -> [{'cloud_id': cid, 'reason': reason}, ...]

    for c in candidates:
        cid = c['cloud_id']
        rid = c['revision_id']
        cloud_elem = doc.GetElement(make_id(cid))
        if cloud_elem is None or not getattr(cloud_elem, 'IsValidObject', True):
            continue

        skip_reason = None
        if getattr(doc, 'IsWorkshared', False):
            try:
                st_cloud = DB.WorksharingUtils.GetCheckoutStatus(doc, cloud_elem.Id)
                if st_cloud == DB.CheckoutStatus.OwnedByOtherUser:
                    tooltip = DB.WorksharingUtils.GetWorksharingTooltipInfo(doc, cloud_elem.Id)
                    owner = tooltip.Owner if tooltip and tooltip.Owner else 'another user'
                    skip_reason = 'cloud element is owned by {0}'.format(owner)
                elif c.get('owner_view_id'):
                    view_elem = doc.GetElement(make_id(c['owner_view_id']))
                    if view_elem is not None:
                        st_view = DB.WorksharingUtils.GetCheckoutStatus(doc, view_elem.Id)
                        if st_view == DB.CheckoutStatus.OwnedByOtherUser:
                            tooltip = DB.WorksharingUtils.GetWorksharingTooltipInfo(doc, view_elem.Id)
                            owner = tooltip.Owner if tooltip and tooltip.Owner else 'another user'
                            skip_reason = 'owner view {0} is owned by {1}'.format(
                                c.get('owner_view_name', c['owner_view_id']), owner)
            except Exception as ws_ex:
                skip_reason = 'could not verify worksharing status: {0}'.format(ws_ex)

        if skip_reason:
            skipped_clouds.setdefault(rid, []).append({'cloud_id': cid, 'reason': skip_reason})
            report['skipped'].setdefault(cid, skip_reason)
        else:
            clouds_to_delete.append(c)

    # Collect tags to delete
    tags_to_delete = []
    if delete_tags:
        for c in clouds_to_delete:
            for tid in c.get('tag_ids', []):
                tag_elem = doc.GetElement(make_id(tid))
                if tag_elem is None or not getattr(tag_elem, 'IsValidObject', True):
                    continue
                if getattr(doc, 'IsWorkshared', False):
                    try:
                        st_tag = DB.WorksharingUtils.GetCheckoutStatus(doc, tag_elem.Id)
                        if st_tag == DB.CheckoutStatus.OwnedByOtherUser:
                            continue
                    except Exception:
                        pass
                tags_to_delete.append(tid)

    if not clouds_to_delete:
        total_sk = sum(len(items) for items in skipped_clouds.values())
        report['summary'] = u'0 clouds deleted · {0} skipped'.format(counted(total_sk, 'cloud'))
        for rid, items in skipped_clouds.items():
            for item in items:
                report['details'].append(u'Cloud {0}: skipped — {1}'.format(item['cloud_id'], item['reason']))
        return report

    # Prepare element IDs to delete
    delete_ids = []
    seen = set()
    for c in clouds_to_delete:
        cid = c['cloud_id']
        if cid not in seen:
            seen.add(cid)
            delete_ids.append(make_id(cid))

    for tid in tags_to_delete:
        if tid not in seen:
            seen.add(tid)
            delete_ids.append(make_id(tid))

    # Single Transaction: "Sheet Studio: remove revision clouds"
    tx = DB.Transaction(doc, 'Sheet Studio: remove revision clouds')
    try:
        if tx.Start() != DB.TransactionStatus.Started:
            raise RuntimeError('Could not start transaction "Sheet Studio: remove revision clouds"')

        # Revisions each sheet shows now (clouds on it or on its views + additional).
        before = {}
        if keep_on_sheets:
            for sheet in DB.FilteredElementCollector(doc).OfClass(DB.ViewSheet):
                before[id_int(sheet.Id)] = (sheet, set(id_int(r) for r in sheet.GetAllRevisionIds()))

        id_collection = _id_list(delete_ids)
        doc.Delete(id_collection)

        # A revision shown only because of the deleted clouds would drop off the
        # sheet's revision schedule; add it back as an additional revision.
        kept = 0
        if keep_on_sheets and before:
            doc.Regenerate()
            for sid, (sheet, rev_before) in before.items():
                lost = rev_before - set(id_int(r) for r in sheet.GetAllRevisionIds())
                if not lost:
                    continue
                extra = set(id_int(r) for r in sheet.GetAdditionalRevisionIds()) | lost
                sheet.SetAdditionalRevisionIds(_id_list([make_id(r) for r in sorted(extra)]))
                kept += 1
                report['details'].append(u'Sheet {0}: kept {1} as additional revision(s)'.format(
                    getattr(sheet, 'SheetNumber', sid), len(lost)))
        commit(tx)
        if kept:
            report['details'].insert(0, u'{0} kept their revisions on the revision schedule'.format(
                counted(kept, 'sheet')))
    except Exception as ex:
        if isinstance(ex, CommitFailed) and ex.status == TransactionStatus.Pending:
            # Pending: Revit still owns the outcome; make no further API calls.
            report['unresolved'] = True
            report['summary'] = 'Transaction is Pending; final outcome unresolved'
            report['details'].append('Revit returned TransactionStatus.Pending during remove revision clouds.')
            return report

        safe_rollback(tx)
        report['summary'] = u'Remove revision clouds rolled back: {0}'.format(ex)
        report['details'].append(traceback.format_exc())
        return report

    # Re-collect and verify how many requested clouds still exist
    requested_cids = [c['cloud_id'] for c in clouds_to_delete]
    still_existing = []
    for cid in requested_cids:
        elem = doc.GetElement(make_id(cid))
        if elem is not None and getattr(elem, 'IsValidObject', True):
            still_existing.append(cid)

    actually_deleted_clouds = len(requested_cids) - len(still_existing)
    actually_deleted_tags = len(tags_to_delete)

    # Per-revision breakdown
    active_rids = sorted(set(c['revision_id'] for c in candidates) | set(skipped_clouds.keys()))
    for rid in active_rids:
        rev_info = rev_by_id.get(rid, {})
        rev_num = rev_info.get('number', str(rid))
        rev_desc = rev_info.get('description', '')

        del_c = sum(1 for c in clouds_to_delete
                    if c['revision_id'] == rid and c['cloud_id'] not in still_existing)
        del_t = sum(len(c.get('tag_ids', [])) for c in clouds_to_delete
                    if c['revision_id'] == rid and c['cloud_id'] not in still_existing) if delete_tags else 0
        sk_count = len(skipped_clouds.get(rid, []))

        report['per_revision'][rid] = {
            'deleted_clouds': del_c,
            'deleted_tags': del_t,
            'skipped': sk_count,
        }

        report['details'].append(
            u'Rev {0} ({1}): {2} clouds deleted, {3} tags deleted, {4} skipped'.format(
                rev_num, rev_desc or 'no description', del_c, del_t, sk_count
            )
        )

    for rid, items in skipped_clouds.items():
        for item in items:
            report['details'].append(u'Cloud {0}: skipped — {1}'.format(item['cloud_id'], item['reason']))

    if still_existing:
        report['details'].append(
            u'{0} clouds unexpectedly still exist after deletion: {1}'.format(
                len(still_existing), still_existing
            )
        )

    total_skipped = sum(len(items) for items in skipped_clouds.values())
    report['deleted_clouds'] = actually_deleted_clouds
    report['deleted_tags'] = actually_deleted_tags
    report['summary'] = u'{0} deleted ({1}) · {2} skipped'.format(
        counted(actually_deleted_clouds, 'cloud'),
        counted(actually_deleted_tags, 'tag'),
        counted(total_skipped, 'cloud')
    )

    return report
