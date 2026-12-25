# -*- coding: utf-8 -*-
# ram_other_user.py -- Relinquish All Mine "For another user".
# Author: Omar Abdelaziz
#
# Revit cannot change its username through the API (Application.Username is
# get-only) and SynchronizeWithCentral only releases what the CURRENT username
# owns. Revit reads the name from the "Username=" line of Revit.ini when the
# process starts, so this module:
#
#   parent (the Revit the user clicked in, after the window closed)
#     1. writes a job file, backs up Revit.ini, sets Username=<colleague>
#     2. starts a second copy of the same Revit.exe
#     3. watches it from Idling, puts the Username line back, shows a summary
#   child (that second Revit, from Bainona-EG.extension/startup.py)
#     1. claims the job, puts the Username line back at once
#     2. on its first Idling runs ram_core.relinquish_one per model
#     3. writes the results and exits itself
#
# Only the single Username= line of Revit.ini is ever changed or restored.
# Many PCs have no such line (Revit then uses the Windows login name): one is
# added under [Partitions] for the second Revit and removed again afterwards.
# Revit rewrites other keys of that file on exit, so an old copy is NEVER
# written back (the backup copy is for a human only).
#
# The pure parts (validation, ini text, job decisions, password check) import
# under plain CPython 3 for dev-scripts/test_relinquish_other_user.py: no
# clr / System / Autodesk import at module level.

import base64
import codecs
import datetime
import hashlib
import io
import json
import os
import time
import traceback
import uuid

TOOL_DIR = os.path.dirname(os.path.abspath(__file__))
GATE_PATH = os.path.join(TOOL_DIR, 'other_user_gate.json')

JOB_VERSION = 1
GATE_VERSION = 1
GATE_ALGORITHM = 'pbkdf2-sha256'
MAX_USERNAME = 64
MAX_ATTEMPTS = 3

CLAIM_WINDOW = datetime.timedelta(minutes=10)
ACTIVE_WINDOW = datetime.timedelta(minutes=60)
PARENT_RESTORE_AFTER = 180      # s: parent restores the ini even if not claimed
PARENT_TIMEOUT = 3600           # s: parent stops watching
WATCH_EVERY = 5                 # s: parent checks at most this often

ACTIVE_STATES = ('waiting', 'running')
FINAL_STATES = ('done', 'failed', 'abandoned')

ENV_WATCH = 'BAINONA_RAM_OTHER_USER_WATCH'
ENV_CHILD = 'BAINONA_RAM_OTHER_USER_CHILD'
ENV_FAILS = 'BAINONA_RAM_OTHER_USER_FAILS'

SETUP_MESSAGE = ('Not set up yet: the BIM lead runs '
                 'dev-scripts/set_relinquish_password.py')

TITLE = 'Relinquish All Mine'

try:
    _STRING_TYPES = (str, unicode)  # noqa: F821  (IronPython 2.7)
except NameError:
    _STRING_TYPES = (str,)


# =============================================================================
# USERNAME
# =============================================================================

# Characters that end a line for str.splitlines() besides \r and \n. None of
# them may enter Revit.ini through a username.
_LINE_BREAKS = u'\x0b\x0c\x1c\x1d\x1e\x85  '


def _has_control(name):
    for c in name:
        code = ord(c)
        if code < 32 or 127 <= code < 160 or c in _LINE_BREAKS:
            return True
    return False


def validate_username(name, current_username):
    """(True, cleaned) or (False, message)."""
    cleaned = (name or '').strip()
    if not cleaned:
        return False, "Type the colleague's Revit username."
    if len(cleaned) > MAX_USERNAME:
        return False, 'A Revit username is at most {0} characters.'.format(MAX_USERNAME)
    if _has_control(cleaned):
        return False, 'The username contains a control character (tab, line break ...).'
    if cleaned.lower() == (current_username or '').strip().lower():
        return False, ('That is your own Revit username: use the normal Relinquish '
                       'button for your own elements.')
    return True, cleaned


def same_user(a, b):
    return bool(a) and bool(b) and a.strip().lower() == b.strip().lower()


# =============================================================================
# REVIT.INI -- raw text, only the Username= line changes
# =============================================================================

ENC_UTF16_LE_BOM = 'utf-16-le-bom'
ENC_UTF16_BE_BOM = 'utf-16-be-bom'
ENC_UTF8_BOM = 'utf-8-bom'
ENC_UTF8 = 'utf-8'


