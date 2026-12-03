"""Unit tests for transporter.geo — pure math, no device needed."""

import math
import unittest

from transporter.geo import (
    SPEEDS_MPS,
    bearing_deg,
    destination_point,
    haversine_m,
    interpolate,
    step_along_route,
    total_route_m,
    validate_lat,
    validate_lon,
    validate_point,
)


class TestValidation(unittest.TestCase):
    def test_valid_point(self):
        self.assertEqual(validate_point(43.65, -79.38), (43.65, -79.38))

    def test_lat_out_of_range(self):
        with self.assertRaises(ValueError):
            validate_lat(91)

    def test_lon_out_of_range(self):
        with self.assertRaises(ValueError):
            validate_lon(-181)

    def test_non_numeric(self):
        with self.assertRaises(ValueError):
            validate_point("abc", 0)


class TestHaversine(unittest.TestCase):
    def test_same_point_is_zero(self):
        self.assertEqual(haversine_m(43.65, -79.38, 43.65, -79.38), 0.0)

    def test_known_distance(self):
        # CN Tower (43.6426, -79.3871) to Toronto City Hall (43.6532, -79.3832)
        # is about 1.2 km as the crow flies.
        d = haversine_m(43.6426, -79.3871, 43.6532, -79.3832)
        self.assertGreater(d, 1000)
        self.assertLess(d, 1400)

    def test_one_degree_latitude(self):
        # One degree of latitude is ~111.2 km everywhere.
        d = haversine_m(0, 0, 1, 0)
        self.assertAlmostEqual(d, 111195, delta=200)


class TestBearingAndDestination(unittest.TestCase):
    def test_bearing_north(self):
        self.assertAlmostEqual(bearing_deg(0, 0, 1, 0), 0.0, places=5)

    def test_bearing_east(self):
        self.assertAlmostEqual(bearing_deg(0, 0, 0, 1), 90.0, places=5)

    def test_destination_round_trip(self):
        lat, lon = destination_point(43.65, -79.38, 45.0, 1000.0)
        back = haversine_m(43.65, -79.38, lat, lon)
        self.assertAlmostEqual(back, 1000.0, delta=1.0)
        self.assertAlmostEqual(bearing_deg(43.65, -79.38, lat, lon), 45.0, delta=0.5)

    def test_destination_wraps_longitude(self):
        lat, lon = destination_point(0, 179.999, 90.0, 50000)
        self.assertLessEqual(lon, 180.0)
        self.assertGreaterEqual(lon, -180.0)


class TestRouteStepping(unittest.TestCase):
    def test_steps_cover_route(self):
        points = [(43.65, -79.38), (43.66, -79.38)]  # ~1112 m north
        steps = step_along_route(points, SPEEDS_MPS["walk"], step_s=1.0)
        self.assertEqual(steps[0][:2], points[0])
        self.assertEqual(steps[-1][:2], points[1])
        # Walking 1.4 m/s: ~794 one-second steps.
        self.assertGreater(len(steps), 700)
        self.assertLess(len(steps), 900)
        # Elapsed time rises by exactly 1s per step.
        self.assertEqual([s[2] for s in steps[:3]], [0.0, 1.0, 2.0])

    def test_steps_at_drive_speed_are_fewer(self):
        points = [(43.65, -79.38), (43.66, -79.38)]
        walk = step_along_route(points, SPEEDS_MPS["walk"])
        drive = step_along_route(points, SPEEDS_MPS["drive"])
        self.assertLess(len(drive), len(walk))

    def test_route_needs_two_points(self):
        with self.assertRaises(ValueError):
            step_along_route([(43.65, -79.38)], 1.4)

    def test_total_route(self):
        points = [(0, 0), (0, 1), (1, 1)]
        total = total_route_m(points)
        self.assertAlmostEqual(total, 2 * 111195, delta=500)

    def test_interpolate(self):
        self.assertEqual(interpolate(0, 0, 10, 20, 0.5), (5.0, 10.0))
        self.assertEqual(interpolate(0, 0, 10, 20, 0.0), (0.0, 0.0))
        self.assertEqual(interpolate(0, 0, 10, 20, 1.0), (10.0, 20.0))


if __name__ == "__main__":
    unittest.main()
