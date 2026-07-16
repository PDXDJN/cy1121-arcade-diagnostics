"""Linux evdev discovery and conservative physical-interface grouping."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Iterable, Optional, Tuple


@dataclass(frozen=True)
class DeviceInfo:
    path: str
    name: str
    phys: str
    uniq: str
    vendor_id: Optional[str]
    product_id: Optional[str]
    version: Optional[str]
    supported_event_types: tuple[str, ...]
    key_count: int
    abs_axis_count: int
    kind: str
    parent_path: Optional[str] = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class DeviceGroup:
    key: str
    interfaces: tuple[DeviceInfo, ...]
    description: str


def _read_uevent(path: Path) -> dict[str, str]:
    try:
        return dict(line.split("=", 1) for line in path.read_text().splitlines() if "=" in line)
    except OSError:
        return {}


def _sys_metadata(event_path: str) -> Tuple[Optional[str], Optional[str], Optional[str], Optional[str]]:
    name = Path(event_path).name
    sys_path = Path("/sys/class/input") / name / "device"
    try:
        resolved = sys_path.resolve()
        for parent in (resolved, *resolved.parents):
            values = _read_uevent(parent / "uevent")
            if "PRODUCT" in values:
                parts = values["PRODUCT"].split("/")
                vendor = parts[1] if len(parts) > 2 else None
                product = parts[2] if len(parts) > 2 else None
                version = parts[3] if len(parts) > 3 else None
                return vendor, product, version, str(parent)
    except OSError:
        pass
    return None, None, None, None


def classify_device(event_types: Iterable[int], key_codes: Iterable[int], abs_codes: Iterable[int]) -> str:
    """Classify by capabilities, never by a marketing name alone."""
    types, keys, axes = set(event_types), set(key_codes), set(abs_codes)
    gamepad = bool(axes) or any(code >= 0x120 for code in keys)
    keyboard = any(1 <= code < 0x100 for code in keys)
    mouse = 2 in types and any(code in {272, 273, 274} for code in keys)
    labels = [label for label, yes in (("joystick", gamepad), ("keyboard", keyboard), ("mouse", mouse)) if yes]
    return "hybrid(" + ", ".join(labels) + ")" if len(labels) > 1 else (labels[0] if labels else "unknown")


def discover_devices() -> list[DeviceInfo]:
    """Enumerate /dev/input/event* through python-evdev, returning [] off Linux."""
    try:
        from evdev import InputDevice, ecodes, list_devices
    except ImportError:
        return []
    results: list[DeviceInfo] = []
    for path in sorted(list_devices()):
        try:
            device = InputDevice(path)
            caps = device.capabilities(verbose=False)
            keys = caps.get(ecodes.EV_KEY, [])
            axes = caps.get(ecodes.EV_ABS, [])
            axis_codes = [item[0] if isinstance(item, tuple) else item for item in axes]
            vendor, product, version, parent = _sys_metadata(path)
            results.append(DeviceInfo(path, device.name or "Unknown", device.phys or "", device.uniq or "",
                vendor, product, version, tuple(sorted(ecodes.EV.get(t, f"EV_{t}") for t in caps)),
                len(keys), len(axis_codes), classify_device(caps, keys, axis_codes), parent))
            device.close()
        except (OSError, PermissionError):
            continue
    return results


def group_devices(devices: Iterable[DeviceInfo]) -> list[DeviceGroup]:
    """Group interfaces using USB parent first, then physical path, then descriptor."""
    buckets: dict[str, list[DeviceInfo]] = {}
    for device in devices:
        key = device.parent_path or device.phys or ":".join(filter(None, [device.vendor_id, device.product_id, device.uniq])) or device.path
        buckets.setdefault(key, []).append(device)
    groups: list[DeviceGroup] = []
    for key, members in sorted(buckets.items()):
        kinds = {item.kind for item in members}
        if len(members) == 1:
            description = f"one {members[0].kind} device"
        elif any("keyboard" in kind for kind in kinds) and any("joystick" in kind for kind in kinds):
            description = "gamepad/keyboard hybrid (composite interfaces)"
        else:
            description = "multiple logical devices; inspect mapping"
        groups.append(DeviceGroup(key, tuple(sorted(members, key=lambda d: d.path)), description))
    return groups


def likely_groups(groups: Iterable[DeviceGroup], include_keyboards: bool = False) -> list[DeviceGroup]:
    candidates = [group for group in groups if include_keyboards or any("joystick" in item.kind for item in group.interfaces)]
    return sorted(candidates, key=lambda group: (-sum(i.key_count + i.abs_axis_count * 2 for i in group.interfaces), group.key))
