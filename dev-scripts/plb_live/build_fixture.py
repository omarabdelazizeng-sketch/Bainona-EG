# -*- coding: utf-8 -*-
"""ExternalEvent body: build a disposable three-file Panel Load Bridge fixture.

Harness globals: uiapp, doc, inputs, out. All writes are confined to inputs['root'].
IronPython 2.7 compatible; execute the body inside a valid Revit API context.
"""

import os
import traceback


def _log(message):
    out.append(unicode(message))


def _step(label, callback):
    _log('[STEP] {0}'.format(label))
    try:
        value = callback()
        _log('[OK] {0}'.format(label))
        return value
    except Exception as ex:
        _log('[FAIL] {0}: {1}'.format(label, ex))
        _log(traceback.format_exc())
        return None


def _safe_name(element):
    try:
        return element.Name
    except Exception:
        try:
            return element.get_Parameter(DB.BuiltInParameter.ALL_MODEL_TYPE_NAME).AsString()
        except Exception:
            return '<unnamed>'


def _save_as(document, path):
    options = DB.SaveAsOptions()
    options.OverwriteExistingFile = True
    document.SaveAs(path, options)


def _find_template():
    base = r'C:\ProgramData\Autodesk\RVT 2025\Templates'
    exact = os.path.join(base, 'Default_M_ENU.rte')
    if os.path.isfile(exact):
        return exact
    for directory, dirs, files in os.walk(base):
        dirs.sort()
        for filename in sorted(files):
            if filename.lower().startswith('default_m_') and filename.lower().endswith('.rte'):
                return os.path.join(directory, filename)
    raise Exception('No Default_M_*.rte found under {0}'.format(base))


def _family_candidates(library_root):
    matches = []
    for directory, dirs, files in os.walk(library_root):
        dirs.sort()
        for filename in files:
            low = filename.lower()
            if low.endswith('.rfa') and ('panelboard' in low or 'panel' in low):
                matches.append(os.path.join(directory, filename))
    matches.sort(key=lambda path: (0 if 'panelboard' in os.path.basename(path).lower() else 1, path.lower()))
    return matches


def _panel_part_type(family):
    try:
        category = family.FamilyCategory
        if category is None or category.Id.IntegerValue != int(DB.BuiltInCategory.OST_ElectricalEquipment):
            return False
        # Family has no PartType property; it is the FAMILY_CONTENT_PART_TYPE parameter.
        param = family.get_Parameter(DB.BuiltInParameter.FAMILY_CONTENT_PART_TYPE)
        if param is None or not param.HasValue:
            return False
        return param.AsInteger() == int(DB.PartType.PanelBoard)
    except Exception:
        return False


def _extract_sample_panel(app, target_path):
    sample = r'C:\Program Files\Autodesk\Revit 2025\Samples\Snowdon Towers Sample Electrical.rvt'
    if not os.path.isfile(sample):
        raise Exception('No panel family found in Libraries and sample file is absent: {0}'.format(sample))
    _log('[INFO] Opening fallback sample read-only: {0}'.format(sample))
    sample_doc = None
    family_doc = None
    try:
        sample_doc = app.OpenDocumentFile(sample)
        symbols = DB.FilteredElementCollector(sample_doc).OfClass(DB.FamilySymbol).ToElements()
        picked = None
        ranked = []
        for symbol in symbols:
            try:
                if symbol.Category and symbol.Category.Id.IntegerValue == int(DB.BuiltInCategory.OST_ElectricalEquipment):
                    if _panel_part_type(symbol.Family):
                        # PartType PanelBoard also covers VFDs, generators, UPS and
                        # pull boxes in the sample; prefer a real lighting panelboard.
                        fam_name = _safe_name(symbol.Family).lower()
                        rank = 2
                        if 'panelboard' in fam_name:
                            rank = 1
                            if 'lighting and appliance' in fam_name and 'surface' not in fam_name:
                                rank = 0
                        ranked.append((rank, fam_name, symbol))
            except Exception:
                continue
        if ranked:
            ranked.sort(key=lambda item: (item[0], item[1]))
            picked = ranked[0][2]
        if picked is None:
            raise Exception('Sample has no electrical-equipment FamilySymbol with PartType PanelBoard')
        _log('[INFO] Fallback symbol: family={0}; type={1}'.format(_safe_name(picked.Family), _safe_name(picked)))
        family_doc = sample_doc.EditFamily(picked.Family)
        _save_as(family_doc, target_path)
        return target_path
    finally:
        if family_doc is not None:
            try:
                family_doc.Close(False)
            except Exception:
                _log('[WARN] Could not close extracted family document cleanly')
        if sample_doc is not None:
            try:
                sample_doc.Close(False)
            except Exception:
                _log('[WARN] Could not close fallback sample cleanly')


