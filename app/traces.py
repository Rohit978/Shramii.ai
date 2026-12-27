import json
import os
import sys

from langsmith import Client, trace, tracing_context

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
    runs = examples(client)
    client.flush(timeout=20)
    for label, run in zip(["Confirmed", "Rejected"], runs):
        run_id = run.id
        print(label, run_id)
        print(client.get_run_url(run=client.read_run(run_id)))
