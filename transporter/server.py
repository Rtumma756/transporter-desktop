"""Local web UI + JSON API for Transporter Desktop.

Serves the UI and exposes /api/* for it, plus the phone<->desktop
protocol (GET /status, POST /teleport, /route, /stop) that the
Transporter iPhone companion app speaks over Wi-Fi.

Listens on 0.0.0.0 by default so a phone on the same Wi-Fi can reach
it, and advertises itself with Bonjour (_transporter._tcp) so the
companion app finds it without typing an address. Only run it on a
Wi-Fi network you trust — the v1 protocol has no auth.

The server never touches the phone directly; everything goes through
one shared Engine instance.
"""

from __future__ import annotations

import json
import socket
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import __version__
from .engine import Engine
from .errors import TransporterError
from .geo import validate_point
from .spots import add_spot, delete_spot, load_spots

WEB_DIR = Path(__file__).parent / "web"
DEFAULT_PORT = 8471
NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
USER_AGENT = "TransporterDesktop/0.1.0 (https://github.com/Rtumma756/transporter-desktop)"


class TransporterServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address, engine: Engine) -> None:
        self.engine = engine
        super().__init__(address, Handler)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    # -- helpers -------------------------------------------------------------

    def log_message(self, *args):  # keep the console quiet
        pass

    def _send_json(self, payload, status: int = 200) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_error(self, err: TransporterError, status: int = 400) -> None:
        self._send_json({"ok": False, "error": err.to_dict()}, status=status)

    # -- phone<->desktop protocol (see PROTOCOL.md) -------------------------

    def _protocol_status(self) -> dict:
        s = self.server.engine.protocol_status()
        return {
            "status": "ok",
            "app": "Transporter Desktop",
            "version": __version__,
            "simulating": s["simulating"],
            "current": s["current"],
        }

    def _send_protocol_error(self, exc: Exception) -> None:
        if isinstance(exc, TransporterError):
            message = exc.message
            status = 500 if exc.code == "server-error" else 400
        else:
            message = str(exc)
            status = 400
        self._send_json({"error": message}, status=status)

    def _protocol_get(self, path: str) -> bool:
        """Handle a protocol GET. Returns True if the path was handled."""
        if path != "/status":
            return False
        try:
            self._send_json(self._protocol_status())
        except Exception as exc:  # noqa: BLE001
            self._send_protocol_error(exc)
        return True

    def _protocol_post(self, path: str) -> bool:
        """Handle a protocol POST. Returns True if the path was handled."""
        if path not in ("/teleport", "/route", "/stop"):
            return False
        engine: Engine = self.server.engine
        try:
            body = self._read_json()
            if path == "/teleport":
                lat, lon = validate_point(body.get("latitude"), body.get("longitude"))
                engine.teleport_current(lat, lon)
            elif path == "/route":
                points = [
                    validate_point(pt.get("latitude"), pt.get("longitude"))
                    for pt in body.get("points") or []
                ]
                speed_mps = body.get("speed_mps", 1.4)
                loop = bool(body.get("loop"))
                engine.start_route_current_mps(points, speed_mps, loop)
            else:  # /stop
                engine.stop()
            self._send_json(self._protocol_status())
        except Exception as exc:  # noqa: BLE001
            self._send_protocol_error(exc)
        return True

    def _read_json(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            return {}
        try:
            return json.loads(self.rfile.read(length).decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            raise TransporterError(
                "bad-request", "That request wasn't valid JSON.", ""
            )

    def _serve_file(self, path: Path, content_type: str) -> None:
        try:
            data = path.read_bytes()
        except OSError:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    # -- routing ---------------------------------------------------------------

    def do_GET(self):  # noqa: N802
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        if self._protocol_get(path):
            return
        try:
            if path in ("/", "/index.html"):
                self._serve_file(WEB_DIR / "index.html", "text/html; charset=utf-8")
            elif path == "/api/status":
                self._send_json({"ok": True, "status": self.server.engine.status()})
            elif path == "/api/devices":
                from .device import list_devices

                devices = [
                    {"udid": d.udid, "connection": d.connection_type}
                    for d in list_devices()
                ]
                self._send_json({"ok": True, "devices": devices})
            elif path == "/api/spots":
                self._send_json({"ok": True, "spots": load_spots()})
            elif path == "/api/geocode":
                query = urllib.parse.parse_qs(parsed.query).get("q", [""])[0].strip()
                if not query:
                    raise TransporterError(
                        "bad-request", "Type a place to search for.", ""
                    )
                self._send_json({"ok": True, "results": geocode(query)})
            else:
                self.send_error(404)
        except TransporterError as exc:
            self._send_error(exc)
        except ValueError as exc:
            # Coordinate / input validation from the geo helpers.
            self._send_error(
                TransporterError(
                    "bad-request",
                    str(exc),
                    "Latitude must be -90 to 90, longitude -180 to 180.",
                ),
                status=400,
            )
        except Exception as exc:  # noqa: BLE001
            self._send_error(
                TransporterError("server-error", f"Something went wrong: {exc}", ""),
                status=500,
            )

    def do_POST(self):  # noqa: N802
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        if self._protocol_post(path):
            return
        engine: Engine = self.server.engine
        try:
            body = self._read_json()
            if path == "/api/connect":
                udid = str(body.get("udid") or "").strip()
                if not udid:
                    raise TransporterError(
                        "bad-request", "Pick a phone first.", ""
                    )
                info = engine.connect(udid)
                self._send_json({"ok": True, "device": info})
            elif path == "/api/teleport":
                udid = str(body.get("udid") or "")
                lat, lon = validate_point(body.get("lat"), body.get("lon"))
                self._send_json({"ok": True, "status": engine.teleport(udid, lat, lon)})
            elif path == "/api/teleport-and-release":
                udid = str(body.get("udid") or "")
                lat, lon = validate_point(body.get("lat"), body.get("lon"))
                self._send_json(
                    {"ok": True, "status": engine.teleport_and_release(udid, lat, lon)}
                )
            elif path == "/api/joystick/start":
                udid = str(body.get("udid") or "")
                lat, lon = validate_point(body.get("lat"), body.get("lon"))
                bearing = float(body.get("bearing") or 0)
                speed = str(body.get("speed") or "walk")
                self._send_json(
                    {
                        "ok": True,
                        "status": engine.start_joystick(udid, lat, lon, bearing, speed),
                    }
                )
            elif path == "/api/joystick/direction":
                bearing = float(body.get("bearing") or 0)
                self._send_json({"ok": True, "status": engine.set_bearing(bearing)})
            elif path == "/api/joystick/speed":
                speed = str(body.get("speed") or "walk")
                self._send_json({"ok": True, "status": engine.set_speed(speed)})
            elif path == "/api/route/start":
                udid = str(body.get("udid") or "")
                points = [
                    validate_point(p.get("lat"), p.get("lon"))
                    for p in body.get("points") or []
                ]
                speed = str(body.get("speed") or "walk")
                loop = bool(body.get("loop"))
                self._send_json(
                    {"ok": True, "status": engine.start_route(udid, points, speed, loop)}
                )
            elif path == "/api/gpx/start":
                udid = str(body.get("udid") or "")
                gpx_text = str(body.get("gpx") or "")
                speed = str(body.get("speed") or "walk")
                if not gpx_text.strip():
                    raise TransporterError(
                        "bad-request", "No GPX file was sent.", ""
                    )
                self._send_json(
                    {"ok": True, "status": engine.start_gpx(udid, gpx_text, speed)}
                )
            elif path == "/api/stop":
                self._send_json({"ok": True, "status": engine.stop()})
            elif path == "/api/spots":
                name = str(body.get("name") or "").strip()
                lat, lon = validate_point(body.get("lat"), body.get("lon"))
                if not name:
                    raise TransporterError("bad-request", "Give the spot a name.", "")
                self._send_json({"ok": True, "spots": add_spot(name, lat, lon)})
            elif path == "/api/reveal-developer-mode":
                from .device import reveal_developer_mode

                udid = str(body.get("udid") or "")
                reveal_developer_mode(udid)
                self._send_json({"ok": True})
            else:
                self.send_error(404)
        except TransporterError as exc:
            self._send_error(exc)
        except ValueError as exc:
            self._send_error(
                TransporterError(
                    "bad-request",
                    str(exc),
                    "Latitude must be -90 to 90, longitude -180 to 180.",
                ),
                status=400,
            )
        except Exception as exc:  # noqa: BLE001
            self._send_error(
                TransporterError("server-error", f"Something went wrong: {exc}", ""),
                status=500,
            )

    def do_DELETE(self):  # noqa: N802
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/api/spots":
            name = urllib.parse.parse_qs(parsed.query).get("name", [""])[0]
            self._send_json({"ok": True, "spots": delete_spot(name)})
        else:
            self.send_error(404)


def geocode(query: str) -> list[dict]:
    """Place search via OpenStreetMap Nominatim (needs internet)."""
    params = urllib.parse.urlencode(
        {"format": "json", "limit": 5, "q": query, "addressdetails": 0}
    )
    req = urllib.request.Request(
        f"{NOMINATIM_URL}?{params}", headers={"User-Agent": USER_AGENT}
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except Exception as exc:  # noqa: BLE001
        raise TransporterError(
            "geocode-failed",
            "Place search didn't answer.",
            f"Check the computer is online ({exc}). You can still type "
            "coordinates directly.",
        )
    results = []
    for item in data:
        try:
            results.append(
                {
                    "name": str(item.get("display_name", "")),
                    "lat": float(item["lat"]),
                    "lon": float(item["lon"]),
                }
            )
        except (KeyError, TypeError, ValueError):
            continue
    return results


def lan_ip() -> str | None:
    """This computer's LAN address (what the phone uses over Wi-Fi)."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
    except OSError:
        return None


def advertise_bonjour(port: int):
    """Advertise _transporter._tcp so the iPhone app finds this PC.

    Returns the Zeroconf object (call .unregister_all_services() +
    .close() on shutdown), or None if Bonjour isn't available — the
    iPhone app then falls back to a hand-typed address.
    """
    try:
        from zeroconf import ServiceInfo, Zeroconf
    except ImportError:
        print("Bonjour (zeroconf) not installed — the iPhone app will need "
              "the PC's address typed in by hand.")
        return None
    import platform

    ip = lan_ip()
    if not ip:
        print("Could not work out this PC's Wi-Fi address — skipping Bonjour.")
        return None
    name = (platform.node() or "Transporter Desktop").replace(" ", "-")
    info = ServiceInfo(
        "_transporter._tcp.local.",
        f"{name}._transporter._tcp.local.",
        addresses=[socket.inet_aton(ip)],
        port=port,
        properties={},
    )
    try:
        zc = Zeroconf()
        zc.register_service(info)
    except Exception as exc:  # noqa: BLE001
        print(f"Bonjour advertise failed ({exc}) — the iPhone app will need "
              "the PC's address typed in by hand.")
        return None
    print(f"Bonjour: advertising _transporter._tcp on {ip}:{port}")
    return zc


def serve(engine: Engine, host: str = "0.0.0.0", port: int = DEFAULT_PORT,
          advertise: bool = True) -> TransporterServer:
    """Build (but do not start) the server.

    Binds all interfaces by default so a phone on the same Wi-Fi can
    reach it. Pass host="127.0.0.1" to keep it loopback-only.
    """
    server = TransporterServer((host, port), engine)
    server.bonjour = advertise_bonjour(port) if advertise else None
    return server
