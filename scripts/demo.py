from __future__ import annotations

import sys
import httpx


def main() -> None:
    base = sys.argv[1] if len(sys.argv) > 1 else "https://dellivery-ndr-rescue-silk.vercel.app"
    print(f"Running live demo against {base}\n")

    seed = httpx.post(f"{base}/api/demo/seed", timeout=15)
    print(f"Seeded demo NDRs: {seed.status_code} {seed.json()}")

    convs = httpx.get(f"{base}/api/conversations", timeout=15).json()
    if not convs:
        print("No conversations returned (serverless instance cold-started); re-run.")
        return

    cid = convs[0]["conversation_id"]
    print(f"\n--- Demo 1: Hinglish Re-attempt ({convs[0]['awb']}) ---")
    for msg in ["Main ghar pe nahi tha, parso subah theek hai", "Haan sahi hai"]:
        r = httpx.post(f"{base}/api/eval/conversations/{cid}/messages", json={"text": msg}, timeout=15).json()
        print(f"Customer: {msg}")
        print(f"Agent:    {r['messages'][0]['text']}")

    if len(convs) > 1:
        cid2 = convs[1]["conversation_id"]
        print(f"\n--- Demo 2: STOP Opt-out ({convs[1]['awb']}) ---")
        r = httpx.post(f"{base}/api/eval/conversations/{cid2}/messages", json={"text": "STOP"}, timeout=15).json()
        print("Customer: STOP")
        print(f"Agent:    {r['messages'][0]['text']}")

    metrics = httpx.get(f"{base}/api/metrics", timeout=15).json()
    print(f"\nLive Metrics: {metrics}")


if __name__ == "__main__":
    main()
