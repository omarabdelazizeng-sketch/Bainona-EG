# -*- coding: utf-8 -*-
# Symbol & Detail Catalog -- place one instance of every annotation symbol /
# tag / detail component, grouped category > family > type, with labels.
# Author: Omar Abdelaziz

__title__  = 'Symbol &\nDetail Catalog'
__author__ = 'Omar Abdelaziz'
__doc__    = """Version = 1.0.0.0
Date    = 14.10.2026

Places one instance of every chosen annotation symbol, tag and detail
component, grouped category > family > type, each with a text label.
Cascades down the view with optional multi-column wrapping.

Placement depends on symbol category and view type. Detail components
also work on Drafting views. If no suitable view is active the tool can
auto-create a Drafting view.

_____________________________________________________________________
Last Updates:
Versions are x.c.v.b -- x main (very major redesigns only), c a new feature
tested and working in Revit, v a fix confirmed working, b a failed attempt.
Only a Revit-confirmed outcome moves the number. Failed attempts are counted
until the next confirmed version resets them.
On 14.10.2026 the whole history below was REPLAYED under that rule, replacing
the old two-part numbers. "(was vN.N)" is the old label, which the commits,
PRs, CHANGELOG and TEST_CASES.md still use for that release.

- [17.12.2026] pending test -- Button title shortened to "List Symbols & Details".
- [14.11.2026] pending test -- Enclose symbol placement, regeneration and label in a per-row SubTransaction; abort the run on regeneration failure.
- [14.11.2026] pending test -- Reports a step Revit rolled back as failed
  instead of done (shared commit check).
- [14.11.2026] pending test -- Validate finite layout numbers, whole columns and positive row offset; clarify placement depends on category and view.
- [02.06.2026] 1.0.0.0 -- Initial release (was v1.0). Merges pyChilizer List Project Symbols and
                          List Detail Items.

_____________________________________________________________________
"""

# =============================================================================
# IMPORTS
# =============================================================================

from bainona.transactions import commit, safe_rollback
import math
from collections import OrderedDict

from Autodesk.Revit.DB import (
    BuiltInCategory,
    BuiltInParameter,
    ElementMulticategoryFilter,
    FamilyPlacementType,
    FilteredElementCollector,
    Line,
    SubTransaction,
    Transaction,
    ViewDrafting,
    ViewFamily,
    ViewFamilyType,
    ViewType,
    XYZ,
)
from Autodesk.Revit.Exceptions import RegenerationFailedException
from pyrevit import script as pyscript
from pyrevit.framework import List

from sc_window import OA_SymbolCatalogWindow
from bainona.legend import (
    activate_symbol,
    mm_to_internal,
    pick_point,
    place_label,
    symbol_family_name,
    symbol_type_name,
    view_scale_factor,
    LayoutCursor,
)
from bainona.errors import report_error

output = pyscript.get_output()
uidoc  = __revit__.ActiveUIDocument   # noqa: F821
doc    = uidoc.Document


# =============================================================================
# COLLECTION
# =============================================================================

def collect_symbols(categories):
    """Return OrderedDict[cat -> OrderedDict[family -> OrderedDict[type -> sym]]]
    for every element type in the chosen categories."""
    cat_list = List[BuiltInCategory](categories)
    multicat = ElementMulticategoryFilter(cat_list)
    coll = (FilteredElementCollector(doc)
            .WherePasses(multicat)
            .WhereElementIsElementType())

    ordered = OrderedDict()
    for sym in coll:
        try:
            cat = sym.get_Parameter(
                BuiltInParameter.ELEM_CATEGORY_PARAM).AsValueString()
        except Exception:
            cat = None
        if not cat:
            try:
                cat = sym.Category.Name
            except Exception:
                cat = 'Other'
        fam = symbol_family_name(sym) or '(no family)'
        typ = symbol_type_name(sym) or '(no type)'
        ordered.setdefault(cat, OrderedDict()).setdefault(
            fam, OrderedDict())[typ] = sym

    # sort the nested dicts by key
    out = OrderedDict()
    for cat in sorted(ordered):
        out[cat] = OrderedDict()
        for fam in sorted(ordered[cat]):
            out[cat][fam] = OrderedDict(
                sorted(ordered[cat][fam].items(), key=lambda kv: kv[0]))
    return out


def resolve_view(params):
    """Return (view, created_bool) or (None, False) if unusable. Must run
    inside a transaction when it may create a view."""
    view = doc.ActiveView
    if view.ViewType in (ViewType.Legend, ViewType.DraftingView):
        return view, False
    if not params['auto_view']:
        return None, False
    # Create a drafting view
    vft = None
    for v in FilteredElementCollector(doc).OfClass(ViewFamilyType):
        if v.ViewFamily == ViewFamily.Drafting:
            vft = v
            break
    if vft is None:
        return None, False
    new_view = ViewDrafting.Create(doc, vft.Id)
    return new_view, True


