# -*- coding: utf-8 -*-
"""Model Health -- office standards: thresholds, weights, worksets, score levels.

Pure Python: no Revit API, no WPF.

Where the values come from (first found wins):
  1. a SHARED standards file (e.g. on the office server) chosen in Settings;
     a copy is kept on this PC for when the server is offline;
  2. %APPDATA%\\Bainona\\health\\standards.ini on this PC;
  3. the built-in defaults (BEC office values).
A file with wrong values falls back to the defaults.

File format (one key per line, lists separated by |):
    datum_workset=Shared Levels and Grids
    check.F1=150;300;3      (pass;warn;weight)
    check.F2=1              (yes / no checks: weight only)
"""

import io
import json
import os

from bainona import health_defs as hd

LOWER = 'lower'      # smaller is better: v <= pass -> Pass, v <= warn -> Warn, else Fail
HIGHER = 'higher'    # bigger is better:  v >= pass -> Pass, v >= warn -> Warn, else Fail
FIXED = 'fixed'      # yes / no check: status decided in the scanner, only the weight is editable

MAX_ELEMENTS_PER_CHECK = 2000
MAX_DETAIL_ROWS = 3000

_EPS = 1e-9


def num(v):
    """150.0 -> '150', 12.5 -> '12.5' (C# format '0.###')."""
    try:
        s = '%.3f' % float(v)
    except Exception:
        return u'%s' % v
    if '.' in s:
        s = s.rstrip('0').rstrip('.')
    if s in ('-0', ''):
        s = '0'
    return s


class CheckRule(object):
    def __init__(self, cid, kind, pass_value, warn_value, pct=False, weight=1):
        self.id = cid
        self.kind = kind
        self.pass_value = float(pass_value)
        self.warn_value = float(warn_value)
        self.pct = pct
        self.weight = int(weight)

    def clone(self):
        return CheckRule(self.id, self.kind, self.pass_value, self.warn_value, self.pct, self.weight)


def _r(cid, kind, p, w, pct=False):
    return (cid, kind, p, w, pct)


_DEFAULT_RULES = [
    _r('F1', LOWER, 200, 300), _r('F2', FIXED, 0, 0), _r('F3', FIXED, 0, 0),
    _r('W1', LOWER, 100, 500), _r('W2', LOWER, 25, 100), _r('W3', LOWER, 0, 25), _r('W4', LOWER, 0, 25),
    _r('R1', LOWER, 0, 20), _r('R2', LOWER, 0, 10), _r('R3', LOWER, 0, 20),
    _r('L1', FIXED, 0, 0), _r('L2', FIXED, 0, 0), _r('L3', HIGHER, 100, 80, True),
    _r('L4', LOWER, 0, 2), _r('L5', LOWER, 0, 5), _r('L6', LOWER, 0, 2), _r('L7', LOWER, 0, 2),
    _r('D1', FIXED, 0, 0), _r('D2', HIGHER, 100, 90, True), _r('D3', FIXED, 0, 0),
    _r('D4', LOWER, 10, 300), _r('D5', LOWER, 3, 12),
    _r('V1', LOWER, 10, 30, True), _r('V2', LOWER, 10, 30), _r('V3', LOWER, 10, 40), _r('V4', LOWER, 10, 30),
    _r('G1', LOWER, 5, 20), _r('G2', LOWER, 10, 30), _r('G3', LOWER, 5, 20), _r('G4', FIXED, 0, 0),
    _r('G5', LOWER, 0, 5), _r('G6', LOWER, 5, 20, True),
    _r('C1', LOWER, 50, 300), _r('C2', LOWER, 20, 100), _r('C3', LOWER, 50, 300),
    _r('C4', LOWER, 20, 120), _r('C5', LOWER, 5, 25), _r('C6', LOWER, 2000, 15000),
]


def _split_list(value):
    return [x.strip() for x in (value or u'').split('|') if x.strip()]


