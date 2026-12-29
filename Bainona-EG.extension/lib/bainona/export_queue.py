# -*- coding: utf-8 -*-
"""Detached Export List planning. No Revit/WPF imports or filesystem writes.

Every row describes an actual primary output file. Ticked sources are scoped to
the visible input, so hidden ticks never silently add files to the export.
"""
import copy
import datetime
import ntpath
import os
import re

from bainona.name_tokens import build_token_values, render_tokens
from bainona.path_planner import format_extension, plan_export_files, sanitize_stem
from bainona.sheet_studio_logic import counted
from bainona.folder_tree import (FolderTreeProfile, resolve_folder_for_source,
                                 folder_assignment, get_folders_to_create)

try:
    text_type = unicode
except NameError:
    text_type = str


LIVE_FORMATS = ('pdf', 'dwg', 'dgn', 'dwf', 'image', 'nwc', 'ifc', 'schedules')
DEFAULT_TEMPLATE = '{Sheet Number} - {Sheet Name}'
VIEW_TEMPLATE = '{View Type} - {View Name}'


def _text(value):
    return u'' if value is None else text_type(value)


def is_format_supported(source, fmt):
    """Check if the given source (sheet or view) is supported by the format.

    Rules:
    - Images/DWF/DGN accept sheets and views.
    - NWC and IFC accept 3D views only.
    - Standalone schedule views only accept 'schedules'.
    - Regular sheets and 2D/3D views do not directly accept standalone 'schedules'.
    """
    fmt = _text(fmt).lower().strip()
    is_sched = bool(source.get('is_schedule') or source.get('view_type') == 'Schedule')
    vtype = _text(source.get('view_type', '')).strip()
    is_3d = (source.get('source') == 'view' and vtype in ('ThreeD', '3D', 'ThreeDView'))

    if is_sched:
        return fmt == 'schedules'

    if fmt in ('nwc', 'ifc'):
        return is_3d

    if fmt == 'schedules':
        return False

    return True


def source_key(source, fmt):
    return _text(source.get('unique_id', source.get('id', ''))) + '|' + _text(fmt).lower()


def select_export_sources(visible_sources):
    """Return visible ticked dictionaries, or all visible if none are ticked."""
    visible = list(visible_sources or [])
    ticked = [row for row in visible if any(bool(row.get(key, False)) for key in
              ('ticked', 'is_selected', 'selected', 'IsSelected'))]
    return ticked or visible


def reconcile_file_selection(rows, previous, unchecked=None, require_ticks=False):
    """New formats inherit source ticks from ANY previous file for that source.

    Existing file choices survive replanning. Sheets fall back to visible sources
    when no file is ticked; views require an explicit source/file tick.
    """
    previous = dict((row['key'], row) for row in previous or [])
    visible_ids = set(mid for row in rows for mid in row['member_ids'])
    chosen = set(mid for row in previous.values() if row.get('is_selected')
                 for mid in row['member_ids'] if mid in visible_ids)
    for row in rows:
        if row.get('unsuitable'):
            row['is_selected'] = False
            continue
        if row['key'] in previous:
            selected = previous[row['key']].get('is_selected', False)
        elif chosen:
            selected = bool(chosen.intersection(row['member_ids']))
        else:
            selected = row.get('source_ticked', False) or not require_ticks
        row['is_selected'] = bool(selected) and row['key'] not in (unchecked or set())
    return rows


def export_scope(rows, kind='sheets', explicit_ticks=False):
    """One selected queue drives scope, button and footer counts."""
    selected = [row for row in rows if row.get('is_selected', False)]
    count = len(set(mid for row in selected for mid in row['member_ids']))
    label = ('Tick views to export' if kind == 'views' and not selected else
             u'{0} from {1} {2} {3}'.format(
                 counted(len(selected), 'file'), count,
                 'ticked' if explicit_ticks or kind == 'views' else 'visible (filtered)',
                 kind if count != 1 else kind.rstrip('s')))
    return {'files': len(selected), 'sources': count, 'label': label,
            'clashes': sum(bool(row.get('has_collision')) for row in selected),
            'problems': any(row.get('problem') for row in selected)}


