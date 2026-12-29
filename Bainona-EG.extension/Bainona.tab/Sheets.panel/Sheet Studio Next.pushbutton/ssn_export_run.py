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
        lost = [r.get('reason') or u'A linked file failed' for r in companions if r.get('state') == 'failed']
        if state == 'exported' and lost:
            state, reason = 'failed', u'; '.join(lost)
        counts[state] += 1
        relative = (primary or {}).get('relative_path') or u''
        item = {'state': state, 'reason': reason,
                'full_path': os.path.join(root, relative.replace('/', os.sep)) if relative else u'',
                'size_bytes': (primary or {}).get('size_bytes'),
                'companions': sum(1 for r in companions if r.get('state') == 'exported')}
        for key in keys:
            results[key] = item
    extra = sum(1 for r in records if not r.get('is_primary') and r.get('state') == 'exported')
    summary = _counted(counts['exported'], u'file') + u' exported'
    if extra:
        summary += u' (+{0})'.format(_counted(extra, u'linked file'))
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
    return {'summary': message, 'details': [], 'results': {}, 'root': u'', 'exported': 0}


def run(uiapp, doc, payload):
    """Export every job of ``payload`` and return a plain result dict."""
    from bainona.export_model import ExportJob
    from bainona.folder_tree import creation_paths, get_folders_to_create, make_folders, remove_empty_folders
    from bainona.sheet_export import run_export, RevitExportAdapter
    from ssn_progress import ExportProgressWindow

    root = payload.get('root') or u''
    if not os.path.isabs(root):
        return _refused(u'Choose a full output folder first')
    jobs, job_keys = [], {}
    for item in payload.get('jobs', []):
        job = ExportJob(item['format'], item['member_ids'], item['primary_stem'], item.get('target_folder', ''),
                        item.get('options') or {}, item.get('job_id'))
        jobs.append(job)
        job_keys[job.job_id] = list(item.get('row_keys') or [job.job_id])
    if not jobs:
        return _refused(u'Nothing to export')

    application = uiapp.Application
    now = datetime.datetime.now()  # IronPython's strftime has no %f.
    stamp = now.strftime('%Y%m%d-%H%M%S-') + str(now.microsecond).zfill(6)
    manifest_path = os.path.join(root, '_bainona', 'export-{0}.json'.format(stamp))
    created, stopped, trace = [], u'', []
    lock = RevitWindowLock(uiapp.MainWindowHandle)
    progress = ExportProgressWindow(jobs, doc.Title, uiapp.MainWindowHandle)
    try:
        with lock:
            try:
                progress.Show()
                progress.pump()
                # Check the whole list first, then create only folders that receive a file.
                folders = get_folders_to_create([job.target_folder for job in jobs])
                files = [(job.target_folder + '/' if job.target_folder else '') + job.primary_stem + '.' + job.format
                         for job in jobs]
                creation_paths(root, folders, files)
                make_folders(root, created)
                for folder in folders:
                    make_folders(creation_paths(root, [folder], files)[0], created)
                manifest = run_export(
                    jobs, root, RevitExportAdapter(doc, uiapp=uiapp), on_progress=progress.update_progress,
                    should_cancel=progress.should_cancel, existing_policy=payload.get('policy') or 'overwrite',
                    manifest_path=manifest_path, user=application.Username,
                    document_info={'title': doc.Title, 'path': doc.PathName},
                    profile_name=payload.get('profile') or '')
            except Exception as ex:
                stopped = text_type(ex)
                trace = [traceback.format_exc()]
                manifest = _saved_manifest(manifest_path, stopped)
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
    if payload.get('open_folder') and exported:
        try:
            os.startfile(root)
        except Exception as ex:
            details.append(u'Could not open the folder: {0}'.format(ex))
    return {'summary': summary, 'details': details + trace, 'results': results, 'root': root, 'exported': exported}
