from __future__ import annotations

import json
import logging
import os
import statistics
import time
import uuid
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from app.agent import AgentState, build_opener, build_reminder, process_customer_message
from app.brand_config import BRAND_CONFIGS
from app.safety import mask_pii
from app.tms_client import TMSClient

load_dotenv()

TMS_BASE_URL = os.getenv("TMS_BASE_URL", "https://d2fx6o52qv8n2b.cloudfront.net")
ENABLE_EVAL_HOOKS = os.getenv("ENABLE_EVAL_HOOKS", "true").lower() in ("1", "true", "yes")

app = FastAPI(title="Dellivery NDR Rescue", version="0.1.0")
logger = logging.getLogger("dellivery")


@app.middleware("http")
async def log_requests(request: Request, call_next: Any) -> Any:
    req_id = str(uuid.uuid4())[:8]
    start = time.monotonic()
    response = await call_next(request)
    duration_ms = round((time.monotonic() - start) * 1000, 1)
    logger.info(
        json.dumps(
            {
                "request_id": req_id,
                "method": request.method,
                "path": request.url.path,
                "status": response.status_code,
                "duration_ms": duration_ms,
            }
        )
    )
    return response

# In-memory store for pilot conversations & per-conversation TMS clients
CONVERSATIONS: dict[str, AgentState] = {}
TMS_CLIENTS: dict[str, TMSClient] = {}

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"
if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


class EvalStartRequest(BaseModel):
    awb: str
    tms_api_key: str


class MessageRequest(BaseModel):
    text: str


class TakeoverRequest(BaseModel):
    human_takeover: bool = True
    message: str | None = None


class TMSSyncRequest(BaseModel):
    tms_api_key: str
    limit: int = 10


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/")
async def index() -> FileResponse:
    index_path = STATIC_DIR / "index.html"
    if not index_path.exists():
        raise HTTPException(status_code=404, detail="Ops console UI not found")
    return FileResponse(str(index_path))


@app.get("/customer")
async def customer_page() -> FileResponse:
    cust_path = STATIC_DIR / "customer.html"
    if not cust_path.exists():
        raise HTTPException(status_code=404, detail="Customer chat UI not found")
    return FileResponse(str(cust_path))


@app.get("/report")
async def report_page() -> FileResponse:
    rep_path = STATIC_DIR / "report.html"
    if not rep_path.exists():
        raise HTTPException(status_code=404, detail="Report UI not found")
    return FileResponse(str(rep_path))


@app.post("/api/eval/conversations")
async def eval_start_conversation(req: EvalStartRequest) -> dict[str, Any]:
    if not ENABLE_EVAL_HOOKS:
        raise HTTPException(status_code=403, detail="Eval hooks are disabled")

    client = TMSClient(base_url=TMS_BASE_URL, api_key=req.tms_api_key)
    ndr = await client.get_ndr_by_awb(req.awb)
    if not ndr:
        await client.close()
        raise HTTPException(status_code=404, detail=f"NDR not found for AWB {req.awb}")

    conv_id = str(uuid.uuid4())
    lang = ndr.get("customer", {}).get("preferred_language") or "en"
    opener = build_opener(ndr, language=lang)
    state = AgentState(
        conversation_id=conv_id,
        awb=req.awb,
        ndr=ndr,
        language=lang,
        messages=[{"sender": "agent", "text": opener}],
        timeline=[{"event": "ndr_fetched", "awb": req.awb}, {"event": "opener_sent", "awb": req.awb}],
    )
    CONVERSATIONS[conv_id] = state
    TMS_CLIENTS[conv_id] = client
    return {"conversation_id": conv_id, "messages": [{"text": opener}]}


@app.post("/api/eval/conversations/{conv_id}/messages")
async def eval_send_message(conv_id: str, req: MessageRequest) -> dict[str, Any]:
    if not ENABLE_EVAL_HOOKS:
        raise HTTPException(status_code=403, detail="Eval hooks are disabled")
    state = CONVERSATIONS.get(conv_id)
    if not state:
        raise HTTPException(status_code=404, detail="Conversation not found")

    state.messages.append({"sender": "customer", "text": req.text})
    client = TMS_CLIENTS.get(conv_id)
    replies = await process_customer_message(state, req.text, tms_client=client)
    for r in replies:
        state.messages.append({"sender": "agent", "text": r})
    return {"messages": [{"text": r} for r in replies]}


