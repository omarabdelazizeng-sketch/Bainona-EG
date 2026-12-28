# -*- coding: utf-8 -*-
# fp_purge.py -- the write side of Family Purge: clean or delete the ticked families.
# Author: Omar Abdelaziz
#
# script.py calls run() AFTER the window closed, never from a WPF handler.
# Rules this file keeps:
#   - No backup, no change. Every family is copied to Documents\Bainona Family Backups first.
#   - Each family is its own undo step, checked before it is kept, and rolled back otherwise.
#   - A model the user had open is never saved, synced or closed here.
#   - Rows of a closed file get their final Outcome only after the save or sync worked.
# The Revit facts this relies on are in fp_family.py's header.

import os
import shutil
import tempfile
import time
import traceback
import uuid

from System import Environment
from Autodesk.Revit.DB import (
    BasicFileInfo, CheckoutStatus, DetachFromCentralOption, Family, FamilyInstanceFilter,
    FilteredElementCollector, FilteredWorksetCollector, ModelPathUtils, ModelUpdatesStatus,
    OpenOptions, RelinquishOptions, SaveOptions, SynchronizeWithCentralOptions, Transaction,
    TransactionGroup, TransactionStatus, TransactWithCentralOptions, WorksetConfiguration,
    WorksetConfigurationOption, WorksetKind, WorksharingUtils)

from bainona.family_health_collector import unused_element_ids
from bainona.family_health_logic import is_purge_candidate
from bainona.family_purge_logic import (
    ACT_CLEAN, ACT_DELETE, ALREADY_CLEAN, KEPT, KIND_OPEN, KIND_RFA, KIND_RVT, SAVE_BACKUP, SAVE_SYNC,
    name_is_safe, refresh_row)
from bainona.family_thumbnail_logic import (
    backup_original_file, cleanup_revit_backups, list_revit_backups)
from bainona.ids import id_int, is_invalid
from bainona.links import LoggingFailuresPreprocessor
from bainona.model_files import (
    base_name, first_line, is_server_path, open_paths, open_state, version_gate)
from bainona.transactions import assimilate, commit, safe_rollback
from fp_family import KeepProjectValues, clean_family_doc, differences, save_family_as, snapshot
from fp_scan import find_open_document

BACKUP_ROOT_NAME = u'Bainona Family Backups'
TEMP_ROOT = os.path.join(tempfile.gettempdir(), 'Bainona_FP')
LOCAL_TRIES = 2       # a fresh local is tried twice, see ram_core.py
RETRY_PAUSE = 2       # seconds
SYNC_COMMENT = u'Family Purge -- Bainona-EG'
_HELPER = ('Element', True)     # .NET class exactly Element, owned by no view

ROLLBACK_OPEN = (u'Stopped: Revit could not undo a failed step in this model. '
                 u'Use Undo, or close without saving.')
ROLLBACK_CLOSED = (u'Not done: Revit could not undo a failed step, '
                   u'so the file was closed without saving')
BORROWED = u'Not done: you have borrowed elements or worksets in this model. Sync and relinquish in your own local first'
NOT_SYNCED = u'Not synced: {0}'
IN_EDITOR = u'Not done: the family is open in the Family Editor: close it first'
STILL_HELD = u' You hold it as borrowed now: sync, or relinquish it, when you are done'


class Skip(Exception):
    """This family (or file) is left alone; the message is its Outcome."""


class RollbackFailed(Exception):
    """A rollback did not bring the model back: the model may be half changed."""
    row = None


class _Abort(Exception):
    """Stop the whole run (an open model may be half changed)."""


# =============================================================================
# RUN
# =============================================================================
class _Run(object):
    def __init__(self, app, action, progress, log):
        self.app = app
        self.action = action
        self.progress = progress
        self.log = log
        self.root = os.path.join(_documents(), BACKUP_ROOT_NAME,
                                 time.strftime('%Y-%m-%d %H.%M.%S'))
        self.stopped = False
        self.message = u''
        self._model_dirs = {}
        self._taken = set()

    def trace(self, title):
        self.log(u'{0}\n```\n{1}\n```'.format(title, traceback.format_exc()))

    def tell(self, name, index, total, text):
        try:
            getattr(self.progress, name)(index, total, text)
        except Exception:
            self.trace(u'Progress window ({0}) failed'.format(name))

    def check_stop(self):
        try:
            if self.progress.should_stop():
                self.stopped = True
        except Exception:
            self.trace(u'Progress window (should_stop) failed')
        return self.stopped

    def backup_path(self, source, file_name):
        """A free path in this run's folder for the source. Folders are made on first use."""
        folder = self._model_dirs.get(source.Key)
        if folder is None:
            stem = os.path.splitext(source.Name)[0]
            folder = _unique(self.root, _safe(stem), self._taken)
            os.makedirs(folder)
            self._model_dirs[source.Key] = folder
        return _unique(folder, file_name, self._taken)

    def backup_folder(self):
        return self.root if os.path.isdir(self.root) else None


