"""Audit all fruit splits without modifying labels. Run from smart-garden-brain."""

from fruit_v4 import ROOT, SRC, Path, cv, np, csv, hashlib
from prepare_fruit_v4 import GREEN, NEG, FIX
from paste_fruit_v4 import KEEP
import json


def audit():
    rows = []
    hashes = {}
    features = {}
    for split in ("base", "real", "paste", "valid", "test"):
        ims = sorted((ROOT / split / "images").glob("*"))
        assert {p.stem for p in ims} == {
            p.stem for p in (ROOT / split / "labels").glob("*.txt")
        }
        for f in ims:
            lab = ROOT / split / "labels" / f.with_suffix(".txt").name
            im = cv.imread(str(f))
            assert im is not None
            if split in ("valid", "test"):
                for p in (f, lab):
                    assert (
                        SRC / "fruit_detect" / p.parent.name / split / p.name
                    ).read_bytes() == p.read_bytes()
            h = hashlib.sha256(f.read_bytes()).hexdigest()
            if split != "base":
                assert h not in hashes, (f, hashes.get(h))
                hashes[h] = f.name
                v = (
                    cv.resize(
                        cv.cvtColor(im, cv.COLOR_BGR2GRAY),
                        (80, 45),
                        interpolation=cv.INTER_AREA,
                    )
                    .flatten()
                    .astype("f")
                )
                v -= v.mean()
                features.setdefault(split, []).append(v / np.linalg.norm(v))
            lines = lab.read_text().splitlines()
            assert len(lines) == len(set(lines))
            assert bool(lines) != f.stem.startswith("neg_")
            nums = [0, 0]
            for l in lines:
                k, x, y, w, b = map(float, l.split())
                assert k in (0, 1) and w > 0 and b > 0
                assert min(x - w / 2, y - b / 2, 1 - x - w / 2, 1 - y - b / 2) >= -1e-6
                nums[int(k)] += 1
            rows.append([split, f.name, *nums, h])
    with (ROOT / "audit.csv").open("w", newline="") as file:
        w = csv.writer(file)
        w.writerow(["split", "image", "green", "ripe", "sha256"])
        w.writerows(rows)
    train = np.vstack(features["real"] + features["paste"])
    for key in ("valid", "test"):
        sims = train @ np.array(features[key]).T
        print(key, "max correlation", sims.max(), "over .92", int((sims >= 0.92).sum()))
    with (ROOT / "decisions.csv").open("w", newline="") as file:
        w = csv.writer(file)
        w.writerow(["sheet", "id", "accepted", "source", "destination"])
        for key, ids in [
            ("neg", NEG),
            ("green", GREEN),
            ("missing", FIX),
            ("paste", KEEP),
        ]:
            for j, row in enumerate(json.loads((ROOT / (key + ".json")).read_text())):
                dst = {
                    "neg": f"neg_{j}.png",
                    "green": f"green_{j}.png",
                    "missing": Path(row[0]).name,
                    "paste": "copy_" + row[0],
                }[key]
                w.writerow([key, j, int(j in ids), row[0], dst if j in ids else ""])
    for k in ("base", "real", "paste", "valid", "test"):
        data = [row for row in rows if row[0] == k]
        print(k, len(data), sum(r[2] for r in data), sum(r[3] for r in data))


if __name__ == "__main__":
    audit()
