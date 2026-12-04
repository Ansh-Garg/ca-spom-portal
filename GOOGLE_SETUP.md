# Google Sign-In Setup Guide (`docs/GOOGLE_SETUP.md`)

## 1. Google Cloud Console Configuration
1. Go to **Google Cloud Console → APIs & Services → Credentials → OAuth 2.0 Client ID (Web application)**.
2. Under **Authorized JavaScript origins**, add:
   - Production: `https://ca-spom-portal.onrender.com`
   - Local dev: `http://localhost:8080` and `http://127.0.0.1:8080`
3. Under **Authorized redirect URIs**, add (if using redirect flow in addition to GIS One-Tap/Button):
   - `https://ca-spom-portal.onrender.com`
   - `http://localhost:8080`

## 2. Environment Variables
Set on Render Dashboard (and `.env` locally if testing Google Sign-In):
- `GOOGLE_CLIENT_ID=<your-client-id>.apps.googleusercontent.com`
- `GOOGLE_CLIENT_SECRET=<your-client-secret>` *(optional for ID-token verification)*

## 3. Fallback Behaviour
If `GOOGLE_CLIENT_ID` is unset, all Google Sign-In buttons are hidden in the UI and only a server-side log warning is emitted (no developer setup instructions are exposed to end users).
