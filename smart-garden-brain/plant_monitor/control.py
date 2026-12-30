"""Bounded, local-only motor control shared by HTTP and serial workers."""

import threading
import time
from math import isfinite
from plant_monitor.brain import GROWTH_STAGES
from plant_monitor.monitor_protocol import is_hello


class ControlError(Exception):
    pass


SIMULATION_HEARTBEAT_TIMEOUT_S = 10


class Controller:
    def __init__(self, brain, lock=None, clock=None, timer_factory=None):
        self.brain = brain
        self.lock = lock or threading.RLock()
        self.clock = clock or time.monotonic
        self.timer_factory = timer_factory or threading.Timer
        self.stop_deadline = None
        self.port = None
        self.soil_gpio = None
        self.verified = False
        self.nutrient_supported = False
        self.mode = "manual"
        self.motor_state = "unknown"
        self.requested_motor = "off"
        self.motor_until = None
        self.timer = None
        self.last_command = None
        self.last_source = None
        self.hardware_error = None
        self.sensor_simulation = None
        self._simulation_calibration = None
        self._simulation_startup_at = None
        self.last_hardware_sensor_at = None
        self.brain.config.auto_actuation = False

    def _send(self, command):
        if not self.port or not self.port.is_open:
            raise ControlError("ESP32-S3 chưa kết nối")
        try:
            self.port.write((command + "\n").encode("ascii"))
        except Exception as exc:
            raise ControlError(f"Không gửi được lệnh: {exc}") from exc
        self.last_command = command

    def _cancel_timer(self):
        if self.timer:
            self.timer.cancel()
            self.timer = None

    def heartbeat(self):
        """Send the UART watchdog heartbeat under the same lock as motor writes."""
        with self.lock:
            if self.port and self.port.is_open:
                self.port.write(b"PING\n")

    def attach(self, port, soil_gpio):
        with self.lock:
            self.stop_deadline = None
            self.brain.reset_sensor()
            self.last_hardware_sensor_at = None
            self.port = port
            self.soil_gpio = None
            self.verified = False
            self.nutrient_supported = False
            self.motor_until = None
            self.mode = "manual"
            self.brain.config.auto_actuation = False
            self.motor_state = "unknown"
            self.hardware_error = None
            self.requested_motor = "off"
            self._send(f"SOIL_PIN,{soil_gpio}")
            self._send("ALL_OFF")
            self._send("HELLO")
            self._send("START")

    def detach(self):
        with self.lock:
            self.stop_deadline = None
            self.brain.feedback.abort(self.clock(), "Mất kết nối. Chưa xác minh trạng thái hoặc hiệu quả.", "26")
            self._clear_sensor_simulation()
            self.brain.reset_sensor()
            self.last_hardware_sensor_at = None
            self._cancel_timer()
            self.mode = "manual"
            self.brain.config.auto_actuation = False
            self.soil_gpio = None
            self.verified = False
            self.nutrient_supported = False
            self.motor_until = None
            self.requested_motor = "off"
            self.motor_state = "unknown"
            if self.port and self.port.is_open:
                try:
                    self._send("ALL_OFF")
                    self._send("STOP")
                except ControlError:
                    pass
            self.port = None

    def receive_event(self, event):
        with self.lock:
            if is_hello(event):
                self.verified = True
                self.soil_gpio = event.get("soil_gpio")
                self.nutrient_supported = event.get("nutrient") is True
            elif event.get("type") == "motor" and event.get("state") in ("off", "pump", "fan", "nutrient"):
                self.motor_state = event["state"]
                if self.motor_state not in ("off", self.requested_motor):
                    self._missing_ack(self.motor_state)
                    self._stop_motor(suppress_error=True)
                    return
                self.brain.feedback.received(self.motor_state, self.clock())
                if self.motor_state == "off":
                    self.stop_deadline = None
                if self.motor_state in ("pump", "fan", "nutrient"):
                    self.hardware_error = None
                if self.motor_state == "off" and self.requested_motor == "off":
                    if self.hardware_error and (self.hardware_error["motor"] == "nutrient" or self.hardware_error["reason"] == "no_ack"):
                        self.hardware_error = None
                    self.motor_until = None
                    self._cancel_timer()
            elif event.get("type") == "motor_error":
                self.brain.feedback.abort(self.clock(), "ESP32 báo lỗi motor.")
                self.stop_deadline = None
                self.mode = "manual"
                self.brain.config.auto_actuation = False
                self.hardware_error = {"motor": event["motor"], "reason": event["reason"]}
                self.motor_state = "off"
                self.requested_motor = "off"
                self.motor_until = None
                self._cancel_timer()
                self._clear_sensor_simulation()

    def _missing_ack(self, motor):
        self.mode = "manual"
        self.brain.config.auto_actuation = False
        self.hardware_error = {"motor": motor, "reason": "no_ack"}
        self.brain.feedback.abort(self.clock(), "Thiếu xác nhận từ ESP32. Đã ngừng tự động.", "25")
        self.brain.feedback.holds[motor] = ("25", "Thiếu xác nhận từ ESP32. Kiểm tra trạng thái motor.")
        self._clear_sensor_simulation()

    def _stop_motor(self, suppress_error=False):
        with self.lock:
            self._cancel_timer()
            pending = self.brain.feedback.pending
            if pending and pending["phase"] == "start":
                self._missing_ack(pending["motor"])
            if self.motor_state in ("pump", "fan", "nutrient") and self.stop_deadline is None:
                self.stop_deadline = self.clock() + 3
            self.requested_motor = "off"
            self.motor_until = None
            if self.port and self.port.is_open:
                try:
                    self._send("ALL_OFF")
                except ControlError:
                    if not suppress_error:
                        raise

    def all_off(self):
        with self.lock:
            self.mode = "manual"
            self.brain.config.auto_actuation = False
            try:
                self._stop_motor()
            finally:
                self._clear_sensor_simulation()
            return self.snapshot()

    def set_mode(self, mode):
        if mode not in ("manual", "auto"):
            raise ControlError("Chế độ không hợp lệ")
        with self.lock:
            if mode == "manual":
                self.mode = "manual"
                self.brain.config.auto_actuation = False
                try:
                    self._stop_motor()
                finally:
                    self._clear_sensor_simulation()
                return self.snapshot()
            if mode == "auto" and not self.ready:
                raise ControlError("Cần ESP32-S3 Plant Monitor phản hồi trước khi bật tự động")
            self._stop_motor()
            if mode == "auto" and (self.hardware_error or self.motor_state in ("pump", "fan", "nutrient")):
                raise ControlError("Kiểm tra lỗi và chờ xác nhận dừng trước khi bật tự động")
            if mode == "auto" and self.mode == "manual":
                self.brain.feedback.holds.clear()
            self.mode = mode
            self.brain.config.auto_actuation = mode == "auto"
            return self.snapshot()

    @property
    def ready(self):
        return bool(self.verified and self.port and self.port.is_open)

    def _pulse(self, motor, source, now):
        if self.hardware_error and self.hardware_error["reason"] == "no_ack":
            raise ControlError("Chờ ESP32 xác nhận đã tắt motor")
        if motor == "nutrient":
            if not self.nutrient_supported:
                raise ControlError("Bơm dinh dưỡng chưa được đấu nối hoặc firmware chưa hỗ trợ")
            if source != "manual":
                raise ControlError("Bơm dinh dưỡng chỉ chạy thủ công")
            if self.motor_state != "off" or self.device_state("nutrient") == "fault":
                raise ControlError("Chờ ESP32 xác nhận đã tắt motor")
        if not self.ready:
            raise ControlError("ESP32-S3 Plant Monitor chưa sẵn sàng")
        if self.requested_motor != "off" or self.motor_state in ("pump", "fan", "nutrient"):
            raise ControlError("Motor đang chạy; chờ kết thúc hoặc bấm Tắt tất cả")
        if source == "manual":
            if self.mode != "manual":
                raise ControlError("Chuyển sang thủ công trước khi bấm chạy motor")
            min_gap = 10 if motor in ("pump", "nutrient") else 3
            if now - self.brain.last_action.get(motor.upper(), float("-inf")) < min_gap:
                raise ControlError(f"Chờ {min_gap} giây giữa hai lần chạy {motor}")
        elif self.mode != "auto":
            raise ControlError("Chế độ tự động chưa bật")
        duty = 255 if source == "manual" else 180
        self.hardware_error = None
        self._send(f"{motor.upper()},{duty}")
        self.brain.feedback.begin(motor, now, source, self.brain.config)
        if source == "auto":
            scores = self.brain.management(now)["scores"]
            self.brain.feedback.record(now, f"Điểm nhu cầu tưới {scores['PUMP'] if scores['PUMP'] is not None else '—'}, "
                                       f"thông gió {scores['FAN'] if scores['FAN'] is not None else '—'} trên 100.")
        self.requested_motor = motor
        self.motor_until = now + 2
        self.last_source = source
        self.brain.mark_action(f"{motor.upper()},{duty}", now)
        self._cancel_timer()

        def expire():
            with self.lock:
                if self.timer is timer:
                    self._stop_motor(suppress_error=True)

        timer = self.timer_factory(2, expire)
        self.timer = timer
        self.timer.daemon = True
        self.timer.start()
        return self.snapshot()

    def manual_pulse(self, motor):
        if motor not in ("pump", "fan", "nutrient"):
            raise ControlError("Thiết bị không hợp lệ")
        with self.lock:
            return self._pulse(motor, "manual", self.clock())

    def check_signal(self):
        """Disarm on a telemetry gap, even if the port is still open."""
        with self.lock:
            if self.stop_deadline is not None and self.clock() >= self.stop_deadline:
                self._missing_ack(self.motor_state)
                self._stop_motor(suppress_error=True)
                self.stop_deadline = None
            previous = self.last_hardware_sensor_at if self.sensor_simulation else self.brain.sensor_at
            if ((self.mode == "auto" or self.brain.feedback.pending) and previous is not None and
                    self.clock() - previous > self.brain.config.max_sensor_age_s):
                self.brain.feedback.abort(self.clock(), "Mất số đo, dừng tự động và hủy đánh giá.", "26")
                self.all_off()
                self.brain.reset_sensor()
                return
            simulation = self.sensor_simulation
            if simulation:
                now = self.clock()
                if now - simulation["heartbeat_at"] > SIMULATION_HEARTBEAT_TIMEOUT_S:
                    self.all_off()
                    return
                self._process_sensor(self._simulation_sensor(now), now)

    def on_sensor(self, data):
        with self.lock:
            self.check_signal()
            self.last_hardware_sensor_at = self.clock()
            if self.sensor_simulation:
                return
            now = self.clock()
            self._process_sensor(data, now)

    def _process_sensor(self, data, now):
        self.brain.set_sensor(data, now)
        if self.mode == "auto" and self.ready:
            actions = self.brain.proposed_actions(now)
            confirmed = self.motor_state == "off" or (
                self.brain.startup_at is None and self.motor_state == "unknown")
            if actions and self.requested_motor == "off" and confirmed and not self.hardware_error:
                self._pulse(actions[0].split(",", 1)[0].lower(), "auto", now)

    def _simulation_sensor(self, now):
        simulation = self.sensor_simulation
        progress = min(1.0, max(0.0, (now - simulation["started_at"]) / simulation["ramp_s"]))
        result = {}
        for key, target in simulation["target"].items():
            value = simulation["start"][key] + (target - simulation["start"][key]) * progress
            result[key] = round(value) if key == "soil_adc" else round(value, 2)
        return result

    def start_simulation(self, scenario_id, target_sensor, ramp_s=30):
        if (type(ramp_s) not in (int, float) or not isfinite(ramp_s) or
                not 1 <= ramp_s <= 120):
            raise ValueError("Thời gian tăng dần mô phỏng phải từ 1 đến 120 giây")
        if not isinstance(target_sensor, dict):
            raise ValueError("Số đo đích của tình huống không hợp lệ")
        limits = {"temperature_c": (-50, 150), "humidity_pct": (0, 100),
                  "lux": (0, 100000), "soil_adc": (0, 4095)}
        target = {}
        for key, (low, high) in limits.items():
            value = target_sensor.get(key)
            if (type(value) not in (int, float) or not isfinite(value) or
                    not low <= value <= high):
                raise ValueError(f"Số đo mô phỏng {key} không hợp lệ")
            target[key] = value

        with self.lock:
            self.check_signal()
            now = self.clock()
            if not self.ready:
                raise ControlError("Cần ESP32-S3 Plant Monitor sẵn sàng để chạy mô phỏng phần cứng")
            if (self.last_hardware_sensor_at is None or
                    now - self.last_hardware_sensor_at > self.brain.config.max_sensor_age_s):
                raise ControlError("Cần số đo cảm biến trực tiếp mới trước khi tăng dần tình huống")
            if self.sensor_simulation:
                start = self._simulation_sensor(now)
                if self.brain.feedback.pending:
                    self.brain.feedback.abort(now, "Đổi tình huống; chưa thể đánh giá tác động của lần chạy trước.")
                self.brain.reset_sensor()
            else:
                if self.mode != "manual":
                    raise ControlError("Chuyển bộ điều khiển về thủ công trước khi bắt đầu mô phỏng")
                if self.brain.feedback.pending:
                    raise ControlError("Đang chờ đánh giá một lệnh motor trước khi bắt đầu mô phỏng")
                current = self.brain.sensor
                missing = [key for key in ("temperature_c", "humidity_pct", "soil_adc")
                           if type(current.get(key)) not in (int, float) or
                           not isfinite(current[key])]
                if missing:
                    raise ControlError("Cần số đo hợp lệ cho " + ", ".join(missing) +
                                       " trước khi tăng dần tình huống")
                start = {
                    key: current.get(key) if type(current.get(key)) in (int, float)
                    and isfinite(current[key]) else value
                    for key, value in target.items()
                }
                if self.brain.config.dry_adc is None:
                    self._simulation_calibration = (None, None)
                    self.brain.config.dry_adc, self.brain.config.wet_adc = 4095, 0
                self.brain.reset_sensor()
                try:
                    self.set_mode("auto")
                except ControlError:
                    self._restore_simulation_calibration()
                    raise
                # Startup delay protects unattended automatic operation. A selected
                # demonstration uses the real motor cooldowns after prior actions.
                self._simulation_startup_at = self.brain.startup_at
                self.brain.startup_at = None

            self.sensor_simulation = {
                "scenario": scenario_id, "start": start, "target": target,
                "started_at": now, "ramp_s": float(ramp_s), "heartbeat_at": now,
            }
            self._process_sensor(self._simulation_sensor(now), now)
            return self.simulation_snapshot(now)

    def heartbeat_simulation(self):
        with self.lock:
            if not self.sensor_simulation:
                return False
            self.sensor_simulation["heartbeat_at"] = self.clock()
            return True

    def simulation_snapshot(self, now=None):
        with self.lock:
            if not self.sensor_simulation:
                return {"active": False}
            now = self.clock() if now is None else now
            simulation = self.sensor_simulation
            return {
                "active": True, "scenario": simulation["scenario"],
                "progress": min(1.0, max(0.0, (now - simulation["started_at"]) / simulation["ramp_s"])),
                "ramp_s": simulation["ramp_s"],
            }

    def stop_simulation(self):
        return self.all_off()

    def _restore_simulation_calibration(self):
        if self._simulation_calibration is None:
            return
        self.brain.config.dry_adc, self.brain.config.wet_adc = self._simulation_calibration
        self._simulation_calibration = None

    def _clear_sensor_simulation(self):
        if not self.sensor_simulation and self._simulation_calibration is None:
            return
        self.brain.feedback.abort(self.clock(), "Mô phỏng đã dừng; chưa xác minh hiệu quả của lần chạy.")
        self.sensor_simulation = None
        self._restore_simulation_calibration()
        self.brain.startup_at = self._simulation_startup_at
        self._simulation_startup_at = None
        self.brain.reset_sensor()

    def update_hmi(self, stage, alert_count):
        """Send a bounded status line without changing the last motor command."""
        with self.lock:
            if not self.ready:
                return
            safe_stage = stage if isinstance(stage, str) and stage in GROWTH_STAGES else "unknown"
            count = min(99, max(0, int(alert_count)))
            try:
                self.port.write(f"HMI,{safe_stage},{count},{self.mode}\n".encode("ascii"))
            except Exception as exc:
                raise ControlError(f"Không cập nhật được HMI: {exc}") from exc

    def device_state(self, motor):
        if not self.ready:
            return "offline"
        if motor == "nutrient" and not self.nutrient_supported:
            return "unsupported"
        if self.hardware_error and self.hardware_error["motor"] == motor:
            return "fault"
        if self.motor_state == motor:
            return "on" if self.requested_motor == motor else "stopping"
        if self.requested_motor == motor:
            return "starting"
        return "unknown" if self.motor_state == "unknown" else "off"

    def device_status(self):
        with self.lock:
            return {"soil_gpio": self.soil_gpio if self.ready else None,
                    "pump_state": self.device_state("pump"),
                    "nutrient_state": self.device_state("nutrient"),
                    "fan_state": self.device_state("fan")}

    def snapshot(self):
        with self.lock:
            return {"mode": self.mode, "ready": self.ready,
                    "motor_state": self.motor_state, "requested_motor": self.requested_motor,
                    "hardware_error": self.hardware_error,
                    "remaining_s": round(max(0, self.motor_until - self.clock()), 1) if self.motor_until else 0,
                    "last_command": self.last_command,
                    "last_source": self.last_source,
                    **self.device_status(),
                    "manual_nutrient_wait_s": round(max(0, 10 - (self.clock() - self.brain.last_action.get("NUTRIENT", float("-inf")))), 1),
                    "manual_pump_wait_s": round(max(0, 10 - (self.clock() - self.brain.last_action.get("PUMP", float("-inf")))), 1),
                    "manual_fan_wait_s": round(max(0, 3 - (self.clock() - self.brain.last_action.get("FAN", float("-inf")))), 1),
                    "pump_calibrated": self.brain.config.dry_adc is not None,
                    "dry_trigger_pct": self.brain.config.dry_trigger_pct,
                    "fan_temp_c": self.brain.config.fan_temp_c,
                    "fan_humidity_pct": self.brain.config.fan_humidity_pct,
                    "auto_pump_cooldown_s": self.brain.config.pump_cooldown_s,
                    "auto_fan_cooldown_s": self.brain.config.fan_cooldown_s}
