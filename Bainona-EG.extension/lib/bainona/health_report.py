# -*- coding: utf-8 -*-
"""Model Health -- export: HTML report (open in a browser, print to PDF) and an
Excel workbook (.xlsx, Excel does not need to be installed).

English or Arabic. In Arabic the page is right-to-left and every number / value
is wrapped left-to-right, so "283 / 472" is never flipped.

Pure Python (no Revit API, no WPF): runs in IronPython 2.7 and CPython 3.
"""

import base64
import io
import os
import re
import zipfile

from bainona import health_defs as hd
from bainona import health_standards as hs
from bainona import health_store as store
from bainona.xlsx_core import col_to_letter, escape_xml, make_unique_sheet_names

try:
    unicode
except NameError:
    unicode = str

# Bainona "Field Atlas Blue" colours (lib/themes/OAColors.Light.xaml)
NAVY = '#28588C'
NAVY_LIGHT = '#1D63B8'
PAGE = '#EEF2F7'
CARD = '#FCFDFE'
ALT = '#E2E9F2'
BORDER = '#C9D5E3'
BORDER_MED = '#A8B8CB'
TEXT = '#182433'
TEXT_2 = '#46566B'
MUTED = '#55657A'
SUCCESS = '#1F6B4A'
CAUTION = '#8A421C'
DANGER = '#B0303A'
SUCCESS_SOFT = '#DFF0E7'
CAUTION_SOFT = '#F7E9DE'
DANGER_SOFT = '#F8E1E3'

_STATUS_COLOR = {hd.PASS: SUCCESS, hd.WARN: CAUTION, hd.FAIL: DANGER, hd.NA: MUTED, hd.EXCLUDED: '#7D8CA0'}
_LEVEL_COLOR = {'good': SUCCESS, 'watch': CAUTION, 'action': DANGER, 'none': MUTED}

MAX_HTML_ROWS = 200

AR_TITLES = {
    'Model information': u'معلومات الموديل',
    'Warnings by group': u'التحذيرات حسب المجموعة',
    'Warnings by type': u'التحذيرات حسب النوع',
    'Rooms and areas with problems': u'غرف ومساحات فيها مشاكل',
    'Revit and CAD links': u'لينكات Revit و CAD',
    'Levels and grids': u'الـ Levels والـ Grids',
    'User worksets': u'الووركسيتات',
    'Views and templates with problems': u'فيوز وتمبليتس فيها مشاكل',
    'View filters': u'فلاتر الفيوز',
    'Families with problems': u'عائلات فيها مشاكل',
    'Group types': u'أنواع الجروبات',
    'Cleanup items': u'بنود التنظيف',
    'Purgeable elements by category': u'العناصر اللي ينفع تتعمل Purge حسب الكاتيجوري',
    # headers
    'Item': u'البند', 'Value': u'القيمة', 'Group': u'المجموعة', 'Count': u'العدد', 'Share': u'النسبة',
    'Warning': u'التحذير', 'Elements': u'العناصر', 'Kind': u'النوع', 'Number': u'الرقم', 'Name': u'الاسم',
    'Level': u'الـ Level', 'Problem': u'المشكلة', 'Pinned': u'Pinned', 'Reference': u'Reference',
    'Status': u'الحالة', 'Workset': u'الووركسيت', 'Current view only': u'Current View Only',
    'Role': u'الدور', 'Open': u'مفتوح', 'View': u'الفيو', 'Type': u'النوع', 'Filter': u'الفلتر',
    'Used': u'مستخدم', 'Family': u'العائلة', 'Category': u'الكاتيجوري', 'Group type': u'نوع الجروب',
    'Instances': u'النسخ', 'Members (first instance)': u'العناصر (أول نسخة)', 'Detail': u'التفاصيل',
}


def _u(v):
    if v is None:
        return u''
    if isinstance(v, bytes) and not isinstance(v, unicode):
        return v.decode('utf-8', 'replace')
    return unicode(v)


def tr(s, ar):
    if ar and s in AR_TITLES:
        return AR_TITLES[s]
    return _u(s)


def h(s):
    s = _u(s)
    return (s.replace(u'&', u'&amp;').replace(u'<', u'&lt;').replace(u'>', u'&gt;')
             .replace(u'"', u'&quot;').replace(u"'", u'&#39;'))


def v(s):
    """A value wrapped LTR (numbers never flip in Arabic)."""
    return u'<span class="n" dir="ltr">' + h(s) + u'</span>'


def _level(score):
    std = hs.current()
    return hd.level(score, std.good_min, std.watch_min)


def level_color(score):
    return _LEVEL_COLOR[_level(score)]


def status_color(status):
    return _STATUS_COLOR.get(status, MUTED)


