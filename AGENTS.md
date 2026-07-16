# AGENTS.md — CY-1121 Arcade Controller Diagnostic Tool

## Mission

Build a small, dependable diagnostic application for a **CY-1121 USB arcade controller encoder**.

The tool must determine whether every physical control is producing an input event, with special attention to the **six left-side action buttons**, which currently appear unresponsive in games and menus.

The main question is not merely “does the button work?” It is:

> When each left-side button is pressed, does the CY-1121 emit no event, the wrong event, a duplicate event, an axis/hat event instead of a button event, a keyboard event, or an event that conflicts with another control?

The diagnostic must inspect the controller below the RetroPie/EmulationStation mapping layer wherever possible. This is intended to distinguish:

1. A failed button, wire, ground chain, harness, or encoder input.
2. A valid raw signal that RetroPie or EmulationStation maps incorrectly.
3. A button represented as an unexpected Linux input type.
4. Two physical controls producing the same logical event.
5. Player 1 and Player 2 controls being exposed through one USB device.
6. A hotkey or frontend configuration conflict.

Do not assume the six suspect controls are standard gamepad buttons. Record what the operating system actually reports.

---

## Background

The cabinet has:

- Two joysticks.
- Six action buttons on the left side.
- Six action buttons on the right side.
- Player 1 and Player 2 buttons.
- A CY-1121 encoder connected through one USB port.

The six left-side action buttons do not currently respond as expected.

The CY-1121 may expose both player control sets through a single USB device. On Linux and RetroPie, that can create mapping discrepancies because the full panel may be interpreted as one controller rather than two independent controllers.

Potential software-side causes include:

- Incorrect EmulationStation input mapping.
- Player 1 and Player 2 controls sharing one logical device.
- A left-side control appearing as an axis, hat, keyboard key, or unusual button code.
- Multiple physical buttons producing the same event code.
- A hotkey collision.
- Existing stale or incorrect EmulationStation configuration.
- RetroArch remapping that differs from EmulationStation mapping.

The diagnostic application must operate independently of these frontend mappings as much as possible.

---

## Target Environment

Primary target:

- Raspberry Pi or Linux-based RetroPie installation.
- Python 3.9 or newer.
- Run from a terminal, preferably outside EmulationStation.
- USB access through Linux input interfaces.

Development may occur on another Linux computer, but the final tool must be portable to RetroPie.

Do not require root for normal operation unless Linux device permissions make it unavoidable. If permissions fail, print an exact, useful explanation.

Windows support is optional and must not compromise the Linux implementation.

---

## Deliverables

Create the following:

```text
cy1121-diagnostics/
├── AGENTS.md
├── README.md
├── requirements.txt
├── cy1121_test.py
├── cy1121/
│   ├── __init__.py
│   ├── devices.py
│   ├── events.py
│   ├── session.py
│   ├── analysis.py
│   ├── display.py
│   └── report.py
├── tests/
│   ├── test_event_normalization.py
│   ├── test_duplicate_detection.py
│   ├── test_stuck_input_detection.py
│   ├── test_session_analysis.py
│   └── fixtures/
│       ├── normal_controller.json
│       ├── duplicate_buttons.json
│       ├── axis_as_button.json
│       └── missing_left_buttons.json
└── sample-reports/
    └── README.md
```

The implementation may use fewer modules if that makes the project clearer, but it must remain maintainable and testable.

---

## Preferred Input Backends

Use the following backend order on Linux:

1. **python-evdev**
   - Primary source of truth.
   - Reads Linux `/dev/input/event*` events.
   - Captures `EV_KEY`, `EV_ABS`, `EV_REL`, and other event types.
   - Preserves raw event type, code, value, timestamp, and source device.

2. **Linux joystick API**
   - Optional secondary view through `/dev/input/js*`.
   - Useful for comparing the simplified joystick interpretation with raw evdev events.
   - May use `pygame`, `inputs`, or direct joystick API access.

3. **libinput or `evtest` output**
   - Optional troubleshooting aid.
   - Do not make shell parsing of `evtest` the core implementation.

A button may be invisible to a high-level gamepad library while still appearing through evdev. Therefore, do not rely only on Pygame.

Suggested dependency:

```text
evdev>=1.7
```

Avoid large GUI frameworks. A terminal interface is preferable.

---

## Command-Line Interface

The main command must be:

```bash
python3 cy1121_test.py
```

Support these options:

```bash
python3 cy1121_test.py --list-devices
python3 cy1121_test.py --device /dev/input/event5
python3 cy1121_test.py --auto
python3 cy1121_test.py --guided
python3 cy1121_test.py --monitor
python3 cy1121_test.py --duration 60
python3 cy1121_test.py --output report.json
python3 cy1121_test.py --output report.json --text-output report.txt
python3 cy1121_test.py --include-keyboards
python3 cy1121_test.py --debug
```

### Required command behavior

#### `--list-devices`

List candidate Linux input devices with:

- Device path.
- Device name.
- Physical path.
- Unique identifier, when available.
- USB vendor ID.
- USB product ID.
- Version.
- Supported event types.
- Number of key/button codes.
- Number of absolute axes.
- Whether it looks like a joystick, keyboard, mouse, or hybrid device.

Do not filter solely by the string `CY-1121`. Cheap encoders may report generic names such as:

- `USB Gamepad`
- `Generic USB Joystick`
- `DragonRise Inc. Generic USB Joystick`
- `HID-compliant game controller`
- Another generic HID name

#### `--auto`

Select the most plausible arcade encoder automatically.

If multiple candidates exist, show them and ask the user to choose. Never silently select a normal keyboard when an arcade device cannot be identified.

#### `--monitor`

Continuously print all raw and normalized input events until interrupted.

Example display:

```text
12.384s  /dev/input/event5  EV_KEY  BTN_SOUTH  code=304  value=1  PRESS
12.497s  /dev/input/event5  EV_KEY  BTN_SOUTH  code=304  value=0  RELEASE
```

For unusual signals, retain the numeric code even when Linux has no friendly label.

#### `--guided`

Run the structured cabinet test described below.

---

## Device Discovery Requirements

Input discovery must account for a single physical CY-1121 appearing as:

- One event device.
- Multiple event devices.
- One joystick and one keyboard-like event device.
- Several interfaces belonging to the same USB parent.
- A composite HID device.

Group related interfaces when possible using:

- `/sys/class/input/...`
- Physical path.
- USB vendor/product IDs.
- Parent USB device path.
- Device name.
- `uniq` or `phys` values.

The report must explain whether the controller appears to expose:

- One gamepad device.
- Multiple logical devices.
- A gamepad/keyboard hybrid.
- Two controllers merged into one device.
- An ambiguous collection of interfaces.

Do not hard-code a vendor ID or product ID unless it has first been observed and documented. The same model may be sold with different USB descriptors.

---

## Guided Test Workflow

The guided test must be simple enough to operate while standing at the cabinet.

### Phase 1: Baseline

1. Ask the user to release every joystick and button.
2. Observe input for at least three seconds.
3. Record:
   - Inputs already held.
   - Noisy axes.
   - Rapidly repeating events.
   - A button permanently reporting `1`.
   - An axis not centered.
4. Warn about stuck or floating inputs before continuing.

### Phase 2: Automatic Discovery Pass

Prompt:

```text
Press each cabinet control once, in any order.
Do not hold combinations.
Press Enter when finished.
```

Record every distinct input emitted.

Produce a live table:

```text
Event ID   Type      Code       Current   Presses   Releases   Sources
E01        EV_KEY    BTN_SOUTH  released  1         1          event5
E02        EV_ABS    ABS_X      centered  4         n/a        event5
E03        EV_KEY    KEY_A      released  1         1          event6
```

### Phase 3: Named Control Pass

Guide the user through controls individually.

Default sequence:

```text
Player 1 joystick: Up, Down, Left, Right
Player 1 buttons: 1, 2, 3, 4, 5, 6
Player 1 Start

Player 2 joystick: Up, Down, Left, Right
Player 2 buttons: 1, 2, 3, 4, 5, 6
Player 2 Start
```

Because the cabinet’s physical orientation may not correspond to “Player 1” and “Player 2,” also ask whether each bank is physically on the **left** or **right**.

Store physical labels separately from logical labels:

```json
{
  "physical_location": "left",
  "control": "button_1",
  "expected_player": 1
}
```

For each requested control:

1. Wait for all controls to return to neutral.
2. Display `Press LEFT BUTTON 1`.
3. Capture all events within a configurable window.
4. Require a release event where applicable.
5. Ask for a second press to confirm repeatability.
6. Record every event caused by the action, not merely the first one.
7. Detect whether pressing one physical button produces multiple simultaneous events.
8. Allow retry, skip, or mark as physically unavailable.

### Phase 4: Suspect Left-Side Test

Perform a more rigorous test for each of the six left-side action buttons.

