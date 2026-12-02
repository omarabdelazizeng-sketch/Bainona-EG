# -*- coding: utf-8 -*-
"""Pure panel-role and tower-token recognition for Panel Load Bridge."""

import re


_ROLE_TOKENS = (
    ('SMDP', ('SMDP', 'SMDB')),
    ('MDP', ('MDP', 'MDB', 'MSMDB', 'EMDB')),
    ('DP', ('DP', 'DB')),
)
_TOWER_RE = re.compile(r'T[0-9]{1,3}', re.IGNORECASE)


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
    """Return SMDP, MDP, DP, or None; type name takes precedence."""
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
