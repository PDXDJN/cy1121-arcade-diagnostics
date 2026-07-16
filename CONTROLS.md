# CY-1121 Cabinet Control Mapping

Verified by live bench test on Windows, 2026-07-16, using `cy1121_win_test.py` and
`cy1121_panel_ui.py`. Every control below produced a clean, repeatable press/release.

## The one fact that explains everything

The encoder presents itself as **two separate USB game controllers** on one cable
(USB `VID_0810 PID_E001`, both named "Twin USB Gamepad"). The **left half of the
panel is one controller and the right half is the other.** Any game or frontend that
is only configured for "controller 1" will see half the panel as dead. Configure
**both** controllers and everything works.

On the test PC the left bank enumerated as the *second* controller (`joy1`) and the
right bank as the *first* (`joy0`). Enumeration order can differ per machine and per
boot — always identify a bank by pressing one of its buttons, never by assuming order.

## Full control map

SDL, pygame, RetroArch, and most emulators count buttons from **0**. Windows
(`joy.cpl`, DirectInput games) counts from **1** — the same physical button, one
number apart.

| Physical control    | Controller     | SDL/pygame       | Windows/DirectInput |
|---------------------|----------------|------------------|---------------------|
| Left joystick       | left-bank pad  | axis 0 (X), axis 1 (Y) | X/Y axis      |
| Left buttons 1–6    | left-bank pad  | buttons 0–5      | buttons 1–6         |
| Select              | left-bank pad  | button 8         | button 9            |
| 1P Start            | left-bank pad  | button 9         | button 10           |
| Right joystick      | right-bank pad | axis 0 (X), axis 1 (Y) | X/Y axis      |
| Right buttons 1–6   | right-bank pad | buttons 0–5      | buttons 1–6         |
| 2P Start            | right-bank pad | button 9         | button 10           |

Axes are digital at full deflection: X = −1.0 left / +1.0 right, Y = −1.0 up /
+1.0 down, ~0.0 centered. No hat switches. Each pad reports 10 buttons; buttons
6 and 7 on both pads (and 8 on the right pad) are unused encoder inputs — spare
terminals if you ever add more buttons.

## RetroPie / EmulationStation (the cabinet)

1. From the EmulationStation main menu choose **Configure Input**.
2. Hold a **left-bank** button to configure the left controller. Map D-pad/stick
   directions from the left joystick, the six action buttons, Start = 1P, and
   Select = Select. Skip anything the bank doesn't have by holding an already
   mapped button.
3. Repeat for the **right-bank** controller (hold a right-bank button when
   prompted for a new controller). Its Start = 2P; it has no Select button.
4. Both controllers will be listed as "Twin USB Gamepad". EmulationStation tells
   them apart automatically; the order you configure them sets Player 1 vs 2.

RetroArch notes:

- If players come out swapped in a game, don't rewire — go to
  **Settings → Input → Port 1 Controls → Device Index** and swap which
  "Twin USB Gamepad" is port 1 vs port 2. Save with **Configuration → Save
  Current Configuration** (or a core/game remap).
- Set the hotkey enable to the **Select** button (**Settings → Input → Hotkeys →
  Hotkey Enable**), not one of the six gameplay buttons. Then Select+Start = exit,
  Select+shoulder = save/load state, etc., without stealing a gameplay button.

## MAME (standalone)

MAME merges all controllers into one input pool, so it usually just works. In the
in-game menu (Tab) → **Input (general)**, bind Player 1 controls by pressing the
left-bank controls and Player 2 by pressing the right-bank ones. If MAME's
"joystick 1/2" order flips between boots, pin it in `mame.ini`/`ctrlr` config with
`joystick_map`/device IDs, or use the `-joystick_index` style options of your build.

## Godot (4.x)

Facts an assistant needs before writing any input code for this cabinet:

- The panel is **two joypad devices** in Godot: the left bank is one `device`
  number, the right bank the other. Enumeration order is not guaranteed —
  identify each bank at runtime by which device sends events, or let the player
  press a button per side.
- The pad's SDL GUID is `03001ac91008000001e0000000000000` (name
  "Twin USB Gamepad"). If Godot does not recognize it (`Input.is_joy_known()`
  is `false`), events pass through with **raw indices**, which is exactly what
  the tables below use. Do not rely on `JOY_BUTTON_A`-style semantic names
  unless you install the SDL mapping shown at the end.