def _resolve_panel_family(app, root, library_root):
    family_dir = os.path.join(root, '_families')
    if not os.path.isdir(family_dir):
        os.makedirs(family_dir)
    exported = os.path.join(family_dir, 'Panel.rfa')
    for candidate in _family_candidates(library_root):
        family_doc = None
        try:
            family_doc = app.OpenDocumentFile(candidate)
            owner = getattr(family_doc, 'OwnerFamily', None)
            if owner is not None and _panel_part_type(owner):
                _log('[INFO] Selected library panel family: {0} ({1}; PartType=PanelBoard)'.format(candidate, _safe_name(owner)))
                return candidate
            _log('[INFO] Rejected non-panel family candidate: {0}; OwnerFamily={1}; PartType={2}'.format(
                candidate, _safe_name(owner) if owner is not None else '<none>',
                getattr(owner, 'PartType', '<unavailable>') if owner is not None else '<unavailable>'))
        except Exception as ex:
            _log('[WARN] Candidate could not be inspected: {0}: {1}'.format(candidate, ex))
        finally:
            if family_doc is not None:
                try:
                    family_doc.Close(False)
                except Exception:
                    pass
    _log('[INFO] No inspectable panel family found in library search; trying Snowdon sample fallback')
    return _extract_sample_panel(app, exported)


def _get_or_create_level(document, name, elevation_ft):
    for level in DB.FilteredElementCollector(document).OfClass(DB.Level).ToElements():
        if _safe_name(level) == name:
            return level
    level = DB.Level.Create(document, elevation_ft)
    level.Name = name
    return level


def _load_family(document, family_path):
    """Load a family before opening a project transaction (API owns the write)."""
    before_ids = set([family.Id.IntegerValue for family in
                      DB.FilteredElementCollector(document).OfClass(DB.Family).ToElements()])
    family_name = os.path.splitext(os.path.basename(family_path))[0]
    for family in DB.FilteredElementCollector(document).OfClass(DB.Family).ToElements():
        if _safe_name(family).lower() == family_name.lower():
            _log('[INFO] Family already loaded: file={0}; family={1}'.format(family_path, _safe_name(family)))
            return family
    # Live Revit 2025: LoadFamily(String) returns False outside a transaction
    # and True inside one, so it needs its own transaction.
    load_tx = DB.Transaction(document, 'Load family {0}'.format(family_name))
    load_tx.Start()
    try:
        loaded_ok = document.LoadFamily(family_path)
        load_tx.Commit()
    except Exception:
        if load_tx.GetStatus() == DB.TransactionStatus.Started:
            load_tx.RollBack()
        raise
    families = list(DB.FilteredElementCollector(document).OfClass(DB.Family).ToElements())
    for family in families:
        if family.Id.IntegerValue not in before_ids:
            _log('[INFO] Family loaded: file={0}; family={1}; LoadFamily returned {2}'.format(
                family_path, _safe_name(family), loaded_ok))
            return family
    for family in families:
        if _safe_name(family).lower() == family_name.lower():
            _log('[INFO] Family found after LoadFamily: file={0}; family={1}; LoadFamily returned {2}'.format(
                family_path, _safe_name(family), loaded_ok))
            return family
    raise Exception('Could not load or identify family from {0}; LoadFamily returned {1}'.format(family_path, loaded_ok))


