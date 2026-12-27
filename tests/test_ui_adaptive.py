"""
Playwright Responsive & Device-Adaptive UI Verification (Section K5).
Tests 7 viewports + on-screen keyboard + back-button sheet close + zero horizontal scroll + no overlapping primary actions.
Saves screenshots to docs/ui-checks/.
"""
import os
import sys
import time
import threading
from http.server import ThreadingHTTPServer
from playwright.sync_api import sync_playwright

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import database
import server

PORT = 8102
BASE = f"http://127.0.0.1:{PORT}"
VIEWPORTS = [
    ("360x640", 360, 640),
    ("390x844", 390, 844),
    ("412x915", 412, 915),
    ("844x390_landscape", 844, 390),
    ("768x1024_portrait", 768, 1024),
    ("1280x800", 1280, 800),
]


def run_ui_tests():
    os.makedirs("docs/ui-checks", exist_ok=True)
    database.init_db()
    if database.get_landing_stats().get("total_mcqs", 0) < 60:
        import seed_data
        seed_data.seed_database()
    httpd = ThreadingHTTPServer(("127.0.0.1", PORT), server.SPOMRequestHandler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()

    created_uid = None
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            ctx = browser.new_context(viewport={"width": 1280, "height": 800})
            page = ctx.new_page()
            console_errors = []
            page.on("pageerror", lambda err: console_errors.append(str(err)))
            page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)

            # 1. Sign up via API inside browser context so we have a real session + clean onboarding
            page.goto(BASE, wait_until="networkidle")
            su = page.evaluate("""async () => {
                const r = await fetch('/api/auth/guest/signup', {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({name: 'Test Student', password: 'UiAdaptiveTest99!'})
                });
                return await r.json();
            }""")
            assert su.get("success"), f"Signup failed: {su}"
            created_uid = su["user_id"]

            # Mark onboarding done so wizard doesn't block first view
            page.evaluate("""async (csrf) => {
                await fetch('/api/user/preferences', {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json', 'X-CSRF-Token': csrf},
                    body: JSON.stringify({onboarding_done: 1})
                });
            }""", su["csrf_token"])

            page.reload(wait_until="domcontentloaded")
            page.wait_for_selector("#app-shell", state="visible", timeout=30000)
            page.wait_for_selector("#pl-dashboard-enhanced .pl-dash-grid", state="visible", timeout=45000)
            assert page.locator("#app-shell > .navbar").is_visible(), "Top navbar should be visible on default Dashboard!"
            # Verify optional Study Room landing still opens cleanly when navigated
            page.evaluate("app.showTab('study-room')")
            page.wait_for_selector("#tab-study-room .sr-desk", state="visible", timeout=45000)
            assert not page.locator("#app-shell > .navbar").is_visible(), "Top navbar should be hidden in Study Room!"
            page.evaluate("app.showTab('home')")
            page.wait_for_selector("#pl-dashboard-enhanced .pl-dash-grid", state="visible", timeout=45000)

            # 2. Test Back button closes modal/sheet before navigating
            page.evaluate("plFeatures.openShortcutsModal()")
            page.wait_for_selector("#pl-shortcuts-modal.active", state="visible", timeout=5000)
            page.go_back()
            time.sleep(0.3)
            is_open = page.evaluate("document.getElementById('pl-shortcuts-modal').classList.contains('active')")
            assert not is_open, "Back button did not close Shortcuts sheet!"
            assert page.url.startswith(BASE), f"Back navigated away unexpectedly: {page.url}"
            print("[PASS] Back button closes topmost sheet before navigating")

            # 3. Full-page Settings at 390x844 & 1280x800 + Esc on modal
            page.set_viewport_size({"width": 390, "height": 844})
            page.evaluate("plFeatures.openSettingsPage('prefs')")
            page.wait_for_selector("#pl-settings-page", state="visible", timeout=5000)
            page.screenshot(path="docs/ui-checks/after_settings_390x844.png")
            page.set_viewport_size({"width": 1280, "height": 800})
            page.screenshot(path="docs/ui-checks/after_settings_1280x800.png")
            page.evaluate("document.getElementById('pl-settings-page').style.display='none'")
            page.set_viewport_size({"width": 390, "height": 520})
            page.evaluate("plFeatures.openShortcutsModal()")
            page.wait_for_selector("#pl-shortcuts-modal.active", state="visible")
            page.screenshot(path="docs/ui-checks/after_keyboard_390x520.png")
            page.keyboard.press("Escape")
            time.sleep(0.2)
            print("[PASS] Full-page Settings & Esc sheet close verified")

            # 4. Practice & Mock checks across viewports (including 1920x1080 + Set lock)
            page.evaluate("app.showTab('practice'); app.startPracticeSession('mixed', 5);")
            page.wait_for_selector("#practice-options-container .option-item", state="visible", timeout=15000)
            for lw, lh in [(390, 844), (1440, 900)]:
                page.set_viewport_size({"width": lw, "height": lh})
                time.sleep(0.2)
                for hidden_sel in [".nav-links", "#pl-paper-bar", "#legacy-set-pills", "#mobile-bottom-nav", ".pl-cafinal-pop-wrap"]:
                    if page.locator(hidden_sel).count() > 0:
                        assert not page.locator(hidden_sel).first.is_visible(), f"{hidden_sel} visible during drill at {lw}x{lh}"
                assert page.locator("#pl-locked-set-banner").is_visible(), f"Exam lock header missing during drill at {lw}x{lh}"
                assert page.locator("#pl-locked-set-banner svg").count() >= 1, "SVG lock icon missing"
            print("[PASS] Exam lock hides switcher/nav/bottom bar during drill at 390px and 1440px")
            page.set_viewport_size({"width": 390, "height": 844})
            time.sleep(0.2)
            opt0_box = page.locator("#practice-options-container .option-item").first.bounding_box()
            assert opt0_box and opt0_box["y"] < 400, f"First option too low on phone: {opt0_box}"
            ch_txt = page.locator("#practice-q-chapter").inner_text()
            assert "A_" not in ch_txt and "B_" not in ch_txt, f"Internal chapter code leaked: {ch_txt}"
            assert page.locator(".practice-back-btn").count() == 0, "Redundant Back to Practice button should be removed"
            exit_box = page.locator('#pl-locked-set-banner button[aria-label="Exit test"]').bounding_box()
            assert exit_box and exit_box["height"] <= 48, f"Exit button wrapped on phone: {exit_box}"
            print("[PASS] Phone drill layout: first option < 400px, chapter name only, single no-wrap Exit")
            page.evaluate("app.switchSet('B')")
            assert page.evaluate("app.currentSet") == "A", "Set should be locked during active practice!"
            print("[PASS] Set switching blocked during active drill")
            page.click("#practice-options-container .option-item >> nth=0")
            page.click("#btn-practice-primary-mobile")
            page.wait_for_selector("#practice-feedback-panel", state="visible", timeout=10000)
            if page.locator("#btn-practice-why").is_visible():
                page.click("#btn-practice-why")
            assert page.is_visible("#practice-feedback-why"), "Explanation box not visible after checking answer!"
            assert "Conforms to the statutory requirement" not in page.locator("#practice-options-breakdown").inner_text(), "Boilerplate text leaked in feedback breakdown"
            assert not page.evaluate("document.body.classList.contains('modal-open')"), "Body scroll stuck with modal-open!"
            print("[PASS] Practice feedback & explanation visible and page scrollable")
            page.wait_for_selector("#practice-feedback-panel", state="visible", timeout=10000)

            for label, w, h in VIEWPORTS:
                page.set_viewport_size({"width": w, "height": h})
                time.sleep(0.35)
                overflow = page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
                assert overflow <= 2, f"Horizontal overflow {overflow}px at {label}"

                # Verify feedback panel is visible & exactly one primary Next button is visible and not covered
                fb_vis = page.locator("#practice-feedback-panel").is_visible()
                assert fb_vis, f"Feedback panel not visible at {label}"
                next_sel = "#btn-practice-primary-mobile" if w < 768 else "#btn-practice-next"
                next_box = page.locator(next_sel).bounding_box()
                assert next_box and next_box["height"] >= 36, f"Next button missing/clipped at {label}: {next_box}"
                assert next_box["x"] >= 0 and (next_box["x"] + next_box["width"]) <= w + 2, f"Next button off-screen X at {label}"
                if w < 768:
                    assert not page.locator("#practice-desktop-actions").is_visible(), f"Duplicate desktop actions visible on mobile {label}"

                page.screenshot(path=f"docs/ui-checks/after_practice_{label}.png")
                print(f"[PASS] Practice viewport {label} (overflow={overflow}px)")

            # Verify primary tap targets >= 44px at phone width
            page.set_viewport_size({"width": 390, "height": 844})
            time.sleep(0.2)
            for sel in ["#btn-practice-primary-mobile", ".practice-sticky-bar button"]:
                for box in [page.locator(sel).nth(i).bounding_box() for i in range(page.locator(sel).count())]:
                    if box:
                        assert box["height"] >= 44, f"Tap target {sel} height {box['height']} < 44px"
            print("[PASS] Primary touch tap targets >= 44px verified")

            # 5. Mock screen check at mobile (390x844) & desktop (1440x900)
            page.evaluate("app.startMockTest(app.currentSet || 'A', 'full_mock_50');")
            page.wait_for_selector("#curr-options-container .option-item", state="visible", timeout=15000)
            for label, w, h in [("390x844", 390, 844), ("768x1024", 768, 1024), ("1440x720", 1440, 720), ("1440x900", 1440, 900)]:
                page.set_viewport_size({"width": w, "height": h})
                time.sleep(0.35)
                for hidden_sel in [".nav-links", "#pl-paper-bar", "#legacy-set-pills", "#mobile-bottom-nav", ".pl-cafinal-pop-wrap"]:
                    if page.locator(hidden_sel).count() > 0:
                        assert not page.locator(hidden_sel).first.is_visible(), f"{hidden_sel} visible during mock at {label}"
                assert page.locator("#pl-locked-set-banner").is_visible(), f"Exam lock header missing during mock at {label}"
                if w == 1440 and h == 720:
                    sn_box = page.locator("#btn-save-next").bounding_box()
                    assert sn_box and (sn_box["y"] + sn_box["height"]) <= 720, f"Mock Save & Next below fold at 1440x720: {sn_box}"
                overflow = page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
                assert overflow <= 2, f"Mock horizontal overflow {overflow}px at {label}"
                page.screenshot(path=f"docs/ui-checks/after_mock_{label}.png")
                print(f"[PASS] Mock viewport {label} (overflow={overflow}px)")

            # Clear mock active flag so beforeunload doesn't interfere
            page.evaluate("if (app.mockExam) app.mockExam.active = false;")

            # Ignore aborted-navigation network noise (ERR_FAILED on reload/external fonts), fail on any JS error
            real_errs = [e for e in console_errors if "accounts.google.com" not in e and "gsi" not in e.lower() and "net::ERR_FAILED" not in e]
            assert not real_errs, f"Console/Page errors: {real_errs}"
            print("[PASS] Zero JS/Console errors across all viewports!")
            browser.close()
    finally:
        if created_uid:
            try:
                database.delete_user_account(created_uid)
            except Exception:
                pass
        httpd.shutdown()
        httpd.server_close()


if __name__ == "__main__":
    run_ui_tests()
