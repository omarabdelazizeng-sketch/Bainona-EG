# -*- coding: utf-8 -*-
"""Tick behaviour of the Family Purge window with real clicks. Run through run.ps1."""
import os
import sys
import traceback

sys.path.insert(0, os.path.join(REPO, 'Bainona-EG.extension', 'Bainona.tab', 'Families.panel',  # noqa: F821
                                'Family Purge.pushbutton'))
from clicker import LOST, NoKeyboard, box, cell, click, settle, space, walk
from System.Windows import WindowStartupLocation
from System.Windows.Controls.Primitives import DataGridColumnHeader
from bainona.family_purge_logic import (FamilyRow, KIND_OPEN, KIND_RVT, SAVE_SYNC, Source, refresh_row,
                                        rows_for, ACT_CLEAN)
from fp_window import FamilyPurgeWindow

FAILED = 0
KB = 1024


def check(what, got, want):
    global FAILED
    ok = got == want
    FAILED += 0 if ok else 1
    print('{0}  {1}{2}'.format('PASS' if ok else 'FAIL', what,
                               '' if ok else '\n      got  {0}\n      want {1}'.format(got, want)))


def rows_of(count=40, blocked=(3,)):
    src = Source('a', u'A.rvt', KIND_OPEN)
    rows = []
    for i in range(count):
        r = FamilyRow(src, 'u%d' % i, u'Family %02d' % i, u'Doors' if i % 2 else u'Windows', 1, i)
        r.SizeBytes, r.SizeClean, r.UnusedCount = (9000 - i * 100) * KB, 1000 * KB, 5
        if i in blocked:
            r.Block = u'Locked by someone'
        rows.append(refresh_row(r))
    return rows


def show(rows=None, sources=None):
    w = FamilyPurgeWindow(sources or [Source('a', u'A.rvt', KIND_OPEN)], rows=rows)
    w.WindowStartupLocation = WindowStartupLocation.Manual
    w.Left, w.Top, w.ShowInTaskbar, w.ShowActivated = -30000, -30000, False, False
    w.Show()
    settle(w)
    return w


def ticked(rows):
    return [i for i, r in enumerate(rows) if r.IsSelected]


def painted(w, grid, rows, upto=10):
    """What the boxes on screen show, which must match the rows."""
    return [i for i in range(upto) if box(w, grid, rows[i]).IsChecked]


def fresh():
    rows = rows_of()
    w = show(rows)
    return w, w.UI_rows_grid, rows


def case(fn):
    try:
        for attempt in range(4):
            try:
                w = fn()
                break
            except NoKeyboard:
                print('----  {0}: another program took the keyboard, running it again'.format(fn.__name__))
        else:
            raise RuntimeError('other programs took the keyboard four times')
        w.Close()
    except Exception:
        check(fn.__name__ + ' ran', traceback.format_exc(), '')


def plain_click():
    w, g, rows = fresh()
    click(w, box(w, g, rows[1]))
    check('one click ticks one box', (ticked(rows), painted(w, g, rows)), ([1], [1]))
    check('button count follows', w.UI_btn_clean.Content, u'Clean inside (1)')
    click(w, box(w, g, rows[1]))
    check('second click unticks it', (ticked(rows), painted(w, g, rows)), ([], []))
    check('button count follows back', w.UI_btn_clean.Content, u'Clean inside (0)')
    return w


def shift_boxes():
    w, g, rows = fresh()
    click(w, box(w, g, rows[1]))
    click(w, box(w, g, rows[6]), shift=True)
    check('Shift-click on a box ticks the range, skipping the locked row',
          (ticked(rows), painted(w, g, rows)), ([1, 2, 4, 5, 6], [1, 2, 4, 5, 6]))
    check('button count after the range', w.UI_btn_clean.Content, u'Clean inside (5)')
    click(w, box(w, g, rows[6]))
    click(w, box(w, g, rows[4]), shift=True)
    check('Shift-click unticks a range upwards', (ticked(rows), painted(w, g, rows)), ([1, 2], [1, 2]))
    return w


def highlighted_rows():
    w, g, rows = fresh()
    click(w, cell(w, g, rows[2], 1))
    click(w, cell(w, g, rows[6], 1), shift=True)
    check('Shift-click on names highlights the range', g.SelectedItems.Count, 5)
    click(w, box(w, g, rows[4]))
    check('one box click ticks every highlighted row', (ticked(rows), painted(w, g, rows)),
          ([2, 4, 5, 6], [2, 4, 5, 6]))
    check('the highlight stays', g.SelectedItems.Count, 5)
    click(w, box(w, g, rows[5]))
    check('one more box click unticks them all', (ticked(rows), painted(w, g, rows)), ([], []))
    click(w, box(w, g, rows[8]))
    check('a box outside the highlight changes only itself', ticked(rows), [8])
    return w


def ctrl_rows():
    w, g, rows = fresh()
    click(w, cell(w, g, rows[1], 1))
    click(w, cell(w, g, rows[5], 1), ctrl=True)
    click(w, cell(w, g, rows[7], 1), ctrl=True)
    space(w)
    check('Ctrl-click rows, then Space', (ticked(rows), painted(w, g, rows)), ([1, 5, 7], [1, 5, 7]))
    space(w)
    check('Space again unticks them', (ticked(rows), painted(w, g, rows)), ([], []))
    space(w)
    check('and a third Space still works', ticked(rows), [1, 5, 7])
    return w


