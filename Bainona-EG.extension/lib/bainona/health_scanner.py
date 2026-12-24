# -*- coding: utf-8 -*-
"""Model Health -- the scan. READ-ONLY: no Transaction is ever started here.

The scan runs in 9 steps (one per area; Cleanup is split: C2-C6, then the slow
C1 purge) so the window can show progress and the user can cancel between
steps. Every step is wrapped: a step that throws makes its checks N/A with the
error text as the note -- the scan always finishes.

Usage:
    scanner = HealthScanner(doc, excluded_ids, tool_version)
    for i in range(len(scanner.steps)):
        scanner.run_step(i)
    result = scanner.finish(cancelled=False)      # plain dict, see health_store
"""

import datetime
import math
import os
import re
import time
import traceback

from Autodesk.Revit import DB

from bainona import health_defs as hd
from bainona import health_standards as hs
from bainona.ids import id_int

try:
    unicode
except NameError:
    unicode = str


# =============================================================================
# SMALL HELPERS
# =============================================================================

def _u(v):
    if v is None:
        return u''
    try:
        return unicode(v)
    except Exception:
        try:
            return u'%s' % v
        except Exception:
            return u''


def n1(v):
    """C# '0.#': one decimal, no trailing .0."""
    s = '%.1f' % float(v)
    if s.endswith('.0'):
        s = s[:-2]
    if s == '-0':
        s = '0'
    return s


def pct_text(part, total):
    if total <= 0:
        return u'0%'
    return n1(part * 100.0 / total) + u'%'


def yes(b):
    return u'Yes' if b else u'No'


def safe_name(e):
    if e is None:
        return u''
    try:
        return _u(e.Name)
    except Exception:
        pass
    try:
        return _u(DB.Element.Name.__get__(e))
    except Exception:
        return u''


def cat_is(e, bic):
    try:
        c = e.Category
        return c is not None and id_int(c.Id) == int(bic)
    except Exception:
        return False


def model_key(doc):
    """History folder name: central file name when workshared, else the title."""
    try:
        if doc.IsWorkshared:
            mp = doc.GetWorksharingCentralModelPath()
            if mp is not None:
                p = DB.ModelPathUtils.ConvertModelPathToUserVisiblePath(mp)
                if p and p.strip():
                    base = os.path.splitext(p.replace('\\', '/').split('/')[-1])[0]
                    if base.strip():
                        return base
    except Exception:
        pass
    return _u(doc.Title) or u'Model'


def to_meters(feet):
    try:
        return DB.UnitUtils.ConvertFromInternalUnits(feet, DB.UnitTypeId.Meters)
    except Exception:
        return feet * 0.3048


_INVALID = -1


class _Section(object):
    """A detail table that goes to the report (max MAX_DETAIL_ROWS rows kept)."""

    def __init__(self, area, title, headers):
        self.data = {'area': area, 'title': title, 'headers': list(headers), 'rows': [], 'total_rows': 0}

    def add(self, *cells):
        self.data['total_rows'] += 1
        if len(self.data['rows']) >= hs.MAX_DETAIL_ROWS:
            return
        self.data['rows'].append([_u(c) for c in cells])


# =============================================================================
# SCANNER
# =============================================================================

