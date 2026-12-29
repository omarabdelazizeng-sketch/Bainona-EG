# -*- coding: utf-8 -*-
"""Export domain model, publication states, manifest schema, and retry rules.

Pure-Python module shared by Sheet Studio P2a+ export pipelines and offline tests.
No Revit API or WPF dependencies.
"""
import copy
import datetime
import io
import json
import os
import uuid

try:
    text_type = unicode
    string_types = (basestring,)
    integer_types = (int, long)
except NameError:
    text_type = str
    string_types = (str,)
    integer_types = (int,)


VALID_FORMATS = ('pdf', 'dwg', 'dgn', 'dwf', 'image', 'nwc', 'ifc', 'xlsx')

# Publication states per file
STATE_PLANNED = 'planned'
STATE_EXPORTED = 'exported'
STATE_POST_PROCESSED = 'post_processed'
STATE_CHECKED = 'checked'
STATE_ISSUED = 'issued'
STATE_RECORDED = 'recorded'
STATE_FAILED = 'failed'
STATE_SKIPPED = 'skipped'

VALID_STATES = (
    STATE_PLANNED,
    STATE_EXPORTED,
    STATE_POST_PROCESSED,
    STATE_CHECKED,
    STATE_ISSUED,
    STATE_RECORDED,
    STATE_FAILED,
    STATE_SKIPPED,
)

# Happy-path state order
STATE_ORDER = {
    STATE_PLANNED: 0,
    STATE_EXPORTED: 1,
    STATE_POST_PROCESSED: 2,
    STATE_CHECKED: 3,
    STATE_ISSUED: 4,
    STATE_RECORDED: 5,
}

TERMINAL_STATES = (STATE_RECORDED, STATE_FAILED, STATE_SKIPPED)
SUCCESS_STATES = (STATE_ISSUED, STATE_RECORDED)


def _text(val):
    return u'' if val is None else text_type(val)


def _iso_now():
    """Return ISO 8601 UTC timestamp compatible with both Python 2.7 and 3.12+."""
    try:
        from datetime import timezone
        return datetime.datetime.now(timezone.utc).isoformat()
    except (ImportError, AttributeError):
        return datetime.datetime.utcnow().isoformat()


def _clean_id(val):
    # Set operations mixing .NET Int64 and Python int crash IronPython;
    # ensure every element id is a plain Python int.
    if val is None:
        raise ValueError('Member id cannot be None.')
    if isinstance(val, bool):
        raise ValueError('Member id cannot be a boolean.')
    try:
        return int(val)
    except (ValueError, TypeError):
        raise ValueError('Cannot convert member id {0!r} to int.'.format(val))


def can_transition(current_state, next_state):
    """Return True if current_state may legally advance to next_state."""
    if current_state == next_state:
        return True
    if next_state not in VALID_STATES or current_state not in VALID_STATES:
        return False
    # Terminal states cannot be changed once reached
    if current_state in TERMINAL_STATES:
        return False
    # Any non-terminal state may fail or be skipped
    if next_state in (STATE_FAILED, STATE_SKIPPED):
        return True
    # Happy-path forward transitions
    curr_rank = STATE_ORDER.get(current_state)
    next_rank = STATE_ORDER.get(next_state)
    if curr_rank is not None and next_rank is not None:
        return next_rank > curr_rank
    return False


class ExportJob(object):
    """One Revit export call (one sheet -> PDF, group -> PDF, sheet -> DWG, etc.)."""

    def __init__(self, fmt, member_ids, primary_stem, target_folder='', options=None, job_id=None):
        fmt = _text(fmt).strip().lower()
        if fmt not in VALID_FORMATS:
            raise ValueError('Unsupported format {0!r}. Must be one of {1}'.format(fmt, VALID_FORMATS))
        self.format = fmt

        clean_ids = []
        for mid in member_ids or []:
            clean_ids.append(_clean_id(mid))
        if not clean_ids:
            raise ValueError('ExportJob must have at least one member id.')
        self.member_ids = clean_ids

        primary_stem = _text(primary_stem).strip()
        if not primary_stem:
            raise ValueError('ExportJob primary_stem cannot be empty.')
        self.primary_stem = primary_stem

        # Target folder must be relative
        target_folder = _text(target_folder).strip().replace('\\', '/')
        if target_folder.startswith('/') or (len(target_folder) >= 2 and target_folder[1] == ':'):
            raise ValueError('ExportJob target_folder must be relative: {0!r}'.format(target_folder))
        self.target_folder = target_folder

        self.options = dict(options or {})
        self.job_id = _text(job_id) if job_id else uuid.uuid4().hex

    def to_dict(self):
        return {
            'job_id': self.job_id,
            'format': self.format,
            'member_ids': list(self.member_ids),
            'primary_stem': self.primary_stem,
            'target_folder': self.target_folder,
            'options': copy.deepcopy(self.options),
        }

    @classmethod
    def from_dict(cls, data):
        return cls(
            fmt=data.get('format'),
            member_ids=data.get('member_ids'),
            primary_stem=data.get('primary_stem'),
            target_folder=data.get('target_folder', ''),
            options=data.get('options', {}),
            job_id=data.get('job_id'),
        )


