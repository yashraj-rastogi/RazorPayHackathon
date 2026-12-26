# RevGuard

**[Open the merchant dashboard](https://rev-gaurd.vercel.app/demo)** · [Watch the 65-second walkthrough](docs/media/RevGuard-Walkthrough.mp4) · [Try the ₹799 simulator](https://rev-gaurd.vercel.app/simulate)

A failed renewal can generate multiple notifications. RevGuard groups them by invoice so a merchant can see when to wait for a bank retry, when to review a reminder and when a payment actually settles the balance.

[![Merchant dashboard showing ₹3,797 outstanding across sample renewals](docs/media/dashboard.jpg)](https://rev-gaurd.vercel.app/demo)

## Try two cases

- **Inspect INV-1042** in the dashboard. Change consent and recent contact to see when a draft is allowed. Simulate settlement to reduce the fictional balance from ₹3,797 to ₹1,298.
- **Choose Bank retries exhausted** in the simulator. Approve a mock reminder, simulate delivery and payment, then match the invoice. Replay the callback. The settled amount stays at ₹799.

Both examples run in the browser with fictional data. No sign-in, real payments or outbound messages are involved.

<details>
<summary>View the reminder checks for INV-1042</summary>

![Invoice inspector with unpaid status, consent and recent contact controls](docs/media/invoice.jpg)

</details>

## How staging handles duplicate events

```mermaid
flowchart TD
    A[React workspace] --> B[FastAPI verifies Firebase identity and role]
    B --> C{Firestore transaction}
    C -->|Known event| D[Return saved result]
    C -->|New event for existing invoice| E[Record receipt and audit entry]
    C -->|New invoice| F[Create case, action and job atomically]
    F --> G[Worker leases synthetic check]
    G --> H[Record result and audit trail]
```

This flow covers synthetic invoice intake. Staging also supports manual Razorpay Test Mode imports. Signed webhook fixtures pass locally. External delivery and a continuously scheduled staging worker remain unverified.

## Evidence

In a [local Firestore emulator run](docs/benchmark.json), eight threads submitted 100 new events and 100 replays. The journal contained **100 distinct actions** with zero request errors. The integration suite also checks competing workers, stale leases and reporting across 1,001 cases on 21 pages.

[Engineering case study](docs/CASE_STUDY.md) · [Reproduce the benchmark](docs/CASE_STUDY.md#reproduce) · [CI runs](https://github.com/yashraj-rastogi/RevGuard/actions/workflows/ci.yml)

## Run locally

Use Node.js 24. The public demo runs without API keys.

```bash
cd frontend
npm ci
npm run dev
```

Open [the dashboard](http://localhost:5173/demo). For offline use, run `npm run demo` in the same directory and open `dist/portable/RevGuard-Demo.html`.

[Staging setup](docs/MERCHANT_STAGING.md) · [Test receiver](docs/TEST_RECEIVER.md) · [Release checks](docs/RELEASE.md) · [Legacy sandbox and API](docs/LEGACY.md) · [Portfolio notes](docs/PORTFOLIO.md)
