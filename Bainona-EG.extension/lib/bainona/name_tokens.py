# -*- coding: utf-8 -*-
"""Detached, deterministic name builders shared by Sheet Studio and exports.

Token values are resolved by identity keys or explicitly unambiguous labels.
There is no Revit import, document lookup or implicit eval/format expression.
"""
import re
import unicodedata

try:
    text_type = unicode
    string_types = (basestring,)
    integer_types = (int, long)
except NameError:
    text_type = str
    string_types = (str,)
    integer_types = (int,)


TOKEN_PATTERN = re.compile(r'\{([^{}]+)\}')
# ViewSheet.SheetNumber's documented examples are { } [ ] | ; < > ? ` ~:
# https://help.autodesk.com/cloudhelp/2026/ENU/Revit-API-MainReference/files/html/5f9129ba-b323-c55d-e27e-46d88bec503b.htm
# Studio additionally rejects colon, backslash and Unicode control characters
# on authoring, per its contract. Legacy control-bearing numbers stay readable.
# Windows filename restrictions MUST NOT be applied to Revit sheet numbers:
# '*' and '/' are deliberately allowed here.
REVIT_FORBIDDEN = frozenset(u'{}[];:<>?`~\\|')
WINDOWS_FORBIDDEN = frozenset(u'<>:"/\\|?*')
WINDOWS_RESERVED = frozenset(
    ['CON', 'PRN', 'AUX', 'NUL'] +
    ['COM{0}'.format(i) for i in range(1, 10)] +
    ['LPT{0}'.format(i) for i in range(1, 10)])


def _text(value):
    return u'' if value is None else text_type(value)


def revit_name_error(value, allow_blank=False, field='Name'):
    """Return a human-readable input error, preserving raw control evidence."""
    value = _text(value)
    if not allow_blank and not value.strip():
        return '{0} cannot be empty.'.format(field)
    invalid = []
    for char in value:
        if char in REVIT_FORBIDDEN or unicodedata.category(char) == 'Cc':
            label = 'U+{0:04X}'.format(ord(char)) if unicodedata.category(char) == 'Cc' else char
            if label not in invalid:
                invalid.append(label)
    return (u'{0} contains prohibited characters: {1}'.format(field, u', '.join(invalid))
            if invalid else '')


def _whole_number(value, label, minimum=None, maximum=None):
    # In IronPython float(None) can raise SystemError; never coerce it first.
    if isinstance(value, bool):
        raise ValueError('{0} must be a whole number.'.format(label))
    if isinstance(value, integer_types):
        number = value
    elif isinstance(value, string_types) and re.match(r'^[+-]?\d+$', value.strip()):
        number = int(value.strip())
    else:
        raise ValueError('{0} must be a whole number.'.format(label))
    if ((minimum is not None and number < minimum) or
            (maximum is not None and number > maximum)):
        if maximum is None:
            raise ValueError('{0} must be at least {1}.'.format(label, minimum))
        raise ValueError('{0} must be between {1} and {2}.'.format(label, minimum, maximum))
    return number


def build_token_values(row, specs):
    """Map chooser labels and identity keys to plain values without name guesses.

    Duplicate display names map to a tuple, even when the values happen to be
    equal. Their disambiguated chooser labels remain valid individual tokens.
    """
    params = row.get('params', {})
    result = dict(params)
    by_name = {}
    for spec in specs:
        key = spec['key']
        value = params.get(key, '')
        result[key] = value
        result[spec.get('label', spec['name'])] = value
        by_name.setdefault(spec['name'], []).append(value)
    for name, values in by_name.items():
        result[name] = values[0] if len(values) == 1 else tuple(values)
    # A display label can itself look like an identity token. Identity keys
    # always win over labels, including such same-name collisions.
    for key, value in params.items():
        result[key] = value
    return result


