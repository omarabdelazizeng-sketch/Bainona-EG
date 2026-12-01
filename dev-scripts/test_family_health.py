# -*- coding: utf-8 -*-
"""Unit tests for family_health_logic (FH-1).

Tests row model creation, duplicate name normalization, health checks,
full evaluation, filtering, Excel report generation, and performance scaling.
"""

from __future__ import print_function

import os
import shutil
import sys
import tempfile
import time
import unittest
from types import ModuleType, SimpleNamespace
from unittest.mock import patch

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
LIB = os.path.join(ROOT, 'Bainona-EG.extension', 'lib')
if LIB not in sys.path:
    sys.path.insert(0, LIB)

from bainona.family_health_logic import (
    make_family_health_row,
    normalize_family_name,
    check_no_instances,
    is_purge_candidate,
    check_unused_types,
    check_in_place,
    check_many_types,
    check_name_characters,
    check_duplicate_name,
    check_name_matches_type,
    evaluate_families_health,
    filter_health_families,
    build_health_report_sheets,
    export_health_report_to_excel,
    HealthFinding,
    SEVERITY_INFO,
    SEVERITY_WARN,
    CHECK_NO_INSTANCES,
    CHECK_UNUSED_TYPES,
    CHECK_IN_PLACE,
    CHECK_MANY_TYPES,
    CHECK_DUPLICATE_NAME,
    CHECK_NAME_CHARACTERS,
    CHECK_NAME_MATCHES_TYPE,
)
from bainona.xlsx_core import validate_xlsx_structure


