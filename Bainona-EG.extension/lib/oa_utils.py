# -*- coding: ascii -*-
# Shared utilities for Bainona-EG tools.
# Author: Omar Abdelaziz

import clr
clr.AddReference('System.Windows.Forms')
from System.Windows.Forms import OpenFileDialog, DialogResult

from Autodesk.Revit.DB import (
    BuiltInParameter,
    CheckoutStatus,
    Family,
    FilteredElementCollector,
    RevitLinkInstance,
    RevitLinkType,
    SaveOptions,
    SynchronizeWithCentralOptions,
    TransactWithCentralOptions,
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
    Returns a dict { ElementId.IntegerValue --> type name string }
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
        key  = lt.Id.IntegerValue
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
        return name_map.get(type_id.IntegerValue, None)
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
# GEOMETRY UTILITIES
# =============================================================================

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


def do_sync(doc, output):
    """
    Syncs the local copy back to central. Use when get_save_method() returns 'sync'.
    RelinquishOwnership is intentionally skipped -- SynchronizeWithCentral
    handles relinquishing internally and calling it explicitly throws a
    managed exception when no elements are explicitly borrowed.
    """
    output.print_md('&nbsp;&nbsp;&nbsp;[sync-1] Building sync options...')
    transact_opts     = TransactWithCentralOptions()
    sync_opts         = SynchronizeWithCentralOptions()
    sync_opts.Comment = 'Reload families -- Bainona-EG'
    sync_opts.Compact = False

    output.print_md('&nbsp;&nbsp;&nbsp;[sync-2] Calling SynchronizeWithCentral...')
    doc.SynchronizeWithCentral(transact_opts, sync_opts)
    output.print_md('&nbsp;&nbsp;&nbsp;[sync-3] Sync complete.')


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
# GEOMETRY UTILITIES
# =============================================================================

def transforms_are_distinct(transforms, threshold=0.01):
    """
    Returns True if at least two transforms have meaningfully different origins.
    Default threshold: 0.01 ft (~3 mm).
    A single-element list is always considered distinct.
    """
    if len(transforms) <= 1:
        return True
    first_origin = transforms[0].Origin
    for t in transforms[1:]:
        if first_origin.DistanceTo(t.Origin) > threshold:
            return True
    return False