def render_export_name(template, row, index=0):
    """Drop punctuation separators adjacent to empty export tokens only.

    Resolve the whole pattern first so unknown/malformed tokens still block.
    Literal words and punctuation within nonempty token values are preserved.
    Modify Names continues to use render_tokens without this cleanup.
    """
    render_tokens(template, row, index=index)
    parts = re.split(r'(\{[^{}]+\})', template)
    separators = u' ._-\u2013\u2014/|\t\r\n'
    for i in range(1, len(parts), 2):
        parts[i] = render_tokens(parts[i], row, index=index)
    for i in range(len(parts) - 2, 0, -2):
        if not parts[i].strip():
            parts[i] = u''
            # Consume the following separator, or the preceding one at the end.
            right = parts[i + 1]
            trimmed = right.lstrip(separators)
            if right != trimmed:
                parts[i + 1] = trimmed
            else:
                parts[i - 1] = parts[i - 1].rstrip(separators)
    return u''.join(parts).strip()


def resolve_root(root, now=None):
    """Resolve only the three supported issue-date tokens, once per preview/run."""
    now = now or datetime.datetime.now()
    value = _text(root).strip()
    for token, replacement in (('yyyy', now.strftime('%Y')),
                               ('MM', now.strftime('%m')), ('dd', now.strftime('%d'))):
        value = value.replace('{' + token + '}', replacement)
    return value


def _token_row(source, specs, now, context_tokens=None):
    row = copy.deepcopy(source)
    values = dict(context_tokens or {})
    values.update(build_token_values(row, specs or []))
    values.update({'Current Revision': _text(row.get('current_revision')),
                   'Revision Date': _text(row.get('revision_date')),
                   'Project Number': _text(row.get('project_number', values.get('Project Number'))),
                   'Project Name': _text(row.get('project_name', values.get('Project Name'))),
                   'View Name': _text(row.get('view_name', row.get('name'))),
                   'View Type': _text(row.get('view_type')),
                   'yyyy': now.strftime('%Y'), 'MM': now.strftime('%m'),
                   'dd': now.strftime('%d')})
    values.update(row.get('token_values') or {})
    row['token_values'] = values
    return row


def _without_extension(value, extension):
    """A typed file name may carry its extension; the plan adds it again."""
    value = _text(value).strip()
    return value[:-len(extension)] if value.lower().endswith(extension) else value


def _override(overrides, source, fmt, extension):
    key = source_key(source, fmt)
    value = (overrides or {}).get(key)
    if value is None:
        value = (overrides or {}).get((source.get('unique_id'), fmt))
    if isinstance(value, dict):
        value = value.get('stem')
    if value is None:
        return None
    return _without_extension(value, extension)