class HealthScanner(object):

    def __init__(self, doc, excluded=None, tool_version=u'', approved_ws=None):
        self.doc = doc
        self.excluded = set(excluded or [])
        self.approved_ws = list(approved_ws or [])     # empty worksets kept on purpose (D5)
        self.std = hs.load()                     # pick up a changed shared standards file
        self._got = {}
        self._area_errors = {}
        self._file_section = None
        self._started = None
        self._sections = []
        self.steps = [
            ('File and coordinates', hd.A_FILE, ('F1', 'F2', 'F3'), self._step_file),
            ('Warnings', hd.A_WARN, ('W1', 'W2', 'W3', 'W4'), self._step_warnings),
            ('Rooms and areas', hd.A_ROOMS, ('R1', 'R2', 'R3'), self._step_rooms),
            ('Links and CAD', hd.A_LINKS, ('L1', 'L2', 'L3', 'L4', 'L5', 'L6', 'L7'), self._step_links),
            ('Worksets, levels and grids', hd.A_WS, ('D1', 'D2', 'D3', 'D4', 'D5'), self._step_worksets),
            ('Views, templates and filters', hd.A_VIEWS, ('V1', 'V2', 'V3', 'V4'), self._step_views),
            ('Families, groups and doors', hd.A_FAM, ('G1', 'G2', 'G3', 'G4', 'G5', 'G6'), self._step_families),
            ('Line patterns, styles, materials', hd.A_CLEAN, ('C2', 'C3', 'C4', 'C5', 'C6'), self._step_cleanup),
            ('Purgeable elements', hd.A_CLEAN, ('C1',), self._step_purge),
        ]
        try:
            app = doc.Application
            revit = u'%s (%s)' % (_u(app.VersionName), _u(app.VersionBuild))
        except Exception:
            revit = u''
        self.result = {
            'model_name': model_key(doc),
            'model_path': _u(doc.PathName),
            'revit_version': revit,
            'tool_version': tool_version,
            'scan_date': datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
            'duration_sec': 0,
            'workshared': bool(doc.IsWorkshared),
            'score': 0,
            'checks': [],
            'sections': [],
            'cancelled': False,
            'excluded_ids': [cid for cid in hd.CHECK_IDS if cid in self.excluded],
            'standards': self.std.signature(),
            'standards_file': _u(hs.loaded_from()),
        }
        self.errors = []                         # (area, traceback) for the output panel

    # ------------------------------------------------------------------ run
    def step_skipped(self, i):
        ids = self.steps[i][2]
        return all(cid in self.excluded for cid in ids)

    def run_step(self, i):
        if self._started is None:
            self._started = time.time()
        label, area, ids, func = self.steps[i]
        if self.step_skipped(i):
            return
        try:
            func()
        except Exception as ex:
            self._area_errors[area] = _u(ex)
            self.errors.append((area, traceback.format_exc()))

    def finish(self, cancelled=False):
        r = self.result
        r['cancelled'] = bool(cancelled)
        r['duration_sec'] = round(time.time() - self._started, 1) if self._started else 0
        checks = []
        for d in hd.CHECKS:
            if d.id in self.excluded:
                c = self._blank(d.id, hd.EXCLUDED, 'Excluded in scan settings')
            elif d.id in self._got:
                c = self._got[d.id]
            else:
                err = self._area_errors.get(d.area)
                if err:
                    note = 'Could not be read: ' + err
                elif cancelled:
                    note = 'Not checked (scan cancelled)'
                else:
                    note = 'Not checked'
                c = self._blank(d.id, hd.NA, note)
            c['area'] = d.area
            c['name'] = d.name
            c['pass_text'] = self.std.pass_text(d.id)
            c['warn_text'] = self.std.warn_text(d.id)
            c['weight'] = self.std.weight(d.id)
            checks.append(c)
        r['checks'] = checks
        r['sections'] = [s.data for s in self._sections]
        r['score'] = max(0, hd.score(checks))
        return r

    # ------------------------------------------------------------------ results
    @staticmethod
    def _blank(cid, status, note):
        return {'id': cid, 'value': u'-', 'number': 0, 'status': status, 'note': note,
                'element_count': 0, 'elements': []}

    def _rate(self, cid, v):
        return self.std.rate(cid, v)

    def _set(self, cid, number, value, status, ids=None, note=None):
        c = {'id': cid, 'number': float(number), 'value': _u(value), 'status': status,
             'note': _u(note), 'element_count': 0, 'elements': []}
        if ids is not None:
            seen = set()
            unique = []
            for eid in ids:
                if eid is None:
                    continue
                v = id_int(eid)
                if v is None or v == _INVALID or v in seen:
                    continue
                seen.add(v)
                unique.append(eid)
            c['element_count'] = len(unique)
            c['elements'] = [self._ref(eid) for eid in unique[:hs.MAX_ELEMENTS_PER_CHECK]]
        self._got[cid] = c

    def _not_available(self, cid, note):
        self._got[cid] = self._blank(cid, hd.NA, note)

    def _ref(self, eid):
        ref = [id_int(eid), u'', u'']
        try:
            e = self.doc.GetElement(eid)
            if e is None:
                return ref
            cat = e.Category
            ref[1] = _u(cat.Name) if cat is not None else _u(type(e).__name__)
            ref[2] = self._describe(e)
        except Exception:
            pass
        return ref

    @staticmethod
    def _describe(e):
        try:
            if isinstance(e, DB.FamilyInstance):
                sym = e.Symbol
                if sym is not None:
                    return _u(sym.FamilyName) + u' : ' + safe_name(sym)
            if isinstance(e, DB.SpatialElement):
                num = u''
                try:
                    p = e.get_Parameter(DB.BuiltInParameter.ROOM_NUMBER)
                    num = _u(p.AsString()) if p is not None else u''
                except Exception:
                    pass
                return (num + u' ' + safe_name(e)).strip()
            return safe_name(e)
        except Exception:
            return u''

    def _section(self, area, title, *headers):
        s = _Section(area, title, headers)
        self._sections.append(s)
        return s

    def _col(self):
        return DB.FilteredElementCollector(self.doc)

    def _ws_name(self, e):
        try:
            if not self.doc.IsWorkshared or e is None:
                return u''
            ws = self.doc.GetWorksetTable().GetWorkset(e.WorksetId)
            return _u(ws.Name) if ws is not None else u''
        except Exception:
            return u''

    # ================================================================== 1. File & coordinates
    def _step_file(self):
        doc = self.doc
        sec = self._file_section = self._section(hd.A_FILE, 'Model information', 'Item', 'Value')
        path = _u(doc.PathName)
        ws = doc.IsWorkshared
        central = None
        if ws:
            try:
                mp = doc.GetWorksharingCentralModelPath()
                if mp is not None:
                    central = _u(DB.ModelPathUtils.ConvertModelPathToUserVisiblePath(mp))
            except Exception:
                central = None
        sec.add('Title', doc.Title)
        sec.add('File', path if path else '(not saved)')
        sec.add('Workshared', yes(ws))
        if ws:
            sec.add('Central model', central or '-')
        sec.add('Revit', self.result['revit_version'])

        # F1 - size
        size_file, size_note = None, None
        if ws and central and os.path.isfile(central):
            size_file, size_note = central, 'central file'
        elif path and os.path.isfile(path):
            size_file, size_note = path, ('local copy (central not reachable)' if ws else '')
        if size_file is not None:
            mb = os.path.getsize(size_file) / 1024.0 / 1024.0
            txt = n1(round(mb, 1)) + u' MB'
            self._set('F1', mb, txt, self._rate('F1', mb), None, size_note)
            sec.add('File size', txt)
        else:
            self._not_available('F1', 'Model is not saved yet' if not path
                                else "File size can't be read (cloud / server model)")

        # F2 - starting view
        sv = None
        try:
            svs = DB.StartingViewSettings.GetStartingViewSettings(doc)
            vid = svs.ViewId if svs is not None else None
            if vid is not None and id_int(vid) != _INVALID:
                sv = doc.GetElement(vid)
        except Exception:
            sv = None
        sv_ok = sv is not None and (isinstance(sv, DB.ViewSheet) or sv.ViewType == DB.ViewType.DraftingView)
        sv_text = u'Last view opened' if sv is None else _u(sv.ViewType) + u': ' + safe_name(sv)
        self._set('F2', 1 if sv_ok else 0, sv_text, hd.PASS if sv_ok else hd.FAIL,
                  [sv.Id] if sv is not None else None)
        sec.add('Starting view', sv_text)

        # F3 - base points pinned
        pbp = DB.BasePoint.GetProjectBasePoint(doc)
        sp = DB.BasePoint.GetSurveyPoint(doc)
        unpinned = []
        if pbp is not None and not pbp.Pinned:
            unpinned.append(pbp.Id)
        if sp is not None and not sp.Pinned:
            unpinned.append(sp.Id)
        pin_text = u'PBP %s, SP %s' % (
            u'pinned' if (pbp is not None and pbp.Pinned) else u'NOT pinned',
            u'pinned' if (sp is not None and sp.Pinned) else u'NOT pinned')
        self._set('F3', 1 if not unpinned else 0, pin_text, hd.PASS if not unpinned else hd.FAIL, unpinned)

        for label, bp in (('Project Base Point', pbp), ('Survey Point', sp)):
            if bp is None:
                continue
            try:
                s = bp.SharedPosition
                sec.add(label + ' (shared, m)', u'N/S %.3f  E/W %.3f  Elev %.3f' % (
                    to_meters(s.Y), to_meters(s.X), to_meters(s.Z)))
            except Exception:
                pass
            sec.add(label + ' pinned', yes(bp.Pinned))
        try:
            loc = doc.ActiveProjectLocation
            pos = loc.GetProjectPosition(DB.XYZ.Zero)
            sec.add('Angle to True North', hs.num(pos.Angle * 180.0 / math.pi) + u' deg')
            sec.add('Active location', safe_name(loc))
        except Exception:
            pass

    # ================================================================== 2. Warnings
    G_OVERLAP = 'Overlaps'
    G_ROOM = 'Room / area boundaries'
    G_DUP = 'Duplicate values'
    G_OTHER = 'Other'
    _ROOM_WORDS = re.compile(r'\b(rooms?|areas?|spaces?|redundant|separation|enclosed)\b', re.IGNORECASE)

    @classmethod
    def classify(cls, desc):
        """Order matters: overlaps first, then room / area boundaries, then duplicates."""
        d = (desc or u'').lower()
        overlap = 'overlap' in d
        lines = 'line' in d
        if 'joined but do not intersect' in d or 'identical instances' in d or (overlap and not lines):
            return cls.G_OVERLAP
        if cls._ROOM_WORDS.search(d) or (overlap and lines) or ('duplicate' in d and "'number'" in d):
            return cls.G_ROOM
        if 'mark' in d or 'duplicate' in d:
            return cls.G_DUP
        return cls.G_OTHER

    def _step_warnings(self):
        warns = list(self.doc.GetWarnings())
        groups = (self.G_OVERLAP, self.G_ROOM, self.G_DUP, self.G_OTHER)
        by_group = dict((g, []) for g in groups)
        group_count = dict((g, 0) for g in groups)
        by_desc = {}
        desc_order = []
        all_ids = []
        for w in warns:
            desc = u''
            try:
                desc = _u(w.GetDescriptionText()).strip()
            except Exception:
                pass
            g = self.classify(desc)
            ids = []
            try:
                ids.extend(list(w.GetFailingElements()))
            except Exception:
                pass
            try:
                ids.extend(list(w.GetAdditionalElements()))
            except Exception:
                pass
            group_count[g] += 1
            by_group[g].extend(ids)
            all_ids.extend(ids)
            entry = by_desc.get(desc)
            if entry is None:
                entry = [g, 0, []]
                by_desc[desc] = entry
                desc_order.append(desc)
            entry[1] += 1
            entry[2].extend(ids)

        total = len(warns)
        self._set('W1', total, u'%d' % total, self._rate('W1', total), all_ids)
        for cid, g in (('W2', self.G_ROOM), ('W3', self.G_DUP), ('W4', self.G_OVERLAP)):
            n = group_count[g]
            self._set(cid, n, u'%d' % n, self._rate(cid, n), by_group[g])

        s = self._section(hd.A_WARN, 'Warnings by group', 'Group', 'Count', 'Share')
        for g in groups:
            s.add(g, group_count[g], pct_text(group_count[g], total))
        s.add('TOTAL', total, '100%' if total > 0 else '0%')

        s = self._section(hd.A_WARN, 'Warnings by type', 'Group', 'Warning', 'Count', 'Elements')
        ordered = sorted(desc_order, key=lambda k: -by_desc[k][1])     # stable: ties keep their order
        for desc in ordered:
            g, n, ids = by_desc[desc]
            s.add(g, desc, n, len(set(id_int(x) for x in ids)))

    # ================================================================== 3. Rooms & areas
    def _step_rooms(self):
        sec = self._section(hd.A_ROOMS, 'Rooms and areas with problems', 'Kind', 'Number', 'Name', 'Level', 'Problem')
        rooms_np, areas_np, not_enclosed = [], [], []
        counts = {'Room': 0, 'Area': 0}
        for kind, bic in (('Room', DB.BuiltInCategory.OST_Rooms), ('Area', DB.BuiltInCategory.OST_Areas)):
            for se in self._col().OfCategory(bic).WhereElementIsNotElementType():
                if not isinstance(se, DB.SpatialElement):
                    continue
                counts[kind] += 1
                problem = None
                if se.Location is None:
                    problem = 'Not placed'
                    (rooms_np if kind == 'Room' else areas_np).append(se.Id)
                elif se.Area <= 1e-9:
                    problem = 'Not enclosed / redundant'
                    not_enclosed.append(se.Id)
                if problem is None:
                    continue
                level = u''
                try:
                    level = safe_name(se.Level) if se.Level is not None else u''
                except Exception:
                    pass
                number = u''
                try:
                    p = se.get_Parameter(DB.BuiltInParameter.ROOM_NUMBER)
                    number = _u(p.AsString()) if p is not None else u''
                except Exception:
                    pass
                sec.add(kind, number, safe_name(se), level, problem)

        self._set('R1', len(rooms_np), u'%d of %d' % (len(rooms_np), counts['Room']), self._rate('R1', len(rooms_np)), rooms_np)
        self._set('R2', len(not_enclosed), u'%d' % len(not_enclosed), self._rate('R2', len(not_enclosed)), not_enclosed)
        self._set('R3', len(areas_np), u'%d of %d' % (len(areas_np), counts['Area']), self._rate('R3', len(areas_np)), areas_np)
        if self._file_section is not None:
            self._file_section.add('Rooms / Areas', u'%d / %d' % (counts['Room'], counts['Area']))

    # ================================================================== 4. Links & CAD
    def _cad_name(self, inst):
        try:
            t = self.doc.GetElement(inst.GetTypeId())
            if t is not None:
                return safe_name(t)
        except Exception:
            pass
        try:
            return _u(inst.Category.Name)
        except Exception:
            return u'CAD'

    def _cad_status(self, inst):
        try:
            t = self.doc.GetElement(inst.GetTypeId())
            if isinstance(t, DB.CADLinkType) and t.IsExternalFileReference():
                return _u(t.GetExternalFileReference().GetLinkedFileStatus())
        except Exception:
            pass
        return u'Linked'

    @staticmethod
    def _is_nested(t):
        try:
            return bool(t.IsNestedLink)
        except Exception:
            return False

    def _step_links(self):
        doc = self.doc
        sec = self._section(hd.A_LINKS, 'Revit and CAD links', 'Name', 'Kind', 'Pinned', 'Reference', 'Status',
                            'Workset', 'Current view only')
        ws = doc.IsWorkshared

        # ---- CAD
        imports = list(self._col().OfClass(DB.ImportInstance))
        imported = [i for i in imports if not i.IsLinked]
        cad_links = [i for i in imports if i.IsLinked]
        cad_not_view = [i for i in cad_links if not i.ViewSpecific]
        self._set('L1', len(imported), u'%d' % len(imported), hd.PASS if not imported else hd.FAIL,
                  [i.Id for i in imported])
        self._set('L2', len(cad_not_view),
                  u'no CAD links' if not cad_links else u'%d of %d view-only' % (len(cad_links) - len(cad_not_view), len(cad_links)),
                  hd.PASS if not cad_not_view else hd.WARN, [i.Id for i in cad_not_view])
        for i in imports:
            sec.add(self._cad_name(i), 'CAD link' if i.IsLinked else 'CAD IMPORT', yes(i.Pinned), '-',
                    self._cad_status(i) if i.IsLinked else 'imported', self._ws_name(i), yes(i.ViewSpecific))

        # ---- Revit links
        rvt = list(self._col().OfClass(DB.RevitLinkInstance))
        unpinned = [i for i in rvt if not i.Pinned]
        pinned_pct = 100.0 if not rvt else (len(rvt) - len(unpinned)) * 100.0 / len(rvt)
        self._set('L3', pinned_pct,
                  u'no Revit links' if not rvt else u'%s%% (%d of %d)' % (n1(round(pinned_pct, 1)), len(rvt) - len(unpinned), len(rvt)),
                  self._rate('L3', pinned_pct), [i.Id for i in unpinned])

        types = [t for t in self._col().OfClass(DB.RevitLinkType) if not self._is_nested(t)]
        inst_by_type = {}
        for i in rvt:
            inst_by_type.setdefault(id_int(i.GetTypeId()), []).append(i.Id)
        cad_inst_by_type = {}
        for i in cad_links:
            cad_inst_by_type.setdefault(id_int(i.GetTypeId()), []).append(i.Id)

        def instances_of(elems):
            out = []
            for t in elems:
                lst = inst_by_type.get(id_int(t.Id)) or cad_inst_by_type.get(id_int(t.Id))
                out.extend(lst if lst else [t.Id])
            return out

        unloaded = []
        for t in types:
            loaded = True
            try:
                loaded = DB.RevitLinkType.IsLoaded(doc, t.Id)
            except Exception:
                pass
            if not loaded:
                unloaded.append(t)
        for t in self._col().OfClass(DB.CADLinkType):
            try:
                if t.IsExternalFileReference() and \
                        t.GetExternalFileReference().GetLinkedFileStatus() != DB.LinkedFileStatus.Loaded:
                    unloaded.append(t)
            except Exception:
                pass
        self._set('L4', len(unloaded), u'%d' % len(unloaded), self._rate('L4', len(unloaded)), instances_of(unloaded))

        attach = [t for t in types if t.AttachmentType == DB.AttachmentType.Attachment]
        self._set('L5', len(attach), u'%d of %d' % (len(attach), len(types)), self._rate('L5', len(attach)),
                  instances_of(attach))

        for i in rvt:
            t = doc.GetElement(i.GetTypeId())
            loaded = True
            try:
                loaded = t is None or DB.RevitLinkType.IsLoaded(doc, t.Id)
            except Exception:
                pass
            sec.add(safe_name(i), 'Revit link', yes(i.Pinned), _u(t.AttachmentType) if t is not None else '-',
                    'Loaded' if loaded else 'NOT loaded', self._ws_name(i), '-')

        # ---- L6 Revit links on non-link worksets
        if not ws:
            self._not_available('L6', 'Model is not workshared')
        else:
            bad = [e for e in rvt if not self.std.is_link_workset(self._ws_name(e))]
            self._set('L6', len(bad), u'%d of %d' % (len(bad), len(rvt)),
                      self._rate('L6', len(bad)), [e.Id for e in bad])

        # ---- L7 CAD links not on the CAD-link workset
        # Current View Only links are left out: their workset is the view's and can't be changed.
        if not ws:
            self._not_available('L7', 'Model is not workshared')
        else:
            target = self.std.cad_link_workset
            bad = [e for e in cad_not_view if not hs.same(self._ws_name(e), target)]
            self._set('L7', len(bad),
                      u'no model CAD links' if not cad_not_view else u'%d of %d' % (len(bad), len(cad_not_view)),
                      self._rate('L7', len(bad)), [e.Id for e in bad])

    # ================================================================== 5. Worksets & datums
    def _step_worksets(self):
        doc = self.doc
        std = self.std
        levels = list(self._col().OfClass(DB.Level))
        grids = list(self._col().OfClass(DB.Grid))
        datums = levels + grids
        unpinned = [e for e in datums if not e.Pinned]
        if not datums:
            txt = u'no levels / grids'
        elif not unpinned:
            txt = u'all %d pinned' % len(datums)
        else:
            txt = u'%d of %d NOT pinned' % (len(unpinned), len(datums))
        self._set('D1', len(unpinned), txt, hd.PASS if not unpinned else hd.FAIL, [e.Id for e in unpinned])

        dsec = self._section(hd.A_WS, 'Levels and grids', 'Name', 'Kind', 'Pinned', 'Workset')
        for e in datums:
            dsec.add(safe_name(e), 'Level' if isinstance(e, DB.Level) else 'Grid', yes(e.Pinned), self._ws_name(e))

        ws = doc.IsWorkshared
        user_ws, datum_ws, scope_ws = [], None, None
        if ws:
            user_ws = list(DB.FilteredWorksetCollector(doc).OfKind(DB.WorksetKind.UserWorkset).ToWorksets())
            for w in user_ws:
                if datum_ws is None and hs.same(w.Name, std.datum_workset):
                    datum_ws = w
                if scope_ws is None and hs.same(w.Name, std.scope_box_workset):
                    scope_ws = w

        # element count (instances) - native counting, per workset
        total = self._col().WhereElementIsNotElementType().GetElementCount()
        if self._file_section is not None:
            self._file_section.add('Elements (instances)', total)

        if not ws:
            for cid in ('D2', 'D3', 'D4', 'D5'):
                self._not_available(cid, 'Model is not workshared')
            return

        per_ws = {}
        for w in user_ws:
            try:
                per_ws[id_int(w.Id)] = self._col().WherePasses(DB.ElementWorksetFilter(w.Id, False)) \
                    .WhereElementIsNotElementType().GetElementCount()
            except Exception:
                per_ws[id_int(w.Id)] = 0

        # D2
        datum_wid = id_int(datum_ws.Id) if datum_ws is not None else None
        if datum_ws is None:
            self._set('D2', 0, u'0% (workset not found)', hd.PASS if not datums else hd.FAIL,
                      [e.Id for e in datums], u"Workset '%s' not found" % std.datum_workset)
        else:
            off = [e for e in datums if id_int(e.WorksetId) != datum_wid]
            pct = 100.0 if not datums else (len(datums) - len(off)) * 100.0 / len(datums)
            self._set('D2', pct, u'%s%% (%d of %d)' % (n1(round(pct, 1)), len(datums) - len(off), len(datums)),
                      self._rate('D2', pct), [e.Id for e in off])

        # D3
        boxes = list(self._col().OfCategory(DB.BuiltInCategory.OST_VolumeOfInterest).WhereElementIsNotElementType())
        scope_wid = id_int(scope_ws.Id) if scope_ws is not None else None
        boxes_off = [e for e in boxes if scope_ws is None or id_int(e.WorksetId) != scope_wid]
        self._set('D3', len(boxes_off),
                  u'no scope boxes' if not boxes else u'%d of %d' % (len(boxes) - len(boxes_off), len(boxes)),
                  hd.PASS if not boxes_off else hd.FAIL, [e.Id for e in boxes_off],
                  (u"Workset '%s' not found" % std.scope_box_workset) if (scope_ws is None and boxes) else None)

        # D4
        if datum_ws is None:
            self._set('D4', 0, u'0', hd.PASS, None, 'Datum workset not found')
        else:
            on_datum = []
            for e in self._col().WherePasses(DB.ElementWorksetFilter(datum_ws.Id, False)).WhereElementIsNotElementType():
                if e.Category is None or isinstance(e, (DB.Level, DB.Grid)):
                    continue
                on_datum.append(e.Id)
            self._set('D4', len(on_datum), u'%d' % len(on_datum), self._rate('D4', len(on_datum)), on_datum)

        # D5
        all_empty = [w for w in user_ws if per_ws.get(id_int(w.Id), 0) == 0]
        empty = [w for w in all_empty if not any(hs.same(w.Name, a) for a in self.approved_ws)]
        approved = len(all_empty) - len(empty)
        note = None
        if empty:
            note = u', '.join(_u(w.Name) for w in empty[:10]) + (u' ...' if len(empty) > 10 else u'')
        if approved:
            note = (note + u'  |  ' if note else u'') + u'%d approved (kept empty on purpose)' % approved
        self._set('D5', len(empty), u'%d of %d' % (len(empty), len(user_ws)) + (u' (+%d approved)' % approved if approved else u''),
                  self._rate('D5', len(empty)), None, note)

        wsec = self._section(hd.A_WS, 'User worksets', 'Workset', 'Elements', 'Role', 'Open')
        for w in sorted(user_ws, key=lambda x: _u(x.Name).lower()):
            wid = id_int(w.Id)
            if datum_ws is not None and wid == datum_wid:
                role = u'datum'
            elif scope_ws is not None and wid == scope_wid:
                role = u'scope boxes'
            elif std.is_link_workset(w.Name):
                role = u'links'
            else:
                role = u''
            cnt = per_ws.get(wid, 0)
            if cnt == 0:
                role = (role + u', EMPTY') if role else u'EMPTY'
            wsec.add(w.Name, cnt, role, yes(w.IsOpen))

    # ================================================================== 6. Views & templates
    _DEFAULT_NAME = re.compile(
        r'^(Section|Elevation|Callout|Detail|Drafting View|Legend|3D View|Level|Floor Plan|Ceiling Plan|'
        r'Structural Plan|Area Plan|Schedule|Camera|Walkthrough|Plan)\s*\d+(\s*-\s*[a-d])?$'
        r'|^Callout(\s*\d+)?\s+of\s+'
        r'|\bCopy(\s*\d+)?$'
        r'|\bDependent\s*\d+$'
        r'|^Unnamed$',
        re.IGNORECASE)

    @classmethod
    def is_default_view_name(cls, name):
        return cls._DEFAULT_NAME.search((name or u'').strip()) is not None

    def _step_views(self):
        vt = DB.ViewType
        template_types = (vt.FloorPlan, vt.CeilingPlan, vt.EngineeringPlan, vt.AreaPlan, vt.Section, vt.Elevation)
        skip_types = (vt.ProjectBrowser, vt.SystemBrowser, vt.Internal, vt.Undefined)
        views = list(self._col().OfClass(DB.View))
        sheets = list(self._col().OfClass(DB.ViewSheet))
        templates = [v for v in views if v.IsTemplate]
        # The tool's own 3D view ("Model Health" or "Model Health - <user>", made by Show /
        # Section Box) is not checked. Only 3D views with exactly that name: a plan called
        # "Model Health Review" is an ordinary view and still counts (V1-V3, template use).
        def own_view(v):
            if v.ViewType != vt.ThreeD:
                return False
            n = safe_name(v)
            return n == u'Model Health' or n.startswith(u'Model Health - ')
        real = [v for v in views if not v.IsTemplate and v.ViewType not in skip_types
                and not own_view(v)]
        sec = self._section(hd.A_VIEWS, 'Views and templates with problems', 'View', 'Type', 'Problem')

        # V1
        target = [v for v in real if v.ViewType in template_types]
        no_tpl = [v for v in target if id_int(v.ViewTemplateId) == _INVALID]
        pct = 0.0 if not target else len(no_tpl) * 100.0 / len(target)
        self._set('V1', pct, u'%s%% (%d of %d)' % (n1(round(pct, 1)), len(no_tpl), len(target)),
                  self._rate('V1', pct), [v.Id for v in no_tpl])
        for v in no_tpl:
            sec.add(safe_name(v), v.ViewType, 'No view template')

        # V2
        used = set(id_int(v.ViewTemplateId) for v in real)
        for vft in self._col().OfClass(DB.ViewFamilyType):
            try:
                used.add(id_int(vft.DefaultTemplateId))
            except Exception:
                pass
        unused_tpl = [t for t in templates if id_int(t.Id) not in used]
        self._set('V2', len(unused_tpl), u'%d of %d' % (len(unused_tpl), len(templates)),
                  self._rate('V2', len(unused_tpl)), [v.Id for v in unused_tpl])
        for v in unused_tpl:
            sec.add(safe_name(v), u'Template (%s)' % _u(v.ViewType), 'Unused view template')

        # V3
        seen = set()
        named = []
        for v in real + sheets:
            k = id_int(v.Id)
            if k in seen:
                continue
            seen.add(k)
            if self.is_default_view_name(safe_name(v)):
                named.append(v)
        self._set('V3', len(named), u'%d' % len(named), self._rate('V3', len(named)), [v.Id for v in named])
        for v in named:
            sec.add(safe_name(v), v.ViewType, 'Default / copy name')

        # V4
        filters = list(self._col().OfClass(DB.ParameterFilterElement)) + list(self._col().OfClass(DB.SelectionFilterElement))
        used_f = set()
        for v in views:
            try:
                if not v.AreGraphicsOverridesAllowed():
                    continue
                for f in v.GetFilters():
                    used_f.add(id_int(f))
            except Exception:
                pass
        unused_f = [f for f in filters if id_int(f.Id) not in used_f]
        self._set('V4', len(unused_f), u'%d of %d' % (len(unused_f), len(filters)),
                  self._rate('V4', len(unused_f)), [f.Id for f in unused_f])
        fsec = self._section(hd.A_VIEWS, 'View filters', 'Filter', 'Kind', 'Used')
        for f in filters:
            fsec.add(safe_name(f), 'Selection' if isinstance(f, DB.SelectionFilterElement) else 'Rule',
                     yes(id_int(f.Id) in used_f))

        if self._file_section is not None:
            self._file_section.add('Views / Sheets / Templates', u'%d / %d / %d' % (len(real), len(sheets), len(templates)))

    # ================================================================== 7. Families & groups
    _DEFAULT_GROUP = re.compile(r'^(Model |Detail )?Group\s*\d+$', re.IGNORECASE)

    def _step_families(self):
        bic = DB.BuiltInCategory
        skip_cats = set(int(b) for b in (bic.OST_StairsRailingBaluster, bic.OST_RailingSupport,
                                         bic.OST_RailingTermination, bic.OST_ProfileFamilies))
        families = list(self._col().OfClass(DB.Family))
        in_place_fam = set(id_int(f.Id) for f in families if f.IsInPlace)

        # symbol -> family (one pass over the types, then only GetTypeId per instance)
        sym_fam = {}
        for s in self._col().OfClass(DB.FamilySymbol):
            try:
                sym_fam[id_int(s.Id)] = id_int(s.Family.Id)
            except Exception:
                pass
        used_fam = set()
        in_place_inst = []
        for fi in self._col().OfClass(DB.FamilyInstance):
            fam = sym_fam.get(id_int(fi.GetTypeId()))
            if fam is None:
                try:
                    fam = id_int(fi.Symbol.Family.Id)
                except Exception:
                    fam = None
            if fam is None:
                continue
            used_fam.add(fam)
            if fam in in_place_fam:
                in_place_inst.append(fi.Id)

        fsec = self._section(hd.A_FAM, 'Families with problems', 'Family', 'Category', 'Problem')

        def fam_cat(f):
            try:
                c = f.FamilyCategory
                return _u(c.Name) if c is not None else u''
            except Exception:
                return u''

        # G1
        in_place = [f for f in families if f.IsInPlace]
        self._set('G1', len(in_place), u'%d' % len(in_place), self._rate('G1', len(in_place)), in_place_inst)
        for f in in_place:
            fsec.add(safe_name(f), fam_cat(f), 'In-place')

        # G2
        unused = []
        for f in families:
            if f.IsInPlace or id_int(f.Id) in used_fam:
                continue
            try:
                c = f.FamilyCategory
            except Exception:
                c = None
            if c is None or c.CategoryType != DB.CategoryType.Model:
                continue
            if id_int(c.Id) in skip_cats:
                continue
            unused.append(f)
        self._set('G2', len(unused), u'%d' % len(unused), self._rate('G2', len(unused)), [f.Id for f in unused])
        for f in unused:
            fsec.add(safe_name(f), fam_cat(f), 'Unused (no instances)')

        # groups
        gsec = self._section(hd.A_FAM, 'Group types', 'Group type', 'Kind', 'Instances', 'Members (first instance)', 'Problem')
        unused_g, default_g, big_single = [], [], []
        default_types = 0
        group_types = 0
        for gt in self._col().OfClass(DB.GroupType):
            group_types += 1
            model = cat_is(gt, bic.OST_IOSModelGroups)
            kind = u'Model' if model else (u'Attached detail' if cat_is(gt, bic.OST_IOSAttachedDetailGroups) else u'Detail')
            groups = []
            try:
                groups = [g for g in gt.Groups]
            except Exception:
                pass
            members = 0
            try:
                if groups:
                    members = groups[0].GetMemberIds().Count
            except Exception:
                pass
            problems = []
            if not groups:
                unused_g.append(gt.Id)
                problems.append(u'Unused')
            if self._DEFAULT_GROUP.match(safe_name(gt).strip()):
                default_types += 1
                if groups:
                    default_g.extend(g.Id for g in groups)
                else:
                    default_g.append(gt.Id)
                problems.append(u'Default name')
            if model and len(groups) == 1 and members > 50:
                big_single.append(groups[0].Id)
                problems.append(u'Used once, %d members' % members)
            gsec.add(safe_name(gt), kind, len(groups), members, u', '.join(problems))
        self._set('G3', len(unused_g), u'%d of %d' % (len(unused_g), group_types), self._rate('G3', len(unused_g)), unused_g)
        self._set('G4', default_types, u'%d' % default_types, hd.PASS if default_types == 0 else hd.WARN, default_g)
        self._set('G5', len(big_single), u'%d' % len(big_single), self._rate('G5', len(big_single)), big_single)

        # G6 mirrored doors
        doors = list(self._col().OfCategory(bic.OST_Doors).OfClass(DB.FamilyInstance))
        mirrored = []
        for d in doors:
            try:
                if d.Mirrored:
                    mirrored.append(d)
            except Exception:
                pass
        pct = 0.0 if not doors else len(mirrored) * 100.0 / len(doors)
        self._set('G6', pct,
                  u'no doors' if not doors else u'%s%% (%d of %d)' % (n1(round(pct, 1)), len(mirrored), len(doors)),
                  self._rate('G6', pct), [d.Id for d in mirrored])

        if self._file_section is not None:
            self._file_section.add('Families / Group types', u'%d / %d' % (len(families), group_types))

    # ================================================================== 8. Cleanup
    _IMPORT_EXT = re.compile(r'\.(dwg|dxf|dgn|sat|skp|3dm|ifc)$', re.IGNORECASE)

    def _step_cleanup(self):
        sec = self._section(hd.A_CLEAN, 'Cleanup items', 'Item', 'Kind', 'Detail')

        # C2 line patterns
        lp = [e for e in self._col().OfClass(DB.LinePatternElement) if safe_name(e).upper().startswith(u'IMPORT-')]
        self._set('C2', len(lp), u'%d' % len(lp), self._rate('C2', len(lp)), [e.Id for e in lp])
        for e in lp:
            sec.add(safe_name(e), 'Line pattern', 'IMPORT-*')

        # C3 imported object styles (sub-categories of imported CAD categories)
        layers = {}
        order = []
        for gs in self._col().OfClass(DB.GraphicsStyle):
            try:
                c = gs.GraphicsStyleCategory
                p = c.Parent if c is not None else None
                if p is None or not self._IMPORT_EXT.search(_u(p.Name)):
                    continue
                k = id_int(c.Id)
                if k not in layers:
                    layers[k] = _u(p.Name)
                    order.append(k)
            except Exception:
                pass
        self._set('C3', len(layers), u'%d' % len(layers), self._rate('C3', len(layers)), None)
        per_file = {}
        file_order = []
        for k in order:
            f = layers[k]
            if f not in per_file:
                per_file[f] = 0
                file_order.append(f)
            per_file[f] += 1
        for f in sorted(file_order, key=lambda x: -per_file[x]):
            sec.add(f, 'Imported object styles', u'%d layers' % per_file[f])

        # C4 materials
        mats = []
        for e in self._col().OfClass(DB.Material):
            n = safe_name(e).lower()
            if n.startswith(u'render material') or n.startswith(u'default'):
                mats.append(e)
        self._set('C4', len(mats), u'%d' % len(mats), self._rate('C4', len(mats)), [e.Id for e in mats])
        for e in mats:
            sec.add(safe_name(e), 'Material', 'Render Material / Default')

        # C5 images
        images = list(self._col().OfClass(DB.ImageType))
        self._set('C5', len(images), u'%d' % len(images), self._rate('C5', len(images)), [e.Id for e in images])
        for e in images:
            sec.add(safe_name(e), 'Image', '')

        # C6 hidden dimension objects (constraints / locks)
        hidden = 0
        constraints = int(DB.BuiltInCategory.OST_Constraints)
        for d in self._col().OfClass(DB.Dimension):
            try:
                c = d.Category
                if c is None or id_int(c.Id) == constraints or id_int(d.OwnerViewId) == _INVALID:
                    hidden += 1
            except Exception:
                pass
        self._set('C6', hidden, u'%d' % hidden, self._rate('C6', hidden), None)

    def _step_purge(self):
        doc = self.doc
        if not hasattr(doc, 'GetUnusedElements'):
            self._not_available('C1', 'Needs Revit 2024 or newer')
            return
        from System.Collections.Generic import HashSet
        ids = list(doc.GetUnusedElements(HashSet[DB.ElementId]()))
        n = len(ids)
        self._set('C1', n, u'%d' % n, self._rate('C1', n), ids)
        if n > 0:
            sec = self._section(hd.A_CLEAN, 'Purgeable elements by category', 'Category', 'Count')
            by_cat = {}
            order = []
            for eid in ids:
                c = u''
                try:
                    e = doc.GetElement(eid)
                    if e is not None:
                        c = _u(e.Category.Name) if e.Category is not None else _u(type(e).__name__)
                except Exception:
                    pass
                if c not in by_cat:
                    by_cat[c] = 0
                    order.append(c)
                by_cat[c] += 1
            for c in sorted(order, key=lambda x: -by_cat[x]):
                sec.add(c, by_cat[c])
