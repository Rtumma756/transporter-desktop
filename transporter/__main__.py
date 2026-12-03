"""Transporter Desktop entry point: `python -m transporter`.

Starts the local web UI on http://127.0.0.1:8471 and opens it in the
browser. The server listens on all interfaces (0.0.0.0) so an iPhone
on the same Wi-Fi — including the Transporter companion app — can
reach it; use --host 127.0.0.1 to keep it loopback-only.

Ctrl+C stops the server — and restores the phone's real GPS first,
if a simulation is running.
"""

from __future__ import annotations

import argparse
import sys
import webbrowser

from .engine import Engine
from .server import DEFAULT_PORT, lan_ip, serve


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="transporter-desktop",
        description="Transporter Desktop — change your iPhone's GPS from your computer.",
    )
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--host", default="0.0.0.0",
                        help="Listen address (default all interfaces, so the "
                             "iPhone app on the same Wi-Fi can reach it).")
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args(argv)

    try:
        import pymobiledevice3  # noqa: F401
    except ImportError:
        print(
            "WARNING: pymobiledevice3 is not installed in this Python.\n"
            "The UI will still open, but connecting a phone will fail.\n"
            "Install it with: pip install -r requirements.txt\n"
        )

    engine = Engine()
    server = serve(engine, host=args.host, port=args.port)
    url = f"http://127.0.0.1:{args.port}/"
    print(f"Transporter Desktop running at {url}")
    ip = lan_ip()
    if ip and args.host == "0.0.0.0":
        print(f"On your iPhone's Wi-Fi, the app reaches it at http://{ip}:{args.port}/")
        print("Only run this on a Wi-Fi network you trust — anyone on that "
              "network could drive it.")
    print("Press Ctrl+C to stop (restores the phone's real GPS first).")
    if not args.no_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping — restoring the phone's real GPS…")
        try:
            engine.stop()
        except Exception:
            pass
        zc = getattr(server, "bonjour", None)
        if zc is not None:
            try:
                zc.unregister_all_services()
                zc.close()
            except Exception:
                pass
        server.shutdown()
    return 0


if __name__ == "__main__":
    sys.exit(main())
