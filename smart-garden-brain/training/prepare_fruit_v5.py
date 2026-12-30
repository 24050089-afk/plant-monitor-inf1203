"""Build a reviewed training set and a separate corrected validation copy."""

from review_fruit_v5 import out, old, original, match, cv, np, csv, Path, json
from ultralytics.utils import YAML
import shutil
from collections import Counter

ACCEPT = {
    0,
    1,
    2,
    3,
    4,
    5,
    6,
    7,
    9,
    10,
    11,
    12,
    13,
    14,
    15,
    17,
    18,
    19,
    20,
    22,
    23,
    25,
    26,
    27,
    28,
    29,
    30,
    31,
    32,
    33,
    34,
    35,
    36,
    37,
    38,
    39,
    41,
    43,
    44,
    45,
    50,
    53,
    55,
    56,
    59,
    60,
    61,
    66,
    71,
    72,
    73,
    75,
    77,
    79,
    82,
    83,
    84,
    85,
    90,
    94,
    96,
    97,
    98,
    99,
    102,
    105,
    106,
    108,
    109,
    110,
    111,
    112,
    113,
    114,
    115,
    116,
    117,
    118,
    119,
    120,
    121,
    122,
    124,
    125,
    126,
    127,
    128,
    129,
    130,
    133,
    135,
    136,
    138,
}
MERGE = [(63, 62), (69, 70)]


def encode(b):
    k, x, y, r, s = b
    assert 0 <= x < r <= 1920 and 0 <= y < s <= 1080
    return "%d %.8f %.8f %.8f %.8f" % (
        k,
        (x + r) / 3840,
        (y + s) / 2160,
        (r - x) / 1920,
        (s - y) / 1080,
    )


def prepare():
    proposals = json.loads((out / "extra.json").read_text())
    orig = json.loads((out / "original.json").read_text())
    data = {}
    for f, b in orig:
        data.setdefault(f, []).append(b)
    for f, bs in data.items():
        assert original(Path(f)) == bs
    for j, k in MERGE:
        f, a = proposals[j]
        g, b = proposals[k]
        assert f == g
        proposals[j][1] = [
            0,
            min(a[1], b[1]),
            min(a[2], b[2]),
            max(a[3], b[3]),
            max(a[4], b[4]),
        ]
    decisions = []
    for j, (f, b) in enumerate(proposals):
        choice = "skip"
        if j in ACCEPT or j in [p[0] for p in MERGE]:
            if max(match(b[1:], a[1:]) for a in data[f]) < 0.3:
                data[f].append(b)
                choice = "merge" if j not in ACCEPT else "add"
        decisions.append([j, Path(f).name, Path(f).parents[1].name, choice, *b])
    with (out / "decisions.csv").open("w", newline="") as h:
        w = csv.writer(h)
        w.writerow(
            ["id", "file", "split", "decision", "class", "x", "y", "right", "bottom"]
        )
        w.writerows(decisions)
    for split in ("real", "valid"):
        dest = out / ("train" if split == "real" else "val")
        shutil.copytree(old / split, dest, ignore=shutil.ignore_patterns("*.cache"))
        for f, bs in data.items():
            if Path(f).parents[1].name != split:
                continue
            (dest / "labels" / Path(f).with_suffix(".txt").name).write_text(
                "".join(encode(b) + "\n" for b in bs)
            )
        print(
            split,
            Counter(
                l[0]
                for file in (dest / "labels").glob("*.txt")
                for l in file.read_text().splitlines()
            ),
        )
    YAML.save(
        out / "data.yaml",
        dict(
            path=out.resolve().as_posix(),
            train="train/images",
            val="val/images",
            names=["chili_unripe", "chili_ripe"],
        ),
    )


if __name__ == "__main__":
    prepare()
