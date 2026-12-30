import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from training.prepare_disease_v3 import disease_split, polygons, polygons_row


class DiseasePreparationTests(unittest.TestCase):
    def test_temporal_holdout_and_second_source(self):
        minutes = list(range(11))
        self.assertEqual(disease_split("0000000000000_frame", minutes)[0], "train")
        self.assertIsNone(disease_split(str(6 * 60000).zfill(13) + "_frame", minutes)[0])
        self.assertEqual(disease_split(str(7 * 60000).zfill(13) + "_frame", minutes)[0], "valid")
        self.assertIsNone(disease_split(str(8 * 60000).zfill(13) + "_frame", minutes)[0])
        self.assertEqual(disease_split(str(9 * 60000).zfill(13) + "_frame", minutes)[0], "test")
        self.assertEqual(disease_split("ezgif-frame-001_jpg.rf.hash", minutes)[0], "test")

    def test_class_shift_and_bbox_exclusion(self):
        self.assertEqual(polygons_row("4 .1 .1 .2 .1 .2 .2".split(), 5, "label", 1),
                         "5 .1 .1 .2 .1 .2 .2")
        with tempfile.TemporaryDirectory() as temp:
            label = Path(temp) / "label.txt"
            label.write_text("0 .1 .1 .2 .1 .2 .2\n0 .1 .1 .2 .2\n", encoding="utf-8")
            self.assertEqual(polygons(label, 0, 0, allow_bbox=True),
                             (["0 .1 .1 .2 .1 .2 .2"], 1))
            for coord in ("nan", "-.01", "inf", "1.01", "x"):
                for tail in (".2 .1 .2", ".2 .1 .2 .2 .3"):
                    label.write_text(f"0 {coord} {tail}", encoding="utf-8")
                    with self.assertRaises(ValueError):
                        polygons(label, 0, 0, allow_bbox=True)
