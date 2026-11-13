# -*- coding: utf-8 -*-
# Water-Proofing -- waterproofing area of foundation slabs (top + sides)
# Author: Omar Abdelaziz

__title__  = 'Water-Proofing'
__author__ = 'Omar Abdelaziz'
__doc__    = """Version = 1.0.0.0
Date    = 13.11.2026

_____________________________________________________________________
Description:

Calculates the waterproofing area of foundation slabs (Floor elements in
Structural Foundations) and writes it to the instance parameter
"Water-Proofing" (Area). Rule: top face + all side faces, bottom face
excluded -- the same rule as the footing family formula
L*W + 2*(L+W)*T. Footing family instances are never touched.

On the first run the tool creates the "Water-Proofing" project parameter
(shared, Area, Instance, Structural Foundations, grouped under
Structural) through a temporary shared parameter file; your own shared
parameter file setting is restored afterwards.

_____________________________________________________________________
How-To:

1. Optional: select the foundation slabs to update. With nothing
   selected, every foundation slab in the active model is processed.
   Linked models are ignored.
2. Click the button.
3. Read the report: one row per slab with its Area, Waterproofing and
   Check value (Area + Perimeter x Thickness). Rows more than 5% off the
   check value are flagged for a manual look (usually slopes or joins).
   Skipped slabs are listed with the reason.

_____________________________________________________________________
Last Updates:
Versions are x.c.v.b -- x main (very major redesigns only), c a new feature
tested and working in Revit, v a fix confirmed working, b a failed attempt.
Only a Revit-confirmed outcome moves the number.

- [13.11.2026] pending test -- Initial release: geometry-based waterproofing
                               area, first-run parameter creation, workshared
                               ownership checks, report with 5% check value.

_____________________________________________________________________
"""

# =============================================================================
# IMPORTS
# =============================================================================

import os
import tempfile
import traceback

from System import Guid

from Autodesk.Revit.DB import (
    BuiltInCategory,
    BuiltInParameter,
    Category,
    ElementId,
    ExternalDefinitionCreationOptions,
    FilteredElementCollector,
    Floor,
    GeometryInstance,
    InstanceBinding,
    ModelUpdatesStatus,
    CheckoutStatus,
    Options,
    PlanarFace,
    SharedParameterElement,
    Solid,
    ViewDetailLevel,
    WorksharingUtils,
)
from Autodesk.Revit.UI import TaskDialog
from pyrevit import revit
from pyrevit import script as pyscript

import Autodesk.Revit.DB as DB

output = pyscript.get_output()
uidoc  = __revit__.ActiveUIDocument   # noqa: F821
doc    = uidoc.Document
app    = doc.Application

TOOL_VERSION = '1.0.0.0 (pending test)'

# Fixed GUID so every run finds the same parameter. It does not match the
# footing family's own "Water-Proofing" parameter, and does not need to.
WP_NAME = 'Water-Proofing'
WP_GUID = Guid('aad10571-8e67-4296-8c25-b7abc0b7f532')

FT2_TO_M2   = 0.09290304
CHECK_TOL   = 0.05      # flag when |wp - check| / check > 5 %
SAME_TOL    = 1e-6      # ft2 -- value already up to date
MIN_VOLUME  = 1e-9      # ft3 -- ignore degenerate solids
BOTTOM_Z    = -0.99     # PlanarFace.FaceNormal.Z below this = bottom face


# =============================================================================
# HELPERS
# =============================================================================

def _m2(ft2):
    if ft2 is None:
        return '-'
    return '{0:.3f}'.format(ft2 * FT2_TO_M2)


def _sf_category():
    return Category.GetCategory(doc, BuiltInCategory.OST_StructuralFoundation)


def _is_foundation_slab(elem):
    if not isinstance(elem, Floor):
        return False
    cat = elem.Category
    return cat is not None and cat.Id.Equals(_sf_category().Id)


