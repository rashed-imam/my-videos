"""mitmproxy addon: applies rules.py to the network. Start it with `mitmdump -s addon.py`."""
import logging
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from mitmproxy import http, tls  # noqa: E402

from myvideos import rules  # noqa: E402
from myvideos.db import DEFAULTS, Store  # noqa: E402

log = logging.getLogger("filter")
REFRESH = 2  # seconds


class Filter:
    def __init__(self):
        self.store, self.checked, self.alive = None, 0.0, 0.0
        # Until the database is read, nothing on YouTube is allowed
        self.settings = dict(DEFAULTS)

    def refresh(self):
        now = time.monotonic()
        if self.store and now - self.checked < REFRESH:
            return
        self.checked = now
        try:
            self.store = self.store or Store()
            self.settings = self.store.settings()
            self.store.library()
            if now - self.alive > 20:
                self.alive = now
                self.store.path.with_name("filter.alive").touch()
        except Exception as e:  # keep the last known rules
            log.error("Could not read the rules: %s", e)

    def tls_clienthello(self, data: tls.ClientHelloData):
        self.refresh()
        client = data.context.client.peername[0]
        data.ignore_connection = rules.passes_untouched(data.client_hello.sni, self.settings, client)

    def request(self, flow: http.HTTPFlow):
        self.refresh()
        r, client = flow.request, flow.client_conn.peername[0]
        allowed = self.store.view(client) if self.store else ()
        if not rules.may_request(r.pretty_host, r.path, r.get_text, self.settings, client, allowed):
            flow.response = http.Response.make(403, "Blocked by your family's video filter", {"Content-Type": "text/plain"})


addons = [Filter()]
