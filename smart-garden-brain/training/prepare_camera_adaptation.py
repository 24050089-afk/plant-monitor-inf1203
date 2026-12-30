"""Small, camera-specific rehearsal set for the visibly damaged center leaf."""

import json
import random
import sys
from pathlib import Path

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from plant_monitor.learning_dataset import validate_base_classes, write_data_yaml

BASE_POLYGON = [
    (397, 171), (424, 179), (449, 197), (463, 220), (471, 253),
    (472, 286), (462, 320), (451, 349), (438, 340), (423, 322),
    (408, 303), (388, 287), (374, 266), (365, 237), (363, 211),
    (372, 187),
]

# These images show one plant in one camera position. The offsets follow the leaf's
# small movements; the blurred 09:29 frame has its own outline.
TRAIN = {
    "20261216T092159Z-84ed0ad3": (0, 0),
    "20261216T092229Z-e0a6809f": (0, 2),
    "20261216T092629Z-76c62bc2": (0, 2),
    "20261216T092734Z-db49fc1f": (0, 0),
    "20261216T092804Z-714f2ccf": (0, 0),
    "20261216T092834Z-53c2aa5f": (2, 2),
    "20261216T093035Z-049805bf": (0, 0),
    "20261216T093235Z-67985a3e": (0, 0),
}
HOLDOUT = (
    "20261216T093506Z-78ee0838",
    "20261216T093536Z-17596c6d",
    "20261216T093637Z-a0ec6cc9",
)


def label(points):
    if any(not 0 <= x < 640 or not 0 <= y < 480 for x, y in points):
        raise ValueError("Polygon outside 640x480 image")
    return "0 " + " ".join(f"{x / 640:.6f} {y / 480:.6f}" for x, y in points) + "\n"


def prepare(base, camera_images, output):
    base, camera_images, output = (Path(path).resolve() for path in (base, camera_images, output))
    if output.exists():
        raise FileExistsError(output)
    validate_base_classes(base)
    base_train = sorted((base / "train" / "images").glob("*.jpg"))
    if len(base_train) < 800:
        raise ValueError("Not enough base training images")
    selected_base = random.Random(42).sample(base_train, 800)
    train_paths = [str(path.resolve()).replace("\\", "/") for path in selected_base]
    annotations = []
    for split, ids in (("train", TRAIN), ("holdout", HOLDOUT)):
        for item_id in ids:
            source = camera_images / f"{item_id}.jpg"
            if not source.is_file():
                raise FileNotFoundError(source)
            target = output / split / "images" / source.name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.hardlink_to(source)
            points = [(x + TRAIN[item_id][0], y + TRAIN[item_id][1]) for x, y in BASE_POLYGON] if split == "train" else BASE_POLYGON
            label_path = output / split / "labels" / f"{item_id}.txt"
            label_path.parent.mkdir(parents=True, exist_ok=True)
            label_path.write_text(label(points), encoding="utf-8")
            annotations.append({"id": item_id, "split": split, "polygon": points})
            if split == "train":
                train_paths.extend([str(target.resolve()).replace("\\", "/")] * 20)
    for name, paths in (("train.txt", train_paths),
                        ("val.txt", [str(p.resolve()).replace("\\", "/") for p in sorted((base / "valid" / "images").glob("*.jpg"))]),
                        ("test.txt", [str(p.resolve()).replace("\\", "/") for p in sorted((base / "test" / "images").glob("*.jpg"))])):
        (output / name).write_text("\n".join(paths) + "\n", encoding="utf-8")
    write_data_yaml(output, "val.txt")
    audit = {"base_train_sample": len(selected_base), "camera_train_unique": len(TRAIN),
             "camera_train_repeats": 20, "camera_holdout": len(HOLDOUT),
             "note": "Approximate hand-drawn masks for one damaged leaf; near-time holdout is not independent plant validation.",
             "annotations": annotations}
    (output / "audit.json").write_text(json.dumps(audit, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return audit


if __name__ == "__main__":
    print(json.dumps(prepare("datasets/ot_seg_v3_diseased", "../smart-garden-tester/data/images",
                             "datasets/camera_adaptation_v1"), ensure_ascii=False, indent=2))
