from concurrent.futures import ThreadPoolExecutor

import psycopg
import pytest
from fastapi.testclient import TestClient
from pymongo.errors import AutoReconnect

from app import store
from app.flow import Call, process
from app.language import extract
from app.main import app
from app.scenarios import replay


@pytest.fixture(scope="session")
def calls():
    store.setup()
    collection = store.collection()
    yield collection
    collection.database.client.close()


@pytest.fixture
def run(calls):
    return store.seed()


def submit(run, calls, visit=1, key="1", text=""):
    return process(run, Call(visit=visit, choice=key, reply=text), calls)


def test_assignment(calls):
    run, rows = replay(calls)
    assert all(row["passed"] for row in rows), rows
    assert len(store.snapshot(run)["history"]) == 8
    assert calls.count_documents({"run_id": run, "human": True}) == 6
    assert store.snapshot(run)["pending"] == 0
    assert (
        next(v for v in store.snapshot(run)["schedule"] if v["id"] == 5)["slot"]
        == "11:00"
    )
    with pytest.raises(ValueError):
        submit(run, calls, 8)


def test_hindi():
    result = extract("फ्रिज ठंडा नहीं कर रहा, मंदिर के पास, शाम 4 बजे")
    assert result.slot == "16:00" and result.landmark == "मंदिर" and result.problem


def test_vague():
    assert extract("Come sometime after lunch, maybe").model_dump() == dict(
        problem=None, landmark=None, slot=None
    )


def test_confirm(run, calls):
    out = submit(run, calls, text="AC leaks, near City Mall, 9 am")
    assert out["status"] == "confirmed" and out["details"]["landmark"] == "City Mall"
    assert calls.find_one({"run_id": run})["details"] == out["details"]


def test_cancel_retry(run, calls):
    call = Call(visit=2, choice="2")
    first = process(run, call, calls)
    assert first["refill"]["customer"] == "Zoya"
    assert process(run, call, calls) == first
    assert len(store.snapshot(run)["waiting"]) == 3
    assert calls.count_documents({"run_id": run}) == 1
    with pytest.raises(ValueError):
        process(run, call.model_copy(update={"choice": "3"}), calls)


def test_race(run, calls, monkeypatch):
    monkeypatch.delenv("MODEL_PATH", raising=False)
    with ThreadPoolExecutor(3) as pool:
        results = list(
            pool.map(
                lambda i: submit(run, calls, i, "3", "AC leaks, near Metro, 4 pm"),
                [1, 2, 3],
            )
        )
    assert sorted(r["status"] for r in results) == [
        "full",
        "rescheduled",
        "rescheduled",
    ]
    rows = store.snapshot(run)["schedule"]
    assert len({(r["technician"], r["slot"]) for r in rows}) == len(rows) == 12


def test_constraint(run):
    with pytest.raises(psycopg.errors.UniqueViolation), store.connect() as db:
        db.execute("UPDATE schedule SET tech=1 WHERE run_id=%s AND visit=2", (run,))


def test_outbox(run, calls):
    class Offline:
        def replace_one(self, *args, **kwargs):
            raise AutoReconnect()

    submit(run, Offline(), key="2")
    assert store.snapshot(run)["pending"] == 1
    assert store.flush(run, calls)
    assert store.snapshot(run)["pending"] == 0
    assert calls.count_documents({"run_id": run}) == 1


@pytest.mark.parametrize(
    "question,source",
    [
        ("What is the inspection fee?", "inspection"),
        ("क्या यूपीआई से भुगतान कर सकते हैं?", "payment"),
    ],
)
def test_guide(run, calls, question, source):
    result = submit(run, calls, text=question)
    assert result["source"] == source and not result["human"]


def test_callback(run, calls):
    assert submit(run, calls)["status"] == "details_needed"
    assert submit(run, calls, text="फोन मत करना")["status"] == "opt_out"
    with pytest.raises(ValueError):
        submit(run, calls)


def test_api():
    with TestClient(app) as client:
        run = client.post("/api/runs").json()["run"]
        url = "/api/runs/" + run
        assert (
            client.post(url + "/calls", json={"choice": "2", "visit": 1}).status_code
            == 200
        )
        assert client.get(url + "/audit").json()["doc"]["status"] == "cancelled"
        assert len(client.get(url).json()["history"]) == 1
        assert (
            client.post(url + "/calls", json={"choice": "2", "visit": 0}).status_code
            == 422
        )


def test_conflict(run, calls):
    result = submit(run, calls, 1, "2", "Do not cancel")
    assert result["status"] == "review"
    assert len(store.snapshot(run)["waiting"]) == 4


def test_unknown_run_and_repeated_handoffs(monkeypatch):
    from uuid import uuid4

    monkeypatch.delenv("MODEL_PATH", raising=False)
    with TestClient(app) as client:
        body = {"choice": "3", "visit": 1, "reply": "Maybe tomorrow"}
        assert client.post(f"/api/runs/{uuid4()}/calls", json=body).status_code == 404
        url = "/api/runs/" + client.post("/api/runs").json()["run"]
        for visit in [2, 1, 2]:
            response = client.post(url + "/calls", json={**body, "visit": visit})
            assert response.json()["human"]
        assert client.get(url + "/audit").json()["handoffs"] == [1, 2]
        assert len(client.get(url).json()["history"]) == 3
        body["event_id"] = str(uuid4())
        assert client.post(url + "/calls", json=body).status_code == 200
        body["choice"] = "2"
        assert client.post(url + "/calls", json=body).status_code == 409


@pytest.mark.parametrize("reply", ["AC leaks, near City Mall, 9 am", "Inspection fee?"])
def test_uninstalled_model(monkeypatch, reply):
    import sys
    from app.flow import graph

    monkeypatch.setenv("MODEL_PATH", "uninstalled-test.gguf")
    monkeypatch.setitem(sys.modules, "llama_cpp", None)
    result = graph.invoke(dict(choice="1", reply=reply, original="09:00", available=[]))
    assert result["status"] == "review" and result["human"]
    assert result["route"] == ["calling", "detail", "decision", "human"]


def test_bilingual_samples(monkeypatch):
    import json

    monkeypatch.delenv("MODEL_PATH", raising=False)
    samples = (
        (store.ROOT / "data/samples.jsonl").read_text(encoding="utf-8").splitlines()
    )
    assert len(samples) == 10
    for line in samples:
        row = json.loads(line)
        assert extract(row["input"]).model_dump() == row["output"]


def test_model_fault(run, calls, monkeypatch):
    monkeypatch.setenv("MODEL_PATH", "./missing.gguf")
    assert (
        submit(run, calls, text="AC leaks, near City Mall, 9 am")["status"] == "review"
    )
    assert submit(run, calls, text="What is the inspection fee?")["status"] == "review"


def test_ambiguous_choice(run, calls, monkeypatch):
    monkeypatch.delenv("MODEL_PATH", raising=False)
    result = submit(run, calls, text="Fridge broken, near Delhi Gate, 9 am or 4 pm")
    assert result["status"] == "clarify" and result["human"]


def test_trace_examples(calls, monkeypatch):
    from app.traces import local_records

    monkeypatch.delenv("MODEL_PATH", raising=False)
    success, failure = local_records()
    assert success["outputs"]["status"] == "confirmed"
    assert not success["error"] and "Event ID already used" in failure["error"]
    assert failure["id"] != success["id"]
