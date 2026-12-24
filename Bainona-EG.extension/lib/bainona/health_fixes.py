# -*- coding: utf-8 -*-
"""Model Health -- one-click fixes (phase 2).

Safe fixes only: they do not change geometry, graphics or data people use.
    prepare(doc, id)  -> FixPlan   READ ONLY (safe inside a WPF window)
    run(doc, plan, items) -> int   ONE Transaction (one Ctrl+Z). Call it from
                                   script.py main(), never inside ShowDialog().

In workshared models an element owned by another user, or changed in central,
is never touched: it is listed in plan.skipped with the reason.

Never fixed automatically (report only): unplaced rooms, empty sheets, imported
CAD, overlaps / warnings, D4, materials, images, default view names.
"""

import os
import re

from Autodesk.Revit import DB
from System.Collections.Generic import List

from bainona import health_standards as hs
from bainona.ids import id_int, make_id
from bainona.transactions import CommitFailed, commit, safe_rollback

try:
    unicode
except NameError:
    unicode = str

# Checks that have a one-click fix.
FIXABLE = ('F3', 'D1', 'L3', 'L5', 'D2', 'D3', 'D5', 'L6', 'L7', 'V2', 'V4', 'G3', 'C2', 'C1')

# Checks whose fix window also edits a choice (D5: approved empty worksets), so it
# can be opened even when the check passes.
ALWAYS_EDIT = ('D5',)

# Non-destructive fixes (pins / workset moves) that "FIX SAFE ITEMS" runs together.
# L5 (links -> Overlay) is NOT in it on purpose: it changes what models linking
# this one see.
SAFE_SET = ('F3', 'D1', 'L3', 'D2', 'D3', 'L6', 'L7')


def _u(v):
    if v is None:
        return u''
    try:
        return unicode(v)
    except Exception:
        return u''


def can_fix(cid, doc=None):
    if cid == 'C1' and doc is not None and not hasattr(doc, 'GetUnusedElements'):
        return False                       # purge needs Document.GetUnusedElements (2024+)
    return cid in FIXABLE


class FixItem(object):
    """One row of the confirm window (attributes are WPF-bound)."""

    def __init__(self, eid=0, name=u'', detail=u'', target=None, sub=None):
        self.Id = eid                      # element id (0 for a summary row)
        self.Name = name
        self.Detail = detail
        self.Checked = True
        self.Target = target               # workset name for workset moves
        self.Sub = sub                     # "fix safe items": a whole sub-plan
        self.Approved = False              # D5: empty workset kept on purpose


class FixPlan(object):
    def __init__(self, cid, title, description, apply_func=None, deletes=False):
        self.id = cid
        self.title = title
        self.description = description
        self.extra = None
        self.deletes = deletes
        self.items = []
        self.skipped = []
        self.apply = apply_func            # (doc, items) -> number changed / deleted
        self.approvable = False            # D5: items can be approved instead of fixed

    @property
    def checkable(self):
        """Purge rows are a summary per category - nothing to tick there."""
        return any(i.Id != 0 or i.Sub is not None for i in self.items)

    def count(self, items=None):
        items = self.items if items is None else items
        if not self.checkable:
            total = 0
            for i in items:
                try:
                    total += int(i.Detail)
                except Exception:
                    pass
            return total
        return sum(len(i.Sub.items) if i.Sub is not None else 1 for i in items if i.Checked)


# =============================================================================
# HELPERS
# =============================================================================

def _col(doc):
    return DB.FilteredElementCollector(doc)


def _safe_name(e):
    if e is None:
        return u''
    try:
        return _u(e.Name)
    except Exception:
        try:
            return _u(DB.Element.Name.__get__(e))
        except Exception:
            return u''


def _ws_name(doc, e):
    try:
        ws = doc.GetWorksetTable().GetWorkset(e.WorksetId)
        return _u(ws.Name) if ws is not None else u''
    except Exception:
        return u''


