# Transporter Desktop

**Free desktop companion to Transporter — change your iPhone's whole system GPS from your Windows PC.**

Plug the iPhone in by USB once; after that, Wi-Fi works on the same network. Pick a spot on the map, teleport, drive a joystick, or play a multi-stop route — and every app on the phone sees the new location. No jailbreak, no account, no licence server, nothing uploaded.

> **How it works:** it uses Apple's own developer location service — the same channel Xcode's *Simulate Location* uses — through the open-source [pymobiledevice3](https://pypi.org/project/pymobiledevice3/) library (version 11.69.0 verified). Nothing here is a hack or a private exploit: the phone must have Developer Mode on, and it must trust your computer.

> **Windows is the primary platform.** macOS is supported too (see below), but every setup step, error message, and test below is written for Windows first.

## What it does

- **Step 1 — Connect:** finds your iPhone by USB or Wi-Fi, checks Developer Mode, mounts the Developer Disk Image when needed (iOS 16).
- **Step 2 — Pick:** map click, place search, or typed coordinates; Teleport, Joystick (Walk / Bike / Drive, on-screen pad or W A S D / arrow keys), multi-spot routes, GPX import, saved spots.
- **Step 3 — Start & Stop:** Start moves the phone's GPS; Stop restores its real location. The live status shows where the phone "is", distance covered, and elapsed time.
- **iPhone companion app:** the Transporter iPhone app (separate repo, `Rtumma756/transporter-ios`) drives this tool over Wi-Fi — it finds the PC automatically with Bonjour and sends teleports/routes to port 8471. See [iPhone companion app](#iphone-companion-app) below.

## Windows setup — start here

You need: a Windows 10/11 PC, an iPhone (iOS 16+), a USB cable (Lightning or USB-C, whatever your phone takes).

### 1. Install Python 3.10 or newer

From **https://www.python.org/downloads/** — during install, **tick "Add python.exe to PATH"**. (Python from the Microsoft Store also works, but it does not install the `py` launcher; `start.bat` falls back to `python` in that case.)

### 2. Install iTunes from Apple's website

From **https://www.apple.com/itunes/** (the download from Apple's site — **not** the Microsoft Store version, which has historically not installed the USB driver this tool needs). iTunes installs **Apple Mobile Device Support** — the driver that lets Windows talk to the iPhone over USB — plus **Bonjour**, which the Wi-Fi mode and the iPhone companion app need to find the phone/PC on the network.

Check it worked: plug the iPhone in, unlock it, and iTunes should see it. If Windows shows the phone in Explorer but nothing else sees it, the driver is the problem — reinstall iTunes from Apple's site.

### 3. On the iPhone: Developer Mode on, then Trust

1. **Developer Mode on** — Settings → Privacy & Security → Developer Mode, then let the phone restart. (iOS 16 and newer only. The toggle only appears after the phone has been paired with a computer once — the app has a "Reveal Developer Mode" button for that.)
2. **Trust this computer** — plug in by USB, unlock the phone, tap **Trust** when asked.

### 4. Download and run

1. Download this repo (Code → Download ZIP) and unzip it — or `git clone https://github.com/Rtumma756/transporter-desktop`.
2. Double-click **`start.bat`**. First run creates the app's own Python environment (`.venv`) and installs the dependencies; the web UI opens at http://127.0.0.1:8471.
3. **Windows Firewall will ask to allow Python** — click **Allow** (Private networks at least). The iPhone app on the same Wi-Fi reaches the tool over the network, and Windows blocks that until you allow it. If you clicked "Block" by mistake: Windows Settings → Privacy & security → Windows Security → Firewall → "Allow an app through firewall" → allow Python (or delete the rule and run `start.bat` again).
4. The startup screen prints two addresses: `http://127.0.0.1:8471/` (this PC's browser) and `http://<your-PC-IP>:8471/` (what the iPhone app uses over Wi-Fi).

### 5. Wi-Fi mode (after the first USB pairing)

Unplug the phone. As long as the phone and the PC are on the **same Wi-Fi network**, press Refresh in Step 1 — the phone appears under "Network" and everything works the same. If it doesn't appear: check both are on the same network (not a guest network, no VPN on the PC), and that Python is allowed through the firewall (step 4.3).

## Using it — the 3 steps

1. **Connect phone** — press Refresh, pick your iPhone, press Connect. The app checks Developer Mode and (iOS 16) mounts the Developer Disk Image.
2. **Pick location or route** — click the map, search for a place, or type coordinates. Choose Teleport, Joystick, Multi-spot route, or a GPX file. Pick a speed.
3. **Start** — the phone's GPS moves. **Stop** restores the real location. Closing the app with Ctrl+C also restores it.

## Honest limits — read this first

- **The fake location holds ONLY while the phone stays connected to this PC — by USB cable, or on the same Wi-Fi.** Unplug the phone, leave the Wi-Fi, or close the app, and the phone falls back to its real GPS within seconds. This is how Apple's developer location service works, not a limitation of this tool — the desktop is driving the location live, session by session. Only an on-phone app (MocPOGO's Native Mode) can hold a fake location on cellular data with no computer nearby.
- **"Set & disconnect" is a test, not a promise:** it sets the spot and lets go without clearing, so the phone *may* keep the fake spot for a while after unplugging — how long is up to iOS, and on iOS 17+ it is most likely seconds. Run the hold test (step 12) to find out on your phone.
- **Restarting the phone always restores its real location.**
- **Some apps can tell the location is simulated** (games, banking, ride-hailing) and may refuse to work or flag the account. We do not promise undetectability, and we never will.
- **This is the desktop (General Mode) approach: the computer must be nearby** — USB, or the same Wi-Fi. It is *not* the phone-only Native Mode (no computer at all); that needs a signed iOS app, which this tool can't install.
- **iOS versions:** Developer Mode needs iOS 16+. The no-admin tunnel path needs iOS 17.4 or newer. On iOS 17.0–17.3 you must run the tunnel as an administrator — see Troubleshooting.
- **Developer Disk Image (iOS 16):** it downloads from Apple on first use (needs internet) and unmounts when the phone reboots; the app re-mounts it automatically.
- **No auth on the local API (v1):** the tool listens on your Wi-Fi so the iPhone app can reach it. Anyone on that same Wi-Fi could drive it. Only run it on a network you trust.

## Troubleshooting (Windows)

| What you see | What it means | Fix |
|---|---|---|
| `py is not recognized` / Python missing | Python not installed, or not on PATH | Install Python from python.org and tick "Add python.exe to PATH" during install |
| "The iPhone driver isn't running on this computer" | iTunes / Apple Mobile Device Support not installed, or its service isn't running | Install iTunes from apple.com (not the Store version). Then check Windows Services: "Apple Mobile Device Service" must be Running; start it if it stopped |
| No iPhone found | Not plugged in, locked, or not trusted | Plug in by USB, unlock, tap Trust, press Refresh |
| "hasn't trusted this computer yet" | Pairing not accepted | Unlock the phone and tap Trust |
| "Developer Mode is off" | The toggle is off | Settings → Privacy & Security → Developer Mode → on, restart |
| "Developer Mode isn't showing" | Toggle hidden until paired | Plug in by USB, press Refresh, or use "Reveal Developer Mode" |
| "Could not mount the Developer Disk Image" | No internet, or first-time provisioning | Check the computer is online, then retry |
| "Could not open the developer tunnel" | Tunnel couldn't start | Unplug/replug, unlock, retry. iOS 17.0–17.3: run `pymobiledevice3 remote tunneld` in a terminal **run as Administrator**, then retry |
| "Could not start location simulation" | Stale session | Restart the phone (clears any stuck session) and try again |
| Phone doesn't appear on Wi-Fi | Different network, VPN, or firewall | Same Wi-Fi on phone and PC (no guest network, no VPN on the PC); allow Python through Windows Firewall (see setup step 4.3) |
| iPhone app can't find the PC | Bonjour not advertising, or firewall | iTunes installs Bonjour — reinstall iTunes if needed; allow Python through the firewall; or type the PC's address by hand in the app (shown when the tool starts) |
| `pymobiledevice3 is not installed` | Dependencies missing | Run `start.bat` again, or `pip install -r requirements.txt` |
| Place search doesn't answer | No internet, or Nominatim busy | Check the connection; you can always type coordinates directly |

## Test it yourself (exact steps — Windows)

You need: a Windows 10/11 PC, an iPhone (iOS 16+), a USB cable.

1. On the iPhone: turn on Developer Mode (Settings → Privacy & Security → Developer Mode) and let it restart.
2. On the PC: install Python (python.org, PATH ticked) and iTunes (apple.com). Double-click `start.bat`. Click **Allow** on the Windows Firewall prompt.
3. Plug the iPhone in by USB, unlock it, tap Trust.
4. In Step 1 press Refresh → pick the iPhone → Connect. You should see the phone's name, iOS version, and "Developer Mode on ✓".
5. In Step 2 click somewhere far away on the map (another city), press **Teleport now**.
6. On the iPhone, open Maps — the blue dot should be at the place you picked. (First teleport can take a few seconds.)
7. Press **Stop** in Step 3 — Maps should return to your real location within seconds.
8. Unplug the phone, keep it on the same Wi-Fi as the computer, press Refresh — it should appear as "Network". Teleport again to confirm Wi-Fi mode.
9. Joystick: pick a start spot, choose Joystick, press Start, hold ▲ for 10 seconds — the dot should move north at walking speed.
10. Route: switch to Multi-spot route, click 3 spots on the map, press Start route — the dot should travel through them.
11. Disconnect check: while simulating, unplug the phone (or turn its Wi-Fi off) — the phone should fall back to its real location. This is expected: the fake fix lives only while the desktop session is live.
12. **Hold test ("Set & disconnect"):** pick a far-away spot, press **Set & disconnect (test hold)** in Step 3, then unplug the phone (do NOT press Stop). Watch Maps at 1, 5, 10, 30, and 60 minutes and note the exact minute the blue dot snaps back to your real location — that is how long the spot holds on your iOS version. On iOS 16 it may hold up to about an hour; on iOS 17+ it most likely snaps back within seconds. Restarting the phone always clears it.

## iPhone companion app

The Transporter iPhone app (`Rtumma756/transporter-ios`) drives this tool from the phone over Wi-Fi. It cannot change the system GPS by itself — it tells this desktop tool where to put the phone, and the desktop does it through Apple's developer location service.

- **Discovery:** the desktop advertises `_transporter._tcp` with Bonjour on port **8471** (needs the `zeroconf` package, installed by `start.bat`). If Bonjour fails, type the PC's address by hand in the app — the desktop prints it at startup.
- **Protocol:** plain JSON over HTTP. `GET /status`, `POST /teleport {"latitude", "longitude"}`, `POST /route {"points": [{"latitude", "longitude"}, …], "speed_mps": 1.4, "loop": false}`, `POST /stop {}`. Every call returns `{"status": "ok", "app": "Transporter Desktop", "version": "0.1.0", "simulating": true/false, "current": {"latitude", "longitude"} | null}`; errors return `{"error": "…"}`. Teleport replaces a running route; route replaces a teleport; Stop cancels everything and restores real GPS.
- **The web UI** uses the same engine through `/api/*` endpoints (Step 1 Connect, spots, geocode, GPX).

## macOS setup (secondary)

macOS is supported, but Windows is the primary target — the steps above are written for Windows.

1. Install Xcode (free, App Store) and run any app on the phone once — this provisions the Developer Disk Image and the developer tunnel. (The native tunnel piggybacks on Apple's `remoted`; Xcode installed once is the reliable way to have it.)
2. Python 3.10+ (comes with macOS, or `brew install python`).
3. Download / clone as above.
4. Double-click **`start.command`** (first launch: right-click → Open, to clear Gatekeeper). The web UI opens at http://127.0.0.1:8471.

## For developers

```
transporter/
  geo.py       # haversine, bearings, route stepping (pure math, unit-tested)
  gpx.py       # GPX parse/build
  spots.py     # saved spots (per-user JSON)
  device.py    # pymobiledevice3 CLI checks + live DVT/classic session
  engine.py    # simulation state machine + movement worker
  server.py    # stdlib HTTP server + JSON API + phone protocol + Bonjour
  web/         # single-page UI (Leaflet + OpenStreetMap)
```

Key facts, all verified against pymobiledevice3 **11.69.0**:

- `developer dvt simulate-location set -- LAT LON` keeps the session open until interrupted — so the app holds **one** DVT session (`LocationSimulation` channel `com.apple.instruments.server.services.LocationSimulation`) and calls `set` per tick.
- iOS 17.4+: userspace RSD tunnel (`establish_userspace_rsd`); macOS fallback: native tunnel (`establish_native_rsd`).
- iOS 16: classic lockdown service `DtSimulateLocation` (`com.apple.dt.simulatelocation`) after `mounter auto-mount`.
- `developer dvt simulate-location play route.gpx` and `clear` exist; the app uses `clear` on Stop.
- On Windows, pymobiledevice3 talks to iTunes' Apple Mobile Device Service at `127.0.0.1:27015` — that's why iTunes (Apple's installer) is required.
- Movement loops wait 1 second before the first tick, so the position set by Start/Teleport is what the phone holds until movement actually begins.

Run the tests (no device needed — the device layer is mocked):

```bash
python -m unittest discover -s tests -v
```

## Free forever

MIT licence. No account, no licence server, no telemetry, no ads. If Apple changes the developer service, the fix belongs in pymobiledevice3 upstream — this tool pins a minimum version (`pymobiledevice3>=11.69.0`) and will be updated to match.
