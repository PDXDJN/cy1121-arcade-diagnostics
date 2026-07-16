import json
from pathlib import Path

from cy1121.analysis import Status, analyze_session
from cy1121.devices import DeviceInfo, group_devices
from cy1121.events import event_from_dict
from cy1121.report import build_report, text_report
from cy1121.session import ControlAttempt, Session

FIXTURES = Path(__file__).parent / "fixtures"

def load(name: str): return [event_from_dict(item) for item in json.loads((FIXTURES / name).read_text())]

def test_axis_button_is_unusual() -> None:
    result = analyze_session(Session([], attempts=[ControlAttempt("left", "button_1", 1, "named", load("axis_as_button.json"))]))
    assert result.findings[0].status == Status.UNUSUAL_EVENT_TYPE

def test_normal_key_press_release_passes() -> None:
    result = analyze_session(Session([], attempts=[ControlAttempt("left", "button_1", 1, "named", load("normal_controller.json"))]))
    assert result.findings[0].status == Status.PASS

def test_keyboard_interface_is_unusual_not_missing() -> None:
    result = analyze_session(Session([], attempts=[ControlAttempt("left", "button_1", 1, "named", load("composite_keyboard.json"))]))
    assert result.findings[0].status == Status.UNUSUAL_EVENT_TYPE

def test_missing_left_buttons_are_no_signal() -> None:
    data = json.loads((FIXTURES / "missing_left_buttons.json").read_text())
    attempts = [ControlAttempt("left", key.removeprefix("left_"), 1, "named", [event_from_dict(x) for x in value]) for key, value in data.items()]
    assert all(item.status == Status.NO_SIGNAL for item in analyze_session(Session([], attempts=attempts)).findings)

def test_intermittent_attempt_is_detected() -> None:
    attempts = [ControlAttempt("left", "button_1", 1, "named", [event_from_dict(item) for item in seq]) for seq in json.loads((FIXTURES / "intermittent_button.json").read_text())]
    assert analyze_session(Session([], attempts=attempts)).findings[0].status == Status.INTERMITTENT

def test_composite_interfaces_group_by_parent() -> None:
    devices = [DeviceInfo("/dev/input/event5", "Pad", "", "", "1", "2", "1", ("EV_KEY",), 10, 2, "joystick", "/sys/usb/1-1"), DeviceInfo("/dev/input/event6", "Keys", "", "", "1", "2", "1", ("EV_KEY",), 10, 0, "keyboard", "/sys/usb/1-1")]
    group = group_devices(devices)[0]
    assert group.description.startswith("gamepad/keyboard")

def test_text_report_includes_classification_and_safe_guidance() -> None:
    result = analyze_session(Session([], attempts=[ControlAttempt("left", "button_1", 1, "named", [])]))
    report = build_report(Session([], attempts=[ControlAttempt("left", "button_1", 1, "named", [])]), result, [], ["cy1121_test.py"])
    rendered = text_report(report)
    assert "NO_SIGNAL" in rendered
    assert "check the shared ground chain" in rendered
