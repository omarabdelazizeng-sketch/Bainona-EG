# -*- coding: utf-8 -*-
"""One entry per grid that calls enable_range_tick; read by all_grids.py.

file/cls/xaml/grid: the real tool. call: which enable_range_tick call in that file.
ticks: (index in grid.Columns, field) of each tick column. can: (field, tickable, not).
text: a column to highlight rows by. counts: controls showing the number of ticks.
extra: more cases for this grid alone. fields / state: what the tool's own setter reads. table: rows are DataRowViews.
"""
from System.Collections.ObjectModel import ObservableCollection as _OC



_rows_of = lambda b: b.rows            # noqa: E731  (state values must be lambdas)
_coll = lambda b: b.collection         # noqa: E731
_none = lambda b: None                 # noqa: E731


def _stub(result=None):
    return lambda b: (lambda *a, **k: result)


def _named(name):
    return lambda i: u'{0} {1:02d}'.format(name, i)


class _Bag(object):
    def __init__(self, **kw):
        self.__dict__.update(kw)


def _bsi(step):
    return dict(_projects=lambda b: b.rows, _all_params=lambda b: b.rows, _all_cats=lambda b: b.rows,
                _project_collection=_coll, _param_collection=_coll, _cat_collection=_coll,
                _current_step=step, MAX_STEP=4, _sp_path='x', _mapping_groups=lambda b: [], _active_group=None)


def _dict_rows(b):
    """Data Link and Smart Filter find a grid row by its key."""
    w = b.window
    w._ticked, w._ready, w.closed, w._editor = set(), False, False, None
    w._anchor = None        # read by versions before tick_column
    w._display = dict((row['Key'], row) for row in b.rows)
    w._row_by_id = dict((row['Key'], {}) for row in b.rows)
    label = w.UI_status
    w._update_controls = lambda: setattr(label, 'Text', u'{0} ticked'.format(len(w._ticked)))
    w._update_controls()


def _dynamic_tick_column(b):
    """Data Link builds its columns in code."""
    w = b.window
    w._spatial_mode = w._schedule_mode = False
    w._columns, w._labels = [], {}
    from System.Windows.Controls import CheckBox, DataGridLength, DataGridTemplateColumn, DataGridTextColumn
    from System.Windows.Data import Binding
    from System.Windows.Markup import XamlReader
    source = open(b.path, 'rb').read().decode('utf-8-sig')
    text = re.search(r"tick\.CellTemplate = XamlReader\.Parse\('''(.*?)'''\)", source, re.S).group(1)
    tick = DataGridTemplateColumn()
    tick.Width, tick.IsReadOnly = DataGridLength(34), True
    tick.CellTemplate = XamlReader.Parse(text)
    b.grid.Columns.Clear()
    b.grid.Columns.Add(tick)
    name = DataGridTextColumn()
    name.Header, name.Binding = 'Element ID', Binding('C0')
    b.grid.Columns.Add(name)
    _dict_rows(b)


def _merge_purge(b):
    """This grid replaces its ItemsSource on every tick, so its own refresh builds the rows."""
    w = b.window
    w._rows = [dict(id=i, name='Style {0:02d}'.format(i), kind=b.module.KINDS[0], usage_count=0,
                    is_builtin=i == 3, signature='s%d' % i) for i in range(COUNT)]
    w._index = dict((r['id'], r) for r in w._rows)
    w._plan, w._purge, w._groups, w._armed, w._busy = [], set(), {}, None, False
    b.module.purge_candidates = lambda rows: [r for r in rows if r['id'] != 3]
    b.module.valid_targets = lambda *a: []
    w._refresh()
    b.rows = list(w.UI_styles.ItemsSource)


def _cleanup(b):
    w = b.window
    w._busy, w._selected = False, set()
    w._index = dict((r.Id, {'protected': not r.CanTick}) for r in b.rows)
    label = w.UI_summary
    w._counts = lambda: setattr(label, 'Text', '{0} items will be deleted'.format(len(w._selected)))
    w._counts()


def _studio(name):
    def prepare(b):
        w = b.window
        w._built_grids, w._ticked_ids, w._rows = [name], set(), b.rows
        for i, r in enumerate(b.rows):
            r.Id = i
        w._update_status = lambda: None
        w._last_tick = {}   # read by versions before tick_column
        w._column_fields, w._edit_keys = {}, {}
    return prepare


