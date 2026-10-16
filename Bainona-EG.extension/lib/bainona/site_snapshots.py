# -*- coding: utf-8 -*-
# bainona/site_snapshots.py  --  Read, save, load and compare shared-site tables.
#
# Shared by Link Manager (Site Audit) and Sync Link Coords (the automatic
# before/after snapshot around Publish Shared Sites).
#
# READ-ONLY with respect to Revit. Nothing here opens a transaction or writes
# to any document; the only thing it ever writes is a CSV file on disk. Do not
# add a Revit write path -- the whole point of this module is to be the
# independent witness of what a write elsewhere did to a file's shared sites.
#
# A "site row" is a list of seven strings in COLUMNS order. Positions come
# from project_location_transform (the same 4-point derivation the placement
# tools use), never from ProjectPosition.Angle.

import codecs
import os
import re
import stat
from datetime import datetime

from Autodesk.Revit.DB import (
    Element,
    FilteredElementCollector,
    LinkedFileStatus,
    RevitLinkType,
)

from bainona.links import (
    link_doc_for_type,
    project_location_transform,
    transform_angle_degrees,
)


COLUMNS = [
    'Document',
    'Site Name',
    'East/West (ft)',
    'North/South (ft)',
    'Elevation (ft)',
    'Angle (deg)',
    'Status',
]

STATUS_OK = 'OK'

# Rows are written to six decimals, so anything below this is rounding noise,
# not a site that moved (1e-4 ft is about 0.03 mm).
POSITION_TOL_FT = 1e-4
ANGLE_TOL_DEG = 1e-4

_I_DOC, _I_NAME, _I_EW, _I_NS, _I_ELEV, _I_ANGLE, _I_STATUS = range(7)


# =============================================================================
# TARGETS -- which documents can be read, and what they are called
# =============================================================================
# The label is the identity of a document inside a table. A snapshot saved
# today is matched against the live model tomorrow by this exact text, so every
# caller must build it through these functions.

def this_model_label(host_doc):
    return 'This model  --  {0}'.format(host_doc.Title)


def link_label(link_type):
    return 'Link  --  {0}'.format(Element.Name.GetValue(link_type) or '(unnamed)')


class AuditTarget(object):
    """One readable document. `name` is the label shown in pickers and tables."""

    def __init__(self, host_doc, name, source_doc=None, link_type_id=None):
        self.name          = name
        self._host_doc     = host_doc
        self._source_doc   = source_doc
        self._link_type_id = link_type_id

    def resolve(self):
        """The Document to read, or None when it cannot be reached."""
        if self._source_doc is not None:
            return self._source_doc
        return link_doc_for_type(self._host_doc, self._link_type_id)


def collect_targets(host_doc):
    """This model first, then every loaded non-nested link."""
    targets = [AuditTarget(host_doc, this_model_label(host_doc), source_doc=host_doc)]

    link_types = FilteredElementCollector(host_doc).OfClass(RevitLinkType).ToElements()
    loaded = [
        lt for lt in link_types
        if not lt.IsNestedLink and lt.GetLinkedFileStatus() == LinkedFileStatus.Loaded
    ]
    loaded.sort(key=lambda x: Element.Name.GetValue(x) or '')

    for lt in loaded:
        targets.append(AuditTarget(host_doc, link_label(lt), link_type_id=lt.Id))
    return targets


# =============================================================================
# READ -- one row per ProjectLocation
# =============================================================================

def read_site_rows(label, target_doc):
    """
    One row per ProjectLocation in target_doc. Pure reads -- GetProjectPosition
    only. A site that cannot be read still gets a row, with the error in Status,
    so it is never silently missing from a snapshot.
    """
    try:
        locations = list(target_doc.ProjectLocations)
    except Exception as ex:
        return [[label, '(could not read sites)', '', '', '', '', str(ex)]]

    rows = []
    for loc in locations:
        try:
            name = loc.Name or '(unnamed)'
        except Exception:
            name = '(unnamed)'
        try:
            t = project_location_transform(loc)
        except Exception as ex:
            rows.append([label, name, '', '', '', '', str(ex)])
            continue
        rows.append([
            label,
            name,
            '{0:.6f}'.format(t.Origin.X),
            '{0:.6f}'.format(t.Origin.Y),
            '{0:.6f}'.format(t.Origin.Z),
            '{0:.6f}'.format(transform_angle_degrees(t)),
            STATUS_OK,
        ])
    return rows


