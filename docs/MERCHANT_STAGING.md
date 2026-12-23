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