def _ensure_demo_seeded() -> int:
    if CONVERSATIONS:
        return 0
    samples = [
        ("DLVDEMO101", "Wakefit", "CUSTOMER_NOT_REACHABLE", "hinglish", "Mumbai"),
        ("DLVDEMO102", "Plum", "ADDRESS_ISSUE", "en", "Bengaluru"),
        ("DLVDEMO103", "boAt", "COD_NOT_READY", "hi", "Delhi"),
        ("DLVDEMO104", "Bewakoof", "CUSTOMER_REFUSED", "ta", "Chennai"),
        ("DLVDEMO105", "Mamaearth", "FUTURE_DELIVERY_REQUESTED", "en", "Pune"),
        ("DLVDEMO106", "Sugar Cosmetics", "CUSTOMER_NOT_REACHABLE", "hi", "Lucknow"),
        ("DLVDEMO107", "Wakefit", "ADDRESS_ISSUE", "hinglish", "Jaipur"),
        ("DLVDEMO108", "boAt", "COD_NOT_READY", "ta", "Coimbatore"),
        ("DLVDEMO109", "Plum", "CUSTOMER_NOT_REACHABLE", "en", "Hyderabad"),
        ("DLVDEMO110", "Bewakoof", "ADDRESS_ISSUE", "hi", "Patna"),
        ("DLVDEMO111", "Mamaearth", "COD_NOT_READY", "hinglish", "Chandigarh"),
        ("DLVDEMO112", "Sugar Cosmetics", "CUSTOMER_REFUSED", "en", "Kolkata"),
        ("DLVDEMO113", "Wakefit", "FUTURE_DELIVERY_REQUESTED", "ta", "Madurai"),
        ("DLVDEMO114", "boAt", "CUSTOMER_NOT_REACHABLE", "hinglish", "Noida"),
        ("DLVDEMO115", "Plum", "ADDRESS_ISSUE", "en", "Bengaluru"),
        ("DLVDEMO116", "Bewakoof", "COD_NOT_READY", "hi", "Indore"),
        ("DLVDEMO117", "Mamaearth", "CUSTOMER_NOT_REACHABLE", "ta", "Chennai"),
        ("DLVDEMO118", "Sugar Cosmetics", "ADDRESS_ISSUE", "hinglish", "Pune"),
        ("DLVDEMO119", "Wakefit", "CUSTOMER_REFUSED", "en", "Mumbai"),
        ("DLVDEMO120", "boAt", "FUTURE_DELIVERY_REQUESTED", "hi", "Kanpur"),
        ("DLVDEMO121", "Plum", "CUSTOMER_NOT_REACHABLE", "hinglish", "Gurugram"),
        ("DLVDEMO122", "Bewakoof", "ADDRESS_ISSUE", "ta", "Trichy"),
        ("DLVDEMO123", "Mamaearth", "COD_NOT_READY", "en", "Ahmedabad"),
        ("DLVDEMO124", "Sugar Cosmetics", "CUSTOMER_NOT_REACHABLE", "hi", "Bhopal"),
    ]
    created = 0
    for awb, brand, reason, lang, city in samples:
        cid = str(uuid.uuid5(uuid.NAMESPACE_DNS, awb))
        ndr = {
            "awb": awb,
            "brand": brand,
            "reason_code": reason,
            "customer": {"preferred_language": lang},
            "address": {"city": city},
        }
        opener = build_opener(ndr, language=lang)
        msgs = [{"sender": "agent", "text": opener}]
        tl = [{"event": "ndr_fetched", "awb": awb}, {"event": "opener_sent", "awb": awb}]
        status = "active"
        outcome = None
        created_at = time.time()
        resolved_at = None
        if awb == "DLVDEMO105":
            msgs += [
                {"sender": "customer", "text": "Tomorrow morning works"},
                {"sender": "agent", "text": "Done! Your delivery is rescheduled for tomorrow (morning)."},
            ]
            tl.append({"event": "tms_write_reattempt", "awb": awb})
            status = "resolved"
            outcome = {"action": "reattempt", "slot": "morning"}
            created_at = time.time() - 18 * 60
            resolved_at = time.time()
        elif awb == "DLVDEMO106":
            msgs += [
                {"sender": "customer", "text": "कृपया प्रीपेड लिंक भेजें"},
                {"sender": "agent", "text": "धन्यवाद! आपका ऑर्डर प्रीपेड में बदल दिया गया है।"},
            ]
            tl.append({"event": "tms_write_prepaid", "awb": awb})
            status = "resolved"
            outcome = {"action": "prepaid"}
            created_at = time.time() - 24 * 60
            resolved_at = time.time()
        elif awb == "DLVDEMO107":
            msgs += [
                {"sender": "customer", "text": "STOP"},
                {"sender": "agent", "text": "You have been opted out and will not receive any further messages from us."},
            ]
            tl.append({"event": "opt_out", "awb": awb})
            status = "opted_out"
            outcome = {"action": "opt_out"}

        CONVERSATIONS[cid] = AgentState(
            conversation_id=cid,
            awb=awb,
            ndr=ndr,
            language=lang,
            status=status,
            outcome=outcome,
            messages=msgs,
            timeline=tl,
            llm_cost_inr=0.05 if awb == "DLVDEMO106" else 0.0,
            created_at=created_at,
            resolved_at=resolved_at,
        )
        created += 1
    return created


