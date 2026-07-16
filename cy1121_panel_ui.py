#!/usr/bin/env python3
"""Realtime arcade panel viewer for CY-1121-style encoders on Windows.

Opens a window mirroring the cabinet layout — two joysticks, six buttons per
side, 1P / 2P / Select — and lights each control while it is pressed. Any
input that is not part of the expected layout appears in the "other inputs"
strip at the bottom, so a mis-wired or extra signal is never invisible.

Usage:
    python cy1121_panel_ui.py            # left bank = joy1, right bank = joy0
    python cy1121_panel_ui.py --swap     # swap the banks if yours differ

Close the window or press ESC to quit.
"""
from __future__ import annotations

import argparse
import os
import sys
from dataclasses import dataclass

os.environ.setdefault("SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS", "1")

import pygame

WINDOW = (1120, 640)
BACKGROUND = (24, 26, 32)
PANEL_TEXT = (200, 205, 215)
DIM = (70, 75, 88)
OUTLINE = (120, 126, 140)
LIT = (90, 220, 120)
LIT_TEXT = (12, 24, 14)
WARN = (240, 180, 60)
AXIS_THRESHOLD = 0.5


@dataclass(frozen=True)
class ButtonSpec:
    label: str
    joy: int
    button: int
    center: tuple[int, int]
    radius: int = 30


@dataclass(frozen=True)
class StickSpec:
    label: str
    joy: int
    center: tuple[int, int]
    radius: int = 70


def button_bank(joy: int, cx: int, cy: int) -> list[ButtonSpec]:
    """Six buttons in the standard two-row arcade arrangement."""
    specs = []
    for n in range(6):
        col, row = n % 3, n // 3
        specs.append(ButtonSpec(str(n + 1), joy, n,
                                (cx + (col - 1) * 82, cy + (row * 82) - 41)))
    return specs


def build_layout(left_joy: int, right_joy: int) -> tuple[list[StickSpec], list[ButtonSpec]]:
    sticks = [
        StickSpec("LEFT STICK", left_joy, (190, 350)),
        StickSpec("RIGHT STICK", right_joy, (650, 350)),
    ]
    buttons = (
        button_bank(left_joy, 430, 350)
        + button_bank(right_joy, 890, 350)
        + [
            ButtonSpec("SELECT", left_joy, 8, (450, 120), 34),
            ButtonSpec("1P", left_joy, 9, (560, 120), 34),
            ButtonSpec("2P", right_joy, 9, (670, 120), 34),
        ]
    )
    return sticks, buttons