def run(app, action, sources, rows, progress, log):
    """Clean or delete `rows`. Rows are changed in place. Never raises for one family or file."""
    ctx = _Run(app, action, progress, log)
    for row in rows:
        row.Outcome, row.OutcomeOk = u'', False      # nothing left from an earlier run
    work = _groups(sources, rows)
    for number, (source, group) in enumerate(work):
        if ctx.stopped:
            _leave(group)
            continue
        ctx.tell('set_file', number + 1, len(work), source.Name)
        try:
            _run_source(ctx, source, group)
        except _Abort:
            ctx.stopped = True
        except Exception as ex:
            ctx.trace(u'File {0} failed'.format(source.Name))
            for row in group:
                if not row.Outcome:
                    _apply(row, _upd(u'Not done: {0}'.format(first_line(ex))))
        finally:
            for row in group:
                refresh_row(row)
    return dict(backup_folder=ctx.backup_folder(), stopped=ctx.stopped, message=ctx.message)


def _groups(sources, rows):
    """[(source, rows)] in the order of `sources`, then any source only the rows know."""
    order, groups, by_key = [], {}, {}
    for src in list(sources or []) + [r.Source for r in rows]:
        if src.Key not in groups:
            order.append(src.Key)
            groups[src.Key] = []
            by_key[src.Key] = src
    for row in rows:
        groups[row.SourceKey].append(row)
    return [(by_key[k], groups[k]) for k in order if groups[k]]


def _run_source(ctx, source, group):
    if not source.CanPurge:
        return _fail_all(group, source.Block or u'Not done: this file cannot be changed')
    if source.Kind == KIND_OPEN:
        return _run_open(ctx, source, group)
    if source.Kind == KIND_RFA:
        return _run_rfa(ctx, source, group)
    if source.Kind == KIND_RVT and source.SaveHow == SAVE_BACKUP:
        return _run_saved(ctx, source, group)
    if source.Kind == KIND_RVT and source.SaveHow == SAVE_SYNC:
        return _run_synced(ctx, source, group)
    return _fail_all(group, u'Not done: no way to save this file was chosen')


# =============================================================================
# ROW RESULTS
# =============================================================================
def _upd(outcome, ok=False, changed=False, **fields):
    """Row changes; keys starting with '_' are for this module only."""
    fields.update(Outcome=outcome, OutcomeOk=ok, _changed=changed)
    return fields


def _apply(row, upd):
    for key, value in upd.items():
        if not key.startswith('_'):
            setattr(row, key, value)
    refresh_row(row)


def _apply_pending(pending):
    for row, upd in pending:
        _apply(row, upd)


def _changed(pending):
    return any(upd['_changed'] for _, upd in pending)


def _fail_all(group, text):
    for row in group:
        _apply(row, _upd(text, SizeAfter=None, Deleted=False))


def _leave(group):
    """Never reached: no outcome, the tick stays for the next run."""
    for row in group:
        _apply(row, _upd(u''))


# =============================================================================
# THE FAMILY LOOP (one open Document)
# =============================================================================
def _work(ctx, doc, source, group, deliver):
    """Run the action on each row; deliver(row, upd). RollbackFailed leaves with .row set."""
    state = None
    if ctx.action == ACT_DELETE:
        state = _DeleteState(doc)
        if state.refusal:
            for row in group:
                deliver(row, _upd(state.refusal))
            return
    for index, row in enumerate(group):
        if ctx.check_stop():
            _leave(group[index:])
            return
        ctx.tell('set_family', index + 1, len(group), row.Name)
        try:
            deliver(row, _one(ctx, doc, source, row, state))
        except RollbackFailed as ex:
            ex.row = row
            raise


