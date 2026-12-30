import sys
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from plant_monitor.brain import Brain, Config
from plant_monitor.control import Controller, ControlError
from plant_monitor.monitor_protocol import parse_device_event


class FakePort:
    def __init__(self):
        self.is_open = True
        self.commands = []
        self.fail = False

    def write(self, value):
        if self.fail:
            raise OSError("serial write failed")
        self.commands.append(value.decode("ascii").strip())


class FakeTimer:
    def __init__(self, seconds, callback):
        self.seconds = seconds
        self.callback = callback
        self.daemon = False
        self.cancelled = False

    def start(self):
        pass

    def cancel(self):
        self.cancelled = True

    def fire(self):
        if not self.cancelled:
            self.callback()


class ControlTests(unittest.TestCase):
    def setUp(self):
        self.now = [100.0]
        self.brain = Brain(Config(dry_adc=3500, wet_adc=1500))
        self.control = Controller(self.brain, lock=threading.RLock(), clock=lambda: self.now[0], timer_factory=FakeTimer)
        self.port = FakePort()

    def connect(self):
        self.control.attach(self.port, 7)
        self.control.receive_event(parse_device_event('{"type":"hello","device":"plant_monitor","version":1}'))

    def test_uart_heartbeat_keeps_command_state_and_reports_write_failure(self):
        self.connect()
        previous = self.control.last_command
        self.control.heartbeat()
        self.assertEqual(self.port.commands[-1], "PING")
        self.assertEqual(self.control.last_command, previous)
        self.port.fail = True
        with self.assertRaises(OSError):
            self.control.heartbeat()

    def test_manual_pulse_boundaries_for_both_motors_and_all_faults(self):
        self.connect()
        for motor, gap in (("pump", 10), ("fan", 3)):
            for reason in ("boot_held", "pwm_attach", "pwm_write"):
                self.now[0] += gap
                self.control.manual_pulse(motor)
                timer = self.control.timer
                self.assertEqual(timer.seconds, 2)
                self.assertEqual(self.port.commands[-1], motor.upper() + ",255")
                self.control.receive_event({"type": "motor_error", "motor": motor, "reason": reason})
                self.assertTrue(timer.cancelled)
                start = self.now[0]
                for delta in (0, 1, gap - .001):
                    self.now[0] = start + delta
                    with self.assertRaises(ControlError):
                        self.control.manual_pulse(motor)
                self.now[0] = start

    def test_hmi_status_requires_verified_device_and_keeps_motor_command(self):
        self.control.update_hmi("flowering", 2)
        self.assertEqual(self.port.commands, [])
        self.connect()
        previous = self.control.snapshot()["last_command"]
        self.control.update_hmi("flowering", 2)
        self.assertEqual(self.port.commands[-1], "HMI,flowering,2,manual")
        self.assertEqual(self.control.snapshot()["last_command"], previous)
        self.control.update_hmi("unsafe,100,auto", 999)
        self.assertEqual(self.port.commands[-1], "HMI,unknown,99,manual")

    def test_manual_pulse_and_all_off(self):
        with self.assertRaises(ControlError):
            self.control.manual_pulse("pump")
        self.connect()
        self.assertEqual(self.port.commands[:4], ["SOIL_PIN,7", "ALL_OFF", "HELLO", "START"])
        self.control.manual_pulse("pump")
        self.assertEqual(self.port.commands[-1], "PUMP,255")
        self.assertEqual(self.control.snapshot()["requested_motor"], "pump")
        with self.assertRaises(ControlError):
            self.control.manual_pulse("fan")
        self.control.receive_event(parse_device_event('{"type":"motor","state":"off"}'))
        self.assertFalse(self.control.timer.cancelled)
        self.control.receive_event(parse_device_event('{"type":"motor","state":"pump"}'))
        self.assertEqual(self.control.snapshot()["motor_state"], "pump")
        self.control.timer.fire()
        self.assertEqual(self.port.commands[-1], "ALL_OFF")
        self.control.receive_event(parse_device_event('{"type":"motor","state":"off"}'))
        self.assertEqual(self.control.snapshot()["motor_state"], "off")
        with self.assertRaises(ControlError):
            self.control.manual_pulse("pump")
        self.now[0] += 11
        self.control.manual_pulse("pump")
        self.control.all_off()
        self.assertEqual(self.control.snapshot()["mode"], "manual")
        self.assertEqual(self.port.commands[-1], "ALL_OFF")

    def test_manual_fan_uses_full_duty(self):
        self.connect()
        self.control.manual_pulse("fan")
        self.assertEqual(self.port.commands[-1], "FAN,255")
        self.assertEqual(self.control.snapshot()["last_source"], "manual")

    def test_nutrient_pump_is_blocked_without_hardware(self):
        self.connect()
        with self.assertRaisesRegex(ControlError, "chưa được đấu nối"):
            self.control._pulse("nutrient", "auto", self.now[0])
        self.assertNotIn("NUTRIENT,180", self.port.commands)

    def test_nutrient_requires_explicit_capability_and_confirmed_idle(self):
        self.connect()
        for flag in ("false", "1", '"true"', "null"):
            self.control.receive_event(parse_device_event(
                '{"type":"hello","device":"plant_monitor","version":1,"nutrient":' + flag + '}'))
            self.assertEqual(self.control.snapshot()["nutrient_state"], "unsupported")
            with self.assertRaises(ControlError):
                self.control.manual_pulse("nutrient")
        self.control.receive_event(parse_device_event(
            '{"type":"hello","device":"plant_monitor","version":1,"nutrient":true}'))
        with self.assertRaises(ControlError):
            self.control.manual_pulse("nutrient")
        self.control.receive_event({"type": "motor", "state": "off"})
        self.control.set_mode("auto")
        with self.assertRaises(ControlError):
            self.control.manual_pulse("nutrient")
        self.assertNotIn("NUTRIENT,255", self.port.commands)
        self.control.detach()
        self.assertEqual(self.control.snapshot()["nutrient_state"], "offline")
        self.connect()
        self.assertEqual(self.control.snapshot()["nutrient_state"], "unsupported")

    def test_nutrient_interlock_cooldown_and_water_independence(self):
        self.connect()
        self.control.receive_event(parse_device_event(
            '{"type":"hello","device":"plant_monitor","version":1,"nutrient":true}'))
        off = parse_device_event('{"type":"motor","state":"off"}')
        self.control.receive_event(off)
        self.assertEqual(self.control.manual_pulse("nutrient")["nutrient_state"], "starting")
        self.assertEqual(self.port.commands[-1], "NUTRIENT,255")
        timer = self.control.timer
        self.assertEqual(timer.seconds, 2)
        self.control.receive_event(parse_device_event('{"type":"motor","state":"nutrient"}'))
        self.assertEqual(self.control.snapshot()["nutrient_state"], "on")
        for motor in ("pump", "fan", "nutrient"):
            with self.assertRaises(ControlError):
                self.control.manual_pulse(motor)
        timer.fire()
        self.assertEqual(self.port.commands[-1], "ALL_OFF")
        self.assertEqual(self.control.snapshot()["nutrient_state"], "stopping")
        self.control.receive_event(off)
        self.now[0] += 2
        self.assertEqual(self.control.snapshot()["nutrient_state"], "off")
        with self.assertRaises(ControlError):
            self.control.manual_pulse("nutrient")
        self.control.manual_pulse("pump")
        timer.callback()
        self.assertEqual(self.port.commands[-1], "PUMP,255")
        self.control.all_off()
        self.control.receive_event(off)
        self.now[0] += 8
        self.control.manual_pulse("nutrient")
        self.control.receive_event(parse_device_event(
            '{"type":"motor_error","motor":"nutrient","reason":"pwm_write"}'))
        self.assertEqual(self.control.snapshot()["nutrient_state"], "fault")
        self.assertIsNone(self.control.timer)
        self.now[0] += 10
        self.control.all_off()
        with self.assertRaises(ControlError):
            self.control.manual_pulse("nutrient")
        self.control.receive_event(off)
        self.assertEqual(self.control.manual_pulse("nutrient")["nutrient_state"], "starting")

    def test_local_control_and_read_only_mobile_state(self):
        import os
        from unittest.mock import patch
        from run import create_app
        with patch.dict(os.environ, PLANT_LAN_TOKEN="z" * 32):
            app = create_app({"camera": 0, "lan_viewer_enabled": True}, Config(), start_workers=False)
        local = app.test_client()
        remote = app.extensions["remote_viewer"].test_client()
        auth = {"Authorization": "Bearer " + "z" * 32}
        action = {"action": "nutrient"}
        self.assertEqual(remote.post("/api/control", json=action, headers=auth).status_code, 404)
        self.assertEqual(local.post("/api/control", json=action).status_code, 409)
        device = app.extensions["plant_controller"]
        device.timer_factory = FakeTimer
        device.attach(self.port, 18)
        device.receive_event(parse_device_event(
            '{"type":"hello","device":"plant_monitor","version":1,"nutrient":true,"soil_gpio":18}'))
        device.receive_event({"type":"motor","state":"off"})
        self.assertEqual(local.post("/api/control", json=action).status_code, 200)
        for state, label in (("nutrient", "on"), ("off", "off")):
            device.receive_event({"type":"motor","state":state})
            mobile = remote.get("/api/status", headers=auth).json
            self.assertEqual(mobile["nutrient_state"], label)
            self.assertEqual(mobile["soil_gpio"], 18)
            self.assertEqual(mobile["pump_state"], "off")
            self.assertEqual(mobile["fan_state"], "off")
            self.assertNotIn("last_command", mobile)
            self.assertEqual(local.get("/api/status").json["control"]["nutrient_state"], label)
            if state == "nutrient":
                self.assertEqual(local.post("/api/control", json={"action":"off"}).status_code, 200)
        device.detach()

    def test_model_and_individual_states_follow_board_acknowledgements(self):
        import json
        for pin in (7, 18):
            self.control.attach(self.port, pin)
            self.assertEqual(self.port.commands[-4], f"SOIL_PIN,{pin}")
            self.assertIsNone(self.control.device_status()["soil_gpio"])
            hello = {"type":"hello", "device":"plant_monitor", "version":1,
                     "soil_gpio":pin, "nutrient":True}
            self.control.receive_event(parse_device_event(json.dumps(hello)))
            self.assertEqual(self.control.device_status()["soil_gpio"], pin)
            self.control.receive_event({"type":"motor", "state":"off"})
            for motor in ("pump", "nutrient", "fan"):
                self.now[0] += 11
                key = motor + "_state"
                self.assertEqual(self.control.manual_pulse(motor)[key], "starting")
                self.control.receive_event({"type":"motor", "state":motor})
                states = self.control.device_status()
                for other in ("pump", "nutrient", "fan"):
                    self.assertEqual(states[other + "_state"], "on" if other == motor else "off")
                self.control.timer.fire()
                self.assertEqual(self.control.device_status()[key], "stopping")
                self.control.receive_event({"type":"motor", "state":"off"})
                self.assertEqual(self.control.device_status()[key], "off")
            self.control.detach()
            self.assertEqual(self.control.device_status(), {
                "soil_gpio":None, "pump_state":"offline", "nutrient_state":"offline", "fan_state":"offline"})
            for invalid in (None, "7", True, 7.0, 8, 9, 10, 11, 12):
                hello["soil_gpio"] = invalid
                self.assertNotIn("soil_gpio", parse_device_event(json.dumps(hello)))

    def test_firmware_pins_do_not_overlap(self):
        import re
        source = (Path(__file__).resolve().parents[1] / "esp32/PlantMonitor/PlantMonitor.ino").read_text()
        pins = dict(re.findall(r"([A-Z_0-9]+) = ([0-9]+)", source))
        names = ("SDA_PIN", "SCL_PIN", "BOOT_BUTTON_GPIO", "FAN_EN", "FAN_IN1", "FAN_IN2",
                 "PUMP_EN", "PUMP_IN3", "PUMP_IN4", "NUTRIENT_ENA", "NUTRIENT_IN1", "NUTRIENT_IN2")
        values = [int(pins[key]) for key in names]
        self.assertEqual(values[-6:], [4, 6, 5, 12, 10, 11])
        self.assertEqual(len(set(values + [7, 18])), len(values) + 2)

    def test_motor_error_cancels_pulse_and_surfaces_reason(self):
        self.connect()
        self.control.manual_pulse("fan")
        event = parse_device_event('{"type":"motor_error","motor":"fan","reason":"pwm_attach"}')
        self.assertEqual(event, {"type": "motor_error", "motor": "fan", "reason": "pwm_attach"})
        self.control.receive_event(event)
        state = self.control.snapshot()
        self.assertEqual(state["motor_state"], "off")
        self.assertEqual(state["requested_motor"], "off")
        self.assertEqual(state["hardware_error"], {"motor": "fan", "reason": "pwm_attach"})
        self.assertTrue(self.control.timer is None)
        self.assertIsNone(parse_device_event('{"type":"motor_error","motor":"fan","reason":"unknown"}'))

    def test_auto_requires_verified_device_and_fresh_sensor(self):
        with self.assertRaises(ControlError):
            self.control.set_mode("auto")
        self.connect()
        self.control.set_mode("auto")
        self.assertTrue(self.brain.config.auto_actuation)
        self.control.on_sensor({"temperature_c": 27.0, "humidity_pct": 60.0, "lux": 1000.0, "soil_adc": 3200.0})
        self.assertEqual(self.port.commands[-1], "PUMP,180")
        self.control.all_off()
        self.assertFalse(self.brain.config.auto_actuation)
        with self.assertRaises(ControlError):
            self.control.manual_pulse("pump")
        self.control.on_sensor({"temperature_c": 27.0, "humidity_pct": 60.0, "lux": 1000.0, "soil_adc": 3200.0})
        self.assertEqual(self.port.commands[-1], "ALL_OFF")

    def test_detach_disarms_auto(self):
        self.connect()
        self.control.set_mode("auto")
        self.control.detach()
        self.assertFalse(self.control.ready)
        self.assertEqual(self.control.snapshot()["mode"], "manual")
        self.assertEqual(self.port.commands[-2:], ["ALL_OFF", "STOP"])

    def test_failed_all_off_cannot_arm_auto(self):
        self.connect()
        self.port.fail = True
        with self.assertRaises(ControlError):
            self.control.set_mode("auto")
        self.assertEqual(self.control.snapshot()["mode"], "manual")
        self.assertFalse(self.brain.config.auto_actuation)
        self.port.fail = False
        self.control.detach()

    def test_restart_locks_auto_until_cooldown_and_confirmed_off(self):
        self.brain.startup_at = 100
        self.connect()
        self.control.set_mode("auto")
        for t in range(100, 1901):
            self.now[0] = t
            self.control.on_sensor({"soil_adc": 3200})
        self.assertNotIn("PUMP,180", self.port.commands)
        self.control.receive_event({"type": "motor", "state": "off"})
        self.now[0] += 1
        self.control.on_sensor({"soil_adc": 3200})
        self.assertEqual(self.port.commands[-1], "PUMP,180")
        self.control.detach()
        self.connect()
        self.assertEqual(self.control.mode, "manual")
        self.assertEqual(self.brain.management(1901)["samples"], 0)
        self.assertEqual(self.brain.management(1901)["wait_s"]["PUMP"], 1800)

    def test_silent_board_disarms_even_before_next_reading(self):
        self.connect()
        self.control.on_sensor({"temperature_c": 25})
        self.control.set_mode("auto")
        self.now[0] += 16
        self.control.check_signal()
        self.assertEqual(self.control.mode, "manual")
        self.assertIsNone(self.brain.sensor_at)
        self.control.on_sensor({"temperature_c": 40})
        self.assertEqual(self.port.commands[-1], "ALL_OFF")

    def test_fuzzy_priority_changes_with_humidity(self):
        self.brain.startup_at = 0
        for humidity, expected in [(55, "PUMP"), (98, "FAN")]:
            self.brain.reset_sensor()
            for t in range(2000, 2003):
                self.brain.set_sensor({"soil_adc": 3100, "temperature_c": 35,
                                       "humidity_pct": humidity}, t)
            self.assertEqual(self.brain.management(2002)["priority"], expected)

    def test_noise_missing_channel_and_burst_after_recovery(self):
        self.brain.startup_at = 0
        for t in (2000, 2000.1, 2000.2):
            self.brain.set_sensor({"soil_adc": 3200}, t)
        self.assertIsNone(self.brain.management(2000.2)["priority"])
        for t, adc in enumerate([2300, 2300, 3400, None, 3400], 2020):
            self.brain.set_sensor({"soil_adc": adc}, t)
            self.assertIsNone(self.brain.management(t)["priority"])

    def test_startup_fan_wait_and_no_uncalibrated_irrigation(self):
        brain = Brain(Config(auto_actuation=True), startup_at=0)
        for t in range(297, 301):
            brain.set_sensor({"temperature_c": 36, "soil_adc": 3700}, t)
            self.assertEqual(brain.proposed_actions(t), [] if t < 300 else ["FAN,180"])
        self.assertIsNone(brain.management(300)["scores"]["PUMP"])

    def test_protocol_rejects_wrong_device(self):
        self.control.attach(self.port, 18)
        self.assertIsNone(parse_device_event('{"type":"hello","device":"other","version":1}'))
        self.assertFalse(self.control.ready)


if __name__ == "__main__":
    unittest.main()
