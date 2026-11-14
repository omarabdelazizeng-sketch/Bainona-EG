# -*- coding: utf-8 -*-
from bainona.ids import id_int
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
import codecs
import datetime

try:
    _unicode = unicode
except NameError:
    _unicode = str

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

def _detect_file_encoding(path):
    """Detect whether a shared parameter file is UTF-16 LE/BE with BOM, UTF-8 with BOM,
    or plain UTF-8. Defaults to utf-16 (Revit's standard UTF-16 LE with BOM)."""
    try:
        with open(path, "rb") as f:
            head = f.read(4)
        if head.startswith(codecs.BOM_UTF16_LE):
            return "utf-16"
        if head.startswith(codecs.BOM_UTF16_BE):
            return "utf-16-be"
        if head.startswith(codecs.BOM_UTF8):
            return "utf-8-sig"
        with open(path, "rb") as f:
            f.read().decode("utf-8")
        return "utf-8"
    except Exception:
        return "utf-16"


def _create_timestamped_backup(path):
    """Create a timestamped .bak copy of path. Never overwrite an existing .bak blindly."""
    timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    candidate = "{0}.{1}.bak".format(path, timestamp)
    counter = 1
    while os.path.exists(candidate):
        candidate = "{0}.{1}_{2}.bak".format(path, timestamp, counter)
        counter += 1
    shutil.copy2(path, candidate)
    return candidate


def _update_txt_file_inplace(txt_path, items):
    """Mode A: parse tab-separated PARAM lines and match the GUID field exactly
    for selected definitions only. Writes back using the detected encoding."""
    guid_map = {}
    for item in items:
        if not item.get("selected", True):
            continue
        guid = item.get("extra", {}).get("guid")
        if not guid and item.get("element") and hasattr(item["element"], "GuidValue"):
            guid = str(item["element"].GuidValue)
        if guid:
            guid_map[guid.strip().lower()] = item["new"]

    enc = _detect_file_encoding(txt_path)
    with codecs.open(txt_path, "r", encoding=enc) as f:
        lines = f.readlines()

    new_lines = []
    renamed_count = 0
    for line in lines:
        if line.startswith(u"PARAM\t"):
            ends_crlf = line.endswith(u"\r\n")
            ends_lf = line.endswith(u"\n") and not ends_crlf
            content = line.rstrip(u"\r\n")
            parts = content.split(u"\t")
            if len(parts) > 2:
                param_guid = parts[1].strip().lower()
                if param_guid in guid_map:
                    parts[2] = _unicode(guid_map[param_guid])
                    content = u"\t".join(parts)
                    renamed_count += 1
            if ends_crlf:
                line = content + u"\r\n"
            elif ends_lf:
                line = content + u"\n"
            else:
                line = content
        new_lines.append(line)

    with codecs.open(txt_path, "w", encoding=enc) as f:
        f.writelines(new_lines)

    return renamed_count


def _read_definition_datatype(defn):
    """Resolve shared parameter datatype string across Revit 2021-2026 without defaulting to TEXT."""
    from Autodesk.Revit import DB
    if hasattr(defn, "GetDataType"):
        try:
            forge_id = defn.GetDataType()
            if forge_id:
                if hasattr(DB, "UnitUtils") and hasattr(DB.UnitUtils, "GetTypeCatalogStringForSpec"):
                    try:
                        s = DB.UnitUtils.GetTypeCatalogStringForSpec(forge_id)
                        if s:
                            return str(s).upper()
                    except Exception:
                        pass
                if hasattr(DB, "SpecUtils") and hasattr(DB.SpecUtils, "GetTypeCatalogStringForSpec"):
                    try:
                        s = DB.SpecUtils.GetTypeCatalogStringForSpec(forge_id)
                        if s:
                            return str(s).upper()
                    except Exception:
                        pass
                if hasattr(DB, "SpecTypeId"):
                    for attr in ["Length", "Area", "Volume", "Angle", "Number"]:
                        if hasattr(DB.SpecTypeId, attr) and getattr(DB.SpecTypeId, attr) == forge_id:
                            return attr.upper()
                    if hasattr(DB.SpecTypeId, "String") and hasattr(DB.SpecTypeId.String, "Text") and DB.SpecTypeId.String.Text == forge_id:
                        return "TEXT"
                    if hasattr(DB.SpecTypeId, "Int") and hasattr(DB.SpecTypeId.Int, "Integer") and DB.SpecTypeId.Int.Integer == forge_id:
                        return "INTEGER"
                    if hasattr(DB.SpecTypeId, "Boolean") and hasattr(DB.SpecTypeId.Boolean, "YesNo") and DB.SpecTypeId.Boolean.YesNo == forge_id:
                        return "YESNO"
        except Exception:
            pass

    if hasattr(defn, "ParameterType"):
        try:
            pt = defn.ParameterType
            if pt != DB.ParameterType.Invalid:
                return str(pt).upper()
        except Exception:
            pass

    return None


