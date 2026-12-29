# -*- coding: utf-8 -*-
"""DWG Layers -- Manage CAD layers per view: visibility, colour, line weight.

Version = 1.0.1.0
Date    = 21.11.2026

How-To:
  1. Click DWG Layers to open the management window.
  2. Select a DWG on the left or view all layers together.
  3. Tick layers to show/hide, recolour (preset swatch or hex), or change line weight.
  4. Choose target views (active view by default, or click 'Apply to views...').
  5. Click Apply to commit overrides, or Reset overrides to clear them.
  6. Save or load layer profiles to reuse configurations.

Last Updates:
- [29.12.2026] pending test -- Tick boxes: one click ticks; Shift-click on a box ticks every row from the last clicked box to this one, in the order on screen; a click on a box in highlighted rows changes them all and keeps the highlight.
Versions are x.c.v.b -- x main (very major redesigns only), c a new feature
tested and working in Revit, v a fix confirmed working, b a failed attempt.
Only a Revit-confirmed outcome moves the number. "pending test" marks a
release not yet confirmed in Revit.

  - [23.11.2026] pending test -- The DWG list and layer grid show only DWGs visible in the target views (view-specific imports in their owner view, model DWGs collected in the view); changing target views refilters, unticks layers that drop out and never applies them; empty-state message when no DWG is in the target views.
  - [22.11.2026] 1.0.1.0 -- Toolbar buttons fit their labels and wrap to a second line on a smaller window (they were clipped and overlapped unless maximised); "Show all"/"Hide all" renamed "Show ticked"/"Hide ticked" (they only ever acted on ticked layers).
  - [22.11.2026] pending test -- Tick grids: Shift-click range selection and Space toggle selected rows; preserve selection and skip protected rows.
  - [21.11.2026] 1.0.0.0 pending test -- Initial release: per-view DWG layer visibility, colour and weight with profiles.
"""

from __future__ import print_function

import os
import sys
import traceback

import clr
clr.AddReference('RevitAPI')
clr.AddReference('RevitAPIUI')

from Autodesk.Revit.DB import (
    BuiltInParameter,
    Color,
    ElementId,
    FilteredElementCollector,
    ImportInstance,
    OverrideGraphicSettings,
    Transaction,
    TransactionGroup,
    View,
    ViewType,
)

from pyrevit import script

from bainona.ids import id_int, make_id
from bainona.transactions import commit, assimilate, safe_rollback, CommitFailed
from bainona.dwg_layers_logic import (
    DwgLayerRow,
    dwg_types_in_view,
    format_colour_hex,
)
from dwgl_window import OA_DwgLayersWindow

# Injected by pyRevit at runtime
__revit__ = __revit__  # noqa: F821


# =============================================================================
# DATA EXTRACTION (READ-ONLY)
# =============================================================================

class _PendingStop(Exception):
    """A commit came back Pending: stop the batch and make no further Revit API calls."""


def _is_template_controlling_vg(template):
    """Return True if the view template controls V/G Overrides for Imported categories."""
    if not template:
        return False
    try:
        non_controlled = template.GetNonControlledTemplateParameterIds()
        import_param_id = ElementId(BuiltInParameter.VIS_GRAPHICS_IMPORT)
        return not non_controlled.Contains(import_param_id)
    except Exception:
        return False


def _collect_views(doc, active_view_id):
    """Collect non-template, non-sheet views for targeting."""
    collector = (FilteredElementCollector(doc)
                 .OfClass(View)
                 .WhereElementIsNotElementType())

    skipped_types = (
        ViewType.Undefined,
        ViewType.DrawingSheet,
        ViewType.ProjectBrowser,
        ViewType.SystemBrowser,
        ViewType.Internal,
    )

    views = []
    for v in collector:
        if v.IsTemplate:
            continue
        try:
            vt = v.ViewType
            if vt in skipped_types:
                continue
        except Exception:
            continue

        vid = id_int(v.Id)
        vname = v.Name
        vtype_str = str(v.ViewType)

        template_name = None
        controls_vg = False
        template_id = v.ViewTemplateId
        if template_id and template_id != ElementId.InvalidElementId:
            template = doc.GetElement(template_id)
            if template:
                template_name = template.Name
                controls_vg = _is_template_controlling_vg(template)

        views.append({
            'id': vid,
            'name': vname,
            'type': vtype_str,
            'template_name': template_name,
            'controls_vg': controls_vg,
            'is_active': (vid == active_view_id),
        })

    # Sort views by name
    return sorted(views, key=lambda x: x['name'].lower())


