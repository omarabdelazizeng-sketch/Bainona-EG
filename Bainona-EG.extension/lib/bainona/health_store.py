# -*- coding: utf-8 -*-
"""Model Health -- per-model scan settings and scan history.

Pure Python: no Revit API, no WPF.

    %APPDATA%\\Bainona\\health\\<model>\\scan_settings.ini      exclude=F2,R1,R2,R3
                                                             approved_empty_worksets=A|B
    %APPDATA%\\Bainona\\health\\<model>\\scan_yyyyMMdd_HHmmss.json
    %APPDATA%\\Bainona\\health\\<model>\\trend.csv               cache for the history chart

<model> = central file name without extension when workshared, else the title.
"""

import io
import json
import os
import re

from bainona import health_defs as hd
from bainona import health_standards as hs

_BAD_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def clean(name):
    s = _BAD_CHARS.sub(u'_', name or u'Model').strip().rstrip('.')
    return s or u'Model'


def root():
    return hs.data_root()


def folder(model):
    return os.path.join(root(), clean(model))


def _ensure(path):
    if not os.path.isdir(path):
        os.makedirs(path)


# =============================================================================
# SCAN SETTINGS (per model)
# =============================================================================

def options_file(model):
    return os.path.join(folder(model), 'scan_settings.ini')


def options_exist(model):
    """False until the scan settings of this model were saved once (first scan asks first)."""
    return os.path.isfile(options_file(model))


def _option_lines(model):
    """{key: value} of the scan settings file (keys lower case)."""
    out = {}
    try:
        path = options_file(model)
        if not os.path.isfile(path):
            return out
        with io.open(path, 'r', encoding='utf-8-sig') as f:
            for line in f.read().splitlines():
                i = line.find('=')
                if i <= 0 or line.lstrip().startswith('#'):
                    continue
                out[line[:i].strip().lower()] = line[i + 1:].strip()
    except Exception:
        pass
    return out


def excluded(model):
    out = set()
    for cid in re.split(r'[,; ]+', _option_lines(model).get('exclude', u'')):
        cid = cid.strip().upper()
        if cid and hd.get(cid) is not None:
            out.add(cid)
    return out


def approved_worksets(model):
    """Empty worksets this model keeps on purpose (D5 does not count them)."""
    return [x.strip() for x in _option_lines(model).get('approved_empty_worksets', u'').split(u'|') if x.strip()]


def _write_options(model, excluded_ids, approved):
    _ensure(folder(model))
    ids = [cid for cid in hd.CHECK_IDS if cid in set(excluded_ids)]
    names = []
    for n in approved or []:
        n = (n or u'').strip()
        if n and not any(hs.same(n, x) for x in names):
            names.append(n)
    with io.open(options_file(model), 'w', encoding='utf-8', newline='') as f:
        f.write(u'# Bainona Model Health - scan settings for %s\r\nexclude=%s\r\napproved_empty_worksets=%s\r\n'
                % (model, u','.join(ids), u'|'.join(names)))


def save_options(model, excluded_ids):
    """Saves what to check; the approved empty worksets are kept."""
    _write_options(model, excluded_ids, approved_worksets(model))


def save_approved(model, names):
    """Saves the approved empty worksets; what to check is kept."""
    _write_options(model, excluded(model), names)


# =============================================================================
# SCAN RESULTS
# =============================================================================

def compact_date(scan_date):
    """'2026-12-14 10:05:33' -> '20261214_100533'."""
    d = (scan_date or u'').strip()
    return d[0:4] + d[5:7] + d[8:10] + u'_' + d[11:13] + d[14:16] + d[17:19]


def file_name(result):
    return u'scan_' + compact_date(result.get('scan_date')) + u'.json'


def normalize(r):
    """Fill missing keys so old / partial files never break the window."""
    r.setdefault('model_name', u'Model')
    r.setdefault('model_path', u'')
    r.setdefault('revit_version', u'')
    r.setdefault('tool_version', u'')
    r.setdefault('scan_date', u'')
    r.setdefault('duration_sec', 0)
    r.setdefault('workshared', False)
    r.setdefault('score', 0)
    r.setdefault('checks', [])
    r.setdefault('sections', [])
    r.setdefault('cancelled', False)
    r.setdefault('excluded_ids', [])
    r.setdefault('standards', u'')
    r.setdefault('standards_file', u'')
    for c in r['checks']:
        c.setdefault('elements', [])
        c.setdefault('element_count', 0)
        c.setdefault('note', u'')
        c.setdefault('value', u'-')
        c.setdefault('number', 0)
        c.setdefault('weight', 0)
        c.setdefault('pass_text', u'')
        c.setdefault('warn_text', u'')
        c.setdefault('name', hd.check_name(c.get('id')))
    for s in r['sections']:
        s.setdefault('headers', [])
        s.setdefault('rows', [])
        s.setdefault('total_rows', len(s['rows']))
    return r


def save_scan(result):
    path = os.path.join(folder(result['model_name']), file_name(result))
    _ensure(os.path.dirname(path))
    text = json.dumps(result)                 # ASCII with \u escapes: safe in any engine
    with io.open(path, 'w', encoding='utf-8') as f:
        f.write(u'%s' % text)
    return path


def load_scan(path):
    try:
        with io.open(path, 'r', encoding='utf-8-sig') as f:
            r = json.loads(f.read())
        if not isinstance(r, dict):
            return None
        return normalize(r)
    except Exception:
        return None


