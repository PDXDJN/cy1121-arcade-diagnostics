"""Stable JSON/text reports and read-only RetroPie configuration inspection."""
from __future__ import annotations

import json
import platform
import socket
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Optional, Union

from . import __version__
from .analysis import AnalysisResult, Status
from .devices import DeviceGroup
from .session import Session

RETROPIE_PATHS = (Path.home() / ".emulationstation/es_input.cfg", Path("/opt/retropie/configs/all/emulationstation/es_input.cfg"), Path("/opt/retropie/configs/all/retroarch.cfg"))

def inspect_retropie_config() -> list[dict[str, Any]]:
    """Return selected mapping lines only; never change or expose unrelated config."""
    results: list[dict[str, Any]] = []
    for path in RETROPIE_PATHS:
        if not path.is_file():
            continue
        try:
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError as error:
            results.append({"path": str(path), "error": str(error)}); continue
        mapping_lines = [line.strip() for line in lines if any(token in line.lower() for token in ("input_", "hotkey", "button", "axis", "key"))][:250]
        results.append({"path": str(path), "mappings": mapping_lines, "warning": "Review any gameplay button used as hotkey enable." if any("hotkey" in line.lower() for line in mapping_lines) else None})
    return results

def recommendations(result: AnalysisResult) -> list[str]:
    statuses = {finding.status for finding in result.findings}
    output: list[str] = []
    if Status.NO_SIGNAL in statuses:
        output.append("No raw signal: power down, check the shared ground chain and signal connector, swap the signal lead with a known-good encoder input, then test continuity. This evidence does not identify the failed component.")
    if Status.DUPLICATE_SIGNAL in statuses:
        output.append("Duplicate raw signal: check whether two wires share an encoder terminal, verify the harness pinout, and determine whether the encoder firmware merges controls.")
    if statuses & {Status.UNUSUAL_EVENT_TYPE, Status.FRONTEND_MAPPING_SUSPECTED}:
        output.append("Stable but unusual/raw-working input: reconfigure EmulationStation and inspect RetroArch mappings and the hotkey assignment. Map keyboard-like keys explicitly if needed.")
    if not output:
        output.append("Raw signals appear healthy. If games still fail, inspect EmulationStation and RetroArch mapping rather than replacing parts.")
    output.append("A hotkey conflict is software evidence only: raw combinations alone cannot prove one. Prefer a dedicated Select/Coin-style hotkey button, not a gameplay button.")
    return output

def build_report(session: Session, result: AnalysisResult, groups: Iterable[DeviceGroup], argv: list[str], config: Optional[list[dict[str, Any]]] = None) -> dict[str, Any]:
    findings = result.findings
    left = [f for f in findings if f.label.lower().startswith("left button")]
    left_signals = sum(f.status not in {Status.NO_SIGNAL, Status.UNTESTED} for f in left)
    conclusion = f"Raw signals observed for {left_signals} of {len(left)} tested left-side buttons." if left else "No left-side button mapping was completed."
    return {"tool_version": __version__, "generated_at": datetime.now(timezone.utc).astimezone().isoformat(), "hostname": socket.gethostname(),
        "operating_system": platform.platform(), "python_version": sys.version, "command_line": argv,
        "device_groups": [{"key": group.key, "description": group.description, "interfaces": [d.to_dict() for d in group.interfaces]} for group in groups],
        "baseline_events": [event.to_dict() for event in session.baseline], "discovery_events": [event.to_dict() for event in session.discovery],
        "bank_locations": session.bank_locations, "physical_to_logical_mapping": [attempt.to_dict() for attempt in session.attempts], "analysis": result.to_dict(),
        "duplicate_mappings": result.to_dict()["duplicates"], "missing_controls": [f.label for f in findings if f.status == Status.NO_SIGNAL],
        "unusual_event_types": [f.label for f in findings if f.status == Status.UNUSUAL_EVENT_TYPE], "stuck_or_noisy_inputs": [f.label for f in findings if f.status in {Status.STUCK_ACTIVE, Status.NOISY}],
        "cross_backend_differences": session.cross_backend_notes, "retropie_configuration": config or [], "overall_conclusion": conclusion,
        "recommended_next_steps": recommendations(result)}

def write_json(path: Union[str, Path], report: dict[str, Any]) -> None:
    Path(path).write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")

def text_report(report: dict[str, Any]) -> str:
    findings = report["analysis"]["findings"]
    left = [item for item in findings if item["label"].lower().startswith("left button")]
    good = sum(item["status"] not in {"NO_SIGNAL", "UNTESTED"} for item in left)
    missing = [item["label"] for item in left if item["status"] == "NO_SIGNAL"]
    lines = [f"RESULT: The CY-1121 is producing raw signals for {good} of {len(left)} tested left-side buttons."]
    if missing: lines.append("No event on any monitored interface: " + ", ".join(missing) + ".")
    lines.extend(["", "CONTROL RESULTS"])
    for item in findings:
        signal = ", ".join(f"{value[0]} type={value[1]} code={value[2]}" for value in item["signals"]) or "—"
        lines.append(f"{item['label']}: {item['status']} — {signal}. {item['detail']}")
    lines.extend(["", "RECOMMENDED NEXT STEPS", *[f"- {item}" for item in report["recommended_next_steps"]], "", "RETROPIE / EMULATIONSTATION CHECKLIST",
        "1. Open the EmulationStation main menu and choose Configure Input (wording varies by version).",
        "2. Hold a button to begin detection, map directions/actions, and skip unavailable controls by holding a previously mapped button.",
        "3. Verify each intended physical control; inspect RetroArch input assignments and hotkey enable.",
        "4. Do not delete stale mappings blindly. Back up the exact detected configuration file before any reset."])
    return "\n".join(lines) + "\n"

def write_text(path: Union[str, Path], report: dict[str, Any]) -> None:
    Path(path).write_text(text_report(report), encoding="utf-8")
