# -*- coding: utf-8 -*-
"""Sheet Studio export adapters for DGN, DWF, Images, NWC, and IFC.

Provides format-specific option builders and export runners that interface with
Revit Document.Export and Document.ExportImage.

Used by RevitExportAdapter in sheet_export.py.
"""
import os
import sys

from bainona.ids import make_id

try:
    text_type = unicode
    string_types = (basestring,)
except NameError:
    text_type = str
    string_types = (str,)


def _text(val):
    return u'' if val is None else text_type(val)


def _make_element_id_collection(member_ids, DB):
    """Build a .NET Generic List of DB.ElementId or fallback list."""
    try:
        from System.Collections.Generic import List
        ids = List[DB.ElementId]()
    except Exception:
        class List(list):
            def Add(self, item):
                self.append(item)
        ids = List()

    for mid in member_ids:
        ids.Add(make_id(mid, DB.ElementId))
    return ids


def _default_dgn_seed(doc, member_elems, DB):
    """Revit's own seed file (ACADInterop next to Revit.exe): V8, metric or
    imperial from the project units, 3D only when a 3D view is exported."""
    try:
        from System.Diagnostics import Process
        revit_dir = os.path.dirname(Process.GetCurrentProcess().MainModule.FileName)
    except Exception:
        return ''
    metric = True
    try:
        metric = doc.DisplayUnitSystem == DB.DisplayUnit.METRIC
    except Exception:
        pass
    three_d = any(isinstance(e, DB.View3D) for e in member_elems if e is not None)
    name = 'V8-{0}-Seed{1}.dgn'.format('Metric' if metric else 'Imperial', '3D' if three_d else '2D')
    path = os.path.join(revit_dir, 'ACADInterop', name)
    return path if os.path.isfile(path) else ''


def _ensure_dgn_seed(doc, opts, job, DB):
    """A DGNExportOptions without a seed file makes Export() return False
    (seen live in Revit 2025); fall back to Revit's bundled seed."""
    if not hasattr(opts, 'SeedName'):
        return
    current = opts.SeedName or ''
    if current and os.path.isfile(current):
        return
    elems = [doc.GetElement(make_id(mid, DB.ElementId)) for mid in job.member_ids]
    seed = _default_dgn_seed(doc, elems, DB)
    if seed:
        opts.SeedName = seed


def _undo_temporary(tx, name):
    """Undo the transaction some formats need, and stop the run if Revit has not finished."""
    from bainona.transactions import is_open, is_pending, safe_rollback
    safe_rollback(tx)
    if is_pending(tx) or is_open(tx):
        from bainona.sheet_export import ExportPendingError
        raise ExportPendingError(u'Revit is still undoing the temporary change made for {0}. '
                                 u'Answer its message first.'.format(name))


def export_dgn(doc, job, staging_dir, DB, final_dir=None):
    """Export sheets or views to DGN format.

    Parameters
    ----------
    doc : Autodesk.Revit.DB.Document
    job : ExportJob
    staging_dir : str
    DB : module (Autodesk.Revit.DB)

    Returns
    -------
    bool
    """
    setup_name = job.options.get(
        'dgn_setup_name', job.options.get(
            'setup_name', ''))

    opts = None
    note = None
    if setup_name:
        try:
            if hasattr(DB, 'DGNExportOptions') and hasattr(DB.DGNExportOptions, 'GetPredefinedOptions'):
                opts = DB.DGNExportOptions.GetPredefinedOptions(doc, setup_name)
        except Exception:
            opts = None
        if opts is None:
            opts = DB.DGNExportOptions()
            note = "Predefined DGN setup '{0}' not found; fell back to default DGNExportOptions.".format(setup_name)
    else:
        opts = DB.DGNExportOptions()  # No setup chosen: Revit's default, nothing to report.

    _ensure_dgn_seed(doc, opts, job, DB)
    if note:
        job.options['file_note'] = note

    export_xrefs = bool(job.options.get('export_xrefs', True))
    if hasattr(opts, 'MergedViews'):
        opts.MergedViews = not export_xrefs

    if export_xrefs:
        from bainona.sheet_export import get_placed_view_labels, longest_companion_path
        labels = get_placed_view_labels(doc, job, DB)
        if labels:
            longest = max(longest_companion_path(staging_dir, job.primary_stem, labels),
                          longest_companion_path(final_dir or staging_dir, job.primary_stem, labels))
            if longest > 259:
                raise RuntimeError(
                    "Xref file names would exceed the Windows 260-character path limit "
                    "(longest {0} chars). Use a shorter output folder or turn off "
                    "'Export views on sheets as xrefs'.".format(longest)
                )

    element_ids = _make_element_id_collection(job.member_ids, DB)
    res = doc.Export(staging_dir, job.primary_stem, element_ids, opts)
    return res


