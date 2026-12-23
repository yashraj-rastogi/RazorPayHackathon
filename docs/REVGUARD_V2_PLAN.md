# RevGuard V2 • Recovery workflow and release plan

**Proposed design | 23 December 2026 | Baseline ccb4aae**

The first release should let a recruiter follow one failed renewal to a verified outcome in under three minutes, without entering a phone number or signing up. A separate merchant sandbox should prove the integration against Razorpay test data. No live collection is in scope.

## 1. What to keep and what to change

| Area | Evidence on main | V2 decision |
| --- | --- | --- |
| Operator UI | Dashboard, cases, detail, review and metrics use 13 API paths. Some failures reach only the console. | Keep React and Vite. Add typed API responses, visible errors, stale timestamps, retry controls and route splitting. |
| Ingestion | [Events](../backend/routers/events.py) accepts normalized records. [Webhooks](../backend/routers/webhooks.py) handles payment link completion. | Add verified subscription events, correlate to billing cycle, persist before acknowledging. |
| Diagnosis | Rule-based labels, Gemini fallback, scoring and [policy](../backend/services/policy.py) are separate. | Keep boundaries. Record rule version and evidence. Never let model output authorize outreach or change amounts. |
| Collection | [Recovery](../backend/services/recovery.py) checks for an action and then writes separately. Unknown results do not prevent another attempt. | Reserve an action atomically, reconcile ambiguous results and prohibit blind retries. |
| Messaging | Mock by default. Provider failures can still lead to ACTION_SENT, and explicit STOP depends on AI. | Split link, message and settlement state. Process opt-outs before AI. |
| Storage | Firestore transactions are absent from the main ingestion path. Dashboard reads up to 1,000 cases. | Keep Firestore. Scope records by tenant and compute full-period totals from deduplicated settlement records. |
| Access | No complete merchant authorization layer. Simulation and provider execution share code paths. | Isolate deployments and identities. Enforce role and merchant scope server-side. |
| Packaging | [Vercel configuration](../vercel.json) excludes data used by seed, routes /docs to FastAPI and omits an explicit health route. | Separate demo fixtures from development data. Keep /docs for React, serve OpenAPI under /api. Test actual deployment before moving hosts. |

Baseline tests: frontend build passed with a 705 KB minified entry bundle and seven lint warnings. With the API requirements and test tools, 46 of 48 tests passed. Installing python-multipart locally restored 48 of 48. With a mocked Firestore client the suite was much faster. No verified live payment, WhatsApp delivery or database connectivity is implied.

## 2. Two experiences

### Public demo

Serve a static Vite build with synthetic fixtures and a local adapter implementing the same response contracts as the merchant API. The demo has no provider credentials, server-side payment endpoint or arbitrary phone input. Use session storage, a visible Simulation label on every page and a reset button. Test with network interception to prove no provider or merchant calls. Keep one fixture file shared with backend contract tests.

| Step | What the visitor does | What the interface proves |
| --- | --- | --- |
| 1 | Open Try demo and inspect a ₹799 failed renewal. | A timeline shows failure reason, invoice, provider retry state and why outreach is paused. |
| 2 | Simulate retries ending and confirm the synthetic balance is still due. | A low-confidence diagnosis routes the case to review. The decision panel shows the exact rule. |
| 3 | Approve the case, preview a Hindi or English reminder and simulate payment. | The timeline separates link creation, message acceptance, delivery and payment. |
| 4 | Replay the payment event. | Recovered value stays ₹799, with one settlement and no second message. |
| 5 | Reset or explore STOP and provider timeout scenarios. | STOP prevents further outreach. Unknown link creation remains on hold until reconciled. |

### Merchant sandbox

Sign in with Firebase Auth → accept an invitation or create a workspace → confirm test integration status → receive a sandbox event → inspect evidence → approve or decline eligible cases → reconcile payments. Provision test account mappings server-side. Start with one configured test account per workspace and two isolated fixture tenants for automated tests.

