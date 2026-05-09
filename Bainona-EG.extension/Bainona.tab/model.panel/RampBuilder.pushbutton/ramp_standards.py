# -*- coding: ascii -*-
# ramp_standards.py -- Load/save ramp design standards from JSON files.

import os
import json
import shutil

STANDARDS_DIR = os.path.join(os.path.dirname(__file__), 'standards')


class CheckResult(object):
    """Result of a single compliance check."""
    def __init__(self, name, passed, detail):
        self.name   = name    # 'Slope' / 'Width' / 'Height Rise'
        self.passed = passed  # bool
        self.detail = detail  # human-readable sentence


class RampStandard(object):
    """Parsed ramp design standard. All dimensional limits in display units (m or ft)."""

    def __init__(self, data, file_path):
        self.Name      = data.get('name', 'Unknown')
        self.CodeName  = data.get('code_name', self.Name)
        self.max_slope = float(data.get('max_slope', 1.0 / 12.0))
        self.min_width = float(data.get('min_width', 0.9))
        self.max_rise  = float(data.get('max_rise', 0.75))
        self._file_path = file_path

    def check_ramp(self, total_length, height_diff, width, unit_label='m'):
        """
        total_length, height_diff, width must all be in the same display units.
        Returns (overall_passed, [CheckResult, ...]).
        """
        results = []
        overall = True

        # Slope (dimensionless ratio)
        slope   = height_diff / total_length if total_length > 1e-6 else 0.0
        ok      = slope <= self.max_slope + 1e-6
        if not ok:
            overall = False
        s_pct   = slope * 100.0
        m_pct   = self.max_slope * 100.0
        s_ratio = '1:{0:.0f}'.format(1.0 / slope) if slope > 1e-6 else 'flat'
        m_ratio = '1:{0:.0f}'.format(1.0 / self.max_slope)
        if ok:
            detail = 'Slope {0:.1f}% ({1}) is within the {2:.1f}% ({3}) maximum.'.format(
                s_pct, s_ratio, m_pct, m_ratio)
        else:
            detail = 'Slope {0:.1f}% ({1}) exceeds the {2:.1f}% ({3}) maximum.'.format(
                s_pct, s_ratio, m_pct, m_ratio)
        results.append(CheckResult('Slope', ok, detail))

        # Width
        ok = width >= self.min_width - 1e-6
        if not ok:
            overall = False
        if ok:
            detail = 'Width {0:.2f} {1} meets the {2:.2f} {1} minimum.'.format(
                width, unit_label, self.min_width)
        else:
            detail = 'Width {0:.2f} {1} is below the {2:.2f} {1} minimum required.'.format(
                width, unit_label, self.min_width)
        results.append(CheckResult('Width', ok, detail))

        # Height rise
        ok = height_diff <= self.max_rise + 1e-6
        if not ok:
            overall = False
        if ok:
            detail = 'Height rise {0:.2f} {1} is within the {2:.2f} {1} maximum.'.format(
                height_diff, unit_label, self.max_rise)
        else:
            detail = 'Height rise {0:.2f} {1} exceeds the {2:.2f} {1} maximum.'.format(
                height_diff, unit_label, self.max_rise)
        results.append(CheckResult('Height Rise', ok, detail))

        return overall, results

    def __str__(self):
        return self.CodeName


def _ensure_standards_dir():
    if not os.path.isdir(STANDARDS_DIR):
        os.makedirs(STANDARDS_DIR)
        _write_default_standards()


def _write_default_standards():
    defaults = [
        {
            'name': 'ECP 201',
            'code_name': 'ECP 201 - Accessibility (Egypt)',
            'max_slope': 0.0833,
            'min_width': 1.5,
            'max_rise':  0.75,
        },
        {
            'name': 'ADA',
            'code_name': 'ADA / ISO 21542 - Accessibility',
            'max_slope': 0.0833,
            'min_width': 0.9,
            'max_rise':  0.76,
        },
        {
            'name': 'BS 8300',
            'code_name': 'BS 8300 - UK Accessibility',
            'max_slope': 0.0667,
            'min_width': 1.5,
            'max_rise':  0.5,
        },
    ]
    for std in defaults:
        path = os.path.join(STANDARDS_DIR, std['name'].replace(' ', '_') + '.json')
        with open(path, 'w') as f:
            json.dump(std, f, indent=2)


def get_all_standards():
    _ensure_standards_dir()
    standards = []
    for fname in sorted(os.listdir(STANDARDS_DIR)):
        if not fname.lower().endswith('.json'):
            continue
        fpath = os.path.join(STANDARDS_DIR, fname)
        try:
            with open(fpath, 'r') as f:
                data = json.load(f)
            standards.append(RampStandard(data, fpath))
        except Exception:
            pass
    return standards


def upload_standard(src_file_path):
    _ensure_standards_dir()
    fname = os.path.basename(src_file_path)
    dest  = os.path.join(STANDARDS_DIR, fname)
    shutil.copy2(src_file_path, dest)
