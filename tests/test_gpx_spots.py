"""Unit tests for transporter.gpx and transporter.spots."""

import json
import os
import tempfile
import unittest
from pathlib import Path

from transporter.gpx import build_gpx, parse_gpx

SAMPLE_GPX = """<?xml version="1.0" encoding="UTF-8"?>
<gpx version="1.1" creator="test" xmlns="http://www.topografix.com/GPX/1/1">
  <trk><name>Test walk</name><trkseg>
    <trkpt lat="43.642600" lon="-79.387100"><time>2026-12-02T10:00:00Z</time></trkpt>
    <trkpt lat="43.653200" lon="-79.383200"><time>2026-12-02T10:05:00Z</time></trkpt>
  </trkseg></trk>
  <wpt lat="43.700110" lon="-79.394500"><name>Extra</name></wpt>
</gpx>
"""


class TestGpx(unittest.TestCase):
    def test_parse_track_points(self):
        points = parse_gpx(SAMPLE_GPX)
        self.assertEqual(len(points), 2)
        self.assertEqual(points[0], (43.6426, -79.3871))
        self.assertEqual(points[1], (43.6532, -79.3832))

    def test_parse_waypoints_only(self):
        gpx = (
            '<?xml version="1.0"?><gpx version="1.1">'
            '<wpt lat="1.0" lon="2.0"/><wpt lat="3.0" lon="4.0"/></gpx>'
        )
        self.assertEqual(parse_gpx(gpx), [(1.0, 2.0), (3.0, 4.0)])

    def test_parse_bad_xml(self):
        with self.assertRaises(ValueError):
            parse_gpx("this is not xml")

    def test_parse_no_points(self):
        with self.assertRaises(ValueError):
            parse_gpx('<?xml version="1.0"?><gpx version="1.1"></gpx>')

    def test_build_round_trip(self):
        points = [(43.6426, -79.3871), (43.6532, -79.3832), (43.66, -79.38)]
        text = build_gpx(points, name="Round trip")
        self.assertEqual(parse_gpx(text), points)

    def test_build_needs_two_points(self):
        with self.assertRaises(ValueError):
            build_gpx([(1.0, 2.0)])


class TestSpots(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old_home = os.environ.get("HOME")
        os.environ["HOME"] = self.tmp.name
        import transporter.spots as spots

        self.spots = spots

    def tearDown(self):
        if self.old_home is None:
            os.environ.pop("HOME", None)
        else:
            os.environ["HOME"] = self.old_home
        self.tmp.cleanup()

    def test_add_and_load(self):
        self.spots.add_spot("Home", 43.65, -79.38)
        self.spots.add_spot("CN Tower", 43.6426, -79.3871)
        loaded = self.spots.load_spots()
        self.assertEqual(len(loaded), 2)
        self.assertEqual(loaded[0]["name"], "Home")

    def test_add_replaces_same_name(self):
        self.spots.add_spot("Home", 1.0, 2.0)
        self.spots.add_spot("Home", 3.0, 4.0)
        loaded = self.spots.load_spots()
        self.assertEqual(len(loaded), 1)
        self.assertEqual((loaded[0]["lat"], loaded[0]["lon"]), (3.0, 4.0))

    def test_delete(self):
        self.spots.add_spot("A", 1.0, 2.0)
        self.spots.add_spot("B", 3.0, 4.0)
        self.spots.delete_spot("A")
        self.assertEqual([s["name"] for s in self.spots.load_spots()], ["B"])

    def test_bad_json_returns_empty(self):
        self.spots.spots_path().write_text("not json{", encoding="utf-8")
        self.assertEqual(self.spots.load_spots(), [])

    def test_spot_file_is_json(self):
        self.spots.add_spot("X", 1.5, 2.5)
        data = json.loads(Path(self.spots.spots_path()).read_text())
        self.assertEqual(data[0]["name"], "X")


if __name__ == "__main__":
    unittest.main()
