# -*- coding: utf-8 -*-
__title__ = 'Project Parameters'
__author__ = 'Omar Abdelaziz'
__persistentengine__ = True  # Keep unresolved Pending transaction references alive.
__doc__ = """Version = 1.0.0.0
Date    = 22.11.2026

Review project parameter bindings, add categories and create shared parameters.

How-To:
1. Search or filter the grid; select a parameter to review its locked binding.
2. Tick unbound categories and stage additions, or tick rows and Add categories.
3. Choose New from shared parameter file, browse definitions and stage creation.
4. Export the project list to Excel; add category names separated by semicolons.
5. Import, review the plan, then Stage preview. Apply writes the staged changes.
6. Read the report and reopened status. Save or sync the project yourself.
7. Restart Revit after installing the new shared modules.

Last Updates:
- [29.12.2026] pending test -- Tick boxes: one click ticks; Shift-click on a box ticks every row from the last clicked box to this one, in the order on screen; a click on a box in highlighted rows changes them all and keeps the highlight.
- [22.11.2026] pending test -- Grid: Shift+click selects a range of rows, Space ticks/unticks the selected rows.
- [22.11.2026] pending test -- First build: additive bindings, shared creation and Excel preview
"""
import os

from bainona.ids import id_int, make_id
from bainona.transactions import commit, assimilate, safe_rollback, CommitFailed, TransactionStatus
from bainona import project_params as adapter
from bainona import project_params_logic as logic

DB = None  # Explicitly populated in main; offline tests inject a Revit double.
_pending_refs = []  # Retain unresolved transactions; never Dispose/RollBack after Pending.


def _editable(doc, definition):
    if doc.IsReadOnly or doc.IsLinked or doc.IsFamilyDocument:
        raise ValueError('This document cannot be edited by Project Parameters')
    if doc.IsWorkshared and definition is not None:
        if DB.WorksharingUtils.GetCheckoutStatus(doc, definition.Id) == DB.CheckoutStatus.OwnedByOtherUser:
            raise ValueError('Parameter is owned by another user')
        status = DB.WorksharingUtils.GetModelUpdatesStatus(doc, definition.Id)
        if status in (DB.ModelUpdatesStatus.UpdatedInCentral, DB.ModelUpdatesStatus.DeletedInCentral):
            raise ValueError('Parameter is not current with central; reload latest first')


def _category_set(app, doc, ids, existing=()):
    result = app.Create.NewCategorySet()
    inserted = set()
    for category in existing:
        result.Insert(category)
        inserted.add(id_int(category.Id))
    for number in sorted(set(ids) - inserted):
        category = DB.Category.GetCategory(doc, make_id(number))
        if category is None or not category.AllowsBoundParameters:
            raise ValueError('Category no longer allows bound parameters: ' + str(number))
        result.Insert(category)
    return result


def _new_binding(app, kind, categories):
    if kind == 'instance':
        return app.Create.NewInstanceBinding(categories)
    if kind == 'type':
        return app.Create.NewTypeBinding(categories)
    raise ValueError('Unsupported binding kind')


def _create(app, doc, change, binding, group_id):
    """Resolve the GUID afresh; SP setting is restored BEFORE commit can be Pending."""
    saved = app.SharedParametersFilename
    try:
        app.SharedParametersFilename = change['sp_file']
        source = app.OpenSharedParameterFile()
        if source is None:
            raise ValueError('Shared parameter file is unavailable')
        matches = [d for g in source.Groups for d in g.Definitions
                   if str(d.GUID).lower() == change['guid']]
        if len(matches) != 1:
            raise ValueError('Shared GUID missing or duplicated in source file')
        definition = matches[0]
        label, type_id = adapter.data_type(definition, DB)
        if definition.Name != change['name'] or type_id != change['data_type_id']:
            raise ValueError('Shared definition changed since preview; load it again')
        if not doc.ParameterBindings.Insert(definition, binding, group_id):
            raise ValueError('Insert returned False')
        if change.get('vary_by_group'):
            element = DB.SharedParameterElement.Lookup(doc, definition.GUID)
            if element is None:
                raise ValueError('Created shared definition could not be resolved')
            internal = element.GetDefinition()
            if not hasattr(internal, 'SetAllowVaryBetweenGroups'):
                raise ValueError('Vary by group is unavailable in this Revit version')
            internal.SetAllowVaryBetweenGroups(doc, True)
    finally:
        adapter.restore_sp_file(app, saved)


def _verify(rows, expected):
    actual = dict((r['key'], r) for r in rows)
    for key, wanted in expected.items():
        got = actual.get(key)
        if got is None:
            raise ValueError('Binding missing after commit: ' + wanted['name'])
        for field in ('name', 'binding', 'group', 'guid', 'data_type_id', 'vary_by_group'):
            if got.get(field) != wanted.get(field):
                raise ValueError('Read-back mismatch for {0}: {1}'.format(wanted['name'], field))
        if not set(wanted['category_ids']).issubset(set(got['category_ids'])):
            raise ValueError('Read-back missing categories: ' + wanted['name'])


