"""Build candidate contact sheets. Human-reviewed IDs in the separate preparation script refer to the frozen JSON."""

from leaf_audit_v5 import cv, np, out, old, json, Path, YOLO, csv


def match(box, b):
    x, y, r, s = box
    X, Y, R, S = b
    a = max(0, min(r, R) - max(x, X)) * max(0, min(s, S) - max(y, Y))
    return a / max(1, (r - x) * (s - y) + (R - X) * (S - Y) - a)


def original(f):
    a = []
    for line in (
        (f.parent.parent / "labels" / f.with_suffix(".txt").name)
        .read_text()
        .splitlines()
    ):
        k, x, y, w, h = map(float, line.split())
        a.append(
            [
                int(k),
                round((x - w / 2) * 1920),
                round((y - h / 2) * 1080),
                round((x + w / 2) * 1920),
                round((y + h / 2) * 1080),
            ]
        )
    return a


def sheet(pics, key, n):
    if not pics:
        return
    pics = pics.copy()
    while len(pics) % n:
        pics.append(pics[-1] * 0)
    cv.imwrite(
        str(out / (key + ".jpg")),
        np.vstack([np.hstack(pics[i : i + n]) for i in range(0, len(pics), n)]),
    )


def crop(im, b, j, size=100):
    k, x, y, r, s = b
    d = int(max(r - x, s - y) * 1.4) + 12
    X = max(0, (x + r - d) // 2)
    Y = max(0, (y + s - d) // 2)
    p = im[Y : Y + d, X : X + d].copy()
    cv.rectangle(p, (x - X, y - Y), (r - X, s - Y), [(255, 255, 0), (0, 70, 255)][k], 1)
    p = cv.resize(p, (size, size), interpolation=cv.INTER_AREA)
    cv.putText(p, str(j), (0, 14), 0, 0.44, (0, 255, 255), 1, cv.LINE_AA)
    return p


def scan():
    files = sorted((old / "real/images").glob("cc*.jpg")) + sorted(
        (old / "valid/images").glob("cc*.jpg")
    )
    gt = [original(f) for f in files]
    extras = [[] for _ in files]
    for version, size in [("v44", 800), ("v40", 640)]:
        m = YOLO(f"runs/fruit_v4/{version}/weights/best.pt")
        for i in range(0, len(files), 8):
            for j, p in enumerate(
                m.predict(
                    [cv.imread(str(f)) for f in files[i : i + 8]],
                    imgsz=size,
                    device=0,
                    conf=0.13,
                    verbose=False,
                ),
                i,
            ):
                for x, y, r, s, conf, k in p.boxes.data.cpu().tolist():
                    b = [int(k), round(x), round(y), round(r), round(s)]
                    if (
                        max([match(b[1:], a[1:]) for a in gt[j] + extras[j]] + [0])
                        < 0.19
                    ):
                        extras[j].append(b)
    for key, groups in [("original", gt), ("extra", extras)]:
        rows = []
        pics = []
        for f, g in zip(files, groups):
            im = cv.imread(str(f))
            for b in g:
                pics.append(crop(im, b, len(rows), 88 if key == "original" else 108))
                rows.append([str(f), b])
        print(key, len(rows))
        (out / (key + ".json")).write_text(json.dumps(rows))
        for i in range(0, len(rows), 156):
            sheet(pics[i : i + 156], key + str(i // 156), 13)


if __name__ == "__main__":
    scan()
