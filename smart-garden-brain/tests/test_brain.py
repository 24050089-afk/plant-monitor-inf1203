import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from plant_monitor.brain import Brain, Config
from plant_monitor.monitor_protocol import parse_telemetry


class BrainTests(unittest.TestCase):
    def test_care_thresholds_order_and_recovery(self):
        brain = Brain(Config(dry_adc=3000, wet_adc=1000, dry_trigger_pct=35,
                             fan_temp_c=33, fan_humidity_pct=82))
        brain.set_sensor(dict(soil_adc=2400, temperature_c=33, humidity_pct=82), 1)
        brain.set_frame([], 1, "low")
        state = brain.status(1)
        alerts = state["alerts"]
        self.assertEqual([a["code"] for a in alerts], ["soil_dry", "air_hot", "air_humid", "image_unclear"])
        self.assertIn("30%", alerts[0]["message"])
        self.assertIn("35%", alerts[0]["message"])
        self.assertIn("33 °C", alerts[1]["message"])
        self.assertIn("82%", alerts[2]["message"])
        self.assertEqual([a["action"] for a in alerts], state["advice"][:4])
        self.assertFalse(any("thời gian chờ" in x for x in state["advice"]))
        self.assertEqual(brain.proposed_actions(1), [])
        brain.set_sensor(dict(soil_adc=2300, temperature_c=32, humidity_pct=81), 2)
        brain.set_frame([], 2)
        self.assertEqual(brain.status(2)["alerts"], [])

    def test_care_distinguishes_missing_calibration_and_expiry(self):
        brain = Brain(Config())
        brain.set_sensor(dict(soil_adc=2200, humidity_pct=None, temperature_c=34), 1)
        state = brain.status(1)
        self.assertEqual([a["code"] for a in state["alerts"]], ["air_hot", "sensor_missing", "soil_uncalibrated"])
        self.assertIn("độ ẩm không khí", state["alerts"][1]["message"])
        self.assertIsNone(state["soil_percent"])
        brain.set_sensor(dict(soil_adc=None), 2)
        self.assertEqual([a["code"] for a in brain.status(2)["alerts"]], ["sensor_missing"])
        expired = brain.status(18)
        self.assertEqual([a["code"] for a in expired["alerts"]], ["sensor_stale"])
        self.assertIn("15 giây", expired["alerts"][0]["message"])

    def test_leaf_evidence_restarts_after_camera_gap(self):
        brain = Brain(Config(evidence_hits=2))
        for t in (0, 20, 21):
            brain.set_frame([dict(label="diseased",confidence=.9)], t)
            alerts = brain.status(t)["alerts"]
            self.assertEqual(any(a["code"] == "diseased" for a in alerts), t == 21)
        self.assertIn("2/2", alerts[0]["message"])

    def test_harvest_notice_follows_environment_warnings(self):
        brain = Brain(Config(evidence_hits=1))
        brain.set_sensor(dict(temperature_c=36), 1)
        brain.set_frame([dict(label="chili_ripe",confidence=.9)] * 2, 1, "soft")
        state = brain.status(1)
        self.assertEqual([a["level"] for a in state["alerts"]], ["warning", "info"])
        self.assertIn("2/2", state["alerts"][1]["message"])
        self.assertEqual(state["alerts"][1]["action"], state["advice"][1])

    def test_unclear_frame_breaks_visual_evidence_but_keeps_sensors(self):
        brain = Brain(Config(evidence_hits=2, evidence_window=3))
        brain.set_sensor({"temperature_c": 35}, 0)
        hits = [{"label": "diseased", "confidence": .9}]
        brain.set_frame(hits, 0)
        brain.set_frame(hits, 1, "low")
        state = brain.status(1)
        self.assertEqual({a["code"] for a in state["alerts"]}, {"image_unclear", "air_hot"})
        self.assertFalse(any(state["visual_counts"].values()))
        brain.set_frame(hits, 2, "normal")
        self.assertNotIn("diseased", {a["code"] for a in brain.status(2)["alerts"]})
        brain.set_frame(hits, 3, "normal")
        self.assertIn("diseased", {a["code"] for a in brain.status(3)["alerts"]})


    def test_serial_invalid_sensor_values_stay_unknown(self):
        self.assertEqual(parse_telemetry('{"type":"telemetry","temperature_c":null,"humidity_pct":85,"lux":1200,"soil_adc":3500}'),
                         {"temperature_c": None, "humidity_pct": 85.0, "lux": 1200.0, "soil_adc": 3500.0})
        self.assertIsNone(parse_telemetry('{"type":"hello","device":"plant_monitor"}'))
        self.assertIsNone(parse_telemetry("invalid"))

    def test_leaf_label_needs_repeated_evidence(self):
        brain = Brain(Config())
        for t in range(2):
            brain.set_frame([{"label": "diseased", "confidence": 0.9},
                             {"label": "healthy", "confidence": 0.99},
                             {"label": "chili_pest", "confidence": 0.99}], t)
        self.assertFalse(any(x["code"] == "diseased" for x in brain.status(2)["alerts"]))
        brain.set_frame([{"label": "diseased", "confidence": 0.8}], 2)
        self.assertTrue(any(x["code"] == "diseased" for x in brain.status(2)["alerts"]))
        self.assertNotIn("chili_pest", {x["label"] for x in brain.status(2)["visual_observations"]})
        self.assertFalse(any(x["code"] == "diseased" for x in brain.status(30)["alerts"]))

    def test_disease_has_separate_threshold(self):
        brain = Brain(Config(disease_confidence=0.5))
        for t in range(3):
            brain.set_frame([{"label": "diseased", "confidence": 0.55},
                             {"label": "healthy", "confidence": 0.55}], t)
        state = brain.status(2)
        self.assertIn("diseased", {item["code"] for item in state["alerts"]})
        self.assertEqual(state["visual_counts"]["healthy"], 0)

    def test_actuation_requires_arm_calibration_and_fresh_data(self):
        sample = {"temperature_c": 27.0, "humidity_pct": 60.0, "lux": 1000.0, "soil_adc": 3200.0}
        brain = Brain(Config(dry_adc=3500, wet_adc=1500))
        brain.set_sensor(sample, 100)
        self.assertEqual(brain.soil_percent(), 15.0)
        self.assertEqual(brain.proposed_actions(101), [])
        brain.config.auto_actuation = True
        self.assertEqual(brain.proposed_actions(101), ["PUMP,180"])
        brain.mark_action("PUMP,180", 101)
        self.assertEqual(brain.proposed_actions(102), [])
        self.assertEqual(brain.proposed_actions(120), [])

    def test_fan_uses_fresh_air_reading_without_soil_calibration(self):
        brain = Brain(Config(auto_actuation=True))
        brain.set_sensor({"temperature_c": 34.0, "humidity_pct": 60.0, "lux": None, "soil_adc": 4095.0}, 10)
        self.assertEqual(brain.proposed_actions(10), ["FAN,180"])
        brain.mark_action("FAN,180", 10)
        self.assertEqual(brain.proposed_actions(11), [])
        self.assertEqual(brain.proposed_actions(30), [])

    def test_image_alert_never_starts_motor(self):
        brain = Brain(Config(auto_actuation=True))
        for t in range(3):
            brain.set_frame([{"label": "diseased", "confidence": 0.9}], t)
        self.assertEqual(brain.proposed_actions(2), [])

    def test_planned_nutrient_action_needs_fresh_evidence_and_cooldown(self):
        brain = Brain(Config(auto_actuation=True, nutrient_pump_cooldown_s=60))
        brain.config.nutrient_pump_enabled = True  # Simulate a future verified hardware configuration.
        brain.set_sensor({"temperature_c": 27.0}, 10)
        for t in (8, 9, 10):
            brain.set_frame([{"label": "diseased", "confidence": 0.9}], t)
        self.assertEqual(brain.proposed_actions(10), ["NUTRIENT,180"])
        brain.mark_action("NUTRIENT,180", 10)
        self.assertEqual(brain.proposed_actions(11), [])
        self.assertEqual(brain.proposed_actions(26), [])

    def test_growth_stage_requires_repeated_visible_evidence(self):
        brain = Brain(Config())
        for t in range(2):
            brain.set_frame([{"label": "chili_flower", "confidence": 0.8}], t)
        self.assertEqual(brain.status(2)["growth_stage"], "unknown")
        brain.set_frame([{"label": "chili_flower", "confidence": 0.8}], 2)
        self.assertEqual(brain.status(2)["growth_stage"], "flowering")
        self.assertEqual(brain.status(30)["growth_stage"], "unknown")
        manual = Brain(Config(growth_stage_override="seedling"))
        self.assertEqual(manual.status(0)["growth_stage_source"], "người dùng đặt")

    def test_visible_fruit_counts_and_harvest_warning(self):
        brain = Brain(Config(growth_stage_override="vegetative"))
        fruit = ([{"label": "chili_ripe", "confidence": 0.9}] * 2
                 + [{"label": "chili_unripe", "confidence": 0.9}])
        for t in range(3):
            brain.set_frame(fruit, t)
        state = brain.status(2)
        self.assertEqual(state["visual_counts"]["chili_ripe"], 2)
        self.assertEqual(state["fruit_total"], 3)
        self.assertEqual(state["ripe_share_pct"], 66.7)
        self.assertEqual(state["growth_stage"], "harvest_peak")
        self.assertIn("harvest_peak", {item["code"] for item in state["alerts"]})
        self.assertEqual(brain.status(30)["fruit_total"], 0)

    def test_one_ripe_fruit_is_harvest_ready_not_peak(self):
        brain = Brain(Config())
        fruit = ([{"label": "chili_ripe", "confidence": 0.9}]
                 + [{"label": "chili_unripe", "confidence": 0.9}] * 3)
        for t in range(3):
            brain.set_frame(fruit, t)
        state = brain.status(2)
        self.assertEqual(state["growth_stage"], "harvest_ready")
        self.assertIn("harvest_ready", {item["code"] for item in state["alerts"]})

    def test_healthy_region_does_not_cancel_leaf_warning(self):
        brain = Brain(Config())
        for t in range(3):
            brain.set_frame([{"label": "healthy", "confidence": 0.9},
                             {"label": "diseased", "confidence": 0.9}], t)
        state = brain.status(2)
        self.assertIn("diseased", {item["code"] for item in state["alerts"]})
        with self.assertRaisesRegex(ValueError, "chưa có chân GPIO"):
            Brain(Config(nutrient_pump_enabled=True))
        self.assertTrue(any("không phủ nhận" in text for text in state["advice"]))

    def test_bad_calibration_is_rejected(self):
        with self.assertRaises(ValueError):
            Brain(Config(dry_adc=1200, wet_adc=3000))
        with self.assertRaises(ValueError):
            Brain(Config(dry_adc=1200))
        with self.assertRaises(ValueError):
            Brain(Config(auto_actuation="false"))


if __name__ == "__main__":
    unittest.main()
