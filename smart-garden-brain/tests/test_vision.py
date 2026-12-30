import sys
import unittest
from itertools import product
from pathlib import Path

import numpy as np
import torch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from plant_monitor.vision import Vision, disease_input


class Result:
    names = {0: "healthy", 1: "chili_unripe"}

    def __init__(self, detections, names=None):
        self.names = names or self.names
        self.boxes = type("Boxes", (), {"data": torch.tensor(
            [[0, 0, 30, 30, confidence, label] for label, confidence in detections])})()
        self.masks = type("Masks", (), {"xy": [np.array([[10, 10], [30, 10], [30, 30], [10, 30]])
                                                for _ in detections]})() if detections else None


class Model:
    def __init__(self, frames, names=None):
        self.frames = iter(frames)
        self.names = names
        self.arguments = []

    def predict(self, frame, **kwargs):
        self.arguments.append(kwargs)
        return [Result(next(self.frames), self.names)]


class VisionTests(unittest.TestCase):
    def test_fruit_confirmation_dropout_and_scene_change(self):
        from plant_monitor.brain import Brain, Config
        vision = self.make_vision([[]] * 6)
        vision.fruit_model = Model([[(1, .44)], [(1, .45)], [], [], [(1, .6)], [(1, .6)]],
                                   {0: "chili_unripe", 1: "chili_ripe"})
        brain = Brain(Config(fruit_confidence=.30))
        for index, expected in enumerate([0, 1, 1, 0, 0, 0]):
            frame = np.full((64, 64, 3), 220 if index == 5 else 40, np.uint8)
            _, decisions, shown = vision.process(frame, .65)
            brain.set_frame(decisions, index)
            self.assertEqual(brain.visual_counts()["chili_ripe"], expected)
            self.assertEqual(len(shown), expected)
            self.assertFalse(vision.last_drafts)

    def test_leaf_tracking_drops_missing_masks_and_resets_on_motion(self):
        vision = self.make_vision([])
        frame = np.zeros((64, 64, 3), np.uint8)
        points = np.array([[[5, 5]], [[20, 5]], [[20, 20]]])
        leaf = [("diseased", 0.74, points)]
        self.assertFalse(vision.stable_disease(frame, leaf, .65))
        self.assertTrue(vision.stable_disease(frame, leaf, .65))
        self.assertTrue(vision.stable_disease(frame, [("diseased", .56, points)], .65))
        self.assertFalse(vision.stable_disease(frame + 100, leaf, .65))
        self.assertTrue(vision.stable_disease(frame + 100, leaf, .65))
        self.assertFalse(vision.stable_disease(frame + 100, [], .65))
        self.assertFalse(vision.stable_disease(frame + 100, leaf, .65))

    def test_detail_gate_preserves_original_pixels(self):
        import cv2
        for seed in range(4):
            frame = np.random.default_rng(seed).integers(0, 256, (240,320,3), dtype=np.uint8)
            self.assertEqual(disease_input(frame)[1], "normal")
            self.assertEqual(disease_input(cv2.GaussianBlur(frame,(0,0),4))[1], "low")
            soft = cv2.GaussianBlur(frame,(0,0),1.4)
            original = soft.copy()
            adjusted, quality = disease_input(soft)
            self.assertEqual(quality, "soft")
            np.testing.assert_array_equal(soft, original)
            self.assertFalse(np.array_equal(adjusted, original))


    def make_vision(self, frames):
        vision = Vision.__new__(Vision)
        vision.model = Model(frames)
        vision.reset()
        return vision

    def test_overlapping_disease_always_displaces_even_a_tracked_healthy_leaf(self):
        frame = np.zeros((64, 64, 3), dtype=np.uint8)
        for hits, score, enabled in product(range(1, 5), (0.4, 0.95), (True, False)):
            with self.subTest(hits=hits, score=score, enabled=enabled):
                v = self.make_vision([[]] * hits + [[(0, 0.8)], []])
                v.model.names = {0: "diseased"}
                v.support_model = Model([[(0, score)]] * (hits + 1) + [[]], {0: "healthy"})
                for _ in range(hits):
                    v.process(frame, .65, .3)
                _, decisions, shown = v.process(frame, .65, .3, healthy_confidence=.3,
                                                healthy_enabled=enabled)
                for items in (decisions, shown, v.last_drafts):
                    self.assertEqual([i["label"] for i in items], ["diseased"])
                self.assertEqual(v.process(frame, .65, .3)[2], [])

    def test_healthy_disabled_preserves_fruit_flowers_and_disease(self):
        frame = np.zeros((64, 64, 3), dtype=np.uint8)
        names = dict(enumerate(("healthy", "chili_ripe", "chili_flower", "diseased")))
        for present in product((False, True), repeat=len(names)):
            v = self.make_vision([[(i, .99) for i, yes in enumerate(present) if yes]])
            v.model.names = names
            _, decisions, shown = v.process(frame, .65, healthy_enabled=False)
            for items in (decisions, shown, v.last_drafts):
                self.assertEqual([i["label"] for i in items],
                                 [names[i] for i in range(1, 4) if present[i]])

    def test_low_confidence_leaf_is_stable_but_not_a_decision(self):
        vision = self.make_vision([[(0, 0.55)], [(0, 0.56)], [], [], []])
        frame = np.zeros((64, 64, 3), dtype=np.uint8)
        counts = []
        for _ in range(5):
            _, decisions, shown = vision.process(frame, 0.65, 0.5, 512)
            self.assertEqual(decisions, [])
            counts.append(len(shown))
        self.assertEqual(counts, [0, 1, 1, 1, 0])
        self.assertEqual(vision.model.arguments[0]["conf"], 0.5)
        self.assertEqual(vision.model.arguments[0]["imgsz"], 512)

    def test_fruit_keeps_decision_threshold_and_motion_clears_old_mask(self):
        vision = self.make_vision([[(0, 0.55)], [(0, 0.55)], [(1, 0.55)], [(1, 0.8)]])
        dark = np.zeros((64, 64, 3), dtype=np.uint8)
        bright = np.full((64, 64, 3), 255, dtype=np.uint8)
        vision.process(dark, 0.65, 0.5)
        self.assertEqual(len(vision.process(dark, 0.65, 0.5)[2]), 1)
        self.assertEqual(vision.process(bright, 0.65, 0.5)[2], [])
        _, decisions, shown = vision.process(bright, 0.65, 0.5)
        self.assertEqual([item["label"] for item in decisions], ["chili_unripe"])
        self.assertEqual([item["label"] for item in shown], ["chili_unripe"])

    def test_support_model_shows_healthy_and_disease_takes_precedence(self):
        vision = self.make_vision([[(0, 0.55)], [], []])
        vision.model.names = {0: "diseased"}
        vision.support_model = Model([[(0, 0.58)]] * 3, {0: "healthy"})
        frame = np.zeros((64, 64, 3), dtype=np.uint8)
        _, decisions, shown = vision.process(frame, 0.65, 0.5, 512, 0.5, 960)
        self.assertEqual([item["label"] for item in decisions], ["diseased"])
        self.assertEqual([item["label"] for item in shown], ["diseased"])
        self.assertEqual(vision.model.arguments[0]["imgsz"], 960)
        vision.process(frame, 0.65, 0.5, 512, 0.5, 960)
        _, _, shown = vision.process(frame, 0.65, 0.5, 512, 0.5, 960)
        self.assertEqual([item["label"] for item in shown], ["healthy"])

    def test_weak_healthy_leaf_needs_two_frames_before_decision(self):
        vision = self.make_vision([[], []])
        vision.model.names = {0: "diseased"}
        vision.support_model = Model([[(0, 0.38)], [(0, 0.39)]], {0: "healthy"})
        frame = np.zeros((64, 64, 3), dtype=np.uint8)
        _, decisions, shown = vision.process(frame, 0.65, 0.3, 512, 0.65, 960, 0.3)
        self.assertEqual(decisions, [])
        self.assertEqual(shown, [])
        _, decisions, shown = vision.process(frame, 0.65, 0.3, 512, 0.65, 960, 0.3)
        self.assertEqual([item["label"] for item in decisions], ["healthy"])
        self.assertEqual([item["label"] for item in shown], ["healthy"])


if __name__ == "__main__":
    unittest.main()
