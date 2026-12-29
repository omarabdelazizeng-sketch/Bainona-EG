# -*- coding: utf-8 -*-
# model_files.py -- read-only checks on model files, shared by the tools that open them.
# Author: Omar Abdelaziz
#
# Moved unchanged from Relinquish All Mine (ram_files.py), which imports these names.
# Nothing here opens a document or writes to one.
#
# Every Revit member used here exists with the same signature in Revit 2024,
# 2025 and 2027 (checked against those RevitAPI.dll files on 18.11.2026).

import os
import re

from Autodesk.Revit.DB import ModelPathUtils
from System.IO import FileInfo

# Revit Server paths open through ModelPath like any file; cloud models do not.
_SERVER_PREFIX = 'RSN://'


# =============================================================================
# PATH IDENTITY
# =============================================================================
# The same central can be spelled two ways: through a mapped drive (S:\...)
# or through its UNC path (\\server\share\...). Revit records a local's
# central in whatever spelling was used when the local was made, so comparing
# path TEXT misses that a model is already open. file_keys() returns every key
# a file is known by; two paths are the same file when they share a key.

_DRIVE_CACHE = {}


def _drive_root(letter):
    """UNC root of a mapped drive letter, from HKCU\\Network, or None."""
    if letter in _DRIVE_CACHE:
        return _DRIVE_CACHE[letter]
    root = None
    try:
        from Microsoft.Win32 import Registry
        key = Registry.CurrentUser.OpenSubKey('Network\\' + letter)
        if key is not None:
            try:
                root = key.GetValue('RemotePath') or None
            finally:
                key.Close()
    except Exception:
        root = None
    _DRIVE_CACHE[letter] = root
    return root


def canonical(path):
    """Comparable spelling: mapped drive -> UNC where Windows records the
    mapping, case and separators normalised."""
    if not path:
        return ''
    p = path.strip()
    if '://' in p:
        return p.rstrip('/').upper()
    p = os.path.normpath(p)
    if len(p) >= 2 and p[1] == ':':
        root = _drive_root(p[0].upper())
        if root:
            p = root.rstrip('\\') + p[2:]
    return os.path.normcase(p)


def _identity(path):
    """(name, size, created, modified) of a file on disk, or None.

    Catches drive mappings the registry does not record (non-persistent
    ones). Creation time differs between a file and a copy of it, so an
    archived copy is not mistaken for the live central.
    """
    if not path or '://' in path:
        return None
    try:
        fi = FileInfo(path)
        if not fi.Exists:
            return None
        return ('id', fi.Name.lower(), fi.Length,
                fi.CreationTimeUtc.Ticks, fi.LastWriteTimeUtc.Ticks)
    except Exception:
        return None


def file_keys(path):
    keys = [('path', canonical(path))]
    ident = _identity(path)
    if ident:
        keys.append(ident)
    return keys


def same_file(a, b):
    return bool(set(file_keys(a)) & set(file_keys(b)))


# =============================================================================
# SMALL HELPERS
# =============================================================================

def is_server_path(path):
    return bool(path) and path.strip().upper().startswith(_SERVER_PREFIX)


def is_cloud_path(path):
    return bool(path) and '://' in path and not is_server_path(path)


def first_line(ex):
    text = str(ex).strip()
    return text.split('\n')[0] if text else ex.__class__.__name__


def base_name(path):
    if not path:
        return ''
    return re.split(r'[\\/]', path.rstrip('\\/'))[-1]


# =============================================================================
# WHAT IS OPEN IN THIS SESSION
# =============================================================================

# Priority when one file matches several open documents.
_STATE_RANK = {'model': 0, 'link': 1, 'local': 2}


def open_paths(app):
    """[(path, state)] for every document in this session.

    'model' = the file itself is open, 'link' = it is loaded as a link in an
    open model (OpenDocumentFile would hand back that link, which cannot be
    synchronized), 'local' = a local copy of that central is open here.
    """
    found = []
    for d in app.Documents:
        try:
            path = d.PathName or ''
            linked = d.IsLinked
        except Exception:
            continue
        if path:
            found.append((path, 'link' if linked else 'model'))
        try:
            if d.IsWorkshared and not linked:
                central = ModelPathUtils.ConvertModelPathToUserVisiblePath(
                    d.GetWorksharingCentralModelPath())
                if central and not same_file(central, path):
                    found.append((central, 'local'))
        except Exception:
            # A detached or cloud document has no readable central path.
            continue
    return found


def open_state(open_list, path):
    """'model' / 'link' / 'local' when `path` is open in the session, else None."""
    keys = set(file_keys(path))
    best = None
    for other, state in open_list:
        if keys & set(file_keys(other)):
            if best is None or _STATE_RANK[state] < _STATE_RANK[best]:
                best = state
    return best


# =============================================================================
# VERSION GATE
# =============================================================================

def version_gate(info, saved_in):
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
