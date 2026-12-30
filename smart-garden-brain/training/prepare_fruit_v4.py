"""Prepare auditable crop candidates from confirmed plants. Run in smart-garden-brain."""

from fruit_v4 import ROOT, SRC, cv, np, csv, Path, config
import json

CAY = Path("../Docx/ot.v1-cay.yolov8/train/images")


def polygons(f):
    for line in (
        (f.parent.parent / "labels" / f.with_suffix(".txt").name)
        .read_text()
        .splitlines()
    ):
        if not line.startswith("1 "):
            continue
        p = np.array(line.split()[1:], float).reshape(-1, 2) * 640
        if len(p) == 2:
            (x, y), (w, h) = p
            p = np.array([[x - w / 2, y - h / 2], [x + w / 2, y + h / 2]])
        yield np.rint(p).astype(int)


def vec(im):
    v = (
        cv.resize(
            cv.cvtColor(im, cv.COLOR_BGR2GRAY), (32, 32), interpolation=cv.INTER_AREA
        )
        .flatten()
        .astype("f")
    )
    v -= v.mean()
    return v / max(np.linalg.norm(v), 1)


def view(rows, path, w=140, n=9):
    pics = []
    for j, (f, x, y, d, boxes) in enumerate(rows):
        im = cv.imread(str(f))[y : y + d, x : x + d]
        p = cv.resize(im, (w, w), interpolation=cv.INTER_AREA)
        for box in boxes:
            a, b, r, s = np.round(np.array(box) * w / d).astype(int)
            cv.rectangle(p, (a, b), (r, s), (0, 0, 255), 1)
        cv.putText(p, str(j), (1, 16), 0, 0.52, (0, 255, 255), 2)
        pics.append(p)
    while len(pics) % n:
        pics.append(p * 0)
    cv.imwrite(
        str(path),
        np.vstack([np.hstack(pics[i : i + n]) for i in range(0, len(pics), n)]),
    )


def shortlist():
    rng = np.random.default_rng(2026)
    neg = []
    greens = []
    vectors = []
    for f in sorted((ROOT / "base/images").glob("cc_*.jpg")):
        im = cv.imread(str(f))
        for _ in range(6):
            d = int(rng.integers(350, 581))
            x = int(rng.integers(0, 1220))
            y = int(rng.integers(440, 1081 - d))
            crop = im[y : y + d, x : x + d]
            b, g, r = cv.split(cv.resize(crop, (150, 150)).astype("f"))
            if ((g > r * 1.08) & (g > b * 1.06)).mean() < 0.19 or (
                (r > 1.5 * g) & (r > b * 1.4) & (r > 75)
            ).sum() > 6:
                continue
            v = vec(crop)
            if vectors and max(np.array(vectors) @ v) > 0.78:
                continue
            vectors.append(v)
            neg.append([str(f.relative_to(ROOT.parent.parent)), x, y, d, []])
            break
    used = {
        Path(r["source"]).name
        for r in csv.DictReader(
            (SRC / "green_v2/sources.csv").open(encoding="utf-8-sig")
        )
    }
    cand = []
    for f in sorted(CAY.glob("*.jpg")):
        if f.name in used:
            continue
        ps = list(polygons(f))
        boxes = [np.r_[p.min(0), p.max(0)] for p in ps]
        im = cv.imread(str(f))
        for a, b, r, s in boxes:
            h = s - b
            w = r - a
            if h < 38 or w < 10 or w > h * 1.05:
                continue
            d = int(np.clip(h * 4.6, 235, 408))
            for _ in range(10):
                x = int(np.clip((a + r) / 2 - rng.uniform(0.25, 0.75) * d, 0, 640 - d))
                y = int(np.clip((b + s) / 2 - rng.uniform(0.25, 0.75) * d, 0, 640 - d))
                bb = [
                    (u - x, v - y, R - x, S - y)
                    for u, v, R, S in boxes
                    if u < x + d and v < y + d and R > x and S > y
                ]
                if all(min(u, v, d - R, d - S, R - u, S - v) > 5 for u, v, R, S in bb):
                    break
            else:
                continue
            patch = im[b:s, a:r]
            B, G, R = cv.split(patch.astype("f"))
            if ((G > R * 1.06) & (G > B * 1.22)).mean() < 0.38:
                continue
            score = (
                cv.Laplacian(cv.cvtColor(patch, cv.COLOR_BGR2GRAY), cv.CV_32F).var()
                ** 0.25
                * h**0.5
            )
            cand.append((score, [str(f), x, y, d, bb], vec(im[y : y + d, x : x + d])))
    vectors = [
        vec(cv.imread(str(f))) for f in sorted((ROOT / "base/images").glob("cay*.png"))
    ]
    for score, row, v in sorted(cand, key=lambda a: -a[0]):
        if row[0] in used or max(np.array(vectors) @ v) > 0.69:
            continue
        vectors.append(v)
        used.add(row[0])
        greens.append(row)
        if len(greens) >= 90:
            break
    for key, rows in [("neg", neg), ("green", greens)]:
        print(key, len(rows))
        (ROOT / (key + ".json")).write_text(json.dumps(rows, default=int))
        view(rows, ROOT / (key + ".jpg"))


