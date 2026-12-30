"""Frozen challenge labels reviewed before model scoring."""

import hashlib, shutil
from review_fruit_v5 import out, old, cv, np, csv, Path, json, sheet

CAM = {
    "cam0": [
        (0, 80, 64, 122, 142),
        (0, 105, 85, 147, 144),
        (0, 227, 77, 251, 126),
        (0, 254, 94, 278, 155),
        (0, 301, 18, 319, 61),
        (0, 418, 23, 491, 67),
        (0, 586, 155, 610, 221),
        (1, 198, 250, 357, 335),
        (1, 567, 300, 640, 376),
    ],
    "cam5": [
        (0, 44, 105, 79, 161),
        (0, 91, 119, 130, 169),
        (0, 137, 114, 157, 161),
        (0, 171, 108, 192, 154),
        (0, 258, 42, 277, 102),
        (0, 286, 49, 333, 82),
        (0, 382, 27, 404, 70),
        (0, 551, 158, 584, 218),
        (1, 80, 243, 225, 334),
        (1, 480, 255, 599, 360),
    ],
    "cam28": [],
    "cam44": [],
    "cam87": [],
}
FRAMES = {
    "2789",
    "2797",
    "2806",
    "2811",
    "2818",
    "2827",
    "2834",
    "2854",
    "2858",
    "2882",
    "2887",
}


def build():
    pool = {k: p for k, p, _ in json.loads((out / "pool.json").read_text())}
    source = json.loads((out / "challenge.json").read_text())
    ids = set(CAM) | FRAMES
    log = []
    pics = []
    for key in sorted(ids):
        f = Path(pool[key])
        im = cv.imread(str(f))
        h, w = im.shape[:2]
        boxes = CAM.get(key, []).copy()
        for j, (name, k, x, y, r, s) in enumerate(source):
            if key != name or j == 46:
                continue
            boxes.append((k, 200 + x * 2.5, y * 2.5, 200 + r * 2.5, s * 2.5))
        if key == "2811":
            boxes.extend([(1, 1012, 306, 1042, 333), (1, 1015, 638, 1044, 682)])
        if key == "2818":
            boxes.append((1, 827, 258, 878, 322))
        for sub in ["images", "labels"]:
            (out / "challenge" / sub).mkdir(exist_ok=True, parents=True)
        shutil.copyfile(f, out / "challenge/images" / (key + ".jpg"))
        with (out / "challenge/labels" / (key + ".txt")).open("w") as lab:
            for k, x, y, r, s in boxes:
                assert 0 <= x < r <= w and 0 <= y < s <= h
                lab.write(
                    "%d %.8f %.8f %.8f %.8f\n"
                    % (k, (x + r) / 2 / w, (y + s) / 2 / h, (r - x) / w, (s - y) / h)
                )
                cv.rectangle(
                    im,
                    (int(x), int(y)),
                    (int(r), int(s)),
                    [(255, 255, 0), (0, 0, 255)][k],
                    max(1, w // 730),
                )
        p = cv.resize(im, (400, 225))
        cv.putText(p, key, (0, 18), 0, 0.5, (0, 255, 255), 1)
        pics.append(p)
        log.append(
            [key, str(f), len(boxes), hashlib.sha256(f.read_bytes()).hexdigest()]
        )
    sheet(pics, "frozen", 4)
    with (out / "challenge_sources.csv").open("w", newline="") as h:
        w = csv.writer(h)
        w.writerow(["id", "source", "boxes", "sha256"])
        w.writerows(log)


if __name__ == "__main__":
    build()
