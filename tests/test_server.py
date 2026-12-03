"""Unit tests for transporter.server — HTTP API with a stubbed engine."""

import json
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from unittest import mock

import transporter.device as device_module
from transporter.engine import Engine
from transporter.errors import TransporterError
from transporter.server import TransporterServer


class FakeSession:
    def __init__(self, udid, ios_major):
        self.udid = udid
        self.ios_major = ios_major
        self.is_open = False
        self.sets = []
        self.clears = 0

    def open_sync(self, timeout=90.0):
        self.is_open = True

    def set_sync(self, lat, lon, timeout=30.0):
        self.sets.append((lat, lon))

    def clear_sync(self, timeout=30.0):
        self.clears += 1

    def close_sync(self, timeout=30.0):
        self.is_open = False


class ServerTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old_home = os.environ.get("HOME")
        os.environ["HOME"] = self.tmp.name
        self.sessions = []
        self.engine = Engine(session_factory=self._factory)
        self._orig_details = device_module.get_device_details
        device_module.get_device_details = lambda udid: device_module.DeviceInfo(
            udid=udid, connection_type="USB", name="Test iPhone", ios_version="18.0"
        )
        self.server = TransporterServer(("127.0.0.1", 0), self.engine)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        try:
            self.engine.stop()
        except Exception:
            pass
        self.server.shutdown()
        self.server.server_close()
        device_module.get_device_details = self._orig_details
        if self.old_home is None:
            os.environ.pop("HOME", None)
        else:
            os.environ["HOME"] = self.old_home
        self.tmp.cleanup()

    def _factory(self, udid, ios_major):
        session = FakeSession(udid, ios_major)
        self.sessions.append(session)
        return session

    def _url(self, path):
        return f"http://127.0.0.1:{self.port}{path}"

    def _get(self, path):
        with urllib.request.urlopen(self._url(path), timeout=10) as resp:
            return resp.status, resp.read()

    def _post(self, path, payload):
        req = urllib.request.Request(
            self._url(path),
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                return resp.status, json.loads(resp.read())
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read())

    # -- tests ---------------------------------------------------------------

    def test_index_serves_ui(self):
        status, body = self._get("/")
        self.assertEqual(status, 200)
        self.assertIn(b"Transporter Desktop", body)
        self.assertIn(b"Step 1", body)
        self.assertIn(b"Step 2", body)
        self.assertIn(b"Step 3", body)
        self.assertIn(b"Set &amp; disconnect", body)

    def test_status_idle(self):
        status, body = self._get("/api/status")
        self.assertEqual(status, 200)
        data = json.loads(body)
        self.assertTrue(data["ok"])
        self.assertFalse(data["status"]["simulating"])

    def test_teleport_bad_coords_rejected(self):
        status, data = self._post(
            "/api/teleport", {"udid": "UDID1", "lat": 200, "lon": 0}
        )
        self.assertEqual(status, 400)
        self.assertFalse(data["ok"])
        self.assertIn("error", data)

    def test_teleport_ok(self):
        status, data = self._post(
            "/api/teleport", {"udid": "UDID1", "lat": 43.6426, "lon": -79.3871}
        )
        self.assertEqual(status, 200)
        self.assertTrue(data["ok"])
        self.assertTrue(data["status"]["simulating"])
        self.assertEqual(self.sessions[0].sets, [(43.6426, -79.3871)])

    def test_stop_restores(self):
        self._post("/api/teleport", {"udid": "UDID1", "lat": 1.0, "lon": 2.0})
        status, data = self._post("/api/stop", {})
        self.assertEqual(status, 200)
        self.assertFalse(data["status"]["simulating"])
        self.assertEqual(self.sessions[0].clears, 1)

    def test_teleport_and_release_never_clears(self):
        status, data = self._post(
            "/api/teleport-and-release",
            {"udid": "UDID1", "lat": 43.6426, "lon": -79.3871},
        )
        self.assertEqual(status, 200)
        self.assertTrue(data["ok"])
        self.assertFalse(data["status"]["simulating"])
        self.assertEqual(data["status"]["mode"], "released")
        self.assertIsNotNone(data["status"]["released_at"])
        session = self.sessions[0]
        self.assertEqual(session.sets, [(43.6426, -79.3871)])
        self.assertEqual(session.clears, 0)
        self.assertFalse(session.is_open)

    def test_teleport_and_release_bad_coords_rejected(self):
        status, data = self._post(
            "/api/teleport-and-release", {"udid": "UDID1", "lat": 200, "lon": 0}
        )
        self.assertEqual(status, 400)
        self.assertFalse(data["ok"])

    def test_devices_uses_list(self):
        with mock.patch.object(
            device_module,
            "list_devices",
            return_value=[
                device_module.DeviceInfo(udid="ABC", connection_type="USB")
            ],
        ):
            status, body = self._get("/api/devices")
        data = json.loads(body)
        self.assertEqual(status, 200)
        self.assertEqual(data["devices"][0]["udid"], "ABC")

    def test_spots_crud(self):
        status, data = self._post(
            "/api/spots", {"name": "Home", "lat": 43.65, "lon": -79.38}
        )
        self.assertEqual(status, 200)
        status, body = self._get("/api/spots")
        spots = json.loads(body)["spots"]
        self.assertEqual(len(spots), 1)
        self.assertEqual(spots[0]["name"], "Home")
        req = urllib.request.Request(
            self._url("/api/spots?name=Home"), method="DELETE"
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read())
        self.assertEqual(data["spots"], [])

    def test_geocode_empty_query(self):
        try:
            self._get("/api/geocode?q=")
            self.fail("expected HTTPError")
        except urllib.error.HTTPError as exc:
            self.assertEqual(exc.code, 400)

    def test_unknown_route_404(self):
        try:
            self._get("/api/nope")
            self.fail("expected HTTPError")
        except urllib.error.HTTPError as exc:
            self.assertEqual(exc.code, 404)


if __name__ == "__main__":
    unittest.main()
