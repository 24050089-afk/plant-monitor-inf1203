"""Combine the five-class v2 data with diseased-leaf polygons, with temporal holdouts."""

import argparse
import csv
import json
import re
from collections import Counter
from pathlib import Path


CLASSES = ("diseased", "healthy", "chili_unripe", "chili_turning", "chili_ripe", "chili_flower")
SPLITS = ("train", "valid", "test")
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}


def disease_split(stem, minutes):
    """Use nonadjacent time blocks; hold all ezgif frames for a second-source test."""
    if stem.startswith("ezgif-frame-"):
        return "test", "ezgif"
    match = re.match(r"^(\d{13})_", stem)
    if not match:
        raise ValueError(f"Không nhận ra nhóm ảnh bệnh: {stem}")
    minute = int(match.group(1)) // 60000
    if minute not in minutes:
        raise ValueError(f"Mốc thời gian bệnh mới: {stem}")
    index = minutes.index(minute)
    if index < 6:
        return "train", str(minute)
    if index == 7:
        return "valid", str(minute)
    if index >= 9:
        return "test", str(minute)
    return None, str(minute)  # One minute gap on each side of validation.


def polygons(path, expected_class, new_class, allow_bbox=False):
    kept, bbox = [], 0
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        words = line.split()
        try:
            label = int(words[0])
        except (IndexError, ValueError) as exc:
            raise ValueError(f"Nhãn hỏng: {path}:{number}") from exc
        if label != expected_class:
            raise ValueError(f"Lớp sai: {path}:{number} ({label})")
        if allow_bbox and len(words) == 5:
            if any(not 0 <= float(x) <= 1 for x in words[1:]):
                raise ValueError(f"Hộp bao không hợp lệ: {path}:{number}")
            bbox += 1
            continue
        kept.append(polygons_row(words, new_class, path, number))
    return kept, bbox


def prepare(base, disease, output):
    base, disease, output = (Path(p).resolve() for p in (base, disease, output))
    if output.exists():
        raise FileExistsError(f"Đầu ra đã tồn tại: {output}")
    base_yaml = (base / "data.yaml").read_text(encoding="utf-8")
    for old_id, name in enumerate(CLASSES[1:]):
        if not re.search(rf"(?m)^\s*{old_id}:\s*{name}\s*$", base_yaml):
            raise ValueError(f"Bộ v2 không có lớp {old_id}: {name}")
    disease_yaml = (disease / "data.yaml").read_text(encoding="utf-8")
    if not re.search(r"(?m)^nc:\s*1\s*$", disease_yaml) or "names: ['diseased']" not in disease_yaml:
        raise ValueError("Bộ bệnh phải có đúng một lớp diseased")

    disease_images = [(split, image) for split in SPLITS
                      for image in sorted((disease / split / "images").iterdir())
                      if image.suffix.lower() in IMAGE_EXTENSIONS]
    minutes = sorted({int(image.stem.split("_", 1)[0]) // 60000 for _, image in disease_images
                      if re.match(r"^\d{13}_", image.stem)})
    if len(minutes) != 11:
        raise ValueError(f"Dự kiến 11 nhóm phút bệnh, hiện có {len(minutes)}; cần kiểm tra lại chia tập")

    entries = []
    counts = {split: Counter() for split in SPLITS}
    excluded = Counter()
    for split in SPLITS:
        for image in sorted((base / split / "images").iterdir()):
            if image.suffix.lower() not in IMAGE_EXTENSIONS:
                continue
            label = base / split / "labels" / (image.stem + ".txt")
            if not label.is_file():
                raise ValueError(f"Thiếu nhãn v2: {image}")
            lines = []
            for number, row in enumerate(label.read_text(encoding="utf-8").splitlines(), 1):
                words = row.split()
                try:
                    old_id = int(words[0])
                except (IndexError, ValueError) as exc:
                    raise ValueError(f"Nhãn v2 hỏng: {label}:{number}") from exc
                if old_id not in range(5):
                    raise ValueError(f"Lớp v2 ngoài 0..4: {label}:{number}")
                lines.append(polygons_row(words, old_id + 1, label, number))
                counts[split][CLASSES[old_id + 1]] += 1
            entries.append((split, "v2", split, image, "v2__" + image.stem, lines, "existing"))

    for source_split, image in disease_images:
        split, group = disease_split(image.stem, minutes)
        if split is None:
            excluded["temporal_gap_images"] += 1
            continue
        label = disease / source_split / "labels" / (image.stem + ".txt")
        if not label.is_file():
            raise ValueError(f"Thiếu nhãn bệnh: {image}")
        lines, bbox = polygons(label, 0, 0, allow_bbox=True)
        excluded["bbox_rows"] += bbox
        if not lines:
            excluded["images_without_polygon"] += 1
            continue
        counts[split]["diseased"] += len(lines)
        entries.append((split, "diseased", source_split, image, "disease__" + image.stem, lines, group))

    if any(counts[split]["diseased"] == 0 for split in SPLITS):
        raise ValueError("Cần polygon diseased ở cả train, valid và test")
    for split in SPLITS:
        (output / split / "images").mkdir(parents=True)
        (output / split / "labels").mkdir(parents=True)
    with (output / "manifest.csv").open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(("split", "source", "source_split", "source_image", "prepared_image", "group"))
        for split, source, source_split, image, stem, lines, group in entries:
            target = output / split / "images" / (stem + image.suffix.lower())
            target.hardlink_to(image)
            (output / split / "labels" / (stem + ".txt")).write_text("\n".join(lines) + "\n", encoding="utf-8")
            writer.writerow((split, source, source_split, image.name, target.name, group))
    yaml = [f"path: {output.as_posix()}", "train: train/images", "val: valid/images", "test: test/images", "nc: 6", "names:"]
    yaml.extend(f"  {index}: {name}" for index, name in enumerate(CLASSES))
    (output / "data.yaml").write_text("\n".join(yaml) + "\n", encoding="utf-8")
    audit = {"images_by_split": dict(Counter(split for split, *_ in entries)),
             "objects_by_split": {split: dict(counts[split]) for split in SPLITS},
             "excluded": dict(excluded),
             "disease_minutes": minutes,
             "split_policy": "Disease train: first 6 minute groups; gap; valid: next group; gap; test: last 2 groups plus all ezgif frames. Existing v2 splits retained.",
             "limitation": "Disease frames mostly share one recording/plant. Temporal separation and ezgif holdout do not prove generalization to new plants. v2 test influenced earlier weight selection."}
    (output / "audit.json").write_text(json.dumps(audit, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return audit


def polygons_row(words, new_class, path, number):
    try:
        coords = [float(value) for value in words[1:]]
    except ValueError as exc:
        raise ValueError(f"Nhãn hỏng: {path}:{number}") from exc
    if len(coords) < 6 or len(coords) % 2 or any(not 0 <= x <= 1 for x in coords):
        raise ValueError(f"Polygon không hợp lệ: {path}:{number}")
    return f"{new_class} {' '.join(words[1:])}"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Prepare six-class plant segmentation data")
    parser.add_argument("--base", default="datasets/ot_seg_v2")
    parser.add_argument("--disease", default="../Docx/labenh.v1i.yolov8")
    parser.add_argument("--output", default="datasets/ot_seg_v3_diseased")
    args = parser.parse_args()
    print(json.dumps(prepare(args.base, args.disease, args.output), ensure_ascii=False, indent=2))