def _type_name(elem):
    etype = doc.GetElement(elem.GetTypeId())
    if etype is None:
        return '-'
    p = etype.get_Parameter(BuiltInParameter.SYMBOL_NAME_PARAM)
    if p is not None and p.AsString():
        return p.AsString()
    try:
        return DB.Element.Name.__get__(etype)
    except Exception:
        return '-'


def collect_slabs():
    """Return (slabs, scope_label, ignored_count).

    Pre-selection wins: only the selected foundation slabs are processed.
    Anything else in the selection (footings, walls, ...) is ignored.
    """
    sel_ids = list(uidoc.Selection.GetElementIds())
    if sel_ids:
        slabs, ignored = [], 0
        for eid in sel_ids:
            elem = doc.GetElement(eid)
            if elem is not None and _is_foundation_slab(elem):
                slabs.append(elem)
            else:
                ignored += 1
        return slabs, 'selection', ignored

    slabs = [e for e in FilteredElementCollector(doc)
             .OfCategory(BuiltInCategory.OST_StructuralFoundation)
             .OfClass(Floor)
             .WhereElementIsNotElementType()]
    return slabs, 'whole model', 0


# -----------------------------------------------------------------------------
# Parameter
# -----------------------------------------------------------------------------

def _is_area(defn):
    try:
        return defn.GetDataType().Equals(DB.SpecTypeId.Area)
    except Exception:
        return False


def _guid_of(defn):
    try:
        pe = doc.GetElement(defn.Id)
    except Exception:
        return None
    if isinstance(pe, SharedParameterElement):
        return pe.GuidValue
    return None


def find_parameter():
    """Look for a usable "Water-Proofing" project parameter.

    Returns (definition, note, error). definition is None when it has to be
    created; error is a message when an existing parameter blocks the run.
    """
    sf_cat = _sf_category()
    ours, compatible, problems = None, None, []

    it = doc.ParameterBindings.ForwardIterator()
    it.Reset()
    while it.MoveNext():
        defn, binding = it.Key, it.Current
        if defn is None or defn.Name != WP_NAME:
            continue
        on_sf = binding is not None and binding.Categories.Contains(sf_cat)
        is_ours = WP_GUID.Equals(_guid_of(defn))

        if not on_sf:
            problems.append('a "{0}" project parameter exists{1} but is not '
                            'bound to Structural Foundations'
                            .format(WP_NAME, ' (this tool\'s GUID)' if is_ours else ''))
            continue
        if not isinstance(binding, InstanceBinding):
            problems.append('the "{0}" project parameter on Structural '
                            'Foundations is a TYPE parameter'.format(WP_NAME))
            continue
        if not _is_area(defn):
            problems.append('the "{0}" project parameter on Structural '
                            'Foundations is not of type Area'.format(WP_NAME))
            continue
        if is_ours:
            ours = defn
        elif compatible is None:
            compatible = defn

    if ours is not None:
        return ours, None, None
    if compatible is not None:
        return (compatible,
                'Using the existing "{0}" project parameter (Area, Instance, '
                'Structural Foundations). It was not created by this tool.'
                .format(WP_NAME),
                None)
    if problems:
        return (None, None,
                'Cannot continue: {0}. Fix or remove it in Manage > Project '
                'Parameters, then run the tool again.'.format('; '.join(problems)))
    return None, None, None