For every button:

- Capture two normal taps.
- Capture one two-second hold.
- Capture release.
- Compare the raw event stream against the corresponding right-side button.
- Report whether it produces:
  - No event.
  - A normal `EV_KEY` button event.
  - A keyboard key event.
  - An axis change.
  - A hat/D-pad event.
  - Multiple events.
  - A duplicate of another cabinet control.
  - Only a press with no release.
  - Only a release with no press.
  - Rapid auto-repeat.
  - Different event codes on successive presses.
  - A signal on a different logical input interface.
  - An event suppressed by the high-level joystick API but visible in evdev.

### Phase 5: Combination and Hotkey Test

Test likely conflict combinations:

- Player 1 Start plus each left button.
- Player 2 Start plus each left button.
- The configured Select/Coin button plus each left button, if one exists.
- Both Start buttons.
- One left button plus its right-side counterpart.

The raw diagnostic must not declare a RetroPie hotkey conflict purely because a combination emits events. Instead:

- Report the raw events.
- Explain that a hotkey conflict exists in software only if the raw button works alone but a frontend consumes or reinterprets it.
- Provide a separate frontend checklist in the report.

---

## Event Capture Model

Every raw event record must include:

```json
{
  "timestamp_monotonic": 123.456,
  "timestamp_wall_clock": "2026-07-12T00:00:00+02:00",
  "device_path": "/dev/input/event5",
  "device_name": "Generic USB Joystick",
  "event_type": 1,
  "event_type_name": "EV_KEY",
  "event_code": 304,
  "event_code_name": "BTN_SOUTH",
  "value": 1,
  "value_name": "PRESS"
}
```

Normalize values without discarding raw values.

For `EV_KEY`:

- `0` = release.
- `1` = press.
- `2` = repeat.

For `EV_ABS`:

- Preserve minimum, maximum, fuzz, flat, and resolution.
- Calculate normalized position.
- Detect center and direction transitions.
- Do not assume axes range from `-32768` to `32767`.

For hat switches:

- Preserve `ABS_HAT0X`, `ABS_HAT0Y`, and any additional hats.

For keyboard-like interfaces:

- Preserve `KEY_*` events.
- Do not ignore them merely because they are not `BTN_*` events.

Ignore `EV_SYN` in the normal display, but preserve packet boundaries internally when useful.

---

## Required Analysis

The final report must classify each physical control with one of these statuses:

- `PASS`
- `NO_SIGNAL`
- `DUPLICATE_SIGNAL`
- `MULTIPLE_SIGNALS`
- `UNUSUAL_EVENT_TYPE`
- `PRESS_WITHOUT_RELEASE`
- `RELEASE_WITHOUT_PRESS`
- `INTERMITTENT`
- `STUCK_ACTIVE`
- `NOISY`
- `FRONTEND_MAPPING_SUSPECTED`
- `UNTESTED`

### No signal

A requested control produced no event on any monitored interface.

Interpretation:

- Likely wiring, ground, microswitch, harness, connector, or encoder-input issue.
- The tool must not claim which physical component failed.

### Duplicate signal

Two different physical controls consistently produce the same tuple:

```text
(device, event_type, event_code)
```

Flag this strongly because it may indicate:

- Two wires connected to the same encoder input.
- Firmware-level multiplexing.
- A mapping problem above the raw layer.
- The CY-1121 intentionally presenting merged controls.

### Multiple signals

One physical action produces more than one meaningful event.

Examples:

- `BTN_SOUTH` and `KEY_A`.
- One button plus an axis movement.
- Pressing a button activates two button codes.

### Unusual event type

A physical action button is reported as:

- `EV_ABS`.
- `EV_REL`.
- A keyboard `KEY_*` code.
- A hat direction.
- An unknown event code.

This is a central requirement. The six left-side buttons may be active but sending something unexpected.

### Intermittent

Repeated tests of the same physical control do not produce the same result.

### Frontend mapping suspected

Use this only when:

- The raw Linux event is stable and unique.
- The button works in this diagnostic.
- The user reports it fails in EmulationStation, RetroArch, or a game.

The report should then point toward configuration rather than hardware.

---

## Cross-Backend Comparison

When both evdev and a joystick backend are available, compare them.

Example finding:

```text
LEFT BUTTON 4:
- evdev: EV_KEY KEY_C, press and release detected
- joystick API: no button event detected
- conclusion: controller is active, but the control is exposed through a
  keyboard-like HID interface rather than the joystick interface
```