- Raw mapping per bank (identical for both): buttons `0..5` = panel buttons
  1–6, button `9` = Start (1P on the left bank, 2P on the right bank), button
  `8` = Select (**left bank only**). Stick: axis `0` = X (−1 left, +1 right),
  axis `1` = Y (−1 up, +1 down), digital — values are ±1.0 or ~0.0, so any
  deadzone below 0.5 works.

Programmatic InputMap setup (paste into an autoload; adjust action names):

```gdscript
# Call once at startup, after determining which device is which bank.
func bind_bank(device: int, prefix: String, has_select: bool) -> void:
    var dirs := {"left": [JOY_AXIS_LEFT_X, -1.0], "right": [JOY_AXIS_LEFT_X, 1.0],
                 "up": [JOY_AXIS_LEFT_Y, -1.0], "down": [JOY_AXIS_LEFT_Y, 1.0]}
    for dir in dirs:
        var ev := InputEventJoypadMotion.new()
        ev.device = device
        ev.axis = dirs[dir][0]
        ev.axis_value = dirs[dir][1]
        _add(prefix + "_" + dir, ev)
    for i in 6:  # panel buttons 1..6 are raw button indices 0..5
        var ev := InputEventJoypadButton.new()
        ev.device = device
        ev.button_index = i
        _add(prefix + "_button%d" % (i + 1), ev)
    var start := InputEventJoypadButton.new()
    start.device = device
    start.button_index = 9
    _add(prefix + "_start", start)
    if has_select:  # Select exists on the left bank only, raw index 8
        var sel := InputEventJoypadButton.new()
        sel.device = device
        sel.button_index = 8
        _add("select", sel)

func _add(action: String, event: InputEvent) -> void:
    if not InputMap.has_action(action):
        InputMap.add_action(action, 0.5)  # deadzone; sticks are digital ±1.0
    InputMap.action_add_event(action, event)
```

Runtime bank identification ("press any LEFT button" screen):

```gdscript
func _input(event: InputEvent) -> void:
    if event is InputEventJoypadButton and event.pressed and awaiting_left_bank:
        left_device = event.device        # the other connected joypad is the right bank
        awaiting_left_bank = false
```

Optional: make Godot (or any SDL2-based engine) treat each bank as a standard
gamepad by installing this mapping before reading input —

```gdscript
Input.add_joy_mapping(
    "03001ac91008000001e0000000000000,Twin USB Gamepad," +
    "a:b0,b:b1,x:b2,y:b3,leftshoulder:b4,rightshoulder:b5," +
    "back:b8,start:b9,leftx:a0,lefty:a1,platform:Windows,",
    true)  # update_existing
```

After that, semantic constants (`JOY_BUTTON_A`, `JOY_BUTTON_START`, …) work and
the Input Map editor shows friendly names. Both banks share the GUID, so one
mapping covers both; they remain distinct `device` numbers.

If binding through the editor UI instead of code (**Project → Project Settings →
Input Map**): create the actions, click **+** → Joypad Button/Axis, set the raw
indices from the table above, and set **Device** explicitly (not "All Devices")
so Player 1 and Player 2 stay separate.

## Generic Windows / Steam games

- Verify in **joy.cpl** (Win+R → `joy.cpl`): two "Twin USB Gamepad" entries;
  select one, press a button, and note which bank it is. Remember Windows shows
  button numbers starting at 1.
- These are **DirectInput** pads, not XInput. Older games with DirectInput support
  can bind them directly. For XInput-only games, wrap them with Steam Input
  (add the game to Steam and enable Generic Gamepad support) or a tool like
  x360ce — each bank becomes one virtual Xbox pad.
- Two-player games: assign one "Twin USB Gamepad" per player in the game's
  controller settings; identify which is which by pressing a button.

## Quick sanity check

Any time something seems dead, run the live panel view before touching wiring:

```powershell
.venv\Scripts\python cy1121_panel_ui.py        # --swap if the banks trade places
```

Every control lighting green there means the hardware and encoder are fine and the
problem is the game/frontend mapping.
