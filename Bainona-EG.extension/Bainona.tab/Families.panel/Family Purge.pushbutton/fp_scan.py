# -*- coding: utf-8 -*-
# fp_scan.py -- Family Purge read side: list the open models, check picked files, measure every family.
# Author: Omar Abdelaziz
#
# Nothing here changes a model. Families are measured on throwaway copies opened with
# EditFamily and saved only into one temp folder, which is removed at the end.
#
# Rules kept here:
#   - Never keep a Document on a Source or a row. find_open_document() finds it again by key.
#   - Close only a document this code opened (never one already open, never a link).
#   - EditFamily needs doc.IsModifiable False, and returns the EXISTING document when the
#     family is already open in the Family Editor: that one is never measured or closed.
#   - Placements and IsUnused are read fresh every time; only sizes come from the cache.
import os
import shutil
import tempfile
import time
import traceback
import uuid

from Autodesk.Revit.DB import (
    BasicFileInfo, BuiltInCategory, CheckoutStatus, DetachFromCentralOption, Family, FamilyInstance,
    FilteredElementCollector, FilteredWorksetCollector, ModelPathUtils, ModelUpdatesStatus,
    OpenOptions, WorksetConfiguration, WorksetConfigurationOption, WorksetKind, WorksharingUtils)

from bainona.family_purge_logic import (
    KIND_OPEN, KIND_RVT, KIND_RFA, SAVE_NONE, SAVE_BACKUP, SAVE_SYNC,
    Source, FamilyRow, mark_size_only, refresh_row, sort_rows,
    cache_key, make_cache_entry, load_cache, save_cache, default_cache_path)
from bainona.model_files import (
    open_paths, open_state, is_server_path, is_cloud_path, first_line, base_name)
from bainona.family_health_collector import unused_element_ids
from bainona.family_health_logic import is_purge_candidate
from bainona.ids import id_int

from fp_family import removable_ids, kinds_of, clean_family_doc, save_family_as

MIN_REVIT = 2024          # Document.GetUnusedElements arrived in Revit 2024
RETRY_PAUSE = 2           # seconds before the second open attempt
OPEN_STATUS = u'Open: stays open, not saved'

LOCKED = u'Locked by {0}'
CHANGED_IN_CENTRAL = u'Changed in central: reload latest first'
IN_FAMILY_EDITOR = u'Open in the Family Editor'
REBAR_SHAPE = u'Rebar shape: size only'
NOT_MEASURED = u'Not measured'

# Revit opens a rebar shape family but refuses to load it back, and deleting the family would also
# delete its rebar shape. Of all the categories in the structural sample only this one does that.
# In its .rfa file Revit lists the shape itself as unused, and deleting that empties the file.
_REBAR_SHAPE_CAT = int(BuiltInCategory.OST_RebarShape)


# =============================================================================
# SMALL HELPERS
# =============================================================================
def _no_log(text):
    return None


def _year(app):
    try:
        return int(str(app.VersionNumber))
    except Exception:
        return 0


def _old_revit_reason(app):
    if _year(app) < MIN_REVIT:
        return u'Revit {0} or newer is needed to purge'.format(MIN_REVIT)
    return u''


def _strip_rfa(name):
    name = name or u''
    return name[:-4] if name.lower().endswith(u'.rfa') else name


def _title_key(title):
    """Family document titles carry '.rfa' or not, depending on Windows Explorer settings."""
    return _strip_rfa(title).strip().lower()


def _was_open(doc, before):
    for d in before:
        try:
            if d.Equals(doc):
                return True
        except Exception:
            continue
    return False


def _close(doc, log, what):
    try:
        doc.Close(False)
    except Exception:
        log(u'Could not close {0}:\n```\n{1}\n```'.format(what, traceback.format_exc()))


def _remove_file(path):
    try:
        if path and os.path.exists(path):
            os.remove(path)
    except Exception:
        # The whole temp folder is removed at the end of the scan anyway.
        return


def _temp_root():
    local = os.environ.get('LOCALAPPDATA')
    base = os.path.join(local, 'Temp') if local else ''
    if not base or not os.path.isdir(base):
        base = tempfile.gettempdir()
    return base


