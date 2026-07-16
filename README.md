# CY-1121 Arcade Controller Diagnostic Toolkit

Diagnostic tools for **SJ@JX CY-1121**-style USB arcade encoders — the cheap
"zero-delay" two-player encoder boards commonly used in DIY MAME/RetroPie
cabinets. If a bank of buttons or a joystick appears dead in your frontend,
this toolkit tells you, at the raw USB/input level, whether it's a genuine
hardware/wiring fault or just an unconfigured mapping — **before** you start
desoldering anything.

## The quirk that causes most "dead button" reports

These encoders commonly expose the panel as **two separate logical USB
gamepads** on one cable — one for the left half of the panel, one for the
right half — rather than one 12-button pad. A frontend or game configured
for only "controller 1" will see an entire bank (often the left six buttons
and stick) as completely unresponsive, even though every wire and switch is
fine. This toolkit is built specifically to catch that.

See **[CONTROLS.md](CONTROLS.md)** for the bench-verified control map and
copy-pasteable setup instructions for EmulationStation, RetroArch, MAME,
Godot, and generic Windows/Steam games.

## What's included

| Tool | Platform | Purpose |
|---|---|---|
| `cy1121_test.py` + `cy1121/` package | Linux / RetroPie | Primary, read-only diagnostic. Reads raw `/dev/input/event*` data beneath EmulationStation/RetroArch and classifies every control. |
| `cy1121_win_test.py` | Windows | Bench diagnostic (pygame/SDL) for testing the encoder before it goes in the cabinet: live monitor and a guided, prompted test with a JSON report. |
| `cy1121_panel_ui.py` | Windows | Realtime visual panel — a picture of the cabinet layout that lights up each control as you press it. Fastest way to confirm "does this thing work at all." |
| `CONTROLS.md` | Any | Verified physical-to-logical control map plus setup instructions per frontend/engine. |
| `tests/` | Any | Pytest suite for the analysis engine, driven by prerecorded event fixtures — no hardware required. |

The Linux and Windows tools are independent implementations (evdev vs.
pygame/SDL) that don't share code, because the two platforms expose
fundamentally different input layers. Both aim at the same goal: report what
the hardware actually sent, not what a frontend interpreted.

## Why raw-level diagnosis matters

A button can be physically fine and still "not work" for several different
reasons, each requiring a different fix:

1. The switch, wire, harness, or shared ground has actually failed → hardware fix.
2. The signal is fine but arrives on a second logical device the frontend never configured → remap, no hardware fix.
3. The button is exposed as a keyboard key, axis, or hat instead of a normal button → remap or replace the encoder.
4. Two physical buttons produce the identical signal → wiring or firmware issue.
5. A frontend hotkey is silently eating a working button's input → reconfigure the hotkey.

Everything in this toolkit is designed to tell these apart instead of just
reporting "no input detected."

## Quick start — Linux / RetroPie (primary target)

```bash
python3 -m venv .venv
. .venv/bin/activate
python3 -m pip install -r requirements.txt
python3 cy1121_test.py --list-devices
python3 cy1121_test.py --auto --guided --output cy1121-report.json --text-output cy1121-report.txt
```

Run outside EmulationStation when possible, so the frontend isn't also
consuming the same events. The tool never writes to `/dev/input` and never
changes RetroPie configuration.

Other useful invocations:

```bash
python3 cy1121_test.py --device /dev/input/event5 --monitor
python3 cy1121_test.py --auto --monitor --duration 60
python3 cy1121_test.py --auto --guided --include-keyboards
python3 cy1121_test.py --inspect-retropie-config
```

`--auto` selects only joystick-like candidates by default and never silently
falls back to an ordinary keyboard; add `--include-keyboards` to consider
keyboard-only interfaces. If several plausible encoder groups are found, it
lists them and asks you to choose. Devices are grouped conservatively using
sysfs USB parent, physical path, and descriptor data, since a single encoder
can appear as several interfaces.

### Guided test workflow

The guided workflow (`--guided`) runs:

1. A three-second release baseline to catch stuck or noisy inputs before testing starts.
2. An open discovery pass — press everything once, in any order.
3. Two taps for every named control, to confirm repeatability.
4. A two-second hold/release specifically for each left-side button (the usual suspects).
5. A raw combination pass to surface hotkey-style conflicts.

