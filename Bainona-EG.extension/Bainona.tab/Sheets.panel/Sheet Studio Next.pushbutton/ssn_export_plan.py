# -*- coding: utf-8 -*-
"""Export page planning: pure logic, no WPF and no Revit (Python 3 and IronPython 2.7).

A saved profile may hold more than the page shows (separator, tree schema, ...);
overlay_settings keeps all of that and lays the page's own values over it, so
Save never loses anything.

Sources ("kind"). ``sheets``: the sheets shown on the Sheets page; their tick is
shared with it, and unticked sheets are listed too. ``views``: views and schedules
picked on the Export page itself; only the ticked ones are listed.

File ticks. ``skipped`` holds the file keys ("UniqueId|fmt", see
export_queue.source_key) left out although their source is ticked, plus the keys
of rows made of many sources (combined / grouped PDF, the schedules workbook).
"""
import copy
import datetime
import json
import ntpath
import re

from bainona.export_queue import (build_export_rows, group_pdf_rows, group_schedules_rows, is_format_supported,
                                  queue_to_jobs, resolve_root, source_key, _token_row)
from bainona.sheet_studio_logic import natural_sort_key

try:
    text_type = unicode
except NameError:
    text_type = str

PAGE_FORMATS = ('pdf', 'dwg', 'dgn', 'dwf', 'image', 'nwc', 'ifc', 'schedules')
MODEL_FORMATS = ('nwc', 'ifc')  # 3D views only.
OPTION_KEYS = dict((fmt, fmt + '_options') for fmt in PAGE_FORMATS)
GROUP_LABELS = {'current_revision': u'Current Revision', 'title_block': u'Title Block'}
FORMAT_NAMES = {'pdf': u'PDF', 'dwg': u'DWG', 'dgn': u'DGN', 'dwf': u'DWF', 'image': u'Images',
                'nwc': u'NWC', 'ifc': u'IFC', 'schedules': u'Excel'}
TOKEN = re.compile(r'\{([^{}]+)\}')
# Not the engine's key (it holds the folder name, which may change). Group names are stripped, so none starts with a space.
COMBINED_KEY = u'group: all sheets|pdf'
COMBINED_KEYS = {'sheets': COMBINED_KEY, 'views': u'group: all views|pdf'}
PAGE_KEYS = ('root', 'subfolder_per_format', 'existing_policy', 'open_folder', 'report_csv')
# The number of an issue exists only when the export starts. Until then this text (as long
# as a real number, so path lengths are right) stands for it; the runner replaces it.
ISSUE_ID = u'number set on export'


def _counted(number, word):
    return u'{0} {1}{2}'.format(number, word, u'' if number == 1 else u's')


def _spoken_list(items):
    items = list(items)
    if len(items) < 2:
        return u''.join(items)
    return u', '.join(items[:-1]) + u' and ' + items[-1]


# ---------------------------------------------------------------- settings
def overlay_settings(saved, values, order=()):
    """A deep copy of ``saved`` with the page's values laid over it.

    ``order``: the formats of the profile on disk. Ticking a format off and on again
    then gives the same list back, so the profile does not look changed.
    """
    settings = copy.deepcopy(saved)
    values = values or {}
    if 'formats' in values:
        ticked = [fmt for fmt in values['formats'] if fmt in PAGE_FORMATS]
        formats = [fmt for fmt in saved.get('formats', []) if fmt not in PAGE_FORMATS or fmt in ticked]
        formats += [fmt for fmt in PAGE_FORMATS if fmt in ticked and fmt not in formats]
        rank = list(order or saved.get('formats', []))
        rank += [fmt for fmt in PAGE_FORMATS if fmt not in rank]
        settings['formats'] = sorted(formats, key=lambda fmt: rank.index(fmt) if fmt in rank else len(rank))
    for key in sorted(OPTION_KEYS.values()) + ['issue_options']:
        if key in values:
            settings.setdefault(key, {}).update(copy.deepcopy(values[key]))
    if 'folder_tree' in values:
        settings['folder_tree'] = copy.deepcopy(values['folder_tree'])
    for key in PAGE_KEYS:
        if key in values:
            settings[key] = values[key]
    if 'name_template' in values:
        settings['name_template'] = values['name_template']
    pattern = settings.get('name_template')
    if pattern is None:
        pattern = settings.get('name_templates', {}).get('sheets', u'')
        settings['name_template'] = pattern
    settings.setdefault('name_templates', {})['sheets'] = pattern
    if 'view_template' in values:
        settings['name_templates']['views'] = values['view_template']
    return settings


