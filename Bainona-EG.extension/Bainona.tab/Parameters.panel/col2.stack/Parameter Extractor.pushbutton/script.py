# -*- coding: utf-8 -*-
# Parameter Extractor — Bainona-EG
# Extract element properties into ordinary Revit parameters for schedules and tags.
# Author: Omar Abdelaziz

__title__ = 'Parameter Extractor'
__author__ = 'Omar Abdelaziz'
__doc__ = """Version = 1.0.0.0
Date    = 21.11.2026

Extract element properties (coordinates, bounding box, ids, orientation) into ordinary Revit parameters for schedules and tags.

How-To:
1. Select scope (Whole model, Active view, or Current selection).
2. Tick target categories in the category list.
3. Browse extractable properties and add mappings to target parameters.
4. Review the live 20-element preview table.
5. Click Extract to write values across the model in safe verified batches.
6. Save mapping profiles for repeated office workflows.

Last Updates:
- [23.11.2026] pending test -- Keep extraction scope, category ticks and valid mappings when reopening after Extract.
- [21.11.2026] pending test -- Initial release: coordinates, bounding box, ids and orientation
"""

import math
import os
import traceback

import clr
clr.AddReference('RevitAPI')
clr.AddReference('RevitAPIUI')
clr.AddReference('PresentationFramework')
clr.AddReference('PresentationCore')

from Autodesk.Revit import DB
from Autodesk.Revit.UI import TaskDialog
from System import Enum, Guid
from pyrevit import script as pyscript

from bainona.errors import run_tool
from bainona.ids import id_int, make_id
from bainona.data_link_collect import scope_element_ids
from bainona.links import project_location_transform
from bainona.transactions import commit, assimilate, safe_rollback, CommitFailed
from bainona import param_extractor_logic as logic

from pe_window import ParameterExtractorWindow

output = pyscript.get_output()
uidoc = __revit__.ActiveUIDocument  # noqa: F821
doc = uidoc.Document


# =============================================================================
# REVT COORDINATE HELPERS & VALUE EXTRACTION
# =============================================================================

def get_project_base_point_position(document):
    """Return Project Base Point location in internal coordinates as an XYZ.

    Why this choice:
    - BasePoint.Position (or get_BoundingBox(None).Min) gives the exact internal
      XYZ location of the Project Base Point element.
    - BASEPOINT_EASTWEST_PARAM, BASEPOINT_NORTHSOUTH_PARAM, and BASEPOINT_ELEVATION_PARAM
      express coordinates in Shared Coordinates (relative to the Survey Point), NOT
      internal coordinates.
    - Project Coordinates represent offsets along Project North and East axes (which are
      parallel to Revit's internal X and Y axes).
    - Differencing against pbp_pos gives true Project Base Point relative coordinates.
    """
    # Revit 2021+ static method
    if hasattr(DB.BasePoint, 'GetProjectBasePoint'):
        try:
            pbp = DB.BasePoint.GetProjectBasePoint(document)
            if pbp is not None:
                if hasattr(pbp, 'Position'):
                    return pbp.Position
                bbox = pbp.get_BoundingBox(None)
                if bbox is not None:
                    return bbox.Min
        except Exception:
            pass

    # Fallback collector
    for bp in DB.FilteredElementCollector(document).OfClass(DB.BasePoint):
        if not bp.IsShared:
            if hasattr(bp, 'Position'):
                return bp.Position
            bbox = bp.get_BoundingBox(None)
            if bbox is not None:
                return bbox.Min

    return DB.XYZ.Zero


def transform_point(pt, coord_system, pbp_pos, t_shared):
    """Transform point from internal coordinates to chosen coordinate system."""
    if pt is None:
        return None
    if coord_system == 'project':
        return DB.XYZ(pt.X - pbp_pos.X, pt.Y - pbp_pos.Y, pt.Z - pbp_pos.Z)
    elif coord_system == 'shared':
        return t_shared.OfPoint(pt)
    return pt  # 'internal'


