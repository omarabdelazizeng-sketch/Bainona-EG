# -*- coding: utf-8 -*-
__title__ = 'Sheet Studio'
__author__ = 'Omar Abdelaziz'
__doc__ = """Version = 1.4.1.0
Stage sheet edits, modify names, swap title blocks, delete and duplicate sheets.

How-To:
Search or combine sidebar filters. Tick sheets and use Columns... to
choose parameters. Edit Number, Name or writable parameter cells, then Apply.
Clear Edits discards staged values. Modify Names stages a live preview.
Delete and Duplicate work on ticked sheets after edits are applied or cleared.
New Sheets plans sheets from Template, Views, Excel, or Placeholders.
In Placeholders, tick to duplicate, delete, or convert to real sheets.
In Revisions, stage revision inclusions/removals across sheets in a matrix.
Remove Clouds deletes revision clouds and tags by revision, sheet, and view.
Use Sets to save, add, remove, or delete View/Sheet Sets.
In Sheets, Export/Import Excel for round-trip parameter editing.
Refresh rereads the model and remembers your place. In Export, choose
PDF/DWG/DGN/DWF/Images/NWC/IFC/Schedules, naming, issue root, Folder Tree,
or record as an issue. Save named profiles to reuse all settings.
After an IFC + IDS check in Export, use Failing elements... to select or isolate non-compliant elements in a new 3D view.

Last Updates:
- [29.12.2026] pending test -- Tick boxes: one click ticks; Shift-click on a box ticks every row from the last clicked box to this one, in the order on screen; a click on a box in highlighted rows changes them all and keeps the highlight.
- [30.11.2026] 1.4.1.0 -- Export: only folders that receive a file are created; empty folders from the run and the ~stg- folder are removed.
- [30.11.2026] 1.4.0.0 -- Export settings: one card per format, shown only while that format is ticked.
- [30.11.2026] 1.3.0.0 -- A fresh launch starts with nothing ticked and no old export results; settings, profile and filters are kept.
- [30.11.2026] 1.2.0.0 -- Export: Shift+click ticks a range in the Export list and the view list.
- [30.11.2026] 1.1.0.0 -- Export: PDF Processing option (Vector / Raster); older profiles load as Vector.
- [22.11.2026] pending test -- Grid: Shift+click selects a range of rows, Space ticks/unticks the selected rows.
- [22.11.2026] pending test -- Tick grids: Shift-click range selection and Space toggle selected rows; preserve selection and skip protected rows.
- [22.11.2026] pending test -- Select failing elements: select or isolate in a new 3D view the Revit elements behind IDS-failing IFC entities.
- [22.11.2026] pending test -- Remove Clouds: remove revision clouds and tags by revision, sheet, and view while preserving revisions and sheet assignments.
- [16.11.2026] 1.0.0.0 -- first release, verified live in Revit 2025: Sheets editing, New Sheets, Placeholders, Revisions, Export (PDF, DWG + AutoCAD clean-up, DGN, DWF, images, IFC + IDS check, Schedules to Excel), issue register.
"""
import os
import traceback
import datetime
import io
import json

# Import pyRevit before ss_window (which imports wpf); see ss_window.py.
from pyrevit import script as _pyrevit_paths  # noqa: F401
import time

DEBUG = os.environ.get('BAINONA_SHEET_STUDIO_DEBUG', '').lower() in ('1', 'true')


def _diagnostic(message):
    # First output line proves exactly which installed copy is executing.
    from pyrevit import script as pyscript
    output = pyscript.get_output()
    output.print_md('Sheet Studio 1.4.1.0 | {0}'.format(os.path.abspath(__file__)))
    output.print_md(message)


def _project_tokens(doc):
    info = doc.ProjectInformation
    return {'Project Number': info.Number or '', 'Project Name': info.Name or ''}


