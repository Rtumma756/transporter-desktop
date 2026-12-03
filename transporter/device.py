"""Device layer for Transporter Desktop.

Two kinds of work live here:

1. One-shot checks, driven through the `pymobiledevice3` CLI (verified
   commands from pymobiledevice3 11.69.0): list devices, Developer Mode
   status, Developer Disk Image mount.
2. The live simulation session, driven through pymobiledevice3's Python
   API in-process — one DVT session stays open for the whole simulation,
   so joystick ticks and route steps are cheap `set` calls instead of a
   new session per point:

   - iOS 17+: userspace RSD tunnel (iOS 17.4+), macOS native tunnel as a
     fallback; DVT `LocationSimulation` channel
     (`com.apple.instruments.server.services.LocationSimulation`).
   - iOS 16: classic lockdown `DtSimulateLocation` service
     (`com.apple.dt.simulatelocation`), after `mounter auto-mount`.

Nothing here invents a protocol call — every command and API used was
verified against the installed pymobiledevice3 11.69.0.
"""

from __future__ import annotations

import asyncio
import dataclasses
import subprocess
import sys
import threading
from typing import Optional

from .errors import (
    DDI_FAILED,
    DEV_MODE_HIDDEN,
    DEV_MODE_OFF,
    IOS_TOO_OLD,
    NO_DEVICE,
    NO_PY_MOBILE_DEVICE,
    NO_USBMUX,
    NOT_TRUSTED,
    SESSION_FAILED,
    TUNNEL_FAILED,
    TransporterError,
)

# ---------------------------------------------------------------------------
# One-shot helpers (CLI subprocess)
# ---------------------------------------------------------------------------


def _pmd_base() -> list[str]:
    """How to invoke pymobiledevice3 in this Python environment."""
    return [sys.executable, "-m", "pymobiledevice3"]


def run_pmd(args: list[str], timeout: float = 120.0) -> subprocess.CompletedProcess:
    """Run a pymobiledevice3 CLI command, returning the completed process.

    Raises TransporterError(NO_PY_MOBILE_DEVICE) when the package is missing.
    """
    cmd = _pmd_base() + args
    try:
        return subprocess.run(
            cmd, capture_output=True, text=True, timeout=timeout
        )
    except FileNotFoundError:
        raise NO_PY_MOBILE_DEVICE
    except subprocess.TimeoutExpired:
        raise TransporterError(
            "timeout",
            "The phone took too long to answer.",
            "Unplug and plug it back in, unlock it, and try again.",
        )


def _map_cli_error(text: str) -> TransporterError:
    """Map pymobiledevice3 stderr text to a plain-language error."""
    low = text.lower()
    if "no device" in low or "unable to find" in low or "device not found" in low:
        return NO_DEVICE
    if "trust" in low or "pair" in low or "not paired" in low:
        return NOT_TRUSTED
    if "developer mode" in low:
        return DEV_MODE_OFF
    if "tunnel" in low or "rsd" in low or "remoted" in low:
        return TUNNEL_FAILED
    if (
        "connection refused" in low
        or "no such file or directory" in low
        or "usbmux" in low
        and "connect" in low
    ):
        return NO_USBMUX
    return TransporterError(
        "device-error",
        "The phone command failed.",
        (text.strip().splitlines() or ["Unknown error"])[-1][:300],
    )


def cli_check(args: list[str], timeout: float = 120.0) -> str:
    """Run a CLI command, returning stdout or raising a mapped error."""
    proc = run_pmd(args, timeout=timeout)
    if proc.returncode != 0:
        raise _map_cli_error(proc.stderr or proc.stdout)
    return proc.stdout


# ---------------------------------------------------------------------------
# Device discovery
# ---------------------------------------------------------------------------


@dataclasses.dataclass
class DeviceInfo:
    udid: str
    connection_type: str  # "USB" or "Network"
    name: str = "iPhone"
    ios_version: str = ""
    model: str = ""

    @property
    def ios_major(self) -> int:
        try:
            return int(self.ios_version.split(".")[0])
        except (ValueError, AttributeError):
            return 0


def _run_coro(coro, timeout: float = 60.0):
    """Run one coroutine on a throwaway event loop in this thread."""
    return asyncio.run(asyncio.wait_for(coro, timeout=timeout))