def _detect(data):
    if data.startswith(codecs.BOM_UTF16_LE):
        return ENC_UTF16_LE_BOM
    if data.startswith(codecs.BOM_UTF16_BE):
        return ENC_UTF16_BE_BOM
    if data.startswith(codecs.BOM_UTF8):
        return ENC_UTF8_BOM
    return ENC_UTF8


def _decode(data, encoding):
    if encoding == ENC_UTF16_LE_BOM:
        return data[len(codecs.BOM_UTF16_LE):].decode('utf-16-le')
    if encoding == ENC_UTF16_BE_BOM:
        return data[len(codecs.BOM_UTF16_BE):].decode('utf-16-be')
    if encoding == ENC_UTF8_BOM:
        return data[len(codecs.BOM_UTF8):].decode('utf-8')
    return data.decode('utf-8')


def _encode(text, encoding):
    if encoding == ENC_UTF16_LE_BOM:
        return codecs.BOM_UTF16_LE + text.encode('utf-16-le')
    if encoding == ENC_UTF16_BE_BOM:
        return codecs.BOM_UTF16_BE + text.encode('utf-16-be')
    if encoding == ENC_UTF8_BOM:
        return codecs.BOM_UTF8 + text.encode('utf-8')
    return text.encode('utf-8')


def _read_bytes(path):
    with io.open(path, 'rb') as f:
        return f.read()


def _replace_file(tmp, dest):
    """Move tmp over dest in one step where the runtime allows it."""
    replace = getattr(os, 'replace', None)
    if replace is not None:                     # CPython 3
        replace(tmp, dest)
        return
    try:
        from System.IO import File              # IronPython
    except ImportError:
        File = None
    if File is not None:
        if File.Exists(dest):
            File.Replace(tmp, dest, None)
        else:
            File.Move(tmp, dest)
        return
    if os.path.exists(dest):
        os.remove(dest)
    os.rename(tmp, dest)


def _write_bytes_atomic(path, data):
    tmp = '{0}.{1}.tmp'.format(path, uuid.uuid4().hex[:8])
    try:
        with io.open(tmp, 'wb') as f:
            f.write(data)
        _replace_file(tmp, path)
    finally:
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass


def read_ini_text(path):
    """(text, encoding). Line endings are kept exactly as in the file."""
    data = _read_bytes(path)
    encoding = _detect(data)
    return _decode(data, encoding), encoding


def write_ini_text(path, text, encoding=None):
    """Write `text` in `encoding` (default: whatever the file uses now)."""
    if encoding is None:
        encoding = _detect(_read_bytes(path)) if os.path.isfile(path) else ENC_UTF16_LE_BOM
    _write_bytes_atomic(path, _encode(text, encoding))


PARTITIONS = '[Partitions]'

# What set_username had to add to a file without a Username line.
ADDED_LINE = 'line'            # the line, under an existing [Partitions]
ADDED_SECTION = 'section'      # [Partitions] and the line, at the end
ADDED_EOL = '+eol'             # suffix: also a line end the file did not finish with


def _is_username_line(content):
    if '=' not in content:
        return False
    return content.split('=', 1)[0].strip().lower() == 'username'


def _find_username(text):
    """(lines, index), index None when the file has no Username line.

    Lines split on \\n only, so joining restores the text. Two lines or more
    raise: there is no telling which one Revit uses.
    """
    lines = text.split('\n')
    hits = [i for i, line in enumerate(lines) if _is_username_line(line.rstrip('\r'))]
    if len(hits) > 1:
        raise ValueError('Revit.ini has {0} "Username=" lines; expected one.'.format(
            len(hits)))
    return lines, hits[0] if hits else None


def _find_partitions(lines):
    for i, line in enumerate(lines):
        if line.strip().lower() == PARTITIONS.lower():
            return i
    return None


def get_username_line(text):
    """The "Username=..." line without its line ending, None if there is none."""
    lines, i = _find_username(text)
    return None if i is None else lines[i].rstrip('\r')


def username_addition(text):
    """What set_username will add to `text`: '', or ADDED_LINE / ADDED_SECTION,
    with ADDED_EOL behind it when the last line has to be ended first."""
    lines, i = _find_username(text)
    if i is not None:
        return ''
    header = _find_partitions(lines)
    added = ADDED_SECTION if header is None else ADDED_LINE
    if text and (header is None or header == len(lines) - 1) and not text.endswith('\n'):
        added += ADDED_EOL
    return added


