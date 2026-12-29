# -*- coding: utf-8 -*-
"""Pure logic for Family Purge: find families that waste space and clean or delete them.

Compatible with IronPython 2.7 (Revit runtime) and CPython 3 (offline tests).
No Revit API, no WPF, no pyRevit imports here; all logic is deterministic and testable offline.

The window (fp_window.py) binds to the attributes of Source and FamilyRow and calls the
functions below. script.py does the Revit work and writes the raw attributes; after any
raw change, refresh_row(row) recomputes everything derived.
"""

from __future__ import print_function

import io
import json
import os
import time
import unicodedata

from bainona.family_thumbnail_logic import format_file_size

try:
    text_type = unicode
    string_types = (basestring,)
    integer_types = (int, long)
except NameError:
    text_type = str
    string_types = (str,)
    integer_types = (int,)


# -----------------------------------------------------------------------------
# CONSTANTS
# -----------------------------------------------------------------------------

KIND_OPEN = 'open'   # a project model already open in Revit
KIND_RVT = 'rvt'     # a closed project file
KIND_RFA = 'rfa'     # a family file on disk

SAVE_NONE = 'none'      # stays open, not saved
SAVE_BACKUP = 'backup'  # backup copy, then saved in place
SAVE_SYNC = 'sync'      # synced to central

ACT_CLEAN = 'clean'
ACT_DELETE = 'delete'

# Outcomes that changed nothing and are no failure either.
ALREADY_CLEAN = u'Already clean'
KEPT = u'Kept: {0}'

CHIP_ALL = 'all'
CHIP_CLEAN = 'clean'
CHIP_UNUSED = 'unused'

# Revit leaves about 45 KB of harmless default materials and text types in EVERY
# family, and loading a family back can take many seconds. Below this saving a
# clean is not worth it.
MIN_SAVING_BYTES = 100 * 1024

DASH = u'–'
ARROW = u'→'

STATUS_KIND_ACCENT = 'accent'
STATUS_KIND_WARN = 'warn'
STATUS_KIND_OK = 'ok'
STATUS_KIND_ERROR = 'error'
STATUS_KIND_MUTED = 'muted'

_KIND_TEXT = {
    KIND_OPEN: u'Open model',
    KIND_RVT: u'Model',
    KIND_RFA: u'Family file',
}

_SAVE_TEXT = {
    SAVE_NONE: u'Stays open, not saved',
    SAVE_BACKUP: u'Backup copy first, then saved in place',
    SAVE_SYNC: u'Synced to central',
}

# Windows cannot store these as file names, with or without an extension.
_RESERVED_NAMES = frozenset(
    [u'CON', u'PRN', u'AUX', u'NUL'] +
    [u'COM{0}'.format(i) for i in range(1, 10)] +
    [u'LPT{0}'.format(i) for i in range(1, 10)]
)
_FORBIDDEN_CHARS = frozenset(u'<>:"/\\|?*')


def _text(val):
    if val is None:
        return u''
    if isinstance(val, text_type):
        return val
    try:
        return text_type(val)
    except Exception:
        try:
            return text_type(str(val), 'utf-8')
        except Exception:
            return text_type(str(val))


def _plural(n, one, many):
    """'1 family', '2 families'."""
    return u'{0} {1}'.format(n, one if n == 1 else many)


def _whole(n):
    """A plain int from any number, including System.Int64.

    IronPython's json cannot write System.Int64 ("7981L is not JSON serializable"),
    so go through the text of the number.
    """
    if n is None:
        return None
    try:
        return int(str(n))
    except ValueError:
        return int(float(str(n)))


# -----------------------------------------------------------------------------
# SIZES AND TIMES
# -----------------------------------------------------------------------------

def format_size(n):
    """'512 B', '4.8 KB', '4.8 MB', '1.2 GB'.

    B / KB / MB come from format_file_size. That function shows just under a
    unit as '1024.0 KB' / '1024.0 MB'; here those roll over to the next unit.
    """
    try:
        value = max(0, n)
    except TypeError:
        return format_file_size(None)
    if value >= 1024 ** 3:
        return u'{0:.1f} GB'.format(float(value) / (1024.0 ** 3))
    shown = format_file_size(value)
    if shown == u'1024.0 KB':
        return u'1.0 MB'
    if shown == u'1024.0 MB':
        return u'1.0 GB'
    return shown


