from pathlib import Path
import csv, json
from collections import defaultdict, Counter
import cv2 as cv, numpy as np
from ultralytics import YOLO

out = Path("datasets/fruit_v5")
src = Path("datasets/cc_20261224")
old = Path("datasets/fruit_v4")


def audit():
    leaf_rows = defaultdict(list)
    for r in csv.DictReader((old / "disease_review.csv").open()):
        leaf_rows[r["source"]].append(r)
    idx = list(csv.DictReader((src / "audit.csv").open(encoding="utf-8-sig")))
    model = YOLO(json.load(open("config.json", encoding="utf-8-sig"))["yolo_weights"])
    cls = next(i for i, v in model.names.items() if v == "diseased")
    counts = Counter()
    with (out / "leaf_audit.csv").open("w", newline="") as h:
        w = csv.writer(h)
        w.writerow(["image", "id", "box_iou", "confidence", "geometry", "review"])
        for start in range(0, len(idx), 12):
            batch = idx[start : start + 12]
            ims = [
                cv.imread(
                    str(src / "raw/images" / (r["id"] + ".jpg")),
                    cv.IMREAD_REDUCED_COLOR_2,
                )
                for r in batch
            ]
            preds = model.predict(
                ims, device=0, imgsz=512, classes=[cls], conf=0.3, verbose=False
            )
            for row, p in zip(batch, preds):
                boxes = p.boxes.data.cpu().numpy()
                for b in leaf_rows[row["source"]]:
                    x, y, u, v = [float(b[k]) / 2 for k in ("x", "y", "w", "h")]
                    iou = score = 0
                    for X, Y, R, B, conf, _ in boxes:
                        inter = max(0, min(R, x + u) - max(x, X)) * max(
                            0, min(B, y + v) - max(y, Y)
                        )
                        j = inter / (u * v + (R - X) * (B - Y) - inter)
                        if j > iou:
                            iou, score = j, conf
                    flag = (
                        "boundary_or_small"
                        if b["status"] != "unverified"
                        else (
                            "consistent_only"
                            if iou >= 0.5 and score >= 0.65
                            else "uncertain"
                        )
                    )
                    counts[flag] += 1
                    w.writerow(
                        [
                            row["id"],
                            b["id"],
                            round(float(iou), 4),
                            round(float(score), 4),
                            b["status"],
                            flag,
                        ]
                    )
            if start % 480 == 0:
                print(start, counts, flush=True)
    assert sum(counts.values()) == 15770
    print(counts)


if __name__ == "__main__":
    audit()