def files(model):
    """Saved scans of a model, newest first."""
    d = folder(model)
    if not os.path.isdir(d):
        return []
    names = [n for n in os.listdir(d) if n.startswith('scan_') and n.lower().endswith('.json')]
    names.sort(reverse=True)
    return [os.path.join(d, n) for n in names]


def latest(model):
    for path in files(model):
        r = load_scan(path)
        if r is not None:
            return r
    return None


def previous(result):
    """The newest saved, NOT cancelled scan that is older than this one."""
    me = file_name(result)
    for path in files(result['model_name']):
        if os.path.basename(path) >= me:
            continue
        p = load_scan(path)
        if p is not None and not p.get('cancelled'):
            return p
    return None


def standards_sig(result):
    return result.get('standards') or hs.default_signature()


def same_settings(a, b):
    return b is not None and set(a.get('excluded_ids') or []) == set(b.get('excluded_ids') or [])


def same_standards(a, b):
    return b is not None and standards_sig(a) == standards_sig(b)


def change_note(result, prev, ar=False):
    if prev is None:
        return u''
    s = u''
    if not same_settings(result, prev):
        s += u' - ' + hd.t('settings', ar)
    if not same_standards(result, prev):
        s += u' - ' + hd.t('stdchanged', ar)
    return s


def delta_parts(result, prev):
    """(sign text, previous date) or None for the first scan."""
    if prev is None:
        return None
    d = int(result.get('score', 0)) - int(prev.get('score', 0))
    sign = (u'+%d' % d) if d > 0 else (u'%d' % d)
    return sign, (prev.get('scan_date') or u'')[:10]


def delta_text(result, prev, ar=False):
    """'+6 vs last scan (2026-11-20)' or 'First scan of this model'."""
    parts = delta_parts(result, prev)
    if parts is None:
        return hd.t('first', ar)
    return u'%s %s (%s)%s' % (parts[0], hd.t('delta', ar), parts[1], change_note(result, prev, ar))


def is_default_standards(result):
    return standards_sig(result) == hs.default_signature()


# =============================================================================
# SCORE OVER TIME
# =============================================================================

_TREND = 'trend.csv'


def _point(name, r):
    p = {
        'file': name,
        'date': r.get('scan_date') or u'',
        'score': int(r.get('score') or 0),
        'cancelled': bool(r.get('cancelled')),
        'areas': [hd.area_score(r, a) for a in hd.AREAS],
        'passed': hd.count_status(r, hd.PASS),
        'warnings': hd.count_status(r, hd.WARN),
        'failed': hd.count_status(r, hd.FAIL),
        'excluded': u','.join(sorted(r.get('excluded_ids') or [])),
        'standards': standards_sig(r),
        'changed': False,
        'delta': None,
    }
    return p


def _line(p):
    return u'|'.join([
        p['file'], p['date'], u'%d' % p['score'], u'1' if p['cancelled'] else u'0',
        u','.join(u'%d' % a for a in p['areas']),
        u'%d,%d,%d' % (p['passed'], p['warnings'], p['failed']),
        p['excluded'].replace(u',', u' '), p['standards'],
    ])


def _parse(line):
    try:
        f = line.split(u'|')
        if len(f) < 8:
            return None
        areas = [int(x) for x in f[4].split(u',')]
        cnt = [int(x) for x in f[5].split(u',')]
        if len(areas) != len(hd.AREAS) or len(cnt) != 3:
            return None
        return {
            'file': f[0], 'date': f[1], 'score': int(f[2]), 'cancelled': f[3] == u'1',
            'areas': areas, 'passed': cnt[0], 'warnings': cnt[1], 'failed': cnt[2],
            'excluded': f[6].replace(u' ', u','), 'standards': f[7],
            'changed': False, 'delta': None,
        }
    except Exception:
        return None


def trend(model):
    """Every saved scan of a model, oldest first. trend.csv keeps it fast:
    scans not in the cache are read once and added."""
    d = folder(model)
    result = []
    if not os.path.isdir(d):
        return result
    cache_path = os.path.join(d, _TREND)
    cache = {}
    try:
        if os.path.isfile(cache_path):
            with io.open(cache_path, 'r', encoding='utf-8-sig') as f:
                for line in f.read().splitlines():
                    p = _parse(line)
                    if p is not None:
                        cache[p['file'].lower()] = p
    except Exception:
        cache = {}

    dirty = False
    names = sorted(n for n in os.listdir(d) if n.startswith('scan_') and n.lower().endswith('.json'))
    for name in names:
        p = cache.get(name.lower())
        if p is None:
            r = load_scan(os.path.join(d, name))
            if r is None:
                continue
            p = _point(name, r)
            dirty = True
        result.append(p)
    if dirty or len(cache) != len(result):
        try:
            with io.open(cache_path, 'w', encoding='utf-8', newline='') as f:
                f.write(u''.join(_line(p) + u'\r\n' for p in result))
        except Exception:
            pass

    last = None
    for p in result:
        if p['cancelled']:
            continue
        if last is not None:
            p['delta'] = p['score'] - last['score']
            p['changed'] = p['excluded'] != last['excluded'] or p['standards'] != last['standards']
        last = p
    return result


def trend_up_to(result):
    """Saved scans of the model up to (and including) this one."""
    try:
        me = result.get('scan_date') or u''
        return [p for p in trend(result['model_name']) if p['date'] <= me]
    except Exception:
        return []


def file_of(model, point):
    return os.path.join(folder(model), point['file'])
