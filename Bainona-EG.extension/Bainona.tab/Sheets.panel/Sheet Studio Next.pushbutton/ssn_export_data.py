# -*- coding: utf-8 -*-
"""What the Export page reads from Revit. Read-only, plain values out.

Called only from SheetStudioHandler.Execute.
"""
import clr  # noqa: F401 -- Element.Name.GetValue needs it
from Autodesk.Revit import DB

from bainona.ids import id_int
from bainona.sheet_studio_logic import natural_sort_key


def _name(view):
    try:
        return view.Name
    except AttributeError:
        return DB.Element.Name.GetValue(view)


def _nwc_available():
    """The Navisworks exporter is a separate Autodesk add-in."""
    try:
        return bool(DB.OptionalFunctionalityUtils.IsNavisworksExporterAvailable())
    except Exception:
        return False


def _schedules(doc):
    """Schedules that can be written to Excel: no templates, revision tables or panel schedules."""
    found = []
    for schedule in DB.FilteredElementCollector(doc).OfClass(DB.ViewSchedule):
        if schedule.IsTemplate or schedule.IsTitleblockRevisionSchedule:
            continue
        if 'PanelSchedule' in schedule.GetType().Name or 'PanelSchedule' in str(schedule.ViewType):
            continue
        found.append(schedule)
    return found


def export_info(doc):
    """Setups, project values and schedules: read together with the sheets."""
    from bainona.sheet_export import list_dwg_setups, RevitExportAdapter
    info = doc.ProjectInformation
    return {'dwg_setups': list_dwg_setups(doc),
            'dgn_setups': list(RevitExportAdapter.list_setups(doc, 'dgn')),
            'nwc_available': _nwc_available(),
            'project_tokens': {'Project Number': info.Number or u'', 'Project Name': info.Name or u''},
            'schedules': dict((id_int(item.Id), {'unique_id': item.UniqueId, 'name': _name(item)})
                              for item in _schedules(doc))}


def collect_views(doc):
    """Every view and schedule that can be exported. The page adds the sheets they are on."""
    sets = {}
    for saved in DB.FilteredElementCollector(doc).OfClass(DB.ViewSheetSet):
        for view in saved.Views:
            sets.setdefault(id_int(view.Id), []).append(saved.Name)

    def row(view, view_type):
        view_id = id_int(view.Id)
        return {'id': view_id, 'unique_id': view.UniqueId, 'name': _name(view), 'view_type': view_type,
                'source': 'view', 'sets': sorted(sets.get(view_id, [])), 'params': {}}

    rows = []
    for view in DB.FilteredElementCollector(doc).OfClass(DB.View):
        if (isinstance(view, (DB.ViewSheet, DB.ViewSchedule)) or view.IsTemplate
                or 'Schedule' in str(view.ViewType) or not view.CanBePrinted):
            continue
        rows.append(row(view, str(view.ViewType)))
    for schedule in _schedules(doc):
        rows.append(dict(row(schedule, 'Schedule'), is_schedule=True))
    return sorted(rows, key=lambda item: (natural_sort_key(item['name']), item['id']))
