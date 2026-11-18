# -*- coding: utf-8 -*-
# ram_files.py -- read-only checks on the model files Relinquish All Mine runs on.
# Author: Omar Abdelaziz
#
# Nothing here opens a document or writes to one. BasicFileInfo.Extract reads
# the file header only, so it is safe inside the WPF window, and script.py
# calls classify() again right before opening each file, because what is open
# in the session can change after the window closed.
#
# Every member used here exists with the same signature in Revit 2024 and
# Revit 2027 (checked against both RevitAPI.dll files on 18.11.2026).

import os
import re

from Autodesk.Revit.DB import BasicFileInfo, ModelPathUtils

# Revit's own backups: "Model.0001.rvt" next to the file, "<Model>_backup" folder.
_BACKUP_FILE_RE = re.compile(r'\.\d{4}\.rvt$', re.IGNORECASE)
_BACKUP_DIR_SUFFIX = '_backup'

# Revit Server paths open through ModelPath like any file; cloud models do not.
_SERVER_PREFIX = 'RSN://'


class FileCheck(object):
    """Outcome of inspecting one path. `path` may differ from the path that was
    asked about: a local copy is swapped for its central."""

    def __init__(self, path, ready, status, saved_in='', workshared=True):
        self.path = path
        self.ready = ready
        self.status = status
        self.saved_in = saved_in
        self.workshared = workshared

    @property
    def file_name(self):
        return _base_name(self.path)

    @property
    def folder(self):
        if is_server_path(self.path):
            return self.path[:len(self.path) - len(self.file_name)].rstrip('/')
        return os.path.dirname(self.path)


def norm(path):
    """Comparable form of a path (case-insensitive, normalised separators)."""
    if not path:
        return ''
    if '://' in path:
        return path.strip().rstrip('/').upper()
    return os.path.normcase(os.path.normpath(path.strip()))


def is_server_path(path):
    return bool(path) and path.strip().upper().startswith(_SERVER_PREFIX)


def is_cloud_path(path):
    return bool(path) and '://' in path and not is_server_path(path)


def first_line(ex):
    text = str(ex).strip()
    return text.split('\n')[0] if text else ex.__class__.__name__


def _base_name(path):
    if not path:
        return ''
    return re.split(r'[\\/]', path.rstrip('\\/'))[-1]


def open_paths(app):
    """{normalised path: how it is open} for every document in this session.

    'model' = the file itself is open, 'link' = it is loaded as a link in an
    open model (OpenDocumentFile would hand back that link, which cannot be
    synchronized), 'local' = a local copy of that central is open here.
    """
    found = {}
    for d in app.Documents:
        try:
            path = d.PathName
            if path:
                found[norm(path)] = 'link' if d.IsLinked else 'model'
        except Exception:
            continue
        try:
            if d.IsWorkshared and not d.IsLinked:
                central = ModelPathUtils.ConvertModelPathToUserVisiblePath(
                    d.GetWorksharingCentralModelPath())
                if central and norm(central) != norm(path):
                    found.setdefault(norm(central), 'local')
        except Exception:
            # A detached or cloud document has no readable central path.
            continue
    return found


_OPEN_REASON = {
    'model': 'Already open in this Revit session',
    'link':  'Loaded as a link in an open model: close that model first',
    'local': 'A local copy is open here: use Collaborate > Relinquish All Mine in it',
}


def _version_gate(info, saved_in):
    """None when the file was saved in this Revit version, else the reason."""
    try:
        if info.IsSavedInLaterVersion:
            return 'Saved in a newer Revit ({0})'.format(saved_in or '?')
        if not info.IsSavedInCurrentVersion:
            # Opening it here would upgrade the central. Never sync that.
            return 'Saved in Revit {0}: run this tool in Revit {0}'.format(saved_in or '?')
    except Exception as ex:
        return 'Cannot read file version: {0}'.format(first_line(ex))
    return None


def classify(path, open_map, _from_local=False):
    """Inspect `path` and return a FileCheck. Never raises."""
    path = (path or '').strip()

    if is_server_path(path):
        # Not readable from disk: BasicFileInfo needs a file path. The version
        # gate was already applied to the local that pointed here, if any.
        state = open_map.get(norm(path))
        if state:
            return FileCheck(path, False, _OPEN_REASON[state])
        return FileCheck(path, True, 'Ready (Revit Server central)')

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
        if is_server_path(central):
            reason = _version_gate(info, saved_in)
            if reason:
                return FileCheck(central, False, reason, saved_in)
            check = classify(central, open_map, _from_local=True)
            check.saved_in = saved_in
            return check
        return classify(central, open_map, _from_local=True)

    reason = _version_gate(info, saved_in)
    if reason:
        return FileCheck(path, False, reason, saved_in)

    state = open_map.get(norm(path))
    if state:
        return FileCheck(path, False, _OPEN_REASON[state], saved_in)

    if not os.access(path, os.W_OK):
        return FileCheck(path, False, 'Read-only: no write access to the central', saved_in)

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
