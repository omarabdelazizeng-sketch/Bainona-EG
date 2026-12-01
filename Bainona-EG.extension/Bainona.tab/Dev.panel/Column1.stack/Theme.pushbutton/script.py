# -*- coding: utf-8 -*-
# Theme -- choose the light or dark look for every Bainona tool window
# Author: Omar Abdelaziz

__title__  = 'Theme'
__author__ = 'Omar Abdelaziz'
__doc__    = """Version = 1.0.0.0
Date    = 14.11.2026

Choose how every Bainona tool window looks: Light, Dark, or Auto
(follow Revit's own light/dark theme, Revit 2024 and later).

How-To:
1. Click Theme.
2. Pick Light, Dark or Auto.
3. Open any Bainona tool: it uses the new look. Windows that are already
   open keep their look until you reopen them.

The choice is saved for your Windows user in %APPDATA%\\Bainona\\theme.json.

_____________________________________________________________________
Last Updates:
Versions are x.c.v.b -- x main (very major redesigns only), c a new feature
tested and working in Revit, v a fix confirmed working, b a failed attempt.
Only a Revit-confirmed outcome moves the number.

- [14.11.2026] pending test -- New tool. Light / Dark / Auto switch for the
  Field Atlas Blue theme (lib/themes, lib/OAStyles.xaml, OABaseWindow).

_____________________________________________________________________
"""

from pyrevit import forms

from bainona.wpf import get_theme_setting, set_theme_setting

_LABELS = [
    ('Light', 'light'),
    ('Dark', 'dark'),
    ('Auto (follow Revit)', 'auto'),
]


def main():
    current = get_theme_setting()
    options = []
    for label, value in _LABELS:
        options.append(label + ('   (current)' if value == current else ''))

    picked = forms.CommandSwitchWindow.show(options, message='Bainona window theme')
    if not picked:
        return
    value = None
    for label, val in _LABELS:
        if picked.startswith(label):
            value = val
            break
    if value is None or value == current:
        return

    set_theme_setting(value)
    forms.alert(
        'Theme set to {0}.\n\nOpen any Bainona tool to see it. '
        'Windows already open keep their look until you reopen them.'.format(picked.strip()),
        title='Bainona Theme')


if __name__ == '__main__':
    from bainona.errors import run_tool
    run_tool(main, __title__)
