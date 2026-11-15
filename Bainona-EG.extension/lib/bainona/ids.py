# -*- coding: utf-8 -*-
"""ElementId compatibility helpers for Revit 2022-2026.

Revit 2024 introduced 64-bit ElementId (`Value`, an Int64) and deprecated
`IntegerValue` (Int32). Revit 2026 removed `IntegerValue` entirely.

This module provides safe helpers so tools running under IronPython 2.7 or
CPython (offline checks) can read, construct, and compare element ids without
crashing on Revit 2026.
"""

try:
    long
except NameError:
    long = int

try:
    import System
except Exception:
    System = None

try:
    from Autodesk.Revit.DB import ElementId
except Exception:
    ElementId = None

INVALID_INT = -1


def id_int(eid):
    """Return the integer/long value of an ElementId, or None if eid is None.

    Reads `eid.Value` on Revit 2024+ (64-bit), legacy integer on Revit 2022-2023.
    Returns None if eid is None.
    """
    if eid is None:
        return None
    if hasattr(eid, 'Value'):
        # int(): ElementId.Value is a .NET Int64 on Revit 2024+; IronPython
        # cannot sort/compare a boxed Int64 against Python ints ('Unable to
        # cast Int64 to Int32', found live in Sheet Studio Delete, Revit 2025).
        return int(eid.Value)
    if hasattr(eid, 'IntegerValue'):
        return eid.IntegerValue  # workset id / legacy ElementId fallback
    if isinstance(eid, (int, long)):
        return eid
    return None


def is_invalid(eid):
    """Return True if eid is None, ElementId.InvalidElementId, or has id -1."""
    if eid is None:
        return True
    val = id_int(eid)
    return val is None or val == INVALID_INT


def _is_revit_2024_plus(cls):
    """Detect whether ElementId is 64-bit (Revit 2024+)."""
    if cls is None:
        return False
    if hasattr(cls, 'Value'):
        return True
    inv = getattr(cls, 'InvalidElementId', None)
    if inv is not None and hasattr(inv, 'Value'):
        return True
    try:
        from pyrevit import HOST_APP
        return HOST_APP.is_newer_than(2023)
    except Exception:
        pass
    return False


def make_id(n, element_id_cls=None):
    """Construct an ElementId from an int, long, or string digits.

    On Revit 2024+, builds from System.Int64(n).
    On Revit 2022-2023, builds from int(n).
    Accepts int, long, and string digits.
    """
    if n is None:
        return None

    cls = element_id_cls or ElementId
    if cls is None:
        try:
            from Autodesk.Revit.DB import ElementId as _DBElementId
            cls = _DBElementId
        except Exception:
            pass
    if cls is None:
        raise RuntimeError('ElementId class is not available.')

    try:
        val = int(n)
    except (ValueError, TypeError):
        try:
            val = long(n)
        except Exception:
            raise ValueError('Cannot convert {0!r} to element id integer'.format(n))

    if _is_revit_2024_plus(cls):
        if System is not None and hasattr(System, 'Int64'):
            try:
                return cls(System.Int64(val))
            except TypeError:
                pass
        try:
            return cls(val)
        except Exception:
            pass
    try:
        return cls(int(val))
    except (TypeError, OverflowError):
        if System is not None and hasattr(System, 'Int64'):
            return cls(System.Int64(val))
        raise


def cat_id_equals(eid, built_in_category):
    """Compare an element or category id with a BuiltInCategory without IntegerValue.

    Accepts eid as an ElementId, Category (with .Id attribute), or integer.
    Accepts built_in_category as a BuiltInCategory enum, ElementId, or integer.
    Returns False if either is None or invalid.
    """
    if eid is None or built_in_category is None:
        return False

    if hasattr(eid, 'Id'):
        eid = eid.Id
    e_val = id_int(eid)
    if e_val is None or e_val == INVALID_INT:
        return False

    if hasattr(built_in_category, 'Id'):
        built_in_category = built_in_category.Id
    b_val = id_int(built_in_category)
    if b_val is None:
        if hasattr(built_in_category, 'value__'):
            try:
                b_val = int(built_in_category.value__)
            except (ValueError, TypeError):
                b_val = None
        if b_val is None:
            try:
                b_val = int(built_in_category)
            except (ValueError, TypeError):
                return False

    return e_val == b_val