| Role | Permissions |
| --- | --- |
| Owner | Manage members and policy settings, inspect provider readiness and perform operator tasks. |
| Operator | View assigned workspace, review cases and request reconciliation. Cannot change credentials or membership. |
| Viewer | Read masked cases, reports and audit history. No mutations. |

The API verifies the identity token and membership for every merchant request. Never trust a merchant ID supplied in the payload. Deny cross-workspace reads, writes and exports. Keep the Admin SDK and all provider secrets on the server. Deny direct client access to operational Firestore collections.

## 3. Payment lifecycle

1. Verify webhook signatures with the raw body and configured secret. Resolve merchant from the configured integration, validate account and test mode, and reject missing configuration. Store only the necessary normalized fields. Return success after the event is durably recorded. Return a retryable failure for storage outages.
2. Use subscription.pending as a possible failed renewal signal. Repeated signals update the same obligation. While provider retries are possible, hold collection. A generic payment.failed is insufficient without verified subscription and billing-cycle correlation. Unmatched events enter reconciliation.
3. On subscription.charged, verify the matching invoice, amount and currency. Stop further outreach for the settled cycle. Record provider recovery separately. A delayed failure must never reopen a settled invoice.
4. On subscription.halted, fetch authoritative status. Exhausted retries alone do not establish an unpaid invoice. Require a unique outstanding obligation, verified positive balance, no overlapping collection attempt and a supported settlement path. Otherwise hold for review. Do not assume other mandate types behave like cards.
5. Prefer the provider's invoice payment flow where available. A standalone payment link is permitted only in the sandbox for an explicitly mapped obligation with a tested settlement procedure. Recheck balance and consent before dispatch. If invoice settlement cannot be established, keep the link flow simulated.
6. On payment_link.paid, verify account, link ID, payment ID, amount, currency and status against the expected action. Record receipt once. Confirm invoice settlement independently before marking RECOVERED. Track subscription reactivation separately. Flag partial payments, duplicate collections and mismatches for manual resolution.
7. If a provider times out after dispatch, keep the action UNKNOWN. Look up the provider object using a known ID or supported reference lookup. If the result cannot be established, escalate. Do not automatically create a replacement link. If a competing payment arrives, stop messaging and cancel any open link where supported.

### Decision precedence

- Block outreach for opt-out, missing consent, a settled obligation or inactive mandate. Preserve the existing non-recoverable diagnosis rules. Recheck these conditions even after approval.
- Hold for pending provider retries, unresolved correlation, unknown payment state or unresolved previous actions. A reviewer cannot override these holds.
- For otherwise eligible cases, review missing or ambiguous diagnoses, confidence below 0.85, amounts at or above ₹10,000 and attempt counts at or above three. These are existing project defaults, not provider rules. Record boundary tests.
- AUTO means eligible under policy. During the first sandbox rollout require an explicit operator action. Do not schedule automatic bank debits.
- Process exact normalized STOP locally before any Gemini call, persist opt-out and suppress pending sends. A language switch cannot restore consent. Verify Twilio signatures, match sender and account, and never assign an unknown sender to the latest case.

### State and side effects

| Record | States | Invariant |
| --- | --- | --- |
| Case | NEW, WAITING, REVIEW, ELIGIBLE, PENDING, RECOVERED, CLOSED | Keep a separate decision and reason. A late event cannot regress settlement. |
| Link | RESERVED, CREATING, CREATED, UNKNOWN, FAILED, CANCELLED, PAID | One unresolved collection action per invoice. |
| Message | SUPPRESSED, QUEUED, ACCEPTED, SENT, DELIVERED, FAILED, UNKNOWN | Provider acceptance alone cannot establish delivery. |
| Receipt | UNMATCHED, MATCHED, SETTLED, DISPUTED | Only verified settlements contribute to recovered value. |

## 4. Architecture and data

Keep the existing modular FastAPI backend. Vercel serves the frontend. Retain the current Python deployment for the first smoke test. Use a durable Firestore outbox and a worker invoked outside the request. Start with a local worker and emulator. Select a managed worker host only after measuring execution time, cost and scheduling needs. Do not rely on a serverless process staying alive after its response.

