# -*- coding: utf-8 -*-
"""Detached P1b staging. Identity is (UniqueId, parameter key + owner).

Double text is deliberately opaque here: only Revit may parse document units.
The wire format contains text/tuples only, including original raw values.
"""
import re
import unicodedata
from bainona import data_link_logic as logic

try:
    text_type = unicode
except NameError:
    text_type = str


def text(value):
    return u'' if value is None else text_type(value)


def kind(spec):
    data_type = spec.get('data_type', '').lower()
    # SpecTypeId.Boolean.YesNo is "autodesk.spec:spec.bool-1.0.0".
    # The label "Yes/No" is localized and is not part of its Forge identity.
    boolean = data_type.split('-', 1)[0] == 'autodesk.spec:spec.bool'
    return 'YesNo' if spec.get('storage') == 'Integer' and boolean else spec.get('storage')


def parse(text_value, spec, cell, choices=()):
    """Return (typed value, clear flag, problem). Never infer numeric blanks."""
    value = text(text_value)
    if logic.column_id(spec) == logic.TYPE_COLUMN:
        return logic.parse_type_label(value, cell)
    storage = kind(spec)
    if storage == 'String':
        return value, False, u''
    stripped = value.strip()
    if not stripped:
        if cell.get('can_clear', False):
            return None, True, u''
        return None, False, u'This parameter cannot be cleared'
    if storage == 'Integer':
        if not re.match(u'^[+-]?\\d+\\Z', stripped, re.UNICODE):
            return None, False, u'Enter a whole number'
        # IronPython int() does not reliably accept Arabic-Indic digits.
        normalized = u''.join(ch if ch in '+-' else text(unicodedata.decimal(ch))
                              for ch in stripped)
        number = int(normalized)
        if not -2147483648 <= number <= 2147483647:
            return None, False, u'Integer is outside the Revit Int32 range'
        return number, False, u''
    if storage == 'YesNo':
        normalized = stripped.lower()
        if normalized in ('yes', 'true', '1', 'no', 'false', '0'):
            return int(normalized in ('yes', 'true', '1')), False, u''
        return None, False, u'Enter Yes / No, true / false or 1 / 0'
    if storage == 'Double':
        return value, False, u''
    if storage == 'ElementId':
        matches = set(text(cid) for name, cid in choices
                      if text(name).strip().lower() == stripped.lower())
        if len(matches) == 1:
            return next(iter(matches)), False, u''
        return None, False, (u'Ambiguous choice name' if matches else u'Unknown choice name')
    return None, False, u'Unsupported parameter storage'


def freeze_edits(edits):
    """Immutable external-event payload, with lossless original raw text."""
    return tuple((logic.row_key(e), e['column_id'], e['text'],
                  repr(e['original_raw']) if isinstance(e['original_raw'], float) else text(e['original_raw']),
                  '1' if e['original_has_value'] else '0', e.get('type_unique_id', u''))
                 for e in edits)


def thaw_edits(payload):
    return [dict(zip(('unique_id', 'column_id', 'text', 'original_raw',
                      'original_has_value', 'type_unique_id'),
                     (uid, col, value, original, has == '1', typ)))
            for uid, col, value, original, has, typ in payload]


class StagedEdits(object):
    def __init__(self, rows, specs, choices=None):
        self.rows = dict((logic.row_key(row), row) for row in rows if row['unique_id'])
        self.specs = dict((logic.column_id(spec), spec) for spec in specs)
        self.choices = choices or {}
        self.edits = {}
        self.problems = {}
        self.external_problems = {}

    def stage_new(self, record):
        from bainona import data_link_rooms as rooms
        edit = rooms.creation_edit(record)
        self.edits[(edit['unique_id'], edit['column_id'])] = edit

    def stage(self, unique_id, column_id, value, validate=True):
        key = (unique_id, column_id)
        row = self.rows.get(unique_id, {})
        if logic.is_linked(row):
            return False
        cell = row.get('cells', {}).get(column_id)
        if cell is None or not cell.get('editable') or column_id not in self.specs:
            return False
        self.external_problems.pop(key, None)
        # Compare DISPLAY first, before parsing. Rounded quantities stay untouched.
        if text(value) == text(cell.get('display')):
            self.edits.pop(key, None)
        else:
            self.edits[key] = {'unique_id': unique_id, 'column_id': column_id,
                               'text': text(value), 'original_raw': cell.get('raw'),
                               'original_has_value': cell.get('has_value', False),
                               'type_unique_id': row.get('type_unique_id', u'')}
        if validate:
            self.validate()
        return True

    def validate(self):
        self.problems = dict(self.external_problems)
        types = {}
        type_targets = {}
        for key, edit in self.edits.items():
            if key[1] == logic.TYPE_COLUMN:
                parsed, clear, problem = logic.parse_type_label(edit['text'], self.rows[key[0]]['cells'][key[1]])
                if not problem:
                    type_targets[key[0]] = parsed
        for key, edit in self.edits.items():
            if key[1] == 'create|instance':
                continue
            uid, col = key
            row, spec = self.rows[uid], self.specs[col]
            parsed, clear, problem = parse(edit['text'], spec, row['cells'][col], self.choices.get(col, ()))
            edit['value'], edit['clear'] = parsed, clear
            if problem:
                self.problems[key] = problem
            if spec['owner'] == 'type':
                group = (type_targets.get(uid) or row.get('type_id') or row.get('type_unique_id') or uid, col)
                types.setdefault(group, []).append((key, (clear, parsed)))
        for entries in types.values():
            if len(set(value for key, value in entries)) > 1:
                for key, value in entries:
                    self.problems[key] = u'Conflicting staged values for the same type'

    def affects(self, unique_id, column_id):
        if self.specs.get(column_id, {}).get('owner') != 'type':
            return 0
        def target(uid):
            edit = self.edits.get((uid, logic.TYPE_COLUMN), {})
            return edit.get('value') or self.rows.get(uid, {}).get('type_id')
        if logic.is_linked(self.rows.get(unique_id, {})):
            return 0
        typ = target(unique_id)
        return sum(1 for uid in self.rows if typ and not logic.is_linked(self.rows[uid]) and target(uid) == typ)

    def tooltip(self, unique_id, column_id):
        key = (unique_id, column_id)
        parts = []
        if key in self.edits:
            parts.append(u'Was: ' + text(self.rows[unique_id]['cells'][column_id]['display']))
        if key in self.problems:
            parts.append(self.problems[key])
        count = self.affects(unique_id, column_id)
        if count:
            parts.append(u'affects {0} elements in loaded rows; all instances of this type change'.format(count))
        return u'\n'.join(parts)

    def clear(self):
        self.edits.clear()
        self.problems.clear()
        self.external_problems.clear()

    def payload(self):
        if self.problems:
            raise ValueError('Resolve problem cells before Apply')
        return freeze_edits(self.edits[key] for key in sorted(self.edits))

    def paste_column(self, visible_rows, start_uid, column_id, lines):
        """Excel adds one terminator, not one additional cell. Keep other blanks."""
        lines = list(lines)
        if lines and lines[-1] == u'':
            lines.pop()
        ids = [logic.row_key(row) for row in visible_rows]
        if start_uid not in ids:
            return u'No current row'
        targets = ids[ids.index(start_uid):]
        ignored = max(0, len(lines) - len(targets))
        readonly = 0
        for uid, value in zip(targets, lines):
            if not self.stage(uid, column_id, value):
                readonly += 1
        return u'Paste: {0} extra lines ignored; {1} unavailable cells skipped'.format(ignored, readonly)
