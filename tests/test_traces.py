import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from app.traces import verify_runs


def example(name):
    return SimpleNamespace(id=uuid4(), name=name, get_url=lambda: f"workspace/{name}")


def test_verify_runs_retries_pending_and_checks_both(monkeypatch):
    monkeypatch.setenv("LANGSMITH_PROJECT", "relay-demo")
    client = MagicMock()
    success, failure = example("confirmed"), example("rejected")
    client.runs.retrieve = AsyncMock(side_effect=[
        SimpleNamespace(id=success.id, status="PENDING"),
        SimpleNamespace(id=success.id, status="SUCCESS"),
        SimpleNamespace(id=failure.id, status="ERROR"),
    ])
    with patch("app.traces.asyncio.sleep", new_callable=AsyncMock):
        links = asyncio.run(verify_runs(client, [success, failure]))
    assert links == [
        ("confirmed", "SUCCESS", "workspace/confirmed"),
        ("rejected", "ERROR", "workspace/rejected"),
    ]
    client.read_project.assert_called_once_with(project_name="relay-demo")
    client.runs.retrieve.assert_awaited_with(
        run_id=failure.id, project_id=client.read_project.return_value.id,
        selects=["ID", "STATUS"],
    )


def test_unexpected_outcome_does_not_return_links():
    client = MagicMock()
    success, failure = example("confirmed"), example("rejected")
    client.runs.retrieve = AsyncMock(side_effect=[
        SimpleNamespace(id=success.id, status="SUCCESS"),
        SimpleNamespace(id=failure.id, status="SUCCESS"),
    ])
    with pytest.raises(SystemExit, match="expected ERROR"):
        asyncio.run(verify_runs(client, [success, failure]))
