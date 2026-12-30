"""Check the selected file against the ranked results and visualize the extra challenge set."""

from select_fruit_v5 import (
    csv,
    out,
    json,
    release,
    weights,
    settings,
    hashlib,
    score,
    files,
    truth,
    cv,
    np,
)
from review_fruit_v5 import sheet


def check():
    selection = list(csv.DictReader((out / "selection.csv").open()))
    info = json.loads((release / "settings.json").read_text())
    assert len(selection) == len(weights) * len(settings) * 12
    assert len(set((r["model"], r["size"], r["threshold"]) for r in selection)) == len(
        selection
    )
    assert float(selection[0]["macro_f1"]) == max(
        float(x["macro_f1"]) for x in selection
    )
    assert (
        info["model"] == selection[0]["model"]
        and info["size"] == int(selection[0]["size"])
        and info["threshold"] == float(selection[0]["threshold"])
    )
    assert weights[info["model"]].read_bytes() == (release / "best.pt").read_bytes()
    assert (
        hashlib.sha256((release / "best.pt").read_bytes()).hexdigest() == info["sha256"]
    )
    rows = list(csv.DictReader((out / "scores.csv").open()))
    outputs = {}
    for group in ["val", "green_val", "challenge", "test"]:
        p = json.loads((out / (group + "_outputs.json")).read_text())
        assert set(p) == {f.name for f in files(group)}
        actual = score(files(group), p, info["threshold"])
        prior = next(r for r in rows if r["group"] == group)
        assert all(abs(float(prior[k]) - v) < 1e-7 for k, v in actual.items())
        outputs[group] = p
    actual = score(
        files("val") + files("green_val"),
        {**outputs["val"], **outputs["green_val"]},
        info["threshold"],
    )
    assert abs(actual["macro_f1"] - info["macro_f1"]) < 1e-7
    print("Verified", info)
    for group in ("test", "challenge"):
        frames = []
        for f in files(group):
            im = cv.imread(str(f))
            p = cv.resize(im, (448, 252), interpolation=cv.INTER_AREA)
            pair = []
            for title, bb in [
                ("GT", truth(f)),
                (
                    "YOLO",
                    [
                        [k, *b]
                        for k, s, *b in outputs[group][f.name]
                        if s >= info["threshold"]
                    ],
                ),
            ]:
                q = p.copy()
                for k, x, y, r, b in bb:
                    cv.rectangle(
                        q,
                        (round(x * 448), round(y * 252)),
                        (round(r * 448), round(b * 252)),
                        [(255, 255, 0), (10, 30, 255)][k],
                        2,
                        cv.LINE_AA,
                    )
                cv.rectangle(q, (0, 230), (207, 252), (20, 20, 20), -1)
                cv.putText(
                    q,
                    f"{title} {f.stem} n={len(bb)}",
                    (5, 245),
                    0,
                    0.5,
                    (255, 255, 255),
                    1,
                    cv.LINE_AA,
                )
                pair.append(q)
            frames.append(np.hstack(pair))
        for i in range(0, len(frames), 5):
            sheet(frames[i : i + 5], f"{group}_review_{i//5+1}", 1)


if __name__ == "__main__":
    check()
