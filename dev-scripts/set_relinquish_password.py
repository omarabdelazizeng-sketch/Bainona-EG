#!/usr/bin/env python3
"""Set the password of Relinquish All Mine "For another user" (BIM lead only).

Writes Bainona-EG.extension/.../Relinquish All Mine.pushbutton/other_user_gate.json
with a PBKDF2-SHA256 hash. The password itself is never printed or stored.

    py -3 dev-scripts/set_relinquish_password.py
"""

from __future__ import print_function

import base64
import getpass
import hashlib
import json
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
TOOL_DIR = os.path.join(ROOT, 'Bainona-EG.extension', 'Bainona.tab', 'Coordination.panel',
                        'col1.stack', 'Relinquish All Mine.pushbutton')
GATE_PATH = os.path.join(TOOL_DIR, 'other_user_gate.json')

ITERATIONS = 200000
MIN_LENGTH = 10


def build_gate(password, salt=None, iterations=ITERATIONS):
    salt = salt if salt is not None else os.urandom(16)
    digest = hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), salt, iterations)
    return {
        'version': 1,
        'algorithm': 'pbkdf2-sha256',
        'iterations': iterations,
        'salt_b64': base64.b64encode(salt).decode('ascii'),
        'hash_b64': base64.b64encode(digest).decode('ascii'),
    }


def main():
    if not os.path.isdir(TOOL_DIR):
        print('Tool folder not found: {0}'.format(TOOL_DIR))
        return 1
    first = getpass.getpass('New password (at least {0} characters): '.format(MIN_LENGTH))
    if len(first) < MIN_LENGTH:
        print('Too short: use at least {0} characters. Nothing written.'.format(MIN_LENGTH))
        return 1
    second = getpass.getpass('Repeat the password: ')
    if first != second:
        print('The two entries do not match. Nothing written.')
        return 1
    gate = build_gate(first)
    with open(GATE_PATH, 'w') as f:
        json.dump(gate, f, indent=2)
        f.write('\n')
    print('Written: {0}'.format(GATE_PATH))
    print('Commit it so every pyRevit clone gets the same password.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