def elapsed_text(seconds):
    """'45 s', '2 min 5 s', '1 h 3 min'."""
    try:
        total = int(float(seconds) + 0.5)
    except (TypeError, ValueError):
        total = 0
    if total < 0:
        total = 0
    if total < 60:
        return u'{0} s'.format(total)
    if total < 3600:
        minutes, secs = divmod(total, 60)
        if secs:
            return u'{0} min {1} s'.format(minutes, secs)
        return u'{0} min'.format(minutes)
    hours, rest = divmod(total, 3600)
    minutes = rest // 60
    if minutes:
        return u'{0} h {1} min'.format(hours, minutes)
    return u'{0} h'.format(hours)


# -----------------------------------------------------------------------------
# NAMES
# -----------------------------------------------------------------------------

def name_is_safe(name):
    """False when Windows cannot store the name as a file name.

    A family is saved as <name>.rfa, so a reserved name is unsafe with any
    extension (CON, CON.rfa).
    """
    if not isinstance(name, string_types) or not name:
        return False
    name = _text(name)
    for ch in name:
        if ch in _FORBIDDEN_CHARS or ord(ch) < 32 or unicodedata.category(ch) == 'Cc':
            return False
    if name.endswith(u'.') or name.endswith(u' '):
        return False
    stem = name.split(u'.')[0].rstrip(u' ')
    if stem.upper() in _RESERVED_NAMES:
        return False
    return True


def kinds_text(kinds):
    """u'22 materials, 6 nested families' (largest count first, then name).

    The kind text is plural ('materials'); with a count of 1 its last word is
    made singular ('1 material', '1 nested family').
    """
    items = [(_text(k), _whole(v)) for k, v in (kinds or {}).items()]
    items = [(k, v) for k, v in items if v and v > 0]
    items.sort(key=lambda kv: (-kv[1], kv[0].lower()))
    parts = []
    for kind, count in items:
        if count == 1:
            kind = _singular(kind)
        parts.append(u'{0} {1}'.format(count, kind))
    return u', '.join(parts)


def _singular(phrase):
    head, sep, last = phrase.rpartition(u' ')
    if last.endswith(u'ies') and len(last) > 3:
        last = last[:-3] + u'y'
    elif last.endswith(u's') and not last.endswith(u'ss'):
        last = last[:-1]
    return head + sep + last


# -----------------------------------------------------------------------------
# DATA MODEL
# -----------------------------------------------------------------------------

class Source(object):
    """One model or family file."""

    def __init__(self, key, name, kind, path=u'', status=u'', can_scan=True,
                 can_purge=True, save_how=SAVE_NONE, block=u''):
        self.Key = key
        self.Name = _text(name)
        self.Kind = kind
        self.Path = _text(path)
        self.Status = _text(status)
        self.CanScan = bool(can_scan)
        self.CanPurge = bool(can_purge)
        self.SaveHow = save_how
        self.Block = _text(block)
        self.IsSelected = self.CanScan

    @property
    def Folder(self):
        cut = max(self.Path.rfind(u'\\'), self.Path.rfind(u'/'))
        return self.Path[:cut] if cut > 0 else u''

    @property
    def KindText(self):
        return _KIND_TEXT.get(self.Kind, u'')


class FamilyRow(object):
    """One family in one source. Raw attributes are set by the scan, derived ones by refresh_row."""

    def __init__(self, source, uid, name, category=u'', types=0, placed=0):
        self.Source = source
        self.SourceKey = source.Key
        self.FileName = source.Name
        self.Uid = uid
        self.FamilyId = 0
        self.Name = _text(name)
        self.Category = _text(category)
        self.Types = types
        self.Placed = placed
        self.SizeBytes = None
        self.SizeClean = None
        self.SizeAfter = None
        self.UnusedCount = None
        self.UnusedKinds = {}
        self.IsUnused = None
        self.Editable = True
        self.Block = u''
        self.Outcome = u''
        self.OutcomeOk = False
        self.Deleted = False
        self.IsSelected = False
        refresh_row(self)


