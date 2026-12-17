# -*- coding: utf-8 -*-
"""Model Health -- the 38 checks, the 8 areas, English / Arabic texts, statuses
and scoring.

Pure Python: no Revit API, no WPF. Runs in IronPython 2.7 (pyRevit) and in
CPython 3 (offline checks).

A scan result is a plain dict (see health_store for the saved JSON). A check
result is a dict with the keys:
    id, area, name, value, number, pass_text, warn_text, weight, status,
    note, element_count, elements  ([[id, category, name], ...])
"""

import math

# =============================================================================
# STATUS
# =============================================================================

PASS = 'Pass'
WARN = 'Warn'
FAIL = 'Fail'
NA = 'N/A'
EXCLUDED = 'Excluded'          # turned off in the scan settings: not counted

STATUSES = (PASS, WARN, FAIL, NA, EXCLUDED)

# =============================================================================
# AREAS (in this order everywhere)
# =============================================================================

A_FILE = 'File & coordinates'
A_WARN = 'Warnings'
A_ROOMS = 'Rooms & areas'
A_LINKS = 'Links & CAD'
A_WS = 'Worksets & datums'
A_VIEWS = 'Views & templates'
A_FAM = 'Families & groups'
A_CLEAN = 'Cleanup & purge'

AREAS = (A_FILE, A_WARN, A_ROOMS, A_LINKS, A_WS, A_VIEWS, A_FAM, A_CLEAN)

_AREA_AR = {
    A_FILE: u'الملف والإحداثيات',
    A_WARN: u'التحذيرات',
    A_ROOMS: u'الغرف والمساحات',
    A_LINKS: u'اللينكات والـ CAD',
    A_WS: u'الووركسيتات والـ Datums',
    A_VIEWS: u'الفيوز والتمبليتس',
    A_FAM: u'العائلات والجروبات',
    A_CLEAN: u'التنظيف والـ Purge',
}


def area_name(area, ar=False):
    if ar:
        return _AREA_AR.get(area, area)
    return area


# =============================================================================
# THE 38 CHECKS
# =============================================================================

class CheckDef(object):
    """One check. def_pass / def_warn / def_weight are the original table values;
    the thresholds and weights in use come from health_standards."""

    def __init__(self, cid, area, name, name_ar, def_pass, def_warn, def_weight, fix, fix_ar):
        self.id = cid
        self.area = area
        self.name = name
        self.name_ar = name_ar
        self.def_pass = def_pass
        self.def_warn = def_warn
        self.def_weight = def_weight
        self.fix = fix
        self.fix_ar = fix_ar


def _d(*args):
    return CheckDef(*args)


