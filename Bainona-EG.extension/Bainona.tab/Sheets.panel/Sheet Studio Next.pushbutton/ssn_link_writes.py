# -*- coding: utf-8 -*-
"""Sheet Studio Excel link: save it, remove it, apply a sync. Call ONLY from Execute (via ssn_writes.run).

A sync is one undo step: changes to existing sheets first (a number that moves away
is then free), new sheets second, and last what was taken from Excel for each sheet.
The workbook itself is never opened here.
"""
import json
import time

from Autodesk.Revit import DB

from bainona.ids import make_id
from bainona.sheet_actions_logic import with_reasons
from bainona.sheet_studio_logic import counted
from bainona.transactions import assimilate, safe_rollback
from ssn_apply import (_blocked_reason, _fresh_rows, _label, _parameter, _pending, _unresolved_handles,
                       _write_parameter, _check_parameter, apply_edits)
from ssn_link_logic import finished_records, normalise_link
from ssn_link_store import holders, write_link, write_record
from ssn_new_writes import _create, _run
from ssn_writes import has_collections, new_report, run_group, step

try:
    text_type = unicode
except NameError:
    text_type = str


def _link_blocked(doc):
    return _blocked_reason(doc, holders(doc)[:1])


def save(doc, payload):
    link = normalise_link(json.loads(payload))
    if link is None:
        raise ValueError(u'The link settings are incomplete.')
    reason = _link_blocked(doc)
    if reason:
        raise ValueError(u'The link was not saved: {0}'.format(reason))
    report = new_report()
    run_group(doc, 'Sheet Studio: Excel link', report,
              lambda: step(doc, report, u'Link', lambda: write_link(doc, link) or True))
    report['summary'] = (u'Not linked: {0}'.format(report['skipped'][0][1]) if report['skipped'] else
                         u'Linked. Press Sync now to compare the sheets with Excel')
    return report


def remove(doc):
    """Only the link goes; no sheet is touched and the workbook stays as it is."""
    found = holders(doc)
    reason = _blocked_reason(doc, found)
    if reason:
        raise ValueError(u'The link was not removed: {0}'.format(reason))
    report = new_report()
    if found:
        run_group(doc, 'Sheet Studio: Remove Excel link', report, lambda: step(
            doc, report, u'Link', lambda: [doc.Delete(holder.Id) for holder in found]))
    report['summary'] = (u'The link was not removed: {0}'.format(report['skipped'][0][1]) if report['skipped'] else
                         u'Excel link removed. The sheets stay as they are')
    return report


def _new_sheet(doc, row, notes):
    """One sheet with its values from Excel; a value that cannot be written is named and not recorded."""
    sheet_id = _create(doc, row, None, {'kind': 'excel_link'}, notes)
    sheet = doc.GetElement(make_id(sheet_id))
    record = row['record']
    for key, value in sorted(row['values'].items()):
        try:
            param = _parameter(doc, sheet, key)
            _check_parameter(param, _write_parameter(param, value))
        except Exception as ex:
            notes.append(u'"{0}" was not written: {1}'.format(value, ex))
            record['values'].pop(row['fields'].get(key), None)
    write_record(sheet, record)
    return sheet_id


def _create_sheets(doc, rows, title_block):
    collections = has_collections()
    rows = [dict(row, collection_id=-1, title_block=title_block, view_ids=[], reason=u'') for row in rows]
    with_reasons(rows, _fresh_rows(doc, collections), collections)
    work = [(u'Sheet {0}'.format(row['number']), row['reason'],
             lambda notes, row=row: _new_sheet(doc, row, notes)) for row in rows]
    return _run(doc, 'Sheet Studio: New sheets from Excel', u'Created', 'sheet', work)


def _save_records(doc, records, link, details):
    """Remember what was taken, sheet by sheet, and when. Returns how many were only matched, not changed."""
    report = new_report()

    def record_one(item):
        sheet = doc.GetElement(make_id(item['id']))
        if not isinstance(sheet, DB.ViewSheet) or sheet.UniqueId != item['unique_id']:
            raise ValueError(u'the sheet no longer exists')
        reason = _blocked_reason(doc, [sheet])
        if reason:
            raise ValueError(reason)
        write_record(sheet, item['record'])
        return bool(item['fields'])

    def operation():
        for item in records:
            step(doc, report, u'Sheet {0}'.format(item['record']['number']), lambda item=item: record_one(item))
        reason = _link_blocked(doc)
        if reason:
            details.append(u'The time of this sync was not saved: {0}'.format(reason))
        else:
            step(doc, report, u'Time of this sync', lambda: write_link(doc, link))
    run_group(doc, 'Sheet Studio: Excel sync records', report, operation)
    details.extend(report['details'])
    return report['done'].count(False)


def sync(doc, payload):
    data = json.loads(payload)
    link = normalise_link(dict(data['link'], synced=time.strftime('%d/%m/%Y %H:%M'), stamp=data['stamp']))
    if link is None or not (data['create'] or data['edits'] or data['records']):
        raise ValueError(u'There is nothing to sync.')
    details, parts, new_ids, problems = [], [], [], []
    group = DB.TransactionGroup(doc, 'Sheet Studio: Excel sync')
    if group.Start() != DB.TransactionStatus.Started:
        raise RuntimeError(u'Revit did not start the Excel sync')
    try:
        applied = []
        if data['edits']:
            done = apply_edits(doc, [(edit['id'], edit['field'], edit['value'], edit.get('old'))
                                     for edit in data['edits']])
            applied = done['applied']
            details.extend(done['details'])
            problems.extend(done['details'])
            if applied:
                parts.append(u'{0} changed'.format(counted(len(set(sid for sid, field in applied)), 'sheet')))
        if data['create']:
            made = _create_sheets(doc, data['create'], data['title_block'])
            new_ids = made['new_ids']
            details.extend(made['details'])
            problems.extend(made['details'])
            if new_ids:
                parts.insert(0, u'{0} created'.format(counted(len(new_ids), 'sheet')))
        finished = finished_records(data['records'], applied)
        if finished or new_ids or applied:
            matched = _save_records(doc, finished, link, details)
            if matched:
                parts.append(u'{0} matched'.format(counted(matched, 'sheet')))
            assimilate(group)
        else:
            safe_rollback(group)
    except Exception as ex:
        if _pending(ex):
            _unresolved_handles.append(group)
            raise
        safe_rollback(group)
        raise
    if problems:
        parts.append(u'{0} to check ({1})'.format(len(problems), problems[0]))
    return {'summary': u'Excel sync: ' + (u' · '.join(parts) or u'nothing was changed'),
            'details': details, 'new_ids': new_ids}
