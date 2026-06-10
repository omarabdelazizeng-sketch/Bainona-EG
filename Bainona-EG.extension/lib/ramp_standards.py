# -*- coding: utf-8 -*-
import os
import json
import shutil

from pyrevit import script as _pyscript

_logger = _pyscript.get_logger()

class RampStandard:
    def __init__(self, file_path):
        self.file_path = file_path
        self.code_name = "Unknown Code"
        self.max_slope_ratio = 12.0 # Default 1:12
        self.min_width = 1.5
        self.max_run_length = 9.0
        
        self.load(file_path)
        
    def load(self, file_path):
        if not os.path.exists(file_path):
            return
            
        try:
            with open(file_path, 'r') as f:
                data = json.load(f)
                self.code_name = data.get("CodeName", "Unknown Code")
                self.max_slope_ratio = data.get("MaxSlopeRatio", 12.0)
                self.min_width = data.get("MinWidth", 1.5)
                self.max_run_length = data.get("MaxRampRunLength", 9.0)
        except Exception as e:
            _logger.error("Error loading standard file: {0}".format(e))
            
    @property
    def Name(self):
        return self.code_name
        
    def check_ramp(self, actual_length, actual_height_diff, actual_width):
        """
        Returns a tuple (passed: bool, report: str)
        """
        passed = True
        report_lines = []
        
        # Avoid division by zero
        if actual_height_diff == 0:
            actual_slope_ratio = float('inf') 
        else:
            actual_slope_ratio = abs(actual_length / actual_height_diff)
            
        # 1. Check Slope
        # A slope ratio of 1:12 means length is 12x height. 
        # So actual_length / actual_height_diff >= 12.0 is PASS.
        # If actual slope ratio is less than max_slope_ratio (e.g. 1:10 is steeper than 1:12), it FAILS.
        if actual_slope_ratio < self.max_slope_ratio and actual_height_diff != 0:
            passed = False
            report_lines.append("[FAIL] Slope is too steep! Actual is 1:{:.2f}, Required is 1:{:.2f}".format(actual_slope_ratio, self.max_slope_ratio))
        else:
            report_lines.append("[PASS] Slope is 1:{:.2f} (Required 1:{:.2f})".format(actual_slope_ratio, self.max_slope_ratio))
            
        # 2. Check Width
        if actual_width < self.min_width:
            passed = False
            report_lines.append("[FAIL] Width is too narrow! Actual is {:.2f}, Required minimum is {:.2f}".format(actual_width, self.min_width))
        else:
            report_lines.append("[PASS] Width is {:.2f} (Required min {:.2f})".format(actual_width, self.min_width))
            
        # 3. Check Max Run Length
        if actual_length > self.max_run_length:
            passed = False
            report_lines.append("[FAIL] Run length too long without landing! Actual is {:.2f}, Max allowed is {:.2f}".format(actual_length, self.max_run_length))
        else:
            report_lines.append("[PASS] Run length is {:.2f} (Max allowed {:.2f})".format(actual_length, self.max_run_length))
            
        return passed, "\n".join(report_lines)

def get_standards_dir():
    current_dir = os.path.dirname(os.path.abspath(__file__))
    std_dir = os.path.join(current_dir, "Standards")
    if not os.path.exists(std_dir):
        os.makedirs(std_dir)
    return std_dir

def get_all_standards():
    std_dir = get_standards_dir()
    standards = []
    if os.path.exists(std_dir):
        for f in os.listdir(std_dir):
            if f.lower().endswith('.json'):
                path = os.path.join(std_dir, f)
                standards.append(RampStandard(path))
    return standards

def upload_standard(source_path):
    std_dir = get_standards_dir()
    file_name = os.path.basename(source_path)
    dest_path = os.path.join(std_dir, file_name)
    shutil.copy2(source_path, dest_path)
    return RampStandard(dest_path)