def _one(ctx, doc, source, row, state):
    try:
        if ctx.action == ACT_CLEAN:
            return _clean_one(ctx, doc, source, row)
        return _delete_one(ctx, doc, source, row, state)
    except Skip as ex:
        return _upd(ex.args[0])
    except RollbackFailed:
        raise
    except Exception as ex:
        ctx.trace(u'Family {0} failed'.format(row.Name))
        return _upd(u'Failed: {0}. Nothing was changed.'.format(first_line(ex)))


def _family_for(app, doc, row):
    """The project family of the row, re-checked now. Raises Skip with the reason."""
    if doc.IsReadOnly:
        raise Skip(u'Not done: the model is read-only')
    if doc.IsModifiable:
        raise Skip(u'Not done: Revit is in the middle of another change')
    fam = doc.GetElement(row.Uid) if row.Uid else None
    if not isinstance(fam, Family):
        raise Skip(u'Not done: the family is no longer in the model')
    if fam.Name != row.Name:
        raise Skip(u'Not done: the family is now called "{0}"'.format(fam.Name))
    if fam.IsInPlace or not fam.IsEditable:
        raise Skip(u'Not done: Revit does not allow editing this family')
    _check_shared(doc, [fam.Id] + list(fam.GetFamilySymbolIds()))
    if _open_in_editor(app, fam.Name):
        raise Skip(IN_EDITOR)
    return fam


def _check_shared(doc, ids):
    if not doc.IsWorkshared:
        return
    for eid in ids:
        if WorksharingUtils.GetCheckoutStatus(doc, eid) == CheckoutStatus.OwnedByOtherUser:
            owner = WorksharingUtils.GetWorksharingTooltipInfo(doc, eid).Owner
            raise Skip(u'Not done: locked by {0}'.format(owner))
        if WorksharingUtils.GetModelUpdatesStatus(doc, eid) == ModelUpdatesStatus.UpdatedInCentral:
            raise Skip(u'Not done: changed in central since your last sync: sync first')


def _open_in_editor(app, name):
    want = name.lower()
    for d in app.Documents:
        try:
            if not d.IsFamilyDocument:
                continue
            title = d.Title.lower()
            if title.endswith(u'.rfa'):
                title = title[:-4]
            if title == want:
                return True
        except Exception:
            continue
    return False


def _edit_copy(ctx, doc, fam):
    """EditFamily, but never a document the user has open: Revit hands THAT one back, and saving
    or closing it would lose the user's edits. _open_in_editor() only knows the title."""
    before = list(ctx.app.Documents)
    fam_doc = doc.EditFamily(fam)
    if _was_open(fam_doc, before):
        raise Skip(IN_EDITOR)
    return fam_doc


def _backup_family(ctx, doc, fam, source):
    """Save a copy of the project's family. Raises Skip when that fails."""
    try:
        path = ctx.backup_path(source, _safe(fam.Name) + u'.rfa')
        fam_doc = _edit_copy(ctx, doc, fam)
        try:
            # This document now carries the backup's name: never load it.
            save_family_as(fam_doc, path)
        finally:
            _close(ctx, fam_doc)
    except Skip:
        raise
    except Exception as ex:
        ctx.trace(u'Backup of {0} failed'.format(fam.Name))
        raise Skip(u'Not done: the backup failed ({0})'.format(first_line(ex)))


# =============================================================================
# CLEAN
# =============================================================================
def _clean_one(ctx, doc, source, row):
    fam = _family_for(ctx.app, doc, row)
    _backup_family(ctx, doc, fam, source)
    temp = os.path.join(TEMP_ROOT, uuid.uuid4().hex[:12])
    fam_doc = _edit_copy(ctx, doc, fam)     # fresh: carries the family's own name
    try:
        if clean_family_doc(fam_doc) == 0:
            return _upd(ALREADY_CLEAN, True, UnusedCount=0, UnusedKinds={})
        new_fam = _load_back(ctx, doc, fam, fam_doc)
        size = _measure(ctx, fam_doc, temp, row.Name)
    finally:
        _close(ctx, fam_doc)
        _remove_folder(ctx, temp)
    return _upd(u'Cleaned', True, True, SizeAfter=size, Uid=new_fam.UniqueId,
                FamilyId=id_int(new_fam.Id), UnusedCount=0, UnusedKinds={})


