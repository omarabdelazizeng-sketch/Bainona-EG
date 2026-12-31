# -*- coding: utf-8 -*-
"""Sheet Studio -- pure helpers (no WPF, no Revit): window place, file list Show / search / sort,
paper columns and the column menu search. Runs in IronPython 2.7 and CPython 3."""
import math
import re

from bainona.sheet_studio_logic import fit_geometry, natural_sort_key

try:
    text_type = unicode
    number_types = (int, long, float)
except NameError:
    text_type = str
    number_types = (int, float)

# ================================================================ window geometry
LIMITS = (('width', 200, 20000), ('height', 150, 20000), ('left', -100000, 100000), ('top', -100000, 100000))


def _finite(value, low, high):
    if isinstance(value, bool) or not isinstance(value, number_types):
        return None
    value = float(value)
    if math.isinf(value) or math.isnan(value) or not low <= value <= high:
        return None
    return value


GEOMETRY_VERSION = 2  # Device pixels: each screen may have its own scaling.


def read_geometry(data):
    """The saved record, or None when anything in it is missing or wrong."""
    if not isinstance(data, dict) or data.get('version', GEOMETRY_VERSION) != GEOMETRY_VERSION:
        return None
    out = {}
    for key, low, high in LIMITS:
        out[key] = _finite(data.get(key), low, high)
        if out[key] is None:
            return None
    out['maximized'] = data.get('maximized') is True
    return out


def geometry_record(left, top, width, height, maximized):
    """What is saved on close (the normal-state size, device pixels); None when the numbers are not usable."""
    record = read_geometry({'left': left, 'top': top, 'width': width, 'height': height,
                            'maximized': bool(maximized)})
    if record is not None:
        record['version'] = GEOMETRY_VERSION
    return record


def _scale(area):
    """Device pixels per DIP of a work area (left, top, right, bottom[, scale]) in device pixels."""
    return float(area[4]) if len(area) > 4 and area[4] else 1.0


def _overlap(rect, area):
    left, top, right, bottom = area[:4]
    width = min(rect[2], right) - max(rect[0], left)
    height = min(rect[3], bottom) - max(rect[1], top)
    return width * height if width > 0 and height > 0 else 0


def pick_area(record, areas):
    """The work area the saved window overlaps most; None when it is on no screen now."""
    if record is None:
        return None
    rect = (record['left'], record['top'], record['left'] + record['width'], record['top'] + record['height'])
    best, best_overlap = None, 0
    for area in areas or []:
        overlap = _overlap(rect, area)
        if overlap > best_overlap:
            best, best_overlap = area, overlap
    return best


def place_window(record, areas, home, size, min_size, margin=12):
    """Place of the window in device pixels, worked out on one screen at its own scale.

    record: read_geometry() of the saved file or None. areas: work areas of the screens now,
    (left, top, right, bottom, scale) in device pixels. home: the work area to centre on (Revit's screen).
    The saved record is in device pixels too. size / min_size / margin: DIPs, turned with the scale of
    the chosen screen. window_values() turns the result into the window's numbers.
    """
    area = pick_area(record, areas)
    positioned = area is not None
    area = area or home
    scale = _scale(area)
    width, height = (record['width'], record['height']) if record else (size[0] * scale, size[1] * scale)
    # fit_geometry keeps 'top' at 0 or more; shift so a screen above the main one works too.
    shift = area[1]
    geometry = {'width': width, 'height': height, 'left': record['left'] if positioned else 0,
                'top': (record['top'] if positioned else 0) - shift}
    fitted = fit_geometry(geometry, (area[0], 0, area[2], area[3] - shift), positioned, margin * scale)
    fitted['top'] += shift
    fitted['scale'] = scale
    fitted['min_size'] = tuple(min_size)
    fitted['maximized'] = bool(record and record['maximized'])
    return fitted


def window_values(placed, now):
    """Left, Top, Width, Height, MinWidth, MinHeight in DIPs for a window whose own scale is now
    (device pixels per DIP). Each number is turned with the scale WPF itself uses for it."""
    now = float(now) or 1.0
    width, height = placed['width'] / now, placed['height'] / now
    return {'Left': placed['left'] / now, 'Top': placed['top'] / now, 'Width': width, 'Height': height,
            'MinWidth': min(placed['min_size'][0], width), 'MinHeight': min(placed['min_size'][1], height)}


# ================================================================ export file list: Show, search, sort
SHOW_CHOICES = (('all', u'All'), ('ticked', u'Ticked'), ('unticked', u'Not ticked'), ('problems', u'Problems'),
                ('failed', u'Failed'))
PROBLEM_STATUSES = ('Duplicate name', 'Too long', 'Failed')  # Plan statuses; 'Failed' is shown as 'Check name'.
EMPTY_WORDS = {'ticked': u'ticked', 'unticked': u'unticked', 'problems': u'problem', 'failed': u'failed'}


def show_kinds(item):
    """The Show choices one file belongs to. item: {'ticked', 'status', 'result'}."""
    kinds = set(['all', 'ticked' if item.get('ticked') else 'unticked'])
    if item.get('status') in PROBLEM_STATUSES:
        kinds.add('problems')
    if item.get('result') == 'failed':
        kinds.add('failed')
    return kinds


