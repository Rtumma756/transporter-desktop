"""Regression tests for the Transporter quality bar (QUALITY-BAR.md).

These cover the two bugs found by live testing on Dec 3, 2026 — the
kind the mocked-CLI unit tests could not catch — plus the standing
rules they encode. No phone is needed.

Lesson (Dec 3): unit tests that mock the CLI do not catch
CLI-interface bugs. A fix is not done until it has been exercised
against the real interface, or a test asserts the exact interface
contract. These tests assert the contract.
"""

import re
import unittest
from pathlib import Path
from unittest import mock

import transporter.device as device

REPO = Path(__file__).resolve().parent.parent
UDID = "00008150-000C11E60299401C"


def _udid_after_subcommand(argv, subcommand):
    """--udid must come AFTER the subcommand (pymobiledevice3 11.69
    Typer CLI rejects top-level --udid with 'No such option: --udid').

    Fixed Dec 3, 2026 (commit 860e530): device.py passed --udid BEFORE
    the subcommand, so every Connect check failed with the generic
    'The phone command failed.'
    """
    assert subcommand in argv, f"{subcommand} missing from {argv}"
    assert "--udid" in argv, f"--udid missing from {argv}"
    assert argv.index("--udid") > argv.index(subcommand), (
        f"--udid must come after '{subcommand}' in {argv}"
    )
    assert argv.index("--udid") == argv.index(subcommand) + 1, (
        f"--udid must directly follow '{subcommand}' in {argv}"
    )
    assert argv[argv.index("--udid") + 1] == UDID


class TestUdidPlacement(unittest.TestCase):
    """QUALITY-BAR: --udid goes after the subcommand, everywhere."""

    def _capture_cli(self, fn):
        with mock.patch.object(device, "cli_check", return_value="True") as cli:
            fn()
        self.assertEqual(cli.call_count, 1)
        return cli.call_args[0][0]

    def test_developer_mode_status(self):
        argv = self._capture_cli(lambda: device.developer_mode_status(UDID))
        _udid_after_subcommand(argv, "developer-mode-status")

    def test_reveal_developer_mode(self):
        argv = self._capture_cli(lambda: device.reveal_developer_mode(UDID))
        _udid_after_subcommand(argv, "reveal-developer-mode")

    def test_enable_developer_mode(self):
        argv = self._capture_cli(lambda: device.enable_developer_mode(UDID))
        _udid_after_subcommand(argv, "enable-developer-mode")

    def test_auto_mount_ddi(self):
        argv = self._capture_cli(lambda: device.auto_mount_ddi(UDID))
        _udid_after_subcommand(argv, "auto-mount")

    def test_no_top_level_udid_anywhere(self):
        """No cli_check call in device.py puts --udid first."""
        src = (REPO / "transporter" / "device.py").read_text()
        for m in re.finditer(r'cli_check\(\[(.*?)\]', src, re.S):
            items = re.findall(r'"([^"]+)"', m.group(1))
            if "--udid" in items:
                self.assertNotEqual(items[0], "--udid",
                                    f"top-level --udid in {items}")


class TestStartBat(unittest.TestCase):
    """QUALITY-BAR: start.bat must parse under Windows cmd.

    Fixed Dec 3, 2026 (commit 27ddee7): an unbalanced paren in a REM
    comment inside an if-block broke cmd parsing ('then was
    unexpected at this time'), so start.bat died before Python ran.
    """

    def setUp(self):
        self.lines = (REPO / "start.bat").read_text().splitlines()

    def test_rem_lines_have_balanced_parentheses(self):
        for i, line in enumerate(self.lines, 1):
            stripped = line.strip()
            if stripped.upper().startswith("REM"):
                self.assertEqual(stripped.count("("), stripped.count(")"),
                                 f"start.bat:{i} unbalanced paren: {line!r}")

    def test_no_frozen_errorlevel_comparison(self):
        # Frozen %errorlevel% inside a parenthesised block expands at
        # parse time; use 'if errorlevel 1' instead (commit 27ddee7).
        for i, line in enumerate(self.lines, 1):
            self.assertNotIn("%errorlevel%", line,
                             f"start.bat:{i} frozen %errorlevel%: {line!r}")

    def test_launcher_still_opens_the_ui(self):
        text = (REPO / "start.bat").read_text()
        self.assertIn("python -m transporter", text)
        self.assertIn("pip install -r requirements.txt", text)


class TestConnectedOnlyRule(unittest.TestCase):
    """QUALITY-BAR: teleport_and_release never clears; Stop always does.

    Connected-only is the standing rule (user, Dec 3): the spoof holds
    only while the session is live. 'Set & disconnect' sets once and
    lets go WITHOUT clearing; Stop clears and closes.
    """

    def test_release_sets_once_and_never_clears(self):
        import transporter.device as device_module
        from transporter.engine import Engine
        from transporter.errors import TransporterError

        class FakeSession:
            def __init__(self, udid, ios_major):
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

        created = []
        engine = Engine(session_factory=lambda u, v: created.append(FakeSession(u, v)) or created[-1])
        orig = device_module.get_device_details
        device_module.get_device_details = lambda udid: device_module.DeviceInfo(
            udid=udid, connection_type="USB", name="Test iPhone", ios_version="18.0"
        )
        try:
            engine.teleport_and_release("udid-1", 43.6426, -79.3871)
        finally:
            device_module.get_device_details = orig
        session = created[0]
        self.assertEqual(session.sets, [(43.6426, -79.3871)])
        self.assertEqual(session.clears, 0, "release must NEVER clear")
        self.assertEqual(session.closes, 1)
        self.assertIsNone(engine._session)


if __name__ == "__main__":
    unittest.main()
