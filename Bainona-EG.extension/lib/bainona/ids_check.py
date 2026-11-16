# -*- coding: utf-8 -*-
"""IDS (Information Delivery Specification) validation for exported IFC files.

Shared module for Sheet Studio P10.
Imports cleanly under both CPython 3 and IronPython 2.7 (inside Revit).
Contains NO Revit API or WPF dependencies.

JSON Output Shape of Worker:
----------------------------
{
  "ifc_sha256": "4a5b...",
  "ids_sha256": "8c2d...",
  "ifc_schema": "IFC4",
  "ifcopenshell_version": "0.9.0",
  "ifctester_version": "0.1.0",
  "specifications": [
    {
      "name": "Wall Fire Rating",
      "applicability": "IFCWALL",
      "status": "pass" | "fail" | "not-applicable" | "unsupported",
      "unsupported_reason": null | "Reason description",
      "failures": [
        {
          "facet": "Property Pset_WallCommon.FireRating",
          "expected": "2HR",
          "actual": "Missing property",
          "global_id": "2O2_b$label",
          "step_id": "#123",
          "entity_type": "IfcWall"
        }
      ]
    }
  ],
  "ids_invalid": null | "Error message",
  "unsupported": ["List of unsupported features"],
  "error": null | "Traceback string if crash"
}
"""
import io
import json
import os
import sys
import tempfile
import time

try:
    text_type = unicode
    string_types = (basestring,)
except NameError:
    text_type = str
    string_types = (str,)


DEFAULT_RUNTIME_PATH = os.path.join(
    os.environ.get('LOCALAPPDATA', ''),
    'Bainona', 'ifc-runtime', 'venv', 'Scripts', 'python.exe'
)

INSTALL_INSTRUCTION = (
    u"install CPython 3.13 with ifcopenshell and ifctester in "
    u"%LOCALAPPDATA%\\Bainona\\ifc-runtime\\venv"
)


# =============================================================================
# Process execution harness (IronPython .NET Process / CPython subprocess)
# =============================================================================

def _execute_process_cpython(cmd_args, timeout_s, should_cancel):
    """CPython-specific subprocess execution with step timeouts."""
    import subprocess
    proc = subprocess.Popen(
        cmd_args,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE
    )
    start_t = time.time()
    cancelled = False
    timed_out = False
    raw_stdout = b''
    raw_stderr = b''

    while True:
        if should_cancel is not None and should_cancel():
            cancelled = True
            try:
                proc.kill()
                proc.wait()
            except Exception:
                pass
            break
        now = time.time()
        if timeout_s and (now - start_t) > timeout_s:
            timed_out = True
            try:
                proc.kill()
                proc.wait()
            except Exception:
                pass
            break
        rem = (timeout_s - (now - start_t)) if timeout_s else 0.5
        step = min(0.3, max(0.05, rem))
        try:
            raw_stdout, raw_stderr = proc.communicate(timeout=step)
            break
        except subprocess.TimeoutExpired:
            pass

    elapsed = time.time() - start_t
    if cancelled:
        return {'ok': False, 'exit_code': -1, 'output': 'Cancelled by user',
                'seconds': elapsed, 'cancelled': True}
    if timed_out:
        return {'ok': False, 'exit_code': -1,
                'output': 'Timed out after {0}s'.format(timeout_s),
                'seconds': elapsed, 'timed_out': True}

    exit_code = proc.returncode
    out_text = raw_stdout.decode('utf-8', 'replace')
    err_text = raw_stderr.decode('utf-8', 'replace')
    combined = (out_text + u'\n' + err_text).strip()
    return {
        'ok': (exit_code == 0),
        'exit_code': exit_code,
        'output': combined,
        'seconds': elapsed
    }


