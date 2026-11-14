# -*- coding: utf-8 -*-
# Shared utilities for Bainona-EG tools.
# Author: Omar Abdelaziz
# Last updated: 22.04.2026

import clr
clr.AddReference('System.Windows.Forms')
from System.Windows.Forms import OpenFileDialog, DialogResult

from bainona.ids import id_int
from pyrevit import forms

from Autodesk.Revit.DB import (
    BuiltInCategory,
    BuiltInParameter,
    CheckoutStatus,
    Element,
    Family,
    FilteredElementCollector,
    FilteredWorksetCollector,
    RevitLinkInstance,
    RevitLinkType,
    SaveOptions,
    SynchronizeWithCentralOptions,
    TransactWithCentralOptions,
    View,
    ViewType,
    WorksetKind,
    WorksharingUtils,
)


# =============================================================================
# LINK UTILITIES
# =============================================================================
# These helpers work around IronPython's failure to auto-cast doc.GetElement()
# results to RevitLinkType. We build a name map upfront using a direct
# FilteredElementCollector on RevitLinkType, bypassing the cast entirely.
#
# Pass the caller's `output` object so logging goes to the same pyRevit panel.


def get_link_type_name_map(doc, output):
    """
    Returns a dict { ElementId int id --> type name string }
    for every RevitLinkType in the document.

    Falls back through three parameter reads before giving up on a type.
    Logs a warning for any type whose name cannot be resolved.
    """
    name_map = {}

    try:
        link_types = (
            FilteredElementCollector(doc)
            .OfClass(RevitLinkType)
            .ToElements()
        )
    except Exception as ex:
        output.print_md(
            '[ERROR] get_link_type_name_map -- collector failed: {0}'.format(str(ex))
        )
        return name_map

    for lt in link_types:
        key  = id_int(lt.Id)
        name = None

        # Try 1: .Name property directly on RevitLinkType
        try:
            name = lt.Name
        except Exception:
            pass

        # Try 2: ALL_MODEL_TYPE_NAME built-in parameter
        if not name:
            try:
                param = lt.get_Parameter(BuiltInParameter.ALL_MODEL_TYPE_NAME)
                if param and param.HasValue:
                    name = param.AsString()
            except Exception:
                pass

        # Try 3: SYMBOL_NAME_PARAM
        if not name:
            try:
                param = lt.get_Parameter(BuiltInParameter.SYMBOL_NAME_PARAM)
                if param and param.HasValue:
                    name = param.AsString()
            except Exception:
                pass

        if name:
            name_map[key] = name
        else:
            output.print_md(
                '&nbsp;&nbsp;&nbsp;[WARN] Could not resolve name for link type id {0}'.format(key)
            )

    return name_map


def get_link_type_name(name_map, link_instance, output):
    """
    Returns the type name string for a RevitLinkInstance using a pre-built map.
    Returns None if the lookup fails.
    """
    try:
        type_id = link_instance.GetTypeId()
        return name_map.get(id_int(type_id), None)
    except Exception as ex:
        output.print_md(
            '&nbsp;&nbsp;&nbsp;[ERROR] get_link_type_name: {0}'.format(str(ex))
        )
        return None


def get_link_instances_by_name(doc, name_map, target_name, output):
    """
    Returns all RevitLinkInstances whose type name matches target_name.
    Comparison is case-insensitive and ignores the .rvt extension.
    """
    clean_target = target_name.replace('.rvt', '').lower()

    try:
        all_instances = (
            FilteredElementCollector(doc)
            .OfClass(RevitLinkInstance)
            .ToElements()
        )
    except Exception as ex:
        output.print_md(
            '[ERROR] get_link_instances_by_name -- collector failed: {0}'.format(str(ex))
        )
        return []

    result = []
    for inst in all_instances:
        name = get_link_type_name(name_map, inst, output)
        if name is None:
            continue
        if name.replace('.rvt', '').lower() == clean_target:
            result.append(inst)
    return result


# =============================================================================
# FILE UTILITIES
# =============================================================================

def pick_files(title, file_filter):
    """
    Opens a standard Windows multi-select file picker.
    Returns a list of selected file paths, or an empty list if cancelled.

    Example:
        paths = pick_files('Select Families', 'Revit Family Files (*.rfa)|*.rfa')
    """
    dlg             = OpenFileDialog()
    dlg.Title       = title
    dlg.Filter      = file_filter
    dlg.Multiselect = True
    if dlg.ShowDialog() == DialogResult.OK:
        return list(dlg.FileNames)
    return []


