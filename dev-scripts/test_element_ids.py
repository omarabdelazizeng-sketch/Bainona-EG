# -*- coding: utf-8 -*-
"""Offline tests for ElementId compatibility helpers (bainona.ids).

Runs in standard CPython 3 or IronPython 2.7 (no Revit needed):
    python dev-scripts/test_element_ids.py
"""

from __future__ import print_function

import io
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
LIB = os.path.join(HERE, '..', 'Bainona-EG.extension', 'lib')
sys.path.insert(0, os.path.abspath(LIB))

from bainona.ids import (  # noqa: E402
    id_int,
    make_id,
    is_invalid,
    cat_id_equals,
    INVALID_INT,
)

_failures = []
_passes = [0]


def check(label, condition, detail=''):
    if condition:
        _passes[0] += 1
    else:
        msg = '{0}{1}'.format(label, ('  --  ' + str(detail)) if detail else '')
        _failures.append(msg)


# =============================================================================
# STUB CLASSES FOR REVIT API SIMULATION
# =============================================================================

class FakeElementId2026(object):
    """Simulates Revit 2026 64-bit ElementId (Value only, no IntegerValue)."""
    _is_64bit = True

    def __init__(self, val):
        self.Value = int(val)

    def __repr__(self):
        return '<FakeElementId2026 Value={0}>'.format(self.Value)


class FakeElementId2022(object):
    """Simulates Revit 2022-2023 32-bit ElementId (IntegerValue only)."""
    def __init__(self, val):
        self.IntegerValue = int(val)

    def __repr__(self):
        return '<FakeElementId2022 IntegerValue={0}>'.format(self.IntegerValue)


class FakeElementIdTransition(object):
    """Simulates Revit 2024-2025 ElementId (both Value and IntegerValue present)."""
    def __init__(self, val):
        self.Value = int(val)
        self.IntegerValue = int(val)


class FakeCategory(object):
    """Simulates Revit Category with .Id property."""
    def __init__(self, eid):
        self.Id = eid


class FakeDotNetEnum(object):
    """Simulates .NET Enum with value__ field."""
    def __init__(self, val):
        self.value__ = int(val)


# =============================================================================
# TEST 1: id_int
# =============================================================================

# Object with Value (Revit 2026 64-bit)
id_64 = FakeElementId2026(100500123456)
check('id_int reads Value on 64-bit ElementId', id_int(id_64) == 100500123456)

# Object with only IntegerValue (Revit 2022-2023 32-bit)
id_32 = FakeElementId2022(456789)
check('id_int reads IntegerValue on 32-bit ElementId', id_int(id_32) == 456789)

# Object with both Value and IntegerValue prefers Value
id_trans = FakeElementIdTransition(777)
check('id_int on transition object returns Value', id_int(id_trans) == 777)

# None returns None
check('id_int(None) is None', id_int(None) is None)

# Plain int or long passthrough
check('id_int on plain int passthrough', id_int(12345) == 12345)

# Unsupported object returns None
check('id_int on unsupported object returns None', id_int('not an id') is None)


# =============================================================================
# TEST 2: make_id round-trip
# =============================================================================

# make_id with None returns None
check('make_id(None) is None', make_id(None) is None)

# Round-trip with 32-bit fake ElementId
obj_32 = make_id(12345, FakeElementId2022)
check('make_id creates 32-bit fake ElementId', isinstance(obj_32, FakeElementId2022))
check('make_id 32-bit round-trip value', id_int(obj_32) == 12345)

# Round-trip with string digits
obj_32_str = make_id('987654', FakeElementId2022)
check('make_id accepts string digits', id_int(obj_32_str) == 987654)

# Round-trip with 64-bit fake ElementId
obj_64 = make_id(999888777666, FakeElementId2026)
check('make_id creates 64-bit fake ElementId', isinstance(obj_64, FakeElementId2026))
check('make_id 64-bit round-trip value', id_int(obj_64) == 999888777666)

# Invalid input raises ValueError
try:
    make_id('invalid_number', FakeElementId2022)
    check('make_id invalid string raises ValueError', False, 'expected ValueError')
except ValueError:
    check('make_id invalid string raises ValueError', True)


