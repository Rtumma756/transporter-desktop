"""GPX parsing and building for Transporter Desktop.

Only the parts of GPX we need: track points (`<trkpt>`) and waypoints
(`<wpt>`), each with lat/lon attributes. Everything else is ignored.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET

GPX_NS = "http://www.topografix.com/GPX/1/1"


def parse_gpx(text: str) -> list[tuple[float, float]]:
    """Parse GPX text and return [(lat, lon), ...] in file order.

    Track points come first, then standalone waypoints. Raises ValueError
    on bad XML or when no points are found.
    """
    try:
        root = ET.fromstring(text)
    except ET.ParseError as exc:
        raise ValueError(f"Not a valid GPX file: {exc}")

    points: list[tuple[float, float]] = []

    def _collect(tag: str) -> None:
        for el in root.iter():
            local = el.tag.rsplit("}", 1)[-1]
            if local != tag:
                continue
            try:
                lat = float(el.attrib["lat"])
                lon = float(el.attrib["lon"])
            except (KeyError, ValueError):
                continue
            if -90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0:
                points.append((lat, lon))

    _collect("trkpt")
    if not points:
        _collect("wpt")
    if not points:
        raise ValueError("GPX file has no track points or waypoints")
    return points


def build_gpx(points: list[tuple[float, float]], name: str = "Transporter route") -> str:
    """Build a minimal GPX track from [(lat, lon), ...]."""
    if len(points) < 2:
        raise ValueError("A GPX route needs at least 2 points")
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<gpx version="1.1" creator="Transporter Desktop" xmlns="{GPX_NS}">',
        f"  <trk><name>{_escape(name)}</name><trkseg>",
    ]
    for lat, lon in points:
        lines.append(f'    <trkpt lat="{lat:.6f}" lon="{lon:.6f}" />')
    lines.append("  </trkseg></trk>")
    lines.append("</gpx>")
    return "\n".join(lines) + "\n"


def _escape(text: str) -> str:
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )
