# Dev harness: run a WORKTREE pushbutton's real script.py inside a Revit
# ExternalEvent (valid API context, like clicking the ribbon button), so the
# modal reopen loop and transactions behave exactly as in production.
# The MCP run only raises the event and returns; Revit executes it when idle.
import sys, traceback
from System import AppDomain
from System.IO import File
from Autodesk.Revit.UI import IExternalEventHandler, ExternalEvent

SCRIPT = inputs['script']
BUNDLE = inputs['bundle']
LIB = inputs['lib']
LOG = inputs['log']


class _DevButtonHandler(IExternalEventHandler):
    def Execute(self, uiapp):
        try:
            # Purge EVERY module loaded from the bundle or lib folder (ss_*,
            # name_tokens, bec_*, bainona.*) so the worktree code is used.
            roots = tuple(p.lower() for p in (BUNDLE, LIB))
            for k, m in list(sys.modules.items()):
                f = (getattr(m, '__file__', None) or '').lower()
                if k == 'bainona' or k.startswith('bainona.') or k.startswith('ss_') or (f and f.startswith(roots)):
                    del sys.modules[k]
            for p in (BUNDLE, LIB):
                if p in sys.path:
                    sys.path.remove(p)
                sys.path.insert(0, p)
            g = {'__name__': '__main__', '__file__': SCRIPT, '__revit__': uiapp}
            exec(compile(File.ReadAllText(SCRIPT), SCRIPT, 'exec'), g)
            File.WriteAllText(LOG, 'finished ok')
        except Exception:
            File.WriteAllText(LOG, traceback.format_exc())

    def GetName(self):
        return 'Bainona dev button harness'


handler = _DevButtonHandler()
event = ExternalEvent.Create(handler)
AppDomain.CurrentDomain.SetData('bainona_dev_handler', handler)
AppDomain.CurrentDomain.SetData('bainona_dev_event', event)
if File.Exists(LOG):
    File.Delete(LOG)
result = {'raised': str(event.Raise())}
