# -*- coding: utf-8 -*-
"""Export into a template: the Revit reads. Call ONLY from the handler's Execute; nothing is written."""
import os

from Autodesk.Revit import DB

from bainona.ids import make_id
from bainona.sheet_data import SHEET_FIELD_BUILTINS, _parameter_readers, edit_keys, is_yesno, list_sheet_parameters
from bec_sheet_csv import param_value_string
from ssn_link_store import _bound_parameters, project_values

# Storage types whose value reads as text; an element id shows only a number.
SHOWN = ('String', 'Integer', 'Double')
BUILTINS = tuple(SHEET_FIELD_BUILTINS) + ('SHEET_SCALE',)  # Scale is read-only, so the grid leaves it out.


def model_name(doc):
    """The Revit file name without its extension; a local copy gives its central file's name."""
    path = u''
    if doc.IsWorkshared and not doc.IsDetached:
        central = doc.GetWorksharingCentralModelPath()
        if central is not None:
            path = DB.ModelPathUtils.ConvertModelPathToUserVisiblePath(central) or u''
    path = path or doc.PathName or u''
    return os.path.splitext(path.replace(u'/', u'\\').split(u'\\')[-1])[0] or doc.Title


def setup(doc):
    """{'targets': [[key, label]], 'project': {...}, 'model': name}: every sheet parameter that reads as text."""
    sheets = list(DB.FilteredElementCollector(doc).OfClass(DB.ViewSheet))
    skip = set(edit_keys()[key] for key in ('number', 'name'))  # Offered as the sheet number and name.
    targets = [[spec['key'], spec['label']] for spec in list_sheet_parameters(doc, sheets, BUILTINS)
               if spec['key'] not in skip and (spec['is_yesno'] or spec['storage'].split('.')[-1] in SHOWN)]
    if not sheets:
        targets = [[key, label] for key, label, unused in _bound_parameters(doc)]
    return {'targets': targets, 'project': project_values(doc), 'model': model_name(doc)}


def values(doc, ids, keys):
    """{'values': {str(id): {key: text}}, ...}; a sheet deleted meanwhile is simply missing."""
    readers = _parameter_readers(doc, [key for key in keys if not key.startswith(u'project:')])
    found = {}
    for sheet_id in ids:
        sheet = doc.GetElement(make_id(int(sheet_id)))
        if not isinstance(sheet, DB.ViewSheet):
            continue
        row = {}
        for key, identity in readers.items():
            param = sheet.get_Parameter(identity)
            if param is not None:
                row[key] = ((u'Yes' if param.AsInteger() == 1 else u'No') if is_yesno(param)
                            else param_value_string(param) or u'')
        found[str(sheet_id)] = row
    return {'values': found, 'project': project_values(doc), 'model': model_name(doc)}
