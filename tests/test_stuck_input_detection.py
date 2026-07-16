import json
from pathlib import Path

from cy1121.analysis import Status, analyze_session, baseline_health
from cy1121.events import event_from_dict
from cy1121.session import ControlAttempt, Session

def test_baseline_active_key_is_stuck() -> None:
    events = [event_from_dict(item) for item in json.loads((Path(__file__).parent / "fixtures/stuck_input.json").read_text())]
    assert baseline_health(events)[0] == [("/dev/input/event-test", 1, 304)]
    attempt = ControlAttempt("left", "button_1", 1, "named", events)
    assert analyze_session(Session([], baseline=events, attempts=[attempt])).findings[0].status == Status.STUCK_ACTIVE

def test_press_without_release_is_reported() -> None:
    events = [event_from_dict(item) for item in json.loads((Path(__file__).parent / "fixtures/press_without_release.json").read_text())]
    result = analyze_session(Session([], attempts=[ControlAttempt("left", "button_1", 1, "named", events)]))
    assert result.findings[0].status == Status.PRESS_WITHOUT_RELEASE

def test_release_without_press_is_reported() -> None:
    event = event_from_dict({"event_type": 1, "event_code": 304, "value": 0})
    result = analyze_session(Session([], attempts=[ControlAttempt("left", "button_1", 1, "named", [event])]))
    assert result.findings[0].status == Status.RELEASE_WITHOUT_PRESS

def test_repeating_baseline_input_is_noisy() -> None:
    baseline = [event_from_dict({"event_type": 1, "event_code": 304, "value": value}) for value in [1, 0] * 4]
    assert ("/dev/input/event-test", 1, 304) in baseline_health(baseline)[1]
