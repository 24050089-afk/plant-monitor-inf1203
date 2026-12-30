"""Executable Smart Garden scenarios. No camera, network, motors or real delays."""
import unittest

from plant_monitor.brain import Brain, Config
from plant_monitor.control import Controller, ControlError
from test_control import FakePort, FakeTimer


class GardenSimulation(unittest.TestCase):
    def setUp(self):
        self.now = 2000
        self.brain = Brain(Config(dry_adc=3500, wet_adc=1500), startup_at=0)
        self.port = FakePort()
        self.control = Controller(self.brain, clock=lambda: self.now, timer_factory=FakeTimer)
        self.control.attach(self.port, 7)
        self.control.receive_event(dict(type="hello", device="plant_monitor", version=1, nutrient=True))
        self.motor("off")

    def motor(self, state):
        self.control.receive_event(dict(type="motor", state=state))

    def sample(self, soil=50, temp=26, rh=60, lux=800, step=1):
        self.now += step
        self.control.on_sensor(dict(soil_adc=None if soil is None else 3500-20*soil,
                                    temperature_c=temp, humidity_pct=rh, lux=lux))

    def status(self):
        return self.brain.status(self.now)

    def scene(self, code, expected, labels=(), quality="normal", **sample):
        for _ in range(3):
            self.sample(**sample)
            self.brain.set_frame([dict(label=x, confidence=.95) for x in labels], self.now, quality)
        state = self.status()
        self.assertIn(code, state["scenarios"])
        self.assertEqual(state["management"]["priority"], expected)
        self.assertEqual(self.port.commands[-1], "START")
        self.assertTrue(state["advice"])
        return state

    def test_01_hot_dry(self):
        self.scene("01", "PUMP", soil=12, temp=35)

    def test_02_hot_moist(self):
        self.scene("02", "FAN", temp=36)

    def test_03_damp_moist(self):
        self.scene("03", "FAN", rh=97)

    def test_04_damp_dry(self):
        self.scene("04", "PUMP", soil=12, rh=86)

    def test_05_leaf_damp(self):
        self.scene("05", "FAN", ["diseased"], soil=10, rh=89)

    def test_06_leaf_wet(self):
        self.scene("06", None, ["diseased"], soil=92)

    def test_07_leaf_normal(self):
        self.scene("07", None, ["diseased"])

    def test_08_hot_flowers(self):
        self.scene("08", "FAN", ["chili_flower"], soil=12, temp=34)

    def test_09_dry_fruit(self):
        self.scene("09", "PUMP", ["chili_unripe"], soil=12)

    def test_10_ripe(self):
        state = self.scene("10", None, ["chili_ripe"]*2)
        self.assertEqual(state["ripe_share_pct"], 100)

    def test_11_dark_blur(self):
        state = self.scene("11", None, ["diseased"], quality="soft", lux=50)
        self.assertEqual(state["image_quality"], "low")
        self.assertEqual(state["visual_counts"]["diseased"], 0)

    def test_12_sequential(self):
        self.scene("12", "FAN", soil=20, temp=36, rh=97)
        self.control.set_mode("auto")
        self.sample(20, 36, 97)
        self.assertEqual(self.port.commands[-1], "FAN,180")
        self.motor("fan")
        self.sample(20, 36, 97)
        self.assertNotIn("PUMP,180", self.port.commands)

        self.now += 1
        self.control.timer.fire()
        self.motor("off")
        for _ in range(21):
            self.sample(20, 28, 60)
            self.assertNotIn("PUMP,180", self.port.commands)
        self.sample(20, 28, 60)
        self.assertEqual(self.port.commands[-1], "PUMP,180")

    def run_trial(self, motor, before, after, code):
        for _ in range(3):
            self.sample(**before)
        self.control.set_mode("auto")
        self.sample(**before)
        self.assertEqual(self.port.commands[-1], motor.upper()+",180")
        self.motor(motor)
        self.now += 2
        self.control.timer.fire()
        self.assertEqual(self.port.commands[-1], "ALL_OFF")
        self.motor("off")
        for _ in range(62 if motor == "pump" else 22):
            self.sample(**after)
        self.assertEqual(self.status()["feedback_log"][0]["scenario"], code)
        self.assertEqual(self.port.commands.count(motor.upper()+",180"), 1)

    def test_13_water_target(self):
        self.run_trial("pump", dict(soil=12), dict(soil=47), "13")
        self.assertNotIn("pump", self.status()["auto_blocked"])
        self.assertNotIn("soil_dry", {a["code"] for a in self.status()["alerts"]})

    def test_14_water_partial(self):
        self.run_trial("pump", dict(soil=12), dict(soil=24), "14")
        self.assertGreater(self.status()["management"]["wait_s"]["PUMP"], 0)
        self.assertIsNone(self.status()["management"]["priority"])

    def test_15_no_water_response(self):
        self.run_trial("pump", dict(soil=12), dict(soil=12), "15")
        self.assertIn("pump", self.status()["auto_blocked"])
        for _ in range(180):
            self.sample(12, step=10)
        self.assertEqual(self.port.commands.count("PUMP,180"), 1)

    def test_16_too_wet(self):
        self.run_trial("pump", dict(soil=12), dict(soil=91), "16")
        self.assertIn("pump", self.status()["auto_blocked"])

    def test_17_fan_cooled(self):
        self.run_trial("fan", dict(temp=36), dict(temp=30), "17")
        self.assertNotIn("fan", self.status()["auto_blocked"])

    def test_18_fan_no_change(self):
        self.run_trial("fan", dict(temp=36), dict(temp=36), "18")
        self.assertIn("fan", self.status()["auto_blocked"])

    def test_19_fan_drier(self):
        self.run_trial("fan", dict(rh=95), dict(rh=76), "19")
        self.assertNotIn("fan", self.status()["auto_blocked"])

    def test_20_manual_nutrients(self):
        self.control.manual_pulse("nutrient")
        self.assertNotIn("20", [x["scenario"] for x in self.status()["feedback_log"]])
        self.motor("nutrient")
        self.now += 2
        self.control.timer.fire()
        self.motor("off")
        self.assertEqual(self.status()["feedback_log"][0]["scenario"], "20")
        self.assertEqual(self.port.commands.count("NUTRIENT,255"), 1)

    def leaves(self, hit, frames, view=b"abc", quality="normal"):
        for _ in range(frames):
            self.now += 1
            self.brain.set_frame([dict(label="diseased", confidence=.95)] if hit else [],
                                 self.now, quality, view)

    def test_21_repeat_leaf(self):
        self.leaves(True, 12)
        self.assertNotIn("21", self.status()["scenarios"])
        self.leaves(True, 1)
        self.assertIn("21", self.status()["scenarios"])
        self.assertEqual(self.status()["alerts"][0]["title"], "Kiểm tra cây ngay")
        self.assertEqual(self.port.commands[-1], "START")

    def test_22_lower_only_same_view(self):
        self.leaves(True, 13)
        self.leaves(False, 14)
        self.assertIn("21", self.status()["scenarios"])
        self.leaves(False, 1)
        self.assertIn("22", self.status()["scenarios"])
        self.assertNotIn("21", self.status()["scenarios"])
        self.leaves(True, 13)
        self.leaves(False, 18, view=b"XYZ", quality="soft")
        self.assertNotIn("22", self.status()["scenarios"])
        self.leaves(False, 18, view=b"123")
        self.assertNotIn("22", self.status()["scenarios"])

    def test_23_frozen(self):
        for _ in range(361):
            self.sample(10, step=10)
        self.assertIn("23", self.status()["scenarios"])
        self.assertIsNone(self.status()["management"]["priority"])
        self.sample(11, 27, 61, 801)
        self.assertNotIn("23", self.status()["scenarios"])

    def test_24_unexpected_jump(self):
        self.sample(15)
        self.sample(52)
        self.assertIn("24", self.status()["scenarios"])
        for _ in range(12):
            self.sample(51, step=10)
        self.assertNotIn("24", self.status()["scenarios"])

    def test_25_missing_start_ack(self):
        self.control.set_mode("auto")
        for _ in range(3):
            self.sample(12)
        self.now += 2
        self.control.timer.fire()
        self.assertEqual(self.control.mode, "manual")
        self.assertEqual(self.port.commands[-1], "ALL_OFF")
        self.assertIn("25", self.status()["scenarios"])
        self.assertEqual(self.control.device_state("pump"), "fault")

    def test_26_disconnect_running(self):
        self.control.set_mode("auto")
        for _ in range(3):
            self.sample(12)
        self.motor("pump")
        self.port.is_open = False
        self.control.detach()
        self.assertEqual(self.control.mode, "manual")
        self.assertEqual(self.control.motor_state, "unknown")
        self.assertEqual(self.status()["feedback_log"][0]["scenario"], "26")
        self.assertIsNone(self.status()["sensor"])
        self.assertIsNone(self.control.timer)

    def test_27_frequent_irrigation(self):
        for _ in range(3):
            self.control.manual_pulse("pump")
            self.motor("pump")
            self.control.timer.fire()
            self.motor("off")
            self.now += 12
        self.assertIn("27", self.status()["scenarios"])
        self.assertIn("pump", self.status()["auto_blocked"])

    def test_28_camera_failure_keeps_sensor(self):
        self.leaves(True, 4)
        self.leaves(False, 4, quality="low")
        for _ in range(3):
            self.sample(temp=36)
        self.assertIn("28", self.status()["scenarios"])
        self.assertEqual(self.status()["management"]["priority"], "FAN")
        self.assertEqual(self.status()["visual_counts"]["diseased"], 0)
        self.brain.clear_frame()
        self.assertIn("camera_unavailable", [a["code"] for a in self.status()["alerts"]])
        self.leaves(False, 1)
        self.assertNotIn("28", self.status()["scenarios"])

    def test_missing_stop_ack_and_recovery(self):
        self.control.set_mode("auto")
        for _ in range(3):
            self.sample(temp=37)
        self.motor("fan")
        self.now += 2
        self.control.timer.fire()
        self.now += 3
        self.control.check_signal()
        self.assertEqual(self.port.commands[-1], "ALL_OFF")
        self.assertEqual(self.control.mode, "manual")
        self.assertIn("25", self.status()["scenarios"])
        with self.assertRaises(ControlError):
            self.control.manual_pulse("pump")
        self.motor("off")
        self.assertEqual(self.control.mode, "manual")
        self.assertIsNone(self.control.hardware_error)

    def test_wrong_motor_receipt_stops_immediately(self):
        self.control.manual_pulse("pump")
        self.motor("fan")
        self.assertEqual(self.port.commands[-1], "ALL_OFF")
        self.assertIn("25", self.status()["scenarios"])
        self.assertIsNone(self.brain.feedback.pending)

    def test_missing_followup_never_counts_as_success(self):
        self.run_trial("pump", dict(soil=12), dict(soil=None), None)
        self.assertIn("pump", self.status()["auto_blocked"])
        self.assertIn("hold_pump", {a["code"] for a in self.status()["alerts"]})

    def test_one_fan_target_still_high(self):
        self.run_trial("fan", dict(temp=36, rh=96), dict(temp=36, rh=78), "18")
        self.assertIn("19", [x["scenario"] for x in self.status()["feedback_log"]])
        self.assertIn("fan", self.status()["auto_blocked"])

    def test_sensor_gap_aborts_trial_before_recovery(self):
        self.control.set_mode("auto")
        for _ in range(3):
            self.sample(12)
        self.motor("pump")
        self.sample(60, step=16)
        self.assertEqual(self.port.commands[-1], "ALL_OFF")
        self.assertEqual(self.control.mode, "manual")
        self.assertEqual(self.status()["feedback_log"][0]["scenario"], "26")
        self.assertIsNone(self.brain.feedback.pending)

    def test_real_http_status_without_workers(self):
        from run import create_app
        import time
        app = create_app({}, Config(dry_adc=3500, wet_adc=1500), start_workers=False)
        controller = app.extensions["plant_controller"]
        controller.timer_factory = FakeTimer
        controller.attach(self.port, 7)
        controller.receive_event(dict(type="hello", device="plant_monitor", version=1))
        controller.receive_event(dict(type="motor", state="off"))
        controller.on_sensor(dict(temperature_c=36, humidity_pct=70, soil_adc=3300))
        controller.manual_pulse("pump")
        controller.receive_event(dict(type="motor", state="pump"))
        controller.timer.fire()
        controller.receive_event(dict(type="motor", state="off"))
        state = app.test_client().get("/api/status").get_json()
        self.assertIn("01", state["scenarios"])
        self.assertIn("pump", state["auto_blocked"])
        self.assertIn("chờ đo lại", state["feedback_log"][0]["message"])
        self.assertTrue(any("chờ đo lại" in text for text in state["advice"]))
        self.assertGreaterEqual(time.monotonic(), state["feedback_log"][0]["at"])

    def test_first_frame_grace_then_timeout(self):
        brain = Brain(Config(), startup_at=20)
        self.assertNotIn("28", brain.status(21)["scenarios"])
        self.assertIn("28", brain.status(36)["scenarios"])
        brain.set_frame([], 37, "normal", b"abc")
        self.assertNotIn("28", brain.status(37)["scenarios"])
        self.assertIn("28", brain.status(53)["scenarios"])