def apply_plan(app, doc, requests, groups, catalog):
    """One group, one transaction per parameter. Pending returns without another API call."""
    report = [dict(key=c['key'], name=c['name'], action=c['action'], status='Not run', note='')
              for c in requests]
    result = dict(report=report, pending=False, success_keys=[], count=0)
    _editable(doc, None)
    before, entries = adapter.scan_bindings(doc, DB)
    categories = adapter.category_rows(doc)
    allowed = set(c['id'] for c in categories if c['allows'])
    checked = logic.plan_changes(before, requests, categories, allowed, catalog,
                                 adapter.reserved_rows(doc, DB))
    if checked['errors']:
        for line in report:
            line.update(status='Refused', note=u'; '.join(checked['errors']))
        return result
    # Keys make independent row failures/report ordering unambiguous.
    indexed = dict((r['key'], r) for r in report)
    old = dict((r['key'], r) for r in before)
    expected, committed = {}, []
    group = DB.TransactionGroup(doc, 'Project Parameters')
    try:
        if group.Start() != TransactionStatus.Started:
            raise ValueError('Could not start the transaction group')
        for change in checked['changes']:
            key = change['key']
            line = indexed[key]
            tx = None
            try:
                # A preceding row rollback can invalidate cached API objects.
                fresh_rows, entries = adapter.scan_bindings(doc, DB)
                old = dict((r['key'], r) for r in fresh_rows)
                entry = entries.get(key)
                _editable(doc, entry['definition'] if entry else None)
                if change['action'] == 'add_categories':
                    definition = entry['definition']
                    # Includes every original category, even historical categories
                    # which Revit no longer offers for new bindings.
                    previous = [DB.Category.GetCategory(doc, make_id(n)) for n in old[key]['category_ids']]
                    if any(c is None for c in previous):
                        raise ValueError('An existing category could not be resolved')
                    category_set = _category_set(app, doc, change['category_ids'], previous)
                    binding = _new_binding(app, old[key]['binding'], category_set)
                    wanted = dict(old[key])
                    wanted['category_ids'] = sorted(set(old[key]['category_ids']) | set(change['category_ids']))
                else:
                    if change['group'] not in groups:
                        raise ValueError('Parameter group is unavailable in this Revit version')
                    category_set = _category_set(app, doc, change['category_ids'])
                    binding = _new_binding(app, change['binding'], category_set)
                    wanted = dict(change)
                tx = DB.Transaction(doc, 'Project Parameters: ' + change['name'])
                if tx.Start() != TransactionStatus.Started:
                    raise ValueError('Could not start the parameter transaction')
                if change['action'] == 'add_categories':
                    # Same kind and original group, never the user's creation controls.
                    if not doc.ParameterBindings.ReInsert(definition, binding, entry['group_id']):
                        raise ValueError('ReInsert returned False')
                    # ReInsert can reset this flag; preserve True without ever setting False.
                    if wanted['vary_by_group']:
                        fresh, fresh_entries = adapter.scan_bindings(doc, DB)
                        internal = fresh_entries[key]['definition']
                        if not internal.VariesAcrossGroups:
                            internal.SetAllowVaryBetweenGroups(doc, True)
                else:
                    _create(app, doc, change, binding, groups[change['group']])
                # Verify within the transaction as well, so mismatch can roll back this row.
                live_rows, unused = adapter.scan_bindings(doc, DB)
                _verify(live_rows, {key: wanted})
                commit(tx, 'Project Parameters: ' + change['name'])
            except CommitFailed as ex:
                if ex.status == TransactionStatus.Pending:
                    _pending_refs.extend([group, tx])
                    result['pending'] = True
                    for item in report:
                        if item['key'] in committed or item['key'] == key:
                            item.update(status='Unresolved', note='Pending commit; group remains unresolved. No further API calls.')
                        elif item['status'] == 'Not run':
                            item['note'] = 'Stopped before this parameter after a Pending commit.'
                    return result
                if tx is not None:
                    safe_rollback(tx)
                line.update(status='Failed', note=logic.text(ex))
                continue
            except adapter.SPFileRestoreError:
                if tx is not None:
                    safe_rollback(tx)
                result['stop'] = True
                raise
            except Exception as ex:
                if tx is not None:
                    safe_rollback(tx)
                line.update(status='Failed', note=logic.text(ex))
                continue
            # No reads, rollback, disposal or setting restoration can run after Pending.
            committed.append(key)
            expected[key] = wanted
            live_rows, entries = adapter.scan_bindings(doc, DB)
            _verify(live_rows, expected)
            old = dict((r['key'], r) for r in live_rows)
            line.update(status='Committed', note='Binding read back; awaiting transaction group')
        assimilate(group, 'Project Parameters')
    except CommitFailed as ex:
        if ex.status == TransactionStatus.Pending:
            _pending_refs.append(group)
            result['pending'] = True
            for line in report:
                if line['key'] in committed:
                    line.update(status='Unresolved', note='Pending transaction group; no further API calls.')
            return result
        rolled_back = ex.status == TransactionStatus.RolledBack or safe_rollback(group)
        for line in report:
            if line['key'] in committed:
                line.update(status='Rolled back' if rolled_back else 'Unresolved', note=logic.text(ex))
        return result
    except Exception as ex:
        rolled_back = safe_rollback(group)
        for line in report:
            if line['key'] in committed:
                line.update(status='Rolled back' if rolled_back else 'Unresolved', note=logic.text(ex))
        if not committed:
            for line in report:
                if line['status'] == 'Not run':
                    line.update(status='Failed', note=logic.text(ex))
        if result.get('stop'):
            for line in report:
                if line['status'] == 'Not run':
                    line.update(status='Stopped', note=logic.text(ex))
        return result
    # Count only after the group is finished and final bindings are verified.
    try:
        final_rows, unused = adapter.scan_bindings(doc, DB)
        _verify(final_rows, expected)
    except Exception as ex:
        for key in committed:
            indexed[key].update(status='Committed / unverified', note=logic.text(ex))
        return result
    for key in committed:
        indexed[key].update(status='Applied', note='Committed and binding verified; save/sync is manual.')
    for line in report:
        if line['status'] == 'Not run':
            line.update(status='Skipped', note='Already bound to every requested category')
    result.update(success_keys=committed, count=len(committed))
    return result


