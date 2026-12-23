# AI Walkthrough Prep Notes — Dellivery NDR Rescue

## 1. Role-Play: Explaining a Wrong Reschedule / Double-Booking to Ritu (Ops Head)
- **What happened in legacy systems:** When the TMS drops a write response or returns a 500 after processing, a naive retry creates a duplicate reschedule, penalizing the courier.
- **How our system prevents it:**
  1. Every TMS write (`reattempt`, `address`, `payment-mode`, `rto`, `opt-out`) sends a deterministic `Idempotency-Key` (`sha256(awb + action + canonical_payload)`), so retries are safely deduplicated by the TMS.
  2. The agent always **confirms the structured action back** to the customer before writing to the TMS.
  3. Re-attempt dates are validated in **IST** (today to +3 days ahead, automatically skipping Sundays).

## 2. Scoping Trade-Offs (5-Day Pilot)
- **In-memory state vs Postgres/Redis:** Used in-memory `CONVERSATIONS` for zero-ops 5-day pilot speed; trivial to swap for Redis/Postgres in production.
- **Deterministic multilingual parser + Gemini 2.5 Flash fallback:** Keeps common flows at **₹0.00/shipment** and <50ms latency while using Gemini Flash (~₹0.05/shipment, well under the ₹10 target) for free-form edge cases.
- **Outbound voice:** Added a simulated voice-fallback trigger (`POST /api/conversations/{id}/voice-fallback`) in the Ops Console; full telephony (Twilio/Exotel) is scoped for Phase 2.

## 3. Week 1 Rollout Metrics
- **RTO Rate:** Track pilot brands from **31% → <24%**.
- **Re-attempt Success Rate:** Target **>70%** on rescheduled deliveries.
- **Median Time to Resolve:** Target **<2 hours** (with first outreach <30 min).
- **Unit Economics:** Cost per rescued shipment **<₹10**.
- **Safety & Escalation:** Opt-out (`STOP`) rate, human-takeover rate, and zero PII/promise violations.
