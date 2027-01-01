"""Behaviour that matters once deployed."""

from app.core.config import get_settings
from tests.helpers import register


def _with(monkeypatch, **env):
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    get_settings.cache_clear()


async def test_metrics_need_a_token_and_carry_no_record_ids(make_client, monkeypatch):
    client = make_client()
    assert (await client.get("/metrics")).status_code == 404
    admin = await register(make_client())
    await admin.get("/api/vendors/00000000-0000-0000-0000-000000000000")
    _with(monkeypatch, METRICS_TOKEN="t" * 32)
    try:
        assert (await client.get("/metrics")).status_code == 401
        response = await client.get("/metrics", headers={"Authorization": "Bearer " + "t" * 32})
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()
    assert response.status_code == 200
    assert 'route="/api/vendors/{vendor_id}"' in response.text
    assert "00000000-0000" not in response.text
    assert 'auditmind_queue_items{queue="investigations_waiting"}' in response.text


async def test_an_optional_service_outage_does_not_take_the_api_down(make_client, monkeypatch):
    _with(monkeypatch, NEO4J_URI="bolt://127.0.0.1:1", NEO4J_PASSWORD="unused-test-value")
    try:
        response = await make_client().get("/health/ready")
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()
    assert response.status_code == 200
    assert response.json()["status"] == "degraded" and response.json()["checks"]["neo4j"] == "down"