# =============================================================================
# MAIN
# =============================================================================

def main():
    # [1] Settings dialog
    window = OA_SymbolCatalogWindow(doc)
    window.ShowDialog()
    if window.result_params is None:
        output.print_md('**[SKIP] Symbol & Detail Catalog cancelled.**')
        return
    p = window.result_params

    # [2] Collect
    structure = collect_symbols(p['categories'])
    total_types = sum(len(structure[c][f])
                      for c in structure for f in structure[c])
    if total_types == 0:
        output.print_md('**[SKIP] No symbols found in the chosen categories.**')
        return

    # [3] Decide the view BEFORE picking (so we can warn early)
    active = doc.ActiveView
    needs_new = active.ViewType not in (ViewType.Legend, ViewType.DraftingView)
    if needs_new and not p['auto_view']:
        output.print_md('**[SKIP] Active view is not a Legend or Drafting view.** '
                        'Open one, or tick "Auto-create Drafting view".')
        return

    # [4] Pick point (skip if we will create a fresh view -- place at 0,0)
    if needs_new:
        origin = XYZ(0, 0, 0)
    else:
        origin = pick_point(uidoc, 'Pick the catalog top-left point')
        if origin is None:
            output.print_md('**[SKIP] No point picked.**')
            return

    # [5] Layout maths
    z = origin.Z
    # rough logical-row count for column budgeting
    logical_rows = total_types
    for c in structure:
        if p['group_by_cat']:
            logical_rows += 1
        logical_rows += len(structure[c])    # one header per family

    columns = max(1, p['columns'])

    # [6] Transaction
    t = Transaction(doc, 'Symbol & Detail Catalog')
    placed = {'types': 0, 'errors': 0}
    try:
        t.Start()

        view, created = resolve_view(p)
        if view is None:
            safe_rollback(t)
            output.print_md('**[SKIP] Could not resolve a usable view.**')
            return

        sf = view_scale_factor(view)

        def I(mm):
            return mm_to_internal(mm) * sf

        row_off  = I(p['row_offset_mm'])
        gap      = I(p['gap_mm'])
        col_gap  = I(p['col_gap_mm'])
        label_id = p['text_type_id']
        curve_len = I(2000)   # length for curve-based detail components

        rows_per_col = max(1, int(math.ceil(float(logical_rows) / columns)))
        cur = LayoutCursor(origin, col_width=col_gap,
                           max_drop=rows_per_col * row_off)

        def place_symbol(sym, point):
            activate_symbol(sym)
            try:
                fpt = sym.Family.FamilyPlacementType
            except Exception:
                fpt = None
            if fpt == FamilyPlacementType.CurveBasedDetail:
                p2 = XYZ(point.X + curve_len, point.Y, point.Z)
                inst = doc.Create.NewFamilyInstance(
                    Line.CreateBound(point, p2), sym, view)
            else:
                inst = doc.Create.NewFamilyInstance(point, sym, view)
            doc.Regenerate()
            return inst

        for cat in structure:
            if p['group_by_cat']:
                place_label(doc, view.Id, cur.point, cat, label_id,
                            bold=True, all_caps=True)
                cur.advance(row_off)

            for fam in structure[cat]:
                place_label(doc, view.Id, cur.point, fam, label_id, bold=True)
                cur.advance(row_off)

                for typ in structure[cat][fam]:
                    sym = structure[cat][fam][typ]
                    point = cur.point
                    row_tx = SubTransaction(doc)
                    try:
                        row_tx.Start()
                        inst = place_symbol(sym, point)
                        # label to the right of the symbol's bounding box
                        bb = inst.get_BoundingBox(view)
                        label_x = (bb.Max.X if bb else point.X) + gap
                        label_h = (bb.Max.Y - bb.Min.Y) if bb else row_off
                        place_label(doc, view.Id,
                                    XYZ(label_x, point.Y, z), typ, label_id)
                        commit(row_tx)
                        placed['types'] += 1
                        cur.advance(max(label_h, row_off))
                    except RegenerationFailedException:
                        raise
                    except Exception as ex:
                        safe_rollback(row_tx)
                        placed['errors'] += 1
                        output.print_md('  - skipped {0} : {1} -- {2}'.format(
                            fam, typ, str(ex)))
                        cur.advance(row_off)

        commit(t)

        if created:
            try:
                uidoc.ActiveView = view
            except Exception:
                pass
            output.print_md('*(Created a new Drafting view for the catalog.)*')

    except Exception as ex:
        safe_rollback(t)
        report_error('Building symbol catalog', ex, output, __title__)
        return

    output.print_md('**Symbol & Detail Catalog done.** Placed {0} type(s), '
                    'skipped {1}.'.format(placed['types'], placed['errors']))


if __name__ == '__main__':
    from bainona.errors import run_tool
    run_tool(main, __title__)
