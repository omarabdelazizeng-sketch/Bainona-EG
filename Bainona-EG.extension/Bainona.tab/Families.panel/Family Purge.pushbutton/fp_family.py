# -*- coding: utf-8 -*-
# fp_family.py -- what Family Purge does INSIDE one family, and how it proves the project survived.
# Author: Omar Abdelaziz
#
# Shared by fp_scan.py (on throwaway copies) and fp_purge.py (for real).
# Proven in Revit 2024.2 on the Snowdon sample, 28.12.2026:
#   - Document.GetUnusedElements works in a family document; deleting makes more unused, so repeat.
#   - LoadFamily gives the Family element a NEW id and UniqueId. Types and instances keep theirs.
#   - LoadFamily may sit inside a TransactionGroup, and rolling the group back restores everything.
#   - EditFamily refuses inside a TransactionGroup: open the family first, then start the group.
#   - SaveAs with Compact=True is slower and gives a slightly LARGER file for a family.
#   - Revit leaves about 45 KB of default materials and text types in every family.
import os

from System import EventHandler
from System.Collections.Generic import List
from Autodesk.Revit.DB import (
    BuiltInParameter, Category, Dimension, Element, ElementId, Family, FamilyInstance, FamilySource, FamilySymbol,
    DocumentValidation, FailureProcessingResult, FailureSeverity, FilteredElementCollector, IFailuresPreprocessor,
    IFamilyLoadOptions, IndependentTag, SaveAsOptions, StorageType, Transaction)
from Autodesk.Revit.DB.Events import FailuresProcessingEventArgs

from bainona.family_health_collector import unused_element_ids
from bainona.ids import id_int, make_id
from bainona.transactions import commit, safe_rollback

MAX_PASSES = 5
SAMPLE_INSTANCES = 300      # placements whose values are compared one by one; ids are compared for all

# Revit class name -> words used in "6 nested families, 22 materials".
_KIND_WORDS = {
    'Family': u'nested families',
    'FamilySymbol': u'nested family types',
    'AnnotationSymbolType': u'nested family types',
    'Material': u'materials',
    'TextNoteType': u'text types',
    'DimensionType': u'dimension types',
    'FilledRegionType': u'filled region types',
    'FillPatternElement': u'fill patterns',
    'LinePatternElement': u'line patterns',
    'ImageType': u'images',
    'CADLinkType': u'CAD imports',
    'AppearanceAssetElement': u'material appearances',
}
_OTHER = u'other types'


class UnknownUnused(Exception):
    """Revit could not say what is unused. Never treat that as 'nothing is used'."""


class ProtectedLost(Exception):
    """A clean removed a nested type that a Family Type parameter can choose."""


class RollBackOnError(IFailuresPreprocessor):
    """Any error rolls the transaction back. Warnings pass."""

    def PreprocessFailures(self, fa):  # noqa: N802
        if any(msg.GetSeverity() != FailureSeverity.Warning for msg in fa.GetFailureMessages()):
            return FailureProcessingResult.ProceedWithRollBack
        return FailureProcessingResult.Continue


def roll_back_on_error(t):
    """Call right after t.Start(). Left to Revit, an error in a file opened by code hangs Revit."""
    opts = t.GetFailureHandlingOptions()
    opts.SetFailuresPreprocessor(RollBackOnError())
    # Without these two, rolling back after an error waits forever for a dialog nobody can see.
    opts.SetClearAfterRollback(True)
    opts.SetForcedModalHandling(False)
    t.SetFailureHandlingOptions(opts)


class QuietWarnings(object):
    """`with QuietWarnings(app) as quiet:` -- Revit warnings raised inside do not open a window.

    EditFamily and opening a model run Revit's OWN transactions, so a preprocessor never sees them.
    Their warnings open a window that waits for a click and stops the scan at that family: a
    family with odd constraints, a model whose links are missing. Only the window is skipped; Revit
    keeps the warnings it stores in the model. Errors are left to Revit.
    """

    def __init__(self, app):
        self.app = app
        self.seen = {}          # {(document title, warning text): times}
        self._handler = EventHandler[FailuresProcessingEventArgs](self._on_failures)

    def __enter__(self):
        self.app.FailuresProcessing += self._handler
        return self

    def __exit__(self, *exc):
        self.app.FailuresProcessing -= self._handler
        return False

    def _on_failures(self, sender, args):
        # An exception must not leave this method (Revit is calling), and a warning that cannot be
        # read must still be deleted, or its window opens.
        fa = args.GetFailuresAccessor()
        try:
            title = fa.GetDocument().Title
            for msg in fa.GetFailureMessages(FailureSeverity.Warning):
                self._count(title, msg.GetDescriptionText())
        except Exception as ex:
            self._count(u'Family Purge', u'a Revit warning could not be read: ' + ex.GetType().Name)
        try:
            fa.DeleteAllWarnings()
        except Exception as ex:
            self._count(u'Family Purge', u'a Revit warning could not be skipped: ' + ex.GetType().Name)

    def _count(self, title, text):
        self.seen[(title, text)] = self.seen.get((title, text), 0) + 1