def _load_back(ctx, doc, fam, fam_doc):
    """Load the cleaned family in one undo step and keep it only when nothing else changed."""
    name, old_uid, cat = fam.Name, fam.UniqueId, _cat_int(fam)
    before = snapshot(doc, fam)
    tg = TransactionGroup(doc, u'Clean family {0} -- Bainona-EG'.format(name))
    tg.Start()
    try:
        fam_doc.LoadFamily(doc, KeepProjectValues())
        new_fam = _find_loaded(doc, name, cat)
        problem = _load_problem(doc, before, new_fam, old_uid)
        if problem is None:
            assimilate(tg)
            return new_fam
    except Exception as ex:
        ctx.trace(u'Loading {0} back failed'.format(name))
        problem = u'Revit reported an error ({0})'.format(first_line(ex))
    _undo(ctx, doc, tg, old_uid)
    raise Skip(u'Not cleaned: {0}. Nothing was changed.'.format(problem))


def _load_problem(doc, before, new_fam, old_uid):
    if new_fam is None:
        return u'the family was not found after loading'
    if new_fam.UniqueId == old_uid:
        return u'Revit did not load the cleaned family'
    found = differences(before, snapshot(doc, new_fam))
    return found[0] if found else None


def _find_loaded(doc, name, cat):
    """LoadFamily gives the family a new id and UniqueId: find it by name and category."""
    for f in FilteredElementCollector(doc).OfClass(Family):
        if f.Name == name and _cat_int(f) == cat:
            return f
    return None


def _cat_int(fam):
    cat = fam.FamilyCategory
    return id_int(cat.Id) if cat is not None else None


def _measure(ctx, fam_doc, folder, name):
    """Size of the cleaned family, saved to a temp file after it was loaded. None if unknown."""
    try:
        os.makedirs(folder)
        return save_family_as(fam_doc, os.path.join(folder, _safe(name) + u'.rfa'))
    except Exception:
        ctx.trace(u'Measuring the cleaned {0} failed (the family IS cleaned)'.format(name))
        return None


# =============================================================================
# DELETE
# =============================================================================
class _DeleteState(object):
    """Asked once per model: what Revit calls unused, and what the collectors list."""

    def __init__(self, doc):
        self.refusal = _closed_worksets(doc) or _behind_central(doc)
        self.unused = None if self.refusal else unused_element_ids(doc)
        if not self.refusal and self.unused is None:
            self.refusal = u'Not done: Revit could not say what is unused in this model'
        self._listing = None

    def listing(self, doc):
        """{id: (.NET class name, owned by no view)} of every element a collector lists."""
        if self._listing is None:
            found = {}
            for coll in (FilteredElementCollector(doc).WhereElementIsNotElementType(),
                         FilteredElementCollector(doc).WhereElementIsElementType()):
                for e in coll:
                    found[id_int(e.Id)] = (e.GetType().Name, is_invalid(e.OwnerViewId))
            self._listing = found
        return self._listing

    def drop(self, ids):
        for i in ids:
            self._listing.pop(i, None)


def _closed_worksets(doc):
    if not doc.IsWorkshared:
        return None
    for ws in FilteredWorksetCollector(doc).OfKind(WorksetKind.UserWorkset):
        if not ws.IsOpen:
            return u'Not done: workset "{0}" is closed: open all worksets first'.format(ws.Name)
    return None


def _behind_central(doc):
    """Someone may have placed the family since the last sync, and this model cannot know."""
    if not doc.IsWorkshared or doc.IsDetached:
        return None
    try:
        if doc.HasAllChangesFromCentral():
            return None
    except Exception as ex:
        return u'Not done: central could not be checked for newer changes ({0})'.format(first_line(ex))
    return u'Not done: central has newer changes: use Reload Latest, then scan again'


def _in_use(doc, fam, unused):
    """Why Revit would miss this family, or None."""
    type_ids = list(fam.GetFamilySymbolIds())
    if is_purge_candidate(id_int(fam.Id), [id_int(i) for i in type_ids], unused) is not True:
        return u'Revit does not list it as unused'
    if any(_placed(doc, i) for i in type_ids):
        return u'the family is placed in the model'
    return None


def _placed(doc, type_id):
    return FilteredElementCollector(doc).WherePasses(
        FamilyInstanceFilter(doc, type_id)).GetElementCount() > 0


