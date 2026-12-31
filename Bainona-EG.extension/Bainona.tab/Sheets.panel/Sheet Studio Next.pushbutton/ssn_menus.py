# -*- coding: utf-8 -*-
"""Sheet Studio -- extras of the Sheets page menus: tick items in the cell menu and the search
box of the column menu. Window side only, no Revit."""
import clr
clr.AddReference('PresentationFramework')
from System import Action
from System.Windows import RoutedEventArgs, VerticalAlignment, Visibility
from System.Windows.Controls import MenuItem, Separator, TextBox
from System.Windows.Input import Key, Keyboard, ModifierKeys
from System.Windows.Threading import DispatcherPriority

from ssn_finish_logic import space_ticks, typed_key, typed_text, words_match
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
    """A search box above the column menu entries (style SSN_ColumnMenu); it narrows the parameter
    entries. Typing reaches it wherever the keyboard is in the menu; Space still ticks a highlighted entry."""

    def __init__(self, window, menu):
        self.window, self.menu = window, menu
        self.handler = window.handler  # For _ui_guard.
        window._column_search = self  # The last column menu's search (tests read it).
        self._params = [item for item in menu.Items if isinstance(item, MenuItem) and isinstance(item.Tag, tuple)
                        and item.Tag[0] == 'param']
        self._space = False  # A space already put in the box by its key: drop its text event.
        if not self._params:
            return
        box = self.box = TextBox()
        box.MinWidth, box.Height = 220, 28
        box.VerticalContentAlignment = VerticalAlignment.Center
        box.ToolTip = u'Find a parameter: type any words. Down moves into the list, Esc closes.'
        menu.Style = window.Resources['SSN_ColumnMenu']
        menu.Tag = box  # The style shows it above the scrolling entries.
        self.none = window._menu_item(u'No parameter matches', None, enabled=False)
        self.none.Visibility = Visibility.Collapsed
        menu.Items.Insert(menu.Items.IndexOf(self._params[-1]) + 1, self.none)
        box.TextChanged += self.UIe_search_changed
        box.PreviewKeyDown += self.UIe_search_key
        menu.PreviewKeyDown += self.UIe_menu_key
        menu.PreviewTextInput += self.UIe_menu_text
        menu.Opened += self.UIe_opened
        menu.Closed += self.UIe_closed

    def _set_message(self, text):
        self.window._set_message(text)

    def _type(self, text):
        """The box gets the keyboard back with this text, caret at the end."""
        Keyboard.Focus(self.box)
        self.box.Text = text
        self.box.CaretIndex = len(text)

    @_ui_guard('Column search')
    def UIe_menu_text(self, sender, args):
        if self._space and args.Text == u' ':
            self._space, args.Handled = False, True
            return
        text = typed_text(args.Text, self.box.IsKeyboardFocusWithin, self.box.Text)
        if text is not None:
            args.Handled = True
            self._type(text)

    @_ui_guard('Column search')
    def UIe_menu_key(self, sender, args):
        self._space = False
        if args.Key not in (Key.Back, Key.Space) or Keyboard.Modifiers & (ModifierKeys.Control | ModifierKeys.Alt):
            return
        key = 'Back' if args.Key == Key.Back else 'Space'
        focused, text = self.box.IsKeyboardFocusWithin, self.box.Text
        entry = Keyboard.FocusedElement
        if key == 'Space' and space_ticks(focused, text):
            if isinstance(entry, MenuItem) and entry.IsCheckable and entry.IsEnabled:
                args.Handled, self._space = True, True
                entry.IsChecked = not entry.IsChecked  # What a click does, then its Click handler.
                entry.RaiseEvent(RoutedEventArgs(MenuItem.ClickEvent, entry))
            return
        text = typed_key(key, focused, text)
        if text is not None:
            args.Handled = True
            self._space = key == 'Space'
            self._type(text)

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
            item = self.down_target()
            if item is not None:
                args.Handled = True
                item.Focus()

    def down_target(self):
        """Down from the box: the first matching parameter while a search is typed, else the first entry."""
        items = self._params if self.box.Text.strip() else list(self.menu.Items)
        return next((item for item in items if isinstance(item, MenuItem)
                     and item.Visibility == Visibility.Visible and item.IsEnabled), None)

    @_ui_guard('Column search')
    def UIe_closed(self, sender, args):
        self.box.TextChanged -= self.UIe_search_changed
        self.box.PreviewKeyDown -= self.UIe_search_key
        self.menu.PreviewKeyDown -= self.UIe_menu_key
        self.menu.PreviewTextInput -= self.UIe_menu_text
        self.menu.Opened -= self.UIe_opened
        self.menu.Closed -= self.UIe_closed
