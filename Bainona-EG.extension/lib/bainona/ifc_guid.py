# -*- coding: utf-8 -*-
"""IFC GlobalId (22-character base64) <-> GUID/UUID conversion and validation.

Converts between standard 128-bit GUIDs (Python uuid.UUID, .NET System.Guid, or
hex strings) and the buildingSMART IFC 22-character compressed GlobalId format.

BuildingSMART standard base64 alphabet:
    "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz_$"

Compatible with IronPython 2.7 (inside Revit) and CPython 3.
Contains NO Revit API or WPF dependencies.
"""
from __future__ import print_function

import base64
import binascii
import re

try:
    text_type = unicode
    string_types = (basestring,)
except NameError:
    text_type = str
    string_types = (str,)


# Standard RFC 4648 Base64 alphabet:
_CHARS64_STD = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"

# buildingSMART IFC Base64 alphabet:
_CHARS64_IFC = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz_$"

# Bidirectional translation tables:
_STD_TO_IFC = dict(zip(_CHARS64_STD, _CHARS64_IFC))
_IFC_TO_STD = dict(zip(_CHARS64_IFC, _CHARS64_STD))

# Regex matching valid IFC GlobalIds (first char must represent top 2 bits [0-3]):
_IFC_GUID_REGEX = re.compile(r'^[0-3][0-9A-Za-z_$]{21}$')


def is_valid_ifc_guid(val):
    """Validate whether val is a valid 22-character buildingSMART IFC GlobalId.

    Returns True if val is a 22-character string using the IFC base64 alphabet
    and starts with '0', '1', '2', or '3' (representing top 2 bits of 128-bit UUID).
    Returns False otherwise.
    """
    if val is None or not isinstance(val, string_types):
        return False
    if len(val) != 22:
        return False
    return bool(_IFC_GUID_REGEX.match(val))


# Alias for validation
validate_global_id = is_valid_ifc_guid


def _normalize_to_hex32(guid):
    """Normalize a GUID/UUID (string, uuid.UUID, System.Guid) to 32 lowercase hex chars."""
    if guid is None:
        raise ValueError("GUID cannot be None")
    if hasattr(guid, 'hex'):
        # Python uuid.UUID
        s = guid.hex.lower()
    else:
        # String or .NET System.Guid
        s = text_type(guid).strip()
        if s.startswith(u'{') and s.endswith(u'}'):
            s = s[1:-1]
        s = s.replace(u'-', u'').lower()
    if len(s) != 32 or not re.match(r'^[0-9a-f]{32}$', s):
        raise ValueError("Invalid GUID format: {0!r}".format(guid))
    return s


def guid_to_ifc(guid):
    """Convert a UUID / GUID to a 22-character buildingSMART IFC GlobalId.

    Parameters:
        guid: Python uuid.UUID, .NET System.Guid, or formatted string
              (e.g. 'xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx' or 32-char hex).

    Returns:
        22-character unicode string containing the compressed IFC GlobalId.
    """
    hex32 = _normalize_to_hex32(guid)
    # Prepend 2 zero bytes (4 hex chars '0000') so 18 bytes = 144 bits = 24 base64 chars.
    hex_padded = '0000' + hex32
    raw = binascii.unhexlify(hex_padded.encode('ascii') if hasattr(hex_padded, 'encode') else hex_padded)
    b64_ascii = base64.b64encode(raw)
    b64_str = b64_ascii.decode('ascii') if hasattr(b64_ascii, 'decode') else str(b64_ascii)
    # Slice off the first 2 characters ('AA') corresponding to the 16 padding bits
    guid22 = b64_str[2:]
    # Map to IFC base64 alphabet
    res = u"".join(_STD_TO_IFC.get(c, c) for c in guid22)
    return res


# Alias matching IfcOpenShell naming
compress = guid_to_ifc


def ifc_to_guid(global_id, hyphenated=True):
    """Convert a 22-character buildingSMART IFC GlobalId back to a standard UUID string.

    Parameters:
        global_id: 22-character IFC GlobalId string.
        hyphenated: bool (default True). If True, returns standard 8-4-4-4-12 format.
                    If False, returns 32-character lowercase hex string.

    Returns:
        Standard UUID string (e.g. 'xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx').
    """
    if not is_valid_ifc_guid(global_id):
        raise ValueError("Invalid IFC GlobalId: {0!r}".format(global_id))

    # Translate from IFC base64 to standard base64
    std_b64 = u"".join(_IFC_TO_STD[c] for c in global_id)
    # Prepend 'AA' padding
    raw_b64 = 'AA' + std_b64
    padded_b64 = raw_b64.encode('ascii') if hasattr(raw_b64, 'encode') else raw_b64
    raw = base64.b64decode(padded_b64)
    hex_full = binascii.hexlify(raw)
    hex_str = hex_full.decode('ascii') if hasattr(hex_full, 'decode') else str(hex_full)
    # Strip off the first 4 hex chars ('0000' padding)
    hex32 = hex_str[4:].lower()

    if not hyphenated:
        return hex32
    return u"{0}-{1}-{2}-{3}-{4}".format(
        hex32[:8], hex32[8:12], hex32[12:16], hex32[16:20], hex32[20:]
    )


# Alias matching IfcOpenShell naming
expand = ifc_to_guid
