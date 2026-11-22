# -*- coding: utf-8 -*-
__title__ = 'Parameter Link'
__author__ = 'Omar Abdelaziz'
__doc__ = """Version = 1.0.0.0
Date    = 21.11.2026

Copy or combine parameter values into a target parameter by saved rules.

How-To:
1. Add or select a rule, and set Instances or Types.
2. Pick the categories to target.
3. Build parts from parameters and text with an optional separator.
4. Choose a target parameter (String or Integer) and review live preview.
5. Tick rules and click Run ticked rules.

Last Updates:
- [21.11.2026] pending test -- First build: rule-based parameter combiner
"""

import os
import sys
import traceback

from pyrevit import script as pyscript

import clr
clr.AddReference('PresentationFramework')
clr.AddReference('System.Windows.Forms')

from Autodesk.Revit import DB
from System import Enum, Guid

from bainona.ids import id_int, make_id
from bainona.transactions import commit, assimilate, safe_rollback, CommitFailed
import bainona.data_link_collect as collect
import bainona.data_link_logic as dl_logic
import bainona.parameter_link_logic as pl_logic
from pl_window import ParameterLinkWindow


def _resolve_parameter_by_key(doc, element, key):
    """HARD RULE: never look up a parameter by name for a write (no LookupParameter).
    Resolve by key:
    builtin -> get_Parameter(BuiltInParameter)
    guid -> get_Parameter(Guid)
    parameter:<id> -> get_Parameter(ParameterElement.GetDefinition())
    """
    if element is None:
        return None
    kind, identity = pl_logic.parse_column_id(key)
    if ':' in kind:
        kind, identity = kind.split(':', 1)

    if kind == 'builtin':
        bip = Enum.ToObject(DB.BuiltInParameter, int(identity))
        return element.get_Parameter(bip)
    elif kind == 'guid':
        guid = Guid(identity)
        return element.get_Parameter(guid)
    elif kind == 'parameter':
        pe = doc.GetElement(make_id(identity))
        if isinstance(pe, DB.ParameterElement):
            defn = pe.GetDefinition()
            if defn is not None:
                return element.get_Parameter(defn)
        return None
    else:
        return None


