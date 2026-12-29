# -*- coding: utf-8 -*-
"""Real WPF input for the click tests (IronPython 2.7). See LESSONS_LEARNED.md,
"Testing a WPF tool window without the mouse"."""
import ctypes
import clr
clr.AddReference('PresentationFramework')
clr.AddReference('PresentationCore')
clr.AddReference('WindowsBase')
import System
from System import Action, Array, Enum, IntPtr, Object
from System.Reflection import BindingFlags
from System.Windows import Point, PresentationSource
from System.Windows.Controls import CheckBox, DataGridCell
from System.Windows.Input import (InputManager, InputMode, Key, KeyEventArgs, Keyboard, Mouse,
                                  MouseButtonEventHandler)
from System.Threading import Thread
from System.Windows.Media import VisualTreeHelper
from System.Windows.Threading import DispatcherPriority

ANY = BindingFlags.Instance | BindingFlags.Static | BindingFlags.NonPublic | BindingFlags.Public
_CORE = clr.GetClrType(Mouse).Assembly
_REPORT = _CORE.GetType('System.Windows.Input.RawMouseInputReport')
_ACTIONS = _CORE.GetType('System.Windows.Input.RawMouseActions')
_ARGS = _CORE.GetType('System.Windows.Input.InputReportEventArgs')
_PREVIEW = _CORE.GetType('System.Windows.Input.InputManager').GetField(
    'PreviewInputReportEvent', ANY).GetValue(None)
_USER32 = ctypes.windll.user32


def _keys(shift, ctrl, left):
    """Key state of THIS thread only."""
    state = (ctypes.c_ubyte * 256)()
    _USER32.GetKeyboardState(state)
    for code in (0x10, 0xA0):
        state[code] = 0x80 if shift else 0
    for code in (0x11, 0xA2):
        state[code] = 0x80 if ctrl else 0
    state[1] = 0x80 if left else 0
    _USER32.SetKeyboardState(state)


def settle(window):
    window.Dispatcher.Invoke(Action(lambda: None), DispatcherPriority.ApplicationIdle)


def _report(window, actions, x, y):
    report = _REPORT.GetConstructors(ANY)[0].Invoke(Array[Object]([
        InputMode.Foreground, System.Environment.TickCount, PresentationSource.FromVisual(window),
        Enum.ToObject(_ACTIONS, actions), x, y, 0, IntPtr.Zero]))
    args = _ARGS.GetConstructors(ANY)[0].Invoke(Array[Object]([Mouse.PrimaryDevice, report]))
    args.RoutedEvent = _PREVIEW
    InputManager.Current.ProcessInput(args)


LOST = []


def click(window, element, shift=False, ctrl=False, at=None):
    """A click that really reached the window. Windows can drop a simulated click when the
    person using this PC moves the mouse or changes window, so a click that never arrived is
    sent again; one that arrived is never repeated, whatever it did."""
    x, y = at if at else (element.ActualWidth / 2.0, element.ActualHeight / 2.0)
    point = element.TranslatePoint(Point(x, y), window)
    point = PresentationSource.FromVisual(window).CompositionTarget.TransformToDevice.Transform(point)
    px, py = int(point.X), int(point.Y)
    arrived = []
    handler = MouseButtonEventHandler(lambda s, e: arrived.append(1))
    window.AddHandler(Mouse.PreviewMouseDownEvent, handler, True)
    try:
        for attempt in range(20):
            try:
                _keys(shift, ctrl, False)
                _report(window, 0x12, px, py)
                _keys(shift, ctrl, True)
                _report(window, 0x40, px, py)
                _keys(shift, ctrl, False)
                _report(window, 0x80, px, py)
            finally:
                _keys(False, False, False)
            settle(window)
            if arrived:
                break
            LOST.append(1)
            Thread.CurrentThread.Join(50)       # keeps the window alive while waiting
    finally:
        window.RemoveHandler(Mouse.PreviewMouseDownEvent, handler)
    if len(arrived) != 1:
        raise RuntimeError('click arrived {0} times'.format(len(arrived)))


class NoKeyboard(Exception):
    """Another program took the keyboard from this test window: run the case again."""


def space(window):
    """Space where the keyboard focus is, as a user would press it."""
    if Keyboard.FocusedElement is None:
        # Two different things: the tool left the focus nowhere (a real fault: a user's key
        # goes nowhere either), or Windows took it from the whole window because another
        # program came to the front (nothing to do with the tool; seen in about 1 of 200 runs).
        if not _USER32.GetFocus():
            raise NoKeyboard()
        raise AssertionError('the keyboard focus was left nowhere, so Space does nothing')
    taken = False
    for routed in (Keyboard.PreviewKeyDownEvent, Keyboard.KeyDownEvent,
                   Keyboard.PreviewKeyUpEvent, Keyboard.KeyUpEvent):
        if taken and routed in (Keyboard.KeyDownEvent, Keyboard.KeyUpEvent):
            continue        # WPF sends no KeyDown after a handled PreviewKeyDown
        args = KeyEventArgs(Keyboard.PrimaryDevice, PresentationSource.FromVisual(window),
                            System.Environment.TickCount, Key.Space)
        args.RoutedEvent = routed
        InputManager.Current.ProcessInput(args)
        taken = args.Handled
    settle(window)


def walk(node, kind):
    if isinstance(node, kind):
        yield node
    for i in range(VisualTreeHelper.GetChildrenCount(node)):
        for found in walk(VisualTreeHelper.GetChild(node, i), kind):
            yield found


def cell(window, grid, item, column):
    grid.ScrollIntoView(item)
    settle(window)
    row = grid.ItemContainerGenerator.ContainerFromItem(item)
    for c in walk(row, DataGridCell):
        if c.Column.DisplayIndex == column:
            return c


def box(window, grid, item):
    for b in walk(cell(window, grid, item, 0), CheckBox):
        return b


def picture(window, path):
    """Save what the window shows as a PNG, for the docs."""
    from System.IO import FileMode, FileStream
    from System.Windows.Media import PixelFormats
    from System.Windows.Media.Imaging import BitmapFrame, PngBitmapEncoder, RenderTargetBitmap
    settle(window)
    root = window.Content
    image = RenderTargetBitmap(int(root.ActualWidth), int(root.ActualHeight), 96, 96, PixelFormats.Pbgra32)
    image.Render(root)
    encoder = PngBitmapEncoder()
    encoder.Frames.Add(BitmapFrame.Create(image))
    stream = FileStream(path, FileMode.Create)
    try:
        encoder.Save(stream)
    finally:
        stream.Close()
