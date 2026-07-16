#!/usr/bin/env python3
"""Windows joystick diagnostic for CY-1121-style arcade encoders.

Standalone companion to the Linux evdev tool (cy1121_test.py). Reads every
joystick Windows exposes through SDL/pygame, because CY-1121 boards usually
enumerate as a "Twin USB Joystick" pair and a whole button bank can land on
the second logical pad. Read-only; never writes to the device.

Usage:
    python cy1121_win_test.py                  # guided cabinet test
    python cy1121_win_test.py --list-devices
    python cy1121_win_test.py --monitor [--duration 60]
    python cy1121_win_test.py --output report.json
"""
from __future__ import annotations

import argparse
import contextlib
import json
import os
import platform
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional

# Joystick events must keep flowing without a focused SDL window.
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS", "1")

with contextlib.redirect_stdout(None):  # silence the pygame banner
    import pygame

AXIS_ACTIVE_THRESHOLD = 0.5
NEUTRAL_QUIET_SECONDS = 0.4
FIRST_SIGNAL_TIMEOUT = 12.0
SETTLE_AFTER_RELEASE = 0.8
POLL_SECONDS = 0.02

# A signature identifies one raw control: ("button", joy, n),
# ("hat", joy, hat, (x, y)) or ("axis", joy, axis, sign).
Signature = tuple


@dataclass
class RawRecord:
    timestamp: float
    joy_index: int
    joy_name: str
    kind: str
    detail: str
    signature: Optional[Signature]
    active: bool

    def as_dict(self) -> dict:
        return {
            "timestamp_monotonic": round(self.timestamp, 4),
            "joystick_index": self.joy_index,
            "joystick_name": self.joy_name,
            "kind": self.kind,
            "detail": self.detail,
            "signature": describe_signature(self.signature) if self.signature else None,
            "active": self.active,
        }


@dataclass
class ControlResult:
    label: str
    status: str = "UNTESTED"
    signatures: list[Signature] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    events: list[RawRecord] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "control": self.label,
            "status": self.status,
            "signatures": [describe_signature(s) for s in self.signatures],
            "notes": self.notes,
            "events": [e.as_dict() for e in self.events],
        }


def describe_signature(sig: Signature) -> str:
    if sig[0] == "button":
        return f"joy{sig[1]} BUTTON {sig[2]}"
    if sig[0] == "hat":
        return f"joy{sig[1]} HAT {sig[2]} -> {sig[3]}"
    if sig[0] == "axis":
        direction = "+" if sig[3] > 0 else "-"
        return f"joy{sig[1]} AXIS {sig[2]} {direction}"
    return repr(sig)


