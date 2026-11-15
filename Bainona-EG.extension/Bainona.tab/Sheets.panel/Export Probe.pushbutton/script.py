# -*- coding: utf-8 -*-
__title__ = 'Export Probe'
__author__ = 'Omar Abdelaziz'
__doc__ = """Version = 1.0.0.0
Date    = 15.11.2026

Temporary Sheet Studio P0 diagnostic. Exports test files and reports to
Desktop/SheetStudio_P0 in a dated folder. Changes nothing in the model:
only IFC opens a transaction, always rolled back. Delete this button after P0.

Last Updates:
  - [15.11.2026] pending test -- Initial Sheet Studio P0 export diagnostic.
"""

import io
import json
import os
import re
import tempfile
import time
import traceback

# References belong at the top. Optional API types are accessed through DB so
# an absent PDF type cannot prevent the other probes or the report from running.
BOOTSTRAP_ERROR = None
output = None
TaskDialog = None
try:
    import clr
    clr.AddReference('RevitAPI')
    clr.AddReference('RevitAPIUI')
    from Autodesk.Revit import DB
    from Autodesk.Revit.UI import TaskDialog
    from System import Enum
    from System.Collections.Generic import List
    from pyrevit import script
    from bainona.ids import id_int
    output = script.get_output()
except Exception:
    BOOTSTRAP_ERROR = traceback.format_exc()

VERSION = '1.0.0.0'
SCRIPT_PATH = os.path.abspath(__file__)
REPORT = {
    'tool': 'Export Probe', 'version': VERSION, 'status': 'pending test',
    'script_path': SCRIPT_PATH, 'environment': {}, 'sources': {},
    'results': [], 'notes': [], 'fatal_error': None,
    'safety_stop': None,
}
DOC = None
RUN_FOLDER = None
# Keep an unresolved transaction alive for status reporting; never hide a
# Pending/failed rollback behind Dispose() and then continue exporting.
ACTIVE_IFC_TRANSACTION = None


def _text(value):
    return u'{0}'.format(value)


def _print(message):
    try:
        if output is not None:
            output.print_md(_text(message))
    except Exception:
        REPORT['notes'].append('Output window error: ' + traceback.format_exc())


def _error(ex):
    try:
        type_name = ex.GetType().FullName
    except Exception:
        type_name = type(ex).__name__
    return {'type': _text(type_name), 'message': _text(ex),
            'traceback': traceback.format_exc()}


def _id(element_id):
    return int(id_int(element_id))


def _ids(views):
    values = List[DB.ElementId]()
    for view in views:
        values.Add(view.Id)
    return values


def _view_record(view):
    record = {'id': _id(view.Id), 'unique_id': _text(view.UniqueId),
              'name': _text(view.Name), 'view_type': _text(view.ViewType),
              'can_be_printed': bool(view.CanBePrinted)}
    if isinstance(view, DB.ViewSheet):
        record['sheet_number'] = _text(view.SheetNumber)
    return record


def _snapshot(folder):
    found = {}
    for base, directories, names in os.walk(folder):
        directories.sort()
        for name in sorted(names):
            path = os.path.join(base, name)
            stat = os.stat(path)
            found[os.path.relpath(path, folder)] = (stat.st_size, stat.st_mtime)
    return found


def _changed(before, after):
    return [{'name': name, 'size_bytes': after[name][0]}
            for name in sorted(after) if before.get(name) != after[name]]


def _files_text(files):
    return '; '.join('{0} ({1} bytes)'.format(f['name'], f['size_bytes'])
                     for f in files) or '(none)'


def _cell(value):
    return (_text(value).replace('&', '&amp;').replace('<', '&lt;')
            .replace('>', '&gt;').replace('|', '&#124;')
            .replace('\r', '').replace('\n', '<br>'))


def _table():
    lines = ['| test | ok | seconds | files | notes |',
             '|---|---|---:|---|---|']
    for row in REPORT['results']:
        notes = list(row['notes'])
        if row['error']:
            notes.append('{0}: {1}'.format(row['error']['type'],
                                          row['error']['message']))
        state = 'Skipped' if row['skipped'] else _text(row['ok'])
        lines.append('| {0} | {1} | {2:.3f} | {3} | {4} |'.format(
            _cell(row['test']), state, row['seconds'],
            _cell(_files_text(row['files'])), _cell('; '.join(notes))))
    return '\n'.join(lines)


