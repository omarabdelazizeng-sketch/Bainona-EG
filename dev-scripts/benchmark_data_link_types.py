#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Opt-in CPython benchmark; fake API costs exclude live GetValidTypes time.

The frozen pre-optimization functions also serve as the equivalence oracle.
Run directly; deliberately excluded from run_checks (no timing-based CI tests).
"""
import cProfile
import io
import os
import pstats
import statistics
import sys
import time
import unicodedata

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_data_link_collect as f
from bainona import data_link_collect as collect
from bainona import data_link_logic as logic


def synthetic_records(count=5000):
    records = [(u'باب' if i % 3 else u'Door', u'D{0:04d}'.format(i // 2), str(10000 + i))
               for i in range(count)]
    # Duplicate names, Arabic digits, literal suffixes and multi-round collisions.
    records[:8] = [(u'باب', u'نوع ٢', '10000'), (u'باب', u'نوع ٢', '10001'),
                   (u'باب', u'نوع ٢ [10000]', '10002'),
                   (u'باب', u'نوع ٢ [10000] [10000]', '10003'),
                   (u'باب', u'نوع 02', '10004'), (u'باب', u'نوع 2', '10005'),
                   (u'', u'', '10006'), (u'', u'', '10007')]
    return records


def legacy_digit_chunk(part):
    if part and logic._DIGIT_SPLIT.match(part):
        try:
            return (1, int(u''.join(str(unicodedata.decimal(ch)) for ch in part)))
        except (TypeError, ValueError):
            pass
    return (0, part)


def legacy_natural_key(value):
    return tuple(legacy_digit_chunk(part) for part in logic._DIGIT_SPLIT.split(logic._fold(value)))


def legacy_type_choices(records):
    names = dict((logic._text(tid), u'{0} : {1}'.format(family, name))
                 for family, name, tid in records)
    labels = dict(names)
    while True:
        counts = {}
        for label in labels.values():
            counts[label] = counts.get(label, 0) + 1
        duplicates = [tid for tid in labels if counts[labels[tid]] > 1]
        if not duplicates:
            break
        for tid in duplicates:
            labels[tid] += u' [{0}]'.format(tid)
    ordered = sorted(labels, key=lambda tid: (legacy_natural_key(labels[tid]), labels[tid], int(tid)))
    return ([(labels[tid], tid) for tid in ordered], [(names[tid], tid) for tid in ordered])


def legacy_type_cell(doc, element, catalogue, names, by_id=None):
    from Autodesk.Revit import DB
    is_type = isinstance(element, DB.ElementType)
    tid = element.Id if is_type else element.GetTypeId()
    valid, reason = [], u''
    if not is_type:
        try:
            valid = [collect._id_text(eid) for eid in element.GetValidTypes()]
        except Exception as ex:
            reason = u'Cannot read valid types: {0}'.format(ex)
    if getattr(doc, 'IsLinked', False):
        reason = u'Linked element'
    elif is_type:
        reason = u'Types-mode row cannot change type'
    elif f.ids.id_int(getattr(element, 'GroupId', None)) not in (None, -1):
        reason = u'Group member cannot change type'
    elif getattr(doc, 'IsWorkshared', False) and DB.WorksharingUtils.GetCheckoutStatus(doc, element.Id) == DB.CheckoutStatus.OwnedByOtherUser:
        reason = u'Owned by another user'
    elif not valid and not reason:
        reason = u'No valid types for this element'
    raw = collect._id_text(tid)
    by_id = by_id if by_id is not None else dict((cid, name) for name, cid in catalogue)
    choices = [(by_id[cid], cid) for cid in set(valid) if cid in by_id]
    choices.sort(key=lambda item: (legacy_natural_key(item[0]), item[0]))
    return dict(raw=raw, display=by_id.get(raw, u''), has_value=f.ids.id_int(tid) not in (None, -1),
                storage='ElementId', editable=not bool(reason), reason=reason, can_clear=False,
                valid_type_ids=valid, choices=choices, catalogue=catalogue, type_names=names)


def fixture(records, rows=129):
    category = f.Category(-2000023, 'Doors')
    types = [f.ElementType(int(tid), category, name=name, family=family) for family, name, tid in records]
    valid = [typ.Id for typ in types]
    elements = [f.Element(i + 1, category, int(records[0][2])) for i in range(rows)]
    for element in elements:
        element.GetValidTypes = lambda: valid
    return f.Document(types + elements), elements


def measured(call, repeats=5):
    samples = []
    for unused in range(repeats):
        start = time.perf_counter()
        call()
        samples.append(time.perf_counter() - start)
    return statistics.median(samples)


def main():
    case = f.CollectorTests()
    case.setUp()
    try:
        records = synthetic_records()
        doc, elements = fixture(records)
        catalogue, names = legacy_type_choices(records)
        by_id = dict((tid, label) for label, tid in catalogue)
        before = measured(lambda: legacy_type_choices(records))
        before_cells = measured(lambda: [legacy_type_cell(doc, e, catalogue, names, by_id) for e in elements], 3)
        sort_keys = {}
        after = measured(lambda: logic.type_choices(records, sort_keys))
        def new_cells():
            cache = {}
            return [collect.type_cell(doc, e, catalogue, names, by_id, sort_keys, cache) for e in elements]
        after_cells = measured(new_cells, 3)
        def legacy_catalogue():
            from Autodesk.Revit import DB
            return legacy_type_choices([(collect._text(typ.FamilyName), collect._name(typ), collect._id_text(typ.Id))
                                        for typ in DB.FilteredElementCollector(doc).WhereElementIsElementType()])
        catalogue_before = measured(legacy_catalogue)
        catalogue_after = measured(lambda: collect.type_catalogue(doc))
        sys.stdout.write('CPython {0}; 5000 types, 129 rows; medians; fake API\n'.format(sys.version.split()[0]))
        sys.stdout.write('type_choices: {0:.6f} s -> {1:.6f} s\n'.format(before, after))
        sys.stdout.write('type_cell: {0:.3f} ms/row -> {1:.3f} ms/row (includes first cache miss)\n'.format(
            before_cells * 1000 / len(elements), after_cells * 1000 / len(elements)))
        sys.stdout.write('type_catalogue (fake API): {0:.6f} s -> {1:.6f} s\n'.format(catalogue_before, catalogue_after))
        for name, call in (('before', lambda: legacy_type_choices(records)),
                           ('after', lambda: logic.type_choices(records))):
            profile = cProfile.Profile()
            profile.runcall(call)
            stream = io.StringIO()
            pstats.Stats(profile, stream=stream).sort_stats('cumulative').print_stats(10)
            sys.stdout.write(name + '\n' + stream.getvalue())
        return 0 if catalogue_after < 0.5 and after_cells / len(elements) < 0.002 else 1
    finally:
        case.doCleanups()


if __name__ == '__main__':
    sys.exit(main())
