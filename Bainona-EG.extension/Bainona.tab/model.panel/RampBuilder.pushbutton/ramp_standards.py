# -*- coding: ascii -*-
# ramp_standards.py -- Load/save ramp design standards from JSON files.

import os
import json
import shutil

STANDARDS_DIR = os.path.join(os.path.dirname(__file__), 'standards')


class RampStandard(object):
    """Parsed ramp design standard. All dimensional limits in display units (m or ft)."""

    def __init__(self, data, file_path):
        self.Name      = data.get('name', 'Unknown')
        self.CodeName  = data.get('code_name', self.Name)
        # Slope is a dimensionless ratio (rise / run), e.g. 1/12 = 0.0833
        self.max_slope = float(data.get('max_slope', 1.0 / 12.0))
        # Dimensional limits in document display units (same units user types)
        self.min_width = float(data.get('min_width', 0.9))
        self.max_rise  = float(data.get('max_rise', 0.75))
        self._file_path = file_path

    def check_ramp(self, total_length, height_diff, width):
        """
        total_length, height_diff, width must all be in the same display units.
        Returns (passed, report_text).
        """
        lines  = []
        passed = True

        if total_length > 1e-6:
            slope = height_diff / total_length
        else:
            slope = 0.0

        # Slope check
        slope_ok = slope <= self.max_slope + 1e-6
        lines.append('{0} Slope: {1:.4f}  (max {2:.4f})'.format(
            '[PASS]' if slope_ok else '[FAIL]', slope, self.max_slope))
        if not slope_ok:
            passed = False

        # Width check
        width_ok = width >= self.min_width - 1e-6
        lines.append('{0} Width: {1:.3f}  (min {2:.3f})'.format(
            '[PASS]' if width_ok else '[FAIL]', width, self.min_width))
        if not width_ok:
            passed = False

        # Rise check
        rise_ok = height_diff <= self.max_rise + 1e-6
        lines.append('{0} Height rise: {1:.3f}  (max {2:.3f})'.format(
            '[PASS]' if rise_ok else '[FAIL]', height_diff, self.max_rise))
        if not rise_ok:
            passed = False

        header = 'Standard: {0}\n\n'.format(self.CodeName)
        return passed, header + '\n'.join(lines)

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