def _write_reports():
    if RUN_FOLDER is None:
        return
    # Independent writes: a failure serialising one report must not suppress
    # the other. Checkpoint after every test, including failed/skipped tests.
    try:
        payload = json.dumps(REPORT, ensure_ascii=True, indent=2, sort_keys=True)
        with io.open(os.path.join(RUN_FOLDER, 'report.json'), 'w',
                     encoding='utf-8') as handle:
            handle.write(_text(payload))
    except Exception:
        REPORT['notes'].append('report.json write failed: ' + traceback.format_exc())
    try:
        lines = ['# Export Probe - Sheet Studio P0', '',
                 'Version = {0} (pending test)'.format(VERSION), '',
                 'Script: `{0}`'.format(SCRIPT_PATH), '',
                 'Run folder: `{0}`'.format(RUN_FOLDER), '',
                 'Safety stop: {0}'.format(REPORT['safety_stop'] or 'none'), '',
                 '## Results', '', _table(), '',
                 'X1: an exception is expected; ok records export success, '
                 'not whether the expected failure was observed.', '',
                 '## Environment and sources', '', '```json',
                 json.dumps({'environment': REPORT['environment'],
                             'sources': REPORT['sources'],
                             'notes': REPORT['notes'],
                             'fatal_error': REPORT['fatal_error']},
                            ensure_ascii=True, indent=2, sort_keys=True), '```', '',
                 '## Detailed evidence', '',
                 'Raw PDF MediaBoxes are in byte occurrence order. This does '
                 'not prove page-tree order or page count. Inherited, compressed '
                 'and indirect boxes may be absent; /Rotate is not applied.', '']
        for row in REPORT['results']:
            lines.extend(['### ' + row['test'], '', '```json',
                          json.dumps(row, ensure_ascii=True, indent=2,
                                     sort_keys=True), '```', ''])
        with io.open(os.path.join(RUN_FOLDER, 'report.md'), 'w',
                     encoding='utf-8') as handle:
            handle.write(_text('\n'.join(lines)))
    except Exception:
        REPORT['notes'].append('report.md write failed: ' + traceback.format_exc())


def _create_run_folder():
    profile = os.environ.get('USERPROFILE') or os.path.expanduser('~')
    primary = os.path.abspath(os.path.join(profile, 'Desktop', 'SheetStudio_P0'))
    for root in [primary, os.path.join(tempfile.gettempdir(), 'SheetStudio_P0')]:
        try:
            if not os.path.isdir(root):
                os.makedirs(root)
            stamp_time = time.time()
            offset = 0
            while True:
                stamp = time.strftime('%Y%m%d-%H%M%S',
                                      time.localtime(stamp_time + offset))
                path = os.path.join(root, stamp)
                if not os.path.exists(path):
                    os.makedirs(path)
                    REPORT['started_local'] = stamp
                    REPORT['run_folder'] = path
                    return path
                offset += 1
        except Exception:
            REPORT['notes'].append('Run folder unavailable ({0}): {1}'.format(
                root, traceback.format_exc()))
    raise IOError('Neither Desktop nor the temporary report folder is writable.')


def _no_transaction():
    if DOC.IsModifiable:
        REPORT['safety_stop'] = 'Document is modifiable outside the IFC probe.'
        raise RuntimeError(REPORT['safety_stop'])


def _export(row, folder, label, callback, extension):
    """Capture EVERY call, including exceptions, false returns and partial files."""
    before = _snapshot(folder)
    attempt = {'label': label, 'api_return': None, 'ok': False, 'error': None,
               'files': [], 'seconds': 0.0}
    row['exports'].append(attempt)
    started = time.time()
    modified_before = None
    try:
        if ACTIVE_IFC_TRANSACTION is None:
            _no_transaction()
            modified_before = bool(DOC.IsModified)
        value = callback()
        attempt['api_return'] = None if value is None else bool(value)
    except Exception as ex:
        attempt['error'] = _error(ex)
    finally:
        attempt['seconds'] = round(time.time() - started, 6)
        try:
            attempt['files'] = _changed(before, _snapshot(folder))
        except Exception as ex:
            attempt['manifest_error'] = _error(ex)
        primary_files = [f for f in attempt['files']
                         if f['name'].lower().endswith(extension)
                         and f['size_bytes'] > 0]
        attempt['ok'] = (attempt['error'] is None
                         and 'manifest_error' not in attempt
                         and attempt['api_return'] is not False
                         and bool(primary_files))
        if modified_before is not None:
            try:
                if DOC.IsModifiable or bool(DOC.IsModified) != modified_before:
                    REPORT['safety_stop'] = ('Unexpected document state after '
                                             + label + '; further exports stopped.')
                    attempt['ok'] = False
                    row['notes'].append(REPORT['safety_stop'])
            except Exception as ex:
                attempt['ok'] = False
                attempt['state_error'] = _error(ex)
                REPORT['safety_stop'] = 'Cannot verify document state after ' + label
        _print('**{0} / {1}**: {2}'.format(row['test'], label,
                                          _cell(_files_text(attempt['files']))))
    return attempt


