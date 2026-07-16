"""Event collection and the interactive cabinet mapping workflow."""
from __future__ import annotations

import logging
import threading
import time
from dataclasses import asdict, dataclass, field
from typing import Callable, Iterable, Optional

from .devices import DeviceInfo
from .events import AxisMetadata, RawEvent, normalize_event

LOG = logging.getLogger(__name__)

@dataclass
class ControlAttempt:
    physical_location: str
    control: str
    expected_player: Optional[int]
    phase: str
    events: list[RawEvent] = field(default_factory=list)
    skipped: bool = False

    @property
    def label(self) -> str:
        return f"{self.physical_location.title()} {self.control.replace('_', ' ')}"

    def to_dict(self) -> dict:
        data = asdict(self)
        data["events"] = [event.to_dict() for event in self.events]
        return data


@dataclass
class Session:
    devices: list[DeviceInfo]
    baseline: list[RawEvent] = field(default_factory=list)
    discovery: list[RawEvent] = field(default_factory=list)
    attempts: list[ControlAttempt] = field(default_factory=list)
    cross_backend_notes: list[str] = field(default_factory=list)
    bank_locations: dict[int, str] = field(default_factory=lambda: {1: "left", 2: "right"})


class EvdevCollector:
    """Threaded reader for multiple event interfaces; it never writes to them."""
    def __init__(self, devices: Iterable[DeviceInfo]) -> None:
        self.infos = list(devices)
        self.events: list[RawEvent] = []
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._devices: list[object] = []
        self._initial_state: list[RawEvent] = []

    def start(self) -> None:
        try:
            from evdev import InputDevice
        except ImportError as error:
            raise RuntimeError("python-evdev is not installed. Run: python3 -m pip install -r requirements.txt") from error
        for info in self.infos:
            try:
                self._devices.append(InputDevice(info.path))
            except PermissionError as error:
                self.close()
                raise PermissionError(permission_guidance(info.path)) from error
            except OSError as error:
                LOG.warning("Could not open %s: %s", info.path, error)
        if not self._devices:
            raise RuntimeError("No selected event device could be opened.")
        self._initial_state = self._snapshot_state()
        self._thread = threading.Thread(target=self._read, name="evdev-collector", daemon=True)
        self._thread.start()

    def _snapshot_state(self) -> list[RawEvent]:
        """Read current held keys/axis positions so baseline sees silent stuck inputs."""
        from evdev import ecodes
        result: list[RawEvent] = []
        for device in self._devices:
            try:
                for code in device.active_keys():
                    result.append(normalize_event(timestamp_monotonic=time.monotonic(), device_path=device.path,
                        device_name=device.name or "Unknown", event_type=ecodes.EV_KEY, event_code=code, value=1,
                        type_label="EV_KEY", code_label=ecodes.bytype.get(ecodes.EV_KEY, {}).get(code)))
                for item in device.capabilities(verbose=False).get(ecodes.EV_ABS, []):
                    code = item[0] if isinstance(item, tuple) else item
                    info = device.absinfo(code)
                    if info is not None:
                        axis = AxisMetadata(info.min, info.max, info.fuzz, info.flat, info.resolution)
                        result.append(normalize_event(timestamp_monotonic=time.monotonic(), device_path=device.path,
                            device_name=device.name or "Unknown", event_type=ecodes.EV_ABS, event_code=code, value=info.value,
                            axis=axis, type_label="EV_ABS", code_label=ecodes.bytype.get(ecodes.EV_ABS, {}).get(code)))
            except OSError as error:
                LOG.warning("Could not read initial state from %s: %s", device.path, error)
        return result

    def initial_state(self) -> list[RawEvent]:
        return list(self._initial_state)

    def _read(self) -> None:
        import select
        from evdev import ecodes
        by_fd = {device.fd: device for device in self._devices}
        while not self._stop.is_set():
            readable, _, _ = select.select(list(by_fd), [], [], 0.2)
            for fd in readable:
                device = by_fd[fd]
                try:
                    for item in device.read():
                        axis = None
                        if item.type == 3:
                            try:
                                info = device.absinfo(item.code)
                                axis = AxisMetadata(info.min, info.max, info.fuzz, info.flat, info.resolution)
                            except OSError:
                                pass
                        code_label = ecodes.bytype.get(item.type, {}).get(item.code)
                        if isinstance(code_label, (tuple, list)):
                            code_label = code_label[0]
                        event = normalize_event(timestamp_monotonic=time.monotonic(), device_path=device.path,
                            device_name=device.name or "Unknown", event_type=item.type, event_code=item.code,
                            value=item.value, axis=axis, type_label=ecodes.EV.get(item.type), code_label=code_label)
                        with self._lock:
                            self.events.append(event)
                except (BlockingIOError, OSError) as error:
                    LOG.warning("Input interface disconnected or unreadable: %s", error)

    def mark(self) -> int:
        with self._lock:
            return len(self.events)

    def since(self, mark: int) -> list[RawEvent]:
        with self._lock:
            return list(self.events[mark:])

    def close(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=1)
        for device in self._devices:
            device.close()
        self._devices.clear()