def export_dwf(doc, job, staging_dir, DB):
    """Export sheets or views to DWF format with merged views and object data.

    Parameters
    ----------
    doc : Autodesk.Revit.DB.Document
    job : ExportJob
    staging_dir : str
    DB : module (Autodesk.Revit.DB)

    Returns
    -------
    bool
    """
    opts = DB.DWFExportOptions()
    if hasattr(opts, 'MergedViews'):
        opts.MergedViews = bool(job.options.get('merged_views', True))
    if hasattr(opts, 'ExportObjectData'):
        opts.ExportObjectData = bool(job.options.get('export_object_data', True))

    iq_val = str(job.options.get('image_quality', job.options.get('dwf_image_quality', 'High'))).strip().lower()
    if hasattr(DB, 'DWFImageQuality') and hasattr(opts, 'ImageQuality'):
        if iq_val == 'low' and hasattr(DB.DWFImageQuality, 'Low'):
            opts.ImageQuality = DB.DWFImageQuality.Low
        elif iq_val == 'medium' and hasattr(DB.DWFImageQuality, 'Medium'):
            opts.ImageQuality = DB.DWFImageQuality.Medium
        elif hasattr(DB.DWFImageQuality, 'High'):
            opts.ImageQuality = DB.DWFImageQuality.High

    view_set = DB.ViewSet()
    for mid in job.member_ids:
        elem = doc.GetElement(make_id(mid, DB.ElementId))
        if elem is not None:
            view_set.Insert(elem)

    is_empty = False
    if hasattr(view_set, 'IsEmpty'):
        is_empty = bool(view_set.IsEmpty)
    elif hasattr(view_set, 'Size'):
        is_empty = (view_set.Size == 0)
    elif hasattr(view_set, '__len__'):
        is_empty = (len(view_set) == 0)

    if is_empty:
        raise RuntimeError(
            "No valid views or sheets found to export to DWF for job '{0}'.".format(
                job.primary_stem))

    # Revit refuses DWF export from a read-only document state ("requires that
    # document is modifiable", seen live): export inside a transaction that is
    # always rolled back, like IFC.
    tx = DB.Transaction(doc, 'Export DWF')
    tx.Start()
    try:
        res = doc.Export(staging_dir, job.primary_stem, view_set, opts)
    finally:
        _undo_temporary(tx, u'DWF')
    return res


def export_image(doc, job, staging_dir, DB):
    """Export a sheet or view to an image file (PNG, JPG, TIFF).

    Parameters
    ----------
    doc : Autodesk.Revit.DB.Document
    job : ExportJob
    staging_dir : str
    DB : module (Autodesk.Revit.DB)

    Returns
    -------
    bool
    """
    opts = DB.ImageExportOptions()
    if hasattr(DB, 'ExportRange') and hasattr(opts, 'ExportRange'):
        opts.ExportRange = DB.ExportRange.SetOfViews

    element_ids = _make_element_id_collection(job.member_ids, DB)
    if hasattr(opts, 'SetViewsAndSheets'):
        opts.SetViewsAndSheets(element_ids)

    # FilePath acts as the output prefix
    opts.FilePath = os.path.join(staging_dir, job.primary_stem)

    # Determine file type
    img_type = str(job.options.get('file_type', job.options.get('image_type', job.options.get('format', 'png')))).strip().lower()
    if img_type in ('jpg', 'jpeg'):
        ext = '.jpg'
        ft = getattr(getattr(DB, 'ImageFileType', None), 'JPEGLossless', getattr(getattr(DB, 'ImageFileType', None), 'JPEGMedium', None))
    elif img_type in ('tif', 'tiff'):
        ext = '.tif'
        ft = getattr(getattr(DB, 'ImageFileType', None), 'TIFF', None)
    else:
        ext = '.png'
        ft = getattr(getattr(DB, 'ImageFileType', None), 'PNG', None)

    if ft is not None:
        if hasattr(opts, 'HLRandWFViewsFileType'):
            opts.HLRandWFViewsFileType = ft
        if hasattr(opts, 'ShadowViewsFileType'):
            opts.ShadowViewsFileType = ft

    # ImageResolution (DPI_150 / DPI_300 / DPI_600)
    res_val = str(job.options.get('image_resolution', job.options.get('resolution', 'DPI_300'))).strip().upper()
    if hasattr(DB, 'ImageResolution') and hasattr(opts, 'ImageResolution'):
        if '150' in res_val and hasattr(DB.ImageResolution, 'DPI_150'):
            opts.ImageResolution = DB.ImageResolution.DPI_150
        elif '600' in res_val and hasattr(DB.ImageResolution, 'DPI_600'):
            opts.ImageResolution = DB.ImageResolution.DPI_600
        elif '72' in res_val and hasattr(DB.ImageResolution, 'DPI_72'):
            opts.ImageResolution = DB.ImageResolution.DPI_72
        elif hasattr(DB.ImageResolution, 'DPI_300'):
            opts.ImageResolution = DB.ImageResolution.DPI_300

    # ZoomType FitToPage + PixelSize
    if hasattr(DB, 'ZoomFitType') and hasattr(opts, 'ZoomType'):
        opts.ZoomType = DB.ZoomFitType.FitToPage
    if hasattr(opts, 'PixelSize'):
        opts.PixelSize = int(job.options.get('pixel_size', 2048))

    before_files = set(os.listdir(staging_dir))
    doc.ExportImage(opts)
    after_files = set(os.listdir(staging_dir))
    new_files = [f for f in after_files if f not in before_files]

    # Revit appends the view/sheet name to the prefix (e.g. "<stem> - Sheet - <name>.png").
    # Images have no companions, so renaming the single output file to exactly stem + ext is allowed.
    target_filename = job.primary_stem + ext
    target_path = os.path.join(staging_dir, target_filename)

    if target_filename not in after_files:
        if len(new_files) == 1:
            src_path = os.path.join(staging_dir, new_files[0])
            os.rename(src_path, target_path)
        elif len(new_files) > 1:
            matching = [f for f in new_files if f.lower().endswith(ext)]
            if matching:
                src_path = os.path.join(staging_dir, matching[0])
                os.rename(src_path, target_path)

    return True