def _run_test(test, callback, skip=None):
    row = {'test': test, 'ok': False, 'skipped': False, 'error': None,
           'files': [], 'seconds': 0.0, 'notes': [], 'exports': []}
    REPORT['results'].append(row)
    started = time.time()
    folder = os.path.join(RUN_FOLDER, test)
    before = {}
    try:
        os.makedirs(folder)
        row['folder'] = folder
        before = _snapshot(folder)
        reason = REPORT['safety_stop'] or skip
        if reason:
            row['skipped'] = True
            row['notes'].append(reason)
        else:
            _no_transaction()
            row['doc_is_modified_before_test'] = bool(DOC.IsModified)
            _print('Running **{0}**'.format(test))
            callback(row, folder)
            row['ok'] = (all(e['ok'] for e in row['exports'])
                         and not row.get('check_failed', False))
            errors = [e['error'] for e in row['exports'] if e['error']]
            if errors:
                row['error'] = errors[0]
            if any(not e['ok'] and not e['error'] for e in row['exports']):
                row['notes'].append('An export returned false, produced no '
                                    'nonempty primary file, or its manifest failed.')
    except Exception as ex:
        row['ok'] = False
        row['error'] = _error(ex)
    finally:
        try:
            row['files'] = _changed(before, _snapshot(folder))
        except Exception as ex:
            row['ok'] = False
            row['manifest_error'] = _error(ex)
        try:
            if 'doc_is_modified_before_test' in row:
                row['doc_is_modified_after_test'] = bool(DOC.IsModified)
                if (DOC.IsModifiable or row['doc_is_modified_after_test']
                        != row['doc_is_modified_before_test']):
                    REPORT['safety_stop'] = ('Unexpected document state after '
                                             + test + '; further exports stopped.')
                    row['ok'] = False
                    row['notes'].append(REPORT['safety_stop'])
        except Exception as ex:
            row['ok'] = False
            row['state_error'] = _error(ex)
            REPORT['safety_stop'] = 'Cannot verify document state after ' + test
        row['seconds'] = round(time.time() - started, 6)
        row['export_seconds'] = round(sum(e['seconds'] for e in row['exports']), 6)
        _write_reports()
    return row


def _collect(label, make_collector):
    try:
        return list(make_collector())
    except Exception as ex:
        REPORT['sources'].setdefault('discovery_errors', []).append(
            {'source': label, 'error': _error(ex)})
        return []


