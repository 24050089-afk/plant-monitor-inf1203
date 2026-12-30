"""Build an immutable YOLO snapshot from human-approved camera images."""

import json
import random
import shutil
from contextlib import contextmanager
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from plant_monitor.active_learning import CLASSES, LearningStore


def _base_images(base, split):
    images = sorted((base / split / "images").glob("*"))
    images = [p.resolve() for p in images if p.suffix.lower() in (".jpg", ".jpeg", ".png")]
    if not images or any(not (base / split / "labels" / (p.stem + ".txt")).is_file() for p in images):
        raise ValueError(f"Bộ dữ liệu gốc thiếu ảnh hoặc nhãn ở {split}")
    return images


def validate_base_classes(base):
    # Match the flat mapping emitted by the dataset builders, including duplicate IDs.
    lines = (base / "data.yaml").read_text(encoding="utf-8-sig").splitlines()
    fields = [line.partition("#")[0].strip() for line in lines]
    schema = [s for s in fields if s.startswith(("nc:", "names:")) or s[:1].isdigit()]
    if schema != [f"nc: {len(CLASSES)}", "names:", *(f"{i}: {name}" for i, name in enumerate(CLASSES))]:
        raise ValueError("Thứ tự 6 lớp của bộ dữ liệu gốc không khớp mô hình hiện tại")


def write_data_yaml(snapshot, validation="valid.txt"):
    data_yaml = f"path: {snapshot.as_posix()}\ntrain: train.txt\nval: {validation}\ntest: test.txt\nnc: {len(CLASSES)}\nnames:\n"
    data_yaml += "".join(f"  {i}: {name}\n" for i, name in enumerate(CLASSES))
    (snapshot / "data.yaml").write_text(data_yaml, encoding="utf-8")


def _yolo_lines(record):
    width, height = record["width"], record["height"]
    masks = LearningStore.validate_masks(record["masks"], width, height)
    lines = []
    for mask in masks:
        coordinates = " ".join(f"{x / width:.6f} {y / height:.6f}" for x, y in mask["points"])
        lines.append(f"{CLASSES.index(mask['label'])} {coordinates}")
    return "\n".join(lines) + ("\n" if lines else "")


def plan_split(records):
    groups = defaultdict(list)
    for record in records:
        if record["status"] == "approved":
            groups[record["session_id"]].append(record)
    if len(groups) < 2:
        raise ValueError("Cần ảnh đã duyệt từ ít nhất 2 phiên chụp khác nhau để giữ riêng ảnh kiểm tra")
    ordered = sorted(groups, key=lambda key: max(r["captured_at"] for r in groups[key]))
    test_records = groups[ordered[-1]]
    train_records = [r for key in ordered[:-1] for r in groups[key]]
    if len(train_records) < 5 or len(test_records) < 5:
        raise ValueError("Cần ít nhất 5 ảnh đã duyệt trong phiên train và 5 ảnh ở phiên kiểm tra")
    return train_records, test_records, ordered


@contextmanager
def _snapshot(rounds_root):
    name = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid4().hex[:6]
    snapshot = Path(rounds_root).resolve() / name
    snapshot.mkdir(parents=True)
    try:
        yield snapshot
    except Exception:
        shutil.rmtree(snapshot)
        raise


def _finish(snapshot, paths, audit):
    for split, images in paths.items():
        (snapshot / f"{split}.txt").write_text("".join(p.as_posix() + "\n" for p in images), encoding="utf-8")
    write_data_yaml(snapshot)
    (snapshot / "audit.json").write_text(json.dumps(audit, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return snapshot, audit


def build_snapshot(learning_root, base_root, rounds_root, base_train_limit=None):
    store = LearningStore(learning_root)
    train_records, test_records, ordered = plan_split(store.records())

    base = Path(base_root).resolve()
    validate_base_classes(base)
    base_train = _base_images(base, "train")
    base_valid = _base_images(base, "valid")
    if base_train_limit is not None:
        if type(base_train_limit) is not int or base_train_limit < 1:
            raise ValueError("Giới hạn ảnh gốc phải là số dương")
        base_train = sorted(random.Random(42).sample(base_train, min(base_train_limit, len(base_train))))
    with _snapshot(rounds_root) as snapshot:
        manifest = []
        new_paths = {"train": [], "test": []}
        for split, records in (("train", train_records), ("test", test_records)):
            images = snapshot / split / "images"
            labels = snapshot / split / "labels"
            images.mkdir(parents=True)
            labels.mkdir(parents=True)
            for record in records:
                source = store.image_path(record["id"])
                if not source.is_file():
                    raise ValueError(f"Thiếu ảnh gốc: {record['id']}")
                label_text = _yolo_lines(record)
                target = images / source.name
                shutil.copy2(source, target)
                (labels / (source.stem + ".txt")).write_text(label_text, encoding="utf-8")
                new_paths[split].append(target.resolve())
                manifest.append({"id": record["id"], "split": split,
                                 "session_id": record["session_id"], "context": record["context"],
                                 "model_id_at_capture": record["model_id"],
                                 "mask_count": len(record["masks"])})
        counts = Counter(m["label"] for r in train_records + test_records for m in r["masks"])
        audit = {"created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                 "base_dataset": str(base), "base_train_images": len(base_train),
                 "base_train_limit": base_train_limit,
                 "base_valid_images": len(base_valid), "approved_train_images": len(train_records),
                 "approved_test_images": len(test_records), "holdout_session": ordered[-1],
                 "train_sessions": ordered[:-1], "approved_mask_counts": dict(counts),
                 "items": manifest}
        return _finish(snapshot, {"train": base_train + new_paths["train"], "valid": base_valid,
                                  "test": new_paths["test"]}, audit)


def build_smoke_snapshot(base_root, rounds_root):
    """Small fixed sample of the existing dataset for checking the web training path."""
    base = Path(base_root).resolve()
    validate_base_classes(base)
    rng = random.Random(42)
    paths = {}
    for split, size in (("train", 120), ("valid", 50), ("test", 50)):
        images = _base_images(base, split)
        paths[split] = sorted(rng.sample(images, min(size, len(images))))
    with _snapshot(rounds_root) as snapshot:
        audit = {"mode": "smoke", "base_dataset": str(base), "base_train_images": len(paths["train"]),
                 "base_valid_images": len(paths["valid"]), "approved_train_images": 0,
                 "approved_test_images": len(paths["test"]), "holdout_session": None,
                 "note": "Bộ test gốc đã được dùng khi chọn weights trước đây; chỉ kiểm tra đường chạy web."}
        return _finish(snapshot, paths, audit)
