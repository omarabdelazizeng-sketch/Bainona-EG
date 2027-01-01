#!/usr/bin/env python3
"""Run Bainona-EG's repository-health checks without Revit or extra packages."""

from __future__ import print_function

import os
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor


ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
CHECKS = (
    ('test_panel_bridge_circuit_order.py', os.path.join('dev-scripts', 'test_panel_bridge_circuit_order.py')),
    ('test_panel_bridge_direct_loads.py', os.path.join('dev-scripts', 'test_panel_bridge_direct_loads.py')),
    ('test_panel_bridge_slot_fit.py', os.path.join('dev-scripts', 'test_panel_bridge_slot_fit.py')),
    ('test_panel_bridge_update.py', os.path.join('dev-scripts', 'test_panel_bridge_update.py')),
    ('test_panel_filling_logic.py', os.path.join('dev-scripts', 'test_panel_filling_logic.py')),
    ('test_plb_xaml_names.py', os.path.join('dev-scripts', 'test_plb_xaml_names.py')),
    ('test_panel_roles.py', os.path.join('dev-scripts', 'test_panel_roles.py')),
    ('test_grid_ticks.py', os.path.join('dev-scripts', 'test_grid_ticks.py')),
    ('test_errors_import_hint.py', os.path.join('dev-scripts', 'test_errors_import_hint.py')),
    ('test_revit_bench.py', os.path.join('dev-scripts', 'test_revit_bench.py')),
    ('test_view_manager_tabs.py', os.path.join('dev-scripts', 'test_view_manager_tabs.py')),
    ('validate.py', os.path.join('dev-scripts', 'validate.py')),
    ('test_rb_geometry.py', os.path.join('dev-scripts', 'test_rb_geometry.py')),
    ('test_ramp_standards.py', os.path.join('dev-scripts', 'test_ramp_standards.py')),
    ('test_link_coords.py', os.path.join('dev-scripts', 'test_link_coords.py')),
    ('test_panel_prefs.py', os.path.join('dev-scripts', 'test_panel_prefs.py')),
    ('test_merge_purge.py', os.path.join('dev-scripts', 'test_merge_purge.py')),
    ('test_model_cleanup.py', os.path.join('dev-scripts', 'test_model_cleanup.py')),
    ('test_project_params.py', os.path.join('dev-scripts', 'test_project_params.py')),
    ('test_element_ids.py', os.path.join('dev-scripts', 'test_element_ids.py')),
    ('test_sheet_studio_logic.py', os.path.join('dev-scripts', 'test_sheet_studio_logic.py')),
    ('test_sheet_studio_sync.py', os.path.join('dev-scripts', 'test_sheet_studio_sync.py')),
    ('test_sheet_studio_next.py', os.path.join('dev-scripts', 'test_sheet_studio_next.py')),
    ('test_sheet_actions_logic.py', os.path.join('dev-scripts', 'test_sheet_actions_logic.py')),
    ('test_ssn_actions.py', os.path.join('dev-scripts', 'test_ssn_actions.py')),
    ('test_ssn_new_sheets.py', os.path.join('dev-scripts', 'test_ssn_new_sheets.py')),
    ('test_ssn_link.py', os.path.join('dev-scripts', 'test_ssn_link.py')),
    ('test_ssn_excel.py', os.path.join('dev-scripts', 'test_ssn_excel.py')),
    ('test_ssn_template_plan.py', os.path.join('dev-scripts', 'test_ssn_template_plan.py')),
    ('test_ssn_template_xlsx.py', os.path.join('dev-scripts', 'test_ssn_template_xlsx.py')),
    ('test_ssn_export.py', os.path.join('dev-scripts', 'test_ssn_export.py')),
    ('test_ssn_finish.py', os.path.join('dev-scripts', 'test_ssn_finish.py')),
    ('test_data_link_logic.py', os.path.join('dev-scripts', 'test_data_link_logic.py')),
    ('test_renumber_logic.py', os.path.join('dev-scripts', 'test_renumber_logic.py')),
    ('test_data_link_profiles.py', os.path.join('dev-scripts', 'test_data_link_profiles.py')),
    ('test_param_extractor_logic.py', os.path.join('dev-scripts', 'test_param_extractor_logic.py')),
    ('test_param_extractor_state.py', os.path.join('dev-scripts', 'test_param_extractor_state.py')),
    ('test_revit_runtime_pitfalls.py', os.path.join('dev-scripts', 'test_revit_runtime_pitfalls.py')),
    ('test_data_link_collect.py', os.path.join('dev-scripts', 'test_data_link_collect.py')),
    ('test_data_link_values.py', os.path.join('dev-scripts', 'test_data_link_values.py')),
    ('test_data_link_write.py', os.path.join('dev-scripts', 'test_data_link_write.py')),
    ('test_data_link_types.py', os.path.join('dev-scripts', 'test_data_link_types.py')),
    ('test_data_link_performance.py', os.path.join('dev-scripts', 'test_data_link_performance.py')),
    ('test_data_link_review.py', os.path.join('dev-scripts', 'test_data_link_review.py')),
    ('test_data_link_rooms.py', os.path.join('dev-scripts', 'test_data_link_rooms.py')),
    ('test_data_link_schedules.py', os.path.join('dev-scripts', 'test_data_link_schedules.py')),
    ('test_data_link_find.py', os.path.join('dev-scripts', 'test_data_link_find.py')),
    ('test_data_link_links.py', os.path.join('dev-scripts', 'test_data_link_links.py')),
    ('test_data_link_xlsx.py', os.path.join('dev-scripts', 'test_data_link_xlsx.py')),
    ('test_data_link_editing.py', os.path.join('dev-scripts', 'test_data_link_editing.py')),
    ('test_data_link_ui.py', os.path.join('dev-scripts', 'test_data_link_ui.py')),
    ('test_parameter_link_logic.py', os.path.join('dev-scripts', 'test_parameter_link_logic.py')),
    ('test_smart_filter_logic.py', os.path.join('dev-scripts', 'test_smart_filter_logic.py')),
    ('test_smart_filter_visualize.py', os.path.join('dev-scripts', 'test_smart_filter_visualize.py')),
    ('test_smart_filter_contains.py', os.path.join('dev-scripts', 'test_smart_filter_contains.py')),
    ('test_smart_filter_ui.py', os.path.join('dev-scripts', 'test_smart_filter_ui.py')),
    ('test_sheet_studio_validation.py', os.path.join('dev-scripts', 'test_sheet_studio_validation.py')),
    ('test_name_tokens.py', os.path.join('dev-scripts', 'test_name_tokens.py')),
    ('test_room_views_logic.py', os.path.join('dev-scripts', 'test_room_views_logic.py')),
    ('test_sheet_studio_actions.py', os.path.join('dev-scripts', 'test_sheet_studio_actions.py')),
    ('test_export_model.py', os.path.join('dev-scripts', 'test_export_model.py')),
    ('test_path_planner.py', os.path.join('dev-scripts', 'test_path_planner.py')),
    ('test_folder_tree.py', os.path.join('dev-scripts', 'test_folder_tree.py')),
    ('test_xlsx_core.py', os.path.join('dev-scripts', 'test_xlsx_core.py')),
    ('test_xlsx_stream.py', os.path.join('dev-scripts', 'test_xlsx_stream.py')),
    ('test_sheet_xlsx.py', os.path.join('dev-scripts', 'test_sheet_xlsx.py')),
    ('test_sheet_export.py', os.path.join('dev-scripts', 'test_sheet_export.py')),
    ('test_audit_export_fixes.py', os.path.join('dev-scripts', 'test_audit_export_fixes.py')),
    ('test_export_adapters.py', os.path.join('dev-scripts', 'test_export_adapters.py')),
    ('test_export_queue.py', os.path.join('dev-scripts', 'test_export_queue.py')),
    ('test_export_profiles.py', os.path.join('dev-scripts', 'test_export_profiles.py')),
    ('test_sheet_studio_folders_profiles.py', os.path.join('dev-scripts', 'test_sheet_studio_folders_profiles.py')),
    ('test_sheet_studio_export_dispatch.py', os.path.join('dev-scripts', 'test_sheet_studio_export_dispatch.py')),
    ('test_sheet_studio_export_ui.py', os.path.join('dev-scripts', 'test_sheet_studio_export_ui.py')),
    ('test_issue_register.py', os.path.join('dev-scripts', 'test_issue_register.py')),
    ('test_schedule_xlsx.py', os.path.join('dev-scripts', 'test_schedule_xlsx.py')),
    ('test_new_sheets.py', os.path.join('dev-scripts', 'test_new_sheets.py')),
    ('test_revisions_engine.py', os.path.join('dev-scripts', 'test_revisions_engine.py')),
    ('test_revision_clouds.py', os.path.join('dev-scripts', 'test_revision_clouds.py')),
    ('test_ssn_revisions_plan.py', os.path.join('dev-scripts', 'test_ssn_revisions_plan.py')),
    ('test_ssn_stale.py', os.path.join('dev-scripts', 'test_ssn_stale.py')),
    ('test_sheet_sets.py', os.path.join('dev-scripts', 'test_sheet_sets.py')),
    ('test_sheet_studio_p5_p7.py', os.path.join('dev-scripts', 'test_sheet_studio_p5_p7.py')),
    ('test_sheet_studio_phase_wires.py', os.path.join('dev-scripts', 'test_sheet_studio_phase_wires.py')),
    ('test_autocad_post.py', os.path.join('dev-scripts', 'test_autocad_post.py')),
    ('test_ids_check.py', os.path.join('dev-scripts', 'test_ids_check.py')),
    ('test_ifc_guid.py', os.path.join('dev-scripts', 'test_ifc_guid.py')),
    ('test_ifc_element_map.py', os.path.join('dev-scripts', 'test_ifc_element_map.py')),
    ('test_audit_ui_fixes.py', os.path.join('dev-scripts', 'test_audit_ui_fixes.py')),
    ('test_sp_file_logic.py', os.path.join('dev-scripts', 'test_sp_file_logic.py')),
    ('test_ruler_logic.py', os.path.join('dev-scripts', 'test_ruler_logic.py')),
    ('test_excel_table_logic.py', os.path.join('dev-scripts', 'test_excel_table_logic.py')),
    ('test_align_viewports.py', os.path.join('dev-scripts', 'test_align_viewports.py')),
    ('test_dwg_layers_logic.py', os.path.join('dev-scripts', 'test_dwg_layers_logic.py')),
    ('test_workset_rules.py', os.path.join('dev-scripts', 'test_workset_rules.py')),
    ('test_family_library.py', os.path.join('dev-scripts', 'test_family_library.py')),
    ('test_family_health.py', os.path.join('dev-scripts', 'test_family_health.py')),
    ('test_family_purge.py', os.path.join('dev-scripts', 'test_family_purge.py')),
    ('test_family_thumbnail.py', os.path.join('dev-scripts', 'test_family_thumbnail.py')),
    ('test_relinquish_other_user.py', os.path.join('dev-scripts', 'test_relinquish_other_user.py')),
    ('test_relinquish_files.py', os.path.join('dev-scripts', 'test_relinquish_files.py')),
    ('test_tooltip_clips.py', os.path.join('dev-scripts', 'test_tooltip_clips.py')),
)
WPF_CHECKS = ('test_chamfer_buttons.ps1', 'test_render_all_xaml.ps1', 'test_sheet_studio_wpf.ps1',
              'test_data_link_wpf.ps1', 'test_room_views_wpf.ps1', 'test_data_link_find_wpf.ps1')