Under merchants/{merchantId}, use these collections:

| Collection | Identity and essential fields |
| --- | --- |
| members | uid, role, membership status |
| events | provider + account + event ID, type, received time, processing result |
| cases | stable invoice or validated cycle ID, subscription reference, amount in integer paise, currency, decision, reason, version |
| actions | obligation + operation + generation, state, provider reference, attempt time |
| jobs | action ID, lease expiry, due time, attempts, last error code |
| messages | action ID + channel, provider SID, state, last callback time |
| customers | opaque customer ID, minimized contact data, consent source and timestamp, preferred language |
| settlements | provider + payment ID, obligation, source, verified amount and timestamp |
| audit | immutable event ID, actor, request ID, transition, policy version, timestamp |

Use separate event and obligation keys. Two different delivery IDs can refer to the same invoice. In one Firestore transaction reserve the event, change the case version, append audit evidence and enqueue work. Workers claim jobs by lease. Keep outbound calls outside transactions. An expired lease after dispatch requires reconciliation. Retry read-only checks with bounded backoff. Send exhausted jobs to review.

Use cursor pagination ordered by update time and document ID. Track required indexes in Git. Separate offline evaluation_runs from business metrics. Keep contact details, payment URLs, credentials and raw webhook bodies out of logs and demo fixtures.

**Migration:** start a clean staging project, preserve the current deployment and back up data before migration. Import only records with reliable merchant mappings. Quarantine ambiguous records and never replay historic jobs. Compare counts, totals and duplicate IDs before cutover. Roll back by disabling dispatch, retaining the event journal and restoring the previous read path. Reconcile outstanding actions before resuming.

## 5. API and interface contracts

Keep v1 during migration. Proposed merchant routes below use /api/v2. Require bearer authentication except for signed callbacks and minimal health checks. Commands require an Idempotency-Key header and expectedVersion. Return the prior result for an identical repeat, reject changed payloads with the same key, and serialize transitions by case version.

| Method and route | Input | Success |
| --- | --- | --- |
| GET /health, GET /ready | None | Liveness 200. Readiness 503 if required store or configuration is unavailable. No secret values. |
| GET /me | Identity token | Memberships, roles and active environment |
| GET /cases | status, decision, cursor, limit | Masked items, nextCursor and asOf |
| GET /cases/{id} | Case ID | State, version, amountPaise, evidence, allowedActions |
| GET /cases/{id}/audit | Cursor | Ordered transitions with actor and time |
| POST /cases/{id}/approve or /reject | expectedVersion, reason | Updated decision and version. Approval queues at most one eligible action. |
| POST /cases/{id}/reconcile | expectedVersion, reason | 202 with jobId. Status check only. |
| GET /dashboard | from, to, timezone | Totals by recovery source, count of unmatched receipts, asOf |
| GET /integrations | Owner | Test mode, readiness, last verified event and masked identifiers |
| PATCH /policy | Owner, thresholds, expectedVersion | New policy version and change record |
| POST /webhooks/razorpay/{integrationId} | Signed raw event | 2xx after durable acceptance or verified duplicate |
| POST /webhooks/twilio/{integrationId}/inbound or /status | Signed form data | Empty TwiML or acknowledgement after persistence |

For example, approving a review case with body `{"expectedVersion":4,"reason":"Invoice and outstanding balance verified"}` returns `{"caseId":"demo-799","version":5,"status":"PENDING","jobId":"job-799"}`. A stale command returns 409 with a refresh instruction. Use 401 for missing identity, 403 for disallowed role, 404 for inaccessible cases, 422 for invalid input and 503 for unavailable dependencies. Return a stable error code and request ID. Never return provider exception text.

**Screen design:** desktop navigation for Overview, Cases, Review, Activity and Settings. Collapse tables into cards on phones. Always show environment, last refresh and currency. Put the invoice amount, decision reason and next permitted action above the case timeline. Display audit events in chronological order and explain disabled actions. Prevent duplicate clicks while a request is pending. Provide loading, empty, stale, error and success states. Use text alongside colour, keyboard access and visible focus. Keep evaluation metrics on a separate technical page.

