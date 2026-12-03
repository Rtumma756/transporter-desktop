"""Unit tests for transporter.engine — movement with a fake session."""

import threading
import time
import unittest
from unittest import mock

import transporter.device as device_module
from transporter.engine import Engine
from transporter.errors import TransporterError


class FakeSession:
    """Records what the engine asks the phone to do."""

    def __init__(self, udid, ios_major):
        self.udid = udid
        self.ios_major = ios_major
        self.is_open = False
        self.sets = []
        self.clears = 0
        self.closes = 0

    def open_sync(self, timeout=90.0):
        self.is_open = True

    def set_sync(self, lat, lon, timeout=30.0):
        if not self.is_open:
            raise TransporterError("session-failed", "not open", "")
        self.sets.append((lat, lon))

    def clear_sync(self, timeout=30.0):
        self.clears += 1

    def close_sync(self, timeout=30.0):
        self.closes += 1
        self.is_open = False


class EngineTestCase(unittest.TestCase):
    def setUp(self):
        self.created = []
        self.engine = Engine(session_factory=self._factory)
        self._orig_details = device_module.get_device_details
        device_module.get_device_details = lambda udid: device_module.DeviceInfo(
            udid=udid, connection_type="USB", name="Test iPhone", ios_version="18.0"
        )

    def tearDown(self):
        try:
            self.engine.stop()
        except Exception:
            pass
        device_module.get_device_details = self._orig_details

    def _factory(self, udid, ios_major):
        session = FakeSession(udid, ios_major)
        self.created.append(session)
        return session


class TestTeleport(EngineTestCase):
    def test_teleport_sets_once_and_holds(self):
        status = self.engine.teleport("UDID1", 43.6426, -79.3871)
        self.assertTrue(status["simulating"])
        self.assertEqual(status["mode"], "teleport")
        self.assertEqual((status["lat"], status["lon"]), (43.6426, -79.3871))
        self.assertEqual(self.created[0].sets, [(43.6426, -79.3871)])

    def test_teleport_validates_coords(self):
        with self.assertRaises(ValueError):
            self.engine.teleport("UDID1", 100, 0)

    def test_second_teleport_reuses_session(self):
        self.engine.teleport("UDID1", 1.0, 2.0)
        self.engine.teleport("UDID1", 3.0, 4.0)
        self.assertEqual(len(self.created), 1)
        self.assertEqual(self.created[0].sets, [(1.0, 2.0), (3.0, 4.0)])


class TestJoystick(EngineTestCase):
    def test_joystick_moves_north(self):
        self.engine.start_joystick("UDID1", 43.65, -79.38, bearing=0, speed_key="walk")
        time.sleep(2.5)
        self.engine.stop()
        sets = self.created[0].sets
        # First set is the start point (from start_joystick? no — joystick
        # only sets on ticks), plus at least one tick after ~1s.
        self.assertGreaterEqual(len(sets), 1)
        # Every tick moves north: latitude strictly increases.
        lats = [s[0] for s in sets]
        self.assertTrue(all(b > a for a, b in zip(lats, lats[1:])) or len(lats) == 1)
        self.assertGreater(lats[-1], 43.65)

    def test_set_bearing_changes_direction(self):
        self.engine.start_joystick("UDID1", 0.0, 0.0, bearing=0, speed_key="walk")
        self.engine.set_bearing(90)
        self.assertEqual(self.engine.status()["bearing"], 90.0)
        self.engine.stop()

    def test_bad_speed_rejected(self):
        with self.assertRaises(TransporterError):
            self.engine.start_joystick("UDID1", 0.0, 0.0, speed_key="rocket")


class TestRoute(EngineTestCase):
    def test_route_finishes_and_holds(self):
        # Two points ~22 m apart at drive speed: 2 steps, ~2 seconds.
        status = self.engine.start_route(
            "UDID1", [(43.65, -79.38), (43.6502, -79.38)], speed_key="drive"
        )
        self.assertTrue(status["simulating"])
        deadline = time.time() + 10
        while time.time() < deadline:
            if self.engine.status()["mode"] == "holding":
                break
            time.sleep(0.2)
        self.assertEqual(self.engine.status()["mode"], "holding")
        # Final set is the destination.
        self.assertAlmostEqual(self.created[0].sets[-1][0], 43.6502, places=5)
        self.engine.stop()

    def test_route_needs_two_points(self):
        with self.assertRaises(TransporterError):
            self.engine.start_route("UDID1", [(43.65, -79.38)], speed_key="walk")

    def test_stop_restores_real_location(self):
        self.engine.teleport("UDID1", 1.0, 2.0)
        self.engine.stop()
        session = self.created[0]
        self.assertEqual(session.clears, 1)
        self.assertEqual(session.closes, 1)
        self.assertFalse(self.engine.status()["simulating"])


class TestTeleportAndRelease(EngineTestCase):
    def test_release_sets_once_and_never_clears(self):
        before = time.time()
        status = self.engine.teleport_and_release("UDID1", 43.6426, -79.3871)
        session = self.created[0]
        self.assertEqual(session.sets, [(43.6426, -79.3871)])
        self.assertEqual(session.clears, 0)  # never cleared — the point stays
        self.assertEqual(session.closes, 1)
        self.assertFalse(session.is_open)
        self.assertFalse(status["simulating"])
        self.assertEqual(status["mode"], "released")
        self.assertEqual((status["lat"], status["lon"]), (43.6426, -79.3871))
        self.assertGreaterEqual(status["released_at"], before)
        self.assertLessEqual(status["released_at"], time.time())

    def test_release_validates_coords(self):
        with self.assertRaises(ValueError):
            self.engine.teleport_and_release("UDID1", 100, 0)
        self.assertEqual(len(self.created), 0)

    def test_stop_after_release_still_never_clears(self):
        self.engine.teleport_and_release("UDID1", 1.0, 2.0)
        self.engine.stop()  # no session left, so nothing to clear
        self.assertEqual(self.created[0].clears, 0)

    def test_teleport_after_release_opens_a_fresh_session(self):
        self.engine.teleport_and_release("UDID1", 1.0, 2.0)
        status = self.engine.teleport("UDID1", 3.0, 4.0)
        self.assertEqual(len(self.created), 2)
        self.assertTrue(status["simulating"])
        self.assertEqual(status["mode"], "teleport")
        self.assertEqual(self.created[1].sets, [(3.0, 4.0)])


class TestGpxRoute(EngineTestCase):
    def test_gpx_start(self):
        gpx = (
            '<?xml version="1.0"?><gpx version="1.1">'
            "<trk><trkseg>"
            '<trkpt lat="43.65" lon="-79.38"/>'
            '<trkpt lat="43.6502" lon="-79.38"/>'
            "</trkseg></trk></gpx>"
        )
        status = self.engine.start_gpx("UDID1", gpx, speed_key="drive")
        self.assertTrue(status["simulating"])
        self.assertEqual(status["mode"], "route")
        self.engine.stop()


if __name__ == "__main__":
    unittest.main()