def extract_property_value(element, prop_id, coord_system, pbp_pos, t_shared):
    """Extract raw property value from element."""
    # 1. Location points
    if prop_id.startswith('location_point_'):
        loc = element.Location
        if isinstance(loc, DB.LocationPoint):
            pt = transform_point(loc.Point, coord_system, pbp_pos, t_shared)
            if prop_id == 'location_point_x':
                return pt.X
            if prop_id == 'location_point_y':
                return pt.Y
            if prop_id == 'location_point_z':
                return pt.Z
        return None

    # 2. Curve
    if prop_id.startswith('curve_'):
        loc = element.Location
        if isinstance(loc, DB.LocationCurve):
            curve = loc.Curve
            if prop_id == 'curve_length':
                return curve.Length
            start_pt = transform_point(curve.GetEndPoint(0), coord_system, pbp_pos, t_shared)
            end_pt = transform_point(curve.GetEndPoint(1), coord_system, pbp_pos, t_shared)
            if prop_id == 'curve_start_x':
                return start_pt.X
            if prop_id == 'curve_start_y':
                return start_pt.Y
            if prop_id == 'curve_start_z':
                return start_pt.Z
            if prop_id == 'curve_end_x':
                return end_pt.X
            if prop_id == 'curve_end_y':
                return end_pt.Y
            if prop_id == 'curve_end_z':
                return end_pt.Z
        return None

    # 3. Bounding box
    if prop_id.startswith('bounding_box_'):
        bbox = element.get_BoundingBox(None)
        if bbox is None:
            return None
        min_raw = bbox.Min
        max_raw = bbox.Max
        if prop_id == 'bounding_box_width':
            return abs(max_raw.X - min_raw.X)
        if prop_id == 'bounding_box_depth':
            return abs(max_raw.Y - min_raw.Y)
        if prop_id == 'bounding_box_height':
            return abs(max_raw.Z - min_raw.Z)

        min_pt = transform_point(min_raw, coord_system, pbp_pos, t_shared)
        max_pt = transform_point(max_raw, coord_system, pbp_pos, t_shared)
        if prop_id == 'bounding_box_min_x':
            return min_pt.X
        if prop_id == 'bounding_box_min_y':
            return min_pt.Y
        if prop_id == 'bounding_box_min_z':
            return min_pt.Z
        if prop_id == 'bounding_box_max_x':
            return max_pt.X
        if prop_id == 'bounding_box_max_y':
            return max_pt.Y
        if prop_id == 'bounding_box_max_z':
            return max_pt.Z
        return None

    # 4. Identity
    if prop_id == 'element_id':
        return id_int(element.Id)
    if prop_id == 'unique_id':
        return element.UniqueId

    # 5. Orientation
    if prop_id in ('facing_flipped', 'hand_flipped', 'mirrored', 'rotation_angle'):
        if isinstance(element, DB.FamilyInstance):
            if prop_id == 'facing_flipped':
                return bool(element.FacingFlipped)
            if prop_id == 'hand_flipped':
                return bool(element.HandFlipped)
            if prop_id == 'mirrored':
                return bool(element.Mirrored)
            if prop_id == 'rotation_angle':
                try:
                    facing = element.FacingOrientation
                    angle_rad = math.atan2(facing.Y, facing.X)
                    return (math.degrees(angle_rad)) % 360.0
                except Exception:
                    loc = element.Location
                    if hasattr(loc, 'Rotation'):
                        return (math.degrees(loc.Rotation)) % 360.0
                    return 0.0
        elif prop_id == 'rotation_angle':
            loc = element.Location
            if hasattr(loc, 'Rotation'):
                return (math.degrees(loc.Rotation)) % 360.0
        return None

    # 6. Relationships
    if prop_id == 'level_name':
        lvl_id = element.LevelId
        if lvl_id and id_int(lvl_id) not in (None, -1):
            lvl = element.Document.GetElement(lvl_id)
            if lvl:
                return lvl.Name
        # Fallback parameters
        p = element.get_Parameter(DB.BuiltInParameter.SCHEDULE_LEVEL_PARAM)
        if p and p.HasValue:
            return p.AsString()
        p = element.get_Parameter(DB.BuiltInParameter.INSTANCE_REFERENCE_LEVEL_PARAM)
        if p and p.HasValue:
            lvl = element.Document.GetElement(p.AsElementId())
            if lvl:
                return lvl.Name
        return u''

    if prop_id == 'host_id':
        if isinstance(element, DB.FamilyInstance) and element.Host:
            return id_int(element.Host.Id)
        return None

    return None