class JoystickWatcher:
    """Opens every joystick and turns pygame events into RawRecords."""

    def __init__(self) -> None:
        pygame.init()
        pygame.joystick.init()
        self.started = time.monotonic()
        self.joysticks: dict[int, pygame.joystick.JoystickType] = {}
        self.names: dict[int, str] = {}
        self.axis_rest: dict[tuple[int, int], float] = {}
        self.axis_state: dict[tuple[int, int], int] = {}
        self.pressed: set[Signature] = set()
        for index in range(pygame.joystick.get_count()):
            joystick = pygame.joystick.Joystick(index)
            joystick.init()
            instance = joystick.get_instance_id()
            self.joysticks[instance] = joystick
            self.names[instance] = joystick.get_name().strip()

    def joystick_summaries(self) -> list[str]:
        lines = []
        for instance, joystick in sorted(self.joysticks.items()):
            lines.append(
                f"joy{instance}  \"{self.names[instance]}\"  "
                f"buttons={joystick.get_numbuttons()}  axes={joystick.get_numaxes()}  "
                f"hats={joystick.get_numhats()}  guid={joystick.get_guid()}"
            )
        return lines

    def poll(self) -> list[RawRecord]:
        """Drain pygame's queue and return normalized records."""
        records: list[RawRecord] = []
        now = time.monotonic() - self.started
        for event in pygame.event.get():
            record = self._normalize(event, now)
            if record is not None:
                records.append(record)
        return records

    def _normalize(self, event: pygame.event.Event, now: float) -> Optional[RawRecord]:
        if event.type in (pygame.JOYBUTTONDOWN, pygame.JOYBUTTONUP):
            joy = event.instance_id
            active = event.type == pygame.JOYBUTTONDOWN
            signature = ("button", joy, event.button)
            self.pressed.add(signature) if active else self.pressed.discard(signature)
            return RawRecord(now, joy, self.names.get(joy, "?"), "button",
                             f"BUTTON {event.button} {'PRESS' if active else 'RELEASE'}",
                             signature, active)
        if event.type == pygame.JOYHATMOTION:
            joy = event.instance_id
            active = event.value != (0, 0)
            signature = ("hat", joy, event.hat, event.value) if active else None
            for held in [s for s in self.pressed if s[0] == "hat" and s[1] == joy and s[2] == event.hat]:
                self.pressed.discard(held)
            if signature:
                self.pressed.add(signature)
            return RawRecord(now, joy, self.names.get(joy, "?"), "hat",
                             f"HAT {event.hat} -> {event.value}", signature, active)
        if event.type == pygame.JOYAXISMOTION:
            joy = event.instance_id
            key = (joy, event.axis)
            rest = self.axis_rest.get(key, 0.0)
            deviation = event.value - rest
            state = 0 if abs(deviation) < AXIS_ACTIVE_THRESHOLD else (1 if deviation > 0 else -1)
            if state == self.axis_state.get(key, 0):
                return None
            self.axis_state[key] = state
            active = state != 0
            signature = ("axis", joy, event.axis, state) if active else None
            for held in [s for s in self.pressed if s[0] == "axis" and s[1] == joy and s[2] == event.axis]:
                self.pressed.discard(held)
            if signature:
                self.pressed.add(signature)
            return RawRecord(now, joy, self.names.get(joy, "?"), "axis",
                             f"AXIS {event.axis} = {event.value:+.2f}"
                             f" ({'active' if active else 'centered'})",
                             signature, active)
        if event.type == pygame.JOYDEVICEREMOVED:
            print(f"! joystick instance {event.instance_id} disconnected", file=sys.stderr)
        return None

    def capture_axis_rest(self, seconds: float = 1.0) -> None:
        """Record where each axis idles so off-center rests are not noise."""
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            self.poll()
            time.sleep(POLL_SECONDS)
        for instance, joystick in self.joysticks.items():
            for axis in range(joystick.get_numaxes()):
                self.axis_rest[(instance, axis)] = joystick.get_axis(axis)
        self.axis_state.clear()
        self.pressed.clear()

    def close(self) -> None:
        pygame.joystick.quit()
        pygame.quit()


def skip_requested() -> bool:
    """Non-blocking check for an 's' keypress in the console."""
    try:
        import msvcrt
    except ImportError:
        return False
    hit = False
    while msvcrt.kbhit():
        if msvcrt.getwch().lower() == "s":
            hit = True
    return hit


def wait_for_neutral(watcher: JoystickWatcher, timeout: float = 15.0) -> None:
    quiet_since = time.monotonic()
    deadline = quiet_since + timeout
    warned = False
    while time.monotonic() < deadline:
        if watcher.poll():
            quiet_since = time.monotonic()
        if watcher.pressed:
            if not warned:
                held = ", ".join(describe_signature(s) for s in sorted(watcher.pressed))
                print(f"  (waiting for release of: {held})")
                warned = True
            quiet_since = time.monotonic()
        elif time.monotonic() - quiet_since >= NEUTRAL_QUIET_SECONDS:
            return
        time.sleep(POLL_SECONDS)
    print("  ! controls never settled; continuing anyway")