def _delete_one(ctx, doc, source, row, state):
    fam = _family_for(ctx.app, doc, row)
    own = set(id_int(i) for i in [fam.Id] + list(fam.GetFamilySymbolIds()))
    reason = _in_use(doc, fam, state.unused)
    if reason:
        raise Skip(KEPT.format(reason))
    _backup_family(ctx, doc, fam, source)
    listing = state.listing(doc)
    gone = _delete_family(ctx, doc, fam, own, listing)
    state.drop(gone)
    return _upd(u'Deleted', True, True, Deleted=True)


def _delete_family(ctx, doc, fam, own, listing):
    """One transaction. Returns the ids Revit deleted, or rolls back and raises Skip."""
    uid = fam.UniqueId
    t = Transaction(doc, u'Delete unused family {0} -- Bainona-EG'.format(fam.Name))
    try:
        t.Start()
        _log_failures(t)
        gone = set(id_int(i) for i in doc.Delete(fam.Id))
        # Listing was read BEFORE the delete: the deleted elements cannot be read now.
        extra = [i for i in gone - own if i in listing and listing[i] != _HELPER]
        if extra:
            raise Skip(KEPT.format(u'Revit would also delete {0} other elements'.format(len(extra))))
        doc.Regenerate()
        if doc.GetElement(uid) is not None:
            raise Skip(u'Not done: the family was still in the model after the delete')
        commit(t)
        return gone
    except Exception:
        _undo(ctx, doc, t, uid)
        raise


def _log_failures(t):
    opts = t.GetFailureHandlingOptions()
    opts.SetFailuresPreprocessor(LoggingFailuresPreprocessor())
    t.SetFailureHandlingOptions(opts)


def _undo(ctx, doc, tx, old_uid):
    """Roll back and prove it: status RolledBack and the family found by its OLD UniqueId."""
    safe_rollback(tx)
    try:
        if (tx.GetStatus() == TransactionStatus.RolledBack
                and isinstance(doc.GetElement(old_uid), Family)):
            return
    except Exception:
        ctx.trace(u'Checking the rollback failed')
    raise RollbackFailed()


# =============================================================================
# OPEN MODEL
# =============================================================================
def _run_open(ctx, source, group):
    doc = find_open_document(ctx.app, source)
    if doc is None:
        return _fail_all(group, u'Not done: the model is no longer open')
    if doc.IsLinked or doc.IsFamilyDocument:
        return _fail_all(group, u'Not done: this is not an open project model')
    held = _held_families(doc, group)

    def deliver(row, upd):
        # Undoing a step does not give back what Revit borrowed for it. Relinquishing here would
        # release the user's other elements too, so only say it.
        if not upd['_changed'] and row not in held and row in _held_families(doc, [row]):
            upd['Outcome'] += STILL_HELD
        _apply(row, upd)

    try:
        _work(ctx, doc, source, group, deliver)
    except RollbackFailed as ex:
        _apply(ex.row, _upd(ROLLBACK_OPEN))
        ctx.message = ROLLBACK_OPEN
        ctx.log(u'**{0}** Model: {1}'.format(ROLLBACK_OPEN, source.Name))
        raise _Abort()


def _held_families(doc, rows):
    """The rows whose family this user has borrowed."""
    if not doc.IsWorkshared:
        return []
    found = []
    for row in rows:
        fam = doc.GetElement(row.Uid) if row.Uid else None
        if fam is not None and (WorksharingUtils.GetCheckoutStatus(doc, fam.Id)
                                == CheckoutStatus.OwnedByCurrentUser):
            found.append(row)
    return found


# =============================================================================
# CLOSED MODEL, SAVED IN PLACE AFTER A BACKUP COPY
# =============================================================================
def _run_saved(ctx, source, group):
    reason = _recheck(ctx.app, source.Path, sync=False)
    if reason:
        return _fail_all(group, u'Not done: {0}'.format(reason))
    ok, err = backup_original_file(source.Path, ctx.backup_path(source, base_name(source.Path)))
    if not ok:
        return _fail_all(group, u'Not done: the backup copy failed ({0})'.format(err))
    before = list(ctx.app.Documents)
    doc = ctx.app.OpenDocumentFile(_model_path(source.Path), _open_options(False))
    if doc is None or doc.IsLinked or _was_open(doc, before):
        return _fail_all(group, u'Not done: the file is already open in Revit')
    try:
        _purge_and_save(ctx, doc, source, group)
    finally:
        _close(ctx, doc)