def _find_panel_symbol(document, family):
    symbol_ids = list(family.GetFamilySymbolIds())
    if not symbol_ids:
        raise Exception('Loaded panel family {0} has no types'.format(_safe_name(family)))
    return document.GetElement(symbol_ids[0])


def _ensure_panel_types(document, family, names):
    source = _find_panel_symbol(document, family)
    by_name = {}
    for symbol_id in family.GetFamilySymbolIds():
        symbol = document.GetElement(symbol_id)
        if symbol is not None:
            by_name[_safe_name(symbol)] = symbol
    for name in names:
        if name in by_name:
            continue
        if source.Id == by_name.get(_safe_name(source), source).Id:
            created = source.Duplicate(name)
        else:
            created = source.Duplicate(name)
        by_name[name] = created
        _log('[INFO] Duplicated panel type: {0}'.format(name))
    return by_name


def _volts(value):
    # Live Revit 2025: VoltageType.ActualValue/Min/Max are plain volts (the
    # sample's "120 V" type reads 120.0), NOT internal units.
    return float(value)


def _to_internal_volts(volts):
    return float(volts)


def _find_voltage(settings, target_volts):
    for voltage in settings.VoltageTypes:
        try:
            if abs(_volts(voltage.ActualValue) - target_volts) < 0.5:
                return voltage
        except Exception:
            pass
    return settings.AddVoltageType('PLB {0:g} V'.format(target_volts), _to_internal_volts(target_volts),
                                   _to_internal_volts(target_volts - 5.0), _to_internal_volts(target_volts + 5.0))


SAMPLE_PATH = r'C:\Program Files\Autodesk\Revit 2025\Samples\Snowdon Towers Sample Electrical.rvt'
SAMPLE_DOC = [None]
# The Snowdon panelboard has a 3-pole 208 V PowerUnBalanced connector. Live
# Revit 2025 rejected both a 400Y/230 and a 208Y/120 DistributionSysType made
# with AddDistributionSysType ("Selected distribution system type is
# invalid!"), so the fixture copies the sample's own 120/208 Wye type, the way
# the tool copies distribution systems (CopyElements).
CARRIER_VOLTS = 120.0


def _ensure_distribution(document):
    sample = SAMPLE_DOC[0]
    if sample is not None:
        for system in DB.FilteredElementCollector(sample).OfClass(DB.Electrical.DistributionSysType):
            try:
                if (int(system.NumWires) == 4 and
                        int(system.ElectricalPhase) == int(DB.Electrical.ElectricalPhase.ThreePhase) and
                        abs(_volts(system.VoltageLineToGround.ActualValue) - 120.0) < 1.0 and
                        abs(_volts(system.VoltageLineToLine.ActualValue) - 208.0) < 1.0):
                    from System.Collections.Generic import List
                    ids = List[DB.ElementId]([system.Id])
                    copied = DB.ElementTransformUtils.CopyElements(sample, ids, document, None, DB.CopyPasteOptions())
                    new_system = document.GetElement(list(copied)[0])
                    _log('[INFO] Copied DistributionSysType 120/208 Wye from sample: id={0}'.format(new_system.Id.IntegerValue))
                    return new_system
            except Exception as ex:
                _log('[WARN] Could not copy sample distribution system: {0}'.format(ex))
        _log('[WARN] Sample 120/208 Wye system not copied; falling back to AddDistributionSysType')
    settings = DB.Electrical.ElectricalSetting.GetElectricalSettings(document)
    types = list(settings.DistributionSysTypes)
    for system in types:
        try:
            if int(system.NumWires) == 4 and int(system.ElectricalPhase) == int(DB.Electrical.ElectricalPhase.ThreePhase):
                if abs(_volts(system.VoltageLineToGround.ActualValue) - 230.0) < 1.0:
                    _log('[INFO] Reusing DistributionSysType: {0}'.format(_safe_name(system)))
                    return system
        except Exception:
            continue
    line_ground = _find_voltage(settings, 230.0)
    line_line = _find_voltage(settings, 400.0)
    _log('[INFO] Voltage types: L-N={0} V ({1}); L-L={2} V ({3})'.format(
        _volts(line_ground.ActualValue), _safe_name(line_ground), _volts(line_line.ActualValue), _safe_name(line_line)))
    system = settings.AddDistributionSysType(
        'PLB 400Y/230V 3P 4W', DB.Electrical.ElectricalPhase.ThreePhase,
        DB.Electrical.ElectricalPhaseConfiguration.Wye, 4, line_line, line_ground)
    _log('[INFO] Created DistributionSysType: {0}; 3-phase Wye, 4 wire, 400/230 V'.format(_safe_name(system)))
    return system


