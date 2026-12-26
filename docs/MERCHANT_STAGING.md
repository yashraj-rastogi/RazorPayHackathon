# Merchant staging verification

Use a dedicated Firebase staging project with synthetic cases only. Never connect this preview to a production database. Leave the existing public demo and v1 sandbox settings unchanged.

1. Register a web app, enable Authentication → Email/Password, add the branch preview hostname under authorized domains and create Firestore in locked mode. Publish the rules in [firestore.staging.rules](../firestore.staging.rules) only to this dedicated project. Server SDK permissions come from IAM. Use a dedicated server identity with Firestore data access only.
2. In Vercel → Settings → Environment Variables, scope these to Preview and branch `development/merchant-workspaces` only. Set `APP_ENV=staging`, `FIRESTORE_PROJECT_ID`, `VITE_FIREBASE_API_KEY` (public Firebase web config key), and `FIREBASE_CREDENTIALS_JSON` (raw service account JSON, sensitive, server only). Use the same staging project for all values. Never put the service account into a VITE variable, GitHub, or chat. Redeploy this branch.
3. Visit /merchant, register a test account and verify the email. In Firebase Authentication copy its UID. An administrator must create the following documents in Firestore. Use the indicated field types.

| Document path | Fields |
| --- | --- |
| rgMembers/UID | workspaceId string demoA, role string operator, active boolean true |
| rgWorkspaces/demoA/cases/sample | amountPaise integer 79900, version integer 1, status string OPEN |
| rgWorkspaces/demoB/cases/privateB | amountPaise integer 10000, version integer 1, status string OPEN |

4. Sign in. Only sample should appear. Save one review. Confirm version 2 and one record in the reviews subcollection. Set role to viewer and refresh. The form should disappear. Set active to false and sign in again to confirm denial. Repeat with a separate user assigned to demoB. Never reassign an active user between workspaces during a session.
5. For local browser verification build with `VITE_FIREBASE_API_KEY=fixture npm run build` from frontend, serve via `npm run preview -- --port 4199`, then run `python tests/merchant.py` with Playwright Chromium installed. Requests are intercepted. Never deploy the fixture build.

The staging API accepts verified Firebase email/password ID tokens. It checks membership on every request. One membership per UID is supported. Signing out clears in-memory state. Tokens expire without refresh. Disabling a Firebase account alone does not invalidate an issued token immediately, so deactivate membership for immediate API denial. Owner and operator can append review notes. Viewer has read access. No note triggers outreach, settlement or approval. Only the first 50 cases are shown. No payment or messaging credentials are required.

## Duplicate delivery exercise

With an active owner account, open /merchant and select **Run ₹799 test** twice. Each click delivers a distinct synthetic event for the same invoice. Expect one case named test-demo799 and two entries in its history. Repeating an identical event ID through POST /api/v2/sandbox/events returns its original result. An example body is `{"invoiceId":"demo799","eventId":"example-1","amountPaise":79900}`. Changed amounts return 409. This route requires a verified owner token and has no provider connection.

Each new invoice reserves one read-only check. Jobs stay queued on Vercel. The local emulator suite exercises the worker, expiry, retry backoff, exhaustion and completion. Run it with the Java emulator command and environment in .github/workflows/ci.yml. No composite index or hosted worker is needed at this stage. Reviews and accepted events append immutable audit entries via the server. The history endpoint returns the latest 50 transitions without private notes.

## Razorpay test subscriptions

For the read-only connection check, Vercel Preview can reuse RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET when the ID starts with rzp_test_ and neither dedicated key variable is set. The check defaults to the demoA owner on Preview. It needs no webhook configuration. A partial or live dedicated pair blocks the check. Production stays disabled.

Use a single isolated test account for this workspace. The callback requires an explicit account, workspace and separate test signing secret. The two dedicated API variables below override the existing pair together. Keep these server-only and redeploy the preview after changes.

| Variable | Value |
| --- | --- |
| RG_TEST_ACCOUNT_ID | Account ID from the test webhook envelope, beginning with acc_ |
| RG_TEST_WORKSPACE | demoA |
| RG_TEST_KEY_ID | Test API key ID beginning with rzp_test_ |
| RG_TEST_KEY_SECRET | Corresponding private test API secret |
| RG_TEST_WEBHOOK_SECRET | A separate high-entropy secret used exclusively for this test webhook |

As owner, select **Check Razorpay test connection**. This reads at most one subscription. On a 401 it can compare access to one test payment with the same credentials. Both responses are discarded. Only the owner sees the selected variable name and last four key ID characters on authentication failure. A successful check verifies API access only. It cannot validate the account mapping, webhook signature or public delivery.