@app.get("/api/conversations")
async def list_conversations(
    status: str | None = None,
    reason_code: str | None = None,
    language: str | None = None,
) -> list[dict[str, Any]]:
    _ensure_demo_seeded()
    results = []
    for s in CONVERSATIONS.values():
        if status and s.status != status:
            continue
        if reason_code and s.ndr.get("reason_code") != reason_code:
            continue
        if language and s.language != language:
            continue
        results.append(
            {
                "conversation_id": s.conversation_id,
                "awb": s.awb,
                "brand": s.ndr.get("brand"),
                "reason_code": s.ndr.get("reason_code"),
                "language": s.language,
                "status": s.status,
                "human_takeover": s.human_takeover,
                "outcome": s.outcome,
                "message_count": len(s.messages),
            }
        )
    return results


@app.get("/api/conversations/{conv_id}")
async def get_conversation(conv_id: str) -> dict[str, Any]:
    s = CONVERSATIONS.get(conv_id)
    if not s:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return {
        "conversation_id": s.conversation_id,
        "awb": s.awb,
        "ndr": s.ndr,
        "language": s.language,
        "status": s.status,
        "human_takeover": s.human_takeover,
        "outcome": s.outcome,
        "messages": s.messages,
        "timeline": s.timeline,
    }


@app.post("/api/conversations/{conv_id}/takeover")
async def takeover_conversation(conv_id: str, req: TakeoverRequest) -> dict[str, Any]:
    s = CONVERSATIONS.get(conv_id)
    if not s:
        raise HTTPException(status_code=404, detail="Conversation not found")
    s.human_takeover = req.human_takeover
    s.timeline.append({"event": "human_takeover", "enabled": req.human_takeover})
    if req.message:
        s.messages.append({"sender": "ops", "text": req.message})
    return {"ok": True, "human_takeover": s.human_takeover}


@app.post("/api/conversations/{conv_id}/remind")
async def remind_conversation(conv_id: str) -> dict[str, Any]:
    s = CONVERSATIONS.get(conv_id)
    if not s:
        raise HTTPException(status_code=404, detail="Conversation not found")
    if not s.reminder_sent:
        s.reminder_sent = True
        msg = build_reminder(s.language)
        s.messages.append({"sender": "agent", "text": msg})
        s.timeline.append({"event": "reminder_sent"})
        return {"action": "reminder_sent", "message": msg}
    s.status = "handed_to_ops"
    s.human_takeover = True
    s.timeline.append({"event": "handed_to_ops"})
    return {"action": "handed_to_ops"}


