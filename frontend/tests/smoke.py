"""Check the production build served by Vite preview on port 4199."""
import os

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:4199"
ROUTES = {
    "/demo": "Interactive demo",
    "/merchant": "Merchant workspace",
    "/": "Inspect sample case",
    "/simulate": "Recover a ₹799 renewal",
    "/docs": "System Architecture",
    "/dashboard": "Sample renewal outcomes",
    "/cockpit": "Sample renewal outcomes",
    "/cases": "demo-799",
    "/review": "demo-799",
    "/cases/demo-799": "demo-799",
    "/cases/demo-299": "demo-299",
    "/cases/demo-499": "demo-499",
    "/metrics": "Evaluation runs are available in the local sandbox.",
}


def check_viewport(browser, width):
    page = browser.new_page(viewport={"width": width, "height": 820})
    issues = []
    page.on("pageerror", lambda exc: issues.append(str(exc)))

    def check_request(route):
        req = route.request
        if req.resource_type in ("fetch", "xhr") or req.method != "GET" or "/api/" in req.url:
            issues.append("Unexpected request: " + req.resource_type)
            route.abort()
        elif req.url.startswith(BASE + "/"):
            route.continue_()
        else:
            route.abort()

    page.route("**/*", check_request)
    for path, label in ROUTES.items():
        page.goto(BASE + path)
        page.get_by_text(label, exact=False).first.wait_for(timeout=5000)
        body = page.locator("body").inner_text()
        assert path in ("/", "/merchant", "/simulate", "/demo") or "read-only demo" in body.lower(), path
        assert "APPROVE RECOVERY" not in body and "SEED DEMO TELEMETRY" not in body
        if path in ("/", "/dashboard", "/cockpit", "/docs"):
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), path
        if path == "/demo":
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
            page.get_by_text("₹3,797.00", exact=True).wait_for()
            page.get_by_label("Case status").select_option("RETRY_PENDING")
            assert page.locator("#queue tbody").count() == 2
            page.get_by_label("Search case ID").fill("1035")
            assert page.locator("#queue tbody").count() == 1
            page.get_by_label("Search case ID").fill("")
            page.get_by_label("Case status").select_option("")
            page.get_by_role("button",name="Count",exact=True).click()
            page.get_by_text("Needs review · 33%").wait_for()
            page.get_by_role("button", name="Inspect INV-1042").click()
            assert page.locator(".rg-work .case-inspector").count() == 1
            page.get_by_label("Still unpaid").check()
            page.get_by_label("Reminder in last 24h").select_option("no")
            page.get_by_label("Channel consent").select_option("granted")
            page.get_by_text("Subject: Your subscription renewal").wait_for()
            page.get_by_label("Channel", exact=True).select_option("SMS")
            assert page.locator("blockquote").count() == 0
            page.get_by_label("Channel consent").select_option("granted")
            page.get_by_text("Reply STOP").wait_for()
            page.get_by_label("Channel consent").select_option("stopped")
            assert page.locator("blockquote").count() == 0
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
            page.get_by_text("Simulate settlement for INV-1042").click()
            page.get_by_text("₹1,298.00", exact=True).first.wait_for()
            page.get_by_text("10:30 · Settlement recorded").wait_for()
            page.get_by_text("Reset demo").click()
            page.get_by_text("₹3,797.00", exact=True).wait_for()
        if path == "/merchant":
            assert "Merchant access is disabled" in body and page.locator("input").count() == 0
        if path == "/":
            page.get_by_role("button", name="Replay event").click()
            page.get_by_text("Duplicate ignored. Still one case.").wait_for(timeout=4000)
            assert page.locator(".rg-tally b").all_text_contents() == ["2", "1", "1"]
            page.get_by_role("button",name="Bank pays",exact=True).click()
            page.get_by_text("Bank retry succeeded before outreach.").wait_for()
            page.get_by_role("button",name="STOP",exact=True).click()
            page.get_by_text("STOP received. Consent withdrawn.").wait_for()
            page.get_by_text("Monthly renewal · ₹799 outstanding").wait_for()
            assert page.locator(".rg-tally b").all_text_contents() == ["1","1","1"]
        if path == "/cockpit":
            page.get_by_text("3 invoices · ₹1,597").wait_for(timeout=4000)
            for label, invoice, value in [("Recovered", "demo-499", "499"),
                                          ("In review", "demo-799", "799"),
                                          ("Closed", "demo-299", "299")]:
                page.get_by_role("button", name=label + " (1)", exact=True).click()
                page.get_by_text("1 invoice · ₹" + value).wait_for(timeout=4000)
                assert page.locator(".rg-row").count() == 1
                assert page.locator(".rg-row").get_attribute("href") == "/cases/" + invoice
            page.locator(".rg-row").click()
            page.get_by_role("heading", name="Sample invoice · demo-299").wait_for()
            page.get_by_text("Back to dashboard").click()
            page.get_by_text("1 invoice · ₹299").wait_for()
        if path.startswith("/cases/") or path in ("/cases", "/review"):
            if path.startswith("/cases/"):
                assert page.locator(".rg-work .case-inspector").count() == 1
                assert page.get_by_role("navigation", name="Workspace").count() == 1
            else:
                assert page.locator(".rg-nav").count() == 1
            assert "Incident Telemetry" not in body
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        if path == "/simulate":
            def click(label):
                page.get_by_role("button", name=label, exact=True).click(timeout=4000)

            def check(label):
                page.get_by_text(label, exact=True).first.wait_for(timeout=4000)
                assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")

            click("Bank retries exhausted")
            click("Approve mock reminder")
            click("Simulate delivery")
            click("Simulate ₹799 payment")
            click("Confirm invoice match")
            check("Invoice settled")
            totals = page.locator("dd").all_text_contents()
            assert totals == ["₹0", "₹0", "₹799", "1"]
            click("Replay paid callback")
            check("Duplicate ignored. The totals are unchanged.")
            assert page.locator("dd").all_text_contents() == totals
            click("Reset demo")
            click("Bank retry succeeds")
            assert page.locator("dd").all_text_contents() == ["₹0", "₹799", "₹0", "0"]
            click("Try another outcome")
            click("Bank retries exhausted")
            click("Customer replies STOP")
            check("Customer opted out")
            assert page.locator("dd").all_text_contents() == ["₹799", "₹0", "₹0", "0"]
            click("Reset demo")
            check("Bank retry pending")
        if path == "/cases/demo-799":
            page.get_by_text("Audit Trail (3)", exact=True).click(timeout=5000)
            assert "SAMPLE_FAILURE" in page.locator("body").inner_text()
        assert not issues, (path, issues)
    page.close()
    print(f"Passed {len(ROUTES)} routes at {width}px")


with sync_playwright() as playwright:
    browser = playwright.chromium.launch(executable_path=os.getenv("CHROME_BIN"))
    for viewport in (1366, 390):
        check_viewport(browser, viewport)
    browser.close()
