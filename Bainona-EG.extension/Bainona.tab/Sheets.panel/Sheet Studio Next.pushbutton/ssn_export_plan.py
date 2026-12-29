# -*- coding: utf-8 -*-
"""Export page planning: pure logic, no WPF and no Revit (Python 3 and IronPython 2.7).

The page shows PDF and DWG only. A saved profile may hold more (other formats,
issue options, a folder tree, view name patterns); overlay_settings keeps all of
that and lays the page's own values over it, so Save never loses anything.

File ticks. The sheet tick is shared with the Sheets page. ``skipped`` holds the
file keys ("UniqueId|fmt", see export_queue.source_key) left out although their
sheet is ticked, plus the keys of combined / grouped PDF rows the user unticked.
"""
import copy
import json
import ntpath
import re

from bainona.export_queue import build_export_rows, group_pdf_rows, queue_to_jobs, resolve_root, source_key

try:
    text_type = unicode
except NameError:
    text_type = str

PAGE_FORMATS = ('pdf', 'dwg')
GROUP_LABELS = {'current_revision': u'Current Revision', 'title_block': u'Title Block'}
FORMAT_NAMES = {'pdf': u'PDF', 'dwg': u'DWG', 'dgn': u'DGN', 'dwf': u'DWF', 'image': u'Images',
                'nwc': u'NWC', 'ifc': u'IFC', 'schedules': u'Schedules'}
TOKEN = re.compile(r'\{([^{}]+)\}')
# Not the engine's key (it holds the folder name, which may change). Group names are stripped, so none starts with a space.
COMBINED_KEY = u'group: all sheets|pdf'
PAGE_KEYS = ('root', 'subfolder_per_format', 'existing_policy', 'open_folder')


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
    for key in ('pdf_options', 'dwg_options'):
        if key in values:
            settings.setdefault(key, {}).update(copy.deepcopy(values[key]))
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
    return settings


def missing_note(settings):
    """'' or a sentence naming what the profile asks for that this page does not do yet."""
    parts = []
    others = [FORMAT_NAMES.get(fmt, fmt) for fmt in settings.get('formats', []) if fmt not in PAGE_FORMATS]
    if others:
        parts.append(u'This profile also has {0}, which {1} not on this page yet.'.format(
            _spoken_list(others), u'is' if len(others) == 1 else u'are'))
    if (settings.get('issue_options') or {}).get('record'):
        parts.append(u'It also records an issue; this page does not, so the issue is not recorded.')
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
def _per_sheet(row):
    return not row['key'].startswith('group:')