def _collect_printable_views(doc, snapshot, include_schedules=False):
    """Lazy, read-only collector. Its result contains no Revit API objects."""
    from Autodesk.Revit import DB
    from bainona.ids import id_int
    from bainona.sheet_studio_logic import natural_sort_key
    placement_sheets, sheet_numbers = {}, {}
    for sheet in snapshot['rows']:
        if sheet.get('is_placeholder'):
            continue
        sheet_numbers[sheet['id']] = sheet['number']
        for content in sheet.get('placed_contents', []):
            if content.get('kind') in ('View', 'Schedule'):
                placement_sheets.setdefault(content['id'], []).append(sheet['id'])
    memberships = {}
    for saved in DB.FilteredElementCollector(doc).OfClass(DB.ViewSheetSet):
        for view in saved.Views:
            memberships.setdefault(id_int(view.Id), []).append(saved.Name)
    rows = []
    project_tokens = snapshot.get('project_tokens', {})
    for view in DB.FilteredElementCollector(doc).OfClass(DB.View):
        if (isinstance(view, (DB.ViewSheet, DB.ViewSchedule)) or view.IsTemplate
                or 'Schedule' in str(view.ViewType) or not view.CanBePrinted):
            continue
        vid = id_int(view.Id)
        try:
            name = view.Name
        except AttributeError:
            name = DB.Element.Name.GetValue(view)
        sheet_ids = sorted(set(placement_sheets.get(vid, [])))
        number = u', '.join(sorted(set(sheet_numbers[sid] for sid in sheet_ids), key=natural_sort_key))
        view_type = str(view.ViewType)
        tokens = dict(project_tokens)
        tokens.update({'View Name': name, 'View Type': view_type, 'Sheet Number': number})
        rows.append({'id': vid, 'unique_id': view.UniqueId, 'number': number,
                     'name': name, 'view_type': view_type, 'source': 'view',
                     'sheet_ids': sheet_ids, 'sets': sorted(memberships.get(vid, [])),
                     'size': 'Auto', 'orientation': 'Auto', 'params': {},
                     'token_values': tokens})
    if include_schedules:
        for sched in DB.FilteredElementCollector(doc).OfClass(DB.ViewSchedule):
            if sched.IsTemplate:
                continue
            if getattr(sched, 'IsTitleblockRevisionSchedule', False):
                continue
            type_name = sched.__class__.__name__
            if (type_name == 'PanelScheduleView' or
                    getattr(sched, 'IsPanelSchedule', False) or
                    'PanelSchedule' in type_name or
                    'PanelSchedule' in str(getattr(sched, 'ViewType', ''))):
                continue
            vid = id_int(sched.Id)
            try:
                name = sched.Name
            except AttributeError:
                name = DB.Element.Name.GetValue(sched)
            sheet_ids = sorted(set(placement_sheets.get(vid, [])))
            number = u', '.join(sorted(set(sheet_numbers[sid] for sid in sheet_ids), key=natural_sort_key))
            view_type = 'Schedule'
            tokens = dict(project_tokens)
            tokens.update({'View Name': name, 'View Type': view_type, 'Sheet Number': number})
            rows.append({'id': vid, 'unique_id': sched.UniqueId, 'number': number,
                         'name': name, 'view_type': view_type, 'source': 'view',
                         'sheet_ids': sheet_ids, 'sets': sorted(memberships.get(vid, [])),
                         'size': 'Auto', 'orientation': 'Auto', 'params': {},
                         'token_values': tokens, 'is_schedule': True})
    return sorted(rows, key=lambda row: (natural_sort_key(row['name']), row['id']))


def _write_export_csv(path, manifest):
    """UTF-8 with BOM is readable by Excel and supports Arabic under IronPython."""
    try:
        text_type = unicode
    except NameError:
        text_type = str

    def field(value):
        value = u'' if value is None else text_type(value)
        return u'"' + value.replace(u'"', u'""') + u'"'

    parent = os.path.dirname(path)
    if not os.path.isdir(parent):
        os.makedirs(parent)
    with io.open(path, 'w', encoding='utf-8', newline='') as stream:
        stream.write(u'\ufeff')
        stream.write(u'file,state,size,seconds,reason\r\n')
        for record in manifest.get('files', []):
            stream.write(u','.join(field(record.get(key)) for key in
                                  ('relative_path', 'state', 'size_bytes', 'duration_s', 'reason')) + u'\r\n')


