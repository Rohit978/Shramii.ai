import asyncio
import json
import os
import sys

from langsmith import Client, trace, tracing_context
from langsmith.utils import LangSmithError, LangSmithNotFoundError

from . import store
from .flow import Call, process


def examples(client):
    store.setup()
    run = store.seed()
    calls = store.collection()
    try:
        request = Call(visit=1, choice="1", reply="AC leaks, near City Mall, 9 am")
        with trace(
            "Confirmed repair", client=client, inputs=request.model_dump(mode="json")
        ) as ok:
            response = process(run, request, calls)
            if response["status"] != "confirmed":
                raise RuntimeError(response["reason"])
            ok.end(outputs=response)
        conflict = request.model_copy(update={"choice": "2"})
        try:
            with trace(
                "Rejected conflicting retry",
                client=client,
                inputs=conflict.model_dump(mode="json"),
            ) as failed:
                process(run, conflict, calls)
        except ValueError as err:
            if "Event ID already used" not in str(err):
                raise
        else:
            raise AssertionError("Conflicting retry was accepted")
        return ok, failed
    finally:
        calls.database.client.close()


def local_records():
    with tracing_context(enabled=False):
        runs = examples(None)
    return [
        dict(
            id=str(run.id),
            name=run.name,
            inputs=run.inputs,
            outputs=run.outputs,
            started=run.start_time.isoformat(),
            ended=run.end_time.isoformat(),
            error=run.error.splitlines()[-1] if run.error else None,
        )
        for run in runs
    ]


async def verify_runs(client, runs):
    """Read both hosted runs before reporting any workspace URL."""
    project = client.read_project(project_name=os.getenv("LANGSMITH_PROJECT") or "relay-demo")
    verified = []
    for run, expected in zip(runs, ("SUCCESS", "ERROR"), strict=True):
        for delay in (0, 1, 2, 4, 8):
            if delay:
                await asyncio.sleep(delay)
            try:
                record = await client.runs.retrieve(
                    run_id=run.id, project_id=project.id, selects=["ID", "STATUS"]
                )
            except LangSmithNotFoundError:
                continue  # Ingestion can lag behind flush.
            status = str(getattr(record.status, "value", record.status)).upper()
            if status == "PENDING":
                continue
            if str(record.id) != str(run.id) or status != expected:
                raise SystemExit(f"{run.name}: expected {expected}, received {status}.")
            verified.append((run.name, status, run.get_url()))
            break
        else:
            raise SystemExit(f"Could not verify {run.name} after upload. Check the project.")
    return verified


if __name__ == "__main__":
    if "--local" in sys.argv:
        print(json.dumps(local_records(), indent=2, ensure_ascii=False))
        sys.exit(0)
    if (
        not os.getenv("LANGSMITH_API_KEY")
        or os.getenv("LANGSMITH_TRACING", "").lower() != "true"
    ):
        raise SystemExit(
            "Set LANGSMITH_API_KEY and LANGSMITH_TRACING=true in .env first."
        )
    client = Client()
    try:
        runs = examples(client)
        client.flush(timeout=20)
        verified = asyncio.run(verify_runs(client, runs))
    except LangSmithError as exc:
        if "403" in str(exc) or "401" in str(exc):
            raise SystemExit(
                "LangSmith denied access. Check the API region and token "
                "permissions for creating projects and writing and reading runs."
            ) from None
        raise SystemExit(f"Hosted traces unverified ({type(exc).__name__}). Check the upload logs.") from None
    for name, status, url in verified:
        print(name, status, url)