def username_value(line):
    return line.split('=', 1)[1].strip() if line and '=' in line else ''


def _swap_line(text, new_content):
    lines, i = _find_username(text)
    ending = '\r' if lines[i].endswith('\r') else ''
    lines[i] = new_content + ending
    return '\n'.join(lines)


def _add_line(text, new_content):
    lines, _ = _find_username(text)
    eol = '\r\n' if '\r\n' in text or '\n' not in text else '\n'
    header = _find_partitions(lines)
    if header is None or header == len(lines) - 1:      # no section, or no line end after it
        if text and not text.endswith('\n'):
            text += eol
        if header is None:
            text += PARTITIONS + eol
        return text + new_content + eol
    lines.insert(header + 1, new_content + eol[:-1])
    return '\n'.join(lines)


def _remove_line(text, added):
    """Undo _add_line. The section goes only if we added it and it is empty
    (Revit may have written its own keys there meanwhile)."""
    lines, i = _find_username(text)
    del lines[i]
    header = _find_partitions(lines)
    if added.startswith(ADDED_SECTION) and header is not None:
        rest = [line.strip() for line in lines[header + 1:]]
        rest = [line for line in rest if line]
        if not rest or rest[0].startswith('['):
            del lines[header]
            i = header
    text = '\n'.join(lines)
    if added.endswith(ADDED_EOL) and lines[i:] == ['']:      # nothing was written after it
        text = text[:-2] if text.endswith('\r\n') else text[:-1]
    return text


def set_username(text, name):
    """Text with only the Username line changed to `name` (added if missing)."""
    ok = bool(name) and not _has_control(name) and name == name.strip()
    if not ok:
        raise ValueError('Invalid username for Revit.ini.')
    line = get_username_line(text)
    if line is None:
        return _add_line(text, 'Username=' + name)
    return _swap_line(text, line.split('=', 1)[0] + '=' + name)


def ini_username(path):
    """Username value in the file, None if unreadable or without the line."""
    try:
        text, _ = read_ini_text(path)
        line = get_username_line(text)
        return None if line is None else username_value(line)
    except Exception:
        return None


def restore_username(path, impersonated, original_line, added=''):
    """Put `original_line` back, but ONLY if the file still shows `impersonated`.

    `added` (from username_addition) means the file had no Username line: the
    added one is removed instead. Re-reads the file now (Revit rewrites it
    on exit). Returns True when the file was written, False when nothing was
    changed.
    """
    kind = (added or '').replace(ADDED_EOL, '')
    remove = kind in (ADDED_LINE, ADDED_SECTION) and not original_line
    if not remove and (not original_line or '\r' in original_line
                       or '\n' in original_line or not _is_username_line(original_line)):
        return False
    if not os.path.isfile(path):
        return False
    text, encoding = read_ini_text(path)
    try:
        current = get_username_line(text)
    except ValueError:
        return False
    if not same_user(username_value(current), impersonated):
        return False
    text = _remove_line(text, added) if remove else _swap_line(text, original_line)
    _write_bytes_atomic(path, _encode(text, encoding))
    return True


def try_restore(path, impersonated, original_line, added, done_text):
    """restore_username that never raises: a locked Revit.ini must not stop the
    job bookkeeping around it. False when it failed (logged); a later restore
    or the next Revit start puts the name back."""
    try:
        if restore_username(path, impersonated, original_line, added):
            append_log(done_text)
        return True
    except Exception:
        append_log('Could not put the Revit.ini username back:\n' + traceback.format_exc())
        return False


def fail_start(job, ini, reason, log):
    """The second Revit never started: put the username back, close the job."""
    restored = try_restore(ini, job['as_user'], job['original_username_line'],
                           job['username_added'], 'Revit.ini username put back')
    job['state'] = 'failed'
    job['log'].append(reason)
    write_job(job)
    append_log(reason)
    log('**Stopped:** {0}'.format(reason))
    if not restored:
        log('**Revit.ini still shows "{0}"** because the file could not be written. Run the '
            'tool again or restart Revit to put your name back, and check Options > General '
            '> Username before you sync.'.format(job['as_user']))