def _reconstruct_txt_file(doc, save_path, rename_map):
    """
    Mode B: write a fresh shared parameter .txt from model GUIDs.
    rename_map: { old_name: new_name } for params being renamed.
    Preserves datatype, data category, group, visibility, description and user-modifiable flags.
    Refuses any definition whose metadata cannot be read.
    """
    all_shared = list(
        FilteredElementCollector(doc).OfClass(SharedParameterElement)
    )

    from Autodesk.Revit import DB

    ext_defs = {}
    try:
        sp_file = doc.Application.OpenSharedParameterFile()
        if sp_file:
            for grp in sp_file.Groups:
                for ed in grp.Definitions:
                    if hasattr(ed, "GUID"):
                        ext_defs[str(ed.GUID).lower()] = ed
    except Exception:
        pass

    groups = {}  # label -> id
    valid_defs = []
    refused_defs = []

    for elem in all_shared:
        try:
            defn = elem.GetDefinition()
            if defn is None:
                refused_defs.append((str(elem.Id), "Definition is None"))
                continue
            name = defn.Name
            guid = str(elem.GuidValue)
            ext_def = ext_defs.get(guid.lower())

            # Datatype
            dtype = _read_definition_datatype(defn)
            if not dtype and ext_def:
                dtype = _read_definition_datatype(ext_def)
            if not dtype:
                refused_defs.append((name, "Cannot read datatype"))
                continue

            # Data category
            datacat = ""
            cat_obj = None
            if hasattr(defn, "FamilyTypeCategory"):
                try:
                    cat_obj = defn.FamilyTypeCategory
                except Exception:
                    refused_defs.append((name, "Cannot read FamilyTypeCategory"))
                    continue
            elif ext_def and hasattr(ext_def, "FamilyTypeCategory"):
                try:
                    cat_obj = ext_def.FamilyTypeCategory
                except Exception:
                    refused_defs.append((name, "Cannot read FamilyTypeCategory"))
                    continue
            if cat_obj is not None:
                try:
                    datacat = str(id_int(cat_obj.Id))
                except Exception:
                    refused_defs.append((name, "Cannot read FamilyTypeCategory Id"))
                    continue

            # Group
            group_label = None
            if hasattr(defn, "GetGroupTypeId"):
                try:
                    gt = defn.GetGroupTypeId()
                    if gt:
                        if hasattr(DB, "LabelUtils") and hasattr(DB.LabelUtils, "GetLabelForGroup"):
                            try:
                                group_label = DB.LabelUtils.GetLabelForGroup(gt)
                            except Exception:
                                pass
                        if not group_label:
                            group_label = gt.TypeId if hasattr(gt, "TypeId") else str(gt)
                except Exception:
                    group_label = None
            if not group_label and hasattr(defn, "ParameterGroup"):
                try:
                    group_label = str(defn.ParameterGroup)
                except Exception:
                    group_label = None
            if not group_label and ext_def and hasattr(ext_def, "OwnerGroup"):
                try:
                    group_label = ext_def.OwnerGroup.Name
                except Exception:
                    group_label = None
            if not group_label:
                refused_defs.append((name, "Cannot read group"))
                continue

            if group_label not in groups:
                groups[group_label] = len(groups) + 1
            gid = groups[group_label]

            # Visibility
            vis = None
            if hasattr(defn, "Visible"):
                try:
                    vis = 1 if defn.Visible else 0
                except Exception:
                    pass
            if vis is None and ext_def and hasattr(ext_def, "Visible"):
                try:
                    vis = 1 if ext_def.Visible else 0
                except Exception:
                    pass
            if vis is None:
                refused_defs.append((name, "Cannot read Visible flag"))
                continue

            # Description
            desc = None
            if hasattr(defn, "Description"):
                try:
                    desc_val = defn.Description
                    if desc_val is not None:
                        desc = _unicode(desc_val).replace(u"\t", u" ").replace(u"\r", u"").replace(u"\n", u" ")
                    else:
                        desc = u""
                except Exception:
                    pass
            if desc is None and ext_def and hasattr(ext_def, "Description"):
                try:
                    desc_val = ext_def.Description
                    if desc_val is not None:
                        desc = _unicode(desc_val).replace(u"\t", u" ").replace(u"\r", u"").replace(u"\n", u" ")
                    else:
                        desc = u""
                except Exception:
                    pass
            if desc is None:
                desc = u""

            # User-modifiable
            umod = None
            if hasattr(defn, "UserModifiable"):
                try:
                    umod = 1 if defn.UserModifiable else 0
                except Exception:
                    pass
            if umod is None and ext_def and hasattr(ext_def, "UserModifiable"):
                try:
                    umod = 1 if ext_def.UserModifiable else 0
                except Exception:
                    pass
            if umod is None:
                refused_defs.append((name, "Cannot read UserModifiable flag"))
                continue

            final_name = rename_map.get(name, name)
            valid_defs.append({
                "guid": guid,
                "name": final_name,
                "datatype": dtype,
                "datacategory": datacat,
                "group_id": gid,
                "visible": vis,
                "description": desc,
                "usermodifiable": umod,
            })
        except Exception as ex:
            refused_defs.append((str(elem.Id), str(ex)))

    if not valid_defs:
        return 0, refused_defs

    lines = [
        u"# This is a Revit shared parameter file.",
        u"# Do not edit manually.",
        u"*META\tVERSION\tMINVERSION",
        u"META\t2\t1",
        u"*GROUP\tID\tNAME",
    ]
    for label, gid in sorted(groups.items(), key=lambda x: x[1]):
        lines.append(u"GROUP\t{0}\t{1}".format(gid, label))

    lines.append(u"*PARAM\tGUID\tNAME\tDATATYPE\tDATACATEGORY\tGROUP\tVISIBLE\tDESCRIPTION\tUSERMODIFIABLE")

    for vd in valid_defs:
        lines.append(
            u"PARAM\t{0}\t{1}\t{2}\t{3}\t{4}\t{5}\t{6}\t{7}".format(
                vd["guid"], vd["name"], vd["datatype"], vd["datacategory"],
                vd["group_id"], vd["visible"], vd["description"], vd["usermodifiable"]
            )
        )

    enc = "utf-16"
    if os.path.exists(save_path):
        enc = _detect_file_encoding(save_path)

    content = u"\r\n".join(lines) + u"\r\n"
    with codecs.open(save_path, "w", encoding=enc) as f:
        f.write(content)

    return len(valid_defs), refused_defs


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
    backup_file = None
    target_file = None
    is_new_file = False
    errors = 0

    if sp_items and sp_mode == "txt_file":
        txt_path = sp_config.get("txt_path", "")
        if txt_path and os.path.isfile(txt_path):
            try:
                backup_file = _create_timestamped_backup(txt_path)
                target_file = txt_path
                log_callback(u"✓ Backup saved: " + backup_file)
                renamed_count = _update_txt_file_inplace(txt_path, sp_items)
                log_callback(u"✓ Shared parameter .txt file updated ({0} matched)".format(renamed_count))
                txt_was_modified = True
            except Exception as ex:
                log_callback(u"ERR: Could not update .txt file | " + str(ex))
                errors += 1
                return errors
        else:
            log_callback(u"ERR: Shared parameter .txt file not found: " + str(txt_path))
            errors += 1
            return errors

    elif sp_items and sp_mode == "reconstruct":
        save_path = sp_config.get("save_path", "")
        if save_path:
            try:
                target_file = save_path
                if os.path.isfile(save_path):
                    backup_file = _create_timestamped_backup(save_path)
                    log_callback(u"✓ Backup saved: " + backup_file)
                else:
                    is_new_file = True

                rename_map = {
                    item["current"]: item["new"]
                    for item in sp_items
                    if item.get("selected", True)
                }
                valid_count, refused_defs = _reconstruct_txt_file(doc, save_path, rename_map)
                for ref_name, ref_reason in refused_defs:
                    log_callback(u"ERR: Refused shared parameter '{0}': {1}".format(ref_name, ref_reason))
                    errors += 1
                if valid_count == 0:
                    log_callback(u"ERR: No shared parameters could be reconstructed.")
                    errors += 1
                    return errors
                refused_names = set(r[0] for r in refused_defs)
                for item in sp_items:
                    if item.get("current") in refused_names:
                        item["selected"] = False
                log_callback(
                    u"✓ Shared parameter .txt reconstructed and saved ({0} parameter(s)): {1}".format(
                        valid_count, save_path
                    )
                )
                txt_was_modified = True
            except Exception as ex:
                log_callback(u"ERR: Could not reconstruct .txt file | " + str(ex))
                errors += 1
                return errors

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
            if backup_file and os.path.isfile(backup_file):
                try:
                    shutil.copy2(backup_file, target_file)
                    log_callback(
                        u"⚠ Restored original shared parameter file from backup: " + backup_file
                    )
                except Exception as rest_ex:
                    log_callback(
                        u"ERR: Failed to restore backup file: " + str(rest_ex)
                    )
            elif is_new_file and target_file and os.path.isfile(target_file):
                try:
                    os.remove(target_file)
                    log_callback(
                        u"⚠ Removed reconstructed file: " + target_file
                    )
                except Exception:
                    pass
        if isinstance(commit_ex, CommitFailed):
            raise
        errors += 1

    return errors
