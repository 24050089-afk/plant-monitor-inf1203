"""Combine the three local Roboflow exports into a polygon-only YOLO dataset."""

import argparse
import ast
import csv
import json
import re
import shutil
from collections import Counter, defaultdict
from pathlib import Path

import cv2
import numpy as np


CLASSES = ("healthy", "chili_unripe", "chili_turning", "chili_ripe", "chili_flower")
SOURCES = ("La_Ot", "La_ot_bonus", "Trai_Ot")
SPLITS = ("train", "valid", "test")


def source_names(path):
    content = path.read_text(encoding="utf-8")
    match = re.search(r"(?m)^names:\s*(\[[^\n]*\])\s*$", content)
    if not match:
        raise ValueError(f"Không đọc được danh sách lớp: {path}")
    names = ast.literal_eval(match.group(1))
    if not isinstance(names, list) or not names or any(name not in CLASSES for name in names):
        raise ValueError(f"Lớp không hợp lệ: {path}")
    return names


def polygon_line(line, names, label_path, number):
    parts = line.split()
    try:
        old_id = int(parts[0])
        coords = [float(x) for x in parts[1:]]
    except (IndexError, ValueError) as exc:
        raise ValueError(f"Nhãn lỗi: {label_path}:{number}") from exc
    if not 0 <= old_id < len(names):
        raise ValueError(f"ID lớp lỗi: {label_path}:{number}")
    if len(coords) == 4:
        if not all(np.isfinite(coords)) or not all(0 <= x <= 1 for x in coords):
            raise ValueError(f"Tọa độ hộp bao lỗi: {label_path}:{number}")
        return None
    if len(coords) < 6 or len(coords) % 2 or not all(np.isfinite(coords)) or not all(0 <= x <= 1 for x in coords):
        raise ValueError(f"Polygon lỗi: {label_path}:{number}")
    points = np.asarray(coords).reshape(-1, 2)
    if len(np.unique(points, axis=0)) < 3:
        raise ValueError(f"Polygon thiếu ba điểm khác nhau: {label_path}:{number}")
    return f"{CLASSES.index(names[old_id])} " + " ".join(parts[1:])


def read_split(folder, split, names, verify_images=False):
    images = sorted((folder / split / "images").glob("*.jpg"))
    labels = {p.stem: p for p in (folder / split / "labels").glob("*.txt")}
    if {p.stem for p in images} != set(labels):
        raise ValueError(f"Ảnh và nhãn không khớp: {folder / split}")
    for image in images:
        if verify_images and cv2.imdecode(np.frombuffer(image.read_bytes(), dtype=np.uint8), cv2.IMREAD_UNCHANGED) is None:
            raise ValueError(f"Ảnh không đọc được: {image}")
        label = labels[image.stem]
        yield image, [polygon_line(line, names, label, i) for i, line in
                      enumerate(label.read_text(encoding="utf-8-sig").splitlines(), 1) if line.strip()]


def require_classes(counts):
    for split in SPLITS:
        missing = [name for i, name in enumerate(CLASSES) if counts[split][i] == 0]
        if missing:
            raise ValueError(f"{split} thiếu lớp: {', '.join(missing)}")


def write_yaml(output):
    yaml = [f"path: {output.as_posix()}", "train: train/images", "val: valid/images", "test: test/images", "nc: 5", "names:"]
    yaml.extend(f"  {i}: {name}" for i, name in enumerate(CLASSES))
    (output / "data.yaml").write_text("\n".join(yaml) + "\n", encoding="utf-8")


def prepare(root, output):
    root, output = Path(root).resolve(), Path(output).resolve()
    if output.exists():
        raise FileExistsError(f"Thư mục đầu ra đã tồn tại: {output}")
    if output == root or root in output.parents and output.name in SOURCES:
        raise ValueError("Đường dẫn đầu ra không hợp lệ")
    entries, excluded = [], []
    by_split = defaultdict(Counter)
    sequence = defaultdict(list)
    for source in SOURCES:
        folder = root / source
        names = source_names(folder / "data.yaml")
        for split in SPLITS:
            for image, lines in read_split(folder, split, names, verify_images=True):
                if any(line is None for line in lines):
                    excluded.append({"source": source, "split": split, "image": image.name, "reason": "contains_bbox"})
                    continue
                name = f"{source}__{image.stem}"
                entries.append((split, source, image, name, lines))
                by_split[split].update(int(line.split()[0]) for line in lines)
                base = re.sub(r"\.rf\.[0-9a-f]+$", "", image.stem)
                match = re.match(r"^(.*?)(\d+)(?:_jpg|_jpeg|_png)?$", base, re.I)
                if match:
                    sequence[(source, match.group(1))].append((split, int(match.group(2))))
    if not entries:
        raise ValueError("Không còn ảnh mask polygon để chuẩn bị")
    require_classes(by_split)
    nearby = []
    for (source, prefix), frames in sequence.items():
        frames.sort(key=lambda x: x[1])
        nearby.extend((source, prefix, a[1], b[1], a[0], b[0]) for a, b in zip(frames, frames[1:])
                      if a[0] != b[0] and b[1] - a[1] <= 2)
    output.mkdir(parents=True)
    for split in SPLITS:
        (output / split / "images").mkdir(parents=True)
        (output / split / "labels").mkdir(parents=True)
    with (output / "manifest.csv").open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(("split", "source", "original_image", "prepared_image"))
        for split, source, image, name, lines in entries:
            target = name + image.suffix.lower()
            shutil.copy2(image, output / split / "images" / target)
            (output / split / "labels" / (name + ".txt")).write_text("\n".join(lines) + "\n", encoding="utf-8")
            writer.writerow((split, source, image.name, target))
    write_yaml(output)
    report = {
        "source_root": str(root), "classes": list(CLASSES),
        "included_images": dict(Counter(split for split, *_ in entries)),
        "excluded_images_with_bbox": dict(Counter(row["source"] for row in excluded)),
        "objects_by_split": {split: {CLASSES[i]: by_split[split][i] for i in range(len(CLASSES))} for split in SPLITS},
        "nearby_frames_across_splits": len(nearby),
        "nearby_frame_examples": nearby[:10],
        "limitations": ["Không có plant_id; split gốc có khung liên tiếp giữa train/valid/test.",
                        "Chỉ là tập 5 lớp hiện có; ba lớp bệnh lá vẫn đang gán nhãn.",
                        "Ảnh có nhãn hộp bao bị loại toàn bộ, không biến hộp bao thành mask."],
    }
    (output / "audit.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    with (output / "excluded.csv").open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=("source", "split", "image", "reason"))
        writer.writeheader()
        writer.writerows(excluded)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Chuẩn bị tập YOLO segmentation 5 lớp từ ba bộ Ot")
    parser.add_argument("--root", default="../Docx/Ot")
    parser.add_argument("--output", default="datasets/ot_seg_v1")
    args = parser.parse_args()
    print(json.dumps(prepare(args.root, args.output), ensure_ascii=True, indent=2))