def check_name(c, ar):
    return hd.check_name(c.get('id'), ar, c.get('name') or u'') if ar else _u(c.get('name'))


def verdict(score, ar):
    lv = _level(score)
    return hd.t('noscore' if lv == 'none' else lv, ar)


def standards_text(r, ar):
    """'Default (office standards)' or 'Custom - standards.ini'."""
    if store.is_default_standards(r):
        return hd.t('stddefault', ar)
    f = r.get('standards_file') or u''
    return hd.t('stdcustom', ar) + (u' - ' + f if f else u'')


def default_file_name(result, ar):
    """<model>_Health_<yyyy-MM-dd>[_AR] (no extension)."""
    day = (result.get('scan_date') or u'')[:10]
    return u'%s_Health_%s%s' % (store.clean(result.get('model_name') or u'Model'), day, u'_AR' if ar else u'')


def _logo_data():
    try:
        p = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'assets', 'logo-white.png')
        if not os.path.isfile(p):
            return None
        with open(p, 'rb') as f:
            data = f.read()
        b64 = base64.b64encode(data)
        if not isinstance(b64, unicode):
            b64 = b64.decode('ascii')
        return u'data:image/png;base64,' + b64
    except Exception:
        return None


def _f(x, fmt='%.1f'):
    s = fmt % x
    if '.' in s:
        s = s.rstrip('0').rstrip('.')
    return s


# =============================================================================
# HTML
# =============================================================================

_CSS = u"""
*{box-sizing:border-box}
body{margin:0;background:%(PAGE)s;color:%(TEXT)s;font-family:'IBM Plex Sans','Segoe UI',Tahoma,Arial,sans-serif;font-size:13px}
.page{max-width:1100px;margin:0 auto;padding:0 0 30px}
.top{background:%(NAVY)s;color:#FFFFFF;display:flex;align-items:center;gap:14px;padding:14px 26px}
.top img{height:40px}
.top .t1{font-family:'Oxanium','Segoe UI',Arial,sans-serif;font-size:20px;font-weight:700;letter-spacing:1px}
.top .t2{color:#D6E2F0;font-weight:600;font-size:13px;letter-spacing:.5px}
.top .sp{flex:1}
.top .r{font-size:12px;color:#D6E2F0;text-align:end}
.card{background:%(CARD)s;border:1px solid %(BORDER)s;border-radius:8px;margin:16px 22px 0;padding:16px 20px}
h2{font-family:'Oxanium','Segoe UI',Arial,sans-serif;font-size:15px;color:%(NAVY)s;margin:0 0 12px;text-transform:uppercase;letter-spacing:.5px}
h3{font-size:13px;margin:16px 0 6px;color:%(TEXT)s}
h3.area{color:%(NAVY)s;font-size:14px;margin-top:22px;border-bottom:1px solid %(BORDER)s;padding-bottom:4px}
.sum{display:flex;gap:26px;align-items:center;flex-wrap:wrap}
.verdict{font-family:'Oxanium','Segoe UI',Arial,sans-serif;font-size:24px;font-weight:700}
.chips span{display:inline-block;border-radius:12px;padding:3px 11px;margin:6px 6px 0 0;font-weight:600;font-size:12px}
.info td{padding:2px 10px 2px 0;vertical-align:top}
.info td:first-child{color:%(MUTED)s;white-space:nowrap}
.areas{display:grid;grid-template-columns:repeat(4,1fr);gap:10px}
.area{border:1px solid %(BORDER)s;border-radius:6px;padding:10px 12px;background:#FFFFFF}
.area .nm{font-size:12px;color:%(MUTED)s;min-height:30px}
.area .sc{font-family:'Oxanium','Segoe UI',Arial,sans-serif;font-size:22px;font-weight:700}
.bar{height:6px;border-radius:3px;background:%(ALT)s;overflow:hidden;margin-top:6px}
.bar div{height:6px}
table.t{width:100%%;border-collapse:collapse;font-size:12px}
table.t th{background:%(ALT)s;color:%(TEXT)s;text-align:start;padding:6px 8px;font-weight:600;border-bottom:1px solid %(BORDER)s}
table.t td{padding:5px 8px;border-bottom:1px solid %(ALT)s;vertical-align:top}
.pill{display:inline-block;border-radius:10px;padding:1px 9px;color:#fff;font-weight:600;font-size:11px;white-space:nowrap}
.n{direction:ltr;unicode-bidi:isolate;display:inline-block}
.muted{color:%(MUTED)s}
ul.good{columns:2;margin:0;padding-inline-start:18px}
ul.good li{margin:2px 0}
.plan .it{border-inline-start:4px solid %(NAVY)s;padding:6px 12px;margin:8px 0;background:%(PAGE)s;border-radius:4px}
.plan .it.p1{border-inline-start-color:%(DANGER)s}
.plan .it.p2{border-inline-start-color:%(CAUTION)s}
.plan .it b{display:block}
.foot{text-align:center;color:%(MUTED)s;margin-top:22px;font-size:12px}
.foot b{color:%(NAVY)s}
.more{color:%(MUTED)s;font-style:italic;padding:4px 8px}
.warn{color:%(DANGER)s;font-weight:600}
@media print{body{background:#fff}.card{break-inside:avoid-page;margin:10px 0}.page{padding:0}
 .top,.pill,.bar div,.chips span,table.t th{-webkit-print-color-adjust:exact;print-color-adjust:exact}
 table.t tr{break-inside:avoid}}
@page{size:A4;margin:12mm}
""" % dict(PAGE=PAGE, TEXT=TEXT, NAVY=NAVY, CARD=CARD, BORDER=BORDER, MUTED=MUTED, ALT=ALT,
           DANGER=DANGER, CAUTION=CAUTION)


