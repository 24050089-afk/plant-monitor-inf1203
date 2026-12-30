from review_fruit_v5 import cv, np, out, json, Path, sheet
from prepare_fruit_v4 import polygons, vec


def candidates():
    train = list((out / "train/images").glob("*.png"))
    vectors = [vec(cv.imread(str(f))) for f in train]
    files = list(sorted(Path("../Docx/ot.v1-cay.yolov8/valid/images").glob("*.jpg")))

    rows = []
    pics = []
    for f in files:
        pts = list(polygons(f))
        bs = [np.r_[p.min(0), p.max(0)] for p in pts]
        im = cv.imread(str(f))
        for x, y, r, s in sorted(bs, key=lambda b: b[1] - b[3]):
            if s - y < 35 or r - x < 10:
                continue
            d = 330
            X = int(np.clip((x + r) / 2 - d * 0.5, 0, 640 - d))
            Y = int(np.clip((y + s) / 2 - d * 0.5, 0, 640 - d))
            bb = [
                (a - X, b - Y, u - X, v - Y)
                for a, b, u, v in bs
                if a < X + d and b < Y + d and u > X and v > Y
            ]
            if not all(min(a, b, d - u, d - v, u - a, v - b) > 4 for a, b, u, v in bb):
                continue
            patch = im[Y : Y + d, X : X + d].copy()
            z = vec(patch)
            if (np.array(vectors) @ z).max() > 0.68:
                continue
            vectors.append(z)
            for a, b, u, v in bb:
                cv.rectangle(patch, (a, b), (u, v), (0, 0, 255), 2)
            p = cv.resize(patch, (180, 180))
            cv.putText(p, str(len(rows)), (1, 16), 0, 0.55, (0, 255, 255), 2)
            pics.append(p)
            rows.append([str(f), X, Y, d, bb])
            break
    sheet(pics, "green_pool", 7)
    print(len(rows))
    (out / "green_pool.json").write_text(json.dumps(rows, default=int))


APPROVED = [11, 23, 24, 29, 44, 54, 58, 61, 64, 68, 72, 83, 85, 86]


def build():
    for sub in ("images", "labels"):
        (out / "green_val" / sub).mkdir(parents=True, exist_ok=True)
    for j, (f, x, y, d, bb) in enumerate(
        json.loads((out / "green_pool.json").read_text())
    ):
        if j not in APPROVED:
            continue
        dst = out / "green_val"
        assert cv.imwrite(
            str(dst / "images" / f"g{j}.png"), cv.imread(f)[y : y + d, x : x + d]
        )
        (dst / "labels" / f"g{j}.txt").write_text(
            "".join(
                "0 %.8f %.8f %.8f %.8f\n"
                % ((a + r) / 2 / d, (b + s) / 2 / d, (r - a) / d, (s - b) / d)
                for a, b, r, s in bb
            )
        )


if __name__ == "__main__":
    build()