class TestFamilyHealthLogic(unittest.TestCase):

    def test_make_family_health_row_defaults(self):
        row = make_family_health_row(
            id=101,
            name=u'Door Single',
            category=u'Doors',
            type_count=2,
            unused_type_count=1,
            instance_count=5,
            is_in_place=False,
            is_shared=True,
            host_kind='wall'
        )
        self.assertEqual(row['id'], 101)
        self.assertEqual(row['name'], u'Door Single')
        self.assertEqual(row['category'], u'Doors')
        self.assertEqual(row['type_count'], 2)
        self.assertEqual(row['unused_type_count'], 1)
        self.assertEqual(row['instance_count'], 5)
        self.assertIsNone(row['nested_family_count'])
        self.assertFalse(row['is_in_place'])
        self.assertTrue(row['is_shared'])
        self.assertEqual(row['host_kind'], 'wall')
        self.assertEqual(row['findings'], [])

    def test_normalize_family_name(self):
        # Base names
        self.assertEqual(normalize_family_name(u'Single-Flush'), u'single-flush')
        self.assertEqual(normalize_family_name(u'  Door   Double_Flush  '), u'door double_flush')

        # Trailing copies
        self.assertEqual(normalize_family_name(u'Single-Flush copy'), u'single-flush')
        self.assertEqual(normalize_family_name(u'Single-Flush - Copy'), u'single-flush')
        self.assertEqual(normalize_family_name(u'Single-Flush-copy'), u'single-flush')

        # Trailing parenthesized digits
        self.assertEqual(normalize_family_name(u'Single-Flush (1)'), u'single-flush')
        self.assertEqual(normalize_family_name(u'Single-Flush (2)'), u'single-flush')
        self.assertEqual(normalize_family_name(u'Single-Flush(12)'), u'single-flush')

        # Trailing digits and spaces
        self.assertEqual(normalize_family_name(u'Single-Flush 1'), u'single-flush')
        self.assertEqual(normalize_family_name(u'Single-Flush_02'), u'single-flush')
        self.assertEqual(normalize_family_name(u'Single-Flush2'), u'single-flush')

        # Chained combinations
        self.assertEqual(normalize_family_name(u'Single-Flush - Copy (2)'), u'single-flush')
        self.assertEqual(normalize_family_name(u'Single-Flush 1 copy (3)'), u'single-flush')

        # Unicode / Arabic names
        self.assertEqual(normalize_family_name(u'باب مفرد 1'), u'باب مفرد')
        self.assertEqual(normalize_family_name(u'باب مفرد (2)'), u'باب مفرد')
        self.assertEqual(normalize_family_name(u'باب مفرد copy'), u'باب مفرد')

        # Digits only fallback
        self.assertEqual(normalize_family_name(u'123'), u'123')

    def test_check_no_instances(self):
        # Only Revit-confirmed unused families get a purge warning.
        fam = {'instance_count': 0, 'purge_candidate': True}
        finding = check_no_instances(fam)
        self.assertIsNotNone(finding)
        self.assertEqual(finding.check_id, CHECK_NO_INSTANCES)
        self.assertEqual(finding.severity, SEVERITY_WARN)
        self.assertIn(u'purge candidate', finding.message)

        # > 0 instances -> None
        fam_ok = {'instance_count': 10}
        self.assertIsNone(check_no_instances(fam_ok))

    def test_check_unused_types(self):
        # Placed family with unused types -> info
        fam = {'type_count': 5, 'unused_type_count': 2, 'instance_count': 10}
        finding = check_unused_types(fam, only_placed=True)
        self.assertIsNotNone(finding)
        self.assertEqual(finding.check_id, CHECK_UNUSED_TYPES)
        self.assertEqual(finding.severity, SEVERITY_INFO)
        self.assertIn(u'2 of 5', finding.message)

        # Placed family with 0 unused types -> None
        fam_all_used = {'type_count': 3, 'unused_type_count': 0, 'instance_count': 15}
        self.assertIsNone(check_unused_types(fam_all_used, only_placed=True))

        # Unplaced family with only_placed=True -> None (handled by check_no_instances)
        fam_unplaced = {'type_count': 2, 'unused_type_count': 2, 'instance_count': 0}
        self.assertIsNone(check_unused_types(fam_unplaced, only_placed=True))

        # Unplaced family with only_placed=False -> finding
        self.assertIsNotNone(check_unused_types(fam_unplaced, only_placed=False))

    def test_check_in_place(self):
        fam_in_place = {'is_in_place': True}
        finding = check_in_place(fam_in_place)
        self.assertIsNotNone(finding)
        self.assertEqual(finding.check_id, CHECK_IN_PLACE)
        self.assertEqual(finding.severity, SEVERITY_WARN)

        fam_loadable = {'is_in_place': False}
        self.assertIsNone(check_in_place(fam_loadable))

    def test_check_many_types(self):
        # Default threshold 50
        fam_normal = {'type_count': 25}
        self.assertIsNone(check_many_types(fam_normal, max_types=50))

        fam_many = {'type_count': 51}
        finding = check_many_types(fam_many, max_types=50)
        self.assertIsNotNone(finding)
        self.assertEqual(finding.check_id, CHECK_MANY_TYPES)
        self.assertEqual(finding.severity, SEVERITY_WARN)
        self.assertIn(u'51 > 50', finding.message)

        # Custom threshold
        self.assertIsNotNone(check_many_types(fam_normal, max_types=20))

    def test_check_name_characters(self):
        # Clean ASCII
        self.assertIsNone(check_name_characters({'name': u'Door-Single_Flush'}))

        # Windows forbidden characters
        for bad_char in u'<>:"/\\|?*':
            fam_bad = {'name': u'Door{0}Type'.format(bad_char)}
            finding = check_name_characters(fam_bad)
            self.assertIsNotNone(finding, "Failed for character {0}".format(bad_char))
            self.assertEqual(finding.check_id, CHECK_NAME_CHARACTERS)
            self.assertEqual(finding.severity, SEVERITY_WARN)

        # Non-ASCII character
        fam_arabic = {'name': u'باب داخلي'}
        finding_ar = check_name_characters(fam_arabic)
        self.assertIsNotNone(finding_ar)
        self.assertEqual(finding_ar.check_id, CHECK_NAME_CHARACTERS)
        self.assertIn(u'non-ASCII', finding_ar.message)

    def test_check_duplicate_name(self):
        fam1 = {'id': 1, 'name': u'Desk Double', 'category': u'Furniture'}
        fam2 = {'id': 2, 'name': u'Desk Double (1)', 'category': u'Furniture'}
        fam3 = {'id': 3, 'name': u'Desk Double - Copy', 'category': u'Furniture'}
        fam4 = {'id': 4, 'name': u'Chair Single', 'category': u'Furniture'}

        cat_fams = [fam1, fam2, fam3, fam4]

        # fam1 matches fam2 and fam3
        f1 = check_duplicate_name(fam1, cat_fams)
        self.assertIsNotNone(f1)
        self.assertEqual(f1.check_id, CHECK_DUPLICATE_NAME)
        self.assertIn(u'Desk Double (1)', f1.message)

        # fam4 has no duplicate
        self.assertIsNone(check_duplicate_name(fam4, cat_fams))

    def test_check_name_matches_type(self):
        fam1 = {'id': 1, 'name': u'600 x 600', 'category': u'Lighting Fixtures', 'type_names': [u'Standard']}
        fam2 = {'id': 2, 'name': u'Troffer 2x2', 'category': u'Lighting Fixtures', 'type_names': [u'600 x 600', u'600 x 1200']}
        cat_fams = [fam1, fam2]

        # fam1 name is '600 x 600', which matches a type name of fam2
        f1 = check_name_matches_type(fam1, cat_fams)
        self.assertIsNotNone(f1)
        self.assertEqual(f1.check_id, CHECK_NAME_MATCHES_TYPE)
        self.assertIn(u'Troffer 2x2', f1.message)

        # fam2 name is 'Troffer 2x2', which is not a type name of fam1
        self.assertIsNone(check_name_matches_type(fam2, cat_fams))

    def test_evaluate_families_health_and_summary(self):
        families = [
            make_family_health_row(1, u'Door A', category=u'Doors', instance_count=0),
            make_family_health_row(2, u'Door B', category=u'Doors', type_count=4, unused_type_count=2, instance_count=10),
            make_family_health_row(3, u'Door B (1)', category=u'Doors', type_count=1, unused_type_count=0, instance_count=5),
            make_family_health_row(4, u'Wall InPlace', category=u'Walls', is_in_place=True, instance_count=1),
            make_family_health_row(5, u'Clean Family', category=u'Windows', type_count=2, unused_type_count=0, instance_count=8),
        ]

        evaluated, summary = evaluate_families_health(families, max_types=50)

        self.assertEqual(summary['total_families'], 5)
        # 1: no instances, 2: unused types + duplicate, 3: duplicate, 4: in-place -> 4 with problems
        self.assertEqual(summary['families_with_problems'], 4)

        by_check = summary['by_check']
        self.assertEqual(by_check[CHECK_NO_INSTANCES], 1)
        self.assertEqual(by_check[CHECK_UNUSED_TYPES], 1)
        self.assertEqual(by_check[CHECK_IN_PLACE], 1)
        self.assertEqual(by_check[CHECK_DUPLICATE_NAME], 2)

        # Category breakdown
        cat_doors = summary['by_category'][u'Doors']
        self.assertEqual(cat_doors['total'], 3)
        self.assertEqual(cat_doors['with_problems'], 3)

        cat_windows = summary['by_category'][u'Windows']
        self.assertEqual(cat_windows['total'], 1)
        self.assertEqual(cat_windows['with_problems'], 0)

        # Clean family has no findings
        self.assertFalse(evaluated[4]['has_problems'])
        self.assertEqual(evaluated[4]['findings_text'], u'')

    def test_filter_health_families(self):
        fams = [
            make_family_health_row(1, u'Door Single', category=u'Doors', instance_count=0),
            make_family_health_row(2, u'Door Double', category=u'Doors', instance_count=10),
            make_family_health_row(3, u'Window Fixed', category=u'Windows', instance_count=0),
        ]
        evaluated, summary = evaluate_families_health(fams)

        # 1. Category filter
        doors = filter_health_families(evaluated, category=u'Doors')
        self.assertEqual(len(doors), 2)

        # 2. Problems only filter
        problems = filter_health_families(evaluated, problems_only=True)
        self.assertEqual(len(problems), 2)  # Door Single and Window Fixed

        # 3. Active check filter
        no_inst = filter_health_families(evaluated, active_check=CHECK_NO_INSTANCES)
        self.assertEqual(len(no_inst), 2)

        # 4. Search text
        search_fixed = filter_health_families(evaluated, query=u'fixed')
        self.assertEqual(len(search_fixed), 1)
        self.assertEqual(search_fixed[0]['name'], u'Window Fixed')

    def test_excel_export(self):
        fams = [
            make_family_health_row(1, u'Chair 01', category=u'Furniture', instance_count=0),
            make_family_health_row(2, u'Table', category=u'Furniture', type_count=3, unused_type_count=1, instance_count=4),
        ]
        evaluated, summary = evaluate_families_health(fams)

        sheets = build_health_report_sheets(evaluated, summary, project_name=u'Tower Project', date_str=u'2026-11-22')
        self.assertEqual(len(sheets), 2)
        self.assertEqual(sheets[0].name, u'Summary')
        self.assertEqual(sheets[1].name, u'Families')

        # Verify Families sheet headers and rows
        self.assertIn(u'Family Name', sheets[1].headers)
        self.assertIn(u'Findings', sheets[1].headers)
        self.assertEqual(len(sheets[1].rows), 2)

        # Write to temporary file and validate OOXML structure
        tmp_dir = tempfile.mkdtemp()
        try:
            out_file = os.path.join(tmp_dir, 'Health_Report.xlsx')
            export_health_report_to_excel(out_file, evaluated, summary, project_name=u'Tower Project')
            self.assertTrue(os.path.isfile(out_file))
            self.assertGreater(os.path.getsize(out_file), 1000)

            is_valid, missing = validate_xlsx_structure(out_file)
            self.assertTrue(is_valid, "Invalid OOXML structure: {0}".format(missing))
        finally:
            shutil.rmtree(tmp_dir)

    def test_performance_scale(self):
        """Verify evaluation stays fast for 1,000 families."""
        fams = []
        for i in range(1000):
            cat = u'Category_{0}'.format(i % 20)
            name = u'Family_{0}_{1}'.format(cat, i)
            inst = 0 if (i % 5 == 0) else 50
            fams.append(make_family_health_row(
                id=i,
                name=name,
                category=cat,
                type_count=3,
                unused_type_count=1 if inst > 0 else 3,
                instance_count=inst,
                type_names=[u'Type A', u'Type B', u'Type C']
            ))

        start = time.time()
        evaluated, summary = evaluate_families_health(fams)
        elapsed = time.time() - start

        # Must execute in well under 1 second (typically ~0.05s)
        self.assertLess(elapsed, 1.0, "Evaluation took too long: {0:.4f}s".format(elapsed))
        self.assertEqual(summary['total_families'], 1000)
        self.assertEqual(summary['by_check'][CHECK_NO_INSTANCES], 200)



