# -*- coding: utf-8 -*-
# Batch Renamer -- rename Shared Params / Patterns / Families / View
# Templates / Project Params in batch (Find & Replace, Add Prefix, Add Suffix).
# Author: Omar Abdelaziz

__title__  = 'Batch\nRenamer'
__author__ = 'Omar Abdelaziz'
__doc__ = """Version = 0.3 (scan logic)
Date    = 20.05.2026
_____________________________________________________________________
Description:

Bulk rename project content using Find & Replace, Add Prefix, or
Add Suffix. Covers Shared Parameters, Line Patterns, Fill Patterns,
Loaded Families, View Templates, and Project Parameters.

Three screens in one window:
  1. Setup  -- pick operation, categories, SP file source
  2. Review -- per-category tabs with checkbox preview of new names
  3. Results -- log of every rename / error + summary

_____________________________________________________________________
Status:

Step 3 -- scan logic wired. apply_transform() and scan_model() added.
Results printed to output panel. Screen 2 (Review) not yet built.
"""


# =============================================================================
# STEP 1 -- IMPORTS
# =============================================================================

import re
import traceback

from Autodesk.Revit.DB import (
    Element,
    Family,
    FillPatternElement,
    FilteredElementCollector,
    LinePatternElement,
    SharedParameterElement,
    Transaction,
    View,
)
from pyrevit import script as pyscript

from br_window   import OA_BatchRenamerWindow
from br_sp_file  import backup_and_rewrite, reconstruct_from_model

output = pyscript.get_output()

uidoc = __revit__.ActiveUIDocument  # noqa: F821
doc   = uidoc.Document


# =============================================================================
# TRANSFORM LOGIC
# =============================================================================

def apply_transform(name, mode, find='', replace='', prefix='', suffix='',
                    case_sensitive=False):
    """
    Apply a single rename operation to a name string.
    Returns the transformed string (may equal name if nothing changed).
    """
    if mode == 'find_replace':
        if not find:
            return name
        if case_sensitive:
            return name.replace(find, replace)
        else:
            return re.sub(re.escape(find), replace, name, flags=re.IGNORECASE)
    elif mode == 'add_prefix':
        return prefix + name
    elif mode == 'add_suffix':
        return name + suffix
    return name


# =============================================================================
# SCAN MODEL
# =============================================================================

def scan_model(doc, settings):
    """
    Scan the Revit document for elements whose names would change under
    the given transform settings.

    Returns a dict:
    {
      'shared_params':   [{'element': elem, 'current': str, 'new': str}, ...],
      'project_params':  [...],
      'line_patterns':   [...],
      'fill_patterns':   [...],
      'families':        [...],
      'view_templates':  [...],
    }
    Only elements where new != current are included.
    """
    mode           = settings['mode']
    find           = settings.get('find', '')
    replace        = settings.get('replace', '')
    prefix         = settings.get('prefix', '')
    suffix         = settings.get('suffix', '')
    case_sensitive = settings.get('case_sensitive', False)

    def transform(name):
        return apply_transform(name, mode,
                               find=find, replace=replace,
                               prefix=prefix, suffix=suffix,
                               case_sensitive=case_sensitive)

    def make_row(elem, current_name):
        new_name = transform(current_name)
        if new_name != current_name:
            return {'element': elem, 'current': current_name, 'new': new_name}
        return None

    results = {
        'shared_params':  [],
        'project_params': [],
        'line_patterns':  [],
        'fill_patterns':  [],
        'families':       [],
        'view_templates': [],
    }

    # --- Shared Parameters & Project Parameters ---
    if settings.get('cat_shared') or settings.get('cat_project'):
        try:
            it = doc.ParameterBindings.ForwardIterator()
            while it.MoveNext():
                defn = it.Key
                elem = doc.GetElement(defn.Id)
                if elem is None:
                    continue
                name = defn.Name
                is_shared = isinstance(elem, SharedParameterElement)

                if is_shared and settings.get('cat_shared'):
                    row = make_row(elem, name)
                    if row:
                        results['shared_params'].append(row)

                elif not is_shared and settings.get('cat_project'):
                    row = make_row(elem, name)
                    if row:
                        results['project_params'].append(row)
        except Exception:
            output.print_md('**[SCAN] Error scanning parameters:**\n```\n{0}\n```'.format(
                traceback.format_exc()))

    # --- Line Patterns ---
    if settings.get('cat_line'):
        try:
            collector = FilteredElementCollector(doc).OfClass(LinePatternElement)
            for elem in collector:
                if elem.Name == '<Solid>':
                    continue
                row = make_row(elem, elem.Name)
                if row:
                    results['line_patterns'].append(row)
        except Exception:
            output.print_md('**[SCAN] Error scanning line patterns:**\n```\n{0}\n```'.format(
                traceback.format_exc()))

    # --- Fill Patterns ---
    if settings.get('cat_fill'):
        try:
            collector = FilteredElementCollector(doc).OfClass(FillPatternElement)
            for elem in collector:
                row = make_row(elem, elem.Name)
                if row:
                    results['fill_patterns'].append(row)
        except Exception:
            output.print_md('**[SCAN] Error scanning fill patterns:**\n```\n{0}\n```'.format(
                traceback.format_exc()))

    # --- Families ---
    if settings.get('cat_families'):
        try:
            collector = FilteredElementCollector(doc).OfClass(Family)
            for fam in collector:
                # Must use Element.Name.GetValue -- fam.Name raises AttributeError
                name = Element.Name.GetValue(fam)
                row = make_row(fam, name)
                if row:
                    results['families'].append(row)
        except Exception:
            output.print_md('**[SCAN] Error scanning families:**\n```\n{0}\n```'.format(
                traceback.format_exc()))

    # --- View Templates ---
    if settings.get('cat_vt'):
        try:
            collector = FilteredElementCollector(doc).OfClass(View)
            for view in collector:
                if not view.IsTemplate:
                    continue
                row = make_row(view, view.Name)
                if row:
                    results['view_templates'].append(row)
        except Exception:
            output.print_md('**[SCAN] Error scanning view templates:**\n```\n{0}\n```'.format(
                traceback.format_exc()))

    return results


