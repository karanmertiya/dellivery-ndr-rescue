# Dellivery NDR Rescue

AI-powered WhatsApp-style NDR rescue agent, TMS integration, and Ops Console for Dellivery.

## Setup

1. Copy `.env.example` to `.env` and set `TMS_API_KEY` (optional `GEMINI_API_KEY`):
   ```bash
   cp .env.example .env
   ```
2. Install dependencies and run:
   ```bash
   uv sync --extra dev
   uv run uvicorn app.main:app --reload --port 8000
   ```
3. Open `http://localhost:8000` for the Ops Console, or `GET /health` for health checks.

## Test Logins & Sandbox

- **TMS Sandbox**: `https://d2fx6o52qv8n2b.cloudfront.net` — create a tenant key via `POST /v1/sandbox/tenants` with `{"name": "your-name"}`.
- **Ops Console**: No login required in pilot mode; open `http://localhost:8000` directly.
- **Automated Eval Hooks** (`ENABLE_EVAL_HOOKS=true`):
  - `POST /api/eval/conversations` with `{"awb", "tms_api_key"}`
  - `POST /api/eval/conversations/{id}/messages` with `{"text"}`

## Feature Status

- [x] **M1** Discovery note (`docs/discovery.md`)
- [x] **M2** TMS client with rate limiting (30 rpm), retries, pagination, and `Idempotency-Key`
- [x] **M3** Multilingual agent (EN, HI, Hinglish, TA), pincode check, confirmation, 1 reminder, polite close
- [x] **M4** Idempotent TMS write-back & per-shipment timeline
- [x] **M5** WhatsApp-style chat & Ops Console with filters, human takeover, and live metrics
- [x] **M6** PII masking, `STOP` opt-out, no-refund/discount guardrails
- [x] **G1/G2** 300-conversation eval harness (`scripts/run_eval.py` — **300/300, 100.0%**) & per-brand config (`app/brand_config.py`)

## Running Tests & Eval Harness

```bash
uv run pytest -v          # 11/11 passing
uv run python scripts/run_eval.py
```

## AI Usage Log

- Used AI coding assistance to scaffold FastAPI endpoints, `TMSClient` retry/idempotency logic, multilingual regex/intent rules, and unit tests.
- Manually verified all TMS API contracts against the sandbox docs, tested idempotency and PII masking with `pytest`, and benchmarked on the 300-conversation pilot dataset.

## Documentation

- [Discovery Note](docs/discovery.md)
- [Architecture](ARCHITECTURE.md)
