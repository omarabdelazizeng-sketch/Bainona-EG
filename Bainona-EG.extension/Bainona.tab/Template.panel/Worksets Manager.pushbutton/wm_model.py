# -*- coding: utf-8 -*-
# Worksets Manager -- pure-Python model: rows, staging, validation, changeset.
# Author: Omar Abdelaziz
#
# No Revit and no WPF imports. The window stages edits on WorksetRow objects;
# build_changeset() turns them into one plain-dict changeset that script.py
# validates against the live model, executes and verifies. Keeping this file
# import-clean is what lets dev-scripts/test_worksets_manager.py run it in
# CPython -- the tests exercise the code that ships, not a copy of it.
#
# Identity: an existing workset is keyed by its WorksetId integer, never by
# name (names are what this tool changes). Rows that do not exist in the model
# yet -- staged New rows and Missing rows from an imported list -- get a
# synthetic 'new:<n>' key so later steps can refer to them before Revit has
# given them an id.

try:
    text_type = unicode  # noqa: F821 -- IronPython 2.7
except NameError:
    text_type = str


# Characters Revit refuses in element names (NamingUtils.IsValidName).
# script.py re-checks with the real API; this copy lets the window block
# them before it closes.
PROHIBITED_CHARS = u'\\:{}[]|;<>?`~'

STATUS_NEW        = u'New'
STATUS_MISSING    = u'Missing'
STATUS_RENAMED    = u'Renamed'
STATUS_VISIBILITY = u'Visibility'

STANDARD_ON       = u'On list'
STANDARD_OFF      = u'Not on list'
STANDARD_VIS_DIFF = u'On list (visibility differs)'

TEMP_PREFIX = u'WM_TEMP_'


# =============================================================================
# TEXT HELPERS
# =============================================================================

def to_text(value):
    """Any cell value -> text, without the '.0' Excel adds to whole numbers."""
    if value is None:
        return u''
    if isinstance(value, bool):
        return u'Yes' if value else u'No'
    if isinstance(value, float) and value.is_integer():
        return text_type(int(value))
    if isinstance(value, text_type):
        return value
    try:
        return text_type(value)
    except Exception:
        return u''


def norm(name):
    """Comparison key for names. Case-insensitive on purpose: treating 'Walls'
    and 'walls' as a clash blocks a rare legal pair, but never lets Revit throw
    half-way through an Apply."""
    return to_text(name).strip().lower()


def name_problem(name):
    """None if the name is usable as a workset name, else a short reason."""
    text = to_text(name).strip()
    if not text:
        return u'name is blank'
    bad = sorted(set(c for c in text if c in PROHIBITED_CHARS))
    if bad:
        return u'contains {0}'.format(u' '.join(bad))
    if text.upper().startswith(TEMP_PREFIX):
        return u'starts with {0} (reserved by this tool)'.format(TEMP_PREFIX)
    return None


def parse_visible(value):
    """'Visible In All Views' cell -> True / False, or None when blank/unknown."""
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    text = to_text(value).strip().lower()
    if text in _TRUE_WORDS:
        return True
    if text in _FALSE_WORDS:
        return False
    return None


# Built from split strings: a quoted single-letter F literal trips the
# validate.py f-string check.
_TRUE_WORDS = frozenset(u'yes y true t 1 on visible x'.split())
_FALSE_WORDS = frozenset(u'no n false f 0 off hidden'.split())


# =============================================================================
# LIST FILES -> ENTRIES
# =============================================================================

def _header_key(header):
    return to_text(header).strip().lower().replace(u' ', u'').replace(u'_', u'')


