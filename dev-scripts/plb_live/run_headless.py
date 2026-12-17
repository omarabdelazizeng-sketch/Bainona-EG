# -*- coding: utf-8 -*-
"""ExternalEvent body: execute the real Panel Load Bridge with fake windows.

Harness globals: uiapp, doc, inputs, out. Run inside Revit's valid API context.
The production script and its Revit logic are loaded unchanged from the worktree.
"""

import imp
import os
import re
import sys
import traceback


def _log(message):
    out.append(unicode(message))


def _step(label, callback):
    _log('[STEP] {0}'.format(label))
    try:
        result = callback()
        _log('[OK] {0}'.format(label))
        return result
    except Exception as ex:
        _log('[FAIL] {0}: {1}'.format(label, ex))
        _log(traceback.format_exc())
        return None


class _Output(object):
    def print_md(self, message):
        _log('[TOOL] {0}'.format(message))


class _Dialogs(object):
    # Answer for the capacity prompt ("may not have room"); Yes elsewhere.
    capacity_answer = None

    @staticmethod
    def Show(*args):
        message = args[1] if len(args) > 1 else (args[0] if args else '<empty dialog>')
        _log('[TaskDialog] {0}'.format(message))
        if 'may not have room' in str(message) and _Dialogs.capacity_answer is not None:
            _log('[TaskDialog answer] capacity prompt -> {0}'.format(_Dialogs.capacity_answer))
            return _Dialogs.capacity_answer
        return _Dialogs.Yes


_Dialogs.Yes = None
_Dialogs.No = None


def _name(element):
    # IronPython cannot read .Name on ElementType subclasses (AttributeError:
    # Name); Element.Name.GetValue works for every element.
    try:
        return DB.Element.Name.GetValue(element)
    except Exception:
        pass
    try:
        return element.Name
    except Exception:
        try:
            return element.Symbol.Name
        except Exception:
            return '<unnamed>'


def _panel_name(panel):
    try:
        parameter = panel.get_Parameter(DB.BuiltInParameter.RBS_ELEC_PANEL_NAME)
        return parameter.AsString() if parameter else _name(panel)
    except Exception:
        return _name(panel)


def _param_double(element, name):
    try:
        parameter = element.LookupParameter(name)
        return parameter.AsDouble() if parameter else None
    except Exception:
        return None


def _panel_total(panel):
    try:
        parameter = panel.get_Parameter(DB.BuiltInParameter.RBS_ELEC_PANEL_TOTALLOAD_PARAM)
        return parameter.AsDouble() if parameter else None
    except Exception:
        return None


def _panels(document):
    return list(DB.FilteredElementCollector(document)
                .OfCategory(DB.BuiltInCategory.OST_ElectricalEquipment)
                .WhereElementIsNotElementType().ToElements())


def _tagged_panels(document, module):
    result = []
    for panel in _panels(document):
        try:
            text = module._comments(panel) or ''
            if text.startswith(module.COMMENTS_TAG + '|'):
                result.append((panel, text))
        except Exception:
            continue
    return result


def _carrier_report(panel):
    carriers = []
    for element in DB.FilteredElementCollector(doc).OfClass(DB.FamilyInstance).WhereElementIsNotElementType().ToElements():
        try:
            family = element.Symbol.Family.Name
            if not family.startswith('PLB_Load_'):
                continue
            feeder = module.elec.feeder_circuit(element)
            if feeder is not None and feeder.BaseEquipment is not None and feeder.BaseEquipment.Id == panel.Id:
                carriers.append((family, _param_double(element, 'BEC Bridge Load')))
        except Exception:
            continue
    return carriers


