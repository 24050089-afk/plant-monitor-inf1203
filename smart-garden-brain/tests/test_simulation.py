import sys
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from plant_monitor.brain import Brain, Config
from plant_monitor.control import Controller, ControlError
from plant_monitor.simulation import simulate_scenario
from run import create_app


class FakePort:
    is_open = True

    def __init__(self):
        self.commands = []

    def write(self, value):
        self.commands.append(value.decode("ascii").strip())


class FakeTimer:
    def __init__(self, seconds, callback):
        self.seconds = seconds
        self.callback = callback
        self.daemon = False

    def start(self):
        pass

    def cancel(self):
        pass


class SimulationTests(unittest.TestCase):
    def test_startup_delay_does_not_block_selected_hardware_demo(self):
        config = Config(dry_adc=3500, wet_adc=1500)
        now = [100.0]
        brain = Brain(config, startup_at=100)
        controller = Controller(brain, lock=threading.RLock(), clock=lambda: now[0],
                                timer_factory=FakeTimer)
        port = FakePort()
        controller.attach(port, 7)
        controller.receive_event({"type": "hello", "device": "plant_monitor", "version": 1})
        controller.receive_event({"type": "motor", "state": "off"})
        live_sensor = {"temperature_c": 27, "humidity_pct": 64, "lux": 8400, "soil_adc": 2500}
        controller.on_sensor(live_sensor)
        target = simulate_scenario("hot-air", config, 100)["sensor"]
        controller.start_simulation("hot-air", target, ramp_s=30)
        self.assertIsNone(brain.startup_at)

        for second in range(1, 31):
            now[0] = 100 + second
            controller.heartbeat_simulation()
            controller.on_sensor(live_sensor)
        self.assertIn("FAN,180", port.commands)

        controller.stop_simulation()
        self.assertEqual(brain.startup_at, 100)
        self.assertEqual(controller.mode, "manual")

    def test_simulation_keeps_real_motor_cooldown(self):
        config = Config(dry_adc=3500, wet_adc=1500)
        now = [100.0]
        brain = Brain(config, startup_at=100)
        brain.last_action["FAN"] = 95
        controller = Controller(brain, lock=threading.RLock(), clock=lambda: now[0],
                                timer_factory=FakeTimer)
        port = FakePort()
        controller.attach(port, 7)
        controller.receive_event({"type": "hello", "device": "plant_monitor", "version": 1})
        controller.receive_event({"type": "motor", "state": "off"})
        live_sensor = {"temperature_c": 27, "humidity_pct": 64, "lux": 8400, "soil_adc": 2500}
        controller.on_sensor(live_sensor)
        controller.start_simulation("hot-air", simulate_scenario("hot-air", config, 100)["sensor"])

        for second in range(1, 31):
            now[0] = 100 + second
            controller.heartbeat_simulation()
            controller.on_sensor(live_sensor)
        self.assertNotIn("FAN,180", port.commands)
        controller.stop_simulation()

    def test_scenarios_use_brain_recommendations(self):
        config = Config()
        stable = simulate_scenario("stable", config, 100)
        self.assertIsNone(stable["motor"])
        self.assertFalse(any(stable["visual_counts"].values()))
        self.assertIsNone(stable["image_quality"])
        self.assertEqual(simulate_scenario("dry-soil", config, 100)["motor"], "pump")
        self.assertEqual(simulate_scenario("hot-air", config, 100)["motor"], "fan")
        self.assertEqual(simulate_scenario("humid-air", config, 100)["motor"], "fan")
        self.assertIsNone(simulate_scenario("low-light", config, 100)["motor"])
        self.assertEqual(simulate_scenario("combined-stress", config, 100)["motor"], "pump")
        self.assertNotIn("photo", simulate_scenario("stable", config, 100))
        self.assertFalse(config.auto_actuation)

    def test_endpoint_requires_ready_hardware_and_valid_scenario(self):
        config = Config(dry_adc=3500, wet_adc=1500)
        app = create_app({}, config, start_workers=False)
        controller = app.extensions["plant_controller"]
        before = controller.snapshot()
        client = app.test_client()

        response = client.post("/api/simulation", json={"scenario": "hot-air"})
        self.assertEqual(response.status_code, 409)
        self.assertEqual(controller.snapshot(), before)
        self.assertFalse(config.auto_actuation)
        self.assertEqual(client.post("/api/simulation", json={"scenario": "unknown"}).status_code, 400)
        self.assertEqual(client.post("/api/simulation", json={}).status_code, 400)

    def test_scenario_select_ramps_real_brain_and_auto_actuates_fake_hardware(self):
        config = Config(dry_adc=3500, wet_adc=1500)
        now = [100.0]
        brain = Brain(config, startup_at=None)
        controller = Controller(brain, lock=threading.RLock(), clock=lambda: now[0],
                                timer_factory=FakeTimer)
        port = FakePort()
        controller.attach(port, 7)
        controller.receive_event({"type": "hello", "device": "plant_monitor", "version": 1})
        controller.receive_event({"type": "motor", "state": "off"})
        controller.on_sensor({"temperature_c": 27, "humidity_pct": 64, "lux": 8400, "soil_adc": 2500})

        target = simulate_scenario("hot-air", config, 100)["sensor"]
        simulation = controller.start_simulation("hot-air", target, ramp_s=10)
        self.assertTrue(simulation["active"])
        self.assertEqual(controller.mode, "auto")
        self.assertAlmostEqual(brain.sensor["temperature_c"], 27)

        now[0] = 105
        controller.heartbeat_simulation()
        controller.on_sensor({"temperature_c": 27, "humidity_pct": 64, "lux": 8400, "soil_adc": 2500})
        self.assertAlmostEqual(brain.sensor["temperature_c"], 31)
        self.assertNotIn("FAN,180", port.commands)

        now[0] = 110
        controller.heartbeat_simulation()
        controller.on_sensor({"temperature_c": 27, "humidity_pct": 64, "lux": 8400, "soil_adc": 2500})
        self.assertAlmostEqual(brain.sensor["temperature_c"], 35)
        self.assertNotIn("FAN,180", port.commands)

        now[0] = 115
        controller.heartbeat_simulation()
        controller.on_sensor({"temperature_c": 27, "humidity_pct": 64, "lux": 8400, "soil_adc": 2500})
        self.assertEqual(port.commands[-1], "FAN,180")
        self.assertEqual(controller.timer.seconds, 2)

        controller.stop_simulation()
        self.assertEqual(controller.mode, "manual")
        self.assertFalse(brain.config.auto_actuation)
        self.assertFalse(controller.simulation_snapshot()["active"])
        self.assertIsNone(brain.sensor_at)

    def test_simulation_heartbeat_timeout_stops_auto_and_restores_manual(self):
        config = Config(dry_adc=3500, wet_adc=1500)
        now = [100.0]
        brain = Brain(config, startup_at=None)
        controller = Controller(brain, lock=threading.RLock(), clock=lambda: now[0],
                                timer_factory=FakeTimer)
        port = FakePort()
        controller.attach(port, 7)
        controller.receive_event({"type": "hello", "device": "plant_monitor", "version": 1})
        controller.receive_event({"type": "motor", "state": "off"})
        controller.on_sensor({"temperature_c": 27, "humidity_pct": 64, "lux": 8400, "soil_adc": 2500})
        controller.start_simulation("hot-air", simulate_scenario("hot-air", config, 100)["sensor"])

        now[0] = 111
        controller.check_signal()
        self.assertEqual(controller.mode, "manual")
        self.assertFalse(controller.simulation_snapshot()["active"])
        self.assertFalse(brain.config.auto_actuation)
        self.assertEqual(port.commands[-1], "ALL_OFF")

    def test_missing_live_sensor_stops_even_when_browser_heartbeat_is_fresh(self):
        config = Config(dry_adc=3500, wet_adc=1500)
        now = [100.0]
        brain = Brain(config, startup_at=None)
        controller = Controller(brain, lock=threading.RLock(), clock=lambda: now[0],
                                timer_factory=FakeTimer)
        port = FakePort()
        controller.attach(port, 7)
        controller.receive_event({"type": "hello", "device": "plant_monitor", "version": 1})
        controller.receive_event({"type": "motor", "state": "off"})
        controller.on_sensor({"temperature_c": 27, "humidity_pct": 64, "lux": 8400, "soil_adc": 2500})
        controller.start_simulation("hot-air", simulate_scenario("hot-air", config, 100)["sensor"])

        now[0] = 110
        controller.heartbeat_simulation()
        now[0] = 116
        controller.check_signal()
        self.assertEqual(controller.mode, "manual")
        self.assertFalse(controller.simulation_snapshot()["active"])
        self.assertFalse(brain.config.auto_actuation)
        self.assertEqual(port.commands[-1], "ALL_OFF")

    def test_scenario_rejects_missing_live_control_sensor_without_arming(self):
        config = Config(dry_adc=3500, wet_adc=1500)
        now = [100.0]
        brain = Brain(config, startup_at=None)
        controller = Controller(brain, lock=threading.RLock(), clock=lambda: now[0],
                                timer_factory=FakeTimer)
        port = FakePort()
        controller.attach(port, 7)
        controller.receive_event({"type": "hello", "device": "plant_monitor", "version": 1})
        controller.receive_event({"type": "motor", "state": "off"})
        controller.on_sensor({"temperature_c": 27, "humidity_pct": None, "lux": 8400, "soil_adc": 2500})

        with self.assertRaises(ControlError):
            controller.start_simulation("hot-air", simulate_scenario("hot-air", config, 100)["sensor"])
        self.assertEqual(controller.mode, "manual")
        self.assertFalse(config.auto_actuation)

    def test_api_select_and_stop_switch_auto_then_manual(self):
        config = Config(dry_adc=3500, wet_adc=1500)
        app = create_app({}, config, start_workers=False)
        controller = app.extensions["plant_controller"]
        port = FakePort()
        controller.attach(port, 7)
        controller.receive_event({"type": "hello", "device": "plant_monitor", "version": 1})
        controller.receive_event({"type": "motor", "state": "off"})
        controller.on_sensor({"temperature_c": 27, "humidity_pct": 64, "lux": 8400, "soil_adc": 2500})
        client = app.test_client()

        started = client.post("/api/simulation", json={"scenario": "hot-air"})
        self.assertEqual(started.status_code, 200)
        self.assertEqual(started.get_json()["simulation"]["scenario"], "hot-air")
        self.assertEqual(controller.snapshot()["mode"], "auto")
        self.assertEqual(client.post("/api/simulation/heartbeat", json={}).status_code, 200)

        stopped = client.post("/api/simulation/stop", json={})
        self.assertEqual(stopped.status_code, 200)
        self.assertEqual(controller.snapshot()["mode"], "manual")
        self.assertFalse(controller.simulation_snapshot()["active"])
        self.assertEqual(port.commands[-1], "ALL_OFF")


if __name__ == "__main__":
    unittest.main()
