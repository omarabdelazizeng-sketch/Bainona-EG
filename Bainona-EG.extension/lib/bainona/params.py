# -*- coding: utf-8 -*-
# bainona/params.py  --  Safe parameter get/set helpers.
# Author: Omar Abdelaziz
#
# Usage::
#
#     from bainona.params import set_param, get_param_value, set_param_by_bip
#
#     ok, msg = set_param(elem, 'Width', 0.5)   # value in internal Revit units (feet)
#     if not ok:
#         output.print_md('[WARN] {0}'.format(msg))
#
#     val = get_param_value(elem, 'Comments', default='')


def set_param(elem, name, value):
    """
    Try to set a named parameter on elem.

    Returns (True, '') on success.
    Returns (False, reason) on failure where reason is one of:
      'not found'           -- LookupParameter returned None
      'read-only'           -- parameter exists but is locked
      'Set raised <ex>'     -- p.Set() threw an exception
      'value did not stick' -- p.Set() ran but AsDouble() read-back diverges
                               (classic symptom of a TYPE-level parameter)

    value is passed directly to p.Set(). For length parameters pass internal
    Revit feet. For string parameters pass a str. For integer parameters pass int.
    """
    p = elem.LookupParameter(name)
    if p is None:
        return (False, 'not found')
    if p.IsReadOnly:
        return (False, 'read-only')
    try:
        p.Set(value)
    except Exception as ex:
        return (False, 'Set raised {0}'.format(ex))

    # Readback verification for numeric parameters (catches type-level writes)
    try:
        from Autodesk.Revit.DB import StorageType
        if p.StorageType == StorageType.Double:
            actual = p.AsDouble()
            if abs(actual - float(value)) > 1e-4:
                return (False,
                        'value did not stick (wanted {0:.4f}, got {1:.4f} '
                        '-- likely a TYPE parameter)'.format(float(value), actual))
    except Exception:
        pass  # non-numeric types: skip readback check

    return (True, '')


def get_param_value(elem, name, default=None):
    """
    Return the value of a named parameter, handling all storage types.
    Returns default if the parameter is not found or has no value.

    Storage type mapping:
      Double  -> float (internal units)
      Integer -> int
      String  -> str
      ElementId -> ElementId
    """
    try:
        p = elem.LookupParameter(name)
        if p is None or not p.HasValue:
            return default
        from Autodesk.Revit.DB import StorageType
        st = p.StorageType
        if st == StorageType.Double:
            return p.AsDouble()
        if st == StorageType.Integer:
            return p.AsInteger()
        if st == StorageType.String:
            return p.AsString()
        if st == StorageType.ElementId:
            return p.AsElementId()
        return default
    except Exception:
        return default


def set_param_by_bip(elem, builtin_param, value):
    """
    Set a parameter identified by a BuiltInParameter enum value.

    Returns (True, '') on success.
    Returns (False, reason) on failure.
    Same semantics as set_param().
    """
    try:
        p = elem.get_Parameter(builtin_param)
    except Exception as ex:
        return (False, 'get_Parameter raised {0}'.format(ex))
    if p is None:
        return (False, 'not found')
    if p.IsReadOnly:
        return (False, 'read-only')
    try:
        p.Set(value)
    except Exception as ex:
        return (False, 'Set raised {0}'.format(ex))
    return (True, '')
