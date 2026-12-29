# -*- coding: utf-8 -*-
"""Issue register domain logic, immutable issue manifests, and Excel register regeneration.

Pure-Python module for Sheet Studio P4b. No Revit API or WPF dependencies.
Handles:
- Issue folder naming with Windows-safe purpose sanitization.
- Collision-free issue generation (unique issue IDs and folders).
- Immutable issue manifest storage (<issue_root>/_register/issues/<issue_id>.json).
- Streaming SHA-256 calculation for primary exported files.
- Exclusive file locking with O_CREAT|O_EXCL semantics and stale lock breaking (10 min).
- Excel-lock recovery with update_pending marker.
- Full register regeneration into 'Issue Register.xlsx' (Files and Members sheets).
"""
import copy
import datetime
import hashlib
import io
import json
import os
import sys
import time
import uuid

from bainona.export_model import (
    STATE_ISSUED,
    STATE_RECORDED,
    STATE_FAILED,
    STATE_SKIPPED,
    replace_file,
    _manifest_for_disk,
)
from bainona.folder_tree import sanitize_folder_segment
from bainona.name_tokens import sanitize_filename
from bainona.xlsx_core import WorksheetSpec, write_workbook

try:
    text_type = unicode
    string_types = (basestring,)
    integer_types = (int, long)
except NameError:
    text_type = str
    string_types = (str,)
    integer_types = (int,)


REGISTER_DIR_NAME = '_register'
ISSUES_DIR_NAME = 'issues'
LOCK_FILE_NAME = '.lock'
PENDING_MARKER_NAME = 'update_pending.json'
REGISTER_FILE_NAME = 'Issue Register.xlsx'

LOCK_STALE_SECONDS = 600  # 10 minutes

HEADER_NOTE = u"NOTE: This workbook is owned by Sheet Studio. User edits are not preserved and will be overwritten on regeneration."

FILES_HEADERS = [
    u'Project',
    u'Model',
    u'Issue ID',
    u'Run ID',
    u'Attempt ID',
    u'Date',
    u'User',
    u'Purpose',
    u'Issued To',
    u'Sheet Number',
    u'Sheet Name',
    u'Collection',
    u'Revision',
    u'Revision on Sheet',
    u'Format',
    u'Relative File',
    u'Size (Bytes)',
    u'SHA-256',
    u'Status',
]

FILES_COLUMN_WIDTHS = {
    0: 18,
    1: 18,
    2: 24,
    3: 20,
    4: 20,
    5: 12,
    6: 15,
    7: 18,
    8: 18,
    9: 15,
    10: 30,
    11: 15,
    12: 10,
    13: 15,
    14: 10,
    15: 35,
    16: 12,
    17: 40,
    18: 12,
}

MEMBERS_HEADERS = [
    u'Project',
    u'Model',
    u'Issue ID',
    u'Date',
    u'User',
    u'Purpose',
    u'Issued To',
    u'Sheet Number',
    u'Sheet Name',
    u'Collection',
    u'Revision',
    u'Revision on Sheet',
    u'Sheet ID',
    u'Unique ID',
    u'Status',
]

MEMBERS_COLUMN_WIDTHS = {
    0: 18,
    1: 18,
    2: 24,
    3: 12,
    4: 15,
    5: 18,
    6: 18,
    7: 15,
    8: 30,
    9: 15,
    10: 10,
    11: 15,
    12: 12,
    13: 36,
    14: 12,
}


def _text(val):
    return u'' if val is None else text_type(val)


def _iso_now():
    """Return ISO 8601 UTC timestamp compatible with both Python 2.7 and 3.12+."""
    try:
        from datetime import timezone
        return datetime.datetime.now(timezone.utc).isoformat()
    except (ImportError, AttributeError):
        return datetime.datetime.utcnow().isoformat()


