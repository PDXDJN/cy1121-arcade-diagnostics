"""Deterministic analysis of recorded control attempts."""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from enum import Enum
from typing import Iterable, Optional

from .events import RawEvent
from .session import ControlAttempt, Session

class Status(str, Enum):
    PASS = "PASS"; NO_SIGNAL = "NO_SIGNAL"; DUPLICATE_SIGNAL = "DUPLICATE_SIGNAL"; MULTIPLE_SIGNALS = "MULTIPLE_SIGNALS"
    UNUSUAL_EVENT_TYPE = "UNUSUAL_EVENT_TYPE"; PRESS_WITHOUT_RELEASE = "PRESS_WITHOUT_RELEASE"; RELEASE_WITHOUT_PRESS = "RELEASE_WITHOUT_PRESS"
    INTERMITTENT = "INTERMITTENT"; STUCK_ACTIVE = "STUCK_ACTIVE"; NOISY = "NOISY"; FRONTEND_MAPPING_SUSPECTED = "FRONTEND_MAPPING_SUSPECTED"; UNTESTED = "UNTESTED"

@dataclass(frozen=True)
class Finding:
    label: str
    status: Status
    signals: tuple[tuple[str, int, int], ...]
    detail: str

    def to_dict(self) -> dict:
        data = asdict(self); data["status"] = self.status.value; return data

@dataclass
class AnalysisResult:
    findings: list[Finding]
    duplicates: dict[tuple[str, int, int], list[str]]
    stuck_signals: list[tuple[str, int, int]]
    noisy_signals: list[tuple[str, int, int]]
    left_right_comparisons: list[str]

    def to_dict(self) -> dict:
        return {"findings": [f.to_dict() for f in self.findings], "duplicates": {"|".join(map(str, key)): value for key, value in self.duplicates.items()},
                "stuck_signals": [list(signal) for signal in self.stuck_signals], "noisy_signals": [list(signal) for signal in self.noisy_signals],
                "left_right_comparisons": self.left_right_comparisons}


def _signals(events: Iterable[RawEvent]) -> tuple[tuple[str, int, int], ...]:
    return tuple(sorted({event.signal for event in events if event.meaningful}))

def _unusual(events: Iterable[RawEvent]) -> bool:
    return any(event.event_type in {2, 3} or (event.event_type == 1 and event.event_code_name.startswith("KEY_")) or event.event_code_name.startswith("CODE_") for event in events if event.meaningful)

def _pair_status(events: list[RawEvent]) -> Optional[Status]:
    keys = [event for event in events if event.event_type == 1]
    if not keys:
        return None
    balances: Counter[tuple[str, int, int]] = Counter()
    saw_release: set[tuple[str, int, int]] = set()
    for event in keys:
        if event.value == 1: balances[event.signal] += 1
        elif event.value == 0: balances[event.signal] -= 1; saw_release.add(event.signal)
    if any(value > 0 for value in balances.values()): return Status.PRESS_WITHOUT_RELEASE
    if any(value < 0 for value in balances.values()) or (saw_release and not any(e.value == 1 for e in keys)): return Status.RELEASE_WITHOUT_PRESS
    return None

def baseline_health(events: Iterable[RawEvent]) -> tuple[list[tuple[str, int, int]], list[tuple[str, int, int]]]:
    """Find held keys and rapidly changing axes/events in a quiet baseline."""
    events = list(events); active: set[tuple[str, int, int]] = set(); counts: Counter[tuple[str, int, int]] = Counter()
    for event in events:
        if event.event_type == 1:
            if event.value == 1: active.add(event.signal)
            elif event.value == 0: active.discard(event.signal)
        if event.meaningful: counts[event.signal] += 1
        if event.event_type == 3 and event.axis and abs(event.axis.normalized(event.value)) > 0.1:
            active.add(event.signal)
    noisy = [signal for signal, count in counts.items() if count >= 8]
    return sorted(active), sorted(noisy)

def analyze_session(session: Session, frontend_failure_reported: bool = False) -> AnalysisResult:
    """Classify attempts and then promote shared raw signal mappings to duplicates."""
    stuck, noisy = baseline_health(session.baseline)
    findings: list[Finding] = []
    named = [attempt for attempt in session.attempts if attempt.phase in {"named", "left_hold"}]
    # Merge repeated named / left-hold observations by physical label.
    by_label: dict[str, list[ControlAttempt]] = defaultdict(list)
    for attempt in named: by_label[attempt.label].append(attempt)
    for label, attempts in sorted(by_label.items()):
        all_events = [event for attempt in attempts for event in attempt.events if event.meaningful]
        signals = _signals(all_events)
        if all(attempt.skipped for attempt in attempts): status, detail = Status.UNTESTED, "Operator skipped this control."
        elif not all_events: status, detail = Status.NO_SIGNAL, "No raw event appeared on any selected interface."
        elif any(signal in stuck for signal in signals): status, detail = Status.STUCK_ACTIVE, "Signal was active during baseline."
        elif any(signal in noisy for signal in signals): status, detail = Status.NOISY, "Signal changed rapidly during baseline."
        elif any(event.event_type == 1 and event.value == 2 for event in all_events): status, detail = Status.NOISY, "Key auto-repeat was observed during a single physical action."
        elif _pair_status(all_events): status, detail = _pair_status(all_events), "Key press/release sequence was incomplete."
        elif _unusual(all_events): status, detail = Status.UNUSUAL_EVENT_TYPE, "Control is active but is not a conventional BTN_* key event."
        else:
            signatures = [_signals(attempt.events) for attempt in attempts if not attempt.skipped]
            if len(signatures) > 1 and len(set(signatures)) > 1: status, detail = Status.INTERMITTENT, "Repeated attempts did not produce identical signals."
            elif len(signals) > 1: status, detail = Status.MULTIPLE_SIGNALS, "One physical action generated multiple meaningful raw signals."
            elif frontend_failure_reported: status, detail = Status.FRONTEND_MAPPING_SUSPECTED, "Raw signal is stable and unique; check frontend configuration."
            else: status, detail = Status.PASS, "Stable raw signal observed."
        findings.append(Finding(label, status, signals, detail))
    owners: dict[tuple[str, int, int], list[str]] = defaultdict(list)
    for finding in findings:
        for signal in finding.signals: owners[signal].append(finding.label)
    duplicates = {signal: labels for signal, labels in owners.items() if len(labels) > 1}
    findings = [Finding(f.label, Status.DUPLICATE_SIGNAL, f.signals, "Same raw signal is produced by: " + ", ".join(sum((v for s, v in duplicates.items() if s in f.signals), []))) if any(signal in duplicates for signal in f.signals) and f.status in {Status.PASS, Status.FRONTEND_MAPPING_SUSPECTED} else f for f in findings]
    lookup = {finding.label.lower(): finding for finding in findings}
    comparisons: list[str] = []
    for number in range(1, 7):
        left, right = lookup.get(f"left button {number}"), lookup.get(f"right button {number}")
        if left and right:
            if left.signals == right.signals and left.signals:
                comparisons.append(f"Left button {number} and right button {number} share the same raw signal.")
            elif not left.signals:
                comparisons.append(f"Left button {number} emitted no signal; right counterpart emitted {len(right.signals)} signal(s).")
            else:
                comparisons.append(f"Left button {number} uses {len(left.signals)} signal(s); right counterpart uses {len(right.signals)}.")
    return AnalysisResult(findings, duplicates, stuck, noisy, comparisons)
