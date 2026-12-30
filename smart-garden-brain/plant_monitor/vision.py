"""YOLO segmentation and camera-mask rendering for Plant Monitor."""

import cv2
import numpy as np

from plant_monitor.brain import CLASSES, FRUIT_CLASSES, VISUAL_CLASSES

FRUIT_CONFIDENCE = 0.30

COLORS = {
    "diseased": (115, 119, 233), "healthy": (155, 201, 105),
    "chili_unripe": (200, 183, 32), "chili_turning": (69, 219, 209),
    "chili_ripe": (67, 67, 213), "chili_flower": (230, 159, 77),
}


def disease_input(frame):
    """Estimate detail at webcam scale. Only enhance the disease model input."""
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    if gray.shape[1] > 640:
        gray = cv2.resize(gray, (640, max(1, round(gray.shape[0]*640/gray.shape[1]))),
                          interpolation=cv2.INTER_AREA)
    smooth = cv2.GaussianBlur(gray, (3, 3), .7)
    # Heuristic thresholds from 640px chili images and synthetic Gaussian blur.
    detail = cv2.Laplacian(smooth, cv2.CV_32F).var()
    if detail < 16:
        return frame, "low"
    if detail < 45:
        return cv2.addWeighted(frame, 2, cv2.GaussianBlur(frame, (0, 0), 1.5), -1, 0), "soft"
    return frame, "normal"


