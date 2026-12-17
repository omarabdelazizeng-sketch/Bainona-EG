# -*- coding: utf-8 -*-
"""Revit-side Sheet Studio actions. Call only from the ExternalEvent Execute."""
from bainona.transactions import commit, assimilate, safe_rollback
from bainona.ids import make_id, id_int
from bainona.sheet_studio_logic import counted

ACTIONS = ('new_sheets', 'duplicate', 'rename', 'delete')

try:
    text_type = unicode
except NameError:
    text_type = str


def _sheet(doc, sid, DB):
    element = doc.GetElement(make_id(int(sid)))
    return element if isinstance(element, DB.ViewSheet) else None


def _all_numbers(doc, DB):
    return set(text_type(sheet.SheetNumber) for sheet in
               DB.FilteredElementCollector(doc).OfClass(DB.ViewSheet).ToElements())


def _row_tx(doc, label, operation, failures):
    from Autodesk.Revit.DB import SubTransaction
    sub = SubTransaction(doc)
    try:
        sub.Start()
        result = operation()
        commit(sub, label)
        return result
    except Exception as ex:
        safe_rollback(sub)
        failures.append(text_type(ex))
        return None


def _run_group(doc, title, operation):
    from Autodesk.Revit.DB import Transaction, TransactionGroup
    group = TransactionGroup(doc, title)
    transaction = None
    group_started = False
    try:
        group.Start()
        group_started = True
        transaction = Transaction(doc, title)
        transaction.Start()
        message = operation()
        if not message:
            safe_rollback(transaction)
            transaction = None
            safe_rollback(group)
            raise ValueError('No sheets could be changed. Refresh and check the selected rows.')
        commit(transaction, title)
        transaction = None
        assimilate(group, title)
        group_started = False
        return message
    except Exception:
        if transaction is not None:
            safe_rollback(transaction)
        if group_started:
            safe_rollback(group)
        raise


def _write_parameter(sheet, built_in, value):
    from Autodesk.Revit.DB import BuiltInParameter
    parameter = sheet.get_Parameter(getattr(BuiltInParameter, built_in))
    if parameter is None or parameter.IsReadOnly:
        raise ValueError('{0} is unavailable or read-only'.format(built_in))
    if not parameter.Set(value):
        raise ValueError('{0} rejected the value'.format(built_in))


def _new_sheets(doc, request, DB):
    _, count, start_number, name, type_id = request
    numbers = _all_numbers(doc, DB)
    created, failures = [], []
    def operation():
        for offset in range(int(count)):
            number = _increment(start_number, offset)
            def create_one(number=number):
                tb_id = DB.ElementId.InvalidElementId if type_id is None else make_id(int(type_id))
                if type_id is not None:
                    title_type = doc.GetElement(tb_id)
                    if title_type is None or title_type.Category is None or id_int(title_type.Category.Id) != int(DB.BuiltInCategory.OST_TitleBlocks):
                        raise ValueError('The chosen title block type no longer exists.')
                sheet = DB.ViewSheet.Create(doc, tb_id)
                _write_parameter(sheet, 'SHEET_NUMBER', number)
                _write_parameter(sheet, 'SHEET_NAME', name or u'')
                if sheet.SheetNumber != number:
                    raise ValueError('Sheet number read-back did not match.')
                numbers.add(number)
                return sheet
            result = _row_tx(doc, 'Create sheet ' + number, create_one, failures)
            if result is not None:
                created.append(result)
        if not created:
            raise ValueError(u'No new sheets were created; {0} failed. {1}'.format(
                len(failures), u'; '.join(failures[:3]) or u'Check the title block and requested numbers.'))
        return u'Created {0}; {1} failed'.format(counted(len(created), 'sheet'), len(failures))
    message = _run_group(doc, 'Sheet Studio: New sheets', operation)
    return message + (u' · ' + u'; '.join(failures[:3]) if failures else u'')


def _increment(value, offset):
    import re
    value = text_type(value or u'')
    match = re.match(u'^(.*?)([0-9]+)$', value)
    if match:
        return u'{0}{1:0{2}d}'.format(match.group(1), int(match.group(2)) + offset, len(match.group(2)))
    return u'{0}{1}'.format(value, offset)


