# -*- coding: ascii -*-
# View Manager -- DataTable builders for Views and Templates grids
# Author: Omar Abdelaziz

import clr
clr.AddReference('System.Data')

from pyrevit import script as pyscript
from System.Data import DataTable, DataColumn

from vm_readers import (
    read_view_type_label,
    read_detail_level,
    read_discipline,
    read_scale,
    read_view_template_name,
    read_visual_style,
    read_workset_name,
    read_title_on_sheet,
    read_associated_level,
    read_annotation_crop,
    read_crop_view,
    read_crop_visible,
    read_section_box,
    read_scope_box_name,
    read_far_clipping,
    read_author,
    read_edited_by,
)

output = pyscript.get_output()


def build_views_datatable(views):
    """
    Constructs the DataTable that backs the Views DataGrid.
    One row per View element. Returns the populated DataTable.

    Column name --> XAML Binding path (must match exactly):
      ViewName, ViewTypeName         -- frozen read-only
      DetailLevelStr, DisciplineStr  -- combo (static list)
      ScaleStr                       -- combo (dynamic)
      ViewTemplateName               -- combo (dynamic)
      VisualStyleStr                 -- combo (static list)
      WorksetName                    -- combo (dynamic)
      TitleOnSheet                   -- text editable
      AssociatedLevel                -- read-only
      AnnotationCrop                 -- combo Yes/No
      CropView                       -- combo Yes/No
      CropVisible                    -- combo Yes/No
      SectionBox                     -- combo Yes/No
      ScopeBoxName                   -- combo (dynamic)
    """
    dt = DataTable('Views')

    # Identity / read-only display columns
    dt.Columns.Add(DataColumn('ElementId',        int))   # hidden key
    dt.Columns.Add(DataColumn('ViewName',         str))
    dt.Columns.Add(DataColumn('ViewTypeName',     str))

    # Editable combo / text columns
    dt.Columns.Add(DataColumn('DetailLevelStr',   str))
    dt.Columns.Add(DataColumn('DisciplineStr',    str))
    dt.Columns.Add(DataColumn('ScaleStr',         str))
    dt.Columns.Add(DataColumn('ViewTemplateName', str))
    dt.Columns.Add(DataColumn('VisualStyleStr',   str))
    dt.Columns.Add(DataColumn('WorksetName',      str))
    dt.Columns.Add(DataColumn('TitleOnSheet',     str))

    # Project-info read-only
    dt.Columns.Add(DataColumn('AssociatedLevel',  str))

    # Yes/No combo columns (NOT bool -- DataGridComboBoxColumn needs string)
    dt.Columns.Add(DataColumn('AnnotationCrop',   str))
    dt.Columns.Add(DataColumn('CropView',         str))
    dt.Columns.Add(DataColumn('CropVisible',      str))
    dt.Columns.Add(DataColumn('SectionBox',       str))

    # Scope box dynamic combo
    dt.Columns.Add(DataColumn('ScopeBoxName',     str))

    # Far Clipping Yes/No combo
    dt.Columns.Add(DataColumn('FarClipping',      str))

    # Read-only info columns
    dt.Columns.Add(DataColumn('Author',           str))
    dt.Columns.Add(DataColumn('EditedBy',         str))

    # Dirty tracking (True = row has uncommitted changes)
    dt.Columns.Add(DataColumn('_IsDirty',         bool))

    for view in views:
        try:
            row = dt.NewRow()
            row['ElementId']         = view.Id.IntegerValue
            row['ViewName']          = view.Name
            row['ViewTypeName']      = read_view_type_label(view)
            row['DetailLevelStr']    = read_detail_level(view)
            row['DisciplineStr']     = read_discipline(view)
            row['ScaleStr']          = read_scale(view)
            row['ViewTemplateName']  = read_view_template_name(view)
            row['VisualStyleStr']    = read_visual_style(view)
            row['WorksetName']       = read_workset_name(view)
            row['TitleOnSheet']      = read_title_on_sheet(view)
            row['AssociatedLevel']   = read_associated_level(view)
            row['AnnotationCrop']    = read_annotation_crop(view)
            row['CropView']          = read_crop_view(view)
            row['CropVisible']       = read_crop_visible(view)
            row['SectionBox']        = read_section_box(view)
            row['ScopeBoxName']      = read_scope_box_name(view)
            row['FarClipping']       = read_far_clipping(view)
            row['Author']            = read_author(view)
            row['EditedBy']          = read_edited_by(view)
            row['_IsDirty']          = False
            dt.Rows.Add(row)
        except Exception as ex:
            view_name = getattr(view, 'Name', '?')
            output.print_md('**[WARN] Skipped view "{0}": {1}**'.format(view_name, str(ex)))

    return dt


def build_templates_datatable(doc, template_dict, all_views):
    """
    Constructs the DataTable that backs the View Templates DataGrid.
    Calculates how many views currently use each template.
    """
    dt = DataTable('Templates')
    dt.Columns.Add(DataColumn('TemplateId',   int))
    dt.Columns.Add(DataColumn('TemplateName', str))
    dt.Columns.Add(DataColumn('Discipline',   str))
    dt.Columns.Add(DataColumn('UsedByCount',  int))

    for name in sorted(template_dict.keys()):
        try:
            eid  = template_dict[name]
            tmpl = doc.GetElement(eid)
            if tmpl is None:
                continue
            disc_str = read_discipline(tmpl)
            used     = sum(1 for v in all_views if v.ViewTemplateId == eid)
            row = dt.NewRow()
            row['TemplateId']   = eid.IntegerValue
            row['TemplateName'] = name
            row['Discipline']   = disc_str
            row['UsedByCount']  = used
            dt.Rows.Add(row)
        except Exception as ex:
            output.print_md('**[WARN] Skipped template "{0}": {1}**'.format(name, str(ex)))

    return dt
