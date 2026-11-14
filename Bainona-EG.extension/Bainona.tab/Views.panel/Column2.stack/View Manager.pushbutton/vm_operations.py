# -*- coding: utf-8 -*-
# View Manager -- rename operation
# Author: Omar Abdelaziz

from pyrevit import script as pyscript
from oa_utils import make_unique_view_name

output = pyscript.get_output()


def rename_views(doc, views, prefix, suffix, success_messages, new_name=None):
    """
    Renames each view to: prefix + base + suffix.
    When new_name is provided (single-view rename), base = new_name for all views.
    When new_name is None (multi-view batch), base = each view's current name.
    Empty prefix/suffix is allowed.
    Returns (renamed_count, error_count).
    Must be called inside an open Transaction.
    """
    renamed = 0
    errors  = 0
    for view in views:
        try:
            original = view.Name
            base     = new_name if new_name is not None else original
            desired  = '{0}{1}{2}'.format(prefix, base, suffix)
            view.Name = make_unique_view_name(doc, desired)
            success_messages.append('&nbsp;&nbsp;&nbsp;[OK] {0}  ->  {1}'.format(original, view.Name))
            renamed += 1
        except Exception as ex:
            output.print_md('&nbsp;&nbsp;&nbsp;[WARN] {0}: {1}'.format(view.Name, str(ex)))
            errors += 1
    return renamed, errors
