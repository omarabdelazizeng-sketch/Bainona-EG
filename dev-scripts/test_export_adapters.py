#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Offline unit tests for export_adapters.py and P8 format dispatchers (CPython 3 / IronPython 2.7)."""
import os
import shutil
import sys
import tempfile
import types
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, os.path.join(ROOT, 'Bainona-EG.extension', 'lib'))

from bainona.export_model import ExportJob
from bainona.path_planner import format_extension
from bainona.sheet_export import (
    ExportFatalError,
    RevitExportAdapter,
    get_placed_view_labels,
    longest_companion_path,
)
from bainona.export_adapters import (
    export_dgn,
    export_dwf,
    export_image,
    export_nwc,
    export_ifc,
    list_setups,
)


class MockElementId(object):
    InvalidElementId = None

    def __init__(self, val):
        self.Value = val
        self.IntegerValue = val

    def __eq__(self, other):
        return getattr(other, 'Value', getattr(other, 'IntegerValue', other)) == self.Value

    def __hash__(self):
        return hash(self.Value)


MockElementId.InvalidElementId = MockElementId(-1)


class MockDGNExportOptions(object):
    MergedViews = False
    _setups = {}

    @classmethod
    def GetPredefinedOptions(cls, doc, name):
        return cls._setups.get(name)


class MockDWFImageQuality(object):
    Low = 'Low'
    Medium = 'Medium'
    High = 'High'


class MockDWFExportOptions(object):
    MergedViews = False
    ExportObjectData = False
    ImageQuality = 'High'


class MockViewSet(object):
    def __init__(self):
        self.items = []

    def Insert(self, item):
        self.items.append(item)

    @property
    def IsEmpty(self):
        return len(self.items) == 0

    @property
    def Size(self):
        return len(self.items)

    def __len__(self):
        return len(self.items)


class MockExportRange(object):
    SetOfViews = 'SetOfViews'


class MockImageFileType(object):
    PNG = 'PNG'
    JPEGLossless = 'JPEGLossless'
    JPEGMedium = 'JPEGMedium'
    TIFF = 'TIFF'


class MockImageResolution(object):
    DPI_72 = 'DPI_72'
    DPI_150 = 'DPI_150'
    DPI_300 = 'DPI_300'
    DPI_600 = 'DPI_600'


class MockZoomFitType(object):
    FitToPage = 'FitToPage'


class MockImageExportOptions(object):
    def __init__(self):
        self.ExportRange = None
        self.FilePath = ''
        self.HLRandWFViewsFileType = None
        self.ShadowViewsFileType = None
        self.ImageResolution = None
        self.ZoomType = None
        self.PixelSize = 0
        self.views_and_sheets = []

    def SetViewsAndSheets(self, ids):
        self.views_and_sheets = list(ids)


class MockNavisworksExportScope(object):
    View = 'View'
    Model = 'Model'


class MockNavisworksCoordinates(object):
    Shared = 'Shared'
    Internal = 'Internal'


class MockNavisworksExportOptions(object):
    def __init__(self):
        self.ExportScope = None
        self.ViewId = None
        self.ExportLinks = False
        self.ConvertElementProperties = False
        self.Coordinates = 'Shared'


class MockOptionalFunctionalityUtils(object):
    _available = True

    @classmethod
    def IsNavisworksExporterAvailable(cls):
        return cls._available


class MockViewType(object):
    FloorPlan = 'FloorPlan'
    ThreeD = 'ThreeD'
    DrawingSheet = 'DrawingSheet'
    Schedule = 'Schedule'
    Legend = 'Legend'
    PanelSchedule = 'PanelSchedule'


class MockView(object):
    def __init__(self, vid, name, view_type='FloorPlan'):
        self.Id = MockElementId(vid)
        self.Name = name
        self.ViewType = view_type

    def GetTypeId(self):
        return MockElementId.InvalidElementId


class MockView3D(MockView):
    def __init__(self, vid, name):
        MockView.__init__(self, vid, name, view_type='ThreeD')