def _set_distribution(element, system):
    param = element.get_Parameter(DB.BuiltInParameter.RBS_FAMILY_CONTENT_DISTRIBUTION_SYSTEM)
    if param is None or param.IsReadOnly:
        raise Exception('Panel Distribution System parameter is missing or read-only on {0}'.format(_safe_name(element)))
    param.Set(system.Id)


def _panel_instance(document, symbol, level, name, xyz, system):
    if not symbol.IsActive:
        symbol.Activate()
        document.Regenerate()
    instance = document.Create.NewFamilyInstance(xyz, symbol, level, DB.Structure.StructuralType.NonStructural)
    _set_distribution(instance, system)
    parameter = instance.get_Parameter(DB.BuiltInParameter.RBS_ELEC_PANEL_NAME)
    if parameter is None:
        parameter = instance.LookupParameter('Panel Name')
    if parameter is not None and not parameter.IsReadOnly:
        parameter.Set(name)
    else:
        _log('[WARN] Panel Name parameter not writable for {0}'.format(name))
    return instance


def _symbol_by_filename(document, family):
    symbol_ids = list(family.GetFamilySymbolIds())
    if not symbol_ids:
        raise Exception('No FamilySymbol in loaded family {0}'.format(_safe_name(family)))
    return document.GetElement(symbol_ids[0])


def _set_named_value(element, name, value):
    parameter = element.LookupParameter(name)
    if parameter is None or parameter.IsReadOnly:
        raise Exception('Missing or read-only {0} parameter on {1}'.format(name, _safe_name(element)))
    parameter.Set(value)


def _connectors(element):
    manager = None
    try:
        manager = element.MEPModel.ConnectorManager
    except Exception:
        try:
            manager = element.ConnectorManager
        except Exception:
            pass
    if manager is None:
        return []
    return list(manager.Connectors)


def _power_connector(element, require_unused=True):
    for connector in _connectors(element):
        try:
            if connector.Domain != DB.Domain.DomainElectrical:
                continue
            if str(connector.ElectricalSystemType) != 'PowerCircuit':
                continue
            if require_unused and connector.IsConnected:
                continue
            return connector
        except Exception:
            continue
    raise Exception('No unused PowerCircuit connector on {0}'.format(_safe_name(element)))