class KeepProjectValues(IFamilyLoadOptions):
    """Load back over the project's family: project values win, shared nested families stay the project's."""

    def OnFamilyFound(self, family_in_use, overwrite):  # noqa: N802
        overwrite.Value = False
        return True

    def OnSharedFamilyFound(self, shared_family, family_in_use, source, overwrite):  # noqa: N802
        source.Value = FamilySource.Project
        overwrite.Value = False
        return True


# =============================================================================
# UNUSED CONTENT
# =============================================================================
def _choice_categories(fam_doc):
    """Category ids that a Family Type parameter of this family can choose from."""
    found = set()
    for p in fam_doc.FamilyManager.Parameters:
        if p.StorageType != StorageType.ElementId:
            continue
        spec = p.Definition.GetDataType()
        if Category.IsBuiltInCategory(spec):
            found.add(int(Category.GetBuiltInCategory(spec)))
    return found


def _choices(fam_doc, cats):
    """Ids of nested families and types in those categories."""
    keep = set()
    if not cats:
        return keep
    for cls in (Family, FamilySymbol):
        for e in FilteredElementCollector(fam_doc).OfClass(cls):
            cat = e.FamilyCategory if cls is Family else e.Category
            if cat is not None and id_int(cat.Id) in cats:
                keep.add(id_int(e.Id))
    return keep


def removable_ids(fam_doc, keep=None):
    """Unused ids (ints), without the nested types a Family Type parameter can choose.

    Revit also lists a few elements it refuses to delete. One of them in the batch makes
    Delete() refuse the whole batch, so they are left out here.
    """
    ids = unused_element_ids(fam_doc)
    if ids is None:
        raise UnknownUnused('Revit could not list the unused content.')
    if keep is None:
        keep = _choices(fam_doc, _choice_categories(fam_doc))
    return set(i for i in ids - keep if DocumentValidation.CanDeleteElement(fam_doc, make_id(i)))


def kinds_of(fam_doc, ids):
    """{plural words: count} for the detail line."""
    found = {}
    for i in ids:
        e = fam_doc.GetElement(make_id(i))
        if e is None:
            continue
        words = _KIND_WORDS.get(e.GetType().Name, _OTHER)
        found[words] = found.get(words, 0) + 1
    return found


def clean_family_doc(fam_doc):
    """Delete unused content, repeating while deleting frees more. Returns how many elements Revit removed.

    One transaction. Rolls back and raises when anything goes wrong; the family is then unchanged.
    """
    keep = _choices(fam_doc, _choice_categories(fam_doc))
    if not removable_ids(fam_doc, keep):
        return 0
    removed = 0
    t = Transaction(fam_doc, 'Clean family -- Bainona-EG')
    try:
        t.Start()
        roll_back_on_error(t)
        for _ in range(MAX_PASSES):
            ids = removable_ids(fam_doc, keep)
            if not ids:
                break
            batch = List[ElementId]()
            for i in ids:
                batch.Add(make_id(i))
            removed += fam_doc.Delete(batch).Count
            fam_doc.Regenerate()
        if any(fam_doc.GetElement(make_id(i)) is None for i in keep):
            raise ProtectedLost('Cleaning would remove a type that a Family Type parameter can choose.')
        commit(t)
    except Exception:
        safe_rollback(t)
        raise
    return removed


def save_family_as(fam_doc, path):
    """Save under a new name and return the size in bytes. The document then carries THAT name,
    so never load it back into a project afterwards."""
    opts = SaveAsOptions()
    opts.OverwriteExistingFile = True
    opts.MaximumBackups = 1
    fam_doc.SaveAs(path, opts)
    return os.path.getsize(path)


# =============================================================================
# DID THE PROJECT SURVIVE?
# =============================================================================
# "Edited by" is filled in by the checkout itself, so in a workshared model it always changes.
_NOT_CONTENT = frozenset([int(BuiltInParameter.EDITED_BY)])
# A loaded family gets a new family workset with a new number, so worksets are compared by name.
_WORKSET = int(BuiltInParameter.ELEM_PARTITION_PARAM)
# Revit measures these again from the solid at every load, also when nothing was cleaned: a light's volume
# went from 1.8320458 to 1.8320464. Only a relative difference says something about them.
_MEASURED = frozenset([int(BuiltInParameter.HOST_VOLUME_COMPUTED), int(BuiltInParameter.HOST_AREA_COMPUTED)])
_CLOSE_VALUE = 1e-9         # any other parameter, in Revit's internal units: some real values are tiny
_CLOSE_BOX = 1e-6           # feet
_CLOSE_MEASURED = 1e-5      # part of the value