def _purge_and_save(ctx, doc, source, group):
    pending = []
    try:
        _work(ctx, doc, source, group, lambda r, u: pending.append((r, u)))
    except RollbackFailed:
        ctx.log(u'**{0}**: {1}'.format(source.Name, ROLLBACK_CLOSED))
        return _fail_all(group, ROLLBACK_CLOSED)
    if not _changed(pending):
        return _apply_pending(pending)
    try:
        opts = SaveOptions()
        opts.Compact = True
        doc.Save(opts)
    except Exception as ex:
        ctx.trace(u'Saving {0} failed'.format(source.Name))
        return _fail_all(group, u'Not saved: {0}. The backup copy is in the backup folder'.format(
            first_line(ex)))
    _apply_pending(pending)


# =============================================================================
# CLOSED CENTRAL, SYNCED THROUGH A FRESH LOCAL
# =============================================================================
def _run_synced(ctx, source, group):
    reason = _recheck(ctx.app, source.Path, sync=True)
    if reason:
        return _fail_all(group, u'Not done: {0}'.format(reason))
    doc, folder, error = _new_local(ctx, source.Path)
    if doc is None:
        return _fail_all(group, u'Not done: no local copy could be opened ({0})'.format(error))
    ours = set()        # what this run may borrow; empty = nothing was touched
    held = set()
    try:
        _purge_and_sync(ctx, doc, source, group, ours)
    finally:
        if ours:
            held = _still_held(ctx, doc, source)
        _close(ctx, doc)
        _remove_folder(ctx, folder)
        if held:
            _give_back(ctx, source, held | ours)


def _purge_and_sync(ctx, doc, source, group, ours):
    try:
        borrowed = bool(_borrowed(ctx.app, doc))
    except Exception:
        ctx.trace(u'Checking borrowed elements in {0} failed'.format(source.Name))
        borrowed = True
    if borrowed:
        return _fail_all(group, BORROWED)
    ours.update(_family_parts(doc, group))
    pending = []
    try:
        _work(ctx, doc, source, group, lambda r, u: pending.append((r, u)))
    except RollbackFailed:
        ctx.log(u'**{0}**: {1}'.format(source.Name, ROLLBACK_CLOSED))
        return _fail_all(group, ROLLBACK_CLOSED)
    if not _changed(pending):
        return _apply_pending(pending)
    reason = _why_not_sync(ctx, doc, source, ours, pending)
    if reason:
        return _fail_all(group, reason)
    try:
        doc.SynchronizeWithCentral(TransactWithCentralOptions(), _sync_options())
    except Exception as ex:
        ctx.trace(u'Sync of {0} failed'.format(source.Name))
        return _fail_all(group, NOT_SYNCED.format(first_line(ex)))
    _apply_pending(pending)


def _why_not_sync(ctx, doc, source, ours, pending):
    """Look at central once more, through a second fresh local, right before the sync.

    The first local cannot tell: Revit does not show it what the same user borrowed in another
    session since it was opened, not even after Reload Latest, and the sync would release that
    too. A family someone placed meanwhile is just as invisible to it.
    """
    fresh, folder, error = _new_local(ctx, source.Path)
    if fresh is None:
        return NOT_SYNCED.format(u'central could not be checked ({0})'.format(error))
    try:
        if _borrowed(ctx.app, fresh) - _borrowed(ctx.app, doc) - ours:
            return BORROWED
        deleted = [row for row, upd in pending if upd.get('Deleted')]
        unused = unused_element_ids(fresh) if deleted else None
        for row in deleted:
            fam = fresh.GetElement(row.Uid)
            if isinstance(fam, Family) and _in_use(fresh, fam, unused):
                return NOT_SYNCED.format(
                    u'"{0}" came into use while this ran. Scan again'.format(row.Name))
    except Exception as ex:
        ctx.trace(u'Checking {0} before the sync failed'.format(source.Name))
        return NOT_SYNCED.format(u'central could not be checked ({0})'.format(first_line(ex)))
    finally:
        _close(ctx, fresh)
        _remove_folder(ctx, folder)
    return None


def _family_parts(doc, group):
    """The ticked families as they are in central, like _borrowed(). A load replaces the
    family by a new one, so after a failed sync only these ids name what is still held."""
    found = set()
    for row in group:
        fam = doc.GetElement(row.Uid) if row.Uid else None
        if not isinstance(fam, Family):
            continue
        found.add(('w', fam.WorksetId.IntegerValue))   # workset id
        for eid in [fam.Id] + list(fam.GetFamilySymbolIds()):
            found.add(('e', id_int(eid)))
    return found


