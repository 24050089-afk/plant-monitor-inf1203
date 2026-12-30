"""Offline, per-instance comparison. Run from smart-garden-brain."""

from disease_v6 import *
import sys, torch

sys.path.insert(0, str(Path.cwd()))
from plant_monitor.vision import disease_input, extract_masks
from ultralytics import YOLO

config = json.loads(Path("config.json").read_text())
weights = {"old": config["yolo_weights"], "new": "runs/disease_v6/leaf/weights/best.pt"}


def groups(stage):
    for r in rows:
        if r["split"] == stage:
            yield (
                "old" if r["source"] == "diseased" else "proxy"
            ), v3 / stage / "images" / r["prepared_image"]
    for f in sorted((root / stage / "images").glob("0_cc*.jpg")):
        yield "cc", f
    if stage == "test":
        for f in sorted((camera / "holdout/images").glob("*.jpg")):
            yield "center", f
        for f in sorted(
            Path("../smart-garden-tester/data/images").glob("20261211*.jpg")
        ):
            yield "camera_proxy", f


def simulated(im):
    h, w = im.shape[:2]
    im = c.resize(im, (640, round(640 * h / w)), interpolation=c.INTER_AREA)
    im = c.GaussianBlur(im, (5, 5), 1.0)
    return c.imdecode(c.imencode(".jpg", im, [1, 48])[1], 1)


def evaluate(model, stage, size=640):
    results = []
    for group, f in groups(stage):
        im = image(f)
        target = [] if "proxy" in group else list(gt(f))
        for stress in (
            [False, True]
            if group in ("cc", "center", "old", "camera_proxy")
            else [False]
        ):
            frame, quality = disease_input(simulated(im) if stress else im)
            h, w = frame.shape[:2]
            res = model.predict(frame, imgsz=size, device=0, conf=0.09, verbose=False)[
                0
            ]
            pred = sorted(
                [
                    (prob, poly.reshape(-1, 2) / [w, h])
                    for label, prob, poly in extract_masks(res)
                    if label == "diseased"
                ],
                key=lambda a: -a[0],
            )

            def raster(p):
                return c.fillPoly(
                    np.zeros((384, 384), np.uint8), [np.rint(p * 384).astype("i")], 1
                )

            truth = [raster(p) for p in target]
            overlap = []
            for prob, p in pred:
                mask = raster(p)
                overlap.append(
                    [
                        round(
                            c.countNonZero(mask & t) / max(1, c.countNonZero(mask | t)),
                            5,
                        )
                        for t in truth
                    ]
                )
            results.append(
                dict(
                    group=group + ("_blur" if stress else ""),
                    file=f.name,
                    quality=quality,
                    n=len(target),
                    scores=[float(a) for a, p in pred],
                    iou=overlap,
                )
            )
    return results


def stats(data, group, threshold, iou=0.5):
    n = tp = fp = hits = low = total = 0
    for r in data:
        if r["group"] != group:
            continue
        total += 1
        n += r["n"]
        if r["quality"] == "low":
            low += 1
            continue
        free = set(range(r["n"]))
        hits += any(x >= threshold for x in r["scores"])
        for prob, arr in zip(r["scores"], r["iou"]):
            if prob < threshold:
                break
            best = max(free, key=lambda i: arr[i], default=None)
            if best is not None and arr[best] >= iou:
                tp += 1
                free.remove(best)
            else:
                fp += 1
    return dict(
        images=total,
        low=low,
        positive=hits,
        masks=n,
        matched=tp,
        extra=fp,
        precision=round(tp / max(1, tp + fp), 4),
        recall=round(tp / max(1, n), 4),
        f2=round(5 * tp / max(1, 4 * n + tp + fp), 4),
    )


def summarize(data, t):
    return {g: stats(data, g, t) for g in sorted({r["group"] for r in data})}


def choose(data):
    trials = []
    for t in range(15, 86, 5):
        s = summarize(data, t / 100)
        p = s["proxy"]
        rate = p["positive"] / p["images"]
        score = sum(
            s[g]["f2"] * w
            for g, w in [("cc", 0.4), ("old", 0.4), ("cc_blur", 0.1), ("old_blur", 0.1)]
        )
        trials.append((rate <= 0.05, round(score, 6), -rate, t / 100))
    return max(trials)


if __name__ == "__main__":
    torch.set_num_threads(2)
    c.setNumThreads(1)
    name, stage = sys.argv[1:3]
    size = int(sys.argv[3]) if len(sys.argv) > 3 else 640
    out = root / f"{name}_{stage}_{size}.json"
    data = evaluate(YOLO(weights[name]), stage, size)
    out.write_text(json.dumps(data))
    if stage == "valid":
        print(choose(data))
    print(summarize(data, 0.65))