def set_file_ticks(rows, value, ticked_ids, skipped, formats, joined=()):
    """Tick / untick the files of ``rows``. Returns (new ticked ids, new skipped), new objects.

    ``formats`` are the active formats. Ticking a file of an unticked sheet ticks
    the sheet and leaves its other files out; unticking the last ticked file of a
    sheet unticks the sheet. A combined / grouped PDF row toggles only its own key.
    ``joined``: formats without a row per sheet (a combined PDF). Newly ticked sheets go
    into them, and unticking a sheet's DWG does not take the sheet out of the PDF.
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
        keys = [source_key({'unique_id': unique_id}, fmt) for fmt in formats]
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
        if key.startswith('group:'):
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


def build_rows(sheets, settings, root, ticked_ids, skipped, overrides, specs, context):
    """The rows of the file list, in the order of ``sheets`` (the sheets shown now).

    Problems (clashes, too long, ...) are judged among the files that will be
    written only; files that are not ticked are planned apart and never block.
    """
    formats = [fmt for fmt in PAGE_FORMATS if fmt in settings.get('formats', [])]
    ticked, skip = set(ticked_ids), set(skipped)
    pdf = settings.get('pdf_options') or {}
    mode = pdf.get('mode', 'per_sheet') if 'pdf' in formats else 'per_sheet'
    policy = settings.get('existing_policy', 'overwrite')

    def plan(sources, fmt):
        if not sources:
            return []
        return build_export_rows(sources, [fmt], settings.get('name_templates', {}).get('sheets', u''),
                                 settings.get('folder_by_format') or {}, root, overrides=overrides,
                                 token_specs=specs, existing_policy=policy, select_sources=False,
                                 folder_tree=settings.get('folder_tree'),
                                 subfolder_per_format=settings.get('subfolder_per_format', True),
                                 context_tokens=context)

    def wanted(sheet, fmt):
        return sheet['id'] in ticked and source_key(sheet, fmt) not in skip

    per_sheet = [fmt for fmt in formats if fmt != 'pdf' or mode == 'per_sheet']
    by_key = {}
    for fmt in per_sheet:
        chosen = [sheet for sheet in sheets if wanted(sheet, fmt)]
        for row in plan(chosen, fmt):
            row['is_selected'] = True
            by_key[row['key']] = row
        for row in _quiet(plan([sheet for sheet in sheets if not wanted(sheet, fmt)], fmt)):
            by_key[row['key']] = row

    output = []
    if 'pdf' in formats and mode != 'per_sheet':
        members = [sheet for sheet in sheets if wanted(sheet, 'pdf')]
        label = group_label(settings, specs)
        group = pdf.get('group_parameter') or u''

        def combine(sources):
            files, typed = plan(sources, 'pdf'), dict(overrides or {})
            grouped = group_pdf_rows(files, sources, mode, group, root, policy, typed, label)
            if mode == 'combined' and grouped:
                if COMBINED_KEY in typed:
                    typed[grouped[0]['key']] = typed[COMBINED_KEY]
                    grouped = group_pdf_rows(files, sources, mode, group, root, policy, typed, label)
                grouped[0]['key'] = COMBINED_KEY
            return grouped

        everything = combine(members) if members else []
        left_out = [row for row in everything if row['key'] in skip]
        out_ids = set(mid for row in left_out for mid in row['member_ids'])
        written = combine([sheet for sheet in members if sheet['id'] not in out_ids]) if len(left_out) < len(everything) else []
        for row in written:
            row['is_selected'] = True
        output.extend(written)
        output.extend(_quiet(left_out))

    for sheet in sheets:
        for fmt in per_sheet:
            row = by_key.get(source_key(sheet, fmt))
            if row is not None:
                output.append(row)
    return output


# ---------------------------------------------------------------- export
def payload(rows, settings, root, profile):
    """JSON text for ssn_export_run.run (the request queue carries plain values only)."""
    options = {'pdf': settings.get('pdf_options') or {}, 'dwg': settings.get('dwg_options') or {}}
    jobs = queue_to_jobs([row for row in rows if row.get('is_selected')], options)
    # ensure_ascii=False: IronPython's ASCII writer fails on names like "Détail" or Arabic text.
    return json.dumps({'root': resolve_root(root), 'policy': settings.get('existing_policy', 'overwrite'),
                       'profile': profile or u'', 'open_folder': bool(settings.get('open_folder')),
                       'jobs': jobs}, ensure_ascii=False)


def block_reason(rows, root, formats=None):
    """'' when export may start, else the one sentence for the disabled button."""
    root = resolve_root(root)
    if not root:
        return u'Choose a folder to export to'
    if not ntpath.isabs(root) or not (root.startswith('\\\\') or re.match(r'^[A-Za-z]:[\\/]', root)):
        return u'The folder must be a full path, like D:\\Exports'
    if formats is not None and not [fmt for fmt in formats if fmt in PAGE_FORMATS]:
        return u'Tick PDF or DWG'
    selected = [row for row in rows if row.get('is_selected')]
    if not selected:
        return u'Tick sheets to export'
    bad = sum(1 for row in selected if row.get('problems'))
    if bad:
        return u'{0} {1} a problem: fix or untick {2}'.format(
            _counted(bad, u'file'), u'has' if bad == 1 else u'have', u'it' if bad == 1 else u'them')
    return u''