def _execute_process_ironpython(cmd_args, timeout_s, should_cancel):
    """IronPython-specific .NET Process execution."""
    from System.Diagnostics import Process, ProcessStartInfo
    import System.Text.Encoding
    from System.Text import StringBuilder

    psi = ProcessStartInfo()
    psi.FileName = cmd_args[0]
    # Escape and quote arguments
    escaped_args = []
    for a in cmd_args[1:]:
        if ' ' in a or '"' in a:
            escaped_args.append(u'"{0}"'.format(a.replace('"', '\\"')))
        else:
            escaped_args.append(a)
    psi.Arguments = u' '.join(escaped_args)
    psi.UseShellExecute = False
    psi.RedirectStandardOutput = True
    psi.RedirectStandardError = True
    psi.CreateNoWindow = True
    try:
        psi.StandardOutputEncoding = System.Text.Encoding.UTF8
        psi.StandardErrorEncoding = System.Text.Encoding.UTF8
    except Exception:
        pass

    proc = Process()
    proc.StartInfo = psi

    output_builder = StringBuilder()

    def out_handler(sender, args):
        if args.Data is not None:
            output_builder.AppendLine(args.Data)

    proc.OutputDataReceived += out_handler
    proc.ErrorDataReceived += out_handler

    proc.Start()
    proc.BeginOutputReadLine()
    proc.BeginErrorReadLine()

    start_t = time.time()
    cancelled = False
    timed_out = False

    while not proc.HasExited:
        if should_cancel is not None and should_cancel():
            cancelled = True
            try:
                proc.Kill()
            except Exception:
                pass
            break
        if timeout_s and (time.time() - start_t) > timeout_s:
            timed_out = True
            try:
                proc.Kill()
            except Exception:
                pass
            break
        time.sleep(0.15)

    elapsed = time.time() - start_t
    if cancelled:
        return {'ok': False, 'exit_code': -1, 'output': 'Cancelled by user',
                'seconds': elapsed, 'cancelled': True}
    if timed_out:
        return {'ok': False, 'exit_code': -1,
                'output': 'Timed out after {0}s'.format(timeout_s),
                'seconds': elapsed, 'timed_out': True}

    proc.WaitForExit()
    exit_code = proc.ExitCode
    return {
        'ok': (exit_code == 0),
        'exit_code': exit_code,
        'output': output_builder.ToString(),
        'seconds': elapsed
    }


def _execute_process(cmd_args, timeout_s=120, should_cancel=None):
    """Platform-independent process execution with cancellation and timeout."""
    is_ironpython = (sys.platform == 'cli' or 'IronPython' in sys.version)
    if is_ironpython:
        return _execute_process_ironpython(cmd_args, timeout_s, should_cancel)
    else:
        return _execute_process_cpython(cmd_args, timeout_s, should_cancel)


# =============================================================================
# Runtime discovery
# =============================================================================

def find_runtime(override=None):
    """Find and verify the CPython runtime for IDS checking.

    Parameters
    ----------
    override : str, optional
        Explicit path to the python executable or virtualenv directory.

    Returns
    -------
    dict or None
        {'python': path, 'ifcopenshell_version': '...', 'ifctester_version': '...'}
        or None if not found or cannot run ifctester.
    """
    cand = None
    if override and isinstance(override, string_types) and override.strip():
        cand = os.path.abspath(override.strip())
        if os.path.isdir(cand):
            for sub in (
                'python.exe',
                os.path.join('Scripts', 'python.exe'),
                os.path.join('bin', 'python.exe'),
                os.path.join('bin', 'python'),
            ):
                check_p = os.path.join(cand, sub)
                if os.path.isfile(check_p):
                    cand = check_p
                    break
    elif DEFAULT_RUNTIME_PATH and os.path.isfile(DEFAULT_RUNTIME_PATH):
        cand = os.path.abspath(DEFAULT_RUNTIME_PATH)

    if not cand or not os.path.isfile(cand):
        return None

    # Probe packages and versions with a short query
    probe_code = (
        "import ifcopenshell, ifctester; "
        "print(getattr(ifcopenshell, '__version__', 'unknown')); "
        "print(getattr(ifctester, '__version__', 'unknown'))"
    )
    res = _execute_process([cand, '-c', probe_code], timeout_s=8)
    if not res.get('ok') or res.get('exit_code') != 0:
        return None

    lines = [line.strip() for line in res.get('output', '').splitlines() if line.strip()]
    ifcopenshell_ver = lines[0] if len(lines) > 0 else u'unknown'
    ifctester_ver = lines[1] if len(lines) > 1 else u'unknown'

    return {
        'python': cand,
        'ifcopenshell_version': text_type(ifcopenshell_ver),
        'ifctester_version': text_type(ifctester_ver),
    }


# =============================================================================
# Check execution and summarizing
# =============================================================================

