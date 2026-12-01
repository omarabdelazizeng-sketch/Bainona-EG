# -*- coding: utf-8 -*-
# View Manager -- constants, display maps, and static lists
# Author: Omar Abdelaziz

from Autodesk.Revit.DB import (
    DisplayStyle,
    ViewDetailLevel,
    ViewDiscipline,
)


# --- Display labels ---
NO_TEMPLATE_LABEL  = '<None>'
NO_SCOPE_BOX_LABEL = '<None>'
NO_LEVEL_LABEL     = u'\u2014'   # em dash (for views with no associated level)

# --- Yes / No list for boolean columns ---
YES_NO = ['Yes', 'No']

# --- Static combo lists ---
VIEW_SCALES = [
    '1:1', '1:2', '1:5', '1:10', '1:20', '1:25', '1:50', '1:75',
    '1:100', '1:150', '1:200', '1:250', '1:500', '1:750', '1:1000',
    '1:1250', '1:2500', '1:5000',
]

# Friendly view-type labels for the Type column (read-only)
VIEW_TYPE_LABELS = {
    'ThreeD':       '3D',
    'FloorPlan':    'Floor Plan',
    'CeilingPlan':  'Ceiling Plan',
    'Elevation':    'Elevation',
    'Section':      'Section',
    'Detail':       'Detail',
    'DraftingView': 'Drafting',
    'Legend':       'Legend',
    'Schedule':     'Schedule',
    'DrawingSheet': 'Sheet',
    'Rendering':    'Rendering',
    'Report':       'Report',
}

# Enum --> display string (must match XAML x:Array exactly)
DETAIL_LEVEL_MAP = {
    ViewDetailLevel.Coarse: 'Coarse',
    ViewDetailLevel.Medium: 'Medium',
    ViewDetailLevel.Fine:   'Fine',
}
DISCIPLINE_MAP = {
    ViewDiscipline.Architectural: 'Architectural',
    ViewDiscipline.Structural:    'Structural',
    ViewDiscipline.Mechanical:    'Mechanical',
    ViewDiscipline.Electrical:    'Electrical',
    ViewDiscipline.Coordination:  'Coordination',
}
# Plumbing is not in every Revit version's enum -- add it only when present.
if hasattr(ViewDiscipline, 'Plumbing'):
    DISCIPLINE_MAP[ViewDiscipline.Plumbing] = 'Plumbing'

# DisplayStyle enum attribute names vary between Revit versions.
# Build the map safely -- silently skip any value that doesn't exist at runtime.
_VS_ENTRIES = [
    ('Wireframe',        'Wireframe'),
    ('HLR',              'Hidden Line'),
    ('Shading',          'Shaded'),
    ('ShadingWithEdges', 'Shaded with Edges'),
    ('FlatColors',       'Consistent Colors'),
    ('Realistic',        'Realistic'),
    ('RealisticWithEdges', 'Realistic with Edges'),
    ('Textures',         'Textures'),
]
VISUAL_STYLE_MAP = {}
for _vs_attr, _vs_label in _VS_ENTRIES:
    try:
        VISUAL_STYLE_MAP[getattr(DisplayStyle, _vs_attr)] = _vs_label
    except AttributeError:
        pass  # enum value not available in this Revit/IronPython build

# Inverse maps (display string --> enum) used by the setters
DETAIL_LEVEL_MAP_INV = {v: k for k, v in DETAIL_LEVEL_MAP.items()}
DISCIPLINE_MAP_INV   = {v: k for k, v in DISCIPLINE_MAP.items()}
VISUAL_STYLE_MAP_INV = {v: k for k, v in VISUAL_STYLE_MAP.items()}
