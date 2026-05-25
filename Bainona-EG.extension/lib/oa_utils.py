# -*- coding: ascii -*-
# oa_utils.py -- backwards-compatibility shim.
# Author: Omar Abdelaziz
#
# All functions have moved to focused bainona.* sub-modules.
# This file re-exports everything so existing tools continue to work unchanged.
#
# New tools should import directly from the sub-module, e.g.:
#   from bainona.views import get_all_views, get_view_templates
#   from bainona.links import get_link_type_name_map
#
# Do NOT add new functions here -- add them to the appropriate bainona module.

from bainona.links    import (get_link_type_name_map,     # noqa: F401
                               get_link_type_name,
                               get_link_instances_by_name)
from bainona.files    import pick_files                    # noqa: F401
from bainona.worksets import (get_save_method,             # noqa: F401
                               do_save,
                               do_sync,
                               get_user_worksets)
from bainona.families import (is_family_in_doc,            # noqa: F401
                               get_family_owner)
from bainona.views    import (get_all_views,               # noqa: F401
                               get_view_templates,
                               get_scope_boxes,
                               make_unique_view_name,
                               get_all_levels,
                               get_plan_view_types)
from bainona.geometry import transforms_are_distinct       # noqa: F401
