"""Real Chromium smoke checks for the synthetic batch workspace."""
import argparse
import json
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


def run(url, executable, screenshots, hybrid):
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True, executable_path=executable, args=["--no-sandbox"])
        page = browser.new_page(viewport={"width": 1440, "height": 1000}, accept_downloads=True)
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(url.rstrip("/") + "/dashboard")
        page.get_by_role("link", name="Batch review").click()
        expect(page.locator(".batch-pair")).to_have_count(3)
        page.locator("#batch-run").click()
        expect(page.locator("#batch-total")).to_have_text("3")
        expect(page.locator("#batch-review")).to_have_text("2")
        expect(page.locator("#batch-unflagged")).to_have_text("1")
        expect(page.locator("#batch-incomplete")).to_have_text("—")
        expect(page.locator("#batch-export")).to_be_enabled()
        page.locator("#batch-only-review").check()
        expect(page.locator(".batch-case-result")).to_have_count(2)
        page.locator(".batch-case-result > summary").first.click()
        expect(page.locator(".batch-reasons").first).to_contain_text("Contradicted claims")
        if screenshots:
            screenshots.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(screenshots / "batch-desktop.png"), full_page=True)
        with page.expect_download() as download:
            page.locator("#batch-export").click()
        report = json.loads(Path(download.value.path()).read_text())
        assert report["synthetic_data_only"] is True
        assert report["verification"]["total"] == 3  # filter must not change export
        assert report["verification"]["review_required"] == 2
        page.locator("#batch-transcript-0").fill("🩺 Monthly check-in. No fever. <img src=x onerror=alert(1)>")
        expect(page.locator("#batch-results")).to_be_hidden()
        expect(page.locator("#batch-export")).to_be_disabled()
        page.locator("#batch-run").click()
        expect(page.locator("#batch-results")).to_be_visible()
        page.locator(".batch-case-result > summary").first.click()
        expect(page.locator(".batch-detail").first).to_contain_text("<img src=x onerror=alert(1)>")
        assert page.locator(".batch-detail img").count() == 0
        # Simulate a delayed response: editing while it is in flight invalidates it.
        def deferred(route):
            page.locator("#batch-summary-0").fill("Monthly check-in. Edited.")
            route.fulfill(status=200, content_type="application/json", body=json.dumps(report["verification"]))
        page.route("**/verify/batch", deferred)
        page.locator("#batch-run").click()
        expect(page.locator("#batch-status")).to_contain_text("Inputs changed")
        expect(page.locator("#batch-results")).to_be_hidden()
        expect(page.locator("#batch-export")).to_be_disabled()
        page.unroute("**/verify/batch", deferred)
        page.route("**/verify/batch", lambda route: route.fulfill(status=503, body="Unavailable"))
        page.locator("#batch-run").click()
        expect(page.locator("#batch-error")).to_be_visible()
        expect(page.locator("#batch-export")).to_be_disabled()
        page.unroute("**/verify/batch")
        page.locator("#batch-demo").click()
        page.locator("#batch-mode").select_option("hybrid")
        page.locator("#batch-run").click()
        expect(page.locator("#batch-incomplete")).to_have_text("0" if hybrid else "3", timeout=60000)
        if not hybrid:
            expect(page.locator("#batch-review")).to_have_text("3")
        page.locator("#batch-mode").select_option("rules")
        page.locator("#batch-clear").click()
        expect(page.locator(".batch-pair")).to_have_count(1)
        page.locator("#batch-run").click()
        expect(page.locator("#batch-error")).to_contain_text("Case 1")
        for _ in range(9):
            page.locator("#batch-add").click()
        expect(page.locator(".batch-pair")).to_have_count(10)
        expect(page.locator("#batch-add")).to_be_disabled()
        page.get_by_role("button", name="Remove case 10").click()
        expect(page.locator(".batch-pair")).to_have_count(9)
        page.locator("#batch-demo").click()
        page.locator("#batch-run").click()
        expect(page.locator("#batch-results")).to_be_visible()
        for width in (390, 320):
            page.set_viewport_size({"width": width, "height": 844})
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), width
        if screenshots:
            page.screenshot(path=str(screenshots / "batch-mobile.png"), full_page=True)
        assert not errors, errors
        browser.close()
    print("Batch browser smoke passed: navigation, real API, filtering, export, literal text, stale responses, retries, hybrid mode, item limits, mobile.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    parser.add_argument("--executable")
    parser.add_argument("--screenshots", type=Path)
    parser.add_argument("--hybrid", action="store_true")
    args = parser.parse_args()
    run(args.url, args.executable, args.screenshots, args.hybrid)
