"""Server-rendered legal, trust, PWA install, and sitemap pages."""
from __future__ import annotations

import html
import config


def _support_email() -> str:
    sup = (config.SUPPORT_EMAIL or "").strip()
    if not sup or "[" in sup or "yourdomain" in sup.lower():
        return ""
    return sup


def _layout(title: str, body_html: str) -> bytes:
    sup = _support_email()
    draft_banner = (
        '<div class="badge badge-warning" style="margin-bottom:16px">'
        "DRAFT, needs owner and legal review</div>"
        if config.LEGAL_DRAFT
        else ""
    )
    contact_link = '<a href="/contact">Contact</a>' if sup else ""
    contact_foot = f' &middot; <a href="/contact">Feedback</a>' if sup else ' &middot; <a href="/install">Feedback</a>'
    brand = html.escape(config.BRAND_NAME or "PrepLedger")
    doc = f"""<!DOCTYPE html>
<html lang="en-IN" data-theme="light">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{html.escape(title)} · {brand}</title>
  <link rel="stylesheet" href="/fonts/fonts.css?v=20261216c">
  <link rel="stylesheet" href="/dist/styles.css?v=20261222b">
  <link rel="stylesheet" href="/dist/design-system.css?v=20261222b">
  <link rel="icon" type="image/svg+xml" href="/favicon.svg">
</head>
<body>
  <header class="landing-nav">
    <div class="landing-nav-inner">
      <a href="/" class="brand">
        <div class="brand-emblem"><span class="brand-badge-text">PL</span><span class="brand-dot"></span></div>
        <div class="brand-text-group">
          <span class="brand-title">{brand}</span>
          <span class="brand-subline">CA Final SPOM practice and mocks</span>
        </div>
      </a>
      <nav class="landing-nav-links">
        <a href="/">Home</a>
        <a href="/install">Install app</a>
        <a href="/login" class="btn btn-primary btn-sm">Open App</a>
      </nav>
    </div>
  </header>
  <main class="ds-container" style="padding-top:32px;padding-bottom:48px">
    <div class="card"><div class="card-body">
      {draft_banner}
      <h1 style="margin-top:0">{html.escape(title)}</h1>
      {body_html}
    </div></div>
  </main>
  <footer class="landing-footer">
    <div class="landing-footer-inner">
      <p><strong>{brand}</strong> — Independent study tool. Not affiliated with ICAI.</p>
      <div class="landing-footer-links">
        <a href="/privacy">Privacy</a>
        <a href="/terms">Terms</a>
        <a href="/disclaimer">Disclaimer</a>
        <a href="/cookies">Cookies</a>
        <a href="/delete-account">Delete account</a>
        <a href="/install">Install the app</a>
        {contact_link}
        {contact_foot}
      </div>
    </div>
  </footer>
</body>
</html>"""
    return doc.encode("utf-8")