def hash_file(path, chunk_size=1048576):
    """Compute SHA-256 hash of a file streaming in chunks using with-open.

    Parameters
    ----------
    path : str
        Path to the file to hash.
    chunk_size : int, optional
        Chunk size in bytes (default 1MB).

    Returns
    -------
    str
        Hexadecimal SHA-256 digest string.
    """
    h = hashlib.sha256()
    with open(path, 'rb') as fp:
        while True:
            chunk = fp.read(chunk_size)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def issue_folder_name(date, purpose, issue_id):
    """Format Windows-safe issue folder name: '{yyyy}-{MM}-{dd} {Purpose} ({issue id})'.

    Parameters
    ----------
    date : datetime.date, datetime.datetime, or str
        Date of the issue.
    purpose : str
        Issue purpose (sanitized for Windows filesystem).
    issue_id : str
        Unique issue identifier.

    Returns
    -------
    unicode
        Sanitized Windows folder name.
    """
    if isinstance(date, (datetime.date, datetime.datetime)):
        date_str = date.strftime('%Y-%m-%d')
    else:
        raw_date = _text(date).strip()
        if 'T' in raw_date:
            raw_date = raw_date.split('T')[0]
        elif ' ' in raw_date:
            parts = raw_date.split(' ')
            if len(parts[0]) == 10 and '-' in parts[0]:
                raw_date = parts[0]
        date_str = sanitize_filename(raw_date, replacement='-') if raw_date else datetime.date.today().strftime('%Y-%m-%d')

    clean_purpose = sanitize_folder_segment(purpose)
    if not clean_purpose:
        clean_purpose = u'Issue'

    clean_id = sanitize_filename(_text(issue_id).strip(), replacement='_')
    if not clean_id:
        clean_id = u'issue'

    return u"{0} {1} ({2})".format(date_str, clean_purpose, clean_id)


def new_issue(issue_root, purpose, issued_to, user, model_title, model_key, now=None):
    """Generate a new issue record with a unique issue_id and non-colliding folder.

    Two issues created on the same day never collide.

    Parameters
    ----------
    issue_root : str
        Root directory where issues and _register reside.
    purpose : str
        Purpose of issue (e.g. 'For Review', 'Tender').
    issued_to : str
        Recipient / entity issued to.
    user : str
        User creating the issue.
    model_title : str
        Title of the Revit model or project.
    model_key : str
        Unique key or GUID of the model / project.
    now : datetime.datetime, optional
        Explicit timestamp; defaults to datetime.datetime.now().

    Returns
    -------
    dict
        Issue dictionary containing issue_id, folder, date, purpose, user, etc.
    """
    abs_root = os.path.abspath(issue_root)
    now_dt = now if isinstance(now, datetime.datetime) else datetime.datetime.now()
    date_str = now_dt.strftime('%Y-%m-%d')
    time_prefix = now_dt.strftime('%Y%m%d-%H%M%S')

    register_issues_dir = os.path.join(abs_root, REGISTER_DIR_NAME, ISSUES_DIR_NAME)

    while True:
        rand_suffix = uuid.uuid4().hex[:4]
        candidate_id = u"{0}-{1}".format(time_prefix, rand_suffix)
        folder_name = issue_folder_name(date_str, purpose, candidate_id)
        candidate_folder = os.path.join(abs_root, folder_name)
        manifest_path = os.path.join(register_issues_dir, u"{0}.json".format(candidate_id))

        if not os.path.exists(candidate_folder) and not os.path.exists(manifest_path):
            break

    created_iso = now_dt.isoformat() if hasattr(now_dt, 'isoformat') else _iso_now()

    return {
        'issue_id': candidate_id,
        'issue_root': abs_root,
        'folder': candidate_folder,
        'folder_name': folder_name,
        'purpose': _text(purpose),
        'issued_to': _text(issued_to),
        'user': _text(user),
        'date': date_str,
        'created_at': created_iso,
        'model': _text(model_title),
        'model_title': _text(model_title),
        'model_key': _text(model_key),
        'project': _text(model_title),
    }