def _linked_source_report(module):
    visited = set()

    def visit(source_doc, ancestry, depth):
        if source_doc is None or depth > 4:
            return
        try:
            key = source_doc.Title
            if key in visited:
                return
            visited.add(key)
        except Exception:
            pass
        for panel in _panels(source_doc):
            try:
                family = _name(panel.Symbol.Family)
                role = module.role_from_names(family, _name(panel.Symbol))
                if role in ('DP', 'SMDP', 'MDP'):
                    _log('[SOURCE] ancestry={0}; panel={1}; role={2}; total_internal={3}'.format(
                        ancestry, _panel_name(panel), role, _panel_total(panel)))
            except Exception as ex:
                _log('[WARN] Source panel read failed at {0}: {1}'.format(ancestry, ex))
        for instance in DB.FilteredElementCollector(source_doc).OfClass(DB.RevitLinkInstance).ToElements():
            try:
                child = instance.GetLinkDocument()
                visit(child, '{0} < {1}'.format(_name(instance), ancestry), depth + 1)
            except Exception as ex:
                _log('[WARN] Nested source read failed: {0}'.format(ex))

    for instance in DB.FilteredElementCollector(doc).OfClass(DB.RevitLinkInstance).ToElements():
        try:
            visit(instance.GetLinkDocument(), _name(instance), 1)
        except Exception as ex:
            _log('[WARN] Top-level source read failed: {0}'.format(ex))


def _row_snapshot(rows):
    snapshots = []
    for row in rows:
        loads = {}
        try:
            for key in row.Loads.Keys:
                loads[str(key)] = row.Loads[key]
        except Exception:
            try:
                loads = dict(row.Loads)
            except Exception:
                pass
        data = {
            'kind': getattr(row, 'Kind', ''),
            'link': getattr(row, 'LinkName', ''),
            'source': getattr(row, 'Source', ''),
            'panel': getattr(row, 'PanelName', ''),
            'status': getattr(row, 'Status', ''),
            'tickable': bool(getattr(row, 'IsTickable', True)),
            'selected': bool(getattr(row, 'IsSelected', False)),
            'loads': loads,
            'total_internal': getattr(row, 'total_internal', lambda: None)(),
            'existing_id': getattr(row, 'existing_id', None)
        }
        snapshots.append(data)
        _log('[ROW] kind={kind}; link={link}; source={source}; panel={panel}; status={status}; tickable={tickable}; selected={selected}; loads={loads}'.format(**data))
    return snapshots


def _do_run(scenario, module):
    module.TaskDialog = _Dialogs
    module.output = _Output()
    module.OA_PanelBridgeSetupWindow = _FakeSetup
    module.OA_PanelBridgeWindow = _FakeGrid
    module._test_scenario = scenario
    module._test_captures = []
    _FakeSetup.module = module
    _FakeSetup.scenario = scenario
    _FakeGrid.scenario = scenario
    module.main()
    return module._test_captures


class _FakeSetup(object):
    module = None
    scenario = ''

    def __init__(self, smdb_choices, workset_choices, is_workshared, link_summary, mdp_choices=None):
        self.smdb_choices = list(smdb_choices or [])
        self.mdp_choices = list(mdp_choices or [])
        self.workset_choices = list(workset_choices or [])
        self.link_summary = link_summary
        self.result_action = None
        self.result_mode = None
        self.result_smdb_id = None
        self.result_workset = None

    def ShowDialog(self):
        scenario = self.scenario
        self.result_action = 'scan'
        self.result_mode = 'connect_smdp' if scenario in ('connect', 'connect_rerun') else 'fill_dp'
        choices = self.mdp_choices if self.result_mode == 'connect_smdp' else self.smdb_choices
        wanted = 'MDP' if self.result_mode == 'connect_smdp' else (
            'SMDP-P01' if scenario in ('fill_copy', 'capacity_probe') else 'SMDP-T01-L01')
        choice = None
        for candidate in choices:
            if candidate.Name == wanted:
                choice = candidate
                break
        if choice is None and choices:
            choice = choices[0]
            _log('[WARN] Requested board {0} unavailable; using {1}'.format(wanted, choice.Name))
        self.result_smdb_id = choice.Id if choice is not None else None
        self.result_workset = self.workset_choices[0] if self.workset_choices else None
        _log('[FAKE SETUP] mode={0}; target={1}; workset={2}; link_summary={3}'.format(
            self.result_mode, choice.Name if choice else '<none>',
            self.result_workset.Name if self.result_workset else '<active>', self.link_summary))
        return True


