# -*- coding: utf-8 -*-
"""Runs one export. Called only from SheetStudioHandler.Execute, never from WPF.

The request is plain JSON made by ssn_export.py; the result is plain values too.
Revit's own window is disabled for the whole run: the progress window handles
clicks between two files, and without the lock a click could reach Revit or start
a second action in the middle of an export.
"""
import datetime
import io
import json
import os
import traceback

try:
    text_type = unicode
except NameError:
    text_type = str

STATES = ('exported', 'failed', 'skipped')
LINKED = ('.dwg', '.dgn')  # Views written as their own files beside the sheet.
CSV_FIELDS = ('relative_path', 'state', 'size_bytes', 'duration_s', 'reason')


def _counted(number, word):
    return u'{0} {1}{2}'.format(number, word, u'' if number == 1 else u's')


class RevitWindowLock(object):
    """Disable Revit's main window during a run, as a modal dialog does."""

    def __init__(self, handle):
        self._handle = handle
        self._locked = False

    def __enter__(self):
        self._locked = self._enable(False)
        return self

    def release(self):
        if self._locked:
            self._locked = False
            self._enable(True)

    def __exit__(self, *unused):
        self.release()
        return False

    def _enable(self, value):
        try:
            import ctypes
            handle = self._handle.ToInt64() if hasattr(self._handle, 'ToInt64') else int(self._handle)
            ctypes.windll.user32.EnableWindow(ctypes.c_void_p(handle), 1 if value else 0)
            return True
        except Exception:
            # Sheet Studio itself is locked by the handler; only Revit stays clickable.
            return False


def _is_linked(record):
    return os.path.splitext(record.get('filename') or record.get('relative_path') or u'')[1].lower() in LINKED


def _is_ids_report(record, primary):
    return (primary or {}).get('format') == 'ifc' and record.get('format') == 'xlsx'


def companion_text(records):
    """'2 linked files and 1 image or plot file': what lies beside the main files."""
    linked = sum(1 for record in records if _is_linked(record))
    other = len(records) - linked
    parts = [_counted(linked, u'linked file')] if linked else []
    if other:
        parts.append(_counted(other, u'support file'))
    return u' and '.join(parts)


def ids_failures(manifest):
    """[{file, summary, failures}] for every IFC that was checked. Failures are flat dicts."""
    from bainona.ids_check import summarize
    checks = []
    for record in manifest.get('files', []):
        check = record.get('ids_check')
        if not check:
            continue
        failures = []
        for spec in check.get('specifications') or []:
            for failure in spec.get('failures') or []:
                failures.append(dict(failure, specification=spec.get('name') or u'Specification'))
        checks.append({'file': record.get('filename') or u'', 'summary': summarize(check), 'failures': failures})
    return checks


def csv_text(manifest):
    def field(value):
        return u'"' + (u'' if value is None else text_type(value)).replace(u'"', u'""') + u'"'
    lines = [u'file,state,size,seconds,reason']
    lines.extend(u','.join(field(record.get(key)) for key in CSV_FIELDS) for record in manifest.get('files', []))
    return u'\r\n'.join(lines) + u'\r\n'


def for_register(manifest, sheet_ids):
    """A copy whose jobs name their SHEETS: a schedules workbook lists schedule ids."""
    copied = dict(manifest)
    copied['jobs'] = [dict(job, member_ids=sheet_ids.get(job.get('job_id')) or job.get('member_ids', []))
                      for job in manifest.get('jobs', [])]
    return copied


