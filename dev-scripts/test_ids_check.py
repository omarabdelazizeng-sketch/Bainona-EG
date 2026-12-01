# -*- coding: utf-8 -*-
"""Tests for Sheet Studio P10 IDS check module and export wiring."""
import copy
import io
import json
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
LIB = os.path.join(ROOT, 'Bainona-EG.extension', 'lib')
if LIB not in sys.path:
    sys.path.insert(0, LIB)

from bainona.ids_check import (
    find_runtime,
    run_check,
    summarize,
    write_ids_report,
    _execute_process,
    DEFAULT_RUNTIME_PATH,
)
from bainona.ids_worker import check_ids_v1_subset
from bainona.xlsx_core import read_workbook
from bainona.export_profiles import (
    default_profile,
    load_profile,
    save_profile,
    normalize_profile,
)
from bainona.sheet_export import (
    _ids_post_process,
    STATE_EXPORTED,
    STATE_FAILED,
)
from bainona.export_model import ExportJob, OutputFileRecord


class TestIdsCheck(unittest.TestCase):

    def setUp(self):
        self.tmp_dir = tempfile.mkdtemp(prefix='ids_test_')

    def tearDown(self):
        try:
            shutil.rmtree(self.tmp_dir)
        except Exception:
            pass

    def test_fixture_result_json_to_report(self):
        """Fixture result-JSON produces expected sheets and rows in Excel report."""
        fixture = {
            'ifc_path': os.path.join(self.tmp_dir, 'Building.ifc'),
            'ifc_sha256': '11112222333344445555666677778888',
            'ifc_schema': 'IFC4',
            'ids_path': os.path.join(self.tmp_dir, 'BuildingRules.ids'),
            'ids_sha256': 'aaaabbbbccccddddeeeeffff00001111',
            'ifcopenshell_version': '0.9.0',
            'ifctester_version': '0.1.0',
            'seconds': 2.45,
            'status': 'completed',
            'ok': True,
            'specifications': [
                {
                    'name': 'Exterior Wall Fire Rating',
                    'applicability': 'IFCWALL',
                    'status': 'pass',
                    'unsupported_reason': None,
                    'failures': [],
                },
                {
                    'name': 'Load Bearing Wall Thickness',
                    'applicability': 'IFCWALL',
                    'status': 'fail',
                    'unsupported_reason': None,
                    'failures': [
                        {
                            'facet': 'Property Pset_WallCommon.Width',
                            'expected': '200 mm',
                            'actual': '150 mm',
                            'global_id': '3abc1234',
                            'step_id': '#456',
                            'entity_type': 'IfcWallStandardCase',
                        }
                    ],
                },
                {
                    'name': 'Window Glazing',
                    'applicability': 'IFCWINDOW',
                    'status': 'not-applicable',
                    'unsupported_reason': None,
                    'failures': [],
                },
            ],
            'ids_invalid': None,
            'unsupported': [],
        }

        xlsx_path = os.path.join(self.tmp_dir, 'Building IDS report.xlsx')
        write_ids_report(fixture, xlsx_path)
        self.assertTrue(os.path.isfile(xlsx_path))

        wb = read_workbook(xlsx_path)
        self.assertIn('Summary', wb)
        self.assertIn('Failures', wb)
        self.assertIn('Specifications', wb)

        # Check Summary sheet rows
        summary_dict = dict(wb['Summary'][1:])  # Skip header row [Property, Value]
        self.assertEqual(summary_dict.get('IFC Schema'), 'IFC4')
        self.assertEqual(summary_dict.get('Specifications Passed'), '1')
        self.assertEqual(summary_dict.get('Specifications Failed'), '1')
        self.assertEqual(summary_dict.get('Specifications Not Applicable'), '1')
        self.assertEqual(summary_dict.get('Specifications Unsupported'), '0')
        self.assertEqual(summary_dict.get('Status Summary'), 'IDS: 1 passed, 1 failed')

        # Check Failures sheet
        fail_rows = wb['Failures']
        self.assertEqual(fail_rows[0], ['Specification', 'Facet', 'Expected', 'Actual / Reason', 'GlobalId', 'STEP ID', 'Entity Type'])
        self.assertEqual(len(fail_rows), 2)  # Header + 1 failure
        self.assertEqual(fail_rows[1][0], 'Load Bearing Wall Thickness')
        self.assertEqual(fail_rows[1][1], 'Property Pset_WallCommon.Width')
        self.assertEqual(fail_rows[1][2], '200 mm')
        self.assertEqual(fail_rows[1][3], '150 mm')
        self.assertEqual(fail_rows[1][4], '3abc1234')
        self.assertEqual(fail_rows[1][5], '#456')
        self.assertEqual(fail_rows[1][6], 'IfcWallStandardCase')

        # Check Specifications sheet
        spec_rows = wb['Specifications']
        self.assertEqual(spec_rows[0], ['Specification', 'Status', 'Applicability', 'Failures Count', 'Notes'])
        self.assertEqual(len(spec_rows), 4)  # Header + 3 specs
        self.assertEqual(spec_rows[1][0], 'Exterior Wall Fire Rating')
        self.assertEqual(spec_rows[1][1], 'pass')
        self.assertEqual(spec_rows[2][0], 'Load Bearing Wall Thickness')
        self.assertEqual(spec_rows[2][1], 'fail')
        self.assertEqual(spec_rows[2][3], '1')  # 1 failure
        self.assertEqual(spec_rows[3][0], 'Window Glazing')
        self.assertEqual(spec_rows[3][1], 'not-applicable')

    def test_invalid_ids_path(self):
        """Invalid IDS XML file reports invalid_ids status and clear message."""
        bad_ids = os.path.join(self.tmp_dir, 'malformed.ids')
        with io.open(bad_ids, 'w', encoding='utf-8') as f:
            f.write(u"<ids><unclosed_tag>")

        is_valid, err, unsupported = check_ids_v1_subset(bad_ids)
        self.assertFalse(is_valid)
        self.assertIn("XML parse error", err)

        # Summarize test
        invalid_result = {
            'ok': False,
            'status': 'invalid_ids',
            'ids_invalid': 'XML syntax error at line 1',
        }
        self.assertEqual(summarize(invalid_result), "IDS: invalid IDS file (XML syntax error at line 1)")

    def test_unsupported_features_path(self):
        """IDS specifications using facets outside claimed v1 subset are marked unsupported."""
        # 1. Non-entity applicability
        ids_non_entity = os.path.join(self.tmp_dir, 'unsupported_app.ids')
        xml_content = (
            u'<ids xmlns="http://standards.buildingsmart.org/IDS">'
            u'  <specification name="PropAppSpec">'
            u'    <applicability><property><name><simpleValue>Pset</simpleValue></name></property></applicability>'
            u'    <requirements><entity><name><simpleValue>IFCWALL</simpleValue></name></entity></requirements>'
            u'  </specification>'
            u'</ids>'
        )
        with io.open(ids_non_entity, 'w', encoding='utf-8') as f:
            f.write(xml_content)

        is_valid, err, unsupported = check_ids_v1_subset(ids_non_entity)
        self.assertTrue(is_valid)
        self.assertIn('PropAppSpec', unsupported)
        self.assertIn('Applicability facet <property> is outside claimed v1 subset', unsupported['PropAppSpec'])

        # 2. Material requirement facet
        ids_mat = os.path.join(self.tmp_dir, 'unsupported_mat.ids')
        xml_mat = (
            u'<ids xmlns="http://standards.buildingsmart.org/IDS">'
            u'  <specification name="MaterialSpec">'
            u'    <applicability><entity><name><simpleValue>IFCWALL</simpleValue></name></entity></applicability>'
            u'    <requirements><material><value><simpleValue>Concrete</simpleValue></value></material></requirements>'
            u'  </specification>'
            u'</ids>'
        )
        with io.open(ids_mat, 'w', encoding='utf-8') as f:
            f.write(xml_mat)

        is_valid, err, unsupported = check_ids_v1_subset(ids_mat)
        self.assertTrue(is_valid)
        self.assertIn('MaterialSpec', unsupported)
        self.assertIn('Requirement facet <material> is outside claimed v1 subset', unsupported['MaterialSpec'])

        # 3. Regex pattern restriction
        ids_pattern = os.path.join(self.tmp_dir, 'unsupported_pattern.ids')
        xml_pat = (
            u'<ids xmlns="http://standards.buildingsmart.org/IDS">'
            u'  <specification name="PatternSpec">'
            u'    <applicability><entity><name><simpleValue>IFCWALL</simpleValue></name></entity></applicability>'
            u'    <requirements><property><propertySet><simpleValue>Pset</simpleValue></propertySet>'
            u'      <baseName><simpleValue>Code</simpleValue></baseName>'
            u'      <restriction base="xs:string"><pattern value="[A-Z]+"/></restriction>'
            u'    </property></requirements>'
            u'  </specification>'
            u'</ids>'
        )
        with io.open(ids_pattern, 'w', encoding='utf-8') as f:
            f.write(xml_pat)

        is_valid, err, unsupported = check_ids_v1_subset(ids_pattern)
        self.assertTrue(is_valid)
        self.assertIn('PatternSpec', unsupported)
        self.assertIn('Value restriction <pattern> is outside claimed v1 subset', unsupported['PatternSpec'])

        # Summarize test with unsupported
        unsupported_result = {
            'ok': True,
            'status': 'completed',
            'specifications': [
                {'name': 'S1', 'status': 'pass'},
                {'name': 'S2', 'status': 'fail'},
                {'name': 'S3', 'status': 'unsupported'},
            ],
            'unsupported': ['S3: material facet'],
        }
        self.assertEqual(summarize(unsupported_result), "IDS: 1 passed, 1 failed, 1 unsupported")

    def test_not_run_path(self):
        """Missing runtime reports not_run status with installation instruction."""
        # When runtime is absent
        dummy_ifc = os.path.join(self.tmp_dir, 'model.ifc')
        dummy_ids = os.path.join(self.tmp_dir, 'rules.ids')
        with open(dummy_ifc, 'w') as f:
            f.write("ISO-10303-21;")
        with open(dummy_ids, 'w') as f:
            f.write("<ids/>")

        # Explicitly pass non-existent runtime
        res = run_check(dummy_ifc, dummy_ids, runtime=os.path.join(self.tmp_dir, 'no_python.exe'))
        self.assertFalse(res['ok'])
        self.assertEqual(res['status'], 'not_run')
        self.assertIn('IDS checker not installed:', res['reason'])
        self.assertTrue(summarize(res).startswith('IDS: not run (IDS checker not installed:'))

    def test_timeout_path(self):
        """Worker exceeding timeout is killed and reports timeout reason."""
        dummy_ifc = os.path.join(self.tmp_dir, 'model.ifc')
        dummy_ids = os.path.join(self.tmp_dir, 'rules.ids')
        with open(dummy_ifc, 'w') as f:
            f.write("ISO-10303-21;")
        with open(dummy_ids, 'w') as f:
            f.write("<ids/>")

        # Create a fake worker script that sleeps
        fake_worker = os.path.join(self.tmp_dir, 'fake_worker.py')
        with open(fake_worker, 'w') as f:
            f.write("import time\ntime.sleep(10)\n")

        # Run process directly through _execute_process with 1s timeout
        res = _execute_process([sys.executable, fake_worker], timeout_s=1)
        self.assertFalse(res['ok'])
        self.assertTrue(res.get('timed_out'))
        self.assertIn('Timed out after 1s', res['output'])

    def test_bad_json_path(self):
        """Worker producing malformed JSON reports bad_json status."""
        dummy_ifc = os.path.join(self.tmp_dir, 'model.ifc')
        dummy_ids = os.path.join(self.tmp_dir, 'rules.ids')
        with open(dummy_ifc, 'w') as f:
            f.write("ISO-10303-21;")
        with open(dummy_ids, 'w') as f:
            f.write("<ids/>")

        # Create a fake python worker that writes non-JSON
        fake_worker = os.path.join(self.tmp_dir, 'bad_worker.py')
        with open(fake_worker, 'w') as f:
            f.write("import sys\nfor i, arg in enumerate(sys.argv):\n  if arg == '--out':\n    with open(sys.argv[i+1], 'w') as f:\n      f.write('NOT VALID JSON')\nsys.exit(0)\n")

        res = run_check(dummy_ifc, dummy_ids, runtime={'python': sys.executable}, worker_path=fake_worker)
        self.assertFalse(res['ok'])
        self.assertEqual(res['status'], 'bad_json')
        self.assertIn('Malformed JSON', res['reason'])

    def test_worker_crash_path(self):
        """Worker crash error JSON is parsed and surfaced with reason and exit code 2."""
        dummy_ifc = os.path.join(self.tmp_dir, 'model.ifc')
        dummy_ids = os.path.join(self.tmp_dir, 'rules.ids')
        with open(dummy_ifc, 'w') as f:
            f.write("ISO-10303-21;")
        with open(dummy_ids, 'w') as f:
            f.write("<ids/>")

        fake_crash_worker = os.path.join(self.tmp_dir, 'crash_worker.py')
        with open(fake_crash_worker, 'w') as f:
            f.write("import sys, json\nfor i, arg in enumerate(sys.argv):\n  if arg == '--out':\n    with open(sys.argv[i+1], 'w') as f:\n      json.dump({'error': 'Traceback:\\nValueError: Test boom'}, f)\nsys.exit(2)\n")

        res = run_check(dummy_ifc, dummy_ids, runtime={'python': sys.executable}, worker_path=fake_crash_worker)
        self.assertFalse(res['ok'])
        self.assertEqual(res['status'], 'not_run')
        self.assertIn('Worker crash: ValueError: Test boom', res['reason'])
        self.assertEqual(summarize(res), "IDS: not run (Worker crash: ValueError: Test boom)")

    def test_summarize_strings(self):
        """Test all expected string formats for summarize()."""
        # 1. Passed and failed
        self.assertEqual(
            summarize({'ok': True, 'specifications': [{'status': 'pass'}, {'status': 'pass'}, {'status': 'fail'}]}),
            "IDS: 2 passed, 1 failed"
        )
        # 2. Passed, failed and unsupported
        self.assertEqual(
            summarize({'ok': True, 'specifications': [{'status': 'pass'}, {'status': 'fail'}, {'status': 'unsupported'}]}),
            "IDS: 1 passed, 1 failed, 1 unsupported"
        )
        # 3. All passed
        self.assertEqual(
            summarize({'ok': True, 'specifications': [{'status': 'pass'}, {'status': 'pass'}]}),
            "IDS: 2 passed, 0 failed"
        )
        # 4. Zero passed, all failed
        self.assertEqual(
            summarize({'ok': True, 'specifications': [{'status': 'fail'}, {'status': 'fail'}]}),
            "IDS: 0 passed, 2 failed"
        )
        # 5. Not run with reason
        self.assertEqual(
            summarize({'ok': False, 'status': 'not_run', 'reason': 'IDS checker not installed: install CPython'}),
            "IDS: not run (IDS checker not installed: install CPython)"
        )
        # 6. Invalid IDS file
        self.assertEqual(
            summarize({'ok': False, 'status': 'invalid_ids', 'ids_invalid': 'schema error at line 4'}),
            "IDS: invalid IDS file (schema error at line 4)"
        )

    def test_export_profiles_ids_options(self):
        """Profile default, normalization, round-trip, and old-profile merge for IDS options."""
        # 1. Default profile
        prof = default_profile()
        self.assertIn('ifc_options', prof)
        self.assertIn('ids_check', prof['ifc_options'])
        self.assertIn('ids_path', prof['ifc_options'])
        self.assertFalse(prof['ifc_options']['ids_check'])
        self.assertEqual(prof['ifc_options']['ids_path'], '')

        # 2. Round trip save / load
        prof['ifc_options']['ids_check'] = True
        prof['ifc_options']['ids_path'] = 'C:\\Project\\BIM\\Standards.ids'
        save_profile('TestIDSProfile', prof, base_dir=self.tmp_dir)
        loaded, msg = load_profile('TestIDSProfile', base_dir=self.tmp_dir)
        self.assertEqual(msg, '')
        self.assertTrue(loaded['ifc_options']['ids_check'])
        self.assertEqual(loaded['ifc_options']['ids_path'], 'C:\\Project\\BIM\\Standards.ids')

        # 3. Old profile without ids_check and ids_path merges cleanly
        old_settings = {
            'formats': ['ifc'],
            'ifc_options': {
                'ifc_version': 'IFC2x3 CV2',
                'export_base_quantities': True,
            }
        }
        norm, msg = normalize_profile(old_settings)
        self.assertEqual(norm['ifc_options']['ifc_version'], 'IFC2x3 CV2')
        self.assertTrue(norm['ifc_options']['export_base_quantities'])
        self.assertFalse(norm['ifc_options']['ids_check'])
        self.assertEqual(norm['ifc_options']['ids_path'], '')

        # 4. Type validators reject non-boolean ids_check or non-string ids_path
        bad_settings = copy.deepcopy(prof)
        bad_settings['ifc_options']['ids_check'] = 'not a bool'
        norm, msg = normalize_profile(bad_settings)
        # Restores default on type mismatch
        self.assertIn('defaults restored', msg.lower())

    def test_ids_post_process_in_export(self):
        """_ids_post_process runs on IFC job, generates companion report, appends note, and never fails export."""
        # Setup fake IFC export job
        job = ExportJob(
            fmt='ifc',
            member_ids=['1001'],
            primary_stem='A101-Model',
            target_folder='05 Models',
            options={
                'ids_check': True,
                'ids_path': os.path.join(self.tmp_dir, 'sample.ids'),
                'ids_runtime': {'python': sys.executable},
            },
            job_id='job-ifc-1'
        )

        final_dir = os.path.join(self.tmp_dir, '05 Models')
        os.makedirs(final_dir)
        ifc_path = os.path.join(final_dir, 'A101-Model.ifc')
        with open(ifc_path, 'w') as f:
            f.write("ISO-10303-21;")

        primary_rec = {
            'is_primary': True,
            'job_id': 'job-ifc-1',
            'stem': 'A101-Model',
            'filename': 'A101-Model.ifc',
            'relative_path': '05 Models/A101-Model.ifc',
            'format': 'ifc',
            'state': STATE_EXPORTED,
            'reason': 'Exported A101-Model',
            'attempt_id': 'att-1',
        }
        records = [primary_rec]

        progress_msgs = []
        def _prog(msg):
            progress_msgs.append(msg)

        # 1. Normal run
        companion = _ids_post_process(job, records, final_dir, should_cancel=None, progress=_prog)
        self.assertIsNotNone(companion)
        self.assertFalse(companion['is_primary'])
        self.assertEqual(companion['format'], 'xlsx')
        self.assertEqual(companion['filename'], 'A101-Model IDS report.xlsx')
        self.assertTrue(os.path.isfile(os.path.join(final_dir, 'A101-Model IDS report.xlsx')))
        # Note appended to primary reason
        self.assertIn('A101-Model.ifc', progress_msgs[0])
        self.assertIn('IDS:', primary_rec['reason'])

        # 2. Check failure or crash never fails the export
        job_failing = copy.deepcopy(job)
        job_failing.options['ids_path'] = 'non_existent_file.ids'
        primary_rec_2 = copy.deepcopy(primary_rec)
        primary_rec_2['reason'] = ''

        companion_2 = _ids_post_process(job_failing, [primary_rec_2], final_dir, should_cancel=None, progress=lambda m: None)
        self.assertIsNotNone(companion_2)
        # Primary IFC state remains STATE_EXPORTED!
        self.assertEqual(primary_rec_2['state'], STATE_EXPORTED)
        self.assertIn('IDS: invalid IDS file', primary_rec_2['reason'])

    def test_real_ifc_ids_check_when_runtime_available(self):
        """REAL check against ifcopenshell and ifctester, cleanly skipped when runtime is absent."""
        runtime = find_runtime()
        if runtime is None:
            self.skipTest("IDS checker runtime is not installed (%LOCALAPPDATA%\\Bainona\\ifc-runtime\\venv)")

        # Create tiny IFC4 model with two IfcWall instances (one compliant, one non-compliant)
        ifc_path = os.path.join(self.tmp_dir, 'TwoWalls.ifc')
        ids_path = os.path.join(self.tmp_dir, 'WallFireRating.ids')

        # Run python script in runtime to build the IFC4 file
        build_ifc_script = (
            "import ifcopenshell\n"
            "import ifcopenshell.api\n"
            "model = ifcopenshell.api.run('project.create_file', version='IFC4')\n"
            "project = ifcopenshell.api.run('root.create_entity', model, ifc_class='IfcProject', name='TestProj')\n"
            "wall1 = ifcopenshell.api.run('root.create_entity', model, ifc_class='IfcWall', name='WallPass')\n"
            "pset = ifcopenshell.api.run('pset.add_pset', model, product=wall1, name='Pset_WallCommon')\n"
            "ifcopenshell.api.run('pset.edit_pset', model, pset=pset, properties={'FireRating': '2HR'})\n"
            "wall2 = ifcopenshell.api.run('root.create_entity', model, ifc_class='IfcWall', name='WallFail')\n"
            "model.write(r'IFC_PATH')\n"
            "print('WALL_FAIL_GID=' + wall2.GlobalId)\n"
        ).replace('IFC_PATH', ifc_path)

        res = _execute_process([runtime['python'], '-c', build_ifc_script], timeout_s=60)
        self.assertTrue(res['ok'], "Failed to create test IFC model: {0}".format(res.get('output')))
        out_text = res.get('output') or ''
        fail_gid = out_text.split('WALL_FAIL_GID=')[1].split()[0] if 'WALL_FAIL_GID=' in out_text else None
        self.assertTrue(fail_gid, "Test IFC builder did not print the failing wall's GlobalId: {0}".format(out_text))

        # Write small IDS 1.0 XML file requiring Pset_WallCommon.FireRating = '2HR'
        ids_xml = (
            u'<ids:ids xmlns:ids="http://standards.buildingsmart.org/IDS" '
            u'xmlns:xs="http://www.w3.org/2001/XMLSchema" '
            u'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" '
            u'xsi:schemaLocation="http://standards.buildingsmart.org/IDS http://standards.buildingsmart.org/IDS/1.0/ids.xsd">\n'
            u'  <ids:info><ids:title>Wall Fire Rating IDS</ids:title><ids:version>1.0</ids:version></ids:info>\n'
            u'  <ids:specifications>\n'
            u'    <ids:specification name="Wall Fire Rating" ifcVersion="IFC4">\n'
            u'      <ids:applicability minOccurs="0" maxOccurs="unbounded">\n'
            u'        <ids:entity><ids:name><ids:simpleValue>IFCWALL</ids:simpleValue></ids:name></ids:entity>\n'
            u'      </ids:applicability>\n'
            u'      <ids:requirements>\n'
            u'        <ids:property dataType="IFCLABEL">\n'
            u'          <ids:propertySet><ids:simpleValue>Pset_WallCommon</ids:simpleValue></ids:propertySet>\n'
            u'          <ids:baseName><ids:simpleValue>FireRating</ids:simpleValue></ids:baseName>\n'
            u'          <ids:value><ids:simpleValue>2HR</ids:simpleValue></ids:value>\n'
            u'        </ids:property>\n'
            u'      </ids:requirements>\n'
            u'    </ids:specification>\n'
            u'  </ids:specifications>\n'
            u'</ids:ids>\n'
        )
        with io.open(ids_path, 'w', encoding='utf-8') as f:
            f.write(ids_xml)

        check_res = run_check(ifc_path, ids_path, runtime=runtime, timeout_s=30)
        self.assertTrue(check_res['ok'])
        specs = check_res.get('specifications', [])
        self.assertEqual(len(specs), 1)
        spec = specs[0]
        # Wall2 failed, so spec status is 'fail'
        self.assertEqual(spec['status'], 'fail')
        failures = spec.get('failures', [])
        # Exactly one wall fails (the one without the Pset); the other passes.
        self.assertEqual(len(failures), 1, failures)
        self.assertEqual(failures[0].get('global_id'), fail_gid)
        self.assertIn('Wall', failures[0].get('entity_type', ''))
        self.assertTrue(failures[0].get('step_id', '').startswith('#'))

        # Write report and verify with read_workbook
        report_path = os.path.join(self.tmp_dir, 'RealTestReport.xlsx')
        write_ids_report(check_res, report_path)
        wb = read_workbook(report_path)
        self.assertIn('Summary', wb)
        self.assertIn('Failures', wb)


if __name__ == '__main__':
    unittest.main()