def resolve_parameter(element, target_key):
    """HARD RULE: Resolve parameter by key without LookupParameter(name)."""
    key = target_key.split('|')[0]
    kind, ident = key.split(':', 1)
    if kind == 'builtin':
        bip = Enum.ToObject(DB.BuiltInParameter, int(ident))
        return element.get_Parameter(bip)
    elif kind == 'guid':
        guid = Guid(ident)
        return element.get_Parameter(guid)
    elif kind == 'parameter':
        pe = element.Document.GetElement(make_id(ident))
        if isinstance(pe, DB.ParameterElement):
            return element.get_Parameter(pe.GetDefinition())
    return None


# =============================================================================
# PREVIEW SAMPLER
# =============================================================================

def make_preview_sampler(document, pbp_pos, t_shared):
    def preview_sampler(scope, selected_cat_ids, mappings, max_elements=20):
        rows = []
        elem_ids = scope_element_ids(document, uidoc, scope)
        sampled = 0

        for eid in elem_ids:
            if sampled >= max_elements:
                break
            elem = document.GetElement(eid)
            if elem is None or elem.Category is None:
                continue
            cat_id_str = str(id_int(elem.Category.Id))
            if cat_id_str not in selected_cat_ids:
                continue

            sampled += 1
            cat_name = elem.Category.Name
            elem_name = elem.Name

            for m in mappings:
                prop_def = logic.get_property(m['property_id'])
                if not prop_def:
                    continue

                param = resolve_parameter(elem, m['target'])
                param_name = param.Definition.Name if (param and param.Definition) else m['target']
                storage = str(param.StorageType) if param else 'String'

                raw_val = extract_property_value(elem, m['property_id'], m['coordinate_system'], pbp_pos, t_shared)
                if raw_val is None:
                    val_display = u'<N/A>'
                else:
                    formatted = logic.format_extracted_value(
                        raw_val, prop_def, storage, unit=m.get('unit', 'mm'), decimals=m.get('decimals', 2))
                    val_display = unicode(formatted)

                rows.append({
                    'element_id': id_int(elem.Id),
                    'category': cat_name,
                    'element_name': elem_name,
                    'property_label': prop_def['label'],
                    'target_name': param_name,
                    'value': val_display,
                })
        return rows
    return preview_sampler


# =============================================================================
# EXTRACTION EXECUTION
# =============================================================================