class TestPurgeDecision(unittest.TestCase):
    def test_used_unused_and_unavailable_inputs(self):
        cases = [
            (10, [11, 12], {10}, True),
            (10, [11, 12], {11, 12}, True),
            (10, [11, 12], {11}, False),
            (10, [11, 12], set(), False),
            (10, [], set(), False),
            (10, [], {10}, True),
            (10, [11], None, None),
            (10, [], None, None),
        ]
        for family_id, symbols, unused, expected in cases:
            self.assertIs(is_purge_candidate(family_id, symbols, unused), expected)

    def test_used_by_other_types_is_info_in_evaluation_and_report(self):
        row = make_family_health_row(10, 'Callout Head', type_count=2,
                                     instance_count=0, purge_candidate=False)
        rows, summary = evaluate_families_health([row])
        finding = rows[0]['findings'][0]
        self.assertEqual(finding.message, 'No placed instances (retained by Revit)')
        self.assertEqual(finding.severity, SEVERITY_INFO)
        self.assertFalse(rows[0]['has_warnings'])
        sheets = build_health_report_sheets(rows, summary)
        breakdown = next(r for r in sheets[0].rows if r[0] == 'No placed instances')
        self.assertEqual(breakdown[2], SEVERITY_INFO)
        findings_summary = next(r for r in sheets[0].rows if r[0] == 'Families with Findings')
        self.assertEqual(findings_summary[2], SEVERITY_INFO)
        self.assertEqual(sheets[1].rows[0][-2], 'Info')

    def test_unavailable_or_legacy_row_never_claims_purge_candidate(self):
        for fam in ({'instance_count': 0}, {'instance_count': 0, 'purge_candidate': None}):
            finding = check_no_instances(fam)
            self.assertEqual(finding.message, 'No placed instances (check before purging)')
            self.assertEqual(finding.severity, SEVERITY_INFO)
        self.assertIsNone(check_no_instances({'instance_count': 1, 'purge_candidate': True}))

    def test_confirmed_candidate_report_keeps_warning(self):
        row = make_family_health_row(10, 'Unused Head', instance_count=0, purge_candidate=True)
        rows, summary = evaluate_families_health([row])
        self.assertTrue(rows[0]['has_warnings'])
        sheets = build_health_report_sheets(rows, summary)
        breakdown = next(r for r in sheets[0].rows if r[0] == 'No placed instances')
        self.assertEqual(breakdown[2], SEVERITY_WARN)


