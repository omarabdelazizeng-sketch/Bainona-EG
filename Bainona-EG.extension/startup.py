# -*- coding: utf-8 -*-
"""Restore panel visibility after pyRevit creates/rebuilds the ribbon.

pyRevit 4.8 sessionmgr._new_session executes extension startup scripts BEFORE
uimaker.update_pyrevit_ui and cleanup. Always defer, including on Reload (an
already existing ribbon at that point is still the OLD ribbon).
Source: https://github.com/pyrevitlabs/pyRevit/blob/v4.8.16.24121%2B2117/pyrevitlib/pyrevit/loader/sessionmgr.py
"""

import os

_LOGGER = None


def _log(message):
    try:
        if _LOGGER is not None:
            _LOGGER.warning(message)
    except Exception:
        return


def _start():
    from System import EventHandler
    from Autodesk.Revit.UI.Events import IdlingEventArgs
    from pyrevit import HOST_APP
    from pyrevit.coreutils import envvars
    from bainona import panel_prefs
    from bainona.ribbon_panels import apply_visibility

    application = HOST_APP.uiapp
    # The environment registry outlives startup engines. Keep the exact event
    # delegate there so a Reload before the first Idle cannot duplicate it.
    key = 'BAINONA_PANEL_VISIBILITY_IDLE'
    previous = envvars.get_pyrevit_env_var(key)
    if previous:
        previous_app, previous_handler = previous
        previous_app.Idling -= previous_handler
        envvars.set_pyrevit_env_var(key, None)

    fired = [False]

    def on_idle(sender, args):
        if fired[0]:
            return
        fired[0] = True
        try:
            application.Idling -= handler
            envvars.set_pyrevit_env_var(key, None)
        except Exception as ex:
            _log('Ribbon Panels startup unsubscribe: {0}'.format(ex))
        try:
            ext_dir = os.path.dirname(os.path.abspath(__file__))
            discovered = panel_prefs.discover_panels(ext_dir)
            prefs = panel_prefs.merge(panel_prefs.load(), discovered)
            applied, missing = apply_visibility(prefs['hidden'])
            if missing:
                _log('Ribbon Panels startup: unavailable panels: {0}'.format(
                    ', '.join(missing)))
        except Exception as ex:
            _log('Ribbon Panels startup: {0}'.format(ex))

    handler = EventHandler[IdlingEventArgs](on_idle)
    application.Idling += handler
    envvars.set_pyrevit_env_var(key, (application, handler))


def _relinquish_other_user():
    """Relinquish All Mine "For another user": the second Revit that tool
    starts finds its job here. Costs one file-exists check otherwise."""
    job = os.path.join(os.environ.get('APPDATA', ''), 'Bainona',
                       'relinquish_other_user', 'job.json')
    if not os.path.isfile(job):
        return
    import sys
    from pyrevit import HOST_APP
    ext_dir = os.path.dirname(os.path.abspath(__file__))
    tool_dir = os.path.join(ext_dir, 'Bainona.tab', 'Coordination.panel', 'col1.stack',
                            'Relinquish All Mine.pushbutton')
    if tool_dir not in sys.path:
        sys.path.insert(0, tool_dir)
    import ram_other_user
    ram_other_user.handle_startup(HOST_APP.uiapp, ext_dir, _LOGGER)


try:
    from pyrevit import script
    _LOGGER = script.get_logger()
    _start()
except Exception as ex:
    _log('Ribbon Panels startup registration: {0}'.format(ex))

# Separate block: never allowed to break or delay the Ribbon Panels logic above.
try:
    _relinquish_other_user()
except Exception as ex:
    _log('Relinquish for another user startup: {0}'.format(ex))
