from select_fruit_v5 import files, score, release, out, cv, json, write, YOLO
import sys

sys.path.insert(0, str(release.resolve()))
from zoom import tiled, combine


def evaluate():
    m = YOLO(release / "best.pt")
    rows = []
    for split in ["val", "challenge", "test"]:
        paths = files(split)
        full = json.loads((out / f"{split}_outputs.json").read_text())
        for side in [704, 480]:
            extra = {
                f.name: tiled(m, cv.imread(str(f)), size=608, side=side, device=0)
                for f in paths
            }
            (out / f"zoom_{split}_{side}.json").write_text(json.dumps(extra))
            for t in [0.15, 0.25, 0.35, 0.45, 0.55, 0.65]:
                pp = {
                    f.name: combine(full[f.name], extra[f.name], green=t, red=1)
                    for f in paths
                }
                row = dict(split=split, side=side, conf=t, **score(paths, pp, 0))
                rows.append(row)
                print(
                    split,
                    side,
                    t,
                    row["green_tp"],
                    row["green_pred"],
                    round(row["macro_f1"], 3),
                    round(row["mae"], 3),
                    flush=True,
                )
    write("zoom.csv", rows)


if __name__ == "__main__":
    evaluate()
