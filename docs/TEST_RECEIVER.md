# Optional Razorpay test receiver

Keep the Vercel preview protected. This separate service exposes only GET /health and POST /api/v2/webhooks/razorpay-test. It uses the same signed event handler as the workspace. Deploying it gives Render access to the staging credentials. Only proceed if you approve that hosting arrangement.

1. In [Render](https://dashboard.render.com/), choose New → Blueprint. Connect RevGuard, select development/merchant-workspaces and render.yaml. Review the free web service and branch before applying. Automatic service deploys are off. Manually deploy reviewed revisions.
2. Enter these values privately in Render. Use a dedicated staging Firestore service account with only the required database access. Never copy production credentials, Vercel tokens or live keys.
   - FIRESTORE_PROJECT_ID and FIREBASE_CREDENTIALS_JSON for the same staging database as Preview.
   - RG_TEST_ACCOUNT_ID, RG_TEST_KEY_ID and RG_TEST_KEY_SECRET for the same Razorpay test account.
   - RG_TEST_WEBHOOK_SECRET matching Preview and the test webhook. Keep it separate from the API secret.

   The blueprint sets APP_ENV to staging and RG_TEST_WORKSPACE to demoA. Check that this mapping matches Preview.
3. Open the assigned HTTPS origin with /health appended. Expect {"status":"configured"}. This checks local settings only. A 503 means settings need attention. The root URL returns 404 by design. Free instances can sleep, so warm the service with this check before testing.
4. In Razorpay **Test Mode**, open Account & Settings → Webhooks. Add or edit one webhook. Append /api/v2/webhooks/razorpay-test to the assigned HTTPS origin without query parameters. Enter the same webhook secret. Select only subscription.pending, subscription.halted and subscription.charged.
5. After a new qualifying test event, check for HTTP 200 in delivery logs and open **Verify a test subscription** in the [merchant workspace](MERCHANT_STAGING.md). Check the same subscription ID for the matching event type. Earlier failures may predate the webhook. A pending subscription or a successful health check alone cannot establish delivery. No live payment is needed.

If delivery fails, check the URL, response status and receiver logs by request ID. A 403 can indicate a signature or account mismatch. For 503 check settings, provider availability and staging database access. Keep keys, customer data and payloads out of screenshots. Disable the test webhook before retiring the receiver.
