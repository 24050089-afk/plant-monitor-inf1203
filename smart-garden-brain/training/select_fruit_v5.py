"""Select one detector by validation only. Freeze weights and settings before holdout inference."""

from review_fruit_v5 import cv, np, csv, Path, json, out, old, YOLO
from itertools import groupby
import hashlib, shutil, sys

release = Path("models/fruit_selected")
weights = {f"v4{i}": Path(f"runs/fruit_v4/v4{i}/weights/best.pt") for i in range(5)}
weights["v5"] = Path("runs/fruit_v5/reviewed/weights/best.pt")
settings = [448, 640, 800, 960]


def files(split):
    base = old if split == "test" else out
    return sorted((base / split / "images").glob("*.*"))


def truth(f):
    boxes = []
    for line in (
        (f.parent.parent / "labels" / f.with_suffix(".txt").name)
        .read_text()
        .splitlines()
    ):
        k, x, y, w, h = map(float, line.split())
        assert (
            k in (0, 1)
            and w > 0
            and h > 0
            and min(x - w / 2, y - h / 2, 1 - x - w / 2, 1 - y - h / 2) >= -1e-6
        )
        boxes.append([int(k), x - w / 2, y - h / 2, x + w / 2, y + h / 2])
    return boxes


def predict(model, paths, size):
    output = {}
    for _, group in groupby(paths, key=lambda p: p.parent):
        part = list(group)
        for i in range(0, len(part), 5):
            batch = part[i : i + 5]
            ims = [cv.imread(str(f)) for f in batch]
            for f, p in zip(
                batch,
                model.predict(
                    ims, device=0, imgsz=size, conf=0.09, rect=True, verbose=False
                ),
            ):
                output[f.name] = sorted(
                    [
                        [int(k), float(s), *coords]
                        for k, s, coords in zip(
                            p.boxes.cls.tolist(),
                            p.boxes.conf.tolist(),
                            p.boxes.xyxyn.tolist(),
                        )
                    ],
                    key=lambda a: -a[1],
                )
    assert len(output) == len(paths)
    return output


def score(paths, output, threshold):
    gt = [0, 0]
    det = [0, 0]
    tp = [0, 0]
    errors = []
    for f in paths:
        labels = truth(f)
        used = set()
        n = 0
        for k, *_ in labels:
            gt[k] += 1
        for k, s, *box in output[f.name]:
            if s < threshold:
                continue
            det[k] += 1
            n += 1
            overlap, j = max(
                [
                    (iou(box, b[1:]), i)
                    for i, b in enumerate(labels)
                    if b[0] == k and i not in used
                ],
                default=(0, -1),
            )
            if overlap >= 0.5:
                used.add(j)
                tp[k] += 1
        errors.append(abs(n - len(labels)))
    f1 = [2 * t / max(1, g + d) for t, g, d in zip(tp, gt, det)]
    return dict(
        images=len(paths),
        green_gt=gt[0],
        red_gt=gt[1],
        green_pred=det[0],
        red_pred=det[1],
        green_tp=tp[0],
        red_tp=tp[1],
        green_f1=f1[0],
        red_f1=f1[1],
        macro_f1=sum(f1) / 2,
        mae=sum(errors) / len(paths),
        exact=errors.count(0),
    )


def iou(a, b):
    x, y, r, s = a
    X, Y, R, S = b
    inter = max(0, min(r, R) - max(x, X)) * max(0, min(s, S) - max(y, Y))
    return inter / max(1e-12, (r - x) * (s - y) + (R - X) * (S - Y) - inter)


def write(name, rows):
    with (out / name).open("w", newline="") as h:
        w = csv.DictWriter(h, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def choose():
    valid = files("val") + files("green_val")
    rows = []
    for tag, path in weights.items():
        net = YOLO(path)
        assert list(net.names.values()) == ["chili_unripe", "chili_ripe"]
        for size in settings:
            preds = predict(net, valid, size)
            for t in range(10, 66, 5):
                rows.append(
                    dict(
                        model=tag,
                        size=size,
                        threshold=t / 100,
                        **score(valid, preds, t / 100),
                    )
                )
        print(tag, max(r["macro_f1"] for r in rows if r["model"] == tag), flush=True)
    rows.sort(key=lambda r: (-r["macro_f1"], r["mae"], r["size"]))
    write("selection.csv", rows)
    best = rows[0]
    print("Winner", best, flush=True)
    release.mkdir(exist_ok=False)
    target = release / "best.pt"
    shutil.copyfile(weights[best["model"]], target)
    best["sha256"] = hashlib.sha256(target.read_bytes()).hexdigest()
    (release / "settings.json").write_text(json.dumps(best, indent=2))
    return best


def verify():
    chosen = json.loads((release / "settings.json").read_text())
    assert (
        hashlib.sha256((release / "best.pt").read_bytes()).hexdigest()
        == chosen["sha256"]
    )
    model = YOLO(release / "best.pt")
    rows = []
    for group in ["challenge", "test", "val", "green_val"]:
        paths = files(group)
        p = predict(model, paths, chosen["size"])
        (out / f"{group}_outputs.json").write_text(json.dumps(p))
        rows.append(dict(group=group, **score(paths, p, chosen["threshold"])))
        if group == "challenge":
            for kind in ["cam", "cc"]:
                part = [f for f in paths if f.stem.startswith("cam") == (kind == "cam")]
                rows.append(dict(group=kind, **score(part, p, chosen["threshold"])))
    write("scores.csv", rows)
    print(rows[:2])


if __name__ == "__main__":
    cv.setNumThreads(1)
    if "--verify-only" not in sys.argv:
        choose()
    verify()
