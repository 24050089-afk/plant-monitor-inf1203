"""Run from smart-garden-brain with .venv-train. Separate two-class experiments."""

from pathlib import Path
import csv, hashlib, shutil, sys, os

os.environ.setdefault("YOLO_OFFLINE", "true")
os.environ.setdefault("YOLO_CONFIG_DIR", str(Path(".yolo-config").resolve()))
import cv2 as cv
import numpy as np
from ultralytics.utils import YAML

ROOT = Path("datasets/fruit_v4").resolve()
SRC = ROOT.parent / "cc_20261224"
RUN = Path("runs/fruit_v4").resolve()


def config(version, dirs):
    cfg = dict(
        path=ROOT.as_posix(),
        train=[d + "/images" for d in dirs],
        val="valid/images",
        test="test/images",
        names=["chili_unripe", "chili_ripe"],
    )
    YAML.save(ROOT / f"{version}.yaml", cfg)


def baseline():
    cfg = YAML.load(SRC / "green_v2/data.yaml")
    seen = set()
    for target, folders, count in [
        ("base", cfg["train"], 212),
        ("valid", [cfg["val"]], 31),
        ("test", [cfg["test"]], 34),
    ]:
        for sub in ("images", "labels"):
            (ROOT / target / sub).mkdir(parents=True, exist_ok=True)
        n = 0
        for folder in folders:
            for f in sorted((SRC / folder).iterdir()):
                if f.suffix not in (".jpg", ".png"):
                    continue
                h = hashlib.sha256(f.read_bytes()).digest()
                assert h not in seen
                seen.add(h)
                lab = Path(str(f).replace("images", "labels")).with_suffix(".txt")
                for p, sub in ((f, "images"), (lab, "labels")):
                    dst = ROOT / target / sub / p.name
                    if dst.exists():
                        assert dst.read_bytes() == p.read_bytes()
                    else:
                        shutil.copyfile(p, dst)
                n += 1
        print(target, n)
        assert n == count
    config("v40", ["base"])


def camera_effect(labels):
    # Photometric effects only. Never mutate a cached source image.
    if np.random.rand() < 0.35:
        im = labels["img"]
        if np.random.rand() < 0.55:
            im = cv.GaussianBlur(im, (3, 3), 0.65)
        if np.random.rand() < 0.5:
            im = np.clip(
                im.astype("f") + np.random.normal(0, 3, im.shape), 0, 255
            ).astype("uint8")
        labels["img"] = cv.imdecode(
            cv.imencode(
                ".jpg", im, [cv.IMWRITE_JPEG_QUALITY, int(np.random.randint(50, 91))]
            )[1],
            1,
        )
    return labels


def install_camera(trainer):
    ops = trainer.train_loader.dataset.transforms
    assert type(ops.transforms[-1]).__name__ == "Format"
    ops.insert(-1, camera_effect)
    print("Installed camera augmentation on training split")


def train(ver):
    from ultralytics import YOLO
    import torch

    torch.set_num_threads(3)
    cv.setNumThreads(1)
    assert not (RUN / ver).exists(), "Choose a new run name to preserve weights"
    fine = ver == "v44"
    model = (
        YOLO(RUN / "v42/weights/best.pt")
        if fine
        else YOLO("yolo26n.yaml").load("models/yolo26n-seg.pt")
    )
    aug = ver in ("v42", "v43", "v44")
    if fine:
        config(ver, ["real"])
        model.add_callback("on_train_start", install_camera)
    model.train(
        data=str(ROOT / f"{ver}.yaml"),
        project=str(RUN),
        name=ver,
        epochs=15,
        imgsz=640 if fine else 448,
        batch=10 if fine else 12,
        workers=0,
        cache="ram",
        device=0,
        amp=False,
        plots=False,
        optimizer="AdamW",
        lr0=0.00045 if fine else 0.0015,
        lrf=0.1,
        warmup_epochs=1,
        freeze=5 if fine else 10,
        seed=42,
        mosaic=0,
        close_mosaic=0,
        fliplr=0.5 if aug else 0,
        scale=0.22 if aug else 0,
        translate=0.06 if aug else 0,
        degrees=10 if aug else 0,
        hsv_h=0,
        hsv_s=0.12 if aug else 0,
        hsv_v=0.24 if aug else 0,
        verbose=False,
    )


if __name__ == "__main__":
    if sys.argv[1] == "base":
        baseline()
    else:
        train(sys.argv[1])
