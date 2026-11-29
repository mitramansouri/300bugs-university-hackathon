"""Local HTTP API for the shared UI (specs/002-ai-expert/contracts/api.md, research R4).

stdlib ThreadingHTTPServer: JSON endpoints + a Server-Sent-Events chat stream. CORS open.
Statuses come from the rules; everything under ai_opinion is an AI second opinion, not a decision.
"""

from __future__ import annotations

import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from pipe_analysis import summary
from pipe_analysis.ai import chat, opinion, whatif
from pipe_analysis.ai.client import FakeAI
from pipe_analysis.ai.tools import RunContext
from pipe_analysis.pipeline import ai_limitation

API_VERSION = "1"


class App:
    """State shared by all request threads: the served run, the AI client, the conversations."""

    def __init__(self, out_dir, cfg: dict, client=None, unavailable_reason: str | None = None,
                 cache_dir=None, config_path=None):
        self.ctx = RunContext.load(out_dir, cfg, config_path)
        self.client = client
        self.unavailable_reason = unavailable_reason
        self.cache_dir = Path(cache_dir) if cache_dir else self.ctx.out_dir / "ai" / "cache"
        self.chats = chat.ChatStore()
        self.opinion_lock = threading.Lock()

    def run_cfg(self) -> dict:
        """The run's own config (rules as analysed); [ai] from config_used, else the current file."""
        cfg = dict(self.ctx.data["config_used"])
        cfg.setdefault("ai", self.ctx.cfg["ai"])
        return cfg

    def opinion(self, defect_id: str, refresh: bool) -> dict:
        data = self.ctx.data
        defects = whatif.defects_from_json(data)
        d = next(x for x in defects if x.defect_id == defect_id)
        frames = {f.frame_id: f for f in whatif.frames_from_json(data)}
        op = opinion.ask_opinion(d, frames, self.ctx.out_dir, self.client, self.run_cfg(), self.cache_dir,
                                 "requested", refresh, self.unavailable_reason)
        with self.ctx.lock:  # write back into the served defects.json
            self.ctx.defect(defect_id)["ai_opinion"] = op
            d.ai_opinion = op
            for x in defects:
                x.ai_opinion = self.ctx.defect(x.defect_id).get("ai_opinion")
            model = self.client.model if self.client is not None else self.ctx.cfg["ai"]["model"]
            data["pipe"]["ai_summary"] = {**(data["pipe"].get("ai_summary") or {}),
                                          **summary.ai_summary(defects, model)}
            if op["status"] == "done" and self.client is not None and not isinstance(self.client, FakeAI):
                line = ai_limitation(model, f"pipe {data['pipe']['pipe_id']}, run {data.get('run_label')}")
                if line not in data["limitations"]:
                    data["limitations"].append(line)
            self.ctx.save()
        return op


