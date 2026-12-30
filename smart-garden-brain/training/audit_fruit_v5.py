"""Validate raw source boundaries, class IDs, geometry, and retained label integrity."""

from select_fruit_v5 import files, truth, old, out, cv, np, Path, hashlib, csv, json
from review_fruit_v5 import sheet
from collections import Counter


def audit():
    seen = set()
    matrix = {}
    stats = {}
    for split in ["train", "val", "green_val", "test", "challenge"]:
        labels = Counter()
        vectors = []
        for f in files(split):
            boxes = truth(f)
            assert len({tuple(b) for b in boxes}) == len(boxes)
            labels.update(b[0] for b in boxes)
            h = hashlib.sha256(f.read_bytes()).digest()
            assert h not in seen
            seen.add(h)
            im = cv.imread(str(f))
            v = (
                cv.cvtColor(
                    cv.resize(im, (80, 45), interpolation=cv.INTER_AREA),
                    cv.COLOR_BGR2GRAY,
                )
                .astype("f")
                .flatten()
            )
            v -= v.mean()
            vectors.append(v / max(1, np.linalg.norm(v)))
        matrix[split] = np.array(vectors)
        stats[split] = [len(vectors), labels[0], labels[1]]
    print(stats)
    comp = {
        k: float((matrix["train"] @ a.T).max())
        for k, a in matrix.items()
        if k != "train"
    }
    print(comp)
    assert max(comp.values()) < 0.92
    cc = old.parent / "cc_20261224"
    parent = {f.stem for f in files("train") if f.stem.startswith("cc_")}
    parent.update(
        "cc_" + r["id"][-4:]
        for r in csv.DictReader(
            (cc / "green_v2/sources.csv").open(encoding="utf-8-sig")
        )
        if r["group"] == "same"
    )
    assert not parent.intersection(
        Path(r["source"]).stem
        for r in csv.DictReader((out / "challenge_sources.csv").open())
    )
    assert not parent.intersection(f.stem for s in ["test", "val"] for f in files(s))
    assert {f.name for f in files("test")} == {
        p.name for p in (cc / "fruit_detect/images/test").glob("*.jpg")
    }
    for f in files("test"):
        for p in [f, f.parent.parent / "labels" / f.with_suffix(".txt").name]:
            assert (
                p.read_bytes()
                == (cc / "fruit_detect" / p.parent.name / "test" / p.name).read_bytes()
            )
    (out / "checks.json").write_text(
        json.dumps(dict(counts=stats, max_train_similarity=comp), indent=2)
    )


def leaf_sample():
    cc = old.parent / "cc_20261224"
    rows = list(csv.DictReader((out / "leaf_audit.csv").open()))
    boxes = list(csv.DictReader((old / "disease_review.csv").open()))
    sources = {
        r["source"]: r["id"]
        for r in csv.DictReader((cc / "audit.csv").open(encoding="utf-8-sig"))
    }
    idx = {(sources[b["source"]], b["id"]): b for b in boxes}
    assert len(idx) == len(rows) == 15770
    assert {(r["image"], r["id"]) for r in rows} == set(idx)
    pics = []
    for group in ["consistent_only", "uncertain", "boundary_or_small"]:
        part = [r for r in rows if r["review"] == group]
        for j in np.linspace(0, len(part) - 1, 12).astype(int):
            r = part[j]
            b = idx[r["image"], r["id"]]
            x, y, w, h = [int(b[k]) for k in ("x", "y", "w", "h")]
            im = cv.imread(str(cc / "raw/images" / (r["image"] + ".jpg")))[
                y : y + h, x : x + w
            ]
            v = 142 / max(w, h)
            p = np.zeros((164, 144, 3), np.uint8)
            q = cv.resize(im, None, fx=v, fy=v)
            p[: len(q), : q.shape[1]] = q
            cv.putText(
                p, r["image"] + " " + r["id"], (2, 158), 0, 0.4, (255, 255, 255), 1
            )
            pics.append(p)
    sheet(pics, "leaf_examples", 6)


if __name__ == "__main__":
    audit()
    leaf_sample()
