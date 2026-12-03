"""Saved spots and settings for Transporter Desktop.

Stored as plain JSON in the per-user app-data folder:
- macOS:   ~/Library/Application Support/Transporter/
- Windows: %APPDATA%/Transporter/
- Linux:   ~/.local/share/transporter/
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

APP_NAME = "Transporter"


def data_dir() -> Path:
    """Per-user folder for spots, routes and settings."""
    if sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support" / APP_NAME
    elif sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming")) / APP_NAME
    else:
        base = Path(
            os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")
        ) / APP_NAME.lower()
    base.mkdir(parents=True, exist_ok=True)
    return base


def spots_path() -> Path:
    return data_dir() / "spots.json"


def load_spots() -> list[dict]:
    """Saved spots: [{"name": str, "lat": float, "lon": float}, ...]."""
    path = spots_path()
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return []
    if not isinstance(data, list):
        return []
    spots = []
    for item in data:
        try:
            spots.append(
                {
                    "name": str(item["name"]),
                    "lat": float(item["lat"]),
                    "lon": float(item["lon"]),
                }
            )
        except (KeyError, TypeError, ValueError):
            continue
    return spots


def save_spots(spots: list[dict]) -> None:
    spots_path().write_text(
        json.dumps(spots, indent=2, ensure_ascii=False), encoding="utf-8"
    )


def add_spot(name: str, lat: float, lon: float) -> list[dict]:
    """Add (or replace by name) a saved spot and persist it."""
    from .geo import validate_point

    lat, lon = validate_point(lat, lon)
    spots = [s for s in load_spots() if s["name"] != name]
    spots.append({"name": name, "lat": lat, "lon": lon})
    save_spots(spots)
    return spots


def delete_spot(name: str) -> list[dict]:
    spots = [s for s in load_spots() if s["name"] != name]
    save_spots(spots)
    return spots
