# -*- coding: utf-8 -*-
# View Logs -- opens the Bainona-EG log folder in Explorer
# Author: Omar Abdelaziz

__title__  = 'View Logs'
__author__ = 'Omar Abdelaziz'
__doc__    = """Version = 1.0
Date    = 25.05.2026

Opens the %APPDATA%\\Bainona-EG\\ folder in Windows Explorer
so you can inspect or copy errors.log.
"""

import os
import subprocess

from bainona.errors import get_log_path

_LOG_DIR = os.path.dirname(get_log_path())


def main():
    if not os.path.isdir(_LOG_DIR):
        os.makedirs(_LOG_DIR)
    subprocess.Popen(['explorer', _LOG_DIR])


if __name__ == '__main__':
    from bainona.errors import run_tool
    run_tool(main, __title__)
