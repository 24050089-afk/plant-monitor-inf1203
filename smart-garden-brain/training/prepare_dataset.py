"""Validate LeafAnnotationStudio export and build a plant-separated YOLO-seg dataset."""

import argparse
import csv
import json
import random
import re
import shutil
from collections import Counter, defaultdict
from pathlib import Path


DATA_CLASSES = {
    0: "diseased", 1: "healthy", 2: "chili_unripe", 3: "chili_turning",
    4: "chili_ripe", 5: "chili_flower",
}
EXTENSIONS = {".jpg", ".jpeg", ".png", ".bmp", ".webp", ".tif", ".tiff"}


def read_groups(path):
    with Path(path).open(encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        if not {"image_stem", "plant_id"}.issubset(reader.fieldnames or []):
            raise ValueError("groups.csv cần cột image_stem,plant_id")
        groups = {}
        for row in reader:
            stem, plant = row["image_stem"].strip(), row["plant_id"].strip()
            if not stem or not plant or stem in groups:
                raise ValueError(f"Dòng groups.csv trống hoặc trùng tên ảnh: {stem}")
            groups[stem] = plant
        return groups


def read_export(source, groups):
    yaml = (source / "data.yaml").read_text(encoding="utf-8")
    names = {int(i): name for i, name in re.findall(r"(?m)^\s*(\d+):\s*([a-z_]+)\s*$", yaml)}
    for index, expected in DATA_CLASSES.items():
        if index in names and names[index] != expected:
            raise ValueError(f"ID {index} phải là {expected}, hiện là {names[index]}")
    entries = []
    images = sorted(p for p in (source / "images").iterdir() if p.suffix.lower() in EXTENSIONS)
    if len({p.stem.casefold() for p in images}) != len(images):
        raise ValueError("Có ảnh trùng tên gốc")
    for image in images:
        label_path = source / "labels" / (image.stem + ".txt")
        if not label_path.is_file():
            continue
        retained = []
        classes = set()
        for number, line in enumerate(label_path.read_text(encoding="utf-8").splitlines(), 1):
            words = line.split()
            try:
                old_id = int(words[0])
                points = [float(value) for value in words[1:]]
            except (IndexError, ValueError) as exc:
                raise ValueError(f"Nhãn hỏng: {label_path.name}:{number}") from exc
            if old_id not in names or len(points) < 6 or len(points) % 2 or any(not 0 <= v <= 1 for v in points):
                raise ValueError(f"Polygon/ID không hợp lệ: {label_path.name}:{number}")
            if old_id not in DATA_CLASSES:
                raise ValueError(f"Nhãn ngoài 6 lớp đang dùng: {label_path.name}:{number}")
            retained.append((old_id, words[1:]))
            classes.add(old_id)
        if retained:
            if image.stem not in groups:
                raise ValueError(f"Thiếu plant_id cho {image.name}")
            entries.append((image, groups[image.stem], retained, classes))
    if not entries:
        raise ValueError("Chưa có ảnh với mask thuộc 6 lớp đã xuất; chưa thể train")
    return entries


def choose_split(entries, fraction, seed):
    by_plant = defaultdict(set)
    for entry in entries:
        by_plant[entry[1]].update(entry[3])
    plants = sorted(by_plant)
    if len(plants) < 2:
        raise ValueError("Cần ảnh từ ít nhất hai cây để chia train/val theo cây")
    all_classes = set().union(*by_plant.values())
    if any(sum(label in classes for classes in by_plant.values()) < 2 for label in all_classes):
        raise ValueError("Mỗi lớp cần có ảnh ở ít nhất một cây train và một cây val; bổ sung dữ liệu trước khi train")
    rng = random.Random(seed)
    count = max(1, min(len(plants) - 1, round(len(plants) * fraction)))
    for _ in range(2000):
        sample = plants[:]
        rng.shuffle(sample)
        val = set(sample[:count])
        train_classes = set().union(*(by_plant[plant] for plant in sample[count:]))
        val_classes = set().union(*(by_plant[plant] for plant in val))
        if all_classes <= train_classes and all_classes <= val_classes:
            return val
    raise ValueError("Mỗi lớp cần có ảnh ở ít nhất một cây train và một cây val; bổ sung dữ liệu trước khi train")


def prepare(source, groups_path, output, fraction=0.2, seed=42):
    source, output = Path(source).resolve(), Path(output).resolve()
    if output.exists():
        raise FileExistsError(f"Thư mục đầu ra đã tồn tại: {output}")
    if not 0 < fraction < 1:
        raise ValueError("val_fraction phải trong (0,1)")
    entries = read_export(source, read_groups(groups_path))
    val_plants = choose_split(entries, fraction, seed)
    used_ids = sorted(set().union(*(entry[3] for entry in entries)))
    remap = {old: new for new, old in enumerate(used_ids)}
    counts = {"train": Counter(), "val": Counter()}
    for image, plant, labels, _ in entries:
        split = "val" if plant in val_plants else "train"
        image_dir = output / "images" / split
        label_dir = output / "labels" / split
        image_dir.mkdir(parents=True, exist_ok=True)
        label_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(image, image_dir / image.name)
        (label_dir / (image.stem + ".txt")).write_text(
            "\n".join(f"{remap[old]} {' '.join(coords)}" for old, coords in labels) + "\n", encoding="utf-8")
        counts[split][plant] += 1
    yaml = [f"path: {output.as_posix()}", "train: images/train", "val: images/val", "names:"]
    yaml.extend(f"  {remap[old]}: {DATA_CLASSES[old]}" for old in used_ids)
    (output / "data.yaml").write_text("\n".join(yaml) + "\n", encoding="utf-8")
    (output / "split.json").write_text(json.dumps({"seed": seed, "classes": [DATA_CLASSES[i] for i in used_ids],
        "plants": {split: dict(count) for split, count in counts.items()}}, ensure_ascii=False, indent=2), encoding="utf-8")
    return counts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Prepare a plant-separated chili YOLO-seg dataset")
    parser.add_argument("--source", default="../LeafAnnotationStudio/source")
    parser.add_argument("--groups", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--val-fraction", type=float, default=0.2)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    print(prepare(args.source, args.groups, args.output, args.val_fraction, args.seed))
