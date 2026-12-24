# -*- coding: utf-8 -*-
"""AppDomain root for the Model Health window (Smart Filter pattern).

One window at a time: pressing the button again brings the open window to the
front. No model references live here. pyRevit Reload changes the session UUID;
the window's timer then closes it, releasing its handler, event and subscriptions.
"""
KEY = 'Bainona.ModelHealth.v1.Session'


def current(domain, generation):
    window = domain.GetData(KEY)
    if window is not None:
        if window.closed or window.generation != generation:
            if not window.closed:
                window.close_for_context(u'Model Health closed after pyRevit Reload')
            release(domain, window)
            return None
    return window


def retain(domain, window):
    domain.SetData(KEY, window)


def release(domain, window):
    if domain.GetData(KEY) is window:
        domain.SetData(KEY, None)


def focus(window):
    from System.Windows import WindowState
    if window.WindowState == WindowState.Minimized:
        window.WindowState = WindowState.Normal
    window.Activate()
    window.Focus()
