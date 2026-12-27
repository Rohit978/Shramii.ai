import os
from datetime import datetime, timedelta
from pathlib import Path
from uuid import uuid4
from zoneinfo import ZoneInfo

import psycopg
from dotenv import load_dotenv
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pymongo import MongoClient
from pymongo.errors import PyMongoError

load_dotenv()
ROOT = Path(__file__).resolve().parents[1]
SLOTS = ["09:00", "11:00", "14:00", "16:00"]
STAFF = ["Anil", "Meera", "Kabir"]
NAMES = [
    "Asha",
    "Dev",
    "Ishita",
    "Manav",
    "Neha",
    "Farah",
    "Rohan",
    "Kavya",
    "Nitin",
    "Pari",
    "Zoya",
    "Arjun",
    "Ira",
    "Sameer",
]
SCHEDULE = (ROOT / "app/schedule.sql").read_text()


def connect():
    return psycopg.connect(
        os.environ["DATABASE_URL"], row_factory=dict_row, connect_timeout=5
    )


def collection():
    client = MongoClient(
        os.environ["MONGO_URL"], serverSelectionTimeoutMS=1800, timeoutMS=3500
    )
    return client.get_default_database().calls


def setup():
    with connect() as db:
        db.execute((ROOT / "app/schema.sql").read_text())


def seed():
    run = str(uuid4())
    day = datetime.now(ZoneInfo("Asia/Kolkata")).date() + timedelta(days=1)
    with connect() as db:
        db.execute("INSERT INTO runs VALUES (%s,%s)", (run, day))
        for i, name in enumerate(STAFF, 1):
            db.execute("INSERT INTO technicians VALUES (%s,%s,%s)", (run, i, name))
        for i, name in enumerate(NAMES, 1):
            db.execute(
                "INSERT INTO customers(run_id,id,name) VALUES (%s,%s,%s)",
                (run, i, name),
            )
            if i > 10:
                db.execute("INSERT INTO waiting VALUES (%s,%s,%s)", (run, i, i - 10))
                continue
            db.execute("INSERT INTO visits(run_id,id) VALUES (%s,%s)", (run, i))
            db.execute(
                "INSERT INTO schedule VALUES (%s,%s,%s,%s)",
                (run, (i - 1) % 3 + 1, SLOTS[(i - 1) // 3], i),
            )
    return run


def openings(db, run):
    rows = db.execute(
        """
        SELECT slot, count(*) AS used FROM schedule WHERE run_id=%s GROUP BY slot
    """,
        (run,),
    ).fetchall()
    used = {r["slot"]: r["used"] for r in rows}
    return [s for s in SLOTS if used.get(s, 0) < len(STAFF)]


def reserve(db, run, visit, slot):
    old = db.execute(
        "SELECT tech,slot FROM schedule WHERE run_id=%s AND visit=%s", (run, visit)
    ).fetchone()
    if old["slot"] == slot:
        return None
    free = db.execute(
        """
        SELECT id FROM technicians t WHERE run_id=%s AND NOT EXISTS (
          SELECT FROM schedule s WHERE s.run_id=t.run_id AND s.tech=t.id AND s.slot=%s
        ) ORDER BY (id=%s) DESC,id LIMIT 1
    """,
        (run, slot, old["tech"]),
    ).fetchone()
    if not free:
        raise ValueError("Slot filled")
    db.execute(
        "UPDATE schedule SET tech=%s,slot=%s WHERE run_id=%s AND visit=%s",
        (free["id"], slot, run, visit),
    )
    return refill(db, run, old)


def refill(db, run, old):
    first = db.execute(
        """
        SELECT customer,name FROM waiting w JOIN customers c
          ON c.run_id=w.run_id AND c.id=w.customer
        WHERE w.run_id=%s AND NOT c.opt_out ORDER BY priority LIMIT 1
    """,
        (run,),
    ).fetchone()
    if not first:
        return None
    who = first["customer"]
    db.execute("DELETE FROM waiting WHERE run_id=%s AND customer=%s", (run, who))
    db.execute(
        "INSERT INTO visits VALUES (%s,%s,'offered','First eligible waitlist customer')",
        (run, who),
    )
    db.execute(
        "INSERT INTO schedule VALUES (%s,%s,%s,%s)",
        (run, old["tech"], old["slot"], who),
    )
    return dict(customer=first["name"], **old)


def save(db, run, call, result):
    status = result["status"]
    visit = call.visit
    reason = result["reason"]
    if status == "opt_out":
        db.execute(
            "UPDATE customers SET opt_out=true WHERE run_id=%s AND id=%s", (run, visit)
        )
    if status == "cancelled":
        old = db.execute(
            "DELETE FROM schedule WHERE run_id=%s AND visit=%s RETURNING tech,slot",
            (run, visit),
        ).fetchone()
        result["refill"] = refill(db, run, old)
    if status in ("confirmed", "rescheduled"):
        result["refill"] = reserve(db, run, visit, result["details"]["slot"])
    if status not in ("answered", "invalid", "no_answer"):
        db.execute(
            "UPDATE visits SET status=%s,reason=%s WHERE run_id=%s AND id=%s",
            (status, reason, run, visit),
        )
    db.execute(
        "INSERT INTO responses(run_id,event_id,visit,choice,reply,result) VALUES (%s,%s,%s,%s,%s,%s)",
        (run, call.event_id, visit, call.choice, call.reply, Jsonb(result)),
    )
    doc = dict(_id=f"{run}/{call.event_id}", run_id=str(run), visit=visit, **result)
    db.execute("INSERT INTO outbox VALUES (%s,%s,%s)", (run, call.event_id, Jsonb(doc)))


def flush(run, calls):
    try:
        with connect() as db:
            rows = db.execute(
                "SELECT * FROM outbox WHERE run_id=%s FOR UPDATE SKIP LOCKED", (run,)
            ).fetchall()
            for row in rows:
                doc = row["document"]
                calls.replace_one({"_id": doc["_id"]}, doc, upsert=True)
                db.execute(
                    "DELETE FROM outbox WHERE run_id=%s AND event_id=%s",
                    (run, row["event_id"]),
                )
    except PyMongoError:
        return False
    return True


def snapshot(run):
    with connect() as db:
        day = db.execute("SELECT service_day FROM runs WHERE id=%s", (run,)).fetchone()
        if not day:
            raise LookupError("Unknown run")

        def rows(sql):
            return db.execute(sql, (run,)).fetchall()

        return dict(
            run=str(run),
            day=day["service_day"],
            slots=SLOTS,
            capacity=len(STAFF),
            schedule=rows(SCHEDULE),
            waiting=rows("""SELECT name FROM waiting w JOIN customers c
                         ON c.run_id=w.run_id AND c.id=w.customer
                         WHERE w.run_id=%s ORDER BY priority"""),
            history=rows("""SELECT visit,choice,reply,result,event_id FROM responses
                         WHERE run_id=%s ORDER BY created_at DESC"""),
            pending=rows("SELECT count(*) AS n FROM outbox WHERE run_id=%s")[0]["n"],
        )
