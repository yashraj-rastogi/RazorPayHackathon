"""Check the production build served by Vite preview on port 4199."""
import os

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:4199"
ROUTES = {
    "/merchant": "Merchant workspace",
    "/": "Inspect sample case",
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
        assert path in ("/", "/merchant") or "Read-only demo" in body, path
        assert "APPROVE RECOVERY" not in body and "SEED DEMO TELEMETRY" not in body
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