def _studio_built(name):
    """Placeholders and the revision matrix add their tick column in code; use that code."""
    def prepare(b):
        _studio(name)(b)
        w = b.window
        from System.Windows import DataTemplate, FrameworkElementFactory
        from System.Windows.Controls import CheckBox, DataGridLength, DataGridTemplateColumn, DataGridTextColumn
        from System.Windows.Controls.Primitives import ButtonBase, ToggleButton
        from System.Windows import RoutedEventHandler
        from System.Windows.Data import Binding
        root = FrameworkElementFactory(CheckBox)
        root.SetBinding(ToggleButton.IsCheckedProperty, Binding('IsSelected'))
        template = DataTemplate()
        template.VisualTree = root
        col = DataGridTemplateColumn()
        col.Width, col.CellTemplate = DataGridLength(42), template
        b.grid.Columns.Insert(0, col)
        b.grid.AddHandler(ButtonBase.ClickEvent, RoutedEventHandler(w.UIe_row_check_clicked))
        for index in (1, 2):
            if b.grid.Columns.Count <= index:
                name_col = DataGridTextColumn()
                name_col.Header, name_col.Binding = 'Name', Binding('Name')
                b.grid.Columns.Add(name_col)
    return prepare


def _export(b):
    w = b.window
    w._export_file_ticks, w._export_unchecked, w._export_file_selection = {}, set(), False
    w._export_editing, w._export_last_tick = False, None
    w._update_export_footer = lambda root=None: setattr(
        w.UI_export_footer, 'Text', '{0} ready'.format(sum(1 for r in b.rows if r.IsSelected)))
    w._capture_export_state = lambda: None
    w._update_export_footer()


def _collapsed_group(b):
    """A tick must not open the groups the user has collapsed."""
    from System.Windows.Controls import Expander
    from System.Windows.Data import ListCollectionView, PropertyGroupDescription
    for i, row in enumerate(b.rows):
        row.CategoryPair = 'first' if i < 5 else 'second'
    b.window._view = view = ListCollectionView(b.collection)
    view.GroupDescriptions.Add(PropertyGroupDescription('CategoryPair'))
    b.grid.ItemsSource = view
    settle(b.window)
    groups = list(walk(b.grid, Expander))
    groups[-1].IsExpanded = False
    settle(b.window)
    boxes = [c for r in walk(groups[0], DataGridRow) for c in walk(r, CheckBox)]
    click(b.window, boxes[1])
    click(b.window, boxes[3], shift=True)
    check('ticks in a grouped list', (b.ticked('IsSelected'), [bool(c.IsChecked) for c in boxes]),
          ([1, 2, 3], [False, True, True, True, False]))
    check('collapsed groups stay collapsed', [g.IsExpanded for g in walk(b.grid, Expander)], [True, False])


def _export_unsuitable(b):
    """A file that cannot be exported is ticked only by a click on its own box."""
    b.rows[3].data['unsuitable'] = True
    click(b.window, b.box(1, 0))
    click(b.window, b.box(5, 0), shift=True)
    check('a range skips an unsuitable file', b.ticked('IsSelected'), [1, 2, 4, 5])
    click(b.window, b.box(3, 0))
    check('its own box still ticks it', b.ticked('IsSelected'), [1, 2, 3, 4, 5])
    click(b.window, b.cell(2, 1))
    click(b.window, b.cell(6, 1), shift=True)
    space(b.window)
    check('Space on a highlight leaves it alone', b.ticked('IsSelected'), [1, 2, 3, 4, 5, 6])
    space(b.window)
    check('Space unticks the others only', b.ticked('IsSelected'), [1, 3])
    b.rows[4].data['unsuitable'] = True
    click(b.window, b.cell(3, 1))
    click(b.window, b.cell(4, 1), shift=True)
    b.box(3, 0).Focus()
    check('both unsuitable files are highlighted', b.highlighted(), [3, 4])
    space(b.window)
    check('Space on unsuitable files only changes nothing', b.ticked('IsSelected'), [1, 3])


