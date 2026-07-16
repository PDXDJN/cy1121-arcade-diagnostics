"""Typed, lossless representation of Linux input events."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Any, Mapping, Optional

EV_NAMES = {0: "EV_SYN", 1: "EV_KEY", 2: "EV_REL", 3: "EV_ABS"}
KEY_VALUES = {0: "RELEASE", 1: "PRESS", 2: "REPEAT"}
KNOWN_CODES = {
    0: {0: "SYN_REPORT"},
    1: {30: "KEY_A", 31: "KEY_S", 32: "KEY_D", 44: "KEY_Z", 45: "KEY_X",
        304: "BTN_SOUTH", 305: "BTN_EAST", 306: "BTN_C", 307: "BTN_NORTH",
        308: "BTN_WEST", 309: "BTN_Z", 310: "BTN_TL", 311: "BTN_TR",
        312: "BTN_TL2", 313: "BTN_TR2", 314: "BTN_SELECT", 315: "BTN_START"},
    3: {0: "ABS_X", 1: "ABS_Y", 2: "ABS_Z", 3: "ABS_RX", 4: "ABS_RY", 5: "ABS_RZ",
        16: "ABS_HAT0X", 17: "ABS_HAT0Y", 18: "ABS_HAT1X", 19: "ABS_HAT1Y"},
}


@dataclass(frozen=True)
class AxisMetadata:
    """Linux absolute-axis metadata, retained without assuming its range."""
    minimum: int
    maximum: int
    fuzz: int = 0
    flat: int = 0
    resolution: int = 0

    def normalized(self, value: int) -> float:
        if self.maximum == self.minimum:
            return 0.0
        return round(((value - self.minimum) / (self.maximum - self.minimum)) * 2 - 1, 4)


@dataclass(frozen=True)
class RawEvent:
    """One raw event as observed on a Linux event interface."""
    timestamp_monotonic: float
    timestamp_wall_clock: str
    device_path: str
    device_name: str
    event_type: int
    event_type_name: str
    event_code: int
    event_code_name: str
    value: int
    value_name: str
    axis: Optional[AxisMetadata] = None

    @property
    def signal(self) -> tuple[str, int, int]:
        return (self.device_path, self.event_type, self.event_code)

    @property
    def meaningful(self) -> bool:
        return self.event_type != 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def event_type_name(event_type: int) -> str:
    return EV_NAMES.get(event_type, f"EV_UNKNOWN_{event_type}")


def event_code_name(event_type: int, code: int) -> str:
    return KNOWN_CODES.get(event_type, {}).get(code, f"CODE_{code}")


def value_name(event_type: int, value: int, axis: Optional[AxisMetadata] = None) -> str:
    if event_type == 1:
        return KEY_VALUES.get(value, f"KEY_VALUE_{value}")
    if event_type == 3 and axis:
        normalized = axis.normalized(value)
        if abs(normalized) <= 0.1:
            return "CENTERED"
        return "POSITIVE" if normalized > 0 else "NEGATIVE"
    return str(value)


def normalize_event(*, timestamp_monotonic: float, device_path: str, device_name: str,
                    event_type: int, event_code: int, value: int,
                    axis: Optional[AxisMetadata] = None, timestamp_wall_clock: Optional[str] = None,
                    type_label: Optional[str] = None, code_label: Optional[str] = None) -> RawEvent:
    """Normalize labels while preserving all Linux numeric values."""
    wall = timestamp_wall_clock or datetime.now(timezone.utc).astimezone().isoformat()
    return RawEvent(timestamp_monotonic, wall, device_path, device_name, event_type,
                    type_label or event_type_name(event_type), event_code,
                    code_label or event_code_name(event_type, event_code), value,
                    value_name(event_type, value, axis), axis)


def event_from_dict(data: Mapping[str, Any]) -> RawEvent:
    """Load recorded JSON events, including unknown types and optional axis data."""
    axis_data = data.get("axis")
    axis = AxisMetadata(**axis_data) if axis_data else None
    return normalize_event(timestamp_monotonic=float(data.get("timestamp_monotonic", 0.0)),
        timestamp_wall_clock=data.get("timestamp_wall_clock"), device_path=str(data.get("device_path", "/dev/input/event-test")),
        device_name=str(data.get("device_name", "Recorded device")), event_type=int(data["event_type"]),
        event_code=int(data["event_code"]), value=int(data["value"]), axis=axis,
        type_label=data.get("event_type_name"), code_label=data.get("event_code_name"))