def _discover():
    sheets = _collect('sheets', lambda: DB.FilteredElementCollector(DOC)
                      .OfClass(DB.ViewSheet))
    placeholder_count = sum(1 for s in sheets if s.IsPlaceholder)
    sheets = sorted([s for s in sheets if not s.IsPlaceholder],
                    key=lambda s: (_text(s.SheetNumber), _id(s.Id)))
    views = _collect('views', lambda: DB.FilteredElementCollector(DOC)
                     .OfClass(DB.View))
    non_templates = [v for v in views if not v.IsTemplate]
    counts = {}
    for view in non_templates:
        key = _text(view.ViewType)
        counts[key] = counts.get(key, 0) + 1
    REPORT['environment'].update({
        'sheet_count': len(sheets), 'placeholder_sheet_count': placeholder_count,
        'view_counts': {'total': len(views), 'templates': len(views) - len(non_templates),
                        'non_templates': len(non_templates), 'by_type': counts},
    })
    titleblocks = _collect('title blocks', lambda: DB.FilteredElementCollector(DOC)
                           .OfCategory(DB.BuiltInCategory.OST_TitleBlocks)
                           .WhereElementIsNotElementType())
    by_sheet = {}
    for block in titleblocks:
        try:
            item = {'id': _id(block.Id)}
            width = block.get_Parameter(DB.BuiltInParameter.SHEET_WIDTH)
            height = block.get_Parameter(DB.BuiltInParameter.SHEET_HEIGHT)
            if width is not None and height is not None:
                item['width_mm'] = round(width.AsDouble() * 304.8, 3)
                item['height_mm'] = round(height.AsDouble() * 304.8, 3)
            else:
                item['notes'] = 'SHEET_WIDTH and/or SHEET_HEIGHT absent on instance.'
            by_sheet.setdefault(_id(block.OwnerViewId), []).append(item)
        except Exception as ex:
            REPORT['sources'].setdefault('discovery_errors', []).append(
                {'source': 'title block', 'error': _error(ex)})
    sizes = {}
    sheet_records = []
    for sheet in sheets:
        record = _view_record(sheet)
        blocks = by_sheet.get(_id(sheet.Id), [])
        record['title_blocks'] = blocks
        valid = [b for b in blocks if b.get('width_mm', 0) > 0
                 and b.get('height_mm', 0) > 0]
        keys = set(tuple(sorted((int(round(b['width_mm'])),
                                 int(round(b['height_mm']))))) for b in valid)
        if len(keys) == 1:
            key = next(iter(keys))
            record['paper_size_key_mm'] = list(key)
            sizes.setdefault(key, []).append(sheet)
        else:
            record['paper_size_note'] = ('No readable title-block instance size.'
                                         if not keys else 'Conflicting title-block sizes.')
        sheet_records.append(record)
    ordered = sorted(non_templates, key=lambda v: (_text(v.Name), _id(v.Id)))
    plans = [v for v in ordered if v.ViewType == DB.ViewType.FloorPlan]
    orthos = [v for v in ordered if isinstance(v, DB.View3D) and not v.IsPerspective]
    perspectives = [v for v in ordered if isinstance(v, DB.View3D) and v.IsPerspective]
    schedules = [v for v in ordered if isinstance(v, DB.ViewSchedule)
                 and not v.IsTitleblockRevisionSchedule
                 and not v.IsInternalKeynoteSchedule]
    selected = {'floor_plan': plans[0] if plans else None,
                'ortho_3d': orthos[0] if orthos else None,
                'perspective_3d': perspectives[0] if perspectives else None,
                'schedule': schedules[0] if schedules else None}
    sources = REPORT['sources']
    sources['sheets'] = sheet_records
    sources['paper_size_groups'] = [
        {'size_mm_unoriented': list(key), 'sheet_ids': [_id(s.Id) for s in group]}
        for key, group in sorted(sizes.items())]
    sources['paper_size_method'] = ('SHEET_WIDTH / SHEET_HEIGHT on title-block '
                                   'instances; unoriented pairs rounded to 1 mm.')
    for key, view in selected.items():
        sources[key] = _view_record(view) if view is not None else None
    schedule = selected['schedule']
    if schedule is not None:
        errors_before = len(sources.get('discovery_errors', []))
        instances = _collect('schedule placements', lambda:
                             DB.FilteredElementCollector(DOC)
                             .OfClass(DB.ScheduleSheetInstance))
        placements = [_id(i.OwnerViewId) for i in instances
                      if i.ScheduleId == schedule.Id and not i.IsTitleblockRevisionSchedule]
        placement_scan_ok = len(sources.get('discovery_errors', [])) == errors_before
        sources['schedule']['placed_on_sheet'] = (bool(placements)
                                                   if placement_scan_ok else None)
        if not placement_scan_ok:
            sources['schedule']['placement_note'] = 'Placement scan failed; placement is unknown.'
        sources['schedule']['sheet_ids'] = sorted(set(placements))
        definition = schedule.Definition
        sources['schedule']['is_key_schedule'] = bool(definition.IsKeySchedule)
        sources['schedule']['is_material_takeoff'] = bool(definition.IsMaterialTakeoff)
    mixed = []
    if len(sizes) >= 2:
        for key in sorted(sizes):
            mixed.append(sizes[key][0])
            if len(mixed) == 3:
                break
        for sheet in sheets:
            if len(mixed) == 3:
                break
            if _id(sheet.Id) not in [_id(s.Id) for s in mixed] and _id(sheet.Id) in [
                    _id(s.Id) for group in sizes.values() for s in group]:
                mixed.append(sheet)
    sources['mixed_pdf_sheet_ids_in_order'] = [_id(s.Id) for s in mixed]
    sources['missing'] = [key for key, view in selected.items() if view is None]
    if not sheets:
        sources['missing'].append('non-placeholder sheets')
    if len(sizes) < 2:
        sources['missing'].append('two different readable paper sizes')
    sources['notes'] = ['Perspective view inventoried only; no perspective '
                        'export test is specified in this probe.']
    for missing in sources['missing']:
        _print('Missing source: **{0}**'.format(missing))
    return sheets, selected, mixed


def _environment(app):
    env = REPORT['environment']
    for prop in ['VersionNumber', 'VersionBuild', 'SubVersionNumber']:
        try:
            env[prop] = _text(getattr(app, prop)) if hasattr(app, prop) else None
        except Exception as ex:
            env[prop] = {'error': _error(ex)}
    env.update({'document_title': _text(DOC.Title),
                'is_workshared': bool(DOC.IsWorkshared),
                'is_modified_at_start': bool(DOC.IsModified),
                'is_modifiable_at_start': bool(DOC.IsModifiable),
                'is_read_only': bool(DOC.IsReadOnly)})
    try:
        from pyrevit import versionmgr
        env['pyrevit_version'] = _text(versionmgr.get_pyrevit_version().get_formatted())
    except Exception as ex:
        env['pyrevit_version'] = None
        env['pyrevit_version_error'] = _error(ex)


# A deliberately limited raw-byte probe, with occurrence offsets retained.
# Plain r'' patterns: IronPython 2.7 has no rb'' prefix; a file read in 'rb'
# mode is a str there, so a str pattern matches its bytes.
_NUMBER = r'([-+]?(?:\d+(?:\.\d*)?|\.\d+))'
_MEDIABOX = re.compile(r'/MediaBox\s*\[\s*' + _NUMBER + r'\s+' + _NUMBER
                       + r'\s+' + _NUMBER + r'\s+' + _NUMBER + r'\s*\]')