class StandardsData(object):
    """One set of office standards (what the Standards page edits, what a .ini holds)."""

    def __init__(self):
        self.datum_workset = u''
        self.scope_box_workset = u''
        self.link_prefixes = []
        self.link_names = []
        self.cad_link_workset = u''
        self.good_min = 80
        self.watch_min = 65
        self.rules = {}

    # ------------------------------------------------------------ defaults
    @staticmethod
    def defaults():
        s = StandardsData()
        s.datum_workset = u'Shared Levels and Grids'
        s.scope_box_workset = u'BEC-AR-SCOPE BOXES & REFERENCE PLANS'
        s.link_prefixes = [u'X-', u'X-LINK']
        s.link_names = []
        s.cad_link_workset = u'X-LINK-CAD'
        s.good_min = 80
        s.watch_min = 65
        for cid, kind, p, w, pct in _DEFAULT_RULES:
            d = hd.get(cid)
            s.rules[cid] = CheckRule(cid, kind, p, w, pct, d.def_weight if d else 1)
        return s

    def clone(self):
        s = StandardsData()
        s.datum_workset = self.datum_workset
        s.scope_box_workset = self.scope_box_workset
        s.link_prefixes = list(self.link_prefixes)
        s.link_names = list(self.link_names)
        s.cad_link_workset = self.cad_link_workset
        s.good_min = self.good_min
        s.watch_min = self.watch_min
        s.rules = dict((k, v.clone()) for k, v in self.rules.items())
        return s

    def rule(self, cid):
        return self.rules.get(cid)

    def weight(self, cid):
        r = self.rule(cid)
        if r is not None:
            return r.weight
        d = hd.get(cid)
        return d.def_weight if d else 1

    # ------------------------------------------------------------ texts
    def pass_text(self, cid):
        """'<= 150', '0', '100%', '>= 80%' ... (style of the original table)."""
        r = self.rule(cid)
        if r is None or r.kind == FIXED:
            d = hd.get(cid)
            return d.def_pass if d else u''
        pc = u'%' if r.pct else u''
        if r.kind == LOWER:
            return u'0' if r.pass_value == 0 else u'<= ' + num(r.pass_value) + pc
        if r.pct and r.pass_value >= 100:
            return u'100%'
        return u'>= ' + num(r.pass_value) + pc

    def warn_text(self, cid):
        r = self.rule(cid)
        if r is None or r.kind == FIXED:
            d = hd.get(cid)
            return d.def_warn if d else u''
        pc = u'%' if r.pct else u''
        return (u'<= ' if r.kind == LOWER else u'>= ') + num(r.warn_value) + pc

    # ------------------------------------------------------------ rate
    def rate(self, cid, value):
        """Pass / Warn / Fail of a number check with these thresholds."""
        r = self.rule(cid)
        if r is None:
            return hd.NA
        v = float(value)
        if r.kind == HIGHER:
            if v >= r.pass_value - _EPS:
                return hd.PASS
            if v >= r.warn_value - _EPS:
                return hd.WARN
            return hd.FAIL
        if v <= r.pass_value + _EPS:
            return hd.PASS
        if v <= r.warn_value + _EPS:
            return hd.WARN
        return hd.FAIL

    def is_link_workset(self, name):
        if not name:
            return False
        n = name.strip().lower()
        for p in self.link_prefixes:
            if p and n.startswith(p.lower()):
                return True
        for p in self.link_names:
            if p and n == p.strip().lower():
                return True
        return False

    # ------------------------------------------------------------ validate
    def problems(self):
        """Empty list = fine."""
        p = []
        if not (self.datum_workset or u'').strip():
            p.append('The datum workset name is empty.')
        if not (self.scope_box_workset or u'').strip():
            p.append('The scope-box workset name is empty.')
        if not self.link_prefixes and not self.link_names:
            p.append('Give at least one link workset prefix or name.')
        if not (self.cad_link_workset or u'').strip():
            p.append('The CAD-link workset name is empty.')
        if self.good_min < 1 or self.good_min > 100 or self.watch_min < 1 or self.watch_min >= self.good_min:
            p.append("Score levels: 'Needs follow-up' must be lower than 'Good' (1 - 100).")
        for cid in hd.CHECK_IDS:
            r = self.rule(cid)
            if r is None:
                continue
            if r.weight < 1 or r.weight > 5:
                p.append(cid + ': weight must be 1 - 5.')
            if r.kind == FIXED:
                continue
            if r.pass_value < 0 or r.warn_value < 0:
                p.append(cid + ": values can't be negative.")
            elif r.pct and (r.pass_value > 100 or r.warn_value > 100):
                p.append(cid + ": a percentage can't be over 100.")
            elif r.kind == LOWER and r.warn_value < r.pass_value:
                p.append(cid + ': Warn must be >= Pass.')
            elif r.kind == HIGHER and r.warn_value > r.pass_value:
                p.append(cid + ': Warn must be <= Pass.')
        return p

    # ------------------------------------------------------------ file
    @staticmethod
    def parse(text):
        """Reads standards text on top of the defaults (missing keys keep the default)."""
        s = StandardsData.defaults()
        for raw in (text or u'').splitlines():
            line = raw.strip()
            if not line or line[0] in '#;[':
                continue
            i = line.find('=')
            if i <= 0:
                continue
            k = line[:i].strip().lower()
            v = line[i + 1:].strip()
            if k == 'datum_workset':
                s.datum_workset = v
            elif k == 'scope_box_workset':
                s.scope_box_workset = v
            elif k == 'link_prefixes':
                s.link_prefixes = _split_list(v)
            elif k == 'link_names':
                s.link_names = _split_list(v)
            elif k == 'cad_link_workset':
                s.cad_link_workset = v
            elif k == 'good_min':
                try:
                    s.good_min = int(v)
                except ValueError:
                    pass
            elif k == 'watch_min':
                try:
                    s.watch_min = int(v)
                except ValueError:
                    pass
            elif k.startswith('check.'):
                r = s.rule(k[6:].upper())
                if r is None:
                    continue
                parts = [x.strip() for x in v.split(';')]
                if r.kind == FIXED:
                    wt = parts[-1]
                else:
                    wt = parts[2] if len(parts) >= 3 else None
                    if len(parts) >= 2:
                        try:
                            r.pass_value = float(parts[0])
                        except ValueError:
                            pass
                        try:
                            r.warn_value = float(parts[1])
                        except ValueError:
                            pass
                if wt is not None:
                    try:
                        r.weight = int(wt)
                    except ValueError:
                        pass
        return s

    @staticmethod
    def read(path):
        with io.open(path, 'r', encoding='utf-8-sig') as f:
            return StandardsData.parse(f.read())

    def text(self):
        lines = [
            u'# Bainona Model Health - office standards',
            u'# Edit from Model Health > Settings > Standards. Lists are separated with |',
            u'datum_workset=' + self.datum_workset,
            u'scope_box_workset=' + self.scope_box_workset,
            u'link_prefixes=' + u'|'.join(self.link_prefixes),
            u'link_names=' + u'|'.join(self.link_names),
            u'cad_link_workset=' + self.cad_link_workset,
            u'good_min=%d' % self.good_min,
            u'watch_min=%d' % self.watch_min,
            u'# check.<id> = pass ; warn ; weight    (yes / no checks: check.<id> = weight)',
        ]
        for cid in hd.CHECK_IDS:
            r = self.rule(cid)
            if r is None:
                continue
            if r.kind == FIXED:
                lines.append(u'check.%s=%d' % (cid, r.weight))
            else:
                lines.append(u'check.%s=%s;%s;%d' % (cid, num(r.pass_value), num(r.warn_value), r.weight))
        return u'\r\n'.join(lines) + u'\r\n'

    def write(self, path):
        folder = os.path.dirname(path)
        if folder and not os.path.isdir(folder):
            os.makedirs(folder)
        with io.open(path, 'w', encoding='utf-8', newline='') as f:
            f.write(self.text())

    def signature(self):
        """Short fingerprint of every value (comments are not part of it)."""
        body = u'\n'.join(l.strip().lower() for l in self.text().split(u'\r\n') if not l.startswith(u'#'))
        return _sha12(body)