A control can be skipped with `s` at any prompt. Every recorded event keeps
monotonic and wall-clock timestamps, the raw Linux event type/code/value, a
friendly label when one exists, and axis range metadata — nothing is
discarded because it looked unimportant.

### Report statuses

Each control is classified as one of:

`PASS`, `NO_SIGNAL`, `DUPLICATE_SIGNAL`, `MULTIPLE_SIGNALS`,
`UNUSUAL_EVENT_TYPE`, `PRESS_WITHOUT_RELEASE`, `RELEASE_WITHOUT_PRESS`,
`INTERMITTENT`, `STUCK_ACTIVE`, `NOISY`, `FRONTEND_MAPPING_SUSPECTED`,
`UNTESTED`.

- **`NO_SIGNAL`** — no monitored interface emitted anything for that control.
  This is evidence to inspect wiring, the shared ground daisy-chain, the
  switch, the harness, and the encoder input — it does not by itself identify
  which one failed.
- **`DUPLICATE_SIGNAL`** — two different physical controls consistently
  produce the same `(device, event_type, event_code)` tuple. Usually two
  wires on the same encoder terminal, or a merged control by design.
- **`UNUSUAL_EVENT_TYPE`** — a button is alive but arrives as a keyboard key,
  axis, or hat rather than a normal button event. Very common on cheap
  encoders; a working button that "does nothing" in-game is often this.
- **`FRONTEND_MAPPING_SUSPECTED`** — only used when the raw signal is stable
  and unique here, but the user reports it fails in EmulationStation,
  RetroArch, or a game. Points at configuration, not hardware.

If a `/dev/input/event*` device can't be opened, the tool prints an exact
temporary `sudo` command and recommends adding the user to the right input
group or installing a narrowly scoped udev rule — it never changes
permissions or groups itself.

`--inspect-retropie-config` is read-only and searches common
`es_input.cfg`/`retroarch.cfg` locations to compare configured mappings
against what was actually observed. It never modifies or deletes a
configuration file.

## Getting the encoder working on Ubuntu specifically

RetroPie's image handles most of this for you; a general Ubuntu desktop or
server install usually doesn't, and these are the issues that most often get
mistaken for a dead button on Ubuntu:

- **Permission denied opening `/dev/input/event*`.** Ubuntu's systemd-logind
  normally grants the active graphical/console session an ACL on input
  devices automatically, but udev's hardware database sometimes fails to
  recognize a cheap encoder as a joystick, so that ACL never gets applied —
  and it never applies at all over a plain SSH session with no active seat.
  This repo includes a ready-to-install rule:

  ```bash
  sudo cp udev/99-cy1121-arcade.rules /etc/udev/rules.d/
  sudo udevadm control --reload-rules && sudo udevadm trigger
  # unplug and replug the encoder afterward
  ```

  It matches the `idVendor`/`idProduct` documented in CONTROLS.md; check
  yours with `lsusb` and edit the file if different. If you'd rather not use
  udev rules, add yourself to the `input` group and log out and back in:
  `sudo usermod -aG input $USER`.

- **Input that looks intermittent.** Linux's default USB power management
  can autosuspend a cheap encoder, which looks exactly like a flaky button.
  The udev rule above disables autosuspend for this device specifically; for
  a quick one-off test you can disable it globally with
  `sudo sh -c 'echo -1 > /sys/module/usbcore/parameters/autosuspend'`
  (not persistent across reboots).

- **Confirm with stock tools first.** `sudo apt install joystick evtest
  jstest-gtk` gets you `jstest` and `evtest` for the command line and
  `jstest-gtk` for a quick GUI view. If a control is invisible to those
  tools too, that's independent confirmation the problem isn't specific to
  this toolkit — and `jstest-gtk` is a fast visual way to confirm the
  left/right bank split described in CONTROLS.md, since it shows each
  logical `/dev/input/js*` device separately.

- **Steam Input can silently intercept the pad.** If Steam is also running
  on the machine, it may grab this encoder and remap or hide it from a
  non-Steam game, which looks identical to a mapping problem in the game
  itself. In Steam's controller settings, set it to "Gamepad" or disable
  Steam Input for that specific controller so games see the same raw device
  this toolkit reports on.