def _media_boxes(row, folder, expected_pages=1):
    row['pdf_media_boxes'] = []
    for name in sorted(_snapshot(folder)):
        if not name.lower().endswith('.pdf'):
            continue
        with open(os.path.join(folder, name), 'rb') as handle:
            data = handle.read()
        boxes = []
        for index, match in enumerate(_MEDIABOX.finditer(data)):
            coords = [float(n) for n in match.groups()]
            width = abs(coords[2] - coords[0]) * 25.4 / 72.0
            height = abs(coords[3] - coords[1]) * 25.4 / 72.0
            orientation = ('landscape' if width > height else 'portrait'
                           if height > width else 'square')
            box = {'occurrence': index + 1, 'byte_offset': match.start(),
                   'coordinates_points': coords, 'width_mm': round(width, 3),
                   'height_mm': round(height, 3), 'orientation': orientation}
            boxes.append(box)
            row['notes'].append('{0} box {1}: {2:.2f} x {3:.2f} mm {4}'.format(
                name, index + 1, width, height, orientation))
        row['pdf_media_boxes'].append({'file': name, 'boxes': boxes})
        if len(boxes) != expected_pages:
            row['notes'].append('{0}: {1} raw boxes for {2} requested pages; '
                                'page sizes not fully established.'.format(
                                    name, len(boxes), expected_pages))
    row['notes'].append('Raw byte occurrence order; inherited/compressed/indirect '
                        'boxes and /Rotate are not resolved.')


def _pdf(row, folder, views, name, combine=True, a3_name=None):
    options = DB.PDFExportOptions()
    try:
        options.Combine = combine
        options.FileName = name
        options.PaperFormat = DB.ExportPaperFormat.Default
        if a3_name is not None:
            options.PaperFormat = Enum.Parse(clr.GetClrType(DB.ExportPaperFormat), a3_name)
            options.PaperOrientation = DB.PageOrientationType.Landscape
            options.ZoomType = DB.ZoomType.FitToPage
        return _export(row, folder, name,
                       lambda: DOC.Export(folder, _ids(views), options), '.pdf')
    finally:
        options.Dispose()


def _pdf_named(row, folder, sheet, name, combine):
    row['source_ids'] = [_id(sheet.Id)]
    _pdf(row, folder, [sheet], name, combine)
    if combine:
        present = os.path.isfile(os.path.join(folder, name + '.pdf'))
        row['expected_file_present'] = present
        row['check_failed'] = not present
        row['notes'].append('{0}.pdf appeared: {1}'.format(name, present))
    else:
        row['notes'].append('Combine=False; actual Revit filenames are in files. '
                            'Requested FileName=' + name)


def _pdf_mixed(row, folder, mixed):
    row['source_ids_in_order'] = [_id(s.Id) for s in mixed]
    _pdf(row, folder, mixed, 'P3 mixed sizes')
    _media_boxes(row, folder, len(mixed))


def _pdf_timing(row, folder, sheets, separate):
    row['N'] = len(sheets)
    row['source_ids_in_order'] = [_id(s.Id) for s in sheets]
    started = time.time()
    if separate:
        for index, sheet in enumerate(sheets):
            try:
                _pdf(row, folder, [sheet], 'P4 {0:03d}'.format(index + 1))
            except Exception as ex:
                row['exports'].append({'label': 'P4 {0:03d}'.format(index + 1),
                                       'ok': False, 'error': _error(ex),
                                       'api_return': None, 'files': [], 'seconds': 0.0})
            if (index + 1) % 10 == 0 or index + 1 == len(sheets):
                _print('P4 separate progress: **{0}/{1}**'.format(index + 1, len(sheets)))
            if REPORT['safety_stop']:
                row['check_failed'] = True
                break
    else:
        _print('P4 batch: exporting **{0}** sheets in one call.'.format(len(sheets)))
        _pdf(row, folder, sheets, 'P4 batch ignored', False)
    row['timing_seconds_including_manifests'] = round(time.time() - started, 6)
    row['notes'].append('N={0}; elapsed={1:.3f}s; API-only seconds also recorded.'.format(
        len(sheets), row['timing_seconds_including_manifests']))


def _pdf_view(row, folder, view, a3_name):
    row['source'] = _view_record(view)
    row['paper_format'] = a3_name or 'Default'
    if a3_name:
        row['notes'].append('PaperOrientation=Landscape; ZoomType=FitToPage.')
    _pdf(row, folder, [view], row['test'], True, a3_name)
    _media_boxes(row, folder)


