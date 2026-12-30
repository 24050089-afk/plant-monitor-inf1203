"""In-memory command receipts and observations. Only sensor events advance a trial."""
from collections import deque
from datetime import datetime
from statistics import median


NAMES = {"pump": "Bơm nước", "fan": "Quạt", "nutrient": "Bơm dinh dưỡng"}


class Feedback:
    def __init__(self):
        self.log = deque(maxlen=32)
        self.pending = None
        self.holds = {}
        self.pumps = deque(maxlen=4)
        self.reset_samples()

    def reset_samples(self):
        self.steady = {}
        self.previous = None
        self.jump_until = 0
        self.frozen = set()
        self.recent = deque(maxlen=3)

    def record(self, now, text, code=None):
        self.log.appendleft(dict(time=datetime.now().strftime("%H:%M:%S"), at=now,
                                 message=text, scenario=code))

    def begin(self, motor, now, source, config):
        if self.pending:
            self.abort(now, "Có lệnh thủ công mới, không thể tách riêng tác động.")
        before = self.average() if self.recent and 0 <= now-self.recent[-1][0] <= config.max_sensor_age_s else {}
        self.pending = dict(motor=motor, start=now, before=before, phase="start", after=[])
        origin = "thủ công" if source == "manual" else "tự động"
        self.record(now, f"{NAMES[motor]} · đã gửi lệnh {origin}, chờ xác nhận.")

    def received(self, state, now):
        p = self.pending
        if not p:
            return
        motor = p["motor"]
        if state == motor and p["phase"] == "start":
            p["phase"] = "running"
            if motor == "pump":
                self.pumps.append(now)
            self.record(now, f"{NAMES[motor]} · ESP32 báo đang chạy.")
        elif state == "off" and p["phase"] == "running":
            if motor == "nutrient":
                self.record(now, "ESP32 báo đã dừng bơm dinh dưỡng. Kiểm tra lượng thực tế trước khi châm lại.", "20")
                self.pending = None
            else:
                p.update(phase="observe", stopped=now)
                self.record(now, f"{NAMES[motor]} · đã dừng, chờ đo lại.")

    def abort(self, now, reason, code=None):
        if self.pending:
            motor = self.pending["motor"]
            self.record(now, f"{NAMES[motor]} · {reason}", code)
            self.pending = None

    def average(self):
        return {key: median(row[key] for _, row in self.recent)
                for key in ("soil", "temp", "rh") if all(row[key] is not None for _, row in self.recent)}

    def blocked(self, now):
        blocked = set(self.holds)
        if self.pending:
            blocked.update(("pump", "fan"))
        if "soil" in self.frozen or now < self.jump_until or self.frequent(now):
            blocked.add("pump")
        if self.frozen & {"temp", "rh"}:
            blocked.add("fan")
        return blocked

    def frequent(self, now):
        return len(self.pumps) >= 3 and now-self.pumps[-3] < 3600

    def observe(self, now, soil, sensor, config):
        row = dict(soil=soil, temp=sensor.get("temperature_c"), rh=sensor.get("humidity_pct"))
        self.recent.append((now, row))
        for key, value in dict(soil=sensor.get("soil_adc"), temp=row["temp"], rh=row["rh"],
                               lux=sensor.get("lux")).items():
            if value is None or self.steady.get(key, (None,))[0] != value:
                self.steady[key] = (value, now)
                self.frozen.discard(key)
            elif now-self.steady[key][1] >= 3600:
                self.frozen.add(key)
        watering = self.pumps and now-self.pumps[-1] <= 300
        if soil is not None and self.previous is not None and soil-self.previous >= 20 and not watering:
            self.jump_until = now+120
        self.previous = soil
        p = self.pending
        if not p or p["phase"] != "observe":
            return
        pump = p["motor"] == "pump"
        elapsed = now-p["stopped"]
        if elapsed < (60 if pump else 20):
            return
        if not p["after"] or now-p["after"][-1][0] >= 1:
            p["after"].append((now, row))
        if len(p["after"]) < 3:
            return
        after = {key: median(r[key] for _, r in p["after"]) for key in p["before"]
                 if all(r[key] is not None for _, r in p["after"]) and key not in self.frozen}
        self.evaluate(now, p["motor"], p["before"], after, config)
        self.pending = None

    def evaluate(self, now, motor, before, after, config):
        def result(code, text, hold=False):
            self.record(now, text, code)
            if hold:
                self.holds[motor] = (code, text)
            else:
                self.holds.pop(motor, None)

        if motor == "pump" and "soil" in after:
            old, new = before["soil"], after["soil"]
            change = f"Độ ẩm đất {old:g}% → {new:g}%. "
            if new >= 85:
                result("16", change+"Đất rất ẩm. Kiểm tra thoát nước.", True)
            elif new <= old:
                result("15", change+"Chưa thấy độ ẩm tăng. Kiểm tra nước, ống và đầu dò.", True)
            elif new >= config.dry_trigger_pct:
                result("13", change+"Đã đạt ngưỡng, chưa cần tưới thêm.")
            elif new-old >= 2:
                result("14", change+"Đất vẫn khô. Chờ nước thấm và đo lại sau thời gian nghỉ.")
            else:
                result("15", change+"Thay đổi nhỏ, chưa rõ hiệu quả. Kiểm tra nước, ống và đầu dò.", True)
            return
        if motor == "fan":
            results = []
            for key, limit, delta, unit, label, code in (
                    ("temp", config.fan_temp_c, .5, " °C", "Nhiệt độ", "17"),
                    ("rh", config.fan_humidity_pct, 2, "%", "Độ ẩm không khí", "19")):
                if key not in before or before[key] < limit:
                    continue
                if key not in after:
                    results.append((None, f"Thiếu số đo {label.lower()} sau khi chạy quạt."))
                    continue
                old, new = before[key], after[key]
                text = f"{label} {old:g}{unit} → {new:g}{unit}. "
                if new < limit or old-new >= delta:
                    results.append((code, text+("Đã dưới ngưỡng." if new < limit else "Đã giảm, tiếp tục theo dõi.")))
                else:
                    results.append(("18", text+"Chưa giảm rõ. Kiểm tra hướng gió và vị trí cảm biến."))
            if results:
                for code, text in sorted(results, key=lambda item: item[0] in (None, "18")):
                    result(code, text, code in (None, "18"))
                return
        result(None, f"{NAMES[motor]} · thiếu số đo phù hợp để so sánh trước và sau.", True)

    def warnings(self, now):
        for motor, (code, text) in self.holds.items():
            yield code, "hold_"+motor, "Tạm khóa tự động", text, "Kiểm tra thiết bị và số đo trước khi bật lại chế độ tự động."
        if self.frozen:
            names = {"soil": "đất", "temp": "nhiệt độ", "rh": "độ ẩm không khí", "lux": "ánh sáng"}
            labels = ", ".join(names[k] for k in sorted(self.frozen))
            yield "23", "sensor_frozen", "Số đo không đổi", f"Không đổi trong ít nhất một giờ ({labels}).", "Kiểm tra đầu đo và đối chiếu bằng phép đo khác."
        if now < self.jump_until:
            yield "24", "soil_jump", "Độ ẩm đất tăng đột ngột", "Tăng ít nhất 20 điểm phần trăm mà chưa ghi nhận tưới gần đây.", "Kiểm tra nước từ bên ngoài và vị trí đầu dò."
        if self.frequent(now):
            yield "27", "pump_frequency", "Tưới nhiều lần", "Đã xác nhận ít nhất ba lần chạy bơm trong một giờ.", "Kiểm tra chậu, đường nước và đầu dò trước lần tưới tiếp theo."
