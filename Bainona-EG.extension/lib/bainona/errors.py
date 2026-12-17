# -*- coding: utf-8 -*-
# bainona/errors.py  --  Centralised error logging and crash protection.
# Author: Omar Abdelaziz
#
# Usage
# -----
# Entry point (every script.py):
#
#     if __name__ == '__main__':
#         from bainona.errors import run_tool
#         run_tool(main, __title__)
#
# Step-level error (inside main / helpers):
#
#     from bainona.errors import report_error
#     ...
#     except Exception as ex:
#         report_error('Loading model data', ex, output, __title__)
#         return
#
# Transaction helper:
#
#     from bainona.errors import safe_transaction
#     ok = safe_transaction(doc, 'My TX', lambda: do_work(), output, __title__)
#
# Log file:  %APPDATA%\Bainona-EG\errors.log

from bainona.transactions import commit, safe_rollback
import os
import traceback
import datetime

_LOG_DIR  = os.path.join(os.environ.get('APPDATA', ''), 'Bainona-EG')
_LOG_FILE = os.path.join(_LOG_DIR, 'errors.log')


def get_log_path():
    """Return the absolute path to the errors log file."""
    return _LOG_FILE


# =============================================================================
# INTERNAL HELPERS
# =============================================================================

def _ensure_log_dir():
    """Create the log directory if it does not exist (silently ignores errors)."""
    try:
        if not os.path.isdir(_LOG_DIR):
            os.makedirs(_LOG_DIR)
    except Exception:
        pass


def _timestamp():
    return datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')


def _write_to_log(lines):
    """Append lines to the log file, silently ignoring any I/O error."""
    _ensure_log_dir()
    try:
        with open(_LOG_FILE, 'a') as f:
            for line in lines:
                f.write(line + '\n')
            f.write('\n')
    except Exception:
        pass


def _log_error(tool_name, step_label, exc):
    """Write a full error entry (header + step + traceback) to the log file."""
    tb_text = traceback.format_exc()
    if not tb_text or tb_text.strip() == 'None':
        tb_text = repr(exc)
    _write_to_log([
        '[ERROR]  {0} | tool={1}'.format(_timestamp(), tool_name or 'unknown'),
        '  step : {0}'.format(step_label or 'unhandled'),
        tb_text,
    ])


# =============================================================================
# PUBLIC API
# =============================================================================

def log_launch(tool_name):
    """
    Record a tool launch to the log file.
    Called automatically by run_tool(); can also be called manually
    in scripts that do not use run_tool().
    """
    _write_to_log([
        '[LAUNCH] {0} | tool={1}'.format(_timestamp(), tool_name or 'unknown'),
    ])


def report_error(step_label, exception, output, tool_name=None):
    """
    Standard reporter for expected step-level failures.

    - Prints markdown to the pyRevit output panel (if output is not None).
    - Appends a timestamped entry with full traceback to the log file.
    - Shows a user-friendly Revit TaskDialog.

    Parameters
    ----------
    step_label  : str   -- short description of the failing step (shown in dialog)
    exception   : Exception
    output      : pyRevit output object, or None (e.g. RampBuilder has no output)
    tool_name   : str   -- used in log file and dialog title (pass __title__)
    """
    tb_text = traceback.format_exc()
    if not tb_text or tb_text.strip() == 'None':
        tb_text = repr(exception)

    if output is not None:
        try:
            output.print_md('**[ERROR] {0}:** {1}'.format(step_label, str(exception)))
            output.print_md('```\n{0}\n```'.format(tb_text))
        except Exception:
            pass

    _log_error(tool_name, step_label, exception)

    try:
        from Autodesk.Revit.UI import TaskDialog
        title = 'BEC Error'
        if tool_name:
            title = '{0} -- {1}'.format(title, tool_name)
        TaskDialog.Show(title, '{0}\n\n{1}'.format(step_label, str(exception)))
    except Exception:
        pass


def safe_transaction(doc, tx_name, work_func, output, tool_name=None):
    """
    Execute work_func inside a single Revit Transaction.
    Commits on success; rolls back and calls report_error on failure.

    Parameters
    ----------
    doc       : Revit Document
    tx_name   : str      -- transaction name (shown on the undo stack)
    work_func : callable -- zero-argument callable; perform all Revit writes here
    output    : pyRevit output object, or None
    tool_name : str      -- used in error reporting (pass __title__)

    Returns
    -------
    True if the transaction committed, False if it was rolled back.
    """
    from Autodesk.Revit.DB import Transaction
    t = Transaction(doc, tx_name)
    try:
        t.Start()
        work_func()
        commit(t)
        return True
    except Exception as ex:
        safe_rollback(t)
        report_error(tx_name, ex, output, tool_name)
        return False


def _import_hint(exc):
    """Return extra dialog text for an ImportError, else ''.

    'cannot import X from bainona' means the bainona folder Python found has
    no X.py: an incomplete server sync, or another copy of the extension
    loaded first. Naming the folder tells the two apart.
    """
    if not isinstance(exc, ImportError):
        return ''
    try:
        import bainona
        folder = os.path.dirname(os.path.abspath(bainona.__file__))
    except Exception:
        folder = 'unknown'
    return ('\n\nShared library folder in use:\n{0}\n\n'
            'If a file is missing there, this copy of the extension is '
            'incomplete. Ask for it to be synced again, then close and '
            'reopen Revit.').format(folder)


def run_tool(main_func, tool_name):
    """
    Crash-safe entry point wrapper for script.py main() functions.

    - Logs every launch to the log file.
    - Calls main_func().
    - If an unhandled exception escapes main_func, logs it and shows a
      TaskDialog with the log file path so the user can report the issue.

    Usage in script.py::

        if __name__ == '__main__':
            from bainona.errors import run_tool
            run_tool(main, __title__)
    """
    log_launch(tool_name)
    try:
        main_func()
    except Exception as ex:
        _log_error(tool_name, 'unhandled', ex)
        hint = _import_hint(ex)
        if hint:
            _write_to_log(['  import hint:' + hint.replace('\n', ' ')])
        try:
            from Autodesk.Revit.UI import TaskDialog
            TaskDialog.Show(
                'BEC -- Unexpected Error',
                'Tool: {0}\n\n'
                'An unexpected error occurred and the tool was stopped.\n\n'
                'Error: {1}{3}\n\n'
                'Full details saved to:\n{2}'.format(
                    tool_name or 'unknown', str(ex), _LOG_FILE, hint)
            )
        except Exception:
            pass