def _sha12(text):
    data = text.encode('utf-8')
    try:
        import hashlib
        return hashlib.sha256(data).hexdigest()[:12]
    except Exception:
        pass
    # IronPython without hashlib: .NET SHA256
    from System.Security.Cryptography import SHA256
    from System.Text import Encoding
    h = SHA256.Create().ComputeHash(Encoding.UTF8.GetBytes(text))
    return ''.join('%02x' % int(b) for b in list(h)[:6])


# =============================================================================
# THE STANDARDS IN USE
# =============================================================================

def data_root():
    """%APPDATA%\\Bainona\\health (override with BAINONA_HEALTH_ROOT for tests)."""
    override = os.environ.get('BAINONA_HEALTH_ROOT')
    if override:
        return override
    return os.path.join(os.environ.get('APPDATA', ''), 'Bainona', 'health')


def local_file():
    return os.path.join(data_root(), 'standards.ini')


def _config_file():
    return os.path.join(data_root(), 'config.json')


def _read_config():
    try:
        with io.open(_config_file(), 'r', encoding='utf-8') as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _write_config(data):
    path = _config_file()
    folder = os.path.dirname(path)
    if not os.path.isdir(folder):
        os.makedirs(folder)
    text = json.dumps(data, indent=2)
    with io.open(path, 'w', encoding='utf-8') as f:
        f.write(u'%s' % text)