def _find_file_on_disk(file_rec, issue, issue_root):
    """Attempt to locate an output file on disk for hash/size calculation."""
    rel_path = file_rec.get('relative_path') or file_rec.get('filename') or ''
    if not rel_path:
        return None

    if os.path.isabs(rel_path) and os.path.isfile(rel_path):
        return rel_path

    # Check relative to issue folder
    folder = issue.get('folder')
    if folder:
        cand = os.path.join(folder, rel_path)
        if os.path.isfile(cand):
            return cand
        cand_base = os.path.join(folder, os.path.basename(rel_path))
        if os.path.isfile(cand_base):
            return cand_base

    # Check relative to issue_root
    if issue_root:
        cand = os.path.join(issue_root, rel_path)
        if os.path.isfile(cand):
            return cand
        cand_base = os.path.join(issue_root, os.path.basename(rel_path))
        if os.path.isfile(cand_base):
            return cand_base

    return None


def record_issue(issue, manifest, members):
    """Write an immutable issue manifest JSON into <issue_root>\\_register\\issues\\<issue_id>.json.

    Never overwritten; atomic temp+replace; second write is refused.
    Computes streaming SHA-256 of primary files when the manifest lacks it.

    Parameters
    ----------
    issue : dict
        Issue dict as produced by new_issue().
    manifest : dict
        Export manifest containing jobs, files, and metadata.
    members : list of dict
        Per-sheet info [{sheet_id, unique_id, number, name, collection, revision, revision_on_sheet}].

    Returns
    -------
    str
        Path to the saved issue manifest JSON file.

    Raises
    -------
    ValueError
        If the issue manifest already exists (immutable) or parameters are invalid.
    """
    if not isinstance(issue, dict):
        raise ValueError("issue must be a dictionary.")

    issue_id = _text(issue.get('issue_id')).strip()
    if not issue_id:
        raise ValueError("issue must contain a non-empty 'issue_id'.")

    issue_root = issue.get('issue_root') or os.path.dirname(issue.get('folder', ''))
    if not issue_root:
        raise ValueError("issue must contain 'issue_root' or 'folder'.")
    abs_root = os.path.abspath(issue_root)

    register_dir = os.path.join(abs_root, REGISTER_DIR_NAME)
    issues_dir = os.path.join(register_dir, ISSUES_DIR_NAME)
    if not os.path.exists(issues_dir):
        os.makedirs(issues_dir)

    target_path = os.path.join(issues_dir, u"{0}.json".format(issue_id))
    if os.path.exists(target_path):
        raise ValueError("Issue manifest {0!r} already exists and is immutable.".format(target_path))

    # The Excel IDS report holds every failed element; the issue keeps the summary.
    manifest_copy = copy.deepcopy(_manifest_for_disk(manifest or {}))
    files = manifest_copy.get('files', [])

    # Calculate SHA-256 for primary files missing hash
    for f in files:
        is_primary = f.get('is_primary', True)
        if not f.get('hash_sha256') and is_primary:
            disk_path = _find_file_on_disk(f, issue, abs_root)
            if disk_path and os.path.isfile(disk_path):
                f['hash_sha256'] = hash_file(disk_path)
                if f.get('size_bytes') is None:
                    f['size_bytes'] = os.path.getsize(disk_path)

    issue_manifest_data = {
        'manifest_version': 1,
        'issue_id': issue_id,
        'recorded_at': _iso_now(),
        'issue': dict(issue),
        'manifest': manifest_copy,
        'members': list(members or []),
    }

    temp_path = os.path.join(issues_dir, u".tmp_{0}_{1}.json".format(issue_id, uuid.uuid4().hex))
    payload = json.dumps(issue_manifest_data, indent=2, ensure_ascii=False)
    payload_bytes = payload.encode('utf-8') if isinstance(payload, text_type) else payload

    with open(temp_path, 'wb') as fp:
        fp.write(payload_bytes)
        fp.flush()
        try:
            os.fsync(fp.fileno())
        except (AttributeError, OSError):
            pass

    if os.path.exists(target_path):
        try:
            os.remove(temp_path)
        except OSError:
            pass
        raise ValueError("Issue manifest {0!r} already exists and is immutable.".format(target_path))

    try:
        os.replace(temp_path, target_path)
    except AttributeError:
        # IronPython / Python 2.7 fallback
        os.rename(temp_path, target_path)

    return target_path


