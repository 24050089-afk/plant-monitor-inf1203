"""Plant Monitor: camera masks, ESP32 telemetry, and local dashboard."""

import argparse
import ctypes
import json
import math
import os
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit

from plant_monitor.brain import Brain, Config
from plant_monitor.active_learning import LearningStore, model_fingerprint
from plant_monitor.learning_dataset import plan_split
from plant_monitor.learning_jobs import TrainingJob
from plant_monitor.control import Controller, ControlError
from plant_monitor.wifi_link import accept_board
from plant_monitor.monitor_protocol import parse_telemetry, parse_device_event
from plant_monitor.simulation import simulate_scenario
from plant_monitor.vision import FRUIT_CONFIDENCE, Vision, disease_input, draw_masks
from plant_monitor.history import History, HISTORY_RANGES
from plant_monitor.remote_viewer import create_remote_app

HERE = Path(__file__).resolve().parent
LEARNING_UI = HERE.parent / "smart-garden-tester"


def claim_instance(name="Local\\PlantMonitor_8766"):
    """Keep a second Windows process from opening the same camera and COM port."""
    if os.name != "nt":
        return None
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateMutexW.argtypes = (ctypes.c_void_p, ctypes.c_bool, ctypes.c_wchar_p)
    kernel.CreateMutexW.restype = ctypes.c_void_p
    kernel.CloseHandle.argtypes = (ctypes.c_void_p,)
    handle = kernel.CreateMutexW(None, False, name)
    if not handle:
        raise OSError("Không tạo được khóa Plant Monitor")
    if ctypes.get_last_error() == 183:
        kernel.CloseHandle(handle)
        raise RuntimeError("Plant Monitor đã chạy. Dùng cửa sổ web hiện tại hoặc dừng tiến trình cũ trước khi mở lại.")
    return kernel, handle


def camera_source(value):
    """Validate a server-side webcam index or IP camera stream URL."""
    if type(value) is int and 0 <= value <= 9:
        return value
    if isinstance(value, str) and len(value) <= 1024 and not any(c.isspace() or ord(c) < 32 for c in value):
        try:
            parsed = urlsplit(value)
            if parsed.scheme.lower() in ("http", "https", "rtsp") and parsed.hostname:
                return value
        except ValueError:
            pass
    raise ValueError("Chọn chỉ số webcam 0–9 hoặc URL http/https/rtsp hợp lệ")


def camera_label(source):
    if type(source) is int:
        return f"Webcam {source} trên máy chủ"
    return f"Camera mạng · {urlsplit(source).hostname}"


def load_config(path):
    config_path = Path(path).resolve()
    raw = json.loads(config_path.read_text(encoding="utf-8"))
    fields = set(Config.__dataclass_fields__)
    brain_config = Config(**{key: value for key, value in raw.items() if key in fields})
    brain_config.validate()
    inference_every = raw.get("inference_every", 1)
    if type(inference_every) is not int or not 1 <= inference_every <= 10:
        raise ValueError("inference_every phải là số nguyên trong khoảng 1..10")
    for key in ("smooth_disease", "healthy_enabled", "learning_auto_capture", "lan_viewer_enabled"):
        if type(raw.get(key, False)) is not bool:
            raise ValueError(f"{key} phải là true hoặc false")
    if raw.get("esp32_transport", "usb") not in ("usb", "wifi"):
        raise ValueError("esp32_transport phải là usb hoặc wifi")
    if type(raw.get("soil_gpio", 7)) is not int or raw.get("soil_gpio", 7) not in (7, 18):
        raise ValueError("soil_gpio phải là 7 hoặc 18")
    sample_interval = raw.get("sample_interval_s", 2)
    if type(sample_interval) not in (int, float) or not math.isfinite(sample_interval) or sample_interval <= 0:
        raise ValueError("sample_interval_s phải là số dương hữu hạn")
    leaf_display_confidence = raw.get("leaf_display_confidence", 0.5)
    if type(leaf_display_confidence) not in (int, float) or not 0 < leaf_display_confidence <= brain_config.min_confidence:
        raise ValueError("leaf_display_confidence phải lớn hơn 0 và không vượt min_confidence")
    for key in ("inference_imgsz", "disease_imgsz"):
        size = raw.get(key, 512)
        if type(size) is not int or not 320 <= size <= 1280 or size % 32:
            raise ValueError(f"{key} phải là bội số 32 trong khoảng 320..1280")
    interval = raw.get("learning_auto_interval_s", 30)
    if type(interval) not in (int, float) or not 5 <= interval <= 3600:
        raise ValueError("learning_auto_interval_s phải trong khoảng 5..3600")
    for key in ("yolo_weights", "support_weights", "fruit_weights"):
        if raw.get(key):
            weights = (config_path.parent / raw[key]).resolve()
            if not weights.is_file():
                raise ValueError(f"Không tìm thấy weights YOLO: {weights}")
            raw[key] = str(weights)
    if raw.get("camera_height") not in (None, 480, 720, 1080):
        raise ValueError("camera_height cần là 480, 720 hoặc 1080")
    raw["camera"] = camera_source(raw.get("camera", 0))
    return raw, brain_config


