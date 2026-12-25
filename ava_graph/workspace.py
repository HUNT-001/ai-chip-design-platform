"""The engineering workspace (Day 10): a local, read-only web view of one workspace directory.

    python -m ava_graph workspace --workspace W --tokens tokens.json [--port 8765]

* ``GET /``             the single-page view (``ava_graph/web/index.html``, no external assets)
* ``GET /app.js``, ``GET /app.css``
* ``POST /api/workspace``  ``{"op": "projects"|"view"|"health", "args": {...}}`` with a bearer token
* ``POST /api/graph``      ``{"project": id, "op": <graph API op>, "args": {...}}``: the Day 4-9
                           graph API (``api.GraphService``) on that project's graph, reader ops only

Every request needs a token from the same tokens file as ``serve`` (sha256 -> role).
The workspace does not run stages, approve campaigns or validate patches: those
stay in the CLI (``workflow``), where the engineer's name is recorded with them.
It listens on 127.0.0.1 unless ``--allow-remote`` is given (wsgiref has no TLS).
"""
from __future__ import annotations

import hmac
import json
import re
import threading
import time
from pathlib import Path
from typing import Any, Dict, Optional

from . import api
from . import reliability as REL
from . import workflow as W
from .store import GraphStore

WEB = Path(__file__).with_name("web")
STATIC = {"/": ("index.html", "text/html; charset=utf-8"), "/index.html": ("index.html", "text/html; charset=utf-8"),
          "/app.js": ("app.js", "text/javascript; charset=utf-8"), "/app.css": ("app.css", "text/css; charset=utf-8")}
HEADERS = [("Cache-Control", "no-store"), ("X-Content-Type-Options", "nosniff"), ("X-Frame-Options", "DENY"),
           ("Referrer-Policy", "no-referrer"),
           ("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self'; "
                                       "img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'")]
READ_ONLY_GRAPH_OPS = {op for op, (role, _, _) in api.OPS.items() if role == "reader"}


