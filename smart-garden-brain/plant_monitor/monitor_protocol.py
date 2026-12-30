"""JSON-line telemetry from the dedicated Plant Monitor ESP32 firmware."""

import json


RANGES = {"temperature_c": (-50, 150), "humidity_pct": (0, 100),
          "lux": (0, 100000), "soil_adc": (0, 4095)}


def parse_telemetry(line):
    try:
        data = json.loads(line)
    except (ValueError, TypeError):
        return None
    if not isinstance(data, dict) or data.get("type") != "telemetry":
        return None
    result = {}
    for key, (low, high) in RANGES.items():
        value = data.get(key)
        result[key] = float(value) if type(value) in (int, float) and low <= value <= high else None
    return result


def parse_device_event(line):
    try:
        data = json.loads(line)
    except (ValueError, TypeError):
        return None
    if not isinstance(data, dict):
        return None
    if is_hello(data):
        hello = {"type": "hello", "device": "plant_monitor", "version": 1}
        if data.get("nutrient") is True:
            hello["nutrient"] = True
        pin = data.get("soil_gpio")
        if type(pin) is int and pin in (7, 18):
            hello["soil_gpio"] = pin
        return hello
    if data.get("type") == "motor" and data.get("state") in ("off", "pump", "fan", "nutrient"):
        return {"type": "motor", "state": data["state"]}
    if (data.get("type") == "motor_error" and data.get("motor") in ("pump", "fan", "nutrient") and data.get("reason") in ("boot_held", "pwm_attach", "pwm_write", "cooldown")):
        return {"type": "motor_error", "motor": data["motor"], "reason": data["reason"]}
    return None


def is_hello(data):
    return (data.get("type") == "hello" and data.get("device") == "plant_monitor"
            and type(data.get("version")) is int and data["version"] == 1)