def active_formats(settings, unavailable=()):
    """The ticked formats this PC can write, in page order."""
    return [fmt for fmt in PAGE_FORMATS if fmt in settings.get('formats', []) and fmt not in unavailable]


def _is_schedule(source):
    return bool(source.get('is_schedule'))


def left_out_note(settings, kind, sources, ticked_ids, unavailable=()):
    """'' or sentences saying which ticked formats make no file, and why."""
    parts, formats = [], active_formats(settings, unavailable)
    if 'nwc' in unavailable and 'nwc' in settings.get('formats', []):
        parts.append(u'NWC needs the Navisworks exporter, which this Revit does not have.')
    model = [FORMAT_NAMES[fmt] for fmt in formats if fmt in MODEL_FORMATS]
    verb = u'exports' if len(model) == 1 else u'export'
    if kind == 'sheets':
        if model:
            parts.append(u'{0} {1} 3D views, not sheets: choose Views and schedules above the list.'.format(
                _spoken_list(model), verb))
        return u' '.join(parts)
    chosen = [source for source in sources if source['id'] in ticked_ids]
    flat = sum(1 for source in chosen if not _is_schedule(source) and not is_format_supported(source, 'ifc'))
    if model and flat:
        parts.append(u'{0} {1} 3D views only, so {2} left out of {3}.'.format(
            _spoken_list(model), verb, _counted(flat, u'other view') + (u' is' if flat == 1 else u' are'),
            u'it' if len(model) == 1 else u'them'))
    schedules = sum(1 for source in chosen if _is_schedule(source))
    if schedules and 'schedules' not in formats:
        parts.append(u'{0} left out: tick Excel to write {1} to a workbook.'.format(
            _counted(schedules, u'ticked schedule'), u'it' if schedules == 1 else u'them'))
    if formats == ['schedules'] and schedules < len(chosen):
        parts.append(u'{0} left out: only schedules go to Excel.'.format(
            _counted(len(chosen) - schedules, u'ticked view')))
    return u' '.join(parts)


def _templates(settings):
    yield settings.get('name_templates', {}).get('sheets') or settings.get('name_template') or u''
    tree = settings.get('folder_tree') or {}
    for value in tree.get('folder_templates') or []:
        yield value
    for value in (tree.get('format_defaults') or {}).values():
        yield value
    for value in (tree.get('source_overrides') or {}).values():
        yield value
    for value in tree.get('empty_folders') or []:
        yield value


def _spec_for(token, specs):
    token = token.strip()
    for spec in specs:
        if token in (spec.get('key'), spec.get('label'), spec.get('name')):
            return spec
    return None


def needed_params(settings, specs):
    """Parameter keys the file names, the PDF groups and the folders need, in spec order."""
    wanted = set()
    for template in _templates(settings):
        for match in TOKEN.finditer(text_type(template or u'')):
            spec = _spec_for(match.group(1), specs)
            if spec is not None:
                wanted.add(spec['key'])
    pdf = settings.get('pdf_options') or {}
    if pdf.get('mode') == 'grouped' and 'pdf' in settings.get('formats', []):
        spec = _spec_for(pdf.get('group_parameter') or u'', specs)
        if spec is not None:
            wanted.add(spec['key'])
    return [spec['key'] for spec in specs if spec['key'] in wanted]


# ---------------------------------------------------------------- file ticks
def is_joined(key):
    """A row made of many sources: a combined / grouped PDF or the schedules workbook."""
    return key.startswith(('group:', 'schedules:'))


def _per_sheet(row):
    return not is_joined(row['key'])


