import csv
import sys
import tempfile
import random
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from training.prepare_dataset import prepare, choose_split
from training.prepare_roboflow_ot import read_split


class DatasetTests(unittest.TestCase):
    def test_generated_splits_never_share_plants_and_cover_every_class(self):
        for seed in range(100):
            rng = random.Random(seed)
            entries = [(None, f"plant{i}", None, {0, 1, 2}) for i in range(rng.randint(2, 40))]
            val = choose_split(entries, rng.uniform(.1, .9), seed)
            train = {row[1] for row in entries} - val
            self.assertTrue(train and val)
            self.assertFalse(train & val)
            for plants in (train, val):
                self.assertEqual(set().union(*(row[3] for row in entries if row[1] in plants)), {0, 1, 2})
            entries[0][3].add(3)
            with self.assertRaises(ValueError):
                choose_split(entries, .2, seed)

    def test_shared_reader_remaps_polygons_preserves_bbox_exclusion_and_rejects_orphans(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "train/images").mkdir(parents=True)
            labels = root / "train/labels"
            labels.mkdir()
            (root / "train/images/fruit.jpg").write_bytes(b"not decoded in label-only mode")
            label = labels / "fruit.txt"
            label.write_text("0 .1 .1 .2 .1 .2 .2\n0 .5 .5 .2 .2\n", encoding="utf-8")
            rows = list(read_split(root, "train", ["chili_ripe"]))
            self.assertEqual(rows[0][1], ["3 .1 .1 .2 .1 .2 .2", None])
            with self.assertRaisesRegex(ValueError, "Ảnh không đọc được"):
                list(read_split(root, "train", ["chili_ripe"], verify_images=True))
            (labels / "orphan.txt").write_text("", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Ảnh và nhãn không khớp"):
                list(read_split(root, "train", ["chili_ripe"]))

    def test_remap_and_plant_split(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "source"
            (source / "images").mkdir(parents=True)
            (source / "labels").mkdir()
            (source / "data.yaml").write_text("names:\n  0: diseased\n  5: chili_flower\n", encoding="utf-8")
            groups = root / "groups.csv"
            with groups.open("w", encoding="utf-8", newline="") as file:
                writer = csv.writer(file)
                writer.writerow(("image_stem", "plant_id"))
                for index in range(4):
                    stem = f"image{index}"
                    writer.writerow((stem, f"plant{index // 2}"))
                    (source / "images" / (stem + ".png")).write_bytes(b"image")
                    (source / "labels" / (stem + ".txt")).write_text(
                        "0 0.1 0.1 0.2 0.1 0.2 0.2\n5 0.3 0.3 0.4 0.3 0.4 0.4\n", encoding="utf-8")
            output = root / "prepared"
            counts = prepare(source, groups, output)
            self.assertEqual(sum(map(sum, (map(int, plants.values()) for plants in counts.values()))), 4)
            self.assertIn("0: diseased", (output / "data.yaml").read_text(encoding="utf-8"))
            self.assertIn("1: chili_flower", (output / "data.yaml").read_text(encoding="utf-8"))
            for label in (output / "labels").rglob("*.txt"):
                self.assertTrue(label.read_text(encoding="utf-8").startswith("0 "))

    def test_rejects_empty_export(self):
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp) / "source"
            (source / "images").mkdir(parents=True)
            (source / "data.yaml").write_text("names:\n", encoding="utf-8")
            groups = Path(temp) / "groups.csv"
            groups.write_text("image_stem,plant_id\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Chưa có ảnh"):
                prepare(source, groups, Path(temp) / "out")


if __name__ == "__main__":
    unittest.main()