def entries_from_table(table):
    """A table (list of rows, each a list of cell values; first row may be a
    header) -> (entries, warnings).

    entries  -- [(name, visible_or_None)] in file order, duplicates dropped
    warnings -- [text] for the user: numeric cells, bad names, duplicates

    The name column is the one headed 'Workset Name' / 'Workset' / 'Name';
    with no recognisable header the first column is the name and the second
    (if any) is visibility.
    """
    rows = [list(r) for r in (table or []) if r is not None]
    if not rows:
        return [], []

    name_col, vis_col, start = 0, 1, 0
    header = [_header_key(h) for h in rows[0]]
    if any(h in (u'worksetname', u'workset', u'name', u'worksets') for h in header):
        start = 1
        vis_col = None
        for i, h in enumerate(header):
            if h in (u'worksetname', u'workset', u'name', u'worksets'):
                name_col = i
                break
        for i, h in enumerate(header):
            if u'visible' in h:
                vis_col = i
                break

    raw = []
    numeric = []
    for line_no, row in enumerate(rows[start:], start + 1):
        if name_col >= len(row):
            continue
        cell = row[name_col]
        if isinstance(cell, (int, float)) and not isinstance(cell, bool):
            numeric.append(line_no)
        vis = None
        if vis_col is not None and vis_col < len(row):
            vis = parse_visible(row[vis_col])
        raw.append((line_no, to_text(cell).strip(), vis))

    entries, warnings = _clean_entries(raw)
    if numeric:
        warnings.insert(0, u'Row(s) {0}: the name cell holds a number, so leading '
                           u'zeros are lost ("01" reads as "1"). Format the column '
                           u'as Text in Excel.'.format(_short_list(numeric)))
    return entries, warnings


def entries_from_lines(lines):
    """A .txt list -> (entries, warnings). One workset name per line; a TAB
    may separate a Yes/No visibility value. Blank lines are skipped. There is
    deliberately no comment syntax: '#Links' is a legal workset name, and
    Export must round-trip every name it writes."""
    raw = []
    for line_no, line in enumerate(lines or [], 1):
        text = to_text(line).rstrip(u'\r\n')
        if text[:1] == u'﻿':
            text = text[1:]
        if not text.strip():
            continue
        name, vis = text, None
        if u'\t' in text:
            parts = text.split(u'\t')
            name = parts[0]
            vis = parse_visible(parts[1]) if len(parts) > 1 else None
        raw.append((line_no, name.strip(), vis))
    return _clean_entries(raw)


def _clean_entries(raw):
    entries, warnings = [], []
    seen = set()
    dupes, bad = [], []
    for line_no, name, vis in raw:
        if not name:
            continue
        problem = name_problem(name)
        if problem:
            bad.append(u'row {0} "{1}": {2}'.format(line_no, name, problem))
            continue
        key = norm(name)
        if key in seen:
            dupes.append(name)
            continue
        seen.add(key)
        entries.append((name, vis))
    if bad:
        warnings.append(u'Skipped {0} unusable name(s): {1}'.format(
            len(bad), u'; '.join(bad[:6]) + (u' ...' if len(bad) > 6 else u'')))
    if dupes:
        warnings.append(u'Skipped {0} duplicate name(s): {1}'.format(
            len(dupes), _short_list(dupes)))
    return entries, warnings


def _short_list(items, limit=8):
    items = [to_text(i) for i in items]
    text = u', '.join(items[:limit])
    if len(items) > limit:
        text += u' ... (+{0})'.format(len(items) - limit)
    return text


# =============================================================================
# ROW MODEL
# =============================================================================

class WorksetRow(object):
    """One grid row. Plain object (no INotifyPropertyChanged -- IronPython's
    INPC is unreliable); the window refreshes the grid after Python-side edits.

    Editable, staged: Name, Visible.  Everything else is read-only display.
    """

    def __init__(self, key, name, visible, ws_id=None, is_new=False,
                 is_missing=False, element_count=None, is_open=True,
                 owner=u'', is_active=False):
        self.Key          = key
        self.Id           = ws_id               # WorksetId.IntegerValue / None
        self.Name         = to_text(name)
        self.OrigName     = to_text(name)
        self.Visible      = bool(visible)
        self.OrigVisible  = bool(visible)
        self.IsNew        = bool(is_new)
        self.IsMissing    = bool(is_missing)
        self.IsOpen       = bool(is_open)
        self.IsActive     = bool(is_active)
        self.Owner        = to_text(owner)
        self.ElementCount = element_count       # int, or None when unknown
        self.IsSelected   = False
        self.Standard     = u''
        self.BaseNote     = u''                 # fixed fact, e.g. "Active workset"
        self.Note         = u''                 # BaseNote, or a live name problem
        self.HasProblem   = False
        # display + tint flags, set by recompute()
        self.Status        = u''
        self.ElementsLabel = u''
        self.NameDirty     = False
        self.VisDirty      = False
        self.CanEdit       = True
        self.recompute()

    # ---- staged state ---------------------------------------------------------
    @property
    def final_name(self):
        return to_text(self.Name).strip()

    def is_existing(self):
        return self.Id is not None

    def renamed(self):
        return self.is_existing() and self.final_name != self.OrigName

    def visibility_changed(self):
        return self.is_existing() and self.Visible != self.OrigVisible

    def is_staged(self):
        return self.IsNew or self.renamed() or self.visibility_changed()

    def takes_part(self):
        """Counts toward the final name set (Missing rows do not exist yet and
        will not be created unless staged)."""
        return not self.IsMissing

    def recompute(self):
        if self.IsMissing:
            self.Status = STATUS_MISSING
        elif self.IsNew:
            self.Status = STATUS_NEW
        else:
            parts = []
            if self.renamed():
                parts.append(STATUS_RENAMED)
            if self.visibility_changed():
                parts.append(STATUS_VISIBILITY)
            self.Status = u' + '.join(parts)
        self.NameDirty = self.IsNew or self.renamed()
        self.VisDirty = self.IsNew or self.visibility_changed()
        self.CanEdit = not self.IsMissing
        if not self.is_existing():
            self.ElementsLabel = u''
        elif not self.IsOpen:
            # A closed workset's elements are not loaded, so any count is
            # incomplete -- zero must never read as "empty".
            self.ElementsLabel = u'— (closed)'
        elif self.ElementCount is None:
            self.ElementsLabel = u'?'
        else:
            self.ElementsLabel = text_type(self.ElementCount)

    def reset(self):
        """Drop staged edits. Returns False when the row should be removed
        (a New row has nothing to fall back to)."""
        if self.IsNew:
            return False
        self.Name = self.OrigName
        self.Visible = self.OrigVisible
        self.recompute()
        return True