class OutputFileRecord(object):
    """Publication lifecycle record for a primary file or companion file."""

    def __init__(self, file_id=None, job_id='', is_primary=True, stem='',
                 filename='', relative_path='', fmt='', state=STATE_PLANNED,
                 reason=None, attempt_id='', companion_status='none',
                 size_bytes=None, hash_sha256=None, created_at=None,
                 post_process=None):
        self.file_id = _text(file_id) if file_id else uuid.uuid4().hex
        self.job_id = _text(job_id)
        self.is_primary = bool(is_primary)
        self.stem = _text(stem)
        self.filename = _text(filename)
        self.relative_path = _text(relative_path).replace('\\', '/')
        self.format = _text(fmt).lower()
        if state not in VALID_STATES:
            raise ValueError('Invalid publication state {0!r}'.format(state))
        self.state = state
        self.reason = _text(reason) if reason else None
        self.attempt_id = _text(attempt_id)
        self.companion_status = _text(companion_status)
        self.size_bytes = int(size_bytes) if size_bytes is not None else None
        self.hash_sha256 = _text(hash_sha256) if hash_sha256 else None
        self.created_at = _text(created_at) if created_at else _iso_now()
        self.post_process = copy.deepcopy(post_process) if post_process is not None else None

    def set_state(self, new_state, reason=None):
        """Transition file to a new state if allowed, otherwise raise ValueError."""
        if not can_transition(self.state, new_state):
            raise ValueError('Cannot transition from {0!r} to {1!r}.'.format(self.state, new_state))
        self.state = new_state
        if reason:
            self.reason = _text(reason)

    def to_dict(self):
        return {
            'file_id': self.file_id,
            'job_id': self.job_id,
            'is_primary': self.is_primary,
            'stem': self.stem,
            'filename': self.filename,
            'relative_path': self.relative_path,
            'format': self.format,
            'state': self.state,
            'reason': self.reason,
            'attempt_id': self.attempt_id,
            'companion_status': self.companion_status,
            'size_bytes': self.size_bytes,
            'hash_sha256': self.hash_sha256,
            'created_at': self.created_at,
            'post_process': copy.deepcopy(self.post_process) if self.post_process is not None else None,
        }

    @classmethod
    def from_dict(cls, data):
        return cls(
            file_id=data.get('file_id'),
            job_id=data.get('job_id', ''),
            is_primary=data.get('is_primary', True),
            stem=data.get('stem', ''),
            filename=data.get('filename', ''),
            relative_path=data.get('relative_path', ''),
            fmt=data.get('format', ''),
            state=data.get('state', STATE_PLANNED),
            reason=data.get('reason'),
            attempt_id=data.get('attempt_id', ''),
            companion_status=data.get('companion_status', 'none'),
            size_bytes=data.get('size_bytes'),
            hash_sha256=data.get('hash_sha256'),
            created_at=data.get('created_at'),
            post_process=data.get('post_process'),
        )


def compute_manifest_states(manifest_dict):
    """Summarize counts of files by state in the manifest dict."""
    counts = {st: 0 for st in VALID_STATES}
    for f in manifest_dict.get('files', []):
        st = f.get('state', STATE_PLANNED)
        counts[st] = counts.get(st, 0) + 1
    manifest_dict['states'] = counts
    return counts


def create_manifest(run_id=None, attempt_id=None, user='', document=None,
                    profile_name='', jobs=None, files=None, errors=None,
                    started_at=None, finished_at=None, metadata=None):
    """Create a structured, JSON-serialisable manifest dict for an export run."""
    run_id = _text(run_id) if run_id else uuid.uuid4().hex
    attempt_id = _text(attempt_id) if attempt_id else uuid.uuid4().hex
    now = _iso_now()

    doc_info = dict(document or {})
    job_dicts = []
    for j in jobs or []:
        job_dicts.append(j.to_dict() if hasattr(j, 'to_dict') else dict(j))

    file_dicts = []
    for f in files or []:
        file_dicts.append(f.to_dict() if hasattr(f, 'to_dict') else dict(f))

    manifest = {
        'manifest_version': 1,
        'run_id': run_id,
        'attempt_id': attempt_id,
        'created_at': now,
        'started_at': _text(started_at) if started_at else now,
        'finished_at': _text(finished_at) if finished_at else None,
        'user': _text(user),
        'document': doc_info,
        'profile_name': _text(profile_name),
        'jobs': job_dicts,
        'files': file_dicts,
        'states': {},
        'errors': list(errors or []),
        'metadata': dict(metadata or {}),
    }
    compute_manifest_states(manifest)
    return manifest