**Reporting:** count each confirmed obligation once. Separate provider self-recovery from RevGuard-assisted payments. For a fixed cohort of eligible failed invoices, divide verified assisted settlements by eligible principal in paise. Show the period, as-of time and denominator. Exclude simulated events, disputes and unverified receipts. Display an empty state for zero denominator. Avoid causal revenue claims without a comparison group.

## 6. Implementation order

Each row is one reviewable PR. Keep later work behind configuration flags until its acceptance checks pass.

| PR | Scope | Acceptance test | Manual step for the owner |
| --- | --- | --- | --- |
| 1D.1 | Consolidate runtime dependencies, add python-multipart, isolate Firestore tests, lock installs and run CI. | All 48 baseline tests pass on a clean install with no cloud access. Build succeeds. Add a form parsing regression test. | None. |
| 1D.2 | Fix API routing, readiness, docs and fixture packaging. Disable public provider actions and simulation endpoints on the merchant backend. | Reload /docs and a case deep link. Confirm API JSON, readiness failure without credentials and no access to live actions. | Confirm the Vercel project root and preview environment. |
| 1E.1 | Firebase identity, workspace roles and server-side scope. | Two fixture tenants cannot see or mutate each other's cases. Viewer mutations fail. Missing webhook configuration fails closed. | Create a staging Firebase project and configure authorized domains and server credentials privately. |
| 1E.2 | Transactional ingestion, action reservations, leases and audit records. | Submit 50 concurrent copies and two different event IDs for one invoice. Expect one obligation, at most one active action and no lost audit events. | Deploy staging indexes after emulator tests. |
| 1F.1 | Razorpay subscription adapter and settlement reconciliation. | Cover pending → charged, pending → halted, late failure, mismatch, duplicate paid callback and timeout after dispatch. No extra links or double counting. | Enable test webhooks and capture sanitized test payloads. Confirm the supported invoice payment path. |
| 1F.2 | Mock delivery, deterministic consent handling, Twilio adapter and Gemini fallback. | STOP works with Gemini offline. Invalid signatures fail. Accepted, failed and delivered remain distinct. Duplicate callbacks are harmless. | Optional Twilio sandbox with a consenting test number. Keep mock mode otherwise. |
| 1G.1 | Public demo and typed UI adapter. | Complete the ₹799 journey in under three minutes on mobile and desktop. Verify network isolation, replay and reset. | Review the preview as a recruiter. |
| 1G.2 | Merchant screens, integration status, pagination and reports. | Test more than 1,000 fixtures, stale approvals, empty/error views and independent settlement totals. | Review a staging report against sandbox records. |
| 1I | Integration tests, monitoring and failure recovery. | Run worker crash and replay drills, record p50/p95, error rate and duplicate actions with dataset size and environment. | Set alert recipients and spending limits before external testing. |
| 1J–K | Deploy the isolated demo, publish architecture notes, video and portfolio case study. | Anonymous walkthrough passes from a fresh browser. Verify every public link and use only measured results. | Approve final demo URL and recorded evidence. |

### Release boundaries

A public demo can ship independently once isolation is proven. Merchant sandbox access stays restricted until authentication, signature verification, concurrency, opt-out and reconciliation tests pass. Defer live billing, automated bank retries, multiple gateways, database migration, predictive ML and real customer outreach. Provider test credentials should stay in host settings, never in frontend variables, commits or screenshots.

### Provider references

- [Razorpay subscription event meanings](https://razorpay.com/docs/webhooks/subscriptions/)
- [Razorpay webhook validation and replay behaviour](https://razorpay.com/docs/webhooks/validate-test/)
- [Razorpay payment link events](https://razorpay.com/docs/webhooks/payment-links/)
- [Twilio request validation](https://www.twilio.com/docs/usage/webhooks/webhooks-security)
- [Twilio message status callbacks](https://www.twilio.com/docs/messaging/api/message-resource)
