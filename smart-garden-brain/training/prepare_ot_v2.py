"""Build a five-class segmentation dataset from the two new Roboflow exports."""

import argparse
import csv
import hashlib
import json
import re
import shutil
from collections import Counter
from pathlib import Path

from training.prepare_roboflow_ot import CLASSES, SPLITS, read_split, require_classes, source_names, write_yaml


def split_for_source(source_name):
    """Keep Roboflow variants of one fruit image in the same split."""
    score = int(hashlib.sha256(source_name.encode("utf-8")).hexdigest()[:8], 16) % 100
    return "train" if score < 80 else "valid" if score < 90 else "test"


def build(root, previous, output):
    root, previous, output = map(lambda p: Path(p).resolve(), (root, previous, output))
    if output.exists():
        raise FileExistsError(f"Thư mục đầu ra đã tồn tại: {output}")
    entries, excluded = [], Counter()
    classes_by_split = {split: Counter() for split in SPLITS}
    for folder_name, prefix in (("ot.v1-cay.yolov8", "cay"), ("ot.v1-ot.yolov8", "ot")):
        folder = root / folder_name
        names = source_names(folder / "data.yaml")
        for original_split in SPLITS:
            for image, lines in read_split(folder, original_split, names):
                if None in lines:
                    excluded[prefix] += 1
                    continue
                base = re.sub(r"\.rf\.[0-9a-f]+$", "", image.stem)
                split = split_for_source(base) if prefix == "ot" else original_split
                target = f"{prefix}__{image.stem}"
                entries.append((split, prefix, original_split, image, target, lines))
                classes_by_split[split].update(int(line.split()[0]) for line in lines)
    # The previous model has already seen all of v1; it may supplement training,
    # but its old validation and test images cannot measure the new model.
    for original_split in SPLITS:
        for image in sorted((previous / original_split / "images").glob("*.jpg")):
            label = previous / original_split / "labels" / (image.stem + ".txt")
            if not label.is_file():
                raise ValueError(f"Thiếu nhãn v1: {image}")
            lines = label.read_text(encoding="utf-8").splitlines()
            entries.append(("train", "v1", original_split, image, f"v1__{image.stem}", lines))
            classes_by_split["train"].update(int(line.split()[0]) for line in lines)
    require_classes(classes_by_split)
    for split in SPLITS:
        (output / split / "images").mkdir(parents=True, exist_ok=False)
        (output / split / "labels").mkdir(parents=True, exist_ok=False)
    with (output / "manifest.csv").open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(("split", "source", "original_split", "original_image", "prepared_image"))
        for split, prefix, original_split, image, target, lines in entries:
            shutil.copy2(image, output / split / "images" / (target + ".jpg"))
            (output / split / "labels" / (target + ".txt")).write_text("\n".join(lines) + "\n", encoding="utf-8")
            writer.writerow((split, prefix, original_split, image.name, target + ".jpg"))
    write_yaml(output)
    audit = {"images_by_split": dict(Counter(split for split, *_ in entries)),
             "excluded_images_with_bbox": dict(excluded),
             "objects_by_split": {split: {CLASSES[i]: classes_by_split[split][i] for i in range(len(CLASSES))} for split in SPLITS},
             "split_policy": "Fruit variants grouped by source name; leaf splits retained; v1 images train only.",
             "limitation": "Plant/video IDs are unavailable; nearby leaf frames may cross splits."}
    (output / "audit.json").write_text(json.dumps(audit, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return audit


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Prepare v2 chili segmentation data")
    parser.add_argument("--root", default="../Docx")
    parser.add_argument("--previous", default="datasets/ot_seg_v1")
    parser.add_argument("--output", default="datasets/ot_seg_v2")
    args = parser.parse_args()
    print(json.dumps(build(args.root, args.previous, args.output), ensure_ascii=False, indent=2))
