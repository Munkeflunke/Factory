"""Separate processes in separate containers. Only the gateway reads the key."""
import http.client
import json
import os
import re
import socket
import socketserver
import sys
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

SOCKET = "/channel/responses.sock"
MAX_BODY = 4 * 1024 * 1024
MAX_REPLY = 16 * 1024 * 1024
RETRY_STATUS = {429, 500, 502, 503, 504}
RETRY_DELAYS = (2, 8, 20)


class UnixHTTP(http.client.HTTPConnection):
    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX)
        self.sock.settimeout(660)
        self.sock.connect(SOCKET)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def audit(self, event):
        # The trusted gateway emits only bounded counters and categories.
        if isinstance(self.server, socketserver.UnixStreamServer) and self.server.audit_left:
            self.server.audit_left -= 1
            print(event, flush=True)

    def audit_error(self, result):
        """Record OpenAI's short error code, never its message."""
        try:
            error = json.loads(result.read(65536))["error"]
            code = error.get("code") or error.get("type")
            if isinstance(code, str) and re.fullmatch(r"[a-z_]{1,40}", code):
                self.audit("code_" + code)
        except (ValueError, KeyError, TypeError, AttributeError):
            pass

    def audit_reply(self, line):
        """Record token counts from the final event, never its content."""
        try:
            response = json.loads(line[5:])["response"]
            if response.get("status") == "incomplete":
                self.audit("output_limit")
            usage = response["usage"]
            details = usage.get("input_tokens_details") or {}
            counts = [usage["input_tokens"], details.get("cached_tokens", 0),
                      details.get("cache_write_tokens", 0), usage["output_tokens"]]
            if all(type(n) is int and 0 <= n < 10**9 for n in counts):
                self.audit("usage_" + "_".join(map(str, counts)))
        except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
            pass

    def do_POST(self):
        if self.path != "/v1/responses":
            return self.send_error(404)
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= MAX_BODY or self.headers.get("Content-Encoding", "identity") != "identity":
                return self.send_error(413)
            data = self.rfile.read(size)
            headers = {"Content-Type": "application/json", "Accept": "text/event-stream"}
            if isinstance(self.server, socketserver.UnixStreamServer):
                request = json.loads(data)
                if self.server.remaining <= 0:
                    self.audit("budget_exhausted")
                    return self.send_error(403)
                if request.get("model") != self.server.model:
                    self.audit("model_rejected")
                    return self.send_error(403)
                if any(t.get("type") not in {"function", "custom", "namespace"}
                       for t in request.get("tools", [])):
                    self.audit("tool_rejected")
                    return self.send_error(400)
                allowed = {"input", "instructions", "tools", "tool_choice", "reasoning", "text",
                           "include", "parallel_tool_calls", "model", "prompt_cache_key"}
                body = {k:v for k,v in request.items() if k in allowed}
                body.update(store=False, stream=True, max_output_tokens=self.server.max_output)
                data = json.dumps(body).encode()
                self.server.remaining -= 1
                self.audit("requested")
                headers["Authorization"] = "Bearer " + self.server.key
                connect, delays = lambda: http.client.HTTPSConnection("api.openai.com", timeout=600), RETRY_DELAYS
            else:
                connect, delays = lambda: UnixHTTP("localhost"), ()
            conn = connect()
            try:
                # A refused request produced no reply, so repeating it is safe.
                for delay in (*delays, None):
                    conn.request("POST", "/v1/responses", data, headers)
                    result = conn.getresponse()
                    self.audit(f"http_{result.status}")
                    if result.status == 200:
                        break
                    self.audit_error(result)
                    if delay is None or result.status not in RETRY_STATUS:
                        return self.send_error(result.status)
                    conn.close()
                    time.sleep(delay)
                    conn = connect()
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                left = MAX_REPLY
                line = bytearray()
                final = False
                while left > 0 and (part := result.read1(min(65536, left))):
                    self.wfile.write(part)
                    left -= len(part)
                    *ended, rest = part.split(b"\n")
                    for piece in ended:
                        line += piece
                        if line.startswith(b"event:"):
                            final = line.strip() in (b"event: response.completed", b"event: response.incomplete")
                        elif final and line.startswith(b"data:"):
                            self.audit_reply(line)
                            final = False
                        line.clear()
                    line += rest
            finally:
                conn.close()
        except (ValueError, AttributeError, TypeError, OSError, http.client.HTTPException):
            self.audit("transport_error")
            self.send_error(502)


def gateway():
    key = sys.stdin.readline().strip()
    if not key:
        raise SystemExit("Missing gateway key")
    with socketserver.UnixStreamServer(SOCKET, Handler) as server:
        os.chmod(SOCKET, 0o666)
        os.setgroups([])
        os.setgid(65534)
        os.setuid(65534)
        server.key = key
        server.model = sys.argv[2]
        server.remaining = int(sys.argv[3])
        server.max_output = int(sys.argv[4])
        server.audit_left = 11 * server.remaining + 20
        server.serve_forever()


def agent():
    import subprocess
    import threading

    sys.path.insert(0, "/")
    from trace_files import Trace

    for _ in range(100):
        if Path(SOCKET).is_socket():
            break
        time.sleep(0.1)
    else:
        raise SystemExit("Gateway unavailable")
    home = Path(os.environ["CODEX_HOME"])
    home.mkdir(mode=0o700, exist_ok=True)
    (home / "config.toml").write_text(
        'model_provider = "factory"\n'
        'web_search = "disabled"\n'
        f'model_reasoning_effort = "{sys.argv[3]}"\n'
        '[model_providers.factory]\n'
        'name = "Factory"\n'
        'base_url = "http://127.0.0.1:7777/v1"\n'
        'wire_api = "responses"\n'
        'supports_websockets = false\n'
        'request_max_retries = 0\n'
        'stream_max_retries = 0\n'
        'stream_idle_timeout_ms = 660000\n'
    )
    with HTTPServer(("127.0.0.1", 7777), Handler) as relay:
        threading.Thread(target=relay.serve_forever, daemon=True).start()
        trace = Trace()
        trace.watch()
        failure = ""
        with subprocess.Popen([
            "codex", "exec", "--json", "--ephemeral", "--skip-git-repo-check",
            "--sandbox", "danger-full-access", "--model", sys.argv[2],
            "--output-last-message", "/tmp/final", "-"
        ], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as process:
            while line := process.stdout.readline(262144):
                if not line.endswith(b"\n"):
                    trace.gaps = True
                    while line and not line.endswith(b"\n"):
                        line = process.stdout.readline(262144)
                    continue
                trace.command(line)
                try:
                    event = json.loads(line).get("type")
                    if event in ("error", "turn.failed"):
                        failure = event
                except (ValueError, AttributeError, RecursionError):
                    trace.gaps = True
        trace.drain()
        final = ""
        if not process.returncode:
            with open("/tmp/final", "rb") as stream:
                final = stream.read(65536).decode("utf-8", errors="replace")
        print(json.dumps(dict(trace.record(), final=final, failure=failure), ensure_ascii=False))
        raise SystemExit(process.returncode)


if __name__ == "__main__":
    {"gateway": gateway, "agent": agent}[sys.argv[1]]()