class TestPurgeCollector(unittest.TestCase):
    def setUp(self):
        self.family_class = type('Family', (), {})
        self.instance_class = type('FamilyInstance', (), {})
        class ElementId(object):
            def __init__(self, value):
                self.Value = value
        self.element_id = ElementId
        class GenericHashSet(object):
            def __getitem__(self, item):
                return set

        family_class = self.family_class
        instance_class = self.instance_class
        class Collector(object):
            def __init__(self, doc):
                self.doc = doc
            def OfClass(self, cls):
                self.cls = cls
                return self
            def __iter__(self):
                if self.cls is instance_class:
                    for instance in self.doc.instances:
                        yield instance
                    if self.doc.fail_instances:
                        raise RuntimeError('instance collection failed')
                elif self.cls is family_class:
                    for family in self.doc.families:
                        yield family
                    if self.doc.fail_families:
                        raise RuntimeError('family collection failed')

        db = ModuleType('Autodesk.Revit.DB')
        db.ElementId = ElementId
        db.Family = family_class
        db.FamilyInstance = instance_class
        db.FilteredElementCollector = Collector
        db.BuiltInParameter = SimpleNamespace(FAMILY_SHARED=1, FAMILY_HOSTING_BEHAVIOR=2)
        generic = ModuleType('System.Collections.Generic')
        generic.HashSet = GenericHashSet()
        modules = {name: ModuleType(name) for name in
                   ('Autodesk', 'Autodesk.Revit', 'System', 'System.Collections')}
        modules.update({'Autodesk.Revit.DB': db, 'System.Collections.Generic': generic})
        self.modules = patch.dict(sys.modules, modules)
        self.modules.start()
        self.addCleanup(self.modules.stop)
        from bainona.family_health_collector import collect_project_families_health
        self.collect = collect_project_families_health

    def document(self, unused=None, available=True, fail_query=False):
        def family(fid, symbols):
            return SimpleNamespace(Id=self.element_id(fid), Name='Callout Head' if fid == 10 else 'View Title',
                    FamilyCategory=SimpleNamespace(Name='Annotation'), IsInPlace=False,
                    IsEditable=True, GetFamilySymbolIds=lambda: [self.element_id(s) for s in symbols],
                    get_Parameter=lambda unused: None)
        doc = SimpleNamespace(families=[family(10, [11, 12]), family(20, [21])],
                instances=[], fail_instances=False, fail_families=False, calls=0,
                GetElement=lambda eid: SimpleNamespace(Name='Standard'))
        def get_unused(categories):
            doc.calls += 1
            self.assertIsInstance(categories, set)
            self.assertEqual(len(categories), 0)
            if fail_query:
                raise RuntimeError('purge query failed')
            return [self.element_id(eid) for eid in (unused or [])]
        if available:
            doc.GetUnusedElements = get_unused
        return doc

    def test_one_query_per_audit_covers_all_families(self):
        doc = self.document(unused={11, 12})
        rows = self.collect(doc)
        self.assertEqual(doc.calls, 1)
        self.assertEqual([row['purge_candidate'] for row in rows], [True, False])
        self.assertEqual([row['instance_count'] for row in rows], [0, 0])

    def test_empty_unused_result_is_known_used(self):
        doc = self.document(unused=set())
        rows = self.collect(doc)
        self.assertTrue(all(row['purge_candidate'] is False for row in rows))

    def test_missing_api_and_query_failure_remain_unknown(self):
        for doc in (self.document(available=False), self.document(fail_query=True)):
            rows, summary = evaluate_families_health(self.collect(doc))
            self.assertTrue(all(row['purge_candidate'] is None for row in rows))
            self.assertTrue(all(not row['has_warnings'] for row in rows))
            self.assertTrue(all('check before purging' in row['findings_text'] for row in rows))

    def test_partial_unused_result_is_discarded_on_failure(self):
        doc = self.document()
        def broken(categories):
            yield self.element_id(10)
            raise RuntimeError('purge enumeration failed')
        doc.GetUnusedElements = broken
        rows = self.collect(doc)
        self.assertTrue(all(row['purge_candidate'] is None for row in rows))

    def test_instance_and_family_collector_failures_still_surface(self):
        for flag in ('fail_instances', 'fail_families'):
            doc = self.document(unused={10, 20})
            setattr(doc, flag, True)
            doc.instances = [SimpleNamespace(GetTypeId=lambda: self.element_id(11))]
            with self.assertRaisesRegex(RuntimeError, 'collection failed'):
                self.collect(doc)


class TestUnreadablePlaceholder(unittest.TestCase):
    def test_placeholder_row_is_shown_but_never_judged(self):
        ph = make_family_health_row(id=-1, name=u'(2 families could not be read)', category=u'(unreadable)',
                                    instance_count=None, type_names=[])
        fams, summary = evaluate_families_health([ph])
        self.assertEqual(fams[0]['findings'], [])
        self.assertTrue(fams[0]['has_problems'])
        self.assertEqual(summary['by_check'][CHECK_NO_INSTANCES], 0)


if __name__ == '__main__':
    unittest.main()