def create_retry_manifest(previous_manifest, only_unsuccessful=True):
    """Create a retry manifest for an earlier run with idempotent retry rules.

    - Never overwrites a good earlier output (issued or recorded).
    - Retry gets a new attempt id.
    - Preserves run id so history links back to the original run.
    - If only_unsuccessful=True, re-plans only failed or skipped files.
    """
    if not isinstance(previous_manifest, dict):
        raise ValueError('previous_manifest must be a dictionary.')

    run_id = previous_manifest.get('run_id') or uuid.uuid4().hex
    new_attempt_id = uuid.uuid4().hex
    now = _iso_now()

    old_files = previous_manifest.get('files', [])
    old_jobs = previous_manifest.get('jobs', [])

    new_files = []
    jobs_to_keep_ids = set()

    for f_data in old_files:
        f = OutputFileRecord.from_dict(f_data)
        if f.state in SUCCESS_STATES and only_unsuccessful:
            # Good earlier output is preserved untouched
            new_files.append(f.to_dict())
        else:
            # Re-plan this file under the new attempt
            retried = OutputFileRecord(
                file_id=uuid.uuid4().hex,
                job_id=f.job_id,
                is_primary=f.is_primary,
                stem=f.stem,
                filename=f.filename,
                relative_path=f.relative_path,
                fmt=f.format,
                state=STATE_PLANNED,
                reason='Retry of attempt {0}'.format(f.attempt_id or previous_manifest.get('attempt_id')),
                attempt_id=new_attempt_id,
                companion_status='pending' if f.format in ('dwg', 'dgn') else 'none',
            )
            new_files.append(retried.to_dict())
            if f.job_id:
                jobs_to_keep_ids.add(f.job_id)

    # Filter or retain jobs
    new_jobs = []
    for j_data in old_jobs:
        jid = j_data.get('job_id')
        if not only_unsuccessful or jid in jobs_to_keep_ids:
            new_jobs.append(copy.deepcopy(j_data))

    retry = {
        'manifest_version': previous_manifest.get('manifest_version', 1),
        'run_id': run_id,
        'attempt_id': new_attempt_id,
        'previous_attempt_id': previous_manifest.get('attempt_id'),
        'created_at': now,
        'started_at': now,
        'finished_at': None,
        'user': previous_manifest.get('user', ''),
        'document': copy.deepcopy(previous_manifest.get('document', {})),
        'profile_name': previous_manifest.get('profile_name', ''),
        'jobs': new_jobs,
        'files': new_files,
        'states': {},
        'errors': [],
        'metadata': copy.deepcopy(previous_manifest.get('metadata', {})),
    }
    compute_manifest_states(retry)
    return retry


def _manifest_for_disk(manifest_dict):
    """The saved manifest keeps the IDS summary only; the per-failure list
    (ids_check['specifications']) stays in memory for "Failing elements…" and
    the Excel IDS report holds every failure."""
    files = manifest_dict.get('files') if isinstance(manifest_dict, dict) else None
    if not files or not any(isinstance(f, dict) and isinstance(f.get('ids_check'), dict)
                            and 'specifications' in f['ids_check'] for f in files):
        return manifest_dict
    slim = dict(manifest_dict)
    slim['files'] = []
    for f in files:
        if isinstance(f, dict) and isinstance(f.get('ids_check'), dict) and 'specifications' in f['ids_check']:
            f = dict(f)
            f['ids_check'] = dict((k, v) for k, v in f['ids_check'].items() if k != 'specifications')
        slim['files'].append(f)
    return slim


def replace_file(source, target):
    """Put ``source`` in place of ``target``; the old target is never lost.

    Python 2.7 / IronPython on Windows has no os.replace, and "remove, then
    rename" leaves nothing behind when the rename fails. The old file is moved
    aside first and comes back on any error.
    """
    if hasattr(os, 'replace'):
        os.replace(source, target)
        return
    backup = None
    if os.path.exists(target):
        backup = target + '.bak-' + uuid.uuid4().hex
        os.rename(target, backup)  # Fails, changing nothing, while a program holds the file.
    try:
        os.rename(source, target)
    except Exception:
        if backup is not None:
            os.rename(backup, target)
        raise
    if backup is not None:
        try:
            os.remove(backup)
        except EnvironmentError:
            pass  # The new file is in place; only the old copy could not be removed.


def save_manifest(manifest_dict, target_path):
    """Save manifest to JSON using atomic write via temp file in the same folder."""
    target_path = os.path.abspath(target_path)
    target_dir = os.path.dirname(target_path)
    if not os.path.exists(target_dir):
        os.makedirs(target_dir)

    temp_path = os.path.join(target_dir, '.tmp_{0}_{1}.json'.format(
        os.path.basename(target_path), uuid.uuid4().hex))

    payload = json.dumps(_manifest_for_disk(manifest_dict), indent=2, ensure_ascii=False)
    # Write as bytes for exact cross-version UTF-8 compatibility
    payload_bytes = payload.encode('utf-8') if isinstance(payload, text_type) else payload

    with open(temp_path, 'wb') as fp:
        fp.write(payload_bytes)
        fp.flush()
        try:
            os.fsync(fp.fileno())
        except (AttributeError, OSError):
            pass

    replace_file(temp_path, target_path)


def load_manifest(path):
    """Load and parse manifest from JSON file, returning dict."""
    with open(path, 'rb') as fp:
        raw_bytes = fp.read()
    text = raw_bytes.decode('utf-8-sig')  # tolerate a BOM (Notepad / Excel saves)
    return json.loads(text)