def ini_path_for(app):
    return os.path.join(app.CurrentUsersDataFolderPath, 'Revit.ini')


# =============================================================================
# JOB FILE
# =============================================================================

def job_dir():
    return os.path.join(os.environ.get('APPDATA', ''), 'Bainona', 'relinquish_other_user')


def job_path(folder=None):
    return os.path.join(folder or job_dir(), 'job.json')


def log_path(folder=None):
    return os.path.join(folder or job_dir(), 'job.log')


def utc_iso(dt):
    return dt.strftime('%Y-%m-%dT%H:%M:%SZ')


def parse_utc(text):
    try:
        return datetime.datetime.strptime(text, '%Y-%m-%dT%H:%M:%SZ')
    except Exception:
        return None


def load_job(path=None):
    """The job dict, or None when there is no readable version-1 job."""
    path = path or job_path()
    if not os.path.isfile(path):
        return None
    try:
        job = json.loads(_read_bytes(path).decode('utf-8'))
    except Exception:
        return None
    if not isinstance(job, dict) or job.get('version') != JOB_VERSION:
        return None
    return job


def write_job(job, path=None):
    path = path or job_path()
    folder = os.path.dirname(path)
    if not os.path.isdir(folder):
        os.makedirs(folder)
    data = json.dumps(job, indent=2, sort_keys=True).encode('utf-8')
    _write_bytes_atomic(path, data)


def append_log(text, folder=None):
    try:
        folder = folder or job_dir()
        if not os.path.isdir(folder):
            os.makedirs(folder)
        stamp = utc_iso(datetime.datetime.utcnow())
        line = u'{0}  {1}\n'.format(stamp, text)
        with io.open(log_path(folder), 'ab') as f:
            f.write(line.encode('utf-8'))
    except Exception:
        return


def _age(job, now):
    created = parse_utc(job.get('created_utc') or '')
    if created is None:
        return None
    return now - created


def job_is_active(job, now):
    """Waiting/running and younger than 60 minutes."""
    if not job or job.get('state') not in ACTIVE_STATES:
        return False
    age = _age(job, now)
    if age is None:
        return False
    return age < ACTIVE_WINDOW


def should_claim(job, my_username, my_start_utc, now, my_pid=None):
    """True when THIS Revit is the second Revit the job started.

    Waiting job, same username, created less than 10 minutes ago, this process
    started at or after the job was written (second precision), and -- when
    the parent recorded the launched process id -- the same process id.
    """
    if not job or job.get('state') != 'waiting':
        return False
    if not same_user(job.get('as_user') or '', my_username or ''):
        return False
    created = parse_utc(job.get('created_utc') or '')
    if created is None or my_start_utc is None:
        return False
    age = now - created
    if age < datetime.timedelta(0) or age >= CLAIM_WINDOW:
        return False
    if my_start_utc < created:
        return False
    launched = job.get('child_pid')
    if my_pid is not None and launched and int(launched) != int(my_pid):
        return False
    return True


def needs_safety_restore(job, ini_user, now):
    """True when Revit.ini still shows the impersonated name for a job that is
    over (done/failed/abandoned), was never claimed in 10 minutes, or has
    been 'running' for longer than an hour."""
    if not job or not same_user(job.get('as_user') or '', ini_user or ''):
        return False
    state = job.get('state')
    if state in FINAL_STATES:
        return True
    age = _age(job, now)
    if age is None:
        return True
    if state == 'waiting':
        return age >= CLAIM_WINDOW
    return age >= ACTIVE_WINDOW


def summarize(job):
    """(released, skipped, failed, text) for the parent's TaskDialog."""
    results = (job or {}).get('results') or []
    released = len([r for r in results if r.get('outcome') == 'Released'])
    skipped = len([r for r in results if r.get('outcome') == 'Skipped'])
    failed = len([r for r in results if r.get('outcome') == 'Failed'])
    as_user = (job or {}).get('as_user') or '?'
    state = (job or {}).get('state')
    if not results:
        text = ('The second Revit closed without finishing; nothing was released '
                'for "{0}".\n\nLog: {1}').format(as_user, log_path())
        return released, skipped, failed, text
    lines = ['For "{0}":'.format(as_user),
             'Released: {0}'.format(released),
             'Skipped: {0}'.format(skipped),
             'Failed: {0}'.format(failed), '']
    for r in results:
        lines.append(u'{0} -- {1}: {2}'.format(
            os.path.basename(r.get('path') or ''), r.get('outcome'), r.get('detail')))
    if state != 'done':
        lines.append('')
        lines.append('The second Revit stopped before the end ({0}).'.format(state))
    lines.append('')
    lines.append('Log: {0}'.format(log_path()))
    return released, skipped, failed, '\n'.join(lines)


