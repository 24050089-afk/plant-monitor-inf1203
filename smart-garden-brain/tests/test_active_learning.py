import sys
import random
from itertools import combinations
import tempfile
import unittest
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from plant_monitor.active_learning import CLASSES, LearningStore
from plant_monitor.learning_dataset import build_smoke_snapshot, build_snapshot, plan_split, validate_base_classes


MASK = {"label": "chili_ripe", "points": [[2, 2], [20, 2], [20, 20], [2, 20]],
        "confidence": 0.57}


class LearningFlowTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.store = LearningStore(self.root / "learning", auto_interval_s=30)
        self.frame = np.zeros((32, 32, 3), dtype=np.uint8)

    def test_missing_original_cannot_be_approved_but_can_be_recovered(self):
        item = self.store.capture(self.frame, [MASK], "cam")
        key = item["id"]
        path = self.store.image_path(key)
        contents = path.read_bytes()
        path.unlink()
        self.assertTrue(self.store.summary()["items"][0]["missing_image"])
        with self.assertRaises(FileNotFoundError):
            self.store.review(key, "approved", [MASK])
        self.assertEqual(self.store.read(key), item)
        self.store.review(key, "rejected", [])
        path.write_bytes(contents)
        self.store.review(key, "approved", [MASK])
        self.assertFalse(self.store.summary()["items"][0].get("missing_image"))

    def test_queue_projection_matches_disk_after_random_writes(self):
        rng = random.Random(8249)
        self.store.max_pending = 3
        self.store.auto_interval_s = 0
        keys = []
        for i in range(40):
            if not keys or rng.random() < .4:
                item = self.store.capture(self.frame, [MASK], str(i))
                keys.append(item["id"])
            else:
                key = rng.choice(keys)
                item = self.store.review(key, rng.choice(("pending", "approved", "rejected")), [MASK])
            item["masks"][0]["points"].clear()
            summary = self.store.summary()
            disk = [self.store.read(k) for k in sorted(keys, reverse=True)]
            self.assertEqual(self.store.records(), disk)
            self.assertEqual([r["id"] for r in summary["items"]], [r["id"] for r in disk])
            for status in ("pending", "approved", "rejected"):
                self.assertEqual(summary["counts"][status], sum(r["status"] == status for r in disk))
            if summary["counts"]["pending"] >= 3:
                self.assertIsNone(self.store.capture(self.frame, [], f"auto{i}", automatic=True))
            summary["items"][0]["status"] = "tampered"
            self.assertEqual(self.store.summary()["items"][0]["status"], disk[0]["status"])

    def test_holdout_is_latest_approved_session_under_permutations(self):
        for seed in range(80):
            rng = random.Random(seed)
            sessions = range(rng.randint(2, 8))
            rows = [dict(status="approved", session_id=s, captured_at=s*100+i)
                    for s in sessions for i in range(rng.randint(5, 15))]
            rows += [dict(status=s, session_id=99, captured_at=999) for s in ("pending", "rejected")]
            rng.shuffle(rows)
            train, test, order = plan_split(rows)
            self.assertEqual(order, list(sessions))
            self.assertEqual({r["session_id"] for r in test}, {max(sessions)})
            self.assertTrue(all(r["session_id"] < max(sessions) for r in train))
            self.assertCountEqual(train + test, [r for r in rows if r["status"] == "approved"])

    def test_yaml_rejects_wrong_counts_prefixes_and_class_permutations(self):
        names = [f"  {i}: {name}" for i, name in enumerate(CLASSES)]
        correct = "nc: 6\nnames:\n" + "\n".join(names) + "\n"
        invalid = [correct.replace("nc: 6", "nc: 60"), correct + names[0] + "\n"]
        invalid.extend(correct.replace(name, name + "_extra") for name in names)
        for a, b in combinations(CLASSES, 2):
            invalid.append(correct.replace(a, "TEMP").replace(b, a).replace("TEMP", b))
        for text in invalid:
            (self.root / "data.yaml").write_text(text, encoding="utf-8")
            with self.subTest(text=text), self.assertRaises(ValueError):
                validate_base_classes(self.root)

    def test_smoke_never_writes_to_base_or_uses_camera(self):
        base = self.root / "base"
        for split in ("train", "valid", "test"):
            images = base / split / "images"
            labels = base / split / "labels"
            images.mkdir(parents=True)
            labels.mkdir()
            (images / "one.jpg").write_bytes(b"original")
            (labels / "one.txt").touch()
        names = "".join(f"  {i}: {label}\n" for i, label in enumerate(CLASSES))
        (base / "data.yaml").write_text(f"nc: 6\nnames:\n{names}", encoding="utf-8")
        snapshot, audit = build_smoke_snapshot(base, self.root / "rounds")
        validate_base_classes(snapshot)
        self.assertEqual(audit["approved_train_images"], 0)
        for split in ("train", "valid", "test"):
            paths = (snapshot / f"{split}.txt").read_text(encoding="utf-8").splitlines()
            self.assertEqual(paths, [(base / split / "images/one.jpg").resolve().as_posix()])
            self.assertEqual(Path(paths[0]).read_bytes(), b"original")
            self.assertEqual((base / split / "labels/one.txt").read_bytes(), b"")

    def test_capture_review_and_duplicate_limit(self):
        item = self.store.capture(self.frame, [MASK], "camera A", automatic=True)
        self.assertIsNotNone(item)
        self.assertIsNone(self.store.capture(self.frame, [MASK], "camera A", automatic=True))
        self.assertEqual(self.store.summary()["counts"]["pending"], 1)
        self.store.review(item["id"], "approved", [{**MASK, "label": "diseased"}], "goc A")
        self.assertEqual(self.store.read(item["id"])["masks"][0]["label"], "diseased")
        self.assertEqual(self.store.summary()["counts"]["approved"], 1)
        with self.assertRaises(ValueError):
            self.store.read("../escape")

    def test_snapshot_excludes_rejected_and_holds_out_latest_session(self):
        base = self.root / "base"
        base.mkdir()
        (base / "data.yaml").write_text(
            "nc: 6\nnames:\n  0: diseased\n  1: healthy\n  2: chili_unripe\n"
            "  3: chili_turning\n  4: chili_ripe\n  5: chili_flower\n", encoding="utf-8")
        for split in ("train", "valid"):
            image = base / split / "images" / "old.jpg"
            image.parent.mkdir(parents=True)
            self.assertTrue(cv2.imwrite(str(image), self.frame))
            label = base / split / "labels" / "old.txt"
            label.parent.mkdir(parents=True)
            label.write_text("", encoding="utf-8")
        for source in ("camera A", "camera B"):
            self.store.use_source(source)
            for _ in range(5):
                item = self.store.capture(self.frame, [MASK], source)
                self.store.review(item["id"], "approved", [MASK], source)
        rejected = self.store.capture(self.frame, [MASK], "camera B")
        self.store.review(rejected["id"], "rejected", [], "")
        snapshot, audit = build_snapshot(self.store.root, base, self.root / "rounds")
        self.assertEqual((audit["approved_train_images"], audit["approved_test_images"]), (5, 5))
        self.assertEqual(len((snapshot / "train.txt").read_text().splitlines()), 6)
        self.assertEqual(len((snapshot / "test.txt").read_text().splitlines()), 5)
        self.assertEqual(len((snapshot / "valid.txt").read_text().splitlines()), 1)
        self.assertTrue(all(row["id"] != rejected["id"] for row in audit["items"]))
        self.assertNotEqual(set(audit["train_sessions"]), {audit["holdout_session"]})
        label = next((snapshot / "test" / "labels").glob("*.txt")).read_text()
        self.assertTrue(label.startswith("4 "))
        self.assertEqual((base / "train" / "labels" / "old.txt").read_text(), "")
        try:
            from ultralytics.data.utils import check_det_dataset
        except ImportError:
            return
        checked = check_det_dataset(str(snapshot / "data.yaml"), autodownload=False)
        self.assertEqual(Path(checked["test"]), snapshot / "test.txt")


if __name__ == "__main__":
    unittest.main()
