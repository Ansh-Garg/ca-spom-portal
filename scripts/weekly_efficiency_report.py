"""Generate weekly efficiency report from in-app observability metrics (no external calls, no user data)."""
import os
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app.observability import metrics


def generate_report():
    os.makedirs("docs/reports", exist_ok=True)
    today = datetime.utcnow().strftime("%Y-%m-%d")
    out_path = os.path.join("docs", "reports", f"efficiency-{today}.md")
    h24 = metrics.get_system_health(window_hours=24)

    lines = [
        f"# PrepLedger Weekly Efficiency Report ({today})",
        "",
        "## Summary (Last 24h Window)",
        f"- Total requests observed: **{h24['total_requests']}**",
        f"- Overall p50 / p95 / p99: **{h24['p50_ms']} ms / {h24['p95_ms']} ms / {h24['p99_ms']} ms**",
        f"- Error rate (5xx): **{h24['error_rate']*100:.2f}%**",
        f"- Cache hit rate: **{h24['cache_hit_rate']*100:.1f}%**",
        "",
        "## Top Slowest Endpoints",
        "| Endpoint | Count | p50 (ms) | p95 (ms) | Avg SQL |",
        "|---|---:|---:|---:|---:|",
    ]
    for ep in h24.get("slowest_endpoints", []):
        lines.append(f"| `{ep['path']}` | {ep['count']} | {ep['p50_ms']} | {ep['p95_ms']} | {ep['avg_queries']} |")

    lines.extend([
        "",
        "## Slow Queries (>100ms, Sanitized Shapes)",
    ])
    for sq in h24.get("slow_queries", [])[:10]:
        lines.append(f"- `{sq['duration_ms']} ms`: `{sq['shape']}`")
    if not h24.get("slow_queries"):
        lines.append("- None recorded.")

    with open(out_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print(f"Efficiency report written to {out_path}")
    return out_path


if __name__ == "__main__":
    generate_report()
