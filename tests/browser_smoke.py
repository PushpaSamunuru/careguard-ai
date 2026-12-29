"""Optional real Chromium smoke test against a running local CareGuard server.

Install the browser extra and Chromium first:
  pip install -e '.[browser]'
  python -m playwright install chromium
Then run:
  python tests/browser_smoke.py --url http://127.0.0.1:8000
"""
import argparse
import json
from pathlib import Path

from playwright.sync_api import sync_playwright, expect


def run(base_url, executable, screenshot_dir, hybrid):
    with sync_playwright() as playwright:
        launch = {"headless": True, "args": ["--no-sandbox"]}
        if executable:
            launch["executable_path"] = executable
        browser = playwright.chromium.launch(**launch)
        page = browser.new_page(viewport={"width": 1440, "height": 1100}, accept_downloads=True)
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(base_url.rstrip("/") + "/dashboard")
        expect(page.locator("#input-status")).to_have_text("Verification complete.")
        expect(page.locator("#decision-title")).to_have_text("Human review required")
        expect(page.locator("#count-contradicted")).to_have_text("1")
        expect(page.locator("#transcript-evidence mark.contradicted")).to_have_text("chest pain")
        expect(page.locator("#summary-evidence mark.contradicted")).to_have_text("chest pain")
        if screenshot_dir:
            screenshot_dir.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(screenshot_dir / "dashboard-desktop.png"), full_page=True)

        with page.expect_download() as download_info:
            page.locator("#export").click()
        download = download_info.value
        report = json.loads(Path(download.path()).read_text())
        assert report["verification"]["contradicted_claims"] == ["chest_pain"]
        assert report["synthetic_data_only"] is True

        for scenario, expected, metric, count in [
            ("unsupported", "Human review required", "#count-unsupported", "1"),
            ("ambiguous", "Human review required", "#count-ambiguous", "1"),
            ("mismatch", "Human review required", "#category-match", "Mismatch"),
            ("clean", "No issues flagged", "#count-contradicted", "0"),
        ]:
            page.locator("#scenario").select_option(scenario)
            expect(page.locator("#export")).to_be_disabled()
            page.locator("#verify").click()
            expect(page.locator("#input-status")).to_have_text("Verification complete.")
            expect(page.locator("#decision-title")).to_have_text(expected)
            expect(page.locator(metric)).to_have_text(count)

        # Unicode offsets and literal untrusted text rendering.
        page.locator("#transcript").fill("🩺 Monthly check-in. No fever. <img src=x onerror=alert(1)>")
        page.locator("#summary").fill("Monthly check-in. Caller has fever.")
        expect(page.locator("#result-content")).to_be_hidden()
        expect(page.locator("#export")).to_be_disabled()
        expect(page.locator("#transcript-evidence mark")).to_have_count(0)
        expect(page.locator("#raw-json")).to_have_text("")
        page.locator("#verify").click()
        expect(page.locator("#input-status")).to_have_text("Verification complete.")
        expect(page.locator("#transcript-evidence mark")).to_have_count(1)
        expect(page.locator("#transcript-evidence mark")).to_have_text("fever")
        expect(page.locator("#transcript-evidence")).to_contain_text("<img src=x onerror=alert(1)>")
        assert page.locator("#transcript-evidence img").count() == 0

        # Edits while an API request is in flight must invalidate that result.
        def deferred(route):
            page.locator("#summary").fill("Monthly check-in. Changed during request.")
            route.fulfill(status=200, content_type="application/json", body=json.dumps(report["verification"]))
        page.route("**/verify", deferred)
        page.locator("#verify").click()
        expect(page.locator("#input-status")).to_contain_text("Inputs changed")
        expect(page.locator("#result-content")).to_be_hidden()
        expect(page.locator("#export")).to_be_disabled()
        page.unroute("**/verify", deferred)

        # Server failures and retry.
        page.route("**/verify", lambda route: route.fulfill(status=503, body="Unavailable"))
        page.locator("#verify").click()
        expect(page.locator("#error")).to_be_visible()
        expect(page.locator("#export")).to_be_disabled()
        page.unroute("**/verify")
        page.locator("#scenario").select_option("contradiction")
        page.locator("#verify").click()
        expect(page.locator("#input-status")).to_have_text("Verification complete.")
        expect(page.locator("#decision-title")).to_have_text("Human review required")
        expect(page.locator("#export")).to_be_enabled()

        # A different-day case exercises the optional semantic mode and its
        # explicit fail-closed behavior on a server without models enabled.
        page.locator("#scenario").select_option("day_changed")
        expect(page.locator("#mode")).to_have_value("hybrid")
        page.locator("#verify").click()
        expect(page.locator("#semantic-panel")).to_be_visible(timeout=30000)
        expect(page.locator("#input-status")).to_have_text("Verification complete.")
        expect(page.locator("#decision-title")).to_have_text("Human review required")
        if hybrid:
            expect(page.locator("#semantic-badge")).to_have_text("Completed")
            expect(page.locator(".semantic-claim").last).to_contain_text("Contradiction")
            expect(page.locator("#findings")).to_contain_text("Semantic contradiction")
            if screenshot_dir:
                page.screenshot(path=str(screenshot_dir / "dashboard-hybrid.png"), full_page=True)
        else:
            expect(page.locator("#semantic-badge")).to_have_text("Unavailable")
            expect(page.locator("#findings")).to_contain_text("Semantic analysis unavailable")
        page.locator("#mode").select_option("rules")
        expect(page.locator("#result-content")).to_be_hidden()
        page.locator("#scenario").select_option("contradiction")
        page.locator("#verify").click()
        expect(page.locator("#input-status")).to_have_text("Verification complete.")
        expect(page.locator("#decision-title")).to_have_text("Human review required")

        page.set_viewport_size({"width": 390, "height": 844})
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        if screenshot_dir:
            page.screenshot(path=str(screenshot_dir / "dashboard-mobile.png"), full_page=True)
        page.locator("#clear").click()
        expect(page.locator("#transcript")).to_have_value("")
        page.locator("#verify").click()
        expect(page.locator("#error")).to_contain_text("Enter both")
        assert not errors, errors
        browser.close()
    print("Browser smoke passed: five rule demos, hybrid path, export, safe Unicode evidence, stale results, failure/retry, mobile, clear and validation.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    parser.add_argument("--executable")
    parser.add_argument("--screenshots", type=Path)
    parser.add_argument("--hybrid", action="store_true", help="Expect real models enabled on the target server")
    args = parser.parse_args()
    run(args.url, args.executable, args.screenshots, args.hybrid)
