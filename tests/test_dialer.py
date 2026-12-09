"""The SiftStack dialer in the repo's test run (zero network).

The full suite is src/dialer/selftest.py; it runs in its own process here because it refuses the network
for the whole interpreter, which must not leak into the other tests. The real-browser checks
(python -m dialer.ui_check, python -m dialer.ext_check) need Playwright's Chromium and stay manual.
"""
from __future__ import annotations

import importlib.util
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
EXT = ROOT / "extensions" / "sift-dialer"


def test_dialer_selftest_passes():
    # The dialer's packages are an optional install (deploy/requirements-dialer.txt). Without them its suite
    # cannot run, which is a reason to skip, not a failure: the issue fixer's box gates every fix on this test
    # folder and never installed them (found 2026-12-09), and neither does a new install that has no dialer.
    missing = [m for m in ("twilio", "phonenumbers") if importlib.util.find_spec(m) is None]
    if missing:
        pytest.skip("the dialer's packages are not installed (%s): pip install -r deploy/requirements-dialer.txt"
                    % ", ".join(missing))
    p = subprocess.run([sys.executable, "-m", "dialer.selftest"], cwd=ROOT / "src", capture_output=True, text=True,
                       timeout=600)
    tail = (p.stdout or "").strip().splitlines()[-12:]
    assert p.returncode == 0, "\n".join(tail) + "\n" + (p.stderr or "")[-2000:]
    assert any(" passed" in line for line in tail)


def test_extension_manifest():
    m = json.loads((EXT / "manifest.json").read_text(encoding="utf-8"))
    assert m["manifest_version"] == 3
    assert "tabs" not in m["permissions"], "host permissions cover the two sites; tabs would add a history warning"
    assert set(m["permissions"]) <= {"storage", "scripting"}
    for cs in m["content_scripts"]:
        for f in cs["js"]:
            assert (EXT / f).exists(), f
    for size, path in m["icons"].items():
        assert (EXT / path).exists(), path


def test_extension_reaches_no_dialer_it_was_not_given():
    """Every install runs its own dialer, so a built-in address would be somebody else's: every number a
    caller clicked would go there. Only DataSift and this computer's own test addresses are built in; the
    person's dialer is granted when they save its address in the settings."""
    m = json.loads((EXT / "manifest.json").read_text(encoding="utf-8"))
    assert set(m["host_permissions"]) == {"https://app.reisift.io/*", "http://127.0.0.1/*", "http://localhost/*"}
    for cs in m["content_scripts"]:
        for pattern in cs["matches"]:
            assert pattern.startswith(("https://app.reisift.io/", "http://127.0.0.1/", "http://localhost/")), pattern
    for name in ("background.js", "options.js", "sift.js", "bridge.js"):
        hosts = set(re.findall(r"https?://[a-z0-9.-]+", (EXT / name).read_text(encoding="utf-8")))
        assert hosts <= {"https://app.reisift.io", "http://127.0.0.1", "http://localhost",
                         "https://yourcompany-dialer.fly.dev"}, (name, hosts)


def test_every_install_names_its_own_dialer_app():
    sys.path.insert(0, str(ROOT / "deploy"))
    import dialer_up as U
    assert U.resolve_app("", {})[1]                                       # no name: ask, never guess
    assert U.resolve_app("", {"DIALER_FLY_APP": "smith-dialer"}) == ("smith-dialer", "")
    assert U.resolve_app("Acme-Dialer", {"DIALER_FLY_APP": "x-dialer"}) == ("acme-dialer", "")
    assert U.resolve_app("a b", {})[1] and U.resolve_app("-bad-", {})[1]
    src = (ROOT / "deploy" / "dialer_up.py").read_text(encoding="utf-8")
    assert "siftstack.fly.dev" not in src, "a new dialer must never point at another install's texting app"
    toml = (ROOT / "fly.dialer.toml").read_text(encoding="utf-8")
    assert "DIALER_PUBLIC_URL =" not in toml, "the address comes from the app's own name on Fly, never the shared file"


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_scripts_parse():
    files = sorted(EXT.glob("*.js")) + sorted((ROOT / "src" / "dialer" / "static").glob("*.js"))
    assert files
    for f in files:
        p = subprocess.run(["node", "--check", str(f)], capture_output=True, text=True, timeout=60)
        assert p.returncode == 0, "%s: %s" % (f.name, p.stderr)


def test_no_dashes_in_shipped_files():
    bad = []
    for root in (EXT, ROOT / "src" / "dialer"):
        for f in root.rglob("*"):
            if f.is_dir() or "vendor" in f.parts or f.suffix not in (".py", ".js", ".html", ".css", ".json", ".md"):
                continue
            t = f.read_text(encoding="utf-8")
            if chr(0x2014) in t or chr(0x2013) in t:
                bad.append(str(f.relative_to(ROOT)))
    assert not bad, bad