def _plan_rows(rows, root, existing_policy):
    """Replan literal stems, retaining token errors and all within-run clashes."""
    root = resolve_root(root)
    folders = set()
    for row in rows:
        folders.update(p.lower() for p in row.get('_tree_folders', []))
        parts = row['folder'].replace('\\', '/').split('/')
        folders.update('/'.join(parts[:i]).lower() for i in range(1, len(parts) + 1) if parts[0])
    items = []
    for row in rows:
        items.append({'row': {'id': row['source_id'],
                              'token_values': {'__export_stem__': row['stem']}},
                      'format': row['format'], 'extension': row.get('extension'),
                      'name_template': '{__export_stem__}',
                      'folder': row['folder']})
    # The baseline deliberately ignores existing-file policy: two intended files
    # may not become an accidental single file merely because it already exists.
    baseline = plan_export_files(items, root=root)
    plan = plan_export_files(items, root=root, existing_policy=existing_policy,
                             existing_files=lambda relative: os.path.isfile(
                                 os.path.join(root, relative.replace('/', os.sep))))
    for row, planned, original in zip(rows, plan.planned_files, baseline.planned_files):
        if row.get('unsuitable'):
            row.update({'stem': planned.stem, 'filename': planned.filename,
                        'folder': planned.folder, 'relative_path': planned.full_path,
                        'full_path': os.path.join(root, planned.full_path.replace('/', os.sep)),
                        'has_collision': False, 'problems': [],
                        'problem': 'Not supported for this format',
                        'notes': list(planned.notes), 'action': 'skip',
                        'status': 'Not supported for this format',
                        'is_selected': False})
            continue
        problems = list(row.get('_token_problems', []))
        for problem in original.problems + planned.problems:
            if problem not in problems:
                problems.append(problem)
        if planned.full_path.lower() in folders:
            problems.append('An output file and folder share a path: ' + planned.full_path)
        collision = original.has_collision or planned.has_collision
        row.update({'stem': planned.stem, 'filename': planned.filename,
                    'folder': planned.folder, 'relative_path': planned.full_path,
                    'full_path': os.path.join(root, planned.full_path.replace('/', os.sep)),
                    'has_collision': collision, 'problems': problems,
                    'problem': u'\n'.join(problems),
                    'notes': list(planned.notes), 'action': planned.action,
                    'status': ('Duplicate name' if collision else 'Too long'
                               if any('Path length' in problem for problem in problems)
                               else 'Failed' if problems else 'Skipped'
                               if planned.action == 'skip' else 'Ready')})
    return rows


def build_export_rows(sources, formats, name_template, folder_by_format, root,
                      overrides=None, token_specs=None, existing_policy='overwrite',
                      select_sources=True, folder_tree=None, subfolder_per_format=True,
                      context_tokens=None, format_options=None):
    """Build source x checked-format rows using shared tokens and path planner.

    ``format_options`` ({format: options}) decides the real extension, e.g. JPEG
    images are ".jpg": existing files are then looked up under the right name.

    ``sources`` is the currently visible source list. An optional ``ticked``
    boolean carries the source ticks. Overrides use ``UniqueId|format`` keys.
    All dictionaries returned are detached, and input order is preserved.
    """
    sources = select_export_sources(sources) if select_sources else list(sources)
    selected_formats = []
    for fmt in formats or []:
        fmt = _text(fmt).strip().lower()
        if fmt in LIVE_FORMATS and fmt not in selected_formats:
            selected_formats.append(fmt)
    now = datetime.datetime.now()
    rows = []
    tree = (FolderTreeProfile.from_dict(folder_tree) if isinstance(folder_tree, dict)
            else folder_tree)
    for source_index, source in enumerate(sources):
        token_row = _token_row(source, token_specs, now, context_tokens)
        for fmt in selected_formats:
            unsuitable = not is_format_supported(source, fmt)
            errors = []
            extension = format_extension(fmt, options=(format_options or {}).get(fmt))
            override = _override(overrides, source, fmt, extension)
            try:
                raw = override if override is not None else render_export_name(
                    name_template, token_row, index=source_index)
                stem = sanitize_stem(raw, fallback='unnamed')
            except (ValueError, TypeError, OverflowError) as ex:
                stem = sanitize_stem(source.get('number') or source.get('name') or 'unnamed')
                errors.append(_text(ex))
            key = source_key(source, fmt)
            folder = (folder_by_format or {}).get(fmt, '') if subfolder_per_format else ''
            template, rule = folder, 'Format default' if folder else 'Root'
            if tree is not None:
                try:
                    template, rule = folder_assignment(tree, source, fmt, subfolder_per_format)
                    folder = resolve_folder_for_source(tree, token_row, fmt, context_tokens,
                                                       subfolder_per_format)
                except (ValueError, TypeError) as ex:
                    folder = ''
                    errors.append(_text(ex))
            row_dict = {'key': key, 'row_keys': [key], 'source_id': int(source['id']),
                         'unique_id': _text(source.get('unique_id', source['id'])),
                         'member_ids': [int(source['id'])], 'format': fmt,
                         'number': _text(source.get('number')),
                         'name': _text(source.get('name')), 'stem': stem, 'extension': extension,
                         'folder': folder, 'folder_template': template, 'folder_rule': rule,
                         'paper': _text(source.get('size', source.get('paper', ''))),
                         'orientation': _text(source.get('orientation', '')),
                         'is_selected': not unsuitable, 'source_ticked': bool(source.get('ticked')),
                         'options': {},
                         'override': override is not None, '_token_problems': errors}
            if unsuitable:
                row_dict['unsuitable'] = True
                row_dict['status'] = 'Not supported for this format'
                row_dict['problem'] = 'Not supported for this format'
                row_dict['problems'] = []
                row_dict['is_selected'] = False
                row_dict['source_ticked'] = False
            rows.append(row_dict)
    if tree is not None:
        try:
            folders = get_folders_to_create([r['folder'] for r in rows])
        except ValueError as ex:
            folders = []
            for row in rows:
                row['_token_problems'].append(_text(ex))
        for row in rows:
            row['_tree_folders'] = folders
    return _plan_rows(rows, root, existing_policy)