def _next(b):
    from System.Windows import RoutedEventHandler
    from System.Windows.Controls import CheckBox
    from System.Windows.Controls.Primitives import ToggleButton
    w = b.window
    w._rows = w._visible = b.rows
    w._header_tick, w._param_slots = CheckBox(), {}
    b.grid.Columns[0].Header = w._header_tick
    w._staged, w._problems, w._failed, w._sent, w._editing, w._refresh_due = {}, {}, {}, set(), None, False
    w._filters_active = lambda: False
    w._loaded_once = True
    w._update_buttons = lambda: None
    b.grid.AddHandler(ToggleButton.ClickEvent, RoutedEventHandler(w.UIe_row_tick))
    w._update_status()


def _rename(b):
    b.window._collection = b.rows
    b.window._refresh_apply()


def _rooms(b):
    w = b.window
    w._rooms, w._hosts, w._host_choices, w._levels, w._plans = b.rows, [], {}, [], []
    w._update_hosts = lambda: None
    w._update = lambda: setattr(w.UI_summary, 'Text', '{0} rooms'.format(sum(1 for r in b.rows if r.IsSelected)))
    w._update()


def _tabs(b):
    w = b.window
    w._tabs_ready, w._filter_timer = True, _Bag(Stop=lambda: None, Start=lambda: None)
    w._dt_templates = w._dt_ranges = w._dt_targets = b.table
    w._validate_templates = w._validate_ranges = w._update_status = lambda *a: None


def _renumber(b):
    b.window._table = b.table
    b.window._recount_ticks_and_status()


def _disciplines(b):
    w = b.window
    w._get_selected_levels = lambda: []
    w._get_enabled_disciplines = lambda: [r for r in b.rows if r['Enabled']]
    w._plan_types = {}
    w._update_status()


def _layers(b):
    w = b.window
    for i, r in enumerate(b.rows):
        r.row = _Bag(subcategory_id=i, dwg_type_id=1, dwg_name='A.dwg', layer_name='L{0:02d}'.format(i), visible=True)
    w.UI_dwg_list.Items.Clear()
    w._update_status_bar()


def _health_fix(b):
    w = b.window
    w._checkable = True
    w.plan = _Bag(count=len, items=[], deletes=True, id='x', approvable=False)
    for r in b.rows:
        r.item = _Bag(Checked=False)
    b.module._Row = Row
    w._update()


_ALL = dict(_all_items=_rows_of, _collection=_coll)
_XML = 'Sheets.panel/Sheet Studio Next.pushbutton'