def create_app(settings, brain_config, start_workers=True, camera_stop_event=None):
    import cv2
    from flask import Flask, Response, jsonify, request, send_from_directory

    vision = None
    if settings.get("yolo_weights"):
        vision = Vision(settings["yolo_weights"], settings.get("support_weights"), settings.get("fruit_weights"))
    brain_config.fruit_confidence = FRUIT_CONFIDENCE if settings.get("fruit_weights") and vision else None
    model_classes = vision.classes if vision else []

    # A restart loses monotonic action history. Assume both motors just ran.
    brain = Brain(brain_config, startup_at=time.monotonic())
    learning = LearningStore(LEARNING_UI / "data", model_fingerprint(settings.get("yolo_weights")),
                             settings.get("learning_auto_interval_s", 30))
    training = TrainingJob(LEARNING_UI / "data" / "jobs", HERE / "training" / "learning_round.py",
                           settings.get("yolo_weights") or "")
    initial_camera = camera_source(settings.get("camera", 0))
    state = {"jpeg": None, "raw_frame": None, "drafts": [], "frame_id": 0,
             "mask_count": 0, "display_observations": [], "learning_error": None,
             "camera_error": None, "serial_error": None,
             "camera_source": initial_camera, "requested_camera": None,
             "camera_switch_error": None}
    lock = threading.RLock()
    camera_stop_event = camera_stop_event or threading.Event()
    wifi_board = settings.get("esp32_transport") == "wifi"
    controller = Controller(brain, lock=lock)
    app = Flask(__name__)
    app.extensions["plant_controller"] = controller
    app.extensions["learning_store"] = learning
    app.extensions["training_job"] = training
    history = History(HERE / "logs" / "garden.sqlite3")

    @app.get("/api/history")
    def history_view():
        period = request.args.get("range", "week")
        if period not in HISTORY_RANGES:
            return jsonify({"error": "Khoảng lịch sử không hợp lệ"}), 400
        return jsonify(history.view(period))

    def history_snapshot():
        with lock:
            payload = brain.status(time.monotonic()) | {"model_loaded": vision is not None}
            if controller.simulation_snapshot()["active"]:
                payload["sensor"] = None
                payload["soil_percent"] = None
            return payload

    if settings.get("lan_viewer_enabled", False):
        def remote_status():
            with lock:
                snapshot = brain.status(time.monotonic())
                return {key: snapshot[key] for key in (
                    "time", "camera", "growth_stage", "visual_counts", "fruit_total",
                    "sensor", "soil_percent", "alerts", "advice", "model_note")} | {
                        **controller.device_status(),
                        "esp32_transport": "wifi" if wifi_board else "usb",
                        "camera_fresh": snapshot["camera"] == "đang quan sát",
                        "disease_model_available": "diseased" in model_classes}

        def remote_camera():
            with lock:
                return state["jpeg"]

        app.extensions["remote_viewer"] = create_remote_app(
            os.environ.get("PLANT_LAN_TOKEN"), remote_status, remote_camera, history_view)

    @app.get("/", defaults={"filename": "monitor.html"})
    @app.get('/<any("style.css","theme.css","workspace.js","monitor.js"):filename>')
    def web_asset(filename):
        return send_from_directory(HERE / "web", filename)

    @app.get("/demo/<scene>.jpg")
    def demo_photo(scene):
        files = {
            "fruit": "ot_seg_v3_diseased/test/images/v2__ot__10_jpeg_jpg.rf.10085b8ac478b606c62ab71f35f2637a.jpg",
            "leaf": "camera_adaptation_v1/holdout/images/20261216T093637Z-a0ec6cc9.jpg",
        }
        if scene not in files:
            return "", 404
        path = HERE / "datasets" / files[scene]
        labels = path.parent.parent / "labels" / (path.stem + ".txt")
        if request.args.get("labels") != "1" or not labels.is_file():
            return send_from_directory(HERE / "datasets", files[scene])

        import numpy as np
        from plant_monitor.brain import CLASSES
        from plant_monitor.vision import COLORS

        frame = cv2.imread(str(path))
        if frame is None:
            return "", 404
        for line in labels.read_text(encoding="utf8").splitlines():
            values = line.split()
            if len(values) < 7 or len(values) % 2 != 1:
                continue
            coords = np.asarray(values[1:], dtype=float).reshape(-1, 2)
            points = np.rint(coords * frame.shape[1::-1]).astype(np.int32)
            color = COLORS[CLASSES[int(values[0])]]
            cv2.polylines(frame, [points], True, (12, 31, 15), 5, cv2.LINE_AA)
            cv2.polylines(frame, [points], True, color, 3, cv2.LINE_AA)
        return Response(cv2.imencode(".jpg", frame)[1].tobytes(), mimetype="image/jpeg")

    @app.get("/learning", defaults={"filename": "index.html"})
    @app.get('/learning/<any("style.css","app.js"):filename>')
    def learning_asset(filename):
        return send_from_directory(LEARNING_UI, filename)

    @app.get("/api/learning")
    def learning_queue():
        summary = learning.summary()
        with lock:
            summary["error"] = state["learning_error"]
            summary["auto_capture"] = settings.get("learning_auto_capture", False)
        return jsonify(summary)

    @app.get("/api/learning/train")
    def learning_train_status():
        result = training.status()
        result["can_run_smoke"] = bool(settings.get("yolo_weights"))
        try:
            if not settings.get("yolo_weights"):
                raise ValueError("Chưa có mô hình YOLO để tiếp tục huấn luyện")
            train_items, test_items, _ = plan_split(learning.items())
            result.update({"ready": True, "train_images": len(train_items),
                           "test_images": len(test_items)})
        except ValueError as exc:
            result.update({"ready": False, "readiness": str(exc)})
        return jsonify(result)

    @app.before_request
    def require_json():
        if request.endpoint and request.method == "POST" and not request.is_json:
            return jsonify({"error": "Yêu cầu JSON từ giao diện cục bộ"}), 415

    @app.post("/api/learning/train")
    def learning_train_start():
        if not settings.get("yolo_weights"):
            return jsonify({"error": "Chưa có mô hình YOLO để tiếp tục huấn luyện"}), 409
        body = request.get_json(silent=True)
        if not isinstance(body, dict) or set(body) != {"mode"}:
            return jsonify({"error": "Cần chọn mode camera hoặc smoke"}), 400
        try:
            return jsonify(training.start(learning.items(), body["mode"])), 202
        except (ValueError, RuntimeError) as exc:
            return jsonify({"error": str(exc)}), 409

    @app.get("/api/learning/<item_id>")
    def learning_item(item_id):
        try:
            return jsonify(learning.read(item_id))
        except (ValueError, FileNotFoundError):
            return jsonify({"error": "Không tìm thấy ảnh"}), 404

    @app.get("/api/learning/<item_id>/image")
    def learning_image(item_id):
        try:
            image = learning.image_path(item_id)
        except ValueError:
            return "Not found", 404
        return send_from_directory(image.parent, image.name)

    @app.post("/api/learning/capture")
    def learning_capture():
        with lock:
            frame = state["raw_frame"].copy() if state["raw_frame"] is not None else None
            drafts = state["drafts"][:]
            source = camera_label(state["camera_source"])
        try:
            record = learning.capture(frame, drafts, source)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 409
        return jsonify({"id": record["id"]}), 201

    @app.post("/api/learning/<item_id>/review")
    def learning_review(item_id):
        body = request.get_json(silent=True)
        if not isinstance(body, dict) or set(body) != {"status", "masks", "context"}:
            return jsonify({"error": "Cần status, masks và context"}), 400
        try:
            record = learning.review(item_id, body["status"], body["masks"], body["context"])
        except FileNotFoundError:
            return jsonify({"error": "Không tìm thấy ảnh"}), 404
        except (ValueError, TypeError) as exc:
            return jsonify({"error": str(exc)}), 400
        return jsonify(record)

    @app.get("/api/status")
    def status():
        with lock:
            payload = brain.status(time.monotonic())
            payload.update({key: state[key] for key in (
                "frame_id", "mask_count", "camera_error", "serial_error", "display_observations",
                "learning_error", "camera_switch_error")})
            payload.update(control=controller.snapshot(), device_connected=controller.ready,
                           simulation=controller.simulation_snapshot(),
                           esp32_transport="wifi" if wifi_board else "usb",
                           model_loaded=vision is not None, model_classes=model_classes,
                           display_leaf_confidence=settings.get("leaf_display_confidence", 0.5),
                           decision_confidence=brain_config.min_confidence)
            payload["fruit_model_loaded"] = bool(settings.get("fruit_weights") and vision)
            payload["camera_resolution"] = list(state["raw_frame"].shape[1::-1]) if state["raw_frame"] is not None else None
            payload["camera_source_label"] = camera_label(state["camera_source"])
            payload["camera_source_kind"] = "index" if type(state["camera_source"]) is int else "url"
            payload["camera_source_index"] = state["camera_source"] if type(state["camera_source"]) is int else None
            payload["camera_switching"] = state["requested_camera"] is not None
        return jsonify(payload)

    @app.post("/api/simulation")
    def simulation():
        body = request.get_json(silent=True)
        if not isinstance(body, dict) or set(body) != {"scenario"}:
            return jsonify({"error": "Cần chọn một tình huống mô phỏng"}), 400
        try:
            result = simulate_scenario(body["scenario"], brain_config)
            controller.start_simulation(body["scenario"], result["sensor"], ramp_s=30)
            result["simulation"] = controller.simulation_snapshot()
            return jsonify(result)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        except ControlError as exc:
            return jsonify({"error": str(exc), "control": controller.snapshot()}), 409

    @app.post("/api/simulation/heartbeat")
    def simulation_heartbeat():
        body = request.get_json(silent=True)
        if body != {}:
            return jsonify({"error": "Dữ liệu heartbeat mô phỏng không hợp lệ"}), 400
        if not controller.heartbeat_simulation():
            return jsonify({"error": "Không có tình huống mô phỏng đang chạy"}), 409
        return jsonify({"ok": True})

    @app.post("/api/simulation/stop")
    def stop_simulation():
        body = request.get_json(silent=True)
        if body != {}:
            return jsonify({"error": "Dữ liệu dừng mô phỏng không hợp lệ"}), 400
        return jsonify({"ok": True, "control": controller.stop_simulation()})

    def clear_camera(message):
        brain.clear_frame()
        state.update(jpeg=None, raw_frame=None, drafts=[], mask_count=0, display_observations=[],
                     camera_error=message)

    @app.post("/api/camera")
    def switch_camera():
        body = request.get_json(silent=True)
        if not isinstance(body, dict) or set(body) != {"source"}:
            return jsonify({"error": "Chỉ gửi một trường source"}), 400
        try:
            source = camera_source(body["source"])
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        with lock:
            if state["requested_camera"] is not None:
                return jsonify({"error": "Đang chuyển camera; chờ kết quả"}), 409
            if source == state["camera_source"]:
                return jsonify({"ok": True, "switching": False, "source": camera_label(source)})
            clear_camera("Đang chuyển camera...")
            state["camera_switch_error"] = None
            state["requested_camera"] = source
        return jsonify({"ok": True, "switching": True, "source": camera_label(source)}), 202

    @app.post("/api/control")
    def control():
        body = request.get_json(silent=True)
        if not isinstance(body, dict) or len(body) != 1:
            return jsonify({"error": "Chỉ gửi một lệnh mode hoặc action"}), 400
        try:
            if "mode" in body:
                result = controller.set_mode(body["mode"])
            elif body.get("action") == "off":
                result = controller.all_off()
            elif body.get("action") in ("pump", "fan", "nutrient"):
                result = controller.manual_pulse(body["action"])
            else:
                return jsonify({"error": "Lệnh không hợp lệ"}), 400
        except ControlError as exc:
            return jsonify({"error": str(exc), "control": controller.snapshot()}), 409
        return jsonify({"ok": True, "control": result})

    @app.get("/snapshot.png")
    def snapshot_image():
        with lock:
            frame = state["raw_frame"]
            fresh = brain.status(time.monotonic())["camera"] == "đang quan sát"
        if frame is None or not fresh:
            return "Không có ảnh mới", 409
        ok, png = cv2.imencode(".png", frame)
        if not ok:
            return "Không lưu được ảnh", 500
        return Response(png.tobytes(), mimetype="image/png", headers={
            "Cache-Control": "no-store", "Content-Disposition": "attachment; filename=garden.png"})

    @app.get("/camera.jpg")
    def camera_image():
        with lock:
            jpeg = state["jpeg"]
        return Response(jpeg or b"", mimetype="image/jpeg", status=200 if jpeg else 503,
                        headers={"Cache-Control": "no-store"})

    def camera_worker():
        interval = float(settings.get("sample_interval_s", 2))
        while not camera_stop_event.is_set():
            with lock:
                source = state["requested_camera"] if state["requested_camera"] is not None else state["camera_source"]
            camera = None
            try:
                camera = cv2.VideoCapture(source)
                opened = camera.isOpened()
                height = settings.get("camera_height")
                if opened and type(source) is int and height:
                    width = {480: 640, 720: 1280, 1080: 1920}[height]
                    try:
                        camera.set(cv2.CAP_PROP_FRAME_WIDTH, width)
                        camera.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
                        ok, first = camera.read()
                        matched = ok and first.shape[:2] == (height, width)
                    except cv2.error:
                        matched = False
                    if not matched:
                        camera.release()
                        camera = cv2.VideoCapture(source)
                        opened = camera.isOpened()
            except Exception:
                opened = False
            if not opened:
                with lock:
                    if state["requested_camera"] == source:
                        state["requested_camera"] = None
                        state["camera_switch_error"] = f"Không mở được {camera_label(source)}; đã quay lại nguồn trước."
                    state["camera_error"] = "Không mở được camera; đang thử lại."
                if camera is not None:
                    camera.release()
                camera_stop_event.wait(2)
                continue
            with lock:
                superseded = state["requested_camera"] is not None and state["requested_camera"] != source
                if not superseded:
                    switched = state["requested_camera"] == source
                    state["camera_source"] = source
                    state["requested_camera"] = None
                    state["camera_error"] = None
                    if switched:
                        state["camera_switch_error"] = None
            if superseded:
                camera.release()
                continue
            if vision:
                vision.reset()
            learning.use_source(camera_label(source))
            frame_number = 0
            cached_gray = None
            deadline = time.monotonic()
            try:
                while not camera_stop_event.is_set():
                    with lock:
                        if state["requested_camera"] is not None:
                            break
                    ok, frame = camera.read()
                    if not ok:
                        raise RuntimeError("Mất khung hình camera")
                    observations = []
                    displayed = []
                    display = frame
                    stride = settings.get("inference_every", 1)
                    infer = vision is not None and frame_number % stride == 0
                    if vision and stride > 1:
                        gray = cv2.resize(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), (64, 48))
                    quality = None
                    if infer:
                        disease_frame, quality = disease_input(frame)
                        with lock:
                            quality = brain.effective_quality(quality, time.monotonic())
                        view = cv2.cvtColor(cv2.resize(frame, (24, 18), interpolation=cv2.INTER_AREA),
                                            cv2.COLOR_BGR2GRAY).tobytes()
                    if quality == "low":
                        vision.reset()
                        cached_gray = None
                    elif infer:
                        display, observations, displayed = vision.process(
                            frame, brain_config.min_confidence,
                            settings.get("leaf_display_confidence", 0.5),
                            settings.get("inference_imgsz", 512),
                            brain_config.disease_confidence,
                            settings.get("disease_imgsz", settings.get("inference_imgsz", 512)),
                            brain_config.healthy_confidence, settings.get("healthy_enabled", True),
                            disease_frame=disease_frame, smooth_disease=settings.get("smooth_disease", False))
                        if stride > 1:
                            cached_gray, cached_display = gray, displayed
                    elif cached_gray is not None and cv2.mean(cv2.absdiff(gray, cached_gray))[0] < 12:
                        display = draw_masks(frame, vision.last_display)
                        displayed = cached_display
                    drafts = vision.last_drafts if infer else []
                    if infer and quality != "low" and settings.get("learning_auto_capture", False) and (
                            not drafts or any(item["confidence"] < brain_config.min_confidence for item in drafts)):
                        try:
                            learning.capture(frame, drafts, camera_label(source),
                                             "low_confidence" if drafts else "no_detection", automatic=True)
                            with lock:
                                state["learning_error"] = None
                        except (OSError, ValueError) as exc:
                            with lock:
                                state["learning_error"] = str(exc)
                    encoded, jpeg = cv2.imencode(".jpg", display)
                    if not encoded:
                        raise RuntimeError("Không mã hóa được ảnh camera")
                    with lock:
                        if state["requested_camera"] is not None:
                            break
                        if infer or vision is None:
                            brain.set_frame(observations, time.monotonic(), quality, view if infer else None)
                        state["jpeg"] = jpeg.tobytes()
                        state["raw_frame"] = frame.copy()
                        state["drafts"] = drafts
                        state["frame_id"] += 1
                        state["mask_count"] = len(displayed)
                        state["display_observations"] = displayed
                    frame_number += 1
                    # Carry at most one late frame across the inference/display pair.
                    now = time.monotonic()
                    deadline = max(now - interval, deadline + interval)
                    camera_stop_event.wait(max(0, deadline - now))
            except Exception as exc:
                with lock:
                    clear_camera(str(exc))
            finally:
                camera.release()
            with lock:
                switching = state["requested_camera"] is not None
            if not switching:
                camera_stop_event.wait(2)

    def serial_worker():
        import serial as pyserial
        while True:
            port = None
            last_hmi_send = 0.0
            last_uart_ping = 0.0
            try:
                if wifi_board:
                    port = accept_board(os.environ.get("PLANT_VIEWER_HOST"))
                else:
                    port = pyserial.Serial(settings["serial_port"], 115200, timeout=0.2, write_timeout=1)
                    time.sleep(2)
                controller.attach(port, settings.get("soil_gpio", 7))
                last_uart_sample = time.monotonic()
                if not wifi_board:
                    controller.heartbeat()
                    last_uart_ping = time.monotonic()
                with lock:
                    state["serial_error"] = None
                while True:
                    if not wifi_board and time.monotonic() - last_uart_ping >= 0.5:
                        controller.heartbeat()
                        last_uart_ping = time.monotonic()
                    if not wifi_board and time.monotonic() - last_uart_sample > brain_config.max_sensor_age_s:
                        raise TimeoutError("UART không có dữ liệu mới; kết nối lại ở chế độ thủ công")
                    line = port.readline().decode("ascii", errors="replace")
                    controller.check_signal()
                    event = parse_device_event(line)
                    if event:
                        controller.receive_event(event)
                    data = parse_telemetry(line)
                    if data:
                        last_uart_sample = time.monotonic()
                        controller.on_sensor(data)
                        now = time.monotonic()
                        if now - last_hmi_send >= 2:
                            with lock:
                                snapshot = brain.status(now)
                                controller.update_hmi(snapshot["growth_stage"], len(snapshot["alerts"]))
                            last_hmi_send = now
            except Exception as exc:
                with lock:
                    state["serial_error"] = str(exc)
            finally:
                with lock:
                    controller.detach()
                if port:
                    try:
                        port.close()
                    except OSError:
                        pass
            time.sleep(1 if wifi_board else 5)

    if start_workers:
        threading.Thread(target=history.run, args=(history_snapshot,), daemon=True).start()
        threading.Thread(target=camera_worker, name="plant-camera", daemon=True).start()
        if wifi_board or settings.get("serial_port"):
            threading.Thread(target=serial_worker, name="plant-esp32", daemon=True).start()
    return app