# =============================================================================
# CSV
# =============================================================================

def _csv_field(value):
    """Quote a CSV field, doubling any embedded quotes."""
    text = u'' if value is None else unicode(value)  # noqa: F821
    if any(ch in text for ch in u',"\n\r'):
        return u'"' + text.replace(u'"', u'""') + u'"'
    return text


def write_csv(path, rows):
    """Writes COLUMNS then rows to path as UTF-8. Raises on any I/O failure."""
    handle = codecs.open(path, 'w', 'utf-8')
    try:
        handle.write(u','.join(_csv_field(c) for c in COLUMNS) + u'\n')
        for row in rows:
            handle.write(u','.join(_csv_field(v) for v in row) + u'\n')
    finally:
        handle.close()


def _parse_csv(text):
    """Splits CSV text into records of fields. Handles quotes, doubled quotes
    and line breaks inside a quoted field. Raises ValueError on an unclosed
    quote."""
    records = []
    record  = []
    field   = []
    in_quotes = False
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if in_quotes:
            if ch == u'"':
                if i + 1 < n and text[i + 1] == u'"':
                    field.append(u'"')
                    i += 1
                else:
                    in_quotes = False
            else:
                field.append(ch)
        elif ch == u'"':
            in_quotes = True
        elif ch == u',':
            record.append(u''.join(field))
            field = []
        elif ch == u'\n' or ch == u'\r':
            if ch == u'\r' and i + 1 < n and text[i + 1] == u'\n':
                i += 1
            record.append(u''.join(field))
            field = []
            records.append(record)
            record = []
        else:
            field.append(ch)
        i += 1

    if in_quotes:
        raise ValueError('The file ends inside a quoted field -- it looks damaged.')
    if field or record:
        record.append(u''.join(field))
        records.append(record)
    return records


def read_csv(path):
    """
    Loads a table saved by write_csv / Site Audit and returns its rows.

    Raises ValueError with a message fit to show the user when the file is not
    a Site Audit table, or when a readable site has a value that is not a
    number (a spreadsheet that re-saved the file with a comma decimal does
    this). A silent misread would make a diff meaningless, so it stops instead.
    """
    handle = codecs.open(path, 'r', 'utf-8-sig')
    try:
        text = handle.read()
    finally:
        handle.close()

    records = _parse_csv(text)
    if not records:
        raise ValueError('The file is empty.')

    header = [c.strip() for c in records[0]]
    if header[:len(COLUMNS)] != COLUMNS:
        raise ValueError(
            'This is not a Site Audit table. Expected the columns: {0}.'.format(
                ', '.join(COLUMNS)))

    rows = []
    for line_no, record in enumerate(records[1:], 2):
        if not any(c.strip() for c in record):
            continue
        row = (record + [u''] * len(COLUMNS))[:len(COLUMNS)]
        if row[_I_STATUS] == STATUS_OK:
            for idx in (_I_EW, _I_NS, _I_ELEV, _I_ANGLE):
                try:
                    float(row[idx])
                except ValueError:
                    raise ValueError(
                        'Line {0}: "{1}" is not a number in the column "{2}".'.format(
                            line_no, row[idx], COLUMNS[idx]))
        rows.append(row)
    return rows


# =============================================================================
# SNAPSHOTS -- read-only CSV files kept in %APPDATA%\Bainona\site_snapshots
# =============================================================================

def snapshot_dir():
    """The snapshot folder, created when missing. Raises if it cannot be made."""
    base = os.environ.get('APPDATA') or os.path.expanduser('~')
    folder = os.path.join(base, 'Bainona', 'site_snapshots')
    if not os.path.isdir(folder):
        os.makedirs(folder)
    return folder


def _safe_filename(text):
    cleaned = re.sub(r'[^A-Za-z0-9._-]+', '_', text or '').strip('_')
    return cleaned[:40] or 'file'