def list_devices() -> list[DeviceInfo]:
    """Devices usbmuxd can see (USB and Wi-Fi). Empty list when none."""
    try:
        from pymobiledevice3 import usbmux
    except ImportError:
        raise NO_PY_MOBILE_DEVICE
    try:
        mux_devices = _run_coro(usbmux.list_devices(), timeout=15.0)
    except Exception as exc:
        raise _map_cli_error(str(exc))
    return [
        DeviceInfo(
            udid=d.serial,
            connection_type=d.connection_type,
        )
        for d in mux_devices
    ]


def get_device_details(udid: str) -> DeviceInfo:
    """Name / iOS version / model for one device via a lockdown connection."""
    try:
        from pymobiledevice3.lockdown import create_using_usbmux
    except ImportError:
        raise NO_PY_MOBILE_DEVICE

    async def _details():
        lockdown = await create_using_usbmux(serial=udid)
        try:
            values = getattr(lockdown, "all_values", {}) or {}
            return DeviceInfo(
                udid=udid,
                connection_type="USB",
                name=str(values.get("DeviceName", "iPhone")),
                ios_version=str(values.get("ProductVersion", "")),
                model=str(values.get("ProductType", "")),
            )
        finally:
            await lockdown.close()

    try:
        return _run_coro(_details(), timeout=30.0)
    except Exception as exc:
        raise _map_cli_error(str(exc))


def developer_mode_status(udid: str) -> bool:
    """True when Developer Mode is on. Raises DEV_MODE_OFF/HIDDEN otherwise."""
    # NOTE: pymobiledevice3 >= 11.69 (Typer CLI) declares --udid on each
    # command's device dependency, so it goes AFTER the subcommand.
    # Top-level "--udid ..." is rejected with "No such option: --udid".
    out = cli_check(["amfi", "developer-mode-status", "--udid", udid], timeout=60.0)
    text = out.strip().lower()
    if "true" in text:
        return True
    if "false" in text:
        return False
    # The toggle may not exist yet (pairing reveals it) — surfaced as such.
    if "developer mode" in text:
        raise DEV_MODE_HIDDEN
    raise DEV_MODE_OFF


def reveal_developer_mode(udid: str) -> None:
    cli_check(["amfi", "reveal-developer-mode", "--udid", udid], timeout=60.0)


def enable_developer_mode(udid: str) -> None:
    """Enable Developer Mode (restarts the phone)."""
    cli_check(["amfi", "enable-developer-mode", "--udid", udid], timeout=60.0)


def auto_mount_ddi(udid: str) -> None:
    """Mount the Developer Disk Image (iOS 16 path; needs internet)."""
    try:
        cli_check(["mounter", "auto-mount", "--udid", udid], timeout=180.0)
    except TransporterError as exc:
        if exc.code == "device-error":
            raise DDI_FAILED
        raise


def connect_checks(udid: str) -> DeviceInfo:
    """Full Step-1 check for one device.

    Returns the enriched DeviceInfo when the phone is ready to simulate:
    reachable, trusted, Developer Mode on, and (iOS 16) the Developer Disk
    Image mounted. Raises a TransporterError with a fix otherwise.
    """
    info = get_device_details(udid)
    if info.ios_major and info.ios_major < 16:
        raise IOS_TOO_OLD
    if not developer_mode_status(udid):
        raise DEV_MODE_OFF
    if info.ios_major and info.ios_major < 17:
        auto_mount_ddi(udid)
    # Keep the connection type the user actually used.
    for dev in list_devices():
        if dev.udid.replace("-", "") == udid.replace("-", ""):
            info.connection_type = dev.connection_type
            break
    return info


# ---------------------------------------------------------------------------
# Live simulation session (one DVT/classic session, many set calls)
# ---------------------------------------------------------------------------