def _collect_dwgs_and_layers(doc, active_view):
    """Collect all ImportInstance elements, CADLinkTypes, and their subcategory layers."""
    collector = (FilteredElementCollector(doc)
                 .OfClass(ImportInstance)
                 .WhereElementIsNotElementType())

    dwg_dict = {}       # dwg_type_id -> dwg_info
    layer_dict = {}     # (dwg_type_id, layer_name) -> DwgLayerRow
    instances = []      # per-instance placement, for the target-view scope

    for inst in collector:
        cat = inst.Category
        if not cat:
            continue

        type_id = id_int(inst.GetTypeId())
        cad_type = doc.GetElement(inst.GetTypeId()) if inst.GetTypeId() else None

        # Determine DWG file display name
        dwg_name = cat.Name
        if cad_type and hasattr(cad_type, 'get_Parameter'):
            param = cad_type.get_Parameter(BuiltInParameter.IMPORT_SYMBOL_NAME)
            if param and param.AsString():
                dwg_name = param.AsString()

        is_linked = getattr(inst, 'IsLinked', False)
        view_specific = getattr(inst, 'ViewSpecific', False)
        owner_view_name = ''
        if view_specific and inst.OwnerViewId != ElementId.InvalidElementId:
            owner_view = doc.GetElement(inst.OwnerViewId)
            if owner_view:
                owner_view_name = owner_view.Name

        instances.append({
            'id': id_int(inst.Id),
            'type_id': type_id,
            'view_specific': bool(view_specific),
            'owner_view_id': id_int(inst.OwnerViewId) if view_specific else None,
        })

        if type_id not in dwg_dict:
            dwg_dict[type_id] = {
                'id': type_id,
                'name': dwg_name,
                'kind': 'Link' if is_linked else 'Import',
                'view_specific': view_specific,
                'owner_view_name': owner_view_name,
                'instance_count': 1,
            }
        else:
            dwg_dict[type_id]['instance_count'] += 1

        # Process SubCategories (layers)
        subcats = cat.SubCategories
        if not subcats:
            continue

        for subcat in subcats:
            layer_name = subcat.Name
            subcat_id = subcat.Id
            subcat_int = id_int(subcat_id)
            pair_key = (type_id, layer_name)

            if pair_key in layer_dict:
                continue

            # Read visibility in active view
            try:
                is_hidden = active_view.GetCategoryHidden(subcat_id)
                visible = not is_hidden
            except Exception:
                visible = True

            # Read overrides in active view
            colour = None
            weight = None
            try:
                ogs = active_view.GetCategoryOverrides(subcat_id)
                proj_col = ogs.ProjectionLineColor
                if proj_col and proj_col.IsValid:
                    colour = (proj_col.Red, proj_col.Green, proj_col.Blue)
                proj_wt = ogs.ProjectionLineWeight
                if proj_wt > 0 and proj_wt != OverrideGraphicSettings.InvalidPenNumber:
                    weight = proj_wt
            except Exception:
                pass

            layer_dict[pair_key] = DwgLayerRow(
                dwg_type_id=type_id,
                dwg_name=dwg_name,
                layer_name=layer_name,
                subcategory_id=subcat_int,
                visible=visible,
                colour=colour,
                weight=weight,
            )

    dwg_info_list = sorted(list(dwg_dict.values()), key=lambda d: d['name'].lower())
    layer_rows = list(layer_dict.values())
    return dwg_info_list, layer_rows, instances


class _DwgViewIndex(object):
    """Read-only: which DWG types have an instance in given views (cached per view).

    The window calls dwg_ids_in_views when the target views change; each view is
    collected once per dialog session, so opening the tool on a model with
    hundreds of views does not collect all of them up front.
    """

    def __init__(self, doc, instances):
        self._doc = doc
        self._instances = instances
        self._has_model_instances = any(not i['view_specific'] for i in instances)
        self._cache = {}

    def _for_view(self, view_id):
        if view_id in self._cache:
            return self._cache[view_id]
        visible = set()
        if self._has_model_instances:
            try:
                ids = (FilteredElementCollector(self._doc, make_id(view_id))
                       .OfClass(ImportInstance)
                       .ToElementIds())
                visible = set(id_int(eid) for eid in ids)
            except Exception:
                # A view that cannot be collected cannot display a model DWG either.
                visible = set()
        result = dwg_types_in_view(self._instances, view_id, visible)
        self._cache[view_id] = result
        return result

    def dwg_ids_in_views(self, view_ids):
        result = set()
        for vid in view_ids or []:
            result |= self._for_view(vid)
        return result