def save_snapshot(rows, name_hint, tag):
    """
    Saves rows as a new, never-overwritten, read-only CSV and returns its path.

    The file is read back and its row count checked before returning, so a
    snapshot that comes back from here is one that can really be loaded later.
    Raises on any failure -- callers that need a baseline must treat that as
    "do not proceed".
    """
    if not rows:
        raise ValueError('There are no site rows to save.')

    folder = snapshot_dir()
    stamp  = datetime.now().strftime('%Y%m%d-%H%M%S')
    base   = '{0}_{1}_{2}'.format(stamp, _safe_filename(name_hint), tag)
    path   = os.path.join(folder, base + '.csv')
    counter = 1
    while os.path.exists(path):
        counter += 1
        path = os.path.join(folder, '{0}_{1}.csv'.format(base, counter))

    write_csv(path, rows)

    saved = read_csv(path)
    if len(saved) != len(rows):
        raise IOError(
            'The snapshot was written but read back with {0} row(s) instead of {1}.'.format(
                len(saved), len(rows)))

    # A courtesy so Excel and Explorer warn before an edit; the file is already
    # complete, so failing to set the flag is not a reason to fail the save.
    try:
        os.chmod(path, stat.S_IREAD)
    except OSError:
        pass
    return path


# =============================================================================
# DIFF
# =============================================================================

KIND_CHANGED    = 'CHANGED'
KIND_ADDED      = 'ADDED'
KIND_REMOVED    = 'REMOVED'
KIND_UNREADABLE = 'UNREADABLE'
KIND_READABLE   = 'NOW READABLE'

DIFF_COLUMNS = [
    'Flag',
    'Document',
    'Site Name',
    'Change',
    'East/West (ft)',
    'North/South (ft)',
    'Elevation (ft)',
    'Angle (deg)',
    'Note',
]


class SiteChange(object):
    """One site that differs between two tables."""

    def __init__(self, kind, document, name, before, after, unexpected):
        self.kind       = kind
        self.document   = document
        self.name       = name
        self.before     = before      # row, or None for an ADDED site
        self.after      = after       # row, or None for a REMOVED site
        self.unexpected = unexpected


class SiteDiff(object):
    """Result of diff_rows."""

    def __init__(self, has_expectation):
        self.has_expectation   = has_expectation
        self.changes           = []
        self.unchanged         = 0
        self.docs_not_in_after = []   # in the earlier table only -- not compared
        self.docs_not_in_before = []  # in the later table only -- not compared

    def count(self, kind):
        return sum(1 for c in self.changes if c.kind == kind)

    @property
    def unexpected_count(self):
        return sum(1 for c in self.changes if c.unexpected)


def _num(text):
    return float(text)


def _angle_delta(before, after):
    """Signed difference after - before, wrapped into (-180, 180]."""
    d = (after - before) % 360.0
    if d > 180.0:
        d -= 360.0
    return d


def _compare(before, after):
    """The KIND_* by which two rows of the same site differ, or None."""
    before_ok = before[_I_STATUS] == STATUS_OK
    after_ok  = after[_I_STATUS] == STATUS_OK
    if before_ok and after_ok:
        for idx in (_I_EW, _I_NS, _I_ELEV):
            if abs(_num(after[idx]) - _num(before[idx])) > POSITION_TOL_FT:
                return KIND_CHANGED
        if abs(_angle_delta(_num(before[_I_ANGLE]), _num(after[_I_ANGLE]))) > ANGLE_TOL_DEG:
            return KIND_CHANGED
        return None
    if before_ok:
        return KIND_UNREADABLE
    if after_ok:
        return KIND_READABLE
    return None


def _ordered_documents(rows):
    docs = []
    for row in rows:
        if row[_I_DOC] not in docs:
            docs.append(row[_I_DOC])
    return docs


def _index_rows(rows, documents):
    """{(document, site name, occurrence): row} plus the keys in table order.
    The occurrence number keeps two sites that share a name apart."""
    index = {}
    order = []
    seen  = {}
    for row in rows:
        document = row[_I_DOC]
        if document not in documents:
            continue
        pair = (document, row[_I_NAME])
        seen[pair] = seen.get(pair, 0) + 1
        key = (document, row[_I_NAME], seen[pair])
        index[key] = row
        order.append(key)
    return index, order