def _new_local(ctx, path):
    """(doc, folder, error): a fresh local of the central with ALL worksets open."""
    error = None
    for attempt in range(LOCAL_TRIES):
        if attempt:
            time.sleep(RETRY_PAUSE)
        folder = os.path.join(TEMP_ROOT, uuid.uuid4().hex[:12])
        try:
            os.makedirs(folder)
            local = _model_path(os.path.join(folder, base_name(path)))
            WorksharingUtils.CreateNewLocal(_model_path(path), local)
            doc = ctx.app.OpenDocumentFile(local, _open_options(True))
            if doc is not None:
                return doc, folder, None
            error = u'Revit returned no document'
        except Exception as ex:
            error = first_line(ex)
            ctx.trace(u'Local copy of {0}, try {1} of {2} failed'.format(
                base_name(path), attempt + 1, LOCAL_TRIES))
        _remove_folder(ctx, folder)
    return None, None, error


def _borrowed(app, doc):
    """Everything this user holds in the model, through any local: {('w' or 'e', id)}.

    The whole model is checked, not only the ticked families: relinquishing at the sync
    releases every element this user borrowed, so it would take away the locks behind
    unsynced work in the user's own local.
    """
    me = (app.Username or u'').lower()
    found = set()
    for ws in FilteredWorksetCollector(doc).ToWorksets():
        if me and (ws.Owner or u'').lower() == me:
            found.add(('w', ws.Id.IntegerValue))   # workset id
    for coll in (FilteredElementCollector(doc).WhereElementIsNotElementType(),
                 FilteredElementCollector(doc).WhereElementIsElementType()):
        for eid in coll.ToElementIds():
            if WorksharingUtils.GetCheckoutStatus(doc, eid) == CheckoutStatus.OwnedByCurrentUser:
                found.add(('e', id_int(eid)))
    return found


def _relinquish_options():
    # Everything, because Revit cannot release single elements. See _why_not_sync and _give_back.
    return RelinquishOptions(True)


def _sync_options():
    sync = SynchronizeWithCentralOptions()
    sync.SetRelinquishOptions(_relinquish_options())
    sync.Compact = True
    sync.SaveLocalBefore = False
    sync.SaveLocalAfter = False
    sync.Comment = SYNC_COMMENT
    return sync


def _still_held(ctx, doc, source):
    """What this local borrowed and did not give back: empty after a sync that worked."""
    try:
        return _borrowed(ctx.app, doc)
    except Exception:
        ctx.trace(u'Checking borrowed elements in {0} failed'.format(source.Name))
        return set([('?', 0)])


def _give_back(ctx, source, held):
    """Relinquish from a new local. Revit refuses it in a local with changes that were never
    synced, and only a new local shows what the user borrowed elsewhere in the meantime:
    then nothing is released, because Revit would release all of it."""
    doc, folder, _ = _new_local(ctx, source.Path)
    left = True
    if doc is not None:
        try:
            now = _borrowed(ctx.app, doc)
            if now and now <= held:
                WorksharingUtils.RelinquishOwnership(doc, _relinquish_options(),
                                                     TransactWithCentralOptions())
                now = _borrowed(ctx.app, doc)
            left = bool(now)
        except Exception:
            ctx.trace(u'Relinquish in {0} failed'.format(source.Name))
        finally:
            _close(ctx, doc)
            _remove_folder(ctx, folder)
    if left:
        ctx.log(u'**Warning:** elements may still be borrowed by you in {0}. Open a local '
                u'and use Relinquish All Mine.'.format(source.Name))


# =============================================================================
# FAMILY FILE (.rfa): CLEAN ONLY
# =============================================================================
def _run_rfa(ctx, source, group):
    if ctx.action != ACT_CLEAN:
        return _fail_all(group, u'Not done: a family file can only be cleaned')
    reason = _recheck(ctx.app, source.Path, sync=None)
    if reason:
        return _fail_all(group, u'Not done: {0}'.format(reason))
    if ctx.check_stop():
        return _leave(group)
    ctx.tell('set_family', 1, 1, group[0].Name)
    try:
        upd = _clean_rfa(ctx, source)
    except Skip as ex:
        upd = _upd(ex.args[0])
    except Exception as ex:
        ctx.trace(u'Family file {0} failed'.format(source.Name))
        upd = _upd(u'Failed: {0}. The file was not saved.'.format(first_line(ex)))
    for row in group:
        _apply(row, dict(upd))