# Checks run side by side: each one is its own process. The longest starts first,
# so it does not end up running alone at the end.
WORKERS = 4
SLOWEST = 'test_render_all_xaml.ps1'
TIMED = ('test_family_health.py',)      # fails above a time limit, so it gets the machine to itself, last


def run_check(name, script_path, command=None):
    """(passed, text to print). Prints nothing: checks run at the same time."""
    if command is None:
        command = [sys.executable, script_path]
    started = time.time()
    try:
        result = subprocess.run(
            command,
            cwd=ROOT,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            universal_newlines=True)
    except OSError as ex:
        return False, 'FAIL {0}\n  Could not start check: {1}'.format(name, ex)

    if result.returncode == 0:
        return True, 'PASS {0} ({1:.1f}s)'.format(name, time.time() - started)

    text = 'FAIL {0} (exit {1})'.format(name, result.returncode)
    output = result.stdout.rstrip()
    return False, text + '\n' + output if output else text


def find_wpf_powershell():
    """Probe Windows PowerShell/WPF, without changing execution policy."""
    if os.name != 'nt':
        return None
    powershell = shutil.which('powershell.exe')
    if not powershell:
        return None
    probe = (
        "$ErrorActionPreference = 'Stop'; try { "
        "Add-Type -AssemblyName PresentationFramework, PresentationCore, "
        "WindowsBase, System.Xaml; Write-Output 'WPF_OK' "
        "} catch { exit 1 }")
    try:
        result = subprocess.run(
            [powershell, '-NoProfile', '-NonInteractive', '-STA', '-Command', probe],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            universal_newlines=True)
    except OSError:
        return None
    return powershell if result.returncode == 0 and 'WPF_OK' in result.stdout else None


