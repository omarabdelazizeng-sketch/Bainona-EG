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
always written but only consumed by the optional Phase 7 (embedded
definitions regeneration) -- everything else ignores them.
"""

import io
import json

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