def _dwg_options(row):
    names = list(DB.BaseExportOptions.GetPredefinedSetupNames(DOC))
    row['setup_names'] = [_text(n) for n in names]
    row['selected_setup'] = _text(names[0]) if names else None
    options = (DB.DWGExportOptions.GetPredefinedOptions(DOC, names[0])
               if names else DB.DWGExportOptions())
    if options is None:
        raise RuntimeError('GetPredefinedOptions returned null for the first DWG setup.')
    row['notes'].append('DWG setup: ' + (row['selected_setup'] or '(default options)'))
    return options


def _dwg_setups(row, folder):
    options = _dwg_options(row)
    options.Dispose()
    row['notes'].append('Available setups: ' + ', '.join(row['setup_names']))


def _dwg(row, folder, view, name, merged):
    row['source'] = _view_record(view)
    row['merged_views'] = merged
    options = _dwg_options(row)
    try:
        options.MergedViews = merged
        _export(row, folder, name,
                lambda: DOC.Export(folder, name, _ids([view]), options), '.dwg')
    finally:
        options.Dispose()


def _dgn(row, folder, sheet):
    # BaseExportOptions lists DWG/DXF setups, not DGN setups (2023 reference).
    names = list(DB.DGNExportOptions.GetPredefinedSetupNames(DOC))
    row['setup_names'] = [_text(n) for n in names]
    row['selected_setup'] = _text(names[0]) if names else None
    row['source'] = _view_record(sheet)
    options = (DB.DGNExportOptions.GetPredefinedOptions(DOC, names[0])
               if names else DB.DGNExportOptions())
    if options is None:
        raise RuntimeError('GetPredefinedOptions returned null for the first DGN setup.')
    try:
        _export(row, folder, 'G1 sheet',
                lambda: DOC.Export(folder, 'G1 sheet', _ids([sheet]), options), '.dgn')
    finally:
        options.Dispose()


def _dwf(row, folder, sheet):
    row['source'] = _view_record(sheet)
    row['notes'].append('No transaction opened; exact export exception retained.')
    views = DB.ViewSet()
    options = DB.DWFExportOptions()
    try:
        views.Insert(sheet)
        _export(row, folder, 'F1 sheet',
                lambda: DOC.Export(folder, 'F1 sheet', views, options), '.dwf')
    finally:
        options.Dispose()
        views.Dispose()


def _images(row, folder, views):
    row['sources'] = [_view_record(v) for v in views]
    row['notes'].append('FilePath prefix=I1 prefix; PixelSize=1600; FitDirection=Horizontal.')
    if len(views) < 2:
        row['notes'].append('Partial source set: sheet or orthographic 3D is missing.')
    options = DB.ImageExportOptions()
    try:
        options.FilePath = os.path.join(folder, 'I1 prefix')
        options.ExportRange = DB.ExportRange.SetOfViews
        options.SetViewsAndSheets(_ids(views))
        options.PixelSize = 1600
        options.FitDirection = DB.FitDirectionType.Horizontal
        options.ZoomType = DB.ZoomFitType.FitToPage
        options.HLRandWFViewsFileType = DB.ImageFileType.PNG
        options.ShadowViewsFileType = DB.ImageFileType.PNG
        _export(row, folder, 'I1 images', lambda: DOC.ExportImage(options), '.png')
    finally:
        options.Dispose()


def _nwc(row, folder, view):
    row['source'] = _view_record(view)
    options = DB.NavisworksExportOptions()
    try:
        options.ExportScope = DB.NavisworksExportScope.View
        options.ViewId = view.Id
        _export(row, folder, 'N1 ortho',
                lambda: DOC.Export(folder, 'N1 ortho', options), '.nwc')
    finally:
        options.Dispose()


def _ifc_options(view, schema):
    options = DB.IFCExportOptions()
    options.FileVersion = getattr(DB.IFCVersion, schema)
    options.FilterViewId = view.Id
    options.AddOption('StoreIFCGUID', 'false')
    return options


def _ifc_no_transaction(row, folder, view):
    options = _ifc_options(view, 'IFC2x3CV2')
    try:
        row['notes'].append('Expected an exception from Export with no transaction.')
        attempt = _export(row, folder, 'X1 no transaction',
                          lambda: DOC.Export(folder, 'X1 no transaction', options), '.ifc')
        row['expected_exception_observed'] = attempt['error'] is not None
        row['notes'].append('Exception observed: {0}'.format(
            row['expected_exception_observed']))
        if not row['expected_exception_observed']:
            row['notes'].append('Unexpected: the no-transaction call did not throw.')
    finally:
        options.Dispose()


