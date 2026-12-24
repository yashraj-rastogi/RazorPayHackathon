# RevGuard | Subscription recovery

## Portfolio description

What should a merchant do when the same failed renewal arrives twice? I built RevGuard to answer that question at the invoice level. The dashboard groups repeated events into one case and shows whether a bank retry is pending, a merchant should review the invoice, or a payment has been recorded.

I used React for the dashboard, FastAPI for tenant and role checks, and Firestore transactions for duplicate handling. In staging, I imported a pending ₹799 Razorpay test invoice alongside a synthetic ₹799 case. The report showed ₹799 outstanding and ₹0 settled. Separating the two sources prevented the simulation from doubling the balance.

The hardest part was handling retries at two levels. A repeated event ID should return its original result. A new event ID for the same invoice can carry new information, so the system preserves its history while reusing the invoice case. In a local Firestore emulator benchmark, 100 initial submissions and 100 replays produced 100 distinct actions.

## Résumé bullets

- Built a subscription recovery dashboard with React, FastAPI, Firebase Authentication and Firestore, supporting three workspace roles and manual invoice sync through Razorpay Test Mode.
- Implemented transactional deduplication for recurring payment events and verified 100 distinct actions across 200 submissions in a local Firestore emulator benchmark.
- Tested reporting across 1,001 cases and 21 pages, separating simulated invoices, pending retries and recorded settlements.

## 60-second screen recording

Use the standalone demo with fictional invoices. Start on the homepage and hide browser bookmarks and notifications.

| Time | Screen action | Narration |
| --- | --- | --- |
| 0–10 s | Replay the event twice. | “Three notifications came in for a single ₹799 renewal. RevGuard keeps one invoice and one case.” |
| 10–20 s | Choose Bank pays, then STOP. | “A successful bank retry clears the balance. An opt-out stops contact but leaves the balance open.” |
| 20–35 s | Open Explore merchant dashboard. Inspect INV-1042. | “This invoice needs review. The reminder preview stays blocked until I confirm the retry status, recent contact and channel consent.” |
| 35–45 s | Check the unpaid box, choose Granted and No, then Opted out. | “Here is the sample email. With consent withdrawn, the draft disappears.” |
| 45–55 s | Simulate settlement for INV-1042. | “Settling this fictional ₹2,499 invoice reduces the open balance from ₹3,797 to ₹1,298.” |
| 55–60 s | Open Architecture. | “I tested the transaction logic with 100 invoices and 100 replays in the Firestore emulator.” |

## Evidence and limits

[Benchmark and reproduction steps](CASE_STUDY.md) · [Staging guide](MERCHANT_STAGING.md) · [Release checks](RELEASE.md)

Use a signed-out production link only after the release checks pass. The browser demo illustrates the workflow. The benchmark exercises the backend separately. External webhook delivery and customer messaging remain unverified. No real revenue recovery was measured.
