"""Generated cases for safety rules that previously lived only in prose."""

import math
import random
import json
import sys
import tempfile
import unittest
from itertools import product
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from LeafAnnotationStudio.las import CLASSES as STUDIO_CLASSES
from LeafAnnotationStudio.las.project import Project
from plant_monitor.active_learning import LearningStore
from plant_monitor.brain import Brain, CLASSES, Config
from plant_monitor.monitor_protocol import parse_device_event, parse_telemetry
from plant_monitor.vision import COLORS
from run import LEARNING_UI, create_app, load_config
from training.prepare_dataset import DATA_CLASSES
from training.prepare_disease_v3 import CLASSES as V3
from training.prepare_roboflow_ot import CLASSES as V2


class SafetyProperties(unittest.TestCase):
    def test_class_ids_align_across_annotation_training_and_inference(self):
        self.assertEqual(CLASSES, STUDIO_CLASSES)
        self.assertEqual(CLASSES, V3)
        self.assertEqual(CLASSES[1:], V2)
        self.assertEqual(dict(enumerate(CLASSES)), DATA_CLASSES)
        self.assertEqual(set(CLASSES), set(COLORS))

    def test_studio_export_preserves_unmanaged_files_and_class_ids(self):
        import cv2
        import numpy as np
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            for directory in ("images", "captures", "processing"):
                target = root / "project" / directory
                target.mkdir(parents=True)
                cv2.imencode(".png", np.zeros((24, 32, 3), np.uint8))[1].tofile(str(target / "leaf.png"))
            project = Project.open_default(root / "project")
            self.assertEqual(len(project.records), 3)
            external = root / "source/labels/leaf.txt"
            external.parent.mkdir(parents=True)
            external.write_bytes(b"external")
            for label in range(len(CLASSES)):
                for row in project.records.values():
                    row["masks"] = [{"class": label, "status": "approved", "points": [[0,0],[12,0],[12,10]]}]
                out = project.export()
                labels = [p for p in (out / "labels").glob("*.txt") if p != external]
                self.assertEqual(len(labels), 3)
                for path in labels:
                    self.assertTrue(path.read_text().startswith(f"{label} "))
                    self.assertTrue((out / "images" / (path.stem + ".png")).is_file())
            project.records.clear()
            project.export()
            self.assertEqual(list(external.parent.iterdir()), [external])
            self.assertEqual(external.read_bytes(), b"external")
            self.assertEqual(len(list((root / "project").rglob("leaf.png"))), 3)

    def test_web_assets_and_post_boundaries(self):
        client = create_app({}, Config(), start_workers=False).test_client()
        for path in ("/", "/style.css", "/theme.css", "/monitor.js", "/workspace.js",
                     "/learning", "/learning/style.css", "/learning/app.js"):
            with client.get(path) as response:
                self.assertEqual(response.status_code, 200, path)
        for path in ("/config.json", "/learning/README.md", "/learning/data/records", "/.lan-token"):
            self.assertEqual(client.get(path).status_code, 404, path)
        for path in ("/api/control", "/api/camera", "/api/learning/train",
                     "/api/learning/capture", "/api/learning/invalid/review"):
            self.assertEqual(client.post(path, data="{}").status_code, 415, path)

    def test_config_enforces_camera_bounds_and_explicit_switches(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "config.json"
            for keys, invalid in (
                (("healthy_enabled", "learning_auto_capture", "lan_viewer_enabled"), (1, 0, "false", None)),
                (("inference_imgsz", "disease_imgsz"), (False, 319, 321, 1281, 640.0)),
                (("inference_every",), (True, 0, 11, 1.0)),
                (("soil_gpio",), (True, 7.0, 8, 18.0)),
            ):
                for key, value in product(keys, invalid):
                    path.write_text(json.dumps({key: value}), encoding="utf-8")
                    with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                        load_config(path)

    def test_hello_requires_exact_device_and_integer_version(self):
        for device, version in product(("plant_monitor", None, "tester"), (True, False, 1, 1.0, "1", 2, None)):
            hello = {"type": "hello", "device": device, "version": version}
            valid = device == "plant_monitor" and type(version) is int and version == 1
            self.assertEqual(parse_device_event(json.dumps(hello)), hello if valid else None, hello)

    def test_all_short_windows_count_positive_frames_not_duplicate_masks(self):
        masks = [{"label": label, "confidence": .9} for label in ("chili_flower", "diseased")] * 3
        for window in range(1, 6):
            for hits in range(1, window + 1):
                for bits in product((0, 1), repeat=window + 1):
                    brain = Brain(Config(evidence_window=window, evidence_hits=hits))
                    for t, present in enumerate(bits):
                        brain.set_frame(masks if present else [], t)
                    status = brain.status(window)
                    enough = sum(bits[-window:]) >= hits
                    self.assertEqual("diseased" in {a["code"] for a in status["alerts"]}, enough)
                    flowering = enough and bool(bits[-1])
                    self.assertEqual(status["growth_stage"] == "flowering", flowering)
                    if flowering:
                        self.assertIn(f"{hits}/{window}", status["growth_stage_source"])
                    brain.clear_frame()
                    self.assertFalse(brain.history or brain.stage_history or brain.observations)

    def test_invalid_thresholds_cooldowns_and_ages_never_boot(self):
        bad = (
            {"pump_cooldown_s": -1}, {"fan_cooldown_s": -1},
            {"max_sensor_age_s": -1}, {"fan_humidity_pct": -1},
            {"fan_temp_c": math.nan}, {"dry_trigger_pct": True},
            {"evidence_window": 1.5}, {"evidence_hits": 1.5},
        )
        for fields in bad:
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                Brain(Config(**fields))

    def test_stale_sensor_never_starts_a_motor_for_generated_readings(self):
        rng = random.Random(4317)
        for _ in range(500):
            age = rng.uniform(1, 60)
            brain = Brain(Config(dry_adc=3500, wet_adc=1500,
                                 max_sensor_age_s=age, auto_actuation=True))
            brain.set_sensor({"soil_adc": rng.uniform(0, 4095),
                              "temperature_c": rng.uniform(-30, 120),
                              "humidity_pct": rng.uniform(0, 100)}, 100)
            self.assertEqual(brain.proposed_actions(100 + age + 0.001), [])

    def test_cooldown_blocks_repeat_pump_for_generated_intervals(self):
        rng = random.Random(4401)
        for _ in range(500):
            cooldown = rng.uniform(2, 3600)
            brain = Brain(Config(dry_adc=3500, wet_adc=1500,
                                 pump_cooldown_s=cooldown, auto_actuation=True))
            brain.set_sensor({"soil_adc": 3500, "temperature_c": 25,
                              "humidity_pct": 50}, 100)
            self.assertEqual(brain.proposed_actions(100), ["PUMP,180"])
            brain.mark_action("PUMP,180", 100)
            elapsed = rng.uniform(0, cooldown - 0.001)
            brain.set_sensor(brain.sensor, 100 + elapsed)
            self.assertNotIn("PUMP,180", brain.proposed_actions(100 + elapsed))

    def test_review_queue_cache_tracks_writes_without_exposing_mutable_records(self):
        with tempfile.TemporaryDirectory() as folder:
            store = LearningStore(folder)
            self.assertEqual(store.summary()["counts"]["pending"], 0)
            records = store.records()
            self.assertEqual(records, [])
            import numpy as np
            frame = np.zeros((32, 32, 3), dtype=np.uint8)
            item = store.capture(frame, [], "camera")
            records = store.records()
            records[0]["status"] = "approved"
            self.assertEqual(store.summary()["counts"]["pending"], 1)
            store.review(item["id"], "rejected", [], "")
            self.assertEqual(store.summary()["counts"]["pending"], 0)
            self.assertEqual(store.summary()["counts"]["rejected"], 1)

    def test_nonfinite_camera_interval_cannot_start(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "config.json"
            for value in (math.nan, math.inf, -1, 0, True):
                path.write_text(json.dumps({"sample_interval_s": value}), encoding="utf-8")
                with self.subTest(value=value), self.assertRaises(ValueError):
                    load_config(path)

    def test_invalid_sensor_values_never_reach_the_brain(self):
        rng = random.Random(1994)
        ranges = {"temperature_c": (-50, 150), "humidity_pct": (0, 100),
                  "lux": (0, 100000), "soil_adc": (0, 4095)}
        for _ in range(500):
            key = rng.choice(tuple(ranges))
            low, high = ranges[key]
            bad = rng.choice((low - rng.uniform(0.001, 100), 10**400,
                              high + rng.uniform(0.001, 100), math.nan,
                              math.inf, True, "123"))
            sensor = {name: (lower + upper) / 2 for name, (lower, upper) in ranges.items()}
            sensor[key] = bad
            parsed = parse_telemetry(json.dumps({"type": "telemetry", **sensor}))
            self.assertIsNone(parsed[key], (key, bad))

    def test_firmware_compile_and_pin_regressions_have_static_guards(self):
        firmware = (Path(__file__).resolve().parents[1] / "esp32" /
                    "PlantMonitor" / "PlantMonitor.ino").read_text(encoding="utf-8")
        self.assertNotRegex(firmware, r"(?:constexpr|const)\s+\w+\s+BOOT_PIN\s*=")
        self.assertIn("String(value, static_cast<unsigned int>(decimals))", firmware)
        legacy = (LEARNING_UI / "legacy/SmartGardenTester/SmartGardenTester.ino").read_text(encoding="utf-8")
        self.assertIn("soilPin = model == 1 ? 7 : 18", legacy)
        for sketch in (firmware, legacy):
            for pin in ("FAN_EN = 17", "FAN_IN1 = 16", "FAN_IN2 = 15",
                        "PUMP_EN = 4", "PUMP_IN3 = 6", "PUMP_IN4 = 5",
                        "BOOT_BUTTON_GPIO = 0", "SDA_PIN = 8", "SCL_PIN = 9"):
                self.assertIn(pin, sketch)
            self.assertIn("motorStartedAt = millis();", sketch)
            self.assertIn("motorRunning = true;", sketch)
            self.assertIn("motorRunning = false;", sketch.split("void allOff(", 1)[1].split("}", 1)[0])
            self.assertIn("if (motorRunning && millis() - motorStartedAt >= 3000UL) allOff();", sketch)
            self.assertRegex(sketch, r"if \(bootLow && !bootWasLow\).*allOff\(")

    def test_motor_timeout_across_unsigned_rollover(self):
        modulus = 1 << 32
        for start in range(modulus - 3100, modulus + 100):
            for elapsed in (0, 1, 2999, 3000, 3001, 60000):
                now = (start + elapsed) % modulus
                self.assertEqual((now - start) % modulus >= 3000, elapsed >= 3000)


if __name__ == "__main__":
    unittest.main()