def _ifc_rollback(row, folder, view, schema):
    global ACTIVE_IFC_TRANSACTION
    row['schema'] = schema
    row['source'] = _view_record(view)
    row['doc_is_modified_before'] = bool(DOC.IsModified)
    row['rollback_return'] = None
    row['rollback_attempted'] = False
    row['transaction_status'] = None
    row['notes'].append('StoreIFCGUID=false; no commit; rollback required.')
    options = _ifc_options(view, schema)
    transaction = None
    started = False
    try:
        transaction = DB.Transaction(DOC, 'P0 IFC probe')
        ACTIVE_IFC_TRANSACTION = transaction
        start_status = transaction.Start()
        started = start_status == DB.TransactionStatus.Started
        row['transaction_start_return'] = _text(start_status)
        if not started:
            raise RuntimeError('IFC transaction did not start: ' + _text(start_status))
        _export(row, folder, schema,
                lambda: DOC.Export(folder, row['test'], options), '.ifc')
    finally:
        # RollBack is deliberately explicit here: its return is part of P0's
        # evidence. No shared safe_rollback wrapper, commit or other transaction.
        status = None
        if transaction is not None:
            try:
                status = transaction.GetStatus()
            except Exception as ex:
                row['status_before_rollback_error'] = _error(ex)
            try:
                if status != DB.TransactionStatus.RolledBack and (
                        started or status == DB.TransactionStatus.Started):
                    row['rollback_attempted'] = True
                    row['rollback_return'] = _text(transaction.RollBack())
            except Exception as ex:
                row['rollback_error'] = _error(ex)
            try:
                status = transaction.GetStatus()
                row['transaction_status'] = _text(status)
            except Exception as ex:
                row['transaction_status_error'] = _error(ex)
            verified = (row['rollback_return'] == 'RolledBack'
                        and status == DB.TransactionStatus.RolledBack)
            row['rollback_verified'] = verified
            if not verified:
                row['check_failed'] = True
                REPORT['safety_stop'] = ('IFC rollback was not verified for '
                                         + row['test'] + '; no further exports.')
                row['notes'].append(REPORT['safety_stop'])
            if status in (DB.TransactionStatus.RolledBack,
                          DB.TransactionStatus.Uninitialized):
                transaction.Dispose()
                ACTIVE_IFC_TRANSACTION = None
        row['doc_is_modified_after'] = bool(DOC.IsModified)
        row['doc_is_modifiable_after'] = bool(DOC.IsModifiable)
        if (row['doc_is_modified_after'] != row['doc_is_modified_before']
                or row['doc_is_modifiable_after']):
            row['check_failed'] = True
            REPORT['safety_stop'] = 'IFC document state changed after rollback.'
            row['notes'].append(REPORT['safety_stop'])
        row['notes'].append('RollBack()={0}; GetStatus()={1}; IsModified {2} -> {3}'.format(
            row['rollback_return'], row['transaction_status'],
            row['doc_is_modified_before'], row['doc_is_modified_after']))
        options.Dispose()