def execute_extraction(document, payload, pbp_pos, t_shared):
    """Execute parameter writes in 100-element transactions inside one TransactionGroup."""
    scope = payload['scope']
    selected_cats = set(payload['category_ids'])
    mappings = payload['mappings']

    output.print_md('### Parameter Extractor Run')
    output.print_md('**Scope:** `{0}` | **Categories:** {1} | **Mappings:** {2}'.format(
        scope, len(selected_cats), len(mappings)))

    all_ids = scope_element_ids(document, uidoc, scope)
    target_elements = []
    for eid in all_ids:
        elem = document.GetElement(eid)
        if elem is not None and elem.Category is not None:
            if str(id_int(elem.Category.Id)) in selected_cats:
                target_elements.append((elem.UniqueId, id_int(elem.Id)))

    if not target_elements:
        output.print_md('**[SKIP] No elements found in scope matching selected categories.**')
        return 'No elements found in selected categories.'

    output.print_md('Processing **{0}** elements in scope...'.format(len(target_elements)))

    # Track metrics
    written_count = 0
    unchanged_count = 0
    skipped_owned = 0
    skipped_readonly = 0
    skipped_na = 0
    warnings_list = []

    tg = DB.TransactionGroup(document, 'Parameter Extractor')
    tg.Start()
    t = None

    batch_size = 100
    pending_stopped = False

    try:
        for i in range(0, len(target_elements), batch_size):
            chunk = target_elements[i:i + batch_size]
            t = DB.Transaction(document, 'Parameter Extractor batch {0}-{1}'.format(
                i + 1, min(i + batch_size, len(target_elements))))
            t.Start()
            staged_writes = 0

            for uid, _eid in chunk:
                # Re-resolve element by UniqueId
                elem = document.GetElement(uid)
                if elem is None:
                    continue

                # Check worksharing checkout status
                if document.IsWorkshared:
                    try:
                        status = DB.WorksharingUtils.GetCheckoutStatus(document, elem.Id)
                        if status == DB.CheckoutStatus.OwnedByOtherUser:
                            skipped_owned += 1
                            continue
                    except Exception:
                        pass

                for m in mappings:
                    param = resolve_parameter(elem, m['target'])
                    if param is None:
                        continue
                    if param.IsReadOnly:
                        skipped_readonly += 1
                        continue

                    prop_def = logic.get_property(m['property_id'])
                    if not prop_def:
                        continue

                    raw_val = extract_property_value(elem, m['property_id'], m['coordinate_system'], pbp_pos, t_shared)
                    if raw_val is None:
                        skipped_na += 1
                        continue

                    storage = str(param.StorageType)
                    val_to_write = logic.format_extracted_value(
                        raw_val, prop_def, storage, unit=m.get('unit', 'mm'), decimals=m.get('decimals', 2))

                    if storage == 'Double':
                        val_float = float(val_to_write)
                        current_val = param.AsDouble() if param.HasValue else None
                        if current_val is not None and abs(current_val - val_float) < 1e-6:
                            unchanged_count += 1
                            continue
                        param.Set(val_float)
                        readback = param.AsDouble()
                        if abs(readback - val_float) > 1e-5:
                            warnings_list.append(u'Elem {0}: Double readback mismatch'.format(id_int(elem.Id)))
                            continue
                        staged_writes += 1

                    elif storage == 'String':
                        val_str = unicode(val_to_write)
                        current_str = param.AsString() if param.HasValue else u''
                        if current_str == val_str:
                            unchanged_count += 1
                            continue
                        param.Set(val_str)
                        readback = param.AsString() or u''
                        if readback != val_str:
                            warnings_list.append(u'Elem {0}: String readback mismatch'.format(id_int(elem.Id)))
                            continue
                        staged_writes += 1

                    elif storage == 'Integer':
                        val_int = int(val_to_write)
                        current_int = param.AsInteger() if param.HasValue else None
                        if current_int is not None and current_int == val_int:
                            unchanged_count += 1
                            continue
                        param.Set(val_int)
                        readback = param.AsInteger()
                        if readback != val_int:
                            warnings_list.append(u'Elem {0}: Integer readback mismatch'.format(id_int(elem.Id)))
                            continue
                        staged_writes += 1

            try:
                commit(t)  # raises CommitFailed unless Committed
                written_count += staged_writes
            except CommitFailed as cf:
                if cf.status == DB.TransactionStatus.Pending:
                    # Pending: Revit still owns the outcome. Touch nothing more
                    # (no rollback, no assimilate) and stop the whole run.
                    pending_stopped = True
                    output.print_md('**[STOP] A batch commit is Pending (unresolved failures). '
                                    'Nothing more was written; resolve the failures in Revit.**')
                    break
                safe_rollback(t)
                output.print_md('**[ERROR] Batch commit failed: {0}**'.format(cf))
                break

        if not pending_stopped:
            assimilate(tg)

    except Exception as ex:
        if not pending_stopped:
            safe_rollback(t)
            safe_rollback(tg)
        output.print_md('**[ERROR] Parameter Extractor aborted: {0}**'.format(traceback.format_exc()))
        return 'Extraction failed: ' + str(ex)

    summary_msg = 'Extracted {0} values ({1} unchanged, {2} skipped)'.format(
        written_count, unchanged_count, skipped_owned + skipped_readonly + skipped_na)

    # Print report table
    output.print_table(
        table_data=[
            ['Target elements in scope', str(len(target_elements))],
            ['Values written', str(written_count)],
            ['Values unchanged (skipped)', str(unchanged_count)],
            ['Skipped (owned by others)', str(skipped_owned)],
            ['Skipped (read-only parameter)', str(skipped_readonly)],
            ['Skipped (property not applicable)', str(skipped_na)],
            ['Pending stopped', str(pending_stopped)],
        ],
        title='Extraction Summary',
        columns=['Metric', 'Count']
    )

    if warnings_list:
        output.print_md('**Warnings ({0}):**'.format(len(warnings_list)))
        for w in warnings_list[:10]:
            output.print_md('- ' + w)

    return summary_msg


