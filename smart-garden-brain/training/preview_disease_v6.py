"""Offline preview: use original frame as input, never access hardware."""

from score_disease_v6 import *
from plant_monitor.vision import Vision
import hashlib


def render(vision, f, t, size, title):
    im = image(f)
    frame, q = disease_input(im)
    vision.reset()
    vision.process(
        im,
        0.5,
        leaf_display_confidence=0.3,
        imgsz=512,
        disease_confidence=t,
        disease_imgsz=size,
        disease_frame=frame,
    )
    h, w = im.shape[:2]
    scale = 640 / w
    display = c.resize(im, (640, round(h * scale)), interpolation=c.INTER_AREA)
    strong = weak = 0
    if q != "low":
        for label, prob, p in vision.last_display:
            if label != "diseased":
                continue
            if prob >= (0.55 if title == "V6" else 0.65):
                strong += 1
                color = (60, 75, 255)
            else:
                weak += 1
                color = (0, 220, 255)
            c.polylines(
                display, [np.rint(p * scale).astype("i")], True, color, 2, c.LINE_AA
            )
    head = np.full((38, 640, 3), 30, np.uint8)
    c.putText(
        head,
        f"{title}   |   {f.stem[:14]}   |   {q}   |   {strong} + {weak}",
        (10, 25),
        0,
        0.57,
        (245, 245, 245),
        1,
        c.LINE_AA,
    )
    return np.vstack([head, display])


if __name__ == "__main__":
    report = json.loads((root / "report.json").read_text())
    path = Path("models/disease_v6/best.pt")
    assert hashlib.sha256(path.read_bytes()).hexdigest() == report["sha256"]
    files = [Path(x) for x in sys.argv[1:]] or sorted(
        (root / "test/images").glob("*.jpg")
    )
    old = Vision(weights["old"], config["support_weights"])
    new = Vision(str(path), config["support_weights"])
    pics = []
    for f in files:
        pics.extend(
            [
                render(old, f, 0.65, 640, "V3"),
                render(new, f, report["threshold"], report["imgsz"], "V6"),
            ]
        )
    sheet(pics, "preview" if len(sys.argv) == 1 else "custom", 2)
