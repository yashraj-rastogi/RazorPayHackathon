# RevGuard release checks

## Share the standalone demo

With Node 24, run `npm ci` and `npm run demo` in frontend. Open `dist/portable/RevGuard-Demo.html` in a modern browser. CI builds the same file as the RevGuard-Demo artifact. Download and extract the artifact before opening the HTML. Keep the project’s Preview URL out of public applications while Vercel requires authentication.

The standalone build uses hash navigation and includes the homepage, example invoices, simulation, dashboard and architecture. It excludes merchant sign-in, provider clients and network fonts. The GitHub link intentionally opens an external site. The simulation works offline. Reloading clears its state.

## Before a hosted demo release

1. Confirm the commit passed both CI jobs. Record the last known good deployment and commit for rollback.
2. Keep staging credentials scoped to Preview. Confirm the hosted production build receives VERCEL_ENV=production. CI injects a synthetic Firebase marker and fails if it appears in the production bundle.
3. Review the staging workspace separately. The owner’s synthetic test must leave one case after two clicks. Keep real provider callbacks and outbound messaging disabled until independent verification.
4. After release approval, check the production URL from a signed-out browser. Load /, /demo, /simulate, /cockpit, /cases/demo-799 and /docs directly. Confirm the merchant form is absent, the dashboard filters work, the STOP branch sends zero reminders, and the replay leaves one settlement.
5. Confirm /api/health returns 200. The standalone demo has no backend dependency. A database-free deployment can return 503 on /api/ready. Use that probe only for environments that require Firestore.

## Signed delivery checkpoint

Run the Firestore emulator job before connecting a hosted receiver. Its isolated receiver test posts signed fixtures through HTTP, rejects altered bodies, replays pending and charged events, and checks one settlement and zero reminder credit. Provider responses are mocked. This does not test public reachability, the configured secret or actual Razorpay delivery.

When ready, follow [the staging receiver guide](TEST_RECEIVER.md). Use a new Test Mode event for a known invoice. Verify the matching event type in the workspace and compare invoice currency, amount, payment status and audit history before claiming automated reconciliation. Keep the provider callback disabled in production. Disable the staging webhook before taking down the receiver.

## Monitor failures

API health, readiness and v2 requests emit a revguard.request JSON record with request_id, registered route template, status and duration_ms. The owner connection probe can also emit a diagnostic code. Copy the X-Request-ID response header or the on-screen reference to locate a request. Application timing ends when the server response is prepared. It excludes the browser and network transfer.

- For repeated 5xx responses, identify the route and deployment. Check Firestore readiness for staging. Compare the last working revision before changing configuration.
- For requests taking at least 2 seconds, inspect the warning records and separate database reads from provider calls. This is a logging threshold, not a performance guarantee.
- For Razorpay Subscriptions 401 with successful Payments access, retain the test pair and confirm product access with the provider. Never attach credentials or raw customer events to a support ticket.
- If production unexpectedly shows merchant login or accepts a staging operation, restore the prior deployment, isolate the affected configuration and investigate before publishing again. Preserve the event journal. Do not replay outstanding jobs automatically.

No automated paging destination is configured. Configure alert recipients and spending limits before operating external workers.
