"""Let scripted clients behave like browsers on http://localhost, and be invited.

Production mode marks the session cookie Secure. Browsers treat localhost as
a secure context and send Secure cookies to it over plain http; Python's
cookie jar does not, so a script verifying the demo profile locally would
lose its session. This mirrors the browser rule for loopback hosts ONLY.
It changes nothing for any other host and nothing on the server.
"""

from __future__ import annotations

import http.cookiejar
import subprocess
import sys
from pathlib import Path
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


def invitation(api_base: str, email: str) -> dict:
    """The demo profile is invite-only, so a script checking it on THIS machine
    issues itself an invitation the way an operator does. Nothing elsewhere."""
    if urlsplit(api_base).hostname not in LOOPBACK or not api_base.rstrip("/").endswith("/api"):
        return {}
    script = Path(__file__).with_name("demo_session.py")
    out = subprocess.run([sys.executable, str(script), "invite", email, "--token-only"],
                         capture_output=True, text=True, check=True)
    return {"invite": out.stdout.split()[-1]}
