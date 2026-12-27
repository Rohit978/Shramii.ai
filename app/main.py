import os
from contextlib import asynccontextmanager
from uuid import UUID

from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles

from . import store
from .flow import Call, process
from .scenarios import replay


@asynccontextmanager
async def lifespan(app):
    store.setup()
    calls = store.collection()
    app.state.calls = calls
    try:
        yield
    finally:
        calls.database.client.close()


app = FastAPI(title="Repair desk", lifespan=lifespan)


@app.post("/api/runs")
def new_run():
    return board(UUID(store.seed()))


@app.get("/api/runs/{run}")
def board(run: UUID):
    try:
        return {
            **store.snapshot(run),
            "model": "Qwen · local" if os.getenv("MODEL_PATH") else "Rules only",
        }
    except LookupError as err:
        raise HTTPException(404, str(err)) from err


@app.post("/api/runs/{run}/calls")
def submit(run: UUID, call: Call):
    try:
        return process(run, call, app.state.calls)
    except LookupError as err:
        raise HTTPException(404, str(err)) from err
    except ValueError as err:
        raise HTTPException(409, str(err)) from err


@app.post("/api/runs/{run}/sync")
def sync(run: UUID):
    store.flush(run, app.state.calls)
    return board(run)


@app.get("/api/runs/{run}/audit")
def audit(run: UUID):
    from pymongo.errors import PyMongoError

    try:
        calls = app.state.calls
        ddl = (store.ROOT / "app/schema.sql").read_text()
        start = ddl.index("CREATE TABLE IF NOT EXISTS schedule")
        return dict(
            schema=ddl[start : ddl.index(";", start) + 1],
            query=store.SCHEDULE.replace("%s", f"'{run}'"),
            doc=calls.find_one({"run_id": str(run)}, sort=[("visit", -1)]),
            handoffs=sorted(calls.distinct("visit", {"run_id": str(run), "human": True})),
        )
    except PyMongoError as err:
        raise HTTPException(503, "MongoDB is unavailable. Retry sync later.") from err


@app.post("/api/scenarios")
def scenarios():
    run, rows = replay(app.state.calls)
    return {**board(UUID(run)), "cases": rows}


app.mount("/", StaticFiles(directory=store.ROOT / "web", html=True))