class Workspace:
    def __init__(self, ws: Path, tokens: Dict[str, str], audit_log: Optional[Path] = None, rate: int = 240):
        self.ws = Path(ws).resolve()
        self.tokens = dict(tokens)
        self.roles, _ = api.parse_tokens(self.tokens)   # an entry may also name its holder (#267)
        self.audit_log = Path(audit_log) if audit_log else None
        self.rate = rate
        self._svc: Dict[str, Any] = {}
        self._lock = threading.Lock()
        self._bad: Dict[str, list] = {}

    def _graph_service(self, pid: str) -> api.GraphService:
        pdir = W.project_dir(self.ws, pid)
        snap = pdir / "graph.json"
        mtime = snap.stat().st_mtime
        with self._lock:
            cur = self._svc.get(pid)
            if cur is None or cur[0] != mtime:
                svc = api.GraphService(GraphStore.load(snap), self.tokens, audit_log=self.audit_log,
                                       rate_per_minute=self.rate, patch_root=pdir / "patches",
                                       campaign_root=pdir / "campaigns")
                cur = (mtime, svc)
                self._svc[pid] = cur
            return cur[1]

    def _stats(self, pid: str) -> Dict[str, Any]:
        """Graph stats from the per-project service cache (reloaded only when graph.json changes)."""
        try:
            return self._graph_service(pid).g.stats()
        except Exception as e:
            return {"error": f"graph unreadable: {type(e).__name__}"}

    def _role(self, token: Optional[str], client: str) -> str:
        now = time.monotonic()
        with self._lock:
            recent = [t for t in self._bad.get(client, []) if now - t < 60]
            self._bad[client] = recent
            if len(recent) >= api.MAX_BAD_AUTH_PER_MINUTE:
                raise api.ApiError("rate_limited", "too many failed sign-ins from this client", 429)
        if token and isinstance(token, str) and len(token) <= 512:
            h = api.hash_token(token)
            for known, role in self.roles.items():
                if hmac.compare_digest(known, h):
                    return role
        with self._lock:
            self._bad.setdefault(client, []).append(now)
        raise api.ApiError("unauthorized", "a valid token is required", 401)

    def handle_workspace(self, token: Optional[str], req: Any, client: str = "-") -> Dict[str, Any]:
        rid = REL.new_id("req")
        op = "-"
        try:
            self._role(token, client)
            if not isinstance(req, dict):
                raise api.ApiError("bad_request", "the request must be a JSON object")
            op = req.get("op")
            args = req.get("args") or {}
            if not isinstance(args, dict):
                raise api.ApiError("bad_request", "args must be an object")
            if op == "health":
                res = self.health()
            elif op == "projects":
                res = {"projects": W.projects(self.ws)}
            elif op == "view":
                pid = args.get("project")
                if not isinstance(pid, str) or not re.fullmatch(r"[A-Za-z0-9][\w.-]{0,63}", pid):
                    raise api.ApiError("bad_request", "args.project must be a project id")
                if not (W.project_dir(self.ws, pid) / "project.json").exists():
                    raise api.ApiError("not_found", f"no project {pid}", 404)
                wid = args.get("workflow_id")
                if wid is not None and not isinstance(wid, str):
                    raise api.ApiError("bad_request", "args.workflow_id must be a string")
                try:
                    res = W.view_model(self.ws, pid, workflow_id=wid, graph_stats=self._stats(pid))
                except W.WorkflowError as e:
                    raise api.ApiError("not_found", str(e), 404)
            else:
                raise api.ApiError("bad_request", "unknown operation; known: health, projects, view")
            return {"ok": True, "op": op, "result": res, "request_id": rid}
        except api.ApiError as e:
            return {"ok": False, "op": str(op)[:40], "status": e.status, "request_id": rid,
                    "error": {"code": e.code, "message": e.message, "error_class": api.ERROR_CLASS.get(e.code)}}
        except Exception as e:  # never leak a traceback to the browser
            cls = REL.classify(e, stage="presentation")
            return {"ok": False, "op": str(op)[:40], "status": 500, "request_id": rid,
                    "error": {"code": "internal", "error_class": cls,
                              "message": f"internal error ({type(e).__name__}); quote request {rid}"}}

    def handle_graph(self, token: Optional[str], req: Any, size: int, client: str = "-",
                     request_id: Optional[str] = None) -> Dict[str, Any]:
        rid = REL.new_id("req")

        def refuse(status: int, code: str, message: str) -> Dict[str, Any]:
            return {"ok": False, "op": str((req or {}).get("op") if isinstance(req, dict) else "-")[:40],
                    "status": status, "request_id": rid,
                    "error": {"code": code, "message": message, "error_class": api.ERROR_CLASS.get(code)}}
        try:
            self._role(token, client)  # authenticate before saying anything about projects or ops
        except api.ApiError as e:
            return refuse(e.status, e.code, e.message)
        if not isinstance(req, dict) or not isinstance(req.get("project"), str):
            return refuse(400, "bad_request", "project is required")
        if req.get("op") not in READ_ONLY_GRAPH_OPS:
            return refuse(403, "forbidden", "the workspace only forwards reader operations")
        try:
            svc = self._graph_service(req["project"])
        except (W.WorkflowError, OSError, ValueError):
            return refuse(404, "not_found", "no such project graph")
        return svc.handle(token, {"op": req["op"], "args": req.get("args") or {}}, size=size, client=client,
                          request_id=request_id)

    def health(self) -> Dict[str, Any]:
        out = {"workspace": str(self.ws.name), "projects": [], "components": {}}
        for p in W.projects(self.ws):
            pid = p.get("project_id")
            pdir = W.project_dir(self.ws, pid)
            row: Dict[str, Any] = {"project_id": pid, "data_kind": p.get("data_kind")}
            try:
                g = self._graph_service(pid).g
                row["graph"] = {"ok": True, "nodes": g.stats().get("nodes"), "warnings": len(g.load_warnings)
                                if hasattr(g, "load_warnings") else None}
            except Exception as e:
                row["graph"] = {"ok": False, "error_class": "component_unavailable", "error": type(e).__name__}
            wf = pdir / "workflow.json"
            row["workflow"] = None
            if wf.exists():
                try:
                    d = json.loads(wf.read_text(encoding="utf-8"))
                    row["workflow"] = {s["stage"]: s["status"] for s in d["stages"]}
                except (OSError, ValueError):
                    row["workflow"] = {"error": "unreadable"}
            out["projects"].append(row)
        repo_ok = all((pr.get("graph") or {}).get("ok") for pr in out["projects"])
        out["components"] = {"workspace_dir": "ok" if (self.ws / "projects").is_dir() else "missing",
                             "graphs": "ok" if repo_ok else "degraded",
                             "runner": "fixture runner only (synthetic tinysoc-c); no HDL simulator here"}
        out["status"] = "ok" if repo_ok and out["components"]["workspace_dir"] == "ok" else "degraded"
        return out


def wsgi_app(wsp: Workspace):
    def app(environ, start_response):
        path = environ.get("PATH_INFO") or "/"
        method = environ.get("REQUEST_METHOD")

        def send(code: int, body: bytes, ctype: str):
            start_response(f"{code} {'OK' if code == 200 else 'Error'}",
                           [("Content-Type", ctype), ("Content-Length", str(len(body)))] + HEADERS)
            return [body]

        def reply(code: int, obj: Dict[str, Any]):
            return send(code, json.dumps(obj, sort_keys=True, default=str).encode("utf-8"), "application/json")
        if method == "GET" and path in STATIC:
            name, ctype = STATIC[path]
            return send(200, (WEB / name).read_bytes(), ctype)
        if method != "POST" or path not in ("/api/workspace", "/api/graph"):
            return reply(404, {"ok": False, "error": {"code": "not_found", "message": "unknown path"}})
        try:
            n = int(environ.get("CONTENT_LENGTH") or 0)
        except ValueError:
            n = -1
        if n < 0 or n > api.MAX_REQUEST_BYTES:
            return reply(413, {"ok": False, "error": {"code": "too_large", "message": "bad length"}})
        auth = environ.get("HTTP_AUTHORIZATION", "")
        token = auth[7:] if auth.startswith("Bearer ") else None
        try:
            req = json.loads(environ["wsgi.input"].read(n) or b"null")
        except (ValueError, RecursionError):
            req = None
        if req is not None and api._depth(req) > api.MAX_JSON_DEPTH:
            req = None
        client = str(environ.get("REMOTE_ADDR") or "-")
        if path == "/api/workspace":
            out = wsp.handle_workspace(token, req, client)
        else:
            out = wsp.handle_graph(token, req, n, client, environ.get("HTTP_X_REQUEST_ID"))
        return reply(200 if out.get("ok") else out.get("status", 400), out)
    return app