def set_file_ticks(rows, value, ticked_ids, skipped, formats, joined=(), supported=None):
    """Tick / untick the files of ``rows``. Returns (new ticked ids, new skipped), new objects.

    ``formats`` are the active formats. Ticking a file of an unticked sheet ticks
    the sheet and leaves its other files out; unticking the last ticked file of a
    sheet unticks the sheet. A combined / grouped PDF row toggles only its own key.
    ``joined``: formats without a row per sheet (a combined PDF). Newly ticked sheets go
    into them, and unticking a sheet's DWG does not take the sheet out of the PDF.
    ``supported(source id, format)``: False where a source makes no such file.
    """
    ticked, skip = set(ticked_ids), set(skipped)
    for row in rows:
        key = row['key']
        if not _per_sheet(row):
            if value:
                skip.discard(key)
            else:
                skip.add(key)
            continue
        sheet_id, unique_id = row['source_id'], row['unique_id']
        keys = [source_key({'unique_id': unique_id}, fmt) for fmt in formats
                if supported is None or supported(sheet_id, fmt)]
        if value:
            if sheet_id not in ticked:
                ticked.add(sheet_id)
                stay = [source_key({'unique_id': unique_id}, fmt) for fmt in joined]
                skip.update(other for other in keys if other != key and other not in stay)
            skip.discard(key)
        elif sheet_id in ticked:
            skip.add(key)
            if all(other in skip for other in keys):
                ticked.discard(sheet_id)
                prefix = unique_id + u'|'
                skip = set(other for other in skip if not other.startswith(prefix))
    return ticked, skip


def prune_skipped(skipped, sheets, ticked_ids):
    """Drop the keys of sheets that are not ticked (or gone): their next tick means all files."""
    ticked = set(ticked_ids)
    by_uid = dict((text_type(sheet.get('unique_id', sheet['id'])), sheet['id']) for sheet in sheets)
    kept = set()
    for key in skipped:
        if is_joined(key):
            kept.add(key)
            continue
        sheet_id = by_uid.get(key.rsplit(u'|', 1)[0])
        if sheet_id is not None and sheet_id in ticked:
            kept.add(key)
    return kept


# ---------------------------------------------------------------- rows
def group_label(settings, specs):
    key = (settings.get('pdf_options') or {}).get('group_parameter') or u''
    if key in GROUP_LABELS:
        return GROUP_LABELS[key]
    spec = _spec_for(key, specs)
    return spec.get('label', spec.get('name', key)) if spec else key


def _quiet(rows):
    """Rows that are not written: never a problem, no status."""
    for row in rows:
        row.update({'is_selected': False, 'status': u'', 'problem': u'', 'problems': [], 'has_collision': False})
    return rows


def schedule_sources(sheets, ticked_ids, schedules):
    """The schedules placed on the ticked sheets, once each, in sheet order.

    ``schedules``: {id: {'unique_id', 'name'}} of the schedules that can be written
    (no revision tables of title blocks, no panel schedules).
    """
    found, order = {}, []
    for sheet in sheets:
        if sheet['id'] not in ticked_ids:
            continue
        for item in sheet.get('placed_contents') or ():
            info = (schedules or {}).get(item['id']) if item.get('kind') == 'Schedule' else None
            if info is None:
                continue
            if item['id'] not in found:
                order.append(item['id'])
                found[item['id']] = {'id': item['id'], 'unique_id': info['unique_id'], 'name': info['name'], 'number': u'',
                                     'is_schedule': True, 'view_type': 'Schedule', 'source': 'view', 'params': {},
                                     'issue_sheets': []}
            found[item['id']]['issue_sheets'].append(sheet['id'])
    return [found[sid] for sid in order]


def place_views(views, sheets):
    """Views with the sheets they are on: 'number' lists the sheet numbers."""
    placed = {}
    for sheet in sheets:
        for item in sheet.get('placed_contents') or ():
            if item.get('kind') in ('View', 'Schedule') and sheet['id'] not in [s['id'] for s in placed.get(item['id'], [])]:
                placed.setdefault(item['id'], []).append(sheet)
    rows = []
    for view in views:
        on = placed.get(view['id'], [])
        number = u', '.join(sorted((sheet['number'] for sheet in on), key=natural_sort_key))
        rows.append(dict(view, number=number, sheet_ids=[sheet['id'] for sheet in on],
                         token_values={'View Name': view['name'], 'View Type': view['view_type'],
                                       'Sheet Number': number}))
    return rows


def makes_file(source, fmt, schedules=None):
    """Like is_format_supported, but a sheet with schedules on it does feed the workbook."""
    if fmt == 'schedules' and any(item.get('kind') == 'Schedule' and item['id'] in (schedules or {})
                                  for item in source.get('placed_contents') or ()):
        return True
    return is_format_supported(source, fmt)


def folder_sources(sources, specs, context):
    """Sources with every token value filled in, for the folder dialog's preview."""
    now = datetime.datetime.now()
    return [_token_row(source, specs, now, context) for source in sources]