def _make_temp_folder():
    folder = os.path.join(_temp_root(), 'BFP_' + uuid.uuid4().hex[:8])
    os.makedirs(folder)
    return folder


def _remove_folder(folder, log):
    if not folder or not os.path.isdir(folder):
        return
    try:
        shutil.rmtree(folder)
    except Exception as ex:
        log(u'Could not delete the temporary folder {0}: {1}'.format(folder, first_line(ex)))


class _TempNames(object):
    """Short numbered file names in one folder. Never a family name."""

    def __init__(self, folder):
        self.folder = folder
        self._n = 0

    def next(self):
        self._n += 1
        return os.path.join(self.folder, '{0}.rfa'.format(self._n))


# =============================================================================
# OPEN MODELS
# =============================================================================
def _doc_key(doc):
    path = doc.PathName or u''
    return u'open:' + (path if path else doc.Title)


def _is_project(doc):
    try:
        return not doc.IsLinked and not doc.IsFamilyDocument
    except Exception:
        return False


def _is_cloud_doc(doc):
    try:
        return bool(doc.IsModelInCloud)
    except Exception:
        return is_cloud_path(doc.PathName or u'')


def open_sources(app, active_doc):
    """One Source per open project model, the active one first and the only one ticked."""
    old = _old_revit_reason(app)
    docs = [d for d in app.Documents if _is_project(d)]
    active = None
    if active_doc is not None:
        for d in docs:
            if d.Equals(active_doc):
                active = d
                break
    if active is not None:
        docs = [active] + [d for d in docs if not d.Equals(active)]

    sources = []
    for d in docs:
        reason = u''
        if d.IsReadOnly:
            reason = u'Read-only: scan only'
        elif _is_cloud_doc(d):
            reason = u'Cloud models are scan only'
        elif old:
            reason = old
        status = u'Open: {0}'.format(reason) if reason else OPEN_STATUS
        src = Source(_doc_key(d), d.Title, KIND_OPEN, path=d.PathName or u'', status=status,
                     can_scan=True, can_purge=not reason, save_how=SAVE_NONE, block=reason)
        src.IsSelected = active is not None and d.Equals(active)
        sources.append(src)
    return sources


def find_open_document(app, source):
    """The open project document behind an open-model Source, or None."""
    for d in app.Documents:
        if _is_project(d) and _doc_key(d) == source.Key:
            return d
    return None


# =============================================================================
# PICKED FILES (headers only)
# =============================================================================
def _file_source(path, kind, status, can_scan=True, can_purge=True, save_how=SAVE_NONE):
    block = u'' if can_purge and can_scan else status
    return Source(u'file:' + path, base_name(path), kind, path=path, status=status,
                  can_scan=can_scan, can_purge=can_purge, save_how=save_how, block=block)


def _classify(path, opened, old):
    kind = KIND_RFA if path.lower().endswith('.rfa') else KIND_RVT

    if is_cloud_path(path):
        return _file_source(path, kind, u'Cloud path: open the model in Revit to scan it', can_scan=False)
    if is_server_path(path):
        return _file_source(path, kind, u'Revit Server path: not supported', can_scan=False)
    if not os.path.isfile(path):
        return _file_source(path, kind, u'Not found', can_scan=False)

    state = open_state(opened, path)
    if state == 'model':
        text = (u'Open in the Family Editor: close it first' if kind == KIND_RFA
                else u'Already open: use the open model above')
        return _file_source(path, kind, text, can_scan=False)
    if state == 'local':
        return _file_source(path, kind, u'Your local copy is open here: use the open model above',
                            can_scan=False)
    if state == 'link':
        return _file_source(path, kind, u'Loaded as a link in an open model: skipped', can_scan=False)

    try:
        info = BasicFileInfo.Extract(path)
    except Exception as ex:
        return _file_source(path, kind, u'Cannot read file: {0}'.format(first_line(ex)), can_scan=False)
    try:
        saved_in = info.Format or u'?'
    except Exception:
        saved_in = u'?'

    if info.IsSavedInLaterVersion:
        return _file_source(path, kind, u'Saved in a newer Revit ({0})'.format(saved_in), can_scan=False)
    if not info.IsSavedInCurrentVersion:
        if kind == KIND_RFA:
            return _file_source(path, kind, u'Saved in Revit {0}: size only'.format(saved_in),
                                can_purge=False)
        return _file_source(path, kind, u'Saved in Revit {0}: scan only'.format(saved_in), can_purge=False)
    if old:
        return _file_source(path, kind, old, can_purge=False)
    if kind == KIND_RVT and info.IsWorkshared and not info.IsCentral:
        return _file_source(path, kind, u'Local copy: scan only, pick the central to purge',
                            can_purge=False)
    if not os.access(path, os.W_OK):
        return _file_source(path, kind, u'Read-only: scan only', can_purge=False)
    if kind == KIND_RVT and info.IsWorkshared:
        return _file_source(path, kind, u'Workshared: will sync to central', save_how=SAVE_SYNC)
    return _file_source(path, kind, u'Ready: backup, then saved', save_how=SAVE_BACKUP)


