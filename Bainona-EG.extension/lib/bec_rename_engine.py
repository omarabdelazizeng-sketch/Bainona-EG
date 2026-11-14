# -*- coding: utf-8 -*-
from bainona.transactions import commit, safe_rollback, CommitFailed
from Autodesk.Revit.DB import (
    Transaction,
    FilteredElementCollector,
    FilteredWorksetCollector,
    SharedParameterElement,
    LinePatternElement,
    FillPatternElement,
    Family,
    FamilySymbol,
    View,
    ViewSheet,
    Material,
    TextNoteType,
    DimensionType,
    FilledRegionType,
    ParameterFilterElement,
    WorksetTable,
    WorksetKind,
    Element,
    BuiltInCategory,
    BuiltInParameter,
)
# MultiLeaderType was removed in Revit 2022+ — import conditionally
try:
    from Autodesk.Revit.DB import MultiLeaderType as _MultiLeaderType
except ImportError:
    _MultiLeaderType = None
import re
import os
import shutil

from pyrevit import script as _pyscript

# Module logger -- diagnostics surface only when pyRevit debug mode is on,
# instead of spamming the output panel via print().
_logger = _pyscript.get_logger()

# =============================================================================
# CATEGORY KEYS
# =============================================================================

CAT_SHARED_PARAMS   = "shared_params"
CAT_PROJECT_PARAMS  = "project_params"
CAT_LINE_PATTERNS   = "line_patterns"
CAT_FILL_PATTERNS   = "fill_patterns"
CAT_MATERIALS       = "materials"
CAT_OBJECT_STYLES   = "object_styles"
CAT_ANNO_STYLES     = "anno_styles"
CAT_VIEW_TEMPLATES  = "view_templates"
CAT_SHEETS_VIEWS    = "sheets_views"   # legacy combined scan (kept for back-compat)
CAT_VIEWS           = "views"
CAT_SHEETS          = "sheets"
CAT_VIEW_FILTERS    = "view_filters"
CAT_FAMILIES        = "families"
CAT_FAMILY_TYPES    = "family_types"
CAT_ROOM_NAMES      = "room_names"
CAT_WORKSETS        = "worksets"

ALL_CATEGORIES = [
    CAT_SHARED_PARAMS, CAT_PROJECT_PARAMS,
    CAT_LINE_PATTERNS, CAT_FILL_PATTERNS,
    CAT_MATERIALS, CAT_OBJECT_STYLES, CAT_ANNO_STYLES,
    CAT_VIEW_TEMPLATES, CAT_VIEWS, CAT_SHEETS, CAT_VIEW_FILTERS,
    CAT_FAMILIES, CAT_FAMILY_TYPES, CAT_ROOM_NAMES, CAT_WORKSETS,
]

CATEGORY_LABELS = {
    CAT_SHARED_PARAMS:  "Shared Params",
    CAT_PROJECT_PARAMS: "Project Params",
    CAT_LINE_PATTERNS:  "Line Patterns",
    CAT_FILL_PATTERNS:  "Fill Patterns",
    CAT_MATERIALS:      "Materials",
    CAT_OBJECT_STYLES:  "Object Styles",
    CAT_ANNO_STYLES:    "Anno Styles",
    CAT_VIEW_TEMPLATES: "View Templates",
    CAT_SHEETS_VIEWS:   "Sheets & Views",
    CAT_VIEWS:          "Views",
    CAT_SHEETS:         "Sheets",
    CAT_VIEW_FILTERS:   "View Filters",
    CAT_FAMILIES:       "Families",
    CAT_FAMILY_TYPES:   "Family Types",
    CAT_ROOM_NAMES:     "Room Names",
    CAT_WORKSETS:       "Worksets",
}


# =============================================================================
# TRANSFORM
# =============================================================================

def apply_transform(name, config):
    """Return the transformed name: prefix + find/replace(name) + suffix.

    All three operations are optional and applied together in that order, so
    e.g. a prefix and a find/replace can both take effect on the same name.
    """
    result = name
    find = config.get("find", "")
    if find:
        replace = config.get("replace", "")
        if config.get("case_sensitive", False):
            result = result.replace(find, replace)
        else:
            result = re.sub(re.escape(find), lambda m: replace, result, flags=re.IGNORECASE)
    return config.get("prefix", "") + result + config.get("suffix", "")


# =============================================================================
# SCAN HELPERS
# =============================================================================