def _combined_name(root):
    return (ntpath.basename(root.rstrip('/\\')) or u'Export') + u' combined'


def build_rows(sheets, settings, root, ticked_ids, skipped, overrides, specs, context, kind='sheets', schedules=None,
               title=u'', issue_folder=u'', unavailable=()):
    """The rows of the file list, in the order of ``sheets`` (the sources shown now).

    Problems (clashes, too long, ...) are judged among the files that will be
    written only; files that are not ticked are planned apart and never block.
    ``issue_folder``: the folder of the issue inside ``root``, when one is recorded.
    """
    formats = active_formats(settings, unavailable)
    ticked, skip = set(ticked_ids), set(skipped)
    views = kind == 'views'
    if views:
        sheets = [source for source in sheets if source['id'] in ticked]
    pdf = settings.get('pdf_options') or {}
    mode = pdf.get('mode', 'per_sheet') if 'pdf' in formats else 'per_sheet'
    policy = settings.get('existing_policy', 'overwrite')
    pattern = settings.get('name_templates', {}).get(kind, u'')
    options = dict((fmt, settings.get(key) or {}) for fmt, key in OPTION_KEYS.items())
    chosen_root = resolve_root(root)
    if issue_folder and chosen_root:
        root = ntpath.join(chosen_root, issue_folder)
    combined_key = COMBINED_KEYS[kind]

    def plan(sources, fmt, template=pattern):
        if not sources:
            return []
        return build_export_rows(sources, [fmt], template,
                                 settings.get('folder_by_format') or {}, root, overrides=overrides,
                                 token_specs=specs, existing_policy=policy, select_sources=False,
                                 folder_tree=settings.get('folder_tree'),
                                 subfolder_per_format=settings.get('subfolder_per_format', True),
                                 context_tokens=context, format_options=options)

    def wanted(sheet, fmt):
        return sheet['id'] in ticked and source_key(sheet, fmt) not in skip

    per_sheet = [fmt for fmt in formats if fmt != 'schedules' and (fmt != 'pdf' or mode == 'per_sheet')]
    by_key = {}
    for fmt in per_sheet:
        able = [sheet for sheet in sheets if is_format_supported(sheet, fmt)]
        chosen = [sheet for sheet in able if wanted(sheet, fmt)]
        for row in plan(chosen, fmt):
            row['is_selected'] = True
            by_key[row['key']] = row
        for row in _quiet(plan([sheet for sheet in able if not wanted(sheet, fmt)], fmt)):
            by_key[row['key']] = row

    def split(everything, again):
        """Rows of many sources: unticked ones are shown, and never change the others."""
        left_out = [row for row in everything if row['key'] in skip]
        out_ids = set(mid for row in left_out for mid in row['member_ids'])
        written = again(out_ids) if left_out and len(left_out) < len(everything) else [] if left_out else everything
        for row in written:
            row['is_selected'] = True
        return written + _quiet(left_out)

    output = []
    if 'pdf' in formats and mode != 'per_sheet':
        members = [sheet for sheet in sheets if wanted(sheet, 'pdf') and is_format_supported(sheet, 'pdf')]
        label = u'' if views else group_label(settings, specs)
        group = 'view_type' if views else pdf.get('group_parameter') or u''

        def combine(sources):
            if not sources:
                return []
            files, typed = plan(sources, 'pdf'), dict(overrides or {})
            grouped = group_pdf_rows(files, sources, mode, group, root, policy, typed, label)
            if mode == 'combined' and grouped:
                # The engine names the file after the folder; with an issue that is not the chosen one.
                typed[grouped[0]['key']] = typed.get(combined_key, _combined_name(chosen_root))
                grouped = group_pdf_rows(files, sources, mode, group, root, policy, typed, label)
                grouped[0]['key'] = combined_key
                grouped[0]['override'] = combined_key in typed
            return grouped

        output.extend(split(combine(members),
                            lambda out_ids: combine([sheet for sheet in members if sheet['id'] not in out_ids])))

    if 'schedules' in formats:
        tables = [source for source in sheets if _is_schedule(source)] if views else schedule_sources(
            sheets, ticked, schedules)
        on_sheets = dict((source['id'], source.get('issue_sheets', [])) for source in tables)

        # Fixed, not the folder of the first schedule: the row keys must not move when one is unticked.
        usual = u''
        if settings.get('subfolder_per_format', True):
            usual = ((settings.get('folder_tree') or {}).get('format_defaults') or {}).get('schedules', u'06 Schedules')

        def workbook(sources):
            # The name pattern is for sheets and views; a workbook is named after the model.
            files = plan(sources, 'schedules', u'Schedules')
            if not files:
                return []
            grouped = group_schedules_rows(files, root, policy, {'schedules': usual}, title,
                                           overrides=overrides)
            for row in grouped:
                row['issue_sheets'] = sorted(set(sid for mid in row['member_ids'] for sid in on_sheets.get(mid, [])))
            return grouped

        output.extend(split(workbook(tables),
                            lambda out_ids: workbook([source for source in tables if source['id'] not in out_ids])))

    for sheet in sheets:
        for fmt in per_sheet:
            row = by_key.get(source_key(sheet, fmt))
            if row is not None:
                output.append(row)
    return output