- **`pip install evdev` fails to build.** It compiles a small C extension
  against kernel headers; install `sudo apt install python3-dev` first if
  the build fails.

## Quick start — Windows (bench testing)

Useful for testing an encoder on a normal PC before wiring it into the
cabinet, or for reproducing a cabinet issue somewhere more convenient than
standing at the machine.

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements-windows.txt

# Live feed of every press/release, with which logical pad it came from
.venv\Scripts\python cy1121_win_test.py --monitor

# Guided, prompted test of every cabinet control with a JSON report
.venv\Scripts\python cy1121_win_test.py --output report.json

# Realtime visual panel — lights up each control as you press it
.venv\Scripts\python cy1121_panel_ui.py
```

`cy1121_win_test.py` watches **every** joystick device Windows exposes
simultaneously, which is what reveals a control landing on an unexpected
logical pad. `cy1121_panel_ui.py` mirrors the physical panel layout (two
sticks, six buttons per side, Select/1P/2P) and highlights unmapped signals
in an "other inputs" strip at the bottom, so a control wired somewhere
unexpected is never silently invisible. Pass `--swap` if your left/right
banks land on opposite pad indices from the default.

Observed descriptor for one SJ@JX CY-1121 sample (2026-07): USB
`VID_0810 PID_E001`, name "Twin USB Gamepad", two HID game-controller
collections, each with 10 buttons, 2 axes, no hats. Joystick directions
arrive as axis events, not a hat. Other units/batches may differ slightly —
always confirm with `--list-devices`/`--monitor` rather than assuming.

## RetroPie and EmulationStation troubleshooting

If a control is stable and unique in the raw diagnostic but still fails in
a frontend:

1. Open the EmulationStation main menu → **Configure Input**.
2. Hold a button to begin controller detection.
3. Map every direction and action, verifying the intended physical control
   triggers the intended logical action.
4. Skip unavailable controls by holding a previously mapped button.

Because the CY-1121 typically exposes two logical controllers, **run this
twice** — once per bank — or half the panel stays unconfigured. See
[CONTROLS.md](CONTROLS.md) for the exact button indices and a RetroArch
Port/Device-Index note for when players come out swapped.

Also check RetroArch's hotkey enable setting: prefer a dedicated
Select/Coin-style button rather than one of the six gameplay buttons, since
a working raw button can appear to "not work" in a game if RetroArch is
consuming it as a hotkey.

Menu wording varies by RetroPie/EmulationStation version. Before resetting
any stale mapping, back up the exact configuration file first — this
toolkit deliberately includes no automatic reset/delete command.

## Development

```bash
python3 -m pytest
python3 -m compileall .
python3 cy1121_test.py --help
```

Tests run against prerecorded event fixtures in `tests/fixtures/` and need
no physical hardware — they cover event normalization, duplicate/multiple-
signal detection, stuck-input detection, and report classification.

## Project layout

```text
cy1121_test.py          Linux CLI entry point
cy1121/                 Linux diagnostic engine (devices, events, session, analysis, display, report)
cy1121_win_test.py      Windows bench diagnostic (monitor + guided workflow)
cy1121_panel_ui.py      Windows realtime visual panel tester
CONTROLS.md             Verified control map + per-frontend/engine setup instructions
tests/                  Pytest suite and JSON fixtures
udev/                   Optional udev rule for Ubuntu permissions/autosuspend
sample-reports/         Where generated reports land (not checked in; see its README)
```

## Safety notes

- Read-only with respect to the controller and any frontend configuration.
- Never writes to `/dev/input`, never edits EmulationStation/RetroArch config.
- Handles `Ctrl+C` cleanly and closes all device handles.
- Does not assume `js0` corresponds to `event0`, or that left-side controls
  belong to "Player 1" — physical location and logical assignment are
  tracked separately throughout.

## Contributing

Issues and pull requests are welcome, especially reports of CY-1121 (or
similar encoder) descriptors that differ from the one documented here —
USB vendor/product ID, button/axis counts, and how the panel splits across
logical devices. Please include the tool's `--list-devices` output.

## License

MIT — see [LICENSE](LICENSE).
