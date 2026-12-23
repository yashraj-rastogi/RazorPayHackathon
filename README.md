# RevGuard

> AI-powered recovery controller for failed recurring payments and UPI mandate auto-debits.

**Deadline**: 5 September 2026 | **Hackathon**: Razorpay BUILDATHON

---

## Problem Statement

Recurring payments fail. Banks time out, funds run low, mandates lapse. In fact, **over 40% of subscription churn is involuntary** — caused by technical glitches rather than customer intent to cancel.

- **For Businesses:** Each failure is silent revenue leakage. Most merchants lack an automated, safe system to recover it without expensive human call centers or spamming customers.
- **For Everyday Consumers:** Subscribers face abrupt service interruptions (e.g. EdTech access locked, health insurance lapsing, OTT suspended) followed by aggressive, robotic collection emails.

RevGuard is an intelligent recovery controller that monitors failed recurring debits, diagnoses the root cause, and automatically recovers safe cases via Razorpay Payment Links on WhatsApp while routing uncertain or high-value cases to a human review queue.

---

## Ecosystem Architecture & Real-World Data Sourcing

RevGuard is **B2B middleware** designed for merchants running recurring billing and UPI Autopay on Razorpay:

- **Where do we get failed payment data?**  
  Directly from Razorpay's Core Gateway via automated webhooks (`POST /api/v1/webhooks/razorpay` on events like `payment.failed`, `subscription.charged_failed`). The payload supplies transaction amount, exact failure code, attempt count, and subscription ID.
- **How do we get the customer's WhatsApp number?**  
  Captured during the customer's initial signup and mandate checkout on the merchant app. Razorpay's webhook delivers the customer's registered phone number (`contact` in E.164 format) alongside their explicit regulatory WhatsApp notification consent (`whatsapp_opt_in: true`).
- **How does RevGuard protect the everyday consumer?**
  1. **Zero Service Disruption:** Recovers failed debits before subscriptions get abruptly terminated.
  2. **Empathetic, Non-Aggressive Communication:** Generates polite, transparent messages in English, Hindi, or Hinglish on WhatsApp explaining *why* the auto-debit failed.
  3. **1-Click WhatsApp Resolution:** Delivers a secure Razorpay Payment Link for instant 10-second payment via Google Pay, PhonePe, or UPI.
  4. **Consumer Autonomy & Consent:** Replying `"STOP"` immediately blocks outreach and suppresses further charges.

👉 *Read the full [Business, Consumer & Data Architecture Guide](docs/business-and-data-architecture.md) for sequence diagrams and payload structures.*

---

## Architecture

```mermaid
flowchart TD
    A["⚡ Recurring Payment Failure<br/>(UPI Autopay / Subscription)"] --> B["Layer A — Ingestion<br/>Idempotency check · event_id dedup"]
    B --> C{"Layer B — Diagnosis"}
    C -->|Known Code| D["Deterministic Mapping Table<br/>(No AI call)"]
    C -->|Ambiguous Code| E["Gemini Prompt A<br/>Structured JSON output"]
    C -->|Gemini Unavailable| F["Fallback → unknown bucket<br/>confidence: 0.5"]
    D --> G["Layer C — Scoring<br/>priority = amount × recovery_probability"]
    E --> G
    F --> G
    G --> H{"Layer D — Policy Engine<br/>(Deterministic Rules)"}
    H -->|"Payment OK / Opted Out / Mandate Dead"| I["🚫 BLOCKED"]
    H -->|"Low Confidence / High Amount / Retries ≥ 3"| J["👁 QUEUE_FOR_REVIEW"]
    H -->|"All Checks Pass"| K["✅ AUTO"]
    K --> L["Layer E — Recovery Action<br/>Razorpay Payment Link + Gemini Message"]
    L --> M["📱 WhatsApp Outreach<br/>(Twilio / Mock)"]
    M --> N["Layer F — Webhook Verification<br/>payment_link.paid → RECOVERED"]
    N --> O["Layer G — Audit Trail<br/>Append-only · Actor stamps"]
    J --> O
    I --> O
```

### AI Judgment: Where Gemini Is Used

| Prompt | Purpose | What it may NOT do |
|---|---|---|
| A — Diagnose Failure | Classify ambiguous gateway messages | Override policy thresholds |
| B — Recovery Message | Generate customer-facing WhatsApp text (EN / HI / Hinglish) | Invent fees or deadlines |
| C — Reply Intent | Extract intent from customer replies | Trigger financial actions |

**Core thesis**: AI handles ambiguity; deterministic software handles financial correctness.

---

## Policy Engine

All thresholds are centralized in `backend/config.py`:

| Threshold | Default | Override |
|---|---|---|
| Min confidence for AUTO | 0.85 | `POLICY_MIN_CONFIDENCE_AUTO` |
| Max amount for AUTO | Rs.10,000 (1,000,000 paise) | `POLICY_MAX_AMOUNT_AUTO` |
| Max retries for AUTO | 3 | `POLICY_MAX_RETRY_AUTO` |

BLOCKED checks always run before QUEUE_FOR_REVIEW checks.

---

## Setup

### Prerequisites

- Python 3.12
- Node.js 24
- Firebase project with Firestore enabled
- Razorpay Test Mode account
- Gemini API key (Google AI Studio)

### Backend