# =============================================================================
# WORKSHARED DOCUMENT UTILITIES
# =============================================================================
# Helpers for tools that batch-open, modify, and save/sync RVT files.
#
# Save method detection is done AFTER opening because BasicFileInfo is
# unreliable -- a copied file still has the old CentralPath baked in.
#
# Rules:
#   doc.IsWorkshared == False             -->  plain Save
#   doc.IsWorkshared == True
#     doc.IsDetached == True              -->  plain Save (central link broken)
#     doc.IsDetached == False             -->  Sync to Central

def get_save_method(doc):
    """
    Returns 'sync' or 'save' based on the state of an already-open document.
    """
    if not doc.IsWorkshared:
        return 'save'
    if hasattr(doc, 'IsDetached') and doc.IsDetached:
        return 'save'
    return 'sync'


def do_save(doc):
    """
    Plain local save. Use when get_save_method() returns 'save'.
    """
    opts         = SaveOptions()
    opts.Compact = False
    doc.Save(opts)


def do_sync(doc, output, comment='Reload families -- Bainona-EG'):
    """
    Syncs the local copy back to central. Use when get_save_method() returns 'sync'.
    RelinquishOwnership is intentionally skipped -- SynchronizeWithCentral
    handles relinquishing internally and calling it explicitly throws a
    managed exception when no elements are explicitly borrowed.

    comment -- the text recorded in the central's sync history. The default is
    Family Reloader's; other tools pass their own name.
    """
    output.print_md('&nbsp;&nbsp;&nbsp;[sync-1] Building sync options...')
    transact_opts     = TransactWithCentralOptions()
    sync_opts         = SynchronizeWithCentralOptions()
    sync_opts.Comment = comment
    sync_opts.Compact = False

    output.print_md('&nbsp;&nbsp;&nbsp;[sync-2] Calling SynchronizeWithCentral...')
    doc.SynchronizeWithCentral(transact_opts, sync_opts)
    output.print_md('&nbsp;&nbsp;&nbsp;[sync-3] Sync complete.')


def is_family_in_doc(doc, family_name):
    """Returns True if a Family with the given name already exists in the document."""
    try:
        for f in FilteredElementCollector(doc).OfClass(Family).ToElements():
            if f.Name.lower() == family_name.lower():
                return True
    except Exception:
        pass
    return False


def get_family_owner(doc, family_name, output):
    """
    Returns the owner username if the named family is checked out by another user.
    Returns None if the family is free, not yet loaded, or the check fails.
    Only meaningful on workshared documents.
    """
    try:
        collector = FilteredElementCollector(doc).OfClass(Family).ToElements()
        match = None
        for f in collector:
            if f.Name.lower() == family_name.lower():
                match = f
                break

        if match is None:
            return None  # not in project yet -- no lock possible

        status = WorksharingUtils.GetCheckoutStatus(doc, match.Id)
        if status == CheckoutStatus.OwnedByOtherUser:
            info = WorksharingUtils.GetWorksharingTooltipInfo(doc, match.Id)
            return info.Owner if info.Owner else 'another user'
        return None

    except Exception as ex:
        output.print_md(
            '&nbsp;&nbsp;&nbsp;[WARN] Ownership check failed for {0}: {1}'.format(family_name, str(ex))
        )
        return None  # if check fails, let the transaction attempt it


# =============================================================================
# VIEW UTILITIES
# =============================================================================
# Generic collectors for tools that work with views, templates, scope boxes,
# and worksets. All warn-logging goes through the caller's output object.


def get_all_views(doc):
    """
    Returns a list of all non-template, displayable View elements in the model.
    Excludes ViewType.Undefined (internal Revit views not shown in the UI).
    """
    collector = FilteredElementCollector(doc).OfClass(View)
    result = []
    for v in collector:
        if v.IsTemplate:
            continue
        if v.ViewType == ViewType.Undefined:
            continue
        result.append(v)
    return result


def get_view_templates(doc):
    """
    Returns a dict { template_name: ElementId } for every view template
    in the model.
    """
    collector = FilteredElementCollector(doc).OfClass(View)
    return {v.Name: v.Id for v in collector if v.IsTemplate}


