# -*- coding: ascii -*-
# View Manager -- duplicate and rename operations
# Author: Omar Abdelaziz

from pyrevit import script as pyscript
from oa_utils import make_unique_view_name

output = pyscript.get_output()


def duplicate_views(doc, source_views, suffix_list, dup_option):
    """
    Duplicates each view in source_views once per entry in suffix_list.
    New view name = original_name + suffix (suffix may be empty).
    Returns (created_count, error_count, error_messages).
    Must be called inside an open Transaction.
    """
    created  = 0
    errors   = 0
    messages = []

    for view in source_views:
        for suffix in suffix_list:
            try:
                new_id   = view.Duplicate(dup_option)
                new_view = doc.GetElement(new_id)
                base     = view.Name + suffix
                new_view.Name = make_unique_view_name(doc, base)
                created += 1
                output.print_md('&nbsp;&nbsp;&nbsp;[OK] {0}'.format(new_view.Name))
            except Exception as ex:
                msg = '{0} + "{1}": {2}'.format(view.Name, suffix, str(ex))
                output.print_md('&nbsp;&nbsp;&nbsp;[WARN] {0}'.format(msg))
                messages.append(msg)
                errors += 1

    return created, errors, messages


def rename_views(doc, views, prefix, suffix):
    """
    Renames each view to: prefix + current_name + suffix.
    Empty prefix/suffix is allowed.
    Returns (renamed_count, error_count).
    Must be called inside an open Transaction.
    """
    renamed = 0
    errors  = 0
    for view in views:
        try:
            original = view.Name
            desired  = '{0}{1}{2}'.format(prefix, original, suffix)
            view.Name = make_unique_view_name(doc, desired)
            output.print_md('&nbsp;&nbsp;&nbsp;[OK] {0}  ->  {1}'.format(original, view.Name))
            renamed += 1
        except Exception as ex:
            output.print_md('&nbsp;&nbsp;&nbsp;[WARN] {0}: {1}'.format(view.Name, str(ex)))
            errors += 1
    return renamed, errors