def make_sources(app, paths):
    """One Source per picked .rvt / .rfa. Reads file headers only and never raises."""
    try:
        opened = open_paths(app)
    except Exception:
        opened = []
    old = _old_revit_reason(app)
    sources = []
    for raw in paths or []:
        path = (raw or u'').strip()
        if not path:
            continue
        try:
            sources.append(_classify(path, opened, old))
        except Exception as ex:
            kind = KIND_RFA if path.lower().endswith('.rfa') else KIND_RVT
            sources.append(_file_source(path, kind, u'Cannot read file: {0}'.format(first_line(ex)),
                                        can_scan=False))
    return sources


# =============================================================================
# SCAN
# =============================================================================
class _Scan(object):
    """State shared by one scan run: progress, log, temp names, cache, notes, stop."""

    def __init__(self, app, progress, use_cache, log, folder):
        self.app = app
        self.progress = progress
        self.use_cache = use_cache
        self.log = log
        self.names = _TempNames(folder)
        self.year = str(app.VersionNumber)
        self.cache_path = default_cache_path()
        self.cache = load_cache(self.cache_path)
        self.notes = []
        self.stopped = False

    def ask_stop(self, index, total, name):
        """Report the next family and say whether to measure it."""
        if self.stopped:
            return True
        self.progress.set_family(index, total, name)
        if self.progress.should_stop():
            self.stopped = True
        return self.stopped

    def save_cache(self):
        if not save_cache(self.cache_path, self.cache):
            self.log(u'Could not write the size memory to {0}.'.format(self.cache_path))


def scan(app, sources, progress, use_cache=True, log=None):
    """Measure every family in the given sources. Returns (rows, notes).

    One failing family or file never stops the scan. After Stop the remaining families
    are still listed, unmeasured.
    """
    log = log or _no_log
    rows = []
    folder = _make_temp_folder()
    try:
        ctx = _Scan(app, progress, use_cache, log, folder)
        total = len(sources)
        skipped = []
        for i, src in enumerate(sources):
            if ctx.stopped and src.Kind == KIND_RVT:
                skipped.append(src.Name)       # opening a closed model is the slow part
                continue
            if not ctx.stopped:
                progress.set_file(i + 1, total, src.Name)
            try:
                if src.Kind == KIND_RFA:
                    rows.append(_scan_rfa(ctx, src))
                elif src.Kind == KIND_OPEN:
                    rows.extend(_scan_open(ctx, src))
                else:
                    rows.extend(_scan_closed(ctx, src))
            except Exception as ex:
                log(u'**{0}** could not be scanned:\n```\n{1}\n```'.format(
                    src.Name, traceback.format_exc()))
                ctx.notes.append(u'{0} could not be scanned: {1}'.format(src.Name, first_line(ex)))
        if ctx.stopped:
            text = u'Stopped: families not reached are listed without sizes.'
            if skipped:
                text += u' Not opened: {0}.'.format(u', '.join(skipped))
            ctx.notes.append(text)
        notes = ctx.notes
    finally:
        _remove_folder(folder, log)
    for row in rows:
        refresh_row(row)
    return sort_rows(rows), notes


