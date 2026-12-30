import cv2 as c, numpy as np
from pathlib import Path
from collections import Counter
import csv, json

root = Path("datasets/disease_v6")
v3 = Path("datasets/ot_seg_v3_diseased")
cc = Path("datasets/cc_20261224")
camera = Path("datasets/camera_adaptation_v1")
rows = list(csv.DictReader((v3 / "manifest.csv").open()))


def sheet(pics, name, n=4):
    while len(pics) % n:
        pics.append(pics[-1] * 0)
    c.imwrite(
        str(root / (name + ".jpg")),
        np.vstack([np.hstack(pics[i : i + n]) for i in range(0, len(pics), n)]),
    )


def vec(p):
    a = (
        c.resize(c.cvtColor(p, c.COLOR_BGR2GRAY), (80, 45), interpolation=c.INTER_AREA)
        .flatten()
        .astype("f")
    )
    a -= a.mean()
    return a / max(1, np.linalg.norm(a))


def image(p):
    im = c.imread(str(p))
    assert im is not None, p
    return im


def gt(f):
    for l in (
        (f.parent.parent / "labels" / f.with_suffix(".txt").name)
        .read_text()
        .splitlines()
    ):
        a = l.split()
        if a[0] == "0":
            yield np.array(a[1:], float).reshape(-1, 2)


if __name__ == "__main__":
    print(Counter((r["split"], r["group"]) for r in rows))
    pics = []
    for group in sorted({r["group"] for r in rows if r["source"] == "diseased"}):
        items = [
            v3 / r["split"] / "images" / r["prepared_image"]
            for r in rows
            if r["group"] == group
        ]
        f = items[len(items) // 2]
        im = image(f)
        print(group, im.shape)
        p = c.resize(im, (320, 240))
        c.polylines(
            p, [np.int32(poly * [320, 240]) for poly in gt(f)], True, (0, 100, 255), 1
        )
        c.putText(p, group, (1, 20), 0, 0.55, (255, 255, 255), 2)
        pics.append(p)
    sheet(pics, "old")
    pics = []
    for i in [
        24,
        125,
        176,
        375,
        530,
        630,
        825,
        995,
        1250,
        1650,
        1926,
        2450,
        2785,
        2818,
        2854,
        2900,
    ]:
        im = image(cc / "raw/images" / f"cc_{i:04}.jpg")
        p = c.resize(im, (400, 225))
        c.putText(p, str(i), (1, 20), 0, 0.58, (255, 255, 255), 2)
        pics.append(p)
    sheet(pics, "cc")