def _catalogs(app, requests, DB, known):
    paths = set(c['sp_file'] for c in requests if c['action'] == 'create')
    result = list(known)
    for path in paths:
        result = [c for c in result if c['sp_file'] != path] + adapter.read_catalog(app, path, DB)
    return result


def main():
    global DB
    from pyrevit import script, DB as revit_db
    from pp_window import ProjectParamsWindow
    DB = revit_db
    output = script.get_output()
    output.print_md('Project Parameters | Version = 1.0.0.0 | `{0}`'.format(os.path.abspath(__file__)))
    uiapp = __revit__  # noqa: F821
    uidoc = uiapp.ActiveUIDocument
    if uidoc is None:
        output.print_md('Open a Revit project first.')
        return
    doc, app = uidoc.Document, uiapp.Application
    if doc.IsFamilyDocument or doc.IsLinked:
        output.print_md('Open an editable project document.')
        return
    groups = adapter.group_options(DB)
    document_key = doc.ProjectInformation.UniqueId
    state = dict(staged=[], catalog=[], sp_file=app.SharedParametersFilename or '',
                 status='Review bindings, then stage additions. Save/sync is manual.', preview=None)
    while True:
        rows, unused = adapter.scan_bindings(doc, DB)
        categories = adapter.category_rows(doc)
        reserved = adapter.reserved_rows(doc, DB)
        window = ProjectParamsWindow(rows, categories, sorted(groups), document_key, reserved, state)
        if hasattr(uiapp, 'MainWindowHandle'):
            from System.Windows.Interop import WindowInteropHelper
            WindowInteropHelper(window).Owner = uiapp.MainWindowHandle
        window.ShowDialog()
        state = window.session
        action, payload = window.result_action, window.result_payload
        if not action:
            return
        try:
            if action == 'load_sp':
                loaded = adapter.read_catalog(app, payload, DB)
                state['catalog'] = [c for c in state['catalog'] if c['sp_file'] != payload] + loaded
                state['sp_file'] = payload
                state['status'] = 'Loaded {0} shared definitions. File setting restored.'.format(len(loaded))
                state['tab'] = 1
            elif action == 'import':
                state['preview'] = None
                workbook = logic.read_excel(payload)
                paths = set(r['SP File'] for r in workbook['records']
                            if r['Key'] not in set(x['key'] for x in rows) and r['SP File'])
                catalog = list(state['catalog'])
                for path in paths:
                    catalog = [c for c in catalog if c['sp_file'] != path] + adapter.read_catalog(app, path, DB)
                state['catalog'] = catalog
                state['preview'] = logic.import_plan(workbook, rows, categories,
                    set(c['id'] for c in categories if c['allows']), document_key, catalog, reserved)
                state['tab'] = 2
                state['status'] = 'Excel preview ready. Review it before staging.'
            elif action == 'apply':
                catalog = _catalogs(app, state['staged'], DB, state['catalog'])
                result = apply_plan(app, doc, state['staged'], groups, catalog)
                output.print_table([[r['name'], r['action'], r['status'], r['note']] for r in result['report']],
                                   columns=['Parameter', 'Action', 'Result', 'Note'], title='Project Parameters')
                if result['pending']:
                    output.print_md('UNRESOLVED: Pending commit. Tool stopped; resolve Revit failure processing before reopening.')
                    return
                if result.get('stop'):
                    output.print_md('Stopped: the shared parameter file setting could not be restored. See report.')
                    return
                state['staged'] = [c for c in state['staged'] if c['key'] not in result['success_keys']]
                state['preview'] = None
                state['status'] = '{0} applied and verified; {1} staged remain. Save/sync is manual. See output report.'.format(
                    result['count'], len(state['staged']))
        except adapter.SPFileRestoreError as ex:
            output.print_md(logic.text(ex))
            return
        except Exception as ex:
            state['status'] = 'Action failed: ' + logic.text(ex)
            output.print_md(state['status'])


if __name__ == '__main__':
    from bainona.errors import run_tool
    run_tool(main, __title__)