def execute_rules(doc, uidoc, scope, rules):
    """Execute ticked rules inside one TransactionGroup with 100-element transactions.

    Returns (rule_reports, stop_pending) where stop_pending indicates a CommitFailed
    with TransactionStatus.Pending occurred.
    """
    rule_reports = []
    stop_pending = False

    tg = DB.TransactionGroup(doc, 'Parameter Link')
    tg.Start()

    try:
        for rule in rules:
            target_cid = rule.get('target', u'')
            target_key, target_owner = pl_logic.parse_column_id(target_cid)
            cat_ids = rule.get('category_ids', [])
            rows_mode = rule.get('rows_mode', 'instances')

            rule_report = {
                'rule_name': rule.get('name', u'Rule'),
                'target': target_cid,
                'scope': scope,
                'written': 0,
                'unchanged': 0,
                'skipped': 0,
                'skipped_reasons': {},
                'problems': 0,
                'problem_details': [],
            }

            if not target_cid or not cat_ids:
                rule_report['problems'] += 1
                rule_report['problem_details'].append(('rule', u'Missing target or categories'))
                rule_reports.append(rule_report)
                continue

            # Scope elements
            all_scope_ids = collect.scope_element_ids(doc, uidoc, scope)
            if rows_mode == 'types':
                element_ids = collect.collect_type_ids(doc, cat_ids)
            else:
                wanted_cats = set(cat_ids)
                element_ids = []
                for eid in all_scope_ids:
                    elem = doc.GetElement(eid)
                    if elem is not None and elem.Category is not None:
                        if str(id_int(elem.Category.Id)) in wanted_cats:
                            element_ids.append(eid)

            if not element_ids:
                rule_reports.append(rule_report)
                continue

            # Needed specs
            needed_cids = set()
            needed_cids.add(target_cid)
            for p in rule.get('parts', []):
                if p.get('kind') == 'param':
                    needed_cids.add(p.get('column_id', u''))

            needed_specs = []
            for cid in needed_cids:
                key, owner = pl_logic.parse_column_id(cid)
                needed_specs.append({'key': key, 'owner': owner})

            # Read rows
            rows = collect.read_rows(doc, element_ids, needed_specs, rows_mode)

            # Compose & candidate staging
            candidates = []
            for row in rows:
                uid = row.get('unique_id', u'')
                value, problem = pl_logic.compose(row, rule)
                current = dl_logic.cell_text(row, target_cid)

                if problem is not None:
                    rule_report['problems'] += 1
                    rule_report['problem_details'].append((uid, problem))
                    continue

                if str(value) == str(current):
                    rule_report['unchanged'] += 1
                    continue

                candidates.append({
                    'unique_id': uid,
                    'value': value,
                    'current': current,
                    'element_id': row.get('element_id'),
                })

            # Transactions in chunks of 100 elements
            chunks = [candidates[i:i + 100] for i in range(0, len(candidates), 100)]
            for chunk in chunks:
                t = DB.Transaction(doc, u'Parameter Link — {0}'.format(rule.get('name', u'Rule')))
                staged_in_chunk = []
                try:
                    t.Start()
                    for item in chunk:
                        uid = item['unique_id']
                        element = doc.GetElement(uid)
                        if element is None:
                            rule_report['skipped'] += 1
                            rule_report['skipped_reasons']['Element no longer available'] = (
                                rule_report['skipped_reasons'].get('Element no longer available', 0) + 1
                            )
                            continue

                        # Type target on instance row -> resolve to ElementType
                        target_element = element
                        if target_owner == 'type' and not isinstance(element, DB.ElementType):
                            type_id = element.GetTypeId()
                            if id_int(type_id) not in (None, -1):
                                target_element = doc.GetElement(type_id)
                            else:
                                target_element = None

                        if target_element is None:
                            rule_report['skipped'] += 1
                            rule_report['skipped_reasons']['Type element not found'] = (
                                rule_report['skipped_reasons'].get('Type element not found', 0) + 1
                            )
                            continue

                        # Worksharing checkout status
                        if doc.IsWorkshared:
                            status = DB.WorksharingUtils.GetCheckoutStatus(doc, target_element.Id)
                            if status == DB.CheckoutStatus.OwnedByOtherUser:
                                rule_report['skipped'] += 1
                                rule_report['skipped_reasons']['Owned by other user'] = (
                                    rule_report['skipped_reasons'].get('Owned by other user', 0) + 1
                                )
                                continue

                        # Parameter lookup strictly by key
                        param = _resolve_parameter_by_key(doc, target_element, target_key)
                        if param is None:
                            rule_report['skipped'] += 1
                            rule_report['skipped_reasons']['Target parameter not found on element'] = (
                                rule_report['skipped_reasons'].get('Target parameter not found on element', 0) + 1
                            )
                            continue

                        if param.IsReadOnly:
                            rule_report['skipped'] += 1
                            rule_report['skipped_reasons']['Target parameter is read-only'] = (
                                rule_report['skipped_reasons'].get('Target parameter is read-only', 0) + 1
                            )
                            continue

                        val_to_set = item['value']
                        storage = param.StorageType

                        if storage == DB.StorageType.String:
                            live_val = param.AsString() or u''
                            if live_val == val_to_set:
                                rule_report['unchanged'] += 1
                                continue
                            param.Set(val_to_set)
                            read_back = param.AsString() or u''
                            if read_back != val_to_set:
                                rule_report['problems'] += 1
                                rule_report['problem_details'].append(
                                    (uid, u'Read-back mismatch (expected {0}, got {1})'.format(val_to_set, read_back))
                                )
                                continue
                        elif storage == DB.StorageType.Integer:
                            live_val = param.AsInteger()
                            if live_val == int(val_to_set):
                                rule_report['unchanged'] += 1
                                continue
                            param.Set(int(val_to_set))
                            read_back = param.AsInteger()
                            if read_back != int(val_to_set):
                                rule_report['problems'] += 1
                                rule_report['problem_details'].append(
                                    (uid, u'Read-back mismatch (expected {0}, got {1})'.format(val_to_set, read_back))
                                )
                                continue
                        else:
                            rule_report['problems'] += 1
                            rule_report['problem_details'].append(
                                (uid, u'Unsupported parameter storage type: {0}'.format(storage))
                            )
                            continue

                        staged_in_chunk.append(uid)

                    # Commit chunk transaction
                    commit(t)
                    # Count as written ONLY after commit succeeds
                    rule_report['written'] += len(staged_in_chunk)

                except CommitFailed as cf:
                    if getattr(cf, 'status', None) == DB.TransactionStatus.Pending:
                        # Pending: Revit still owns the outcome; no rollback, no further API calls.
                        stop_pending = True
                        raise
                    else:
                        safe_rollback(t)
                        rule_report['problems'] += len(staged_in_chunk)
                        rule_report['problem_details'].append(
                            ('batch', u'Transaction rolled back by Revit: {0}'.format(cf))
                        )
                except Exception as ex:
                    safe_rollback(t)
                    rule_report['problems'] += len(chunk)
                    rule_report['problem_details'].append(('batch', str(ex)))

            rule_reports.append(rule_report)

        if not stop_pending:
            assimilate(tg)

    except CommitFailed as cf:
        if getattr(cf, 'status', None) == DB.TransactionStatus.Pending:
            stop_pending = True  # leave the group alone after Pending
        else:
            safe_rollback(tg)
    except Exception as ex:
        if not stop_pending:
            safe_rollback(tg)

    return rule_reports, stop_pending


