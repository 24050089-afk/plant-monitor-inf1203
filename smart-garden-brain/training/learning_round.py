"""Train a candidate and compare it with the live model on held-out camera images."""

import argparse
import json
from pathlib import Path
import sys

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from plant_monitor.learning_dataset import build_snapshot, build_smoke_snapshot
from run import HERE, LEARNING_UI, load_config


def scores(metrics):
    return {"mask_map50_95": round(float(metrics.seg.map), 4),
            "mask_map50": round(float(metrics.seg.map50), 4),
            "box_map50_95": round(float(metrics.box.map), 4),
            "box_map50": round(float(metrics.box.map50), 4)}


def main():
    parser = argparse.ArgumentParser(description="Human-reviewed chili model learning round")
    parser.add_argument("--epochs", type=int, default=15)
    parser.add_argument("--imgsz", type=int, default=512)
    parser.add_argument("--batch", type=int, default=4)
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--base-train-limit", type=int)
    parser.add_argument("--report-to", type=Path)
    parser.add_argument("--weights", type=Path)
    parser.add_argument("--base-only", action="store_true")
    args = parser.parse_args()
    if args.epochs < 1 or args.imgsz < 320 or args.imgsz % 32 or args.batch < 1 or args.workers < 0:
        parser.error("epochs, imgsz và batch phải dương; imgsz là bội số 32; workers không âm")
    settings, _ = load_config(HERE / "config.json")
    weights = str(args.weights.resolve()) if args.weights else settings.get("yolo_weights")
    if not weights:
        parser.error("config.json chưa có yolo_weights")

    from ultralytics import YOLO
    import torch
    device = "0" if torch.cuda.is_available() else "cpu"
    base = HERE / "datasets/ot_seg_v3_diseased"
    try:
        if args.base_only:
            snapshot, audit = build_smoke_snapshot(base, LEARNING_UI / "data" / "rounds")
        else:
            snapshot, audit = build_snapshot(LEARNING_UI / "data", base, LEARNING_UI / "data" / "rounds",
                                            base_train_limit=args.base_train_limit)
    except ValueError as exc:
        parser.error(str(exc))
    data = snapshot / "data.yaml"
    print(f"Bộ ảnh đã duyệt: {audit['approved_train_images']} train; {audit['approved_test_images']} test")
    print(f"Thiết bị train: {device}; ảnh kiểm tra từ phiên {audit['holdout_session']}")
    options = dict(data=str(data), device=device, imgsz=args.imgsz, batch=args.batch, workers=args.workers)
    validation = dict(options, split="test", project=str(snapshot / "validation"))
    baseline_score = scores(YOLO(weights).val(**validation, name="baseline"))
    model = YOLO(weights)
    model.train(**options, epochs=args.epochs, project=str(snapshot / "training"), name="candidate", exist_ok=False)
    best = Path(model.trainer.save_dir) / "weights" / "best.pt"
    if not best.is_file():
        raise RuntimeError("Không tìm thấy best.pt sau khi huấn luyện")
    candidate_score = scores(YOLO(str(best)).val(**validation, name="candidate"))
    report = {"snapshot": str(snapshot), "baseline_weights": weights, "candidate_weights": str(best),
              "mode": "smoke" if args.base_only else "camera",
              "device": device, "epochs": args.epochs, "imgsz": args.imgsz,
              "holdout_images": audit["approved_test_images"],
              "base_train_images": audit["base_train_images"],
              "baseline": baseline_score, "candidate": candidate_score,
              "mask_map_delta": round(candidate_score["mask_map50_95"] - baseline_score["mask_map50_95"], 4),
              "deployed": False}
    summary = json.dumps(report, ensure_ascii=False, indent=2)
    (snapshot / "comparison.json").write_text(summary + "\n", encoding="utf-8")
    if args.report_to:
        args.report_to.parent.mkdir(parents=True, exist_ok=True)
        temporary = args.report_to.with_suffix(".json.tmp")
        temporary.write_text(summary + "\n", encoding="utf-8")
        temporary.replace(args.report_to)
    print(summary)
    print("Mô hình đang chạy chưa đổi. Xem comparison.json và kiểm tra ảnh thực trước khi cập nhật config.json.")


if __name__ == "__main__":
    main()
