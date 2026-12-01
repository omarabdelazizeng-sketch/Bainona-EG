# -*- coding: utf-8 -*-
"""bsi_config.py -- Batch SP Import config file (save/load) helpers.

Pure data<->file I/O. No WPF, no Revit document writes -- safe to call from
inside the wizard's ShowDialog() event handlers (this is app-level file I/O,
not a document transaction).

JSON schema (bainona.batch_sp_import.config, version 2)::

    {
      "schema": "bainona.batch_sp_import.config",
      "version": 2,
      "saved": "2026-07-17T14:03:00",
      "sp_file": "C:\\BIM\\Standards\\BEC_SharedParams.txt",
      "options": {"update_existing": false, "include_active_doc": false},
      "projects": ["C:\\Models\\Tower-A.rvt"],
      "group_names": ["Structural", "Doors"],
      "mapping_groups": [
        {"name": "Structural",
         "categories": [{"id": -2000011, "name": "Walls"}]}
      ],
      "parameters": [
        {"guid": "f9b8c1a2-...", "name": "BEC_FireRating", "sp_group": "Identity",
         "datatype": "autodesk.spec.string:text-2.0.0",
         "binding_type": "Instance", "ui_group_label": "Identity Data",
         "ui_group_typeid": "autodesk.parameter.group:identityData-1.0.0",
         "mapping_group": "Structural", "vary_by_group": false,
         "visible": true, "description": ""}
      ]
    }

`parameters` lists checked rows only. `mapping_groups` lists ALL roster
groups (empty categories allowed -- a group with no checked params still
round-trips its category set). `datatype` / `visible` / `description` are
always written; they are only consumed by write_embedded_sp_file(), which
regenerates a temporary SP txt when the original file is gone (app-level
DefinitionFile API only -- still no document transaction).
"""

import io
import os
import json
import tempfile

import System
from pyrevit import DB

SCHEMA_ID      = 'bainona.batch_sp_import.config'
CONFIG_VERSION = 2


def save_config_file(path, data):
    """Write `data` (a plain dict matching the schema above) to `path` as
    pretty-printed UTF-8 JSON."""
    txt = json.dumps(data, indent=2, ensure_ascii=False)
    # IronPython 2.7: json.dumps() can hand back either str or unicode
    # depending on whether ensure_ascii found anything non-ASCII to escape.
    # Normalize to unicode before writing through io.open(encoding='utf-8').
    if not isinstance(txt, unicode):
        txt = txt.decode('utf-8')
    with io.open(path, 'w', encoding='utf-8') as f:
        f.write(txt)


def load_config_file(path):
    """Read and validate a config file. Returns the parsed dict.

    Raises ValueError with a user-readable message when the file isn't a
    Batch SP Import config, was saved by a newer version than this tool
    understands, or is missing a required top-level section.
    """
    with io.open(path, 'r', encoding='utf-8') as f:
        data = json.load(f)

    if data.get('schema') != SCHEMA_ID:
        raise ValueError('Not a Batch SP Import config file.')
    if data.get('version', 0) > CONFIG_VERSION:
        raise ValueError(
            'This config was saved by a newer version of Batch SP Import '
            '(version {0}). Update the tool to load it.'.format(data.get('version')))
    for key in ('parameters', 'mapping_groups', 'group_names'):
        if key not in data:
            raise ValueError('Config file is missing required section: "{0}".'.format(key))

    return data


def embedded_temp_path(data):
    """Deterministic temp-file path for a config's regenerated SP txt --
    the same config always maps to the same file, so repeated loads reuse
    it instead of littering the temp folder."""
    stamp = data.get('sp_file') or data.get('saved') or ''
    return os.path.join(tempfile.gettempdir(),
                        'bsi_embedded_{0}.txt'.format(abs(hash(stamp))))


def write_embedded_sp_file(app, data, out_path):
    """Regenerate a Shared Parameter txt from the definitions embedded in a
    config dict, via the app-level DefinitionFile API.

    We deliberately do NOT hand-write the SP txt format -- its legacy
    DATATYPE tokens have no public ForgeTypeId mapping, so Revit itself
    generates the file: point SharedParametersFilename at a fresh empty
    file, then Create() each group/definition through the API.

    Returns (created_count, skipped_list) where skipped_list holds
    (param_name, reason) tuples. Raises ValueError if the empty file
    can't be opened as a DefinitionFile at all.
    """
    with io.open(out_path, 'w', encoding='utf-8') as f:
        f.write(u'')
    app.SharedParametersFilename = out_path
    def_file = app.OpenSharedParameterFile()
    if def_file is None:
        raise ValueError(
            'Could not create a temporary Shared Parameter file at:\n{0}'.format(out_path))

    created      = 0
    skipped      = []
    groups_cache = {}

    for p in (data.get('parameters') or []):
        name     = p.get('name') or '?'
        datatype = p.get('datatype') or ''
        if not datatype:
            skipped.append((name, 'no stored data type'))
            continue
        if 'familytype' in datatype.lower():
            skipped.append((name, 'family-type parameters cannot be regenerated'))
            continue

        group_name = p.get('sp_group') or 'Exported'
        grp = groups_cache.get(group_name)
        if grp is None:
            grp = def_file.Groups.get_Item(group_name)
            if grp is None:
                grp = def_file.Groups.Create(group_name)
            groups_cache[group_name] = grp

        # Per-param try/except: an older Revit may not know a newer spec
        # TypeId -- skip that one parameter instead of failing the file.
        try:
            opts = DB.ExternalDefinitionCreationOptions(
                p['name'], DB.ForgeTypeId(datatype))
            opts.GUID        = System.Guid(p['guid'])
            opts.Visible     = bool(p.get('visible', True))
            opts.Description = p.get('description') or ''
            grp.Definitions.Create(opts)
            created += 1
        except Exception as ex:
            skipped.append((name, str(ex)))

    return created, skipped