class PanelApp:
    def __init__(self, left_joy: int, right_joy: int) -> None:
        pygame.init()
        pygame.display.set_caption("CY-1121 Panel Tester")
        self.screen = pygame.display.set_mode(WINDOW)
        self.clock = pygame.time.Clock()
        self.font = pygame.font.SysFont("consolas", 20)
        self.small = pygame.font.SysFont("consolas", 15)
        self.big = pygame.font.SysFont("consolas", 26, bold=True)
        self.sticks, self.buttons = build_layout(left_joy, right_joy)
        self.mapped = {(b.joy, b.button) for b in self.buttons}
        pygame.joystick.init()
        self.joysticks: dict[int, pygame.joystick.JoystickType] = {}
        for index in range(pygame.joystick.get_count()):
            self.open_joystick(index)

    def open_joystick(self, device_index: int) -> None:
        joystick = pygame.joystick.Joystick(device_index)
        self.joysticks[joystick.get_instance_id()] = joystick

    def run(self) -> None:
        running = True
        while running:
            for event in pygame.event.get():
                if event.type == pygame.QUIT or (
                        event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE):
                    running = False
                elif event.type == pygame.JOYDEVICEADDED:
                    self.open_joystick(event.device_index)
                elif event.type == pygame.JOYDEVICEREMOVED:
                    self.joysticks.pop(event.instance_id, None)
            self.draw()
            pygame.display.flip()
            self.clock.tick(60)
        pygame.quit()

    def pressed(self, joy: int, button: int) -> bool:
        joystick = self.joysticks.get(joy)
        return bool(joystick and button < joystick.get_numbuttons()
                    and joystick.get_button(button))

    def axis(self, joy: int, axis: int) -> float:
        joystick = self.joysticks.get(joy)
        if joystick and axis < joystick.get_numaxes():
            return joystick.get_axis(axis)
        return 0.0

    def draw(self) -> None:
        self.screen.fill(BACKGROUND)
        title = self.big.render("CY-1121 PANEL TESTER", True, PANEL_TEXT)
        self.screen.blit(title, (WINDOW[0] // 2 - title.get_width() // 2, 20))
        if not self.joysticks:
            warn = self.big.render("No joystick detected — reconnect the encoder", True, WARN)
            self.screen.blit(warn, (WINDOW[0] // 2 - warn.get_width() // 2, 300))
            return
        for stick in self.sticks:
            self.draw_stick(stick)
        for button in self.buttons:
            self.draw_button(button)
        self.draw_other_inputs()
        hint = self.small.render("ESC or close window to quit", True, DIM)
        self.screen.blit(hint, (12, WINDOW[1] - 24))

    def draw_stick(self, spec: StickSpec) -> None:
        cx, cy = spec.center
        x, y = self.axis(spec.joy, 0), self.axis(spec.joy, 1)
        pygame.draw.circle(self.screen, OUTLINE, spec.center, spec.radius, 2)
        directions = {
            "UP": (0, -1, y < -AXIS_THRESHOLD),
            "DOWN": (0, 1, y > AXIS_THRESHOLD),
            "LEFT": (-1, 0, x < -AXIS_THRESHOLD),
            "RIGHT": (1, 0, x > AXIS_THRESHOLD),
        }
        for dx, dy, active in directions.values():
            tip = (cx + dx * (spec.radius + 26), cy + dy * (spec.radius + 26))
            base1 = (cx + dx * (spec.radius + 6) - dy * 14, cy + dy * (spec.radius + 6) - dx * 14)
            base2 = (cx + dx * (spec.radius + 6) + dy * 14, cy + dy * (spec.radius + 6) + dx * 14)
            color = LIT if active else DIM
            pygame.draw.polygon(self.screen, color, [tip, base1, base2],
                                0 if active else 1)
        knob = (int(cx + x * (spec.radius - 14)), int(cy + y * (spec.radius - 14)))
        active = abs(x) > AXIS_THRESHOLD or abs(y) > AXIS_THRESHOLD
        pygame.draw.circle(self.screen, LIT if active else OUTLINE, knob, 12)
        label = self.font.render(spec.label, True, PANEL_TEXT)
        self.screen.blit(label, (cx - label.get_width() // 2, cy + spec.radius + 34))
        joy_tag = self.small.render(f"joy{spec.joy}", True, DIM)
        self.screen.blit(joy_tag, (cx - joy_tag.get_width() // 2, cy + spec.radius + 58))

    def draw_button(self, spec: ButtonSpec) -> None:
        active = self.pressed(spec.joy, spec.button)
        if active:
            pygame.draw.circle(self.screen, LIT, spec.center, spec.radius)
        pygame.draw.circle(self.screen, OUTLINE, spec.center, spec.radius, 2)
        label = self.font.render(spec.label, True, LIT_TEXT if active else PANEL_TEXT)
        self.screen.blit(label, (spec.center[0] - label.get_width() // 2,
                                 spec.center[1] - label.get_height() // 2))
        tag = self.small.render(f"j{spec.joy}b{spec.button}", True, DIM)
        self.screen.blit(tag, (spec.center[0] - tag.get_width() // 2,
                               spec.center[1] + spec.radius + 4))

    def draw_other_inputs(self) -> None:
        extras = []
        for instance, joystick in sorted(self.joysticks.items()):
            for n in range(joystick.get_numbuttons()):
                if joystick.get_button(n) and (instance, n) not in self.mapped:
                    extras.append(f"joy{instance} BUTTON {n}")
            for h in range(joystick.get_numhats()):
                value = joystick.get_hat(h)
                if value != (0, 0):
                    extras.append(f"joy{instance} HAT {h} {value}")
        text = "Other inputs: " + (", ".join(extras) if extras else "none")
        surface = self.font.render(text, True, WARN if extras else DIM)
        self.screen.blit(surface, (WINDOW[0] // 2 - surface.get_width() // 2,
                                   WINDOW[1] - 60))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--swap", action="store_true",
                        help="swap which logical pad is the left/right bank")
    args = parser.parse_args()
    left_joy, right_joy = (0, 1) if args.swap else (1, 0)
    PanelApp(left_joy, right_joy).run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
