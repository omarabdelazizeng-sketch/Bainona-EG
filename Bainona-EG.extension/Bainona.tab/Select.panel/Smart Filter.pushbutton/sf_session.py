# -*- coding: utf-8 -*-
"""AppDomain root for Smart Filter: survives command globals and persistent-engine re-entry.

No model references live here. Reload changes pyRevit's session UUID; a WPF
timer closes the old window, releasing its handler, event and subscriptions.
The domain is injectable for lifetime verification.
"""
KEY = 'Bainona.SmartFilter.v1.Session'


def current(domain, generation):
    window = domain.GetData(KEY)
    if window is not None:
        if window.closed or window.generation != generation:
            if not window.closed:
                window.close_for_context('Smart Filter closed after pyRevit Reload')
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
