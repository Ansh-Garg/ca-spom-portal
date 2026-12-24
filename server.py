"""PrepLedger HTTP server entrypoint.

Request handling is organized cleanly under ``app/http/``:
  - app.http.runtime     : config constants, TTL cache, admin sliding-window rate limiter
  - app.http.helpers     : auth/session/CSRF/RBAC/step-up, JSON, gzip/ETag static serving
  - app.http.routes_get  : GET routes (public, legal, learning, study-room, admin)
  - app.http.routes_post : POST and DELETE routes (auth, practice/mocks, study-room, admin)
"""
import hashlib
import json
import os
import signal
import sys
import threading
import time
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler

_ROOT_DIR = os.path.dirname(os.path.abspath(__file__))
_SEEDS_DIR = os.path.join(_ROOT_DIR, "scripts", "seeds")
for _p in (_ROOT_DIR, _SEEDS_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import database
import config
import seed_data
import seed_intelligence
from app.http.runtime import (
    PORT, GOOGLE_CLIENT_ID, BASE_DIR, PUBLIC_DIR, PRIVATE_ADMIN_DIR,
    _CACHE, _TTLCache, _check_admin_rate_limit,
    _invalidate_user_cache, _invalidate_global_cache,
)
from app.http.helpers import HandlerHelpersMixin
from app.http.routes_get import GetRoutesMixin
from app.http.routes_post import PostRoutesMixin


class SPOMRequestHandler(HandlerHelpersMixin, GetRoutesMixin, PostRoutesMixin, SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        self._current_user_id = "default"
        super().__init__(*args, directory=PUBLIC_DIR, **kwargs)


def run_server(port=PORT):
    import threading
    if os.environ.get("RENDER", "").lower() == "true" and not GOOGLE_CLIENT_ID:
        raise RuntimeError("GOOGLE_CLIENT_ID must be set in production (RENDER=true)")

    database.init_db()

    # Seed in a background thread so the HTTP server starts immediately.
    # On Neon, seed operations can take 5-15 s on cold start; we don't want
    # the render health-check to time out waiting for them.
    def _seed_and_warm():
        try:
            seed_data.seed_database()
        except Exception as e:
            print(f"[seed_data] warning: {e}")
        try:
            manifest_path = os.path.join(BASE_DIR, "data", "manifest.json")
            if os.path.exists(manifest_path):
                exp_mcqs = int(json.load(open(manifest_path, "r", encoding="utf-8")).get("counts", {}).get("mcqs", 0))
                with database.db_conn() as conn:
                    cur = conn.cursor()
                    cur.execute("SELECT COUNT(*) AS c FROM mcqs")
                    row = cur.fetchone()
                    cur_mcqs = int(dict(row)["c"] if row else 0)
                if cur_mcqs < exp_mcqs:
                    from scripts.load_seed_data import load_all
                    res = load_all(os.path.join(BASE_DIR, "data"))
                    print(f"[seed-sync] Synced data/*.json into DB: {res}")
        except Exception as e:
            print(f"[seed-sync] warning: {e}")
        try:
            seed_intelligence.seed_intelligence()
        except Exception as e:
            print(f"[seed_intelligence] warning: {e}")
        # Idempotently seed & publish ALL curated CA Final & SPOM trap banks on fresh deploys / expansions (Render + Neon)
        try:
            from scripts.seed_subject_banks import seed_all
            seed_res = seed_all(only_pending=True)
            if seed_res.get("banks") or any(seed_res.get("hygiene", {}).values()):
                print(f"[subject-banks-seed] {seed_res}")
                _CACHE.invalidate_prefix("global:")
            with database.db_conn() as conn:
                cur = conn.cursor()
                cur.execute("SELECT set_name, COUNT(*) AS c FROM mcqs GROUP BY set_name ORDER BY set_name")
                counts_summary = ", ".join(f"{dict(r)['set_name']}={dict(r)['c']}" for r in cur.fetchall())
            print(f"[startup-subjects] mcqs: {counts_summary}")
        except Exception as e:
            print(f"[subject-banks-seed] warning: {e}")
        try:
            ls = database.get_landing_stats()
            p_ls = {"success": True, "data": ls}
            _CACHE.set("global:landing_stats", p_ls, ttl_sec=300, etag='"' + hashlib.md5(json.dumps(p_ls, sort_keys=True, default=str).encode()).hexdigest()[:16] + '"')
            for s_name in (None, 'A', 'B', 'FR', 'AFM', 'AUDIT', 'DT', 'IDT', 'IBS'):
                ch = database.get_chapters(s_name)
                p_ch = {"success": True, "data": ch}
                _CACHE.set(f"global:chapters:{s_name or 'all'}", p_ch, ttl_sec=300, etag='"' + hashlib.md5(json.dumps(p_ch, sort_keys=True, default=str).encode()).hexdigest()[:16] + '"')
            for s_name in ('A', 'B'):
                hb = database.get_handbook_content(s_name)
                p_hb = {"success": True, "count": len(hb), "data": hb}
                _CACHE.set(f"global:handbook:{s_name}:all:all", p_hb, ttl_sec=300, etag='"' + hashlib.md5(json.dumps(p_hb, sort_keys=True, default=str).encode()).hexdigest()[:16] + '"')
        except Exception as e:
            print(f"[cache-warmup] warning: {e}")

    threading.Thread(target=_seed_and_warm, daemon=True, name="seed-warm-thread").start()

    server_address = ('', port)
    httpd = ThreadingHTTPServer(server_address, SPOMRequestHandler)

    def _graceful_stop(signum, frame):
        print(f"\nReceived signal {signum}, shutting down gracefully...")
        threading.Thread(target=httpd.shutdown, daemon=True).start()

    try:
        signal.signal(signal.SIGTERM, _graceful_stop)
        signal.signal(signal.SIGINT, _graceful_stop)
    except Exception:
        pass
    database.log_startup_admin_counts()
    print(f"============================================================")
    print(f" CA FINAL SPOM HIGH-STAKES EXAM PORTAL")
    print(f" Port: {port} | Root: {PUBLIC_DIR}")
    print(f" Set A: Part I Corporate Laws (70M) + Part II Economic Laws (30M)")
    print(f" Set B: Part I Strategic Cost (50M) + Part II Performance (50M)")
    print(f" Dynamic Shuffling & Provenance Tracking Active")
    print(f"============================================================")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down server gracefully...")
        httpd.server_close()


if __name__ == "__main__":
    run_server()
