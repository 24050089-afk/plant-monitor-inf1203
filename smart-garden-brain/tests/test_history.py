import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path

from plant_monitor.history import History
from plant_monitor.remote_viewer import create_remote_app
from plant_monitor.brain import Config
from run import create_app


class HistoryTest(unittest.TestCase):
    def test_five_ranges_keep_gaps_and_filter_events(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "history.db"
            history = History(path)
            now = datetime(2026, 12, 30, 12, 34)
            with closing(sqlite3.connect(path)) as db:
                history.prepare(db)
                for age, flowers in ((0, 4), (30, 3), (2*1440, 2),
                                     (20*1440, 1), (200*1440, 8), (370*1440, 9)):
                    stamp = now - timedelta(minutes=age)
                    db.execute("INSERT INTO samples VALUES (?,?,?,?,?,?,?,?)",
                               (int(stamp.timestamp() // 60), stamp.date().isoformat(),
                                flowers, flowers, 0, 45, 28, 65))
                for age in (0, 2*1440):
                    stamp = now - timedelta(minutes=age)
                    db.execute("INSERT INTO events (stamp,kind,message,epoch) VALUES (?,?,?,?)",
                               (stamp.strftime("%d/%m %H:%M:%S"), "warning", str(age),
                                int(stamp.timestamp())))
                db.commit()
                views = {period: history.view(period, now, db)
                         for period in ("hour", "day", "week", "month", "year")}
            self.assertEqual([len(views[key]["days"]) for key in views], [13, 25, 8, 31, 13])
            self.assertNotEqual(views["day"]["days"][0]["label"], views["day"]["days"][-1]["label"])
            self.assertEqual([len(views[key]["events"]) for key in views], [1, 1, 2, 2, 2])
            self.assertEqual(max(point.get("flowers", 0) for point in views["year"]["days"]), 8)
            self.assertTrue(any(set(point) == {"label"} for point in views["day"]["days"]))
            with self.assertRaises(ValueError):
                history.view("invalid", now)

    def test_legacy_events_gain_filterable_time(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "history.db"
            with closing(sqlite3.connect(path)) as db:
                db.execute("CREATE TABLE events(stamp TEXT, kind TEXT, message TEXT)")
                db.execute("INSERT INTO events VALUES (?,?,?)",
                           (datetime.now().strftime("%d/%m %H:%M:%S"), "warning", "Cũ"))
                db.commit()
                History.prepare(db)
                self.assertIsNotNone(db.execute("SELECT epoch FROM events").fetchone()[0])

    def test_restart_gaps_and_alerts(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "history.db"
            history = History(path)
            now = datetime(2026, 12, 29, 14)
            state = dict(camera="đang quan sát", model_loaded=True, image_quality="low",
                         visual_counts={"chili_flower": 3}, fruit_total=4, sensor=None, soil_percent=None,
                         feedback_log=[dict(time="14:00:00", message="Đã gửi lệnh")],
                         alerts=[dict(code="dry", title="Đất khô", message="Kiểm tra đất")])
            with closing(sqlite3.connect(path)) as db:
                history.prepare(db)
                history.update(db, state, now)
                self.assertNotIn("fruits", history.data["days"][-1])
                state.update(image_quality="good")
                history.update(db, state, now)
                history.update(db, state, now + timedelta(minutes=1))
                self.assertEqual(len(history.data["events"]), 2)
            with closing(sqlite3.connect(path)) as db:
                restored = History(path)
                restored.prepare(db)
                state.update(alerts=[], feedback_log=[], camera="ảnh đã cũ",
                             sensor={"temperature_c": 28})
                restored.update(db, state, now + timedelta(days=2))
                days = restored.data["days"]
                self.assertEqual(days[-3]["fruits"], 4)
                self.assertNotIn("fruits", days[-2])
                self.assertIsNone(days[-1]["fruits"])
                self.assertEqual(days[-1]["temp"], 28)
                self.assertEqual(len(restored.data["events"]), 2)

    def test_history_requires_pairing(self):
        token = "a" * 32
        client = create_remote_app(token, dict, bytes, lambda: {"days": []}).test_client()
        self.assertEqual(client.get("/api/history").status_code, 401)
        self.assertEqual(client.get("/api/history", headers={"Authorization": "Bearer " + token}).json,
                         {"days": []})

    def test_api_rejects_unknown_range(self):
        client = create_app({}, Config(), start_workers=False).test_client()
        self.assertEqual(client.get("/api/history?range=invalid").status_code, 400)
