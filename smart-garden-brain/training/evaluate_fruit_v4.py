"""Evaluate frozen checkpoints on the same images. Choose by validation mAP only."""

from fruit_v4 import ROOT, RUN, cv, np, csv, Path
from ultralytics import YOLO
import json, sys


def count_metrics(model, size):
    files = sorted((ROOT / "test/images").glob("*.jpg"))
    truth = np.array(
        [
            np.bincount(
                np.loadtxt(ROOT / "test/labels" / f.with_suffix(".txt").name, ndmin=2)[
                    :, 0
                ].astype(int),
                minlength=2,
            )
            for f in files
        ]
    )

    def predict(ims):
        return np.array(
            [
                np.bincount(p.boxes.cls.cpu().numpy().astype(int), minlength=2)
                for p in model.predict(
                    ims, device=0, imgsz=size, conf=0.25, batch=8, verbose=False
                )
            ]
        )

    counts = predict([cv.imread(str(f)) for f in files])
    error = abs(counts - truth)

    def degrade(f):
        im = cv.resize(cv.imread(str(f)), (640, 360), interpolation=cv.INTER_AREA)
        im = cv.GaussianBlur(im, (5, 5), 1)
        return cv.imdecode(
            cv.imencode(".jpg", np.uint8(im * 0.75), [cv.IMWRITE_JPEG_QUALITY, 50])[1],
            1,
        )

    low = predict([degrade(f) for f in files])
    rows = json.loads((ROOT / "background.json").read_text())
    neg = [
        cv.imread(f)[y : y + d, x : x + d]
        for i, (f, x, y, d, _) in enumerate(rows)
        if i in (0, 1, 4, 5, 6, 7, 8, 9, 16, 17, 19)
    ]
    fp = predict(neg)
    with (ROOT / "counts.csv").open("a", newline="") as stream:
        w = csv.writer(stream)
        for f, t, c, l in zip(files, truth, counts, low):
            w.writerow(
                [Path(model.ckpt_path).parents[1].name, size, f.name, *t, *c, *l]
            )
    return dict(
        mae=abs(counts.sum(1) - truth.sum(1)).mean(),
        green_mae=error[:, 0].mean(),
        red_mae=error[:, 1].mean(),
        degraded_mae=abs(low.sum(1) - truth.sum(1)).mean(),
        negative_fp=int(fp.sum()),
        green_predictions=int(counts[:, 0].sum()),
    )


def evaluate(v, size, split):
    m = YOLO(RUN / v / "weights/best.pt")
    result = m.val(
        data=str(ROOT / f"{v}.yaml"),
        split=split,
        device=0,
        imgsz=size,
        batch=8,
        workers=0,
        plots=False,
        verbose=False,
        project=str(RUN / "eval"),
        name=f"{v}_{size}_{split}",
        exist_ok=True,
    )
    p, r, a, b = result.box.mean_results()
    row = dict(
        model=v,
        size=size,
        split=split,
        precision=p,
        recall=r,
        map50=a,
        map=b,
        green_ap=result.box.maps[0],
        red_ap=result.box.maps[1],
    )
    if split == "test":
        row.update(count_metrics(m, size))
    return {
        k: round(float(x), 6) if isinstance(x, (float, np.floating)) else x
        for k, x in row.items()
    }


def write(rows, name):
    with (ROOT / (name + ".csv")).open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


if __name__ == "__main__":
    cv.setNumThreads(1)
    versions = sys.argv[1:] or ["v40", "v41", "v42", "v43", "v44"]
    valid = [evaluate(v, size, "val") for v in versions for size in (448, 640, 800)]
    write(valid, "validation")
    chosen = max(valid, key=lambda r: r["map"])
    print("Selected", chosen, flush=True)
    pairs = [(v, size) for size in (448, 640, 800) for v in versions]
    (ROOT / "counts.csv").write_text(
        "model,size,file,green_gt,red_gt,green,red,green_low,red_low\n"
    )
    write([evaluate(v, size, "test") for v, size in pairs], "test_metrics")