class _FakeGrid(object):
    scenario = ''

    def __init__(self, rows, classifications, smdb_choice, workset_label,
                 tower_filter=u'', board_names=None, mode='fill_dp'):
        self.rows = list(rows or [])
        self.mode = mode
        self.target = smdb_choice.Name
        self.classifications = list(classifications or [])
        self.board_names = dict(board_names or {})
        self.tower_filter = tower_filter
        self.result_action = None
        self.result_rows = []

    def ShowDialog(self):
        self.result_action = 'build'
        scenario = self.scenario
        window_module = sys.modules.get('plb_window')
        default_filter = self.tower_filter
        filter_text = u'' if scenario == 'capacity_probe' else self.tower_filter
        visible = list(self.rows)
        if self.mode != 'connect_smdp' and filter_text and window_module is not None:
            # The real window's own filter, on a stand-in for its text box.
            class _Box(object):
                pass

            class _FilterState(object):
                pass

            state = _FilterState()
            state.UI_tower_filter = _Box()
            state.UI_tower_filter.Text = filter_text
            state._all_items = list(self.rows)
            visible = window_module.OA_PanelBridgeWindow._visible_rows.im_func(state)
        if self.mode == 'connect_smdp':
            for row in self.rows:
                if not getattr(row, 'IsTickable', True):
                    row.IsSelected = False
        else:
            # Keep the tool's tick defaults. Only these scenarios tick more:
            # capacity_probe = Select All on the cleared filter;
            # fill_tower_move = tick the row offered as a move.
            for row in visible:
                if scenario == 'capacity_probe' and row.IsTickable:
                    row.IsSelected = True
                if scenario == 'fill_tower_move' and 'ticking moves it' in str(row.Status):
                    _log('[FAKE GRID] ticking moved row {0}: {1}'.format(row.PanelName, row.Status))
                    row.IsSelected = True
            # Mirror the actual window's default Name pattern and checks.
            if window_module is not None:
                names = window_module.build_panel_names(
                    visible, u'{Panel}-{#}', 1, 1, 2)
                for row, name in zip(visible, names):
                    row.PanelName = name
                selected = [row for row in visible if row.IsSelected]

                class _BoardNameState(object):
                    pass

                board_state = _BoardNameState()
                board_state._board_names = self.board_names
                # IronPython 2.7 refuses an unbound method with a non-instance
                # self (live TypeError); call the plain functions instead.
                window_cls = window_module.OA_PanelBridgeWindow
                duplicate_names = window_cls._duplicate_names.im_func(
                    board_state, selected)
                board_clashes = window_cls._board_name_clashes.im_func(
                    board_state, selected)
                _log('[FAKE WINDOW CHECKS] default_pattern={{Panel}}-{{#}}; '
                     'duplicate_names={0}; board_name_clashes={1}'.format(
                         sorted(duplicate_names), sorted(board_clashes)))
                if duplicate_names or board_clashes:
                    _log('[FAKE WINDOW BLOCK] production window would keep '
                         'the build dialog open for duplicate names')
                    self.result_rows = []
                    return True
        _log('[FAKE GRID] mode={0}; target={1}; default_filter={2}; applied_filter={3}; classifications={4}'.format(
            self.mode, self.target, default_filter, filter_text, ','.join([str(v) for v in self.classifications])))
        snapshot = _row_snapshot(self.rows)
        self.result_rows = [row for row in visible if getattr(row, 'IsSelected', False)]
        _FakeSetup.module._test_captures.append({
            'mode': self.mode, 'target': self.target,
            'tower_filter': default_filter,
            'rows': snapshot,
            'visible_rows': _row_snapshot(visible),
            'selected_count': len(self.result_rows),
            'selected_keys': [(row.link_instance_id, row.linked_dp_id, row.existing_id,
                               row.Status, row.Source) for row in self.result_rows]})
        return True


def _assert(label, condition, detail=''):
    if condition:
        _log('[PASS] {0}{1}'.format(label, ': ' + str(detail) if detail else ''))
        return True
    _log('[FAIL ASSERT] {0}{1}'.format(label, ': ' + str(detail) if detail else ''))
    return False


def _find_by(rows, kind, name):
    for row in rows:
        if kind.lower() in str(row.get('kind', '')).lower() and str(row.get('panel', '')) == name:
            return row
    return None