# =============================================================================
# PASSWORD GATE
# =============================================================================

def load_gate(path=None):
    """The gate dict, or None when the file is missing or malformed."""
    path = path or GATE_PATH
    try:
        if not os.path.isfile(path):
            return None
        gate = json.loads(_read_bytes(path).decode('utf-8'))
        if not isinstance(gate, dict):
            return None
        if gate.get('version') != GATE_VERSION or gate.get('algorithm') != GATE_ALGORITHM:
            return None
        iterations = gate.get('iterations')
        if not isinstance(iterations, int) or iterations < 10000:
            return None
        salt = base64.b64decode(gate.get('salt_b64') or '')
        digest = base64.b64decode(gate.get('hash_b64') or '')
        if len(salt) < 8 or len(digest) < 16:
            return None
        return gate
    except Exception:
        return None


def _derive(password, gate, length):
    """List of ints. .NET under IronPython, hashlib under CPython."""
    try:
        from System import Convert
        from System.Security.Cryptography import Rfc2898DeriveBytes, HashAlgorithmName
    except ImportError:
        Convert = None
    if Convert is not None:
        salt = Convert.FromBase64String(gate['salt_b64'])
        kdf = Rfc2898DeriveBytes(password, salt, int(gate['iterations']),
                                 HashAlgorithmName.SHA256)
        try:
            return [int(b) for b in kdf.GetBytes(length)]
        finally:
            kdf.Dispose()
    raw = hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'),
                              base64.b64decode(gate['salt_b64']),
                              int(gate['iterations']), length)
    return list(bytearray(raw))


def verify_password(password, gate):
    if not password or not gate:
        return False
    try:
        expected = list(bytearray(base64.b64decode(gate['hash_b64'])))
        derived = _derive(password, gate, len(expected))
    except Exception:
        return False
    if len(derived) != len(expected):
        return False
    diff = 0
    for a, b in zip(derived, expected):
        diff |= a ^ b
    return diff == 0


# Wrong attempts per Revit session: pyRevit's environment registry lives for
# the whole Revit session (it survives Reload and new script engines). The
# module-level list is the fallback when pyRevit is not importable.
_FAILS = [0]


def _env():
    try:
        from pyrevit.coreutils import envvars
        return envvars
    except Exception:
        return None


def failed_attempts():
    env = _env()
    if env is not None:
        try:
            return int(env.get_pyrevit_env_var(ENV_FAILS) or 0)
        except Exception:
            pass
    return _FAILS[0]


def record_failed_attempt():
    count = failed_attempts() + 1
    _FAILS[0] = count
    env = _env()
    if env is not None:
        try:
            env.set_pyrevit_env_var(ENV_FAILS, count)
        except Exception:
            pass
    return count


def attempts_left():
    return max(0, MAX_ATTEMPTS - failed_attempts())


# =============================================================================
# PARENT SIDE -- runs from script.py after the window closed
# =============================================================================

def _now():
    return datetime.datetime.utcnow()


def _clear_handler(key):
    env = _env()
    if env is None:
        return
    previous = env.get_pyrevit_env_var(key)
    if previous:
        previous_app, previous_handler = previous
        try:
            previous_app.Idling -= previous_handler
        except Exception:
            pass
        env.set_pyrevit_env_var(key, None)


def _register_idle(uiapp, key, on_idle):
    """One Idling handler kept alive in pyRevit envvars (startup.py pattern).

    `on_idle(args, stop)`; `stop()` unsubscribes. Returns the delegate.
    """
    from System import EventHandler
    from Autodesk.Revit.UI.Events import IdlingEventArgs

    _clear_handler(key)
    holder = []

    def stop():
        try:
            uiapp.Idling -= holder[0]
        except Exception:
            pass
        env = _env()
        if env is not None:
            try:
                env.set_pyrevit_env_var(key, None)
            except Exception:
                pass

    def handler_fn(sender, args):
        on_idle(args, stop)

    handler = EventHandler[IdlingEventArgs](handler_fn)
    holder.append(handler)
    uiapp.Idling += handler
    env = _env()
    if env is not None:
        env.set_pyrevit_env_var(key, (uiapp, handler))
    return handler