# =============================================================================
# REVIT WRITES (APPLY & RESET)
# =============================================================================

def _apply_changes(doc, target_view_ids, changes, output):
    """Apply staged visibility, colour, and weight changes to target views."""
    report_rows = []
    tg = TransactionGroup(doc, 'DWG Layers')
    tg.Start()

    try:
        for vid in target_view_ids:
            view = doc.GetElement(make_id(vid))
            if not view:
                continue

            # Check view template control
            if view.ViewTemplateId and view.ViewTemplateId != ElementId.InvalidElementId:
                template = doc.GetElement(view.ViewTemplateId)
                if _is_template_controlling_vg(template):
                    report_rows.append({
                        'view': view.Name,
                        'dwg': '-',
                        'layer': '-',
                        'change': 'Skipped',
                        'status': 'Controlled by template: {0}'.format(template.Name),
                    })
                    continue

            t = Transaction(doc, 'DWG Layers - {0}'.format(view.Name))
            t.Start()
            view_ok = True

            try:
                for ch in changes:
                    subcat_eid = make_id(int(ch['subcategory_id']))

                    # 1. Visibility change
                    if ch.get('visible_changed'):
                        hidden = not ch['visible']
                        if view.CanCategoryBeHidden(subcat_eid):
                            view.SetCategoryHidden(subcat_eid, hidden)

                    # 2. Graphic overrides change
                    if ch.get('colour_changed') or ch.get('weight_changed'):
                        ogs = view.GetCategoryOverrides(subcat_eid)

                        if ch.get('colour_changed'):
                            c = ch.get('colour')
                            if c is not None:
                                ogs.SetProjectionLineColor(Color(c[0], c[1], c[2]))
                            else:
                                ogs.SetProjectionLineColor(Color.InvalidColorValue)

                        if ch.get('weight_changed'):
                            w = ch.get('weight')
                            if w is not None:
                                ogs.SetProjectionLineWeight(w)
                            else:
                                ogs.SetProjectionLineWeight(OverrideGraphicSettings.InvalidPenNumber)

                        view.SetCategoryOverrides(subcat_eid, ogs)

                commit(t)

            except CommitFailed as cf:
                if getattr(cf, 'status', None) == 4:
                    # Pending: Revit still owns the outcome; no rollback, no further API calls.
                    raise _PendingStop(cf)
                safe_rollback(t)
                view_ok = False
                report_rows.append({
                    'view': view.Name,
                    'dwg': '-',
                    'layer': '-',
                    'change': 'Failed',
                    'status': 'Commit failed: {0}'.format(cf),
                })

            except Exception as ex:
                safe_rollback(t)
                view_ok = False
                report_rows.append({
                    'view': view.Name,
                    'dwg': '-',
                    'layer': '-',
                    'change': 'Failed',
                    'status': 'Error: {0}'.format(ex),
                })

            if view_ok:
                # Read-back verification for this view
                for ch in changes:
                    subcat_eid = make_id(int(ch['subcategory_id']))
                    change_desc = []
                    status = 'OK'

                    if ch.get('visible_changed'):
                        read_hidden = view.GetCategoryHidden(subcat_eid)
                        expected_hidden = not ch['visible']
                        if read_hidden != expected_hidden:
                            status = 'MISMATCH (visibility read-back differs)'
                        change_desc.append('Show' if ch['visible'] else 'Hide')

                    if ch.get('colour_changed'):
                        c_str = format_colour_hex(ch.get('colour')) or 'By layer'
                        change_desc.append('Colour: ' + c_str)

                    if ch.get('weight_changed'):
                        w_str = str(ch.get('weight')) if ch.get('weight') is not None else 'By layer'
                        change_desc.append('Weight: ' + w_str)

                    report_rows.append({
                        'view': view.Name,
                        'dwg': ch.get('dwg_name', ''),
                        'layer': ch.get('layer_name', ''),
                        'change': ', '.join(change_desc),
                        'status': status,
                    })

        assimilate(tg)

    except _PendingStop:
        raise  # leave the group alone after Pending
    except Exception:
        safe_rollback(tg)
        raise

    return report_rows