def get_scope_boxes(doc, output):
    """
    Returns a dict { name: ElementId } for every Scope Box in the model.
    Returns an empty dict if none exist or the collector fails.
    """
    try:
        collector = FilteredElementCollector(doc).OfCategory(
            BuiltInCategory.OST_VolumeOfInterest)
        return {sb.Name: sb.Id for sb in collector if sb.Name}
    except Exception as ex:
        output.print_md('&nbsp;&nbsp;&nbsp;[WARN] Could not read scope boxes: {0}'.format(str(ex)))
        return {}


def get_user_worksets(doc, output):
    """
    Returns a dict { workset_name: WorksetId } for every user workset.
    Returns an empty dict when the model is not workshared or the collector fails.
    """
    if not doc.IsWorkshared:
        return {}
    try:
        collector = FilteredWorksetCollector(doc).OfKind(WorksetKind.UserWorkset)
        return {ws.Name: ws.Id for ws in collector.ToWorksets()}
    except Exception as ex:
        output.print_md('&nbsp;&nbsp;&nbsp;[WARN] Could not read worksets: {0}'.format(str(ex)))
        return {}


def make_unique_view_name(doc, desired_name):
    """
    Returns desired_name if no view already uses it.
    Otherwise appends (2), (3), ... until a free name is found.
    Works for both views and view templates.
    """
    existing = set()
    collector = FilteredElementCollector(doc).OfClass(View)
    for v in collector:
        try:
            existing.add(v.Name)
        except Exception:
            pass
    if desired_name not in existing:
        return desired_name
    counter = 2
    while True:
        candidate = '{0} ({1})'.format(desired_name, counter)
        if candidate not in existing:
            return candidate
        counter += 1


def get_all_levels(doc):
    """
    Returns a list of all Level elements in the model sorted by elevation
    (lowest first). Used by Views From Levels to populate the level picker.
    """
    from Autodesk.Revit.DB import Level
    levels = FilteredElementCollector(doc).OfClass(Level).ToElements()
    return sorted(levels, key=lambda l: l.Elevation)


def get_plan_view_types(doc):
    """
    Returns a dict { ViewFamily: ViewFamilyType } with the first available
    ViewFamilyType for each of the three plan families:
      ViewFamily.FloorPlan, ViewFamily.CeilingPlan, ViewFamily.StructuralPlan.
    Only includes families present in the model.
    """
    from Autodesk.Revit.DB import ViewFamilyType, ViewFamily
    targets = [ViewFamily.FloorPlan, ViewFamily.CeilingPlan, ViewFamily.StructuralPlan]
    result  = {}
    for vft in FilteredElementCollector(doc).OfClass(ViewFamilyType):
        if vft.ViewFamily in targets and vft.ViewFamily not in result:
            result[vft.ViewFamily] = vft
        if len(result) == len(targets):
            break
    return result


# =============================================================================
# GEOMETRY UTILITIES
# =============================================================================

def transforms_are_distinct(transforms, threshold=0.01, angle_threshold=1e-4):
    """
    Returns True if at least two transforms differ meaningfully -- in origin
    (default 0.01 ft, ~3 mm) or in rotation (default 1e-4 rad).

    A single-element list is always considered distinct.

    Compares every pair, not just each transform against the first: a list
    where only element 0 is offset and 1..N are all identical is not a set of
    distinct placements, but a first-element-only comparison passes it.

    Rotation counts because two placements can share an origin and still be
    genuinely different, so origin alone would reject a valid set.
    """
    count = len(transforms)
    if count <= 1:
        return True
    for i in range(count):
        a = transforms[i]
        for j in range(i + 1, count):
            b = transforms[j]
            if a.Origin.DistanceTo(b.Origin) > threshold:
                return True
            if a.BasisX.AngleTo(b.BasisX) > angle_threshold:
                return True
    return False


# =============================================================================
# LEVEL UTILITIES
# =============================================================================

def nearest_level(doc, z, levels=None):
    """
    Returns the Level whose elevation is closest to z (in feet), or None if
    the model has no levels.

    Pass a pre-collected `levels` list (e.g. from get_all_levels) to avoid
    re-querying the model on every call inside a loop. Used by Builder Work
    Manager to stamp each placed void with the nearest building level by Z
    elevation.
    """
    if levels is None:
        levels = get_all_levels(doc)
    if not levels:
        return None
    try:
        def _get_elev(lv):
            return getattr(lv, 'ProjectElevation', getattr(lv, 'Elevation', 0.0))
        return min(levels, key=lambda lv: abs(_get_elev(lv) - z))
    except Exception:
        return None


# =============================================================================
# SCHEDULE UTILITIES
# =============================================================================