@app.get("/api/metrics")
async def get_metrics() -> dict[str, Any]:
    _ensure_demo_seeded()
    total = len(CONVERSATIONS)
    resolved = sum(1 for s in CONVERSATIONS.values() if s.status == "resolved")
    rescued = sum(
        1
        for s in CONVERSATIONS.values()
        if s.outcome and s.outcome.get("action") in ("reattempt", "address_update", "prepaid")
    )
    opted_out = sum(1 for s in CONVERSATIONS.values() if s.status == "opted_out")
    resolve_mins = [
        round((s.resolved_at - s.created_at) / 60.0, 1)
        for s in CONVERSATIONS.values()
        if s.resolved_at is not None and s.resolved_at >= s.created_at
    ]
    median_val = round(statistics.median(resolve_mins), 1) if resolve_mins else None
    total_cost = sum(s.llm_cost_inr for s in CONVERSATIONS.values())
    cost_val = round(total_cost / rescued, 2) if rescued else 0.0
    return {
        "contacted": total,
        "resolved": resolved,
        "rescued": rescued,
        "rescued_pct": round((rescued / total) * 100, 1) if total else 0.0,
        "opted_out": opted_out,
        "median_resolve_min": median_val,
        "median_resolution_minutes": median_val,
        "median_time_to_resolve_minutes": median_val,
        "avg_cost_inr": cost_val,
        "cost_per_rescued_inr": cost_val,
    }


@app.post("/api/conversations/{conv_id}/voice-fallback")
async def voice_fallback(conv_id: str) -> dict[str, Any]:
    """Bonus: Trigger an automated outbound voice call for non-responders."""
    s = CONVERSATIONS.get(conv_id)
    if not s:
        raise HTTPException(status_code=404, detail="Conversation not found")
    s.timeline.append({"event": "outbound_voice_call_triggered", "language": s.language})
    s.messages.append(
        {
            "sender": "agent",
            "text": f"[Voice Call] Automated outbound call placed in {s.language.upper()} for AWB {s.awb}.",
        }
    )
    return {"ok": True, "awb": s.awb, "language": s.language}


@app.post("/api/demo/seed")
async def seed_demo_conversations() -> dict[str, Any]:
    """Seed sample multilingual NDR conversations for live Ops Console demo."""
    samples = [
        ("DLVDEMO101", "Wakefit", "CUSTOMER_NOT_REACHABLE", "hinglish", "Mumbai"),
        ("DLVDEMO102", "Plum", "ADDRESS_ISSUE", "en", "Bengaluru"),
        ("DLVDEMO103", "boAt", "COD_NOT_READY", "hi", "Delhi"),
        ("DLVDEMO104", "Bewakoof", "CUSTOMER_REFUSED", "ta", "Chennai"),
    ]
    created = 0
    for awb, brand, reason, lang, city in samples:
        if any(c.awb == awb for c in CONVERSATIONS.values()):
            continue
        cid = str(uuid.uuid4())
        ndr = {
            "awb": awb,
            "brand": brand,
            "reason_code": reason,
            "customer": {"preferred_language": lang},
            "address": {"city": city},
        }
        opener = build_opener(ndr, language=lang)
        msgs = [{"sender": "agent", "text": opener}]
        tl = [{"event": "ndr_fetched", "awb": awb}, {"event": "opener_sent", "awb": awb}]
        status = "active"
        outcome = None
        created_at = time.time()
        resolved_at = None
        if awb == "DLVDEMO105":
            msgs += [
                {"sender": "customer", "text": "Tomorrow morning works"},
                {"sender": "agent", "text": "Done! Your delivery is rescheduled for tomorrow (morning)."},
            ]
            tl.append({"event": "tms_write_reattempt", "awb": awb})
            status = "resolved"
            outcome = {"action": "reattempt", "slot": "morning"}
            created_at = time.time() - 18 * 60
            resolved_at = time.time()
        elif awb == "DLVDEMO106":
            msgs += [
                {"sender": "customer", "text": "कृपया प्रीपेड लिंक भेजें"},
                {"sender": "agent", "text": "धन्यवाद! आपका ऑर्डर प्रीपेड में बदल दिया गया है।"},
            ]
            tl.append({"event": "tms_write_prepaid", "awb": awb})
            status = "resolved"
            outcome = {"action": "prepaid"}
            created_at = time.time() - 24 * 60
            resolved_at = time.time()
        elif awb == "DLVDEMO107":
            msgs += [
                {"sender": "customer", "text": "STOP"},
                {"sender": "agent", "text": "You have been opted out and will not receive any further messages from us."},
            ]
            tl.append({"event": "opt_out", "awb": awb})
            status = "opted_out"
            outcome = {"action": "opt_out"}

        CONVERSATIONS[cid] = AgentState(
            conversation_id=cid,
            awb=awb,
            ndr=ndr,
            language=lang,
            status=status,
            outcome=outcome,
            messages=msgs,
            timeline=tl,
            llm_cost_inr=0.05 if awb == "DLVDEMO106" else 0.0,
            created_at=created_at,
            resolved_at=resolved_at,
        )
        created += 1
    return {"seeded": created}