The callback is POST /api/v2/webhooks/razorpay-test. Subscribe only to subscription.pending, subscription.halted and subscription.charged in test mode. Use a dedicated staging endpoint reachable by the provider. An interactive Vercel login blocks callbacks. Keep preview protection enabled and never paste project-wide bypass tokens into callback URLs. Do not configure the callback until dedicated delivery access is available.

The server verifies the raw signature, checks the configured account and queries Razorpay with test keys. Webhook envelopes may omit mode, so never reuse the signing secret in live mode. Unmatched events go to rgWorkspaces/demoA/reconciliation. Provider payments are separate from recovery totals. No link creation, mandate retry, cancellation, refund or messaging is enabled. Verify the actual invoice fields and signed callbacks in staging before relying on results.

## Verify a subscription without another charge

In /merchant, sign in as the mapped owner. Open **Verify a test subscription**, enter the subscription ID starting with sub_ and select **Check subscription status**. The server reads the current Razorpay test status and lists distinct recorded event types from this workspace for the configured account and subscription. This does not create a charge, retry a payment, import events or change an invoice. Events can span multiple billing cycles. A pending status alone does not prove webhook delivery. Missing webhook settings leave delivery unverified.

For a protected preview, see the [optional standalone test receiver](TEST_RECEIVER.md).

### Manual invoice sync

As the mapped staging owner, open **Verify a test subscription**, enter a test subscription ID and select **Sync with Razorpay**. Set RG_TEST_ACCOUNT_ID and RG_TEST_WORKSPACE explicitly alongside the matching test API keys. This works without a webhook secret or public receiver.

A pending or halted subscription needs exactly one issued, fully outstanding INR invoice among fewer than 100 invoices. Pending creates RETRY_PENDING and halted creates REVIEW. Sync can escalate RETRY_PENDING to REVIEW. Repeat imports use the same account and invoice identifier. Sync does not close paid cases, initiate payments, send messages, record webhook evidence or credit recovered revenue. Use **Check subscription status** for a read-only lookup. Verify signed webhook delivery separately before demonstrating automation.

### Reading the workspace report

**Workspace report** calculates outstanding Razorpay test invoice value across all pages. Each bar shows its share of the saved outstanding amount. REVIEW and RETRY_PENDING are separate groups. Synthetic cases, paid invoices and unmatched events contribute nothing to these balances. The settlement figures come from the settlement journal. Neither figure establishes incremental recovery.

Case recommendations are status-based rules. No action runs automatically. Manual sync cannot confirm settlement, so saved balances may be stale. Confirm the current invoice in Razorpay before acting. Reopen the report to recalculate from Firestore.

### Walkthrough without credentials

Open /demo. Filter by Awaiting retry, search for 1035 and clear the filters. Simulate settlement of INV-1042 and inspect its timeline. The sample balance falls from ₹3,797 to ₹1,298. Reset restores the original invoices. The demo uses in-memory data and performs no API calls.

The signed-in queue searches loaded pages only. Review first orders provider review cases before pending, paid and simulated cases. The workspace report remains independent of filters.

### Dashboard and reminder policy

The overview loads on sign-in. Use Workspace report to retry or recalculate. Value and Count switch the open-invoice breakdown between shares of outstanding paise and shares of open invoices. The denominator excludes simulations and settled invoices. No live revenue trends are inferred. Test actions are under Settings & test tools.

Select Inspect for full identifiers, version, advice and activity. In /demo, inspect INV-1042. For a draft, confirm no retries remain and the invoice is unpaid, choose a channel, grant simulated consent and specify no reminder within 24 hours. Switching channels clears consent. Try opting out and confirm the draft disappears.

The 24-hour window is a demo policy assumption. These controls model scenarios only. They never store or verify actual consent, contact a customer or authorize a payment. Closing the case resets inputs. Viewers cannot open the merchant draft controls. Any future delivery service must independently check authoritative consent, opt-outs, payment state and contact history server-side.

## Run the synthetic review worker

Use a separate scheduled process on the reviewed revision with the backend requirements installed. The public Vercel app never starts this process. Supply APP_ENV=staging, RG_TEST_WORKSPACE, FIRESTORE_PROJECT_ID and a matching staging FIREBASE_CREDENTIALS_JSON through the host's private environment. Leave FIRESTORE_EMULATOR_HOST unset on staging. No Razorpay or messaging secrets are needed.

Run `python -m backend.review_worker` once after submitting a synthetic invoice. Check for one DONE result and the matching audit entry. Repeat immediately with no other pending jobs and expect an empty JSON object. A pass attempts up to 25 checks, including expired leases. Failed checks become eligible after backoff and reach REVIEW after three attempts. Schedule subsequent passes only on the dedicated staging workspace. Stop the schedule to pause processing.

The emulator suite launches this command twice as a subprocess. A hosted staging run still requires separate verification.
