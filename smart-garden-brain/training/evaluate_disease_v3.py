"""Measure image-level disease alerts on the held-out v3 test images."""

import argparse
import csv
import json
from collections import Counter, defaultdict
from pathlib import Path

from ultralytics import YOLO


def evaluate(weights, dataset, confidence=0.65, imgsz=512, device=0):
    dataset = Path(dataset).resolve()
    with (dataset / "manifest.csv").open(encoding="utf-8", newline="") as file:
        rows = [row for row in csv.DictReader(file) if row["split"] == "test"]
    if not rows:
        raise ValueError("Tập test trống")
    paths = [str(dataset / "test" / "images" / row["prepared_image"]) for row in rows]
    model = YOLO(weights)
    if model.task != "segment" or model.names[0] != "diseased":
        raise ValueError("Cần weights segmentation với lớp 0 là diseased")
    counts = defaultdict(Counter)
    examples = {"missed_disease": [], "false_alert": []}
    for start in range(0, len(rows), 16):
        chunk = rows[start:start + 16]
        predictions = model.predict(paths[start:start + 16], stream=True, batch=1,
                                    conf=confidence, imgsz=imgsz, device=device, verbose=False)
        for row, result in zip(chunk, predictions, strict=True):
            detected = bool(result.masks is not None and result.boxes is not None and
                            any(int(label) == 0 for label in result.boxes.cls.tolist()))
            positive = row["source"] == "diseased"
            group = "disease_ezgif" if row["group"] == "ezgif" else (
                "disease_video" if positive else "v2_no_disease_label")
            counts[group]["images"] += 1
            counts[group]["alerts"] += int(detected)
            if positive and not detected:
                examples["missed_disease"].append(row["prepared_image"])
            elif not positive and detected:
                examples["false_alert"].append(row["prepared_image"])
    output_root = dataset.parent.parent if dataset.parent.name == "datasets" else dataset.parent
    metrics = model.val(data=str(dataset / "data.yaml"), split="test", imgsz=imgsz,
                        batch=2, workers=2, device=device, plots=False,
                        project=str(output_root / "runs" / "segment" / "runs_ot_v3_diseased"),
                        name="test_evaluation", exist_ok=True)
    return {"weights": str(Path(weights).resolve()), "confidence": confidence,
            "imgsz": imgsz, "groups": {group: dict(value) for group, value in counts.items()},
            "mask_map50": float(metrics.seg.map50), "mask_map50_95": float(metrics.seg.map),
            "mask_map50_95_by_class": {model.names[index]: float(value)
                                       for index, value in enumerate(metrics.seg.maps)},
            "examples": {key: value[:20] for key, value in examples.items()}}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--weights", required=True)
    parser.add_argument("--dataset", default="datasets/ot_seg_v3_diseased")
    parser.add_argument("--confidence", type=float, default=0.65)
    parser.add_argument("--imgsz", type=int, default=512)
    parser.add_argument("--device", default="0")
    parser.add_argument("--output")
    args = parser.parse_args()
    report = evaluate(args.weights, args.dataset, args.confidence, args.imgsz, args.device)
    if args.output:
        Path(args.output).write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                                     encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