def _chip(status, text):
    c = status_color(status)
    return u'<span style="background:%s22;color:%s">%s</span>' % (c, c, h(text))


def _pill(status, ar):
    return u'<span class="pill" style="background:%s">%s</span>' % (status_color(status), h(hd.status_text(status, ar)))


def _ring(score, color, size):
    import math
    r = size / 2.0 - 9
    c = 2 * math.pi * r
    dash = c * max(0, min(100, score)) / 100.0
    half = _f(size / 2.0, '%.2f')
    txt = u'-' if score < 0 else u'%d' % score
    return (u'<svg width="%d" height="%d" viewBox="0 0 %d %d">' % (size, size, size, size) +
            u'<circle cx="%s" cy="%s" r="%s" fill="none" stroke="%s" stroke-width="12"/>' % (half, half, _f(r, '%.2f'), ALT) +
            u'<circle cx="%s" cy="%s" r="%s" fill="none" stroke="%s" stroke-width="12" stroke-linecap="round"'
            u' stroke-dasharray="%s %s" transform="rotate(-90 %s %s)"/>' % (half, half, _f(r, '%.2f'), color,
                                                                         _f(dash, '%.2f'), _f(c, '%.2f'), half, half) +
            u'<text x="50%%" y="50%%" text-anchor="middle" dominant-baseline="central" font-size="38" font-weight="700"'
            u' fill="%s" direction="ltr" font-family="Oxanium,Segoe UI,Arial">%s</text>' % (color, txt) +
            u'<text x="50%%" y="74%%" text-anchor="middle" font-size="11" fill="%s" direction="ltr">/ 100</text></svg>' % MUTED)


def _delta_html(r, prev, ar):
    parts = store.delta_parts(r, prev)
    if parts is None:
        return h(hd.t('first', ar))
    return v(parts[0]) + u' ' + h(hd.t('delta', ar)) + u' ' + v(u'(' + parts[1] + u')') + h(store.change_note(r, prev, ar))


