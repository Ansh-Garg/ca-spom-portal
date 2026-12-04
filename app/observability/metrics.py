"""In-app observability: request timing, DB query counts, slow-query log (>100ms), and 24h/7d aggregates."""
from __future__ import annotations

import json
import re
import threading
import time
from collections import defaultdict, deque
from typing import Any, Deque, Dict, List, Optional

SLOW_QUERY_THRESHOLD_MS: float = 100.0
_MAX_SAMPLES_PER_ENDPOINT: int = 500
_MAX_SLOW_QUERIES: int = 100

_req_ctx = threading.local()
_lock = threading.Lock()
_events: Deque[Dict[str, Any]] = deque(maxlen=5000)
_slow_queries: Deque[Dict[str, Any]] = deque(maxlen=_MAX_SLOW_QUERIES)
_cache_hits: int = 0
_cache_misses: int = 0


def start_request(request_id: str, method: str, path: str) -> None:
    _req_ctx.data = {
        "request_id": request_id,
        "method": method,
        "path": path,
        "start_ts": time.perf_counter(),
        "db_queries": 0,
        "db_ms": 0.0,
        "cache_status": "none",
    }


def record_db_query(sql: str, duration_ms: float) -> None:
    d = getattr(_req_ctx, "data", None)
    if d is not None:
        d["db_queries"] += 1
        d["db_ms"] += duration_ms
    if duration_ms >= SLOW_QUERY_THRESHOLD_MS:
        shape = re.sub(r"'[^']*'", "'?'", " ".join((sql or "").split()))
        shape = re.sub(r"\b\d+\b", "?", shape)[:160]
        with _lock:
            _slow_queries.append({
                "ts": time.time(),
                "duration_ms": round(duration_ms, 2),
                "shape": shape,
            })


def record_cache(hit: bool) -> None:
    global _cache_hits, _cache_misses
    d = getattr(_req_ctx, "data", None)
    if d is not None:
        d["cache_status"] = "hit" if hit else "miss"
    with _lock:
        if hit:
            _cache_hits += 1
        else:
            _cache_misses += 1


def finish_request(status_code: int, response_bytes: int, emit_json_log: bool = False) -> Optional[str]:
    d = getattr(_req_ctx, "data", None)
    if not d:
        return None
    total_ms = (time.perf_counter() - d["start_ts"]) * 1000.0
    record = {
        "ts": time.time(),
        "request_id": d["request_id"],
        "method": d["method"],
        "path": d["path"],
        "status": int(status_code),
        "total_ms": round(total_ms, 2),
        "db_queries": d["db_queries"],
        "db_ms": round(d["db_ms"], 2),
        "bytes": int(response_bytes),
        "cache": d["cache_status"],
    }
    with _lock:
        _events.append(record)
    _req_ctx.data = None
    if emit_json_log:
        print(json.dumps(record, ensure_ascii=False))
    return f"app;dur={record['total_ms']:.1f}, db;dur={record['db_ms']:.1f};desc=\"q={record['db_queries']}\""


def _pct(sorted_vals: List[float], p: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = min(int(len(sorted_vals) * p), len(sorted_vals) - 1)
    return round(sorted_vals[idx], 2)


def get_system_health(window_hours: int = 24) -> Dict[str, Any]:
    cutoff = time.time() - (window_hours * 3600)
    with _lock:
        ev_list = [e for e in _events if e["ts"] >= cutoff]
        slow_list = [s for s in _slow_queries if s["ts"] >= cutoff]
        hits = _cache_hits
        misses = _cache_misses

    by_path: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for e in ev_list:
        by_path[e["path"]].append(e)

    endpoints = []
    for path, items in by_path.items():
        durs = sorted(i["total_ms"] for i in items)
        errs = sum(1 for i in items if i["status"] >= 500)
        avg_q = round(sum(i["db_queries"] for i in items) / len(items), 2)
        endpoints.append({
            "path": path,
            "count": len(items),
            "p50_ms": _pct(durs, 0.50),
            "p95_ms": _pct(durs, 0.95),
            "p99_ms": _pct(durs, 0.99),
            "error_rate": round(errs / len(items), 4),
            "avg_queries": avg_q,
        })
    endpoints.sort(key=lambda x: x["p95_ms"], reverse=True)

    all_durs = sorted(e["total_ms"] for e in ev_list)
    total_errs = sum(1 for e in ev_list if e["status"] >= 500)
    total_cache = hits + misses
    return {
        "window_hours": window_hours,
        "total_requests": len(ev_list),
        "error_rate": round(total_errs / len(ev_list), 4) if ev_list else 0.0,
        "p50_ms": _pct(all_durs, 0.50),
        "p95_ms": _pct(all_durs, 0.95),
        "p99_ms": _pct(all_durs, 0.99),
        "cache_hit_rate": round(hits / total_cache, 4) if total_cache else 0.0,
        "slowest_endpoints": endpoints[:10],
        "slow_queries": slow_list[-20:],
    }