def _collect_categories_recursive(cat_name_map, results, config):
    """Walk a CategoryNameMap and its subcategories, collecting rename candidates."""
    for cat in cat_name_map:
        name = cat.Name
        new_name = apply_transform(name, config)
        if new_name != name:
            results.append({
                "element": None,
                "current": name,
                "new": new_name,
                "id": cat.Id,
                "extra": {"category": cat},
                "selected": True,
            })
        try:
            subs = cat.SubCategories
            if subs is not None and subs.Size > 0:
                _collect_categories_recursive(subs, results, config)
        except Exception:
            pass


def _scan_shared_params(doc, config):
    results = []
    try:
        it = doc.ParameterBindings.ForwardIterator()
        it.Reset()
        while it.MoveNext():
            defn = it.Key
            elem = doc.GetElement(defn.Id)
            if isinstance(elem, SharedParameterElement):
                name = defn.Name
                new_name = apply_transform(name, config)
                if new_name != name:
                    results.append({
                        "element": elem,
                        "current": name,
                        "new": new_name,
                        "id": elem.Id,
                        "extra": {"guid": str(elem.GuidValue)},
                        "selected": True,
                    })
    except Exception:
        pass
    return results


def _scan_project_params(doc, config):
    results = []
    try:
        it = doc.ParameterBindings.ForwardIterator()
        it.Reset()
        while it.MoveNext():
            defn = it.Key
            elem = doc.GetElement(defn.Id)
            if not isinstance(elem, SharedParameterElement):
                name = defn.Name
                new_name = apply_transform(name, config)
                if new_name != name:
                    results.append({
                        "element": elem,
                        "current": name,
                        "new": new_name,
                        "id": elem.Id if elem is not None else None,
                        "extra": {},
                        "selected": True,
                    })
    except Exception:
        pass
    return results


def _scan_line_patterns(doc, config):
    results = []
    try:
        for lp in FilteredElementCollector(doc).OfClass(LinePatternElement):
            if lp.Name == "<Solid>":
                continue
            name = lp.Name
            new_name = apply_transform(name, config)
            if new_name != name:
                results.append({
                    "element": lp,
                    "current": name,
                    "new": new_name,
                    "id": lp.Id,
                    "extra": {},
                    "selected": True,
                })
    except Exception:
        pass
    return results


def _scan_fill_patterns(doc, config):
    results = []
    try:
        for fp in FilteredElementCollector(doc).OfClass(FillPatternElement):
            name = fp.Name
            new_name = apply_transform(name, config)
            if new_name != name:
                results.append({
                    "element": fp,
                    "current": name,
                    "new": new_name,
                    "id": fp.Id,
                    "extra": {},
                    "selected": True,
                })
    except Exception:
        pass
    return results


def _scan_materials(doc, config):
    results = []
    try:
        for mat in FilteredElementCollector(doc).OfClass(Material):
            name = mat.Name
            new_name = apply_transform(name, config)
            if new_name != name:
                results.append({
                    "element": mat,
                    "current": name,
                    "new": new_name,
                    "id": mat.Id,
                    "extra": {},
                    "selected": True,
                })
    except Exception:
        pass
    return results


def _scan_object_styles(doc, config):
    results = []
    try:
        _collect_categories_recursive(doc.Settings.Categories, results, config)
    except Exception:
        pass
    return results


def _scan_anno_styles(doc, config):
    results = []
    anno_classes = [TextNoteType, DimensionType, FilledRegionType]
    if _MultiLeaderType is not None:
        anno_classes.append(_MultiLeaderType)
    for cls in anno_classes:
        try:
            for elem in FilteredElementCollector(doc).OfClass(cls):
                try:
                    name = Element.Name.GetValue(elem)
                except Exception:
                    continue
                new_name = apply_transform(name, config)
                if new_name != name:
                    results.append({
                        "element": elem,
                        "current": name,
                        "new": new_name,
                        "id": elem.Id,
                        "extra": {},
                        "selected": True,
                    })
        except Exception:
            pass
    return results


def _scan_view_templates(doc, config):
    results = []
    raw = 0
    templates = 0
    for v in FilteredElementCollector(doc).OfClass(View):
        raw += 1
        try:
            if not v.IsTemplate:
                continue
            templates += 1
            name = v.Name
            new_name = apply_transform(name, config)
            if new_name != name:
                results.append({
                    "element": v,
                    "current": name,
                    "new": new_name,
                    "id": v.Id,
                    "extra": {},
                    "selected": True,
                })
        except Exception as ex:
            _logger.debug("[BEC view_templates] skip view id={0}: {1}".format(
                getattr(v, "Id", "?"), ex))
    _logger.debug("[BEC view_templates] raw views={0}, templates={1}, matches={2}".format(
        raw, templates, len(results)))
    return results