class Vision:
    def __init__(self, weights, support_weights=None, fruit_weights=None):
        try:
            from ultralytics import YOLO
        except ModuleNotFoundError as exc:
            if exc.name != "ultralytics":
                raise
            raise RuntimeError("Thiếu ultralytics. Hãy chạy .\\start-monitor.cmd thay cho Python trong .venv cũ.") from exc
        self.model = YOLO(weights)
        if self.model.task != "segment":
            raise ValueError("Weights phải là YOLO instance segmentation")
        self.classes = list(self.model.names.values() if isinstance(self.model.names, dict) else self.model.names)
        if not self.classes or not set(self.classes).issubset(VISUAL_CLASSES):
            raise ValueError("Weights chứa lớp ngoài 6 nhãn đang dùng")
        self.support_model = YOLO(support_weights) if support_weights else None
        if self.support_model:
            support_classes = list(self.support_model.names.values() if isinstance(self.support_model.names, dict)
                                   else self.support_model.names)
            if self.support_model.task != "segment" or tuple(support_classes) != CLASSES[1:]:
                raise ValueError("support_weights phải là mô hình segmentation 5 lớp cũ")
        self.fruit_model = YOLO(fruit_weights) if fruit_weights else None
        if self.fruit_model is not None:
            if self.fruit_model.task != "detect" or list(self.fruit_model.names.values()) != ["chili_unripe", "chili_ripe"]:
                raise ValueError("fruit_weights cần mô hình phát hiện ớt xanh và ớt chín")
        self.reset()

    def reset(self):
        self.leaf_tracks = []
        self.previous_gray = None
        self.last_drafts = []
        self.last_display = []
        self.fruit_tracks = []
        self.fruit_view = None
        self.disease_tracks = []
        self.disease_view = None

    def process(self, frame, decision_confidence, leaf_display_confidence=0.5, imgsz=512,
                disease_confidence=None, disease_imgsz=None, healthy_confidence=None, healthy_enabled=True,
                disease_frame=None, smooth_disease=False):
        disease_confidence = decision_confidence if disease_confidence is None else disease_confidence
        healthy_confidence = decision_confidence if healthy_confidence is None else healthy_confidence
        disease_floor = max(0.01, disease_confidence - 0.15) if smooth_disease else disease_confidence
        if getattr(self, "support_model", None):
            support = self.support_model.predict(frame, verbose=False,
                                                 classes=None if healthy_enabled else [1, 2, 3, 4],
                                                 conf=min(decision_confidence, leaf_display_confidence) if healthy_enabled else decision_confidence,
                                                 imgsz=imgsz)[0]
            disease = self.model.predict(frame if disease_frame is None else disease_frame,
                                         verbose=False, conf=disease_floor,
                                         imgsz=disease_imgsz or imgsz)[0]
            detections = extract_masks(support) + [item for item in extract_masks(disease)
                                                   if item[0] == "diseased"]
        else:
            result = self.model.predict(frame, verbose=False,
                                        conf=min(decision_confidence, leaf_display_confidence,
                                                 disease_floor), imgsz=imgsz)[0]
            detections = extract_masks(result)
        if smooth_disease:
            leaves = [item for item in detections if item[0] == "diseased"]
            detections = [item for item in detections if item[0] != "diseased"]
            detections.extend(self.stable_disease(frame, leaves, disease_confidence))
        if not healthy_enabled:
            detections = [item for item in detections if item[0] != "healthy"]
            self.leaf_tracks = []
            self.previous_gray = None
        else:
            disease_boxes = [box_bounds(p) for label, score, p in detections
                             if label == "diseased" and score >= disease_confidence]
            if disease_boxes:
                def overlaps(bounds):
                    return any(box_iou(bounds, other) >= 0.25 for other in disease_boxes)

                detections = [item for item in detections
                              if item[0] != "healthy" or not overlaps(box_bounds(item[2]))]
                self.leaf_tracks = [t for t in self.leaf_tracks if not overlaps(t["bounds"])]
        self.last_drafts = [{"label": label, "confidence": confidence,
                             "points": points[:, 0, :].tolist()} for label, confidence, points in detections]
        visible = [d for d in detections if d[0] != "healthy" and
                   d[1] >= (disease_confidence if d[0] == "diseased" else decision_confidence)]
        if healthy_enabled:
            leaves = [d for d in detections if d[0] == "healthy" and d[1] >= leaf_display_confidence]
            visible.extend(self.stable_leaves(frame, leaves, decision_confidence))
        if getattr(self, "fruit_model", None) is not None:
            result = self.fruit_model.predict(frame, imgsz=800, conf=FRUIT_CONFIDENCE, verbose=False)[0]
            fruits = [item for item in visible if item[0] in FRUIT_CLASSES]
            visible = [item for item in visible if item[0] not in FRUIT_CLASSES]
            # Keep real segmentation masks when both models see the same fruit.
            for x1, y1, x2, y2, score, cls in result.boxes.data.tolist():
                bounds = (x1, y1, x2, y2)
                if any(box_iou(bounds, box_bounds(item[2])) >= 0.30 for item in fruits):
                    continue
                corners = np.rint([[x1, y1], [x2, y2]]).astype(np.int32).reshape(2, 1, 2)
                fruits.append((result.names[int(cls)], score, corners))
            visible.extend(self.stable_fruits(frame, fruits))
        self.last_display = visible
        shown = [{"label": label, "confidence": confidence} for label, confidence, _ in visible]
        decisions = [d for d in shown if d["label"] != "healthy" or d["confidence"] >= healthy_confidence]
        return draw_masks(frame, visible), decisions, shown

    def stable_disease(self, frame, leaves, threshold):
        """Average up to five scores for each current leaf. Never reuse an absent mask."""
        view = cv2.resize(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), (24, 18), interpolation=cv2.INTER_AREA)
        if self.disease_view is not None and cv2.absdiff(view, self.disease_view).mean() > 12:
            self.disease_tracks.clear()
        self.disease_view = view
        previous = self.disease_tracks
        tracks = []
        accepted = []
        for label, confidence, points in sorted(leaves, key=lambda item: item[1], reverse=True):
            bounds = box_bounds(points)
            overlap, index = max(((box_iou(bounds, old), i) for i, (old, _, _) in enumerate(previous)),
                                 default=(0, -1))
            scores, active = [], False
            if overlap >= 0.5:
                _, scores, active = previous.pop(index)
            scores = scores[-4:] + [confidence]
            mean = sum(scores) / len(scores)
            # Require a stronger signal to enter than to maintain a warning.
            entry = min(1.0, threshold + 0.05)
            active = mean >= (threshold if active else entry) and (len(scores) >= 2 or confidence >= 0.8)
            tracks.append((bounds, scores, active))
            if active:
                accepted.append((label, mean, points))
        self.disease_tracks = tracks
        return accepted

    def stable_fruits(self, frame, fruits):
        view = cv2.resize(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), (24, 18), interpolation=cv2.INTER_AREA)
        if self.fruit_view is not None and cv2.absdiff(view, self.fruit_view).mean() > 12:
            self.fruit_tracks.clear()
        self.fruit_view = view
        previous = self.fruit_tracks
        tracks = []
        for item in sorted(fruits, key=lambda detection: detection[1], reverse=True):
            bounds = box_bounds(item[2])
            matches = [(box_iou(bounds, box_bounds(old[2])), i)
                       for i, (old, _, _) in enumerate(previous) if old[0] == item[0]]
            overlap, index = max(matches, default=(0, -1))
            if overlap >= 0.3:
                previous.pop(index)
            tracks.append((item, overlap >= 0.3, False))
        # Bridge one missed inference, but never carry an unconfirmed box.
        for old, confirmed, missed in previous:
            if confirmed and not missed and all(box_iou(box_bounds(old[2]), box_bounds(f[2])) < 0.3 for f in fruits):
                tracks.append((old, True, True))
        self.fruit_tracks = tracks
        return [item for item, confirmed, _ in tracks if confirmed]

    def stable_leaves(self, frame, leaves, decision_confidence):
        gray = cv2.resize(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), (64, 48))
        if self.previous_gray is not None and np.mean(cv2.absdiff(gray, self.previous_gray)) > 28:
            self.leaf_tracks = []
        self.previous_gray = gray
        previous = self.leaf_tracks
        unmatched = set(range(len(previous)))
        tracks = []
        for label, confidence, points in sorted(leaves, key=lambda item: item[1], reverse=True):
            bounds = box_bounds(points)
            match = max(unmatched, key=lambda i: box_iou(bounds, previous[i]["bounds"])) if unmatched else None
            if match is not None and box_iou(bounds, previous[match]["bounds"]) >= 0.25:
                hits = min(2, previous[match]["hits"] + 1)
                unmatched.remove(match)
            else:
                hits = 1
            tracks.append({"points": points, "bounds": bounds, "confidence": confidence,
                           "hits": hits, "misses": 0})
        for i in unmatched:
            track = previous[i].copy()
            track["misses"] += 1
            if track["misses"] <= 2:
                tracks.append(track)
        self.leaf_tracks = tracks
        return [("healthy", track["confidence"], track["points"]) for track in tracks
                if track["hits"] >= 2 or track["misses"] == 0 and track["confidence"] >= decision_confidence]