def shared_file():
    """Shared standards file (empty = this PC only)."""
    return (u'%s' % (_read_config().get('shared_standards') or u'')).strip()


def set_shared_file(path):
    data = _read_config()
    data['shared_standards'] = (path or u'').strip()
    _write_config(data)


class _State(object):
    current = None
    loaded_from = None      # file the values came from (None = defaults)
    load_note = None        # English note when the shared file could not be used
    default_sig = None


def default_signature():
    if _State.default_sig is None:
        _State.default_sig = StandardsData.defaults().signature()
    return _State.default_sig


def load():
    """Read the standards again: shared file, then this PC, then the defaults."""
    s = None
    _State.load_note = None
    _State.loaded_from = None
    shared = shared_file()
    if shared:
        try:
            if os.path.isfile(shared):
                s = StandardsData.read(shared)
                _State.loaded_from = shared
                try:
                    s.write(local_file())          # offline copy for when the server is not reachable
                except Exception:
                    pass
            else:
                _State.load_note = 'Shared standards file not found - using the copy on this PC.'
        except Exception:
            _State.load_note = "Shared standards file can't be read - using the copy on this PC."
            s = None
    if s is None:
        try:
            if os.path.isfile(local_file()):
                s = StandardsData.read(local_file())
                _State.loaded_from = local_file()
        except Exception:
            s = None
    if s is None or s.problems():
        if s is not None:
            _State.load_note = 'The standards file has wrong values - the default standards are used.'
        s = StandardsData.defaults()
        _State.loaded_from = None
    _State.current = s
    return s


def current():
    if _State.current is None:
        load()
    return _State.current


def loaded_from():
    current()
    return _State.loaded_from


def load_note():
    current()
    return _State.load_note


def save(std, shared_path):
    """Save to the shared file (when one is given) and to this PC, then use them.
    Raises when the shared folder is not writable -- nothing changes then."""
    shared = (shared_path or u'').strip()
    if shared:
        std.write(shared)
    std.write(local_file())
    set_shared_file(shared)
    return load()


def is_default(sig=None):
    return (sig or current().signature()) == default_signature()


def same(a, b):
    """Workset names: trimmed, ignore case."""
    return (a or u'').strip().lower() == (b or u'').strip().lower()
