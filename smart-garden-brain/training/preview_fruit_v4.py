"""Write a visual audit of annotated boxes and selected detector predictions."""

from fruit_v4 import ROOT, RUN, cv, np, csv
from ultralytics import YOLO


def main(candidate=False):
    with (ROOT / "validation.csv").open() as f:
        best = max(csv.DictReader(f), key=lambda r: float(r["map"]))
    if candidate:
        best = dict(model="v44", size=640)
    prefix = "v44_640" if candidate else "test"
    model = YOLO(RUN / best["model"] / "weights/best.pt")
    files = sorted((ROOT / "test/images").glob("*.jpg"))
    images = [cv.imread(str(p)) for p in files]
    results = model.predict(
        images, device=0, imgsz=int(best["size"]), conf=0.25, verbose=False
    )
    pairs = []
    for f, im, result in zip(files, images, results):
        gt = np.loadtxt(ROOT / "test/labels" / f.with_suffix(".txt").name, ndmin=2)
        panes = []
        for title, boxes in [
            ("Label", gt),
            (
                "YOLO",
                np.column_stack(
                    (result.boxes.cls.cpu().numpy(), result.boxes.xywhn.cpu().numpy())
                ),
            ),
        ]:
            view = cv.resize(im, (640, 360), interpolation=cv.INTER_AREA)
            for k, x, y, w, h in boxes:
                cv.rectangle(
                    view,
                    (round(640 * (x - w / 2)), round(360 * (y - h / 2))),
                    (round(640 * (x + w / 2)), round(360 * (y + h / 2))),
                    [(255, 255, 0), (0, 0, 255)][int(k)],
                    2,
                )
            cv.rectangle(view, (0, 332), (260, 360), (20, 20, 20), -1)
            cv.putText(
                view,
                f"{title}   {f.stem}   n={len(boxes)}",
                (6, 352),
                0,
                0.55,
                (255, 255, 255),
                1,
                cv.LINE_AA,
            )
            panes.append(view)
        pairs.append(np.hstack(panes))
    for start in range(0, len(pairs), 5):
        cv.imwrite(
            str(ROOT / f"{prefix}_{start//5+1}.jpg"),
            np.vstack(pairs[start : start + 5]),
        )


if __name__ == "__main__":
    main()
    main(True)
