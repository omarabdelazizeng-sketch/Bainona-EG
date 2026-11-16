# -*- coding: utf-8 -*-
"""Sheet Studio P7: View/Sheet Sets engine.

Provides pure set operations (validation, member add/remove, row filtering)
and Revit actions (list_sets, save_set, delete_set) with PrintManager snapshot
and restore.
"""
from bainona.ids import id_int, make_id
from bainona.name_tokens import revit_name_error
from bainona.transactions import commit, safe_rollback

try:
    text_type = unicode
    string_types = (basestring,)
    integer_types = (int, long)
except NameError:
    text_type = str
    string_types = (str,)
    integer_types = (int,)


# =============================================================================
# 1. PURE SET OPERATIONS
# =============================================================================

def validate_set_name(name, existing_names=None, allow_empty=False):
    """Validate a View/Sheet Set name against empty, invalid chars, and duplicates.

    Parameters
    ----------
    name : str
    existing_names : iterable of str, optional
    allow_empty : bool, optional

    Returns
    -------
    str
        Error description, or empty string if valid.
    """
    name_str = text_type(name or '').strip()
    if not allow_empty and not name_str:
        return 'View/Sheet Set name cannot be empty.'

    char_err = revit_name_error(name_str, allow_blank=allow_empty, field='View/Sheet Set name')
    if char_err:
        return char_err

    if existing_names:
        existing_lower = set(text_type(n).strip().lower() for n in existing_names)
        if name_str.lower() in existing_lower:
            return u'A View/Sheet Set named "{0}" already exists.'.format(name_str)

    return ''


def add_members(current_members, new_members):
    """Return sorted unique list of element IDs after adding new_members."""
    current = set(id_int(m) for m in (current_members or []))
    new_set = set(id_int(m) for m in (new_members or []))
    return sorted(current | new_set)


def remove_members(current_members, remove_members_list):
    """Return sorted unique list of element IDs after removing remove_members_list."""
    current = set(id_int(m) for m in (current_members or []))
    to_remove = set(id_int(m) for m in (remove_members_list or []))
    return sorted(current - to_remove)


def filter_rows_by_set(rows, set_member_ids):
    """Filter rows matching any element ID in set_member_ids."""
    target_ids = set(id_int(m) for m in (set_member_ids or []))
    return [r for r in rows if id_int(r.get('id')) in target_ids]


# =============================================================================
# 2. REVIT ACTIONS
# =============================================================================

def list_sets(doc):
    """List all saved View/Sheet Sets in the document.

    Parameters
    ----------
    doc : Autodesk.Revit.DB.Document

    Returns
    -------
    list of dict
        [{'id': int, 'name': str, 'member_ids': list of int, 'views': list of int}, ...]
    """
    from Autodesk.Revit import DB
    sets = list(DB.FilteredElementCollector(doc).OfClass(DB.ViewSheetSet).ToElements())
    out = []
    for s in sets:
        member_ids = []
        try:
            member_ids = [id_int(v.Id) for v in s.Views]
        except Exception:
            pass
        out.append({
            'id': id_int(s.Id),
            'name': getattr(s, 'Name', '') or '',
            'member_ids': member_ids,
            'views': member_ids,
        })
    out.sort(key=lambda s: s['name'].lower())
    return out


def save_set(doc, name, view_ids, overwrite=False):
    """Save a View/Sheet Set via PrintManager.ViewSheetSetting.

    Snapshots the CURRENT print setting (InSession/current set + print range)
    first and restores it in a finally block.

    Parameters
    ----------
    doc : Autodesk.Revit.DB.Document
    name : str
    view_ids : iterable of int or ElementId
    overwrite : bool, optional (default False)

    Returns
    -------
    int
        ElementId integer of the saved ViewSheetSet.
    """
    from Autodesk.Revit import DB

    name_str = text_type(name or '').strip()
    err = validate_set_name(name_str, allow_empty=False)
    if err:
        raise ValueError(err)

    existing_sets = list(DB.FilteredElementCollector(doc).OfClass(DB.ViewSheetSet).ToElements())
    existing_by_name = dict((s.Name.strip().lower(), s) for s in existing_sets)
    matching_existing = existing_by_name.get(name_str.lower())

    if matching_existing is not None and not overwrite:
        raise ValueError(u'A View/Sheet Set named "{0}" already exists.'.format(name_str))

    print_mgr = getattr(doc, 'PrintManager', None)
    if print_mgr is None:
        raise RuntimeError('Document has no PrintManager')

    orig_range = None
    orig_set_name = None

    # 1. Snapshot CURRENT print setting
    try:
        orig_range = print_mgr.PrintRange
    except Exception:
        pass

    try:
        if orig_range == DB.PrintRange.Select:
            vss = print_mgr.ViewSheetSetting
            cur = vss.CurrentViewSheetSet
            if cur is not None and hasattr(cur, 'Name'):
                orig_set_name = cur.Name
    except Exception:
        pass

    saved_id = None
    try:
        tx = DB.Transaction(doc, 'Sheet Studio: Save View/Sheet Set')
        tx.Start()
        try:
            if matching_existing is not None and overwrite:
                doc.Delete(matching_existing.Id)

            print_mgr.PrintRange = DB.PrintRange.Select
            vss = print_mgr.ViewSheetSetting

            view_set = DB.ViewSet()
            for vid in view_ids:
                v = doc.GetElement(make_id(vid))
                if v is not None:
                    view_set.Insert(v)

            vss.CurrentViewSheetSet.Views = view_set
            vss.SaveAs(name_str)
            commit(tx)

            for s in DB.FilteredElementCollector(doc).OfClass(DB.ViewSheetSet):
                if s.Name == name_str:
                    saved_id = id_int(s.Id)
                    break
        except Exception:
            safe_rollback(tx)
            raise
    finally:
        # 2. RESTORE snapshot
        try:
            if orig_range is not None:
                print_mgr.PrintRange = DB.PrintRange.Select
                vss = print_mgr.ViewSheetSetting
                if orig_set_name:
                    for s in DB.FilteredElementCollector(doc).OfClass(DB.ViewSheetSet):
                        if s.Name == orig_set_name:
                            vss.CurrentViewSheetSet = s
                            break
                print_mgr.PrintRange = orig_range
        except Exception:
            pass

    return saved_id


def delete_set(doc, set_id):
    """Delete a ViewSheetSet by element ID.

    Parameters
    ----------
    doc : Autodesk.Revit.DB.Document
    set_id : int or ElementId

    Returns
    -------
    bool
        True if deleted successfully.
    """
    from Autodesk.Revit import DB
    tx = DB.Transaction(doc, 'Sheet Studio: Delete View/Sheet Set')
    try:
        tx.Start()
        target = doc.GetElement(make_id(set_id))
        if target is None or not isinstance(target, DB.ViewSheetSet):
            raise ValueError('View/Sheet Set no longer exists.')
        doc.Delete(target.Id)
        commit(tx)
        return True
    except Exception:
        safe_rollback(tx)
        raise