def read_result(manifest, job_keys, root):
    """Turn a run manifest into ({row key: result}, summary, details). Pure: no Revit, no WPF."""
    records = manifest.get('files', [])
    errors = [text_type(error) for error in manifest.get('errors', [])]
    by_job = {}
    for record in records:
        by_job.setdefault(record.get('job_id', ''), []).append(record)
    results, counts = {}, dict.fromkeys(STATES, 0)
    for job_id, keys in job_keys.items():
        files = by_job.get(job_id, [])
        primary = next((r for r in files if r.get('is_primary')), None)
        companions = [r for r in files if not r.get('is_primary')]
        if primary is None:
            state, reason = 'failed', u'; '.join(errors) or u'Not started'
        else:
            state, reason = primary.get('state', 'failed'), primary.get('reason') or u''
            if state not in STATES:  # Still 'planned': the run was refused or stopped before it.
                state, reason = 'failed', u'; '.join(errors) or u'Not started'
        lost = [r for r in companions if r.get('state') == 'failed']
        broken = [r.get('reason') or u'A linked file failed' for r in lost if not _is_ids_report(r, primary)]
        if state == 'exported' and broken:
            state, reason = 'failed', u'; '.join(broken)
        elif state == 'exported' and lost:  # The IFC itself is good; only the check report is missing.
            reason = u'; '.join([reason] * bool(reason) + [r.get('reason') or u'IDS report not saved' for r in lost])
        beside = [r for r in companions if r.get('state') == 'exported']
        counts[state] += 1
        relative = (primary or {}).get('relative_path') or u''
        item = {'state': state, 'reason': reason,
                'full_path': os.path.join(root, relative.replace('/', os.sep)) if relative else u'',
                'size_bytes': (primary or {}).get('size_bytes'),
                'companions': len(beside), 'companion_text': companion_text(beside)}
        for key in keys:
            results[key] = item
    extra = companion_text([r for r in records if not r.get('is_primary') and r.get('state') == 'exported'])
    summary = _counted(counts['exported'], u'file') + u' exported'
    if extra:
        summary += u' (+{0})'.format(extra)
    for state in ('failed', 'skipped'):
        if counts[state]:
            summary += u', {0} {1}'.format(counts[state], state)
    details = [u'{0}: {1} — {2}'.format(r.get('relative_path') or r.get('filename', u''), r.get('state', u''),
                                        r.get('reason') or u'no reason given')
               for r in records if r.get('state') != 'exported' or r.get('reason')]
    details.extend(error for error in errors if error not in details)
    return results, summary, details


def _saved_manifest(path, reason):
    """What the run had finished when it stopped; the engine saves after every file."""
    try:
        with io.open(path, 'r', encoding='utf-8') as stream:
            saved = json.load(stream)
        if isinstance(saved, dict) and isinstance(saved.get('files'), list):
            saved.setdefault('errors', []).append(reason)
            return saved
    except Exception:
        pass  # Nothing was saved yet: report the reason alone.
    return {'files': [], 'errors': [reason]}


def _refused(message):
    return {'summary': message, 'details': [], 'results': {}, 'root': u'', 'exported': 0, 'ids': [],
            'pending': False}


def _start_issue(root, info, user, title, path):
    from bainona.issue_register import new_issue
    return new_issue(root, info.get('purpose') or u'', info.get('issued_to') or u'', user, title, path or title)


def _build_jobs(items, issue_id):
    """(jobs, {job id: row keys}, {job id: sheet ids}); the issue number replaces its placeholder."""
    from bainona.export_model import ExportJob
    from ssn_export_plan import ISSUE_ID

    def text(value):
        return (value or u'').replace(ISSUE_ID, issue_id) if issue_id else (value or u'')

    jobs, job_keys, sheet_ids = [], {}, {}
    for item in items:
        job = ExportJob(item['format'], item['member_ids'], text(item['primary_stem']), text(item.get('target_folder')),
                        item.get('options') or {}, item.get('job_id'))
        jobs.append(job)
        job_keys[job.job_id] = list(item.get('row_keys') or [job.job_id])
        sheet_ids[job.job_id] = list(item.get('sheet_ids') or [])
    return jobs, job_keys, sheet_ids


def _make_folders(root, jobs, created):
    """Check the whole list first, then create only folders that receive a file."""
    from bainona.folder_tree import creation_paths, get_folders_to_create, make_folders
    from bainona.path_planner import format_extension
    folders = get_folders_to_create([job.target_folder for job in jobs])
    files = [(job.target_folder + '/' if job.target_folder else '') + job.primary_stem +
             format_extension(job.format, options=job.options) for job in jobs]
    creation_paths(root, folders, files)
    make_folders(root, created)
    for folder in folders:
        make_folders(creation_paths(root, [folder], files)[0], created)


def _record_issue(issue, manifest, members, sheet_ids):
    """Returns (note for the summary, details). The files exist already: never raise."""
    from bainona.issue_register import record_issue, regenerate_register
    try:
        record_issue(issue, for_register(manifest, sheet_ids), members)
    except Exception as ex:
        return u'the issue was NOT recorded', [u'The issue was not recorded: {0}'.format(ex), traceback.format_exc()]
    note = u'issue {0} recorded'.format(issue['issue_id'])
    try:
        report = regenerate_register(issue['issue_root'])
    except Exception as ex:
        return note + u', register not updated', [u'Issue Register.xlsx was not updated: {0}'.format(ex)]
    details = list(report.get('warnings') or [])
    if report.get('status') == 'update_pending':
        note += u', register not updated'
        details.append(u'Issue Register.xlsx was not updated ({0}). Close it, then press Update register.'.format(
            report.get('reason') or u'in use'))
    return note, details


