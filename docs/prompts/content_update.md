# Prompt Template: Content Update
- **Goal:** Update copy, citations, or question formatting.
- **Context to read first:** `docs/CONTENT_STYLE.md`, `public/strings.json`, `docs/CONTENT_REVIEW.md`.
- **Constraints:** Never alter answer keys or legal/costing substance without human review; log suspected issues in `docs/CONTENT_REVIEW.md`.
- **Acceptance criteria:** Consistent `en-IN` formatting, neutral tone, disclaimer intact.
- **Test plan:** `python scripts/check.py`.
- **Rollback plan:** Revert strings/content commit.
- **Report format:** Strings changed, `CONTENT_REVIEW.md` entries added.
