# -*- coding: utf-8 -*-
"""Pure panel-role and tower-token recognition for Panel Load Bridge.

Also holds the user's remembered kind overrides ({"<family> : <type>":
"<kind>"} in %APPDATA%\\Bainona\\panel_load_bridge_kinds.json). Nothing here
touches the Revit API, so it runs under CPython for the offline tests.
"""

import io
import json
import os
import re


# Precedence: the first role whose token is found wins, type name before
# family name. SMDP before MDP (SMDB contains no MDB token, but a name can
# carry both), BUSBAR and DS before DP so "BUSDUCT ... DB" or "D.S ... DB"
# is never taken for a distribution board.
_ROLE_TOKENS = (
    ('SMDP', ('SMDP', 'SMDB')),
    ('MDP', ('MDP', 'MDB', 'MSMDB', 'EMDB')),
    ('BUSBAR', ('BUSBAR', 'BUS BAR', 'BUSDUCT', 'BUSWAY', 'TAPOFF',
                'TAP-OFF', 'TAP OFF', 'BB')),
    ('DS', ('D.S', 'DS', 'ISOLATOR', 'ISO')),
    ('DP', ('DP', 'DB')),
)
_TOWER_RE = re.compile(r'T[0-9]{1,3}', re.IGNORECASE)

# What the grid's Kind dropdown offers, and the role each choice stands for.
KIND_CHOICES = ('SMDP', 'DP', 'D.S', 'Busbar', 'Ignore')
_CHOICE_TO_ROLE = {
    'SMDP': 'SMDP',
    'DP': 'DP',
    'D.S': 'DS',
    'Busbar': 'BUSBAR',
    'Ignore': 'IGNORE',
}
ROLE_LABELS = {
    'SMDP': 'SMDP',
    'MDP': 'MDP',
    'DP': 'DP',
    'DS': 'D.S',
    'BUSBAR': 'Busbar',
}

OVERRIDES_FILE = 'panel_load_bridge_kinds.json'


def _bounded_token(text, token):
    """Find token without an adjacent Unicode letter."""
    upper_token = token.upper()
    last_start = len(text) - len(token)
    for index in range(last_start + 1):
        if text[index:index + len(token)].upper() != upper_token:
            continue
        end = index + len(upper_token)
        before_ok = index == 0 or not text[index - 1].isalpha()
        after_ok = end == len(text) or not text[end].isalpha()
        if before_ok and after_ok:
            return True
    return False


def role_from_names(family_name, type_name):
    """Return SMDP, MDP, BUSBAR, DS, DP, or None; type name takes precedence."""
    for name in (type_name, family_name):
        if name is None:
            continue
        try:
            name = name.strip()
        except Exception:
            continue
        if not name:
            continue
        for role, tokens in _ROLE_TOKENS:
            for token in tokens:
                if _bounded_token(name, token):
                    return role
    return None


def role_from_choice(choice):
    """The role a Kind dropdown choice stands for (IGNORE for Ignore), or None."""
    if choice is None:
        return None
    return _CHOICE_TO_ROLE.get(u'{0}'.format(choice).strip())


def kind_key(family_name, type_name):
    """The override map key: "<family> : <type>"."""
    return u'{0} : {1}'.format((family_name or u'').strip(),
                               (type_name or u'').strip())


def role_with_override(family_name, type_name, overrides):
    """The saved choice for this family : type if any, else the name guess.

    Returns SMDP, MDP, BUSBAR, DS, DP, IGNORE, or None.
    """
    if overrides:
        saved = overrides.get(kind_key(family_name, type_name))
        role = role_from_choice(saved)
        if role is not None:
            return role
    return role_from_names(family_name, type_name)


def final_kind(role, is_equipment, is_fixture):
    """Apply the category rule to a role.

    Busbar only from Electrical Equipment; D.S from Electrical Fixtures or
    Equipment; a fixture that is not a D.S is never offered (returns None).
    IGNORE stays IGNORE so the caller can count it.
    """
    if role is None:
        return None
    if role == 'IGNORE':
        return 'IGNORE'
    if is_equipment:
        return role
    if is_fixture and role == 'DS':
        return 'DS'
    return None


def default_overrides_path():
    base = os.environ.get('APPDATA') or os.path.expanduser('~')
    return os.path.join(base, 'Bainona', OVERRIDES_FILE)


def load_kind_overrides(path=None, log=None):
    """{"<family> : <type>": "<choice>"}; empty on a missing or bad file.

    A read error is passed to log(message) and an empty map returned.
    """
    path = path or default_overrides_path()
    if not os.path.isfile(path):
        return {}
    try:
        with io.open(path, 'r', encoding='utf-8') as handle:
            data = json.load(handle)
    except Exception as ex:
        if log is not None:
            log(u'Kind overrides could not be read from {0}: {1}'.format(
                path, ex))
        return {}
    if not isinstance(data, dict):
        if log is not None:
            log(u'Kind overrides in {0} are not a map; ignored'.format(path))
        return {}
    out = {}
    for key, value in data.items():
        if role_from_choice(value) is not None:
            out[u'{0}'.format(key)] = u'{0}'.format(value)
    return out


def save_kind_overrides(updates, path=None, log=None):
    """Merge updates into the saved map and write it. Returns True on success.

    The folder is created when missing. A write error goes to log(message).
    """
    path = path or default_overrides_path()
    current = load_kind_overrides(path, log)
    for key, value in (updates or {}).items():
        if role_from_choice(value) is not None:
            current[u'{0}'.format(key)] = u'{0}'.format(value)
    try:
        folder = os.path.dirname(path)
        if folder and not os.path.isdir(folder):
            os.makedirs(folder)
        text = json.dumps(current, indent=2, sort_keys=True,
                          ensure_ascii=False)
        if not isinstance(text, type(u'')):
            text = text.decode('utf-8')
        with io.open(path, 'w', encoding='utf-8') as handle:
            handle.write(text)
        return True
    except Exception as ex:
        if log is not None:
            log(u'Kind overrides could not be saved to {0}: {1}'.format(
                path, ex))
        return False


def tower_code(text):
    """Return the first bounded T plus one-to-three ASCII digits token."""
    if text is None:
        return None
    try:
        text = text.strip()
    except Exception:
        return None
    for match in _TOWER_RE.finditer(text):
        start, end = match.span()
        before_ok = start == 0 or not text[start - 1].isalnum()
        after_ok = end == len(text) or not text[end].isalnum()
        if before_ok and after_ok:
            return match.group(0).upper()
    return None