# =============================================================================
# MAIN ENTRY POINT
# =============================================================================

def main():
    output.print_md(
        'Parameter Extractor | Version = 1.0.0.0 | `{0}`'.format(os.path.abspath(__file__)))

    # [1] Fail fast validation
    if doc.IsFamilyDocument:
        TaskDialog.Show('Parameter Extractor', 'Open a project document first.')
        return

    # Base point & Shared transform
    pbp_pos = get_project_base_point_position(doc)
    t_shared = project_location_transform(doc.ActiveProjectLocation)
    preview_sampler = make_preview_sampler(doc, pbp_pos, t_shared)

    # Fast path: Ctrl+click on the ribbon button runs the last profile without window
    is_ctrl_click = False
    try:
        from System.Windows.Input import Keyboard, ModifierKeys
        is_ctrl_click = bool(Keyboard.Modifiers & ModifierKeys.Control)
    except Exception:
        pass

    if is_ctrl_click:
        profiles = logic.list_profiles()
        if profiles:
            # "Last profile" = the most recently saved one, not the first by name.
            last_name, last_path = max(profiles, key=lambda item: os.path.getmtime(item[1]))
            output.print_md('**Ctrl+Click detected:** Running profile `{0}` without UI...'.format(last_name))
            try:
                prof_data, _ = logic.load_profile(last_path)
                execute_extraction(doc, prof_data, pbp_pos, t_shared)
                return
            except Exception as ex:
                output.print_md('**[ERROR] Failed to run last profile:** {0}'.format(ex))

    # [2] Reopen loop
    last_summary = None
    current_scope = 'model'
    initial_state = None

    while True:
        try:
            window = ParameterExtractorWindow(
                doc, uidoc,
                initial_scope=current_scope,
                last_summary=last_summary,
                preview_sampler=preview_sampler,
                initial_state=initial_state,
            )
            window.ShowDialog()
        except Exception as ex:
            output.print_md('**[ERROR] UI failed to load:**')
            output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
            TaskDialog.Show('Parameter Extractor', 'UI error:\n' + str(ex))
            return

        action = window.result_action
        payload = window.result_payload

        if action != 'extract' or not payload:
            break

        initial_state = payload
        current_scope = payload.get('scope', current_scope)
        last_summary = execute_extraction(doc, payload, pbp_pos, t_shared)


if __name__ == '__main__':
    run_tool(main, __title__)