class MockViewSheet(object):
    def __init__(self, sid, name, placed_ids=None):
        self.Id = MockElementId(sid)
        self.Name = name
        self.ViewType = 'DrawingSheet'
        self.placed_ids = list(placed_ids or [])

    def GetAllPlacedViews(self):
        return self.placed_ids

    def GetTypeId(self):
        return MockElementId.InvalidElementId


class MockIFCVersion(object):
    Default = 'Default'
    IFC2x3 = 'IFC2x3'
    IFC2x3CV2 = 'IFC2x3CV2'
    IFC4 = 'IFC4'
    IFC4RV = 'IFC4RV'
    IFC4DTV = 'IFC4DTV'


class MockIFCExportOptions(object):
    def __init__(self):
        self.FileVersion = None
        self.FilterViewId = None
        self.ExportBaseQuantities = False


class MockTransactionStatus(object):
    Uninitialized = 0
    Started = 1
    Committed = 2
    RolledBack = 3
    Pending = 4


class MockTransaction(object):
    def __init__(self, doc, name):
        self.doc = doc
        self.name = name
        self.status = MockTransactionStatus.Uninitialized
        self.started = False
        self.rolled_back = False
        self.committed = False

    def Start(self):
        self.status = MockTransactionStatus.Started
        self.started = True
        self.doc.IsModifiable = True
        return self.status

    def RollBack(self):
        self.status = MockTransactionStatus.RolledBack
        self.rolled_back = True
        self.doc.IsModifiable = False
        return self.status

    def Commit(self):
        self.status = MockTransactionStatus.Committed
        self.committed = True
        self.doc.IsModifiable = False
        return self.status

    def GetStatus(self):
        return self.status


class MockExportDGNSettings(object):
    _names = []

    @classmethod
    def ListNames(cls, doc):
        return list(cls._names)


class MockExportDWGSettings(object):
    _names = []

    @classmethod
    def ListNames(cls, doc):
        return list(cls._names)


class MockBaseExportOptions(object):
    _names = []

    @classmethod
    def GetPredefinedSetupNames(cls, doc):
        return list(cls._names)


def build_fake_db():
    """Build mock Autodesk.Revit.DB module."""
    db = types.ModuleType('Autodesk.Revit.DB')
    db.ElementId = MockElementId
    db.DGNExportOptions = MockDGNExportOptions
    db.DWFExportOptions = MockDWFExportOptions
    db.DWFImageQuality = MockDWFImageQuality
    db.ViewSet = MockViewSet
    db.ExportRange = MockExportRange
    db.ImageFileType = MockImageFileType
    db.ImageResolution = MockImageResolution
    db.ZoomFitType = MockZoomFitType
    db.ImageExportOptions = MockImageExportOptions
    db.NavisworksExportScope = MockNavisworksExportScope
    db.NavisworksCoordinates = MockNavisworksCoordinates
    db.NavisworksExportOptions = MockNavisworksExportOptions
    db.OptionalFunctionalityUtils = MockOptionalFunctionalityUtils
    db.ViewType = MockViewType
    db.View3D = MockView3D
    db.ViewSheet = MockViewSheet
    db.IFCVersion = MockIFCVersion
    db.IFCExportOptions = MockIFCExportOptions
    db.TransactionStatus = MockTransactionStatus
    db.Transaction = MockTransaction
    db.ExportDGNSettings = MockExportDGNSettings
    db.ExportDWGSettings = MockExportDWGSettings
    db.BaseExportOptions = MockBaseExportOptions
    return db


class MockDoc(object):
    def __init__(self, elements=None, modifiable=False, readonly=False):
        self.elements = dict(elements or {})
        self.IsModifiable = modifiable
        self.IsReadOnly = readonly
        self.export_calls = []

    def GetElement(self, eid):
        val = getattr(eid, 'Value', getattr(eid, 'IntegerValue', eid))
        return self.elements.get(val)

    def Export(self, *args):
        self.export_calls.append(args)
        if len(args) >= 2 and isinstance(args[0], str) and os.path.isdir(args[0]):
            staging_dir = args[0]
            stem = str(args[1])
            opts = args[-1]
            ext = '.bin'
            if type(opts).__name__ == 'MockDGNExportOptions':
                ext = '.dgn'
            elif type(opts).__name__ == 'MockDWFExportOptions':
                ext = '.dwf'
            elif type(opts).__name__ == 'MockNavisworksExportOptions':
                ext = '.nwc'
            elif type(opts).__name__ == 'MockIFCExportOptions':
                ext = '.ifc'
            out_p = os.path.join(staging_dir, stem + ext)
            with open(out_p, 'wb') as fp:
                fp.write(b"DATA")
        return True

    def ExportImage(self, opts):
        self.export_calls.append(('ExportImage', opts))
        return None