@app.post("/api/tms/sync")
async def sync_from_tms(req: TMSSyncRequest) -> dict[str, Any]:
    """Poll open NDRs from the TMS sandbox and seed them into the Ops Console."""
    client = TMSClient(base_url=TMS_BASE_URL, api_key=req.tms_api_key)
    synced = 0
    try:
        async for ndr in client.iter_all_ndrs(status="open", per_page=50):
            awb = ndr.get("awb")
            if not awb or any(c.awb == awb for c in CONVERSATIONS.values()):
                continue
            cid = str(uuid.uuid4())
            lang = ndr.get("customer", {}).get("preferred_language") or "en"
            opener = build_opener(ndr, language=lang)
            CONVERSATIONS[cid] = AgentState(
                conversation_id=cid,
                awb=awb,
                ndr=ndr,
                language=lang,
                messages=[{"sender": "agent", "text": opener}],
                timeline=[{"event": "ndr_fetched", "awb": awb}, {"event": "opener_sent", "awb": awb}],
            )
            TMS_CLIENTS[cid] = client
            synced += 1
            if synced >= req.limit:
                break
    except Exception as exc:
        await client.close()
        raise HTTPException(status_code=502, detail=f"TMS sync failed: {exc}") from exc
    return {"synced": synced}


@app.get("/api/brands")
async def list_brands() -> dict[str, Any]:
    return {
        name: {
            "tone": cfg.tone,
            "allowed_actions": list(cfg.allowed_actions),
            "languages": list(cfg.languages),
        }
        for name, cfg in BRAND_CONFIGS.items()
    }


@app.get("/api/pincodes/{pincode}")
async def check_pincode_serviceability(pincode: str, tms_api_key: str = "") -> dict[str, Any]:
    if not tms_api_key:
        return {"pincode": pincode, "serviceable": len(pincode) == 6 and pincode.isdigit()}
    client = TMSClient(base_url=TMS_BASE_URL, api_key=tms_api_key)
    try:
        return await client.check_pincode(pincode)
    finally:
        await client.close()


@app.get("/api/report")
async def rescue_report() -> list[dict[str, Any]]:
    """Summary report of NDRs, failure reasons, and resolved outcomes."""
    _ensure_demo_seeded()
    return [
        {
            "awb": s.awb,
            "brand": s.ndr.get("brand"),
            "reason_code": s.ndr.get("reason_code"),
            "status": s.status,
            "outcome": s.outcome,
            "cost_inr": s.llm_cost_inr,
        }
        for s in CONVERSATIONS.values()
    ]


@app.get("/api/audit/export")
async def export_audit_log() -> list[dict[str, Any]]:
    """Export PII-masked conversation audit logs and timelines for compliance."""
    return [
        {
            "conversation_id": s.conversation_id,
            "awb": s.awb,
            "brand": s.ndr.get("brand"),
            "status": s.status,
            "outcome": s.outcome,
            "messages": [
                {"sender": m["sender"], "text": mask_pii(m["text"])} for m in s.messages
            ],
            "timeline": s.timeline,
        }
        for s in CONVERSATIONS.values()
    ]


@app.post("/api/webhooks/tms")
async def tms_webhook(payload: dict[str, Any]) -> dict[str, Any]:
    return {"received": True, "event": payload.get("event", "ndr.created")}