def _podium_link_name(module):
    for instance in DB.FilteredElementCollector(doc).OfClass(DB.RevitLinkInstance).ToElements():
        name = module._instance_display_name(instance)
        if name.upper().startswith('PODIUM'):
            return name
    return None


def _standin_by_key(module, link_instance_id, linked_dp_id):
    wanted = '{0}|{1}|{2}'.format(module.COMMENTS_TAG, link_instance_id, linked_dp_id)
    for panel, tag in _tagged_panels(doc, module):
        if tag == wanted:
            return panel
    return None


def _standin_for(module, row_snapshot):
    existing = row_snapshot.get('existing_id')
    if existing is not None:
        return doc.GetElement(module.make_id(existing))
    return None


def _board_name(module, panel):
    try:
        feeder = module.elec.feeder_circuit(panel)
        if feeder is not None and feeder.BaseEquipment is not None:
            return _panel_name(feeder.BaseEquipment)
    except Exception as ex:
        return 'unreadable: {0}'.format(ex)
    return '<none>'


def _check_selected_on_board(check, module, picked, board):
    """F4a: every stand-in built or updated in this run is fed by the target."""
    boards = []
    for key in picked:
        panel = _standin_by_key(module, key[0], key[1])
        boards.append((_panel_name(panel) if panel is not None else 'missing',
                       _board_name(module, panel) if panel is not None else 'missing'))
    check('Every stand-in built/updated in this run is fed by {0}'.format(board),
          bool(boards) and all([b == board for _n, b in boards]), boards)