# -----------------------------------------------------------------------------
# Models
# -----------------------------------------------------------------------------
def _scan_open(ctx, src):
    doc = find_open_document(ctx.app, src)
    if doc is None:
        ctx.notes.append(u'{0} is no longer open: skipped.'.format(src.Name))
        return []
    attached = bool(doc.IsWorkshared)
    cacheable = bool(doc.PathName) and not doc.IsModified
    return _scan_doc(ctx, src, doc, attached, cacheable, check_worksets=True)


def _open_options(workshared):
    opts = OpenOptions()
    opts.Audit = False
    if workshared:
        # A detached copy: nothing is borrowed and nothing reaches central.
        opts.DetachFromCentralOption = DetachFromCentralOption.DetachAndPreserveWorksets
        opts.SetOpenWorksetsConfiguration(
            WorksetConfiguration(WorksetConfigurationOption.OpenAllWorksets))
    return opts


def _scan_closed(ctx, src):
    info = BasicFileInfo.Extract(src.Path)
    workshared = bool(info.IsWorkshared)
    model_path = ModelPathUtils.ConvertUserVisiblePathToModelPath(src.Path)
    before = list(ctx.app.Documents)
    doc = None
    for attempt in (1, 2):
        try:
            doc = ctx.app.OpenDocumentFile(model_path, _open_options(workshared))
            break
        except Exception:
            ctx.log(u'Opening {0}, try {1} of 2 failed:\n```\n{2}\n```'.format(
                src.Name, attempt, traceback.format_exc()))
            if attempt == 1:
                time.sleep(RETRY_PAUSE)
            else:
                raise
    if doc is None:
        ctx.notes.append(u'{0}: Revit returned no document.'.format(src.Name))
        return []
    if doc.IsLinked:
        ctx.notes.append(u'{0} is loaded as a link: skipped.'.format(src.Name))
        return []
    ours = not _was_open(doc, before)
    try:
        # The file on disk is untouched and nothing is edited in the project, so the
        # cache is safe even when detaching marks the copy as modified.
        return _scan_doc(ctx, src, doc, attached=False, cacheable=True, check_worksets=False)
    finally:
        if ours:
            _close(doc, ctx.log, src.Name)


def _closed_worksets(doc):
    count = 0
    for ws in FilteredWorksetCollector(doc).OfKind(WorksetKind.UserWorkset):
        if not ws.IsOpen:
            count += 1
    return count


def _block_for(doc, fam):
    """Why an attached workshared model will not let this family be changed, or u''."""
    if WorksharingUtils.GetCheckoutStatus(doc, fam.Id) == CheckoutStatus.OwnedByOtherUser:
        owner = u''
        try:
            owner = WorksharingUtils.GetWorksharingTooltipInfo(doc, fam.Id).Owner or u''
        except Exception:
            owner = u''
        return LOCKED.format(owner or u'another user')
    update = WorksharingUtils.GetModelUpdatesStatus(doc, fam.Id)
    if update in (ModelUpdatesStatus.UpdatedInCentral, ModelUpdatesStatus.DeletedInCentral):
        return CHANGED_IN_CENTRAL
    return u''


