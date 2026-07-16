#!/usr/bin/env python3
"""Read-only raw Linux input diagnostic for CY-1121-style arcade encoders."""
from __future__ import annotations

import argparse
import logging
import sys
import time
from pathlib import Path
from typing import Optional

from cy1121.analysis import analyze_session
from cy1121.devices import DeviceGroup, discover_devices, group_devices, likely_groups
from cy1121.display import format_event, print_devices, print_live_table, print_summary
from cy1121.report import build_report, inspect_retropie_config, write_json, write_text
from cy1121.session import EvdevCollector, Session
from cy1121.devices import DeviceInfo

def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--list-devices", action="store_true", help="list Linux event-device candidates")
    source.add_argument("--device", metavar="PATH", help="monitor this /dev/input/event* interface")
    source.add_argument("--auto", action="store_true", help="select the most plausible arcade-device group")
    parser.add_argument("--guided", action="store_true", help="run baseline and cabinet control workflow")
    parser.add_argument("--monitor", action="store_true", help="print raw events continuously")
    parser.add_argument("--duration", type=float, default=None, help="stop monitor/capture after seconds")
    parser.add_argument("--output", metavar="PATH", help="write JSON report")
    parser.add_argument("--text-output", metavar="PATH", help="write readable report")
    parser.add_argument("--include-keyboards", action="store_true", help="consider keyboard-only interfaces during auto selection")
    parser.add_argument("--inspect-retropie-config", action="store_true", help="read common mapping files without modifying them")
    parser.add_argument("--frontend-failure-reported", action="store_true", help="mark stable raw controls as frontend-mapping suspected")
    parser.add_argument("--debug", action="store_true")
    return parser.parse_args()

def select_group(args: argparse.Namespace, groups: list[DeviceGroup]) -> Optional[DeviceGroup]:
    if args.device:
        for group in groups:
            if any(device.path == args.device for device in group.interfaces): return group
        if Path(args.device).exists():
            # Keep permission reporting in the collector, where it can name the exact path.
            placeholder = DeviceInfo(args.device, "Selected event device", "", "", None, None, None, (), 0, 0, "unknown")
            return DeviceGroup(args.device, (placeholder,), "explicitly selected event device")
        print(f"Selected path {args.device} is not a discovered readable evdev device.", file=sys.stderr); return None
    candidates = likely_groups(groups, args.include_keyboards)
    if not candidates:
        print("No joystick-like Linux input interface found. Use --list-devices, reconnect the encoder, or use --include-keyboards.", file=sys.stderr); return None
    if (args.auto or args.guided) and len(candidates) > 1:
        print("Multiple plausible arcade encoder groups found:"); print_devices(candidates)
        try:
            chosen = int(input("Choose a group number (or press Enter to cancel): ").strip())
            return candidates[chosen - 1]
        except (ValueError, EOFError, IndexError):
            print("No device selected.", file=sys.stderr); return None
    return candidates[0]

def main() -> int:
    args = parse_args(); logging.basicConfig(level=logging.DEBUG if args.debug else logging.WARNING, format="%(levelname)s: %(message)s")
    if not any((args.list_devices, args.device, args.auto, args.guided, args.monitor, args.duration is not None,
                args.output, args.text_output, args.inspect_retropie_config)):
        print("No mode specified; starting an automatic guided diagnostic.")
        args.auto = True
        args.guided = True
    devices = discover_devices(); groups = group_devices(devices)
    if args.list_devices:
        if groups: print_devices(groups)
        else: print("No readable Linux evdev devices found. Install evdev and check /dev/input permissions.")
        return 0
    config = inspect_retropie_config() if args.inspect_retropie_config else []
    if args.inspect_retropie_config and not (args.auto or args.device or args.guided or args.monitor):
        if config:
            for item in config: print(item["path"]); [print("  " + line) for line in item.get("mappings", [])]
        else: print("No common RetroPie/EmulationStation configuration file was found.")
        return 0
    group = select_group(args, groups)
    if not group: return 2
    session = Session(list(group.interfaces)); collector = EvdevCollector(group.interfaces)
    try:
        collector.start()
        if args.monitor:
            print("Monitoring raw evdev events; press Ctrl+C to stop.")
            mark = collector.mark(); started = time.monotonic()
            while args.duration is None or time.monotonic() - started < args.duration:
                for event in collector.since(mark): print(format_event(event, started))
                mark = collector.mark(); time.sleep(0.05)
        if args.guided:
            from cy1121.session import run_guided
            run_guided(session, collector); print_live_table(session.discovery)
        elif not args.monitor and args.duration:
            mark = collector.mark(); time.sleep(args.duration); session.discovery = collector.since(mark)
        else:
            session.discovery = collector.since(0)
    except KeyboardInterrupt:
        print("\nCapture stopped.")
    except (RuntimeError, PermissionError) as error:
        print(str(error), file=sys.stderr); return 2
    finally:
        collector.close()
    result = analyze_session(session, args.frontend_failure_reported); print_summary(result.findings)
    report = build_report(session, result, groups, sys.argv, config)
    if args.output: write_json(args.output, report); print(f"Wrote JSON report: {args.output}")
    if args.text_output: write_text(args.text_output, report); print(f"Wrote text report: {args.text_output}")
    return 0

if __name__ == "__main__": raise SystemExit(main())