def export_nwc(doc, job, staging_dir, DB):
    """Export 3D view to Navisworks NWC.

    Parameters
    ----------
    doc : Autodesk.Revit.DB.Document
    job : ExportJob
    staging_dir : str
    DB : module (Autodesk.Revit.DB)

    Returns
    -------
    bool
    """
    if hasattr(DB, 'OptionalFunctionalityUtils') and hasattr(DB.OptionalFunctionalityUtils, 'IsNavisworksExporterAvailable'):
        if not DB.OptionalFunctionalityUtils.IsNavisworksExporterAvailable():
            raise RuntimeError("Navisworks exporter is not installed for this Revit version")
    elif not hasattr(DB, 'NavisworksExportOptions'):
        raise RuntimeError("Navisworks exporter is not installed for this Revit version")

    if not job.member_ids:
        raise ValueError("Navisworks export requires a 3D view member, but no member was provided.")

    member_id = job.member_ids[0]
    view_elem = doc.GetElement(make_id(member_id, DB.ElementId))
    if view_elem is None:
        raise RuntimeError("Could not find view element with ID {0} for Navisworks export.".format(member_id))

    is_view_3d = False
    if hasattr(DB, 'View3D') and isinstance(view_elem, DB.View3D):
        is_view_3d = True
    elif getattr(view_elem, 'ViewType', None) == getattr(getattr(DB, 'ViewType', None), 'ThreeD', None):
        is_view_3d = True

    if not is_view_3d:
        raise ValueError("Navisworks export requires a 3D view member; sheets and 2D views cannot be exported to NWC.")

    opts = DB.NavisworksExportOptions()
    if hasattr(DB, 'NavisworksExportScope') and hasattr(opts, 'ExportScope'):
        opts.ExportScope = DB.NavisworksExportScope.View
    if hasattr(opts, 'ViewId'):
        opts.ViewId = view_elem.Id

    if 'export_links' in job.options and hasattr(opts, 'ExportLinks'):
        opts.ExportLinks = bool(job.options['export_links'])
    if 'convert_element_properties' in job.options and hasattr(opts, 'ConvertElementProperties'):
        opts.ConvertElementProperties = bool(job.options['convert_element_properties'])
    if 'coordinates' in job.options and hasattr(opts, 'Coordinates') and hasattr(DB, 'NavisworksCoordinates'):
        coords_str = str(job.options['coordinates']).strip().lower()
        if coords_str == 'internal' and hasattr(DB.NavisworksCoordinates, 'Internal'):
            opts.Coordinates = DB.NavisworksCoordinates.Internal
        elif hasattr(DB.NavisworksCoordinates, 'Shared'):
            opts.Coordinates = DB.NavisworksCoordinates.Shared

    res = doc.Export(staging_dir, job.primary_stem, opts)
    return True if res is None else res