GREEN = [
    4,
    6,
    9,
    11,
    16,
    19,
    23,
    24,
    28,
    30,
    35,
    36,
    41,
    42,
    46,
    52,
    54,
    58,
    59,
    61,
    65,
    68,
    71,
    74,
    80,
    82,
    83,
    87,
]
NEG = [
    0,
    1,
    3,
    5,
    7,
    9,
    10,
    12,
    15,
    18,
    20,
    21,
    23,
    24,
    28,
    29,
    31,
    33,
    35,
    37,
    39,
    42,
    43,
    45,
    47,
    49,
    51,
    52,
    54,
    56,
    58,
    61,
    63,
    65,
    67,
    70,
    73,
    76,
    79,
    83,
    86,
    90,
    94,
    98,
    103,
    108,
    112,
    117,
    122,
    128,
    133,
    138,
]
FIX = [
    0,
    1,
    2,
    3,
    5,
    6,
    12,
    13,
    14,
    15,
    17,
    18,
    19,
    22,
    23,
    24,
    28,
    30,
    31,
    32,
    36,
    38,
    39,
    41,
    47,
    52,
]


def label(a, b, r, s, w, h):
    assert 0 <= a < r <= w and 0 <= b < s <= h
    return "0 %.8f %.8f %.8f %.8f\n" % (
        (a + r) / (2 * w),
        (b + s) / (2 * h),
        (r - a) / w,
        (s - b) / h,
    )


def prepare():
    import shutil

    out = ROOT / "real"
    shutil.copytree(ROOT / "base", out, ignore=shutil.ignore_patterns("*.cache"))
    rows = json.loads((ROOT / "missing.json").read_text())
    for j in FIX:
        f, x, y, d, bb, k, _ = rows[j]
        assert k == 0
        a, b, r, s = bb[0]
        p = out / "labels" / Path(f).with_suffix(".txt").name
        p.write_text(
            p.read_text().rstrip()
            + "\n"
            + label(a + x, b + y, r + x, s + y, 1920, 1080)
        )
    for key, ids in [("neg", NEG), ("green", GREEN)]:
        rows = json.loads((ROOT / (key + ".json")).read_text())
        for j in ids:
            f, x, y, d, bb = rows[j]
            p = cv.imread(f)[y : y + d, x : x + d]
            assert p.shape == (d, d, 3)
            assert cv.imwrite(str(out / "images" / f"{key}_{j}.png"), p)
            (out / "labels" / f"{key}_{j}.txt").write_text(
                "".join(label(*b, d, d) for b in bb)
            )
    for ver in ["v41", "v42"]:
        config(ver, ["real"])
    from collections import Counter
    import hashlib

    hashes = set()
    for split in ["real", "valid", "test"]:
        counts = Counter()
        for p in (ROOT / split / "images").glob("*"):
            h = hashlib.sha256(p.read_bytes()).digest()
            assert h not in hashes
            hashes.add(h)
            for l in (
                (ROOT / split / "labels" / p.with_suffix(".txt").name)
                .read_text()
                .splitlines()
            ):
                k, x, y, w, h = map(float, l.split())
                assert k in (0, 1) and 0 < w <= 1 and 0 < h <= 1
                counts[int(k)] += 1
        print(split, len(list((ROOT / split / "images").glob("*"))), counts)


if __name__ == "__main__":
    # Reviewed IDs refer to the saved contact sheets and JSON, not to new predictions.
    prepare()