def _circuit_load(document, load_symbol, level, panel, load_class, va, label, point):
    if not load_symbol.IsActive:
        load_symbol.Activate()
        document.Regenerate()
    device = document.Create.NewFamilyInstance(point, load_symbol, level, DB.Structure.StructuralType.NonStructural)
    _set_named_value(device, 'BEC Bridge Load', DB.UnitUtils.ConvertToInternalUnits(va, DB.UnitTypeId.VoltAmperes))
    _set_named_value(device, 'BEC Bridge Voltage', DB.UnitUtils.ConvertToInternalUnits(CARRIER_VOLTS, DB.UnitTypeId.Volts))
    # The parameter drives the connector Voltage only after a regenerate; without
    # it the connector keeps the 230 V default and SelectPanel says "do not match".
    document.Regenerate()
    connector = _power_connector(device)
    circuit = DB.Electrical.ElectricalSystem.Create(connector, DB.Electrical.ElectricalSystemType.PowerCircuit)
    circuit.SelectPanel(panel)
    _log('[INFO] Circuit {0}: class={1}; VA={2}; panel={3}; circuitId={4}'.format(
        label, load_class, va, _safe_name(panel), circuit.Id.IntegerValue))
    return device, circuit


def _feed(child, parent, label):
    connector = _power_connector(child)
    circuit = DB.Electrical.ElectricalSystem.Create(connector, DB.Electrical.ElectricalSystemType.PowerCircuit)
    circuit.SelectPanel(parent)
    _log('[INFO] Feeder created: {0} -> {1}; circuitId={2}'.format(
        _safe_name(child), _safe_name(parent), circuit.Id.IntegerValue))
    return circuit


def _create_link(document, path):
    options = DB.RevitLinkOptions(False)
    model_path = DB.ModelPathUtils.ConvertUserVisiblePathToModelPath(path)
    load_result = DB.RevitLinkType.Create(document, model_path, options)
    link_type_id = load_result.ElementId if hasattr(load_result, 'ElementId') else load_result
    if link_type_id is None or link_type_id == DB.ElementId.InvalidElementId:
        raise Exception('RevitLinkType.Create returned no valid type id for {0}; result={1}'.format(path, getattr(load_result, 'LoadResult', '<unknown>')))
    _log('[INFO] RevitLinkType.Create: path={0}; result={1}; id={2}'.format(
        path, getattr(load_result, 'LoadResult', '<ElementId return>'), link_type_id.IntegerValue))
    link_type = document.GetElement(link_type_id)
    link_type.AttachmentType = DB.AttachmentType.Attachment
    instance = DB.RevitLinkInstance.Create(document, link_type_id)
    return link_type, instance


def _panel_role(panel):
    try:
        from bainona.panel_roles import role_from_names
        type_name = _safe_name(panel.Symbol)
        family_name = _safe_name(panel.Symbol.Family)
        return role_from_names(family_name, type_name)
    except Exception as ex:
        return 'role error: {0}'.format(ex)


def _parameter_double(element, bip):
    try:
        parameter = element.get_Parameter(bip)
        return parameter.AsDouble() if parameter else None
    except Exception:
        return None


def _panel_summary(document, label):
    _log('[SUMMARY] {0}'.format(label))
    panels = DB.FilteredElementCollector(document).OfCategory(DB.BuiltInCategory.OST_ElectricalEquipment).WhereElementIsNotElementType().ToElements()
    for panel in panels:
        try:
            role = _panel_role(panel)
            if role not in ('DP', 'SMDP', 'MDP'):
                continue
            panel_name_param = panel.get_Parameter(DB.BuiltInParameter.RBS_ELEC_PANEL_NAME)
            panel_name = panel_name_param.AsString() if panel_name_param else _safe_name(panel)
            circuits = list(panel.MEPModel.GetAssignedElectricalSystems())
            total = _parameter_double(panel, DB.BuiltInParameter.RBS_ELEC_PANEL_TOTALLOAD_PARAM)
            _log('  PANEL name={0}; role={1}; circuits={2}; total_internal={3}'.format(panel_name, role, len(circuits), total))
        except Exception as ex:
            _log('[WARN] Panel summary failed: {0}'.format(ex))
    for instance in DB.FilteredElementCollector(document).OfClass(DB.RevitLinkInstance).ToElements():
        try:
            link_type = document.GetElement(instance.GetTypeId())
            _log('  LINK name={0}; attachment={1}; type={2}'.format(
                _safe_name(instance), link_type.AttachmentType, _safe_name(link_type)))
        except Exception as ex:
            _log('[WARN] Link summary failed: {0}'.format(ex))