def group_pdf_rows(rows, sources, mode='per_sheet', group_parameter='', root='',
                   existing_policy='overwrite', overrides=None, group_label=''):
    """Return actual PDF output rows for per-sheet, combined or grouped mode.

    Group order and each group's ordered members follow the Export List order.
    ``group_parameter`` accepts a loaded parameter key or an existing token label.
    Empty group values receive the explicit visible name ``Ungrouped``.
    ``group_label`` (the parameter's display name) prefixes grouped file names,
    e.g. "Rev 01.pdf" instead of a bare "01.pdf".
    """
    label = _text(group_label).strip()
    prefix = 'Rev' if label == 'Current Revision' else label
    rows = copy.deepcopy(rows)
    if mode in ('per_sheet', 'single', 'one_per_sheet'):
        return rows
    if mode not in ('combined', 'grouped'):
        raise ValueError('Unknown PDF output mode: {0}'.format(mode))
    source_map = dict((int(source['id']), source) for source in sources)
    groups, order = {}, []
    for row in rows:
        if row['format'] != 'pdf':
            continue
        source = source_map.get(row['source_id'], {})
        if mode == 'combined':
            group = (ntpath.basename(resolve_root(root).rstrip('/\\')) or 'Export') + ' combined'
        else:
            if not group_parameter:
                raise ValueError('Choose a parameter for grouped PDF output.')
            value = source.get('params', {}).get(group_parameter)
            if value is None:
                value = source.get('token_values', {}).get(group_parameter)
            if value is None:
                direct = {'Sheet Number': 'number', 'Sheet Name': 'name',
                          'Current Revision': 'current_revision',
                          'Revision Date': 'revision_date', 'View Type': 'view_type'}
                value = source.get(direct.get(group_parameter, group_parameter), '')
            if isinstance(value, (list, tuple, dict)):
                raise ValueError('Grouped PDF parameter is ambiguous; choose its identity key.')
            group = _text(value).strip() or 'Ungrouped'
        if group not in groups:
            order.append(group)
            combined = copy.deepcopy(row)
            combined.update({'key': 'group:' + group + '|pdf', 'row_keys': [],
                             'member_ids': [], 'number': '', 'name': group,
                             'stem': sanitize_stem(u'{0} {1}'.format(prefix, group)
                                                   if mode == 'grouped' and prefix and _text(value).strip()
                                                   else group),
                             '_token_problems': list(row.get('_token_problems', [])),
                             'paper': '', 'orientation': ''})
            groups[group] = combined
        else:
            combined = groups[group]
            for problem in row.get('_token_problems', []):
                if problem not in combined['_token_problems']:
                    combined['_token_problems'].append(problem)
            if row['folder'].lower() != combined['folder'].lower():
                combined['_token_problems'].append(
                    'Members of one combined PDF have different folders. Use per-sheet PDF or assign them to the same folder.')
        groups[group]['member_ids'].extend(row['member_ids'])
        groups[group]['row_keys'].extend(row.get('row_keys', [row['key']]))
    output = [groups[key] for key in order]
    for row in output:
        override = (overrides or {}).get(row['key'])
        if override is not None:
            if isinstance(override, dict):
                override = override.get('stem', '')
            override = _text(override)
            if override.lower().endswith('.pdf'):
                override = override[:-4]
            row['stem'] = sanitize_stem(override)
            row['override'] = True
    output.extend(row for row in rows if row['format'] != 'pdf')
    return _plan_rows(output, root, existing_policy)