CHECKS = [
    # ---------------- File & coordinates
    _d('F1', A_FILE, 'Central model size (MB)', u'حجم الموديل السنترال (MB)', '<= 200', '<= 300', 3,
       'Manage > Purge Unused (3 passes), delete views and imports you do not need, then File > Save As > Options > Compact file.',
       u'اعمل Manage > Purge Unused 3 مرات، وامسح الفيوز والـ Imports اللي مش محتاجها، وبعدين File > Save As > Options > Compact file.'),
    _d('F2', A_FILE, 'Starting view is a sheet / drafting view', u'الـ Starting View شيت أو Drafting View', 'yes', '-', 1,
       'Make a light drafting view or a cover sheet and set it in Manage > Starting View.',
       u'اعمل Drafting View خفيفة أو شيت غلاف، وحددها من Manage > Starting View.'),
    _d('F3', A_FILE, 'Project Base Point & Survey Point pinned', u'الـ Project Base Point والـ Survey Point متثبتين (Pinned)', 'both', '-', 3,
       'Turn on Site > Project Base Point / Survey Point in Visibility/Graphics, select each point and Pin it (PN).',
       u'شغّل Project Base Point و Survey Point من Visibility/Graphics > Site، واختار كل نقطة واعملها Pin (PN).'),

    # ---------------- Warnings
    _d('W1', A_WARN, 'Total warnings', u'إجمالي التحذيرات', '<= 100', '<= 500', 3,
       'Manage > Warnings: fix the biggest groups first (see the Warnings section of this report).',
       u'Manage > Warnings: ابدأ بأكبر مجموعات التحذيرات (شوف قسم التحذيرات في التقرير).'),
    _d('W2', A_WARN, 'Room / area-boundary warnings', u'تحذيرات حدود الغرف والمساحات', '<= 25', '<= 100', 2,
       'Delete overlapping room separation lines, delete redundant rooms and close open room boundaries.',
       u'امسح الـ Room Separation Lines المتداخلة، وامسح الغرف الـ Redundant، واقفل حدود الغرف المفتوحة.'),
    _d('W3', A_WARN, 'Duplicate values (Number / Mark / Type Mark)', u'قيم مكررة (Number / Mark / Type Mark)', '0', '<= 25', 2,
       'Manage > Warnings > Show each item and give the elements unique Mark / Type Mark / Number values.',
       u'من Manage > Warnings دوس Show على كل بند، وادي العناصر قيم Mark / Type Mark / Number مختلفة.'),
    _d('W4', A_WARN, 'Overlaps (walls, floors, joined-not-intersecting, inserts)', u'التداخلات (حوائط، أرضيات، Join من غير تقاطع، Inserts)', '0', '<= 25', 2,
       'Delete or trim overlapping walls / floors; use Modify > Unjoin Geometry on elements that are joined but do not intersect.',
       u'امسح أو قص الحوائط والأرضيات المتداخلة، واعمل Modify > Unjoin Geometry للعناصر اللي عاملة Join ومش متقاطعة.'),

    # ---------------- Rooms & areas
    _d('R1', A_ROOMS, 'Rooms Not Placed', u'غرف مش متحطة (Not Placed)', '0', '<= 20', 2,
       'Make a Room schedule, find the Not Placed rooms and place them or delete them (your decision - no automatic delete).',
       u'اعمل Room Schedule، وهات الغرف الـ Not Placed، وحطها أو امسحها بنفسك (مفيش مسح أوتوماتيك).'),
    _d('R2', A_ROOMS, 'Rooms + Areas not enclosed / redundant', u'غرف ومساحات مش مقفولة أو Redundant', '0', '<= 10', 2,
       'Close the boundaries with walls or separation lines, and delete redundant rooms / areas.',
       u'اقفل الحدود بحوائط أو Separation Lines، وامسح الغرف والمساحات الـ Redundant.'),
    _d('R3', A_ROOMS, 'Areas Not Placed', u'مساحات مش متحطة (Not Placed)', '0', '<= 20', 1,
       'Make an Area schedule, find the Not Placed areas and place or delete them.',
       u'اعمل Area Schedule، وهات المساحات الـ Not Placed، وحطها أو امسحها.'),

    # ---------------- Links & CAD
    _d('L1', A_LINKS, 'CAD imported instead of linked', u'CAD معمول له Import بدل Link', '0', 'fail', 3,
       'Delete the imported CAD files and use Insert > Link CAD (Current View Only for 2D drawings).',
       u'امسح ملفات الـ CAD اللي معمول لها Import، واستخدم Insert > Link CAD (مع Current View Only للرسومات الـ 2D).'),
    _d('L2', A_LINKS, 'CAD links Current View Only', u'لينكات الـ CAD عليها Current View Only', 'all', 'otherwise warn', 2,
       'Re-link 2D CAD files with Current View Only ticked.',
       u'اعمل Link تاني لملفات الـ CAD الـ 2D وعلّم على Current View Only.'),
    _d('L3', A_LINKS, 'RVT link instances pinned', u'لينكات الـ Revit متثبتة (Pinned)', '100%', '>= 80%', 3,
       'Select all Revit links (Select > Revit links) and Pin them.',
       u'اختار كل لينكات الـ Revit واعملها Pin.'),
    _d('L4', A_LINKS, 'Unloaded links', u'لينكات مش محمّلة (Unloaded)', '0', '<= 2', 1,
       'Manage Links: reload the links you need and Remove the ones you do not need.',
       u'من Manage Links: اعمل Reload للينكات اللي محتاجها، و Remove للي مش محتاجها.'),
    _d('L5', A_LINKS, 'Link types set to Attachment', u'لينكات نوعها Attachment', '0', '<= 5', 2,
       'Manage Links > Reference Type: change Attachment to Overlay.',
       u'Manage Links > Reference Type: غيّر Attachment لـ Overlay.'),
    _d('L6', A_LINKS, 'Revit links on non-link worksets', u'لينكات Revit على ووركسيت مش بتاع لينكات', '0', '<= 2', 1,
       'Move every Revit link (instance and type) to its own link workset (X-<link name>) - use the FIX button.',
       u'انقل كل لينك Revit (الـ Instance والـ Type) للووركسيت بتاعه X-<اسم اللينك> - استخدم زرار FIX.'),
    _d('L7', A_LINKS, 'CAD links not on the CAD-link workset', u'لينكات CAD مش على ووركسيت لينكات الـ CAD', '0', '<= 2', 1,
       'Move the CAD links (not Current View Only) to the CAD-link workset (X-LINK-CAD) - use the FIX button.',
       u'انقل لينكات الـ CAD (اللي مش Current View Only) لووركسيت لينكات الـ CAD (X-LINK-CAD) - استخدم زرار FIX.'),

    # ---------------- Worksets & datums
    _d('D1', A_WS, 'Levels + Grids pinned', u'الـ Levels والـ Grids متثبتة (Pinned)', 'all', '-', 3,
       'Select all levels and grids and Pin them.',
       u'اختار كل الـ Levels والـ Grids واعملها Pin.'),
    _d('D2', A_WS, 'Levels + Grids on the datum workset', u'الـ Levels والـ Grids على ووركسيت الـ Datum', '100%', '>= 90%', 2,
       'Select the levels and grids and set Properties > Workset to the datum workset.',
       u'اختار الـ Levels والـ Grids وغيّر Properties > Workset لووركسيت الـ Datum.'),
    _d('D3', A_WS, 'Scope boxes on the scope-box workset', u'الـ Scope Boxes على ووركسيت الـ Scope Boxes', 'all', '-', 1,
       'Select the scope boxes and set Properties > Workset to the scope-box workset.',
       u'اختار الـ Scope Boxes وغيّر Properties > Workset لووركسيت الـ Scope Boxes.'),
    _d('D4', A_WS, 'Other elements on the datum workset', u'عناصر تانية على ووركسيت الـ Datum', '<= 10', '<= 300', 2,
       'Move these elements to their correct worksets (Properties > Workset).',
       u'انقل العناصر دي للووركسيتات الصح (Properties > Workset).'),
    _d('D5', A_WS, 'Empty user worksets', u'ووركسيتات فاضية', '<= 3', '<= 12', 1,
       'Use the FIX button: delete the empty worksets you do not need, or APPROVE the ones this model keeps empty on purpose.',
       u'استخدم زرار FIX: امسح الووركسيتات الفاضية اللي مش محتاجها، أو اعمل APPROVE للي الموديل محتاجها فاضية.'),

    # ---------------- Views & templates
    _d('V1', A_VIEWS, 'Plans / sections / elevations without template', u'بلانات وقطاعات وواجهات من غير View Template', '<= 10%', '<= 30%', 2,
       'Assign a view template to each view (Properties > View Template).',
       u'حط View Template لكل فيو (Properties > View Template).'),
    _d('V2', A_VIEWS, 'Unused view templates', u'View Templates مش مستخدمة', '<= 10', '<= 30', 1,
       'Manage > View Templates: delete the templates no view uses.',
       u'Manage > View Templates: امسح التمبليتس اللي مفيش فيو بيستخدمها.'),
    _d('V3', A_VIEWS, 'Default / duplicate view names', u'أسماء فيوز افتراضية أو مكررة', '<= 10', '<= 40', 1,
       "Rename views like 'Section 1', 'Copy 1', 'Callout of ...' with the office naming rule.",
       u"غيّر أسامي الفيوز زي 'Section 1' و 'Copy 1' و 'Callout of ...' حسب نظام التسمية بتاع المكتب."),
    _d('V4', A_VIEWS, 'Unused view filters', u'فلاتر مش مستخدمة', '<= 10', '<= 30', 1,
       'Delete the filters no view or template uses (Visibility/Graphics > Filters > Edit/New).',
       u'امسح الفلاتر اللي مفيش فيو ولا تمبليت بيستخدمها (Visibility/Graphics > Filters > Edit/New).'),

    # ---------------- Families & groups
    _d('G1', A_FAM, 'In-place families', u'عائلات In-place', '<= 5', '<= 20', 2,
       'Replace in-place families with loadable families or system elements.',
       u'بدّل عائلات الـ In-place بعائلات Loadable أو عناصر System.'),
    _d('G2', A_FAM, 'Unused loadable model families', u'عائلات موديل مش مستخدمة', '<= 10', '<= 30', 1,
       'Manage > Purge Unused > Families.',
       u'Manage > Purge Unused > Families.'),
    _d('G3', A_FAM, 'Unused group types (model + detail)', u'أنواع جروبات مش مستخدمة (Model + Detail)', '<= 5', '<= 20', 1,
       'Manage > Purge Unused > Groups.',
       u'Manage > Purge Unused > Groups.'),
    _d('G4', A_FAM, 'Groups with default name (Group N)', u'جروبات بالاسم الافتراضي (Group N)', '0', 'otherwise warn', 1,
       'Rename the group types (Group 1 ...) with meaningful names.',
       u'غيّر أسامي الجروبات (Group 1 ...) لأسامي واضحة.'),
    _d('G5', A_FAM, 'Single-instance model groups > 50 members', u'جروبات موديل مستخدمة مرة واحدة وفيها أكتر من 50 عنصر', '0', '<= 5', 2,
       'Ungroup the big groups that are placed only once.',
       u'فك الجروبات الكبيرة اللي متحطة مرة واحدة بس (Ungroup).'),
    _d('G6', A_FAM, 'Mirrored doors', u'أبواب معكوسة (Mirrored)', '<= 5%', '<= 20%', 1,
       'Select the mirrored doors (Select button) and replace or re-place them with the right hand / flip controls.',
       u'حدد الأبواب المعكوسة (زرار Select) وبدّلها أو حطها تاني بالاتجاه الصح بأسهم الـ Flip.'),

    # ---------------- Cleanup & purge
    _d('C1', A_CLEAN, 'Purgeable elements (one pass)', u'عناصر ينفع تتعمل Purge (لفة واحدة)', '<= 50', '<= 300', 2,
       'Manage > Purge Unused, repeat 3 times.',
       u'Manage > Purge Unused، وكررها 3 مرات.'),
    _d('C2', A_CLEAN, 'Line patterns named IMPORT-*', u'Line Patterns اسمها IMPORT-*', '<= 20', '<= 100', 2,
       'Manage > Additional Settings > Line Patterns: delete the IMPORT-* patterns.',
       u'Manage > Additional Settings > Line Patterns: امسح الـ IMPORT-*.'),
    _d('C3', A_CLEAN, 'Imported object styles (DWG layers)', u'Object Styles مستوردة (لايرات DWG)', '<= 50', '<= 300', 1,
       'Delete imported CAD and purge; check Object Styles > Imported Objects.',
       u'امسح الـ CAD المستورد واعمل Purge، وراجع Object Styles > Imported Objects.'),
    _d('C4', A_CLEAN, "Materials 'Render Material' / 'Default*'", u'خامات اسمها Render Material أو Default', '<= 20', '<= 120', 1,
       "Purge unused materials and merge / rename the 'Render Material' and 'Default' ones.",
       u'اعمل Purge للخامات المش مستخدمة، ووحّد أو غيّر أسامي خامات Render Material و Default.'),
    _d('C5', A_CLEAN, 'Image types', u'صور (Image Types)', '<= 5', '<= 25', 1,
       'Manage > Manage Images: delete the images you do not need.',
       u'Manage > Manage Images: امسح الصور اللي مش محتاجها.'),
    _d('C6', A_CLEAN, 'Hidden Dimension objects (likely constraints)', u'Dimensions مخفية (غالبًا Constraints)', '<= 2000', '<= 15000', 1,
       'Remove unneeded locks (padlocks / alignment locks), especially inside groups.',
       u'شيل الأقفال (Locks) اللي مش محتاجها، خصوصًا جوه الجروبات.'),
]

