"""scripts/demo_session.py: the fail-closed decisions (ADR 0029)."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "demo_session.py"
spec = importlib.util.spec_from_file_location("demo_session", SCRIPT)
demo = importlib.util.module_from_spec(spec)
spec.loader.exec_module(demo)


def test_the_demo_never_uses_the_main_project():
    assert demo.PROJECT == "novaflow-demo" and demo.ENV_FILE == ".env.demo"


@pytest.mark.parametrize("text, expected", [
    ("cloudflared version 2026.9.2 (built 2026-09-10)", (2026, 9, 2)),
    ("cloudflared version 2025.11.1", (2025, 11, 1)),
    ("garbage", None),
])
def test_version_parsing(text, expected):
    assert demo.parse_version(text) == expected


def test_old_versions_are_below_the_allowed_mail_minimum():
    assert (2026, 9, 1) < demo.MIN_CLOUDFLARED <= (2026, 9, 2)


@pytest.mark.parametrize("value, ok", [
    ("recruiter@example.com", True), ("a.b+c@sub.example.co.in", True),
    ("*@example.com", False), ("example.com", False), ("a@b", False), ("a@b.com,c@d.com", False),
    ("", False),
])
def test_only_exact_email_addresses_are_accepted(value, ok):
    assert demo.valid_email(value) is ok


def test_the_tunnel_hostname_is_read_from_cloudflared_output():
    line = "INF |  https://brave-owl-1234.trycloudflare.com  |"
    assert demo.tunnel_hostname(line) == "https://brave-owl-1234.trycloudflare.com"
    assert demo.tunnel_hostname("https://evil.example.com") is None


@pytest.mark.parametrize("status, body, state", [
    (200, "<title>NovaFlow</title>", "open"),          # the app answered anonymously
    (200, '<div id="__next">', "open"),
    (302, "", "closed"),                                # redirected to the email gate
    (403, "Forbidden", "closed"),
    (200, "<html>Cloudflare Access sign in</html>", "closed"),
    (502, "Bad gateway", "unknown"),                    # not serving yet: retry
    (530, "", "unknown"),
])
def test_the_gate_check_classifies_responses(status, body, state):
    assert demo.gate_state(status, body) == state


def test_only_the_loopback_proxy_may_be_published():
    ok = [{"Service": "proxy", "Publishers": [{"URL": "127.0.0.1", "PublishedPort": 8080}]},
          {"Service": "api", "Publishers": [{"URL": "", "PublishedPort": 0, "TargetPort": 8000}]}]
    assert demo.exposed_ports(ok) == []
    leaked = ok + [{"Service": "mongo", "Publishers": [{"URL": "0.0.0.0", "PublishedPort": 27017}]},
                   {"Service": "proxy", "Publishers": [{"URL": "0.0.0.0", "PublishedPort": 8080}]}]
    assert demo.exposed_ports(leaked) == ["mongo 0.0.0.0:27017", "proxy 0.0.0.0:8080"]


def test_a_remote_session_is_refused_without_every_safeguard(monkeypatch, capsys):
    monkeypatch.setattr(demo, "bring_up", lambda *a, **k: pytest.fail("must refuse before starting"))
    monkeypatch.setattr(demo, "cloudflared_binary", lambda: "cloudflared")
    assert demo.main(["start", "--allow-email", "a@example.com"]) == 1          # no --confirm-public
    assert demo.main(["start", "--confirm-public"]) == 1                        # no email
    assert demo.main(["start", "--confirm-public", "--allow-email", "*@x.com"]) == 1
    assert demo.main(["start", "--confirm-public", "--allow-email", "a@example.com", "--hours", "24"]) == 1
    assert capsys.readouterr().err.count("REFUSED") == 4


def test_a_missing_cloudflared_refuses_instead_of_falling_back(monkeypatch):
    monkeypatch.setattr(demo.shutil, "which", lambda name: None)
    with pytest.raises(demo.DemoError, match="not installed"):
        demo.cloudflared_binary()


def test_a_cloudflared_without_allowed_mail_is_refused(monkeypatch):
    monkeypatch.setattr(demo.shutil, "which", lambda name: "cloudflared")

    class Done:
        def __init__(self, out):
            self.stdout, self.stderr = out, ""

    outputs = iter([Done("cloudflared version 2026.10.0"), Done("--url value  --hello-world")])
    monkeypatch.setattr(demo.subprocess, "run", lambda *a, **k: next(outputs))
    with pytest.raises(demo.DemoError, match="allowed-mail"):
        demo.cloudflared_binary()