# ---------------------------------------------------------------- export
def issue_members(rows, sheets):
    """The sheets in the files that will be written, for the issue register."""
    wanted = set()
    for row in rows:
        if row.get('is_selected'):
            wanted.update(row.get('issue_sheets', row['member_ids']))
    return [{'sheet_id': sheet['id'], 'unique_id': sheet.get('unique_id', u''), 'number': sheet.get('number', u''),
             'name': sheet.get('name', u''), 'collection': sheet.get('collection', u''),
             'revision': sheet.get('current_revision', u''), 'revision_on_sheet': sheet.get('current_revision', u'')}
            for sheet in sheets if sheet['id'] in wanted]


def payload(rows, settings, root, profile, kind='sheets', sheets=(), ids_ready=True):
    """JSON text for ssn_export_run.run (the request queue carries plain values only)."""
    options = dict((fmt, copy.deepcopy(settings.get(key) or {})) for fmt, key in OPTION_KEYS.items())
    if not ids_ready:
        options['ifc']['ids_check'] = False
    written = [row for row in rows if row.get('is_selected')]
    jobs = queue_to_jobs(written, options)
    for job, row in zip(jobs, written):
        job['sheet_ids'] = (list(row.get('issue_sheets', row['member_ids'])) if kind == 'sheets' else [])
    request = {'root': resolve_root(root), 'policy': settings.get('existing_policy', 'overwrite'),
               'profile': profile or u'', 'open_folder': bool(settings.get('open_folder')),
               'report_csv': bool(settings.get('report_csv')), 'jobs': jobs}
    issue = settings.get('issue_options') or {}
    if issue.get('record'):
        request['issue'] = {'purpose': issue.get('purpose', u''), 'issued_to': issue.get('issued_to', u''),
                            'members': issue_members(written, sheets) if kind == 'sheets' else []}
    # ensure_ascii=False: IronPython's ASCII writer fails on accents and on Arabic text.
    return json.dumps(request, ensure_ascii=False)


def block_reason(rows, root, formats=None, kind='sheets', settings=None, ids_ready=True):
    """'' when export may start, else the one sentence for the disabled button."""
    root = resolve_root(root)
    if not root:
        return u'Choose a folder to export to'
    if not ntpath.isabs(root) or not (root.startswith('\\\\') or re.match(r'^[A-Za-z]:[\\/]', root)):
        return u'The folder must be a full path, like D:\\Exports'
    if formats is not None and not formats:
        return u'Tick a format on the right'
    if kind == 'sheets' and formats and not [fmt for fmt in formats if fmt not in MODEL_FORMATS]:
        return u'{0} needs a 3D view: choose Views and schedules above the list'.format(FORMAT_NAMES[formats[0]])
    selected = [row for row in rows if row.get('is_selected')]
    if not selected:
        return u'Tick sheets to export' if kind == 'sheets' else u'Tick views to export'
    bad = sum(1 for row in selected if row.get('problems'))
    if bad:
        return u'{0} {1} a problem: fix or untick {2}'.format(
            _counted(bad, u'file'), u'has' if bad == 1 else u'have', u'it' if bad == 1 else u'them')
    ifc = (settings or {}).get('ifc_options') or {}
    if (ids_ready and ifc.get('ids_check') and not (ifc.get('ids_path') or u'').strip()
            and any(row['format'] == 'ifc' for row in selected)):
        return u'Choose the IDS file, or untick the IDS check'
    issue = (settings or {}).get('issue_options') or {}
    if issue.get('record') and not (issue.get('purpose') or u'').strip():
        return u'Enter the purpose of the issue'
    return u''