def _no_modal_failures(transaction):
    """Log failures instead of showing Revit's modal error dialog (which blocked
    the ExternalEvent until a human answered it). Errors roll the fixture back."""
    class _Pre(DB.IFailuresPreprocessor):
        def PreprocessFailures(self, accessor):
            has_error = False
            for failure in accessor.GetFailureMessages():
                _log('[REVIT FAILURE] {0}: {1}'.format(failure.GetSeverity(), failure.GetDescriptionText()))
                if failure.GetSeverity() == DB.FailureSeverity.Warning:
                    accessor.DeleteWarning(failure)
                else:
                    has_error = True
            if has_error:
                return DB.FailureProcessingResult.ProceedWithRollBack
            return DB.FailureProcessingResult.Continue
    options = transaction.GetFailureHandlingOptions()
    options.SetFailuresPreprocessor(_Pre())
    options.SetForcedModalHandling(False)
    options.SetClearAfterRollback(True)
    transaction.SetFailureHandlingOptions(options)


def _ensure_classification_demand_factors(document):
    """Give LIGTHING / SOCKET a demand factor (live Revit 2025 finding).

    The carrier families bring these classifications in with
    DemandFactorId = -1, and Revit then leaves their loads out of every
    panel's Total Connected Apparent Power (all fixture panels read 0, so the
    tool's pilot verification stopped every Connect run). A real project
    defines them with a demand factor. Pre-create them here (also in the host,
    so carriers loaded later by the tool map onto them by name) and copy the
    demand factor of the template's Power classification.
    """
    classes = {}
    for item in DB.FilteredElementCollector(document).OfClass(DB.Electrical.ElectricalLoadClassification):
        classes[_safe_name(item)] = item
    power = classes.get('Power')
    factor = power.DemandFactorId if power is not None else DB.ElementId.InvalidElementId
    if factor is None or factor == DB.ElementId.InvalidElementId:
        raise Exception('Template Power load classification has no demand factor to copy')
    for name in ('LIGTHING', 'SOCKET'):
        item = classes.get(name)
        if item is None:
            item = DB.Electrical.ElectricalLoadClassification.Create(document, name)
        if item.DemandFactorId != factor:
            item.DemandFactorId = factor
        _log('[INFO] Load classification {0}: DemandFactorId={1}'.format(name, item.DemandFactorId.IntegerValue))