def _reset_overrides(doc, target_view_ids, reset_layers, output):
    """Reset graphic overrides to By Layer (fresh OverrideGraphicSettings)."""
    report_rows = []
    tg = TransactionGroup(doc, 'Reset DWG Layers')
    tg.Start()

    try:
        for vid in target_view_ids:
            view = doc.GetElement(make_id(vid))
            if not view:
                continue

            if view.ViewTemplateId and view.ViewTemplateId != ElementId.InvalidElementId:
                template = doc.GetElement(view.ViewTemplateId)
                if _is_template_controlling_vg(template):
                    report_rows.append({
                        'view': view.Name,
                        'dwg': '-',
                        'layer': '-',
                        'change': 'Skipped',
                        'status': 'Controlled by template: {0}'.format(template.Name),
                    })
                    continue

            t = Transaction(doc, 'Reset DWG Layers - {0}'.format(view.Name))
            t.Start()
            view_ok = True

            try:
                for row in reset_layers:
                    subcat_eid = make_id(int(row.subcategory_id))
                    # Reset with fresh empty OverrideGraphicSettings
                    view.SetCategoryOverrides(subcat_eid, OverrideGraphicSettings())

                commit(t)

            except CommitFailed as cf:
                if getattr(cf, 'status', None) == 4:
                    # Pending: Revit still owns the outcome; no rollback, no further API calls.
                    raise _PendingStop(cf)
                safe_rollback(t)
                view_ok = False
                report_rows.append({
                    'view': view.Name,
                    'dwg': '-',
                    'layer': '-',
                    'change': 'Failed',
                    'status': 'Commit failed: {0}'.format(cf),
                })

            except Exception as ex:
                safe_rollback(t)
                view_ok = False
                report_rows.append({
                    'view': view.Name,
                    'dwg': '-',
                    'layer': '-',
                    'change': 'Failed',
                    'status': 'Error: {0}'.format(ex),
                })

            if view_ok:
                for row in reset_layers:
                    report_rows.append({
                        'view': view.Name,
                        'dwg': row.dwg_name,
                        'layer': row.layer_name,
                        'change': 'Reset overrides',
                        'status': 'OK',
                    })

        assimilate(tg)

    except _PendingStop:
        raise  # leave the group alone after Pending
    except Exception:
        safe_rollback(tg)
        raise

    return report_rows


# =============================================================================
# MAIN ENTRY POINT & REOPEN LOOP
# =============================================================================

def main():
    uidoc = __revit__.ActiveUIDocument
    if not uidoc:
        return
    doc = uidoc.Document
    output = script.get_output()

    # Reopen loop: dialog opens, user performs action, Revit writes occur in
    # script.py, results are reported, and the dialog reopens with fresh state.
    while True:
        active_view = uidoc.ActiveView
        active_view_id = id_int(active_view.Id) if active_view else None

        dwg_info_list, layer_rows, instances = _collect_dwgs_and_layers(doc, active_view)
        if not dwg_info_list:
            output.print_md('**DWG Layers**: No CAD links or imported DWG instances found in this document.')
            break

        view_info_list = _collect_views(doc, active_view_id)

        # Open modal WPF window
        view_index = _DwgViewIndex(doc, instances)
        window = OA_DwgLayersWindow(dwg_info_list, layer_rows, view_info_list, active_view_id,
                                    dwg_ids_in_views=view_index.dwg_ids_in_views)
        window.ShowDialog()

        action = window.result_action
        if not action:
            # User clicked Close or cancelled
            break

        # Process user action
        target_view_ids = window.result_target_view_ids
        report_rows = []

        try:
            if action == 'apply':
                changes = window.result_changes
                report_rows = _apply_changes(doc, target_view_ids, changes, output)
            elif action == 'reset':
                reset_layers = window.result_reset_layers
                report_rows = _reset_overrides(doc, target_view_ids, reset_layers, output)

        except _PendingStop as ex:
            output.print_md('### Stopped: a DWG Layers commit is Pending (unresolved failures)')
            output.print_md('Resolve the failures in Revit. Nothing more was done; the result is not known yet.')
            break
        except Exception as ex:
            output.print_md('### Error applying DWG layer changes\n`{0}`'.format(ex))
            output.print_md(traceback.format_exc())
            break

        # Print report table
        if report_rows:
            output.print_md('### DWG Layers Result ({0})'.format(action.upper()))
            table_data = []
            for r in report_rows:
                table_data.append([r['view'], r['dwg'], r['layer'], r['change'], r['status']])
            output.print_table(
                table_data=table_data,
                title='DWG Layer Modifications',
                columns=['Target View', 'DWG File', 'Layer', 'Change', 'Status'],
            )


if __name__ == '__main__':
    main()
