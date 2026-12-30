"""One bounded, local training process launched from the review web page."""

import atexit
import json
import re
import subprocess
import sys
import threading
import time
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from plant_monitor.learning_dataset import plan_split


class TrainingJob:
    def __init__(self, root, script, weights, timeout_s=300):
        self.root = Path(root)
        self.script = Path(script)
        self.weights = str(weights)
        self.timeout_s = timeout_s
        self.lock = threading.Lock()
        self.proc = None
        self.state = "idle"
        self.started = None
        self.job_id = None
        self.mode = None
        self.result = None
        self.message = ""
        reports = sorted(self.root.glob("*.json")) if self.root.exists() else []
        if reports:
            self.job_id = reports[-1].stem
            self.state = "completed"
            self.result = json.loads(reports[-1].read_text(encoding="utf-8"))
            self.mode = self.result.get("mode")
            self.message = "Kết quả lượt train gần nhất; mô hình đang chạy chưa đổi"
        atexit.register(self.stop)

    def start(self, records, mode="camera"):
        if mode not in ("camera", "smoke"):
            raise ValueError("Chế độ train không hợp lệ")
        if mode == "camera":
            plan_split(records)
        with self.lock:
            if self.state == "running":
                raise RuntimeError("Đã có lượt huấn luyện đang chạy")
            self.root.mkdir(parents=True, exist_ok=True)
            self.job_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid4().hex[:6]
            self.mode = mode
            self.result = None
            self.started = time.monotonic()
            self.state = "running"
            self.message = ("Đang thử đường chạy trên bộ dữ liệu gốc" if mode == "smoke"
                            else "Đang huấn luyện và kiểm tra trên ảnh đã duyệt")
            threading.Thread(target=self._run, args=(self.job_id, mode), daemon=True,
                             name="plant-learning").start()
            return self.status_unlocked()

    def _run(self, job_id, mode):
        log = self.root / (job_id + ".log")
        report = self.root / (job_id + ".json")
        command = [sys.executable, str(self.script), "--epochs", "1" if mode == "smoke" else "2", "--imgsz", "512",
                   "--batch", "4", "--workers", "0", "--base-train-limit", "240",
                   "--report-to", str(report), "--weights", self.weights]
        if mode == "smoke":
            command.append("--base-only")
        try:
            with log.open("w", encoding="utf-8") as output:
                proc = subprocess.Popen(command, cwd=self.script.parent, stdout=output,
                                        stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
                with self.lock:
                    self.proc = proc
                try:
                    code = proc.wait(timeout=self.timeout_s)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
                    with self.lock:
                        self.state = "timed_out"
                        self.message = "Đã dừng sau 5 phút. Chưa có kết quả so sánh hoàn chỉnh."
                    return
            with self.lock:
                if code == 0 and report.is_file():
                    self.result = json.loads(report.read_text(encoding="utf-8"))
                    self.state = "completed"
                    self.message = "Đã huấn luyện và kiểm tra; mô hình đang chạy chưa đổi"
                else:
                    self.state = "failed"
                    self.message = "Huấn luyện chưa hoàn tất; xem lỗi trong nhật ký"
        except (OSError, ValueError) as exc:
            with self.lock:
                self.state = "failed"
                self.message = str(exc)
        finally:
            with self.lock:
                self.proc = None

    def status_unlocked(self):
        elapsed = int(time.monotonic() - self.started) if self.started else 0
        result = {"state": self.state, "job_id": self.job_id, "message": self.message,
                  "elapsed_s": elapsed, "limit_s": self.timeout_s, "mode": self.mode}
        if self.result is not None:
            result["result"] = deepcopy(self.result)
        elif self.job_id and self.state in ("failed", "timed_out"):
            log = self.root / (self.job_id + ".log")
            if log.is_file():
                tail = log.read_text(encoding="utf-8", errors="replace")[-1200:]
                result["log_tail"] = re.sub(r"\x1b\[[0-9;]*m", "", tail)
        return result

    def status(self):
        with self.lock:
            return self.status_unlocked()

    def stop(self):
        with self.lock:
            proc = self.proc
        if proc and proc.poll() is None:
            proc.kill()
