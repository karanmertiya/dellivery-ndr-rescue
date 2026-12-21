# Dellivery NDR Rescue — Discovery Note

**Prepared by:** Forward Deployed Engineer (5-Day Placement)  
**Stakeholders:** Ritu Malhotra (Head of Last-Mile Ops), Fatima (NDR Desk Lead), Karan (TMS Engineering)  
**Date:** December 2026

---

## 1. Users & Stakeholders
- **NDR Desk Agents (40-person Gurugram team, led by Fatima):** Currently call customers manually from spreadsheets. Need a live ops console to monitor AI conversations, filter by status/reason/language, and take over edge cases.
- **Head of Last-Mile Ops (Ritu Malhotra):** Needs measurable RTO reduction, fast resolution, and unit economics under **₹10 per rescued shipment**.
- **D2C Brands (2,000+ merchants):** Lose **₹150–₹200** per RTO in two-way freight; sensitive to unauthorized refund/discount promises.
- **End Customers:** Prefer WhatsApp-style chat in **English, Hindi (Devanagari), Hinglish (Roman), or Tamil**.

## 2. Today's Process & Pain Points
1. ~18% of COD orders fail on first delivery attempt (`CUSTOMER_NOT_REACHABLE`, `ADDRESS_ISSUE`, `FUTURE_DELIVERY_REQUESTED`, `CUSTOMER_REFUSED`, `COD_NOT_READY`).
2. Ops team exports NDRs to spreadsheets and calls customers manually.
3. Reach rate is **~35%**, often after the courier has already marked the shipment for RTO.
4. Legacy TMS has a **30 req/min** rate limit, **50/page** pagination, flaky **5xx** responses, and drops webhooks—requiring polling + retries with `Idempotency-Key` to prevent double-booking couriers.

## 3. Success Metrics (4-Week Pilot)
| Metric | Baseline | Pilot Target |
| :--- | :--- | :--- |
| **RTO Rate (pilot brands)** | 31% | **< 24%** |
| **Re-attempt Success Rate** | — | **> 70%** |
| **Median Time to Resolve** | > 2 hours (manual) | **< 2 hours** (outreach < 30 min) |
| **Cost per Rescued Shipment** | Manual desk cost | **< ₹10** |
| **Double-Reschedule Incidents** | Occasional | **0** (enforced via `Idempotency-Key`) |

## 4. Scope & Non-Scope
### In Scope (5-Day Pilot)
- **TMS Integration:** Poller (with pagination, rate-limit token bucket, exponential backoff) + webhook receiver + idempotent write-backs (`reattempt`, `address`, `payment-mode`, `rto`, `opt-out`) + pincode serviceability check.
- **Multilingual AI Agent:** Reason-specific openers and structured outcome collection in English, Hindi, Hinglish, and Tamil; confirmation before write-back; 1 reminder on no-reply then handoff to ops; polite close on abuse/refusal.
- **Safety & Compliance:** PII masking (phone, address) before LLM prompts/logs; strict no-refund/no-discount guardrail; immediate `STOP` opt-out.
- **Ops Console & WhatsApp-Style Chat:** Live shipment list with filters, conversation view, human takeover, per-shipment timeline, and live metrics.
- **Brand Config & Eval Harness:** Per-brand tone/allowed actions/languages and 300-conversation evaluation harness.

### Out of Scope (v1)
- Outbound voice calls for non-responders (logged as future phase).
- Direct payment gateway integration (TMS sends the prepaid link).
- Autonomous refund, discount, or free-delivery approvals.

## 5. Key Risks & Mitigations
| Risk | Impact | Mitigation |
| :--- | :--- | :--- |
| **Lost write response / 500s on TMS** | Double-booked re-attempt; courier penalty | Deterministic `Idempotency-Key` per `(awb, action, payload_hash)` + retry with backoff. |
| **PII leakage to third-party LLM** | Legal/compliance violation | Mask phone numbers and street addresses before LLM calls and in all logs. |
| **Invalid dates or unserviceable pincodes** | TMS rejects write-back; wasted slot | Validate IST dates (today to +3 days, no Sundays) and call `GET /v1/pincodes/{pincode}` before address update. |
| **Unauthorized promises** | Brand bills Dellivery | System prompt + output guardrail blocking refund/discount/free-delivery commitments. |