def capture_action(watcher: JoystickWatcher, prompt: str,
                   hold_seconds: float = 0.0) -> tuple[list[RawRecord], bool]:
    """Prompt, then collect events until things go quiet. Returns (events, skipped)."""
    print(prompt + "   (press S here to skip)")
    events: list[RawRecord] = []
    first_signal: Optional[float] = None
    last_event = time.monotonic()
    while True:
        now = time.monotonic()
        if skip_requested():
            return events, True
        new = watcher.poll()
        if new:
            events.extend(new)
            last_event = now
            if first_signal is None:
                first_signal = now
        if first_signal is None:
            if now - last_event > FIRST_SIGNAL_TIMEOUT:
                return events, False
        else:
            settle = SETTLE_AFTER_RELEASE + (hold_seconds if watcher.pressed else 0.0)
            if not watcher.pressed and now - last_event > SETTLE_AFTER_RELEASE:
                return events, False
            if watcher.pressed and now - last_event > max(settle, 4.0):
                return events, False  # press with no release; report it
        time.sleep(POLL_SECONDS)


def classify(result: ControlResult, taps: list[list[RawRecord]]) -> None:
    tap_signatures: list[set[Signature]] = []
    for tap in taps:
        signatures = {e.signature for e in tap if e.signature and e.active}
        tap_signatures.append(signatures)
        result.events.extend(tap)
    seen = set().union(*tap_signatures) if tap_signatures else set()
    result.signatures = sorted(seen)
    nonempty = [s for s in tap_signatures if s]
    if not seen:
        result.status = "NO_SIGNAL"
        return
    if len(nonempty) != len(tap_signatures) or len({frozenset(s) for s in nonempty}) > 1:
        result.status = "INTERMITTENT"
        result.notes.append("taps did not produce identical signals")
        return
    presses = [e for e in result.events if e.signature and e.active]
    releases_missing = [
        e.signature for e in presses
        if not any(not r.active and r.kind == e.kind and r.joy_index == e.joy_index
                   and r.timestamp > e.timestamp for r in result.events)
    ]
    if releases_missing:
        result.status = "PRESS_WITHOUT_RELEASE"
        return
    if len(seen) > 1:
        result.status = "MULTIPLE_SIGNALS"
        result.notes.append("one physical action produced several distinct signals")
        return
    result.status = "PASS"


def mark_duplicates(results: list[ControlResult]) -> None:
    owners: dict[Signature, list[str]] = {}
    for result in results:
        for signature in result.signatures:
            owners.setdefault(signature, []).append(result.label)
    for result in results:
        for signature in result.signatures:
            others = [label for label in owners[signature] if label != result.label]
            if others:
                if result.status == "PASS":
                    result.status = "DUPLICATE_SIGNAL"
                result.notes.append(
                    f"{describe_signature(signature)} also produced by: {', '.join(others)}")


CONTROL_SEQUENCE: list[tuple[str, bool]] = (
    [(f"LEFT joystick {d}", False) for d in ("UP", "DOWN", "LEFT", "RIGHT")]
    + [(f"LEFT button {n}", True) for n in range(1, 7)]
    + [(f"RIGHT joystick {d}", False) for d in ("UP", "DOWN", "LEFT", "RIGHT")]
    + [(f"RIGHT button {n}", False) for n in range(1, 7)]
    + [("Player 1 START", False), ("Player 2 START", False)]
)


