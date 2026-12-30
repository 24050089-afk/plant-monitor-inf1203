"""Run both image scales via the actual release code and record the paired predictions."""

from select_fruit_v5 import release, out, files, score, cv, write, json, truth, np
from review_fruit_v5 import sheet
import sys

sys.path.insert(0, str(release.resolve()))
from predict import load, predict_boxes


def main():
    model, info = load()
    rows = []
    for group in ["challenge", "test", "val"]:
        paths = files(group)
        for wide in ([False, True] if group == "challenge" else [False]):
            mode = "wide" if wide else "normal"
            preds = {}
            frames = []
            for f in paths:
                im = cv.imread(str(f))
                boxes = predict_boxes(model, info, im, 0, wide)
                preds[f.name] = boxes
                views = []
                for title, bb in [
                    ("GT", truth(f)),
                    ("V5", [[k, *a] for k, s, *a in boxes]),
                ]:
                    p = cv.resize(im, (512, 288), interpolation=cv.INTER_AREA)
                    for k, x, y, r, s in bb:
                        cv.rectangle(
                            p,
                            (int(512 * x), int(288 * y)),
                            (int(512 * r), int(288 * s)),
                            [(255, 255, 0), (0, 0, 255)][k],
                            2,
                        )
                    cv.rectangle(p, (0, 264), (225, 288), (15, 15, 15), -1)
                    cv.putText(
                        p,
                        f"{title} {f.stem} n={len(bb)}",
                        (4, 281),
                        0,
                        0.55,
                        (255, 255, 255),
                        1,
                        cv.LINE_AA,
                    )
                    views.append(p)
                frames.append(np.hstack(views))
            rows.append(dict(group=group, mode=mode, **score(paths, preds, 0)))
            if group == "challenge":
                for name in ["cc", "cam"]:
                    part = [
                        f for f in paths if f.stem.startswith("cam") == (name == "cam")
                    ]
                    rows.append(dict(group=name, mode=mode, **score(part, preds, 0)))
            print(group, mode, rows[-1], flush=True)
            (out / f"final_{group}_{mode}.json").write_text(json.dumps(preds))
            for j in range(0, len(frames), 4):
                sheet(frames[j : j + 4], f"final_{group}_{mode}_{j//4+1}", 1)
            write("final.csv", rows)


if __name__ == "__main__":
    main()