def _clean_rfa(ctx, source):
    path = source.Path
    ok, err = backup_original_file(path, ctx.backup_path(source, base_name(path)))
    if not ok:
        raise Skip(u'Not done: the backup copy failed ({0})'.format(err))
    before_docs = list(ctx.app.Documents)
    doc = ctx.app.OpenDocumentFile(path)
    if doc is None or doc.IsLinked or _was_open(doc, before_docs):
        raise Skip(u'Not done: the file is already open in Revit')
    old_backups = list_revit_backups(path)
    try:
        if not doc.IsFamilyDocument:
            raise Skip(u'Not done: this is not a family file')
        if clean_family_doc(doc) == 0:
            return _upd(ALREADY_CLEAN, True, UnusedCount=0, UnusedKinds={})
        opts = SaveOptions()
        opts.Compact = True
        doc.Save(opts)
    finally:
        _close(ctx, doc)
    cleanup_revit_backups(path, before=old_backups)
    return _upd(u'Cleaned', True, True, SizeAfter=os.path.getsize(path),
                UnusedCount=0, UnusedKinds={})


# =============================================================================
# FILE CHECKS AND HELPERS
# =============================================================================
def _recheck(app, path, sync):
    """Why the closed file cannot be changed now, or None. sync: True / False / None (.rfa)."""
    if not path:
        return u'no file path'
    if open_state(open_paths(app), path):
        return u'the file is open in this Revit session'
    if is_server_path(path):
        return None if sync else u'a Revit Server model can only be synced'
    if not os.path.isfile(path):
        return u'file not found'
    try:
        info = BasicFileInfo.Extract(path)
        reason = version_gate(info, info.Format)
    except Exception as ex:
        return u'cannot read the file header ({0})'.format(first_line(ex))
    if reason:
        return reason
    if sync and not (info.IsWorkshared and info.IsCentral):
        return u'not a central model, so it cannot be synced'
    if sync is False and info.IsWorkshared:
        return u'workshared: it must be synced, not saved in place'
    if not os.access(path, os.W_OK):
        return u'the file is read-only'
    return None


def _model_path(path):
    return ModelPathUtils.ConvertUserVisiblePathToModelPath(path)


def _open_options(workshared):
    opts = OpenOptions()
    opts.Audit = False
    if workshared:
        opts.DetachFromCentralOption = DetachFromCentralOption.DoNotDetach
        opts.SetOpenWorksetsConfiguration(
            WorksetConfiguration(WorksetConfigurationOption.OpenAllWorksets))
    return opts


def _was_open(doc, before):
    for d in before:
        try:
            if d.Equals(doc):
                return True
        except Exception:
            continue
    return False


def _close(ctx, doc):
    try:
        doc.Close(False)
    except Exception:
        ctx.trace(u'Closing a document failed')


def _remove_folder(ctx, folder):
    if not folder or not os.path.isdir(folder):
        return
    try:
        shutil.rmtree(folder)
    except Exception as ex:
        ctx.log(u'[WARN] Could not delete the temporary folder {0}: {1}'.format(
            folder, first_line(ex)))


def _documents():
    try:
        found = Environment.GetFolderPath(Environment.SpecialFolder.MyDocuments)
        if found:
            return found
    except Exception:
        pass    # fall back to the profile folder below
    return os.path.join(os.path.expanduser('~'), 'Documents')


def _safe(name):
    """A Windows file name for any family or model name."""
    text = u''.join(u'_' if (c in u'<>:"/\\|?*' or ord(c) < 32) else c for c in (name or u''))
    text = text.rstrip(u'. ') or u'family'
    return text if name_is_safe(text) else u'_' + text


def _unique(folder, name, taken):
    """folder\\name, or 'name (2)' etc. when that is used in this run or exists on disk."""
    stem, ext = os.path.splitext(name)
    path, n = os.path.join(folder, name), 1
    while path.lower() in taken or os.path.exists(path):
        n += 1
        path = os.path.join(folder, u'{0} ({1}){2}'.format(stem, n, ext))
    taken.add(path.lower())
    return path