def create_parameter():
    """Create the shared project parameter through a temporary SP file.

    The user's own shared parameter file setting is always restored.
    Returns the InternalDefinition, or raises.
    """
    if not (hasattr(DB, 'SpecTypeId') and hasattr(DB, 'GroupTypeId')):
        raise Exception('This tool needs Revit 2022 or newer '
                        '(SpecTypeId / GroupTypeId).')

    original_sp = app.SharedParametersFilename
    tmp_path = os.path.join(tempfile.gettempdir(),
                            'Bainona_WaterProofing_{0}.txt'.format(Guid.NewGuid()))
    try:
        open(tmp_path, 'w').close()
        app.SharedParametersFilename = tmp_path
        sp_file = app.OpenSharedParameterFile()
        if sp_file is None:
            raise Exception('Revit could not open the temporary shared '
                            'parameter file: {0}'.format(tmp_path))
        group = sp_file.Groups.Create('Bainona')
        opts = ExternalDefinitionCreationOptions(WP_NAME, DB.SpecTypeId.Area)
        opts.GUID = WP_GUID
        opts.Visible = True
        opts.UserModifiable = True
        opts.Description = ('Waterproofing area: top face + side faces, '
                            'bottom excluded. Written by the Bainona '
                            'Water-Proofing tool.')
        ext_def = group.Definitions.Create(opts)

        cats = app.Create.NewCategorySet()
        cats.Insert(_sf_category())
        binding = app.Create.NewInstanceBinding(cats)

        with revit.Transaction('Create Water-Proofing parameter', doc=doc):
            if not doc.ParameterBindings.Insert(ext_def, binding,
                                                DB.GroupTypeId.Structural):
                raise Exception('ParameterBindings.Insert returned False.')
            # Waterproofing is per-slab geometry, so slabs inside groups
            # must be able to hold their own value.
            spe = SharedParameterElement.Lookup(doc, WP_GUID)
            if spe is not None:
                try:
                    spe.GetDefinition().SetAllowVaryBetweenGroups(doc, True)
                except Exception as ex:
                    output.print_md('[WARN] Could not set "Values can vary by '
                                    'group instance": {0}'.format(ex))
    finally:
        try:
            app.SharedParametersFilename = original_sp or ''
        except Exception:
            output.print_md('[WARN] Could not restore your shared parameter '
                            'file setting to `{0}`:\n```\n{1}\n```'
                            .format(original_sp, traceback.format_exc()))
        try:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
        except Exception:
            output.print_md('[WARN] Temporary file left behind: `{0}`'
                            .format(tmp_path))

    # The pyRevit Transaction only logs a failed commit, so read back.
    spe = SharedParameterElement.Lookup(doc, WP_GUID)
    if spe is None:
        raise Exception('The "{0}" parameter was not created (the '
                        'transaction did not commit).'.format(WP_NAME))
    return spe.GetDefinition()


# -----------------------------------------------------------------------------
# Geometry
# -----------------------------------------------------------------------------

def _solids(geom):
    found = []
    if geom is None:
        return found
    for obj in geom:
        if isinstance(obj, Solid):
            if obj.Volume > MIN_VOLUME:
                found.append(obj)
        elif isinstance(obj, GeometryInstance):
            found.extend(_solids(obj.GetInstanceGeometry()))
    return found


def waterproofing_area(elem):
    """Top + side faces, bottom excluded, in ft2. None if no valid solid."""
    opts = Options()
    opts.DetailLevel = ViewDetailLevel.Fine
    opts.ComputeReferences = False
    solids = _solids(elem.get_Geometry(opts))
    if not solids:
        return None
    total = 0.0
    for solid in solids:
        for face in solid.Faces:
            if isinstance(face, PlanarFace) and face.FaceNormal.Z < BOTTOM_Z:
                continue
            total += face.Area
    return total


def _double(elem, bip):
    if elem is None:
        return None
    p = elem.get_Parameter(bip)
    if p is None or not p.HasValue:
        return None
    v = p.AsDouble()
    return v if v > 0 else None