def _execute():
    global DOC
    uiapp = __revit__  # noqa: F821
    uidoc = uiapp.ActiveUIDocument
    if uidoc is None:
        raise RuntimeError('Open a project document before running Export Probe.')
    DOC = uidoc.Document
    _environment(uiapp.Application)
    if DOC.IsFamilyDocument:
        raise RuntimeError('Export Probe needs a project, not a family document.')
    _no_transaction()
    sheets, selected, mixed = _discover()
    _write_reports()
    sheet = sheets[0] if sheets else None
    ortho = selected['ortho_3d']
    no_sheet = None if sheet is not None else 'No non-placeholder sheet.'
    pdf_reason = None
    if int(uiapp.Application.VersionNumber) < 2022 or not hasattr(DB, 'PDFExportOptions'):
        pdf_reason = 'PDF requires Revit 2022+ and PDFExportOptions.'
    a3_name = None
    if pdf_reason is None:
        try:
            names = list(Enum.GetNames(clr.GetClrType(DB.ExportPaperFormat)))
            REPORT['environment']['ExportPaperFormat_names'] = [_text(n) for n in names]
            a3_names = [n for n in names if 'A3' in _text(n).upper()]
            a3_name = a3_names[0] if a3_names else None
            _print('ExportPaperFormat names: ' + ', '.join(_text(n) for n in names))
        except Exception as ex:
            REPORT['environment']['pdf_capability_error'] = _error(ex)
            pdf_reason = 'PDF paper-format capability lookup failed; see environment error.'
    _run_test('P1', lambda r, f: _pdf_named(r, f, sheet, 'P1 custom name', True),
              pdf_reason or no_sheet)
    _run_test('P2', lambda r, f: _pdf_named(r, f, sheet, 'P2 should be ignored', False),
              pdf_reason or no_sheet)
    _run_test('P3', lambda r, f: _pdf_mixed(r, f, mixed), pdf_reason or
              (None if len(mixed) == 3 else 'Need three sheets with at least two readable paper sizes.'))
    timing_sheets = sheets[:200]
    _run_test('P4_separate', lambda r, f: _pdf_timing(r, f, timing_sheets, True),
              pdf_reason or no_sheet)
    _run_test('P4_batch', lambda r, f: _pdf_timing(r, f, timing_sheets, False),
              pdf_reason or no_sheet)
    for key in ['floor_plan', 'ortho_3d', 'schedule']:
        view = selected[key]
        missing = None if view is not None else 'Missing source: ' + key
        _run_test('P5_' + key + '_Default',
                  lambda r, f: _pdf_view(r, f, view, None), pdf_reason or missing)
        _run_test('P5_' + key + '_A3',
                  lambda r, f: _pdf_view(r, f, view, a3_name), pdf_reason or missing or
                  (None if a3_name is not None else 'No ExportPaperFormat name contains A3.'))
    _run_test('D1', _dwg_setups)
    _run_test('D2', lambda r, f: _dwg(r, f, sheet, 'D2 sheet', False), no_sheet)
    _run_test('D3', lambda r, f: _dwg(r, f, sheet, 'D3 merged', True), no_sheet)
    for key in ['floor_plan', 'ortho_3d', 'schedule']:
        view = selected[key]
        _run_test('D4_' + key, lambda r, f: _dwg(r, f, view, r['test'], False),
                  None if view is not None else 'Missing source: ' + key)
    _run_test('G1', lambda r, f: _dgn(r, f, sheet), no_sheet)
    _run_test('F1', lambda r, f: _dwf(r, f, sheet), no_sheet)
    image_views = [v for v in [sheet, ortho] if v is not None]
    _run_test('I1', lambda r, f: _images(r, f, image_views),
              None if image_views else 'No sheet or orthographic 3D view.')

    def navisworks(row, folder):
        available = DB.OptionalFunctionalityUtils.IsNavisworksExporterAvailable()
        REPORT['environment']['navisworks_exporter_available'] = bool(available)
        if not available:
            row['skipped'] = True
            row['check_failed'] = True
            row['notes'].append('Navisworks exporter is not available.')
        elif ortho is None:
            row['skipped'] = True
            row['check_failed'] = True
            row['notes'].append('No orthographic 3D view.')
        else:
            _nwc(row, folder, ortho)

    _run_test('N1', navisworks)
    no_ortho = None if ortho is not None else 'No orthographic 3D view.'
    _run_test('X1', lambda r, f: _ifc_no_transaction(r, f, ortho), no_ortho)
    _run_test('X2_IFC2x3CV2', lambda r, f: _ifc_rollback(r, f, ortho, 'IFC2x3CV2'), no_ortho)
    _run_test('X2_IFC4RV', lambda r, f: _ifc_rollback(r, f, ortho, 'IFC4RV'), no_ortho or
              (None if hasattr(DB.IFCVersion, 'IFC4RV') else 'IFCVersion.IFC4RV unavailable.'))


def main():
    global RUN_FOLDER
    # These are intentionally the first two output lines (cached ribbon
    # tooltips cannot establish which checkout Revit actually loaded).
    _print('Export Probe - Version = {0} (pending test)'.format(VERSION))
    _print('Script: `{0}`'.format(SCRIPT_PATH))
    try:
        RUN_FOLDER = _create_run_folder()
        _write_reports()
        _print('Run folder: `{0}`'.format(RUN_FOLDER))
        if BOOTSTRAP_ERROR:
            raise RuntimeError('Revit/pyRevit imports failed:\n' + BOOTSTRAP_ERROR)
        _execute()
    except Exception as ex:
        REPORT['fatal_error'] = _error(ex)
        _print('Probe interrupted; partial report retained: ' + _cell(_text(ex)))
    finally:
        try:
            if DOC is not None:
                REPORT['environment']['is_modified_at_end'] = bool(DOC.IsModified)
                REPORT['environment']['is_modifiable_at_end'] = bool(DOC.IsModifiable)
        except Exception as ex:
            REPORT['final_state_error'] = _error(ex)
        _write_reports()
        _print(_table())
        if REPORT['safety_stop']:
            _print('**STOP: {0}**'.format(REPORT['safety_stop']))
        if RUN_FOLDER is not None:
            _print('Reports: `{0}`'.format(RUN_FOLDER))
            try:
                os.startfile(RUN_FOLDER)
            except Exception as ex:
                REPORT['notes'].append('Explorer failed: ' + _text(_error(ex)))
                _write_reports()
        if TaskDialog is not None:
            try:
                message = 'Export Probe finished. Review report.md and report.json.\n\n'
                if REPORT['fatal_error']:
                    message = 'Export Probe stopped. Partial reports were written.\n\n'
                message += (RUN_FOLDER or 'No writable report folder was available.')
                if REPORT['safety_stop']:
                    message += '\n\nSTOP: ' + REPORT['safety_stop']
                TaskDialog.Show('Export Probe - pending test', message)
            except Exception as ex:
                REPORT['notes'].append('Final dialog failed: ' + _text(_error(ex)))
                _write_reports()


if __name__ == '__main__':
    main()