def show_counts(items):
    counts = dict((key, 0) for key, unused in SHOW_CHOICES)
    for item in items:
        for kind in show_kinds(item):
            counts[kind] += 1
    return counts


def show_labels(counts):
    return [u'{0} ({1})'.format(label, counts.get(key, 0)) for key, label in SHOW_CHOICES]


def words_match(text, query):
    """Every word of the query is in the text, any case."""
    text = text_type(text or u'').lower()
    return all(word in text for word in text_type(query or u'').lower().split())


def typed_text(text, box_focused, box_text):
    """Column menu: the search text after a character typed while another entry has the keyboard;
    None leaves the event alone. A space is handled as a key (typed_key)."""
    if box_focused or not text or text == u' ' or any(ord(char) < 32 or ord(char) == 127 for char in text):
        return None
    return (box_text or u'') + text


def typed_key(key, box_focused, box_text):
    """Column menu: the search text after Back or Space pressed while another entry has the keyboard;
    None leaves the key alone (Space then ticks the highlighted entry)."""
    if box_focused or not box_text:
        return None
    if key == 'Back':
        return box_text[:-1]
    return box_text + u' ' if key == 'Space' else None


def space_ticks(box_focused, box_text):
    """Column menu: Space ticks the highlighted entry (WPF menus only do that on Enter) when the box
    neither has the keyboard nor any text."""
    return not box_focused and not box_text


def search_hit(item, query):
    return words_match(u' '.join(text_type(item.get(key) or u'') for key in ('number', 'name', 'filename')), query)


def shown_positions(items, choice, query):
    """Indexes of the items the list shows, in the order given."""
    return [index for index, item in enumerate(items) if choice in show_kinds(item) and search_hit(item, query)]


def sorted_positions(values, descending=False):
    """Indexes of values in natural order; equal values keep their order (both directions)."""
    order = sorted(range(len(values)), key=lambda index: natural_sort_key(values[index]))
    if descending:
        # Reverse by value only: equal values stay in their first order.
        groups, last = [], object()
        for index in order:
            key = natural_sort_key(values[index])
            if groups and key == last:
                groups[-1].append(index)
            else:
                groups.append([index])
            last = key
        order = [index for group in reversed(groups) for index in group]
    return order


def next_sort(current, descending, clicked):
    """(key, descending) after a click on a column header: a second click reverses, a third goes back
    to the export order (None, False)."""
    if clicked != current:
        return clicked, False
    return (clicked, True) if not descending else (None, False)


def removed_positions(old, new):
    """Indexes to remove from old so that it becomes new; None when new is not old with some left out
    (same order). [] when they are the same."""
    gone, at = [], 0
    for index, value in enumerate(old):
        if at < len(new) and new[at] == value:
            at += 1
        else:
            gone.append(index)
    return gone if at == len(new) else None


def kept_view(old, new, selected, top):
    """After a refill: the selected items still shown (new order) and the index in new of the first
    old row from top on that is still shown (None when there is none)."""
    where = dict((value, index) for index, value in enumerate(new))
    chosen = set(selected)
    keep = [value for value in new if value in chosen]
    first = next((where[value] for value in old[max(0, top):] if value in where), None)
    return keep, first


def empty_note(choice, query):
    if query and choice == 'all':
        return u'No file matches the search.'
    word = EMPTY_WORDS.get(choice, u'')
    return u'No {0} files{1}.'.format(word, u' match the search' if query else u'')


def hidden_note(count):
    if not count:
        return u''
    return u'{0} ticked {1} not shown.'.format(count, u'file is' if count == 1 else u'files are')


# ================================================================ paper columns
ORIENTATIONS = (u'Landscape', u'Portrait')
CUSTOM = re.compile(r'^\s*(\d+(?:\.\d+)?)\s*x\s*(\d+(?:\.\d+)?)\s*mm\s*$')


def _split_size(size):
    size = text_type(size or u'').strip()
    if not size or size == u'—':
        return None
    for orient in ORIENTATIONS:
        if size.endswith(u' ' + orient):
            return size[:-len(orient) - 1], orient
    found = CUSTOM.match(size)
    if found:
        width, height = float(found.group(1)), float(found.group(2))
        return size, (u'Landscape' if width > height else u'Portrait' if height > width else u'')
    return size, u''


def paper_columns(sizes):
    """(Paper, Orientation) of a file from the sizes of its sheets ('A1 Landscape', '420 x 297 mm', ...).

    A sheet with several title blocks has 'size; size'. Different sizes give 'Mixed'.
    """
    parts = []
    for size in sizes:
        for one in text_type(size or u'').split(u';'):
            part = _split_size(one)
            if part is not None and part not in parts:
                parts.append(part)
    if not parts:
        return u'—', u'—'
    papers = set(paper for paper, unused in parts)
    orients = set(orient for unused, orient in parts)
    return (parts[0][0] if len(papers) == 1 else u'Mixed', parts[0][1] if len(orients) == 1 else u'Mixed')
