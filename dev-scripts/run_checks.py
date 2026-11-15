#!/usr/bin/env python3
"""Run Bainona-EG's repository-health checks without Revit or extra packages."""

from __future__ import print_function

import os
import subprocess
import sys


ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
CHECKS = (
    ('validate.py', os.path.join('dev-scripts', 'validate.py')),
    ('test_rb_geometry.py', os.path.join('dev-scripts', 'test_rb_geometry.py')),
    ('test_ramp_standards.py', os.path.join('dev-scripts', 'test_ramp_standards.py')),
    ('test_phase_balancer.py', os.path.join('dev-scripts', 'test_phase_balancer.py')),
    ('test_panel_prefs.py', os.path.join('dev-scripts', 'test_panel_prefs.py')),
    ('test_element_ids.py', os.path.join('dev-scripts', 'test_element_ids.py')),
)


def run_check(name, script_path):
    command = [sys.executable, script_path]
    try:
        result = subprocess.run(
            command,
            cwd=ROOT,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            universal_newlines=True)
    except OSError as ex:
        print('FAIL {0}'.format(name))
        print('  Could not start check: {0}'.format(ex))
        return False

    if result.returncode == 0:
        print('PASS {0}'.format(name))
        return True

    print('FAIL {0} (exit {1})'.format(name, result.returncode))
    output = result.stdout.rstrip()
    if output:
        print(output)
    return False


def main():
    print('Bainona-EG repository health')
    passed = 0

    for name, script_path in CHECKS:
        if run_check(name, script_path):
            passed += 1

    failed = len(CHECKS) - passed
    print('Summary: {0} passed, {1} failed'.format(passed, failed))
    return 0 if failed == 0 else 1


if __name__ == '__main__':
    sys.exit(main())