def permission_guidance(path: str) -> str:
    return (f"The current user cannot read {path}.\n\nTemporary test:\n"
            f"    sudo python3 cy1121_test.py --device {path} --guided\n\nPreferred fix:\n"
            "    add the user to the appropriate input-access group or install a narrowly\n"
            "    scoped udev rule, then log out and back in.")


def default_controls(bank_locations: Optional[dict[int, str]] = None) -> list[tuple[str, str, int]]:
    """Return logical player controls while retaining their stated physical side."""
    bank_locations = bank_locations or {1: "left", 2: "right"}
    controls: list[tuple[str, str, int]] = []
    for player in (1, 2):
        side = bank_locations[player]
        controls.extend((side, f"joystick_{direction}", player) for direction in ("up", "down", "left", "right"))
        controls.extend((side, f"button_{number}", player) for number in range(1, 7))
        controls.append((side, "start", player))
    return controls


def run_guided(session: Session, collector: EvdevCollector, input_fn: Callable[[str], str] = input) -> Session:
    """Run baseline, discovery, individual mapping, left-button holds, and combinations."""
    player_one_side = input_fn("Is Player 1's physical control bank on the left or right? [left] ").strip().lower() or "left"
    if player_one_side not in {"left", "right"}:
        print("Unrecognised answer; using left for Player 1.")
        player_one_side = "left"
    session.bank_locations = {1: player_one_side, 2: "right" if player_one_side == "left" else "left"}
    input_fn("Release every joystick and button, then press Enter for a 3-second baseline. ")
    mark = collector.mark(); time.sleep(3); session.baseline = collector.initial_state() + collector.since(mark)
    discovery_mark = collector.mark()
    input_fn("Press each cabinet control once, in any order. Do not hold combinations. Press Enter when finished. ")
    session.discovery = collector.since(discovery_mark)
    for side, control, player in default_controls(session.bank_locations):
        attempt = ControlAttempt(side, control, player, "named")
        mark = collector.mark()
        response = input_fn(f"Press {attempt.label.upper()} twice, releasing each time; then press Enter (s=skip). ").strip().lower()
        attempt.skipped = response == "s"
        attempt.events = collector.since(mark)
        session.attempts.append(attempt)
    for number in range(1, 7):
        left_player = 1 if session.bank_locations[1] == "left" else 2
        attempt = ControlAttempt("left", f"button_{number}", left_player, "left_hold")
        mark = collector.mark()
        response = input_fn(f"LEFT BUTTON {number}: hold for two seconds, release, then press Enter (s=skip). ").strip().lower()
        attempt.skipped = response == "s"
        attempt.events = collector.since(mark)
        session.attempts.append(attempt)
    mark = collector.mark()
    input_fn("Combination test: test Start + each left button, both Starts, and matching left/right buttons; then press Enter. ")
    session.attempts.append(ControlAttempt("cabinet", "combinations", None, "combination", collector.since(mark)))
    return session
