import json
from pathlib import Path

from cy1121.analysis import Status, analyze_session
from cy1121.events import event_from_dict
from cy1121.session import ControlAttempt, Session

FIXTURES = Path(__file__).parent / "fixtures"

def attempt(label: str, events: list[dict]) -> ControlAttempt:
    return ControlAttempt("left", label, 1, "named", [event_from_dict(item) for item in events])

def test_duplicate_raw_signal_is_flagged() -> None:
    fixture = json.loads((FIXTURES / "duplicate_buttons.json").read_text())
    result = analyze_session(Session([], attempts=[attempt("button_1", fixture["left_button_1"]), attempt("button_2", fixture["left_button_2"])]))
    assert len(result.duplicates) == 1
    assert {f.status for f in result.findings} == {Status.DUPLICATE_SIGNAL}

def test_multiple_signals_are_flagged() -> None:
    events = [{"event_type": 1, "event_code": 304, "value": 1}, {"event_type": 1, "event_code": 305, "value": 1}, {"event_type": 1, "event_code": 304, "value": 0}, {"event_type": 1, "event_code": 305, "value": 0}]
    result = analyze_session(Session([], attempts=[attempt("button_1", events)]))
    assert result.findings[0].status == Status.MULTIPLE_SIGNALS