SPECS = [
    dict(file='*/*/Builder Work Manager.pushbutton/co_window.py', cls='OA_ClashResultsWindow', xaml='ClashResultsUI.xaml',
         grid='UI_results_grid', ticks=[(0, 'IsSelected')], counts=['UI_count_label'],
         state=dict(_ALL, _view=None), prepare=lambda b: b.window._refresh_count(), extra=_collapsed_group),
    dict(file='*/*/Relinquish All Mine.pushbutton/ram_window.py', cls='RelinquishAllMineWindow',
         xaml='RelinquishAllMineUI.xaml', grid='UI_files_grid', ticks=[(0, 'IsSelected')], can=('CanTick', True, False),
         counts=['UI_count_label', 'UI_btn_run'], fields=dict(IsReady=True, IsOpenHere=False),
         state=dict(_rows=_rows_of, _collection=_coll), prepare=lambda b: b.window._update_counts()),
    dict(file='*/*/Workset Rules.pushbutton/wr_window.py', cls='OA_WorksetRulesWindow', xaml='WorksetRulesUI.xaml',
         grid='UI_rules_grid', ticks=[(0, 'IsEnabled')], text=1,
         state=dict(_current_plan=lambda b: [], _preview_items=lambda b: _OC[object]())),
    dict(file='*/*/Panel Filling.pushbutton/pf_window.py', cls='PanelFillingWindow', xaml='PanelFillingUI.xaml',
         grid='UI_circuit_grid', ticks=[(0, 'IsSelected')], can=('CanSelect', True, False),
         counts=['UI_status', 'UI_btn_write'],
         state=dict(_ALL, _panel_key='P1', _warnings=lambda b: [], _missing=lambda b: []),
         prepare=lambda b: b.window._update_status()),
    dict(file='*/*/Panel Load Bridge.pushbutton/plb_window.py', cls='OA_PanelBridgeWindow', xaml='PanelBridgeUI.xaml',
         grid='UI_grid', ticks=[(0, 'IsSelected')], can=('IsTickable', True, False), counts=['UI_status'],
         fields=dict(Severity='', IsHost=True, route='', Kind='DB', Source=''),
         state=dict(_ALL, _smdb=lambda b: _Bag(SlotCount=None), _kind_chips=lambda b: {},
                    _visible_rows=lambda b: (lambda: b.rows)),
         prepare=lambda b: b.window._refresh_status_label()),
    dict(file='*/Family Purge.pushbutton/fp_window.py', cls='FamilyPurgeWindow', xaml='FamilyPurgeUI.xaml',
         grid='UI_sources_grid', ticks=[(0, 'IsSelected')], can=('CanScan', True, False),
         state=dict(_sources=_rows_of, _update_files_status=_stub())),
    dict(file='*/Family Purge.pushbutton/fp_window.py', cls='FamilyPurgeWindow', xaml='FamilyPurgeUI.xaml', call=1,
         grid='UI_rows_grid', ticks=[(0, 'IsSelected')], can=('CanTick', True, False),
         state=dict(_rows=_rows_of, _shown=_rows_of, _update_footer=_stub(), _update_detail=_stub(),
                    UIe_rows_selection=_stub())),
    dict(file='*/Family Reloader.pushbutton/fl_window.py', cls='OA_FamilyLibraryWindow', xaml='FamilyLibraryUI.xaml',
         grid='UI_grid_library', ticks=[(0, 'IsSelected')], counts=['UI_lbl_library_count'],
         state=dict(_library_rows=_coll), prepare=lambda b: b.window._update_library_count()),
    dict(file='*/Family Reloader.pushbutton/fl_window.py', cls='OA_FamilyLibraryWindow', xaml='FamilyLibraryUI.xaml',
         grid='UI_grid_health', call=1, ticks=[(0, 'IsSelected')], counts=['UI_lbl_health_count'],
         state=dict(_health_rows=_coll, _health_families=_rows_of), prepare=lambda b: b.window._update_health_count()),
    dict(file='*/Family Reloader.pushbutton/fl_window.py', cls='OA_FamilyLibraryWindow', xaml='FamilyLibraryUI.xaml',
         grid='UI_grid_thumb', call=2, ticks=[(0, 'IsSelected')], counts=['UI_lbl_thumb_count'],
         state=dict(_thumbnail_rows=_coll), prepare=lambda b: b.window._update_thumbnail_count()),
    dict(file='*/*/Link Manager.pushbutton/lm_window.py', cls='OA_LinkManagerWindow', xaml='LinkManagerUI.xaml',
         grid='UI_links_grid', ticks=[(0, 'IsSelected')], counts=['UI_status_label'],
         state=dict(_all_links=_rows_of, _collection=_coll), prepare=lambda b: b.window._refresh_status_label()),
    dict(file='*/*/Place Link All Coords.pushbutton/plac_window.py', cls='OA_PlaceLinkAllCoordsWindow',
         xaml='PlaceLinkAllCoordsUI.xaml', grid='UI_sites_grid', ticks=[(0, 'IsSelected')]),
    dict(file='*/*/Sync Link Coords.pushbutton/slc_window.py', cls='OA_SyncLinkCoordsWindow',
         xaml='SyncLinkCoordsUI.xaml', grid='UI_instances_grid', ticks=[(0, 'IsSelected')], text=4),
    dict(file='*/DWG Layers.pushbutton/dwgl_window.py', cls='OA_ViewPickerWindow', xaml='ViewPickerUI.xaml',
         grid='UI_views_grid', ticks=[(0, 'IsSelected')], can=('CanSelect', True, False), counts=['UI_views_status'],
         fields=dict(view_type='Plan', name=_named('View')),
         state=dict(_all_views=_rows_of, _views_collection=_coll),
         prepare=lambda b: _view_picker(b)),
    dict(file='*/DWG Layers.pushbutton/dwgl_window.py', cls='OA_DwgLayersWindow', xaml='DwgLayersUI.xaml', call=1,
         grid='UI_layers_grid', ticks=[(0, 'IsSelected')], counts=['UI_status_label'], text=2,
         fields=dict(Visible=True),
         state=dict(_all_layer_items=_rows_of, _layer_collection=_coll, _scope_dwg_ids=None,
                    result_target_view_ids=lambda b: []), prepare=_layers),
    dict(file='*/*/Renumber.pushbutton/rn_window.py', cls='OA_RenumberWindow', xaml='RenumberUI.xaml',
         grid='UI_preview_grid', ticks=[(0, 'is_ticked')], table=True, counts=['UI_status'], prepare=_renumber),
    dict(file='*/*/Batch SP Import.pushbutton/bsi_window.py', cls='OA_BatchSPImportWindow', xaml='BatchSPImportUI.xaml',
         grid='UI_projects_grid', ticks=[(0, 'IsSelected')], counts=['UI_lbl_projects', 'UI_status_label'],
         fields=dict(IsReady=True), state=_bsi(1),
         prepare=lambda b: (b.window._update_projects_label(), b.window._refresh_status())),
    dict(file='*/*/Batch SP Import.pushbutton/bsi_window.py', cls='OA_BatchSPImportWindow', xaml='BatchSPImportUI.xaml',
         grid='UI_params_grid', call=1, ticks=[(0, 'IsSelected'), (6, 'VaryByGroup')],
         counts=['UI_lbl_params', 'UI_status_label'], fields=dict(DisplayName=_named('P')), state=_bsi(2),
         prepare=lambda b: (b.window._update_params_label(), b.window._refresh_status())),
    dict(file='*/*/Batch SP Import.pushbutton/bsi_window.py', cls='OA_BatchSPImportWindow', xaml='BatchSPImportUI.xaml',
         grid='UI_cats_grid', call=2, ticks=[(0, 'IsSelected')], counts=['UI_lbl_cats'], state=_bsi(3),
         prepare=lambda b: (b.window._update_cats_label(), b.window._refresh_status())),
    dict(file='*/*/Batch SP Import.pushbutton/spf_window.py', cls='OA_SPFileEditorWindow', xaml='SPFileEditorUI.xaml',
         grid='UI_params_grid', ticks=[(0, 'IsSelected'), (5, 'Visible'), (6, 'UserModifiable')], text=1,
         counts=['UI_lbl_status_counts'],
         fields=dict(IsModified=False, GroupId=1, AvailableGroupNames=lambda i: [], Description=''),
         state=dict(_all_params=_rows_of, _param_collection=_coll, _search_text='', _model=lambda b: {},
                    _selected_group_id=None, _validate_and_refresh=_stub()),
         prepare=lambda b: b.window._refresh_counts_label()),
    dict(file='*/*/Data Link.pushbutton/dl_window.py', cls='DataLinkWindow', xaml='DataLinkUI.xaml',
         grid='UI_elements_grid', ticks=[(0, 'Ticked')], table=True, can=('CanTick', True, False), counts=['UI_status'],
         fields=dict(Key=_named('uid'), C0=_named('E')), prepare=_dynamic_tick_column),
    dict(file='*/*/Project Parameters.pushbutton/pp_window.py', cls='ProjectParamsWindow', xaml='ProjectParamsUI.xaml',
         grid='UI_grid', ticks=[(0, 'Checked')], state=dict(_ready=False, _targets=lambda b: [])),
    dict(file='*/*/Project Parameters.pushbutton/pp_window.py', cls='ProjectParamsWindow', xaml='ProjectParamsUI.xaml',
         grid='UI_definitions', call=1, ticks=[(0, 'Checked')], can=('CanEdit', True, False), state=dict(_ready=False)),
    dict(file='*/Model Health.pushbutton/mh_fix.py', cls='FixConfirmWindow', xaml='FixConfirmUI.xaml',
         grid='UI_items', ticks=[(0, 'Checked')], counts=['UI_count', 'UI_btn_apply'], state=dict(_rows=_rows_of),
         prepare=_health_fix),
    dict(file='*/*/Smart Filter.pushbutton/sf_window.py', cls='HideInViewsWindow', xaml='HideInViewsUI.xaml',
         grid='UI_views_grid', ticks=[(0, 'IsSelected')], counts=['UI_views_count'],
         state=dict(_all_views=_rows_of, _collection=_coll), prepare=lambda b: _hide_in_views(b)),
    dict(file='*/*/Smart Filter.pushbutton/sf_window.py', cls='SmartFilterWindow', xaml='SmartFilterUI.xaml',
         grid='UI_containers_grid', call=1, ticks=[(0, 'IsTicked')], counts=['UI_containers_footer'],
         state=dict(_containers_all=_rows_of, _containers_visible=_rows_of, _containers_collection=_coll),
         prepare=lambda b: b.window._update_containers_footer()),
    dict(file='*/*/Smart Filter.pushbutton/sf_window.py', cls='SmartFilterWindow', xaml='SmartFilterUI.xaml',
         grid='UI_contains_elements_grid', call=2, ticks=[(0, 'Ticked')],
         state=dict(_contains_elements_all=_rows_of, _contains_elements_visible=_rows_of,
                    _contains_elements_collection=_coll, UI_contains_header_tick=lambda b: _Bag(IsChecked=False))),
    dict(file='*/*/Smart Filter.pushbutton/sf_window.py', cls='SmartFilterWindow', xaml='SmartFilterUI.xaml',
         grid='UI_elements_grid', call=3, ticks=[(0, 'Ticked')], table=True, can=('CanTick', True, False),
         counts=['UI_status'], fields=dict(Key=_named('uid')), prepare=_dict_rows),
    dict(file='*/*/*/Align Grids.pushbutton/ag_window.py', cls='OA_AlignGridsWindow', xaml='AlignGridsUI.xaml',
         grid='UI_views_grid', ticks=[(0, 'IsSelected')], counts=['UI_status_label'],
         state=dict(_all_views=_rows_of, _collection=_coll, _current_filter=_stub()),
         prepare=lambda b: b.window._refresh_status_label()),
    dict(file='*/*/*/Align Viewports.pushbutton/av_window.py', cls='OA_AlignViewportsWindow', xaml='AlignViewportsUI.xaml',
         grid='UI_grid', ticks=[(0, 'IsSelected')], can=('IsEligible', True, False), counts=['UI_lbl_status'],
         state=dict(_all_rows=_rows_of, _collection=_coll,
                    _get_current_ref_vp=lambda b: (lambda: {'view_type': 'FloorPlan'})),
         prepare=lambda b: _viewports(b)),
    dict(file='*/*/Sheet Studio.pushbutton/ss_dialogs.py', cls='OA_IdsFailuresWindow', xaml='IdsFailuresUI.xaml',
         grid='UI_failures_grid', ticks=[(0, 'IsSelected')], can=('IsFound', True, False),
         counts=['UI_selection_count'], state=dict(_all_items=_rows_of), prepare=lambda b: b.window._update_counts()),
    dict(file='*/*/Sheet Studio.pushbutton/ss_folders.py', cls='OA_FolderTreeWindow', xaml='FolderTreeUI.xaml',
         grid='UI_folder_files_grid', ticks=[(0, 'IsSelected')], state=dict(_drag_start=None)),
    dict(file='*/*/Sheet Studio.pushbutton/ss_window.py', cls='OA_SheetStudioWindow', xaml='SheetStudioUI.xaml',
         grid='UI_sheets_grid', ticks=[(0, 'IsSelected')], text=3, prepare=_studio('UI_sheets_grid')),
    dict(file='*/*/Sheet Studio.pushbutton/ss_window.py', cls='OA_SheetStudioWindow', xaml='SheetStudioUI.xaml',
         grid='UI_placeholders_grid', call=1, ticks=[(0, 'IsSelected')], fields=dict(Name=_named('Name')),
         prepare=_studio_built('UI_placeholders_grid')),
    dict(file='*/*/Sheet Studio.pushbutton/ss_window.py', cls='OA_SheetStudioWindow', xaml='SheetStudioUI.xaml',
         grid='UI_rev_matrix_grid', call=2, ticks=[(0, 'IsSelected')], text=3,
         prepare=_studio_built('UI_rev_matrix_grid')),
    dict(file='*/*/Sheet Studio.pushbutton/ss_export.py', cls='OA_SheetStudioWindow', module='ss_window',
         xaml='SheetStudioUI.xaml', grid='UI_export_grid', ticks=[(0, 'IsSelected')], text=1, env='ss_export',
         counts=['UI_export_footer'], fields=dict(Key=_named('key'), data=lambda i: {'format': 'pdf', 'row_keys': []}),
         prepare=_export, extra=_export_unsuitable),
    dict(file=_XML + '/ssn_window.py', cls='SheetStudioWindow', xaml='SheetStudioNextUI.xaml', grid='UI_sheets_grid',
         ticks=[(0, 'IsSelected')], counts=['UI_status'], fields=dict(Id=lambda i: i), prepare=_next),
    dict(file=_XML + '/ssn_actions.py', cls='RenameDialog', xaml='RenameNextUI.xaml', grid='UI_preview',
         ticks=[(0, 'IsTicked')], counts=['UI_btn_apply'], fields=dict(Status='ok'), prepare=_rename),
    dict(file=_XML + '/ssn_preview.py', cls='PreviewChangesDialog', xaml='PreviewChangesUI.xaml', grid='UI_preview_grid',
         ticks=[(0, 'IsSelected')], can=('CanSelect', True, False), counts=['UI_btn_apply'],
         state=dict(_rows=_rows_of), prepare=lambda b: b.window._update()),
    dict(file='*/*/Standards Manager.pushbutton/lw_window.py', cls='OA_LineWeightsWindow', xaml='LineWeightsUI.xaml',
         grid='UI_grid', ticks=[(0, 'IsSelected')], state=dict(targets=_rows_of, _collection=_coll)),
    dict(file='*/*/Merge & Purge Styles.pushbutton/mp_window.py', cls='MergePurgeWindow', xaml='MergePurgeUI.xaml',
         grid='UI_styles', ticks=[(5, 'Purge')], can=('CanPurge', True, False), text=0, own_rows=True,
         prepare=_merge_purge),
    dict(file='*/*/Model Cleanup.pushbutton/mc_window.py', cls='ModelCleanupWindow', xaml='ModelCleanupUI.xaml',
         grid='UI_items', ticks=[(0, 'Ticked')], can=('CanTick', True, False), counts=['UI_summary'],
         fields=dict(Id=lambda i: i), prepare=_cleanup),
    dict(file='*/*/Room Views.pushbutton/rv_window.py', cls='OA_RoomViewsWindow', xaml='RoomViewsUI.xaml',
         grid='UI_rooms', ticks=[(0, 'IsSelected')], can=('CanSelect', True, False), counts=['UI_summary'],
         state=dict(_anchor=None), prepare=_rooms),
    dict(file='*/*/View Manager.pushbutton/vm_tabs_window.py', cls='OA_ViewManagerWindow', module='vm_window',
         env='vm_tabs_window', xaml='ViewManagerUI.xaml', grid='UI_templates_grid', ticks=[(0, 'Checked')], table=True,
         prepare=_tabs),
    dict(file='*/*/View Manager.pushbutton/vm_tabs_window.py', cls='OA_ViewManagerWindow', module='vm_window',
         env='vm_tabs_window', xaml='ViewManagerUI.xaml', grid='UI_ranges_grid', call=1, ticks=[(0, 'Checked')],
         table=True, can=('Controlled', '', 'by a template'), prepare=_tabs),
    dict(file='*/*/View Manager.pushbutton/vm_tabs_window.py', cls='OA_ViewManagerWindow', module='vm_window',
         env='vm_tabs_window', xaml='ViewManagerUI.xaml', grid='UI_transfer_targets', call=2, ticks=[(0, 'Checked')],
         table=True, can=('Compatible', True, False), prepare=_tabs),
    dict(file='*/*/Views From Levels.pushbutton/vfl_window.py', cls='OA_ViewsFromLevelsWindow',
         xaml='ViewsFromLevelsUI.xaml', grid='UI_disciplines_grid', table=True,
         ticks=[(0, 'Enabled'), (4, 'FloorPlan'), (5, 'CeilingPlan')], counts=['UI_status_label'],
         prepare=_disciplines),
    dict(file='lib/bec_sheet_ui.py', cls='OA_SheetToolWindow', xaml='bec_sheet_ui.xaml', grid='UI_sheets_grid',
         ticks=[(0, 'IsSelected')], counts=['UI_status_label'], state=dict(_all_sheets=_rows_of, _collection=_coll),
         prepare=lambda b: b.window._refresh_status_label()),
]


def _view_picker(b):
    for r in b.rows:
        type(r).is_selected = property(lambda s: s.IsSelected)
    b.window._rebuild_collection()


def _hide_in_views(b):
    b.window._rebuild_collection()


def _viewports(b):
    b.window.UI_chk_only_eligible.IsChecked = False
    b.module.is_view_type_eligible = lambda kind: True
    b.window._update_status_bar()