def _scan_doc(ctx, src, doc, attached, cacheable, check_worksets):
    if doc.IsModifiable:
        ctx.notes.append(u'{0} is in the middle of an edit: finish it and scan again.'.format(src.Name))
        return []

    # One pass over placements, one purge query per model.
    placed_by_type = {}
    for inst in FilteredElementCollector(doc).OfClass(FamilyInstance):
        tid = id_int(inst.GetTypeId())
        placed_by_type[tid] = placed_by_type.get(tid, 0) + 1
    unused = unused_element_ids(doc)

    unknown = unused is None
    if check_worksets and doc.IsWorkshared:
        closed = _closed_worksets(doc)
        if closed:
            unknown = True
            ctx.notes.append(u'{0} {1} closed in {2}: open them to delete unused families'.format(
                closed, u'workset is' if closed == 1 else u'worksets are', src.Name))

    editor_docs = [d for d in ctx.app.Documents if d.IsFamilyDocument]
    editor_titles = set(_title_key(d.Title) for d in editor_docs)

    families = list(FilteredElementCollector(doc).OfClass(Family))
    rows = []
    wrote = False
    total = len(families)
    for i, fam in enumerate(families):
        row = None
        try:
            row, measured = _family_row(ctx, src, doc, fam, i + 1, total, placed_by_type, unused,
                                        unknown, attached, cacheable, editor_docs, editor_titles)
            wrote = wrote or measured
        except Exception as ex:
            name = u'?'
            try:
                name = fam.Name
            except Exception:
                name = u'?'
            ctx.log(u'Family **{0}** in {1} could not be read:\n```\n{2}\n```'.format(
                name, src.Name, traceback.format_exc()))
            if row is None:
                row = FamilyRow(src, u'', name)
                row.Editable = False
                row.Block = u'Could not be read: {0}'.format(first_line(ex))
        rows.append(row)
    if cacheable and wrote:
        ctx.save_cache()
    return rows


def _family_row(ctx, src, doc, fam, index, total, placed_by_type, unused, unknown, attached,
                cacheable, editor_docs, editor_titles):
    """(row, wrote_cache) for one family of a project model."""
    name = fam.Name
    cat = fam.FamilyCategory
    sym_ids = [id_int(s) for s in fam.GetFamilySymbolIds()]
    fam_id = id_int(fam.Id)
    row = FamilyRow(src, fam.UniqueId, name, cat.Name if cat is not None else u'',
                    types=len(sym_ids), placed=sum(placed_by_type.get(s, 0) for s in sym_ids))
    row.FamilyId = fam_id
    row.Editable = bool(fam.IsEditable) and not bool(fam.IsInPlace)
    size_only = cat is not None and id_int(cat.Id) == _REBAR_SHAPE_CAT

    if attached:
        try:
            row.Block = _block_for(doc, fam)
        except Exception:
            ctx.log(u'Worksharing state of **{0}** unknown:\n```\n{1}\n```'.format(
                name, traceback.format_exc()))
    if row.Editable and _title_key(name) in editor_titles:
        row.Block = IN_FAMILY_EDITOR

    stop = ctx.ask_stop(index, total, name)
    wrote = False
    if row.Editable and row.Block != IN_FAMILY_EDITOR and not stop:
        key = cache_key(fam.UniqueId, str(fam.VersionGuid), ctx.year) if cacheable else None
        entry = ctx.cache.get(key) if (key and ctx.use_cache) else None
        if entry is not None:
            row.SizeBytes = entry.get('size')
            row.SizeClean = entry.get('clean')
            row.UnusedCount = entry.get('unused')
            row.UnusedKinds = dict(entry.get('kinds') or {})
        else:
            _measure(ctx, doc, fam, row, editor_docs, size_only)
            if key and row.SizeBytes is not None and (
                    size_only or (row.SizeClean is not None and row.UnusedCount is not None)):
                ctx.cache[key] = make_cache_entry(row.SizeBytes, row.SizeClean,
                                                  row.UnusedCount, row.UnusedKinds)
                wrote = True

    # Always fresh, never cached.
    if unknown or not row.Editable:
        row.IsUnused = None
    else:
        row.IsUnused = is_purge_candidate(fam_id, sym_ids, unused)
    if size_only:
        if row.Block == IN_FAMILY_EDITOR:
            reason = IN_FAMILY_EDITOR
        else:
            reason = REBAR_SHAPE if row.SizeBytes is not None else NOT_MEASURED
        mark_size_only(row, reason)
    return row, wrote