def main():
    parser = argparse.ArgumentParser(description="Local plant monitor")
    default_config = HERE / ("config.json" if (HERE / "config.json").is_file() else "config.example.json")
    parser.add_argument("--config", default=str(default_config))
    parser.add_argument("--lan", action="store_true", help="Mở API chỉ xem trên Wi-Fi nội bộ, cổng 8767")
    args = parser.parse_args()
    settings, brain_config = load_config(args.config)
    if args.lan:
        settings["lan_viewer_enabled"] = True
    instance = claim_instance()
    remote_server = None
    try:
        app = create_app(settings, brain_config)
        print("Plant Monitor: http://127.0.0.1:8766", flush=True)
        remote = app.extensions.get("remote_viewer")
        if remote:
            from werkzeug.serving import make_server
            host = os.environ.get("PLANT_VIEWER_HOST", "127.0.0.1")
            try:
                remote_server = make_server(host, 8767, remote, threaded=True)
            except (OSError, SystemExit) as exc:
                # Werkzeug exits with status 1 when binding fails.
                if isinstance(exc, SystemExit) and exc.code != 1:
                    raise
                print(f"Không mở được API Android tại {host}:8767. Web vẫn hoạt động.", flush=True)
            else:
                threading.Thread(target=remote_server.serve_forever, name="plant-remote-viewer", daemon=True).start()
                print(f"Android chỉ xem: http://{host}:8767", flush=True)
        app.run(host="127.0.0.1", port=8766, threaded=True, use_reloader=False)
    finally:
        if remote_server:
            remote_server.shutdown()
            remote_server.server_close()
        if instance:
            instance[0].CloseHandle(instance[1])


if __name__ == "__main__":
    main()