def _editable(doc, e):
    """(True, None) or (False, why) -- owned by another user / changed in central."""
    if not doc.IsWorkshared:
        return True, None
    try:
        res = DB.WorksharingUtils.GetCheckoutStatus(doc, e.Id)
        status = res[0] if isinstance(res, tuple) else res
        if status == DB.CheckoutStatus.OwnedByOtherUser:
            owner = u'?'
            try:
                owner = _u(DB.WorksharingUtils.GetWorksharingTooltipInfo(doc, e.Id).Owner) or u'?'
            except Exception:
                pass
            return False, u'owned by ' + owner
        upd = DB.WorksharingUtils.GetModelUpdatesStatus(doc, e.Id)
        if upd in (DB.ModelUpdatesStatus.UpdatedInCentral, DB.ModelUpdatesStatus.DeletedInCentral):
            return False, u'changed in central - Reload Latest first'
    except Exception:
        pass
    return True, None


def _add_all(doc, plan, elements, detail=None, target=None):
    """Editable elements become items, the others go to plan.skipped."""
    for e in elements:
        ok, why = _editable(doc, e)
        if ok:
            plan.items.append(FixItem(id_int(e.Id), _safe_name(e),
                                      detail(e) if detail else u'',
                                      target(e) if target else None))
        else:
            plan.skipped.append(u'%s  (%s)' % (_safe_name(e), why))


def _el(doc, item):
    try:
        return doc.GetElement(make_id(item.Id))
    except Exception:
        return None


def _find_ws(doc, name):
    for w in DB.FilteredWorksetCollector(doc).OfKind(DB.WorksetKind.UserWorkset).ToWorksets():
        if hs.same(w.Name, name):
            return w
    return None


def _get_or_create_ws(doc, name):
    """The user workset with this name, or a new one; None when the name is not allowed."""
    ws = _find_ws(doc, name)
    if ws is not None:
        return ws
    if not DB.WorksetTable.IsWorksetNameUnique(doc, name):
        return None
    return DB.Workset.Create(doc, name)


def _move(e, ws):
    """Put the element on the workset; False = its workset can't be changed."""
    if e is None or ws is None:
        return False
    p = e.get_Parameter(DB.BuiltInParameter.ELEM_PARTITION_PARAM)
    if p is None or p.IsReadOnly:
        return False
    return bool(p.Set(id_int(ws.Id)))


_BAD_WS_CHARS = re.compile(r'[{}\[\]|;<>?`~\\:]')


def clean_ws_name(name):
    s = _BAD_WS_CHARS.sub(u'_', name or u'')
    return re.sub(r'\s+', u' ', s).strip()


def _pin(doc, items):
    n = 0
    for i in items:
        e = _el(doc, i)
        if e is None or e.Pinned:
            continue
        try:
            e.Pinned = True
            n += 1
        except Exception:
            pass
    return n


def _delete(doc, items):
    ids = []
    for i in items:
        try:
            eid = make_id(i.Id)
            if doc.GetElement(eid) is not None and DB.DocumentValidation.CanDeleteElement(doc, eid):
                ids.append(eid)
        except Exception:
            pass
    if not ids:
        return 0
    try:
        doc.Delete(List[DB.ElementId](ids))
        return len(ids)
    except Exception:
        n = 0                                  # one of them refused - go one by one
        for eid in ids:
            try:
                if doc.GetElement(eid) is not None:
                    doc.Delete(eid)
                    n += 1
            except Exception:
                pass
        return n


# =============================================================================
# PREPARE (read only)
# =============================================================================

def prepare(doc, cid, approved_ws=None):
    func = {
        'F3': _plan_pin_base_points, 'D1': _plan_pin_datums, 'L3': _plan_pin_links,
        'L5': _plan_overlay, 'D2': _plan_move_datums, 'D3': _plan_move_scope_boxes,
        'L6': _plan_move_links, 'L7': _plan_move_cad_links, 'V2': _plan_unused_templates, 'V4': _plan_unused_filters,
        'G3': _plan_unused_groups, 'C2': _plan_import_patterns, 'C1': _plan_purge,
        'SAFE': _plan_safe_all,
    }.get(cid)
    if cid == 'D5':
        return _plan_empty_worksets(doc, approved_ws or [])
    return func(doc) if func else None


def _plan_pin_base_points(doc):
    p = FixPlan('F3', 'Pin the Project Base Point and the Survey Point',
                'Pins the points so they can\'t be moved by mistake. Nothing moves.', _pin)
    pts = [b for b in (DB.BasePoint.GetProjectBasePoint(doc), DB.BasePoint.GetSurveyPoint(doc))
           if b is not None and not b.Pinned]
    _add_all(doc, p, pts, lambda e: u'Survey Point' if e.IsShared else u'Project Base Point')
    for i in p.items:
        i.Name = i.Detail
    return p