def is_worth_it(row):
    """True when cleaning saves at least MIN_SAVING_BYTES."""
    return row.SavesBytes is not None and row.SavesBytes >= MIN_SAVING_BYTES


def refresh_row(row):
    """Recompute every derived attribute from the raw ones."""
    # Sizes
    if row.SizeAfter is not None:
        row.SavesBytes = None      # cleaned in this run: nothing left to offer
    elif row.UnusedCount == 0:
        row.SavesBytes = 0         # a run found nothing to remove: the scan's estimate is out of date
    elif row.SizeBytes is not None and row.SizeClean is not None:
        row.SavesBytes = max(0, row.SizeBytes - row.SizeClean)
    else:
        row.SavesBytes = None
    worth = is_worth_it(row)
    row.SavesText = format_size(row.SavesBytes) if worth else DASH

    if row.SizeBytes is None:
        row.SizeText = DASH
    elif row.SizeAfter is not None:
        row.SizeText = u'{0} {1} {2}'.format(
            format_size(row.SizeBytes), ARROW, format_size(row.SizeAfter))
    else:
        row.SizeText = format_size(row.SizeBytes)

    row.TypesText = _text(row.Types)
    row.PlacedText = DASH if row.Placed is None else _text(row.Placed)
    row.UnusedText = DASH if row.UnusedCount is None else _text(row.UnusedCount)
    row.DetailText = kinds_text(row.UnusedKinds)

    # What can be done
    src = row.Source
    row.CanClean = bool(
        src.CanPurge and row.Editable and not row.Block and not row.Deleted
        and row.UnusedCount is not None and row.UnusedCount > 0
        and worth and name_is_safe(row.Name))
    row.CanDelete = bool(
        src.CanPurge and src.Kind != KIND_RFA and not row.Block and not row.Deleted
        and row.IsUnused is True)
    row.CanTick = row.CanClean or row.CanDelete
    if not row.CanTick:
        row.IsSelected = False

    # Status: first match wins
    if row.Outcome:
        row.Status = row.Outcome
        if row.OutcomeOk:
            row.StatusKind = STATUS_KIND_OK
        else:
            row.StatusKind = STATUS_KIND_MUTED if _was_kept(row) else STATUS_KIND_ERROR
    elif row.Block:
        row.Status = row.Block
        row.StatusKind = STATUS_KIND_MUTED
    elif row.IsUnused is True:
        row.Status = u'Unused in model'
        row.StatusKind = STATUS_KIND_WARN
    elif worth:
        row.Status = u'Can be cleaned'
        row.StatusKind = STATUS_KIND_ACCENT
    elif not row.Editable:
        row.Status = u'Cannot be opened'
        row.StatusKind = STATUS_KIND_MUTED
    elif row.SizeBytes is None or (row.SizeClean is None and row.SizeAfter is None):
        row.Status = u'Not measured'       # a size without a clean size proves nothing
        row.StatusKind = STATUS_KIND_MUTED
    else:
        row.Status = ALREADY_CLEAN
        row.StatusKind = STATUS_KIND_OK
    return row


def mark_size_only(row, reason):
    """The size is all this row can show: neither action works on the family, so offer none."""
    row.Block = _text(reason)
    row.SizeClean = None
    row.UnusedCount = None
    row.UnusedKinds = {}
    row.IsUnused = None
    return refresh_row(row)


def _was_kept(row):
    return row.Outcome.startswith(KEPT.format(u''))


# -----------------------------------------------------------------------------
# LISTS: SORT, SUMMARY, FILTER
# -----------------------------------------------------------------------------

def sort_rows(rows):
    """Largest first, unmeasured last, then by name."""
    def key(r):
        measured = r.SizeBytes is not None
        return (not measured, -(r.SizeBytes if measured else 0),
                r.Name.lower(), r.FileName.lower())
    return sorted(rows, key=key)


