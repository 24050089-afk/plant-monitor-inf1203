from fruit_v4 import install_camera, cv, Path, RUN
from ultralytics import YOLO
import torch

if __name__ == "__main__":
    cv.setNumThreads(1)
    torch.set_num_threads(3)
    out = Path("runs/fruit_v5").resolve()
    assert not (out / "reviewed").exists()
    model = YOLO(RUN / "v44/weights/best.pt")
    model.add_callback("on_train_start", install_camera)
    model.train(
        data=str(Path("datasets/fruit_v5/data.yaml").resolve()),
        project=str(out),
        name="reviewed",
        epochs=18,
        patience=9,
        imgsz=640,
        batch=10,
        workers=0,
        cache="ram",
        device=0,
        amp=False,
        plots=False,
        optimizer="AdamW",
        lr0=0.00035,
        lrf=0.08,
        warmup_epochs=1,
        freeze=5,
        seed=42,
        mosaic=0,
        close_mosaic=0,
        fliplr=0.5,
        scale=0.24,
        translate=0.06,
        degrees=8,
        hsv_h=0,
        hsv_s=0.09,
        hsv_v=0.23,
        verbose=False,
    )