def _build_file(app, template, output_path, family_path, carrier_paths, file_kind):
    project = app.NewProjectDocument(template)
    _log('[INFO] NewProjectDocument: {0}'.format(output_path))
    transaction = None
    try:
        # Revit's LoadFamily(String) owns its internal transaction. Load all
        # required families before the fixture transaction starts.
        panel_family = _load_family(project, family_path)
        carrier_families = {}
        if file_kind in ('apt', 'podium'):
            carrier_families['LIGTHING'] = _load_family(project, carrier_paths['LIGTHING'])
            carrier_families['SOCKET'] = _load_family(project, carrier_paths['SOCKET'])
        transaction = DB.Transaction(project, 'Build PLB fixture: {0}'.format(file_kind))
        _no_modal_failures(transaction)
        transaction.Start()
        _ensure_classification_demand_factors(project)
        names = ['DP-APT', 'SMDP-POD', 'SMDP-T01', 'MDP-MAIN', 'DP-POD']
        symbols = _ensure_panel_types(project, panel_family, names)
        system = _ensure_distribution(project)
        levels = {}
        if file_kind == 'apt':
            levels['L01'] = _get_or_create_level(project, 'L01', 0.0)
        elif file_kind == 'podium':
            levels['P01'] = _get_or_create_level(project, 'P01', 0.0)
            levels['P02'] = _get_or_create_level(project, 'P02', 13.12335958)
        else:
            levels['L01'] = _get_or_create_level(project, 'L01', 0.0)
            levels['P01'] = _get_or_create_level(project, 'P01', 0.0)
            levels['P02'] = _get_or_create_level(project, 'P02', 13.12335958)
        carrier_symbols = {}
        if file_kind in ('apt', 'podium'):
            carrier_symbols['LIGTHING'] = _symbol_by_filename(project, carrier_families['LIGTHING'])
            carrier_symbols['SOCKET'] = _symbol_by_filename(project, carrier_families['SOCKET'])
        if file_kind == 'apt':
            dp = _panel_instance(project, symbols['DP-APT'], levels['L01'], 'DP-A01', DB.XYZ(0, 0, 0), system)
            for index in range(2):
                _circuit_load(project, carrier_symbols['LIGTHING'], levels['L01'], dp, 'LIGTHING', 1000.0, 'APT lighting {0}'.format(index + 1), DB.XYZ(2 + index, 0, 0))
                _circuit_load(project, carrier_symbols['SOCKET'], levels['L01'], dp, 'SOCKET', 1500.0, 'APT socket {0}'.format(index + 1), DB.XYZ(4 + index, 0, 0))
        elif file_kind == 'podium':
            s01 = _panel_instance(project, symbols['SMDP-POD'], levels['P01'], 'SMDP-P01', DB.XYZ(0, 0, 0), system)
            dp = _panel_instance(project, symbols['DP-POD'], levels['P01'], 'DP-POD01', DB.XYZ(10, 0, 0), system)
            _circuit_load(project, carrier_symbols['SOCKET'], levels['P01'], s01, 'SOCKET', 1500.0, 'P01 direct socket', DB.XYZ(2, 0, 0))
            _circuit_load(project, carrier_symbols['LIGTHING'], levels['P01'], dp, 'LIGTHING', 1000.0, 'DP-POD light', DB.XYZ(12, 0, 0))
            _feed(dp, s01, 'DP-POD01 feeder')
            _panel_instance(project, symbols['SMDP-POD'], levels['P02'], 'SMDP-P02', DB.XYZ(0, 0, 13.12335958), system)
            apt_path = os.path.join(os.path.dirname(output_path), 'APT_T01.rvt')
            _create_link(project, apt_path)
        else:
            mdp = _panel_instance(project, symbols['MDP-MAIN'], levels['L01'], 'MDP', DB.XYZ(0, 0, 0), system)
            _panel_instance(project, symbols['SMDP-T01'], levels['L01'], 'SMDP-T01-L01', DB.XYZ(8, 0, 0), system)
            fed = _panel_instance(project, symbols['SMDP-T01'], levels['L01'], 'SMDP-T01-L02', DB.XYZ(16, 0, 0), system)
            _feed(fed, mdp, 'SMDP-T01-L02 feeder')
            _create_link(project, os.path.join(os.path.dirname(output_path), 'PODIUM.rvt'))
            link_type, direct = _create_link(project, os.path.join(os.path.dirname(output_path), 'APT_T01.rvt'))
            DB.ElementTransformUtils.MoveElement(project, direct.Id, DB.XYZ(60.0 * 3.280839895, 0, 0))
        from bainona.transactions import commit
        status = commit(transaction)
        _log('[INFO] Transaction commit status={0}'.format(status))
        _save_as(project, output_path)
        _panel_summary(project, os.path.basename(output_path))
        return project
    except Exception:
        try:
            if transaction is not None and transaction.GetStatus() == DB.TransactionStatus.Started:
                from bainona.transactions import safe_rollback
                safe_rollback(transaction)
        except Exception:
            pass
        try:
            project.Close(False)
        except Exception:
            pass
        raise


