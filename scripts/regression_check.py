#!/usr/bin/env python3
"""Transporter Desktop regression smoke check (QUALITY-BAR.md).

Boots the REAL HTTP server on 127.0.0.1 with a stub engine (no phone,
no pymobiledevice3) and checks the homepage and the key flows are
reachable. Run after every fix, alongside the unit suite:

    python -m unittest discover -s tests
    python scripts/regression_check.py

Exit code 0 = green. Anything else prints the failing check.
"""

import json
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import transporter.device as device_module  # noqa: E402
from transporter.engine import Engine  # noqa: E402
from transporter.server import TransporterServer  # noqa: E402


class FakeSession:
    def __init__(self, udid, ios_major):
        self.is_open = False

    def open_sync(self, timeout=90.0):
        self.is_open = True

    def set_sync(self, lat, lon, timeout=30.0):
        pass

    def clear_sync(self, timeout=30.0):
        pass

    def close_sync(self, timeout=30.0):
        self.is_open = False


CHECKS = []


def check(name, fn):
    try:
        fn()
    except Exception as exc:  # noqa: BLE001 - report, don't crash
        CHECKS.append((name, f"FAIL: {exc}"))
        print(f"[FAIL] {name}: {exc}")
    else:
        CHECKS.append((name, "ok"))
        print(f"[ok]   {name}")


def main():
    engine = Engine(session_factory=lambda u, v: FakeSession(u, v))
    orig = device_module.get_device_details
    device_module.get_device_details = lambda udid: device_module.DeviceInfo(
        udid=udid, connection_type="USB", name="Test iPhone", ios_version="18.0"
    )
    server = TransporterServer(("127.0.0.1", 0), engine)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{port}"

    def get(path):
        with urllib.request.urlopen(base + path, timeout=5) as resp:
            return resp.status, resp.read()

    def post(path, body):
        req = urllib.request.Request(
            base + path,
            data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                return resp.status, resp.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()

    try:
        def homepage():
            status, body = get("/")
            assert status == 200, f"HTTP {status}"
            assert b"Transporter Desktop" in body, "homepage missing title"
            assert b"Step 3" in body, "homepage missing Step 3"
            assert b"Set &amp; disconnect" in body or b"Set & disconnect" in body, \
                "homepage missing 'Set & disconnect' button"

        check("homepage serves (200, 3-step UI)", homepage)

        def protocol_status():
            status, body = get("/status")
            assert status == 200, f"HTTP {status}"
            data = json.loads(body)
            assert data["status"] == "ok", data
            assert data["app"] == "Transporter Desktop", data
            assert data["simulating"] is False, data

        check("GET /status returns status object, not simulating", protocol_status)

        def api_status():
            status, body = get("/api/status")
            assert status == 200, f"HTTP {status}"
            data = json.loads(body)
            assert data["ok"] is True, data
            assert data["status"]["simulating"] is False, data

        check("GET /api/status (web UI status)", api_status)

        def bad_teleport_rejected():
            status, body = post("/teleport", {"latitude": 999, "longitude": 0})
            assert status == 400, f"HTTP {status}, expected 400"
            assert "error" in json.loads(body), body

        check("POST /teleport rejects out-of-range coords (400)", bad_teleport_rejected)

        def stop_when_idle_ok():
            status, body = post("/stop", {})
            assert status == 200, f"HTTP {status}"
            data = json.loads(body)
            assert data["simulating"] is False, data

        check("POST /stop when idle returns 200, not simulating", stop_when_idle_ok)

        def teleport_needs_device():
            # No phone connected: must fail cleanly with a JSON error,
            # never a 500 or a hang.
            status, body = post("/teleport", {"latitude": 43.6426, "longitude": -79.3871})
            assert status == 400, f"HTTP {status}, expected 400 without a device"
            assert "error" in json.loads(body), body

        check("POST /teleport without a device fails cleanly (400, JSON error)",
              teleport_needs_device)

        def unknown_route_404():
            try:
                get("/no-such-route")
            except urllib.error.HTTPError as e:
                assert e.code == 404, f"HTTP {e.code}"
            else:
                raise AssertionError("unknown route did not 404")

        check("unknown route returns 404", unknown_route_404)
    finally:
        try:
            engine.stop()
        except Exception:
            pass
        server.shutdown()
        device_module.get_device_details = orig

    failed = [n for n, r in CHECKS if r != "ok"]
    print(f"\n{len(CHECKS) - len(failed)}/{len(CHECKS)} smoke checks passed.")
    if failed:
        print("Failing: " + ", ".join(failed))
        return 1
    print("Regression smoke check GREEN.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
