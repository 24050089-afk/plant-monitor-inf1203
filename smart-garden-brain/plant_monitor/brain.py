"""Decision logic for one camera and one ESP32-S3 garden station."""

from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from math import isfinite
from plant_monitor.fuzzy import demand
from plant_monitor.feedback import Feedback
from plant_monitor.scenarios import context


FRUIT_CLASSES = ("chili_unripe", "chili_turning", "chili_ripe")
CLASSES = ("diseased", "healthy", *FRUIT_CLASSES, "chili_flower")
VISUAL_CLASSES = frozenset(CLASSES)
GROWTH_STAGES = {"seedling", "vegetative", "flowering", "fruiting", "ripening", "harvest_ready", "harvest_peak"}


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass
class Config:
    dry_adc: int | None = None
    wet_adc: int | None = None
    dry_trigger_pct: float = 30
    fan_temp_c: float = 32
    fan_humidity_pct: float = 85
    min_confidence: float = 0.65
    healthy_confidence: float = 0.65
    disease_confidence: float = 0.65
    evidence_window: int = 5
    evidence_hits: int = 3
    max_sensor_age_s: float = 15
    pump_cooldown_s: float = 1800
    fan_cooldown_s: float = 300
    nutrient_pump_enabled: bool = False
    nutrient_pump_cooldown_s: float = 86400
    auto_actuation: bool = False
    growth_stage_override: str | None = None

    fruit_confidence: float | None = None

    def validate(self):
        if self.fruit_confidence is not None and (type(self.fruit_confidence) not in (int, float)
                                                  or not 0 < self.fruit_confidence <= 1):
            raise ValueError("Ngưỡng trái phải trong khoảng (0, 1]")
        if type(self.auto_actuation) is not bool:
            raise ValueError("auto_actuation phải là true hoặc false")
        if type(self.nutrient_pump_enabled) is not bool:
            raise ValueError("nutrient_pump_enabled phải là true hoặc false")
        if self.nutrient_pump_enabled:
            raise ValueError("Bơm dinh dưỡng chỉ hỗ trợ thủ công, chưa có chân GPIO nào được phép tự châm (nutrient_pump_enabled=false)")
        if self.growth_stage_override is not None and self.growth_stage_override not in GROWTH_STAGES:
            raise ValueError("growth_stage_override không hợp lệ")
        if (self.dry_adc is None) != (self.wet_adc is None):
            raise ValueError("Cần cả hai mốc ADC khô và ướt")
        if self.dry_adc is not None and (type(self.dry_adc) is not int or type(self.wet_adc) is not int or not (0 <= self.wet_adc < self.dry_adc <= 4095)):
            raise ValueError("Mốc ADC ướt phải nhỏ hơn mốc khô, trong khoảng 0..4095")
        for name, low, high, strict_low in (
            ("dry_trigger_pct", 0, 100, False),
            ("fan_temp_c", -50, 150, False),
            ("fan_humidity_pct", 0, 100, False),
            ("min_confidence", 0, 1, True),
            ("healthy_confidence", 0, 1, True),
            ("disease_confidence", 0, 1, True),
            ("max_sensor_age_s", 0, None, True),
            ("pump_cooldown_s", 0, None, True),
            ("fan_cooldown_s", 0, None, True),
            ("nutrient_pump_cooldown_s", 0, None, True),
        ):
            value = getattr(self, name)
            if (type(value) not in (int, float) or not isfinite(value) or
                    (value <= low if strict_low else value < low) or
                    (high is not None and value > high)):
                raise ValueError(f"{name} ngoài khoảng hợp lệ")
        if (type(self.evidence_window) is not int or type(self.evidence_hits) is not int or
                not 0 < self.evidence_hits <= self.evidence_window):
            raise ValueError("evidence_hits phải nằm trong evidence_window")