def _measure(ctx, doc, fam, row, editor_docs, size_only=False):
    """Sizes of a throwaway copy, before and after a trial clean. Never touches the project."""
    try:
        fam_doc = doc.EditFamily(fam)
    except Exception:
        row.Editable = False
        ctx.log(u'Could not open **{0}** for editing:\n```\n{1}\n```'.format(
            row.Name, traceback.format_exc()))
        return
    if fam_doc is None:
        row.Editable = False
        return
    if _was_open(fam_doc, editor_docs):
        # Revit handed back the copy the user has open: never measure or close it.
        row.Block = IN_FAMILY_EDITOR
        return

    first = ctx.names.next()
    second = None
    try:
        ids = None
        try:
            if not size_only:
                ids = removable_ids(fam_doc)
                row.UnusedCount = len(ids)
                row.UnusedKinds = kinds_of(fam_doc, ids)
        except Exception:
            ctx.log(u'Unused content of **{0}** unknown:\n```\n{1}\n```'.format(
                row.Name, traceback.format_exc()))
        row.SizeBytes = save_family_as(fam_doc, first)
        if ids is not None and not ids:
            row.SizeClean = row.SizeBytes
        elif ids:
            try:
                clean_family_doc(fam_doc)
                second = ctx.names.next()
                row.SizeClean = save_family_as(fam_doc, second)
            except Exception:
                row.SizeClean = None
                ctx.log(u'Trial clean of **{0}** failed (size kept):\n```\n{1}\n```'.format(
                    row.Name, traceback.format_exc()))
    except Exception:
        ctx.log(u'Could not measure **{0}**:\n```\n{1}\n```'.format(
            row.Name, traceback.format_exc()))
    finally:
        _close(fam_doc, ctx.log, row.Name)
        _remove_file(first)
        _remove_file(second)


# -----------------------------------------------------------------------------
# Family files
# -----------------------------------------------------------------------------
def _scan_rfa(ctx, src):
    name = _strip_rfa(base_name(src.Path))
    row = FamilyRow(src, src.Path, name, types=0, placed=None)
    row.FamilyId = 0
    row.Placed = None
    row.IsUnused = None

    info = BasicFileInfo.Extract(src.Path)
    if not info.IsSavedInCurrentVersion:
        # Opening would upgrade it in memory; the disk size is all we show.
        row.SizeBytes = os.path.getsize(src.Path)
        row.Block = src.Status
        return row
    if ctx.ask_stop(1, 1, name):
        return row                      # after Stop: listed, size None
    row.SizeBytes = os.path.getsize(src.Path)

    before = list(ctx.app.Documents)
    fam_doc = ctx.app.OpenDocumentFile(src.Path)
    if fam_doc is None:
        row.Editable = False
        return row
    if _was_open(fam_doc, before):
        row.Block = IN_FAMILY_EDITOR
        return row

    second = None
    try:
        try:
            row.Types = fam_doc.FamilyManager.Types.Size
            owner = fam_doc.OwnerFamily
            cat = owner.FamilyCategory if owner is not None else None
            row.Category = cat.Name if cat is not None else u''
        except Exception:
            ctx.log(u'Types of **{0}** unknown:\n```\n{1}\n```'.format(name, traceback.format_exc()))
        cat = fam_doc.OwnerFamily.FamilyCategory
        if cat is not None and id_int(cat.Id) == _REBAR_SHAPE_CAT:
            return mark_size_only(row, REBAR_SHAPE)
        ids = removable_ids(fam_doc)
        row.UnusedCount = len(ids)
        row.UnusedKinds = kinds_of(fam_doc, ids)
        if not ids:
            row.SizeClean = row.SizeBytes
        else:
            try:
                clean_family_doc(fam_doc)
                second = ctx.names.next()
                row.SizeClean = save_family_as(fam_doc, second)   # temp folder only, never in place
            except Exception:
                row.SizeClean = None
                ctx.log(u'Trial clean of **{0}** failed (size kept):\n```\n{1}\n```'.format(
                    name, traceback.format_exc()))
    except Exception:
        ctx.log(u'Could not measure **{0}**:\n```\n{1}\n```'.format(name, traceback.format_exc()))
    finally:
        _close(fam_doc, ctx.log, name)
        _remove_file(second)
    return row
