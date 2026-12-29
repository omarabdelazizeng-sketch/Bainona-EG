# -*- coding: utf-8 -*-
"""Elements that failed an IDS check: find, select, or show in a 3D view.

Called only from SheetStudioHandler.Execute.
"""
import datetime

from Autodesk.Revit import DB
from System.Collections.Generic import List

from bainona.ids import make_id
from bainona.sheet_studio_logic import counted
from bainona.transactions import commit, safe_rollback
from oa_utils import make_unique_view_name


def match(doc, failures):
    """The failures with the Revit element of each, as plain dicts."""
    from bainona.ifc_element_map import build_ifc_element_map, match_ids_failures
    return match_ids_failures(failures, build_ifc_element_map(doc))[0]


def _existing(doc, element_ids):
    ids = List[DB.ElementId]()
    for value in element_ids:
        element_id = make_id(int(value))
        if doc.GetElement(element_id) is not None:
            ids.Add(element_id)
    if not ids.Count:
        raise ValueError('None of these elements is in the model any more.')
    return ids


def select(uidoc, element_ids):
    ids = _existing(uidoc.Document, element_ids)
    uidoc.Selection.SetElementIds(ids)
    return u'Selected {0} that failed the IDS check'.format(counted(ids.Count, 'element'))


def isolate(uidoc, element_ids):
    """A new 3D view with only these elements. Created and isolated together, or not at all."""
    doc = uidoc.Document
    ids = _existing(doc, element_ids)
    family_type = next((item for item in DB.FilteredElementCollector(doc).OfClass(DB.ViewFamilyType)
                        if item.ViewFamily == DB.ViewFamily.ThreeDimensional), None)
    if family_type is None:
        raise ValueError('This model has no 3D view type.')
    name = make_unique_view_name(doc, u'IDS failures ' + datetime.datetime.now().strftime('%Y-%m-%d %H-%M'))
    transaction = DB.Transaction(doc, 'Sheet Studio: IDS failures 3D view')
    try:
        transaction.Start()
        view = DB.View3D.CreateIsometric(doc, family_type.Id)
        view.Name = name
        doc.Regenerate()
        view.IsolateElementsTemporary(ids)
        commit(transaction)
    except Exception:
        safe_rollback(transaction)
        raise
    uidoc.ActiveView = view
    return u"Created 3D view '{0}' with {1}".format(name, counted(ids.Count, 'failing element'))