def render_tokens(template, row, index=0, start=1, step=1, pad=0):
    """Render literals and {Sheet Number}, {Sheet Name}, {#}, {any parameter}.

    Arbitrary parameter names must be present in row['token_values']; callers
    build that map from parameter identity descriptors. Identity tokens such as
    {guid:...} can also read row['params'] directly. Date/Project tokens are
    explicitly supplied in token_values; rendering never reads the wall clock.
    Unknown, ambiguous or malformed tokens raise ValueError for live previews.
    """
    template = _text(template)
    if '{' in TOKEN_PATTERN.sub('', template) or '}' in TOKEN_PATTERN.sub('', template):
        raise ValueError('A token has an unmatched or empty brace.')
    values = row.get('token_values', {})
    params = row.get('params', {})
    counter = None
    if any(match.group(1).strip() == '#' for match in TOKEN_PATTERN.finditer(template)):
        index = _whole_number(index, 'Counter index', 0)
        start = _whole_number(start, 'Counter start')
        step = _whole_number(step, 'Counter step')
        pad = _whole_number(pad, 'Counter padding', 0, 32)
        counter = _text(start + index*step).zfill(pad)

    def resolve(match):
        token = match.group(1).strip()
        if token in ('Sheet Number', 'Number'):
            return _text(row.get('number'))
        if token in ('Sheet Name', 'Name'):
            return _text(row.get('name'))
        if token == '#':
            return counter
        if token in values:
            value = values[token]
        elif token.startswith(('builtin:', 'guid:', 'parameter:')) and token in params:
            value = params[token]
        else:
            raise ValueError('Unknown token {{{0}}}.'.format(token))
        if isinstance(value, (tuple, list, dict)):
            raise ValueError('Ambiguous token {{{0}}}; use its labelled parameter identity.'.format(token))
        return _text(value)
    return TOKEN_PATTERN.sub(resolve, template)


def modify_names(rows, target, mode, options):
    """Build ordered preview rows; never mutate the supplied rows or values.

    Modes: find_replace (find/replace/case_sensitive), prefix_suffix
    (prefix/suffix), tokens (template/start/step/pad). Conflict validation is
    separate because it needs ALL sheets, including unticked placeholders.
    """
    if target not in ('number', 'name'):
        raise ValueError('Target must be number or name.')
    if mode not in ('find_replace', 'prefix_suffix', 'tokens'):
        raise ValueError('Unknown name modification mode.')
    options = options or {}
    preview = []
    for index, row in enumerate(rows):
        old = _text(row.get(target))
        new, error = old, ''
        try:
            if mode == 'find_replace':
                find, replacement = _text(options.get('find')), _text(options.get('replace'))
                if find:
                    if options.get('case_sensitive', False):
                        new = old.replace(find, replacement)
                    else:
                        # A lambda avoids interpreting backslashes/group syntax
                        # copied from literal user input as regex replacement.
                        new = re.sub(re.escape(find), lambda match: replacement, old, flags=re.IGNORECASE)
            elif mode == 'prefix_suffix':
                new = _text(options.get('prefix')) + old + _text(options.get('suffix'))
            else:
                new = render_tokens(options.get('template'), row, index,
                                    options.get('start', 1), options.get('step', 1), options.get('pad', 0))
            error = revit_name_error(new, allow_blank=target == 'name',
                                    field='Sheet number' if target == 'number' else 'Sheet name')
        except (ValueError, TypeError, OverflowError) as ex:
            error = _text(ex)
        preview.append({'id': row['id'], 'old': old, 'new': new, 'error': error})
    return preview


def sanitize_filename(value, replacement='_'):
    """Return one Windows filename component; full path/collisions are P2.

    This policy is explicit and never used while authoring Revit names.
    Empty and reserved stems get a visible safe prefix; callers still plan and
    validate every full output path before writing any export.
    """
    replacement = _text(replacement)
    if (not replacement or replacement != replacement.rstrip(' .') or
            any(c in WINDOWS_FORBIDDEN or unicodedata.category(c) == 'Cc' for c in replacement)):
        raise ValueError('Filename replacement must contain safe visible characters.')
    result = u''.join(replacement if c in WINDOWS_FORBIDDEN or unicodedata.category(c) == 'Cc' else c
                      for c in _text(value)).rstrip(' .')
    if not result:
        result = replacement
    if result.split('.', 1)[0].upper() in WINDOWS_RESERVED:
        result = replacement + result
    return result