def summary(rows):
    """Totals over the rows that still exist (deleted rows are left out)."""
    live = [r for r in rows if not r.Deleted]
    sizes = [r.SizeBytes if r.SizeAfter is None else r.SizeAfter for r in live]
    total = sum(n for n in sizes if n is not None)
    cleanable = [r for r in live if r.CanClean]
    saves = sum(r.SavesBytes for r in cleanable if r.SavesBytes is not None)
    return {
        'families': len(live),
        'total_bytes': total,
        'total_text': format_size(total),
        'cleanable': len(cleanable),
        'saves_bytes': saves,
        'saves_text': format_size(saves),
        'unused': len([r for r in live if r.IsUnused is True]),
    }


def categories(rows):
    return sorted(set(r.Category for r in rows if r.Category))


def sources_of(rows):
    """Sorted unique source keys (the values filter_rows takes as source_key)."""
    return sorted(set(r.SourceKey for r in rows))


def filter_rows(rows, query=u'', category=None, source_key=None, chip=CHIP_ALL):
    """Rows matching the search text, category, source and chip. Ticks are not touched."""
    q = _text(query).strip().lower()
    result = []
    for r in rows:
        if category and r.Category != category:
            continue
        if source_key and r.SourceKey != source_key:
            continue
        if chip == CHIP_CLEAN and not r.CanClean:
            continue
        if chip == CHIP_UNUSED and r.IsUnused is not True:
            continue
        if q and not (q in r.Name.lower() or q in r.Category.lower()
                      or q in r.FileName.lower()):
            continue
        result.append(r)
    return result


# -----------------------------------------------------------------------------
# TICKS, FOOTER, CONFIRMATION, RUN RESULT
# -----------------------------------------------------------------------------

def _qualifies(row, action):
    return row.CanClean if action == ACT_CLEAN else row.CanDelete


def rows_for(rows, action):
    """Ticked rows that qualify for the action."""
    return [r for r in rows if r.IsSelected and _qualifies(r, action)]


def footer(rows):
    ticked = [r for r in rows if r.IsSelected and r.CanTick]
    clean = rows_for(rows, ACT_CLEAN)
    saves = sum(r.SavesBytes for r in clean if r.SavesBytes is not None)
    return {
        'ticked': len(ticked),
        'ticked_text': u'{0} ticked'.format(_plural(len(ticked), u'family', u'families')),
        'clean': len(clean),
        'clean_saves_text': format_size(saves),
        'delete': len(rows_for(rows, ACT_DELETE)),
    }


class ConfirmLine(object):
    """One line of the confirmation: what happens to one source."""

    def __init__(self, file_name, count_text, save_text, needs_ack):
        self.FileName = file_name
        self.CountText = count_text
        self.SaveText = save_text
        self.NeedsAck = needs_ack

    def __repr__(self):
        return u'ConfirmLine({0!r}, {1!r}, {2!r}, {3!r})'.format(
            self.FileName, self.CountText, self.SaveText, self.NeedsAck)


def confirm_lines(rows, action):
    """One ConfirmLine per source, in the order the sources first appear in rows.

    `rows` are the rows about to be acted on (see rows_for).
    """
    order = []
    groups = {}
    for r in rows:
        if r.SourceKey not in groups:
            groups[r.SourceKey] = []
            order.append(r.SourceKey)
        groups[r.SourceKey].append(r)
    verb = u'to clean' if action == ACT_CLEAN else u'to delete'
    lines = []
    for key in order:
        group = groups[key]
        src = group[0].Source
        lines.append(ConfirmLine(
            src.Name,
            u'{0} {1}'.format(_plural(len(group), u'family', u'families'), verb),
            _SAVE_TEXT.get(src.SaveHow, u''),
            src.SaveHow in (SAVE_BACKUP, SAVE_SYNC)))
    return lines


def needs_ack(lines):
    """True when any line saves or syncs."""
    return any(line.NeedsAck for line in lines)


