# -*- coding: utf-8 -*-
"""Sheet Studio -- extras of the Sheets page menus: tick items in the cell menu and the search
box of the column menu. Window side only, no Revit."""
import clr
clr.AddReference('PresentationFramework')
from System import Action
from System.Windows import Thickness, VerticalAlignment, Visibility
from System.Windows.Controls import MenuItem, Separator, TextBox
from System.Windows.Input import Key, Keyboard
from System.Windows.Threading import DispatcherPriority

from ssn_finish_logic import words_match
from ssn_window import _ui_guard


def add_tick_items(window, menu):
    """Tick / untick the highlighted rows, invert the ticks of the shown rows."""
    menu.Items.Add(Separator())
    for label, action in ((u'Tick selected rows', lambda: _tick(window, window._selected_rows(), True)),
                          (u'Untick selected rows', lambda: _tick(window, window._selected_rows(), False)),
                          (u'Invert ticks (shown rows)', lambda: _invert(window))):
        menu.Items.Add(window._menu_item(label, window.UIe_cell_command, action))


def _tick(window, rows, value):
    window._set_ticks(rows, value)
    window._update_status()


def _invert(window):
    """Shown rows only: rows hidden by search or filters keep their ticks."""
    ticked = [row for row in window._visible if row.IsSelected]
    unticked = [row for row in window._visible if not row.IsSelected]
    window._set_ticks(ticked, False)
    _tick(window, unticked, True)


class ColumnSearch(object):
    """A search box as the first item of the column menu; it narrows the parameter entries."""

    def __init__(self, window, menu):
        self.window, self.menu = window, menu
        self.handler = window.handler  # For _ui_guard.
        self._params = [item for item in menu.Items if isinstance(item, MenuItem) and isinstance(item.Tag, tuple)
                        and item.Tag[0] == 'param']
        if not self._params:
            return
        box = self.box = TextBox()
        box.MinWidth, box.Height = 220, 28
        box.VerticalContentAlignment = VerticalAlignment.Center
        box.ToolTip = u'Find a parameter: type any words. Down moves into the list, Esc closes.'
        host = self.host = MenuItem()
        host.Style = window.Resources['SSN_MenuItem']
        host.Padding = Thickness(4)
        host.Header = box
        host.StaysOpenOnClick = True
        host.Focusable = False  # The box keeps the keyboard while the mouse moves over the menu.
        menu.Items.Insert(0, host)
        self.none = window._menu_item(u'No parameter matches', None, enabled=False)
        self.none.Visibility = Visibility.Collapsed
        menu.Items.Insert(menu.Items.IndexOf(self._params[-1]) + 1, self.none)
        box.TextChanged += self.UIe_search_changed
        box.PreviewKeyDown += self.UIe_search_key
        menu.Opened += self.UIe_opened
        menu.Closed += self.UIe_closed

    def _set_message(self, text):
        self.window._set_message(text)

    @_ui_guard('Column search')
    def UIe_opened(self, sender, args):
        self.menu.Dispatcher.BeginInvoke(DispatcherPriority.Input, Action(lambda: Keyboard.Focus(self.box)))

    @_ui_guard('Column search')
    def UIe_search_changed(self, sender, args):
        query, found = self.box.Text, False
        for item in self._params:
            hit = words_match(item.Header, query)
            found = found or hit
            item.Visibility = Visibility.Visible if hit else Visibility.Collapsed
        self.none.Visibility = Visibility.Collapsed if found else Visibility.Visible

    @_ui_guard('Column search')
    def UIe_search_key(self, sender, args):
        if args.Key == Key.Escape:
            args.Handled = True
            self.menu.IsOpen = False
        elif args.Key == Key.Down:
            item = next((item for item in self.menu.Items if isinstance(item, MenuItem) and item is not self.host
                         and item.Visibility == Visibility.Visible and item.IsEnabled), None)
            if item is not None:
                args.Handled = True
                item.Focus()

    @_ui_guard('Column search')
    def UIe_closed(self, sender, args):
        self.box.TextChanged -= self.UIe_search_changed
        self.box.PreviewKeyDown -= self.UIe_search_key
        self.menu.Opened -= self.UIe_opened
        self.menu.Closed -= self.UIe_closed
