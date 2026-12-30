import sys
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from plant_monitor.brain import Brain, Config
from run import camera_source, create_app


class FakeCamera:
    def __init__(self, source):
        self.source = source
        self.released = False

    def isOpened(self):
        return self.source in (0, 1)

    def read(self):
        return True, np.zeros((8, 8, 3), dtype=np.uint8)

    def release(self):
        self.released = True


class CameraSwitchTests(unittest.TestCase):
    def test_demo_images_are_read_only_and_snapshot_needs_live_input(self):
        app = create_app({"camera": 0}, Config(), start_workers=False)
        client = app.test_client()
        self.assertEqual(client.get("/snapshot.png").status_code, 409)
        for name in ("leaf", "fruit"):
            with client.get(f"/demo/{name}.jpg") as original:
                self.assertEqual(original.status_code, 200)
                labelled = client.get(f"/demo/{name}.jpg?labels=1")
                self.assertEqual(labelled.status_code, 200)
                self.assertNotEqual(original.data, labelled.data)
        self.assertEqual(client.get("/demo/other.jpg").status_code, 404)
        self.assertEqual(client.post("/demo/fruit.jpg").status_code, 405)
        self.assertEqual(client.get("/api/status").json["frame_id"], 0)

    def test_source_validation(self):
        self.assertEqual(camera_source(1), 1)
        self.assertEqual(camera_source("rtsp://camera.local/live"), "rtsp://camera.local/live")
        for bad in (True, -1, 10, "1", "file:///secret", "http://", "rtsp://camera.local/\nother"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                camera_source(bad)

    def test_switch_resets_old_evidence_and_reverts_on_open_failure(self):
        brain = Brain(Config())
        brain.set_frame([{"label": "chili_ripe", "confidence": 0.9}], 1)
        brain.clear_frame()
        self.assertIsNone(brain.frame_at)
        self.assertEqual(len(brain.stage_history), 0)

        stop = threading.Event()
        with patch("cv2.VideoCapture", side_effect=FakeCamera):
            app = create_app({"camera": 0, "serial_port": None, "sample_interval_s": 0.05}, Config(),
                             camera_stop_event=stop)
            client = app.test_client()
            try:
                self._until(lambda: client.get("/api/status").json["frame_id"] > 0)
                shot = client.get("/snapshot.png")
                self.assertEqual(shot.mimetype, "image/png")
                self.assertEqual(shot.data[:4], b"\x89PNG")
                first = client.get("/api/status").json["frame_id"]
                response = client.post("/api/camera", json={"source": 1})
                self.assertEqual(response.status_code, 202)
                self._until(lambda: client.get("/api/status").json["camera_source_index"] == 1 and
                            client.get("/api/status").json["frame_id"] > first)
                self.assertEqual(client.post("/api/camera", json={"source": "file:///x"}).status_code, 400)
                self.assertEqual(client.post("/api/camera", json={"source": 2}).status_code, 202)
                self._until(lambda: client.get("/api/status").json["camera_switch_error"] is not None)
                self.assertEqual(client.get("/api/status").json["camera_source_index"], 1)
                self._until(lambda: client.get("/api/status").json["camera"] == "đang quan sát")
                self.assertIsNotNone(client.get("/api/status").json["camera_switch_error"])
            finally:
                stop.set()
                for thread in threading.enumerate():
                    if thread.name == "plant-camera":
                        thread.join(timeout=2)

    def _until(self, condition):
        end = time.monotonic() + 5
        while time.monotonic() < end:
            if condition():
                return
            time.sleep(0.025)
        self.fail("Camera worker did not reach the expected state")


if __name__ == "__main__":
    unittest.main()