def build_comment(as_user, requester, user_comment):
    comment = 'Relinquished for {0} by {1} via Bainona'.format(as_user, requester)
    extra = (user_comment or '').strip()
    if extra:
        comment += ' - ' + extra
    return comment


def start_other_user_job(app, paths, as_user, compact, user_comment, log, uiapp=None):
    """Start the second Revit under `as_user`. Returns True when launched."""
    from System.Diagnostics import Process, ProcessStartInfo

    requester = app.Username
    ok, cleaned = validate_username(as_user, requester)
    if not ok:
        log('**Stopped:** {0}'.format(cleaned))
        return False
    as_user = cleaned
    now = _now()
    ini = ini_path_for(app)

    previous = load_job()
    if previous and job_is_active(previous, now):
        log('**Stopped:** another "For another user" run started at {0} UTC is still '
            'active (for "{1}"). Wait for its summary, or up to 60 minutes.'.format(
                previous.get('created_utc'), previous.get('as_user')))
        return False
    if previous and needs_safety_restore(previous, ini_username(ini), now):
        if not try_restore(ini, previous.get('as_user'),
                           previous.get('original_username_line'),
                           previous.get('username_added'),
                           'Put back the Revit.ini username left over from an earlier run'):
            log('**Stopped:** Revit.ini still shows "{0}" from an earlier run and cannot be '
                'written now: `{1}`'.format(previous.get('as_user'), ini))
            return False

    if not os.path.isfile(ini):
        log('**Stopped:** Revit.ini not found: `{0}`'.format(ini))
        return False
    try:
        text, encoding = read_ini_text(ini)
        original = get_username_line(text) or ''
        added = username_addition(text)
    except Exception as ex:
        log('**Stopped:** cannot read the username from Revit.ini ({0}): {1}'.format(ini, ex))
        return False
    if same_user(username_value(original), as_user):
        log('**Stopped:** Revit.ini already shows "{0}". Restart Revit normally and '
            'check Options > General > Username first.'.format(as_user))
        return False

    exe = Process.GetCurrentProcess().MainModule.FileName
    folder = job_dir()
    job = {
        'version': JOB_VERSION,
        'id': uuid.uuid4().hex,
        'created_utc': utc_iso(now),
        'requested_by': requester,
        'windows_user': '{0}\\{1}'.format(os.environ.get('USERDOMAIN', ''),
                                          os.environ.get('USERNAME', '')),
        'as_user': as_user,
        'original_username_line': original,
        'username_added': added,
        'ini_path': ini,
        'paths': list(paths),
        'compact': bool(compact),
        'comment': build_comment(as_user, requester, user_comment),
        'revit_exe': exe,
        'revit_version': app.VersionNumber,
        'state': 'waiting',
        'child_pid': None,
        'results': [],
        'log': [],
    }
    try:
        write_job(job)
        backup = os.path.join(folder, 'Revit.ini.backup')
        with io.open(backup, 'wb') as f:
            f.write(_read_bytes(ini))
    except Exception as ex:
        log('**Stopped:** cannot write the job file in `{0}`: {1}'.format(folder, ex))
        return False
    append_log('Job {0}: {1} requested {2} model(s) for "{3}"'.format(
        job['id'], requester, len(job['paths']), as_user))

    try:
        write_ini_text(ini, set_username(text, as_user), encoding)
    except Exception as ex:
        fail_start(job, ini, 'Could not write Revit.ini: {0}'.format(ex), log)
        return False

    try:
        info = ProcessStartInfo(exe)
        info.UseShellExecute = False
        info.WorkingDirectory = os.path.dirname(exe)
        proc = Process.Start(info)
        if proc is None:
            raise RuntimeError('Process.Start returned nothing')
    except Exception as ex:
        fail_start(job, ini, 'Could not start a second Revit: {0}'.format(ex), log)
        return False

    # The child checks this id before it claims the job, so a Revit the user
    # starts by hand in the same minutes never takes it.
    job['child_pid'] = proc.Id
    write_job(job)
    append_log('Started {0} (pid {1})'.format(exe, proc.Id))

    if uiapp is None:
        from pyrevit import HOST_APP
        uiapp = HOST_APP.uiapp
    _watch_child(uiapp, job['id'], proc, ini, as_user, original, added)
    if added:
        log('Revit.ini has no Username line on this PC: one was added for the second '
            'Revit and is removed again.')
    log('Second Revit started (process {0}). Log: `{1}`'.format(proc.Id, log_path()))
    return True