```bash
# From the repository root, using Python 3.12
python -m venv .venv
source .venv/bin/activate  # Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt

# For local server use only, copy .env.example to .env if missing
# and supply sandbox credentials. Never commit .env.

# Start backend
uvicorn backend.main:app --reload --port 8000
```

### Frontend

```bash
cd frontend
npm ci
npm run dev
# → http://localhost:5173
```

### Dataset Generation

```bash
python data/generator.py --seed 42 --count 250 --out data/generated/v1.json
# Re-running with same seed produces identical output (reproducible)
```

### Evaluation

```bash
python evaluation/evaluate.py \
  --dataset data/generated/v1.json \
  --labels evaluation/labels.json \
  --out evaluation/results_v1.json \
  --firestore    # Optional: stores results to Firestore for Metrics screen
```

### Running Tests

```bash
# From the root with the development environment activated
python -m pip check
python -m pytest -q
# Run one suite
python -m pytest backend/tests/test_webhook.py -v

# With Node 24
cd frontend
npm ci
npm run lint -- --deny-warnings
npm run build
```

Unit tests use a mock Firestore client and block network sockets. No provider
credentials are required. API and local installs share the pinned root requirements
with extra development constraints. Update both files when changing dependencies and verify
both installs in fresh environments.

---

## Deployment and local testing

Production builds and the default development UI show three synthetic cases.
Open `/cases/demo-799` to inspect the review decision, then select Audit Trail.
No credentials are required. This is a read-only preview. The interactive demo
and authenticated merchant workspace are planned separately.

| Path | Expected response |
| --- | --- |
| /docs | React product guide, including on a direct reload |
| /api/docs | FastAPI Swagger UI |
| /api/openapi.json | API schema |
| /api/health or /health | 200 when FastAPI responds, without touching Firestore |
| /api/ready | 200 after a successful Firestore read or 503 when unavailable |
| /api/v1/* | Operational routes disabled by default, including webhooks |

Readiness checks the database only. A 503 is expected on a demo-only deployment
without Firebase credentials. Do not provision production secrets for a preview.
The probe reads one document per call. Use sparingly.

To exercise legacy routes, use a dedicated local emulator or disposable test
project, mock messaging and test provider credentials. On the backend set
`APP_ENV=development` and `ENABLE_LOCAL_SANDBOX=1`. Set `VITE_LOCAL_SANDBOX=1`
in frontend/.env and restart both servers. Bind only to loopback. Never expose
this unauthenticated development server through a tunnel. Production builds
ignore the frontend switch. Vercel preview and production runtimes deny
operational endpoints even if local opt-in is accidentally enabled.

Local seeding accepts 1–250 generated events per request. The generator ships
without the pre-generated data files. The root POST alias has been removed.
Provider callbacks must stay disabled on hosted deployments until verified
merchant mapping, consent and authentication are implemented.

---

## API Reference

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/api/v1/dashboard/summary` | Live financial summary |
| GET | `/api/v1/cases` | List cases (filter by decision/status) |
| GET | `/api/v1/cases/{id}` | Case detail |
| POST | `/api/v1/events` | Ingest revenue event |
| POST | `/api/v1/events/seed` | Seed synthetic data |
| POST | `/api/v1/cases/{id}/recover` | Execute recovery |
| POST | `/api/v1/cases/{id}/approve` | Approve review case |
| POST | `/api/v1/cases/{id}/reject` | Reject review case |
| GET | `/api/v1/cases/{id}/audit` | Audit trail |
| GET | `/api/v1/cases/{id}/message` | Message preview |
| GET | `/api/v1/metrics` | Evaluation metrics |
| POST | `/api/v1/simulate/failure` | Demo failure injection |
| POST | `/api/v1/simulate/pitch-scenario` | 1-click judge demo sequence |
| POST | `/api/v1/webhooks/razorpay` | Razorpay webhook receiver |
| POST | `/api/v1/webhooks/twilio-reply` | Inbound WhatsApp reply handler |

Full interactive docs at: `http://localhost:8000/api/docs`

---

## Failure Recovery Story

See `docs/engineering-log.md` for day-by-day decisions.

Key engineering decisions:
- **Idempotency**: Every recovery action has a deterministic SHA-256 key. Double-clicking "Recover" is safe.
- **Webhook ambiguity**: We always return HTTP 200 to Razorpay — even for unknown payment links. Non-2xx causes Razorpay to retry and can trigger duplicate recoveries.
- **AI timeout**: If Gemini is unavailable, known codes still get deterministic diagnosis. Unknown codes go to QUEUE_FOR_REVIEW. The system never silently guesses.
- **Financial correctness**: Amounts are always integers in paise. Rupee display is only in the UI layer. Gemini never sees raw amounts and never makes financial decisions.

---

## Known Limitations

- Customer reply handling (Prompt C) requires an active Twilio WhatsApp inbox or equivalent.
- Evaluation accuracy depends on ground truth labels — ambiguous `unknown` bucket cases may be labeled conservatively.
- Firestore compound index on `provider_reference` must be created manually in the Firebase Console for webhook lookup.

---

## Future Scope

- Real-time webhook → dashboard push via Firebase Realtime listeners
- Twilio WhatsApp production integration
- Multi-merchant support with per-merchant policy overrides
- Retry scheduling for UNKNOWN action states
- A/B testing of recovery message templates

## Merchant staging

See [Firebase setup and verification](docs/MERCHANT_STAGING.md) for the isolated /merchant preview.