def _scan_sheets_views(doc, config):
    results = []
    raw = 0
    non_templates = 0
    for v in FilteredElementCollector(doc).OfClass(View):
        raw += 1
        try:
            if v.IsTemplate:
                continue
            non_templates += 1
            name = v.Name
            new_name = apply_transform(name, config)
            if new_name != name:
                results.append({
                    "element": v,
                    "current": name,
                    "new": new_name,
                    "id": v.Id,
                    "extra": {},
                    "selected": True,
                })
        except Exception as ex:
            _logger.debug("[BEC sheets_views] skip view id={0}: {1}".format(
                getattr(v, "Id", "?"), ex))
    _logger.debug("[BEC sheets_views] raw views={0}, non_templates={1}, matches={2}".format(
        raw, non_templates, len(results)))
    return results


def _scan_families(doc, config):
    results = []
    try:
        for fam in FilteredElementCollector(doc).OfClass(Family):
            name = Element.Name.GetValue(fam)
            new_name = apply_transform(name, config)
            if new_name != name:
                cat_name = ""
                try:
                    if fam.FamilyCategory is not None:
                        cat_name = fam.FamilyCategory.Name
                except Exception:
                    pass
                results.append({
                    "element": fam,
                    "current": name,
                    "new": new_name,
                    "id": fam.Id,
                    "extra": {"category": cat_name},
                    "selected": True,
                })
    except Exception:
        pass
    return results


def _scan_views(doc, config):
    """Non-template graphical views (everything View-derived except sheets)."""
    results = []
    for v in FilteredElementCollector(doc).OfClass(View):
        try:
            if v.IsTemplate or isinstance(v, ViewSheet):
                continue
            name = v.Name
            new_name = apply_transform(name, config)
            if new_name != name:
                results.append({
                    "element": v,
                    "current": name,
                    "new": new_name,
                    "id": v.Id,
                    "extra": {},
                    "selected": True,
                })
        except Exception as ex:
            _logger.debug("[BEC views] skip view id={0}: {1}".format(
                getattr(v, "Id", "?"), ex))
    return results


def _scan_sheets(doc, config):
    """Sheet names (ViewSheet)."""
    results = []
    for s in FilteredElementCollector(doc).OfClass(ViewSheet):
        try:
            if s.IsTemplate:
                continue
            name = s.Name
            new_name = apply_transform(name, config)
            if new_name != name:
                results.append({
                    "element": s,
                    "current": name,
                    "new": new_name,
                    "id": s.Id,
                    "extra": {"number": s.SheetNumber},
                    "selected": True,
                })
        except Exception as ex:
            _logger.debug("[BEC sheets] skip sheet id={0}: {1}".format(
                getattr(s, "Id", "?"), ex))
    return results


def _scan_family_types(doc, config):
    results = []
    try:
        for sym in FilteredElementCollector(doc).OfClass(FamilySymbol):
            try:
                name = Element.Name.GetValue(sym)
            except Exception:
                continue
            new_name = apply_transform(name, config)
            if new_name != name:
                fam_name = ""
                try:
                    if sym.Family is not None:
                        fam_name = Element.Name.GetValue(sym.Family)
                except Exception:
                    pass
                results.append({
                    "element": sym,
                    "current": name,
                    "new": new_name,
                    "id": sym.Id,
                    "extra": {"family": fam_name},
                    "selected": True,
                })
    except Exception:
        pass
    return results


def _scan_room_names(doc, config):
    results = []
    try:
        rooms = (FilteredElementCollector(doc)
                 .OfCategory(BuiltInCategory.OST_Rooms)
                 .WhereElementIsNotElementType())
        for room in rooms:
            try:
                # Skip unplaced / redundant rooms (no location → no real name to edit)
                if room.Location is None:
                    continue
                p = room.get_Parameter(BuiltInParameter.ROOM_NAME)
                if p is None:
                    continue
                name = p.AsString()
                if not name:
                    continue
            except Exception:
                continue
            new_name = apply_transform(name, config)
            if new_name != name:
                number = ""
                try:
                    np = room.get_Parameter(BuiltInParameter.ROOM_NUMBER)
                    if np is not None:
                        number = np.AsString() or ""
                except Exception:
                    pass
                results.append({
                    "element": room,
                    "current": name,
                    "new": new_name,
                    "id": room.Id,
                    "extra": {"number": number},
                    "selected": True,
                })
    except Exception:
        pass
    return results