def box_bounds(points):
    x, y = points[:, 0, 0], points[:, 0, 1]
    return int(x.min()), int(y.min()), int(x.max()), int(y.max())


def box_iou(a, b):
    intersection = max(0, min(a[2], b[2]) - max(a[0], b[0])) * max(0, min(a[3], b[3]) - max(a[1], b[1]))
    area_a = max(0, a[2] - a[0]) * max(0, a[3] - a[1])
    area_b = max(0, b[2] - b[0]) * max(0, b[3] - b[1])
    return intersection / (area_a + area_b - intersection) if area_a + area_b > intersection else 0.0


def extract_masks(result):
    if result.masks is None:
        return []
    found = []
    # One device-to-host copy replaces two synchronizations for every object.
    boxes = result.boxes.data[:, -2:].cpu().numpy()
    for (confidence, class_id), polygon in zip(boxes, result.masks.xy):
        label = result.names[int(class_id)]
        if label not in VISUAL_CLASSES or len(polygon) < 3:
            continue
        points = np.rint(polygon).astype(np.int32).reshape((-1, 1, 2))
        found.append((label, float(confidence), points))
    return found


def draw_masks(frame, found):
    """Blend selected segmentation polygons onto the camera image."""
    if not found:
        return frame
    overlay = frame.copy()
    for label, confidence, points in found:
        if len(points) >= 3:
            cv2.fillPoly(overlay, [points], COLORS[label])
    blended = cv2.addWeighted(overlay, 0.34, frame, 0.66, 0)
    for label, confidence, points in found:
        color = COLORS[label]
        if len(points) == 2:
            cv2.rectangle(blended, tuple(points[0, 0]), tuple(points[1, 0]), color, 2, cv2.LINE_AA)
        else:
            cv2.polylines(blended, [points], True, color, 2, cv2.LINE_AA)
        x = max(0, int(points[:, 0, 0].min()))
        y = max(24, int(points[:, 0, 1].min()))
        caption = f"{label} {confidence:.2f}"
        cv2.putText(blended, caption, (x, y - 5), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (14, 20, 16), 3, cv2.LINE_AA)
        cv2.putText(blended, caption, (x, y - 5), cv2.FONT_HERSHEY_SIMPLEX, 0.55, color, 1, cv2.LINE_AA)
    return blended