def _plan_pin_datums(doc):
    p = FixPlan('D1', 'Pin all levels and grids',
                'Pins the levels and grids so they can\'t be moved by mistake. Nothing moves.', _pin)
    els = [e for e in list(_col(doc).OfClass(DB.Level)) + list(_col(doc).OfClass(DB.Grid)) if not e.Pinned]
    _add_all(doc, p, els, lambda e: u'Level' if isinstance(e, DB.Level) else u'Grid')
    return p


def _plan_pin_links(doc):
    p = FixPlan('L3', 'Pin all Revit links',
                'Pins the Revit link instances so they can\'t be moved by mistake. Nothing moves.', _pin)
    _add_all(doc, p, [e for e in _col(doc).OfClass(DB.RevitLinkInstance) if not e.Pinned], lambda e: u'Revit link')
    return p


def _plan_overlay(doc):
    def apply(d, items):
        n = 0
        for i in items:
            t = _el(d, i)
            if isinstance(t, DB.RevitLinkType) and t.AttachmentType == DB.AttachmentType.Attachment:
                try:
                    t.AttachmentType = DB.AttachmentType.Overlay
                    n += 1
                except Exception:
                    pass
        return n

    p = FixPlan('L5', 'Set Revit links to Overlay',
                'Changes Reference Type from Attachment to Overlay. This model looks the same; only models '
                'that link this one stop seeing these links nested.', apply)
    types = []
    for t in _col(doc).OfClass(DB.RevitLinkType):
        try:
            if not t.IsNestedLink and t.AttachmentType == DB.AttachmentType.Attachment:
                types.append(t)
        except Exception:
            pass
    _add_all(doc, p, types, lambda e: u'Attachment -> Overlay')
    return p


def _plan_move_to_workset(doc, cid, title, target, elements):
    def apply(d, items):
        w = _get_or_create_ws(d, target)
        if w is None:
            return 0
        n = 0
        for i in items:
            try:
                if _move(_el(d, i), w):
                    n += 1
            except Exception:
                pass
        return n

    exists = doc.IsWorkshared and _find_ws(doc, target) is not None
    p = FixPlan(cid, title,
                u"Moves them to the workset '%s'. Only the workset changes - nothing moves and nothing "
                u"looks different." % target, apply)
    if not doc.IsWorkshared:
        return p
    if not exists:
        p.extra = 'The workset does not exist yet - it will be created.'
    _add_all(doc, p, [e for e in elements if not hs.same(_ws_name(doc, e), target)],
             lambda e: _ws_name(doc, e) + u'  ->  ' + target)
    return p


def _plan_move_datums(doc):
    std = hs.current()
    els = list(_col(doc).OfClass(DB.Level)) + list(_col(doc).OfClass(DB.Grid))
    return _plan_move_to_workset(doc, 'D2', 'Move levels and grids to the datum workset', std.datum_workset, els)


def _plan_move_scope_boxes(doc):
    std = hs.current()
    els = list(_col(doc).OfCategory(DB.BuiltInCategory.OST_VolumeOfInterest).WhereElementIsNotElementType())
    return _plan_move_to_workset(doc, 'D3', 'Move scope boxes to the scope-box workset', std.scope_box_workset, els)


def _plan_move_links(doc):
    """Each Revit link not on a link workset goes to '<prefix><link name>' (instance + type), created when missing."""
    std = hs.current()
    prefix = std.link_prefixes[0] if std.link_prefixes else u'X-'

    def apply(d, items):
        n = 0
        for i in items:
            e = _el(d, i)
            if e is None or not i.Target:
                continue
            w = _get_or_create_ws(d, i.Target)
            if w is None:
                continue
            try:
                if _move(e, w):
                    n += 1
                t = d.GetElement(e.GetTypeId())
                if t is not None:
                    try:
                        _move(t, w)
                    except Exception:
                        pass
            except Exception:
                pass
        return n

    p = FixPlan('L6', 'Move Revit links to their own link worksets',
                u"Each Revit link (instance and type) goes to the workset '%s<link name>' (created when missing). "
                u"Only the workset changes - nothing moves." % prefix, apply)
    if not doc.IsWorkshared:
        return p
    links = list(_col(doc).OfClass(DB.RevitLinkInstance))
    links = [e for e in links if not std.is_link_workset(_ws_name(doc, e))]

    def target(e):
        base = os.path.splitext(_safe_name(doc.GetElement(e.GetTypeId())))[0]
        return clean_ws_name(prefix + base)

    _add_all(doc, p, links, lambda e: _ws_name(doc, e) + u'  ->  ' + target(e), target)
    return p