def check_value(elem):
    """Area + Perimeter * Thickness from built-in params, in ft2."""
    area  = _double(elem, BuiltInParameter.HOST_AREA_COMPUTED)
    perim = _double(elem, BuiltInParameter.HOST_PERIMETER_COMPUTED)
    thick = (_double(elem, BuiltInParameter.FLOOR_ATTR_THICKNESS_PARAM)
             or _double(elem, BuiltInParameter.STRUCTURAL_FOUNDATION_THICKNESS))
    if thick is None:
        etype = doc.GetElement(elem.GetTypeId())
        thick = _double(etype, BuiltInParameter.FLOOR_ATTR_DEFAULT_THICKNESS_PARAM)
        if thick is None and etype is not None:
            try:
                thick = etype.GetCompoundStructure().GetWidth()
            except Exception:
                thick = None
    if area is None or perim is None or thick is None:
        return area, None
    return area, area + perim * thick


# -----------------------------------------------------------------------------
# Editability
# -----------------------------------------------------------------------------

def blocked_reason(elem, param, defn):
    """Return a skip reason, or None when the element can be written."""
    if doc.IsWorkshared:
        eid = elem.Id
        if WorksharingUtils.GetCheckoutStatus(doc, eid) == CheckoutStatus.OwnedByOtherUser:
            owner = ''
            try:
                owner = WorksharingUtils.GetWorksharingTooltipInfo(doc, eid).Owner
            except Exception:
                pass
            return 'Owned by {0}'.format(owner or 'another user')
        upd = WorksharingUtils.GetModelUpdatesStatus(doc, eid)
        if upd == ModelUpdatesStatus.UpdatedInCentral:
            return 'Changed in central -- Reload Latest first'
        if upd == ModelUpdatesStatus.DeletedInCentral:
            return 'Deleted in central'
        ws = doc.GetWorksetTable().GetWorkset(elem.WorksetId)
        if ws is not None and ws.Owner and ws.Owner != app.Username:
            return 'Workset "{0}" owned by {1}'.format(ws.Name, ws.Owner)

    if param is None:
        return 'Parameter not found on element'
    if param.IsReadOnly:
        return 'Parameter is read-only'

    if not elem.GroupId.Equals(ElementId.InvalidElementId):
        varies = True
        try:
            varies = defn.VariesAcrossGroups
        except Exception:
            pass
        if not varies:
            return 'In a group; parameter does not vary by group instance'
    return None


# =============================================================================
# MAIN
# =============================================================================