def _build_and_close(kind, app, template, paths, family_path, carrier_paths, results):
    results[kind] = _step('build and save {0}'.format(paths[kind]), lambda: _build_file(app, template, paths[kind], family_path, carrier_paths, kind))
    if results[kind] is not None:
        try:
            results[kind].Close(False)
            _log('[INFO] Closed non-active fixture document: {0}'.format(paths[kind]))
        except Exception as ex:
            _log('[WARN] Could not close fixture document {0}: {1}'.format(paths[kind], ex))


def run():
    global DB
    import clr
    clr.AddReference('RevitAPI')
    import Autodesk.Revit.DB as DB
    import Autodesk.Revit.DB.Electrical  # noqa: F401  makes DB.Electrical resolvable
    import Autodesk.Revit.DB.Structure  # noqa: F401
    import sys
    lib = inputs.get('lib')
    if lib and lib not in sys.path:
        sys.path.insert(0, lib)
    for name in list(sys.modules):
        if name == 'bainona' or name.startswith('bainona.'):
            del sys.modules[name]
    try:
        root = os.path.abspath(inputs.get('root', '')).rstrip('\\/')
        if not root:
            raise Exception("inputs['root'] is required")
        _log('[INFO] Fixture root: {0}'.format(root))
        if not os.path.isdir(root):
            os.makedirs(root)
        if uiapp is None:
            raise Exception('uiapp is None; this body requires Revit UIApplication')
        if doc is None:
            _log('[INFO] No active document is open; creating fixture documents from UIApplication.Application.')
        app = uiapp.Application
        template = _find_template()
        _log('[INFO] Template: {0}'.format(template))
        library_root = r'C:\ProgramData\Autodesk\RVT 2025\Libraries'
        family_path = _resolve_panel_family(app, root, library_root)
        _log('[INFO] Panel family selected: {0}'.format(family_path))
        families = inputs.get('families', '')
        carrier_paths = {
            'LIGTHING': os.path.join(families, 'PLB_Load_LIGTHING.rfa'),
            'SOCKET': os.path.join(families, 'PLB_Load_SOCKET.rfa')
        }
        for key in carrier_paths:
            if not os.path.isfile(carrier_paths[key]):
                raise Exception('Required carrier family missing: {0}'.format(carrier_paths[key]))
        results = {}
        paths = {
            'apt': os.path.join(root, 'APT_T01.rvt'),
            'podium': os.path.join(root, 'PODIUM.rvt'),
            'host': os.path.join(root, 'HOST_FED.rvt')
        }
        if os.path.isfile(SAMPLE_PATH):
            SAMPLE_DOC[0] = app.OpenDocumentFile(SAMPLE_PATH)
            _log('[INFO] Sample opened read-only for its 120/208 Wye distribution system (closed unsaved)')
        try:
            for kind in ('apt', 'podium', 'host'):
                _build_and_close(kind, app, template, paths, family_path, carrier_paths, results)
        finally:
            if SAMPLE_DOC[0] is not None:
                SAMPLE_DOC[0].Close(False)
                SAMPLE_DOC[0] = None
        active = None
        try:
            active = uiapp.OpenAndActivateDocument(paths['host'])
            _log('[OK] OpenAndActivateDocument HOST_FED.rvt succeeded')
        except Exception as ex:
            _log('[WARN] OpenAndActivateDocument was not allowed or failed: {0}'.format(ex))
            _log(traceback.format_exc())
            _log('[INFO] HOST_FED.rvt is saved; orchestrator can open it manually')
        _log('[SUMMARY] Fixture files:')
        for kind in ('apt', 'podium', 'host'):
            _log('  {0}: {1}; built={2}'.format(kind, paths[kind], results.get(kind) is not None))
        if active is not None:
            try:
                _panel_summary(active.Document, 'HOST_FED active UI document')
            except Exception as ex:
                _log('[WARN] Active host summary failed: {0}'.format(ex))
    except Exception as ex:
        _log('[FATAL] Fixture builder stopped: {0}'.format(ex))
        _log(traceback.format_exc())


run()