def _duplicate(doc, request, DB):
    import bec_sheet_engine
    _, source_ids, copies, mode, suffix = request
    if mode not in ('empty', 'views', 'detailing') or not 1 <= int(copies) <= 10:
        raise ValueError('Duplicate options are invalid.')
    numbers = _all_numbers(doc, DB)
    created, failures, missing = [], [], []
    option = {'views': DB.ViewDuplicateOption.Duplicate,
              'detailing': DB.ViewDuplicateOption.WithDetailing}.get(mode)
    def operation():
        for sid in source_ids:
            source = _sheet(doc, sid, DB)
            if source is None:
                missing.append(sid)
                continue
            for index in range(int(copies)):
                previous_numbers = set(numbers)
                def duplicate_one(source=source, sid=sid, copy_index=index):
                    if source.IsPlaceholder:
                        target = DB.ViewSheet.CreatePlaceholder(doc)
                        desired = text_type(source.SheetNumber) + text_type(suffix)
                        if copy_index:
                            desired += u'-{0}'.format(copy_index + 1)
                        if desired in numbers:
                            raise ValueError('Duplicate number already exists: {0}'.format(desired))
                        _write_parameter(target, 'SHEET_NUMBER', desired)
                        _write_parameter(target, 'SHEET_NAME', text_type(source.Name))
                        if hasattr(source, 'SheetCollectionId') and id_int(source.SheetCollectionId) not in (None, -1):
                            target.SheetCollectionId = source.SheetCollectionId
                        numbers.add(desired)
                        return target
                    opts = {'duplicate_views': False, 'keep_legends': mode != 'empty',
                            'keep_schedules': mode != 'empty', 'copy_revisions': True,
                            'copy_tb_params': False}
                    target, errors = bec_sheet_engine.duplicate_sheet(doc, source, opts, numbers)
                    if errors:
                        raise ValueError('; '.join(text_type(e) for e in errors))
                    desired = text_type(source.SheetNumber) + text_type(suffix)
                    if copy_index:
                        desired += u'-{0}'.format(copy_index + 1)
                    if desired in numbers:
                        raise ValueError('Duplicate number already exists: {0}'.format(desired))
                    _write_parameter(target, 'SHEET_NUMBER', desired)
                    numbers.add(desired)
                    if hasattr(source, 'SheetCollectionId') and id_int(source.SheetCollectionId) not in (None, -1):
                        target.SheetCollectionId = source.SheetCollectionId
                    if mode != 'empty':
                        for viewport_id in source.GetAllViewports():
                            viewport = doc.GetElement(viewport_id)
                            view = doc.GetElement(viewport.ViewId) if viewport is not None else None
                            if view is None or view.ViewType == DB.ViewType.Legend:
                                continue
                            if not view.CanViewBeDuplicated(option):
                                raise ValueError('View "{0}" cannot be duplicated in this mode.'.format(view.Name))
                            duplicate_id = view.Duplicate(option)
                            DB.Viewport.Create(doc, target.Id, duplicate_id, viewport.GetBoxCenter())
                    return target
                result = _row_tx(doc, 'Duplicate sheet {0}'.format(sid), duplicate_one, failures)
                if result is not None:
                    created.append(result)
                else:
                    numbers.clear()
                    numbers.update(previous_numbers)
        if not created:
            detail = failures[:3] + [u'Sheet id {0} no longer exists'.format(sid) for sid in missing[:3]]
            raise ValueError(u'No sheets were duplicated; {0}.'.format(
                u'; '.join(detail) or u'check the duplicate options and source sheets'))
        return u'Duplicated {0}; {1} failed; {2} missing'.format(
            counted(len(created), 'sheet'), len(failures), len(missing))
    message = _run_group(doc, 'Sheet Studio: Duplicate sheets', operation)
    detail = failures + ([u'Sheet id {0} no longer exists'.format(sid) for sid in missing])
    return message + (u' · ' + u'; '.join(detail[:3]) if detail else u'')


def _rename(doc, request, DB):
    _, field, edits = request
    parameter_key = 'SHEET_NUMBER' if field == 'number' else 'SHEET_NAME'
    failures, missing, changed = [], [], []
    def operation():
        for sid, value in edits:
            sheet = _sheet(doc, sid, DB)
            if sheet is None:
                missing.append(sid)
                continue
            def rename_one(sheet=sheet, value=value):
                _write_parameter(sheet, parameter_key, text_type(value).strip())
                return sheet
            result = _row_tx(doc, 'Rename sheet {0}'.format(sid), rename_one, failures)
            if result is not None:
                changed.append(sid)
        if not changed:
            detail = failures[:3] + [u'Sheet id {0} no longer exists'.format(sid) for sid in missing[:3]]
            raise ValueError(u'No sheets were renamed; {0}.'.format(
                u'; '.join(detail) or u'refresh and check the selected rows'))
        return u'Renamed {0}; {1} failed; {2} missing'.format(
            counted(len(changed), 'sheet'), len(failures), len(missing))
    message = _run_group(doc, 'Sheet Studio: Rename sheets', operation)
    detail = failures + ([u'Sheet id {0} no longer exists'.format(sid) for sid in missing])
    return message + (u' · ' + u'; '.join(detail[:3]) if detail else u'')


def _delete(doc, request, DB):
    _, sheet_ids = request
    failures, missing, deleted = [], [], []
    def operation():
        for sid in sheet_ids:
            sheet = _sheet(doc, sid, DB)
            if sheet is None:
                missing.append(sid)
                continue
            result = _row_tx(doc, 'Delete sheet {0}'.format(sid),
                             lambda sheet=sheet: doc.Delete(sheet.Id), failures)
            if result is not None:
                deleted.append(sid)
        if not deleted:
            detail = failures[:3] + [u'Sheet id {0} no longer exists'.format(sid) for sid in missing[:3]]
            raise ValueError(u'No sheets were deleted; {0}.'.format(
                u'; '.join(detail) or u'refresh and check the selected rows'))
        return u'Deleted {0}; {1} failed; {2} missing'.format(
            counted(len(deleted), 'sheet'), len(failures), len(missing))
    message = _run_group(doc, 'Sheet Studio: Delete sheets', operation)
    detail = failures + ([u'Sheet id {0} no longer exists'.format(sid) for sid in missing])
    return message + (u' · ' + u'; '.join(detail[:3]) if detail else u'')


def run(doc, request):
    """Apply one action request from Execute and return a footer message."""
    if not request or request[0] not in ACTIONS:
        raise ValueError('Unknown Sheet Studio action request.')
    from Autodesk.Revit import DB
    action = request[0]
    if action == 'new_sheets':
        return _new_sheets(doc, request, DB)
    if action == 'duplicate':
        return _duplicate(doc, request, DB)
    if action == 'rename':
        return _rename(doc, request, DB)
    return _delete(doc, request, DB)