def _manifest_result(manifest, job_rows, root, preview_signatures=None):
    """Translate primary and companion manifest records back into detached UI state."""
    by_job, results = {}, {}
    records = manifest.get('files', [])
    errors = manifest.get('errors', [])
    for record in records:
        by_job.setdefault(record.get('job_id', ''), []).append(record)
    for job_id, keys in job_rows.items():
        files = by_job.get(job_id, [])
        primary = next((r for r in files if r.get('is_primary')), None)
        if primary is None:
            primary = {'state': 'failed', 'reason': u'; '.join(errors) or 'No primary file was reported.'}
        state = primary.get('state', 'failed')
        reason = primary.get('reason') or ''
        if state == 'planned':
            state = 'failed'
            reason = u'; '.join(errors) or 'Export preflight did not pass.'
        companion_failures = [r for r in files if not r.get('is_primary') and r.get('state') == 'failed']
        if companion_failures:
            state = 'failed'
            reason = u'; '.join(r.get('reason') or 'Companion export failed.' for r in companion_failures)
        relative_path = primary.get('relative_path', '')
        companions = [r for r in files if not r.get('is_primary') and r.get('state') == 'exported']
        xrefs = sum(r.get('relative_path', r.get('filename', '')).lower().endswith('.dwg') for r in companions)
        item = {'state': state, 'reason': reason,
                'companion_count': len(companions), 'xref_count': xrefs,
                'other_companion_count': len(companions) - xrefs,
                'relative_path': relative_path,
                'full_path': os.path.join(root, relative_path) if relative_path else '',
                'stem': primary.get('stem', ''), 'size_bytes': primary.get('size_bytes'),
                'duration_s': primary.get('duration_s'),
                'ids_check': primary.get('ids_check'),
                'preview_signature': (preview_signatures or {}).get(job_id, '')}
        for key in keys:
            results[key] = dict(item)
    counts = dict((state, sum(1 for job_id in job_rows if
                             results[job_rows[job_id][0]]['state'] == state))
                  for state in ('exported', 'failed', 'skipped'))
    details = [u'{0}: {1} — {2}'.format(r.get('relative_path', r.get('filename', '')),
                                       r.get('state', ''), r.get('reason') or 'No reason was reported.')
               for r in records if r.get('state') != 'exported']
    details.extend(error for error in errors if error not in details)
    companion_count = sum(1 for r in records if not r.get('is_primary') and r.get('state') == 'exported')
    def counted(n, word):
        return u'{0} {1}{2}'.format(n, word, '' if n == 1 else 's')

    summary = u'{0} exported{1}, {2} failed, {3} skipped'.format(
        counted(counts['exported'], 'file'),
        u' (+{0})'.format(counted(companion_count, 'companion file')) if companion_count else u'',
        counts['failed'], counts['skipped'])
    return results, {'summary': summary, 'details': details, 'unresolved': False}


def _remove_created_empty_folders(created):
    """Remove folders this run created that stayed empty. Never raises."""
    try:
        from bainona.folder_tree import remove_empty_folders
        remove_empty_folders(created)
    except Exception:
        if DEBUG:
            _diagnostic(traceback.format_exc())