# =============================================================================
# TEST 3: is_invalid
# =============================================================================

check('is_invalid(None) is True', is_invalid(None) is True)
check('is_invalid(INVALID_INT) is True', is_invalid(INVALID_INT) is True)
check('is_invalid(-1) is True', is_invalid(-1) is True)
check('is_invalid on fake invalid 32-bit id is True', is_invalid(FakeElementId2022(-1)) is True)
check('is_invalid on fake invalid 64-bit id is True', is_invalid(FakeElementId2026(-1)) is True)
check('is_invalid on valid 32-bit id is False', is_invalid(FakeElementId2022(123)) is False)
check('is_invalid on valid 64-bit id is False', is_invalid(FakeElementId2026(123456789)) is False)
check('is_invalid on valid int is False', is_invalid(123) is False)


# =============================================================================
# TEST 4: cat_id_equals
# =============================================================================

ost_stairs = -2000120
stair_eid = FakeElementId2026(ost_stairs)
stair_cat = FakeCategory(stair_eid)
other_eid = FakeElementId2026(-2000011)

check('cat_id_equals with matching ElementId and int',
      cat_id_equals(stair_eid, ost_stairs) is True)
check('cat_id_equals with Category and int',
      cat_id_equals(stair_cat, ost_stairs) is True)
check('cat_id_equals with matching ElementId and .NET enum stub',
      cat_id_equals(stair_eid, FakeDotNetEnum(ost_stairs)) is True)
check('cat_id_equals with different Category is False',
      cat_id_equals(other_eid, ost_stairs) is False)
check('cat_id_equals with None eid is False',
      cat_id_equals(None, ost_stairs) is False)
check('cat_id_equals with None category is False',
      cat_id_equals(stair_eid, None) is False)
check('cat_id_equals with invalid eid is False',
      cat_id_equals(FakeElementId2026(-1), ost_stairs) is False)


# =============================================================================
# TEST 5: REPO SCAN FOR ILLEGAL .IntegerValue USES
# =============================================================================

EXTENSION_DIR = os.path.abspath(os.path.join(HERE, '..', 'Bainona-EG.extension'))
pattern_iv = re.compile(r'\.IntegerValue\b')
# Worksets.panel is imported unchanged from its author's source, so its lines
# carry no '# workset id' marker. There `ws` / `w` is always a Workset (or its
# WorksetId, which only has IntegerValue), and bws_common.eid_int falls back to
# IntegerValue after trying Value. Anything else in it is still reported.
WORKSETS_LIB = os.path.join('Bainona.tab', 'Worksets.panel', 'lib')
pattern_ws_id = re.compile(r'\bws?(\.Id)?\.IntegerValue\b')


def allowed_in_worksets_panel(relpath, line):
    if os.path.dirname(relpath) != WORKSETS_LIB:
        return False
    if os.path.basename(relpath) == 'bws_common.py' and line.strip() == 'return int(eid.IntegerValue)':
        return True
    return not pattern_iv.search(pattern_ws_id.sub('', line))


violations = []
for root, dirs, files in os.walk(EXTENSION_DIR):
    for f in files:
        if not f.endswith('.py'):
            continue
        filepath = os.path.join(root, f)
        relpath = os.path.relpath(filepath, EXTENSION_DIR)
        with io.open(filepath, 'r', encoding='utf-8', errors='replace') as fp:
            for idx, line in enumerate(fp, 1):
                if pattern_iv.search(line):
                    lower = line.lower()
                    if 'workset' in lower or '# workset id' in lower:
                        continue
                    if allowed_in_worksets_panel(relpath, line):
                        continue
                    violations.append('{0}:{1}: {2}'.format(relpath, idx, line.strip()))

check('no unauthorized .IntegerValue usage in Bainona-EG.extension',
      len(violations) == 0,
      detail='\n'.join(violations) if violations else '')


# =============================================================================
# SUMMARY & EXIT
# =============================================================================

def main():
    if _failures:
        print('FAIL ({0} errors):'.format(len(_failures)))
        for f in _failures:
            print('  - {0}'.format(f))
        return 1

    print('PASS ({0} checks)'.format(_passes[0]))
    return 0


if __name__ == '__main__':
    sys.exit(main())
