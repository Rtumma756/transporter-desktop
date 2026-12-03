"""Unit tests for transporter.device — CLI mapping + session lifecycle.

No phone is needed: the pymobiledevice3 CLI is mocked with subprocess,
and the Python API is faked with injected modules.
"""

import asyncio
import subprocess
import sys
import types
import unittest
from unittest import mock

import transporter.device as device
from transporter.errors import TransporterError


class FakeCompletedProcess:
    def __init__(self, returncode=0, stdout="", stderr=""):
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


def _install_fake_pmd():
    """Inject fake pymobiledevice3 modules into sys.modules.

    Returns (fake_rsd, fake_loc) recorders for the DVT session test.
    """
    recorders = {"rsd_calls": [], "loc_sets": [], "loc_clears": 0}

    pmd = types.ModuleType("pymobiledevice3")
    pmd.__path__ = []

    # -- usbmux -------------------------------------------------------------
    class FakeMuxDevice:
        def __init__(self, serial, connection_type):
            self.serial = serial
            self.connection_type = connection_type

    usbmux_mod = types.ModuleType("pymobiledevice3.usbmux")

    async def fake_list_devices(usbmux_address=None):
        return [
            FakeMuxDevice("00008110-001A2B3C4D5E6F7G", "USB"),
            FakeMuxDevice("00008110-00AA11BB22CC33DD", "Network"),
        ]

    usbmux_mod.list_devices = fake_list_devices
    pmd.usbmux = usbmux_mod

    # -- lockdown -----------------------------------------------------------
    class FakeLockdown:
        def __init__(self):
            self.all_values = {
                "DeviceName": "Rakesh's iPhone",
                "ProductVersion": "18.2",
                "ProductType": "iPhone17,2",
            }
            self.closed = False

        async def close(self):
            self.closed = True

    lockdown_mod = types.ModuleType("pymobiledevice3.lockdown")

    async def fake_create_using_usbmux(serial=None, **kwargs):
        if serial == "missing":
            raise Exception("No device found")
        return FakeLockdown()

    lockdown_mod.create_using_usbmux = fake_create_using_usbmux
    pmd.lockdown = lockdown_mod

    # -- remote userspace tunnel --------------------------------------------
    remote_pkg = types.ModuleType("pymobiledevice3.remote")
    remote_pkg.__path__ = []
    userspace_mod = types.ModuleType("pymobiledevice3.remote.userspace_tunnel")

    class FakeRSD:
        def __init__(self, serial):
            self.udid = serial

    async def fake_establish_userspace_rsd(serial=None, **kwargs):
        recorders["rsd_calls"].append(serial)
        return FakeRSD(serial)

    userspace_mod.establish_userspace_rsd = fake_establish_userspace_rsd
    remote_pkg.userspace_tunnel = userspace_mod

    native_mod = types.ModuleType("pymobiledevice3.remote.native_tunnel")
    native_mod.establish_native_rsd = fake_establish_userspace_rsd
    remote_pkg.native_tunnel = native_mod

    exceptions_mod = types.ModuleType("pymobiledevice3.exceptions")

    class UserspaceTunnelUnavailableError(Exception):
        pass

    exceptions_mod.UserspaceTunnelUnavailableError = UserspaceTunnelUnavailableError
    pmd.exceptions = exceptions_mod

    # -- DVT provider + LocationSimulation -----------------------------------
    services_pkg = types.ModuleType("pymobiledevice3.services")
    services_pkg.__path__ = []
    dvt_pkg = types.ModuleType("pymobiledevice3.services.dvt")
    dvt_pkg.__path__ = []
    instruments_pkg = types.ModuleType("pymobiledevice3.services.dvt.instruments")
    instruments_pkg.__path__ = []

    dvt_provider_mod = types.ModuleType(
        "pymobiledevice3.services.dvt.instruments.dvt_provider"
    )

    class FakeDvtProvider:
        def __init__(self, rsd):
            self.rsd = rsd
            self.entered = False

        async def __aenter__(self):
            self.entered = True
            return self

        async def __aexit__(self, *args):
            self.entered = False
            return False

    dvt_provider_mod.DvtProvider = FakeDvtProvider
    instruments_pkg.dvt_provider = dvt_provider_mod

    loc_mod = types.ModuleType(
        "pymobiledevice3.services.dvt.instruments.location_simulation"
    )

    class FakeLocationSimulation:
        def __init__(self, dvt):
            self.dvt = dvt
            self.entered = False

        async def __aenter__(self):
            self.entered = True
            return self

        async def __aexit__(self, *args):
            self.entered = False
            return False

        async def set(self, lat, lon):
            recorders["loc_sets"].append((lat, lon))

        async def clear(self):
            recorders["loc_clears"] += 1

    loc_mod.LocationSimulation = FakeLocationSimulation
    instruments_pkg.location_simulation = loc_mod

    sim_mod = types.ModuleType("pymobiledevice3.services.simulate_location")

    class FakeDtSimulateLocation:
        def __init__(self, lockdown):
            self.lockdown = lockdown
            self.sets = []

        async def set(self, lat, lon):
            self.sets.append((lat, lon))
            recorders["loc_sets"].append((lat, lon))

        async def clear(self):
            recorders["loc_clears"] += 1

    sim_mod.DtSimulateLocation = FakeDtSimulateLocation
    services_pkg.simulate_location = sim_mod

    for name, mod in {
        "pymobiledevice3": pmd,
        "pymobiledevice3.usbmux": usbmux_mod,
        "pymobiledevice3.lockdown": lockdown_mod,
        "pymobiledevice3.remote": remote_pkg,
        "pymobiledevice3.remote.userspace_tunnel": userspace_mod,
        "pymobiledevice3.remote.native_tunnel": native_mod,
        "pymobiledevice3.exceptions": exceptions_mod,
        "pymobiledevice3.services": services_pkg,
        "pymobiledevice3.services.dvt": dvt_pkg,
        "pymobiledevice3.services.dvt.instruments": instruments_pkg,
        "pymobiledevice3.services.dvt.instruments.dvt_provider": dvt_provider_mod,
        "pymobiledevice3.services.dvt.instruments.location_simulation": loc_mod,
        "pymobiledevice3.services.simulate_location": sim_mod,
    }.items():
        sys.modules[name] = mod
    return recorders


