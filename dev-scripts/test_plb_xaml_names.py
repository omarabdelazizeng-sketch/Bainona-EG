#!/usr/bin/env python3
"""Offline check: Panel Load Bridge window code and XAML agree on names.

Every ``self.UI_<name>`` used in plb_window.py must be an ``x:Name`` in one
of the tool's XAML files, and every ``UIe_<handler>`` wired in the XAML must
be defined in plb_window.py (or the shared OABaseWindow in lib/bainona/wpf.py,
which supplies the header drag / minimise / maximise handlers).
"""

import io
import os
import re
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
TOOL = os.path.join(ROOT, 'Bainona-EG.extension', 'Bainona.tab',
                    'Electrical.panel', 'col1.stack', 'Panel Load Bridge.pushbutton')
WINDOW = os.path.join(TOOL, 'plb_window.py')
XAMLS = [os.path.join(TOOL, 'PanelBridgeSetupUI.xaml'),
         os.path.join(TOOL, 'PanelBridgeUI.xaml')]
BASE_WINDOW = os.path.join(ROOT, 'Bainona-EG.extension', 'lib', 'bainona',
                           'wpf.py')


def _read(path):
    with io.open(path, encoding='utf-8') as handle:
        return handle.read()


def check():
    window_src = _read(WINDOW)
    xaml_src = u'\n'.join(_read(p) for p in XAMLS)

    used = set(re.findall(r'self\.(UI_\w+)', window_src))
    named = set(re.findall(r'x:Name="(UI_\w+)"', xaml_src))
    missing_names = sorted(used - named)

    wired = set(re.findall(r'="(UIe_\w+)"', xaml_src))
    defined = set(re.findall(r'def (UIe_\w+)\s*\(', window_src))
    defined |= set(re.findall(r'def (UIe_\w+)\s*\(', _read(BASE_WINDOW)))
    missing_handlers = sorted(wired - defined)

    return missing_names, missing_handlers


def test_plb_xaml_names():
    missing_names, missing_handlers = check()
    assert not missing_names, (
        'plb_window.py uses controls with no x:Name in the XAML: {0}'.format(
            ', '.join(missing_names)))
    assert not missing_handlers, (
        'XAML wires handlers not defined in plb_window.py: {0}'.format(
            ', '.join(missing_handlers)))


if __name__ == '__main__':
    try:
        test_plb_xaml_names()
    except AssertionError as ex:
        print('FAIL: {0}'.format(ex))
        sys.exit(1)
    print('Panel Load Bridge XAML name checks passed')