def run_check(ifc_path, ids_path, runtime=None, timeout_s=120, should_cancel=None,
              worker_path=None):
    """Run IDS validation worker on the given IFC file and IDS rules.

    Parameters
    ----------
    ifc_path : str
        Path to IFC file.
    ids_path : str
        Path to IDS rule file (.ids / .xml).
    runtime : dict or str, optional
        Runtime dict from find_runtime(), or manual python path string.
    timeout_s : int, optional
        Execution timeout in seconds.
    should_cancel : callable, optional
        Function returning True if user cancelled.
    worker_path : str, optional
        Override path to the worker script (used in tests).

    Returns
    -------
    dict
        Parsed JSON dictionary plus:
        {'ok': bool, 'seconds': float, 'reason': str or None, 'status': str}
    """
    if runtime is None:
        runtime_info = find_runtime()
    elif isinstance(runtime, dict):
        runtime_info = runtime
    elif isinstance(runtime, string_types):
        runtime_info = find_runtime(override=runtime)
    else:
        runtime_info = None

    if not runtime_info or not runtime_info.get('python'):
        return {
            'ok': False,
            'status': 'not_run',
            'reason': u"IDS checker not installed: {0}".format(INSTALL_INSTRUCTION),
            'seconds': 0.0,
            'specifications': [],
            'ifc_path': ifc_path,
            'ids_path': ids_path,
        }

    if not ifc_path or not os.path.isfile(ifc_path):
        return {
            'ok': False,
            'status': 'error',
            'reason': u"IFC file not found: {0}".format(ifc_path),
            'seconds': 0.0,
            'specifications': [],
            'ifc_path': ifc_path,
            'ids_path': ids_path,
        }

    if not ids_path or not os.path.isfile(ids_path):
        return {
            'ok': False,
            'status': 'invalid_ids',
            'ids_invalid': u"IDS file not found: {0}".format(ids_path),
            'reason': u"IDS file not found: {0}".format(ids_path),
            'seconds': 0.0,
            'specifications': [],
            'ifc_path': ifc_path,
            'ids_path': ids_path,
        }

    worker_script = worker_path or os.path.abspath(os.path.join(os.path.dirname(__file__), 'ids_worker.py'))
    if not os.path.isfile(worker_script):
        return {
            'ok': False,
            'status': 'not_run',
            'reason': u"IDS worker script missing: {0}".format(worker_script),
            'seconds': 0.0,
            'specifications': [],
            'ifc_path': ifc_path,
            'ids_path': ids_path,
        }

    fd, out_json_path = tempfile.mkstemp(prefix='ids_out_', suffix='.json')
    os.close(fd)

    try:
        cmd = [
            runtime_info['python'],
            worker_script,
            '--ifc', os.path.abspath(ifc_path),
            '--ids', os.path.abspath(ids_path),
            '--out', out_json_path,
        ]

        res = _execute_process(cmd, timeout_s=timeout_s, should_cancel=should_cancel)
        elapsed = res.get('seconds', 0.0)

        if res.get('cancelled'):
            return {
                'ok': False,
                'status': 'not_run',
                'reason': u"Cancelled by user",
                'seconds': elapsed,
                'specifications': [],
                'ifc_path': ifc_path,
                'ids_path': ids_path,
            }

        if res.get('timed_out'):
            return {
                'ok': False,
                'status': 'not_run',
                'reason': u"IDS check timed out after {0}s".format(timeout_s),
                'seconds': elapsed,
                'specifications': [],
                'ifc_path': ifc_path,
                'ids_path': ids_path,
            }

        if os.path.isfile(out_json_path) and os.path.getsize(out_json_path) > 0:
            try:
                with io.open(out_json_path, 'r', encoding='utf-8') as f:
                    data = json.load(f)
            except Exception as ex:
                return {
                    'ok': False,
                    'status': 'bad_json',
                    'reason': u"Malformed JSON from IDS worker: {0}".format(ex),
                    'seconds': elapsed,
                    'specifications': [],
                    'ifc_path': ifc_path,
                    'ids_path': ids_path,
                }
        else:
            return {
                'ok': False,
                'status': 'bad_json',
                'reason': u"Worker did not produce output JSON (exit code {0}): {1}".format(
                    res.get('exit_code'), res.get('output', '').strip()
                ),
                'seconds': elapsed,
                'specifications': [],
                'ifc_path': ifc_path,
                'ids_path': ids_path,
            }

        # Check worker crash error
        if data.get('error'):
            tail = data['error'].strip().splitlines()[-1] if data['error'].strip() else u'Crash'
            return {
                'ok': False,
                'status': 'not_run',
                'error': data['error'],
                'reason': u"Worker crash: {0}".format(tail),
                'seconds': elapsed,
                'specifications': [],
                'ifc_path': ifc_path,
                'ids_path': ids_path,
            }

        # Check invalid IDS
        if data.get('ids_invalid'):
            result = dict(data)
            result['ok'] = False
            result['status'] = 'invalid_ids'
            result['reason'] = data['ids_invalid']
            result['seconds'] = elapsed
            result['ifc_path'] = ifc_path
            result['ids_path'] = ids_path
            return result

        result = dict(data)
        result['ok'] = True
        result['status'] = 'completed'
        result['reason'] = None
        result['seconds'] = elapsed
        result['ifc_path'] = ifc_path
        result['ids_path'] = ids_path
        return result

    finally:
        try:
            if os.path.isfile(out_json_path):
                os.remove(out_json_path)
        except Exception:
            pass