def get_or_create_schedule(doc, name, category_bic, field_names=None,
                           filters=None, sort_fields=None):
    """
    Returns a ViewSchedule named `name` for the given BuiltInCategory,
    creating it if one does not already exist. Idempotent: a re-run returns
    the existing schedule untouched (fields, filters and sorting are only
    applied on first creation).

    field_names : optional list of schedulable-field display names to add as
                  columns, in order. Names that the category does not expose
                  are skipped silently.
    filters     : optional list of (field_name, kind) applied on creation.
                  Supported kind: 'not_empty' (HasValue, falling back to
                  NotEqual ""). The field must also appear in field_names.
    sort_fields : optional list of field_names to sort by, ascending, in order.
                  Each must also appear in field_names.

    Must be called inside an open Transaction whenever it may create the view.
    """
    from Autodesk.Revit.DB import ViewSchedule, ElementId

    for vs in FilteredElementCollector(doc).OfClass(ViewSchedule).ToElements():
        try:
            if not vs.IsTemplate and vs.Name == name:
                return vs
        except Exception:
            continue

    vs = ViewSchedule.CreateSchedule(doc, ElementId(category_bic))
    try:
        vs.Name = name
    except Exception:
        pass

    if field_names:
        definition = vs.Definition
        available = {}
        for sf in definition.GetSchedulableFields():
            try:
                fname = sf.GetName(doc)
            except Exception:
                fname = None
            if fname and fname not in available:
                available[fname] = sf

        added = {}   # field_name -> ScheduleFieldId
        for want in field_names:
            sf = available.get(want)
            if sf is not None:
                try:
                    field = definition.AddField(sf)
                    added[want] = field.FieldId
                except Exception:
                    pass

        if filters:
            from Autodesk.Revit.DB import ScheduleFilter, ScheduleFilterType
            for fname, kind in filters:
                fid = added.get(fname)
                if fid is None or kind != 'not_empty':
                    continue
                try:
                    definition.AddFilter(
                        ScheduleFilter(fid, ScheduleFilterType.HasValue))
                except Exception:
                    try:
                        definition.AddFilter(
                            ScheduleFilter(fid, ScheduleFilterType.NotEqual, ''))
                    except Exception:
                        pass

        if sort_fields:
            from Autodesk.Revit.DB import (
                ScheduleSortGroupField, ScheduleSortOrder)
            for fname in sort_fields:
                fid = added.get(fname)
                if fid is None:
                    continue
                try:
                    definition.AddSortGroupField(
                        ScheduleSortGroupField(fid, ScheduleSortOrder.Ascending))
                except Exception:
                    pass

    return vs


# =============================================================================
# SHEET / TITLE BLOCK UTILITIES
# =============================================================================
# Helpers for tools that batch-edit sheets and their title blocks. A title
# block is a FamilyInstance of category OST_TitleBlocks hosted on a ViewSheet,
# NOT a property of the sheet -- a sheet may carry zero, one, or several.
# Used by Title Block Manager (and the future Sheet Batch Creator).


def get_title_block_types(doc):
    """
    Returns a dict { "Family : Type": ElementId } for every loaded title block
    type (OST_TitleBlocks element types / FamilySymbols).

    The "Family : Type" string is unique per type and is what the Title Block
    Manager grid shows in its target picker. Resolve it back to the ElementId
    via this same map before any ChangeTypeId / NewFamilyInstance call.
    """
    result = {}
    collector = (FilteredElementCollector(doc)
                 .OfCategory(BuiltInCategory.OST_TitleBlocks)
                 .WhereElementIsElementType())
    for sym in collector:
        try:
            fam_name = sym.Family.Name
        except Exception:
            fam_name = '<family?>'
        try:
            # Element.Name.GetValue is the IronPython-safe way to read a
            # FamilySymbol's type name (plain .Name occasionally throws).
            type_name = Element.Name.GetValue(sym)
        except Exception:
            try:
                type_name = sym.Name
            except Exception:
                type_name = '<type?>'
        result['{0} : {1}'.format(fam_name, type_name)] = sym.Id
    return result


def get_all_sheets(doc):
    """
    Returns a list of all real ViewSheet elements (placeholder sheets excluded,
    since they cannot host a title block), sorted by sheet number.
    """
    from Autodesk.Revit.DB import ViewSheet
    sheets = (FilteredElementCollector(doc)
              .OfClass(ViewSheet)
              .ToElements())
    real = [s for s in sheets if not s.IsPlaceholder]
    return sorted(real, key=lambda s: s.SheetNumber)


