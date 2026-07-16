from cy1121.events import AxisMetadata, event_from_dict, normalize_event

def test_key_normalization_preserves_raw_values() -> None:
    event = normalize_event(timestamp_monotonic=1.0, device_path="/dev/input/event5", device_name="USB", event_type=1, event_code=304, value=1)
    assert event.event_type_name == "EV_KEY"
    assert event.event_code_name == "BTN_SOUTH"
    assert event.value_name == "PRESS"
    assert event.to_dict()["event_code"] == 304

def test_axis_normalization_does_not_assume_standard_range() -> None:
    axis = AxisMetadata(0, 255, fuzz=2, flat=5, resolution=10)
    event = normalize_event(timestamp_monotonic=1, device_path="x", device_name="x", event_type=3, event_code=16, value=255, axis=axis)
    assert axis.normalized(127) == -0.0039
    assert event.value_name == "POSITIVE"

def test_unknown_code_is_safe() -> None:
    event = event_from_dict({"event_type": 99, "event_code": 777, "value": 4})
    assert event.event_type_name == "EV_UNKNOWN_99"
    assert event.event_code_name == "CODE_777"