class DeviceSession:
    """One open location-simulation session on a phone.

    Created per simulation run. `set` may be called many times within the
    session (joystick ticks, route steps). `clear` restores the real GPS;
    `close` ends the session. All public methods are synchronous and
    thread-safe — the asyncio work runs on a private thread.
    """

    def __init__(self, udid: str, ios_major: int) -> None:
        self.udid = udid
        self.ios_major = ios_major
        self.mode: str = "dvt" if ios_major >= 17 else "classic"
        self.is_open = False
        self._thread: Optional[threading.Thread] = None
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._loop_ready = threading.Event()
        self._open_error: Optional[BaseException] = None
        self._opened = threading.Event()
        self._closed = threading.Event()

    # -- public, synchronous ---------------------------------------------

    def open_sync(self, timeout: float = 90.0) -> None:
        """Open the session. Raises TransporterError on failure."""
        self._thread = threading.Thread(
            target=self._thread_main, name="transporter-device-loop", daemon=True
        )
        self._thread.start()
        if not self._loop_ready.wait(timeout=timeout):
            raise SESSION_FAILED
        if not self._opened.wait(timeout=timeout):
            err = self._open_error or SESSION_FAILED
            if isinstance(err, TransporterError):
                raise err
            raise SESSION_FAILED
        self.is_open = True

    def set_sync(self, lat: float, lon: float, timeout: float = 30.0) -> None:
        self._run_coro_threadsafe(self._set(lat, lon), timeout)

    def clear_sync(self, timeout: float = 30.0) -> None:
        try:
            self._run_coro_threadsafe(self._clear(), timeout)
        except Exception:
            pass  # best effort — close() still runs

    def close_sync(self, timeout: float = 30.0) -> None:
        if self._loop is None:
            return
        try:
            self._run_coro_threadsafe(self._close(), timeout)
        except Exception:
            pass
        self._closed.set()
        if self._thread is not None:
            self._thread.join(timeout=10)
        self.is_open = False

    # -- internals ---------------------------------------------------------

    def _run_coro_threadsafe(self, coro, timeout: float):
        if self._loop is None:
            raise SESSION_FAILED
        fut = asyncio.run_coroutine_threadsafe(coro, self._loop)
        try:
            return fut.result(timeout=timeout)
        except Exception as exc:
            if isinstance(exc, TransporterError):
                raise
            raise SESSION_FAILED from exc

    def _thread_main(self) -> None:
        try:
            asyncio.run(self._serve())
        except Exception as exc:  # noqa: BLE001 — surfaced via _open_error
            self._open_error = exc
            self._opened.set()
            self._loop_ready.set()

    async def _serve(self) -> None:
        self._loop = asyncio.get_running_loop()
        self._loop_ready.set()
        try:
            await self._open()
        except BaseException as exc:  # noqa: BLE001
            self._open_error = exc
            self._opened.set()
            return
        self._opened.set()
        # _closed is a threading.Event — poll it; never block the loop on it.
        while not self._closed.is_set():
            await asyncio.sleep(0.1)

    async def _open(self) -> None:
        if self.mode == "dvt":
            await self._open_dvt()
        else:
            await self._open_classic()

    async def _open_dvt(self) -> None:
        try:
            from pymobiledevice3.exceptions import (
                UserspaceTunnelUnavailableError,
            )
        except ImportError:
            UserspaceTunnelUnavailableError = ()  # type: ignore[assignment]

        rsd = None
        last_error: Optional[BaseException] = None
        try:
            from pymobiledevice3.remote import userspace_tunnel

            rsd = await userspace_tunnel.establish_userspace_rsd(
                serial=self.udid, remotepairing_fallback=False
            )
        except UserspaceTunnelUnavailableError as exc:
            last_error = exc
            if sys.platform == "darwin":
                try:
                    from pymobiledevice3.remote import native_tunnel

                    rsd = await native_tunnel.establish_native_rsd(serial=self.udid)
                except Exception as exc2:  # noqa: BLE001
                    last_error = exc2
        except Exception as exc:  # noqa: BLE001
            last_error = exc
        if rsd is None:
            raise TUNNEL_FAILED from last_error

        from pymobiledevice3.services.dvt.instruments.dvt_provider import (
            DvtProvider,
        )
        from pymobiledevice3.services.dvt.instruments.location_simulation import (
            LocationSimulation,
        )

        self._dvt = DvtProvider(rsd)
        await self._dvt.__aenter__()
        self._loc = LocationSimulation(self._dvt)
        await self._loc.__aenter__()

    async def _open_classic(self) -> None:
        from pymobiledevice3.lockdown import create_using_usbmux
        from pymobiledevice3.services.simulate_location import DtSimulateLocation

        self._lockdown = await create_using_usbmux(serial=self.udid)
        self._classic = DtSimulateLocation(self._lockdown)

    async def _set(self, lat: float, lon: float) -> None:
        if self.mode == "dvt":
            await self._loc.set(lat, lon)
        else:
            await self._classic.set(lat, lon)

    async def _clear(self) -> None:
        if self.mode == "dvt":
            if hasattr(self, "_loc"):
                await self._loc.clear()
        elif hasattr(self, "_classic"):
            await self._classic.clear()

    async def _close(self) -> None:
        try:
            if self.mode == "dvt":
                if hasattr(self, "_loc"):
                    await self._loc.__aexit__(None, None, None)
                if hasattr(self, "_dvt"):
                    await self._dvt.__aexit__(None, None, None)
            elif hasattr(self, "_lockdown"):
                await self._lockdown.close()
        except Exception:
            pass