def make_new_row(serial, name, visible=True, missing=False):
    return WorksetRow(u'new:{0}'.format(serial), name, visible,
                      is_new=not missing, is_missing=missing)


def unique_name(base, rows):
    """`base`, or `base 2`, `base 3`... -- whichever no live row uses."""
    taken = set(norm(r.Name) for r in rows if r.takes_part())
    if norm(base) not in taken:
        return base
    n = 2
    while norm(u'{0} {1}'.format(base, n)) in taken:
        n += 1
    return u'{0} {1}'.format(base, n)


# =============================================================================
# STAGING OPERATIONS (window side, pure Python)
# =============================================================================

def stage_transform(rows, transform):
    """Apply a name transform (find/replace/prefix/suffix) to the ticked,
    non-Missing rows. `transform` is name -> new name. Returns the number of
    rows whose staged name changed."""
    changed = 0
    for r in rows:
        if not r.IsSelected or r.IsMissing:
            continue
        new = to_text(transform(r.Name))
        if new != r.Name:
            r.Name = new
            changed += 1
        r.recompute()
    return changed


def apply_standard(rows, entries):
    """Flag every live row against an imported list and return the list names
    no row carries yet: [(name, visible_or_None)].

    Compares STAGED names, so renaming a row to the standard name clears its
    flag before Apply. Passing entries=None clears all flags."""
    if entries is None:
        for r in rows:
            r.Standard = u''
        return []
    by_key = {}
    for name, vis in entries:
        by_key[norm(name)] = (name, vis)
    present = set()
    for r in rows:
        if r.IsMissing:
            continue
        hit = by_key.get(norm(r.Name))
        if hit is None:
            r.Standard = STANDARD_OFF
            continue
        present.add(norm(r.Name))
        vis = hit[1]
        if vis is not None and vis != r.Visible:
            r.Standard = STANDARD_VIS_DIFF
        else:
            r.Standard = STANDARD_ON
    return [(name, vis) for name, vis in entries if norm(name) not in present]


# =============================================================================
# VALIDATION + CHANGESET
# =============================================================================

def row_problems(rows):
    """{row key: problem} for every live row whose staged name cannot be
    applied -- the grid shows these in the Note column as the user types."""
    out = {}
    groups = {}
    for r in rows:
        if not r.takes_part():
            continue
        if r.IsNew or r.renamed():
            problem = name_problem(r.Name)
            if problem:
                out[r.Key] = problem
        groups.setdefault(norm(r.Name), []).append(r)
    for key, members in groups.items():
        if key and len(members) > 1:
            for r in members:
                out.setdefault(r.Key, u'duplicate name')
    return out


def mark_problems(rows):
    """Write row_problems() into each row's Note / HasProblem."""
    problems = row_problems(rows)
    for r in rows:
        problem = problems.get(r.Key)
        r.HasProblem = problem is not None
        r.Note = problem.capitalize() if problem else r.BaseNote
    return problems