def _values(element):
    found = {}
    for p in element.Parameters:
        if id_int(p.Id) in _NOT_CONTENT:
            continue
        kind = p.StorageType
        if id_int(p.Id) == _WORKSET:
            value = p.AsValueString()
        elif kind == StorageType.Double:
            value = p.AsDouble()
        elif kind == StorageType.Integer:
            value = p.AsInteger()
        elif kind == StorageType.String:
            value = p.AsString()
        elif kind == StorageType.ElementId:
            value = id_int(p.AsElementId())
        else:
            continue
        found[id_int(p.Id)] = value
    return found


def _box(element):
    b = element.get_BoundingBox(None)
    if b is None:
        return None
    return (b.Min.X, b.Min.Y, b.Min.Z, b.Max.X, b.Max.Y, b.Max.Z)


def _same_value(pid, a, b):
    if a == b:
        return True
    if not (isinstance(a, float) and isinstance(b, float)):
        return False
    room = _CLOSE_MEASURED * max(abs(a), abs(b)) if pid in _MEASURED else _CLOSE_VALUE
    return abs(a - b) <= room


def _same_element(old, new):
    """(type name or box, {parameter id: value}) of one element before and after."""
    if new is None:
        return False
    head, was = old
    head2, now = new
    if isinstance(head, tuple) and isinstance(head2, tuple):
        if not all(x == y or abs(x - y) <= _CLOSE_BOX for x, y in zip(head, head2)):
            return False
    elif head != head2:
        return False
    return set(was) == set(now) and all(_same_value(pid, was[pid], now[pid]) for pid in was)


def _all_same(before, after):
    return set(before) == set(after) and all(_same_element(before[i], after[i]) for i in before)


def _count(doc, cls):
    return FilteredElementCollector(doc).OfClass(cls).GetElementCount()


def snapshot(doc, family):
    """Everything that must be the same after loading the cleaned family back."""
    type_ids = [id_int(s) for s in family.GetFamilySymbolIds()]
    types = {}
    for i in type_ids:
        e = doc.GetElement(make_id(i))
        types[i] = (Element.Name.__get__(e), _values(e))
    wanted = set(type_ids)
    placed = {}
    for e in FilteredElementCollector(doc).OfClass(FamilyInstance):
        type_id = id_int(e.GetTypeId())
        if type_id in wanted:
            host = id_int(e.Host.Id) if e.Host is not None else None
            placed[id_int(e.Id)] = (type_id, host)
    sample = {}
    for i in sorted(placed)[:SAMPLE_INSTANCES]:
        e = doc.GetElement(make_id(i))
        sample[i] = (_box(e), _values(e))
    totals = {
        u'placed families': _count(doc, FamilyInstance),
        u'dimensions': _count(doc, Dimension),
        u'tags': _count(doc, IndependentTag),
        u'warnings': doc.GetWarnings().Count,
    }
    return {'name': family.Name, 'types': types, 'placed': placed, 'sample': sample, 'totals': totals}


def _first_change(before, after):
    """' (element 12, parameter -34)' of the first difference, so a report can be traced."""
    for i in sorted(before):
        if _same_element(before[i], after.get(i)):
            continue
        old, new = before[i][1], after.get(i, (None, {}))[1]
        for pid in sorted(set(old) | set(new)):
            if pid not in old or pid not in new or not _same_value(pid, old[pid], new[pid]):
                return u' (element {0}, parameter {1})'.format(i, pid)
        return u' (element {0})'.format(i)
    return u''


def differences(before, after):
    """[] when nothing changed, else short texts for the report. New warnings count as a change."""
    out = []
    if before['name'] != after['name']:
        out.append(u'the family name changed')
    if set(before['types']) != set(after['types']):
        out.append(u'the list of types changed')
    elif not _all_same(before['types'], after['types']):
        out.append(u'values of a type changed' + _first_change(before['types'], after['types']))
    if before['placed'] != after['placed']:
        out.append(u'placed families changed')
    elif not _all_same(before['sample'], after['sample']):
        out.append(u'position or values of a placed family changed'
                   + _first_change(before['sample'], after['sample']))
    for what in sorted(before['totals']):
        a, b = before['totals'][what], after['totals'][what]
        if (b > a) if what == u'warnings' else (a != b):
            out.append(u'{0}: {1} before, {2} after'.format(what, a, b))
    return out