def trend_svg(points, w, hgt):
    """Line chart of the total score (cancelled scans skipped); bands = score levels."""
    pts = [p for p in points if not p['cancelled']]
    l, rt, top, bot = 36.0, 16.0, 14.0, 30.0
    pw, ph = w - l - rt, hgt - top - bot
    n = len(pts)

    def X(i):
        return l + pw / 2.0 if n <= 1 else l + pw * i / float(n - 1)

    def Y(s):
        return top + ph * (1 - max(0, min(100, s)) / 100.0)

    std = hs.current()
    good, watch = std.good_min, std.watch_min
    out = [u'<svg width="100%%" viewBox="0 0 %d %d" xmlns="http://www.w3.org/2000/svg" '
           u'font-family="IBM Plex Sans,Segoe UI,Arial" font-size="11" style="display:block">' % (w, hgt)]
    for y1, y2, col, op in ((100, good, SUCCESS, '.09'), (good, watch, CAUTION, '.10'), (watch, 0, DANGER, '.08')):
        out.append(u'<rect x="%s" y="%s" width="%s" height="%s" fill="%s" fill-opacity="%s"/>'
                   % (_f(l), _f(Y(y1)), _f(pw), _f(Y(y2) - Y(y1)), col, op))
    for g in (0, 25, 50, 75, 100):
        out.append(u'<line x1="%s" x2="%s" y1="%s" y2="%s" stroke="%s" stroke-width="1"/>'
                   % (_f(l), _f(l + pw), _f(Y(g)), _f(Y(g)), BORDER))
        out.append(u'<text x="%s" y="%s" text-anchor="end" fill="%s">%d</text>' % (_f(l - 6), _f(Y(g) + 4), MUTED, g))
    for i in range(1, n):
        out.append(u'<line x1="%s" y1="%s" x2="%s" y2="%s" stroke="%s" stroke-width="2.5" stroke-linecap="round"%s/>'
                   % (_f(X(i - 1)), _f(Y(pts[i - 1]['score'])), _f(X(i)), _f(Y(pts[i]['score'])), NAVY,
                      u' stroke-dasharray="5 5"' if pts[i]['changed'] else u''))
    step = max(1, int(-(-n // 9)))
    for i, p in enumerate(pts):
        last = i == n - 1
        d = p.get('delta')
        tip = u'%s  -  %d%s' % (p['date'][:16], p['score'],
                                (u' (%s%d)' % (u'+' if d > 0 else u'', d)) if d is not None else u'')
        out.append(u'<circle cx="%s" cy="%s" r="%s" fill="%s" stroke="#fff" stroke-width="1.5"><title>%s</title></circle>'
                   % (_f(X(i)), _f(Y(p['score'])), u'6' if last else u'4', level_color(p['score']), h(tip)))
        if n <= 24 or last or i % step == 0:
            out.append(u'<text x="%s" y="%s" text-anchor="%s" font-weight="700" fill="%s">%d</text>'
                       % (_f(X(i) + 2 if i == 0 else X(i)), _f(Y(p['score']) - 9),
                          u'start' if i == 0 else (u'end' if last else u'middle'), TEXT, p['score']))
        if i % step == 0 or (last and i % step >= step / 2.0):
            out.append(u'<text x="%s" y="%s" text-anchor="%s" fill="%s">%s</text>'
                       % (_f(X(i)), _f(hgt - 10),
                          u'start' if (i == 0 and n > 1) else (u'end' if (last and n > 1) else u'middle'),
                          MUTED, h(p['date'][:10])))
    out.append(u'</svg>')
    return u''.join(out)


def html(r, prev, ar, version=u''):
    T = lambda k: hd.t(k, ar)  # noqa: E731
    checks = r.get('checks') or []
    score = int(r.get('score') if r.get('score') is not None else -1)
    color = level_color(score)
    s = []
    a = s.append
    a(u'<!DOCTYPE html><html lang="%s" dir="%s"><head><meta charset="utf-8">' % (u'ar' if ar else u'en', u'rtl' if ar else u'ltr'))
    a(u'<meta name="viewport" content="width=device-width, initial-scale=1">')
    a(u'<title>%s - %s</title><style>%s</style></head><body><div class="page">' % (h(r.get('model_name')), h(T('title')), _CSS))

    # ---- header
    a(u'<div class="top">')
    logo = _logo_data()
    if logo:
        a(u'<img src="%s" alt="Bainona">' % logo)
    a(u'<div><div class="t1">BAINONA</div><div class="t2">%s</div></div><div class="sp"></div>' % h(T('title')))
    a(u'<div class="r"><div style="color:#FFFFFF;font-weight:600;font-size:14px">%s</div>%s</div></div>'
      % (v(r.get('model_name')), v(r.get('scan_date'))))

    # ---- summary
    a(u'<div class="card"><div class="sum">')
    a(_ring(score, color, 130))
    a(u'<div><div class="verdict" style="color:%s">%s</div>' % (color, h(verdict(score, ar))))
    a(u'<div class="muted">%s</div><div class="chips">' % _delta_html(r, prev, ar))
    a(_chip(hd.PASS, u'%d %s' % (hd.count_status(r, hd.PASS), T('passed'))))
    a(_chip(hd.WARN, u'%d %s' % (hd.count_status(r, hd.WARN), T('warnings'))))
    a(_chip(hd.FAIL, u'%d %s' % (hd.count_status(r, hd.FAIL), T('failed'))))
    na = hd.count_status(r, hd.NA)
    ex = hd.count_status(r, hd.EXCLUDED)
    if na:
        a(_chip(hd.NA, u'%d %s' % (na, T('na'))))
    if ex:
        a(_chip(hd.EXCLUDED, u'%d %s' % (ex, T('excluded'))))
    a(u'</div></div><div style="flex:1"></div><table class="info">')
    for key, val in (('model', v(r.get('model_name'))), ('path', v(r.get('model_path'))),
                     ('revit', v(r.get('revit_version'))), ('date', v(r.get('scan_date'))),
                     ('standards', h(standards_text(r, ar)))):
        a(u'<tr><td>%s</td><td>%s</td></tr>' % (h(T(key)), val))
    a(u'</table></div>')
    if not r.get('workshared'):
        a(u'<p class="muted">%s</p>' % h(T('notws')))
    if r.get('cancelled'):
        a(u'<p class="warn">%s</p>' % h(T('cancelled')))
    a(u'<p class="muted" style="margin-bottom:0">%s</p></div>' % h(T('readonly')))

    # ---- score over time
    trend = store.trend_up_to(r)
    if len([p for p in trend if not p['cancelled']]) >= 2:
        a(u'<div class="card"><h2>%s</h2><div dir="ltr">%s</div><p class="muted" style="margin:6px 0 0;font-size:11px">%s</p></div>'
          % (h(T('trend')), trend_svg(trend, 1000, 230), h(T('trendnote'))))

    # ---- areas
    a(u'<div class="card"><h2>%s</h2><div class="areas">' % h(T('areas')))
    for area in hd.AREAS:
        sc = hd.area_score(r, area)
        c = level_color(sc)
        a(u'<div class="area"><div class="nm">%s</div><div class="sc" style="color:%s">%s</div>'
          u'<div class="bar"><div style="width:%d%%;background:%s"></div></div></div>'
          % (h(hd.area_name(area, ar)), c, v(u'-' if sc < 0 else u'%d' % sc), max(0, sc), c))
    a(u'</div></div>')

    # ---- checks table
    a(u'<div class="card"><h2>%s</h2><table class="t"><tr>' % h(T('checks')))
    for k in ('area', 'check', 'value', 'pass', 'warn', 'weight', 'status'):
        a(u'<th>%s</th>' % h(T(k)))
    a(u'</tr>')
    for c in checks:
        a(u'<tr><td class="muted">%s</td><td>%s' % (h(hd.area_name(c.get('area'), ar)), h(check_name(c, ar))))
        if c.get('note'):
            a(u'<div class="muted" style="font-size:11px">%s</div>' % h(hd.note_text(c.get('note'), ar)))
        a(u'</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>'
          % (v(c.get('value')), v(hd.threshold_text(c.get('pass_text'), ar)), v(hd.threshold_text(c.get('warn_text'), ar)),
             v(u'%d' % int(c.get('weight') or 0)), _pill(c.get('status'), ar)))
    a(u'</table></div>')

    # ---- what is good
    a(u'<div class="card"><h2>%s</h2>' % h(T('goodlist')))
    good = [c for c in checks if c.get('status') == hd.PASS]
    if not good:
        a(u'<p class="muted">%s</p>' % h(T('none')))
    else:
        a(u'<ul class="good">')
        for c in good:
            a(u'<li>%s &nbsp;<span class="muted">%s</span></li>' % (h(check_name(c, ar)), v(c.get('value'))))
        a(u'</ul>')
    excl = [c for c in checks if c.get('status') == hd.EXCLUDED]
    if excl:
        a(u'<p class="muted" style="margin:12px 0 4px">%s</p><ul class="good">' % h(T('exclnote')))
        for c in excl:
            a(u'<li class="muted">%s</li>' % h(check_name(c, ar)))
        a(u'</ul>')
    a(u'</div>')

    # ---- fix plan
    a(u'<div class="card plan"><h2>%s</h2>' % h(T('plan')))
    for p in (1, 2, 3):
        a(u'<h3>%s</h3>' % h(T('p%d' % p)))
        items = sorted([c for c in checks if hd.priority(c) == p], key=lambda c: -int(c.get('weight') or 0))
        if not items:
            a(u'<p class="muted">%s</p>' % h(T('none')))
            continue
        for c in items:
            a(u'<div class="it p%d"><b>%s &nbsp;%s &nbsp;<span class="muted" style="font-weight:400">%s</span></b>%s</div>'
              % (p, h(check_name(c, ar)), _pill(c.get('status'), ar), v(c.get('value')), h(hd.fix_text(c.get('id'), ar))))
    a(u'</div>')

    # ---- details
    a(u'<div class="card"><h2>%s</h2>' % h(T('details')))
    sections = r.get('sections') or []
    for area in hd.AREAS:
        secs = [x for x in sections if x.get('area') == area]
        if not secs:
            continue
        a(u'<h3 class="area">%s</h3>' % h(hd.area_name(area, ar)))
        for sec in secs:
            rows = sec.get('rows') or []
            total = int(sec.get('total_rows') or len(rows))
            a(u'<h3>%s <span class="muted">%s</span></h3>' % (h(tr(sec.get('title'), ar)), v(u'(%d)' % total)))
            if not rows:
                a(u'<p class="muted">%s</p>' % h(T('none')))
                continue
            a(u'<table class="t"><tr>')
            for hd_text in sec.get('headers') or []:
                a(u'<th>%s</th>' % h(tr(hd_text, ar)))
            a(u'</tr>')
            for row in rows[:MAX_HTML_ROWS]:
                a(u'<tr>' + u''.join(u'<td>%s</td>' % v(cell) for cell in row) + u'</tr>')
            a(u'</table>')
            if total > MAX_HTML_ROWS:
                a(u'<div class="more">+ %s %s</div>' % (v(u'%d' % (total - MAX_HTML_ROWS)), h(T('more'))))
    a(u'</div>')

    ver = version or r.get('tool_version') or u''
    a(u'<div class="foot"><b>BAINONA</b> &nbsp;%s &nbsp;%s</div>' % (h(T('tool')), v(u'v' + ver) if ver else u''))
    a(u'</div></body></html>')
    return u''.join(s)


# =============================================================================
# EXCEL (own tiny writer: status colours + right-to-left sheets)
# =============================================================================

S_NORMAL, S_HEADER, S_TITLE, S_PASS, S_WARN, S_FAIL = 0, 1, 2, 3, 4, 5

_NUM_RE = re.compile(r'^-?\d+(\.\d+)?$')


class XCell(object):
    def __init__(self, value, style=S_NORMAL):
        self.value = value
        self.style = style


class XlsxBook(object):
    def __init__(self, rtl=False):
        self.rtl = rtl
        self.sheets = []           # [name, rows]; row = (style, [cells])

    def new_sheet(self, name):
        self.sheets.append([_u(name), []])

    def row(self, style, *cells):
        self.sheets[-1][1].append((style, list(cells)))

    def blank(self):
        self.sheets[-1][1].append((S_NORMAL, []))

    # ---- xml
    @staticmethod
    def _cell_xml(ref, value, style):
        st = u' s="%d"' % style if style else u''
        if value is None or value == u'':
            return u'<c r="%s"%s/>' % (ref, st) if style else u''
        if isinstance(value, bool):
            value = u'yes' if value else u'no'
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            num = repr(value) if isinstance(value, float) else u'%d' % value
            return u'<c r="%s"%s><v>%s</v></c>' % (ref, st, num)
        return u'<c r="%s"%s t="inlineStr"><is><t xml:space="preserve">%s</t></is></c>' % (ref, st, escape_xml(value))

    def _sheet_xml(self, rows):
        widths = {}
        body = []
        for ri, (style, cells) in enumerate(rows):
            xs = []
            for ci, cell in enumerate(cells):
                if isinstance(cell, XCell):
                    val, st = cell.value, cell.style
                else:
                    val, st = cell, style
                ref = u'%s%d' % (col_to_letter(ci), ri + 1)
                xs.append(self._cell_xml(ref, val, st))
                if style != S_TITLE:
                    ln = len(_u(val))
                    widths[ci] = max(widths.get(ci, 0), ln)
            body.append(u'<row r="%d">%s</row>' % (ri + 1, u''.join(xs)))
        cols = u''
        if widths:
            cols = u'<cols>' + u''.join(
                u'<col min="%d" max="%d" width="%d" customWidth="1"/>' % (ci + 1, ci + 1, min(70, max(9, widths[ci] + 3)))
                for ci in sorted(widths)) + u'</cols>'
        view = u'<sheetViews><sheetView workbookViewId="0"%s/></sheetViews>' % (u' rightToLeft="1"' if self.rtl else u'')
        return (u'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                u'<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                u'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                + view + cols + u'<sheetData>' + u''.join(body) + u'</sheetData></worksheet>')

    @staticmethod
    def _styles_xml():
        def argb(c):
            return u'FF' + c.lstrip('#').upper()
        fonts = [u'<font><sz val="11"/><color rgb="%s"/><name val="Calibri"/></font>' % argb(TEXT),
                 u'<font><b/><sz val="11"/><color rgb="FFFFFFFF"/><name val="Calibri"/></font>',
                 u'<font><b/><sz val="14"/><color rgb="%s"/><name val="Calibri"/></font>' % argb(NAVY),
                 u'<font><b/><sz val="11"/><color rgb="%s"/><name val="Calibri"/></font>' % argb(SUCCESS),
                 u'<font><b/><sz val="11"/><color rgb="%s"/><name val="Calibri"/></font>' % argb(CAUTION),
                 u'<font><b/><sz val="11"/><color rgb="%s"/><name val="Calibri"/></font>' % argb(DANGER)]
        fills = [u'<fill><patternFill patternType="none"/></fill>',
                 u'<fill><patternFill patternType="gray125"/></fill>']
        for c in (NAVY, SUCCESS_SOFT, CAUTION_SOFT, DANGER_SOFT):
            fills.append(u'<fill><patternFill patternType="solid"><fgColor rgb="%s"/><bgColor indexed="64"/></patternFill></fill>' % argb(c))
        borders = [u'<border><left/><right/><top/><bottom/><diagonal/></border>',
                   u'<border><left style="thin"><color rgb="{0}"/></left><right style="thin"><color rgb="{0}"/></right>'
                   u'<top style="thin"><color rgb="{0}"/></top><bottom style="thin"><color rgb="{0}"/></bottom><diagonal/></border>'
                   .format(argb(BORDER))]
        # (font, fill, border)
        xfs = [(0, 0, 0), (1, 2, 1), (2, 0, 0), (3, 3, 1), (4, 4, 1), (5, 5, 1)]
        xf = u''.join(u'<xf numFmtId="0" fontId="%d" fillId="%d" borderId="%d" xfId="0"%s%s%s><alignment vertical="top"/></xf>'
                      % (fo, fi, bo, u' applyFont="1"' if fo else u'', u' applyFill="1"' if fi else u'',
                         u' applyBorder="1"' if bo else u'') for fo, fi, bo in xfs)
        return (u'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                u'<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                u'<fonts count="%d">%s</fonts><fills count="%d">%s</fills><borders count="%d">%s</borders>'
                u'<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
                u'<cellXfs count="%d">%s</cellXfs>'
                u'<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>'
                u'</styleSheet>' % (len(fonts), u''.join(fonts), len(fills), u''.join(fills),
                                    len(borders), u''.join(borders), len(xfs), xf))

    def save(self, path):
        names = make_unique_sheet_names([n for n, _ in self.sheets])
        ct = (u'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
              u'<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
              u'<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
              u'<Default Extension="xml" ContentType="application/xml"/>'
              u'<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
              u'<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
              + u''.join(u'<Override PartName="/xl/worksheets/sheet%d.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
                         % (i + 1) for i in range(len(names)))
              + u'</Types>')
        rels = (u'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                u'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                u'<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
                u'</Relationships>')
        wb = (u'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
              u'<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
              u'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
              u'<bookViews><workbookView%s/></bookViews><sheets>' % (u' rightToLeft="1"' if self.rtl else u'')
              + u''.join(u'<sheet name="%s" sheetId="%d" r:id="rId%d"/>' % (escape_xml(n), i + 1, i + 1)
                         for i, n in enumerate(names))
              + u'</sheets></workbook>')
        wrels = (u'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                 u'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                 + u''.join(u'<Relationship Id="rId%d" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet%d.xml"/>'
                            % (i + 1, i + 1) for i in range(len(names)))
                 + u'<Relationship Id="rId%d" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
                 % (len(names) + 1)
                 + u'</Relationships>')
        parts = [('[Content_Types].xml', ct), ('_rels/.rels', rels), ('xl/workbook.xml', wb),
                 ('xl/_rels/workbook.xml.rels', wrels), ('xl/styles.xml', self._styles_xml())]
        for i, (_, rows) in enumerate(self.sheets):
            parts.append(('xl/worksheets/sheet%d.xml' % (i + 1), self._sheet_xml(rows)))
        tmp = path + '.tmp'
        try:
            z = zipfile.ZipFile(tmp, 'w', zipfile.ZIP_DEFLATED)
        except Exception:
            z = zipfile.ZipFile(tmp, 'w', zipfile.ZIP_STORED)
        try:
            for name, text in parts:
                z.writestr(name, text.encode('utf-8'))
        finally:
            z.close()
        if os.path.exists(path):
            os.remove(path)
        os.rename(tmp, path)


def _st(status):
    return {hd.PASS: S_PASS, hd.WARN: S_WARN, hd.FAIL: S_FAIL}.get(status, S_NORMAL)


def _lvl_style(score):
    return {'good': S_PASS, 'watch': S_WARN, 'action': S_FAIL}.get(_level(score), S_NORMAL)


def _cellv(val):
    s = _u(val)
    if len(s) < 15 and _NUM_RE.match(s):
        try:
            return int(s) if '.' not in s else float(s)
        except Exception:
            pass
    return s


def excel(r, prev, ar, path):
    T = lambda k: hd.t(k, ar)  # noqa: E731
    checks = r.get('checks') or []
    score = int(r.get('score') if r.get('score') is not None else -1)
    x = XlsxBook(ar)

    # Summary
    x.new_sheet(T('summary'))
    x.row(S_TITLE, u'BAINONA - ' + T('title'))
    x.blank()
    x.row(0, T('model'), r.get('model_name'))
    x.row(0, T('path'), r.get('model_path'))
    x.row(0, T('revit'), r.get('revit_version'))
    x.row(0, T('date'), r.get('scan_date'))
    x.row(0, T('standards'), standards_text(r, ar))
    x.row(0, T('score'), score if score >= 0 else u'-')
    x.row(0, T('status'), XCell(verdict(score, ar), _lvl_style(score)))
    x.row(0, u'', store.delta_text(r, prev, ar))
    x.row(0, T('passed'), hd.count_status(r, hd.PASS))
    x.row(0, T('warnings'), hd.count_status(r, hd.WARN))
    x.row(0, T('failed'), hd.count_status(r, hd.FAIL))
    x.row(0, T('na'), hd.count_status(r, hd.NA))
    x.row(0, T('excluded'), hd.count_status(r, hd.EXCLUDED))
    if not r.get('workshared'):
        x.row(0, u'', T('notws'))
    if r.get('cancelled'):
        x.row(0, u'', T('cancelled'))
    x.blank()
    x.row(S_HEADER, T('area'), T('score'))
    for area in hd.AREAS:
        sc = hd.area_score(r, area)
        x.row(0, hd.area_name(area, ar), XCell(u'-' if sc < 0 else sc, _lvl_style(sc)))
    x.blank()
    x.row(0, u'Bainona - %s v%s' % (T('tool'), r.get('tool_version') or u''))

    # Checks
    x.new_sheet(T('checks'))
    x.row(S_HEADER, T('area'), T('check'), T('value'), T('pass'), T('warn'), T('weight'), T('status'), T('note'), T('elements'))
    for c in checks:
        x.row(0, hd.area_name(c.get('area'), ar), check_name(c, ar), c.get('value'),
              hd.threshold_text(c.get('pass_text'), ar), hd.threshold_text(c.get('warn_text'), ar),
              int(c.get('weight') or 0), XCell(hd.status_text(c.get('status'), ar), _st(c.get('status'))),
              hd.note_text(c.get('note'), ar), int(c.get('element_count') or 0))

    # Fix plan
    x.new_sheet(T('plan'))
    x.row(S_HEADER, u'#', T('check'), T('value'), T('status'), T('plan'))
    for p in (1, 2, 3):
        for c in sorted([c for c in checks if hd.priority(c) == p], key=lambda c: -int(c.get('weight') or 0)):
            x.row(0, u'P%d' % p, check_name(c, ar), c.get('value'),
                  XCell(hd.status_text(c.get('status'), ar), _st(c.get('status'))), hd.fix_text(c.get('id'), ar))

    # History (score over time)
    trend = store.trend_up_to(r)
    if trend:
        x.new_sheet(T('history'))
        head = [T('date'), T('score'), T('change'), T('passed'), T('warnings'), T('failed')]
        head += [hd.area_name(a, ar) for a in hd.AREAS]
        head.append(T('note'))
        x.row(S_HEADER, *head)
        for p in trend:
            lvl = S_NORMAL if p['cancelled'] else _lvl_style(p['score'])
            row = [p['date'][:16], XCell(p['score'], lvl), p['delta'] if p['delta'] is not None else u'',
                   p['passed'], p['warnings'], p['failed']]
            row += [u'-' if s < 0 else s for s in p['areas']]
            row.append(T('cancelled') if p['cancelled'] else
                       (T('settings') + u' / ' + T('stdchanged') if p['changed'] else u''))
            x.row(0, *row)

    # one sheet per area
    sections = r.get('sections') or []
    for area in hd.AREAS:
        x.new_sheet(hd.area_name(area, ar))
        x.row(S_TITLE, hd.area_name(area, ar))
        x.blank()
        x.row(S_HEADER, T('check'), T('value'), T('status'), T('note'))
        for c in [c for c in checks if c.get('area') == area]:
            x.row(0, check_name(c, ar), c.get('value'), XCell(hd.status_text(c.get('status'), ar), _st(c.get('status'))),
                  hd.note_text(c.get('note'), ar))
        for sec in [s for s in sections if s.get('area') == area]:
            rows = sec.get('rows') or []
            x.blank()
            x.row(S_TITLE, u'%s  (%d)' % (tr(sec.get('title'), ar), int(sec.get('total_rows') or len(rows))))
            x.row(S_HEADER, *[tr(t, ar) for t in sec.get('headers') or []])
            for row in rows:
                x.row(0, *[_cellv(cell) for cell in row])
    x.save(path)


# =============================================================================
# EXPORT
# =============================================================================

def export(r, prev, ar, html_path, xlsx_path=None, version=u''):
    """Writes the HTML report and (when xlsx_path is given) the Excel workbook."""
    text = html(r, prev, ar, version)
    with io.open(html_path, 'w', encoding='utf-8') as f:
        f.write(text)
    if xlsx_path:
        excel(r, prev, ar, xlsx_path)