class RegisterLock(object):
    """Exclusive lock manager with O_CREAT|O_EXCL semantics and stale lock breaking."""

    def __init__(self, lock_path, timeout=LOCK_STALE_SECONDS):
        self.lock_path = os.path.abspath(lock_path)
        self.timeout = timeout
        self.acquired = False

    def acquire(self):
        for attempt in range(2):
            try:
                flags = os.O_CREAT | os.O_EXCL | os.O_RDWR
                fd = os.open(self.lock_path, flags)
                try:
                    payload = u"{0}\npid={1}\n".format(_iso_now(), os.getpid()).encode('utf-8')
                    os.write(fd, payload)
                finally:
                    os.close(fd)
                self.acquired = True
                return True, None
            except (OSError, IOError):
                if not os.path.exists(self.lock_path):
                    continue
                try:
                    mtime = os.path.getmtime(self.lock_path)
                    age = time.time() - mtime
                    if age > self.timeout:
                        # Stale lock: break and retry
                        try:
                            os.remove(self.lock_path)
                        except (OSError, IOError):
                            pass
                        continue
                    else:
                        return False, "Register locked by active process (lock age: {0:.1f}s)".format(age)
                except (OSError, IOError):
                    continue
        return False, "Could not acquire register lock."

    def release(self):
        if self.acquired and os.path.exists(self.lock_path):
            try:
                os.remove(self.lock_path)
            except (OSError, IOError):
                pass
            self.acquired = False


def _write_pending_marker(marker_path, reason, target_path):
    """Write update_pending.json atomically."""
    marker_dir = os.path.dirname(marker_path)
    if not os.path.exists(marker_dir):
        os.makedirs(marker_dir)

    temp_path = os.path.join(marker_dir, u".tmp_pending_{0}.json".format(uuid.uuid4().hex))
    payload = {
        'pending': True,
        'timestamp': _iso_now(),
        'reason': _text(reason),
        'target_path': _text(target_path),
    }
    encoded = json.dumps(payload, indent=2, ensure_ascii=False)
    payload_bytes = encoded.encode('utf-8') if isinstance(encoded, text_type) else encoded

    with open(temp_path, 'wb') as fp:
        fp.write(payload_bytes)
        fp.flush()
        try:
            os.fsync(fp.fileno())
        except (AttributeError, OSError):
            pass

    replace_file(temp_path, marker_path)


def pending_state(issue_root):
    """Check if the issue register has an update pending.

    Parameters
    ----------
    issue_root : str
        Root directory of issues and register.

    Returns
    -------
    tuple of (bool, str or None)
        (True, reason) if an update is pending, else (False, None).
    """
    marker_path = os.path.join(issue_root, REGISTER_DIR_NAME, PENDING_MARKER_NAME)
    if not os.path.exists(marker_path):
        return False, None

    try:
        with open(marker_path, 'rb') as fp:
            data = json.loads(fp.read().decode('utf-8-sig'))
        is_pending = bool(data.get('pending', True))
        reason = _text(data.get('reason', ''))
        return is_pending, reason
    except Exception as ex:
        return True, "Unreadable update_pending marker: {0}".format(ex)


