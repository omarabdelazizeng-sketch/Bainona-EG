# -*- coding: utf-8 -*-
"""Version = 1.0.0.0
Date    = 22.11.2026

Preview model cleanup candidates; delete only deliberately selected items.

How-To:
1. Review each group and its usage rule. Everything starts unticked.
2. Tick individual items or select a group; export CSV or Excel for review.
3. Type exactly DELETE and click Delete selected. Extra dependents are refused.
4. Review the per-group report and fresh scan. Undo restores the batch in one step.

Last Updates:
- [29.12.2026] pending test -- Tick boxes: one click ticks; Shift-click on a box ticks every row from the last clicked box to this one, in the order on screen; a click on a box in highlighted rows changes them all and keeps the highlight.
- [22.11.2026] pending test -- Grid: Shift+click selects a range of rows, Space ticks/unticks the selected rows.
- [22.11.2026] pending test -- Initial tool; strict per-item deletion and cascade checks.
"""
import io
import os
import sys

from bainona.ids import id_int, make_id, cat_id_equals
from bainona.transactions import commit, assimilate, safe_rollback, CommitFailed
from bainona.model_cleanup_logic import (
    GROUP_KEYS, LABELS, RULES, HELP, item, unused_reason, spatial_group,
    delete_plan, check_deleted, report, report_summary, export_rows, EXPORT_HEADERS)
from bainona.merge_purge_logic import text_type

__title__ = 'Model Cleanup'
__author__ = 'Omar Abdelaziz'
DB = None
_style_scanner = None
_pending_handles = []
STYLE_GROUPS = ('text', 'dimension', 'filled_region', 'line_pattern', 'fill_pattern')
VIEW_TYPES = ('FloorPlan', 'CeilingPlan', 'EngineeringPlan', 'AreaPlan', 'Section',
              'Elevation', 'Detail', 'DraftingView', 'ThreeD', 'Legend', 'Schedule',
              'Walkthrough', 'Rendering')


