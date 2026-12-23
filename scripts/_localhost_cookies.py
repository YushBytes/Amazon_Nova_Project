"""Let scripted clients behave like browsers on http://localhost.

Production mode marks the session cookie Secure. Browsers treat localhost as
a secure context and send Secure cookies to it over plain http; Python's
cookie jar does not, so a script verifying the demo profile locally would
lose its session. This mirrors the browser rule for loopback hosts ONLY.
It changes nothing for any other host and nothing on the server.
"""

from __future__ import annotations

import http.cookiejar
from urllib.parse import urlsplit

LOOPBACK = {"localhost", "127.0.0.1", "::1"}


def allow_for(origin: str) -> None:
    if urlsplit(origin).hostname not in LOOPBACK:
        return
    original = http.cookiejar.DefaultCookiePolicy.return_ok_secure

    def return_ok_secure(self, cookie, request):
        host = urlsplit(request.get_full_url()).hostname
        return True if host in LOOPBACK else original(self, cookie, request)

    http.cookiejar.DefaultCookiePolicy.return_ok_secure = return_ok_secure