def box_then_names():
    w, g, rows = fresh()
    click(w, box(w, g, rows[2]))
    click(w, cell(w, g, rows[6], 1), shift=True)
    check('click a box, Shift-click a name: the highlight starts at that box', g.SelectedItems.Count, 5)
    space(w)
    check('Space then ticks the highlighted rows', ticked(rows), [2, 4, 5, 6])
    click(w, box(w, g, rows[9]))
    space(w)
    check('Space right after a box click changes that row only', ticked(rows), [2, 4, 5, 6])
    check('the detail line follows a box click', w.UI_rows_grid.SelectedItem is rows[9], True)
    return w


def edge_of_the_cell():
    w, g, rows = fresh()
    click(w, cell(w, g, rows[1], 0), at=(3, 4))
    check('a click beside the box, in its cell, ticks it', (ticked(rows), painted(w, g, rows)), ([1], [1]))
    click(w, cell(w, g, rows[3], 0))
    check('a locked row cannot be ticked', ticked(rows), [1])
    return w


def after_sort_filter_scroll():
    w, g, rows = fresh()
    header = [h for h in walk(g, DataGridColumnHeader) if h.Column is not None and h.Column.Header == 'Placed'][0]
    click(w, header)
    first = [g.Items[i].Name for i in range(3)]
    check('sorted by Placed, largest first', first, [u'Family 39', u'Family 38', u'Family 37'])
    click(w, box(w, g, rows[39]))
    click(w, box(w, g, rows[36]), shift=True)
    check('a range follows the order on screen after sorting', ticked(rows), [36, 37, 38, 39])
    click(w, box(w, g, rows[2]))
    click(w, box(w, g, rows[0]), shift=True)
    check('a range far down the list, after scrolling', ticked(rows), [0, 1, 2, 36, 37, 38, 39])
    w.UI_txt_search.Text = u'Doors'
    w._on_search_tick(None, None)
    settle(w)
    click(w, box(w, g, rows[39]))
    click(w, box(w, g, rows[33]), shift=True)
    check('a range changes only the rows shown by the filter', ticked(rows), [0, 1, 2, 36, 38])
    w.UI_txt_search.Text = u''
    w._on_search_tick(None, None)
    settle(w)
    check('ticks survive clearing the filter', ticked(rows), [0, 1, 2, 36, 38])
    check('the action gets exactly the ticked rows',
          sorted(r.Name for r in rows_for(w._rows, ACT_CLEAN)), sorted(rows[i].Name for i in ticked(rows)))
    return w


def anchor_gone():
    w, g, rows = fresh()
    click(w, box(w, g, rows[0]))
    w.UI_txt_search.Text = u'Doors'
    w._on_search_tick(None, None)
    settle(w)
    click(w, box(w, g, rows[7]), shift=True)
    check('Shift-click after the first row was filtered out changes one row', ticked(rows), [0, 7])
    return w


def buttons():
    w, g, rows = fresh()
    w.UIe_btn_tick_shown(None, None)
    settle(w)
    check('Tick shown', (len(ticked(rows)), painted(w, g, rows)), (39, [0, 1, 2, 4, 5, 6, 7, 8, 9]))
    w.UIe_btn_untick_rows(None, None)
    settle(w)
    check('Untick all', (ticked(rows), painted(w, g, rows)), ([], []))
    return w


def confirm_page():
    w, g, rows = fresh()
    click(w, box(w, g, rows[0]))
    click(w, box(w, g, rows[1]))
    w._open_confirm(ACT_CLEAN)
    check('confirm page: no note when every ticked row is on screen', u'hidden' in w.UI_confirm_text.Text, False)
    w.UIe_btn_back(None, None)
    w.UI_txt_search.Text = u'Doors'
    w._on_search_tick(None, None)
    settle(w)
    w._open_confirm(ACT_CLEAN)
    hidden = len([r for r in rows if r.IsSelected and r not in w._shown])
    check('confirm page: says how many ticked rows the filter hides',
          (hidden > 0, u'{0} of the 2 ticked families'.format(hidden) in w.UI_confirm_text.Text), (True, True))
    return w


def files_page():
    sources = [Source('s%d' % i, u'File %d.rvt' % i, KIND_RVT, save_how=SAVE_SYNC, can_scan=i != 2) for i in range(6)]
    for s in sources:
        s.IsSelected = False
    w = show(None, sources)
    g = w.UI_sources_grid
    click(w, box(w, g, sources[0]))
    click(w, box(w, g, sources[4]), shift=True)
    check('files page: Shift-click range, skipping a file that cannot be scanned',
          (ticked(sources), painted(w, g, sources, 6)), ([0, 1, 3, 4], [0, 1, 3, 4]))
    check('files page: scan button count', w.UI_btn_scan.Content, u'Scan (4 files)')
    return w


for fn in (plain_click, shift_boxes, highlighted_rows, ctrl_rows, box_then_names, edge_of_the_cell, after_sort_filter_scroll,
           anchor_gone, buttons, confirm_page, files_page):
    case(fn)
print('{0} failed, {1} simulated clicks had to be sent again'.format(FAILED, len(LOST)))