def _plan_move_cad_links(doc):
    """CAD links (not Current View Only) go to the CAD-link workset (instance + type), created when missing."""
    std = hs.current()
    target = std.cad_link_workset

    def apply(d, items):
        w = _get_or_create_ws(d, target)
        if w is None:
            return 0
        n = 0
        for i in items:
            e = _el(d, i)
            if e is None:
                continue
            try:
                if _move(e, w):
                    n += 1
                t = d.GetElement(e.GetTypeId())
                if t is not None:
                    try:
                        _move(t, w)
                    except Exception:
                        pass
            except Exception:
                pass
        return n

    p = FixPlan('L7', 'Move CAD links to the CAD-link workset',
                u"Moves the CAD links (instance and type) to the workset '%s'. Only the workset changes - "
                u"nothing moves. Current View Only links are not touched: they follow their view." % target, apply)
    if not doc.IsWorkshared:
        return p
    if _find_ws(doc, target) is None:
        p.extra = 'The workset does not exist yet - it will be created.'
    links = [i for i in _col(doc).OfClass(DB.ImportInstance) if i.IsLinked and not i.ViewSpecific]
    links = [e for e in links if not hs.same(_ws_name(doc, e), target)]
    _add_all(doc, p, links, lambda e: _ws_name(doc, e) + u'  ->  ' + target)
    return p


def _ws_count(doc, wid):
    """Every element on the workset (types and view items too), not only instances."""
    try:
        return _col(doc).WherePasses(DB.ElementWorksetFilter(wid, False)).GetElementCount()
    except Exception:
        return -1


def _plan_empty_worksets(doc, approved):
    """D5: list the empty user worksets; DELETE removes the ticked ones, APPROVE keeps them on purpose.

    Nothing on a workset is ever deleted with it: anything Revit still keeps there
    (a type, a view item) is moved to another workset first (DeleteWorksetOption.MoveElementsToWorkset)."""
    can_delete = hasattr(DB, 'DeleteWorksetSettings') and hasattr(DB.WorksetTable, 'DeleteWorkset')

    def apply(d, items):
        if not can_delete:
            return 0
        gone = set(i.Id for i in items)
        keep = None
        try:
            act = d.GetWorksetTable().GetActiveWorksetId()
            if id_int(act) not in gone:
                keep = act
        except Exception:
            pass
        if keep is None:
            for w in DB.FilteredWorksetCollector(d).OfKind(DB.WorksetKind.UserWorkset).ToWorksets():
                if id_int(w.Id) not in gone:
                    keep = w.Id
                    break
        if keep is None:
            return 0
        settings = DB.DeleteWorksetSettings(DB.DeleteWorksetOption.MoveElementsToWorkset, keep)
        n = 0
        for i in items:
            wid = DB.WorksetId(int(i.Id))
            try:
                if DB.WorksetTable.CanDeleteWorkset(d, wid, settings):
                    DB.WorksetTable.DeleteWorkset(d, wid, settings)
                    n += 1
            except Exception:
                pass
        return n

    p = FixPlan('D5', 'Empty user worksets',
                u'DELETE removes the ticked worksets. APPROVE keeps the ticked ones on purpose: this model stops '
                u'counting them (saved on this PC for this model; UNAPPROVE undoes it). Approved worksets start '
                u'unticked.', apply, deletes=True)
    p.approvable = True
    if not doc.IsWorkshared:
        return p
    if not can_delete:
        p.extra = 'This Revit version can not delete worksets from the API (Revit 2022 or newer) - APPROVE still works.'
    try:
        active = id_int(doc.GetWorksetTable().GetActiveWorksetId())
    except Exception:
        active = None
    for w in DB.FilteredWorksetCollector(doc).OfKind(DB.WorksetKind.UserWorkset).ToWorksets():
        try:
            inst = _col(doc).WherePasses(DB.ElementWorksetFilter(w.Id, False)).WhereElementIsNotElementType().GetElementCount()
        except Exception:
            continue
        if inst:
            continue
        name = _u(w.Name)
        is_ok = any(hs.same(name, a) for a in approved)
        other = _ws_count(doc, w.Id)
        detail = u'Approved - kept empty' if is_ok else u'Empty'
        if other > 0:
            detail += u'  (%d type / view item(s) will move to another workset)' % other
        if id_int(w.Id) == active:
            detail += u'  - active workset: make another one active to delete it'
        if not w.IsEditable and w.Owner:
            p.skipped.append(u'%s  (owned by %s)' % (name, _u(w.Owner)))
            continue
        item = FixItem(id_int(w.Id), name, detail)
        item.Approved = is_ok
        item.Checked = not is_ok
        p.items.append(item)
    return p


