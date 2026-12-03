"""Plain-language errors for Transporter Desktop.

Every failure the user can hit is a TransporterError with a short message
and a concrete fix. The UI shows both; nothing is a bare traceback.
"""

from __future__ import annotations


class TransporterError(Exception):
    """An error the user can act on.

    Attributes:
        code: stable machine-readable code (e.g. "no-device").
        message: short plain-language description.
        fix: what the user should do, or "" when nothing helps.
    """

    def __init__(self, code: str, message: str, fix: str = "") -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.fix = fix

    def to_dict(self) -> dict:
        return {"code": self.code, "message": self.message, "fix": self.fix}


NO_DEVICE = TransporterError(
    "no-device",
    "No iPhone found.",
    "Plug your iPhone in by USB, unlock it, and tap Trust on the phone. "
    "Then press Refresh. (First time only: the phone must be connected by "
    "USB once before Wi-Fi mode can work.)",
)

NOT_TRUSTED = TransporterError(
    "not-trusted",
    "Your iPhone hasn't trusted this computer yet.",
    "Unlock your iPhone and tap Trust when it asks, then press Refresh.",
)

DEV_MODE_OFF = TransporterError(
    "developer-mode-off",
    "Developer Mode is off on this iPhone.",
    "On the iPhone go to Settings → Privacy & Security → Developer Mode, "
    "turn it on, and let the phone restart. (iOS 16 and newer only.)",
)

DEV_MODE_HIDDEN = TransporterError(
    "developer-mode-hidden",
    "Developer Mode isn't showing in Settings yet.",
    "Plug the phone in by USB and press Refresh — pairing with a computer "
    "is what makes the toggle appear. If it still doesn't show, tap "
    "“Reveal Developer Mode” below.",
)

DDI_FAILED = TransporterError(
    "disk-image-failed",
    "Could not mount the Developer Disk Image.",
    "Make sure the computer is online (the image downloads from Apple on "
    "first use), then try again. On a Mac, opening Xcode once and running "
    "any app on the phone also mounts it.",
)

TUNNEL_FAILED = TransporterError(
    "tunnel-failed",
    "Could not open the developer tunnel to this iPhone.",
    "Unplug and plug the phone back in, unlock it, and try again. If the "
    "phone is on iOS 17.0–17.3, the no-root path needs iOS 17.4 or newer — "
    "update the phone, or run the tunnel as an administrator (see README).",
)

SESSION_FAILED = TransporterError(
    "session-failed",
    "Could not start location simulation on this iPhone.",
    "Check Developer Mode is on, unplug and plug the phone back in, and "
    "try again. Restarting the phone also clears any stuck session.",
)

IOS_TOO_OLD = TransporterError(
    "ios-too-old",
    "This iPhone's iOS version is too old for location simulation.",
    "Developer Mode needs iOS 16 or newer. Update the iPhone in "
    "Settings → General → Software Update.",
)

NO_PY_MOBILE_DEVICE = TransporterError(
    "missing-dependency",
    "pymobiledevice3 is not installed in this Python.",
    "Run the installer again (start.bat on Windows, start.command on Mac) — "
    "it creates the app's own Python environment and installs it.",
)

NO_USBMUX = TransporterError(
    "no-usbmux",
    "The iPhone driver isn't running on this computer.",
    "Windows: install iTunes from Apple's website (not the Microsoft Store "
    "version). Mac: install Xcode. Linux: install usbmuxd. Then plug the "
    "phone in and press Refresh.",
)