def _watch_child(uiapp, job_id, proc, ini, as_user, original, added):
    launched = time.time()
    state = {'last': 0.0, 'restored': False, 'finished': False, 'errors': 0}

    def _exited():
        try:
            return proc.HasExited
        except Exception:
            return True

    def on_idle(args, stop):
        if state['finished']:
            return
        now = time.time()
        if now - state['last'] < WATCH_EVERY:
            return
        state['last'] = now
        try:
            job = load_job()
            if job is not None and job.get('id') != job_id:
                job = None
            job_state = job.get('state') if job else None
            elapsed = now - launched

            if not state['restored'] and (job_state in ('running', 'done', 'failed')
                                          or elapsed >= PARENT_RESTORE_AFTER):
                if restore_username(ini, as_user, original, added):
                    append_log('Parent put the Revit.ini username back')
                state['restored'] = True

            if not (_exited() or elapsed >= PARENT_TIMEOUT):
                return

            state['finished'] = True
            stop()
            if restore_username(ini, as_user, original, added):
                append_log('Parent put the Revit.ini username back (final check)')
            if job is not None and job.get('state') not in ('done', 'failed'):
                job['state'] = 'abandoned'
                job.setdefault('log', []).append(
                    'Marked abandoned by the first Revit at {0}'.format(utc_iso(_now())))
                write_job(job)
            append_log('Job {0} ended: {1}'.format(job_id, job.get('state') if job else '?'))
            _, _, _, text = summarize(job)
            from Autodesk.Revit.UI import TaskDialog
            TaskDialog.Show(TITLE + ' - for another user', text)
        except Exception:
            state['errors'] += 1
            append_log('Watcher error:\n' + traceback.format_exc())
            if state['errors'] >= 5 and not state['finished']:
                state['finished'] = True
                stop()
                try:
                    restore_username(ini, as_user, original, added)
                except Exception:
                    append_log(traceback.format_exc())
                from Autodesk.Revit.UI import TaskDialog
                TaskDialog.Show(TITLE, 'Stopped watching the second Revit after repeated '
                                'errors. Check Options > General > Username.\n\nLog: '
                                '{0}'.format(log_path()))

    _register_idle(uiapp, ENV_WATCH, on_idle)


# =============================================================================
# CHILD SIDE -- runs from Bainona-EG.extension/startup.py
# =============================================================================

def _my_process():
    from System.Diagnostics import Process
    proc = Process.GetCurrentProcess()
    st = proc.StartTime.ToUniversalTime()
    start = datetime.datetime(st.Year, st.Month, st.Day, st.Hour, st.Minute, st.Second)
    return proc.Id, start


def _exit_revit(uiapp):
    from Autodesk.Revit.UI import PostableCommand, RevitCommandId
    uiapp.PostCommand(RevitCommandId.LookupPostableCommandId(PostableCommand.ExitRevit))


def handle_startup(uiapp, ext_dir, logger):
    """Claim and run a waiting job, or clean up after one. Never raises."""
    if not os.path.isfile(job_path()):
        return
    try:
        _handle_startup(uiapp, logger)
    except Exception:
        try:
            logger.warning('Relinquish for another user startup:\n' + traceback.format_exc())
        except Exception:
            pass
        append_log('Startup error:\n' + traceback.format_exc())