@dataclass
class Brain:
    config: Config
    feedback: Feedback = field(default_factory=Feedback, init=False)
    sensor: dict = field(default_factory=dict)
    sensor_at: float | None = None
    frame_at: float | None = None
    camera_seen: bool = field(default=False, init=False)
    image_quality: str | None = None
    observations: list = field(default_factory=list)
    view: bytes | None = None
    persistent: bool = False
    leaf_seen: bool = False
    leaf_checks: int = 0
    clear_checks: int = 0
    last_check: float | None = None
    history: deque = field(init=False)
    stage_history: deque = field(init=False)
    last_action: dict = field(default_factory=dict)
    samples: deque = field(default_factory=lambda: deque(maxlen=5), init=False)
    startup_at: float | None = None

    def __post_init__(self):
        self.config.validate()
        self.history = deque(maxlen=self.config.evidence_window)
        self.stage_history = deque(maxlen=self.config.evidence_window)

    def reset_sensor(self):
        self.feedback.reset_samples()
        self.samples.clear()
        self.sensor_at = None
        self.sensor = {}

    def set_sensor(self, data, monotonic_now):
        if self.sensor_at is not None and not 0 < monotonic_now - self.sensor_at <= self.config.max_sensor_age_s:
            self.reset_sensor()
        self.sensor = data
        self.sensor_at = monotonic_now
        soil = self.soil_percent()
        self.feedback.observe(monotonic_now, soil, data, self.config)
        self.samples.append((monotonic_now, -soil if soil is not None else None,
                             data.get("temperature_c"), data.get("humidity_pct")))

    def management(self, now):
        c = self.config
        samples = [s for s in self.samples if 0 <= now - s[0] <= c.max_sensor_age_s]
        minimum = 3 if self.startup_at is not None else 1
        pump, fan, hot, humid = demand(samples, c, minimum)
        def wait(key, duration):
            start = max(self.last_action.get(key, float("-inf")),
                        self.startup_at if self.startup_at is not None else float("-inf"))
            return max(0, duration - (now - start))
        delays = {"PUMP": wait("PUMP", c.pump_cooldown_s), "FAN": wait("FAN", c.fan_cooldown_s)}
        scores = {"PUMP": pump, "FAN": fan}
        eligible = []
        if samples:
            _, soil, temp, humidity = samples[-1]
            if soil is not None and -soil < min(85, c.dry_trigger_pct):
                eligible.append("PUMP")
            if ((hot is not None and hot >= .5 and temp >= c.fan_temp_c) or
                    (humid is not None and humid >= .5 and humidity >= c.fan_humidity_pct)):
                eligible.append("FAN")
        blocked = self.feedback.blocked(now)
        ready = [key for key in eligible if key.lower() not in blocked and not delays[key] and (scores[key] or 0) >= .5]
        observing = self.frame_at is not None and 0 <= now - self.frame_at <= c.max_sensor_age_s
        flowering = self.growth_stage(observing)[0] == "flowering"
        leaf = observing and sum(self.history) >= c.evidence_hits
        prefer_fan = "FAN" in ready and (
            (flowering and temp is not None and temp >= c.fan_temp_c)
            or (leaf and humidity is not None and humidity >= c.fan_humidity_pct))
        choice = "FAN" if prefer_fan else max(ready, key=scores.get, default=None)
        return {"samples": len(samples), "minimum": minimum, "wait_s": delays,
                "scores": {k: None if v is None else round(100*v, 1) for k, v in scores.items()},
                "priority": choice}

    def effective_quality(self, quality, now):
        lux = self.sensor.get("lux")
        if (quality == "soft" and lux is not None and lux < 200 and self.sensor_at is not None
                and 0 <= now - self.sensor_at <= self.config.max_sensor_age_s):
            return "low"
        return quality

    def set_frame(self, observations, monotonic_now, quality=None, view=None):
        self.camera_seen = True
        if self.view is not None and view is not None:
            if len(view) != len(self.view) or sum(abs(a-b) for a, b in zip(view, self.view)) > 12*len(view):
                self.clear_frame()

        if self.frame_at is not None and monotonic_now - self.frame_at > self.config.max_sensor_age_s:
            self.clear_frame()
        quality = self.effective_quality(quality, monotonic_now)
        if quality == "low":
            self.clear_frame()
            self.frame_at = monotonic_now
            self.image_quality = quality
            return
        if self.view is None:
            self.view = view
        self.image_quality = quality
        accepted = []
        for item in observations:
            label = item.get("label")
            try:
                confidence = float(item.get("confidence", 0))
            except (TypeError, ValueError):
                continue
            threshold = (self.config.disease_confidence if label == "diseased" else
                         self.config.healthy_confidence if label == "healthy" else self.config.min_confidence)
            if label in ("chili_ripe", "chili_unripe") and self.config.fruit_confidence is not None:
                threshold = self.config.fruit_confidence
            if label in VISUAL_CLASSES and isfinite(confidence) and threshold <= confidence <= 1:
                accepted.append({"label": label, "confidence": round(confidence, 3)})
        self.observations = accepted
        self.frame_at = monotonic_now
        self.history.append(any(x["label"] == "diseased" for x in accepted))
        self.stage_history.append(self.phase_from_counts(self.visual_counts()))
        if quality != "normal" or not view:
            self.clear_checks = 0
            return
        if self.history[-1]:
            self.clear_checks = 0
        if self.last_check is not None and monotonic_now-self.last_check < 5:
            return
        if self.history[-1] and sum(self.history) >= self.config.evidence_hits:
            self.leaf_seen = True
            self.leaf_checks += 1
            self.last_check = monotonic_now
            self.persistent = self.leaf_checks >= 3
        elif self.leaf_seen and not any(self.history):
            self.clear_checks += 1
            self.last_check = monotonic_now
            if self.clear_checks >= 3:
                self.persistent = self.leaf_seen = False
                self.leaf_checks = 0


    def clear_frame(self):
        self.view = self.last_check = None
        self.leaf_seen = self.persistent = False
        self.leaf_checks = self.clear_checks = 0
        """Drop visual evidence when the camera source changes."""
        self.frame_at = None
        self.image_quality = None
        self.observations = []
        self.history.clear()
        self.stage_history.clear()

    def visual_counts(self):
        counts = {label: 0 for label in VISUAL_CLASSES}
        for item in self.observations:
            counts[item["label"]] += 1
        return counts

    @staticmethod
    def phase_from_counts(counts):
        ripe, turning, unripe = (counts[label] for label in ("chili_ripe", "chili_turning", "chili_unripe"))
        if ripe >= 2 and ripe >= turning + unripe:
            return "harvest_peak"
        if ripe:
            return "harvest_ready"
        if turning:
            return "ripening"
        if unripe:
            return "fruiting"
        if counts["chili_flower"]:
            return "flowering"
        return "unknown"

    def growth_stage(self, camera_fresh):
        if camera_fresh and self.stage_history:
            stage = self.stage_history[-1]
            c = self.config
            if stage != "unknown" and self.stage_history.count(stage) >= c.evidence_hits:
                return stage, f"suy từ số hoa/trái trong {c.evidence_hits}/{c.evidence_window} khung hình"
        if self.config.growth_stage_override:
            return self.config.growth_stage_override, "người dùng đặt"
        return "unknown", "chưa đủ bằng chứng"

    def soil_percent(self):
        value = self.sensor.get("soil_adc")
        c = self.config
        if value is None or c.dry_adc is None:
            return None
        return round(max(0, min(100, (c.dry_adc - value) * 100 / (c.dry_adc - c.wet_adc))), 1)

    def status(self, monotonic_now):
        c = self.config
        fresh = self.sensor_at is not None and 0 <= monotonic_now - self.sensor_at <= c.max_sensor_age_s
        soil = self.soil_percent() if fresh else None
        alerts = []
        advice = []

        def warn(code, title, message, action, *, notice=False):
            alerts.append({"code": code, "title": title, "message": message,
                           "action": action, "level": "info" if notice else "warning"})
            advice.append(action)

        if self.frame_at is None:
            camera = "chưa có ảnh"
        elif monotonic_now - self.frame_at > c.max_sensor_age_s:
            camera = "ảnh đã cũ"
        else:
            camera = "đang quan sát"
        observing = camera == "đang quan sát"
        counts = self.visual_counts() if observing else dict.fromkeys(VISUAL_CLASSES, 0)
        stage, stage_source = self.growth_stage(observing)
        total_fruits = sum(counts[label] for label in FRUIT_CLASSES)
        ripe_share = round(100 * counts["chili_ripe"] / total_fruits, 1) if total_fruits else None

        # The dashboard and mobile viewer use the same order of attention.
        warnings = list(self.feedback.warnings(monotonic_now))
        for _, code, title, message, action in warnings:
            warn(code, title, message, action)
        if observing and self.persistent:
            warn("diseased", "Kiểm tra cây ngay", "Dấu hiệu trên lá lặp lại qua nhiều lần quan sát cùng góc.",
                 "Kiểm tra trực tiếp cả hai mặt lá và đối chiếu ảnh trước khi xử lý.")
        elif observing and self.leaf_seen and sum(self.history) < c.evidence_hits:
            warn("leaf_review", "Đang kiểm tra lại lá", "Chưa đủ ảnh rõ cùng góc để hạ cảnh báo.",
                 "Giữ camera ổn định và tiếp tục quan sát lá.")
        if observing and sum(self.history) >= c.evidence_hits and not self.persistent:
            warn("diseased", "Kiểm tra lá",
                 f"AI thấy lá bất thường trong {sum(self.history)}/{len(self.history)} khung hình gần nhất. Chưa xác định được nguyên nhân.",
                 "Chụp rõ hai mặt lá và so sánh với lá bên cạnh. Đừng tự châm dinh dưỡng theo cảnh báo này.")
        if not fresh:
            warn("sensor_stale", "Thiếu số đo mới",
                 "Chưa nhận được số đo từ ESP32." if self.sensor_at is None else
                 f"Số đo đã quá {c.max_sensor_age_s:g} giây. Dữ liệu cũ đã được ẩn.",
                 "Kiểm tra kết nối ESP32 và chờ số đo mới trước khi quyết định tưới hoặc bật quạt.")
        else:
            temp, humidity = self.sensor.get("temperature_c"), self.sensor.get("humidity_pct")
            if soil is not None and soil < min(c.dry_trigger_pct, 85):
                warn("soil_dry", "Đất có thể đang khô",
                     f"Độ ẩm đất {soil:g}%, dưới ngưỡng {c.dry_trigger_pct:g}%.",
                     "Kiểm tra đất gần rễ và vị trí đầu dò. Nếu đất khô, tưới từng ít một rồi đo lại sau khi nước thấm.")
            if temp is not None and temp >= c.fan_temp_c:
                warn("air_hot", "Nhiệt độ cao", f"Nhiệt độ {temp:g} °C, ngưỡng {c.fan_temp_c:g} °C.",
                     "Kiểm tra xem nắng có chiếu vào cảm biến không. Nếu vẫn nóng, tăng thông gió rồi đo lại.")
            if humidity is not None and humidity >= c.fan_humidity_pct:
                warn("air_humid", "Không khí ẩm", f"Độ ẩm không khí {humidity:g}%, ngưỡng {c.fan_humidity_pct:g}%.",
                     "Kiểm tra nước đọng trên lá, giữ tán cây thông thoáng và theo dõi độ ẩm sau đó.")
            missing = [label for key, label in (("temperature_c", "nhiệt độ"), ("humidity_pct", "độ ẩm không khí"),
                                               ("soil_adc", "độ ẩm đất"), ("lux", "ánh sáng"))
                       if key in self.sensor and self.sensor[key] is None]
            if missing:
                warn("sensor_missing", "Thiếu dữ liệu cảm biến", "Chưa đọc được " + ", ".join(missing) + ".",
                     "Kiểm tra các đầu đo thiếu dữ liệu. Chờ giá trị hợp lệ trước khi sử dụng số đo đó.")
            if self.sensor.get("soil_adc") is not None and c.dry_adc is None:
                warn("soil_uncalibrated", "Chưa hiệu chuẩn đất",
                     "Đã nhận tín hiệu đầu dò nhưng chưa tính được độ ẩm đất.",
                     "Đo và lưu hai mốc đất khô và ướt trên cùng đầu dò. Trong lúc chờ, kiểm tra đất trực tiếp.")
        if observing and self.image_quality == "low":
            warn("image_unclear", "Ảnh chưa đủ rõ", "Tạm dừng đánh giá lá và trái.",
                 "Giữ camera cố định, chỉnh nét vào tán cây và tăng ánh sáng.")
        if stage in ("harvest_ready", "harvest_peak") and counts["chili_ripe"]:
            warn(stage, "Nhiều trái chín" if stage == "harvest_peak" else "Có trái chín",
                 f"Camera thấy {counts['chili_ripe']}/{total_fruits} trái đã chín trong ảnh.",
                 "Kiểm tra màu từng trái trên cây và thu hái những trái đạt độ chín mong muốn.", notice=True)
        camera_missing = not observing and (self.camera_seen or (
            self.startup_at is not None and monotonic_now-self.startup_at > c.max_sensor_age_s))
        if camera_missing:
            warn("camera_unavailable", "Chưa có ảnh mới", "Đánh giá lá và trái đang tạm dừng.",
                 "Kiểm tra nguồn camera và chờ ảnh mới trước khi đánh giá lá hoặc trái.")
        elif not observing:
            advice.append("Đang chờ camera gửi ảnh đầu tiên.")
        elif self.image_quality == "soft":
            advice.append("Ảnh hơi mờ. Chỉnh lại tiêu cự rồi đối chiếu với ảnh rõ hơn.")
        if stage == "flowering":
            advice.append("Theo dõi hoa mới và hoa rụng. Ghi lại nhiệt độ và độ ẩm nếu hoa rụng nhiều.")
        elif stage == "fruiting":
            advice.append("Quan sát trái non, kiểm tra cành mang nhiều trái và theo dõi độ ẩm đất.")
        elif stage == "ripening":
            advice.append("So sánh màu trái mỗi ngày dưới cùng ánh sáng để nhận biết khi trái chín.")
        elif stage == "seedling":
            advice.append("Kiểm tra lá non và độ ẩm lớp đất quanh gốc cây con.")
        elif stage == "vegetative":
            advice.append("Quan sát lá mới và mặt dưới lá. Ghi lại các đốm hoặc lá bị cong.")
        if counts["chili_flower"] and total_fruits:
            advice.append("Cây đang có cả hoa và trái. Tiếp tục theo dõi các đợt ra trái sau.")
        if counts["healthy"] and counts["diseased"]:
            advice.append("Lá có vẻ khỏe ở một vùng không phủ nhận dấu hiệu bệnh tại vùng khác.")
        management = self.management(monotonic_now)
        cases = context(c, self.sensor if fresh else {}, soil, stage,
                        observing and sum(self.history) >= c.evidence_hits, counts,
                        self.image_quality if observing else None, management["priority"])
        if observing and self.persistent:
            cases["21"] = "Dấu hiệu lặp lại. Không tự suy ra cây thiếu dinh dưỡng."
        if observing and self.clear_checks >= 3 and not any(self.history) and self.image_quality == "normal":
            cases["22"] = "Ba lần kiểm tra ảnh rõ cùng góc chưa thấy lại dấu hiệu. Tiếp tục theo dõi, chưa thể kết luận cây đã khỏe."
        if camera_missing or self.image_quality == "low":
            cases["28"] = "Chỉ dùng dữ liệu môi trường còn hiệu lực trong khi chờ ảnh rõ."
        advice.extend(cases.values())
        if self.feedback.pending:
            advice.append("Đang chờ phản hồi. Tạm dừng các lệnh tự động mới.")
        if not advice:
            advice.append("Tiếp tục theo dõi độ ẩm đất và xem cả những lá nằm ngoài khung hình.")
        if fresh:
            for key, label in (("PUMP", "Tưới"), ("FAN", "Thông gió")):
                delay = management["wait_s"][key]
                score = management["scores"][key]
                if score is not None:
                    advice.append(f"{label} – mức cần thiết {score:g}/100.")
                if c.auto_actuation and score is not None and score >= 50 and delay > 0:
                    advice.append(f"{label} tự động còn trong thời gian chờ khoảng {delay:.0f} giây.")
        events = list(self.feedback.log)
        advice[len(alerts):len(alerts)] = [f"{e['time']} · {e['message']}" for e in events[:5]]
        cases.update({n: text for n, _, _, text, _ in warnings if n})
        return {"feedback_log": events, "auto_blocked": sorted(self.feedback.blocked(monotonic_now)),
                "time": utc_now(), "camera": camera, "management": management, "scenarios": list(cases),
                "image_quality": self.image_quality if camera == "đang quan sát" else None,
                "growth_stage": stage, "growth_stage_source": stage_source,
                "visual_counts": counts, "fruit_total": total_fruits, "ripe_share_pct": ripe_share,
                "season_scope": "Chỉ đếm trong khung camera hiện tại; không ước lượng toàn vườn hay sản lượng vụ.",
                "visual_observations": self.observations if camera == "đang quan sát" else [],
                "sensor": self.sensor if fresh else None, "soil_percent": soil,
                "alerts": alerts, "advice": advice,
                "model_note": "Nhãn lá là tên lớp trong bộ dữ liệu; cần kiểm định tính phù hợp với cây ớt trước khi coi là chẩn đoán."}

    def proposed_actions(self, monotonic_now):
        """Only return short bounded commands when explicitly armed and data is fresh."""
        if self.config.auto_actuation is not True:
            return []
        state = self.status(monotonic_now)
        if state["sensor"] is None:
            return []
        codes = {item["code"] for item in state["alerts"]}
        if ("diseased" in codes and self.config.nutrient_pump_enabled and
                monotonic_now - self.last_action.get("NUTRIENT", float("-inf")) >= self.config.nutrient_pump_cooldown_s):
            return ["NUTRIENT,180"]
        priority = state["management"]["priority"]
        return [f"{priority},180"] if priority else []

    def mark_action(self, command, monotonic_now):
        self.last_action[command.split(",", 1)[0]] = monotonic_now