def render_legal_or_trust_page(path: str) -> tuple[int, str, bytes] | None:
    sup = _support_email()
    sup_html = f'<a href="mailto:{html.escape(sup)}">{html.escape(sup)}</a>' if sup else "via the in-app Support / Report flow"
    last_updated = "2026-12-22"

    if path == "/privacy":
        body = f"""
        <p><strong>Last updated:</strong> {last_updated}</p>
        <h2>1. What we collect</h2>
        <ul>
          <li><strong>Account name and ID:</strong> your display name, unique <code>@handle</code> or Guest ID, and user ID.</li>
          <li><strong>Google sign-in details:</strong> if you choose Google Sign-In, your Google account subject identifier (<code>sub</code>), verified email address, and profile name/avatar.</li>
          <li><strong>Study activity:</strong> question attempts, mock exam scores, confidence tags, Mistakes Book entries, bookmarks, notes, and daily goal preferences.</li>
          <li><strong>Device and session data:</strong> session cookies, IP address, and browser user-agent used for security, session management, and rate limiting.</li>
        </ul>
        <h2>2. How we use it</h2>
        <p>We use this data solely to run your study desk, calculate spaced-repetition and readiness metrics, sync progress across your devices, and prevent abuse.</p>
        <h2>3. Who can see it</h2>
        <p>Nothing in your study history is public by default. Authorised administrators can view account and activity details strictly when needed for support, moderation, or abuse prevention.</p>
        <h2>4. Service providers</h2>
        <ul>
          <li><strong>Render:</strong> application hosting and HTTP delivery.</li>
          <li><strong>Neon:</strong> serverless PostgreSQL database storage.</li>
          <li><strong>Google Sign-In:</strong> optional OAuth authentication when you choose to sign in with Google.</li>
        </ul>
        <h2>5. Cookies and local storage</h2>
        <p>We use strictly necessary HttpOnly session cookies (<code>pl_session</code>), CSRF protection cookies (<code>pl_csrf</code>), and browser local storage for theme preference and offline save-queue resilience. See <a href="/cookies">Cookies</a>.</p>
        <h2>6. Retention</h2>
        <p>Your account and study records are kept until you delete your account or request deletion.</p>
        <h2>7. Security</h2>
        <p>Passwords are salted and hashed with PBKDF2-SHA256, sessions use HttpOnly cookies with CSRF checks, and all production traffic runs over HTTPS.</p>
        <h2>8. Your rights</h2>
        <p>You have the right to access, export (JSON export in Settings), correct, or permanently delete your account and all associated data. See <a href="/delete-account">Delete account</a>.</p>
        <h2>9. Children</h2>
        <p>This platform is intended for CA Final / SPOM candidates and is not directed at children under 13.</p>
        <h2>10. Changes</h2>
        <p>Material changes to this policy will update the "Last updated" date at the top of this page.</p>
        <h2>11. Contact</h2>
        <p>Questions or privacy requests can be sent {sup_html}.</p>
        """
        return 200, "text/html; charset=utf-8", _layout("Privacy Policy", body)

    if path == "/terms":
        body = f"""
        <p><strong>Last updated:</strong> {last_updated}</p>
        <h2>Independence from ICAI</h2>
        <p>PrepLedger is an independent study aid and is not affiliated with, endorsed by, or connected to the Institute of Chartered Accountants of India (ICAI).</p>
        <h2>Content for study only</h2>
        <p>Questions, explanations, statutory summaries, and readiness estimates are provided for exam practice only. Always verify exam dates and syllabus with ICAI.</p>
        <h2>Acceptable use</h2>
        <ul>
          <li>Do not attempt to scrape, overload, bypass authentication/CSRF checks, or interfere with other learners.</li>
          <li>Do not upload unlawful or infringing material.</li>
        </ul>
        <h2>Accounts</h2>
        <p>You are responsible for keeping your password and one-time guest recovery codes safe.</p>
        <h2>Termination</h2>
        <p>We may suspend or terminate accounts that abuse the service. You may permanently delete your account at any time via <a href="/delete-account">Delete account</a>.</p>
        """
        return 200, "text/html; charset=utf-8", _layout("Terms of Use", body)

    if path == "/disclaimer":
        body = """
        <p>PrepLedger is an independent practice portal for CA Final SPOM preparation and is not an official ICAI website.</p>
        <p>While care is taken to keep statutory thresholds and explanations accurate, always verify exam dates and syllabus with ICAI before appearing for examinations.</p>
        """
        return 200, "text/html; charset=utf-8", _layout("Disclaimer", body)

    if path == "/cookies":
        body = """
        <p>PrepLedger uses minimal, strictly necessary storage:</p>
        <ul>
          <li><code>pl_session</code> (HttpOnly cookie): keeps you signed in securely.</li>
          <li><code>pl_csrf</code> (cookie): protects POST/DELETE requests against cross-site request forgery.</li>
          <li><code>localStorage</code>: stores your chosen theme (light/dark/high-contrast) and unsynced attempt queue while offline.</li>
        </ul>
        <p>No third-party advertising or cross-site tracking cookies are used.</p>
        """
        return 200, "text/html; charset=utf-8", _layout("Cookies & Local Storage", body)

    if path == "/delete-account":
        body = f"""
        <h2>In-app deletion</h2>
        <ol>
          <li>Sign in to PrepLedger and open <strong>Settings &rarr; Data &amp; Privacy</strong>.</li>
          <li>Type your <code>@handle</code> (or Guest ID) in the confirmation box.</li>
          <li>Click <strong>Delete My Account</strong>. All sessions, attempts, mistakes, notes, and profile rows are permanently removed.</li>
        </ol>
        <h2>Email route</h2>
        <p>If you cannot access your account, send a deletion request {sup_html} from your registered Google email or include your handle.</p>
        """
        return 200, "text/html; charset=utf-8", _layout("Delete Account", body)

    if path == "/contact":
        if not sup:
            return None
        body = f"""
        <p id="feedback">For support, bug reports, content corrections, or feedback, email <a href="mailto:{html.escape(sup)}">{html.escape(sup)}</a>.</p>
        <p>Signed-in learners can also report a specific question directly from any Practice drill.</p>
        """
        return 200, "text/html; charset=utf-8", _layout("Contact & Feedback", body)

    if path == "/install":
        body = """
        <p>PrepLedger works as an installable Progressive Web App (PWA) for quick access on mobile and desktop.</p>
        <ul>
          <li><strong>Android (Chrome):</strong> Tap the browser menu (&vellip;) &rarr; <em>Install app</em> or <em>Add to Home screen</em>.</li>
          <li><strong>iPhone / iPad (Safari):</strong> Tap <em>Share</em> &rarr; <em>Add to Home Screen</em>.</li>
          <li><strong>Desktop (Chrome / Edge):</strong> Click the install icon in the address bar.</li>
        </ul>
        """
        return 200, "text/html; charset=utf-8", _layout("Install the App", body)

    if path == "/sitemap.xml":
        base = (config.SITE_URL or "https://ca-spom-portal.onrender.com").rstrip("/")
        urls = ["/", "/privacy", "/terms", "/disclaimer", "/cookies", "/delete-account", "/install"]
        if sup:
            urls.append("/contact")
        xml_items = "".join(f"<url><loc>{html.escape(base + u)}</loc></url>" for u in urls)
        xml = f'<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{xml_items}</urlset>'
        return 200, "application/xml; charset=utf-8", xml.encode("utf-8")

    return None
