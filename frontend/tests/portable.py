"""Exercise the standalone file offline. Optionally export walkthrough frames."""
import os
from pathlib import Path

from playwright.sync_api import sync_playwright

demo = Path('dist/portable/RevGuard-Demo.html').resolve().as_uri()
frames = os.getenv('DEMO_FRAMES')


def test_width(browser, width):
    page = browser.new_page(viewport={"width": width, "height": 900}, offline=True)
    errors = []
    page.on('pageerror', lambda error: errors.append(str(error)))
    page.on('request', lambda req: errors.append(req.url) if req.url.startswith('http') else None)
    page.set_default_timeout(4000)
    page.goto(demo)

    def step(index, label, action=None):
        if action:
            page.get_by_text(action, exact=True).first.click()
        page.get_by_text(label, exact=False).first.wait_for()
        assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
        if frames and width == 1440:
            page.screenshot(path=f'{frames}/{index:02d}.png')

    step(0, 'Try the ₹799 demo')
    step(1, 'Duplicate ignored', 'Replay event')
    step(2, 'Bank retry pending', 'Try the ₹799 demo')
    step(3, 'Review the invoice', 'Bank retries exhausted')
    step(4, 'Reminder accepted', 'Approve mock reminder')
    step(5, 'Reminder delivered', 'Simulate delivery')
    step(6, 'Confirm settlement', 'Simulate ₹799 payment')
    step(7, 'Invoice settled', 'Confirm invoice match')
    step(8, 'Duplicate ignored', 'Replay paid callback')
    assert page.locator('dd').all_text_contents() == ['₹0', '₹0', '₹799', '1']
    step(9, 'Bank retry pending', 'Reset demo')
    step(10, 'Review the invoice', 'Bank retries exhausted')
    step(11, 'Customer opted out', 'Customer replies STOP')
    step(12, 'Sample renewal outcomes', 'Explore the sample dashboard')
    step(13, '1 invoice · ₹799', 'In review (1)')
    step(14, 'Sample invoice', 'demo-799 · In review')
    step(15, 'Sample renewal outcomes', 'Dashboard')
    step(16, 'System Architecture', 'Architecture')
    page.goto(demo+'#/')
    page.get_by_text('Explore merchant dashboard', exact=True).click()
    page.get_by_text('₹3,797.00', exact=True).wait_for()
    page.get_by_role('link', name='Cases', exact=True).click()
    page.get_by_role('button', name='Inspect INV-1042').click()
    page.get_by_text('Reminder preview', exact=True).wait_for()
    page.get_by_role('link', name='Overview', exact=True).click()
    page.get_by_text('Simulate settlement for INV-1042').click()
    page.get_by_text('10:30 · Settlement recorded').wait_for()
    assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
    assert not errors, errors
    page.close()
    print(f'Offline journey passed at {width}px')


with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=os.getenv('CHROME_BIN'))
    for size in (1440, 390):
        test_width(browser, size)
    browser.close()