_BY_ID = dict((c.id, c) for c in CHECKS)
CHECK_IDS = [c.id for c in CHECKS]


def get(cid):
    return _BY_ID.get(cid)


def check_name(cid, ar=False, fallback=''):
    d = get(cid)
    if d is None:
        return fallback
    return d.name_ar if ar else d.name


def fix_text(cid, ar=False):
    d = get(cid)
    if d is None:
        return ''
    return d.fix_ar if ar else d.fix


# =============================================================================
# TEXTS (report + window)
# =============================================================================

_TEXTS = {
    'title': ('MODEL HEALTH REPORT', u'تقرير صحة الموديل'),
    'good': ('Good health', u'صحة كويسة'),
    'watch': ('Needs follow-up', u'محتاج متابعة'),
    'action': ('Needs action', u'محتاج تدخل'),
    'none': ('Nothing here.', u'مفيش حاجة هنا.'),
    'noscore': ('No score', u'مفيش درجة'),
    'score': ('Score', u'الدرجة'),
    'passed': ('Passed', u'ناجح'),
    'warnings': ('Warnings', u'تحذير'),
    'failed': ('Failed', u'راسب'),
    'na': ('Not available', u'مش متاح'),
    'excluded': ('Excluded', u'مستثنى'),
    'settings': ('scan settings changed', u'إعدادات الفحص اتغيرت'),
    'stdchanged': ('standards changed', u'الـ Standards اتغيرت'),
    'standards': ('Standards', u'الـ Standards'),
    'stddefault': ('Default (office standards)', u'الافتراضي (ستاندرد المكتب)'),
    'stdcustom': ('Custom', u'معدّلة'),
    'trend': ('Score over time', u'الدرجة مع الوقت'),
    'history': ('History', u'التاريخ'),
    'trendnote': ('Saved scans of this model (cancelled scans are not drawn). A dashed line = scan settings or standards changed.',
                  u'الفحوصات المحفوظة للموديل ده (الفحوصات الملغية مش مرسومة). الخط المتقطع = إعدادات الفحص أو الـ Standards اتغيرت.'),
    'change': ('Change', u'التغيير'),
    'exclnote': ('Excluded checks (turned off in the scan settings, not counted in the score):',
                 u'بنود مستثناة (اتقفلت من إعدادات الفحص ومش محسوبة في الدرجة):'),
    'model': ('Model', u'الموديل'),
    'date': ('Scan date', u'تاريخ الفحص'),
    'revit': ('Revit', u'Revit'),
    'path': ('File', u'الملف'),
    'areas': ('Scores by area', u'الدرجات حسب المحور'),
    'checks': ('All checks', u'كل البنود'),
    'area': ('Area', u'المحور'),
    'check': ('Check', u'البند'),
    'value': ('Value', u'القيمة'),
    'pass': ('Pass', u'ناجح لو'),
    'warn': ('Warn', u'تحذير لو'),
    'weight': ('Weight', u'الوزن'),
    'status': ('Status', u'الحالة'),
    'note': ('Note', u'ملاحظة'),
    'goodlist': ('What is good', u'إيه الكويس'),
    'plan': ('Fix plan', u'خطة الإصلاح'),
    'p1': ('Priority 1 - do now', u'أولوية 1 - دلوقتي'),
    'p2': ('Priority 2 - this week', u'أولوية 2 - الأسبوع ده'),
    'p3': ('Priority 3 - when possible', u'أولوية 3 - لما يبقى فيه وقت'),
    'details': ('Details by area', u'التفاصيل حسب المحور'),
    'more': ('more rows (see the Excel file)', u'صف كمان (شوف ملف الإكسل)'),
    'delta': ('vs last scan', u'عن الفحص اللي فات'),
    'first': ('First scan of this model', u'أول فحص للموديل ده'),
    'summary': ('Summary', u'الملخص'),
    'elements': ('Elements', u'العناصر'),
    'notws': ('Model is not workshared - workset checks skipped.', u'الموديل مش Workshared - بنود الووركسيتات اتخطت.'),
    'cancelled': ('Scan was cancelled - results are partial.', u'الفحص اتلغى - النتايج ناقصة.'),
    'readonly': ('Read-only scan: nothing in the model was changed.', u'فحص قراءة بس: مفيش أي حاجة اتغيرت في الموديل.'),
    'tool': ('Model Health', u'Model Health'),
}


