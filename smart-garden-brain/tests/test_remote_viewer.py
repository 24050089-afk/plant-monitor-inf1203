import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from plant_monitor.remote_viewer import create_remote_app


class RemoteViewerTests(unittest.TestCase):
    def test_only_authenticated_read_routes_are_exposed(self):
        token = "a" * 32
        app = create_remote_app(token, lambda: {"camera": "đang quan sát"}, lambda: b"jpeg")
        client = app.test_client()
        self.assertEqual(client.get("/api/status").status_code, 401)
        headers = {"Authorization": "Bearer " + token}
        self.assertEqual(client.get("/api/status", headers=headers).json["camera"], "đang quan sát")
        self.assertEqual(client.get("/api/camera", headers=headers).data, b"jpeg")
        self.assertEqual(client.post("/api/control", headers=headers, json={"action": "pump"}).status_code, 404)
        self.assertEqual(client.get("/").status_code, 404)
        self.assertEqual(client.get("/api/status", headers=headers).headers["Cache-Control"], "no-store")

    def test_weak_token_is_rejected(self):
        with self.assertRaises(ValueError):
            create_remote_app("short", lambda: {}, lambda: None)

    def test_camera_preserves_bytes_and_skips_only_identical_frames(self):
        import random
        rng = random.Random(2301)
        token = "b" * 32
        image = None
        client = create_remote_app(token, dict, lambda: image).test_client()
        headers = {"Authorization": "Bearer " + token}
        self.assertEqual(client.get("/api/camera", headers=headers).status_code, 503)
        for _ in range(100):
            image = rng.randbytes(rng.randint(16, 64000))
            response = client.get("/api/camera", headers=headers)
            self.assertEqual(response.data, image)
            headers["If-None-Match"] = response.headers["ETag"]
            self.assertEqual(client.get("/api/camera", headers=headers).status_code, 304)
            self.assertEqual(client.get("/api/camera", headers={"If-None-Match": headers["If-None-Match"]}).status_code, 401)