def _scan_view_filters(doc, config):
    results = []
    try:
        for vf in FilteredElementCollector(doc).OfClass(ParameterFilterElement):
            name = vf.Name
            new_name = apply_transform(name, config)
            if new_name != name:
                results.append({
                    "element": vf,
                    "current": name,
                    "new": new_name,
                    "id": vf.Id,
                    "extra": {},
                    "selected": True,
                })
    except Exception:
        pass
    return results


def _scan_worksets(doc, config):
    results = []
    try:
        if not doc.IsWorkshared:
            return results
        for ws in FilteredWorksetCollector(doc).OfKind(WorksetKind.UserWorkset):
            name = ws.Name
            new_name = apply_transform(name, config)
            if new_name != name:
                results.append({
                    "element": None,
                    "current": name,
                    "new": new_name,
                    "id": ws.Id,
                    "extra": {},
                    "selected": True,
                })
    except Exception:
        pass
    return results


# =============================================================================
# PUBLIC API — SCAN
# =============================================================================

_SCANNERS = {
    CAT_SHARED_PARAMS:  _scan_shared_params,
    CAT_PROJECT_PARAMS: _scan_project_params,
    CAT_LINE_PATTERNS:  _scan_line_patterns,
    CAT_FILL_PATTERNS:  _scan_fill_patterns,
    CAT_MATERIALS:      _scan_materials,
    CAT_OBJECT_STYLES:  _scan_object_styles,
    CAT_ANNO_STYLES:    _scan_anno_styles,
    CAT_VIEW_TEMPLATES: _scan_view_templates,
    CAT_SHEETS_VIEWS:   _scan_sheets_views,
    CAT_VIEWS:          _scan_views,
    CAT_SHEETS:         _scan_sheets,
    CAT_VIEW_FILTERS:   _scan_view_filters,
    CAT_FAMILIES:       _scan_families,
    CAT_FAMILY_TYPES:   _scan_family_types,
    CAT_ROOM_NAMES:     _scan_room_names,
    CAT_WORKSETS:       _scan_worksets,
}


def scan_model(doc, categories, config):
    """
    Scan the model for rename candidates.

    categories: list of CAT_* constants to scan.
    config:     transform config dict (see apply_transform).
    Returns:    { cat_key: [item_dict, ...] } — only non-empty categories included.
    """
    import traceback
    _logger.debug("[BEC scan] config: {0}".format(config))
    _logger.debug("[BEC scan] categories: {0}".format(categories))
    results = {}
    for cat in categories:
        scanner = _SCANNERS.get(cat)
        if scanner is None:
            _logger.debug("[BEC scan] {0}: no scanner registered (skipped)".format(cat))
            continue
        try:
            items = scanner(doc, config)
        except Exception:
            _logger.error("[BEC scan] {0}: scanner crashed:\n{1}".format(cat, traceback.format_exc()))
            continue
        _logger.debug("[BEC scan] {0}: {1} matches".format(cat, len(items)))
        if items:
            results[cat] = items
    return results


# =============================================================================
# SHARED PARAMETER FILE HELPERS
# =============================================================================

def _update_txt_file_inplace(txt_path, items):
    """Mode A: backup .txt then regex-replace NAME fields for selected items."""
    bak_path = txt_path + ".bak"
    shutil.copy2(txt_path, bak_path)

    with open(txt_path, "r", encoding="utf-8") as f:
        content = f.read()

    for item in items:
        if not item.get("selected", True):
            continue
        content = re.sub(
            r'(^PARAM\t[^\t]+\t)' + re.escape(item["current"]),
            r'\g<1>' + item["new"],
            content,
            flags=re.MULTILINE,
        )

    with open(txt_path, "w", encoding="utf-8") as f:
        f.write(content)

    return bak_path