def t(key, ar=False):
    pair = _TEXTS.get(key)
    if pair is None:
        return key
    return pair[1] if ar else pair[0]


def status_text(status, ar=False):
    if not ar:
        return status
    return {PASS: u'ناجح', WARN: u'تحذير', FAIL: u'راسب', EXCLUDED: u'مستثنى'}.get(status, u'مش متاح')


_THRESHOLD_AR = {
    'yes': u'أيوه', 'both': u'الاتنين', 'all': u'الكل', 'fail': u'راسب',
    'otherwise warn': u'غير كدا تحذير',
}


def threshold_text(text, ar=False):
    if not ar:
        return text
    return _THRESHOLD_AR.get(text, text)


# Notes written by the scanner, in Arabic (the report language is chosen at export).
_NOTES_AR = {
    'Model is not workshared': u'الموديل مش Workshared',
    'Model is not saved yet': u'الموديل لسه متحفظش',
    "File size can't be read (cloud / server model)": u'مش قادر أقرا حجم الملف (موديل Cloud أو على سيرفر)',
    'central file': u'ملف السنترال',
    'local copy (central not reachable)': u'نسخة لوكال (السنترال مش متاح)',
    'Datum workset not found': u'ووركسيت الـ Datum مش موجود',
    'Excluded in scan settings': u'مستثنى من إعدادات الفحص',
    'Not checked (scan cancelled)': u'متفحصش (الفحص اتلغى)',
    'Not checked': u'متفحصش',
    'Needs Revit 2024 or newer': u'محتاج Revit 2024 أو أحدث',
}


