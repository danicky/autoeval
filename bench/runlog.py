"""Run-level logging for agent runs. Everything for a run lives under results/<run>/:

  sessions/<started>.json         run metadata, one file per invocation (resumes add more)
  tools/<vendor>__<started>.json  MCP tools/list snapshot taken at the start of the invocation
  events.jsonl                    harness events (scheduling, retries, resumes, injected replies)
  api_calls.jsonl                 every Messages API attempt, request redacted, response metadata
  trajectories/<arm>/<id>__r<k>.json  full per-query record: every block, timings, tool calls

Harness events are kept apart from what Claude and the tools did (the trajectories).
Secrets never reach disk: `authorization_token` fields are redacted before writing.
"""
import datetime
import glob
import hashlib
import json
import os
import threading
import urllib.error
import urllib.request

import vendors

SECRET_KEYS = {"authorization_token", "api_key", "x-api-key", "Authorization"}


def now_iso():
    return datetime.datetime.now().astimezone().isoformat(timespec="milliseconds")


def stamp():
    return datetime.datetime.now().strftime("%Y%m%dT%H%M%S")


def redact(obj):
    if isinstance(obj, dict):
        return {k: ("REDACTED" if k in SECRET_KEYS else redact(v)) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [redact(x) for x in obj]
    return obj


def to_jsonable(obj):
    """SDK objects -> plain JSON-able data (used for hashing and logging)."""
    if hasattr(obj, "model_dump"):
        return obj.model_dump(mode="json")
    if isinstance(obj, dict):
        return {k: to_jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [to_jsonable(x) for x in obj]
    return obj


def sha256_json(obj):
    return hashlib.sha256(json.dumps(to_jsonable(obj), sort_keys=True, ensure_ascii=False,
                                     default=str).encode()).hexdigest()


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def code_hash(bench_dir):
    h = hashlib.sha256()
    for p in sorted(glob.glob(os.path.join(bench_dir, "*.py"))):
        h.update(os.path.basename(p).encode())
        with open(p, "rb") as f:
            h.update(f.read())
    return h.hexdigest()


def mcp_tools_list(url, token, timeout=30):
    """Fetch an MCP server's tool list the way a client would (initialize, then tools/list)."""
    headers = {"User-Agent": vendors.UA, "Content-Type": "application/json",
               "Accept": "application/json, text/event-stream", "Authorization": "Bearer " + token}

    def rpc(payload, sid=None):
        h = dict(headers, **({"Mcp-Session-Id": sid} if sid else {}))
        req = urllib.request.Request(url, json.dumps(payload).encode(), h, method="POST")
        with urllib.request.urlopen(req, timeout=timeout, context=vendors.CTX) as r:
            body, sid = r.read().decode("utf-8", "replace"), r.headers.get("Mcp-Session-Id") or sid
        if not body.strip():
            return None, sid
        if body.lstrip().startswith("{"):
            return json.loads(body), sid
        msgs = [json.loads(x[5:]) for x in body.splitlines() if x.startswith("data:") and x[5:].strip()]
        return (msgs[-1] if msgs else None), sid

    init, sid = rpc({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
        "protocolVersion": "2025-06-18", "capabilities": {},
        "clientInfo": {"name": "vendor-bench", "version": "0.2"}}})
    rpc({"jsonrpc": "2.0", "method": "notifications/initialized"}, sid)
    tools, cursor, n = [], None, 2
    while True:
        params = {"cursor": cursor} if cursor else {}
        res, _ = rpc({"jsonrpc": "2.0", "id": n, "method": "tools/list", "params": params}, sid)
        result = (res or {}).get("result") or {}
        tools += result.get("tools") or []
        cursor = result.get("nextCursor")
        n += 1
        if not cursor:
            break
    info = ((init or {}).get("result") or {})
    return {"fetched_at": now_iso(), "url": url, "server_info": info.get("serverInfo"),
            "protocol_version": info.get("protocolVersion"), "tools": tools}


class RunLog:
    def __init__(self, root, run):
        self.run = run
        self.root = root
        self.dir = os.path.join(root, "results", run)
        for sub in ("sessions", "tools", "trajectories"):
            os.makedirs(os.path.join(self.dir, sub), exist_ok=True)
        self._lock = threading.Lock()
        self._events = open(os.path.join(self.dir, "events.jsonl"), "a", encoding="utf-8")
        self._calls = open(os.path.join(self.dir, "api_calls.jsonl"), "a", encoding="utf-8")

    def _append(self, f, obj):
        line = json.dumps(redact(to_jsonable(obj)), ensure_ascii=False, default=str)
        with self._lock:
            f.write(line + "\n")
            f.flush()

    def event(self, kind, **fields):
        self._append(self._events, {"ts": now_iso(), "run": self.run, "event": kind, **fields})

    def api_call(self, **fields):
        self._append(self._calls, {"run": self.run, **fields})

    def write_json(self, relpath, obj):
        path = os.path.join(self.dir, relpath)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(redact(to_jsonable(obj)), f, ensure_ascii=False, indent=1, default=str)
        os.replace(tmp, path)
        return os.path.relpath(path, self.root)

    def write_trajectory(self, arm, qid, repeat, obj):
        return self.write_json(os.path.join("trajectories", arm.replace("+", "_"), f"{qid}__r{repeat}.json"), obj)

    def snapshot_tools(self, vendor, url, token, started):
        rel = os.path.join("tools", f"{vendor}__{started}.json")
        try:
            snap = mcp_tools_list(url, token)
        except (urllib.error.URLError, TimeoutError, ConnectionError, ValueError) as e:
            self.event("tool_snapshot_failed", vendor=vendor, error=f"{type(e).__name__}: {e}")
            return {"vendor": vendor, "error": f"{type(e).__name__}: {e}"}
        snap["sha256"] = sha256_json(snap["tools"])
        self.write_json(rel, snap)
        self.event("tool_snapshot", vendor=vendor, sha256=snap["sha256"], n_tools=len(snap["tools"]))
        return {"vendor": vendor, "sha256": snap["sha256"], "file": os.path.join("results", self.run, rel),
                "n_tools": len(snap["tools"]), "tool_names": [t.get("name") for t in snap["tools"]]}

    def close(self):
        self._events.close()
        self._calls.close()
