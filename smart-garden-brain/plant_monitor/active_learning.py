"""Local review queue for camera frames selected for human labeling."""

import hashlib
import json
import math
import os
import re
import threading
import time
from collections import Counter
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import cv2
import numpy as np
from plant_monitor.brain import CLASSES

ITEM_ID = re.compile(r"^[0-9]{8}T[0-9]{6}Z-[0-9a-f]{8}$")
STATUSES = ("pending", "approved", "rejected")


class LearningStore:
    def __init__(self, root, model_id="none", auto_interval_s=30, max_pending=200):
        self.root = Path(root).resolve()
        self.model_id = model_id
        self.auto_interval_s = auto_interval_s
        self.max_pending = max_pending
        self.lock = threading.RLock()
        self.last_auto_at = 0.0
        self.session_id = self.new_session_id()
        self.source = None
        self._records = None
        self._items = None

    @staticmethod
    def new_session_id():
        return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ") + "-" + uuid4().hex[:6]

    def use_source(self, source):
        with self.lock:
            if source != self.source:
                self.source = source
                self.session_id = self.new_session_id()

    def _path(self, item_id, folder, suffix):
        if not ITEM_ID.fullmatch(item_id):
            raise ValueError("Mã ảnh không hợp lệ")
        return self.root / folder / (item_id + suffix)

    def image_path(self, item_id):
        return self._path(item_id, "images", ".jpg")

    def record_path(self, item_id):
        return self._path(item_id, "records", ".json")

    def read(self, item_id):
        path = self.record_path(item_id)
        if not path.is_file():
            raise FileNotFoundError(item_id)
        return json.loads(path.read_text(encoding="utf-8"))

    def records(self):
        with self.lock:
            return deepcopy(self._sorted_records())

    def _sorted_records(self):
        if self._records is None:
            folder = self.root / "records"
            self._records = ({path.stem: json.loads(path.read_text(encoding="utf-8"))
                              for path in folder.glob("*.json")} if folder.exists() else {})
        return [self._records[key] for key in sorted(self._records, reverse=True)]

    def _index(self):
        # Only rebuilt after a successful write. The camera checks capacity on every eligible frame.
        if self._items is None:
            keys = ("id", "captured_at", "source", "session_id", "reason", "status", "context")
            self._items = [{k: row[k] for k in keys} for row in self._sorted_records()]
            self._counts = Counter(row["status"] for row in self._items)
        return self._items

    def items(self):
        with self.lock:
            return [row.copy() for row in self._index()]

    def summary(self):
        with self.lock:
            items = self.items()
            counts = {s: self._counts[s] for s in STATUSES}
            session_id = self.session_id
        try:
            with os.scandir(self.root / "images") as files:
                images = {f.name for f in files if f.is_file()}
        except FileNotFoundError:
            images = set()
        for row in items:
            if row["id"] + ".jpg" not in images:
                row["missing_image"] = True
        return {"counts": counts, "items": items, "classes": CLASSES,
                "session_id": session_id, "limit": self.max_pending}

    @staticmethod
    def fingerprint(frame):
        small = cv2.resize(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), (9, 8))
        bits = small[:, 1:] > small[:, :-1]
        return sum(int(bit) << i for i, bit in enumerate(bits.flat))

    def capture(self, frame, drafts, source, reason="manual", automatic=False):
        if frame is None:
            raise ValueError("Camera chưa có khung hình")
        with self.lock:
            self.use_source(source)
            if automatic:
                now = time.monotonic()
                if now - self.last_auto_at < self.auto_interval_s:
                    return None
                items = self._index()
                if self._counts["pending"] >= self.max_pending:
                    return None
            fingerprint = self.fingerprint(frame)
            if automatic and any(row["source"] == str(source) and
                                 (fingerprint ^ int(self._records[row["id"]]["fingerprint"], 16)).bit_count() <= 5
                                 for row in items[:30]):
                self.last_auto_at = now
                return None
            height, width = frame.shape[:2]
            masks = self.validate_masks(drafts, width, height)
            self.root.joinpath("records").mkdir(parents=True, exist_ok=True)
            self.root.joinpath("images").mkdir(parents=True, exist_ok=True)
            item_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid4().hex[:8]
            ok, encoded = cv2.imencode(".jpg", frame)
            if not ok:
                raise ValueError("Không mã hóa được ảnh gốc")
            image = self.image_path(item_id)
            image.with_suffix(".jpg.tmp").write_bytes(encoded.tobytes())
            image.with_suffix(".jpg.tmp").replace(image)
            record = {"id": item_id, "captured_at": datetime.now(timezone.utc).isoformat(timespec="microseconds"),
                      "source": str(source), "session_id": self.session_id, "context": "",
                      "reason": reason, "status": "pending", "model_id": self.model_id,
                      "width": width, "height": height, "fingerprint": f"{fingerprint:016x}",
                      "masks": masks}
            self.write(record)
            if automatic:
                self.last_auto_at = time.monotonic()
            return record

    def write(self, record):
        with self.lock:
            path = self.record_path(record["id"])
            temporary = path.with_suffix(".json.tmp")
            temporary.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            temporary.replace(path)
            if self._records is not None:
                self._records[record["id"]] = deepcopy(record)
                self._items = None

    @staticmethod
    def validate_masks(masks, width, height):
        if not isinstance(masks, list) or len(masks) > 200:
            raise ValueError("Danh sách mask không hợp lệ")
        cleaned = []
        for mask in masks:
            if not isinstance(mask, dict) or mask.get("label") not in CLASSES:
                raise ValueError("Lớp mask không hợp lệ")
            points = mask.get("points")
            if not isinstance(points, list) or not 3 <= len(points) <= 500:
                raise ValueError("Polygon phải có từ 3 đến 500 điểm")
            if any(not isinstance(p, list) or len(p) != 2 or
                   any(type(v) not in (int, float) for v in p) or
                   not 0 <= p[0] <= width or not 0 <= p[1] <= height for p in points):
                raise ValueError("Điểm polygon ngoài ảnh")
            normalized = [[round(min(float(x), width - 1), 2), round(min(float(y), height - 1), 2)]
                          for x, y in points]
            if cv2.contourArea(np.array(normalized, dtype="float32")) < 4:
                raise ValueError("Polygon quá nhỏ")
            score = mask.get("confidence")
            if score is not None:
                try:
                    score = float(score)
                except (TypeError, ValueError) as exc:
                    raise ValueError("Điểm AI không hợp lệ") from exc
                if not math.isfinite(score) or not 0 <= score <= 1:
                    raise ValueError("Điểm AI không hợp lệ")
            cleaned.append({"label": mask["label"], "points": normalized,
                            "confidence": round(float(score), 3) if score is not None else None})
        return cleaned

    def review(self, item_id, status, masks, context=""):
        if status not in STATUSES:
            raise ValueError("Trạng thái duyệt không hợp lệ")
        if not isinstance(context, str) or len(context) > 80:
            raise ValueError("Tên vị trí quá dài")
        with self.lock:
            record = self.read(item_id)
            if status == "approved" and not self.image_path(item_id).is_file():
                raise FileNotFoundError(item_id)
            if status != "rejected":
                record["masks"] = self.validate_masks(masks, record["width"], record["height"])
            record["status"] = status
            record["context"] = context.strip()
            record["reviewed_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
            self.write(record)
            return record


def model_fingerprint(weights):
    return hashlib.sha256(Path(weights).read_bytes()).hexdigest()[:12] if weights else "none"