def _do_export(doc, uiapp, payload, state):
    """Called only after the modal editor closes; all export API calls stay here."""
    from bainona.export_model import ExportJob
    from bainona.sheet_export import run_export, RevitExportAdapter
    from ss_progress import OA_ExportProgressWindow
    root = payload.get('root', '')
    if not root or not os.path.isabs(root):
        return {'summary': 'Choose an absolute export folder.', 'details': [], 'unresolved': False}

    issue_info = payload.get('issue', {})
    record_issue_flag = bool(issue_info.get('record'))
    issue = None
    if record_issue_flag:
        from bainona.issue_register import new_issue
        issue_root = root
        purpose = issue_info.get('purpose', 'Tender')
        issued_to = issue_info.get('issued_to', '')
        user_name = getattr(getattr(uiapp, 'Application', None), 'Username', 'User')
        issue = new_issue(issue_root, purpose, issued_to,
                          user=user_name,
                          model_title=doc.Title,
                          model_key=getattr(doc, 'PathName', None) or doc.Title)
        actual_root = issue['folder']
    else:
        actual_root = root

    jobs, job_rows, preview_signatures = [], {}, {}
    shared_options = payload.get('options', {})
    for item in payload.get('jobs', []):
        fmt = item.get('format', item.get('fmt', '')).lower()
        options = dict(shared_options.get(fmt, {}))
        options.update(item.get('options', {}))
        job = ExportJob(fmt, item.get('member_ids', []), item.get('primary_stem', item.get('stem', '')),
                        item.get('target_folder', item.get('folder', '')), options, item.get('job_id'))
        jobs.append(job)
        keys = item.get('row_keys', [])
        if not keys and item.get('key'):
            keys = [item['key']]
        # Grouped PDF rows have a synthetic job id as well as their individual
        # source keys. Retain both so either queue representation can show it.
        job_rows[job.job_id] = list(keys) + ([job.job_id] if job.job_id not in keys else [])
        preview_signatures[job.job_id] = item.get('preview_signature', '')
    if not jobs:
        return {'summary': 'No files are selected for export.', 'details': [], 'unresolved': False}
    progress = OA_ExportProgressWindow(jobs, doc.Title, uiapp.MainWindowHandle)
    now = datetime.datetime.now()
    stamp = now.strftime('%Y%m%d-%H%M%S-') + str(now.microsecond).zfill(6)
    manifest_path = os.path.join(actual_root, '_bainona', 'export-' + stamp + '.json')
    created = []  # folders THIS run created; emptied ones are removed in finally
    try:
        progress.Show()
        progress.pump()
        from bainona.folder_tree import creation_paths, get_folders_to_create, make_folders
        # Only folders that receive a file are created: computed from the jobs.
        relative_folders = get_folders_to_create([j.target_folder for j in jobs])
        relative_files = [(j.target_folder + '/' if j.target_folder else '') +
                          j.primary_stem + '.' + j.format for j in jobs]
        # Validate the complete list before creating anything; recheck each path
        # immediately before mkdir in case an existing junction has changed.
        creation_paths(actual_root, relative_folders, relative_files)
        make_folders(actual_root, created)
        for relative in relative_folders:
            full = creation_paths(actual_root, [relative], relative_files)[0]
            make_folders(full, created)
        manifest = run_export(jobs, actual_root, RevitExportAdapter(doc, uiapp=uiapp),
                              on_progress=progress.update_progress, should_cancel=progress.should_cancel,
                              existing_policy=payload.get('policy', 'overwrite'), manifest_path=manifest_path,
                              user=getattr(getattr(uiapp, 'Application', None), 'Username', 'User'),
                              document_info={'title': doc.Title, 'path': getattr(doc, 'PathName', '')},
                              profile_name=payload.get('profile', 'Office default'))
    except Exception as ex:
        # A failed output directory or manifest write must still reopen the editor.
        reason = str(ex)
        recovery_details = []
        recovered = {'files': [], 'errors': [reason]}
        if os.path.isfile(manifest_path):
            try:
                with io.open(manifest_path, 'r', encoding='utf-8') as stream:
                    saved = json.load(stream)
                if isinstance(saved, dict) and isinstance(saved.get('files'), list):
                    recovered = saved
                    recovered.setdefault('errors', []).append(reason)
            except Exception as recovery_error:
                recovery_details.append('Could not reread export manifest: ' + str(recovery_error))
        results, report = _manifest_result(recovered, job_rows, actual_root, preview_signatures)
        state.setdefault('export_results', {}).update(results)
        return {'summary': 'Export stopped: ' + reason,
                'details': report['details'] + recovery_details + [traceback.format_exc()], 'unresolved': False}
    finally:
        _remove_created_empty_folders(created)
        progress.finish()
    results, report = _manifest_result(manifest, job_rows, actual_root, preview_signatures)
    state.setdefault('export_results', {}).update(results)
    for f in (manifest or {}).get('files', []):
        if f.get('ids_check'):
            state['last_ids_result'] = f['ids_check']
            specs = f['ids_check'].get('specifications') or []
            if any(s.get('status') == 'fail' and bool(s.get('failures')) for s in specs):
                break

    exported_any = any(f.get('state') == 'exported' and f.get('is_primary', True)
                       for f in (manifest or {}).get('files', []))
    if record_issue_flag and issue is not None and not exported_any:
        # An issue with no files would be a false record (seen live after a failed run).
        report['summary'] += u" · No files exported, so no issue was recorded"
    elif record_issue_flag and issue is not None:
        try:
            from bainona.issue_register import record_issue, regenerate_register
            members = payload.get('members', [])
            record_issue(issue, manifest, members)
            reg_result = regenerate_register(issue_root)
            if reg_result.get('status') == 'update_pending':
                report['details'].append(u"Issue Register.xlsx is open in Excel — it will update on the next issue")
                report['summary'] += u" · Issue {0} recorded (Register update pending)".format(issue['issue_id'])
                state['issue_update_pending'] = True
            else:
                report['summary'] += u" · Issue {0} recorded".format(issue['issue_id'])
        except Exception as issue_err:
            report['details'].append("Issue recording error: " + str(issue_err))

    if payload.get('report_csv'):
        try:
            _write_export_csv(os.path.join(actual_root, '_bainona', 'export-' + stamp + '.csv'), manifest)
        except Exception as ex:
            report['details'].append('Could not write CSV export report: ' + str(ex))
            report['summary'] += ' (CSV report failed)'
    if payload.get('open_folder'):
        try:
            os.startfile(actual_root)
        except Exception as ex:
            report['details'].append('Could not open export folder: ' + str(ex))
    return report


