# -*- coding: utf-8 -*-
"""Real clicks on every tick grid of Bainona. Run through run.ps1.

Each tool's own window class, XAML, enable_range_tick call and tick setter are used; only
its rows and the few fields its setter reads are made up here (SPECS). Revit is not needed.
Set ONLY to part of a file name to run one tool: $env:ONLY = 'lm_window'.
"""
import os
import re
import sys
import traceback
import types
import glob

import clr
from clicker import LOST, NoKeyboard, cell, click, settle, space, walk

clr.AddReference('System.Data')
clr.AddReference('System.Xml')
from System import Boolean, String
from System.Collections import IComparer
from System.Collections.ObjectModel import ObservableCollection
from System.Data import DataTable
from System.IO import File
from System.Windows import WindowStartupLocation
from System.Windows.Controls import (Button, CheckBox, DataGridCell, DataGridRow, DataGridSelectionUnit,
                                     Label, ScrollViewer, TextBlock)
from System.Windows.Data import BindingOperations, CollectionViewSource
from bainona import grid_ticks

EXT = os.path.join(REPO, 'Bainona-EG.extension')  # noqa: F821
TAB = os.path.join(EXT, 'Bainona.tab')
ONLY = os.environ.get('ONLY', '')
COUNT = 60
# Several runs at once need places of their own: WPF asks Windows which window is under the
# click, and an overlapping window of another run would take it.
_SLOT = int(os.environ.get('SLOT', '0'))
PLACE = (-30000 + 2500 * (_SLOT % 6), -30000 + 2500 * (_SLOT // 6))
FAILED = 0


# ------------------------------------------------------------------ Revit stand-ins
def _nothing(self, *args, **kwargs):
    pass


class _AnyMeta(type):
    def __int__(cls):
        return 0

    def __getattr__(cls, name):
        if name.startswith('__'):
            raise AttributeError(name)
        made = _AnyMeta(name, (object,), {'__init__': _nothing})
        setattr(cls, name, made)
        return made


class _AnyModule(types.ModuleType):
    __path__ = []

    def __getattr__(self, name):
        if name.startswith('__'):
            raise AttributeError(name)
        made = _AnyMeta(name, (object,), {'__init__': _nothing})
        setattr(self, name, made)
        return made


for _name in ('Autodesk', 'Autodesk.Revit', 'Autodesk.Revit.DB', 'Autodesk.Revit.UI', 'Autodesk.Revit.DB.Architecture',
              'Autodesk.Revit.DB.Structure', 'Autodesk.Revit.DB.Electrical', 'Autodesk.Revit.Exceptions',
              'Autodesk.Revit.UI.Selection', 'Autodesk.Revit.DB.Events', 'Autodesk.Revit.UI.Events',
              'Autodesk.Revit.ApplicationServices',
              'pyrevit.coreutils', 'pyrevit.coreutils.envvars'):
    sys.modules[_name] = _AnyModule(_name)
import __builtin__
import pyrevit
import pyrevit.script
__builtin__.__revit__ = _AnyMeta('__revit__', (object,), {'__init__': _nothing})
for _name in ('DB', 'UI', 'revit', 'HOST_APP', 'EXEC_PARAMS'):
    setattr(pyrevit, _name, _AnyModule(_name))
pyrevit.script.get_logger = lambda: _AnyMeta('logger', (object,), {'__init__': _nothing})
sys.modules['pyrevit.coreutils'].envvars = sys.modules['pyrevit.coreutils.envvars']
_add_reference = clr.AddReference


def _reference(name):
    if 'Revit' not in str(name) and 'AdWindows' not in str(name):
        _add_reference(name)


clr.AddReference = _reference


from bainona import errors
REPORTED = []       # what grid_ticks caught and logged: a click test must not pass over it
errors.report_error = lambda *args: REPORTED.append(traceback.format_exc())


# ------------------------------------------------------------------ a tool's window, no Revit
def grid_span(xaml, grid):
    """Where the grid's own XAML starts and ends; some grids are one self-closed tag."""
    start = xaml.rindex('<DataGrid', 0, xaml.index('x:Name="{0}"'.format(grid)))
    close = xaml.index('>', start)
    return (start, close) if xaml[close - 1] == '/' else (start, xaml.index('</DataGrid>', start))


def strip_events(xaml, grid):
    """Drop event handlers outside the grid under test: they need the tool's real start-up."""
    start, end = grid_span(xaml, grid)
    pattern = re.compile(r'\s[A-Za-z.]+="UIe_\w+"')
    return pattern.sub('', xaml[:start]) + xaml[start:end] + pattern.sub('', xaml[end:])


def call_text(source, number):
    """The text of the tool's Nth enable_range_tick(...) call."""
    starts = [m.start() for m in re.finditer(r'(?<![\w.])enable_range_tick\(', source)]
    start = pos = starts[number]
    depth = 0
    while True:
        pos += 1
        depth += {'(': 1, ')': -1}.get(source[pos], 0)
        if depth == 0 and source[pos] == ')':
            return source[start:pos + 1]


class Row(object):
    pass


class Backwards(IComparer):
    def __init__(self, rows):
        self.place = dict((id(r), i) for i, r in enumerate(rows))

    def Compare(self, a, b):
        return self.place[id(b)] - self.place[id(a)]


def bindings(xaml, grid):
    start, end = grid_span(xaml, grid)
    text = xaml[start:end]
    return set(re.findall(r'\{Binding (?:Path=)?\[?([A-Za-z]\w*)\]?', text))


class Bench(object):
    """One tool window with made-up rows."""

    def __init__(self, spec):
        self.spec = spec
        self.path = glob.glob(os.path.join(EXT if spec['file'].startswith('lib/') else TAB, spec['file']))[0]
        folder = os.path.dirname(self.path)
        for part in ([folder] + spec.get('paths', [])):
            if part not in sys.path:
                sys.path.insert(0, part)
        name = os.path.splitext(os.path.basename(self.path))[0]
        self.module = __import__(spec.get('module', name))
        source = open(self.path, 'rb').read().decode('utf-8-sig')
        xaml = open(os.path.join(folder, spec['xaml']), 'rb').read().decode('utf-8-sig')
        self.names = bindings(xaml, spec['grid'])
        # The real class minus its __init__, on the real XAML.
        cls = getattr(self.module, spec['cls'])
        host = type(str('Host'), (cls,), {'__init__': lambda s: None, '__module__': self.module.__name__})
        self.window = w = host()
        copy = os.path.join(os.environ['TEMP'], 'bainona_click_{0}_{1}'.format(os.getpid(), os.path.basename(spec['xaml'])))
        with open(copy, 'wb') as out:
            out.write(strip_events(xaml, spec['grid']).encode('utf-8'))
        import wpf
        from bainona.wpf import OABaseWindow
        try:
            wpf.LoadComponent(w, copy)
        finally:
            os.remove(copy)
        OABaseWindow.__init__(w)
        self.grid = g = getattr(w, spec['grid'])
        self.blocked = [3] if spec.get('can') else []
        self.rows = self._table() if spec.get('table') else self._objects()
        for key, value in spec.get('state', {}).items():
            setattr(w, key, value(self) if callable(value) and getattr(value, '__name__', '').startswith('<lambda') else value)
        if 'prepare' in spec:
            spec['prepare'](self)
        self.show_grid()
        env = dict(sys.modules[spec.get('env', self.module.__name__)].__dict__)
        env.update(self=w, grid=g)
        eval(' '.join(call_text(source, spec.get('call', 0)).split('\n')).replace('\r', ''), env)
        w.WindowStartupLocation = WindowStartupLocation.Manual
        w.Left, w.Top, w.ShowInTaskbar, w.ShowActivated = PLACE[0], PLACE[1], False, False
        w.Show()
        settle(w)

    def show_grid(self):
        """Select the tab holding the grid and uncover it."""
        from System.Windows import LogicalTreeHelper, UIElement, Visibility
        from System.Windows.Controls import TabItem
        node = self.grid
        while node is not None:
            if isinstance(node, TabItem):
                node.IsSelected = True
            if isinstance(node, UIElement) and node is not self.window:
                node.Visibility = Visibility.Visible
                node.IsEnabled = True
            node = LogicalTreeHelper.GetParent(node)

    def _fields(self, i):
        ticks = self.spec['ticks']
        out = dict((n, u'{0} {1:02d}'.format(n, i)) for n in self.names)
        for _column, name in ticks:
            out[name] = False
        if self.spec.get('can'):
            name, yes, no = self.spec['can']
            out[name] = no if i in self.blocked else yes
        for name, value in self.spec.get('fields', {}).items():
            out[name] = value(i) if callable(value) else value
        return out

    def _objects(self):
        rows = []
        for i in range(self.spec.get('count', COUNT)):
            row = Row()
            row.__dict__.update(self._fields(i))
            rows.append(row)
        self.collection = ObservableCollection[object]()
        for row in rows:
            self.collection.Add(row)
        self.grid.ItemsSource = self.collection
        return rows

    def _table(self):
        self.table = table = DataTable()
        first = self._fields(0)
        for name in sorted(first):
            table.Columns.Add(name, clr.GetClrType(Boolean if isinstance(first[name], bool) else String))
        for i in range(self.spec.get('count', COUNT)):
            fields = self._fields(i)
            row = table.NewRow()
            for name in fields:
                row[name] = fields[name]
            table.Rows.Add(row)
        self.grid.ItemsSource = table.DefaultView
        return [table.DefaultView[i] for i in range(table.Rows.Count)]

    # -------------------------------------------------------------- reading and clicking
    def value(self, row, name):
        return bool(row[name] if self.spec.get('table') else getattr(row, name))

    def ticked(self, name):
        return [i for i, row in enumerate(self.rows) if self.value(row, name)]

    def cell(self, i, column):
        shown = self.grid.Columns[column].DisplayIndex
        return cell(self.window, self.grid, self.rows[i], shown)

    def box(self, i, column):
        for found in walk(self.cell(i, column), CheckBox):
            return found

    def painted(self, column, upto=8):
        return [i for i in range(upto) if self.box(i, column).IsChecked]

    def texts(self):
        """Every named count or label outside the grid."""
        out = {}
        for name in self.spec.get('counts', ()):
            control = getattr(self.window, name)
            out[name] = unicode(control.Text if hasattr(control, 'Text') else control.Content)
        return out

    def highlighted(self):
        g = self.grid
        if g.SelectionUnit == DataGridSelectionUnit.FullRow:
            items = list(g.SelectedItems)
        else:
            items = list(g.SelectedItems) + [c.Item for c in g.SelectedCells]
        return [i for i, row in enumerate(self.rows) if any(item is row for item in items)]

    def scroller(self):
        return next(walk(self.grid, ScrollViewer))

    def close(self):
        self.window.Close()


# ------------------------------------------------------------------ the cases
def check(what, got, want):
    ok = got == want
    RESULTS[-1][1].append((ok, what, got, want))


RESULTS = []
NO_FOCUS = []


def without(rows, blocked):
    return [i for i in rows if i not in blocked]


def run_column(spec, column, name):
    def fresh():
        return Bench(spec)

    other = spec.get('text', 1)
    b = fresh()
    before = b.texts()
    click(b.window, b.box(1, column))
    check('one click ticks one box', (b.ticked(name), b.painted(column)), ([1], [1]))
    if spec.get('counts') and name == spec['ticks'][0][1]:
        check('a count changes', b.texts() != before, True)
    click(b.window, b.box(1, column))
    check('a second click unticks it', (b.ticked(name), b.painted(column)), ([], []))
    check('the counts are back', b.texts(), before)
    click(b.window, b.box(1, column))
    click(b.window, b.box(6, column), shift=True)
    want = without(range(1, 7), b.blocked)
    check('Shift-click on a box ticks the range', (b.ticked(name), b.painted(column)), (want, want))
    click(b.window, b.box(6, column))
    click(b.window, b.box(5, column), shift=True)
    check('Shift-click unticks a range upwards', b.ticked(name), without(range(1, 5), b.blocked))
    b.close()

    b = fresh()
    click(b.window, b.cell(2, other))
    click(b.window, b.cell(6, other), shift=True)
    check('Shift-click on names highlights', b.highlighted(), [2, 3, 4, 5, 6])
    click(b.window, b.box(4, column))
    want = without(range(2, 7), b.blocked)
    check('a box in the highlight ticks all of it', (b.ticked(name), b.painted(column)), (want, want))
    check('the highlight stays', b.highlighted(), [2, 3, 4, 5, 6])
    if len(spec['ticks']) == 1:
        space(b.window)
        check('Space unticks the highlight', b.ticked(name), [])
        space(b.window)
        check('Space ticks it again', b.ticked(name), want)
    done = b.ticked(name)
    click(b.window, b.box(9, column))
    check('a box outside the highlight changes only its row', b.ticked(name), done + [9])
    check('the highlight moves to that row', b.highlighted(), [9])
    click(b.window, b.box(9, column))
    if b.blocked:
        done = b.ticked(name)
        click(b.window, b.cell(3, column))
        check('a disabled box does nothing', b.ticked(name), done)
    b.close()

    if spec.get('count', COUNT) >= COUNT:
        b = fresh()
        click(b.window, b.box(1, column))
        b.cell(45, column)
        offset = b.scroller().VerticalOffset
        click(b.window, b.box(45, column))
        check('a click far down ticks that row', b.ticked(name), [1, 45])
        check('the list does not jump', b.scroller().VerticalOffset, offset)
        b.close()

    if not spec.get('table') and not spec.get('own_rows'):
        b = fresh()
        view = CollectionViewSource.GetDefaultView(b.collection)
        view.CustomSort = Backwards(b.rows)
        settle(b.window)
        click(b.window, b.box(7, column))
        click(b.window, b.box(4, column), shift=True)
        check('a range after sorting', b.ticked(name), [4, 5, 6, 7])
        view.CustomSort = None
        odd = set(id(r) for r in b.rows[1::2])
        if spec.get('filter', True):
            view.Filter = lambda item: id(item) in odd
            settle(b.window)
            click(b.window, b.box(11, column))
            click(b.window, b.box(17, column), shift=True)
            check('a range skips rows hidden by a filter', b.ticked(name), [4, 5, 6, 7, 11, 13, 15, 17])
        b.close()

    if 'extra' in spec:
        b = fresh()
        spec['extra'](b)
        b.close()


execfile(os.path.join(os.path.dirname(TEST), 'all_grids_specs.py'))  # noqa: F821

for spec in SPECS:  # noqa: F821
    label = '{0} {1}'.format(os.path.basename(spec['file']), spec['grid'])
    if not label.startswith(ONLY):
        continue
    for column, name in spec['ticks']:
        RESULTS.append(('{0} [{1}]'.format(label, name), []))
        del REPORTED[:]
        try:
            for attempt in range(4):
                try:
                    run_column(spec, column, name)
                    break
                except NoKeyboard:
                    NO_FOCUS.append(label)
                    del RESULTS[-1][1][:]
            else:
                raise RuntimeError('other programs took the keyboard four times')
        except Exception as ex:
            inner = getattr(getattr(ex, 'clsException', None), 'InnerException', None)
            check('ran to the end', traceback.format_exc() + str(inner or ''), '')
        check('no error was logged', '\n'.join(sorted(set(REPORTED))), '')

for label, checks in RESULTS:
    bad = [c for c in checks if not c[0]]
    FAILED += len(bad)
    print('{0}  {1}: {2} of {3}'.format('FAIL' if bad else 'PASS', label, len(checks) - len(bad), len(checks)))
    for _ok, what, got, want in bad:
        print('      {0}\n        got  {1}\n        want {2}'.format(what, got, want))
print('{0} grids, {1} checks failed, {2} clicks sent again, {3} runs without keyboard focus repeated'.format(
    len(RESULTS), FAILED, len(LOST), len(NO_FOCUS)))