def make_handler(app: App):
    class Handler(BaseHTTPRequestHandler):
        server_version = "pipe-analysis/1"

        def log_message(self, fmt, *args):  # quieter than the default
            print(f"[serve] {self.command} {self.path} -> {args[1] if len(args) > 1 else ''}")

        # ---------------------------------------------------------- helpers

        def _cors(self):
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")

        def _json(self, code: int, obj: dict):
            body = json.dumps({"api_version": API_VERSION, **obj}, ensure_ascii=False).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self._cors()
            self.end_headers()
            self.wfile.write(body)

        def _error(self, code: int, msg: str):
            self._json(code, {"error": msg})

        def _body(self) -> dict:
            n = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(n) if n else b""
            if not raw.strip():
                return {}
            obj = json.loads(raw)
            if not isinstance(obj, dict):
                raise ValueError("body must be a JSON object")
            return obj

        # ---------------------------------------------------------- routes

        def do_OPTIONS(self):
            self.send_response(204)
            self._cors()
            self.end_headers()

        def do_GET(self):
            url = urlparse(self.path)
            q = parse_qs(url.query)
            if url.path == "/api/run":
                with app.ctx.lock:
                    return self._json(200, app.ctx.data)
            if m := re.fullmatch(r"/api/defects/([^/]+)", url.path):
                d = app.ctx.defect(unquote(m.group(1)))
                return self._json(200, d) if d else self._error(404, "defect not found")
            if m := re.fullmatch(r"/api/frames/(.+)", url.path):
                frame_id = unquote(m.group(1))
                kind = (q.get("kind") or ["original"])[0]
                defect = (q.get("defect") or [None])[0]
                if kind not in ("original", "annotated", "crop"):
                    return self._error(400, "kind must be original, annotated or crop")
                if kind == "crop" and not defect:
                    return self._error(400, "kind=crop needs defect=<id>")
                if app.ctx.frame(frame_id) is None:
                    return self._error(404, "frame not found")
                png = app.ctx.frame_png(frame_id, kind, defect)
                if png is None:
                    return self._error(404, f"{kind} image not available for this frame")
                self.send_response(200)
                self.send_header("Content-Type", "image/png")
                self.send_header("Content-Length", str(len(png)))
                self._cors()
                self.end_headers()
                return self.wfile.write(png)
            return self._error(404, "not found")

        def do_POST(self):
            url = urlparse(self.path)
            try:
                body = self._body()
            except ValueError as e:  # includes JSONDecodeError
                return self._error(400, f"bad JSON: {e}")
            if m := re.fullmatch(r"/api/defects/([^/]+)/opinion", url.path):
                did = unquote(m.group(1))
                if app.ctx.defect(did) is None:
                    return self._error(404, "defect not found")
                with app.opinion_lock:
                    op = app.opinion(did, bool(body.get("refresh", False)))
                return self._json(200, op)
            if url.path == "/api/whatif":
                try:
                    with app.ctx.lock:
                        res = whatif.what_if(app.ctx.data, body.get("overrides"))
                except whatif.WhatIfError as e:
                    return self._error(400, str(e))
                return self._json(200, res)
            if url.path == "/api/chat":
                return self._chat(body)
            return self._error(404, "not found")

        def _chat(self, body: dict):
            try:
                events = chat.ask(app.ctx, app.client, app.chats, body.get("message"), body.get("scope") or "run",
                                  body.get("conversation_id"), app.unavailable_reason)
                first = next(events)  # validates scope/message before headers go out
            except chat.ScopeError as e:
                return self._error(400, str(e))
            except StopIteration:
                first = None
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("X-Accel-Buffering", "no")
            self._cors()
            self.end_headers()
            try:
                if first is not None:
                    self._sse(*first)
                for ev in events:
                    self._sse(*ev)
            except (BrokenPipeError, ConnectionResetError):
                pass  # the UI closed the stream
            except Exception as e:  # never leave the UI hanging without an event
                try:
                    self._sse("error", {"message": f"server error: {type(e).__name__}"})
                except OSError:
                    pass

        def _sse(self, typ: str, data: dict):
            self.wfile.write(f"event: {typ}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n".encode())
            self.wfile.flush()

    return Handler


def make_server(app: App, host: str = "127.0.0.1", port: int = 8765) -> ThreadingHTTPServer:
    srv = ThreadingHTTPServer((host, port), make_handler(app))
    srv.daemon_threads = True
    return srv


def serve(out_dir, cfg: dict, host: str = "127.0.0.1", port: int = 8765, client=None,
          unavailable_reason: str | None = None, cache_dir=None, config_path=None) -> None:
    app = App(out_dir, cfg, client, unavailable_reason, cache_dir, config_path)
    srv = make_server(app, host, port)
    ai = (f"AI: {client.model}" if client is not None else f"AI unavailable: {unavailable_reason}")
    print(f"Serving {Path(out_dir)}/defects.json on http://{host}:{port}/api/run  ({ai})")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
