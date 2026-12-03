"""Movement engine for Transporter Desktop.

Owns the simulation state machine and the background worker that feeds
positions to the phone once a second:

- teleport: one fixed point, session stays open until Stop.
- joystick: hold a bearing; every tick moves speed x 1s in that direction.
- route: multi-spot waypoints stepped through at the chosen speed.
- gpx: same as route, points parsed from a GPX file.

Stop always clears the simulated location on the phone and closes the
session, so the phone goes back to its real GPS.

teleport_and_release is the exception: it sets one point, then closes
the session WITHOUT clearing, so the phone may keep the simulated
point after the desktop lets go. That is the persistence test — how
long the fake spot holds is up to iOS, and the user watches Maps to
find out. Restarting the phone always clears it.
"""

from __future__ import annotations

import threading
import time
from typing import Callable, Optional

from .device import DeviceSession, connect_checks
from .errors import TransporterError
from .geo import (
    SPEEDS_MPS,
    destination_point,
    haversine_m,
    step_along_route,
    total_route_m,
    validate_point,
)
from .gpx import parse_gpx


class Engine:
    """One engine per app process. All public methods are thread-safe."""

    def __init__(self, session_factory: Callable = DeviceSession) -> None:
        self._session_factory = session_factory
        self._lock = threading.Lock()
        self._worker: Optional[threading.Thread] = None
        self._stop_worker = threading.Event()
        self._session: Optional[DeviceSession] = None
        self._state = {
            "simulating": False,
            "mode": None,  # teleport | joystick | route | gpx
            "device_udid": None,
            "device_name": None,
            "connection": None,
            "lat": None,
            "lon": None,
            "speed_key": "walk",
            "speed_mps": SPEEDS_MPS["walk"],
            "bearing": 0.0,
            "distance_m": 0.0,
            "elapsed_s": 0.0,
            "route": None,
            "route_index": 0,
            "route_total": 0,
            "released_at": None,  # epoch seconds of the last set & disconnect
            "error": None,
        }

    # -- state -------------------------------------------------------------

    def status(self) -> dict:
        with self._lock:
            return dict(self._state)

    def _set_state(self, **kwargs) -> None:
        with self._lock:
            self._state.update(kwargs)

    # -- connection ----------------------------------------------------------

    def connect(self, udid: str) -> dict:
        """Run Step-1 checks for a phone. Returns the device info dict."""
        info = connect_checks(udid)
        self._set_state(
            device_udid=info.udid,
            device_name=info.name,
            connection=info.connection_type,
            error=None,
        )
        return {
            "udid": info.udid,
            "name": info.name,
            "ios_version": info.ios_version,
            "model": info.model,
            "connection": info.connection_type,
        }

    # -- simulation ----------------------------------------------------------

    def teleport(self, udid: str, lat, lon) -> dict:
        """Jump the phone to one fixed point and hold it there."""
        lat, lon = validate_point(lat, lon)
        # Teleport replaces any running route or joystick.
        self._stop_worker_thread()
        self._ensure_session(udid)
        assert self._session is not None
        self._session.set_sync(lat, lon)
        self._set_state(
            simulating=True,
            mode="teleport",
            lat=lat,
            lon=lon,
            distance_m=0.0,
            elapsed_s=0.0,
            route=None,
            error=None,
        )
        return self.status()

    def teleport_and_release(self, udid: str, lat, lon) -> dict:
        """Set one fixed point, then close the session WITHOUT clearing.

        This is the persistence test: does the phone keep the last
        simulated point after the desktop lets go, or does iOS discard
        it? Unlike stop(), this NEVER calls clear_sync() — the sim is
        left on the phone and the session is simply closed. No worker
        thread runs; the engine holds no session afterwards.
        """
        lat, lon = validate_point(lat, lon)
        # Release replaces any running route or joystick.
        self._stop_worker_thread()
        self._ensure_session(udid)
        assert self._session is not None
        self._session.set_sync(lat, lon)
        session, self._session = self._session, None
        session.close_sync()  # tears down the channel; does NOT clear
        self._set_state(
            simulating=False,
            mode="released",
            lat=lat,
            lon=lon,
            distance_m=0.0,
            elapsed_s=0.0,
            route=None,
            released_at=time.time(),
            error=None,
        )
        return self.status()

    def teleport_current(self, lat, lon) -> dict:
        """Teleport using the phone connected in Step 1 (protocol endpoint)."""
        with self._lock:
            udid = self._state["device_udid"]
        if not udid:
            raise TransporterError(
                "no-device-connected",
                "No phone is connected yet.",
                "In Step 1, pick your iPhone and press Connect.",
            )
        return self.teleport(udid, lat, lon)

    def protocol_status(self) -> dict:
        """Status in the phone↔desktop protocol shape (see PROTOCOL.md)."""
        with self._lock:
            s = dict(self._state)
        current = None
        if s["simulating"] and s["lat"] is not None and s["lon"] is not None:
            current = {"latitude": s["lat"], "longitude": s["lon"]}
        return {"simulating": bool(s["simulating"]), "current": current}

    def start_joystick(self, udid: str, lat, lon, bearing: float = 0.0, speed_key: str = "walk") -> dict:
        lat, lon = validate_point(lat, lon)
        speed_mps = self._speed(speed_key)
        self._ensure_session(udid)
        self._stop_worker_thread()
        self._set_state(
            simulating=True,
            mode="joystick",
            lat=lat,
            lon=lon,
            bearing=float(bearing) % 360.0,
            speed_key=speed_key,
            speed_mps=speed_mps,
            distance_m=0.0,
            elapsed_s=0.0,
            error=None,
        )
        self._start_worker(self._joystick_loop)
        return self.status()

    def set_bearing(self, bearing: float) -> dict:
        self._set_state(bearing=float(bearing) % 360.0)
        return self.status()

    def set_speed(self, speed_key: str) -> dict:
        self._set_state(speed_key=speed_key, speed_mps=self._speed(speed_key))
        return self.status()

    def start_route(self, udid: str, points, speed_key: str = "walk", loop: bool = False) -> dict:
        """Walk the phone through a list of points, then hold at the end."""
        points = [validate_point(la, lo) for la, lo in points]
        if len(points) < 2:
            raise TransporterError(
                "route-too-short",
                "A route needs at least 2 points.",
                "Click at least two spots on the map first.",
            )
        return self._start_route_inner(udid, points, self._speed(speed_key), speed_key, loop)

    def start_route_mps(self, udid: str, points, speed_mps: float, loop: bool = False) -> dict:
        """Route at a numeric speed in metres per second (protocol endpoint)."""
        points = [validate_point(la, lo) for la, lo in points]
        if len(points) < 2:
            raise TransporterError(
                "route-too-short",
                "A route needs at least 2 points.",
                "Send at least two points.",
            )
        try:
            speed_mps = float(speed_mps)
        except (TypeError, ValueError):
            raise TransporterError(
                "bad-speed", "speed_mps must be a number.",
                "Walk is 1.4, Bike is 5.5, Drive is 13.9.",
            )
        if not 0 < speed_mps <= 100:
            raise TransporterError(
                "bad-speed", "speed_mps must be between 0 and 100.",
                "Walk is 1.4, Bike is 5.5, Drive is 13.9.",
            )
        return self._start_route_inner(udid, points, speed_mps, "custom", loop)

    def start_route_current_mps(self, points, speed_mps: float, loop: bool = False) -> dict:
        """Route at a numeric speed using the phone connected in Step 1."""
        with self._lock:
            udid = self._state["device_udid"]
        if not udid:
            raise TransporterError(
                "no-device-connected",
                "No phone is connected yet.",
                "In Step 1, pick your iPhone and press Connect.",
            )
        return self.start_route_mps(udid, points, speed_mps, loop)

    def _start_route_inner(self, udid, points, speed_mps, speed_key, loop) -> dict:
        self._ensure_session(udid)
        self._stop_worker_thread()
        steps = step_along_route(points, speed_mps, step_s=1.0)
        first = steps[0]
        assert self._session is not None
        self._session.set_sync(first[0], first[1])
        self._set_state(
            simulating=True,
            mode="route",
            lat=first[0],
            lon=first[1],
            speed_key=speed_key,
            speed_mps=speed_mps,
            distance_m=0.0,
            elapsed_s=0.0,
            route=[{"lat": la, "lon": lo} for la, lo in points],
            route_index=0,
            route_total=len(steps),
            error=None,
        )
        self._start_worker(self._route_loop, steps=steps, loop=loop)
        return self.status()

    def start_gpx(self, udid: str, gpx_text: str, speed_key: str = "walk") -> dict:
        points = parse_gpx(gpx_text)
        return self.start_route(udid, points, speed_key=speed_key)

    def stop(self) -> dict:
        """Stop the simulation: restore the phone's real GPS."""
        self._stop_worker_thread()
        session, self._session = self._session, None
        if session is not None:
            try:
                session.clear_sync()
            finally:
                session.close_sync()
        self._set_state(
            simulating=False,
            mode=None,
            route=None,
            error=None,
        )
        return self.status()

    # -- internals -----------------------------------------------------------

    def _speed(self, speed_key: str) -> float:
        if speed_key not in SPEEDS_MPS:
            raise TransporterError(
                "bad-speed",
                f"Unknown speed “{speed_key}”.",
                "Pick Walk, Bike, or Drive.",
            )
        return SPEEDS_MPS[speed_key]

    def _ensure_session(self, udid: str) -> None:
        """Open a session if none is open (or the device changed)."""
        if self._session is not None and self._session.is_open:
            if self._session.udid == udid:
                return
            self.stop()
        from .device import get_device_details

        info = get_device_details(udid)
        session = self._session_factory(udid, info.ios_major)
        session.open_sync()
        self._session = session
        self._set_state(
            device_udid=udid,
            device_name=info.name,
            connection=info.connection_type,
        )

    def _start_worker(self, fn, **kwargs) -> None:
        self._stop_worker.clear()
        self._worker = threading.Thread(
            target=fn, kwargs=kwargs, name="transporter-engine", daemon=True
        )
        self._worker.start()

    def _stop_worker_thread(self) -> None:
        self._stop_worker.set()
        worker, self._worker = self._worker, None
        if worker is not None and worker.is_alive():
            worker.join(timeout=5)

    def _tick(self, new_lat: float, new_lon: float) -> None:
        """One movement tick: push the new point to the phone, update state."""
        with self._lock:
            old_lat, old_lon = self._state["lat"], self._state["lon"]
            elapsed = self._state["elapsed_s"] + 1.0
        moved = 0.0
        if old_lat is not None and old_lon is not None:
            moved = haversine_m(old_lat, old_lon, new_lat, new_lon)
        session = self._session
        if session is not None:
            session.set_sync(new_lat, new_lon)
        with self._lock:
            self._state["lat"] = new_lat
            self._state["lon"] = new_lon
            self._state["distance_m"] = self._state["distance_m"] + moved
            self._state["elapsed_s"] = elapsed

    def _joystick_loop(self) -> None:
        # Wait a second before the first tick: the start point is what the
        # phone should hold until the joystick actually moves it.
        while not self._stop_worker.is_set():
            if self._stop_worker.wait(1.0):
                return
            with self._lock:
                lat, lon = self._state["lat"], self._state["lon"]
                bearing = self._state["bearing"]
                speed = self._state["speed_mps"]
            if lat is None or lon is None:
                return
            new_lat, new_lon = destination_point(lat, lon, bearing, speed * 1.0)
            try:
                self._tick(new_lat, new_lon)
            except TransporterError as exc:
                self._set_state(error=exc.to_dict(), simulating=False, mode=None)
                return

    def _route_loop(self, steps, loop: bool = False) -> None:
        idx = 1
        total = len(steps)
        # Wait a second before the first step: the start point is what the
        # phone should hold until the route actually moves it.
        while not self._stop_worker.is_set():
            if idx >= total:
                if loop:
                    idx = 0
                    continue
                # Route finished — hold the final point until Stop.
                self._set_state(mode="holding")
                return
            if self._stop_worker.wait(1.0):
                return
            lat, lon, _t = steps[idx]
            try:
                self._tick(lat, lon)
            except TransporterError as exc:
                self._set_state(error=exc.to_dict(), simulating=False, mode=None)
                return
            with self._lock:
                self._state["route_index"] = idx
            idx += 1

    def route_total_m(self, points) -> float:
        return total_route_m([validate_point(la, lo) for la, lo in points])
