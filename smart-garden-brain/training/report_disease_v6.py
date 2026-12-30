from score_disease_v6 import *
import hashlib


def read(name, stage, size):
    return json.loads((root / f"{name}_{stage}_{size}.json").read_text())


def compare():
    options = []
    for name, size in [("old", 640), ("new", 640), ("new", 512), ("new", 800)]:
        if not (root / f"{name}_valid_{size}.json").exists():
            continue
        d = read(name, "valid", size)
        result = choose(d)
        print(name, size, result)
        for t in sorted({0.65, result[-1]}):
            print(
                t,
                [
                    (k, m["matched"], m["extra"], m["low"])
                    for k, m in summarize(d, t).items()
                ],
            )
        options.append((result, name, size))
    return max(options)


def report():
    (ok, score, rate, t), name, size = compare()
    assert ok and all(
        (root / f"new_valid_{sz}.json").exists() for sz in [512, 640, 800]
    )
    out = dict(validation_f2_weighted=score, model=name, imgsz=size, threshold=t)
    for split in ["valid", "test"]:
        base = read("old", split, 640)
        new = read(name, split, size)
        assert [(r["file"], r["group"], r["n"]) for r in base] == [
            (r["file"], r["group"], r["n"]) for r in new
        ]
        out[split] = {
            "baseline": summarize(base, 0.65),
            "selected": summarize(new, t),
            "strict": summarize(new, 0.65),
            "balanced": summarize(new, 0.55),
            "old_tuned": summarize(base, choose(read("old", "valid", 640))[-1]),
        }
        with (root / f"{split}_review.csv").open("w", newline="") as file:
            w = csv.writer(file)
            w.writerow(
                [
                    "file",
                    "group",
                    "quality",
                    "masks",
                    "old_matches",
                    "new_matches",
                    "old_extra",
                    "new_extra",
                ]
            )
            for a, b in zip(base, new):
                m, n = stats([a], a["group"], 0.65), stats([b], b["group"], t)
                w.writerow(
                    [
                        a["file"],
                        a["group"],
                        a["quality"],
                        a["n"],
                        m["matched"],
                        n["matched"],
                        m["extra"],
                        n["extra"],
                    ]
                )
    out["sha256"] = hashlib.sha256(Path(weights[name]).read_bytes()).hexdigest()
    (root / "report.json").write_text(json.dumps(out, indent=2))


if __name__ == "__main__":
    if "final" in sys.argv:
        report()
    else:
        compare()