def main():
    from bainona.sheet_data import collect_snapshot, load_parameter_values
    from bainona.ids import make_id
    from bainona.sheet_studio_logic import (load_json, normalise_state, preference_path,
                                            string_types, clear_selection_state)
    from ss_window import OA_SheetStudioWindow
    from pyrevit import forms
    uidoc = __revit__.ActiveUIDocument  # noqa: F821
    if uidoc is None or uidoc.Document.IsFamilyDocument:
        forms.alert('Open a Revit project to browse its sheets.', title='Sheet Studio')
        return
    doc = uidoc.Document
    try:
        state = normalise_state(load_json(preference_path('state')))
    except EnvironmentError:
        state = normalise_state(None)
    state = clear_selection_state(state)  # fresh launch only; reopen keeps ticks
    stored = load_json(preference_path('columns'), {})
    picked = stored.get('selected', []) if isinstance(stored, dict) else []
    picked = picked if isinstance(picked, list) else []
    picked = [key for key in picked if isinstance(key, string_types)]
    last_report, pending_edits, pending_revision_changes = None, [], {}
    while True:
        # Staged-only hidden columns must remain loaded across a modal reopen.
        pending_keys = [edit['key'] for edit in pending_edits if ':' in edit['key']]
        snapshot = collect_snapshot(doc, list(set(picked + pending_keys)), state['group_by'])
        snapshot['project_number'] = doc.ProjectInformation.Number or ''
        snapshot['project_name'] = doc.ProjectInformation.Name or ''
        valid_keys = set(spec['key'] for spec in snapshot['parameters'])
        picked = [key for key in picked if key in valid_keys]
        snapshot['selected_columns'] = picked
        # Setup names and exporter readiness
        from bainona.sheet_export import list_dwg_setups, RevitExportAdapter
        snapshot['dwg_setups'] = ['<Revit default>'] + list_dwg_setups(doc)
        snapshot['dgn_setups'] = ['<Revit default>'] + RevitExportAdapter.list_setups(doc, 'dgn')
        try:
            from Autodesk.Revit import DB
            if hasattr(DB, 'OptionalFunctionalityUtils') and hasattr(DB.OptionalFunctionalityUtils, 'IsNavisworksExporterAvailable'):
                snapshot['nwc_available'] = bool(DB.OptionalFunctionalityUtils.IsNavisworksExporterAvailable())
            else:
                snapshot['nwc_available'] = hasattr(DB, 'NavisworksExportOptions')
        except Exception:
            snapshot['nwc_available'] = False
        snapshot['project_tokens'] = _project_tokens(doc)
        snapshot['project_number'] = snapshot['project_tokens']['Project Number']
        snapshot['project_name'] = snapshot['project_tokens']['Project Name']
        for source in snapshot['rows']:
            source.setdefault('token_values', {}).update(snapshot['project_tokens'])
        sheet_ids = [row['id'] for row in snapshot['rows']]

        def parameter_loader(keys):
            # Reads are legal inside ShowDialog; the closure returns detached
            # plain values and never opens any transaction or changes the model.
            return load_parameter_values(doc, sheet_ids, keys)

        def view_loader(include_schedules=False):
            return _collect_printable_views(doc, snapshot, include_schedules=include_schedules)

        def cloud_loader():
            from bainona.revision_clouds_logic import collect_revision_clouds
            return collect_revision_clouds(doc)

        def element_map_loader():
            from bainona.ifc_element_map import build_ifc_element_map
            return build_ifc_element_map(doc)

        if DEBUG:
            _diagnostic('Snapshot timings (ms): {0}'.format(snapshot['timings']))
        started = time.time()
        window = OA_SheetStudioWindow(snapshot, state, __revit__.MainWindowHandle,  # noqa: F821
                                      parameter_loader=parameter_loader,
                                      view_loader=view_loader,
                                      last_report=last_report, pending_edits=pending_edits,
                                      pending_revision_changes=pending_revision_changes,
                                      cloud_loader=cloud_loader,
                                      element_map_loader=element_map_loader)
        if DEBUG:
            _diagnostic('Window construction (excluding Show): {0:.1f} ms'.format((time.time()-started)*1000))
        window.ShowDialog()
        state = window.session_state  # detached JSON-only state, no DB elements
        action, payload = window.result_action, window.result_payload
        picked = list(window._selected_columns)
        pending_edits = list(window.pending_edits)
        pending_revision_changes = dict(window.pending_revision_changes)
        if action == 'refresh':
            picked = payload.get('selected_columns', window._selected_columns)
            # Dispatch seam for later phases: execute here, then reopen with state.
            if DEBUG:
                _diagnostic('Refresh: {0}'.format(payload))
            continue
        if action == 'apply':
            from ss_actions import apply_edits
            submitted = payload.get('edits', pending_edits)
            last_report = apply_edits(doc, submitted)
            applied = set((item['id'], item['key']) for item in last_report['applied_edits'])
            pending_edits = [edit for edit in submitted if (edit['id'], edit['key']) not in applied]
        elif action == 'export':
            state['tab'] = 3
            # Defense in depth, including calls that bypass the window's guard.
            if pending_edits:
                last_report = {'summary': 'Apply or discard sheet edits before exporting.',
                               'details': [], 'unresolved': False}
            else:
                last_report = _do_export(doc, __revit__, payload, state)  # noqa: F821
        elif action in ('delete', 'duplicate'):
            # Defense in depth: no model action may bypass the window's guard.
            if pending_edits:
                last_report = {'summary': 'Apply or clear edits first', 'details': [], 'unresolved': False}
                continue
            if action == 'delete':
                from ss_actions import delete_sheets
                last_report = delete_sheets(uidoc, payload.get('ids', []), payload.get('delete_view_ids', []))
            else:
                from ss_actions import duplicate_sheets
                last_report = duplicate_sheets(doc, payload.get('ids', []), payload.get('options', {}))
                for sid in last_report['new_ids']:
                    sheet = doc.GetElement(make_id(sid))
                    if sheet is not None:
                        state['ticks'][str(sid)] = sheet.UniqueId
        elif action == 'new_sheets':
            planned = payload.get('planned', [])
            only_placeholders = bool(planned) and all(p.get('placeholder') for p in planned)
            state['tab'] = 1 if only_placeholders else 0
            from bainona.new_sheets import create_sheets
            last_report = create_sheets(doc, planned, payload.get('options', {}))
            if only_placeholders:
                last_report['summary'] = last_report['summary'].replace('sheets created', 'placeholders created').replace(
                    'sheet created', 'placeholder created')
            elif last_report.get('new_ids') and (state.get('search') or any(state.get('filters', {}).values())):
                # New sheets are ticked but may be hidden by the current search/filters.
                last_report['summary'] += u' · ticked; Reset all filters to see them'
            for sid in last_report.get('new_ids', []):
                sheet = doc.GetElement(make_id(sid))
                if sheet is not None:
                    state['ticks'][str(sid)] = sheet.UniqueId
            if last_report.get('new_ids'):
                state['scroll_anchor'] = str(last_report['new_ids'][0])
        elif action == 'convert_placeholders':
            state['tab'] = 1
            from bainona.new_sheets import convert_placeholders
            last_report = convert_placeholders(
                doc,
                payload.get('sheet_ids', []),
                payload.get('title_block_type_id'),
                payload.get('template_sheet_id'),
                payload.get('options', {})
            )
            for sid in last_report.get('converted_ids', []):
                sheet = doc.GetElement(make_id(sid))
                if sheet is not None:
                    state['ticks'][str(sid)] = sheet.UniqueId
        elif action == 'new_revision':
            try:
                state['tab'] = 2
                from bainona.revisions_engine import create_revision
                new_id = create_revision(
                    doc,
                    description=payload.get('description', ''),
                    date=payload.get('date', ''),
                    issued_to=payload.get('issued_to', ''),
                    issued_by=payload.get('issued_by', '')
                )
                rev = doc.GetElement(make_id(new_id))
                label = str(new_id)
                if rev is not None:
                    try:
                        label = rev.RevisionNumber or str(new_id)
                    except Exception:
                        try:
                            label = str(getattr(rev, 'SequenceNumber', new_id))
                        except Exception:
                            label = str(new_id)
                last_report = {
                    'summary': u'Created revision {0} ({1})'.format(
                        label, payload.get('description', '') or 'no description'),
                    'details': ['Created Revision element id {0}'.format(new_id)],
                    'unresolved': False,
                    'new_ids': [new_id],
                }
            except Exception as ex:
                # Engine errors (e.g. a set name taken meanwhile) go to the report
                # bar; an uncaught one would close Sheet Studio.
                last_report = {'summary': u'{0} failed: {1}'.format(action.replace('_', ' ').capitalize(), ex),
                               'details': [traceback.format_exc()], 'unresolved': False}
        elif action == 'apply_revisions':
            state['tab'] = 2
            from bainona.revisions_engine import apply_revision_changes
            submitted = payload.get('changes', pending_revision_changes)
            last_report = apply_revision_changes(doc, submitted)
            applied_sheets = set(last_report.get('applied_edits', []))
            pending_revision_changes = dict(
                (k, v) for k, v in submitted.items()
                if (k[0] if isinstance(k, tuple) else k) not in applied_sheets
            )
        elif action == 'remove_clouds':
            state['tab'] = 2
            from bainona.revision_clouds_logic import remove_revision_clouds
            last_report = remove_revision_clouds(doc, payload)
        elif action == 'save_set':
            try:
                from bainona.sheet_sets import save_set
                from bainona.sheet_studio_logic import counted
                name = payload.get('name', '')
                view_ids = payload.get('view_ids', [])
                overwrite = bool(payload.get('overwrite', False))
                saved_id = save_set(doc, name, view_ids, overwrite=overwrite)
                last_report = {
                    'summary': u"Saved View/Sheet Set '{0}' ({1})".format(name, counted(len(view_ids), 'member')),
                    'details': [u"Saved ViewSheetSet '{0}' [id {1}] with {2} members".format(name, saved_id, len(view_ids))],
                    'unresolved': False,
                    'new_ids': [saved_id],
                }
            except Exception as ex:
                # Engine errors (e.g. a set name taken meanwhile) go to the report
                # bar; an uncaught one would close Sheet Studio.
                last_report = {'summary': u'{0} failed: {1}'.format(action.replace('_', ' ').capitalize(), ex),
                               'details': [traceback.format_exc()], 'unresolved': False}
        elif action == 'delete_set':
            try:
                from bainona.sheet_sets import delete_set
                set_id = payload.get('set_id')
                name = payload.get('name', '')
                delete_set(doc, set_id)
                last_report = {
                    'summary': u"Deleted View/Sheet Set '{0}'".format(name),
                    'details': [u"Deleted ViewSheetSet '{0}' [id {1}]".format(name, set_id)],
                    'unresolved': False,
                }
            except Exception as ex:
                # Engine errors (e.g. a set name taken meanwhile) go to the report
                # bar; an uncaught one would close Sheet Studio.
                last_report = {'summary': u'{0} failed: {1}'.format(action.replace('_', ' ').capitalize(), ex),
                               'details': [traceback.format_exc()], 'unresolved': False}
        elif action in ('ids_select', 'ids_isolate'):
            state['tab'] = 3
            element_ids = payload.get('element_ids', [])
            not_found = payload.get('not_found', [])

            if not_found:
                from pyrevit import script as pyscript
                out = pyscript.get_output()
                out.print_md('### IDS Failing Elements Not Found in Revit')
                out.print_md('The following IFC entities could not be mapped to Revit elements (e.g. types, aggregates, or spatial containers):')
                for item in not_found:
                    out.print_md('- **{0}** (`{1}`)'.format(item.get('global_id', 'Unknown'), item.get('entity_type', 'Unknown')))

            if action == 'ids_select':
                if element_ids:
                    from Autodesk.Revit.DB import ElementId
                    from System.Collections.Generic import List as ClrList
                    from bainona.ids import make_id
                    clr_ids = ClrList[ElementId]()
                    for eid in element_ids:
                        clr_ids.Add(make_id(eid))
                    uidoc.Selection.SetElementIds(clr_ids)

                nf_msg = u" ({0} not found in Revit)".format(len(not_found)) if not_found else u""
                last_report = {
                    'summary': u"Selected {0} failing element{1} in Revit{2}".format(
                        len(element_ids), '' if len(element_ids) == 1 else 's', nf_msg
                    ),
                    'details': [u"Element IDs: {0}".format(', '.join(str(i) for i in element_ids))],
                    'unresolved': False,
                }
            elif action == 'ids_isolate':
                from Autodesk.Revit import DB
                from Autodesk.Revit.DB import (
                    Transaction, View3D, ViewFamilyType, ViewFamily, ElementId, TransactionStatus
                )
                from System.Collections.Generic import List as ClrList
                from bainona.ids import make_id
                from bainona.transactions import commit, safe_rollback, CommitFailed
                from oa_utils import make_unique_view_name

                collector = DB.FilteredElementCollector(doc).OfClass(ViewFamilyType)
                vft_3d = None
                for vft in collector:
                    if vft.ViewFamily == ViewFamily.ThreeDimensional:
                        vft_3d = vft
                        break

                if vft_3d is None:
                    last_report = {
                        'summary': 'Could not create 3D view: no 3D ViewFamilyType found in model.',
                        'details': [],
                        'unresolved': False,
                    }
                else:
                    stamp = datetime.datetime.now().strftime('%Y-%m-%d %H-%M')
                    desired_name = u"IDS failures {0}".format(stamp)
                    unique_name = make_unique_view_name(doc, desired_name)

                    t = Transaction(doc, 'Sheet Studio: IDS failures 3D view')
                    new_view = None
                    commit_status = None
                    try:
                        t.Start()
                        new_view = View3D.CreateIsometric(doc, vft_3d.Id)
                        new_view.Name = unique_name
                        commit_status = commit(t)
                    except CommitFailed as cf:
                        safe_rollback(t)
                        is_pending = (cf.status == TransactionStatus.Pending)
                        last_report = {
                            'summary': u"Transaction 'Sheet Studio: IDS failures 3D view' failed: {0}".format(cf),
                            'details': [traceback.format_exc()],
                            'unresolved': is_pending,
                        }
                    except Exception as ex:
                        safe_rollback(t)
                        last_report = {
                            'summary': u"Could not create 3D view: {0}".format(ex),
                            'details': [traceback.format_exc()],
                            'unresolved': False,
                        }

                    if new_view is not None and commit_status == TransactionStatus.Committed:
                        uidoc.ActiveView = new_view

                        tx_needed = True
                        clr_ids = ClrList[ElementId]()
                        for eid in element_ids:
                            clr_ids.Add(make_id(eid))

                        t2 = Transaction(doc, 'Sheet Studio: Isolate elements')
                        try:
                            t2.Start()
                            new_view.IsolateElementsTemporary(clr_ids)
                            commit(t2)
                        except CommitFailed as cf2:
                            if cf2.status != TransactionStatus.Pending:
                                safe_rollback(t2)
                            # Pending: no further API calls (no retry outside a transaction).
                        except Exception:
                            safe_rollback(t2)
                            try:
                                new_view.IsolateElementsTemporary(clr_ids)
                                tx_needed = False
                            except Exception:
                                pass

                        from pyrevit import script as pyscript
                        out = pyscript.get_output()
                        out.print_md("Isolated {0} elements in new 3D view '{1}' (second transaction needed: {2}).".format(
                            len(element_ids), unique_name, tx_needed
                        ))

                        nf_msg = u" ({0} not found in Revit)".format(len(not_found)) if not_found else u""
                        last_report = {
                            'summary': u"Created 3D view '{0}' and isolated {1} failing element{2}{3}".format(
                                unique_name, len(element_ids), '' if len(element_ids) == 1 else 's', nf_msg
                            ),
                            'details': [
                                u"View: {0}".format(unique_name),
                                u"Isolated Element IDs: {0}".format(', '.join(str(i) for i in element_ids)),
                            ],
                            'unresolved': False,
                        }
        else:
            break
        if last_report.get('unresolved'):
            # Do not reopen WPF or start a new query/transaction while Revit is
            # still processing a Pending transaction. No success/rollback claim.
            _diagnostic(last_report['summary'] + '\n\n' + '\n'.join(last_report['details']))
            break


try:
    main()
except Exception:
    _diagnostic('Sheet Studio could not open or refresh.\n\n{0}'.format(traceback.format_exc()))