def _reconstruct_txt_file(doc, save_path, rename_map):
    """
    Mode B: write a fresh shared parameter .txt from model GUIDs.
    rename_map: { old_name: new_name } for params being renamed.
    """
    all_shared = list(
        FilteredElementCollector(doc).OfClass(SharedParameterElement)
    )

    # Collect unique groups (BuiltInParameterGroup → label)
    groups = {}  # label → id
    for elem in all_shared:
        try:
            defn = elem.GetDefinition()
            label = str(defn.ParameterGroup)
        except Exception:
            label = "Other"
        if label not in groups:
            groups[label] = len(groups) + 1

    lines = [
        "# This is a Revit shared parameter file.",
        "# Do not edit manually.",
        "*META\tVERSION\tMINVERSION",
        "META\t2\t1",
        "*GROUP\tID\tNAME",
    ]
    for label, gid in sorted(groups.items(), key=lambda x: x[1]):
        lines.append("GROUP\t{0}\t{1}".format(gid, label))

    lines.append("*PARAM\tGUID\tNAME\tDATATYPE\tDATACATEGORY\tGROUP\tVISIBLE\tDESCRIPTION\tUSERMODIFIABLE")

    for elem in all_shared:
        try:
            defn = elem.GetDefinition()
            guid = str(elem.GuidValue)
            name = defn.Name
            final_name = rename_map.get(name, name)
            try:
                dtype = str(defn.ParameterType).upper()
            except Exception:
                dtype = "TEXT"
            try:
                group_label = str(defn.ParameterGroup)
            except Exception:
                group_label = "Other"
            gid = groups.get(group_label, 1)
            lines.append(
                "PARAM\t{0}\t{1}\t{2}\t\t{3}\t1\t\t1".format(
                    guid, final_name, dtype, gid
                )
            )
        except Exception:
            pass

    content = "\r\n".join(lines) + "\r\n"
    with open(save_path, "w", encoding="utf-8") as f:
        f.write(content)


# =============================================================================
# PUBLIC API — EXECUTE
# =============================================================================

def execute_rename(doc, scan_results, sp_config, log_callback):
    """
    Apply renames to the model.

    scan_results: { cat_key: [item_dict, ...] } — items must have "selected" key.
    sp_config: {
        "mode": "txt_file" | "reconstruct" | None,
        "txt_path": str,      # Mode A: path to existing .txt
        "save_path": str,     # Mode B: path to write reconstructed .txt
    }
    log_callback: callable(str) — called per event.
    Returns: number of errors.
    """
    # --- Handle shared parameter .txt BEFORE transaction ---
    sp_items = scan_results.get(CAT_SHARED_PARAMS, [])
    sp_mode = sp_config.get("mode") if sp_config else None
    txt_was_modified = False
    errors = 0

    if sp_items and sp_mode == "txt_file":
        txt_path = sp_config.get("txt_path", "")
        if txt_path and os.path.isfile(txt_path):
            try:
                bak = _update_txt_file_inplace(txt_path, sp_items)
                log_callback(u"✓ Backup saved: " + bak)
                log_callback(u"✓ Shared parameter .txt file updated")
                txt_was_modified = True
            except Exception as ex:
                log_callback(u"ERR: Could not update .txt file | " + str(ex))
                errors += 1

    elif sp_items and sp_mode == "reconstruct":
        save_path = sp_config.get("save_path", "")
        if save_path:
            try:
                rename_map = {
                    item["current"]: item["new"]
                    for item in sp_items
                    if item.get("selected", True)
                }
                _reconstruct_txt_file(doc, save_path, rename_map)
                log_callback(
                    u"✓ Shared parameter .txt reconstructed and saved: " + save_path
                )
            except Exception as ex:
                log_callback(u"ERR: Could not reconstruct .txt file | " + str(ex))
                errors += 1

    # --- Revit transaction ---
    t = Transaction(doc, "Project Rebrand — BEC Tools")
    success_messages = []
    try:
        t.Start()
        for cat_key, items in scan_results.items():
            for item in items:
                if not item.get("selected", True):
                    continue
                try:
                    if cat_key == CAT_WORKSETS:
                        WorksetTable.RenameWorkset(doc, item["id"], item["new"])
                    elif cat_key == CAT_OBJECT_STYLES:
                        item["extra"]["category"].Name = item["new"]
                    elif cat_key == CAT_ROOM_NAMES:
                        item["element"].get_Parameter(
                            BuiltInParameter.ROOM_NAME).Set(item["new"])
                    elif item["element"] is not None:
                        item["element"].Name = item["new"]
                    success_messages.append(
                        u"✓ {0} → {1}".format(item["current"], item["new"])
                    )
                except Exception as ex:
                    log_callback(
                        u"ERR: {0} → {1} | {2}".format(
                            item["current"], item["new"], str(ex)
                        )
                    )
                    errors += 1
        commit(t)
        for message in success_messages:
            log_callback(message)
    except Exception as commit_ex:
        safe_rollback(t)
        log_callback(
            u"⚠ Transaction failed and was rolled back. "
            u"No Revit elements were renamed."
        )
        log_callback(u"  Detail: " + str(commit_ex))
        if txt_was_modified:
            log_callback(
                u"⚠ .txt file was updated before the failure. "
                u"Restore from .bak if needed."
            )
        if isinstance(commit_ex, CommitFailed):
            raise
        errors += 1

    return errors
