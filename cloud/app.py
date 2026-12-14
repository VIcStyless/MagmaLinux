#!/usr/bin/env python3
"""magma-cloud — the Magma Linux server (magma-linux.fly.dev).

    GET  /                       status page
    GET  /api/catalog            Magma Store catalog
    GET  /api/popular            apps ranked by anonymous install counts
    POST /api/stats/install      {"app": "<id>"} — opt-in, anonymous
    GET  /api/version            latest Magma release
    GET  /api/news               announcements shown in the Welcome app / store
    GET  /repo/<arch>/<file>     mirror of the signed pacman repository
    GET  /health                 health check

Privacy: no request logging, no cookies, no IP addresses stored. Install
counts are rate-limited with a salted hash kept only in memory and rotated
daily, so even the server cannot tell who installed what.
"""
import hashlib
import json
import os
import secrets
import sqlite3
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = Path(os.environ.get("MAGMA_DATA", "/data"))
CATALOG = ROOT / "catalog.json"
META = ROOT / "meta.json"
REPO = ROOT / "repo"
PORT = int(os.environ.get("PORT", "8080"))

_lock = threading.Lock()
_salt = {"day": None, "value": b""}
_seen = set()


def db():
    DATA.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DATA / "stats.db")
    con.execute("CREATE TABLE IF NOT EXISTS installs (app TEXT PRIMARY KEY, count INTEGER NOT NULL)")
    return con


def catalog_ids():
    try:
        return {a["id"] for a in json.loads(CATALOG.read_text())["apps"]}
    except (OSError, ValueError, KeyError):
        return set()


KNOWN = catalog_ids()


def rate_key(ip, app):
    day = time.strftime("%Y-%m-%d")
    if _salt["day"] != day:                 # new salt every day, never persisted
        _salt["day"], _salt["value"] = day, secrets.token_bytes(32)
        _seen.clear()
    return hashlib.sha256(_salt["value"] + ip.encode() + app.encode()).hexdigest()


class Handler(BaseHTTPRequestHandler):
    server_version = "magma-cloud/1.0"
    sys_version = ""

    def log_message(self, *args):          # privacy: no access log
        pass

    def send(self, code, body, ctype="application/json", cache=60):
        if isinstance(body, (dict, list)):
            body = json.dumps(body).encode()
        elif isinstance(body, str):
            body = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", f"public, max-age={cache}")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path == "/health":
            return self.send(200, {"ok": True}, cache=0)
        if path == "/api/catalog":
            return self.send(200, CATALOG.read_bytes(), cache=600)
        if path in ("/api/version", "/api/news"):
            meta = json.loads(META.read_text())
            return self.send(200, meta["version" if path.endswith("version") else "news"], cache=600)
        if path == "/api/popular":
            with _lock, db() as con:
                rows = con.execute("SELECT app, count FROM installs ORDER BY count DESC LIMIT 30").fetchall()
            return self.send(200, {"apps": [r[0] for r in rows], "counts": dict(rows)}, cache=300)
        if path.startswith("/repo/"):
            rel = Path(path[len("/repo/"):])
            if ".." in rel.parts:
                return self.send(400, {"error": "bad path"})
            parts = rel.parts[1:] if rel.parts and rel.parts[0] in ("x86_64", "any") else rel.parts
            f = REPO.joinpath(*parts) if parts else None
            if f and f.is_file():
                ctype = "application/octet-stream"
                return self.send(200, f.read_bytes(), ctype, cache=60 if ".db" in f.name or ".files" in f.name else 86400)
            return self.send(404, {"error": "not found"})
        if path == "/":
            meta = json.loads(META.read_text())
            html = (ROOT / "index.html").read_text().replace("{{version}}", meta["version"]["latest"])
            return self.send(200, html, "text/html; charset=utf-8", cache=600)
        return self.send(404, {"error": "not found"})

    def do_POST(self):
        if self.path != "/api/stats/install":
            return self.send(404, {"error": "not found"})
        try:
            n = min(int(self.headers.get("Content-Length", "0")), 512)
            app = json.loads(self.rfile.read(n) or b"{}").get("app", "")
        except (ValueError, AttributeError):
            return self.send(400, {"error": "bad request"})
        if app not in KNOWN:
            return self.send(400, {"error": "unknown app"})
        ip = self.headers.get("Fly-Client-IP") or self.client_address[0]
        key = rate_key(ip, app)
        with _lock:
            if key in _seen:
                return self.send(202, {"ok": True, "counted": False}, cache=0)
            _seen.add(key)
            with db() as con:
                con.execute("INSERT INTO installs(app, count) VALUES(?, 1) "
                            "ON CONFLICT(app) DO UPDATE SET count = count + 1", (app,))
        return self.send(202, {"ok": True, "counted": True}, cache=0)


if __name__ == "__main__":
    db().close()
    print(f"magma-cloud listening on :{PORT}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
