"""SSH-friendly rendering for devices, events, and findings."""
from __future__ import annotations

from collections import Counter
from typing import Iterable, Optional

from .analysis import Finding
from .devices import DeviceGroup, DeviceInfo
from .events import RawEvent

def format_event(event: RawEvent, origin: Optional[float] = None) -> str:
    elapsed = event.timestamp_monotonic - origin if origin is not None else event.timestamp_monotonic
    return (f"{elapsed:8.3f}s  {event.device_path}  {event.event_type_name:<7} "
            f"{event.event_code_name:<16} code={event.event_code:<4} value={event.value:<4} {event.value_name}")

def print_devices(groups: Iterable[DeviceGroup]) -> None:
    for index, group in enumerate(groups, 1):
        print(f"[{index}] {group.description}")
        for device in group.interfaces:
            print(f"  {device.path}: {device.name} ({device.kind})")
            print(f"    phys={device.phys or '-'} uniq={device.uniq or '-'} usb={device.vendor_id or '-'}:{device.product_id or '-'} version={device.version or '-'}")
            print(f"    events={', '.join(device.supported_event_types) or '-'} keys={device.key_count} abs_axes={device.abs_axis_count}")

def print_live_table(events: Iterable[RawEvent]) -> None:
    items = [event for event in events if event.meaningful]
    print("Event ID  Type     Code               Current    Presses Releases Sources")
    counts = Counter((event.signal, event.value) for event in items)
    signals = sorted({event.signal for event in items})
    for idx, signal in enumerate(signals, 1):
        samples = [event for event in items if event.signal == signal]
        last = samples[-1]
        print(f"E{idx:02d}       {last.event_type_name:<8} {last.event_code_name:<18} {last.value_name:<10} {counts[(signal, 1)]:<7} {counts[(signal, 0)]:<8} {last.device_path}")

def print_summary(findings: Iterable[Finding]) -> None:
    print("\nCY-1121 CABINET INPUT TEST")
    print(f"{'CONTROL':<24} {'RAW EVENT':<44} RESULT")
    for finding in findings:
        raw = ", ".join(f"{path.split('/')[-1]} {typ}:{code}" for path, typ, code in finding.signals) or "—"
        print(f"{finding.label:<24} {raw:<44} {finding.status.value}")