def print_reports(output, rule_reports):
    output.print_md('# Parameter Link — Execution Report')
    output.print_md('| Rule | Scope | Target Parameter | Written | Unchanged | Skipped | Problems |')
    output.print_md('| :--- | :--- | :--- | :---: | :---: | :---: | :---: |')
    for rep in rule_reports:
        output.print_md(u'| {0} | {1} | `{2}` | **{3}** | {4} | {5} | {6} |'.format(
            rep['rule_name'], rep['scope'], rep['target'],
            rep['written'], rep['unchanged'], rep['skipped'], rep['problems']
        ))

    for rep in rule_reports:
        if rep['skipped_reasons']:
            output.print_md(u'### Skipped details for "{0}":'.format(rep['rule_name']))
            for reason, count in rep['skipped_reasons'].items():
                output.print_md(u'- **{0}**: {1} elements'.format(reason, count))
        if rep['problem_details']:
            output.print_md(u'### Problems for "{0}":'.format(rep['rule_name']))
            for uid, msg in rep['problem_details'][:20]:
                output.print_md(u'- Element `{0}`: {1}'.format(uid, msg))
            if len(rep['problem_details']) > 20:
                output.print_md(u'- ... and {0} more problems'.format(len(rep['problem_details']) - 20))


def main():
    output = pyscript.get_output()
    output.print_md('Parameter Link | Version = 1.0.0.0 | `{0}`'.format(os.path.abspath(__file__)))

    doc = __revit__.ActiveUIDocument.Document  # noqa: F821
    uidoc = __revit__.ActiveUIDocument  # noqa: F821

    summary_message = None
    last_ruleset = None

    while True:
        window = ParameterLinkWindow(doc, uidoc, initial_rule_set=last_ruleset, summary_message=summary_message)
        window.ShowDialog()

        if window.result_action != 'run' or not window.result_payload:
            break

        payload = window.result_payload
        ticked_rules = payload.get('rules', [])
        scope = payload.get('scope', 'model')
        last_ruleset = payload.get('rule_set')

        rule_reports, stop_pending = execute_rules(doc, uidoc, scope, ticked_rules)
        print_reports(output, rule_reports)

        total_written = sum(r['written'] for r in rule_reports)
        total_unchanged = sum(r['unchanged'] for r in rule_reports)
        total_skipped = sum(r['skipped'] for r in rule_reports)
        total_problems = sum(r['problems'] for r in rule_reports)

        summary_message = u'Run finished: {0} written, {1} unchanged, {2} skipped, {3} problems.'.format(
            total_written, total_unchanged, total_skipped, total_problems
        )

        if stop_pending:
            output.print_md('**[HALT] Revit transaction status was Pending. Execution halted.**')
            break


if __name__ == '__main__':
    from bainona.errors import run_tool
    run_tool(main, __title__)
