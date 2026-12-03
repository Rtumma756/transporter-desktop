# Transporter quality bar — the good aspects, kept

This file is the permanent record of what is good about the Transporter
family and must never be lost to a new fix. It covers two parts of the
same family:

- **The web app** (artifact slug `gps-tracker`) — browser GPS tracking +
  on-map simulation. It has no local git repo; it is covered here as a
  section because it is part of this family.
- **Transporter Desktop** (this repo) — the Windows-primary tool that
  sets the phone's whole system GPS through Apple's developer location
  service.

The iPhone companion app has its own bar at
`transporter-ios/QUALITY-BAR.md`. Every item below is covered by the
regression suite (`python -m unittest discover -s tests` plus
`scripts/regression_check.py`), and no fix or update ships unless the
suite is green. Last updated: Dec 3, 2026.

## Standing rules (never drop)

1. **Connected-only is the rule.** The spoof holds ONLY while the phone
   stays connected to the laptop — USB, or the same Wi-Fi. The moment
   the session drops, iOS reverts to the phone's real GPS. This is how
   Apple's developer location service works, not a bug in this tool.
   (Hold test Dec 3, ~2:17 p.m.: "Set & disconnect" did NOT hold — the
   blue dot snapped back to real location <1 min after unplugging.)
2. **No MocPOGO.** The user chose Dec 3, ~2:24 p.m.: "Leave it —
   connected-only is fine." Do NOT re-raise MocPOGO Native Mode
   (~$19.95/mo) or any other paid hold-after-disconnect path.
3. **"Set & disconnect" is a test, not a promise.** It sets the spot
   and lets go without clearing (`teleport_and_release`), so the phone
   *may* keep the spot for a while — how long is up to iOS. Never
   present it as a hold that works.
4. **Free forever.** No account, no licence server, no telemetry, no
   ads, no paid tier. MIT licence.
5. **A web page cannot change the phone's system GPS.** The web app's
   simulation is on-map only. Only the desktop tool (via Apple's
   developer location service) moves the real GPS — and only while
   connected.
6. **Press Stop when done.** Stop restores the phone's real GPS.
   Remind him every time: press Stop on the laptop when finished, so
   the phone returns to real GPS. Closing the app with Ctrl+C also
   restores it. Restarting the phone always restores real GPS.
7. **Honest limits, in the UI and the docs.** Some apps can tell the
   location is simulated and may refuse to work; undetectability is
   never promised. No auth on the local API v1 — anyone on the same
   Wi-Fi could drive it, so only run it on a network he trusts.

## Web app — proven good (artifact `gps-tracker`)

1. **Real GPS tracking works in the browser** — start/stop, accuracy /
   speed / heading, trip distance, GPX/CSV export. (Built Dec 2, 2026.)
2. **On-map simulation** — teleport to presets or typed coordinates,
   joystick + WASD, multi-waypoint routes with auto-move. On-map only;
   it never claims to move the phone's system GPS.
3. **Free** — built as a free artifact, no account, nothing uploaded.

## Desktop — proven good

1. **Spoof confirmed working end-to-end, Dec 3, ~2:14 p.m.** With the
   fixed build (commit `860e530`), the phone's Apple Maps blue dot
   sat at Deverell St, Whitby/Oshawa area while the phone was really
   in Toronto. That is the end-to-end proof the whole tool exists for.
2. **Connect works, Dec 3, ~2:10 p.m.** "Connected — Rakesh's…",
   "iPhone · iOS 27.2.1 · USB · Developer Mode on ✓", Step 2 active.
   Phone: "Rakesh's iPhone", iOS 27.2.1,
   UDID `00008150-000C11E60299401C`, found as USB `0299401C`.
   Server at `http://127.0.0.1:8471`, Bonjour on `172.20.10.2:8471`.
3. **3-step web UI** — Step 1 Connect, Step 2 Pick (map click, place
   search, typed coordinates), Step 3 Start & Stop. Teleport,
   Joystick (Walk 5 km/h / Bike 15 km/h / Drive 40 km/h, on-screen pad
   or W A S D / arrow keys), multi-spot routes, GPX import, saved
   spots. Live status shows where the phone "is", distance covered,
   elapsed time.
4. **Stop restores real GPS** — Stop clears the simulated location on
   the phone and closes the session.
5. **Wi-Fi mode after first USB pairing** — unplug, same Wi-Fi, press
   Refresh, the phone appears under "Network" and everything works
   the same. (Documented in README; live Wi-Fi re-test still pending
   — see device checklist.)
6. **Phone protocol on port 8471** — plain JSON over HTTP:
   `GET /status`, `POST /teleport`, `POST /route`, `POST /stop`,
   Bonjour `_transporter._tcp`. Every success returns the same status
   object; errors return `{"error": "…"}`. Teleport replaces a running
   route; route replaces a teleport; Stop cancels everything.
   Spec in the README and in `transporter-ios/PROTOCOL.md`.