def wpf_command(powershell, script_path):
    # ParseFile preserves PSScriptRoot. Invoking its script block also works on
    # machines that disable -File; no execution-policy setting is changed.
    path = os.path.join(ROOT, script_path).replace("'", "''")
    command = (
        "$ErrorActionPreference = 'Stop'; $tokens = $null; $parseErrors = $null; "
        "$ast = [System.Management.Automation.Language.Parser]::ParseFile("
        "'{0}', [ref]$tokens, [ref]$parseErrors); "
        "if ($parseErrors.Count) {{ $parseErrors | ForEach-Object {{ Write-Output $_ }}; "
        "exit 1 }}; & ($ast.GetScriptBlock())").format(path)
    return [powershell, '-NoProfile', '-NonInteractive', '-STA', '-Command', command]


def main():
    print('Bainona-EG repository health')
    started = time.time()
    jobs = [(name, script_path, None) for name, script_path in CHECKS]
    passed = failed = skipped = 0
    powershell = find_wpf_powershell()
    # CI sets BAINONA_REQUIRE_WPF=1: there a missing WPF must fail, not skip,
    # or the required `checks` status could pass without the render checks.
    if powershell is None and os.environ.get('BAINONA_REQUIRE_WPF') == '1':
        print('FAIL WPF checks (BAINONA_REQUIRE_WPF=1 but no PowerShell/WPF found)')
        failed += len(WPF_CHECKS)
        wpf_to_run = ()
    else:
        wpf_to_run = WPF_CHECKS
    for name in wpf_to_run:
        if powershell is None:
            print('SKIP {0} (no PowerShell/WPF)'.format(name))
            skipped += 1
            continue
        script_path = os.path.join('dev-scripts', name)
        jobs.append((name, script_path, wpf_command(powershell, script_path)))

    jobs.sort(key=lambda job: job[0] != SLOWEST)      # stable: the rest keep their order
    alone = [job for job in jobs if job[0] in TIMED]
    together = [job for job in jobs if job[0] not in TIMED]
    for workers, batch in ((WORKERS, together), (1, alone)):
        with ThreadPoolExecutor(workers) as pool:
            for ok, text in pool.map(lambda job: run_check(*job), batch):
                print(text)
                if ok:
                    passed += 1
                else:
                    failed += 1

    print('Took {0:.0f}s'.format(time.time() - started))
    summary = 'Summary: {0} passed, {1} failed'.format(passed, failed)
    if skipped:
        summary += ', {0} skipped'.format(skipped)
    print(summary)
    return 0 if failed == 0 else 1


if __name__ == '__main__':
    sys.exit(main())
