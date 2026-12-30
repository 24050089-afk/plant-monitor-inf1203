from pathlib import Path
import csv, zipfile, collections, json
import numpy as np
from ultralytics.utils import YAML

out = Path("datasets/fruit_v4")
docs = Path("../Docx")
with (out / "legacy.csv").open("w", newline="", encoding="utf-8-sig") as f:
    w = csv.writer(f)
    w.writerow(
        [
            "source",
            "split",
            "images",
            "missing_labels",
            "empty",
            "invalid_rows",
            "boxes",
            "polygons",
            "classes",
        ]
    )
    for cfg in sorted(docs.rglob("data.yaml")):
        names = YAML.load(cfg).get("names", [])
        for s in ["train", "valid", "test"]:
            files = list((cfg.parent / s / "images").glob("*.*"))
            if not files:
                continue
            labels = collections.Counter()
            missing = empty = invalid = boxes = polys = 0
            for p in files:
                lab = p.parent.parent / "labels" / p.with_suffix(".txt").name
                if not lab.exists():
                    missing += 1
                    continue
                rows = lab.read_text(encoding="utf-8-sig").strip().splitlines()
                if not rows:
                    empty += 1
                for line in rows:
                    try:
                        a = line.split()
                        k = int(a[0])
                        vals = list(map(float, a[1:]))
                        if (
                            not 0 <= k < len(names)
                            or len(vals) % 2
                            or len(vals) < 4
                            or not all(0 <= x <= 1 for x in vals)
                        ):
                            invalid += 1
                            continue
                        labels[names[k]] += 1
                        if len(vals) == 4:
                            boxes += 1
                        else:
                            polys += 1
                    except (IndexError, ValueError):
                        invalid += 1
            w.writerow(
                [
                    str(cfg.parent),
                    s,
                    len(files),
                    missing,
                    empty,
                    invalid,
                    boxes,
                    polys,
                    dict(labels),
                ]
            )
with (
    zipfile.ZipFile(next(docs.glob("cc-Folder*.coco.zip"))) as z,
    (out / "disease_review.csv").open("w", newline="") as f,
):
    w = csv.writer(f)
    w.writerow(["source", "id", "x", "y", "w", "h", "status"])
    totals = collections.Counter()
    for key in z.namelist():
        if not key.endswith(".json"):
            continue
        d = json.loads(z.read(key))
        files = {r["id"]: r["file_name"] for r in d["images"]}
        for row in d["annotations"]:
            if row["category_id"] != 3:
                continue
            x, y, width, height = row["bbox"]
            flag = (
                "small"
                if min(width, height) < 24
                else (
                    "edge"
                    if min(x, y, 1920 - x - width, 1080 - y - height) <= 1
                    else "unverified"
                )
            )
            totals[flag] += 1
            w.writerow(
                [
                    key.split("/")[0] + "/" + files[row["image_id"]],
                    row["id"],
                    x,
                    y,
                    width,
                    height,
                    flag,
                ]
            )
    print(totals)