def export_ifc(doc, job, staging_dir, DB):
    """Export view/model to IFC within an isolated transaction rolled back in finally.

    Parameters
    ----------
    doc : Autodesk.Revit.DB.Document
    job : ExportJob
    staging_dir : str
    DB : module (Autodesk.Revit.DB)

    Returns
    -------
    bool
    """
    from bainona.sheet_export import ExportFatalError

    if getattr(doc, 'IsModifiable', False):
        raise ExportFatalError("Cannot export IFC: document already has an open transaction (doc.IsModifiable is True).")
    if getattr(doc, 'IsReadOnly', False):
        raise ExportFatalError("Cannot export IFC: document is read-only (doc.IsReadOnly is True).")

    tx = DB.Transaction(doc, 'Export IFC')
    tx.Start()
    res = False
    try:
        opts = DB.IFCExportOptions()

        # FileVersion
        ver_opt = str(job.options.get('ifc_version', job.options.get('file_version', 'IFC4'))).strip().upper()
        if hasattr(DB, 'IFCVersion') and hasattr(opts, 'FileVersion'):
            if '4RV' in ver_opt or 'REFERENCE' in ver_opt:
                v = getattr(DB.IFCVersion, 'IFC4RV', getattr(DB.IFCVersion, 'IFC4', None))
            elif '4DTV' in ver_opt or 'DESIGN' in ver_opt:
                v = getattr(DB.IFCVersion, 'IFC4DTV', getattr(DB.IFCVersion, 'IFC4', None))
            elif '2X3' in ver_opt:
                v = getattr(DB.IFCVersion, 'IFC2x3CV2', getattr(DB.IFCVersion, 'IFC2x3', None))
            elif '4' in ver_opt:
                v = getattr(DB.IFCVersion, 'IFC4', getattr(DB.IFCVersion, 'IFC2x3CV2', None))
            else:
                v = getattr(DB.IFCVersion, 'IFC4', getattr(DB.IFCVersion, 'IFC2x3CV2', getattr(DB.IFCVersion, 'Default', None)))
            if v is not None:
                opts.FileVersion = v

        # FilterViewId
        if job.member_ids and hasattr(opts, 'FilterViewId'):
            opts.FilterViewId = make_id(job.member_ids[0], DB.ElementId)

        # ExportBaseQuantities
        if hasattr(opts, 'ExportBaseQuantities'):
            opts.ExportBaseQuantities = bool(job.options.get('export_base_quantities', False))

        res = doc.Export(staging_dir, job.primary_stem, opts)
    finally:
        _undo_temporary(tx, u'IFC')

    return True if res is None else res


def list_setups(doc, fmt):
    """Return list of predefined export setup names for the given format.

    Parameters
    ----------
    doc : Autodesk.Revit.DB.Document
    fmt : str
        Format code (e.g. 'dwg', 'dgn').

    Returns
    -------
    list of str
    """
    f = str(fmt).lower().strip()
    try:
        import clr
        clr.AddReference('RevitAPI')
        import Autodesk.Revit.DB as DB
    except Exception:
        import sys
        DB = sys.modules.get('Autodesk.Revit.DB')
        if DB is None:
            return []

    try:
        if f in ('dwg', 'dxf'):
            if hasattr(DB, 'ExportDWGSettings') and hasattr(DB.ExportDWGSettings, 'ListNames'):
                names = DB.ExportDWGSettings.ListNames(doc)
                if names is not None:
                    return list(names)
            if hasattr(DB, 'BaseExportOptions') and hasattr(DB.BaseExportOptions, 'GetPredefinedSetupNames'):
                names = DB.BaseExportOptions.GetPredefinedSetupNames(doc)
                return list(names) if names else []

        elif f == 'dgn':
            if hasattr(DB, 'ExportDGNSettings') and hasattr(DB.ExportDGNSettings, 'ListNames'):
                names = DB.ExportDGNSettings.ListNames(doc)
                if names is not None:
                    return list(names)
            if hasattr(DB, 'BaseExportOptions') and hasattr(DB.BaseExportOptions, 'GetPredefinedSetupNames'):
                names = DB.BaseExportOptions.GetPredefinedSetupNames(doc)
                if not names:
                    return []
                if hasattr(DB, 'DGNExportOptions') and hasattr(DB.DGNExportOptions, 'GetPredefinedOptions'):
                    valid = []
                    for name in names:
                        try:
                            if DB.DGNExportOptions.GetPredefinedOptions(doc, name) is not None:
                                valid.append(name)
                        except Exception:
                            pass
                    return valid if valid else list(names)
                return list(names)
    except Exception:
        return []

    return []
