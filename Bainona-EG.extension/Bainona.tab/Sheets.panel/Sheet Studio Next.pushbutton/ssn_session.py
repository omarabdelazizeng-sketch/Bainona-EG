# -*- coding: utf-8 -*-
"""AppDomain root for the one Sheet Studio window of this Revit session.

No model references live here. A pyRevit Reload changes the session UUID; the
window's lifetime timer then closes the old window, which releases its handler,
ExternalEvent and subscriptions. Same pattern as Data Link's dl_session.
"""
KEY = 'Bainona.SheetStudioNext.Session'


def current(domain, generation):
    window = domain.GetData(KEY)
    if window is not None:
        if window.closed or window.generation != generation:
            if not window.closed:
                window.close_for_context('Sheet Studio closed after pyRevit Reload')
            release(domain, window)
            return None
    return window


def retain(domain, window):
    domain.SetData(KEY, window)


def release(domain, window):
    if domain.GetData(KEY) is window:
        domain.SetData(KEY, None)


def focus(window):
    # Restore before activation: a minimized singleton otherwise stays hidden.
    from System.Windows import WindowState
    if window.WindowState == WindowState.Minimized:
        window.WindowState = WindowState.Normal
    window.Activate()
    window.Focus()