# =============================================================================
# MAIN
# =============================================================================

# =============================================================================
# MAIN — modal loop:
#   Screen 1 → scan → Screen 2 → run → Screen 3
# =============================================================================

# --- Screen 1: Setup --------------------------------------------------------
window = OA_BatchRenamerWindow()
window.ShowDialog()

if window.result_action != 'scan':
    output.print_md('*(Batch Renamer cancelled)*')
else:
    settings = window.result_settings

    # --- Scan ---------------------------------------------------------------
    output.print_md('**Scanning model...**')
    try:
        scan_results = scan_model(doc, settings)
    except Exception:
        output.print_md('**[ERROR] Scan failed:**\n```\n{0}\n```'.format(
            traceback.format_exc()))
        scan_results = None

    if scan_results is not None:
        total = sum(len(v) for v in scan_results.values())
        output.print_md('**Scan complete — {0} item(s) found.**'.format(total))

        # --- Screen 2: Review -----------------------------------------------
        win2 = OA_BatchRenamerWindow(
            start_screen=OA_BatchRenamerWindow.SCREEN_REVIEW,
            scan_results=scan_results,
            settings=settings,
        )
        win2.ShowDialog()

        if win2.result_action == 'scan':
            # User pressed Back then re-scanned — restart (simple: just
            # inform them to click the button again; full loop in Step 6)
            output.print_md('*(Back pressed — re-click Batch Renamer to start again)*')

        elif win2.result_action == 'run':
            selected = win2.result_rows
            output.print_md('**{0} item(s) selected for rename.**'.format(len(selected)))

            log_lines   = []
            counts      = {k: 0 for k in ('shared_params', 'project_params',
                                           'line_patterns', 'fill_patterns',
                                           'families', 'view_templates')}
            error_count = 0
            sp_txt_ok   = True   # True if SP .txt write succeeded or was skipped

            # ----------------------------------------------------------------
            # STEP 5 -- Shared Parameter .txt file (BEFORE Transaction)
            # ----------------------------------------------------------------
            sp_rows = [r for r in selected if r._cat_key == 'shared_params']

            if settings.get('cat_shared') and sp_rows:
                rename_pairs = [(r.Current, r.New) for r in sp_rows]
                sp_mode      = settings.get('sp_mode', 'have')

                if sp_mode == 'have':
                    sp_txt_ok, sp_log = backup_and_rewrite(
                        settings.get('sp_txt_path', ''), rename_pairs)
                else:
                    sp_txt_ok, sp_log = reconstruct_from_model(
                        doc, settings.get('sp_save_path', ''), rename_pairs)

                log_lines.extend(sp_log)

                if not sp_txt_ok:
                    log_lines.append(
                        u'⚠ .txt file operation failed — Revit rename aborted.')
                    log_lines.append(
                        u'  No elements were changed in the model.')
                    error_count += 1

            # ----------------------------------------------------------------
            # STEP 6 -- Revit Transaction
            # ----------------------------------------------------------------
            if sp_txt_ok:
                t = Transaction(doc, 'Batch Rename — BEC Tools')
                try:
                    t.Start()
                    for row in selected:
                        try:
                            row._element.Name = row.New
                            log_lines.append(
                                u'✓ {0}  →  {1}'.format(
                                    row.Current, row.New))
                            counts[row._cat_key] = counts.get(row._cat_key, 0) + 1
                            # Family: remind user to rename the .rfa on disk
                            if row._cat_key == 'families':
                                log_lines.append(
                                    u'  ⚠ Rename .rfa on disk manually: '
                                    u'{0}.rfa  →  {1}.rfa'.format(
                                        row.Current, row.New))
                        except Exception as row_ex:
                            log_lines.append(
                                u'ERR: {0}  →  {1}'.format(
                                    row.Current, str(row_ex)))
                            error_count += 1
                    t.Commit()
                    output.print_md(
                        '**Transaction committed — {0} rename(s), '
                        '{1} error(s).**'.format(
                            sum(counts.values()), error_count))
                except Exception as ex:
                    if t.HasStarted():
                        try:
                            t.RollBack()
                        except Exception:
                            pass
                    log_lines.append(
                        u'ERR: Transaction failed: {0}'.format(str(ex)))
                    if sp_rows and sp_txt_ok:
                        log_lines.append(u'')
                        log_lines.append(
                            u'⚠ The shared parameter .txt was updated '
                            u'before this error.')
                        log_lines.append(
                            u'  Restore from .bak if needed.')
                    error_count += 1

            # ----------------------------------------------------------------
            # STEP 6 -- Show Screen 3 (Results)
            # ----------------------------------------------------------------
            win3 = OA_BatchRenamerWindow(
                log_lines=log_lines,
                counts=counts,
                error_count=error_count,
            )
            win3.ShowDialog()

        else:
            output.print_md('*(Review screen closed without running)*')