def group_schedules_rows(rows, root='', existing_policy='overwrite', folder_by_format=None,
                         model_title='', now=None, overrides=None):
    """Combine the resolved schedule selection, with one workbook per folder."""
    sched_rows = [r for r in rows if r.get('format') == 'schedules' and not r.get('unsuitable')]
    other_rows = [r for r in rows if r.get('format') != 'schedules' or r.get('unsuitable')]
    if not sched_rows:
        return rows
    now = now or datetime.datetime.now()
    date_str = now.strftime('%Y-%m-%d')
    clean_title = sanitize_stem(model_title or 'Model')
    stem = sanitize_stem(u"{0} Schedules {1}".format(clean_title, date_str))
    selected = [r for r in sched_rows if r.get('is_selected')]
    # With no ticks, retain an unticked preview; never invent a source tick.
    sched_rows = selected or sched_rows
    default_folder = (folder_by_format or {}).get('schedules', '06 Schedules')
    default_key = ntpath.normpath(default_folder).lower()
    groups, order = {}, []
    for row in sched_rows:
        folder_key = ntpath.normpath(row['folder']).lower()
        if folder_key not in groups:
            order.append(folder_key)
            key = 'schedules:combined'
            if folder_key != default_key:
                key += ':' + folder_key
            combined = copy.deepcopy(row)
            combined.update({'key': key, 'unique_id': key, 'row_keys': [],
                             'member_ids': [], 'number': '', 'stem': stem,
                             'paper': '', 'orientation': '', 'is_selected': False,
                             'source_ticked': False, 'override': False,
                             '_token_problems': [], '_tree_folders': []})
            groups[folder_key] = combined
        combined = groups[folder_key]
        combined['member_ids'].extend(row.get('member_ids', []))
        combined['row_keys'].extend(row.get('row_keys', [row['key']]))
        combined['is_selected'] = combined['is_selected'] or bool(row.get('is_selected'))
        combined['source_ticked'] = combined['is_selected']
        for field in ('_token_problems', '_tree_folders'):
            for value in row.get(field, []):
                if value not in combined[field]:
                    combined[field].append(value)
    output = [groups[key] for key in order]
    for row in output:
        row['name'] = u'Schedules ({0})'.format(len(row['member_ids']))
        typed = (overrides or {}).get(row['key'])
        if isinstance(typed, dict):
            typed = typed.get('stem')
        if typed is not None:
            row['stem'] = sanitize_stem(_without_extension(typed, '.xlsx'))
            row['override'] = True
    planned = _plan_rows(output, root, existing_policy)
    return other_rows + planned


def queue_to_jobs(rows, options=None):
    """Serialize selected planned rows into ExportJob-compatible job payloads."""
    jobs = []
    for row in rows:
        if not row.get('is_selected', True):
            continue
        if row.get('problems'):
            raise ValueError(row.get('problem') or 'Export List contains an invalid path.')
        fmt = row['format']
        job_fmt = 'xlsx' if fmt == 'schedules' else fmt
        flat_options = copy.deepcopy((options or {}).get(fmt, (options or {}).get(job_fmt, {})))
        flat_options.update(row.get('options', {}))
        row_keys = list(row.get('row_keys', [row['key']]))
        if row['key'] not in row_keys:
            row_keys.append(row['key'])
        jobs.append({'format': job_fmt, 'member_ids': list(row['member_ids']),
                     'primary_stem': row['stem'], 'target_folder': row['folder'],
                     'options': flat_options, 'job_id': row['key'], 'key': row['key'],
                     'row_keys': row_keys})
    return jobs
