"""Stand-in for n8n's W1 webhook for development and tests. Verifies the HMAC exactly like W1 must.
Run:  python scripts/fake_n8n.py   (needs LP_HMAC_SECRET in the environment or .env)"""
from __future__ import annotations

import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from leadpilot.security import verify  # noqa: E402


def make_server(port: int, secrets: list[str], path_prefix: str = "/webhook/", out_file: str | None = None,
                fail_times: int = 0) -> ThreadingHTTPServer:
    state = {"fail": fail_times}
    events: list[dict] = []

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            raw = self.rfile.read(int(self.headers.get("Content-Length", 0)))
            if state["fail"] > 0:
                state["fail"] -= 1
                self.send_response(503); self.end_headers(); return
            ok, reason, _eid = verify(secrets, self.headers, raw)
            if not self.path.startswith(path_prefix) or not ok:
                self.send_response(401); self.end_headers(); self.wfile.write(reason.encode()); return
            events.append(json.loads(raw))
            if out_file:
                with open(out_file, "a", encoding="utf-8") as f:
                    f.write(raw.decode() + "\n")
            self.send_response(202); self.end_headers()

    srv = ThreadingHTTPServer(("127.0.0.1", port), H)
    srv.events = events  # type: ignore[attr-defined]
    srv.state = state  # type: ignore[attr-defined]
    return srv


if __name__ == "__main__":
    from dotenv import load_dotenv
    load_dotenv()
    secret = os.getenv("LP_HMAC_SECRET", "")
    srv = make_server(5678, [secret], out_file="data/fake_n8n_events.jsonl")
    print("fake n8n listening on http://127.0.0.1:5678/webhook/...  (stop n8n first if it is running)")
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        srv.shutdown()