def _write_csv(path, manifest):
    """UTF-8 with BOM, so Excel shows Arabic and accents."""
    try:
        if not os.path.isdir(os.path.dirname(path)):
            os.makedirs(os.path.dirname(path))
        with io.open(path, 'w', encoding='utf-8-sig', newline='') as stream:
            stream.write(csv_text(manifest))
        return []
    except Exception as ex:
        return [u'The CSV report was not saved: {0}'.format(ex)]


def run(uiapp, doc, payload):
    """Export every job of ``payload`` and return a plain result dict."""
    from bainona.folder_tree import remove_empty_folders
    from bainona.sheet_export import run_export, RevitExportAdapter
    from ssn_progress import ExportProgressWindow

    chosen = payload.get('root') or u''
    if not os.path.isabs(chosen):
        return _refused(u'Choose a full output folder first')
    if not payload.get('jobs'):
        return _refused(u'Nothing to export')
    # Read now: after a Pending transaction the document may not be touched again.
    user, title, path = uiapp.Application.Username, doc.Title, doc.PathName
    issue_info = payload.get('issue')
    issue = _start_issue(chosen, issue_info, user, title, path) if issue_info else None
    root = issue['folder'] if issue else chosen
    jobs, job_keys, sheet_ids = _build_jobs(payload['jobs'], issue['issue_id'] if issue else u'')

    now = datetime.datetime.now()  # IronPython's strftime has no %f.
    stamp = now.strftime('%Y%m%d-%H%M%S-') + str(now.microsecond).zfill(6)
    # Always in the chosen folder: an issue folder holds only what is issued.
    log_path = os.path.join(chosen, '_bainona', 'export-' + stamp)
    created, stopped, trace = [], u'', []
    lock = RevitWindowLock(uiapp.MainWindowHandle)
    adapter = RevitExportAdapter(doc, uiapp=uiapp)
    progress = ExportProgressWindow(jobs, title, uiapp.MainWindowHandle)
    try:
        with lock:
            try:
                progress.Show()
                progress.pump()
                _make_folders(root, jobs, created)
                manifest = run_export(
                    jobs, root, adapter, on_progress=progress.update_progress,
                    should_cancel=progress.should_cancel, existing_policy=payload.get('policy') or 'overwrite',
                    manifest_path=log_path + '.json', user=user, document_info={'title': title, 'path': path},
                    profile_name=payload.get('profile') or '')
            except Exception as ex:
                stopped = text_type(ex)
                trace = [traceback.format_exc()]
                manifest = _saved_manifest(log_path + '.json', stopped)
    finally:
        # Revit is enabled again first; otherwise closing the progress window
        # hands the focus to another program.
        progress.finish()
        try:
            remove_empty_folders(created)
        except Exception:
            trace.append(traceback.format_exc())
    results, summary, details = read_result(manifest, job_keys, root)
    if stopped:
        summary = u'Export stopped: {0} · {1}'.format(stopped, summary)
    if progress.cancel_requested:
        summary = u'Cancelled · ' + summary
    exported = sum(1 for keys in job_keys.values() if results[keys[0]]['state'] == 'exported')
    if issue and exported:
        # Only sheets with a file that was written: a failed or cancelled one was not issued.
        issued = set(sid for job_id, keys in job_keys.items() if results[keys[0]]['state'] == 'exported'
                     for sid in sheet_ids.get(job_id, ()))
        members = [member for member in issue_info.get('members') or [] if member['sheet_id'] in issued]
        note, lines = _record_issue(issue, manifest, members, sheet_ids)
        summary += u' · ' + note
        details.extend(lines)
    elif issue:
        summary += u' · no issue recorded'
    if payload.get('report_csv'):
        lines = _write_csv(log_path + '.csv', manifest)
        summary += u' · CSV report not saved' if lines else u''
        details.extend(lines)
    if payload.get('open_folder') and exported:
        try:
            os.startfile(root)
        except Exception as ex:
            details.append(u'Could not open the folder: {0}'.format(ex))
    return {'summary': summary, 'details': details + trace, 'results': results, 'root': root, 'exported': exported,
            'ids': ids_failures(manifest), 'pending': bool(getattr(adapter, 'pending', False))}