class TestCliMapping(unittest.TestCase):
    def test_run_pmd_builds_command(self):
        with mock.patch("subprocess.run") as run:
            run.return_value = FakeCompletedProcess(0, "ok", "")
            proc = device.run_pmd(["usbmux", "list"])
            args = run.call_args[0][0]
            self.assertEqual(args[:3], [sys.executable, "-m", "pymobiledevice3"])
            self.assertEqual(args[3:], ["usbmux", "list"])
            self.assertEqual(proc.stdout, "ok")

    def test_run_pmd_missing_package(self):
        with mock.patch(
            "subprocess.run", side_effect=FileNotFoundError("no python")
        ):
            with self.assertRaises(TransporterError) as ctx:
                device.run_pmd(["usbmux", "list"])
            self.assertEqual(ctx.exception.code, "missing-dependency")

    def test_map_no_device(self):
        self.assertEqual(device._map_cli_error("No device found").code, "no-device")

    def test_map_trust(self):
        self.assertEqual(
            device._map_cli_error("Device is not trusted").code, "not-trusted"
        )

    def test_map_dev_mode(self):
        self.assertEqual(
            device._map_cli_error("Developer Mode is not enabled").code,
            "developer-mode-off",
        )

    def test_map_tunnel(self):
        self.assertEqual(
            device._map_cli_error("RSD tunnel failed").code, "tunnel-failed"
        )

    def test_cli_check_raises_on_failure(self):
        with mock.patch("subprocess.run") as run:
            run.return_value = FakeCompletedProcess(1, "", "No device found")
            with self.assertRaises(TransporterError) as ctx:
                device.cli_check(["usbmux", "list"])
            self.assertEqual(ctx.exception.code, "no-device")

    def test_developer_mode_status_true(self):
        with mock.patch("subprocess.run") as run:
            run.return_value = FakeCompletedProcess(0, "true\n", "")
            self.assertTrue(device.developer_mode_status("UDID1"))

    def test_developer_mode_status_false(self):
        with mock.patch("subprocess.run") as run:
            run.return_value = FakeCompletedProcess(0, "false\n", "")
            self.assertFalse(device.developer_mode_status("UDID1"))


class TestListDevices(unittest.TestCase):
    def setUp(self):
        self._saved = dict(sys.modules)
        self.recorders = _install_fake_pmd()

    def tearDown(self):
        for name in list(sys.modules):
            if name.startswith("pymobiledevice3"):
                del sys.modules[name]
        sys.modules.update(self._saved)

    def test_list_devices(self):
        devices = device.list_devices()
        self.assertEqual(len(devices), 2)
        self.assertEqual(devices[0].udid, "00008110-001A2B3C4D5E6F7G")
        self.assertEqual(devices[0].connection_type, "USB")
        self.assertEqual(devices[1].connection_type, "Network")

    def test_get_device_details(self):
        info = device.get_device_details("00008110-001A2B3C4D5E6F7G")
        self.assertEqual(info.name, "Rakesh's iPhone")
        self.assertEqual(info.ios_version, "18.2")
        self.assertEqual(info.ios_major, 18)


class TestDeviceSessionDvt(unittest.TestCase):
    def setUp(self):
        self._saved = dict(sys.modules)
        self.recorders = _install_fake_pmd()

    def tearDown(self):
        for name in list(sys.modules):
            if name.startswith("pymobiledevice3"):
                del sys.modules[name]
        sys.modules.update(self._saved)

    def test_open_set_clear_close(self):
        session = device.DeviceSession("UDID-DVT", 18)
        session.open_sync(timeout=10)
        self.assertTrue(session.is_open)
        self.assertEqual(session.mode, "dvt")
        session.set_sync(43.6426, -79.3871)
        session.set_sync(43.6532, -79.3832)
        session.clear_sync()
        session.close_sync()
        self.assertFalse(session.is_open)
        self.assertEqual(
            self.recorders["loc_sets"],
            [(43.6426, -79.3871), (43.6532, -79.3832)],
        )
        self.assertEqual(self.recorders["loc_clears"], 1)

    def test_classic_path_ios16(self):
        session = device.DeviceSession("UDID-CLASSIC", 16)
        session.open_sync(timeout=10)
        self.assertEqual(session.mode, "classic")
        session.set_sync(1.0, 2.0)
        session.clear_sync()
        session.close_sync()
        self.assertEqual(self.recorders["loc_sets"], [(1.0, 2.0)])
        self.assertEqual(self.recorders["loc_clears"], 1)


if __name__ == "__main__":
    unittest.main()