def run_guided(watcher: JoystickWatcher) -> list[ControlResult]:
    print("\n=== Baseline ===")
    print("Release every joystick and button; sampling for 3 seconds...")
    watcher.capture_axis_rest(1.0)
    baseline: list[RawRecord] = []
    deadline = time.monotonic() + 3.0
    while time.monotonic() < deadline:
        baseline.extend(watcher.poll())
        time.sleep(POLL_SECONDS)
    stuck = sorted({e.signature for e in baseline if e.signature and e.active} | watcher.pressed)
    if stuck:
        print("! Signals active while everything is released (stuck input or noise):")
        for signature in stuck:
            print(f"    {describe_signature(signature)}")
    else:
        print("Baseline clean: no input is active at rest.")

    print("\n=== Guided control test ===")
    print("Suspect LEFT buttons get two taps plus a 2-second hold; everything else one tap.\n")
    results: list[ControlResult] = []
    for label, is_suspect in CONTROL_SEQUENCE:
        result = ControlResult(label)
        results.append(result)
        wait_for_neutral(watcher)
        taps: list[list[RawRecord]] = []
        skipped = False
        rounds = ["Press and release", "Press and release again",
                  "Hold for 2 seconds, then release"] if is_suspect else ["Press and release"]
        for instruction in rounds:
            events, skipped = capture_action(
                watcher, f">> {label}: {instruction}",
                hold_seconds=2.0 if instruction.startswith("Hold") else 0.0)
            if skipped:
                break
            taps.append(events)
            got = sorted({e.signature for e in events if e.signature and e.active})
            print("   heard: " + (", ".join(describe_signature(s) for s in got)
                                  if got else "nothing"))
            wait_for_neutral(watcher)
        if skipped:
            result.status = "UNTESTED"
            result.notes.append("skipped by user")
            print("   skipped")
            continue
        classify(result, taps)
        if any(sig in {s for e in baseline if e.signature for s in [e.signature]}
               for sig in result.signatures):
            result.notes.append("signal was also active during baseline")
    mark_duplicates(results)
    return results


def print_summary(results: list[ControlResult]) -> None:
    print("\n=== SUMMARY ===")
    width = max(len(r.label) for r in results)
    for result in results:
        raw = ", ".join(describe_signature(s) for s in result.signatures) or "-"
        print(f"{result.label:<{width}}  {raw:<28}  {result.status}")
        for note in result.notes:
            print(f"{'':<{width}}    note: {note}")
    failures = [r for r in results if r.status == "NO_SIGNAL"]
    if failures:
        print("\nNO_SIGNAL means no joystick interface emitted anything: check the shared")
        print("ground daisy chain, the button's connector on the encoder, and the")
        print("microswitch, or swap its lead with a known-good encoder input.")


def write_report(path: str, watcher: JoystickWatcher, results: list[ControlResult]) -> None:
    report = {
        "tool": "cy1121_win_test",
        "generated": datetime.now(timezone.utc).isoformat(),
        "platform": platform.platform(),
        "python": sys.version,
        "argv": sys.argv,
        "joysticks": watcher.joystick_summaries(),
        "results": [r.as_dict() for r in results],
    }
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2)
    print(f"Wrote JSON report: {path}")


def run_monitor(watcher: JoystickWatcher, duration: Optional[float]) -> None:
    print("Monitoring all joysticks; press buttons now. Ctrl+C to stop.")
    watcher.capture_axis_rest(1.0)
    started = time.monotonic()
    while duration is None or time.monotonic() - started < duration:
        for record in watcher.poll():
            print(f"{record.timestamp:8.3f}s  joy{record.joy_index} "
                  f"\"{record.joy_name}\"  {record.detail}")
        time.sleep(POLL_SECONDS)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--list-devices", action="store_true")
    parser.add_argument("--monitor", action="store_true")
    parser.add_argument("--guided", action="store_true")
    parser.add_argument("--duration", type=float, default=None)
    parser.add_argument("--output", metavar="PATH", help="write JSON report")
    args = parser.parse_args()

    watcher = JoystickWatcher()
    try:
        if not watcher.joysticks:
            print("No joystick devices found. Reconnect the encoder and check", file=sys.stderr)
            print("Windows 'Set up USB game controllers' (joy.cpl).", file=sys.stderr)
            return 2
        print("Detected joystick devices:")
        for line in watcher.joystick_summaries():
            print("  " + line)
        if args.list_devices:
            return 0
        if args.monitor:
            run_monitor(watcher, args.duration)
            return 0
        results = run_guided(watcher)
        print_summary(results)
        if args.output:
            write_report(args.output, watcher, results)
        return 0
    except KeyboardInterrupt:
        print("\nStopped.")
        return 0
    finally:
        watcher.close()


if __name__ == "__main__":
    raise SystemExit(main())
