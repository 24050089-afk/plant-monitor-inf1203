"""Local rolling history, sampled independently of connected viewers."""
import logging
import sqlite3
import time
from contextlib import closing
from datetime import datetime, timedelta


HISTORY_RANGES = ("hour", "day", "week", "month", "year")


class History:
    def __init__(self, path):
        self.path = path
        self.previous = None
        self.alerts = set()
        self.minute = None
        self.sources = set()
        self.data = {"days": [], "events": []}

    def run(self, snapshot):
        while True:
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                with closing(sqlite3.connect(self.path)) as db:
                    self.prepare(db)
                    while True:
                        self.update(db, snapshot(), datetime.now())
                        time.sleep(1)
            except Exception:
                logging.exception("Không ghi được lịch sử")
                self.data = {"error": "Không thể ghi lịch sử trên máy tính"}
                time.sleep(10)

    @staticmethod
    def prepare(db):
        db.executescript("""
            CREATE TABLE IF NOT EXISTS samples(
                minute INTEGER PRIMARY KEY, day TEXT, flowers INTEGER,
                fruits INTEGER, ripe INTEGER, soil REAL, temp REAL, humidity REAL);
            CREATE TABLE IF NOT EXISTS events(stamp TEXT, kind TEXT, message TEXT);
        """)
        if "epoch" not in {row[1] for row in db.execute("PRAGMA table_info(events)")}:
            db.execute("ALTER TABLE events ADD COLUMN epoch INTEGER")
            now = datetime.now()
            for rowid, stamp in db.execute("SELECT rowid, stamp FROM events WHERE epoch IS NULL"):
                try:
                    event_time = datetime.strptime(f"{stamp} {now.year}", "%d/%m %H:%M:%S %Y")
                    if event_time > now:
                        event_time = event_time.replace(year=now.year - 1)
                    db.execute("UPDATE events SET epoch=? WHERE rowid=?",
                               (int(event_time.timestamp()), rowid))
                except (ValueError, TypeError):
                    pass
            db.commit()

    def view(self, period="week", now=None, db=None):
        if period not in HISTORY_RANGES:
            raise ValueError("Khoảng lịch sử không hợp lệ")
        now = now or datetime.now()
        if period in ("hour", "day"):
            size, duration = (5, timedelta(hours=1)) if period == "hour" else (60, timedelta(days=1))
            start = int((now - duration).timestamp() // 60)
            latest = int(now.timestamp() // (size * 60))
            keys = list(range(start // size, latest + 1))
            expression = f"CAST(minute / {size} AS INTEGER)"
            label_format = "%H:%M" if period == "hour" else "%d/%m %Hh"
            labels = [datetime.fromtimestamp(key * size * 60).strftime(label_format) for key in keys]
        elif period == "year":
            beginning = now - timedelta(days=365)
            first = beginning.year * 12 + beginning.month - 1
            last = now.year * 12 + now.month - 1
            keys = [f"{month // 12:04d}-{month % 12 + 1:02d}" for month in range(first, last + 1)]
            expression = "substr(day,1,7)"
            labels = [datetime.strptime(key, "%Y-%m").strftime("%m/%y") for key in keys]
            start = int(beginning.timestamp() // 60)
        else:
            beginning = now - timedelta(days=7 if period == "week" else 30)
            count = (now.date() - beginning.date()).days + 1
            days = [beginning.date() + timedelta(days=i) for i in range(count)]
            keys = [day.isoformat() for day in days]
            labels = [day.strftime("%d/%m") for day in days]
            expression = "day"
            start = int(beginning.timestamp() // 60)

        if db is None:
            if not self.path.exists():
                return {"days": [{"label": label} for label in labels], "events": []}
            with closing(sqlite3.connect(self.path)) as connection:
                return self.view(period, now, connection)
        columns = ("flowers", "fruits", "ripe", "soil", "temp", "humidity")
        rows = db.execute(f"""
            SELECT {expression} AS bucket, max(flowers), max(fruits), max(ripe),
                   round(avg(soil),1), round(avg(temp),1), round(avg(humidity),1)
            FROM samples WHERE minute BETWEEN ? AND ? GROUP BY bucket
        """, (start, int(now.timestamp() // 60)))
        values = {row[0]: dict(zip(columns, row[1:])) for row in rows}
        points = [{"label": label, **values[key]} if key in values else {"label": label}
                  for key, label in zip(keys, labels)]
        event_rows = db.execute("""SELECT epoch,kind,message FROM events
                                WHERE epoch BETWEEN ? AND ? ORDER BY rowid DESC LIMIT 100""",
                                (start * 60, int(now.timestamp())))
        return {"days": points, "events": [
            {"time": datetime.fromtimestamp(epoch).strftime("%d/%m/%Y %H:%M:%S"),
             "kind": kind, "message": message}
            for epoch, kind, message in event_rows]}

    def update(self, db, state, now):
        minute = int(now.timestamp() // 60)
        current = {a["code"] for a in state["alerts"]}
        events = []
        for item in state["feedback_log"]:
            if item is self.previous:
                break
            events.append((now.strftime("%d/%m ") + item["time"], "action", item["message"]))
        events.reverse()
        for alert in state["alerts"]:
            if alert["code"] not in self.alerts:
                events.append((now.strftime("%d/%m %H:%M:%S"), "warning",
                               alert["title"] + " · " + alert["message"]))
        self.alerts.intersection_update(current)
        camera = (state["camera"] == "đang quan sát" and state["model_loaded"]
                  and state["image_quality"] != "low")
        sensor = state["sensor"] or {}
        sources = {key for key, valid in (("camera", camera), ("sensor", sensor)) if valid}
        sample = minute != self.minute or bool(sources - self.sources)
        if not sample and not events:
            return
        with db:
            if sample:
                counts = state["visual_counts"]
                if camera or sensor:
                    db.execute("""INSERT INTO samples VALUES (?,?,?,?,?,?,?,?)
                               ON CONFLICT(minute) DO UPDATE SET
                               flowers=coalesce(excluded.flowers,flowers), fruits=coalesce(excluded.fruits,fruits),
                               ripe=coalesce(excluded.ripe,ripe), soil=coalesce(excluded.soil,soil),
                               temp=coalesce(excluded.temp,temp), humidity=coalesce(excluded.humidity,humidity)""",
                               (minute, now.date().isoformat(),
                                counts.get("chili_flower", 0) if camera else None,
                                state["fruit_total"] if camera else None,
                                counts.get("chili_ripe", 0) if camera else None,
                                state["soil_percent"] if sensor else None,
                                sensor.get("temperature_c"), sensor.get("humidity_pct")))
                db.execute("DELETE FROM samples WHERE minute < ?", (minute - 366*1440,))
            db.executemany("INSERT INTO events (stamp,kind,message,epoch) VALUES (?,?,?,?)",
                           [(*event, int(now.timestamp())) for event in events])
            db.execute("DELETE FROM events WHERE rowid <= (SELECT rowid FROM events ORDER BY rowid DESC LIMIT 1 OFFSET 500)")
        self.data = self.view("week", now, db)
        self.previous = next(iter(state["feedback_log"]), None)
        self.alerts = current
        self.sources = sources if minute != self.minute else self.sources | sources
        self.minute = minute