def main():
    output.print_md('**Water-Proofing** {0}  \n`{1}`'.format(
        TOOL_VERSION, os.path.abspath(__file__)))

    # [1] Validate
    if doc.IsFamilyDocument:
        TaskDialog.Show(__title__, 'Open a project document first.')
        return
    if not (hasattr(DB, 'SpecTypeId') and hasattr(DB, 'GroupTypeId')):
        TaskDialog.Show(__title__, 'This tool needs Revit 2022 or newer.')
        return

    slabs, scope, ignored = collect_slabs()
    if ignored:
        output.print_md('{0} selected element(s) are not foundation slabs '
                        '(Floor in Structural Foundations) and were ignored.'
                        .format(ignored))
    if not slabs:
        msg = ('No foundation slabs in the selection.' if scope == 'selection'
               else 'No foundation slabs in this model.')
        output.print_md('**{0}**'.format(msg))
        TaskDialog.Show(__title__, msg)
        return
    output.print_md('Scope: **{0}** -- {1} foundation slab(s).'
                    .format(scope, len(slabs)))

    # [2] Parameter
    defn, note, error = find_parameter()
    if error:
        output.print_md('**[STOP]** {0}'.format(error))
        TaskDialog.Show(__title__, error)
        return
    if note:
        output.print_md(note)
    if defn is None:
        try:
            defn = create_parameter()
        except Exception as ex:
            output.print_md('**[ERROR]** Creating the parameter failed:\n'
                            '```\n{0}\n```'.format(traceback.format_exc()))
            TaskDialog.Show(__title__, 'Creating the parameter failed:\n{0}'
                            .format(ex))
            return
        output.print_md(
            '**Created** the "{0}" project parameter (Area, Instance, '
            'Structural Foundations, group Structural).\n\n'
            '> **Note:** footing family instances are in the same category, '
            'so they may now show **two** "{0}" entries in Properties and '
            'schedules: the family\'s own formula parameter and this empty '
            'project one. Schedule the family one for footings.'
            .format(WP_NAME))

    # [3] Compute + decide
    rows = []      # dicts, in collector order
    to_write = []  # (row, param, value)
    for elem in slabs:
        area, check = check_value(elem)
        row = {'elem': elem, 'type': _type_name(elem), 'area': area,
               'wp': None, 'check': check, 'status': '', 'flag': ''}
        rows.append(row)

        try:
            wp = waterproofing_area(elem)
        except Exception as ex:
            row['status'] = 'Skipped: geometry error ({0})'.format(ex)
            continue
        if wp is None:
            row['status'] = 'Skipped: no valid solid'
            continue
        row['wp'] = wp

        if check:
            diff = (wp - check) / check
            if abs(diff) > CHECK_TOL:
                row['flag'] = 'CHECK {0:+.1f}% vs check value'.format(diff * 100)
        else:
            row['flag'] = 'no check value'

        param = elem.get_Parameter(defn)
        reason = blocked_reason(elem, param, defn)
        if reason:
            row['status'] = 'Skipped: {0}'.format(reason)
            continue
        if param.HasValue and abs(param.AsDouble() - wp) < SAME_TOL:
            row['status'] = 'Unchanged'
            continue
        to_write.append((row, param, wp))

    # [4] Write -- one transaction, only when something changed
    if to_write:
        try:
            with revit.Transaction('Update Water-Proofing', doc=doc):
                for row, param, value in to_write:
                    try:
                        ok = param.Set(value)   # internal units (ft2)
                    except Exception as ex:
                        row['status'] = 'Skipped: Set failed ({0})'.format(ex)
                        continue
                    row['status'] = 'Updated' if ok else 'Skipped: Set returned False'
        except Exception:
            output.print_md('**[ERROR]** Transaction failed:\n```\n{0}\n```'
                            .format(traceback.format_exc()))
        # The pyRevit Transaction only logs a failed commit, so read back.
        for row, param, value in to_write:
            if row['status'] != 'Updated':
                continue
            p = row['elem'].get_Parameter(defn)
            if p is None or abs(p.AsDouble() - value) > SAME_TOL:
                row['status'] = 'Skipped: not saved (transaction did not commit)'
    else:
        output.print_md('Nothing to update -- no transaction opened.')

    # [5] Report
    table = []
    for row in rows:
        status = row['status']
        if row['flag'] and not status.startswith('Skipped'):
            status = '{0} | {1}'.format(status, row['flag'])
        table.append([output.linkify(row['elem'].Id), row['type'],
                      _m2(row['area']), _m2(row['wp']), _m2(row['check']),
                      status])
    output.print_table(
        table_data=table,
        title='Water-Proofing -- foundation slabs',
        columns=['Element ID', 'Type name', 'Area (m2)',
                 'Waterproofing (m2)', 'Check value (m2)', 'Status'])

    updated   = [r for r in rows if r['status'] == 'Updated']
    unchanged = [r for r in rows if r['status'] == 'Unchanged']
    skipped   = [r for r in rows if r['status'].startswith('Skipped')]
    flagged   = [r for r in rows if r['flag'].startswith('CHECK')]
    total_wp  = sum(r['wp'] for r in updated + unchanged)

    output.print_md(
        '**Updated:** {0}  \n**Unchanged:** {1}  \n**Skipped:** {2}  \n'
        '**Flagged (>5% off check value):** {3}  \n'
        '**Total waterproofing (updated + unchanged):** {4} m2'
        .format(len(updated), len(unchanged), len(skipped), len(flagged),
                _m2(total_wp)))
    if flagged:
        output.print_md('Flagged slabs are usually sloped or joined to other '
                        'elements -- worth a manual look, not an error.')


if __name__ == '__main__':
    from bainona.errors import run_tool
    run_tool(main, __title__)
