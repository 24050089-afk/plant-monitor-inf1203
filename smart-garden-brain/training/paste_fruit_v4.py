"""Copy reviewed unripe COCO masks onto branches of training images only."""

from prepare_fruit_v4 import ROOT, SRC, cv, np, csv, Path, json, label, config
import zipfile


def mask(seg):
    # COCO signed delta run lengths, column-major.
    s = iter(seg["counts"])
    runs = []
    for ch in s:
        v = 0
        shift = 0
        while True:
            z = ord(ch) - 48
            v |= (z & 31) << shift
            shift += 5
            if not z & 32:
                break
            ch = next(s)
        if z & 16:
            v -= 1 << shift
        if len(runs) > 2:
            v += runs[-2]
        runs.append(v)
    assert min(runs) >= 0 and sum(runs) == np.prod(seg["size"])
    return (
        np.repeat(np.arange(len(runs)) % 2, runs)
        .astype("uint8")
        .reshape(seg["size"], order="F")
    )


def donors():
    selected = {
        r["source"]: r
        for r in csv.DictReader(
            (SRC / "green_v2/sources.csv").open(encoding="utf-8-sig")
        )
        if r["group"] == "same"
    }
    with zipfile.ZipFile(next(Path("../Docx").glob("cc-Folder*.coco.zip"))) as z:
        for split in ["train", "valid", "test"]:
            d = json.loads(z.read(split + "/_annotations.coco.json"))
            files = {i["id"]: split + "/" + i["file_name"] for i in d["images"]}
            for a in d["annotations"]:
                f = files[a["image_id"]]
                if f not in selected or a["category_id"] != 2:
                    continue
                row = selected[f]
                l, t, size = [int(row[k]) for k in ["left", "top", "size"]]
                x, y, w, h = a["bbox"]
                if not (l <= x < x + w <= l + size and t <= y < y + h <= t + size):
                    continue
                m = mask(a["segmentation"])[y : y + h, x : x + w]
                if m.mean() < 0.32 or h < 1.5 * w:
                    continue
                im = cv.imread(
                    str(SRC / "raw/images" / ("cc_" + row["id"][-4:] + ".jpg"))
                )
                yield row["id"], im[y : y + h, x : x + w], m


def bounds(alpha, x, y):
    a, b, w, h = cv.boundingRect((alpha[:, :, 0] > 0.5).astype("uint8"))
    return x + a, y + b, x + a + w, y + b + h


def generate():
    rng = np.random.default_rng(826)
    pool = list(donors())
    print(len(pool), "donors")
    pics = []
    records = []
    for f in sorted((ROOT / "real/images").glob("cc_*.jpg")):
        im = cv.imread(str(f))
        lab = ROOT / "real/labels" / f.with_suffix(".txt").name
        gt = np.loadtxt(lab, ndmin=2)
        name, fruit, m = pool[len(pics) % len(pool)]
        h = int(rng.integers(74, 135))
        w = round(h * m.shape[1] / m.shape[0])
        b, g, r = cv.split(cv.resize(im, (480, 270)).astype("f"))
        stem = ((g > r * 1.1) & (g > b * 1.08) & (g > 34) & (g < 130)).astype("uint8")
        pts = cv.goodFeaturesToTrack(stem, 300, 0.025, 12)
        if pts is None:
            continue
        for X, Y in rng.permutation(pts.reshape(-1, 2).astype(int)):
            if not (55 < X < 340 and 46 < Y < 135):
                continue
            if not 0.1 < stem[Y - 5 : Y + 6, X - 5 : X + 6].mean() < 0.55:
                continue
            x = int(4 * X - w // 2)
            y = int(4 * Y - h + 4)
            if any(
                abs(x + w / 2 - u * 1920) < (w + W * 1920) / 2 + 20
                and abs(y + h / 2 - v * 1080) < (h + H * 1080) / 2 + 20
                for _, u, v, W, H in gt
            ):
                continue
            break
        else:
            continue
        alpha = cv.erode(cv.resize(m.astype("f"), (w, h)), np.ones((5, 5), np.uint8))
        alpha = cv.GaussianBlur(alpha, (5, 5), 1)[:, :, None]
        roi = im[y : y + h, x : x + w]
        roi[:] = alpha * cv.resize(fruit, (w, h)) + (1 - alpha) * roi
        j = len(pics)
        patch = cv.resize(im[y - 45 : y + h + 55, x - 76 : x + w + 76], (160, 160))
        cv.putText(patch, str(j), (2, 18), 0, 0.6, (0, 255, 255), 2)
        pics.append(patch)
        records.append([f.name, name, x, y, w, h])
        if j in KEEP:
            dest = ROOT / "paste"
            for sub in ["images", "labels"]:
                (dest / sub).mkdir(exist_ok=True, parents=True)
            assert cv.imwrite(
                str(dest / "images" / ("copy_" + f.name)),
                im,
                [cv.IMWRITE_JPEG_QUALITY, 96],
            )
            (dest / "labels" / ("copy_" + lab.name)).write_text(
                lab.read_text().rstrip()
                + "\n"
                + label(*bounds(alpha, x, y), 1920, 1080)
            )
        if len(pics) == 56:
            break
    cv.imwrite(
        str(ROOT / "paste.jpg"),
        np.vstack([np.hstack(pics[i : i + 8]) for i in range(0, len(pics), 8)]),
    )
    (ROOT / "paste.json").write_text(json.dumps(records))
    if KEEP:
        config("v43", ["real", "paste"])


KEEP = [
    0,
    1,
    3,
    5,
    8,
    10,
    12,
    16,
    17,
    19,
    21,
    22,
    24,
    25,
    27,
    28,
    29,
    30,
    31,
    32,
    33,
    35,
    36,
    37,
    40,
    42,
    43,
    46,
    49,
    51,
    52,
    53,
]
if __name__ == "__main__":
    generate()