def summarize(result):
    """Produce human-readable single-line summary of IDS check result.

    Formats:
    - "IDS: N passed, M failed[, K unsupported]"
    - "IDS: not run (<reason>)"
    - "IDS: invalid IDS file (<message>)"
    """
    if not isinstance(result, dict):
        return u"IDS: not run (no result)"

    if result.get('ids_invalid'):
        return u"IDS: invalid IDS file ({0})".format(result['ids_invalid'])

    if result.get('status') == 'not_run' or (not result.get('ok') and result.get('status') in ('timeout', 'cancelled', 'error', 'bad_json')):
        return u"IDS: not run ({0})".format(result.get('reason') or u'unknown reason')

    specs = result.get('specifications') or []
    n_passed = sum(1 for s in specs if s.get('status') == 'pass')
    n_failed = sum(1 for s in specs if s.get('status') == 'fail')
    n_unsupported = sum(1 for s in specs if s.get('status') == 'unsupported')
    if not n_unsupported and result.get('unsupported'):
        n_unsupported = len(result['unsupported'])

    if n_unsupported > 0:
        return u"IDS: {0} passed, {1} failed, {2} unsupported".format(n_passed, n_failed, n_unsupported)
    return u"IDS: {0} passed, {1} failed".format(n_passed, n_failed)


# =============================================================================
# Excel Report Generation
# =============================================================================

def write_ids_report(result, xlsx_path):
    """Write an Excel report from IDS check results using bainona.xlsx_core.

    Creates three sheets:
    - 'Summary': files, hashes, schema, versions, counts, invalid IDS message
    - 'Failures': one row per failed requirement
    - 'Specifications': one row per specification
    """
    from bainona.xlsx_core import WorksheetSpec, write_workbook

    if not isinstance(result, dict):
        result = {}

    specs = result.get('specifications') or []
    n_passed = sum(1 for s in specs if s.get('status') == 'pass')
    n_failed = sum(1 for s in specs if s.get('status') == 'fail')
    n_na = sum(1 for s in specs if s.get('status') == 'not-applicable')
    n_unsupported = sum(1 for s in specs if s.get('status') == 'unsupported')
    if not n_unsupported and result.get('unsupported'):
        n_unsupported = len(result['unsupported'])

    # 1. Summary sheet
    summary_rows = [
        [u'IFC File', text_type(result.get('ifc_path', '') or '')],
        [u'IFC SHA-256', text_type(result.get('ifc_sha256', '') or '')],
        [u'IFC Schema', text_type(result.get('ifc_schema', '') or '')],
        [u'IDS File', text_type(result.get('ids_path', '') or '')],
        [u'IDS SHA-256', text_type(result.get('ids_sha256', '') or '')],
        [u'IfcOpenShell Version', text_type(result.get('ifcopenshell_version', '') or '')],
        [u'ifctester Version', text_type(result.get('ifctester_version', '') or '')],
        [u'Specifications Passed', text_type(n_passed)],
        [u'Specifications Failed', text_type(n_failed)],
        [u'Specifications Not Applicable', text_type(n_na)],
        [u'Specifications Unsupported', text_type(n_unsupported)],
        [u'Invalid IDS Message', text_type(result.get('ids_invalid') or 'None')],
        [u'Execution Duration (s)', text_type(round(result.get('seconds', 0.0), 2))],
        [u'Status Summary', text_type(summarize(result))],
    ]
    summary_sheet = WorksheetSpec(
        name=u'Summary',
        headers=[u'Property', u'Value'],
        rows=summary_rows,
        column_widths={0: 25, 1: 50},
        freeze_header=True
    )

    # 2. Failures sheet
    failures_rows = []
    for spec in specs:
        sname = text_type(spec.get('name', ''))
        for f in spec.get('failures', []):
            failures_rows.append([
                sname,
                text_type(f.get('facet', '')),
                text_type(f.get('expected', '')),
                text_type(f.get('actual', '')),
                text_type(f.get('global_id', '')),
                text_type(f.get('step_id', '')),
                text_type(f.get('entity_type', '')),
            ])
    failures_sheet = WorksheetSpec(
        name=u'Failures',
        headers=[u'Specification', u'Facet', u'Expected', u'Actual / Reason', u'GlobalId', u'STEP ID', u'Entity Type'],
        rows=failures_rows,
        column_widths={0: 25, 1: 30, 2: 20, 3: 35, 4: 25, 5: 12, 6: 18},
        freeze_header=True
    )

    # 3. Specifications sheet
    spec_rows = []
    for spec in specs:
        spec_rows.append([
            text_type(spec.get('name', '')),
            text_type(spec.get('status', '')),
            text_type(spec.get('applicability', '')),
            text_type(len(spec.get('failures', []))),
            text_type(spec.get('unsupported_reason') or ''),
        ])
    specifications_sheet = WorksheetSpec(
        name=u'Specifications',
        headers=[u'Specification', u'Status', u'Applicability', u'Failures Count', u'Notes'],
        rows=spec_rows,
        column_widths={0: 30, 1: 15, 2: 25, 3: 15, 4: 40},
        freeze_header=True
    )

    write_workbook(xlsx_path, [summary_sheet, failures_sheet, specifications_sheet])