def regenerate_register(issue_root):
    """Regenerate 'Issue Register.xlsx' from all issue manifests under exclusive lock.

    Reads all manifests in <issue_root>\\_register\\issues\\*.json, builds sheets
    'Files' and 'Members', and swaps in via a temporary file in the same folder.
    If the target file is locked by Excel, writes <issue_root>\\_register\\update_pending.json
    and returns 'update_pending'. A subsequent successful run clears the marker.

    Parameters
    ----------
    issue_root : str
        Root directory of issues and register.

    Returns
    -------
    dict
        {'path': str, 'status': 'updated'|'update_pending', 'reason': str or None,
         'warnings': [str]}  -- issue records that could not be read and are missing
        from the workbook.
    """
    abs_root = os.path.abspath(issue_root)
    register_dir = os.path.join(abs_root, REGISTER_DIR_NAME)
    issues_dir = os.path.join(register_dir, ISSUES_DIR_NAME)
    if not os.path.exists(register_dir):
        os.makedirs(register_dir)
    if not os.path.exists(issues_dir):
        os.makedirs(issues_dir)

    target_path = os.path.join(abs_root, REGISTER_FILE_NAME)
    pending_marker_path = os.path.join(register_dir, PENDING_MARKER_NAME)
    lock_path = os.path.join(register_dir, LOCK_FILE_NAME)

    lock = RegisterLock(lock_path)
    acquired, lock_reason = lock.acquire()
    if not acquired:
        reason = "Register update pending: {0}".format(lock_reason)
        _write_pending_marker(pending_marker_path, reason, target_path)
        return {
            'path': target_path,
            'status': 'update_pending',
            'reason': reason,
            'warnings': [],
        }

    try:
        warnings = []
        manifest_files = [
            f for f in os.listdir(issues_dir)
            if f.endswith('.json') and not f.startswith('.tmp_')
        ]
        manifest_files.sort()

        collected_file_rows = []
        collected_member_rows = []

        for m_file in manifest_files:
            m_path = os.path.join(issues_dir, m_file)
            try:
                with open(m_path, 'rb') as fp:
                    raw_data = json.loads(fp.read().decode('utf-8-sig'))
                if not isinstance(raw_data, dict):
                    raise ValueError('not an issue record')
            except Exception as ex:
                # Never drop an issue from the workbook without saying so.
                warnings.append(u"Issue record '{0}' could not be read and is not in the register ({1})".format(
                    m_file, ex))
                continue

            issue_data = raw_data.get('issue', {})
            manifest_data = raw_data.get('manifest', {})
            members_data = raw_data.get('members', [])

            if not manifest_data and 'files' in raw_data:
                manifest_data = raw_data
            if not issue_data and 'issue_id' in raw_data:
                issue_data = raw_data

            issue_id = _text(issue_data.get('issue_id', ''))
            run_id = _text(manifest_data.get('run_id', ''))
            attempt_id = _text(manifest_data.get('attempt_id', ''))
            date_val = _text(issue_data.get('date') or (manifest_data.get('created_at', '')[:10]))
            user_val = _text(issue_data.get('user') or manifest_data.get('user', ''))
            purpose_val = _text(issue_data.get('purpose', ''))
            issued_to_val = _text(issue_data.get('issued_to', ''))
            model_val = _text(issue_data.get('model_title') or issue_data.get('model') or manifest_data.get('document', {}).get('title', ''))
            project_val = _text(issue_data.get('project') or manifest_data.get('document', {}).get('project') or model_val)

            members_by_id = {}
            for m in members_data:
                sid = m.get('sheet_id') or m.get('id')
                if sid is not None:
                    try:
                        members_by_id[int(sid)] = m
                    except (ValueError, TypeError):
                        pass
                    members_by_id[_text(sid)] = m

            jobs_by_id = {}
            for j in manifest_data.get('jobs', []):
                jid = j.get('job_id')
                if jid:
                    jobs_by_id[_text(jid)] = j

            # Build rows for Files
            for f in manifest_data.get('files', []):
                job_id = _text(f.get('job_id', ''))
                job = jobs_by_id.get(job_id)

                job_members = []
                if job:
                    for mid in job.get('member_ids', []):
                        clean_mid = None
                        try:
                            clean_mid = int(mid)
                        except (ValueError, TypeError):
                            clean_mid = _text(mid)
                        if clean_mid in members_by_id:
                            job_members.append(members_by_id[clean_mid])
                        elif _text(mid) in members_by_id:
                            job_members.append(members_by_id[_text(mid)])

                if not job_members and len(members_data) == 1:
                    job_members = [members_data[0]]

                sheet_numbers = u', '.join(_text(m.get('number', '')) for m in job_members if m.get('number'))
                sheet_names = u', '.join(_text(m.get('name', '')) for m in job_members if m.get('name'))
                collections = u', '.join(sorted(set(_text(m.get('collection', '')) for m in job_members if m.get('collection'))))
                revisions = u', '.join(_text(m.get('revision', '')) for m in job_members if m.get('revision'))
                revisions_on_sheet = u', '.join(_text(m.get('revision_on_sheet', '')) for m in job_members if m.get('revision_on_sheet'))

                size_bytes = f.get('size_bytes')
                if size_bytes is not None:
                    try:
                        size_bytes = int(size_bytes)
                    except (ValueError, TypeError):
                        size_bytes = ''
                else:
                    size_bytes = ''

                file_row = [
                    project_val,
                    model_val,
                    issue_id,
                    run_id,
                    attempt_id,
                    date_val,
                    user_val,
                    purpose_val,
                    issued_to_val,
                    sheet_numbers,
                    sheet_names,
                    collections,
                    revisions,
                    revisions_on_sheet,
                    _text(f.get('format', '')),
                    _text(f.get('relative_path', '')),
                    size_bytes,
                    _text(f.get('hash_sha256', '')),
                    _text(f.get('state', '')),
                ]
                collected_file_rows.append(file_row)

            # Build rows for Members
            for m in members_data:
                mid_val = m.get('sheet_id') or m.get('id')
                if mid_val is not None:
                    try:
                        mid_val = int(mid_val)
                    except (ValueError, TypeError):
                        mid_val = _text(mid_val)
                else:
                    mid_val = ''

                member_row = [
                    project_val,
                    model_val,
                    issue_id,
                    date_val,
                    user_val,
                    purpose_val,
                    issued_to_val,
                    _text(m.get('number', '')),
                    _text(m.get('name', '')),
                    _text(m.get('collection', '')),
                    _text(m.get('revision', '')),
                    _text(m.get('revision_on_sheet', '')),
                    mid_val,
                    _text(m.get('unique_id', '')),
                    _text(m.get('status', 'issued')),
                ]
                collected_member_rows.append(member_row)

        # Prepend tool ownership note as the first row of each sheet
        files_note_row = [HEADER_NOTE] + [u''] * (len(FILES_HEADERS) - 1)
        members_note_row = [HEADER_NOTE] + [u''] * (len(MEMBERS_HEADERS) - 1)

        files_all_rows = [files_note_row] + collected_file_rows
        members_all_rows = [members_note_row] + collected_member_rows

        files_spec = WorksheetSpec(
            name=u'Files',
            headers=FILES_HEADERS,
            rows=files_all_rows,
            column_widths=FILES_COLUMN_WIDTHS,
            freeze_header=True,
        )

        members_spec = WorksheetSpec(
            name=u'Members',
            headers=MEMBERS_HEADERS,
            rows=members_all_rows,
            column_widths=MEMBERS_COLUMN_WIDTHS,
            freeze_header=True,
        )

        meta = {
            'schema_version': 1,
            'generated_by': 'Sheet Studio',
            'ownership_notice': HEADER_NOTE,
            'regenerated_at': _iso_now(),
        }

        temp_xlsx_path = os.path.join(abs_root, u".tmp_{0}_{1}.xlsx".format(
            REGISTER_FILE_NAME, uuid.uuid4().hex))

        write_workbook(temp_xlsx_path, [files_spec, members_spec], meta=meta)

        try:
            replace_file(temp_xlsx_path, target_path)
        except (OSError, IOError) as ex:
            # Excel or external program holds target file locked
            try:
                if os.path.exists(temp_xlsx_path):
                    os.remove(temp_xlsx_path)
            except (OSError, IOError):
                pass
            reason = "Target workbook locked by another application (e.g. Excel): {0}".format(ex)
            _write_pending_marker(pending_marker_path, reason, target_path)
            return {
                'path': target_path,
                'status': 'update_pending',
                'reason': reason,
                'warnings': warnings,
            }

        # Successful update: clear any pending marker
        if os.path.exists(pending_marker_path):
            try:
                os.remove(pending_marker_path)
            except (OSError, IOError):
                pass

        return {
            'path': target_path,
            'status': 'updated',
            'reason': None,
            'warnings': warnings,
        }

    finally:
        lock.release()
