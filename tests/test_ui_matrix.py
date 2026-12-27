"""Comprehensive 12-Viewport Responsive, Accessibility, Palette Stress & Visual QA Suite (Chromium)."""
import os
import socket
import sqlite3
import sys
import tempfile
import threading
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from playwright.sync_api import sync_playwright

VIEWPORTS = [
    ("320x568", 320, 568),
    ("360x640", 360, 640),
    ("360x800", 360, 800),
    ("390x844", 390, 844),
    ("430x932", 430, 932),
    ("768x1024", 768, 1024),
    ("1024x768", 1024, 768),
    ("1280x720", 1280, 720),
    ("1366x768", 1366, 768),
    ("1440x900", 1440, 900),
    ("1600x900", 1600, 900),
    ("1920x1080", 1920, 1080),
]

SHOT_DIR = os.path.join(ROOT, "docs", "ui-checks")


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def assert_no_overflow(page, label: str):
    ov = page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
    assert ov <= 1, f"Horizontal overflow on {label}: {ov}px"
    return ov


def main():
    os.makedirs(SHOT_DIR, exist_ok=True)
    tmpdir = tempfile.mkdtemp(prefix="prepledger_matrix_")
    db_path = os.path.join(tmpdir, "test.db")
    os.environ["DATABASE_URL"] = "sqlite"
    os.environ["DIRECT_DATABASE_URL"] = "sqlite"

    import database
    database.DB_FILE = db_path
    import server

    port = free_port()
    base = f"http://127.0.0.1:{port}"
    threading.Thread(target=server.run_server, args=(port,), daemon=True).start()

    for _ in range(80):
        try:
            with urllib.request.urlopen(base + "/healthz", timeout=2) as r:
                if r.status == 200:
                    break
        except Exception:
            time.sleep(0.25)

    for _ in range(80):
        try:
            c = sqlite3.connect(db_path)
            n = c.execute("SELECT COUNT(*) FROM mcqs WHERE source_tag='Conceptual Framework'").fetchone()[0]
            c.close()
            if n >= 40:
                break
        except Exception:
            pass
        time.sleep(0.25)

    console_errors = []
    page_errors = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: page_errors.append(str(e)))

        # Auth signup + skip onboarding
        page.goto(base, wait_until="networkidle")
        su = page.evaluate("""async () => (await fetch('/api/auth/guest/signup', {
            method: 'POST', headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({name: 'Matrix QA', password: 'MatrixPass99!'})
        })).json()""")
        assert su.get("success"), su
        page.evaluate("""async c => await fetch('/api/user/preferences', {
            method: 'POST', headers: {'Content-Type': 'application/json', 'X-CSRF-Token': c},
            body: JSON.stringify({onboarding_done: 1})
        })""", su["csrf_token"])
        page.reload(wait_until="domcontentloaded")
        page.wait_for_selector("#pl-dashboard-enhanced .pl-dash-grid", state="visible", timeout=30000)

        # 1. Dashboard & Conceptual across representative sizes + 320px compact mobile
        for label, w, h in VIEWPORTS:
            page.set_viewport_size({"width": w, "height": h})
            page.wait_for_timeout(80)
            ov = assert_no_overflow(page, f"Dashboard {label}")
        print("[PASS] Dashboard zero overflow across all 12 viewports")

        # Verify Conceptual Framework tab across all 12 viewports
        page.evaluate("app.showTab('conceptual')")
        page.wait_for_selector(".pl-cf-grid .pl-cf-card", state="visible", timeout=20000)
        for label, w, h in VIEWPORTS:
            page.set_viewport_size({"width": w, "height": h})
            page.wait_for_timeout(60)
            assert_no_overflow(page, f"Conceptual {label}")
            if (w, h) == (1440, 900):
                page.screenshot(path=os.path.join(SHOT_DIR, "matrix_conceptual_1440.png"))
            elif (w, h) == (390, 844):
                page.screenshot(path=os.path.join(SHOT_DIR, "matrix_conceptual_390.png"))
        print("[PASS] Conceptual Framework zero overflow across all 12 viewports")

        # 2. Practice Engine — structured IDT/Conceptual MCQ, keyboard options, palette, feedback
        page.set_viewport_size({"width": 1440, "height": 900})
        page.evaluate("""async () => {
            await app.startPracticeSession('conceptual', 10, null, null, {scope: 'all', openPracticeTab: true});
        }""")
        page.wait_for_selector("#practice-options-container .option-item", state="visible", timeout=15000)

        # Verify ARIA radio semantics & keyboard selection
        role_ok = page.evaluate("""() => {
            const g = document.getElementById('practice-options-container');
            const items = Array.from(g.querySelectorAll('.option-item'));
            return g.getAttribute('role') === 'radiogroup' && items.length === 4 && items.every(i => i.getAttribute('role') === 'radio' && i.getAttribute('tabindex') === '0');
        }""")
        assert role_ok, "Practice options missing radiogroup/radio ARIA semantics"
        page.locator("#p-opt-A").focus()
        page.keyboard.press("ArrowDown")
        focused_id = page.evaluate("document.activeElement?.id")
        assert focused_id == "p-opt-B", f"Expected focus on p-opt-B after ArrowDown, got {focused_id}"
        page.keyboard.press(" ")
        aria_chk = page.evaluate("document.getElementById('p-opt-B').getAttribute('aria-checked')")
        assert aria_chk == "true", f"Expected aria-checked='true' on p-opt-B, got {aria_chk}"
        print("[PASS] Practice options ARIA radiogroup + ArrowDown + Space verified")

        # Ensure loading toast was dismissed cleanly
        page.wait_for_timeout(120)
        assert "Loading practice questions..." not in page.inner_text("body"), "Stuck 'Loading practice questions...' toast!"

        # Verify Practice Question Formatting, inline Q# + topic, top flush nav, high vertical placement
        q_html = page.evaluate("document.getElementById('practice-q-text').innerHTML")
        assert ("mcq-para" in q_html or "mcq-clauses" in q_html or "mcq-req" in q_html), f"Expected structured blocks in question HTML: {q_html[:200]}"
        assert page.locator(".practice-back-btn").count() == 0, "Redundant Back to Practice button still present"
        nav_top = page.evaluate("document.querySelector('.navbar')?.getBoundingClientRect().top ?? 999")
        assert nav_top <= 1, f"Unexpected dead space above exam lock navbar: top={nav_top}px"
        hdr_pos = page.evaluate("""() => {
            const c = document.getElementById('practice-q-counter')?.getBoundingClientRect();
            const ch = document.getElementById('practice-q-chapter')?.getBoundingClientRect();
            const q = document.getElementById('practice-q-text')?.getBoundingClientRect();
            return { cTop: c?.top || 0, cW: c?.width || 0, chTop: ch?.top || 0, chLeft: ch?.left || 0, cRight: c?.right || 0, qY: q?.y || 999 };
        }""")
        assert hdr_pos["cW"] > 0 and abs(hdr_pos["cTop"] - hdr_pos["chTop"]) <= 12 and hdr_pos["chLeft"] >= hdr_pos["cRight"] - 2, f"Q# not beside chapter chip: {hdr_pos}"
        assert hdr_pos["qY"] <= 165, f"Practice question starts too far down at 1440x900: y={hdr_pos['qY']}"
        lock_name = page.locator(".exam-lock-paper-name").inner_text()
        assert "All 8 Papers" in lock_name, f"Expected honest cross-paper lock label, got: {lock_name}"
        page.screenshot(path=os.path.join(SHOT_DIR, "matrix_practice_1440.png"))

        # Check answer & verify NO double Exam Trap prefix + formatted feedback
        page.click("#btn-practice-check")
        page.wait_for_selector("#practice-feedback-panel", state="visible", timeout=10000)
        # Ensure Why? expands if user happened to guess right
        why_btn = page.locator("#btn-practice-why")
        if why_btn.is_visible():
            why_btn.click()
        page.wait_for_selector("#practice-feedback-why", state="visible", timeout=5000)
        tip_txt = page.locator("#practice-exam-tip").inner_text()
        assert "Exam Trap: Exam Trap" not in tip_txt and "Trap Alert: Exam Trap" not in tip_txt, f"Double trap prefix found: {tip_txt}"
        page.screenshot(path=os.path.join(SHOT_DIR, "matrix_practice_feedback_1440.png"))
        print("[PASS] Practice structured formatting + clean single Exam Trap prefix verified")

        # Verify Practice Progress Palette opens, shows correct/incorrect state, and jumps
        page.click("#btn-practice-palette-toggle")
        page.wait_for_selector("#practice-palette-drawer", state="visible", timeout=5000)
        assert page.evaluate("document.getElementById('btn-practice-palette-toggle').getAttribute('aria-expanded')") == "true"
        p_pal_cnt = page.locator("#practice-palette-grid .palette-btn").count()
        assert p_pal_cnt >= 10, f"Expected >= 10 practice palette buttons, got {p_pal_cnt}"
        page.locator("#practice-palette-grid .palette-btn").nth(2).click()
        page.wait_for_timeout(150)
        assert page.evaluate("app.practiceState.currentIndex") == 2
        print("[PASS] Practice Progress Palette toggle & question jump verified")

        # Practice MCQ across all 12 viewports + mobile header overlap & badge wrap check
        for label, w, h in VIEWPORTS:
            page.set_viewport_size({"width": w, "height": h})
            page.wait_for_timeout(60)
            assert_no_overflow(page, f"Practice MCQ {label}")
            if (w, h) in ((320, 568), (360, 640)):
                geom = page.evaluate("""() => {
                    const bar = document.getElementById('pl-locked-set-banner')?.getBoundingClientRect();
                    const top = document.querySelector('#practice-quiz-view .practice-card-head')?.getBoundingClientRect();
                    const prog = document.getElementById('exam-lock-progress')?.getBoundingClientRect();
                    return { barBottom: bar?.bottom || 0, topTop: top?.top || 0, progH: prog?.height || 0 };
                }""")
                assert geom["barBottom"] <= geom["topTop"] + 2, f"Exam lock header overlaps practice topbar at {label}: {geom}"
                assert geom["progH"] <= 36, f"Exam lock progress badge wrapped vertically at {label}: height={geom['progH']}"
            if (w, h) == (360, 640):
                page.screenshot(path=os.path.join(SHOT_DIR, "matrix_practice_360.png"))
        print("[PASS] Practice MCQ zero overflow & mobile header clearance across all 12 viewports")

        # Exit practice cleanly, then verify 2Q IDT drill: accurate paper name & hidden Palette button
        page.evaluate("app.exitPracticeSession();")
        page.wait_for_timeout(120)
        page.evaluate("""async () => {
            const idt = (window.plSubjectCtx?.getSubjects?.() || []).find(s => String(s.code).toUpperCase() === 'IDT');
            if (idt) await app.startPracticeSession('mixed', 2, null, null, {subjectId: idt.id, openPracticeTab: true});
        }""")
        page.wait_for_selector("#practice-options-container .option-item", state="visible", timeout=15000)
        idt_lock = page.locator(".exam-lock-paper-name").inner_text()
        assert "Indirect Tax" in idt_lock, f"Wrong paper name on IDT drill lock bar: {idt_lock}"
        q_cnt_2 = page.evaluate("app.practiceState.questions.length")
        pal_hidden = page.evaluate("document.getElementById('btn-practice-palette-toggle').hidden")
        if q_cnt_2 < 4:
            assert pal_hidden and not page.locator("#btn-practice-palette-toggle").is_visible(), f"Useless Palette button still visible on {q_cnt_2}-question drill"
        page.screenshot(path=os.path.join(SHOT_DIR, "matrix_practice_idt_2q_1440.png"))
        print(f"[PASS] IDT drill lock bar accurate ({idt_lock}), count={q_cnt_2}, palette_hidden={pal_hidden}")
        page.evaluate("app.exitPracticeSession(); app.showTab('mocks');")
        page.wait_for_timeout(200)

        # 3. CBT Mock Exam — 5-state palette, overlap check, mobile Escape + focus restore, resize continuity, 100Q stress test
        page.set_viewport_size({"width": 1440, "height": 900})
        page.evaluate("""async () => {
            await app.startMockTest(app.currentSet, 'full_mock_50');
        }""")
        page.wait_for_selector("#palette-grid-buttons .palette-btn", state="visible", timeout=20000)

        # Exercise all 5 CBT states cleanly
        page.evaluate("""() => {
            app.selectMockOption('A');
            app.saveAndNext();                 // Q1 -> answered
            app.selectMockOption('B');
            app.markForReviewAndNext();        // Q2 -> answered-marked
            app.markForReviewAndNext();        // Q3 -> marked-review (unanswered)
            // Q4 -> visited, not answered; Q5+ -> not-visited
            app.renderQuestionPalette();
            app.updatePaletteSummary();
        }""")
        leg_texts = page.evaluate("""() => ({
            ans: document.getElementById('legend-answered')?.textContent,
            unans: document.getElementById('legend-not-answered')?.textContent,
            mr: document.getElementById('legend-marked')?.textContent,
            nv: document.getElementById('legend-not-visited')?.textContent,
            am: document.getElementById('legend-answered-marked')?.textContent,
        })""")
        print("CBT 5-state legend:", leg_texts)
        assert "(1)" in leg_texts["ans"] and "(1)" in leg_texts["mr"] and "(1)" in leg_texts["am"], leg_texts

        # Desktop overlap check between exam-main and exam-palette-sidebar
        page.wait_for_timeout(350)
        overlap = page.evaluate("""() => {
            const a = document.querySelector('#tab-mock .exam-main').getBoundingClientRect();
            const b = document.getElementById('exam-palette-sidebar').getBoundingClientRect();
            return Math.min(a.right, b.right) - Math.max(a.left, b.left);
        }""")
        assert overlap <= 1, f"CBT main and palette sidebar overlap by {overlap}px"
        page.screenshot(path=os.path.join(SHOT_DIR, "matrix_cbt_1440.png"))
        print("[PASS] CBT 5-state legend + zero sidebar overlap verified")

        # 12-viewport CBT check + resize continuity without refresh
        page.evaluate("app.navigateToQuestion(0)")
        resize_seq = list(reversed(VIEWPORTS))
        for label, w, h in resize_seq:
            page.set_viewport_size({"width": w, "height": h})
            page.wait_for_timeout(60)
            assert_no_overflow(page, f"CBT Mock {label}")
            assert page.evaluate("app.mockExam.currentIndex") == 0, f"Lost state on resize to {label}"
            if (w, h) == (320, 568):
                hdr_chk = page.evaluate("""() => {
                    const hdr = document.querySelector('#tab-mock.active .exam-header')?.getBoundingClientRect();
                    const tmr = document.getElementById('mock-timer-display')?.closest('.exam-timer')?.getBoundingClientRect();
                    return { hdrRight: hdr?.right || 0, tmrRight: tmr?.right || 0 };
                }""")
                assert hdr_chk["tmrRight"] <= hdr_chk["hdrRight"] + 2, f"CBT timer clipped outside header at 320px: {hdr_chk}"
                page.screenshot(path=os.path.join(SHOT_DIR, "matrix_cbt_320.png"))
        print("[PASS] CBT zero overflow & state continuity across all 12 viewports (1920->320 resize)")

        # Mobile palette drawer Escape close + focus restoration + uniform button heights
        page.set_viewport_size({"width": 360, "height": 640})
        page.wait_for_timeout(120)
        page.click("#btn-mobile-palette-toggle")
        page.wait_for_selector("#exam-palette-sidebar.mobile-open", state="visible", timeout=5000)
        page.wait_for_timeout(380)
        assert page.evaluate("document.getElementById('btn-mobile-palette-toggle').getAttribute('aria-expanded')") == "true"
        btn_heights = page.evaluate("""() => Array.from(document.querySelectorAll('#palette-grid-buttons .palette-btn')).slice(0, 15).map(b => Math.round(b.getBoundingClientRect().height))""")
        assert all(40 <= h <= 52 for h in btn_heights), f"Mobile palette button height distortion: {btn_heights}"
        page.screenshot(path=os.path.join(SHOT_DIR, "matrix_cbt_palette_360.png"))
        page.keyboard.press("Escape")
        page.wait_for_timeout(150)
        assert page.evaluate("!document.getElementById('exam-palette-sidebar').classList.contains('mobile-open')")
        assert page.evaluate("document.getElementById('btn-mobile-palette-toggle').getAttribute('aria-expanded')") == "false"
        assert page.evaluate("document.activeElement?.id") == "btn-mobile-palette-toggle", "Focus not restored to palette toggle after Escape"
        print("[PASS] Mobile palette drawer Escape close + aria-expanded + focus restoration verified")

        # 100-question palette stress test
        stress = page.evaluate("""() => {
            const origQ = app.mockExam.questions;
            const origS = app.mockExam.statuses;
            const states = ['answered', 'not-answered', 'marked-review', 'answered-marked', 'not-visited'];
            app.mockExam.questions = Array.from({length: 100}, (_, i) => ({id: 9000+i, section_group: i < 60 ? 'Part I' : 'Part II'}));
            app.mockExam.statuses = Array.from({length: 100}, (_, i) => states[i % 5]);
            const t0 = performance.now();
            app.renderQuestionPalette();
            app.updatePaletteSummary();
            const dt = performance.now() - t0;
            const count = document.querySelectorAll('#palette-grid-buttons .palette-btn').length;
            app.mockExam.questions = origQ;
            app.mockExam.statuses = origS;
            app.renderQuestionPalette();
            app.updatePaletteSummary();
            return {count, ms: Math.round(dt * 10) / 10};
        }""")
        print(f"[PASS] 100Q palette stress test: rendered={stress['count']} buttons in {stress['ms']}ms")
        assert stress["count"] == 100 and stress["ms"] < 200

        # 4. Submit mock test cleanly & verify Results Review formatting & responsiveness
        page.set_viewport_size({"width": 1440, "height": 900})
        page.evaluate("""async () => {
            await app.executeSubmitTest();
        }""")
        page.wait_for_selector("#tab-result.active #result-status-card", state="visible", timeout=15000)
        page.wait_for_timeout(350)
        assert page.evaluate("!document.body.classList.contains('exam-locked')"), "Stale exam-locked class on Mock Results Review!"
        rev_txt = page.locator("#review-questions-list").inner_text()
        assert "Exam Trap: Exam Trap" not in rev_txt and "Trap Alert: Exam Trap" not in rev_txt, "Double trap prefix in Mock Results Review!"
        for label, w, h in [("320x568", 320, 568), ("390x844", 390, 844), ("768x1024", 768, 1024), ("1440x900", 1440, 900)]:
            page.set_viewport_size({"width": w, "height": h})
            page.wait_for_timeout(80)
            assert_no_overflow(page, f"Mock Review {label}")
            if (w, h) == (1440, 900):
                page.screenshot(path=os.path.join(SHOT_DIR, "matrix_mock_review_1440.png"))
                page.locator("#review-questions-list").scroll_into_view_if_needed()
                page.wait_for_timeout(120)
                page.screenshot(path=os.path.join(SHOT_DIR, "matrix_mock_review_card_1440.png"))
            elif (w, h) == (360, 640) or (w, h) == (390, 844):
                page.screenshot(path=os.path.join(SHOT_DIR, "matrix_mock_review_390.png"))
        print("[PASS] Mock Results Review formatting & zero overflow verified")

        # 5. Mistakes Book & Settings Modal
        page.evaluate("app.showTab('mistakes')")
        page.wait_for_selector("#tab-mistakes.active", state="visible", timeout=10000)
        for label, w, h in [("320x568", 320, 568), ("390x844", 390, 844), ("768x1024", 768, 1024), ("1440x900", 1440, 900)]:
            page.set_viewport_size({"width": w, "height": h})
            page.wait_for_timeout(60)
            assert_no_overflow(page, f"Mistakes {label}")
        print("[PASS] Mistakes Book zero overflow verified")

        page.evaluate("plFeatures.openSettingsModal()")
        page.wait_for_selector("#pl-settings-page", state="visible", timeout=10000)
        page.wait_for_timeout(200)
        for label, w, h in [("320x568", 320, 568), ("390x844", 390, 844), ("1440x900", 1440, 900)]:
            page.set_viewport_size({"width": w, "height": h})
            page.wait_for_timeout(60)
            assert_no_overflow(page, f"Settings Page {label}")
        page.evaluate("const sp = document.getElementById('pl-settings-page'); if (sp) sp.style.display='none'; document.querySelectorAll('.modal-overlay.active,.ui-modal-overlay.active').forEach(m => m.classList.remove('active')); document.body.classList.remove('modal-open'); document.body.style.overflow='';")
        page.wait_for_timeout(150)
        print("[PASS] Settings Page zero overflow verified")

        # 6. Study Room lazy chunk + right-side rail
        page.set_viewport_size({"width": 1440, "height": 900})
        page.evaluate("app.showTab('study-room')")
        page.wait_for_selector("#tab-study-room.active .sr-desk:not(.sr-desk--loading)", state="visible", timeout=20000)
        page.wait_for_timeout(350)
        for label, w, h in [("320x568", 320, 568), ("390x844", 390, 844), ("768x1024", 768, 1024), ("1440x900", 1440, 900)]:
            page.set_viewport_size({"width": w, "height": h})
            page.wait_for_timeout(100)
            assert_no_overflow(page, f"Study Room {label}")
            if (w, h) == (1440, 900):
                page.screenshot(path=os.path.join(SHOT_DIR, "matrix_study_room_1440.png"))
            elif (w, h) == (390, 844):
                page.screenshot(path=os.path.join(SHOT_DIR, "matrix_study_room_390.png"))
        print("[PASS] Study Room zero overflow verified")

        # 7. Dark Theme toggle check on Dashboard (wait briefly so prior async prefs settle)
        page.evaluate("app.showTab('home');")
        page.wait_for_timeout(250)
        page.evaluate("if ((document.documentElement.getAttribute('data-theme') || 'light') !== 'dark') app.toggleTheme();")
        page.wait_for_timeout(150)
        theme = page.evaluate("document.documentElement.getAttribute('data-theme')")
        assert theme == "dark", f"Expected data-theme='dark' after toggleTheme, got {theme}"
        for label, w, h in [("390x844", 390, 844), ("1440x900", 1440, 900)]:
            page.set_viewport_size({"width": w, "height": h})
            page.wait_for_timeout(80)
            assert_no_overflow(page, f"Dark Dashboard {label}")
        page.screenshot(path=os.path.join(SHOT_DIR, "matrix_dark_dashboard_1440.png"))
        page.evaluate("app.toggleTheme();")
        page.wait_for_timeout(200)
        print("[PASS] Dark Theme toggle & zero overflow verified")

        assert not console_errors, f"Console errors: {console_errors}"
        assert not page_errors, f"Page errors: {page_errors}"
        browser.close()

    print("ALL 12-VIEWPORT MATRIX, PALETTE, FORMAT & A11Y TESTS PASSED!")


if __name__ == "__main__":
    main()
