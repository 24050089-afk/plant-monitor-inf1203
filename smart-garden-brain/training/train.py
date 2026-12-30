"""Train and evaluate a local YOLO instance-segmentation model."""

import argparse
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description="Train chili YOLO segmentation")
    parser.add_argument("--data", required=True, help="Prepared data.yaml")
    parser.add_argument("--weights", required=True, help="Local segmentation .pt weights")
    parser.add_argument("--epochs", type=int, default=80)
    parser.add_argument("--imgsz", type=int, default=640)
    parser.add_argument("--device", default="cpu")
    parser.add_argument("--batch", type=int, default=2)
    parser.add_argument("--workers", type=int, default=0)
    parser.add_argument("--cache", choices=("none", "disk", "ram"), default="none")
    parser.add_argument("--project", default="runs/segment")
    args = parser.parse_args()
    data, weights = Path(args.data).resolve(), Path(args.weights).resolve()
    if not data.is_file() or not weights.is_file() or weights.suffix.lower() != ".pt":
        parser.error("Cần data.yaml và file weights segmentation .pt có sẵn trên máy")
    if args.epochs < 1 or args.imgsz < 64 or args.batch < 1 or args.workers < 0:
        parser.error("epochs, imgsz, batch phải dương; workers không được âm")
    from ultralytics import YOLO
    model = YOLO(str(weights))
    if model.task != "segment":
        parser.error("Weights phải là mô hình instance segmentation")
    # Ultralytics prefixes relative project names with runs/segment.
    project = Path(args.project)
    if project.parts[:1] == ("runs",):
        project = project.resolve()
    model.train(data=str(data), epochs=args.epochs, imgsz=args.imgsz, batch=args.batch,
                workers=args.workers, cache=False if args.cache == "none" else args.cache,
                device=args.device, project=str(project),
                name="chili_seg", exist_ok=False)
    best = Path(model.trainer.save_dir) / "weights" / "best.pt"
    if not best.is_file():
        raise RuntimeError("Không tìm thấy best.pt sau khi train")
    metrics = YOLO(str(best)).val(data=str(data), device=args.device, imgsz=args.imgsz,
                                   batch=args.batch, workers=args.workers)
    print(f"best.pt: {best}")
    print(f"Val mask mAP50-95: {metrics.seg.map:.4f}; box mAP50-95: {metrics.box.map:.4f}")


if __name__ == "__main__":
    main()