def _scenario_checks(scenario, captures, module, before_tagged_count):
    counts = [0, 0]

    def check(label, condition, detail=''):
        if _assert(label, condition, detail):
            counts[0] += 1
        else:
            counts[1] += 1

    last = captures[-1] if captures else {'rows': [], 'mode': '', 'target': ''}
    rows = last.get('visible_rows', last.get('rows', []))
    if scenario in ('connect', 'connect_rerun'):
        check('Connect mode selected MDP', last.get('mode') == 'connect_smdp', last.get('target'))
        host_l01 = _find_by(rows, 'host', 'SMDP-T01-L01')
        host_l02 = _find_by(rows, 'host', 'SMDP-T01-L02')
        linked_p01 = _find_by(rows, 'linked', 'SMDP-P01')
        linked_p02 = _find_by(rows, 'linked', 'SMDP-P02')
        # After the first connect, L01 is fed by MDP, so a rerun shows it as
        # already connected (live run: the old check failed on correct output).
        l01_wanted = 'already connected' if scenario == 'connect_rerun' else 'will connect'
        check('Host SMDP L01 row offered and marked ' + l01_wanted, host_l01 is not None and l01_wanted in str(host_l01.get('status', '')).lower(), host_l01.get('status') if host_l01 else 'missing')
        check('Host SMDP L02 row offered as already connected and not tickable', host_l02 is not None and not host_l02.get('tickable') and 'already connected' in str(host_l02.get('status', '')).lower(), host_l02.get('status') if host_l02 else 'missing')
        check('Linked SMDP P01 row offered', linked_p01 is not None)
        check('Linked zero-load SMDP P02 row offered', linked_p02 is not None)
        if linked_p01:
            skipped_report = any(['DP-POD01' in str(line) for line in out]) and any(['feeding panel circuits skipped' in str(line).lower() for line in out])
            check('P01 skipped DP feeder is reported by the real scan output', skipped_report, linked_p01.get('status'))
        tagged = _tagged_panels(doc, module)
        host_l01_after = False
        p01_copy = None
        p02_copy = None
        # A host SMDP is connected, not copied, so it carries no tag: look it
        # up among all host panels (live run: it was never in `tagged`).
        for panel in _panels(doc):
            try:
                if _panel_name(panel) == 'SMDP-T01-L01' and not (module._comments(panel) or ''):
                    feeder = module.elec.feeder_circuit(panel)
                    host_l01_after = (feeder is not None and feeder.BaseEquipment is not None and
                                      _panel_name(feeder.BaseEquipment) == 'MDP')
            except Exception:
                pass
        for panel, tag in tagged:
            name = _panel_name(panel)
            try:
                if name == 'SMDP-P01' and len(tag.split('|')) > 1 and tag.split('|')[1] == 'SMDP':
                    p01_copy = panel
                if name == 'SMDP-P02' and len(tag.split('|')) > 1 and tag.split('|')[1] == 'SMDP':
                    p02_copy = panel
            except Exception:
                pass
        check('Host L01 SMDP fed by MDP', host_l01_after)
        check('Linked P01 stand-in exists', p01_copy is not None)
        check('Linked P02 zero-load stand-in exists', p02_copy is not None)
        if p01_copy is not None:
            try:
                p01_feeder = module.elec.feeder_circuit(p01_copy)
                check('P01 copy is fed by MDP', p01_feeder is not None and p01_feeder.BaseEquipment is not None and _panel_name(p01_feeder.BaseEquipment) == 'MDP')
            except Exception as ex:
                check('P01 copy is fed by MDP', False, ex)
            carriers = _carrier_report(p01_copy)
            direct = sum([item[1] or 0.0 for item in carriers])
            expected = linked_p01.get('total_internal') if linked_p01 else None
            tolerance = abs(expected or 0.0) * 0.01
            check('P01 copy carrier total matches its direct source load within 1 percent', expected is not None and abs(direct - expected) <= tolerance, 'carrier_internal_sum={0}; source_direct_internal={1}'.format(direct, expected))
        if p02_copy is not None:
            try:
                p02_feeder = module.elec.feeder_circuit(p02_copy)
                check('P02 copy is fed by MDP', p02_feeder is not None and p02_feeder.BaseEquipment is not None and _panel_name(p02_feeder.BaseEquipment) == 'MDP')
            except Exception as ex:
                check('P02 copy is fed by MDP', False, ex)
            check('P02 zero-load copy has no carriers', len(_carrier_report(p02_copy)) == 0)
        if scenario == 'connect_rerun':
            check('Rerun identifies copy update', linked_p01 is not None and ('update' in str(linked_p01.get('status', '')).lower() or linked_p01.get('existing_id') is not None), linked_p01.get('status') if linked_p01 else 'missing')
            check('Rerun did not add SMDP copies', len(tagged) == before_tagged_count, 'before={0}; after={1}'.format(before_tagged_count, len(tagged)))
    elif scenario == 'fill_copy':
        check('Fill mode target is SMDP-P01 copy', last.get('mode') == 'fill_dp' and last.get('target') == 'SMDP-P01', last.get('target'))
        nested = [r for r in rows if 'DP' in str(r.get('kind', '')).upper() and 'PODIUM' in str(r.get('source', '')).upper()]
        check('Nested APT DP source through PODIUM appears when level matches', bool(nested), 'matched={0}'.format(len(nested)))
        podium = _podium_link_name(module)
        check('Default filter is the PODIUM link name (F3)', podium is not None and last.get('tower_filter') == podium,
              'filter={0!r}; podium={1!r}'.format(last.get('tower_filter'), podium))
        picked = last.get('selected_keys', [])
        check('Only DPs whose Source contains the PODIUM link are ticked (F3)',
              bool(picked) and all([podium and podium.lower() in str(key[4]).lower() for key in picked]),
              'ticked sources={0}'.format([key[4] for key in picked]))
        hidden = [r for r in last.get('rows', []) if podium and podium.lower() not in str(r.get('source', '')).lower()]
        check('A DP from another link exists and is left out by default', bool(hidden),
              'left out={0}'.format([r.get('source') for r in hidden]))
        _check_selected_on_board(check, module, picked, 'SMDP-P01')
        comparison = any(['SMDP copy comparison' in str(line) for line in out])
        check('Tool prints SMDP copy comparison line', comparison)
        over = any(['copy now holds more than its source' in str(line) for line in out])
        check('Copy-exceeds-source WARN printed (copy total > source SMDP total)', over)
        check('No capacity warning when the default selection fits',
              not any(['[WARN] Capacity' in str(line) for line in out]))
    elif scenario == 'capacity_probe':
        check('Probe targets SMDP-P01 copy with the filter cleared', last.get('target') == 'SMDP-P01')
        warn = [str(line) for line in out if '[WARN] Capacity' in str(line) and 'SMDP-P01 copy' in str(line)]
        check('Capacity warning names the SMDP-P01 copy (F2c)', bool(warn), warn[0] if warn else 'missing')
        prompt = any(['may not have room' in str(line) for line in out if '[TaskDialog]' in str(line)])
        check('Capacity prompt shown before building', prompt)
        stopped = any(['Stopped before building' in str(line) for line in out])
        check('Answering No stops the run', stopped)
        check('Nothing new was built', len(_tagged_panels(doc, module)) == before_tagged_count,
              'before={0}; after={1}'.format(before_tagged_count, len(_tagged_panels(doc, module))))
    elif scenario in ('fill_tower', 'fill_tower_move'):
        check('Fill mode target is tower SMDP L01', last.get('mode') == 'fill_dp' and last.get('target') == 'SMDP-T01-L01', last.get('target'))
        check('Tower filter default is T01', last.get('tower_filter') == 'T01', last.get('tower_filter'))
        only_tower = all(['T01' in str(r.get('source', '')) for r in rows])
        check('Rows retained by default filter come only from T01 sources', only_tower,
              [r.get('source') for r in rows])
        moved_rows = [r for r in rows if 'ticking moves it to SMDP-T01-L01' in str(r.get('status', ''))]
        picked = last.get('selected_keys', [])
        if scenario == 'fill_tower':
            check('Stand-in on another board is offered as a move (F1)',
                  bool(moved_rows) and all(['exists on SMDP-P01' in str(r.get('status')) for r in moved_rows]),
                  [r.get('status') for r in moved_rows])
            check('Move row starts unticked (F1)',
                  bool(moved_rows) and not any(['ticking moves it' in str(key[3]) for key in picked]))
            for row in moved_rows:
                panel = _standin_for(module, row)
                check('Unticked move row stays on SMDP-P01',
                      panel is not None and _board_name(module, panel) == 'SMDP-P01',
                      _board_name(module, panel) if panel is not None else 'missing')
        else:
            moved_picked = [key for key in picked if 'ticking moves it' in str(key[3])]
            check('fill_tower_move ticked the move row', bool(moved_picked), len(moved_picked))
            said = any(['moved from SMDP-P01' in str(line) for line in out])
            check('Log says moved from SMDP-P01 (F1)', said)
            summary = any(['of which moved from another board | 1' in str(line) for line in out])
            check('Summary counts one move', summary)
        _check_selected_on_board(check, module, picked, 'SMDP-T01-L01')
        built_names = [_panel_name(panel) for panel, tag in _tagged_panels(doc, module)]
        check('Tagged panel names are logged', True, ', '.join(built_names))
    else:
        check('Known scenario name', False, scenario)
    _log('SCENARIO {0}: {1} passed, {2} failed'.format(scenario, counts[0], counts[1]))


