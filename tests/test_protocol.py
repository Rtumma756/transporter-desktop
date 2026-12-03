"""Unit tests for the phone<->desktop protocol (GET /status, POST
/teleport, /route, /stop) and Bonjour advertisement."""

import json
import sys
import types
import unittest
import urllib.error
import urllib.request
from unittest import mock

import transporter.server as server_module
from transporter.engine import Engine

from test_server import FakeSession, ServerTestCase


class ProtocolTestCase(ServerTestCase):
    def setUp(self):
        super().setUp()
        # Pretend a phone was connected in Step 1.
        self.engine._set_state(device_udid="UDID1")

    def _post_protocol(self, path, payload):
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

    def test_status_shape(self):
        status, body = self._get("/status")
        self.assertEqual(status, 200)
        data = json.loads(body)
        self.assertEqual(data["status"], "ok")
        self.assertEqual(data["app"], "Transporter Desktop")
        self.assertEqual(data["version"], "0.1.0")
        self.assertFalse(data["simulating"])
        self.assertIsNone(data["current"])

    def test_teleport_ok(self):
        status, data = self._post_protocol(
            "/teleport", {"latitude": 43.6426, "longitude": -79.3871}
        )
        self.assertEqual(status, 200)
        self.assertTrue(data["simulating"])
        self.assertEqual(
            data["current"], {"latitude": 43.6426, "longitude": -79.3871}
        )
        self.assertEqual(self.sessions[0].sets, [(43.6426, -79.3871)])

    def test_teleport_no_device(self):
        self.engine._set_state(device_udid=None)
        status, data = self._post_protocol(
            "/teleport", {"latitude": 43.6426, "longitude": -79.3871}
        )
        self.assertEqual(status, 400)
        self.assertIn("error", data)
        self.assertIsInstance(data["error"], str)
        self.assertIn("No phone", data["error"])

    def test_teleport_bad_coords(self):
        status, data = self._post_protocol(
            "/teleport", {"latitude": 200, "longitude": 0}
        )
        self.assertEqual(status, 400)
        self.assertIn("error", data)

    def test_route_ok(self):
        status, data = self._post_protocol(
            "/route",
            {
                "points": [
                    {"latitude": 43.6426, "longitude": -79.3871},
                    {"latitude": 43.6532, "longitude": -79.3832},
                ],
                "speed_mps": 1.4,
                "loop": False,
            },
        )
        self.assertEqual(status, 200)
        self.assertTrue(data["simulating"])
        self.assertEqual(
            data["current"], {"latitude": 43.6426, "longitude": -79.3871}
        )

    def test_route_too_short(self):
        status, data = self._post_protocol(
            "/route",
            {"points": [{"latitude": 43.6426, "longitude": -79.3871}]},
        )
        self.assertEqual(status, 400)
        self.assertIn("error", data)

    def test_route_bad_speed(self):
        status, data = self._post_protocol(
            "/route",
            {
                "points": [
                    {"latitude": 43.6426, "longitude": -79.3871},
                    {"latitude": 43.6532, "longitude": -79.3832},
                ],
                "speed_mps": -5,
            },
        )
        self.assertEqual(status, 400)
        self.assertIn("error", data)

    def test_stop_restores(self):
        self._post_protocol("/teleport", {"latitude": 1.0, "longitude": 2.0})
        status, data = self._post_protocol("/stop", {})
        self.assertEqual(status, 200)
        self.assertFalse(data["simulating"])
        self.assertIsNone(data["current"])
        self.assertEqual(self.sessions[0].clears, 1)

    def test_stop_when_idle_is_ok(self):
        status, data = self._post_protocol("/stop", {})
        self.assertEqual(status, 200)
        self.assertFalse(data["simulating"])


class TeleportReplacesRouteTestCase(unittest.TestCase):
    def test_teleport_stops_route_worker(self):
        import transporter.device as device_module

        orig = device_module.get_device_details
        device_module.get_device_details = lambda udid: device_module.DeviceInfo(
            udid=udid, connection_type="USB", name="Test iPhone", ios_version="18.0"
        )
        try:
            engine = Engine(session_factory=lambda u, m: FakeSession(u, m))
            engine.start_route(
                "UDID1",
                [(43.6426, -79.3871), (43.6532, -79.3832)],
                speed_key="drive",
            )
            self.assertEqual(engine.status()["mode"], "route")
            engine.teleport("UDID1", 43.65, -79.38)
            self.assertEqual(engine.status()["mode"], "teleport")
            self.assertEqual(
                (engine.status()["lat"], engine.status()["lon"]),
                (43.65, -79.38),
            )
            engine.stop()
        finally:
            device_module.get_device_details = orig


class BonjourTestCase(unittest.TestCase):
    def test_advertise_registers_transporter_service(self):
        calls = {}

        class FakeServiceInfo:
            def __init__(self, type_, name, addresses=None, port=None, properties=None):
                calls["type"] = type_
                calls["name"] = name
                calls["addresses"] = addresses
                calls["port"] = port

        class FakeZeroconf:
            def __init__(self):
                calls["created"] = True

            def register_service(self, info):
                calls["registered"] = True

            def unregister_all_services(self):
                pass

            def close(self):
                pass

        fake = types.ModuleType("zeroconf")
        fake.ServiceInfo = FakeServiceInfo
        fake.Zeroconf = FakeZeroconf
        with mock.patch.dict(sys.modules, {"zeroconf": fake}):
            with mock.patch.object(server_module, "lan_ip", return_value="192.168.1.10"):
                zc = server_module.advertise_bonjour(8471)
        self.assertIsNotNone(zc)
        self.assertEqual(calls["type"], "_transporter._tcp.local.")
        self.assertEqual(calls["port"], 8471)
        self.assertTrue(calls["registered"])
        self.assertEqual(calls["addresses"], [b"\xc0\xa8\x01\x0a"])

    def test_advertise_without_zeroconf_returns_none(self):
        with mock.patch.dict(sys.modules, {"zeroconf": None}):
            # ImportError path: remove any real zeroconf from sys.modules.
            sys.modules.pop("zeroconf", None)
            import builtins

            real_import = builtins.__import__

            def fake_import(name, *args, **kwargs):
                if name == "zeroconf":
                    raise ImportError("No module named zeroconf")
                return real_import(name, *args, **kwargs)

            with mock.patch.object(builtins, "__import__", side_effect=fake_import):
                zc = server_module.advertise_bonjour(8471)
        self.assertIsNone(zc)


if __name__ == "__main__":
    unittest.main()
