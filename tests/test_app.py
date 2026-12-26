from __future__ import annotations

import json
import httpx
import pytest
from fastapi.testclient import TestClient

from app.agent import AgentState, build_opener, process_customer_message
from app.main import app
from app.safety import is_stop_command, mask_pii, sanitize_agent_reply
from app.tms_client import TMSClient, make_idempotency_key


def test_pii_masking_and_stop():
    masked = mask_pii("Call me at 9876543210, Flat 302, Shanti Apartments")
    assert "9876543210" not in masked
    assert "[PHONE_MASKED]" in masked
    assert is_stop_command("STOP")
    assert is_stop_command("stop.")
    assert not is_stop_command("please stop by tomorrow")


def test_no_promise_guardrail():
    reply = sanitize_agent_reply("We will give you a 10% off discount and full refund.")
    assert "cannot offer refunds, discounts" in reply


def test_idempotency_key_deterministic():
    k1 = make_idempotency_key("DLV123", "reattempt", {"date": "2026-12-22", "slot": "morning"})
    k2 = make_idempotency_key("DLV123", "reattempt", {"slot": "morning", "date": "2026-12-22"})
    assert k1 == k2


@pytest.mark.asyncio
async def test_tms_client_retries_500_with_idempotency():
    calls = {"count": 0, "keys": []}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        calls["keys"].append(request.headers.get("Idempotency-Key"))
        if calls["count"] == 1:
            return httpx.Response(500, json={"error": "flaky"})
        return httpx.Response(200, json={"ok": True})

    client = TMSClient(
        "https://mock.tms",
        "test-key",
        max_retries=2,
        transport=httpx.MockTransport(handler),
    )
    res = await client.schedule_reattempt("DLV1", "2026-12-22", "morning", "test")
    await client.close()
    assert res["ok"] is True
    assert calls["count"] == 2
    assert calls["keys"][0] == calls["keys"][1]


@pytest.mark.asyncio
async def test_agent_hinglish_reattempt_flow():
    ndr = {
        "awb": "DLV999",
        "brand": "Bewakoof",
        "reason_code": "CUSTOMER_NOT_REACHABLE",
        "customer": {"preferred_language": "hinglish"},
        "address": {"city": "Mumbai"},
    }
    state = AgentState(conversation_id="c1", awb="DLV999", ndr=ndr, language="hinglish")
    opener = build_opener(ndr, "hinglish")
    assert "DLV999" in opener

    r1 = await process_customer_message(state, "Main ghar pe nahi tha, parso subah theek hai")
    assert state.status == "awaiting_confirm"
    assert "confirm" in r1[0].lower()

    r2 = await process_customer_message(state, "Haan sahi hai")
    assert state.status == "resolved"
    assert state.outcome["action"] == "reattempt"
    assert state.outcome["slot"] == "morning"


def test_health_endpoint():
    client = TestClient(app)
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


@pytest.mark.asyncio
async def test_agent_hindi_and_tamil_flows():
    ndr_hi = {
        "awb": "DLVHI1",
        "brand": "Plum",
        "reason_code": "COD_NOT_READY",
        "customer": {"preferred_language": "hi"},
        "address": {"city": "Delhi"},
    }
    s_hi = AgentState(conversation_id="hi1", awb="DLVHI1", ndr=ndr_hi, language="hi")
    await process_customer_message(s_hi, "क्या मैं ऑनलाइन भुगतान कर सकता हूँ?")
    assert s_hi.status == "awaiting_confirm"
    await process_customer_message(s_hi, "हाँ, सही है")
    assert s_hi.outcome["action"] == "prepaid"

    ndr_ta = {
        "awb": "DLVTA1",
        "brand": "Bewakoof",
        "reason_code": "ADDRESS_ISSUE",
        "customer": {"preferred_language": "ta"},
        "address": {"city": "Chennai"},
    }
    s_ta = AgentState(conversation_id="ta1", awb="DLVTA1", ndr=ndr_ta, language="ta")
    await process_customer_message(s_ta, "B-17, Green Park, Hanuman temple அருகில், 600020")
    assert s_ta.status == "awaiting_confirm"
    await process_customer_message(s_ta, "ஆம், சரி")
    assert s_ta.outcome["action"] == "address_update"
    assert s_ta.outcome["pincode"] == "600020"


def test_demo_seed_and_voice_fallback():
    client = TestClient(app)
    seed_resp = client.post("/api/demo/seed")
    assert seed_resp.status_code == 200
    convs = client.get("/api/conversations").json()
    assert len(convs) >= 1
    cid = convs[0]["conversation_id"]
    voice_resp = client.post(f"/api/conversations/{cid}/voice-fallback")
    assert voice_resp.status_code == 200
    assert voice_resp.json()["ok"] is True


@pytest.mark.asyncio
async def test_tms_client_rate_limit_429():
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        if calls["count"] == 1:
            return httpx.Response(429, headers={"Retry-After": "0.1"})
        return httpx.Response(200, json={"serviceable": True})

    client = TMSClient(
        "https://mock.tms",
        "test-key",
        max_retries=2,
        transport=httpx.MockTransport(handler),
    )
    res = await client.check_pincode("560038")
    await client.close()
    assert res["serviceable"] is True
    assert calls["count"] == 2


def test_brand_config_defaults():
    from app.brand_config import get_brand_config

    cfg = get_brand_config("Wakefit")
    assert "reattempt" in cfg.allowed_actions
    assert cfg.allow_discounts is False
    assert cfg.allow_refunds is False


def test_audit_export_and_brands_endpoint():
    client = TestClient(app)
    brands = client.get("/api/brands")
    assert brands.status_code == 200
    assert "Wakefit" in brands.json()

    audit = client.get("/api/audit/export")
    assert audit.status_code == 200
    assert isinstance(audit.json(), list)


def test_metrics_endpoint_fields():
    client = TestClient(app)
    resp = client.get("/api/metrics")
    assert resp.status_code == 200
    data = resp.json()
    for key in ("contacted", "resolved", "rescued", "rescued_pct", "opted_out", "avg_cost_inr"):
        assert key in data