def note_text(note, ar=False):
    """A check note in the report language (known scanner notes are translated)."""
    n = note or u''
    if not ar or not n:
        return n
    err = 'Could not be read: '
    if n.startswith(err):
        return u'مش قادر أقرا: ' + n[len(err):]
    if n in _NOTES_AR:
        return _NOTES_AR[n]
    if n.startswith("Workset '") and n.endswith("' not found"):
        return u'الووركسيت ' + n[len('Workset '):-len(' not found')] + u' مش موجود'
    return n


# =============================================================================
# SCORING  (pass = full weight, warn = half, fail = 0, N/A + Excluded not counted)
# =============================================================================

def counts(c):
    return c.get('status') not in (NA, EXCLUDED)


def points(c):
    s = c.get('status')
    w = float(c.get('weight') or 0)
    if s == PASS:
        return w
    if s == WARN:
        return w / 2.0
    return 0.0


def round_half_up(x):
    """Round half away from zero (C# MidpointRounding.AwayFromZero)."""
    if x >= 0:
        return int(math.floor(x + 0.5))
    return -int(math.floor(-x + 0.5))


def score(checks):
    """0 - 100, or -1 when nothing counts."""
    counted = [c for c in checks if counts(c)]
    w = sum(float(c.get('weight') or 0) for c in counted)
    if w <= 0:
        return -1
    return round_half_up(sum(points(c) for c in counted) / w * 100.0)


def area_score(result, area):
    return score([c for c in result.get('checks', []) if c.get('area') == area])


def level(value, good_min, watch_min):
    """'good', 'watch', 'action', or 'none' when there is no score."""
    if value is None or value < 0:
        return 'none'
    if value >= good_min:
        return 'good'
    if value >= watch_min:
        return 'watch'
    return 'action'


def priority(c):
    """1, 2 or 3 for failed / warned checks; 0 for passed / N/A / excluded."""
    s = c.get('status')
    w = int(c.get('weight') or 0)
    if s == FAIL:
        return 1 if w >= 2 else 2
    if s == WARN:
        return 2 if w >= 2 else 3
    return 0


def count_status(result, status):
    return len([c for c in result.get('checks', []) if c.get('status') == status])