def _plan_unused_templates(doc):
    p = FixPlan('V2', 'Delete unused view templates',
                'Deletes view templates that no view uses and that are not the default template of a view '
                'type. Untick the ones you want to keep (office standards).', _delete, deletes=True)
    views = list(_col(doc).OfClass(DB.View))
    used = set(id_int(v.ViewTemplateId) for v in views if not v.IsTemplate)
    for vft in _col(doc).OfClass(DB.ViewFamilyType):
        try:
            used.add(id_int(vft.DefaultTemplateId))
        except Exception:
            pass
    _add_all(doc, p, [v for v in views if v.IsTemplate and id_int(v.Id) not in used], lambda e: _u(e.ViewType))
    return p


def _plan_unused_filters(doc):
    p = FixPlan('V4', 'Delete unused view filters',
                'Deletes filters that no view and no view template uses. Untick the ones you want to keep.',
                _delete, deletes=True)
    used = set()
    for v in _col(doc).OfClass(DB.View):
        try:
            if not v.AreGraphicsOverridesAllowed():
                continue
            for f in v.GetFilters():
                used.add(id_int(f))
        except Exception:
            pass
    filters = list(_col(doc).OfClass(DB.ParameterFilterElement)) + list(_col(doc).OfClass(DB.SelectionFilterElement))
    _add_all(doc, p, [f for f in filters if id_int(f.Id) not in used],
             lambda e: u'Selection' if isinstance(e, DB.SelectionFilterElement) else u'Rule')
    return p


def _plan_unused_groups(doc):
    p = FixPlan('G3', 'Delete unused group types',
                'Deletes group types that have no placed group (model and detail). Untick the ones you want to keep.',
                _delete, deletes=True)
    unused = []
    for g in _col(doc).OfClass(DB.GroupType):
        try:
            if g.Groups.IsEmpty:
                unused.append(g)
        except Exception:
            pass
    _add_all(doc, p, unused, lambda e: _u(e.Category.Name) if e.Category is not None else u'')
    return p


def _plan_import_patterns(doc):
    p = FixPlan('C2', 'Delete unused IMPORT line patterns',
                'Deletes IMPORT-* line patterns that no object style / line style uses (patterns in use are '
                'kept, so no line changes its look).', _delete, deletes=True)
    used = set()
    for gs in _col(doc).OfClass(DB.GraphicsStyle):
        try:
            c = gs.GraphicsStyleCategory
            if c is None:
                continue
            used.add(id_int(c.GetLinePatternId(DB.GraphicsStyleType.Projection)))
            used.add(id_int(c.GetLinePatternId(DB.GraphicsStyleType.Cut)))
        except Exception:
            pass
    imports = [e for e in _col(doc).OfClass(DB.LinePatternElement) if _safe_name(e).upper().startswith(u'IMPORT-')]
    _add_all(doc, p, [e for e in imports if id_int(e.Id) not in used], lambda e: u'Line pattern')
    in_use = len([e for e in imports if id_int(e.Id) in used])
    if in_use > 0:
        p.extra = u'%d IMPORT-* pattern(s) are in use and are kept.' % in_use
    return p


