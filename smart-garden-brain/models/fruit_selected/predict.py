"""Offline inference for the selected two-class pepper detector."""

import argparse
from pathlib import Path
import hashlib, json, os
import cv2 as cv
import numpy as np
from zoom import tiled, combine

HERE = Path(__file__).resolve().parent
os.environ.setdefault("YOLO_OFFLINE", "true")


def load():
    from ultralytics import YOLO

    info = json.loads((HERE / "settings.json").read_text())
    weights = HERE / "best.pt"
    if hashlib.sha256(weights.read_bytes()).hexdigest() != info["sha256"]:
        raise RuntimeError("Trọng số khác bản đã kiểm tra.")
    model = YOLO(weights)
    assert list(model.names.values()) == ["chili_unripe", "chili_ripe"]
    return model, info


def predict_boxes(model, info, frame, device=None, wide=False):
    result = model.predict(
        frame,
        imgsz=info["size"],
        conf=info["threshold"],
        rect=True,
        verbose=False,
        device=device,
    )[0]
    full = [
        [int(k), float(c), *b]
        for k, c, b in zip(
            result.boxes.cls.tolist(),
            result.boxes.conf.tolist(),
            result.boxes.xyxyn.tolist(),
        )
    ]
    side = 480 if wide else 704
    if frame.shape[1] < 1200 or frame.shape[0] < side:
        return full
    tiles = tiled(model, frame, size=608, side=side, device=device)
    return combine(
        full, tiles, threshold=info["threshold"], green=0.25 if wide else 0.45, red=1.01
    )


def detect(model, info, frame, device=None, wide=False):
    h, w = frame.shape[:2]
    boxes = []
    for k, s, x, y, r, b in predict_boxes(model, info, frame, device, wide):
        boxes.append(
            dict(
                label=model.names[k],
                confidence=round(s, 5),
                xyxy=[round(x * w), round(y * h), round(r * w), round(b * h)],
            )
        )
    return {
        "green": sum(b["label"] == "chili_unripe" for b in boxes),
        "ripe": sum(b["label"] == "chili_ripe" for b in boxes),
        "boxes": boxes,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("image", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--device", default=None)
    parser.add_argument(
        "--wide", action="store_true", help="Quét ô nhỏ cho ảnh toàn cây từ xa"
    )
    args = parser.parse_args()
    frame = cv.imdecode(np.fromfile(args.image, dtype=np.uint8), cv.IMREAD_COLOR)
    if frame is None:
        parser.error("Không đọc được ảnh")
    model, info = load()
    data = detect(model, info, frame, args.device, args.wide)
    print(json.dumps(data))
    if args.output:
        if args.output.exists():
            parser.error("Chọn tên tệp mới để tránh ghi đè")
        if args.output.suffix.lower() not in [".jpg", ".png"]:
            parser.error("Chỉ xuất JPG hoặc PNG")
        for b in data["boxes"]:
            x, y, r, s = b["xyxy"]
            green = b["label"] == "chili_unripe"
            color = (225, 220, 0) if green else (20, 55, 255)
            cv.rectangle(frame, (x, y), (r, s), color, 2)
            cv.putText(
                frame,
                ("green" if green else "ripe") + " %.2f" % b["confidence"],
                (x, max(14, y - 5)),
                0,
                0.5,
                color,
                2,
                cv.LINE_AA,
            )
        ok, buf = cv.imencode(args.output.suffix, frame)
        if not ok:
            raise RuntimeError("Không thể xuất ảnh")
        with args.output.open("xb") as f:
            f.write(buf)


if __name__ == "__main__":
    main()