def validate(rows):
    """Problems that must be fixed before Apply. [] means safe to submit."""
    problems = []
    groups = {}
    for r in rows:
        if not r.takes_part():
            continue
        if r.IsNew or r.renamed():
            problem = name_problem(r.Name)
            if problem:
                problems.append(u'"{0}": {1}'.format(r.Name, problem))
        groups.setdefault(norm(r.Name), []).append(r)
    for key, members in sorted(groups.items()):
        if key and len(members) > 1:
            problems.append(u'Duplicate name "{0}" ({1} rows)'.format(
                members[0].final_name, len(members)))
    return problems


def build_changeset(rows):
    """Staged rows -> one plain-dict changeset (no .NET types, so it survives
    the window closing). Call validate() first.

    creates    -- [{'key', 'name', 'visible'}]
    renames    -- [{'id', 'old', 'new'}]
    visibility -- [{'id', 'name', 'visible'}]   existing worksets only
    """
    cs = {'creates': [], 'renames': [], 'visibility': []}
    for r in rows:
        if r.IsMissing:
            continue
        if r.IsNew:
            cs['creates'].append({'key': r.Key, 'name': r.final_name,
                                  'visible': r.Visible})
            continue
        if r.renamed():
            cs['renames'].append({'id': r.Id, 'old': r.OrigName,
                                  'new': r.final_name})
        if r.visibility_changed():
            cs['visibility'].append({'id': r.Id, 'name': r.final_name,
                                     'visible': r.Visible})
    return cs


def changeset_is_empty(cs):
    return not any(cs.get(k) for k in ('creates', 'renames', 'visibility'))


def plan_temp_names(rename_ids, taken_names):
    """{workset id: temporary name} for the first rename pass.

    Renaming every renamed workset to a temp name before any final name is
    written frees all their old names at once, so swaps (A<->B), chains
    (A->B, B->C) and a New row reusing a name a rename gives up all succeed.
    Temp names avoid every name in `taken_names` (case-insensitive)."""
    taken = set(norm(n) for n in taken_names)
    out = {}
    for ws_id in rename_ids:
        base = u'{0}{1}'.format(TEMP_PREFIX, ws_id)
        name, n = base, 2
        while norm(name) in taken:
            name = u'{0}_{1}'.format(base, n)
            n += 1
        taken.add(norm(name))
        out[ws_id] = name
    return out


def check_against_model(cs, model_names_by_id):
    """Re-check a changeset against the model as script.py reads it after the
    window closed. Returns problems ([] = go).

    model_names_by_id -- {workset id: current name} for every user workset."""
    problems = []
    renamed_ids = set(r['id'] for r in cs.get('renames', []))
    for r in cs.get('renames', []):
        current = model_names_by_id.get(r['id'])
        if current is None:
            problems.append(u'Workset "{0}" no longer exists'.format(r['old']))
        elif current != r['old']:
            problems.append(u'Workset "{0}" is now named "{1}"'.format(
                r['old'], current))
    for v in cs.get('visibility', []):
        if v['id'] not in model_names_by_id:
            problems.append(u'Workset "{0}" no longer exists'.format(v['name']))
    # Final namespace: untouched model names + renamed finals + creates.
    final = {}
    for ws_id, name in model_names_by_id.items():
        if ws_id not in renamed_ids:
            final.setdefault(norm(name), []).append(name)
    for r in cs.get('renames', []):
        final.setdefault(norm(r['new']), []).append(r['new'])
    for c in cs.get('creates', []):
        final.setdefault(norm(c['name']), []).append(c['name'])
    for key, names in sorted(final.items()):
        if len(names) > 1:
            problems.append(u'Name "{0}" would exist {1} times'.format(
                names[0], len(names)))
    return problems


def changeset_lines(cs):
    """Human-readable preview lines for the confirmation dialog / report."""
    lines = []
    for c in cs.get('creates', []):
        lines.append(u'Create  "{0}"{1}'.format(
            c['name'], u'' if c['visible'] else u'  (hidden in all views)'))
    for r in cs.get('renames', []):
        lines.append(u'Rename  "{0}" -> "{1}"'.format(r['old'], r['new']))
    for v in cs.get('visibility', []):
        lines.append(u'Visible in all views  "{0}" -> {1}'.format(
            v['name'], u'Yes' if v['visible'] else u'No'))
    return lines