def _plan_purge(doc):
    p = FixPlan('C1', 'Purge unused (up to 5 passes)',
                'Same as Manage > Purge Unused, repeated until nothing is left (max 5 passes). Only elements '
                'Revit itself reports as unused are deleted.')
    if not hasattr(doc, 'GetUnusedElements'):
        p.skipped.append(u'Needs Revit 2024 or newer')
        p.apply = lambda d, items: 0
        return p
    from System.Collections.Generic import HashSet
    by_cat = {}
    order = []
    for eid in doc.GetUnusedElements(HashSet[DB.ElementId]()):
        e = doc.GetElement(eid)
        if e is None:
            continue
        k = _u(e.Category.Name) if e.Category is not None else _u(type(e).__name__)
        if k not in by_cat:
            by_cat[k] = 0
            order.append(k)
        by_cat[k] += 1
    for k in sorted(order, key=lambda x: -by_cat[x]):
        p.items.append(FixItem(0, k, u'%d' % by_cat[k]))

    def apply(d, items):
        total = 0
        for _ in range(5):
            now = [FixItem(id_int(i)) for i in d.GetUnusedElements(HashSet[DB.ElementId]())
                   if DB.DocumentValidation.CanDeleteElement(d, i)]
            if not now:
                break
            n = _delete(d, now)
            total += n
            if n == 0:
                break
            d.Regenerate()
        return total

    p.apply = apply
    return p


def _plan_safe_all(doc):
    """All non-destructive fixes together (pins and workset moves)."""
    def apply(d, items):
        return sum(i.Sub.apply(d, i.Sub.items) for i in items if i.Sub is not None)

    p = FixPlan('SAFE', 'Fix all safe items',
                'Pins and workset moves together. Nothing is deleted, nothing moves, nothing looks different. '
                'Untick what you want to skip.', apply)
    for cid in SAFE_SET:
        sub = prepare(doc, cid)
        if sub is None:
            continue
        p.skipped.extend(sub.skipped)
        if not sub.items:
            continue
        p.items.append(FixItem(0, sub.title, u'%d' % len(sub.items), sub=sub))
    return p


# =============================================================================
# RUN (one transaction)
# =============================================================================

class _RecordFailures(DB.IFailuresPreprocessor):
    """Records what Revit reports and lets Revit handle it normally. It does NOT
    delete warnings or resolve errors (Bainona rule, see LESSONS_LEARNED)."""

    def __init__(self):
        self.messages = []

    def PreprocessFailures(self, fa):  # noqa: N802
        try:
            for msg in list(fa.GetFailureMessages()):
                try:
                    self.messages.append(u'[%s] %s' % (_u(msg.GetSeverity()), _u(msg.GetDescriptionText())))
                except Exception:
                    pass
        except Exception:
            pass
        return DB.FailureProcessingResult.Continue


# Deleting fixes whose list is built before APPLY. The window is modeless, so the model can
# change between the list and the run: check every item again inside the transaction.
# (C1 purge already asks Revit for the unused elements when it runs.)
_RECHECK = ('V2', 'V4', 'G3', 'C2', 'D5')


def _still_eligible(doc, plan, items, messages):
    if plan.id not in _RECHECK:
        return items
    fresh = prepare(doc, plan.id, [])
    ok = set(i.Id for i in (fresh.items if fresh is not None else []))
    kept = [i for i in items if i.Id in ok]
    dropped = len(items) - len(kept)
    if dropped:
        messages.append(u'%d item(s) were skipped: the model changed after the list was made '
                        u'(now in use, or no longer empty). Scan again to see them.' % dropped)
    return kept


def run(doc, plan, items):
    """Runs the plan on the chosen items in ONE transaction.
    Returns (count, revit_messages). Raises on failure (nothing is changed then)."""
    t = DB.Transaction(doc, u'Model Health - %s -- Bainona-EG' % plan.title)
    rec = _RecordFailures()
    opts = t.GetFailureHandlingOptions()
    opts.SetFailuresPreprocessor(rec)
    t.SetFailureHandlingOptions(opts)
    try:
        t.Start()
        items = _still_eligible(doc, plan, items, rec.messages)
        n = plan.apply(doc, items) if items else 0
        if not n:
            safe_rollback(t)
            return 0, rec.messages
        commit(t)
        return n, rec.messages
    except CommitFailed as ex:
        if ex.status != DB.TransactionStatus.Pending:   # Pending: no more API calls on it
            safe_rollback(t)
        raise
    except Exception:
        safe_rollback(t)
        raise