class ExportAdaptersTests(unittest.TestCase):
    def setUp(self):
        self.test_dir = tempfile.mkdtemp(prefix='test_export_adapters_')
        self.DB = build_fake_db()
        MockOptionalFunctionalityUtils._available = True
        MockDGNExportOptions._setups = {}
        MockExportDGNSettings._names = []
        MockExportDWGSettings._names = []
        MockBaseExportOptions._names = []

        clr = types.ModuleType('clr')
        clr.AddReference = lambda name: None
        sys.modules['clr'] = clr
        sys.modules['Autodesk'] = types.ModuleType('Autodesk')
        sys.modules['Autodesk.Revit'] = types.ModuleType('Autodesk.Revit')
        sys.modules['Autodesk.Revit.DB'] = self.DB

    def tearDown(self):
        if os.path.exists(self.test_dir):
            shutil.rmtree(self.test_dir, ignore_errors=True)

    # -------------------------------------------------------------------------
    # Format Extension & Options Tests
    # -------------------------------------------------------------------------
    def test_format_extension_covers_all_formats_and_image_options(self):
        self.assertEqual(format_extension('pdf'), '.pdf')
        self.assertEqual(format_extension('dwg'), '.dwg')
        self.assertEqual(format_extension('dgn'), '.dgn')
        self.assertEqual(format_extension('dwf'), '.dwf')
        self.assertEqual(format_extension('nwc'), '.nwc')
        self.assertEqual(format_extension('ifc'), '.ifc')
        self.assertEqual(format_extension('xlsx'), '.xlsx')

        # Image extensions by option
        self.assertEqual(format_extension('image'), '.png')
        self.assertEqual(format_extension('image', options={'file_type': 'png'}), '.png')
        self.assertEqual(format_extension('image', options={'file_type': 'jpg'}), '.jpg')
        self.assertEqual(format_extension('image', options={'file_type': 'jpeg'}), '.jpg')
        self.assertEqual(format_extension('image', options={'file_type': 'tif'}), '.tif')
        self.assertEqual(format_extension('image', options={'file_type': 'tiff'}), '.tif')
        # Backwards compatible: passing dict as 2nd positional arg
        self.assertEqual(format_extension('image', {'file_type': 'jpg'}), '.jpg')
        # Custom extension overrides
        self.assertEqual(format_extension('image', custom_extension='.bmp'), '.bmp')

    # -------------------------------------------------------------------------
    # DGN Tests
    # -------------------------------------------------------------------------
    def test_dgn_options_default_and_notes(self):
        doc = MockDoc()
        job = ExportJob('dgn', [101], 'A-101')
        res = export_dgn(doc, job, self.test_dir, self.DB)
        self.assertTrue(res)
        self.assertEqual(len(doc.export_calls), 1)

        folder, stem, ids, opts = doc.export_calls[0]
        self.assertEqual(folder, self.test_dir)
        self.assertEqual(stem, 'A-101')
        self.assertEqual(len(ids), 1)
        self.assertEqual(ids[0].Value, 101)
        self.assertFalse(opts.MergedViews)  # export_xrefs=True default
        self.assertNotIn('file_note', job.options)  # Revit's default is not worth a note on every file.

    def test_a_pending_undo_stops_the_run(self):
        """Revit still processing the temporary transaction: the next file must not start."""
        from bainona import transactions
        from bainona.sheet_export import ExportPendingError

        class StuckTransaction(MockTransaction):
            def RollBack(self):
                self.status = MockTransactionStatus.Pending
                return self.status

        self.DB.Transaction = StuckTransaction
        before, transactions.TransactionStatus = transactions.TransactionStatus, MockTransactionStatus
        try:
            sheet = MockViewSheet(101, 'Cover')
            with self.assertRaises(ExportPendingError):
                export_dwf(MockDoc({101: sheet}), ExportJob('dwf', [101], 'A-101'), self.test_dir, self.DB)
            with self.assertRaises(ExportPendingError):
                export_ifc(MockDoc({5: MockView3D(5, '{3D}')}), ExportJob('ifc', [5], 'M'), self.test_dir, self.DB)
        finally:
            transactions.TransactionStatus = before

    def test_dgn_xref_length_uses_the_final_folder(self):
        doc = MockDoc({101: MockViewSheet(101, 'Cover', [MockElementId(201)]), 201: MockView(201, 'Level 1')})
        with self.assertRaises(RuntimeError):
            export_dgn(doc, ExportJob('dgn', [101], 'A-101'), self.test_dir, self.DB, 'D:\\' + 'x' * 240)
        self.assertEqual(doc.export_calls, [])

    def test_dgn_options_predefined_setup(self):
        custom_opts = MockDGNExportOptions()
        MockDGNExportOptions._setups['AIA-DGN'] = custom_opts

        doc = MockDoc()
        job = ExportJob('dgn', [101], 'A-101', options={'setup_name': 'AIA-DGN', 'export_xrefs': False})
        res = export_dgn(doc, job, self.test_dir, self.DB)
        self.assertTrue(res)

        folder, stem, ids, opts = doc.export_calls[0]
        self.assertIs(opts, custom_opts)
        self.assertTrue(opts.MergedViews)  # export_xrefs=False -> MergedViews=True
        self.assertNotIn('file_note', job.options)

    def test_dgn_options_fallback_when_setup_missing(self):
        doc = MockDoc()
        job = ExportJob('dgn', [101], 'A-101', options={'setup_name': 'NonExistentSetup'})
        export_dgn(doc, job, self.test_dir, self.DB)

        self.assertIn("Predefined DGN setup 'NonExistentSetup' not found", job.options.get('file_note', ''))

    def test_dgn_xref_path_too_long_raises(self):
        sheet = MockViewSheet(101, 'Cover', placed_ids=[MockElementId(201)])
        view = MockView(201, '01 - Ground Floor Level Plan' * 6, view_type='FloorPlan')
        doc = MockDoc(elements={101: sheet, 201: view})

        job = ExportJob('dgn', [101], 'A-101-SHEET-WITH-LONG-NAME' * 3, options={'export_xrefs': True})
        staging_dir = "C:/LongFolder/Path/Issues/~stg-123456"

        with self.assertRaises(RuntimeError) as ctx:
            export_dgn(doc, job, staging_dir, self.DB)
        self.assertIn("Xref file names would exceed the Windows 260-character path limit", str(ctx.exception))

    # -------------------------------------------------------------------------
    # DWF Tests
    # -------------------------------------------------------------------------
    def test_dwf_builds_view_set_and_options(self):
        v1 = MockView(201, 'Plan 1')
        v2 = MockView(202, 'Plan 2')
        doc = MockDoc(elements={201: v1, 202: v2})

        job = ExportJob('dwf', [201, 202], 'Package', options={'image_quality': 'Medium'})
        res = export_dwf(doc, job, self.test_dir, self.DB)
        self.assertTrue(res)

        self.assertEqual(len(doc.export_calls), 1)
        folder, stem, view_set, opts = doc.export_calls[0]
        self.assertEqual(folder, self.test_dir)
        self.assertEqual(stem, 'Package')
        self.assertEqual(len(view_set), 2)
        self.assertIn(v1, view_set.items)
        self.assertIn(v2, view_set.items)
        self.assertTrue(opts.MergedViews)
        self.assertTrue(opts.ExportObjectData)
        self.assertEqual(opts.ImageQuality, 'Medium')

    def test_dwf_empty_view_set_raises(self):
        doc = MockDoc(elements={})  # Member IDs cannot be resolved
        job = ExportJob('dwf', [999], 'Package')
        with self.assertRaises(RuntimeError) as ctx:
            export_dwf(doc, job, self.test_dir, self.DB)
        self.assertIn("No valid views or sheets found to export to DWF", str(ctx.exception))

    # -------------------------------------------------------------------------
    # Images Tests
    # -------------------------------------------------------------------------
    def test_image_options_mapping_and_rename_to_exact_stem(self):
        def fake_export_image(opts):
            # Simulate Revit writing to FilePath with appended view/sheet name
            appended_file = os.path.join(self.test_dir, 'A-101 - Sheet - A101 - Cover.png')
            with open(appended_file, 'wb') as fp:
                fp.write(b"PNG IMAGE DATA")

        doc = MockDoc()
        doc.ExportImage = fake_export_image

        job = ExportJob('image', [101], 'A-101', options={
            'file_type': 'png',
            'image_resolution': 'DPI_600',
            'pixel_size': 4096,
        })
        res = export_image(doc, job, self.test_dir, self.DB)
        self.assertTrue(res)

        # The appended file must have been renamed to exactly <stem>.<ext>
        expected_final = os.path.join(self.test_dir, 'A-101.png')
        self.assertTrue(os.path.exists(expected_final))
        # The original appended filename must no longer exist
        self.assertFalse(os.path.exists(os.path.join(self.test_dir, 'A-101 - Sheet - A101 - Cover.png')))

    def test_image_jpg_and_tif_options_and_rename(self):
        # JPG test
        def fake_export_jpg(opts):
            appended = os.path.join(self.test_dir, 'A-102 - Floor Plan - Level 1.jpg')
            with open(appended, 'wb') as fp:
                fp.write(b"JPEG DATA")

        doc = MockDoc()
        doc.ExportImage = fake_export_jpg

        job_jpg = ExportJob('image', [102], 'A-102', options={
            'file_type': 'jpg',
            'image_resolution': 'DPI_150',
            'pixel_size': 1920,
        })
        export_image(doc, job_jpg, self.test_dir, self.DB)
        expected_jpg = os.path.join(self.test_dir, 'A-102.jpg')
        self.assertTrue(os.path.exists(expected_jpg))

        # TIF test
        def fake_export_tif(opts):
            appended = os.path.join(self.test_dir, 'A-103 - Elevation.tif')
            with open(appended, 'wb') as fp:
                fp.write(b"TIFF DATA")

        doc.ExportImage = fake_export_tif
        job_tif = ExportJob('image', [103], 'A-103', options={'file_type': 'tiff'})
        export_image(doc, job_tif, self.test_dir, self.DB)
        expected_tif = os.path.join(self.test_dir, 'A-103.tif')
        self.assertTrue(os.path.exists(expected_tif))

    # -------------------------------------------------------------------------
    # NWC Tests
    # -------------------------------------------------------------------------
    def test_nwc_unavailable_message(self):
        MockOptionalFunctionalityUtils._available = False
        doc = MockDoc()
        job = ExportJob('nwc', [301], 'Model-3D')

        with self.assertRaises(RuntimeError) as ctx:
            export_nwc(doc, job, self.test_dir, self.DB)
        self.assertEqual(str(ctx.exception), "Navisworks exporter is not installed for this Revit version")

    def test_nwc_requires_3d_view_fails_on_sheet(self):
        sheet = MockViewSheet(101, 'Sheet Cover')
        doc = MockDoc(elements={101: sheet})
        job = ExportJob('nwc', [101], 'Sheet-3D')

        with self.assertRaises(ValueError) as ctx:
            export_nwc(doc, job, self.test_dir, self.DB)
        self.assertIn("Navisworks export requires a 3D view member", str(ctx.exception))

    def test_nwc_options_and_call_with_3d_view(self):
        view3d = MockView3D(301, '{3D}')
        doc = MockDoc(elements={301: view3d})
        job = ExportJob('nwc', [301], 'Federated', options={
            'export_links': True,
            'convert_element_properties': True,
            'coordinates': 'Shared',
        })
        res = export_nwc(doc, job, self.test_dir, self.DB)
        self.assertTrue(res)

        self.assertEqual(len(doc.export_calls), 1)
        folder, stem, opts = doc.export_calls[0]
        self.assertEqual(folder, self.test_dir)
        self.assertEqual(stem, 'Federated')
        self.assertEqual(opts.ExportScope, 'View')
        self.assertEqual(opts.ViewId.Value, 301)
        self.assertTrue(opts.ExportLinks)
        self.assertTrue(opts.ConvertElementProperties)
        self.assertEqual(opts.Coordinates, 'Shared')

    # -------------------------------------------------------------------------
    # IFC Tests
    # -------------------------------------------------------------------------
    def test_ifc_refuses_when_document_has_open_transaction(self):
        doc = MockDoc(modifiable=True)
        job = ExportJob('ifc', [301], 'Model')
        with self.assertRaises(ExportFatalError) as ctx:
            export_ifc(doc, job, self.test_dir, self.DB)
        self.assertIn("Cannot export IFC: document already has an open transaction", str(ctx.exception))

    def test_ifc_refuses_when_document_is_readonly(self):
        doc = MockDoc(readonly=True)
        job = ExportJob('ifc', [301], 'Model')
        with self.assertRaises(ExportFatalError) as ctx:
            export_ifc(doc, job, self.test_dir, self.DB)
        self.assertIn("Cannot export IFC: document is read-only", str(ctx.exception))

    def test_ifc_always_rolls_back_on_success(self):
        doc = MockDoc()
        job = ExportJob('ifc', [301], 'Model', options={
            'ifc_version': 'IFC4',
            'export_base_quantities': True,
        })
        res = export_ifc(doc, job, self.test_dir, self.DB)
        self.assertTrue(res)

        # Verify export was called
        self.assertEqual(len(doc.export_calls), 1)
        folder, stem, opts = doc.export_calls[0]
        self.assertEqual(folder, self.test_dir)
        self.assertEqual(stem, 'Model')
        self.assertEqual(opts.FileVersion, 'IFC4')
        self.assertEqual(opts.FilterViewId.Value, 301)
        self.assertTrue(opts.ExportBaseQuantities)

        # Verify document is no longer modifiable (transaction was rolled back, never committed)
        self.assertFalse(doc.IsModifiable)

    def test_ifc_always_rolls_back_on_exception(self):
        class FailingDoc(MockDoc):
            def Export(self, *args):
                raise RuntimeError("IFC exporter internal crash")

        doc = FailingDoc()
        job = ExportJob('ifc', [301], 'Model')

        with self.assertRaises(RuntimeError) as ctx:
            export_ifc(doc, job, self.test_dir, self.DB)
        self.assertIn("IFC exporter internal crash", str(ctx.exception))
        # Even after exception, transaction must be rolled back
        self.assertFalse(doc.IsModifiable)

    def test_ifc_version_mappings(self):
        doc = MockDoc()

        # IFC2x3CV2 mapping
        job_2x3 = ExportJob('ifc', [301], 'Model2x3', options={'ifc_version': 'IFC2x3'})
        export_ifc(doc, job_2x3, self.test_dir, self.DB)
        self.assertEqual(doc.export_calls[-1][2].FileVersion, 'IFC2x3CV2')

        # IFC4RV mapping
        job_rv = ExportJob('ifc', [301], 'ModelRV', options={'ifc_version': 'IFC4RV'})
        export_ifc(doc, job_rv, self.test_dir, self.DB)
        self.assertEqual(doc.export_calls[-1][2].FileVersion, 'IFC4RV')

        # IFC4DTV mapping
        job_dtv = ExportJob('ifc', [301], 'ModelDTV', options={'ifc_version': 'IFC4DTV'})
        export_ifc(doc, job_dtv, self.test_dir, self.DB)
        self.assertEqual(doc.export_calls[-1][2].FileVersion, 'IFC4DTV')

    # -------------------------------------------------------------------------
    # List Setups Tests
    # -------------------------------------------------------------------------
    def test_list_setups(self):
        MockExportDWGSettings._names = ['DWG Setup 1', 'DWG Setup 2']
        MockExportDGNSettings._names = ['DGN Setup 1']
        doc = MockDoc()

        # DWG
        dwg_setups = list_setups(doc, 'dwg')
        self.assertEqual(dwg_setups, ['DWG Setup 1', 'DWG Setup 2'])

        # DGN
        dgn_setups = list_setups(doc, 'dgn')
        self.assertEqual(dgn_setups, ['DGN Setup 1'])

        # Unsupported formats return []
        self.assertEqual(list_setups(doc, 'pdf'), [])
        self.assertEqual(list_setups(doc, 'image'), [])
        self.assertEqual(list_setups(doc, 'nwc'), [])
        self.assertEqual(list_setups(doc, 'ifc'), [])

    # -------------------------------------------------------------------------
    # RevitExportAdapter Dispatch Tests
    # -------------------------------------------------------------------------
    def test_adapter_dispatches_all_new_formats(self):
        # Install mocks into sys.modules so RevitExportAdapter's DB imports resolve
        sys.modules['Autodesk.Revit.DB'] = self.DB

        view3d = MockView3D(301, '{3D}')
        sheet = MockViewSheet(101, 'Cover')
        doc = MockDoc(elements={101: sheet, 301: view3d})
        adapter = RevitExportAdapter(doc)

        # 1. DGN dispatch
        job_dgn = ExportJob('dgn', [101], 'A-101')
        staging_dgn = tempfile.mkdtemp(prefix='stg_dgn_')
        try:
            files = adapter.export(job_dgn, staging_dgn)
            self.assertEqual(files, [os.path.join(staging_dgn, 'A-101.dgn')])
        finally:
            shutil.rmtree(staging_dgn, ignore_errors=True)

        # 2. DWF dispatch
        job_dwf = ExportJob('dwf', [101], 'Package')
        staging_dwf = tempfile.mkdtemp(prefix='stg_dwf_')
        try:
            files = adapter.export(job_dwf, staging_dwf)
            self.assertEqual(files, [os.path.join(staging_dwf, 'Package.dwf')])
        finally:
            shutil.rmtree(staging_dwf, ignore_errors=True)

        # 3. Image dispatch
        job_img = ExportJob('image', [101], 'A-101')
        staging_img = tempfile.mkdtemp(prefix='stg_img_')
        try:
            def _fake_img(opts):
                with open(os.path.join(staging_img, 'A-101 - Sheet - Cover.png'), 'wb') as fp:
                    fp.write(b"IMG DATA")
            doc.ExportImage = _fake_img
            files = adapter.export(job_img, staging_img)
            self.assertEqual(files, [os.path.join(staging_img, 'A-101.png')])
        finally:
            shutil.rmtree(staging_img, ignore_errors=True)

        # 4. NWC dispatch
        job_nwc = ExportJob('nwc', [301], 'Model')
        staging_nwc = tempfile.mkdtemp(prefix='stg_nwc_')
        try:
            files = adapter.export(job_nwc, staging_nwc)
            self.assertEqual(files, [os.path.join(staging_nwc, 'Model.nwc')])
        finally:
            shutil.rmtree(staging_nwc, ignore_errors=True)

        # 5. IFC dispatch
        job_ifc = ExportJob('ifc', [301], 'Model')
        staging_ifc = tempfile.mkdtemp(prefix='stg_ifc_')
        try:
            files = adapter.export(job_ifc, staging_ifc)
            self.assertEqual(files, [os.path.join(staging_ifc, 'Model.ifc')])
        finally:
            shutil.rmtree(staging_ifc, ignore_errors=True)

    def test_adapter_expected_companions_dgn_vs_others(self):
        v1 = MockView(201, 'Floor Plan')
        sheet = MockViewSheet(101, 'Cover', placed_ids=[MockElementId(201)])
        doc = MockDoc(elements={101: sheet, 201: v1})
        adapter = RevitExportAdapter(doc)

        job_dgn = ExportJob('dgn', [101], 'A-101')
        self.assertEqual(adapter.expected_companions(job_dgn), 1)

        job_dwg = ExportJob('dwg', [101], 'A-101')
        self.assertEqual(adapter.expected_companions(job_dwg), 1)

        # Other formats have 0 expected companions
        for fmt in ('dwf', 'image', 'nwc', 'ifc', 'pdf'):
            job = ExportJob(fmt, [101], 'A-101')
            self.assertEqual(adapter.expected_companions(job), 0)


if __name__ == '__main__':
    unittest.main()