def run():
    global DB, module
    try:
        import clr
        clr.AddReference('RevitAPI')
        import Autodesk.Revit.DB as DB
        from Autodesk.Revit.UI import TaskDialogResult
        _Dialogs.Yes = TaskDialogResult.Yes
        _Dialogs.No = TaskDialogResult.No
        scenario = (inputs.get('scenario') or '').strip()
        bundle = os.path.abspath(inputs.get('bundle', ''))
        library = os.path.abspath(inputs.get('lib', ''))
        if not scenario:
            raise Exception("inputs['scenario'] is required")
        if not os.path.isfile(os.path.join(bundle, 'script.py')):
            raise Exception('bundle must be the Panel Load Bridge tool folder: {0}'.format(bundle))
        for path in (bundle, library):
            while path in sys.path:
                sys.path.remove(path)
            sys.path.insert(0, path)
        purged = []
        for name in list(sys.modules.keys()):
            low = name.lower()
            if low.startswith('bainona') or low == 'plb_window':
                del sys.modules[name]
                purged.append(name)
        _log('[INFO] Purged modules: {0}'.format(', '.join(purged) if purged else '<none>'))
        _log('[INFO] sys.path priority: lib={0}; bundle={1}'.format(library, bundle))
        if doc is None:
            _log('[SKIP] No active Revit document; no model reads or writes attempted.')
            return
        before = 0
        script_path = os.path.join(bundle, 'script.py')
        module = imp.new_module('plb_script')
        module.__revit__ = uiapp
        module.__file__ = script_path
        sys.modules['plb_script'] = module
        script_stream = open(script_path, 'rb')
        try:
            script_code = compile(script_stream.read(), script_path, 'exec')
        finally:
            script_stream.close()
        # eval accepts an exec-mode code object in both CPython and IronPython;
        # this makes __revit__ available while the module body is executing.
        eval(script_code, module.__dict__)
        module.doc = doc
        module.output = _Output()
        module.TaskDialog = _Dialogs
        before = len(_tagged_panels(doc, module))
        _log('[INFO] Loaded real tool module: {0}; doc={1}; tagged_before={2}'.format(
            script_path, doc.Title if doc else '<no active document>', before))
        _step('execute real Panel Load Bridge scenario {0}'.format(scenario), lambda: _execute_scenario(scenario, module, before))
        _log('[READBACK] Host tagged SMDP/DP panels:')
        for panel, tag in _tagged_panels(doc, module):
            feeder_name = '<none>'
            try:
                feeder = module.elec.feeder_circuit(panel)
                if feeder is not None and feeder.BaseEquipment is not None:
                    feeder_name = _panel_name(feeder.BaseEquipment)
            except Exception as ex:
                feeder_name = 'unreadable: {0}'.format(ex)
            carriers = _carrier_report(panel)
            per_class = {}
            for family, _value in carriers:
                key = family.replace('PLB_Load_', '')
                per_class[key] = per_class.get(key, 0) + 1
            source_phases = None
            try:
                parts = tag.split('|')
                inst_id, dp_id = (parts[2], parts[3]) if parts[1] == 'SMDP' else (parts[1], parts[2])
                link_doc = doc.GetElement(module.make_id(int(inst_id))).GetLinkDocument()
                source_phases = module.elec.phase_loads(link_doc.GetElement(module.make_id(int(dp_id))))
            except Exception as ex:
                source_phases = 'unreadable: {0}'.format(ex)

            def _va(phases):
                if not isinstance(phases, dict):
                    return phases
                return dict((k, round(module.elec.to_va(v), 1)) for k, v in phases.items())

            _log('[HOST PANEL] tag={0}; name={1}; feeder={2}; total_internal={3}; carriers={4}; per_class={5}; '
                 'phase_VA={6}; source_phase_VA={7}'.format(
                     tag, _panel_name(panel), feeder_name, _panel_total(panel), len(carriers), per_class,
                     _va(module.elec.phase_loads(panel)), _va(source_phases)))
        _log('[READBACK] Linked source panels:')
        _linked_source_report(module)
    except Exception as ex:
        _log('[FATAL] Headless driver failed: {0}'.format(ex))
        _log(traceback.format_exc())


def _execute_scenario(scenario, current_module, before_count):
    captures = _do_run(scenario, current_module)
    if scenario == 'connect_rerun':
        first_count = len(_tagged_panels(doc, current_module))
        _log('[INFO] connect_rerun pass 1 tagged count={0}; running main a second time'.format(first_count))
        second = _do_run('connect', current_module)
        captures.extend(second)
        before_count = first_count
    _scenario_checks(scenario, captures, current_module, before_count)
    if scenario == 'fill_copy':
        # F2c: with the filter cleared, the third DP has 3 free poles on the
        # 12-pole copy but no three side by side; answer No to the prompt.
        probe_before = len(_tagged_panels(doc, current_module))
        _log('[INFO] capacity_probe: rerun fill on SMDP-P01 with the filter cleared, answering No')
        _Dialogs.capacity_answer = _Dialogs.No
        try:
            probe = _do_run('capacity_probe', current_module)
        finally:
            _Dialogs.capacity_answer = None
        _scenario_checks('capacity_probe', probe, current_module, probe_before)


run()