def get_title_blocks_by_sheet(doc):
    """
    Returns { sheet_id_int: [title block FamilyInstances] } for the whole
    document in a SINGLE collector pass, grouping each title block instance by
    its OwnerViewId (the sheet it sits on).

    Use this instead of calling get_title_block_instances() once per sheet:
    the view-scoped collector forces Revit to compute per-sheet visibility
    (effectively regenerating each sheet), which is pathologically slow across
    a large set of sheets. One document-wide query avoids that entirely.
    """
    result = {}
    instances = (FilteredElementCollector(doc)
                 .OfCategory(BuiltInCategory.OST_TitleBlocks)
                 .WhereElementIsNotElementType()
                 .ToElements())
    for tb in instances:
        try:
            owner = id_int(tb.OwnerViewId)
        except Exception:
            continue
        result.setdefault(owner, []).append(tb)
    return result


def get_title_block_instances(doc, sheet_id):
    """
    Returns the list of title block FamilyInstances placed on the given sheet.
    sheet_id is the ViewSheet's ElementId. Uses the view-scoped collector
    constructor so only instances owned by that sheet are returned.

    NOTE: this is fine for a single sheet, but do NOT call it in a loop over
    many sheets -- the view-scoped collector triggers per-sheet visibility
    computation and is very slow at scale. Use get_title_blocks_by_sheet()
    for bulk work instead.
    """
    try:
        collector = (FilteredElementCollector(doc, sheet_id)
                     .OfCategory(BuiltInCategory.OST_TitleBlocks)
                     .WhereElementIsNotElementType())
        return list(collector)
    except Exception:
        return []


# =============================================================================
# PROGRESS UTILITIES
# =============================================================================
# Thin wrappers around pyRevit's built-in forms.ProgressBar so every Bainona
# tool shows the same Revit-header "loading bar" with one line of code.
#
# Two entry points:
#   - iter_with_progress(...): a generator for the common single-loop case.
#       for item in oa_utils.iter_with_progress(items, 'Placing links'):
#           ...work on item...
#   - progress_bar(...): returns a configured forms.ProgressBar for nested
#       loops or when the caller must react to cancellation explicitly.
#       with oa_utils.progress_bar('Importing', max_value=total) as pb:
#           for i, item in enumerate(items):
#               if pb.cancelled:
#                   break
#               ...work...
#               pb.update_progress(i + 1, total)
#
# The bar is cancellable by default. When a loop is cancelled mid-run the items
# already processed are kept -- callers that wrap work in a single Transaction
# should still Commit, and report the actual processed count, not the requested
# count.

# pyRevit substitutes {value}/{max_value} into the title as the bar advances.
_PROGRESS_TITLE_SUFFIX = '  ({value} of {max_value})'


def progress_bar(title='Working...', cancellable=True, show_count=True):
    """
    Return a configured pyRevit forms.ProgressBar context manager with the
    shared Bainona defaults. Use this directly for nested loops or when you
    need to inspect pb.cancelled yourself.

    Drive it by calling pb.update_progress(current, total) inside the loop --
    pyRevit's ProgressBar takes the max via update_progress, not the
    constructor.

    title       -- text shown on the bar. {value}/{max_value} placeholders are
                   substituted by pyRevit as the bar advances.
    cancellable -- show a Cancel button (default True).
    show_count  -- append '(x of y)' to the title automatically (default True).
                   Set False, or put your own {value}/{max_value} in `title`,
                   to control the count display yourself.
    """
    bar_title = title
    if show_count and '{value}' not in title:
        bar_title = title + _PROGRESS_TITLE_SUFFIX
    return forms.ProgressBar(title=bar_title, cancellable=cancellable)


def iter_with_progress(items, title='Working...', cancellable=True):
    """
    Yield each item in `items` while showing a pyRevit progress bar that
    advances 1..N. Materializes `items` to a list so len() is known upfront.
    If the user clicks Cancel, iteration stops cleanly (the caller's loop ends
    early, keeping whatever was already processed).

    Usage:
        for item in iter_with_progress(my_list, 'Placing links'):
            ...work on item...
    """
    items = list(items)
    total = len(items)
    if total == 0:
        return
    with progress_bar(title, cancellable=cancellable) as pb:
        pb.update_progress(0, total)
        for i, item in enumerate(items):
            if cancellable and pb.cancelled:
                break
            yield item
            pb.update_progress(i + 1, total)
