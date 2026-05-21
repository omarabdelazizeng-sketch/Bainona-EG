# -*- coding: utf-8 -*-
# Batch Renamer -- Shared Parameter .txt file I/O helpers.
# Called from script.py BEFORE the Revit Transaction.
# NO Revit writes happen here -- only file system operations.
# Author: Omar Abdelaziz

import os
import shutil


# =============================================================================
# MODE A -- user has the .txt file
# =============================================================================

def backup_and_rewrite(txt_path, rename_pairs):
    """
    1. Read the existing .txt file.
    2. Save a backup alongside it as <basename>.bak (overwrite if exists).
    3. Rewrite every PARAM line whose NAME field matches a current_name in
       rename_pairs -- replaces only the NAME field, all other fields are
       preserved exactly.
    4. Write the modified content back to the same .txt path.

    rename_pairs : list of (current_name, new_name) for the SELECTED shared
                   parameter rows.
    Returns      : (success: bool, log_lines: list[str])
    """
    rename_dict = {cur: new for cur, new in rename_pairs}
    log = []

    # --- Read ----------------------------------------------------------------
    try:
        with open(txt_path, 'r') as fh:
            original = fh.read()
    except Exception as ex:
        return False, ['ERR reading .txt file: {0}'.format(str(ex))]

    # --- Backup --------------------------------------------------------------
    bak_path = os.path.splitext(txt_path)[0] + '.bak'
    try:
        shutil.copy2(txt_path, bak_path)
        log.append(u'✓ Shared parameter file backed up → {0}'.format(
            os.path.basename(bak_path)))
    except Exception as ex:
        return False, ['ERR creating .bak backup: {0}'.format(str(ex))]

    # --- Rewrite PARAM lines -------------------------------------------------
    # .txt line format (tab-separated):
    #   PARAM  <GUID>  <NAME>  <DATATYPE>  <DATACATEGORY>  <GROUP>
    #          <VISIBLE>  <DESCRIPTION>  <USERMODIFIABLE>
    new_lines = []
    changed   = 0

    for line in original.splitlines(True):      # splitlines(True) keeps \r\n
        stripped = line.rstrip('\r\n')
        if stripped.startswith('PARAM\t'):
            parts = stripped.split('\t')
            if len(parts) >= 3:
                old_name = parts[2]
                if old_name in rename_dict:
                    parts[2] = rename_dict[old_name]
                    # Reconstruct line, preserving original line ending
                    ending = line[len(stripped):]
                    line   = '\t'.join(parts) + ending
                    changed += 1
        new_lines.append(line)

    # --- Write back ----------------------------------------------------------
    try:
        with open(txt_path, 'w') as fh:
            fh.writelines(new_lines)
        log.append(u'✓ Shared parameter file updated ({0} name(s) changed)'.format(changed))
    except Exception as ex:
        return False, ['ERR writing updated .txt file: {0}'.format(str(ex))]

    return True, log


# =============================================================================
# MODE B -- reconstruct .txt from model GUIDs
# =============================================================================

def reconstruct_from_model(doc, save_path, rename_pairs):
    """
    Generate a valid Revit shared parameter .txt file from every
    SharedParameterElement in the project.

    - GUIDs are preserved exactly.
    - Names in rename_pairs are written with their new values; all other
      parameters keep their current names.
    - ParameterType and ParameterGroup are read from the model definition.

    rename_pairs : list of (current_name, new_name) for SELECTED SP rows.
    Returns      : (success: bool, log_lines: list[str])
    """
    from Autodesk.Revit.DB import SharedParameterElement

    rename_dict   = {cur: new for cur, new in rename_pairs}
    log           = []
    group_id_map  = {}    # pg_str → int id  (assigned in encounter order)
    group_name_map = {}   # pg_str → display name
    _next_id      = [1]   # mutable int via list so inner fn can mutate

    def _get_group_id(pg):
        key = str(pg)
        if key not in group_id_map:
            group_id_map[key]  = _next_id[0]
            # "PG_IDENTITY_DATA" → "Identity Data"
            group_name_map[key] = (key.replace('PG_', '')
                                      .replace('_', ' ')
                                      .title())
            _next_id[0] += 1
        return group_id_map[key]

    # --- Collect all shared params via ParameterBindings iterator ------------
    param_rows = []   # (group_id, guid_str, name, datatype_str)

    try:
        it = doc.ParameterBindings.ForwardIterator()
        while it.MoveNext():
            defn = it.Key
            elem = doc.GetElement(defn.Id)
            if not isinstance(elem, SharedParameterElement):
                continue
            name = rename_dict.get(defn.Name, defn.Name)   # use new if renaming
            guid = str(elem.GuidValue)
            gid  = _get_group_id(defn.ParameterGroup)
            pt   = _param_type_str(defn)
            param_rows.append((gid, guid, name, pt))
    except Exception as ex:
        return False, ['ERR collecting parameters from model: {0}'.format(str(ex))]

    if not param_rows:
        return False, ['No shared parameters found in model — nothing to reconstruct.']

    # --- Build file content --------------------------------------------------
    lines = [
        '# This is a Revit shared parameter file.\n',
        '# Do not edit manually.\n',
        '*META\tVERSION\tMINVERSION\n',
        'META\t2\t1\n',
        '*GROUP\tID\tNAME\n',
    ]
    for pg_str, gid in sorted(group_id_map.items(), key=lambda kv: kv[1]):
        lines.append('GROUP\t{0}\t{1}\n'.format(gid, group_name_map[pg_str]))

    lines.append(
        '*PARAM\tGUID\tNAME\tDATATYPE\tDATACATEGORY\tGROUP\t'
        'VISIBLE\tDESCRIPTION\tUSERMODIFIABLE\n'
    )
    for gid, guid, name, pt in sorted(param_rows, key=lambda r: r[0]):
        lines.append('PARAM\t{0}\t{1}\t{2}\t\t{3}\t1\t\t1\n'.format(
            guid, name, pt, gid))

    # --- Write ---------------------------------------------------------------
    try:
        with open(save_path, 'w') as fh:
            fh.writelines(lines)
        log.append(u'✓ Reconstructed shared parameter file saved → {0}'.format(
            os.path.basename(save_path)))
        log.append(u'  {0} parameter(s) written across {1} group(s)'.format(
            len(param_rows), len(group_id_map)))
    except Exception as ex:
        return False, ['ERR writing reconstructed .txt: {0}'.format(str(ex))]

    return True, log


# =============================================================================
# INTERNAL HELPER
# =============================================================================

# ParameterType enum name → Revit .txt DATATYPE string
_PARAM_TYPE_MAP = {
    'Text':              'TEXT',
    'Integer':           'INTEGER',
    'Number':            'NUMBER',
    'Length':            'LENGTH',
    'Area':              'AREA',
    'Volume':            'VOLUME',
    'Angle':             'ANGLE',
    'YesNo':             'YESNO',
    'Currency':          'CURRENCY',
    'URL':               'URL',
    'Material':          'MATERIAL',
    'Image':             'IMAGE',
    'MultilineText':     'MULTILINETEXT',
    'FamilyType':        'FAMILY_TYPE',
    'Invalid':           'TEXT',    # fallback
}


def _param_type_str(defn):
    """
    Return the .txt DATATYPE string for an InternalDefinition.
    ParameterType was deprecated in Revit 2022 but still present through
    2026; fall back to TEXT on AttributeError for future-proofing.
    """
    try:
        pt_name = defn.ParameterType.ToString()
        return _PARAM_TYPE_MAP.get(pt_name, 'TEXT')
    except Exception:
        return 'TEXT'
