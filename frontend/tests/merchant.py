"""Run against a preview built with VITE_FIREBASE_API_KEY=fixture."""
import os
from playwright.sync_api import sync_playwright

base = "http://127.0.0.1:4199"
with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=os.getenv("CHROME_BIN"))
    for role in ("viewer", "operator", "owner"):
        page = browser.new_page(viewport={"width": 390, "height": 820})
        page.set_default_timeout(4000)

        failures = [503]

        def respond(route):
            req = route.request
            if req.url.startswith("https://identitytoolkit.googleapis.com/"):
                return route.fulfill(json={"idToken": "fixture", "expiresIn": "3600"})
            if req.url.startswith(base + "/api/"):
                assert req.headers["authorization"] == "Bearer fixture"
                if req.url.endswith("/integrations/razorpay-test/sync"):
                    assert role == "owner" and req.post_data_json == {"subscriptionId": "sub_A"}
                    return route.fulfill(json=dict(result="IMPORTED", status="RETRY_PENDING"))
                if req.url.endswith("/integrations/razorpay-test/lookup"):
                    assert role == "owner" and req.post_data_json == {"subscriptionId": "sub_A"}
                    return route.fulfill(json=dict(status="pending", webhookConfigured=True,
                                                   received=["subscription.pending"]))
                if req.url.endswith("/integrations/razorpay-test"):
                    return route.fulfill(status=503, json={"code": "both_rejected", "probe": {"source": "RG_TEST_KEY_ID", "suffix": "abcd"}, "requestId": "a"*32})
                if req.url.endswith("/report"):
                    if failures:
                        return route.fulfill(status=failures.pop(), json={"requestId": "b"*32, "detail": "private"})
                    return route.fulfill(json=dict(cases=4, synthetic=1, review=dict(quantity=1, paise=79900),
                                                    pending=dict(quantity=1, paise=20100), unmatched=0,
                                                    providerPaise=15000, reminderPaise=0))
                if req.url.endswith("/cases?cursor=sample"):
                    return route.fulfill(json={"items": [
                        dict(id="second", version=2, amountPaise=15000, status="PROVIDER_PAID", source="razorpay_test")]})
                if req.url.endswith("/me"):
                    return route.fulfill(json={"workspaceId": "demo", "role": role})
                if req.url.endswith("/sandbox/events"):
                    assert role == "owner" and req.post_data_json["amountPaise"] == 79900
                    return route.fulfill(json={"outcome": "RESERVED"})
                if req.url.endswith("/audit"):
                    return route.fulfill(json={"items": [
                        dict(transition="RESERVED", actor="merchant", at="2026-01-01T00:00:00Z")]})
                if req.url.endswith("/reviews"):
                    assert req.headers["idempotency-key"]
                    assert req.post_data_json == {"reason": "Checked", "expectedVersion": 1}
                    return route.fulfill(json={"version": 2})
                return route.fulfill(json={"nextCursor": "sample", "items": [
                    dict(id="sample", version=1, amountPaise=79900, status="REVIEW", source="synthetic")]})
            if req.url.startswith(base + "/"):
                return route.continue_()
            route.abort()

        page.route("**/*", respond)
        page.goto(base + "/merchant")
        for operation in ("Create account", "Sign in"):
            page.get_by_label("Email", exact=True).fill("fixture@example.org")
            page.get_by_label("Password").fill("fixture-only")
            page.get_by_role("button", name=operation, exact=True).click()
            if operation == "Create account":
                page.get_by_text("Check your inbox").wait_for()
        page.get_by_text("₹799.00").wait_for()
        page.get_by_text("Workspace report failed (HTTP 503). Retry the report. Reference " + "b"*32).wait_for()
        assert "private" not in page.locator("body").inner_text()
        page.get_by_text("Workspace report", exact=True).click()
        page.get_by_text("4 cases · 1 synthetic").wait_for()
        page.get_by_text("₹1,000.00", exact=True).wait_for()
        button = page.get_by_text("Run ₹799 test")
        if role == "owner":
            page.get_by_text("Settings & test tools").click()
            page.get_by_text("Check Razorpay test connection").click()
            page.get_by_text("Using RG_TEST_KEY_ID ending in abcd").wait_for()
            page.get_by_text("Verify a test subscription").click()
            page.get_by_label("Razorpay subscription ID").fill("sub_A")
            page.get_by_text("Check subscription status").click()
            page.get_by_text("Recorded event types for this subscription · subscription.pending").wait_for()
            page.get_by_text("Sync with Razorpay", exact=True).click()
            page.get_by_text("Case imported · RETRY_PENDING. No payment was attempted.").wait_for()
            button.click()
            page.get_by_text("Reserved one check").wait_for()
        else:
            assert button.count() == 0
        page.get_by_role("button", name="Inspect sample").click()
        page.get_by_text("View history").click()
        page.get_by_text("RESERVED · merchant").wait_for()
        if role == "viewer":
            assert page.get_by_label("Review note").count() == 0
        else:
            page.get_by_label("Review note").fill("Checked")
            page.get_by_text("Save review").click()
            page.get_by_text("Review saved").wait_for()
        page.locator(".case-inspector").get_by_text("Simulation", exact=True).wait_for()
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        page.get_by_text("Load more cases").click()
        page.get_by_role("button", name="Inspect second").click()
        page.get_by_text("Payment recorded. No reminder needed.").wait_for()
        page.locator(".case-inspector").get_by_text("Paid", exact=True).wait_for()
        assert page.get_by_text("Load more cases").count() == 0
        page.get_by_text("Sign out").click()
        page.get_by_label("Password").wait_for()
        page.close()
    browser.close()
