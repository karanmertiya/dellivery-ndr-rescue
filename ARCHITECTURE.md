# Architecture — Dellivery NDR Rescue

## 1. System Diagram

```mermaid
flowchart LR
    TMS["Dellivery TMS Sandbox\n(30 req/min, 50/page, flaky 5xx)"] -->|Poll / Webhook| Client["TMSClient\n(RateLimiter + Backoff + Idempotency-Key)"]
    Client --> Orch["FastAPI Orchestrator\n(/api/eval/*, /api/conversations/*)"]
    Orch --> Safety["Safety & PII Guardrails\n(mask_pii, STOP opt-out, no-promise)"]
    Safety --> Agent["Multilingual NDR Agent\n(EN / HI / Hinglish / TA)"]
    Agent -->|Confirmed Outcome| Client
    Orch --> UI["WhatsApp Chat & Ops Console\n(Live list, filters, takeover, timeline)"]
```

## 2. Data Model

- **`AgentState`** (`app/agent.py`):
  - `conversation_id`, `awb`, `ndr` (raw TMS NDR payload), `language` (`en | hi | hinglish | ta`)
  - `status`: `active | awaiting_confirm | resolved | opted_out | handed_to_ops | closed`
  - `pending_action`: structured dict awaiting customer confirmation (`reattempt`, `address_update`, `prepaid`, `rto`)
  - `outcome`: final structured outcome written to TMS
  - `messages`: ordered list of `{sender, text}`
  - `timeline`: per-shipment audit trail of every event (`ndr_fetched`, `opener_sent`, `tms_write_*`, `human_takeover`, `reminder_sent`, `opt_out`)
- **`BrandConfig`** (`app/brand_config.py`):
  - Per-brand `tone`, `allowed_actions`, `languages`, `allow_discounts`, `allow_refunds`.

## 3. Key Trade-offs

| Decision | Choice | Trade-off |
| :--- | :--- | :--- |
| **State Storage** | In-memory dict (`CONVERSATIONS`) for 5-day pilot | Fast, zero-ops setup; swap to Postgres/Redis for multi-worker horizontal scaling. |
| **Agent Engine** | Deterministic multilingual parser + optional Gemini Flash | Works offline at ₹0.00/shipment with predictable latency; Gemini Flash adds ~₹0.05/shipment for freer-form phrasing. |
| **TMS Reliability** | Token-bucket rate limiter (28 rpm) + exponential backoff + deterministic `Idempotency-Key` | Prevents 429s and double-rescheduling when TMS drops write responses, at the cost of slight retry latency. |
| **PII & Safety** | Regex/secret masking before LLM/logs + output promise filter | Zero PII sent to third-party LLMs; strict guardrail against unauthorized refunds/discounts. |