def _handle_startup(uiapp, logger):
    job = load_job()
    if job is None:
        return
    app = uiapp.Application
    ini = ini_path_for(app)
    my_user = app.Username
    my_pid, my_start = _my_process()
    now = _now()
    as_user = job.get('as_user') or ''
    original = job.get('original_username_line') or ''
    added = job.get('username_added') or ''

    same_revit = str(job.get('revit_version')) == str(app.VersionNumber)
    if same_revit and should_claim(job, my_user, my_start, now, my_pid):
        job['state'] = 'running'
        job['child_pid'] = my_pid
        job.setdefault('log', []).append('Claimed by pid {0} at {1}'.format(
            my_pid, utc_iso(now)))
        write_job(job)
        try_restore(ini, as_user, original, added, 'Child put the Revit.ini username back')
        append_log('Child {0} claimed job {1} as "{2}"'.format(my_pid, job.get('id'), my_user))
        _register_idle(uiapp, ENV_CHILD, _make_runner(uiapp, job.get('id')))
        return

    # Our own second Revit, but it started under another name (the first Revit
    # put the username back before this one read it): nothing to do, close it.
    launched = job.get('child_pid')
    if (same_revit and job.get('state') == 'waiting' and launched
            and int(launched) == int(my_pid)):
        job['state'] = 'failed'
        job.setdefault('log', []).append(
            'The second Revit started as "{0}", not "{1}"; nothing released.'.format(
                my_user, as_user))
        write_job(job)
        try_restore(ini, as_user, original, added, 'Child put the Revit.ini username back')
        append_log('Child {0} started as "{1}" instead of "{2}"; exiting'.format(
            my_pid, my_user, as_user))
        _register_idle(uiapp, ENV_CHILD, _make_exit_only(uiapp))
        return

    if needs_safety_restore(job, ini_username(ini), now):
        try_restore(ini, as_user, original, added,
                    'Startup safety restore of the Revit.ini username')
        if job.get('state') in ACTIVE_STATES:
            job['state'] = 'abandoned'
            job.setdefault('log', []).append('Marked abandoned at startup {0}'.format(
                utc_iso(now)))
            write_job(job)

    if same_user(my_user, as_user) and not same_user(as_user, username_value(original)):
        _register_idle(uiapp, ENV_CHILD, _make_mistake_notice(
            as_user, username_value(original) or job.get('requested_by')))


def _make_exit_only(uiapp):
    def on_idle(args, stop):
        stop()
        _exit_revit(uiapp)
    return on_idle


def _make_mistake_notice(as_user, real_user):
    def on_idle(args, stop):
        stop()
        from Autodesk.Revit.UI import TaskDialog
        TaskDialog.Show(TITLE, (
            'This Revit started under the username "{0}" by mistake (left over from '
            'Relinquish All Mine "For another user").\n\nRevit.ini has been put back '
            'to "{1}". Close this Revit WITHOUT syncing anything and start it '
            'again.').format(as_user, real_user or 'your name'))
    return on_idle


def _make_runner(uiapp, job_id):
    fired = [False]

    def on_idle(args, stop):
        if fired[0]:
            return
        fired[0] = True
        stop()
        job = load_job()
        try:
            if job is None or job.get('id') != job_id:
                append_log('Child: job {0} disappeared; nothing done'.format(job_id))
                return
            _run_job(uiapp.Application, job)
            job['state'] = 'done'
            write_job(job)
            append_log('Child finished job {0}'.format(job_id))
        except Exception:
            tb = traceback.format_exc()
            append_log('Child failed:\n' + tb)
            if job is not None:
                job['state'] = 'failed'
                job.setdefault('log', []).append(tb)
                try:
                    write_job(job)
                except Exception:
                    append_log(traceback.format_exc())
        finally:
            _exit_revit(uiapp)

    return on_idle


def _run_job(app, job):
    # Code comes from the tool folder (startup.py put it on sys.path), never
    # from anything named in job.json.
    from ram_core import relinquish_one
    from ram_files import first_line

    job.setdefault('log', [])
    job['results'] = []

    def log(text):
        job['log'].append(text)
        append_log(text)

    paths = [p for p in (job.get('paths') or []) if isinstance(p, _STRING_TYPES) and p]
    compact = bool(job.get('compact'))
    comment = job.get('comment') or ''
    log('Running {0} model(s) as "{1}"'.format(len(paths), app.Username))
    for path in paths:
        start = time.time()
        try:
            outcome, detail = relinquish_one(app, path, compact, comment, log)
        except Exception as ex:
            log('```\n{0}\n```'.format(traceback.format_exc()))
            outcome, detail = 'Failed', first_line(ex)
        seconds = round(time.time() - start, 1)
        job['results'].append({'path': path, 'outcome': outcome,
                               'detail': detail, 'seconds': seconds})
        log(u'{0}: {1} -- {2} ({3:.0f} s)'.format(path, outcome, detail, seconds))
        write_job(job)          # the first Revit sees progress
