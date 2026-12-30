import json
import tempfile
from types import SimpleNamespace
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import run
from plant_monitor.brain import Config
from plant_monitor.learning_jobs import TrainingJob
from training import learning_round


def reviewed_records():
    return [{"status": "approved", "session_id": session,
             "captured_at": f"2026-12-11T0{session}:00:{i:02d}+00:00"}
            for session in (1, 2) for i in range(5)]


class TrainingJobTest(unittest.TestCase):
    def test_poll_and_full_queue_skip_masks_and_refresh_after_review(self):
        import numpy as np
        with (tempfile.TemporaryDirectory() as temp, patch.object(run, "LEARNING_UI", Path(temp)),
              patch.object(run, "Vision", return_value=SimpleNamespace(classes=[])),
              patch.object(run, "model_fingerprint", return_value="test")):
            app = run.create_app({"yolo_weights": "test"}, Config(), start_workers=False)
            client = app.test_client()
            store = app.extensions["learning_store"]
            frame = np.zeros((24, 24, 3), dtype=np.uint8)
            store.max_pending = 1
            store.auto_interval_s = 0
            for session in ("A", "B"):
                for index in range(5):
                    item = store.capture(frame, [], session)
                    if session != "B" or index != 4:
                        store.review(item["id"], "approved", [])
            with patch("plant_monitor.active_learning.deepcopy", side_effect=AssertionError("copied masks")):
                self.assertIsNone(store.capture(frame, [], "C", automatic=True))
                self.assertFalse(client.get("/api/learning/train").json["ready"])
            store.review(item["id"], "approved", [])
            job = client.get("/api/learning/train").json
            self.assertEqual((job["ready"], job["train_images"], job["test_images"]), (True, 5, 5))
            self.assertIsNotNone(store.capture(frame, [], "C", automatic=True))

    def test_even_a_better_candidate_never_replaces_live_weights(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            config = root / "config.json"
            live = root / "live.pt"
            live.write_bytes(b"active")
            config.write_text('{"yolo_weights":"live.pt"}', encoding="utf-8")
            audit = dict(approved_train_images=5, approved_test_images=5, holdout_session="new", base_train_images=20)
            candidate = root / "training/candidate/weights/best.pt"
            candidate.parent.mkdir(parents=True)
            candidate.write_bytes(b"candidate")
            metrics = SimpleNamespace(map=.9, map50=.95)
            with (patch.object(learning_round, "HERE", root), patch.object(learning_round, "LEARNING_UI", root),
                  patch.object(learning_round, "build_snapshot", return_value=(root, audit)),
                  patch.object(sys, "argv", ["test"]), patch("builtins.print"), patch("ultralytics.YOLO") as mock):
                model = mock.return_value
                model.trainer.save_dir = candidate.parent.parent
                model.val.side_effect = [SimpleNamespace(seg=SimpleNamespace(map=.1, map50=.3), box=metrics),
                                         SimpleNamespace(seg=metrics, box=metrics)]
                learning_round.main()
                original, replacement = [call.kwargs.copy() for call in model.val.call_args_list]
                self.assertEqual((original.pop("name"), replacement.pop("name")), ("baseline", "candidate"))
                self.assertEqual(original, replacement)
                self.assertEqual(original["split"], "test")
            result = json.loads((root / "comparison.json").read_text(encoding="utf-8"))
            self.assertGreater(result["mask_map_delta"], 0)
            self.assertFalse(result["deployed"])
            self.assertEqual(config.read_text(), '{"yolo_weights":"live.pt"}')
            self.assertEqual(live.read_bytes(), b"active")

    def test_web_rejects_training_without_model_or_reviewed_images(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(run, "LEARNING_UI", Path(temp)):
            app = run.create_app({"camera": 0}, Config(), start_workers=False)
            client = app.test_client()
            status = client.get("/api/learning/train")
            self.assertEqual(status.status_code, 200)
            self.assertFalse(status.json["ready"])
            self.assertEqual(client.post("/api/learning/train", json={}).status_code, 409)

    def test_worker_reports_success_and_timeout(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            script = root / "fake_round.py"
            script.write_text("import pathlib,sys\n"
                              "p=pathlib.Path(sys.argv[sys.argv.index('--report-to')+1])\n"
                              "p.write_text('{}',encoding='utf-8')\n", encoding="utf-8")
            job = TrainingJob(root / "jobs", script, "weights.pt", timeout_s=3)
            self.assertEqual(job.start(reviewed_records())["state"], "running")
            deadline = time.monotonic() + 5
            while job.status()["state"] == "running" and time.monotonic() < deadline:
                time.sleep(0.02)
            self.assertEqual(job.status()["state"], "completed")
            self.assertEqual(job.status()["result"], {})
            job.status()["result"]["deployed"] = True
            with patch.object(Path, "read_text", side_effect=AssertionError("reread report")):
                self.assertEqual(job.status()["result"], {})

            script.write_text("import time\ntime.sleep(2)\n", encoding="utf-8")
            slow = TrainingJob(root / "slow", script, "weights.pt", timeout_s=0.1)
            slow.start(reviewed_records())
            deadline = time.monotonic() + 5
            while slow.status()["state"] == "running" and time.monotonic() < deadline:
                time.sleep(0.02)
            self.assertEqual(slow.status()["state"], "timed_out")


if __name__ == "__main__":
    unittest.main()
