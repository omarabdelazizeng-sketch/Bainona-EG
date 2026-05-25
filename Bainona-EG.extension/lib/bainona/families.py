# -*- coding: utf-8 -*-
# bainona/families.py  --  Family presence and ownership utilities.
# Moved from oa_utils.py. Import from here in new tools.

from Autodesk.Revit.DB import (
    CheckoutStatus,
    Family,
    FilteredElementCollector,
    WorksharingUtils,
)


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
            '&nbsp;&nbsp;&nbsp;[WARN] Ownership check failed for {0}: {1}'.format(
                family_name, str(ex))
        )
        return None