def _load_style_scanner():
    """Import the existing scanner verbatim; its __main__ guard prevents execution.

    No copied scanners, sys.path changes, or edits to Merge & Purge. Give this
    import a private module name so its DB injection cannot affect another tool.
    IronPython provides imp; CPython 3.13 uses importlib instead.
    """
    path = os.path.join(os.path.dirname(os.path.dirname(__file__)),
                        'Merge & Purge Styles.pushbutton', 'script.py')
    if sys.version_info[0] < 3:
        import imp
        module = imp.load_source('_bainona_mc_style_scanner', path)
    else:
        import importlib.util
        spec = importlib.util.spec_from_file_location('_bainona_mc_style_scanner', path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    module.DB = DB
    return module


def _collect(doc, class_name):
    cls = getattr(DB, class_name, None)
    if cls is None:
        raise RuntimeError('API unavailable: ' + class_name)
    return list(DB.FilteredElementCollector(doc).OfClass(cls))


def _name(element):
    try:
        return text_type(element.Name)
    except Exception:
        return text_type(DB.Element.Name.__get__(element))


def _row(element, group, detail='', uses=0, allowed=None, **facts):
    facts['used_by_count'] = uses
    reason = unused_reason(group, facts)
    # CanBeDeleted is an ElementType capability, not available on all Elements.
    if hasattr(element, 'CanBeDeleted') and not element.CanBeDeleted:
        reason = reason or 'Revit reports this type cannot be deleted.'
    return item(group, id_int(element.Id), element.UniqueId, _name(element), detail,
                uses, reason, allowed, **_facts_to_metadata(facts))


def _facts_to_metadata(facts):
    return dict((k, v) for k, v in facts.items() if k != 'used_by_count')


def _placements(doc):
    placed, sheets = {}, {}
    for viewport in _collect(doc, 'Viewport'):
        vid, sid = id_int(viewport.ViewId), id_int(viewport.SheetId)
        if vid is None or sid is None:
            raise RuntimeError('Unreadable viewport placement identity.')
        if sid <= 0:  # Viewport elements also exist outside sheet placement.
            continue
        placed[vid] = placed.get(vid, 0) + 1
        sheets[sid] = sheets.get(sid, 0) + 1
    for schedule in _collect(doc, 'ScheduleSheetInstance'):
        vid, sid = id_int(schedule.ScheduleId), id_int(schedule.OwnerViewId)
        if vid is None or sid is None:
            raise RuntimeError('Unreadable schedule placement identity.')
        if sid <= 0:
            continue
        placed[vid] = placed.get(vid, 0) + 1
        sheets[sid] = sheets.get(sid, 0) + 1
    return placed, sheets


def _ui_views(uidoc):
    # Failure here disables the affected group, never guesses that no UI is open.
    return id_int(uidoc.ActiveView.Id), set(id_int(v.ViewId) for v in uidoc.GetOpenUIViews())


def _scan_views(doc, uidoc, group):
    placed, sheet_uses = _placements(doc)
    active, opened = _ui_views(uidoc)
    rows = []
    if group in ('sheets', 'placeholders'):
        for sheet in _collect(doc, 'ViewSheet'):
            sid = id_int(sheet.Id)
            if bool(sheet.IsPlaceholder) != (group == 'placeholders'):
                continue
            if sheet_uses.get(sid, 0):
                continue
            rows.append(_row(sheet, group, 'Sheet {0}; no viewports or schedules'.format(
                sheet.SheetNumber), active=sid == active, open=sid in opened))
        return rows
    for view in _collect(doc, 'View'):
        vid = id_int(view.Id)
        if view.IsTemplate or text_type(view.ViewType) not in VIEW_TYPES or placed.get(vid, 0):
            continue
        # Revision/keynote schedules exist for Revit's own presentation, not cleanup.
        if text_type(view.ViewType) == 'Schedule':
            if not all(hasattr(view, p) for p in ('IsTitleblockRevisionSchedule', 'IsInternalKeynoteSchedule')):
                raise RuntimeError('Schedule system-view capabilities unavailable; view scan stopped.')
            if view.IsTitleblockRevisionSchedule or view.IsInternalKeynoteSchedule:
                continue
        primary = id_int(view.GetPrimaryViewId())
        dependents = [id_int(i) for i in view.GetDependentViewIds()]
        row = _row(view, group, '{0}; no sheet placement'.format(view.ViewType),
                   active=vid == active, open=vid in opened,
                   placed_dependents=any(placed.get(i, 0) for i in dependents),
                   delete_before=[primary] if primary and primary > 0 else [])
        # Active/open views and parents with placed dependents are excluded from
        # this opt-in group, rather than merely shown as tempting candidates.
        if not row['protected']:
            rows.append(row)
    return rows


def _scan_templates_filters(doc, group):
    uses, defaults = {}, {}
    views = _collect(doc, 'View')
    if group == 'templates':
        for view in views:
            tid = id_int(view.ViewTemplateId)
            if tid is None:
                raise RuntimeError('Unreadable template assignment.')
            uses[tid] = uses.get(tid, 0) + 1
        for view_type in _collect(doc, 'ViewFamilyType'):
            tid = id_int(view_type.DefaultTemplateId)
            if tid is None:
                raise RuntimeError('Unreadable default template assignment.')
            defaults[tid] = defaults.get(tid, 0) + 1
        return [_row(v, group, '{0} view assignments; {1} view-type defaults'.format(
            uses.get(id_int(v.Id), 0), defaults.get(id_int(v.Id), 0)),
            uses.get(id_int(v.Id), 0) + defaults.get(id_int(v.Id), 0))
                for v in views if v.IsTemplate]
    for view in views:
        # GetFilters throws on views not supporting visibility/graphics. The
        # documented capability avoids swallowing unexpected scan failures.
        if not view.AreGraphicsOverridesAllowed():
            continue
        for fid in view.GetFilters():
            fid = id_int(fid)
            if fid is None:
                raise RuntimeError('Unreadable filter reference.')
            uses[fid] = uses.get(fid, 0) + 1
    return [_row(f, group, 'References across views and templates', uses.get(id_int(f.Id), 0))
            for cls in ('ParameterFilterElement', 'SelectionFilterElement')
            for f in _collect(doc, cls)]


def _scan_cad(doc):
    rows, counts = [], {}
    for inst in _collect(doc, 'ImportInstance'):
        tid = id_int(inst.GetTypeId())
        if tid is None:
            raise RuntimeError('Unreadable CAD instance type.')
        counts[tid] = counts.get(tid, 0) + 1
        linked = bool(inst.IsLinked)
        scope = 'View-specific (owner {0})'.format(id_int(inst.OwnerViewId)) if inst.ViewSpecific else 'Model'
        rows.append(_row(inst, 'cad', '{0}; {1}; type {2}'.format(
            scope, 'link' if linked else 'import', tid), linked=linked))
    for cad_type in _collect(doc, 'CADLinkType'):
        if counts.get(id_int(cad_type.Id), 0) == 0:
            rows.append(_row(cad_type, 'cad', 'CAD type; 0 instances'))
    return rows


# Families in these categories are used through TYPE PARAMETERS (a wall sweep's
# profile, a level type's head, a view title type...), not through instances.
# Their use cannot be counted from elements, so they are never offered.
TYPE_REFERENCED_CATEGORIES = (
    'OST_ProfileFamilies', 'OST_LevelHeads', 'OST_GridHeads', 'OST_SectionHeads',
    'OST_ElevationMarks', 'OST_CalloutHeads', 'OST_ViewportLabel', 'OST_SpotElevSymbols',
    'OST_SpotCoordinateSymbols', 'OST_SpotSlopesSymbols', 'OST_DivisionProfiles',
    'OST_DetailComponents', 'OST_RepeatingDetailLines', 'OST_StairsCutMarks',
)


def _type_referenced_category_ids():
    ids = set()
    for name in TYPE_REFERENCED_CATEGORIES:
        bic = getattr(DB.BuiltInCategory, name, None)
        if bic is not None:
            ids.add(int(bic))
    return ids


def _scan_families(doc, group):
    # Count EVERY non-type element by its type (tags, detail items and annotation
    # symbols use family symbols without being FamilyInstances of a model family).
    counts = {}
    for element in DB.FilteredElementCollector(doc).WhereElementIsNotElementType():
        try:
            tid = id_int(element.GetTypeId())
        except Exception:
            raise RuntimeError('Unreadable element type during usage scan.')
        if tid is not None and tid > 0:
            counts[tid] = counts.get(tid, 0) + 1
    referenced_cats = _type_referenced_category_ids()
    rows = []
    # System families have no DB.Family and are never collected here.
    for family in _collect(doc, 'Family'):
        symbols = sorted(id_int(i) for i in family.GetFamilySymbolIds())
        if any(i is None or i <= 0 for i in symbols):
            raise RuntimeError('Unreadable family symbol identity.')
        total = sum(counts.get(i, 0) for i in symbols)
        if group == 'families' and total == 0:
            rows.append(_row(family, group, '0 instances; symbols: {0}'.format(
                ', '.join(text_type(i) for i in symbols) or '(none)'),
                allowed=_family_allowed(doc, family, symbols),
                internal_ids=_family_internals(doc, family, symbols), in_place=bool(family.IsInPlace),
                type_referenced=_family_cat(family) in referenced_cats))
        elif group == 'family_types' and total > 0:
            for sid in symbols:
                if counts.get(sid, 0) == 0:
                    symbol = doc.GetElement(make_id(sid))
                    if symbol is None:
                        raise RuntimeError('Family symbol missing during scan.')
                    rows.append(_row(symbol, group, '{0}; other symbols retain {1} instances'.format(
                        _name(family), total), allowed=[sid] + _internals(symbol),
                        internal_ids=_internals(symbol),
                        in_place=bool(family.IsInPlace),
                        type_referenced=_family_cat(family) in referenced_cats))
    return rows


def _internals(element):
    """A type's own category-less sub-elements (Merge & Purge scanner's rule)."""
    if _style_scanner is None:
        return []
    return _style_scanner._internal_ids(element)


def _family_internals(doc, family, symbols):
    internals = list(_internals(family))
    for sid in symbols:
        symbol = doc.GetElement(make_id(sid))
        if symbol is not None:
            internals.extend(_internals(symbol))
    return sorted(set(internals))


def _family_allowed(doc, family, symbols):
    """Family + its symbols + their own internals. Anything else Revit would
    cascade into (seen live: view family types, a dimension type) stays refused."""
    return sorted(set([id_int(family.Id)] + list(symbols) + _family_internals(doc, family, symbols)))


def _family_cat(family):
    cat = getattr(family, 'FamilyCategory', None)
    return id_int(cat.Id) if cat is not None else None


def _scan_spatial(doc, group):
    prefix = group.split('_')[0]
    category = getattr(DB.BuiltInCategory, dict(rooms='OST_Rooms', spaces='OST_MEPSpaces', areas='OST_Areas')[prefix])
    rows = []
    for element in _collect(doc, 'SpatialElement'):
        if not cat_id_equals(element.Category, category):
            continue
        has_location = element.Location is not None
        current = spatial_group(prefix, has_location, element.Area if has_location else None)
        if current == group:
            rows.append(_row(element, group, '{0}; {1}'.format(element.Number,
                'Location is None' if not has_location else 'Has location; Area == 0')))
    return rows


def _scan_group(doc, uidoc, group):
    if group in ('sheets', 'placeholders', 'views'):
        return _scan_views(doc, uidoc, group)
    if group in ('templates', 'filters'):
        return _scan_templates_filters(doc, group)
    if group == 'cad':
        return _scan_cad(doc)
    if group in ('families', 'family_types'):
        return _scan_families(doc, group)
    if group in STYLE_GROUPS:
        if _style_scanner is None:
            raise RuntimeError('Merge & Purge scanner is unavailable.')
        rows = []
        for style in _style_scanner._scan_kind(doc, group):
            if style['is_builtin'] or style['usage_count'] != 0:
                continue
            element = doc.GetElement(make_id(style['id']))
            if element is None:
                raise RuntimeError('Style missing during scan.')
            allowed = list(style.get('allowed_ids') or [style['id']])
            rows.append(_row(element, group, RULES[group], signature=style['signature'],
                             allowed=allowed,
                             internal_ids=[i for i in allowed if i != style['id']]))
        return rows
    return _scan_spatial(doc, group)


def _scan(doc, uidoc):
    rows, errors = [], []
    for group in GROUP_KEYS:
        try:
            rows.extend(_scan_group(doc, uidoc, group))
        except Exception as ex:
            # The whole affected group is omitted; partial reads are not zero uses.
            errors.append('{0}: {1}'.format(LABELS[group], text_type(ex)))
    return rows, errors


class SkipItem(Exception):
    pass


def _assert_editable(doc, allowed):
    if doc.IsWorkshared:
        for eid in allowed:
            if DB.WorksharingUtils.GetCheckoutStatus(doc, make_id(eid)) == DB.CheckoutStatus.OwnedByOtherUser:
                raise SkipItem('OwnedByOtherUser: {0}'.format(eid))


def _rollback(tx):
    safe_rollback(tx)
    try:
        return tx.GetStatus() in (DB.TransactionStatus.RolledBack, DB.TransactionStatus.Uninitialized)
    except Exception:
        return False


def _halt(group, tx, reports, reason):
    # Detached data only. Absolutely no API access after Pending, including Dispose.
    _pending_handles.extend([group, tx])
    for entry in reports:
        if entry['result'] == 'Deleted':
            entry.update(result='Unresolved', deleted_count=0, reason=reason)
    return reports, True


def _run_delete(doc, uidoc, rows, selected, confirmation):
    jobs = delete_plan(rows, selected, confirmation)
    reports = [report(row) for row in jobs]
    group = DB.TransactionGroup(doc, 'Model Cleanup')
    try:
        if group.Start() != DB.TransactionStatus.Started:
            raise RuntimeError('TransactionGroup did not start.')
        for pos, original in enumerate(jobs):
            entry = reports[pos]
            tx = None
            try:
                tx = DB.Transaction(doc, 'Model Cleanup [{0}]'.format(original['id']))
                if tx.Start() != DB.TransactionStatus.Started:
                    raise RuntimeError('Item transaction did not start.')
                # Identity and usage are re-resolved INSIDE EACH transaction.
                element = doc.GetElement(original['unique_id'])
                if element is None or id_int(element.Id) != original['id']:
                    raise SkipItem('Missing or identity changed since preview.')
                current = dict((r['unique_id'], r) for r in _scan_group(doc, uidoc, original['group']))
                fresh = current.get(original['unique_id'])
                if fresh is None or fresh['protected'] or fresh['used_by_count'] != 0:
                    raise SkipItem('now in use or no longer eligible' + (
                        ': ' + fresh['protected_reason'] if fresh else ''))
                if (fresh['name'] != original['name'] or
                        fresh.get('signature') != original.get('signature') or
                        fresh['allowed_ids'] != original['allowed_ids']):
                    raise SkipItem('Changed since preview; fresh review required.')
                _assert_editable(doc, original['allowed_ids'])
                deleted = [id_int(eid) for eid in doc.Delete(make_id(original['id']))]
                check_deleted(original, deleted)
                # Fail during regeneration before committing, while rollback is possible.
                doc.Regenerate()
                if any(doc.GetElement(make_id(eid)) is not None for eid in original['allowed_ids']):
                    raise RuntimeError('Deletion read-back failed.')
                commit(tx, 'Model Cleanup item')  # Explicit name: no API after Pending.
                entry.update(result='Deleted', deleted_count=len(deleted))
            except CommitFailed as ex:
                if ex.status == DB.TransactionStatus.Pending:
                    entry.update(result='Unresolved', reason='Pending; final outcome unknown.')
                    return _halt(group, tx, reports, 'Group unresolved after Pending.')
                if tx is None or not _rollback(tx):
                    entry.update(result='Unresolved', reason='Rollback unresolved; stopped.')
                    return _halt(group, tx, reports, 'Group rollback unresolved.')
                entry.update(result='Failed', reason=text_type(ex))
            except Exception as ex:
                if ex.__class__.__name__ == 'RegenerationFailedException':
                    # Corrupt document: roll back without further document reads, then stop.
                    if not _rollback(tx) or not _rollback(group):
                        entry.update(result='Unresolved', reason='Regeneration/rollback unresolved.')
                        return _halt(group, tx, reports, 'Regeneration/rollback unresolved.')
                    for previous in reports:
                        if previous['result'] == 'Deleted' or previous is entry:
                            previous.update(result='Failed', deleted_count=0,
                                            reason='Group rolled back: regeneration failed.')
                    return reports, True
                if tx is not None and not _rollback(tx):
                    entry.update(result='Unresolved', reason='Rollback unresolved: ' + text_type(ex))
                    return _halt(group, tx, reports, 'Group rollback unresolved.')
                entry.update(result='Skipped' if isinstance(ex, (SkipItem, ValueError)) else 'Failed',
                             reason=text_type(ex))
        assimilate(group, 'Model Cleanup')
    except CommitFailed as ex:
        if ex.status == DB.TransactionStatus.Pending:
            return _halt(group, None, reports, 'Pending assimilation; final outcome unknown.')
        if not _rollback(group):
            return _halt(group, None, reports, 'Group finalization/rollback unresolved.')
        for entry in reports:
            if entry['result'] == 'Deleted':
                entry.update(result='Failed', deleted_count=0, reason='Group not finalized: ' + text_type(ex))
    except Exception as ex:
        if not _rollback(group):
            return _halt(group, None, reports, 'Group rollback unresolved: ' + text_type(ex))
        for entry in reports:
            if entry['result'] in ('Deleted', 'Not run'):
                entry.update(result='Failed', deleted_count=0, reason='Group rolled back: ' + text_type(ex))
    return reports, False


def _print_report(output, reports):
    output.print_table(table_data=[[LABELS[r['group']], r['deleted'], r['skipped'], r['failed'],
                                    r['unresolved'], r['not_run']] for r in report_summary(reports)],
                       columns=['Group', 'Deleted items', 'Skipped', 'Failed', 'Unresolved', 'Not run'],
                       title='Model Cleanup summary')
    for group in GROUP_KEYS:
        entries = [r for r in reports if r['group'] == group]
        if entries:
            output.print_table(table_data=[[r['id'], r['name'], r['result'], r['reason'],
                                            r['deleted_count']] for r in entries],
                               columns=['Id', 'Name', 'Result', 'Reason', 'Deleted elements'],
                               title=LABELS[group])


def _csv_cell(value):
    value = text_type(value)
    # Prevent spreadsheet formula execution when a model name begins with = etc.
    if value.lstrip().startswith(('=', '+', '-', '@')):
        value = "'" + value
    return '"' + value.replace('"', '""') + '"'


def _export(path, rows, selected, errors):
    data = export_rows(rows, selected)
    if path.lower().endswith('.xlsx'):
        from bainona.xlsx_core import write_workbook
        write_workbook(path, [dict(name='Cleanup preview', headers=EXPORT_HEADERS, rows=data,
                                   column_widths=dict(enumerate([28, 18, 44, 40, 75, 12, 12, 55, 45]))),
                              dict(name='Rules and scan errors', headers=['Group', 'Rule / error'],
                                   rows=[['All', HELP]] + [[LABELS[k], RULES[k]] for k in GROUP_KEYS] +
                                        [['SCAN ERROR', e] for e in errors], column_widths={0: 30, 1: 130})])
    else:
        with io.open(path, 'w', encoding='utf-8') as stream:
            stream.write(u'\ufeff')
            for values in [EXPORT_HEADERS] + data:
                stream.write(u','.join(_csv_cell(v) for v in values) + u'\r\n')
    return path


def _main():
    global DB, _style_scanner
    from Autodesk.Revit import DB
    from pyrevit import script as pyscript, forms
    from mc_window import ModelCleanupWindow
    output = pyscript.get_output()
    output.print_md('**Model Cleanup 1.0.0.0 (pending test)**')
    output.print_md('Loaded: `{0}`'.format(os.path.abspath(__file__)))
    uidoc = __revit__.ActiveUIDocument  # noqa: F821
    if uidoc is None:
        output.print_md('Open an editable project first.')
        return
    doc = uidoc.Document
    if doc.IsFamilyDocument or doc.IsReadOnly:
        output.print_md('Open an editable project document first.')
        return
    _style_scanner = _load_style_scanner()
    state, status = {}, 'Read-only preview. Everything starts unticked.'
    while True:
        rows, errors = _scan(doc, uidoc)
        window = ModelCleanupWindow(rows, state, status, errors)
        window.ShowDialog()
        state = window.session_state
        if not window.result_action:
            return
        if window.result_action in ('csv', 'xlsx'):
            ext = window.result_action
            path = forms.save_file(file_ext=ext, default_name='Model Cleanup review.' + ext,
                                   title='Export full cleanup preview')
            if path:
                try:
                    _export(path, rows, window.result_payload, errors)
                    status = 'Exported full preview: ' + path
                except Exception as ex:
                    status = 'Export failed: ' + text_type(ex)
            continue
        try:
            reports, stopped = _run_delete(doc, uidoc, rows, window.result_payload, window.confirmation)
        except Exception as ex:
            status = 'No deletion started: ' + text_type(ex)
            continue
        _print_report(output, reports)
        if stopped:
            output.print_md('**Batch stopped. Resolve Revit failure processing and inspect the report. '
                            'Unresolved items are not counted as deleted.**')
            return  # Never refresh or reopen after Pending.
        done = sum(r['result'] == 'Deleted' for r in reports)
        status = '{0} of {1} selected items deleted. Review the per-group output report.'.format(done, len(reports))
        state['selected'] = []  # New review and typed confirmation required for every batch.


if __name__ == '__main__':
    _main()
