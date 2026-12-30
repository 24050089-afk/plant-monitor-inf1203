"""Compare center-leaf recall and previous test accuracy after camera fine-tuning."""

import argparse
import json
from pathlib import Path

import cv2
import numpy as np
from ultralytics import YOLO


def polygon_mask(points, shape=(480, 640)):
    mask = np.zeros(shape, dtype=np.uint8)
    cv2.fillPoly(mask, [np.rint(points).astype(np.int32)], 1)
    return mask


def center_leaf_scores(model, camera_dataset):
    audit = json.loads((camera_dataset / "audit.json").read_text(encoding="utf-8"))
    scores = []
    for row in audit["annotations"]:
        if row["split"] != "holdout":
            continue
        image = camera_dataset / "holdout" / "images" / (row["id"] + ".jpg")
        target = polygon_mask(row["polygon"])
        result = model.predict(str(image), imgsz=960, conf=0.01, device=0, verbose=False)[0]
        best = {"confidence": 0.0, "mask_iou": 0.0}
        if result.masks is not None:
            for class_id, confidence, points in zip(result.boxes.cls, result.boxes.conf, result.masks.xy):
                if int(class_id) != 0 or len(points) < 3:
                    continue
                predicted = polygon_mask(points)
                intersection = np.count_nonzero(target & predicted)
                union = np.count_nonzero(target | predicted)
                iou = intersection / union if union else 0.0
                if iou > best["mask_iou"]:
                    best = {"confidence": round(float(confidence), 3), "mask_iou": round(float(iou), 3)}
        scores.append({"id": row["id"], **best,
                       "detected": bool(best["confidence"] >= 0.5 and best["mask_iou"] >= 0.3)})
    return scores


def negative_alerts(model, image_root):
    images = sorted(image_root.glob("20261211*.jpg"))
    alerts = []
    for image in images:
        result = model.predict(str(image), imgsz=960, conf=0.5, device=0, verbose=False)[0]
        if any(int(class_id) == 0 for class_id in result.boxes.cls):
            alerts.append(image.name)
    return {"images_without_disease_labels": len(images), "alerts": alerts}


def evaluate(weights, camera_dataset, image_root, original_dataset, include_map):
    model = YOLO(str(weights))
    report = {"weights": str(weights.resolve()),
              "center_leaf_holdout": center_leaf_scores(model, camera_dataset),
              "earlier_camera": negative_alerts(model, image_root)}
    if include_map:
        metrics = model.val(data=str(original_dataset / "data.yaml"), split="test", imgsz=512,
                            batch=4, workers=2, device=0, plots=False,
                            project=str(weights.parent.parent), name="original_test", exist_ok=True)
        report["original_test_mask_map50_95"] = round(float(metrics.seg.map), 4)
        report["original_test_by_class"] = {model.names[i]: round(float(value), 4)
                                            for i, value in enumerate(metrics.seg.maps)}
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--weights", type=Path, required=True)
    parser.add_argument("--camera-dataset", type=Path, default=Path("datasets/camera_adaptation_v1"))
    parser.add_argument("--image-root", type=Path, default=Path("../smart-garden-tester/data/images"))
    parser.add_argument("--original-dataset", type=Path, default=Path("datasets/ot_seg_v3_diseased"))
    parser.add_argument("--include-map", action="store_true")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    report = evaluate(args.weights.resolve(), args.camera_dataset.resolve(), args.image_root.resolve(),
                      args.original_dataset.resolve(), args.include_map)
    if args.output:
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
