# -*- coding: utf-8 -*-
# standards_catalog.py -- single source of truth mapping each Standards Manager
# checklist item to the exact row name(s) it must tick in Revit's Transfer
# Project Standards ("Select Items To Copy") dialog.
#
# These row names are English/Revit-2024 as confirmed by the live calibration
# dump (see lw_automation._dump). If a future Revit version or a non-English
# install renames a row, this is the only file that needs editing -- nothing
# in lw_automation.py or lw_handler.py hard-codes a standard's name.
#
# Author: Omar Abdelaziz

from collections import OrderedDict


class StandardItem(object):
    def __init__(self, key, label, tps_rows, default_checked=False):
        self.key             = key         # stable id, used by the window
        self.label           = label       # shown in the checklist
        self.tps_rows        = tps_rows    # exact dialog row name(s) to tick
        self.default_checked = default_checked


# Order here is the order shown in the checklist.
CATALOG = OrderedDict()


def _add(key, label, tps_rows, default_checked=False):
    CATALOG[key] = StandardItem(key, label, tps_rows, default_checked)


_add('line_weights',   'Line Weights',        ['Line Weights'],        default_checked=True)
_add('line_patterns',  'Line Patterns',       ['Line Patterns'])
_add('line_styles',    'Line Styles',         ['Line Styles'])
_add('fill_patterns',  'Fill Patterns',       ['Fill Patterns'])
_add('filled_regions', 'Filled Region Types', ['Filled Region Types'])
_add('materials',      'Materials',           ['Materials'])
_add('object_styles',  'Object Styles',       ['Object Styles'])
_add('view_templates', 'View Templates',      ['View Templates'])
_add('filters',        'View Filters',        ['Filters'])
_add('text_dimension', 'Text / Dimension Styles',
     ['Text Types', 'Dimension Styles'])
_add('view_tags',      'View Tags',
     ['Callout Tags', 'Elevation Tags', 'Section Tags'])
_add('browser_org',    'Browser Organization', ['Browser Organization'])


def all_items():
    """Ordered list of every StandardItem, in checklist display order."""
    return list(CATALOG.values())


def rows_for(keys):
    """Flatten a list of checklist keys to the exact TPS row names to tick.
    Order-preserving, de-duplicated."""
    seen = []
    for key in keys:
        item = CATALOG.get(key)
        if item is None:
            continue
        for row in item.tps_rows:
            if row not in seen:
                seen.append(row)
    return seen


def labels_for(keys):
    """Display labels for a list of checklist keys, for confirmations/logging."""
    return [CATALOG[k].label for k in keys if k in CATALOG]