This comparison is especially valuable for composite USB devices.

Do not double-count a physical action merely because two APIs expose the same underlying event.

---

## Live Terminal Display

Use a clear terminal interface that works over SSH.

Suggested summary:

```text
CY-1121 CABINET INPUT TEST
Device group: Generic USB Joystick
Interfaces: /dev/input/event5, /dev/input/event6, /dev/input/js0

CONTROL             RAW EVENT                 RESULT
Left joystick up    event5 ABS_Y=-1            PASS
Left button 1       event5 BTN_SOUTH           PASS
Left button 2       event6 KEY_A               UNUSUAL_EVENT_TYPE
Left button 3       —                          NO_SIGNAL
Left button 4       event5 BTN_EAST            PASS
Left button 5       event5 BTN_EAST            DUPLICATE_SIGNAL
Left button 6       event5 BTN_TL2 press only  PRESS_WITHOUT_RELEASE
```

Terminal colors may be used when supported, but the text must remain understandable without color.

---

## Reports

Generate both JSON and human-readable text reports.

### JSON report

Include:

- Tool version.
- Date and time.
- Hostname.
- Operating system.
- Python version.
- Command-line arguments.
- Device metadata.
- Related input interfaces.
- Raw test events.
- Physical-to-logical mapping.
- Duplicate mappings.
- Missing controls.
- Unusual event types.
- Stuck or noisy inputs.
- Cross-backend differences.
- Overall conclusion.
- Recommended next steps.

### Text report

Begin with a concise result such as:

```text
RESULT: The CY-1121 is producing raw signals for 4 of the 6 left-side
buttons. Left buttons 2 and 5 produce no event on any monitored interface.
Left button 3 is active but appears as keyboard code KEY_C rather than a
gamepad button. This points to two probable hardware/input failures and one
software mapping discrepancy.
```

Recommendations must be conditional and evidence-based.

Examples:

- If no raw signal exists:
  - Power down the cabinet.
  - Check the shared ground daisy chain.
  - Reseat the signal connector.
  - Swap the suspect button’s signal lead with a known-good encoder input.
  - Test continuity.
- If a stable raw signal exists:
  - Reconfigure EmulationStation.
  - Inspect RetroArch input assignments.
  - Check hotkey assignment.
  - Reset stale EmulationStation input configuration if appropriate.
- If duplicate raw signals exist:
  - Check whether two wires share an encoder terminal.
  - Verify the harness pinout.
  - Determine whether the encoder firmware merges the controls.
- If the input appears on a keyboard-like interface:
  - Map that key explicitly or replace the encoder with one that exposes controls more conventionally.

Do not automatically modify RetroPie configuration files.

---

## RetroPie and EmulationStation Guidance

Include a troubleshooting appendix in `README.md` and the text report.

### Re-map in EmulationStation

Document this general workflow:

1. Open the EmulationStation main menu.
2. Choose **Configure Input**.
3. Hold a button to begin controller detection.
4. Map every required direction and action.
5. Skip unavailable controls by holding a previously mapped button.
6. Verify that the intended physical control is mapped to each logical action.

Menu wording varies by RetroPie and EmulationStation version, so do not hard-code one UI path as universally correct.

### Check hotkey assignment

Recommend using a dedicated Select/Coin-style button as the hotkey enable control rather than one of the six normal gameplay buttons.

Explain:

- A raw button that works in the diagnostic but fails only during certain combinations may be consumed by RetroArch’s hotkey behavior.
- The diagnostic cannot prove a software hotkey collision without examining the active configuration.
- Do not change hotkey settings automatically.

### Reset existing mappings

Explain that stale mappings may be cleared through RetroPie configuration tools or by backing up and removing the relevant EmulationStation input configuration.

Safety requirements:

- Never delete configuration without confirmation.
- Always create a timestamped backup.
- Print the exact file affected.
- Keep reset functionality out of the initial diagnostic tool unless implemented later as an explicit, separate command.

Likely configuration locations may include:

```text
~/.emulationstation/es_input.cfg
/opt/retropie/configs/all/emulationstation/es_input.cfg
/opt/retropie/configs/all/retroarch.cfg
```

Locations vary. Detect rather than assume.

---

## Optional Configuration Inspection

Add a read-only command:

```bash
python3 cy1121_test.py --inspect-retropie-config
```

It may:

- Locate common EmulationStation and RetroArch configuration files.
- Parse mappings without modifying them.
- Show which event names, joystick indexes, buttons, axes, or keys are assigned.
- Flag duplicate mappings.
- Flag a gameplay button assigned as hotkey enable.
- Compare observed raw inputs with configured mappings.
- Redact unrelated sensitive data if any is encountered.

This is optional for the first implementation but should be designed into the architecture.

---

## Safety and Reliability

- The tool is read-only with respect to controller and RetroPie configuration.
- Never write to `/dev/input`.
- Never alter mappings automatically.
- Handle `Ctrl+C` cleanly.
- Close all device descriptors.
- Recover gracefully if the USB device disconnects.
- Report permission errors clearly.
- Do not crash on unknown event codes.
- Do not assume only one joystick exists.
- Do not assume `js0` corresponds to `event0`.
- Do not assume left-side controls belong to Player 1.
- Do not treat lack of Pygame events as proof of hardware failure.
- Use monotonic time for event timing.
- Avoid busy-wait loops.

---

## Permissions Guidance

If `/dev/input/event*` cannot be opened, print guidance such as:

```text
The current user cannot read /dev/input/event5.

Temporary test:
    sudo python3 cy1121_test.py --device /dev/input/event5 --guided

Preferred fix:
    add the user to the appropriate input-access group or install a narrowly
    scoped udev rule, then log out and back in.
```

Do not automatically edit groups or udev rules.

---

## Testability

The core analyzer must accept prerecorded event sequences so tests do not require physical hardware.

Create fixtures for:

1. A normal controller where every control emits a unique `EV_KEY`.
2. Two physical buttons emitting the same code.
3. A physical action button emitted as `ABS_HAT0X`.
4. Six left buttons producing no events.
5. A button with press but no release.
6. A stuck input present during baseline.
7. A composite device where action buttons appear on a keyboard interface.
8. An intermittent button producing an event only once in three attempts.

Tests must verify:

- Event normalization.
- Press/release pairing.
- Duplicate detection.
- Multiple-signal detection.
- Stuck-input detection.
- Intermittency detection.
- Device grouping.
- Report classification.
- Unknown code handling.

Use `pytest`.

---

## Coding Standards

- Python type hints throughout.
- Dataclasses or typed models for events, controls, attempts, devices, and findings.
- Small functions with clear responsibilities.
- No global mutable state.
- Logging through Python’s `logging` module.
- Human-readable errors.
- Deterministic report output where practical.
- UTF-8 files.
- `pathlib` for filesystem paths.
- `argparse` for CLI parsing unless a lightweight alternative is clearly justified.
- Avoid unnecessary dependencies.
- Add docstrings for public functions and non-obvious analysis logic.

Recommended checks:

```bash
python3 -m pytest
python3 -m compileall .
python3 cy1121_test.py --help
```

Optional:

```bash
ruff check .
mypy cy1121
```

---

## Implementation Order

### Sprint 1 — Raw monitor

- Enumerate Linux input devices.
- Identify likely arcade controller interfaces.
- Monitor and print raw evdev events.
- Export raw events to JSON.

### Sprint 2 — Guided mapping

- Add named physical-control workflow.
- Capture repeated taps and holds.
- Build physical-to-raw mapping.
- Add left-versus-right comparisons.

### Sprint 3 — Analysis

- Detect no signal.
- Detect duplicates.
- Detect multiple signals.
- Detect unusual event types.
- Detect stuck, noisy, incomplete, and intermittent signals.
- Generate clear conclusions.

### Sprint 4 — Cross-backend and RetroPie inspection

- Compare evdev with joystick API.
- Detect composite controller interfaces.
- Add read-only EmulationStation/RetroArch configuration inspection.
- Compare observed controls with configured mappings.

---

## Definition of Done

The project is complete when a user can run:

```bash
python3 cy1121_test.py --auto --guided --output cy1121-report.json
```

and determine, for every cabinet control:

1. Whether any raw Linux input event was emitted.
2. Which physical or logical USB interface emitted it.
3. The raw event type, code, and value.
4. Whether the event is stable and repeatable.
5. Whether another control emits the same event.
6. Whether a left-side button is masquerading as an axis, hat, or keyboard key.
7. Whether the evidence points primarily toward hardware/wiring or software mapping.
8. What to test next without blindly replacing parts or deleting configuration.

The six left-side buttons are the priority. Do not declare them dead until every related event interface has been monitored at the raw evdev level. Cheap USB encoders enjoy disguising perfectly valid signals as something ridiculous; the tool’s job is to catch them in the act.