def diff_rows(before_rows, after_rows, expected=None):
    """
    Compares two tables site by site. Only documents present in BOTH are
    compared; a document found on one side only is listed on the result and
    left out, because its sites are not "removed" -- they just were not read.

    expected -- None, or a set of (document, site name) that the caller meant
                to change. When given, every change outside that set is flagged
                unexpected, and so is every ADDED / REMOVED / unreadable site.
    """
    result = SiteDiff(expected is not None)

    before_docs = _ordered_documents(before_rows)
    after_docs  = _ordered_documents(after_rows)
    both        = [d for d in before_docs if d in after_docs]
    result.docs_not_in_after  = [d for d in before_docs if d not in after_docs]
    result.docs_not_in_before = [d for d in after_docs if d not in before_docs]

    before_idx, before_order = _index_rows(before_rows, both)
    after_idx, after_order   = _index_rows(after_rows, both)
    keys = list(before_order) + [k for k in after_order if k not in before_idx]

    for key in keys:
        before = before_idx.get(key)
        after  = after_idx.get(key)
        document, name = key[0], key[1]

        if before is None:
            kind = KIND_ADDED
        elif after is None:
            kind = KIND_REMOVED
        else:
            kind = _compare(before, after)
        if kind is None:
            result.unchanged += 1
            continue

        unexpected = False
        if expected is not None:
            unexpected = not (kind == KIND_CHANGED and (document, name) in expected)
        result.changes.append(SiteChange(kind, document, name, before, after, unexpected))

    result.changes.sort(key=lambda c: (both.index(c.document), (c.name or '').lower()))
    return result


def _change_cell(change, idx):
    before, after = change.before, change.after
    if change.kind == KIND_ADDED or change.kind == KIND_READABLE:
        return after[idx]
    if change.kind == KIND_REMOVED or change.kind == KIND_UNREADABLE:
        return before[idx]

    b = _num(before[idx])
    a = _num(after[idx])
    if idx == _I_ANGLE:
        delta = _angle_delta(b, a)
        tol   = ANGLE_TOL_DEG
    else:
        delta = a - b
        tol   = POSITION_TOL_FT
    if abs(delta) <= tol:
        return before[idx]
    return '{0} -> {1}  ({2:+.6f})'.format(before[idx], after[idx], delta)


def diff_table(diff):
    """(columns, rows) ready for output.print_table. One row per changed site."""
    rows = []
    for c in diff.changes:
        if not diff.has_expectation:
            flag = ''
        elif c.unexpected:
            flag = 'UNEXPECTED'
        else:
            flag = 'expected'

        if c.kind == KIND_UNREADABLE:
            note = 'unreadable now: {0}'.format(c.after[_I_STATUS])
        elif c.kind == KIND_READABLE:
            note = 'was unreadable: {0}'.format(c.before[_I_STATUS])
        else:
            note = ''

        rows.append([
            flag, c.document, c.name, c.kind,
            _change_cell(c, _I_EW), _change_cell(c, _I_NS),
            _change_cell(c, _I_ELEV), _change_cell(c, _I_ANGLE),
            note,
        ])
    return DIFF_COLUMNS, rows


def print_diff(output, diff, before_name, after_name):
    """
    Prints a comparison to the pyRevit output panel and returns the number of
    UNEXPECTED changes (always 0 when the diff carries no expectation).
    """
    output.print_md('### Before / after comparison')
    output.print_md('Before: `{0}`'.format(before_name))
    output.print_md('After: `{0}`'.format(after_name))

    output.print_md(
        '**{0} unchanged, {1} changed, {2} added, {3} removed, {4} unreadable.**'.format(
            diff.unchanged,
            diff.count(KIND_CHANGED),
            diff.count(KIND_ADDED),
            diff.count(KIND_REMOVED),
            diff.count(KIND_UNREADABLE) + diff.count(KIND_READABLE)))

    for document in diff.docs_not_in_after:
        output.print_md(
            '&nbsp;&nbsp;&nbsp;[WARN] "{0}" is in the earlier table but could not be '
            'read now -- not compared.'.format(document))
    for document in diff.docs_not_in_before:
        output.print_md(
            '&nbsp;&nbsp;&nbsp;[WARN] "{0}" is not in the earlier table -- not '
            'compared.'.format(document))

    if not diff.changes:
        output.print_md('**[OK] No differences.**')
        return 0

    columns, rows = diff_table(diff)
    output.print_table(table_data=rows, columns=columns)

    unexpected = diff.unexpected_count
    if diff.has_expectation:
        if unexpected:
            output.print_md(
                '**[WARN] {0} UNEXPECTED change(s).** A site changed that this run '
                'did not publish, or a site appeared, disappeared or became '
                'unreadable. Check them before the linked file is saved or '
                'closed.'.format(unexpected))
        else:
            output.print_md(
                '**[OK] Every change is one of the sites this run published.**')
    return unexpected