def run_summary(rows, action):
    """Counts and one sentence for the rows a run was asked to act on.

    done = changed, unchanged = nothing to clean, kept = in use after all,
    failed = any other outcome that is not ok, skipped = no outcome (never reached).
    saved_bytes: clean = SizeBytes - SizeAfter, delete = SizeBytes, over done rows.
    """
    done = unchanged = kept = failed = skipped = 0
    saved = 0
    for r in rows:
        if not r.Outcome:
            skipped += 1
        elif r.Outcome == ALREADY_CLEAN:
            unchanged += 1
        elif _was_kept(r):
            kept += 1
        elif r.OutcomeOk:
            done += 1
            if r.SizeBytes is not None:
                if action == ACT_CLEAN:
                    if r.SizeAfter is not None:
                        saved += max(0, r.SizeBytes - r.SizeAfter)
                else:
                    saved += r.SizeBytes
        else:
            failed += 1
    word = u'cleaned' if action == ACT_CLEAN else u'deleted'
    parts = [u'{0} {1}'.format(_plural(done, u'family', u'families'), word)]
    if unchanged:
        parts.append(u'{0} already clean'.format(unchanged))
    if kept:
        parts.append(u'{0} kept'.format(kept))
    if failed:
        parts.append(u'{0} failed'.format(failed))
    if skipped:
        parts.append(u'{0} skipped'.format(skipped))
    if saved > 0:
        parts.append(u'saved {0}'.format(format_size(saved)))
    return {
        'done': done,
        'unchanged': unchanged,
        'kept': kept,
        'failed': failed,
        'skipped': skipped,
        'saved_bytes': saved,
        'text': u', '.join(parts),
    }


# -----------------------------------------------------------------------------
# SIZE MEMORY (cache of measured sizes)
# -----------------------------------------------------------------------------
# Measuring a family means opening it, which is slow. A family whose UniqueId and
# version GUID did not change, in the same Revit year, has the same sizes.

CACHE_VERSION = 1
CACHE_LIMIT = 5000


def default_cache_path():
    return os.path.join(os.environ.get('APPDATA', ''), 'Bainona', 'family_purge_sizes.json')


def cache_key(uid, version_guid, revit_year):
    """Text key for one family, or None when uid or version_guid is missing."""
    if not uid or not version_guid:
        return None
    return u'{0}|{1}|{2}'.format(_text(uid), _text(version_guid), _text(revit_year))


def make_cache_entry(size, clean, unused, kinds, at=None):
    """A cache entry with plain ints (never System.Int64)."""
    return {
        'size': _whole(size),
        'clean': _whole(clean),
        'unused': _whole(unused),
        'kinds': dict((_text(k), _whole(v)) for k, v in (kinds or {}).items()),
        'at': _whole(time.time() if at is None else at),
    }


def _entry_is_valid(entry):
    if not isinstance(entry, dict):
        return False
    return (isinstance(entry.get('size'), integer_types)
            and isinstance(entry.get('at'), integer_types + (float,)))


def load_cache(path):
    """{key: entry}. {} for a missing or damaged file or another version number."""
    try:
        with io.open(path, 'r', encoding='utf-8') as f:
            data = json.load(f)
    except Exception:
        return {}
    if not isinstance(data, dict) or data.get('version') != CACHE_VERSION:
        return {}
    entries = data.get('entries')
    if not isinstance(entries, dict):
        return {}
    return dict((k, v) for k, v in entries.items() if _entry_is_valid(v))


def save_cache(path, entries, limit=CACHE_LIMIT):
    """Write the newest `limit` entries through a temp file in the same folder, then replace.

    Returns True when the file was written, False when it could not be.
    """
    clean = {}
    for key, entry in (entries or {}).items():
        try:
            clean[_text(key)] = make_cache_entry(
                entry.get('size'), entry.get('clean'), entry.get('unused'),
                entry.get('kinds'), entry.get('at'))
        except Exception:
            continue
    newest = sorted(clean.items(), key=lambda kv: (-kv[1]['at'], kv[0]))[:max(0, limit)]
    payload = {'version': CACHE_VERSION, 'entries': dict(newest)}

    folder = os.path.dirname(path)
    tmp_path = path + '.tmp'
    try:
        if folder and not os.path.isdir(folder):
            os.makedirs(folder)
        content = json.dumps(payload, indent=1, sort_keys=True)
        with io.open(tmp_path, 'w', encoding='utf-8') as f:
            f.write(_text(content))
        if hasattr(os, 'replace'):
            os.replace(tmp_path, path)
        else:
            if os.path.exists(path):
                os.remove(path)
            os.rename(tmp_path, path)
        return True
    except Exception:
        try:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
        except Exception:
            pass
        return False
