# -*- coding: utf-8 -*-
"""Pure decision helpers for Panel Load Bridge; safe to import offline."""


PANEL_PART_TYPES = frozenset((
    'PanelBoard', 'SwitchBoard', 'OtherPanel', 'Transformer'))


def feeds_panel_decision(part_type_name, panel_by_circuits=False):
    """Does the element count as a panel/transformer circuit destination?"""
    return bool(panel_by_circuits or part_type_name in PANEL_PART_TYPES)
