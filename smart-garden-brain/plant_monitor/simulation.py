"""Run named sensor situations through the real decision brain without hardware."""

from dataclasses import replace
from math import isfinite
from time import monotonic

from plant_monitor.brain import Brain, Config


SCENARIOS = {
    "stable": {
        "name": "Điều kiện ổn định", "stage": "fruiting",
        "soil_pct": 54, "temperature_c": 27, "humidity_pct": 64, "lux": 8400,
    },
    "dry-soil": {
        "name": "Đất khô", "stage": "fruiting",
        "soil_pct": 22, "temperature_c": 28, "humidity_pct": 64, "lux": 8200,
    },
    "hot-air": {
        "name": "Nhiệt độ cao", "stage": "flowering",
        "soil_pct": 48, "temperature_c": 35, "humidity_pct": 57, "lux": 12000,
    },
    "humid-air": {
        "name": "Không khí ẩm, cần kiểm tra lá", "stage": "vegetative",
        "soil_pct": 56, "temperature_c": 27, "humidity_pct": 91, "lux": 6500,
    },
    "low-light": {
        "name": "Ánh sáng thấp, ảnh mờ", "stage": None,
        "soil_pct": 48, "temperature_c": 26, "humidity_pct": 70, "lux": 120,
    },
    "combined-stress": {
        "name": "Đất khô và nóng", "stage": "fruiting",
        "soil_pct": 20, "temperature_c": 35, "humidity_pct": 68, "lux": 10500,
    },
}


def simulate_scenario(scenario_id, config, monotonic_now=None):
    if not isinstance(scenario_id, str) or scenario_id not in SCENARIOS:
        raise ValueError("Tình huống mô phỏng không hợp lệ")
    if not isinstance(config, Config):
        raise TypeError("config phải là Config")
    now = monotonic() if monotonic_now is None else monotonic_now
    if type(now) not in (int, float) or not isfinite(now):
        raise ValueError("Thời điểm mô phỏng không hợp lệ")

    scenario = SCENARIOS[scenario_id]
    dry_adc = config.dry_adc if config.dry_adc is not None else 4095
    wet_adc = config.wet_adc if config.wet_adc is not None else 0
    simulation_config = replace(
        config, dry_adc=dry_adc, wet_adc=wet_adc, auto_actuation=True,
        nutrient_pump_enabled=False, growth_stage_override=scenario["stage"])
    brain = Brain(simulation_config)
    sensor = {
        "temperature_c": scenario["temperature_c"],
        "humidity_pct": scenario["humidity_pct"],
        "lux": scenario["lux"],
        "soil_adc": round(dry_adc - scenario["soil_pct"] * (dry_adc - wet_adc) / 100),
    }
    brain.set_sensor(sensor, now)
    if scenario_id == "low-light":
        brain.set_frame([], now, quality="soft")

    status = brain.status(now)
    actions = brain.proposed_actions(now)
    motor = actions[0].split(",", 1)[0].lower() if actions else None
    return {
        "id": scenario_id,
        "name": scenario["name"],
        "sensor": sensor,
        "soil_percent": status["soil_percent"],
        "growth_stage": status["growth_stage"],
        "image_quality": status["image_quality"],
        "visual_counts": status["visual_counts"],
        "alerts": status["alerts"],
        "advice": status["advice"],
        "scenarios": status["scenarios"],
        "auto_blocked": status["auto_blocked"],
        "management": status["management"],
        "motor": motor,
    }