7. **Unit suite green** — 106 tests pass (verified Dec 3, 2026:
   `Ran 106 tests … OK`), including the 9 quality-bar regression
   tests in `tests/test_quality_bar.py`. Note: the count was 87 at
   the first push (Dec 2, 8:39 p.m.); the "Set & disconnect" work
   took it to 97, and the quality-bar tests took it to 106.
   No device needed — the device layer is mocked.
8. **Windows-primary, Python + pymobiledevice3 11.69.0.** `start.bat`
   creates the app's own `.venv`, installs dependencies, opens the
   web UI at `http://127.0.0.1:8471`. macOS supported secondarily via
   `start.command`.
9. **Errors surface in the web UI banner, not the console.** The
   server silences its own request log (`log_message` override), so
   the black cmd window never shows connect errors — the error only
   appears in the web UI banner. Do not "fix" the quiet console by
   assuming errors will show there; the banner is the error surface.

## Lessons from the Dec 3 live test (now regression tests)

Two bugs were found by live testing on his laptop Dec 3, ~1:30–2:00
p.m. The unit tests had mocked the CLI, so neither was caught. Both
are now covered by `tests/test_quality_bar.py`, and the lesson is a
standing rule:

- **Unit tests that mock the CLI do not catch CLI-interface bugs —
  live testing is part of the gate.** A fix is not done until it has
  been exercised against the real interface (real `pymobiledevice3`
  CLI, real `start.bat` on Windows) or a test that asserts the exact
  interface contract.
- **Bug 1 — `start.bat` (fixed commit `27ddee7`).** An unbalanced
  paren in a REM comment inside an `if` block broke cmd parsing
  ("then was unexpected at this time"). Fix also switched frozen
  `%errorlevel%` checks to `if errorlevel 1`. Regression test:
  every REM line in `start.bat` has balanced parentheses, and no
  frozen `%errorlevel%` comparison remains.
- **Bug 2 — `--udid` placement (fixed commit `860e530`).**
  `device.py` passed `--udid` BEFORE the subcommand; pymobiledevice3
  11.69's Typer CLI rejects top-level `--udid` ("No such option:
  --udid"), so every Connect check failed with the generic "The phone
  command failed." Fix: `--udid` goes after the subcommand
  (`amfi developer-mode-status --udid X`). Regression test: all four
  CLI call sites (`developer-mode-status`, `reveal-developer-mode`,
  `enable-developer-mode`, `mounter auto-mount`) place `--udid`
  after the subcommand.

## Process rule (user, Dec 3)

New fixes must never compromise the basics. Regression test cases run
after EACH fix or any update to hold the good aspects above. The suite
is the gate: no ship without green.

## Regression suite

- **Unit suite (no device needed):** `python -m unittest discover -s tests -v`
  — 106 tests: geo math, GPX/spots, engine state machine, device CLI
  mapping + session lifecycle, phone protocol, HTTP server, and the
  quality-bar regression tests (`tests/test_quality_bar.py`: `--udid`
  placement on all four CLI call sites, `start.bat` paren balance +
  no frozen `%errorlevel%`, release-never-clears).
- **Live smoke check (no phone needed):** `python scripts/regression_check.py`
  — boots the real HTTP server on `127.0.0.1` with a stub engine and
  checks the homepage serves (200), `GET /status`, bad-coordinate
  teleport rejected (400), `POST /stop` (200), and the protocol
  endpoints. Run it after every fix alongside the unit suite.
- **Device checklist (needs his Windows laptop + iPhone — never
  claimed verified without it):** the 12-step test in the README
  (Connect → Teleport → Maps blue dot → Stop → Wi-Fi mode →
  Joystick → Route → disconnect check → hold test). Status Dec 3:
  steps 1–6 done (Connect, Teleport, spoof confirmed in Maps);
  pressing Stop and watching Maps return, Wi-Fi mode, joystick,
  route, and the timed hold watch (1/5/10/30/60 min) still
  untested on his hardware. (The hold test's snap-back proves the
  phone reverts when the session drops — it does not prove the Stop
  button; that still needs its own live check.)

## Open items (not good aspects — do not claim them)

- Wi-Fi mode, joystick, and multi-spot route not yet exercised live
  on his laptop + phone (only USB teleport + spoof-in-Maps proven
  Dec 3). Pressing Stop and watching Maps return to real GPS is
  covered by unit tests but not yet verified live by a Stop press.
- Free-Apple-ID signing for the companion app expires ~Dec 9, 2026
  — re-sign via Sideloadly around then (see the iOS quality bar).
- The `transporter-remote-feed` Tailscale experiment and the
  laptop-carried hotspot option are unproven ideas, not features.
