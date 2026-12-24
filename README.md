# RevGuard

RevGuard is a recurring-payment recovery prototype. It tracks failed renewals, separates bank retries from merchant reminders, and records settlement evidence.

[Portfolio walkthrough](docs/PORTFOLIO.md) · [Engineering case study](docs/CASE_STUDY.md) · [Reproduce the benchmark](docs/CASE_STUDY.md#reproduce) · [Staging guide](docs/MERCHANT_STAGING.md)

## Explore the merchant dashboard

Select **Explore merchant dashboard** on the homepage. Inspect INV-1042 to see how retry status, opt-outs and recent contact affect a reminder draft. Simulate settlement and watch the fictional outstanding balance fall from ₹3,797 to ₹1,298. Reset to repeat.

The demo runs entirely in the browser. A separate staging workspace imports eligible Razorpay test invoices on demand. External webhook delivery remains unverified. No live payments or customer messages are initiated by either walkthrough.

## Try the ₹799 walkthrough

**Offline option** — Run `npm ci` followed by `npm run demo` inside `frontend`, then open `dist/portable/RevGuard-Demo.html`. See [release and monitoring checks](docs/RELEASE.md).

Run the demo with Node.js 24. No backend or API keys are needed.

```bash
cd frontend
npm ci
npm run dev
```

Open [the local demo](http://localhost:5173/simulate).

Choose **Bank retries exhausted**, approve a mock reminder, simulate delivery and payment, then confirm the invoice match. Replay the callback to see why the total stays at ₹799. Reset and try a successful bank retry or a STOP reply.

| Environment | What runs |
| --- | --- |
| Public demo | In-memory simulation and a separate read-only dashboard. No sign-in, payment, messaging or model calls. |
| [Merchant staging](docs/MERCHANT_STAGING.md) | Firebase sign-in, isolated Firestore workspaces, synthetic events and audit history. Manual Razorpay Test Mode sync and saved invoice analytics. Signed callbacks are tested with fixtures. |
| Local sandbox | Legacy v1 routes disabled by default. Use fixtures and mock messaging. Optional Twilio and Gemini adapters require separate setup. |

## Verification highlights

- 100 new events and 100 replays produced 100 distinct actions with no request errors in one local Firestore emulator run.
- The integration suite covers duplicate events, worker contention and 1,001 cases across 21 pages.
- Browser tests exercise the demo at 390 px and 1,366 px and reject unexpected API requests.

## Local messaging checks

Install `requirements-dev.txt` for the Twilio request validator. For signed sandbox callbacks set TWILIO_CALLBACK_BASE to the exact HTTPS origin of a dedicated test receiver, with no path or query. Route only the two callback paths to the local sandbox. Never expose the rest of the v1 API. The reply and delivery paths are `/api/v1/webhooks/twilio-reply` and `/api/v1/webhooks/twilio-status`. The sandbox requires a single consenting test customer matching TWILIO_TEST_PHONE_OVERRIDE and a configured WhatsApp sender. Keep MESSAGING_PROVIDER set to mock for offline tests. STOP disables outreach, independent of the model. It does not cancel a subscription.

The following sections document the original hackathon prototype. See the [v2 development plan](docs/REVGUARD_V2_PLAN.md) for current scope.

## Legacy v1 architecture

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

### Local sandbox prerequisites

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
node --test tests/simulation.test.js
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
No credentials are required for the sample dashboard or interactive simulation. The merchant workspace requires separate staging configuration.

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
legacy v1 endpoints even if local opt-in is accidentally enabled.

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
