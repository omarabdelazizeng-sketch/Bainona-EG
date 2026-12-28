# -*- coding: utf-8 -*-
# ram_files.py -- read-only checks on the model files Relinquish All Mine runs on.
# Author: Omar Abdelaziz
#
# Nothing here opens a document or writes to one. BasicFileInfo.Extract reads
# the file header only. script.py calls classify() again right before opening
# each file, because what is open in the session can change after the window
# closed.
#
# Every Revit member used here exists with the same signature in Revit 2024,
# 2025 and 2027 (checked against those RevitAPI.dll files on 18.11.2026).

import os
import re

from Autodesk.Revit.DB import BasicFileInfo

# Path identity, small helpers, open_paths / open_state and the version gate
# live in bainona.model_files (shared with other tools). Importing them here
# keeps `from ram_files import ...` working for every Relinquish module.
from bainona.model_files import (  # noqa: F401
    canonical, file_keys, same_file,
    is_server_path, is_cloud_path, first_line, base_name,
    open_paths, open_state, version_gate,
)

# Revit's own backups: "Model.0001.rvt" next to the file, "<Model>_backup" folder.
_BACKUP_FILE_RE = re.compile(r'\.\d{4}\.rvt$', re.IGNORECASE)
_BACKUP_DIR_SUFFIX = '_backup'


class FileCheck(object):
    """Outcome of inspecting one path.

    `path` is the file that would be opened. It differs from `picked_path`
    when the user picked a LOCAL copy: the tool then runs on that local's
    central, and `via_local` is True so the window can say so.

    `open_here` is 'model' / 'link' / 'local' when the ONLY thing stopping the
    row is that the file is open in this Revit session. Your own Relinquish
    cannot run then, but For another user can: it runs in a second Revit
    that has nothing open.
    """

    def __init__(self, path, ready, status, saved_in='', workshared=True,
                 open_here=None):
        self.path = path
        self.picked_path = path
        self.via_local = False
        self.ready = ready
        self.status = status
        self.saved_in = saved_in
        self.workshared = workshared
        self.open_here = open_here

    @property
    def other_user_ok(self):
        """True when For another user may run this row."""
        return self.ready or bool(self.open_here)

    @property
    def file_name(self):
        return base_name(self.path)

    @property
    def folder(self):
        if is_server_path(self.path):
            return self.path[:len(self.path) - len(self.file_name)].rstrip('/')
        return os.path.dirname(self.path)


def unchecked(path):
    """A row restored from the remembered list, not read yet."""
    return FileCheck(path, False, 'Not checked yet: click Re-check')


# =============================================================================
# WHAT IS OPEN IN THIS SESSION
# =============================================================================
# open_paths() and open_state() (with their rank table) are in bainona.model_files.

# Said on rows that only "For another user" can run (it uses a second Revit).
_OPEN_REASON = {
    'model': ('Open in this Revit: For another user can run it; for your own '
              'elements close it first'),
    'link':  ('Linked in an open model: For another user can run it; for your '
              'own elements close that model first'),
    'local': ('Your local copy is open here: For another user can run it; for '
              'your own elements sync that local instead'),
}


# =============================================================================
# CLASSIFY ONE FILE
# =============================================================================
# The version gate is bainona.model_files.version_gate.

def _via_local(check, local_path):
    """Mark a central reached through a picked local copy."""
    check.picked_path = local_path
    check.via_local = True
    if check.ready:
        check.status = 'Ready: you picked local copy "{0}"; this runs on its central'.format(
            base_name(local_path))
    else:
        check.status = '{0} (picked local copy "{1}")'.format(check.status, base_name(local_path))
    return check


def classify(path, open_list, _from_local=False):
    """Inspect `path` and return a FileCheck. Never raises."""
    path = (path or '').strip()

    if is_server_path(path):
        # Not readable from disk: BasicFileInfo needs a file path. A Revit
        # Server host only serves its own Revit version, so a model from
        # another version fails to open instead of being upgraded.
        state = open_state(open_list, path)
        if state:
            return FileCheck(path, False, _OPEN_REASON[state], open_here=state)
        return FileCheck(path, True, 'Ready (Revit Server: version checked when opened)')

    if is_cloud_path(path):
        return FileCheck(path, False, 'Cloud model: use Collaborate > Relinquish All Mine in Revit')

    if not os.path.isfile(path):
        return FileCheck(path, False, 'File not found')

    try:
        info = BasicFileInfo.Extract(path)
    except Exception as ex:
        return FileCheck(path, False, 'Cannot read file: {0}'.format(first_line(ex)))

    try:
        saved_in = info.Format or ''
    except Exception:
        saved_in = ''

    if not info.IsWorkshared:
        return FileCheck(path, False, 'Not workshared', saved_in, workshared=False)

    if not info.IsCentral:
        central = ''
        try:
            central = info.CentralPath or ''
        except Exception:
            pass
        if _from_local or not central:
            return FileCheck(path, False, 'Local copy: its central could not be found', saved_in)
        reason = version_gate(info, saved_in)
        if reason:
            return FileCheck(path, False, reason, saved_in)
        check = classify(central, open_list, _from_local=True)
        if not check.saved_in:
            check.saved_in = saved_in
        return _via_local(check, path)

    reason = version_gate(info, saved_in)
    if reason:
        return FileCheck(path, False, reason, saved_in)

    # Read-only first: it blocks For another user too, being open here does not.
    if not os.access(path, os.W_OK):
        return FileCheck(path, False, 'Read-only: no write access to the central', saved_in)

    state = open_state(open_list, path)
    if state:
        return FileCheck(path, False, _OPEN_REASON[state], saved_in, open_here=state)

    return FileCheck(path, True, 'Ready', saved_in)


def scan_folder(root, limit=2000):
    """Every .rvt under `root` (recursive), skipping Revit backups.

    Returns (paths, truncated). Stops at `limit` files so a mistaken pick of a
    whole server share cannot hang Revit.
    """
    found = []
    for current, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if not d.lower().endswith(_BACKUP_DIR_SUFFIX))
        for name in sorted(files):
            if not name.lower().endswith('.rvt') or _BACKUP_FILE_RE.search(name):
                continue
            found.append(os.path.join(current, name))
            if len(found) >= limit:
                return found, True
    return found, False
